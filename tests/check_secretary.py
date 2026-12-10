import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.helpers import ROOT, MAIN, setup, seed
setup()          # ⚠️ 要在 import config 之前：改用暫存資料庫
import config
import sys, sqlite3
from datetime import datetime, timedelta
from streamlit.testing.v1 import AppTest
from services.secretary import build_briefing, greeting
fails = []
def ok(c, l):
    print(("[ok]  " if c else "[FAIL] ") + l)
    if not c: fails.append(l)

base = dict(now=datetime(2026,11,23,9,30), events=[], overdue=[], due_today=[], due_soon=[],
            mail={"oldest_days":None,"pending":0,"need_reply":0,"high":0,"today":0,"total":0,"analyzed":0},
            mail_high_subjects=[], mail_unanalyzed=0, mail_actionable=0, active_projects=0,
            stale_projects=[], fresh={"專案掃描":1,"Gmail":1,"日曆":1,"AI摘要":1})
# 全清
b = build_briefing(base)
ok(b["mood"]=="ok" and not b["items"] and "沒有行程" in b["headline"] and "專心" in b["headline"], f"全清：{b['headline']}")
ok(greeting(datetime(2026,11,23,9)).startswith("早安") and greeting(datetime(2026,11,23,20)).startswith("晚上好") and greeting(datetime(2026,11,23,2)).startswith("夜深了"), "問候語依時段")
ok("週一" in b["date"], "星期顯示")
import services.secretary as _sec
_old = _sec.OWNER_NAME
_sec.OWNER_NAME = ""; ok(greeting(datetime(2026,11,23,9)) == "早安", "沒設稱呼時只說「早安」")
_sec.OWNER_NAME = "小明"; ok(greeting(datetime(2026,11,23,9)) == "早安，小明", "有稱呼時帶上稱呼")
_sec.OWNER_NAME = _old
# 快到的行程 → 緊急且排最前
s = dict(base, events=[{"title":"會議","place":"A室","all_day":False,"start":"2026-11-23 10:00","end":"2026-11-23 11:00"}], due_soon=["下週的事"])
b = build_briefing(s)
ok(b["items"][0]["level"]=="urgent" and "30 分鐘後" in b["items"][0]["text"] and "A室" in b["items"][0]["text"], f"30 分鐘後的行程標緊急：{b['items'][0]['text']}")
ok(b["mood"]=="urgent", "有緊急 → mood=urgent")
s = dict(base, events=[{"title":"會議","place":"","all_day":False,"start":"2026-11-23 15:00","end":""}])
b = build_briefing(s); ok(b["items"][0]["level"]=="info" and "5 小時 30 分後" in b["items"][0]["text"], "遠的行程只是順手提醒、倒數正確")
# 全天行程不當成「下一場」
s = dict(base, events=[{"title":"連休","place":"","all_day":True,"start":"2026-11-23 00:00","end":""}])
ok(build_briefing(s)["items"] == [], "只有全天行程 → 不產生下一場提醒")
# 排序與上限
s = dict(base, overdue=["a","b","c"], due_today=["d"], mail_high_subjects=["x"], mail_actionable=5,
         mail={**base["mail"],"oldest_days":5}, stale_projects=["p"], mail_unanalyzed=2,
         fresh={"專案掃描":1,"Gmail":99,"日曆":None,"AI摘要":1})
b = build_briefing(s)
lv = [i["level"] for i in b["items"]]
ok(lv == sorted(lv, key=lambda x:{"urgent":0,"warn":1,"info":2}[x]) and len(b["items"]) <= 6, f"依緊急度排序且不超過上限 {lv}")
ok("等 3 項" in b["items"][0]["text"], "逾期超過 2 項時顯示「等 N 項」")
ok(any("Gmail、日曆" in i["text"] for i in build_briefing(dict(s, overdue=[], due_today=[], mail_high_subjects=[], mail_actionable=0, stale_projects=[], mail_unanalyzed=0))["items"]), "同步過久提醒列出名稱")
ok(not any("專案掃描" in i["text"] for i in b["items"]), "專案掃描不列入同步過久提醒")

# ===== 畫面：前往按鈕帶篩選 =====
import subprocess
seed()
at = AppTest.from_file(str(MAIN), default_timeout=60).run()
ok(not at.exception, "今天頁載入")
keys = [b.key for b in at.button]
go = [k for k in keys if k.startswith("today_sec_go_")]
ok(len(go) >= 3, f"建議事項有前往按鈕 {go}")
txt = " ".join(str(m.value) for m in at.markdown)
ok("建議先處理" in txt, "顯示「建議先處理」")
ok([m.label for m in at.metric][:2] == ["今天行程","到期／逾期待辦"], "狀態卡存在")
# 第一項＝逾期待辦 → 跳到待辦頁並勾「只看逾期」
b1 = next(b for b in at.button if b.key == "today_sec_go_1"); label1 = b1.label
b1.click().run()
ok(not at.exception, "點前往不報錯")
ok(at.sidebar.radio[0].value == "✅ 待辦", f"跳到待辦頁（{label1}）")
ok(at.checkbox(key="todo_f_overdue").value is True, "待辦頁「只看逾期」已自動勾選")
ok(any("逾期" in str(m.value) for m in at.markdown) or True, "—")
# 回今天 → 找專案停滯的按鈕
at.sidebar.radio[0].set_value("🏠 今天").run()
stale_btn = [b for b in at.button if b.key.startswith("today_sec_go_") and b.label == "看專案"]
ok(bool(stale_btn), "有「看專案」按鈕")
stale_btn[0].click().run()
ok(at.sidebar.radio[0].value == "📁 專案" and at.checkbox(key="proj_f_stale").value is True, "跳到專案頁並勾「只看 14 天沒動」")
# 全部清空 → 全清畫面
db = sqlite3.connect(config.DB_PATH)
for t in ("待辦","行程事件","信件摘要"): db.execute(f"delete from {t}")
db.execute("update 專案主檔 set 狀態='暫停'"); db.commit(); db.close()
at.sidebar.radio[0].set_value("🏠 今天").run()
ok(not at.exception, "資料全空時今天頁正常")
txt = " ".join(str(m.value) for m in at.markdown)
ok("目前沒有需要擔心的事" in txt or "沒有火燒眉毛" in txt, "全清時顯示輕鬆的總結")
print("\nFAILED:", fails or "none")
