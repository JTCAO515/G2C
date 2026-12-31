"""Fail-closed feature switches for Proactive 2.0 (Build 114 / Refs #2969).

All switches default strictly to OFF (`0` / `False`) so no remote push, Live Activity
Push-to-Start, or automated dispatch ever fires unless explicitly enabled. Invalid values
fail closed without raising unhandled exceptions.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from typing import Mapping

SWITCH_PROACTIVE_2_ENABLED = 'CJ_PROACTIVE_2_ENABLED'
SWITCH_PROACTIVE_APNS_ENABLED = 'CJ_PROACTIVE_APNS_ENABLED'
SWITCH_PROACTIVE_LIVE_ACTIVITY_PUSH = 'CJ_PROACTIVE_LIVE_ACTIVITY_PUSH'
SWITCH_PROACTIVE_SUBJECTS_JSON = 'CJ_PROACTIVE_SUBJECTS_JSON'

_TRUTHY = frozenset(('1', 'on', 'true'))
_FALSY = frozenset(('0', 'off', 'false', ''))


def _parse_fail_closed_bool(raw: object) -> bool:
    if not isinstance(raw, str):
        return False
    norm = raw.strip().lower()
    if norm in _TRUTHY:
        return True
    if norm in _FALSY:
        return False
    return False


def _parse_subject_allowlist(raw: object) -> tuple[frozenset[str] | None, bool]:
    """Parse optional JSON array of allowed subject identifiers.

    Returns `(allowlist, valid)`:
      - When unset or empty string: `(None, True)` (no subject allowlist restriction).
      - When valid non-empty JSON list of non-blank strings: `(frozenset(...), True)`.
      - When malformed JSON, non-list, empty list, or contains non-string/blank items: `(frozenset(), False)` (fail-closed).
    """
    if raw is None:
        return None, True
    if not isinstance(raw, str):
        return frozenset(), False
    stripped = raw.strip()
    if not stripped:
        return None, True
    try:
        parsed = json.loads(stripped)
    except ValueError:
        return frozenset(), False
    if not isinstance(parsed, list) or not parsed:
        return frozenset(), False
    cleaned: set[str] = set()
    for item in parsed:
        if not isinstance(item, str) or not item.strip() or len(item) > 256:
            return frozenset(), False
        cleaned.add(item.strip())
    return frozenset(cleaned), True


class Proactive2DisabledError(RuntimeError):
    """Raised fail-closed when Proactive 2.0 or a requested delivery switch is off."""


@dataclass(frozen=True)
class Proactive2Switches:
    """Immutable snapshot of Proactive 2.0 fail-closed runtime switches."""

    proactive_2_enabled: bool = False
    apns_enabled: bool = False
    live_activity_push_enabled: bool = False
    allowed_subjects: frozenset[str] | None = None
    subject_filter_valid: bool = True

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> 'Proactive2Switches':
        src = os.environ if env is None else env
        enabled = _parse_fail_closed_bool(src.get(SWITCH_PROACTIVE_2_ENABLED, '0'))
        apns = _parse_fail_closed_bool(src.get(SWITCH_PROACTIVE_APNS_ENABLED, '0'))
        live = _parse_fail_closed_bool(src.get(SWITCH_PROACTIVE_LIVE_ACTIVITY_PUSH, '0'))
        subjects, valid = _parse_subject_allowlist(src.get(SWITCH_PROACTIVE_SUBJECTS_JSON))
        return cls(
            proactive_2_enabled=enabled and valid,
            apns_enabled=enabled and apns and valid,
            live_activity_push_enabled=enabled and live and valid,
            allowed_subjects=subjects,
            subject_filter_valid=valid,
        )

    def is_subject_allowed(self, subject: str | None) -> bool:
        if not self.proactive_2_enabled or not self.subject_filter_valid:
            return False
        if self.allowed_subjects is None:
            return True
        if not isinstance(subject, str) or not subject.strip():
            return False
        return subject.strip() in self.allowed_subjects

    def require_enabled(self, subject: str | None = None) -> None:
        if not self.proactive_2_enabled:
            raise Proactive2DisabledError('proactive2_disabled_fail_closed')
        if not self.is_subject_allowed(subject):
            raise Proactive2DisabledError('proactive2_subject_not_in_allowlist')

    def can_send_apns_alert(self, subject: str | None = None) -> bool:
        return self.apns_enabled and self.is_subject_allowed(subject)

    def can_send_live_activity_push(self, subject: str | None = None) -> bool:
        return self.live_activity_push_enabled and self.is_subject_allowed(subject)
