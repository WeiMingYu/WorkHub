# services/mail_stats.py - 信件計量表的資料：KPI、分類／重要性分佈、每日收信趨勢
# 只負責查詢與整理，不碰畫面；頁面（p5_mails）拿去畫圖。

from datetime import timedelta

import pandas as pd

from config import MAIL_AI_CATEGORIES, MAIL_IMPORTANCE, MAIL_ACTIONABLE_CATEGORIES, DATE_FORMAT
from database.db import query_df, query_one
from modules.timeutil import now_local, today_str, days_since

UNANALYZED = "未分析"
CATEGORY_ORDER = MAIL_AI_CATEGORIES + [UNANALYZED]        # 圖表固定順序（顏色跟著類別走，不跟著排名）
IMPORTANCE_ORDER = MAIL_IMPORTANCE + [UNANALYZED]


# ===== 1. KPI 計量卡 =====
def kpi() -> dict:
    """
    回傳：
      pending        未處理封數
      need_reply     未處理且分類為「需回覆」
      high           未處理且重要性「高」
      analyzed       已分析（AI摘要 不為空）封數
      total          全部封數
      today          今天收到
      oldest_days    「需回覆／待辦」未處理中，最久那封收到幾天了（沒有就 None）
    """
    marks = ",".join("?" * len(MAIL_ACTIONABLE_CATEGORIES))
    row = query_one(
        f"""SELECT
              COUNT(*)                                                           AS total,
              SUM(CASE WHEN AI摘要 IS NOT NULL THEN 1 ELSE 0 END)                 AS analyzed,
              SUM(CASE WHEN 處理狀態 = '未處理' THEN 1 ELSE 0 END)                  AS pending,
              SUM(CASE WHEN 處理狀態 = '未處理' AND AI分類 = '需回覆' THEN 1 ELSE 0 END) AS need_reply,
              SUM(CASE WHEN 處理狀態 = '未處理' AND 重要性 = '高' THEN 1 ELSE 0 END)     AS high,
              SUM(CASE WHEN substr(收信時間,1,10) = ? THEN 1 ELSE 0 END)           AS today,
              MIN(CASE WHEN 處理狀態 = '未處理' AND AI分類 IN ({marks}) THEN 收信時間 END) AS oldest
            FROM 信件摘要""",
        (today_str(), *MAIL_ACTIONABLE_CATEGORIES),
    )
    return {
        "total": row["total"] or 0, "analyzed": row["analyzed"] or 0,
        "pending": row["pending"] or 0, "need_reply": row["need_reply"] or 0,
        "high": row["high"] or 0, "today": row["today"] or 0,
        "oldest_days": days_since(row["oldest"]) if row["oldest"] else None,
    }


# ===== 2. 分類／重要性分佈 =====
def _scope_where(only_pending: bool) -> str:
    return "WHERE 處理狀態 = '未處理'" if only_pending else ""


def distribution(only_pending: bool = True) -> dict:
    """
    回傳 {"category": {分類: 封數}, "importance": {重要性: 封數}}，
    key 依固定順序，沒有的補 0；還沒分析的歸「未分析」。
    """
    where = _scope_where(only_pending)
    cat = query_df(f"SELECT COALESCE(AI分類, '{UNANALYZED}') AS k, COUNT(*) AS n FROM 信件摘要 {where} GROUP BY k")
    imp = query_df(f"SELECT COALESCE(重要性, '{UNANALYZED}') AS k, COUNT(*) AS n FROM 信件摘要 {where} GROUP BY k")
    to_dict = lambda df, order: {k: int(df.loc[df["k"] == k, "n"].sum()) for k in order}
    return {"category": to_dict(cat, CATEGORY_ORDER), "importance": to_dict(imp, IMPORTANCE_ORDER)}


# ===== 3. 每日收信趨勢 =====
def daily_trend(days: int = 7) -> pd.DataFrame:
    """
    最近 days 天（含今天）每天收幾封，依分類堆疊。
    回傳 DataFrame：index = 日期字串 YYYY-MM-DD（每天都有，沒信補 0），欄位 = CATEGORY_ORDER。
    """
    end = now_local().date()
    dates = [(end - timedelta(days=i)).strftime(DATE_FORMAT) for i in range(days - 1, -1, -1)]
    df = query_df(
        f"""SELECT substr(收信時間,1,10) AS d, COALESCE(AI分類, '{UNANALYZED}') AS k, COUNT(*) AS n
            FROM 信件摘要 WHERE substr(收信時間,1,10) >= ? GROUP BY d, k""",
        (dates[0],),
    )
    out = pd.DataFrame(0, index=dates, columns=CATEGORY_ORDER)
    for _, r in df.iterrows():
        if r["d"] in out.index and r["k"] in out.columns:
            out.loc[r["d"], r["k"]] += int(r["n"])
    return out
