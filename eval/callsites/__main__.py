"""Run one call point's question set on candidate models.

Without --real nothing leaves the machine: the plan (calls, worst-case cost) is printed and a fake model that
always answers "nothing to extract" runs the whole pipeline. With --real a cost ceiling is required, keys come only
from CJ_MODEL_API_KEY / CJ_DEEPSEEK_API_KEY and are never printed, and the run stops before the ceiling.

  python -m eval.callsites memory_extract --candidates dashscope:off deepseek:off deepseek:low
  python -m eval.callsites memory_extract --candidates dashscope:off deepseek:low --real --max-cost-cny 5 \\
      --ledger /outside/e5-ledger.json --out /outside/memory.jsonl
"""
import argparse
import json
import sys

from pathlib import Path

from .core import FakeClient, HttpClient, Ledger, Reply, Run, body, parse_candidate, summarize, worst_cost_cny
from .memory_extract import MemoryExtract

ADAPTERS = {'memory_extract': MemoryExtract}
ROOT = Path(__file__).resolve().parents[2]


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m eval.callsites')
    parser.add_argument('callsite', choices=sorted(ADAPTERS))
    parser.add_argument('--candidates', nargs='+', required=True, help='supplier:thinking[:output], e.g. deepseek:low')
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--limit', type=int, default=0, help='first N cases only')
    parser.add_argument('--real', action='store_true', help='send to the suppliers (costs money)')
    parser.add_argument('--max-cost-cny', type=float, help='hard ceiling, required with --real')
    parser.add_argument('--out', help='JSON lines, one per call (outside the repository)')
    parser.add_argument('--ledger', help='running total over all real runs, by supplier and call point (outside the repository); required with --real')
    args = parser.parse_args(argv)
    if args.real and not (args.max_cost_cny and 0 < args.max_cost_cny <= 100):
        parser.error('--real needs --max-cost-cny in (0, 100]')
    if args.real and not args.ledger:
        parser.error('--real needs --ledger')
    for path in (args.out, args.ledger):
        if path and Path(path).resolve().is_relative_to(ROOT):
            parser.error(f'{path} must be outside the repository')
    adapter = ADAPTERS[args.callsite]()
    cases = adapter.cases()[:args.limit or None]
    candidates = [parse_candidate(text) for text in args.candidates]
    worst = sum(worst_cost_cny(c, body(c, adapter.request(case))) for case in cases for c in candidates) * args.repeats
    print(f'{args.callsite}: {len(cases)} cases x {len(candidates)} candidates x {args.repeats} = '
          f'{len(cases) * len(candidates) * args.repeats} calls; worst case {worst:.2f} CNY', file=sys.stderr)
    if args.real:
        client, ledger = HttpClient(), Ledger(args.max_cost_cny, path=args.ledger)
    else:
        client = FakeClient(lambda candidate, payload: Reply(text='{"version":"MEMORY-EXTRACT@2","entries":[]}',
                                                             first_ms=1, total_ms=1))
        ledger = None
    out = open(args.out, 'w', encoding='utf-8') if args.out else None
    try:
        run = Run(adapter, cases, candidates, client, args.repeats, ledger)
        def on_row(row):
            # One line per call, flushed at once: a run that is stopped or crashes keeps every call it paid for.
            out.write(json.dumps(row, ensure_ascii=False) + '\n')
            out.flush()
        stopped = run.go(on_row=on_row if out else None)
    finally:
        if out:
            out.close()
    print(json.dumps(dict(callsite=args.callsite, real=args.real, stopped=stopped,
                          spent_cny=round(ledger.spent, 4) if ledger else 0,
                          all_runs_cny=ledger.book if ledger else {}, summary=summarize(run.rows)),
                     ensure_ascii=False, indent=1))
    return 0 if stopped is None else 2


if __name__ == '__main__':
    raise SystemExit(main())
