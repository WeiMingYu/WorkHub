# modules/ai_engine.py - AI 呼叫：多個本地模型引擎依序嘗試 → Claude API fallback（v0.7.2）
# 引擎清單在 config.AI_PROVIDERS（LM Studio／Ollama／llama.cpp／vLLM／Jan… 都可以），
# 使用者只要改 config（或在 config_local.py 寫 AI_PROVIDER_OVERRIDES）就能增減、換順序、換模型。
# 兩種協定：
#   openai  OpenAI 相容：GET {base}/models、POST {base}/chat/completions（大多數本地工具都支援）
#   ollama  Ollama 原生：GET {base}/api/tags、POST {base}/api/chat

import time
from urllib.parse import urlparse

import requests

import config
from config import (
    LM_TIMEOUT, CLAUDE_API_KEY, CLAUDE_MODEL, CLAUDE_MAX_TOKENS,
    AI_MAX_TOKENS, AI_TEMPERATURE, AI_SYSTEM_PROMPT,
)

_LAST_ENGINE = None          # 最近一次成功回答的引擎，例如 "Ollama / qwen2.5:7b"
_OFFLINE_UNTIL = {}          # 引擎名稱 → 這個時間之前不再重試（剛偵測到連不上）


def last_engine():
    """最近一次 call_ai 成功時用的引擎（"名稱 / 模型"），還沒有成功過就是 None"""
    return _LAST_ENGINE


# ===== 1. 引擎清單（合併 OVERRIDES、排序、整理網址）=====
def _normalize_url(p: dict) -> str:
    url = str(p.get("base_url") or "").strip().rstrip("/")
    if not url:
        return ""
    path = urlparse(url).path.rstrip("/")
    if p["type"] == "ollama":
        for tail in ("/v1", "/api"):
            if path.endswith(tail):
                url = url[: -len(tail)]
                break
    elif path == "":
        url += "/v1"                         # openai 相容服務的路徑幾乎都是 /v1
    return url


def _finalize(p: dict) -> dict:
    """把一個引擎設定整理乾淨（type／model／enabled／網址／名稱）"""
    p = dict(p)
    p["type"] = p.get("type") if p.get("type") in ("openai", "ollama") else "openai"
    p["model"] = str(p.get("model") or "").strip()
    p["enabled"] = bool(p.get("enabled", False))
    p["base_url"] = _normalize_url(p)
    p["name"] = str(p.get("name") or p["base_url"] or "未命名")
    return p


def _db_settings():
    """畫面上改的設定（services/settings）；資料庫沒準備好就當作沒有"""
    try:
        from services import settings as S
        return S.get_setting(S.KEY_AI_OVERRIDES, None), S.get_setting(S.KEY_AI_ORDER, None)
    except Exception:
        return None, None


def get_providers(include_disabled: bool = False, use_db: bool = True) -> list:
    """
    引擎清單（list of dict）。每次呼叫都讀設定，所以改了不用重開。
    優先順序：畫面設定（設定頁，存資料庫）＞ config_local 的 AI_PROVIDER_OVERRIDES／ORDER ＞ config.AI_PROVIDERS。
    OVERRIDES：名字相同＝覆蓋欄位；新名字＝新增一個引擎。use_db=False 只看 config（設定頁用來算「改了哪些」）。
    """
    base = [dict(p) for p in (config.AI_PROVIDERS or [])]
    by_name = {p.get("name"): p for p in base}
    db_over, db_order = _db_settings() if use_db else (None, None)
    for over in (config.AI_PROVIDER_OVERRIDES or {}, db_over or {}):
        for name, fields in over.items():
            if name in by_name:
                by_name[name].update(fields or {})
            else:
                new = {"name": name, "type": "openai", "base_url": "", "model": "", "enabled": True}
                new.update(fields or {})
                new["name"] = name
                base.append(new)
                by_name[name] = new
    order = list(db_order) if db_order else list(config.AI_PROVIDER_ORDER or [])
    if order:
        base.sort(key=lambda p: order.index(p["name"]) if p.get("name") in order else len(order))   # 穩定排序
    out = []
    for p in base:
        p = _finalize(p)
        if include_disabled or p["enabled"]:
            out.append(p)
    return out


def _headers(p: dict) -> dict:
    key = p.get("api_key")
    return {"Authorization": f"Bearer {key}"} if key else {}


def _health_url(p: dict) -> str:
    return p["base_url"] + ("/api/tags" if p["type"] == "ollama" else "/models")


def _chat_url(p: dict) -> str:
    return p["base_url"] + ("/api/chat" if p["type"] == "ollama" else "/chat/completions")


# ===== 2. 單一引擎的連線狀態 =====
def _models_from(p: dict, resp) -> list:
    try:
        data = resp.json()
    except Exception:
        return []
    if p["type"] == "ollama":
        items = data.get("models", []) if isinstance(data, dict) else []
        return [str(m.get("name") or m.get("model")) for m in items if isinstance(m, dict) and (m.get("name") or m.get("model"))]
    items = data.get("data", []) if isinstance(data, dict) else []
    return [str(m.get("id")) for m in items if isinstance(m, dict) and m.get("id")]


def _hint_offline(p: dict) -> str:
    if p["type"] == "ollama":
        return "執行 ollama serve，並用 ollama pull 下載模型；確認 base_url（預設 http://localhost:11434）"
    if "lm studio" in p["name"].lower():
        return "到 LM Studio 開啟 Local Server（預設 port 1234）並載入模型"
    return f"確認 {p['name']} 已啟動，且 config 的 base_url（{p['base_url']}）與 port 正確"


def provider_status(p: dict, get=None) -> dict:
    """
    偵測一個引擎，回傳給畫面用的狀態。get 可注入假的 requests.get（測試用）。
      level: ok（連得上且有要用的模型）／warn（連得上但清單裡找不到設定的模型）／off（連不上）
      model_used: 實際會用的模型（model 留空時 ＝ 服務回報的第一個）
    """
    get = get or requests.get
    out = {"name": p["name"], "type": p["type"], "base_url": p["base_url"], "configured_model": p["model"],
           "level": "off", "online": False, "models": [], "model_used": p["model"],
           "error": "", "title": "", "detail": "", "hint": ""}
    if not p["base_url"]:
        out.update(title="設定不完整", detail="base_url 是空的", hint="到 config 補上 base_url")
        return out
    try:
        kw = {"timeout": LM_TIMEOUT}
        if _headers(p):
            kw["headers"] = _headers(p)
        resp = get(_health_url(p), **kw)
        if resp.status_code != 200:
            out["error"] = f"HTTP {resp.status_code}"
        else:
            out["online"] = True
            out["models"] = _models_from(p, resp)
    except Exception as e:
        out["error"] = type(e).__name__

    if not out["online"]:
        out.update(title="未連線", detail=f"連不上 {p['base_url']}" + (f"（{out['error']}）" if out["error"] else ""),
                   hint=_hint_offline(p))
        return out

    models = out["models"]
    if not p["model"]:                                     # 沒指定模型 → 自動用第一個
        out["model_used"] = models[0] if models else ""
        out.update(level="ok", title="已連線",
                   detail=f"自動選用 {models[0]}" if models else "已連線（沒回報模型清單）")
        return out
    want = p["model"].lower()
    found = any(want in m.lower() or m.lower() in want for m in models)
    if found or not models:                                # 沒回報清單（舊版）就當作可用
        out.update(level="ok", title="已連線", detail=f"模型 {p['model']}")
    else:
        shown = "、".join(models[:3]) + ("…" if len(models) > 3 else "")
        out.update(level="warn", title="已連線，但找不到設定的模型",
                   detail=f"設定 {p['model']}；{p['name']} 目前：{shown}",
                   hint=f"到 {p['name']} 載入／下載該模型，或改 config 的 model")
    return out


# ===== 3. 整體狀態（畫面顯示用）=====
def ai_status(get=None) -> dict:
    """
    偵測所有已啟用的引擎，回傳整體狀態：
      level: ok（至少一個可用）／warn（有連上但模型不對）／off（都連不上，或沒有啟用任何引擎）
      providers: 每個引擎的 provider_status；active: 目前會優先使用的引擎名稱（沒有就 None）
      title／detail／hint: 給畫面顯示的文字；claude_fallback: 沒有本地引擎時是否有 Claude API 金鑰
    """
    enabled = get_providers()
    sts = [provider_status(p, get) for p in enabled]
    out = {"level": "off", "online": False, "providers": sts, "active": None, "active_model": "",
           "models": [], "claude_fallback": bool(CLAUDE_API_KEY), "error": "", "title": "", "detail": "", "hint": "",
           "configured_model": ""}
    oks = [s for s in sts if s["level"] == "ok"]
    online = [s for s in sts if s["online"]]
    if oks:
        a = oks[0]
        others = len(oks) - 1
        out.update(level="ok", online=True, active=a["name"], active_model=a["model_used"], models=a["models"],
                   configured_model=a["configured_model"], title=f"已連線：{a['name']}",
                   detail=(f"模型 {a['model_used']}" if a["model_used"] else a["detail"]) + (f"（另有 {others} 個備用可用）" if others else ""))
    elif online:
        a = online[0]
        out.update(level="warn", online=True, active=a["name"], models=a["models"], configured_model=a["configured_model"],
                   title=a["title"], detail=a["detail"], hint=a["hint"])
    elif not sts:
        out.update(title="沒有啟用任何本地模型", detail="AI 摘要只靠規則與 Gmail 標籤" + ("，必要時用 Claude API" if CLAUDE_API_KEY else ""),
                   hint="到 config.py 的 AI_PROVIDERS 把要用的 enabled 改成 True（或在 config_local.py 用 AI_PROVIDER_OVERRIDES）")
    else:
        names = "、".join(s["name"] for s in sts)
        fb = "改用 Claude API" if CLAUDE_API_KEY else "AI 摘要無法執行，信件只靠規則與 Gmail 標籤分類"
        out.update(title="未連線", detail=f"{fb}（已啟用：{names}）", hint=sts[0]["hint"], error=sts[0]["error"])
    return out


# ===== 4. 呼叫一個引擎 =====
def _call_provider(p: dict, model: str, prompt: str, system_prompt: str, temperature: float) -> str:
    messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": prompt}]
    if p["type"] == "ollama":
        payload = {"model": model, "messages": messages, "stream": False,
                   "options": {"temperature": temperature, "num_predict": AI_MAX_TOKENS}}
    else:
        payload = {"model": model, "messages": messages, "max_tokens": AI_MAX_TOKENS,
                   "temperature": temperature, "stream": False}
        if not model:
            payload.pop("model")
    resp = requests.post(_chat_url(p), json=payload, headers=_headers(p) or None, timeout=config.AI_CALL_TIMEOUT)
    resp.raise_for_status()
    data = resp.json()
    if p["type"] == "ollama":
        return str(data["message"]["content"]).strip()
    return str(data["choices"][0]["message"]["content"]).strip()


# ===== 5. 呼叫 Claude API =====
def _call_claude_api(prompt: str, system_prompt: str, temperature: float) -> str:
    """呼叫 Claude API（需要 ANTHROPIC_API_KEY 環境變數）"""
    import anthropic
    client = anthropic.Anthropic(api_key=CLAUDE_API_KEY)
    message = client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=CLAUDE_MAX_TOKENS,
        temperature=temperature,
        system=system_prompt,
        messages=[{"role": "user", "content": prompt}]
    )
    return message.content[0].text.strip()


# ===== 6. 對外主函數：依序嘗試 =====
def call_ai(
    prompt: str,
    system_prompt: str = AI_SYSTEM_PROMPT,
    temperature: float = AI_TEMPERATURE,
    allow_cloud: bool = True,
) -> str:
    """
    依序嘗試：已啟用的本地引擎（照 config 順序）→ Claude API → 最終錯誤訊息。
    某個引擎連不上、出錯或回空字串（thinking model）就換下一個；剛偵測到連不上的引擎
    AI_OFFLINE_RETRY_SEC 秒內不再重試（連續分析很多封信時不要每封都等 timeout）。

    allow_cloud=False：只准用本地引擎，不會把資料送去 Claude API（內容含記事全文等私人資料時用）。

    Returns:
        AI 回應字串，失敗時回傳以 [ERR] 開頭的錯誤訊息；用了哪個引擎看 last_engine()
    """
    global _LAST_ENGINE
    now = time.time()
    for p in get_providers():
        if _OFFLINE_UNTIL.get(p["name"], 0) > now:
            continue
        st = provider_status(p)
        if not st["online"]:
            _OFFLINE_UNTIL[p["name"]] = now + config.AI_OFFLINE_RETRY_SEC
            continue
        _OFFLINE_UNTIL.pop(p["name"], None)
        model = st["model_used"] or p["model"]
        try:
            text = _call_provider(p, model, prompt, system_prompt, temperature)
            if text:                      # ⚠️ thinking model 會回空字串，空的就往下一個引擎
                _LAST_ENGINE = f"{p['name']} / {model}" if model else p["name"]
                return text
        except Exception:
            pass                          # 這個引擎有跑但呼叫失敗，往下一個

    if CLAUDE_API_KEY and allow_cloud:
        try:
            text = _call_claude_api(prompt, system_prompt, temperature)
            _LAST_ENGINE = f"Claude API / {CLAUDE_MODEL}"
            return text
        except Exception:
            pass

    if not allow_cloud:
        return "[ERR] 本地模型都無法連線（這項功能設定為不送雲端），請確認 config 的 AI_PROVIDERS 並開啟本地模型服務"
    return "[ERR] 所有 AI 引擎都無法連線，請確認本地模型服務（config 的 AI_PROVIDERS）或 ANTHROPIC_API_KEY 設定"
