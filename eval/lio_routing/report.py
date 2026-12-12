"""Routing set for the new Lio chain's intent table (#2688, part of #2652).

    python -m eval.lio_routing.report            # per-intent hit rates of the rule router
    python -m eval.lio_routing.report --pairs    # separate balanced set, with the host's memory recogniser
    python -m eval.lio_routing.report --misses   # also every misrouted message

cases.v1.json: one traveler message per case, labelled with the row it belongs to. `side` is `hit` (a message of that
row) or `near` (it shares keywords with the row named in `near` but belongs elsewhere). A case the rules are known to
get wrong carries `known` (the row it lands on today) and `why`; backend/cj_api/tests/test_lio_harness_routing.py
fails when a case without `known` is misrouted, and when a `known` case stops landing where it says, so the file
stays true. Memory instructions are not in this set: the memory line's recogniser decides them (#2660).

pairs.v1.json: ten independent synthetic pairs per intent, each [shared phrase, positive text, negative text,
negative intent]. The containing key is the positive intent. Even general has pairs: the same place or subject
appears in a specific request. Neither set is pooled with the other. A negative kept out of the positive row
may still be routed to the wrong third row, so --pairs also shows exact matches across both sides.

Only rules are measured here, with no state and no light model call; the rules are deterministic, so one run is
enough. The three-runs-per-case figure of #2652 is for the model call and is reported with it.
"""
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


def main(argv):
    paired = '--pairs' in argv
    if paired:
        from cj_api.lio_harness_host import memory_intent
        cases = load_pairs()
        table, misses = measure(cases, memory_intent=memory_intent)
    else:
        cases = load()
        table, misses = measure(cases)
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
    if '--misses' in argv:
        for case, got in misses:
            label = f'[{case.get("near", case["intent"])} {case["side"]}] ' if paired else ''
            print(f'{label}{case["intent"]} -> {got}: {case["text"]}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
