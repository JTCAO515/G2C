"""Bounded projections for the separate staff workbench and the sign-in operator."""

import re
from email.errors import HeaderParseError
from email.headerregistry import Address
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from .formal_signin import _mac, normalize_email


SNAPSHOT_VERSION = 'G2C-beta-users.1'
BATCH_VERSION = 'G2C-beta-enrollment.1'
MAX_TESTERS = 50
MAX_SNAPSHOT_BYTES = 131072
MAX_BATCH_BYTES = 65536
_DIGEST = re.compile(r'[a-f0-9]{64}')

PoolState = Literal['unbound', 'bound', 'retired']
Provider = Literal['apple', 'google', 'email']


class BetaUser(BaseModel):
    model_config = ConfigDict(extra='forbid')

    subject: str = Field(pattern=r'^m4-synthetic-demo-[a-z0-9]{12}$')
    state: PoolState
    providers: tuple[Provider, ...] = Field(max_length=3)
    bound_at: AwareDatetime | None
    last_signin_at: AwareDatetime | None

    @model_validator(mode='after')
    def check_binding(self):
        if len(set(self.providers)) != len(self.providers):
            raise ValueError('duplicate sign-in method')
        if self.state == 'unbound' and (self.bound_at is not None or self.providers or self.last_signin_at is not None):
            raise ValueError('unbound pool account has an identity')
        if self.state == 'bound' and self.bound_at is None:
            raise ValueError('bound pool account lacks a binding time')
        return self


class BetaSnapshot(BaseModel):
    model_config = ConfigDict(extra='forbid')

    version: Literal['G2C-beta-users.1']
    captured_at: AwareDatetime
    users: tuple[BetaUser, ...] = Field(max_length=256)

    @field_validator('users')
    @classmethod
    def check_subjects(cls, users: tuple[BetaUser, ...]) -> tuple[BetaUser, ...]:
        if len({user.subject for user in users}) != len(users):
            raise ValueError('duplicate user in snapshot')
        return users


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
