"""Synthetic browser protocol tests on the real workbench mount and session store."""

import base64
import hashlib
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from jt.workbench import __main__ as cli
from jt.workbench.app import SESSION_COOKIE, ProxyEntry, create_app
from jt.workbench.app_review import LOCAL, register_app_review
from jt.workbench.app_review_model import SECTIONS
from jt.workbench.app_review_sources import MAX_BYTES, InvalidMaterials, load_materials, sample_docs
from jt.workbench.app_review_pages import ROOT, section_for
from jt.workbench.auth import SESSION_IDLE, AccountAction, Auth
from jt.workbench.store import AuditAction, AuditResult, MemoryStore, Role


ORIGIN = "https://127.0.0.1:8443"
PASSWORD = "synthetic rehearsal phrase"
SCOPE = dict(version="1.0", build="103", commit="SRC-013", service="SVC-004",
             sample="small", count="2", change="new")
UNTIL = "2027-01-15"


@pytest.fixture
def local():
    time = [datetime(2026, 12, 21, 18, tzinfo=LOCAL).timestamp()]
    auth = Auth(MemoryStore(), clock=lambda: time[0], monotonic=lambda: time[0])
    auth.bootstrap_admin("principal", PASSWORD)
    app = create_app(auth, review_rehearsal=True)
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        token = auth.login("principal", PASSWORD)
        client.cookies.set(SESSION_COOKIE, token)
        yield client, auth, time


def fields(client, group):
    html = client.get(f"{ROOT}/{section_for(group)}").text
    body = html.split(f'action="{ROOT}/record/{group}"')[1].split("</form>")[0]
    data = dict.fromkeys(re.findall(r' name="([^"]+)"', body), "")
    data.update(re.findall(r'name="(csrf|revision)" value="([^"]+)"', body))
    data.update(proof="E-001", source="asc" if group == "receipt" else "file")
    if "until" in data:
        data["until"] = UNTIL
    return data


def post(client, group, data, status=303, origin=ORIGIN):
    response = client.post(f"{ROOT}/record/{group}", data=data, headers={"Origin": origin})
    assert response.status_code == status, response.text[-350:]
    return response


def record(client, group, status=303, **values):
    return post(client, group, fields(client, group) | values, status)


def receipt(client, stage, status=303, outcome="confirmed", **values):
    return record(client, "receipt", status, stage=stage, outcome=outcome, **values)


def prepare(client):
    record(client, "scope", **SCOPE)
    receipt(client, "upload")
    receipt(client, "select")
    for group in ("overview", "products", "sku1", "sku2", "store", "privacy", "mail",
                  "tests", "CN", "FR", "DE", "US"):
        data = fields(client, group)
        for key in data:
            if not data[key]:
                data[key] = "PENDING" if key == "approval" else "PASS"
        post(client, group, data)


def test_materials_render_with_csp_no_local_paths_or_private_identifiers(local):
    client, auth, _ = local
    sample = load_materials(None)
    assert len(sample.privacy) == 26 and len(sample.tests) == 21
    assert "暂不可提审" in client.get(ROOT).text
    for section in SECTIONS:
        page = client.get(f"{ROOT}/{section}")
        assert page.status_code == 200
        assert "公开合成样本" in page.text and "本机私有脱敏底稿" not in page.text
        assert "本地合成演练" in page.text and "生产未启用" in page.text
        assert page.headers["cache-control"] == "no-store"
        assert not re.search(r"/Users/|\.\./|@go2china|github\.com|[a-f0-9]{40}|[0-9]{10}|\.md\)", page.text)
        if section in ("store", "mail"):
            script = page.text.split("<script>")[1].split("</script>")[0]
            digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
            assert f"script-src 'sha256-{digest}'" in page.headers["content-security-policy"]
        if section == "store":
            assert page.text.count("<textarea") == 10
            assert "97 UTF-8 字节" in page.text and "Sort practice notes" in page.text
        if section == "mail":
            assert "Open [sample product] for rehearsal." in page.text
            assert "删除演练账号不会自动取消模拟订阅" in page.text
        if section == "privacy":
            assert "AI-Generated" in page.text and "Purchase History" in page.text
    assert auth.store.audit_events()[-1].action == AuditAction.VIEW


def test_public_origin_does_not_mount(local):
    _, auth, _ = local
    app = FastAPI()
    register_app_review(app, auth, "https://workbench.example")
    assert TestClient(app, base_url=ORIGIN).get(ROOT).status_code == 404


@pytest.mark.parametrize("role", [Role.REVIEWER, Role.OPERATOR, Role.ADMIN])
def test_roles_private_snapshots_and_revocation(local, role):
    client, auth, _ = local
    original = client.cookies[SESSION_COOKIE]
    csrf = auth.require_session(original).csrf
    auth.manage_account(original, csrf, AccountAction.CREATE, "other", role, PASSWORD)
    record(client, "scope", **SCOPE)
    data = fields(client, "scope") | SCOPE
    client.cookies.clear()
    assert client.get(ROOT).status_code == 401
    post(client, "scope", data, 401)
    other = auth.login("other", PASSWORD)
    client.cookies.set(SESSION_COOKIE, other)
    data["csrf"] = auth.require_session(other).csrf
    for path in ("", "/history", "/privacy"):
        response = client.get(ROOT + path)
        assert response.status_code == (200 if role == Role.ADMIN else 403)
        assert "SRC-013" not in response.text
    post(client, "scope", data, 409 if role == Role.ADMIN else 403)
    assert auth.store.audit_events()[-1].result == AuditResult.DENIED
    auth.manage_account(original, csrf, AccountAction.DISABLE, "other")
    assert client.get(ROOT).status_code == 401


def test_stale_session_cannot_write(local):
    client, _, time = local
    data = fields(client, "scope") | SCOPE
    time[0] += SESSION_IDLE
    post(client, "scope", data, 401)


def test_reject_forged_fields_and_internal_candidate(local):
    client, auth, _ = local
    data = fields(client, "scope") | SCOPE
    post(client, "scope", data, 403, "https://other.example")
    post(client, "scope", data | {"csrf": "x" * 43}, 403)
    marker = "synthetic@example.invalid"
    for bad in ({"proof": marker}, {"service": marker}, {"build": "102"}, {"build": "0102"},
                {"commit": "../secret"}, {"count": "0"}, {"stage": "release"}, {"sample": "US"},
                {"source": "production"}, {"role": "admin"}, {"proof": ""}):
        assert marker not in post(client, "scope", data | bad, 400).text
    response = client.post(ROOT + "/record/scope", content=urlencode(data) + "&proof=E-002",
                           headers={"origin": ORIGIN, "content-type": "application/x-www-form-urlencoded"})
    assert response.status_code == 400
    assert marker not in repr(auth.store.audit_events())
    assert "暂无演练记录" in client.get(ROOT + "/history").text
    post(client, "receipt", {k: data[k] for k in ("csrf", "revision", "source", "proof")} |
         {"stage": "submit", "outcome": "confirmed"}, 409)


def test_audit_failure_does_not_publish_and_racing_edits_are_serialized(local, monkeypatch):
    client, auth, _ = local
    data = fields(client, "scope") | SCOPE

    def fail(event):
        raise RuntimeError("synthetic audit outage")

    with monkeypatch.context() as patch:
        patch.setattr(auth.store, "append_audit", fail)
        with pytest.raises(RuntimeError, match="synthetic audit outage"):
            post(client, "scope", data)
    assert "暂无演练记录" in client.get(ROOT + "/history").text

    def attempt(build):
        return client.post(ROOT + "/record/scope", data=data | {"build": build},
                           headers={"Origin": ORIGIN}).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(attempt, ["104", "105"])) == [303, 409]
    events = [item for item in auth.store.audit_events() if item.action == AuditAction.ANNOTATE]
    assert [event.result for event in events] == [AuditResult.SUCCESS, AuditResult.DENIED]
    assert events[0].case_id in client.get(ROOT + "/history").text


def test_unknown_requires_readback_and_draft_cannot_skip(local):
    client, _, _ = local
    record(client, "scope", **SCOPE)
    receipt(client, "submit", 409)
    receipt(client, "upload", 400, proof="")
    receipt(client, "upload", outcome="unknown")
    receipt(client, "upload", 409, proof="E-002")
    receipt(client, "upload", 409, outcome="unknown")
    receipt(client, "select", 409)
    assert "结果未知" in client.get(ROOT + "/release").text
    receipt(client, "upload", outcome="absent")
    receipt(client, "upload", outcome="unknown")
    receipt(client, "upload")
    receipt(client, "select")
    receipt(client, "add", 409)
    record(client, "mail", 400, identity="PENDING")
    record(client, "sku1", 409, approval="PASS")
    record(client, "CN", 400, approval="PASS", until="")
    record(client, "tests", 400, B5="APPROVED")


def test_launch_gates_and_per_market_readback(local):
    client, _, _ = local
    prepare(client)
    for group, key in (("mail", "identity"), ("CN", "model"), ("FR", "sale2"), ("overview", "gate31"),
                       ("overview", "gate34"), ("tests", "C5")):
        record(client, group, **{key: "FAIL"})
        receipt(client, "add", 409)
        record(client, group, **{key: "PASS"})
    receipt(client, "add")
    record(client, "DE", dsa="PASS", until="2026-12-20")
    assert "已过期" in client.get(ROOT + "/release").text
    receipt(client, "submit", 409)
    record(client, "DE", dsa="PASS")
    receipt(client, "submit")
    receipt(client, "approve")
    receipt(client, "hold")
    receipt(client, "release", 409)
    for group in ("sku1", "sku2", "CN", "DE", "US"):
        record(client, group, approval="PASS")
    gaps = client.get(ROOT + "/markets?gaps=1").text
    assert "/record/FR" in gaps and "/record/DE" not in gaps
    receipt(client, "release", 409)
    record(client, "FR", approval="PASS")
    record(client, "notice", state="incident")
    receipt(client, "release", 409)
    record(client, "notice", state="resolved")
    receipt(client, "release")
    record(client, "liveCN", visible="PASS", login="FAIL", download="UNKNOWN")
    assert "部分可见" in client.get(ROOT + "/release").text
    for group in ("liveCN", "liveFR", "liveDE", "liveUS"):
        record(client, group, visible="PASS", login="PASS", download="PASS", buy1="PASS", buy2="PASS")
    text = client.get(ROOT).text
    assert "全部样本可用" in text and "正式资格、审核及发布状态未知" in text and "实际下载未知" in text
    record(client, "notice", state="incident")
    assert "全部样本可用" not in client.get(ROOT).text


def test_letter_rejection_and_new_scope_preserve_history(local):
    client, _, _ = local
    prepare(client)
    receipt(client, "add")
    receipt(client, "submit")
    record(client, "mailbox", state="open", topic="ai")
    receipt(client, "approve", 409)
    record(client, "mailbox", 409, state="reply", topic="ai")
    record(client, "mailbox", 409, state="draft", topic="access")
    for state in ("draft", "reply", "closed"):
        record(client, "mailbox", state=state, topic="ai")
    receipt(client, "reject")
    receipt(client, "add", 409)
    record(client, "scope", **(SCOPE | {"build": "104", "change": "new"}))
    record(client, "scope", **(SCOPE | {"build": "104", "change": "policy"}))
    assert "UNRUN" in client.get(ROOT + "/tests").text
    text = client.get(ROOT + "/history").text
    assert all(label in text for label in ("(103)", "(104)", "被退", "5.1.2", "政策变更", "旧证据失效"))


def test_extended_market_scope_lists_each_eu_country_and_three_products(local):
    client, _, _ = local
    record(client, "scope", **(SCOPE | {"sample": "extended", "count": "3"}))
    html = client.get(ROOT + "/markets").text
    assert html.count('name="dsa"') == 27
    assert html.count('name="sale3"') == 34
    assert html.count('name="crypto"') == 1 and html.count('name="icp"') == 1
    record(client, "IT", sale3="FAIL")
    assert "意大利" in client.get(ROOT + "/release").text


@pytest.fixture
def directory(tmp_path):
    root = tmp_path.resolve() / "isolated"
    root.mkdir(mode=0o700)
    for number, text in sample_docs().items():
        path = root / (number + ".txt")
        path.write_text(text.replace("SampleDesk", "LocalMarker"), encoding="utf-8")
        path.chmod(0o600)
    return root


@pytest.mark.parametrize("bad", ["relative", "traversal", "missing", "extra", "symlink", "ancestor", "root",
                                 "hardlink", "fifo", "empty", "utf8", "large", "mode", "control", "markup",
                                 "path", "email", "credential", "tests", "labels", "policy", "notes", "store", "forms"])
def test_invalid_private_dossier_aborts_without_paths_or_partial_content(directory, bad):
    path = directory / "01.txt"
    if bad == "relative":
        directory = Path("isolated")
    elif bad == "traversal":
        directory = directory / ".." / "isolated"
    elif bad == "missing":
        path.unlink()
    elif bad == "extra":
        (directory / "07.txt").touch()
    elif bad in ("symlink", "hardlink"):
        outside = path.rename(directory.parent / "elsewhere")
        if bad == "symlink":
            path.symlink_to(outside)
        else:
            path.hardlink_to(outside)
    elif bad in ("ancestor", "root"):
        alias = directory.parent / "alias"
        alias.symlink_to(directory if bad == "root" else directory.parent, target_is_directory=True)
        directory = alias if bad == "root" else alias / directory.name
    elif bad == "fifo":
        path.unlink()
        os.mkfifo(path)
    elif bad == "mode":
        path.chmod(0o666)
    elif bad in ("empty", "large", "utf8"):
        path.write_bytes({"empty": b"", "large": b"x" * (MAX_BYTES + 1), "utf8": b"\xff"}[bad])
    elif bad in ("tests", "labels", "policy", "notes", "store", "forms"):
        number = dict(tests="05", labels="02", policy="06", notes="04", store="01", forms="03")[bad]
        (directory / f"{number}.txt").write_text("# Incomplete\n\n## example\nLocalMarker")
    else:
        marker = dict(control="\x00", markup="<script>", path="/home/demo/report",
                      email="sample@example.invalid", credential="password: example")[bad]
        path.write_text(path.read_text() + "\n" + marker)
    with pytest.raises(InvalidMaterials) as error:
        load_materials(directory)
    assert "LocalMarker" not in str(error.value) and str(directory) not in str(error.value)


def test_private_read_once_per_instance_no_leak_to_feed_audit_or_other_admin(local, directory):
    public, auth, _ = local
    token = public.cookies[SESSION_COOKIE]
    app = create_app(auth, review_rehearsal=True, review_materials=directory,
                     content_actors=("principal", "other"))
    path = directory / "01.txt"
    original = path.read_text()
    assert original == sample_docs()["01"].replace("SampleDesk", "LocalMarker")
    path.write_text(original.replace("LocalMarker", "NewMarker"))
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as private:
        private.cookies.set(SESSION_COOKIE, token)
        page = private.get(ROOT + "/store")
        assert "本机私有脱敏底稿" in page.text and "LocalMarker" in page.text
        assert "NewMarker" not in page.text and str(directory) not in page.text
        assert "SampleDesk" in public.get(ROOT + "/store").text
        with TestClient(create_app(auth, review_rehearsal=True, review_materials=directory),
                        base_url=ORIGIN) as separate:
            separate.cookies.set(SESSION_COOKIE, token)
            assert "NewMarker" in separate.get(ROOT + "/store").text
        prepare(private)
        receipt(private, "add")
        assert "未建候选" in public.get(ROOT).text
        assert "LocalMarker" not in private.get("/admin/audit").text
        data = fields(private, "scope") | SCOPE
        auth.manage_account(token, data["csrf"], AccountAction.CREATE, "other", Role.ADMIN, PASSWORD)
        with pytest.raises(InvalidMaterials):
            create_app(auth, review_rehearsal=True, review_materials=directory)
        other = auth.login("other", PASSWORD)
        private.cookies.set(SESSION_COOKIE, other)
        assert ROOT not in private.get("/").text
        for section in SECTIONS:
            denied = private.get(f"{ROOT}/{section}")
            assert denied.status_code == 403 and "LocalMarker" not in denied.text
        csrf = auth.require_session(other).csrf
        post(private, "scope", data | {"csrf": csrf}, 403)
        auth.manage_account(other, csrf, AccountAction.RESET_PASSWORD, "principal", password=PASSWORD)
        private.cookies.set(SESSION_COOKIE, auth.login("principal", PASSWORD))
        assert private.get(ROOT).status_code == 403
        assert "LocalMarker" not in repr(auth.store.audit_events())
    with TestClient(app.state.content_feed) as feed:
        assert feed.get(ROOT + "/store").status_code == 404
        assert "LocalMarker" not in feed.get("/v1/app-content/beijing.json").text


def test_no_implicit_or_proxy_import(local, directory, monkeypatch):
    _, auth, _ = local
    monkeypatch.chdir(directory)
    monkeypatch.setenv("REVIEW_MATERIALS", str(directory))
    with pytest.raises(ValueError, match="explicit"):
        create_app(auth, review_materials=directory)
    with pytest.raises(ValueError, match="local"):
        create_app(auth, review_rehearsal=True, review_materials=directory, proxy=ProxyEntry("test.invalid", lambda: None))
    with TestClient(create_app(auth, review_rehearsal=True), base_url=ORIGIN) as public:
        public.cookies.set(SESSION_COOKIE, auth.login("principal", PASSWORD))
        page = public.get(ROOT + "/store")
        assert "SampleDesk" in page.text and "LocalMarker" not in page.text


def test_rehearsal_cli_opt_in_and_invalid_startup(directory, monkeypatch, capsys):
    monkeypatch.delenv(cli.DATABASE_VARIABLE, raising=False)
    argv = ["jt.workbench", "--cert", __file__, "--key", __file__]
    monkeypatch.setattr(cli, "bootstrap_admin", lambda auth, *_: auth.bootstrap_admin("editor", PASSWORD))
    started = []
    monkeypatch.setattr(cli.uvicorn, "run", lambda app, **options: started.append(app))
    for args in ([], ["--review-rehearsal"], ["--review-rehearsal", str(directory)]):
        monkeypatch.setattr(sys, "argv", argv + args)
        cli.main()
    assert len(started) == 3
    assert TestClient(started[0], base_url=ORIGIN).get(ROOT).status_code == 404
    assert all(TestClient(app, base_url=ORIGIN).get(ROOT).status_code == 401 for app in started[1:])
    (directory / "02.txt").unlink()
    with pytest.raises(SystemExit) as failure:
        cli.main()
    assert failure.value.code == 2 and len(started) == 3
    errors = capsys.readouterr().err
    assert "底稿读取失败" in errors and str(directory) not in errors and "LocalMarker" not in errors
