"""Opt-in integration tests which create their own socket-only PostgreSQL cluster."""

import os
import re
import socket
import subprocess
import sys
import time
from asyncio import run
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import UTC, date, datetime
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import make_conninfo

from jt.synthetic import generate_dataset, generate_demo_dataset
from jt.workbench import __main__ as local_cli, production
from jt.workbench.app import HEALTH_HOST, ProxyEntry, SESSION_COOKIE, create_app
from jt.workbench.auth import SESSION_IDLE, AccessDenied, AccountAction, Auth, AuthenticationRequired, InvalidAccount
from jt.workbench.postgres import PostgresStore, migrate
from jt.workbench.queue import Review
from jt.workbench.security import PasswordHash, new_token, token_digest
from jt.workbench.store import (
    Account, AuditAction, AuditEvent, AuditResult, CaseAuditDetail, MemoryStore, OperationsAuditDetail, Role, Session,
)


ORIGIN = "https://127.0.0.1:8443"
ADMIN = "synthetic-admin"
STAFF = "synthetic-reviewer"
PASSWORD = "synthetic local database test password"
NOW = 1_734_000_030


@pytest.fixture(scope="module")
def cluster():
    bindir = os.environ.get("JT_WORKBENCH_TEST_PG_BINDIR")
    if not bindir:
        pytest.skip("set JT_WORKBENCH_TEST_PG_BINDIR to exercise a private PostgreSQL cluster")
    env = {"PATH": os.defpath, "LC_ALL": "C"}

    def command(name, *args):
        result = subprocess.run([str(Path(bindir) / name), *args], env=env, capture_output=True, text=True)
        if result.returncode:
            pytest.fail(f"{name} failed in isolated cluster: {result.stderr or result.stdout}", pytrace=False)

    with TemporaryDirectory(prefix="jt-pg-", dir="/tmp") as directory:
        data = Path(directory) / "db"
        command("initdb", "-D", str(data), "-A", "trust", "-U", "jt_test_admin", "--no-locale", "-E", "UTF8")
        command("pg_ctl", "-D", str(data), "-l", f"{directory}/postgres.log", "-o",
                f"-c listen_addresses= -c unix_socket_permissions=0700 -k {directory} -p 55485", "-w", "start")
        try:
            admin = make_conninfo(host=directory, port=55485, dbname="postgres", user="jt_test_admin")
            with psycopg.connect(admin, autocommit=True) as db:
                db.execute("CREATE ROLE jt_workbench_owner LOGIN")
                db.execute("CREATE ROLE jt_workbench_runtime LOGIN")
                db.execute("CREATE DATABASE unrelated_cj")
                db.execute("REVOKE ALL ON DATABASE unrelated_cj FROM PUBLIC")
            yield admin
        finally:
            command("pg_ctl", "-D", str(data), "-m", "fast", "-w", "stop")


@pytest.fixture
def database(cluster):
    with psycopg.connect(cluster, autocommit=True) as db:
        db.execute("CREATE DATABASE jt_workbench OWNER jt_workbench_owner")
        db.execute("REVOKE ALL ON DATABASE jt_workbench FROM PUBLIC")
        db.execute("GRANT CONNECT ON DATABASE jt_workbench TO jt_workbench_runtime")
    owner = make_conninfo(cluster, dbname="jt_workbench", user="jt_workbench_owner")
    runtime = make_conninfo(cluster, dbname="jt_workbench", user="jt_workbench_runtime")
    try:
        yield owner, runtime
    finally:
        with psycopg.connect(cluster, autocommit=True) as db:
            db.execute("DROP DATABASE jt_workbench")


def account_auth(store, at=NOW):
    return Auth(store, clock=lambda: at, monotonic=lambda: at)


def prepare(database):
    owner, runtime = database
    migrate(owner)
    store = PostgresStore(runtime)
    store.check_ready()
    account_auth(store, NOW - 30).bootstrap_admin(ADMIN, PASSWORD)
    return store, runtime


def test_migration_empty_roundtrip_and_runtime_grants(database, cluster):
    owner, runtime = database
    with pytest.raises(RuntimeError, match="dedicated database, role and host"):
        migrate(runtime)
    migrate(owner)
    migrate(owner)
    PostgresStore(runtime).check_ready()
    migrate(owner, down=True)
    with psycopg.connect(owner) as db:
        assert db.execute("SELECT to_regclass('jt_workbench.audit')").fetchone() == (None,)
    migrate(owner)
    PostgresStore(runtime).check_ready()
    with psycopg.connect(owner, autocommit=True) as db:
        db.execute("GRANT UPDATE (action) ON jt_workbench.audit TO jt_workbench_runtime")
        with pytest.raises(RuntimeError, match="audit grants"):
            PostgresStore(runtime).check_ready()
        db.execute("REVOKE UPDATE (action) ON jt_workbench.audit FROM jt_workbench_runtime")
    with psycopg.connect(runtime, autocommit=True) as db:
        db.execute("INSERT INTO jt_workbench.audit (timestamp, action, result) VALUES (0, 'login_failed', 'denied')")
        for statement in ("UPDATE jt_workbench.audit SET action = 'view'", "DELETE FROM jt_workbench.audit",
                          "TRUNCATE jt_workbench.audit", "SET ROLE jt_workbench_owner"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute(statement)
    with pytest.raises(psycopg.OperationalError):
        psycopg.connect(make_conninfo(runtime, dbname="unrelated_cj"))
    with pytest.raises(psycopg.errors.RaiseException, match="populated"):
        migrate(owner, down=True)
    with psycopg.connect(owner) as db:
        assert db.execute("SELECT count(*) FROM jt_workbench.audit").fetchone() == (1,)


def worker_login(dsn):
    return account_auth(PostgresStore(dsn)).login(ADMIN, PASSWORD)


def test_workers_share_sessions_and_audit(database):
    store, runtime = prepare(database)
    with ProcessPoolExecutor(max_workers=2, mp_context=get_context("spawn")) as pool:
        tokens = tuple(pool.map(worker_login, (runtime, runtime)))
    token, other_token = tokens
    assert token and other_token and token != other_token
    another = account_auth(PostgresStore(runtime))
    assert another.require_session(token).username == ADMIN
    csrf = another.require_session(token).csrf
    with pytest.raises(InvalidAccount):
        another.manage_account(token, csrf, AccountAction.CREATE, ADMIN, "admin")
    another.logout(token, csrf)
    with pytest.raises(AuthenticationRequired):
        account_auth(store).require_session(token)
    with store.locked():
        assert [event.action for event in store.audit_events()] == [
            AuditAction.ACCOUNT_CREATED, AuditAction.LOGIN, AuditAction.LOGIN,
            AuditAction.ACCOUNT_CREATED, AuditAction.LOGOUT,
        ]
        assert store.audit_events()[-2].result == AuditResult.DENIED


def test_limits_and_lockouts_are_shared(database):
    store, runtime = prepare(database)
    for i in range(5):
        assert account_auth(PostgresStore(runtime), NOW + i).login(ADMIN, "bad password value") is None
    assert account_auth(store, NOW + 5).login(ADMIN, PASSWORD) is None
    with store.locked():
        assert store.failures(ADMIN, NOW + 5).count == 5

    def attempt(_):
        worker = PostgresStore(runtime)
        with worker.locked():
            return worker.allow_login_attempt(NOW + 600, window=60, limit=3)

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert sum(pool.map(attempt, range(8))) == 3


def test_seed_review_export_and_audit_survive_restart(database):
    owner, _ = database
    with psycopg.connect(owner, autocommit=True) as db:
        db.execute("ALTER DATABASE jt_workbench SET TimeZone = 'Asia/Hong_Kong'")
    store, runtime = prepare(database)
    signals = generate_dataset().signals
    store.seed(signals)
    other = PostgresStore(runtime)
    other.seed(signals)
    assert other.snapshot() == store.snapshot()
    original = signals[0]
    with pytest.raises(ValueError, match="conflicting signal"):
        run(other.publish(original.model_copy(update={"redacted_fragments": ("different",)})))
    auth = account_auth(store)
    admin_token = auth.login(ADMIN, PASSWORD)
    auth.manage_account(admin_token, auth.require_session(admin_token).csrf,
                        AccountAction.CREATE, STAFF, "reviewer", PASSWORD)
    staff_auth = account_auth(PostgresStore(runtime), NOW + 30)
    app = create_app(staff_auth, port=8443, queue=staff_auth.store)
    reference = other.snapshot()[0].reference
    pending = other.alerts()[0]
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as browser:
        response = browser.get("/login")
        csrf = re.search(r'name="csrf" value="([^"]+)"', response.text).group(1)
        credentials = {"username": STAFF, "password": PASSWORD, "csrf": csrf}
        assert browser.post("/login", headers={"Origin": ORIGIN},
                            data={**credentials, "username": STAFF + "\0"}).status_code == 400
        login = browser.post("/login", headers={"Origin": ORIGIN}, data=credentials)
        assert login.status_code == 303 and SESSION_COOKIE in browser.cookies
        detail = browser.get("/queue", params={"signal": reference})
        csrf = re.search(r'name="csrf" value="([^"]+)"', detail.text).group(1)
        review = browser.post("/queue/review", headers={"Origin": ORIGIN}, data={
            "signal": reference, "csrf": csrf, "actual_severity": "P0", "false_positive": "0", "missed": "0",
            "note": "合成复核",
        })
        assert review.status_code == 303
        assert browser.get("/admin/audit").status_code == 403
        sample = browser.get("/queue/export").json()["samples"][0]["review"]
        assert sample["note"] == "合成复核"
        assert sample["recorded_at"].endswith("+00:00")

    reopened = PostgresStore(runtime)
    assert reopened.item(reference).reviews[0].actor == STAFF
    assert reopened.alerts()[0] == pending - 1
    with reopened.locked():
        assert any(event.action == AuditAction.ANNOTATE and event.signal_reference == reference
                   for event in reopened.audit_events())
    with pytest.raises(AccessDenied):
        account_auth(reopened).bootstrap_admin("another-admin", PASSWORD)


def test_review_and_audit_rollback_together(database):
    store, runtime = prepare(database)
    store.seed(generate_dataset().signals)
    item = store.snapshot()[0]
    with pytest.raises(psycopg.errors.InvalidTextRepresentation):
        with store.locked():
            store.append_review(item, Review("P0", False, False, "合成复核", ADMIN, datetime.fromtimestamp(NOW, UTC)))
            store.append_audit(AuditEvent(NOW, AuditAction.ANNOTATE, ADMIN, "invalid-case-id"))
    after = PostgresStore(runtime)
    assert after.item(item.reference).reviews == ()
    with after.locked():
        assert tuple(event.action for event in after.audit_events()) == (AuditAction.ACCOUNT_CREATED,)


def test_expired_session_cannot_return_after_clock_moves_back(database):
    store, runtime = prepare(database)
    token = account_auth(store).login(ADMIN, PASSWORD)
    another = PostgresStore(runtime)
    with pytest.raises(AuthenticationRequired):
        account_auth(another, NOW + SESSION_IDLE).require_session(token)
    with pytest.raises(AuthenticationRequired):
        account_auth(store).require_session(token)



def unix_request(path, host, target, *, proto=(), session_token=None, body=False):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(3)
        sock.connect(str(path))
        forwarded = "".join(f"X-Forwarded-Proto: {value}\r\n" for value in proto)
        cookie = f"Cookie: {SESSION_COOKIE}={session_token}\r\n" if session_token else ""
        sock.sendall(f"GET {target} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n{forwarded}{cookie}\r\n".encode())
        with sock.makefile("rb") as response:
            raw = response.read()
    head, _, content = raw.partition(b"\r\n\r\n")
    return content.decode() if body else head.decode().lower()


def test_production_commands_and_socket_boundary(database, monkeypatch):
    owner, runtime = database
    monkeypatch.setenv(production.DATABASE_VARIABLE, owner)
    monkeypatch.setattr(sys, "argv", ["production", "migrate"])
    production.main()

    monkeypatch.setenv(production.DATABASE_VARIABLE, runtime)
    monkeypatch.setattr(sys, "argv", ["production", "bootstrap-admin", "--username", ADMIN])
    monkeypatch.setattr(local_cli.sys.stdin, "isatty", lambda: True)
    inputs = iter((PASSWORD, PASSWORD))
    monkeypatch.setattr(local_cli, "getpass", lambda _prompt: next(inputs))
    production.main()
    with pytest.raises(SystemExit) as duplicate:
        production.main()
    assert duplicate.value.code == 2

    host = "jtadmin.go2china.space"
    with TemporaryDirectory(prefix="jt-http-", dir="/tmp") as directory:
        path = Path(directory) / "http.sock"
        env = {"PATH": os.defpath,
               production.DATABASE_VARIABLE: runtime,
               production.HOST_VARIABLE: host,
               production.SOCKET_VARIABLE: str(path)}
        with subprocess.Popen([sys.executable, "-B", "-m", "jt.workbench.production", "serve"], env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as server:
            try:
                end = time.monotonic() + 8
                while time.monotonic() < end and server.poll() is None:
                    try:
                        if production.probe_health(path):
                            break
                    except OSError:
                        pass
                    time.sleep(.05)
                else:
                    pytest.fail("socket-only workbench did not start")
                subprocess.run([sys.executable, "-B", "-m", "jt.workbench.production", "healthcheck"],
                               env=env, check=True, timeout=5)
                assert path.stat().st_mode & 0o777 == 0o660
                health = unix_request(path, HEALTH_HOST, "/healthz")
                assert health.startswith("http/1.1 200 ")
                login = unix_request(path, host, "/login", proto=("https",))
                assert login.startswith("http/1.1 200 ")
                assert "strict-transport-security: max-age=31536000" in login
                assert "frame-ancestors 'none'" in login and "default-src 'none'" in login
                assert "x-robots-tag: noindex" in login and "x-content-type-options: nosniff" in login
                assert "secure" in login and "httponly" in login and "samesite=strict" in login
                # OW1 (#3565): synthetic demo pages are hidden in production mode by default.
                for demo_path in ("/queue", "/queue/alerts", "/cases", "/operations"):
                    assert unix_request(path, host, demo_path, proto=("https",)).startswith("http/1.1 404 ")
                # Persisted Picks CMS and read-only official facts dashboard ARE mounted.
                for prod_path in ("/admin/picks", "/admin/facts"):
                    anon_prod = unix_request(path, host, prod_path, proto=("https",))
                    assert anon_prod.startswith("http/1.1 303 ") and "location: /login" in anon_prod
                assert unix_request(path, host, "/healthz", proto=("https",)).startswith("http/1.1 404 ")
                for claimed in ((), ("http",), ("https", "http"), ("https", "https")):
                    assert unix_request(path, host, "/login", proto=claimed).startswith("http/1.1 400 ")
                assert unix_request(path, "outside.example", "/login", proto=("https",)).startswith("http/1.1 400 ")
                assert unix_request(path, host, "/bootstrap-admin", proto=("https",)).startswith("http/1.1 404 ")
                with psycopg.connect(runtime) as db:
                    assert db.execute("SELECT count(*) FROM jt_workbench.signals").fetchone() == (0,)
                store = PostgresStore(runtime)
                token = new_token()
                with store.locked():
                    assert all(event.action != AuditAction.DECIDE for event in store.audit_events())
                    store.save_account(Account("synthetic-content", Role.CONTENT))
                    now = store.clock()
                    store.save_session(token_digest(token),
                                       Session("synthetic-content", Role.CONTENT, new_token(), now + 600, now + 600))
                picks_html = unix_request(path, host, "/admin/picks", proto=("https",), session_token=token, body=True)
                assert "分店核实与纠错工作台" in picks_html and "pl_bj_huaerdaofu" in picks_html
                facts_html = unix_request(path, host, "/admin/facts", proto=("https",), session_token=token, body=True)
                assert "官方事实保鲜看板" in facts_html and "card_reviews.v1.json" in facts_html
                assert unix_request(path, host, "/cases", proto=("https",), session_token=token).startswith("http/1.1 404 ")
            finally:
                server.terminate()
                server.wait(timeout=8)
        assert not path.exists()


def test_tcp_peer_cannot_claim_caddy_or_local_health():
    app = create_app(Auth(MemoryStore()), proxy=ProxyEntry("jtadmin.go2china.space", lambda: None))
    with TestClient(app, base_url="http://jtadmin.go2china.space", follow_redirects=False) as browser:
        assert browser.get("/login", headers={"X-Forwarded-Proto": "https"}).status_code == 400
        assert browser.get("/healthz", headers={"Host": HEALTH_HOST}).status_code == 400
        assert browser.get("https://jtadmin.go2china.space/login").status_code == 400


def test_socket_ownership_conflict_and_restart():
    with TemporaryDirectory(prefix="jt-owned-http-", dir="/tmp") as directory:
        tmp_path = Path(directory)
        path = tmp_path / "http.sock"
        tmp_path.chmod(0o777)
        with pytest.raises(RuntimeError, match="directory"):
            with production.private_listener(path):
                pass
        tmp_path.chmod(0o750)
        path.write_text("retained")
        with pytest.raises(RuntimeError, match="occupied"):
            with production.private_listener(path):
                pass
        assert path.read_text() == "retained"
        path.unlink()
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stale:
            stale.bind(str(path))
        with production.private_listener(path):
            with pytest.raises(BlockingIOError):
                with production.private_listener(path):
                    pass
        assert not path.exists()



def test_case_audit_migrates_from_v1_and_remains_append_only(database):
    owner, runtime = database
    migration = Path(__file__).resolve().parents[1] / "migrations" / "001_up.sql"
    with psycopg.connect(owner) as db:
        db.execute(migration.read_text())
    with psycopg.connect(runtime) as db:
        db.execute("INSERT INTO jt_workbench.audit (timestamp, action, result) VALUES (1, 'login_failed', 'denied')")
    migrate(owner)
    migrate(owner)
    store = PostgresStore(runtime)
    store.check_ready()
    identifier = "654193d5-88f3-4e8b-ab21-e88630eaf7a8"
    detail = CaseAuditDetail("confirm", "draft_itinerary_change", 3, "customer_consent_required")
    with store.locked():
        store.append_audit(AuditEvent(NOW, AuditAction.DECIDE, case_id=identifier,
                                      result=AuditResult.DENIED, case_detail=detail))
    reopened = PostgresStore(runtime)
    with reopened.locked():
        old, current = reopened.audit_events()
        assert old.action == AuditAction.LOGIN_FAILED and old.case_detail is None
        assert current.case_id == identifier and current.case_detail == detail
    with psycopg.connect(runtime, autocommit=True) as db:
        assert db.execute("SELECT version FROM jt_workbench.schema_version").fetchall() == [(1,)]
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute("UPDATE jt_workbench.audit SET case_action = 'advance'")
    with pytest.raises(psycopg.errors.RaiseException, match="populated"):
        migrate(owner, down=True)
    reopened.check_ready()


def test_upgrade_retires_half_finished_accounts_and_first_admin_command(database, monkeypatch, capsys):
    owner, runtime = database
    # Model an upgrade from the TOTP workbench (schema 3) that already had durable records.
    migrations = Path(__file__).resolve().parents[1] / "migrations"
    with psycopg.connect(owner) as db:
        for version in (1, 2, 3):
            db.execute((migrations / f"{version:03}_up.sql").read_text())
        legacy = PasswordHash.make(PASSWORD)
        db.execute("""INSERT INTO jt_workbench.accounts (username, role, last_totp_step, setup_digest, setup_expires, enabled)
                      VALUES ('jtadmin', 'admin', -1, %s, 99, true), ('unused-draft', 'reviewer', -1, NULL, NULL, true)""",
                   (bytes(32),))
        db.execute("""INSERT INTO jt_workbench.accounts (username, role, password_salt, password_digest, totp_seed,
                          last_totp_step, enabled) VALUES ('old-reviewer', 'reviewer', %s, %s, %s, 7, true)""",
                   (legacy.salt, legacy.digest, bytes(20)))
        db.execute("INSERT INTO jt_workbench.audit (timestamp, action, result, staff_target) "
                   "VALUES (1, 'account_created', 'success', 'jtadmin')")
    migrate(owner)
    migrate(owner)
    store = PostgresStore(runtime)
    store.check_ready()
    with store.locked():
        accounts = {account.username: account for account in store.accounts()}
        assert set(accounts) == {"jtadmin", "old-reviewer"}
        assert not accounts["jtadmin"].enabled and accounts["jtadmin"].password is None
        assert accounts["old-reviewer"].enabled
    with psycopg.connect(owner) as db:
        assert db.execute("""SELECT count(*) FROM jt_workbench.accounts
                             WHERE totp_seed IS NOT NULL OR setup_digest IS NOT NULL OR last_totp_step <> -1""").fetchone() == (0,)
    assert account_auth(store).login("old-reviewer", PASSWORD)
    assert account_auth(store).login("jtadmin", PASSWORD) is None

    monkeypatch.setenv(production.DATABASE_VARIABLE, runtime)
    monkeypatch.setattr(sys, "argv", ["production", "bootstrap-admin", "--username", "jtcao01"])
    monkeypatch.setattr(local_cli.sys.stdin, "isatty", lambda: False)
    with pytest.raises(SystemExit) as non_interactive:
        production.main()
    assert non_interactive.value.code == 2
    with store.locked():
        assert not any(account.username == "jtcao01" for account in store.accounts())
    monkeypatch.setattr(local_cli.sys.stdin, "isatty", lambda: True)
    inputs = iter(("a different long password", "typo in the confirmation"))
    monkeypatch.setattr(local_cli, "getpass", lambda _prompt: next(inputs))
    with pytest.raises(SystemExit) as mismatch:
        production.main()
    assert mismatch.value.code == 2
    inputs = iter(("a first administrator password", "a first administrator password"))
    production.main()
    output = capsys.readouterr()
    assert "jtcao01" in output.out and "first administrator password" not in output.out + output.err
    auth = Auth(store, clock=store.clock, monotonic=store.clock)
    assert auth.login("jtcao01", "a first administrator password")
    inputs = iter(("a first administrator password", "a first administrator password"))
    with pytest.raises(SystemExit) as already_configured:
        production.main()
    assert already_configured.value.code == 2

    detail = OperationsAuditDetail("request:accepted", "sr_demo_01")
    with store.locked():
        store.append_audit(AuditEvent(store.clock(), AuditAction.DECIDE, "jtcao01", operations_detail=detail))
    reopened = PostgresStore(runtime)
    with reopened.locked():
        assert reopened.audit_events()[-1].operations_detail == detail
    with psycopg.connect(runtime, autocommit=True) as db:
        assert db.execute("SELECT version FROM jt_workbench.case_audit_version").fetchall() == [(2,)]
        assert db.execute("SELECT version FROM jt_workbench.password_auth_version").fetchall() == [(4,)]
        assert db.execute("SELECT version FROM jt_workbench.beta_roster_audit_version").fetchall() == [(5,)]
        assert db.execute("SELECT version FROM jt_workbench.signin_admin_audit_version").fetchall() == [(6,)]
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute("UPDATE jt_workbench.audit SET operations_action = 'request:completed'")


def test_beta_roster_audit_migration_rolls_back_one_step_and_reapplies(database):
    store, runtime = prepare(database)
    owner, _ = database
    with store.locked():
        store.append_audit(AuditEvent(NOW, AuditAction.BETA_ROSTER_EXPORT, ADMIN))
    with psycopg.connect(runtime, autocommit=True) as db:
        assert db.execute("SELECT version FROM jt_workbench.beta_roster_audit_version").fetchall() == [(5,)]
    # Steps count from the newest migration: 011, 010, 009, 008, 007, 006 first, then 005. The batch runs in one transaction.
    with pytest.raises(psycopg.errors.RaiseException, match="beta roster"):
        migrate(owner, down=True, steps=7)
    PostgresStore(runtime).check_ready()
    with psycopg.connect(owner, autocommit=True) as db:
        db.execute("DELETE FROM jt_workbench.audit WHERE action = 'beta_roster_export'")
    migrate(owner, down=True, steps=7)
    with pytest.raises(RuntimeError, match="schema version"):
        PostgresStore(runtime).check_ready()
    with psycopg.connect(runtime, autocommit=True) as db:
        assert db.execute("SELECT to_regclass('jt_workbench.beta_roster_audit_version')").fetchone() == (None,)
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute("INSERT INTO jt_workbench.audit (timestamp, action, result) "
                       "VALUES (0, 'beta_roster_export', 'success')")
        db.execute("INSERT INTO jt_workbench.audit (timestamp, action, result) VALUES (0, 'password_reset', 'success')")
    migrate(owner)
    migrate(owner)
    PostgresStore(runtime).check_ready()
    with store.locked():
        store.append_audit(AuditEvent(NOW, AuditAction.BETA_ROSTER_EXPORT, ADMIN))
        assert store.audit_events()[-1].action is AuditAction.BETA_ROSTER_EXPORT


def test_password_auth_migration_rolls_back_one_step_and_reapplies(database):
    store, runtime = prepare(database)
    owner, _ = database
    with store.locked():
        store.append_audit(AuditEvent(NOW, AuditAction.PASSWORD_RESET, ADMIN, staff_target=ADMIN))
    # Steps count from the newest migration: 011, 010, 009, 008, 007, 006, 005, then 004. They run in one transaction.
    with pytest.raises(psycopg.errors.RaiseException, match="narrow"):
        migrate(owner, down=True, steps=8)
    PostgresStore(runtime).check_ready()
    with psycopg.connect(owner, autocommit=True) as db:
        db.execute("DELETE FROM jt_workbench.audit WHERE action = 'password_reset'")
    migrate(owner, down=True, steps=8)
    with pytest.raises(RuntimeError, match="schema version"):
        PostgresStore(runtime).check_ready()
    with psycopg.connect(runtime, autocommit=True) as db:
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute("INSERT INTO jt_workbench.audit (timestamp, action, result) VALUES (0, 'password_reset', 'success')")
    migrate(owner)
    PostgresStore(runtime).check_ready()
    assert account_auth(store).login(ADMIN, PASSWORD)


def test_signin_admin_audit_keeps_only_an_account_number_and_rolls_back_one_step(database):
    # #1883 user admin P2/P3 (migration 006): the target is a 12-character pool account, writes keep their reason.
    store, runtime = prepare(database)
    owner, _ = database
    with store.locked():
        store.append_audit(AuditEvent(NOW, AuditAction.SIGNIN_USER_LOOKUP, ADMIN, signin_account="a1b2c3d4e5f6"))
        store.append_audit(AuditEvent(NOW, AuditAction.SIGNIN_USER_LOOKUP, ADMIN, result=AuditResult.DENIED))
        store.append_audit(AuditEvent(NOW, AuditAction.SIGNIN_ACCOUNT_SUSPENDED, ADMIN, signin_account="a1b2c3d4e5f6",
                                      signin_reason="测试者要求暂停"))
        store.append_audit(AuditEvent(NOW, AuditAction.SIGNIN_SESSIONS_REVOKED, ADMIN, result=AuditResult.DENIED,
                                      signin_account="a1b2c3d4e5f6"))
    reopened = PostgresStore(runtime)
    with reopened.locked():
        events = reopened.audit_events()[-4:]
    assert [(event.signin_account, event.signin_reason) for event in events] == [
        ("a1b2c3d4e5f6", None), (None, None), ("a1b2c3d4e5f6", "测试者要求暂停"), ("a1b2c3d4e5f6", None)]
    insert = ("INSERT INTO jt_workbench.audit (timestamp, action, result, signin_account, signin_reason) "
              "VALUES (0, %s, %s, %s, %s)")
    with psycopg.connect(runtime, autocommit=True) as db:
        for row in (("signin_user_lookup", "success", "traveller@example.test", None),
                    ("signin_user_lookup", "success", "a1b2c3d4e5f6", "reason"),
                    ("signin_account_suspended", "success", "a1b2c3d4e5f6", None),
                    ("signin_account_resumed", "success", None, "reason"),
                    ("signin_account_resumed", "success", "a1b2c3d4e5f6", "x" * 201),
                    ("signin_account_resumed", "success", "a1b2c3d4e5f6", ""),
                    ("view", "success", "a1b2c3d4e5f6", None),
                    ("decide", "success", None, "reason")):
            with pytest.raises(psycopg.errors.CheckViolation):
                db.execute(insert, row)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute("UPDATE jt_workbench.audit SET signin_reason = 'changed'")
    with pytest.raises(psycopg.errors.RaiseException, match="formal sign-in"):
        migrate(owner, down=True, steps=6)
    PostgresStore(runtime).check_ready()
    with psycopg.connect(owner, autocommit=True) as db:
        db.execute("DELETE FROM jt_workbench.audit WHERE action LIKE 'signin\\_%'")
    migrate(owner, down=True, steps=6)
    with pytest.raises(RuntimeError, match="schema version"):
        PostgresStore(runtime).check_ready()
    with psycopg.connect(runtime, autocommit=True) as db:
        assert db.execute("SELECT to_regclass('jt_workbench.signin_admin_audit_version')").fetchone() == (None,)
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute("INSERT INTO jt_workbench.audit (timestamp, action, result) VALUES (0, 'signin_user_lookup', 'success')")
    migrate(owner)
    migrate(owner)
    PostgresStore(runtime).check_ready()


def test_ow1_picks_and_rbac_migration_roundtrip_and_runtime_grants(database):
    from jt.workbench.picks_store import PicksStore
    from jt.workbench import picks_protocol as proto

    store, runtime = prepare(database)
    owner, _ = database
    with psycopg.connect(runtime, autocommit=True) as db:
        assert db.execute("SELECT version FROM jt_workbench.workbench_v2_ow1_version").fetchall() == [(7,)]
        for tbl in ("jt_workbench.picks_snapshots", "jt_workbench.picks_audit"):
            for stmt in (f"UPDATE {tbl} SET city = 'x'", f"DELETE FROM {tbl}", f"TRUNCATE {tbl}"):
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    db.execute(stmt)
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute(
                "INSERT INTO jt_workbench.accounts (username, role, last_totp_step, enabled) "
                "VALUES ('bad-role', 'superadmin', -1, true)"
            )
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute(
                "INSERT INTO jt_workbench.audit (timestamp, action, result, picks_ref, picks_reason) "
                "VALUES (0, 'picks_revoke', 'success', 'beijing:pl_bj_huaerdaofu', NULL)"
            )
    with psycopg.connect(owner, autocommit=True) as db:
        db.execute("GRANT UPDATE (note) ON jt_workbench.picks_audit TO jt_workbench_runtime")
        with pytest.raises(RuntimeError, match="picks append-only grants"):
            PostgresStore(runtime).check_ready()
        db.execute("REVOKE UPDATE (note) ON jt_workbench.picks_audit FROM jt_workbench_runtime")

    # Empty v10 + v9 + v8 + v7 rollback and idempotent reapply.
    migrate(owner, down=True, steps=4)
    with pytest.raises(RuntimeError, match="schema version"):
        PostgresStore(runtime).check_ready()
    migrate(owner)
    migrate(owner)
    PostgresStore(runtime).check_ready()

    # Persist all 5 OW1 roles + full dual-review Picks CMS lifecycle across restarts.
    author_name = "content-author"
    reviewer_name = "content-reviewer"
    with store.locked():
        for name, role in (
            (author_name, Role.CONTENT),
            (reviewer_name, Role.ADMIN),
            ("ops-user", Role.OPS),
            ("support-user", Role.SUPPORT),
            ("auditor-user", Role.AUDITOR),
        ):
            store.save_account(Account(name, role, PasswordHash.make(PASSWORD)))

    auth = account_auth(store, 1_797_928_000)
    author_tok = auth.login(author_name, PASSWORD)
    reviewer_tok = auth.login(reviewer_name, PASSWORD)
    author_csrf = auth.require_session(author_tok).csrf
    reviewer_csrf = auth.require_session(reviewer_tok).csrf
    picks = PicksStore(pg=store)

    # DB-level four-eyes check rejects author == reviewer even if someone writes SQL directly.
    with psycopg.connect(runtime, autocommit=True) as db:
        db.execute("INSERT INTO jt_workbench.picks_city_state VALUES ('beijing', 0, 1)")
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute(
                "INSERT INTO jt_workbench.picks_snapshots "
                "(city, revision, generated_on, payload_sha256, overlay_bytes, author, reviewer, published_at, kind, place_id) "
                "VALUES ('beijing', 1, '2026-12-22', %s, %s, %s, %s, 1, 'editorial', 'pl_bj_huaerdaofu')",
                ("a" * 64, b"{}", author_name, author_name),
            )

    req = picks.propose_editorial(
        auth, author_tok, author_csrf,
        place_id="pl_bj_huaerdaofu", expected_revision=0,
        editorial_recommended=True, editorial_reason="Walkable Wangfujing branch",
    )
    # Self-approval raises AccessDenied AND commits the denied audit record in PG.
    with pytest.raises(AccessDenied):
        picks.approve_request(auth, author_tok, author_csrf, request_id=req.request_id, digest=req.digest)
    with store.locked():
        assert any(
            ev.action is AuditAction.PICKS_PUBLISH
            and ev.result is AuditResult.DENIED
            and ev.actor == author_name
            for ev in store.audit_events()
        )

    snap1 = picks.approve_request(auth, reviewer_tok, reviewer_csrf, request_id=req.request_id, digest=req.digest)
    assert snap1.revision == 1

    # Reopen store + PicksStore on a fresh connection: everything persists!
    reopened_store = PostgresStore(runtime)
    reopened_auth = account_auth(reopened_store, 1_797_928_060)
    reopened_picks = PicksStore(pg=reopened_store)
    exported = reopened_picks.export_unsigned(reopened_auth, reviewer_tok, "beijing")
    assert exported.revision == 1 and exported.overlay_bytes == snap1.overlay_bytes
    parsed = proto.validate_overlay(exported.overlay_bytes, city="beijing")
    assert parsed["entries"]["pl_bj_huaerdaofu"]["editorial_recommended"] is True

    # Publish fact -> create correction ticket -> revoke with required reason -> survives reopen.
    fact_req = reopened_picks.propose_fact(
        reopened_auth, author_tok, author_csrf,
        place_id="pl_bj_huaerdaofu", expected_revision=1,
        fact_key="english_front_desk", status="satisfied",
        hours="24h", reason="Called desk", verified_on="2026-12-22",
        review_due_on="2027-01-21", source_url="https://example.com/bj",
    )
    snap2 = reopened_picks.approve_request(
        reopened_auth, reviewer_tok, reviewer_csrf, request_id=fact_req.request_id, digest=fact_req.digest,
    )
    assert snap2.revision == 2

    ticket = reopened_picks.create_correction_ticket(
        reopened_auth, author_tok, author_csrf,
        place_id="pl_bj_huaerdaofu", fact_key="english_front_desk",
        summary="Night shift English unavailable",
    )
    rev_req = reopened_picks.propose_revoke_ticket(
        reopened_auth, author_tok, author_csrf,
        ticket_id=ticket.ticket_id, expected_revision=2,
        revoked_reason="Confirmed by callback",
    )
    snap3 = reopened_picks.approve_request(
        reopened_auth, reviewer_tok, reviewer_csrf, request_id=rev_req.request_id, digest=rev_req.digest,
    )
    assert snap3.revision == 3
    parsed3 = proto.validate_overlay(snap3.overlay_bytes, city="beijing")
    assert parsed3["entries"]["pl_bj_huaerdaofu"]["facts"]["english_front_desk"] == {
        "status": "unknown", "verified_on": None, "review_due_on": None,
    }
    assert b"Confirmed by callback" not in snap3.overlay_bytes

    # Rollback refuses while OW1 roles and Picks rows exist.
    with pytest.raises(psycopg.errors.RaiseException, match="OW1 role"):
        migrate(owner, down=True, steps=5)


def test_ow2_migration_008_roundtrip_grants_and_early_access_privacy(database):
    from jt.workbench import early_access

    store, runtime = prepare(database)
    owner, _ = database
    with psycopg.connect(runtime, autocommit=True) as db:
        assert db.execute("SELECT version FROM jt_workbench.workbench_v2_ow2_version").fetchall() == [(8,)]
        # Closed picks_audit.action CHECK rejects unknown actions.
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute(
                "INSERT INTO jt_workbench.picks_audit (timestamp, actor, action, city) "
                "VALUES (0, %s, 'bogus_action', 'beijing')",
                (ADMIN,),
            )
        # Runtime cannot update immutable columns on Picks workflow tables.
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute("UPDATE jt_workbench.picks_change_requests SET author = 'evil'")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute("UPDATE jt_workbench.picks_correction_tickets SET summary = 'tampered'")
        # Early Access audit is strictly append-only.
        for stmt in (
            "UPDATE jt_workbench.early_access_audit SET outcome = 'denied'",
            "DELETE FROM jt_workbench.early_access_audit",
            "TRUNCATE jt_workbench.early_access_audit",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute(stmt)
        # Early Access requests disallow updating immutable PII-adjacent columns.
        for col in ("email_mask", "email_hmac", "applicant_name", "consent_abroad"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute(f"UPDATE jt_workbench.early_access_requests SET {col} = {col}")
        # Check constraints reject plaintext email mask, consent=false, bad ref_channel, fake approval.
        base = (
            "INSERT INTO jt_workbench.early_access_requests "
            "(request_id, email_mask, email_hmac, applicant_name, source_label, ref_channel, "
            "consent_abroad, status, created_at, reviewed_by, reviewed_at, allowlist_ref, invite_status) "
            "VALUES (%s, %s, %s, 'A', 'Search', %s, %s, %s, 1, %s, %s, %s, %s)"
        )
        for vals in (
            ("1" * 32, "alice@example.com", "a" * 64, "google", True, "pending", None, None, None, "not_sent"),
            ("2" * 32, "a***@example.com", "b" * 64, "google", False, "pending", None, None, None, "not_sent"),
            ("3" * 32, "a***@example.com", "c" * 64, "tiktok", True, "pending", None, None, None, "not_sent"),
            ("4" * 32, "a***@example.com", "d" * 64, "google", True, "approved", ADMIN, 2, None, "sent"),
        ):
            with pytest.raises(psycopg.errors.CheckViolation):
                db.execute(base, vals)
        # Global audit rejects '@' in early_access_ref and reasonless reject.
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute(
                "INSERT INTO jt_workbench.audit (timestamp, action, result, early_access_ref) "
                "VALUES (0, 'early_access_enqueue', 'success', 'alice@example.com')"
            )
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute(
                "INSERT INTO jt_workbench.audit (timestamp, action, result, early_access_ref, early_access_reason) "
                "VALUES (0, 'early_access_reject', 'success', %s, NULL)",
                ("5" * 32,),
            )

    # check_ready catches unsafe grants on early_access_audit or picks_change_requests.
    with psycopg.connect(owner, autocommit=True) as db:
        db.execute("GRANT UPDATE (note) ON jt_workbench.early_access_audit TO jt_workbench_runtime")
        with pytest.raises(RuntimeError, match="append-only grants"):
            PostgresStore(runtime).check_ready()
        db.execute("REVOKE UPDATE (note) ON jt_workbench.early_access_audit FROM jt_workbench_runtime")
        db.execute("GRANT UPDATE (author) ON jt_workbench.picks_change_requests TO jt_workbench_runtime")
        with pytest.raises(RuntimeError, match="workflow column grants"):
            PostgresStore(runtime).check_ready()
        db.execute("REVOKE UPDATE (author) ON jt_workbench.picks_change_requests FROM jt_workbench_runtime")

    # Empty v11/v10/v9/v8 rollback to v7 and idempotent reapply.
    migrate(owner, down=True, steps=4)
    with pytest.raises(RuntimeError, match="schema version"):
        PostgresStore(runtime).check_ready()
    migrate(owner)
    migrate(owner)
    PostgresStore(runtime).check_ready()

    # Full PG Early Access lifecycle persists across reopen with zero plaintext email.
    auth = account_auth(store, 1_798_000_000)
    ea_store = early_access.EarlyAccessStore(pg=store)
    key = b"k" * 32
    lead = early_access.validate_lead({
        "name": "Carol",
        "email": "Carol@Example.Net",
        "source": "Reddit",
        "refChannel": "chatgpt",
        "country": "Canada",
        "when": "3–6 months",
        "dest": ["Beijing"],
        "needs": ["Payments"],
        "consentAbroad": True,
    }, key)
    rec, created = ea_store.enqueue(auth, lead, actor=None)
    assert created is True
    rec_dup, created_dup = ea_store.enqueue(auth, lead, actor=None)
    assert created_dup is False and rec_dup.request_id == rec.request_id

    ea_store.reject(auth, ADMIN, rec.request_id, "duplicate of dave@example.net")
    reopened = early_access.EarlyAccessStore(pg=PostgresStore(runtime))
    with store.locked():
        pass
    reopened_store = PostgresStore(runtime)
    reopened_ea = early_access.EarlyAccessStore(pg=reopened_store)
    with reopened_store.locked():
        fetched = reopened_ea.get(rec.request_id)
        events = reopened_store.audit_events()
    assert fetched is not None and fetched.status == "rejected"
    assert fetched.email_mask == "c***@example.net"
    assert "carol@example.net" not in repr(fetched).lower()
    assert "dave@example.net" not in repr(fetched).lower()
    assert "dave@example.net" not in repr(events).lower()
    assert any(ev.action is AuditAction.EARLY_ACCESS_REJECT for ev in events)
    del reopened

    # Rollback refuses while Early Access rows exist.
    with pytest.raises(psycopg.errors.RaiseException, match="Early Access"):
        migrate(owner, down=True, steps=4)


def test_ow3_migration_009_roundtrip_grants_and_denial_audits_persist(database):
    from jt.workbench import feedback_client, hot_switch_client

    store, runtime = prepare(database)
    owner, _ = database
    second_admin = "second-admin"
    ops_user = "ops-user"
    with store.locked():
        auth = account_auth(store, 1_799_000_000)
        store.save_account(Account(second_admin, Role.ADMIN, PasswordHash.make(PASSWORD)))
        store.save_account(Account(ops_user, Role.OPS, PasswordHash.make(PASSWORD)))

    with psycopg.connect(runtime, autocommit=True) as db:
        assert db.execute("SELECT version FROM jt_workbench.workbench_v2_ow3_version").fetchall() == [(9,)]
        # Append-only feedback_audit and switch_audit forbid UPDATE/DELETE/TRUNCATE.
        for tbl, stmt in (
            ("feedback_audit", "UPDATE jt_workbench.feedback_audit SET outcome = 'denied'"),
            ("feedback_audit", "DELETE FROM jt_workbench.feedback_audit"),
            ("feedback_audit", "TRUNCATE jt_workbench.feedback_audit"),
            ("switch_audit", "UPDATE jt_workbench.switch_audit SET outcome = 'denied'"),
            ("switch_audit", "DELETE FROM jt_workbench.switch_audit"),
            ("switch_audit", "TRUNCATE jt_workbench.switch_audit"),
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute(stmt)
        # Runtime cannot update immutable columns on switch_change_requests.
        for col in ("request_id", "switch_key", "before_value", "target_value", "baseline_sha256", "reason", "author"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute(f"UPDATE jt_workbench.switch_change_requests SET {col} = {col}")
        # DB CHECK: successful export_badcase MUST have consent_verified = true.
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute(
                "INSERT INTO jt_workbench.feedback_audit "
                "(timestamp, actor, action, feedback_ref, consent_verified, failure_tag, outcome) "
                "VALUES (0, %s, 'export_badcase', %s, false, 'hallucination', 'success')",
                (ADMIN, "a" * 32),
            )
        # DB CHECK: feedback_ref rejects '@' (no plaintext email).
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute(
                "INSERT INTO jt_workbench.audit (timestamp, action, actor, result, feedback_ref) "
                "VALUES (0, 'feedback_view', %s, 'success', 'alice@example.com')",
                (ADMIN,),
            )
        # DB CHECK: switch_change_requests enforces reviewer <> author and readback_verified on applied.
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute(
                "INSERT INTO jt_workbench.switch_change_requests "
                "(request_id, switch_key, target_value, baseline_sha256, reason, author, created_at, "
                "state, reviewer, reviewed_at) "
                "VALUES (%s, 'CJ_LIO_CARDS', 'on', %s, 'test', %s, 1, 'approved', %s, 2)",
                ("1" * 32, "a" * 64, ADMIN, ADMIN),
            )
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute(
                "INSERT INTO jt_workbench.switch_change_requests "
                "(request_id, switch_key, target_value, baseline_sha256, reason, author, created_at, "
                "state, reviewer, reviewed_at, applied_by, applied_at, applied_sha256, readback_verified) "
                "VALUES (%s, 'CJ_LIO_CARDS', 'on', %s, 'test', %s, 1, 'applied', %s, 2, %s, 3, %s, false)",
                ("2" * 32, "a" * 64, ADMIN, second_admin, second_admin, "b" * 64),
            )

    # check_ready catches unsafe grants on feedback_audit, switch_audit, and switch_change_requests.
    with psycopg.connect(owner, autocommit=True) as db:
        for grant, revoke, msg in (
            ("GRANT UPDATE (note) ON jt_workbench.feedback_audit TO jt_workbench_runtime",
             "REVOKE UPDATE (note) ON jt_workbench.feedback_audit FROM jt_workbench_runtime",
             "append-only grants"),
            ("GRANT UPDATE (reason) ON jt_workbench.switch_audit TO jt_workbench_runtime",
             "REVOKE UPDATE (reason) ON jt_workbench.switch_audit FROM jt_workbench_runtime",
             "append-only grants"),
            ("GRANT UPDATE (author) ON jt_workbench.switch_change_requests TO jt_workbench_runtime",
             "REVOKE UPDATE (author) ON jt_workbench.switch_change_requests FROM jt_workbench_runtime",
             "workflow column grants"),
        ):
            db.execute(grant)
            with pytest.raises(RuntimeError, match=msg):
                PostgresStore(runtime).check_ready()
            db.execute(revoke)

    # Empty v11/v10/v9 rollback to v8 and idempotent reapply.
    migrate(owner, down=True, steps=3)
    with pytest.raises(RuntimeError, match="schema version"):
        PostgresStore(runtime).check_ready()
    migrate(owner)
    migrate(owner)
    PostgresStore(runtime).check_ready()

    # Transaction audit rule verification on REAL PostgreSQL 17:
    # Denial audits MUST commit before exceptions propagate!
    auth = account_auth(store, 1_799_000_000)
    sw_store = hot_switch_client.HotSwitchStore(pg=store)
    fb_store = feedback_client.FeedbackAuditStore(pg=store)

    # 1. Hot-switch create_request with client=None raises HotSwitchUnavailable AND commits DENIED audit.
    with pytest.raises(hot_switch_client.HotSwitchUnavailable):
        sw_store.create_request(
            auth, ADMIN, switch_key="CJ_LIO_CARDS", target_value="on", reason="pilot test", client=None,
        )
    # 2. Hot-switch kill_switch with disallowed role raises AccessDenied AND commits DENIED audit.
    with store.locked():
        store.save_account(Account("viewer-x", Role.AUDITOR, PasswordHash.make(PASSWORD)))
    with pytest.raises(AccessDenied):
        sw_store.execute_kill_switch(
            auth, "viewer-x", Role.AUDITOR, switch_key="CJ_LIO_CARDS", reason="bad role", client=None,
        )
    # 3. Seed a pending request and prove self-approval (four-eyes) denial commits in PG 17!
    req_id = "f" * 32
    with store.locked():
        store.ow3_connection().execute(
            "INSERT INTO jt_workbench.switch_change_requests "
            "(request_id, switch_key, before_value, target_value, baseline_sha256, reason, author, created_at, state) "
            "VALUES (%s, 'CJ_LIO_CARDS', 'off', 'on', %s, 'rollout', %s, 1799000000, 'pending')",
            (req_id, "0" * 64, ADMIN),
        )
    with pytest.raises(AccessDenied):
        sw_store.decide_request(auth, ADMIN, req_id, "approve", "trying self approve")
    # 4. Feedback export denial via HTTP route commits DENIED audit in PG 17!
    app = create_app(auth, feedback_audit_store=fb_store, hot_switch_store=sw_store, demo_routes=False)
    with TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}, follow_redirects=False) as client:
        tok_aud = new_token()
        csrf_aud = new_token()
        with store.locked():
            store.save_account(Account("auditor-pg", Role.AUDITOR, PasswordHash.make(PASSWORD)))
            store.save_session(token_digest(tok_aud), Session("auditor-pg", Role.AUDITOR, csrf_aud, 1_799_007_200, 1_799_000_900))
        client.cookies.set(SESSION_COOKIE, tok_aud)
        res = client.post(
            f"/admin/feedback/{'c' * 32}/export",
            data={"failure_tag": "hallucination", "note": "unauthorized attempt", "confirm": "1", "csrf": csrf_aud},
        )
        assert res.status_code == 403
        # Auth-before-path-ID-format check: malformed ID returns 401 when unauthenticated, 400 when authenticated.
        client.cookies.clear()
        assert client.get("/admin/feedback/not-a-valid-hex").status_code == 401

    # 5. Migration 009 CHECK allows 'reload_failed' in switch_audit and 'apply_failed' in switch_change_requests.
    with store.locked():
        store.ow3_connection().execute(
            "UPDATE jt_workbench.switch_change_requests "
            "SET state = 'apply_failed', reviewer = 'viewer-x', reviewed_at = 1799000001 "
            "WHERE request_id = %s AND state = 'pending'",
            (req_id,),
        )
        store.ow3_connection().execute(
            "INSERT INTO jt_workbench.switch_audit "
            "(timestamp, actor, action, request_id, switch_key, target_value, readback_verified, outcome, reason) "
            "VALUES (1799000002, 'viewer-x', 'apply', %s, 'CJ_LIO_CARDS', 'on', true, 'reload_failed', 'sighup_reload_failed')",
            (req_id,),
        )

    # Reopen fresh runtime connection to prove every denial audit actually committed.
    reopened = PostgresStore(runtime)
    reopened_sw = hot_switch_client.HotSwitchStore(pg=reopened)
    reopened_fb = feedback_client.FeedbackAuditStore(pg=reopened)
    with reopened.locked():
        wb_audits = reopened.audit_events()
        sw_audits = reopened_sw.recent_audit(limit=50)
        fb_audits = reopened_fb.recent(limit=50)
        req_after = reopened_sw.list_requests(limit=10)
    assert any(r.request_id == req_id and r.state == "apply_failed" for r in req_after)
    assert any(
        ev.action == "apply" and ev.outcome == "reload_failed" and ev.reason == "sighup_reload_failed"
        for ev in sw_audits
    )
    assert any(
        ev.action is AuditAction.SWITCH_REQUEST_CREATE and ev.result is AuditResult.DENIED
        and ev.switch_key == "CJ_LIO_CARDS" and ev.switch_reason == "agent_not_configured"
        for ev in wb_audits
    )
    assert any(
        ev.action is AuditAction.SWITCH_REQUEST_APPROVE and ev.result is AuditResult.DENIED
        and ev.switch_key == "CJ_LIO_CARDS" and ev.switch_reason == "four_eyes_self_review_denied"
        for ev in wb_audits
    )
    assert any(
        ev.action == "approve" and ev.outcome == "denied" and ev.reason == "four_eyes_self_review_denied"
        for ev in sw_audits
    )
    assert any(
        ev.action is AuditAction.SWITCH_KILL and ev.result is AuditResult.DENIED
        and ev.switch_reason == "role_not_allowed"
        for ev in wb_audits
    )
    assert any(
        ev.action is AuditAction.FEEDBACK_EXPORT and ev.result is AuditResult.DENIED
        and ev.feedback_reason == "role_not_allowed"
        for ev in wb_audits
    )
    assert any(
        ev.action == "export_badcase" and ev.outcome == "denied" and ev.note == "role_not_allowed"
        for ev in fb_audits
    )

    # Rollback refuses while OW3 rows exist.
    with pytest.raises(psycopg.errors.RaiseException, match="OW3"):
        migrate(owner, down=True, steps=3)


def test_ow2_early_access_denial_audits_persist_in_postgres(database):
    from jt.workbench import early_access

    store, runtime = prepare(database)
    auth = account_auth(store, 1_798_000_000)
    ea_store = early_access.EarlyAccessStore(pg=store)
    key = b"r" * 32

    lead1 = early_access.validate_lead({
        "name": "Dana",
        "email": "dana@example.org",
        "source": "Search",
        "refChannel": "google",
        "consentAbroad": True,
    }, key)
    rec1, created1 = ea_store.enqueue(auth, lead1, actor=None)
    assert created1 is True

    # 1. dispatcher=None approve raises and commits DENIED + dispatch_failed audits.
    with pytest.raises(early_access.EarlyAccessUnavailable, match="dispatch_channel_not_configured"):
        ea_store.approve(auth, ADMIN, rec1.request_id, "no socket", dispatcher=None)

    reopened = PostgresStore(runtime)
    reopened_ea = early_access.EarlyAccessStore(pg=reopened)
    with reopened.locked():
        assert reopened_ea.get(rec1.request_id).status == "pending"
        wb_audits = reopened.audit_events()
        ea_audits = reopened_ea.recent_audit(limit=50)
    assert any(
        ev.action is AuditAction.EARLY_ACCESS_APPROVE and ev.result is AuditResult.DENIED
        and ev.early_access_ref == rec1.request_id
        and ev.early_access_reason == "dispatch_channel_not_configured"
        for ev in wb_audits
    )
    assert any(
        ev.action == "dispatch_failed" and ev.outcome == "unavailable" and ev.request_id == rec1.request_id
        for ev in ea_audits
    )

    # 2. First reject succeeds; duplicate reject and approve-after-reject raise AND commit denial audits.
    ea_store.reject(auth, ADMIN, rec1.request_id, "not eligible")
    with pytest.raises(early_access.EarlyAccessConflict, match="already_reviewed"):
        ea_store.reject(auth, ADMIN, rec1.request_id, "duplicate reject")
    with pytest.raises(early_access.EarlyAccessConflict, match="already_reviewed"):
        ea_store.approve(auth, ADMIN, rec1.request_id, "approve after reject", dispatcher=None)

    with reopened.locked():
        wb_audits = reopened.audit_events()
        ea_audits = reopened_ea.recent_audit(limit=50)
    assert any(
        ev.action is AuditAction.EARLY_ACCESS_REJECT and ev.result is AuditResult.DENIED
        and ev.early_access_ref == rec1.request_id
        and ev.early_access_reason == "already_decided"
        for ev in wb_audits
    )
    assert any(
        ev.action == "reject" and ev.outcome == "denied"
        and ev.request_id == rec1.request_id and ev.note == "already_decided"
        for ev in ea_audits
    )
    assert any(
        ev.action is AuditAction.EARLY_ACCESS_APPROVE and ev.result is AuditResult.DENIED
        and ev.early_access_ref == rec1.request_id
        and ev.early_access_reason == "already_decided"
        for ev in wb_audits
    )
    assert any(
        ev.action == "approve" and ev.outcome == "denied"
        and ev.request_id == rec1.request_id and ev.note == "already_decided"
        for ev in ea_audits
    )

    # 3. Phase-3 conflict during approve persists DENIED audit in both tables without overwriting decision.
    lead2 = early_access.validate_lead({
        "name": "Eli",
        "email": "eli@example.org",
        "source": "Reddit",
        "refChannel": "reddit",
        "consentAbroad": True,
    }, key)
    rec2, created2 = ea_store.enqueue(auth, lead2, actor=None)
    assert created2 is True

    class _RacingDispatcher:
        def approve(self, record, _staff):
            ea_store.reject(auth, ADMIN, record.request_id, "decided concurrently")
            return early_access.DispatchResult(allowlist_ref="wl-race-001", invite_status="sent")

    with pytest.raises(early_access.EarlyAccessConflict, match="already_reviewed"):
        ea_store.approve(auth, ADMIN, rec2.request_id, "race", dispatcher=_RacingDispatcher())

    with reopened.locked():
        fetched2 = reopened_ea.get(rec2.request_id)
        wb_audits = reopened.audit_events()
        ea_audits = reopened_ea.recent_audit(limit=50)
    assert fetched2 is not None and fetched2.status == "rejected"
    assert any(
        ev.action is AuditAction.EARLY_ACCESS_APPROVE and ev.result is AuditResult.DENIED
        and ev.early_access_ref == rec2.request_id
        and ev.early_access_reason == "already_decided"
        for ev in wb_audits
    )
    assert any(
        ev.action == "approve" and ev.outcome == "denied"
        and ev.request_id == rec2.request_id and ev.note == "already_decided"
        for ev in ea_audits
    )


def test_ow4_migration_010_roundtrip_grants_and_denial_audits_persist(database):
    from jt.workbench import billing_console, concierge_client, early_access, growth_console

    store, runtime = prepare(database)
    owner, _ = database
    second_admin = "ow4-admin-2"
    support_user = "ow4-support"
    auditor_user = "ow4-auditor"
    with store.locked():
        store.save_account(Account(second_admin, Role.ADMIN, PasswordHash.make(PASSWORD)))
        store.save_account(Account(support_user, Role.SUPPORT, PasswordHash.make(PASSWORD)))
        store.save_account(Account(auditor_user, Role.AUDITOR, PasswordHash.make(PASSWORD)))

    with psycopg.connect(runtime, autocommit=True) as db:
        assert db.execute("SELECT version FROM jt_workbench.workbench_v2_ow4_version").fetchall() == [(10,)]
        # Append-only tables reject UPDATE/DELETE/TRUNCATE.
        for tbl, stmt in (
            ("concierge_audit", "UPDATE jt_workbench.concierge_audit SET outcome = 'denied'"),
            ("concierge_audit", "DELETE FROM jt_workbench.concierge_audit"),
            ("concierge_audit", "TRUNCATE jt_workbench.concierge_audit"),
            ("growth_postcard_attributions", "UPDATE jt_workbench.growth_postcard_attributions SET postcard_code = 'SRC-XX'"),
            ("growth_postcard_attributions", "DELETE FROM jt_workbench.growth_postcard_attributions"),
            ("growth_postcard_attributions", "TRUNCATE jt_workbench.growth_postcard_attributions"),
            ("billing_audit", "UPDATE jt_workbench.billing_audit SET outcome = 'denied'"),
            ("billing_audit", "DELETE FROM jt_workbench.billing_audit"),
            ("billing_audit", "TRUNCATE jt_workbench.billing_audit"),
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute(stmt)
        # Mutable tables disallow updating immutable columns and disallow DELETE/TRUNCATE.
        for tbl, col in (
            ("growth_funnels", "page_slug"),
            ("growth_funnels", "ref_channel"),
            ("billing_promo_batches", "code_sha256"),
            ("billing_promo_batches", "code_prefix"),
            ("billing_promo_batches", "max_redemptions"),
            ("billing_refund_tickets", "account_id"),
            ("billing_refund_tickets", "author"),
            ("billing_refund_tickets", "reason"),
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute(f"UPDATE jt_workbench.{tbl} SET {col} = {col}")
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute(f"DELETE FROM jt_workbench.{tbl}")
        # DB CHECK: refund ticket enforces four-eyes reviewer <> author and forbids pending with reviewer.
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute(
                "INSERT INTO jt_workbench.billing_refund_tickets "
                "(ticket_id, account_id, order_ref_mask, product_tier, reason, author, created_at, "
                "state, reviewer, reviewed_at, review_note) "
                "VALUES (%s, 'abcd1234efgh', '****9999', 'monthly', 'test', %s, 1, 'approved', %s, 2, 'self')",
                ("1" * 32, ADMIN, ADMIN),
            )
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute(
                "INSERT INTO jt_workbench.billing_refund_tickets "
                "(ticket_id, account_id, order_ref_mask, product_tier, reason, author, created_at, "
                "state, reviewer, reviewed_at, review_note) "
                "VALUES (%s, 'abcd1234efgh', '****9999', 'monthly', 'test', %s, 1, 'pending', %s, NULL, NULL)",
                ("2" * 32, ADMIN, second_admin),
            )
        # DB CHECK: growth_funnels enforces 0 <= conversions <= clicks <= impressions & SRC-... format.
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute(
                "INSERT INTO jt_workbench.growth_funnels "
                "(day, ref_channel, page_group, page_slug, postcard_code, impressions, clicks, conversions, "
                "source_label, imported_by, imported_at) "
                "VALUES ('2026-12-23', 'google', 'tool', 'visa-free-checker', '', 10, 20, 5, 'gsc', %s, 1)",
                (ADMIN,),
            )
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute(
                "INSERT INTO jt_workbench.growth_funnels "
                "(day, ref_channel, page_group, page_slug, postcard_code, impressions, clicks, conversions, "
                "source_label, imported_by, imported_at) "
                "VALUES ('2026-12-23', 'postcard', 'postcard', 'landing', 'BAD-CODE', 10, 5, 1, 'qr', %s, 1)",
                (ADMIN,),
            )
        # DB CHECK: audit refs reject '@'.
        for stmt in (
            "INSERT INTO jt_workbench.audit (timestamp, action, actor, result, concierge_ref) "
            f"VALUES (0, 'concierge_view', '{ADMIN}', 'success', 'alice@example.com')",
            "INSERT INTO jt_workbench.audit (timestamp, action, actor, result, growth_ref) "
            f"VALUES (0, 'growth_snapshot_import', '{ADMIN}', 'success', 'alice@example.com')",
            "INSERT INTO jt_workbench.audit (timestamp, action, actor, result, billing_ref) "
            f"VALUES (0, 'billing_query', '{ADMIN}', 'success', 'alice@example.com')",
        ):
            with pytest.raises(psycopg.errors.CheckViolation):
                db.execute(stmt)

    # check_ready detects unsafe grants on OW4 tables.
    with psycopg.connect(owner, autocommit=True) as db:
        for grant, revoke, msg in (
            ("GRANT UPDATE (note) ON jt_workbench.concierge_audit TO jt_workbench_runtime",
             "REVOKE UPDATE (note) ON jt_workbench.concierge_audit FROM jt_workbench_runtime",
             "append-only grants"),
            ("GRANT UPDATE (reason) ON jt_workbench.billing_audit TO jt_workbench_runtime",
             "REVOKE UPDATE (reason) ON jt_workbench.billing_audit FROM jt_workbench_runtime",
             "append-only grants"),
            ("GRANT UPDATE (author) ON jt_workbench.billing_refund_tickets TO jt_workbench_runtime",
             "REVOKE UPDATE (author) ON jt_workbench.billing_refund_tickets FROM jt_workbench_runtime",
             "workflow column grants"),
            ("GRANT UPDATE (code_sha256) ON jt_workbench.billing_promo_batches TO jt_workbench_runtime",
             "REVOKE UPDATE (code_sha256) ON jt_workbench.billing_promo_batches FROM jt_workbench_runtime",
             "workflow column grants"),
            ("GRANT UPDATE (page_slug) ON jt_workbench.growth_funnels TO jt_workbench_runtime",
             "REVOKE UPDATE (page_slug) ON jt_workbench.growth_funnels FROM jt_workbench_runtime",
             "workflow column grants"),
        ):
            db.execute(grant)
            with pytest.raises(RuntimeError, match=msg):
                PostgresStore(runtime).check_ready()
            db.execute(revoke)

    # Empty v11/v10 rollback to v9 and idempotent reapply.
    migrate(owner, down=True, steps=2)
    with pytest.raises(RuntimeError, match="schema version"):
        PostgresStore(runtime).check_ready()
    migrate(owner)
    migrate(owner)
    PostgresStore(runtime).check_ready()

    # Real PG 17 transaction-audit persistence verification!
    auth = account_auth(store, 1_799_500_000)
    cg_audit = concierge_client.ConciergeAuditStore(pg=store)
    ea_store = early_access.EarlyAccessStore(pg=store)
    gr_store = growth_console.GrowthStore(pg=store, early_access_store=ea_store)
    bl_store = billing_console.BillingStore(pg=store)

    # 1. Billing promo creation stores hash/mask only (zero plaintext code anywhere in PG).
    secret_code = "G2CP-2026-ZZ99"
    batch = bl_store.create_promo(
        auth, ADMIN, Role.ADMIN,
        raw_code=secret_code, campaign="Launch 2026", product_tier="annual",
        max_redemptions_raw="100", reason="initial launch allocation",
    )
    # Duplicate hash raises AND commits conflict audit.
    with pytest.raises(billing_console.BillingConflict):
        bl_store.create_promo(
            auth, ADMIN, Role.ADMIN,
            raw_code=secret_code, campaign="Dup", product_tier="annual",
            max_redemptions_raw="50", reason="dup attempt",
        )
    # 2. Refund ticket creation + self-approval denial commits audit before raising!
    ticket = bl_store.create_refund_ticket(
        auth, ADMIN, Role.ADMIN,
        account_id="abcd1234efgh", order_ref_raw="2000001234567890",
        product_tier="annual", reason="double charge by mistake alice@example.org",
    )
    with pytest.raises(AccessDenied):
        bl_store.decide_refund_ticket(auth, ADMIN, Role.ADMIN, ticket.ticket_id, "approve", "self try")
    # Second admin approves cleanly.
    decided = bl_store.decide_refund_ticket(auth, second_admin, Role.ADMIN, ticket.ticket_id, "approve", "verified in ASC")
    assert decided.state == "approved"

    # 3. Growth attribution: live Early Access + SRC-... binding + coarse snapshot import.
    lead = early_access.validate_lead({
        "name": "Frank", "email": "frank@example.org", "source": "Event",
        "refChannel": "postcard", "consentAbroad": True,
    }, b"z" * 32)
    ea_rec, _ = ea_store.enqueue(auth, lead, actor=None)
    gr_store.link_postcard(auth, ADMIN, ea_rec.request_id, "SRC-GZ-CAFE01")
    with pytest.raises(growth_console.GrowthConflict):
        gr_store.link_postcard(auth, ADMIN, ea_rec.request_id, "SRC-GZ-CAFE02")
    gr_store.import_snapshots(auth, ADMIN, growth_console.validate_snapshot_batch(
        '{"rows":[{"day":"2026-12-23","ref_channel":"google","page_group":"tool",'
        '"page_slug":"visa-free-checker","postcard_code":"","impressions":200,'
        '"clicks":50,"conversions":8,"source_label":"gsc-daily"}]}'
    ))

    # 4. Concierge route denial audit commits in PG 17 + auth runs BEFORE path ID format check.
    app = create_app(
        auth, concierge_client=None, concierge_audit_store=cg_audit,
        growth_store=gr_store, billing_client=None, billing_store=bl_store, demo_routes=False,
    )
    with TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}, follow_redirects=False) as client:
        # Unauthenticated malformed ID -> 401 (auth before path validation).
        assert client.get("/admin/concierge/not-a-valid-id").status_code == 401
        tok_aud, csrf_aud = new_token(), new_token()
        with store.locked():
            store.save_session(token_digest(tok_aud), Session(auditor_user, Role.AUDITOR, csrf_aud, 1_799_507_200, 1_799_500_900))
        client.cookies.set(SESSION_COOKIE, tok_aud)
        res = client.post(
            f"/admin/concierge/sr_{'a' * 32}/transitions",
            data={
                "target": "accepted", "evidence_body": "attempt",
                "quote_amount_minor": "", "quote_instructions_en": "", "quote_instructions_zh": "",
                "escort_display_name": "", "arrival_local_time": "", "arrival_place": "",
                "csrf": csrf_aud,
            },
        )
        assert res.status_code == 403
        # Unauthenticated billing disable malformed ID -> 401.
        client.cookies.clear()
        assert client.post("/admin/billing/promos/bad-id/disable", data={"reason": "x", "csrf": "y"}).status_code == 401

    # Reopen fresh runtime connection to prove all records & denial audits committed!
    reopened = PostgresStore(runtime)
    reopened_cg = concierge_client.ConciergeAuditStore(pg=reopened)
    reopened_gr = growth_console.GrowthStore(pg=reopened, early_access_store=early_access.EarlyAccessStore(pg=reopened))
    reopened_bl = billing_console.BillingStore(pg=reopened)
    with reopened.locked():
        wb_audits = reopened.audit_events()
        cg_audits = reopened_cg.recent(limit=50)
        bl_audits = reopened_bl.recent_audit(limit=50)
        pc_funnel = reopened_gr.postcard_funnel()
        ch_funnel = reopened_gr.channel_funnel()
        promos = reopened_bl.list_promos()
    assert len(promos) == 1 and promos[0].batch_id == batch.batch_id
    # Plaintext promo code and email MUST NOT appear anywhere in DB audits or ticket!
    for blob in (repr(wb_audits), repr(bl_audits), repr(promos), repr(ticket)):
        assert secret_code not in blob and "G2CP2026ZZ99" not in blob
        assert "alice@example.org" not in blob
    assert any(ev.action is AuditAction.BILLING_PROMO_CREATE and ev.result is AuditResult.DENIED and ev.billing_reason == "duplicate_code_hash" for ev in wb_audits)
    assert any(ev.action is AuditAction.BILLING_REFUND_APPROVE and ev.result is AuditResult.DENIED and ev.billing_reason == "four_eyes_self_review_denied" for ev in wb_audits)
    assert any(ev.action == "refund_approve" and ev.outcome == "denied" and ev.reason == "four_eyes_self_review_denied" for ev in bl_audits)
    assert any(ev.action is AuditAction.CONCIERGE_ADVANCE and ev.result is AuditResult.DENIED and ev.concierge_reason == "role_not_allowed" for ev in wb_audits)
    assert any(ev.action == "advance" and ev.outcome == "denied" and ev.note == "role_not_allowed" for ev in cg_audits)
    assert any(r.key == "postcard" and r.total == 1 for r in ch_funnel)
    assert any(r.key == "SRC-GZ-CAFE01" and r.total == 1 for r in pc_funnel)
    assert any(ev.action is AuditAction.GROWTH_SNAPSHOT_IMPORT and ev.result is AuditResult.DENIED for ev in wb_audits)

    # Rollback refuses while OW4 rows exist.
    with pytest.raises(psycopg.errors.RaiseException, match="OW4"):
        migrate(owner, down=True, steps=2)


def test_v3_migration_011_roundtrip_grants_adr0018_trigger_and_triage_tickets(database):
    import json
    from jt.workbench import experiments_console, knowledge_console, margin_console

    store, runtime = prepare(database)
    owner, _ = database
    second_admin = "v3-admin-2"
    ops_user = "v3-ops"
    support_user = "v3-support"
    with store.locked():
        store.save_account(Account(second_admin, Role.ADMIN, PasswordHash.make(PASSWORD)))
        store.save_account(Account(ops_user, Role.OPS, PasswordHash.make(PASSWORD)))
        store.save_account(Account(support_user, Role.SUPPORT, PasswordHash.make(PASSWORD)))

    with psycopg.connect(runtime, autocommit=True) as db:
        assert db.execute("SELECT version FROM jt_workbench.workbench_v3_ops_version").fetchall() == [(11,)]
        # Strictly append-only v3 tables reject UPDATE / DELETE / TRUNCATE.
        for stmt in (
            "UPDATE jt_workbench.margin_cost_schedules SET fee_bps = 1",
            "DELETE FROM jt_workbench.margin_cost_schedules",
            "TRUNCATE jt_workbench.margin_cost_schedules",
            "UPDATE jt_workbench.margin_audit SET outcome = 'denied'",
            "DELETE FROM jt_workbench.margin_audit",
            "TRUNCATE jt_workbench.margin_audit",
            "UPDATE jt_workbench.experiment_audit SET outcome = 'denied'",
            "DELETE FROM jt_workbench.experiment_audit",
            "TRUNCATE jt_workbench.experiment_audit",
            "UPDATE jt_workbench.kb_triage_audit SET outcome = 'denied'",
            "DELETE FROM jt_workbench.kb_triage_audit",
            "TRUNCATE jt_workbench.kb_triage_audit",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute(stmt)

        # Column-scoped immutable grants on v3 tables.
        for tbl, col in (
            ("margin_reconciliation_snapshots", "legal_entity"),
            ("margin_reconciliation_snapshots", "revenue_line"),
            ("experiments", "config_json"),
            ("experiments", "uses_commission_features"),
            ("experiments", "author"),
            ("experiment_metric_snapshots", "variant_key"),
            ("kb_triage_tickets", "asset_id"),
            ("kb_triage_tickets", "summary"),
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute(f"UPDATE jt_workbench.{tbl} SET {col} = {col}")
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute(f"DELETE FROM jt_workbench.{tbl}")

        # PostgreSQL engine-level ADR-0018 trigger blocks direct SQL bypasses with SQLSTATE 42501!
        base_exp_sql = (
            "INSERT INTO jt_workbench.experiments ("
            "exp_id, experiment_key, title, surface, platform, hypothesis, bucket_unit, traffic_bps, "
            "start_date, end_date, config_json, config_sha256, neutrality_verified, uses_commission_features, "
            "targets_official_only_affiliate, state, author, created_at"
            ") VALUES (%s,%s,%s,%s,'ios_native','h','hmac_account_bucket',1000,'2027-01-05','2027-01-20',"
            "%s::jsonb,%s,true,false,false,'pending_review',%s,1)"
        )
        # 1) Direct SQL injection of commission_bps inside config_json -> blocked by trigger (42501)!
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="ADR-0018"):
            db.execute(
                base_exp_sql,
                ("a" * 32, "exp_sql_comm", "bad", "neutral_ranking_tiebreak",
                 '{"variants":[{"key":"treat","ranking_weights":{"commission_bps":50}}]}', "0" * 64, ADMIN),
            )
        # 2) Direct SQL injection with zero-width char bypass -> blocked by trigger (42501)!
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="ADR-0018"):
            db.execute(
                base_exp_sql,
                ("b" * 32, "exp_sql_zw", "bad", "neutral_ranking_tiebreak",
                 '{"variants":[{"key":"treat","ranking_weights":{"comm\u200bission_rate":20}}]}', "0" * 64, ADMIN),
            )
        # 3) Direct SQL injection of Palace Museum + partner_links:true -> blocked by trigger (42501)!
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="ADR-0018"):
            db.execute(
                base_exp_sql,
                ("c" * 32, "exp_sql_palace", "bad", "trip_readiness_ux",
                 '{"target_venues":["beijing.palace-museum"],"variants":[{"key":"t","params":{"partner_links":true}}]}',
                 "0" * 64, ADMIN),
            )
        # 4) PostgreSQL CHECK four-eyes blocks reviewer == author (including case/whitespace) and unapproved running/paused!
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute(
                "INSERT INTO jt_workbench.experiments ("
                "exp_id, experiment_key, title, surface, platform, hypothesis, bucket_unit, traffic_bps, "
                "start_date, end_date, config_json, config_sha256, neutrality_verified, uses_commission_features, "
                "targets_official_only_affiliate, state, author, created_at, reviewer, reviewed_at, review_note"
                ") VALUES (%s,'exp_self_rev','ok','onboarding_copy','ios_native','h','hmac_account_bucket',1000,"
                "'2027-01-05','2027-01-20','{\"variants\":[]}'::jsonb,%s,true,false,false,'approved',%s,1,%s,2,'self')",
                ("d" * 32, "0" * 64, ADMIN, ADMIN),
            )
        # Running without reviewer OR without activated_by/activated_at -> CheckViolation!
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute(
                "INSERT INTO jt_workbench.experiments ("
                "exp_id, experiment_key, title, surface, platform, hypothesis, bucket_unit, traffic_bps, "
                "start_date, end_date, config_json, config_sha256, neutrality_verified, uses_commission_features, "
                "targets_official_only_affiliate, state, author, created_at, activated_by, activated_at"
                ") VALUES (%s,'exp_run_norev','ok','onboarding_copy','ios_native','h','hmac_account_bucket',1000,"
                "'2027-01-05','2027-01-20','{\"variants\":[]}'::jsonb,%s,true,false,false,'running',%s,1,%s,2)",
                ("e" * 32, "0" * 64, ops_user, second_admin),
            )
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute(
                "INSERT INTO jt_workbench.experiments ("
                "exp_id, experiment_key, title, surface, platform, hypothesis, bucket_unit, traffic_bps, "
                "start_date, end_date, config_json, config_sha256, neutrality_verified, uses_commission_features, "
                "targets_official_only_affiliate, state, author, created_at, reviewer, reviewed_at, review_note"
                ") VALUES (%s,'exp_run_noact','ok','onboarding_copy','ios_native','h','hmac_account_bucket',1000,"
                "'2027-01-05','2027-01-20','{\"variants\":[]}'::jsonb,%s,true,false,false,'running',%s,1,%s,2,'ok')",
                ("f" * 32, "0" * 64, ops_user, second_admin),
            )

        # 5) R2 P0-4 PG trigger hardening: NFKC full-width, soft-hyphen, word-joiner, bidi, promoted/cpa/cpc/ecpm,
        #    Traditional CJK + getyourguide, English official venue + kkday/booking.com -> ALL blocked (42501)!
        for idx, cfg_str in enumerate((
            '{"variants":[{"key":"t","ranking_weights":{"ｃｏｍｍｉｓｓｉｏｎ＿ｂｐｓ":50}}]}',
            '{"variants":[{"key":"t","ranking_weights":{"comm\u00adission_bps":50}}]}',
            '{"variants":[{"key":"t","ranking_weights":{"comm\u2060ission_bps":50}}]}',
            '{"variants":[{"key":"t","ranking_weights":{"comm\u200eission_bps":50}}]}',
            '{"variants":[{"key":"t","params":{"promoted":true}}]}',
            '{"variants":[{"key":"t","params":{"cpa":50}}]}',
            '{"variants":[{"key":"t","params":{"cpc":20}}]}',
            '{"variants":[{"key":"t","params":{"ecpm":300}}]}',
            '{"target_venues":["故宮博物院"],"variants":[{"key":"t","cta_urls":["https://www.getyourguide.com/x"]}]}',
            '{"target_venues":["Jade Dragon Snow Mountain Cableway"],"variants":[{"key":"t","cta_urls":["https://www.kkday.com/x"]}]}',
            '{"target_venues":["Tian\'anmen Square"],"variants":[{"key":"t","cta_urls":["https://www.booking.com/x"]}]}',
        )):
            with pytest.raises(psycopg.errors.InsufficientPrivilege, match="ADR-0018"):
                db.execute(
                    base_exp_sql,
                    (f"{idx:032x}", f"exp_pg_r2_{idx}", "bad", "trip_readiness_ux", cfg_str, "0" * 64, ADMIN),
                )

        # 6) R2 P2 #10: benign CSS/UI param value `card_margin_compact` MUST NOT false-positive trigger!
        db.execute(
            base_exp_sql,
            ("1" * 32, "exp_pg_benign_margin_ui", "卡片排版测试", "audio_guide_preview",
             '{"variants":[{"key":"control","params":{"map_card_style":"card_margin_compact"}}]}', "0" * 64, ADMIN),
        )
        # Clean up benign probe row via owner before empty rollback test below.
    with psycopg.connect(owner, autocommit=True) as db:
        db.execute("DELETE FROM jt_workbench.experiments WHERE exp_id = %s", ("1" * 32,))

    # check_ready catches unsafe grants on all v3 tables!
    with psycopg.connect(owner, autocommit=True) as db:
        for grant, revoke, msg in (
            ("GRANT UPDATE (fee_bps) ON jt_workbench.margin_cost_schedules TO jt_workbench_runtime",
             "REVOKE UPDATE (fee_bps) ON jt_workbench.margin_cost_schedules FROM jt_workbench_runtime",
             "append-only grants"),
            ("GRANT UPDATE (reason) ON jt_workbench.margin_audit TO jt_workbench_runtime",
             "REVOKE UPDATE (reason) ON jt_workbench.margin_audit FROM jt_workbench_runtime",
             "append-only grants"),
            ("GRANT UPDATE (reason) ON jt_workbench.experiment_audit TO jt_workbench_runtime",
             "REVOKE UPDATE (reason) ON jt_workbench.experiment_audit FROM jt_workbench_runtime",
             "append-only grants"),
            ("GRANT UPDATE (note) ON jt_workbench.kb_triage_audit TO jt_workbench_runtime",
             "REVOKE UPDATE (note) ON jt_workbench.kb_triage_audit FROM jt_workbench_runtime",
             "append-only grants"),
            ("GRANT UPDATE (config_json) ON jt_workbench.experiments TO jt_workbench_runtime",
             "REVOKE UPDATE (config_json) ON jt_workbench.experiments FROM jt_workbench_runtime",
             "workflow column grants"),
            ("GRANT UPDATE (legal_entity) ON jt_workbench.margin_reconciliation_snapshots TO jt_workbench_runtime",
             "REVOKE UPDATE (legal_entity) ON jt_workbench.margin_reconciliation_snapshots FROM jt_workbench_runtime",
             "workflow column grants"),
            ("GRANT UPDATE (asset_id) ON jt_workbench.kb_triage_tickets TO jt_workbench_runtime",
             "REVOKE UPDATE (asset_id) ON jt_workbench.kb_triage_tickets FROM jt_workbench_runtime",
             "workflow column grants"),
        ):
            db.execute(grant)
            with pytest.raises(RuntimeError, match=msg):
                PostgresStore(runtime).check_ready()
            db.execute(revoke)

    # Empty v11 -> v10 clean rollback and idempotent reapply!
    migrate(owner, down=True, steps=1)
    with pytest.raises(RuntimeError, match="schema version"):
        PostgresStore(runtime).check_ready()
    migrate(owner)
    migrate(owner)
    PostgresStore(runtime).check_ready()

    # Real PG end-to-end persistence for MarginStore, ExperimentsStore, and KbTriageStore.
    auth = account_auth(store, 1_799_900_000)
    mg_store = margin_console.MarginStore(pg=store)
    exp_store = experiments_console.ExperimentsStore(pg=store)
    triage_store = knowledge_console.KbTriageStore(pg=store)

    # Margin snapshot + schedule version persist cleanly; illegal entity/rail commits DENIED audit.
    valid_mg = json.dumps({
        "schema_version": "g2c-margin-snapshot.1",
        "rows": [{
            "period_day": "2026-12-30", "legal_entity": "HK", "revenue_line": "trip_pass",
            "rail_code": "web_airwallex_hk", "mode": "L3", "currency": "USD",
            "orders_count": 8, "gross_amount_minor": 12000, "refund_amount_minor": 0,
            "indirect_tax_minor": 0, "channel_fee_minor": 588, "fulfillment_cogs_minor": 880,
            "fx_bank_fee_minor": 0, "promo_subsidy_minor": 0, "non_withdrawable_credit_minor": 0,
            "bank_net_received_minor": 11412, "reconciled_batches_count": 1,
            "cost_basis": "actual", "reconciliation_state": "reconciled",
            "source_label": "airwallex-hk-20261230",
        }],
    })
    assert mg_store.import_snapshots(auth, ADMIN, Role.ADMIN, raw_payload=valid_mg, reason="daily close") == 1
    # Re-importing same composite key with different mode raises MarginConflict (consistent across PG & memory)!
    conflict_mg = json.dumps({
        "schema_version": "g2c-margin-snapshot.1",
        "rows": [{
            "period_day": "2026-12-30", "legal_entity": "HK", "revenue_line": "trip_pass",
            "rail_code": "web_airwallex_hk", "mode": "L2", "currency": "USD",
            "orders_count": 8, "gross_amount_minor": 12000, "refund_amount_minor": 0,
            "indirect_tax_minor": 0, "channel_fee_minor": 588, "fulfillment_cogs_minor": 880,
            "fx_bank_fee_minor": 0, "promo_subsidy_minor": 0, "non_withdrawable_credit_minor": 0,
            "bank_net_received_minor": 11412, "reconciled_batches_count": 1,
            "cost_basis": "actual", "reconciliation_state": "reconciled",
            "source_label": "airwallex-hk-20261230",
        }],
    })
    with pytest.raises(margin_console.MarginConflict, match="mode_immutable_on_upsert"):
        mg_store.import_snapshots(auth, ADMIN, Role.ADMIN, raw_payload=conflict_mg, reason="mode change attempt")

    sched = mg_store.append_schedule_version(
        auth, ADMIN, Role.ADMIN,
        rail_code="web_airwallex_hk", legal_entity="HK", currency="USD",
        fee_bps_raw="285", fixed_fee_minor_raw="30", fx_spread_bps_raw="0",
        unit_cogs_minor_raw="105", effective_from_raw="2027-01-01", reason="tier v1",
    )
    assert sched.version_num == 1

    # Experiments: ADR-0018 guard block commits audit; PG 42501 savepoint converts to 422 + commits audit;
    # valid proposal + four-eyes approval persist in PG!
    bad_exp = json.dumps({
        "schema_version": "g2c-experiment-proposal.1", "experiment_key": "exp_pg_bad", "title": "bad",
        "surface": "neutral_ranking_tiebreak", "platform": "ios_native", "hypothesis": "bad",
        "bucket_unit": "hmac_account_bucket", "traffic_bps": 1000, "start_date": "2027-01-05", "end_date": "2027-01-20",
        "compliance_declarations": {
            "neutrality_invariant": "zero_commission_bias", "official_free_priority": True,
            "p0_emergency_free": True, "partner_links_on_official_venues": False, "uses_commission_features": False,
        },
        "metrics": {"primary": "conv", "guardrails": ["official_free_channel_click_share"]},
        "variants": [
            {"key": "control", "weight_bps": 5000, "params": {}},
            {"key": "treat", "weight_bps": 5000, "ranking_weights": {"commission_bps": 50}},
        ],
    })
    with pytest.raises(experiments_console.ExperimentComplianceError):
        exp_store.propose(auth, ADMIN, Role.ADMIN, raw_payload=bad_exp, reason="attempt")

    # Simulate Python layer passing a config that PG trigger rejects with 42501 -> savepoint rolls back & commits audit!
    orig_validate = experiments_console.validate_experiment_proposal
    pg_trigger_hit = experiments_console.ValidatedProposal(
        experiment_key="exp_pg_savepoint_42501",
        title="PG Trigger Savepoint Probe",
        surface="onboarding_copy",
        platform="ios_native",
        hypothesis="Probe PG 42501 savepoint handling",
        bucket_unit="hmac_account_bucket",
        traffic_bps=1000,
        start_date=date(2027, 1, 5),
        end_date=date(2027, 1, 20),
        config_json={"variants": [{"key": "control", "params": {"promoted": True}}]},
        config_sha256="2" * 64,
        variant_keys=("control",),
        target_venues=(),
    )
    experiments_console.validate_experiment_proposal = lambda *a, **kw: pg_trigger_hit
    try:
        with pytest.raises(experiments_console.ExperimentComplianceError) as sp_exc:
            exp_store.propose(auth, ADMIN, Role.ADMIN, raw_payload="{}", reason="probe pg 42501")
        assert sp_exc.value.rule_code == "pg_adr0018_trigger_blocked"
    finally:
        experiments_console.validate_experiment_proposal = orig_validate

    # Case/whitespace-folded four-eyes CHECK in PostgreSQL evaluates before FK and rejects ' V3-OPS ' reviewing 'v3-ops'!
    with psycopg.connect(runtime, autocommit=True) as db:
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute(
                "INSERT INTO jt_workbench.experiments ("
                "exp_id, experiment_key, title, surface, platform, hypothesis, bucket_unit, traffic_bps, "
                "start_date, end_date, config_json, config_sha256, neutrality_verified, uses_commission_features, "
                "targets_official_only_affiliate, state, author, created_at, reviewer, reviewed_at, review_note"
                ") VALUES (%s,'exp_case_4eyes','ok','onboarding_copy','ios_native','h','hmac_account_bucket',1000,"
                "'2027-01-05','2027-01-20','{\"variants\":[]}'::jsonb,%s,true,false,false,'approved',%s,1,' V3-OPS ',2,'case')",
                ("9" * 32, "0" * 64, ops_user),
            )

    good_exp = json.dumps({
        "schema_version": "g2c-experiment-proposal.1", "experiment_key": "exp_pg_good", "title": "引导文案测试",
        "surface": "onboarding_copy", "platform": "ios_native", "hypothesis": "提升引导完成率",
        "bucket_unit": "hmac_account_bucket", "traffic_bps": 2000, "start_date": "2027-01-05", "end_date": "2027-01-20",
        "compliance_declarations": {
            "neutrality_invariant": "zero_commission_bias", "official_free_priority": True,
            "p0_emergency_free": True, "partner_links_on_official_venues": False, "uses_commission_features": False,
        },
        "metrics": {"primary": "onboarding_completion_rate", "guardrails": ["official_free_channel_click_share"]},
        "variants": [
            {"key": "control", "weight_bps": 5000, "params": {"headline_key": "v1"}},
            {"key": "treat", "weight_bps": 5000, "params": {"headline_key": "v2"}},
        ],
    })
    rec = exp_store.propose(auth, ops_user, Role.OPS, raw_payload=good_exp, reason="q1 copy")
    with pytest.raises(AccessDenied):
        exp_store.decide(auth, ops_user, Role.OPS, rec.exp_id, "approve", "self try")
    decided = exp_store.decide(auth, second_admin, Role.ADMIN, rec.exp_id, "approve", "lgtm")
    assert decided.state == "approved"

    # KB triage ticket workflow persists cleanly in PG.
    tkt = triage_store.create_ticket(
        auth, ops_user, Role.OPS,
        asset_kind="domain_entry", asset_id="cdx_a7.corridors_decisions.jinshan-shuttle",
        city_slug="beijing", triage_kind="conflict", severity="p1_conflict", summary="核实末班车",
    )
    claimed = triage_store.transition_ticket(auth, ADMIN, Role.ADMIN, tkt.ticket_id, "claim", "claimed")
    assert claimed.state == "in_progress"
    resolved = triage_store.transition_ticket(auth, ADMIN, Role.ADMIN, tkt.ticket_id, "resolve", "官方已核")
    assert resolved.state == "resolved"

    # Fresh connection confirms all records & denial audits committed!
    reopened = PostgresStore(runtime)
    with reopened.locked():
        wb_audits = reopened.audit_events()
        assert len(margin_console.MarginStore(pg=reopened).list_snapshots()) == 1
        assert len(experiments_console.ExperimentsStore(pg=reopened).list_experiments()) == 1
        assert knowledge_console.KbTriageStore(pg=reopened).list_tickets()[0].state == "resolved"
    assert any(ev.action is AuditAction.EXPERIMENT_GUARD_BLOCKED and ev.result is AuditResult.DENIED for ev in wb_audits)
    assert any(
        ev.action is AuditAction.EXPERIMENT_GUARD_BLOCKED
        and ev.experiment_reason is not None
        and "pg_adr0018_trigger_blocked" in ev.experiment_reason
        for ev in wb_audits
    )
    assert any(
        ev.action is AuditAction.MARGIN_SNAPSHOT_IMPORT
        and ev.result is AuditResult.DENIED
        and ev.margin_reason == "mode_immutable_on_upsert"
        for ev in wb_audits
    )
    assert any(ev.action is AuditAction.EXPERIMENT_APPROVE and ev.result is AuditResult.DENIED for ev in wb_audits)
    assert any(ev.action is AuditAction.KB_TRIAGE_TRANSITION and ev.result is AuditResult.SUCCESS for ev in wb_audits)

    # Non-empty 011_down.sql refuses downgrade!
    with pytest.raises(psycopg.errors.RaiseException, match="jtadmin 3.0"):
        migrate(owner, down=True, steps=1)
