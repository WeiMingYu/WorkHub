# modules/timeutil.py - 時間工具：全站一律存「本地時間」(Asia/Taipei)
# ⚠️ Google API 回傳的是帶時區的 RFC3339（例如 2026-11-23T06:00:00Z），一律先轉本地再存

from datetime import datetime, date, timedelta, timezone
from config import TIMEZONE_NAME, DATETIME_FORMAT, MINUTE_FORMAT, DATE_FORMAT

# ===== 1. 本地時區 =====
try:
    from zoneinfo import ZoneInfo
    LOCAL_TZ = ZoneInfo(TIMEZONE_NAME)
except Exception:
    # ⚠️ Windows 沒裝 tzdata 時 ZoneInfo 會失敗；台灣沒有日光節約，固定 +8 即可
    LOCAL_TZ = timezone(timedelta(hours=8))


# ===== 2. 現在時間 =====
def now_local() -> datetime:
    """本地現在時間（不帶時區資訊）"""
    return datetime.now(LOCAL_TZ).replace(tzinfo=None)

def now_str() -> str:
    return now_local().strftime(DATETIME_FORMAT)

def today_str() -> str:
    return now_local().strftime(DATE_FORMAT)


# ===== 3. 轉換 =====
def to_local_minute(rfc3339: str) -> str:
    """RFC3339（可帶 Z 或 +08:00）→ 本地 'YYYY-MM-DD HH:MM'"""
    dt = datetime.fromisoformat(rfc3339.replace("Z", "+00:00"))
    if dt.tzinfo is not None:
        dt = dt.astimezone(LOCAL_TZ).replace(tzinfo=None)
    return dt.strftime(MINUTE_FORMAT)

def epoch_ms_to_local(ms: int) -> str:
    """Gmail internalDate（毫秒）→ 本地 'YYYY-MM-DD HH:MM:SS'"""
    dt = datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc).astimezone(LOCAL_TZ)
    return dt.replace(tzinfo=None).strftime(DATETIME_FORMAT)

def epoch_to_local(ts: float) -> str:
    """檔案 mtime / epoch 秒 → 本地 'YYYY-MM-DD HH:MM:SS'"""
    dt = datetime.fromtimestamp(ts, tz=timezone.utc).astimezone(LOCAL_TZ)
    return dt.replace(tzinfo=None).strftime(DATETIME_FORMAT)

def date_only_to_range(start_date: str, end_date_exclusive: str):
    """
    Google 全天事件：start.date 與「不含」的 end.date。
    回傳 (開始 'YYYY-MM-DD 00:00', 結束 'YYYY-MM-DD 23:59')，結束日要減一天。
    """
    s = datetime.strptime(start_date, DATE_FORMAT)
    e = datetime.strptime(end_date_exclusive, DATE_FORMAT) - timedelta(days=1)
    if e < s:
        e = s
    return s.strftime(DATE_FORMAT) + " 00:00", e.strftime(DATE_FORMAT) + " 23:59"

def days_since(local_str: str):
    """從本地時間字串到現在過了幾天（整數）；空值回傳 None"""
    if not local_str:
        return None
    try:
        fmt = DATETIME_FORMAT if len(local_str) > 16 else MINUTE_FORMAT
        if len(local_str) == 10:
            fmt = DATE_FORMAT
        return (now_local() - datetime.strptime(local_str, fmt)).days
    except ValueError:
        return None
