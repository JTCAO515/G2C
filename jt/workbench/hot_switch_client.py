"""Client and PostgreSQL-backed dual-review store for the controlled HK hot-switch agent (OW3 #3567).

Off unless `JT_WORKBENCH_HOT_SWITCH_SOCKET` points to the mounted `agent.sock` file (`HOT-SWITCH-AGENT.1`).
The host agent (`deploy/hk/hot_switch_agent.py`) is the sole authority for validating against
`deploy/hk/hot_switches.py`, atomic `switches.env` writes, optional `SIGHUP`, and readback verification.

Transaction audit rule:
  Every denial/failure audit row is appended inside `with auth.store.locked(), self._lock:`, then the
  `with` block exits cleanly so PostgreSQL commits, and ONLY THEN is the exception raised.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import json
from pathlib import Path
import re
import secrets
import socket
from threading import RLock
from typing import TYPE_CHECKING

from fastapi import HTTPException

from .auth import AccessDenied, Auth
from .server_switch_review import four_eyes_admin
from .store import AuditAction, AuditEvent, AuditResult, Role

if TYPE_CHECKING:
    from .postgres import PostgresStore

SOCKET_VARIABLE = "JT_WORKBENCH_HOT_SWITCH_SOCKET"
VERSION = "HOT-SWITCH-AGENT.1"
MAX_ANSWER = 256 * 1024
TIMEOUT = 15.0

SWITCH_KEY_RE = re.compile(r"[A-Z][A-Z0-9_]{1,80}")
HEX32_RE = re.compile(r"[0-9a-f]{32}")
HEX64_RE = re.compile(r"[0-9a-f]{64}")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")


class HotSwitchUnavailable(Exception):
    """Agent socket unconfigured, unreachable, or returned an invalid response."""


class HotSwitchConflict(Exception):
    """Baseline SHA-256 or request state drifted."""


class HotSwitchRejected(Exception):
    """Agent rejected the switch key, value, killability, or four-eyes constraint."""


class HotSwitchVerifyFailed(Exception):
    """Write finished but automatic readback verification failed."""


class HotSwitchReloadFailed(Exception):
    """Write and readback succeeded, but container SIGHUP reload failed."""

    def __init__(
        self,
        message: str = "sighup_reload_failed",
        *,
        result: SwitchApplyResult | None = None,
        payload: dict | None = None,
    ) -> None:
        super().__init__(message)
        self.result = result
        self.payload = payload


def _scrub_reason(raw: str | None) -> str:
    if not isinstance(raw, str):
        return ""
    cleaned = " ".join(_EMAIL_RE.sub("[redacted-email]", raw.replace("\x00", "")).split())
    return cleaned[:280] if cleaned.isprintable() else ""


def _unique(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate field")
    return result


def socket_path(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute() or path.name != "agent.sock":
        raise RuntimeError("invalid hot switch agent socket path")
    return path


def _validate_with_host_module(key: str, value: str) -> None:
    """Delegate pre-validation to deploy/hk/hot_switches.py when importable (no parallel validator)."""
    try:
        from deploy.hk import hot_switches
    except Exception:
        # In minimal images without deploy/hk/configuration.py, the host agent enforces hot_switches.py.
        if not SWITCH_KEY_RE.fullmatch(key) or not 1 <= len(value) <= 4096 or "\x00" in value or "\n" in value:
            raise ValueError("invalid switch key or value")
        return
    if key not in hot_switches.KNOWN or key in hot_switches.STRUCTURAL or not hot_switches.valid_value(key, value):
        raise ValueError("invalid_hot_switch_value")


@dataclass(frozen=True)
class ContainerLoadInfo:
    name: str
    loaded_at: str | None


LIFECYCLE_STATES = frozenset({"confirmed", "pending", "failed", "unobserved", "unknown"})


@dataclass(frozen=True)
class SwitchStageStatus:
    state: str
    observed: bool
    evidence: str
    at: str | None = None
    value: str | None = None
    count: int | None = None
    client_version: str | None = None

    def to_dict(self) -> dict:
        out = {
            "state": self.state,
            "observed": self.observed,
            "evidence": self.evidence,
            "at": self.at,
        }
        if self.value is not None:
            out["value"] = self.value
        if self.count is not None:
            out["count"] = self.count
        if self.client_version is not None:
            out["client_version"] = self.client_version
        return out


@dataclass(frozen=True)
class SwitchLifecycle:
    config_written: SwitchStageStatus
    service_loaded: SwitchStageStatus
    target_hit: SwitchStageStatus
    client_reflected: SwitchStageStatus

    def to_dict(self) -> dict:
        return {
            "config_written": self.config_written.to_dict(),
            "service_loaded": self.service_loaded.to_dict(),
            "target_hit": self.target_hit.to_dict(),
            "client_reflected": self.client_reflected.to_dict(),
        }


def _unobserved_stage(evidence: str) -> SwitchStageStatus:
    return SwitchStageStatus(state="unobserved", observed=False, evidence=evidence)


def _parse_stage(raw: object, *, default_evidence: str, allow_count: bool = False, allow_client_ver: bool = False) -> SwitchStageStatus:
    if type(raw) is not dict:
        return _unobserved_stage(default_evidence)
    state = raw.get("state")
    if type(state) is not str or state not in LIFECYCLE_STATES:
        return _unobserved_stage(default_evidence)
    observed = raw.get("observed") is True
    if state == "confirmed" and not observed:
        return _unobserved_stage(default_evidence)
    evidence = str(raw.get("evidence") or default_evidence)[:64]
    at_val = raw.get("at") or raw.get("last_hit_at") or raw.get("last_reflected_at")
    at = str(at_val)[:64] if isinstance(at_val, str) and at_val.strip() else None
    val = str(raw["value"])[:256] if isinstance(raw.get("value"), str) else None
    count = None
    if allow_count:
        c = raw.get("count")
        if type(c) is int and c >= 0:
            count = c
        elif state == "confirmed" and at is None:
            return _unobserved_stage(default_evidence)
    client_ver = None
    if allow_client_ver:
        if state == "confirmed" and at is None:
            return _unobserved_stage(default_evidence)
        if isinstance(raw.get("client_version"), str) and raw["client_version"].strip():
            client_ver = raw["client_version"].strip()[:32]
    return SwitchStageStatus(
        state=state,
        observed=observed,
        evidence=evidence,
        at=at,
        value=val,
        count=count,
        client_version=client_ver,
    )


def default_lifecycle(
    *,
    written: bool,
    written_value: str | None = None,
    written_at: str | None = None,
    service_state: str = "unobserved",
    service_evidence: str = "process_load_time_unobserved",
) -> SwitchLifecycle:
    return SwitchLifecycle(
        config_written=SwitchStageStatus(
            state="confirmed" if written else "pending",
            observed=written,
            value=written_value,
            at=written_at if written else None,
            evidence="switches_env_readback_verified" if written else "not_set_in_switches_env",
        ),
        service_loaded=SwitchStageStatus(
            state=service_state if service_state in LIFECYCLE_STATES else "unobserved",
            observed=service_state in ("confirmed", "failed"),
            evidence=service_evidence,
        ),
        target_hit=_unobserved_stage("no_request_hit_counter"),
        client_reflected=_unobserved_stage("no_client_reflection_feed"),
    )


def _parse_lifecycle(raw: object, *, fallback: SwitchLifecycle) -> SwitchLifecycle:
    if type(raw) is not dict:
        return fallback
    return SwitchLifecycle(
        config_written=_parse_stage(raw.get("config_written"), default_evidence="config_state_unobserved"),
        service_loaded=_parse_stage(raw.get("service_loaded"), default_evidence="process_load_time_unobserved"),
        target_hit=_parse_stage(raw.get("target_hit"), default_evidence="no_request_hit_counter", allow_count=True),
        client_reflected=_parse_stage(raw.get("client_reflected"), default_evidence="no_client_reflection_feed", allow_client_ver=True),
    )


@dataclass(frozen=True)
class LiveSwitchSnapshot:
    values: dict[str, str]
    sha256: str
    exists: bool
    updated_at: str | None
    containers: dict[str, ContainerLoadInfo]
    killable: frozenset[str]
    reload_enabled: bool
    lifecycle_by_key: dict[str, SwitchLifecycle] = field(default_factory=dict)


@dataclass(frozen=True)
class SwitchApplyResult:
    key: str
    value: str
    before_value: str | None
    before_sha256: str
    after_sha256: str
    verified: bool
    reload: dict[str, dict]
    applied_at: str
    lifecycle: SwitchLifecycle | None = None


@dataclass(frozen=True)
class SwitchChangeRequest:
    request_id: str
    switch_key: str
    before_value: str | None
    target_value: str
    baseline_sha256: str
    reason: str
    author: str
    created_at: int
    state: str
    reviewer: str | None = None
    reviewed_at: int | None = None
    review_note: str | None = None
    applied_by: str | None = None
    applied_at: int | None = None
    applied_sha256: str | None = None
    readback_verified: bool = False


@dataclass(frozen=True)
class SwitchAuditEntry:
    timestamp: int
    actor: str
    action: str
    request_id: str | None
    switch_key: str
    target_value: str | None
    before_sha256: str | None
    after_sha256: str | None
    readback_verified: bool
    outcome: str
    reason: str


class HotSwitchClient:
    def __init__(self, path: Path, *, timeout: float = TIMEOUT) -> None:
        self._path, self._timeout = socket_path(str(path)), timeout

    def _call(self, request: dict) -> dict:
        line = json.dumps(dict(request, version=VERSION), separators=(",", ":")).encode("ascii") + b"\n"
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(self._timeout)
                client.connect(str(self._path))
                client.sendall(line)
                with client.makefile("rb") as stream:
                    raw = stream.readline(MAX_ANSWER + 1)
        except OSError:
            raise HotSwitchUnavailable("socket") from None
        if not raw.endswith(b"\n") or len(raw) > MAX_ANSWER:
            raise HotSwitchUnavailable("answer")
        try:
            answer = json.loads(raw, object_pairs_hook=_unique)
        except (ValueError, RecursionError):
            raise HotSwitchUnavailable("answer") from None
        if type(answer) is not dict or "outcome" not in answer:
            raise HotSwitchUnavailable("answer")
        outcome = answer["outcome"]
        if outcome == "conflict":
            raise HotSwitchConflict("baseline_sha_mismatch")
        if outcome == "verify_failed":
            raise HotSwitchVerifyFailed("readback_mismatch")
        if outcome == "reload_failed":
            raise HotSwitchReloadFailed("sighup_reload_failed", payload=answer)
        if outcome == "invalid":
            raise HotSwitchRejected("agent_rejected")
        if outcome != "ok":
            raise HotSwitchUnavailable(str(outcome))
        return answer

    def read_live(self, staff: str) -> LiveSwitchSnapshot:
        answer = self._call({"op": "read_live", "staff": staff})
        live = answer.get("live")
        if type(live) is not dict:
            raise HotSwitchUnavailable("bad live snapshot")
        sha = live.get("sha256")
        if type(sha) is not str or not HEX64_RE.fullmatch(sha):
            raise HotSwitchUnavailable("bad sha256")
        values = live.get("values")
        if type(values) is not dict or any(type(k) is not str or type(v) is not str for k, v in values.items()):
            raise HotSwitchUnavailable("bad values")
        killable_raw = live.get("killable", [])
        if type(killable_raw) is not list or any(type(k) is not str for k in killable_raw):
            raise HotSwitchUnavailable("bad killable")
        containers_raw = live.get("containers", {})
        containers: dict[str, ContainerLoadInfo] = {}
        if type(containers_raw) is dict:
            for role in ("api", "worker"):
                info = containers_raw.get(role)
                if type(info) is dict:
                    containers[role] = ContainerLoadInfo(
                        name=str(info.get("name", role))[:64],
                        loaded_at=str(info["loaded_at"])[:64] if isinstance(info.get("loaded_at"), str) else None,
                    )
        updated_at = str(live["updated_at"])[:64] if isinstance(live.get("updated_at"), str) else None
        killable = frozenset(k for k in killable_raw if SWITCH_KEY_RE.fullmatch(k))
        lc_raw = live.get("lifecycle_by_key")
        lifecycle_by_key: dict[str, SwitchLifecycle] = {}
        for key in sorted(set(values) | set(killable)):
            fallback = default_lifecycle(
                written=key in values,
                written_value=values.get(key),
                written_at=updated_at,
                service_state="pending" if key not in values else "unobserved",
                service_evidence="config_not_written" if key not in values else "process_load_time_unobserved",
            )
            lifecycle_by_key[key] = _parse_lifecycle(
                lc_raw.get(key) if isinstance(lc_raw, dict) else None,
                fallback=fallback,
            )
        return LiveSwitchSnapshot(
            values=dict(values),
            sha256=sha,
            exists=bool(live.get("exists") is True),
            updated_at=updated_at,
            containers=containers,
            killable=killable,
            reload_enabled=bool(live.get("reload_enabled") is True),
            lifecycle_by_key=lifecycle_by_key,
        )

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
        send_sighup: bool = True,
    ) -> SwitchApplyResult:
        try:
            answer = self._call({
                "op": "apply_approved",
                "staff": staff,
                "request_id": request_id,
                "author": author,
                "reviewer": reviewer,
                "key": key,
                "value": value,
                "expected_sha256": expected_sha256,
                "reason": reason,
                "send_sighup": send_sighup,
            })
        except HotSwitchReloadFailed as exc:
            parsed = None
            if isinstance(exc.payload, dict) and isinstance(exc.payload.get("applied"), dict):
                try:
                    parsed = _parse_apply_result(exc.payload["applied"], expected_key=key, expected_value=value)
                except (HotSwitchUnavailable, HotSwitchVerifyFailed):
                    parsed = None
            raise HotSwitchReloadFailed("sighup_reload_failed", result=parsed, payload=exc.payload) from None
        return _parse_apply_result(answer.get("applied"), expected_key=key, expected_value=value)

    def kill_switch(
        self,
        *,
        staff: str,
        key: str,
        reason: str,
        send_sighup: bool = True,
    ) -> SwitchApplyResult:
        try:
            answer = self._call({
                "op": "kill_switch",
                "staff": staff,
                "key": key,
                "reason": reason,
                "send_sighup": send_sighup,
            })
        except HotSwitchReloadFailed as exc:
            parsed = None
            if isinstance(exc.payload, dict) and isinstance(exc.payload.get("killed"), dict):
                try:
                    parsed = _parse_apply_result(exc.payload["killed"], expected_key=key, expected_value=None)
                except (HotSwitchUnavailable, HotSwitchVerifyFailed):
                    parsed = None
            raise HotSwitchReloadFailed("sighup_reload_failed", result=parsed, payload=exc.payload) from None
        return _parse_apply_result(answer.get("killed"), expected_key=key, expected_value=None)


def _parse_apply_result(doc: object, *, expected_key: str, expected_value: str | None) -> SwitchApplyResult:
    if type(doc) is not dict:
        raise HotSwitchUnavailable("bad apply result")
    key = doc.get("key")
    val = doc.get("value")
    before_sha = doc.get("before_sha256")
    after_sha = doc.get("after_sha256")
    verified = doc.get("verified")
    if (key != expected_key or type(val) is not str
            or (expected_value is not None and val != expected_value)
            or type(before_sha) is not str or not HEX64_RE.fullmatch(before_sha)
            or type(after_sha) is not str or not HEX64_RE.fullmatch(after_sha)):
        raise HotSwitchUnavailable("bad apply payload")
    if verified is not True:
        raise HotSwitchVerifyFailed("readback_not_verified")
    applied_at = str(doc.get("applied_at", ""))[:64]
    reload_map = doc.get("reload") if isinstance(doc.get("reload"), dict) else {}
    if reload_map and any(isinstance(v, dict) and v.get("ok") is False for v in reload_map.values()):
        svc_state, svc_ev = "failed", "sighup_reload_failed"
    elif reload_map and all(isinstance(v, dict) and v.get("signaled") is True and v.get("ok") is True for v in reload_map.values()):
        svc_state, svc_ev = "confirmed", "sighup_reload_verified"
    else:
        svc_state, svc_ev = "pending", "sighup_skipped_or_disabled"
    fallback = default_lifecycle(
        written=True,
        written_value=val,
        written_at=applied_at or None,
        service_state=svc_state,
        service_evidence=svc_ev,
    )
    return SwitchApplyResult(
        key=key,
        value=val,
        before_value=str(doc["before_value"]) if isinstance(doc.get("before_value"), str) else None,
        before_sha256=before_sha,
        after_sha256=after_sha,
        verified=True,
        reload=reload_map,
        applied_at=applied_at,
        lifecycle=_parse_lifecycle(doc.get("lifecycle"), fallback=fallback),
    )


def _row_to_request(row) -> SwitchChangeRequest:
    return SwitchChangeRequest(*row)


class HotSwitchStore:
    """Repository backed by `jt_workbench.switch_*` (PostgreSQL) or in-memory dicts (unit tests)."""

    def __init__(self, *, pg: PostgresStore | None = None) -> None:
        self._pg = pg
        self._lock = RLock()
        self._requests: dict[str, SwitchChangeRequest] = {}
        self._audit: list[SwitchAuditEntry] = []

    def _db(self):
        assert self._pg is not None
        return self._pg.ow3_connection()

    def _record_local_audit(
        self,
        now: int,
        actor: str,
        action: str,
        *,
        request_id: str | None,
        switch_key: str,
        target_value: str | None,
        before_sha256: str | None,
        after_sha256: str | None,
        readback_verified: bool,
        outcome: str,
        reason: str,
    ) -> None:
        clean_reason = _scrub_reason(reason) or outcome
        if self._pg is None:
            self._audit.append(SwitchAuditEntry(
                now, actor, action, request_id, switch_key, target_value,
                before_sha256, after_sha256, bool(readback_verified), outcome, clean_reason,
            ))
            return
        self._db().execute("""
            INSERT INTO jt_workbench.switch_audit (
                timestamp, actor, action, request_id, switch_key, target_value,
                before_sha256, after_sha256, readback_verified, outcome, reason
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            now, actor, action, request_id, switch_key, target_value,
            before_sha256, after_sha256, bool(readback_verified), outcome, clean_reason,
        ))

    def _get_locked(self, request_id: str) -> SwitchChangeRequest | None:
        if not HEX32_RE.fullmatch(request_id):
            return None
        if self._pg is None:
            return self._requests.get(request_id)
        row = self._db().execute("""
            SELECT request_id, switch_key, before_value, target_value, baseline_sha256, reason,
                   author, created_at, state, reviewer, reviewed_at, review_note,
                   applied_by, applied_at, applied_sha256, readback_verified
            FROM jt_workbench.switch_change_requests WHERE request_id = %s
        """, (request_id,)).fetchone()
        return _row_to_request(row) if row else None

    def list_requests(self, limit: int = 40) -> tuple[SwitchChangeRequest, ...]:
        if self._pg is None:
            with self._lock:
                return tuple(sorted(self._requests.values(), key=lambda r: (r.created_at, r.request_id), reverse=True)[:limit])
        rows = self._db().execute("""
            SELECT request_id, switch_key, before_value, target_value, baseline_sha256, reason,
                   author, created_at, state, reviewer, reviewed_at, review_note,
                   applied_by, applied_at, applied_sha256, readback_verified
            FROM jt_workbench.switch_change_requests
            ORDER BY created_at DESC, request_id DESC LIMIT %s
        """, (limit,)).fetchall()
        return tuple(_row_to_request(r) for r in rows)

    def recent_audit(self, limit: int = 30) -> tuple[SwitchAuditEntry, ...]:
        if self._pg is None:
            with self._lock:
                return tuple(reversed(self._audit[-limit:]))
        rows = self._db().execute("""
            SELECT timestamp, actor, action, request_id, switch_key, target_value,
                   before_sha256, after_sha256, readback_verified, outcome, reason
            FROM jt_workbench.switch_audit ORDER BY id DESC LIMIT %s
        """, (limit,)).fetchall()
        return tuple(SwitchAuditEntry(*r) for r in rows)

    def create_request(
        self,
        auth: Auth,
        actor: str,
        *,
        switch_key: str,
        target_value: str,
        reason: str,
        client: HotSwitchClient | None,
    ) -> SwitchChangeRequest:
        clean_reason = _scrub_reason(reason)
        if not SWITCH_KEY_RE.fullmatch(switch_key):
            with auth.store.locked(), self._lock:
                now = int(auth.clock())
                self._record_local_audit(
                    now, actor, "request", request_id=None, switch_key="INVALID_KEY",
                    target_value=None, before_sha256=None, after_sha256=None,
                    readback_verified=False, outcome="denied", reason="invalid_switch_key",
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.SWITCH_REQUEST_CREATE, actor, result=AuditResult.DENIED,
                    switch_key="INVALID_KEY", switch_reason="invalid_switch_key",
                ))
            raise HTTPException(400, "开关键格式无效。")
        try:
            _validate_with_host_module(switch_key, target_value)
        except ValueError:
            with auth.store.locked(), self._lock:
                now = int(auth.clock())
                self._record_local_audit(
                    now, actor, "request", request_id=None, switch_key=switch_key,
                    target_value=target_value[:128], before_sha256=None, after_sha256=None,
                    readback_verified=False, outcome="denied", reason="invalid_switch_value",
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.SWITCH_REQUEST_CREATE, actor, result=AuditResult.DENIED,
                    switch_key=switch_key, switch_reason="invalid_switch_value",
                ))
            raise HTTPException(400, "目标值不符合 hot_switches.py 校验规则。") from None
        if not clean_reason:
            with auth.store.locked(), self._lock:
                now = int(auth.clock())
                self._record_local_audit(
                    now, actor, "request", request_id=None, switch_key=switch_key,
                    target_value=target_value[:128], before_sha256=None, after_sha256=None,
                    readback_verified=False, outcome="denied", reason="reason_required",
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.SWITCH_REQUEST_CREATE, actor, result=AuditResult.DENIED,
                    switch_key=switch_key, switch_reason="reason_required",
                ))
            raise HTTPException(400, "请填写变更理由。")
        if client is None:
            with auth.store.locked(), self._lock:
                now = int(auth.clock())
                self._record_local_audit(
                    now, actor, "request", request_id=None, switch_key=switch_key,
                    target_value=target_value[:128], before_sha256=None, after_sha256=None,
                    readback_verified=False, outcome="unavailable", reason="agent_not_configured",
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.SWITCH_REQUEST_CREATE, actor, result=AuditResult.DENIED,
                    switch_key=switch_key, switch_reason="agent_not_configured",
                ))
            raise HotSwitchUnavailable("agent_not_configured")

        try:
            live = client.read_live(actor)
        except HotSwitchUnavailable:
            with auth.store.locked(), self._lock:
                now = int(auth.clock())
                self._record_local_audit(
                    now, actor, "request", request_id=None, switch_key=switch_key,
                    target_value=target_value[:128], before_sha256=None, after_sha256=None,
                    readback_verified=False, outcome="unavailable", reason="agent_unavailable",
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.SWITCH_REQUEST_CREATE, actor, result=AuditResult.DENIED,
                    switch_key=switch_key, switch_reason="agent_unavailable",
                ))
            raise

        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            req = SwitchChangeRequest(
                request_id=secrets.token_hex(16),
                switch_key=switch_key,
                before_value=live.values.get(switch_key),
                target_value=target_value,
                baseline_sha256=live.sha256,
                reason=clean_reason,
                author=actor,
                created_at=now,
                state="pending",
            )
            if self._pg is None:
                self._requests[req.request_id] = req
            else:
                self._db().execute("""
                    INSERT INTO jt_workbench.switch_change_requests (
                        request_id, switch_key, before_value, target_value, baseline_sha256,
                        reason, author, created_at, state
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'pending')
                """, (
                    req.request_id, req.switch_key, req.before_value, req.target_value,
                    req.baseline_sha256, req.reason, req.author, req.created_at,
                ))
            self._record_local_audit(
                now, actor, "request", request_id=req.request_id, switch_key=req.switch_key,
                target_value=req.target_value, before_sha256=req.baseline_sha256, after_sha256=None,
                readback_verified=False, outcome="success", reason=req.reason,
            )
            auth.store.append_audit(AuditEvent(
                now, AuditAction.SWITCH_REQUEST_CREATE, actor, result=AuditResult.SUCCESS,
                switch_key=req.switch_key, switch_reason=req.reason,
            ))
            return req

    def decide_request(
        self,
        auth: Auth,
        actor: str,
        request_id: str,
        action: str,
        raw_note: str,
    ) -> SwitchChangeRequest:
        action_map = {
            "approve": ("approved", AuditAction.SWITCH_REQUEST_APPROVE),
            "reject": ("rejected", AuditAction.SWITCH_REQUEST_REJECT),
            "cancel": ("cancelled", AuditAction.SWITCH_REQUEST_CANCEL),
        }
        if action not in action_map:
            raise HTTPException(400, "未知审批动作。")
        new_state, audit_action = action_map[action]
        note = _scrub_reason(raw_note)
        rejection: Exception | None = None
        updated: SwitchChangeRequest | None = None
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            req = self._get_locked(request_id)
            if req is None:
                self._record_local_audit(
                    now, actor, action, request_id=None, switch_key="UNKNOWN",
                    target_value=None, before_sha256=None, after_sha256=None,
                    readback_verified=False, outcome="denied", reason="request_not_found",
                )
                auth.store.append_audit(AuditEvent(
                    now, audit_action, actor, result=AuditResult.DENIED,
                    switch_key="UNKNOWN", switch_reason="request_not_found",
                ))
                rejection = HTTPException(404, "找不到该开关变更申请。")
            elif req.state != "pending":
                self._record_local_audit(
                    now, actor, action, request_id=req.request_id, switch_key=req.switch_key,
                    target_value=req.target_value, before_sha256=req.baseline_sha256, after_sha256=None,
                    readback_verified=False, outcome="denied", reason="already_decided",
                )
                auth.store.append_audit(AuditEvent(
                    now, audit_action, actor, result=AuditResult.DENIED,
                    switch_key=req.switch_key, switch_reason="already_decided",
                ))
                rejection = HotSwitchConflict("already_decided")
            elif action == "cancel" and actor != req.author:
                self._record_local_audit(
                    now, actor, action, request_id=req.request_id, switch_key=req.switch_key,
                    target_value=req.target_value, before_sha256=req.baseline_sha256, after_sha256=None,
                    readback_verified=False, outcome="denied", reason="only_author_can_cancel",
                )
                auth.store.append_audit(AuditEvent(
                    now, audit_action, actor, result=AuditResult.DENIED,
                    switch_key=req.switch_key, switch_reason="only_author_can_cancel",
                ))
                rejection = AccessDenied()
            elif action in ("approve", "reject") and not four_eyes_admin(auth.store, req.author, actor):
                # Hard four-eyes rule: author can NEVER approve or reject own request.
                self._record_local_audit(
                    now, actor, action, request_id=req.request_id, switch_key=req.switch_key,
                    target_value=req.target_value, before_sha256=req.baseline_sha256, after_sha256=None,
                    readback_verified=False, outcome="denied", reason="four_eyes_self_review_denied",
                )
                auth.store.append_audit(AuditEvent(
                    now, audit_action, actor, result=AuditResult.DENIED,
                    switch_key=req.switch_key, switch_reason="four_eyes_self_review_denied",
                ))
                rejection = AccessDenied()
            elif action == "reject" and not note:
                self._record_local_audit(
                    now, actor, action, request_id=req.request_id, switch_key=req.switch_key,
                    target_value=req.target_value, before_sha256=req.baseline_sha256, after_sha256=None,
                    readback_verified=False, outcome="denied", reason="reject_note_required",
                )
                auth.store.append_audit(AuditEvent(
                    now, audit_action, actor, result=AuditResult.DENIED,
                    switch_key=req.switch_key, switch_reason="reject_note_required",
                ))
                rejection = HTTPException(400, "驳回必须填写原因。")
            else:
                reviewer = None if action == "cancel" else actor
                reviewed_at = None if action == "cancel" else now
                final_note = note or ("author_cancelled" if action == "cancel" else "approved")
                updated = replace(
                    req,
                    state=new_state,
                    reviewer=reviewer,
                    reviewed_at=reviewed_at,
                    review_note=final_note,
                )
                if self._pg is None:
                    self._requests[req.request_id] = updated
                else:
                    cur = self._db().execute("""
                        UPDATE jt_workbench.switch_change_requests
                        SET state = %s, reviewer = %s, reviewed_at = %s, review_note = %s
                        WHERE request_id = %s AND state = 'pending'
                    """, (new_state, reviewer, reviewed_at, final_note, req.request_id))
                    if cur.rowcount != 1:
                        self._record_local_audit(
                            now, actor, action, request_id=req.request_id, switch_key=req.switch_key,
                            target_value=req.target_value, before_sha256=req.baseline_sha256, after_sha256=None,
                            readback_verified=False, outcome="denied", reason="already_decided",
                        )
                        auth.store.append_audit(AuditEvent(
                            now, audit_action, actor, result=AuditResult.DENIED,
                            switch_key=req.switch_key, switch_reason="already_decided",
                        ))
                        rejection = HotSwitchConflict("already_decided")
                if rejection is None:
                    self._record_local_audit(
                        now, actor, action, request_id=req.request_id, switch_key=req.switch_key,
                        target_value=req.target_value, before_sha256=req.baseline_sha256, after_sha256=None,
                        readback_verified=False, outcome="success", reason=final_note,
                    )
                    auth.store.append_audit(AuditEvent(
                        now, audit_action, actor, result=AuditResult.SUCCESS,
                        switch_key=req.switch_key, switch_reason=final_note,
                    ))
        if rejection is not None:
            raise rejection
        assert updated is not None
        return updated

    def apply_request(
        self,
        auth: Auth,
        actor: str,
        request_id: str,
        *,
        client: HotSwitchClient | None,
        send_sighup: bool = True,
    ) -> tuple[SwitchChangeRequest, SwitchApplyResult]:
        rejection: Exception | None = None
        req: SwitchChangeRequest | None = None
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            req = self._get_locked(request_id)
            if req is None:
                self._record_local_audit(
                    now, actor, "apply", request_id=None, switch_key="UNKNOWN",
                    target_value=None, before_sha256=None, after_sha256=None,
                    readback_verified=False, outcome="denied", reason="request_not_found",
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.SWITCH_APPLY, actor, result=AuditResult.DENIED,
                    switch_key="UNKNOWN", switch_reason="request_not_found",
                ))
                rejection = HTTPException(404, "找不到该开关变更申请。")
            elif req.state != "approved" or req.reviewer is None or req.reviewer == req.author:
                self._record_local_audit(
                    now, actor, "apply", request_id=req.request_id, switch_key=req.switch_key,
                    target_value=req.target_value, before_sha256=req.baseline_sha256, after_sha256=None,
                    readback_verified=False, outcome="denied", reason="not_approved_four_eyes",
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.SWITCH_APPLY, actor, result=AuditResult.DENIED,
                    switch_key=req.switch_key, switch_reason="not_approved_four_eyes",
                ))
                rejection = HotSwitchConflict("not_approved_four_eyes")
            elif actor == req.author:
                self._record_local_audit(
                    now, actor, "apply", request_id=req.request_id, switch_key=req.switch_key,
                    target_value=req.target_value, before_sha256=req.baseline_sha256, after_sha256=None,
                    readback_verified=False, outcome="denied", reason="author_cannot_apply",
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.SWITCH_APPLY, actor, result=AuditResult.DENIED,
                    switch_key=req.switch_key, switch_reason="author_cannot_apply",
                ))
                rejection = AccessDenied()
            elif client is None:
                self._record_local_audit(
                    now, actor, "apply", request_id=req.request_id, switch_key=req.switch_key,
                    target_value=req.target_value, before_sha256=req.baseline_sha256, after_sha256=None,
                    readback_verified=False, outcome="unavailable", reason="agent_not_configured",
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.SWITCH_APPLY, actor, result=AuditResult.DENIED,
                    switch_key=req.switch_key, switch_reason="agent_not_configured",
                ))
                rejection = HotSwitchUnavailable("agent_not_configured")
        if rejection is not None:
            raise rejection
        assert req is not None and req.reviewer is not None and client is not None

        # External socket call strictly outside DB lock.
        apply_exc: Exception | None = None
        outcome_label = "unavailable"
        reason_label = "agent_unavailable"
        result: SwitchApplyResult | None = None
        failed_result: SwitchApplyResult | None = None
        try:
            result = client.apply_approved(
                staff=actor,
                request_id=req.request_id,
                author=req.author,
                reviewer=req.reviewer,
                key=req.switch_key,
                value=req.target_value,
                expected_sha256=req.baseline_sha256,
                reason=req.reason,
                send_sighup=send_sighup,
            )
        except HotSwitchConflict as exc:
            apply_exc, outcome_label, reason_label = exc, "conflict", "baseline_sha_mismatch"
        except HotSwitchVerifyFailed as exc:
            apply_exc, outcome_label, reason_label = exc, "verify_failed", "readback_mismatch"
        except HotSwitchReloadFailed as exc:
            apply_exc, outcome_label, reason_label = exc, "reload_failed", "sighup_reload_failed"
            failed_result = exc.result
        except HotSwitchRejected as exc:
            apply_exc, outcome_label, reason_label = exc, "denied", "agent_rejected"
        except HotSwitchUnavailable as exc:
            apply_exc, outcome_label, reason_label = exc, "unavailable", "agent_unavailable"

        if apply_exc is not None:
            with auth.store.locked(), self._lock:
                now = int(auth.clock())
                failed_after_sha = failed_result.after_sha256 if failed_result is not None else None
                failed_before_sha = failed_result.before_sha256 if failed_result is not None else req.baseline_sha256
                failed_verified = bool(failed_result.verified) if failed_result is not None else False
                if self._pg is None:
                    current = self._requests.get(req.request_id)
                    if current is not None and current.state == "approved":
                        self._requests[req.request_id] = replace(
                            current,
                            state="apply_failed",
                            applied_by=actor,
                            applied_at=now,
                            applied_sha256=failed_after_sha,
                            readback_verified=failed_verified,
                        )
                else:
                    self._db().execute("""
                        UPDATE jt_workbench.switch_change_requests
                        SET state = 'apply_failed', applied_by = %s, applied_at = %s,
                            applied_sha256 = %s, readback_verified = %s
                        WHERE request_id = %s AND state = 'approved'
                    """, (actor, now, failed_after_sha, failed_verified, req.request_id))
                self._record_local_audit(
                    now, actor, "apply", request_id=req.request_id, switch_key=req.switch_key,
                    target_value=req.target_value, before_sha256=failed_before_sha,
                    after_sha256=failed_after_sha, readback_verified=failed_verified,
                    outcome=outcome_label, reason=reason_label,
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.SWITCH_APPLY, actor, result=AuditResult.DENIED,
                    switch_key=req.switch_key, switch_reason=reason_label,
                ))
            raise apply_exc

        assert result is not None
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            updated = replace(
                req,
                state="applied",
                applied_by=actor,
                applied_at=now,
                applied_sha256=result.after_sha256,
                readback_verified=True,
            )
            if self._pg is None:
                self._requests[req.request_id] = updated
            else:
                cur = self._db().execute("""
                    UPDATE jt_workbench.switch_change_requests
                    SET state = 'applied', applied_by = %s, applied_at = %s,
                        applied_sha256 = %s, readback_verified = true
                    WHERE request_id = %s AND state = 'approved'
                """, (actor, now, result.after_sha256, req.request_id))
                if cur.rowcount != 1:
                    self._record_local_audit(
                        now, actor, "apply", request_id=req.request_id, switch_key=req.switch_key,
                        target_value=req.target_value, before_sha256=result.before_sha256,
                        after_sha256=result.after_sha256, readback_verified=True,
                        outcome="conflict", reason="already_applied",
                    )
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.SWITCH_APPLY, actor, result=AuditResult.DENIED,
                        switch_key=req.switch_key, switch_reason="already_applied",
                    ))
                    rejection = HotSwitchConflict("already_applied")
            if rejection is None:
                self._record_local_audit(
                    now, actor, "apply", request_id=req.request_id, switch_key=req.switch_key,
                    target_value=req.target_value, before_sha256=result.before_sha256,
                    after_sha256=result.after_sha256, readback_verified=True,
                    outcome="success", reason=req.reason,
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.SWITCH_APPLY, actor, result=AuditResult.SUCCESS,
                    switch_key=req.switch_key, switch_reason=req.reason,
                ))
        if rejection is not None:
            raise rejection
        return updated, result

    def execute_kill_switch(
        self,
        auth: Auth,
        actor: str,
        role: Role,
        *,
        switch_key: str,
        reason: str,
        client: HotSwitchClient | None,
        send_sighup: bool = True,
    ) -> SwitchApplyResult:
        clean_reason = _scrub_reason(reason)
        safe_key = switch_key if SWITCH_KEY_RE.fullmatch(switch_key) else "INVALID_KEY"
        if role not in (Role.ADMIN, Role.OPS):
            with auth.store.locked(), self._lock:
                now = int(auth.clock())
                self._record_local_audit(
                    now, actor, "kill_switch", request_id=None, switch_key=safe_key,
                    target_value=None, before_sha256=None, after_sha256=None,
                    readback_verified=False, outcome="denied", reason="role_not_allowed",
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.SWITCH_KILL, actor, result=AuditResult.DENIED,
                    switch_key=safe_key, switch_reason="role_not_allowed",
                ))
            raise AccessDenied()
        if safe_key == "INVALID_KEY":
            with auth.store.locked(), self._lock:
                now = int(auth.clock())
                self._record_local_audit(
                    now, actor, "kill_switch", request_id=None, switch_key=safe_key,
                    target_value=None, before_sha256=None, after_sha256=None,
                    readback_verified=False, outcome="denied", reason="invalid_switch_key",
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.SWITCH_KILL, actor, result=AuditResult.DENIED,
                    switch_key=safe_key, switch_reason="invalid_switch_key",
                ))
            raise HTTPException(400, "开关键格式无效。")
        if not clean_reason:
            with auth.store.locked(), self._lock:
                now = int(auth.clock())
                self._record_local_audit(
                    now, actor, "kill_switch", request_id=None, switch_key=safe_key,
                    target_value=None, before_sha256=None, after_sha256=None,
                    readback_verified=False, outcome="denied", reason="reason_required",
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.SWITCH_KILL, actor, result=AuditResult.DENIED,
                    switch_key=safe_key, switch_reason="reason_required",
                ))
            raise HTTPException(400, "紧急熔断必须填写原因。")
        if client is None:
            with auth.store.locked(), self._lock:
                now = int(auth.clock())
                self._record_local_audit(
                    now, actor, "kill_switch", request_id=None, switch_key=safe_key,
                    target_value=None, before_sha256=None, after_sha256=None,
                    readback_verified=False, outcome="unavailable", reason="agent_not_configured",
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.SWITCH_KILL, actor, result=AuditResult.DENIED,
                    switch_key=safe_key, switch_reason="agent_not_configured",
                ))
            raise HotSwitchUnavailable("agent_not_configured")

        kill_exc: Exception | None = None
        outcome_label = "unavailable"
        reason_label = "agent_unavailable"
        result: SwitchApplyResult | None = None
        failed_result: SwitchApplyResult | None = None
        try:
            result = client.kill_switch(
                staff=actor, key=safe_key, reason=clean_reason, send_sighup=send_sighup,
            )
        except HotSwitchRejected as exc:
            kill_exc, outcome_label, reason_label = exc, "denied", "switch_not_killable"
        except HotSwitchVerifyFailed as exc:
            kill_exc, outcome_label, reason_label = exc, "verify_failed", "readback_mismatch"
        except HotSwitchReloadFailed as exc:
            kill_exc, outcome_label, reason_label = exc, "reload_failed", "sighup_reload_failed"
            failed_result = exc.result
        except HotSwitchUnavailable as exc:
            kill_exc, outcome_label, reason_label = exc, "unavailable", "agent_unavailable"

        if kill_exc is not None:
            with auth.store.locked(), self._lock:
                now = int(auth.clock())
                self._record_local_audit(
                    now, actor, "kill_switch", request_id=None, switch_key=safe_key,
                    target_value=failed_result.value if failed_result is not None else None,
                    before_sha256=failed_result.before_sha256 if failed_result is not None else None,
                    after_sha256=failed_result.after_sha256 if failed_result is not None else None,
                    readback_verified=bool(failed_result.verified) if failed_result is not None else False,
                    outcome=outcome_label, reason=reason_label,
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.SWITCH_KILL, actor, result=AuditResult.DENIED,
                    switch_key=safe_key, switch_reason=reason_label,
                ))
            raise kill_exc

        assert result is not None
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            self._record_local_audit(
                now, actor, "kill_switch", request_id=None, switch_key=safe_key,
                target_value=result.value, before_sha256=result.before_sha256,
                after_sha256=result.after_sha256, readback_verified=True,
                outcome="success", reason=clean_reason,
            )
            auth.store.append_audit(AuditEvent(
                now, AuditAction.SWITCH_KILL, actor, result=AuditResult.SUCCESS,
                switch_key=safe_key, switch_reason=clean_reason,
            ))
        return result
