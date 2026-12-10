import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.helpers import ROOT, MAIN, setup, seed
setup()
import config
import sqlite3
from datetime import datetime
seed()
from streamlit.testing.v1 import AppTest
from services import settings as S, identity as I, notify_jobs as nj
from services.notifiers import DryRunNotifier
from services.gmail_sync import message_to_row
from services import mail_ai

fails = []
def ok(c, l):
    print(("[ok]  " if c else "[FAIL] ") + l)
    if not c: fails.append(l)
db = lambda: sqlite3.connect(config.DB_PATH)
def mrow(mid):
    d = db(); d.row_factory = sqlite3.Row
    r = d.execute("select * from 信件摘要 where id=?", (mid,)).fetchone(); d.close(); return r
def add_mail(email, name="寄", to="", cc="", imp="低", src="AI", reason="AI理由", status="未處理"):
    d = db()
    cur = d.execute("""insert into 信件摘要 (gmail_message_id,寄件者,寄件者email,主旨,收信時間,片段,AI摘要,AI分類,重要性,分類來源,判斷理由,收件者,副本,處理狀態)
                       values (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (f"id-{email}-{to}-{cc}-{imp}-{src}", name, email, "主旨", "2026-11-23 09:00:00", "x", "摘要", "需回覆", imp, src, reason, to, cc, status))
    d.commit(); i = cur.lastrowid; d.close(); return i
dt = lambda s: datetime.strptime(s, "%Y-%m-%d %H:%M")

# ===== 1. 解析 =====
ok(S.parse_emails("A@example.com, b@example.org\nnope;a@example.com") == ["a@example.com", "b@example.org"], "信箱：轉小寫、去重、丟掉不含 @ 的")
v = S.parse_vips("boss@example.com｜主管\n@big.example.com|大客戶\n\n王經理")
ok(v == [{"match": "boss@example.com", "note": "主管"}, {"match": "@big.example.com", "note": "大客戶"}, {"match": "王經理", "note": ""}], "重要的人：｜或 | 分隔、備註可省、空行忽略")
ok(S.vips_to_text(v) == "boss@example.com｜主管\n@big.example.com｜大客戶\n王經理", "重要的人可轉回文字（來回不失真）")
ok(S._norm_time("9:05") == "09:05" and S._norm_time("25:00") == "" and S._norm_time("abc") == "", "時間格式整理，錯誤視為沒設定")

# ===== 2. 存取 =====
ok(not S.is_profile_set(), "還沒填 → 秘書不認識你")
S.save_profile({"name": "小明", "emails": "me@example.com\nme2@example.com", "vips": "boss@example.com｜主管\n@big.example.com｜大客戶\n王經理",
                "workdays": [0, 1, 2, 3, 4], "work_start": "9:00", "work_end": "18:00", "habits": "週五下午不排會", "tone": "簡短"})
P = S.get_profile()
ok(S.is_profile_set() and P["emails"] == ["me@example.com", "me2@example.com"] and P["work_start"] == "09:00" and P["workdays"] == [0, 1, 2, 3, 4], "儲存後讀出（信箱 list、時間補零、工作日）")
ok(len(P["vips"]) == 3, "重要的人 3 筆")
ai = S.profile_for_ai()
ok("週五下午不排會" in ai and "主管" in ai and "09:00～18:00" in ai and "週一" in ai and "me@example.com" not in ai, "給 AI：含習慣、重要的人、作息；不含信箱")

# ===== 3. 收件角色 =====
ok(I.mail_role("Me <me@example.com>, a@a.example.com", "", P) == "直接", "我在收件者 → 直接")
ok(I.mail_role("a@a.example.com", "c@d.example.com, ME2@EXAMPLE.COM", P) == "副本", "只在副本（不分大小寫）→ 副本")
ok(I.mail_role("list@group.example.com", "", P) == "其他", "兩邊都沒有我（群組信）→ 其他")
ok(I.mail_role("", "", P) == "未知" and I.mail_role(None, None, P) == "未知", "沒有收件者資料（舊信）→ 未知")
ok(I.mail_role("a@a.example.com", "", {"emails": []}) == "未知", "還沒填我的信箱 → 未知")
ok(I.mail_role("我 <me@example.com>, 王 <w@example.org>", "", P) == "直接", "名稱與逗號混在一起也能解析")

# ===== 4. 重要的人比對 =====
ok(I.vip_match("boss@example.com", "老闆", P) == "主管", "完整信箱")
ok(I.vip_match("BOSS@EXAMPLE.COM", "", P) == "主管", "信箱不分大小寫")
ok(I.vip_match("anyone@big.example.com", "", P) == "大客戶" and I.vip_match("a@sub.big.example.com", "", P) == "大客戶", "@網域（含子網域）")
ok(I.vip_match("x@notbig.example.com", "", P) is None, "網域不能只是結尾字串相同（notbig.example.com 不算 big.example.com）")
ok(I.vip_match("z@q.example.com", "王經理（某某公司）", P) == "王經理", "名稱包含；沒備註回傳比對字串")
ok(I.vip_match("z@q.example.com", "陌生人", P) is None, "不在名單 → None")
ok(I.vip_match("z@q.example.com", "", {"vips": []}) is None, "沒設定 VIP → None")

# ===== 5. 套用到信件 =====
def run_adjust(mid, prof=P):
    c = db(); c.row_factory = sqlite3.Row
    changed = I.adjust_mail(c, mid, prof); c.commit(); c.close(); return changed
b = add_mail("boss@example.com", imp="低", reason="AI理由")
ok(run_adjust(b) and mrow(b)["重要性"] == "高" and "🌟重要的人：主管" in mrow(b)["判斷理由"] and mrow(b)["判斷理由"].startswith("AI理由"), "VIP：低 → 高，理由附標記並保留原理由")
ok(not run_adjust(b) and mrow(b)["判斷理由"].count("🌟") == 1, "重複執行不會重複加標記")
m = add_mail("boss@example.com", imp="低", src="手動", reason="你手動修改")
ok(not run_adjust(m) and mrow(m)["重要性"] == "低", "手動分類的信不動")
r_ = add_mail("boss@example.com", imp="低", src="規則", reason="規則：廣告")
ok(not run_adjust(r_) and mrow(r_)["重要性"] == "低", "規則決定的信不動（你明確下的指令）")
c1 = add_mail("some@o.example.com", to="a@a.example.com", cc="me@example.com", imp="高")
ok(run_adjust(c1) and mrow(c1)["重要性"] == "中" and "📋只是副本" in mrow(c1)["判斷理由"], "只是副本：高 → 中")
c2 = add_mail("boss2@example.com", name="王經理", to="a@a.example.com", cc="me@example.com", imp="高")
run_adjust(c2)
ok(mrow(c2)["重要性"] == "高" and "📋" not in mrow(c2)["判斷理由"] and "🌟" in mrow(c2)["判斷理由"], "副本但寄件者是 VIP → 維持高，且不標『只是副本』")
c3 = add_mail("some@o.example.com", to="me@example.com", cc="", imp="高", reason="x1")
ok(not run_adjust(c3) and mrow(c3)["重要性"] == "高", "直接寄給我 → 不降")
c4 = add_mail("some@o.example.com", to="", cc="", imp="高", reason="x2")
ok(not run_adjust(c4) and mrow(c4)["重要性"] == "高", "沒有收件者資料 → 不降（不亂猜）")
c5 = add_mail("some@o.example.com", to="a@a.example.com", cc="me@example.com", imp="低", reason="x3")
ok(not run_adjust(c5) and mrow(c5)["重要性"] == "低", "副本且本來就不高 → 不動")
ok(not run_adjust(b, {**P, "vips": [], "emails": []}) , "沒設定 → 不動")

# 個人資料改了 → 套用到現有未處理的信
v2 = add_mail("newvip@z.example.com", imp="中", reason="r4")
h = add_mail("newvip@z.example.com", imp="中", status="已封存", reason="r5", to="1@1.example.com")
S.save_profile({**{k: P[k] for k in S.TEXT_FIELDS}, "emails": P["emails"], "workdays": P["workdays"],
                "vips": P["vips"] + [{"match": "newvip@z.example.com", "note": "新夥伴"}]})
n = I.apply_to_existing()
ok(n >= 1 and mrow(v2)["重要性"] == "高" and mrow(h)["重要性"] == "中", "套用到現有未處理的信；已處理的不動")
S.save_profile({**{k: P[k] for k in S.TEXT_FIELDS}, "emails": P["emails"], "workdays": P["workdays"], "vips": P["vips"]})

# ===== 6. Gmail 同步帶 To／Cc =====
row = message_to_row({"id": "m1", "threadId": "t", "internalDate": "1700000000000", "snippet": "s", "labelIds": ["INBOX"],
                      "payload": {"headers": [{"name": "From", "value": "A <a@a.example.com>"}, {"name": "To", "value": "me@example.com"},
                                              {"name": "Cc", "value": "c@d.example.com"}, {"name": "Subject", "value": "hi"}]}})
ok(row["收件者"] == "me@example.com" and row["副本"] == "c@d.example.com", "message_to_row 帶 收件者／副本")
row2 = message_to_row({"id": "m2", "payload": {"headers": [{"name": "From", "value": "A <a@a.example.com>"}]}})
ok(row2["收件者"] == "" and row2["副本"] == "", "沒有 To／Cc 標頭也不會炸")

# ===== 7. 分析流程裡自動微調 =====
d = db()
d.execute("delete from 信件摘要")
d.execute("insert into 信件摘要 (gmail_message_id,寄件者,寄件者email,主旨,收信時間,片段,收件者,副本) values ('p1','老闆','boss@example.com','請回覆','2026-11-23 09:00:00','x','me@example.com','')")
d.execute("insert into 信件摘要 (gmail_message_id,寄件者,寄件者email,主旨,收信時間,片段,收件者,副本) values ('p2','路人','rando@o.example.com','知會','2026-11-23 08:00:00','x','a@a.example.com','me@example.com')")
d.commit(); d.close()
fake = lambda prompt, system_prompt=None, temperature=None: '{"summary":"摘要","category":"需回覆","importance":"%s","reason":"AI判斷"}' % ("低" if "boss" in prompt else "高")
res = mail_ai.summarize_pending(ai_func=fake)
d = db(); d.row_factory = sqlite3.Row
rows = {r["gmail_message_id"]: r for r in d.execute("select * from 信件摘要")}; d.close()
ok(res["by_ai"] == 2 and rows["p1"]["重要性"] == "高" and "🌟重要的人" in rows["p1"]["判斷理由"], "AI 判斷『低』但寄件者是 VIP → 存成『高』")
ok(rows["p2"]["重要性"] == "中" and "📋只是副本" in rows["p2"]["判斷理由"], "AI 判斷『高』但只是副本 → 存成『中』")

# ===== 8. 作息 =====
mon, sat = dt("2026-11-23 10:00"), dt("2026-11-28 10:00")
ok(I.is_workday(mon, P) and not I.is_workday(sat, P), "週一是工作日、週六不是")
ok(I.is_workday(sat, {"workdays": []}), "沒設定工作日 → 每天都算")
ok(I.in_work_hours(mon, P) and not I.in_work_hours(dt("2026-11-23 20:00"), P) and not I.in_work_hours(dt("2026-11-23 08:59"), P), "上班時間內／外")
ok(I.in_work_hours(sat, {"work_start": "", "work_end": ""}), "沒設定上下班 → 全天都算")
night = {"work_start": "22:00", "work_end": "06:00"}
ok(I.in_work_hours(dt("2026-11-23 23:30"), night) and I.in_work_hours(dt("2026-11-23 03:00"), night) and not I.in_work_hours(dt("2026-11-23 12:00"), night), "夜班（跨午夜）")

# ===== 9. 推播遵守作息 =====
def state(now, **kw):
    base = dict(now=now, events=[], overdue=[], due_today=[], due_soon=[],
                mail={"oldest_days": None, "pending": 1, "need_reply": 1, "high": 1, "today": 1, "total": 1, "analyzed": 1},
                mail_high_subjects=["報價"], mail_unanalyzed=0, mail_actionable=1, active_projects=0, stale_projects=[],
                fresh={"專案掃描": 1, "Gmail": 1, "日曆": 1, "AI摘要": 1}, notes=None)
    base.update(kw); return base
types = lambda r: [x["type"] for x in r]
d = db(); d.execute("delete from 通知紀錄"); d.commit(); d.close()
config.LINE_MORNING_ENABLED = True
ok("晨間簡報" in types(nj.run_once(mon, DryRunNotifier(), state(mon))), "工作日：照常發晨間簡報")
ok("晨間簡報" not in types(nj.run_once(sat, DryRunNotifier(), state(sat))) and "緊急事項" not in types(nj.run_once(sat, DryRunNotifier(), state(sat))), "非工作日（週六）：不發晨間簡報與緊急事項")
config.LINE_MORNING_ENABLED = False
ok("緊急事項" in types(nj.run_once(mon, DryRunNotifier(), state(mon))), "工作日上班時間：發緊急事項")
ok("緊急事項" not in types(nj.run_once(dt("2026-11-23 20:00"), DryRunNotifier(), state(dt("2026-11-23 20:00")))), "下班後：不發緊急事項")
ok("緊急事項" not in types(nj.run_once(sat, DryRunNotifier(), state(sat))), "週六：不發緊急事項（沒開晨間簡報也一樣）")
S.save_profile({"name": "小明"})        # 清掉作息
ok("緊急事項" in types(nj.run_once(sat, DryRunNotifier(), state(sat))), "沒設定作息 → 不限制（維持原本行為）")
config.LINE_MORNING_ENABLED = True
# 作息不影響記事提醒
S.save_profile({"name": "小明", "workdays": [0, 1, 2, 3, 4]})
from services import notes as N
d = db(); d.execute("delete from 記事"); d.execute("delete from 通知紀錄"); d.commit(); d.close()
N.create_note("週六的提醒", remind_at="2026-11-28 09:30")
ok("記事提醒" in types(nj.run_once(sat, DryRunNotifier(), state(sat))), "非工作日仍會發你自己設的記事提醒")

# ===== 10. 畫面 =====
S.save_profile({})
from services.settings import delete_setting, KEY_PROFILE
delete_setting(KEY_PROFILE)
config.OWNER_NAME = ""
at = AppTest.from_file(str(MAIN), default_timeout=30).run()
ok(not at.exception and any(b.key == "today_first_run" for b in at.button), "資料空白：今天頁顯示『去填個人資料』引導")
at.button(key="today_first_run").click().run()
ok(at.sidebar.radio[0].value == "⚙️ 設定" and any("還不認識你" in str(w.value) for w in at.warning), "按下去跳到設定頁並提示至少填稱呼與信箱")
at.text_input(key="set_prof_name").set_value("小明")
at.text_area(key="set_prof_emails").set_value("me@example.com")
at.text_area(key="set_prof_vips").set_value("boss@example.com｜主管")
at.multiselect(key="set_prof_workdays").set_value(["週一", "週二"])
at.text_input(key="set_prof_work_start").set_value("9:00")
at.text_input(key="set_prof_work_end").set_value("")
at.run(); at.button(key="set_btn_save_profile").click().run()
ok(any("要一起填" in str(e.value) for e in at.error) and not S.is_profile_set(), "只填上班時間 → 擋下並說明，不儲存")
at.text_input(key="set_prof_work_end").set_value("18:00").run()
at.text_input(key="set_prof_work_start").set_value("九點").run()
at.button(key="set_btn_save_profile").click().run()
ok(any("格式要像 09:00" in str(e.value) for e in at.error), "時間格式錯誤 → 擋下並說明")
at.text_input(key="set_prof_work_start").set_value("9:00").run()
at.button(key="set_btn_save_profile").click().run()
P2 = S.get_profile()
ok(any("個人資料已儲存" in str(x.value) for x in at.success) and P2["emails"] == ["me@example.com"] and P2["workdays"] == [0, 1] and P2["vips"][0]["note"] == "主管", "完整儲存：信箱／重要的人／工作日／時間")
ok(not any("還不認識你" in str(w.value) for w in at.warning), "填好後不再顯示『還不認識你』")
at.sidebar.radio[0].set_value("🏠 今天").run()
ok(not any(b.key == "today_first_run" for b in at.button) and any("小明" in str(m.value) for m in at.subheader), "今天頁不再顯示引導，問候語用新稱呼")
at.sidebar.radio[0].set_value("⚙️ 設定").run()
ok(at.text_area(key="set_prof_vips").value == "boss@example.com｜主管" and at.multiselect(key="set_prof_workdays").value == ["週一", "週二"], "重新進設定頁，欄位帶入已儲存的值")
at.button(key="set_btn_reset").click().run()
ok(S.get_profile()["emails"] == ["me@example.com"], "還原預設不清個人資料")

print("\nFAILED:", fails or "none")
