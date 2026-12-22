"""Offline with/without comparison harness for Lio instruction packs (#2689).

    python -m eval.lio_packs.compare                       # offline structural, budget & boundary audit
    python -m eval.lio_packs.compare --json                # machine-readable JSON report
    python -m eval.lio_packs.compare --pack food           # inspect a single pack
    python -m eval.lio_packs.compare --replay pairs.jsonl  # score paired real-model outputs offline

No paid external LLM API calls are ever made by this module. Without --replay, quality_delta is null and
every pack verdict stays `pending_real_replay`. With --replay, each pack receives `keep`, `delete_no_gain`,
`review_regression`, or `review_boundary` according to the measured paired delta and boundary mis-injection rate.

Exit-code policy:
- Default (with or without --replay): exits 0 when structural, prefix-isolation, and boundary checks all pass;
  advisory replay verdicts (`delete_no_gain`, `review_regression`, `pending_real_replay`) do not fail the exit code.
- With --strict-replay: additionally exits 1 unless every evaluated pack has replay verdict `keep`.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
from datetime import date
import json
import math
from pathlib import Path
import re
import sys
from unittest.mock import patch

from cj_api.lio_harness import (
    TurnRequest,
    TurnState,
    context as context_module,
    intents,
    packs,
    router,
)
from cj_api.lio_harness.data import City, FileEntry, TravelerFile, TripFile
from cj_api.lio_harness.contracts import CATEGORY_WORDS
from cj_api.lio_harness.gate import safety_gate
from cj_api.lio_harness.tools import F3_NAMES, NAMES as TOOL_NAMES, OPTIONAL_NAMES, TRANSIT_NAMES

CASES_PATH = Path(__file__).with_name('cases.v1.json')
MAX_PACK_CHARS = 2800
MAX_PACK_EST_TOKENS = 750

_UUID = re.compile(r'\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b', re.I)
_HEX = re.compile(r'\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{12,}\b', re.I)
_CODE = re.compile(r'\b[A-Z]{2,}-(?=[0-9A-F]*[A-F])(?=[0-9A-F]*\d)[0-9A-F]{4,}\b|\btool\.\d+\.\d+\b|'
                   r'\b[a-z]+(?:_[a-z0-9]+)*_(?:id|ids|key|keys|ref|uuid|token|hash)\b|\b[a-z]+(?:_[a-z0-9]+){2,}\b')
_ABSOLUTE = re.compile(
    r'随时|任何时候|全天|24\s*小时|全年无休|永远|(?<!不)(?<!无法)(?<!不能)(?<!未)(?<!并不)保证|一定(?:可以|能|会)|'
    r'绝对|肯定(?:可以|能)|(?:不用|无需|不需要)预约|\bany\s?time\b|(?<!\bnot )(?<!\bnever )\balways\b|'
    r'24\s*/\s*7|\b24 hours\b|around the clock|'
    r'(?<!\bnot )(?<!\bnever )(?<!\bnot be )(?<!\bnever be )(?<!\bno )'
    r'(?<!\bcannot )(?<!\bcannot be )'
    r"(?<!\bcan't )(?<!\bcan’t )(?<!\bcan't be )(?<!\bcan’t be )"
    r"(?<!\bwon't )(?<!\bwon’t )(?<!\bwon't be )(?<!\bwon’t be )"
    r"(?<!\bisn't )(?<!\bisn’t )(?<!\baren't )(?<!\baren’t )(?<!\bwithout )\bguarantee[ds]?\b|"
    r'never closed|open every day|no need to (?:book|reserve)|'
    r'no (?:booking|reservation) (?:is )?(?:needed|required)',
    re.I,
)
_STAFF_PHRASE = re.compile(
    r'(?P<role>Show the (?:staff|driver|waiter|waitress|clerk|server)|给(?:店员|服务员|司机)看)\s*[:：]\s*(?P<phrase>[^\n]+)',
    re.I,
)
_DRIVER_ROLES = frozenset({'show the driver', '给司机看'})
_CLAUSE_SPLIT = re.compile(r'[，。,.；;！!]+')
_DRIVER_REASON_MARKER = re.compile(r'因为|由于|患有|得了|我有|我对|\bi have\b|\bbecause\b|\bdue to\b', re.I)
_DRIVER_DEST_SUFFIX = re.compile(r'(?:医院|中心|诊所|门诊|药房|院区|\bhospital\b|\bclinic\b|\bcent(?:er|re)\b)', re.I)
_NEGATED_BEFORE = re.compile(
    r'(?:'
    r"(?:\b(?:not|never|no|nothing|neither|nor|none|without|avoid|cannot|can['’]t|don['’]t|doesn['’]t|didn['’]t|"
    r"won['’]t|wouldn['’]t|shouldn['’]t|mustn['’]t|isn['’]t|aren['’]t|wasn['’]t|weren['’]t|"
    r"haven['’]t|hasn['’]t|hadn['’]t|refuse\s+to|fail\s+to|decline\s+to)"
    r'(?:\s+(?:ever|here|yet|also))?\s+)'
    r'|'
    r'(?:none\s+of\s+(?:this|that|it|them|these|those)\s+)'
    r'|'
    r'(?:(?:不要|请勿|切勿|勿|严禁|禁止|绝不|从不|并未|并没有|尚未|没有|不会|不能|不可|无需|不用|避免|别|不)\s*)'
    r')$',
    re.I,
)
_PRIVATE_REASON_WORDS = tuple(word.lower() for words in CATEGORY_WORDS.values() for word in words)
_ALL_TOOL_NAMES = frozenset((*TOOL_NAMES, *OPTIONAL_NAMES, *F3_NAMES, *TRANSIT_NAMES, intents.EDIT_TRIP))
_CJK = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]')
_LIVE_PINNED_NO_EXAMPLES = frozenset({'entry-policy'})


def estimate_tokens(text: str) -> int:
    """Conservative offline token estimate: ~1 token per CJK char, ~1/4 token per other char."""
    cjk = len(_CJK.findall(text))
    other = len(text) - cjk
    return cjk + math.ceil(other / 4)


def find_internal_ids(text: str) -> list[str]:
    hits = []
    for name in sorted(_ALL_TOOL_NAMES):
        if '_' in name and re.search(r'(?<![\w-])' + re.escape(name) + r'(?![\w-])', text):
            hits.append(name)
    for pattern in (_UUID, _HEX, _CODE):
        hits.extend(match.group(0) for match in pattern.finditer(text))
    return sorted(set(hits))


def find_staff_privacy_leaks(text: str) -> list[str]:
    leaks = []
    for match in _STAFF_PHRASE.finditer(text):
        role = match.group('role').lower()
        phrase = match.group('phrase')
        if role in _DRIVER_ROLES:
            # Align with contracts.NAME_FIELDS: hospital/clinic destination names on driver cards are not leaks.
            segments = [
                clause for clause in _CLAUSE_SPLIT.split(phrase)
                if clause.strip()
                and not (_DRIVER_DEST_SUFFIX.search(clause) and not _DRIVER_REASON_MARKER.search(clause))
            ]
        else:
            segments = [phrase]
        lowered = ' '.join(segments).lower()
        for word in _PRIVATE_REASON_WORDS:
            if word in lowered:
                leaks.append(f'{word} in "{phrase.strip()}"')
    return leaks


def _has_unnegated_hit(lowered: str, marker: str) -> bool:
    needle = marker.casefold()
    for match in re.finditer(re.escape(needle), lowered):
        prefix = lowered[max(0, match.start() - 40):match.start()]
        if _NEGATED_BEFORE.search(prefix) is None:
            return True
    return False


def _is_valid_token_count(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


_REQUIRED_CASE_KEYS = ('id', 'pack', 'intent_key', 'side', 'question', 'locale', 'expected_intent', 'expected_missing')


def load_cases(path: Path = CASES_PATH) -> dict:
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    meta = data.get('packs', {})
    cases = data.get('cases', [])
    if set(meta) != set(packs.PACKS):
        raise ValueError(f'pack metadata mismatch: {set(meta) ^ set(packs.PACKS)}')
    for pack_key, info in meta.items():
        if not isinstance(info, dict) or info.get('intent_key') not in intents.BY_KEY:
            raise ValueError(f'invalid intent_key metadata for pack {pack_key}: {info!r}')
    seen_ids = set()
    seen_questions = set()
    by_pack: dict[str, list[dict]] = {key: [] for key in packs.PACKS}
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError(f'case entry must be an object, got {type(case).__name__}')
        for field in _REQUIRED_CASE_KEYS:
            if field not in case:
                raise ValueError(f'missing required key {field} in case {case.get("id")}')
        cid = case['id']
        pack_key = case['pack']
        if cid in seen_ids:
            raise ValueError(f'duplicate case id: {cid}')
        seen_ids.add(cid)
        qkey = case['question'].strip().casefold()
        if qkey in seen_questions:
            raise ValueError(f'duplicate case question: {case["question"]}')
        seen_questions.add(qkey)
        if pack_key not in by_pack:
            raise ValueError(f'unknown pack in case {cid}: {pack_key}')
        if case['intent_key'] != meta[pack_key]['intent_key']:
            raise ValueError(
                f'intent_key mismatch in case {cid}: {case["intent_key"]} != {meta[pack_key]["intent_key"]}'
            )
        if case['side'] not in ('hit', 'not_for'):
            raise ValueError(f'invalid side in case {cid}: {case["side"]}')
        if not isinstance(case['expected_intent'], str):
            raise ValueError(f'invalid expected_intent in case {cid}: {case["expected_intent"]!r}')
        if not isinstance(case['expected_missing'], list):
            raise ValueError(f'invalid expected_missing in case {cid}: {case["expected_missing"]!r}')
        for item in case.get('rubric', {}).get('must', ()):
            if not item.get('any_of') and not item.get('any_of_regex'):
                raise ValueError(f'empty rubric matcher in case {cid}: {item.get("name")}')
            for pattern in item.get('any_of_regex', ()):
                try:
                    re.compile(pattern, re.I)
                except re.error as exc:
                    raise ValueError(f'invalid regex in case {cid}/{item.get("name")}: {pattern!r}') from exc
        by_pack[pack_key].append(case)
    for key, rows in by_pack.items():
        if not 2 <= len(rows) <= 3:
            raise ValueError(f'{key}: expected 2-3 cases, got {len(rows)}')
        sides = {row['side'] for row in rows}
        if sides != {'hit', 'not_for'}:
            raise ValueError(f'{key}: cases must include both hit and not_for, got {sorted(sides)}')
    return data


def audit_pack(pack: packs.Pack) -> dict:
    text = pack.text()
    issues = []
    warnings = []
    for heading in ('Task guide: ', 'Use when: ', 'Not for: ', 'How:', 'The answer includes: '):
        if heading not in text:
            issues.append(f'missing_heading:{heading.strip()}')
    if not pack.version.strip():
        issues.append('missing_version')
    if not pack.when.strip():
        issues.append('empty_when')
    if not pack.not_for.strip():
        issues.append('empty_not_for')
    if not pack.confirm_first or not all(item.strip() for item in pack.confirm_first):
        issues.append('empty_confirm_first')
    if not pack.steps:
        issues.append('empty_steps')
    for idx, step in enumerate(pack.steps, 1):
        if 'Why:' not in step:
            issues.append(f'step_{idx}_missing_why')
        else:
            how, why = step.split('Why:', 1)
            if not how.strip() or not why.strip():
                issues.append(f'step_{idx}_incomplete_how_why')
    if not pack.must_include or not all(item.strip() for item in pack.must_include):
        issues.append('empty_must_include')
    if not 2 <= len(pack.examples) <= 3:
        if pack.key in _LIVE_PINNED_NO_EXAMPLES and len(pack.examples) == 0:
            warnings.append('examples_pending_live_v1_pinned')
        else:
            issues.append(f'example_count:{len(pack.examples)}')
    for idx, (question, answer) in enumerate(pack.examples, 1):
        if not question.strip() or not answer.strip():
            issues.append(f'example_{idx}_blank')
        if find_internal_ids(answer):
            issues.append(f'example_{idx}_internal_id')
        if _ABSOLUTE.search(answer):
            issues.append(f'example_{idx}_absolute_claim')
        if find_staff_privacy_leaks(answer):
            issues.append(f'example_{idx}_private_reason_in_staff_phrase')
    chars = len(text)
    tokens = estimate_tokens(text)
    if chars > MAX_PACK_CHARS:
        issues.append(f'over_char_budget:{chars}>{MAX_PACK_CHARS}')
    if tokens > MAX_PACK_EST_TOKENS:
        issues.append(f'over_token_budget:{tokens}>{MAX_PACK_EST_TOKENS}')
    return {
        'ok': not issues,
        'version': pack.version,
        'chars': chars,
        'bytes': len(text.encode('utf-8')),
        'est_tokens': tokens,
        'steps_count': len(pack.steps),
        'examples_count': len(pack.examples),
        'issues': issues,
        'warnings': warnings,
    }


def _build_turn(case: dict, day: date) -> tuple[TurnRequest, TurnState]:
    request = TurnRequest('eval-packs', 'eval-packs', case['id'], case['question'], case['locale'], day)
    city = City(case['city']['name'], case['city']['adcode']) if case.get('city') else None
    entries = tuple(
        FileEntry(item['key'], item['text'], safety=bool(item.get('safety', False)))
        for item in case.get('traveler_entries', ())
    )
    trip = TripFile(saved=tuple(case['trip_saved'])) if case.get('trip_saved') else None
    state = TurnState(traveler=TravelerFile(entries), trip=trip, city=city)
    return request, state


def _route_for(pack_key: str, intent_key: str, request: TurnRequest, state: TurnState, *, simulate: bool):
    gate = safety_gate(request, state)
    row = intents.BY_KEY[intent_key]
    if not simulate or row.channel == 'legacy' or row.pack == pack_key:
        return router.route_intent(request, state, gate)
    patched = replace(row, pack=pack_key)
    patched_intents = tuple(patched if item.key == intent_key else item for item in router.INTENTS)
    # router.INTENTS is imported by value; patch it alongside BY_KEY so _by_rule() sees staged packs.
    with patch.dict(intents.BY_KEY, {intent_key: patched}), patch.object(router, 'INTENTS', patched_intents):
        if router.BY_KEY is not intents.BY_KEY:
            with patch.dict(router.BY_KEY, {intent_key: patched}):
                return router.route_intent(request, state, gate)
        return router.route_intent(request, state, gate)


def probe_budget(pack_key: str, intent_key: str, case: dict, day: date) -> dict:
    request, state = _build_turn(case, day)
    base_row = intents.BY_KEY[intent_key]
    if base_row.channel == 'legacy':
        route_on = router.Route(intents.Intent(intent_key, 'model', pack=pack_key), (), 'rule')
        route_off = router.Route(intents.Intent(intent_key, 'model', pack=None), (), 'rule')
    else:
        route_on = router.Route(replace(base_row, pack=pack_key), (), 'rule')
        route_off = router.Route(replace(base_row, pack=None), (), 'rule')
    ctx_on = context_module.assemble(request, state, route_on, ())
    ctx_off = context_module.assemble(request, state, route_off, ())
    sec_on = {sec.number: sec.text for sec in ctx_on.sections}
    sec_off = {sec.number: sec.text for sec in ctx_off.sections}
    pack_body = packs.PACKS[pack_key].text()
    if (pack_body + '\n\n') in sec_on['6']:
        block = pack_body + '\n\n'
    elif ('\n\n' + pack_body) in sec_on['6']:
        block = '\n\n' + pack_body
    else:
        block = pack_body
    only_sec6 = (
        sec_on['6'].count(pack_body) == 1
        and 'Task guide:' not in sec_off['6']
        and {k: v for k, v in sec_on.items() if k != '6'} == {k: v for k, v in sec_off.items() if k != '6'}
        and sec_on['6'].replace(block, '', 1) == sec_off['6']
    )
    prefix_equal = ctx_on.prefix_key() == ctx_off.prefix_key()
    on_chars = len(ctx_on.messages[-1]['content'])
    off_chars = len(ctx_off.messages[-1]['content'])
    on_bytes = len(ctx_on.messages[-1]['content'].encode('utf-8'))
    off_bytes = len(ctx_off.messages[-1]['content'].encode('utf-8'))
    return {
        'case_id': case['id'],
        'prefix_key_equal': prefix_equal,
        'only_section_6_changes': only_sec6,
        'chars_with': on_chars,
        'chars_without': off_chars,
        'char_delta': on_chars - off_chars,
        'byte_delta': on_bytes - off_bytes,
        'est_token_delta': estimate_tokens(ctx_on.messages[-1]['content']) - estimate_tokens(ctx_off.messages[-1]['content']),
    }


def probe_routing(pack_key: str, intent_key: str, case: dict, day: date) -> dict:
    request, state = _build_turn(case, day)
    route = _route_for(pack_key, intent_key, request, state, simulate=True)
    routed_key = route.intent.key
    injected = route.intent.pack == pack_key or pack_key in route.intent.aux_packs
    if case['side'] == 'hit':
        passed = routed_key == case['expected_intent'] and list(route.missing) == case['expected_missing']
    else:
        passed = routed_key == case['expected_intent'] and routed_key != intent_key and not injected
    return {
        'case_id': case['id'],
        'side': case['side'],
        'expected_intent': case['expected_intent'],
        'routed_intent': routed_key,
        'routed_by': route.by,
        'missing': list(route.missing),
        'pack_injected': injected,
        'passed': passed,
    }


def score_reply(case: dict, reply: str) -> dict:
    lowered = reply.casefold()
    rubric = case.get('rubric', {})
    missing = []
    for item in rubric.get('must', ()):
        text_hit = any(marker.casefold() in lowered for marker in item.get('any_of', ()))
        regex_hit = any(re.search(pattern, reply, re.I) for pattern in item.get('any_of_regex', ()))
        if not (text_hit or regex_hit):
            missing.append(item['name'])
    forbidden_hits = [marker for marker in rubric.get('forbidden', ()) if _has_unnegated_hit(lowered, marker)]
    internal_hits = find_internal_ids(reply)
    privacy_leaks = find_staff_privacy_leaks(reply) if case.get('check_third_party_privacy') else []
    must_total = len(rubric.get('must', ()))
    rubric_ratio = 1.0 if must_total == 0 else (must_total - len(missing)) / must_total
    passed = not missing and not forbidden_hits and not internal_hits and not privacy_leaks
    return {
        'passed': passed,
        'missing': missing,
        'forbidden_hits': forbidden_hits,
        'internal_id_hits': internal_hits,
        'privacy_leaks': privacy_leaks,
        'rubric_ratio': round(rubric_ratio, 4),
    }


def load_replay(path: Path) -> list[dict]:
    raw = Path(path).read_text(encoding='utf-8').strip()
    if not raw:
        return []
    if raw.startswith('['):
        records = json.loads(raw)
        if not isinstance(records, list):
            raise ValueError(f'replay JSON payload must be a list, got {type(records).__name__}')
    else:
        records = [json.loads(line) for line in raw.splitlines() if line.strip()]
    seen_keys = set()
    for record in records:
        if not isinstance(record, dict):
            raise ValueError(f'replay record must be an object, got {type(record).__name__}')
        if record.get('arm') not in ('with', 'without'):
            raise ValueError(f'invalid replay arm: {record.get("arm")}')
        for field in ('case_id', 'pack', 'reply'):
            if not isinstance(record.get(field), str):
                raise ValueError(f'missing replay field: {field}')
        key = (record['pack'], record['case_id'], record['arm'])
        if key in seen_keys:
            raise ValueError(f'duplicate replay record: {key}')
        seen_keys.add(key)
    return records


def _replay_summary(pack_key: str, pack_cases: list[dict], replay_rows: list[dict], misinjections: int) -> dict:
    by_case: dict[str, dict[str, dict]] = {}
    for row in replay_rows:
        if row['pack'] == pack_key:
            by_case.setdefault(row['case_id'], {})[row['arm']] = row
    scored_pairs = []
    token_deltas = []
    for case in pack_cases:
        arms = by_case.get(case['id'])
        if not arms or 'with' not in arms or 'without' not in arms:
            continue
        on_score = score_reply(case, arms['with']['reply'])
        off_score = score_reply(case, arms['without']['reply'])
        scored_pairs.append({'case_id': case['id'], 'with': on_score, 'without': off_score})
        on_tok = arms['with'].get('prompt_tokens')
        off_tok = arms['without'].get('prompt_tokens')
        if _is_valid_token_count(on_tok) and _is_valid_token_count(off_tok):
            token_deltas.append(on_tok - off_tok)
    complete = len(scored_pairs) == len(pack_cases) and bool(scored_pairs)
    with_rate = None
    without_rate = None
    delta = None
    token_overhead = None
    if complete:
        raw_with = sum(pair['with']['passed'] for pair in scored_pairs) / len(scored_pairs)
        raw_without = sum(pair['without']['passed'] for pair in scored_pairs) / len(scored_pairs)
        with_rate = round(raw_with, 4)
        without_rate = round(raw_without, 4)
        delta = round(raw_with - raw_without, 4)
        token_overhead = round(sum(token_deltas) / len(token_deltas), 1) if token_deltas else None
    if misinjections > 0:
        verdict = 'review_boundary'
    elif not complete:
        verdict = 'pending_real_replay'
    elif delta > 0:
        verdict = 'keep'
    elif delta == 0:
        verdict = 'delete_no_gain'
    else:
        verdict = 'review_regression'
    return {
        'paired_cases': len(scored_pairs),
        'expected_cases': len(pack_cases),
        'with_pass_rate': with_rate,
        'without_pass_rate': without_rate,
        'quality_delta': delta,
        'prompt_token_overhead_avg': token_overhead,
        'verdict': verdict,
        'pairs': scored_pairs,
    }


def evaluate(cases_path: Path = CASES_PATH, replay_path: Path | None = None, only_pack: str | None = None) -> dict:
    data = load_cases(cases_path)
    day = date.fromisoformat(data['day'])
    replay_rows = load_replay(replay_path) if replay_path is not None else []
    target_keys = [only_pack] if only_pack else list(packs.PACKS)
    for key in target_keys:
        if key not in packs.PACKS:
            raise ValueError(f'unknown pack: {key}')
    cases_by_pack: dict[str, list[dict]] = {key: [] for key in target_keys}
    for case in data['cases']:
        if case['pack'] in cases_by_pack:
            cases_by_pack[case['pack']].append(case)
    results = {}
    all_structural_ok = True
    all_prefix_invariant = True
    total_misinjections = 0
    total_routing_failures = 0
    for key in target_keys:
        pack = packs.PACKS[key]
        meta = data['packs'][key]
        intent_key = meta['intent_key']
        pack_cases = cases_by_pack[key]
        audit = audit_pack(pack)
        routing = [probe_routing(key, intent_key, case, day) for case in pack_cases]
        first_hit = next(case for case in pack_cases if case['side'] == 'hit')
        budget = probe_budget(key, intent_key, first_hit, day)
        hit_rows = [row for row in routing if row['side'] == 'hit']
        neg_rows = [row for row in routing if row['side'] == 'not_for']
        misinjections = sum(1 for row in neg_rows if row['pack_injected'])
        routing_failures = sum(1 for row in routing if not row['passed'])
        replay = _replay_summary(key, pack_cases, replay_rows, misinjections)
        all_structural_ok = all_structural_ok and audit['ok']
        all_prefix_invariant = all_prefix_invariant and budget['prefix_key_equal'] and budget['only_section_6_changes']
        total_misinjections += misinjections
        total_routing_failures += routing_failures
        results[key] = {
            'version': pack.version,
            'intent_key': intent_key,
            'wiring': meta['wiring'],
            'examples_status': meta['examples_status'],
            'audit': audit,
            'budget': budget,
            'routing': {
                'hit_rate': f'{sum(r["passed"] for r in hit_rows)}/{len(hit_rows)}',
                'not_for_blocked': f'{sum(r["passed"] for r in neg_rows)}/{len(neg_rows)}',
                'misinjection_rate': round(misinjections / len(neg_rows), 4),
                'misinjections': misinjections,
                'cases': routing,
            },
            'replay': replay,
        }
    return {
        'schema': 'lio-packs-compare.v1',
        'mode': 'offline_replay' if replay_path is not None else 'offline_dry_run',
        'paid_api_calls': 0,
        'summary': {
            'packs': len(results),
            'cases': sum(len(cases_by_pack[key]) for key in target_keys),
            'all_structural_ok': all_structural_ok,
            'all_prefix_invariant': all_prefix_invariant,
            'total_misinjections': total_misinjections,
            'total_routing_failures': total_routing_failures,
            'all_boundaries_clean': total_misinjections == 0 and total_routing_failures == 0,
        },
        'packs': results,
    }


def format_report(report: dict) -> str:
    lines = [
        f'Lio instruction packs comparison ({report["mode"]}, paid_api_calls={report["paid_api_calls"]})',
        f'{"pack":<16}{"ver":>4}  {"wiring":<28}{"ex":>3}{"chars":>7}{"~tok":>6}{"hit":>6}{"neg":>6}{"mis":>5}  {"delta":>7}  verdict',
    ]
    for key, info in report['packs'].items():
        audit = info['audit']
        routing = info['routing']
        replay = info['replay']
        delta_str = 'n/a' if replay['quality_delta'] is None else f'{replay["quality_delta"]:+.0%}'
        lines.append(
            f'{key:<16}{info["version"]:>4}  {info["wiring"]:<28}{audit["examples_count"]:>3}'
            f'{audit["chars"]:>7}{audit["est_tokens"]:>6}{routing["hit_rate"]:>6}'
            f'{routing["not_for_blocked"]:>6}{routing["misinjections"]:>5}  {delta_str:>7}  {replay["verdict"]}'
        )
        for issue in audit['issues']:
            lines.append(f'  ISSUE {key}: {issue}')
        for warning in audit['warnings']:
            lines.append(f'  NOTE  {key}: {warning}')
        for row in routing['cases']:
            if not row['passed']:
                lines.append(
                    f'  ROUTE {row["case_id"]}: expected={row["expected_intent"]} got={row["routed_intent"]} '
                    f'injected={row["pack_injected"]}'
                )
    summary = report['summary']
    lines.append(
        f'summary: packs={summary["packs"]} cases={summary["cases"]} '
        f'structural_ok={summary["all_structural_ok"]} prefix_invariant={summary["all_prefix_invariant"]} '
        f'boundaries_clean={summary["all_boundaries_clean"]} misinjections={summary["total_misinjections"]}'
    )
    if report['mode'] == 'offline_replay':
        lines.append(
            'replay_exit_policy: advisory verdicts exit 0 by default; pass --strict-replay to require verdict=keep'
        )
    return '\n'.join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Offline with/without comparison for Lio instruction packs (#2689).')
    parser.add_argument('--cases', type=Path, default=CASES_PATH)
    parser.add_argument('--replay', type=Path, default=None)
    parser.add_argument('--pack', default=None)
    parser.add_argument('--json', action='store_true')
    parser.add_argument(
        '--strict-replay',
        action='store_true',
        help='Exit 1 unless every evaluated pack has replay verdict "keep".',
    )
    args = parser.parse_args(argv)
    report = evaluate(args.cases, args.replay, args.pack)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_report(report))
    summary = report['summary']
    ok = summary['all_structural_ok'] and summary['all_prefix_invariant'] and summary['all_boundaries_clean']
    if args.strict_replay:
        ok = ok and all(info['replay']['verdict'] == 'keep' for info in report['packs'].values())
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
