# modules/sync_log.py - 同步紀錄（每次掃描／同步的結果寫進「同步紀錄」表）

from database.db import execute, query_df
from modules.timeutil import now_str


# ===== 1. 開始 =====
def log_start(sync_type: str) -> int:
    """寫入一筆開始紀錄，回傳紀錄 id"""
    return execute(
        "INSERT INTO 同步紀錄 (類型, 開始時間, 狀態) VALUES (?, ?, '進行中')",
        (sync_type, now_str()),
    )


# ===== 2. 結束 =====
def log_finish(log_id: int, processed: int, added: int, error: str = ""):
    """更新結束時間、筆數與狀態；有 error 就標記失敗"""
    execute(
        "UPDATE 同步紀錄 SET 結束時間=?, 處理筆數=?, 新增筆數=?, 狀態=?, 錯誤訊息=? WHERE id=?",
        (now_str(), processed, added, "失敗" if error else "成功", error or None, log_id),
    )


# ===== 3. 查詢最近紀錄 =====
def recent_logs(limit: int = 10):
    return query_df("SELECT * FROM 同步紀錄 ORDER BY id DESC LIMIT ?", (limit,))

def last_success_time(sync_type: str):
    """某類型最後一次成功的結束時間，沒有就回傳 None"""
    df = query_df(
        "SELECT 結束時間 FROM 同步紀錄 WHERE 類型=? AND 狀態='成功' ORDER BY id DESC LIMIT 1",
        (sync_type,),
    )
    return None if df.empty else df.iloc[0]["結束時間"]
