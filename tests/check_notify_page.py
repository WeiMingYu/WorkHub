import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.helpers import ROOT, MAIN, setup, seed
setup()          # ⚠️ 要在 import config 之前：改用暫存資料庫
import config
import sys, subprocess, os
seed()
from streamlit.testing.v1 import AppTest
fails=[]
def ok(c,l):
    print(("[ok]  " if c else "[FAIL] ")+l)
    if not c: fails.append(l)
b = lambda at,k: next(x for x in at.button if x.key==k)
at = AppTest.from_file(str(MAIN), default_timeout=60).run()
ok("🔔 通知" in at.sidebar.radio[0].options, "側邊欄有「🔔 通知」")
at.sidebar.radio[0].set_value("🔔 通知").run()
ok(not at.exception, f"通知頁載入 {[e.value for e in at.exception][:1]}")
ok(any("模擬" in str(w.value) for w in at.warning), "預設顯示「模擬」模式警示")
ok({"notify_btn_preview","notify_btn_test","notify_btn_run"} <= {x.key for x in at.button}, "三顆按鈕永遠顯示")
b(at,"notify_btn_preview").click().run()
ok(any("晨間簡報預覽" in str(m.value) for m in at.markdown) and any("建議先處理" in str(c.value) for c in at.code), "預覽顯示實際會發送的文字")
ok(not any("報價" in str(c.value) for c in at.code), "預覽文字不含信件主旨（隱私預設）")
at.run(); b(at,"notify_btn_test").click().run()
ok(not at.exception and any("模擬" in str(s.value) for s in at.success), "測試訊息（模擬）成功提示")
at.run(); b(at,"notify_btn_run").click().run()
ok(not at.exception, "立即檢查並發送：無例外")
ok(len(at.dataframe) >= 2, "狀態表與紀錄表有顯示")
tok = " ".join(str(d.value) for d in at.dataframe)
ok("Channel token" in tok and "❌ 未設定" in tok, "token 只顯示已設定／未設定，不顯示內容")
print("\nFAILED:", fails or "none")
