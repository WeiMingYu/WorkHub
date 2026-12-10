import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.helpers import ROOT, MAIN, setup, seed
setup()
import config
from streamlit.testing.v1 import AppTest

seed()
fails = []
def ok(c, l):
    print(("[ok]  " if c else "[FAIL] ") + l)
    if not c: fails.append(l)
btn = lambda at, k: next(b for b in at.button if b.key == k)

at = AppTest.from_file(str(MAIN), default_timeout=30).run()
at.sidebar.radio[0].set_value("✅ 待辦").run()
rows = [b for b in at.button if b.key and b.key.startswith("todo_sel_")]
ids = [int(b.key.split("_")[-1]) for b in rows]
rows[0].click().run()
first = at.session_state["todo_selected_id"]
btn(at, "todo_btn_next").click().run(); second = at.session_state["todo_selected_id"]
btn(at, "todo_btn_prev").click().run(); third = at.session_state["todo_selected_id"]
ok(first == ids[0] and second == ids[1] and third == ids[0], "選取／下一筆／上一筆")
btn(at, "todo_btn_prev").click().run()
ok(at.session_state["todo_selected_id"] == ids[0], "已在最上面時按上一筆維持原位")
at.text_input(key="todo_f_kw").set_value("今天").run()
n = len([b for b in at.button if b.key and b.key.startswith("todo_sel_")])
ok(n == 1 and at.session_state["todo_selected_id"] is not None, "關鍵字篩選只剩 1 筆，且自動選取")
print("\nFAILED:", fails or "none")
