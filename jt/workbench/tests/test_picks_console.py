"""Comprehensive L0 tests for Lio's Picks CMS, dual review, revocation, audit isolation, and g2c.content.picks.1."""

from __future__ import annotations

import ast
import asyncio
import json
import os
import re
import subprocess
import sys
from base64 import b64decode, b64encode
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest
from cj_strict_json import compact
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from jt.workbench import picks_protocol as proto
from jt.workbench.app import SESSION_COOKIE, ProxyEntry, create_app
from jt.workbench.auth import Auth
from jt.workbench.picks_console import ROOT
from jt.workbench.picks_store import FactRecord, PicksError, PicksStore
from jt.workbench.security import new_token, token_digest
from jt.workbench.store import Account, AuditResult, MemoryStore, Role, Session

ORIGIN = "https://127.0.0.1:8443"
NOW = 1_797_928_000  # 2026-12-22 16:26:40+08:00 (UTC+8)
TODAY = "2026-12-22"
DUE_30 = "2027-01-21"


@pytest.fixture
def desk():
    clock = SimpleNamespace(now=NOW)
    store = MemoryStore()
    auth = Auth(store, clock=lambda: clock.now, monotonic=lambda: NOW)
    app = create_app(auth, picks=PicksStore())
    clients = {}
    for user, role in (
        ("author", Role.ADMIN),
        ("reviewer", Role.ADMIN),
        ("third_admin", Role.ADMIN),
        ("operator", Role.OPERATOR),
        ("staff_rev", Role.REVIEWER),
    ):
        store.save_account(Account(user, role))
        token, csrf = new_token(), new_token()
        store.save_session(token_digest(token), Session(user, role, csrf, NOW + 7200, NOW + 900))
        client = TestClient(app, base_url=ORIGIN, follow_redirects=False)
        client.cookies.set(SESSION_COOKIE, token)
        clients[user] = (client, csrf)
    try:
        yield SimpleNamespace(app=app, auth=auth, store=store, clock=clock, clients=clients)
    finally:
        for client, _ in clients.values():
            client.close()


def _post(user_pair, path: str, data: dict, *, origin: str = ORIGIN):
    client, csrf = user_pair
    return client.post(path, data={"csrf": csrf, **data}, headers={"Origin": origin})


def _extract_pending_form(html: str, action_suffix: str) -> tuple[str, str]:
    match = re.search(
        rf'action="({ROOT}/requests/[a-f0-9]+/{action_suffix})".*?name="digest" value="([a-f0-9]{{64}})"',
        html,
        re.S,
    )
    assert match is not None, f"missing {action_suffix} form in page"
    return match.group(1), match.group(2)


def _export_json(desk, city: str) -> tuple[bytes, dict, object]:
    resp = desk.clients["reviewer"][0].get(f"{ROOT}/export/{city}.json")
    assert resp.status_code == 200
    assert resp.headers["cache-control"] == "no-store"
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-g2c-picks-city"] == city
    assert resp.headers["x-g2c-picks-min-build"] == "105"
    assert resp.headers["x-g2c-picks-sha256"] == sha256(resp.content).hexdigest()
    return resp.content, proto.validate_overlay(resp.content, city=city), resp


def test_nav_auth_csrf_csp_and_no_private_key_in_web_modules(desk):
    author, op, rev = desk.clients["author"], desk.clients["operator"], desk.clients["staff_rev"]
    home = author[0].get("/")
    assert home.status_code == 200
    assert f'href="{ROOT}"' in home.text

    listing = author[0].get(ROOT)
    assert listing.status_code == 200
    assert "no-store" in listing.headers["cache-control"]
    assert "default-src 'none'" in listing.headers["content-security-policy"]
    assert "style-src 'sha256-" in listing.headers["content-security-policy"]
    assert "beijing" in listing.text and "shanghai" in listing.text

    # Unauthenticated and non-ADMIN roles denied everywhere.
    anon = TestClient(desk.app, base_url=ORIGIN, follow_redirects=False)
    for path in (ROOT, f"{ROOT}/corrections", f"{ROOT}/pl_bj_huaerdaofu", f"{ROOT}/export/beijing.json"):
        assert anon.get(path).status_code == 401
        assert op[0].get(path).status_code == 403
        assert rev[0].get(path).status_code == 403
    anon.close()

    # Exporting before revision 1 returns 404.
    assert author[0].get(f"{ROOT}/export/beijing.json").status_code == 404
    assert author[0].get(f"{ROOT}/export/shanghai.json").status_code == 404

    # Origin, CSRF, and extra-field guards.
    editorial = {"expected_revision": "0", "editorial_recommended": "1", "editorial_reason": "Close to subway"}
    assert _post(author, f"{ROOT}/pl_bj_huaerdaofu/editorial", editorial, origin="https://evil.invalid").status_code == 403
    assert author[0].post(
        f"{ROOT}/pl_bj_huaerdaofu/editorial",
        data={"csrf": "bad", **editorial},
        headers={"Origin": ORIGIN},
    ).status_code == 403
    assert _post(author, f"{ROOT}/pl_bj_huaerdaofu/editorial", {**editorial, "extra": "x"}).status_code == 400
    assert _post(op, f"{ROOT}/pl_bj_huaerdaofu/editorial", editorial).status_code == 403

    # Static check: web modules never import or call private-key loading / Ed25519 signing.
    workbench_dir = Path(proto.__file__).parent
    forbidden_names = {
        "Ed25519PrivateKey",
        "load_ed25519_private_key_from_fd",
        "sign_envelope",
        "sign_overlay_with_fd",
    }
    for filename in ("picks_store.py", "picks_console.py", "facts_console.py", "rbac.py", "app.py", "pages.py"):
        tree = ast.parse((workbench_dir / filename).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                assert node.id not in forbidden_names, f"{filename} references {node.id}"
            elif isinstance(node, ast.Attribute):
                assert node.attr not in forbidden_names, f"{filename} accesses {node.attr}"
            elif isinstance(node, ast.alias):
                assert node.name not in forbidden_names, f"{filename} imports {node.name}"


def _asgi_get(app, *, host: str, path: str, cookie: str = "") -> tuple[int, str]:
    headers = [(b"host", host.encode()), (b"x-forwarded-proto", b"https")]
    if cookie:
        headers.append((b"cookie", cookie.encode()))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": headers,
        "client": None,
        "server": (host, 80),
    }
    sent: list[dict] = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    asyncio.run(app(scope, receive, send))
    start = next(msg for msg in sent if msg["type"] == "http.response.start")
    body = b"".join(msg.get("body", b"") for msg in sent if msg["type"] == "http.response.body")
    return start["status"], body.decode("utf-8")


def test_picks_disabled_by_default_and_proxy_guard():
    store = MemoryStore()
    auth = Auth(store, clock=lambda: NOW, monotonic=lambda: NOW)
    store.save_account(Account("admin", Role.ADMIN))
    token, csrf = new_token(), new_token()
    store.save_session(token_digest(token), Session("admin", Role.ADMIN, csrf, NOW + 7200, NOW + 900))

    default_app = create_app(auth)
    assert not hasattr(default_app.state, "picks")
    with TestClient(default_app, base_url=ORIGIN, follow_redirects=False) as client:
        client.cookies.set(SESSION_COOKIE, token)
        home = client.get("/")
        assert home.status_code == 200
        assert ROOT not in home.text
        accounts = client.get("/admin/accounts")
        assert accounts.status_code == 200
        assert ROOT not in accounts.text
        for path in (ROOT, f"{ROOT}/corrections", f"{ROOT}/pl_bj_huaerdaofu", f"{ROOT}/export/beijing.json"):
            assert client.get(path).status_code == 404

    proxy = ProxyEntry("jtadmin.go2china.space", lambda: None)
    proxy_app = create_app(auth, proxy=proxy)
    assert not any(getattr(route, "path", "").startswith(ROOT) for route in proxy_app.routes)
    home_status, home_html = _asgi_get(
        proxy_app, host=proxy.host, path="/", cookie=f"{SESSION_COOKIE}={token}"
    )
    assert home_status == 200
    assert ROOT not in home_html
    picks_status, _ = _asgi_get(
        proxy_app, host=proxy.host, path=ROOT, cookie=f"{SESSION_COOKIE}={token}"
    )
    assert picks_status == 404

    class FakePostgresStore(MemoryStore):
        def picks_connection(self):
            raise AssertionError("not connected")

    with pytest.raises(ValueError, match="PostgreSQL persistence"):
        create_app(auth, proxy=proxy, picks=PicksStore())

    from jt.workbench.postgres import PostgresStore

    pg_store = PostgresStore("dbname=jt_workbench user=jt_workbench_runtime host=/tmp")
    pg_auth = Auth(pg_store, clock=lambda: NOW, monotonic=lambda: NOW)
    with pytest.raises(ValueError, match="PostgreSQL persistence"):
        create_app(pg_auth, picks=PicksStore())

    # Persistent picks desk IS permitted alongside proxy and hk_release in OW1 production mode.
    persisted_app = create_app(auth, proxy=proxy, hk_release=True, picks=PicksStore(pg=FakePostgresStore()))
    assert any(getattr(route, "path", "").startswith(ROOT) for route in persisted_app.routes)


def test_pilot_default_list_and_filters(desk):
    catalog = proto.load_places_catalog()
    expected_pilot_core = {
        pid
        for pid, row in catalog.items()
        if row["city"] in proto.PILOT_CITIES and row["category"] in ("hotel", "food", "attraction")
    }
    page = desk.clients["author"][0].get(ROOT)
    assert page.status_code == 200
    listed = set(re.findall(r"<td><code>(pl_[a-z0-9_]+)</code></td>", page.text))
    assert listed == expected_pilot_core

    bj_hotels = desk.clients["author"][0].get(ROOT, params={"city": "beijing", "category": "hotel"})
    assert bj_hotels.status_code == 200
    hotel_ids = set(re.findall(r"<td><code>(pl_[a-z0-9_]+)</code></td>", bj_hotels.text))
    assert hotel_ids == {
        "pl_bj_haidianyalexuan", "pl_bj_huaerdaofu", "pl_bj_shoudujichangwanfeng",
        "pl_bj_intercontinental_sanlitun", "pl_bj_mandarin_oriental_wfj", "pl_bj_peninsula_beijing",
    }

    assert desk.clients["author"][0].get(ROOT, params={"city": "atlantis"}).status_code == 400
    assert desk.clients["author"][0].get(ROOT, params={"category": "spaceship"}).status_code == 400
    assert desk.clients["author"][0].get(ROOT, params={"status": "magic"}).status_code == 400


def test_dual_review_fact_verification_default_30_days_and_audit_zero_leak(desk):
    author, reviewer = desk.clients["author"], desk.clients["reviewer"]
    place_id = "pl_bj_huaerdaofu"

    # Submit editorial recommendation (Badge 1) independently of verified facts.
    r1 = _post(
        author,
        f"{ROOT}/{place_id}/editorial",
        {
            "expected_revision": "0",
            "editorial_recommended": "1",
            "editorial_reason": "Walkable Wangfujing location",
        },
    )
    assert r1.status_code == 303
    detail_author = author[0].get(f"{ROOT}/{place_id}").text
    assert "双人复核约束" in detail_author
    assert "取消申请" in detail_author
    # Author cannot self-approve even via direct POST.
    req_match = re.search(rf"{ROOT}/requests/([a-f0-9]+)/cancel", detail_author)
    digest_match = re.search(r'name="digest" value="([a-f0-9]{64})"', detail_author)
    assert req_match and digest_match
    self_approve = _post(author, f"{ROOT}/requests/{req_match.group(1)}/approve", {"digest": digest_match.group(1)})
    assert self_approve.status_code == 403
    assert author[0].get(f"{ROOT}/export/beijing.json").status_code == 404

    # Reviewer approves editorial recommendation -> revision 1.
    detail_rev = reviewer[0].get(f"{ROOT}/{place_id}").text
    approve_url, digest = _extract_pending_form(detail_rev, "approve")
    assert _post(reviewer, approve_url, {"digest": "0" * 64}).status_code == 409
    assert _post(reviewer, approve_url, {"digest": digest}).status_code == 303

    raw1, doc1, resp1 = _export_json(desk, "beijing")
    assert resp1.headers["x-g2c-picks-revision"] == "1"
    assert doc1["schema"] == "g2c-picks-overlay.1"
    assert doc1["generated_on"] == TODAY
    assert doc1["entries"][place_id] == {
        "editorial_recommended": True,
        "editorial_reason": "Walkable Wangfujing location",
        "facts": {},
    }

    # Submit fact verification with blank review_due_on -> defaults to +30 days (2027-01-21).
    r2 = _post(
        author,
        f"{ROOT}/{place_id}/facts",
        {
            "expected_revision": "1",
            "fact_key": "english_front_desk",
            "status": "satisfied",
            "hours": "24/7",
            "reason": "Confirmed by front desk call",
            "verified_on": TODAY,
            "review_due_on": "",
            "source_url": "https://example.com/waldorf-desk",
        },
    )
    assert r2.status_code == 303
    # Stale expected_revision refused.
    stale = _post(
        author,
        f"{ROOT}/{place_id}/facts",
        {
            "expected_revision": "0",
            "fact_key": "noise_level",
            "status": "satisfied",
            "hours": "Quiet courtyard rooms",
            "reason": "",
            "verified_on": TODAY,
            "review_due_on": DUE_30,
            "source_url": "",
        },
    )
    assert stale.status_code == 409

    # Reject non-HTTPS and userinfo URLs and inverted date range.
    for bad_url in ("http://example.com/a", "https://user:pass@example.com/a", "https://user@example.com/a"):
        resp = _post(
            author,
            f"{ROOT}/{place_id}/facts",
            {
                "expected_revision": "1",
                "fact_key": "noise_level",
                "status": "satisfied",
                "hours": "",
                "reason": "",
                "verified_on": TODAY,
                "review_due_on": DUE_30,
                "source_url": bad_url,
            },
        )
        assert resp.status_code == 400
    inverted = _post(
        author,
        f"{ROOT}/{place_id}/facts",
        {
            "expected_revision": "1",
            "fact_key": "noise_level",
            "status": "satisfied",
            "hours": "",
            "reason": "",
            "verified_on": "2026-12-22",
            "review_due_on": "2026-12-21",
            "source_url": "",
        },
    )
    assert inverted.status_code == 400

    # Approve fact -> revision 2.
    approve_url, digest = _extract_pending_form(reviewer[0].get(f"{ROOT}/{place_id}").text, "approve")
    assert _post(reviewer, approve_url, {"digest": digest}).status_code == 303
    raw2, doc2, resp2 = _export_json(desk, "beijing")
    assert resp2.headers["x-g2c-picks-revision"] == "2"
    fact = doc2["entries"][place_id]["facts"]["english_front_desk"]
    assert fact == {
        "status": "satisfied",
        "hours": "24/7",
        "reason": "Confirmed by front desk call",
        "verified_on": TODAY,
        "review_due_on": DUE_30,
        "source_url": "https://example.com/waldorf-desk",
    }

    # Zero internal audit leakage in public overlay bytes.
    text2 = raw2.decode("utf-8")
    for forbidden in (
        "verifier",
        "reviewer",
        "author",
        "correction_ticket_id",
        "revoked_reason",
        "editorial_author",
        "editorial_reviewer",
        '"author"',
        '"reviewer"',
    ):
        assert forbidden not in text2

    # Advance clock past review_due_on -> listed under expired filter, dropped from verified filter, shown as unknown.
    desk.clock.now += 32 * 86400
    expired_page = author[0].get(ROOT, params={"city": "beijing", "status": "expired"}).text
    assert place_id in expired_page
    verified_page = author[0].get(ROOT, params={"city": "beijing", "status": "verified"}).text
    assert place_id not in verified_page
    detail_expired = author[0].get(f"{ROOT}/{place_id}").text
    assert "已过期 → unknown" in detail_expired


def test_inactive_author_cannot_be_approved(desk):
    author, reviewer = desk.clients["author"], desk.clients["reviewer"]
    place_id = "pl_bj_gugong"
    r = _post(
        author,
        f"{ROOT}/{place_id}/editorial",
        {"expected_revision": "0", "editorial_recommended": "1", "editorial_reason": "Must-see imperial palace"},
    )
    assert r.status_code == 303
    approve_url, digest = _extract_pending_form(reviewer[0].get(f"{ROOT}/{place_id}").text, "approve")
    desk.store.save_account(Account("author", Role.ADMIN, enabled=False))
    assert _post(reviewer, approve_url, {"digest": digest}).status_code == 403
    assert reviewer[0].get(f"{ROOT}/export/beijing.json").status_code == 404


def test_same_brand_branch_and_cross_city_name_isolation(desk):
    author, reviewer = desk.clients["author"], desk.clients["reviewer"]
    branch_a = "pl_sh_shangbo_dongguan"     # 上海博物馆东馆
    branch_b = "pl_sh_shangbo_renmin"       # 上海博物馆人民广场馆
    same_name_sh = "pl_sh_luxun_gongyuan"   # 鲁迅公园 (shanghai)
    same_name_qd = "pl_qd_luxun_gongyuan"   # 鲁迅公园 (qingdao)

    # Verify booking_rule on Shanghai Museum East only.
    assert _post(
        author,
        f"{ROOT}/{branch_a}/facts",
        {
            "expected_revision": "0",
            "fact_key": "booking_rule",
            "status": "satisfied",
            "hours": "Advance reservation required",
            "reason": "",
            "verified_on": TODAY,
            "review_due_on": DUE_30,
            "source_url": "https://example.com/shangbo-east",
        },
    ).status_code == 303
    url, digest = _extract_pending_form(reviewer[0].get(f"{ROOT}/{branch_a}").text, "approve")
    assert _post(reviewer, url, {"digest": digest}).status_code == 303

    # Verify same-name Lu Xun Park in Shanghai and Qingdao independently.
    assert _post(
        author,
        f"{ROOT}/{same_name_sh}/editorial",
        {"expected_revision": "1", "editorial_recommended": "1", "editorial_reason": "Shanghai branch"},
    ).status_code == 303
    url, digest = _extract_pending_form(reviewer[0].get(f"{ROOT}/{same_name_sh}").text, "approve")
    assert _post(reviewer, url, {"digest": digest}).status_code == 303

    assert _post(
        author,
        f"{ROOT}/{same_name_qd}/editorial",
        {"expected_revision": "0", "editorial_recommended": "1", "editorial_reason": "Qingdao branch"},
    ).status_code == 303
    url, digest = _extract_pending_form(reviewer[0].get(f"{ROOT}/{same_name_qd}").text, "approve")
    assert _post(reviewer, url, {"digest": digest}).status_code == 303

    _, sh_doc, _ = _export_json(desk, "shanghai")
    _, qd_doc, _ = _export_json(desk, "qingdao")
    assert branch_a in sh_doc["entries"]
    assert branch_b not in sh_doc["entries"]
    assert same_name_sh in sh_doc["entries"] and same_name_qd not in sh_doc["entries"]
    assert sh_doc["entries"][same_name_sh]["editorial_reason"] == "Shanghai branch"
    assert same_name_qd in qd_doc["entries"] and same_name_sh not in qd_doc["entries"]
    assert qd_doc["entries"][same_name_qd]["editorial_reason"] == "Qingdao branch"


def test_one_click_revoke_and_correction_ticket_linkage(desk):
    author, reviewer = desk.clients["author"], desk.clients["reviewer"]
    place_id = "pl_sh_putuomoxy"

    # First publish two verified facts on the hotel (rev 1, rev 2).
    for rev, fk in ((0, "english_front_desk"), (1, "noise_level")):
        assert _post(
            author,
            f"{ROOT}/{place_id}/facts",
            {
                "expected_revision": str(rev),
                "fact_key": fk,
                "status": "satisfied",
                "hours": "Verified note",
                "reason": "Checked",
                "verified_on": TODAY,
                "review_due_on": DUE_30,
                "source_url": "https://example.com/moxy",
            },
        ).status_code == 303
        url, digest = _extract_pending_form(reviewer[0].get(f"{ROOT}/{place_id}").text, "approve")
        assert _post(reviewer, url, {"digest": digest}).status_code == 303

    # Path A: One-click revoke on `noise_level` from place page (requires dual review!).
    revoke_sentinel = "SECRET-REVOKE-REASON-ALPHA"
    assert _post(
        author,
        f"{ROOT}/{place_id}/revoke",
        {
            "expected_revision": "2",
            "fact_key": "noise_level",
            "revoked_reason": revoke_sentinel,
        },
    ).status_code == 303
    # Self-approval refused.
    a_html = author[0].get(f"{ROOT}/{place_id}").text
    req_id = re.search(rf"{ROOT}/requests/([a-f0-9]+)/cancel", a_html).group(1)
    dig = re.search(r'name="digest" value="([a-f0-9]{64})"', a_html).group(1)
    assert _post(author, f"{ROOT}/requests/{req_id}/approve", {"digest": dig}).status_code == 403

    # Reviewer approves revocation -> rev 3; `noise_level` becomes unknown with null dates, `english_front_desk` intact.
    url, digest = _extract_pending_form(reviewer[0].get(f"{ROOT}/{place_id}").text, "approve")
    assert _post(reviewer, url, {"digest": digest}).status_code == 303
    raw3, doc3, resp3 = _export_json(desk, "shanghai")
    assert resp3.headers["x-g2c-picks-revision"] == "3"
    assert doc3["entries"][place_id]["facts"]["noise_level"] == {
        "status": "unknown",
        "verified_on": None,
        "review_due_on": None,
    }
    assert doc3["entries"][place_id]["facts"]["english_front_desk"]["status"] == "satisfied"
    assert revoke_sentinel not in raw3.decode("utf-8")

    # Path B: Create correction ticket on `/admin/picks/corrections` for `english_front_desk` -> confirm -> approve -> rev 4.
    ticket_reason = "SECRET-TICKET-REASON-BETA"
    assert _post(
        author,
        f"{ROOT}/corrections",
        {
            "place_id": place_id,
            "fact_key": "english_front_desk",
            "summary": "Guest reported night shift has no English speaker",
            "source_url": "https://example.com/report-1",
        },
    ).status_code == 303
    corr_html = author[0].get(f"{ROOT}/corrections").text
    ticket_id = re.search(r"工单 <code>([a-f0-9]{16})</code>", corr_html).group(1)
    assert _post(
        author,
        f"{ROOT}/corrections/{ticket_id}/propose-revoke",
        {"expected_revision": "3", "revoked_reason": ticket_reason},
    ).status_code == 303
    url, digest = _extract_pending_form(reviewer[0].get(f"{ROOT}/corrections").text, "approve")
    assert _post(reviewer, url, {"digest": digest}).status_code == 303

    raw4, doc4, resp4 = _export_json(desk, "shanghai")
    assert resp4.headers["x-g2c-picks-revision"] == "4"
    assert doc4["entries"][place_id]["facts"]["english_front_desk"] == {
        "status": "unknown",
        "verified_on": None,
        "review_due_on": None,
    }
    # Audit fields visible inside authenticated admin page, ZERO leakage in public export.
    raw4_text = raw4.decode("utf-8")
    for leaked in (ticket_id, ticket_reason, revoke_sentinel, "author", "reviewer", "correction_ticket_id"):
        assert leaked not in raw4_text
    admin_detail = reviewer[0].get(f"{ROOT}/{place_id}").text
    assert ticket_id in admin_detail and ticket_reason in admin_detail and "已确认撤章" in reviewer[0].get(f"{ROOT}/corrections").text

    # Dismissing an invalid ticket requires dual review (author != reviewer) and does not bump revision.
    assert _post(
        author,
        f"{ROOT}/corrections",
        {"place_id": place_id, "fact_key": "noise_level", "summary": "False report", "source_url": ""},
    ).status_code == 303
    corr_html2 = author[0].get(f"{ROOT}/corrections").text
    ticket_id2 = re.search(r"工单 <code>([a-f0-9]{16})</code>.*?False report", corr_html2, re.S).group(1)
    assert "双人复核约束：工单创建人不可自行驳回" in corr_html2
    assert _post(author, f"{ROOT}/corrections/{ticket_id2}/dismiss", {"note": "Not reproducible"}).status_code == 403
    from jt.workbench.store import AuditAction

    assert any(
        ev.actor == "author"
        and ev.result == AuditResult.DENIED
        and ev.action is AuditAction.PICKS_TICKET_DISMISS
        and ev.picks_ref is not None
        and ticket_id2 in ev.picks_ref
        for ev in desk.store.audit_events()
    )
    assert _post(reviewer, f"{ROOT}/corrections/{ticket_id2}/dismiss", {"note": "Not reproducible"}).status_code == 303
    corr_after = reviewer[0].get(f"{ROOT}/corrections").text
    assert "已驳回误报" in corr_after and "驳回人 <code>reviewer</code>" in corr_after
    _, _, resp_after = _export_json(desk, "shanghai")
    assert resp_after.headers["x-g2c-picks-revision"] == "4"


def test_shopping_and_hub_categories_cannot_be_ticketed_or_revoked(desk):
    author = desk.clients["author"]
    token = author[0].cookies.get(SESSION_COOKIE)
    csrf = author[1]
    picks_store: PicksStore = desk.app.state.picks

    for place_id in ("pl_bj_china_world_mall", "pl_bj_beijingbei"):
        with pytest.raises(PicksError, match="category_has_no_facts"):
            picks_store.create_correction_ticket(
                desk.auth, token, csrf,
                place_id=place_id, fact_key="english_front_desk", summary="Invalid category ticket",
            )
        with pytest.raises(PicksError, match="category_has_no_facts"):
            picks_store.propose_revoke_fact(
                desk.auth, token, csrf,
                place_id=place_id, expected_revision=0, fact_key="english_front_desk",
                revoked_reason="Should be rejected",
            )
        ticket_resp = _post(
            author,
            f"{ROOT}/corrections",
            {"place_id": place_id, "fact_key": "english_front_desk", "summary": "Should fail", "source_url": ""},
        )
        assert ticket_resp.status_code == 400 and "category_has_no_facts" in ticket_resp.text
        fact_resp = _post(
            author,
            f"{ROOT}/{place_id}/facts",
            {
                "expected_revision": "0",
                "fact_key": "english_front_desk",
                "status": "satisfied",
                "hours": "",
                "reason": "",
                "verified_on": TODAY,
                "review_due_on": DUE_30,
                "source_url": "",
            },
        )
        assert fact_resp.status_code == 400 and "category_has_no_facts" in fact_resp.text
        revoke_resp = _post(
            author,
            f"{ROOT}/{place_id}/revoke",
            {"expected_revision": "0", "fact_key": "english_front_desk", "revoked_reason": "Should fail"},
        )
        assert revoke_resp.status_code == 400 and "category_has_no_facts" in revoke_resp.text

    assert author[0].get(f"{ROOT}/export/beijing.json").status_code == 404


def test_fact_record_is_expiring_soon_bounds():
    valid_soon = FactRecord(status="satisfied", verified_on="2026-12-01", review_due_on="2026-12-29")
    assert valid_soon.is_expiring_soon(as_of="2026-12-22") is True
    assert valid_soon.is_expiring_soon(as_of="2026-12-21") is False
    assert valid_soon.is_expiring_soon(as_of="2026-12-30") is False

    future_verified = FactRecord(status="satisfied", verified_on="2026-12-25", review_due_on="2026-12-28")
    assert future_verified.evaluated_status(as_of="2026-12-22") == "unknown"
    assert future_verified.is_expiring_soon(as_of="2026-12-22") is False

    inverted = FactRecord(status="satisfied", verified_on="2026-12-25", review_due_on="2026-12-24")
    assert inverted.evaluated_status(as_of="2026-12-24") == "unknown"
    assert inverted.is_expiring_soon(as_of="2026-12-24") is False

    unknown_status = FactRecord(status="unknown", verified_on="2026-12-01", review_due_on="2026-12-25")
    assert unknown_status.is_expiring_soon(as_of="2026-12-22") is False


def test_protocol_matches_swift_lio_picks_overlay_rules():
    assert proto.default_review_due_on("2026-12-22") == "2027-01-21"

    # build_overlay strips internal audit metadata automatically.
    built = proto.build_overlay(
        city="beijing",
        generated_on=TODAY,
        entries={
            "pl_bj_huaerdaofu": {
                "editorial_recommended": True,
                "editorial_reason": "Quiet luxury",
                "editorial_author": "alice",
                "editorial_reviewer": "bob",
                "facts": {
                    "english_front_desk": {
                        "status": "satisfied",
                        "hours": "24h",
                        "verified_on": TODAY,
                        "review_due_on": DUE_30,
                        "source_url": "https://example.com/ok",
                        "verifier": "alice",
                        "reviewer": "bob",
                        "correction_ticket_id": "t123",
                        "revoked_reason": "old",
                    }
                },
            }
        },
    )
    decoded = proto.validate_overlay(built, city="beijing")
    assert set(decoded.keys()) == {"schema", "generated_on", "entries"}
    entry = decoded["entries"]["pl_bj_huaerdaofu"]
    assert set(entry.keys()) == {"editorial_recommended", "editorial_reason", "facts"}
    assert set(entry["facts"].keys()) == {"english_front_desk"}
    assert not {"verifier", "reviewer", "correction_ticket_id", "revoked_reason"}.intersection(
        entry["facts"]["english_front_desk"].keys()
    )

    # Wire validator rejects audit fields, unknown keys, cross-city IDs, duplicates, depth, dates, URLs, size.
    valid_obj = json.loads(built)
    mutations = [
        # Root schema / keys
        {**valid_obj, "schema": "g2c-picks-overlay.2"},
        {**valid_obj, "extra": 1},
        {k: v for k, v in valid_obj.items() if k != "generated_on"},
        # Invalid dates
        {**valid_obj, "generated_on": "2026-02-29"},
        {**valid_obj, "generated_on": "1969-12-31"},
        {**valid_obj, "generated_on": "2026-13-01"},
        # Cross-city place_id
        {**valid_obj, "entries": {"pl_sh_putuomoxy": valid_obj["entries"]["pl_bj_huaerdaofu"]}},
        # Unknown place_id / control chars / whitespace
        {**valid_obj, "entries": {"pl_nonexistent": valid_obj["entries"]["pl_bj_huaerdaofu"]}},
        {**valid_obj, "entries": {" pl_bj_huaerdaofu": valid_obj["entries"]["pl_bj_huaerdaofu"]}},
        {**valid_obj, "entries": {"pl_bj_huaerdaofu\n": valid_obj["entries"]["pl_bj_huaerdaofu"]}},
        # Audit field injected into entry
        {**valid_obj, "entries": {"pl_bj_huaerdaofu": {**valid_obj["entries"]["pl_bj_huaerdaofu"], "reviewer": "bob"}}},
        # Unknown fact key
        {
            **valid_obj,
            "entries": {
                "pl_bj_huaerdaofu": {
                    **valid_obj["entries"]["pl_bj_huaerdaofu"],
                    "facts": {"wifi_speed": {"status": "satisfied"}},
                }
            },
        },
        # Audit field injected into fact
        {
            **valid_obj,
            "entries": {
                "pl_bj_huaerdaofu": {
                    **valid_obj["entries"]["pl_bj_huaerdaofu"],
                    "facts": {"english_front_desk": {"status": "satisfied", "verifier": "alice"}},
                }
            },
        },
        # Inverted date range
        {
            **valid_obj,
            "entries": {
                "pl_bj_huaerdaofu": {
                    **valid_obj["entries"]["pl_bj_huaerdaofu"],
                    "facts": {
                        "english_front_desk": {
                            "status": "satisfied",
                            "verified_on": "2026-12-22",
                            "review_due_on": "2026-12-20",
                        }
                    },
                }
            },
        },
        # Non-HTTPS & userinfo URLs
        {
            **valid_obj,
            "entries": {
                "pl_bj_huaerdaofu": {
                    **valid_obj["entries"]["pl_bj_huaerdaofu"],
                    "facts": {
                        "english_front_desk": {"status": "satisfied", "source_url": "http://example.com/x"}
                    },
                }
            },
        },
        {
            **valid_obj,
            "entries": {
                "pl_bj_huaerdaofu": {
                    **valid_obj["entries"]["pl_bj_huaerdaofu"],
                    "facts": {
                        "english_front_desk": {"status": "satisfied", "source_url": "https://u:p@example.com/x"}
                    },
                }
            },
        },
        # Overlong text / control char / newline
        {
            **valid_obj,
            "entries": {
                "pl_bj_huaerdaofu": {
                    **valid_obj["entries"]["pl_bj_huaerdaofu"],
                    "editorial_reason": "x" * 281,
                }
            },
        },
        {
            **valid_obj,
            "entries": {
                "pl_bj_huaerdaofu": {
                    **valid_obj["entries"]["pl_bj_huaerdaofu"],
                    "editorial_reason": "line1\nline2",
                }
            },
        },
        # Boolean type strictness
        {
            **valid_obj,
            "entries": {
                "pl_bj_huaerdaofu": {
                    **valid_obj["entries"]["pl_bj_huaerdaofu"],
                    "editorial_recommended": 1,
                }
            },
        },
    ]
    for mutated in mutations:
        with pytest.raises(proto.PicksProtocolError):
            proto.validate_overlay(compact(mutated), city="beijing")

    # Duplicate keys, trailing garbage, oversized (> 1 MiB).
    dup = built.replace(b'"schema":', b'"schema":"g2c-picks-overlay.1","schema":')
    for bad_bytes in (dup, built + b" {}", b"{" + b" " * proto.MAX_OVERLAY_BYTES + b"}"):
        with pytest.raises(proto.PicksProtocolError):
            proto.validate_overlay(bad_bytes, city="beijing")


def test_offline_ed25519_signing_fd_and_cli_isolation(tmp_path):
    signer = Ed25519PrivateKey.generate()
    pub_bytes = signer.public_key().public_bytes_raw()
    other_signer = Ed25519PrivateKey.generate()

    overlay = proto.build_overlay(
        city="beijing",
        generated_on=TODAY,
        entries={
            "pl_bj_huaerdaofu": {
                "editorial_recommended": True,
                "editorial_reason": "Pilot pick",
                "facts": {
                    "english_front_desk": {
                        "status": "satisfied",
                        "verified_on": TODAY,
                        "review_due_on": DUE_30,
                    }
                },
            }
        },
    )
    key_file = tmp_path / "b105_picks_ed25519.seed"
    key_file.write_bytes(signer.private_bytes_raw())
    key_file.chmod(0o600)

    # Sign via raw FD.
    with key_file.open("rb") as fh:
        env_bytes = proto.sign_overlay_with_fd(
            fd=fh.fileno(),
            city="beijing",
            revision=1,
            overlay_bytes=overlay,
            issued_at=NOW,
            expires_at=NOW + 30 * 86400,
            expected_public_key=pub_bytes,
        )

    outer = json.loads(env_bytes)
    assert set(outer.keys()) == {"manifest", "payload", "signature"}
    assert set(outer["manifest"].keys()) == {
        "schema", "city", "revision", "min_build", "issued_at", "expires_at", "payload_sha256"
    }
    assert outer["manifest"]["schema"] == "g2c.content.picks.1"
    assert outer["manifest"]["min_build"] == 105
    assert outer["manifest"]["city"] == "beijing"
    assert outer["manifest"]["revision"] == 1
    assert outer["manifest"]["payload_sha256"] == sha256(overlay).hexdigest()
    assert b64decode(outer["payload"], validate=True) == overlay

    manifest, parsed = proto.verify_envelope(env_bytes, public_key=pub_bytes, city="beijing", now=NOW, min_revision=1)
    assert manifest == outer["manifest"]
    assert parsed["entries"]["pl_bj_huaerdaofu"]["facts"]["english_front_desk"]["status"] == "satisfied"

    # Reject wrong key, B103 key, min_build < 105, city mismatch, expired, rollback, tampered bytes.
    with pytest.raises(proto.PicksProtocolError, match="invalid_signature"):
        proto.verify_envelope(env_bytes, public_key=other_signer.public_key(), city="beijing", now=NOW)
    with pytest.raises(proto.PicksProtocolError, match="forbidden_b103_key"):
        proto.verify_envelope(env_bytes, public_key=proto.FORBIDDEN_B103_PUBLIC_KEY, city="beijing", now=NOW)
    with pytest.raises(proto.PicksProtocolError, match="city_mismatch"):
        proto.verify_envelope(env_bytes, public_key=pub_bytes, city="shanghai", now=NOW)
    with pytest.raises(proto.PicksProtocolError, match="expired_or_not_yet_valid"):
        proto.verify_envelope(env_bytes, public_key=pub_bytes, city="beijing", now=NOW - 1)
    with pytest.raises(proto.PicksProtocolError, match="expired_or_not_yet_valid"):
        proto.verify_envelope(env_bytes, public_key=pub_bytes, city="beijing", now=NOW + 30 * 86400)
    with pytest.raises(proto.PicksProtocolError, match="revision_rollback"):
        proto.verify_envelope(env_bytes, public_key=pub_bytes, city="beijing", now=NOW, min_revision=2)
    for bad_now in (True, float(NOW), str(NOW)):
        with pytest.raises(proto.PicksProtocolError, match="invalid_value"):
            proto.verify_envelope(env_bytes, public_key=pub_bytes, city="beijing", now=bad_now)
    with pytest.raises(proto.PicksProtocolError, match="invalid_min_build"):
        proto.sign_envelope(
            city="beijing",
            revision=1,
            overlay_bytes=overlay,
            private_key=signer,
            issued_at=NOW,
            expires_at=NOW + 86400,
            min_build=104,
        )

    tampered_payload = compact({**outer, "payload": b64encode(overlay + b" ").decode("ascii")}, sort_keys=True)
    with pytest.raises(proto.PicksProtocolError, match="digest_mismatch"):
        proto.verify_envelope(tampered_payload, public_key=pub_bytes, city="beijing", now=NOW)

    # Unsafe key file modes and hardlinks refused.
    key_file.chmod(0o644)
    with key_file.open("rb") as fh, pytest.raises(proto.PicksProtocolError, match="private_key_file"):
        proto.load_ed25519_private_key_from_fd(fh.fileno())
    key_file.chmod(0o600)
    extra_link = tmp_path / "hardlink"
    extra_link.hardlink_to(key_file)
    with key_file.open("rb") as fh, pytest.raises(proto.PicksProtocolError, match="private_key_file"):
        proto.load_ed25519_private_key_from_fd(fh.fileno())
    extra_link.unlink()

    # Subprocess CLI sign via FD 3 + verify.
    overlay_path = tmp_path / "overlay.json"
    overlay_path.write_bytes(overlay)
    out_path = tmp_path / "beijing.picks.json"
    fd = os.open(key_file, os.O_RDONLY)
    try:
        signed_proc = subprocess.run(
            [
                sys.executable, "-m", "jt.workbench.picks_protocol", "sign",
                "--city", "beijing",
                "--revision", "2",
                "--issued-at", str(NOW),
                "--expires-at", str(NOW + 30 * 86400),
                "--overlay", str(overlay_path),
                "--out", str(out_path),
                "--key-fd", str(fd),
            ],
            pass_fds=(fd,),
            capture_output=True,
            text=True,
            check=True,
        )
    finally:
        os.close(fd)
    summary = json.loads(signed_proc.stdout)
    assert summary["revision"] == 2 and summary["min_build"] == 105
    verify_proc = subprocess.run(
        [
            sys.executable, "-m", "jt.workbench.picks_protocol", "verify",
            "--city", "beijing",
            "--envelope", str(out_path),
            "--public-key-b64", b64encode(pub_bytes).decode("ascii"),
            "--now", str(NOW),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(verify_proc.stdout)["manifest"]["revision"] == 2


def test_reject_requires_reason_and_content_role_dual_review(desk):
    from jt.workbench.store import AuditAction

    store, auth = desk.store, desk.auth
    for username in ("editor_a", "editor_b"):
        store.save_account(Account(username, Role.CONTENT))
        tok, csrf = new_token(), new_token()
        store.save_session(token_digest(tok), Session(username, Role.CONTENT, csrf, NOW + 7200, NOW + 900))
        client = TestClient(desk.app, base_url=ORIGIN, follow_redirects=False)
        client.cookies.set(SESSION_COOKIE, tok)
        desk.clients[username] = (client, csrf)

    editor_a, editor_b = desk.clients["editor_a"], desk.clients["editor_b"]
    place_id = "pl_bj_huaerdaofu"
    assert _post(
        editor_a,
        f"{ROOT}/{place_id}/editorial",
        {"expected_revision": "0", "editorial_recommended": "1", "editorial_reason": "Editorial check"},
    ).status_code == 303

    reject_url, digest = _extract_pending_form(editor_b[0].get(f"{ROOT}/{place_id}").text, "reject")
    # Blank / whitespace rejection note refused.
    empty = _post(editor_b, reject_url, {"digest": digest, "note": "   "})
    assert empty.status_code == 400 and "resolution_note_required" in empty.text
    # Valid rejection note succeeds and is audited.
    assert _post(editor_b, reject_url, {"digest": digest, "note": "Need photo proof"}).status_code == 303
    assert any(
        ev.action is AuditAction.PICKS_REJECT
        and ev.actor == "editor_b"
        and ev.result is AuditResult.SUCCESS
        and ev.picks_reason == "Need photo proof"
        for ev in store.audit_events()
    )

    # Demoting the proposal author from CONTENT to AUDITOR blocks approval.
    assert _post(
        editor_a,
        f"{ROOT}/{place_id}/editorial",
        {"expected_revision": "0", "editorial_recommended": "1", "editorial_reason": "Second try"},
    ).status_code == 303
    approve_url, digest2 = _extract_pending_form(editor_b[0].get(f"{ROOT}/{place_id}").text, "approve")
    store.save_account(Account("editor_a", Role.AUDITOR))
    assert _post(editor_b, approve_url, {"digest": digest2}).status_code == 403
    assert editor_b[0].get(f"{ROOT}/export/beijing.json").status_code == 404

    # Restoring CONTENT allows second reviewer to approve -> rev 1.
    store.save_account(Account("editor_a", Role.CONTENT))
    assert _post(editor_b, approve_url, {"digest": digest2}).status_code == 303
    raw, doc, resp = _export_json(desk, "beijing")
    assert resp.headers["x-g2c-picks-revision"] == "1"
    assert doc["entries"][place_id]["editorial_recommended"] is True
    assert b"editor_a" not in raw and b"editor_b" not in raw
