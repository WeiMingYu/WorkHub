# database/db.py - 統一連線管理

import sqlite3
import pandas as pd
from config import DB_PATH, DB_TIMEOUT

# ===== 1. 取得連線 =====
def get_conn() -> sqlite3.Connection:
    """取得資料庫連線，啟用 WAL 模式與 foreign key 支援"""
    conn = sqlite3.connect(DB_PATH, timeout=DB_TIMEOUT)   # 被鎖住時等待，不要馬上報錯
    conn.execute(f"PRAGMA busy_timeout={int(DB_TIMEOUT * 1000)}")
    conn.row_factory = sqlite3.Row      # 讓結果可用欄位名稱存取
    # WAL 設定會寫進資料庫檔案、之後一直有效（init_db 建庫時就已設定）。
    # ⚠️ 切換模式需要獨占鎖，別的程式正在寫入時會立刻失敗；已經是 WAL 的庫這行不需要鎖，
    #    所以失敗就略過，不要讓整個頁面掛掉
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    except sqlite3.OperationalError:
        pass
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

# ===== 2. 查詢回傳 DataFrame =====
def query_df(sql: str, params: tuple = ()) -> pd.DataFrame:
    """執行 SELECT，回傳 DataFrame"""
    conn = get_conn()
    try:
        return pd.read_sql_query(sql, conn, params=params)
    finally:
        conn.close()

# ===== 3. 查詢單筆 =====
def query_one(sql: str, params: tuple = ()):
    """執行 SELECT，回傳第一筆 sqlite3.Row，沒有資料回傳 None"""
    conn = get_conn()
    try:
        return conn.execute(sql, params).fetchone()
    finally:
        conn.close()

# ===== 4. 執行異動 =====
def execute(sql: str, params: tuple = ()) -> int:
    """執行 INSERT/UPDATE/DELETE，回傳 lastrowid（INSERT）或 rowcount（UPDATE/DELETE）"""
    conn = get_conn()
    try:
        cur = conn.execute(sql, params)
        conn.commit()
        # ⚠️ INSERT 才有 lastrowid；UPDATE/DELETE 回傳 rowcount 比較有用
        if sql.lstrip().upper().startswith("INSERT"):
            return cur.lastrowid
        return cur.rowcount
    finally:
        conn.close()
