"""Routing set for the new Lio chain's intent table (#2688, part of #2652).

    python -m eval.lio_routing.report            # per-intent hit rates of the rule router
    python -m eval.lio_routing.report --pairs    # separate balanced set, with the host's memory recogniser
    python -m eval.lio_routing.report --misses   # also every misrouted message
    python -m eval.lio_routing.report --runs 3   # repeat every case 3 times and report stability & coverage
    python -m eval.lio_routing.report --runs 3 --json

cases.v1.json: one traveler message per case, labelled with the row it belongs to. `side` is `hit` (a message of that
row) or `near` (it shares keywords with the row named in `near` but belongs elsewhere). A case the rules are known to
get wrong carries `known` (the row it lands on today) and `why`; backend/cj_api/tests/test_lio_harness_routing.py
fails when a case without `known` is misrouted, and when a `known` case stops landing where it says, so the file
stays true. Memory instructions are not in this set: the memory line's recogniser decides them (#2660).

pairs.v1.json: ten independent synthetic pairs per intent, each [shared phrase, positive text, negative text,
negative intent]. The containing key is the positive intent. Even general has pairs: the same place or subject
appears in a specific request. Neither set is pooled with the other. A negative kept out of the positive row
may still be routed to the wrong third row, so --pairs also shows exact matches across both sides.

Rule routing is deterministic, so --runs N verifies zero flakiness across repeated runs of the rule router and
reports full coverage against intents.INTENTS alongside near-miss ("same keyword, different need") hit rates.
The online lightweight-classifier gain evaluation remains a separate gated step (#2649 / #2688).
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

CASES = Path(__file__).with_name('cases.v1.json')


def load(path=CASES):
    return json.loads(Path(path).read_text())['cases']


def load_pairs(path=CASES.with_name('pairs.v1.json')):
    from cj_api.lio_harness.intents import BY_KEY
    from cj_strict_json import reject_duplicates

    pairs = json.loads(Path(path).read_text(),
                       object_pairs_hook=reject_duplicates(ValueError, 'duplicate intent'))
    if pairs.keys() != BY_KEY.keys():
        raise ValueError(f'unmatched intents: {pairs.keys() ^ BY_KEY.keys()}')
    cases = []
    seen = set()
    for row, examples in pairs.items():
        if not isinstance(examples, list) or len(examples) != 10:
            raise ValueError(f'{row}: expected ten pairs')
        for pair in examples:
            if not isinstance(pair, list) or len(pair) != 4 or not all(isinstance(s, str) and s.strip() for s in pair):
                raise ValueError(f'{row}: expected phrase, hit, near, target')
            phrase, hit, near, target = pair
            if target not in BY_KEY or target == row:
                raise ValueError(f'{row}: invalid negative label {target}')
            for text in (hit, near):
                key = text.strip().casefold()
                if phrase.casefold() not in key or key in seen:
                    raise ValueError(f'{row}: missing shared phrase or duplicate text: {text}')
                seen.add(key)
            cases.append(dict(text=hit, intent=row, side='hit'))
            cases.append(dict(text=near, intent=target, side='near', near=row))
    return cases


def routed(text, *, memory_intent=None):
    from datetime import date
    from cj_api.lio_harness import TurnRequest, TurnState
    from cj_api.lio_harness.gate import safety_gate
    from cj_api.lio_harness.router import route_intent
    from cj_message.lio_context import answer_locale
    request = TurnRequest('routing', 'routing', 'routing', text, answer_locale(text, 'en'), date(2026, 12, 9))
    state = TurnState()
    return route_intent(request, state, safety_gate(request, state), memory_intent=memory_intent).intent.key


def measure(cases, *, memory_intent=None):
    """{row: [hits right, hits, near-misses kept out, near-misses]} and the misrouted cases."""
    table, misses = {}, []
    for case in cases:
        got = routed(case['text'], memory_intent=memory_intent)
        row = case['intent'] if case['side'] == 'hit' else case['near']
        cell = table.setdefault(row, [0, 0, 0, 0])
        if case['side'] == 'hit':
            cell[1] += 1
            cell[0] += got == case['intent']
        else:
            cell[3] += 1
            cell[2] += got != case['near']
        if got != case['intent']:
            misses.append((case, got))
    return table, misses


def _coverage_note(row, hits, near, target_cases):
    if hits > 0 or near > 0:
        return None
    if row in ('memory_command', 'memory_query'):
        return 'routed_by_memory_port_excluded_from_cases_v1'
    if row == 'decline':
        return 'default_off_CJ_LIO_HARNESS_DECLINE'
    if target_cases > 0:
        return 'target_only_no_hit_bucket'
    return 'not_in_set'


def run_repeated(cases=None, runs=3, *, memory_intent=None, paired=False):
    """Run every case `runs` times and summarize accuracy, per-intent coverage, consistency, and near-miss rates."""
    if isinstance(runs, bool) or not isinstance(runs, int) or runs < 1:
        raise ValueError('runs must be >= 1')
    from cj_api.lio_harness.intents import BY_KEY, INTENTS, TABLE_VERSION

    if cases is None:
        cases = load_pairs() if paired else load()
    cases = list(cases)
    n = len(cases)
    total_attempts = n * runs

    all_got = []
    run_correct = []
    for _ in range(runs):
        got_list = [routed(case['text'], memory_intent=memory_intent) for case in cases]
        all_got.append(got_list)
        run_correct.append(sum(got == case['intent'] for case, got in zip(cases, got_list)))

    unstable_cases = []
    misses = []
    correct_attempts = sum(run_correct)
    near_total = 0
    near_kept_attempts = 0
    near_exact_attempts = 0

    for idx, case in enumerate(cases):
        outcomes = [all_got[r][idx] for r in range(runs)]
        if len(set(outcomes)) > 1:
            unstable_cases.append({
                'text': case['text'],
                'intent': case['intent'],
                'side': case['side'],
                'near': case.get('near'),
                'outcomes': outcomes,
            })
        if case['side'] == 'near':
            near_total += 1
            near_kept_attempts += sum(got != case['near'] for got in outcomes)
            near_exact_attempts += sum(got == case['intent'] for got in outcomes)
        if any(got != case['intent'] for got in outcomes):
            misses.append({
                'intent': case['intent'],
                'side': case['side'],
                'near': case.get('near'),
                'got': outcomes[0],
                'outcomes': outcomes,
                'known': case.get('known'),
                'why': case.get('why'),
                'text': case['text'],
            })

    per_intent = {}
    intents_missing = []
    intents_with_hits = 0
    intents_covered_total = 0

    for intent_row in INTENTS:
        row = intent_row.key
        hit_indices = [i for i, c in enumerate(cases) if c['side'] == 'hit' and c['intent'] == row]
        near_indices = [i for i, c in enumerate(cases) if c['side'] == 'near' and c.get('near') == row]
        target_indices = [i for i, c in enumerate(cases) if c['intent'] == row]
        bucket_indices = hit_indices + near_indices

        hits = len(hit_indices)
        near = len(near_indices)
        target_cases = len(target_indices)
        hit_attempts = sum(all_got[r][i] == row for r in range(runs) for i in hit_indices)
        near_kept = sum(all_got[r][i] != row for r in range(runs) for i in near_indices)
        target_correct_attempts = sum(all_got[r][i] == row for r in range(runs) for i in target_indices)
        unstable_in_row = sum(len({all_got[r][i] for r in range(runs)}) > 1 for i in bucket_indices)

        if hits > 0:
            intents_with_hits += 1
        if hits > 0 or near > 0 or target_cases > 0:
            intents_covered_total += 1
        else:
            intents_missing.append(row)

        per_intent[row] = {
            'channel': BY_KEY[row].channel,
            'risk': BY_KEY[row].risk,
            'hits': hits,
            'hits_right_first_run': sum(all_got[0][i] == row for i in hit_indices),
            'hits_right_attempts': hit_attempts,
            'hit_rate': (hit_attempts / (hits * runs)) if hits else None,
            'near': near,
            'near_kept_first_run': sum(all_got[0][i] != row for i in near_indices),
            'near_kept_attempts': near_kept,
            'near_kept_rate': (near_kept / (near * runs)) if near else None,
            'target_cases': target_cases,
            'target_correct_first_run': sum(all_got[0][i] == row for i in target_indices),
            'target_correct_attempts': target_correct_attempts,
            'target_rate': (target_correct_attempts / (target_cases * runs)) if target_cases else None,
            'bucket_cases': len(bucket_indices),
            'consistent_cases': len(bucket_indices) - unstable_in_row,
            'unstable_cases': unstable_in_row,
            'coverage_note': _coverage_note(row, hits, near, target_cases),
        }

    near_attempts = near_total * runs
    known_miss_by_why = dict(Counter(case['why'] for case in cases if 'known' in case))
    same_keyword_known = known_miss_by_why.get('same-keyword', 0)

    return {
        'dataset': 'pairs.v1.json' if paired else 'cases.v1.json',
        'intents_table_version': TABLE_VERSION,
        'runs': runs,
        'cases': n,
        'total_attempts': total_attempts,
        'run_correct': run_correct,
        'first_run_correct': run_correct[0] if run_correct else 0,
        'first_run_rate': (run_correct[0] / n) if (n and run_correct) else 0.0,
        'correct_attempts': correct_attempts,
        'accuracy': (correct_attempts / total_attempts) if total_attempts else 0.0,
        'consistent_cases': n - len(unstable_cases),
        'unstable_count': len(unstable_cases),
        'consistency_rate': ((n - len(unstable_cases)) / n) if n else 0.0,
        'unstable_cases': unstable_cases,
        'intents_total': len(INTENTS),
        'intents_with_hits': intents_with_hits,
        'intents_covered_total': intents_covered_total,
        'intents_missing_from_set': intents_missing,
        'near_counterexamples': {
            'total': near_total,
            'attempts': near_attempts,
            'kept_out_attempts': near_kept_attempts,
            'leaked_attempts': near_attempts - near_kept_attempts,
            'kept_out_rate': (near_kept_attempts / near_attempts) if near_attempts else 0.0,
            'exact_attempts': near_exact_attempts,
            'exact_rate': (near_exact_attempts / near_attempts) if near_attempts else 0.0,
            'known_misses': sum(1 for case in cases if case['side'] == 'near' and 'known' in case),
            'same_keyword_known_misses': same_keyword_known,
        },
        'known_miss_by_why': known_miss_by_why,
        'per_intent': per_intent,
        'misses': misses,
    }


def format_repeated(summary, *, show_misses=False):
    near = summary['near_counterexamples']
    near_line = (
        f"near-miss counterexamples: exact={near['exact_attempts']}/{near['attempts']} ({near['exact_rate']:.1%}) "
        f"kept_out={near['kept_out_attempts']}/{near['attempts']} ({near['kept_out_rate']:.1%})"
    )
    if summary['known_miss_by_why']:
        near_line += f" same_keyword_known_misses={near['same_keyword_known_misses']}"
    lines = [
        f"dataset={summary['dataset']} intents={summary['intents_table_version']} runs={summary['runs']} "
        f"cases={summary['cases']} attempts={summary['total_attempts']}",
        f"overall: {summary['correct_attempts']}/{summary['total_attempts']} ({summary['accuracy']:.1%}) "
        f"per_run={summary['run_correct']} consistent={summary['consistent_cases']}/{summary['cases']} "
        f"({summary['consistency_rate']:.1%}) unstable={summary['unstable_count']}",
        near_line,
        f"intent coverage: {summary['intents_with_hits']}/{summary['intents_total']} with hits, "
        f"{summary['intents_covered_total']}/{summary['intents_total']} incl. target-only "
        f"missing={summary['intents_missing_from_set']}",
    ]
    if summary['known_miss_by_why']:
        lines.append(f"known_misses_by_why={summary['known_miss_by_why']}")
    lines.append(
        f"{'row':<16}{'channel':<11}{'hits':>10}{'near_kept':>12}{'target':>10}{'consist':>10}  note"
    )
    for row, cell in summary['per_intent'].items():
        hits_str = f"{cell['hits_right_first_run']}/{cell['hits']}" if cell['hits'] else '-'
        near_str = f"{cell['near_kept_first_run']}/{cell['near']}" if cell['near'] else '-'
        tgt_str = f"{cell['target_correct_first_run']}/{cell['target_cases']}" if cell['target_cases'] else '-'
        con_str = f"{cell['consistent_cases']}/{cell['bucket_cases']}" if cell['bucket_cases'] else '-'
        note = cell['coverage_note'] or ''
        lines.append(f"{row:<16}{cell['channel']:<11}{hits_str:>10}{near_str:>12}{tgt_str:>10}{con_str:>10}  {note}")
    cells = summary['per_intent'].values()
    all_hits = f"{sum(c['hits_right_first_run'] for c in cells)}/{sum(c['hits'] for c in cells)}"
    all_near = f"{sum(c['near_kept_first_run'] for c in cells)}/{sum(c['near'] for c in cells)}"
    all_tgt = f"{sum(c['target_correct_first_run'] for c in cells)}/{sum(c['target_cases'] for c in cells)}"
    all_con = f"{summary['consistent_cases']}/{summary['cases']}"
    lines.append(f"{'all(1x)':<16}{'':<11}{all_hits:>10}{all_near:>12}{all_tgt:>10}{all_con:>10}")
    if show_misses:
        for item in summary['misses']:
            label = f"[{item['near']} {item['side']}] " if item.get('near') else ''
            lines.append(f"{label}{item['intent']} -> {item['got']}: {item['text']}")
    return '\n'.join(lines)


def main(argv):
    parser = argparse.ArgumentParser(description='Routing evaluation for the Lio harness intent table.')
    parser.add_argument('--pairs', action='store_true', help='Use pairs.v1.json with the host memory recogniser.')
    parser.add_argument('--misses', action='store_true', help='Also print every misrouted message.')
    parser.add_argument('--runs', type=int, default=None, help='Repeat each case N times and report stability.')
    parser.add_argument('--json', action='store_true', help='Emit machine-readable JSON (implies repeated report).')
    args = parser.parse_args(argv)

    paired = args.pairs
    if paired:
        from cj_api.lio_harness_host import memory_intent
        cases = load_pairs()
    else:
        memory_intent = None
        cases = load()

    if args.runs is not None or args.json:
        runs = 1 if args.runs is None else args.runs
        if runs < 1:
            parser.error('--runs must be >= 1')
        summary = run_repeated(cases=cases, runs=runs, memory_intent=memory_intent, paired=paired)
        if args.json:
            print(json.dumps(summary, ensure_ascii=False, indent=2))
        else:
            print(format_repeated(summary, show_misses=args.misses))
        return 0

    table, misses = measure(cases, memory_intent=memory_intent)
    wrong = Counter(case.get('near', case['intent']) for case, _ in misses)
    header = f'{"row":<16}{"its messages":>14}{"near-misses kept out":>24}'
    print(header + ('    exact (both sides)' if paired else ''))
    for row, (right, hits, kept, near) in sorted(table.items()):
        extra = ''
        if paired:
            total = hits + near
            exact = total - wrong[row]
            extra = f'    {exact}/{total} ({exact / total:.0%})'
        print(f'{row:<16}{f"{right}/{hits}":>14}{f"{kept}/{near}":>24}{extra}')
    correct = len(cases) - len(misses)
    print(f'{"all":<16}{f"{correct}/{len(cases)}":>14}')
    if args.misses:
        for case, got in misses:
            label = f'[{case.get("near", case["intent"])} {case["side"]}] ' if paired else ''
            print(f'{label}{case["intent"]} -> {got}: {case["text"]}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
