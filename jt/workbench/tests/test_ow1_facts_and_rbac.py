"""OW1 (#3565) tests: /admin/facts dashboard, unified sidebar IA, fine-grained RBAC,
production hiding of synthetic demo routes, and vercel-beta-admin retirement banner checks.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from jt.workbench import facts_console
from jt.workbench.app import SESSION_COOKIE, ProxyEntry, create_app
from jt.workbench.auth import Auth
from jt.workbench.picks_store import PicksStore
from jt.workbench.security import new_token, token_digest
from jt.workbench.store import Account, AuditAction, MemoryStore, Role, Session


ORIGIN = "https://127.0.0.1:8443"
NOW = 1_798_000_000  # 2026-12-23 UTC+8
TODAY = date(2026, 12, 23)
REPO_ROOT = Path(__file__).resolve().parents[3]


def _make_clients(app, store: MemoryStore, *, now: int = NOW) -> dict[Role, tuple[TestClient, str]]:
    clients: dict[Role, tuple[TestClient, str]] = {}
    for role in Role:
        username = f"u-{role.value}"
        store.save_account(Account(username, role))
        tok, csrf = new_token(), new_token()
        store.save_session(token_digest(tok), Session(username, role, csrf, now + 7200, now + 900))
        client = TestClient(app, base_url=ORIGIN, follow_redirects=False)
        client.cookies.set(SESSION_COOKIE, tok)
        clients[role] = (client, csrf)
    return clients


@pytest.fixture
def rbac_env():
    store = MemoryStore()
    auth = Auth(store, clock=lambda: NOW, monotonic=lambda: NOW)
    app = create_app(auth, picks=PicksStore(), demo_routes=True, facts_desk=True)
    clients = _make_clients(app, store)
    try:
        yield SimpleNamespace(app=app, store=store, auth=auth, clients=clients)
    finally:
        for client, _ in clients.values():
            client.close()


def test_facts_dashboard_loads_real_reviews_sorts_filters_and_escapes():
    # Probe 3 days before the earliest upcoming review date so expired, expiring (<=7d),
    # and fresh buckets are all exercised even after upcoming cards are renewed (#3653).
    base = facts_console.load_facts_snapshot(TODAY)
    next_due = min(row.review_on for row in base.rows if row.review_on > TODAY)
    probe_day = max(TODAY, next_due - timedelta(days=3))
    probe_now = int(datetime(probe_day.year, probe_day.month, probe_day.day, 12, 0, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp())

    snap = facts_console.load_facts_snapshot(probe_day)
    assert snap.review_version == "g2c-fact-card-reviews.1"
    assert snap.review_count >= 1
    assert snap.counts["total"] == len(snap.rows)
    assert snap.counts["expired"] + snap.counts["expiring"] + snap.counts["fresh"] == snap.counts["total"]
    assert snap.counts["expired"] >= 1
    assert snap.counts["expiring"] >= 1
    assert snap.counts["fresh"] >= 1

    # Ordering invariant: expired -> expiring -> fresh.
    order = {"expired": 0, "expiring": 1, "fresh": 2}
    ranks = [order[row.state] for row in snap.rows]
    assert ranks == sorted(ranks)

    store = MemoryStore()
    auth = Auth(store, clock=lambda: probe_now, monotonic=lambda: probe_now)
    app = create_app(auth, facts_desk=True)
    clients = _make_clients(app, store, now=probe_now)
    try:
        admin, _ = clients[Role.ADMIN]
        res = admin.get(facts_console.PATH)
        assert res.status_code == 200
        assert res.headers["cache-control"] == "no-store"
        assert "default-src 'none'" in res.headers["content-security-policy"]
        assert "card_reviews.v1.json" in res.text
        assert str(snap.counts["total"]) in res.text
        assert "官方事实保鲜看板" in res.text
        home_user = Path.home().name
        assert home_user not in res.text and ("/" + "Users/") not in res.text and ("file:" + "///") not in res.text
        # Every rendered external source link uses https:// and noopener noreferrer.
        for href in re.findall(r'class="fc-source-link" href="([^"]+)"', res.text):
            assert href.startswith("https://")
        assert 'rel="noopener noreferrer"' in res.text

        # Filter views match snapshot counts.
        exp_page = admin.get(facts_console.PATH, params={"state": "expired"})
        assert exp_page.status_code == 200
        assert f"当前匹配 <strong>{snap.counts['expired']}</strong> 条" in exp_page.text
        soon_page = admin.get(facts_console.PATH, params={"state": "expiring"})
        assert soon_page.status_code == 200
        assert f"当前匹配 <strong>{snap.counts['expiring']}</strong> 条" in soon_page.text
        rev_page = admin.get(facts_console.PATH, params={"review": "reviewed"})
        assert rev_page.status_code == 200
        assert f"当前匹配 <strong>{snap.counts['reviewed']}</strong> 条" in rev_page.text

        # HTML escaping & invalid query params & read-only enforcement.
        xss = admin.get(facts_console.PATH, params={"q": "<script>alert(1)</script>"})
        assert xss.status_code == 200 and "<script>" not in xss.text
        for bad_qs in ("?state=bogus", "?risk=extreme", "?review=maybe", "?domain=unknown", "?extra=1", "?state=fresh&state=expired"):
            assert admin.get(facts_console.PATH + bad_qs).status_code == 400
        assert admin.post(facts_console.PATH).status_code == 405
        assert any(ev.action is AuditAction.VIEW and ev.actor == "u-admin" for ev in store.audit_events())
    finally:
        for client, _ in clients.values():
            client.close()


def test_facts_dashboard_fails_closed_when_loader_errors(monkeypatch):
    store = MemoryStore()
    auth = Auth(store, clock=lambda: NOW, monotonic=lambda: NOW)
    app = create_app(auth, facts_desk=True)
    clients = _make_clients(app, store)
    try:
        def boom(_today):
            raise RuntimeError("missing file")

        monkeypatch.setattr(facts_console, "load_facts_snapshot", boom)
        resp = clients[Role.AUDITOR][0].get(facts_console.PATH)
        assert resp.status_code == 503 and "官方事实规则集暂不可用" in resp.text
        assert "missing file" not in resp.text
    finally:
        for client, _ in clients.values():
            client.close()


@pytest.mark.parametrize(
    "path, allowed",
    [
        ("/admin/accounts", {Role.ADMIN}),
        ("/admin/audit", {Role.ADMIN, Role.AUDITOR}),
        ("/admin/beta-users", {Role.ADMIN, Role.OPS, Role.SUPPORT, Role.AUDITOR}),
        ("/admin/server-switches", {Role.ADMIN, Role.OPS, Role.AUDITOR}),
        ("/admin/picks", {Role.ADMIN, Role.OPS, Role.CONTENT, Role.AUDITOR}),
        ("/admin/picks/corrections", {Role.ADMIN, Role.OPS, Role.CONTENT, Role.AUDITOR}),
        ("/admin/facts", {Role.ADMIN, Role.OPS, Role.CONTENT, Role.AUDITOR}),
    ],
)
def test_rbac_matrix_get_routes(rbac_env, path, allowed):
    anon = TestClient(rbac_env.app, base_url=ORIGIN, follow_redirects=False)
    assert anon.get(path).status_code == 401
    anon.close()
    for role, (client, _csrf) in rbac_env.clients.items():
        expected = 200 if role in allowed else 403
        assert client.get(path).status_code == expected, f"{role} on {path}"


def test_rbac_write_privilege_escalation_negatives(rbac_env):
    place_id = "pl_bj_huaerdaofu"
    editorial = {"expected_revision": "0", "editorial_recommended": "1", "editorial_reason": "Check"}

    # Non-writers (ops, support, auditor, operator, reviewer) denied on all Picks writes.
    for role in (Role.OPS, Role.SUPPORT, Role.AUDITOR, Role.OPERATOR, Role.REVIEWER):
        client, csrf = rbac_env.clients[role]
        assert client.post(
            f"/admin/picks/{place_id}/editorial",
            data={"csrf": csrf, **editorial},
            headers={"Origin": ORIGIN},
        ).status_code == 403
        assert client.post(
            "/admin/picks/corrections",
            data={"csrf": csrf, "place_id": place_id, "fact_key": "english_front_desk", "summary": "x", "source_url": ""},
            headers={"Origin": ORIGIN},
        ).status_code == 403

    # Read-only Picks page hides write forms for ops and auditor.
    for role in (Role.OPS, Role.AUDITOR):
        detail = rbac_env.clients[role][0].get(f"/admin/picks/{place_id}")
        assert detail.status_code == 200 and "只读模式" in detail.text
        assert f'action="/admin/picks/{place_id}/editorial"' not in detail.text

    # Content role cannot manage staff accounts, read audit, or read beta users / server switches.
    content_client, content_csrf = rbac_env.clients[Role.CONTENT]
    assert content_client.post(
        "/admin/accounts/create",
        data={
            "csrf": content_csrf, "username": "rogue", "role": "admin",
            "password": "long enough password", "confirm": "long enough password",
        },
        headers={"Origin": ORIGIN},
    ).status_code == 403
    assert content_client.get("/admin/audit").status_code == 403
    assert content_client.get("/admin/beta-users").status_code == 403
    assert content_client.get("/admin/server-switches").status_code == 403

    # Auditor cannot export beta enrollment batches or mutate accounts.
    auditor_client, auditor_csrf = rbac_env.clients[Role.AUDITOR]
    beta_html = auditor_client.get("/admin/beta-users").text
    assert 'action="/admin/beta-users/intake"' not in beta_html
    assert auditor_client.post(
        "/admin/beta-users/intake",
        data={"csrf": auditor_csrf, "emails": "traveller@example.test"},
        headers={"Origin": ORIGIN},
    ).status_code == 403

    # Support can view beta users but cannot export enrollment batches.
    support_client, support_csrf = rbac_env.clients[Role.SUPPORT]
    assert support_client.get("/admin/beta-users").status_code == 200
    assert support_client.post(
        "/admin/beta-users/intake",
        data={"csrf": support_csrf, "emails": "traveller@example.test"},
        headers={"Origin": ORIGIN},
    ).status_code == 403


def test_unified_sidebar_csp_and_hidden_demo_routes_in_production():
    store = MemoryStore()
    auth = Auth(store, clock=lambda: NOW, monotonic=lambda: NOW)
    app = create_app(auth, demo_routes=False, facts_desk=True)
    clients = _make_clients(app, store)
    try:
        # Demo routes completely absent (404).
        for role in (Role.ADMIN, Role.OPS, Role.SUPPORT, Role.OPERATOR, Role.REVIEWER):
            client, _ = clients[role]
            for demo_path in ("/queue", "/queue/alerts", "/cases", "/operations"):
                assert client.get(demo_path).status_code == 404, f"{role} on {demo_path}"

        # Sidebar shows only role-appropriate links and hides demo routes.
        home = clients[Role.ADMIN][0].get("/")
        assert home.status_code == 200
        assert 'class="wb-sidebar"' in home.text
        assert 'aria-current="page"' in home.text
        assert "生产模式已默认隐藏" in home.text
        for hidden in ('href="/queue"', 'href="/cases"', 'href="/operations"'):
            assert hidden not in home.text
        for visible in ('href="/admin/beta-users"', 'href="/admin/facts"', 'href="/admin/server-switches"', 'href="/admin/accounts"', 'href="/admin/audit"'):
            assert visible in home.text

        # Content editor sidebar does not expose accounts, audit, or beta users.
        content_home = clients[Role.CONTENT][0].get("/")
        assert 'href="/admin/facts"' in content_home.text
        for forbidden in ('href="/admin/accounts"', 'href="/admin/audit"', 'href="/admin/beta-users"', 'href="/admin/server-switches"'):
            assert forbidden not in content_home.text

        # Verify CSP style-src hash exactly matches rendered <style> and zero leaks.
        style = re.search(r"<style>(.*?)</style>", home.text, re.S).group(1)
        expected_hash = base64.b64encode(hashlib.sha256(style.encode()).digest()).decode()
        assert f"style-src 'sha256-{expected_hash}'" in home.headers["content-security-policy"]
        assert "<script" not in home.text and "style=" not in home.text
        home_user = Path.home().name
        assert home_user not in home.text and ("/" + "Users/") not in home.text and ("file:" + "///") not in home.text

        # Proxy mode refuses explicit demo_routes=True.
        with pytest.raises(ValueError, match="synthetic demo routes are disabled"):
            create_app(auth, proxy=ProxyEntry("jtadmin.go2china.space", lambda: None), demo_routes=True)
    finally:
        for client, _ in clients.values():
            client.close()


def test_vercel_beta_admin_retirement_banner_and_csp():
    root = REPO_ROOT / "vercel-beta-admin"
    readme = (root / "README.md").read_text(encoding="utf-8")
    index_html = (root / "public/index.html").read_text(encoding="utf-8")
    app_js = (root / "public/app.js").read_text(encoding="utf-8")
    vercel_cfg = json.loads((root / "vercel.json").read_text(encoding="utf-8"))

    assert "退役与收编" in readme and "jtadmin.go2china.space/admin/beta-users" in readme
    assert "回滚" in readme
    assert 'class="retirement-banner"' in index_html
    assert "https://jtadmin.go2china.space/admin/beta-users" in index_html
    assert "<form" not in index_html and "style=" not in index_html
    assert "https://jtadmin.go2china.space" in app_js and "/admin/beta-users" in app_js
    assert vercel_cfg["outputDirectory"] == "public"
    csp = next(h["value"] for h in vercel_cfg["headers"][0]["headers"] if h["key"] == "Content-Security-Policy")
    assert "default-src 'none'" in csp and "connect-src https://jtadmin.go2china.space" in csp

    home_user = Path.home().name
    for rel in ("README.md", "public/index.html", "public/app.js", "public/app.css", "vercel.json"):
        text = (root / rel).read_text(encoding="utf-8")
        assert home_user not in text and ("/" + "Users/") not in text and ("file:" + "///") not in text
