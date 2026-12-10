# CLAUDE.md — workhub 個人工作管理台

> 新視窗開啟時給 Claude 看的完整技術說明。最後更新：2026-11-26 v0.9.2（文件於 2026-12-11 更新實測狀態：真實 Gmail／日曆／LM Studio 已實測、已 push GitHub 且 CI 通過）

## 一、專案基本資訊

| 項目 | 內容 |
|------|------|
| 專案名稱 | workhub 個人工作管理台 |
| 目的 | 一個畫面掌握：今天行程、待處理信件、到期待辦、該推進的專案；隨手記事與小鬧鐘（v0.7） |
| 進入點 | `main.py`（Streamlit，Sidebar Radio 路由） |
| Port | 8510 |
| 資料庫 | `database/workhub.db`（SQLite，WAL；8 張表） |
| 路徑 | `<專案資料夾>` |
| Python | `python -m streamlit run main.py` |
| 外部服務 | Gmail API（只讀）、Google Calendar API（只讀）、本地模型（信件摘要；LM Studio／Ollama 等可多選）、LINE Push API（v0.5 個人專用 Bot 推播） |

## 二、目前完成度

| 功能模組 | 狀態 | 備註 |
|----------|------|------|
| 資料庫 8 張表 | ✅ | 5 點修正＋v0.3「信件規則」＋v0.5「通知紀錄」＋v0.7「記事」，舊 DB 啟動時自動補欄位／補表（已驗證 v0.6 舊庫升級） |
| 🧩 信件內建規則（v0.9.1） | ✅ | 驗證碼、noreply／notifications 寄件者、社群／求職平台網域，先用規則直接分成「通知」（驗證碼＝低、noreply＝中、平台動態＝低），不讓 7B 模型猜；帳號安全字眼（安全性警示、新增授權、密碼變更、OAuth…）不套用、交給 AI；優先序 手動 > 規則 > **內建** > Gmail 標籤 > AI；設定在 `config.MAIL_BUILTIN_RULES`／`MAIL_BUILTIN_SKIP_SUBJECT`；啟動時一次性套用到舊信（設定鍵 `builtin_mail_rules_sig`＝規則指紋，規則有改才重新套用）；來源在信件頁顯示 🧩 內建 |
| 🧑 秘書認識你（v0.9） | ✅ | `services/identity.py`：①我的信箱＋信件 To／Cc → 判斷「直接寄給我」或「只是副本」（副本的『高』降成『中』，不是 VIP 才降）②重要的人（完整信箱／@網域／名稱片段）→ 重要性至少『高』，理由標 🌟 ③作息（工作日＋上下班）→ 非工作日不推晨間簡報與緊急事項、下班後不推緊急事項（行程／記事提醒不受影響）④工作習慣與判斷原則 → 給本地模型當背景 ⑤資料空白時今天頁顯示第一次使用引導。**手動分類與規則命中的信一律不動**；儲存個人資料會立刻套用到未處理的信；Gmail 同步新增 To／Cc（舊信沒有，角色視為未知）；**尚未接真 Gmail 驗證 To／Cc** |
| 👤 個人資料設定 | ✅ | v0.8.2：設定頁新增稱呼／職稱／工作背景／寫信語氣／信件簽名檔，存資料表「設定」鍵 `profile`；問候語用設定頁稱呼（退回 config `OWNER_NAME`）；稱呼／職稱／背景／語氣只在「AI 總結只用本地模型」時給本地模型；簽名檔不給 AI（留給之後的信件回覆草稿）；還原預設不清個人資料 |
| ⚙️ 設定頁 | ✅ | v0.8.0：側邊欄「⚙️ 設定」；畫面上改本地模型引擎（啟用／順序／類型／網址／模型／新增／移除）、測試連線（用未儲存的值）、AI 總結只用本地的開關、還原預設；存 SQLite「設定」表，優先於 config_local 與 config；機密（LINE token、API key）只顯示已設定／未設定，不在畫面存。2026-12-11：設定頁新增「開發資料夾位置」（掃描路徑，鍵 `scan_root`），留空＝用 config 的 `SCAN_ROOT`，填不存在的路徑會擋下；掃描（`scan_projects()` 不帶參數時）與專案頁顯示都改用目前生效的路徑 |
| AI 秘書一句話總結 | ✅ | v0.7.3：今天頁「🤖 AI 總結」按鈕，`services/ai_secretary.py` 整理待辦／專案／行程／記事（含記事內容，每則截 200 字）給本地模型，回 ≤3 句今天先做什麼；預設只用本地模型（`AI_SUMMARY_LOCAL_ONLY`，`call_ai(allow_cloud=False)`）；結果存 `today_ai_summary`，資料變動會提示重新產生；模型不開頁面照常；2026-12-10 已接真 LM Studio（qwen2.5-7b-instruct），今天頁 AI 總結可正常產生 |
| 本地模型連線狀態＋多引擎 | ✅ | v0.7.2：`AI_PROVIDERS` 可同時設定 LM Studio／Ollama／llama.cpp／vLLM／Jan 等，使用者只改 config（`AI_PROVIDER_OVERRIDES`／`AI_PROVIDER_ORDER`）；側邊欄整體燈號＋展開各引擎狀態；v0.7.1：側邊欄燈號（🟢已連線／🟡模型不對／🔴未連線）＋「重新偵測」鈕；今天頁與信件頁 AI 按鈕旁一行說明；連不上時說明實際會改用 Claude API 或只靠規則；2026-12-10 已接真 LM Studio 實測：已連線 qwen2.5-7b-instruct（公開版使用者需在 config_local.py 填自己的引擎網址與模型名稱，見 config_local.py.example） |
| 記事＋提醒（小鬧鐘） | ✅ | v0.7：記事頁（快速記一句話自動解析時間、釘選、標籤、搜尋、貪睡、完成、轉待辦）；提醒＝記事的提醒時間欄位，支援每天／平日／每週／每月；時間到推 LINE；行程頁與今天頁顯示；**真實 LINE 推播未測** |
| 專案掃描 | ✅ | 已用假目錄樹測試；2026-12-10 已在真實環境同步專案（今天頁顯示真實專案與最後異動時間） |
| 待辦 CRUD | ✅ | 標準 10 步驟範本 |
| 專案頁 | ✅ | 掃描＋手動維護 |
| 行程頁 | ✅ | Google 行程只讀，手動行程可編輯 |
| 信件頁 | ✅ | 轉待辦／封存／略過／編輯／重分析／➕規則；v0.3 加 KPI 計量卡＋三張圖 |
| 可公開上傳 GitHub | ✅ | v0.6：config 去個人化（個人值放 config_local.py）、README 雙語、MIT、CONTRIBUTING、CI、tests/、`tools/export_public.py` 匯出＋洩漏掃描；2026-12-11 已 push 至 GitHub（WeiMingYu/WorkHub），CI 工作流程在 GitHub 上跑過且通過（tests，Python 3.11／3.12） |
| 自動化測試 | ✅ | `tests/` 15 個檢查腳本、480 項檢查（v0.7 新增 130 項：記事服務／推播整合／記事頁；v0.7.1 新增 18 項：LM Studio 狀態；v0.7.2 多引擎再加 20 項；v0.7.3 AI 總結 21 項；v0.8.0 設定頁 32 項；v0.8.2 個人資料 15 項；v0.9 秘書認識你 57 項；v0.9.1 內建規則 38 項，含 v0.9.2 面試／帳單／付款結果），暫存資料庫＋假服務，不碰真實資料與網路 |
| LINE 推播（晨間簡報／行程提醒／緊急事項） | ✅ | v0.5：假 HTTP 測試通過（去重、安靜時段、隱私、失敗重試上限）；**真實 LINE 未測**，預設為模擬模式 |
| 通知頁 | ✅ | v0.5：狀態、預覽、測試、立即發送、紀錄 |
| 信件規則頁 | ✅ | v0.3 新增：網域／寄件者／主旨關鍵字 → 分類＋重要性＋自動處理 |
| 信件分析品質 | ✅ | v0.3：規則 > Gmail 標籤 > AI；Prompt 加定義與範例；顯示判斷依據；2026-12-10 已接真 LM Studio（qwen2.5-7b-instruct），信件 AI 摘要可正常產生 |
| 首頁「今天」＝私人秘書 | ✅ | v0.4：問候＋一句話總結＋「建議先處理」（依緊急度排序、可一鍵前往並帶篩選）＋狀態卡＋四個詳細區塊＋全部更新 |
| AI 摘要（LM Studio） | ✅ | 已用假 AI 測試解析；2026-12-10 已接真 LM Studio（qwen2.5-7b-instruct）實測 |
| Gmail 同步 | ✅ | 已用假 service 測試；2026-12-10 已用真實 Google 帳號測試，同步成功 |
| 日曆同步 | ✅ | 同上，2026-12-10 已用真實 Google 帳號測試，同步成功 |
| Google OAuth 授權流程 | ✅ | 2026-12-10 已用真實 Google 帳號完成授權並同步成功；公開版使用者需自行放自己的 credentials.json 到 secrets/（見 secrets/README.txt）才能授權連線，憑證不上版控 |
| 寄信／改行程（寫入權限） | ❌ | 刻意不做，第一版只讀 |
| 待辦 ↔ 專案多對多 | ❌ | 刻意不做（需求蔓延控制） |

## 三、專案結構

```
workhub/
├── main.py                  ✅ Sidebar Radio 路由、啟動時自動建表
├── config.py                ✅ 所有設定常數（第 13 節 LINE、第 14 節記事提醒；最後自動讀 config_local.py）
├── config_local.py.example  ✅ 本機覆蓋範本（複製成 config_local.py，已被 .gitignore 排除）
├── config_local.py          （你自己的個人值：稱呼、掃描路徑、LINE token；不上版控）
├── README.md / LICENSE / CONTRIBUTING.md   ✅ v0.6 雙語 README、MIT、擴充指南
├── requirements-dev.txt     ✅ pytest
├── .github/workflows/ci.yml ✅ v0.6 GitHub Actions（pytest；2026-12-11 已在 GitHub 上跑過且通過）
├── tests/                   ✅ check_*.py（15 個，v0.7 新增 notes／notes_notify／notes_page，v0.7.1 新增 ai_status）、helpers.py、run_all.py、test_suite.py（pytest 入口）
├── tools/export_public.py   ✅ v0.6 匯出乾淨副本＋洩漏掃描
├── tools/export_replacements.txt／personal_terms.txt  （你自己的清理規則與個人字串；不上版控、不匯出）
├── notify_run.py            ✅ v0.5 推播執行腳本（--dry-run/--test/--preview/--sync/--loop）
├── requirements.txt         ✅
├── .gitignore               ✅ 排除 *.db、secrets/
├── .streamlit/config.toml   ✅ port 8510、關閉預設多頁導航
├── secrets/                 ← credentials.json / token.json（不上版控）
├── database/
│   ├── db.py                ✅ get_conn / query_df / query_one / execute
│   └── db_schema.py         ✅ 8 張表；_ensure_columns 自動遷移；--reset 重建
├── modules/
│   ├── common.py            ✅ 共用 import
│   ├── ai_engine.py         ✅ 多本地引擎（openai／ollama 兩種協定）依序嘗試 → Claude API
│   ├── timeutil.py          ✅ 本地時間轉換（Asia/Taipei）
│   ├── sync_log.py          ✅ 同步紀錄讀寫
│   ├── ui_helpers.py        ✅ 選取列表、上下筆、專案下拉、版本相容寬度參數、bar_chart
│   └── chart_colors.py      ✅ v0.3 圖表固定色（分類固定色、深淺色主題）
├── services/
│   ├── scanner.py           ✅ 專案掃描
│   ├── google_auth.py       ✅ OAuth（Gmail＋日曆共用 token）
│   ├── gmail_sync.py        ✅ 信件同步
│   ├── calendar_sync.py     ✅ 日曆同步
│   ├── mail_ai.py           ✅ 信件分析流程（規則→Gmail標籤→AI）、重分析
│   ├── mail_rules.py        ✅ v0.3 規則比對／套用／命中數
│   ├── mail_stats.py        ✅ v0.3 KPI／分佈／每日趨勢
│   ├── secretary.py         ✅ v0.4 私人秘書：gather() 彙整狀態、build_briefing() 產生建議
│   ├── notifiers.py         ✅ v0.5 通知管道：LineNotifier／DryRunNotifier／get_notifier（可擴充）
│   ├── notify_jobs.py       ✅ v0.5 決定該推什麼：run_once()／send_test()；v0.7 加記事提醒
│   ├── notes.py             ✅ v0.7 記事＋提醒：CRUD、重複規則、貪睡、完成、過期、快速輸入解析 parse_quick()
│   └── actions.py           ✅ 信件／行程轉待辦、待辦狀態變更
└── pages/                   ← 每頁一個 render()
    ├── p1_today.py          ✅ 今天（v0.4 秘書儀表板）
    ├── p2_projects.py       ✅ 專案
    ├── p3_todos.py          ✅ 待辦（標準 CRUD 範本）
    ├── p4_events.py         ✅ 行程
    ├── p5_mails.py          ✅ 信件（v0.3：計量表＋分析＋規則入口）
    ├── p6_mail_rules.py     ✅ 信件規則（v0.3，標準 CRUD）
    ├── p7_notify.py         ✅ 通知（v0.5）
    └── p8_notes.py          ✅ 記事（v0.7；步驟 3 放「快速記」）
```

## 四、AI 引擎設定

| 項目 | 設定 |
|------|------|
| 引擎順序 | `config.AI_PROVIDERS` 已啟用的本地引擎（依序，前一個連不上／回空字串換下一個）→ Claude API（需 `ANTHROPIC_API_KEY`）→ 回傳 `[ERR]` |
| 預設 | 只啟用 LM Studio（`http://localhost:1234/v1`）；Ollama（11434）、llama.cpp（8080）、vLLM（8000）、Jan（1337）、KoboldCpp（5001）、text-generation-webui（5000）、GPT4All（4891）已列好但停用 |
| 使用者怎麼調 | `config_local.py` 寫 `AI_PROVIDER_OVERRIDES`（改 enabled／model／base_url，或新增引擎）與 `AI_PROVIDER_ORDER`，不用改程式 |
| 模型 | `qwen2.5-7b-instruct`（Q4_K_M） |
| 溫度 | 信件摘要用 0.2（要穩定），其他預設 0.7 |
| ⚠️ 注意 | Qwen3.5 是 thinking model，會回空字串，不要用；空字串會自動 fallback |
| 只送 AI | 寄件者、主旨、片段（snippet）、Gmail 標籤，不送全文；不放任何個人背景進 Prompt |
| 信件分類來源優先序 | 手動 > 規則 > Gmail標籤 > AI；高的不會被低的覆蓋（`SOURCE_RANK`） |
| AI 回覆 | `{summary, category, importance, reason}`；reason＝判斷依據，顯示在詳情 |

## 五、技術架構

```
 Gmail API ──(readonly)──► gmail_sync ──► 信件摘要 ──► mail_ai：①規則 ②Gmail標籤 ③本地模型 ──► 分類/重要性/摘要/判斷理由
                                              ▲ 信件規則（mail_rules）     └──► mail_stats ──► 信件頁計量表
 Calendar API ─(readonly)─► calendar_sync ─► 行程事件
 <SCAN_ROOT> ─────────────────► scanner ──────► 專案主檔（只更新自動欄位）
                                              │
        信件 ──轉待辦──► 待辦 ◄──轉待辦── 行程  │
                          │                    │
                          └──── 專案_id ───────┘
 所有頁面 ◄── database/db.py ◄── workhub.db        每次同步 ──► 同步紀錄
```

## 六、各模組說明

| 模組 | 職責 |
|------|------|
| `services/scanner.py` | `find_projects()` 找資料夾（有 CLAUDE.md/.git/main.py/app.py/config.py 才算，找到不再往下鑽）；`parse_claude_md()` 取名稱/完成度/port；`scan_projects()` 寫入。只更新自動欄位 |
| `services/gmail_sync.py` | `sync_gmail()` 抓收件匣最近 N 天，已存在的 id 不重抓；`message_to_row()` 解碼標頭、轉本地時間 |
| `services/calendar_sync.py` | `sync_calendar()` 抓 [-7天,+60天]；`showDeleted=True` 以標記「已取消」；`upsert_event()` 不動 專案_id |
| `services/mail_ai.py` | `summarize_pending()` 兩段式：先對所有未分析信跑規則／Gmail 標籤（不耗 AI 額度），再對剩下的呼叫 AI（上限 `MAIL_AI_BATCH_LIMIT`），回傳 processed/updated/by_rule/by_ai/left/error/detail；`reanalyze(id)` 單封重跑；`parse_ai_reply()` 容錯解析並校正分類值，含 reason |
| `services/mail_rules.py` | `rule_matches()` 寄件者 > 網域（含子網域）> 主旨關鍵字；`classify_without_ai()`；`write_classification()` 依 `SOURCE_RANK` 決定能否覆蓋；`apply_rules_to_existing()` 只動「未處理」信；`count_matches()` 預覽命中數 |
| `services/mail_stats.py` | `kpi()` 5 項指標、`distribution(only_pending)` 分類×重要性、`daily_trend(days)` 每日收信 DataFrame |
| `services/secretary.py` | `gather()` 查今天行程／逾期與今天與本週待辦／高重要信件／停滯專案／同步新鮮度；`build_briefing()` 純函數，產生問候、總結與建議事項（緊急🔴＞注意🟡＞順手🟢，最多 `SECRETARY_MAX_ITEMS` 項）。全規則式，不呼叫 AI |
| `services/notifiers.py` | 介面：`send(text) -> (ok, error)`。`LineNotifier`（Push API、截斷、401/403/429 提示）、`DryRunNotifier`（不連網）；`get_notifier()` 需 ENABLED＋非 DRY_RUN＋token＋userId 才回真實管道，否則模擬 |
| `services/notes.py` | 記事＋提醒（v0.7）。提醒＝記事的欄位（提醒時間／重複／提醒狀態／貪睡到／每月日），不另做鬧鐘表。`parse_quick()` 規則式解析一句話（明天9:00／30分鐘後／每週一10點／下週三下午3點／每月5號／中文數字）→ 標題＋時間＋重複；`next_occurrence()` 算下一次（每月用「每月日」避免 31→28→28 漂移）；`due_reminders()`／`expire_missed()`（超過 `NOTE_MISSED_HOURS` 不補送）／`mark_rung()`（送出後才推進：一次性→已響，重複→推到下一次，貪睡響過只清貪睡）／`snooze()`（沒設提醒的記事貪睡＝N 分鐘後提醒我）／`complete_reminder()`／`reminder_overview()`（秘書用）／`reminders_between()`（行程頁用） |
| `services/notify_jobs.py` | `run_once()`：晨間簡報（到 `LINE_MORNING_TIME` 後當天一次，並標記簡報已含的緊急事項）／行程提醒（開始前 N 分鐘、每場一次）／緊急事項（同事一天一次，晨間簡報前先 hold）；安靜時段、`通知紀錄` 去重、失敗重試上限。v0.7：先處理記事提醒（`_note_reminders()`，同時到期合併一則、送出成功才 `mark_rung`、已送出但沒推進會補推進不重送、模擬不吃提醒；`NOTE_IGNORE_QUIET=True` 時安靜時段照響）；緊急事項過濾掉 ⏰ 圖示避免重複推。`send_test()` |
| `modules/chart_colors.py` | 分類固定色（需回覆藍／待辦橘／通知水藍／廣告黃／其他洋紅／未分析灰）、`is_dark()` 偵測主題 |
| `services/actions.py` | `mail_to_todo()`／`event_to_todo()`／`note_to_todo()` 防重複（記事轉待辦：到期日＝原提醒日期，貪睡不算）；`set_todo_status()` 自動寫/清完成時間 |
| `modules/ai_engine.py` | `call_ai()` 多引擎依序嘗試（連不上的引擎 `AI_OFFLINE_RETRY_SEC` 秒內不重試）、`last_engine()`；`get_providers()` 合併 OVERRIDES／ORDER；`provider_status(p)`／`ai_status(get=None)` 回傳各引擎與整體燈號（模型比對不分大小寫、允許帶路徑；沒回報清單當可用；model 留空＝自動用第一個） |
| `modules/ui_helpers.py` | `get_ai_status()`（`LM_STATUS_REFRESH_SEC` 秒內沿用上次結果）／`render_ai_status_sidebar()`／`ai_status_caption()`；`render_list()` 逐列選取（○/✅）、單筆自動選取；`apply_nav()` 上下筆；`BTN_W`/`DF_W` 相容新舊 Streamlit |
| `modules/timeutil.py` | 一切時間轉本地：`to_local_minute`、`epoch_ms_to_local`、`date_only_to_range` |

## 七、專案特定章節：設計原則、v0.2 修正與 v0.3 信件分析

**五條設計原則**
1. 掃描欄位與手動欄位分開：掃描絕不覆蓋 分類／歸屬／狀態／下一步／優先順序／備註；專案名稱只有「空的或等於代號」時才被掃描更新
2. Google 資料以 ID 去重：`gmail_message_id`、`google_event_id` UNIQUE
3. 信件不存全文
4. 先只讀：Gmail、日曆 readonly，不寄信、不改行程
5. 關聯簡化：待辦／行程／信件各帶一個 `專案_id`，一筆只掛一個專案

**v0.1 → v0.2 的 5 點修正**
1. 優先順序全站統一 INTEGER（1 高 / 2 中 / 3 低），待辦原本是 TEXT
2. 專案狀態預設「未分類」，並列入合法選項
3. 行程事件新增「已取消」，Google 取消／刪除的行程不會變幽靈行程
4. 時間一律存本地時間（Asia/Taipei）
5. 信件摘要新增「轉待辦_id」

**v0.3 信件分析設計**
1. 規則先行：自訂規則命中就直接分類，不問 AI；Gmail 已貼「促銷／社交」標籤也直接採用——便宜又準，AI 只處理剩下的
2. 來源保護：每封信記錄 `分類來源`（手動／規則／Gmail標籤／AI），你手動改過的不會被規則或 AI 覆蓋
3. 規則動作「略過／封存」只作用在「未處理」的信，不會翻動你已經處理過的
4. 計量表只用資料庫現有欄位；「平均處理天數」因為沒記處理時間，改成「最久未回／未辦」
5. 圖表配色：分類固定色（不隨篩選變動）；淺色主題有對比 WARN，用數字標示＋「資料表」展開補償

**v0.4 私人秘書設計**
1. 今天頁是「行動優先序」不是分析：一句話總結＋依緊急度排序的建議，數字卡其次
2. 全規則計算、不靠 AI：穩定、免費、打開就快；稱呼 `OWNER_NAME` 只顯示在畫面，不送進任何 Prompt
3. 「前往」按鈕用 `on_click` callback 改 `nav_page` 並預設篩選（只用 checkbox 型篩選，避免 default 與 session_state 衝突）
4. 緊急＝逾期待辦、高重要信件、`SECRETARY_SOON_MINUTES` 內的行程；注意＝今天到期、信件放過久、專案停滯；順手＝其餘
5. 專案掃描不列入「同步過久」提醒（掃描本來就不用天天跑）

**v0.5 LINE 推播設計**
1. 只推不收：不需要 webhook／tunnel／EC2；用個人專用 Bot（建議自己另建的 Bot），不要共用對外的 Bot
2. 設定集中在 `config.py` 第 13 節並加註解；真實 token 放 `config_local.py`（不上版控）或環境變數，優先序 config_local > 環境變數 > config.py 直接填
3. 預設安全：`LINE_ENABLED=False`、`LINE_DRY_RUN=True` → 只預覽；缺 token／userId 也退回模擬，不會誤送
4. 隱私：預設只說「有 N 封高重要信件」，信件主旨不送進 LINE（`LINE_INCLUDE_MAIL_SUBJECT`）；Prompt 與 AI 不涉及
5. 防吵：安靜時段、一件事一天一次、失敗同一則當天最多重試 `LINE_MAX_FAILS_PER_KEY` 次
6. 模擬不佔「已送出」：先 dry-run 確認內容，切真實模式當天仍會正常發
7. 通知管道抽象：之後接 Telegram／Email 只要新增一個類別實作 `send()`

**v0.6 公開上傳設計**
1. 原專案資料夾是「私人工作區」（含 SESSION.md、config_local.py、tools 的個人規則檔）；**公開用 `python tools/export_public.py` 匯出乾淨副本**，在副本裡 `git init`，不要在原資料夾直接公開
2. 匯出時排除：資料庫、credentials／token、config_local.py、SESSION.md、__pycache__、.git、zip、個人規則檔；CLAUDE.md／VARIABLES.md 依 `export_replacements.txt` 清掉個人路徑與稱呼
3. 洩漏掃描：內建 LINE userId、長 token、Bearer、Google／Anthropic 金鑰、私鑰、非範例網域的電子郵件；另依 `personal_terms.txt` 掃個人字串；有命中就非 0 結束，通過才算可公開
4. config 預設中性：`SCAN_ROOT` 預設 `~/projects`、`OWNER_NAME` 空白（問候只說「早安」）；個人值寫在 `config_local.py`
5. 測試只用暫存資料庫（環境變數 `WORKHUB_DB_PATH`）、假目錄樹、假 Google／LINE；測試用的信箱一律 `example.com`
6. LICENSE 的著作權人欄位，公開前請自行確認是否要改

**頁面權限矩陣**

| 資料 | 新增 | 編輯 | 刪除 |
|------|------|------|------|
| 專案（掃描來的） | — | 只能改手動欄位 | 可（但下次掃描會加回來，建議改「封存」） |
| 專案（手動） | ✅ | ✅ | ✅ |
| 待辦 | ✅ | ✅ | ✅ |
| 行程（Google） | — | 只能改專案掛載 | ❌（刪了下次同步又回來） |
| 行程（手動） | ✅ | ✅ | ✅ |
| 信件 | — | 分類／重要性／狀態／專案（編輯後分類來源＝手動） | ❌（留著 id 才不會被重抓；用封存／略過） |
| 信件規則 | ✅ | ✅（含啟用／停用） | ✅（已分類的信保留結果） |

## 八、每次啟動流程

1. `cd <專案資料夾>`
2. 第一次：`pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple`
3. 第一次要 Gmail／日曆：把 `credentials.json` 放進 `secrets\`（取得方式見 `secrets\README.txt`）
4. 要用 AI 摘要：開 LM Studio（載入 Qwen2.5-7B-Instruct、啟動 Local Server，port 1234）；用 Ollama 等其他工具就在 config_local.py 設 `AI_PROVIDER_OVERRIDES` 啟用
5. 啟動：`python -m streamlit run main.py`（網址 http://localhost:8510）
6. 資料庫第一次啟動會自動建立；要重建：`python database\db_schema.py --reset`（會清空，先備份）
7. 首頁按「⚡ 全部更新」＝掃描專案＋同步信件＋同步日曆＋AI 摘要

## 九、踩坑記錄

| 問題 | 解法 |
|------|------|
| Streamlit 會自動把 `pages/` 資料夾當多頁面導航 | `.streamlit/config.toml` 設 `showSidebarNavigation=false`，main.py 再用 CSS 隱藏；頁面用 `render()` 函數不是獨立腳本 |
| `use_container_width` 新版已棄用，舊版又沒有 `width` 參數 | `ui_helpers.BTN_W/DF_W` 用 `inspect.signature` 自動偵測 |
| 單筆自動選取後，功能列按鈕還是灰的（慢一拍） | 功能列比列表先畫；選取狀態有變就 `st.rerun()` 一次（`render_list` 內處理） |
| 標記完成後那筆消失、選取被清掉 | 預設篩選只看待辦／進行中，屬預期行為；要看完成的把狀態篩選加上「完成」 |
| `st.button` 的回傳值 rerun 後消失，表單會一閃而過 | 用 `session_state` 的 `*_form_mode` 記住目前是新增／編輯／刪除 |
| 表單欄位切換筆數後還是舊值 | widget key 帶上 `mode_id`（例如 `todo_title_edit_12`） |
| Google 回傳 UTC / 帶時區時間 | 一律經 `timeutil` 轉 Asia/Taipei 再存 |
| Windows 沒有 IANA 時區資料 | 裝 `tzdata`；`timeutil` 失敗時退回固定 +8（台灣無日光節約） |
| 取消的 Google 事件常常沒有 `start` | `event_to_row()` 偵測 `status=cancelled` 只更新旗標；本機沒有的取消事件略過 |
| `events.list` 預設不回傳已刪除事件 | 加 `showDeleted=True`、`singleEvents=True` |
| 全天事件的 `end.date` 是「不含」當天 | `date_only_to_range()` 把結束日減一天 |
| Gmail 標頭可能是 `=?UTF-8?B?...?=` 編碼 | `decode_mime_header()` 用 `email.header` 解碼 |
| 同一個 Google 事件被邀請進多個日曆時 id 相同 | `google_event_id` UNIQUE 下只會留一筆（第一版接受，需要時再改成 (日曆, 事件id) 複合唯一） |
| Qwen3.5 thinking model 回空字串 | 用 Qwen2.5-7B；`call_ai` 空字串自動 fallback |
| 本地小模型 JSON 前後亂加說明／```json 圍欄 | `parse_ai_reply()` 用正則抓第一個 `{...}`，並把分類校正到合法值 |
| Windows 檔案 UTF-8 BOM | 讀檔一律 `encoding='utf-8-sig'` |
| subprocess 中文亂碼 | `subprocess.run(..., encoding='utf-8')` |
| 改權限後授權失敗 | 刪掉 `secrets/token.json` 重新授權 |
| `sqlite3.OperationalError: database is locked`（首頁按同步時） | 原因 1：同步／掃描在等網路、掃硬碟時握著寫入交易 → 改成「先抓完再一次短交易寫入」。原因 2：DB Browser for SQLite 有未按「Write Changes」的修改、或另一個瀏覽器分頁正在同步 → `DB_TIMEOUT=30` 讓寫入等待而不是 5 秒就失敗。用 DB Browser 看資料時記得關掉或 Write／Revert Changes |
| `PRAGMA journal_mode=WAL` 在別人正在寫入時立刻失敗 | WAL 在 `init_db` 建庫時就設定（寫進檔案、一直有效）；`get_conn()` 的 PRAGMA 失敗就略過 |
| 舊資料庫沒有 v0.3 新欄位（分類來源／判斷理由／規則_id） | `db_schema._ensure_columns()` 用 `PRAGMA table_info` ＋ `ALTER TABLE ADD COLUMN` 冪等遷移；啟動時 `init_db()` 自動跑，不用重建 DB |
| 小模型把 LinkedIn 通知判成「需回覆」、廣告判成重要 | 規則先行（網域規則一次蓋掉整批）＋ Gmail 標籤分類＋ Prompt 加分類定義與範例；每封信顯示判斷理由方便你抓錯再建規則 |
| `st.bar_chart` 的 `color` 參數與排序在不同 Streamlit 版本行為不同 | `ui_helpers.bar_chart()` 先試 `sort=False`，TypeError 退回；顏色用 `chart_colors` 固定色清單 |
| 淺色主題的配色與白底對比不足（驗證 WARN） | 圖上一律顯示數字，並提供「資料表」展開；不依賴顏色單獨傳達意義 |
| 秘書「前往」按鈕想跳頁並帶篩選，直接改 `nav_page` 報錯（Radio 已畫出） | 用 `st.button(on_click=callback)`，callback 在下一輪 rerun 前執行，可改 `nav_page` 與篩選 key；帶 `default=` 的 multiselect 不要預設值（會跳 Streamlit 警告），只預設 checkbox |
| 想把真實 token 放 config.py 又要上傳 GitHub | `config.py` 最後 `from config_local import *`（try/except ImportError）；真實值放 `config_local.py`（.gitignore 排除）；附 `config_local.py.example` |
| 推播重複發送（簡報後又發一次緊急事項） | 發簡報時把簡報已含的緊急事項 key 標記為已送出（同一輪也排除）；簡報前的緊急事項先 hold |
| 模擬模式如果也寫「已送出」，之後切真實模式當天不會發 | 去重只看「已送出」；模擬寫「模擬」 |
| `.gitignore` 寫 `secrets/` 會連 `secrets/README.txt` 一起忽略（README 有引用它） | 改成 `secrets/*` ＋ `!secrets/README.txt`；匯出後放假的 credentials／token 驗證只有 README 被追蹤 |
| 掃描規則誤殺或漏掃（大小寫、`A@Example.com`） | 電子郵件掃描規則加 `(?i)`，範例網域允許任何子網域（`*.example.com`） |
| 新通知管道（mode 不是 line）緊急事項會重複發 | `notify_jobs` 用 `mode != "dry"` 判斷，不寫死 `line`；加第三方管道測試 |
| 測試用 reload(config) 驗證 config_local 不準（模組快取） | 改用全新子程序驗證；測試會暫時收起你自己的 config_local.py，結束一定放回 |
| shell 串 `&&` 失敗後 `;` 後面的指令還是在原資料夾執行（誤建 .git） | 匯出／測試指令用 `set -e` 或分開執行，絕不在原專案資料夾 `git init` |
| 重複提醒推進後，每月 31 號會漂移成 28 | 另存 `每月日`（原定幾號），`next_occurrence()` 以它為準，小月取月底、下個月回到原定日 |
| 貪睡響完又把重複提醒的「下一次」多推一次 | `mark_rung()`：有貪睡就只清貪睡，不推進；正常響才推進 |
| 記事轉待辦的到期日取到貪睡時間 | 到期日用原提醒時間，貪睡只是暫時的 |
| 測試記事推播時被同一輪的晨間簡報干擾訊息數 | 測試用 `note_msgs()` 只看「⏰ 記事提醒」開頭的訊息 |
| 記事提醒被當成緊急事項又推一次 | `run_once` 的緊急事項過濾掉 ⏰ 圖示（和 📅 行程一樣有自己的提醒機制） |
| thinking 模型回空字串 | `call_ai` 自動換下一個引擎；仍建議用 Qwen2.5 這類非 thinking 模型 |
| 7B 模型把平台信判成需回覆（驗證碼被當緊急） | 內建規則先分類（`MAIL_BUILTIN_RULES`），提示詞再好 7B 也會漏；規則能做的不要交給模型 |
| 測試用固定日期、系統日期變了就壞 | 通知紀錄時間改跟 `run_once(now)` 走（`_RUN_NOW`），「今天失敗幾次」才和判斷用日期一致 |
| 每次畫面重畫都偵測本地模型會拖慢 | 狀態存在 `session_state["ai_status_cache"]`，`LM_STATUS_REFRESH_SEC`（10 秒）內沿用；按「重新偵測」才強制更新 |
| 沙盒沒辦法截圖驗證圖表實際外觀 | 只驗證圖元素有產生；實際配色請在你的 Streamlit 版本上目測 |

## 十、版本記錄

| 日期 | 版本 | 異動內容 |
|------|------|----------|
| 2026-11-12 | v0.1 | 資料表設計文件 |
| 2026-11-23 | v0.2 | 第一版實作：5 張表（含 5 點修正）、專案掃描、Gmail／日曆同步、LM Studio 摘要、五個頁面 |
| 2026-11-23 | v0.2.1 | 修 `database is locked`：同步／掃描改短交易、`DB_TIMEOUT=30`、WAL 建庫時設定 |
| 2026-11-26 | v0.9.2 | 內建規則加：面試邀約→需回覆／高、帳單／繳款截止→待辦／高、繳費／付款結果→通知／低；規則可帶自己的 reason；啟動時改看規則指紋（改 config 規則後自動重新套用）；測試共 480 |
| 2026-12-11 | v0.9.2 | 設定頁新增「開發資料夾位置」（掃描路徑存「設定」表鍵 `scan_root`，優先於 config；留空＝用 `SCAN_ROOT`；不存在的路徑擋下不寫入；還原預設會清掉）；`scanner.scan_projects()`／`find_projects()` 不帶參數時改用目前生效的路徑；專案頁說明顯示生效路徑；設定頁測試新增 10 項 |
| 2026-11-26 | v0.9.1 | 信件內建規則：驗證碼／noreply／平台動態直接分成通知；來源「內建」；啟動時一次性套用舊信；測試共 470 |
| 2026-11-26 | v0.9.0 | 秘書認識你：`services/identity.py`、信件 To／Cc 欄位、重要的人／副本／作息／工作習慣／第一次引導；測試共 470 |
| 2026-11-26 | v0.8.2 | 個人資料設定、`settings.get_profile/save_profile/profile_for_ai`；`notify_jobs._log` 時間跟著 run_once 的 now（修測試受系統日期影響）；測試共 385 |
| 2026-11-23 | v0.8.1 | AI 總結收緊：prompt 禁止推測、最多 2 句、無急件時用專案「下一步」、含範例；資料加統計行；測試共 370 |
| 2026-11-23 | v0.8.0 | ⚙️ 設定頁（p9_settings）、`services/settings.py`、資料表「設定」、`get_providers` 加入畫面設定層；測試共 368 |
| 2026-11-23 | v0.7.3 | AI 秘書一句話總結（今天頁按鈕）、`services/ai_secretary.py`、`call_ai(allow_cloud)`、config 第 15 節；測試共 336 |
| 2026-11-23 | v0.7.2 | 多本地模型引擎：`AI_PROVIDERS`／`AI_PROVIDER_OVERRIDES`／`AI_PROVIDER_ORDER`，支援 openai 相容與 Ollama 原生，依序嘗試與換引擎，側邊欄各引擎狀態；測試共 315 |
| 2026-11-23 | v0.7.1 | LM Studio 連線狀態顯示：`ai_status()`、側邊欄燈號＋重新偵測、今天頁／信件頁一行說明；`LM_STATUS_REFRESH_SEC`；測試 18 項（共 295） |
| 2026-11-23 | v0.7 | 記事＋提醒（小鬧鐘）：新增 `記事` 表、`services/notes.py`、`pages/p8_notes.py`；快速記一句話自動解析時間；重複（每天／平日／每週／每月）、貪睡、完成、已過期；LINE 推播記事提醒（`notify_jobs._note_reminders`）；行程頁與今天頁顯示；秘書加記事提醒建議；config 第 14 節 `NOTE_*`；測試新增 130 項（共 277） |
| 2026-11-23 | v0.6 | 可公開：config 去個人化、config_local 覆蓋、README 雙語、LICENSE、CONTRIBUTING、CI、tests/ 可攜化（145 項）、`tools/export_public.py`（匯出＋洩漏掃描）；修 `notify_jobs` 非 line 管道去重 |
| 2026-11-23 | v0.5 | LINE 推播：新增 `services/notifiers.py`、`notify_jobs.py`、`notify_run.py`、「🔔 通知」頁、`通知紀錄` 表；config 第 13 節與 `config_local.py` 覆蓋機制；秘書建議加 `safe_text`（去識別化） |
| 2026-11-23 | v0.4 | 今天頁改成私人秘書：問候＋一句話總結＋建議先處理（緊急／注意／順手，可一鍵前往並帶篩選）；新增 `services/secretary.py` 與 6 個 `SECRETARY_*`／`OWNER_NAME` 設定 |
| 2026-11-23 | v0.3 | 信件強化：KPI 計量卡＋分類／重要性分佈圖＋每日收信趨勢；新增「信件規則」表與頁面；規則→Gmail 標籤→AI 三層分析；Prompt 加定義／範例／判斷理由；摘要完整顯示；🔁重分析、➕規則、套用規則 |

## 十一、測試方式（選填章節）

- 後端：用假的 Google service 物件測 `sync_gmail(service=...)`、`sync_calendar(service=...)`；`summarize_pending(ai_func=...)` 可注入假 AI
- 一鍵：`python tests/run_all.py`（或 `pytest tests/`）；測試用暫存資料庫與假目錄樹，不碰真實資料
- 前端：`streamlit.testing.v1.AppTest.from_file("main.py")` 逐頁點按鈕驗證 CRUD；v0.3 另測計量卡數字、規則建立→立即套用、手動分類不被覆蓋、重分析、規則頁 CRUD／重複檢查（共 30 項）
- 掃描：做一個假目錄樹（含 venv、node_modules、CLAUDE.md、.git）驗證排除規則與手動欄位不被覆蓋

## 十二、新視窗交接指引

```
續開發 workhub 個人工作管理台

【路徑】<專案資料夾>\
【Python】python -m streamlit run main.py
【Port】8510

【版本】v0.9.2（2026-11-26）

【已完成】
資料庫 8 張表（含 5 點修正＋信件規則＋通知紀錄＋記事）、專案掃描、八個頁面（今天／專案／待辦／記事／行程／信件／信件規則／通知）
Gmail／日曆同步程式、信件三層分析（規則→Gmail標籤→LM Studio）、信件計量表、信件／行程／記事轉待辦
今天頁＝私人秘書簡報（問候、總結、建議先處理＋前往按鈕；含記事提醒與釘選記事）
本地模型連線燈號與多引擎（v0.7.1／v0.7.2）、今天頁 AI 一句話總結（v0.7.3）、⚙️ 設定頁（v0.8.0）、個人資料設定（v0.8.2）、秘書認識你：信箱／重要的人／作息／習慣（v0.9）、信件內建規則（v0.9.1）
記事＋小鬧鐘（v0.7）：快速記一句話自動解析時間、重複（每天／平日／每週／每月）、貪睡、完成、過期不補送、釘選、標籤
LINE 推播（晨間簡報／行程提醒／緊急事項／記事提醒；個人專用 Bot；預設模擬；notify_run.py＋通知頁）
可公開版本：README 雙語、MIT、CONTRIBUTING、CI、tests/（480 項）、export_public 匯出＋洩漏掃描
以假資料與 Streamlit AppTest 測試通過

【規則】每次變更必須同步更新：
config.py / VARIABLES.md / CLAUDE.md / SESSION.md
定位：個人秘書（單人、資料只屬於自己）。多人／AD／加密已討論後決定不做；work_tracker 是主管端監看工具，兩套分開

【待辦】
✅ 用真實 Google 帳號測試 OAuth、Gmail、日曆同步（2026-12-10 已完成，同步成功）
✅ 在真實 <SCAN_ROOT> 跑一次專案掃描（2026-12-10 已完成，專案同步成功；分類／狀態整理視需要再做）
✅ 接真的 LM Studio 看摘要品質（2026-12-10 已完成，LM Studio qwen2.5-7b-instruct）
填 config_local.py 的 LINE token／userId、先 --dry-run 再 --test 實測真實推播（含記事提醒要 notify_run.py --loop 開著），設定工作排程器
v0.8 候選：⚙️ 設定頁（設定存資料庫，不用改 config.py；機密仍放 config_local／環境變數）、📂 工作檔案（指定資料夾掃 Word／Excel／PPT）
✅ 執行 python tools/export_public.py → 檢查輸出 → 在副本 git init／push；到 GitHub 看 Actions 是否通過（2026-12-11 已完成，已 push 至 WeiMingYu/WorkHub，CI 通過）
把設計文件 v0.1 更新成 v0.3（加「信件規則」表與 3 個新欄位，以及 v0.7「記事」表）
（選配）寄件者排行／批次處理、Gmail 全文分析
```
