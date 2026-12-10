# services/settings.py - 在畫面上改的設定（存 SQLite「設定」表，值是 JSON）
# 優先順序：畫面設定（本表）＞ config_local.py ＞ config.py。「還原預設」＝刪掉本表對應的鍵。
# ⚠️ 機密（LINE token、API key）不放這裡，仍然只放 config_local.py／環境變數。

import json

from database.db import query_one, execute

# 目前支援的鍵
KEY_AI_OVERRIDES = "ai_provider_overrides"      # {引擎名稱: {欄位: 值}}
KEY_AI_ORDER     = "ai_provider_order"          # [引擎名稱, ...]
KEY_AI_LOCAL     = "ai_summary_local_only"      # bool
KEY_SCAN_ROOT    = "scan_root"                  # 專案掃描根目錄（字串；沒設＝用 config 的 SCAN_ROOT）
KEY_PROFILE      = "profile"                    # {name, title, signature, tone, background}
ALL_KEYS = (KEY_AI_OVERRIDES, KEY_AI_ORDER, KEY_AI_LOCAL, KEY_SCAN_ROOT)   # 還原預設只清「系統設定」，不動個人資料


def get_scan_root() -> str:
    """目前生效的掃描根目錄：畫面設定（本表）＞ config_local.py ＞ config.py"""
    import config
    stored = get_setting(KEY_SCAN_ROOT, "")
    return str(stored).strip() or str(getattr(config, "SCAN_ROOT", "") or "")


def get_setting(key: str, default=None):
    """讀設定；沒有、壞掉、資料庫還沒建好都回傳 default（呼叫端不用處理例外）"""
    try:
        row = query_one("SELECT 值 FROM 設定 WHERE 鍵 = ?", (key,))
        if row is None or row["值"] is None:
            return default
        return json.loads(row["值"])
    except Exception:
        return default


def set_setting(key: str, value) -> None:
    execute(
        """INSERT INTO 設定 (鍵, 值, 更新時間) VALUES (?, ?, datetime('now','localtime'))
           ON CONFLICT(鍵) DO UPDATE SET 值 = excluded.值, 更新時間 = excluded.更新時間""",
        (key, json.dumps(value, ensure_ascii=False)))


def delete_setting(key: str) -> None:
    execute("DELETE FROM 設定 WHERE 鍵 = ?", (key,))


def reset_all() -> None:
    """還原預設：刪掉所有畫面設定，回到 config／config_local 的值"""
    for k in ALL_KEYS:
        delete_setting(k)


# ===== 個人資料（v0.8.2 基本欄位；v0.9 加信箱／重要的人／作息／慣例）=====
import re

TEXT_FIELDS = ("name", "title", "signature", "tone", "background", "habits", "work_start", "work_end")
PROFILE_FIELDS = TEXT_FIELDS                      # 相容舊名稱
WEEKDAY_NAMES = ["週一", "週二", "週三", "週四", "週五", "週六", "週日"]
_TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def _norm_time(v) -> str:
    """'9:00' → '09:00'；格式不對回傳空字串（＝沒設定）"""
    m = _TIME_RE.match(str(v or "").strip())
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else ""


def parse_emails(text) -> list:
    """一行一個（也接受逗號、空白分隔）；轉小寫、去重、必須含 @"""
    items = text if isinstance(text, (list, tuple)) else re.split(r"[\s,;，；]+", str(text or ""))
    out = []
    for x in items:
        x = str(x).strip().lower()
        if "@" in x and x not in out:
            out.append(x)
    return out


def parse_vips(text) -> list:
    """每行：「對象｜備註」，對象可以是完整信箱、@網域、網域、或寄件者名稱的一部分；備註可省略"""
    if isinstance(text, (list, tuple)):
        return [{"match": str(v.get("match") or "").strip(), "note": str(v.get("note") or "").strip()}
                for v in text if str(v.get("match") or "").strip()]
    out = []
    for line in str(text or "").splitlines():
        parts = re.split(r"[｜|]", line, maxsplit=1)
        match = parts[0].strip()
        if match:
            out.append({"match": match, "note": parts[1].strip() if len(parts) > 1 else ""})
    return out


def vips_to_text(vips: list) -> str:
    return "\n".join(f"{v['match']}｜{v['note']}" if v.get("note") else v["match"] for v in vips)


def get_profile() -> dict:
    """
    個人資料。文字欄位沒填是空字串；emails／vips／workdays 是 list。
    稱呼沒填時退回 config 的 OWNER_NAME（相容舊設定）。
    """
    import config
    raw = get_setting(KEY_PROFILE, {}) or {}
    out = {k: str(raw.get(k) or "").strip() for k in TEXT_FIELDS}
    out["work_start"], out["work_end"] = _norm_time(out["work_start"]), _norm_time(out["work_end"])
    out["emails"] = parse_emails(raw.get("emails") or [])
    out["vips"] = parse_vips(raw.get("vips") or [])
    out["workdays"] = sorted({int(d) for d in (raw.get("workdays") or []) if str(d).isdigit() and 0 <= int(d) <= 6})
    if not out["name"]:
        out["name"] = str(getattr(config, "OWNER_NAME", "") or "").strip()
    return out


def save_profile(values: dict) -> None:
    """儲存個人資料；values 缺的欄位視為空。emails／vips 可傳文字（一行一個）或 list"""
    data = {k: str(values.get(k) or "").strip() for k in TEXT_FIELDS}
    data["work_start"], data["work_end"] = _norm_time(data["work_start"]), _norm_time(data["work_end"])
    data["emails"] = parse_emails(values.get("emails") or [])
    data["vips"] = parse_vips(values.get("vips") or [])
    data["workdays"] = sorted({int(d) for d in (values.get("workdays") or []) if str(d).isdigit() and 0 <= int(d) <= 6})
    set_setting(KEY_PROFILE, data)


def is_profile_set() -> bool:
    """第一次使用的判斷：稱呼和信箱都沒填 ＝ 秘書還不認識你"""
    p = get_profile()
    return bool(p["name"] or p["emails"])


def profile_for_ai() -> str:
    """給 AI 當背景的一段文字；全部沒填回傳空字串。⚠️ 簽名檔、信箱不給 AI（只有判斷用）"""
    p = get_profile()
    lines = []
    if p["name"] or p["title"]:
        lines.append("使用者：" + "、".join(x for x in (p["name"], p["title"]) if x))
    if p["background"]:
        lines.append("工作背景：" + p["background"])
    if p["work_start"] and p["work_end"]:
        days = "、".join(WEEKDAY_NAMES[d] for d in p["workdays"]) if p["workdays"] else "每天"
        lines.append(f"上班時間：{days} {p['work_start']}～{p['work_end']}")
    if p["vips"]:
        lines.append("重要的人：" + "、".join(v["note"] or v["match"] for v in p["vips"][:10]))
    if p["tone"]:
        lines.append("說話／寫信語氣偏好：" + p["tone"])
    if p["habits"]:
        lines.append("我的工作習慣與判斷原則：\n" + p["habits"])
    return "\n".join(lines)
