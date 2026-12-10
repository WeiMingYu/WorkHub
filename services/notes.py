# services/notes.py - 記事＋提醒（小鬧鐘）：資料存取、重複規則、貪睡、快速輸入解析（v0.7）
# 設計：
#   一則記事可以帶「提醒時間」＝小鬧鐘，不另外做鬧鐘表。時間到由 notify_run.py 推 LINE。
#   提醒狀態：無（沒設提醒）→ 待響 → 已響（響過、等你確認）→ 完成；太久沒響成（電腦關機）→ 已過期
#   重複提醒（每天／平日／每週／每月）響過後，提醒時間會自動推到下一次，狀態維持「待響」
#   貪睡：另外存「貪睡到」，有值時以它為準；響過就清空，不會動到原本的提醒時間
#   快速輸入 parse_quick() 全用規則解析（不呼叫 AI）：「明天 9:00 開會」「30 分鐘後 倒垃圾」「每週一 10點 週會」
# 所有時間一律本地時間（Asia/Taipei）字串 'YYYY-MM-DD HH:MM'。

import calendar
import re
from datetime import datetime, timedelta, date

import config
from database.db import get_conn, query_df, query_one
from modules.timeutil import now_local

FMT = config.MINUTE_FORMAT
WEEKDAYS = "一二三四五六日"


# ===== 1. 小工具 =====
def _parse(s):
    return datetime.strptime(s[:16], FMT) if s else None


def _fmt(dt: datetime) -> str:
    return dt.strftime(FMT)


def _minute(dt: datetime) -> datetime:
    return dt.replace(second=0, microsecond=0)


def _clean(v) -> str:
    return "" if v is None or v != v else str(v)


def effective_time(row) -> str:
    """實際要響的時間：有貪睡就以貪睡為準，否則是提醒時間"""
    return _clean(row["貪睡到"]) or _clean(row["提醒時間"])


def describe_time(s: str, now: datetime = None) -> str:
    """'2026-11-24 09:00' → '11/24（週二）09:00'；今天／明天會直接寫「今天」「明天」"""
    dt = _parse(s)
    if dt is None:
        return ""
    now = now or now_local()
    delta = (dt.date() - now.date()).days
    day = {0: "今天", 1: "明天", 2: "後天"}.get(delta) or f"{dt.month}/{dt.day}（週{WEEKDAYS[dt.weekday()]}）"
    return f"{day} {dt:%H:%M}"


def describe_reminder(row, now: datetime = None) -> str:
    """給列表／訊息用的一行說明，例如：⏰ 明天 09:00・每週・待響"""
    t = effective_time(row)
    if not t:
        return ""
    rep = _clean(row["重複"])
    parts = [describe_time(t, now)]
    if rep and rep != "不重複":
        parts.append(rep)
    if _clean(row["貪睡到"]):
        parts.append("貪睡中")
    status = _clean(row["提醒狀態"])
    if status and status != "待響":
        parts.append(status)
    return "⏰ " + "・".join(parts)


# ===== 2. 重複規則：算下一次 =====
def next_occurrence(base: str, repeat: str, after: datetime, month_day: int = None):
    """
    從 base（一個符合規則的時間）往後找「嚴格晚於 after」的下一次，回傳 'YYYY-MM-DD HH:MM'；不重複回傳 None。
    每天／每週：等距往後跳；平日：略過週六日；每月：固定「原定幾號」，沒有那天的月份取月底。
    """
    b = _parse(base)
    if b is None or repeat not in ("每天", "平日", "每週", "每月"):
        return None
    after = _minute(after)
    if repeat in ("每天", "每週"):
        step = timedelta(days=1 if repeat == "每天" else 7)
        if b > after:
            return _fmt(b)
        return _fmt(b + step * ((after - b) // step + 1))
    if repeat == "平日":
        d = max(b.date(), after.date())
        cand = datetime.combine(d, b.time())
        while cand <= after or cand.weekday() >= 5:
            cand += timedelta(days=1)
        return _fmt(cand)
    # 每月
    anchor = month_day or b.day
    y, m = b.year, b.month
    for _ in range(0, 1200):
        day = min(anchor, calendar.monthrange(y, m)[1])
        cand = datetime(y, m, day, b.hour, b.minute)
        if cand > after and cand >= b:
            return _fmt(cand)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return None


# ===== 3. 新增／修改／刪除 =====
def create_note(title: str, content: str = None, tags: str = "", pinned: bool = False, project_id=None,
                remind_at: str = None, repeat: str = "不重複", month_day: int = None) -> int:
    title = (title or "").strip()
    if not title:
        raise ValueError("標題不得為空")
    if repeat not in config.NOTE_REPEATS:
        repeat = "不重複"
    if remind_at and repeat == "每月" and not month_day:
        month_day = _parse(remind_at).day
    conn = get_conn()
    try:
        cur = conn.execute(
            """INSERT INTO 記事 (標題, 內容, 標籤, 釘選, 專案_id, 提醒時間, 重複, 每月日, 提醒狀態)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (title, (content or "").strip() or None, _norm_tags(tags), 1 if pinned else 0, project_id,
             remind_at or None, repeat if remind_at else "不重複", month_day if remind_at else None,
             "待響" if remind_at else "無"),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def _norm_tags(tags) -> str:
    if isinstance(tags, (list, tuple)):
        tags = ",".join(tags)
    items = [t.strip() for t in re.split(r"[,，、;；\s]+", tags or "") if t.strip()]
    seen, out = set(), []
    for t in items:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return ",".join(out)


def update_note(note_id: int, title: str, content: str, tags: str, pinned: bool, project_id,
                remind_at: str, repeat: str, month_day: int = None):
    """
    更新記事。提醒時間或重複規則有改 → 重新進入「待響」（清掉貪睡與完成）；
    提醒時間清空 → 狀態回「無」；沒改提醒 → 維持原本的提醒狀態。
    """
    title = (title or "").strip()
    if not title:
        raise ValueError("標題不得為空")
    old = query_one("SELECT * FROM 記事 WHERE id=?", (note_id,))
    if old is None:
        raise ValueError(f"找不到記事 id={note_id}")
    remind_at = remind_at or None
    if repeat not in config.NOTE_REPEATS or not remind_at:
        repeat = "不重複"
    if remind_at and repeat == "每月" and not month_day:
        month_day = _parse(remind_at).day
    changed = (remind_at != (old["提醒時間"] or None)) or (repeat != old["重複"])
    status, snooze, done = old["提醒狀態"], old["貪睡到"], old["完成時間"]
    if not remind_at:
        status, snooze, done = "無", None, None
    elif changed:
        status, snooze, done = "待響", None, None
    conn = get_conn()
    try:
        conn.execute(
            """UPDATE 記事 SET 標題=?, 內容=?, 標籤=?, 釘選=?, 專案_id=?, 提醒時間=?, 重複=?, 每月日=?,
                   提醒狀態=?, 貪睡到=?, 完成時間=?, 更新時間=datetime('now','localtime') WHERE id=?""",
            (title, (content or "").strip() or None, _norm_tags(tags), 1 if pinned else 0, project_id,
             remind_at, repeat, month_day if (remind_at and repeat == "每月") else None, status, snooze, done, note_id),
        )
        conn.commit()
    finally:
        conn.close()


def delete_note(note_id: int):
    conn = get_conn()
    try:
        conn.execute("DELETE FROM 記事 WHERE id=?", (note_id,))
        conn.execute("UPDATE 待辦 SET 來源_id=NULL WHERE 來源類型='記事' AND 來源_id=?", (note_id,))
        conn.commit()
    finally:
        conn.close()


def toggle_pin(note_id: int) -> bool:
    """釘選／取消釘選，回傳新狀態"""
    conn = get_conn()
    try:
        conn.execute("UPDATE 記事 SET 釘選 = 1 - 釘選, 更新時間=datetime('now','localtime') WHERE id=?", (note_id,))
        conn.commit()
        return bool(conn.execute("SELECT 釘選 FROM 記事 WHERE id=?", (note_id,)).fetchone()[0])
    finally:
        conn.close()


# ===== 4. 提醒動作：貪睡／完成／響過 =====
def snooze(note_id: int, minutes: int = None, now: datetime = None) -> str:
    """
    貪睡：N 分鐘後再響一次，回傳新的響鈴時間。
    記事本來沒設提醒的話，等於「N 分鐘後提醒我這則」（建立一次性提醒）。
    """
    minutes = minutes or config.NOTE_SNOOZE_MIN
    now = _minute(now or now_local())
    target = _fmt(now + timedelta(minutes=minutes))
    row = query_one("SELECT * FROM 記事 WHERE id=?", (note_id,))
    if row is None:
        raise ValueError(f"找不到記事 id={note_id}")
    conn = get_conn()
    try:
        if row["提醒時間"]:
            conn.execute("""UPDATE 記事 SET 貪睡到=?, 提醒狀態='待響', 完成時間=NULL,
                                更新時間=datetime('now','localtime') WHERE id=?""", (target, note_id))
        else:
            conn.execute("""UPDATE 記事 SET 提醒時間=?, 重複='不重複', 每月日=NULL, 貪睡到=NULL, 提醒狀態='待響',
                                完成時間=NULL, 更新時間=datetime('now','localtime') WHERE id=?""", (target, note_id))
        conn.commit()
    finally:
        conn.close()
    return target


def complete_reminder(note_id: int, now: datetime = None) -> str:
    """
    確認這次提醒。一次性提醒 → 完成（寫入完成時間）；
    重複提醒 → 只清掉貪睡，下一次照常響。回傳給畫面的訊息。
    """
    now = now or now_local()
    row = query_one("SELECT * FROM 記事 WHERE id=?", (note_id,))
    if row is None:
        raise ValueError(f"找不到記事 id={note_id}")
    if row["提醒狀態"] == "無":
        return "這則記事沒有設定提醒"
    conn = get_conn()
    try:
        if row["重複"] != "不重複":
            conn.execute("""UPDATE 記事 SET 貪睡到=NULL, 提醒狀態='待響', 更新時間=datetime('now','localtime')
                            WHERE id=?""", (note_id,))
            msg = f"這次提醒已確認，下一次 {describe_time(row['提醒時間'], now)}（{row['重複']}）"
        else:
            conn.execute("""UPDATE 記事 SET 提醒狀態='完成', 貪睡到=NULL, 完成時間=?,
                                更新時間=datetime('now','localtime') WHERE id=?""", (now.strftime(config.DATETIME_FORMAT), note_id))
            msg = "提醒已完成"
        conn.commit()
    finally:
        conn.close()
    return msg


def mark_rung(note_id: int, now: datetime = None):
    """
    提醒真的送出之後呼叫（模擬模式不要呼叫，才不會吃掉提醒）：
    - 這次是貪睡響的 → 清掉貪睡；一次性提醒變「已響」，重複提醒維持原本已排好的下一次
    - 這次是正常響的 → 重複提醒推到下一次（維持待響）；一次性提醒變「已響」
    """
    now = now or now_local()
    row = query_one("SELECT * FROM 記事 WHERE id=?", (note_id,))
    if row is None:
        return
    repeating = row["重複"] != "不重複"
    conn = get_conn()
    try:
        if row["貪睡到"]:
            if repeating:
                conn.execute("UPDATE 記事 SET 貪睡到=NULL, 更新時間=datetime('now','localtime') WHERE id=?", (note_id,))
            else:
                conn.execute("UPDATE 記事 SET 貪睡到=NULL, 提醒狀態='已響', 更新時間=datetime('now','localtime') WHERE id=?", (note_id,))
        elif repeating:
            nxt = next_occurrence(row["提醒時間"], row["重複"], now, row["每月日"])
            conn.execute("UPDATE 記事 SET 提醒時間=?, 提醒狀態='待響', 更新時間=datetime('now','localtime') WHERE id=?",
                         (nxt, note_id))
        else:
            conn.execute("UPDATE 記事 SET 提醒狀態='已響', 更新時間=datetime('now','localtime') WHERE id=?", (note_id,))
        conn.commit()
    finally:
        conn.close()


# ===== 5. 到期判斷（給 notify_jobs 與秘書用）=====
def _pending_rows():
    return query_df("SELECT * FROM 記事 WHERE 提醒狀態='待響' AND (提醒時間 IS NOT NULL OR 貪睡到 IS NOT NULL)")


def due_reminders(now: datetime = None) -> list:
    """該響的提醒：待響、響鈴時間已到、且沒有過期太久。回傳 [dict]（含 effective／late_min）"""
    now = _minute(now or now_local())
    cutoff = now - timedelta(hours=config.NOTE_MISSED_HOURS)
    out = []
    for _, r in _pending_rows().iterrows():
        eff = _parse(effective_time(r))
        if eff is None or eff > now or eff < cutoff:
            continue
        d = {k: (None if r[k] != r[k] else r[k]) for k in r.index}
        d["effective"] = _fmt(eff)
        d["late_min"] = int((now - eff).total_seconds() // 60)
        out.append(d)
    out.sort(key=lambda d: d["effective"])
    return out


def expire_missed(now: datetime = None) -> int:
    """
    過期太久（超過 NOTE_MISSED_HOURS，通常是電腦關機）沒響成的提醒不再補送：
    一次性 → 標「已過期」；重複 → 直接排到下一次。回傳處理幾則。
    """
    now = _minute(now or now_local())
    cutoff = now - timedelta(hours=config.NOTE_MISSED_HOURS)
    n = 0
    conn = get_conn()
    try:
        for _, r in _pending_rows().iterrows():
            eff = _parse(effective_time(r))
            if eff is None or eff >= cutoff:
                continue
            repeating = r["重複"] != "不重複"
            if _clean(r["貪睡到"]):
                conn.execute("UPDATE 記事 SET 貪睡到=NULL WHERE id=?", (int(r["id"]),))
                if not repeating:
                    conn.execute("UPDATE 記事 SET 提醒狀態='已過期' WHERE id=?", (int(r["id"]),))
                    n += 1
                    continue
                if _parse(r["提醒時間"]) >= cutoff:
                    n += 1
                    continue
            if repeating:
                mday = None if r["每月日"] != r["每月日"] or r["每月日"] is None else int(r["每月日"])
                conn.execute("UPDATE 記事 SET 提醒時間=? WHERE id=?",
                             (next_occurrence(r["提醒時間"], r["重複"], now, mday), int(r["id"])))
            else:
                conn.execute("UPDATE 記事 SET 提醒狀態='已過期' WHERE id=?", (int(r["id"]),))
            n += 1
        conn.commit()
    finally:
        conn.close()
    return n


def reminder_overview(now: datetime = None) -> dict:
    """
    給今天頁／秘書的提醒總覽（只讀）：
      soon       待響、60 分鐘內（SECRETARY_SOON_MINUTES）要響        [(時間 HH:MM, 標題, 還有幾分鐘)]
      later      今天稍晚才響                                         [(時間 HH:MM, 標題)]
      missed     響鈴時間已過但還沒響（通常是背景推播沒在跑）           [標題]
      ringing    已響、等你按完成                                       [標題]
    """
    now = _minute(now or now_local())
    out = {"soon": [], "later": [], "missed": [], "ringing": []}
    for _, r in _pending_rows().iterrows():
        eff = _parse(effective_time(r))
        if eff is None:
            continue
        minutes = int((eff - now).total_seconds() // 60)
        if minutes < 0:
            out["missed"].append(r["標題"])
        elif minutes <= config.SECRETARY_SOON_MINUTES:
            out["soon"].append((f"{eff:%H:%M}", r["標題"], minutes))
        elif eff.date() == now.date():
            out["later"].append((f"{eff:%H:%M}", r["標題"]))
    out["soon"].sort()
    out["later"].sort()
    rg = query_df("SELECT 標題 FROM 記事 WHERE 提醒狀態='已響' ORDER BY 更新時間 DESC")
    out["ringing"] = [r["標題"] for _, r in rg.iterrows()]
    return out


def reminders_between(start: str, end: str):
    """行程頁用：某段日期內（含）有響鈴時間的記事，回傳 DataFrame（日期是 YYYY-MM-DD，None 表示不限）"""
    sql = "SELECT * FROM 記事 WHERE 提醒狀態 IN ('待響','已響') AND COALESCE(貪睡到, 提醒時間) IS NOT NULL"
    params = []
    if start:
        sql += " AND substr(COALESCE(貪睡到, 提醒時間),1,10) >= ? AND substr(COALESCE(貪睡到, 提醒時間),1,10) <= ?"
        params += [start, end]
    sql += " ORDER BY COALESCE(貪睡到, 提醒時間)"
    return query_df(sql, tuple(params))


def pinned_notes(limit: int = 5):
    return query_df("SELECT * FROM 記事 WHERE 釘選=1 ORDER BY 更新時間 DESC LIMIT ?", (limit,))


# ===== 6. 快速輸入解析（規則式，不呼叫 AI）=====
_CN = {"零": 0, "〇": 0, "一": 1, "二": 2, "兩": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_NUM = r"\d{1,4}|[零〇一二兩两三四五六七八九十]{1,3}"
_NUMF = r"\d+(?:\.\d+)?|[零〇一二兩两三四五六七八九十]{1,3}"
_WD = "一二三四五六日天"
_DAY_WORDS = {  # 詞 → (往後幾天, 時段)
    "大後天": (3, None), "後天": (2, None), "明天": (1, None), "明日": (1, None), "今天": (0, None), "今日": (0, None),
    "明早": (1, "早上"), "明晨": (1, "早上"), "明晚": (1, "晚上"), "今早": (0, "早上"), "今晨": (0, "早上"), "今晚": (0, "晚上"),
}


def _num(s: str) -> float:
    """阿拉伯數字或中文數字（到九十九）→ 數字"""
    if re.fullmatch(r"\d+(?:\.\d+)?", s):
        return float(s)
    if "十" in s:
        a, _, b = s.partition("十")
        return (_CN.get(a, 1) if a else 1) * 10 + (_CN.get(b, 0) if b else 0)
    return float(_CN.get(s[0], 0)) if len(s) == 1 else float("".join(str(_CN.get(c, 0)) for c in s))


def _hour24(h: int, period: str) -> int:
    if period in ("下午", "晚上", "晚間", "晚", "傍晚"):
        return h + 12 if h < 12 else h
    if period == "中午":
        return h + 12 if h < 11 else h
    if period in ("凌晨",) and h == 12:
        return 0
    return h


def _mask(masked: list, m) -> None:
    for i in range(m.start(), m.end()):
        masked[i] = "\0"


def parse_quick(text: str, now: datetime = None) -> dict:
    """
    把一句話拆成「記事標題＋提醒時間＋重複」。
    例：「明天 9:00 開會」「30 分鐘後 倒垃圾」「每週一 10點 週會」「下週三下午3點 看牙醫」「每月 5號 繳電話費」
    回傳 {"title", "remind_at"(str|None), "repeat", "month_day"(int|None), "summary"(給畫面確認用)}
    沒有提到任何時間 → remind_at 為 None（只是一則普通記事）。
    """
    now = _minute(now or now_local())
    raw = (text or "").strip()
    s = list(raw)                       # 解析中被認出的片段會塗成 \0，最後剩下的就是標題

    def find(pattern):
        m = re.search(pattern, "".join(s))
        if m:
            _mask(s, m)
        return m

    repeat, month_day, week_day = "不重複", None, None
    date_target: date = None
    rel: datetime = None
    period_from_word = None
    weekday_word = False                # 用了「週三」這種說法（今天已過要順延一週）
    default_h, default_m = (int(x) for x in config.NOTE_DEFAULT_TIME.split(":"))

    # --- 1. 重複 ---
    if find(r"每天|每日"):
        repeat = "每天"
    elif find(r"平日|工作日|每個工作日"):
        repeat = "平日"
    elif (m := find(rf"每(?:個)?(?:週|周|星期|禮拜)([{_WD}])?")):
        repeat = "每週"
        week_day = (6 if m.group(1) in ("日", "天") else WEEKDAYS.index(m.group(1))) if m.group(1) else None
    elif (m := find(rf"每(?:個)?月(?:的)?\s*(?:({_NUM})(?:號|日))?")):
        repeat = "每月"
        month_day = int(_num(m.group(1))) if m.group(1) else None

    # --- 2. 相對時間（N 分鐘／小時／天後）---
    if find(r"半(?:個)?小時(?:之|以)?後"):
        rel = now + timedelta(minutes=30)
    elif (m := find(rf"({_NUMF})\s*(?:個)?(分鐘|分|小時|天)(?:之|以)?後")):
        n, unit = _num(m.group(1)), m.group(2)
        delta = timedelta(days=n) if unit == "天" else timedelta(hours=n) if unit == "小時" else timedelta(minutes=n)
        if unit == "天":
            date_target = (now + delta).date()
        else:
            rel = now + delta

    # --- 3. 日期 ---
    if rel is None and date_target is None:
        if (m := find("|".join(sorted(_DAY_WORDS, key=len, reverse=True)))):
            off, period_from_word = _DAY_WORDS[m.group(0)]
            date_target = now.date() + timedelta(days=off)
        elif (m := find(rf"(下下|下)?(?:週|周|星期|禮拜)([{_WD}])")):
            w = 6 if m.group(2) in ("日", "天") else WEEKDAYS.index(m.group(2))
            if m.group(1):          # 下週X／下下週X：指定那一週的星期幾
                monday = now.date() - timedelta(days=now.weekday()) + timedelta(days=7 * len(m.group(1)))
                date_target = monday + timedelta(days=w)
            else:                   # 週X：最近的那一天（今天就是且時間已過 → 下週，見步驟 5）
                date_target = now.date() + timedelta(days=(w - now.weekday()) % 7)
                weekday_word = True
        elif (m := find(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})")):
            date_target = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        elif (m := find(rf"({_NUM})月({_NUM})(?:日|號)")):
            mo, dy = int(_num(m.group(1))), int(_num(m.group(2)))
            try:
                date_target = date(now.year, mo, dy)
                if date_target < now.date():
                    date_target = date(now.year + 1, mo, dy)
            except ValueError:
                date_target = None
        elif (m := find(r"(?<!\d)(\d{1,2})/(\d{1,2})(?!\d)")):
            try:
                date_target = date(now.year, int(m.group(1)), int(m.group(2)))
                if date_target < now.date():
                    date_target = date(now.year + 1, int(m.group(1)), int(m.group(2)))
            except ValueError:
                date_target = None
        elif repeat != "每月" and (m := find(rf"({_NUM})(?:日|號)")):
            dy = int(_num(m.group(1)))
            y, mo = now.year, now.month
            for _ in range(14):
                try:
                    cand = date(y, mo, dy)
                    if cand >= now.date():
                        date_target = cand
                        break
                except ValueError:
                    pass
                y, mo = (y + 1, 1) if mo == 12 else (y, mo + 1)

    # --- 4. 幾點 ---
    t_hm = None
    if rel is None:
        m = find(rf"(凌晨|早上|早晨|上午|中午|下午|傍晚|晚上|晚間|早|晚)?\s*(?:(\d{{1,2}})[:：](\d{{2}})|({_NUMF})\s*(?:點|时|時|点)(?:\s*(半)|\s*({_NUMF})\s*分?)?)")
        if m:
            period = m.group(1) or period_from_word
            if m.group(2) is not None:
                h, mi = int(m.group(2)), int(m.group(3))
            else:
                h = int(_num(m.group(4)))
                mi = 30 if m.group(5) else (int(_num(m.group(6))) if m.group(6) else 0)
            h = _hour24(h, period)
            if 0 <= h <= 24 and 0 <= mi < 60:
                t_hm = (h % 24, mi)
        elif period_from_word == "晚上":
            t_hm = (20, 0)          # 「明晚」沒說幾點 → 晚上 8 點；「明早」沒說幾點 → 用預設時間

    # --- 5. 組合成提醒時間 ---
    remind: datetime = None
    if rel is not None:
        remind = rel
    elif repeat != "不重複":
        h, mi = t_hm or (default_h, default_m)
        base_date = date_target or now.date()
        if repeat == "每週" and week_day is not None:
            base_date = (date_target or now.date()) + timedelta(days=(week_day - (date_target or now.date()).weekday()) % 7)
        if repeat == "每月" and month_day:
            y, mo = base_date.year, base_date.month
            base_date = date(y, mo, min(month_day, calendar.monthrange(y, mo)[1]))
        cand = datetime.combine(base_date, datetime.min.time()).replace(hour=h, minute=mi)
        if repeat == "每月" and not month_day:
            month_day = cand.day
        if cand > now and not (repeat == "平日" and cand.weekday() >= 5):
            remind = cand
        else:
            remind = _parse(next_occurrence(_fmt(cand), repeat, now, month_day))
    elif date_target is not None or t_hm is not None:
        h, mi = t_hm or (default_h, default_m)
        d = date_target or now.date()
        cand = datetime.combine(d, datetime.min.time()).replace(hour=h, minute=mi)
        if cand <= now:
            if date_target is None:
                cand += timedelta(days=1)                       # 只說幾點、今天已過 → 明天
            elif weekday_word and date_target == now.date():
                cand += timedelta(days=7)                       # 「週三」今天就是週三、時間已過 → 下週
        remind = cand

    # --- 6. 標題 ---
    left = re.sub(r"\s+", " ", "".join(c if c != "\0" else " " for c in s)).strip()
    left = re.sub(r"^(?:請)?(?:提醒我|叫我|記得要|記得|提醒(?=\s))\s*", "", left)
    left = re.sub(r"\s*(?:提醒我|叫我)$", "", left)
    left = re.sub(r"^(?:的|在|於)\s*", "", left)
    title = re.sub(r"^[\s,，、:：;；。\-－]+|[\s,，、:：;；。\-－]+$", "", left).strip()
    if not title:
        title = raw
    summary = ""
    if remind:
        summary = describe_time(_fmt(remind), now) + (f"・{repeat}" if repeat != "不重複" else "")
    return {"title": title, "remind_at": _fmt(remind) if remind else None, "repeat": repeat,
            "month_day": month_day if repeat == "每月" else None, "summary": summary}
