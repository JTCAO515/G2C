"""Read only the controller's closed, non-personal internal-103 projection."""

from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
from uuid import UUID

from .signin_admin import _unique

STATUS = Path("/run/jt-release/status.json")
MAX_BYTES = 65536
MAX_REVISION = 2147483647
SCOPE = {"schema": "jt.hk-desk.1", "environment": "hk-beta", "channel": "internal",
         "build": 103, "city": "beijing"}
ROLES = {
    "CJ_LIO_NO_TRAILING_QUESTION": "worker",
    "CJ_LIO_ARRIVAL_BUTTON": "worker",
    "CJ_LIO_PROMPT_TEMPLATE": "worker",
    "CJ_LIO_ANSWER_RICH": "api",
    "CJ_LIO_TIMELINE_STATUS": "api",
}
VARIANTS = ("A", "B", "C")
RESULTS = {"approved": "独审已核准，待执行", "rejected": "独审驳回", "applied": "执行已回报",
           "failed": "执行失败", "rolled_back": "回退已回报", "cancelled": "总控已取消"}
HEX = re.compile("[0-9a-f]{64}")


class Expired(ValueError):
    pass


@dataclass(frozen=True)
class Reading:
    role: str
    state: str
    evidence: str

    @property
    def effective(self) -> str:
        if self.evidence == "runtime" or self.state in ("unsupported", "failed", "partial"):
            return self.state
        return "unknown"


@dataclass(frozen=True)
class Content:
    state: str
    revision: int
    variant: str | None
    sha256: str | None


@dataclass(frozen=True)
class Snapshot:
    sequence: int
    observed_at: int
    expires_at: int
    switches: dict[str, Reading]
    content: Content
    requests: dict[str, tuple[str, str]]
    digest: str


def _require(valid: bool) -> None:
    if not valid:
        raise ValueError("invalid HK status")


def _fields(value, names: str) -> None:
    _require(type(value) is dict and value.keys() == set(names.split()))


def _digest(value) -> bool:
    return type(value) is str and HEX.fullmatch(value) is not None


def parse_status(raw: bytes, now: float) -> Snapshot:
    _require(len(raw) <= MAX_BYTES)
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except RecursionError:
        raise ValueError("invalid status depth") from None
    _fields(data, "schema environment channel build city sequence observed_at expires_at switches content requests")
    _require(type(data["build"]) is int and all(data[k] == v for k, v in SCOPE.items()))
    seq, observed, expires = data["sequence"], data["observed_at"], data["expires_at"]
    _require(all(type(n) is int for n in (seq, observed, expires)) and 1 <= seq <= MAX_REVISION
             and 0 < observed < expires <= observed + 3600 and expires < 253402300799)
    switches = {}
    _require(type(data["switches"]) is dict and data["switches"].keys() <= ROLES.keys())
    for key, row in data["switches"].items():
        _fields(row, "role state evidence")
        _require(row["role"] == ROLES[key] and row["evidence"] in ("runtime", "loader", "none")
                 and row["state"] in ("on", "off", "unknown", "partial", "unsupported", "failed")
                 and (row["evidence"] != "none" or row["state"] == "unknown"))
        switches[key] = Reading(**row)

    _fields(data["content"], "state revision variant sha256")
    content = Content(**data["content"])
    _require(type(content.revision) is int)
    if content.state in ("unknown", "bundled"):
        _require(content.revision == 0 and content.variant is None and content.sha256 is None)
    else:
        _require(content.state in ("published", "withdrawn", "expired")
                 and content.variant in VARIANTS and content.revision == VARIANTS.index(content.variant) + 1
                 and _digest(content.sha256))

    requests = {}
    _require(type(data["requests"]) is list and len(data["requests"]) <= 128)
    for row in data["requests"]:
        _fields(row, "request_id preview_sha256 state")
        ref = row["request_id"]
        _require(type(ref) is str and len(ref) == 36 and ref not in requests)
        identifier = UUID(ref)
        _require(identifier.version == 4 and str(identifier) == ref and _digest(row["preview_sha256"])
                 and type(row["state"]) is str and row["state"] in RESULTS)
        requests[ref] = row["preview_sha256"], row["state"]
    if now >= expires:
        raise Expired("expired status")
    _require(observed <= now)
    return Snapshot(seq, observed, expires, switches, content, requests, sha256(raw).hexdigest())


def read_status(now: float) -> Snapshot:
    directory = os.open(STATUS.parent, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        parent = os.fstat(directory)
        _require(parent.st_uid == 0 and not parent.st_mode & 0o022)
        fd = os.open(STATUS.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    finally:
        os.close(directory)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        _require(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022
                 and bool(os.fstatvfs(fd).f_flag & os.ST_RDONLY) and info.st_size <= MAX_BYTES)
        raw = stream.read(MAX_BYTES + 1)
    return parse_status(raw, now)
