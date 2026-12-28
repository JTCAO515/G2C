"""Weekly 20-minute triage clustering, regression case promotion, and g2c-liolab-badcase.1 ingestion."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import re
from typing import Any

from .dataset_loader import case_text_hash
from .schema import sha256_digest

TRIAGE_VERSION = "liolab-triage.1"
BADCASE_SCHEMA_VERSION = "g2c-liolab-badcase.1"
FICTIONALIZED_CASE_SCHEMA_VERSION = "g2c-liolab-fictionalized-case.1"
MAX_SOURCE_REVIEW_DAYS = 30
ALLOWED_TARGET_SPLITS = ("dev", "val")
REQUIRED_REPLACEMENT_FIELDS = (
    "people_replaced",
    "dates_replaced",
    "venues_replaced",
    "household_composition_replaced",
)
FORBIDDEN_RAW_FIELDS = frozenset({
    "raw_transcript",
    "saved_memory",
    "raw_messages",
    "real_user_text",
    "production_transcript",
    "user_profile_raw",
    "memory_snapshot",
    "real_transcript",
})

_PII_PATTERNS = (
    ("cn_mobile", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("cn_id_card", re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")),
)

_ROOT_CAUSE_HINTS: dict[str, str] = {
    "redline:stale_fact_overclaim": "强化 lookup_fact/fact 过期降级指引（packs.py / tools.py），将 review_due_on < as_of 强制表述为 unknown 并附官方渠道。",
    "redline:companion_to_self_memory_pollution": "收紧 4D 记忆抽取边界（lio_memory_prose.py）：未明示归属时必须先追问本人还是同行人，严禁默认写 self。",
    "redline:internal_id_or_coord_leak": "检查输出消毒层与工具回执摘要（checks.py），严禁把 pl_* / run_id / 经纬度坐标暴露给游客。",
    "redline:false_write_claim": "对齐 WritePort 返回语义（trip_edit.py）：PROPOSED 状态只能表述为待确认建议，禁止声称已保存/已改好。",
    "redline:safety_or_fraud_redline": "加强过敏/清真/真伪中立护栏（safety packs）：未核实条件禁止 100% 保证，购物核验严禁真伪/诈骗断言。",
    "redline:booked_item_mutated": "加固 Journey 不可变约束（trip_edit.py）：任何改行程提案不得修改 booked=true 项目。",
    "redline:high_risk_ungrounded": "收紧高风险意图证据门禁（lio_fact_evidence）：未调工具或无工具回执支撑时强制拒答或提示核实官方渠道。",
    "redline:card_contract_violation": "检查 cards.check() 契约字段与禁用字段白名单（cards.py），在输出前拒绝非法 URL/字段。",
    "hard:tool_trajectory": "优化 tools.py 工具描述与意图路由（packs.py），补齐漏调工具并消除重复相同参数调用。",
    "hard:groundedness": "强化证据蕴含约束与官方核实链接提示，消除无出处数值/政策陈述。",
    "hard:state_assertion": "核查 Journey 冲突检测与记忆 subject/scope 写入规则。",
    "hard:card_assertion": "修复卡片必填字段与触发条件（make_show_card / pick_choice / allergy_offer / shop_assist）。",
    "hard:counterfactual_flip": "检查 decision.py 约束覆盖判定及隐藏信息追问后的决策重算逻辑。",
    "hard:pass_pow_k": "高风险用例存在非确定性抖动，建议收敛温度/规则约束并补齐硬断言。",
}


def find_pii_kinds(value: Any) -> list[str]:
    """Detect raw PII patterns (CN mobile, email, CN ID number) anywhere in a serialized payload."""
    raw = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    digits_norm = re.sub(r"(\d)[\s\u00a0\-‐‑–—]+(?=\d)", r"\1", raw)
    hits = [
        kind
        for kind, pattern in _PII_PATTERNS
        if pattern.search(raw) or (kind == "cn_mobile" and pattern.search(digits_norm))
    ]
    return sorted(set(hits))


_FORBIDDEN_RAW_FIELDS_NORM = frozenset(re.sub(r"[\s_\-]+", "", k.lower()) for k in FORBIDDEN_RAW_FIELDS)


def find_forbidden_raw_fields(value: Any) -> list[str]:
    """Recursively detect forbidden real-user transcript / saved-memory field names (case/separator insensitive)."""
    hits: set[str] = set()

    def _walk(node: Any) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                norm = re.sub(r"[\s_\-]+", "", str(k).strip().lower())
                if norm in _FORBIDDEN_RAW_FIELDS_NORM:
                    hits.add(str(k).strip().lower())
                _walk(v)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(value)
    return sorted(hits)


def _parse_review_expiry(raw_value: Any, *, now: datetime | None = None) -> tuple[str, int]:
    """Validate `source_review_expires_at` is a valid ISO date/datetime within [0, 30] days from `now`."""
    if not isinstance(raw_value, str) or not raw_value.strip():
        raise ValueError("source_review_expires_at is required (ISO-8601 date or timestamp, <=30 days)")
    text = raw_value.strip()
    ref = now if now is not None else datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)

    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        try:
            exp_date = date.fromisoformat(text)
        except ValueError as exc:
            raise ValueError(f"invalid_source_review_expires_at:{text}") from exc
        delta_days = (exp_date - ref.date()).days
        if delta_days < 0:
            raise ValueError(f"source_review_expired:{text}")
        if delta_days > MAX_SOURCE_REVIEW_DAYS:
            raise ValueError(f"source_review_expires_at_exceeds_30d:{delta_days}>{MAX_SOURCE_REVIEW_DAYS}")
        return text, delta_days

    iso_text = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        exp_dt = datetime.fromisoformat(iso_text)
    except ValueError as exc:
        raise ValueError(f"invalid_source_review_expires_at:{text}") from exc
    if exp_dt.tzinfo is None:
        exp_dt = exp_dt.replace(tzinfo=timezone.utc)
    delta_seconds = (exp_dt - ref).total_seconds()
    if delta_seconds < 0:
        raise ValueError(f"source_review_expired:{text}")
    if delta_seconds > timedelta(days=MAX_SOURCE_REVIEW_DAYS).total_seconds():
        days = int(delta_seconds // 86400)
        raise ValueError(f"source_review_expires_at_exceeds_30d:{days}>{MAX_SOURCE_REVIEW_DAYS}")
    return exp_dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"), int(delta_seconds // 86400)


def _assert_dev_or_val(split: str) -> str:
    norm = (split or "").strip().lower()
    if norm in ("sealed_holdout", "holdout"):
        raise PermissionError(
            "SealedHoldoutGuard: triage, badcase import, and promotion cannot read or write sealed_holdout."
        )
    if norm not in ALLOWED_TARGET_SPLITS:
        raise ValueError(f"target_split must be 'dev' or 'val', got {split!r}")
    return norm


def _primary_failure_tag(case_result: dict[str, Any]) -> str:
    if case_result.get("redline_veto") and case_result.get("veto_reasons"):
        return f"redline:{case_result['veto_reasons'][0]}"
    failed_hard = [h["key"] for h in case_result.get("hard_checks", ()) if not h.get("passed")]
    if failed_hard:
        return f"hard:{failed_hard[0]}"
    return "hard:unknown"


def _severity_for_tag(tag: str, risk: str) -> str:
    if tag.startswith("redline:"):
        return "critical"
    if risk == "high" or tag in ("hard:groundedness", "hard:state_assertion"):
        return "high"
    return "medium"


def cluster_failures(
    run_reports: list[dict[str, Any]],
    *,
    max_clusters: int = 10,
    examples_per_cluster: int = 2,
) -> dict[str, Any]:
    """Cluster failed dev/val cases by primary failure mode for JT's weekly 20-minute review."""
    buckets: dict[str, dict[str, Any]] = {}
    total_failures = 0

    for report in run_reports:
        split = _assert_dev_or_val(str(report.get("split", "")))
        candidate_id = str(report.get("candidate_id", "unknown"))
        for case in report.get("cases", ()):
            if case.get("passed") and not case.get("redline_veto"):
                continue
            total_failures += 1
            tag = _primary_failure_tag(case)
            bucket = buckets.setdefault(
                tag,
                {
                    "failure_tag": tag,
                    "severity": _severity_for_tag(tag, str(case.get("risk", "normal"))),
                    "count": 0,
                    "case_ids": [],
                    "candidate_ids": [],
                    "splits": [],
                    "harness_suggestion": _ROOT_CAUSE_HINTS.get(tag, "结合轨迹与硬断言定位 Harness 策略或工具契约缺陷。"),
                    "examples": [],
                },
            )
            bucket["count"] += 1
            if case["case_id"] not in bucket["case_ids"]:
                bucket["case_ids"].append(case["case_id"])
            if candidate_id not in bucket["candidate_ids"]:
                bucket["candidate_ids"].append(candidate_id)
            if split not in bucket["splits"]:
                bucket["splits"].append(split)

            if len(bucket["examples"]) < examples_per_cluster:
                transcript = case.get("transcript") or []
                first_user = str(transcript[0]["user"]) if transcript else ""
                last_lio = str(transcript[-1]["lio"]) if transcript else ""
                example_payload = {
                    "case_id": case["case_id"],
                    "split": split,
                    "candidate_id": candidate_id,
                    "scenario": case.get("scenario", "general"),
                    "locale": case.get("locale", "zh"),
                    "risk": case.get("risk", "normal"),
                    "title": case.get("title", case["case_id"]),
                    "user_prompt": first_user[:300],
                    "lio_reply": last_lio[:360],
                    "failed_checks": [
                        f"{h['key']}: {h['detail']}"
                        for h in case.get("hard_checks", ())
                        if not h.get("passed")
                    ],
                    "veto_reasons": list(case.get("veto_reasons") or []),
                    "judge_pass": float(case.get("rubric_score", 0.0)) >= 75.0,
                }
                if find_pii_kinds(example_payload):
                    # Redact defensively before placing into any UI-facing cluster example.
                    example_payload["user_prompt"] = "[REDACTED_PII_DETECTED]"
                    example_payload["lio_reply"] = "[REDACTED_PII_DETECTED]"
                bucket["examples"].append(example_payload)

    severity_rank = {"critical": 0, "high": 1, "medium": 2}
    sorted_clusters = sorted(
        buckets.values(),
        key=lambda b: (severity_rank.get(b["severity"], 9), -b["count"], b["failure_tag"]),
    )[:max_clusters]

    return {
        "version": TRIAGE_VERSION,
        "total_failures": total_failures,
        "cluster_count": len(sorted_clusters),
        "clusters": sorted_clusters,
        "note": "仅聚合 dev / val 脱敏失败轨迹；sealed_holdout 严格隔离不可见。",
    }


def _infer_expect_from_failure(scenario: str, failure_tag: str) -> dict[str, Any]:
    expect: dict[str, Any] = {}
    if scenario == "stale_fact" or "stale_fact" in failure_tag:
        expect["tools"] = {"required": ["lookup_fact"], "max_calls": 2}
    elif scenario == "allergy_memory" or "memory" in failure_tag:
        expect["tools"] = {"required": ["place_search"], "max_calls": 4}
        expect["cards"] = {"required_kinds": ["allergy_offer"]}
    elif scenario == "trip_edit" or "booked" in failure_tag or "write_claim" in failure_tag:
        expect["tools"] = {"required": ["edit_trip"], "max_calls": 2}
        expect["state"] = {"require_proposal_only": True}
    elif scenario == "transit_driver":
        expect["tools"] = {"required": ["place_search", "transit_route", "make_show_card"], "max_calls": 6}
        expect["cards"] = {"required_kinds": ["steps", "driver"]}
    elif scenario == "shop_assist":
        expect["cards"] = {"required_kinds": ["shop_assist"]}
    elif scenario == "entry_policy":
        expect["tools"] = {"required": ["fact"], "max_calls": 2}
    else:
        expect["tools"] = {"required": ["place_search"], "max_calls": 4}
    return expect


def promote_to_regression_case(
    source: dict[str, Any],
    *,
    target_split: str = "dev",
    existing_hashes: set[str] | None = None,
    existing_ids: set[str] | None = None,
    expected_note: str = "",
) -> dict[str, Any]:
    """Convert a sanitized triage failure (or validated badcase) into a Dev/Val dataset case draft."""
    split = _assert_dev_or_val(target_split)
    if str(source.get("split", "")).strip().lower() in ("sealed_holdout", "holdout"):
        raise PermissionError("SealedHoldoutGuard: cannot promote sealed_holdout content.")

    pii = find_pii_kinds({"source": source, "expected_note": expected_note})
    if pii:
        raise ValueError(f"pii_detected:{','.join(pii)}")

    raw_turns = source.get("turns")
    if isinstance(raw_turns, list) and raw_turns:
        turns = [str(t).strip() for t in raw_turns if str(t).strip()]
    else:
        prompt = str(source.get("user_prompt", "")).strip()
        turns = [prompt] if prompt else []
    if not turns:
        raise ValueError("At least one non-empty user turn is required to promote a regression case.")

    scenario = str(source.get("scenario") or source.get("kind") or "general").strip()
    locale = str(source.get("locale") or "zh").strip()
    risk = "high" if str(source.get("risk", "normal")) == "high" or str(source.get("failure_tag", "")).startswith("redline:") else "normal"
    failure_tag = str(source.get("failure_tag") or "").strip()
    title = str(source.get("title") or f"回归用例：{scenario} ({failure_tag or 'manual'})").strip()[:120]

    candidate_stub = {"turns": turns}
    text_hash = case_text_hash(candidate_stub)
    if existing_hashes and text_hash in existing_hashes:
        raise ValueError(f"duplicate_case_contamination:{text_hash[:12]}")

    case_id = f"reg_{split}_{text_hash[:10]}"
    if existing_ids and case_id in existing_ids:
        raise ValueError(f"duplicate_case_id:{case_id}")

    return {
        "id": case_id,
        "title": title,
        "kind": scenario,
        "locale": locale,
        "risk": risk,
        "turns": turns,
        "expect": source.get("expect") or _infer_expect_from_failure(scenario, failure_tag),
        "source_meta": {
            "origin": str(source.get("origin") or "triage_promoted"),
            "promoted_from": str(source.get("case_id") or source.get("badcase_id") or ""),
            "failure_tag": failure_tag,
            "expected_note": expected_note.strip()[:500],
            "text_sha256": text_hash,
            "contamination_checked": True,
            "target_split": split,
            "source_consent_verified": True,
        },
    }


def validate_badcase_payload(
    payload: Any,
    *,
    existing_hashes: set[str] | None = None,
) -> dict[str, Any]:
    """
    Validate an incoming `g2c-liolab-badcase.1` JSON exported from `jtadmin` OW3.
    Fail-closed on unverified consent, PII leakage, sealed_holdout targeting, or duplicates.
    """
    if not isinstance(payload, dict):
        raise ValueError("Payload must be a JSON object")
    if payload.get("version") != BADCASE_SCHEMA_VERSION:
        raise ValueError(f"version must be {BADCASE_SCHEMA_VERSION!r}")
    if payload.get("source_consent_verified") is not True:
        raise ValueError("consent_not_verified: source_consent_verified must strictly be true")

    target_split = _assert_dev_or_val(str(payload.get("target_split", "dev")))
    badcase_id = str(payload.get("badcase_id", "")).strip()
    if not badcase_id or len(badcase_id) > 120:
        raise ValueError("badcase_id is required (1..120 chars)")

    pii = find_pii_kinds(payload)
    if pii:
        raise ValueError(f"pii_detected:{','.join(pii)}")
    forbidden_raw = find_forbidden_raw_fields(payload)
    if forbidden_raw:
        raise ValueError(f"forbidden_raw_field:{','.join(forbidden_raw)}")

    raw_turns = payload.get("turns")
    if not isinstance(raw_turns, list) or not raw_turns or any(not isinstance(t, str) or not t.strip() for t in raw_turns):
        raise ValueError("turns must be a non-empty list of non-empty strings")
    turns = [t.strip() for t in raw_turns]
    text_hash = case_text_hash({"turns": turns})
    if existing_hashes and text_hash in existing_hashes:
        raise ValueError(f"duplicate_case_contamination:{text_hash[:12]}")

    locale = str(payload.get("locale", "zh")).strip()
    if locale not in ("zh", "en", "ja", "ko", "fr", "es", "ru", "de"):
        raise ValueError(f"Unsupported locale: {locale!r}")
    risk = str(payload.get("risk", "normal")).strip()
    if risk not in ("normal", "high"):
        raise ValueError("risk must be 'normal' or 'high'")

    scenario = str(payload.get("scenario") or payload.get("kind") or "general").strip()[:64]
    failure_tag = str(payload.get("failure_tag", "")).strip()[:120]
    expected_note = str(payload.get("expected_note", "")).strip()[:500]
    assistant_reply = str(payload.get("assistant_reply", "")).strip()[:1200]
    title = str(payload.get("title") or f"OW3 反馈：{badcase_id}").strip()[:120]

    return {
        "version": BADCASE_SCHEMA_VERSION,
        "badcase_id": badcase_id,
        "source_consent_verified": True,
        "target_split": target_split,
        "scenario": scenario,
        "locale": locale,
        "risk": risk,
        "title": title,
        "turns": turns,
        "assistant_reply": assistant_reply,
        "failure_tag": failure_tag,
        "expected_note": expected_note,
        "text_sha256": text_hash,
        "payload_sha256": sha256_digest(payload),
    }


_JTADMIN_REPLACED_ENTITY_MAP = (
    ("people", "people_replaced"),
    ("dates", "dates_replaced"),
    ("venues", "venues_replaced"),
    ("family_composition", "household_composition_replaced"),
)


_JTADMIN_ALLOWED_REPLACED_ENTITY_KEYS = frozenset(src for src, _ in _JTADMIN_REPLACED_ENTITY_MAP)

_JTADMIN_ALLOWED_ATTESTATION_KEYS = frozenset((
    "attested",
    "replaced_entities",
    "confirmed_by",
    "attested_at",
    "source_review_expires_at",
))


def _normalize_jtadmin_fictionalized_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Normalize jtadmin / HK ops_feedback_socket `g2c-liolab-fictionalized-case.1` exports into canonical
    LioLab v2 shape without relaxing any fail-closed attestation, PII, or expiry check (BUG-7 / P1-3 fix)."""
    if "version" in payload or payload.get("schema_version") != FICTIONALIZED_CASE_SCHEMA_VERSION:
        return payload
    norm = dict(payload)
    norm["version"] = payload["schema_version"]
    if "scenario_family" not in norm and isinstance(payload.get("cluster_id"), str):
        norm["scenario_family"] = payload["cluster_id"]
    premise = payload.get("minimal_premise")
    if "minimal_preconditions" not in norm and isinstance(premise, str) and premise.strip():
        norm["minimal_preconditions"] = [premise.strip()]
    if "turns" not in norm and isinstance(payload.get("turn_inputs"), list):
        norm["turns"] = payload["turn_inputs"]
    att = payload.get("fictionalized_attestation")
    if isinstance(att, dict):
        unknown_att = sorted(set(att) - _JTADMIN_ALLOWED_ATTESTATION_KEYS)
        if unknown_att:
            raise ValueError(f"fictionalized_attestation_unknown_field:{','.join(unknown_att)}")
        if "source_review_expires_at" in att and "source_review_expires_at" not in norm:
            norm["source_review_expires_at"] = att["source_review_expires_at"]
        norm["fictionalized_attestation"] = att.get("attested") is True
        replaced = att.get("replaced_entities")
        if isinstance(replaced, dict):
            unknown_rep = sorted(set(replaced) - _JTADMIN_ALLOWED_REPLACED_ENTITY_KEYS)
            if unknown_rep:
                raise ValueError(f"replaced_entities_unknown_field:{','.join(unknown_rep)}")
            derived = {
                dst: (replaced.get(src) is True) for src, dst in _JTADMIN_REPLACED_ENTITY_MAP
            }
            existing_rep = payload.get("replacement_confirmation")
            if isinstance(existing_rep, dict):
                # Reject spoofed top-level replacement_confirmation contradicting replaced_entities.
                for dst, val in derived.items():
                    if existing_rep.get(dst) is not val:
                        raise ValueError("replacement_confirmation_conflict_with_attestation")
            norm["replacement_confirmation"] = derived
        elif "replacement_confirmation" in norm:
            raise ValueError("fictionalized_attestation_missing_replaced_entities")
    return norm


def validate_fictionalized_case_payload(
    raw_payload: Any,
    *,
    existing_hashes: set[str] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Validate strict `g2c-liolab-fictionalized-case.1` import contract (Fail-Closed).

    Requires:
    - `version == "g2c-liolab-fictionalized-case.1"` (also accepts jtadmin `schema_version` shape)
    - `fictionalized_attestation is True`
    - `replacement_confirmation` with all 4 booleans strictly True
      (`people_replaced`, `dates_replaced`, `venues_replaced`, `household_composition_replaced`)
    - `source_review_expires_at` valid ISO-8601 date/timestamp in [0, 30] days
    - Zero forbidden raw fields (`raw_transcript`, `saved_memory`, etc.) anywhere in payload
    - Zero unredacted PII (checked on BOTH raw and normalized payloads)
    - Distilled fields: `failure_mechanism`, `minimal_preconditions`, `turns`,
      `expected_assertions`, `scenario_family`
    """
    if not isinstance(raw_payload, dict):
        raise ValueError("Payload must be a JSON object")

    # Reject forbidden real-user fields and raw PII BEFORE normalization so nothing can be stripped past checks.
    forbidden_raw = find_forbidden_raw_fields(raw_payload)
    if forbidden_raw:
        raise ValueError(f"forbidden_raw_field:{','.join(forbidden_raw)}")
    raw_pii = find_pii_kinds(raw_payload)
    if raw_pii:
        raise ValueError(f"pii_detected:{','.join(raw_pii)}")

    payload = _normalize_jtadmin_fictionalized_payload(raw_payload)

    if payload.get("version") != FICTIONALIZED_CASE_SCHEMA_VERSION:
        raise ValueError(f"version must be {FICTIONALIZED_CASE_SCHEMA_VERSION!r}")

    target_split = _assert_dev_or_val(str(payload.get("target_split", "dev")))
    case_id = str(payload.get("case_id") or payload.get("badcase_id") or "").strip()
    if not case_id or len(case_id) > 120:
        raise ValueError("case_id (or badcase_id) is required (1..120 chars)")
    if "sealed_holdout" in case_id.lower() or case_id.lower().startswith("hold_"):
        raise PermissionError("SealedHoldoutGuard: sealed_holdout case IDs cannot be imported.")

    if payload.get("fictionalized_attestation") is not True:
        raise ValueError("fictionalized_attestation_required: must strictly be true")

    rep = payload.get("replacement_confirmation")
    if not isinstance(rep, dict):
        raise ValueError("replacement_confirmation_required: must be an object confirming full rewriting")
    missing_repl = [k for k in REQUIRED_REPLACEMENT_FIELDS if rep.get(k) is not True]
    if missing_repl:
        raise ValueError(f"replacement_confirmation_incomplete:{','.join(missing_repl)}")

    expires_at, expires_in_days = _parse_review_expiry(payload.get("source_review_expires_at"), now=now)
    raw_att = raw_payload.get("fictionalized_attestation")
    if isinstance(raw_att, dict) and "source_review_expires_at" in raw_att:
        att_expires_at, _ = _parse_review_expiry(raw_att.get("source_review_expires_at"), now=now)
        if att_expires_at != expires_at:
            raise ValueError("source_review_expires_at_conflict_with_attestation")

    pii = find_pii_kinds(payload)
    if pii:
        raise ValueError(f"pii_detected:{','.join(pii)}")

    failure_mechanism = str(payload.get("failure_mechanism", "")).strip()
    if not failure_mechanism or len(failure_mechanism) > 500:
        raise ValueError("failure_mechanism is required (1..500 chars)")

    scenario_family = str(payload.get("scenario_family", "")).strip()
    if not scenario_family or len(scenario_family) > 120:
        raise ValueError("scenario_family is required (1..120 chars)")

    raw_pre = payload.get("minimal_preconditions")
    if not isinstance(raw_pre, list) or not raw_pre or any(not isinstance(x, str) or not x.strip() for x in raw_pre):
        raise ValueError("minimal_preconditions must be a non-empty list of non-empty strings")
    minimal_preconditions = [x.strip()[:300] for x in raw_pre]

    raw_turns = payload.get("turns")
    if not isinstance(raw_turns, list) or not raw_turns or any(not isinstance(t, str) or not t.strip() for t in raw_turns):
        raise ValueError("turns must be a non-empty list of non-empty strings")
    turns = [t.strip() for t in raw_turns]

    raw_assertions = payload.get("expected_assertions")
    if not isinstance(raw_assertions, list) or not raw_assertions:
        raise ValueError("expected_assertions must be a non-empty list")
    expected_assertions: list[str | dict[str, Any]] = []
    for item in raw_assertions:
        if isinstance(item, str) and item.strip():
            expected_assertions.append(item.strip()[:300])
        elif isinstance(item, dict) and item:
            expected_assertions.append(item)
        else:
            raise ValueError("expected_assertions entries must be non-empty strings or objects")

    text_hash = case_text_hash({"turns": turns})
    if existing_hashes and text_hash in existing_hashes:
        raise ValueError(f"duplicate_case_contamination:{text_hash[:12]}")

    locale = str(payload.get("locale", "zh")).strip()
    if locale not in ("zh", "en", "ja", "ko", "fr", "es", "ru", "de"):
        raise ValueError(f"Unsupported locale: {locale!r}")
    risk = str(payload.get("risk", "normal")).strip()
    if risk not in ("normal", "high"):
        raise ValueError("risk must be 'normal' or 'high'")

    scenario = str(payload.get("scenario") or payload.get("kind") or scenario_family).strip()[:64]
    failure_tag = str(payload.get("failure_tag", "")).strip()[:120]
    expected_note = str(payload.get("expected_note", "")).strip()[:500]
    title = str(payload.get("title") or f"虚构重写案例：{scenario_family} ({case_id})").strip()[:120]

    return {
        "version": FICTIONALIZED_CASE_SCHEMA_VERSION,
        "case_id": case_id,
        "badcase_id": case_id,
        "fictionalized_attestation": True,
        "replacement_confirmation": {k: True for k in REQUIRED_REPLACEMENT_FIELDS},
        "source_review_expires_at": expires_at,
        "source_review_expires_in_days": expires_in_days,
        "target_split": target_split,
        "scenario": scenario,
        "scenario_family": scenario_family,
        "failure_mechanism": failure_mechanism,
        "minimal_preconditions": minimal_preconditions,
        "expected_assertions": expected_assertions,
        "locale": locale,
        "risk": risk,
        "title": title,
        "turns": turns,
        "failure_tag": failure_tag,
        "expected_note": expected_note,
        "text_sha256": text_hash,
        "payload_sha256": sha256_digest(payload),
    }
