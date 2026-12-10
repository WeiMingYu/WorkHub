# database/db_schema.py - workhub 資料表定義（v0.2）
# v0.7 新增「記事」表：記事可帶提醒時間（小鬧鐘）、重複規則、貪睡、釘選、標籤
# v0.5 新增「通知紀錄」表：LINE 推播的去重與紀錄（同一件事一天只發一次、失敗可追查）
# 先確認欄位完整，再執行此檔：python database/db_schema.py
# 重建資料庫：python database/db_schema.py --reset（會刪掉 workhub.db，請先備份）
#
# v0.3 新增（信件分析升級）：
#   - 新表「信件規則」：寄件者網域／email／主旨關鍵字 → 直接定分類與重要性（規則先行，不靠小模型亂判）
#   - 信件摘要新欄位：分類來源（手動／規則／Gmail標籤／AI）、判斷理由、規則_id
#   - 舊資料庫自動補欄位（init_db 啟動時執行，不會動到既有資料）
#
# v0.2 相對於設計文件 v0.1 的修正：
#   1. 優先順序全站統一 INTEGER（1 高 / 2 中 / 3 低）
#   2. 專案主檔狀態預設「未分類」，並列入合法選項
#   3. 行程事件新增「已取消」，Google 同步時被取消的行程不會變成幽靈行程
#   4. 時間一律存本地時間（Asia/Taipei），由同步程式負責轉換
#   5. 信件摘要新增「轉待辦_id」，可反查這封信轉成哪一筆待辦

import os
import sys
import sqlite3

# ⚠️ 直接 python database/db_schema.py 執行時，要先把專案根目錄加進 sys.path 才找得到 config
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import DB_PATH, PROJECT_STATUS_DEFAULT, PRIORITY_DEFAULT, MAIL_STATUS_DEFAULT


def _ensure_columns(cur, table: str, columns: dict):
    """舊資料庫缺欄位就 ALTER TABLE ADD COLUMN（只加不刪，既有資料不動，重複執行安全）"""
    existing = {row[1] for row in cur.execute(f"PRAGMA table_info({table})")}
    for name, definition in columns.items():
        if name not in existing:
            cur.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
            print(f"[MIGRATE] {table} 新增欄位 {name}")


def init_db(db_path: str = DB_PATH):
    """初始化所有資料表（IF NOT EXISTS，重複執行安全）"""
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA journal_mode=WAL")      # 建庫就設 WAL（寫進檔案，之後一直有效）
    conn.execute("PRAGMA foreign_keys=ON")
    cur = conn.cursor()

    # ===== 1. 專案主檔 =====
    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS 專案主檔 (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            專案代號        TEXT    NOT NULL UNIQUE,                 -- 自動：資料夾名稱
            專案名稱        TEXT,                                    -- 自動：CLAUDE.md，可手改
            路徑            TEXT    NOT NULL,                        -- 自動：完整路徑
            分類            TEXT,                                    -- 手動：開發/工具/爬蟲/AI/學習
            歸屬            TEXT,                                    -- 手動：自己/前公司/客戶
            狀態            TEXT    NOT NULL DEFAULT '{PROJECT_STATUS_DEFAULT}',  -- 手動
            完成度          INTEGER NOT NULL DEFAULT 0,              -- 自動：0～100
            下一步          TEXT,                                    -- 手動
            優先順序        INTEGER NOT NULL DEFAULT {PRIORITY_DEFAULT},  -- 手動：1 最高
            port            INTEGER,                                 -- 自動
            有_claude_md    INTEGER NOT NULL DEFAULT 0,              -- 自動：0/1
            有_git          INTEGER NOT NULL DEFAULT 0,              -- 自動：0/1
            最後commit時間  TEXT,                                    -- 自動：本地時間
            最後異動時間    TEXT,                                    -- 自動：程式檔最新修改時間
            掃描時間        TEXT,                                    -- 自動：最後一次掃描
            備註            TEXT,                                    -- 手動
            建立時間        TEXT    DEFAULT (datetime('now','localtime')),
            更新時間        TEXT    DEFAULT (datetime('now','localtime')),
            CHECK (優先順序 BETWEEN 1 AND 3),
            CHECK (完成度 BETWEEN 0 AND 100)
        )
    """)

    # ===== 2. 待辦 =====
    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS 待辦 (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            標題        TEXT    NOT NULL,
            內容        TEXT,
            專案_id     INTEGER REFERENCES 專案主檔(id) ON DELETE SET NULL,   -- 可空，日常雜事不掛專案
            來源類型    TEXT    NOT NULL DEFAULT '手動',          -- 手動/信件/行程/記事
            來源_id     INTEGER,                                  -- 信件摘要.id 或 行程事件.id，可回查
            優先順序    INTEGER NOT NULL DEFAULT {PRIORITY_DEFAULT},          -- 1 高 / 2 中 / 3 低
            狀態        TEXT    NOT NULL DEFAULT '待辦',          -- 待辦/進行中/完成/取消
            到期日      TEXT,                                     -- YYYY-MM-DD
            完成時間    TEXT,                                     -- 狀態改為完成時自動寫入
            建立時間    TEXT    DEFAULT (datetime('now','localtime')),
            更新時間    TEXT    DEFAULT (datetime('now','localtime')),
            CHECK (優先順序 BETWEEN 1 AND 3)
        )
    """)

    # ===== 3. 行程事件 =====
    cur.execute("""
        CREATE TABLE IF NOT EXISTS 行程事件 (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            google_event_id TEXT    UNIQUE,                       -- 手動新增的事件為空（UNIQUE 允許多個 NULL）
            日曆名稱        TEXT,
            標題            TEXT    NOT NULL,
            說明            TEXT,
            地點            TEXT,
            開始時間        TEXT    NOT NULL,                     -- YYYY-MM-DD HH:MM（本地時間）
            結束時間        TEXT,
            全天            INTEGER NOT NULL DEFAULT 0,           -- 0/1
            已取消          INTEGER NOT NULL DEFAULT 0,           -- 0/1；Google 端取消或刪除的行程
            專案_id         INTEGER REFERENCES 專案主檔(id) ON DELETE SET NULL,
            來源            TEXT    NOT NULL DEFAULT 'google',    -- google/手動
            同步時間        TEXT,
            建立時間        TEXT    DEFAULT (datetime('now','localtime')),
            更新時間        TEXT    DEFAULT (datetime('now','localtime'))
        )
    """)

    # ===== 4. 信件摘要 =====
    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS 信件摘要 (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            gmail_message_id TEXT    NOT NULL UNIQUE,
            gmail_thread_id  TEXT,                                -- 同一串對話
            寄件者           TEXT,                                -- 顯示名稱
            寄件者email      TEXT,
            主旨             TEXT,
            收信時間         TEXT,                                -- 本地時間
            片段             TEXT,                                -- Gmail snippet（約前 200 字）
            AI摘要           TEXT,                                -- LM Studio 產生，一到三句
            AI分類           TEXT,                                -- 需回覆/待辦/通知/廣告/其他
            重要性           TEXT,                                -- 高/中/低（AI 判斷，可手改）
            處理狀態         TEXT    NOT NULL DEFAULT '{MAIL_STATUS_DEFAULT}',  -- 未處理/已轉待辦/已封存/略過
            分類來源         TEXT,                                -- v0.3：手動／規則／Gmail標籤／AI（優先序依序遞減）
            判斷理由         TEXT,                                -- v0.3：為什麼這樣分（規則名稱、Gmail 標籤或 AI 一句話理由）
            收件者           TEXT,                                -- v0.9：To 標頭原文
            副本             TEXT,                                -- v0.9：Cc 標頭原文
            規則_id          INTEGER,                             -- v0.3：命中的 信件規則.id（規則刪除後保留舊值，僅供回查）
            轉待辦_id        INTEGER REFERENCES 待辦(id) ON DELETE SET NULL,   -- v0.2 新增：反查轉出的待辦
            專案_id          INTEGER REFERENCES 專案主檔(id) ON DELETE SET NULL,
            gmail標籤        TEXT,                                -- 逗號分隔
            同步時間         TEXT,
            建立時間         TEXT    DEFAULT (datetime('now','localtime')),
            更新時間         TEXT    DEFAULT (datetime('now','localtime'))
        )
    """)

    # ===== 5. 同步紀錄 =====
    cur.execute("""
        CREATE TABLE IF NOT EXISTS 同步紀錄 (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            類型        TEXT    NOT NULL,                         -- 專案掃描/Gmail/日曆/AI摘要
            開始時間    TEXT,
            結束時間    TEXT,
            處理筆數    INTEGER DEFAULT 0,
            新增筆數    INTEGER DEFAULT 0,
            狀態        TEXT,                                     -- 成功/失敗
            錯誤訊息    TEXT
        )
    """)

    # ===== 6. 信件規則（v0.3）=====
    cur.execute("""
        CREATE TABLE IF NOT EXISTS 信件規則 (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            規則名稱    TEXT    NOT NULL,
            比對類型    TEXT    NOT NULL,                         -- 網域／寄件者／主旨關鍵字
            比對值      TEXT    NOT NULL,                         -- 例如 social.example.com／a@example.com／發票
            分類        TEXT    NOT NULL,                         -- 需回覆／待辦／通知／廣告／其他
            重要性      TEXT    NOT NULL,                         -- 高／中／低
            處理動作    TEXT    NOT NULL DEFAULT '無',            -- 無／略過／封存（命中時自動處理，只作用在「未處理」的信）
            啟用        INTEGER NOT NULL DEFAULT 1,               -- 0/1
            備註        TEXT,
            建立時間    TEXT    DEFAULT (datetime('now','localtime')),
            更新時間    TEXT    DEFAULT (datetime('now','localtime'))
        )
    """)

    # ===== 7. 舊資料庫升級：補欄位（IF NOT EXISTS 不會幫已存在的表加欄位，要自己 ALTER）=====
    _ensure_columns(cur, "信件摘要", {
        "分類來源": "TEXT",
        "判斷理由": "TEXT",
        "規則_id":  "INTEGER",
        "收件者":   "TEXT",     # v0.9：To 標頭（用來判斷是直接寄給我還是副本）
        "副本":     "TEXT",     # v0.9：Cc 標頭
    })

    # ===== 8. 索引（首頁「今天」的查詢會用到）=====
    # ===== 7. 通知紀錄（v0.5）=====
    cur.execute("""
        CREATE TABLE IF NOT EXISTS 通知紀錄 (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            類型        TEXT NOT NULL,                 -- 晨間簡報／行程提醒／緊急事項／測試
            去重鍵      TEXT NOT NULL,                 -- 例：morning:2026-11-23、event:12:2026-11-23 14:00
            內容        TEXT,
            管道        TEXT NOT NULL DEFAULT 'LINE',
            狀態        TEXT NOT NULL,                 -- 已送出／模擬／失敗
            錯誤訊息    TEXT,
            發送時間    TEXT DEFAULT (datetime('now','localtime'))
        )
    """)

    # ===== 8. 記事（v0.7）：一則記事可以帶提醒時間（＝小鬧鐘），同時出現在行程頁與今天頁 =====
    cur.execute("""
        CREATE TABLE IF NOT EXISTS 記事 (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            標題        TEXT    NOT NULL,
            內容        TEXT,
            標籤        TEXT,                                     -- 逗號分隔，例如：想法,採購
            釘選        INTEGER NOT NULL DEFAULT 0,               -- 0/1；釘選的記事排最上面
            專案_id     INTEGER REFERENCES 專案主檔(id) ON DELETE SET NULL,
            提醒時間    TEXT,                                     -- YYYY-MM-DD HH:MM（本地時間）；重複提醒響過後會自動推到下一次
            重複        TEXT    NOT NULL DEFAULT '不重複',        -- 不重複／每天／平日／每週／每月
            每月日      INTEGER,                                  -- 每月重複的「原定幾號」（31 號遇到小月取月底後，下個月還是回到 31）
            提醒狀態    TEXT    NOT NULL DEFAULT '無',            -- 無／待響／已響／完成／已過期
            貪睡到      TEXT,                                     -- YYYY-MM-DD HH:MM；有值時以它為準，響過就清空
            完成時間    TEXT,
            建立時間    TEXT    DEFAULT (datetime('now','localtime')),
            更新時間    TEXT    DEFAULT (datetime('now','localtime')),
            CHECK (釘選 IN (0, 1))
        )
    """)

    # ===== 設定（v0.8：在畫面上改的設定；機密如 LINE token 不放這裡）=====
    cur.execute("""
        CREATE TABLE IF NOT EXISTS 設定 (
            鍵        TEXT PRIMARY KEY,
            值        TEXT,                                       -- JSON 字串
            更新時間  TEXT DEFAULT (datetime('now','localtime'))
        )
    """)

    cur.execute("CREATE INDEX IF NOT EXISTS idx_記事_提醒 ON 記事(提醒狀態, 提醒時間)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_待辦_狀態_到期 ON 待辦(狀態, 到期日)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_行程_開始 ON 行程事件(開始時間)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_信件_狀態 ON 信件摘要(處理狀態, AI分類)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_專案_狀態 ON 專案主檔(狀態, 優先順序)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_信件_收信時間 ON 信件摘要(收信時間)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_通知_去重 ON 通知紀錄(去重鍵, 狀態)")

    conn.commit()
    conn.close()
    print(f"[OK] 資料庫初始化完成：{db_path}")


def reset_db(db_path: str = DB_PATH):
    """刪除並重建資料庫（開發階段用；上線後請改用逐步修補）"""
    for suffix in ("", "-wal", "-shm"):
        p = db_path + suffix
        if os.path.exists(p):
            os.remove(p)
    init_db(db_path)


if __name__ == "__main__":
    if "--reset" in sys.argv:
        reset_db()
    else:
        init_db()
