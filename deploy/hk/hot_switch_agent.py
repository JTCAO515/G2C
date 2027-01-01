"""Controlled hot-switch host agent Unix socket for JT Workbench 2.0 (OW3 #3567).

Off by default: CJ_HOT_SWITCH_AGENT_ENABLED empty or absent means no socket and nothing loaded. When set
to 1, serves one private Unix socket at /run/g2c-hot-switch-agent/agent.sock. Directory must be a real
directory owned by the serving user, mode 0750 or 02750; its group is the workbench group (10031), and
the socket is chowned to that group with mode 0660. One process at a time holds agent.lock (flock).

Reuses deploy/hk/hot_switches.py directly (zero parallel validation logic).
Single-line JSON in, single-line JSON out (protocol HOT-SWITCH-AGENT.1):
  {"version":"HOT-SWITCH-AGENT.1","op":"read_live","staff":"<username>"}
  {"version":"HOT-SWITCH-AGENT.1","op":"apply_approved","staff":"<reviewer>","request_id":"<hex32>",
   "author":"<author>","reviewer":"<reviewer>","key":"<KEY>","value":"<VALUE>",
   "expected_sha256":"<hex64>","reason":"<reason>","send_sighup":true}
  {"version":"HOT-SWITCH-AGENT.1","op":"kill_switch","staff":"<admin_or_ops>","key":"<KEY>",
   "reason":"<reason>","send_sighup":true}

Safety guarantees:
- Re-validates every candidate switches.env through hot_switches.read('api', ...) and
  hot_switches.read('worker', ...) BEFORE atomic os.replace.
- Refuses structural switches, unknown keys, invalid values, symlinks, and SHA-256 baseline drift.
- Enforces author != reviewer and staff != author on apply_approved.
- Kill switch forces ONLY agent-derived safe off/'0' value on explicitly killable non-safety switches;
  safety/privacy guards (e.g. CJ_LIO_SAFETY_FIRST, CJ_LIO_MEMORY_CONSENT_REQUIRED) can never be killed.
- Atomic write: temp file in same directory (O_CREAT|O_EXCL|O_NOFOLLOW) -> flush -> fsync -> os.replace ->
  dir fsync -> optional controlled SIGHUP (fixed argv, never shell=True) -> automatic readback verification.
- Optional append-only host-side JSONL audit log (O_APPEND|O_NOFOLLOW, fsynced).
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import signal
from socketserver import StreamRequestHandler, UnixStreamServer
import stat
import subprocess
import threading

from cj_strict_json import reject_duplicates

from . import hot_switches

ENABLED_ENV = 'CJ_HOT_SWITCH_AGENT_ENABLED'
FILE_ENV = 'CJ_HOT_SWITCH_AGENT_FILE'
AUDIT_LOG_ENV = 'CJ_HOT_SWITCH_AGENT_AUDIT_LOG'
KILLABLE_ENV = 'CJ_HOT_SWITCH_AGENT_KILLABLE'
API_CONTAINER_ENV = 'CJ_HOT_SWITCH_API_CONTAINER'
WORKER_CONTAINER_ENV = 'CJ_HOT_SWITCH_WORKER_CONTAINER'
RELOAD_ENABLED_ENV = 'CJ_HOT_SWITCH_AGENT_RELOAD_ENABLED'

VERSION = 'HOT-SWITCH-AGENT.1'
SOCKET = Path('/run/g2c-hot-switch-agent/agent.sock')
DEFAULT_FILE = Path('/srv/g2c-beta/switches/switches.env')
MAX_REQUEST = 8192
MAX_FILE_BYTES = 65536
EMPTY_SHA256 = hashlib.sha256(b'').hexdigest()

STAFF_RE = re.compile(r'[a-z0-9][a-z0-9._-]{0,63}')
HEX32_RE = re.compile(r'[0-9a-f]{32}')
HEX64_RE = re.compile(r'[0-9a-f]{64}')
CONTAINER_RE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}')
_EMAIL_RE = re.compile(r'[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}')

# Safety, consent, redaction, and circuit-breaker guard switches can NEVER be turned off via Kill Switch.
SAFETY_PROTECTED_SWITCHES = frozenset({
    'CJ_EXTERNAL_GUARD',
    'CJ_I18N_PIVOT_SAFETY',
    'CJ_LIO_ALLERGY_NO_GUARANTEE',
    'CJ_LIO_HARNESS_PII_MASK',
    'CJ_LIO_HARNESS_SAFETY_PROFILE',
    'CJ_LIO_MEMORY_CONSENT_REQUIRED',
    'CJ_LIO_MEMORY_FENCE_ONLY',
    'CJ_LIO_MEMORY_GUARD',
    'CJ_LIO_MEMORY_MASK',
    'CJ_LIO_SAFETY_FIRST',
    'CJ_LIO_SAFETY_LINES',
})

# Explicit allowlist of non-safety feature switches permitted for emergency Kill Switch.
# Any future hot switch is non-killable by default until explicitly reviewed and added here.
DEFAULT_KILLABLE_SWITCHES = frozenset({
    'CJ_CALL_LIO_ENABLED',
    'CJ_EXTERNAL_CACHE',
    'CJ_I18N_7LANG',
    'CJ_JOURNEY',
    'CJ_LIO_ANSWER_RICH',
    'CJ_LIO_ARRIVAL_BUTTON',
    'CJ_LIO_CARDS',
    'CJ_LIO_CLARIFICATION_LINK',
    'CJ_LIO_CONSULT_CITY',
    'CJ_LIO_DIALOGUE_HISTORY',
    'CJ_LIO_DOMAIN_KB_ENABLED',
    'CJ_LIO_EMPTY_REASK',
    'CJ_LIO_ENTITIES',
    'CJ_LIO_ENTRY_RULES',
    'CJ_LIO_FACT_BLOCKS',
    'CJ_LIO_HARNESS',
    'CJ_LIO_HARNESS_CURRENCY',
    'CJ_LIO_HARNESS_DECISION',
    'CJ_LIO_HARNESS_EFFORT',
    'CJ_LIO_HARNESS_F3_TOOLS',
    'CJ_LIO_HARNESS_KB_TOOLS',
    'CJ_LIO_HARNESS_KB_VERIFY',
    'CJ_LIO_HARNESS_LOCAL_HELP_CARD',
    'CJ_LIO_HARNESS_TIERED_QWEN',
    'CJ_LIO_HARNESS_TRANSIT_STEPS',
    'CJ_LIO_HARNESS_TRIP_EDIT',
    'CJ_LIO_HARNESS_TRIP_READ',
    'CJ_LIO_INTAKE_DEDUPE',
    'CJ_LIO_INTAKE_TURNS',
    'CJ_LIO_MEMORY_CHAT_ACTIONS',
    'CJ_LIO_MEMORY_COMMANDS',
    'CJ_LIO_MEMORY_PREFILTER',
    'CJ_LIO_MEMORY_PROSE',
    'CJ_LIO_MEMORY_USED',
    'CJ_LIO_MUTED_REMINDERS',
    'CJ_LIO_NO_THINK',
    'CJ_LIO_NO_TRAILING_QUESTION',
    'CJ_LIO_OPENING_FILTER',
    'CJ_LIO_PERF_STREAM',
    'CJ_LIO_PLANNING_CONSULT_ANSWER',
    'CJ_LIO_PLAN_DEGRADED_SAVE',
    'CJ_LIO_PLAN_MEMORY',
    'CJ_LIO_PLAN_STREAM',
    'CJ_LIO_PRACTICAL_STANDALONE',
    'CJ_LIO_PROMPT_V2',
    'CJ_LIO_SAVE_WORDING',
    'CJ_LIO_SKIP_INTAKE',
    'CJ_LIO_SKIP_INTAKE_LATER',
    'CJ_LIO_TARGETED_MAX',
    'CJ_LIO_TASKS',
    'CJ_LIO_TIMELINE_STATUS',
    'CJ_LIO_TRIP_LAST_SERVICE',
    'CJ_LIO_TRIP_REMINDERS',
    'CJ_LIO_TRIP_REMINDER_MODEL',
    'CJ_LIO_TRIP_REMINDER_TEXT',
    'CJ_LIO_TRIP_WEATHER_ALERTS',
    'CJ_ME_AVATAR',
    'CJ_ME_PROFILE',
    'CJ_VOICE_WALLET_ENABLED',
})

if DEFAULT_KILLABLE_SWITCHES & SAFETY_PROTECTED_SWITCHES:
    raise RuntimeError('killable switches must not overlap SAFETY_PROTECTED_SWITCHES')
if DEFAULT_KILLABLE_SWITCHES & hot_switches.STRUCTURAL:
    raise RuntimeError('killable switches must not overlap STRUCTURAL')
if not (DEFAULT_KILLABLE_SWITCHES <= hot_switches.KNOWN):
    raise RuntimeError('killable switches must be registered in hot_switches.KNOWN')
assert not (DEFAULT_KILLABLE_SWITCHES & SAFETY_PROTECTED_SWITCHES)

OPS = {
    'read_live': {'version', 'op', 'staff'},
    'apply_approved': {
        'version', 'op', 'staff', 'request_id', 'author', 'reviewer',
        'key', 'value', 'expected_sha256', 'reason', 'send_sighup',
    },
    'kill_switch': {'version', 'op', 'staff', 'key', 'reason', 'send_sighup'},
}


def safe_kill_value(key: str) -> str | None:
    """Return 'off' or '0' for an explicitly killable non-safety switch, else None."""
    if (key not in DEFAULT_KILLABLE_SWITCHES
            or key not in hot_switches.KNOWN
            or key in hot_switches.STRUCTURAL
            or key in SAFETY_PROTECTED_SWITCHES):
        return None
    if hot_switches.valid_value(key, 'off'):
        return 'off'
    if hot_switches.valid_value(key, '0'):
        return '0'
    return None


def _reload_failed(reload_res: object, roles: tuple[str, ...]) -> bool:
    if not isinstance(reload_res, dict):
        return True
    for role in roles:
        entry = reload_res.get(role)
        if not isinstance(entry, dict) or entry.get('ok') is not True:
            return True
    return False


class AgentError(Exception):
    def __init__(self, outcome: str, detail: str = '', *, payload: dict | None = None) -> None:
        super().__init__(detail or outcome)
        self.outcome = outcome
        self.payload = payload


def enabled(environ=os.environ) -> bool:
    value = environ.get(ENABLED_ENV, '')
    if value not in ('', '1'):
        raise ValueError('explicit hot switch agent flag required')
    return value == '1'


def _iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _parse_iso_utc(val: object) -> datetime | None:
    if type(val) is not str or not val.strip():
        return None
    raw = val.strip()
    if raw.endswith('Z'):
        raw = raw[:-1] + '+00:00'
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return dt.astimezone(timezone.utc) if dt.tzinfo is not None else None


def _build_lifecycle(
    key: str,
    *,
    written: bool,
    written_value: str | None,
    written_at: str | None,
    roles: tuple[str, ...],
    containers: dict[str, dict] | None = None,
    reload_res: dict[str, dict] | None = None,
    reload_failed: bool = False,
    reload_skipped: bool = False,
    observation: dict | None = None,
) -> dict:
    """Build honest 4-state switch lifecycle (never fabricates downstream hit/reflection)."""
    cfg_state = 'confirmed' if written else 'pending'
    config_written = {
        'state': cfg_state,
        'observed': written,
        'value': written_value,
        'at': written_at if written else None,
        'evidence': 'switches_env_readback_verified' if written else 'not_set_in_switches_env',
    }

    role_map: dict[str, dict] = {}
    if reload_res is not None:
        for role in roles:
            entry = reload_res.get(role)
            if isinstance(entry, dict):
                role_map[role] = {
                    'ok': entry.get('ok') is True,
                    'signaled': entry.get('signaled') is True,
                    'detail': str(entry.get('detail', ''))[:64],
                }
        if reload_failed:
            svc_state, svc_obs, svc_ev = 'failed', True, 'sighup_reload_failed'
        elif reload_skipped or not roles:
            svc_state, svc_obs, svc_ev = 'pending', False, 'sighup_skipped_or_disabled'
        elif all(v['ok'] and v['signaled'] for v in role_map.values()) and len(role_map) == len(roles):
            svc_state, svc_obs, svc_ev = 'confirmed', True, 'sighup_reload_verified'
        else:
            svc_state, svc_obs, svc_ev = 'unobserved', False, 'reload_status_unverified'
        svc_at = written_at if svc_state == 'confirmed' else None
    else:
        written_dt = _parse_iso_utc(written_at)
        loaded_dts: list[datetime] = []
        all_have_ts = bool(roles)
        any_stale = False
        for role in roles:
            info = (containers or {}).get(role, {}) if isinstance(containers, dict) else {}
            ts_str = info.get('loaded_at') if isinstance(info, dict) else None
            ts_dt = _parse_iso_utc(ts_str)
            role_map[role] = {'loaded_at': ts_str if isinstance(ts_str, str) else None}
            if ts_dt is None:
                all_have_ts = False
            else:
                loaded_dts.append(ts_dt)
                if written_dt is not None and ts_dt < written_dt:
                    any_stale = True
        if not written:
            svc_state, svc_obs, svc_ev, svc_at = 'pending', False, 'config_not_written', None
        elif any_stale:
            svc_state, svc_obs, svc_ev, svc_at = 'pending', False, 'process_loaded_before_write', None
        elif written_dt is not None and all_have_ts and loaded_dts and min(loaded_dts) >= written_dt:
            svc_state, svc_obs, svc_ev = 'confirmed', True, 'container_loaded_after_write'
            svc_at = _iso_utc(max(loaded_dts))
        else:
            svc_state, svc_obs, svc_ev, svc_at = 'unobserved', False, 'process_load_time_unobserved', None

    service_loaded = {
        'state': svc_state,
        'observed': svc_obs,
        'at': svc_at,
        'roles': role_map,
        'evidence': svc_ev,
    }

    obs_hit = observation.get('target_hit') if isinstance(observation, dict) else None
    if isinstance(obs_hit, dict) and (
        (type(obs_hit.get('count')) is int and obs_hit['count'] >= 0)
        or _parse_iso_utc(obs_hit.get('last_hit_at')) is not None
    ):
        hit_count = obs_hit['count'] if (type(obs_hit.get('count')) is int and obs_hit['count'] >= 0) else None
        hit_ts = _iso_utc(_parse_iso_utc(obs_hit.get('last_hit_at'))) if obs_hit.get('last_hit_at') else None
        target_hit = {
            'state': 'confirmed' if (hit_count or 0) > 0 or hit_ts is not None else 'pending',
            'observed': True,
            'count': hit_count,
            'last_hit_at': hit_ts,
            'evidence': 'request_hit_counter',
        }
    else:
        target_hit = {
            'state': 'unobserved',
            'observed': False,
            'count': None,
            'last_hit_at': None,
            'evidence': 'no_request_hit_counter',
        }

    obs_client = observation.get('client_reflected') if isinstance(observation, dict) else None
    if isinstance(obs_client, dict) and _parse_iso_utc(obs_client.get('last_reflected_at')) is not None:
        client_reflected = {
            'state': 'confirmed',
            'observed': True,
            'last_reflected_at': _iso_utc(_parse_iso_utc(obs_client.get('last_reflected_at'))),
            'client_version': str(obs_client.get('client_version', ''))[:32] or None,
            'evidence': 'client_flag_sync_report',
        }
    else:
        client_reflected = {
            'state': 'unobserved',
            'observed': False,
            'last_reflected_at': None,
            'client_version': None,
            'evidence': 'no_client_reflection_feed',
        }

    return {
        'config_written': config_written,
        'service_loaded': service_loaded,
        'target_hit': target_hit,
        'client_reflected': client_reflected,
    }


def _scrub_reason(raw: object) -> str:
    if type(raw) is not str:
        raise ValueError('reason required')
    cleaned = ' '.join(_EMAIL_RE.sub('[redacted-email]', raw.replace('\x00', '')).split())
    if not 1 <= len(cleaned) <= 280 or not cleaned.isprintable():
        raise ValueError('invalid reason')
    return cleaned


def _parse_killable(raw: str | None) -> frozenset[str]:
    if raw is None or not raw.strip():
        return DEFAULT_KILLABLE_SWITCHES
    chosen = set()
    for part in raw.split(','):
        key = part.strip()
        if not key or safe_kill_value(key) is None:
            raise ValueError(f'non-killable switch configured: {key}')
        chosen.add(key)
    return frozenset(chosen)


def _read_raw_file(path: Path) -> tuple[bytes, bool, int, str | None]:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return b'', False, 0o644, None
    with os.fdopen(fd, 'rb') as handle:
        meta = os.fstat(handle.fileno())
        if (not stat.S_ISREG(meta.st_mode) or meta.st_mode & 0o022
                or meta.st_uid not in (0, os.getuid())):
            raise AgentError('unavailable', 'unsafe switches file')
        raw = handle.read(MAX_FILE_BYTES + 1)
        if len(raw) > MAX_FILE_BYTES:
            raise AgentError('unavailable', 'switches file too large')
        updated = _iso_utc(datetime.fromtimestamp(meta.st_mtime, timezone.utc))
        return raw, True, stat.S_IMODE(meta.st_mode) & 0o644 or 0o644, updated


def _validated_values(path: Path) -> dict[str, str]:
    merged: dict[str, str] = {}
    for role in ('api', 'worker'):
        merged.update(hot_switches.read(role, path))
    return merged


def _build_updated_bytes(existing_raw: bytes, key: str, value: str) -> bytes:
    lines = existing_raw.decode('utf-8').splitlines() if existing_raw else []
    replaced = False
    out: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith('#'):
            out.append(line)
            continue
        name, sep, _old = line.partition('=')
        if sep and name == key:
            if not replaced:
                out.append(f'{key}={value}')
                replaced = True
            continue
        out.append(line)
    if not replaced:
        out.append(f'{key}={value}')
    encoded = ('\n'.join(out) + '\n').encode('utf-8')
    if len(encoded) > MAX_FILE_BYTES:
        raise AgentError('invalid', 'resulting switches file too large')
    return encoded


def _fsync_dir(directory: Path) -> None:
    try:
        dir_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    except OSError:
        return
    try:
        os.fsync(dir_fd)
    except OSError:
        pass
    finally:
        os.close(dir_fd)


def _atomic_write_validated(path: Path, candidate: bytes, mode: int) -> None:
    tmp_name = f'.switches.tmp.{os.getpid()}.{threading.get_ident()}'
    tmp_path = path.parent / tmp_name
    if tmp_path.exists() or tmp_path.is_symlink():
        tmp_path.unlink()
    fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(candidate)
            handle.flush()
            os.fsync(handle.fileno())
        tmp_path.chmod(mode)
        # Authoritative validation via deploy/hk/hot_switches.py BEFORE replacing target.
        for role in ('api', 'worker'):
            hot_switches.read(role, tmp_path)
        os.replace(tmp_path, path)
        _fsync_dir(path.parent)
    except BaseException:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


def _default_reload_fn(api_container: str, worker_container: str):
    def reload(roles: tuple[str, ...]) -> dict[str, dict]:
        targets = {'api': api_container, 'worker': worker_container}
        out: dict[str, dict] = {}
        for role in roles:
            name = targets[role]
            if not CONTAINER_RE.fullmatch(name):
                out[role] = {'container': name, 'signaled': False, 'ok': False, 'detail': 'invalid_container'}
                continue
            try:
                proc = subprocess.run(
                    ['docker', 'kill', '-s', 'HUP', name],
                    capture_output=True, text=True, timeout=10, check=False,
                )
                out[role] = {
                    'container': name,
                    'signaled': True,
                    'ok': proc.returncode == 0,
                    'detail': 'ok' if proc.returncode == 0 else 'signal_failed',
                }
            except (OSError, subprocess.SubprocessError):
                out[role] = {'container': name, 'signaled': True, 'ok': False, 'detail': 'signal_error'}
        return out
    return reload


def _default_status_fn(api_container: str, worker_container: str):
    def status() -> dict[str, dict]:
        out: dict[str, dict] = {}
        for role, name in (('api', api_container), ('worker', worker_container)):
            loaded_at: str | None = None
            if CONTAINER_RE.fullmatch(name):
                try:
                    proc = subprocess.run(
                        ['docker', 'inspect', '--format', '{{.State.StartedAt}}', name],
                        capture_output=True, text=True, timeout=5, check=False,
                    )
                    if proc.returncode == 0:
                        raw_ts = proc.stdout.strip()
                        if raw_ts and len(raw_ts) <= 64:
                            loaded_at = raw_ts
                except (OSError, subprocess.SubprocessError):
                    loaded_at = None
            out[role] = {'name': name, 'loaded_at': loaded_at}
        return out
    return status


class HotSwitchAgent:
    def __init__(
        self,
        switches_path: Path,
        *,
        audit_log: Path | None = None,
        killable: frozenset[str] | None = None,
        reload_enabled: bool = False,
        reload_fn=None,
        status_fn=None,
        telemetry_fn=None,
        api_container: str = 'g2c-beta-api-1',
        worker_container: str = 'g2c-beta-worker-1',
        clock=None,
    ) -> None:
        self._path = Path(switches_path)
        self._audit_log = Path(audit_log) if audit_log is not None else None
        self._killable = DEFAULT_KILLABLE_SWITCHES if killable is None else killable
        if self._killable & SAFETY_PROTECTED_SWITCHES:
            raise ValueError('killable switches must not overlap SAFETY_PROTECTED_SWITCHES')
        self._reload_enabled = reload_enabled
        self._api_container = api_container
        self._worker_container = worker_container
        self._reload_fn = reload_fn if reload_fn is not None else (
            _default_reload_fn(api_container, worker_container) if reload_enabled else None
        )
        self._status_fn = status_fn if status_fn is not None else (
            _default_status_fn(api_container, worker_container) if reload_enabled else None
        )
        self._telemetry_fn = telemetry_fn
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._lock = threading.Lock()
        self._loaded_at: dict[str, str | None] = {'api': None, 'worker': None}

    @contextmanager
    def _file_lock(self):
        with self._lock:
            parent = self._path.parent
            info = parent.lstat()
            if not stat.S_ISDIR(info.st_mode):
                raise AgentError('unavailable', 'switches dir invalid')
            lock_fd = os.open(parent / 'switches.lock', os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
            with os.fdopen(lock_fd, 'rb') as handle:
                fcntl.flock(handle, fcntl.LOCK_EX)
                yield

    def _append_audit(self, entry: dict) -> None:
        if self._audit_log is None:
            return
        line = json.dumps(entry, ensure_ascii=True, separators=(',', ':')).encode('ascii') + b'\n'
        fd = os.open(self._audit_log, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'ab') as handle:
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())

    def _containers(self) -> dict[str, dict]:
        if self._status_fn is not None:
            try:
                inspected = self._status_fn()
                out: dict[str, dict] = {}
                for role, default_name in (('api', self._api_container), ('worker', self._worker_container)):
                    item = inspected.get(role, {}) if isinstance(inspected, dict) else {}
                    out[role] = {
                        'name': str(item.get('name', default_name))[:64],
                        'loaded_at': self._loaded_at.get(role) or item.get('loaded_at'),
                    }
                return out
            except Exception:
                pass
        return {
            'api': {'name': self._api_container, 'loaded_at': self._loaded_at.get('api')},
            'worker': {'name': self._worker_container, 'loaded_at': self._loaded_at.get('worker')},
        }

    def _observations(self) -> dict[str, dict]:
        if self._telemetry_fn is None:
            return {}
        try:
            data = self._telemetry_fn()
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def read_live(self, staff: str) -> dict:
        if type(staff) is not str or not STAFF_RE.fullmatch(staff):
            raise ValueError('invalid staff')
        with self._file_lock():
            raw, exists, _mode, updated_at = _read_raw_file(self._path)
            sha = hashlib.sha256(raw).hexdigest()
            try:
                values = _validated_values(self._path) if exists else {}
            except ValueError:
                raise AgentError('unavailable', 'switches file invalid') from None
            containers = self._containers()
            observations = self._observations()
            lifecycle_by_key: dict[str, dict] = {}
            for key in sorted(set(values) | set(self._killable)):
                roles = tuple(role for role in ('api', 'worker') if key in hot_switches.HOT[role])
                lifecycle_by_key[key] = _build_lifecycle(
                    key,
                    written=key in values,
                    written_value=values.get(key),
                    written_at=updated_at,
                    roles=roles,
                    containers=containers,
                    observation=observations.get(key),
                )
            return {
                'values': values,
                'sha256': sha,
                'exists': exists,
                'updated_at': updated_at,
                'containers': containers,
                'killable': sorted(self._killable),
                'reload_enabled': self._reload_enabled or (self._reload_fn is not None),
                'lifecycle_by_key': lifecycle_by_key,
            }

    def _maybe_reload(self, key: str, send_sighup: bool, now_iso: str) -> dict[str, dict]:
        roles = tuple(role for role in ('api', 'worker') if key in hot_switches.HOT[role])
        if not send_sighup or self._reload_fn is None or not roles:
            return {role: {'signaled': False, 'ok': True, 'detail': 'skipped'} for role in roles}
        try:
            result = self._reload_fn(roles)
        except Exception:
            return {role: {'signaled': True, 'ok': False, 'detail': 'signal_error'} for role in roles}
        for role in roles:
            if isinstance(result, dict) and isinstance(result.get(role), dict) and result[role].get('ok') is True:
                self._loaded_at[role] = now_iso
        return result

    def apply_approved(
        self,
        *,
        staff: str,
        request_id: str,
        author: str,
        reviewer: str,
        key: str,
        value: str,
        expected_sha256: str,
        reason: str,
        send_sighup: bool,
    ) -> dict:
        if (type(staff) is not str or not STAFF_RE.fullmatch(staff)
                or type(author) is not str or not STAFF_RE.fullmatch(author)
                or type(reviewer) is not str or not STAFF_RE.fullmatch(reviewer)
                or type(request_id) is not str or not HEX32_RE.fullmatch(request_id)
                or type(expected_sha256) is not str or not HEX64_RE.fullmatch(expected_sha256)
                or type(key) is not str or type(value) is not str
                or type(send_sighup) is not bool):
            raise ValueError('invalid apply params')
        clean_reason = _scrub_reason(reason)
        if author == reviewer or staff == author:
            raise AgentError('invalid', 'four_eyes_violation')
        if key not in hot_switches.KNOWN or key in hot_switches.STRUCTURAL or not hot_switches.valid_value(key, value):
            raise AgentError('invalid', 'invalid_hot_switch_value')

        now_iso = _iso_utc(self._clock())
        with self._file_lock():
            raw, exists, mode, _updated = _read_raw_file(self._path)
            before_sha = hashlib.sha256(raw).hexdigest()
            if before_sha != expected_sha256:
                self._append_audit({
                    'ts': now_iso, 'op': 'apply_approved', 'outcome': 'conflict',
                    'request_id': request_id, 'author': author, 'reviewer': reviewer, 'staff': staff,
                    'key': key, 'before_sha256': before_sha, 'expected_sha256': expected_sha256,
                    'reason': clean_reason,
                })
                raise AgentError('conflict', 'baseline_sha_mismatch')
            before_values = _validated_values(self._path) if exists else {}
            candidate = _build_updated_bytes(raw, key, value)
            try:
                _atomic_write_validated(self._path, candidate, mode)
            except ValueError:
                raise AgentError('invalid', 'candidate_validation_failed') from None
            after_raw, _after_exists, _after_mode, _after_updated = _read_raw_file(self._path)
            after_sha = hashlib.sha256(after_raw).hexdigest()
            readback = _validated_values(self._path)
            verified = readback.get(key) == value
            roles = tuple(role for role in ('api', 'worker') if key in hot_switches.HOT[role])
            reload_active = self._reload_enabled or (self._reload_fn is not None)
            reload_res = self._maybe_reload(key, send_sighup, now_iso) if verified else {}
            reload_bad = (
                verified and send_sighup and reload_active and bool(roles)
                and _reload_failed(reload_res, roles)
            )
            outcome = 'verify_failed' if not verified else ('reload_failed' if reload_bad else 'ok')
            self._append_audit({
                'ts': now_iso, 'op': 'apply_approved', 'outcome': outcome,
                'request_id': request_id, 'author': author, 'reviewer': reviewer, 'staff': staff,
                'key': key, 'before_value': hot_switches.summary({key: before_values[key]}) if key in before_values else '-',
                'after_value': hot_switches.summary({key: value}),
                'before_sha256': before_sha, 'after_sha256': after_sha,
                'verified': verified, 'reload': reload_res, 'reason': clean_reason,
            })
            if not verified:
                raise AgentError(
                    'verify_failed', 'readback_mismatch',
                    payload={'verified': False, 'reload': reload_res},
                )
            applied_lifecycle = _build_lifecycle(
                key,
                written=True,
                written_value=value,
                written_at=now_iso,
                roles=roles,
                reload_res=reload_res,
                reload_failed=reload_bad,
                reload_skipped=not (send_sighup and reload_active),
                observation=self._observations().get(key),
            )
            applied_payload = {
                'key': key,
                'value': value,
                'before_value': before_values.get(key),
                'before_sha256': before_sha,
                'after_sha256': after_sha,
                'verified': True,
                'reload': reload_res,
                'applied_at': now_iso,
                'lifecycle': applied_lifecycle,
            }
            if reload_bad:
                raise AgentError(
                    'reload_failed', 'sighup_reload_failed',
                    payload={'verified': True, 'reload': reload_res, 'applied': applied_payload},
                )
            return applied_payload

    def kill_switch(self, *, staff: str, key: str, reason: str, send_sighup: bool) -> dict:
        if (type(staff) is not str or not STAFF_RE.fullmatch(staff)
                or type(key) is not str or type(send_sighup) is not bool):
            raise ValueError('invalid kill params')
        clean_reason = _scrub_reason(reason)
        if key not in self._killable:
            raise AgentError('invalid', 'switch_not_killable')
        target = safe_kill_value(key)
        if target is None:
            raise AgentError('invalid', 'switch_not_killable')

        now_iso = _iso_utc(self._clock())
        with self._file_lock():
            raw, exists, mode, _updated = _read_raw_file(self._path)
            before_sha = hashlib.sha256(raw).hexdigest()
            before_values = _validated_values(self._path) if exists else {}
            candidate = _build_updated_bytes(raw, key, target)
            try:
                _atomic_write_validated(self._path, candidate, mode)
            except ValueError:
                raise AgentError('invalid', 'candidate_validation_failed') from None
            after_raw, _after_exists, _after_mode, _after_updated = _read_raw_file(self._path)
            after_sha = hashlib.sha256(after_raw).hexdigest()
            readback = _validated_values(self._path)
            verified = readback.get(key) == target
            roles = tuple(role for role in ('api', 'worker') if key in hot_switches.HOT[role])
            reload_active = self._reload_enabled or (self._reload_fn is not None)
            reload_res = self._maybe_reload(key, send_sighup, now_iso) if verified else {}
            reload_bad = (
                verified and send_sighup and reload_active and bool(roles)
                and _reload_failed(reload_res, roles)
            )
            outcome = 'verify_failed' if not verified else ('reload_failed' if reload_bad else 'ok')
            self._append_audit({
                'ts': now_iso, 'op': 'kill_switch', 'outcome': outcome,
                'staff': staff, 'key': key,
                'before_value': hot_switches.summary({key: before_values[key]}) if key in before_values else '-',
                'after_value': target,
                'before_sha256': before_sha, 'after_sha256': after_sha,
                'verified': verified, 'reload': reload_res, 'reason': clean_reason,
            })
            if not verified:
                raise AgentError(
                    'verify_failed', 'readback_mismatch',
                    payload={'verified': False, 'reload': reload_res},
                )
            killed_lifecycle = _build_lifecycle(
                key,
                written=True,
                written_value=target,
                written_at=now_iso,
                roles=roles,
                reload_res=reload_res,
                reload_failed=reload_bad,
                reload_skipped=not (send_sighup and reload_active),
                observation=self._observations().get(key),
            )
            killed_payload = {
                'key': key,
                'value': target,
                'before_value': before_values.get(key),
                'before_sha256': before_sha,
                'after_sha256': after_sha,
                'verified': True,
                'reload': reload_res,
                'applied_at': now_iso,
                'lifecycle': killed_lifecycle,
            }
            if reload_bad:
                raise AgentError(
                    'reload_failed', 'sighup_reload_failed',
                    payload={'verified': True, 'reload': reload_res, 'killed': killed_payload},
                )
            return killed_payload


def load_agent(environ=os.environ, **kwargs) -> HotSwitchAgent | None:
    if not enabled(environ):
        return None
    switches_path = Path(environ.get(FILE_ENV, '').strip() or DEFAULT_FILE)
    if not switches_path.is_absolute():
        raise ValueError('absolute switches file path required')
    audit_raw = environ.get(AUDIT_LOG_ENV, '').strip()
    audit_log = Path(audit_raw) if audit_raw else None
    if audit_log is not None and not audit_log.is_absolute():
        raise ValueError('absolute audit log path required')
    killable = _parse_killable(environ.get(KILLABLE_ENV))
    reload_flag = environ.get(RELOAD_ENABLED_ENV, '')
    if reload_flag not in ('', '0', '1'):
        raise ValueError('explicit reload flag required')
    return HotSwitchAgent(
        switches_path,
        audit_log=audit_log,
        killable=killable,
        reload_enabled=reload_flag == '1',
        api_container=environ.get(API_CONTAINER_ENV, 'g2c-beta-api-1').strip() or 'g2c-beta-api-1',
        worker_container=environ.get(WORKER_CONTAINER_ENV, 'g2c-beta-worker-1').strip() or 'g2c-beta-worker-1',
        **kwargs,
    )


def answer(agent: HotSwitchAgent, raw: bytes) -> dict:
    try:
        if not raw.endswith(b'\n') or len(raw) > MAX_REQUEST:
            raise ValueError('request too long')
        request = json.loads(
            raw[:-1].decode('utf-8'),
            object_pairs_hook=reject_duplicates(ValueError, 'duplicate agent field'),
        )
        if (type(request) is not dict or request.get('version') != VERSION
                or type(request.get('op')) is not str or request['op'] not in OPS
                or set(request) != OPS[request['op']]):
            raise ValueError('agent request shape')
        op = request['op']
        if op == 'read_live':
            return {'outcome': 'ok', 'live': agent.read_live(request['staff'])}
        if op == 'apply_approved':
            applied = agent.apply_approved(
                staff=request['staff'],
                request_id=request['request_id'],
                author=request['author'],
                reviewer=request['reviewer'],
                key=request['key'],
                value=request['value'],
                expected_sha256=request['expected_sha256'],
                reason=request['reason'],
                send_sighup=request['send_sighup'],
            )
            return {'outcome': 'ok', 'applied': applied}
        killed = agent.kill_switch(
            staff=request['staff'],
            key=request['key'],
            reason=request['reason'],
            send_sighup=request['send_sighup'],
        )
        return {'outcome': 'ok', 'killed': killed}
    except AgentError as exc:
        reply = {'outcome': exc.outcome}
        if isinstance(exc.payload, dict):
            reply.update(exc.payload)
        return reply
    except (ValueError, UnicodeError):
        return {'outcome': 'invalid'}
    except Exception:
        return {'outcome': 'unavailable'}


def _check_directory(root: Path) -> int:
    info = root.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) not in (0o750, 0o2750)):
        raise ValueError('owned hot switch agent socket directory required')
    return info.st_gid


@contextmanager
def agent_socket(environ=os.environ, *, path: Path | None = None, agent: HotSwitchAgent | None = None):
    agent = agent if agent is not None else load_agent(environ)
    if agent is None:
        yield
        return
    path = Path(path or SOCKET)
    group = _check_directory(path.parent)
    lock = os.open(path.parent / 'agent.lock', os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    with os.fdopen(lock, 'rb') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('hot switch agent socket already served') from None
        with _serve(path, group, agent):
            yield


@contextmanager
def _serve(path: Path, group: int, agent: HotSwitchAgent):
    if path.exists() or path.is_symlink():
        meta = path.lstat()
        if not stat.S_ISSOCK(meta.st_mode) or meta.st_uid != os.getuid():
            raise ValueError('original hot switch agent socket required')
        path.unlink()

    class Handler(StreamRequestHandler):
        def handle(self):
            self.request.settimeout(12)
            try:
                result = answer(agent, self.rfile.readline(MAX_REQUEST + 1))
            except OSError:
                return
            try:
                self.wfile.write(json.dumps(result, ensure_ascii=True, separators=(',', ':')).encode('ascii') + b'\n')
            except OSError:
                pass

    with UnixStreamServer(str(path), Handler) as server:
        os.chown(path, -1, group)
        path.chmod(0o660)
        thread = threading.Thread(target=server.serve_forever, name='g2c-hot-switch-agent', daemon=True)
        thread.start()
        try:
            yield
        finally:
            server.shutdown()
            thread.join()
            path.unlink()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Opt-in controlled hot-switch agent Unix socket')
    parser.add_argument('command', choices=('serve',))
    parser.add_argument('--socket', type=Path, default=SOCKET)
    args = parser.parse_args(argv)
    agent = load_agent()
    if agent is None:
        return 0
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda _s, _f: stop.set())
    with agent_socket(path=args.socket, agent=agent):
        stop.wait()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
