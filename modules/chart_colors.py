# modules/chart_colors.py - 圖表顏色：類別固定顏色，顏色跟著「類別」走，不跟著排名或篩選
# 色票來自 dataviz 規範的參考色票，已用 validate_palette 驗證（前 5 個 slot，相鄰配對）：
#   淺色 / 深色模式：色盲分離、一般視力差距、亮度範圍皆 PASS；
#   淺色模式有三個色（aqua／yellow／magenta）對比 < 3:1 → 規範要求「要有可見數字或資料表檢視」，
#   所以信件頁每張圖旁邊都有數字（KPI 卡）與「資料表檢視」。
# 「未分析」不是一個類別而是缺資料，用中性灰，避免跟任何類別搶顏色。

import streamlit as st

from config import MAIL_AI_CATEGORIES

# slot 順序：藍、橘、青綠、黃、洋紅（固定）
_LIGHT = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4"]
_DARK  = ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181"]
_GRAY_LIGHT, _GRAY_DARK = "#8a8985", "#7a7975"
UNANALYZED = "未分析"


def is_dark() -> bool:
    """目前 Streamlit 是深色主題嗎（舊版本取不到就當淺色）"""
    try:
        return st.context.theme.type == "dark"
    except Exception:
        return False


def category_colors() -> dict:
    """{分類: 色碼}，需回覆=藍、待辦=橘、通知=青綠、廣告=黃、其他=洋紅、未分析=灰"""
    palette = _DARK if is_dark() else _LIGHT
    colors = {cat: palette[i] for i, cat in enumerate(MAIL_AI_CATEGORIES)}
    colors[UNANALYZED] = _GRAY_DARK if is_dark() else _GRAY_LIGHT
    return colors


def single_series_color() -> str:
    """單一數列（例如重要性長條）用第 1 個 slot 的藍"""
    return (_DARK if is_dark() else _LIGHT)[0]
