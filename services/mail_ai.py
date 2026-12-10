# services/mail_ai.py - 信件分析：規則先行，剩下的才交給 AI（LM Studio 優先，Claude API fallback）
#
# 流程（summarize_pending）：
#   第 1 輪：所有還沒分析的信，先用「自訂規則 → Gmail 標籤」判斷，命中就直接寫入（不送 AI、不佔 AI 批次額度）
#   第 2 輪：沒命中的信送 AI，最多 limit 封；AI 全掛時立即停止
# 分類來源優先序：手動 > 規則 > Gmail標籤 > AI（見 mail_rules.py），AI 不會覆蓋前三者。
# 只把「寄件者、主旨、片段、Gmail 標籤」交給 AI，不送全文。

import json
import re

from config import MAIL_AI_CATEGORIES, MAIL_IMPORTANCE, MAIL_AI_BATCH_LIMIT
from database.db import get_conn
from modules.ai_engine import call_ai
from modules.sync_log import log_start, log_finish
from services import identity
from services.mail_rules import load_rules, classify_without_ai, write_classification, LABEL_NAMES

# ===== 1. Prompt（給小模型：明確定義 + 範例 + 要求寫出理由）=====
SYSTEM_PROMPT = f"""你是信件秘書，幫使用者整理收件匣。
只輸出一個 JSON 物件，不要任何其他文字。欄位：
- summary：繁體中文一到兩句，說清楚「對方是誰、要什麼」，不要截斷在半句。
- category：只能是 {'、'.join(MAIL_AI_CATEGORIES)}
- importance：只能是 {'、'.join(MAIL_IMPORTANCE)}
- reason：一句話說明為什麼這樣分。

category 定義（嚴格遵守）：
- 需回覆：真人或公司「寫給我個人」、明確在等我回信或決定（面試邀約、客戶詢問、同事提問）。
- 待辦：沒人等我回信，但有一件具體的事要我去做、且有時限或後果（繳費、續約、需要驗證、需要簽署）。
- 通知：系統或平台自動發的訊息（帳號、安全、訂單、帳單、社群動態、職缺推薦、「某人看了你的檔案／人脈邀請」）。
- 廣告：促銷、折扣、行銷電子報、產品上市、推廣。
- 其他：以上都不是。
「需回覆」只給真正寫給我的人話；平台自動訊息就算語氣像在邀請，也是「通知」。

importance 定義：
- 高：帳號安全（新增授權、登入異常、密碼變更）、金錢損失風險、有明確截止日、面試或客戶來信。
- 中：一般需要看一眼的通知、訂單或帳單、職缺推薦。
- 低：廣告、社群動態、電子報。

範例：
寄件者：LinkedIn；主旨：某某人在您的人脈網中很受歡迎 → {{"summary":"LinkedIn 提醒某人在你的人脈網中受歡迎。","category":"通知","importance":"低","reason":"平台自動的社群動態，沒有人在等我回覆"}}
寄件者：GitHub；主旨：A third-party OAuth application has been added to your account → {{"summary":"GitHub 帳號新增了一個第三方 OAuth 應用程式。","category":"通知","importance":"高","reason":"帳號授權變更屬於安全通知，要確認是不是自己操作的"}}
寄件者：某銀行；主旨：新臺幣美元同享超優利 → {{"summary":"銀行推廣新臺幣與美元存款優惠利率。","category":"廣告","importance":"低","reason":"行銷推廣"}}
寄件者：王經理；主旨：請問可以安排下週面試嗎 → {{"summary":"王經理詢問下週能否安排面試。","category":"需回覆","importance":"高","reason":"真人邀約面試，在等我回覆"}}
寄件者：電信公司；主旨：您的帳單將於 12/5 到期 → {{"summary":"電信帳單 12/5 到期，需要繳費。","category":"待辦","importance":"中","reason":"有繳費期限"}}"""


def build_prompt(sender: str, email: str, subject: str, snippet: str, labels: str = "") -> str:
    label_names = [LABEL_NAMES.get(x.strip(), x.strip()) for x in (labels or "").split(",")
                   if x.strip() and x.strip() not in ("INBOX", "UNREAD", "IMPORTANT")]
    return (
        f"寄件者：{sender}（{email}）\n主旨：{subject}\n片段：{snippet}\n"
        f"Gmail 標籤：{'、'.join(label_names) if label_names else '（無）'}\n\n請輸出 JSON。"
    )


# ===== 2. 解析 AI 回覆 =====
def parse_ai_reply(text: str):
    """
    從 AI 回覆抽出 JSON，並把 category/importance 校正到合法值；reason 沒給就留空。
    本地小模型常在 JSON 前後加說明文字或 ```json 圍欄，所以用正則抓第一個 {...}。
    解析失敗回傳 None。
    """
    if not text:
        return None
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    summary = str(data.get("summary", "")).strip()
    if not summary:
        return None
    category = str(data.get("category", "")).strip()
    importance = str(data.get("importance", "")).strip()
    return {
        "summary":    summary,
        "category":   category if category in MAIL_AI_CATEGORIES else "其他",
        "importance": importance if importance in MAIL_IMPORTANCE else "中",
        "reason":     str(data.get("reason", "")).strip(),
    }


# ===== 3. 寫入 AI 結果 =====
def _write_ai(conn, row, parsed: dict):
    """AI 結果寫入。手動分類過的信只補摘要，不動分類與重要性。"""
    if row["分類來源"] == "手動":
        conn.execute(
            "UPDATE 信件摘要 SET AI摘要=?, 更新時間=datetime('now','localtime') WHERE id=?",
            (parsed["summary"], row["id"]),
        )
    else:
        conn.execute(
            """UPDATE 信件摘要 SET AI摘要=?, AI分類=?, 重要性=?, 分類來源='AI', 判斷理由=?, 規則_id=NULL,
                   更新時間=datetime('now','localtime') WHERE id=?""",
            (parsed["summary"], parsed["category"], parsed["importance"],
             parsed["reason"] or None, row["id"]),
        )


# ===== 4. 核心流程 =====
def _analyze_rows(conn, rows: list, ai_limit: int, ai_func) -> dict:
    """規則先行，再 AI；每封分類完再依個人資料微調（重要的人、只是副本）。回傳 {"by_rule", "by_ai", "failed", "error"}"""
    stats = {"by_rule": 0, "by_ai": 0, "failed": 0, "error": ""}
    rules = load_rules(conn)
    profile = identity.S.get_profile()

    # --- 第 1 輪：規則／Gmail 標籤（不送 AI，不佔額度）---
    remaining = []
    for r in rows:
        if r["分類來源"] != "手動":
            res = classify_without_ai(r["寄件者email"], r["主旨"], r["gmail標籤"], rules)
            if res and write_classification(conn, r["id"], res, r["分類來源"], r["AI摘要"] is not None):
                identity.adjust_mail(conn, r["id"], profile)
                stats["by_rule"] += 1
                continue
        remaining.append(r)
    conn.commit()

    # --- 第 2 輪：AI（最新的信優先，最多 ai_limit 封）---
    for r in remaining[:ai_limit]:
        reply = ai_func(
            build_prompt(r["寄件者"] or "", r["寄件者email"] or "", r["主旨"] or "",
                         r["片段"] or "", r["gmail標籤"] or ""),
            system_prompt=SYSTEM_PROMPT,
            temperature=0.2,          # 摘要要穩定，用低溫度
        )
        if reply.startswith("[ERR]"):
            stats["error"] = reply
            break
        parsed = parse_ai_reply(reply)
        if parsed is None:
            stats["failed"] += 1      # 這封解析失敗，下次還會再試
            continue
        _write_ai(conn, r, parsed)
        identity.adjust_mail(conn, r["id"], profile)
        conn.commit()                 # 一封一封存，中途失敗已完成的不會丟
        stats["by_ai"] += 1
    stats["left"] = max(len(remaining) - ai_limit, 0) if not stats["error"] else len(remaining) - stats["by_ai"] - stats["failed"]
    return stats


_COLS = "id, 寄件者, 寄件者email, 主旨, 片段, gmail標籤, 分類來源, AI摘要"


# ===== 5. 對外：分析還沒分析的信 =====
def summarize_pending(limit: int = MAIL_AI_BATCH_LIMIT, ai_func=None) -> dict:
    """
    分析 AI摘要 還是空的信件（最新優先）。規則命中的不算在 limit 內。
    回傳 {"processed","updated","by_rule","by_ai","left","error","detail"}。
    ai_func 參數給測試用，預設用 call_ai。
    """
    ai_func = ai_func or call_ai
    log_id = log_start("AI摘要")
    result = {"processed": 0, "updated": 0, "by_rule": 0, "by_ai": 0, "left": 0, "error": "", "detail": ""}
    try:
        conn = get_conn()
        try:
            rows = conn.execute(
                f"SELECT {_COLS} FROM 信件摘要 WHERE AI摘要 IS NULL ORDER BY 收信時間 DESC"
            ).fetchall()
            stats = _analyze_rows(conn, rows, limit, ai_func)
        finally:
            conn.close()
        result.update(
            processed=len(rows), updated=stats["by_rule"] + stats["by_ai"],
            by_rule=stats["by_rule"], by_ai=stats["by_ai"], left=stats.get("left", 0), error=stats["error"],
        )
        result["detail"] = f"規則／標籤直接分類 {stats['by_rule']} 封，AI 分析 {stats['by_ai']} 封" + (
            f"，還剩 {result['left']} 封待 AI 分析（再按一次）" if result["left"] else "")
    except Exception as e:
        result["error"] = f"{type(e).__name__}: {e}"
    log_finish(log_id, result["processed"], result["updated"], result["error"])
    return result


# ===== 6. 對外：重新分析單封（分類不準時用）=====
def reanalyze(mail_id: int, ai_func=None) -> dict:
    """
    清掉這封信的分析結果（含手動分類，因為是你主動要求重來）後重跑：規則 → Gmail 標籤 → AI。
    處理狀態不變。回傳 {"error": str, "detail": str}
    """
    ai_func = ai_func or call_ai
    conn = get_conn()
    try:
        conn.execute(
            """UPDATE 信件摘要 SET AI摘要=NULL, AI分類=NULL, 重要性=NULL, 分類來源=NULL,
                   判斷理由=NULL, 規則_id=NULL WHERE id=?""", (mail_id,))
        conn.commit()
        rows = conn.execute(f"SELECT {_COLS} FROM 信件摘要 WHERE id=?", (mail_id,)).fetchall()
        stats = _analyze_rows(conn, rows, 1, ai_func)
    finally:
        conn.close()
    how = "規則／標籤" if stats["by_rule"] else ("AI" if stats["by_ai"] else "")
    detail = f"已重新分析（{how}）" if how else "沒有可用的分析結果"
    if stats["failed"]:
        detail = "AI 回覆無法解析，請再試一次"
    return {"error": stats["error"], "detail": detail}
