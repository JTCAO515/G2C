"""No network or real sessions. One ephemeral key and one local observer per test series."""
from base64 import b64decode, b64encode
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from types import SimpleNamespace

from cj_strict_json import compact
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from fastapi.testclient import TestClient
from PIL import Image
import pytest

from jt.workbench.auth import Auth, AccessDenied, AuthenticationRequired
from jt.workbench.content_release import (
    Conflict, ContentError, ContentRelease, beijing_tile, build_payload, create_public_app,
)
from jt.workbench.content_release_protocol import RESOURCES, beijing_hotels, check_png, validate
from jt.workbench.security import new_token, token_digest
from jt.workbench.store import Account, MemoryStore, Role, Session


NOW = 1797825600
PATH = "/v1/app-content/beijing.json"
IDS = beijing_hotels()
PNG = beijing_tile()
SECOND = (RESOURCES / "LioAssets.xcassets/MetroTile-beijing.imageset/tile@3x.png").read_bytes()


def payload(revision=1, *, png=PNG, title="合成酒店说明", rollout=5000, order=IDS, validity=3600):
    hotel = dict(id="pl_bj_haidianyalexuan", intro_short_zh=title, intro_short_en="Synthetic hotel introduction",
                 source="curated-bj-01", verified_at=NOW - 10, valid_until=NOW + validity)
    return build_payload(revision=revision, issued_at=NOW, expires_at=NOW + 7200, rollout_bps=rollout,
                         hotels=[hotel], stay_order=list(order), png=png)


@pytest.fixture
def local():
    clock = SimpleNamespace(now=NOW)
    auth = Auth(MemoryStore(), clock=lambda: clock.now, monotonic=lambda: NOW)
    users = {}
    for user, role in (("author", Role.ADMIN), ("review", Role.ADMIN), ("publisher", Role.ADMIN),
                       ("reader", Role.ADMIN), ("operator", Role.OPERATOR), ("staff", Role.REVIEWER)):
        auth.store.save_account(Account(user, role))
        token, csrf = new_token(), new_token()
        auth.store.save_session(token_digest(token), Session(user, role, csrf, NOW + 3600, NOW + 900))
        users[user] = token, csrf
    grants = {"author": {"draft"}, "review": {"approve"}, "publisher": {"publish", "withdraw"}}
    observer = Ed25519PrivateKey.generate()
    service = ContentRelease(auth, allowed=lambda user, action: action in grants.get(user, ()),
                             observer_key=observer.public_key())
    with TestClient(create_public_app(service), follow_redirects=False) as http:
        yield SimpleNamespace(clock=clock, auth=auth, service=service, grants=grants, observer=observer,
                              http=http, **users)


def draft(t, n=1, **kwargs):
    return t.service.draft(*t.author, expected_revision=n-1, payload=payload(n, **kwargs), png=kwargs.get("png", PNG))


def decide(action, user, row):
    return action(*user, row["request_id"], digest=row["digest"])


def publish(t, row):
    t.service.preview(t.review[0], row["request_id"])
    approved = decide(t.service.approve, t.review, row)
    assert approved["state"] == "approved"
    return decide(t.service.publish, t.publisher, approved)


def read(t):
    response = t.http.get(PATH)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    outer = response.json()
    assert outer.keys() == {"payload", "signature"} and len(response.content) <= 65536
    raw, signature = [b64decode(outer[k], validate=True) for k in ("payload", "signature")]
    assert b64encode(raw).decode() == outer["payload"] and len(signature) == 64
    key = Ed25519PublicKey.from_public_bytes(t.service.public_key)
    key.verify(signature, raw)
    with pytest.raises(InvalidSignature):
        key.verify(signature, raw+b" ")
    data = json.loads(raw)
    if data["metro_tile"]:
        image = t.http.get(asset(data))
        assert image.headers["content-type"] == "image/png"
        assert len(image.content) == data["metro_tile"]["bytes"]
        assert sha256(image.content).hexdigest() == data["metro_tile"]["sha256"]
    return data


def asset(data):
    return "/v1/app-content/assets/" + data["metro_tile"]["sha256"] + ".png"


def test_same_build_atomic_update_and_rollback(local):
    t = local
    assert set(t.service.catalog(t.reader[0])["hotel_ids"]) == {
        "pl_bj_haidianyalexuan", "pl_bj_huaerdaofu", "pl_bj_shoudujichangwanfeng",
        "pl_bj_intercontinental_sanlitun", "pl_bj_mandarin_oriental_wfj", "pl_bj_peninsula_beijing"}
    assert t.http.get(PATH).status_code == 404
    a = publish(t, draft(t, rollout=10000))
    assert a["device"] == "unknown" and a["available"] and read(t) == a["payload"]
    b = draft(t, 2, png=SECOND, title="另一组已核说明", order=IDS[::-1])
    assert b["before"] == read(t) and t.http.get(asset(b["payload"])).status_code == 404
    b["payload"]["city"] = "elsewhere"
    b = publish(t, b)
    assert read(t) == b["payload"] and b["payload"]["city"] == "beijing"
    assert t.http.get(asset(a["payload"])).status_code == 404
    assert t.service.status(t.reader[0], a["request_id"])["available"] is False
    t.clock.now += 15
    c = t.service.rollback(*t.author, expected_revision=2, target_revision=1)
    assert c["revision"] == 3 and c["rollback_of"] == 1 and read(t)["revision"] == 2
    c = publish(t, c)
    assert read(t) == dict(a["payload"], revision=3, issued_at=NOW+15, rollout_bps=5000)
    with pytest.raises(Conflict):
        decide(t.service.publish, t.publisher, c)
    assert len(t.service.history(t.author[0])) == 3
    audit = repr(t.auth.store.audit_events())
    assert "content_preview" in audit and "content_publish" in audit and c["digest"] in audit
    assert t.author[0] not in audit and "合成酒店说明" not in audit and t.author[1] not in audit


@pytest.mark.parametrize("path", ["/docs", "/openapi.json", "/v1/app-content/shanghai.json",
                                   PATH+"/", PATH+"?key=anything", PATH.replace("b", "%62"),
                                   "/v1/app-content/assets/a.png", "/v1/app-content/%2e%2e/config.json"])
def test_public_paths(local, path):
    publish(local, draft(local))
    assert local.http.get(path).status_code == 404
    assert local.http.post(PATH, json={"phase": "applied"}).status_code == 405


def test_access_roles_csrf_and_recheck(local):
    t = local
    with pytest.raises(AuthenticationRequired):
        t.service.catalog("")
    for token, _ in (t.staff, t.operator):
        with pytest.raises(AccessDenied):
            t.service.catalog(token)
    for user in (t.reader, t.operator, (t.author[0], None), (t.author[0], t.review[1])):
        with pytest.raises(AccessDenied):
            t.service.draft(*user, expected_revision=0, payload=payload(), png=PNG)
    with pytest.raises(AccessDenied):
        ContentRelease(t.auth).draft(*t.author, expected_revision=0, payload=payload(), png=PNG)
    row = draft(t)
    t.grants["author"].add("approve")
    with pytest.raises(AccessDenied):
        decide(t.service.approve, t.author, row)
    with pytest.raises(Conflict):
        t.service.approve(*t.review, row["request_id"], digest="0"*64)
    with pytest.raises(Conflict):
        decide(t.service.publish, t.publisher, row)
    decide(t.service.approve, t.review, row)
    t.grants["review"].add("publish")
    with pytest.raises(AccessDenied):
        decide(t.service.publish, t.review, row)
    t.grants["review"].remove("approve")
    with pytest.raises(AccessDenied):
        decide(t.service.publish, t.publisher, row)
    t.grants["review"].add("approve")
    t.auth.store.save_account(replace(t.auth.store.account("author"), enabled=False))
    with pytest.raises(AccessDenied):
        decide(t.service.publish, t.publisher, row)
    t.auth.store.revoke_session(token_digest(t.publisher[0]))
    with pytest.raises(AuthenticationRequired):
        decide(t.service.publish, t.publisher, row)
    assert t.http.get(PATH).status_code == 404


def test_expiry_and_cancel(local):
    t = local
    row = draft(t)
    decide(t.service.cancel, t.author, row)
    with pytest.raises(Conflict):
        decide(t.service.approve, t.review, row)
    row = draft(t)
    decide(t.service.approve, t.review, row)
    t.clock.now += 900
    with pytest.raises(Conflict, match="review_expired"):
        decide(t.service.publish, t.publisher, row)
    t.clock.now -= 1
    with pytest.raises(Conflict, match="clock_regressed"):
        t.service.status(t.reader[0], row["request_id"])


def test_concurrent_approvals_one_publication(local):
    t = local
    rows = [draft(t, title=label) for label in ["甲", "乙"]]
    for row in rows:
        decide(t.service.approve, t.review, row)

    def attempt(row):
        try:
            decide(t.service.publish, t.publisher, row)
        except Conflict:
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        successes = list(pool.map(attempt, rows))
    assert successes.count(True) == 1
    assert read(t) == rows[successes.index(True)]["payload"]
    assert sum(r["available"] for r in t.service.history(t.reader[0])) == 1
    with pytest.raises(Conflict):
        draft(t)


def test_audit_failure_leaves_current_release(local, monkeypatch):
    t = local
    first = publish(t, draft(t))
    row = draft(t, 2)
    decide(t.service.approve, t.review, row)

    def unavailable(event):
        raise OSError("synthetic")

    monkeypatch.setattr(t.auth.store, "append_audit", unavailable)
    with pytest.raises(OSError):
        decide(t.service.publish, t.publisher, row)
    assert read(t) == first["payload"]
    assert t.service.status(t.author[0], row["request_id"])["state"] == "approved"


def test_withdraw_and_expired_source_cannot_be_restored(local):
    t = local
    first = publish(t, draft(t))
    pending = draft(t, 2)
    decide(t.service.approve, t.review, pending)
    decide(t.service.withdraw, t.publisher, first)
    assert t.http.get(PATH).status_code == t.http.get(asset(first["payload"])).status_code == 404
    with pytest.raises(Conflict):
        decide(t.service.publish, t.publisher, pending)
    publish(t, draft(t, 2, png=SECOND, validity=30))
    with pytest.raises(Conflict, match="withdrawn"):
        t.service.rollback(*t.author, expected_revision=2, target_revision=1)
    publish(t, draft(t, 3))
    t.clock.now += 31
    with pytest.raises(ContentError, match="hotel_time"):
        t.service.rollback(*t.author, expected_revision=3, target_revision=2)
    publish(t, t.service.rollback(*t.author, expected_revision=3, target_revision=0))
    data = read(t)
    assert data["revision"] == 4 and data["metro_tile"] is None and data["hotels"] == data["stay_order"] == []
    t.clock.now += 86400
    assert t.http.get(PATH).status_code == 404


def test_rollback_cannot_widen_previous_review(local):
    t = local
    publish(t, draft(t))
    publish(t, draft(t, 2, rollout=9000))
    with pytest.raises(Conflict, match="wider_audience"):
        t.service.rollback(*t.author, expected_revision=2, target_revision=1)


def test_observation_is_separate_bound_fresh_and_ordered(local):
    t = local
    row = publish(t, draft(t))
    rid = row["request_id"]

    def stage():
        return t.service.status(t.author[0], rid)["device"]

    def report(phase, *, key=t.observer, digest=row["digest"], at=NOW):
        raw = compact(["g2c.content.observation.1", rid, digest, phase, at])
        t.service.observe(rid, phase=phase, signature=key.sign(raw), at=at)

    assert stage() == "unknown"
    with pytest.raises(Conflict):
        report("applied")
    with pytest.raises(AccessDenied):
        report("synced", key=Ed25519PrivateKey.generate())
    with pytest.raises(AccessDenied):
        report("synced", digest="a"*64)
    with pytest.raises(Conflict):
        report("synced", at=NOW+1)
    report("synced")
    assert stage() == "synced"
    report("applied")
    assert stage() == "applied"
    with pytest.raises(Conflict):
        report("synced")
    t.clock.now += 300
    assert stage() == "unknown"
    publish(t, draft(t, 2))
    with pytest.raises(Conflict):
        report("applied", at=t.clock.now)


@pytest.mark.parametrize("field,value", [
    ("schema", "g2c.content.2"), ("city", "shanghai"), ("environment", "hk"), ("channel", "public"),
    ("min_build", 102), ("max_build", 104), ("max_build", 103.0), ("capabilities", ["stay_order"]),
    ("issued_at", True), ("revision", True), ("revision", 0), ("revision", 2147483648),
    ("issued_at", NOW+1), ("expires_at", NOW), ("expires_at", NOW+30*86400+1),
    ("rollout_bps", False), ("rollout_bps", 0), ("rollout_bps", 10001), ("rollout_bps", 1.0),
    ("stay_order", [IDS[0]]), ("stay_order", [IDS[0]]*3), ("stay_order", ["foreign", *IDS[1:]]),
    ("url", "https://invalid.example"), ("key", "command"), ("metro_tile", None),
])
def test_target_and_shape(field, value):
    obj = json.loads(payload())
    obj[field] = value
    with pytest.raises(ContentError):
        validate(compact(obj), PNG, IDS, NOW)


@pytest.mark.parametrize("field,value", [
    ("verified_at", 0), ("verified_at", NOW+1), ("valid_until", NOW), ("valid_until", NOW+7201),
    ("price", 1), ("id", "pl_other_city"), ("source", "https://example.org"), ("source", "A"),
    ("intro_short_en", " "), ("intro_short_en", "a"*281), ("intro_short_zh", "中文\x00"),
    ("intro_short_en", "https://example.org"), ("intro_short_en", "file:/etc"),
    ("intro_short_en", "<script>"), ("intro_short_en", "a\u202eb"), ("intro_short_en", "www.example.org"),
])
def test_hotel_contract(field, value):
    obj = json.loads(payload())
    obj["hotels"][0][field] = value
    with pytest.raises(ContentError):
        validate(compact(obj), PNG, IDS, NOW)


def test_strict_bytes_and_assets():
    raw = payload()
    obj = json.loads(raw)
    obj["hotels"] *= 2
    for bad in (raw + b"x", b" "*65537, raw.replace(b'"id":', b'"id":"x","id":'),
                raw.replace(b'"revision":', b'"revision":1,"revision":'), compact(obj), b"\xff"):
        with pytest.raises(ContentError):
            validate(bad, PNG, IDS, NOW)
    for bad_png in (None, SECOND, b"", b"x"*2097153, PNG[:-1], PNG+PNG, PNG[:65]+b'x'+PNG[66:]):
        with pytest.raises(ContentError):
            validate(raw, bad_png, IDS, NOW)
    oversized = BytesIO()
    Image.new("RGB", (2049, 1)).save(oversized, format="PNG")
    with pytest.raises(ContentError):
        check_png(oversized.getvalue())
    assert validate(payload(title="京"*280), PNG, IDS, NOW)["revision"] == 1


def test_actual_login_and_preview_only_before_publish():
    auth = Auth(MemoryStore())
    password = "synthetic content-only fixture"
    auth.bootstrap_admin("preview", password)
    token = auth.login("preview", password)
    session = auth.require_session(token)
    t = ContentRelease(auth, allowed=lambda user, action: user == "preview" and action == "draft")
    now = int(auth.clock())
    raw = build_payload(revision=1, issued_at=now, expires_at=now+1000, rollout_bps=1,
                        hotels=[], stay_order=[], png=PNG)
    row = t.draft(token, session.csrf, expected_revision=0, payload=raw, png=PNG)
    assert row["changes"] == ["metro_tile"]
    assert t.preview_tile(token, row["request_id"]) == PNG
    assert t.resource(asset(row["payload"])) is None
    auth.logout(token, session.csrf)
    with pytest.raises(AuthenticationRequired):
        t.preview_tile(token, row["request_id"])
    with pytest.raises(AuthenticationRequired):
        t.approve(token, session.csrf, "nonexistent", digest=row["digest"])


def test_clock_regression_pauses_static_serving(local):
    t = local
    publish(t, draft(t))
    t.clock.now -= 1
    assert t.http.get(PATH).status_code == 503
    t.clock.now = NOW + 7200
    assert t.http.get(PATH).status_code == 404


def test_manifest_limit_and_stale_facts_at_publish(local):
    row = draft(local, validity=2)
    decide(local.service.approve, local.review, row)
    local.clock.now += 2
    with pytest.raises(Conflict, match="content_expired"):
        decide(local.service.publish, local.publisher, row)
    with pytest.raises(ContentError, match="envelope_size"):
        validate(payload() + b" "*50000, PNG, IDS, NOW)
    assert local.service.resource(PATH) is None


def test_earliest_hotel_deadline_stops_feed_and_observations(local):
    t = local
    row = publish(t, draft(t, validity=2))
    rid = row["request_id"]
    image = asset(row["payload"])

    def report(phase):
        raw = compact(["g2c.content.observation.1", rid, row["digest"], phase, t.clock.now])
        t.service.observe(rid, phase=phase, signature=t.observer.sign(raw), at=t.clock.now)

    t.clock.now = NOW + 1
    assert read(t) == row["payload"] and t.http.get(image).status_code == 200
    report("synced")
    assert t.service.status(t.author[0], rid)["device"] == "synced"
    for second in (2, 3):
        t.clock.now = NOW + second
        assert t.http.get(PATH).status_code == t.http.get(image).status_code == 404
        with pytest.raises(Conflict, match="stale_evidence"):
            report("applied")
        status = t.service.status(t.author[0], rid)
        assert not status["available"] and status["device"] == "unknown"


def test_expired_baseline_requires_fresh_review(local):
    t = local
    publish(t, draft(t, validity=2))
    candidate = draft(t, 2)
    t.clock.now = NOW + 2
    with pytest.raises(Conflict, match="baseline_changed"):
        decide(t.service.approve, t.review, candidate)
    fresh = draft(t, 2)
    assert fresh["baseline_state"] == "expired"
    assert publish(t, fresh)["available"]
