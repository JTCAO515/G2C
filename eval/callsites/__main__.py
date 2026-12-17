"""Run one call point's question set on candidate models.

Without --real nothing leaves the machine: the plan (calls, worst-case cost) is printed and a fake model that
always answers "nothing to extract" runs the whole pipeline. With --real a cost ceiling is required, keys come only
from CJ_MODEL_API_KEY / CJ_DEEPSEEK_API_KEY, must match the registered evaluation-key fingerprints, and are never printed.
Each request must fit the remaining budget. A receipt above its reservation stops the run after the full charge.

  python -m eval.callsites memory_extract --candidates dashscope:off deepseek:off deepseek:low
  python -m eval.callsites memory_extract --candidates dashscope:off deepseek:low --real --max-cost-cny 5 \\
      --ledger /outside/e5-ledger.json --out /outside/memory.jsonl
  python -m eval.callsites tool_choice --candidates dashscope:off:text --real --max-cost-cny 8 \\
      --ledger /outside/e5-ledger.json --out /outside/tool-choice.jsonl
"""
import argparse
import json
import os
import sys

from pathlib import Path

from eval.dashscope_budget import DashScopeDay
from .core import (SUPPLIERS, FakeClient, HttpClient, Ledger, Reply, Run, body, parse_candidate, summarize,
                   worst_cost_cny)
from .memory_extract import MemoryExtract
from .pipeline_skeleton import PipelineSkeleton
from .reminder_text import ReminderText
from .translation_text import TranslationText
from .tool_choice import ToolChoice, grounded_report

# --real 用的密钥必须是评测那两把（指纹登记在 eval.multiturn.judge）：现网密钥不许拿来跑评测。
KEY_ITEMS = {'dashscope': 'g2c-dashscope-eval', 'dashscope-mt': 'g2c-dashscope-eval', 'deepseek': 'g2c-deepseek'}


def check_keys(candidates, environ):
    from eval.multiturn.judge import ANSWER_FINGERPRINTS
    from eval.multiturn.keychain import fingerprint
    for candidate in candidates:
        variable = SUPPLIERS[candidate.supplier][3]
        item = KEY_ITEMS[candidate.supplier]
        if fingerprint(environ.get(variable, '')) != ANSWER_FINGERPRINTS[item]:
            raise SystemExit(f'{variable} 不是评测密钥 {item}（指纹不一致或没设置），停止评测（不打印密钥）')


ADAPTERS = {'memory_extract': MemoryExtract, 'reminder_text': ReminderText, 'tool_choice': ToolChoice, 'pipeline_skeleton': PipelineSkeleton, 'translation_text': TranslationText}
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
        if any(c.supplier.startswith('dashscope') for c in candidates):
            DashScopeDay().check()  # 读 key、打开 --out 之前就停
        check_keys(candidates, os.environ)
        client, ledger = HttpClient(), Ledger(args.max_cost_cny, path=args.ledger)
    else:
        client = FakeClient(lambda candidate, payload: Reply(text='{"version":"MEMORY-EXTRACT@2","entries":[]}',
                                                             first_ms=1, total_ms=1))
        ledger = None
    out = open(args.out, 'w', encoding='utf-8') if args.out else None
    try:
        run = Run(adapter, cases, candidates, client, args.repeats, ledger,
                  daily=DashScopeDay() if args.real else None)
        def on_row(row):
            # One line per call, flushed at once: a run that is stopped or crashes keeps every call it paid for.
            out.write(json.dumps(row, ensure_ascii=False) + '\n')
            out.flush()
        stopped = run.go(on_row=on_row if out else None)
    finally:
        if out:
            out.close()
    result = dict(callsite=args.callsite, real=args.real, stopped=stopped,
                  spent_cny=ledger.spent if ledger else 0,
                  all_runs_cny=ledger.book if ledger else {}, summary=summarize(run.rows))
    if args.callsite == 'tool_choice':
        # #3055 的门槛按 e、b 两组分别算；summary 里的 stable_grounded 是两组混在一起的，不能拿来判门槛
        result['invalid_grounded_rows'] = [
            {key: row[key] for key in ('candidate', 'case', 'repeat', 'detail')}
            for row in run.rows if 'grounded' in row and not row['format_ok']]
        try:
            result['grounded_by_group'] = grounded_report(run)
        except ValueError as error:  # 只跑了一家、次数不是 3、用了 --limit 或中途停下：不出这张表，写明原因
            result['grounded_by_group'] = dict(unavailable=str(error))
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0 if stopped is None else 2


if __name__ == '__main__':
    raise SystemExit(main())
