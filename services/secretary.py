# services/secretary.py - 私人秘書：彙整今天的狀況，產生「依輕重緩急排序的建議事項」
# 設計：全部用規則計算（不呼叫 AI），所以穩定、免費、每次打開都一樣快。
#   gather()          查資料庫 → 狀態 dict（會碰資料庫）
#   build_briefing()  狀態 dict → 問候＋總結＋建議事項（純函數，方便測試）
# 建議事項 item 格式：
#   {"level": "urgent|warn|info", "icon": str, "text": str,
#    "page": 要前往的頁面（None＝不用跳轉）, "filters": {widget key: 值}, "button": 按鈕文字}

from datetime import datetime, timedelta

from config import (
    MAIL_ACTIONABLE_CATEGORIES, STALE_DAYS, OWNER_NAME, SECRETARY_MAX_ITEMS,
    SECRETARY_SOON_MINUTES, SECRETARY_MAIL_OLD_DAYS, SECRETARY_TODO_SOON_DAYS,
    SECRETARY_SYNC_STALE_HRS, SYNC_TYPES,
)
from database.db import query_df
from modules.sync_log import last_success_time
from modules.timeutil import now_local, days_since
from services.mail_stats import kpi as mail_kpi
from services.notes import reminder_overview
import config as _cfg

LEVEL_ORDER = {"urgent": 0, "warn": 1, "info": 2}
LEVEL_TAG = {"urgent": "🔴 緊急", "warn": "🟡 注意", "info": "🟢 順手"}
WEEKDAYS = "一二三四五六日"


def _clean(v) -> str:
    return "" if v is None or v != v else str(v)


# ===== 1. 查資料庫，整理成狀態 =====
def gather(now: datetime = None) -> dict:
    now = now or now_local()
    today = now.strftime("%Y-%m-%d")
    soon = (now + timedelta(days=SECRETARY_TODO_SOON_DAYS)).strftime("%Y-%m-%d")

    # --- 今天行程（跨日行程每天都算；已取消不算）---
    ev = query_df(
        """SELECT 標題, 地點, 全天, 開始時間, 結束時間 FROM 行程事件
           WHERE 已取消 = 0 AND substr(開始時間,1,10) <= ? AND substr(COALESCE(結束時間, 開始時間),1,10) >= ?
           ORDER BY 全天 DESC, 開始時間""", (today, today))
    events = [{"title": r["標題"], "place": _clean(r["地點"]), "all_day": bool(r["全天"]),
               "start": _clean(r["開始時間"]), "end": _clean(r["結束時間"])} for _, r in ev.iterrows()]

    # --- 待辦 ---
    td = query_df(
        """SELECT 標題, 到期日 FROM 待辦
           WHERE 狀態 NOT IN ('完成','取消') AND 到期日 IS NOT NULL AND 到期日 <= ?
           ORDER BY 到期日, 優先順序""", (soon,))
    overdue = [r["標題"] for _, r in td.iterrows() if r["到期日"] < today]
    due_today = [r["標題"] for _, r in td.iterrows() if r["到期日"] == today]
    due_soon = [r["標題"] for _, r in td.iterrows() if r["到期日"] > today]

    # --- 信件 ---
    k = mail_kpi()
    marks = ",".join("?" * len(MAIL_ACTIONABLE_CATEGORIES))
    hi = query_df(
        f"""SELECT 主旨 FROM 信件摘要 WHERE 處理狀態='未處理' AND 重要性='高'
            AND AI分類 IN ({marks}) ORDER BY 收信時間 DESC LIMIT 3""", tuple(MAIL_ACTIONABLE_CATEGORIES))
    unanalyzed = query_df("SELECT COUNT(*) AS n FROM 信件摘要 WHERE 處理狀態='未處理' AND AI分類 IS NULL").iloc[0]["n"]
    actionable = query_df(
        f"SELECT COUNT(*) AS n FROM 信件摘要 WHERE 處理狀態='未處理' AND AI分類 IN ({marks})",
        tuple(MAIL_ACTIONABLE_CATEGORIES)).iloc[0]["n"]

    # --- 專案 ---
    pr = query_df("SELECT 專案名稱, 專案代號, 最後異動時間, 下一步 FROM 專案主檔 WHERE 狀態='進行中' ORDER BY 優先順序, 最後異動時間")
    stale = [(_clean(r["專案名稱"]) or _clean(r["專案代號"])) for _, r in pr.iterrows()
             if (days_since(_clean(r["最後異動時間"])) or 0) > STALE_DAYS and _clean(r["最後異動時間"])]

    # --- 同步新鮮度（小時；None＝從沒成功過）---
    fresh = {}
    for t in SYNC_TYPES:
        last = last_success_time(t)
        try:
            fresh[t] = (now.replace(tzinfo=None) - datetime.strptime(last[:19], "%Y-%m-%d %H:%M:%S")).total_seconds() / 3600 if last else None
        except Exception:
            fresh[t] = None

    return {
        "now": now, "events": events,
        "overdue": overdue, "due_today": due_today, "due_soon": due_soon,
        "mail": k, "mail_high_subjects": [r["主旨"] for _, r in hi.iterrows()],
        "mail_unanalyzed": int(unanalyzed), "mail_actionable": int(actionable),
        "active_projects": len(pr), "stale_projects": stale, "fresh": fresh,
        "notes": reminder_overview(now),          # v0.7 記事提醒：soon／later／missed／ringing
    }


# ===== 2. 問候語 =====
def greeting(now: datetime) -> str:
    h = now.hour
    word = "夜深了" if h < 5 else "早安" if h < 11 else "午安" if h < 14 else "下午好" if h < 18 else "晚上好"
    try:
        from services.settings import get_setting, KEY_PROFILE
        name = str((get_setting(KEY_PROFILE, {}) or {}).get("name") or "").strip()   # 設定頁的稱呼優先
    except Exception:
        name = ""
    name = name or OWNER_NAME
    return f"{word}，{name}" if name else word


def _names(items: list, n: int = 2) -> str:
    shown = "、".join(f"「{x}」" for x in items[:n])
    return shown + (f" 等 {len(items)} 項" if len(items) > n else "")


def _next_event(events: list, now: datetime):
    """今天還沒開始的第一場（非全天）→ (event, 還有幾分鐘)；沒有就 (None, None)"""
    for e in events:
        if e["all_day"] or not e["start"]:
            continue
        try:
            st = datetime.strptime(e["start"][:16], "%Y-%m-%d %H:%M")
        except ValueError:
            continue
        minutes = int((st - now.replace(tzinfo=None)).total_seconds() // 60)
        if minutes >= 0:
            return e, minutes
    return None, None


def _countdown(minutes: int) -> str:
    if minutes < 60:
        return f"{minutes} 分鐘後"
    h, m = divmod(minutes, 60)
    return f"{h} 小時" + (f" {m} 分" if m else "") + "後"


# ===== 3. 產生簡報 =====
def build_briefing(s: dict) -> dict:
    now = s["now"]
    items = []

    def add(level, icon, text, page=None, filters=None, button="前往", safe=None):
        # safe＝去識別化版本（不含信件主旨），給 LINE 等外部管道使用
        items.append({"level": level, "icon": icon, "text": text, "safe_text": safe or text,
                      "page": page, "filters": filters or {}, "button": button})

    # --- 行程 ---
    ev, minutes = _next_event(s["events"], now)
    if ev is not None:
        lvl = "urgent" if minutes <= SECRETARY_SOON_MINUTES else "info"
        place = f"（{ev['place']}）" if ev["place"] else ""
        add(lvl, "📅", f"下一場行程 {ev['start'][11:16]}「{ev['title']}」{place}，{_countdown(minutes)}", "📅 行程", None, "看行程")
    elif s["events"] and not all(e["all_day"] for e in s["events"]):
        add("info", "📅", "今天的行程都已經結束了", "📅 行程", None, "看行程")

    # --- 記事提醒（v0.7）---
    # 外送版（safe_text）要不要帶記事標題看 NOTE_TITLE_IN_LINE；標題是自己寫的，預設帶，怕被看到可關
    nt = s.get("notes") or {}
    pick = lambda full, short: full if _cfg.NOTE_TITLE_IN_LINE else short
    for hm, title, minutes in nt.get("soon", [])[:2]:
        when = _countdown(minutes) if minutes > 0 else "現在"
        add("urgent", "⏰", f"{hm} 提醒「{title}」，{when}", "📝 記事", {"note_f_attention": True}, "看記事",
            safe=pick(f"{hm} 提醒「{title}」，{when}", f"{hm} 有一則記事提醒，{when}"))
    if nt.get("missed"):
        n = len(nt["missed"])
        add("warn", "⏰", f"有 {n} 則提醒時間已過卻還沒響：{_names(nt['missed'])}（背景推播 notify_run.py 有在跑嗎？）",
            "📝 記事", {"note_f_attention": True}, "去看看",
            safe=pick(f"有 {n} 則提醒時間已過還沒響：{_names(nt['missed'])}", f"有 {n} 則記事提醒時間已過還沒響"))
    if nt.get("ringing"):
        n = len(nt["ringing"])
        add("info", "🔔", f"有 {n} 則提醒響過還沒確認完成：{_names(nt['ringing'])}", "📝 記事", {"note_f_attention": True}, "去確認",
            safe=pick(f"有 {n} 則提醒響過還沒確認：{_names(nt['ringing'])}", f"有 {n} 則記事提醒響過還沒確認"))
    if nt.get("later"):
        n = len(nt["later"])
        shown = "、".join(f"{hm}「{t}」" for hm, t in nt["later"][:2]) + (f" 等 {n} 則" if n > 2 else "")
        add("info", "⏰", f"今天稍晚還有提醒：{shown}", "📝 記事", {"note_f_attention": True}, "看記事",
            safe=pick(f"今天稍晚還有提醒：{shown}", f"今天稍晚還有 {n} 則記事提醒"))

    # --- 待辦 ---
    if s["overdue"]:
        add("urgent", "✅", f"有 {len(s['overdue'])} 個待辦已逾期：{_names(s['overdue'])}",
            "✅ 待辦", {"todo_f_overdue": True}, "去處理")
    if s["due_today"]:
        add("warn", "✅", f"今天到期 {len(s['due_today'])} 個待辦：{_names(s['due_today'])}", "✅ 待辦", None, "去看看")
    # --- 信件 ---
    m = s["mail"]
    if s["mail_high_subjects"]:
        add("urgent", "📧", f"有 {len(s['mail_high_subjects'])} 封高重要信件還沒處理：{_names(s['mail_high_subjects'])}",
            "📧 信件", None, "去回信", safe=f"有 {len(s['mail_high_subjects'])} 封高重要信件還沒處理")
    if m["oldest_days"] is not None and m["oldest_days"] >= SECRETARY_MAIL_OLD_DAYS:
        add("warn", "📧", f"需回覆／待辦的信最久已經放了 {m['oldest_days']} 天（共 {s['mail_actionable']} 封）", "📧 信件", None, "去處理")
    elif s["mail_actionable"] and not s["mail_high_subjects"]:
        add("info", "📧", f"有 {s['mail_actionable']} 封需回覆／待辦的信，不急但別放太久", "📧 信件", None, "去看看")
    if s["mail_unanalyzed"]:
        add("info", "🤖", f"有 {s['mail_unanalyzed']} 封信還沒分析，按「🤖 AI 摘要」讓我幫你分類（規則先行，很快）", None)
    # --- 專案 ---
    if s["stale_projects"]:
        add("warn", "📁", f"進行中的專案有 {len(s['stale_projects'])} 個超過 {STALE_DAYS} 天沒動：{_names(s['stale_projects'])}",
            "📁 專案", {"proj_f_stale": True}, "看專案")
    # --- 本週到期 ---
    if s["due_soon"] and not s["overdue"] and not s["due_today"]:
        add("info", "🗓", f"未來 {SECRETARY_TODO_SOON_DAYS} 天內有 {len(s['due_soon'])} 個待辦到期：{_names(s['due_soon'])}", "✅ 待辦", None, "去看看")
    # --- 資料新鮮度 ---
    old = [t for t, h in s["fresh"].items() if t != "專案掃描" and (h is None or h > SECRETARY_SYNC_STALE_HRS)]
    if old:
        add("info", "🔄", f"{'、'.join(old)} 超過 {SECRETARY_SYNC_STALE_HRS} 小時沒更新（或還沒同步過），建議先按「⚡ 全部更新」", None)

    items.sort(key=lambda i: LEVEL_ORDER[i["level"]])      # 穩定排序：同級維持加入順序
    items = items[:SECRETARY_MAX_ITEMS]

    urgent = sum(i["level"] == "urgent" for i in items)
    warn = sum(i["level"] == "warn" for i in items)
    n_ev = len(s["events"])
    ev_text = f"今天有 {n_ev} 個行程" if n_ev else "今天沒有行程"
    if urgent:
        headline = f"{ev_text}，有 {urgent} 件事需要你馬上處理，建議從第一項開始。"
    elif warn:
        headline = f"{ev_text}，沒有火燒眉毛的事，不過有 {warn} 件事該留意。"
    else:
        headline = f"{ev_text}，目前沒有需要擔心的事，可以專心推進專案。"
    return {
        "greeting": greeting(now),
        "date": f"{now.strftime('%Y-%m-%d')}（週{WEEKDAYS[now.weekday()]}）",
        "headline": headline, "items": items,
        "mood": "urgent" if urgent else "warn" if warn else "ok",
    }
