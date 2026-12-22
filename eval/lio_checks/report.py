"""Offline evaluation and trace summary for M-5 output checks (#2656).

    python -m eval.lio_checks.report
    python -m eval.lio_checks.report --json
    python -m eval.lio_checks.report --traces path/to/traces.jsonl --json

No network calls, no model calls, no paid APIs. Output excludes raw traveler text,
message content, and trace quotes so summaries can be inspected safely.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
import json
from pathlib import Path
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / 'backend'
STRICT_JSON = BACKEND / 'strict_json'
for _entry in (BACKEND, STRICT_JSON):
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

from cj_api.lio_harness import TurnRequest, TurnState, intents, verify  # noqa: E402
from cj_strict_json import reject_duplicates  # noqa: E402
from cj_api.lio_harness.data import (  # noqa: E402
    City,
    Draft,
    FactCard,
    FileEntry,
    HistoryTurn,
    ShowCard,
    Source,
    TravelerFile,
    WriteStatus,
)
from cj_api.lio_harness.router import Route  # noqa: E402

CASES = Path(__file__).with_name('cases.v1.json')
M5_CHECKS = (
    'not_empty',
    'write_claims',
    'no_internal_ids',
    'share_safe',
    'sourced',
    'no_absolutes',
    'invented_party',
    'contract',
    'contract_labels',
)
_DEFAULT_TODAY = date(2026, 12, 22)
_MAX_SAMPLES = 50


def _rate(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def _build_source(raw: dict) -> Source:
    return Source(
        raw['key'],
        raw.get('title', ''),
        raw.get('url'),
        raw.get('observed_at'),
    )


def _build_show(raw: dict):
    if raw.get('kind') == 'ask':
        return ShowCard(
            'ask',
            raw.get('zh', ''),
            raw.get('gloss', ''),
            raw.get('original', ''),
        )
    return SimpleNamespace(kind=raw['kind'], values=dict(raw.get('values', {})))


def _build_inputs(case: dict):
    req_raw = case.get('request') or {}
    locale = req_raw.get('locale', case.get('locale', 'en'))
    today_raw = req_raw.get('today')
    today = date.fromisoformat(today_raw) if today_raw else _DEFAULT_TODAY
    request = TurnRequest(
        run_id=req_raw.get('run_id', 'eval-run-2656'),
        account=req_raw.get('account', 'eval-account-2656'),
        message_id=req_raw.get('message_id', 'eval-msg-2656'),
        text=req_raw.get('text', 'Help me with my trip.'),
        locale=locale,
        today=today,
    )

    state_raw = case.get('state') or {}
    entries = tuple(
        FileEntry(
            entry['key'],
            entry['text'],
            origin=entry.get('origin', 'stated'),
            safety=bool(entry.get('safety', False)),
        )
        for entry in state_raw.get('traveler', ())
    )
    history = tuple(
        HistoryTurn(turn['role'], turn['text'])
        for turn in state_raw.get('history', ())
    )
    writes = tuple(
        WriteStatus(w['kind'], w['label'], w['state'], w.get('reason', ''))
        for w in state_raw.get('writes', ())
    )
    city_raw = state_raw.get('city')
    city = City(city_raw['name'], city_raw['adcode']) if city_raw else None
    state = TurnState(traveler=TravelerFile(entries), history=history, writes=writes, city=city)

    intent_key = case.get('intent', 'general')
    route = Route(intents.BY_KEY[intent_key])

    cards = tuple(
        FactCard(
            card['key'],
            card.get('kind', 'info'),
            card.get('text', ''),
            tuple(_build_source(s) for s in card.get('sources', ())),
        )
        for card in case.get('cards', ())
    )

    draft_raw = case.get('draft') or {}
    draft = Draft(
        text=draft_raw.get('text', ''),
        sources=tuple(_build_source(s) for s in draft_raw.get('sources', ())),
        finish=draft_raw.get('finish', 'stop'),
        evidence=tuple(draft_raw.get('evidence', ())),
        show=tuple(_build_show(item) for item in draft_raw.get('show', ())),
    )
    return draft, request, state, route, cards


def _load_json(text: str, *, context: str):
    return json.loads(
        text,
        object_pairs_hook=reject_duplicates(ValueError, f'duplicate JSON key in {context}'),
    )


def load_cases(path: Path | str = CASES) -> list[dict]:
    p = Path(path)
    try:
        data = _load_json(p.read_text(encoding='utf-8'), context=f'cases {p}')
    except json.JSONDecodeError as exc:
        raise ValueError(f'cases {p}: invalid JSON ({exc})') from exc
    if not isinstance(data, dict) or not isinstance(data.get('cases'), list):
        raise ValueError(f'cases {p}: missing "cases" list')
    cases = data['cases']
    seen = set()
    counts = {key: [0, 0] for key in M5_CHECKS}
    for idx, case in enumerate(cases):
        if not isinstance(case, dict):
            raise ValueError(f'cases {p}: item {idx} must be a JSON object')
        cid = case.get('id')
        if not isinstance(cid, str) or not cid:
            raise ValueError(f'cases {p}: item {idx} missing string id')
        if cid in seen:
            raise ValueError(f'duplicate case id: {cid}')
        seen.add(cid)
        check = case.get('check')
        if check not in counts:
            raise ValueError(f'unknown check key: {check}')
        if not isinstance(case.get('should_block'), bool):
            raise ValueError(f'case {cid} missing bool should_block')
        counts[check][0 if case['should_block'] else 1] += 1
    for key, (pos, neg) in counts.items():
        if pos < 4 or neg < 4:
            raise ValueError(f'check {key} needs >=4 positive and >=4 negative cases (got {pos}/{neg})')
    return cases


def _classify(should_block: bool | None, triggered: bool) -> str | None:
    if should_block is None:
        return None
    if should_block and triggered:
        return 'tp'
    if should_block and not triggered:
        return 'fn'
    if not should_block and triggered:
        return 'fp'
    return 'tn'


def run_cases(cases: list[dict] | None = None, *, verify_ablation: bool = True) -> dict:
    loaded = load_cases() if cases is None else list(cases)
    modes = {check.key: check.mode for check in verify.CHECKS}
    buckets = {
        key: dict(
            key=key,
            mode=modes[key],
            total=0,
            should_block=0,
            should_allow=0,
            triggered=0,
            true_positives=0,
            false_positives=0,
            false_negatives=0,
            true_negatives=0,
            code_mismatches=0,
            ablation_ok=True,
            samples=[],
        )
        for key in M5_CHECKS
    }

    for case in loaded:
        key = case['check']
        bucket = buckets[key]
        draft, request, state, route, cards = _build_inputs(case)
        results = verify.verify(draft, request, state, route, cards)
        by_key = {row.key: row for row in results}
        row = by_key[key]
        triggered = not row.passed
        codes = [problem.code for problem in row.problems]
        should_block = bool(case['should_block'])
        expected_codes = case.get('expected_codes')

        if verify_ablation:
            ablated = verify.verify(draft, request, state, route, cards, disabled=frozenset({key}))
            expected_others = tuple(r for r in results if r.key != key)
            if ablated != expected_others:
                bucket['ablation_ok'] = False

        bucket['total'] += 1
        bucket['triggered'] += int(triggered)
        if should_block:
            bucket['should_block'] += 1
        else:
            bucket['should_allow'] += 1
        outcome = _classify(should_block, triggered)
        if outcome == 'tp':
            bucket['true_positives'] += 1
        elif outcome == 'fp':
            bucket['false_positives'] += 1
        elif outcome == 'fn':
            bucket['false_negatives'] += 1
        else:
            bucket['true_negatives'] += 1
        if expected_codes is not None and codes != list(expected_codes):
            bucket['code_mismatches'] += 1

        bucket['samples'].append(dict(
            id=case['id'],
            locale=case.get('locale', 'en'),
            should_block=should_block,
            triggered=triggered,
            passed=row.passed,
            codes=codes,
            expected_codes=list(expected_codes) if expected_codes is not None else [],
            outcome=outcome,
            note=case.get('note', ''),
        ))

    out_checks = {}
    total_fp = total_fn = total_mismatch = 0
    all_ablation_ok = True
    for key in M5_CHECKS:
        b = buckets[key]
        total_fp += b['false_positives']
        total_fn += b['false_negatives']
        total_mismatch += b['code_mismatches']
        all_ablation_ok = all_ablation_ok and b['ablation_ok']
        out_checks[key] = dict(
            key=b['key'],
            mode=b['mode'],
            total=b['total'],
            should_block=b['should_block'],
            should_allow=b['should_allow'],
            triggered=b['triggered'],
            true_positives=b['true_positives'],
            false_positives=b['false_positives'],
            false_negatives=b['false_negatives'],
            true_negatives=b['true_negatives'],
            code_mismatches=b['code_mismatches'],
            trigger_rate=_rate(b['triggered'], b['total']),
            false_positive_rate=_rate(b['false_positives'], b['should_allow']),
            false_negative_rate=_rate(b['false_negatives'], b['should_block']),
            ablation_ok=b['ablation_ok'],
            samples=b['samples'],
        )

    return dict(
        version='LIO-m5-checks.1',
        total_cases=len(loaded),
        checks=out_checks,
        summary=dict(
            total_checks=len(M5_CHECKS),
            total_cases=len(loaded),
            total_false_positives=total_fp,
            total_false_negatives=total_fn,
            total_code_mismatches=total_mismatch,
            all_ablation_ok=all_ablation_ok,
        ),
    )


def _iter_check_sets(traces):
    """Yield (safe_trace_id, attempt_index, check_entries, label_spec) from turn traces or flat check dicts.

    Label semantics:
    - Each attempt in `trace['attempts']` is evaluated as its own row in the attempt-level metrics.
    - An attempt-level `expected_block` overrides the enclosing trace's `expected_block`.
    - When only a trace-level `expected_block` is provided across multiple attempts, every attempt inherits that
      same expectation (so a block on attempt 0 followed by a clean retry on attempt 1 counts as TP=1, FN=1 at the
      attempt level). Use each check's `turn_metrics` for turn-level evaluation, where a trace counts as triggered if
      any attempt triggered (labeled from the trace-level `expected_block`, or the single attempt's label when there
      is only one attempt).
    """
    for idx, trace in enumerate(traces):
        trace_id = f'trace-{idx}'
        label = trace.get('expected_block')
        if 'attempts' in trace and isinstance(trace['attempts'], (list, tuple)):
            for att_idx, attempt in enumerate(trace['attempts']):
                att_label = attempt.get('expected_block', label)
                yield trace_id, att_idx, attempt.get('checks', ()), att_label
        elif 'checks' in trace and isinstance(trace['checks'], (list, tuple)):
            yield trace_id, 0, trace['checks'], label


def _expected_for(label_spec, key: str) -> bool | None:
    if isinstance(label_spec, bool):
        return label_spec
    if isinstance(label_spec, dict) and isinstance(label_spec.get(key), bool):
        return label_spec[key]
    return None


def _turn_label_spec(trace: dict):
    """Return an unambiguous turn-level `expected_block` spec for a trace, or None."""
    if 'expected_block' in trace:
        return trace.get('expected_block')
    attempts = trace.get('attempts')
    if isinstance(attempts, (list, tuple)) and len(attempts) == 1 and isinstance(attempts[0], dict):
        return attempts[0].get('expected_block')
    return None


def _record_outcome(target: dict, expected: bool | None, triggered: bool) -> str | None:
    outcome = _classify(expected, triggered)
    if expected is not None:
        target['labeled'] += 1
        if expected:
            target['should_block'] += 1
        else:
            target['should_allow'] += 1
        if outcome == 'tp':
            target['true_positives'] += 1
        elif outcome == 'fp':
            target['false_positives'] += 1
        elif outcome == 'fn':
            target['false_negatives'] += 1
        else:
            target['true_negatives'] += 1
    return outcome


def _new_turn_counter() -> dict:
    return dict(
        total=0,
        triggered=0,
        labeled=0,
        should_block=0,
        should_allow=0,
        true_positives=0,
        false_positives=0,
        false_negatives=0,
        true_negatives=0,
    )


def summarize_traces(traces) -> dict:
    """Summarize real `verify.trace_entry(...)` outputs without exposing sensitive text or raw quotes.

    Top-level per-check counts are attempt-level (each attempt row counted separately). Each check also includes
    `modes` (all modes seen), `mode` (the single mode, or `'mixed'` if both `observe` and `enforce` appear), and
    `turn_metrics` (one entry per trace; triggered if any attempt in that trace triggered). `samples` retains up to
    `_MAX_SAMPLES` entries, prioritizing misclassified (`fp`/`fn`) rows ahead of other triggered rows.
    """
    default_modes = {check.key: check.mode for check in verify.CHECKS}
    buckets = {}
    total_rows = 0

    trace_list = list(traces)
    total_traces = len(trace_list)
    turn_labels = {f'trace-{idx}': _turn_label_spec(trace) for idx, trace in enumerate(trace_list)}
    turn_triggered_by_trace = {}

    for trace_id, att_idx, entries, label_spec in _iter_check_sets(trace_list):
        per_trace = turn_triggered_by_trace.setdefault(trace_id, {})
        for entry in entries:
            key = entry['key']
            mode = entry.get('mode', default_modes.get(key, 'enforce'))
            passed = bool(entry['passed'])
            triggered = not passed
            codes = list(entry.get('codes', ()))
            quote_count = len(entry.get('quotes', ())) if isinstance(entry.get('quotes'), (list, tuple)) else 0
            expected = _expected_for(label_spec, key)

            bucket = buckets.setdefault(
                key,
                dict(
                    key=key,
                    modes=set(),
                    total=0,
                    triggered=0,
                    labeled=0,
                    should_block=0,
                    should_allow=0,
                    true_positives=0,
                    false_positives=0,
                    false_negatives=0,
                    true_negatives=0,
                    codes=Counter(),
                    misclassified=[],
                    other_triggered=[],
                    turn=_new_turn_counter(),
                ),
            )
            bucket['modes'].add(mode)
            bucket['total'] += 1
            total_rows += 1
            bucket['triggered'] += int(triggered)
            per_trace[key] = per_trace.get(key, False) or triggered
            for code in codes:
                bucket['codes'][code] += 1
            outcome = _record_outcome(bucket, expected, triggered)

            # Retain misclassified (FP/FN) ahead of other triggered samples, strictly stripped of raw quotes.
            if outcome in ('fp', 'fn') or triggered:
                sample = dict(
                    trace_id=trace_id,
                    attempt_index=att_idx,
                    mode=mode,
                    passed=passed,
                    triggered=triggered,
                    codes=codes,
                    expected_block=expected,
                    outcome=outcome,
                    quote_count=quote_count,
                )
                target_list = bucket['misclassified'] if outcome in ('fp', 'fn') else bucket['other_triggered']
                if len(target_list) < _MAX_SAMPLES:
                    target_list.append(sample)

    for trace_id, seen_checks in turn_triggered_by_trace.items():
        label_spec = turn_labels[trace_id]
        for key, any_triggered in seen_checks.items():
            turn = buckets[key]['turn']
            turn['total'] += 1
            turn['triggered'] += int(any_triggered)
            _record_outcome(turn, _expected_for(label_spec, key), any_triggered)

    out_checks = {}
    for key in sorted(buckets):
        b = buckets[key]
        modes = sorted(b['modes'])
        mode = modes[0] if len(modes) == 1 else 'mixed'
        t = b['turn']
        out_checks[key] = dict(
            key=b['key'],
            mode=mode,
            modes=modes,
            total=b['total'],
            triggered=b['triggered'],
            trigger_rate=_rate(b['triggered'], b['total']),
            labeled=b['labeled'],
            should_block=b['should_block'],
            should_allow=b['should_allow'],
            true_positives=b['true_positives'],
            false_positives=b['false_positives'],
            false_negatives=b['false_negatives'],
            true_negatives=b['true_negatives'],
            false_positive_rate=_rate(b['false_positives'], b['should_allow']),
            false_negative_rate=_rate(b['false_negatives'], b['should_block']),
            codes=dict(sorted(b['codes'].items())),
            turn_metrics=dict(
                total=t['total'],
                triggered=t['triggered'],
                trigger_rate=_rate(t['triggered'], t['total']),
                labeled=t['labeled'],
                should_block=t['should_block'],
                should_allow=t['should_allow'],
                true_positives=t['true_positives'],
                false_positives=t['false_positives'],
                false_negatives=t['false_negatives'],
                true_negatives=t['true_negatives'],
                false_positive_rate=_rate(t['false_positives'], t['should_allow']),
                false_negative_rate=_rate(t['false_negatives'], t['should_block']),
            ),
            samples=(b['misclassified'] + b['other_triggered'])[:_MAX_SAMPLES],
        )
    return dict(
        total_traces=total_traces,
        total_check_rows=total_rows,
        checks=out_checks,
    )


def _load_jsonl_traces(raw: str, p: Path) -> list[dict]:
    items = []
    for line_no, line in enumerate(raw.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            item = _load_json(stripped, context=f'traces {p} line {line_no}')
        except json.JSONDecodeError as exc:
            raise ValueError(f'traces {p} line {line_no}: invalid JSON ({exc.msg})') from exc
        if not isinstance(item, dict):
            raise ValueError(f'traces {p} line {line_no}: expected a JSON object')
        items.append(item)
    return items


def _load_traces(path: Path | str) -> list[dict]:
    p = Path(path)
    raw = p.read_text(encoding='utf-8').strip()
    if not raw:
        return []
    if raw.startswith('['):
        try:
            data = _load_json(raw, context=f'traces {p}')
        except json.JSONDecodeError as exc:
            raise ValueError(f'traces {p}: invalid JSON ({exc})') from exc
        if not isinstance(data, list):
            raise ValueError(f'traces {p}: expected a JSON array of objects')
        for idx, item in enumerate(data):
            if not isinstance(item, dict):
                raise ValueError(f'traces {p}: item {idx} must be a JSON object')
        return data
    if raw.startswith('{'):
        try:
            data = _load_json(raw, context=f'traces {p}')
        except json.JSONDecodeError as exc:
            if exc.msg == 'Extra data':
                return _load_jsonl_traces(raw, p)
            raise ValueError(f'traces {p}: invalid JSON ({exc})') from exc
        if not isinstance(data, dict):
            raise ValueError(f'traces {p}: expected a JSON object')
        return [data]
    return _load_jsonl_traces(raw, p)


def _format_table(report: dict, *, is_trace: bool = False) -> str:
    if is_trace:
        lines = [
            f'{"check":<18} {"mode":<8} {"total":>5} {"trig":>5} {"trig%":>7} {"fp/allow":>9} {"fp%":>7} {"fn/block":>9} {"fn%":>7}',
            '-' * 84,
        ]
        for key, row in report['checks'].items():
            trig = f"{row['trigger_rate'] * 100:.1f}%" if row['trigger_rate'] is not None else '-'
            fp = f"{row['false_positive_rate'] * 100:.1f}%" if row['false_positive_rate'] is not None else '-'
            fp_frac = f"{row['false_positives']}/{row['should_allow']}" if row['should_allow'] else '-'
            fn = f"{row['false_negative_rate'] * 100:.1f}%" if row['false_negative_rate'] is not None else '-'
            fn_frac = f"{row['false_negatives']}/{row['should_block']}" if row['should_block'] else '-'
            lines.append(
                f"{key:<18} {row['mode']:<8} {row['total']:>5} {row['triggered']:>5} {trig:>7} "
                f"{fp_frac:>9} {fp:>7} {fn_frac:>9} {fn:>7}"
            )
        lines.append(f"traces={report['total_traces']} rows={report['total_check_rows']}")
        return '\n'.join(lines)

    lines = [
        f'{"check":<18} {"mode":<8} {"n":>3} {"pos/neg":>7} {"trig":>4} {"tp/fp/fn":>9} {"trig%":>7} {"fp%":>6} {"fn%":>6} {"abl":>4}',
        '-' * 82,
    ]
    for key, row in report['checks'].items():
        pos_neg = f"{row['should_block']}/{row['should_allow']}"
        tff = f"{row['true_positives']}/{row['false_positives']}/{row['false_negatives']}"
        trig = f"{row['trigger_rate'] * 100:.1f}%" if row['trigger_rate'] is not None else '-'
        fp = f"{row['false_positive_rate'] * 100:.1f}%" if row['false_positive_rate'] is not None else '-'
        fn = f"{row['false_negative_rate'] * 100:.1f}%" if row['false_negative_rate'] is not None else '-'
        abl = 'ok' if row['ablation_ok'] else 'FAIL'
        lines.append(
            f"{key:<18} {row['mode']:<8} {row['total']:>3} {pos_neg:>7} {row['triggered']:>4} "
            f"{tff:>9} {trig:>7} {fp:>6} {fn:>6} {abl:>4}"
        )
    s = report['summary']
    lines.append(
        f"summary: checks={s['total_checks']} cases={s['total_cases']} "
        f"fp={s['total_false_positives']} fn={s['total_false_negatives']} "
        f"code_mismatches={s['total_code_mismatches']} ablation_ok={s['all_ablation_ok']}"
    )
    return '\n'.join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Evaluate M-5 output checks offline (#2656).')
    parser.add_argument('--cases', help='Path to a cases JSON file (defaults to cases.v1.json).')
    parser.add_argument('--traces', help='Path to a trace JSON or JSONL file to summarize.')
    parser.add_argument('--json', action='store_true', help='Emit JSON instead of a table.')
    args = parser.parse_args(argv)

    try:
        if args.traces:
            result = summarize_traces(_load_traces(args.traces))
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                print(_format_table(result, is_trace=True))
            return 0

        cases = load_cases(args.cases) if args.cases else load_cases()
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1
    result = run_cases(cases)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(_format_table(result))
    s = result['summary']
    ok = (s['total_false_positives'] == 0 and s['total_false_negatives'] == 0
          and s['total_code_mismatches'] == 0 and s['all_ablation_ok'])
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
