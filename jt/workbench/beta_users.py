"""Read the sign-in operator's allowlisted projection without a CJ database connection."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import json
import os
import re
import stat
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cj_auth.beta_roster import BetaSnapshot


SNAPSHOT_FILE = 'JT_WORKBENCH_BETA_SNAPSHOT_FILE'
FRONTEND_ORIGIN = 'JT_WORKBENCH_BETA_FRONTEND_ORIGIN'
_STAFF_SITE = re.compile(r'https://[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.go2china\.space')


def validate_frontend_origin(value: str, workbench_origin: str) -> str:
    if not _STAFF_SITE.fullmatch(value) or value == workbench_origin:
        raise ValueError('explicit same-site beta frontend origin required')
    return value


def read_snapshot(path: Path, *, now: datetime) -> BetaSnapshot:
    """Load a private snapshot file; raise StaleSnapshot (a ValueError) when it is too old or from the future."""
    from cj_auth.beta_roster import MAX_SNAPSHOT_BYTES, BetaSnapshot
    from cj_strict_json import reject_duplicates

    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, 'rb') as source:
        metadata = os.fstat(source.fileno())
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o027:
            raise ValueError('private beta snapshot required')
        raw = source.read(MAX_SNAPSHOT_BYTES + 1)
    if len(raw) > MAX_SNAPSHOT_BYTES:
        raise ValueError('beta snapshot too large')
    snapshot = BetaSnapshot.model_validate(
        json.loads(raw, object_pairs_hook=reject_duplicates(ValueError, 'duplicate field')))
    return snapshot.require_current(now)
