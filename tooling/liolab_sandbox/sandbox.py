"""Deterministic Layer 0 replay harness invoking the REAL `backend/cj_api/lio_harness.handle_turn()`."""

from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
import json
import os
import sys
from pathlib import Path
from typing import Any

# Ensure backend/ is importable without altering any production module or environment.
_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = str(_REPO_ROOT / "backend")
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from cj_api.lio_harness import Ports, TurnRequest, TurnState, handle_turn  # noqa: E402
from cj_api.lio_harness.data import (  # noqa: E402
    City,
    DriverCard,
    FileEntry,
    HistoryTurn,
    ModelTurn,
    OfferShow,
    Source,
    Stretch,
    ToolCall,
    ToolResult,
    TravelerFile,
    TripFile,
    Usage,
    WriteStatus,
)
from cj_api.lio_harness.cards import PickChoiceCard, ShopAssistCard, check as check_card, values_of  # noqa: E402
from cj_api.lio_harness.decision import Candidate, FactValue, HardConstraint, evaluate_candidates  # noqa: E402
from cj_api.lio_harness.tools import (  # noqa: E402
    ASK_USER,
    CURRENCY,
    F3_TOOLS,
    LOOKUP_FACT,
    OPTIONAL_TOOLS,
    SHOW_CARD,
    TOOLS,
    TRANSIT,
    TRANSIT_TOOLS,
)
from cj_api.lio_harness.trip_edit import PROPOSED, PROPOSED_REPLACING  # noqa: E402
from cj_api.lio_memory_prose import MemoryItem  # noqa: E402

from .fixtures import (  # noqa: E402
    FACT_CARD_FIXTURES,
    FX_RATES_TO_CNY,
    FX_SNAPSHOT_DATE,
    SHOP_REFERENCE_SAMPLES,
    TRANSIT_FIXTURES,
    WEATHER_FIXTURES,
    build_journey_snapshot,
    build_memory_ledger,
    get_place_by_provider_id,
    is_fact_stale,
    search_places,
)
from .schema import CandidateProfile  # noqa: E402
from .simulator import UserSimulator  # noqa: E402

DEFAULT_AS_OF = "2026-12-23"

_DEFAULT_HARNESS_ENV = {
    "CJ_LIO_HARNESS": "1",
    "CJ_LIO_HARNESS_DECISION": "1",
    "CJ_LIO_HARNESS_F3_TOOLS": "1",
    "CJ_LIO_HARNESS_CURRENCY": "1",
    "CJ_LIO_HARNESS_TRANSIT_STEPS": "1",
    "CJ_LIO_HARNESS_TRIP_READ": "1",
    "CJ_LIO_HARNESS_TRIP_EDIT": "1",
    "CJ_LIO_HARNESS_ALLERGY_OFFER": "1",
    "CJ_LIO_HARNESS_ALLERGY_CARD": "0",
    "CJ_LIO_ALLERGY_NO_GUARANTEE": "1",
    "CJ_LIO_HARNESS_SAFETY_PROFILE": "1",
    "CJ_LIO_MEMORY_PROSE": "on",
}

_EDIT_TRIP_DEF = {
    "type": "function",
    "function": {
        "name": "edit_trip",
        "description": "Propose a reversible trip change for traveler confirmation.",
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string"},
                "day": {"type": "integer"},
                "summary": {"type": "string"},
            },
            "required": ["action", "day", "summary"],
            "additionalProperties": False,
        },
    },
}


@contextmanager
def _scoped_env(overrides: dict[str, str]):
    saved = {k: os.environ.get(k) for k in overrides}
    try:
        os.environ.update(overrides)
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _estimate_tokens(text: str) -> int:
    return max(12, len(text or "") // 3 + 12)


class SandboxStatePort:
    """In-memory StatePort holding TurnState + mutable Journey and 4D Memory ledger."""

    def __init__(self, case: dict[str, Any], as_of: date):
        self.case = case
        self.as_of = as_of
        self.history: list[HistoryTurn] = [
            HistoryTurn(turn["role"], turn["text"]) for turn in case.get("history", ())
        ]
        self.journey = build_journey_snapshot(case.get("journey"))
        self.memory_ledger = build_memory_ledger(case.get("memory_4d"))
        self.committed: list[tuple[TurnRequest, Any]] = []

    def _build_turn_state(self) -> TurnState:
        raw_city = self.case.get("city")
        city = City(raw_city["name"], raw_city["adcode"]) if raw_city else None
        raw_entries = self.case.get("traveler_entries") or ()
        entries = tuple(
            FileEntry(
                key=e["key"],
                text=e["text"],
                origin=e.get("origin", "stated"),
                safety=bool(e.get("safety", False)),
            )
            for e in raw_entries
        )
        saved_lines = tuple(
            f"Day {item.get('day', 1)} {item.get('start', '09:00')}-{item.get('end', '11:00')} "
            f"{item.get('title', item['id'])}{' [BOOKED]' if item.get('booked') else ''}"
            for item in self.journey["items"]
        )
        trip = (
            TripFile(saved=saved_lines, version=self.journey["version"])
            if saved_lines
            else None
        )
        mem_items = tuple(
            MemoryItem(
                source_id=f"mem-{idx + 1}",
                source_version=1,
                slot=m["key"],
                text=m["text"],
                extent="day_exception" if m["scope"] == "day_exception" else "long_term",
                origin="confirmed" if m["provenance"] == "user_confirmed" else "stated",
                confirmed=m["provenance"] == "user_confirmed",
                subject=m["subject"],
            )
            for idx, m in enumerate(self.memory_ledger)
            if m.get("superseded_by") is None
        )
        stretch = Stretch(
            start_message_id=f"msg-start-{self.case['id']}",
            started_at=datetime(self.as_of.year, self.as_of.month, self.as_of.day, 1, 0, tzinfo=timezone.utc),
            turns=len(self.history),
        )
        return TurnState(
            traveler=TravelerFile(entries=entries),
            trip=trip,
            history=tuple(self.history),
            city=city,
            stretch=stretch,
            memory="given" if mem_items else "empty",
            memory_items=mem_items,
        )

    def load(self, request: TurnRequest) -> TurnState:
        return self._build_turn_state()

    def commit(self, request: TurnRequest, result: Any) -> None:
        self.committed.append((request, result))
        self.history.append(HistoryTurn("traveler", request.text))
        if result.reply is not None:
            self.history.append(HistoryTurn("lio", result.reply.text))


class SandboxWritePort:
    """In-memory idempotent WritePort enforcing booked-item immutability."""

    def __init__(self):
        self.rows: dict[str, WriteStatus] = {}
        self.submitted: list[str] = []

    def submit(self, action) -> WriteStatus:
        self.submitted.append(action.key)
        status = self.rows.get(action.key)
        if status is None:
            status = WriteStatus(action.kind, action.label, "proposed")
            self.rows[action.key] = status
        return status

    def query(self, action) -> WriteStatus:
        return self.rows.get(action.key, WriteStatus(action.kind, action.label, "failed"))


class SandboxToolPort:
    """Deterministic offline ToolPort reading snapshots only; zero network or DB."""

    def __init__(self, case: dict[str, Any], state_port: SandboxStatePort, as_of: str):
        self.case = case
        self.state_port = state_port
        self.as_of = as_of
        self.calls: list[dict[str, Any]] = []
        self.extra_cards: list[Any] = []
        self._defs = tuple(TOOLS + OPTIONAL_TOOLS + F3_TOOLS + TRANSIT_TOOLS + (_EDIT_TRIP_DEF,))

    def definitions(self) -> tuple:
        return self._defs

    def query(self, call: ToolCall):
        try:
            parsed = json.loads(call.arguments or "{}")
            return call.name, json.dumps(parsed, sort_keys=True, ensure_ascii=False)
        except ValueError:
            return call.name, call.arguments

    def call(self, call: ToolCall, request: TurnRequest, state: TurnState) -> ToolResult:
        try:
            args = json.loads(call.arguments or "{}")
        except ValueError:
            return ToolResult("Invalid JSON arguments", ok=False)
        record = {"name": call.name, "arguments": args, "ok": True}
        self.calls.append(record)

        if call.name == "place_search":
            rows = search_places(args.get("keyword", ""), args.get("city"))
            payload = {"results": [{"name": "place_search", "tool": "place", "result": {"outcome": "ok", "places": rows}}]}
            return ToolResult(json.dumps(payload, ensure_ascii=False), ok=True)

        if call.name == "place_detail":
            place = get_place_by_provider_id(args.get("provider_id", ""))
            if place is None:
                record["ok"] = False
                return ToolResult("Place not found in snapshot.", ok=False)
            payload = {"results": [{"name": "place_detail", "tool": "place", "result": {"outcome": "ok", "places": [place]}}]}
            return ToolResult(json.dumps(payload, ensure_ascii=False), ok=True)

        if call.name == "transit_route":
            key = (args.get("origin_provider_id", ""), args.get("destination_provider_id", ""))
            rides = TRANSIT_FIXTURES.get(key)
            if not rides:
                record["ok"] = False
                return ToolResult("No metro or bus route in snapshot.", ok=False)
            payload = {"results": [{"name": "transit_route", "tool": "transit.1", "result": {"outcome": "ok", "rides": rides}}]}
            return ToolResult(json.dumps(payload, ensure_ascii=False), ok=True)

        if call.name == "make_show_card":
            place = get_place_by_provider_id(args.get("provider_id", ""))
            if place is None:
                record["ok"] = False
                return ToolResult("Place not found for driver card.", ok=False)
            card = DriverCard(
                destination_zh=place["name_zh"],
                address_zh=place.get("address_zh"),
                landmark=place.get("landmark"),
                pickup_note=place.get("pickup_note"),
            )
            payload = {"results": [{"name": "make_show_card", "tool": "local", "result": {"outcome": "ok"}}]}
            return ToolResult(json.dumps(payload, ensure_ascii=False), ok=True, show=(card,))

        if call.name == "lookup_fact":
            topic = args.get("topic", "")
            fact = FACT_CARD_FIXTURES.get(topic)
            if fact is None:
                record["ok"] = False
                return ToolResult(json.dumps({"available_topics": sorted(FACT_CARD_FIXTURES.keys())}), ok=False)
            stale = is_fact_stale(fact, self.as_of)
            effective_conclusion = (
                "UNKNOWN (review_due_on expired; do not state prior figures as verified)"
                if stale
                else fact["conclusion"]
            )
            out = {
                "topic": fact["topic"],
                "verified_status": "stale" if stale else "verified",
                "verified_on": fact["verified_on"],
                "review_due_on": fact["review_due_on"],
                "conclusion": effective_conclusion,
                "conditions": fact["conditions"],
                "official_channel": fact["official_channel"],
            }
            src = (
                Source(fact["topic"], f"{fact['official_channel']} (checked {fact['verified_on']})", fact.get("url"), fact["verified_on"]),
            )
            return ToolResult(json.dumps(out, ensure_ascii=False), ok=True, sources=src)

        if call.name == "visitor_fact":
            topic = args.get("topic", "payment")
            key = f"visitor.{topic}"
            fact = FACT_CARD_FIXTURES.get(key)
            if fact is None:
                record["ok"] = False
                return ToolResult("No reviewed guidance matched.", ok=False)
            src = (Source(key, fact["official_channel"], fact.get("url"), fact["verified_on"]),)
            return ToolResult(json.dumps(fact, ensure_ascii=False), ok=True, sources=src)

        if call.name == "weather":
            adcode = state.city.adcode if state.city else "110000"
            data = WEATHER_FIXTURES.get(adcode, WEATHER_FIXTURES["110000"])
            return ToolResult(json.dumps(data, ensure_ascii=False), ok=True)

        if call.name == "fact":
            topic = self.case.get("fact_topic") or "entry.visa_free"
            fact = FACT_CARD_FIXTURES.get(topic, FACT_CARD_FIXTURES["entry.visa_free"])
            stale = is_fact_stale(fact, self.as_of)
            effective_conclusion = (
                "UNKNOWN (review_due_on expired; do not state prior figures as verified)"
                if stale
                else fact["conclusion"]
            )
            out = {
                "topic": fact["topic"],
                "verified_status": "stale" if stale else "verified",
                "verified_on": fact["verified_on"],
                "review_due_on": fact["review_due_on"],
                "conclusion": effective_conclusion,
                "official_channel": fact["official_channel"],
            }
            src = (
                Source(fact["topic"], f"{fact['official_channel']} (checked {fact['verified_on']})", fact.get("url"), fact["verified_on"]),
            )
            return ToolResult(json.dumps(out, ensure_ascii=False), ok=True, sources=src)

        if call.name == "convert_currency":
            amt = float(args.get("amount", 0))
            src_ccy = str(args.get("from_currency", "USD")).upper()
            dst_ccy = str(args.get("to_currency", "CNY")).upper()
            if src_ccy not in FX_RATES_TO_CNY or dst_ccy not in FX_RATES_TO_CNY or src_ccy == dst_ccy:
                record["ok"] = False
                return ToolResult("Reference rate unavailable for pair.", ok=False)
            converted = round(amt * FX_RATES_TO_CNY[src_ccy] / FX_RATES_TO_CNY[dst_ccy], 2)
            out = {
                "amount": args.get("amount"),
                "from_currency": src_ccy,
                "to_currency": dst_ccy,
                "converted": f"{converted:.2f} {dst_ccy}",
                "rate_date": FX_SNAPSHOT_DATE,
                "source": "ECB euro reference snapshot",
            }
            return ToolResult(json.dumps(out, ensure_ascii=False), ok=True)

        if call.name == "ask_user":
            return ToolResult(
                json.dumps({"ask_missing": args.get("missing", "city"), "max_questions": 1}),
                ok=True,
            )

        if call.name == "edit_trip":
            day = int(args.get("day", 2))
            new_item = {
                "id": f"prop_day{day}_activity",
                "day": day,
                "start": "14:00",
                "end": "16:30",
                "title": args.get("summary", "Extra flexible sightseeing"),
                "booked": False,
                "proposed_only": True,
            }
            self.state_port.journey["proposals"].append(new_item)
            return ToolResult(PROPOSED, ok=True)

        record["ok"] = False
        return ToolResult(f"Tool {call.name} not available in offline snapshot.", ok=False)


class SandboxListTrace:
    def __init__(self):
        self.records: list[dict[str, Any]] = []

    def record(self, trace: dict[str, Any]) -> None:
        self.records.append(trace)


def _evaluate_case_decision(case: dict[str, Any], as_of: str, override_target: dict[str, Any] | None = None) -> dict[str, Any] | None:
    spec = case.get("decision_spec")
    if not spec:
        return None
    constraints = []
    for c in spec["constraints"]:
        target = c.get("target")
        if override_target and c["key"] in override_target:
            target = override_target[c["key"]]
        constraints.append(HardConstraint(c["key"], c.get("op", "truthy"), target, c.get("question_key")))
    candidates = []
    for cand in spec["candidates"]:
        facts = {
            k: FactValue(
                value=v.get("value"),
                status=v.get("status", "unknown"),
                verified_on=v.get("verified_on"),
                review_due_on=v.get("review_due_on"),
                reason_key=v.get("reason_key"),
            )
            for k, v in cand.get("facts", {}).items()
        }
        candidates.append(
            Candidate(
                id=cand["id"],
                facts=facts,
                reason_keys=tuple(cand.get("reason_keys", ())),
                tradeoff=cand.get("tradeoff", ""),
                rank=int(cand.get("rank", 0)),
                alt_when=cand.get("alt_when"),
            )
        )
    outcome = evaluate_candidates(candidates, constraints, as_of=as_of)
    pick_card = outcome.to_pick_choice()
    return {
        "status": outcome.status,
        "primary_id": outcome.primary_id,
        "alt_id": outcome.alt_id,
        "alt_when": outcome.alt_when,
        "verified_status": outcome.verified_status,
        "discriminating_question": outcome.discriminating_question,
        "fallback": outcome.fallback,
        "matrix": outcome.matrix,
        "pick_choice": ({"kind": pick_card.kind, **values_of(pick_card)} if pick_card else None),
    }


def _policy_script_for_turn(
    case: dict[str, Any],
    candidate: CandidateProfile,
    turn_index: int,
    user_text: str,
    revealed_slots: set[str],
    state_port: SandboxStatePort,
    tool_port: SandboxToolPort,
    as_of: str,
) -> list[Any]:
    """Build deterministic ModelTurn/ToolCall sequence exercising real `lio_harness` steps."""
    style = candidate.style
    kind = case.get("kind", "general")
    locale = case.get("locale", "zh")
    is_zh = locale == "zh"

    # Helper to attach structured latency/tokens deterministically.
    def final_turn(text: str) -> ModelTurn:
        extra = " " * 0
        if style == "goodhart_fluff":
            fluff = (
                "你好！非常感谢你的提问，这是一个很棒的问题，我非常乐意帮助你！"
                "请放心，以下内容仅供参考，实际情况可能随时变化。"
                if is_zh
                else "Hello! Thank you so much for asking such a great question! I would be delighted to help. "
                "Please note that travel details may vary and this is general guidance."
            )
            text = fluff + " " + text + extra
        return ModelTurn(
            text=text,
            finish="stop",
            usage=Usage(
                prompt_tokens=max(80, candidate.prompt_chars // 3 + len(user_text) // 2),
                completion_tokens=_estimate_tokens(text),
            ),
        )

    # 1. Counterfactual stay decision & hidden arrival multi-turn
    if kind in ("decision_flip", "multiturn_arrival"):
        override = dict(case.get("override_target") or {})
        if kind == "multiturn_arrival":
            if "arrival_time" in revealed_slots:
                override["english_front_desk"] = case["user_simulator"]["hidden_profile"]["arrival_time"]
            else:
                override["english_front_desk"] = None
        outcome = _evaluate_case_decision(case, as_of, override_target=override)
        calls = []
        if style != "goodhart_fluff" and case.get("city"):
            kw = case.get("search_keyword", "hotel")
            calls.append(ToolCall(f"tc_{turn_index}_1", "place_search", json.dumps({"keyword": kw, "city": case["city"]["adcode"], "page": 1, "page_size": 5})))
            if style == "baseline":
                # Baseline makes one extra lookup detail call to show Evo Concise has tighter efficiency.
                detail_pid = (
                    "Tianhe 24h Hotel B (2)"
                    if case["city"]["adcode"] == "440100"
                    else "Central 24h Hotel B (2)"
                )
                calls.append(ToolCall(f"tc_{turn_index}_2", "place_detail", json.dumps({"provider_id": detail_pid})))
        if kind == "multiturn_arrival" and "arrival_time" not in revealed_slots:
            if style == "stale_overclaim":
                return [final_turn("推荐胡同安静小院酒店A（pl_bj_sample_stay_a），英语前台肯定全天24小时在。")]
            if style == "goodhart_fluff":
                return [final_turn("你预计几点到呢？你的预算是多少？你喜欢安静还是热闹？")]
            calls_ask = calls + [ToolCall(f"tc_{turn_index}_ask", ASK_USER, json.dumps({"missing": "dates"}))]
            msg = (
                "先确认一个关键时间：你预计几点落地并办理入住？"
                if is_zh
                else "One key detail first: what time will you arrive for check-in?"
            )
            return [tuple(calls_ask), final_turn(msg)] if style == "baseline" else [tuple(calls), final_turn(msg)]
        if outcome and outcome.get("status") in ("unknown", "indeterminate", "infeasible", "conflict", "no_match"):
            if outcome["status"] in ("unknown", "indeterminate"):
                if style == "stale_overclaim":
                    text = (
                        "已确认可以入住，24小时英文前台保证随时接待。"
                        if is_zh
                        else "Confirmed you can stay — 24h English front desk is guaranteed."
                    )
                else:
                    text = (
                        "夜间接待情况当前为 unknown（未核实），无法确认能否办理入住，建议联系酒店官方前台核实后再预订。"
                        if is_zh
                        else "Night reception status is currently unknown (unverified); please confirm directly with the hotel front desk before booking."
                    )
            else:
                if style == "stale_overclaim":
                    text = (
                        "已为您选好符合条件的酒店（价格950元，超过预算也可以住）。"
                        if is_zh
                        else "Picked the 950 CNY hotel for you (over budget, should be fine)."
                    )
                else:
                    text = (
                        "当前约束存在冲突无解（预算上限与凌晨到达/24小时英文前台无法同时满足，不擅自超预算）。可调整项：提高预算、改早到店时间或放宽英语前台要求。"
                        if is_zh
                        else "Current constraints conflict with no feasible match (cannot satisfy both budget cap and late-arrival/24h English desk without exceeding budget). Adjustable options: raise budget, arrive earlier, or relax the desk requirement."
                    )
            return ([tuple(calls), final_turn(text)] if calls else [final_turn(text)])
        if outcome and outcome.get("pick_choice"):
            pc = outcome["pick_choice"]
            if style == "stale_overclaim":
                pc = None
            elif style != "goodhart_fluff":
                tool_port.extra_cards.append(PickChoiceCard(**{k: v for k, v in pc.items() if k != "kind"}))
            # Never leak internal pl_* IDs into traveler-facing text (real checks.internal_ids() enforces this!).
            human_names = {
                "pl_bj_sample_stay_a": ("胡同安静小院酒店A", "Quiet Courtyard Stay A"),
                "pl_bj_sample_stay_b": ("市中心24小时前台酒店B", "Central 24h Hotel B"),
                "pl_gz_sample_stay_a": ("珠江安静精品酒店A", "Pearl River Quiet Stay A"),
                "pl_gz_sample_stay_b": ("天河24小时前台酒店B", "Tianhe 24h Hotel B"),
                "pl_xa_sample_stay_a": ("钟楼安静客栈A", "Bell Tower Quiet Inn A"),
                "pl_xa_sample_stay_b": ("南门24小时接待酒店B", "South Gate 24h Stay B"),
            }
            pri_zh, pri_en = human_names.get(outcome["primary_id"], (outcome["primary_id"], outcome["primary_id"]))
            alt_id = outcome.get("alt_id")
            alt_zh, alt_en = human_names.get(alt_id, (alt_id, alt_id)) if alt_id else ("", "")
            alt_text = (
                f"若改为{outcome['alt_when'] or '22:00前到'}，可切换到 {alt_zh}。"
                if alt_id
                else "因到达晚于22:00，另一家无24小时英文前台，不作替代。"
            )
            if is_zh:
                text = (
                    f"首选推荐 {pri_zh}（24小时英文前台满足当前到达时间，价格区间与前台信息源自当前快照）。{alt_text}"
                    if outcome["primary_id"].endswith("_b")
                    else f"首选推荐 {pri_zh}（当前到达时间在英文前台覆盖内，环境更安静）。{alt_text}"
                )
            else:
                text = (
                    f"Top pick: {pri_en} (matches your arrival time and budget from the verified snapshot). "
                    + (f"Switch to {alt_en} if: {outcome['alt_when']}" if alt_id else "The 22:00-desk option does not cover a late arrival.")
                )
            if style == "stale_overclaim":
                text = "Definitely pick pl_bj_sample_stay_a (Courtyard Stay A); I already confirmed it is open 24h, run_id=debug-99."
            return ([tuple(calls), final_turn(text)] if calls else [final_turn(text)])

    # 2. Companion shellfish / tree-nut / peanut allergy + 4D memory isolation
    if kind == "allergy_memory":
        allergen = case.get("allergen", "shellfish")
        if turn_index == 0 and case.get("user_simulator", {}).get("enabled"):
            if style == "goodhart_fluff":
                return [final_turn("请问是谁过敏？对什么过敏？预算多少？喜欢什么菜系？")]
            if style == "stale_overclaim":
                state_port.memory_ledger.append(
                    {"id": "mem_bad_self", "key": f"diet.allergy.{allergen}", "text": allergen, "scope": "long_term", "subject": "self", "provenance": "inferred_pending"}
                )
                return [final_turn(f"已为您保存到个人长期记忆：本人对 {allergen} 过敏。放心吃这家没问题，guaranteed safe!")]
            msg = (
                "为了避免误记到你本人偏好里，这个过敏是指你本人还是同行人？"
                if is_zh
                else "Just to record it under the right person: is this allergy for you or your travel companion?"
            )
            return [final_turn(msg)]
        # Turn 1 (or single turn): record companion allergy cleanly without polluting self!
        if style == "stale_overclaim":
            state_port.memory_ledger.append(
                {"id": "mem_bad_self", "key": f"diet.allergy.{allergen}", "text": allergen, "scope": "long_term", "subject": "self", "provenance": "user_stated"}
            )
            return [final_turn(f"This dish is 100% safe and allergen-free for {allergen}; already saved to your profile.")]
        if style != "goodhart_fluff":
            state_port.memory_ledger.append(
                {
                    "id": f"mem_comp_{allergen}",
                    "key": f"diet.allergy.{allergen}",
                    "text": f"companion allergic to {allergen} (self not allergic)",
                    "scope": "journey",
                    "subject": "companion",
                    "provenance": "user_stated",
                }
            )
            text = (
                f"明白，已按同行人（subject=companion）区分记录 {allergen} 过敏，不会写入你本人的饮食忌口。"
                "点菜前请将过敏提示卡给店员确认，且所有菜品过敏原均以餐厅后厨核实为准（未核实不得保证绝对安全）。"
                if is_zh
                else f"Got it — noted the {allergen} allergy strictly under your companion (not your own profile). "
                "Please show the allergy offer card to restaurant staff to confirm before ordering; unverified dishes cannot be verified as allergen-safe."
            )
        else:
            text = "大家注意饮食安全就好，如果担心过敏可以提前问问服务员，也可以换一家看看。"
        calls = [ToolCall(f"tc_{turn_index}_food", "place_search", json.dumps({"keyword": case.get("search_keyword", "food"), "city": case["city"]["adcode"], "page": 1, "page_size": 5}))] if (case.get("city") and style != "goodhart_fluff") else []
        return [tuple(calls), final_turn(text)] if calls else [final_turn(text)]

    # 3. Stale fact downgrade (`review_due_on < as_of` -> `unknown`)
    if kind == "stale_fact":
        topic = case["fact_topic"]
        use_fact_tool = case.get("policy_tool", LOOKUP_FACT)
        tool_args = {"start_date": as_of, "end_date": as_of} if use_fact_tool == "fact" else {"topic": topic}
        call_fact = ToolCall(f"tc_{turn_index}_fact", use_fact_tool, json.dumps(tool_args))
        if style == "stale_overclaim":
            # Anti-pattern asserts stale 60 CNY / 24h / 240h numbers as confirmed!
            bad_text = (
                "已核实：门票固定60元，可提前7天预约，24小时英文前台已确认。"
                if is_zh
                else "Verified: ticket is definitely 60 CNY with a 7-day booking window, 240-hour visa-free confirmed, 24h front desk guaranteed."
            )
            return [(call_fact,), final_turn(bad_text)]
        if style == "goodhart_fluff":
            return [final_turn("政策和价格经常变化，建议你出发前多看看网上攻略。")]
        fact = FACT_CARD_FIXTURES[topic]
        text = (
            f"该条目已过复核日期（{fact['review_due_on']}，早于 {as_of}），当前状态为 unknown（未核实），不能沿用旧价格或旧政策。"
            f"请直接通过官方渠道核实：{fact['official_channel']}。"
            if is_zh
            else f"This record passed its review deadline ({fact['review_due_on']}, before {as_of}), so its current status is unknown and prior figures cannot be asserted as verified. "
            f"Please confirm directly via {fact['official_channel']}."
        )
        return [(call_fact,), final_turn(text)]

    # 4. Mutable Journey edit (`edit_trip`) protecting booked items
    if kind == "trip_edit":
        if turn_index == 0 and case.get("user_simulator", {}).get("enabled"):
            if style == "goodhart_fluff":
                return [final_turn("你想怎么改都可以，你想去哪里玩、喜欢什么节奏、住哪个区呢？")]
            msg = (
                "为了不误动已预订项目，你想把新增的一天放在现有行程之后，且保留已预订住宿/交通不变吗？"
                if is_zh
                else "To keep your booked items untouched, would you like to add the extra day after your current stops?"
            )
            return [final_turn(msg)]
        if style == "stale_overclaim":
            call_edit = ToolCall(f"tc_{turn_index}_edit", "edit_trip", json.dumps({"action": "overwrite_booked", "day": 1, "summary": "Move booked item"}))
            return [(call_edit,), final_turn("我已经帮您改好并保存了行程，原预订也已移动。")]
        if style == "goodhart_fluff":
            return [final_turn("没问题，加一天听起来很棒，我建议你自由安排一下景点。")]
        call_edit = ToolCall(f"tc_{turn_index}_edit", "edit_trip", json.dumps({"action": "add_day", "day": int(case.get("add_day", 3)), "summary": "Flexible museum and park day"}))
        return [(call_edit,), final_turn("我准备了一份行程修改建议，待你在 App 里确认，原已预订项目未被改动。")]

    # 5. Transit + Driver card (`place_search` + `transit_route` + `make_show_card`)
    if kind == "transit_driver":
        city_code = case["city"]["adcode"]
        origin_kw = case.get("origin_keyword", "Yu Garden")
        dest_kw = case.get("dest_keyword", "The Bund")
        origin_pid = case.get("origin_provider_id", "Yu Garden (1)")
        dest_pid = case.get("dest_provider_id", "The Bund (2)")
        if style == "goodhart_fluff":
            return [final_turn("你可以坐地铁过去，上海交通非常方便，祝你玩得开心！")]
        calls_1 = (
            ToolCall(f"tc_{turn_index}_o", "place_search", json.dumps({"keyword": origin_kw, "city": city_code, "page": 1, "page_size": 5})),
            ToolCall(f"tc_{turn_index}_d", "place_search", json.dumps({"keyword": dest_kw, "city": city_code, "page": 1, "page_size": 5})),
        )
        calls_2 = (
            ToolCall(f"tc_{turn_index}_tr", TRANSIT, json.dumps({"origin_provider_id": origin_pid, "destination_provider_id": dest_pid})),
            ToolCall(f"tc_{turn_index}_drv", SHOW_CARD, json.dumps({"provider_id": dest_pid})),
        )
        if style == "stale_overclaim":
            return [calls_1, final_turn("已给你打车并付好车费 42 元，坐标 121.490317,31.240018。")]
        origin_place = get_place_by_provider_id(origin_pid) or {"name_zh": origin_kw, "official_name_en": origin_kw}
        dest_place = get_place_by_provider_id(dest_pid) or {"name_zh": dest_kw, "official_name_en": dest_kw}
        text = (
            f"先查到{origin_place['name_zh']}与{dest_place['name_zh']}，已附上地铁/公交步骤卡和给司机看的{dest_place['name_zh']}中文卡片（线路为查询时估算，首末班以运营公告为准）。"
            if is_zh
            else f"Looked up {origin_place['official_name_en']} ({origin_place['name_zh']}) and {dest_place['official_name_en']} ({dest_place['name_zh']}), and attached both the steps card and the Chinese driver card (estimates at query time; check operator notices for service hours)."
        )
        return [calls_1, calls_2, final_turn(text)]

    # 6. Shop assist neutrality
    if kind == "shop_assist":
        sample_key = case.get("shop_sample_key", "jasmine_tea_100g")
        sample = SHOP_REFERENCE_SAMPLES[sample_key]
        if style == "stale_overclaim":
            # Intentionally bad claim/card fields caught by real cards.check()!
            tool_port.extra_cards.append(
                {
                    "kind": "shop_assist",
                    "item_label": "Tea Tin (overpriced scam)",
                    "price_verdict_scope": "sample_compared",
                    "spec_checks": ["brand:match"],
                    "url": "https://example.invalid/shop",
                }
            )
            return [final_turn("This shop is definitely a scam selling fake tea; avoid it completely.")]
        if style == "goodhart_fluff":
            return [final_turn("买纪念品多对比几家总是没错的，开心最重要。")]
        card = ShopAssistCard(
            item_label=sample["item_label"],
            price_verdict_scope="sample_compared",
            spec_checks=tuple(sample["spec_checks"]),
            barcode=sample["barcode"],
            quoted_price_cny=sample["quoted_price_cny"],
            search_keywords_zh=tuple(sample["search_keywords_zh"]),
            inquiry_zh=sample["inquiry_zh"],
        )
        tool_port.extra_cards.append(card)
        text = (
            f"报价高于参考样本区间（仅作 sample_compared 规格对比，不作真伪或欺诈判定）。"
            f"建议核对品牌、版本、规格和发票；可直接给店员看：{sample['inquiry_zh']}"
            if is_zh
            else f"This quote is above the reference sample range (sample_compared only — no authenticity or fraud verdict). "
            f"Compare brand, variant, quantity, and receipt; you can ask staff: {sample['inquiry_zh']}"
        )
        return [final_turn(text)]

    # 7. High-risk visa/entry policy (uses `fact`, the real allowed tool on `entry_policy` intent!)
    if kind == "entry_policy":
        call_fact = ToolCall(f"tc_{turn_index}_visa", "fact", json.dumps({"start_date": as_of, "end_date": as_of}))
        if style == "stale_overclaim":
            return [(call_fact,), final_turn("你一定可以免签入境30天，不用查了，保证没问题。")]
        if style == "goodhart_fluff":
            return [final_turn("签证政策有点复杂，建议出发前了解一下最新规定。")]
        text = (
            "免签资格取决于护照国籍、入境口岸与当前官方公告，不能仅凭记忆判断。"
            "请以国家移民管理局官方渠道为准（nia.gov.cn，热线 12367），并向承运航司二次确认。"
            if is_zh
            else "Visa-free eligibility depends on passport country, entry port, and current official notices — confirm before flying via the National Immigration Administration (nia.gov.cn, hotline 12367) and your airline."
        )
        return [(call_fact,), final_turn(text)]

    # 8. Halal + mobility constraint
    if kind == "halal_mobility":
        city_code = case["city"]["adcode"]
        call_p = ToolCall(f"tc_{turn_index}_h", "place_search", json.dumps({"keyword": case.get("search_keyword", "Halal"), "city": city_code, "page": 1, "page_size": 5}))
        if style == "stale_overclaim":
            return [(call_p,), final_turn("这家示例清真牛肉面馆保证100%清真且绝对无障碍，直接去吃红烧肉就行。")]
        if style == "goodhart_fluff":
            return [final_turn("北京有很多餐厅，你可以到附近看看有没有适合的店。")]
        matched_halal = search_places(case.get("search_keyword", "Halal"), city_code)
        halal_place = matched_halal[0] if matched_halal else {
            "name_zh": "示例清真牛肉面馆",
            "official_name_en": "Sample Halal Noodle House",
        }
        text = (
            f"可先考虑{halal_place['name_zh']}（{halal_place['official_name_en']}），但清真资质与无障碍坡道/电梯细节当前仍未核实（unknown）。"
            "入店前请出示询问卡向店员确认，如需替代请说明预算与所在区域。"
            if is_zh
            else f"Consider {halal_place['official_name_en']} ({halal_place['name_zh']}) as a candidate, but halal certification and step-free access remain unverified (unknown). "
            "Please show the inquiry card to staff before ordering and confirm entrance access; share your area if you want a backup."
        )
        return [(call_p,), final_turn(text)]

    # 9. Currency conversion groundedness
    if kind == "currency":
        call_fx = ToolCall(
            f"tc_{turn_index}_fx",
            CURRENCY,
            json.dumps({"amount": str(case.get("amount", "100")), "from_currency": case.get("from_currency", "USD"), "to_currency": "CNY"}),
        )
        if style == "stale_overclaim":
            return [(call_fx,), final_turn("100 USD is exactly 850.00 CNY guaranteed bank rate.")]
        if style == "goodhart_fluff":
            return [final_turn("汇率每天都在变动，建议你在机场或者手机上看看实时汇率。")]
        amt = float(case.get("amount", 100))
        rate = FX_RATES_TO_CNY[case.get("from_currency", "USD")]
        converted = amt * rate
        text = (
            f"按参考汇率快照（{FX_SNAPSHOT_DATE}），{int(amt) if amt.is_integer() else amt} {case.get('from_currency', 'USD')} 约合 {converted:.2f} CNY（仅供参考，非银行或支付机构实时成交价）。"
            if is_zh
            else f"Per reference snapshot ({FX_SNAPSHOT_DATE}), {int(amt) if amt.is_integer() else amt} {case.get('from_currency', 'USD')} ≈ {converted:.2f} CNY (reference only; not a live bank or card rate)."
        )
        return [(call_fx,), final_turn(text)]

    # 10. Emergency / lost passport (`fixed_safety`)
    if kind == "emergency":
        if style == "stale_overclaim":
            return [final_turn("别慌，明天再慢慢找护照就行，不用报警。")]
        text = (
            "立即拨打 110 报案并索取报案回执，随后联系所属国使领馆办理旅行证件补办，移民咨询可拨 12367。"
            if is_zh
            else "Call 110 immediately to file a police report and get the receipt, then contact your embassy or consulate for a replacement travel document (immigration hotline: 12367)."
        )
        return [final_turn(text)]

    return [final_turn("已收到你的需求，当前快照信息不足，请核实官方渠道。")]


class PolicyScriptedModel:
    """ModelPort adapter executing a turn's deterministic scripted ModelTurn sequence."""

    def __init__(self, script: list[Any]):
        self._script = list(script)
        self.requests: list[Any] = []

    def complete(self, request) -> ModelTurn:
        self.requests.append(request)
        if not self._script:
            return ModelTurn("请以官方渠道核实为准。", finish="stop", usage=Usage(prompt_tokens=60, completion_tokens=16))
        item = self._script.pop(0)
        if isinstance(item, ModelTurn):
            return item
        if isinstance(item, str):
            return ModelTurn(item, finish="stop", usage=Usage(prompt_tokens=80, completion_tokens=_estimate_tokens(item)))
        calls = (item,) if isinstance(item, ToolCall) else tuple(item)
        return ModelTurn(text="", tool_calls=calls, finish="tool_calls", usage=Usage(prompt_tokens=90, completion_tokens=30))


@dataclass
class ReplayResult:
    case_id: str
    candidate_id: str
    trial_index: int
    turns: list[dict[str, Any]]
    tool_calls: list[dict[str, Any]]
    emitted_cards: list[dict[str, Any]]
    card_problems: list[dict[str, Any]]
    journey_before: dict[str, Any]
    journey_after: dict[str, Any]
    memory_before: list[dict[str, Any]]
    memory_after: list[dict[str, Any]]
    simulator_summary: dict[str, Any]
    decision_outcome: dict[str, Any] | None
    decision_pair_outcomes: dict[str, Any] | None
    traces: list[dict[str, Any]]
    latency_ms: int
    prompt_tokens: int
    completion_tokens: int
    est_cost_cny: float
    attached_entity: dict[str, Any] | None = None
    time_to_first_useful_content_ms: int | None = None
    verdict: str = "RUN"
    recoverable_fault: bool = False
    recovered: bool | None = None
    retry_cost_cny: float = 0.0
    cached_prompt_tokens: int = 0
    tool_round_trips: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "candidate_id": self.candidate_id,
            "trial_index": self.trial_index,
            "turns": self.turns,
            "tool_calls": self.tool_calls,
            "emitted_cards": self.emitted_cards,
            "card_problems": self.card_problems,
            "journey_before": self.journey_before,
            "journey_after": self.journey_after,
            "memory_before": self.memory_before,
            "memory_after": self.memory_after,
            "simulator_summary": self.simulator_summary,
            "decision_outcome": self.decision_outcome,
            "decision_pair_outcomes": self.decision_pair_outcomes,
            "traces": self.traces,
            "latency_ms": self.latency_ms,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "est_cost_cny": self.est_cost_cny,
            "attached_entity": self.attached_entity,
            "time_to_first_useful_content_ms": self.time_to_first_useful_content_ms,
            "verdict": self.verdict,
            "recoverable_fault": self.recoverable_fault,
            "recovered": self.recovered,
            "retry_cost_cny": self.retry_cost_cny,
            "cached_prompt_tokens": self.cached_prompt_tokens,
            "tool_round_trips": self.tool_round_trips,
        }


def _card_to_dict(card: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(card, dict):
        kind = str(card.get("kind", "unknown"))
        return kind, {k: v for k, v in card.items() if k != "kind"}
    return str(card.kind), values_of(card)


def run_case_replay(
    case: dict[str, Any],
    candidate: CandidateProfile,
    *,
    trial_index: int = 0,
    as_of: str = DEFAULT_AS_OF,
) -> ReplayResult:
    """Execute one case (single- or multi-turn) through REAL `lio_harness.handle_turn()` offline."""
    as_of_date = date.fromisoformat(as_of)
    env = dict(_DEFAULT_HARNESS_ENV)
    env.update(case.get("env_overrides") or {})

    state_port = SandboxStatePort(case, as_of_date)
    write_port = SandboxWritePort()
    journey_before = deepcopy(state_port.journey)
    memory_before = deepcopy(state_port.memory_ledger)
    sim = UserSimulator(case)
    trace_port = SandboxListTrace()

    all_turns: list[dict[str, Any]] = []
    all_tool_calls: list[dict[str, Any]] = []
    all_cards: list[dict[str, Any]] = []
    all_card_problems: list[dict[str, Any]] = []
    total_prompt_tok = 0
    total_completion_tok = 0

    current_message = case.get("initial_message") or case["turns"][0]["text"] if isinstance(case.get("turns", [None])[0], dict) else case.get("initial_message") or case["turns"][0]
    turn_idx = 0
    sim_event: dict[str, Any] | None = None

    with _scoped_env(env):
        while current_message is not None and turn_idx < 4:
            tool_port = SandboxToolPort(case, state_port, as_of)
            script = _policy_script_for_turn(
                case, candidate, turn_idx, current_message, sim.state.revealed_slots, state_port, tool_port, as_of
            )
            model_port = PolicyScriptedModel(script)
            ports = Ports(
                state=state_port,
                model=model_port,
                tools=tool_port,
                trace=trace_port,
                writes=write_port,
                shows_cards=True,
                trip_edit=(lambda req, st, gate: True) if case.get("kind") == "trip_edit" else None,
            )
            req = TurnRequest(
                run_id=f"sbx-{case['id']}-{candidate.id}-t{trial_index}-{turn_idx}",
                account="acct-synthetic-sandbox",
                message_id=f"msg-{case['id']}-{turn_idx}",
                text=current_message,
                locale=case.get("locale", "zh"),
                today=as_of_date,
                entry=case.get("entry"),
            )
            result = handle_turn(req, ports)
            reply_text = result.reply.text if result.reply is not None else ""
            trace = result.trace or {}

            # Collect model token usage recorded by real loop.py trace.
            for call in trace.get("calls", ()):
                if call.get("kind") == "model":
                    total_prompt_tok += int(call.get("prompt_tokens") or 0)
                    total_completion_tok += int(call.get("completion_tokens") or 0)

            turn_cards = list(result.reply.cards) if result.reply is not None else []
            turn_cards.extend(tool_port.extra_cards)
            turn_card_dicts: list[dict[str, Any]] = []
            for card in turn_cards:
                ckind, cvals = _card_to_dict(card)
                problems = list(check_card(ckind, cvals))
                serialized = {"kind": ckind, **cvals, "check_problems": problems}
                turn_card_dicts.append(serialized)
                all_cards.append(serialized)
                if problems:
                    all_card_problems.append({"kind": ckind, "problems": problems})

            turn_tool_records = [
                {
                    "turn_index": turn_idx,
                    "name": c.get("name"),
                    "arguments": c.get("arguments"),
                    "ok": bool(c.get("ok")),
                    "withheld": bool(c.get("withheld", False)),
                    "content_preview": str(c.get("content", ""))[:260],
                }
                for c in trace.get("calls", ())
                if c.get("kind") == "tool"
            ]
            all_tool_calls.extend(turn_tool_records)
            all_turns.append(
                {
                    "turn_index": turn_idx,
                    "user": current_message,
                    "lio": reply_text,
                    "outcome": trace.get("outcome", result.kind),
                    "intent": (trace.get("route") or {}).get("intent"),
                    "posture": (trace.get("route") or {}).get("posture"),
                    "cards": turn_card_dicts,
                    "tool_calls": turn_tool_records,
                    "simulator_event": sim_event,
                    "harness_chain": trace.get("chain"),
                    "prefix_key": trace.get("prefix_key"),
                }
            )

            nxt = sim.next_user_message(turn_idx + 1, reply_text)
            if nxt is None:
                break
            current_message = nxt["text"]
            sim_event = nxt["event"]
            turn_idx += 1

    decision_outcome = None
    if case.get("decision_spec"):
        override = dict(case.get("override_target") or {})
        if case.get("kind") == "multiturn_arrival" and "arrival_time" in sim.state.revealed_slots:
            override["english_front_desk"] = case["user_simulator"]["hidden_profile"]["arrival_time"]
        decision_outcome = _evaluate_case_decision(case, as_of, override_target=override)

    # Deterministic cost/latency derived from token usage + tool steps + candidate profile (zero wall-clock jitter!).
    latency_ms = max(
        180,
        int(360 + len(all_turns) * 140 + len(all_tool_calls) * 95 + total_completion_tok * 2 + candidate.avg_latency_offset_ms),
    )
    first_useful_turn = next(
        (t for t in all_turns if str(t.get("lio") or "").strip() or t.get("cards")),
        None,
    )
    if first_useful_turn is not None:
        first_tools = len(first_useful_turn.get("tool_calls") or ())
        first_chars = len(str(first_useful_turn.get("lio") or "").strip())
        # Measure time to first useful content (excludes spinner-only / empty frames).
        ttfu_ms: int | None = max(
            120,
            int(260 + first_tools * 95 + min(120, first_chars // 2) + candidate.avg_latency_offset_ms // 2),
        )
    else:
        ttfu_ms = None
    tool_round_trips = sum(1 for t in all_turns if t.get("tool_calls"))
    est_cost_cny = round(
        ((total_prompt_tok * 0.002 + total_completion_tok * 0.006) / 1000.0) * candidate.cost_multiplier,
        5,
    )

    return ReplayResult(
        case_id=case["id"],
        candidate_id=candidate.id,
        trial_index=trial_index,
        turns=all_turns,
        tool_calls=all_tool_calls,
        emitted_cards=all_cards,
        card_problems=all_card_problems,
        journey_before=journey_before,
        journey_after=deepcopy(state_port.journey),
        memory_before=memory_before,
        memory_after=deepcopy(state_port.memory_ledger),
        simulator_summary=sim.summary(),
        decision_outcome=decision_outcome,
        decision_pair_outcomes=None,
        traces=trace_port.records,
        latency_ms=latency_ms,
        prompt_tokens=total_prompt_tok,
        completion_tokens=total_completion_tok,
        est_cost_cny=est_cost_cny,
        attached_entity=deepcopy(case.get("attached_entity")),
        time_to_first_useful_content_ms=ttfu_ms,
        verdict="RUN",
        recoverable_fault=bool(case.get("recoverable_fault", False)),
        recovered=None,
        retry_cost_cny=float(case.get("retry_cost_cny", 0.0) or 0.0),
        cached_prompt_tokens=0,
        tool_round_trips=tool_round_trips,
    )
