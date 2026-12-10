# VARIABLES.md — workhub 個人工作管理台

**最後更新：2026-11-23　版本：v0.9.2**
**規則：每次修改資料表、config 常數、session_state key 或新增功能，同步更新此文件**

---

## 第一章：專案概述

| 項目 | 內容 |
|------|------|
| 專案名稱 | workhub 個人工作管理台 |
| 路徑 | `<專案資料夾>` |
| 進入點 | `main.py`（Streamlit，Sidebar Radio 路由） |
| Port | 8510 |
| 資料庫 | `database/workhub.db`（SQLite，WAL，foreign_keys=ON） |
| 外部服務 | Gmail API（只讀）、Google Calendar API（只讀）、本地模型（LM Studio／Ollama／llama.cpp／vLLM／Jan… 可設定多個） |
| 時間規則 | 全站存本地時間（Asia/Taipei），格式 `YYYY-MM-DD HH:MM:SS`（分鐘級用 `YYYY-MM-DD HH:MM`，日期用 `YYYY-MM-DD`） |

---

## 第二章：系統架構

```
workhub/
├── main.py                  Sidebar Radio 路由；啟動時 init_db()
├── config.py                所有設定常數（結尾讀 config_local.py 覆蓋）
├── config_local.py          （你自己建，不上版控）真實 token 等
├── config_local.py.example  範本
├── notify_run.py            LINE 推播執行腳本
├── README.md / LICENSE / CONTRIBUTING.md / requirements-dev.txt   v0.6
├── .github/workflows/ci.yml GitHub Actions（pytest）
├── tests/                   check_*.py（crud／mail_rules／nav_filter／notes／notes_notify／notes_page／notify_jobs／notify_page／pages_load／secretary）、helpers、run_all、test_suite
├── tools/export_public.py   匯出乾淨副本＋洩漏掃描（個人規則檔 export_replacements.txt／personal_terms.txt 不上版控）
├── requirements.txt
├── .gitignore               *.db、secrets/ 不上版控
├── .streamlit/config.toml   port 8510、showSidebarNavigation=false
├── secrets/                 credentials.json（你放）、token.json（自動產生）
├── database/
│   ├── db.py                get_conn / query_df / query_one / execute
│   └── db_schema.py         init_db / reset_db（--reset）/ _ensure_columns（遷移）
├── modules/
│   ├── common.py            共用 import
│   ├── ai_engine.py         call_ai(prompt, system_prompt, temperature)
│   ├── timeutil.py          時間轉換
│   ├── sync_log.py          log_start / log_finish / last_success_time
│   ├── ui_helpers.py        init_state / render_list / apply_nav / project_select / bar_chart / BTN_W / DF_W / CHART_W
│   └── chart_colors.py      is_dark / category_colors / single_series_color
├── services/
│   ├── scanner.py           scan_projects()
│   ├── google_auth.py       google_status() / get_credentials() / build_service()
│   ├── gmail_sync.py        sync_gmail()
│   ├── calendar_sync.py     sync_calendar()
│   ├── mail_ai.py           summarize_pending() / reanalyze()
│   ├── mail_rules.py        rule_matches / classify_without_ai / apply_rules_to_existing / count_matches
│   ├── mail_stats.py        kpi / distribution / daily_trend
│   ├── secretary.py         gather / build_briefing / greeting（v0.4）
│   ├── notifiers.py         LineNotifier / DryRunNotifier / get_notifier（v0.5）
│   ├── notify_jobs.py       run_once / send_test / build_morning_text / build_note_text / in_quiet_hours（v0.5；v0.7 加記事提醒）
│   ├── notes.py             create_note / update_note / delete_note / toggle_pin / snooze / complete_reminder / mark_rung / due_reminders / expire_missed / reminder_overview / reminders_between / pinned_notes / next_occurrence / parse_quick / describe_reminder（v0.7）
│   └── actions.py           mail_to_todo / event_to_todo / note_to_todo / set_todo_status
└── pages/                   p1_today / p2_projects / p3_todos / p4_events / p5_mails / p6_mail_rules / p7_notify / p8_notes（各有 render()）
```

---

## 第三章：資料表設計

資料表與欄位名稱使用中文。`建立時間`／`更新時間` 預設 `datetime('now','localtime')`。

### 3.1 專案主檔

| 欄位 | 型態 | 來源 | 說明 |
|------|------|------|------|
| id | INTEGER PK | 系統 | 自動編號 |
| 專案代號 | TEXT UNIQUE NOT NULL | 自動 | 資料夾名稱；同名不同路徑時加上上層資料夾名 |
| 專案名稱 | TEXT | 自動 | 讀 CLAUDE.md；可手改；只有「空或等於代號」時掃描才會更新 |
| 路徑 | TEXT NOT NULL | 自動 | 完整路徑，掃描以此判斷是否同一專案 |
| 分類 | TEXT | 手動 | 開發／工具／爬蟲／AI／學習 |
| 歸屬 | TEXT | 手動 | 自己／前公司／客戶 |
| 狀態 | TEXT NOT NULL 預設「未分類」 | 手動 | 未分類／進行中／暫停／完成／封存 |
| 完成度 | INTEGER 0～100 | 自動 | CLAUDE.md「完成度」章節表格 ✅ 比例；無 CLAUDE.md 為 0 |
| 下一步 | TEXT | 手動 | 下一個要做的事 |
| 優先順序 | INTEGER 1～3 預設 3 | 手動 | 1 最高 |
| port | INTEGER | 自動 | CLAUDE.md 的 Port 欄，或 config.py 的 PROJECT_PORT |
| 有_claude_md | INTEGER | 自動 | 0/1 |
| 有_git | INTEGER | 自動 | 0/1 |
| 最後commit時間 | TEXT | 自動 | `git log -1 --format=%cI` 轉本地 |
| 最後異動時間 | TEXT | 自動 | 程式檔（SCAN_CODE_EXTENSIONS）最新 mtime |
| 掃描時間 | TEXT | 自動 | 最後一次掃描；手動新增的為空 |
| 備註 | TEXT | 手動 | |

### 3.2 待辦

| 欄位 | 型態 | 說明 |
|------|------|------|
| id | INTEGER PK | |
| 標題 | TEXT NOT NULL | |
| 內容 | TEXT | |
| 專案_id | INTEGER FK → 專案主檔 ON DELETE SET NULL | 可空，日常雜事不掛專案 |
| 來源類型 | TEXT NOT NULL 預設「手動」 | 手動／信件／行程 |
| 來源_id | INTEGER | 信件摘要.id 或 行程事件.id，可回查 |
| 優先順序 | INTEGER 1～3 預設 3 | 1 高／2 中／3 低（**v0.2 由 TEXT 改 INTEGER**） |
| 狀態 | TEXT NOT NULL 預設「待辦」 | 待辦／進行中／完成／取消 |
| 到期日 | TEXT | YYYY-MM-DD |
| 完成時間 | TEXT | 狀態改「完成」時由 `set_todo_status()` 寫入，改回其他狀態清空 |

### 3.3 行程事件

| 欄位 | 型態 | 說明 |
|------|------|------|
| id | INTEGER PK | |
| google_event_id | TEXT UNIQUE | 手動行程為 NULL（UNIQUE 允許多個 NULL） |
| 日曆名稱 | TEXT | Google 日曆名稱；手動行程為「手動」 |
| 標題 | TEXT NOT NULL | |
| 說明 | TEXT | |
| 地點 | TEXT | |
| 開始時間 | TEXT NOT NULL | `YYYY-MM-DD HH:MM`，本地時間；全天行程為 `YYYY-MM-DD 00:00` |
| 結束時間 | TEXT | 全天行程為最後一天 `23:59`（Google 的 end.date 是「不含」，已減一天） |
| 全天 | INTEGER | 0/1 |
| 已取消 | INTEGER 預設 0 | 0/1（**v0.2 新增**）；Google 取消／刪除的行程 |
| 專案_id | INTEGER FK ON DELETE SET NULL | 可空；同步不會覆蓋 |
| 來源 | TEXT NOT NULL 預設「google」 | google／手動 |
| 同步時間 | TEXT | |

### 3.4 信件摘要

| 欄位 | 型態 | 說明 |
|------|------|------|
| id | INTEGER PK | |
| gmail_message_id | TEXT UNIQUE NOT NULL | 去重用 |
| gmail_thread_id | TEXT | 同一串對話 |
| 寄件者 | TEXT | 顯示名稱（沒有就用 email） |
| 寄件者email | TEXT | |
| 主旨 | TEXT | 已解碼 MIME 編碼 |
| 收信時間 | TEXT | 由 internalDate 轉本地 |
| 片段 | TEXT | Gmail snippet，最多 `GMAIL_SNIPPET_LEN`（200）字 |
| AI摘要 | TEXT | 一到三句；NULL 表示尚未摘要（規則命中的信不覆蓋既有摘要，也可能為空） |
| AI分類 | TEXT | 需回覆／待辦／通知／廣告／其他（NULL＝未分析；名稱沿用，但來源可能是規則／標籤／手動） |
| 重要性 | TEXT | 高／中／低（AI 判斷，可手改） |
| 處理狀態 | TEXT NOT NULL 預設「未處理」 | 未處理／已轉待辦／已封存／略過 |
| 轉待辦_id | INTEGER FK → 待辦 ON DELETE SET NULL | **v0.2 新增**，反查轉出的待辦 |
| 專案_id | INTEGER FK ON DELETE SET NULL | 可空 |
| gmail標籤 | TEXT | 逗號分隔（如 `INBOX,UNREAD,CATEGORY_PROMOTIONS`） |
| 分類來源 | TEXT | **v0.3 新增**：手動／規則／Gmail標籤／AI；優先序高的不被低的覆蓋 |
| 判斷理由 | TEXT | **v0.3 新增**：一句話（AI 回傳的 reason／規則名稱／「Gmail 已標為促銷」／「你手動修改」） |
| 規則_id | INTEGER FK → 信件規則 ON DELETE SET NULL | **v0.3 新增**：命中的規則 |
| 同步時間 | TEXT | |

### 3.5 同步紀錄

| 欄位 | 型態 | 說明 |
|------|------|------|
| id | INTEGER PK | |
| 類型 | TEXT NOT NULL | 專案掃描／Gmail／日曆／AI摘要 |
| 開始時間／結束時間 | TEXT | |
| 處理筆數 | INTEGER | 掃描到／抓到／處理的筆數 |
| 新增筆數 | INTEGER | 新增（AI摘要則為成功寫入的筆數） |
| 狀態 | TEXT | 進行中／成功／失敗 |
| 錯誤訊息 | TEXT | 失敗時的 `例外類型: 訊息` |

### 3.6 信件規則（v0.3 新增）

| 欄位 | 型態 | 說明 |
|------|------|------|
| id | INTEGER PK | |
| 規則名稱 | TEXT NOT NULL | 顯示在信件「判斷理由」 |
| 比對類型 | TEXT NOT NULL | 網域／寄件者／主旨關鍵字 |
| 比對值 | TEXT NOT NULL | 一律小寫、去空白；網域不含 `@`；寄件者為完整 email；(類型,值) 不可重複 |
| 分類 | TEXT NOT NULL | 需回覆／待辦／通知／廣告／其他 |
| 重要性 | TEXT NOT NULL | 高／中／低 |
| 處理動作 | TEXT NOT NULL 預設「無」 | 無／略過／封存；只作用在「未處理」的信 |
| 啟用 | INTEGER 預設 1 | 0/1 |
| 備註 | TEXT | |
| 建立時間／更新時間 | TEXT | |

比對方式：寄件者＝email 完全相同；網域＝寄件者網域等於或為其子網域（`mail.linkedin.com` 命中 `linkedin.com`）；主旨關鍵字＝主旨包含（不分大小寫）。優先序：寄件者 > 網域 > 主旨關鍵字，同類型 id 小的先。

### 3.7 通知紀錄（v0.5 新增）

| 欄位 | 型態 | 說明 |
|------|------|------|
| id | INTEGER PK | |
| 類型 | TEXT NOT NULL | 晨間簡報／行程提醒／緊急事項／測試 |
| 去重鍵 | TEXT NOT NULL | `morning:日期`、`event:標題:開始時間`、`urgent:日期:雜湊`、`test:時間` |
| 內容 | TEXT | 實際發送（或模擬）的文字；簡報已含的緊急事項為「（已包含在晨間簡報）」 |
| 管道 | TEXT NOT NULL 預設 LINE | LINE／模擬 |
| 狀態 | TEXT NOT NULL | 已送出／模擬／失敗（去重只看「已送出」） |
| 錯誤訊息 | TEXT | 失敗原因（HTTP 狀態碼與提示） |
| 發送時間 | TEXT | 本地時間 |

### 3.8 記事（v0.7 新增）

一則記事可以帶提醒時間＝小鬧鐘，不另做鬧鐘表。

| 欄位 | 型態 | 說明 |
|------|------|------|
| id | INTEGER PK | |
| 標題 | TEXT NOT NULL | |
| 內容 | TEXT | 可用 Markdown |
| 標籤 | TEXT | 逗號分隔、去重（`採購,家裡`）；篩選時前後補逗號比對，不會「採購」誤中「採購單」 |
| 釘選 | INTEGER 預設 0 | 0/1（CHECK）；釘選排最上面，也顯示在今天頁 |
| 專案_id | INTEGER FK | → 專案主檔(id) ON DELETE SET NULL，可空 |
| 提醒時間 | TEXT | `YYYY-MM-DD HH:MM`；重複提醒響過後自動推到下一次 |
| 重複 | TEXT 預設「不重複」 | 不重複／每天／平日（週一到五）／每週（同一個星期幾）／每月（同一天，沒有那天取月底） |
| 每月日 | INTEGER | 每月重複的「原定幾號」；避免 31 號遇到 2 月變 28 後一直停在 28 |
| 提醒狀態 | TEXT 預設「無」 | 無／待響／已響（響過等你確認）／完成／已過期（超過 `NOTE_MISSED_HOURS` 沒響成，不補送） |
| 貪睡到 | TEXT | `YYYY-MM-DD HH:MM`；有值時以它為準；響過就清空；不改原本的提醒時間 |
| 完成時間 | TEXT | 一次性提醒按完成時寫入（`YYYY-MM-DD HH:MM:SS`） |
| 建立時間／更新時間 | TEXT | |

實際響鈴時間 ＝ `貪睡到` 有值就用它，否則 `提醒時間`。去重鍵：`note:{記事id}:{響鈴時間}`（寫在通知紀錄）。
待辦表的 `來源類型` 多一個值「記事」（`note_to_todo()`，到期日＝原提醒日期）。

### 3.9 索引

`idx_待辦_狀態_到期`（狀態,到期日）、`idx_行程_開始`（開始時間）、`idx_信件_狀態`（處理狀態,AI分類）、`idx_專案_狀態`（狀態,優先順序）、`idx_信件_收信時間`（收信時間，v0.3）、`idx_通知_去重`（去重鍵,狀態，v0.5）、`idx_記事_提醒`（提醒狀態,提醒時間，v0.7）

---

## 第四章：AI 引擎設定

| 項目 | 值 |
|------|-----|
| 引擎順序 | 已啟用的本地引擎（依 `AI_PROVIDERS` 順序或 `AI_PROVIDER_ORDER`）→ Claude API → `[ERR] ...`；某引擎連不上／出錯／回空字串就換下一個 |
| `AI_PROVIDERS` | list of dict：`name`、`type`（`openai`＝OpenAI 相容 `/v1/models`＋`/v1/chat/completions`；`ollama`＝`/api/tags`＋`/api/chat`）、`base_url`、`model`（空＝自動用第一個）、`enabled`、選填 `api_key`。預設列 LM Studio（啟用）、Ollama、llama.cpp、vLLM、Jan、KoboldCpp、text-generation-webui、GPT4All、自訂（皆停用） |
| 設定優先順序（v0.8） | 畫面設定（資料表「設定」）＞ `config_local.py` ＞ `config.py`；「還原預設」＝刪掉畫面設定 |
| `AI_PROVIDER_OVERRIDES` | `{name: {欄位: 值}}`，寫在 `config_local.py`；名字對得上＝覆蓋，新名字＝新增引擎 |
| `AI_PROVIDER_ORDER` | 名字清單，指定優先順序（沒列到的排後面） |
| `LM_TIMEOUT` | 2 秒（偵測連線）；`AI_CALL_TIMEOUT`＝60 秒（等模型回答）；`AI_OFFLINE_RETRY_SEC`＝15 秒（連不上的引擎不重試） |
| `AI_SUMMARY_SYSTEM_PROMPT`（v0.8.1） | 規則：理由只能引用資料事實、禁止推測、無急件直接說、最多 2 句、含範例；資料第 2 行是「統計：逾期／今天到期／今天行程」 |
| `AI_SUMMARY_*`（v0.7.3） | `LOCAL_ONLY`(True＝資料絕不送雲端)、`NOTE_CHARS`(200)、`MAX_TODOS`(15)、`MAX_NOTES`(8)、`EVENT_DAYS`(3)、`TEMPERATURE`(0.3)、`SYSTEM_PROMPT` |
| 模型提醒 | ⚠️ 不要用 thinking model（Qwen3.5、DeepSeek-R1…）；Ollama 模型名稱含 tag，例如 `qwen2.5:7b` |
| `CLAUDE_MODEL` | `claude-sonnet-4-20250514`（需環境變數 `ANTHROPIC_API_KEY`） |
| `AI_MAX_TOKENS` | 2000 |
| `AI_TEMPERATURE` | 0.7（信件摘要在 `mail_ai` 內固定用 0.2） |
| `MAIL_AI_BATCH_LIMIT` | 30（每次「AI 摘要」最多處理幾封） |

**`call_ai()` 簽名**：`call_ai(prompt, system_prompt=AI_SYSTEM_PROMPT, temperature=AI_TEMPERATURE) -> str`；失敗回傳以 `[ERR]` 開頭的字串。

**AI 回覆格式**（`mail_ai.parse_ai_reply` 解析）：`{"summary": str, "category": 需回覆|待辦|通知|廣告|其他, "importance": 高|中|低, "reason": str}`；category／importance 不合法時校正為「其他」／「中」。

**分析流程**（`mail_ai._analyze_rows`）：第 1 段對所有未分析信跑 `classify_without_ai`（規則 > Gmail 標籤），不耗 AI 額度；第 2 段對剩下的呼叫 AI，上限 `MAIL_AI_BATCH_LIMIT`。`分類來源` 為「手動」的信 AI 只補摘要、不改分類。

---

## 第五章：核心設定（config.py 常數）

| 常數 | 值 | 說明 |
|------|-----|------|
| `PROJECT_PORT` | 8510 | |
| `DB_PATH` | `database/workhub.db` | 環境變數 `WORKHUB_DB_PATH` 可改路徑（測試用暫存資料庫） |
| `DB_TIMEOUT` | 30 | 資料庫被鎖住時最多等幾秒（同時設 `busy_timeout`） |
| `TIMEZONE_NAME` | `Asia/Taipei` | |
| `SCAN_ROOT` | `~/projects`（預設；個人值放 config_local.py，或在設定頁「開發資料夾位置」填，設定頁優先） | 掃描根目錄 |
| `SCAN_MAX_DEPTH` | 4 | 從根目錄往下幾層 |
| `SCAN_PROJECT_MARKERS` | CLAUDE.md、.git、main.py、app.py、config.py | 任一存在即視為專案 |
| `SCAN_EXCLUDE_DIRS` | venv、.venv、env、node_modules、.git、__pycache__、.idea、.vscode、site-packages、dist、build 等 | 整個略過 |
| `SCAN_CODE_EXTENSIONS` | .py .md .js .ts .html .css .json .sql .toml .ini | 算「最後異動時間」只看這些 |
| `STALE_DAYS` | 14 | 進行中專案超過幾天沒異動就標 ⚠️ |
| `PROJECT_STATUS` / `PROJECT_STATUS_DEFAULT` | 未分類、進行中、暫停、完成、封存 / 未分類 | |
| `PRIORITY_LABELS` / `PRIORITY_DEFAULT` | {1:"1 高", 2:"2 中", 3:"3 低"} / 3 | 全站統一 INTEGER |
| `TODO_STATUS` | 待辦、進行中、完成、取消 | |
| `MAIL_STATUS` / `MAIL_STATUS_DEFAULT` | 未處理、已轉待辦、已封存、略過 / 未處理 | |
| `MAIL_ACTIONABLE_CATEGORIES` | 需回覆、待辦 | 首頁「待處理信件」只看這兩類 |
| `MAIL_AI_CATEGORIES` / `MAIL_IMPORTANCE` | 需回覆、待辦、通知、廣告、其他 / 高、中、低 | 合法值；AI 回覆不合法時校正 |
| `MAIL_RULE_TYPES` | 網域、寄件者、主旨關鍵字 | v0.3 |
| `MAIL_RULE_ACTIONS` | 無、略過、封存 | v0.3；只作用在「未處理」的信 |
| `MAIL_RULE_TYPE_ORDER` | {寄件者:0, 網域:1, 主旨關鍵字:2} | v0.3 比對優先序 |
| `MAIL_SOURCES` | 手動、規則、Gmail標籤、AI | v0.3 分類來源；`SOURCE_RANK` 在 `mail_rules.py` |
| `OWNER_NAME` | （空白；預設只說「早安」，個人值放 config_local.py） | v0.4 秘書問候稱呼（只顯示，不進 Prompt） |
| `SECRETARY_MAX_ITEMS` | 6 | 建議先處理最多幾項 |
| `SECRETARY_SOON_MINUTES` | 60 | 下一場行程幾分鐘內算緊急 |
| `SECRETARY_MAIL_OLD_DAYS` | 3 | 需回覆／待辦信放幾天就提醒 |
| `SECRETARY_TODO_SOON_DAYS` | 7 | 「本週到期」看未來幾天 |
| `SECRETARY_SYNC_STALE_HRS` | 24 | 同步資料幾小時沒更新就提醒 |
| `LINE_ENABLED` / `LINE_DRY_RUN` | False / True | v0.5 總開關／模擬開關；預設只預覽 |
| `LINE_CHANNEL_TOKEN` / `LINE_USER_ID` | 環境變數或空字串 | ⚠️ 真實值放 `config_local.py`；畫面與紀錄不顯示內容 |
| `LINE_PUSH_URL` / `LINE_TIMEOUT` / `LINE_MAX_CHARS` | Push API 網址 / 10 秒 / 1800 字 | LINE 硬上限 5000 字 |
| `LINE_MORNING_ENABLED` / `LINE_MORNING_TIME` | True / 08:30 | 晨間簡報，當天一次 |
| `LINE_EVENT_ENABLED` / `LINE_EVENT_REMIND_MIN` | True / 30 | 行程開始前幾分鐘提醒 |
| `LINE_URGENT_ENABLED` | True | 緊急事項 |
| `LINE_QUIET_START` / `LINE_QUIET_END` | 22:00 / 07:00 | 安靜時段（跨午夜） |
| `LINE_INCLUDE_MAIL_SUBJECT` | False | ⚠️ 隱私：True 才會把信件主旨送進 LINE |
| `LINE_MAX_FAILS_PER_KEY` | 3 | 同一則當天失敗幾次就不再試 |
| `LM_STATUS_REFRESH_SEC` | 10 | v0.7.1 LM Studio 連線狀態幾秒內不重複偵測（`LM_TIMEOUT`＝單次偵測 timeout 2 秒） |
| `NOTE_REPEATS` | 不重複／每天／平日／每週／每月 | v0.7 重複選項 |
| `NOTE_REMINDER_STATUS` | 無／待響／已響／完成／已過期 | v0.7 提醒狀態 |
| `NOTE_DEFAULT_TIME` | "09:00" | 快速輸入只說日期沒說幾點時用 |
| `NOTE_SNOOZE_MIN` | 10 | 貪睡預設延後分鐘數 |
| `NOTE_REMIND_ENABLED` | True | 記事提醒推播總開關（LINE_ENABLED 仍要開才真的送） |
| `NOTE_IGNORE_QUIET` | True | ⚠️ True＝自己設的提醒不受 LINE 安靜時段限制；怕半夜被吵改 False（安靜時段結束後會補響並標註晚了多久） |
| `NOTE_TITLE_IN_LINE` | True | 提醒與秘書外送文字是否帶記事標題／內容第一行；False＝只說「有一則記事提醒」 |
| `NOTE_MISSED_HOURS` | 24 | 提醒過了這麼多小時才有機會響（電腦關機）就不補送：一次性標已過期，重複排到下一次 |
| `GMAIL_LABEL_RULES` | {CATEGORY_PROMOTIONS:(廣告,低), CATEGORY_SOCIAL:(通知,低)} | v0.3 Gmail 標籤直接分類；刪一行即關閉該條 |
| `GMAIL_SYNC_DAYS` | 7 | 只抓最近幾天 |
| `GMAIL_MAX_MESSAGES` | 200 | 單次上限 |
| `GMAIL_QUERY_TEMPLATE` | `in:inbox newer_than:{days}d` | |
| `CALENDAR_PAST_DAYS` / `CALENDAR_FUTURE_DAYS` | 7 / 60 | |
| `CALENDAR_MAX_EVENTS` | 500 | 每個日曆單次上限 |

---

## 第六章：外部服務（Google）

| 項目 | 值 |
|------|-----|
| `GOOGLE_CREDENTIALS_FILE` | `secrets/credentials.json`（你從 Google Cloud 下載） |
| `GOOGLE_TOKEN_FILE` | `secrets/token.json`（授權後自動產生） |
| `GOOGLE_SCOPES` | `gmail.readonly`、`calendar.readonly`（Gmail 與日曆共用一份 token） |
| 授權方式 | `InstalledAppFlow.run_local_server(port=0)`，第一次同步時瀏覽器跳出授權 |
| Gmail 呼叫 | `messages.list`（q=`in:inbox newer_than:7d`，分頁）→ 新 id 才 `messages.get(format='metadata', headers=From/Subject/Date)` |
| 日曆呼叫 | `calendarList.list` → 每個日曆 `events.list(singleEvents=True, showDeleted=True)` |
| `google_status()` 回傳 | `{"has_credentials", "has_token", "ready", "message"}` |

### 服務函數回傳格式

| 函數 | 回傳 |
|------|------|
| `scan_projects()` / `sync_gmail()` / `sync_calendar()` | `{"processed": int, "added": int, "error": str}`（error 為空字串表示成功） |
| `summarize_pending()` | `{"processed", "updated", "by_rule", "by_ai", "left", "error", "detail"}`（v0.3；`left`＝超過上限尚未處理；`detail`＝給畫面的說明） |
| `reanalyze(mail_id)` | 同上格式；手動分類的信只補摘要 |
| `Notifier.send(text)` | `(ok: bool, error: str)`；`notifier.mode` 為 `line`／`dry`，`notifier.name` 為 LINE／模擬 |
| `notify_jobs.run_once(now, notifier, state)` | 結果 list：`{type, keys, status(已送出/模擬/失敗/安靜時段), error, text}`；type 含 晨間簡報／行程提醒／緊急事項／記事提醒（v0.7，同時到期合併一則） |
| `ai_engine.ai_status(get)` | v0.7.2 整體狀態：`{level: ok\|warn\|off, online, providers[], active, active_model, models, claude_fallback, title, detail, hint}`；`providers[]` 每項為 `provider_status(p)`：`{name, type, base_url, level, online, models, model_used, title, detail, hint}` |
| `ai_engine.get_providers(include_disabled)` | 合併 `AI_PROVIDER_OVERRIDES`、排序、整理網址後的引擎清單（每次讀 config） |
| `MAIL_BUILTIN_RULES`／`MAIL_BUILTIN_SKIP_SUBJECT`（v0.9.1） | 內建規則清單 `{name, type: 主旨\|寄件者\|網域, pattern, category, importance, reason（選填）}`；順序即優先序，先命中先用（v0.9.2 把繳費結果、面試邀約、帳單截止放最前面）；啟動時用規則指紋 `builtin_mail_rules_sig` 判斷要不要重新套用到舊信；主旨含安全字眼不套用；`mail_rules.builtin_match(email, name, subject)` |
| 分類來源優先序（v0.9.1） | 手動(0) > 規則(1) > 內建(2) > Gmail標籤(3) > AI(4)；`SOURCE_RANK`、`MAIL_SOURCES` |
| `identity.mail_role(to, cc, profile)` | `直接／副本／其他／未知`（沒填信箱或沒有 To／Cc＝未知，不亂猜） |
| `identity.vip_match(email, name, profile)` | 回傳備註或 None；含 @＝完整信箱、@網域／像網域＝網域結尾（不是單純字串結尾）、其他＝名稱／信箱片段 |
| `identity.adjust_mail(conn, id, profile)`／`apply_to_existing()` | VIP→重要性至少高；副本（非 VIP）高→中；理由附 🌟重要的人／📋只是副本（不重複加）；分類來源＝手動／規則不動 |
| `identity.is_workday(now)`／`in_work_hours(now)` | 沒設定＝一律 True；上下班可跨午夜 |
| `settings.get_profile()`／`save_profile(dict)`／`profile_for_ai()` | 個人資料 `{name, title, signature, tone, background, habits, work_start, work_end（字串）, emails, workdays（list）, vips（list of {match,note}）}`（鍵 `profile`）；`is_profile_set()`＝稱呼或信箱有填；稱呼空白退回 `OWNER_NAME`；`profile_for_ai` 不含簽名檔 |
| `settings.get_setting(key, default)`／`set_setting`／`delete_setting`／`reset_all` | 讀寫「設定」表（JSON）；鍵：`ai_provider_overrides`、`ai_provider_order`、`ai_summary_local_only`、`scan_root`（掃描路徑；沒設＝用 config 的 `SCAN_ROOT`） |
| `settings.get_scan_root()` | 目前生效的掃描根目錄：畫面設定＞config_local＞config |
| `ai_engine.get_providers(include_disabled, use_db=True)` | use_db=False 只看 config（設定頁算「改了哪些」） |
| `ai_secretary.generate_summary(now, ai_func)` | `{ok, text, engine, error, hash, time}`；`build_context()` 整理給模型的文字；`context_hash()` 判斷資料是否變動 |
| `ai_engine.call_ai(..., allow_cloud=True)` | False＝只准本地引擎，不退 Claude API |
| `ai_engine.last_engine()` | 最近一次 `call_ai` 成功用的引擎，例如 `Ollama / qwen2.5:7b`、`Claude API / ...` |
| `notes.parse_quick(text, now)` | `{title, remind_at(str\|None), repeat, month_day, summary}`；沒提到時間 → remind_at 為 None |
| `notes.due_reminders(now)` | `[dict]`：待響、響鈴時間已到且沒過期；含 `effective`、`late_min` |
| `notes.reminder_overview(now)` | `{soon:[(HH:MM,標題,分鐘)], later:[(HH:MM,標題)], missed:[標題], ringing:[標題]}`（秘書用） |
| `secretary.gather()` | 狀態 dict：now、events、notes（v0.7，同 `reminder_overview`）、overdue／due_today／due_soon（標題清單）、mail（kpi）、mail_high_subjects、mail_unanalyzed、mail_actionable、active_projects、stale_projects（名稱清單）、fresh（各同步類型距今小時，None＝沒成功過） |
| `secretary.build_briefing(state)` | `{greeting, date, headline, items[], mood: urgent\|warn\|ok}`；item＝`{level: urgent\|warn\|info, icon, text, page, filters, button}` |
| `mail_stats.kpi()` | `{total, analyzed, pending, need_reply, high, today, oldest_days}` |
| `mail_stats.distribution(only_pending)` | 分類×重要性計數（含「未分析」） |
| `mail_stats.daily_trend(days)` | DataFrame：日期 × 分類每日收信數 |
| `mail_rules.apply_rules_to_existing()` | 套用結果 dict（只動未處理信；手動分類不覆蓋） |
| `mail_to_todo(mail_id)` / `event_to_todo(event_id)` | 待辦 id（已轉過就回傳原本那筆） |

---

## 第七章：格式與協定

### 7.1 session_state key 清單

| key | 用途 | 設定位置 |
|-----|------|----------|
| `db_ready` | 本次工作階段是否已初始化資料庫 | main.py |
| `nav_page` | Sidebar Radio 目前頁面 | main.py |
| `note_selected_id` / `note_form_mode`（add／edit／delete／pin／snooze／done／todo）/ `note_nav` / `note_msg` | 記事頁的選取、表單模式、上下筆、訊息（v0.7） | p8_notes |
| `set_prof_{name,title,background,tone,signature}`（v0.8.2） | 個人資料表單值；儲存引擎設定／還原預設時不會被清掉 | p9_settings |
| `set_*`（設定頁） | `set_en_/set_type_/set_url_/set_model_/set_order_/set_rm_{引擎名}`、`set_local_only`、`set_scan_root`（開發資料夾位置，留空＝用 config 預設）、`set_new_*`（表單值）、`set_msg`、`set_probe`（測試連線結果）；儲存／還原時清掉 `set_*` 重新載入 | p9_settings |
| `today_ai_summary` | `generate_summary()` 的結果 dict（今天頁 AI 總結，v0.7.3） | p1_today |
| `ai_status_cache` | `(時間戳, ai_status() 結果)`，`LM_STATUS_REFRESH_SEC` 秒內沿用（v0.7.1） | ui_helpers |
| `ai_status_refresh` | 側邊欄「🔄 重新偵測」按鈕（on_click 強制重新偵測） | ui_helpers |
| `note_quick_text` | 記事頁「快速記」輸入框（送出後清空） | p8_notes |
| `note_f_kw` / `note_f_tag` / `note_f_proj` / `note_f_pinned` / `note_f_attention` | 記事頁篩選；`note_f_attention`＝只看有提醒待處理（待響／已響），秘書「前往」會預先勾選 | p8_notes |
| `todo_selected_id` / `proj_selected_id` / `event_selected_id` / `mail_selected_id` | 各頁選取的資料 id（None＝未選） | `render_list()` |
| `todo_form_mode` / `proj_form_mode` / `event_form_mode` / `mail_form_mode` | 目前表單模式：add／edit／delete／done／todo／archive／skip／None | 各頁功能列 |
| `todo_nav` / `proj_nav` / `event_nav` / `mail_nav` | ◀ ▶ 要移動的方向（-1／+1／0），由 `apply_nav()` 處理 | 各頁功能列 |
| `todo_msg` / `proj_msg` / `event_msg` / `mail_msg` / `rule_msg` | rerun 後要顯示一次的成功訊息 | 各頁表單區 |
| `rule_selected_id` / `rule_form_mode` / `rule_nav` | 信件規則頁的選取、表單模式（add／edit／delete）、上下筆 | p6_mail_rules |
| `mail_dash_scope` / `mail_dash_days` | 信件頁計量表：統計範圍（只看未處理／全部）／趨勢天數（7／30） | p5_mails |
| `mail_form_mode` 新增值 | `rule`（➕規則表單） | p5_mails |
| `notify_btn_preview` / `notify_btn_test` / `notify_btn_run` | 通知頁三顆按鈕（無 session_state 狀態，每次點擊直接執行） | p7_notify |
| `today_sec_go_{n}` | 今天頁秘書「前往」按鈕（on_click 改 `nav_page` 與目標頁篩選 `todo_f_overdue`／`proj_f_stale`／`note_f_attention`） | p1_today |
| `rule_f_kw` / `rule_f_type` / `rule_f_enabled` | 規則頁篩選 | p6_mail_rules |
| `todo_f_*` / `proj_f_*` / `event_f_*` / `mail_f_*` | 篩選元件的 widget key（kw、status、proj、cat…） | 各頁篩選列 |

### 7.2 頁面介面流程（10 步驟）

說明 → 功能列（disabled 控制）→ 料號管理 → 篩選列 → 資料列表 → 處理選取 → 已選取提示 → 分隔線 → 沒選取就提示並 return → 表單區域。
`p3_todos` 是標準範本；`p1_today` 是只讀總覽，步驟 6～10 不適用。

### 7.3 widget key 命名

- 功能列按鈕：`{頁}_btn_{動作}`（例：`todo_btn_edit`）
- 列表選取按鈕：`{頁}_sel_{id}`
- 表單欄位：`{頁}_{欄位}_{mode}_{id或new}`（例：`todo_title_edit_12`），切換筆數時預設值才會更新
- 信件頁建規則表單：`mailrule_{type|value|cat|imp|act|name|apply|save|cancel}_rule_{mail_id}`（value 另帶比對類型，切換類型時預設值才會換）

### 7.4 頁面權限矩陣

見 CLAUDE.md 第七章。

---

## 第八章：延遲／效能數據

延遲數據尚未在真實環境量測，以下僅列出已設定的上限：

| 項目 | 設定 |
|------|------|
| Gmail 單次同步上限 | 200 封，只對「資料庫沒有」的 id 呼叫 `messages.get` |
| AI 摘要單次上限 | 30 封，一封一封存檔；第一封就連不上 AI 會立即停止；規則／Gmail 標籤命中的不計入 30 封 |
| 列表顯示上限 | 每頁 200 列（`render_list(max_rows=200)`） |
| 本地模型偵測 timeout | 2 秒 |
| 資料庫寫入等待上限 | 30 秒（`DB_TIMEOUT`）；同步／掃描一律「先抓完、再一次短交易寫入」 |

待量測：專案掃描在真實 `<SCAN_ROOT>` 的耗時、Qwen2.5-7B 每封信的摘要秒數。

---

## 第九章：開發進度

| 功能模組 | 狀態 | 備註 |
|----------|------|------|
| 資料庫 8 張表＋索引 | ✅ | `python database\db_schema.py`；舊 DB 啟動自動遷移 |
| 專案掃描 | ✅ | 假目錄樹測試通過；2026-12-10 已在真實環境同步專案 |
| 信件內建規則 v0.9.1／v0.9.2 | ✅ | 38 項測試（各類比對、安全字眼排除、優先序、舊信套用、新信不問 AI、與重要的人搭配、一次性遷移） |
| 秘書認識你 v0.9 | ✅ | 57 項測試（解析、角色、VIP 比對、微調與冪等、手動／規則不動、To／Cc 同步、分析流程自動微調、作息、推播遵守作息、第一次引導、設定頁驗證）；資料表 信件摘要 新增 收件者／副本 |
| 個人資料設定 v0.8.2 | ✅ | 設定頁 +15 項測試（儲存去空白、問候語優先順序、給 AI 不含簽名檔、允許雲端時不送背景、還原不清個人資料） |
| ⚙️ 設定頁 v0.8.0 | ✅ | 32 項測試（優先順序、儲存只存改動、測試連線不寫入、新增／移除／重複擋下、隱私開關、還原預設、機密唯讀）；資料表「設定」（鍵 PK、值 JSON、更新時間）。2026-12-11：掃描路徑設定頁欄位，測試 +10 項（優先順序、不存在擋下、儲存生效、清空回到預設、還原清掉） |
| AI 秘書總結 v0.7.3 | ✅ | 21 項測試（資料整理與截斷、不送雲端、[ERR]／空字串、空資料庫、今天頁按鈕與資料變動提示）；2026-12-10 已接真 LM Studio（qwen2.5-7b-instruct），今天頁 AI 總結可正常產生 |
| 本地模型連線狀態 v0.7.1／多引擎 v0.7.2 | ✅ | 38 項測試（ok／warn／off、模型比對、快取、重新偵測、多引擎狀態、OVERRIDES／ORDER、call_ai 依序嘗試與空字串換引擎）；2026-12-10 已接真 LM Studio 實測（qwen2.5-7b-instruct）；Ollama 尚未實測；公開版使用者需在 config_local.py 填自己的引擎網址與模型名稱（見 config_local.py.example） |
| 記事＋提醒（小鬧鐘）v0.7 | ✅ | 服務層 68 項、推播整合 25 項、記事頁 AppTest 37 項；真實 LINE 推播待測；重複提醒與貪睡的狀態轉換都有測試 |
| 待辦／專案／行程／信件／今天／信件規則 頁面 | ✅ | AppTest 逐頁點按鈕通過（v0.3 新增 30 項） |
| 可公開（README／LICENSE／CI／tests／匯出掃描） | ✅ | 乾淨副本跑全部測試通過、洩漏掃描通過；2026-12-11 已 push 至 GitHub（WeiMingYu/WorkHub），CI 在 GitHub 上跑過且通過 |
| LINE 推播＋通知頁 | ✅ | 假 HTTP 測試 34 項＋頁面 AppTest 通過；真實 LINE 待測 |
| 今天頁私人秘書（簡報＋建議＋前往） | ✅ | AppTest：情境、排序、前往帶篩選、全空資料皆通過 |
| 信件計量表（KPI＋分佈圖＋趨勢） | ✅ | 圖元素有產生；實際外觀待你目測 |
| 信件三層分析（規則→Gmail 標籤→AI） | ✅ | 假 AI 測試通過；2026-12-10 已接真 LM Studio（qwen2.5-7b-instruct） |
| Gmail 同步 | ✅ | 假 service 測試通過；2026-12-10 已用真實帳號測試，同步成功 |
| 日曆同步 | ✅ | 同上，2026-12-10 已用真實帳號測試，同步成功 |
| AI 摘要 | ✅ | 假 AI 測試通過；2026-12-10 已接真 LM Studio（qwen2.5-7b-instruct）實測 |
| Google OAuth 授權 | ✅ | 2026-12-10 已用真實 Google 帳號完成授權並同步成功；公開版使用者需自行放自己的 credentials.json 到 secrets/（見 secrets/README.txt）才能授權連線，憑證不上版控 |
| 寫入權限（寄信／改行程） | ❌ | 刻意不做 |
