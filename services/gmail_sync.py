# services/gmail_sync.py - Gmail 收件匣同步（只讀）
# 信件不存全文：只存 寄件者、主旨、片段（snippet）；AI 摘要由 mail_ai 另外產生。
# 以 gmail_message_id 去重，重複同步不會多出資料。

from email.header import decode_header, make_header
from email.utils import parseaddr

from config import (
    GMAIL_SYNC_DAYS, GMAIL_MAX_MESSAGES, GMAIL_QUERY_TEMPLATE, GMAIL_SNIPPET_LEN,
)
from database.db import get_conn
from modules.timeutil import now_str, epoch_ms_to_local
from modules.sync_log import log_start, log_finish
from services.google_auth import build_service


# ===== 1. 標頭解碼 =====
def decode_mime_header(value: str) -> str:
    """=?UTF-8?B?...?= 這種編碼過的標頭轉成正常文字；解不開就原樣回傳"""
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value)))
    except Exception:
        return value


def parse_sender(from_header: str):
    """'王小明 <a@example.com>' → ('王小明', 'a@example.com')；沒有顯示名稱就用 email 當名稱"""
    name, addr = parseaddr(decode_mime_header(from_header))
    return (name or addr), addr


# ===== 2. 訊息轉成資料列 =====
def message_to_row(msg: dict) -> dict:
    """Gmail API messages.get(format='metadata') 的回傳 → 要寫進「信件摘要」的欄位"""
    headers = {h["name"].lower(): h["value"]
               for h in msg.get("payload", {}).get("headers", [])}
    sender, email_addr = parse_sender(headers.get("from", ""))
    return {
        "gmail_message_id": msg["id"],
        "gmail_thread_id":  msg.get("threadId"),
        "寄件者":           sender,
        "寄件者email":      email_addr,
        "主旨":             decode_mime_header(headers.get("subject", "")) or "（無主旨）",
        "收信時間":         epoch_ms_to_local(msg["internalDate"]) if msg.get("internalDate") else None,
        "收件者":           decode_mime_header(headers.get("to", "")),
        "副本":             decode_mime_header(headers.get("cc", "")),
        "片段":             (msg.get("snippet") or "")[:GMAIL_SNIPPET_LEN],
        "gmail標籤":        ",".join(msg.get("labelIds", [])),
    }


# ===== 3. 列出符合條件的訊息 id（含分頁）=====
def list_message_ids(service, days: int, limit: int) -> list:
    query = GMAIL_QUERY_TEMPLATE.format(days=days)
    ids, token = [], None
    while len(ids) < limit:
        resp = service.users().messages().list(
            userId="me", q=query, maxResults=min(100, limit - len(ids)), pageToken=token,
        ).execute()
        ids.extend(m["id"] for m in resp.get("messages", []))
        token = resp.get("nextPageToken")
        if not token:
            break
    return ids[:limit]


# ===== 4. 對外主函數 =====
def sync_gmail(days: int = GMAIL_SYNC_DAYS, limit: int = GMAIL_MAX_MESSAGES, service=None) -> dict:
    """
    同步最近 days 天的收件匣。已存在的 gmail_message_id 不重抓（省 API 次數）。
    service 參數給測試用；正式執行不用傳。
    """
    log_id = log_start("Gmail")
    processed = added = 0
    error = ""
    try:
        service = service or build_service("gmail", "v1")
        ids = list_message_ids(service, days, limit)
        processed = len(ids)

        # ⚠️ 逐封呼叫 Gmail API 很慢：先抓完所有新信（不握資料庫寫入鎖），再一次短交易寫入
        conn = get_conn()
        try:
            existing = {r[0] for r in conn.execute("SELECT gmail_message_id FROM 信件摘要")}
        finally:
            conn.close()
        rows = []
        for mid in ids:
            if mid in existing:
                continue
            msg = service.users().messages().get(
                userId="me", id=mid, format="metadata",
                metadataHeaders=["From", "To", "Cc", "Subject", "Date"],
            ).execute()
            rows.append(message_to_row(msg))

        sync_time = now_str()
        conn = get_conn()
        try:
            for row in rows:
                conn.execute(
                    """INSERT OR IGNORE INTO 信件摘要
                       (gmail_message_id, gmail_thread_id, 寄件者, 寄件者email, 主旨,
                        收信時間, 片段, gmail標籤, 同步時間, 收件者, 副本)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (row["gmail_message_id"], row["gmail_thread_id"], row["寄件者"],
                     row["寄件者email"], row["主旨"], row["收信時間"], row["片段"],
                     row["gmail標籤"], sync_time, row["收件者"], row["副本"]),
                )
                added += 1
            conn.commit()
        finally:
            conn.close()
    except Exception as e:
        error = f"{type(e).__name__}: {e}"
    log_finish(log_id, processed, added, error)
    return {"processed": processed, "added": added, "error": error}
