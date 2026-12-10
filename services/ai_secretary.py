# services/ai_secretary.py - AI 秘書一句話總結（v0.7.3）
# 做法：程式先把待辦／專案／行程／記事整理成一份精簡文字，再交給本地模型回答「今天先做什麼」。
# 模型只提供建議，不會改任何資料。預設只用本地模型（AI_SUMMARY_LOCAL_ONLY），記事全文不會送雲端。
# 模型沒開 → 回傳 ok=False 與說明，畫面照常（規則版簡報不受影響）。

import hashlib
from datetime import timedelta

import config
from database.db import query_df
from modules.ai_engine import call_ai, last_engine
from modules.timeutil import now_local
from services.notes import effective_time
from services import settings as _settings

PRIORITY_NAME = {1: "高", 2: "中", 3: "低"}


def _c(v) -> str:
    return "" if v is None or (isinstance(v, float) and v != v) else str(v).strip()


def _short(text: str, n: int) -> str:
    t = " ".join(_c(text).split())
    return t if len(t) <= n else t[:n] + "…"


# ===== 1. 整理資料（純資料庫查詢，不呼叫模型）=====
def build_context(now=None) -> str:
    """把今天要給模型看的資料整理成一段文字；沒有任何資料時回傳空字串"""
    now = now or now_local()
    today = now.strftime("%Y-%m-%d")
    end = (now + timedelta(days=config.AI_SUMMARY_EVENT_DAYS)).strftime("%Y-%m-%d")
    lines = [f"現在：{now.strftime('%Y-%m-%d %H:%M')}（週{'一二三四五六日'[now.weekday()]}）"]
    n_over = int(query_df("SELECT COUNT(*) n FROM 待辦 WHERE 狀態 NOT IN ('完成','取消') AND 到期日 < ?", (today,)).iloc[0]["n"])
    n_today = int(query_df("SELECT COUNT(*) n FROM 待辦 WHERE 狀態 NOT IN ('完成','取消') AND 到期日 = ?", (today,)).iloc[0]["n"])
    n_ev = int(query_df("SELECT COUNT(*) n FROM 行程事件 WHERE 已取消 = 0 AND substr(開始時間,1,10) = ?", (today,)).iloc[0]["n"])
    lines.append(f"統計：逾期待辦 {n_over} 筆、今天到期待辦 {n_today} 筆、今天行程 {n_ev} 場")

    # --- 待辦（未完成，逾期與快到期的排前面）---
    td = query_df(
        """SELECT t.標題, t.到期日, t.優先順序, t.狀態, p.專案名稱
           FROM 待辦 t LEFT JOIN 專案主檔 p ON p.id = t.專案_id
           WHERE t.狀態 NOT IN ('完成','取消')
           ORDER BY (t.到期日 IS NULL), t.到期日, t.優先順序 LIMIT ?""", (config.AI_SUMMARY_MAX_TODOS,))
    if len(td):
        lines.append("【待辦】")
        for _, r in td.iterrows():
            due = _c(r["到期日"])
            tag = "已逾期" if due and due < today else ("今天到期" if due == today else (f"到期{due}" if due else "沒訂期限"))
            proj = f"｜專案：{_c(r['專案名稱'])}" if _c(r["專案名稱"]) else ""
            lines.append(f"- {_c(r['標題'])}（優先{PRIORITY_NAME.get(int(r['優先順序']), '中')}｜{tag}｜{_c(r['狀態'])}{proj}）")

    # --- 專案（進行中）---
    pr = query_df("SELECT 專案名稱, 最後異動時間, 下一步 FROM 專案主檔 WHERE 狀態='進行中' ORDER BY 優先順序, 最後異動時間 LIMIT 10")
    if len(pr):
        lines.append("【進行中專案】")
        for _, r in pr.iterrows():
            last = _c(r["最後異動時間"])[:10] or "不明"
            nxt = f"｜下一步：{_short(r['下一步'], 40)}" if _c(r["下一步"]) else ""
            lines.append(f"- {_c(r['專案名稱'])}（最後異動 {last}{nxt}）")

    # --- 行程（今天起算幾天）---
    ev = query_df(
        """SELECT 標題, 全天, 開始時間 FROM 行程事件
           WHERE 已取消 = 0 AND substr(開始時間,1,10) BETWEEN ? AND ? ORDER BY 開始時間 LIMIT 12""", (today, end))
    if len(ev):
        lines.append("【行程】")
        for _, r in ev.iterrows():
            st = _c(r["開始時間"])
            lines.append(f"- {st[:10]} {'全天' if r['全天'] else st[11:16]} {_c(r['標題'])}")

    # --- 記事：釘選的＋近期有提醒的（含內容摘要）---
    notes = query_df(
        """SELECT id, 標題, 內容, 釘選, 提醒時間, 貪睡到, 提醒狀態 FROM 記事
           WHERE 釘選 = 1 OR (提醒狀態 IN ('待響','已響') AND substr(COALESCE(貪睡到, 提醒時間),1,10) <= ?)
           ORDER BY 釘選 DESC, COALESCE(貪睡到, 提醒時間) LIMIT ?""", (end, config.AI_SUMMARY_MAX_NOTES))
    if len(notes):
        lines.append("【記事】")
        for _, r in notes.iterrows():
            eff = effective_time(r)
            when = f"｜提醒 {eff[:16]}" if _c(r["提醒狀態"]) in ("待響", "已響") and eff else ""
            pin = "📌" if r["釘選"] else ""
            body = f"：{_short(r['內容'], config.AI_SUMMARY_NOTE_CHARS)}" if _c(r["內容"]) else ""
            lines.append(f"- {pin}{_c(r['標題'])}{when}{body}")

    return "" if len(lines) == 2 else "\n".join(lines)


def context_hash(ctx: str) -> str:
    """資料有沒有變動（畫面用來提示「資料已變動，建議重新產生」）；時間那行不算"""
    body = "\n".join(ctx.splitlines()[1:])   # 第一行是「現在」時間，不算
    return hashlib.md5(body.encode("utf-8")).hexdigest()


# ===== 2. 產生總結 =====
def generate_summary(now=None, ai_func=None) -> dict:
    """
    回傳 {ok, text, engine, error, hash, time}。ai_func 可注入假的（測試用）。
    資料庫是空的 → ok=False（不呼叫模型）；模型回 [ERR]／空字串 → ok=False 並帶說明。
    """
    now = now or now_local()
    ctx = build_context(now)
    out = {"ok": False, "text": "", "engine": "", "error": "", "hash": context_hash(ctx) if ctx else "",
           "time": now.strftime("%H:%M")}
    if not ctx:
        out["error"] = "目前沒有待辦、專案、行程或記事可以總結"
        return out
    ai_func = ai_func or call_ai
    local_only = bool(_settings.get_setting(_settings.KEY_AI_LOCAL, config.AI_SUMMARY_LOCAL_ONLY))   # 設定頁優先
    who = _settings.profile_for_ai() if local_only else ""     # ⚠️ 個人資料只在「只用本地模型」時才交給 AI
    prompt = f"以下是我的工作資料，請告訴我今天該怎麼安排：\n\n{ctx}"
    if who:
        prompt = f"{who}\n\n{prompt}"
    try:
        text = ai_func(prompt, system_prompt=config.AI_SUMMARY_SYSTEM_PROMPT,
                       temperature=config.AI_SUMMARY_TEMPERATURE,
                       allow_cloud=not local_only)
    except TypeError:                       # 假的／舊的 ai_func 沒有 allow_cloud 參數
        text = ai_func(prompt, system_prompt=config.AI_SUMMARY_SYSTEM_PROMPT,
                       temperature=config.AI_SUMMARY_TEMPERATURE)
    text = (text or "").strip()
    if not text:
        out["error"] = "模型沒有回答（若用 thinking 模型會這樣，請換成 Qwen2.5 之類）"
    elif text.startswith("[ERR]"):
        out["error"] = text[5:].strip()
    else:
        out.update(ok=True, text=text, engine=last_engine() or "")
    return out
