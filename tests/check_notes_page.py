import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.helpers import ROOT, MAIN, setup, seed
setup()          # ⚠️ 要在 import config 之前：改用暫存資料庫
import config
seed()
import sqlite3
from datetime import timedelta
from streamlit.testing.v1 import AppTest
from modules.timeutil import now_local

db = lambda sql, p=(): (lambda c: (c.execute(sql, p).fetchall(), c.commit(), c.close())[0])(sqlite3.connect(config.DB_PATH))
fails = []
def ok(cond, label):
    print(("[ok]  " if cond else "[FAIL] ") + label)
    if not cond: fails.append(label)
def noexc(at, label):
    ok(not at.exception, label + (f"  {[e.value for e in at.exception][:1]}" if at.exception else ""))
def btn(at, label=None, key=None):
    for b in at.button:
        if (key and b.key == key) or (label and b.label == label):
            return b
    raise KeyError(label or key)
def quick(at, text):
    at.text_input(key="note_quick_text").set_value(text)
    btn(at, "記下來").click().run()

at = AppTest.from_file(str(MAIN), default_timeout=30).run()
at.sidebar.radio[0].set_value("📝 記事").run()
noexc(at, "記事頁載入")
ok(btn(at, key="note_btn_edit").disabled and btn(at, key="note_btn_snooze").disabled and btn(at, key="note_btn_pin").disabled, "未選取時各按鈕 disabled（但仍顯示）")

# ===== 快速記 =====
tomorrow = (now_local() + timedelta(days=1)).strftime("%Y-%m-%d")
quick(at, "明天 9:00 開會")
r = db("select id,標題,提醒時間,提醒狀態,重複 from 記事 where 標題='開會'")
ok(r and r[0][2] == f"{tomorrow} 09:00" and r[0][3] == "待響" and r[0][4] == "不重複", f"快速記：明天 9:00 開會 → 自動設提醒 {r}")
meet = r[0][0]
ok(at.session_state["note_selected_id"] == meet, "新增後自動選取")
ok(any("已記下" in e.value and "明天 09:00" in e.value for e in at.success), "訊息顯示解析出的時間")
quick(at, "買牛奶")
r = db("select 提醒狀態,提醒時間 from 記事 where 標題='買牛奶'")
ok(r == [("無", None)], "沒提到時間 → 普通記事")
milk = db("select id from 記事 where 標題='買牛奶'")[0][0]
quick(at, "每週一 10點 週會")
r = db("select 重複,提醒狀態 from 記事 where 標題='週會'")
ok(r == [("每週", "待響")], "每週一 10點 週會 → 重複提醒")
at.text_input(key="note_quick_text").set_value("   ")
btn(at, "記下來").click().run()
ok(any("請先輸入內容" in e.value for e in at.warning), "空白輸入被擋下")
ok(db("select count(*) from 記事")[0][0] == 3, "空白輸入不會新增")

# ===== 選取、釘選、排序 =====
btn(at, key=f"note_sel_{milk}").click().run()
ok(at.session_state["note_selected_id"] == milk, "點 ○ 選取")
btn(at, key="note_btn_pin").click().run()
ok(db("select 釘選 from 記事 where id=?", (milk,))[0][0] == 1, "釘選")
ids = [int(b.key.split("_")[-1]) for b in at.button if b.key and b.key.startswith("note_sel_")]
ok(ids[0] == milk, "釘選的記事排最上面")
ok(btn(at, key="note_btn_pin").label == "📌 取消釘選", "已釘選時按鈕變「取消釘選」")
btn(at, key="note_btn_pin").click().run()
ok(db("select 釘選 from 記事 where id=?", (milk,))[0][0] == 0, "取消釘選")

# ===== 貪睡、完成 =====
ok(btn(at, key="note_btn_done").disabled, "沒有提醒的記事 → 完成提醒 disabled")
btn(at, key="note_btn_snooze").click().run()
r = db("select 提醒狀態,重複,提醒時間 from 記事 where id=?", (milk,))[0]
ok(r[0] == "待響" and r[2] is not None, "沒提醒的記事按貪睡 → 建立一次性提醒")
ok(not btn(at, key="note_btn_done").disabled, "有提醒後 完成提醒 可按")
btn(at, key="note_btn_done").click().run()
ok(db("select 提醒狀態 from 記事 where id=?", (milk,))[0][0] == "完成", "完成提醒")
btn(at, key=f"note_sel_{meet}").click().run()
btn(at, key="note_btn_snooze").click().run()
r = db("select 貪睡到,提醒時間 from 記事 where id=?", (meet,))[0]
ok(r[0] is not None and r[1] == f"{tomorrow} 09:00", "貪睡只寫貪睡到、不改原本提醒時間")

# ===== 轉待辦 =====
btn(at, key="note_btn_todo").click().run()
t = db("select id,標題,來源類型,到期日 from 待辦 where 來源類型='記事'")
ok(len(t) == 1 and t[0][1] == "開會" and t[0][3] == tomorrow, f"轉待辦：標題、到期日 = 提醒日期 {t}")
btn(at, key="note_btn_todo").click().run()
ok(db("select count(*) from 待辦 where 來源類型='記事'")[0][0] == 1, "重複轉只會有一筆")
ok(any("已經轉過" in e.value for e in at.success), "重複轉有提示")

# ===== 編輯 =====
btn(at, key="note_btn_edit").click().run()
k = f"edit_{meet}"
at.text_input(key=f"note_title_{k}").set_value("開會（改）")
at.text_area(key=f"note_content_{k}").set_value("帶筆電")
at.text_input(key=f"note_tags_{k}").set_value("工作, 會議")
at.selectbox(key=f"note_repeat_{k}").set_value("每天")
btn(at, "確認儲存").click().run()
noexc(at, "編輯儲存無錯誤")
r = db("select 標題,內容,標籤,重複,提醒狀態,貪睡到 from 記事 where id=?", (meet,))[0]
ok(r == ("開會（改）", "帶筆電", "工作,會議", "每天", "待響", None), f"編輯寫入；改了重複規則 → 重新待響、貪睡清掉 {r}")
btn(at, key="note_btn_edit").click().run()
at.checkbox(key=f"note_alarm_{k}").set_value(False)
btn(at, "確認儲存").click().run()
r = db("select 提醒狀態,提醒時間,重複 from 記事 where id=?", (meet,))[0]
ok(r == ("無", None, "不重複"), "取消「設定提醒」→ 清掉提醒")
btn(at, key="note_btn_add").click().run()
btn(at, "確認新增").click().run()
ok(any("標題不得為空" in e.value for e in at.error), "完整表單：空標題被擋下")
at.text_input(key="note_title_add_new").set_value("完整表單的記事")
at.checkbox(key="note_alarm_add_new").set_value(True)
at.selectbox(key="note_repeat_add_new").set_value("平日")
btn(at, "確認新增").click().run()
r = db("select 重複,提醒狀態,釘選 from 記事 where 標題='完整表單的記事'")
ok(r == [("平日", "待響", 0)], f"完整表單新增帶提醒與重複 {r}")

# ===== 篩選 =====
at.text_input(key="note_f_kw").set_value("牛奶").run()
n = len([b for b in at.button if b.key and b.key.startswith("note_sel_")])
ok(n == 1 and at.session_state["note_selected_id"] == milk, "關鍵字篩選只剩 1 筆並自動選取")
at.text_input(key="note_f_kw").set_value("").run()
at.checkbox(key="note_f_attention").set_value(True).run()
titles_n = len([b for b in at.button if b.key and b.key.startswith("note_sel_")])
want = db("select count(*) from 記事 where 提醒狀態 in ('待響','已響')")[0][0]
ok(titles_n == want and want >= 2, f"只看有提醒待處理：{titles_n} 筆（資料庫 {want} 筆）")
at.checkbox(key="note_f_attention").set_value(False).run()

# ===== 刪除 =====
btn(at, key=f"note_sel_{milk}").click().run()
btn(at, key="note_btn_del").click().run()
btn(at, key="note_confirm_del").click().run()
ok(db("select count(*) from 記事 where id=?", (milk,))[0][0] == 0, "刪除記事")

# ===== 今天頁：秘書提醒、前往帶篩選；行程頁顯示提醒 =====
db("delete from 記事")
soon = (now_local() + timedelta(minutes=20)).strftime("%Y-%m-%d %H:%M")
db("insert into 記事 (標題,提醒時間,提醒狀態) values ('二十分鐘後的事',?, '待響')", (soon,))
db("insert into 記事 (標題,提醒時間,提醒狀態) values ('響過沒確認','2026-01-01 09:00','已響')")
db("insert into 記事 (標題,釘選) values ('釘選的想法',1)")
at.sidebar.radio[0].set_value("🏠 今天").run()
noexc(at, "今天頁載入（有記事提醒）")
texts = " ".join(str(m.value) for m in at.markdown) + " ".join(str(m.value) for m in at.dataframe) if False else ""
go = [b for b in at.button if b.key and b.key.startswith("today_sec_go_")]
labels = [b.label for b in go]
ok("看記事" in labels or "去確認" in labels, f"秘書簡報有前往記事頁的按鈕 {labels}")
target = next(b for b in go if b.label in ("看記事", "去確認"))
target.click().run()
ok(at.sidebar.radio[0].value == "📝 記事" and at.session_state["note_f_attention"] is True, "前往 → 切到記事頁，並勾「只看有提醒待處理」")
noexc(at, "跳轉後記事頁無錯誤")
shown = len([b for b in at.button if b.key and b.key.startswith("note_sel_")])
ok(shown == 2, f"篩選後只剩兩則有提醒的記事（{shown}）")
at.sidebar.radio[0].set_value("📅 行程").run()
noexc(at, "行程頁載入（有記事提醒區塊）")
at.sidebar.radio[0].set_value("🔔 通知").run()
noexc(at, "通知頁載入（有記事提醒狀態列）")

print("\nFAILED:", fails or "none")
