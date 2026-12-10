# services/scanner.py - 專案掃描：掃 SCAN_ROOT，把專案寫進「專案主檔」
#
# 核心原則（設計原則 1）：掃描只更新「自動」欄位，絕不覆蓋手填的 分類／歸屬／狀態／下一步／優先順序／備註。
# 專案名稱雖然是自動，但可手改：只有「還是空的或等於專案代號」時才會被掃描更新。

import os
import re
import subprocess

from config import (
    SCAN_MAX_DEPTH, SCAN_PROJECT_MARKERS, SCAN_EXCLUDE_DIRS,
    SCAN_CODE_EXTENSIONS, PROJECT_STATUS_DEFAULT, PRIORITY_DEFAULT,
)
from database.db import get_conn
from modules.timeutil import now_str, epoch_to_local, to_local_minute
from modules.sync_log import log_start, log_finish
from services.settings import get_scan_root


# ===== 1. 找出專案資料夾 =====
def find_projects(root: str = None, max_depth: int = SCAN_MAX_DEPTH) -> list:
    """
    走訪 root，回傳所有專案資料夾路徑。
    root 沒給＝用目前生效的掃描根目錄（設定頁＞config_local.py＞config.py）。
    規則：資料夾內有任一標記檔（CLAUDE.md/.git/main.py/app.py/config.py）就算專案，
    找到後不再往下鑽（避免把子資料夾 pages/、modules/ 也當成專案）。
    root 本身有標記檔時不算（它是容器，不是專案）。
    """
    found = []
    root = root or get_scan_root()
    if not os.path.isdir(root):
        return found
    exclude = {d.lower() for d in SCAN_EXCLUDE_DIRS}
    root = os.path.normpath(root)
    base_depth = root.rstrip(os.sep).count(os.sep)

    for dirpath, dirnames, _ in os.walk(root):
        depth = dirpath.rstrip(os.sep).count(os.sep) - base_depth
        # ⚠️ 原地修改 dirnames 才能讓 os.walk 跳過這些資料夾
        dirnames[:] = sorted(d for d in dirnames if d.lower() not in exclude)
        if depth >= 1 and _is_project_dir(dirpath):
            found.append(dirpath)
            dirnames[:] = []          # 專案內部不再往下掃
            continue
        if depth >= max_depth:
            dirnames[:] = []
    return found


def _is_project_dir(path: str) -> bool:
    return any(os.path.exists(os.path.join(path, m)) for m in SCAN_PROJECT_MARKERS)


# ===== 2. 讀 CLAUDE.md =====
def _read_text(path: str) -> str:
    """⚠️ Windows 檔案常帶 BOM，一律用 utf-8-sig；壞掉的字元略過"""
    try:
        with open(path, "r", encoding="utf-8-sig", errors="ignore") as f:
            return f.read()
    except OSError:
        return ""


def parse_claude_md(text: str) -> dict:
    """
    從 CLAUDE.md 擷取：專案名稱、完成度、port。
    找不到就回傳 None，由呼叫端決定要不要用預設值。
    """
    info = {"name": None, "progress": None, "port": None}
    if not text:
        return info

    # --- 專案名稱：表格「| 專案名稱 | xxx |」→「專案名稱：xxx」→ 第一個 H1 ---
    m = re.search(r"^\|\s*\**專案名稱\**\s*\|\s*([^|\n]+?)\s*\|", text, re.M)
    if not m:
        m = re.search(r"專案名稱\**\s*[：:]\s*([^\n]+)", text)
    if m:
        info["name"] = m.group(1).strip().strip("*`").strip()
    else:
        m = re.search(r"^#\s+(.+)$", text, re.M)
        if m:
            info["name"] = m.group(1).strip()

    # --- 完成度：只看「完成度」章節裡的表格列，✅ 比例 ---
    info["progress"] = _progress_from_text(text)

    # --- port ---
    m = re.search(r"^\|\s*\**[Pp]ort\**\s*\|\s*`?(\d{4,5})`?", text, re.M)
    if not m:
        m = re.search(r"[Pp]ort\s*[：:=]\s*`?(\d{4,5})", text)
    if m:
        info["port"] = int(m.group(1))
    return info


def _progress_from_text(text: str):
    """找標題含「完成度」的章節，數章節內表格列的 ✅ 與 ❌（沒有章節就整份文件數）"""
    sections = re.split(r"^#{1,6}\s+", text, flags=re.M)
    target = ""
    for sec in sections:
        first_line = sec.split("\n", 1)[0]
        if "完成度" in first_line:
            target = sec
            break
    if not target:
        target = text
    done = fail = 0
    for line in target.splitlines():
        if line.lstrip().startswith("|"):
            done += line.count("✅")
            fail += line.count("❌")
    total = done + fail
    if total == 0:
        return None
    return round(done * 100 / total)


def parse_port_from_config(text: str):
    """從 config.py 找 PROJECT_PORT = 8510 或 port = 8510"""
    m = re.search(r"^(?:PROJECT_PORT|PORT|port)\s*=\s*(\d{4,5})", text, re.M)
    return int(m.group(1)) if m else None


# ===== 3. git 與檔案時間 =====
def last_commit_time(path: str):
    """git log 最後一筆的 commit 時間（本地時間字串）；不是 git 專案或沒裝 git 回傳 None"""
    if not os.path.isdir(os.path.join(path, ".git")):
        return None
    try:
        r = subprocess.run(
            ["git", "-C", path, "log", "-1", "--format=%cI"],
            capture_output=True, encoding="utf-8", timeout=10,    # ⚠️ 指定 encoding 避免中文亂碼
        )
        out = (r.stdout or "").strip()
        return to_local_minute(out) if r.returncode == 0 and out else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def latest_code_mtime(path: str):
    """專案內程式檔（SCAN_CODE_EXTENSIONS）最新的修改時間（本地時間字串）"""
    exclude = {d.lower() for d in SCAN_EXCLUDE_DIRS}
    exts = {e.lower() for e in SCAN_CODE_EXTENSIONS}
    newest = 0.0
    for dirpath, dirnames, filenames in os.walk(path):
        dirnames[:] = [d for d in dirnames if d.lower() not in exclude]
        for fn in filenames:
            if os.path.splitext(fn)[1].lower() in exts:
                try:
                    newest = max(newest, os.path.getmtime(os.path.join(dirpath, fn)))
                except OSError:
                    continue
    return epoch_to_local(newest) if newest else None


# ===== 4. 掃描單一專案 =====
def scan_one(path: str) -> dict:
    """回傳這個專案的所有自動欄位"""
    folder = os.path.basename(path.rstrip("\\/"))
    claude_path = os.path.join(path, "CLAUDE.md")
    has_claude = os.path.exists(claude_path)
    cinfo = parse_claude_md(_read_text(claude_path)) if has_claude else {"name": None, "progress": None, "port": None}

    port = cinfo["port"]
    cfg_path = os.path.join(path, "config.py")
    if port is None and os.path.exists(cfg_path):
        port = parse_port_from_config(_read_text(cfg_path))

    return {
        "folder":   folder,
        "path":     path,
        "name":     cinfo["name"],
        "progress": cinfo["progress"] if cinfo["progress"] is not None else 0,
        "port":     port,
        "has_claude": 1 if has_claude else 0,
        "has_git":    1 if os.path.isdir(os.path.join(path, ".git")) else 0,
        "last_commit": last_commit_time(path),
        "last_mtime":  latest_code_mtime(path),
    }


# ===== 5. 寫入資料庫（只更新自動欄位）=====
def _unique_code(conn, folder: str, path: str) -> str:
    """專案代號 UNIQUE：資料夾同名但路徑不同時，加上上層資料夾名稱避免衝突"""
    code = folder
    row = conn.execute("SELECT 路徑 FROM 專案主檔 WHERE 專案代號=?", (code,)).fetchone()
    if row is None or row["路徑"] == path:
        return code
    parent = os.path.basename(os.path.dirname(path.rstrip("\\/")))
    code = f"{parent}_{folder}"
    n = 2
    while True:
        row = conn.execute("SELECT 路徑 FROM 專案主檔 WHERE 專案代號=?", (code,)).fetchone()
        if row is None or row["路徑"] == path:
            return code
        code = f"{parent}_{folder}_{n}"
        n += 1


def upsert_project(conn, info: dict, scan_time: str) -> bool:
    """新增或更新一個專案。回傳 True 表示是新增。"""
    row = conn.execute("SELECT id, 專案代號, 專案名稱 FROM 專案主檔 WHERE 路徑=?", (info["path"],)).fetchone()
    if row is None:
        code = _unique_code(conn, info["folder"], info["path"])
        conn.execute(
            """INSERT INTO 專案主檔
               (專案代號, 專案名稱, 路徑, 狀態, 完成度, 優先順序, port, 有_claude_md, 有_git,
                最後commit時間, 最後異動時間, 掃描時間)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (code, info["name"] or info["folder"], info["path"], PROJECT_STATUS_DEFAULT,
             info["progress"], PRIORITY_DEFAULT, info["port"], info["has_claude"], info["has_git"],
             info["last_commit"], info["last_mtime"], scan_time),
        )
        return True

    # ⚠️ 只動自動欄位。專案名稱只有「還沒被手改過」（空的或等於代號）才更新
    new_name = row["專案名稱"]
    if (not new_name or new_name == row["專案代號"]) and info["name"]:
        new_name = info["name"]
    conn.execute(
        """UPDATE 專案主檔 SET 專案名稱=?, 完成度=?, port=?, 有_claude_md=?, 有_git=?,
               最後commit時間=?, 最後異動時間=?, 掃描時間=?, 更新時間=datetime('now','localtime')
           WHERE id=?""",
        (new_name, info["progress"], info["port"], info["has_claude"], info["has_git"],
         info["last_commit"], info["last_mtime"], scan_time, row["id"]),
    )
    return False


# ===== 6. 對外主函數 =====
def scan_projects(root: str = None) -> dict:
    """
    掃描並寫入資料庫，回傳 {"processed": n, "added": n, "error": ""}。
    root 沒給＝用目前生效的掃描根目錄（設定頁＞config_local.py＞config.py）。
    掃描根目錄不存在時視為失敗（例如在另一台沒有 D:\\work 的電腦上跑）。
    """
    root = root or get_scan_root()
    log_id = log_start("專案掃描")
    processed = added = 0
    error = ""
    try:
        if not os.path.isdir(root):
            raise FileNotFoundError(f"掃描根目錄不存在：{root}")
        scan_time = now_str()
        # ⚠️ 掃硬碟、跑 git 很慢：先全部掃完（不開資料庫連線），再一次短交易寫入，
        #    不然整個掃描期間都握著寫入鎖，別的分頁／DB Browser 會 database is locked
        infos = [scan_one(path) for path in find_projects(root)]
        conn = get_conn()
        try:
            for info in infos:
                if upsert_project(conn, info, scan_time):
                    added += 1
                processed += 1
            conn.commit()
        finally:
            conn.close()
    except Exception as e:          # 失敗也要寫進同步紀錄，不要讓畫面崩潰
        error = f"{type(e).__name__}: {e}"
    log_finish(log_id, processed, added, error)
    return {"processed": processed, "added": added, "error": error}
