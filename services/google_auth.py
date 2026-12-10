# services/google_auth.py - Google OAuth（Gmail + Calendar 共用同一份 token，第一版只讀）
#
# 第一次使用：
#   1. Google Cloud Console 建專案 → 啟用 Gmail API 與 Google Calendar API
#   2. OAuth 同意畫面（外部、測試中，把自己的 Gmail 加進測試使用者）
#   3. 建立憑證 → 「電腦版應用程式」→ 下載 JSON，存成 secrets/credentials.json
#   4. 在頁面按「同步」→ 瀏覽器跳出授權 → 產生 secrets/token.json
# ⚠️ 要換權限（例如之後要寄信）時，必須刪掉 token.json 重新授權

import os

from config import GOOGLE_CREDENTIALS_FILE, GOOGLE_TOKEN_FILE, GOOGLE_SCOPES


class GoogleAuthError(Exception):
    """授權相關錯誤，訊息可直接顯示給使用者"""


# ===== 1. 狀態檢查（頁面用來決定按鈕與提示）=====
def google_status() -> dict:
    """回傳 {"has_credentials": bool, "has_token": bool, "ready": bool, "message": str}"""
    has_cred = os.path.exists(GOOGLE_CREDENTIALS_FILE)
    has_token = os.path.exists(GOOGLE_TOKEN_FILE)
    if not has_cred and not has_token:
        msg = "尚未設定 Google：請把 credentials.json 放進 secrets/ 資料夾"
    elif has_cred and not has_token:
        msg = "已有 credentials.json，第一次同步時會跳出瀏覽器要你授權"
    else:
        msg = "Google 已授權（只讀）"
    return {"has_credentials": has_cred, "has_token": has_token,
            "ready": has_token, "message": msg}


# ===== 2. 取得憑證 =====
def get_credentials():
    """
    取得 Google 憑證：token 有效就用；過期就刷新；沒有就跳出瀏覽器授權。
    套件在函數內才 import，沒裝 Google 套件時其他功能（專案、待辦）仍可使用。
    """
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError as e:
        raise GoogleAuthError(
            "缺少 Google 套件，請執行：pip install google-api-python-client "
            "google-auth-oauthlib google-auth-httplib2 -i https://pypi.tuna.tsinghua.edu.cn/simple"
        ) from e

    creds = None
    if os.path.exists(GOOGLE_TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(GOOGLE_TOKEN_FILE, GOOGLE_SCOPES)

    if creds and creds.valid:
        return creds

    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            _save_token(creds)
            return creds
        except Exception:
            # refresh token 失效（被撤銷或太久沒用），退回重新授權
            creds = None

    if not os.path.exists(GOOGLE_CREDENTIALS_FILE):
        raise GoogleAuthError(f"找不到 {GOOGLE_CREDENTIALS_FILE}，請從 Google Cloud 下載 OAuth 憑證")

    flow = InstalledAppFlow.from_client_secrets_file(GOOGLE_CREDENTIALS_FILE, GOOGLE_SCOPES)
    creds = flow.run_local_server(port=0)        # 會開瀏覽器，授權完自動關閉
    _save_token(creds)
    return creds


def _save_token(creds):
    os.makedirs(os.path.dirname(GOOGLE_TOKEN_FILE), exist_ok=True)
    with open(GOOGLE_TOKEN_FILE, "w", encoding="utf-8") as f:
        f.write(creds.to_json())


# ===== 3. 建立 API 服務物件 =====
def build_service(name: str, version: str):
    """name/version 例如 ('gmail','v1')、('calendar','v3')"""
    from googleapiclient.discovery import build
    # cache_discovery=False：避免舊版套件在 Windows 寫 cache 檔的警告
    return build(name, version, credentials=get_credentials(), cache_discovery=False)
