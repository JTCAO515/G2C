"""Routing set for the new Lio chain's intent table (#2688, part of #2652).

    python -m eval.lio_routing.report            # per-intent hit rates of the rule router
    python -m eval.lio_routing.report --misses   # also every misrouted message

cases.v1.json: one traveler message per case, labelled with the row it belongs to. `side` is `hit` (a message of that
row) or `near` (it shares keywords with the row named in `near` but belongs elsewhere). A case the rules are known to
get wrong carries `known` (the row it lands on today) and `why`; backend/cj_api/tests/test_lio_harness_routing.py
fails when a case without `known` is misrouted, and when a `known` case stops landing where it says, so the file
stays true. Memory instructions are not in this set: the memory line's recogniser decides them (#2660).

Only rules are measured here, with no state and no light model call; the rules are deterministic, so one run is
enough. The three-runs-per-case figure of #2652 is for the model call and is reported with it.
"""
import json
from pathlib import Path
import sys

CASES = Path(__file__).with_name('cases.v1.json')


def load(path=CASES):
    return json.loads(Path(path).read_text())['cases']


def routed(text):
    from datetime import date
    from cj_api.lio_harness import TurnRequest, TurnState
    from cj_api.lio_harness.gate import safety_gate
    from cj_api.lio_harness.router import route_intent
    from cj_message.lio_context import answer_locale
    request = TurnRequest('routing', 'routing', 'routing', text, answer_locale(text, 'en'), date(2026, 12, 9))
    state = TurnState()
    return route_intent(request, state, safety_gate(request, state)).intent.key


def measure(cases):
    """{row: [hits right, hits, near-misses kept out, near-misses]} and the misrouted cases."""
    table, misses = {}, []
    for case in cases:
        got = routed(case['text'])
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
    cases = load()
    table, misses = measure(cases)
    print(f'{"row":<16}{"its messages":>14}{"near-misses kept out":>24}')
    for row, (right, hits, kept, near) in sorted(table.items()):
        print(f'{row:<16}{f"{right}/{hits}":>14}{f"{kept}/{near}":>24}')
    correct = len(cases) - len(misses)
    print(f'{"all":<16}{f"{correct}/{len(cases)}":>14}')
    if '--misses' in argv:
        for case, got in misses:
            print(f'{case["intent"]} -> {got}: {case["text"]}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
