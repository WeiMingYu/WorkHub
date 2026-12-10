# services/identity.py - 「使用者是誰」：讓秘書的判斷真的用上個人資料（v0.9）
# 資料來自設定頁的個人資料（services/settings）。這裡只做「判斷」，不呼叫模型，結果固定可預期：
#   1. 信是「直接寄給我」還是「只是副本」（用我的信箱比對 收件者／副本）
#   2. 寄件者是不是「重要的人」（VIP）→ 重要性拉到「高」
#   3. 今天是不是工作日、現在是不是上班時間（推播用）
# ⚠️ 你手動改過的信（分類來源＝手動）和你自己建的規則（分類來源＝規則）一律不動：那是你明確下的指令。

import re
from email.utils import getaddresses

from services import settings as S

VIP_MARK = "🌟重要的人"
CC_MARK = "📋只是副本"
IMPORTANCE_RANK = {"低": 0, "中": 1, "高": 2}


# ===== 1. 收件角色 =====
def _addrs(header) -> set:
    return {a.strip().lower() for _, a in getaddresses([str(header or "")]) if a and "@" in a}


def mail_role(to_header, cc_header, profile: dict = None) -> str:
    """
    '直接'：我在收件者；'副本'：我只在副本；'其他'：兩邊都找不到我（群組信、密件）；
    '未知'：還沒填我的信箱，或這封信沒有收件者資料（舊信、還沒同步過 To／Cc）
    """
    mine = set((profile or S.get_profile())["emails"])
    to, cc = _addrs(to_header), _addrs(cc_header)
    if not mine or not (to or cc):
        return "未知"
    if mine & to:
        return "直接"
    if mine & cc:
        return "副本"
    return "其他"


# ===== 2. 重要的人 =====
def vip_match(email: str, name: str = "", profile: dict = None):
    """寄件者是 VIP 就回傳備註（沒備註回傳比對字串），不是回傳 None。
    比對規則：含 @ → 完整信箱；@網域 或 看起來像網域（有點、沒空白）→ 網域結尾；其他 → 寄件者名稱包含"""
    email = (email or "").strip().lower()
    name = (name or "").strip().lower()
    domain = email.split("@", 1)[1] if "@" in email else ""
    for v in (profile or S.get_profile())["vips"]:
        m = v["match"].strip().lower()
        if not m:
            continue
        if m.startswith("@"):
            hit = domain == m[1:] or domain.endswith("." + m[1:])
        elif "@" in m:
            hit = email == m
        elif "." in m and " " not in m:
            hit = domain == m or domain.endswith("." + m)
        else:
            hit = m in name or m in email
        if hit:
            return v["note"] or v["match"]
    return None


# ===== 3. 套用到信件 =====
def _add_reason(old: str, mark: str) -> str:
    old = old or ""
    return old if mark in old else (old + "｜" if old else "") + mark


def adjust_mail(conn, mail_id: int, profile: dict = None) -> bool:
    """依個人資料微調一封信的重要性與判斷理由；回傳有沒有改。手動分類與規則命中的不動。
    VIP → 重要性至少「高」；只是副本（且不是 VIP）→ 「高」降成「中」。可重複執行（理由不會重複加）。"""
    profile = profile or S.get_profile()
    r = conn.execute(
        "SELECT 寄件者, 寄件者email, 收件者, 副本, 重要性, 判斷理由, 分類來源 FROM 信件摘要 WHERE id=?", (mail_id,)).fetchone()
    if r is None or r["分類來源"] in ("手動", "規則") or r["重要性"] is None:
        return False
    imp, reason = r["重要性"], r["判斷理由"] or ""
    vip = vip_match(r["寄件者email"], r["寄件者"], profile)
    if vip:
        imp = "高"
        reason = _add_reason(reason, f"{VIP_MARK}：{vip}")
    elif mail_role(r["收件者"], r["副本"], profile) == "副本" and imp == "高":
        imp = "中"
        reason = _add_reason(reason, CC_MARK)
    if imp == r["重要性"] and reason == (r["判斷理由"] or ""):
        return False
    conn.execute("UPDATE 信件摘要 SET 重要性=?, 判斷理由=? WHERE id=?", (imp, reason, mail_id))
    return True


def apply_to_existing() -> int:
    """個人資料改了以後，重新套用到還沒處理的信；回傳有改的封數。
    ⚠️ 只會「拉高 VIP」或「降副本」，不會把以前加的標記收回（要重來請在信件頁按重新分析）。"""
    from database.db import get_conn
    profile = S.get_profile()
    conn = get_conn()
    try:
        ids = [r[0] for r in conn.execute("SELECT id FROM 信件摘要 WHERE 處理狀態='未處理' AND 重要性 IS NOT NULL")]
        n = sum(1 for i in ids if adjust_mail(conn, i, profile))
        conn.commit()
        return n
    finally:
        conn.close()


# ===== 4. 作息 =====
def is_workday(now, profile: dict = None) -> bool:
    """沒設定工作日＝每天都算"""
    days = (profile or S.get_profile())["workdays"]
    return not days or now.weekday() in days


def in_work_hours(now, profile: dict = None) -> bool:
    """沒設定上下班時間＝全天都算；支援跨午夜（夜班）"""
    p = profile or S.get_profile()
    if not (p["work_start"] and p["work_end"]):
        return True
    h = lambda t: int(t[:2]) * 60 + int(t[3:])
    cur, a, b = now.hour * 60 + now.minute, h(p["work_start"]), h(p["work_end"])
    return (a <= cur < b) if a < b else (cur >= a or cur < b)
