"""Formal sign-in accounts over the CJ staff admin socket (#1883 user admin P2 read, P3 writes).

The CJ signing worker serves /run/g2c-signin-admin/admin.sock (deploy/hk/signin_admin.py, protocol SIGNIN-ADMIN.1)
over its own database role cj_signin_admin; the workbench mounts that directory read-only and connects here. No CJ
credential reaches the workbench. Answers are held in memory for one page and never written to a file or the
workbench database. The CJ side writes its own staff audit for every call; the workbench writes its own.

Writes (P3, CJ migration 0067): end every session, suspend or resume one bound formal account by number. The CJ side
answers applied or conflict (not a bound formal account in that state; nothing written there).

Off unless JT_WORKBENCH_SIGNIN_ADMIN_SOCKET names the socket (the Hong Kong overlay compose.signin-admin.yaml).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
import json
import re
import socket

SOCKET_VARIABLE = "JT_WORKBENCH_SIGNIN_ADMIN_SOCKET"
VERSION = "SIGNIN-ADMIN.1"
STATES = ("unbound", "bound", "retired")
PROVIDERS = ("apple", "google", "email", "password")
MAX_ACCOUNTS = 256
MAX_ANSWER = 512 * 1024
TIMEOUT = 8.0
# A write may wait for the database connection (3 s), two row or table locks (2 s each) and statements (5 s each)
# behind another call on the one-at-a-time socket: wait long enough that "unavailable" rarely hides a commit.
WRITE_TIMEOUT = 30.0
ACCOUNT = re.compile(r"[a-z0-9]{12}")
_INSTANT = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
ACCOUNT_FIELDS = {"account", "state", "bound_at", "retired_at", "suspended_at", "sessions_since", "methods"}
METHOD_FIELDS = {"provider", "since", "last_signin_at"}
WRITES = ("revoke_sessions", "suspend", "resume")


class SigninAdminUnavailable(Exception):
    """The socket, the CJ side or its audit refused: show nothing."""


class InvalidEmail(ValueError):
    """The CJ side refused the address as malformed."""


@dataclass(frozen=True)
class Method:
    provider: str
    since: datetime | None
    last_signin_at: datetime | None


@dataclass(frozen=True)
class Account:
    account: str
    state: str
    bound_at: datetime | None
    retired_at: datetime | None
    suspended_at: datetime | None
    sessions_since: datetime | None
    methods: tuple[Method, ...]


def socket_path(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute() or path.name != "admin.sock":
        raise RuntimeError("invalid sign-in admin socket path")
    return path


def _instant(value: object) -> datetime | None:
    if value is None:
        return None
    if type(value) is not str or not _INSTANT.fullmatch(value):
        raise SigninAdminUnavailable("unexpected time")
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        raise SigninAdminUnavailable("unexpected time") from None


def _method(value: object) -> Method:
    if type(value) is not dict or set(value) != METHOD_FIELDS or value["provider"] not in PROVIDERS:
        raise SigninAdminUnavailable("unexpected method")
    return Method(value["provider"], _instant(value["since"]), _instant(value["last_signin_at"]))


def _account(value: object) -> Account:
    if (type(value) is not dict or set(value) != ACCOUNT_FIELDS or type(value["account"]) is not str
            or not ACCOUNT.fullmatch(value["account"]) or value["state"] not in STATES
            or type(value["methods"]) is not list):
        raise SigninAdminUnavailable("unexpected account")
    methods = tuple(_method(item) for item in value["methods"])
    if len({method.provider for method in methods}) != len(methods):
        raise SigninAdminUnavailable("unexpected account")
    return Account(value["account"], value["state"], _instant(value["bound_at"]), _instant(value["retired_at"]),
                   _instant(value["suspended_at"]), _instant(value["sessions_since"]), methods)


class SigninAdminClient:
    def __init__(self, path: Path, *, timeout: float = TIMEOUT) -> None:
        self._path, self._timeout = socket_path(str(path)), timeout

    def _call(self, request: dict, *, conflict: bool = False, timeout: float | None = None) -> dict:
        line = json.dumps(dict(request, version=VERSION), separators=(",", ":")).encode("ascii") + b"\n"
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(self._timeout if timeout is None else max(timeout, self._timeout))
                client.connect(str(self._path))
                client.sendall(line)
                with client.makefile("rb") as stream:
                    raw = stream.readline(MAX_ANSWER + 1)
        except OSError:
            raise SigninAdminUnavailable("socket") from None
        if not raw.endswith(b"\n") or len(raw) > MAX_ANSWER:
            raise SigninAdminUnavailable("answer")
        try:
            answer = json.loads(raw, object_pairs_hook=_unique)
        except (ValueError, RecursionError):  # RecursionError: a deeply nested answer
            raise SigninAdminUnavailable("answer") from None
        outcomes = ("ok", "invalid", "unavailable", "conflict") if conflict else ("ok", "invalid", "unavailable")
        if type(answer) is not dict or answer.get("outcome") not in outcomes:
            raise SigninAdminUnavailable("answer")
        if answer["outcome"] == "unavailable" or (answer["outcome"] == "invalid" and set(answer) != {"outcome"}):
            raise SigninAdminUnavailable("refused")
        return answer

    def accounts(self, staff: str) -> tuple[Account, ...]:
        answer = self._call(dict(op="accounts", staff=staff))
        if answer["outcome"] != "ok" or set(answer) != {"outcome", "accounts"} or type(answer["accounts"]) is not list:
            raise SigninAdminUnavailable("answer")
        if len(answer["accounts"]) > MAX_ACCOUNTS:
            raise SigninAdminUnavailable("answer")
        accounts = tuple(_account(item) for item in answer["accounts"])
        if len({item.account for item in accounts}) != len(accounts):
            raise SigninAdminUnavailable("answer")
        return accounts

    def lookup(self, staff: str, email: str) -> str | None:
        """The account number whose verified email is `email`, or None. InvalidEmail for a malformed address."""
        answer = self._call(dict(op="lookup", staff=staff, email=email))
        if answer["outcome"] == "invalid":
            raise InvalidEmail("address")
        if set(answer) != {"outcome", "account"}:
            raise SigninAdminUnavailable("answer")
        account = answer["account"]
        if account is not None and (type(account) is not str or not ACCOUNT.fullmatch(account)):
            raise SigninAdminUnavailable("answer")
        return account

    def change(self, staff: str, op: str, account: str) -> bool:
        """End sessions, suspend or resume `account`: True when applied, False on conflict."""
        if op not in WRITES or type(account) is not str or not ACCOUNT.fullmatch(account):
            raise ValueError("write request")
        answer = self._call(dict(op=op, staff=staff, account=account), conflict=True, timeout=WRITE_TIMEOUT)
        if set(answer) != {"outcome"} or answer["outcome"] not in ("ok", "conflict"):
            raise SigninAdminUnavailable("answer")
        return answer["outcome"] == "ok"


def _unique(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate field")
    return result
