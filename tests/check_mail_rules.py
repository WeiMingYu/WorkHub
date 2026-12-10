import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.helpers import ROOT, MAIN, setup, seed
setup()          # ⚠️ 要在 import config 之前：改用暫存資料庫
import config
import sqlite3, sys
from streamlit.testing.v1 import AppTest
from database.db_schema import reset_db
from modules.timeutil import now_local
reset_db()
db = sqlite3.connect(config.DB_PATH)
q = lambda sql, p=(): db.execute(sql, p).fetchall()
# ⚠️ 收信時間用「今天」往回推的相對日期：趨勢圖預設只看最近 7 天，
# 寫死日期會隨時間過期（2026-11-23 的信到 12 月就超出 7 天，趨勢圖不畫、測試失敗）
D = now_local().date()
def mail(g, sender, email, subj, ts, labels="INBOX", cat=None, imp=None, src=None, summ=None):
    db.execute("insert into 信件摘要 (gmail_message_id,寄件者,寄件者email,主旨,片段,gmail標籤,收信時間,AI分類,重要性,分類來源,AI摘要) values (?,?,?,?,?,?,?,?,?,?,?)",
               (g, sender, email, subj, "片段", labels, ts, cat, imp, src, summ))
mail("li1", "SocialNet", "invitations@mail.social.example.com", "某人在您的人脈網中很受歡迎", f"{D} 12:34:00", cat="需回覆", imp="中", src="AI", summ="SocialNet 通知")
mail("li2", "SocialNet", "jobs@social.example.com", "Google 正在招聘", f"{D} 13:46:00", cat="通知", imp="低", src="AI", summ="職缺")
mail("ad", "ShopCo", "info@shop.example.com", "本週新品", f"{D} 12:18:00", labels="INBOX,CATEGORY_PROMOTIONS")
mail("real", "王經理", "wang@client.example.com", "請問可以面試嗎", f"{D} 09:00:00", cat="需回覆", imp="高", src="AI", summ="詢問面試")
db.commit()

fails = []
def ok(c, label):
    print(("[ok]  " if c else "[FAIL] ") + label)
    if not c: fails.append(label)
def btn(at, label=None, key=None):
    for b in at.button:
        if (key and b.key == key) or (label and b.label == label): return b
    raise KeyError(label or key)
fresh = lambda: sqlite3.connect(config.DB_PATH)

at = AppTest.from_file(str(MAIN), default_timeout=60).run()
at.sidebar.radio[0].set_value("📧 信件").run()
ok(not at.exception, f"信件頁載入 {[e.value for e in at.exception][:1]}")
labels = [m.label for m in at.metric]
ok(labels == ["未處理", "需回覆（未處理）", "高重要（未處理）", "今天新信", "最久未回／未辦"], f"KPI 計量卡 5 張 {labels}")
vals = {m.label: m.value for m in at.metric}
ok(vals["未處理"] == "4" and vals["需回覆（未處理）"] == "2" and vals["高重要（未處理）"] == "1", f"KPI 數字正確 {vals}")
ok(len(at.get("progress")) >= 1 or any("分析進度" in str(x) for x in at.main), "分析進度條存在")
charts = [e for e in at.main if "chart" in getattr(e, "type", "")]
print("   圖表元素:", [getattr(e, "type", "") for e in charts])
ok(len(charts) >= 3, "三張圖（分類、重要性、趨勢）都有畫出來")
at.radio(key="mail_dash_scope").set_value("全部").run(); ok(not at.exception, "切換統計範圍：全部")
at.radio(key="mail_dash_days").set_value(30).run(); ok(not at.exception, "切換趨勢 30 天")

# 摘要顯示完整：列表資料列不再截斷
long = "這是一段很長很長的摘要" * 8
db2 = fresh(); db2.execute("update 信件摘要 set AI摘要=? where gmail_message_id='li2'", (long,)); db2.commit(); db2.close()
at.run()
texts = " ".join(str(getattr(e, "value", "")) for e in at.markdown)
ok(long in texts, "列表摘要完整顯示（沒有被截成 40 字）")

# ===== ➕規則：以 LinkedIn 信件建立網域規則 → 兩封 LinkedIn 都被分類並略過 =====
li1 = q("select id from 信件摘要 where gmail_message_id='li1'")[0][0]
btn(at, key=f"mail_sel_{li1}").click().run()
btn(at, key="mail_btn_rule").click().run()
ok(at.selectbox(key=f"mailrule_type_rule_{li1}").value == "網域", "規則表單預設比對類型=網域")
ok(at.text_input(key=f"mailrule_value_rule_{li1}_網域").value == "mail.social.example.com", "預設帶入寄件者網域")
at.text_input(key=f"mailrule_value_rule_{li1}_網域").set_value("Social.example.com").run()
caps = " ".join(str(c.value) for c in at.caption)
ok("命中現有 2 封" in caps, "即時預覽：會命中現有 2 封")
at.selectbox(key=f"mailrule_cat_rule_{li1}").set_value("通知")
at.selectbox(key=f"mailrule_imp_rule_{li1}").set_value("低")
at.selectbox(key=f"mailrule_act_rule_{li1}").set_value("略過")
btn(at, key=f"mailrule_save_rule_{li1}").click().run()
rows = q("select gmail_message_id,AI分類,重要性,分類來源,處理狀態 from 信件摘要 where gmail_message_id like 'li%' order by id")
ok(rows == [("li1","通知","低","規則","略過"), ("li2","通知","低","規則","略過")], f"規則建立並立刻套用（含覆蓋 AI 舊判斷）{rows}")
ok(q("select 比對值 from 信件規則") == [("social.example.com",)], "比對值已正規化成小寫")
ok(q("select AI摘要 from 信件摘要 where gmail_message_id='li2'")[0][0] == long, "規則命中不覆蓋既有摘要")

# ===== 重複規則被擋 =====
ad = q("select id from 信件摘要 where gmail_message_id='ad'")[0][0]
at.run()
ok(f"mail_sel_{ad}" in [b.key for b in at.button], "未處理列表仍看得到其他信（略過的已隱藏）")
ok(f"mail_sel_{li1}" not in [b.key for b in at.button], "被規則自動略過的信從待處理列表消失")

# ===== 手動編輯 → 標為手動，之後規則不覆蓋 =====
real = q("select id from 信件摘要 where gmail_message_id='real'")[0][0]
btn(at, key=f"mail_sel_{real}").click().run()
btn(at, key="mail_btn_edit").click().run()
at.selectbox(key=f"mail_cat_edit_{real}").set_value("待辦")
btn(at, "確認儲存").click().run()
r = q("select AI分類,分類來源,判斷理由 from 信件摘要 where id=?", (real,))[0]
ok(r == ("待辦", "手動", "你手動修改"), f"編輯後標為手動 {r}")
db2 = fresh(); db2.execute("insert into 信件規則 (規則名稱,比對類型,比對值,分類,重要性) values ('客戶全廣告','網域','client.example.com','廣告','低')"); db2.commit(); db2.close()
btn(at, key="mail_btn_rules").click().run()
ok(q("select AI分類,分類來源 from 信件摘要 where id=?", (real,))[0] == ("待辦", "手動"), "套用規則：手動分類的信不被覆蓋")
ok(any("套用規則完成" in s.value for s in at.success), "套用規則顯示結果訊息")

# ===== Gmail 標籤分類 + 重分析（不需要 AI）=====
btn(at, key=f"mail_sel_{ad}").click().run()
btn(at, key="mail_btn_reanalyze").click().run()
r = q("select AI分類,重要性,分類來源,判斷理由 from 信件摘要 where id=?", (ad,))[0]
ok(r[0] == "廣告" and r[2] == "Gmail標籤", f"重新分析：促銷標籤直接分類、不需 AI {r}")
ok(not at.exception, "重新分析無例外")

# ===== 規則頁 =====
at.sidebar.radio[0].set_value("📏 信件規則").run()
ok(not at.exception, f"規則頁載入 {[e.value for e in at.exception][:1]}")
rid = q("select id from 信件規則 where 比對值='social.example.com'")[0][0]
btn(at, key=f"rule_sel_{rid}").click().run()
ok(any("已選取" in i.value for i in at.info), "規則頁選取後顯示命中數")
btn(at, key="rule_btn_toggle").click().run()
ok(q("select 啟用 from 信件規則 where id=?", (rid,))[0][0] == 0, "啟用／停用切換")
btn(at, key="rule_btn_add").click().run()
at.text_input(key="rule_name_add_new").set_value("壞規則")
at.text_input(key="rule_value_add_new").set_value("a@example.com")      # 類型預設網域 + 含 @ → 擋下
btn(at, "確認新增").click().run()
ok(any("不要含 @" in e.value for e in at.error), "網域含 @ 被擋下")
at.selectbox(key="rule_type_add_new").set_value("寄件者")
btn(at, "確認新增").click().run()
ok(q("select 比對類型,比對值 from 信件規則 where 規則名稱='壞規則'") == [("寄件者", "a@example.com")], "寄件者類型新增成功")
btn(at, key="rule_btn_add").click().run()
at.text_input(key="rule_name_add_new").set_value("重複")
at.selectbox(key="rule_type_add_new").set_value("寄件者")
at.text_input(key="rule_value_add_new").set_value("A@Example.com")
btn(at, "確認新增").click().run()
ok(any("相同" in e.value for e in at.error), "重複規則被擋下（大小寫視為相同）")
newid = q("select id from 信件規則 where 規則名稱='壞規則'")[0][0]
btn(at, key=f"rule_sel_{newid}").click().run() if f"rule_sel_{newid}" in [b.key for b in at.button] else None
at.session_state["rule_selected_id"] = newid; at.session_state["rule_form_mode"] = None; at.run()
btn(at, key="rule_btn_del").click().run()
btn(at, "確認刪除").click().run()
ok(q("select count(*) from 信件規則 where id=?", (newid,))[0][0] == 0, "刪除規則")
btn(at, key="rule_btn_apply").click().run()
ok(any("套用完成" in s.value for s in at.success), "規則頁 套用全部")

print("\nFAILED:", fails if fails else "none")
