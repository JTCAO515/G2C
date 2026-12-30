"""Environment-only workbench commands for the private Caddy upstream."""

import argparse
import fcntl
import os
import re
import signal
import socket
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg
import uvicorn

from .__main__ import bootstrap_admin
from .billing_console import SOCKET_VARIABLE as BILLING_SOCKET, BillingClient, BillingStore
from .concierge_client import SOCKET_VARIABLE as CONCIERGE_SOCKET, ConciergeAuditStore, ConciergeClient
from .early_access import EarlyAccessStore, load_env_config as load_early_access_env
from .experiments_console import SOCKET_VARIABLE as EXPERIMENTS_SOCKET, ExperimentsClient, ExperimentsStore
from .feedback_client import SOCKET_VARIABLE as FEEDBACK_SOCKET, FeedbackAuditStore, FeedbackClient
from .growth_console import GrowthStore
from .hk_desk import STATUS
from .app import HEALTH_HOST, ProxyEntry, create_app
from .auth import AccessDenied, Auth, InvalidAccount
from .beta_users import FRONTEND_ORIGIN, SNAPSHOT_FILE
from .hot_switch_client import SOCKET_VARIABLE as HOT_SWITCH_SOCKET, HotSwitchClient, HotSwitchStore
from .knowledge_console import KbTriageStore
from .margin_console import SOCKET_VARIABLE as MARGIN_SOCKET, MarginClient, MarginStore
from .ops_metrics import SOCKET_VARIABLE as OPS_METRICS_SOCKET, OpsMetricsClient
from .picks_store import PicksStore
from .postgres import DATABASE_VARIABLE, PostgresStore, migrate
from .signin_admin import SOCKET_VARIABLE as SIGNIN_ADMIN_SOCKET, SigninAdminClient


HOST_VARIABLE = "JT_WORKBENCH_PUBLIC_HOST"
SOCKET_VARIABLE = "JT_WORKBENCH_HTTP_SOCKET"
HOSTNAME = re.compile(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
SOCKET_MODE = 0o660


def socket_path() -> Path:
    path = Path(os.environ.get(SOCKET_VARIABLE, ""))
    if not path.is_absolute() or path.name != "http.sock":
        raise RuntimeError("invalid workbench socket path")
    return path


@contextmanager
def private_listener(path: Path) -> Iterator[socket.socket]:
    directory = path.parent.lstat()
    if (not stat.S_ISDIR(directory.st_mode) or directory.st_uid != os.geteuid()
            or directory.st_mode & 0o027):
        raise RuntimeError("workbench socket directory must be private and owned by the runtime user")
    lock_fd = os.open(path.parent / "http.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(lock_fd, "rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            old = path.lstat()
        except FileNotFoundError:
            pass
        else:
            if not stat.S_ISSOCK(old.st_mode) or old.st_uid != os.geteuid():
                raise RuntimeError("workbench socket path is already occupied")
            path.unlink()
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
            listener.bind(str(path))
            try:
                path.chmod(SOCKET_MODE)
                listener.listen()
                yield listener
            finally:
                path.unlink()


def probe_health(path: Path) -> bool:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(3)
        client.connect(str(path))
        client.sendall(f"GET /healthz HTTP/1.1\r\nHost: {HEALTH_HOST}\r\nConnection: close\r\n\r\n".encode())
        with client.makefile("rb") as response:
            return response.readline(256).startswith(b"HTTP/1.1 200 ")


def serve_workbench(store: PostgresStore, auth: Auth) -> None:
    host = os.environ.get(HOST_VARIABLE, "")
    if not HOSTNAME.fullmatch(host):
        raise RuntimeError("invalid workbench public hostname")
    path = socket_path()
    beta_path = Path(value) if (value := os.environ.get(SNAPSHOT_FILE)) else None
    if beta_path is not None and not beta_path.is_absolute():
        raise RuntimeError("workbench beta snapshot path must be absolute")
    # #1883 P2: the live pool over the CJ staff admin socket (compose.signin-admin.yaml); absent = off.
    admin_socket = os.environ.get(SIGNIN_ADMIN_SOCKET)
    signin_admin = SigninAdminClient(Path(admin_socket)) if admin_socket else None
    # OW2 (#3566): optional read-only HK ops metrics socket (default off) + Early Access queue.
    metrics_socket = os.environ.get(OPS_METRICS_SOCKET)
    ops_metrics = OpsMetricsClient(Path(metrics_socket)) if metrics_socket else None
    ea_hmac_key, ea_webhook_secret, ea_dispatcher = load_early_access_env()
    early_access_store = EarlyAccessStore(pg=store)
    # OW3 (#3567): optional read-only feedback socket & controlled hot-switch agent (both default off).
    fb_socket = os.environ.get(FEEDBACK_SOCKET)
    feedback_client = FeedbackClient(Path(fb_socket)) if fb_socket else None
    feedback_audit_store = FeedbackAuditStore(pg=store)
    sw_socket = os.environ.get(HOT_SWITCH_SOCKET)
    hot_switch_client = HotSwitchClient(Path(sw_socket)) if sw_socket else None
    hot_switch_store = HotSwitchStore(pg=store)
    # OW4 (#3568): optional SERVICE-REQUEST@1 concierge socket & Apple IAP billing lookup socket (both default off).
    cg_socket = os.environ.get(CONCIERGE_SOCKET)
    concierge_client = ConciergeClient(Path(cg_socket)) if cg_socket else None
    concierge_audit_store = ConciergeAuditStore(pg=store)
    growth_store = GrowthStore(pg=store, early_access_store=early_access_store)
    bl_socket = os.environ.get(BILLING_SOCKET)
    billing_client = BillingClient(Path(bl_socket)) if bl_socket else None
    billing_store = BillingStore(pg=store)
    # jtadmin 3.0 (Refs #2969): optional OPS-MARGIN.1 / OPS-EXPERIMENTS.1 sockets (both default off, fail-closed).
    mg_socket = os.environ.get(MARGIN_SOCKET)
    margin_client = MarginClient(Path(mg_socket)) if mg_socket else None
    margin_store = MarginStore(pg=store)
    exp_socket = os.environ.get(EXPERIMENTS_SOCKET)
    experiments_client = ExperimentsClient(Path(exp_socket)) if exp_socket else None
    experiments_store = ExperimentsStore(pg=store)
    kb_triage_store = KbTriageStore(pg=store)
    # OW1 (#3565): production hides synthetic demo routes (/queue, /cases, /operations),
    # mounts PostgreSQL-persisted Lio's Picks CMS (/admin/picks) and read-only /admin/facts.
    picks = PicksStore(pg=store)
    app = create_app(
        auth,
        proxy=ProxyEntry(host, store.check_ready),
        beta_snapshot=beta_path,
        beta_frontend_origin=os.environ.get(FRONTEND_ORIGIN) or None,
        signin_admin=signin_admin,
        hk_release=STATUS.parent.is_dir(),
        picks=picks,
        demo_routes=False,
        facts_desk=True,
        ops_metrics=ops_metrics,
        early_access_store=early_access_store,
        early_access_hmac_key=ea_hmac_key,
        early_access_webhook_secret=ea_webhook_secret,
        early_access_dispatcher=ea_dispatcher,
        feedback_client=feedback_client,
        feedback_audit_store=feedback_audit_store,
        hot_switch_client=hot_switch_client,
        hot_switch_store=hot_switch_store,
        concierge_client=concierge_client,
        concierge_audit_store=concierge_audit_store,
        growth_store=growth_store,
        billing_client=billing_client,
        billing_store=billing_store,
        margin_client=margin_client,
        margin_store=margin_store,
        experiments_client=experiments_client,
        experiments_store=experiments_store,
        kb_triage_store=kb_triage_store,
    )
    config = uvicorn.Config(app, proxy_headers=False, access_log=False, server_header=False)
    with private_listener(path) as listener:
        server = uvicorn.Server(config)
        previous = signal.signal(signal.SIGTERM, server.handle_exit)
        try:
            server.run(sockets=[listener])
        finally:
            signal.signal(signal.SIGTERM, previous)
        if not server.started:
            raise RuntimeError("workbench server did not start")


def main() -> None:
    parser = argparse.ArgumentParser(description="JT 工作台容器入口")
    parser.add_argument("command", choices=("migrate", "bootstrap-admin", "serve", "healthcheck"))
    parser.add_argument("--username", help="只用于 bootstrap-admin：首个管理员账号")
    args = parser.parse_args()
    command = args.command
    if (command == "bootstrap-admin") != (args.username is not None):
        parser.error("bootstrap-admin 必须且只能与 --username 一起使用。")
    try:
        if command == "healthcheck":
            if not probe_health(socket_path()):
                parser.exit(1, "工作台健康检查未通过。\n")
            return
        dsn = os.environ.get(DATABASE_VARIABLE)
        if not dsn:
            parser.error(f"缺少 {DATABASE_VARIABLE}。")
        if command == "migrate":
            migrate(dsn)
            return
        store = PostgresStore(dsn)
        store.check_ready()
        auth = Auth(store, clock=store.clock, monotonic=store.clock)
        if command == "bootstrap-admin":
            if auth.has_admin():
                parser.error("工作台已有管理员，拒绝执行。")
            bootstrap_admin(auth, parser, args.username)
        else:
            serve_workbench(store, auth)
    except (AccessDenied, InvalidAccount, OSError, RuntimeError, psycopg.Error):
        parser.exit(1, f"工作台 {command} 未完成。请核对运行配置和数据库权限。\n")


if __name__ == "__main__":
    main()
