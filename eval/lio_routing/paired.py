"""Offline paired evaluation: pure rule router vs rule router + `Ports.classify` (#2688, M-1b).

Zero network and zero paid model calls. Supports deterministic stubs and JSON replay files recorded from
future budget-approved real-model runs (3 runs per case, per #2652).

Usage:
    python -m eval.lio_routing.paired --pairs --stub oracle_model --runs 3
    python -m eval.lio_routing.paired --pairs --stub oracle_model --classify-ambiguous --runs 3 --misses
    python -m eval.lio_routing.paired --pairs --stub always_general --runs 3
    python -m eval.lio_routing.paired --pairs --replay path/to/replay.json --runs 3 --json

Replay JSON format (either shape):
    {"<text>": ["food", "food", "general"], ...}
    {"responses": {"<text>": [{"intent": "food", "confidence": 0.9}, ...]}}
If a text has fewer entries than `--runs`, entries cycle deterministically (`run_index % len(entries)`).
"""
import argparse
from collections import Counter
from datetime import date
import json
from pathlib import Path
import sys

from . import report


def _route_once(text, *, classify=None, memory_intent=None, classify_ambiguous=False, min_confidence=0.0):
    from cj_api.lio_harness import TurnRequest, TurnState
    from cj_api.lio_harness.gate import safety_gate
    from cj_api.lio_harness.router import route_intent
    from cj_message.lio_context import answer_locale

    request = TurnRequest('routing-eval', 'routing-eval', 'routing-eval', text, answer_locale(text, 'en'),
                          date(2026, 12, 9))
    state = TurnState()
    return route_intent(
        request,
        state,
        safety_gate(request, state),
        classify=classify,
        memory_intent=memory_intent,
        classify_ambiguous=classify_ambiguous,
        min_confidence=min_confidence,
    )


def load_replay(path):
    """Load a deterministic replay mapping `{text: [raw_output, ...]}` from JSON."""
    from cj_strict_json import reject_duplicates

    payload = json.loads(
        Path(path).read_text(encoding='utf-8'),
        object_pairs_hook=reject_duplicates(ValueError, 'duplicate replay key'),
    )
    if not isinstance(payload, dict):
        raise ValueError('replay payload must be a JSON object')
    responses = payload.get('responses', payload)
    if not isinstance(responses, dict):
        raise ValueError('replay responses must be a JSON object')
    out = {}
    for text, items in responses.items():
        if not isinstance(text, str):
            raise ValueError('replay keys must be strings')
        if isinstance(items, list):
            if not items:
                raise ValueError(f'replay list is empty for key index {len(out)}')
            out[text] = items
        else:
            out[text] = [items]
    return out


def make_stub(stub_name, cases, *, run_index=0, replay=None):
    """Build a zero-cost `Ports.classify` callable for offline paired comparison."""
    from cj_api.lio_harness.classify import ALLOWED_INTENT_SET, DEFAULT_INTENT

    if replay is not None:
        def _replay_port(request, state):
            del state
            items = replay.get(request.text)
            if not items:
                return DEFAULT_INTENT
            return items[run_index % len(items)]
        return _replay_port

    labels = {case['text']: case['intent'] for case in cases}

    if stub_name == 'oracle_model':
        def _oracle(request, state):
            del state
            label = labels.get(request.text, DEFAULT_INTENT)
            chosen = label if label in ALLOWED_INTENT_SET else DEFAULT_INTENT
            return {'intent': chosen, 'confidence': 1.0, 'is_plain_fact_consult': None}
        return _oracle
    if stub_name == 'always_general':
        return lambda request, state: {'intent': DEFAULT_INTENT, 'confidence': 1.0}
    if stub_name == 'timeout_all':
        def _timeout(request, state):
            del request, state
            raise TimeoutError('offline stub timeout')
        return _timeout
    if stub_name == 'invalid_all':
        return lambda request, state: 'not_a_valid_intent'
    raise ValueError(f'unknown stub: {stub_name!r}')


def _per_intent_stats(cases, got_list, *, paired):
    table = {}
    wrong = Counter()
    for case, got in zip(cases, got_list):
        row = case['intent'] if case['side'] == 'hit' else case['near']
        cell = table.setdefault(row, [0, 0, 0, 0])
        if case['side'] == 'hit':
            cell[1] += 1
            cell[0] += got == case['intent']
        else:
            cell[3] += 1
            cell[2] += got != case['near']
        if got != case['intent']:
            wrong[row] += 1
    out = {}
    for row, (right, hits, kept, near) in sorted(table.items()):
        total = hits + near
        exact = total - wrong[row] if paired else right
        denom = total if paired else hits
        out[row] = {
            'hits_right': right,
            'hits': hits,
            'near_kept': kept,
            'near': near,
            'exact': exact,
            'exact_total': denom,
            'accuracy': exact / denom if denom else 0.0,
        }
    return out


def evaluate_paired(
    cases,
    *,
    paired=True,
    memory_intent=None,
    stub='oracle_model',
    replay=None,
    runs=3,
    classify_ambiguous=False,
    min_confidence=0.0,
):
    """Run deterministic baseline vs `runs` passes of rule+`classify` and return structured metrics."""
    if runs < 1:
        raise ValueError('runs must be >= 1')

    base_routes = [_route_once(c['text'], classify=None, memory_intent=memory_intent) for c in cases]
    base_got = [r.intent.key for r in base_routes]
    base_correct = sum(got == c['intent'] for c, got in zip(cases, base_got))
    base_intents = _per_intent_stats(cases, base_got, paired=paired)
    base_by = Counter(r.by for r in base_routes)

    run_correct = []
    run_calls = []
    all_routes = []
    fallback_counts = Counter()
    total_attempts = len(cases) * runs
    total_correct = 0
    total_calls = 0

    for run_idx in range(runs):
        port = make_stub(stub, cases, run_index=run_idx, replay=replay)
        routes = [
            _route_once(
                c['text'],
                classify=port,
                memory_intent=memory_intent,
                classify_ambiguous=classify_ambiguous,
                min_confidence=min_confidence,
            )
            for c in cases
        ]
        all_routes.append(routes)
        got = [r.intent.key for r in routes]
        correct = sum(g == c['intent'] for c, g in zip(cases, got))
        calls = sum(r.route_source == 'classify' for r in routes)
        run_correct.append(correct)
        run_calls.append(calls)
        total_correct += correct
        total_calls += calls
        for r in routes:
            if r.classify_fallback is not None:
                fallback_counts[r.classify_fallback] += 1

    # Aggregate per-intent accuracy across all runs
    intent_totals = {}
    for routes in all_routes:
        stats = _per_intent_stats(cases, [r.intent.key for r in routes], paired=paired)
        for row, cell in stats.items():
            agg = intent_totals.setdefault(row, [0, 0])
            agg[0] += cell['exact']
            agg[1] += cell['exact_total']

    per_intent = {}
    for row in sorted(base_intents):
        b = base_intents[row]
        num, den = intent_totals[row]
        mean_exact = num / runs
        per_intent[row] = {
            'baseline_exact': b['exact'],
            'baseline_total': b['exact_total'],
            'baseline_rate': b['accuracy'],
            'classify_exact_sum': num,
            'classify_total_sum': den,
            'classify_mean_exact': mean_exact,
            'classify_rate': num / den if den else 0.0,
            'delta_exact': mean_exact - b['exact'],
        }

    # Stability & gain/regression breakdown
    unstable = 0
    all_runs_correct = 0
    gains = []
    regressions = []
    misses = []
    for idx, case in enumerate(cases):
        case_routes = [all_routes[r][idx] for r in range(runs)]
        keys = [rt.intent.key for rt in case_routes]
        if len(set(keys)) > 1:
            unstable += 1
        if all(k == case['intent'] for k in keys):
            all_runs_correct += 1
        base_ok = base_got[idx] == case['intent']
        first_rt = case_routes[0]
        if not base_ok and all(k == case['intent'] for k in keys):
            gains.append({
                'intent': case['intent'],
                'side': case['side'],
                'near': case.get('near'),
                'baseline': base_got[idx],
                'classify': first_rt.intent.key,
                'text': case['text'],
            })
        elif base_ok and any(k != case['intent'] for k in keys):
            regressions.append({
                'intent': case['intent'],
                'side': case['side'],
                'near': case.get('near'),
                'baseline': base_got[idx],
                'classify': keys,
                'text': case['text'],
            })
        if any(k != case['intent'] for k in keys):
            miss_rt = next(rt for rt in case_routes if rt.intent.key != case['intent'])
            misses.append({
                'intent': case['intent'],
                'side': case['side'],
                'near': case.get('near'),
                'baseline': base_got[idx],
                'classify': keys if len(set(keys)) > 1 else first_rt.intent.key,
                'route_source': miss_rt.route_source,
                'fallback_reason': miss_rt.classify_fallback,
                'text': case['text'],
            })

    mean_correct = total_correct / runs
    delta_mean = mean_correct - base_correct
    call_rate = total_calls / total_attempts if total_attempts else 0.0
    n = len(cases)
    return {
        'dataset': 'pairs.v1.json' if paired else 'cases.v1.json',
        'mode': f'replay' if replay is not None else stub,
        'classify_ambiguous': classify_ambiguous,
        'min_confidence': min_confidence,
        'runs': runs,
        'cases': n,
        'baseline_correct': base_correct,
        'baseline_rate': base_correct / n if n else 0.0,
        'baseline_by': dict(base_by),
        'classify_run_correct': run_correct,
        'classify_total_correct': total_correct,
        'classify_total_attempts': total_attempts,
        'classify_mean_correct': mean_correct,
        'classify_rate': total_correct / total_attempts if total_attempts else 0.0,
        'delta_mean': delta_mean,
        'delta_rate': (total_correct / total_attempts - base_correct / n) if (n and total_attempts) else 0.0,
        'classify_calls_per_run': run_calls,
        'call_rate': call_rate,
        'fallback_counts': dict(fallback_counts),
        'all_runs_correct': all_runs_correct,
        'unstable_cases': unstable,
        'verdict': 'GAIN_CONFIRMED' if delta_mean > 0 else 'NO_GAIN_KEEP_OFF',
        'per_intent': per_intent,
        'gains': gains,
        'regressions': regressions,
        'misses': misses,
    }


def format_report(summary, *, show_misses=False):
    lines = [
        f"dataset={summary['dataset']} mode={summary['mode']} "
        f"classify_ambiguous={summary['classify_ambiguous']} "
        f"min_confidence={summary['min_confidence']} runs={summary['runs']}",
        f"baseline: {summary['baseline_correct']}/{summary['cases']} ({summary['baseline_rate']:.1%}) "
        f"by={summary['baseline_by']}",
        f"classify: {summary['classify_total_correct']}/{summary['classify_total_attempts']} "
        f"mean={summary['classify_mean_correct']:.2f}/{summary['cases']} ({summary['classify_rate']:.1%}) "
        f"delta={summary['delta_mean']:+.2f} ({summary['delta_rate']:+.1%})",
        f"calls/run: {summary['classify_calls_per_run']} ({summary['call_rate']:.1%}) "
        f"fallbacks={summary['fallback_counts']} "
        f"all_runs_correct={summary['all_runs_correct']}/{summary['cases']} "
        f"unstable={summary['unstable_cases']} verdict={summary['verdict']}",
        f"{'intent':<16}{'baseline':>12}{'classify(mean)':>18}{'delta':>10}",
    ]
    for row, cell in summary['per_intent'].items():
        b_str = f"{cell['baseline_exact']}/{cell['baseline_total']}"
        c_str = f"{cell['classify_mean_exact']:.1f}/{cell['baseline_total']}"
        d_str = f"{cell['delta_exact']:+.1f}"
        lines.append(f"{row:<16}{b_str:>12}{c_str:>18}{d_str:>10}")
    if show_misses:
        for item in summary['gains']:
            label = f"[GAIN {item['side']}] "
            lines.append(f"{label}{item['intent']}: {item['baseline']} -> {item['classify']}: {item['text']}")
        for item in summary['regressions']:
            label = f"[REGR {item['side']}] "
            lines.append(f"{label}{item['intent']}: {item['baseline']} -> {item['classify']}: {item['text']}")
        for item in summary['misses']:
            src = item['route_source'] or 'rule'
            fb = f" fallback={item['fallback_reason']}" if item['fallback_reason'] else ''
            near = f"{item['near']} " if item['near'] else ''
            lines.append(f"[{near}{item['side']} {src}{fb}] {item['intent']} -> {item['classify']}: {item['text']}")
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Offline paired routing eval (rules vs rules+classify).')
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--pairs', action='store_true', default=True, help='Use pairs.v1.json (default).')
    group.add_argument('--cases', action='store_true', help='Use cases.v1.json.')
    parser.add_argument('--stub', default='oracle_model',
                        choices=('oracle_model', 'always_general', 'timeout_all', 'invalid_all'))
    parser.add_argument('--replay', help='Path to offline replay JSON file.')
    parser.add_argument('--runs', type=int, default=3, help='Number of runs per case (default: 3).')
    parser.add_argument('--classify-ambiguous', action='store_true',
                        help='Also invoke classify on multi-row ambiguous GENERAL rule ties.')
    parser.add_argument('--compare-both', action='store_true',
                        help='Compare default-only and default+ambiguous strategies side by side.')
    parser.add_argument('--min-confidence', type=float, default=0.0)
    parser.add_argument('--misses', action='store_true', help='Print gains, regressions, and misses.')
    parser.add_argument('--json', action='store_true', help='Emit machine-readable JSON.')
    args = parser.parse_args(argv)

    use_pairs = not args.cases
    if use_pairs:
        from cj_api.lio_harness_host import memory_intent
        cases = report.load_pairs()
    else:
        memory_intent = None
        cases = report.load()
    replay = load_replay(args.replay) if args.replay else None

    configs = [False, True] if args.compare_both else [args.classify_ambiguous]
    summaries = [
        evaluate_paired(
            cases,
            paired=use_pairs,
            memory_intent=memory_intent,
            stub=args.stub,
            replay=replay,
            runs=args.runs,
            classify_ambiguous=flag,
            min_confidence=args.min_confidence,
        )
        for flag in configs
    ]
    if args.json:
        print(json.dumps(summaries if args.compare_both else summaries[0], ensure_ascii=False, indent=2))
    else:
        for i, summary in enumerate(summaries):
            if i:
                print('---')
            print(format_report(summary, show_misses=args.misses))
    return 0


if __name__ == '__main__':
    sys.exit(main())
