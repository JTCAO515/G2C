"""OW2 (#3566) comprehensive tests:
1. OW1 PR #3569 R2 hardening (facts visitor_dir preference, Dockerfile smoke check, README archive/acceptance,
   server_switches wording).
2. Read-only HK ops metrics Unix socket daemon (`deploy/hk/ops_metrics_socket.py`) + client (`jt/workbench/ops_metrics.py`):
   default-off switch, directory/permission enforcement, strict single-line JSON protocol, pricing vs unpriced
   cost math, access_log error rate/P95, backup_health states, and zero PII/plaintext leakage.
3. `/` global operations & AI token cost dashboard: honest fail-closed degradation when unconfigured or down,
   real metrics rendering, RBAC, linked todo cards, CSP sha256 match, XSS escaping, VIEW audit.
4. Early Access approval queue (`/admin/early-access` + `/webhooks/early-access`):
   exact `web/api/early-access.js` field & 9-channel alignment, consentAbroad=true enforcement, HMAC webhook
   signature & replay checks, JSON batch import, masked email + HMAC-SHA256 privacy (zero plaintext email in
   DB or audit), fail-closed approve when dispatch channel missing, socket-driven approve happy path, reject
   requires reason, email scrubbing in notes, CSRF/Origin/RBAC.
5. User 360° view (`/admin/beta-users/{account_id}`): pool state, login methods, read-only usage/quota summary,
   trace consent flag, RBAC-gated actions, fail-closed when metrics/admin sockets unavailable.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import shutil
from socketserver import StreamRequestHandler, UnixStreamServer
import tempfile
import threading

from fastapi.testclient import TestClient
import pytest

from deploy.hk import ops_metrics_socket
from jt.workbench import early_access, facts_console, server_switches
from jt.workbench.app import SESSION_COOKIE, create_app
from jt.workbench.auth import Auth
from jt.workbench.ops_metrics import OpsMetricsClient, OpsMetricsUnavailable
from jt.workbench.picks_store import PicksStore
from jt.workbench.security import new_token, token_digest
from jt.workbench.signin_admin import SigninAdminClient
from jt.workbench.store import Account, AuditAction, AuditResult, MemoryStore, Role, Session

ORIGIN = "https://127.0.0.1:8443"
NOW = datetime(2026, 12, 23, 8, 0, 0, tzinfo=UTC)
REPO_ROOT = Path(__file__).resolve().parents[3]
HMAC_KEY = b"h" * 32
WEBHOOK_SECRET = b"w" * 32


def _make_clients(app, store: MemoryStore) -> dict[Role, tuple[TestClient, str]]:
    out: dict[Role, tuple[TestClient, str]] = {}
    for role in Role:
        username = f"u-{role.value}"
        store.save_account(Account(username, role))
        tok, csrf = new_token(), new_token()
        store.save_session(token_digest(tok), Session(username, role, csrf, NOW.timestamp() + 7200, NOW.timestamp() + 900))
        client = TestClient(app, base_url=ORIGIN, follow_redirects=False)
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


def _fake_db_handler(sql, params=None):
    low = " ".join(sql.lower().split())
    if "set transaction" in low or "set local" in low:
        return []
    if "to_regclass" in low:
        return [(True,)]
    if "from public.cj_signin_pool" in low and "count(*)" in low:
        return [(50, 20, 28, 2, 5)]
    if "from public.cj_signin_pool" in low and "where scope =" in low:
        return [("bound",)] if params[0].endswith("a1b2c3d4e5f6") else []
    if "at time zone 'asia/shanghai'" in low:
        return [(NOW.date(),)]
    if "from public.cj_message_receipt" in low and "count(distinct scope)" in low:
        return [(4, 12, 37, 140, 19)]
    if "from public.cj_message_receipt" in low and "where scope =" in low:
        assert "demo_chip_free is not true" in low
        # 6 turns today, of which 2 are free chip turns -> quota_used_today = 4.
        return [(6, 22, 85, 4, NOW.date())]
    if "from public.cj_lio_turn_trace" in low and "group by name" in low:
        # Strict privacy check: never query content columns.
        assert "input," not in low and "output," not in low and "meta" not in low
        return [
            ("claude-sonnet-4-5", 10, 50_000, 10_000, 20_000, 40, 200_000, 40_000, 80_000),
            ("gemini-2.5-flash", 20, 100_000, 25_000, 0, 80, 400_000, 100_000, 0),
        ]
    if "from public.cj_lio_turn_trace" in low and "count(distinct scope)" in low:
        return [(4,)]
    if "from public.cj_lio_turn_trace" in low and "where scope =" in low:
        return [(12_345, 54_321)]
    if "from public.cj_lio_chat_review_consent" in low:
        return [("granted",)]
    raise AssertionError(f"Unexpected SQL: {sql}")


@contextmanager
def _serving_socket(name: str, handler_fn):
    root = Path(tempfile.mkdtemp(prefix="ow2", dir="/tmp"))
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


def test_ow1_r2_hardening_items():
    # 1. README updated with required archive paths and new production acceptance routes.
    readme = (REPO_ROOT / "deploy/hk/jt-workbench/README.md").read_text(encoding="utf-8")
    for required in (
        "LioPlaces.v1.json",
        "backend/fact/cj_fact/",
        "knowledge/visitor/entries/",
        "/admin/picks",
        "/admin/facts",
        "/admin/early-access",
        "404",
    ):
        assert required in readme

    # 2. Dockerfile smoke check verifies catalog and facts snapshot.
    dockerfile = (REPO_ROOT / "jt/workbench/Dockerfile").read_text(encoding="utf-8")
    assert "load_places_catalog" in dockerfile and "load_facts_snapshot" in dockerfile

    # 3. server_switches read-only text says 当前角色只读 instead of 管理员只读.
    sw_src = (REPO_ROOT / "jt/workbench/server_switches.py").read_text(encoding="utf-8")
    assert "当前角色只读" in sw_src and "管理员只读" not in sw_src

    # 4. facts_console explicitly prefers bundled container dir over sys.prefix share dir.
    fake_container = Path("/tmp/nonexistent-ow2-container-dir")
    assert facts_console.resolve_visitor_dir() == facts_console.REPO_VISITOR_DIR
    assert facts_console.resolve_visitor_dir(fake_container) == fake_container


def test_ops_metrics_socket_protocol_privacy_pricing_and_health(tmp_path):
    # Opt-in switch off by default.
    assert ops_metrics_socket.load_reader({}) is None
    assert ops_metrics_socket.load_reader({"CJ_OPS_METRICS_ENABLED": ""}) is None
    with pytest.raises(ValueError):
        ops_metrics_socket.load_reader({"CJ_OPS_METRICS_ENABLED": "true"})

    # Prepare access log and backup status files.
    log_dir = tmp_path / "access"
    log_dir.mkdir()
    day_file = log_dir / f"access-{NOW.date().isoformat()}.jsonl"
    records = [
        {"phase": "finished", "ts": (NOW - timedelta(minutes=30)).isoformat().replace("+00:00", "Z"), "status": 200, "duration_ms": 100.0},
        {"phase": "finished", "ts": (NOW - timedelta(minutes=20)).isoformat().replace("+00:00", "Z"), "status": 200, "duration_ms": 200.0},
        {"phase": "finished", "ts": (NOW - timedelta(minutes=10)).isoformat().replace("+00:00", "Z"), "status": 502, "duration_ms": 900.0},
        {"phase": "started", "ts": (NOW - timedelta(minutes=5)).isoformat().replace("+00:00", "Z"), "status": None, "duration_ms": None},
    ]
    day_file.write_text("\n".join(json.dumps(r) for r in records) + "\n")

    bkp_file = tmp_path / "daily.json"
    bkp_file.write_text(json.dumps({"version": "g2c-beta-daily.1", "day": "20261223", "state": "COMPLETE"}))
    os.utime(bkp_file, (NOW.timestamp(), NOW.timestamp()))

    pricing = ops_metrics_socket.parse_pricing(json.dumps({
        "claude-sonnet-4-5": {"input_per_1m_usd": 3.0, "output_per_1m_usd": 15.0, "cached_per_1m_usd": 0.3},
        "gemini-2.5-flash": {"input_per_1m_usd": 0.3, "output_per_1m_usd": 2.5, "cached_per_1m_usd": 0.03},
    }))
    reader = ops_metrics_socket.OpsMetricsReader(
        lambda: _FakeConn(_fake_db_handler),
        access_log_dir=log_dir,
        backup_status_file=bkp_file,
        pricing=pricing,
        clock=lambda: NOW,
    )

    # Bad requests return fixed invalid.
    for bad in (
        b'{"version":"OPS-METRICS.1","op":"overview","staff":"admin"}',  # missing newline
        b'{"version":"BAD","op":"overview","staff":"admin"}\n',
        b'{"version":"OPS-METRICS.1","op":"overview","staff":"admin","staff":"evil"}\n',
        b'{"version":"OPS-METRICS.1","op":"dump_chats","staff":"admin"}\n',
    ):
        assert ops_metrics_socket.answer(reader, bad) == {"outcome": "invalid"}

    # Serve via real Unix socket and verify client parsing.
    with _serving_socket("metrics.sock", lambda raw: ops_metrics_socket.answer(reader, raw)) as sock_path:
        client = OpsMetricsClient(sock_path)
        snap = client.overview("u-admin")
        assert snap.dau_24h == 4 and snap.wau_7d == 12
        assert snap.pool_total == 50 and snap.pool_bound == 28 and snap.first_turn_users == 19
        assert snap.turns_24h == 37 and snap.turns_7d == 140
        assert snap.total_tokens_24h == 185_000 and snap.total_tokens_7d == 740_000
        assert snap.pricing_configured is True
        # Sonnet 24h: (30k*3 + 20k*0.3 + 10k*15)/1e6 = (90000+6000+150000)/1e6 = 0.246
        # Flash 24h: (100k*0.3 + 25k*2.5)/1e6 = (30000+62500)/1e6 = 0.0925 -> sum = 0.3385
        assert snap.total_estimated_cost_usd_24h == pytest.approx(0.3385, abs=1e-6)
        assert snap.cost_per_active_user_usd_24h == pytest.approx(0.3385 / 4, abs=1e-6)
        assert snap.api_total_requests_24h == 3 and snap.api_error_requests_24h == 1
        assert snap.api_error_rate_pct_24h == pytest.approx(33.33, abs=0.01)
        assert snap.api_p95_duration_ms_24h == 900.0
        assert snap.backup_status == "ok" and snap.backup_last_day == "2026-12-23"

        summary = client.user_summary("u-admin", "a1b2c3d4e5f6")
        assert summary is not None and summary.dialogue_turns_24h == 6
        assert summary.quota_used_today == 4 and summary.quota_limit_daily == 400
        assert summary.tokens_24h == 12_345 and summary.tokens_7d == 54_321
        assert summary.trace_consent_enabled is True
        assert client.user_summary("u-admin", "000000000000") is None

    # Unpriced reader keeps cost fields null (never fabricated 0.0).
    unpriced = ops_metrics_socket.OpsMetricsReader(
        lambda: _FakeConn(_fake_db_handler),
        clock=lambda: NOW,
    )
    ans = ops_metrics_socket.answer(unpriced, b'{"version":"OPS-METRICS.1","op":"overview","staff":"admin"}\n')
    assert ans["outcome"] == "ok"
    assert ans["snapshot"]["llm_usage"]["pricing_configured"] is False
    assert ans["snapshot"]["llm_usage"]["total_estimated_cost_usd_24h"] is None

    # #A05 SRE-10: signed daily.json envelope (`{"value": {...}, "signature": "<128-hex>"}`) unwraps & verifies!
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    key = Ed25519PrivateKey.generate()
    pub_b64 = base64.b64encode(
        key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    ).decode()
    inner_daily = {"version": "g2c-beta-daily.1", "day": "20261228", "state": "COMPLETE"}
    canonical_daily = json.dumps(inner_daily, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    sig_hex = key.sign(canonical_daily).hex()
    signed_bkp = tmp_path / "daily-signed.json"
    signed_bkp.write_text(json.dumps({"value": inner_daily, "signature": sig_hex}))
    os.utime(signed_bkp, (NOW.timestamp(), NOW.timestamp()))
    old_pub = os.environ.get("CJ_BETA_RECOVERY_PUBLIC_B64")
    try:
        os.environ["CJ_BETA_RECOVERY_PUBLIC_B64"] = pub_b64
        ok_health = ops_metrics_socket._read_backup_health(signed_bkp, NOW)
        assert ok_health["status"] == "ok" and ok_health["last_day"] == "2026-12-28" and ok_health["state"] == "COMPLETE"
        # Tampered signature fails closed to unknown!
        tampered_bkp = tmp_path / "daily-tampered.json"
        tampered_bkp.write_text(json.dumps({"value": inner_daily, "signature": "00" * 64}))
        os.utime(tampered_bkp, (NOW.timestamp(), NOW.timestamp()))
        assert ops_metrics_socket._read_backup_health(tampered_bkp, NOW)["status"] == "unknown"
    finally:
        if old_pub is None:
            os.environ.pop("CJ_BETA_RECOVERY_PUBLIC_B64", None)
        else:
            os.environ["CJ_BETA_RECOVERY_PUBLIC_B64"] = old_pub

    # Codex G07: rolling-24h model cohort matches cost numerator even when Beijing-day dau_24h=0,
    # and missing model pricing marks total & per-active cost as None (Unknown), NEVER 0!
    def _g07_db(sql, params=None):
        low = " ".join(sql.lower().split())
        if "from public.cj_message_receipt" in low and "count(distinct scope)" in low:
            return [(0, 12, 0, 140, 19)]  # Beijing calendar-day DAU is 0 right after midnight
        if "from public.cj_lio_turn_trace" in low and "count(distinct scope)" in low:
            return [(5,)]  # 5 model-active users in the exact same rolling 24h window
        return _fake_db_handler(sql, params)

    g07_reader = ops_metrics_socket.OpsMetricsReader(lambda: _FakeConn(_g07_db), pricing=pricing, clock=lambda: NOW)
    g07_snap = g07_reader.overview("u-admin")
    assert g07_snap["active_users"]["dau_24h"] == 0
    assert g07_snap["llm_usage"]["cost_per_active_user_usd_24h"] == pytest.approx(0.3385 / 5, abs=1e-6)

    partial_pricing = ops_metrics_socket.parse_pricing(json.dumps({
        "claude-sonnet-4-5": {"input_per_1m_usd": 3.0, "output_per_1m_usd": 15.0, "cached_per_1m_usd": 0.3},
    }))
    partial_reader = ops_metrics_socket.OpsMetricsReader(lambda: _FakeConn(_g07_db), pricing=partial_pricing, clock=lambda: NOW)
    partial_snap = partial_reader.overview("u-admin")
    assert partial_snap["llm_usage"]["total_estimated_cost_usd_24h"] is None
    assert partial_snap["llm_usage"]["cost_per_active_user_usd_24h"] is None
    with pytest.raises(ValueError, match="explicit input_per_1m_usd"):
        ops_metrics_socket.parse_pricing(json.dumps({"m1": {"input_per_1m_usd": 1.0}}))
    assert ans["snapshot"]["api_health"] is None
    assert ans["snapshot"]["backup_health"]["status"] == "unknown"


def test_ops_metrics_directory_permission_guard(tmp_path):
    bad_dir = tmp_path / "open"
    bad_dir.mkdir()
    bad_dir.chmod(0o755)
    reader = ops_metrics_socket.OpsMetricsReader(lambda: _FakeConn(_fake_db_handler), clock=lambda: NOW)
    with pytest.raises(ValueError, match="owned ops metrics socket directory"):
        with ops_metrics_socket.metrics_socket(path=bad_dir / "metrics.sock", reader=reader):
            pass


def test_dashboard_fail_closed_and_live_metrics_and_csp():
    store = MemoryStore()
    auth = Auth(store, clock=NOW.timestamp, monotonic=NOW.timestamp)
    ea_store = early_access.EarlyAccessStore()
    picks = PicksStore()

    # 1. Unconfigured metrics socket -> honest notice, zero fabricated KPIs.
    app_off = create_app(auth, picks=picks, demo_routes=False, facts_desk=True, early_access_store=ea_store)
    clients_off = _make_clients(app_off, store)
    try:
        resp = clients_off[Role.ADMIN][0].get("/")
        assert resp.status_code == 200
        assert "香港只读指标通道未接入" in resp.text
        assert "官方事实保鲜（cj_fact）" in resp.text
        assert "Lio's Picks 待复核与工单" in resp.text
        assert "Early Access 待审批线索" in resp.text
        assert 'href="/admin/early-access"' in resp.text
        assert "style=" not in resp.text and "<script" not in resp.text
        style = re.search(r"<style>(.*?)</style>", resp.text, re.S).group(1)
        expected_hash = base64.b64encode(hashlib.sha256(style.encode()).digest()).decode()
        assert f"style-src 'sha256-{expected_hash}'" in resp.headers["content-security-policy"]
        assert any(e.action is AuditAction.VIEW and e.actor == "u-admin" for e in store.audit_events())
    finally:
        for c, _ in clients_off.values():
            c.close()

    # 2. Broken socket -> honest unavailable alert.
    dead_client = OpsMetricsClient(Path("/tmp/does-not-exist-ow2/metrics.sock"))
    app_err = create_app(auth, picks=picks, demo_routes=False, facts_desk=True,
                         early_access_store=ea_store, ops_metrics=dead_client)
    clients_err = _make_clients(app_err, store)
    try:
        resp = clients_err[Role.OPS][0].get("/")
        assert resp.status_code == 200 and "香港只读指标通道暂不可用" in resp.text
    finally:
        for c, _ in clients_err.values():
            c.close()

    # 3. Live socket -> real KPIs & model breakdown rendered.
    reader = ops_metrics_socket.OpsMetricsReader(lambda: _FakeConn(_fake_db_handler), clock=lambda: NOW)
    with _serving_socket("metrics.sock", lambda raw: ops_metrics_socket.answer(reader, raw)) as sock_path:
        app_on = create_app(auth, picks=picks, demo_routes=False, facts_desk=True,
                            early_access_store=ea_store, ops_metrics=OpsMetricsClient(sock_path))
        clients_on = _make_clients(app_on, store)
        try:
            resp = clients_on[Role.ADMIN][0].get("/")
            assert resp.status_code == 200
            assert "claude-sonnet-4-5" in resp.text and "185,000" in resp.text
            assert "未配置单价" in resp.text
        finally:
            for c, _ in clients_on.values():
                c.close()


def _sign_webhook(secret: bytes, ts: int, body: bytes) -> dict[str, str]:
    sig = hmac.new(secret, f"{ts}.".encode("ascii") + body, hashlib.sha256).hexdigest()
    return {
        "Content-Type": "application/json",
        "X-G2C-Timestamp": str(ts),
        "X-G2C-Signature": f"sha256={sig}",
    }


def test_early_access_webhook_privacy_approve_fail_closed_and_reject():
    store = MemoryStore()
    auth = Auth(store, clock=NOW.timestamp, monotonic=NOW.timestamp)
    ea_store = early_access.EarlyAccessStore()
    lead_email = "Alice.Traveller@Example.COM"
    payload = {
        "name": "Alice <script>alert(1)</script>",
        "email": lead_email,
        "source": "Search",
        "refChannel": "chatgpt",
        "country": "United Kingdom",
        "when": "Within 3 months",
        "dest": ["Beijing", "Shanghai"],
        "needs": ["Payments", "Transport"],
        "consentAbroad": True,
    }
    raw = json.dumps(payload).encode("utf-8")

    # Webhook disabled when secret unset.
    app_no_wh = create_app(auth, early_access_store=ea_store)
    with TestClient(app_no_wh, base_url=ORIGIN) as c:
        assert c.post(early_access.WEBHOOK_PATH, content=raw).status_code == 503

    # Full app without dispatch socket -> approve fails closed.
    app = create_app(
        auth,
        early_access_store=ea_store,
        early_access_hmac_key=HMAC_KEY,
        early_access_webhook_secret=WEBHOOK_SECRET,
    )
    clients = _make_clients(app, store)
    try:
        anon = TestClient(app, base_url=ORIGIN, follow_redirects=False)
        # Bad signature / stale timestamp / missing consent rejected.
        assert anon.post(early_access.WEBHOOK_PATH, content=raw, headers={"X-G2C-Timestamp": "1", "X-G2C-Signature": "sha256=" + "0" * 64}).status_code == 403
        no_consent = json.dumps({**payload, "consentAbroad": False}).encode("utf-8")
        ts = int(NOW.timestamp())
        assert anon.post(early_access.WEBHOOK_PATH, content=no_consent, headers=_sign_webhook(WEBHOOK_SECRET, ts, no_consent)).status_code == 400
        bad_channel = json.dumps({**payload, "refChannel": "tiktok_ads"}).encode("utf-8")
        assert anon.post(early_access.WEBHOOK_PATH, content=bad_channel, headers=_sign_webhook(WEBHOOK_SECRET, ts, bad_channel)).status_code == 422

        # Duplicate JSON keys rejected in webhook.
        dup_body = (
            b'{"name":"Alice","name":"Mallory","email":"dup@example.com",'
            b'"source":"Search","refChannel":"google","consentAbroad":true}'
        )
        assert anon.post(
            early_access.WEBHOOK_PATH, content=dup_body,
            headers=_sign_webhook(WEBHOOK_SECRET, ts, dup_body),
        ).status_code == 400
        # Duplicate signature / timestamp headers rejected with 403.
        sig_val = _sign_webhook(WEBHOOK_SECRET, ts, raw)["X-G2C-Signature"]
        assert anon.post(
            early_access.WEBHOOK_PATH, content=raw,
            headers=[
                ("Content-Type", "application/json"),
                ("X-G2C-Timestamp", str(ts)),
                ("X-G2C-Signature", sig_val),
                ("X-G2C-Signature", sig_val),
            ],
        ).status_code == 403
        assert anon.post(
            early_access.WEBHOOK_PATH, content=raw,
            headers=[
                ("Content-Type", "application/json"),
                ("X-G2C-Timestamp", str(ts)),
                ("X-G2C-Timestamp", str(ts)),
                ("X-G2C-Signature", sig_val),
            ],
        ).status_code == 403

        # Valid signed webhook enqueues masked lead; duplicate returns duplicate=true.
        r1 = anon.post(early_access.WEBHOOK_PATH, content=raw, headers=_sign_webhook(WEBHOOK_SECRET, ts, raw))
        assert r1.status_code == 200 and r1.json()["duplicate"] is False
        req_id = r1.json()["request_id"]
        r2 = anon.post(early_access.WEBHOOK_PATH, content=raw, headers=_sign_webhook(WEBHOOK_SECRET, ts, raw))
        assert r2.status_code == 200 and r2.json()["duplicate"] is True and r2.json()["request_id"] == req_id
        anon.close()

        # Verify ZERO plaintext email in store, local audit, global audit, or rendered HTML.
        admin, admin_csrf = clients[Role.ADMIN]
        page = admin.get(early_access.ROOT)
        assert page.status_code == 200
        assert "a***@example.com" in page.text
        assert lead_email.lower() not in page.text and lead_email not in page.text
        assert "<script>" not in page.text
        assert lead_email.lower() not in repr(ea_store.list_records())
        assert lead_email.lower() not in repr(ea_store.recent_audit())
        assert lead_email.lower() not in repr(store.audit_events())

        # RBAC checks.
        assert clients[Role.CONTENT][0].get(early_access.ROOT).status_code == 403
        assert clients[Role.AUDITOR][0].get(early_access.ROOT).status_code == 200
        assert clients[Role.AUDITOR][0].post(
            f"{early_access.ROOT}/{req_id}/reject",
            data={"csrf": clients[Role.AUDITOR][1], "note": "no"},
            headers={"Origin": ORIGIN},
        ).status_code == 403
        assert clients[Role.SUPPORT][0].post(
            f"{early_access.ROOT}/{req_id}/approve",
            data={"csrf": clients[Role.SUPPORT][1], "note": ""},
            headers={"Origin": ORIGIN},
        ).status_code == 403

        # Unauthenticated requests with malformed path IDs must return 401/303 (not 400).
        anon_ea = TestClient(app, base_url=ORIGIN, follow_redirects=False)
        try:
            assert anon_ea.post(
                f"{early_access.ROOT}/bad!/approve",
                data={"csrf": "x", "note": ""},
                headers={"Origin": ORIGIN},
            ).status_code in (303, 401)
            assert anon_ea.post(
                f"{early_access.ROOT}/bad!/reject",
                data={"csrf": "x", "note": "reason"},
                headers={"Origin": ORIGIN},
            ).status_code in (303, 401)
        finally:
            anon_ea.close()

        # Approve fails closed without dispatch socket; stays pending.
        denied_approve = admin.post(
            f"{early_access.ROOT}/{req_id}/approve",
            data={"csrf": admin_csrf, "note": "ok"},
            headers={"Origin": ORIGIN},
        )
        assert denied_approve.status_code == 503
        assert "fail-closed" in denied_approve.text
        assert ea_store.get(req_id).status == "pending"
        assert ea_store.get(req_id).invite_status == "not_sent"

        # HMAC lookup finds lead without saving/echoing email.
        lk = admin.post(
            f"{early_access.ROOT}/lookup",
            data={"csrf": admin_csrf, "email": lead_email},
            headers={"Origin": ORIGIN},
        )
        assert lk.status_code == 200 and req_id[:12] in lk.text and lead_email.lower() not in lk.text

        # Reject requires non-empty reason and scrubs accidental emails in note.
        assert admin.post(
            f"{early_access.ROOT}/{req_id}/reject",
            data={"csrf": admin_csrf, "note": "   "},
            headers={"Origin": ORIGIN},
        ).status_code == 400
        rej = admin.post(
            f"{early_access.ROOT}/{req_id}/reject",
            data={"csrf": admin_csrf, "note": "duplicate of bob@example.com"},
            headers={"Origin": ORIGIN},
        )
        assert rej.status_code == 303
        rec = ea_store.get(req_id)
        assert rec.status == "rejected" and "bob@example.com" not in (rec.review_note or "")
        assert "已脱敏邮箱" in (rec.review_note or "")
        assert "bob@example.com" not in repr(store.audit_events())
    finally:
        for c, _ in clients.values():
            c.close()


def test_early_access_approve_happy_path_via_dispatch_socket():
    store = MemoryStore()
    auth = Auth(store, clock=NOW.timestamp, monotonic=NOW.timestamp)
    ea_store = early_access.EarlyAccessStore()
    seen_dispatch = []

    def dispatch_handler(raw: bytes) -> dict:
        req = json.loads(raw)
        seen_dispatch.append(req)
        assert "email" not in req  # Zero plaintext email sent over socket
        assert req["version"] == early_access.DISPATCH_VERSION
        return {"outcome": "ok", "allowlist_ref": "wl-20261223-001", "invite_status": "sent"}

    with _serving_socket("early-access.sock", dispatch_handler) as sock:
        dispatcher = early_access.EarlyAccessDispatcher(sock)
        app = create_app(
            auth,
            early_access_store=ea_store,
            early_access_hmac_key=HMAC_KEY,
            early_access_dispatcher=dispatcher,
        )
        clients = _make_clients(app, store)
        try:
            ops, ops_csrf = clients[Role.OPS]
            batch = json.dumps([{
                "name": "Bob",
                "email": "bob@example.org",
                "source": "Reddit",
                "refChannel": "postcard",
                "consentAbroad": True,
            }])
            imp = ops.post(
                f"{early_access.ROOT}/import",
                data={"csrf": ops_csrf, "payload": batch},
                headers={"Origin": ORIGIN},
            )
            assert imp.status_code == 200 and "已导入 1 条新申请" in imp.text
            rec = ea_store.list_records()[0]
            app_res = ops.post(
                f"{early_access.ROOT}/{rec.request_id}/approve",
                data={"csrf": ops_csrf, "note": "postcard pilot"},
                headers={"Origin": ORIGIN},
            )
            assert app_res.status_code == 303
            done = ea_store.get(rec.request_id)
            assert done.status == "approved" and done.allowlist_ref == "wl-20261223-001" and done.invite_status == "sent"
            assert len(seen_dispatch) == 1
            assert any(e.action is AuditAction.EARLY_ACCESS_APPROVE and e.result is AuditResult.SUCCESS for e in store.audit_events())
            # Audit page renders OW2 labels cleanly without leaks.
            audit_html = clients[Role.AUDITOR][0].get("/admin/audit").text
            assert "Early Access · 批准入池" in audit_html and "bob@example.org" not in audit_html
        finally:
            for c, _ in clients.values():
                c.close()


def test_early_access_import_large_payload_and_duplicate_keys():
    store = MemoryStore()
    auth = Auth(store, clock=NOW.timestamp, monotonic=NOW.timestamp)
    ea_store = early_access.EarlyAccessStore()
    app = create_app(auth, early_access_store=ea_store, early_access_hmac_key=HMAC_KEY)
    clients = _make_clients(app, store)
    try:
        ops, ops_csrf = clients[Role.OPS]
        # >8KB (around 16KB) valid JSON batch succeeds without hitting default FORM_LIMIT=8192.
        items = [
            {
                "name": f"Traveller {i}",
                "email": f"t{i}@example.org",
                "source": "Search",
                "refChannel": "google",
                "country": "A" * 70,
                "when": "Within 3 months",
                "dest": ["Beijing", "Shanghai", "Chengdu", "Guangzhou & Shenzhen"],
                "needs": ["Payments", "Transport", "Trip planning", "Booking", "Food", "Language", "Visa & entry"],
                "consentAbroad": True,
            }
            for i in range(45)
        ]
        large_json = json.dumps(items, separators=(",", ":"))
        assert 12_000 <= len(large_json.encode("utf-8")) <= early_access.MAX_IMPORT_BYTES
        res = ops.post(
            f"{early_access.ROOT}/import",
            data={"csrf": ops_csrf, "payload": large_json},
            headers={"Origin": ORIGIN},
        )
        assert res.status_code == 200 and "已导入 45 条新申请" in res.text

        # Oversized (>32KB) JSON payload still returns 413.
        too_big = "[" + (" " * (early_access.MAX_IMPORT_BYTES + 100)) + "]"
        res_big = ops.post(
            f"{early_access.ROOT}/import",
            data={"csrf": ops_csrf, "payload": too_big},
            headers={"Origin": ORIGIN},
        )
        assert res_big.status_code == 413

        # Duplicate keys in imported JSON are rejected with 400.
        dup_json = (
            '[{"name":"Eve","name":"Mallory","email":"eve@example.org",'
            '"source":"Search","refChannel":"google","consentAbroad":true}]'
        )
        res_dup = ops.post(
            f"{early_access.ROOT}/import",
            data={"csrf": ops_csrf, "payload": dup_json},
            headers={"Origin": ORIGIN},
        )
        assert res_dup.status_code == 400 and "JSON 格式无效" in res_dup.text
    finally:
        for c, _ in clients.values():
            c.close()


def test_ops_metrics_skips_symlink_access_log(tmp_path):
    log_dir = tmp_path / "access"
    log_dir.mkdir()
    secret_file = tmp_path / "secret.jsonl"
    secret_line = {"phase": "finished", "ts": NOW.isoformat().replace("+00:00", "Z"), "status": 500, "duration_ms": 999.0}
    secret_file.write_text(json.dumps(secret_line) + "\n")
    link_file = log_dir / f"access-{NOW.date().isoformat()}.jsonl"
    link_file.symlink_to(secret_file)
    health = ops_metrics_socket._read_api_health(log_dir, NOW)
    assert health is not None and health["total_requests"] == 0 and health["error_requests"] == 0


def test_user_360_view_rbac_usage_and_actions():
    store = MemoryStore()
    auth = Auth(store, clock=NOW.timestamp, monotonic=NOW.timestamp)
    bound_acct = {
        "account": "a1b2c3d4e5f6",
        "state": "bound",
        "bound_at": "2026-12-01T02:00:00Z",
        "retired_at": None,
        "suspended_at": None,
        "sessions_since": "2026-12-05T04:00:00Z",
        "methods": [{"provider": "apple", "since": "2026-12-01T02:00:00Z", "last_signin_at": "2026-12-22T09:15:00Z"}],
    }
    reader = ops_metrics_socket.OpsMetricsReader(lambda: _FakeConn(_fake_db_handler), clock=lambda: NOW)

    with (
        _serving_socket("admin.sock", lambda _raw: {"outcome": "ok", "accounts": [bound_acct]}) as admin_sock,
        _serving_socket("metrics.sock", lambda raw: ops_metrics_socket.answer(reader, raw)) as metrics_sock,
    ):
        app = create_app(
            auth,
            signin_admin=SigninAdminClient(admin_sock),
            ops_metrics=OpsMetricsClient(metrics_sock),
        )
        clients = _make_clients(app, store)
        try:
            # Roster links to 360° view.
            roster = clients[Role.ADMIN][0].get("/admin/beta-users")
            assert roster.status_code == 200 and 'href="/admin/beta-users/a1b2c3d4e5f6"' in roster.text

            # Admin sees full 360° view with action form.
            u_admin = clients[Role.ADMIN][0].get("/admin/beta-users/a1b2c3d4e5f6")
            assert u_admin.status_code == 200
            assert "Apple" in u_admin.text and "4 / 400" in u_admin.text and "12,345" in u_admin.text
            assert "已授权（0070）" in u_admin.text
            assert 'action="/admin/beta-users/account"' in u_admin.text

            # Unauthenticated request with malformed account ID returns 303/401, not 400.
            anon_360 = TestClient(app, base_url=ORIGIN, follow_redirects=False)
            try:
                assert anon_360.get("/admin/beta-users/bad!").status_code in (303, 401)
            finally:
                anon_360.close()

            # Support/Auditor read-only: no mutation form.
            for ro_role in (Role.SUPPORT, Role.AUDITOR):
                resp = clients[ro_role][0].get("/admin/beta-users/a1b2c3d4e5f6")
                assert resp.status_code == 200 and 'action="/admin/beta-users/account"' not in resp.text
                assert "当前角色为只读视图" in resp.text

            # Content role denied.
            assert clients[Role.CONTENT][0].get("/admin/beta-users/a1b2c3d4e5f6").status_code == 403

            # Invalid ID rejected, unknown ID 404.
            assert clients[Role.ADMIN][0].get("/admin/beta-users/BAD-ID").status_code == 400
            assert clients[Role.ADMIN][0].get("/admin/beta-users/000000000000").status_code == 404
        finally:
            for c, _ in clients.values():
                c.close()
