# pages/p6_mail_rules.py - 信件規則（標準 10 步驟 CRUD）
# 規則 = 「寄件者網域／email／主旨關鍵字」→ 直接定分類與重要性，命中的信不送 AI。
# 比對優先序：寄件者 > 網域 > 主旨關鍵字；同類型 id 小的先。停用的規則不比對。
# 分類來源優先序：手動 > 規則 > 內建 > Gmail 標籤 > AI（你手動改過的信，規則不會蓋掉）。

import streamlit as st

from config import MAIL_RULE_TYPES, MAIL_AI_CATEGORIES, MAIL_IMPORTANCE, MAIL_RULE_ACTIONS
from database.db import query_df, query_one, execute
from modules.ui_helpers import (
    BTN_W,
    init_state, clean, render_list, apply_nav, open_form, close_form,
)
from services.mail_rules import apply_rules_to_existing, count_matches

SEL = "rule_selected_id"
MODE = "rule_form_mode"
NAV = "rule_nav"


def _query_rules(keyword, rtype, only_enabled):
    sql = """SELECT r.*, (SELECT COUNT(*) FROM 信件摘要 m WHERE m.規則_id = r.id) AS 命中封數
             FROM 信件規則 r WHERE 1=1"""
    params = []
    if keyword:
        sql += " AND (r.規則名稱 LIKE ? OR r.比對值 LIKE ? OR r.備註 LIKE ?)"
        params += [f"%{keyword}%"] * 3
    if rtype != "全部":
        sql += " AND r.比對類型 = ?"
        params.append(rtype)
    if only_enabled:
        sql += " AND r.啟用 = 1"
    sql += " ORDER BY r.啟用 DESC, r.比對類型, r.id"
    return query_df(sql, tuple(params))


def _normalize(rtype: str, value: str) -> str:
    """網域／寄件者一律小寫並去掉前面的 @；主旨關鍵字小寫（比對時不分大小寫）"""
    v = value.strip().lower()
    return v.lstrip("@") if rtype != "主旨關鍵字" else v


def render():
    # ===== 1. 程式功能說明 =====
    st.title("📏 信件規則")
    st.caption(
        "把「某個寄件者／網域／主旨關鍵字」直接對應到分類與重要性，命中的信不送 AI（又快又準）。"
        "例如：linkedin.com → 通知／低／自動略過。你手動改過分類的信，規則不會蓋掉。"
    )

    init_state({SEL: None, MODE: None, NAV: 0, "rule_msg": ""})

    # ===== 2. 功能列（永遠顯示，disabled 控制）=====
    has_sel = st.session_state[SEL] is not None
    c1, c2, c3, c4, c5, c6, c7 = st.columns(7)
    if c1.button("新增", key="rule_btn_add", **BTN_W):
        open_form(MODE, "add")
    if c2.button("編輯", key="rule_btn_edit", disabled=not has_sel, **BTN_W):
        open_form(MODE, "edit")
    if c3.button("刪除", key="rule_btn_del", disabled=not has_sel, **BTN_W):
        open_form(MODE, "delete")
    if c4.button("啟用／停用", key="rule_btn_toggle", disabled=not has_sel, **BTN_W):
        open_form(MODE, "toggle")
    apply_clicked = c5.button("📏 套用全部", key="rule_btn_apply", help="把所有啟用中的規則套用到目前未處理的信", **BTN_W)
    if c6.button("◀ 上一筆", key="rule_btn_prev", disabled=not has_sel, **BTN_W):
        st.session_state[NAV] = -1
    if c7.button("下一筆 ▶", key="rule_btn_next", disabled=not has_sel, **BTN_W):
        st.session_state[NAV] = 1

    if apply_clicked:
        r = apply_rules_to_existing()
        st.success(f"套用完成：檢查 {r['checked']} 封未處理的信，{r['matched']} 封由規則／Gmail 標籤分類")
    if st.session_state["rule_msg"]:
        st.success(st.session_state["rule_msg"])
        st.session_state["rule_msg"] = ""

    # ===== 3. 料號管理 =====
    # 本頁沒有料號管理，略過

    # ===== 4. 篩選列 =====
    with st.expander("篩選條件", expanded=False):
        f1, f2, f3 = st.columns([3, 2, 1])
        keyword = f1.text_input("關鍵字（名稱／比對值／備註）", key="rule_f_kw")
        rtype_filter = f2.selectbox("比對類型", ["全部"] + MAIL_RULE_TYPES, key="rule_f_type")
        only_enabled = f3.checkbox("只看啟用", key="rule_f_enabled")

    # ===== 5. 資料列表 =====
    df = _query_rules(keyword, rtype_filter, only_enabled)
    render_list(
        df,
        [
            ("啟用", lambda r: "✅" if r["啟用"] else "⏸️ 停用", 0.7),
            ("規則名稱", "規則名稱", 2),
            ("類型", "比對類型", 1),
            ("比對值", "比對值", 2.2),
            ("分類", "分類", 0.8),
            ("重要性", "重要性", 0.7),
            ("自動", "處理動作", 0.7),
            ("已命中", lambda r: f"{int(r['命中封數'])} 封", 0.8),
        ],
        SEL, "rule",
    )

    # ===== 6. 處理選取 =====
    apply_nav(df, SEL, NAV)

    # ===== 7. 顯示已選取提示 =====
    sel_id = st.session_state[SEL]
    current = query_one("SELECT * FROM 信件規則 WHERE id=?", (sel_id,)) if sel_id is not None else None
    if current is not None:
        pending = count_matches(current["比對類型"], current["比對值"])
        st.info(f"已選取：{current['規則名稱']}（{current['比對類型']}：{current['比對值']}）　目前命中 {pending} 封未處理的信")

    # ===== 8. 分隔線 =====
    st.divider()

    # ===== 9. 沒有選取時提示並 return =====
    mode = st.session_state[MODE]
    if mode in ("edit", "delete", "toggle") and current is None:
        st.warning("請先選取一筆資料")
        close_form(MODE)
        return
    if mode is None:
        st.caption("按上方「新增」建立規則；也可以在「📧 信件」頁選一封信後按「➕ 規則」，會自動帶入寄件者網域")
        return

    # ===== 10. 表單區域（新增／編輯／刪除／啟用停用）=====
    if mode == "toggle":
        new_state = 0 if current["啟用"] else 1
        execute("UPDATE 信件規則 SET 啟用=?, 更新時間=datetime('now','localtime') WHERE id=?", (new_state, sel_id))
        st.session_state["rule_msg"] = f"已{'啟用' if new_state else '停用'}「{current['規則名稱']}」"
        close_form(MODE)
        st.rerun()

    if mode == "delete":
        used = query_one("SELECT COUNT(*) AS n FROM 信件摘要 WHERE 規則_id=?", (sel_id,))["n"]
        st.warning(
            f"確定要刪除規則「{current['規則名稱']}」嗎？已經被它分類的 {used} 封信會保留現在的分類，之後不會再被這條規則處理。"
        )
        d1, d2, _ = st.columns([1, 1, 4])
        if d1.button("確認刪除", key="rule_confirm_del", type="primary"):
            execute("DELETE FROM 信件規則 WHERE id=?", (sel_id,))
            st.session_state[SEL] = None
            st.session_state["rule_msg"] = "已刪除"
            close_form(MODE)
            st.rerun()
        if d2.button("取消", key="rule_cancel_del"):
            close_form(MODE)
            st.rerun()
        return

    is_edit = mode == "edit"
    st.subheader("編輯規則" if is_edit else "新增規則")
    k = f"{mode}_{sel_id if is_edit else 'new'}"

    def _idx(options, value, fallback=0):
        return options.index(value) if value in options else fallback

    with st.form(f"rule_form_{k}"):
        name = st.text_input("規則名稱 *", value=current["規則名稱"] if is_edit else "", key=f"rule_name_{k}")
        r1, r2 = st.columns([1, 2])
        rtype = r1.selectbox("比對類型", MAIL_RULE_TYPES, index=_idx(MAIL_RULE_TYPES, current["比對類型"] if is_edit else "網域"),
                             key=f"rule_type_{k}", help="網域：linkedin.com 也會命中 mail.linkedin.com；寄件者：完整 email；主旨關鍵字：主旨含此字")
        value = r2.text_input("比對值 *（不分大小寫）", value=current["比對值"] if is_edit else "", key=f"rule_value_{k}")
        g1, g2, g3, g4 = st.columns(4)
        category = g1.selectbox("分類", MAIL_AI_CATEGORIES, index=_idx(MAIL_AI_CATEGORIES, current["分類"] if is_edit else "通知"), key=f"rule_cat_{k}")
        importance = g2.selectbox("重要性", MAIL_IMPORTANCE, index=_idx(MAIL_IMPORTANCE, current["重要性"] if is_edit else "低"), key=f"rule_imp_{k}")
        action = g3.selectbox("命中後自動", MAIL_RULE_ACTIONS, index=_idx(MAIL_RULE_ACTIONS, current["處理動作"] if is_edit else "無"), key=f"rule_act_{k}")
        enabled = g4.checkbox("啟用", value=bool(current["啟用"]) if is_edit else True, key=f"rule_enabled_{k}")
        note = st.text_area("備註", value=(current["備註"] or "") if is_edit else "", key=f"rule_note_{k}")
        apply_now = st.checkbox("儲存後立刻套用到現有未處理的信", value=True, key=f"rule_applynow_{k}")
        submitted = st.form_submit_button("確認儲存" if is_edit else "確認新增", type="primary")

    if st.button("取消", key=f"rule_cancel_{k}"):
        close_form(MODE)
        st.rerun()

    if submitted:
        value_norm = _normalize(rtype, value)
        if not name.strip() or not value_norm:
            st.error("規則名稱與比對值不得為空")
            return
        if rtype == "網域" and "@" in value_norm:
            st.error("網域不要含 @，例如 linkedin.com")
            return
        dup = query_one("SELECT id FROM 信件規則 WHERE 比對類型=? AND 比對值=? AND id<>?",
                        (rtype, value_norm, sel_id if is_edit else -1))
        if dup:
            st.error("已經有相同類型與比對值的規則了")
            return
        if is_edit:
            execute(
                """UPDATE 信件規則 SET 規則名稱=?, 比對類型=?, 比對值=?, 分類=?, 重要性=?, 處理動作=?, 啟用=?, 備註=?,
                       更新時間=datetime('now','localtime') WHERE id=?""",
                (name.strip(), rtype, value_norm, category, importance, action, int(enabled), note.strip() or None, sel_id),
            )
            msg = "已儲存"
        else:
            new_id = execute(
                """INSERT INTO 信件規則 (規則名稱, 比對類型, 比對值, 分類, 重要性, 處理動作, 啟用, 備註)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (name.strip(), rtype, value_norm, category, importance, action, int(enabled), note.strip() or None),
            )
            st.session_state[SEL] = new_id
            msg = "新增成功"
        if apply_now and enabled:
            r = apply_rules_to_existing()
            msg += f"；已套用：{r['matched']} 封由規則／標籤分類"
        st.session_state["rule_msg"] = msg
        close_form(MODE)
        st.rerun()
