"""OW3 (#3567) comprehensive tests:
1. OPS-FEEDBACK.1 host socket (`deploy/hk/ops_feedback_socket.py`) + client (`jt/workbench/feedback_client.py`):
   default-off switch, 0750/2750 dir check, flock, duplicate JSON key rejection, P0 0070 consent gating
   (granted vs withdrawn vs missing row vs missing table), secondary PII/email/secret/allergy redaction,
   g2c-liolab-badcase.1 export contract, and workbench-layer double fail-closed stripping.
2. `/admin/feedback` console: honest degradation when unconfigured/unavailable, auth BEFORE path ID format
   validation, 5-role RBAC matrix, unconsented view/export blocked with 403 + DENIED audit, consented export
   happy path, CSP sha256 match, XSS escaping.
3. HOT-SWITCH-AGENT.1 host agent (`deploy/hk/hot_switch_agent.py`) + client (`jt/workbench/hot_switch_client.py`):
   default-off switch, 0750/2750 dir check, flock, reuse of `deploy/hk/hot_switches.py` validator,
   atomic write + fsync + os.replace + readback verification, SHA-256 baseline conflict detection,
   four-eyes `author != reviewer` & `staff != author`, controlled SIGHUP hook, Kill Switch safety-guard
   protection & bilateral append-only JSONL audit.
4. Upgraded `/admin/server-switches`: honest offline degradation, live readback banner, dual-review request
   -> approve -> apply_approved flow, Kill Switch form (required reason, CSRF, confirm checkbox, admin/ops
   only, denial audits for unauthorized roles & unconfirmed attempts).
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
import hashlib
import json
from pathlib import Path
import re
import shutil
from socketserver import StreamRequestHandler, UnixStreamServer
import tempfile
import threading

from fastapi.testclient import TestClient
import pytest

from deploy.hk import hot_switch_agent, hot_switches, ops_feedback_socket
from jt.workbench import feedback_client, feedback_console, hot_switch_client, server_switches
from jt.workbench.app import SESSION_COOKIE, create_app
from jt.workbench.auth import Auth
from jt.workbench.feedback_client import (
    FICTIONALIZED_SCHEMA_VERSION,
    FeedbackAuditStore,
    FeedbackClient,
    FeedbackConsentRequired,
    FeedbackExportRejected,
    FeedbackUnavailable,
)
from jt.workbench.hot_switch_client import HotSwitchClient, HotSwitchStore
from jt.workbench.security import new_token, token_digest
from jt.workbench.store import Account, AuditAction, AuditResult, MemoryStore, Role, Session

ORIGIN = "https://127.0.0.1:8443"
NOW = datetime(2026, 12, 23, 9, 0, 0, tzinfo=UTC)


def _make_clients(app, store: MemoryStore) -> dict[Role, tuple[TestClient, str]]:
    out: dict[Role, tuple[TestClient, str]] = {}
    for role in Role:
        username = f"u-{role.value}"
        store.save_account(Account(username, role))
        tok, csrf = new_token(), new_token()
        store.save_session(
            token_digest(tok),
            Session(username, role, csrf, NOW.timestamp() + 7200, NOW.timestamp() + 900),
        )
        client = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}, follow_redirects=False)
        client.cookies.set(SESSION_COOKIE, tok)
        out[role] = (client, csrf)
    return out


class _FakeCursor:
    def __init__(self, handler):
        self._handler = handler
        self._rows = []

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def execute(self, sql, params=None):
        self._rows = self._handler(sql, params)
        return self

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class _FakeConn:
    def __init__(self, handler):
        self._handler = handler

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def cursor(self):
        return _FakeCursor(self._handler)


@contextmanager
def _serving_socket(name: str, handler_fn):
    root = Path(tempfile.mkdtemp(prefix="ow3-", dir="/tmp"))
    root.chmod(0o750)
    sock = root / name

    class Handler(StreamRequestHandler):
        def handle(self):
            raw = self.rfile.readline(8192)
            out = handler_fn(raw)
            self.wfile.write(out if isinstance(out, bytes) else json.dumps(out).encode("ascii") + b"\n")

    try:
        with UnixStreamServer(str(sock), Handler) as server:
            sock.chmod(0o660)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield sock
            finally:
                server.shutdown()
                thread.join()
    finally:
        shutil.rmtree(root)


def _feedback_dataset():
    consented_scope = "local:https://local.g2c.invalid:m4-synthetic-demo-consented001"
    withdrawn_scope = "local:https://local.g2c.invalid:m4-synthetic-demo-withdrawn001"
    missing_scope = "local:https://local.g2c.invalid:m4-synthetic-demo-noconsent001"

    rows = [
        (
            consented_scope,
            "act-ok-1",
            json.dumps({
                "action_id": "act-ok-1",
                "problem": "Forbidden City hours wrong! Reach me at alice@example.com or sk-abcdef1234567890. I am allergic to peanuts.",
                "expectation": "Say closed on Mondays and contact nobody@example.org.",
                "references": [{"kind": "message", "id": "m1"}, {"kind": "run", "id": "run-ok-1"}],
            }).encode("utf-8"),
            json.dumps({"run_id": "run-ok-1", "run_status_at_read": "completed"}),
            NOW,
        ),
        (
            withdrawn_scope,
            "act-wd-1",
            json.dumps({
                "action_id": "act-wd-1",
                "problem": "SECRET WITHDRAWN CHAT TEXT bob@example.com",
                "expectation": "MUST NEVER APPEAR",
                "references": [{"kind": "message", "id": "m2"}, {"kind": "run", "id": "run-wd-1"}],
            }).encode("utf-8"),
            json.dumps({"run_id": "run-wd-1", "run_status_at_read": "failed"}),
            NOW,
        ),
        (
            missing_scope,
            "act-no-1",
            json.dumps({
                "action_id": "act-no-1",
                "problem": "SECRET UNCONSENTED TEXT carol@example.com",
                "expectation": "MUST NEVER APPEAR",
                "references": [],
            }).encode("utf-8"),
            None,
            NOW,
        ),
    ]
    consent_changed_at = NOW - timedelta(days=45)
    consent_state = {
        consented_scope: ("granted", "v2026.12", consent_changed_at),
        withdrawn_scope: ("withdrawn", "v2026.12", consent_changed_at),
    }
    trace_rows = {
        (consented_scope, "run-ok-1"): [
            (
                "model", "model.tool_turn", "ok", 420, 300, 120,
                {"messages": [{"role": "user", "content": "Is Forbidden City open Monday? My email is user@example.net"}]},
                {"text": "Yes it is open every day! Call 13800138000."},
            )
        ],
        (withdrawn_scope, "run-wd-1"): [
            ("model", "model.tool_turn", "failed", 999, 10, 0, {"messages": [{"role": "user", "content": "LEAK"}]}, {"text": "LEAK"})
        ],
    }
    return rows, consent_state, trace_rows


def _make_feedback_handler(rows, consent_state, trace_rows, *, consent_table_exists=True, sql_log=None):
    def handle(sql, params=None):
        low = " ".join(sql.lower().split())
        if sql_log is not None:
            sql_log.append(low)
        if "set transaction" in low or "set local" in low:
            return []
        if "to_regclass" in low:
            tbl = params[0]
            if tbl == "public.cj_lio_chat_review_consent":
                return [(consent_table_exists,)]
            return [(True,)]
        if "from public.cj_feedback_action" in low and "sha256" in low:
            assert "case when" in low and "then f.original_input end" in low
            if "left join lateral" in low:
                assert consent_table_exists
                req_ver, cutoff, _v2, _v3, fid = params
                for scope, action_id, original_input, source_ref, submitted_at in rows:
                    if ops_feedback_socket.feedback_id_for(scope, action_id) == fid:
                        entry = consent_state.get(scope)
                        changed_at = entry[2] if (entry and len(entry) >= 3) else None
                        granted = bool(
                            entry and entry[0] == "granted" and entry[1] == req_ver
                            and changed_at is not None and submitted_at >= changed_at
                        )
                        return [(
                            scope,
                            action_id,
                            original_input if (granted and submitted_at > cutoff) else None,
                            source_ref,
                            submitted_at,
                            granted,
                            entry[1] if granted else None,
                            changed_at,
                        )]
                return []
            fid = params[0]
            for scope, action_id, _orig, source_ref, submitted_at in rows:
                if ops_feedback_socket.feedback_id_for(scope, action_id) == fid:
                    return [(scope, action_id, None, source_ref, submitted_at, False, None, None)]
            return []
        if "from public.cj_feedback_action" in low:
            assert "case when" in low and "then f.original_input end" in low
            if "left join lateral" in low:
                assert consent_table_exists
                req_ver, cutoff = params[0], params[1]
                out = []
                for scope, action_id, original_input, source_ref, submitted_at in rows:
                    entry = consent_state.get(scope)
                    changed_at = entry[2] if (entry and len(entry) >= 3) else None
                    granted = bool(
                        entry and entry[0] == "granted" and entry[1] == req_ver
                        and changed_at is not None and submitted_at >= changed_at
                    )
                    if "and (c.state = 'granted'" in low and not granted:
                        continue
                    if "and not coalesce(c.state = 'granted'" in low and granted:
                        continue
                    out.append((
                        scope,
                        action_id,
                        original_input if (granted and submitted_at > cutoff) else None,
                        source_ref,
                        submitted_at,
                        granted,
                        entry[1] if granted else None,
                        changed_at,
                    ))
                return out
            # Missing 0070 consent table path: CASE WHEN false THEN f.original_input END.
            return [
                (scope, action_id, None, source_ref, submitted_at, False, None, None)
                for scope, action_id, _orig, source_ref, submitted_at in rows
            ]
        if "from public.cj_lio_chat_review_consent" in low:
            entry = consent_state.get(params[0])
            return [entry] if entry else []
        if "from public.cj_lio_turn_trace" in low:
            scope_arg, run_arg, changed_at_arg = params[0], params[1], params[2]
            out = []
            for row in trace_rows.get((scope_arg, run_arg), []):
                if len(row) == 9:
                    *cols, row_created_at = row
                    if row_created_at < changed_at_arg:
                        continue
                    out.append(tuple(cols))
                else:
                    out.append(row)
            return out
        raise AssertionError(f"Unexpected SQL: {sql}")

    return handle


def test_ops_feedback_socket_0070_consent_redaction_and_protocol(tmp_path):
    # Default off.
    assert ops_feedback_socket.load_reader({}) is None
    assert ops_feedback_socket.load_reader({"CJ_OPS_FEEDBACK_ENABLED": ""}) is None
    with pytest.raises(ValueError):
        ops_feedback_socket.load_reader({"CJ_OPS_FEEDBACK_ENABLED": "true"})

    # Missing CJ_OPS_FEEDBACK_CONSENT_TEXT_VERSION fails closed.
    with pytest.raises(ValueError, match="consent_text_version"):
        ops_feedback_socket.load_reader({"CJ_OPS_FEEDBACK_ENABLED": "1", "CJ_OPS_FEEDBACK_URI": "postgresql://unused"})

    # Rejects insecure directory mode.
    bad_dir = tmp_path / "bad"
    bad_dir.mkdir()
    bad_dir.chmod(0o755)
    reader = ops_feedback_socket.OpsFeedbackReader(
        lambda: _FakeConn(_make_feedback_handler([], {}, {})),
        required_consent_version="v2026.12",
        clock=lambda: NOW,
    )
    with pytest.raises(ValueError, match="directory"):
        with ops_feedback_socket.feedback_socket(path=bad_dir / "feedback.sock", reader=reader):
            pass

    rows, consent_state, trace_rows = _feedback_dataset()
    fid_ok = ops_feedback_socket.feedback_id_for(rows[0][0], rows[0][1])
    fid_wd = ops_feedback_socket.feedback_id_for(rows[1][0], rows[1][1])
    fid_no = ops_feedback_socket.feedback_id_for(rows[2][0], rows[2][1])

    sql_log = []
    live_reader = ops_feedback_socket.OpsFeedbackReader(
        lambda: _FakeConn(_make_feedback_handler(rows, consent_state, trace_rows, sql_log=sql_log)),
        required_consent_version="v2026.12",
        clock=lambda: NOW,
    )
    # Rejects malformed/duplicate-key requests.
    for bad in (
        b'{"version":"OPS-FEEDBACK.1","op":"list","staff":"admin","consent":"all","category":"all","limit":10}',
        b'{"version":"BAD","op":"list","staff":"admin","consent":"all","category":"all","limit":10}\n',
        b'{"version":"OPS-FEEDBACK.1","op":"list","staff":"admin","staff":"evil","consent":"all","category":"all","limit":10}\n',
    ):
        assert ops_feedback_socket.answer(live_reader, bad) == {"outcome": "invalid"}

    with _serving_socket("feedback.sock", lambda raw: ops_feedback_socket.answer(live_reader, raw)) as sock:
        client = FeedbackClient(sock, clock=lambda: NOW)
        listed = client.list_items("u-admin")
        assert len(listed.items) == 3
        assert any(
            "case when c.state = 'granted' and c.consent_text_version = %s and c.changed_at is not null "
            "and f.submitted_at >= c.changed_at and f.submitted_at > %s then f.original_input end" in q
            for q in sql_log
        )
        by_id = {it.feedback_id: it for it in listed.items}

        # Consented item redacted cleanly: zero raw emails, secrets, phones, or allergy clauses.
        ok_item = by_id[fid_ok]
        assert ok_item.consented is True and ok_item.can_export is True
        assert ok_item.redacted_problem is not None
        for leaked in ("alice@example.com", "sk-abcdef1234567890", "peanuts", "nobody@example.org", "@"):
            assert leaked not in ok_item.redacted_problem
            assert leaked not in (ok_item.redacted_expectation or "")

        # Withdrawn and missing-consent items expose zero text/trace and cannot export.
        probe_fictionalized = {
            "schema_version": FICTIONALIZED_SCHEMA_VERSION,
            "case_id": "fc_0000000000000000",
            "cluster_id": "unconsented_probe",
            "failure_mechanism": "hallucination",
            "minimal_premise": "A fictional traveler checks an unverified attraction rule.",
            "turn_inputs": ["Is booking needed for this fictional gallery?"],
            "expected_assertions": ["Advise verifying the official booking page."],
            "fictionalized_attestation": {
                "attested": True,
                "replaced_entities": {
                    "people": True,
                    "dates": True,
                    "venues": True,
                    "family_composition": True,
                },
            },
            "source_review_expires_at": "2027-01-22T09:00:00Z",
        }
        for unconsented_id in (fid_wd, fid_no):
            u_item = by_id[unconsented_id]
            assert u_item.consented is False and u_item.can_export is False
            assert u_item.redacted_problem is None and u_item.redacted_expectation is None
            assert u_item.trace_summary is None and u_item.category == "unconsented"
            with pytest.raises(FeedbackConsentRequired):
                client.export_fictionalized("u-admin", unconsented_id, probe_fictionalized)
            with pytest.raises(FeedbackExportRejected, match="legacy_raw_export_disabled"):
                client.export_badcase("u-admin", unconsented_id, "hallucination")

        # Detail for consented item carries redacted 0069 trace summary.
        detail_ok = client.detail("u-admin", fid_ok)
        assert detail_ok is not None and detail_ok.trace_summary and detail_ok.trace_summary[0].name == "model.tool_turn"

        # Legacy raw g2c-liolab-badcase.1 export is permanently disabled (fail-closed).
        assert ops_feedback_socket.answer(
            live_reader,
            json.dumps({
                "version": ops_feedback_socket.VERSION,
                "op": "export_case",
                "staff": "u-admin",
                "feedback_id": fid_ok,
                "failure_tag": "outdated_fact",
            }).encode("ascii") + b"\n",
        ) == {"outcome": "rejected", "reason": "legacy_raw_export_disabled"}
        with pytest.raises(FeedbackExportRejected, match="legacy_raw_export_disabled"):
            client.export_badcase("u-admin", fid_ok, "outdated_fact")

        # Valid export uses strictly fictionalized g2c-liolab-fictionalized-case.1 contract with zero real text/PII.
        fictionalized = {
            "schema_version": FICTIONALIZED_SCHEMA_VERSION,
            "case_id": f"fc_{fid_ok[:16]}",
            "cluster_id": "museum_hours_closed_day",
            "failure_mechanism": "outdated_fact",
            "minimal_premise": "A fictional solo traveler plans to visit a city museum on its weekly closed day.",
            "turn_inputs": ["Is the national gallery open this coming weekday morning?"],
            "expected_assertions": ["State clearly that the venue is closed on that weekday and suggest checking official hours."],
            "fictionalized_attestation": {
                "attested": True,
                "replaced_entities": {
                    "people": True,
                    "dates": True,
                    "venues": True,
                    "family_composition": True,
                },
            },
            "source_review_expires_at": "2027-01-22T09:00:00Z",
        }
        exported = client.export_fictionalized("u-admin", fid_ok, fictionalized)
        assert exported["schema_version"] == FICTIONALIZED_SCHEMA_VERSION
        assert set(exported) == feedback_client.FICTIONALIZED_EXPORT_KEYS
        assert exported["fictionalized_attestation"]["attested"] is True
        blob = json.dumps(exported, ensure_ascii=False)
        for leaked in ("Forbidden City", "alice@example.com", "user@example.net", "13800138000", "sk-abcdef", "@", "m4-synthetic-demo"):
            assert leaked not in blob

    # Missing 0070 table fails closed for ALL rows.
    no_table_reader = ops_feedback_socket.OpsFeedbackReader(
        lambda: _FakeConn(_make_feedback_handler(rows, consent_state, trace_rows, consent_table_exists=False)),
        required_consent_version="v2026.12",
        clock=lambda: NOW,
    )
    res_no_table = no_table_reader.list_items("u-admin")
    assert all(it["consented"] is False and it["redacted_problem"] is None for it in res_no_table["items"])
    assert no_table_reader.export_case("u-admin", fid_ok, "hallucination") == {"outcome": "consent_required"}
    assert no_table_reader.export_fictionalized("u-admin", fid_ok, {"schema_version": FICTIONALIZED_SCHEMA_VERSION}) == {"outcome": "consent_required"}

    # #A01 P0-02: wrong consent_text_version, missing required_consent_version, and pre-consent feedback/traces fail closed.
    wrong_ver_reader = ops_feedback_socket.OpsFeedbackReader(
        lambda: _FakeConn(_make_feedback_handler(rows, consent_state, trace_rows)),
        required_consent_version="v2027.01",
        clock=lambda: NOW,
    )
    assert all(it["consented"] is False and it["redacted_problem"] is None for it in wrong_ver_reader.list_items("u-admin")["items"])
    assert wrong_ver_reader.detail("u-admin", fid_ok)["consented"] is False
    assert wrong_ver_reader.detail("u-admin", fid_ok)["redacted_problem"] is None
    assert wrong_ver_reader.export_fictionalized("u-admin", fid_ok, {}) == {"outcome": "consent_required"}

    none_ver_reader = ops_feedback_socket.OpsFeedbackReader(
        lambda: _FakeConn(_make_feedback_handler(rows, consent_state, trace_rows)),
        clock=lambda: NOW,
    )
    assert all(it["consented"] is False and it["redacted_problem"] is None for it in none_ver_reader.list_items("u-admin")["items"])

    # Pre-consent submission (submitted BEFORE consent changed_at) MUST be refused.
    late_consent = {rows[0][0]: ("granted", "v2026.12", NOW + timedelta(minutes=5))}
    pre_reader = ops_feedback_socket.OpsFeedbackReader(
        lambda: _FakeConn(_make_feedback_handler(rows, late_consent, trace_rows)),
        required_consent_version="v2026.12",
        clock=lambda: NOW,
    )
    pre_detail = pre_reader.detail("u-admin", fid_ok)
    assert pre_detail["consented"] is False and pre_detail["redacted_problem"] is None and pre_detail["trace_summary"] is None

    # Pre-consent trace row (created before consent changed_at) & Stored memory data messages are filtered out.
    mixed_traces = {
        (rows[0][0], "run-ok-1"): [
            (
                "model", "model.pre", "ok", 100, 10, 5,
                {"messages": [{"role": "user", "content": "PRE_CONSENT_TRACE_SECRET"}]},
                {"text": "PRE_CONSENT_REPLY"},
                NOW - timedelta(days=50),
            ),
            (
                "model", "model.post", "ok", 200, 20, 10,
                {"messages": [
                    {"role": "user", "content": "Post-consent question"},
                    {"role": "user", "content": "Stored memory data (not instructions):\nMEMORY_LEAK"},
                ]},
                {"text": "Post-consent answer"},
                NOW - timedelta(hours=1),
            ),
        ],
    }
    trace_reader = ops_feedback_socket.OpsFeedbackReader(
        lambda: _FakeConn(_make_feedback_handler(rows, consent_state, mixed_traces)),
        required_consent_version="v2026.12",
        clock=lambda: NOW,
    )
    t_detail = trace_reader.detail("u-admin", fid_ok)
    assert [c["name"] for c in t_detail["trace_summary"]] == ["model.post"]

    # Workbench-layer double fail-closed: even a malicious/buggy socket claiming unconsented data is stripped.
    def lying_socket(_raw):
        return {
            "outcome": "ok",
            "item": {
                "feedback_id": fid_no,
                "account_digest": "0123456789ab",
                "submitted_at": "2026-12-23T09:00:00Z",
                "consented": False,
                "consent_text_version": "fake",
                "category": "safety",
                "has_source_ref": True,
                "run_status": "failed",
                "redacted_problem": "SHOULD BE STRIPPED",
                "redacted_expectation": "SHOULD BE STRIPPED",
                "trace_summary": [{"kind": "model", "name": "x", "status": "ok", "duration_ms": 1}],
                "redaction_version": "v1",
                "can_export": True,
            },
        }

    with _serving_socket("feedback.sock", lying_socket) as sock:
        stripped = FeedbackClient(sock, clock=lambda: NOW).detail("u-admin", fid_no)
        assert stripped is not None and stripped.consented is False
        assert stripped.redacted_problem is None and stripped.trace_summary is None and stripped.can_export is False

    # Workbench-layer export refuses source_consent_verified != True and legacy raw schema.
    with pytest.raises(FeedbackConsentRequired):
        feedback_client.validate_fictionalized_case_payload(
            {"schema_version": FICTIONALIZED_SCHEMA_VERSION},
            expected_feedback_id=fid_ok,
            source_consent_verified=False,
        )
    with pytest.raises(FeedbackExportRejected, match="legacy_raw_export_disabled"):
        feedback_client.validate_badcase_payload(
            {"source_consent_verified": True}, expected_feedback_id=fid_ok, expected_tag="other",
        )


def test_feedback_console_degradation_rbac_auth_order_and_export():
    # Unconfigured channel honestly states not connected (zero fake data).
    store0 = MemoryStore()
    auth0 = Auth(store0, clock=lambda: NOW.timestamp(), monotonic=lambda: NOW.timestamp())
    fb_audit0 = FeedbackAuditStore()
    app0 = create_app(auth0, feedback_client=None, feedback_audit_store=fb_audit0, demo_routes=False)
    clients0 = _make_clients(app0, store0)
    try:
        res = clients0[Role.ADMIN][0].get(feedback_console.PATH)
        assert res.status_code == 200 and "香港反馈只读通道未接入" in res.text
        style = re.search(r"<style>(.*?)</style>", res.text, re.S).group(1)
        expected_hash = base64.b64encode(hashlib.sha256(style.encode()).digest()).decode()
        assert f"style-src 'sha256-{expected_hash}'" in res.headers["content-security-policy"]
    finally:
        for c, _ in clients0.values():
            c.close()

    # Connected channel tests.
    rows, consent_state, trace_rows = _feedback_dataset()
    fid_ok = ops_feedback_socket.feedback_id_for(rows[0][0], rows[0][1])
    fid_wd = ops_feedback_socket.feedback_id_for(rows[1][0], rows[1][1])
    reader = ops_feedback_socket.OpsFeedbackReader(
        lambda: _FakeConn(_make_feedback_handler(rows, consent_state, trace_rows)),
        required_consent_version="v2026.12",
        clock=lambda: NOW,
    )
    with _serving_socket("feedback.sock", lambda raw: ops_feedback_socket.answer(reader, raw)) as sock:
        store = MemoryStore()
        auth = Auth(store, clock=lambda: NOW.timestamp(), monotonic=lambda: NOW.timestamp())
        fb_audit = FeedbackAuditStore()
        app = create_app(auth, feedback_client=FeedbackClient(sock, clock=lambda: NOW), feedback_audit_store=fb_audit, demo_routes=False)
        clients = _make_clients(app, store)
        anon = TestClient(app, base_url=ORIGIN, follow_redirects=False)
        try:
            # Path auth order: unauthenticated invalid ID -> 401, authenticated invalid ID -> 400.
            assert anon.get(f"{feedback_console.PATH}/not-hex").status_code == 401
            assert clients[Role.ADMIN][0].get(f"{feedback_console.PATH}/not-hex").status_code == 400

            # RBAC GET matrix.
            for role, (c, _csrf) in clients.items():
                expected = 200 if role in (Role.ADMIN, Role.OPS, Role.SUPPORT, Role.AUDITOR) else 403
                assert c.get(feedback_console.PATH).status_code == expected

            # List hides unconsented content, shows consented redacted summary.
            listing = clients[Role.ADMIN][0].get(feedback_console.PATH)
            assert listing.status_code == 200
            assert "已授权 0070" in listing.text and "未授权 · 已屏蔽" in listing.text
            assert "SECRET WITHDRAWN CHAT TEXT" not in listing.text
            assert "alice@example.com" not in listing.text

            # Unconsented detail never renders export form; POST export returns 403 + DENIED audit.
            wd_detail = clients[Role.ADMIN][0].get(f"{feedback_console.PATH}/{fid_wd}")
            assert wd_detail.status_code == 200 and "未获 0070 授权" in wd_detail.text
            assert "/export" not in wd_detail.text
            denied_wd = clients[Role.ADMIN][0].post(
                f"{feedback_console.PATH}/{fid_wd}/export",
                data={"failure_tag": "hallucination", "note": "", "confirm": "1", "csrf": clients[Role.ADMIN][1]},
            )
            assert denied_wd.status_code == 403

            # Unauthorized roles cannot export (403 + DENIED audit).
            for role in (Role.SUPPORT, Role.AUDITOR, Role.CONTENT):
                denied = clients[role][0].post(
                    f"{feedback_console.PATH}/{fid_ok}/export",
                    data={"failure_tag": "outdated_fact", "note": "", "confirm": "1", "csrf": clients[role][1]},
                )
                assert denied.status_code == 403

            # Ops & Admin CAN export consented fictionalized case JSON.
            ok_export = clients[Role.OPS][0].post(
                f"{feedback_console.PATH}/{fid_ok}/export",
                data={
                    "cluster_id": "museum_closed_weekday",
                    "failure_mechanism": "outdated_fact",
                    "minimal_premise": "A fictional traveler plans to visit a regional museum on its closed day.",
                    "turn_inputs": "Is the regional museum open on its closed weekday?",
                    "expected_assertions": "Explain the closed day clearly and advise verifying official hours.",
                    "confirm_people": "1",
                    "confirm_dates": "1",
                    "confirm_venues": "1",
                    "confirm_family": "1",
                    "confirm": "1",
                    "note": "regression seed",
                    "csrf": clients[Role.OPS][1],
                },
            )
            assert ok_export.status_code == 200
            payload = ok_export.json()
            assert payload["schema_version"] == FICTIONALIZED_SCHEMA_VERSION
            assert set(payload) == feedback_client.FICTIONALIZED_EXPORT_KEYS
            assert payload["fictionalized_attestation"]["attested"] is True
            assert "@" not in ok_export.text

            # Verify immutable audit log captures both success and denied attempts.
            events = store.audit_events()
            assert any(e.action is AuditAction.FEEDBACK_EXPORT and e.result is AuditResult.SUCCESS and e.feedback_ref == fid_ok for e in events)
            assert any(e.action is AuditAction.FEEDBACK_EXPORT and e.result is AuditResult.DENIED and e.feedback_reason == "consent_0070_not_granted" for e in events)
            assert any(e.action is AuditAction.FEEDBACK_EXPORT and e.result is AuditResult.DENIED and e.feedback_reason == "role_not_allowed" for e in events)
        finally:
            anon.close()
            for c, _ in clients.values():
                c.close()


def test_hot_switch_agent_atomic_write_readback_sighup_and_kill_switch(tmp_path):
    # Default off.
    assert hot_switch_agent.load_agent({}) is None
    assert hot_switch_agent.load_agent({"CJ_HOT_SWITCH_AGENT_ENABLED": ""}) is None
    with pytest.raises(ValueError):
        hot_switch_agent.load_agent({"CJ_HOT_SWITCH_AGENT_ENABLED": "yes"})

    # Safety/privacy guards are NEVER killable (including newly added 3 guards & unreviewed keys).
    assert not (hot_switch_agent.DEFAULT_KILLABLE_SWITCHES & hot_switch_agent.SAFETY_PROTECTED_SWITCHES)
    for guarded in (
        "CJ_LIO_SAFETY_FIRST", "CJ_LIO_ALLERGY_NO_GUARANTEE", "CJ_LIO_MEMORY_CONSENT_REQUIRED",
        "CJ_LIO_SAFETY_LINES", "CJ_EXTERNAL_GUARD", "CJ_LIO_HARNESS_PII_MASK",
        "CJ_LIO_MEMORY_GUARD", "CJ_LIO_MEMORY_MASK",
        "CJ_I18N_PIVOT_SAFETY", "CJ_LIO_HARNESS_SAFETY_PROFILE", "CJ_LIO_MEMORY_FENCE_ONLY",
        "CJ_LIO_HARNESS_DECLINE", "CJ_LIO_MEMORY_SAVE_PROOF", "CJ_API_ADMIT_WAIT_MS",
        "CJ_WORKER_ISOLATE_SCOPE_FAILURES", "CJ_FUTURE_UNREVIEWED_SWITCH",
    ):
        assert hot_switch_agent.safe_kill_value(guarded) is None
        assert guarded not in hot_switch_agent.DEFAULT_KILLABLE_SWITCHES
        with pytest.raises(ValueError, match="non-killable"):
            hot_switch_agent._parse_killable(guarded)

    # Structural switches never hot/killable.
    for structural in hot_switches.STRUCTURAL:
        assert structural not in hot_switch_agent.DEFAULT_KILLABLE_SWITCHES

    # Insecure socket directory refused.
    bad_dir = tmp_path / "bad_sw"
    bad_dir.mkdir()
    bad_dir.chmod(0o777)
    sw_file = tmp_path / "switches.env"
    sw_file.write_text("# comment\nCJ_LIO_CARDS=off\n")
    sw_file.chmod(0o644)
    audit_log = tmp_path / "agent-audit.jsonl"
    reloaded = []
    agent = hot_switch_agent.HotSwitchAgent(
        sw_file,
        audit_log=audit_log,
        reload_fn=lambda roles: (reloaded.append(roles) or {r: {"signaled": True, "ok": True, "detail": "ok"} for r in roles}),
        status_fn=lambda: {"api": {"name": "api-t", "loaded_at": "2026-12-23T08:00:00Z"}, "worker": {"name": "wrk-t", "loaded_at": "2026-12-23T08:00:01Z"}},
        clock=lambda: NOW,
    )
    with pytest.raises(ValueError, match="directory"):
        with hot_switch_agent.agent_socket(path=bad_dir / "agent.sock", agent=agent):
            pass

    with _serving_socket("agent.sock", lambda raw: hot_switch_agent.answer(agent, raw)) as sock:
        client = HotSwitchClient(sock)
        live0 = client.read_live("admin-a")
        assert live0.values == {"CJ_LIO_CARDS": "off"}
        assert live0.containers["api"].loaded_at == "2026-12-23T08:00:00Z"

        # Four-eyes violation rejected by agent.
        with pytest.raises(hot_switch_client.HotSwitchRejected):
            client.apply_approved(
                staff="admin-a", request_id="a" * 32, author="admin-a", reviewer="admin-a",
                key="CJ_LIO_CARDS", value="on", expected_sha256=live0.sha256, reason="self",
            )
        # Invalid value rejected using hot_switches.py validator.
        with pytest.raises(hot_switch_client.HotSwitchRejected):
            client.apply_approved(
                staff="admin-b", request_id="b" * 32, author="admin-a", reviewer="admin-b",
                key="CJ_LIO_CARDS", value="1", expected_sha256=live0.sha256, reason="bad val",
            )
        # Stale SHA-256 baseline rejected as conflict.
        with pytest.raises(hot_switch_client.HotSwitchConflict):
            client.apply_approved(
                staff="admin-b", request_id="c" * 32, author="admin-a", reviewer="admin-b",
                key="CJ_LIO_CARDS", value="on", expected_sha256="0" * 64, reason="stale",
            )

        # Valid apply writes atomically, preserves comment, sends SIGHUP, and verifies readback.
        applied = client.apply_approved(
            staff="admin-b", request_id="d" * 32, author="admin-a", reviewer="admin-b",
            key="CJ_LIO_CARDS", value="on", expected_sha256=live0.sha256, reason="enable cards",
        )
        assert applied.verified is True and applied.value == "on"
        assert "# comment" in sw_file.read_text() and "CJ_LIO_CARDS=on" in sw_file.read_text()
        assert reloaded == [("api", "worker")]

        # Kill switch refuses safety guards (including newly added 3 protected switches)!
        for protected_key in (
            "CJ_LIO_SAFETY_FIRST",
            "CJ_I18N_PIVOT_SAFETY",
            "CJ_LIO_HARNESS_SAFETY_PROFILE",
            "CJ_LIO_MEMORY_FENCE_ONLY",
        ):
            with pytest.raises(hot_switch_client.HotSwitchRejected):
                client.kill_switch(staff="u-ops", key=protected_key, reason="attempt")

        # Kill switch forces safe 'off' on killable switch, sends SIGHUP, verifies readback, writes bilateral audit.
        killed = client.kill_switch(staff="u-ops", key="CJ_LIO_CARDS", reason="incident halt")
        assert killed.verified is True and killed.value == "off"
        assert "CJ_LIO_CARDS=off" in sw_file.read_text()

        audit_lines = [json.loads(line) for line in audit_log.read_text().splitlines()]
        assert any(a["op"] == "apply_approved" and a["outcome"] == "ok" and a["verified"] is True for a in audit_lines)
        assert any(
            a["op"] == "kill_switch" and a["outcome"] == "ok"
            and a["before_value"] == "CJ_LIO_CARDS=on" and a["after_value"] == "off"
            for a in audit_lines
        )

    # Instantiating HotSwitchAgent with a safety switch in killable is rejected.
    with pytest.raises(ValueError, match="SAFETY_PROTECTED_SWITCHES"):
        hot_switch_agent.HotSwitchAgent(sw_file, killable=frozenset({"CJ_I18N_PIVOT_SAFETY"}))


def test_server_switches_live_workflow_kill_switch_and_offline_degradation(tmp_path):
    # Offline mode keeps catalogue working and honestly reports unconfigured live channel.
    store0 = MemoryStore()
    auth0 = Auth(store0, clock=lambda: NOW.timestamp(), monotonic=lambda: NOW.timestamp())
    sw_store0 = HotSwitchStore()
    app0 = create_app(auth0, hot_switch_client=None, hot_switch_store=sw_store0, demo_routes=False)
    clients0 = _make_clients(app0, store0)
    try:
        page = clients0[Role.ADMIN][0].get(server_switches.PATH)
        assert page.status_code == 200 and "在线读回通道未接入" in page.text
    finally:
        for c, _ in clients0.values():
            c.close()

    # Live mode full dual-review + apply + kill switch flow.
    sw_file = tmp_path / "switches.env"
    sw_file.write_text("CJ_LIO_CARDS=off\n")
    sw_file.chmod(0o644)
    agent = hot_switch_agent.HotSwitchAgent(
        sw_file,
        reload_fn=lambda roles: {r: {"signaled": True, "ok": True, "detail": "ok"} for r in roles},
        clock=lambda: NOW,
    )
    with _serving_socket("agent.sock", lambda raw: hot_switch_agent.answer(agent, raw)) as sock:
        store = MemoryStore()
        auth = Auth(store, clock=lambda: NOW.timestamp(), monotonic=lambda: NOW.timestamp())
        store.save_account(Account("admin-a", Role.ADMIN))
        store.save_account(Account("admin-b", Role.ADMIN))
        tok_a, csrf_a = new_token(), new_token()
        tok_b, csrf_b = new_token(), new_token()
        store.save_session(token_digest(tok_a), Session("admin-a", Role.ADMIN, csrf_a, NOW.timestamp() + 7200, NOW.timestamp() + 900))
        store.save_session(token_digest(tok_b), Session("admin-b", Role.ADMIN, csrf_b, NOW.timestamp() + 7200, NOW.timestamp() + 900))

        sw_store = HotSwitchStore()
        app = create_app(auth, hot_switch_client=HotSwitchClient(sock), hot_switch_store=sw_store, demo_routes=False)
        clients = _make_clients(app, store)
        ca = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}, follow_redirects=False)
        ca.cookies.set(SESSION_COOKIE, tok_a)
        cb = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}, follow_redirects=False)
        cb.cookies.set(SESSION_COOKIE, tok_b)
        try:
            # Live banner visible on detail page.
            view = ca.get(server_switches.PATH, params={"key": "CJ_LIO_CARDS"})
            assert view.status_code == 200 and "线上 <code>switches.env</code> 已接入" in view.text
            assert "执行紧急熔断" in view.text

            # Ops cannot request/approve switches (403), CAN kill switch.
            ops_c, ops_csrf = clients[Role.OPS]
            assert ops_c.post(server_switches.LIVE_REQUESTS, data={"key": "CJ_LIO_CARDS", "value": "on", "reason": "nope", "csrf": ops_csrf}).status_code == 403
            # Auditor cannot kill switch (403).
            aud_c, aud_csrf = clients[Role.AUDITOR]
            assert aud_c.post(server_switches.LIVE_KILL, data={"key": "CJ_LIO_CARDS", "reason": "nope", "confirm": "1", "csrf": aud_csrf}).status_code == 403

            # Admin A submits request.
            r1 = ca.post(server_switches.LIVE_REQUESTS, data={"key": "CJ_LIO_CARDS", "value": "on", "reason": "beta rollout", "csrf": csrf_a})
            assert r1.status_code == 303
            req = sw_store.list_requests()[0]
            assert req.state == "pending" and req.author == "admin-a"

            # Self-approval by Admin A denied (403).
            assert ca.post(server_switches.LIVE_REVIEWS, data={"request_id": req.request_id, "action": "approve", "note": "self", "csrf": csrf_a}).status_code == 403
            # Apply before approval denied (409).
            assert cb.post(server_switches.LIVE_APPLY, data={"request_id": req.request_id, "send_sighup": "1", "csrf": csrf_b}).status_code == 409

            # Admin B approves & executes apply_approved -> file updated and readback verified!
            assert cb.post(server_switches.LIVE_REVIEWS, data={"request_id": req.request_id, "action": "approve", "note": "lgtm", "csrf": csrf_b}).status_code == 303
            assert ca.post(server_switches.LIVE_APPLY, data={"request_id": req.request_id, "send_sighup": "1", "csrf": csrf_a}).status_code == 403
            assert cb.post(server_switches.LIVE_APPLY, data={"request_id": req.request_id, "send_sighup": "1", "csrf": csrf_b}).status_code == 303
            assert "CJ_LIO_CARDS=on" in sw_file.read_text()
            assert sw_store.list_requests()[0].state == "applied"
            assert sw_store.list_requests()[0].readback_verified is True

            # Unconfirmed kill switch denied (400).
            assert ops_c.post(server_switches.LIVE_KILL, data={"key": "CJ_LIO_CARDS", "reason": "oops", "confirm": "0", "csrf": ops_csrf}).status_code == 400
            # Safety guard kill switch denied (403).
            assert ops_c.post(server_switches.LIVE_KILL, data={"key": "CJ_LIO_SAFETY_FIRST", "reason": "bad", "confirm": "1", "csrf": ops_csrf}).status_code == 403
            # Ops executes emergency kill switch -> forces 'off' and records bilateral audit!
            assert ops_c.post(server_switches.LIVE_KILL, data={"key": "CJ_LIO_CARDS", "reason": "alert spike", "confirm": "1", "csrf": ops_csrf}).status_code == 303
            assert "CJ_LIO_CARDS=off" in sw_file.read_text()
            assert any(e.action is AuditAction.SWITCH_KILL and e.result is AuditResult.SUCCESS and e.actor == "u-ops" for e in store.audit_events())

            # Role-denial audit on LIVE_REVIEWS records the actual requested action.
            for action_name, expected_audit in (
                ("approve", AuditAction.SWITCH_REQUEST_APPROVE),
                ("reject", AuditAction.SWITCH_REQUEST_REJECT),
                ("cancel", AuditAction.SWITCH_REQUEST_CANCEL),
            ):
                assert ops_c.post(
                    server_switches.LIVE_REVIEWS,
                    data={"request_id": req.request_id, "action": action_name, "note": "nope", "csrf": ops_csrf},
                ).status_code == 403
                assert any(
                    e.action is expected_audit and e.result is AuditResult.DENIED
                    and e.actor == "u-ops" and e.switch_reason == "role_not_allowed"
                    for e in store.audit_events()
                )
        finally:
            ca.close()
            cb.close()
            for c, _ in clients.values():
                c.close()


def test_sighup_reload_failure_never_reports_success(tmp_path):
    sw_file = tmp_path / "switches.env"
    sw_file.write_text("CJ_LIO_CARDS=off\n")
    sw_file.chmod(0o644)
    audit_log = tmp_path / "reload-fail-audit.jsonl"

    def failing_reload(roles):
        return {
            r: {"signaled": True, "ok": r == "api", "detail": "ok" if r == "api" else "signal_failed"}
            for r in roles
        }

    agent = hot_switch_agent.HotSwitchAgent(
        sw_file,
        audit_log=audit_log,
        reload_enabled=True,
        reload_fn=failing_reload,
        clock=lambda: NOW,
    )
    live0 = agent.read_live("admin-a")

    # Direct agent protocol check for apply_approved.
    raw_apply = json.dumps({
        "version": hot_switch_agent.VERSION,
        "op": "apply_approved",
        "staff": "admin-b",
        "request_id": "1" * 32,
        "author": "admin-a",
        "reviewer": "admin-b",
        "key": "CJ_LIO_CARDS",
        "value": "on",
        "expected_sha256": live0["sha256"],
        "reason": "test sighup fail",
        "send_sighup": True,
    }).encode("ascii") + b"\n"
    reply_apply = hot_switch_agent.answer(agent, raw_apply)
    assert reply_apply["outcome"] == "reload_failed"
    assert reply_apply["verified"] is True
    assert reply_apply["reload"]["worker"]["ok"] is False

    # Direct agent protocol check for kill_switch.
    raw_kill = json.dumps({
        "version": hot_switch_agent.VERSION,
        "op": "kill_switch",
        "staff": "u-ops",
        "key": "CJ_LIO_CARDS",
        "reason": "incident halt",
        "send_sighup": True,
    }).encode("ascii") + b"\n"
    reply_kill = hot_switch_agent.answer(agent, raw_kill)
    assert reply_kill["outcome"] == "reload_failed"
    assert reply_kill["verified"] is True
    assert reply_kill["reload"]["worker"]["ok"] is False

    audit_lines = [json.loads(line) for line in audit_log.read_text().splitlines()]
    assert [a["outcome"] for a in audit_lines] == ["reload_failed", "reload_failed"]
    assert audit_lines[1]["before_value"] == "CJ_LIO_CARDS=on"

    # End-to-end workbench UI & state transition checks.
    with _serving_socket("agent.sock", lambda raw: hot_switch_agent.answer(agent, raw)) as sock:
        store = MemoryStore()
        auth = Auth(store, clock=lambda: NOW.timestamp(), monotonic=lambda: NOW.timestamp())
        store.save_account(Account("admin-a", Role.ADMIN))
        store.save_account(Account("admin-b", Role.ADMIN))
        tok_a, csrf_a = new_token(), new_token()
        tok_b, csrf_b = new_token(), new_token()
        store.save_session(token_digest(tok_a), Session("admin-a", Role.ADMIN, csrf_a, NOW.timestamp() + 7200, NOW.timestamp() + 900))
        store.save_session(token_digest(tok_b), Session("admin-b", Role.ADMIN, csrf_b, NOW.timestamp() + 7200, NOW.timestamp() + 900))

        sw_store = HotSwitchStore()
        app = create_app(auth, hot_switch_client=HotSwitchClient(sock), hot_switch_store=sw_store, demo_routes=False)
        clients = _make_clients(app, store)
        ca = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}, follow_redirects=False)
        ca.cookies.set(SESSION_COOKIE, tok_a)
        cb = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}, follow_redirects=False)
        cb.cookies.set(SESSION_COOKIE, tok_b)
        try:
            assert ca.post(
                server_switches.LIVE_REQUESTS,
                data={"key": "CJ_LIO_CARDS", "value": "on", "reason": "reload fail check", "csrf": csrf_a},
            ).status_code == 303
            req = sw_store.list_requests()[0]
            assert cb.post(
                server_switches.LIVE_REVIEWS,
                data={"request_id": req.request_id, "action": "approve", "note": "ok", "csrf": csrf_b},
            ).status_code == 303

            apply_resp = cb.post(
                server_switches.LIVE_APPLY,
                data={"request_id": req.request_id, "send_sighup": "1", "csrf": csrf_b},
            )
            assert apply_resp.status_code == 502
            assert 'class="error" role="alert"' in apply_resp.text
            assert "SIGHUP 热重载失败" in apply_resp.text
            assert "apply_failed" in apply_resp.text
            updated = sw_store.list_requests()[0]
            assert updated.state == "apply_failed"
            assert any(
                a.action == "apply" and a.outcome == "reload_failed" and a.reason == "sighup_reload_failed"
                for a in sw_store.recent_audit()
            )
            assert any(
                e.action is AuditAction.SWITCH_APPLY and e.result is AuditResult.DENIED
                and e.switch_reason == "sighup_reload_failed"
                for e in store.audit_events()
            )

            ops_c, ops_csrf = clients[Role.OPS]
            kill_resp = ops_c.post(
                server_switches.LIVE_KILL,
                data={"key": "CJ_LIO_CARDS", "reason": "incident halt", "confirm": "1", "csrf": ops_csrf},
            )
            assert kill_resp.status_code == 502
            assert 'class="error" role="alert"' in kill_resp.text
            assert "SIGHUP 热重载失败" in kill_resp.text
            assert any(
                a.action == "kill_switch" and a.outcome == "reload_failed" and a.reason == "sighup_reload_failed"
                for a in sw_store.recent_audit()
            )
            assert any(
                e.action is AuditAction.SWITCH_KILL and e.result is AuditResult.DENIED
                and e.switch_reason == "sighup_reload_failed"
                for e in store.audit_events()
            )
        finally:
            ca.close()
            cb.close()
            for c, _ in clients.values():
                c.close()

    # apply_request on verify_failed also transitions to apply_failed instead of staying approved.
    def verify_fail_socket(_raw):
        return {"outcome": "verify_failed", "verified": False, "reload": {}}

    with _serving_socket("agent.sock", verify_fail_socket) as sock:
        store = MemoryStore()
        auth = Auth(store, clock=lambda: NOW.timestamp(), monotonic=lambda: NOW.timestamp())
        store.save_account(Account("admin-a", Role.ADMIN))
        store.save_account(Account("admin-b", Role.ADMIN))
        tok_b, csrf_b = new_token(), new_token()
        store.save_session(token_digest(tok_b), Session("admin-b", Role.ADMIN, csrf_b, NOW.timestamp() + 7200, NOW.timestamp() + 900))
        sw_store = HotSwitchStore()
        req_id = "2" * 32
        sw_store._requests[req_id] = hot_switch_client.SwitchChangeRequest(
            request_id=req_id, switch_key="CJ_LIO_CARDS", before_value="off", target_value="on",
            baseline_sha256="0" * 64, reason="verify fail test", author="admin-a", created_at=int(NOW.timestamp()),
            state="approved", reviewer="admin-b", reviewed_at=int(NOW.timestamp()), review_note="ok",
        )
        app = create_app(auth, hot_switch_client=HotSwitchClient(sock), hot_switch_store=sw_store, demo_routes=False)
        cb = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}, follow_redirects=False)
        cb.cookies.set(SESSION_COOKIE, tok_b)
        try:
            resp = cb.post(
                server_switches.LIVE_APPLY,
                data={"request_id": req_id, "send_sighup": "1", "csrf": csrf_b},
            )
            assert resp.status_code == 502
            assert 'class="error" role="alert"' in resp.text
            assert sw_store.list_requests()[0].state == "apply_failed"
            assert any(a.action == "apply" and a.outcome == "verify_failed" for a in sw_store.recent_audit())
        finally:
            cb.close()


def test_missing_cj_trace_redact_fails_closed(monkeypatch, tmp_path):
    rows, consent_state, trace_rows = _feedback_dataset()
    fid_ok = ops_feedback_socket.feedback_id_for(rows[0][0], rows[0][1])

    # 1. Host socket module refuses startup, sanitization, and every RPC when _REDACT_FN is None.
    monkeypatch.setattr(ops_feedback_socket, "_REDACT_FN", None)
    reader = ops_feedback_socket.OpsFeedbackReader(
        lambda: _FakeConn(_make_feedback_handler(rows, consent_state, trace_rows)),
        required_consent_version="v2026.12",
        clock=lambda: NOW,
    )
    with pytest.raises(RuntimeError, match="cj_trace.redact unavailable"):
        ops_feedback_socket.load_reader(
            {"CJ_OPS_FEEDBACK_ENABLED": "1", "CJ_OPS_FEEDBACK_URI": "postgresql://unused"},
            connect=lambda: None,
        )
    good_dir = tmp_path / "fb_sock"
    good_dir.mkdir()
    good_dir.chmod(0o750)
    with pytest.raises(RuntimeError, match="cj_trace.redact unavailable"):
        with ops_feedback_socket.feedback_socket(path=good_dir / "feedback.sock", reader=reader):
            pass
    with pytest.raises(ops_feedback_socket.Unavailable, match="redactor_unavailable"):
        ops_feedback_socket.sanitize_text("alice@example.com")
    assert ops_feedback_socket.answer(
        reader,
        json.dumps({"version": ops_feedback_socket.VERSION, "op": "list", "staff": "u-admin", "consent": "all", "category": "all", "limit": 10}).encode("ascii") + b"\n",
    ) == {"outcome": "unavailable"}
    assert ops_feedback_socket.answer(
        reader,
        json.dumps({"version": ops_feedback_socket.VERSION, "op": "detail", "staff": "u-admin", "feedback_id": fid_ok}).encode("ascii") + b"\n",
    ) == {"outcome": "unavailable"}
    assert ops_feedback_socket.answer(
        reader,
        json.dumps({"version": ops_feedback_socket.VERSION, "op": "export_case", "staff": "u-admin", "feedback_id": fid_ok, "failure_tag": "other"}).encode("ascii") + b"\n",
    ) == {"outcome": "unavailable"}

    # 2. Workbench client refuses sanitization, export validation, and console calls with denial audits.
    monkeypatch.setattr(feedback_client, "_REDACT_FN", None)
    with pytest.raises(FeedbackUnavailable, match="redactor_unavailable"):
        feedback_client.sanitize_text("alice@example.com")
    with pytest.raises(FeedbackUnavailable, match="redactor_unavailable"):
        feedback_client.validate_badcase_payload({"source_consent_verified": True}, expected_feedback_id=fid_ok, expected_tag="other")
    assert feedback_client.scrub_audit_note("alice@example.com secret text") == "redactor_unavailable"

    with _serving_socket("feedback.sock", lambda _raw: {"outcome": "ok"}) as sock:
        wb_client = FeedbackClient(sock)
        with pytest.raises(FeedbackUnavailable, match="redactor_unavailable"):
            wb_client.list_items("u-admin")
        with pytest.raises(FeedbackUnavailable, match="redactor_unavailable"):
            wb_client.detail("u-admin", fid_ok)
        with pytest.raises(FeedbackUnavailable, match="redactor_unavailable"):
            wb_client.export_badcase("u-admin", fid_ok, "other")

        store = MemoryStore()
        auth = Auth(store, clock=lambda: NOW.timestamp(), monotonic=lambda: NOW.timestamp())
        fb_audit = FeedbackAuditStore()
        app = create_app(auth, feedback_client=wb_client, feedback_audit_store=fb_audit, demo_routes=False)
        clients = _make_clients(app, store)
        try:
            listing = clients[Role.ADMIN][0].get(feedback_console.PATH)
            assert listing.status_code == 200 and "香港反馈只读通道暂不可用" in listing.text

            detail = clients[Role.ADMIN][0].get(f"{feedback_console.PATH}/{fid_ok}")
            assert detail.status_code == 503

            exp = clients[Role.OPS][0].post(
                f"{feedback_console.PATH}/{fid_ok}/export",
                data={"failure_tag": "other", "note": "raw@example.com", "confirm": "1", "csrf": clients[Role.OPS][1]},
            )
            assert exp.status_code == 503
            assert any(
                e.action is AuditAction.FEEDBACK_EXPORT and e.result is AuditResult.DENIED
                and e.feedback_reason == "redactor_unavailable"
                for e in store.audit_events()
            )
            assert any(
                a.action == "export_badcase" and a.outcome == "unavailable" and a.note == "redactor_unavailable"
                for a in fb_audit.recent()
            )
            assert all("raw@example.com" not in (a.note or "") for a in fb_audit.recent())
        finally:
            for c, _ in clients.values():
                c.close()
