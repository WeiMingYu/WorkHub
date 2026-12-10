# pages/p5_mails.py - 信件（Gmail 同步 + 規則先行的分析 + 計量表）
# 獨立頁面：有「同步信件」「AI 摘要」「套用規則」「轉待辦」特殊邏輯。
# 只存寄件者／主旨／片段／AI 摘要，不存全文；第一版 Gmail 只讀，不寄信不改信。
# 信件資料列不提供刪除：留著 gmail_message_id 才能避免下次同步又抓回來，不想看就「封存」或「略過」。
# 分類來源優先序：手動 > 規則 > 內建 > Gmail 標籤 > AI（AI 不會蓋掉前四者）。
# 步驟 3（本頁沒有料號管理）改放「計量表」：KPI 計量卡 + 分類／重要性分佈 + 每日收信趨勢。

import pandas as pd
import streamlit as st

from config import MAIL_STATUS, MAIL_AI_CATEGORIES, MAIL_IMPORTANCE, MAIL_RULE_TYPES, MAIL_RULE_ACTIONS, GMAIL_SYNC_DAYS
from database.db import query_df, query_one, execute
from modules.chart_colors import category_colors, single_series_color
from modules.ui_helpers import (
    BTN_W, DF_W,
    init_state, project_select, clean, render_list, apply_nav, open_form, close_form, show_result, bar_chart, ai_status_caption,
)
from services.actions import mail_to_todo
from services.gmail_sync import sync_gmail
from services.google_auth import google_status
from services.mail_ai import summarize_pending, reanalyze
from services.mail_rules import apply_rules_to_existing, count_matches, sender_domain
from services.mail_stats import kpi, distribution, daily_trend, CATEGORY_ORDER, IMPORTANCE_ORDER

SEL = "mail_selected_id"
MODE = "mail_form_mode"
NAV = "mail_nav"
IMPORTANCE_ICON = {"高": "🔴 高", "中": "🟡 中", "低": "⚪ 低"}
SOURCE_ICON = {"手動": "✍️ 手動", "規則": "📏 規則", "內建": "🧩 內建", "Gmail標籤": "🏷️ 標籤", "AI": "🤖 AI"}


def _query_mails(keyword, statuses, categories, importances):
    sql = """SELECT m.*, p.專案名稱 AS 專案名稱_顯示, p.專案代號 AS 專案代號_顯示
             FROM 信件摘要 m LEFT JOIN 專案主檔 p ON p.id = m.專案_id WHERE 1=1"""
    params = []
    if keyword:
        sql += " AND (m.主旨 LIKE ? OR m.寄件者 LIKE ? OR m.寄件者email LIKE ? OR m.AI摘要 LIKE ?)"
        params += [f"%{keyword}%"] * 4
    if statuses:
        sql += f" AND m.處理狀態 IN ({','.join('?' * len(statuses))})"
        params += statuses
    if categories:
        marks = ",".join("?" * len(categories))
        sql += f" AND (m.AI分類 IN ({marks}) OR m.AI分類 IS NULL)"       # 還沒分析的信也要看得到
        params += categories
    if importances:
        marks = ",".join("?" * len(importances))
        sql += f" AND (m.重要性 IN ({marks}) OR m.重要性 IS NULL)"
        params += importances
    sql += " ORDER BY m.收信時間 DESC, m.id DESC"
    return query_df(sql, tuple(params))


def _set_status(mail_id: int, status: str):
    execute("UPDATE 信件摘要 SET 處理狀態=?, 更新時間=datetime('now','localtime') WHERE id=?", (status, mail_id))


# ===== 計量表 =====
def _render_dashboard():
    """KPI 計量卡 + 分佈圖 + 每日趨勢。每張圖旁邊都有數字，並提供資料表檢視。"""
    k = kpi()
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("未處理", k["pending"])
    c2.metric("需回覆（未處理）", k["need_reply"])
    c3.metric("高重要（未處理）", k["high"])
    c4.metric("今天新信", k["today"])
    c5.metric("最久未回／未辦", f"{k['oldest_days']} 天" if k["oldest_days"] is not None else "—",
              help="「需回覆／待辦」且未處理的信中，最早那封收到幾天了")

    pct = k["analyzed"] / k["total"] if k["total"] else 0.0
    st.progress(pct, text=f"AI／規則分析進度：{k['analyzed']} / {k['total']} 封（{pct:.0%}）")

    with st.expander("📊 分類與重要性分佈、每日收信趨勢", expanded=True):
        scope = st.radio("統計範圍", ["未處理", "全部"], horizontal=True, key="mail_dash_scope")
        dist = distribution(only_pending=(scope == "未處理"))
        colors = category_colors()

        g1, g2 = st.columns(2)
        with g1:
            st.markdown("**依分類**")
            if sum(dist["category"].values()) == 0:
                st.caption("沒有資料")
            else:
                # 每個分類一個數列（對角線）：顏色固定跟著分類走，圖例與 x 軸都有分類名稱
                df_cat = pd.DataFrame(0, index=CATEGORY_ORDER, columns=CATEGORY_ORDER)
                for name, n in dist["category"].items():
                    df_cat.loc[name, name] = n
                bar_chart(df_cat, color=[colors[c] for c in CATEGORY_ORDER], height=240)
        with g2:
            st.markdown("**依重要性**")
            if sum(dist["importance"].values()) == 0:
                st.caption("沒有資料")
            else:
                df_imp = pd.DataFrame({"封數": [dist["importance"][i] for i in IMPORTANCE_ORDER]}, index=IMPORTANCE_ORDER)
                bar_chart(df_imp, color=single_series_color(), height=240)

        days = st.radio("趨勢天數", [7, 30], horizontal=True, key="mail_dash_days", format_func=lambda d: f"最近 {d} 天")
        trend = daily_trend(days)
        st.markdown(f"**每日收信（依分類堆疊）**　共 {int(trend.values.sum())} 封")
        # 沒資料也畫一張空圖（全 0），不然圖表時有時無、測試會隨時間失效
        bar_chart(trend, color=[colors[c] for c in trend.columns], height=260)
        if trend.values.sum() == 0:
            st.caption("這段期間沒有收到信")

        with st.expander("資料表檢視（數字版）", expanded=False):
            st.write(f"分類／重要性分佈（{scope}）")
            st.dataframe(
                pd.DataFrame({"分類": list(dist["category"].keys()), "封數": list(dist["category"].values())}),
                hide_index=True, **DF_W,
            )
            st.dataframe(
                pd.DataFrame({"重要性": list(dist["importance"].keys()), "封數": list(dist["importance"].values())}),
                hide_index=True, **DF_W,
            )
            st.write(f"每日收信（最近 {days} 天）")
            st.dataframe(trend.rename_axis("日期").reset_index(), hide_index=True, **DF_W)


def render():
    # ===== 1. 程式功能說明 =====
    st.title("📧 信件")
    st.caption(
        f"同步 Gmail 收件匣最近 {GMAIL_SYNC_DAYS} 天（只讀）。分析順序：你的手動分類 → 信件規則 → 內建規則（驗證碼、noreply、平台動態）→ Gmail 標籤 → AI；"
        "規則命中的信不送 AI。不存信件全文。"
    )

    init_state({SEL: None, MODE: None, NAV: 0, "mail_msg": ""})

    sel_id = st.session_state[SEL]
    selected = query_one("SELECT * FROM 信件摘要 WHERE id=?", (sel_id,)) if sel_id is not None else None
    has_sel = selected is not None

    # ===== 2. 功能列（永遠顯示，disabled 控制）=====
    # 第一排：整批動作（不需要選取）
    a1, a2, a3, _a4 = st.columns([1, 1, 1, 3])
    sync_clicked = a1.button("🔄 同步", key="mail_btn_sync", **BTN_W)
    ai_clicked = a2.button("🤖 分析", key="mail_btn_ai", help="先用規則與 Gmail 標籤分類，剩下的才送 AI", **BTN_W)
    rules_clicked = a3.button("📏 套用規則", key="mail_btn_rules", help="把現有規則套用到目前未處理的信", **BTN_W)
    # 第二排：針對選取的那封信
    c1, c2, c3, c4, c5, c6, c7, c8 = st.columns(8)
    if c1.button("轉待辦", key="mail_btn_todo", disabled=not has_sel, **BTN_W):
        open_form(MODE, "todo")
    if c2.button("封存", key="mail_btn_archive", disabled=not has_sel, **BTN_W):
        open_form(MODE, "archive")
    if c3.button("略過", key="mail_btn_skip", disabled=not has_sel, **BTN_W):
        open_form(MODE, "skip")
    if c4.button("編輯", key="mail_btn_edit", disabled=not has_sel, **BTN_W):
        open_form(MODE, "edit")
    if c5.button("🔁 重分析", key="mail_btn_reanalyze", disabled=not has_sel, help="清掉這封的分析結果，重跑規則→標籤→AI", **BTN_W):
        open_form(MODE, "reanalyze")
    if c6.button("➕ 規則", key="mail_btn_rule", disabled=not has_sel, help="以這封信的寄件者建立一條規則", **BTN_W):
        open_form(MODE, "rule")
    if c7.button("◀", key="mail_btn_prev", disabled=not has_sel, **BTN_W):
        st.session_state[NAV] = -1
    if c8.button("▶", key="mail_btn_next", disabled=not has_sel, **BTN_W):
        st.session_state[NAV] = 1

    st.caption(ai_status_caption())      # 按「🤖 AI 摘要」之前先看到本地模型有沒有連上
    status = google_status()
    if sync_clicked:
        with st.spinner("同步 Gmail 中…（第一次會跳出瀏覽器要你授權）"):
            show_result("Gmail 同步", sync_gmail())
    elif not status["ready"]:
        st.caption(f"ℹ️ {status['message']}")
    if ai_clicked:
        with st.spinner("分析中…（規則直接分類，其餘送 AI，本地模型一封約幾秒）"):
            show_result("信件分析", summarize_pending())
    if rules_clicked:
        r = apply_rules_to_existing()
        st.success(f"套用規則完成：檢查 {r['checked']} 封未處理的信，{r['matched']} 封由規則／Gmail 標籤分類")
    if st.session_state["mail_msg"]:
        st.success(st.session_state["mail_msg"])
        st.session_state["mail_msg"] = ""

    # ===== 3. 計量表（本頁沒有料號管理，這個位置放計量表）=====
    _render_dashboard()

    # ===== 4. 篩選列 =====
    with st.expander("篩選條件", expanded=False):
        f1, f2, f3, f4 = st.columns([2, 2, 2, 1.5])
        keyword = f1.text_input("關鍵字（主旨／寄件者／摘要）", key="mail_f_kw")
        statuses = f2.multiselect("處理狀態", MAIL_STATUS, default=["未處理"], key="mail_f_status")
        categories = f3.multiselect("分類", MAIL_AI_CATEGORIES, default=MAIL_AI_CATEGORIES, key="mail_f_cat")
        importances = f4.multiselect("重要性", MAIL_IMPORTANCE, default=MAIL_IMPORTANCE, key="mail_f_imp")

    # ===== 5. 資料列表 =====
    df = _query_mails(keyword, statuses, categories, importances)
    render_list(
        df,
        [
            ("重要", lambda r: IMPORTANCE_ICON.get(clean(r["重要性"]), "—"), 0.7),
            ("收信", lambda r: clean(r["收信時間"])[5:16], 1.0),
            ("寄件者", "寄件者", 1.3),
            ("主旨", "主旨", 2.4),
            ("分類", lambda r: clean(r["AI分類"], "（未分析）"), 0.8),
            ("來源", lambda r: SOURCE_ICON.get(clean(r["分類來源"]), "🤖 AI" if clean(r["AI分類"]) else "—"), 0.8),
            ("摘要", "AI摘要", 3.2),                      # 不截斷：完整顯示
            ("狀態", "處理狀態", 0.8),
        ],
        SEL, "mail",
    )

    # ===== 6. 處理選取 =====
    apply_nav(df, SEL, NAV)

    # ===== 7. 顯示已選取提示 =====
    sel_id = st.session_state[SEL]
    current = query_one("SELECT * FROM 信件摘要 WHERE id=?", (sel_id,)) if sel_id is not None else None
    if current is not None:
        st.info(f"已選取：{current['主旨']}（{current['寄件者']}）")
        with st.expander("信件內容（摘要與片段）", expanded=True):
            st.write(f"**寄件者**：{current['寄件者']} <{current['寄件者email']}>　**收信**：{current['收信時間']}")
            st.write(f"**摘要**：{current['AI摘要'] or '（尚未分析）'}")
            src = SOURCE_ICON.get(clean(current["分類來源"]), "🤖 AI" if current["AI分類"] else "—")
            st.write(f"**分類**：{clean(current['AI分類'], '（未分析）')}　**重要性**：{clean(current['重要性'], '—')}　**來源**：{src}")
            if current["判斷理由"]:
                st.write(f"**判斷理由**：{current['判斷理由']}")
            st.write(f"**片段**：{current['片段'] or ''}")
            if current["轉待辦_id"]:
                st.write(f"**已轉待辦**：#{current['轉待辦_id']}")

    # ===== 8. 分隔線 =====
    st.divider()

    # ===== 9. 沒有選取時提示並 return =====
    mode = st.session_state[MODE]
    if mode in ("todo", "archive", "skip", "edit", "reanalyze", "rule") and current is None:
        st.warning("請先選取一筆資料")
        close_form(MODE)
        return
    if mode is None:
        st.caption("選取一封信後，可轉待辦、封存、略過、編輯分類、重新分析，或以寄件者建立規則")
        return

    # ===== 10. 表單區域（轉待辦／封存／略過／重分析／規則／編輯）=====
    if mode == "todo":
        had = bool(current["轉待辦_id"])
        todo_id = mail_to_todo(sel_id)
        st.session_state["mail_msg"] = (
            f"這封信已經轉過待辦（#{todo_id}）" if had else f"已轉成待辦 #{todo_id}，信件狀態改為「已轉待辦」"
        )
        close_form(MODE)
        st.rerun()

    if mode in ("archive", "skip"):
        _set_status(sel_id, "已封存" if mode == "archive" else "略過")
        st.session_state["mail_msg"] = "已封存" if mode == "archive" else "已略過"
        close_form(MODE)
        st.rerun()

    if mode == "reanalyze":
        with st.spinner("重新分析中…"):
            r = reanalyze(sel_id)
        if r["error"]:
            st.error(f"重新分析失敗：{r['error']}")
            close_form(MODE)
            return
        st.session_state["mail_msg"] = r["detail"]
        close_form(MODE)
        st.rerun()

    if mode == "rule":
        _render_rule_form(current)
        return

    # --- 編輯 ---
    st.subheader("編輯信件分類（你改過的分類會標為「手動」，之後規則與 AI 都不會覆蓋）")
    k = f"edit_{sel_id}"
    cat_opts = [""] + MAIL_AI_CATEGORIES
    imp_opts = [""] + MAIL_IMPORTANCE
    with st.form(f"mail_form_{k}"):
        e1, e2, e3, e4 = st.columns(4)
        category = e1.selectbox("分類", cat_opts, index=cat_opts.index(current["AI分類"]) if current["AI分類"] in cat_opts else 0, key=f"mail_cat_{k}")
        importance = e2.selectbox("重要性", imp_opts, index=imp_opts.index(current["重要性"]) if current["重要性"] in imp_opts else 0, key=f"mail_imp_{k}")
        mstatus = e3.selectbox("處理狀態", MAIL_STATUS, index=MAIL_STATUS.index(current["處理狀態"]), key=f"mail_status_{k}")
        with e4:
            project_id = project_select("專案", current["專案_id"], key=f"mail_proj_{k}")
        submitted = st.form_submit_button("確認儲存", type="primary")

    if st.button("取消", key=f"mail_cancel_{k}"):
        close_form(MODE)
        st.rerun()

    if submitted:
        changed = (category or None) != current["AI分類"] or (importance or None) != current["重要性"]
        execute(
            """UPDATE 信件摘要 SET AI分類=?, 重要性=?, 處理狀態=?, 專案_id=?,
                   分類來源 = CASE WHEN ? THEN '手動' ELSE 分類來源 END,
                   判斷理由 = CASE WHEN ? THEN '你手動修改' ELSE 判斷理由 END,
                   更新時間=datetime('now','localtime') WHERE id=?""",
            (category or None, importance or None, mstatus, project_id, int(changed), int(changed), sel_id),
        )
        st.session_state["mail_msg"] = "已儲存" + ("（分類已標為手動）" if changed else "")
        close_form(MODE)
        st.rerun()


def _render_rule_form(current):
    """以這封信的寄件者建立規則。用一般元件（不是 st.form），才能即時顯示「會命中幾封」。"""
    sel_id = int(current["id"])
    email = clean(current["寄件者email"])
    st.subheader("以這封信建立規則")
    k = f"rule_{sel_id}"
    r1, r2 = st.columns([1, 2])
    rtype = r1.selectbox("比對類型", MAIL_RULE_TYPES, key=f"mailrule_type_{k}",
                         help="網域：同一家公司所有寄件地址（建議）；寄件者：只比對這個 email；主旨關鍵字：主旨含這個字")
    default_value = {"網域": sender_domain(email), "寄件者": email.lower(), "主旨關鍵字": ""}[rtype]
    value = r2.text_input("比對值", value=default_value, key=f"mailrule_value_{k}_{rtype}")
    name = st.text_input("規則名稱", value=clean(current["寄件者"]), key=f"mailrule_name_{k}")
    g1, g2, g3 = st.columns(3)
    cat_default = MAIL_AI_CATEGORIES.index(current["AI分類"]) if current["AI分類"] in MAIL_AI_CATEGORIES else MAIL_AI_CATEGORIES.index("通知")
    imp_default = MAIL_IMPORTANCE.index(current["重要性"]) if current["重要性"] in MAIL_IMPORTANCE else MAIL_IMPORTANCE.index("低")
    category = g1.selectbox("分類", MAIL_AI_CATEGORIES, index=cat_default, key=f"mailrule_cat_{k}")
    importance = g2.selectbox("重要性", MAIL_IMPORTANCE, index=imp_default, key=f"mailrule_imp_{k}")
    action = g3.selectbox("命中後自動", MAIL_RULE_ACTIONS, key=f"mailrule_act_{k}",
                          help="略過／封存：命中的未處理信直接標記，不再出現在待處理清單")
    apply_now = st.checkbox("建立後立刻套用到現有未處理的信", value=True, key=f"mailrule_apply_{k}")

    value_norm = value.strip().lower().lstrip("@") if rtype != "主旨關鍵字" else value.strip().lower()
    if value_norm:
        n = count_matches(rtype, value_norm)
        st.caption(f"這條規則會命中現有 {n} 封未處理的信" + ("，並且自動" + action if action != "無" and n else ""))

    b1, b2, _ = st.columns([1, 1, 4])
    if b1.button("建立規則", key=f"mailrule_save_{k}", type="primary"):
        if not value_norm or not name.strip():
            st.error("規則名稱與比對值不得為空")
            return
        if rtype == "網域" and "@" in value_norm:
            st.error("網域不要含 @，例如 linkedin.com")
            return
        if query_one("SELECT id FROM 信件規則 WHERE 比對類型=? AND 比對值=?", (rtype, value_norm)):
            st.error("已經有相同的規則了，請到「📏 信件規則」頁修改")
            return
        execute(
            """INSERT INTO 信件規則 (規則名稱, 比對類型, 比對值, 分類, 重要性, 處理動作)
               VALUES (?,?,?,?,?,?)""",
            (name.strip(), rtype, value_norm, category, importance, action),
        )
        msg = f"已建立規則「{name.strip()}」"
        if apply_now:
            r = apply_rules_to_existing()
            msg += f"，已套用：{r['matched']} 封由規則／標籤分類"
        st.session_state["mail_msg"] = msg
        close_form(MODE)
        st.rerun()
    if b2.button("取消", key=f"mailrule_cancel_{k}"):
        close_form(MODE)
        st.rerun()
