"""Bounded projections for the separate staff workbench and the sign-in operator."""

import re
from datetime import datetime, timedelta
from email.errors import HeaderParseError
from email.headerregistry import Address
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from .formal_signin import _mac, normalize_email


SNAPSHOT_VERSION = 'G2C-beta-users.2'
BATCH_VERSION = 'G2C-beta-enrollment.1'
MAX_TESTERS = 50
MAX_SNAPSHOT_BYTES = 131072
MAX_BATCH_BYTES = 65536
# A staff snapshot older than this, or dated after the reader's clock, is refused rather than shown.
SNAPSHOT_MAX_AGE = timedelta(hours=1)
_DIGEST = re.compile(r'[a-f0-9]{64}')

PoolState = Literal['unbound', 'bound', 'retired']


class StaleSnapshot(ValueError):
    """The snapshot is outside the window in which staff may rely on it."""


class BetaUser(BaseModel):
    """Only fields that outlive account erasure under the signin-identities registry entry.

    The pool row (its number and its state) is retained by contract: erasure moves it to retired and it is
    never reused. Sign-in methods, binding and last sign-in times live in cj_signin_identity and are deleted
    with the account, so a file written to disk must never copy them (storage-registry business/signin-identities).
    """

    model_config = ConfigDict(extra='forbid')

    subject: str = Field(pattern=r'^m4-synthetic-demo-[a-z0-9]{12}$')
    state: PoolState


class BetaSnapshot(BaseModel):
    model_config = ConfigDict(extra='forbid')

    version: Literal['G2C-beta-users.2']
    captured_at: AwareDatetime
    users: tuple[BetaUser, ...] = Field(max_length=256)

    @field_validator('users')
    @classmethod
    def check_subjects(cls, users: tuple[BetaUser, ...]) -> tuple[BetaUser, ...]:
        if len({user.subject for user in users}) != len(users):
            raise ValueError('duplicate user in snapshot')
        return users

    def require_current(self, now: datetime) -> 'BetaSnapshot':
        """Refuse a snapshot from the future or older than SNAPSHOT_MAX_AGE at the reader's clock."""
        if self.captured_at > now or now - self.captured_at > SNAPSHOT_MAX_AGE:
            raise StaleSnapshot('beta snapshot outside its validity window')
        return self


class EnrollmentBatch(BaseModel):
    model_config = ConfigDict(extra='forbid')

    version: Literal['G2C-beta-enrollment.1']
    emails: tuple[str, ...] = Field(min_length=1, max_length=MAX_TESTERS, repr=False)

    @field_validator('emails')
    @classmethod
    def normalize_addresses(cls, emails: tuple[str, ...]) -> tuple[str, ...]:
        normalized = tuple(dict.fromkeys(normalize_email(email) for email in emails))
        try:
            for email in normalized:
                Address(addr_spec=email)
        except HeaderParseError:
            raise ValueError('invalid tester email') from None
        return normalized


def prepare_allowlist(identity_key: bytes, existing: list[str], batch: EnrollmentBatch) -> list[str]:
    if len(identity_key) < 32 or any(not isinstance(value, str) or not _DIGEST.fullmatch(value) for value in existing):
        raise ValueError('invalid existing sign-in configuration')
    roster = set(existing)
    roster.update(_mac(identity_key, 'email', email) for email in batch.emails)
    if len(roster) > MAX_TESTERS:
        raise ValueError('external tester allowance exceeded')
    return sorted(roster)
