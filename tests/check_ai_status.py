import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.helpers import ROOT, MAIN, setup, seed
setup()          # ⚠️ 要在 import config 之前：改用暫存資料庫
import config
seed()
import requests
from streamlit.testing.v1 import AppTest
from modules import ai_engine as A

fails = []
def ok(c, l):
    print(("[ok]  " if c else "[FAIL] ") + l)
    if not c: fails.append(l)

class Resp:
    def __init__(s, code=200, data=None): s.status_code = code; s._d = data
    def json(s): return {"data": s._d} if s._d is not None else (_ for _ in ()).throw(ValueError("no json"))
def get_ok(models):  return lambda url, timeout=None, **kw: Resp(200, [{"id": m} for m in models])
def get_err(exc):    return lambda url, timeout=None, **kw: (_ for _ in ()).throw(exc)
def get_code(code):  return lambda url, timeout=None, **kw: Resp(code)

# ===== 1. ai_status 判斷 =====
s = A.ai_status(get_ok(["qwen2.5-7b-instruct", "other"]))
ok(s["level"] == "ok" and s["online"] and "qwen2.5-7b-instruct" in s["detail"], "已連線且有設定的模型 → ok")
s = A.ai_status(get_ok(["lmstudio-community/Qwen2.5-7B-Instruct-GGUF/qwen2.5-7b-instruct-q4_k_m.gguf"]))
ok(s["level"] == "ok", "模型 id 帶路徑／大小寫不同仍視為找到")
s = A.ai_status(get_ok(["llama-3-8b", "gemma", "phi", "mistral"]))
ok(s["level"] == "warn" and "找不到" in s["title"] and "llama-3-8b" in s["detail"] and s["hint"], "已連線但沒有設定的模型 → warn，列出目前模型並提示")
ok(A.ai_status(get_ok([]))["level"] == "ok", "LM Studio 沒回報清單（舊版）→ 當作可用")
s = A.ai_status(get_err(ConnectionError("refused")))
ok(s["level"] == "off" and not s["online"] and s["error"] == "ConnectionError" and "Local Server" in s["hint"], "連不上 → off，提示開 Local Server")
ok(A.ai_status(get_code(500))["error"] == "HTTP 500" and A.ai_status(get_code(500))["level"] == "off", "HTTP 500 → off")
old_key = A.CLAUDE_API_KEY
A.CLAUDE_API_KEY = ""
ok("只靠規則" in A.ai_status(get_err(OSError()))["detail"], "沒連線也沒 Claude 金鑰 → 說明只靠規則與 Gmail 標籤")
A.CLAUDE_API_KEY = "sk-test"
s = A.ai_status(get_err(OSError()))
ok("Claude API" in s["detail"] and s["claude_fallback"], "沒連線但有 Claude 金鑰 → 說明改用 Claude API")
A.CLAUDE_API_KEY = old_key
ok(A.ai_status(lambda url, timeout=None, **kw: Resp(200, None))["level"] == "ok", "回傳不是 JSON 也不會炸")

# ===== 2. 畫面：側邊欄燈號、頁面一行說明、重新偵測 =====
real_get = requests.get
try:
    requests.get = get_ok(["qwen2.5-7b-instruct"])
    at = AppTest.from_file(str(MAIN), default_timeout=30).run()
    side = " ".join(str(m.value) for m in at.sidebar.markdown) + " ".join(str(c.value) for c in at.sidebar.caption)
    ok(not at.exception, "首頁載入無錯誤")
    ok("🟢" in side and "已連線" in side and "qwen2.5-7b-instruct" in side, "側邊欄：綠燈、已連線、模型名稱")
    today_cap = " ".join(str(c.value) for c in at.caption)
    ok("🟢 本地模型 已連線：LM Studio" in today_cap, "今天頁 AI 按鈕旁有狀態說明")
    at.sidebar.radio[0].set_value("📧 信件").run()
    ok("🟢 本地模型 已連線：LM Studio" in " ".join(str(c.value) for c in at.caption) and not at.exception, "信件頁也有狀態說明")
    ok(any(b.key == "ai_status_refresh" for b in at.sidebar.button), "側邊欄有「重新偵測」按鈕")

    # 連線中途斷掉：10 秒內不會重新偵測（避免拖慢），按「重新偵測」才更新
    requests.get = get_err(ConnectionError("down"))
    at.sidebar.radio[0].set_value("✅ 待辦").run()
    side = " ".join(str(m.value) for m in at.sidebar.markdown)
    ok("🟢" in side, "10 秒內換頁不重新偵測（沿用上次結果）")
    next(b for b in at.sidebar.button if b.key == "ai_status_refresh").click().run()
    side = " ".join(str(m.value) for m in at.sidebar.markdown) + " ".join(str(c.value) for c in at.sidebar.caption)
    ok("🔴" in side and "未連線" in side and "Local Server" in side and not at.exception, "按重新偵測 → 立刻變紅燈並顯示處理建議")
    at.sidebar.radio[0].set_value("🏠 今天").run()
    ok("🔴 本地模型 未連線" in " ".join(str(c.value) for c in at.caption), "今天頁同步顯示紅燈")

    # 連上但模型不對 → 黃燈
    requests.get = get_ok(["llama-3-8b"])
    next(b for b in at.sidebar.button if b.key == "ai_status_refresh").click().run()
    side = " ".join(str(m.value) for m in at.sidebar.markdown)
    ok("🟡" in side and "找不到設定的模型" in side, "已連線但模型不對 → 黃燈")
finally:
    requests.get = real_get

# ===== 3. 多引擎（v0.7.2）=====
class R2:
    def __init__(s, code=200, data=None): s.status_code = code; s._d = data
    def json(s): return s._d
    def raise_for_status(s):
        if s.status_code >= 400: raise RuntimeError(s.status_code)
def multi_get(online):
    """online: {url 片段: 回傳 json}；沒列到的 → 連線失敗"""
    def g(url, timeout=None, **kw):
        for frag, data in online.items():
            if frag in url: return R2(200, data)
        raise ConnectionError("refused")
    return g
OLL = {"11434/api/tags": {"models": [{"name": "qwen2.5:7b"}, {"name": "llama3:8b"}]}}
LMS = {"1234/v1/models": {"data": [{"id": "qwen2.5-7b-instruct"}]}}

config.AI_PROVIDER_OVERRIDES = {}; config.AI_PROVIDER_ORDER = []
names = [p["name"] for p in A.get_providers()]
ok(names == ["LM Studio"], "預設只啟用 LM Studio")
ok(len(A.get_providers(include_disabled=True)) == 9, "清單含 Ollama／llama.cpp／vLLM／Jan… 共 9 個")
config.AI_PROVIDER_OVERRIDES = {"Ollama": {"enabled": True}, "公司GPU": {"type": "ollama", "base_url": "http://192.168.1.20:11434/v1", "model": "qwen2.5:14b"}}
ps = {p["name"]: p for p in A.get_providers()}
ok(set(ps) == {"LM Studio", "Ollama", "公司GPU"}, "OVERRIDES：改 enabled 生效、新名字＝新增引擎")
ok(ps["公司GPU"]["base_url"] == "http://192.168.1.20:11434", "ollama 類型網址帶 /v1 會自動拿掉")
ok(A._normalize_url({"type": "openai", "base_url": "http://x:8080"}) == "http://x:8080/v1", "openai 類型沒寫 /v1 自動補")
config.AI_PROVIDER_ORDER = ["Ollama"]
ok([p["name"] for p in A.get_providers()][0] == "Ollama", "AI_PROVIDER_ORDER 可指定優先順序")
config.AI_PROVIDER_OVERRIDES = {"Ollama": {"enabled": True}}; config.AI_PROVIDER_ORDER = []

s = A.ai_status(multi_get({**OLL, **LMS}))
ok(s["level"] == "ok" and s["active"] == "LM Studio" and len(s["providers"]) == 2 and "備用" in s["detail"], "兩個都連上 → 用排前面的，並提示有備用")
s = A.ai_status(multi_get(OLL))
ok(s["level"] == "ok" and s["active"] == "Ollama" and "qwen2.5:7b" in s["detail"], "LM Studio 沒開、Ollama 開著 → 綠燈用 Ollama")
ok([p["level"] for p in s["providers"]] == ["off", "ok"], "各引擎狀態分開記錄")
s = A.ai_status(multi_get({"11434/api/tags": {"models": [{"name": "other:1b"}]}}))
ok(s["level"] == "warn" and "找不到" in s["title"], "Ollama 連上但沒有設定的模型 → 黃燈")
s = A.ai_status(multi_get({}))
ok(s["level"] == "off" and "LM Studio" in s["detail"] and "Ollama" in s["detail"], "全部連不上 → 紅燈並列出已啟用的引擎")
config.AI_PROVIDER_OVERRIDES = {"LM Studio": {"enabled": False}}
ok(A.ai_status(multi_get(LMS))["title"] == "沒有啟用任何本地模型", "全部停用 → 提示去 config 啟用")
config.AI_PROVIDER_OVERRIDES = {"LM Studio": {"model": ""}}
s = A.ai_status(multi_get({"1234/v1/models": {"data": [{"id": "auto-model"}]}}))
ok(s["active_model"] == "auto-model", "model 留空 → 自動用服務回報的第一個模型")

# ===== 4. call_ai 依序嘗試 =====
config.AI_PROVIDER_OVERRIDES = {"Ollama": {"enabled": True}}; config.AI_PROVIDER_ORDER = []
calls = []
real_post, real_get2 = requests.post, requests.get
def fake_post(url, json=None, headers=None, timeout=None):
    calls.append(url)
    if "/api/chat" in url: return R2(200, {"message": {"content": "來自Ollama"}})
    return R2(200, {"choices": [{"message": {"content": fake_post.lms_reply}}]})
fake_post.lms_reply = "來自LMS"
try:
    requests.post = fake_post
    A._OFFLINE_UNTIL.clear(); requests.get = multi_get({**OLL, **LMS})
    ok(A.call_ai("hi") == "來自LMS" and A.last_engine() == "LM Studio / qwen2.5-7b-instruct", "call_ai：先用 LM Studio，記錄用了哪個引擎")
    fake_post.lms_reply = ""                       # thinking model 回空字串
    ok(A.call_ai("hi") == "來自Ollama" and A.last_engine().startswith("Ollama"), "LM Studio 回空字串 → 自動換 Ollama")
    A._OFFLINE_UNTIL.clear(); requests.get = multi_get(OLL)
    ok(A.call_ai("hi") == "來自Ollama", "LM Studio 沒開 → 直接用 Ollama")
    ok("LM Studio" in A._OFFLINE_UNTIL, "連不上的引擎被記下，短時間內不重複等 timeout")
    n = len(calls); requests.get = multi_get({})   # 現在 Ollama 也斷了
    old = A.CLAUDE_API_KEY; A.CLAUDE_API_KEY = ""
    A._OFFLINE_UNTIL.clear()
    ok(A.call_ai("hi").startswith("[ERR]"), "全部連不上且沒 Claude 金鑰 → [ERR]")
    A.CLAUDE_API_KEY = old
finally:
    requests.post, requests.get = real_post, real_get2
    config.AI_PROVIDER_OVERRIDES = {}; config.AI_PROVIDER_ORDER = []

# ===== 5. 畫面：多引擎明細 =====
try:
    config.AI_PROVIDER_OVERRIDES = {"Ollama": {"enabled": True}}
    requests.get = multi_get(OLL)
    at = AppTest.from_file(str(MAIN), default_timeout=30).run()
    side = " ".join(str(m.value) for m in at.sidebar.markdown)
    ok(not at.exception and "已連線：Ollama" in side, "側邊欄整體燈號顯示目前使用的引擎")
    ok(len(at.sidebar.expander) >= 1 and "LM Studio" in side and "Ollama" in side, "側邊欄展開可看每個引擎的狀態")
finally:
    requests.get = real_get2
    config.AI_PROVIDER_OVERRIDES = {}

print("\nFAILED:", fails or "none")
