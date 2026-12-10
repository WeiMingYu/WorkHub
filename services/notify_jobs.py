# services/notify_jobs.py - 決定「現在該推播什麼」（v0.5）
# run_once() 每次被呼叫（工作排程器每 10～15 分鐘跑一次，或 --loop 常駐）就檢查一遍：
#   1. 晨間簡報   到了 LINE_MORNING_TIME 之後，當天第一次執行時發，一天一次
#   2. 行程提醒   非全天行程開始前 LINE_EVENT_REMIND_MIN 分鐘內，每場一次
#   3. 緊急事項   逾期待辦／高重要信件；同一件事一天一次；晨間簡報之前不發（會併進簡報）
#   4. 記事提醒   記事設的提醒時間到了（v0.7）；你自己設的時間，預設不受安靜時段限制（NOTE_IGNORE_QUIET）
# 防吵：安靜時段不發；去重靠「通知紀錄」表；同一則失敗太多次當天不再試。

import hashlib
from datetime import datetime

import config
from database.db import execute, query_df
from modules.timeutil import now_local
from services.notifiers import get_notifier
from services import notes as notes_svc, identity
from services.secretary import gather, build_briefing, LEVEL_TAG


def _hm(text: str):
    h, m = text.split(":")
    return int(h) * 60 + int(m)


def in_quiet_hours(now: datetime) -> bool:
    cur = now.hour * 60 + now.minute
    a, b = _hm(config.LINE_QUIET_START), _hm(config.LINE_QUIET_END)
    return (a <= cur < b) if a < b else (cur >= a or cur < b)      # 支援跨午夜（22:00～07:00）


# ===== 紀錄與去重 =====
def already_sent(key: str) -> bool:
    return query_df("SELECT 1 FROM 通知紀錄 WHERE 去重鍵=? AND 狀態='已送出' LIMIT 1", (key,)).shape[0] > 0


def too_many_fails(key: str, today: str) -> bool:
    n = query_df("SELECT COUNT(*) AS n FROM 通知紀錄 WHERE 去重鍵=? AND 狀態='失敗' AND substr(發送時間,1,10)=?",
                 (key, today)).iloc[0]["n"]
    return n >= config.LINE_MAX_FAILS_PER_KEY


_RUN_NOW = None        # run_once 傳入的「現在」；紀錄時間跟著它走，「今天失敗幾次」才會和判斷用的日期一致（測試可固定時間）


def _log(kind, key, content, channel, status, error=""):
    if _RUN_NOW is not None:
        execute("INSERT INTO 通知紀錄 (類型, 去重鍵, 內容, 管道, 狀態, 錯誤訊息, 發送時間) VALUES (?,?,?,?,?,?,?)",
                (kind, key, content, channel, status, error or None, _RUN_NOW.strftime(config.DATETIME_FORMAT)))
    else:
        execute("INSERT INTO 通知紀錄 (類型, 去重鍵, 內容, 管道, 狀態, 錯誤訊息) VALUES (?,?,?,?,?,?)",
                (kind, key, content, channel, status, error or None))


def _deliver(notifier, kind, keys, text):
    """送出一則訊息並為每個 key 寫紀錄；回傳結果 dict"""
    ok, err = notifier.send(text)
    status = ("模擬" if notifier.mode == "dry" else "已送出") if ok else "失敗"
    for k in keys:
        _log(kind, k, text, notifier.name, status, err)
    return {"type": kind, "keys": keys, "status": status, "error": err, "text": text}


# ===== 訊息內容 =====
def _item_text(it, safe: bool) -> str:
    return it["safe_text"] if safe else it["text"]


def build_morning_text(brief: dict, safe: bool = True) -> str:
    lines = [f"🌅 {brief['greeting']}", brief["date"], "", brief["headline"]]
    if brief["items"]:
        lines += ["", "建議先處理："]
        lines += [f"{LEVEL_TAG[it['level']].split()[0]} {it['icon']} {_item_text(it, safe)}" for it in brief["items"]]
    return "\n".join(lines)


def build_urgent_text(items: list, safe: bool = True) -> str:
    return "\n".join(["🔴 緊急事項"] + [f"{it['icon']} {_item_text(it, safe)}" for it in items])


def _event_reminders(state: dict, now: datetime):
    """回傳 [(key, text)]：非全天、今天還沒開始、且在提醒視窗內的行程"""
    out = []
    for e in state["events"]:
        if e["all_day"] or not e["start"]:
            continue
        try:
            st = datetime.strptime(e["start"][:16], "%Y-%m-%d %H:%M")
        except ValueError:
            continue
        minutes = int((st - now.replace(tzinfo=None)).total_seconds() // 60)
        if 0 <= minutes <= config.LINE_EVENT_REMIND_MIN:
            place = f"（{e['place']}）" if e["place"] else ""
            out.append((f"event:{e['title']}:{e['start'][:16]}",
                        f"⏰ {e['start'][11:16]}「{e['title']}」{place}，還有 {minutes} 分鐘"))
    return out


# ===== 記事提醒（v0.7）=====
def build_note_text(due: list) -> str:
    """把這一輪到期的記事提醒合成一則訊息（一次響好幾個不要洗版）。標題與內容片段是否帶出看 NOTE_TITLE_IN_LINE"""
    if len(due) == 1:
        lines = ["⏰ 記事提醒"]
    else:
        lines = [f"⏰ 記事提醒（{len(due)} 則）"]
    for r in due:
        title = r["標題"] if config.NOTE_TITLE_IN_LINE else "你有一則記事提醒"
        extra = []
        if r["late_min"] >= 5:
            extra.append(f"原訂 {r['effective'][11:16]}，晚了 {r['late_min']} 分")
        if r.get("重複") and r["重複"] != "不重複":
            extra.append(r["重複"])
        lines.append(f"・{title}" + (f"（{'，'.join(extra)}）" if extra else ""))
        if config.NOTE_TITLE_IN_LINE and r.get("內容"):
            first = str(r["內容"]).strip().splitlines()[0][:80]
            if first:
                lines.append(f"　{first}")
    lines.append("到 workhub「📝 記事」可以貪睡或完成")
    return "\n".join(lines)


def _note_reminders(now: datetime, notifier) -> list:
    """送出到期的記事提醒；真的送出才推進狀態（模擬模式不動，才不會吃掉提醒）"""
    if not config.NOTE_REMIND_ENABLED:
        return []
    today = now.strftime("%Y-%m-%d")
    notes_svc.expire_missed(now)                       # 過期太久（電腦關機）的不補送
    todo = []
    for r in notes_svc.due_reminders(now):
        key = f"note:{r['id']}:{r['effective']}"
        if already_sent(key):                          # 送出了但上次沒來得及推進狀態 → 補推進，不重送
            notes_svc.mark_rung(r["id"], now)
            continue
        if too_many_fails(key, today):
            continue
        todo.append((key, r))
    if not todo:
        return []
    res = _deliver(notifier, "記事提醒", [k for k, _ in todo], build_note_text([r for _, r in todo]))
    if res["status"] == "已送出":
        for _, r in todo:
            notes_svc.mark_rung(r["id"], now)
    return [res]


# ===== 主流程 =====
def run_once(now: datetime = None, notifier=None, state: dict = None) -> list:
    """檢查一遍並推播；回傳每則的結果 list（沒有東西要發就是空 list）"""
    global _RUN_NOW
    now = now or now_local()
    _RUN_NOW = now
    if notifier is None:
        notifier, _ = get_notifier()
    if in_quiet_hours(now):
        # 安靜時段：晨間簡報、行程、緊急事項都不發；只有你自己設的記事提醒（預設）照響
        results = _note_reminders(now, notifier) if config.NOTE_IGNORE_QUIET else []
        return results or [{"type": "略過", "keys": [], "status": "安靜時段", "error": "", "text": ""}]

    today = now.strftime("%Y-%m-%d")
    state = state or gather(now)
    brief = build_briefing(state)
    safe = not config.LINE_INCLUDE_MAIL_SUBJECT
    results = _note_reminders(now, notifier)      # 記事提醒先處理（你自己設的時間最優先）
    covered = set()        # 這次晨間簡報已包含的緊急事項 key（不論模擬或真送，同一輪不重複再發）

    # 作息（設定頁的個人資料）：非工作日不發晨間簡報與緊急事項；下班後不發緊急事項。行程提醒與記事提醒不受影響。沒設定＝不限制
    profile = identity.S.get_profile()
    workday = identity.is_workday(now, profile)
    morning_due = (workday and config.LINE_MORNING_ENABLED and now.hour * 60 + now.minute >= _hm(config.LINE_MORNING_TIME))
    morning_key = f"morning:{today}"
    urgent_items = [i for i in brief["items"] if i["level"] == "urgent" and i["icon"] not in ("📅", "⏰")]   # 行程／記事提醒各有自己的提醒機制，不併入緊急事項
    urgent_key = lambda it: f"urgent:{today}:{hashlib.md5(it['safe_text'].encode('utf-8')).hexdigest()[:8]}"

    # 1. 晨間簡報（同時把簡報裡已包含的緊急事項標記成已送，避免馬上又推一次）
    if morning_due and not already_sent(morning_key) and not too_many_fails(morning_key, today):
        r = _deliver(notifier, "晨間簡報", [morning_key], build_morning_text(brief, safe))
        results.append(r)
        if r["status"] != "失敗":
            covered = {urgent_key(it) for it in urgent_items}
            if notifier.mode != "dry":
                for it in urgent_items:
                    _log("緊急事項", urgent_key(it), "（已包含在晨間簡報）", notifier.name, "已送出")

    # 2. 行程提醒
    if config.LINE_EVENT_ENABLED:
        for key, text in _event_reminders(state, now):
            if not already_sent(key) and not too_many_fails(key, today):
                results.append(_deliver(notifier, "行程提醒", [key], text))

    # 3. 緊急事項（有開晨間簡報時，簡報之前不發，會併進簡報）
    hold = (config.LINE_MORNING_ENABLED and not morning_due and workday)      # 非工作日沒有晨間簡報可併，也不發緊急事項
    off_duty = (not workday) or (not identity.in_work_hours(now, profile))
    if config.LINE_URGENT_ENABLED and not hold and not off_duty:
        fresh = [it for it in urgent_items if urgent_key(it) not in covered and not already_sent(urgent_key(it)) and not too_many_fails(urgent_key(it), today)]
        if fresh:
            results.append(_deliver(notifier, "緊急事項", [urgent_key(it) for it in fresh], build_urgent_text(fresh, safe)))
    return results


def send_test(notifier=None) -> dict:
    """發一則測試訊息（不受安靜時段與去重限制），用來確認 token／userId 設定正確"""
    if notifier is None:
        notifier, _ = get_notifier()
    key = f"test:{now_local().strftime('%Y-%m-%d %H:%M:%S')}"
    return _deliver(notifier, "測試", [key], "✅ workhub 測試訊息：LINE 推播設定正常")
