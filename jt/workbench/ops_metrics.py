"""Read-only client for the opt-in HK operations metrics Unix socket (`OPS-METRICS.1`).

Off unless `JT_WORKBENCH_OPS_METRICS_SOCKET` points to the mounted `metrics.sock` file.
Never fabricates synthetic metrics: if unconfigured or unavailable, the dashboard honestly renders
that the Hong Kong read-only metrics channel is not connected / temporarily unavailable.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import json
import math
from pathlib import Path
import re
import socket

SOCKET_VARIABLE = "JT_WORKBENCH_OPS_METRICS_SOCKET"
VERSION = "OPS-METRICS.1"
MAX_ANSWER = 64 * 1024
TIMEOUT = 5.0

ACCOUNT_RE = re.compile(r"[a-z0-9]{12}")
MODEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}")
_INSTANT_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
_DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_BACKUP_STATES = frozenset({"ok", "stale", "incomplete", "unknown"})


class OpsMetricsUnavailable(Exception):
    """Socket missing, timed out, malformed, or refused: show no fabricated numbers."""


@dataclass(frozen=True)
class ModelUsage:
    model: str
    calls_24h: int
    input_tokens_24h: int
    output_tokens_24h: int
    cached_tokens_24h: int
    calls_7d: int
    input_tokens_7d: int
    output_tokens_7d: int
    cached_tokens_7d: int
    estimated_cost_usd_24h: float | None
    estimated_cost_usd_7d: float | None


@dataclass(frozen=True)
class OverviewSnapshot:
    generated_at: datetime
    dau_24h: int | None
    wau_7d: int | None
    pool_total: int | None
    pool_unbound: int | None
    pool_bound: int | None
    pool_retired: int | None
    activated_7d: int | None
    first_turn_users: int | None
    turns_24h: int | None
    turns_7d: int | None
    by_model: tuple[ModelUsage, ...] | None
    total_tokens_24h: int | None
    total_tokens_7d: int | None
    total_estimated_cost_usd_24h: float | None
    total_estimated_cost_usd_7d: float | None
    cost_per_active_user_usd_24h: float | None
    pricing_configured: bool
    api_total_requests_24h: int | None
    api_error_requests_24h: int | None
    api_error_rate_pct_24h: float | None
    api_p95_duration_ms_24h: float | None
    backup_status: str
    backup_last_day: str | None
    backup_last_updated_at: datetime | None
    backup_state: str | None
    daily_questions: dict | None = None


@dataclass(frozen=True)
class UserUsageSummary:
    account: str
    dialogue_turns_24h: int | None
    dialogue_turns_7d: int | None
    dialogue_turns_total: int | None
    quota_used_today: int | None
    quota_limit_daily: int | None
    last_active_day: str | None
    tokens_24h: int | None
    tokens_7d: int | None
    trace_consent_enabled: bool | None


def socket_path(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute() or path.name != "metrics.sock":
        raise RuntimeError("invalid ops metrics socket path")
    return path


def _unique(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate field")
    return result


def _opt_int(val: object) -> int | None:
    if val is None:
        return None
    if type(val) is not int or val < 0:
        raise OpsMetricsUnavailable("bad int")
    return val


def _req_int(val: object) -> int:
    if type(val) is not int or val < 0:
        raise OpsMetricsUnavailable("bad int")
    return val


def _opt_float(val: object) -> float | None:
    if val is None:
        return None
    if type(val) not in (int, float) or not math.isfinite(val) or val < 0:
        raise OpsMetricsUnavailable("bad float")
    return float(val)


def _opt_instant(val: object) -> datetime | None:
    if val is None:
        return None
    if type(val) is not str or not _INSTANT_RE.fullmatch(val):
        raise OpsMetricsUnavailable("bad timestamp")
    try:
        return datetime.strptime(val, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        raise OpsMetricsUnavailable("bad timestamp") from None


def _opt_day(val: object) -> str | None:
    if val is None:
        return None
    if type(val) is not str or not _DAY_RE.fullmatch(val):
        raise OpsMetricsUnavailable("bad day")
    return val


def _parse_overview(doc: object) -> OverviewSnapshot:
    expected = {"generated_at", "active_users", "funnel", "dialogues", "llm_usage", "api_health", "backup_health"}
    optional = {"daily_questions"}
    if type(doc) is not dict or not (expected <= set(doc) <= expected | optional):
        raise OpsMetricsUnavailable("bad snapshot shape")
    gen = _opt_instant(doc["generated_at"])
    if gen is None:
        raise OpsMetricsUnavailable("missing generated_at")
    active = doc["active_users"]
    if type(active) is not dict or set(active) != {"dau_24h", "wau_7d"}:
        raise OpsMetricsUnavailable("bad active_users")
    funnel = doc["funnel"]
    if type(funnel) is not dict or set(funnel) != {
        "pool_total", "pool_unbound", "pool_bound", "pool_retired", "activated_7d", "first_turn_users",
    }:
        raise OpsMetricsUnavailable("bad funnel")
    dlg = doc["dialogues"]
    if type(dlg) is not dict or set(dlg) != {"turns_24h", "turns_7d"}:
        raise OpsMetricsUnavailable("bad dialogues")

    llm = doc["llm_usage"]
    by_model: tuple[ModelUsage, ...] | None = None
    tot_24 = tot_7 = cost_24 = cost_7 = per_active = None
    pricing_configured = False
    if llm is not None:
        if type(llm) is not dict or set(llm) != {
            "by_model", "total_tokens_24h", "total_tokens_7d",
            "total_estimated_cost_usd_24h", "total_estimated_cost_usd_7d",
            "cost_per_active_user_usd_24h", "pricing_configured",
        }:
            raise OpsMetricsUnavailable("bad llm_usage")
        if type(llm["by_model"]) is not list or type(llm["pricing_configured"]) is not bool:
            raise OpsMetricsUnavailable("bad llm_usage fields")
        models: list[ModelUsage] = []
        for entry in llm["by_model"][:50]:
            if type(entry) is not dict or set(entry) != {
                "model", "calls_24h", "input_tokens_24h", "output_tokens_24h", "cached_tokens_24h",
                "calls_7d", "input_tokens_7d", "output_tokens_7d", "cached_tokens_7d",
                "estimated_cost_usd_24h", "estimated_cost_usd_7d",
            }:
                raise OpsMetricsUnavailable("bad model entry")
            if type(entry["model"]) is not str or not MODEL_RE.fullmatch(entry["model"]):
                raise OpsMetricsUnavailable("bad model name")
            models.append(ModelUsage(
                model=entry["model"],
                calls_24h=_req_int(entry["calls_24h"]),
                input_tokens_24h=_req_int(entry["input_tokens_24h"]),
                output_tokens_24h=_req_int(entry["output_tokens_24h"]),
                cached_tokens_24h=_req_int(entry["cached_tokens_24h"]),
                calls_7d=_req_int(entry["calls_7d"]),
                input_tokens_7d=_req_int(entry["input_tokens_7d"]),
                output_tokens_7d=_req_int(entry["output_tokens_7d"]),
                cached_tokens_7d=_req_int(entry["cached_tokens_7d"]),
                estimated_cost_usd_24h=_opt_float(entry["estimated_cost_usd_24h"]),
                estimated_cost_usd_7d=_opt_float(entry["estimated_cost_usd_7d"]),
            ))
        by_model = tuple(models)
        tot_24 = _req_int(llm["total_tokens_24h"])
        tot_7 = _req_int(llm["total_tokens_7d"])
        cost_24 = _opt_float(llm["total_estimated_cost_usd_24h"])
        cost_7 = _opt_float(llm["total_estimated_cost_usd_7d"])
        per_active = _opt_float(llm["cost_per_active_user_usd_24h"])
        pricing_configured = llm["pricing_configured"]

    api = doc["api_health"]
    api_total = api_err = api_rate = api_p95 = None
    if api is not None:
        if type(api) is not dict or set(api) != {
            "window_hours", "total_requests", "error_requests", "error_rate_pct", "p95_duration_ms",
        }:
            raise OpsMetricsUnavailable("bad api_health")
        api_total = _req_int(api["total_requests"])
        api_err = _req_int(api["error_requests"])
        api_rate = _opt_float(api["error_rate_pct"])
        api_p95 = _opt_float(api["p95_duration_ms"])

    bkp = doc["backup_health"]
    if type(bkp) is not dict or set(bkp) != {"status", "last_day", "last_updated_at", "state"}:
        raise OpsMetricsUnavailable("bad backup_health")
    if bkp["status"] not in _BACKUP_STATES:
        raise OpsMetricsUnavailable("bad backup status")
    bkp_state = bkp["state"]
    if bkp_state is not None and (type(bkp_state) is not str or not re.fullmatch(r"[A-Z_]{1,32}", bkp_state)):
        raise OpsMetricsUnavailable("bad backup state")

    daily_q = doc.get("daily_questions")
    if daily_q is not None and type(daily_q) is not dict:
        raise OpsMetricsUnavailable("bad daily_questions")
    return OverviewSnapshot(
        generated_at=gen,
        dau_24h=_opt_int(active["dau_24h"]),
        wau_7d=_opt_int(active["wau_7d"]),
        pool_total=_opt_int(funnel["pool_total"]),
        pool_unbound=_opt_int(funnel["pool_unbound"]),
        pool_bound=_opt_int(funnel["pool_bound"]),
        pool_retired=_opt_int(funnel["pool_retired"]),
        activated_7d=_opt_int(funnel["activated_7d"]),
        first_turn_users=_opt_int(funnel["first_turn_users"]),
        turns_24h=_opt_int(dlg["turns_24h"]),
        turns_7d=_opt_int(dlg["turns_7d"]),
        by_model=by_model,
        total_tokens_24h=tot_24,
        total_tokens_7d=tot_7,
        total_estimated_cost_usd_24h=cost_24,
        total_estimated_cost_usd_7d=cost_7,
        cost_per_active_user_usd_24h=per_active,
        pricing_configured=pricing_configured,
        api_total_requests_24h=api_total,
        api_error_requests_24h=api_err,
        api_error_rate_pct_24h=api_rate,
        api_p95_duration_ms_24h=api_p95,
        backup_status=bkp["status"],
        backup_last_day=_opt_day(bkp["last_day"]),
        backup_last_updated_at=_opt_instant(bkp["last_updated_at"]),
        backup_state=bkp_state,
        daily_questions=daily_q,
    )


def _parse_user_summary(doc: object) -> UserUsageSummary | None:
    if doc is None:
        return None
    expected = {
        "account", "dialogue_turns_24h", "dialogue_turns_7d", "dialogue_turns_total",
        "quota_used_today", "quota_limit_daily", "last_active_day",
        "tokens_24h", "tokens_7d", "trace_consent_enabled",
    }
    if type(doc) is not dict or set(doc) != expected:
        raise OpsMetricsUnavailable("bad user summary")
    if type(doc["account"]) is not str or not ACCOUNT_RE.fullmatch(doc["account"]):
        raise OpsMetricsUnavailable("bad account")
    consent = doc["trace_consent_enabled"]
    if consent is not None and type(consent) is not bool:
        raise OpsMetricsUnavailable("bad consent")
    return UserUsageSummary(
        account=doc["account"],
        dialogue_turns_24h=_opt_int(doc["dialogue_turns_24h"]),
        dialogue_turns_7d=_opt_int(doc["dialogue_turns_7d"]),
        dialogue_turns_total=_opt_int(doc["dialogue_turns_total"]),
        quota_used_today=_opt_int(doc["quota_used_today"]),
        quota_limit_daily=_opt_int(doc["quota_limit_daily"]),
        last_active_day=_opt_day(doc["last_active_day"]),
        tokens_24h=_opt_int(doc["tokens_24h"]),
        tokens_7d=_opt_int(doc["tokens_7d"]),
        trace_consent_enabled=consent,
    )


class OpsMetricsClient:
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
            raise OpsMetricsUnavailable("socket") from None
        if not raw.endswith(b"\n") or len(raw) > MAX_ANSWER:
            raise OpsMetricsUnavailable("answer")
        try:
            answer = json.loads(raw, object_pairs_hook=_unique)
        except (ValueError, RecursionError):
            raise OpsMetricsUnavailable("answer") from None
        if type(answer) is not dict or answer.get("outcome") not in ("ok", "invalid", "unavailable"):
            raise OpsMetricsUnavailable("answer")
        if answer["outcome"] != "ok":
            raise OpsMetricsUnavailable(answer["outcome"])
        return answer

    def overview(self, staff: str) -> OverviewSnapshot:
        answer = self._call({"op": "overview", "staff": staff})
        if set(answer) != {"outcome", "snapshot"}:
            raise OpsMetricsUnavailable("answer")
        return _parse_overview(answer["snapshot"])

    def user_summary(self, staff: str, account: str) -> UserUsageSummary | None:
        if not ACCOUNT_RE.fullmatch(account):
            raise ValueError("invalid account id")
        answer = self._call({"op": "user_summary", "staff": staff, "account": account})
        if set(answer) != {"outcome", "summary"}:
            raise OpsMetricsUnavailable("answer")
        return _parse_user_summary(answer["summary"])
