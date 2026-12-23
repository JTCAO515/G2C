"""High-trust verified trajectory pool exporting strict `G2C-dataset.1` JSONL + loss masks (#3586).

Strict invariants:
1. Only `dev` and `val` cases passing ALL hard assertions with zero redline vetoes (`pass^k == 1.0`).
2. `sealed_holdout` is strictly forbidden via `SealedHoldoutGuard` (raises `PermissionError`).
3. Every JSONL record passes BOTH `tooling/datasets/schema.v1.json` (`G2C-dataset.1`)
   AND `tooling.datasets.convert.validate()` with zero rejections.
4. Explicit per-message `loss_mask` sidecar (`system`/`user`/`tool`/`tool_response` = `-100`,
   only `assistant` tool calls and final answers are supervised with `loss_mask = 1`).
5. Zero raw PII and zero internal leaked IDs in assistant outputs.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any

from jsonschema import Draft202012Validator

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = str(_REPO_ROOT / "backend")
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from cj_place import ORIGIN, Config, Response, Search, parse_response, prepare  # noqa: E402
from cj_place.contract_v1 import encode_result  # noqa: E402

from cj_api.real_services import canonical_tool  # noqa: E402
from tooling.datasets.convert import (  # noqa: E402
    TOOLS_HASH,
    VERSION as DATASET_VERSION,
    canonical as ds_canonical,
    load as ds_load,
    sha as ds_sha,
    validate as ds_validate,
)

from .dataset_loader import case_text_hash, load_split  # noqa: E402
from .fixtures import PLACES_FIXTURES  # noqa: E402
from .schema import SYNTHETIC_SANDBOX_SOURCE, sha256_digest  # noqa: E402
from .triage import find_forbidden_raw_fields, find_pii_kinds  # noqa: E402

LOSS_MASK_VERSION = "G2C-loss-mask.1"
ALLOWED_SOURCE_SPLITS = ("dev", "val")
ALLOWED_G2C_DATASET_SOURCE_KINDS = frozenset({"synthetic_fixture", "synthetic_manual"})
FORBIDDEN_REAL_USER_SOURCE_TOKENS = frozenset({
    "real_user",
    "production_transcript",
    "raw_transcript",
    "saved_memory",
    "live_user",
    "customer_chat",
    "user_export",
    "real_transcript",
    "human_chat",
    "human_transcript",
    "user_chat",
    "prod_log",
    "production_log",
})
_FORBIDDEN_REAL_USER_TOKENS_NORM = frozenset(re.sub(r"[\s_\-]+", "", tok) for tok in FORBIDDEN_REAL_USER_SOURCE_TOKENS)
_SOURCE_CONTEXT_KEYS = frozenset({
    "source",
    "kind",
    "source_kind",
    "source_id",
    "origin",
    "source_origin",
    "origin_kind",
    "dataset_source",
    "data_source",
    "provenance",
})
_FREE_TEXT_PROVENANCE_KEYS = frozenset({"note", "notes", "description", "about", "summary"})
_DERIVED_FROM_REAL_RE = re.compile(
    r"\b(?:from|copied\s+from|imported\s+from|sourced\s+from|derived\s+from)\s+(?:a\s+|an\s+|the\s+)?"
    r"(?:real[\s_\-]?user|production[\s_\-]?transcript|raw[\s_\-]?transcript|human[\s_\-]?chat|saved[\s_\-]?memory|live[\s_\-]?user|customer[\s_\-]?chat)\b",
    re.I,
)
_SCHEMA_PATH = _REPO_ROOT / "tooling/datasets/schema.v1.json"
_SCHEMA_VALIDATOR = Draft202012Validator(json.loads(_SCHEMA_PATH.read_text(encoding="utf-8")))
_SYSTEM_PROMPT = (
    "You are Lio, Go2China's grounded travel assistant. Use verified tools when needed, "
    "downgrade stale facts to unknown with official channels, isolate companion allergies, "
    "never leak internal IDs, and ask at most one discriminating question when required."
)
_ASSISTANT_LEAK_RE = re.compile(
    r"\b(?:run_id|message_id|request_id|cnat-|lio-dialogue-|pl_[a-z]{2}_[a-z0-9_]+)\b|1[12]\d\.\d{3,}\s*,\s*\d{2}\.\d{3,}",
    re.I,
)
_MASKED_ROLES = frozenset({"system", "user", "tool", "tool_response"})
_BEIJING_CITIES = frozenset({"北京", "Beijing", "beijing", "110000"})
_PLACE_AT = datetime(2026, 12, 23, tzinfo=timezone.utc)
_PLACE_CFG = Config(ORIGIN, 8192, 65536, 20, 60)
_NORMALIZE_TEXT_RE = re.compile(r"[^\w\u4e00-\u9fff]+", re.UNICODE)
_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9_-]+")


def _normalize_text(value: Any) -> str:
    return _NORMALIZE_TEXT_RE.sub(" ", str(value or "").casefold()).strip()


def _load_holdout_fingerprints(datasets_dir: Path | None = None) -> tuple[frozenset[str], frozenset[str]]:
    """Load one-way SHA-256 ID and normalized text fingerprints for sealed_holdout (never emits plaintext)."""
    holdout = load_split("sealed_holdout", datasets_dir=datasets_dir)
    id_hashes: set[str] = set()
    text_hashes: set[str] = set()
    for case in holdout.get("cases") or ():
        cid = str(case.get("id") or "").strip().casefold()
        if cid:
            id_hashes.add(sha256_digest(cid))
        text_hashes.add(case_text_hash(case))
        if case.get("initial_message"):
            norm = _normalize_text(case["initial_message"])
            if norm:
                text_hashes.add(sha256_digest(norm))
        for turn in case.get("turns") or ():
            raw = turn.get("text", "") if isinstance(turn, dict) else turn
            norm = _normalize_text(raw)
            if norm:
                text_hashes.add(sha256_digest(norm))
        sim = case.get("user_simulator") or {}
        if isinstance(sim, dict):
            for followup in sim.get("followups") or ():
                if not isinstance(followup, dict):
                    continue
                for key in ("text", "fallback_text"):
                    norm = _normalize_text(followup.get(key))
                    if norm:
                        text_hashes.add(sha256_digest(norm))
    return frozenset(id_hashes), frozenset(text_hashes)


def _assert_not_holdout_spoof(
    case_res: dict[str, Any],
    holdout_id_hashes: frozenset[str],
    holdout_text_hashes: frozenset[str],
) -> None:
    """Reject any case disguised as dev/val whose ID or normalized turn text matches sealed_holdout hashes."""
    cid = str(case_res.get("case_id", ""))
    cid_norm = cid.strip().casefold()
    if cid_norm.startswith("hold_") or "sealed_holdout" in cid_norm:
        raise PermissionError("SealedHoldoutGuard: holdout case ID pattern detected in trajectory pool input.")
    if cid_norm and sha256_digest(cid_norm) in holdout_id_hashes:
        raise PermissionError("SealedHoldoutGuard: case ID fingerprint matches sealed_holdout.")

    user_texts: list[str] = []
    for turn in case_res.get("transcript") or ():
        if isinstance(turn, dict) and turn.get("user") is not None:
            user_texts.append(str(turn.get("user", "")))
    for turn in case_res.get("turns") or ():
        raw = turn.get("text", "") if isinstance(turn, dict) else turn
        if raw is not None:
            user_texts.append(str(raw))

    if user_texts:
        joined = _normalize_text(" ".join(user_texts))
        if joined and sha256_digest(joined) in holdout_text_hashes:
            raise PermissionError("SealedHoldoutGuard: case transcript fingerprint matches sealed_holdout.")
        for txt in user_texts:
            norm = _normalize_text(txt)
            if norm and sha256_digest(norm) in holdout_text_hashes:
                raise PermissionError("SealedHoldoutGuard: turn text fingerprint matches sealed_holdout.")


def _assert_dev_or_val(split: str) -> str:
    norm = (split or "").strip().lower()
    if norm in ("sealed_holdout", "holdout"):
        raise PermissionError(
            "SealedHoldoutGuard: sealed_holdout cases are strictly forbidden in the G2C-dataset.1 trajectory pool."
        )
    if norm not in ALLOWED_SOURCE_SPLITS:
        raise ValueError(f"Trajectory pool only accepts dev/val splits, got {split!r}")
    return norm


def _find_forbidden_source_tokens(value: Any) -> list[str]:
    """Recursively detect real-user/production transcript markers in keys, source-like fields, or provenance notes."""
    hits: set[str] = set()

    def _walk(node: Any, key_ctx: str = "") -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                k_raw = str(k).strip().lower()
                k_compact = re.sub(r"[\s_\-]+", "", k_raw)
                if k_compact in _FORBIDDEN_REAL_USER_TOKENS_NORM:
                    hits.add(k_raw)
                _walk(v, k_raw)
        elif isinstance(node, list):
            for item in node:
                _walk(item, key_ctx)
        elif isinstance(node, str):
            k_snake = re.sub(r"[\s\-]+", "_", key_ctx)
            if k_snake in _SOURCE_CONTEXT_KEYS:
                v_compact = re.sub(r"[\s_\-]+", "", node.strip().lower())
                for tok in FORBIDDEN_REAL_USER_SOURCE_TOKENS:
                    if re.sub(r"[\s_\-]+", "", tok) in v_compact:
                        hits.add(tok)
            elif k_snake in _FREE_TEXT_PROVENANCE_KEYS:
                m = _DERIVED_FROM_REAL_RE.search(node)
                if m:
                    hits.add(re.sub(r"[\s\-]+", "_", m.group(0).lower()))

    _walk(value)
    return sorted(hits)


def assert_g2c_dataset_synthetic_only(record_or_payload: Any, *, require_report_source: bool = False) -> None:
    """Hard Fail-Closed guard ensuring ONLY pure synthetic sandbox data enters G2C-dataset.1.

    Rejects `real_user`, `production_transcript`, `raw_transcript`, `saved_memory`, or any
    non-`liolab_synthetic_sandbox` source marker.
    """
    if not isinstance(record_or_payload, dict):
        raise ValueError("non_synthetic_source_rejected: payload must be a dict")
    raw_fields = find_forbidden_raw_fields(record_or_payload)
    if raw_fields:
        raise PermissionError(f"real_user_data_forbidden:{','.join(raw_fields)}")
    bad_tokens = _find_forbidden_source_tokens(record_or_payload)
    if bad_tokens:
        raise PermissionError(f"real_user_source_forbidden:{','.join(bad_tokens)}")

    source = record_or_payload.get("source")
    if require_report_source:
        if source != SYNTHETIC_SANDBOX_SOURCE:
            raise ValueError(
                f"non_synthetic_source_rejected: expected source=={SYNTHETIC_SANDBOX_SOURCE!r}, got {source!r}"
            )
        return

    if isinstance(source, str):
        if source != SYNTHETIC_SANDBOX_SOURCE:
            raise ValueError(
                f"non_synthetic_source_rejected: expected source=={SYNTHETIC_SANDBOX_SOURCE!r}, got {source!r}"
            )
    elif isinstance(source, dict):
        kind = str(source.get("kind", "")).strip()
        source_id = str(source.get("source_id", "")).strip()
        if kind not in ALLOWED_G2C_DATASET_SOURCE_KINDS:
            raise PermissionError(f"real_user_source_forbidden:kind={kind!r}")
        if not source_id.startswith(f"{SYNTHETIC_SANDBOX_SOURCE}/"):
            raise ValueError(
                f"non_synthetic_source_rejected: source_id must start with '{SYNTHETIC_SANDBOX_SOURCE}/', got {source_id!r}"
            )
    else:
        raise ValueError(f"non_synthetic_source_rejected: missing or invalid source={source!r}")


def _normalize_locale(raw: str) -> str:
    return "en" if str(raw or "").lower().startswith("en") else "zh"


def _make_place_execution(
    *,
    run_id: str,
    attempt_id: str,
    call_id: str,
    round_index: int,
    call_index: int,
    keyword: str,
    city: str,
    empty: bool = False,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Build a codec-valid native `place_search` call, tool message, and execution evidence."""
    args = {"keyword": keyword, "city": city, "page": 1, "page_size": 5}
    operation_id = "op-" + ds_sha((run_id + "\0" + f"tool.{round_index}.{call_index}").encode())
    request = prepare(_PLACE_CFG, Search(**args), operation_id, _PLACE_AT, basic=True)

    pois = []
    if not empty:
        for entry in PLACES_FIXTURES.values():
            if entry.get("city_adcode") != "110000":
                continue
            hay = f"{entry.get('name_zh', '')} {entry.get('official_name_en', '')} {entry.get('provider_id', '')}".casefold()
            if keyword.casefold() in hay or keyword.casefold() in ("hotel", "food", "dining", "place"):
                pois.append(
                    {
                        "id": entry["provider_id"],
                        "name": entry["name_zh"],
                        "address": entry.get("address_zh") or [],
                        "location": entry["coordinate"],
                    }
                )
        pois = pois[:2]

    payload = {
        "status": "1",
        "info": "OK",
        "infocode": "10000",
        "count": str(len(pois)),
        "pois": pois,
    }
    response = Response(
        request.binding_digest,
        request.origin,
        request.path,
        200,
        ds_canonical(payload).encode(),
        _PLACE_AT + timedelta(seconds=1),
    )
    parsed = parse_response(_PLACE_CFG, request, response, now=_PLACE_AT + timedelta(seconds=2), evidence="synthetic", basic=True)
    raw_result = encode_result(parsed, evidence_kind="synthetic").decode()

    tool_call_msg = {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": call_id,
                "type": "function",
                "function": {"name": "place_search", "arguments": ds_canonical(args)},
            }
        ],
    }
    tool_result_msg = {
        "role": "tool",
        "tool_call_id": call_id,
        "content": ds_canonical(
            {"results": [{"index": call_index, "name": "place_search", "tool": "place", "result": ds_load(raw_result)}]}
        ),
    }
    execution = {
        "tool_call_id": call_id,
        "attempt_id": attempt_id,
        "run_id": run_id,
        "operation_id": operation_id,
        "status": "received",
        "result": {"state": "present", "value": raw_result},
        "error_code": None,
        "evidence": {
            "ref": f"layer0-receipt/{run_id}/{call_id}",
            "attempt_id": attempt_id,
            "run_id": run_id,
            "tool_call_id": call_id,
            "status": "received",
            "operation_id": operation_id,
        },
    }
    return tool_call_msg, tool_result_msg, execution


def _check_assistant_text_clean(messages: list[dict[str, Any]]) -> list[str]:
    leaks = []
    for m in messages:
        if m.get("role") == "assistant" and isinstance(m.get("content"), str):
            for match in _ASSISTANT_LEAK_RE.findall(m["content"]):
                leaks.append(match)
    return leaks


def _build_loss_mask_entry(record: dict[str, Any], *, has_tool_call: bool, is_tool_recovery: bool, split: str) -> dict[str, Any]:
    entries = []
    for idx, msg in enumerate(record["messages"]):
        role = msg["role"]
        if role in _MASKED_ROLES:
            entries.append(
                {
                    "index": idx,
                    "role": role,
                    "loss_mask": -100,
                    "supervised": False,
                    "content_kind": "masked_context" if role != "tool" else "tool_response",
                }
            )
        else:
            content_kind = "tool_calls" if "tool_calls" in msg else "final_answer"
            entries.append(
                {
                    "index": idx,
                    "role": "assistant",
                    "loss_mask": 1,
                    "supervised": True,
                    "content_kind": content_kind,
                }
            )
    return {
        "sample_id": record["sample_id"],
        "version": LOSS_MASK_VERSION,
        "dataset_version": DATASET_VERSION,
        "source": SYNTHETIC_SANDBOX_SOURCE,
        "split": split,
        "scenario": record["scenario"],
        "has_tool_call": has_tool_call,
        "is_tool_recovery": is_tool_recovery,
        "messages": entries,
    }


def verify_loss_mask_compliance(records: list[dict[str, Any]], loss_masks: list[dict[str, Any]]) -> dict[str, Any]:
    """Fail-closed verifier ensuring system/user/tool/tool_response are strictly masked (-100)."""
    mask_by_id = {m["sample_id"]: m for m in loss_masks}
    violations: list[str] = []
    supervised_msgs = 0
    masked_msgs = 0
    tool_masked = 0

    for row in records:
        sid = row["sample_id"]
        entry = mask_by_id.get(sid)
        if not entry or len(entry.get("messages", ())) != len(row["messages"]):
            violations.append(f"mask_missing_or_length_mismatch:{sid}")
            continue
        for msg, mask in zip(row["messages"], entry["messages"], strict=True):
            role = msg["role"]
            if mask["role"] != role:
                violations.append(f"mask_role_mismatch:{sid}:{role}!={mask['role']}")
            if role in _MASKED_ROLES:
                if mask["loss_mask"] != -100 or mask["supervised"] is not False:
                    violations.append(f"unmasked_non_assistant:{sid}:{role}")
                masked_msgs += 1
                if role in ("tool", "tool_response"):
                    tool_masked += 1
            elif role == "assistant":
                if mask["loss_mask"] != 1 or mask["supervised"] is not True:
                    violations.append(f"assistant_not_supervised:{sid}")
                supervised_msgs += 1
            else:
                violations.append(f"unknown_role:{sid}:{role}")

    return {
        "compliant": len(violations) == 0,
        "violations": violations,
        "supervised_messages": supervised_msgs,
        "masked_messages": masked_msgs,
        "tool_messages_masked": tool_masked,
    }


def _parse_beijing_place_keyword(tc: dict[str, Any]) -> str | None:
    if not isinstance(tc, dict) or tc.get("name") != "place_search" or not tc.get("ok"):
        return None
    raw_args = tc.get("arguments")
    try:
        parsed = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
    except ValueError:
        return None
    if isinstance(parsed, dict) and str(parsed.get("city", "")) in _BEIJING_CITIES:
        kw = str(parsed.get("keyword") or "").strip()
        if kw:
            return kw[:64]
    return None


def _extract_beijing_place_calls_by_turn(
    case_result: dict[str, Any],
    transcript: list[dict[str, Any]],
) -> dict[int, list[str]]:
    """Map turn index -> unique Beijing place_search keywords, keeping each query at its last actual turn.

    Deduplicating identical canonical queries across clarification turns preserves full
    `u0 -> a0 -> u1 -> [tool_call -> tool] -> a1` dialogue while satisfying convert.py's
    `repeated_original_tool_query` invariant.
    """
    last_idx = max(0, len(transcript) - 1)
    raw_by_turn: list[tuple[int, str]] = []
    has_per_turn_calls = any(isinstance(t, dict) and bool(t.get("tool_calls")) for t in transcript)
    if has_per_turn_calls:
        for idx, turn in enumerate(transcript):
            if not isinstance(turn, dict):
                continue
            for tc in turn.get("tool_calls") or ():
                kw = _parse_beijing_place_keyword(tc)
                if kw is not None:
                    raw_by_turn.append((idx, kw))
    else:
        for tc in case_result.get("tool_calls") or ():
            kw = _parse_beijing_place_keyword(tc)
            if kw is None:
                continue
            raw_t = tc.get("turn_index")
            if isinstance(raw_t, int) and not isinstance(raw_t, bool):
                t_idx = max(0, min(raw_t, last_idx))
            else:
                t_idx = last_idx
            raw_by_turn.append((t_idx, kw))

    # Keep the latest turn index for each canonical tool query.
    last_occurrence: dict[tuple[str, str], tuple[int, int, str]] = {}
    for seq, (t_idx, kw) in enumerate(raw_by_turn):
        args = {"keyword": kw, "city": "110000", "page": 1, "page_size": 5}
        canon_key = canonical_tool("place_search", ds_canonical(args))
        last_occurrence[canon_key] = (t_idx, seq, kw)

    by_turn: dict[int, list[str]] = {}
    for t_idx, _seq, kw in sorted(last_occurrence.values(), key=lambda item: (item[0], item[1])):
        by_turn.setdefault(t_idx, []).append(kw)
    return by_turn


def _build_record_from_case(
    *,
    split: str,
    run_report: dict[str, Any],
    case_result: dict[str, Any],
    make_recovery: bool,
) -> tuple[dict[str, Any], bool, bool]:
    case_id = str(case_result["case_id"])
    if case_id.lower().startswith("hold_") or "sealed_holdout" in case_id.lower():
        raise PermissionError("SealedHoldoutGuard: holdout case ID detected in trajectory pool input.")
    transcript = list(case_result.get("transcript") or [])
    if not transcript:
        raise ValueError(f"empty_transcript:{case_id}")
    lang = _normalize_locale(case_result.get("locale", "zh"))
    suffix = "recovery" if make_recovery else "verified"
    sample_id = f"liolab-{split}-{case_id}-{suffix}"
    run_id = f"liolab-pool-run-{split}-{case_id}-{suffix}"
    attempt_id = f"liolab-pool-attempt-{split}-{case_id}-{suffix}"
    safe_case_id = _SAFE_ID_RE.sub("_", case_id)[:40]

    calls_by_turn = _extract_beijing_place_calls_by_turn(case_result, transcript)
    total_ok_calls = sum(len(kws) for kws in calls_by_turn.values())
    last_tool_turn = max(calls_by_turn) if calls_by_turn else None

    messages: list[dict[str, Any]] = [{"role": "system", "content": _SYSTEM_PROMPT}]
    executions: list[dict[str, Any]] = []
    has_tool_call = total_ok_calls > 0
    is_tool_recovery = False
    round_idx = 0

    for turn_idx, turn in enumerate(transcript):
        u = str(turn.get("user", "")).strip()
        a = str(turn.get("lio", "")).strip()
        turn_keywords = calls_by_turn.get(turn_idx) or []

        if u:
            messages.append({"role": "user", "content": u})

        for kw_pos, keyword in enumerate(turn_keywords):
            is_last_call = turn_idx == last_tool_turn and kw_pos == len(turn_keywords) - 1
            if make_recovery and is_last_call:
                is_tool_recovery = True
                tc_empty, tr_empty, ex_empty = _make_place_execution(
                    run_id=run_id,
                    attempt_id=attempt_id,
                    call_id=f"call_{safe_case_id}_empty",
                    round_index=round_idx,
                    call_index=0,
                    keyword="nonexistent_exact_match_probe",
                    city="110000",
                    empty=True,
                )
                messages.extend([tc_empty, tr_empty])
                executions.append(ex_empty)
                round_idx += 1

            call_id = (
                f"call_{safe_case_id}_ok"
                if total_ok_calls == 1
                else f"call_{safe_case_id}_t{turn_idx}_{kw_pos}_ok"
            )
            tc_ok, tr_ok, ex_ok = _make_place_execution(
                run_id=run_id,
                attempt_id=attempt_id,
                call_id=call_id,
                round_index=round_idx,
                call_index=0,
                keyword=keyword,
                city="110000",
                empty=False,
            )
            messages.extend([tc_ok, tr_ok])
            executions.append(ex_ok)
            round_idx += 1

        if a:
            messages.append({"role": "assistant", "content": a})

    if has_tool_call:
        scenario = "tool_result"
    else:
        scenario = "clarification" if len(transcript) > 1 else "direct_answer"

    record = {
        "version": DATASET_VERSION,
        "sample_id": sample_id,
        "task_id": f"liolab-task-{case_id}",
        "trip_family": f"liolab-trip-{split}-{case_id}",
        "rewrite_family": f"liolab-rewrite-{case_id}",
        "language": lang,
        "scenario": scenario,
        "source": {
            "kind": "synthetic_fixture",
            "source_id": f"{SYNTHETIC_SANDBOX_SOURCE}/{split}/{run_report.get('candidate_id', 'unknown')}",
            "revision": str(run_report.get("sandbox_version", "liolab-sandbox.2.0")),
        },
        "versions": {
            "trajectory": "MODEL-TOOL-TURN-STREAM@2",
            "tool_schema_sha256": TOOLS_HASH,
            "model": None,
            "prompt": str(run_report.get("candidate_id"))[:120] if run_report.get("candidate_id") else None,
            "adapter": "liolab-layer0-sandbox.2.0",
        },
        "run": {
            "attempt_id": attempt_id,
            "run_id": run_id,
            "status": "completed",
            "evidence_ref": f"liolab-layer0-evidence/{run_report.get('run_id', 'unknown')}/{case_id}",
            "answer_state": "complete",
        },
        "messages": messages,
        "executions": executions,
    }
    return record, has_tool_call, is_tool_recovery


def build_verified_trajectory_pool(
    run_reports: list[dict[str, Any]],
    *,
    include_tool_recovery: bool = True,
    datasets_dir: Path | None = None,
) -> dict[str, Any]:
    """Filter passing dev/val sandbox trajectories into strict `G2C-dataset.1` + loss-mask sidecars."""
    holdout_id_hashes, holdout_text_hashes = _load_holdout_fingerprints(datasets_dir=datasets_dir)
    records_with_meta: list[tuple[int, dict[str, Any], dict[str, Any], bool, bool, bool]] = []
    seen_case_ids: set[str] = set()
    skipped_unpassed = 0
    source_splits_seen: set[str] = set()

    for report in run_reports:
        assert_g2c_dataset_synthetic_only(report, require_report_source=True)
        split = _assert_dev_or_val(str(report.get("split", "")))
        source_splits_seen.add(split)
        for case_res in report.get("cases") or ():
            assert_g2c_dataset_synthetic_only({"source": SYNTHETIC_SANDBOX_SOURCE, **case_res})
            cid = str(case_res.get("case_id", ""))
            _assert_not_holdout_spoof(case_res, holdout_id_hashes, holdout_text_hashes)
            hard_checks = case_res.get("hard_checks") or []
            all_hard_ok = bool(hard_checks) and all(
                isinstance(h, dict) and bool(h.get("passed")) for h in hard_checks
            )
            if (
                not case_res.get("passed")
                or case_res.get("redline_veto")
                or not all_hard_ok
                or float(case_res.get("pass_pow_k", 0.0)) < 1.0
            ):
                skipped_unpassed += 1
                continue
            if cid in seen_case_ids:
                continue
            seen_case_ids.add(cid)

            record, has_tool_call, is_recovery = _build_record_from_case(
                split=split,
                run_report=report,
                case_result=case_res,
                make_recovery=False,
            )
            # Validate strictly against synthetic-only guard, schema.v1.json, and tooling/datasets/convert.py!
            assert_g2c_dataset_synthetic_only(record)
            errors = list(_SCHEMA_VALIDATOR.iter_errors(record))
            if errors:
                raise ValueError(f"g2c_dataset_schema_invalid:{record['sample_id']}:{errors[0].message}")
            ds_validate(record)

            pii = find_pii_kinds(record)
            if pii:
                raise ValueError(f"pii_detected_in_trajectory:{record['sample_id']}:{','.join(pii)}")
            leaks = _check_assistant_text_clean(record["messages"])
            if leaks:
                raise ValueError(f"internal_id_leak_in_assistant:{record['sample_id']}:{','.join(leaks)}")

            is_multiturn = len(case_res.get("transcript") or []) > 1
            mask = _build_loss_mask_entry(record, has_tool_call=has_tool_call, is_tool_recovery=is_recovery, split=split)
            # Priority: tool_call trajectories first, then multi-turn, then direct answers.
            priority = 1 if has_tool_call else (2 if is_multiturn else 3)
            records_with_meta.append((priority, record, mask, has_tool_call, is_recovery, is_multiturn))

            if include_tool_recovery and has_tool_call:
                rec_r, tc_r, is_r = _build_record_from_case(
                    split=split,
                    run_report=report,
                    case_result=case_res,
                    make_recovery=True,
                )
                assert_g2c_dataset_synthetic_only(rec_r)
                r_errors = list(_SCHEMA_VALIDATOR.iter_errors(rec_r))
                if r_errors:
                    raise ValueError(f"g2c_dataset_schema_invalid:{rec_r['sample_id']}:{r_errors[0].message}")
                ds_validate(rec_r)
                r_pii = find_pii_kinds(rec_r)
                if r_pii:
                    raise ValueError(f"pii_detected_in_trajectory:{rec_r['sample_id']}:{','.join(r_pii)}")
                r_leaks = _check_assistant_text_clean(rec_r["messages"])
                if r_leaks:
                    raise ValueError(f"internal_id_leak_in_assistant:{rec_r['sample_id']}:{','.join(r_leaks)}")
                mask_r = _build_loss_mask_entry(rec_r, has_tool_call=tc_r, is_tool_recovery=is_r, split=split)
                records_with_meta.append((0, rec_r, mask_r, tc_r, is_r, is_multiturn))

    records_with_meta.sort(key=lambda item: (item[0], item[1]["sample_id"]))
    records = [item[1] for item in records_with_meta]
    loss_masks = [item[2] for item in records_with_meta]
    compliance = verify_loss_mask_compliance(records, loss_masks)
    if not compliance["compliant"]:
        raise RuntimeError(f"loss_mask_non_compliant:{compliance['violations']}")

    dataset_sha = sha256_digest([ds_canonical(r) for r in records])
    manifest = {
        "version": DATASET_VERSION,
        "loss_mask_version": LOSS_MASK_VERSION,
        "source": SYNTHETIC_SANDBOX_SOURCE,
        "tool_schema_sha256": TOOLS_HASH,
        "source_splits": sorted(source_splits_seen),
        "record_count": len(records),
        "skipped_unpassed_count": skipped_unpassed,
        "tool_call_count": sum(1 for item in records_with_meta if item[3]),
        "tool_recovery_count": sum(1 for item in records_with_meta if item[4]),
        "multiturn_count": sum(1 for item in records_with_meta if item[5]),
        "schema_validated_count": len(records),
        "convert_validated_count": len(records),
        "supervised_messages": compliance["supervised_messages"],
        "masked_messages": compliance["masked_messages"],
        "tool_messages_masked": compliance["tool_messages_masked"],
        "loss_mask_compliant": compliance["compliant"],
        "pii_leak_count": 0,
        "internal_id_leak_count": 0,
        "holdout_leak_count": 0,
        "dataset_sha256": dataset_sha,
        "mask_policy": {
            "system": -100,
            "user": -100,
            "tool": -100,
            "tool_response": -100,
            "assistant": 1,
        },
        "note": "仅收录通过全部硬断言且零红线否决的 dev/val 轨迹（严禁收录 sealed_holdout）；已逐条通过 schema.v1.json 与 convert.validate() 校验。",
    }
    preview = [
        {
            "sample_id": m["sample_id"],
            "split": m["split"],
            "scenario": m["scenario"],
            "has_tool_call": m["has_tool_call"],
            "is_tool_recovery": m["is_tool_recovery"],
            "roles": [
                {
                    "role": msg["role"],
                    "loss_mask": msg["loss_mask"],
                    "supervised": msg["supervised"],
                    "content_kind": msg["content_kind"],
                }
                for msg in m["messages"]
            ],
        }
        for m in loss_masks[:8]
    ]
    return {
        "manifest": manifest,
        "records": records,
        "loss_masks": loss_masks,
        "preview": preview,
    }


def export_verified_trajectory_pool(
    run_reports: list[dict[str, Any]],
    output_dir: str | Path,
    *,
    include_tool_recovery: bool = True,
    datasets_dir: Path | None = None,
) -> dict[str, Any]:
    """Write `trajectories.jsonl` (strict `G2C-dataset.1`), `loss_masks.jsonl`, and `manifest.json`."""
    pool = build_verified_trajectory_pool(
        run_reports,
        include_tool_recovery=include_tool_recovery,
        datasets_dir=datasets_dir,
    )
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "trajectories.jsonl").write_text(
        "".join(ds_canonical(r) + "\n" for r in pool["records"]),
        encoding="utf-8",
    )
    (out / "loss_masks.jsonl").write_text(
        "".join(ds_canonical(m) + "\n" for m in pool["loss_masks"]),
        encoding="utf-8",
    )
    (out / "manifest.json").write_text(ds_canonical(pool["manifest"]) + "\n", encoding="utf-8")
    return pool["manifest"]
