"""The reviewed catalogue is independent of live configuration and client capabilities."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re

from fastapi.testclient import TestClient
import pytest

from jt.workbench.app import SESSION_COOKIE, ProxyEntry, create_app
from jt.workbench.auth import Auth
from jt.workbench.security import PasswordHash
from jt.workbench.server_switch_review import Decision, Receipt, ReviewInbox, State
from jt.workbench.server_switches import ENTRIES, PATH, REVIEWS
from jt.workbench.store import Account, AuditAction, MemoryStore, Role


ROOT = Path(__file__).resolve().parents[3]
ORIGIN = "https://127.0.0.1:8443"
PASSWORD = "synthetic switch review"


@pytest.fixture
def auth():
    store = MemoryStore()
    identity = PasswordHash.make(PASSWORD)
    for role in Role:
        store.save_account(Account(role.value, role, identity))
    store.save_account(Account("independent", Role.ADMIN, identity))
    store.save_account(Account("unrelated", Role.ADMIN, identity))
    return Auth(store)


def login(browser, auth, role=Role.ADMIN):
    return sign_as(browser, auth, role.value)


def test_catalogue_covers_registered_switches_and_separates_client_flags():
    server = [row for row in ENTRIES if row.source != "iOS"]
    assert len({row.key for row in ENTRIES}) == len(ENTRIES)
    assert len(server) == 271  # +2: CJ_V4_TURNS_ENABLED, CJ_LIO_ANSWER_BLOCK_V2 (#3724); +3: CJ_HK_PG_PROFILE, CJ_WORKER_DB_SESSION_REUSE, CJ_WORKER_NOTIFY_ADAPTIVE_BACKOFF (B110-1, #3653); +2: CJ_COMMERCE_TRIP_PASS_ENABLED, CJ_COMMERCE_WEB_CHECKOUT_ENABLED (B110-5); +6: CJ_COMMERCE_SOURCING_PRO_ENABLED + 5 scene:sourcing switches (B111-B); +10: CJ_LIVING_OS_ENABLED + 9 scene:living switches (B112-B); +1: CJ_LIO_DOMAIN_KB_ENABLED (#2740); +3: CJ_DASHSCOPE_REGION, CJ_DASHSCOPE_MODEL, CJ_DASHSCOPE_ANSWER_MODEL (#2969 all-Qwen switch); +1: CJ_LIO_HARNESS_KB_TOOLS (#2969 Harness-KB-1); +1: CJ_LIO_HARNESS_KB_VERIFY (#2969 Harness-KB-2); +1: CJ_LIO_HARNESS_TIERED_QWEN (#2969 Harness-KB-3); +4: CJ_CALL_LIO_ENABLED, CJ_VOICE_WALLET_ENABLED, CJ_VOICE_DAILY_BUDGET_USD, CJ_CALL_LIO_REALTIME_MODEL (#3651/#3653 Wave 4 HK Call Lio host wiring)
    assert all(row.purpose and row.default and row.dependencies and row.impact
               and row.route and row.verify and row.rollback for row in ENTRIES)
    for row in server:
        path, line = row.reference.rsplit(":", 1)
        assert 1 <= int(line) <= len((ROOT / path).read_text().splitlines()), row.key

    from deploy.hk import configuration
    from deploy.hk.hot_switches import HOT, KNOWN, STRUCTURAL
    keys = {row.key for row in server}
    by_key = {row.key: row for row in server}
    assert not (KNOWN | STRUCTURAL) - keys
    assert not (configuration.LIO_SWITCHES | configuration.PERF_SWITCHES_API | configuration.PERF_SWITCHES_WORKER) - keys
    assert not (configuration.PUBLIC_LAUNCH_GUARD_API | configuration.PUBLIC_LAUNCH_GUARD_WORKER) - keys
    assert {row.key for row in server if row.route == "条件热更或重建"} == KNOWN
    assert all(by_key[key].route != "条件热更或重建" for key in STRUCTURAL)
    guard_model = {"CJ_GUARD_MODEL_RATE", "CJ_GUARD_MODEL_BURST",
                   "CJ_GUARD_MODEL_FAILURES", "CJ_GUARD_MODEL_OPEN_SECONDS"}
    assert guard_model <= configuration.PERF_SWITCHES_WORKER
    assert guard_model <= HOT["worker"] and not (guard_model & HOT["api"])
    assert all(by_key[key].environment == "HK Beta" and by_key[key].route == "条件热更或重建" for key in guard_model)

    def leaves(value, prefix):
        for key, child in value.items():
            if isinstance(child, dict):
                yield from leaves(child, prefix + key + ".")
            elif isinstance(child, bool):
                yield prefix + key

    scenes = json.loads((ROOT / "backend/cj_api/scene_packs/switches.json").read_text())
    assert {key for key in keys if key.startswith("scene:")} == set(leaves(scenes, "scene:"))
    manifest = json.loads((ROOT / "tooling/release/app_flags.json").read_text())
    flags = [row for row in ENTRIES if row.source == "iOS" and row.key != "G2CDemoBeta"]
    assert len(ENTRIES) - len(server) == 92
    assert [(row.key, row.impact) for row in flags] == [(f["setting"], f["plist"]) for f in manifest["flags"]]
    assert Counter(row.route for row in flags) == {"可远程调节": 21, "仅紧急关闭": 18, "必须随包": 52}
    assert all(row.scope for row in flags)


def test_only_admin_can_access_catalogue(auth):
    with TestClient(create_app(auth), base_url=ORIGIN) as browser:
        assert browser.get(PATH).status_code == 401
        for role in (Role.OPERATOR, Role.REVIEWER):
            login(browser, auth, role)
            assert PATH not in browser.get("/").text
            assert browser.get(PATH, params={"q": "model"}).status_code == 403
        login(browser, auth)
        assert PATH in browser.get("/").text
        response = browser.get(PATH, headers={"Origin": "https://example.test"})
        assert response.status_code == 200
        assert "access-control-allow-origin" not in response.headers
        assert response.headers["cache-control"] == "no-store"
        assert "271" in response.text and "92" in response.text
        assert browser.post(PATH).status_code == 405
        assert [event.actor for event in auth.store.audit_events() if event.action == AuditAction.VIEW][-1] == "admin"


def test_filters_and_details_show_no_runtime_values(auth, monkeypatch):
    monkeypatch.setenv("CJ_LIO_HARNESS_SUBJECTS_JSON", "private-test-marker")
    with TestClient(create_app(auth), base_url=ORIGIN) as browser:
        login(browser, auth)
        response = browser.get(PATH, params={"q": "cj_lio_harness_subjects_json", "environment": "依宿主",
                                             "source": "服务端", "module": "模型与工具", "status": "未知"})
        assert "新版协调链试点范围" in response.text and "尚未接入" in response.text
        assert "private-test-marker" not in response.text
        assert "条件热更或重建" in response.text and "回退方式" in response.text
        ios = browser.get(PATH, params={"source": "iOS", "q": "G2CRDMetroTilesEnabled"})
        assert "G2C_RD_METRO_TILES_ENABLED" in ios.text and "可远程调节" in ios.text
        assert "Metro 地铁城市贴图" in browser.get(PATH, params={"q": "贴图"}).text
        assert "没有匹配" in browser.get(PATH, params={"status": "已开启"}).text
        assert "<img src=x>" not in browser.get(PATH, params={"q": "<img src=x>"}).text
        assert browser.get(PATH + "?q=a&q=b").status_code == 400
        assert browser.get(PATH + "?page=0").status_code == 400
        assert browser.get(PATH + "?status=invalid").status_code == 400
        assert browser.get(PATH + "?source=iOS&key=CJ_LIO_TRACE").status_code == 404
        keys = []
        for number in range(1, 32):
            response = browser.get(PATH, params={"page": number})
            keys.extend(re.findall(r'class="switch-row" href="[^"]*?key=([^"#]+)', response.text))
        assert len(set(keys)) == len(ENTRIES)


REVIEW_KEY = "CJ_LIO_NO_TRAILING_QUESTION"
ACTORS = ("admin", "independent")


def sign_as(browser, auth, username):
    token = auth.login(username, PASSWORD)
    browser.cookies.set(SESSION_COOKIE, token)
    return auth.require_session(token).csrf


def decision_form(request, csrf, action="approve"):
    return {"key": request.before.key, "request_id": str(request.identifier), "revision": str(request.before.revision),
            "action": action, "csrf": csrf}


@pytest.fixture
def review(auth):
    clock = [1_800_000_000]
    auth.clock = lambda: clock[0]
    inbox = ReviewInbox(lambda actor, key: actor == "admin" and key == REVIEW_KEY)
    inbox.record(Receipt(REVIEW_KEY, "HK Beta", 1, clock[0], clock[0] + 3600, State.OFF))
    with TestClient(create_app(auth, switch_reviews=inbox, content_actors=ACTORS), base_url=ORIGIN,
                    headers={"Origin": ORIGIN}, follow_redirects=False) as browser:
        fields = {"key": REVIEW_KEY, "environment": "HK Beta", "revision": "1", "reason": "trial",
                  "target": "已开启", "csrf": login(browser, auth)}
        yield inbox, clock, browser, fields


def preview(browser, fields):
    result = browser.post(PATH + "/preview", data=fields)
    assert result.status_code == 200
    assert "已关闭 → 已开启" in result.text and "本地合成演练" in result.text
    identifier = re.search(r'name="preview" value="([0-9a-f-]+)"', result.text)[1]
    return {"preview": identifier, "csrf": fields["csrf"]}


def test_receipt_states_are_scoped_and_expire(review):
    inbox, clock, browser, fields = review
    params = {"key": REVIEW_KEY}
    assert "实际生效 · 已关闭" in browser.get(PATH, params=params).text
    assert "共 1 项" in browser.get(PATH, params={"status": "已关闭"}).text
    clock[0] += 3600
    expired = browser.get(PATH, params=params).text
    assert "实际生效 · 未知" in expired and "已过期" in expired and "/preview" not in expired
    assert browser.post(PATH + "/preview", data=fields).status_code == 409
    with pytest.raises(ValueError):
        Receipt(REVIEW_KEY, "Production", 2, clock[0], clock[0] + 50, State.ON)
    with pytest.raises(ValueError):
        Receipt(REVIEW_KEY, "HK Beta", 2, clock[0], clock[0] + 50, "raw content")
    inbox.record(Receipt(REVIEW_KEY, "HK Beta", 2, clock[0] + 1, clock[0] + 50, State.PARTIAL))
    assert "回执时间异常" in browser.get(PATH, params=params).text
    clock[0] += 2
    assert "实际生效 · 部分生效" in browser.get(PATH, params=params).text
    with pytest.raises(ValueError):
        inbox.record(Receipt(REVIEW_KEY, "HK Beta", 1, clock[0], clock[0] + 100, State.ON))


def test_manual_request_and_approval_do_not_change_effective_state(auth, review):
    inbox, clock, browser, fields = review
    confirm = preview(browser, fields)
    assert not inbox.history()
    response = browser.post(PATH + "/requests", data=confirm)
    assert response.status_code == 303
    assert browser.post(PATH + "/requests", data=confirm).status_code == 409
    page = browser.get(response.headers["location"]).text
    assert "待人工核准" in page and "实际生效 · 已关闭" in page
    assert browser.post(PATH + "/preview", data=fields).status_code == 409
    request, = inbox.history()
    assert request.actor == "admin" and request.before.key == REVIEW_KEY and request.before.revision == 1
    assert request.reason == "核准范围内试验" and request.target == State.ON
    assert len([e for e in auth.store.audit_events() if e.action is AuditAction.DECIDE]) == 1
    with TestClient(browser.app, base_url=ORIGIN, headers={"Origin": ORIGIN}, follow_redirects=False) as other:
        reviewer_csrf = sign_as(other, auth, ACTORS[1])
        result = other.post(REVIEWS, data=decision_form(request, reviewer_csrf))
        assert result.status_code == 303
        assert "实际生效 · 已关闭" in other.get(REVIEWS).text
    page = browser.get(response.headers["location"]).text
    assert "已获人工核准" in page and "实际生效 · 已关闭" in page
    clock[0] += 20
    inbox.record(Receipt(REVIEW_KEY, "HK Beta", 2, clock[0], clock[0] + 60, State.ON))
    assert "实际生效 · 已开启" in browser.get(response.headers["location"]).text


def test_forms_fail_closed_and_stale_preview_is_rejected(auth, review):
    inbox, clock, browser, fields = review
    for change, expected in [
        ({"key": "CJ_MODEL_PROVIDER"}, 403), ({"environment": "Production"}, 403),
        ({"csrf": "bad"}, 403), ({"extra": "not allowed"}, 400),
        ({"reason": "arbitrary"}, 400), ({"target": "custom"}, 400),
    ]:
        assert browser.post(PATH + "/preview", data=fields | change).status_code == expected
    assert browser.post(PATH + "/preview", data=fields, headers={"Origin": "https://example.test"}).status_code == 403
    confirm = preview(browser, fields)
    assert browser.post(PATH + "/requests", data=confirm | {"csrf": "bad"}).status_code == 403
    assert browser.post(PATH + "/requests", data=confirm | {"target": "on"}).status_code == 400
    assert browser.post(PATH + "/requests", data=confirm, headers={"Origin": "https://example.test"}).status_code == 403
    clock[0] += 300
    assert browser.post(PATH + "/requests", data=confirm).status_code == 409
    confirm = preview(browser, fields)
    inbox.record(Receipt(REVIEW_KEY, "HK Beta", 2, clock[0], clock[0] + 90, State.ON))
    assert browser.post(PATH + "/requests", data=confirm).status_code == 409
    for role in (Role.REVIEWER, Role.OPERATOR):
        csrf = login(browser, auth, role)
        assert browser.post(PATH + "/preview", data=fields | {"csrf": csrf}).status_code == 403
        assert browser.post(PATH + "/requests", data=confirm | {"csrf": csrf}).status_code == 403
    assert not inbox.history()


def test_review_is_explicit_and_never_available_through_production_proxy(auth):
    with TestClient(create_app(auth), base_url=ORIGIN) as browser:
        login(browser, auth)
        for suffix in ("preview", "requests", "reviews"):
            assert browser.post(PATH + "/" + suffix).status_code == 404
    with pytest.raises(ValueError, match="local in-memory"):
        create_app(auth, proxy=ProxyEntry("demo.invalid", lambda: None), switch_reviews=ReviewInbox(lambda actor, key: False))


def test_grant_revocation_and_review_conflicts(auth):
    grants = {("admin", REVIEW_KEY)}
    inbox = ReviewInbox(lambda actor, key: (actor, key) in grants)
    now = auth.clock()
    inbox.record(Receipt(REVIEW_KEY, "HK Beta", 8, now, now + 600, State.OFF))
    with TestClient(create_app(auth, switch_reviews=inbox, content_actors=ACTORS), base_url=ORIGIN,
                    headers={"Origin": ORIGIN}, follow_redirects=False) as browser:
        fields = {"key": REVIEW_KEY, "environment": "HK Beta", "revision": "8", "reason": "trial",
                  "target": State.ON, "csrf": login(browser, auth)}
        confirm = preview(browser, fields)
        grants.clear()
        assert browser.post(PATH + "/requests", data=confirm).status_code == 403
        assert not inbox.history()
        grants.add(("admin", REVIEW_KEY))
        confirm = preview(browser, fields)
        assert browser.post(PATH + "/requests", data=confirm).status_code == 303
        request, = inbox.history()
        with TestClient(browser.app, base_url=ORIGIN, headers={"Origin": ORIGIN}, follow_redirects=False) as other:
            csrf = sign_as(other, auth, ACTORS[1])
            grants.clear()
            assert other.post(REVIEWS, data=decision_form(request, csrf)).status_code == 409
            grants.add(("admin", REVIEW_KEY))
            inbox.record(Receipt(REVIEW_KEY, "HK Beta", 9, now + 1, now + 600, State.PARTIAL))
            auth.clock = lambda: now + 2
            assert other.post(REVIEWS, data=decision_form(request, csrf)).status_code == 409
        assert browser.post(REVIEWS, data=decision_form(request, fields["csrf"], "cancel")).status_code == 303
        assert inbox.history()[-1].decision is Decision.CANCELLED


def test_other_session_and_failed_audit_cannot_consume_application(auth, review, monkeypatch):
    inbox, _, browser, fields = review
    confirm = preview(browser, fields)
    with TestClient(browser.app, base_url=ORIGIN, headers={"Origin": ORIGIN}) as other:
        assert other.post(PATH + "/requests", data=confirm | {"csrf": login(other, auth)}).status_code == 409

    def fail_audit(event):
        raise RuntimeError("test audit failed")

    with monkeypatch.context() as context:
        context.setattr(auth.store, "append_audit", fail_audit)
        with pytest.raises(RuntimeError, match="test audit failed"):
            browser.post(PATH + "/requests", data=confirm)
        assert not inbox.history()
    assert browser.post(PATH + "/requests", data=confirm).status_code == 303


@pytest.fixture
def pending(review, auth):
    inbox, _, editor, fields = review
    assert editor.post(PATH + "/requests", data=preview(editor, fields)).status_code == 303
    item, = inbox.history()
    with TestClient(editor.app, base_url=ORIGIN, headers={"Origin": ORIGIN}, follow_redirects=False) as reviewer:
        csrf = sign_as(reviewer, auth, ACTORS[1])
        yield reviewer, decision_form(item, csrf), decision_form(item, fields["csrf"], "cancel")


def test_approval_is_independent_and_origin_bound(review, pending, auth):
    inbox, _, editor, fields = review
    reviewer, approve, cancel = pending
    assert 'value="approve"' not in editor.get(REVIEWS).text
    assert 'value="cancel"' not in reviewer.get(REVIEWS).text
    assert editor.post(REVIEWS, data=cancel | {"action": "approve"}).status_code == 403
    assert editor.post(REVIEWS, data=cancel | {"action": "reject"}).status_code == 403
    assert reviewer.post(REVIEWS, data=approve | {"action": "cancel"}).status_code == 403
    assert reviewer.post(REVIEWS, data=approve, headers={"Origin": "https://unrelated.invalid"}).status_code == 403
    for override, code in [
        ({"csrf": "invalid"}, 403), ({"key": "CJ_LIO_ARRIVAL_BUTTON"}, 409),
        ({"revision": "2"}, 409), ({"request_id": "not-an-application"}, 409),
        ({"action": "execute"}, 400), ({"actor": "review"}, 400),
    ]:
        assert reviewer.post(REVIEWS, data=approve | override).status_code == code
    with TestClient(editor.app, base_url=ORIGIN, headers={"Origin": ORIGIN}) as other:
        for user in ("unrelated", "operator", "reviewer"):
            csrf = sign_as(other, auth, user)
            assert other.get(REVIEWS).status_code == 403
            assert other.post(REVIEWS, data=approve | {"csrf": csrf}).status_code == 403
            assert REVIEWS not in other.get(PATH).text
    assert len(inbox.history()) == 1
    assert reviewer.post(REVIEWS, data=approve | {"action": "reject"}).status_code == 303
    assert reviewer.post(REVIEWS, data=approve).status_code == 409
    assert editor.post(REVIEWS, data=cancel).status_code == 409
    result = inbox.history()[-1]
    assert result.decision == Decision.REJECTED and result.decided_by == ACTORS[1]
    assert result.identifier.hex in editor.get("/admin/audit").text
    # An older tab cannot act on a replacement request for the same key and baseline.
    assert editor.post(PATH + "/requests", data=preview(editor, fields)).status_code == 303
    assert reviewer.post(REVIEWS, data=approve).status_code == 409
    assert inbox.history()[-1].decision == Decision.PENDING


def test_revoked_accounts_and_expired_evidence_cannot_approve(auth, review, pending):
    inbox, clock, editor, _ = review
    reviewer, approve, cancel = pending
    for user in ACTORS:
        account = auth.store.account(user)
        auth.store.save_account(Account(user, Role.OPERATOR, account.password))
        expected = 403 if user == ACTORS[1] else 409
        assert reviewer.post(REVIEWS, data=approve).status_code == expected
        auth.store.save_account(account)
    clock[0] += 3600
    queue = reviewer.get(REVIEWS).text
    assert "原授权或回执已失效" in queue and 'value="approve"' not in queue
    assert reviewer.post(REVIEWS, data=approve).status_code == 409
    assert editor.post(REVIEWS, data=cancel).status_code == 303
    assert inbox.history()[-1].decision == Decision.CANCELLED
    assert inbox.history()[-1].decided_by == ACTORS[0]
    assert reviewer.post(REVIEWS, data=approve).status_code == 409


def test_audit_failure_and_racing_decisions(auth, review, pending, monkeypatch):
    inbox, _, editor, _ = review
    reviewer, approve, cancel = pending

    def fail(event):
        raise RuntimeError("audit offline")

    with monkeypatch.context() as context:
        context.setattr(auth.store, "append_audit", fail)
        with pytest.raises(RuntimeError, match="audit offline"):
            reviewer.post(REVIEWS, data=approve)
    assert len(inbox.history()) == 1
    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(reviewer.post, REVIEWS, data=approve),
                    pool.submit(editor.post, REVIEWS, data=cancel)]
        assert sorted(task.result().status_code for task in attempts) == [303, 409]
    submitted, final = inbox.history()
    assert submitted.identifier == final.identifier
    assert final.decision in (Decision.APPROVED, Decision.CANCELLED)
    assert reviewer.post(REVIEWS, data=approve).status_code == 409
    assert editor.post(REVIEWS, data=cancel).status_code == 409
    assert len(inbox.history()) == 2
