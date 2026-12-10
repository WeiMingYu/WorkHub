# pages/p8_notes.py - 記事（含提醒＝小鬧鐘）v0.7
# 標準 10 步驟。步驟 3 這頁沒有料號管理，改放「快速記」：打一句話就存，
#   例如「明天 9:00 開會」「30 分鐘後 倒垃圾」「每週一 10點 週會」，認得出時間就自動設提醒。
# 提醒怎麼響：背景執行 notify_run.py 時間到會推 LINE；今天頁與行程頁也會看到。

from datetime import datetime

import streamlit as st

from config import NOTE_REPEATS, MINUTE_FORMAT, NOTE_SNOOZE_MIN
from database.db import query_df, query_one
from modules.timeutil import now_local
from modules.ui_helpers import (
    BTN_W,
    init_state, project_select, project_options, clean,
    render_list, apply_nav, open_form, close_form,
)
from services import notes as N
from services.actions import note_to_todo

SEL = "note_selected_id"
MODE = "note_form_mode"
NAV = "note_nav"
STATUS_ICON = {"待響": "⏰", "已響": "🔔", "完成": "✅", "已過期": "⌛", "無": ""}


# ===== 資料查詢 =====
def _query_notes(keyword, tag, project_id, only_pinned, only_attention):
    sql = """SELECT n.*, p.專案名稱 AS 專案名稱_顯示, p.專案代號 AS 專案代號_顯示
             FROM 記事 n LEFT JOIN 專案主檔 p ON p.id = n.專案_id WHERE 1=1"""
    params = []
    if keyword:
        sql += " AND (n.標題 LIKE ? OR n.內容 LIKE ? OR n.標籤 LIKE ?)"
        params += [f"%{keyword}%"] * 3
    if tag:
        # 標籤用逗號分隔，前後補逗號才不會「採購」誤中「採購單」
        sql += " AND (',' || COALESCE(n.標籤,'') || ',') LIKE ?"
        params.append(f"%,{tag},%")
    if project_id == "none":
        sql += " AND n.專案_id IS NULL"
    elif project_id is not None:
        sql += " AND n.專案_id = ?"
        params.append(project_id)
    if only_pinned:
        sql += " AND n.釘選 = 1"
    if only_attention:
        sql += " AND n.提醒狀態 IN ('待響','已響')"
    # 釘選優先 → 有待處理提醒的先（響鈴時間近的先）→ 最近更新
    sql += """ ORDER BY n.釘選 DESC,
                        CASE WHEN n.提醒狀態 IN ('待響','已響') THEN 0 ELSE 1 END,
                        CASE WHEN n.提醒狀態 IN ('待響','已響') THEN COALESCE(n.貪睡到, n.提醒時間) END,
                        n.更新時間 DESC, n.id DESC"""
    return query_df(sql, tuple(params))


def _all_tags() -> list:
    df = query_df("SELECT 標籤 FROM 記事 WHERE 標籤 IS NOT NULL AND 標籤 <> ''")
    tags = sorted({t for s in df["標籤"] for t in s.split(",") if t})
    return tags


def _reminder_text(row) -> str:
    text = N.describe_reminder(row)
    return text.replace("⏰ ", STATUS_ICON.get(clean(row["提醒狀態"]), "⏰") + " ", 1) if text else ""


def render():
    # ===== 1. 程式功能說明 =====
    st.title("📝 記事")
    st.caption("隨手記，也可以當小鬧鐘：記事設了提醒時間，時間到會推 LINE（要開著 notify_run.py），行程頁與今天頁也看得到。")

    init_state({SEL: None, MODE: None, NAV: 0, "note_msg": ""})

    sel_id = st.session_state[SEL]
    selected = query_one("SELECT * FROM 記事 WHERE id=?", (sel_id,)) if sel_id is not None else None
    has_sel = selected is not None
    has_alarm = has_sel and selected["提醒狀態"] != "無"

    # ===== 2. 功能列（永遠顯示，disabled 控制）=====
    c1, c2, c3, c4, c5 = st.columns(5)
    if c1.button("新增（完整表單）", key="note_btn_add", **BTN_W):
        open_form(MODE, "add")
    if c2.button("編輯", key="note_btn_edit", disabled=not has_sel, **BTN_W):
        open_form(MODE, "edit")
    if c3.button("刪除", key="note_btn_del", disabled=not has_sel, **BTN_W):
        open_form(MODE, "delete")
    if c4.button("◀ 上一筆", key="note_btn_prev", disabled=not has_sel, **BTN_W):
        st.session_state[NAV] = -1
    if c5.button("下一筆 ▶", key="note_btn_next", disabled=not has_sel, **BTN_W):
        st.session_state[NAV] = 1
    d1, d2, d3, d4 = st.columns(4)
    pin_label = "📌 取消釘選" if has_sel and selected["釘選"] else "📌 釘選"
    if d1.button(pin_label, key="note_btn_pin", disabled=not has_sel, **BTN_W):
        open_form(MODE, "pin")
    if d2.button(f"⏰ 貪睡 {NOTE_SNOOZE_MIN} 分", key="note_btn_snooze", disabled=not has_sel, **BTN_W):
        open_form(MODE, "snooze")
    if d3.button("✔ 完成提醒", key="note_btn_done", disabled=not has_alarm, **BTN_W):
        open_form(MODE, "done")
    if d4.button("轉待辦", key="note_btn_todo", disabled=not has_sel, **BTN_W):
        open_form(MODE, "todo")

    if st.session_state["note_msg"]:
        st.success(st.session_state["note_msg"])
        st.session_state["note_msg"] = ""

    # ===== 3. 快速記（本頁沒有料號管理，這個位置放快速輸入）=====
    with st.form("note_quick_form", clear_on_submit=True):
        q1, q2 = st.columns([6, 1])
        quick = q1.text_input("快速記", placeholder="例：明天 9:00 開會　｜　30 分鐘後 倒垃圾　｜　每週一 10點 週會　｜　買牛奶",
                              label_visibility="collapsed", key="note_quick_text")
        quick_go = q2.form_submit_button("記下來", type="primary")
    if quick_go:
        parsed = N.parse_quick(quick)
        if not parsed["title"]:
            st.warning("請先輸入內容")
        else:
            new_id = N.create_note(parsed["title"], remind_at=parsed["remind_at"], repeat=parsed["repeat"],
                                   month_day=parsed["month_day"])
            st.session_state[SEL] = new_id
            st.session_state["note_msg"] = (
                f"已記下「{parsed['title']}」" + (f"　⏰ {parsed['summary']}" if parsed["summary"] else "（沒有提醒時間）")
                + "　如果解析不對，選取後按「編輯」修改"
            )
            st.rerun()

    # ===== 4. 篩選列 =====
    proj_opts = project_options()
    with st.expander("篩選條件", expanded=False):
        f1, f2, f3, f4, f5 = st.columns([2, 1.5, 2, 1, 1.4])
        keyword = f1.text_input("關鍵字（標題／內容／標籤）", key="note_f_kw")
        tags = _all_tags()
        tag = f2.selectbox("標籤", [""] + tags, format_func=lambda t: "全部" if t == "" else t, key="note_f_tag")
        proj_ids = ["all", "none"] + list(proj_opts.keys())
        proj_sel = f3.selectbox(
            "專案", proj_ids, key="note_f_proj",
            format_func=lambda i: "全部" if i == "all" else ("（無專案）" if i == "none" else proj_opts[i]),
        )
        only_pinned = f4.checkbox("只看釘選", key="note_f_pinned")
        only_attention = f5.checkbox("只看有提醒待處理", key="note_f_attention")
    project_filter = None if proj_sel == "all" else proj_sel

    # ===== 5. 資料列表 =====
    df = _query_notes(keyword, tag, project_filter, only_pinned, only_attention)
    render_list(
        df,
        [
            ("釘", lambda r: "📌" if r["釘選"] else "", 0.35),
            ("標題", "標題", 3),
            ("提醒", _reminder_text, 2.2),
            ("標籤", "標籤", 1.2),
            ("專案", lambda r: clean(r["專案名稱_顯示"]) or clean(r["專案代號_顯示"]), 1.4),
            ("更新", lambda r: clean(r["更新時間"])[5:16], 1.1),
        ],
        SEL, "note",
    )

    # ===== 6. 處理選取 =====
    apply_nav(df, SEL, NAV)

    # ===== 7. 顯示已選取提示 =====
    sel_id = st.session_state[SEL]
    current = query_one("SELECT * FROM 記事 WHERE id=?", (sel_id,)) if sel_id is not None else None
    if current is not None:
        st.info(f"已選取：#{sel_id} {current['標題']}")
        if current["內容"]:
            with st.expander("內容", expanded=True):
                st.markdown(current["內容"])

    # ===== 8. 分隔線 =====
    st.divider()

    # ===== 9. 沒有選取時提示並 return =====
    mode = st.session_state[MODE]
    if mode in ("edit", "delete", "pin", "snooze", "done", "todo") and current is None:
        st.warning("請先選取一筆資料")
        close_form(MODE)
        return
    if mode is None:
        st.caption("用上面的「快速記」打一句話，或選取一筆後按「編輯」「貪睡」「轉待辦」")
        return

    # ===== 10. 表單區域（新增／編輯／刪除／釘選／貪睡／完成／轉待辦）=====
    if mode == "pin":
        pinned = N.toggle_pin(sel_id)
        st.session_state["note_msg"] = "已釘選" if pinned else "已取消釘選"
        close_form(MODE)
        st.rerun()

    if mode == "snooze":
        target = N.snooze(sel_id)
        st.session_state["note_msg"] = f"好，{NOTE_SNOOZE_MIN} 分鐘後（{target[11:16]}）再提醒你"
        close_form(MODE)
        st.rerun()

    if mode == "done":
        st.session_state["note_msg"] = N.complete_reminder(sel_id)
        close_form(MODE)
        st.rerun()

    if mode == "todo":
        existing = query_one("SELECT id FROM 待辦 WHERE 來源類型='記事' AND 來源_id=?", (sel_id,))
        todo_id = note_to_todo(sel_id)
        st.session_state["note_msg"] = (
            f"這則記事已經轉過待辦了（待辦 #{todo_id}）" if existing else f"已轉成待辦 #{todo_id}"
            + ("，到期日 = 提醒日期" if current["提醒時間"] else "")
        )
        close_form(MODE)
        st.rerun()

    if mode == "delete":
        st.warning(f"確定要刪除「{current['標題']}」嗎？此動作無法復原。")
        x1, x2, _ = st.columns([1, 1, 4])
        if x1.button("確認刪除", key="note_confirm_del", type="primary"):
            N.delete_note(sel_id)
            st.session_state[SEL] = None
            st.session_state["note_msg"] = "已刪除"
            close_form(MODE)
            st.rerun()
        if x2.button("取消", key="note_cancel_del"):
            close_form(MODE)
            st.rerun()
        return

    # --- 新增／編輯表單 ---
    is_edit = mode == "edit"
    st.subheader("編輯記事" if is_edit else "新增記事")
    k = f"{mode}_{sel_id if is_edit else 'new'}"

    has_time_default = bool(is_edit and current["提醒時間"])
    base_dt = (datetime.strptime(current["提醒時間"], MINUTE_FORMAT) if has_time_default
               else now_local().replace(minute=0, second=0, microsecond=0))

    with st.form(f"note_form_{k}"):
        title = st.text_input("標題 *", value=current["標題"] if is_edit else "", key=f"note_title_{k}")
        content = st.text_area("內容（可用 Markdown）", value=(current["內容"] or "") if is_edit else "", height=160,
                               key=f"note_content_{k}")
        g1, g2, g3 = st.columns([2, 2, 1])
        tags_in = g1.text_input("標籤（逗號分隔）", value=(current["標籤"] or "") if is_edit else "", key=f"note_tags_{k}")
        with g2:
            project_id = project_select("專案", current["專案_id"] if is_edit else None, key=f"note_proj_{k}")
        pinned = g3.checkbox("釘選", value=bool(is_edit and current["釘選"]), key=f"note_pin_{k}")
        st.markdown("**提醒（小鬧鐘）**")
        h1, h2, h3, h4 = st.columns([1, 1.4, 1.2, 1.4])
        use_alarm = h1.checkbox("設定提醒", value=has_time_default, key=f"note_alarm_{k}")
        r_date = h2.date_input("日期", value=base_dt.date(), key=f"note_rdate_{k}")
        r_time = h3.time_input("時間", value=base_dt.time(), key=f"note_rtime_{k}")
        rep_default = current["重複"] if is_edit and current["重複"] in NOTE_REPEATS else "不重複"
        repeat = h4.selectbox("重複", NOTE_REPEATS, index=NOTE_REPEATS.index(rep_default), key=f"note_repeat_{k}")
        st.caption("重複＝每天／平日（週一到週五）／每週（同一個星期幾）／每月（同一天，沒有那天的月份取月底）；日期是第一次響的日子。")
        submitted = st.form_submit_button("確認儲存" if is_edit else "確認新增", type="primary")

    if st.button("取消", key=f"note_cancel_{k}"):
        close_form(MODE)
        st.rerun()

    if submitted:
        if not title.strip():
            st.error("標題不得為空")
            return
        remind_at = datetime.combine(r_date, r_time).strftime(MINUTE_FORMAT) if use_alarm else None
        if is_edit:
            N.update_note(sel_id, title, content, tags_in, pinned, project_id, remind_at, repeat)
            st.session_state["note_msg"] = "已儲存"
        else:
            new_id = N.create_note(title, content, tags_in, pinned, project_id, remind_at, repeat)
            st.session_state[SEL] = new_id
            st.session_state["note_msg"] = "新增成功"
        close_form(MODE)
        st.rerun()
