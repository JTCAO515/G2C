"""OW4 (#3568) comprehensive tests:
1. OPS-CONCIERGE.1 host socket (`deploy/hk/ops_concierge_socket.py`) + `ConciergeClient` + `/admin/concierge`:
   default-off switch, 0750/2750 dir check, flock, duplicate JSON key rejection, SERVICE-REQUEST@1 state
   machine alignment (list, detail, advance with quote/escort, clear_note), SLA/outcome_unknown alerts,
   unknown_outcome reconciliation alert, fail-closed unconfigured state (zero fake rows), auth-before-path-ID,
   5-role RBAC matrix, production mode keeps /queue, /cases, /operations at 404.
2. `/admin/growth` console:
   real `early_access_requests` 9-channel funnel aggregation, `SRC-...` postcard attribution funnel,
   coarse `/guides` & 4 micro-tools JSON snapshot import validation (zero PII/email/IP, duplicate key reject,
   conversions <= clicks <= impressions), honest empty state banner, 5-role RBAC matrix.
3. OPS-BILLING.1 host socket (`deploy/hk/ops_billing_socket.py`) + `BillingClient` + `/admin/billing`:
   default-off switch, 0750/2750 dir check, flock, duplicate JSON key rejection, honest `source_ready: false`,
   unconfigured fail-closed banner, promo code registry storing ONLY mask + SHA-256 (zero plaintext code in
   store/audit/HTML), duplicate hash conflict, mandatory disable reason, four-eyes refund tickets
   (`author != reviewer`), auth-before-path-ID, 5-role RBAC matrix, CSP sha256 match, XSS escaping.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
from datetime import UTC, datetime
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

from deploy.hk import ops_billing_socket, ops_concierge_socket
from jt.workbench import billing_console, concierge_client, concierge_console, early_access, growth_console
from jt.workbench.app import SESSION_COOKIE, create_app
from jt.workbench.auth import AccessDenied, Auth
from jt.workbench.security import new_token, token_digest
from jt.workbench.store import Account, AuditAction, AuditResult, MemoryStore, Role, Session

ORIGIN = "https://127.0.0.1:8443"
NOW = datetime(2026, 12, 23, 12, 0, 0, tzinfo=UTC)
REQ_ID = "sr_" + "a" * 32
REQ_ID_2 = "sr_" + "b" * 32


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


class _FakeOpsConsole:
    """In-memory SERVICE-REQUEST@1 OpsConsole double matching cj_service_request.ops.OpsConsole."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.requests: dict[str, dict] = {
            REQ_ID: {
                "request_id": REQ_ID,
                "state": "submitted",
                "submitted_at": "2026-12-23T06:00:00Z",
                "note_cleared_at": None,
                "details": {
                    "service_date": "2026-12-28",
                    "time_window": "half_day_am",
                    "venue": "Canton Fair Hall A",
                    "customer_name": "Alex <script>alert(1)</script>",
                    "contact_phone": "+14155550101",
                    "meeting_purpose": "Supplier meeting",
                    "counterpart": None,
                    "note": "Misreceived note",
                },
                "human_service": {"provided_by_human": True, "escort_display_name": None, "arrival": None},
                "quote": None,
                "history": [{"seq": 1, "from": None, "to": "submitted", "at": "2026-12-23T06:00:00Z",
                             "actor": {"kind": "system", "staff_ref": None},
                             "evidence": {"kind": "receipt", "body": "hash"}}],
                "staff_targets": ["accepted", "unavailable", "user_cancelled"],
            },
            REQ_ID_2: {
                "request_id": REQ_ID_2,
                "state": "outcome_unknown",
                "submitted_at": "2026-12-23T11:30:00Z",
                "note_cleared_at": None,
                "details": {"service_date": "2026-12-29", "time_window": "full_day", "venue": "GZ East", "note": None},
                "human_service": {"provided_by_human": True},
                "quote": None,
                "history": [],
                "staff_targets": ["completed", "unavailable"],
            },
        }
        self.fail_next_write: Exception | None = None

    def list_requests(self, staff_ref: str):
        self.calls.append(("list", staff_ref))
        return [
            {
                "request_id": r["request_id"], "state": r["state"],
                "submitted_at": r["submitted_at"],
                "service_date": r["details"].get("service_date"),
                "time_window": r["details"].get("time_window"),
            }
            for r in self.requests.values()
        ]

    def detail(self, staff_ref: str, request_id: str):
        self.calls.append(("detail", staff_ref, request_id))
        if request_id not in self.requests:
            class NotFound(Exception):
                pass
            raise NotFound()
        return self.requests[request_id]

    def advance(self, staff_ref: str, request_id: str, target: str, evidence_body: str, *, quote=None, escort=None):
        self.calls.append(("advance", staff_ref, request_id, target, quote, escort))
        if self.fail_next_write is not None:
            exc = self.fail_next_write
            self.fail_next_write = None
            raise exc
        rec = self.requests[request_id]
        next_map = {
            "submitted": ("accepted", "unavailable", "user_cancelled"),
            "accepted": ("quoted", "unavailable", "user_cancelled"),
            "quoted": ("quoted", "arranged", "unavailable", "user_cancelled"),
            "arranged": ("in_progress", "unavailable", "user_cancelled", "outcome_unknown"),
            "in_progress": ("completed", "outcome_unknown"),
            "outcome_unknown": ("completed", "unavailable"),
        }
        if target not in next_map.get(rec["state"], ()):
            class InvalidTransition(Exception):
                pass
            raise InvalidTransition()
        old = rec["state"]
        rec["state"] = target
        if quote is not None:
            rec["quote"] = quote
        if escort is not None:
            rec["human_service"] = {**rec["human_service"], **escort}
        rec["history"].append({
            "seq": len(rec["history"]) + 1, "from": old, "to": target,
            "at": "2026-12-23T12:00:00Z", "actor": {"kind": "staff", "staff_ref": staff_ref},
            "evidence": {"kind": concierge_client.EVIDENCE[target], "body": evidence_body},
        })
        rec["staff_targets"] = sorted(next_map.get(target, ()))
        return rec

    def clear_note(self, staff_ref: str, request_id: str):
        self.calls.append(("clear_note", staff_ref, request_id))
        rec = self.requests[request_id]
        if not rec["details"].get("note") or rec["note_cleared_at"] is not None:
            class InvalidInput(Exception):
                pass
            raise InvalidInput("no note to clear")
        rec["details"]["note"] = None
        rec["note_cleared_at"] = "2026-12-23T12:05:00Z"
        return rec


@contextmanager
def _fake_cursor_conn(handler):
    class _Cur:
        def __init__(self):
            self._rows = []

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def execute(self, sql, params=None):
            self._rows = handler(sql, params)
            return self

        def fetchone(self):
            return self._rows[0] if self._rows else None

    class _Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def cursor(self):
            return _Cur()

    yield lambda: _Conn()


def test_concierge_socket_security_contract_and_state_machine():
    # Default off.
    assert ops_concierge_socket.enabled({}) is False
    assert ops_concierge_socket.load_console({}) is None
    with pytest.raises(ValueError):
        ops_concierge_socket.enabled({ops_concierge_socket.ENABLED_ENV: "yes"})

    root = Path(tempfile.mkdtemp(prefix="ow4-cg-", dir="/tmp"))
    try:
        # Bad directory permission rejected.
        root.chmod(0o755)
        fake = _FakeOpsConsole()
        sock = root / "concierge.sock"
        with pytest.raises(ValueError, match="directory"):
            with ops_concierge_socket.concierge_socket(path=sock, console=fake):
                pass

        root.chmod(0o750)
        audit_log = root / "audit.jsonl"
        with ops_concierge_socket.concierge_socket(path=sock, console=fake, audit_log=audit_log):
            assert (sock.stat().st_mode & 0o777) == 0o660
            # Duplicate flock rejected.
            with pytest.raises(ValueError, match="already served"):
                with ops_concierge_socket.concierge_socket(path=sock, console=fake):
                    pass
            # Duplicate JSON key rejected.
            dup = b'{"version":"OPS-CONCIERGE.1","version":"OPS-CONCIERGE.1","op":"list","staff":"alice"}\n'
            assert ops_concierge_socket.answer(fake, dup)["outcome"] == "invalid"

            client = concierge_client.ConciergeClient(sock)
            items = client.list_requests("u-ops", now=NOW)
            assert len(items) == 2
            by_id = {i.request_id: i for i in items}
            assert by_id[REQ_ID].sla_alert == "overdue"
            assert by_id[REQ_ID_2].sla_alert == "reconcile"

            # Advance submitted -> accepted -> quoted -> arranged.
            det = client.advance("u-ops", REQ_ID, "accepted", "Claimed by duty lead")
            assert det.state == "accepted"
            with pytest.raises(concierge_client.ConciergeError):
                # Non-quote target with quote payload rejected.
                client.advance(
                    "u-ops", REQ_ID, "unavailable", "no staff",
                    quote={"amount_minor": 100, "currency": "CNY", "payment": "outside_app",
                           "instructions_en": "pay", "instructions_zh": "付"},
                )
            det = client.advance(
                "u-ops", REQ_ID, "quoted", "Quoted standard half day",
                quote={"amount_minor": 48000, "currency": "CNY", "payment": "outside_app",
                       "instructions_en": "Pay outside app", "instructions_zh": "应用外支付"},
            )
            assert det.state == "quoted" and det.quote["amount_minor"] == 48000
            det = client.advance(
                "u-ops", REQ_ID, "arranged", "Escort confirmed",
                escort={"escort_display_name": "Lin",
                        "arrival": {"local_time": "2026-12-28T09:00", "place": "Gate A"}},
            )
            assert det.state == "arranged" and det.human_service["escort_display_name"] == "Lin"
            # Illegal transition returns conflict.
            with pytest.raises(concierge_client.ConciergeConflict):
                client.advance("u-ops", REQ_ID, "accepted", "bad backward jump")
            # Unknown write failure maps to ConciergeOutcomeUnknown.
            fake.fail_next_write = RuntimeError("db dropped mid commit")
            with pytest.raises(concierge_client.ConciergeOutcomeUnknown):
                client.advance("u-ops", REQ_ID, "in_progress", "arrived")
            # Clear note works once and fails second time.
            cleared = client.clear_note("u-ops", REQ_ID)
            assert cleared.note_cleared_at is not None
            with pytest.raises(concierge_client.ConciergeError):
                client.clear_note("u-ops", REQ_ID)
            # Host bilateral audit log recorded writes.
            lines = [json.loads(ln) for ln in audit_log.read_text(encoding="utf-8").splitlines()]
            assert any(ln["op"] == "advance" and ln["target"] == "quoted" and ln["outcome"] == "ok" for ln in lines)
            assert any(ln["op"] == "advance" and ln["outcome"] == "unknown_outcome" for ln in lines)
            assert any(ln["op"] == "clear_note" and ln["outcome"] == "ok" for ln in lines)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_concierge_malformed_write_detail_returns_503_and_persists_bilateral_audits():
    """P1: malformed `request` on advance/clear_note must become unknown_outcome (503 + alert + both audits)."""
    root = Path(tempfile.mkdtemp(prefix="ow4-cgm-", dir="/tmp"))
    root.chmod(0o750)
    sock = root / "concierge.sock"
    store = MemoryStore()
    auth = Auth(store, clock=lambda: NOW.timestamp(), monotonic=lambda: NOW.timestamp())
    cg_audit = concierge_client.ConciergeAuditStore()

    class _MalformedWriteHandler(StreamRequestHandler):
        def handle(self):
            _ = self.rfile.readline(ops_concierge_socket.MAX_REQUEST + 1)
            payload = {"outcome": "ok", "generated_at": "2026-12-23T12:00:00Z", "request": {"broken": True}}
            self.wfile.write(json.dumps(payload).encode("ascii") + b"\n")

    try:
        with UnixStreamServer(str(sock), _MalformedWriteHandler) as server:
            sock.chmod(0o660)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                cli_raw = concierge_client.ConciergeClient(sock)
                with pytest.raises(concierge_client.ConciergeOutcomeUnknown, match="malformed_write_detail"):
                    cli_raw.advance("u-ops", REQ_ID, "accepted", "claim")
                with pytest.raises(concierge_client.ConciergeOutcomeUnknown, match="malformed_write_detail"):
                    cli_raw.clear_note("u-ops", REQ_ID)

                app = create_app(
                    auth, concierge_client=cli_raw, concierge_audit_store=cg_audit, demo_routes=False,
                )
                clients = _make_clients(app, store)
                try:
                    ops_cli, ops_csrf = clients[Role.OPS]
                    r_adv = ops_cli.post(
                        f"/admin/concierge/{REQ_ID}/transitions",
                        data={
                            "target": "accepted", "evidence_body": "claim attempt",
                            "quote_amount_minor": "", "quote_instructions_en": "", "quote_instructions_zh": "",
                            "escort_display_name": "", "arrival_local_time": "", "arrival_place": "",
                            "csrf": ops_csrf,
                        },
                    )
                    assert r_adv.status_code == 503
                    assert "结果未知" in r_adv.text and "核对" in r_adv.text

                    r_clr = ops_cli.post(f"/admin/concierge/{REQ_ID}/clear-note", data={"csrf": ops_csrf})
                    assert r_clr.status_code == 503
                    assert "结果未知" in r_clr.text and "核对" in r_clr.text
                finally:
                    for cli, _ in clients.values():
                        cli.close()
            finally:
                server.shutdown()
                thread.join()

        cg_rows = cg_audit.recent(limit=20)
        assert any(r.action == "advance" and r.outcome == "unknown_outcome" and r.note == "outcome_unknown_reconcile" for r in cg_rows)
        assert any(r.action == "clear_note" and r.outcome == "unknown_outcome" and r.note == "outcome_unknown_reconcile" for r in cg_rows)
        wb_rows = store.audit_events()
        assert any(
            e.action is AuditAction.CONCIERGE_ADVANCE and e.result is AuditResult.DENIED
            and e.concierge_ref == REQ_ID and e.concierge_reason == "outcome_unknown_reconcile"
            for e in wb_rows
        )
        assert any(
            e.action is AuditAction.CONCIERGE_CLEAR_NOTE and e.result is AuditResult.DENIED
            and e.concierge_ref == REQ_ID and e.concierge_reason == "outcome_unknown_reconcile"
            for e in wb_rows
        )

        # Fallback: direct ConciergeUnavailable raised by a write client also maps to 503 + bilateral audits.
        store2 = MemoryStore()
        auth2 = Auth(store2, clock=lambda: NOW.timestamp(), monotonic=lambda: NOW.timestamp())
        cg_audit2 = concierge_client.ConciergeAuditStore()

        class _UnavailableWriteClient:
            def advance(self, *_args, **_kwargs):
                raise concierge_client.ConciergeUnavailable("direct unavailable")

            def clear_note(self, *_args, **_kwargs):
                raise concierge_client.ConciergeUnavailable("direct unavailable")

        app2 = create_app(
            auth2, concierge_client=_UnavailableWriteClient(), concierge_audit_store=cg_audit2, demo_routes=False,
        )
        clients2 = _make_clients(app2, store2)
        try:
            ops_cli, ops_csrf = clients2[Role.OPS]
            assert ops_cli.post(
                f"/admin/concierge/{REQ_ID}/transitions",
                data={
                    "target": "accepted", "evidence_body": "claim",
                    "quote_amount_minor": "", "quote_instructions_en": "", "quote_instructions_zh": "",
                    "escort_display_name": "", "arrival_local_time": "", "arrival_place": "",
                    "csrf": ops_csrf,
                },
            ).status_code == 503
            assert ops_cli.post(f"/admin/concierge/{REQ_ID}/clear-note", data={"csrf": ops_csrf}).status_code == 503
        finally:
            for cli, _ in clients2.values():
                cli.close()
        cg_rows2 = cg_audit2.recent(limit=20)
        assert any(r.action == "advance" and r.outcome == "unknown_outcome" for r in cg_rows2)
        assert any(r.action == "clear_note" and r.outcome == "unknown_outcome" for r in cg_rows2)
        wb_rows2 = store2.audit_events()
        assert any(e.action is AuditAction.CONCIERGE_ADVANCE and e.concierge_reason == "outcome_unknown_reconcile" for e in wb_rows2)
        assert any(e.action is AuditAction.CONCIERGE_CLEAR_NOTE and e.concierge_reason == "outcome_unknown_reconcile" for e in wb_rows2)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_ow4_p2_hardening_max_request_audit_and_input_scrubbing(tmp_path):
    assert ops_concierge_socket.MAX_REQUEST == 24576
    audit_log = tmp_path / "concierge-audit.jsonl"

    class _ValueErrorInvalidConsole(_FakeOpsConsole):
        def advance(self, staff_ref, request_id, target, evidence_body, *, quote=None, escort=None):
            class InvalidInput(ValueError):
                pass
            raise InvalidInput("evidence_required")

        def clear_note(self, staff_ref, request_id):
            class InvalidTransition(ValueError):
                pass
            raise InvalidTransition("bad_state")

    # 2000 Chinese chars escaped as \uXXXX exceeds 8192 bytes but fits within MAX_REQUEST=24576.
    big_evidence = "测" * 2000
    raw_big = (json.dumps({
        "version": ops_concierge_socket.VERSION,
        "op": "advance", "staff": "u-ops", "request_id": REQ_ID,
        "target": "accepted", "evidence_body": big_evidence,
        "quote": None, "escort": None,
    }, ensure_ascii=True, separators=(",", ":")) + "\n").encode("ascii")
    assert 8192 < len(raw_big) <= ops_concierge_socket.MAX_REQUEST

    ok_console = _FakeOpsConsole()
    assert ops_concierge_socket.answer(ok_console, raw_big, audit_log=audit_log)["outcome"] == "ok"

    err_console = _ValueErrorInvalidConsole()
    res_inv = ops_concierge_socket.answer(err_console, raw_big, audit_log=audit_log)
    assert res_inv == {"outcome": "invalid", "detail": "evidence_required"}
    raw_clr = (json.dumps({
        "version": ops_concierge_socket.VERSION,
        "op": "clear_note", "staff": "u-ops", "request_id": REQ_ID,
    }, ensure_ascii=True, separators=(",", ":")) + "\n").encode("ascii")
    res_cf = ops_concierge_socket.answer(err_console, raw_clr, audit_log=audit_log)
    assert res_cf == {"outcome": "conflict"}

    entries = [json.loads(ln) for ln in audit_log.read_text(encoding="utf-8").splitlines()]
    assert any(e["op"] == "advance" and e["outcome"] == "invalid" for e in entries)
    assert any(e["op"] == "clear_note" and e["outcome"] == "conflict" for e in entries)

    # growth_console rejects non-string `day`.
    for bad_day in (20261223, None, ["2026-12-23"]):
        raw = json.dumps({"rows": [{
            "day": bad_day, "ref_channel": "google", "page_group": "tool",
            "page_slug": "visa-free-checker", "impressions": 10, "clicks": 5,
            "conversions": 1, "source_label": "gsc",
        }]})
        with pytest.raises(growth_console.GrowthError, match="invalid_day"):
            growth_console.validate_snapshot_batch(raw)

    # billing_console._scrub_reason strips control/zero-width format chars and scrubs obfuscated email.
    assert billing_console._scrub_reason("\u200b\u200c\ufeff\x1b\x07") is None
    with pytest.raises(billing_console.BillingError, match="reason_required"):
        billing_console._scrub_reason("\u200b\u202e\x00\x7f", required=True)
    scrubbed = billing_console._scrub_reason("refund\x07 for alice\u200b@example.org\u202e\nline2", required=True)
    assert scrubbed == "refund for [已脱敏邮箱] line2"


def test_concierge_routes_unconfigured_rbac_auth_order_and_production_demo_hidden():
    store = MemoryStore()
    auth = Auth(store, clock=lambda: NOW.timestamp(), monotonic=lambda: NOW.timestamp())
    cg_audit = concierge_client.ConciergeAuditStore()
    app = create_app(
        auth, concierge_client=None, concierge_audit_store=cg_audit,
        demo_routes=False, facts_desk=True,
    )
    clients = _make_clients(app, store)
    anon = TestClient(app, base_url=ORIGIN, follow_redirects=False)
    try:
        # Production mode still hides synthetic demo routes (OW1 preserved!).
        for demo in ("/queue", "/cases", "/operations"):
            assert clients[Role.ADMIN][0].get(demo).status_code == 404

        # Auth ALWAYS runs before path ID validation.
        assert anon.get("/admin/concierge/not-a-valid-id").status_code == 401
        assert anon.post(
            "/admin/concierge/bad-id/transitions",
            headers={"Origin": ORIGIN},
            data={
                "target": "accepted", "evidence_body": "x",
                "quote_amount_minor": "", "quote_instructions_en": "", "quote_instructions_zh": "",
                "escort_display_name": "", "arrival_local_time": "", "arrival_place": "",
                "csrf": "y",
            },
        ).status_code == 401
        assert anon.post(
            "/admin/concierge/bad-id/clear-note",
            headers={"Origin": ORIGIN},
            data={"csrf": "y"},
        ).status_code == 401

        # Honest fail-closed when unconfigured (zero fake rows).
        admin_res = clients[Role.ADMIN][0].get("/admin/concierge")
        assert admin_res.status_code == 200
        assert "人工礼宾通道未接入" in admin_res.text
        assert "sr_demo_" not in admin_res.text
        # CSP sha256 matches rendered <style>.
        style = re.search(r"<style>(.*?)</style>", admin_res.text, re.S).group(1)
        expected_hash = base64.b64encode(hashlib.sha256(style.encode()).digest()).decode()
        assert f"style-src 'sha256-{expected_hash}'" in admin_res.headers["content-security-policy"]

        # 5-role RBAC matrix on GET /admin/concierge.
        allowed_read = {Role.ADMIN, Role.OPS, Role.SUPPORT, Role.AUDITOR}
        for role, (cli, _csrf) in clients.items():
            assert cli.get("/admin/concierge").status_code == (200 if role in allowed_read else 403)

        # Authenticated malformed ID -> 400 (and denied audit recorded).
        assert clients[Role.ADMIN][0].get("/admin/concierge/not-valid").status_code == 400
        # Auditor cannot mutate.
        aud_cli, aud_csrf = clients[Role.AUDITOR]
        assert aud_cli.post(
            f"/admin/concierge/{REQ_ID}/transitions",
            data={
                "target": "accepted", "evidence_body": "try",
                "quote_amount_minor": "", "quote_instructions_en": "", "quote_instructions_zh": "",
                "escort_display_name": "", "arrival_local_time": "", "arrival_place": "",
                "csrf": aud_csrf,
            },
        ).status_code == 403
        # Support gets 503 (unconfigured) when writing valid request.
        sup_cli, sup_csrf = clients[Role.SUPPORT]
        assert sup_cli.post(
            f"/admin/concierge/{REQ_ID}/transitions",
            data={
                "target": "accepted", "evidence_body": "claim",
                "quote_amount_minor": "", "quote_instructions_en": "", "quote_instructions_zh": "",
                "escort_display_name": "", "arrival_local_time": "", "arrival_place": "",
                "csrf": sup_csrf,
            },
        ).status_code == 503
    finally:
        anon.close()
        for cli, _ in clients.values():
            cli.close()


def test_concierge_routes_connected_happy_path_and_xss_escaping():
    root = Path(tempfile.mkdtemp(prefix="ow4-cgr-", dir="/tmp"))
    root.chmod(0o750)
    sock = root / "concierge.sock"
    fake = _FakeOpsConsole()
    store = MemoryStore()
    auth = Auth(store, clock=lambda: NOW.timestamp(), monotonic=lambda: NOW.timestamp())
    cg_audit = concierge_client.ConciergeAuditStore()
    try:
        with ops_concierge_socket.concierge_socket(path=sock, console=fake):
            app = create_app(
                auth,
                concierge_client=concierge_client.ConciergeClient(sock),
                concierge_audit_store=cg_audit,
                demo_routes=False,
            )
            clients = _make_clients(app, store)
            try:
                ops_cli, ops_csrf = clients[Role.OPS]
                lst = ops_cli.get("/admin/concierge")
                assert lst.status_code == 200 and REQ_ID in lst.text and "SLA 超时" in lst.text and "需人工对账" in lst.text
                det = ops_cli.get(f"/admin/concierge/{REQ_ID}")
                assert det.status_code == 200 and "<script>" not in det.text and "&lt;script&gt;" in det.text
                adv = ops_cli.post(
                    f"/admin/concierge/{REQ_ID}/transitions",
                    data={
                        "target": "accepted", "evidence_body": "Accepted via workbench",
                        "quote_amount_minor": "", "quote_instructions_en": "", "quote_instructions_zh": "",
                        "escort_display_name": "", "arrival_local_time": "", "arrival_place": "",
                        "csrf": ops_csrf,
                    },
                )
                assert adv.status_code == 303
                assert fake.requests[REQ_ID]["state"] == "accepted"
                # Auditor sees read-only detail (no forms).
                aud_det = clients[Role.AUDITOR][0].get(f"/admin/concierge/{REQ_ID}")
                assert aud_det.status_code == 200 and "/transitions" not in aud_det.text and "/clear-note" not in aud_det.text
                # Clear note works for support.
                sup_cli, sup_csrf = clients[Role.SUPPORT]
                assert sup_cli.post(f"/admin/concierge/{REQ_ID}/clear-note", data={"csrf": sup_csrf}).status_code == 303
                assert fake.requests[REQ_ID]["note_cleared_at"] is not None
            finally:
                for cli, _ in clients.values():
                    cli.close()
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_growth_console_real_funnels_postcard_and_snapshot_validation():
    store = MemoryStore()
    auth = Auth(store, clock=lambda: NOW.timestamp(), monotonic=lambda: NOW.timestamp())
    ea_store = early_access.EarlyAccessStore()
    key = b"g" * 32
    lead1 = early_access.validate_lead({
        "name": "Alice", "email": "alice@example.org", "source": "Search",
        "refChannel": "google", "consentAbroad": True,
    }, key)
    lead2 = early_access.validate_lead({
        "name": "Bob", "email": "bob@example.org", "source": "Event",
        "refChannel": "postcard", "consentAbroad": True,
    }, key)
    rec1, _ = ea_store.enqueue(auth, lead1, actor=None)
    rec2, _ = ea_store.enqueue(auth, lead2, actor=None)

    class _OkDispatcher:
        def approve(self, _rec, _staff):
            return early_access.DispatchResult(allowlist_ref="wl-01", invite_status="sent")

    ea_store.approve(auth, "u-admin", rec1.request_id, "approved", dispatcher=_OkDispatcher())

    gr_store = growth_console.GrowthStore(early_access_store=ea_store)
    app = create_app(auth, growth_store=gr_store, demo_routes=False)
    clients = _make_clients(app, store)
    try:
        # Honest empty state before snapshots are imported.
        empty_page = clients[Role.CONTENT][0].get("/admin/growth")
        assert empty_page.status_code == 200
        assert "外部流量曝光统计尚未接入或未导入快照" in empty_page.text
        assert "google" in empty_page.text and "visa-free-checker" in empty_page.text
        # Content role cannot import or link postcard.
        c_cli, c_csrf = clients[Role.CONTENT]
        assert c_cli.post("/admin/growth/import", data={"payload": "{}", "csrf": c_csrf}).status_code == 403
        assert c_cli.post(
            "/admin/growth/postcards",
            data={"request_id": rec2.request_id, "postcard_code": "SRC-GZ01", "csrf": c_csrf},
        ).status_code == 403

        # 5-role RBAC matrix on GET /admin/growth.
        allowed_read = {Role.ADMIN, Role.OPS, Role.CONTENT, Role.AUDITOR}
        for role, (cli, _csrf) in clients.items():
            assert cli.get("/admin/growth").status_code == (200 if role in allowed_read else 403)

        # Validation rejects duplicate keys, PII/email/IP, bad funnel order, invalid postcard code.
        for bad in (
            '{"rows":[],"rows":[]}',
            '{"rows":[{"day":"2026-12-23","ref_channel":"google","page_group":"tool","page_slug":"alice@example.org","impressions":10,"clicks":5,"conversions":1,"source_label":"gsc"}]}',
            '{"rows":[{"day":"2026-12-23","ref_channel":"google","page_group":"tool","page_slug":"192.168.1.1","impressions":10,"clicks":5,"conversions":1,"source_label":"gsc"}]}',
            '{"rows":[{"day":"2026-12-23","ref_channel":"google","page_group":"tool","page_slug":"visa-free-checker","impressions":10,"clicks":15,"conversions":1,"source_label":"gsc"}]}',
            '{"rows":[{"day":"2026-12-23","ref_channel":"postcard","page_group":"postcard","page_slug":"qr","postcard_code":"INVALID","impressions":10,"clicks":5,"conversions":1,"source_label":"qr"}]}',
        ):
            with pytest.raises(growth_console.GrowthError):
                growth_console.validate_snapshot_batch(bad)

        # Admin binds SRC-... code and imports valid coarse snapshots.
        adm_cli, adm_csrf = clients[Role.ADMIN]
        assert adm_cli.post(
            "/admin/growth/postcards",
            data={"request_id": rec2.request_id, "postcard_code": "src-gz-01", "csrf": adm_csrf},
        ).status_code == 303
        # Duplicate binding rejected (409).
        assert adm_cli.post(
            "/admin/growth/postcards",
            data={"request_id": rec2.request_id, "postcard_code": "SRC-GZ-02", "csrf": adm_csrf},
        ).status_code == 409

        valid_payload = json.dumps({
            "rows": [
                {
                    "day": "2026-12-23", "ref_channel": "google", "page_group": "tool",
                    "page_slug": "visa-free-checker", "postcard_code": "",
                    "impressions": 400, "clicks": 80, "conversions": 12, "source_label": "gsc-daily",
                },
                {
                    "day": "2026-12-23", "ref_channel": "postcard", "page_group": "postcard",
                    "page_slug": "gz-cafe", "postcard_code": "SRC-GZ-01",
                    "impressions": 50, "clicks": 20, "conversions": 5, "source_label": "qr-batch1",
                },
            ]
        })
        assert adm_cli.post("/admin/growth/import", data={"payload": valid_payload, "csrf": adm_csrf}).status_code == 303
        page_after = adm_cli.get("/admin/growth")
        assert page_after.status_code == 200
        assert "SRC-GZ-01" in page_after.text and "450" in page_after.text and "100" in page_after.text
        assert "alice@example.org" not in page_after.text and "bob@example.org" not in page_after.text
    finally:
        for cli, _ in clients.values():
            cli.close()


def test_billing_socket_and_console_promo_hashes_and_four_eyes():
    # Default off.
    assert ops_billing_socket.enabled({}) is False
    assert ops_billing_socket.load_reader({}) is None

    root = Path(tempfile.mkdtemp(prefix="ow4-bl-", dir="/tmp"))
    try:
        root.chmod(0o750)
        sock = root / "billing.sock"
        with _fake_cursor_conn(lambda _sql, _params: [(False,)]) as connect:
            reader = ops_billing_socket.OpsBillingReader(connect)
            # Duplicate JSON key rejected.
            dup = b'{"version":"OPS-BILLING.1","version":"OPS-BILLING.1","op":"lookup","staff":"u-ops","account_id":"abcd1234efgh","original_transaction_id":null}\n'
            assert ops_billing_socket.answer(reader, dup)["outcome"] == "invalid"
            with ops_billing_socket.billing_socket(path=sock, reader=reader):
                assert (sock.stat().st_mode & 0o777) == 0o660
                res = billing_console.BillingClient(sock).lookup("u-ops", account_id="abcd1234efgh")
                assert res.source_ready is False and res.entitlement is None
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # Test console unconfigured (zero fake orders), promo hashing, four-eyes refund tickets & RBAC.
    store = MemoryStore()
    auth = Auth(store, clock=lambda: NOW.timestamp(), monotonic=lambda: NOW.timestamp())
    bl_store = billing_console.BillingStore()
    app = create_app(auth, billing_client=None, billing_store=bl_store, demo_routes=False)
    clients = _make_clients(app, store)
    anon = TestClient(app, base_url=ORIGIN, follow_redirects=False)
    try:
        # Auth before path ID check.
        assert anon.post(
            "/admin/billing/promos/bad-id/disable",
            headers={"Origin": ORIGIN},
            data={"reason": "x", "csrf": "y"},
        ).status_code == 401
        assert anon.post(
            "/admin/billing/refunds/bad-id/decide",
            headers={"Origin": ORIGIN},
            data={"decision": "approve", "review_note": "x", "csrf": "y"},
        ).status_code == 401

        allowed_read = {Role.ADMIN, Role.OPS, Role.SUPPORT, Role.AUDITOR}
        for role, (cli, _csrf) in clients.items():
            assert cli.get("/admin/billing").status_code == (200 if role in allowed_read else 403)

        adm_cli, adm_csrf = clients[Role.ADMIN]
        ops_cli, ops_csrf = clients[Role.OPS]
        sup_cli, sup_csrf = clients[Role.SUPPORT]
        aud_cli, aud_csrf = clients[Role.AUDITOR]

        home = adm_cli.get("/admin/billing")
        assert "Apple IAP 账单通道未接入" in home.text

        # Lookup returns 503 honestly when unconfigured.
        assert adm_cli.post(
            "/admin/billing/lookup",
            data={"account_id": "abcd1234efgh", "original_transaction_id": "", "csrf": adm_csrf},
        ).status_code == 503

        # Promo creation: zero plaintext stored or echoed!
        raw_code = "G2CP-2026-XY77"
        assert sup_cli.post(
            "/admin/billing/promos",
            data={"promo_code": raw_code, "campaign": "x", "product_tier": "annual",
                  "max_redemptions": "10", "reason": "nope", "csrf": sup_csrf},
        ).status_code == 403
        assert adm_cli.post(
            "/admin/billing/promos",
            data={"promo_code": raw_code, "campaign": "Partner Campaign", "product_tier": "annual",
                  "max_redemptions": "25", "reason": "Q1 partner codes", "csrf": adm_csrf},
        ).status_code == 303
        # Duplicate rejected with 409.
        assert adm_cli.post(
            "/admin/billing/promos",
            data={"promo_code": raw_code, "campaign": "Dup", "product_tier": "annual",
                  "max_redemptions": "1", "reason": "dup", "csrf": adm_csrf},
        ).status_code == 409

        after_promo = adm_cli.get("/admin/billing")
        assert "G2CP****XY77" in after_promo.text
        assert raw_code not in after_promo.text and "G2CP2026XY77" not in after_promo.text
        assert raw_code not in repr(store.audit_events())
        assert raw_code not in repr(bl_store.recent_audit())

        # Disable promo requires reason.
        batch_id = bl_store.list_promos()[0].batch_id
        assert ops_cli.post(
            f"/admin/billing/promos/{batch_id}/disable", data={"reason": "   ", "csrf": ops_csrf},
        ).status_code == 400
        assert ops_cli.post(
            f"/admin/billing/promos/{batch_id}/disable", data={"reason": "Campaign paused", "csrf": ops_csrf},
        ).status_code == 303
        assert bl_store.list_promos()[0].state == "disabled"

        # Refund ticket created by support; auditor cannot create/decide; ops approves; author cannot self-approve!
        assert aud_cli.post(
            "/admin/billing/refunds",
            data={"account_id": "abcd1234efgh", "order_ref": "2000009988776655",
                  "product_tier": "monthly", "reason": "auditor try", "csrf": aud_csrf},
        ).status_code == 403
        assert sup_cli.post(
            "/admin/billing/refunds",
            data={"account_id": "abcd1234efgh", "order_ref": "2000009988776655",
                  "product_tier": "monthly", "reason": "duplicate charge", "csrf": sup_csrf},
        ).status_code == 303
        t1 = bl_store.list_refund_tickets()[0]
        assert t1.order_ref_mask == "****6655"
        assert sup_cli.post(
            f"/admin/billing/refunds/{t1.ticket_id}/decide",
            data={"decision": "approve", "review_note": "self", "csrf": sup_csrf},
        ).status_code == 403
        assert ops_cli.post(
            f"/admin/billing/refunds/{t1.ticket_id}/decide",
            data={"decision": "approve", "review_note": "verified refund", "csrf": ops_csrf},
        ).status_code == 303
        assert bl_store.list_refund_tickets()[0].state == "approved"

        # Admin creates a ticket and attempts self-approval -> 403 + DENIED audit.
        assert adm_cli.post(
            "/admin/billing/refunds",
            data={"account_id": "wxyz1234abcd", "order_ref": "2000001122334455",
                  "product_tier": "trip_pass", "reason": "accidental purchase", "csrf": adm_csrf},
        ).status_code == 303
        t2 = next(t for t in bl_store.list_refund_tickets() if t.author == "u-admin")
        assert adm_cli.post(
            f"/admin/billing/refunds/{t2.ticket_id}/decide",
            data={"decision": "approve", "review_note": "self approve", "csrf": adm_csrf},
        ).status_code == 403
        assert any(
            ev.action is AuditAction.BILLING_REFUND_APPROVE and ev.result is AuditResult.DENIED
            and ev.billing_reason == "four_eyes_self_review_denied"
            for ev in store.audit_events()
        )
    finally:
        anon.close()
        for cli, _ in clients.values():
            cli.close()
