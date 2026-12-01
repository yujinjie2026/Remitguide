"""合作银行 Open API 授权与风控网关 (bank_portal.py).

统一调用 remit_language.py 语言包，与 demo.py 共享本地 SQLite 状态：
- 接收来自 demo.py 的 Open API 请求；
- 展示请求参数、银行内部核验台账及最小化脱敏响应报文；
- 点击同意后向 demo.py 主界面放行数据。
"""

from datetime import datetime
import json
import os
from pathlib import Path
import sqlite3
import uuid

import streamlit as st

from remit_language import tr

DB = Path(os.getenv("REMITGUIDE_DB", str(Path.home() / ".remitguide" / "demo.sqlite3")))


def api_connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB, timeout=15)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS open_api_requests (
            req_id TEXT PRIMARY KEY,
            owner TEXT,
            endpoint TEXT,
            api_title TEXT,
            http_method TEXT,
            rest_path TEXT,
            bank_provider TEXT,
            oauth_scope TEXT,
            param_hash TEXT,
            request_payload TEXT,
            bank_audit_notes TEXT,
            response_payload TEXT,
            status TEXT,
            consumed INTEGER DEFAULT 0,
            created_at TEXT,
            decided_at TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS open_api_settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
        """
    )
    return conn


def get_auto_approve() -> bool:
    with api_connect() as con:
        row = con.execute("SELECT value FROM open_api_settings WHERE key='auto_approve'").fetchone()
        return bool(row and row[0] == "1")


def set_auto_approve(enabled: bool):
    with api_connect() as con:
        con.execute(
            "INSERT INTO open_api_settings(key, value) VALUES('auto_approve', ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            ("1" if enabled else "0",),
        )


def submit_api_request(
    owner: str,
    endpoint: str,
    api_title: str,
    http_method: str,
    rest_path: str,
    bank_provider: str,
    oauth_scope: str,
    param_hash: str,
    request_obj: dict,
    audit_obj: dict,
    response_obj: dict,
    force_new: bool = False,
):
    now = datetime.now().strftime("%H:%M:%S")
    auto = get_auto_approve()
    status = "APPROVED" if auto else "PENDING"
    decided = now if auto else ""

    with api_connect() as con:
        con.execute("BEGIN IMMEDIATE")
        if not force_new:
            existing = con.execute(
                """
                SELECT req_id, status FROM open_api_requests
                WHERE owner=? AND endpoint=? AND param_hash=?
                ORDER BY rowid DESC LIMIT 1
                """,
                (owner, endpoint, param_hash),
            ).fetchone()
            if existing and existing[1] == "PENDING":
                return existing[0], "PENDING"

        req_id = "API-" + uuid.uuid4().hex[:6].upper()
        con.execute(
            """
            INSERT INTO open_api_requests(
                req_id, owner, endpoint, api_title, http_method, rest_path,
                bank_provider, oauth_scope, param_hash, request_payload,
                bank_audit_notes, response_payload, status, consumed, created_at, decided_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,0,?,?)
            """,
            (
                req_id,
                owner,
                endpoint,
                api_title,
                http_method,
                rest_path,
                bank_provider,
                oauth_scope,
                param_hash,
                json.dumps(request_obj, ensure_ascii=False, indent=2),
                json.dumps(audit_obj, ensure_ascii=False, indent=2),
                json.dumps(response_obj, ensure_ascii=False, indent=2),
                status,
                now,
                decided,
            ),
        )
        return req_id, status


def _row_to_dict(row):
    keys = (
        "req_id", "owner", "endpoint", "api_title", "http_method", "rest_path",
        "bank_provider", "oauth_scope", "param_hash", "request_payload",
        "bank_audit_notes", "response_payload", "status", "consumed", "created_at", "decided_at",
    )
    d = dict(zip(keys, row))
    d["consumed"] = bool(d["consumed"])
    d["response"] = json.loads(d["response_payload"])
    return d


def get_api_request_by_id(req_id: str):
    with api_connect() as con:
        row = con.execute(
            """
            SELECT req_id, owner, endpoint, api_title, http_method, rest_path,
                   bank_provider, oauth_scope, param_hash, request_payload,
                   bank_audit_notes, response_payload, status, consumed, created_at, decided_at
            FROM open_api_requests
            WHERE req_id=?
            """,
            (req_id,),
        ).fetchone()
    return _row_to_dict(row) if row else None


def get_latest_api_request(owner: str, endpoint: str, param_hash: str | None = None):
    with api_connect() as con:
        if param_hash is not None:
            row = con.execute(
                """
                SELECT req_id, owner, endpoint, api_title, http_method, rest_path,
                       bank_provider, oauth_scope, param_hash, request_payload,
                       bank_audit_notes, response_payload, status, consumed, created_at, decided_at
                FROM open_api_requests
                WHERE owner=? AND endpoint=? AND param_hash=?
                ORDER BY rowid DESC LIMIT 1
                """,
                (owner, endpoint, param_hash),
            ).fetchone()
        else:
            row = con.execute(
                """
                SELECT req_id, owner, endpoint, api_title, http_method, rest_path,
                       bank_provider, oauth_scope, param_hash, request_payload,
                       bank_audit_notes, response_payload, status, consumed, created_at, decided_at
                FROM open_api_requests
                WHERE owner=? AND endpoint=?
                ORDER BY rowid DESC LIMIT 1
                """,
                (owner, endpoint),
            ).fetchone()
    return _row_to_dict(row) if row else None


def consume_api_request(req_id: str, updated_response: dict | None = None) -> bool:
    with api_connect() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute(
            "SELECT status, consumed FROM open_api_requests WHERE req_id=?",
            (req_id,),
        ).fetchone()
        if not row or row[0] != "APPROVED" or row[1] == 1:
            return False
        if updated_response is not None:
            con.execute(
                "UPDATE open_api_requests SET consumed=1, response_payload=? WHERE req_id=?",
                (json.dumps(updated_response, ensure_ascii=False, indent=2), req_id),
            )
        else:
            con.execute("UPDATE open_api_requests SET consumed=1 WHERE req_id=?", (req_id,))
        return True


def decide_api_request(req_id: str, approve: bool):
    now = datetime.now().strftime("%H:%M:%S")
    new_status = "APPROVED" if approve else "REJECTED"
    with api_connect() as con:
        con.execute(
            "UPDATE open_api_requests SET status=?, decided_at=? WHERE req_id=?",
            (new_status, now, req_id),
        )


def approve_all_pending(owner_filter: str | None = None):
    now = datetime.now().strftime("%H:%M:%S")
    with api_connect() as con:
        if owner_filter:
            con.execute(
                "UPDATE open_api_requests SET status='APPROVED', decided_at=? WHERE status='PENDING' AND owner=?",
                (now, owner_filter),
            )
        else:
            con.execute(
                "UPDATE open_api_requests SET status='APPROVED', decided_at=? WHERE status='PENDING'",
                (now,),
            )


def clear_api_requests(owner: str | None = None):
    with api_connect() as con:
        if owner:
            con.execute("DELETE FROM open_api_requests WHERE owner=?", (owner,))
        else:
            con.execute("DELETE FROM open_api_requests")


def list_api_requests(owner_filter: str | None = None, limit: int = 50):
    with api_connect() as con:
        if owner_filter:
            rows = con.execute(
                """
                SELECT req_id, owner, endpoint, api_title, http_method, rest_path,
                       bank_provider, oauth_scope, param_hash, request_payload,
                       bank_audit_notes, response_payload, status, consumed, created_at, decided_at
                FROM open_api_requests
                WHERE owner=?
                ORDER BY rowid DESC LIMIT ?
                """,
                (owner_filter, limit),
            ).fetchall()
        else:
            rows = con.execute(
                """
                SELECT req_id, owner, endpoint, api_title, http_method, rest_path,
                       bank_provider, oauth_scope, param_hash, request_payload,
                       bank_audit_notes, response_payload, status, consumed, created_at, decided_at
                FROM open_api_requests
                ORDER BY rowid DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
    return [_row_to_dict(r) for r in rows]


def owner_api_signature(owner: str):
    with api_connect() as con:
        rows = con.execute(
            "SELECT req_id, status, consumed FROM open_api_requests WHERE owner=? ORDER BY rowid DESC LIMIT 40",
            (owner,),
        ).fetchall()
    return tuple(rows)


def _render_consent_body(req_id: str):
    req = get_api_request_by_id(req_id)
    if not req:
        st.warning(tr("未找到对应的接口请求记录。"))
        return

    provider = tr(req["bank_provider"]).replace("↔", "-")
    meta_html = tr(
        f"接口路径：<code>{req['http_method']} {req['rest_path']}</code> ｜ "
        f"请求单号：<code>{req['req_id']}</code> ｜ 权限范围：<code>{req['oauth_scope']}</code>"
    )
    st.markdown(
        f"""
        <div style="background:linear-gradient(115deg,#0f2942,#1b4965);color:#fff;padding:1rem 1.3rem;
                    border-radius:10px;border-left:4px solid #4ea8de;margin-bottom:0.8rem;">
            <div style="font-size:1.05rem;font-weight:600;">{provider} · Open API Gateway</div>
            <div style="font-size:0.84rem;color:#cae9ff;margin-top:0.25rem;">{meta_html}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    c_req, c_audit, c_resp = st.columns(3)
    with c_req:
        st.markdown(f"**{tr('调用请求参数')}**")
        st.code(tr(req["request_payload"]), language="json")
    with c_audit:
        st.markdown(f"**{tr('银行内部核验记录（仅留存行内）')}**")
        st.code(tr(req["bank_audit_notes"]), language="json")
    with c_resp:
        st.markdown(f"**{tr('同意后返回的脱敏报文')}**")
        st.code(tr(req["response_payload"]), language="json")

    st.caption(tr("最小必要数据原则：返回报文不含完整证件号、收款账号及详细门牌底档。"))

    b1, b2, b3 = st.columns([2, 1, 1])
    if b1.button(tr("同意请求并返回数据"), key=f"modal_ok_{req_id}", type="primary", width="stretch"):
        decide_api_request(req_id, approve=True)
        st.session_state.pop("active_api_modal_req", None)
        st.rerun()
    if b2.button(tr("拒绝请求"), key=f"modal_no_{req_id}", width="stretch"):
        decide_api_request(req_id, approve=False)
        st.session_state.pop("active_api_modal_req", None)
        st.rerun()
    if b3.button(tr("稍后处理"), key=f"modal_later_{req_id}", width="stretch"):
        st.session_state.pop("active_api_modal_req", None)
        st.rerun()


@st.dialog("Bank Open API Authorization", width="large")
def _consent_dialog_en(req_id: str):
    _render_consent_body(req_id)


@st.dialog("合作银行 Open API 授权审批", width="large")
def _consent_dialog_zh(req_id: str):
    _render_consent_body(req_id)


def open_bank_consent_dialog(req_id: str):
    if st.session_state.get("english", False):
        _consent_dialog_en(req_id)
    else:
        _consent_dialog_zh(req_id)


def render_bank_portal_view(owner_filter: str | None = None, embedded: bool = False):
    st.markdown(
        f"""
        <div style="background:linear-gradient(115deg,#0f2942,#1b4965);color:#fff;padding:1.3rem 1.7rem;
                    border-radius:14px;border-bottom:4px solid #4ea8de;margin-bottom:1rem;">
            <div style="font-size:1.4rem;font-weight:700;">{tr('合作银行 Open API 授权与风控网关')}</div>
            <div style="font-size:0.88rem;color:#cae9ff;margin-top:0.3rem;">
                {tr('审阅来自 RemitGuide 主界面的接口请求，同意后向主界面返回脱敏数据。')}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    records = list_api_requests(owner_filter=owner_filter, limit=60)
    pending = [r for r in records if r["status"] == "PENDING"]
    approved = [r for r in records if r["status"] == "APPROVED"]
    rejected = [r for r in records if r["status"] == "REJECTED"]

    m1, m2, m3, m4 = st.columns(4)
    m1.metric(tr("待处理请求"), str(len(pending)))
    m2.metric(tr("已同意放行"), str(len(approved)))
    m3.metric(tr("已拒绝请求"), str(len(rejected)))
    m4.metric(tr("敏感明文外泄数"), "0")

    ctrl1, ctrl2, ctrl3 = st.columns([2, 1, 1])
    cur_auto = get_auto_approve()
    new_auto = ctrl1.toggle(tr("自动同意后续新请求"), value=cur_auto, key="bank_portal_auto_toggle")
    if new_auto != cur_auto:
        set_auto_approve(new_auto)
        st.rerun()
    if ctrl2.button(tr("刷新请求队列"), width="stretch", key="bank_portal_refresh"):
        st.rerun()
    if ctrl3.button(tr("清空接口记录"), width="stretch", key="bank_portal_clear"):
        clear_api_requests(owner_filter)
        st.rerun()

    st.divider()

    if pending:
        h_left, h_right = st.columns([3, 1])
        h_left.subheader(f"{tr('待审批 Open API 请求')} ({len(pending)})")
        if h_right.button(tr("一键同意全部"), type="primary", width="stretch", key="bank_approve_all"):
            approve_all_pending(owner_filter)
            if embedded:
                st.session_state.page = "向香港汇款"
            st.rerun()

        for req in pending:
            title_disp = tr(req["api_title"])
            provider_disp = tr(req["bank_provider"]).replace("↔", "-")
            with st.container(border=True):
                top_l, top_r = st.columns([3, 2])
                with top_l:
                    st.markdown(f"#### `{req['http_method']} {req['rest_path']}` · **{title_disp}**")
                    st.caption(
                        tr(
                            f"请求单号：{req['req_id']} ｜ 受理机构：{provider_disp} ｜ "
                            f"权限范围：{req['oauth_scope']} ｜ 时间：{req['created_at']}"
                        )
                    )
                with top_r:
                    b_ok, b_no = st.columns(2)
                    if b_ok.button(tr("同意并返回数据"), key=f"portal_ok_{req['req_id']}", type="primary", width="stretch"):
                        decide_api_request(req["req_id"], approve=True)
                        if embedded:
                            st.session_state.page = "向香港汇款"
                        st.rerun()
                    if b_no.button(tr("拒绝请求"), key=f"portal_no_{req['req_id']}", width="stretch"):
                        decide_api_request(req["req_id"], approve=False)
                        st.rerun()

                col1, col2, col3 = st.columns(3)
                with col1:
                    st.markdown(f"**{tr('请求参数')}**")
                    st.code(tr(req["request_payload"]), language="json")
                with col2:
                    st.markdown(f"**{tr('银行内部核验台账（仅留存行内）')}**")
                    st.code(tr(req["bank_audit_notes"]), language="json")
                with col3:
                    st.markdown(f"**{tr('脱敏返回报文')}**")
                    st.code(tr(req["response_payload"]), language="json")
    else:
        st.info(tr("当前无待处理请求。在 RemitGuide 主界面点击任一 Open API 按钮即可发起请求。"))

    history = [r for r in records if r["status"] != "PENDING"]
    if history:
        st.divider()
        st.subheader(f"{tr('已处理接口流水')} ({len(history)})")
        for item in history[:20]:
            tag = tr("已同意" if item["status"] == "APPROVED" else "已拒绝")
            t_disp = tr(item["api_title"])
            p_disp = tr(item["bank_provider"]).replace("↔", "-")
            title = f"[{tag}] {item['req_id']} | {item['http_method']} {item['rest_path']} | {t_disp} | {p_disp} ({item['decided_at']})"
            with st.expander(title, expanded=False):
                c1, c2 = st.columns(2)
                c1.markdown(f"**{tr('调用请求报文')}**")
                c1.code(tr(item["request_payload"]), language="json")
                c2.markdown(f"**{tr('脱敏返回报文')}**")
                c2.code(tr(item["response_payload"]), language="json")


@st.fragment(run_every=1.5)
def _standalone_live_view(owner_filter: str | None):
    render_bank_portal_view(owner_filter=owner_filter, embedded=False)


def main():
    st.set_page_config(page_title="Bank Open API Gateway", layout="wide")
    st.markdown(
        """
        <style>
        [data-testid="stApp"] {background: linear-gradient(150deg, #f2f6fa 0%, #ffffff 70%);}
        [data-testid="stSidebar"] {background: #eaf0f6;}
        [data-testid="stMetric"] {
            background: #f5f9fc;
            border-left: 4px solid #1b4965;
            padding: 0.7rem 1rem;
            border-radius: 0 10px 10px 0;
        }
        #MainMenu, [data-testid="stMainMenu"] {display: none !important;}
        </style>
        """,
        unsafe_allow_html=True,
    )
    if "english" not in st.session_state:
        st.session_state.english = st.query_params.get("lang", "") == "en"

    with st.sidebar:
        st.title("Bank Open API")
        if st.button("切换中文" if st.session_state.get("english") else "Switch to English", width="stretch"):
            st.session_state.english = not st.session_state.get("english", False)
            st.query_params["lang"] = "en" if st.session_state.english else "zh"
            st.rerun()
        st.caption(tr("合作银行开放接口网关"))

    top_spacer, top_lang = st.columns([5, 1])
    if top_lang.button("切换中文" if st.session_state.get("english") else "Switch to English", key="top_lang_portal", width="stretch"):
        st.session_state.english = not st.session_state.get("english", False)
        st.query_params["lang"] = "en" if st.session_state.english else "zh"
        st.rerun()

    linked_owner = st.query_params.get("demo", "").strip() or None
    _standalone_live_view(linked_owner)


if __name__ == "__main__":
    main()
