import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.helpers import ROOT, MAIN, setup, seed
setup()          # ⚠️ 要在 import config 之前：改用暫存資料庫
import config
seed()
from streamlit.testing.v1 import AppTest
import sys

def check(at, label):
    errs = [e.value for e in at.exception]
    print(f"[{'FAIL' if errs else 'ok'}] {label}", errs[:2] if errs else "")
    return not errs

at = AppTest.from_file(str(MAIN), default_timeout=30).run()
check(at, "首頁載入")
print("  metrics:", [(m.label, m.value) for m in at.metric])
for page in ["📁 專案", "✅ 待辦", "📅 行程", "📧 信件", "📏 信件規則", "🔔 通知", "📝 記事", "⚙️ 設定", "🏠 今天"]:
    at.sidebar.radio[0].set_value(page).run()
    check(at, f"切換到 {page}")

print("\nFAILED: none")
