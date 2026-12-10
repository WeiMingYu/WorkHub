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

fails = []
def ok(c, l):
    print(("[ok]  " if c else "[FAIL] ") + l)
    if not c: fails.append(l)

db = lambda: sqlite3.connect(config.DB_PATH)
def row(i):
    d = db(); d.row_factory = sqlite3.Row
    r = d.execute("select * from 記事 where id=?", (i,)).fetchone(); d.close(); return r
dt = lambda s: datetime.strptime(s, "%Y-%m-%d %H:%M")

NOW = dt("2026-11-23 17:55")          # 週一
def q(text):
    r = N.parse_quick(text, NOW); return r["title"], r["remind_at"], r["repeat"]

# ===== 1. 快速輸入解析 =====
ok(q("明天 9:00 開會") == ("開會", "2026-11-24 09:00", "不重複"), "明天 9:00 開會")
ok(q("30 分鐘後 倒垃圾") == ("倒垃圾", "2026-11-23 18:25", "不重複"), "30 分鐘後")
ok(q("半小時後 關火") == ("關火", "2026-11-23 18:25", "不重複"), "半小時後")
ok(q("2小時後 取貨") == ("取貨", "2026-11-23 19:55", "不重複"), "2 小時後")
ok(q("三天後 繳費") == ("繳費", "2026-11-26 09:00", "不重複"), "三天後（中文數字、預設 09:00）")
ok(q("每天 18:00 寫日報") == ("寫日報", "2026-11-23 18:00", "每天"), "每天 18:00（今天還沒到就從今天起）")
ok(q("每週一 10點 週會") == ("週會", "2026-11-30 10:00", "每週"), "每週一 10點（今天週一已過 → 下週一）")
ok(q("每月 5號 繳電話費") == ("繳電話費", "2026-12-05 09:00", "每月"), "每月 5號")
ok(N.parse_quick("每月 5號 繳電話費", NOW)["month_day"] == 5, "每月原定日 = 5")
ok(q("平日 8:30 打卡") == ("打卡", "2026-11-24 08:30", "平日"), "平日 8:30")
ok(q("下週三下午3點 看牙醫") == ("看牙醫", "2026-12-02 15:00", "不重複"), "下週三下午3點")
ok(q("週五 17:00 下班前結案") == ("下班前結案", "2026-11-27 17:00", "不重複"), "週五 17:00")
ok(q("週一 9點 週報") == ("週報", "2026-11-30 09:00", "不重複"), "今天就是週一、9 點已過 → 下週一")
ok(q("11/30 交報告") == ("交報告", "2026-11-30 09:00", "不重複"), "11/30（只有日期用預設時間）")
ok(q("12月25日 聖誕聚會") == ("聖誕聚會", "2026-12-25 09:00", "不重複"), "12月25日")
ok(q("1月3日 年度計畫") == ("年度計畫", "2027-01-03 09:00", "不重複"), "日期已過 → 明年")
ok(q("晚上8點 吃藥") == ("吃藥", "2026-11-23 20:00", "不重複"), "只說晚上 8 點 → 今天")
ok(q("上午9點 回信") == ("回信", "2026-11-24 09:00", "不重複"), "只說時間、今天已過 → 明天")
ok(q("明晚 聚餐") == ("聚餐", "2026-11-24 20:00", "不重複"), "明晚沒說幾點 → 20:00")
ok(q("明早9點半 搭車") == ("搭車", "2026-11-24 09:30", "不重複"), "明早9點半")
ok(q("提醒我 明天九點 開會") == ("開會", "2026-11-24 09:00", "不重複"), "提醒我＋中文數字")
ok(q("開會資料 明天下午兩點") == ("開會資料", "2026-11-24 14:00", "不重複"), "日期時間在後面、下午兩點")
ok(q("買三瓶牛奶") == ("買三瓶牛奶", None, "不重複"), "沒有時間 → 普通記事，標題不被改動")
ok(q("三月份報告的格式") == ("三月份報告的格式", None, "不重複"), "「三月份」不是日期，標題保留原樣")
ok(q("   ") == ("", None, "不重複"), "空白輸入")
s = N.parse_quick("明天 9:00 開會", NOW)["summary"]
ok(s == "明天 09:00", f"確認摘要：{s}")

# ===== 2. 重複規則 =====
nx = lambda base, rep, after, md=None: N.next_occurrence(base, rep, dt(after), md)
ok(nx("2026-11-23 09:00", "每天", "2026-11-23 17:55") == "2026-11-24 09:00", "每天：往後一天")
ok(nx("2026-11-20 09:00", "每天", "2026-11-23 17:55") == "2026-11-24 09:00", "每天：落後好幾天也只跳到下一次")
ok(nx("2026-11-23 09:00", "每週", "2026-11-23 17:55") == "2026-11-30 09:00", "每週：+7 天")
ok(nx("2026-11-27 09:00", "平日", "2026-11-27 10:00") == "2026-11-30 09:00", "平日：週五之後跳到週一")
ok(nx("2026-11-23 09:00", "平日", "2026-11-23 08:00") == "2026-11-23 09:00", "平日：今天還沒到就是今天")
ok(nx("2026-01-31 09:00", "每月", "2026-01-31 10:00", 31) == "2026-02-28 09:00", "每月 31 號：2 月取月底")
ok(nx("2026-02-28 09:00", "每月", "2026-02-28 10:00", 31) == "2026-03-31 09:00", "每月 31 號：3 月回到 31（不會漂移）")
ok(nx("2026-12-15 09:00", "每月", "2026-12-15 10:00") == "2027-01-15 09:00", "每月：跨年")
ok(nx("2026-11-23 09:00", "不重複", "2026-11-23 10:00") is None, "不重複 → None")

# ===== 3. 新增、更新、釘選 =====
a = N.create_note("買牛奶", tags="採購, 家裡、採購")
ok(row(a)["提醒狀態"] == "無" and row(a)["標籤"] == "採購,家裡", "普通記事：狀態無、標籤去重")
b = N.create_note("開會", remind_at="2026-11-23 18:00", repeat="每天")
ok(row(b)["提醒狀態"] == "待響" and row(b)["重複"] == "每天", "帶提醒的記事 → 待響")
c = N.create_note("繳費", remind_at="2026-01-31 09:00", repeat="每月")
ok(row(c)["每月日"] == 31, "每月自動記下原定日")
try:
    N.create_note("   "); ok(False, "空標題要擋")
except ValueError:
    ok(True, "空標題要擋")
ok(N.toggle_pin(a) is True and row(a)["釘選"] == 1 and N.toggle_pin(a) is False, "釘選／取消釘選")
N.update_note(a, "買牛奶和蛋", "x", "採購", False, None, "2026-11-24 08:00", "不重複")
ok(row(a)["提醒狀態"] == "待響" and row(a)["提醒時間"] == "2026-11-24 08:00", "更新時加上提醒 → 待響")
N.update_note(a, "買牛奶和蛋", "改內容", "採購", False, None, "2026-11-24 08:00", "不重複")
ok(row(a)["提醒狀態"] == "待響", "只改內容、提醒沒變 → 狀態維持")
N.update_note(a, "買牛奶和蛋", "改內容", "採購", False, None, "", "每天")
ok(row(a)["提醒狀態"] == "無" and row(a)["提醒時間"] is None and row(a)["重複"] == "不重複", "清掉提醒時間 → 狀態無、重複歸零")

# ===== 4. 到期、響過、重複、貪睡 =====
d0 = db(); d0.execute("delete from 記事"); d0.commit(); d0.close()
once = N.create_note("一次性", remind_at="2026-11-23 17:50")
daily = N.create_note("每天提醒", remind_at="2026-11-23 17:30", repeat="每天")
future = N.create_note("還沒到", remind_at="2026-11-23 20:00")
plain = N.create_note("普通記事")
due = N.due_reminders(NOW)
ok([x["標題"] for x in due] == ["每天提醒", "一次性"], "到期清單：只有時間已到、依時間排序")
ok(due[0]["late_min"] == 25 and due[1]["late_min"] == 5, "遲了幾分鐘算得出來")

N.mark_rung(once, NOW)
ok(row(once)["提醒狀態"] == "已響", "一次性響過 → 已響")
N.mark_rung(daily, NOW)
ok(row(daily)["提醒狀態"] == "待響" and row(daily)["提醒時間"] == "2026-11-24 17:30", "每天提醒響過 → 推到明天、維持待響")
ok([x["標題"] for x in N.due_reminders(NOW)] == [], "響過的不會再到期")

# 貪睡：對已響的一次性提醒
t = N.snooze(once, 10, NOW)
ok(t == "2026-11-23 18:05" and row(once)["提醒狀態"] == "待響" and row(once)["貪睡到"] == t, "貪睡 10 分鐘 → 待響＋貪睡到")
ok(row(once)["提醒時間"] == "2026-11-23 17:50", "貪睡不改原本的提醒時間")
ok(N.due_reminders(dt("2026-11-23 18:04")) == [] and [x["標題"] for x in N.due_reminders(dt("2026-11-23 18:05"))] == ["一次性"], "貪睡時間到才會再響")
N.mark_rung(once, dt("2026-11-23 18:05"))
ok(row(once)["提醒狀態"] == "已響" and row(once)["貪睡到"] is None, "貪睡響過 → 已響、貪睡清空")

# 重複提醒被貪睡：響完貪睡後不會把「下一次」又推一次
N.snooze(daily, 10, dt("2026-11-23 17:35"))
N.mark_rung(daily, dt("2026-11-23 17:45"))
ok(row(daily)["提醒時間"] == "2026-11-24 17:30" and row(daily)["貪睡到"] is None and row(daily)["提醒狀態"] == "待響", "重複提醒貪睡響過 → 下一次維持明天")

# 沒設提醒的記事也能貪睡 ＝ N 分鐘後提醒我
t = N.snooze(plain, 15, NOW)
ok(row(plain)["提醒時間"] == t == "2026-11-23 18:10" and row(plain)["提醒狀態"] == "待響", "沒設提醒的記事貪睡 → 建立一次性提醒")

# 完成
msg = N.complete_reminder(once, NOW)
ok(row(once)["提醒狀態"] == "完成" and row(once)["完成時間"] == "2026-11-23 17:55:00" and msg == "提醒已完成", "一次性提醒 → 完成（寫入完成時間）")
msg = N.complete_reminder(daily, NOW)
ok(row(daily)["提醒狀態"] == "待響" and "下一次" in msg, "重複提醒按完成 → 只確認這次，下次照響")
ok(N.complete_reminder(future := N.create_note("沒提醒的"), NOW) == "這則記事沒有設定提醒", "沒設提醒按完成 → 提示")

# ===== 5. 過期太久不補送 =====
d0 = db(); d0.execute("delete from 記事"); d0.commit(); d0.close()
old_once = N.create_note("很久以前", remind_at="2026-11-20 09:00")
old_daily = N.create_note("很久以前的每天", remind_at="2026-11-20 09:00", repeat="每天")
fresh = N.create_note("剛過", remind_at="2026-11-23 17:00")
ok([x["標題"] for x in N.due_reminders(NOW)] == ["剛過"], "超過 NOTE_MISSED_HOURS 的不再算到期")
n = N.expire_missed(NOW)
ok(n == 2 and row(old_once)["提醒狀態"] == "已過期", "一次性過期 → 已過期")
ok(row(old_daily)["提醒狀態"] == "待響" and row(old_daily)["提醒時間"] == "2026-11-24 09:00", "重複提醒過期 → 直接排到下一次")
ok(row(fresh)["提醒狀態"] == "待響", "沒過期的不動")

# ===== 6. 總覽（秘書／行程頁用）=====
d0 = db(); d0.execute("delete from 記事"); d0.commit(); d0.close()
N.create_note("快到了", remind_at="2026-11-23 18:30")
N.create_note("晚點", remind_at="2026-11-23 21:00")
N.create_note("明天的", remind_at="2026-11-24 09:00")
N.create_note("錯過了", remind_at="2026-11-23 17:00")
rg = N.create_note("響過了", remind_at="2026-11-23 16:00"); N.mark_rung(rg, NOW)
ov = N.reminder_overview(NOW)
ok(ov["soon"] == [("18:30", "快到了", 35)], f"60 分鐘內：{ov['soon']}")
ok(ov["later"] == [("21:00", "晚點")], "今天稍晚")
ok(ov["missed"] == ["錯過了"], "時間已過還沒響")
ok(ov["ringing"] == ["響過了"], "已響等確認")
df = N.reminders_between("2026-11-23", "2026-11-23")
ok(sorted(df["標題"].tolist()) == sorted(["快到了", "晚點", "錯過了", "響過了"]), "行程頁：某天範圍內的提醒")
ok(len(N.reminders_between(None, None)) == 5, "行程頁：不限範圍")

# ===== 7. 刪除 =====
N.delete_note(rg)
ok(row(rg) is None, "刪除記事")

print("\nFAILED:", fails or "none")
