# services/notifiers.py - 通知管道（v0.5）
# 目前有兩個實作：LineNotifier（真的推播）、DryRunNotifier（只預覽、不送）。
# 想接 Telegram／Email／Discord：照 send(text) -> (ok, error) 的介面再寫一個類別，在 get_notifier() 加一行即可。

import requests

import config


class DryRunNotifier:
    """模擬：不連網路，只把「會發什麼」記下來。第一次用、或沒填 token 時使用"""
    name = "模擬"
    mode = "dry"

    def __init__(self, reason: str = ""):
        self.reason = reason
        self.sent = []

    def send(self, text: str):
        self.sent.append(text)
        return True, ""


class LineNotifier:
    """LINE Messaging API 的 Push（只推給你自己的 userId）"""
    name = "LINE"
    mode = "line"

    def __init__(self, token: str, user_id: str, url: str = None, timeout: int = None, post=None):
        self.token = token
        self.user_id = user_id
        self.url = url or config.LINE_PUSH_URL
        self.timeout = timeout or config.LINE_TIMEOUT
        self._post = post or requests.post          # 測試時可注入假的 post

    def send(self, text: str):
        text = text[: config.LINE_MAX_CHARS]
        try:
            resp = self._post(
                self.url,
                headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
                json={"to": self.user_id, "messages": [{"type": "text", "text": text}]},
                timeout=self.timeout,
            )
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"
        if resp.status_code == 200:
            return True, ""
        hint = {401: "token 錯誤或過期", 403: "沒有權限（Bot 是否已加為好友？）",
                429: "超過本月推播額度或太頻繁"}.get(resp.status_code, "")
        body = (getattr(resp, "text", "") or "")[:200]
        return False, f"HTTP {resp.status_code} {hint} {body}".strip()


def get_notifier(force_dry: bool = False):
    """回傳 (notifier, 說明)。需要 ENABLED、非 DRY_RUN、token 與 userId 都有，才會真的送"""
    if force_dry:
        return DryRunNotifier("指定模擬"), "模擬（--dry-run）"
    if not config.LINE_ENABLED:
        return DryRunNotifier("LINE_ENABLED=False"), "模擬：LINE_ENABLED 為 False"
    if config.LINE_DRY_RUN:
        return DryRunNotifier("LINE_DRY_RUN=True"), "模擬：LINE_DRY_RUN 為 True（確認內容後改 False）"
    if not config.LINE_CHANNEL_TOKEN or not config.LINE_USER_ID:
        return DryRunNotifier("缺 token/userId"), "模擬：還沒填 LINE_CHANNEL_TOKEN 或 LINE_USER_ID"
    return LineNotifier(config.LINE_CHANNEL_TOKEN, config.LINE_USER_ID), "LINE（真實發送）"
