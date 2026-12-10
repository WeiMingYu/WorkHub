把 Google OAuth 憑證放這裡：

  secrets/credentials.json   ← 從 Google Cloud Console 下載（OAuth「電腦版應用程式」）
  secrets/token.json         ← 第一次授權後自動產生，不用手動建

⚠️ 這個資料夾已在 .gitignore，絕對不要上版控。
⚠️ 第一版只用 readonly 權限。要換權限時，刪掉 token.json 重新授權。

取得 credentials.json：
  1. https://console.cloud.google.com 建立專案
  2. 「API 和服務」→「程式庫」→ 啟用 Gmail API 與 Google Calendar API
  3. 「OAuth 同意畫面」→ 外部、測試中 → 把自己的 Gmail 加進「測試使用者」
  4. 「憑證」→ 建立憑證 → OAuth 用戶端 ID → 應用程式類型選「電腦版應用程式」→ 下載 JSON
