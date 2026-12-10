# pages/p1_today.py - 今天（首頁儀表板）
# 獨立頁面：只讀的總覽，沒有資料選取與表單，所以步驟 6～10 不適用（以註解標明）。
# v0.4 私人秘書：問候＋一句話總結＋「建議先處理」（依緊急程度排序、可一鍵前往並帶篩選）＋狀態卡
# 下面保留詳細區塊：今天行程／待處理信件／今天到期與逾期待辦／今天的記事提醒與釘選記事（v0.7）／該推進的專案

import streamlit as st

from config import (
    MAIL_ACTIONABLE_CATEGORIES, STALE_DAYS, PRIORITY_LABELS, SCAN_ROOT,
)
from database.db import query_df, query_one
from modules.timeutil import today_str, days_since
from modules.sync_log import last_success_time
from modules.ui_helpers import BTN_W, DF_W, clean, show_result, ai_status_caption
from services.calendar_sync import sync_calendar
from services.gmail_sync import sync_gmail
from services.google_auth import google_status
from services.mail_ai import summarize_pending
from services.notes import reminders_between, describe_reminder, pinned_notes
from services.scanner import scan_projects
from services.ai_secretary import generate_summary, build_context, context_hash
from services.secretary import gather, build_briefing, LEVEL_TAG
from services.settings import is_profile_set

IMPORTANCE_ICON = {"高": "🔴 高", "中": "🟡 中", "低": "⚪ 低"}
MOOD_ICON = {"urgent": "🔴", "warn": "🟡", "ok": "🟢"}


# ===== AI 秘書總結：按鈕 callback（結果存 session_state，不是每次重畫都問模型）=====
def _make_ai_summary():
    st.session_state["today_ai_summary"] = generate_summary()


# ===== 秘書：前往按鈕的 callback =====
def _go(page: str, filters: dict):
    # ⚠️ 要用 on_click callback：Radio（nav_page）已經畫出來了，
    # 只有在 callback（下一輪 rerun 之前）才能改它的值；篩選用 checkbox，預設值不衝突
    st.session_state["nav_page"] = page
    for k, v in filters.items():
        st.session_state[k] = v


# ===== 查詢 =====
def _today_events(today: str):
    # 跨日行程（例如連休）每一天都要出現：開始日 <= 今天 <= 結束日
    return query_df(
        """SELECT * FROM 行程事件
           WHERE 已取消 = 0 AND substr(開始時間,1,10) <= ? AND substr(COALESCE(結束時間, 開始時間),1,10) >= ?
           ORDER BY 全天 DESC, 開始時間""",
        (today, today),
    )


def _pending_mails():
    marks = ",".join("?" * len(MAIL_ACTIONABLE_CATEGORIES))
    return query_df(
        f"""SELECT * FROM 信件摘要 WHERE 處理狀態 = '未處理' AND AI分類 IN ({marks})
            ORDER BY CASE 重要性 WHEN '高' THEN 0 WHEN '中' THEN 1 ELSE 2 END, 收信時間 DESC""",
        tuple(MAIL_ACTIONABLE_CATEGORIES),
    )


def _due_todos(today: str):
    return query_df(
        """SELECT t.*, p.專案名稱 AS 專案名稱_顯示, p.專案代號 AS 專案代號_顯示
           FROM 待辦 t LEFT JOIN 專案主檔 p ON p.id = t.專案_id
           WHERE t.狀態 NOT IN ('完成','取消') AND t.到期日 IS NOT NULL AND t.到期日 <= ?
           ORDER BY t.到期日, t.優先順序""",
        (today,),
    )


def _active_projects():
    return query_df(
        "SELECT * FROM 專案主檔 WHERE 狀態 = '進行中' ORDER BY 優先順序, 最後異動時間 ASC"
    )


def _event_time(r) -> str:
    if r["全天"]:
        return "全天"
    s, e = clean(r["開始時間"]), clean(r["結束時間"])
    return f"{s[11:16]}–{e[11:16]}" if e and e[:10] == s[:10] else s[11:16]


def render():
    # ===== 1. 程式功能說明 =====
    st.title("🏠 今天")
    st.caption("你的私人秘書：先報告今天的狀況與建議順序，下面是詳細清單。")

    today = today_str()

    # ===== 2. 功能列（永遠顯示）=====
    c1, c2, c3, c4, c5 = st.columns(5)
    do_scan = c1.button("🔍 掃描專案", key="today_btn_scan", **BTN_W)
    do_mail = c2.button("📧 同步信件", key="today_btn_mail", **BTN_W)
    do_cal = c3.button("📅 同步日曆", key="today_btn_cal", **BTN_W)
    do_ai = c4.button("🤖 AI 摘要", key="today_btn_ai", **BTN_W)
    do_all = c5.button("⚡ 全部更新", key="today_btn_all", type="primary", **BTN_W)

    status = google_status()
    if do_scan or do_all:
        with st.spinner("掃描專案…"):
            show_result("專案掃描", scan_projects())
    if do_mail or do_all:
        with st.spinner("同步 Gmail…"):
            show_result("Gmail 同步", sync_gmail())
    if do_cal or do_all:
        with st.spinner("同步日曆…"):
            show_result("日曆同步", sync_calendar())
    if do_ai or do_all:
        with st.spinner("AI 摘要…"):
            show_result("AI 摘要", summarize_pending())
    if not status["ready"]:
        st.caption(f"ℹ️ {status['message']}")

    st.caption(ai_status_caption())      # 按「🤖 AI 摘要」之前先看到本地模型有沒有連上
    last = [f"{label}：{last_success_time(t) or '尚未同步'}"
            for label, t in (("專案", "專案掃描"), ("信件", "Gmail"), ("日曆", "日曆"), ("AI", "AI摘要"))]
    st.caption("最近成功同步　" + "　｜　".join(last))

    # ===== 3. 料號管理 =====
    # 本頁沒有料號管理，略過

    # ===== 4. 篩選列 =====
    # 本頁是固定總覽，沒有篩選條件

    # ===== 5. 資料列表（四個區塊）=====
    events = _today_events(today)
    mails = _pending_mails()
    todos = _due_todos(today)
    projects = _active_projects()
    stale = [r for _, r in projects.iterrows()
             if (days_since(clean(r["最後異動時間"])) or 0) > STALE_DAYS]

    # --- 第一次使用：秘書還不認識你 ---
    if not is_profile_set():
        with st.container(border=True):
            st.markdown("👋 **嗨，我是你的私人秘書，但我還不認識你。**")
            st.caption("先告訴我你是誰（稱呼、信箱、重要的人、作息），簡報、信件判斷和提醒才會真的為你量身調整。只要一分鐘。")
            st.button("去填個人資料", key="today_first_run", on_click=_go, args=("⚙️ 設定", {}))

    # --- 私人秘書簡報 ---
    brief = build_briefing(gather())
    with st.container(border=True):
        st.subheader(f"{MOOD_ICON[brief['mood']]} {brief['greeting']}")
        st.caption(brief["date"])
        st.write(brief["headline"])
        # --- AI 一句話總結（按了才問本地模型；沒開模型時規則版簡報照常）---
        ai = st.session_state.get("today_ai_summary")
        c_ai, c_ai_btn = st.columns([7, 1.4])
        if ai and ai["ok"]:
            c_ai.info(f"🤖 {ai['text']}")
            stale_ai = ai["hash"] != context_hash(build_context() or "")
            c_ai.caption(f"{ai['time']} 產生　引擎：{ai['engine'] or '—'}" + ("　｜　⚠️ 資料已變動，建議重新產生" if stale_ai else ""))
        elif ai:
            c_ai.warning(f"🤖 這次沒有產生總結：{ai['error']}")
        else:
            c_ai.caption("🤖 按右邊的按鈕，請 AI 看你的待辦、專案、行程與記事，說今天先做什麼（只用本地模型，資料不出電腦）")
        c_ai_btn.button("🤖 AI 總結", key="today_ai_summary_btn", on_click=_make_ai_summary, **BTN_W)
        if brief["items"]:
            st.markdown("**建議先處理**")
        for i, it in enumerate(brief["items"], start=1):
            c_tag, c_txt, c_btn = st.columns([1, 7, 1.4])
            c_tag.write(LEVEL_TAG[it["level"]])
            c_txt.write(f"{it['icon']} {it['text']}")
            if it["page"]:
                c_btn.button(it["button"], key=f"today_sec_go_{i}", on_click=_go,
                             args=(it["page"], it["filters"]), **BTN_W)

    # --- 狀態卡 ---
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("今天行程", len(events))
    m2.metric("到期／逾期待辦", len(todos), help="今天到期＋已逾期（尚未完成）")
    m3.metric("待處理信件", len(mails), help="分類為需回覆／待辦且尚未處理")
    m4.metric(f"進行中專案（{len(stale)} 個 {STALE_DAYS} 天沒動）", len(projects))

    st.divider()
    st.subheader(f"📅 今天行程　{today}")
    if events.empty:
        st.info("今天沒有行程")
    else:
        st.dataframe(
            [{"時間": _event_time(r), "標題": r["標題"], "地點": clean(r["地點"]), "日曆": clean(r["日曆名稱"])}
             for _, r in events.iterrows()],
            hide_index=True, **DF_W,
        )

    st.subheader("📧 待處理信件（需回覆／待辦）")
    if mails.empty:
        st.info("沒有待處理的信件")
    else:
        st.dataframe(
            [{"重要": IMPORTANCE_ICON.get(clean(r["重要性"]), "—"), "收信": clean(r["收信時間"])[5:16],
              "寄件者": clean(r["寄件者"]), "主旨": clean(r["主旨"]), "分類": clean(r["AI分類"]),
              "AI 摘要": clean(r["AI摘要"])}
             for _, r in mails.iterrows()],
            hide_index=True, **DF_W,
        )

    st.subheader("✅ 今天到期與逾期待辦")
    if todos.empty:
        st.info("沒有到期或逾期的待辦")
    else:
        st.dataframe(
            [{"優先": PRIORITY_LABELS.get(int(r["優先順序"]), ""),
              "到期日": r["到期日"] + ("　⚠️ 逾期" if r["到期日"] < today else "　今天"),
              "標題": r["標題"], "專案": clean(r["專案名稱_顯示"]) or clean(r["專案代號_顯示"]),
              "狀態": r["狀態"]}
             for _, r in todos.iterrows()],
            hide_index=True, **DF_W,
        )

    st.subheader("📝 今天的記事提醒與釘選記事")
    today_alarms = reminders_between(today, today)
    pins = pinned_notes()
    if today_alarms.empty and pins.empty:
        st.info("今天沒有記事提醒，也沒有釘選的記事（到「📝 記事」用一句話就能記，例如「明天 9:00 開會」）")
    if not today_alarms.empty:
        st.dataframe(
            [{"響鈴": describe_reminder(r), "記事": r["標題"], "標籤": clean(r["標籤"])}
             for _, r in today_alarms.iterrows()],
            hide_index=True, **DF_W,
        )
    if not pins.empty:
        st.caption("📌 釘選")
        st.dataframe(
            [{"標題": r["標題"], "提醒": describe_reminder(r), "標籤": clean(r["標籤"])}
             for _, r in pins.iterrows()],
            hide_index=True, **DF_W,
        )

    st.subheader("📁 該推進的專案（進行中，依優先順序）")
    if projects.empty:
        st.info("沒有「進行中」的專案。到「📁 專案」把要做的專案狀態改成進行中")
    else:
        st.dataframe(
            [{"優先": PRIORITY_LABELS.get(int(r["優先順序"]), ""),
              "專案": clean(r["專案名稱"]) or clean(r["專案代號"]),
              "完成度": f"{int(r['完成度'])}%",
              "下一步": clean(r["下一步"]),
              "最後異動": clean(r["最後異動時間"])[:10] + (
                  f"　⚠️ {days_since(clean(r['最後異動時間']))} 天沒動"
                  if (days_since(clean(r["最後異動時間"])) or 0) > STALE_DAYS else "")}
             for _, r in projects.iterrows()],
            hide_index=True, **DF_W,
        )

    # ===== 6～10. 處理選取／選取提示／分隔線／表單 =====
    # 本頁是只讀總覽，沒有資料選取與表單，不適用
