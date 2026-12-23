"""Daily Three Questions operational analytics for JT Workbench 2.0 (OW3 Codex amendment).

Reuses the repository's existing read-only fact freshness and policy watch modules directly:
  1. `scripts/fact_cards_due.py` (`due`, `unreviewed`) — zero parallel expiry logic.
  2. `scripts/nia_watch.py` (`load_seen`, `COLUMNS`, `SEEN`) — zero `changedetection.io`, zero network fetch.

Answers:
  Q1. Which critical facts are becoming unreliable (ranked by traveler decision impact priority).
  Q2. Which scenarios keep failing (completion, refusal, recovery_rate, avg follow-up turns,
      and zero-division-safe cost_per_successful_task).
  Q3. Which traveler needs remain unmet (strictly distinct traveler count & share, with raw vs
      deduplicated comparison to filter single-user retry noise).

All loaders degrade gracefully with explicit `source_status` flags and never fabricate fake zeros
or synthetic rows when files/channels are absent.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from html import escape
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import stat
from typing import Any
from zoneinfo import ZoneInfo

from . import facts_console

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTAINER_ROOT = Path("/workbench")
NIA_WATCH_REPORT_ENV = "JT_WORKBENCH_NIA_WATCH_REPORT"
DEFAULT_DUE_WINDOW_DAYS = 14
MAX_NIA_SEEN_BYTES = 2 * 1024 * 1024
MAX_NIA_REPORT_BYTES = 256 * 1024
_BJ = ZoneInfo("Asia/Shanghai")


def _read_regular_json(path: Path, *, max_bytes: int) -> Any:
    """Read and parse a regular non-symlink JSON file within a strict byte limit (no TOCTOU)."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as handle:
        meta = os.fstat(handle.fileno())
        if not stat.S_ISREG(meta.st_mode) or meta.st_size > max_bytes:
            raise OSError("not a bounded regular file")
        raw = handle.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise OSError("file too large")
    return json.loads(raw.decode("utf-8"))


def _parse_nia_seen_doc(doc: Any, nia_mod) -> tuple[int, list[dict[str, str]]]:
    """Single-parse validation matching scripts/nia_watch.py load_seen() contract."""
    if type(doc) is not dict or doc.get("version") != "g2c-nia-seen.1" or type(doc.get("items")) is not list:
        raise nia_mod.SeenError("version g2c-nia-seen.1 with a list of items required")
    seen: set[str] = set()
    for item in doc["items"]:
        if (type(item) is not dict or item.keys() != {"id", "column", "title", "date"}
                or item["column"] not in nia_mod.COLUMNS
                or not re.fullmatch(r"c\d{4,12}", str(item["id"]))
                or item["id"] in seen):
            raise nia_mod.SeenError(f"bad or repeated item {item!r}")
        seen.add(item["id"])
    entries = sorted(
        doc["items"],
        key=lambda x: (str(x.get("date", "")), str(x.get("id", ""))),
        reverse=True,
    )
    return len(seen), entries

_RISK_SCORE = {"high": 100, "medium": 60, "low": 30}
_STATE_SCORE = {"expired": 1000, "review_due": 500, "upcoming": 200}
_DOMAIN_SCORE = {
    "arrival": 40,
    "attraction": 30,
    "travel_national": 20,
    "business_guangzhou": 15,
    "visitor": 10,
}
_RISK_LABELS = {"high": "高风险", "medium": "中风险", "low": "低风险"}
_STATE_LABELS = {"expired": "已过期停答", "review_due": "宽限期复核", "upcoming": "即将到期"}
_SOURCE_STATUS_LABELS = {
    "ok": "正常（实时只读）",
    "partial": "部分降级",
    "offline_seen_only": "仅本地基线（未接实时增量报告）",
    "not_configured": "通道未接入",
    "degraded_missing_file": "缺只读文件（优雅降级）",
    "unavailable": "暂不可用",
    "no_scenario_data": "暂无场景聚合数据",
}


def _load_script_module(name: str, filename: str):
    """Import scripts/<filename> cleanly in both repo checkouts and container builds."""
    try:
        mod = __import__(f"scripts.{name}", fromlist=[name])
        return mod
    except Exception:
        pass
    for base in (CONTAINER_ROOT, REPO_ROOT):
        candidate = base / "scripts" / filename
        if candidate.is_file():
            spec = importlib.util.spec_from_file_location(f"_g2c_wb_{name}", candidate)
            if spec is not None and spec.loader is not None:
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                return module
    raise FileNotFoundError(f"scripts/{filename} unavailable")


def _resolve_nia_seen_path(explicit: Path | None = None) -> Path | None:
    if explicit is not None:
        return Path(explicit)
    for base in (CONTAINER_ROOT, REPO_ROOT):
        candidate = base / "knowledge" / "watch" / "nia-seen.v1.json"
        if candidate.is_file():
            return candidate
    return None


def _domain_of(key: str) -> str:
    return key.split(".", 1)[0] if "." in key else key


def _impact_priority(key: str, risk: str, state: str) -> tuple[int, str, str]:
    domain = _domain_of(key)
    score = _STATE_SCORE.get(state, 0) + _RISK_SCORE.get(risk, 0) + _DOMAIN_SCORE.get(domain, 0)
    if state == "expired":
        label = "P0" if risk == "high" or domain == "arrival" else "P1"
        if risk == "high":
            reason = "高风险已过硬期限，系统不再给结论，直接影响旅客入境/关键决策"
        else:
            reason = "已过硬期限，系统停止给出结论，需立即核验官方来源"
    elif state == "review_due":
        label = "P1"
        reason = "处于复核宽限期，回答需标注“可能已变动”，建议尽快复核"
    else:
        label = "P1" if risk == "high" or domain == "arrival" else "P2"
        if risk == "high":
            reason = "高风险无宽限期，到期将直接停答，需提前复核"
        else:
            reason = "复核日临近窗口内，提前排期确认避免影响旅客行程"
    return score, label, reason


@dataclass(frozen=True)
class FactDueItem:
    key: str
    source_id: str
    domain: str
    risk: str
    state: str
    verified_on: str
    verified_by: str | None
    review_on: str
    hard_deadline: str
    priority_score: int
    priority_label: str
    impact_reason: str


@dataclass(frozen=True)
class NiaSignalSummary:
    source_status: str
    seen_count: int | None
    latest_seen_date: str | None
    live_status: str
    new_notices: tuple[dict[str, str], ...]
    unread_columns: tuple[str, ...]
    recent_seen: tuple[dict[str, str], ...]
    note: str


@dataclass(frozen=True)
class FactReliabilityReport:
    as_of: str
    window_days: int
    source_status: str
    fact_cards_status: str
    total_cards: int | None
    expired_count: int
    review_due_count: int
    upcoming_count: int
    no_reviewer_keys: tuple[str, ...]
    items: tuple[FactDueItem, ...]
    nia_watch: NiaSignalSummary
    degraded_reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "as_of": self.as_of,
            "window_days": self.window_days,
            "source_status": self.source_status,
            "fact_cards_status": self.fact_cards_status,
            "total_cards": self.total_cards,
            "expired_count": self.expired_count,
            "review_due_count": self.review_due_count,
            "upcoming_count": self.upcoming_count,
            "no_reviewer_count": len(self.no_reviewer_keys),
            "no_reviewer_keys": list(self.no_reviewer_keys),
            "items": [asdict(item) for item in self.items],
            "nia_watch": {
                "source_status": self.nia_watch.source_status,
                "seen_count": self.nia_watch.seen_count,
                "latest_seen_date": self.nia_watch.latest_seen_date,
                "live_status": self.nia_watch.live_status,
                "new_notices": list(self.nia_watch.new_notices),
                "unread_columns": list(self.nia_watch.unread_columns),
                "recent_seen": list(self.nia_watch.recent_seen),
                "note": self.nia_watch.note,
            },
            "degraded_reasons": list(self.degraded_reasons),
        }


def load_fact_reliability(
    today: date,
    *,
    window_days: int = DEFAULT_DUE_WINDOW_DAYS,
    visitor_dir: Path | None = None,
    nia_seen_path: Path | None = None,
    nia_report_path: Path | None = None,
) -> FactReliabilityReport:
    """Build Q1 directly from `scripts/fact_cards_due.py` and `scripts/nia_watch.py` (offline, read-only)."""
    degraded: list[str] = []
    fact_status = "ok"
    total_cards: int | None = None
    items: list[FactDueItem] = []
    no_reviewer: tuple[str, ...] = ()

    try:
        due_mod = _load_script_module("fact_cards_due", "fact_cards_due.py")
        from cj_fact import card_adapters

        chosen_visitor = facts_console.resolve_visitor_dir(visitor_dir)
        cards = card_adapters.all_cards(visitor_dir=chosen_visitor)
        total_cards = len(cards)
        raw_rows = due_mod.due(cards, today, window=window_days)
        no_reviewer = tuple(due_mod.unreviewed(cards))
        for row in raw_rows:
            score, p_label, reason = _impact_priority(row.key, row.risk, row.state)
            items.append(FactDueItem(
                key=row.key,
                source_id=row.source_id,
                domain=_domain_of(row.key),
                risk=row.risk,
                state=row.state,
                verified_on=row.verified_on,
                verified_by=row.verified_by,
                review_on=row.review_on,
                hard_deadline=row.hard_deadline,
                priority_score=score,
                priority_label=p_label,
                impact_reason=reason,
            ))
        items.sort(key=lambda r: (-r.priority_score, r.review_on, r.key))
    except FileNotFoundError:
        fact_status = "degraded_missing_file"
        degraded.append("fact_cards_due_script_missing")
    except Exception as exc:
        fact_status = "unavailable"
        degraded.append(f"fact_cards_unavailable:{type(exc).__name__}")

    # NIA watch baseline & optional cached JSON report (never calls external network during web request).
    nia_seen_status = "ok"
    seen_count: int | None = None
    latest_date: str | None = None
    recent_seen: list[dict[str, str]] = []
    live_status = "offline_seen_only"
    new_notices: list[dict[str, str]] = []
    unread_cols: list[str] = []
    nia_note = "已读取本地 nia-seen.v1.json 基线；未配置实时增量报告文件，不伪造“0 条新公告”。"

    try:
        nia_mod = _load_script_module("nia_watch", "nia_watch.py")
        resolved_seen = _resolve_nia_seen_path(nia_seen_path)
        if resolved_seen is None or not resolved_seen.is_file():
            nia_seen_status = "degraded_missing_file"
            degraded.append("nia_seen_file_missing")
            nia_note = "缺少 knowledge/watch/nia-seen.v1.json，NIA 政策基线已优雅降级。"
        else:
            raw_doc = _read_regular_json(resolved_seen, max_bytes=MAX_NIA_SEEN_BYTES)
            seen_count, entries = _parse_nia_seen_doc(raw_doc, nia_mod)
            if entries:
                latest_date = str(entries[0].get("date", "")) or None
            for entry in entries[:5]:
                col = str(entry.get("column", ""))
                recent_seen.append({
                    "id": str(entry.get("id", "")),
                    "column": col,
                    "column_name": str(nia_mod.COLUMNS.get(col, col)),
                    "date": str(entry.get("date", "")),
                    "title": str(entry.get("title", "")),
                })

        report_candidate = nia_report_path
        if report_candidate is None:
            env_val = os.environ.get(NIA_WATCH_REPORT_ENV, "").strip()
            if env_val:
                report_candidate = Path(env_val)
        if report_candidate is not None:
            try:
                rep_doc = _read_regular_json(report_candidate, max_bytes=MAX_NIA_REPORT_BYTES)
            except FileNotFoundError:
                live_status = "degraded_missing_file"
                degraded.append("nia_watch_report_missing")
                nia_note = "已配置 NIA 增量报告路径但文件缺失/非普通文件，仅保留本地已读基线。"
            except (OSError, ValueError, UnicodeError):
                live_status = "unavailable"
                degraded.append("nia_watch_report_unreadable")
                nia_note = "NIA 增量报告读取失败或非安全普通文件，已降级为仅本地基线。"
            else:
                if (
                    type(rep_doc) is dict
                    and type(rep_doc.get("new")) is list
                    and type(rep_doc.get("unread")) is list
                ):
                    live_status = "ok"
                    for item in rep_doc["new"][:20]:
                        if type(item) is dict:
                            col = str(item.get("column", ""))
                            new_notices.append({
                                "id": str(item.get("id", ""))[:32],
                                "column": col[:32],
                                "column_name": str(nia_mod.COLUMNS.get(col, col)),
                                "date": str(item.get("date", ""))[:16],
                                "title": " ".join(str(item.get("title", "")).split())[:200],
                            })
                    unread_cols = [str(c)[:32] for c in rep_doc["unread"][:10]]
                    nia_note = f"已读取 NIA 定时监控快照（新公告 {len(new_notices)} 条，未读栏目 {len(unread_cols)} 个）。"
                else:
                    live_status = "unavailable"
                    degraded.append("nia_watch_report_invalid")
                    nia_note = "NIA 增量报告格式无效，已降级为仅本地基线。"
    except FileNotFoundError:
        nia_seen_status = "degraded_missing_file"
        live_status = "unavailable"
        degraded.append("nia_watch_script_missing")
        nia_note = "缺少 scripts/nia_watch.py，政策监控已优雅降级。"
    except Exception as exc:
        nia_seen_status = "unavailable"
        live_status = "unavailable"
        degraded.append(f"nia_watch_unavailable:{type(exc).__name__}")
        nia_note = "NIA 基线校验失败，已优雅降级（不静默假成功）。"

    if fact_status == "ok" and nia_seen_status == "ok":
        overall = "ok" if live_status == "ok" else "partial"
    elif fact_status != "ok" and nia_seen_status != "ok":
        overall = "degraded_missing_file" if (
            fact_status == "degraded_missing_file" and nia_seen_status == "degraded_missing_file"
        ) else "unavailable"
    else:
        overall = "partial"

    return FactReliabilityReport(
        as_of=today.isoformat(),
        window_days=window_days,
        source_status=overall,
        fact_cards_status=fact_status,
        total_cards=total_cards,
        expired_count=sum(1 for it in items if it.state == "expired"),
        review_due_count=sum(1 for it in items if it.state == "review_due"),
        upcoming_count=sum(1 for it in items if it.state == "upcoming"),
        no_reviewer_keys=no_reviewer,
        items=tuple(items),
        nia_watch=NiaSignalSummary(
            source_status=nia_seen_status,
            seen_count=seen_count,
            latest_seen_date=latest_date,
            live_status=live_status,
            new_notices=tuple(new_notices),
            unread_columns=tuple(unread_cols),
            recent_seen=tuple(recent_seen),
            note=nia_note,
        ),
        degraded_reasons=tuple(degraded),
    )


def _safe_nonneg_int(val: object) -> int:
    if type(val) is int and val >= 0:
        return val
    raise ValueError("expected non-negative int")


def _safe_opt_nonneg_float(val: object) -> float | None:
    if val is None:
        return None
    if type(val) in (int, float) and math.isfinite(val) and val >= 0:
        return float(val)
    raise ValueError("expected non-negative finite float or None")


@dataclass(frozen=True)
class ScenarioFailureMetric:
    scenario: str
    total_attempts: int
    completed_count: int
    refused_count: int
    recoverable_errors: int
    recovered_count: int
    recovery_rate: float | None
    avg_followup_turns: float | None
    total_cost_usd: float | None
    cost_per_successful_task_usd: float | None


@dataclass(frozen=True)
class FailingScenariosReport:
    source_status: str
    source_note: str
    items: tuple[ScenarioFailureMetric, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_status": self.source_status,
            "source_note": self.source_note,
            "items": [asdict(item) for item in self.items],
        }


def compute_failing_scenarios(
    records: Iterable[Mapping[str, Any]],
    *,
    source_status: str = "ok",
    source_note: str = "",
) -> FailingScenariosReport:
    """Compute per-scenario completion, refusal, recovery_rate, follow-up turns, and cost per successful task.

    Strictly zero-division safe:
      - `recovery_rate = None` when `recoverable_errors == 0`.
      - `cost_per_successful_task_usd = None` when `completed_count == 0` or `total_cost_usd is None`.
      - `avg_followup_turns = None` when `total_attempts == 0` and no explicit average is provided.
    """
    agg: dict[str, dict[str, Any]] = {}
    for rec in records:
        if not isinstance(rec, Mapping):
            continue
        scenario = str(rec.get("scenario", "")).strip()[:64]
        if not scenario:
            continue
        total_attempts = _safe_nonneg_int(rec.get("total_attempts", 0))
        completed = _safe_nonneg_int(rec.get("completed_count", 0))
        refused = _safe_nonneg_int(rec.get("refused_count", 0))
        recoverable = _safe_nonneg_int(rec.get("recoverable_errors", 0))
        recovered = _safe_nonneg_int(rec.get("recovered_count", 0))
        if recovered > recoverable:
            recovered = recoverable
        followup_sum = _safe_opt_nonneg_float(rec.get("followup_turns_sum"))
        explicit_avg = _safe_opt_nonneg_float(rec.get("avg_followup_turns"))
        total_cost = _safe_opt_nonneg_float(rec.get("total_cost_usd"))

        bucket = agg.setdefault(scenario, {
            "total_attempts": 0,
            "completed_count": 0,
            "refused_count": 0,
            "recoverable_errors": 0,
            "recovered_count": 0,
            "followup_sum": 0.0,
            "followup_weight": 0,
            "has_followup": False,
            "total_cost_usd": 0.0,
            "all_costed": True,
        })
        bucket["total_attempts"] += total_attempts
        bucket["completed_count"] += completed
        bucket["refused_count"] += refused
        bucket["recoverable_errors"] += recoverable
        bucket["recovered_count"] += recovered
        if followup_sum is not None and total_attempts > 0:
            bucket["followup_sum"] += followup_sum
            bucket["followup_weight"] += total_attempts
            bucket["has_followup"] = True
        elif explicit_avg is not None and total_attempts > 0:
            bucket["followup_sum"] += explicit_avg * total_attempts
            bucket["followup_weight"] += total_attempts
            bucket["has_followup"] = True
        if total_cost is None:
            bucket["all_costed"] = False
        else:
            bucket["total_cost_usd"] += total_cost

    items: list[ScenarioFailureMetric] = []
    for scenario, b in agg.items():
        completed = b["completed_count"]
        recoverable = b["recoverable_errors"]
        recovered = b["recovered_count"]
        recovery_rate = round(recovered / recoverable, 4) if recoverable > 0 else None
        avg_followup = (
            round(b["followup_sum"] / b["followup_weight"], 2)
            if b["has_followup"] and b["followup_weight"] > 0
            else None
        )
        total_cost = round(b["total_cost_usd"], 6) if b["all_costed"] else None
        cost_per_success = (
            round(total_cost / completed, 6)
            if (total_cost is not None and completed > 0)
            else None
        )
        items.append(ScenarioFailureMetric(
            scenario=scenario,
            total_attempts=b["total_attempts"],
            completed_count=completed,
            refused_count=b["refused_count"],
            recoverable_errors=recoverable,
            recovered_count=recovered,
            recovery_rate=recovery_rate,
            avg_followup_turns=avg_followup,
            total_cost_usd=total_cost,
            cost_per_successful_task_usd=cost_per_success,
        ))

    def _sort_key(item: ScenarioFailureMetric):
        completion_ratio = (item.completed_count / item.total_attempts) if item.total_attempts > 0 else 1.0
        return (completion_ratio, -item.refused_count, item.recovery_rate if item.recovery_rate is not None else 2.0, item.scenario)

    items.sort(key=_sort_key)
    final_status = source_status
    if source_status == "ok" and not items:
        final_status = "no_scenario_data"
    note = source_note or (
        "成功任务成本 = 总尝试含重试成本 ÷ 成功任务数；成功数为 0 时诚实标为 —（不除零、不伪造 0）。"
        if items else "暂无按场景聚合的任务成功率与成本数据。"
    )
    return FailingScenariosReport(source_status=final_status, source_note=note, items=tuple(items))


@dataclass(frozen=True)
class UnmetNeedRow:
    topic: str
    distinct_traveler_count: int
    distinct_traveler_share_pct: float | None
    raw_event_count: int
    raw_share_pct: float | None
    dedup_noise_removed: int
    rank_by_distinct: int
    rank_by_raw: int
    explanation: str


@dataclass(frozen=True)
class UnmetNeedsReport:
    source_status: str
    source_kind: str
    source_note: str
    total_distinct_travelers: int
    total_raw_events: int
    dedup_noise_removed: int
    items: tuple[UnmetNeedRow, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_status": self.source_status,
            "source_kind": self.source_kind,
            "source_note": self.source_note,
            "total_distinct_travelers": self.total_distinct_travelers,
            "total_raw_events": self.total_raw_events,
            "dedup_noise_removed": self.dedup_noise_removed,
            "items": [asdict(item) for item in self.items],
        }


def compute_unmet_needs(
    events: Iterable[Mapping[str, Any]],
    *,
    source_kind: str = "metrics",
    source_status: str = "ok",
    source_note: str = "",
) -> UnmetNeedsReport:
    """Aggregate unmet traveler needs strictly by distinct traveler count & share.

    Filters out repeated retries by the same traveler and provides an explicit raw vs deduplicated
    comparison per topic so single-user retry loops never skew product prioritization.
    """
    raw_counts: defaultdict[str, int] = defaultdict(int)
    distinct_sets: defaultdict[str, set[str]] = defaultdict(set)
    all_distinct: set[str] = set()
    total_raw = 0

    for ev in events:
        if not isinstance(ev, Mapping):
            continue
        if ev.get("satisfied") is True:
            continue
        traveler_key = str(ev.get("traveler_key") or ev.get("account_digest") or "").strip()
        topic = str(ev.get("topic") or ev.get("category") or "general").strip()[:64]
        if not traveler_key or not topic:
            continue
        raw_counts[topic] += 1
        distinct_sets[topic].add(traveler_key)
        all_distinct.add(traveler_key)
        total_raw += 1

    total_distinct = len(all_distinct)
    total_noise = total_raw - total_distinct

    if not raw_counts:
        note = source_note or "当前无未满足需求事件（已按独立旅客去重口径统计）。"
        return UnmetNeedsReport(
            source_status=source_status,
            source_kind=source_kind,
            source_note=note,
            total_distinct_travelers=0,
            total_raw_events=0,
            dedup_noise_removed=0,
            items=(),
        )

    topics_by_raw = sorted(raw_counts, key=lambda t: (-raw_counts[t], t))
    raw_ranks = {topic: idx + 1 for idx, topic in enumerate(topics_by_raw)}
    topics_by_distinct = sorted(raw_counts, key=lambda t: (-len(distinct_sets[t]), -raw_counts[t], t))

    rows: list[UnmetNeedRow] = []
    for idx, topic in enumerate(topics_by_distinct):
        d_cnt = len(distinct_sets[topic])
        r_cnt = raw_counts[topic]
        noise = r_cnt - d_cnt
        d_pct = round((d_cnt / total_distinct) * 100.0, 1) if total_distinct > 0 else None
        r_pct = round((r_cnt / total_raw) * 100.0, 1) if total_raw > 0 else None
        r_rank = raw_ranks[topic]
        d_rank = idx + 1
        if noise > 0:
            shift = f"（排名 raw #{r_rank} → 去重 #{d_rank}）" if r_rank != d_rank else ""
            explanation = f"原始 {r_cnt} 次，过滤同人重试噪音 {noise} 次，独立旅客 {d_cnt} 人{shift}"
        else:
            explanation = f"原始 {r_cnt} 次，均为独立旅客 {d_cnt} 人（无同人重试噪音）"
        rows.append(UnmetNeedRow(
            topic=topic,
            distinct_traveler_count=d_cnt,
            distinct_traveler_share_pct=d_pct,
            raw_event_count=r_cnt,
            raw_share_pct=r_pct,
            dedup_noise_removed=noise,
            rank_by_distinct=d_rank,
            rank_by_raw=r_rank,
            explanation=explanation,
        ))

    note = source_note or (
        f"严格按独立旅客数排序：原始事件 {total_raw} 条，"
        f"去重后覆盖 {total_distinct} 位独立旅客（共过滤同人重复重试噪音 {total_noise} 条）。"
    )
    return UnmetNeedsReport(
        source_status=source_status,
        source_kind=source_kind,
        source_note=note,
        total_distinct_travelers=total_distinct,
        total_raw_events=total_raw,
        dedup_noise_removed=total_noise,
        items=tuple(rows),
    )


def build_unmet_needs_from_rollup(rollup: Mapping[str, Any] | None, *, source_status: str, source_note: str) -> UnmetNeedsReport:
    """Validate and wrap pre-aggregated `OPS-METRICS.1` unmet-needs data."""
    if not isinstance(rollup, Mapping):
        return UnmetNeedsReport(
            source_status=source_status,
            source_kind="metrics",
            source_note=source_note,
            total_distinct_travelers=0,
            total_raw_events=0,
            dedup_noise_removed=0,
            items=(),
        )
    raw_items = rollup.get("items")
    if not isinstance(raw_items, list):
        return UnmetNeedsReport(
            source_status="unavailable",
            source_kind="metrics",
            source_note="指标通道返回的未满足需求结构异常，已降级为空。",
            total_distinct_travelers=0,
            total_raw_events=0,
            dedup_noise_removed=0,
            items=(),
        )
    total_distinct = _safe_nonneg_int(rollup.get("total_distinct_travelers", 0))
    total_raw = _safe_nonneg_int(rollup.get("total_raw_events", 0))
    cleaned: list[dict[str, Any]] = []
    for entry in raw_items[:50]:
        if not isinstance(entry, Mapping):
            continue
        topic = str(entry.get("topic", "")).strip()[:64]
        if not topic:
            continue
        d_cnt = _safe_nonneg_int(entry.get("distinct_traveler_count", 0))
        r_cnt = max(d_cnt, _safe_nonneg_int(entry.get("raw_event_count", d_cnt)))
        cleaned.append({"topic": topic, "distinct": d_cnt, "raw": r_cnt})
    if total_distinct == 0 and cleaned:
        total_distinct = max(item["distinct"] for item in cleaned)
    if total_raw == 0 and cleaned:
        total_raw = sum(item["raw"] for item in cleaned)
    if cleaned and (
        total_distinct < max(item["distinct"] for item in cleaned)
        or total_raw < sum(item["raw"] for item in cleaned)
    ):
        return UnmetNeedsReport(
            source_status="unavailable",
            source_kind="metrics",
            source_note="指标通道返回的独立旅客或原始事件合计不一致，已降级为空（绝不展示超 100% 占比）。",
            total_distinct_travelers=0,
            total_raw_events=0,
            dedup_noise_removed=0,
            items=(),
        )
    by_raw = sorted(cleaned, key=lambda x: (-x["raw"], x["topic"]))
    raw_ranks = {x["topic"]: idx + 1 for idx, x in enumerate(by_raw)}
    by_distinct = sorted(cleaned, key=lambda x: (-x["distinct"], -x["raw"], x["topic"]))
    rows: list[UnmetNeedRow] = []
    for idx, x in enumerate(by_distinct):
        d_cnt, r_cnt = x["distinct"], x["raw"]
        noise = r_cnt - d_cnt
        d_pct = round((d_cnt / total_distinct) * 100.0, 1) if total_distinct > 0 else None
        r_pct = round((r_cnt / total_raw) * 100.0, 1) if total_raw > 0 else None
        r_rank = raw_ranks[x["topic"]]
        d_rank = idx + 1
        shift = f"（排名 raw #{r_rank} → 去重 #{d_rank}）" if r_rank != d_rank else ""
        explanation = (
            f"原始 {r_cnt} 次，过滤同人重试噪音 {noise} 次，独立旅客 {d_cnt} 人{shift}"
            if noise > 0 else f"原始 {r_cnt} 次，均为独立旅客 {d_cnt} 人（无同人重试噪音）"
        )
        rows.append(UnmetNeedRow(
            topic=x["topic"],
            distinct_traveler_count=d_cnt,
            distinct_traveler_share_pct=d_pct,
            raw_event_count=r_cnt,
            raw_share_pct=r_pct,
            dedup_noise_removed=noise,
            rank_by_distinct=d_rank,
            rank_by_raw=r_rank,
            explanation=explanation,
        ))
    total_noise = max(0, total_raw - total_distinct)
    return UnmetNeedsReport(
        source_status=str(rollup.get("source_status") or source_status),
        source_kind=str(rollup.get("source_kind") or "metrics"),
        source_note=str(rollup.get("source_note") or source_note),
        total_distinct_travelers=total_distinct,
        total_raw_events=total_raw,
        dedup_noise_removed=total_noise,
        items=tuple(rows),
    )


@dataclass(frozen=True)
class DailyThreeQuestions:
    generated_at: str
    fact_reliability: FactReliabilityReport
    failing_scenarios: FailingScenariosReport
    unmet_needs: UnmetNeedsReport

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "g2c-daily-three-questions.1",
            "generated_at": self.generated_at,
            "q1_fact_reliability": self.fact_reliability.to_dict(),
            "q2_failing_scenarios": self.failing_scenarios.to_dict(),
            "q3_unmet_needs": self.unmet_needs.to_dict(),
        }


def build_daily_three_questions(
    *,
    now: datetime,
    today_bj: date,
    ops_snapshot=None,
    metrics_configured: bool = False,
    feedback_items=None,
    feedback_configured: bool = False,
    feedback_unavailable: bool = False,
    feedback_forbidden: bool = False,
    visitor_dir: Path | None = None,
    nia_seen_path: Path | None = None,
    nia_report_path: Path | None = None,
) -> DailyThreeQuestions:
    """Assemble the complete Daily Three Questions payload from real sources with honest degradation."""
    q1 = load_fact_reliability(
        today_bj,
        visitor_dir=visitor_dir,
        nia_seen_path=nia_seen_path,
        nia_report_path=nia_report_path,
    )

    dq = getattr(ops_snapshot, "daily_questions", None) if ops_snapshot is not None else None
    if isinstance(dq, Mapping) and isinstance(dq.get("failing_scenarios"), Mapping):
        fs_raw = dq["failing_scenarios"]
        fs_status = str(fs_raw.get("source_status") or "ok")
        fs_note = str(fs_raw.get("source_note") or "")
        fs_items = fs_raw.get("items")
        if isinstance(fs_items, list) and fs_status in ("ok", "no_scenario_data"):
            try:
                q2 = compute_failing_scenarios(fs_items, source_status=fs_status, source_note=fs_note)
            except ValueError:
                q2 = FailingScenariosReport(
                    source_status="unavailable",
                    source_note="场景级失败与成本汇总字段无效，已优雅降级为空。",
                    items=(),
                )
        else:
            q2 = FailingScenariosReport(
                source_status=fs_status if fs_status in _SOURCE_STATUS_LABELS else "unavailable",
                source_note=fs_note or "场景级失败与成本聚合暂不可用。",
                items=(),
            )
    elif not metrics_configured:
        q2 = FailingScenariosReport(
            source_status="not_configured",
            source_note="未配置 JT_WORKBENCH_OPS_METRICS_SOCKET 或场景汇总源，不展示假数据。",
            items=(),
        )
    elif ops_snapshot is None:
        q2 = FailingScenariosReport(
            source_status="unavailable",
            source_note="香港只读指标通道读取失败（fail-closed），场景统计暂不可用。",
            items=(),
        )
    else:
        q2 = FailingScenariosReport(
            source_status="not_configured",
            source_note="当前指标快照未提供按场景任务失败与成本汇总（待上游接入）。",
            items=(),
        )

    if isinstance(dq, Mapping) and isinstance(dq.get("unmet_needs"), Mapping):
        un_raw = dq["unmet_needs"]
        un_status = str(un_raw.get("source_status") or "ok")
        if un_status == "ok":
            try:
                q3 = build_unmet_needs_from_rollup(
                    un_raw,
                    source_status=un_status,
                    source_note=str(un_raw.get("source_note") or ""),
                )
            except ValueError:
                q3 = UnmetNeedsReport(
                    source_status="unavailable",
                    source_kind="metrics",
                    source_note="未满足需求汇总字段无效，已优雅降级为空。",
                    total_distinct_travelers=0,
                    total_raw_events=0,
                    dedup_noise_removed=0,
                    items=(),
                )
        elif feedback_items is not None and not feedback_forbidden:
            q3 = _unmet_from_feedback_items(feedback_items)
        elif feedback_forbidden:
            q3 = UnmetNeedsReport(
                source_status="not_configured",
                source_kind="restricted",
                source_note="当前角色无反馈通道只读权限，未读取 OPS-FEEDBACK.1（仅展示获授权的 Q1/Q2 或指标汇总源）。",
                total_distinct_travelers=0,
                total_raw_events=0,
                dedup_noise_removed=0,
                items=(),
            )
        else:
            q3 = UnmetNeedsReport(
                source_status=un_status if un_status in _SOURCE_STATUS_LABELS else "unavailable",
                source_kind="metrics",
                source_note=str(un_raw.get("source_note") or "未满足需求去重源暂不可用。"),
                total_distinct_travelers=0,
                total_raw_events=0,
                dedup_noise_removed=0,
                items=(),
            )
    elif feedback_forbidden:
        q3 = UnmetNeedsReport(
            source_status="not_configured",
            source_kind="restricted",
            source_note="当前角色无反馈通道只读权限，未读取 OPS-FEEDBACK.1（仅展示获授权的 Q1/Q2 或指标汇总源）。",
            total_distinct_travelers=0,
            total_raw_events=0,
            dedup_noise_removed=0,
            items=(),
        )
    elif feedback_items is not None:
        q3 = _unmet_from_feedback_items(feedback_items)
    elif feedback_unavailable:
        q3 = UnmetNeedsReport(
            source_status="unavailable",
            source_kind="feedback_channel_dedup",
            source_note="香港反馈只读通道暂不可用（fail-closed），不展示未满足需求假数据。",
            total_distinct_travelers=0,
            total_raw_events=0,
            dedup_noise_removed=0,
            items=(),
        )
    elif not feedback_configured and not metrics_configured:
        q3 = UnmetNeedsReport(
            source_status="not_configured",
            source_kind="none",
            source_note="未接入 OPS-METRICS.1 未满足需求汇总或 OPS-FEEDBACK.1 反馈通道，不伪造统计。",
            total_distinct_travelers=0,
            total_raw_events=0,
            dedup_noise_removed=0,
            items=(),
        )
    else:
        q3 = UnmetNeedsReport(
            source_status="not_configured",
            source_kind="none",
            source_note="当前视图未接入按独立旅客去重的未满足需求源（仅在接入反馈/指标通道后展示）。",
            total_distinct_travelers=0,
            total_raw_events=0,
            dedup_noise_removed=0,
            items=(),
        )

    return DailyThreeQuestions(
        generated_at=now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        fact_reliability=q1,
        failing_scenarios=q2,
        unmet_needs=q3,
    )


def _unmet_from_feedback_items(feedback_items) -> UnmetNeedsReport:
    events = [
        {
            "traveler_key": item.account_digest,
            "topic": item.category,
            "satisfied": False,
        }
        for item in feedback_items
    ]
    return compute_unmet_needs(
        events,
        source_kind="feedback_channel_dedup",
        source_status="ok",
        source_note="基于真实 OPS-FEEDBACK.1 记录按 account_digest 独立旅客去重（未授权条目仅计 unconsented 元信息类别）。",
    )


def _status_badge(status: str) -> str:
    label = _SOURCE_STATUS_LABELS.get(status, status)
    if status == "ok":
        cls = "pk-badge-ok"
    elif status in ("partial", "offline_seen_only", "no_scenario_data"):
        cls = "pk-badge-warn"
    else:
        cls = "pk-badge-danger"
    return f'<span class="pk-badge {cls}">{escape(label)}</span>'


def _fmt_pct(val: float | None) -> str:
    return "—" if val is None else f"{val:.1f}%"


def _fmt_rate_pct(val: float | None) -> str:
    return "—" if val is None else f"{val * 100.0:.1f}%"


def _fmt_usd(val: float | None) -> str:
    return "—" if val is None else f"${val:.4f}"


def _fmt_turns(val: float | None) -> str:
    return "—" if val is None else f"{val:.2f}"


def render_daily_questions_section(report: DailyThreeQuestions, *, json_url: str) -> str:
    """Server-rendered Daily Three Questions panel (strictly escaped, zero inline styles/scripts)."""
    q1 = report.fact_reliability
    q2 = report.failing_scenarios
    q3 = report.unmet_needs

    if q1.items:
        q1_rows = "".join(
            f'<tr><td><span class="pk-badge {"pk-badge-danger" if it.priority_label == "P0" else "pk-badge-warn" if it.priority_label == "P1" else ""}">{escape(it.priority_label)}</span></td>'
            f'<td><code>{escape(it.key)}</code><div class="fc-sub">{escape(_RISK_LABELS.get(it.risk, it.risk))} · {escape(_STATE_LABELS.get(it.state, it.state))}</div></td>'
            f'<td><time>{escape(it.review_on)}</time><div class="fc-sub">硬停 <time>{escape(it.hard_deadline)}</time></div></td>'
            f'<td>{escape(it.impact_reason)}</td></tr>'
            for it in q1.items[:8]
        )
        q1_body = (
            f'<div class="fc-sub">事实卡 {q1.total_cards if q1.total_cards is not None else "—"} 张：'
            f'已过期 <strong>{q1.expired_count}</strong> · 宽限复核 <strong>{q1.review_due_count}</strong> · '
            f'{q1.window_days} 天内到期 <strong>{q1.upcoming_count}</strong> · 缺复核人 <strong>{len(q1.no_reviewer_keys)}</strong></div>'
            f'<div class="table-panel"><table><thead><tr>'
            f'<th scope="col">优先级</th><th scope="col">事实卡</th><th scope="col">复核 / 硬停</th><th scope="col">决策影响</th>'
            f'</tr></thead><tbody>{q1_rows}</tbody></table></div>'
        )
    else:
        if q1.fact_cards_status == "ok":
            q1_body = f'<p class="muted">共 {q1.total_cards} 张事实卡，未来 {q1.window_days} 天内暂无到期项。</p>'
        else:
            q1_body = f'<p class="error" role="status">事实卡来源暂不可用（<code>{escape(q1.fact_cards_status)}</code>），未静默报绿。</p>'

    nia = q1.nia_watch
    nia_html = (
        f'<div class="dq-nia"><strong>NIA 政策监控（复用 <code>scripts/nia_watch.py</code>，无 changedetection.io）：</strong>'
        f'{_status_badge(nia.live_status)} '
        f'<span>已读基线 {nia.seen_count if nia.seen_count is not None else "—"} 条'
        f'{f"，最新 {escape(nia.latest_seen_date)}" if nia.latest_seen_date else ""}</span>'
        f'<div class="fc-sub">{escape(nia.note)}</div></div>'
    )
    if nia.new_notices:
        n_items = "".join(
            f'<li><code>{escape(n["date"])}</code> [{escape(n["column_name"])}] {escape(n["title"])}</li>'
            for n in nia.new_notices[:5]
        )
        nia_html += f'<ul class="dq-nia-list">{n_items}</ul>'

    if q2.items:
        q2_rows = "".join(
            f'<tr><td><code>{escape(it.scenario)}</code></td>'
            f'<td>{it.completed_count} / {it.total_attempts}</td>'
            f'<td>{it.refused_count}</td>'
            f'<td>{_fmt_rate_pct(it.recovery_rate)}</td>'
            f'<td>{_fmt_turns(it.avg_followup_turns)}</td>'
            f'<td>{_fmt_usd(it.cost_per_successful_task_usd)}</td></tr>'
            for it in q2.items[:10]
        )
        q2_body = (
            f'<div class="table-panel"><table><thead><tr>'
            f'<th scope="col">场景</th><th scope="col">完成 / 总尝试</th><th scope="col">拒答</th>'
            f'<th scope="col">恢复率</th><th scope="col">平均追问</th><th scope="col">成功任务成本</th>'
            f'</tr></thead><tbody>{q2_rows}</tbody></table></div>'
        )
    else:
        q2_body = f'<p class="muted">{escape(q2.source_note)}</p>'

    if q3.items:
        q3_rows = "".join(
            f'<tr><td><code>{escape(it.topic)}</code></td>'
            f'<td><strong>{it.distinct_traveler_count}</strong> ({_fmt_pct(it.distinct_traveler_share_pct)})</td>'
            f'<td>{it.raw_event_count} ({_fmt_pct(it.raw_share_pct)})</td>'
            f'<td>{escape(it.explanation)}</td></tr>'
            for it in q3.items[:10]
        )
        q3_body = (
            f'<div class="fc-sub">独立旅客合计 <strong>{q3.total_distinct_travelers}</strong> 人 · '
            f'原始事件 {q3.total_raw_events} 次 · 已过滤重试噪音 <strong>{q3.dedup_noise_removed}</strong> 次</div>'
            f'<div class="table-panel"><table><thead><tr>'
            f'<th scope="col">需求/问题域</th><th scope="col">独立旅客数（占比）</th>'
            f'<th scope="col">原始事件（占比）</th><th scope="col">去重对比说明</th>'
            f'</tr></thead><tbody>{q3_rows}</tbody></table></div>'
        )
    else:
        q3_body = f'<p class="muted">{escape(q3.source_note)}</p>'

    return f'''
      <section class="wb-home-section dq-section" aria-label="每日三问运维视图">
        <div class="dash-head">
          <h2>每日三问运维视图</h2>
          <span class="muted">生成时间 <code>{escape(report.generated_at)}</code> · <a href="{escape(json_url, quote=True)}">JSON API</a></span>
        </div>
        <div class="dq-grid">
          <article class="panel dq-card">
            <div class="dq-card-head">
              <h3>1. 哪些关键事实快不再可靠</h3>
              {_status_badge(q1.source_status)}
            </div>
            {q1_body}
            {nia_html}
          </article>
          <article class="panel dq-card">
            <div class="dq-card-head">
              <h3>2. 哪些场景始终办不成</h3>
              {_status_badge(q2.source_status)}
            </div>
            {q2_body}
            <p class="fc-sub">{escape(q2.source_note)}</p>
          </article>
          <article class="panel dq-card">
            <div class="dq-card-head">
              <h3>3. 哪些旅客需求尚未被满足</h3>
              {_status_badge(q3.source_status)}
            </div>
            {q3_body}
            <p class="fc-sub">{escape(q3.source_note)}</p>
          </article>
        </div>
      </section>'''
