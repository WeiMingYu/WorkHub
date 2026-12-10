import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.helpers import ROOT, MAIN, setup, seed
setup()
import config
seed()
import requests
from streamlit.testing.v1 import AppTest
from modules import ai_engine as A
from services import settings as S

fails = []
def ok(c, l):
    print(("[ok]  " if c else "[FAIL] ") + l)
    if not c: fails.append(l)

class R2:
    def __init__(s, code=200, data=None): s.status_code = code; s._d = data
    def json(s): return s._d
def multi_get(online):
    def g(url, timeout=None, **kw):
        for frag, data in online.items():
            if frag in url: return R2(200, data)
        raise ConnectionError("refused")
    return g
OLL = {"11434/api/tags": {"models": [{"name": "qwen2.5:7b"}]}}

# ===== 1. settings 服務 =====
ok(S.get_setting("nope", "d") == "d", "沒有的鍵 → 預設值")
S.set_setting("k", {"a": [1, "中"]}); ok(S.get_setting("k") == {"a": [1, "中"]}, "寫入再讀出（JSON、中文）")
S.set_setting("k", 2); ok(S.get_setting("k") == 2, "再寫一次 → 覆蓋")
S.delete_setting("k"); ok(S.get_setting("k") is None, "刪除")

# ===== 2. get_providers 優先順序：畫面設定 > config_local > config =====
config.AI_PROVIDER_OVERRIDES = {"Ollama": {"enabled": True}}
ok("Ollama" in [p["name"] for p in A.get_providers()], "config_local 覆蓋生效")
S.set_setting(S.KEY_AI_OVERRIDES, {"Ollama": {"enabled": False}, "LM Studio": {"model": "abc"}})
names = [p["name"] for p in A.get_providers()]
ok("Ollama" not in names and A.get_providers()[0]["model"] == "abc", "畫面設定優先於 config_local")
S.set_setting(S.KEY_AI_OVERRIDES, {"公司GPU": {"type": "ollama", "base_url": "http://1.2.3.4:11434/v1", "model": "m"}})
ok(any(p["name"] == "公司GPU" and p["base_url"] == "http://1.2.3.4:11434" for p in A.get_providers()), "畫面新增的引擎出現且網址被整理")
S.set_setting(S.KEY_AI_ORDER, ["公司GPU", "LM Studio"])
ok(A.get_providers()[0]["name"] == "公司GPU", "畫面設定的順序優先")
ok("公司GPU" not in [p["name"] for p in A.get_providers(use_db=False)], "use_db=False 只看 config")
S.reset_all(); config.AI_PROVIDER_OVERRIDES = {}
ok([p["name"] for p in A.get_providers()] == ["LM Studio"], "還原後回到 config 預設")

# ===== 2b. 掃描路徑設定 =====
ok(S.get_scan_root() == config.SCAN_ROOT, "沒設定掃描路徑 → 用 config 的 SCAN_ROOT")
S.set_setting(S.KEY_SCAN_ROOT, "/tmp/fake_root")
ok(S.get_scan_root() == "/tmp/fake_root", "畫面設定的掃描路徑優先於 config")
S.delete_setting(S.KEY_SCAN_ROOT)
ok(S.get_scan_root() == config.SCAN_ROOT, "刪掉 → 回到 config 的 SCAN_ROOT")

# ===== 3. 畫面 =====
real_get = requests.get
try:
    requests.get = multi_get(OLL)
    at = AppTest.from_file(str(MAIN), default_timeout=30).run()
    ok(not at.exception and "⚙️ 設定" in at.sidebar.radio[0].options, "側邊欄有「⚙️ 設定」")
    at.sidebar.radio[0].set_value("⚙️ 設定").run()
    ok(not at.exception and at.title[0].value.startswith("⚙️"), "設定頁載入無錯誤")
    keys = {b.key for b in at.button}
    ok({"set_btn_save", "set_btn_probe", "set_btn_reset"} <= keys, "功能列三顆按鈕永遠顯示")
    ok(at.checkbox(key="set_en_LM Studio").value is True and at.checkbox(key="set_en_Ollama").value is False, "表單帶入目前啟用狀態")

    # 啟用 Ollama、改順序、改模型 → 測試連線（還沒存）
    at.checkbox(key="set_en_Ollama").set_value(True)
    at.number_input(key="set_order_Ollama").set_value(1)
    at.number_input(key="set_order_LM Studio").set_value(2)
    at.text_input(key="set_model_Ollama").set_value("qwen2.5:7b")
    at.run()
    at.button(key="set_btn_probe").click().run()
    page = " ".join(str(m.value) for m in at.markdown)
    ok("🟢" in page and "🔴" in page, "測試連線：Ollama 綠燈、LM Studio 紅燈（用還沒儲存的值）")
    ok(S.get_setting(S.KEY_AI_ORDER) is None, "測試連線不會寫入設定")

    # 儲存
    at.button(key="set_btn_save").click().run()
    ok(not at.exception and any("已儲存" in str(x.value) for x in at.success), "儲存成功訊息")
    ok([p["name"] for p in A.get_providers()][:2] == ["Ollama", "LM Studio"], "儲存後 get_providers 順序已更新")
    ok(S.get_setting(S.KEY_AI_OVERRIDES).get("Ollama", {}).get("enabled") is True, "只存有改動的欄位")
    ok("LM Studio" not in S.get_setting(S.KEY_AI_OVERRIDES), "沒改的引擎不寫入（之後改 config 預設還會生效）")
    side = " ".join(str(m.value) for m in at.sidebar.markdown)
    ok("已連線：Ollama" in side, "儲存後側邊欄燈號立刻反映新設定")

    # 新增引擎（缺網址 → 擋下；補齊 → 成功）
    at.text_input(key="set_new_name").set_value("公司GPU").run()
    at.button(key="set_btn_save").click().run()
    ok(any("同時填" in str(e.value) for e in at.error), "新增只填名稱 → 擋下並說明")
    at.text_input(key="set_new_url").set_value("http://192.168.1.20:11434")
    at.selectbox(key="set_new_type").set_value("ollama").run()
    at.button(key="set_btn_save").click().run()
    ok("公司GPU" in [p["name"] for p in A.get_providers(True)], "新增引擎成功")
    ok("🆕" in " ".join(str(m.value) for m in at.markdown), "自訂引擎標示 🆕")
    at.text_input(key="set_new_name").set_value("Ollama").run()
    at.text_input(key="set_new_url").set_value("http://x:1").run()
    at.button(key="set_btn_save").click().run()
    ok(any("已經有" in str(e.value) for e in at.error), "名稱重複 → 擋下")
    at.text_input(key="set_new_name").set_value("").run()
    at.text_input(key="set_new_url").set_value("").run()

    # 移除自訂引擎
    at.checkbox(key="set_rm_公司GPU").set_value(True).run()
    at.button(key="set_btn_save").click().run()
    ok("公司GPU" not in [p["name"] for p in A.get_providers(True)], "移除自訂引擎成功")
    ok("set_rm_LM Studio" not in {c.key for c in at.checkbox}, "內建引擎沒有移除選項")

    # 隱私開關
    at.checkbox(key="set_local_only").set_value(False).run()
    at.button(key="set_btn_save").click().run()
    ok(S.get_setting(S.KEY_AI_LOCAL) is False, "AI 總結隱私開關存進設定")
    captured = {}
    from services import ai_secretary as SS
    SS.generate_summary(ai_func=lambda p, system_prompt=None, temperature=None, allow_cloud=True: captured.update(c=allow_cloud) or "好")
    ok(captured.get("c") is True, "關掉只用本地後，AI 總結才允許雲端")

    # 還原預設
    at.button(key="set_btn_reset").click().run()
    ok(S.get_setting(S.KEY_AI_OVERRIDES) is None and S.get_setting(S.KEY_AI_LOCAL) is None, "還原預設清掉所有畫面設定")
    ok(at.checkbox(key="set_en_LM Studio").value is True and at.checkbox(key="set_en_Ollama").value is False
       and at.checkbox(key="set_local_only").value is True, "還原後表單回到預設")

    # 掃描路徑（用 helpers 的假專案目錄樹）
    from tests.helpers import _TMP as _T
    fakework = str(_T / "fakework")
    ok(S.get_scan_root() == config.SCAN_ROOT, "還原後掃描路徑回到 config 預設")
    at.text_input(key="set_scan_root").set_value("/tmp/不存在的資料夾").run()
    at.button(key="set_btn_save").click().run()
    ok(any("不存在" in str(e.value) for e in at.error), "掃描路徑不存在 → 擋下並說明")
    ok(S.get_setting(S.KEY_SCAN_ROOT) is None, "擋下時不寫入")
    at.text_input(key="set_scan_root").set_value(fakework).run()
    at.button(key="set_btn_save").click().run()
    ok(S.get_scan_root() == fakework, "儲存後掃描路徑生效")
    from services import scanner as _sc
    r = _sc.scan_projects()
    ok(r["error"] == "" and r["processed"] >= 2, "不帶參數掃描 → 用設定頁的路徑")
    at.text_input(key="set_scan_root").set_value("").run()
    at.button(key="set_btn_save").click().run()
    ok(S.get_setting(S.KEY_SCAN_ROOT) is None and S.get_scan_root() == config.SCAN_ROOT, "清空 → 回到 config 預設")
    at.button(key="set_btn_reset").click().run()
    ok(S.get_setting(S.KEY_SCAN_ROOT) is None, "還原預設清掉掃描路徑")

    # 機密唯讀
    page = " ".join(str(m.value) for m in at.markdown) + " ".join(str(c.value) for c in at.caption)
    ok("機密設定" in page and config.LINE_CHANNEL_TOKEN not in page or not config.LINE_CHANNEL_TOKEN, "機密只顯示狀態，不顯示內容")
finally:
    requests.get = real_get
# ===== 4. 個人資料（v0.8.2）=====
from datetime import datetime
from services import secretary as _sec, ai_secretary as AS
_old_owner = _sec.OWNER_NAME
_sec.OWNER_NAME = ""
pr0 = S.get_profile()
ok(all(pr0[k] == "" for k in S.TEXT_FIELDS) and pr0["emails"] == [] and pr0["vips"] == [] and pr0["workdays"] == [], "沒設定 → 全空")
ok(S.profile_for_ai() == "" and _sec.greeting(datetime(2026, 11, 23, 9)) == "早安", "沒填 → 不給 AI、問候不帶名字")
S.save_profile({"name": " 小明 ", "title": "工程師", "signature": "小明 敬上\n電話", "tone": "直接簡短", "background": "做 ERP", "junk": "x"})
pr = S.get_profile()
ok(pr["name"] == "小明" and pr["signature"] == "小明 敬上\n電話" and "junk" not in pr, "儲存：去空白、只留已知欄位、簽名檔保留換行")
ok(_sec.greeting(datetime(2026, 11, 23, 9)) == "早安，小明", "問候語使用設定頁的稱呼")
_sec.OWNER_NAME = "舊稱呼"; config.OWNER_NAME = "舊稱呼"
ok(_sec.greeting(datetime(2026, 11, 23, 9)) == "早安，小明", "設定頁稱呼優先於 config 的 OWNER_NAME")
S.save_profile({"name": ""}); ok(_sec.greeting(datetime(2026, 11, 23, 9)) == "早安，舊稱呼" and S.get_profile()["name"] == "舊稱呼", "設定頁沒填 → 退回 config 的 OWNER_NAME")
_sec.OWNER_NAME = _old_owner; config.OWNER_NAME = _old_owner
S.save_profile({"name": "小明", "title": "工程師", "signature": "SIGNATURE-XYZ", "tone": "直接簡短", "background": "做 ERP"})
ai = S.profile_for_ai()
ok("小明" in ai and "做 ERP" in ai and "直接簡短" in ai and "SIGNATURE-XYZ" not in ai, "給 AI 的背景含稱呼／背景／語氣，不含簽名檔")

seen = {}
def fake(prompt, system_prompt=None, temperature=None, allow_cloud=True):
    seen.update(prompt=prompt, cloud=allow_cloud); return "好"
AS.generate_summary(ai_func=fake)
ok("做 ERP" in seen["prompt"] and seen["cloud"] is False, "AI 總結（只用本地）帶個人背景")
S.set_setting(S.KEY_AI_LOCAL, False)
AS.generate_summary(ai_func=fake)
ok("做 ERP" not in seen["prompt"] and seen["cloud"] is True, "允許雲端時 → 個人背景不送出")
S.delete_setting(S.KEY_AI_LOCAL)
S.reset_all()
ok(S.get_profile()["name"] == "小明", "還原預設不會清掉個人資料")

try:
    requests.get = multi_get(OLL)
    at = AppTest.from_file(str(MAIN), default_timeout=30).run()
    at.sidebar.radio[0].set_value("⚙️ 設定").run()
    ok(not at.exception and at.text_input(key="set_prof_name").value == "小明", "設定頁帶入已儲存的個人資料")
    at.text_input(key="set_prof_title").set_value("資深工程師")
    at.text_area(key="set_prof_signature").set_value("新簽名").run()
    at.button(key="set_btn_save_profile").click().run()
    ok(S.get_profile()["title"] == "資深工程師" and S.get_profile()["signature"] == "新簽名" and any("個人資料已儲存" in str(x.value) for x in at.success), "畫面儲存個人資料")
    at.text_input(key="set_prof_tone").set_value("尚未儲存的語氣").run()
    at.button(key="set_btn_save").click().run()
    ok(at.text_input(key="set_prof_tone").value == "尚未儲存的語氣", "儲存引擎設定不會洗掉個人資料欄位的編輯中內容")
    at.button(key="set_btn_reset").click().run()
    ok(at.text_input(key="set_prof_name").value == "小明", "還原預設後個人資料欄位仍在")
finally:
    requests.get = real_get

print("\nFAILED:", fails or "none")
