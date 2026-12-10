# config.py - workhub 個人工作管理台 所有設定集中在此
# 最後更新：2026-11-26 v0.9.2
# ⚠️ 個人化的值（掃描路徑、稱呼、LINE token…）不要直接改這裡：複製 config_local.py.example 成 config_local.py 再填，
#    檔案最後會自動讀取並覆蓋預設，而且 config_local.py 不會被上傳到 GitHub。

import os

# ===== 1. 專案基本設定 =====
PROJECT_NAME = "workhub 個人工作管理台"
VERSION      = "0.9.2"
PROJECT_PORT = 8510                 # ⚠️ 要改 port 請同步改 .streamlit/config.toml
BASE_DIR     = os.path.dirname(os.path.abspath(__file__))

# ===== 2. 資料庫設定 =====
DB_PATH = os.getenv("WORKHUB_DB_PATH") or os.path.join(BASE_DIR, "database", "workhub.db")   # 測試用環境變數可改到暫存資料庫
# ⚠️ 資料庫被別的程式（DB Browser、另一個瀏覽器分頁的同步）鎖住時，最多等幾秒才報 database is locked
DB_TIMEOUT = 30

# ===== 3. 時間設定 =====
# ⚠️ 全站時間一律存「本地時間」(Asia/Taipei)，Google 回傳的 UTC / 帶時區時間要先轉換再存
TIMEZONE_NAME   = "Asia/Taipei"
DATE_FORMAT     = "%Y-%m-%d"
DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"
MINUTE_FORMAT   = "%Y-%m-%d %H:%M"

# ===== 4. 專案掃描設定 =====
SCAN_ROOT = os.path.join(os.path.expanduser("~"), "projects")   # ⚠️ 掃描根目錄；預設 ~/projects，請在 config_local.py 改成你放專案的資料夾
SCAN_MAX_DEPTH = 4                  # 從 SCAN_ROOT 往下最多幾層
# 判定「這個資料夾是一個專案」的標記檔（任一存在即是）
SCAN_PROJECT_MARKERS = ["CLAUDE.md", ".git", "main.py", "app.py", "config.py"]
# ⚠️ 掃描時整個略過的資料夾
SCAN_EXCLUDE_DIRS = [
    "venv", ".venv", "env", "node_modules", ".git", "__pycache__",
    ".idea", ".vscode", "site-packages", "dist", "build", "$RECYCLE.BIN",
    "System Volume Information",
]
# 計算「最後異動時間」時只看這些副檔名
SCAN_CODE_EXTENSIONS = [".py", ".md", ".js", ".ts", ".html", ".css", ".json", ".sql", ".toml", ".ini"]
STALE_DAYS = 14                     # 進行中專案超過幾天沒異動就標出來

# ===== 5. 選項清單（下拉選單 / 驗證用，改這裡全站同步）=====
PROJECT_CATEGORIES = ["開發", "工具", "爬蟲", "AI", "學習"]
PROJECT_OWNERS     = ["自己", "前公司", "客戶"]
# ⚠️ 預設「未分類」一定要在清單裡（v0.1 設計漏掉，v0.2 補上）
PROJECT_STATUS     = ["未分類", "進行中", "暫停", "完成", "封存"]
PROJECT_STATUS_DEFAULT = "未分類"

# ⚠️ 優先順序全站統一 INTEGER：1 最高、2 中、3 低（v0.1 待辦是 TEXT 高/中/低，v0.2 統一）
PRIORITY_DEFAULT = 3
PRIORITY_LABELS  = {1: "1 高", 2: "2 中", 3: "3 低"}

TODO_STATUS        = ["待辦", "進行中", "完成", "取消"]
TODO_SOURCE_TYPES  = ["手動", "信件", "行程"]

EVENT_SOURCES      = ["google", "手動"]

MAIL_AI_CATEGORIES = ["需回覆", "待辦", "通知", "廣告", "其他"]
MAIL_IMPORTANCE    = ["高", "中", "低"]
MAIL_STATUS        = ["未處理", "已轉待辦", "已封存", "略過"]
MAIL_STATUS_DEFAULT = "未處理"
MAIL_ACTIONABLE_CATEGORIES = ["需回覆", "待辦"]   # 首頁「待處理信件」只看這兩類

# --- 信件規則（v0.3）---
MAIL_RULE_TYPES   = ["網域", "寄件者", "主旨關鍵字"]
MAIL_RULE_ACTIONS = ["無", "略過", "封存"]         # 命中後自動處理（只作用在「未處理」的信）
# 規則比對優先序：寄件者（最精確）> 網域 > 主旨關鍵字；同類型 id 小的先
MAIL_RULE_TYPE_ORDER = {"寄件者": 0, "網域": 1, "主旨關鍵字": 2}

# 分類來源（優先序：手動 > 規則 > Gmail 標籤 > AI，來源高的不會被低的覆蓋）
MAIL_SOURCES = ["手動", "規則", "內建", "Gmail標籤", "AI"]

# ⚠️ v0.9.1 內建規則：系統自動信（驗證碼、noreply、社群／求職平台動態）不需要回覆，也不該讓小模型猜。
# 7B 模型常把「語氣像邀請」的平台信判成「需回覆」，所以這類先用規則直接分成「通知」。
# 優先序：手動 > 你自己建的規則 > 內建 > Gmail 標籤 > AI。不想要某條就刪掉那一行；想自己加，直接加一行。
#   type：寄件者（比對 @ 前面的名稱，regex）／主旨（regex，不分大小寫）／網域（逗號分隔，含子網域）
MAIL_BUILTIN_RULES = [
    # --- v0.9.2：重要性 7B 分不出輕重，幾類「一看就知道」的信用規則定 ---
    {"name": "繳費／付款結果通知", "type": "主旨", "pattern": r"繳費結果|繳費成功|已繳費|扣款成功|付款成功|payment (?:received|successful|confirmation)|receipt",
     "category": "通知", "importance": "低", "reason": "只是告知付款結果，不需要處理"},
    {"name": "面試邀約", "type": "主旨", "pattern": r"邀請.{0,12}面試|面試(?:邀約|邀請|通知|時間|確認)|invit\w*.{0,30}interview|interview (?:invitation|schedule|request|confirmation)|schedule.{0,12}interview",
     "category": "需回覆", "importance": "高", "reason": "面試邀約，有時效、要盡快回覆"},
    {"name": "帳單／繳款截止", "type": "主旨", "pattern": r"(?:帳單|繳款|繳費|費用).{0,12}(?:截止|到期|期限|逾期)|(?:截止|到期|逾期).{0,8}(?:繳款|繳費)|payment (?:due|reminder)|bill (?:due|reminder)|overdue",
     "category": "待辦", "importance": "高", "reason": "有繳費截止日，過了可能產生費用或影響信用"},
    {"name": "驗證碼／一次性密碼", "type": "主旨", "pattern": r"驗證碼|verification code|one[- ]time (?:code|password)|\botp\b|security code|確認碼|登入驗證|passcode",
     "category": "通知", "importance": "低"},
    {"name": "系統寄件者（noreply 等）", "type": "寄件者", "pattern": r"^(?:no[-_.]?reply|do[-_.]?not[-_.]?reply|notifications?|mailer(?:-daemon)?|bounces?|alerts?|automated|system)(?:[-_.+].*)?$",
     "category": "通知", "importance": "中"},
    {"name": "社群／求職平台動態", "type": "網域", "pattern": "linkedin.com,facebookmail.com,paiza.jp,indeed.com,104.com.tw,1111.com.tw,twitter.com,x.com,instagram.com",
     "category": "通知", "importance": "低"},
]
# 主旨含這些字就不套內建規則，交給 AI 判斷（帳號安全類的信不能被內建規則壓成「低」）
MAIL_BUILTIN_SKIP_SUBJECT = r"安全性警示|安全警示|登入異常|異常登入|新增.{0,6}授權|密碼.{0,4}(?:變更|重設|已更改)|security alert|new sign-in|new login|password (?:changed|reset)|oauth|suspicious|unusual"

# ⚠️ Gmail 自己已經替信件貼了分類標籤，免費又準：沒有自訂規則命中時直接採用，不必問小模型
# 標籤 → (分類, 重要性)。想關掉某一條就刪掉那一行
GMAIL_LABEL_RULES = {
    "CATEGORY_PROMOTIONS": ("廣告", "低"),
    "CATEGORY_SOCIAL":     ("通知", "低"),
}

SYNC_TYPES = ["專案掃描", "Gmail", "日曆", "AI摘要"]

# ===== 6. Google API 設定（第一版只讀）=====
# ⚠️ 第一版只用 readonly 權限，不寄信、不改行程。要升級權限時，必須刪掉 token.json 重新授權
GOOGLE_CREDENTIALS_FILE = os.path.join(BASE_DIR, "secrets", "credentials.json")  # 從 Google Cloud 下載
GOOGLE_TOKEN_FILE       = os.path.join(BASE_DIR, "secrets", "token.json")        # 授權後自動產生
GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/calendar.readonly",
]

# ===== 7. Gmail 同步設定 =====
GMAIL_SYNC_DAYS    = 7              # 只抓收件匣最近幾天
GMAIL_MAX_MESSAGES = 200            # 單次同步上限
GMAIL_QUERY_TEMPLATE = "in:inbox newer_than:{days}d"
GMAIL_SNIPPET_LEN  = 200            # 片段最多存幾個字（信件不存全文）

# ===== 8. Google 日曆同步設定 =====
CALENDAR_PAST_DAYS   = 7            # 往前抓幾天
CALENDAR_FUTURE_DAYS = 60           # 往後抓幾天
CALENDAR_MAX_EVENTS  = 500          # 每個日曆單次上限

# ===== 9. 本地模型設定（v0.7.2：可同時設定多個引擎，依序嘗試；全部連不上才用 Claude API）=====
# 用法：下面這張表列出常見的本地模型工具，預設只開 LM Studio。
#   想用別的：不用改這張表，在 config_local.py 寫 AI_PROVIDER_OVERRIDES（見下方範例），把 enabled 改 True、model 改成你的模型。
#   優先順序：表裡的順序（或用 AI_PROVIDER_ORDER 指定）；前一個連不上／回空字串就換下一個。
# 每個引擎欄位：
#   name      顯示名稱（也是 OVERRIDES／ORDER 用的名字）
#   type      "openai"＝OpenAI 相容（/v1/models、/v1/chat/completions，LM Studio／llama.cpp／vLLM／Jan… 都是）
#             "ollama"＝Ollama 原生（/api/tags、/api/chat）
#   base_url  服務位址。openai 類型沒寫 /v1 會自動補；ollama 類型寫了 /v1 會自動拿掉。
#             別台電腦的模型：填那台的區網位址，例如 "http://192.168.1.20:11434"
#   model     模型名稱。留空 "" ＝ 自動用該服務回報的第一個模型。Ollama 的名字長這樣："qwen2.5:7b"
#   enabled   是否啟用（False 的完全不會連線）
#   api_key   需要金鑰的服務才填（⚠️ 請放 config_local.py，不要寫在這裡）
# ⚠️ 不要選 thinking 模型（Qwen3、DeepSeek-R1…）：會回空字串或把思考過程塞進答案；空字串會自動換下一個引擎。
AI_PROVIDERS = [
    {"name": "LM Studio",           "type": "openai", "base_url": "http://localhost:1234/v1",  "model": "qwen2.5-7b-instruct", "enabled": True},
    {"name": "Ollama",              "type": "ollama", "base_url": "http://localhost:11434",    "model": "qwen2.5:7b",          "enabled": False},
    {"name": "llama.cpp",           "type": "openai", "base_url": "http://localhost:8080/v1",  "model": "",                    "enabled": False},
    {"name": "vLLM",                "type": "openai", "base_url": "http://localhost:8000/v1",  "model": "",                    "enabled": False},
    {"name": "Jan",                 "type": "openai", "base_url": "http://localhost:1337/v1",  "model": "",                    "enabled": False},
    {"name": "KoboldCpp",           "type": "openai", "base_url": "http://localhost:5001/v1",  "model": "",                    "enabled": False},
    {"name": "text-generation-webui", "type": "openai", "base_url": "http://localhost:5000/v1", "model": "",                   "enabled": False},
    {"name": "GPT4All",             "type": "openai", "base_url": "http://localhost:4891/v1",  "model": "",                    "enabled": False},
    {"name": "自訂（OpenAI 相容）",   "type": "openai", "base_url": "http://localhost:9999/v1",  "model": "",                    "enabled": False},
]
# 只改你要改的欄位（寫在 config_local.py）。名字對得上就合併進上面那一項；名字是新的就當成一個新引擎（要寫 type、base_url）。
#   AI_PROVIDER_OVERRIDES = {
#       "Ollama":    {"enabled": True, "model": "qwen2.5:7b"},
#       "LM Studio": {"enabled": False},
#       "公司那台 GPU": {"type": "ollama", "base_url": "http://192.168.1.20:11434", "model": "qwen2.5:14b"},
#   }
#   AI_PROVIDER_ORDER = ["Ollama", "LM Studio"]       # 想先用誰；沒列到的排在後面
AI_PROVIDER_OVERRIDES = {}
AI_PROVIDER_ORDER     = []
LM_TIMEOUT            = 2           # 偵測連線的 timeout（秒）
AI_CALL_TIMEOUT       = 60          # 呼叫模型回答的 timeout（秒），本地模型第一次載入可能要久一點
AI_OFFLINE_RETRY_SEC  = 15          # 偵測到某個引擎連不上後，這幾秒內不再重試它（連續分析很多封信時不要每封都等 timeout）
LM_STATUS_REFRESH_SEC = 10          # 側邊欄／頁面顯示的連線狀態，幾秒內不重複偵測（也可按「重新偵測」）

# ===== 10. Claude API 設定（fallback）=====
CLAUDE_API_KEY    = os.getenv("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL      = "claude-sonnet-4-20250514"
CLAUDE_MAX_TOKENS = 1000

# ===== 11. AI 共用設定 =====
AI_MAX_TOKENS    = 2000
AI_TEMPERATURE   = 0.7
AI_SYSTEM_PROMPT = "你是一個專業助理，請用繁體中文回答。"
MAIL_AI_BATCH_LIMIT = 30            # 每次「AI 摘要」最多處理幾封，避免本地模型跑太久

# ===== 12. 私人秘書（今天頁）設定 v0.4 =====
OWNER_NAME               = ""       # 秘書問候用的稱呼，空白就只說「早安」（只顯示在畫面，不會送進任何 AI Prompt）
SECRETARY_MAX_ITEMS      = 6        # 「建議先處理」最多列幾項
SECRETARY_SOON_MINUTES   = 60       # 下一場行程幾分鐘內算「快到了」（標紅）
SECRETARY_MAIL_OLD_DAYS  = 3        # 需回覆／待辦信件放超過幾天就提醒
SECRETARY_TODO_SOON_DAYS = 7        # 「本週到期」看未來幾天
SECRETARY_SYNC_STALE_HRS = 24       # 同步資料超過幾小時沒更新就提醒

# ===== 13. LINE 推播設定 v0.5（建議用你自己建的個人專用 Bot，不要共用對外的 Bot）=====
# 用途：workhub 自動把「晨間簡報／行程快到／緊急事項」推播到你的 LINE。只推不收，不需要 webhook、不需要 tunnel。
# ⚠️ 取得方式：LINE Developers → 你的 Messaging API channel
#    - Channel access token（long-lived）→ 填 LINE_CHANNEL_TOKEN
#    - 你自己的 userId（Basic settings 最下面「Your user ID」，U 開頭 33 碼）→ 填 LINE_USER_ID
#    - 還要先用手機把這個 Bot 加為好友，Push 才送得到
# ⚠️ 真實 token 三種放法（擇一，優先序：config_local.py > 環境變數 > 直接填在這裡）：
#    ① 建 config_local.py（已被 .gitignore 排除，上傳 GitHub 不會洩漏）寫上 LINE_CHANNEL_TOKEN = "..."（建議）
#    ② 設環境變數 LINE_CHANNEL_TOKEN / LINE_USER_ID（EC2 或工作排程器用）
#    ③ 直接填在下面（⚠️ 之後要上傳 GitHub 前務必清掉）
LINE_ENABLED       = False          # 總開關；False 時 notify_run.py 只會預覽、不會發送
LINE_DRY_RUN       = True           # True＝只印出「會發什麼」不真的送（第一次先用這個確認內容）
LINE_CHANNEL_TOKEN = os.getenv("LINE_CHANNEL_TOKEN", "")
LINE_USER_ID       = os.getenv("LINE_USER_ID", "")
LINE_PUSH_URL      = "https://api.line.me/v2/bot/message/push"
LINE_TIMEOUT       = 10             # 呼叫 LINE 的 timeout（秒）
LINE_MAX_CHARS     = 1800           # 單則訊息字數上限（LINE 硬上限 5000，留餘裕）

LINE_MORNING_ENABLED   = True       # 晨間簡報
LINE_MORNING_TIME      = "08:30"    # 每天幾點後第一次執行時發送（當天只發一次）
LINE_EVENT_ENABLED     = True      # 行程快到提醒
LINE_EVENT_REMIND_MIN  = 30         # 行程開始前幾分鐘提醒
LINE_URGENT_ENABLED    = True       # 緊急事項（逾期待辦、高重要信件）
LINE_QUIET_START       = "22:00"    # 安靜時段開始（這段時間完全不發）
LINE_QUIET_END         = "07:00"    # 安靜時段結束
LINE_INCLUDE_MAIL_SUBJECT = False   # ⚠️ 隱私：False＝只說「有 N 封高重要信件」，不把信件主旨送進 LINE
LINE_MAX_FAILS_PER_KEY = 3          # 同一則訊息當天失敗幾次就不再重試（避免額度或 token 錯誤時狂打）

# ===== 14. 記事與提醒 v0.7（記事可以帶提醒時間＝小鬧鐘，同時出現在行程頁與今天頁）=====
# 提醒怎麼響：背景執行 notify_run.py（--loop 或排程器）時，時間到就推 LINE；網頁開著時今天頁也會顯示
NOTE_REPEATS         = ["不重複", "每天", "平日", "每週", "每月"]   # 每週＝同一個星期幾；每月＝同一天（沒有 31 號的月份取月底）
NOTE_REMINDER_STATUS = ["無", "待響", "已響", "完成", "已過期"]       # 無＝沒設提醒；已響＝響過等你確認；已過期＝太久沒響成（見 NOTE_MISSED_HOURS）
NOTE_DEFAULT_TIME    = "09:00"      # 快速輸入只說日期沒說幾點（例如「明天 繳費」）時用這個時間
NOTE_SNOOZE_MIN      = 10           # 「貪睡」預設延後幾分鐘
NOTE_REMIND_ENABLED  = True         # 記事提醒推播總開關（LINE_ENABLED 還是要開才會真的送）
NOTE_IGNORE_QUIET    = True         # ⚠️ True＝你自己設的提醒不受 LINE 安靜時段限制（時間是你刻意選的）；睡覺怕吵就改 False
NOTE_TITLE_IN_LINE   = True         # 提醒訊息是否帶記事標題（標題是你自己寫的；False＝只說「有一則記事提醒」）
NOTE_MISSED_HOURS    = 24           # 提醒時間過了很久才補響（電腦關機等）：超過這麼多小時就標「已過期」不再補送

# ===== 15. AI 秘書總結（v0.7.3）=====
AI_SUMMARY_LOCAL_ONLY    = True     # ⚠️ True＝只用本地模型，資料（含記事全文）絕不送雲端；改 False 才允許退到 Claude API
AI_SUMMARY_NOTE_CHARS    = 200      # 每則記事最多給模型看幾個字（內容太長會拖慢本地模型）
AI_SUMMARY_MAX_TODOS     = 15       # 最多給模型幾筆待辦
AI_SUMMARY_MAX_NOTES     = 8        # 最多給模型幾則記事（釘選＋近期有提醒的）
AI_SUMMARY_EVENT_DAYS    = 3        # 行程與記事提醒往後看幾天
AI_SUMMARY_TEMPERATURE   = 0.3      # 低一點，少亂編
AI_SUMMARY_SYSTEM_PROMPT = (
    "你是使用者的私人工作秘書。只能根據我提供的資料回答。\n"
    "規則：\n"
    "1. 理由只能引用資料裡寫的事實：到期日、逾期、優先順序、專案的「下一步」、最後異動日期、行程、記事提醒。\n"
    "2. 禁止推測：不要說「通常」「可能」「應該會影響」，不要談資料裡沒有的平台、人或後果。\n"
    "3. 如果統計顯示沒有逾期、沒有今天到期、沒有行程，就直接說「今天沒有急件」，再建議從哪個專案的下一步開始（用資料裡寫的下一步）。\n"
    "4. 最多 2 句話，繁體中文，口語、直接，不要客套、不要條列。\n"
    "範例（資料：逾期 1 筆「報價單」，今天行程 0）：先處理已逾期的「報價單」。今天沒有行程，可以整段時間做。"
)

# ===== 99. 本機覆蓋（config_local.py，不上版控）=====
# 放真實 token、個人路徑、個人稱呼等。有這個檔案就用它的值蓋過上面的預設
try:
    from config_local import *   # noqa: F401,F403
except ImportError:
    pass
