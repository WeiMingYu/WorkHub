# Contributing / 貢獻指南

Thanks for helping! 歡迎擴充自己的功能。

## Setup

```bash
pip install -r requirements.txt -r requirements-dev.txt
cp config_local.py.example config_local.py
python tests/run_all.py          # all green before you open a PR
```

Tests run on a temporary database (`WORKHUB_DB_PATH`) with fake services — they never touch your real data.

## Conventions / 慣例

- 4 spaces, no tabs. Section comments look like `# ===== 1. 標題 =====`.
- All settings in `config.py` (with a short comment); personal values only in `config_local.py`.
- Streamlit pages follow a fixed order: **說明 → 功能列（buttons always visible, use `disabled`）→ 篩選 → 資料列表 → 處理選取 → 已選取提示 → 分隔線 → 沒選取就 return → 表單**. See `pages/p3_todos.py` as the template.
- All UI state lives in `st.session_state`; routing is a sidebar radio (no native multipage).
- DB schema first: add tables/columns in `database/db_schema.py`. New columns on existing tables go through `_ensure_columns()` so old databases upgrade in place.
- Never put tokens, e-mail content or personal data in code, tests or docs.
- Add or update a `tests/check_*.py` for behavior you change.

## Extension points / 擴充點

### 1. A new notification channel (Telegram, e-mail, Discord…)

`services/notifiers.py` — implement `send(text) -> (ok, error)` and expose `name` and `mode`:

```python
class TelegramNotifier:
    name = "Telegram"
    mode = "telegram"          # anything except "dry"; "dry" means "preview only"

    def __init__(self, token, chat_id):
        self.token, self.chat_id = token, chat_id

    def send(self, text):
        ...                    # call the API; return (True, "") or (False, "reason")
```

Then return it from `get_notifier()` when your settings (add them to `config.py`) are complete. `services/notify_jobs.py` decides *what* to send and de-duplicates via the `通知紀錄` table, so a new channel needs no other change.

### 2. A new page

1. Create `pages/p8_yourpage.py` with a `render()` function (follow the page order above).
2. Import it in `main.py` and add one line to `PAGES`, e.g. `"🧩 Your page": p8_yourpage.render`.
3. Add a `check_*.py` (see `tests/check_pages_load.py`).

### 3. A new secretary suggestion

`services/secretary.py` → `gather()` collects facts from the DB, `build_briefing()` turns them into items via `add(level, icon, text, page, filters, button, safe=...)`.
Pass `safe=` a version of the text **without personal content** (it is what LINE sends by default).

### 4. A new mail-classification source

`services/mail_rules.py` → `classify_without_ai()` returns a dict (`category, importance, source, reason, rule_id, action, summary_note`) or `None` to hand the mail to the AI. Add your source name to `MAIL_SOURCES` in `config.py` and to `SOURCE_RANK` in `mail_rules.py` (lower rank = harder to overwrite).

## Pull requests

Small and focused. Describe what you changed and how you tested it. Real-world reports (Google OAuth, LM Studio output, LINE delivery) are very welcome as issues.
