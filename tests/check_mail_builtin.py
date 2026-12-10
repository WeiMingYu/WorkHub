import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.helpers import ROOT, MAIN, setup, seed
setup()
import config
import sqlite3
seed()
from streamlit.testing.v1 import AppTest
from services import mail_rules as R, mail_ai, identity, settings as S

fails = []
def ok(c, l):
    print(("[ok]  " if c else "[FAIL] ") + l)
    if not c: fails.append(l)
db = lambda: sqlite3.connect(config.DB_PATH)
def mrow(i):
    d = db(); d.row_factory = sqlite3.Row
    r = d.execute("select * from 信件摘要 where id=?", (i,)).fetchone(); d.close(); return r
def add(email, subject, name="寄", src=None, cat=None, imp=None, ai="摘要", status="未處理"):
    d = db()
    cur = d.execute("""insert into 信件摘要 (gmail_message_id,寄件者,寄件者email,主旨,收信時間,片段,AI摘要,AI分類,重要性,分類來源,處理狀態)
                       values (?,?,?,?,?,?,?,?,?,?,?)""", (f"{email}|{subject}|{src}", name, email, subject, "2026-11-23 09:00:00", "x", ai, cat, imp, src, status))
    d.commit(); i = cur.lastrowid; d.close(); return i
def m(email, subject): return R.builtin_match(email, "", subject)

# ===== 1. 比對 =====
ok(m("noreply@104.example.com", "【670993】 是你的104登入驗證碼")["name"].startswith("驗證碼"), "驗證碼信（中文）")
ok(m("a@b.example.com", "Your verification code is 123456")["name"].startswith("驗證碼"), "驗證碼信（英文，不分大小寫）")
ok(m("a@b.example.com", "Your OTP: 1234") is not None, "OTP")
ok(m("invitations@" "linkedin.com", "某某人在您的人脈網中很歡迎")["name"].startswith("社群"), "LinkedIn 平台動態")
ok(m("x@mail." "linkedin.com", "hello") is not None and m("x@notlinkedin" ".com", "hello") is None, "網域含子網域，但不能只是字尾相同")
ok(m("noreply@shop.example.com", "訂單通知")["name"].startswith("系統寄件者"), "noreply 寄件者")
ok(m("no-reply@shop.example.com", "x") is not None and m("notifications@shop.example.com", "x") is not None, "no-reply／notifications")
ok(m("noreplyfan@shop.example.com", "x") is None, "名字只是開頭像 noreply 不算（noreplyfan）")
ok(m("boss@example.com", "請回覆報價") is None, "真人信件不會被內建規則吃掉")
ok(m("noreply@" "github.com", "[GitHub] A third-party OAuth application has been added to your account") is None, "帳號安全類主旨不套內建（交給 AI）")
ok(m("noreply@x.example.com", "安全性警示：新的登入") is None and m("noreply@x.example.com", "Security alert: new sign-in") is None, "安全性警示（中英文）不套內建")
ok(m("noreply@x.example.com", "您的密碼已變更") is None, "密碼變更不套內建")
ok(m("", "") is None and m(None, None) is None, "空值不會炸")

# ===== 1b. v0.9.2：面試／帳單截止／付款結果 =====
r_ = m("hr@example.com", "【某電信】邀請您參加 AI自助面試")
ok(r_ and r_["name"] == "面試邀約" and r_["category"] == "需回覆" and r_["importance"] == "高", "面試邀約（中文）→ 需回覆／高")
ok(m("hr@example.com", "Interview invitation: Software Engineer")["name"] == "面試邀約", "面試邀約（英文）")
ok(m("noreply@shop.example.com", "邀請您面試") ["name"] == "面試邀約", "面試邀約優先於 noreply 寄件者規則")
ok((m("jobs@example.com", "10 個面試技巧讓你上岸") or {}).get("name") != "面試邀約", "只是提到『面試』的文章不算邀約")
r_ = m("bank@example.com", "提醒您本期信用卡帳單將於11月24日截止繳款，快到囉！")
ok(r_ and r_["name"] == "帳單／繳款截止" and r_["category"] == "待辦" and r_["importance"] == "高", "帳單截止提醒 → 待辦／高")
ok(m("bill@example.com", "Payment due: invoice 123")["name"] == "帳單／繳款截止", "帳單截止（英文）")
r_ = m("tel@example.com", "中華電信115年10月電信費用繳費結果通知[郵件編號:471603615]")
ok(r_ and r_["name"] == "繳費／付款結果通知" and r_["category"] == "通知" and r_["importance"] == "低", "繳費結果通知 → 通知／低（雖然主旨也有『費用』）")
res = R.classify_without_ai("hr@example.com", "邀請您參加 AI自助面試", "", [])
ok("面試邀約，有時效" in res["reason"] and res["source"] == "內建", "判斷理由用規則自己的說明")
ok("系統自動信" in R.classify_without_ai("noreply@x.example.com", "訂單", "", [])["reason"], "沒寫 reason 的規則維持原本說明")

# ===== 2. 分類結果與優先序 =====
res = R.classify_without_ai("noreply@104.example.com", "登入驗證碼 123", "", [])
ok(res["source"] == "內建" and res["category"] == "通知" and res["importance"] == "低" and "內建規則" in res["reason"], "classify_without_ai：內建、通知、低、理由說明")
user_rule = [{"id": 1, "規則名稱": "我的規則", "比對類型": "主旨關鍵字", "比對值": "驗證碼", "分類": "待辦", "重要性": "高", "處理動作": "無", "啟用": 1}]
ok(R.classify_without_ai("noreply@104.example.com", "登入驗證碼 123", "", user_rule)["source"] == "規則", "你自己建的規則優先於內建")
res = R.classify_without_ai("a@mail.example.com", "促銷", "CATEGORY_PROMOTIONS", [])
ok(res["source"] == "Gmail標籤", "沒命中內建時，Gmail 標籤照舊")
res = R.classify_without_ai("noreply@x.example.com", "促銷", "CATEGORY_PROMOTIONS", [])
ok(res["source"] == "內建", "內建優先於 Gmail 標籤")
ok(R.SOURCE_RANK["規則"] < R.SOURCE_RANK["內建"] < R.SOURCE_RANK["Gmail標籤"] < R.SOURCE_RANK["AI"], "優先序：規則 > 內建 > Gmail標籤 > AI")

# ===== 3. 套用到現有信 =====
a = add("noreply@104.example.com", "【670993】 是你的104登入驗證碼", cat="需回覆", imp="高", src="AI")
b = add("boss@example.com", "請回覆報價", cat="需回覆", imp="高", src="AI")
c = add("noreply@104.example.com", "另一個驗證碼 999", cat="需回覆", imp="高", src="手動")
d_ = add("noreply@104.example.com", "舊驗證碼 111", cat="需回覆", imp="高", src="AI", status="已封存")
r = R.apply_rules_to_existing()
ok(mrow(a)["AI分類"] == "通知" and mrow(a)["重要性"] == "低" and mrow(a)["分類來源"] == "內建", "舊信：被 AI 判成『需回覆／高』的驗證碼信改為『通知／低』")
ok(mrow(b)["AI分類"] == "需回覆" and mrow(b)["分類來源"] == "AI", "真人信不受影響")
ok(mrow(c)["AI分類"] == "需回覆" and mrow(c)["分類來源"] == "手動", "手動分類的信不動")
ok(mrow(d_)["AI分類"] == "需回覆", "已處理（封存）的信預設不動")
ok(mrow(a)["AI摘要"] == "摘要", "原本的 AI 摘要保留")

# ===== 4. 新信：不問 AI =====
d = db(); d.execute("delete from 信件摘要")
d.execute("insert into 信件摘要 (gmail_message_id,寄件者,寄件者email,主旨,收信時間,片段) values ('n1','104','noreply@104.example.com','登入驗證碼 555','2026-11-23 09:00:00','x')")
d.execute("insert into 信件摘要 (gmail_message_id,寄件者,寄件者email,主旨,收信時間,片段) values ('n2','王','w@example.com','請問報價','2026-11-23 08:00:00','x')")
d.commit(); d.close()
asked = []
def fake(prompt, system_prompt=None, temperature=None):
    asked.append(prompt); return '{"summary":"s","category":"需回覆","importance":"中","reason":"r"}'
res = mail_ai.summarize_pending(ai_func=fake)
ok(res["by_rule"] == 1 and res["by_ai"] == 1 and len(asked) == 1 and "請問報價" in asked[0], "驗證碼信直接由內建規則分類，只有真人信交給 AI")

# ===== 5. 與重要的人搭配 =====
S.save_profile({"name": "小明", "vips": "noreply@104.example.com｜我的求職網"})
d = db(); d.row_factory = sqlite3.Row
i1 = d.execute("select id from 信件摘要 where gmail_message_id='n1'").fetchone()["id"]; d.close()
dd = db(); dd.row_factory = sqlite3.Row
identity.adjust_mail(dd, i1, S.get_profile()); dd.commit(); dd.close()
ok(mrow(i1)["重要性"] == "高" and "🌟" in mrow(i1)["判斷理由"], "你明確標成重要的人，即使是內建規則分的信也會拉到高")
S.save_profile({"name": "小明"})

# ===== 6. 上線時一次性套用 =====
d = db(); d.execute("delete from 信件摘要"); d.commit(); d.close()
x = add("noreply@104.example.com", "登入驗證碼 777", cat="需回覆", imp="高", src="AI")
S.delete_setting("builtin_mail_rules_sig")
at = AppTest.from_file(str(MAIN), default_timeout=30).run()
ok(not at.exception and mrow(x)["分類來源"] == "內建" and bool(S.get_setting("builtin_mail_rules_sig")), "啟動時把內建規則套用到舊信並記錄規則指紋")
y = add("noreply@104.example.com", "又一個驗證碼 888", cat="需回覆", imp="高", src="AI")
at2 = AppTest.from_file(str(MAIN), default_timeout=30).run()
ok(mrow(y)["分類來源"] == "AI", "規則沒變：之後的新 session 不會重複掃（要的話按信件頁的『套用規則』）")
config.MAIL_BUILTIN_RULES = config.MAIL_BUILTIN_RULES + [{"name": "測試新規則", "type": "主旨", "pattern": "完全不會命中xyz", "category": "通知", "importance": "低"}]
at3 = AppTest.from_file(str(MAIN), default_timeout=30).run()
ok(mrow(y)["分類來源"] == "內建", "規則有新增或修改 → 下次啟動重新套用到舊信（你之後改 config 也一樣生效）")
config.MAIL_BUILTIN_RULES = config.MAIL_BUILTIN_RULES[:-1]

# ===== 7. 畫面 =====
at.sidebar.radio[0].set_value("📧 信件").run()
ok(not at.exception, "信件頁載入正常（含新來源『內建』）")
print("\nFAILED:", fails or "none")
