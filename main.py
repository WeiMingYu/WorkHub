# main.py - workhub 個人工作管理台（Sidebar Radio 路由版）
# 啟動：python -m streamlit run main.py      （port 8510 設定在 .streamlit/config.toml 與 config.py）

import streamlit as st

from config import PROJECT_NAME, VERSION, PROJECT_PORT, DB_PATH
from database.db_schema import init_db
from modules.ui_helpers import render_ai_status_sidebar
from pages import p1_today, p2_projects, p3_todos, p4_events, p5_mails, p6_mail_rules, p7_notify, p8_notes, p9_settings

st.set_page_config(page_title=PROJECT_NAME, page_icon="🗂️", layout="wide")

# 隱藏 Streamlit 預設多頁面導航（我們用 Sidebar Radio 自己路由）
st.markdown("""
    <style>
    [data-testid="stSidebarNavItems"]     { display: none; }
    [data-testid="stSidebarNavSeparator"] { display: none; }
    </style>
""", unsafe_allow_html=True)

# ===== 1. 資料庫初始化（IF NOT EXISTS，重複執行安全；第一次啟動自動建表）=====
if "db_ready" not in st.session_state:
    init_db()
    st.session_state["db_ready"] = True
    # 內建規則（v0.9.1）：規則有新增或修改時，把它套用到還沒處理的舊信（包含已被 AI 分過的）；規則沒變就不重做
    try:
        import hashlib
        import config
        from services.settings import get_setting, set_setting
        from services.mail_rules import apply_rules_to_existing
        sig = hashlib.md5(repr((config.MAIL_BUILTIN_RULES, config.MAIL_BUILTIN_SKIP_SUBJECT)).encode("utf-8")).hexdigest()
        if get_setting("builtin_mail_rules_sig", "") != sig:
            apply_rules_to_existing()
            set_setting("builtin_mail_rules_sig", sig)
    except Exception:
        pass

# ===== 2. 路由表 =====
PAGES = {
    "🏠 今天": p1_today.render,
    "📁 專案": p2_projects.render,
    "✅ 待辦": p3_todos.render,
    "📝 記事": p8_notes.render,
    "📅 行程": p4_events.render,
    "📧 信件": p5_mails.render,
    "📏 信件規則": p6_mail_rules.render,
    "🔔 通知": p7_notify.render,
    "⚙️ 設定": p9_settings.render,
}

# ===== 3. 側邊欄 =====
with st.sidebar:
    st.title("🗂️ workhub")
    st.caption("個人工作管理台")
    st.divider()
    page = st.radio("功能選單", options=list(PAGES.keys()), label_visibility="collapsed", key="nav_page")
    st.divider()
    render_ai_status_sidebar()          # LM Studio 連線燈號（每頁都看得到）
    st.divider()
    st.caption(f"v{VERSION}　port {PROJECT_PORT}")

# ===== 4. 顯示選到的頁面 =====
PAGES[page]()
