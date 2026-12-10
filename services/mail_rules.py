# services/mail_rules.py - 信件規則：不靠 AI 就能定分類與重要性
#
# 分類來源優先序（高的不會被低的覆蓋）：手動 > 規則 > 內建 > Gmail標籤 > AI
#   1. 手動：你在信件頁「編輯」改過分類或重要性
#   2. 規則：「信件規則」表裡你自己建的規則（寄件者／網域／主旨關鍵字）
#   3. Gmail標籤：Gmail 自己貼的 CATEGORY_PROMOTIONS（促銷）、CATEGORY_SOCIAL（社交），config.GMAIL_LABEL_RULES
#   4. AI：LM Studio / Claude，只處理前面都沒命中的信
# 規則命中的信不送 AI（省時間，170 封積壓不用全部等本地模型）。

from config import (
    MAIL_RULE_TYPE_ORDER, GMAIL_LABEL_RULES, MAIL_AI_CATEGORIES, MAIL_IMPORTANCE,
)
from database.db import get_conn

# 規則命中、尚未做 AI 摘要時，AI摘要欄位放這種開頭的說明文字（讓「已分析」的計數正確）
RULE_SUMMARY_PREFIX = "（"
SOURCE_RANK = {"手動": 0, "規則": 1, "內建": 2, "Gmail標籤": 3, "AI": 4, None: 5}

LABEL_NAMES = {"CATEGORY_PROMOTIONS": "促銷", "CATEGORY_SOCIAL": "社交"}


# ===== 1. 比對工具 =====
def sender_domain(email: str) -> str:
    """'a@mail.example.com' → 'mail.example.com'；沒有 @ 回傳空字串"""
    email = (email or "").strip().lower()
    return email.split("@", 1)[1] if "@" in email else ""


def rule_matches(rule: dict, email: str, subject: str) -> bool:
    """單條規則是否命中。網域：完全相同或是它的子網域（linkedin.com 命中 mail.linkedin.com）"""
    value = (rule["比對值"] or "").strip().lower()
    if not value:
        return False
    rtype = rule["比對類型"]
    if rtype == "寄件者":
        return (email or "").strip().lower() == value
    if rtype == "網域":
        d = sender_domain(email)
        return d == value or d.endswith("." + value)
    if rtype == "主旨關鍵字":
        return value in (subject or "").lower()
    return False


def load_rules(conn=None) -> list:
    """載入「啟用」的規則，依比對精確度排序：寄件者 > 網域 > 主旨關鍵字，同類型 id 小的先"""
    own = conn is None
    conn = conn or get_conn()
    try:
        rules = [dict(r) for r in conn.execute("SELECT * FROM 信件規則 WHERE 啟用 = 1")]
    finally:
        if own:
            conn.close()
    rules.sort(key=lambda r: (MAIL_RULE_TYPE_ORDER.get(r["比對類型"], 9), r["id"]))
    return rules


# ===== 2a. 內建規則（config.MAIL_BUILTIN_RULES）=====
def builtin_match(email: str, sender_name: str, subject: str):
    """系統自動信（驗證碼、noreply、平台動態）→ 回傳 {rule, category, importance}；沒命中回傳 None。
    主旨含帳號安全字眼（MAIL_BUILTIN_SKIP_SUBJECT）一律不套用，交給 AI。"""
    import re
    import config
    subject = subject or ""
    skip = getattr(config, "MAIL_BUILTIN_SKIP_SUBJECT", "")
    if skip and re.search(skip, subject, re.I):
        return None
    email = (email or "").strip().lower()
    local = email.split("@", 1)[0] if "@" in email else ""
    for r in getattr(config, "MAIL_BUILTIN_RULES", []):
        t, pat = r["type"], r["pattern"]
        if t == "主旨":
            hit = bool(re.search(pat, subject, re.I))
        elif t == "寄件者":
            hit = bool(local) and bool(re.search(pat, local, re.I))
        elif t == "網域":
            d = sender_domain(email)
            hit = any(d == x.strip().lower() or d.endswith("." + x.strip().lower()) for x in pat.split(",") if x.strip())
        else:
            hit = False
        if hit:
            return r
    return None


# ===== 2. 不靠 AI 的分類 =====
def classify_without_ai(email: str, subject: str, labels: str, rules: list):
    """
    先看自訂規則，再看 Gmail 標籤。命中回傳 dict，沒命中回傳 None（交給 AI）。
    dict：category, importance, source, reason, rule_id, action
    """
    for rule in rules:
        if rule_matches(rule, email, subject):
            return {
                "category": rule["分類"], "importance": rule["重要性"], "source": "規則",
                "reason": f"規則「{rule['規則名稱']}」（{rule['比對類型']}：{rule['比對值']}）",
                "rule_id": rule["id"], "action": rule["處理動作"],
                "summary_note": f"（規則「{rule['規則名稱']}」自動分類，未做 AI 摘要）",
            }
    b = builtin_match(email, "", subject)
    if b:
        return {
            "category": b["category"], "importance": b["importance"], "source": "內建",
            "reason": f"內建規則「{b['name']}」：" + b.get("reason", "系統自動信，不需要回覆"), "rule_id": None, "action": "無",
            "summary_note": f"（內建規則「{b['name']}」自動分類，未做 AI 摘要）",
        }
    label_set = {x.strip() for x in (labels or "").split(",")}
    for label, (category, importance) in GMAIL_LABEL_RULES.items():
        if label in label_set:
            name = LABEL_NAMES.get(label, label)
            return {
                "category": category, "importance": importance, "source": "Gmail標籤",
                "reason": f"Gmail 已標為「{name}」", "rule_id": None, "action": "無",
                "summary_note": f"（Gmail 標為「{name}」，自動分類，未做 AI 摘要）",
            }
    return None


# ===== 3. 寫入判斷結果 =====
def write_classification(conn, mail_id: int, result: dict, current_source=None, has_summary=False) -> bool:
    """
    把規則／標籤的判斷寫進信件。來源優先序低的不會覆蓋高的。回傳是否有寫入。
    處理動作（略過／封存）只作用在「未處理」的信。
    """
    if SOURCE_RANK.get(result["source"], 9) > SOURCE_RANK.get(current_source, 5):
        return False
    conn.execute(
        """UPDATE 信件摘要 SET AI分類=?, 重要性=?, 分類來源=?, 判斷理由=?, 規則_id=?,
               AI摘要 = CASE WHEN AI摘要 IS NULL THEN ? ELSE AI摘要 END,
               更新時間=datetime('now','localtime') WHERE id=?""",
        (result["category"], result["importance"], result["source"], result["reason"],
         result["rule_id"], result["summary_note"], mail_id),
    )
    action = result.get("action", "無")
    if action in ("略過", "封存"):
        conn.execute(
            "UPDATE 信件摘要 SET 處理狀態=? WHERE id=? AND 處理狀態='未處理'",
            ("略過" if action == "略過" else "已封存", mail_id),
        )
    return True


# ===== 4. 套用到現有信件 =====
def apply_rules_to_existing(include_handled: bool = False) -> dict:
    """
    把規則（含 Gmail 標籤）套用到現有的信：預設只處理「未處理」的信。
    手動分類的信不動；已經由更高優先序來源判定的不被覆蓋。
    回傳 {"checked": n, "matched": n}
    """
    conn = get_conn()
    try:
        rules = load_rules(conn)
        sql = "SELECT id, 寄件者email, 主旨, gmail標籤, 分類來源, AI摘要 FROM 信件摘要"
        if not include_handled:
            sql += " WHERE 處理狀態 = '未處理'"
        rows = conn.execute(sql).fetchall()
        matched = 0
        for r in rows:
            if r["分類來源"] == "手動":
                continue
            res = classify_without_ai(r["寄件者email"], r["主旨"], r["gmail標籤"], rules)
            if res and write_classification(conn, r["id"], res, r["分類來源"], r["AI摘要"] is not None):
                matched += 1
        conn.commit()
        return {"checked": len(rows), "matched": matched}
    finally:
        conn.close()


# ===== 5. 規則預覽 =====
def count_matches(rule_type: str, value: str, only_pending: bool = True) -> int:
    """這條規則會命中現有幾封信（建立規則前給你看影響範圍）"""
    probe = {"比對類型": rule_type, "比對值": value}
    conn = get_conn()
    try:
        sql = "SELECT 寄件者email, 主旨 FROM 信件摘要"
        if only_pending:
            sql += " WHERE 處理狀態 = '未處理'"
        return sum(1 for r in conn.execute(sql) if rule_matches(probe, r["寄件者email"], r["主旨"]))
    finally:
        conn.close()
