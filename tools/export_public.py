# tools/export_public.py - 匯出「可以安心公開」的乾淨副本，並做洩漏掃描
#
# 用法：python tools/export_public.py [--out ../workhub-public] [--clean]
#   1. 複製專案，排除：資料庫、secrets/ 內的憑證、config_local.py、SESSION.md、__pycache__、.git、zip、.env
#   2. 清理文件（CLAUDE.md／VARIABLES.md）裡的個人路徑與稱呼
#        規則來自 tools/export_replacements.txt（不上版控，一行一條）：
#          舊字串=>新字串        取代
#          DELLINE:關鍵字        刪除含關鍵字的整行
#   3. 洩漏掃描：內建常見金鑰格式；另可在 tools/personal_terms.txt（不上版控）一行一個 regex 加自己的個人字串
#      任何命中都會列出來並以非 0 結束，請修正後重跑，通過了再 git init／push
#   ⚠️ 輸出資料夾不含 .git；請在輸出資料夾裡 git init，保持乾淨的歷史（不要在原專案資料夾直接公開）

import argparse
import os
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXCLUDE_DIRS = {"__pycache__", ".git", ".pytest_cache", ".venv", "venv", "node_modules"}
EXCLUDE_FILES = {"config_local.py", "SESSION.md", ".env"}
EXCLUDE_SUFFIXES = (".pyc", ".pyo", ".db", ".sqlite", ".sqlite3", ".zip", ".log")
EXCLUDE_PREFIXES = ("tools/export_replacements.txt", "tools/personal_terms.txt")
KEEP_IN_SECRETS = {"README.txt"}
SANITIZE_FILES = {"CLAUDE.md", "VARIABLES.md"}
TEXT_SUFFIXES = {".py", ".md", ".txt", ".toml", ".yml", ".yaml", ".example", ".cfg", ".ini", ".json", ""}

SECRET_PATTERNS = {
    "LINE userId": r"\bU[0-9a-f]{32}\b",
    "長 token（>=60 英數）": r"[A-Za-z0-9+/=_-]{60,}",
    "Bearer token": r"Bearer\s+[A-Za-z0-9._~+/-]{20,}",
    "Google client secret": r"GOCSPX-[A-Za-z0-9_-]{10,}",
    "Google API key": r"AIza[0-9A-Za-z_-]{30,}",
    "Anthropic key": r"sk-ant-[A-Za-z0-9_-]{10,}",
    "私鑰": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "電子郵件（非範例網域）": r"(?i)[A-Za-z0-9._%+-]+@(?![A-Za-z0-9.-]*example\.(?:com|org|net)\b|x\b|test\.com)[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
}


def _lines(path: Path):
    if not path.exists():
        return []
    return [l.rstrip("\n") for l in path.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]


def should_skip(rel: Path) -> bool:
    parts = rel.parts
    if any(p in EXCLUDE_DIRS for p in parts):
        return True
    if rel.name in EXCLUDE_FILES or rel.name.endswith(EXCLUDE_SUFFIXES) or ".db-" in rel.name:
        return True
    if rel.as_posix() in EXCLUDE_PREFIXES:
        return True
    if parts[0] == "secrets" and rel.name not in KEEP_IN_SECRETS:
        return True
    return False


def copy_tree(out: Path):
    n = 0
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
        for fn in filenames:
            src = Path(dirpath) / fn
            rel = src.relative_to(ROOT)
            if should_skip(rel):
                continue
            dst = out / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            n += 1
    return n


def sanitize(out: Path):
    rules = _lines(ROOT / "tools" / "export_replacements.txt")
    if not rules:
        return 0
    changed = 0
    for name in SANITIZE_FILES:
        p = out / name
        if not p.exists():
            continue
        text = p.read_text(encoding="utf-8")
        new = text
        for r in rules:
            if r.startswith("DELLINE:"):
                key = r[len("DELLINE:"):]
                new = "\n".join(l for l in new.split("\n") if key not in l)
            elif "=>" in r:
                old, rep = r.split("=>", 1)
                new = new.replace(old, rep)
        if new != text:
            p.write_text(new, encoding="utf-8")
            changed += 1
    return changed


def scan(out: Path) -> list:
    terms = _lines(ROOT / "tools" / "personal_terms.txt")
    term_res = [(t, re.compile(t)) for t in terms]
    sec_res = [(k, re.compile(v)) for k, v in SECRET_PATTERNS.items()]
    hits = []
    for p in sorted(out.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        rel = p.relative_to(out).as_posix()
        for i, line in enumerate(text.splitlines(), 1):
            for k, rx in sec_res:
                if rx.search(line):
                    hits.append((rel, i, k, line.strip()[:90]))
            if rel != "LICENSE":                       # LICENSE 的著作權人由你自己決定
                for t, rx in term_res:
                    if rx.search(line):
                        hits.append((rel, i, f"個人字串 /{t}/", line.strip()[:90]))
    return hits


def main() -> int:
    ap = argparse.ArgumentParser(description="匯出可公開的乾淨副本並掃描洩漏")
    ap.add_argument("--out", default=str(ROOT.parent / "workhub-public"))
    ap.add_argument("--clean", action="store_true", help="輸出資料夾已存在時先清空（保留 .git）")
    args = ap.parse_args()
    out = Path(args.out).resolve()
    if out == ROOT or ROOT in out.parents:
        print("輸出資料夾不能在專案資料夾內"); return 2
    if out.exists() and any(out.iterdir()):
        if not args.clean:
            print(f"{out} 已存在且不是空的；加 --clean 先清空（會保留 .git）"); return 2
        for child in out.iterdir():
            if child.name == ".git":
                continue
            shutil.rmtree(child) if child.is_dir() else child.unlink()
    out.mkdir(parents=True, exist_ok=True)
    n = copy_tree(out)
    c = sanitize(out)
    print(f"已複製 {n} 個檔案到 {out}；清理文件 {c} 份")
    hits = scan(out)
    if not (ROOT / "tools" / "personal_terms.txt").exists():
        print("⚠️ 沒有 tools/personal_terms.txt，只做了內建的金鑰掃描；建議建立它列出你的個人字串")
    if hits:
        print(f"\n❌ 發現 {len(hits)} 處可能洩漏，請修正後重跑：")
        for rel, i, kind, line in hits:
            print(f"  {rel}:{i}  [{kind}]  {line}")
        return 1
    print("✅ 洩漏掃描通過。下一步：cd 輸出資料夾 → git init → git add . → 檢查 git status → commit → push")
    return 0


if __name__ == "__main__":
    sys.exit(main())
