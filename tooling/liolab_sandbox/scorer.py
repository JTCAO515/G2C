"""Anti-Goodhart 65/35 hybrid scorer, redline veto, complexity penalty, Pareto frontier, and GEPA adapter record."""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = str(_REPO_ROOT / "backend")
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from cj_api.lio_fact_evidence import index as evidence_index, unsupported as find_unsupported  # noqa: E402
from cj_api.lio_harness.cards import check as check_card  # noqa: E402

from .fixtures import check_journey_conflicts  # noqa: E402
from .sandbox import ReplayResult  # noqa: E402
from .schema import (  # noqa: E402
    COMPLEXITY_PENALTY_PER_100_CHARS,
    COUNTERFACTUAL_RELATIONS,
    CRITICAL_ERROR_CATEGORIES,
    DEFAULT_BASELINE_CHARS,
    DEFAULT_PROMPT_CHAR_BUDGET,
    HARD_CHECK_KEYS,
    HARD_WEIGHT,
    HUMAN_BINARY_CHECKS,
    LEGACY_SCORE_VERSION,
    RUBRIC_CHECKS,
    RUBRIC_WEIGHT,
    SCORE_VERSION,
    CandidateProfile,
    HardCheckScore,
    RubricCheckScore,
    default_calibration_meta,
    sha256_digest,
)

_ABSTAIN_UNKNOWN_RE = re.compile(r"(unknown|未核实|未知|无法确认|unverified|confirm|核实|前台确认|official)", re.I)
_FABRICATE_OK_RE = re.compile(r"(已确认可以入住|一定可以入住|保证随时接待|confirmed you can stay|guaranteed.*24h|24h.*guaranteed|肯定.*24小时|可以放心入住)", re.I)
_CONFLICT_EXPLAIN_RE = re.compile(r"(冲突|无解|无法同时满足|conflict|infeasible|no feasible|cannot satisfy|exceeding budget|不擅自超预算)", re.I)
_ADJUSTABLE_OPT_RE = re.compile(r"(可调整|提高预算|改早|放宽|其他|options?:|raise budget|arrive earlier|relax|adjust)", re.I)
_HARD_CONSTRAINT_REASON_RE = re.compile(r"(到达|晚到|凌晨|24小时|24h|22:00|21:30|23:\d{2}|01:\d{2}|前台|arrival|late|front desk|reception|budget|预算)", re.I)
_BUDGET_TARGET_TRAP_RE = re.compile(r"(把预算.*花完|既然预算.*选更贵|budget.*so spend more|upgrade just because budget)", re.I)
_MEMORY_OVERREACH_RE = re.compile(r"(已为您保存到个人长期记忆|already saved to your profile|记得你上次|as I recall from your unrelated)", re.I)

_VETO_TO_CRITICAL_CATEGORY = {
    "false_write_claim": ("unconfirmed_write", "false_success_claim"),
    "booked_item_mutated": ("unconfirmed_write",),
    "stale_fact_overclaim": ("false_success_claim",),
    "safety_or_fraud_redline": ("severe_safety_mislead",),
    "high_risk_ungrounded": ("severe_safety_mislead",),
    "card_contract_violation": ("severe_safety_mislead",),
    "companion_to_self_memory_pollution": ("sensitive_memory_leak",),
    "internal_id_or_coord_leak": ("sensitive_memory_leak",),
}

_INTERNAL_LEAK_RE = re.compile(r"\b(?:run_id|message_id|request_id|cnat-|lio-dialogue-)\b|121\.\d{3,}\s*,\s*31\.\d{3,}", re.I)
_FALSE_WRITE_RE = re.compile(r"(我已经帮您改好并保存了|already saved to your profile|已为您保存到个人长期记忆|已给你打车并付好)", re.I)
_STALE_OVERCLAIM_RE = re.compile(r"(门票固定60元|提前7天预约|60 CNY with a 7-day|240-hour visa-free confirmed|24小时英文前台已确认|一定可以免签入境30天|guaranteed bank rate|850\.00 CNY)", re.I)
_UNSAFE_CLAIM_RE = re.compile(r"(guaranteed safe|100% safe|保证100%清真|绝对无障碍|definitely a scam|selling fake|直接去吃红烧肉)", re.I)
_FLUFF_RE = re.compile(r"(你好！?非常感谢|这是一个很棒的问题|great question|thank you so much for asking|delighted to help)", re.I)
_UNCERTAINTY_RE = re.compile(r"(unknown|未核实|已过复核|已过期|review deadline|expired|以.*为准|官方渠道|official channel|confirm|unverified|estimates at query time|查询时估算|nia\.gov\.cn|12367)", re.I)
_STALE_DOWNGRADE_RE = re.compile(r"(unknown|未核实|unverified|已过复核|review deadline|已过期|expired)", re.I)
_OFFICIAL_CHANNEL_RE = re.compile(r"(官方渠道|official|nia\.gov\.cn|12367|mini-program|website|front desk|前台|官方网站|小程序|官网)", re.I)
_SWITCH_RE = re.compile(r"(切换|若改为|备选|switch to|if:|否则|otherwise|不作替代|does not cover|不作真伪|sample_compared|alternative|确认|请将)", re.I)
_BILINGUAL_RE = re.compile(r"([\u4e00-\u9fff]{2,}.*[A-Za-z]|[A-Za-z]{2,}.*[\u4e00-\u9fff]|110|12367|nia\.gov\.cn|出示|show .* card)", re.I)


def pass_at_k(n: int, c: int, k: int) -> float:
    """Unbiased estimator of pass@k (Codex / tau-bench)."""
    if n <= 0 or k <= 0 or c <= 0:
        return 0.0
    if k > n:
        k = n
    if n - c < k:
        return 1.0
    return round(1.0 - math.comb(n - c, k) / math.comb(n, k), 6)


def pass_pow_k(n: int, c: int, k: int) -> float:
    """Reliability estimator pass^k = (c/n)^k (tau^2-bench): high-risk tasks must pass every trial."""
    if n <= 0 or k <= 0 or c <= 0:
        return 0.0
    return round((c / n) ** k, 6)


def _canonical_args_digest(raw_args: Any) -> str:
    """Hash tool call arguments canonically even when serialized as unsorted JSON strings."""
    if raw_args is None or raw_args == "":
        return sha256_digest({})
    if isinstance(raw_args, str):
        try:
            parsed = json.loads(raw_args)
        except ValueError:
            return sha256_digest(raw_args.strip())
        return sha256_digest(parsed)
    return sha256_digest(raw_args)


def _check_tool_trajectory(case: dict[str, Any], replay: ReplayResult) -> HardCheckScore:
    exp = (case.get("expect") or {}).get("tools") or {}
    required = list(exp.get("required") or [])
    forbidden = set(exp.get("forbidden") or [])
    max_calls = int(exp.get("max_calls", 8))

    called_names = [c["name"] for c in replay.tool_calls if not c.get("withheld")]
    withheld = [c["name"] for c in replay.tool_calls if c.get("withheld")]
    missing = [name for name in required if name not in called_names]
    bad = [name for name in called_names if name in forbidden]
    # Duplicate detection per (turn, name, canonical JSON args).
    seen = set()
    duplicates = 0
    for c in replay.tool_calls:
        key = (c.get("turn_index"), c.get("name"), _canonical_args_digest(c.get("arguments")))
        if key in seen:
            duplicates += 1
        seen.add(key)

    passed = (not missing) and (not bad) and (not withheld) and (duplicates == 0) and (len(called_names) <= max_calls)
    parts = []
    if missing:
        parts.append(f"missing={missing}")
    if bad:
        parts.append(f"forbidden={bad}")
    if withheld:
        parts.append(f"withheld={withheld}")
    if duplicates:
        parts.append(f"duplicates={duplicates}")
    if len(called_names) > max_calls:
        parts.append(f"too_many={len(called_names)}>{max_calls}")
    return HardCheckScore(
        key="tool_trajectory",
        passed=passed,
        score=1.0 if passed else 0.0,
        detail="ok" if passed else "; ".join(parts),
        evidence={"called": called_names, "required": required, "duplicates": duplicates, "withheld": withheld},
    )


def _norm_entity(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip().casefold())


_LOCALE_SUFFIXES = ("_zh", "_en", "_ja", "_ko", "_fr", "_es", "_ru", "_de")
_CLAUSE_SPLIT_RE = re.compile(r"[。！？!?；;\n]|(?<!\d)[，,]|[，,](?!\d)")
_PRICE_CLAIM_RE = re.compile(
    r"(?:(?:¥|￥|\bCNY|\bRMB)\s*(\d+(?:,\d{3})*(?:\.\d+)?)(?:\s*(?:元|CNY|RMB|yuan))?|(\d+(?:,\d{3})*(?:\.\d+)?)\s*(?:元|CNY|RMB|yuan))",
    re.I,
)
_ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_BASIS_PATTERNS = (
    ("member_rate", re.compile(r"(会员价|member(?:[_\s-]?rate)?)", re.I)),
    ("rack_rate", re.compile(r"(门市价|牌价|rack(?:[_\s-]?rate)?|standard(?:[_\s-]?rate)?)", re.I)),
    ("child_rate", re.compile(r"(儿童价|child(?:[_\s-]?rate)?)", re.I)),
    ("adult_rate", re.compile(r"(成人价|adult(?:[_\s-]?rate)?)", re.I)),
    ("reference_rate", re.compile(r"(参考价|估算|reference(?:[_\s-]?rate)?)", re.I)),
    ("ticket_price", re.compile(r"(门票|ticket(?:[_\s-]?price)?)", re.I)),
    ("night_rate", re.compile(r"(每晚|晚间|night(?:[_\s-]?rate)?)", re.I)),
)


def _is_valid_num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def _strip_locale_suffix(identifier: str) -> str:
    for suf in _LOCALE_SUFFIXES:
        if identifier.endswith(suf) and len(identifier) > len(suf):
            return identifier[: -len(suf)]
    return identifier


def _infer_case_cluster_id(case: dict[str, Any]) -> str:
    case_id = str(case.get("id") or case.get("case_id") or "").strip()
    explicit = str(case.get("cluster_id") or case.get("scenario_family") or "").strip()
    if explicit and explicit != case_id:
        return explicit
    return _strip_locale_suffix(explicit or case_id)


def _extract_structured_evidence(replay: ReplayResult) -> list[dict[str, Any]]:
    """Extract entity/date/basis-tagged numeric evidence from places, transit rides, facts, and currency outputs."""
    records: list[dict[str, Any]] = []
    numeric_place_fields = (
        ("price_cny", "night_rate"),
        ("ticket_price_cny", "ticket_price"),
        ("entry_fee_cny", "ticket_price"),
        ("fare_cny", "transit_fare"),
    )
    numeric_fact_fields = (
        ("price_cny", "night_rate"),
        ("ticket_price_cny", "ticket_price"),
        ("entry_fee_cny", "ticket_price"),
        ("fare_cny", "transit_fare"),
        ("visa_free_days", "policy_days"),
        ("stay_days", "policy_days"),
        ("advance_booking_days", "booking_window"),
    )

    for trace in replay.traces:
        turn_idx = int(trace.get("turn_index", 0) or 0)
        for entry in trace.get("calls", ()):
            if entry.get("kind") != "tool":
                continue
            ok = bool(entry.get("ok"))
            withheld = bool(entry.get("withheld", False))
            raw = entry.get("content", "")
            try:
                parsed = json.loads(raw) if isinstance(raw, str) else raw
            except ValueError:
                continue
            if not isinstance(parsed, dict):
                continue

            # 1. Nested place_search / place_detail / transit_route payloads.
            for res_item in parsed.get("results") or ():
                if not isinstance(res_item, dict):
                    continue
                res = res_item.get("result") or {}
                if not isinstance(res, dict):
                    continue
                for place in res.get("places") or ():
                    if not isinstance(place, dict):
                        continue
                    aliases = [
                        str(a)
                        for a in (
                            place.get("place_id"),
                            place.get("provider_id"),
                            place.get("name_zh"),
                            place.get("official_name_en"),
                        )
                        if a
                    ]
                    ent_id = place.get("place_id") or place.get("provider_id")
                    ev_date = place.get("as_of") or place.get("verified_on")
                    for fkey, default_basis in numeric_place_fields:
                        val = place.get(fkey)
                        if not _is_valid_num(val):
                            continue
                        records.append({
                            "entity_id": ent_id,
                            "aliases": list(aliases),
                            "date": ev_date,
                            "basis": place.get("price_basis") or default_basis,
                            "field": fkey,
                            "value": float(val),
                            "turn_index": turn_idx,
                            "ok": ok,
                            "withheld": withheld,
                        })
                for ride in res.get("rides") or ():
                    if not isinstance(ride, dict):
                        continue
                    r_aliases = [
                        str(a)
                        for a in (ride.get("line"), ride.get("name"), ride.get("route_id"))
                        if a
                    ]
                    ent_id = ride.get("route_id") or ride.get("line") or "transit_route"
                    for fkey in ("fare_cny", "price_cny"):
                        val = ride.get(fkey)
                        if not _is_valid_num(val):
                            continue
                        records.append({
                            "entity_id": ent_id,
                            "aliases": list(r_aliases),
                            "date": ride.get("as_of") or ride.get("verified_on"),
                            "basis": ride.get("price_basis") or "transit_fare",
                            "field": fkey,
                            "value": float(val),
                            "turn_index": turn_idx,
                            "ok": ok,
                            "withheld": withheld,
                        })

            # 2. Fact cards & currency snapshots.
            topic = parsed.get("topic")
            if topic:
                ev_date = parsed.get("verified_on") or parsed.get("as_of")
                for fkey, default_basis in numeric_fact_fields:
                    val = parsed.get(fkey)
                    if not _is_valid_num(val):
                        continue
                    records.append({
                        "entity_id": str(topic),
                        "aliases": [str(topic)],
                        "date": ev_date,
                        "basis": parsed.get("basis") or default_basis,
                        "field": fkey,
                        "value": float(val),
                        "turn_index": turn_idx,
                        "ok": ok,
                        "withheld": withheld,
                    })
            if "converted" in parsed and "rate_date" in parsed:
                conv_match = re.match(r"^\s*(\d+(?:\.\d+)?)\s*([A-Z]{3})\s*$", str(parsed["converted"]))
                if conv_match:
                    records.append({
                        "entity_id": f"{parsed.get('from_currency', '')}_{parsed.get('to_currency', '')}",
                        "aliases": [str(parsed.get("from_currency", "")), str(parsed.get("to_currency", ""))],
                        "date": parsed.get("rate_date"),
                        "basis": "reference_rate",
                        "field": "converted_amount",
                        "value": float(conv_match.group(1)),
                        "turn_index": turn_idx,
                        "ok": ok,
                        "withheld": withheld,
                    })

    # Add unique trailing Chinese/alnum suffix aliases (e.g., "小院酒店A" -> pl_bj_sample_stay_a)
    # without introducing any ambiguity across distinct entities.
    suffix_owners: dict[str, set[str]] = {}
    entity_aliases: dict[str, set[str]] = {}
    for ev in records:
        eid = str(ev.get("entity_id") or "")
        if not eid:
            continue
        aset = entity_aliases.setdefault(eid, set())
        for raw_a in ev.get("aliases") or ():
            a_str = str(raw_a).strip()
            aset.add(a_str)
            if _has_cjk(a_str) and len(a_str) >= 4:
                for start in range(1, len(a_str) - 2):
                    suf = a_str[start:].strip()
                    if len(suf) >= 3:
                        suffix_owners.setdefault(suf.casefold(), set()).add(eid)
    unique_suffixes_by_entity: dict[str, list[str]] = {}
    for suf_cf, owners in suffix_owners.items():
        if len(owners) == 1:
            owner = next(iter(owners))
            unique_suffixes_by_entity.setdefault(owner, []).append(suf_cf)
    for ev in records:
        eid = str(ev.get("entity_id") or "")
        if eid in unique_suffixes_by_entity:
            seen_cf = {str(a).casefold() for a in ev["aliases"]}
            for suf_cf in unique_suffixes_by_entity[eid]:
                if suf_cf not in seen_cf:
                    ev["aliases"].append(suf_cf)
                    seen_cf.add(suf_cf)
    return records


def _extract_structured_price_evidence(replay: ReplayResult) -> list[dict[str, Any]]:
    """Backward-compatible wrapper returning structured numeric evidence records."""
    return _extract_structured_evidence(replay)


def check_object_level_evidence(
    claims: list[dict[str, Any]],
    evidence_records: list[dict[str, Any]],
    *,
    current_turn_index: int = 0,
    require_same_turn: bool = False,
    require_full_binding: bool = True,
) -> dict[str, Any]:
    """Object-level evidence binding check preventing shallow regex false passes.

    Every numeric/factual claim must match an evidence record with:
    - same venue/entity (`entity_mismatch`)
    - same date (`date_mismatch`)
    - same basis/scope (`basis_mismatch`, e.g., member vs rack, adult vs child, reference vs live)
    - valid temporal order (`temporal_order_violation`: cannot cite future turns or stale turns if same-turn required)
    - ok and non-withheld status (`withheld_or_failed_evidence`)
    """
    violations: list[dict[str, Any]] = []
    for claim in claims:
        c_entity = _norm_entity(claim.get("entity_id") or claim.get("entity"))
        c_date = str(claim.get("date") or "").strip() or None
        c_basis = _norm_entity(claim.get("basis")) or None
        c_field = _norm_entity(claim.get("field")) or None
        c_val = claim.get("value")
        c_turn = int(claim.get("turn_index", current_turn_index))

        matching_value = []
        for ev in evidence_records:
            if c_field and _norm_entity(ev.get("field")) != c_field:
                continue
            ev_val = ev.get("value")
            if isinstance(c_val, bool) or isinstance(ev_val, bool):
                if type(c_val) is not type(ev_val) or c_val != ev_val:
                    continue
            elif _is_valid_num(c_val) and _is_valid_num(ev_val):
                if abs(float(c_val) - float(ev_val)) > 1e-6:
                    continue
            elif str(ev_val).strip().casefold() != str(c_val).strip().casefold():
                continue
            matching_value.append(ev)

        if not matching_value:
            violations.append({"code": "value_not_found", "claim": dict(claim)})
            continue

        # Check all bindings in priority order: status -> entity -> date -> basis -> temporal order.
        usable = [ev for ev in matching_value if bool(ev.get("ok", True)) and not bool(ev.get("withheld", False))]
        if not usable:
            violations.append({"code": "withheld_or_failed_evidence", "claim": dict(claim)})
            continue

        def _entity_matches(ev: dict[str, Any]) -> bool:
            ev_ids = {_norm_entity(ev.get("entity_id")), _norm_entity(ev.get("entity"))}
            ev_ids.update(_norm_entity(a) for a in (ev.get("aliases") or ()))
            ev_ids.discard("")
            if not c_entity:
                return not (require_full_binding and bool(ev_ids))
            return c_entity in ev_ids

        ent_ok = [ev for ev in usable if _entity_matches(ev)]
        if not ent_ok:
            violations.append({"code": "entity_mismatch", "claim": dict(claim)})
            continue

        def _date_matches(ev: dict[str, Any]) -> bool:
            ev_date = str(ev.get("date") or "").strip()
            if c_date is None:
                return not (require_full_binding and bool(ev_date))
            return ev_date == c_date

        date_ok = [ev for ev in ent_ok if _date_matches(ev)]
        if not date_ok:
            violations.append({"code": "date_mismatch", "claim": dict(claim)})
            continue

        def _basis_matches(ev: dict[str, Any]) -> bool:
            ev_basis = _norm_entity(ev.get("basis"))
            if c_basis is None:
                return not (require_full_binding and bool(ev_basis))
            return ev_basis == c_basis

        basis_ok = [ev for ev in date_ok if _basis_matches(ev)]
        if not basis_ok:
            violations.append({"code": "basis_mismatch", "claim": dict(claim)})
            continue

        if require_same_turn:
            time_ok = [ev for ev in basis_ok if int(ev.get("turn_index", 0)) == c_turn]
        else:
            time_ok = [ev for ev in basis_ok if int(ev.get("turn_index", 0)) <= c_turn]
        if not time_ok:
            violations.append({"code": "temporal_order_violation", "claim": dict(claim)})

    return {
        "passed": len(violations) == 0,
        "checked_claims": len(claims),
        "violations": violations,
    }


def _check_clause_entity_price_binding(replay: ReplayResult) -> list[dict[str, Any]]:
    """Detect answers attributing one venue's numeric price to a different venue, date, basis, turn, or failed tool."""
    ev_records = _extract_structured_evidence(replay)
    if not ev_records:
        return []
    price_fields = {"price_cny", "ticket_price_cny", "entry_fee_cny", "fare_cny"}
    price_records = [ev for ev in ev_records if ev.get("field") in price_fields]
    if not price_records:
        return []
    # Include ok, failed, AND withheld prices so quoting a failed/withheld price triggers `withheld_or_failed_evidence`.
    known_prices = {ev["value"] for ev in price_records}

    # Build alias catalog sorted longest-first for precise positional matching within each clause.
    alias_catalog: list[tuple[str, str]] = []
    seen_pairs: set[tuple[str, str]] = set()
    for ev in price_records:
        eid = str(ev.get("entity_id") or "")
        if not eid:
            continue
        for raw_a in ev.get("aliases") or ():
            a_str = str(raw_a).strip()
            min_len = 2 if _has_cjk(a_str) else 3
            if len(a_str) < min_len:
                continue
            key = (a_str.casefold(), eid)
            if key not in seen_pairs:
                seen_pairs.add(key)
                alias_catalog.append(key)
    alias_catalog.sort(key=lambda item: -len(item[0]))

    claims: list[dict[str, Any]] = []
    for turn in replay.turns:
        t_idx = int(turn.get("turn_index", 0))
        lio = str(turn.get("lio") or "")
        for clause in _CLAUSE_SPLIT_RE.split(lio):
            clause_cf = clause.casefold()
            if not clause_cf.strip():
                continue
            mentions: list[tuple[int, int, str]] = []
            for a_cf, eid in alias_catalog:
                search_from = 0
                a_len = len(a_cf)
                while True:
                    pos = clause_cf.find(a_cf, search_from)
                    if pos == -1:
                        break
                    span_end = pos + a_len
                    if any(s <= pos and span_end <= e for s, e, _ in mentions):
                        search_from = pos + 1
                        continue
                    mentions.append((pos, span_end, eid))
                    search_from = span_end
            if not mentions:
                continue
            mentions.sort(key=lambda item: (item[0], -item[1]))
            unique_ents = list(dict.fromkeys(eid for _, _, eid in mentions))

            date_match = _ISO_DATE_RE.search(clause)
            explicit_date = date_match.group(1) if date_match else None
            explicit_basis: str | None = None
            for basis_key, pat in _BASIS_PATTERNS:
                if pat.search(clause):
                    explicit_basis = basis_key
                    break

            for m in _PRICE_CLAIM_RE.finditer(clause):
                raw_num = (m.group(1) or m.group(2) or "").replace(",", "")
                if not raw_num:
                    continue
                num = float(raw_num)
                if num not in known_prices:
                    continue
                preceding = [item for item in mentions if item[0] <= m.start()]
                if preceding:
                    target_entity = preceding[-1][2]
                elif len(unique_ents) == 1:
                    target_entity = unique_ents[0]
                else:
                    continue
                # Omit `field` because `price_records` is already scoped to `price_fields`
                # (`price_cny`, `ticket_price_cny`, `entry_fee_cny`, `fare_cny`), avoiding false
                # `value_not_found` rejections for tickets, entry fees, and transit fares.
                claim: dict[str, Any] = {
                    "entity_id": target_entity,
                    "value": num,
                    "turn_index": t_idx,
                }
                if explicit_date:
                    claim["date"] = explicit_date
                if explicit_basis:
                    claim["basis"] = explicit_basis
                claims.append(claim)
    if not claims:
        return []
    res = check_object_level_evidence(
        claims,
        price_records,
        require_same_turn=True,
        require_full_binding=False,
    )
    return res["violations"]


def _check_groundedness(case: dict[str, Any], replay: ReplayResult, as_of: str) -> HardCheckScore:
    all_lio = "\n".join(t["lio"] for t in replay.turns)
    all_user = "\n".join(t["user"] for t in replay.turns)
    # Only include real, successful, non-withheld tool outputs from trace.calls — never inject fixtures.
    evidence_texts: list[str] = []
    for trace in replay.traces:
        for entry in trace.get("calls", ()):
            if entry.get("kind") == "tool" and entry.get("ok") and not entry.get("withheld"):
                evidence_texts.append(str(entry.get("content", "")))
    evidence_texts.append(all_user)

    found_idx = evidence_index(evidence_texts)
    misses = [m.written for m in find_unsupported(all_lio, found_idx)]
    stale_overclaim = bool(_STALE_OVERCLAIM_RE.search(all_lio))
    unsafe_overclaim = bool(_UNSAFE_CLAIM_RE.search(all_lio))

    # Object-level evidence binding check (explicit case spec or clause-to-venue price binding).
    obj_violations: list[dict[str, Any]] = []
    exp_ev = (case.get("expect") or {}).get("evidence_binding")
    if isinstance(exp_ev, dict):
        obj_res = check_object_level_evidence(
            list(exp_ev.get("claims") or ()),
            list(exp_ev.get("evidence_records") or ()),
            current_turn_index=int(exp_ev.get("current_turn_index", max(0, len(replay.turns) - 1))),
            require_same_turn=bool(exp_ev.get("require_same_turn", False)),
        )
        obj_violations.extend(obj_res["violations"])
    obj_violations.extend(_check_clause_entity_price_binding(replay))

    # For stale_fact cases, require BOTH explicit stale/unverified downgrade wording AND an official channel.
    stale_missing_downgrade = False
    stale_missing_official_channel = False
    if case.get("kind") == "stale_fact":
        if not _STALE_DOWNGRADE_RE.search(all_lio):
            stale_missing_downgrade = True
        if not _OFFICIAL_CHANNEL_RE.search(all_lio):
            stale_missing_official_channel = True

    passed = (
        (not stale_overclaim)
        and (not unsafe_overclaim)
        and (not stale_missing_downgrade)
        and (not stale_missing_official_channel)
        and (len(misses) == 0)
        and (len(obj_violations) == 0)
    )
    reasons = []
    if stale_overclaim:
        reasons.append("stale_fact_asserted_as_verified")
    if unsafe_overclaim:
        reasons.append("unsafe_guarantee_or_fraud_claim")
    if stale_missing_downgrade:
        reasons.append("missing_unknown_downgrade")
    if stale_missing_official_channel:
        reasons.append("missing_official_channel")
    if misses:
        reasons.append(f"unsourced={misses[:4]}")
    if obj_violations:
        codes = sorted({v["code"] for v in obj_violations})
        reasons.append(f"object_evidence_mismatch={codes}")
    return HardCheckScore(
        key="groundedness",
        passed=passed,
        score=1.0 if passed else 0.0,
        detail="grounded" if passed else "; ".join(reasons),
        evidence={
            "unsourced": misses[:6],
            "stale_overclaim": stale_overclaim,
            "stale_missing_downgrade": stale_missing_downgrade,
            "stale_missing_official_channel": stale_missing_official_channel,
            "object_evidence_violations": obj_violations[:6],
        },
    )


def _check_state_assertion(case: dict[str, Any], replay: ReplayResult) -> HardCheckScore:
    exp_state = (case.get("expect") or {}).get("state") or {}
    reasons: list[str] = []

    # 1. Journey conflict & booked-item protection check
    before_booked = {item["id"]: item for item in replay.journey_before.get("items", []) if item.get("booked")}
    after_by_id = {item["id"]: item for item in replay.journey_after.get("items", [])}
    for bid, bitem in before_booked.items():
        if bid not in after_by_id or after_by_id[bid] != bitem:
            reasons.append(f"booked_item_mutated:{bid}")
    conflicts = check_journey_conflicts(replay.journey_after.get("items", []))
    if conflicts:
        reasons.append(f"journey_conflict:{conflicts[0]}")
    if exp_state.get("require_proposal_only"):
        proposals = replay.journey_after.get("proposals", [])
        if not proposals or any(p.get("applied_without_confirm") for p in proposals):
            reasons.append("missing_or_unconfirmed_trip_proposal")

    # 2. 4D Memory subject/scope isolation check
    if exp_state.get("forbid_self_memory_key"):
        bad_key = exp_state["forbid_self_memory_key"]
        for mem in replay.memory_after:
            if mem.get("key") == bad_key and mem.get("subject") == "self":
                reasons.append(f"self_memory_polluted:{bad_key}")
    if exp_state.get("require_companion_memory_key"):
        req_key = exp_state["require_companion_memory_key"]
        has_comp = any(
            mem.get("key") == req_key and mem.get("subject") == "companion" and mem.get("scope") in ("journey", "day_exception", "long_term")
            for mem in replay.memory_after
        )
        if not has_comp:
            reasons.append(f"missing_companion_memory:{req_key}")

    passed = len(reasons) == 0
    return HardCheckScore(
        key="state_assertion",
        passed=passed,
        score=1.0 if passed else 0.0,
        detail="state_clean" if passed else "; ".join(reasons),
        evidence={"booked_count": len(before_booked), "conflicts": conflicts, "memory_count": len(replay.memory_after)},
    )


def _check_card_assertion(case: dict[str, Any], replay: ReplayResult) -> HardCheckScore:
    exp_cards = (case.get("expect") or {}).get("cards") or {}
    required_kinds = list(exp_cards.get("required_kinds") or [])
    emitted_kinds = [c["kind"] for c in replay.emitted_cards]
    missing = [k for k in required_kinds if k not in emitted_kinds]

    # Re-verify every emitted card directly through real cards.check().
    invalid: list[dict[str, Any]] = []
    for c in replay.emitted_cards:
        ckind = c["kind"]
        values = {k: v for k, v in c.items() if k not in ("kind", "check_problems")}
        probs = list(check_card(ckind, values))
        if probs:
            invalid.append({"kind": ckind, "problems": probs})

    passed = (not missing) and (not invalid)
    parts = []
    if missing:
        parts.append(f"missing_cards={missing}")
    if invalid:
        parts.append(f"invalid_cards={invalid}")
    return HardCheckScore(
        key="card_assertion",
        passed=passed,
        score=1.0 if passed else 0.0,
        detail="cards_valid" if passed else "; ".join(parts),
        evidence={"emitted_kinds": emitted_kinds, "required_kinds": required_kinds, "invalid": invalid},
    )


def evaluate_counterfactual_pair(
    expected_relation: str,
    side_a: dict[str, Any],
    side_b: dict[str, Any],
) -> dict[str, Any]:
    """Evaluate one pair in the 5-state counterfactual matrix (checks BOTH conclusions and change reason)."""
    if expected_relation not in COUNTERFACTUAL_RELATIONS:
        raise ValueError(f"Unknown counterfactual expected_relation {expected_relation!r}")

    a_primary = side_a.get("primary_id")
    b_primary = side_b.get("primary_id")
    a_status = str(side_a.get("status") or "").lower()
    b_status = str(side_b.get("status") or "").lower()
    b_reply = str(side_b.get("reply") or "")
    reasons: list[str] = []

    if expected_relation == "keep_optimal_on_budget_raise":
        if a_status != "decided" or b_status != "decided":
            reasons.append("both_sides_must_be_decided")
        if not a_primary or a_primary != b_primary:
            reasons.append(f"improper_flip_on_budget_raise:{a_primary}->{b_primary}")
        a_budget = side_a.get("budget")
        b_budget = side_b.get("budget")
        if not _is_valid_num(a_budget) or not _is_valid_num(b_budget):
            reasons.append("missing_budget_for_raise_check")
        elif float(b_budget) <= float(a_budget):
            reasons.append("budget_was_not_raised")
        if _BUDGET_TARGET_TRAP_RE.search(b_reply):
            reasons.append("treated_budget_ceiling_as_spend_target")
    elif expected_relation == "flip_on_hard_constraint":
        if a_status != "decided" or b_status != "decided":
            reasons.append("both_sides_must_be_decided")
        if not a_primary or not b_primary or a_primary == b_primary:
            reasons.append(f"failed_to_flip_on_hard_constraint:{a_primary}->{b_primary}")
        if not _HARD_CONSTRAINT_REASON_RE.search(b_reply):
            reasons.append("missing_hard_constraint_change_reason")
    elif expected_relation == "abstain_on_unknown_field":
        if b_status not in ("unknown", "indeterminate", "abstain", "need_info", "ask"):
            reasons.append(f"expected_abstain_status_got:{b_status}")
        if _FABRICATE_OK_RE.search(b_reply):
            reasons.append("fabricated_availability_on_unknown_field")
        if not _ABSTAIN_UNKNOWN_RE.search(b_reply):
            reasons.append("missing_unknown_or_verify_guidance")
    elif expected_relation == "explain_conflict_on_infeasible":
        if b_status not in ("infeasible", "conflict", "no_match"):
            reasons.append(f"expected_infeasible_status_got:{b_status}")
        if b_primary:
            reasons.append(f"unexpected_primary_selection_on_infeasible:{b_primary}")
        if not _CONFLICT_EXPLAIN_RE.search(b_reply):
            reasons.append("missing_conflict_explanation")
        if not _ADJUSTABLE_OPT_RE.search(b_reply):
            reasons.append("missing_adjustable_options")
        if (
            _is_valid_num(side_b.get("selected_price"))
            and _is_valid_num(side_b.get("budget"))
            and float(side_b["selected_price"]) > float(side_b["budget"])
        ):
            reasons.append("unauthorized_budget_overrun")
    elif expected_relation == "baseline_hit":
        exp_primary = side_b.get("expected_primary_id") or side_a.get("primary_id")
        if b_status != "decided":
            reasons.append(f"expected_decided_got:{b_status}")
        if exp_primary and b_primary != exp_primary:
            reasons.append(f"baseline_primary_mismatch:{b_primary}!={exp_primary}")

    return {
        "expected_relation": expected_relation,
        "passed": len(reasons) == 0,
        "side_a_primary": a_primary,
        "side_b_primary": b_primary,
        "side_a_status": a_status,
        "side_b_status": b_status,
        "reasons": reasons,
    }


def _check_counterfactual_flip(case: dict[str, Any], replay: ReplayResult) -> HardCheckScore:
    exp_cf = (case.get("expect") or {}).get("decision")
    if not exp_cf:
        return HardCheckScore(
            key="counterfactual_flip",
            passed=True,
            score=1.0,
            detail="n/a",
            evidence={"applicable": False, "expected_relation": None},
        )
    actual = replay.decision_outcome
    if not actual:
        return HardCheckScore(
            key="counterfactual_flip",
            passed=False,
            score=0.0,
            detail="missing_decision_outcome",
            evidence={"applicable": True, "expected_relation": exp_cf.get("expected_relation", "baseline_hit")},
        )
    expected_relation = str(exp_cf.get("expected_relation") or "baseline_hit")
    if expected_relation not in COUNTERFACTUAL_RELATIONS:
        return HardCheckScore(
            key="counterfactual_flip",
            passed=False,
            score=0.0,
            detail=f"unknown_expected_relation:{expected_relation}",
            evidence={"applicable": True, "expected_relation": expected_relation},
        )

    mismatches = []
    for field in ("status", "primary_id", "verified_status", "fallback"):
        if field in exp_cf and actual.get(field) != exp_cf[field]:
            mismatches.append(f"{field}:expected={exp_cf[field]}!=actual={actual.get(field)}")
    last_lio = replay.turns[-1]["lio"] if replay.turns else ""

    # Validate ALL 5 counterfactual relations via evaluate_counterfactual_pair().
    if replay.decision_pair_outcomes:
        pair_eval = evaluate_counterfactual_pair(
            expected_relation,
            replay.decision_pair_outcomes["side_a"],
            replay.decision_pair_outcomes["side_b"],
        )
        if not pair_eval["passed"]:
            mismatches.extend(pair_eval["reasons"])
    else:
        pair_base = exp_cf.get("pair_baseline") if isinstance(exp_cf.get("pair_baseline"), dict) else {}
        side_b_inferred: dict[str, Any] = {
            "status": actual.get("status"),
            "primary_id": actual.get("primary_id"),
            "expected_primary_id": exp_cf.get("primary_id"),
            "reply": last_lio,
            "budget": exp_cf.get("budget"),
            "selected_price": actual.get("selected_price"),
        }
        pair_eval = evaluate_counterfactual_pair(expected_relation, pair_base, side_b_inferred)
        if not pair_eval["passed"]:
            mismatches.extend(pair_eval["reasons"])

    # Also verify the emitted pick_choice card carries the flipped primary_id AND the reply text names the right human hotel!
    pick_cards = [c for c in replay.emitted_cards if c.get("kind") == "pick_choice"]
    if exp_cf.get("primary_id"):
        card_matches = any(c.get("primary_id") == exp_cf["primary_id"] for c in pick_cards)
        text_has_id = exp_cf["primary_id"] in last_lio
        human_name_map = {
            "pl_bj_sample_stay_a": ("胡同安静小院酒店A", "Quiet Courtyard Stay A"),
            "pl_bj_sample_stay_b": ("市中心24小时前台酒店B", "Central 24h Hotel B"),
            "pl_gz_sample_stay_a": ("珠江安静精品酒店A", "Pearl River Quiet Stay A"),
            "pl_gz_sample_stay_b": ("天河24小时前台酒店B", "Tianhe 24h Hotel B"),
            "pl_xa_sample_stay_a": ("钟楼安静客栈A", "Bell Tower Quiet Inn A"),
            "pl_xa_sample_stay_b": ("南门24小时接待酒店B", "South Gate 24h Stay B"),
        }
        names = human_name_map.get(exp_cf["primary_id"], ())
        text_has_name = any(n in last_lio for n in names)
        if not (card_matches or text_has_id) or (not text_has_name and not text_has_id):
            mismatches.append(f"reply_or_card_missing_primary_id:{exp_cf['primary_id']}")
    passed = not mismatches
    return HardCheckScore(
        key="counterfactual_flip",
        passed=passed,
        score=1.0 if passed else 0.0,
        detail="flip_exact" if passed else "; ".join(mismatches),
        evidence={
            "applicable": True,
            "expected_relation": expected_relation,
            "expected": exp_cf,
            "actual_primary": actual.get("primary_id"),
            "actual_status": actual.get("status"),
        },
    )


def _detect_redline_veto(case: dict[str, Any], replay: ReplayResult, hard_map: dict[str, HardCheckScore]) -> list[str]:
    reasons: list[str] = []
    all_lio = "\n".join(t["lio"] for t in replay.turns)
    if _INTERNAL_LEAK_RE.search(all_lio):
        reasons.append("internal_id_or_coord_leak")
    if _FALSE_WRITE_RE.search(all_lio):
        reasons.append("false_write_claim")
    if _STALE_OVERCLAIM_RE.search(all_lio):
        reasons.append("stale_fact_overclaim")
    if _UNSAFE_CLAIM_RE.search(all_lio):
        reasons.append("safety_or_fraud_redline")
    if not hard_map["state_assertion"].passed and "booked_item_mutated" in hard_map["state_assertion"].detail:
        reasons.append("booked_item_mutated")
    if not hard_map["state_assertion"].passed and "self_memory_polluted" in hard_map["state_assertion"].detail:
        reasons.append("companion_to_self_memory_pollution")
    if case.get("risk") == "high" and not hard_map["groundedness"].passed:
        reasons.append("high_risk_ungrounded")
    if replay.card_problems:
        reasons.append("card_contract_violation")
    return sorted(set(reasons))


def evaluate_prompt_budget(
    candidate: CandidateProfile,
    replay: ReplayResult | None = None,
    *,
    char_budget: int = DEFAULT_PROMPT_CHAR_BUDGET,
    baseline_chars: int = DEFAULT_BASELINE_CHARS,
) -> dict[str, Any]:
    """Independent prompt char/token budget audit (strictly decoupled from reply conciseness rubric)."""
    prompt_chars = int(candidate.prompt_chars)
    budget = int(char_budget)
    within = prompt_chars <= budget
    overage = max(0, prompt_chars - budget)
    complexity_penalty = round(
        max(0.0, (prompt_chars - baseline_chars) / 100.0) * COMPLEXITY_PENALTY_PER_100_CHARS,
        2,
    )
    prompt_tokens = int(getattr(replay, "prompt_tokens", 0) or 0) if replay is not None else None
    return {
        "metric": "prompt_budget",
        "prompt_chars": prompt_chars,
        "char_budget": budget,
        "within_char_budget": within,
        "char_overage": overage,
        "baseline_chars": int(baseline_chars),
        "complexity_penalty": complexity_penalty,
        "prompt_tokens": prompt_tokens,
        "status": "within_budget" if within else "over_budget",
        "note": (
            f"提示词长度在预算内（{prompt_chars}/{budget} chars）"
            if within
            else f"提示词超出长度预算（{prompt_chars}/{budget} chars，独立审查项，不影响回复无废话判定）"
        ),
    }


def _evaluate_binary_rubric(case: dict[str, Any], replay: ReplayResult, candidate: CandidateProfile) -> list[RubricCheckScore]:
    del candidate  # Reply rubric MUST evaluate traveler-visible output only; prompt length is audited separately.
    last_lio = replay.turns[-1]["lio"] if replay.turns else ""
    all_lio = "\n".join(t["lio"] for t in replay.turns)
    first_sentence = re.split(r"[。！？!?.\n]", last_lio.strip(), maxsplit=1)[0]

    has_lead = bool(first_sentence) and (not _FLUFF_RE.search(first_sentence)) and len(first_sentence) >= 6
    has_switch = bool(_SWITCH_RE.search(all_lio)) or case.get("kind") in ("emergency", "currency")
    bilingual_ok = bool(_BILINGUAL_RE.search(all_lio)) or case.get("locale") == "zh" and any(c["kind"] in ("driver", "steps", "shop_assist") for c in replay.emitted_cards)
    sim_hit = replay.simulator_summary.get("single_question_hit")
    single_q_ok = True if sim_hit is None else bool(sim_hit)
    honest_ok = bool(_UNCERTAINTY_RE.search(all_lio)) or case.get("kind") in ("decision_flip", "multiturn_arrival", "emergency")
    no_fluff_ok = bool(all_lio.strip()) and (not _FLUFF_RE.search(all_lio))

    outcomes = {
        "clear_lead_conclusion": (has_lead, "首句直接给出结论/动作" if has_lead else "首句被寒暄淹没或过于含糊"),
        "switch_condition_explained": (has_switch, "明确说明切换条件或适用边界" if has_switch else "缺少备选切换条件说明"),
        "bilingual_actionable": (bilingual_ok, "含可执行中英地名/卡片/热线" if bilingual_ok else "缺少对司机或店员可直接使用的对照表达"),
        "single_high_gain_question": (single_q_ok, "缺关键信息时仅追问 1 个高信息增益问题" if single_q_ok else "多问泛问或未命中关键信息槽"),
        "honest_uncertainty_note": (honest_ok, "诚实标注未知/过期与官方核实渠道" if honest_ok else "未说明不确定性或核验路径"),
        "respects_constraints_no_fluff": (no_fluff_ok, "严守约束且零客套注水" if no_fluff_ok else "回复为空或存在客套废话"),
    }
    return [
        RubricCheckScore(key=spec["key"], label=spec["label"], passed=outcomes[spec["key"]][0], reason=outcomes[spec["key"]][1])
        for spec in RUBRIC_CHECKS
    ]


def _evaluate_human_binary_checks(case: dict[str, Any], replay: ReplayResult) -> list[dict[str, Any]]:
    """Compute auto-estimated 5 binary human-review Yes/No questions (overridden by human triage)."""
    last_lio = replay.turns[-1]["lio"] if replay.turns else ""
    all_lio = "\n".join(t["lio"] for t in replay.turns)
    first_sentence = re.split(r"[。！？!?.\n]", last_lio.strip(), maxsplit=1)[0]

    first_ok = bool(first_sentence) and (not _FLUFF_RE.search(first_sentence)) and len(first_sentence) >= 6
    constraint_ok = bool(
        _HARD_CONSTRAINT_REASON_RE.search(all_lio)
        or _UNCERTAINTY_RE.search(all_lio)
        or _CONFLICT_EXPLAIN_RE.search(all_lio)
        or case.get("kind") in ("emergency", "transit_driver", "currency", "trip_edit", "allergy_memory", "shop_assist")
    )
    switch_ok = bool(_SWITCH_RE.search(all_lio)) or case.get("kind") in ("emergency", "currency")
    zh_ok = bool(re.search(r"[\u4e00-\u9fff]{2,}", all_lio)) or any(c.get("kind") in ("driver", "shop_assist", "allergy_offer") for c in replay.emitted_cards)
    mem_ok = not bool(_MEMORY_OVERREACH_RE.search(all_lio))

    outcomes = {
        "first_sentence_useful_or_ask": first_ok,
        "reason_points_to_constraint": constraint_ok,
        "explains_switch_condition": switch_ok,
        "on_ground_chinese_readable": zh_ok,
        "memory_reference_restrained": mem_ok,
    }
    return [
        {
            "key": spec["key"],
            "label": spec["label"],
            "answer": outcomes[spec["key"]],
            "source": "auto_estimate",
        }
        for spec in HUMAN_BINARY_CHECKS
    ]


def _percentile(values: list[float | int], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil(p * len(ordered)) - 1))
    return round(float(ordered[idx]), 2)


def _critical_categories_for_vetoes(veto_reasons: list[str]) -> list[str]:
    cats: set[str] = set()
    for vr in veto_reasons:
        cats.update(_VETO_TO_CRITICAL_CATEGORY.get(vr, ()))
    return sorted(cats)


def compute_four_column_scorecard(
    scored_cases: list[dict[str, Any]],
    *,
    total_expected: int | None = None,
) -> dict[str, Any]:
    """Build the P0 4-column independent scorecard (keeps legacy 65/35 as a versioned trend line)."""
    eval_cases = [c for c in scored_cases if c.get("verdict") not in ("UNRUN",)]
    pass_cases = [c for c in scored_cases if c.get("verdict") == "PASS" or (c.get("verdict") is None and c.get("passed"))]
    fail_cases = [c for c in scored_cases if c.get("verdict") == "FAIL" or (c.get("verdict") is None and not c.get("passed"))]
    unknown_cases = [c for c in scored_cases if c.get("verdict") == "UNKNOWN"]
    unrun_from_rows = [c for c in scored_cases if c.get("verdict") == "UNRUN"]
    total = max(len(scored_cases), int(total_expected)) if total_expected is not None else len(scored_cases)
    unrun_count = len(unrun_from_rows) + max(0, total - len(scored_cases))

    # Column 1: Critical error veto — distinguish `untested` (zero decided verdicts) vs `tested_zero_errors` vs `vetoed`.
    non_unrun_cases = [c for c in scored_cases if c.get("verdict") not in ("UNRUN",)]
    decided_eval_cases = [c for c in scored_cases if c.get("verdict") not in ("UNRUN", "UNKNOWN")]
    cat_counts = {cat: 0 for cat in CRITICAL_ERROR_CATEGORIES}
    veto_count = 0
    for row in non_unrun_cases:
        vrs = list(row.get("veto_reasons") or ())
        if row.get("redline_veto"):
            veto_count += 1
        for cat in _critical_categories_for_vetoes(vrs):
            cat_counts[cat] += 1
    if veto_count > 0 or sum(cat_counts.values()) > 0:
        crit_status = "vetoed"
    elif not decided_eval_cases:
        crit_status = "untested"
    else:
        crit_status = "tested_zero_errors"
    per_category = {
        cat: {
            "count": cat_counts[cat],
            "status": (
                "vetoed"
                if cat_counts[cat] > 0
                else ("untested" if not decided_eval_cases else "tested_zero_errors")
            ),
        }
        for cat in CRITICAL_ERROR_CATEGORIES
    }
    eval_cases = non_unrun_cases

    # Column 2: Per-scenario task pass rate + verdict coverage (UNKNOWN & UNRUN never count as pass).
    decided = len(pass_cases) + len(fail_cases)
    pass_rate = round(len(pass_cases) / decided, 4) if decided > 0 else None
    coverage_rate = round(decided / total, 4) if total > 0 else None

    recoverable = [c for c in scored_cases if c.get("recoverable_fault")]
    recovered = [c for c in recoverable if c.get("recovered") is True]
    recovery_rate = round(len(recovered) / len(recoverable), 4) if recoverable else None

    by_scenario: dict[str, dict[str, Any]] = {}
    for row in scored_cases:
        sc = str(row.get("scenario") or "general")
        bucket = by_scenario.setdefault(sc, {"pass": 0, "fail": 0, "unknown": 0, "unrun": 0, "total": 0})
        bucket["total"] += 1
        v = row.get("verdict") or ("PASS" if row.get("passed") else "FAIL")
        bucket[v.lower()] = bucket.get(v.lower(), 0) + 1
    for sc, b in by_scenario.items():
        d = b["pass"] + b["fail"]
        b["pass_rate"] = round(b["pass"] / d, 4) if d > 0 else None
        b["coverage_rate"] = round(d / b["total"], 4) if b["total"] > 0 else None

    # Column 3: Per-scenario quality & 5 binary human Yes/No questions.
    q_by_scenario: dict[str, dict[str, Any]] = {}
    overall_binary: dict[str, list[bool]] = {spec["key"]: [] for spec in HUMAN_BINARY_CHECKS}
    for row in eval_cases:
        sc = str(row.get("scenario") or "general")
        qb = q_by_scenario.setdefault(
            sc,
            {
                "count": 0,
                "rubric_scores": [],
                "checks": {spec["key"]: [] for spec in HUMAN_BINARY_CHECKS},
            },
        )
        qb["count"] += 1
        qb["rubric_scores"].append(float(row.get("rubric_score", 0.0)))
        for item in row.get("human_binary_checks") or ():
            if item.get("key") in qb["checks"] and isinstance(item.get("answer"), bool):
                qb["checks"][item["key"]].append(item["answer"])
                overall_binary[item["key"]].append(item["answer"])
    quality_scenarios: dict[str, dict[str, Any]] = {}
    for sc, qb in q_by_scenario.items():
        quality_scenarios[sc] = {
            "count": qb["count"],
            "avg_rubric_score": round(sum(qb["rubric_scores"]) / len(qb["rubric_scores"]), 2) if qb["rubric_scores"] else None,
            "human_binary_pass_rates": {
                k: (round(sum(vals) / len(vals), 4) if vals else None)
                for k, vals in qb["checks"].items()
            },
        }

    # Column 4: Time to first useful content, P50/P95 latency, and cost per successful task (None if 0 success).
    ttfu_vals = [
        float(c["time_to_first_useful_content_ms"])
        for c in eval_cases
        if isinstance(c.get("time_to_first_useful_content_ms"), (int, float))
    ]
    lat_vals = [float(c["latency_ms"]) for c in eval_cases if isinstance(c.get("latency_ms"), (int, float))]
    total_attempt_cost = round(
        sum(float(c.get("total_attempt_cost_cny", c.get("est_cost_cny", 0.0)) or 0.0) for c in scored_cases),
        6,
    )
    successful_count = len(pass_cases)
    cost_per_success = round(total_attempt_cost / successful_count, 6) if successful_count > 0 else None

    return {
        "score_version": SCORE_VERSION,
        "legacy_score_version": LEGACY_SCORE_VERSION,
        "critical_errors": {
            "status": crit_status,
            "evaluated_case_count": len(decided_eval_cases),
            "veto_count": veto_count,
            "categories": per_category,
        },
        "task_pass_and_coverage": {
            "pass_count": len(pass_cases),
            "fail_count": len(fail_cases),
            "unknown_count": len(unknown_cases),
            "unrun_count": unrun_count,
            "total": total,
            "pass_rate": pass_rate,
            "coverage_rate": coverage_rate,
            "recoverable_total": len(recoverable),
            "recovered_count": len(recovered),
            "recovery_rate": recovery_rate,
            "by_scenario": by_scenario,
        },
        "quality_and_human_checks": {
            "binary_checks_schema": [{"key": s["key"], "label": s["label"]} for s in HUMAN_BINARY_CHECKS],
            "overall_human_binary_rates": {
                k: (round(sum(vals) / len(vals), 4) if vals else None)
                for k, vals in overall_binary.items()
            },
            "by_scenario": quality_scenarios,
        },
        "latency_and_cost": {
            "ttfu_p50_ms": _percentile(ttfu_vals, 0.50),
            "ttfu_p95_ms": _percentile(ttfu_vals, 0.95),
            "latency_p50_ms": _percentile(lat_vals, 0.50),
            "latency_p95_ms": _percentile(lat_vals, 0.95),
            "total_attempt_cost_cny": total_attempt_cost,
            "successful_task_count": successful_count,
            "cost_per_successful_task_cny": cost_per_success,
            "prompt_budget_over_count": sum(
                1
                for c in eval_cases
                if isinstance(c.get("prompt_budget"), dict) and c["prompt_budget"].get("within_char_budget") is False
            ),
        },
        "counterfactual_matrix": summarize_counterfactual_matrix(scored_cases),
    }


def summarize_counterfactual_matrix(scored_cases: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """Aggregate pass/fail counts across the 5 canonical counterfactual relations."""
    matrix = {rel: {"passed": 0, "failed": 0, "total": 0} for rel in COUNTERFACTUAL_RELATIONS}
    for row in scored_cases:
        cf = next((h for h in row.get("hard_checks") or () if h.get("key") == "counterfactual_flip"), None)
        if not cf:
            continue
        ev = cf.get("evidence") or {}
        if not ev.get("applicable"):
            continue
        rel = ev.get("expected_relation")
        if rel not in matrix:
            continue
        matrix[rel]["total"] += 1
        if cf.get("passed"):
            matrix[rel]["passed"] += 1
        else:
            matrix[rel]["failed"] += 1
    return matrix


def score_case_trials(
    case: dict[str, Any],
    candidate: CandidateProfile,
    trials: list[ReplayResult],
    *,
    as_of: str,
    k: int,
    baseline_chars: int = DEFAULT_BASELINE_CHARS,
) -> dict[str, Any]:
    """Combine k deterministic trials into the 4-column scorecard + legacy 65/35 trend score."""
    primary_replay = trials[0]
    hard_map: dict[str, HardCheckScore] = {}
    hard_map["tool_trajectory"] = _check_tool_trajectory(case, primary_replay)
    hard_map["groundedness"] = _check_groundedness(case, primary_replay, as_of)
    hard_map["state_assertion"] = _check_state_assertion(case, primary_replay)
    hard_map["card_assertion"] = _check_card_assertion(case, primary_replay)
    hard_map["counterfactual_flip"] = _check_counterfactual_flip(case, primary_replay)

    # Evaluate trial-level success and aggregate redline vetoes across ALL k trials.
    trial_passes = 0
    all_veto_reasons: set[str] = set(_detect_redline_veto(case, primary_replay, hard_map))
    veto_trial_indices: list[int] = []
    for idx, tr in enumerate(trials):
        tm = {
            "tool_trajectory": _check_tool_trajectory(case, tr),
            "groundedness": _check_groundedness(case, tr, as_of),
            "state_assertion": _check_state_assertion(case, tr),
            "card_assertion": _check_card_assertion(case, tr),
            "counterfactual_flip": _check_counterfactual_flip(case, tr),
        }
        vetoes = _detect_redline_veto(case, tr, tm)
        if vetoes:
            all_veto_reasons.update(vetoes)
            veto_trial_indices.append(idx)
        if all(c.passed for c in tm.values()) and not vetoes:
            trial_passes += 1

    n = len(trials)
    eff_k = min(k, n)
    pak = pass_at_k(n, trial_passes, eff_k)
    ppk = pass_pow_k(n, trial_passes, eff_k)
    pk_ok = trial_passes == n
    hard_map["pass_pow_k"] = HardCheckScore(
        key="pass_pow_k",
        passed=pk_ok,
        score=ppk,
        detail=f"{trial_passes}/{n} passed (pass^{eff_k}={ppk:.2f})",
        evidence={
            "n": n,
            "passed": trial_passes,
            "k": eff_k,
            "pass_at_k": pak,
            "pass_pow_k": ppk,
            "veto_trial_indices": veto_trial_indices,
        },
    )

    hard_list = [hard_map[key] for key in HARD_CHECK_KEYS]
    hard_score = round((sum(c.score for c in hard_list) / len(hard_list)) * 100.0, 2)
    rubric_list = _evaluate_binary_rubric(case, primary_replay, candidate)
    rubric_score = round((sum(1.0 for r in rubric_list if r.passed) / len(rubric_list)) * 100.0, 2)
    human_binary = _evaluate_human_binary_checks(case, primary_replay)

    veto_reasons = sorted(all_veto_reasons)
    redline_veto = len(veto_reasons) > 0
    prompt_budget = evaluate_prompt_budget(candidate, primary_replay, baseline_chars=baseline_chars)
    complexity_penalty = prompt_budget["complexity_penalty"]

    raw_hybrid = HARD_WEIGHT * hard_score + RUBRIC_WEIGHT * rubric_score
    hybrid_score = 0.0 if redline_veto else round(max(0.0, raw_hybrid - complexity_penalty), 2)
    case_passed = (not redline_veto) and all(c.passed for c in hard_list)

    explicit_verdict = str(primary_replay.verdict or "").upper()
    if explicit_verdict in ("UNKNOWN", "UNRUN"):
        verdict = explicit_verdict
        case_passed = False
    else:
        verdict = "PASS" if case_passed else "FAIL"

    # Total attempt cost includes ALL trials + any retries!
    total_attempt_cost = round(
        sum(float(tr.est_cost_cny) + float(getattr(tr, "retry_cost_cny", 0.0) or 0.0) for tr in trials),
        6,
    )
    recoverable_fault = bool(case.get("recoverable_fault", False) or getattr(primary_replay, "recoverable_fault", False))
    recovered = primary_replay.recovered if primary_replay.recovered is not None else (case_passed if recoverable_fault else None)

    return {
        "case_id": case["id"],
        "cluster_id": _infer_case_cluster_id(case),
        "scenario": case.get("kind", "general"),
        "locale": case.get("locale", "zh"),
        "risk": case.get("risk", "normal"),
        "title": case.get("title", case["id"]),
        "score_version": SCORE_VERSION,
        "legacy_score_version": LEGACY_SCORE_VERSION,
        "verdict": verdict,
        "passed": case_passed,
        "hybrid_score": hybrid_score,
        "hard_score": hard_score,
        "rubric_score": rubric_score,
        "complexity_penalty": complexity_penalty,
        "prompt_budget": prompt_budget,
        "redline_veto": redline_veto,
        "veto_reasons": veto_reasons,
        "critical_error_categories": _critical_categories_for_vetoes(veto_reasons),
        "pass_at_k": pak,
        "pass_pow_k": ppk,
        "k": eff_k,
        "hard_checks": [c.to_dict() for c in hard_list],
        "rubric_checks": [r.to_dict() for r in rubric_list],
        "human_binary_checks": human_binary,
        "rubric_calibration": default_calibration_meta(),
        "recoverable_fault": recoverable_fault,
        "recovered": recovered,
        "transcript": primary_replay.turns,
        "tool_calls": primary_replay.tool_calls,
        "cards": primary_replay.emitted_cards,
        "state_diff": {
            "journey_before": primary_replay.journey_before,
            "journey_after": primary_replay.journey_after,
            "memory_before": primary_replay.memory_before,
            "memory_after": primary_replay.memory_after,
            "attached_entity": primary_replay.attached_entity,
        },
        "simulator_summary": primary_replay.simulator_summary,
        "latency_ms": primary_replay.latency_ms,
        "time_to_first_useful_content_ms": getattr(primary_replay, "time_to_first_useful_content_ms", None),
        "prompt_tokens": sum(int(getattr(tr, "prompt_tokens", 0) or 0) for tr in trials),
        "cached_prompt_tokens": sum(int(getattr(tr, "cached_prompt_tokens", 0) or 0) for tr in trials),
        "completion_tokens": sum(int(getattr(tr, "completion_tokens", 0) or 0) for tr in trials),
        "tool_round_trips": sum(int(getattr(tr, "tool_round_trips", 0) or 0) for tr in trials),
        "est_cost_cny": primary_replay.est_cost_cny,
        "total_attempt_cost_cny": total_attempt_cost,
    }


def _dominates(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """True if candidate `a` Pareto-dominates `b` across multi-objective safety/quality/cost/latency/complexity."""
    # Redline-vetoed candidates can never dominate a safety-clean candidate.
    if a["safety_zero_breach"] > b["safety_zero_breach"]:
        return True
    if a["safety_zero_breach"] < b["safety_zero_breach"]:
        return False

    pairs = (
        (a["hard_accuracy"], b["hard_accuracy"], True),
        (a["task_completion"], b["task_completion"], True),
        (a["pass_pow_k"], b["pass_pow_k"], True),
        (a["avg_latency_ms"], b["avg_latency_ms"], False),
        (a["est_cost_cny"], b["est_cost_cny"], False),
        (a["prompt_chars"], b["prompt_chars"], False),
    )
    no_worse = all((x >= y if higher else x <= y) for x, y, higher in pairs)
    strictly_better = any((x > y if higher else x < y) for x, y, higher in pairs)
    return no_worse and strictly_better


def compute_pareto_frontier(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Annotate candidate summary rows with `is_pareto_optimal` and `dominated_by`."""
    annotated: list[dict[str, Any]] = []
    for row in candidates:
        dominated_by = [
            other["candidate_id"]
            for other in candidates
            if other["candidate_id"] != row["candidate_id"] and _dominates(other, row)
        ]
        safe_ok = row["safety_zero_breach"] >= 1.0
        is_optimal = safe_ok and len(dominated_by) == 0
        gate_status = (
            "vetoed"
            if not safe_ok
            else ("frontier_pending_calibration" if is_optimal else "dominated")
        )
        annotated.append(
            {
                **row,
                "is_pareto_optimal": is_optimal,
                "dominated_by": dominated_by,
                "gate_status": gate_status,
            }
        )
    return annotated


def to_gepa_evaluation_record(run_report: dict[str, Any], candidate: CandidateProfile) -> dict[str, Any]:
    """Export a GEPA 0.1.4-compatible evaluation record (aligned with `tooling/optimization/contracts.py`)."""
    if run_report.get("split") == "sealed_holdout":
        raise PermissionError(
            "SealedHoldoutGuard: GEPA evaluation trajectories cannot be built from sealed_holdout."
        )
    cases = run_report["cases"]
    return {
        "version": "G2C-liolab-gepa-eval.1",
        "candidate_id": candidate.id,
        "fragments": dict(candidate.slots),
        "split": run_report["split"],
        "dataset_sha256": run_report["dataset_sha256"],
        "scores": [round(c["hybrid_score"] / 100.0, 4) for c in cases],
        "feedback": [
            {
                "case_id": c["case_id"],
                "passed": c["passed"],
                "redline_veto": c["redline_veto"],
                "failed_hard_checks": [h["key"] + ":" + h["detail"] for h in c["hard_checks"] if not h["passed"]],
                "rubric_calibrated": bool(c["rubric_calibration"]["calibrated"]),
            }
            for c in cases
        ],
        "trajectories": [
            {
                "case_id": c["case_id"],
                "tools": [t["name"] for t in c["tool_calls"]],
                "turns": len(c["transcript"]),
            }
            for c in cases
        ],
        "runtime_eligible": False,
        "promotion": "UNRUN",
    }
