# services/actions.py - 跨表動作：信件／行程轉待辦、待辦狀態變更

from config import PRIORITY_DEFAULT
from database.db import get_conn
from modules.timeutil import now_str

PRIORITY_BY_IMPORTANCE = {"高": 1, "中": 2, "低": 3}


# ===== 1. 信件轉待辦 =====
def mail_to_todo(mail_id: int) -> int:
    """
    把一封信轉成待辦，回傳待辦 id。
    同一封信重複轉只會回傳原本那筆（信件摘要.轉待辦_id 反查），不會重複建立。
    """
    conn = get_conn()
    try:
        mail = conn.execute("SELECT * FROM 信件摘要 WHERE id=?", (mail_id,)).fetchone()
        if mail is None:
            raise ValueError(f"找不到信件 id={mail_id}")
        if mail["轉待辦_id"]:
            exists = conn.execute("SELECT id FROM 待辦 WHERE id=?", (mail["轉待辦_id"],)).fetchone()
            if exists:
                return exists["id"]
        cur = conn.execute(
            """INSERT INTO 待辦 (標題, 內容, 專案_id, 來源類型, 來源_id, 優先順序, 狀態)
               VALUES (?,?,?,'信件',?,?, '待辦')""",
            (
                f"回覆/處理：{mail['主旨']}"[:200],
                f"寄件者：{mail['寄件者']} <{mail['寄件者email']}>\n{mail['AI摘要'] or mail['片段'] or ''}",
                mail["專案_id"],
                mail_id,
                PRIORITY_BY_IMPORTANCE.get(mail["重要性"], PRIORITY_DEFAULT),
            ),
        )
        todo_id = cur.lastrowid
        conn.execute(
            """UPDATE 信件摘要 SET 處理狀態='已轉待辦', 轉待辦_id=?,
                   更新時間=datetime('now','localtime') WHERE id=?""",
            (todo_id, mail_id),
        )
        conn.commit()
        return todo_id
    finally:
        conn.close()


# ===== 2. 行程轉待辦 =====
def event_to_todo(event_id: int) -> int:
    """把一個行程轉成待辦（到期日 = 行程日期）。同一行程重複轉只回傳原本那筆。"""
    conn = get_conn()
    try:
        ev = conn.execute("SELECT * FROM 行程事件 WHERE id=?", (event_id,)).fetchone()
        if ev is None:
            raise ValueError(f"找不到行程 id={event_id}")
        exists = conn.execute(
            "SELECT id FROM 待辦 WHERE 來源類型='行程' AND 來源_id=?", (event_id,)
        ).fetchone()
        if exists:
            return exists["id"]
        cur = conn.execute(
            """INSERT INTO 待辦 (標題, 內容, 專案_id, 來源類型, 來源_id, 優先順序, 狀態, 到期日)
               VALUES (?,?,?,'行程',?,?, '待辦', ?)""",
            (
                f"準備：{ev['標題']}"[:200],
                f"行程時間：{ev['開始時間']}\n地點：{ev['地點'] or ''}\n{ev['說明'] or ''}".strip(),
                ev["專案_id"],
                event_id,
                PRIORITY_DEFAULT,
                ev["開始時間"][:10],
            ),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


# ===== 3. 待辦狀態變更 =====
def set_todo_status(todo_id: int, status: str):
    """
    變更待辦狀態。改成「完成」自動寫入完成時間；從完成改回其他狀態會清掉完成時間。
    """
    conn = get_conn()
    try:
        done_time = now_str() if status == "完成" else None
        conn.execute(
            "UPDATE 待辦 SET 狀態=?, 完成時間=?, 更新時間=datetime('now','localtime') WHERE id=?",
            (status, done_time, todo_id),
        )
        conn.commit()
    finally:
        conn.close()


# ===== 4. 記事轉待辦（v0.7）=====
def note_to_todo(note_id: int) -> int:
    """把一則記事轉成待辦（有提醒時間就當到期日）。同一則記事重複轉只會回傳原本那筆。"""
    conn = get_conn()
    try:
        note = conn.execute("SELECT * FROM 記事 WHERE id=?", (note_id,)).fetchone()
        if note is None:
            raise ValueError(f"找不到記事 id={note_id}")
        exists = conn.execute(
            "SELECT id FROM 待辦 WHERE 來源類型='記事' AND 來源_id=?", (note_id,)
        ).fetchone()
        if exists:
            return exists["id"]
        due = (note["提醒時間"] or note["貪睡到"] or "")[:10] or None      # 貪睡只是暫時的，到期日以原本的提醒日期為準
        cur = conn.execute(
            """INSERT INTO 待辦 (標題, 內容, 專案_id, 來源類型, 來源_id, 優先順序, 狀態, 到期日)
               VALUES (?,?,?,'記事',?,?, '待辦', ?)""",
            (note["標題"][:200], note["內容"], note["專案_id"], note_id, PRIORITY_DEFAULT, due),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()
