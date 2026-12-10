import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.helpers import ROOT, MAIN, setup, seed
setup()          # ⚠️ 要在 import config 之前：改用暫存資料庫
import config
seed()
import sqlite3, sys
from streamlit.testing.v1 import AppTest
db = lambda sql, p=(): sqlite3.connect(config.DB_PATH).execute(sql, p).fetchall()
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

at = AppTest.from_file(str(MAIN), default_timeout=30).run()

# ================= 待辦 =================
at.sidebar.radio[0].set_value("✅ 待辦").run()
noexc(at, "待辦頁載入")
ok(btn(at, key="todo_btn_edit").disabled, "未選取時 編輯 按鈕 disabled（但仍顯示）")
ok(btn(at, key="todo_btn_del").disabled, "未選取時 刪除 按鈕 disabled")
tid = db("select id from 待辦 where 標題='逾期的事'")[0][0]
btn(at, key=f"todo_sel_{tid}").click().run()
ok(at.session_state["todo_selected_id"] == tid, "點 ○ 選取該筆")
ok(not btn(at, key="todo_btn_edit").disabled, "選取後 編輯 可按")
btn(at, key="todo_btn_edit").click().run()
at.text_input(key=f"todo_title_edit_{tid}").set_value("逾期的事（已改）")
at.selectbox(key=f"todo_prio_edit_{tid}").set_value(2)
btn(at, "確認儲存").click().run()
noexc(at, "編輯儲存無錯誤")
r = db("select 標題,優先順序 from 待辦 where id=?", (tid,))[0]
ok(r == ("逾期的事（已改）", 2), f"編輯寫入資料庫 {r}")

# 新增（空標題應擋下，填了才新增）
btn(at, key="todo_btn_add").click().run()
btn(at, "確認新增").click().run()
ok(any("標題不得為空" in e.value for e in at.error), "空標題被擋下")
at.text_input(key="todo_title_add_new").set_value("新增的待辦")
at.selectbox(key="todo_status_add_new").set_value("進行中")
btn(at, "確認新增").click().run()
r = db("select 標題,來源類型,狀態,優先順序 from 待辦 where 標題='新增的待辦'")
ok(r == [("新增的待辦", "手動", "進行中", 3)], f"新增寫入，預設優先順序 3 {r}")

# 標記完成 → 完成時間自動寫入；再按一次回待辦
nid = db("select id from 待辦 where 標題='新增的待辦'")[0][0]
ok(at.session_state["todo_selected_id"] == nid, "新增後自動選取新資料")
btn(at, key="todo_btn_done").click().run()
r = db("select 狀態,完成時間 is not null from 待辦 where id=?", (nid,))[0]
ok(r == ("完成", 1), f"標記完成自動寫完成時間 {r}")

# 完成的待辦被預設篩選濾掉 → 選取自動清除（預期行為）；放寬篩選後再選取來測刪除
ok(at.session_state["todo_selected_id"] is None, "完成後被篩選濾掉，選取自動清除")
at.multiselect(key="todo_f_status").set_value(["待辦", "進行中", "完成", "取消"]).run()
btn(at, key=f"todo_sel_{nid}").click().run()
btn(at, key="todo_btn_del").click().run()
ok(len(at.warning) > 0, "刪除前出現確認警告")
btn(at, "確認刪除").click().run()
ok(db("select count(*) from 待辦 where id=?", (nid,))[0][0] == 0, "確認刪除後資料已移除")

# ================= 專案 =================
at.sidebar.radio[0].set_value("📁 專案").run()
noexc(at, "專案頁載入")
pid = db("select id from 專案主檔 where 專案代號='demo_scraper'")[0][0]
btn(at, key=f"proj_sel_{pid}").click().run()
btn(at, key="proj_btn_edit").click().run()
at.text_input(key=f"proj_next_edit_{pid}").set_value("寫完匯出功能")
at.selectbox(key=f"proj_status_edit_{pid}").set_value("暫停")
btn(at, "確認儲存").click().run()
r = db("select 下一步,狀態,完成度 from 專案主檔 where id=?", (pid,))[0]
ok(r == ("寫完匯出功能", "暫停", 50), f"專案手動欄位儲存、自動欄位(完成度)不變 {r}")
btn(at, key="proj_btn_add").click().run()
at.text_input(key="proj_code_add_new").set_value("manual_proj")
at.text_input(key="proj_path_add_new").set_value("D:/work/manual_proj")
btn(at, "確認新增").click().run()
ok(db("select 狀態 from 專案主檔 where 專案代號='manual_proj'") == [("未分類",)], "手動新增專案，預設狀態「未分類」")
btn(at, key="proj_btn_add").click().run()
at.text_input(key="proj_code_add_new").set_value("manual_proj")
at.text_input(key="proj_path_add_new").set_value("D:/other")
btn(at, "確認新增").click().run()
ok(any("已存在" in e.value for e in at.error), "重複專案代號被擋下")
btn(at, key="proj_btn_scan").click().run()
ok(any("掃描根目錄不存在" in e.value for e in at.error), "掃描失敗（D:\\work 不存在）顯示錯誤而不是崩潰")

# ================= 行程 =================
at.sidebar.radio[0].set_value("📅 行程").run()
noexc(at, "行程頁載入")
gid = db("select id from 行程事件 where google_event_id='g1'")[0][0]
mid_ = db("select id from 行程事件 where 標題='今天的會議'")[0][0]
btn(at, key=f"event_sel_{gid}").click().run()
ok(btn(at, key="event_btn_del").disabled, "Google 行程 刪除 disabled")
btn(at, key="event_btn_edit").click().run()
ok(at.text_input(key=f"event_title_edit_{gid}").disabled, "Google 行程標題欄位鎖定")
btn(at, "確認儲存").click().run()
btn(at, key=f"event_sel_{mid_}").click().run()
ok(not btn(at, key="event_btn_del").disabled, "手動行程 刪除 可按")
btn(at, key="event_btn_todo").click().run()
r = db("select 標題,來源類型,到期日 is not null from 待辦 where 來源類型='行程'")
ok(len(r) == 1 and r[0][0] == "準備：今天的會議", f"行程轉待辦 {r}")
btn(at, key="event_btn_todo").click().run()
ok(db("select count(*) from 待辦 where 來源類型='行程'")[0][0] == 1, "重複轉待辦不會建立第二筆")
btn(at, key="event_btn_add").click().run()
at.text_input(key="event_title_add_new").set_value("手動新增行程")
btn(at, "確認新增").click().run()
ok(db("select 來源,全天 from 行程事件 where 標題='手動新增行程'") == [("手動", 0)], "手動新增行程")

# ================= 信件 =================
at.sidebar.radio[0].set_value("📧 信件").run()
noexc(at, "信件頁載入")
ma = db("select id from 信件摘要 where gmail_message_id='a'")[0][0]
mb = db("select id from 信件摘要 where gmail_message_id='b'")[0][0]
btn(at, key=f"mail_sel_{ma}").click().run()
btn(at, key="mail_btn_todo").click().run()
r = db("select 處理狀態,轉待辦_id is not null from 信件摘要 where id=?", (ma,))[0]
ok(r == ("已轉待辦", 1), f"信件轉待辦 {r}")
t = db("select 優先順序,來源類型 from 待辦 where 來源類型='信件'")
ok(t == [(1, "信件")], f"重要性「高」→ 待辦優先順序 1 {t}")
ok(at.session_state["mail_selected_id"] == mb, "只剩一封信時自動選取，且功能列按鈕立刻可按")
ok(not btn(at, key="mail_btn_skip").disabled, "單筆自動選取後 略過 按鈕不是灰的")
btn(at, key="mail_btn_skip").click().run()
ok(db("select 處理狀態 from 信件摘要 where id=?", (mb,)) == [("略過",)], "略過")
btn(at, key="mail_btn_ai").click().run()
noexc(at, "沒有 AI 引擎可用時按 AI 摘要不崩潰")

# ================= 首頁同步按鈕（Google 未設定）=================
at.sidebar.radio[0].set_value("🏠 今天").run()
btn(at, key="today_btn_mail").click().run()
noexc(at, "Google 未授權時按同步信件顯示錯誤、不崩潰")
print("errors shown:", [e.value[:60] for e in at.error])

print("\nFAILED:", fails if fails else "none")
