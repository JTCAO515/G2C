"""Host Unix Socket protocol `OPS-LIVE-PULSE.1` handler for Live Pulse anomaly triage (#2969).

Mirrors `deploy/hk/ops_concierge_socket.py`:
- Off by default behind `CJ_OPS_LIVE_PULSE_ENABLED` (empty/0/off -> disabled, fail-closed).
- Single-line UTF-8 JSON in, single-line ASCII JSON out, max 24 KiB, strict `reject_duplicates`.
- Closed op set: `list_anomalies`, `place_detail`, `resolve_anomaly`, `audit_tail`.
- Zero user PII or account/hash columns ever returned.
- Bilateral non-repudiation via host JSONL append-only audit log (`O_APPEND | O_NOFOLLOW` + `fsync`).
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat
from typing import Any
import unicodedata

from cj_strict_json import reject_duplicates

from . import ops_live_pulse_enabled
from .repository import LivePulseError, LivePulseRepository
from .taxonomy import (
    ANOMALY_ID_RE,
    OPS_PROTOCOL_VERSION,
    OpsAction,
    SignalValue,
    validate_place_id,
)

SOCKET_PATH = Path('/run/g2c-ops-live-pulse/live_pulse.sock')
MAX_REQUEST_BYTES = 24_576

STAFF_RE = re.compile(r'^[a-z0-9][a-z0-9._-]{0,63}$', re.ASCII)
HTTPS_URL_RE = re.compile(r'^https://[^\s]{4,500}$', re.ASCII)

OPS_KEYS: dict[str, frozenset[str]] = {
    'list_anomalies': frozenset({'version', 'op', 'staff', 'limit'}),
    'place_detail': frozenset({'version', 'op', 'staff', 'place_id'}),
    'resolve_anomaly': frozenset({
        'version',
        'op',
        'staff',
        'anomaly_id',
        'action',
        'quarantine_window_hours',
        'shield_hours',
        'override_value',
        'override_hours',
        'official_notice_url',
        'reason',
    }),
    'audit_tail': frozenset({'version', 'op', 'staff', 'limit'}),
}


def _iso_now(now_utc: datetime | None = None) -> str:
    dt = now_utc.astimezone(timezone.utc) if now_utc is not None else datetime.now(timezone.utc)
    return dt.strftime('%Y-%m-%dT%H:%M:%SZ')


def _check_text(value: object, max_len: int, *, nonblank: bool = True) -> str:
    if type(value) is not str or '\x00' in value or len(value) > max_len:
        raise ValueError('invalid_text')
    if any(0xD800 <= ord(ch) <= 0xDFFF for ch in value):
        raise ValueError('invalid_surrogate')
    stripped = ''.join(
        ch for ch in value if unicodedata.category(ch) not in ('Cf', 'Zs', 'Zl', 'Zp', 'Cc')
    ).strip()
    if nonblank and not stripped:
        raise ValueError('blank_text')
    return value


def _check_optional_pos_int(value: object, *, minimum: int, maximum: int) -> int | None:
    if value is None:
        return None
    if type(value) is not int or not (minimum <= value <= maximum):
        raise ValueError('invalid_int_bound')
    return value


def _append_audit_log(audit_path: Path | None, record: Mapping[str, Any]) -> None:
    if audit_path is None:
        return
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW
    fd = os.open(audit_path, flags, 0o600)
    try:
        meta = os.fstat(fd)
        if not stat.S_ISREG(meta.st_mode):
            raise ValueError('audit log must be a regular file')
        line = (json.dumps(dict(record), ensure_ascii=True, separators=(',', ':')) + '\n').encode('ascii')
        with os.fdopen(fd, 'ab') as handle:
            fd = -1
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())
    finally:
        if fd >= 0:
            os.close(fd)


class LivePulseOpsService:
    """Thin ops facade over `LivePulseRepository` enforcing `OPS-LIVE-PULSE.1` invariants."""

    def __init__(self, repository: LivePulseRepository, *, environ: Mapping[str, str] | None = None) -> None:
        self._repo = repository
        self._environ = environ

    def is_enabled(self) -> bool:
        return ops_live_pulse_enabled(self._environ)

    def list_anomalies(self, *, limit: int = 50) -> list[dict[str, Any]]:
        return [
            {
                'anomaly_id': a.anomaly_id,
                'place_id': a.place_id,
                'city_slug': a.city_slug,
                'signal_type': a.signal_type.value,
                'rule_code': a.rule_code.value,
                'severity': a.severity.value,
                'status': a.status,
                'metrics': dict(a.metrics),
                'detected_at': _iso_now(a.detected_at),
            }
            for a in self._repo.list_open_anomalies(limit=limit)
        ]

    def place_detail(self, *, place_id: str) -> dict[str, Any]:
        return self._repo.place_detail(place_id=place_id)

    def resolve_anomaly(
        self,
        *,
        staff: str,
        anomaly_id: str,
        action: OpsAction,
        reason: str,
        quarantine_window_hours: int | None,
        shield_hours: int | None,
        override_value: SignalValue | None,
        override_hours: int | None,
        official_notice_url: str | None,
    ) -> dict[str, Any]:
        return self._repo.resolve_anomaly(
            staff=staff,
            anomaly_id=anomaly_id,
            action=action,
            reason=reason,
            quarantine_window_hours=quarantine_window_hours,
            shield_hours=shield_hours,
            override_value=override_value,
            override_hours=override_hours,
            official_notice_url=official_notice_url,
        )

    def audit_tail(self, *, limit: int = 50) -> list[dict[str, Any]]:
        return [
            {
                'audit_id': r.audit_id,
                'staff_username': r.staff_username,
                'action': r.action.value,
                'place_id': r.place_id,
                'signal_type': r.signal_type.value,
                'anomaly_id': r.anomaly_id,
                'reason': r.reason,
                'official_notice_url': r.official_notice_url,
                'created_at': _iso_now(r.created_at),
            }
            for r in self._repo.audit_tail(limit=limit)
        ]


def answer(
    service: LivePulseOpsService,
    raw: bytes,
    *,
    audit_log: Path | None = None,
    enforce_switch: bool = True,
) -> dict[str, Any]:
    """Process one newline-terminated `OPS-LIVE-PULSE.1` request frame -> fixed dict. Never raises."""
    op: str | None = None
    staff: str | None = None
    anomaly_id: str | None = None
    write = False
    try:
        if enforce_switch and not service.is_enabled():
            return {'outcome': 'feature_disabled'}
        if not isinstance(raw, (bytes, bytearray)) or not raw.endswith(b'\n') or len(raw) > MAX_REQUEST_BYTES:
            raise ValueError('invalid_frame')
        req = json.loads(
            raw[:-1].decode('utf-8'),
            object_pairs_hook=reject_duplicates(ValueError, 'duplicate_ops_field'),
        )
        if type(req) is not dict or req.get('version') != OPS_PROTOCOL_VERSION:
            raise ValueError('invalid_version')
        op = req.get('op')
        if type(op) is not str or op not in OPS_KEYS:
            raise ValueError('invalid_op')
        if set(req.keys()) != OPS_KEYS[op]:
            raise ValueError('unexpected_or_missing_fields')
        staff_val = req['staff']
        if type(staff_val) is not str or STAFF_RE.fullmatch(staff_val) is None:
            raise ValueError('invalid_staff')
        staff = staff_val

        if op == 'list_anomalies':
            limit = _check_optional_pos_int(req['limit'], minimum=1, maximum=200) or 50
            return {
                'outcome': 'ok',
                'version': OPS_PROTOCOL_VERSION,
                'generated_at': _iso_now(),
                'anomalies': service.list_anomalies(limit=limit),
            }

        if op == 'audit_tail':
            limit = _check_optional_pos_int(req['limit'], minimum=1, maximum=200) or 50
            return {
                'outcome': 'ok',
                'version': OPS_PROTOCOL_VERSION,
                'generated_at': _iso_now(),
                'audit': service.audit_tail(limit=limit),
            }

        if op == 'place_detail':
            pid = req['place_id']
            validate_place_id(pid)
            return {
                'outcome': 'ok',
                'version': OPS_PROTOCOL_VERSION,
                'generated_at': _iso_now(),
                'detail': service.place_detail(place_id=pid),
            }

        # op == 'resolve_anomaly'
        write = True
        aid = req['anomaly_id']
        if type(aid) is not str or ANOMALY_ID_RE.fullmatch(aid) is None:
            raise ValueError('invalid_anomaly_id')
        anomaly_id = aid
        action = OpsAction(req['action'])
        reason = _check_text(req['reason'], 200, nonblank=True)
        q_hours = _check_optional_pos_int(req['quarantine_window_hours'], minimum=1, maximum=72)
        s_hours = _check_optional_pos_int(req['shield_hours'], minimum=1, maximum=168)
        o_hours = _check_optional_pos_int(req['override_hours'], minimum=1, maximum=168)
        raw_ov = req['override_value']
        ov_val = None if raw_ov is None else SignalValue(raw_ov)
        raw_url = req['official_notice_url']
        if raw_url is not None:
            if type(raw_url) is not str or HTTPS_URL_RE.fullmatch(raw_url) is None:
                raise ValueError('invalid_official_notice_url')
        result = service.resolve_anomaly(
            staff=staff,
            anomaly_id=anomaly_id,
            action=action,
            reason=reason,
            quarantine_window_hours=q_hours,
            shield_hours=s_hours,
            override_value=ov_val,
            override_hours=o_hours,
            official_notice_url=raw_url,
        )
        _append_audit_log(audit_log, {
            'at': _iso_now(),
            'version': OPS_PROTOCOL_VERSION,
            'staff': staff,
            'op': op,
            'anomaly_id': anomaly_id,
            'action': action.value,
            'outcome': 'ok',
        })
        return {
            'outcome': 'ok',
            'version': OPS_PROTOCOL_VERSION,
            'generated_at': _iso_now(),
            'resolution': result,
        }
    except LivePulseError as exc:
        outcome = (
            'not_found' if exc.status_code == 404
            else 'conflict' if exc.status_code == 409
            else 'invalid'
        )
        if write:
            try:
                _append_audit_log(audit_log, {
                    'at': _iso_now(), 'version': OPS_PROTOCOL_VERSION, 'staff': staff,
                    'op': op, 'anomaly_id': anomaly_id, 'outcome': outcome,
                })
            except OSError:
                pass
        return {'outcome': outcome, 'detail': exc.code}
    except (ValueError, UnicodeError, TypeError):
        return {'outcome': 'invalid', 'detail': 'invalid_input'}
    except Exception:
        return {'outcome': 'unknown_outcome' if write else 'unavailable'}
