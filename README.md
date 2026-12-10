# workhub

**English** · [繁體中文](#繁體中文)

A personal "secretary" dashboard built with Streamlit + SQLite. It pulls your **projects** (scanned from a folder), **to-dos**, **calendar** and **Gmail** into one screen, tells you what to do first, and can push a morning briefing to **LINE**.

> ⚠️ The UI is currently in **Traditional Chinese** only. Code comments and docs are mostly Traditional Chinese too. Translations and i18n contributions are welcome.

## Features

- **Today = your secretary** – greeting, one-line summary, and a prioritized "do this first" list (🔴 urgent / 🟡 heads-up / 🟢 when you have a minute) with one-click jump-to-page.
- **Projects** – scans a root folder for projects (CLAUDE.md / .git / main.py …), reads completion %, last commit, last change; stale projects get flagged. Manual fields are never overwritten by scans.
- **To-dos / Events** – CRUD pages; mails and events can be turned into to-dos.
- **Gmail (read-only) + analysis** – three layers: *your rules* → *Gmail's own Promotions/Social labels* → *a local LLM (LM Studio, Ollama, llama.cpp, …)*, with a "why" for every decision. Manual edits are never overwritten.
- **Mail dashboard** – KPI cards, category/importance charts, daily trend.
- **Google Calendar (read-only)** sync.
- **Notes with built-in alarms** – jot a line like `tomorrow 9:00 standup` (in Chinese, e.g. 「明天 9:00 開會」/「30 分鐘後 倒垃圾」/「每週一 10點 週會」); a time in the text becomes a reminder. Repeat daily / weekdays / weekly / monthly, snooze, pin, tag, search, turn into a to-do. Reminders show on the Events and Today pages and are pushed to LINE when `notify_run.py` is running.
- **LINE push (optional)** – morning briefing, "event in 30 min" reminder, urgent items; quiet hours, de-duplication, and a privacy default (mail subjects are *not* sent to LINE).

## Quick start

```bash
git clone <your-fork-url> workhub && cd workhub
pip install -r requirements.txt
cp config_local.py.example config_local.py     # then edit it (this file is git-ignored)
python -m streamlit run main.py                # http://localhost:8510
```

1. **Config** – everything lives in `config.py`; put *your* values (scan folder, your name, tokens) in `config_local.py`, which overrides `config.py` and is never committed.
2. **Google (optional)** – create an OAuth *desktop app* credential in Google Cloud, enable the Gmail API and Google Calendar API, add yourself as a test user, and save the JSON as `secrets/credentials.json`. Scopes are **read-only**. See `secrets/README.txt`. Each user needs their own credentials.
3. **Local LLM (optional)** – start [LM Studio](https://lmstudio.ai/) with a chat model (default `qwen2.5-7b-instruct`; avoid "thinking" models) and its local server on port 1234. Prefer Ollama, llama.cpp, vLLM, Jan…? They are pre-listed in `AI_PROVIDERS`; just enable them via `AI_PROVIDER_OVERRIDES` in `config_local.py` (see the example file). Several can be enabled at once and are tried in order; the sidebar shows which are connected. You can also change all of this in the **⚙️ Settings** page (no file editing). The same page holds your profile (your mailboxes, VIP senders, work hours and habits) so the assistant knows who you are: VIP mail is raised to high importance, cc-only mail is toned down, and push notifications respect your work days and hours. Without it, rules and Gmail labels still work; a Claude API key (`ANTHROPIC_API_KEY`) is used as a fallback if set.
4. **LINE (optional)** – create your **own** Messaging API channel, add the bot as a friend, then in `config_local.py` set `LINE_CHANNEL_TOKEN`, `LINE_USER_ID`, `LINE_ENABLED = True`, `LINE_DRY_RUN = False`. Try it first with:
   ```bash
   python notify_run.py --preview     # show today's morning briefing text
   python notify_run.py --dry-run     # show what would be sent (no network)
   python notify_run.py --test        # send a test message
   python notify_run.py --sync        # sync Gmail/Calendar, then notify (run this from a scheduler every 10–15 min)
   ```

## Privacy

- Gmail and Calendar are **read-only**; no mail body is stored (only sender, subject, a ~200-char snippet).
- Only sender / subject / snippet / Gmail labels are given to the AI. With LM Studio nothing leaves your machine.
- LINE messages contain mail **counts**, not subjects, unless you set `LINE_INCLUDE_MAIL_SUBJECT = True`. Note reminders include the note title (you wrote it); set `NOTE_TITLE_IN_LINE = False` to send only "you have a note reminder".
- `secrets/`, `config_local.py` and `*.db` are git-ignored. **Never commit tokens.**

## Tests

```bash
pip install -r requirements-dev.txt
python tests/run_all.py        # or: pytest tests/
```

Tests use a temporary database and fake Google/LINE services; they never touch your real data or the network. Real-account behavior (Google OAuth, Gmail, LM Studio output quality, LINE delivery) depends on your environment — please open an issue if something differs.

## Extending

See [CONTRIBUTING.md](CONTRIBUTING.md): add a notification channel (Telegram, e-mail…), add a page, or add a secretary suggestion.

## License

[MIT](LICENSE)

---

<a id="繁體中文"></a>

# 繁體中文

[English](#workhub)

**workhub 個人工作管理台**：用 Streamlit + SQLite 做的「私人秘書」儀表板。把**專案**（掃資料夾）、**待辦**、**行事曆**、**Gmail** 收在同一個畫面，告訴你今天先做什麼，還能把晨間簡報推到 **LINE**。

## 功能

- **今天＝私人秘書**：問候、一句話總結、依緊急度排序的「建議先處理」（🔴 緊急／🟡 注意／🟢 順手），點按鈕直接跳到對應頁面並帶好篩選。
- **專案**：掃描指定資料夾找專案，讀完成度、最後 commit、最後異動；太久沒動會標示。掃描不會覆蓋你手動填的欄位。
- **待辦／行程**：標準增修刪；信件與行程可一鍵轉待辦。
- **Gmail（唯讀）＋分析**：三層判斷——**你的規則 → Gmail 自己的促銷／社交標籤 → 本地 LLM（LM Studio）**，每封信都有判斷理由；你手動改過的不會被覆蓋。
- **信件計量表**：KPI 卡、分類／重要性分佈圖、每日收信趨勢。
- **Google 日曆（唯讀）** 同步。
- **記事＋小鬧鐘**：打一句話就記下來，例如「明天 9:00 開會」「30 分鐘後 倒垃圾」「每週一 10點 週會」，句子裡有時間就自動設成提醒；可重複（每天／平日／每週／每月）、貪睡、釘選、標籤、搜尋、一鍵轉待辦。提醒會顯示在行程頁與今天頁，`notify_run.py` 開著時到點推 LINE。
- **LINE 推播（選用）**：晨間簡報、行程前 30 分鐘提醒、緊急事項、記事提醒；有安靜時段、去重、隱私預設（信件主旨**不會**送進 LINE）。

## 快速開始

```bash
git clone <你的 fork 網址> workhub && cd workhub
pip install -r requirements.txt
cp config_local.py.example config_local.py     # 再編輯它（此檔已被 .gitignore 排除）
python -m streamlit run main.py                # http://localhost:8510
```

1. **設定**：所有設定集中在 `config.py`；你自己的值（掃描資料夾、稱呼、token）放 `config_local.py`，它會覆蓋 `config.py` 且不會被上傳。
2. **Google（選用）**：到 Google Cloud 建立 OAuth「電腦版應用程式」憑證，啟用 Gmail API 與 Google Calendar API，把自己加入測試使用者，下載的 JSON 存成 `secrets/credentials.json`。權限只有**唯讀**，詳見 `secrets/README.txt`。每個人要用自己的憑證。
3. **本地 LLM（選用）**：開 [LM Studio](https://lmstudio.ai/)，載入對話模型（預設 `qwen2.5-7b-instruct`，不要用會「思考」的模型），啟動 Local Server（port 1234）。想用 Ollama、llama.cpp、vLLM、Jan 等？`config.py` 的 `AI_PROVIDERS` 已列好，在 `config_local.py` 用 `AI_PROVIDER_OVERRIDES` 把 `enabled` 改成 True 即可（見範例檔）；可同時啟用多個，依序嘗試，側邊欄會顯示各引擎連線狀態；也可以直接在側邊欄的 **⚙️ 設定** 頁用畫面改，不用編輯檔案。同一頁也有你的個人資料（我的信箱、重要的人、作息、工作習慣），讓秘書認識你：重要的人的信自動拉到「高」、只是副本的信降一級、推播遵守你的上下班與工作日。沒開也能用規則與 Gmail 標籤分類；有設 `ANTHROPIC_API_KEY` 時會退而使用 Claude API。
4. **LINE（選用）**：建立**你自己的** Messaging API channel 並把 Bot 加為好友，在 `config_local.py` 填 `LINE_CHANNEL_TOKEN`、`LINE_USER_ID`，並設 `LINE_ENABLED = True`、`LINE_DRY_RUN = False`。建議先試：
   ```bash
   python notify_run.py --preview     # 看今天的晨間簡報文字
   python notify_run.py --dry-run     # 看「會發什麼」（不連網）
   python notify_run.py --test        # 發一則測試訊息
   python notify_run.py --sync        # 先同步 Gmail／日曆再通知（用工作排程器每 10～15 分鐘跑）
   ```

## 隱私

- Gmail 與日曆都是**唯讀**；不存信件全文（只存寄件者、主旨、約 200 字片段）。
- 只有寄件者／主旨／片段／Gmail 標籤會交給 AI；用 LM Studio 時資料不出你的電腦。
- LINE 訊息只有信件**封數**，除非你把 `LINE_INCLUDE_MAIL_SUBJECT` 設成 `True`。記事提醒會帶記事標題（那是你自己寫的）；不想帶就把 `NOTE_TITLE_IN_LINE` 設成 `False`。
- `secrets/`、`config_local.py`、`*.db` 都已被 git 排除。**絕對不要把 token 上傳。**

## 測試

```bash
pip install -r requirements-dev.txt
python tests/run_all.py        # 或：pytest tests/
```

測試使用暫存資料庫與假的 Google／LINE 服務，不會動你的真實資料，也不連網。真實帳號的行為（Google 授權、Gmail、LM Studio 分類品質、LINE 實際送達）取決於你的環境，遇到差異歡迎開 issue。

## 擴充

見 [CONTRIBUTING.md](CONTRIBUTING.md)：新增通知管道（Telegram、Email…）、新增頁面、新增秘書建議。

## 授權

[MIT](LICENSE)
