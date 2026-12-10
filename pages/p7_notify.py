# pages/p7_notify.py - 🔔 通知（LINE 推播的狀態、測試、預覽、紀錄）v0.5
# 獨立頁面：設定在 config.py 第 13 節（真實 token 放 config_local.py），這裡只看狀態與手動觸發。
# 沒有資料選取與表單，步驟 6～10 不適用。

import streamlit as st

import config
from database.db import query_df
from modules.ui_helpers import BTN_W, DF_W, clean
from services import notify_jobs
from services.notifiers import get_notifier
from services.secretary import gather, build_briefing


def _yn(v) -> str:
    return "✅ 開" if v else "⬜ 關"


def render():
    # ===== 1. 程式功能說明 =====
    st.title("🔔 通知（LINE 推播）")
    st.caption("自動把晨間簡報、行程快到、緊急事項推到你的 LINE。設定寫在 config.py 第 13 節；真實 token 放 config_local.py。")

    notifier, mode_text = get_notifier()

    # ===== 2. 功能列（永遠顯示）=====
    c1, c2, c3 = st.columns(3)
    do_preview = c1.button("👀 預覽晨間簡報", key="notify_btn_preview", **BTN_W)
    do_test = c2.button("📨 發送測試訊息", key="notify_btn_test", **BTN_W)
    do_run = c3.button("▶ 立即檢查並發送", key="notify_btn_run", type="primary", **BTN_W)

    if do_test:
        r = notify_jobs.send_test(notifier)
        (st.success if r["status"] != "失敗" else st.error)(
            f"測試訊息：{r['status']}" + (f"（{r['error']}）" if r["error"] else ""))
    if do_run:
        results = notify_jobs.run_once(notifier=notifier)
        if not results:
            st.info("現在沒有需要發送的訊息（都已發過，或時間未到）")
        for r in results:
            if r["status"] == "安靜時段":
                st.info(f"目前在安靜時段（{config.LINE_QUIET_START}～{config.LINE_QUIET_END}），不發送")
            else:
                (st.success if r["status"] != "失敗" else st.error)(
                    f"{r['type']}：{r['status']}" + (f"（{r['error']}）" if r["error"] else ""))
                st.code(r["text"], language=None)
    if do_preview:
        brief = build_briefing(gather())
        st.markdown("**晨間簡報預覽（實際會發送的文字）**")
        st.code(notify_jobs.build_morning_text(brief, safe=not config.LINE_INCLUDE_MAIL_SUBJECT), language=None)

    # ===== 3. 料號管理 =====
    # 本頁沒有料號管理，略過

    # ===== 4. 篩選列 =====
    # 本頁沒有篩選條件，略過

    # ===== 5. 狀態與紀錄 =====
    st.divider()
    st.subheader("目前狀態")
    real = notifier.mode == "line"
    (st.success if real else st.warning)(f"發送模式：{mode_text}")
    st.dataframe(
        [{"項目": "Channel token", "狀態": "✅ 已設定" if config.LINE_CHANNEL_TOKEN else "❌ 未設定"},
         {"項目": "User ID", "狀態": "✅ 已設定" if config.LINE_USER_ID else "❌ 未設定"},
         {"項目": "晨間簡報", "狀態": f"{_yn(config.LINE_MORNING_ENABLED)}（{config.LINE_MORNING_TIME} 之後第一次執行時發）"},
         {"項目": "行程提醒", "狀態": f"{_yn(config.LINE_EVENT_ENABLED)}（開始前 {config.LINE_EVENT_REMIND_MIN} 分鐘）"},
         {"項目": "緊急事項", "狀態": _yn(config.LINE_URGENT_ENABLED)},
         {"項目": "記事提醒（小鬧鐘）", "狀態": f"{_yn(config.NOTE_REMIND_ENABLED)}（{'不受' if config.NOTE_IGNORE_QUIET else '受'}安靜時段限制；標題{'會' if config.NOTE_TITLE_IN_LINE else '不會'}送進 LINE）"},
         {"項目": "安靜時段", "狀態": f"{config.LINE_QUIET_START}～{config.LINE_QUIET_END}（晨間簡報、行程、緊急事項不發送）"},
         {"項目": "信件主旨送進 LINE", "狀態": "⚠️ 會" if config.LINE_INCLUDE_MAIL_SUBJECT else "✅ 不會（只說封數）"}],
        hide_index=True, **DF_W,
    )
    st.caption("自動排程：Windows 工作排程器每 10～15 分鐘執行 `python notify_run.py --sync`，或開著 `python notify_run.py --loop`。")

    st.subheader("最近的通知紀錄")
    log = query_df("SELECT * FROM 通知紀錄 ORDER BY id DESC LIMIT 30")
    if log.empty:
        st.info("還沒有通知紀錄")
    else:
        st.dataframe(
            [{"時間": clean(r["發送時間"])[5:16], "類型": r["類型"], "狀態": r["狀態"], "管道": r["管道"],
              "內容": clean(r["內容"]).replace("\n", " ｜ ")[:80], "錯誤": clean(r["錯誤訊息"])}
             for _, r in log.iterrows()],
            hide_index=True, **DF_W,
        )

    # ===== 6～10. 處理選取／選取提示／分隔線／表單 =====
    # 本頁沒有資料選取與表單，不適用
