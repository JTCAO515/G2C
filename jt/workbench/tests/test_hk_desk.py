"""Synthetic controller projections, local staff sessions and the existing socket-only PG fixtures."""

from concurrent.futures import ThreadPoolExecutor
import json
import re
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from jt.workbench import hk_desk
from jt.workbench.app import SESSION_COOKIE, create_app
from jt.workbench.auth import Auth
from jt.workbench.hk_desk_pages import PATH
from jt.workbench.postgres import PostgresStore
from jt.workbench.security import new_token, token_digest
from jt.workbench.store import Account, MemoryStore, Role, Session
from jt.workbench.tests.test_postgres import cluster, database, prepare

NOW = 1797858000
ORIGIN = "https://127.0.0.1:8443"
KEY = "CJ_LIO_NO_TRAILING_QUESTION"
ARRIVAL = "CJ_LIO_ARRIVAL_BUTTON"
TEMPLATE = "CJ_LIO_PROMPT_TEMPLATE"


def sample():
    return dict(hk_desk.SCOPE, sequence=1, observed_at=NOW, expires_at=NOW + 3600,
                switches={KEY: dict(role="worker", state="off", evidence="runtime"),
                          ARRIVAL: dict(role="worker", state="on", evidence="runtime"),
                          TEMPLATE: dict(role="worker", state="on", evidence="runtime"),
                          "CJ_LIO_ANSWER_RICH": dict(role="api", state="on", evidence="loader")},
                content=dict(state="bundled", revision=0, variant=None, sha256=None), requests=[])


def parse(value, now=NOW):
    return hk_desk.parse_status(json.dumps(value).encode(), now)


@pytest.mark.parametrize("patch", [
    {"environment": "local"}, {"build": 103.0}, {"channel": "public"}, {"city": "shanghai"},
    {"sequence": True}, {"observed_at": NOW + 1}, {"expires_at": NOW}, {"expires_at": NOW + 3601},
    {"unknown": "hidden"}, {"switches": {"CJ_MODEL_PROVIDER": {}}},
    {"switches": {KEY: dict(role="api", state="on", evidence="runtime")}},
    {"switches": {KEY: dict(role="worker", state="on", evidence="none")}},
    {"switches": {KEY: dict(role="worker", state="on", evidence="runtime", raw="hidden")}},
    {"content": dict(state="published", revision=1, variant="B", sha256="a"*64)},
    {"content": dict(state="published", revision=1, variant="A", sha256="invalid")},
    {"content": dict(state="unknown", revision=False, variant=None, sha256=None)},
    {"requests": [dict(request_id=str(uuid4()), state="executed", preview_sha256="a"*64)]},
])
def test_closed_status_shape(patch):
    with pytest.raises(ValueError):
        parse(sample() | patch)


def test_status_is_bounded_and_refuses_duplicate_keys_or_ids():
    raw = json.dumps(sample()).encode()
    for broken in (raw.replace(b'"sequence":', b'"sequence":0,"sequence":'), raw + b" " * 65536,
                   b"[" * 3000 + b"]" * 3000, b"\xff"):
        with pytest.raises(ValueError):
            hk_desk.parse_status(broken, NOW)
    row = dict(request_id=str(uuid4()), state="approved", preview_sha256="a"*64)
    with pytest.raises(ValueError):
        parse(sample() | {"requests": [row, row]})


def test_status_mount_boundary(tmp_path, monkeypatch):
    status = tmp_path / "status.json"
    status.write_text(json.dumps(sample()))
    monkeypatch.setattr(hk_desk, "STATUS", status)
    real_stat = hk_desk.os.fstat

    def owner_stat(fd):
        info = real_stat(fd)
        return SimpleNamespace(st_mode=info.st_mode, st_uid=0, st_size=info.st_size)

    with monkeypatch.context() as patch:
        patch.setattr(hk_desk.os, "fstat", owner_stat)
        patch.setattr(hk_desk.os, "fstatvfs", lambda fd: SimpleNamespace(f_flag=0))
        with pytest.raises(ValueError):
            hk_desk.read_status(NOW)
        patch.setattr(hk_desk.os, "fstatvfs", lambda fd: SimpleNamespace(f_flag=hk_desk.os.ST_RDONLY))
        assert hk_desk.read_status(NOW).sequence == 1
        status.chmod(0o666)
        with pytest.raises(ValueError):
            hk_desk.read_status(NOW)
        status.unlink()
        status.symlink_to("another.json")
        with pytest.raises(OSError):
            hk_desk.read_status(NOW)


def staff(store, user, role=Role.ADMIN):
    token, csrf = new_token(), new_token()
    with store.locked():
        store.save_account(Account(user, role))
        store.save_session(token_digest(token), Session(user, role, csrf, NOW + 7200, NOW + 900))
    return token, csrf


def client(store, token):
    auth = Auth(store, clock=lambda: NOW, monotonic=lambda: NOW)
    app = create_app(auth, hk_release=True)
    browser = TestClient(app, base_url=ORIGIN, follow_redirects=False, headers={"Origin": ORIGIN})
    browser.cookies.set(SESSION_COOKIE, token)
    return browser


@pytest.fixture
def desk(monkeypatch):
    data = sample()
    monkeypatch.setattr(hk_desk, "read_status", lambda now: parse(data, now))
    store = MemoryStore()
    token, csrf = staff(store, "staff-admin")
    with client(store, token) as browser:
        yield browser, csrf, data, store


def preview(browser, csrf, key=KEY, target="on", seq=1):
    result = browser.post(PATH + "/preview", data=dict(key=key, reason="trial", target=target,
                                                       sequence=str(seq), csrf=csrf))
    assert result.status_code == 200, result.text[-400:]
    return {name: re.search(f'name="{name}" value="([^"]+)"', result.text)[1]
            for name in ("request_id", "preview_sha256")}


def test_default_off_local_isolation_and_admin_access(desk):
    browser, csrf, _, store = desk
    with TestClient(create_app(Auth(store)), base_url=ORIGIN) as normal:
        assert normal.get(PATH).status_code == 404
    with pytest.raises(ValueError):
        create_app(Auth(store), hk_release=True, content_actors=("one", "two"))
    assert PATH in browser.get("/").text
    assert "设备采用 · 未知" in browser.get(PATH).text
    assert "实际生效 · 已关闭" in browser.get("/admin/server-switches", params={"key": KEY}).text
    rich = browser.get("/admin/server-switches", params={"key": "CJ_LIO_ANSWER_RICH"}).text
    assert "实际生效 · 未知" in rich and "仅加载器" in rich
    for role in (Role.OPERATOR, Role.REVIEWER):
        token, staff_csrf = staff(store, role.value, role)
        with client(store, token) as other:
            assert other.get(PATH).status_code == 403
            assert other.post(PATH + "/preview", data=dict(key=KEY, reason="trial", target="on",
                              sequence="1", csrf=staff_csrf)).status_code == 403
    fields = dict(key=KEY, reason="trial", target="on", sequence="1", csrf=csrf)
    for patch in [dict(key=TEMPLATE), dict(key="arbitrary"), dict(target="execute"),
                  dict(reason="custom"), dict(raw="not a field")]:
        assert browser.post(PATH + "/preview", data=fields | patch).status_code == 400
    assert browser.post(PATH + "/preview", data=fields, headers={"Origin": "https://other.invalid"}).status_code == 403
    assert browser.post(PATH + "/preview", data=fields | {"csrf": "bad"}).status_code == 403
    for suffix in ("approve", "execute", "publish", "status"):
        assert browser.post(PATH + "/" + suffix).status_code == 404


def test_untrusted_status_stale_preview_and_replay(desk):
    browser, csrf, data, store = desk
    draft = preview(browser, csrf)
    form = draft | {"csrf": csrf}
    assert browser.post(PATH + "/requests", data=form | {"preview_sha256": "b"*64}).status_code == 409
    assert browser.post(PATH + "/requests", data=form | {"csrf": "bad"}).status_code == 403
    token, second_csrf = staff(store, "another-admin")
    with client(store, token) as other:
        assert other.post(PATH + "/requests", data=draft | {"csrf": second_csrf}).status_code == 409
    data["sequence"] += 1
    assert browser.post(PATH + "/requests", data=form).status_code == 409
    data["sequence"] = 1
    assert "回执版本回退或冲突" in browser.get(PATH).text
    data["sequence"] = 2
    data["switches"][KEY]["state"] = "on"
    assert "回执版本回退或冲突" in browser.get(PATH).text
    data.update(sequence=3, observed_at=NOW - 60, expires_at=NOW)
    assert "回执已过期" in browser.get(PATH).text
    data.update(expires_at=NOW + 120, raw="sensitive-test-marker")
    error = browser.get(PATH)
    assert "回执不可用" in error.text and "sensitive-test-marker" not in error.text
    assert PATH + "/preview" not in error.text


def test_three_fixed_content_stages_and_independent_readback(desk):
    browser, csrf, data, _ = desk
    for index, target in enumerate(("A", "B", "C"), 1):
        draft = preview(browser, csrf, "content", target, data["sequence"])
        assert browser.post(PATH + "/requests", data=draft | {"csrf": csrf}).status_code == 303
        assert "已申请 · 未读到总控回执" in browser.get(PATH).text
        data["sequence"] += 1
        data["requests"].append(draft | {"state": "approved"})
        assert "独审已核准，待执行" in browser.get(PATH).text
        data["sequence"] += 1
        data["requests"][-1]["state"] = "applied"
        assert "实读未匹配" in browser.get(PATH).text
        data["sequence"] += 1
        data["content"] = dict(state="published", variant=target, revision=index, sha256="a"*64)
        page = browser.get(PATH).text
        assert "执行后实读一致" in page and "设备采用 · 未知" in page
    assert 'name="key" value="content"' not in page


def test_persistent_request_and_parallel_submission(database, monkeypatch):
    store, runtime = prepare(database)
    data = sample()
    monkeypatch.setattr(hk_desk, "read_status", lambda now: parse(data, now))
    token, csrf = staff(store, "hk-admin")
    with client(store, token) as first, client(PostgresStore(runtime), token) as second:
        draft = preview(first, csrf, ARRIVAL, "off")
        with ThreadPoolExecutor(max_workers=2) as pool:
            tasks = [pool.submit(b.post, PATH + "/requests", data=draft | {"csrf": csrf})
                     for b in (first, second)]
            assert [task.result().status_code for task in tasks] == [303, 303]
    with client(PostgresStore(runtime), token) as reopened:
        assert draft["request_id"] in reopened.get(PATH).text
        assert draft["preview_sha256"] in reopened.get("/admin/audit").text
        with store.locked():
            requests = [event for event in store.audit_events()
                        if event.case_detail and event.case_detail.action == "advance"]
        assert len(requests) == 1 and requests[0].case_id == draft["request_id"]
        data["sequence"] += 1
        data["requests"] = [draft | {"state": "applied", "preview_sha256": "a"*64}]
        assert "回执与原申请不匹配" in reopened.get(PATH).text
        data["sequence"] += 1
        data["requests"] = [draft | {"state": "applied"}]
        assert "实读未匹配" in reopened.get(PATH).text
        data["sequence"] += 1
        data["switches"][ARRIVAL]["state"] = "off"
        assert "执行后实读一致" in reopened.get(PATH).text
        assert preview(reopened, csrf, ARRIVAL, "on", data["sequence"])


def test_no_readback_no_request_and_only_runtime_enables_preview(desk, monkeypatch):
    browser, csrf, data, store = desk
    before = sample()
    del data["switches"][TEMPLATE]
    fields = dict(key=KEY, target="on", sequence="1", reason="trial", csrf=csrf)
    assert browser.post(PATH + "/preview", data=fields).status_code == 409
    data.update(before, sequence=2)
    data["switches"][KEY]["evidence"] = "loader"
    assert browser.post(PATH + "/preview", data=fields | {"sequence": "2"}).status_code == 409

    def missing(now):
        raise FileNotFoundError

    monkeypatch.setattr(hk_desk, "read_status", missing)
    error = browser.get(PATH)
    assert "尚未读取回执" in error.text and PATH + "/preview" not in error.text
    assert not any(event.case_detail and event.case_detail.action == "advance" for event in store.audit_events())


def test_admin_revocation_and_only_current_preview_can_submit(desk):
    browser, csrf, _, store = desk
    old = preview(browser, csrf)
    current = preview(browser, csrf)
    assert old != current
    assert browser.post(PATH + "/requests", data=old | {"csrf": csrf}).status_code == 409
    store.save_account(Account("staff-admin", Role.ADMIN, enabled=False))
    assert browser.post(PATH + "/requests", data=current | {"csrf": csrf}).status_code == 403
    assert browser.get(PATH).status_code == 403
    assert browser.get("/admin/server-switches").status_code == 403
    assert not any(event.case_detail and event.case_detail.action == "advance" for event in store.audit_events())


def test_request_roll_back_requires_original_state(desk):
    browser, csrf, data, _ = desk
    draft = preview(browser, csrf)
    assert browser.post(PATH + "/requests", data=draft | {"csrf": csrf}).status_code == 303
    data.update(sequence=2, requests=[draft | {"state": "rolled_back"}])
    data["switches"][KEY]["state"] = "on"
    assert "实读未匹配" in browser.get(PATH).text
    data["sequence"] = 3
    data["switches"][KEY]["state"] = "off"
    assert "回退后实读一致" in browser.get(PATH).text
    assert preview(browser, csrf, seq=3) != draft
