# pages/p2_projects.py - 專案（掃描 SCAN_ROOT + 手動維護）
# 獨立頁面：有「掃描專案」特殊邏輯。掃描只更新自動欄位，手動欄位（分類／歸屬／狀態／下一步／優先順序／備註）絕不覆蓋。

import streamlit as st

from config import (
    PROJECT_CATEGORIES, PROJECT_OWNERS, PROJECT_STATUS, PROJECT_STATUS_DEFAULT,
    PRIORITY_LABELS, PRIORITY_DEFAULT, STALE_DAYS,
)
from database.db import query_df, query_one, execute
from modules.timeutil import days_since
from modules.ui_helpers import (
    BTN_W, DF_W,
    init_state, clean, render_list, apply_nav, open_form, close_form, show_result,
)
from services.scanner import scan_projects
from services.settings import get_scan_root

SEL = "proj_selected_id"
MODE = "proj_form_mode"
NAV = "proj_nav"


def _query_projects(keyword, statuses, category, owner, only_stale):
    sql = "SELECT * FROM 專案主檔 WHERE 1=1"
    params = []
    if keyword:
        sql += " AND (專案代號 LIKE ? OR 專案名稱 LIKE ? OR 下一步 LIKE ? OR 備註 LIKE ?)"
        params += [f"%{keyword}%"] * 4
    if statuses:
        sql += f" AND 狀態 IN ({','.join('?' * len(statuses))})"
        params += statuses
    if category != "全部":
        sql += " AND 分類 = ?"
        params.append(category)
    if owner != "全部":
        sql += " AND 歸屬 = ?"
        params.append(owner)
    sql += " ORDER BY CASE 狀態 WHEN '進行中' THEN 0 WHEN '未分類' THEN 1 WHEN '暫停' THEN 2 ELSE 3 END, 優先順序, 最後異動時間 DESC"
    df = query_df(sql, tuple(params))
    if only_stale and not df.empty:
        df = df[df.apply(lambda r: r["狀態"] == "進行中" and _is_stale(r), axis=1)]
    return df


def _is_stale(row) -> bool:
    """進行中且超過 STALE_DAYS 天沒異動（沒有異動時間視為不明，不標記）"""
    d = days_since(clean(row["最後異動時間"]))
    return d is not None and d > STALE_DAYS


def _mtime_text(row) -> str:
    t = clean(row["最後異動時間"])[:10]
    if row["狀態"] == "進行中" and _is_stale(row):
        return f"⚠️ {t}"
    return t


def render():
    # ===== 1. 程式功能說明 =====
    st.title("📁 專案")
    st.caption(f"掃描 {get_scan_root()} 找出專案，自動帶入名稱、完成度、port、git 時間；狀態與下一步由你手動維護，掃描不會覆蓋。（掃描路徑在「⚙️ 設定」頁改）")

    init_state({SEL: None, MODE: None, NAV: 0, "proj_msg": ""})

    # ===== 2. 功能列（永遠顯示，disabled 控制）=====
    has_sel = st.session_state[SEL] is not None
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    scan_clicked = c1.button("🔍 掃描專案", key="proj_btn_scan", **BTN_W)
    if c2.button("新增", key="proj_btn_add", **BTN_W):
        open_form(MODE, "add")
    if c3.button("編輯", key="proj_btn_edit", disabled=not has_sel, **BTN_W):
        open_form(MODE, "edit")
    if c4.button("刪除", key="proj_btn_del", disabled=not has_sel, **BTN_W):
        open_form(MODE, "delete")
    if c5.button("◀ 上一筆", key="proj_btn_prev", disabled=not has_sel, **BTN_W):
        st.session_state[NAV] = -1
    if c6.button("下一筆 ▶", key="proj_btn_next", disabled=not has_sel, **BTN_W):
        st.session_state[NAV] = 1

    if scan_clicked:
        with st.spinner("掃描中…"):
            result = scan_projects()
        show_result("專案掃描", result)
    if st.session_state["proj_msg"]:
        st.success(st.session_state["proj_msg"])
        st.session_state["proj_msg"] = ""

    # ===== 3. 料號管理 =====
    # 本頁沒有料號管理，略過

    # ===== 4. 篩選列 =====
    with st.expander("篩選條件", expanded=False):
        f1, f2, f3, f4, f5 = st.columns([2, 2, 1, 1, 1])
        keyword = f1.text_input("關鍵字（代號／名稱／下一步／備註）", key="proj_f_kw")
        statuses = f2.multiselect("狀態", PROJECT_STATUS, default=[s for s in PROJECT_STATUS if s != "封存"], key="proj_f_status")
        category = f3.selectbox("分類", ["全部"] + PROJECT_CATEGORIES, key="proj_f_cat")
        owner = f4.selectbox("歸屬", ["全部"] + PROJECT_OWNERS, key="proj_f_owner")
        only_stale = f5.checkbox(f"只看 {STALE_DAYS} 天沒動的", key="proj_f_stale")

    # ===== 5. 資料列表 =====
    df = _query_projects(keyword, statuses, category, owner, only_stale)
    render_list(
        df,
        [
            ("優先", lambda r: PRIORITY_LABELS.get(int(r["優先順序"]), ""), 0.6),
            ("專案", lambda r: clean(r["專案名稱"]) or clean(r["專案代號"]), 2),
            ("狀態", "狀態", 0.8),
            ("完成度", lambda r: f"{int(r['完成度'])}%", 0.7),
            ("下一步", "下一步", 2.5),
            ("最後異動", _mtime_text, 1),
            ("分類", "分類", 0.7),
            ("port", lambda r: "" if r["port"] is None or r["port"] != r["port"] else str(int(r["port"])), 0.6),
        ],
        SEL, "proj",
    )

    # ===== 6. 處理選取 =====
    apply_nav(df, SEL, NAV)

    # ===== 7. 顯示已選取提示 =====
    sel_id = st.session_state[SEL]
    current = query_one("SELECT * FROM 專案主檔 WHERE id=?", (sel_id,)) if sel_id is not None else None
    if current is not None:
        st.info(f"已選取：{current['專案名稱'] or current['專案代號']}")
        with st.expander("專案資訊（自動欄位）", expanded=False):
            st.write(f"**路徑**：`{current['路徑']}`")
            st.write(
                f"**CLAUDE.md**：{'有' if current['有_claude_md'] else '無'}　"
                f"**git**：{'有' if current['有_git'] else '無'}　"
                f"**最後 commit**：{current['最後commit時間'] or '—'}　"
                f"**最後掃描**：{current['掃描時間'] or '（手動新增，未掃描）'}"
            )

    # ===== 8. 分隔線 =====
    st.divider()

    # ===== 9. 沒有選取時提示並 return =====
    mode = st.session_state[MODE]
    if mode in ("edit", "delete") and current is None:
        st.warning("請先選取一筆資料")
        close_form(MODE)
        return
    if mode is None:
        st.caption("按上方「新增」（手動加入沒有放在掃描範圍內的專案），或選取一筆後按「編輯」「刪除」")
        return

    # ===== 10. 表單區域（新增／編輯／刪除）=====
    if mode == "delete":
        st.warning(
            f"確定要刪除「{current['專案名稱'] or current['專案代號']}」嗎？"
            "掛在它底下的待辦／行程／信件會變成「無專案」。"
            "⚠️ 如果資料夾還在掃描範圍內，下次掃描會再加回來；只是不想看到它請把狀態改成「封存」。"
        )
        d1, d2, _ = st.columns([1, 1, 4])
        if d1.button("確認刪除", key="proj_confirm_del", type="primary"):
            execute("DELETE FROM 專案主檔 WHERE id=?", (sel_id,))
            st.session_state[SEL] = None
            st.session_state["proj_msg"] = "已刪除"
            close_form(MODE)
            st.rerun()
        if d2.button("取消", key="proj_cancel_del"):
            close_form(MODE)
            st.rerun()
        return

    is_edit = mode == "edit"
    st.subheader("編輯專案（只能改手動欄位）" if is_edit else "手動新增專案")
    k = f"{mode}_{sel_id if is_edit else 'new'}"

    def _idx(options, value, fallback=0):
        return options.index(value) if value in options else fallback

    with st.form(f"proj_form_{k}"):
        if is_edit:
            st.text_input("專案代號（自動，不可改）", value=current["專案代號"], disabled=True, key=f"proj_code_{k}")
            code = current["專案代號"]
            path = current["路徑"]
        else:
            r1, r2 = st.columns(2)
            code = r1.text_input("專案代號 *（資料夾名稱）", key=f"proj_code_{k}")
            path = r2.text_input("路徑 *", key=f"proj_path_{k}")
        name = st.text_input("專案名稱", value=(current["專案名稱"] or "") if is_edit else "", key=f"proj_name_{k}")
        f1, f2, f3, f4 = st.columns(4)
        cat_opts = [""] + PROJECT_CATEGORIES
        own_opts = [""] + PROJECT_OWNERS
        category = f1.selectbox("分類", cat_opts, index=_idx(cat_opts, current["分類"] if is_edit else ""), key=f"proj_cat_{k}")
        owner = f2.selectbox("歸屬", own_opts, index=_idx(own_opts, current["歸屬"] if is_edit else ""), key=f"proj_own_{k}")
        status = f3.selectbox(
            "狀態", PROJECT_STATUS,
            index=_idx(PROJECT_STATUS, current["狀態"] if is_edit else PROJECT_STATUS_DEFAULT), key=f"proj_status_{k}",
        )
        priority = f4.selectbox(
            "優先順序", [1, 2, 3], index=[1, 2, 3].index(int(current["優先順序"]) if is_edit else PRIORITY_DEFAULT),
            format_func=lambda i: PRIORITY_LABELS[i], key=f"proj_prio_{k}",
        )
        next_step = st.text_input("下一步", value=(current["下一步"] or "") if is_edit else "", key=f"proj_next_{k}")
        note = st.text_area("備註", value=(current["備註"] or "") if is_edit else "", key=f"proj_note_{k}")
        submitted = st.form_submit_button("確認儲存" if is_edit else "確認新增", type="primary")

    if st.button("取消", key=f"proj_cancel_{k}"):
        close_form(MODE)
        st.rerun()

    if submitted:
        if not code.strip() or not path.strip():
            st.error("專案代號與路徑不得為空")
            return
        if is_edit:
            execute(
                """UPDATE 專案主檔 SET 專案名稱=?, 分類=?, 歸屬=?, 狀態=?, 優先順序=?, 下一步=?, 備註=?,
                       更新時間=datetime('now','localtime') WHERE id=?""",
                (name.strip() or code, category or None, owner or None, status, priority,
                 next_step.strip() or None, note.strip() or None, sel_id),
            )
            st.session_state["proj_msg"] = "已儲存"
        else:
            dup = query_one("SELECT id FROM 專案主檔 WHERE 專案代號=? OR 路徑=?", (code.strip(), path.strip()))
            if dup:
                st.error("專案代號或路徑已存在")
                return
            new_id = execute(
                """INSERT INTO 專案主檔 (專案代號, 專案名稱, 路徑, 分類, 歸屬, 狀態, 優先順序, 下一步, 備註)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (code.strip(), name.strip() or code.strip(), path.strip(), category or None, owner or None,
                 status, priority, next_step.strip() or None, note.strip() or None),
            )
            st.session_state[SEL] = new_id
            st.session_state["proj_msg"] = "新增成功"
        close_form(MODE)
        st.rerun()
