# modules/ui_helpers.py - 各頁面共用的介面元件（選取列表、上下筆、選項字典、同步結果顯示）
# 規則：所有狀態都放 session_state；按鈕永遠顯示，用 disabled 控制。

import inspect
import time

import streamlit as st

from config import LM_STATUS_REFRESH_SEC
from database.db import query_df
from modules.ai_engine import ai_status

# ===== 0. Streamlit 版本相容：新版用 width='stretch'，舊版用 use_container_width=True =====
# （use_container_width 在新版已棄用，舊版沒有 width 參數；自動偵測，兩種版本都能跑）
BTN_W = {"width": "stretch"} if "width" in inspect.signature(st.button).parameters else {"use_container_width": True}
DF_W = {"width": "stretch"} if "width" in inspect.signature(st.dataframe).parameters else {"use_container_width": True}
CHART_W = {"width": "stretch"} if "width" in inspect.signature(st.bar_chart).parameters else {"use_container_width": True}


# ===== 1. session_state 初始化 =====
def init_state(defaults: dict):
    """每個 key 都要先初始化，避免按鈕失效（session_state 踩坑）"""
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


# ===== 2. 選項字典 =====
def project_options() -> dict:
    """{專案id: 顯示名稱}，不含「無專案」。顯示名稱 = 專案名稱（代號）"""
    df = query_df("SELECT id, 專案代號, 專案名稱 FROM 專案主檔 ORDER BY 專案名稱, 專案代號")
    out = {}
    for _, r in df.iterrows():
        name = r["專案名稱"] or r["專案代號"]
        out[int(r["id"])] = name if name == r["專案代號"] else f"{name}（{r['專案代號']}）"
    return out


def project_select(label: str, current_id=None, key: str = None, disabled: bool = False):
    """專案下拉選單（含「（無專案）」），回傳選到的專案 id 或 None"""
    opts = project_options()
    ids = [None] + list(opts.keys())
    idx = ids.index(int(current_id)) if current_id is not None and not _isnan(current_id) and int(current_id) in opts else 0
    return st.selectbox(
        label, ids, index=idx, key=key, disabled=disabled,
        format_func=lambda i: "（無專案）" if i is None else opts[i],
    )


def _isnan(v) -> bool:
    try:
        return v != v          # NaN != NaN
    except Exception:
        return False


# ===== 3. 值轉換（DataFrame 的 NaN/None 統一成乾淨字串）=====
def clean(v, default: str = "") -> str:
    if v is None or _isnan(v):
        return default
    return str(v)


def to_int_or_none(v):
    if v is None or _isnan(v):
        return None
    return int(v)


# ===== 4. 選取列表（第一欄 ○/✅ 窄按鈕，點兩次取消）=====
def render_list(df, columns: list, sel_key: str, prefix: str, max_rows: int = 200):
    """
    逐列渲染資料列。
    columns: [(標題, 欄位名或函數(row)->文字, 欄寬比例), ...]
    單筆資料自動選取；選取的資料不在列表內時（被篩掉、被刪除）清除選取。
    """
    if df.empty:
        st.info("目前沒有符合條件的資料")
        if st.session_state[sel_key] is not None:
            st.session_state[sel_key] = None
            st.rerun()
        return

    ids = [int(i) for i in df["id"].tolist()]

    # 單筆自動選取；選取的資料已不在列表內 → 清除
    # ⚠️ 功能列（步驟 2）在列表（步驟 5）之前就畫好了，選取狀態有變就要 rerun 一次，
    #    不然按鈕的 disabled 狀態會慢一拍（單筆自動選取後「編輯」還是灰的）
    before = st.session_state[sel_key]
    if len(ids) == 1:
        st.session_state[sel_key] = ids[0]
    elif before not in ids:
        st.session_state[sel_key] = None
    if st.session_state[sel_key] != before:
        st.rerun()

    widths = [0.35] + [c[2] for c in columns]
    head = st.columns(widths)
    head[0].markdown("**選**")
    for i, (title, _, _) in enumerate(columns, start=1):
        head[i].markdown(f"**{title}**")

    shown = df.head(max_rows)
    for _, row in shown.iterrows():
        rid = int(row["id"])
        selected = st.session_state[sel_key] == rid
        cols = st.columns(widths)
        if cols[0].button("✅" if selected else "○", key=f"{prefix}_sel_{rid}", **BTN_W):
            st.session_state[sel_key] = None if selected else rid     # 再點一次 → 取消選取
            st.rerun()
        for i, (_, getter, _) in enumerate(columns, start=1):
            val = getter(row) if callable(getter) else clean(row[getter])
            cols[i].write(val)
    if len(df) > max_rows:
        st.caption(f"只顯示前 {max_rows} 筆，共 {len(df)} 筆；請用篩選條件縮小範圍")
    else:
        st.caption(f"共 {len(df)} 筆")


# ===== 5. 處理上一筆／下一筆 =====
def apply_nav(df, sel_key: str, nav_key: str):
    """
    功能列的 ◀ ▶ 只設定 nav_key（-1 / +1），真正移動選取在這裡處理（步驟 6），
    因為這時候列表 df 已經查好了。
    """
    nav = st.session_state.get(nav_key, 0)
    if not nav or df.empty:
        st.session_state[nav_key] = 0
        return
    ids = [int(i) for i in df["id"].tolist()]
    cur = st.session_state[sel_key]
    if cur in ids:
        new_idx = min(max(ids.index(cur) + nav, 0), len(ids) - 1)
        st.session_state[sel_key] = ids[new_idx]
    st.session_state[nav_key] = 0
    st.rerun()


# ===== 6. 表單模式 =====
def open_form(mode_key: str, mode: str):
    st.session_state[mode_key] = mode


def close_form(mode_key: str):
    st.session_state[mode_key] = None


# ===== 7. 同步／掃描結果訊息 =====
def show_result(label: str, result: dict):
    """顯示同步結果；失敗用 error，成功用 success；有 detail（例如規則／AI 各處理幾封）就附在後面"""
    detail = f"　{result['detail']}" if result.get("detail") else ""
    if result.get("error"):
        st.error(f"{label}失敗：{result['error']}{detail}")
    else:
        st.success(f"{label}完成：處理 {result.get('processed', 0)} 筆，新增／更新 {result.get('added', result.get('updated', 0))} 筆{detail}")


# ===== 8. 長條圖（版本相容：舊版 Streamlit 沒有 sort 參數）=====
def bar_chart(data, **kwargs):
    """st.bar_chart 包裝：固定用資料順序（sort=False），舊版不支援就退回預設；寬度參數自動相容"""
    kwargs.update(CHART_W)
    try:
        st.bar_chart(data, sort=False, **kwargs)
    except TypeError:
        st.bar_chart(data, **kwargs)


# ===== 9. 本地模型連線狀態顯示（v0.7.2：多引擎）=====
AI_ICON = {"ok": "🟢", "warn": "🟡", "off": "🔴"}


def get_ai_status(force: bool = False) -> dict:
    """取得連線狀態；幾秒內不重複偵測（每次畫面重畫都打本地服務會拖慢）。force=True 立即重新偵測"""
    cur = st.session_state.get("ai_status_cache")
    if force or cur is None or time.time() - cur[0] > LM_STATUS_REFRESH_SEC:
        cur = (time.time(), ai_status())
        st.session_state["ai_status_cache"] = cur
    return cur[1]


def _refresh_ai_status():
    get_ai_status(force=True)


def render_ai_status_sidebar():
    """側邊欄：整體燈號＋細節＋各引擎明細（展開）＋重新偵測鈕（每一頁都看得到）"""
    s = get_ai_status()
    st.markdown(f"{AI_ICON[s['level']]} **本地模型 {s['title']}**")
    st.caption(s["detail"])
    if s["hint"]:
        st.caption(f"💡 {s['hint']}")
    if len(s["providers"]) > 1:
        with st.expander(f"各引擎狀態（{len(s['providers'])} 個已啟用）", expanded=False):
            for p in s["providers"]:
                line = f"{AI_ICON[p['level']]} **{p['name']}** {p['title']}"
                if p["level"] != "off" and p["model_used"]:
                    line += f"｜{p['model_used']}"
                st.markdown(line)
                if p["level"] != "ok" and p["hint"]:
                    st.caption(f"💡 {p['hint']}")
    st.button("🔄 重新偵測", key="ai_status_refresh", on_click=_refresh_ai_status, **BTN_W)


def ai_status_caption() -> str:
    """放在 AI 相關按鈕旁邊的一行字，例如「🟢 本地模型 已連線：Ollama（模型 qwen2.5:7b）」"""
    s = get_ai_status()
    return f"{AI_ICON[s['level']]} 本地模型 {s['title']}（{s['detail']}）"
