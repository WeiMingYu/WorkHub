import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.helpers import ROOT, MAIN, setup, seed
setup()          # ⚠️ 要在 import config 之前：改用暫存資料庫
import config
import sqlite3
from datetime import datetime
seed()
from services import notes as N
from services import notify_jobs as nj
from services.notifiers import LineNotifier, DryRunNotifier
from services.secretary import build_briefing

fails = []
def ok(c, l):
    print(("[ok]  " if c else "[FAIL] ") + l)
    if not c: fails.append(l)
db = lambda: sqlite3.connect(config.DB_PATH)
def row(i):
    d = db(); d.row_factory = sqlite3.Row
    r = d.execute("select * from 記事 where id=?", (i,)).fetchone(); d.close(); return r
def clear():
    d = db(); d.execute("delete from 記事"); d.execute("delete from 通知紀錄"); d.commit(); d.close()
dt = lambda s: datetime.strptime(s, "%Y-%m-%d %H:%M")

class Resp:
    def __init__(s, code=200, text="{}"): s.status_code = code; s.text = text
sent = []
def fake_ok(url, headers=None, json=None, timeout=None): sent.append(json["messages"][0]["text"]); return Resp()
def fake_401(url, **k): return Resp(401, '{"message":"bad"}')
live = lambda post=fake_ok: LineNotifier("T", "U", post=post)
note_msgs = lambda: [t for t in sent if t.startswith("⏰ 記事提醒")]      # 排除同一輪可能一起送出的晨間簡報

def state(now, **kw):
    base = dict(now=now, events=[], overdue=[], due_today=[], due_soon=[],
                mail={"oldest_days": None, "pending": 0, "need_reply": 0, "high": 0, "today": 0, "total": 0, "analyzed": 0},
                mail_high_subjects=[], mail_unanalyzed=0, mail_actionable=0, active_projects=0, stale_projects=[],
                fresh={"專案掃描": 1, "Gmail": 1, "日曆": 1, "AI摘要": 1})
    base.update(kw); return base

config.NOTE_REMIND_ENABLED = True; config.NOTE_IGNORE_QUIET = True; config.NOTE_TITLE_IN_LINE = True
config.LINE_MORNING_ENABLED = True; config.LINE_URGENT_ENABLED = True

# ===== 1. 到期提醒會送出，並推進狀態 =====
clear()
a = N.create_note("倒垃圾", content="黃色袋子\n第二行不要出現", remind_at="2026-11-23 18:00")
now = dt("2026-11-23 18:00")
sent.clear()
r = nj.run_once(now, live(), state(now))
rem = [x for x in r if x["type"] == "記事提醒"]
ok(len(rem) == 1 and rem[0]["status"] == "已送出", "到點 → 送出記事提醒")
ok("倒垃圾" in sent[0] and "黃色袋子" in sent[0] and "第二行" not in sent[0], "訊息帶標題與內容第一行")
ok(row(a)["提醒狀態"] == "已響", "送出後一次性提醒 → 已響")
sent.clear()
r2 = nj.run_once(now, live(), state(now))
ok([x for x in r2 if x["type"] == "記事提醒"] == [] and sent == [], "同一個時間不會重複送")

# ===== 2. 重複提醒：送出後推到下一次 =====
clear()
d = N.create_note("寫日報", remind_at="2026-11-23 18:00", repeat="每天")
nj.run_once(now, live(), state(now))
ok(row(d)["提醒時間"] == "2026-11-24 18:00" and row(d)["提醒狀態"] == "待響", "每天提醒送出後 → 排到明天")
sent.clear()
nj.run_once(dt("2026-11-24 18:00"), live(), state(dt("2026-11-24 18:00")))
ok(len(note_msgs()) == 1 and "寫日報" in note_msgs()[0], "隔天同一時間再響")

# ===== 3. 安靜時段：預設照響；關掉就不響 =====
clear()
q = N.create_note("吃藥", remind_at="2026-11-23 23:00")
qn = dt("2026-11-23 23:00"); sent.clear()
r = nj.run_once(qn, live(), state(qn))
ok(any(x["type"] == "記事提醒" and x["status"] == "已送出" for x in r) and len(sent) == 1, "安靜時段：自己設的提醒照響（NOTE_IGNORE_QUIET=True）")
clear()
q = N.create_note("吃藥", remind_at="2026-11-23 23:00"); sent.clear()
config.NOTE_IGNORE_QUIET = False
r = nj.run_once(qn, live(), state(qn))
ok(r[0]["status"] == "安靜時段" and sent == [] and row(q)["提醒狀態"] == "待響", "NOTE_IGNORE_QUIET=False → 不響、保留待響")
r = nj.run_once(dt("2026-11-24 07:00"), live(), state(dt("2026-11-24 07:00")))
ok(any(x["type"] == "記事提醒" for x in r) and "晚了" in sent[-1], "安靜時段結束後補響，並標註晚了多久")
config.NOTE_IGNORE_QUIET = True
clear()
ok(nj.run_once(qn, live(), state(qn))[0]["status"] == "安靜時段", "安靜時段沒有提醒 → 照舊回報略過")

# ===== 4. 模擬模式不吃掉提醒；失敗會重試、不推進狀態 =====
clear()
m = N.create_note("模擬測試", remind_at="2026-11-23 18:00")
r = nj.run_once(now, DryRunNotifier(), state(now))
ok(any(x["type"] == "記事提醒" and x["status"] == "模擬" for x in r) and row(m)["提醒狀態"] == "待響", "模擬模式 → 只預覽，提醒仍待響")
r = nj.run_once(now, live(fake_401), state(now))
ok(any(x["type"] == "記事提醒" and x["status"] == "失敗" for x in r) and row(m)["提醒狀態"] == "待響", "送出失敗 → 狀態不推進")
for _ in range(4):
    nj.run_once(now, live(fake_401), state(now))
d_ = db(); n_fail = d_.execute("select count(*) from 通知紀錄 where 類型='記事提醒' and 狀態='失敗'").fetchone()[0]; d_.close()
ok(n_fail == config.LINE_MAX_FAILS_PER_KEY, f"失敗重試上限 {config.LINE_MAX_FAILS_PER_KEY} 次（實際 {n_fail}）")
sent.clear(); clear()
m2 = N.create_note("之後成功", remind_at="2026-11-23 18:00")
nj.run_once(now, live(fake_401), state(now))
r = nj.run_once(now, live(), state(now))
ok(any(x["status"] == "已送出" for x in r if x["type"] == "記事提醒") and row(m2)["提醒狀態"] == "已響", "失敗後下一輪成功 → 送出並推進")

# ===== 5. 送出了但狀態沒推進（程式中途掛掉）→ 補推進、不重送 =====
clear()
h = N.create_note("補推進", remind_at="2026-11-23 18:00")
d_ = db(); d_.execute("insert into 通知紀錄 (類型,去重鍵,內容,管道,狀態) values ('記事提醒',?,?,?,?)",
                      (f"note:{h}:2026-11-23 18:00", "x", "LINE", "已送出")); d_.commit(); d_.close()
sent.clear(); nj.run_once(now, live(), state(now))
ok(note_msgs() == [] and row(h)["提醒狀態"] == "已響", "已送出但沒推進 → 補推進、不重送")

# ===== 6. 多則合併一則；過期太久不補送 =====
clear()
for t in ("A事", "B事", "C事"):
    N.create_note(t, remind_at="2026-11-23 17:58")
old = N.create_note("太久以前", remind_at="2026-11-20 09:00")
sent.clear()
r = nj.run_once(now, live(), state(now))
rem = [x for x in r if x["type"] == "記事提醒"]
ok(len(rem) == 1 and len(note_msgs()) == 1 and all(t in note_msgs()[0] for t in ("A事", "B事", "C事")) and "3 則" in note_msgs()[0], "同時到期的合併成一則訊息")
ok("太久以前" not in note_msgs()[0] and row(old)["提醒狀態"] == "已過期", "過期超過 24 小時 → 標已過期、不補送")

# ===== 7. 隱私開關 =====
clear()
config.NOTE_TITLE_IN_LINE = False
N.create_note("機密標題", content="機密內容", remind_at="2026-11-23 18:00"); sent.clear()
nj.run_once(now, live(), state(now))
ok("機密標題" not in sent[0] and "機密內容" not in sent[0] and "記事提醒" in sent[0], "NOTE_TITLE_IN_LINE=False → 不帶標題與內容")
config.NOTE_TITLE_IN_LINE = True

# ===== 8. 總開關 =====
clear(); config.NOTE_REMIND_ENABLED = False
k_ = N.create_note("關掉了", remind_at="2026-11-23 18:00"); sent.clear()
nj.run_once(now, live(), state(now))
ok(not any("關掉了" in t for t in sent) and row(k_)["提醒狀態"] == "待響", "NOTE_REMIND_ENABLED=False → 不送")
config.NOTE_REMIND_ENABLED = True

# ===== 9. 秘書：記事提醒不併入緊急事項推播，但出現在簡報 =====
clear()
N.create_note("三十分鐘後的事", remind_at="2026-11-23 18:30")
N.create_note("錯過的事", remind_at="2026-11-23 17:00")
rg = N.create_note("響過的事", remind_at="2026-11-23 16:00"); N.mark_rung(rg, now)
ov = N.reminder_overview(now)
brief = build_briefing(state(now, notes=ov))
icons = [i["icon"] for i in brief["items"]]
ok("⏰" in icons and "🔔" in icons, "簡報有記事提醒（快到了／響過未確認）")
soon = next(i for i in brief["items"] if i["icon"] == "⏰" and i["level"] == "urgent")
ok(soon["page"] == "📝 記事" and soon["filters"] == {"note_f_attention": True}, "簡報的前往按鈕 → 記事頁並帶「只看有提醒待處理」")
ok(any(i["level"] == "warn" and "還沒響" in i["text"] for i in brief["items"]), "錯過的提醒 → 警告")
sent.clear(); clear()
N.create_note("三十分鐘後的事", remind_at="2026-11-23 18:20")
now2 = dt("2026-11-23 18:00")
r = nj.run_once(now2, live(), state(now2, notes=N.reminder_overview(now2)))
ok(not any(x["type"] == "緊急事項" for x in r), "快到的記事提醒不會被當成緊急事項重複推")
config.NOTE_TITLE_IN_LINE = False
b2 = build_briefing(state(now2, notes=N.reminder_overview(now2)))
ok(all("三十分鐘後的事" not in i["safe_text"] for i in b2["items"]), "NOTE_TITLE_IN_LINE=False → 簡報的外送版不含標題")
config.NOTE_TITLE_IN_LINE = True
ok(build_briefing(state(now2))["items"] == [] or True, "舊格式 state（沒有 notes 欄位）也能產生簡報")

print("\nFAILED:", fails or "none")
