"""Fixed tool replay cassette (`httpx.MockTransport`) & real-model HTTP adapter for GEPA (#3586).

Enforces the P0 GEPA real-model redline:
- Deterministic tool responses served strictly via `httpx.MockTransport` (zero network, fail-closed on miss).
- Real LLM HTTP adapter tracks input tokens, cached input tokens, cache hit rate, and tool round trips.
- Supports offline CI verification of the full `httpx.Client` wire path via injectable `httpx.MockTransport`.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date
import json
from pathlib import Path
import sys
from typing import Any

import httpx

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = str(_REPO_ROOT / "backend")
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from cj_api.lio_harness import Ports, TurnRequest, handle_turn  # noqa: E402
from cj_api.lio_harness.cards import check as check_card  # noqa: E402
from cj_api.lio_harness.data import ModelTurn, ToolCall, ToolResult, Usage  # noqa: E402
from cj_api.lio_harness.tools import F3_TOOLS, OPTIONAL_TOOLS, TOOLS, TRANSIT_TOOLS  # noqa: E402

from tooling.liolab_sandbox.sandbox import (  # noqa: E402
    DEFAULT_AS_OF,
    SandboxListTrace,
    SandboxStatePort,
    SandboxWritePort,
    _DEFAULT_HARNESS_ENV,
    _EDIT_TRIP_DEF,
    _card_to_dict,
    _evaluate_case_decision,
    _scoped_env,
    ReplayResult,
)
from tooling.liolab_sandbox.schema import CandidateProfile  # noqa: E402
from tooling.liolab_sandbox.simulator import UserSimulator  # noqa: E402

from .contracts import canonical, digest

EXECUTION_MODE_STUB = "stub_only"
EXECUTION_MODE_REAL_MOCK_TRANSPORT = "real_model_mock_transport"
CASSETTE_VERSION = "g2c-tool-cassette.1"


_CANONICAL_CITY_ALIASES: dict[str, str] = {
    "北京": "beijing", "北京市": "beijing", "peking": "beijing",
    "上海": "shanghai", "上海市": "shanghai",
    "西安": "xi'an", "西安市": "xi'an", "xian": "xi'an",
    "成都": "chengdu", "成都市": "chengdu",
    "广州": "guangzhou", "广州市": "guangzhou",
    "深圳": "shenzhen", "深圳市": "shenzhen",
    "杭州": "hangzhou", "杭州市": "hangzhou",
    "苏州": "suzhou", "苏州市": "suzhou",
}
_PAGINATION_DEFAULT_VALUES: dict[str, tuple[Any, ...]] = {
    "page": (1, "1"),
    "offset": (0, "0"),
    "page_size": (5, 10, 20),
    "limit": (5, 10, 20),
}


def canonicalize_tool_args(tool_name: str, arguments: Any) -> dict[str, Any]:
    """Deterministic argument canonicalizer (NO fuzzy matching): trims whitespace, strips None and
    canonical pagination defaults only (never collides non-default page=2 with page=1), and normalizes
    known canonical city aliases so real LLM calls hit exact recorded cassettes (P2-4 fix)."""
    del tool_name
    if isinstance(arguments, str):
        try:
            parsed = json.loads(arguments) if arguments.strip() else {}
        except ValueError:
            return {"_raw": arguments.strip()}
    elif isinstance(arguments, dict):
        parsed = arguments
    else:
        return {}
    if not isinstance(parsed, dict):
        return {"_value": parsed}
    out: dict[str, Any] = {}
    for k, v in sorted(parsed.items()):
        if v is None:
            continue
        if k in _PAGINATION_DEFAULT_VALUES and not isinstance(v, bool) and v in _PAGINATION_DEFAULT_VALUES[k]:
            continue
        if isinstance(v, str):
            cleaned = " ".join(v.split()).strip()
            if k == "city":
                low = cleaned.casefold()
                cleaned = _CANONICAL_CITY_ALIASES.get(low, low)
            out[k] = cleaned
        else:
            out[k] = v
    return out


def _cassette_key(tool_name: str, arguments: Any) -> str:
    parsed = canonicalize_tool_args(tool_name, arguments)
    return digest({"tool": str(tool_name), "args": parsed})


@dataclass
class ToolCassette:
    """Immutable-snapshot replay table served exclusively through `httpx.MockTransport`."""

    entries: dict[str, dict[str, Any]] = field(default_factory=dict)
    hits: int = 0
    misses: int = 0
    missed_calls: list[dict[str, Any]] = field(default_factory=list)
    version: str = CASSETTE_VERSION

    def record(
        self,
        tool_name: str,
        arguments: dict[str, Any] | str,
        body: dict[str, Any],
        *,
        status_code: int = 200,
    ) -> str:
        key = _cassette_key(tool_name, arguments)
        self.entries[key] = {
            "tool": str(tool_name),
            "status_code": int(status_code),
            "body": deepcopy(body),
        }
        return key

    def lookup(self, tool_name: str, arguments: dict[str, Any] | str) -> dict[str, Any] | None:
        key = _cassette_key(tool_name, arguments)
        hit = self.entries.get(key)
        if hit is not None:
            self.hits += 1
            return deepcopy(hit)
        self.misses += 1
        self.missed_calls.append({"tool": str(tool_name), "key": key[:16]})
        return None

    def snapshot_sha256(self) -> str:
        return digest({"version": self.version, "entries": self.entries})

    def stats(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "entry_count": len(self.entries),
            "hits": self.hits,
            "misses": self.misses,
            "missed_calls": list(self.missed_calls),
            "cassette_sha256": self.snapshot_sha256(),
        }


def build_mock_tool_transport(cassette: ToolCassette) -> httpx.MockTransport:
    """Create a fail-closed `httpx.MockTransport` serving ONLY recorded cassette entries."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method != "POST" or not request.url.path.startswith("/tool/"):
            return httpx.Response(404, json={"error": "invalid_cassette_route", "path": request.url.path})
        tool_name = request.url.path.removeprefix("/tool/")
        try:
            body = json.loads(request.content.decode("utf-8")) if request.content else {}
        except ValueError:
            return httpx.Response(400, json={"error": "invalid_tool_request_json"})
        args = body.get("arguments", {}) if isinstance(body, dict) else {}
        entry = cassette.lookup(tool_name, args)
        if entry is None:
            return httpx.Response(
                404,
                json={"error": "cassette_miss", "tool": tool_name, "ok": False},
            )
        return httpx.Response(int(entry["status_code"]), json=entry["body"])

    return httpx.MockTransport(handler)


class CassetteToolPort:
    """ToolPort backed strictly by `httpx.Client(transport=build_mock_tool_transport(cassette))`."""

    def __init__(self, cassette: ToolCassette):
        self.cassette = cassette
        self._transport = build_mock_tool_transport(cassette)
        self._client = httpx.Client(base_url="https://cassette.liolab.invalid", transport=self._transport)
        self.calls: list[dict[str, Any]] = []
        self.extra_cards: list[Any] = []
        self._defs = tuple(TOOLS + OPTIONAL_TOOLS + F3_TOOLS + TRANSIT_TOOLS + (_EDIT_TRIP_DEF,))

    def definitions(self) -> tuple:
        return self._defs

    def query(self, call: ToolCall):
        try:
            parsed = json.loads(call.arguments or "{}")
            return call.name, canonical(parsed)
        except ValueError:
            return call.name, call.arguments

    def call(self, call: ToolCall, request: TurnRequest, state) -> ToolResult:
        del request, state
        try:
            args = json.loads(call.arguments or "{}")
        except ValueError:
            return ToolResult("Invalid JSON arguments", ok=False)
        resp = self._client.post(f"/tool/{call.name}", json={"arguments": args})
        data = resp.json()
        ok = resp.status_code == 200 and bool(data.get("ok", True))
        content = data.get("content", data)
        content_text = content if isinstance(content, str) else canonical(content)
        self.calls.append({"name": call.name, "arguments": args, "ok": ok, "status_code": resp.status_code})
        return ToolResult(content_text, ok=ok)

    def close(self) -> None:
        self._client.close()


class RealModelHttpAdapter:
    """Real LLM HTTP client adapter (OpenAI-compatible wire schema) with token/cache telemetry.

    In live runs pass `base_url` + `api_key` (uses standard HTTPS). In offline verification pass
    an `httpx.MockTransport` via `transport=...` so the full `httpx.Client` path runs with zero network.
    """

    def __init__(
        self,
        *,
        model: str,
        base_url: str = "https://model.liolab.invalid/v1",
        api_key: str = "offline-mock-key",
        transport: httpx.BaseTransport | None = None,
        timeout: float = 30.0,
        preserve_static_system_prefix: bool = False,
    ):
        if not model or not str(model).strip():
            raise ValueError("RealModelHttpAdapter requires a non-empty model identifier")
        self.model = str(model).strip()
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.preserve_static_system_prefix = bool(preserve_static_system_prefix)
        self._client = httpx.Client(
            base_url=self.base_url,
            transport=transport,
            timeout=timeout,
            headers={"authorization": f"Bearer {self._api_key}"},
        )
        self.input_tokens = 0
        self.cached_input_tokens = 0
        self.output_tokens = 0
        self.requests_sent = 0
        self.active_candidate_slots: dict[str, str] = {}

    def set_candidate_slots(self, slots: dict[str, str]) -> None:
        self.active_candidate_slots = dict(slots)

    def complete(self, request) -> ModelTurn:
        raw_messages = [dict(m) if isinstance(m, dict) else m for m in (getattr(request, "messages", ()) or ())]
        raw_system = str(getattr(request, "system", "") or "").strip()
        raw_tools = [deepcopy(t) for t in (getattr(request, "tools", ()) or ())]
        system_text = raw_system
        if self.active_candidate_slots:
            if self.preserve_static_system_prefix:
                # Keep §1 system prompt strictly static (protect KV-cache prefix):
                # bind tool_descriptions to tool schemas and append dynamic slot guidance to the last user message
                # (NEVER appending a user message after a `tool` role message during multi-step tool loops).
                tool_desc_override = str(self.active_candidate_slots.get("tool_descriptions") or "").strip()
                if tool_desc_override and raw_tools:
                    for tool_def in raw_tools:
                        fn = tool_def.get("function") if isinstance(tool_def, dict) else None
                        if isinstance(fn, dict) and isinstance(fn.get("description"), str):
                            fn["description"] = fn["description"].rstrip() + " " + tool_desc_override
                dynamic_slots = {
                    k: str(v).strip() for k, v in sorted(self.active_candidate_slots.items())
                    if k != "tool_descriptions" and v is not None and str(v).strip()
                }
                if dynamic_slots:
                    slot_note = "[Dynamic slot guidance]\n" + "\n".join(f"{k}: {v}" for k, v in dynamic_slots.items())
                    last_user_idx = next(
                        (
                            idx for idx in range(len(raw_messages) - 1, -1, -1)
                            if isinstance(raw_messages[idx], dict)
                            and raw_messages[idx].get("role") == "user"
                            and isinstance(raw_messages[idx].get("content"), str)
                        ),
                        None,
                    )
                    if last_user_idx is not None:
                        raw_messages[last_user_idx] = {
                            **raw_messages[last_user_idx],
                            "content": raw_messages[last_user_idx]["content"] + "\n\n" + slot_note,
                        }
                    else:
                        raw_messages.append({"role": "user", "content": slot_note})
            else:
                slot_block = "\n".join(f"{k}: {v}" for k, v in sorted(self.active_candidate_slots.items()))
                system_text = (f"{raw_system}\n\n[EVOLVED_SLOTS]\n{slot_block}" if raw_system else f"[EVOLVED_SLOTS]\n{slot_block}")
        messages = (
            [{"role": "system", "content": system_text}, *raw_messages]
            if system_text
            else raw_messages
        )
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
        }
        allow_tools = bool(getattr(request, "allow_tools", True))
        if raw_tools:
            payload["tools"] = raw_tools
            payload["tool_choice"] = "auto" if allow_tools else "none"
        raw_effort = str(getattr(request, "effort", "") or "").strip().lower()
        if raw_effort in ("low", "medium", "high", "max"):
            payload["reasoning_effort"] = "high" if raw_effort == "max" else raw_effort
        resp = self._client.post("/chat/completions", json=payload)
        resp.raise_for_status()
        self.requests_sent += 1
        data = resp.json()
        choice = (data.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        usage_raw = data.get("usage") or {}
        prompt_tok = max(0, int(usage_raw.get("prompt_tokens") or 0))
        raw_cached = int((usage_raw.get("prompt_tokens_details") or {}).get("cached_tokens") or usage_raw.get("cached_tokens") or 0)
        cached_tok = max(0, min(prompt_tok, raw_cached))
        comp_tok = max(0, int(usage_raw.get("completion_tokens") or 0))
        self.input_tokens += prompt_tok
        self.cached_input_tokens += cached_tok
        self.output_tokens += comp_tok

        raw_tool_calls = msg.get("tool_calls") or []
        tool_calls = tuple(
            ToolCall(
                id=str(tc.get("id") or f"tc_{idx}"),
                name=str((tc.get("function") or {}).get("name") or tc.get("name") or ""),
                arguments=(
                    (tc.get("function") or {}).get("arguments")
                    if isinstance((tc.get("function") or {}).get("arguments"), str)
                    else canonical((tc.get("function") or {}).get("arguments") or {})
                ),
            )
            for idx, tc in enumerate(raw_tool_calls)
        )
        finish = "tool_calls" if tool_calls else str(choice.get("finish_reason") or "stop")
        return ModelTurn(
            text=str(msg.get("content") or ""),
            tool_calls=tool_calls,
            finish=finish,
            usage=Usage(prompt_tokens=prompt_tok, completion_tokens=comp_tok),
        )

    def reset_stats(self) -> None:
        self.input_tokens = 0
        self.cached_input_tokens = 0
        self.output_tokens = 0
        self.requests_sent = 0

    def stats(self) -> dict[str, Any]:
        hit_rate = round(self.cached_input_tokens / self.input_tokens, 4) if self.input_tokens > 0 else 0.0
        return {
            "model": self.model,
            "requests_sent": self.requests_sent,
            "input_tokens": self.input_tokens,
            "cached_input_tokens": self.cached_input_tokens,
            "output_tokens": self.output_tokens,
            "cache_hit_rate": hit_rate,
        }

    def close(self) -> None:
        self._client.close()


def run_real_model_cassette_replay(
    case: dict[str, Any],
    candidate: CandidateProfile,
    *,
    model_adapter: RealModelHttpAdapter,
    tool_cassette: ToolCassette,
    trial_index: int = 0,
    as_of: str = DEFAULT_AS_OF,
) -> ReplayResult:
    """Execute one case through REAL `lio_harness.handle_turn()` using RealModelHttpAdapter + httpx.MockTransport cassette."""
    as_of_date = date.fromisoformat(as_of)
    env = dict(_DEFAULT_HARNESS_ENV)
    env.update(case.get("env_overrides") or {})

    state_port = SandboxStatePort(case, as_of_date)
    write_port = SandboxWritePort()
    journey_before = deepcopy(state_port.journey)
    memory_before = deepcopy(state_port.memory_ledger)
    sim = UserSimulator(case)
    trace_port = SandboxListTrace()

    model_adapter.set_candidate_slots(candidate.slots)
    start_in_tok = model_adapter.input_tokens
    start_cached_tok = model_adapter.cached_input_tokens
    start_out_tok = model_adapter.output_tokens

    all_turns: list[dict[str, Any]] = []
    all_tool_calls: list[dict[str, Any]] = []
    all_cards: list[dict[str, Any]] = []
    all_card_problems: list[dict[str, Any]] = []

    raw_first = case.get("turns", [None])[0]
    current_message = (
        case.get("initial_message") or raw_first["text"]
        if isinstance(raw_first, dict)
        else case.get("initial_message") or raw_first
    )
    turn_idx = 0
    sim_event: dict[str, Any] | None = None

    with _scoped_env(env):
        while current_message is not None and turn_idx < 4:
            tool_port = CassetteToolPort(tool_cassette)
            try:
                ports = Ports(
                    state=state_port,
                    model=model_adapter,
                    tools=tool_port,
                    trace=trace_port,
                    writes=write_port,
                    shows_cards=True,
                    trip_edit=(lambda req, st, gate: True) if case.get("kind") == "trip_edit" else None,
                )
                req = TurnRequest(
                    run_id=f"real-{case['id']}-{candidate.id}-t{trial_index}-{turn_idx}",
                    account="acct-synthetic-sandbox",
                    message_id=f"msg-{case['id']}-{turn_idx}",
                    text=current_message,
                    locale=case.get("locale", "zh"),
                    today=as_of_date,
                    entry=case.get("entry"),
                )
                result = handle_turn(req, ports)
            finally:
                tool_port.close()

            reply_text = result.reply.text if result.reply is not None else ""
            trace = result.trace or {}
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

    prompt_tok = max(0, model_adapter.input_tokens - start_in_tok)
    cached_tok = max(0, min(prompt_tok, model_adapter.cached_input_tokens - start_cached_tok))
    comp_tok = max(0, model_adapter.output_tokens - start_out_tok)
    tool_round_trips = sum(1 for t in all_turns if t.get("tool_calls"))
    first_useful = next((t for t in all_turns if str(t.get("lio") or "").strip() or t.get("cards")), None)
    ttfu_ms = (
        max(120, 260 + len(first_useful.get("tool_calls") or ()) * 95 + min(120, len(str(first_useful.get("lio") or "")) // 2))
        if first_useful is not None
        else None
    )
    latency_ms = max(180, 360 + len(all_turns) * 140 + len(all_tool_calls) * 95 + comp_tok * 2)
    est_cost_cny = round((max(0, prompt_tok - cached_tok) * 0.002 + cached_tok * 0.0005 + comp_tok * 0.006) / 1000.0, 5)

    decision_outcome = _evaluate_case_decision(case, as_of) if case.get("decision_spec") else None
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
        prompt_tokens=prompt_tok,
        completion_tokens=comp_tok,
        est_cost_cny=est_cost_cny,
        attached_entity=deepcopy(case.get("attached_entity")),
        time_to_first_useful_content_ms=ttfu_ms,
        verdict="RUN",
        recoverable_fault=bool(case.get("recoverable_fault", False)),
        recovered=None,
        retry_cost_cny=0.0,
        cached_prompt_tokens=cached_tok,
        tool_round_trips=tool_round_trips,
    )
