# pages/p3_todos.py - 待辦（標準 10 步驟 CRUD，其他頁面的範本）

from datetime import datetime

import streamlit as st

from config import TODO_STATUS, PRIORITY_LABELS, PRIORITY_DEFAULT, DATE_FORMAT
from database.db import query_df, query_one, execute
from modules.timeutil import today_str
from modules.ui_helpers import (
    BTN_W, DF_W,
    init_state, project_select, project_options, clean, to_int_or_none,
    render_list, apply_nav, open_form, close_form,
)
from services.actions import set_todo_status

SEL = "todo_selected_id"
MODE = "todo_form_mode"
NAV = "todo_nav"


# ===== 資料查詢 =====
def _query_todos(keyword, statuses, project_id, only_overdue):
    sql = """
        SELECT t.*, p.專案名稱 AS 專案名稱_顯示, p.專案代號 AS 專案代號_顯示
        FROM 待辦 t LEFT JOIN 專案主檔 p ON p.id = t.專案_id
        WHERE 1=1
    """
    params = []
    if keyword:
        sql += " AND (t.標題 LIKE ? OR t.內容 LIKE ?)"
        params += [f"%{keyword}%", f"%{keyword}%"]
    if statuses:
        sql += f" AND t.狀態 IN ({','.join('?' * len(statuses))})"
        params += statuses
    if project_id == "none":
        sql += " AND t.專案_id IS NULL"
    elif project_id is not None:
        sql += " AND t.專案_id = ?"
        params.append(project_id)
    if only_overdue:
        sql += " AND t.狀態 NOT IN ('完成','取消') AND t.到期日 IS NOT NULL AND t.到期日 < ?"
        params.append(today_str())
    # 完成/取消排最後 → 優先順序 → 有到期日的先 → 到期日近的先
    sql += """ ORDER BY CASE WHEN t.狀態 IN ('完成','取消') THEN 1 ELSE 0 END,
                        t.優先順序, CASE WHEN t.到期日 IS NULL THEN 1 ELSE 0 END, t.到期日, t.id DESC"""
    return query_df(sql, tuple(params))


def _due_text(row) -> str:
    due = clean(row["到期日"])
    if not due:
        return ""
    if row["狀態"] not in ("完成", "取消") and due < today_str():
        return f"⚠️ {due}（逾期）"
    return due


def _project_text(row) -> str:
    return clean(row["專案名稱_顯示"]) or clean(row["專案代號_顯示"])


def render():
    # ===== 1. 程式功能說明 =====
    st.title("✅ 待辦")
    st.caption("所有要做的事：手動新增、信件轉入、行程轉入。完成時間在狀態改為「完成」時自動寫入。")

    init_state({SEL: None, MODE: None, NAV: 0, "todo_msg": ""})

    # ===== 2. 功能列（永遠顯示，disabled 控制）=====
    has_sel = st.session_state[SEL] is not None
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    if c1.button("新增", key="todo_btn_add", **BTN_W):
        open_form(MODE, "add")
    if c2.button("編輯", key="todo_btn_edit", disabled=not has_sel, **BTN_W):
        open_form(MODE, "edit")
    if c3.button("刪除", key="todo_btn_del", disabled=not has_sel, **BTN_W):
        open_form(MODE, "delete")
    if c4.button("標記完成", key="todo_btn_done", disabled=not has_sel, **BTN_W):
        open_form(MODE, "done")
    if c5.button("◀ 上一筆", key="todo_btn_prev", disabled=not has_sel, **BTN_W):
        st.session_state[NAV] = -1
    if c6.button("下一筆 ▶", key="todo_btn_next", disabled=not has_sel, **BTN_W):
        st.session_state[NAV] = 1

    if st.session_state["todo_msg"]:
        st.success(st.session_state["todo_msg"])
        st.session_state["todo_msg"] = ""

    # ===== 3. 料號管理 =====
    # 本頁沒有料號管理，略過

    # ===== 4. 篩選列 =====
    proj_opts = project_options()
    with st.expander("篩選條件", expanded=False):
        f1, f2, f3, f4 = st.columns([2, 2, 2, 1])
        keyword = f1.text_input("關鍵字（標題／內容）", key="todo_f_kw")
        statuses = f2.multiselect("狀態", TODO_STATUS, default=["待辦", "進行中"], key="todo_f_status")
        proj_ids = ["all", "none"] + list(proj_opts.keys())
        proj_sel = f3.selectbox(
            "專案", proj_ids, key="todo_f_proj",
            format_func=lambda i: "全部" if i == "all" else ("（無專案）" if i == "none" else proj_opts[i]),
        )
        only_overdue = f4.checkbox("只看逾期", key="todo_f_overdue")
    project_filter = None if proj_sel == "all" else proj_sel

    # ===== 5. 資料列表 =====
    df = _query_todos(keyword, statuses, project_filter, only_overdue)
    render_list(
        df,
        [
            ("優先", lambda r: PRIORITY_LABELS.get(int(r["優先順序"]), str(r["優先順序"])), 0.7),
            ("標題", "標題", 3),
            ("專案", _project_text, 1.6),
            ("狀態", "狀態", 0.8),
            ("到期日", _due_text, 1.4),
            ("來源", "來源類型", 0.7),
        ],
        SEL, "todo",
    )

    # ===== 6. 處理選取 =====
    apply_nav(df, SEL, NAV)

    # ===== 7. 顯示已選取提示 =====
    sel_id = st.session_state[SEL]
    if sel_id is not None:
        row = query_one("SELECT 標題 FROM 待辦 WHERE id=?", (sel_id,))
        st.info(f"已選取：#{sel_id} {row['標題'] if row else ''}")

    # ===== 8. 分隔線 =====
    st.divider()

    # ===== 9. 沒有選取時提示並 return =====
    mode = st.session_state[MODE]
    if mode in ("edit", "delete", "done") and sel_id is None:
        st.warning("請先選取一筆資料")
        close_form(MODE)
        return
    if mode is None:
        st.caption("按上方「新增」或選取一筆後按「編輯」「刪除」「標記完成」")
        return

    # ===== 10. 表單區域（新增／編輯／刪除／完成）=====
    current = query_one("SELECT * FROM 待辦 WHERE id=?", (sel_id,)) if sel_id is not None else None

    if mode == "done":
        done = current["狀態"] == "完成"
        new_status = "待辦" if done else "完成"
        set_todo_status(sel_id, new_status)
        st.session_state["todo_msg"] = f"已將「{current['標題']}」改為{new_status}"
        close_form(MODE)
        st.rerun()

    if mode == "delete":
        st.warning(f"確定要刪除「{current['標題']}」嗎？此動作無法復原。")
        d1, d2, _ = st.columns([1, 1, 4])
        if d1.button("確認刪除", key="todo_confirm_del", type="primary"):
            execute("UPDATE 信件摘要 SET 轉待辦_id=NULL WHERE 轉待辦_id=?", (sel_id,))
            execute("DELETE FROM 待辦 WHERE id=?", (sel_id,))
            st.session_state[SEL] = None
            st.session_state["todo_msg"] = "已刪除"
            close_form(MODE)
            st.rerun()
        if d2.button("取消", key="todo_cancel_del"):
            close_form(MODE)
            st.rerun()
        return

    # --- 新增／編輯表單 ---
    is_edit = mode == "edit"
    st.subheader("編輯待辦" if is_edit else "新增待辦")
    k = f"{mode}_{sel_id if is_edit else 'new'}"           # 用 mode+id 當 key，切換筆數時預設值才會更新

    status_default = current["狀態"] if is_edit else "待辦"
    due_default = None
    if is_edit and current["到期日"]:
        due_default = datetime.strptime(current["到期日"], DATE_FORMAT).date()
    prio_default = int(current["優先順序"]) if is_edit else PRIORITY_DEFAULT

    with st.form(f"todo_form_{k}"):
        title = st.text_input("標題 *", value=current["標題"] if is_edit else "", key=f"todo_title_{k}")
        content = st.text_area("內容", value=(current["內容"] or "") if is_edit else "", key=f"todo_content_{k}")
        f1, f2, f3, f4 = st.columns(4)
        with f1:
            project_id = project_select("專案", current["專案_id"] if is_edit else None, key=f"todo_proj_{k}")
        with f2:
            priority = st.selectbox("優先順序", [1, 2, 3], index=[1, 2, 3].index(prio_default),
                                    format_func=lambda i: PRIORITY_LABELS[i], key=f"todo_prio_{k}")
        with f3:
            status = st.selectbox("狀態", TODO_STATUS, index=TODO_STATUS.index(status_default), key=f"todo_status_{k}")
        with f4:
            due = st.date_input("到期日（可留空）", value=due_default, key=f"todo_due_{k}")
        submitted = st.form_submit_button("確認儲存" if is_edit else "確認新增", type="primary")

    if st.button("取消", key=f"todo_cancel_{k}"):
        close_form(MODE)
        st.rerun()

    if submitted:
        if not title.strip():
            st.error("標題不得為空")
            return
        due_str = due.strftime(DATE_FORMAT) if due else None
        if is_edit:
            execute(
                """UPDATE 待辦 SET 標題=?, 內容=?, 專案_id=?, 優先順序=?, 到期日=?,
                       更新時間=datetime('now','localtime') WHERE id=?""",
                (title.strip(), content.strip() or None, project_id, priority, due_str, sel_id),
            )
            if status != current["狀態"]:
                set_todo_status(sel_id, status)          # 狀態變更走統一函數，完成時間才會正確
            st.session_state["todo_msg"] = "已儲存"
        else:
            new_id = execute(
                """INSERT INTO 待辦 (標題, 內容, 專案_id, 來源類型, 優先順序, 到期日)
                   VALUES (?,?,?,'手動',?,?)""",
                (title.strip(), content.strip() or None, project_id, priority, due_str),
            )
            if status != "待辦":
                set_todo_status(new_id, status)
            st.session_state[SEL] = new_id
            st.session_state["todo_msg"] = "新增成功"
        close_form(MODE)
        st.rerun()
