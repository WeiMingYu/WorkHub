# pages/p9_settings.py - ⚙️ 設定（v0.8）
# 獨立頁面：設定不是清單型資料，沒有列表選取與表單，步驟 5～10 不適用（以註解標明）。
# 目前可在畫面上改：個人資料（稱呼／職稱／簽名檔／語氣／工作背景）、本地模型引擎（啟用／順序／類型／網址／模型／新增／移除）、AI 總結是否只用本地模型、專案掃描路徑。
# 存在 SQLite「設定」表，優先於 config_local.py 與 config.py；「還原預設」＝刪掉畫面設定。
# ⚠️ 機密（LINE token、API key）不在畫面上存，這裡只顯示「已設定／未設定」。

import os

import streamlit as st

import config
from modules import ai_engine
from modules.ai_engine import get_providers, provider_status
from modules.ui_helpers import BTN_W, AI_ICON, init_state, _refresh_ai_status
from services import settings as S, identity

TYPE_LABEL = {"openai": "OpenAI 相容", "ollama": "Ollama"}
TYPES = list(TYPE_LABEL.keys())
WEEKDAY_NAMES = S.WEEKDAY_NAMES


# ===== 工具：目前畫面上這一列填的值 =====
def _row_fields(name: str) -> dict:
    ss = st.session_state
    return {"name": name, "enabled": bool(ss.get(f"set_en_{name}")), "type": ss.get(f"set_type_{name}", "openai"),
            "base_url": ss.get(f"set_url_{name}", ""), "model": ss.get(f"set_model_{name}", "")}


def _names() -> list:
    return [p["name"] for p in get_providers(include_disabled=True)]


def _is_custom(name: str) -> bool:
    """資料庫新增的引擎（config 裡沒有）才能移除"""
    in_config = name in {p["name"] for p in (config.AI_PROVIDERS or [])} or name in (config.AI_PROVIDER_OVERRIDES or {})
    return not in_config


def _clear_form_keys():
    for k in [k for k in st.session_state.keys() if str(k).startswith("set_") and not str(k).startswith("set_prof_") and k not in ("set_msg", "set_probe")]:
        del st.session_state[k]


# ===== callbacks =====
def _save():
    ss = st.session_state

    # --- 專案掃描路徑：沒改就不動；清空＝回到 config 預設；填了不存在的路徑就擋下 ---
    new_root = (ss.get("set_scan_root") or "").strip()
    stored_root = S.get_setting(S.KEY_SCAN_ROOT, "") or ""
    if new_root != stored_root:
        if not new_root:
            S.delete_setting(S.KEY_SCAN_ROOT)
        elif not os.path.isdir(new_root):
            ss["set_msg"] = ("error", f"掃描路徑不存在：{new_root}，請填已經存在的資料夾")
            return
        else:
            S.set_setting(S.KEY_SCAN_ROOT, new_root)

    base = {p["name"]: p for p in get_providers(include_disabled=True, use_db=False)}
    names = _names()
    keep = [n for n in names if not (ss.get(f"set_rm_{n}") and _is_custom(n))]
    overrides, order = {}, []
    for n in keep:
        f = ai_engine._finalize(_row_fields(n))
        if n in base:
            diff = {k: f[k] for k in ("enabled", "type", "base_url", "model") if f[k] != base[n][k]}
            if diff:
                overrides[n] = diff
        else:
            overrides[n] = {k: f[k] for k in ("type", "base_url", "model", "enabled")}
        order.append((int(ss.get(f"set_order_{n}", 0) or 0), len(order), n))

    # --- 新增引擎 ---
    new_name = (ss.get("set_new_name") or "").strip()
    new_url = (ss.get("set_new_url") or "").strip()
    if new_name or new_url:
        if not new_name or not new_url:
            ss["set_msg"] = ("error", "新增引擎要同時填「名稱」和「網址」")
            return
        if new_name in names:
            ss["set_msg"] = ("error", f"已經有叫「{new_name}」的引擎")
            return
        overrides[new_name] = {"type": ss.get("set_new_type", "openai"), "base_url": new_url,
                               "model": (ss.get("set_new_model") or "").strip(), "enabled": True}
        order.append((10_000, len(order), new_name))
        for k in ("set_new_name", "set_new_url", "set_new_model"):
            ss[k] = ""

    S.set_setting(S.KEY_AI_OVERRIDES, overrides)
    S.set_setting(S.KEY_AI_ORDER, [n for _, _, n in sorted(order)])
    S.set_setting(S.KEY_AI_LOCAL, bool(ss.get("set_local_only")))
    _clear_form_keys()                                  # 下次畫面從儲存後的值重新載入
    _refresh_ai_status()
    ss["set_probe"] = {}
    ss["set_msg"] = ("success", "已儲存。下次呼叫 AI 就會用新設定")


def _save_profile():
    ss = st.session_state
    vals = {k: ss.get(f"set_prof_{k}", "") for k in S.TEXT_FIELDS}
    for k in ("work_start", "work_end"):                      # 時間格式要對，否則等於沒設定，要讓使用者知道
        raw = str(vals[k] or "").strip()
        if raw and not S._norm_time(raw):
            ss["set_msg"] = ("error", f"{'上班' if k == 'work_start' else '下班'}時間格式要像 09:00，你填的是「{raw}」")
            return
    if bool(vals["work_start"].strip()) != bool(vals["work_end"].strip()):
        ss["set_msg"] = ("error", "上班時間和下班時間要一起填（或都不填）")
        return
    vals["emails"] = S.parse_emails(ss.get("set_prof_emails", ""))
    vals["vips"] = S.parse_vips(ss.get("set_prof_vips", ""))
    vals["workdays"] = [WEEKDAY_NAMES.index(d) for d in ss.get("set_prof_workdays", [])]
    S.save_profile(vals)
    n = identity.apply_to_existing()                           # 新的重要的人／信箱，立刻套用到還沒處理的信
    ss["set_msg"] = ("success", "個人資料已儲存" + (f"，已重新調整 {n} 封信的重要性" if n else ""))


def _reset():
    S.reset_all()          # 只清系統設定，個人資料不動
    _clear_form_keys()
    _refresh_ai_status()
    st.session_state["set_probe"] = {}
    st.session_state["set_msg"] = ("success", "已還原成 config 的預設值")


def _probe():
    """用畫面上目前填的值（還沒儲存也可以）測試每個引擎連不連得上"""
    out = {}
    for n in _names():
        p = ai_engine._finalize(_row_fields(n))
        out[n] = provider_status(p)
    st.session_state["set_probe"] = out


def render():
    # ===== 1. 程式功能的說明 =====
    st.title("⚙️ 設定")
    st.caption("本地模型引擎、AI 總結的隱私開關、專案掃描路徑。在這裡改的會存進資料庫，優先於 config 檔；機密（LINE token、API key）不在畫面上存。")
    init_state({"set_msg": None, "set_probe": {}})

    # 第一次進來，把目前生效的設定放進表單
    providers = get_providers(include_disabled=True)
    for i, p in enumerate(providers, start=1):
        init_state({f"set_en_{p['name']}": p["enabled"], f"set_type_{p['name']}": p["type"],
                    f"set_url_{p['name']}": p["base_url"], f"set_model_{p['name']}": p["model"],
                    f"set_order_{p['name']}": i})
    prof = S.get_profile()
    init_state({f"set_prof_{k}": prof[k] for k in S.TEXT_FIELDS})
    init_state({"set_prof_emails": "\n".join(prof["emails"]), "set_prof_vips": S.vips_to_text(prof["vips"]),
                "set_prof_workdays": [WEEKDAY_NAMES[d] for d in prof["workdays"]]})
    init_state({"set_local_only": bool(S.get_setting(S.KEY_AI_LOCAL, config.AI_SUMMARY_LOCAL_ONLY)),
                "set_scan_root": S.get_setting(S.KEY_SCAN_ROOT, "") or "",
                "set_new_name": "", "set_new_type": "openai", "set_new_url": "", "set_new_model": ""})

    # ===== 2. 功能列（永遠顯示）=====
    c1, c2, c3, _ = st.columns([1, 1, 1, 3])
    c1.button("💾 儲存", key="set_btn_save", on_click=_save, **BTN_W)
    c2.button("🔄 測試連線", key="set_btn_probe", on_click=_probe, **BTN_W)
    c3.button("↩️ 還原預設", key="set_btn_reset", on_click=_reset, **BTN_W)
    msg = st.session_state.get("set_msg")
    if msg:
        getattr(st, msg[0])(msg[1])

    # ===== 3～4. （無料號管理與篩選列）=====

    # ===== 4b. 個人資料 =====
    st.subheader("👤 個人資料（秘書認識你）")
    if not S.is_profile_set():
        st.warning("秘書還不認識你。至少填「稱呼」和「我的信箱」，簡報、信件判斷和 AI 才會真的為你服務。")
    st.caption("存在你電腦的資料庫。⚠️ 簽名檔和信箱不會交給 AI；稱呼、職稱、工作背景、作息、重要的人、語氣、習慣，"
               "只有在「AI 總結只用本地模型」開著時才交給本地模型。")
    p1, p2 = st.columns(2)
    p1.text_input("稱呼（問候語用）", key="set_prof_name", placeholder="例如：小明")
    p2.text_input("職稱／角色", key="set_prof_title", placeholder="例如：資訊工程師")
    st.text_input("工作背景（一句話）", key="set_prof_background", placeholder="例如：負責 ERP 與內部系統開發，正在學 Python")

    st.markdown("**📬 我的信箱與重要的人**")
    e1, e2 = st.columns(2)
    e1.text_area("我的信箱（一行一個）", key="set_prof_emails", height=100, placeholder="me@example.com\nme@mail.example.com",
                 help="用來分辨信是「直接寄給我」還是「只是副本」。副本的信，重要性最高只會到「中」。")
    e2.text_area("重要的人（一行一個：對象｜備註）", key="set_prof_vips", height=100,
                 placeholder="boss@example.com｜主管\n@client.example.com｜大客戶\n王經理｜合作廠商",
                 help="對象可以是完整信箱、@網域、或寄件者名稱的一部分。他們的信重要性自動拉到「高」。你手動改過或規則決定的信不會被改。")

    st.markdown("**🕘 作息**")
    w1, w2, w3 = st.columns([3, 1, 1])
    w1.multiselect("工作日（不選＝每天都算）", WEEKDAY_NAMES, key="set_prof_workdays")
    w2.text_input("上班時間", key="set_prof_work_start", placeholder="09:00")
    w3.text_input("下班時間", key="set_prof_work_end", placeholder="18:00")
    st.caption("效果：非工作日不推播晨間簡報和緊急事項；下班後不推播緊急事項。行程提醒與記事提醒照常（那是你自己設的時間）。")

    st.markdown("**✍️ 寫信與工作習慣**")
    st.text_input("寫信語氣偏好", key="set_prof_tone", placeholder="例如：直接簡短、不客套；對客戶比較正式")
    st.text_area("工作習慣與判斷原則（一行一條）", key="set_prof_habits", height=110,
                 placeholder="客戶來信 24 小時內回覆\n週五下午不排會議\n報價單一定要主管簽核",
                 help="AI 總結時會參考這些原則（只給本地模型）。")
    st.text_area("信件簽名檔", key="set_prof_signature", height=100, placeholder="例如：\n小明 敬上\n公司／電話")
    st.button("💾 儲存個人資料", key="set_btn_save_profile", on_click=_save_profile)

    # ===== 5. 本地模型引擎 =====
    st.subheader("🤖 本地模型引擎")
    st.caption("勾選「啟用」的引擎會依「順序」（數字小的先）嘗試；連不上或回空字串就換下一個，全部不行才用 Claude API。"
               "「模型」留空＝自動用該服務回報的第一個。Ollama 的模型名稱含 tag，例如 qwen2.5:7b。⚠️ 不要選 thinking 模型。")
    head = st.columns([0.6, 1.6, 0.7, 1.2, 2.6, 2.0, 1.8])
    for col, t in zip(head, ["啟用", "名稱", "順序", "類型", "網址 base_url", "模型", "狀態"]):
        col.markdown(f"**{t}**")
    probe = st.session_state.get("set_probe") or {}
    for p in providers:
        n = p["name"]
        c = st.columns([0.6, 1.6, 0.7, 1.2, 2.6, 2.0, 1.8])
        c[0].checkbox("啟用", key=f"set_en_{n}", label_visibility="collapsed")
        c[1].markdown(n + ("　🆕" if _is_custom(n) else ""))
        c[2].number_input("順序", min_value=1, max_value=99, step=1, key=f"set_order_{n}", label_visibility="collapsed")
        c[3].selectbox("類型", TYPES, key=f"set_type_{n}", format_func=TYPE_LABEL.get, label_visibility="collapsed")
        c[4].text_input("網址", key=f"set_url_{n}", label_visibility="collapsed")
        c[5].text_input("模型", key=f"set_model_{n}", label_visibility="collapsed", placeholder="留空＝自動")
        if n in probe:
            r = probe[n]
            c[6].markdown(f"{AI_ICON[r['level']]} {r['title']}")
            if r["level"] != "ok" and r["hint"]:
                c[6].caption(f"💡 {r['hint']}")
            elif r["model_used"]:
                c[6].caption(r["model_used"])
        else:
            c[6].caption("按「測試連線」")
        if _is_custom(n):
            st.checkbox(f"移除「{n}」（按儲存後生效）", key=f"set_rm_{n}")

    with st.expander("➕ 新增引擎（例如別台電腦上的模型）", expanded=False):
        a, b = st.columns(2)
        a.text_input("名稱", key="set_new_name", placeholder="例如：公司那台 GPU")
        b.selectbox("類型", TYPES, key="set_new_type", format_func=TYPE_LABEL.get)
        a.text_input("網址 base_url", key="set_new_url", placeholder="http://192.168.1.20:11434")
        b.text_input("模型（留空＝自動）", key="set_new_model")
        st.caption("填好後按上面的「💾 儲存」。")

    # ===== 6. AI 總結 =====
    st.subheader("🔒 AI 總結的隱私")
    st.checkbox("AI 總結只用本地模型（記事全文不會送到雲端）", key="set_local_only",
                help="取消勾選後，本地模型都連不上時，AI 總結會改用 Claude API（需要 ANTHROPIC_API_KEY），資料會送到 Anthropic。")

    # ===== 6b. 專案掃描 =====
    st.subheader("📁 專案掃描")
    st.caption("掃描路徑就是你放專案的資料夾（例如 D:\\work）。留空＝用 config 的預設值（~/projects）。改完按上面的「💾 儲存」，再到「📁 專案」頁按「🔍 掃描專案」。")
    st.text_input("開發資料夾位置", key="set_scan_root", placeholder="例如：D:\\work 或 /home/使用者/projects",
                  help="留空＝用 config 的 SCAN_ROOT。必須是已經存在的資料夾。")
    eff_root = S.get_scan_root()
    if os.path.isdir(eff_root):
        st.caption(f"目前掃描：{eff_root}")
    else:
        st.warning(f"目前掃描路徑不存在：{eff_root}，專案頁會是空的。請填入你放專案的資料夾。")

    # ===== 7. 機密與其他服務（唯讀）=====
    st.subheader("🔑 機密設定（唯讀）")
    st.caption("這些不能在畫面上改，請編輯 config_local.py 或設環境變數，改完重開 workhub。")
    rows = [
        ("LINE token", bool(config.LINE_CHANNEL_TOKEN)),
        ("LINE userId", bool(config.LINE_USER_ID)),
        ("LINE 推播開關（LINE_ENABLED）", bool(config.LINE_ENABLED)),
        ("LINE 預覽模式（LINE_DRY_RUN，True＝只預覽不送）", bool(config.LINE_DRY_RUN)),
        ("Claude API key", bool(config.CLAUDE_API_KEY)),
    ]
    for label, on in rows:
        a, b = st.columns([3, 1])
        a.write(label)
        b.write("✅ 已設定／開啟" if on else "⬜ 未設定／關閉")
