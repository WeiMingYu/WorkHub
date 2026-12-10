# pages/p4_events.py - 行程（Google 日曆同步 + 手動新增）
# 獨立頁面：有「同步日曆」特殊邏輯。第一版 Google 只讀：
#   Google 來的行程只能改「專案」掛載，不能改標題／時間，也不能刪除（刪了下次同步又會回來）。
#   手動新增的行程可以完整編輯與刪除。

from datetime import datetime, date, time, timedelta

import streamlit as st

from config import MINUTE_FORMAT, DATE_FORMAT
from database.db import query_df, query_one, execute
from modules.timeutil import today_str, now_local
from modules.ui_helpers import (
    BTN_W, DF_W,
    init_state, project_select, clean, render_list, apply_nav, open_form, close_form, show_result,
)
from services.actions import event_to_todo
from services.calendar_sync import sync_calendar
from services.google_auth import google_status
from services.notes import reminders_between, describe_reminder

SEL = "event_selected_id"
MODE = "event_form_mode"
NAV = "event_nav"
RANGES = ["今天", "未來 7 天", "未來 30 天", "過去 7 天", "全部"]


def _range_bounds(label: str):
    """回傳 (起, 迄) 日期字串，None 表示不限"""
    t = now_local().date()
    f = lambda d: d.strftime(DATE_FORMAT)
    return {
        "今天":      (f(t), f(t)),
        "未來 7 天":  (f(t), f(t + timedelta(days=7))),
        "未來 30 天": (f(t), f(t + timedelta(days=30))),
        "過去 7 天":  (f(t - timedelta(days=7)), f(t)),
        "全部":      (None, None),
    }[label]


def _query_events(keyword, range_label, project_filter, show_cancelled):
    sql = """SELECT e.*, p.專案名稱 AS 專案名稱_顯示, p.專案代號 AS 專案代號_顯示
             FROM 行程事件 e LEFT JOIN 專案主檔 p ON p.id = e.專案_id WHERE 1=1"""
    params = []
    start, end = _range_bounds(range_label)
    if start:
        # 行程跨日也算：結束日 >= 範圍起 且 開始日 <= 範圍迄
        sql += " AND substr(COALESCE(e.結束時間, e.開始時間),1,10) >= ? AND substr(e.開始時間,1,10) <= ?"
        params += [start, end]
    if keyword:
        sql += " AND (e.標題 LIKE ? OR e.地點 LIKE ? OR e.說明 LIKE ?)"
        params += [f"%{keyword}%"] * 3
    if project_filter:
        sql += " AND e.專案_id = ?"
        params.append(project_filter)
    if not show_cancelled:
        sql += " AND e.已取消 = 0"
    sql += " ORDER BY e.開始時間, e.id"
    return query_df(sql, tuple(params))


def _time_text(row) -> str:
    start, end = clean(row["開始時間"]), clean(row["結束時間"])
    if row["全天"]:
        return f"{start[:10]} 全天" if start[:10] == end[:10] or not end else f"{start[:10]}～{end[5:10]} 全天"
    if end and end[:10] == start[:10]:
        return f"{start[5:16]}–{end[11:16]}"
    return f"{start[5:16]}" + (f"～{end[5:16]}" if end else "")


def render():
    # ===== 1. 程式功能說明 =====
    st.title("📅 行程")
    st.caption("Google 日曆同步（只讀，時間已轉成台北時間）＋手動新增。Google 來的行程只能掛專案，不能改內容。")

    init_state({SEL: None, MODE: None, NAV: 0, "event_msg": ""})

    sel_id = st.session_state[SEL]
    selected = query_one("SELECT * FROM 行程事件 WHERE id=?", (sel_id,)) if sel_id is not None else None
    has_sel = selected is not None
    can_delete = has_sel and selected["來源"] == "手動"      # Google 來的不能刪

    # ===== 2. 功能列（永遠顯示，disabled 控制）=====
    c1, c2, c3, c4, c5, c6, c7 = st.columns(7)
    sync_clicked = c1.button("🔄 同步日曆", key="event_btn_sync", **BTN_W)
    if c2.button("新增", key="event_btn_add", **BTN_W):
        open_form(MODE, "add")
    if c3.button("編輯", key="event_btn_edit", disabled=not has_sel, **BTN_W):
        open_form(MODE, "edit")
    if c4.button("刪除", key="event_btn_del", disabled=not can_delete, **BTN_W):
        open_form(MODE, "delete")
    if c5.button("轉待辦", key="event_btn_todo", disabled=not has_sel, **BTN_W):
        open_form(MODE, "todo")
    if c6.button("◀ 上一筆", key="event_btn_prev", disabled=not has_sel, **BTN_W):
        st.session_state[NAV] = -1
    if c7.button("下一筆 ▶", key="event_btn_next", disabled=not has_sel, **BTN_W):
        st.session_state[NAV] = 1

    status = google_status()
    if sync_clicked:
        with st.spinner("同步日曆中…（第一次會跳出瀏覽器要你授權）"):
            show_result("日曆同步", sync_calendar())
    elif not status["ready"]:
        st.caption(f"ℹ️ {status['message']}")
    if st.session_state["event_msg"]:
        st.success(st.session_state["event_msg"])
        st.session_state["event_msg"] = ""

    # ===== 3. 料號管理 =====
    # 本頁沒有料號管理，略過

    # ===== 4. 篩選列 =====
    with st.expander("篩選條件", expanded=False):
        f1, f2, f3, f4 = st.columns([2, 2, 2, 1])
        range_label = f1.selectbox("時間範圍", RANGES, index=1, key="event_f_range")
        keyword = f2.text_input("關鍵字（標題／地點／說明）", key="event_f_kw")
        with f3:
            project_filter = project_select("專案", None, key="event_f_proj")
        show_cancelled = f4.checkbox("含已取消", key="event_f_cancel")

    # ===== 5. 資料列表 =====
    df = _query_events(keyword, range_label, project_filter, show_cancelled)
    render_list(
        df,
        [
            ("時間", _time_text, 1.5),
            ("標題", lambda r: ("🚫 " if r["已取消"] else "") + clean(r["標題"]), 3),
            ("地點", "地點", 1.5),
            ("日曆", "日曆名稱", 1.2),
            ("專案", lambda r: clean(r["專案名稱_顯示"]) or clean(r["專案代號_顯示"]), 1.5),
            ("來源", "來源", 0.7),
        ],
        SEL, "event",
    )

    # --- 5b. 同期間的記事提醒（唯讀，到「📝 記事」頁修改）---
    start, end = _range_bounds(range_label)
    nr = reminders_between(start, end)
    if not nr.empty:
        st.markdown(f"**📝 這段期間的記事提醒（{len(nr)} 則）**")
        st.dataframe(
            [{"響鈴": describe_reminder(r), "記事": r["標題"], "標籤": clean(r["標籤"])} for _, r in nr.iterrows()],
            hide_index=True, **DF_W,
        )
        st.caption("提醒由「📝 記事」頁設定；時間到會推 LINE。")

    # ===== 6. 處理選取 =====
    apply_nav(df, SEL, NAV)

    # ===== 7. 顯示已選取提示 =====
    sel_id = st.session_state[SEL]
    current = query_one("SELECT * FROM 行程事件 WHERE id=?", (sel_id,)) if sel_id is not None else None
    if current is not None:
        st.info(f"已選取：{current['開始時間']} {current['標題']}" + ("（已取消）" if current["已取消"] else ""))
        if current["說明"]:
            with st.expander("行程說明", expanded=False):
                st.write(current["說明"])

    # ===== 8. 分隔線 =====
    st.divider()

    # ===== 9. 沒有選取時提示並 return =====
    mode = st.session_state[MODE]
    if mode in ("edit", "delete", "todo") and current is None:
        st.warning("請先選取一筆資料")
        close_form(MODE)
        return
    if mode is None:
        st.caption("按上方「新增」加入手動行程，或選取一筆後操作")
        return

    # ===== 10. 表單區域（新增／編輯／刪除／轉待辦）=====
    if mode == "todo":
        existing = query_one("SELECT id FROM 待辦 WHERE 來源類型='行程' AND 來源_id=?", (sel_id,))
        todo_id = event_to_todo(sel_id)
        st.session_state["event_msg"] = (
            f"這個行程已經轉過待辦了（待辦 #{todo_id}）" if existing else f"已轉成待辦 #{todo_id}，到期日 = 行程日期"
        )
        close_form(MODE)
        st.rerun()

    if mode == "delete":
        st.warning(f"確定要刪除手動行程「{current['標題']}」嗎？")
        d1, d2, _ = st.columns([1, 1, 4])
        if d1.button("確認刪除", key="event_confirm_del", type="primary"):
            execute("DELETE FROM 行程事件 WHERE id=?", (sel_id,))
            st.session_state[SEL] = None
            st.session_state["event_msg"] = "已刪除"
            close_form(MODE)
            st.rerun()
        if d2.button("取消", key="event_cancel_del"):
            close_form(MODE)
            st.rerun()
        return

    is_edit = mode == "edit"
    from_google = is_edit and current["來源"] == "google"
    st.subheader("編輯行程" if is_edit else "新增手動行程")
    if from_google:
        st.caption("🔒 這是 Google 日曆的行程（只讀），只能修改「專案」；其他內容請到 Google 日曆改。")
    k = f"{mode}_{sel_id if is_edit else 'new'}"

    def _parse(s):
        if not s:
            return None
        return datetime.strptime(s, MINUTE_FORMAT)

    s_dt = _parse(current["開始時間"]) if is_edit else now_local().replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    e_dt = (_parse(current["結束時間"]) if is_edit and current["結束時間"] else s_dt + timedelta(hours=1))

    with st.form(f"event_form_{k}"):
        title = st.text_input("標題 *", value=current["標題"] if is_edit else "", disabled=from_google, key=f"event_title_{k}")
        all_day = st.checkbox("全天", value=bool(current["全天"]) if is_edit else False, disabled=from_google, key=f"event_allday_{k}")
        t1, t2, t3, t4 = st.columns(4)
        s_date = t1.date_input("開始日期", value=s_dt.date(), disabled=from_google, key=f"event_sd_{k}")
        s_time = t2.time_input("開始時間", value=s_dt.time(), disabled=from_google, key=f"event_st_{k}")
        e_date = t3.date_input("結束日期", value=e_dt.date(), disabled=from_google, key=f"event_ed_{k}")
        e_time = t4.time_input("結束時間", value=e_dt.time(), disabled=from_google, key=f"event_et_{k}")
        place = st.text_input("地點", value=(current["地點"] or "") if is_edit else "", disabled=from_google, key=f"event_place_{k}")
        desc = st.text_area("說明", value=(current["說明"] or "") if is_edit else "", disabled=from_google, key=f"event_desc_{k}")
        project_id = project_select("專案", current["專案_id"] if is_edit else None, key=f"event_proj_{k}")
        submitted = st.form_submit_button("確認儲存" if is_edit else "確認新增", type="primary")

    if st.button("取消", key=f"event_cancel_{k}"):
        close_form(MODE)
        st.rerun()

    if submitted:
        if from_google:
            execute("UPDATE 行程事件 SET 專案_id=?, 更新時間=datetime('now','localtime') WHERE id=?", (project_id, sel_id))
            st.session_state["event_msg"] = "已儲存專案掛載"
            close_form(MODE)
            st.rerun()
        if not title.strip():
            st.error("標題不得為空")
            return
        if all_day:
            start_str = f"{s_date.strftime(DATE_FORMAT)} 00:00"
            end_str = f"{max(e_date, s_date).strftime(DATE_FORMAT)} 23:59"
        else:
            start_str = datetime.combine(s_date, s_time).strftime(MINUTE_FORMAT)
            end_str = datetime.combine(e_date, e_time).strftime(MINUTE_FORMAT)
            if end_str < start_str:
                st.error("結束時間不能早於開始時間")
                return
        if is_edit:
            execute(
                """UPDATE 行程事件 SET 標題=?, 說明=?, 地點=?, 開始時間=?, 結束時間=?, 全天=?, 專案_id=?,
                       更新時間=datetime('now','localtime') WHERE id=?""",
                (title.strip(), desc.strip() or None, place.strip() or None, start_str, end_str,
                 1 if all_day else 0, project_id, sel_id),
            )
            st.session_state["event_msg"] = "已儲存"
        else:
            new_id = execute(
                """INSERT INTO 行程事件 (日曆名稱, 標題, 說明, 地點, 開始時間, 結束時間, 全天, 專案_id, 來源)
                   VALUES ('手動', ?,?,?,?,?,?,?, '手動')""",
                (title.strip(), desc.strip() or None, place.strip() or None, start_str, end_str,
                 1 if all_day else 0, project_id),
            )
            st.session_state[SEL] = new_id
            st.session_state["event_msg"] = "新增成功"
        close_form(MODE)
        st.rerun()
