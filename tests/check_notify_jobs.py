import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.helpers import ROOT, MAIN, setup, seed
setup()          # ⚠️ 要在 import config 之前：改用暫存資料庫
import config
import sys, os, sqlite3, subprocess, importlib
from datetime import datetime
seed()
import config
from services import notify_jobs as nj
from services.notifiers import LineNotifier, DryRunNotifier, get_notifier
from services.secretary import gather, build_briefing
fails=[]
def ok(c,l):
    print(("[ok]  " if c else "[FAIL] ")+l)
    if not c: fails.append(l)
db = lambda: sqlite3.connect(config.DB_PATH)
def count(where="1=1", p=()): 
    d=db(); n=d.execute(f"select count(*) from 通知紀錄 where {where}",p).fetchone()[0]; d.close(); return n

class Resp:
    def __init__(s,code=200,text="{}"): s.status_code=code; s.text=text
calls=[]
def fake_ok(url, headers=None, json=None, timeout=None): calls.append((url,headers,json)); return Resp()
def fake_401(url, **k): return Resp(401,'{"message":"Authentication failed"}')
def fake_boom(url, **k): raise ConnectionError("no net")

# ---- LineNotifier ----
n = LineNotifier("TOK","Uabc", post=fake_ok)
ok(n.send("hi")==(True,""), "LINE 200 → 成功")
u,h,j = calls[-1]
ok(u.endswith("/message/push") and h["Authorization"]=="Bearer TOK" and j["to"]=="Uabc" and j["messages"][0]["text"]=="hi", "Push 請求格式正確（Bearer、to、text）")
n.send("x"*5000); ok(len(calls[-1][2]["messages"][0]["text"])==config.LINE_MAX_CHARS, "超長訊息截斷")
ok("token" in LineNotifier("T","U",post=fake_401).send("a")[1], "401 → 失敗並提示 token")
ok("ConnectionError" in LineNotifier("T","U",post=fake_boom).send("a")[1], "網路例外 → 失敗不炸掉")

# ---- get_notifier 守門 ----
config.LINE_ENABLED=False; ok(get_notifier()[0].mode=="dry","LINE_ENABLED=False → 模擬")
config.LINE_ENABLED=True; config.LINE_DRY_RUN=True; ok(get_notifier()[0].mode=="dry","DRY_RUN=True → 模擬")
config.LINE_DRY_RUN=False; config.LINE_CHANNEL_TOKEN=""; ok(get_notifier()[0].mode=="dry","沒 token → 模擬（不會誤送）")
config.LINE_CHANNEL_TOKEN="T"; config.LINE_USER_ID="U"; ok(get_notifier()[0].mode=="line","三項齊全 → 真實發送")
ok(get_notifier(force_dry=True)[0].mode=="dry","--dry-run 強制模擬")

# ---- 安靜時段 ----
ok(nj.in_quiet_hours(datetime(2026,11,23,23,0)) and nj.in_quiet_hours(datetime(2026,11,23,6,59)) and not nj.in_quiet_hours(datetime(2026,11,23,7,0)) and not nj.in_quiet_hours(datetime(2026,11,23,21,59)), "安靜時段（跨午夜）邊界")

# ---- 狀態：給定時間、固定資料 ----
def state(now, events=(), overdue=(), high=(), **kw):
    base = dict(now=now, events=list(events), overdue=list(overdue), due_today=[], due_soon=[],
        mail={"oldest_days":None,"pending":0,"need_reply":0,"high":len(high),"today":0,"total":0,"analyzed":0},
        mail_high_subjects=list(high), mail_unanalyzed=0, mail_actionable=len(high), active_projects=0,
        stale_projects=[], fresh={"專案掃描":1,"Gmail":1,"日曆":1,"AI摘要":1})
    base.update(kw); return base
ev = {"title":"會議","place":"A室","all_day":False,"start":"2026-11-23 10:00","end":"2026-11-23 11:00"}
live = LineNotifier("T","U",post=fake_ok); calls.clear()

# 07:30：早於晨間簡報 → 不發簡報、不發緊急（併入簡報）；行程不在視窗
now=datetime(2026,11,23,7,30)
r = nj.run_once(now, live, state(now, [ev], overdue=["逾期A"], high=["機密主旨"]))
ok(r==[] and not calls, "07:30 還沒到簡報時間：緊急事項先 hold，不發")

# 08:40：發晨間簡報；隱私：不含主旨；緊急已併入，不重複發
now=datetime(2026,11,23,8,40); calls.clear()
r = nj.run_once(now, live, state(now,[ev],overdue=["逾期A"],high=["機密主旨"]))
ok([x["type"] for x in r]==["晨間簡報"] and len(calls)==1, f"08:40 只發 1 則晨間簡報 {[x['type'] for x in r]}")
txt = calls[0][2]["messages"][0]["text"]
ok("機密主旨" not in txt and "1 封高重要信件" in txt, "隱私：信件主旨沒有送進 LINE，只說封數")
ok("逾期A" in txt, "待辦標題會顯示")
# 再跑一次 → 去重
calls.clear(); r = nj.run_once(now, live, state(now,[ev],overdue=["逾期A"],high=["機密主旨"]))
ok(r==[] and not calls, "同一天第二次執行：簡報與緊急事項都不重發")
ok(count("去重鍵 like 'morning:%' and 狀態='已送出'")==1 and count("類型='緊急事項' and 內容 like '%已包含%'")>=1, "紀錄：簡報已送出，緊急事項標記為已含於簡報")

# 09:40：行程 20 分鐘後 → 提醒一次
now=datetime(2026,11,23,9,40); calls.clear()
r = nj.run_once(now, live, state(now,[ev],overdue=["逾期A"],high=["機密主旨"]))
ok([x["type"] for x in r]==["行程提醒"] and "還有 20 分鐘" in calls[0][2]["messages"][0]["text"] and "A室" in calls[0][2]["messages"][0]["text"], "行程前 20 分鐘 → 行程提醒")
calls.clear(); r = nj.run_once(datetime(2026,11,23,9,50), live, state(datetime(2026,11,23,9,50),[ev],overdue=["逾期A"],high=["機密主旨"]))
ok(r==[], "同一場行程不重複提醒")
now=datetime(2026,11,23,9,0); 
ok(nj._event_reminders(state(now,[ev]), now)==[], "行程 60 分鐘前不在提醒視窗（30 分鐘）")
ok(nj._event_reminders(state(datetime(2026,11,23,10,5),[ev]), datetime(2026,11,23,10,5))==[], "行程已開始不提醒")
ok(nj._event_reminders(state(now,[dict(ev,all_day=True)]), datetime(2026,11,23,9,45))==[], "全天行程不提醒")

# 新的緊急事項（簡報之後出現）→ 單獨推一則
now=datetime(2026,11,23,14,0); calls.clear()
r = nj.run_once(now, live, state(now, overdue=["逾期A","新逾期B"], high=["機密主旨"]))
ok([x["type"] for x in r]==["緊急事項"] and "2 個待辦已逾期" in calls[0][2]["messages"][0]["text"], "簡報後情況變化（逾期變 2 個）→ 推緊急事項")

# 安靜時段
calls.clear(); now=datetime(2026,11,23,23,30)
r = nj.run_once(now, live, state(now, overdue=["X"])); ok(r[0]["status"]=="安靜時段" and not calls, "安靜時段完全不發")

# ---- 失敗處理：記錄、重試上限 ----
d=db(); d.execute("delete from 通知紀錄"); d.commit(); d.close()
bad = LineNotifier("T","U",post=fake_401); now=datetime(2026,11,23,9,0)
for i in range(5): nj.run_once(now, bad, state(now))
ok(count("狀態='失敗' and 去重鍵 like 'morning:%'")==config.LINE_MAX_FAILS_PER_KEY, f"連續失敗最多重試 {config.LINE_MAX_FAILS_PER_KEY} 次")
ok(count("狀態='失敗' and 錯誤訊息 like '%token%'")>=1, "失敗原因寫進紀錄")
# 之後 token 修好 → 還是能補發
calls.clear(); d=db(); d.execute("delete from 通知紀錄"); d.commit(); d.close()
nj.run_once(now, bad, state(now)); r = nj.run_once(now, live, state(now))
ok(any(x["type"]=="晨間簡報" and x["status"]=="已送出" for x in r), "失敗後 token 修好 → 補發成功")

# ---- 第三方管道（mode 不是 dry／line）也要正確去重 ----
class FakeTelegram:
    name = "Telegram"; mode = "telegram"
    def __init__(s): s.sent = []
    def send(s, text): s.sent.append(text); return True, ""
d=db(); d.execute("delete from 通知紀錄"); d.commit(); d.close()
tg = FakeTelegram(); now=datetime(2026,11,23,8,40)
nj.run_once(now, tg, state(now, overdue=["逾期A"], high=["機密主旨"]))
n1 = len(tg.sent); nj.run_once(now, tg, state(now, overdue=["逾期A"], high=["機密主旨"]))
ok(n1 == 1 and len(tg.sent) == 1, "第三方管道：簡報只發 1 則、緊急事項不重複、第二次不再發")

# ---- 模擬模式：不碰網路、不吃掉真實去重 ----
d=db(); d.execute("delete from 通知紀錄"); d.commit(); d.close(); calls.clear()
dry = DryRunNotifier(); now=datetime(2026,11,23,9,0)
r = nj.run_once(now, dry, state(now)); r2 = nj.run_once(now, dry, state(now))
ok(r and r2 and not calls and all(x["status"]=="模擬" for x in r+r2), "模擬模式可重複預覽，且不連網路")
ok(count("狀態='已送出'")==0, "模擬不會佔用「已送出」→ 之後切真實模式當天仍會發")

# ---- 測試訊息不受安靜時段／去重影響 ----
d=db(); d.execute("delete from 通知紀錄"); d.commit(); d.close()
ok(nj.send_test(live)["status"]=="已送出" and nj.send_test(live)["status"]=="已送出", "測試訊息可重複發")

# ---- config_local 覆蓋（用全新子程序驗證，避免模組快取影響）----
def probe(code):
    return subprocess.run([sys.executable,"-c",code],capture_output=True,text=True,encoding="utf-8",cwd=str(ROOT),env={**os.environ,"PYTHONPATH":str(ROOT)}).stdout.strip()
local = ROOT / "config_local.py"
backup = local.with_name("config_local.py.testbak")
if local.exists():                      # 你自己的 config_local.py 先暫時收起來，測完一定放回去
    local.rename(backup)
try:
    local.write_text('LINE_USER_ID = "UFROMLOCAL"\nOWNER_NAME = "測試"\n', encoding="utf-8")
    ok(probe("import config;print(config.LINE_USER_ID,config.OWNER_NAME)")=="UFROMLOCAL 測試", "config_local.py 覆蓋 config.py 預設")
    local.unlink(missing_ok=True)
    ok(probe("import config;print(repr(config.LINE_USER_ID))")=="''", "沒有 config_local.py 時用預設")
finally:
    local.unlink(missing_ok=True)
    if backup.exists():
        backup.rename(local)
ok(probe("import config;print(config.LINE_CHANNEL_TOKEN)") == "" , "預設 token 為空")
ok(subprocess.run([sys.executable,"-c","import config;print(config.LINE_CHANNEL_TOKEN)"],capture_output=True,text=True,cwd=str(ROOT),env={**os.environ,"PYTHONPATH":str(ROOT),"LINE_CHANNEL_TOKEN":"ENVTOK"}).stdout.strip()=="ENVTOK", "環境變數可帶入 token")

# ---- 腳本 ----
out = subprocess.run([sys.executable,"notify_run.py","--dry-run"],capture_output=True,text=True,encoding="utf-8",env={**os.environ,"PYTHONPATH":str(ROOT)},cwd=str(ROOT))
ok(out.returncode==0 and "模式：模擬" in out.stdout, "notify_run.py --dry-run 可執行")
out = subprocess.run([sys.executable,"notify_run.py","--test"],capture_output=True,text=True,encoding="utf-8",env={**os.environ,"PYTHONPATH":str(ROOT)},cwd=str(ROOT))
ok(out.returncode==0 and "測試" in out.stdout and "LINE_ENABLED 為 False" in out.stdout, "預設設定下 --test 不會真的發（因 ENABLED=False）")
print("\nFAILED:", fails or "none")
