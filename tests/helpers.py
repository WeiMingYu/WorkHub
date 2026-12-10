# tests/helpers.py - 測試共用：暫存資料庫、假專案目錄樹、種子資料、勾稽輸出
# ⚠️ setup() 必須在 import config 之前呼叫（它設 WORKHUB_DB_PATH，讓測試永遠不碰真實資料庫）

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAIN = ROOT / "main.py"
_TMP = None


def setup() -> Path:
    """用暫存資料庫、切到專案根目錄、準備假專案目錄樹；回傳暫存資料夾"""
    global _TMP
    if _TMP is None:
        _TMP = Path(tempfile.mkdtemp(prefix="workhub_test_"))
        os.environ["WORKHUB_DB_PATH"] = str(_TMP / "test.db")
        sys.path.insert(0, str(ROOT))
        os.chdir(ROOT)
        make_fakework(_TMP / "fakework")
    return _TMP


def make_fakework(base: Path):
    """假的 D:\\work：有專案、有該被排除的 venv／node_modules、有 .git（找得到 git 才建）"""
    shutil.rmtree(base, ignore_errors=True)
    scraper = base / "dev" / "demo_scraper"
    scraper.mkdir(parents=True)
    (scraper / "CLAUDE.md").write_text(
        "# demo_scraper 專案說明\n## 一、專案基本資訊\n| 項目 | 內容 |\n|---|---|\n"
        "| 專案名稱 | Demo Scraper |\n| Port | 8506 |\n## 二、目前完成度\n| 功能 | 狀態 |\n|---|---|\n"
        "| 爬取 | ✅ |\n| 篩選 | ✅ |\n| 匯出 | ❌ |\n| 排程 | ❌ |\n", encoding="utf-8")
    app = base / "dev" / "clients" / "demo_app"
    (app / "pages").mkdir(parents=True)
    (app / "main.py").write_text("print('hi')\n", encoding="utf-8")
    (app / "config.py").write_text("PROJECT_PORT = 8599\n", encoding="utf-8")
    tool = base / "tool"
    (tool / "node_modules" / "x").mkdir(parents=True)
    (tool / "app.py").write_text("print('tool')\n", encoding="utf-8")
    (tool / "node_modules" / "x" / "main.py").write_text("print('skip me')\n", encoding="utf-8")
    (base / "dev" / "venv" / "lib").mkdir(parents=True)
    (base / "dev" / "venv" / "main.py").write_text("print('skip me')\n", encoding="utf-8")
    (base / "notes").mkdir()
    (base / "notes" / "readme.txt").write_text("not a project\n", encoding="utf-8")
    if shutil.which("git"):
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
        for cmd in (["git", "init", "-q"], ["git", "add", "."], ["git", "commit", "-qm", "init"]):
            subprocess.run(cmd, cwd=scraper, env=env, capture_output=True)


def seed():
    """重建資料庫並放入固定的種子資料（專案、待辦、信件、行程）"""
    import datetime
    import sqlite3
    import config
    from database.db_schema import reset_db
    from services import scanner
    reset_db()
    scanner.scan_projects(str(_TMP / "fakework"))
    c = sqlite3.connect(config.DB_PATH)
    c.execute("update 專案主檔 set 狀態='進行中', 優先順序=1, 下一步='補匯出', 最後異動時間='2026-10-01 10:00:00' where 專案代號='demo_scraper'")
    c.execute("update 專案主檔 set 狀態='進行中', 優先順序=2 where 專案代號='demo_app'")
    c.execute("insert into 待辦 (標題,內容,專案_id,優先順序,到期日) values ('逾期的事','x',1,1,'2026-11-01')")
    c.execute("insert into 待辦 (標題,優先順序,到期日) values ('今天到期','2',date('now','+8 hours'))")
    c.execute("insert into 待辦 (標題) values ('沒有到期日')")
    c.execute("insert into 信件摘要 (gmail_message_id,寄件者,寄件者email,主旨,收信時間,片段,AI摘要,AI分類,重要性) values ('a','王','w@x','報價','2026-11-23 09:00:00','請回','請確認報價','需回覆','高')")
    c.execute("insert into 信件摘要 (gmail_message_id,寄件者,寄件者email,主旨,收信時間,片段) values ('b','李','l@x','未摘要的信','2026-11-22 09:00:00','hello')")
    t = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=8)).strftime("%Y-%m-%d")
    c.execute("insert into 行程事件 (標題,開始時間,結束時間,全天,來源,日曆名稱) values ('今天的會議',?,?,0,'手動','手動')", (t + " 14:00", t + " 15:00"))
    c.execute("insert into 行程事件 (google_event_id,標題,開始時間,結束時間,全天,來源,日曆名稱) values ('g1','Google 行程',?,?,0,'google','我的')", (t + " 10:00", t + " 11:00"))
    c.commit()
    c.close()
