# services/calendar_sync.py - Google 日曆同步（只讀）
# 以 google_event_id 去重；被取消／刪除的行程標記「已取消」，不會變成幽靈行程。
# 時間一律轉成本地時間（Asia/Taipei）再存。
# ⚠️ 同步只更新 Google 端的欄位，不碰你手動設定的「專案_id」。

from datetime import timedelta

from config import CALENDAR_PAST_DAYS, CALENDAR_FUTURE_DAYS, CALENDAR_MAX_EVENTS
from database.db import get_conn
from modules.timeutil import now_str, now_local, to_local_minute, date_only_to_range
from modules.sync_log import log_start, log_finish
from services.google_auth import build_service


# ===== 1. 事件轉成資料列 =====
def event_to_row(ev: dict, calendar_name: str):
    """
    Google event → 「行程事件」欄位 dict。
    取消的事件常常沒有 start，回傳 {"google_event_id", "已取消": 1} 讓呼叫端只更新旗標。
    """
    if ev.get("status") == "cancelled":
        return {"google_event_id": ev["id"], "已取消": 1, "cancelled_only": True}

    start, end = ev.get("start", {}), ev.get("end", {})
    if "date" in start:                                   # 全天事件
        s, e = date_only_to_range(start["date"], end.get("date", start["date"]))
        all_day = 1
    elif "dateTime" in start:
        s = to_local_minute(start["dateTime"])
        e = to_local_minute(end["dateTime"]) if "dateTime" in end else None
        all_day = 0
    else:
        return None                                       # 沒有時間資訊，略過

    return {
        "google_event_id": ev["id"],
        "日曆名稱": calendar_name,
        "標題":     ev.get("summary") or "（無標題）",
        "說明":     ev.get("description"),
        "地點":     ev.get("location"),
        "開始時間": s,
        "結束時間": e,
        "全天":     all_day,
        "已取消":   0,
        "cancelled_only": False,
    }


# ===== 2. 寫入（新增或更新）=====
def upsert_event(conn, row: dict, sync_time: str) -> bool:
    """回傳 True 表示新增。取消的事件只更新旗標；不存在的取消事件直接略過。"""
    existing = conn.execute(
        "SELECT id FROM 行程事件 WHERE google_event_id=?", (row["google_event_id"],)
    ).fetchone()

    if row.get("cancelled_only"):
        if existing:
            conn.execute(
                "UPDATE 行程事件 SET 已取消=1, 同步時間=?, 更新時間=datetime('now','localtime') WHERE id=?",
                (sync_time, existing["id"]),
            )
        return False

    if existing is None:
        conn.execute(
            """INSERT INTO 行程事件
               (google_event_id, 日曆名稱, 標題, 說明, 地點, 開始時間, 結束時間, 全天, 已取消, 來源, 同步時間)
               VALUES (?,?,?,?,?,?,?,?,0,'google',?)""",
            (row["google_event_id"], row["日曆名稱"], row["標題"], row["說明"], row["地點"],
             row["開始時間"], row["結束時間"], row["全天"], sync_time),
        )
        return True

    # 不更新 專案_id（手動欄位）；已取消的事件如果又恢復，已取消會被設回 0
    conn.execute(
        """UPDATE 行程事件 SET 日曆名稱=?, 標題=?, 說明=?, 地點=?, 開始時間=?, 結束時間=?,
               全天=?, 已取消=0, 同步時間=?, 更新時間=datetime('now','localtime')
           WHERE id=?""",
        (row["日曆名稱"], row["標題"], row["說明"], row["地點"], row["開始時間"],
         row["結束時間"], row["全天"], sync_time, existing["id"]),
    )
    return False


# ===== 3. 列出日曆與事件 =====
def list_calendars(service) -> list:
    items, token = [], None
    while True:
        resp = service.calendarList().list(pageToken=token).execute()
        items.extend(resp.get("items", []))
        token = resp.get("nextPageToken")
        if not token:
            break
    return items


def list_events(service, calendar_id: str, time_min: str, time_max: str, limit: int) -> list:
    events, token = [], None
    while len(events) < limit:
        resp = service.events().list(
            calendarId=calendar_id, timeMin=time_min, timeMax=time_max,
            singleEvents=True,        # 重複行程展開成一個個實例，每個實例有自己的 id
            showDeleted=True,         # 要拿到被取消的，才能標記「已取消」
            maxResults=min(250, limit - len(events)), pageToken=token,
        ).execute()
        events.extend(resp.get("items", []))
        token = resp.get("nextPageToken")
        if not token:
            break
    return events


# ===== 4. 對外主函數 =====
def sync_calendar(service=None) -> dict:
    """同步 [今天-過去天數, 今天+未來天數] 的行程。service 參數給測試用。"""
    log_id = log_start("日曆")
    processed = added = 0
    error = ""
    try:
        service = service or build_service("calendar", "v3")
        now = now_local()
        # timeMin/timeMax 要帶時區；本地時間 +08:00
        t_min = (now - timedelta(days=CALENDAR_PAST_DAYS)).strftime("%Y-%m-%dT00:00:00+08:00")
        t_max = (now + timedelta(days=CALENDAR_FUTURE_DAYS)).strftime("%Y-%m-%dT23:59:59+08:00")

        # ⚠️ 逐個日曆呼叫 Google API 很慢：先抓完所有事件（不握資料庫寫入鎖），再一次短交易寫入
        rows = []
        for cal in list_calendars(service):
            cal_name = cal.get("summaryOverride") or cal.get("summary") or cal["id"]
            for ev in list_events(service, cal["id"], t_min, t_max, CALENDAR_MAX_EVENTS):
                row = event_to_row(ev, cal_name)
                if row is not None:
                    rows.append(row)

        sync_time = now_str()
        conn = get_conn()
        try:
            for row in rows:
                processed += 1
                if upsert_event(conn, row, sync_time):
                    added += 1
            conn.commit()
        finally:
            conn.close()
    except Exception as e:
        error = f"{type(e).__name__}: {e}"
    log_finish(log_id, processed, added, error)
    return {"processed": processed, "added": added, "error": error}
