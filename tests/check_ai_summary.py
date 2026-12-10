import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.helpers import ROOT, MAIN, setup, seed
setup()
import config
seed()
from streamlit.testing.v1 import AppTest
from database.db import execute
from modules import ai_engine as A
from services import ai_secretary as S
from services.notes import create_note
from modules.timeutil import now_local

fails = []
def ok(c, l):
    print(("[ok]  " if c else "[FAIL] ") + l)
    if not c: fails.append(l)

now = now_local()
# ===== 1. 整理資料 =====
create_note("私人記事標題", content="內容很長" * 100, pinned=True)
ctx = S.build_context(now)
ok("【待辦】" in ctx and "【進行中專案】" in ctx, "資料包含待辦與專案區塊")
ok("私人記事標題" in ctx and "📌" in ctx, "釘選記事會給模型")
ok("內容很長" in ctx and "內容很長" * 100 not in ctx and "…" in ctx, "記事內容有給，但超過 AI_SUMMARY_NOTE_CHARS 會截斷")
ok(ctx.count("- ") <= config.AI_SUMMARY_MAX_TODOS + 10 + 12 + config.AI_SUMMARY_MAX_NOTES, "筆數受上限控制")
ok(S.context_hash(ctx) == S.context_hash(ctx.replace(ctx.splitlines()[0], "現在：別的時間")), "hash 不受『現在』那行影響")
create_note("新釘選的", pinned=True)
ok(S.context_hash(S.build_context(now)) != S.context_hash(ctx), "資料變動 → hash 改變")

# ===== 2. 產生總結（假模型）=====
seen = {}
def fake(prompt, system_prompt=None, temperature=None, allow_cloud=True):
    seen.update(prompt=prompt, sp=system_prompt, temp=temperature, cloud=allow_cloud)
    return " 先處理逾期的待辦。 "
r = S.generate_summary(now, ai_func=fake)
ok(r["ok"] and r["text"] == "先處理逾期的待辦。", "ok 並去掉前後空白")
ok(seen["cloud"] is False and "只能根據" in seen["sp"] and seen["temp"] == config.AI_SUMMARY_TEMPERATURE, "預設不允許雲端、用秘書 prompt")
ok("私人記事標題" in seen["prompt"], "prompt 帶有整理好的資料")
ok("統計：逾期待辦" in seen["prompt"] and "今天行程" in seen["prompt"], "資料帶有統計行（讓模型知道今天有沒有急件）")
ok("禁止推測" in seen["sp"] and "今天沒有急件" in seen["sp"] and "範例" in seen["sp"], "prompt 禁止推測、含沒有急件的處理方式與範例")
config.AI_SUMMARY_LOCAL_ONLY = False
S.generate_summary(now, ai_func=fake); ok(seen["cloud"] is True, "LOCAL_ONLY=False 才允許雲端")
config.AI_SUMMARY_LOCAL_ONLY = True
ok(not S.generate_summary(now, ai_func=lambda *a, **k: "[ERR] 連不上")["ok"], "[ERR] → ok=False 並帶說明")
r = S.generate_summary(now, ai_func=lambda *a, **k: "")
ok(not r["ok"] and "thinking" in r["error"], "空字串 → 說明可能是 thinking 模型")
r = S.generate_summary(now, ai_func=lambda p, system_prompt=None, temperature=None: "舊式函式也行")
ok(r["ok"], "ai_func 沒有 allow_cloud 參數也不會炸")

# ===== 3. call_ai allow_cloud =====
import requests
real_get = requests.get
requests.get = lambda *a, **k: (_ for _ in ()).throw(ConnectionError())
A._OFFLINE_UNTIL.clear()
old = A.CLAUDE_API_KEY; A.CLAUDE_API_KEY = "sk-test"
called = []
A._call_claude_api = lambda *a, **k: called.append(1) or "雲端回答"
ok(A.call_ai("x", allow_cloud=False).startswith("[ERR]") and not called, "allow_cloud=False：本地全斷也不會送去 Claude API")
ok(A.call_ai("x") == "雲端回答" and called, "預設仍可退到 Claude API")
A.CLAUDE_API_KEY = old; requests.get = real_get

# ===== 4. 空資料庫 =====
for t in ("待辦", "專案主檔", "行程事件", "記事"):
    execute(f"DELETE FROM {t}")
r = S.generate_summary(now, ai_func=fake)
ok(not r["ok"] and "沒有" in r["error"], "沒有任何資料 → 不呼叫模型，說明原因")
seed()

# ===== 5. 畫面 =====
import services.ai_secretary as SS
SS.call_ai = lambda p, system_prompt=None, temperature=None, allow_cloud=True: "今天先把逾期的待辦收掉。"
at = AppTest.from_file(str(MAIN), default_timeout=30).run()
ok(not at.exception and any(b.key == "today_ai_summary_btn" for b in at.button), "今天頁有『AI 總結』按鈕（永遠顯示）")
ok(not any("今天先把逾期" in str(i.value) for i in at.info), "沒按之前不會呼叫模型")
next(b for b in at.button if b.key == "today_ai_summary_btn").click().run()
ok(any("今天先把逾期的待辦收掉" in str(i.value) for i in at.info) and not at.exception, "按下後顯示 AI 總結")
create_note("按完之後新增並釘選", pinned=True)
at.run()
ok(any("資料已變動" in str(c.value) for c in at.caption), "資料變動後提示重新產生")
SS.call_ai = lambda *a, **k: "[ERR] 本地模型都無法連線"
next(b for b in at.button if b.key == "today_ai_summary_btn").click().run()
ok(any("這次沒有產生總結" in str(w.value) for w in at.warning) and not at.exception, "模型連不上 → 黃色提示，頁面其他部分正常")

print("\nFAILED:", fails or "none")
