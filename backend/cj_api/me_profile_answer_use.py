"""ME-PROFILE-USE.1 (#3376). Answer-use consent is independent of consent to save a need.

No route or storage here. The host must use the admitted account's scope, read its validated
State and saved needs under the same scope lock as profile edits, and persist changes before
returning wire(). Apply State.after_profile_change to the old and merged profile rows in
that same transaction, even when the answer-use route is off.
"""
from collections.abc import Set
from dataclasses import dataclass, field
from datetime import datetime
import json
import os

from cj_strict_json import reject_duplicates

from .me_profile import Invalid, _TEXT_VERSION

VERSION = 'ME-PROFILE-USE.1'
SENSITIVE = ('halal', 'allergy', 'reduced_mobility', 'with_children', 'with_seniors')


class ConsentVersion(Invalid):
    code = 'consent_version'


class NotSaved(Invalid):
    code = 'not_saved'


class NotEnabled(Invalid):
    code = 'not_enabled'


class Conflict(Invalid):
    status, code = 409, 'conflict'


@dataclass(frozen=True)
class Change:
    revision: int
    targets: tuple[str, ...]
    consent_text_version: str | None  # None only for withdrawals.


def parse_request(raw: bytes) -> Change:
    """A single grant or one or more withdrawals. No account, timestamp or full-state replacement."""
    try:
        body = json.loads(raw.decode('utf-8'), object_pairs_hook=reject_duplicates(Invalid))
    except (ValueError, RecursionError) as error:
        raise Invalid from error
    if (type(body) is not dict or body.get('version') != VERSION
            or not body.keys() <= {'version', 'revision', 'enabled', 'sensitive', 'consent_text_version'}
            or type(body.get('revision')) is not int or body['revision'] < 0):
        raise Invalid
    changes = body.get('sensitive', {})
    if (type(changes) is not dict or not changes.keys() <= set(SENSITIVE)
            or ('sensitive' in body and not changes)):
        raise Invalid
    if 'enabled' in body:
        changes['enabled'] = body['enabled']
    if not changes or any(type(flag) is not bool for flag in changes.values()):
        raise Invalid
    granting = any(changes.values())
    if granting and len(changes) != 1:
        raise Invalid  # No combined grant, including enabling the parent and a child together.
    version = body.get('consent_text_version')
    if 'consent_text_version' in body and (type(version) is not str or not _TEXT_VERSION.fullmatch(version)):
        raise Invalid
    if granting and version is None:
        raise ConsentVersion
    return Change(body['revision'], tuple(changes), version if granting else None)


@dataclass(frozen=True)
class Consent:
    consented_at: datetime
    consent_text_version: str


@dataclass(frozen=True)
class State:
    revision: int = 0
    grants: dict[str, Consent] = field(default_factory=dict)

    def after_profile_change(self, *, before: dict, after: dict) -> 'State':
        """Compare normalized rows, never the partial PUT body. A single edit advances at most once."""
        # Name, help topics and vegetarian share one grant. Replacing any of them requires
        # fresh consent to the group, so its dependent grants must also start off.
        if before['preferred_name'] != after['preferred_name'] or before['help_with'] != after['help_with']:
            return State(self.revision + 1)
        return self.after_needs_change(before=before['needs'].keys(), after=after['needs'].keys())

    def after_needs_change(self, *, before: Set[str], after: Set[str]) -> 'State':
        """Compare saved need codes under the profile write lock, even when answer use is off."""
        if before == after:
            return self
        if ('vegetarian' in before) != ('vegetarian' in after):
            return State(self.revision + 1)
        # A pending grant must also expire when a previously ungranted need is removed.
        kept = {k: v for k, v in self.grants.items() if k == 'enabled' or (k in before and k in after)}
        return State(self.revision + 1, kept)


@dataclass(frozen=True)
class AnswerUse:
    """Server settings. Only the current notice can authorize use."""
    text_version: str
    sensitive_enabled: bool = False

    def __post_init__(self):
        if type(self.text_version) is not str or not _TEXT_VERSION.fullmatch(self.text_version):
            raise ValueError('invalid answer-use consent version')

    def _granted(self, state, key):
        grant = state.grants.get(key)
        return grant is not None and grant.consent_text_version == self.text_version

    def merge(self, old: State, change: Change, *, saved, now: datetime) -> State:
        """saved contains need codes only. now is the database time. A no-op preserves the original receipt."""
        if change.consent_text_version is None:
            # Even an old client or a disabled sensitive feature must allow withdrawal.
            if 'enabled' in change.targets:
                grants = {}
            else:
                grants = {k: v for k, v in old.grants.items() if k not in change.targets}
            return old if grants == old.grants else State(old.revision + 1, grants)

        if change.consent_text_version != self.text_version:
            raise ConsentVersion
        if change.revision != old.revision:
            raise Conflict
        key, = change.targets
        if key != 'enabled':
            if not self.sensitive_enabled:
                raise NotEnabled
            if key not in saved:
                raise NotSaved
            if not self._granted(old, 'enabled'):
                raise NotEnabled
        if self._granted(old, key):
            return old
        # Re-enabling the parent must never revive a child, including after a notice change.
        grants = {} if key == 'enabled' else old.grants.copy()
        grants[key] = Consent(now, self.text_version)
        return State(old.revision + 1, grants)

    def wire(self, state: State, *, saved):
        enabled = self._granted(state, 'enabled')
        sensitive = {}
        if self.sensitive_enabled:
            sensitive = {k: enabled and self._granted(state, k) for k in SENSITIVE if k in saved}
        answers = 'with_sensitive' if any(sensitive.values()) else 'basic' if enabled else 'none'
        return dict(version=VERSION, revision=state.revision, enabled=enabled, sensitive=sensitive, answers=answers)


def configured(text_version: str) -> AnswerUse | None:
    """None means the host must leave GET and PUT unregistered (404)."""
    if os.environ.get('CJ_ME_PROFILE_ANSWER') != 'on':
        return None
    return AnswerUse(text_version, sensitive_enabled=os.environ.get('CJ_ME_PROFILE_ANSWER_SENSITIVE') == 'on')
