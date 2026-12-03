"""Offline estimate: how often a CJ_LIO_PLACE_CHECK run leaves an UNKNOWN AMap call (an INTENT that keeps its ¥1 hold).

No network, no ledger, ¥0. The real `lio_place_check.check()` timing logic (1.2 s total limit, ledger work included; no
request started with less than MIN_REQUEST_SECONDS left; every request given all the time left as its timeout; no lookup
after an unknown outcome) runs over a simulated clock and a fake lookup:

- one call's latency is log-normal with the given median and p95 = 2.5 x median (ASSUMED: Hong Kong has no single-call
  timing for this search yet; the audit line's call_ms will give real numbers);
- each lookup spends LEDGER_SECONDS before the request (operation, reserve, INTENT) and LEDGER_SECONDS after it
  (RECEIVED, settle), counted in the check's clock as in production;
- a latency above the request's timeout is one unknown outcome (INTENT kept, ¥1 hold); the check then stops.

Cost per plan = unknown x ¥1 hold + received x ¥0.003 (AMAP_PRICE), against the ¥500 tool ceiling shared by all tools.
`completed` delay = the check's simulated elapsed time (commit of the effect itself not included, about +50 ms).

    .venv/bin/python -B eval/place_check/unknown_rate.py
"""
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'backend'), *sorted(str(p) for p in (ROOT / 'backend').iterdir() if p.is_dir())]
from cj_api import lio_place_check as pc  # noqa: E402

LEDGER_SECONDS = 0.05
HOLD_CNY, RECEIVED_CNY, CEILING_CNY = 1.0, 0.003, 500.0
MEDIANS = (0.15, 0.2, 0.3)
NAMES = (3, 5, 8)
PLANS = 20000
SIGMA = math.log(2.5) / 1.6448536269514722          # p95 = 2.5 x median


def simulate(median, names, plans, seed):
    rng = random.Random(seed)
    unknown = received = 0
    delays = []
    for _ in range(plans):
        now = [0.0]

        def lookup(name, timeout):
            nonlocal unknown, received
            now[0] += LEDGER_SECONDS
            latency = median * math.exp(rng.gauss(0.0, SIGMA))
            if latency > timeout:
                now[0] += timeout + LEDGER_SECONDS
                unknown += 1
                raise pc.PlaceOutcomeUnknown('simulated: no complete response within the timeout')
            now[0] += latency + LEDGER_SECONDS
            received += 1
            return []
        pc.check(['place-' + str(i) for i in range(names)], lookup, clock=lambda: now[0])
        delays.append(now[0])
    delays.sort()
    cost = unknown * HOLD_CNY + received * RECEIVED_CNY
    return dict(unknown_per_plan=unknown / plans, received_per_plan=received / plans,
                plans_per_unknown=(plans / unknown) if unknown else math.inf,
                plans_to_ceiling=CEILING_CNY / (cost / plans),
                p50=delays[len(delays) // 2], p95=delays[int(len(delays) * 0.95)])


def main():
    print(f'MIN_REQUEST_SECONDS={pc.MIN_REQUEST_SECONDS} BUDGET_SECONDS={pc.BUDGET_SECONDS} ledger={LEDGER_SECONDS}s x2 '
          f'plans={PLANS} (assumed log-normal latency, p95 = 2.5 x median)')
    print('| median | names | unknown/plan | 1 unknown per N plans | lookups done/plan | plans to fill ¥500 | delay p50 | delay p95 |')
    print('|---|---|---|---|---|---|---|---|')
    for median in MEDIANS:
        for names in NAMES:
            r = simulate(median, names, PLANS, seed=int(median * 1000) * 100 + names)
            n = 'never' if r['plans_per_unknown'] == math.inf else f"{r['plans_per_unknown']:,.0f}"
            print(f"| {median:.2f} s | {names} | {r['unknown_per_plan']:.5f} | {n} | {r['received_per_plan']:.2f} | "
                  f"{r['plans_to_ceiling']:,.0f} | {r['p50']:.2f} s | {r['p95']:.2f} s |")


if __name__ == '__main__':
    main()
