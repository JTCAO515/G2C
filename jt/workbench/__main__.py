"""Prompt for a local bootstrap administrator and serve only on loopback TLS."""

import argparse
from base64 import b64encode
from threading import Thread
import sys
import warnings
from os import environ
from getpass import GetPassWarning, getpass
from pathlib import Path

import psycopg
import uvicorn

from jt.synthetic import generate_dataset

from .app import create_app
from .app_review_sources import InvalidMaterials
from .auth import AccessDenied, Auth, InvalidAccount
from .postgres import DATABASE_VARIABLE, PostgresStore
from .store import MemoryStore


def main() -> None:
    parser = argparse.ArgumentParser(description="在本机回环地址启动 JT 工作台")
    parser.add_argument("--cert", type=Path, required=True, help="本地 TLS 证书文件")
    parser.add_argument("--key", type=Path, required=True, help="本地 TLS 私钥文件")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--review-rehearsal", nargs="?", const=True, type=Path, metavar="DIR",
                        help="仅本机内存。省略目录使用合成样本，指定绝对目录只读预览六份脱敏底稿。")
    parser.add_argument("--content-lab", nargs=2, metavar=("EDITOR", "REVIEWER"),
                        help="仅内存演练。指定两名不同的本地管理员，分别负责编辑和复核。")
    parser.add_argument("--feed-port", type=int, default=8444, help="仅配合 --content-lab，在回环地址提供只读内容。")
    args = parser.parse_args()
    if args.content_lab:
        from .security import USERNAME
        if (DATABASE_VARIABLE in environ or args.feed_port == args.port or not 1024 <= args.feed_port <= 65535
                or len(set(args.content_lab)) != 2 or any(not USERNAME.fullmatch(n) for n in args.content_lab)):
            parser.error("内容演练只支持内存模式、两个独立端口和两个不同的有效账号。")
    if not 1024 <= args.port <= 65535 or not args.cert.is_file() or not args.key.is_file():
        parser.error("请提供有效的端口（1024 至 65535）和本地 TLS 文件。")

    if args.review_rehearsal and DATABASE_VARIABLE in environ:
        parser.error("上架演练仅适用于本机内存模式。")
    queue = None
    if DATABASE_VARIABLE in environ:
        queue = PostgresStore(environ[DATABASE_VARIABLE])
        try:
            queue.check_ready()
            queue.seed(generate_dataset().signals)
        except (psycopg.Error, RuntimeError):
            parser.error("工作台数据库未就绪或权限不符合要求。")
        auth = Auth(queue, clock=queue.clock, monotonic=queue.clock)
    else:
        auth = Auth(MemoryStore())
    if not auth.has_admin():
        bootstrap_admin(auth, parser, args.content_lab[0] if args.content_lab else None)
    options = dict(host="127.0.0.1", ssl_certfile=str(args.cert), ssl_keyfile=str(args.key),
                   proxy_headers=False, access_log=False)

    def local_app(**kwargs):
        try:
            directory = args.review_rehearsal if isinstance(args.review_rehearsal, Path) else None
            app = create_app(auth, port=args.port, review_rehearsal=args.review_rehearsal is not None,
                             review_materials=directory, **kwargs)
        except InvalidMaterials as error:
            parser.error(str(error))
        print(f"登录：https://127.0.0.1:{args.port}/login", flush=True)
        return app

    if not args.content_lab:
        uvicorn.run(local_app(queue=queue), port=args.port, **options)
        return

    from .server_switch_review import Receipt, ReviewInbox, State, TARGETS
    editor, reviewer = args.content_lab
    inbox = ReviewInbox(lambda actor, key: actor == editor and key in TARGETS)
    now = auth.clock()
    for key in TARGETS:
        inbox.record(Receipt(key, "HK Beta", 1, now, now + 3600, State.OFF))
    app = local_app(content_actors=(editor, reviewer), switch_reviews=inbox)
    print("内容发布仅本机合成数据。请通过员工账号页创建独立的复核管理员。退出后本次数据失效。")
    print(f"只读分发 https://127.0.0.1:{args.feed_port}/v1/app-content/beijing.json")
    print("本轮测试公钥", b64encode(app.state.content_public_key).decode("ascii"))
    feed = uvicorn.Server(uvicorn.Config(app.state.content_feed, port=args.feed_port, **options))
    # Bind first so a busy feed port cannot silently strand the staff console.
    listener = feed.config.bind_socket()
    thread = Thread(target=feed.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    try:
        uvicorn.run(app, port=args.port, **options)
    finally:
        feed.should_exit = True
        thread.join(timeout=10)
        listener.close()


def bootstrap_admin(auth: Auth, parser: argparse.ArgumentParser, username: str | None = None) -> None:
    """Create the first administrator. The password is read without echo and is never printed or logged."""
    if not sys.stdin.isatty():
        parser.error("请在交互式终端中创建管理员。")
    if username is None:
        username = input("管理员账号：").strip()
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        try:
            password = getpass("管理员密码（至少 12 位）：")
            confirm = getpass("再次输入密码：")
        except GetPassWarning:
            parser.error("终端无法隐藏输入。")
    if password != confirm:
        parser.error("两次输入的密码不一致。")
    try:
        auth.bootstrap_admin(username, password)
    except AccessDenied:
        parser.error("工作台已有管理员，拒绝执行。")
    except InvalidAccount:
        parser.error("无法创建管理员。请核对账号（3 至 32 位小写字母、数字、下划线、连字符）和密码长度（至少 12 位）。")
    finally:
        del password, confirm
    print(f"管理员 {username} 已创建。", flush=True)


if __name__ == "__main__":
    main()
