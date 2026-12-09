"""命令行：跑多轮回归集、出报告（#2647 / #2651）。

    # 执行器自测（假模型，零费用，需要本机 PG）
    CJ_ENV=local uv run --locked python -B -m eval.multiturn run --chain local --profile hk-live \
        --mode fixture --ids gp-01 --reps 1 --judge none --out /private/tmp/mt-selftest

    # 基线（真模型，需批准记录）
    CJ_ENV=local uv run --locked python -B -m eval.multiturn run --chain local --profile hk-live \
        --mode live --live-approval '<总控批准的消息时间与上限>' --splits optimize validate \
        --reps 3 --judge dashscope --judge-model qwen-max --out <目录>

    # 只评判：拿已跑完的作答结果换评委重判，不再作答（#2648；作答用 run --judge none）
    uv run --locked python -B -m eval.multiturn judge <作答结果目录> --judge dashscope --judge-model qwen-max \
        --live-approval '<批准记录>' --max-cny 5 --out <目录>

    # 只看题集数量与分类
    uv run --locked python -B -m eval.multiturn inventory
"""
import argparse
from datetime import datetime, timezone
import importlib
import json
import os
from pathlib import Path
import subprocess

from eval.multiturn import cases as case_lib
from eval.multiturn import judge as judge_lib
from eval.multiturn.report import first_failures, markdown
from decimal import Decimal

from eval.multiturn.runner import REJECTED_FILE, FakeChain, judge_ledger, row_cost, run, summarize

ROOT = Path(__file__).resolve().parents[2]


def make_chain(args):
    if args.chain == 'fake':
        return FakeChain()
    if args.chain == 'local':
        from eval.multiturn.local_chain import LocalChain
        return LocalChain(args.profile, mode=args.mode, live_approval=args.live_approval,
                          allow_live_amap=getattr(args, 'allow_live_amap', None))
    module, _, factory = args.chain.partition(':')
    if not factory:
        raise SystemExit('--chain 取 fake、local 或 module:factory')
    return getattr(importlib.import_module(module), factory)(profile=args.profile, mode=args.mode,
                                                             live_approval=args.live_approval)


def make_judge(args):
    if args.judge == 'none':
        return judge_lib.NoJudge()
    if args.judge == 'fake':
        return judge_lib.FakeJudge()
    from eval.multiturn.keychain import EVAL_DASHSCOPE, keychain
    return judge_lib.DashScopeJudge(args.judge_model, keychain(EVAL_DASHSCOPE))


def command_run(args):
    dialogues = case_lib.select(case_lib.load(args.files), splits=args.splits, sources=args.sources, ids=args.ids)
    if args.shard:
        index, total = map(int, args.shard.split('/'))
        if not 1 <= index <= total:
            raise SystemExit('--shard 写成 i/N，1 ≤ i ≤ N')
        dialogues = [d for n, d in enumerate(dialogues) if n % total == index - 1]
    if not dialogues:
        raise SystemExit('没有选中任何题')
    if any(d['split'] == 'sealed' for d in dialogues) and not args.release:
        raise SystemExit('封存集只在发版前跑：加 --release 或去掉 sealed')
    paid = args.mode == 'live' or args.judge == 'dashscope'
    if paid and not args.live_approval:
        raise SystemExit('真模型或真评委都要 --live-approval（总控 / JT 的批准记录）')
    if paid and args.max_cny is None:
        raise SystemExit('真模型或真评委都要 --max-cny（作答加评委的硬上限，分片时是总数）')
    cap = None
    if args.max_cny is not None:
        try:
            cap = Decimal(args.max_cny)
        except ArithmeticError:
            raise SystemExit('--max-cny 要写成正数（元）') from None
        if not cap.is_finite() or cap <= 0:
            raise SystemExit('--max-cny 要写成有限的正数（元）')
        if args.shard:  # 几份并行时每份只拿总上限的 1/N，合起来不超总数
            cap = (cap / int(args.shard.split('/')[1])).quantize(Decimal('0.0001'))
    args.cap_cny = None if cap is None else str(cap)
    out = Path(args.out)
    prior_rows, started = [], datetime.now(timezone.utc).isoformat(timespec='seconds')
    if args.resume and (out / 'run.json').exists():
        # 续跑：同一目录、同一组参数；已写进 results.jsonl 的 (对话, 第几次) 不再跑，之前花的钱计入上限
        before = json.loads((out / 'run.json').read_text())
        if before['args'] != _run_args(args):
            raise SystemExit(f'续跑参数和原来不同：{before["args"]}')
        started = before['started']
        if (out / 'results.jsonl').exists():
            prior_rows = _read_rows(out / 'results.jsonl')
    else:
        out.mkdir(parents=True, exist_ok=False)
        (out / 'run.json').write_text(json.dumps({'args': _run_args(args), 'started': started}, ensure_ascii=False))
    # 之前已花的钱：评委按每行记的数（含之前续跑挪进 partial.jsonl 的半截行），
    # 作答按 ledger-parts（含半截对话，以及上一次落行之前的调用）
    old_partial = _read_rows(out / 'partial.jsonl')
    prior_rows, partial = _complete_only(prior_rows, dialogues)
    rejected = {(r['dialogue'], r['rep']) for r in _read_rows(out / REJECTED_FILE)}
    if rejected:  # 供应商连续拒绝停下时涉及的段：行数虽齐，被拒的轮没有回答，整段重跑
        partial += [r for r in prior_rows if (r['dialogue'], r['rep']) in rejected]
        prior_rows = [r for r in prior_rows if (r['dialogue'], r['rep']) not in rejected]
    args.partial_rows = old_partial + partial
    prior_cny = sum((Decimal(r.get('judge_cost_cny', '0')) for r in prior_rows + args.partial_rows), Decimal('0'))
    prior_cny += _ledger_total(_saved_ledger(out))
    prior_dearest = max((row_cost(r) for r in prior_rows + args.partial_rows), default=Decimal('0'))
    if partial:  # 半截的对话整段重跑：旧行挪到 partial.jsonl 留档，钱已计入 prior_cny；先追加再重写 results
        with (out / 'partial.jsonl').open('a') as stream:
            stream.writelines(json.dumps(r, ensure_ascii=False) + '\n' for r in partial)
    if args.resume:  # 先写临时文件再替换，重写途中被停也不丢已完成的行
        tmp = out / 'results.jsonl.tmp'
        tmp.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in prior_rows))
        os.replace(tmp, out / 'results.jsonl')
        (out / REJECTED_FILE).unlink(missing_ok=True)  # 已挪进 partial.jsonl
    done = frozenset((r['dialogue'], r['rep']) for r in prior_rows)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')
    part = out / 'ledger-parts' / f"{stamp}-{os.getpid()}.json"
    part.parent.mkdir(exist_ok=True)
    chain, judge = make_chain(args), make_judge(args)
    if hasattr(chain, 'prepare'):
        chain.prepare(dialogues, args.reps, out)

    def on_row(r):
        print(f"{r['dialogue']}/{r['session']}/{r['turn']} r{r['rep']} {r.get('verdict', '-')}", flush=True)
        if hasattr(chain, 'ledger'):  # 每行都落一次作答记账，进程中途被停也不丢
            part.write_text(json.dumps(chain.ledger(), ensure_ascii=False))

    try:
        rows = run(chain, judge, dialogues, reps=args.reps, out_dir=out, max_cny=cap, on_row=on_row,
                   skip=done, prior_cny=prior_cny, prior_dearest=prior_dearest)
        if hasattr(chain, 'ledger'):
            part.write_text(json.dumps(chain.ledger(), ensure_ascii=False))
        # 高德只记本次进程的调用；续跑之前用掉的次数在日计数文件里（跨进程共用），不在这里
        args.amap_ledger = chain.amap_ledger() if hasattr(chain, 'amap_ledger') else None
    finally:
        if hasattr(chain, 'finish'):
            chain.finish()
    args.stopped = rows.stopped
    args.answer_ledger = _saved_ledger(out)
    write_outputs(out, prior_rows + list(rows), args, started)
    if rows.stopped:
        print(rows.stopped, flush=True)


def _run_args(args):
    # 题集和代码也要一致，否则同一份结果会混进两版；上限也算参数：到上限停下后不能靠调高上限续跑
    commit = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    keys = ('chain', 'profile', 'mode', 'files', 'splits', 'sources', 'ids', 'reps', 'judge', 'judge_model', 'release',
            'shard', 'max_cny')
    return {**{k: getattr(args, k, None) for k in keys}, 'cases_digest': case_lib.digest(), 'source_commit': commit}


def _complete_only(rows, dialogues):
    """只留整段跑完的 (对话, 第几次)：行数等于该段的轮数（不适用的段等于判定轮数）。"""
    turns = {d['id']: sum(len(s['turns']) for s in d['sessions']) for d in dialogues}
    judged = {d['id']: len(list(case_lib.judged_turns(d))) for d in dialogues}
    groups = {}
    for r in rows:
        groups.setdefault((r['dialogue'], r['rep']), []).append(r)
    keep, partial = [], []
    for (dialogue, _rep), group in groups.items():
        # 缺能力的段只写判定轮，且每行都不适用；高德到日上限的行也是 not_applicable，但那一段照常跑完每一轮，
        # 要按全部轮数算（#2897 审查）
        first = group[0]
        unsupported = first.get('verdict') == 'not_applicable' and 'amap_cap' not in first.get('flags', ())
        need = judged[dialogue] if unsupported else turns.get(dialogue)
        (keep if len(group) == need else partial).extend(group)
    return keep, partial


def _read_rows(path):
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()] if path.exists() else []


def _saved_ledger(out):
    """把 ledger-parts/ 下每次运行的作答记账按模型相加。"""
    total = {}
    for path in sorted((Path(out) / 'ledger-parts').glob('*.json')):
        for key, item in json.loads(path.read_text()).items():
            into = total.setdefault(key, {'calls': 0, 'prompt_tokens': 0, 'completion_tokens': 0, 'cny': '0'})
            for field in ('calls', 'prompt_tokens', 'completion_tokens'):
                into[field] += item[field]
            into['cny'] = str(Decimal(into['cny']) + Decimal(item['cny']))
    return total


def _ledger_total(ledger):
    return sum((Decimal(item['cny']) for item in ledger.values()), Decimal('0'))


def write_outputs(out, rows, args, started):
    summary = summarize(rows, reps=args.reps)
    # 分开记账：作答一侧按模型（DeepSeek、通义结构化调用），评委单列
    summary['ledger'] = {'answer': getattr(args, 'answer_ledger', None) or {},
                         'judge': judge_ledger(list(rows) + getattr(args, 'partial_rows', []),
                                               f'{args.judge}:{args.judge_model}')}
    # 两边 ledger 都含续跑时整段重跑掉的半截行；按行的 cost 和通过率只算整段跑完的
    if getattr(args, 'amap_ledger', None) is not None:
        summary['ledger']['amap'] = args.amap_ledger  # 高德按接口分开记，便于和现网分开统计
    commit = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    meta = dict(chain=args.chain, profile=args.profile, mode=args.mode, judge=f'{args.judge}:{args.judge_model}',
                reps=args.reps, splits=args.splits or list(case_lib.SPLITS), sources=args.sources, ids=args.ids,
                cases_digest=case_lib.digest(), source_commit=commit, live_approval=args.live_approval,
                shard=getattr(args, 'shard', None), merged_from=getattr(args, 'merged_from', None),
                rejudged_from=getattr(args, 'rejudged_from', None),
                max_cny=getattr(args, 'max_cny', None), cap_cny=getattr(args, 'cap_cny', None),
                stopped=getattr(args, 'stopped', None),
                started=started, finished=datetime.now(timezone.utc).isoformat(timespec='seconds'))
    (out / 'summary.json').write_text(json.dumps(dict(meta=meta, summary=summary), ensure_ascii=False, indent=1))
    (out / 'report.md').write_text(markdown(summary, meta, first_failures(rows)))
    print(json.dumps(dict(out=str(out), runs=summary['runs'], all_reps_pass=summary['all_reps_pass'],
                          cost=summary['cost_cny'], ledger=summary['ledger']), ensure_ascii=False))


def command_merge(args):
    """把几个分片的结果合成一份报告；分片必须是同一链路、开关组、评委、次数和题集。"""
    metas, rows, ledger, amap = [], [], {}, None
    for directory in args.shards:
        directory = Path(directory)
        shard = json.loads((directory / 'summary.json').read_text())
        metas.append(shard['meta'])
        part = (shard['summary'].get('ledger') or {}).get('amap')
        if part is not None:  # 高德账本：次数、被拒次数、按接口逐项相加
            amap = amap or dict(calls=0, refused=0, by_path={}, daily_cap=part.get('daily_cap'))
            amap['calls'] += part['calls']
            amap['refused'] += part['refused']
            for path, count in part['by_path'].items():
                amap['by_path'][path] = amap['by_path'].get(path, 0) + count
        for key, item in (shard['summary'].get('ledger') or {}).get('answer', {}).items():
            total = ledger.setdefault(key, {'calls': 0, 'prompt_tokens': 0, 'completion_tokens': 0, 'cny': '0'})
            for field in ('calls', 'prompt_tokens', 'completion_tokens'):
                total[field] += item[field]
            total['cny'] = str(Decimal(total['cny']) + Decimal(item['cny']))
        for line in (directory / 'results.jsonl').read_text().splitlines():
            row = json.loads(line)
            # 模型输入留在各分片目录里，合并后的路径写成「分片目录名/原路径」
            row['model_inputs'] = [f'{directory.name}/{p}' if isinstance(p, str) else p
                                   for p in row.get('model_inputs', [])]
            rows.append(row)
    keys = ('chain', 'profile', 'mode', 'judge', 'reps', 'cases_digest', 'source_commit', 'splits', 'sources',
            'ids', 'max_cny', 'live_approval')
    for key in keys:
        if len({json.dumps(m.get(key)) for m in metas}) != 1:
            raise SystemExit(f'分片的 {key} 不一致，不能合并')
    if len({str(Path(d).resolve()) for d in args.shards}) != len(args.shards):
        raise SystemExit('同一个分片目录传了不止一次')
    shards = [m.get('shard') for m in metas]
    if None in shards:
        raise SystemExit('只能合并带 --shard 跑出来的分片')
    totals = {s.split('/')[1] for s in shards}
    if len(totals) != 1 or sorted(int(s.split('/')[0]) for s in shards) != list(range(1, int(next(iter(totals))) + 1)):
        raise SystemExit(f'分片不齐：{sorted(shards)}，要 1/N 到 N/N 各一份')
    first = metas[0]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=False)
    with (out / 'results.jsonl').open('w') as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + '\n')
    ns = argparse.Namespace(chain=first['chain'], profile=first['profile'], mode=first['mode'],
                            judge=first['judge'].split(':')[0], judge_model=first['judge'].split(':', 1)[1],
                            reps=first['reps'], splits=first['splits'], sources=first['sources'], ids=first['ids'],
                            live_approval=first['live_approval'], shard=None,
                            merged_from=[str(Path(d).resolve()) for d in args.shards],
                            max_cny=first.get('max_cny'), cap_cny=None, answer_ledger=ledger, amap_ledger=amap,
                            stopped='；'.join(f"{Path(d).name}：{m['stopped']}" for d, m in zip(args.shards, metas)
                                             if m.get('stopped')) or None)
    write_outputs(out, rows, ns, min(m['started'] for m in metas))


def command_judge(args):
    """只评判：读一份作答结果（run 或 merge 的输出目录），按题集重算判据，结果写到新目录。"""
    from eval.multiturn.rejudge import rejudge
    source = Path(args.answers)
    meta = json.loads((source / 'summary.json').read_text())['meta']
    if meta.get('cases_digest') != case_lib.digest():
        raise SystemExit('作答结果的题集摘要和当前题集不同，不能重判（判据可能已经改了）')
    paid = args.judge == 'dashscope'
    if paid and (not args.live_approval or args.max_cny is None):
        raise SystemExit('真评委要 --live-approval 和 --max-cny')
    try:
        cap = None if args.max_cny is None else Decimal(args.max_cny)
    except ArithmeticError:
        raise SystemExit('--max-cny 要写成正数（元）') from None
    if cap is not None and (not cap.is_finite() or cap <= 0):
        raise SystemExit('--max-cny 要写成有限的正数（元）')
    judge = make_judge(args)  # 先建评委（缺密钥等就停），再建输出目录，失败不留空目录
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=False)
    started = datetime.now(timezone.utc).isoformat(timespec='seconds')
    rows, stopped = rejudge(_read_rows(source / 'results.jsonl'), case_lib.load(None), judge, source,
                            max_cny=cap, on_row=lambda r: print(
                                f"{r['dialogue']}/{r['session']}/{r['turn']} r{r['rep']} {r.get('verdict', '-')}",
                                flush=True))
    with (out / 'results.jsonl').open('w') as stream:
        stream.writelines(json.dumps(r, ensure_ascii=False) + '\n' for r in rows)
    missing = sum(1 for r in rows if (r.get('evidence') or {}).get('inputs_missing'))
    if missing:
        print(f'注意：{missing} 轮找不到模型请求文件，评委没看到这些轮的资料', flush=True)
    notes = [n for n in (f"作答时：{meta['stopped']}" if meta.get('stopped') else None, stopped,
                         f'{missing} 轮找不到模型请求文件' if missing else None) if n]
    ns = argparse.Namespace(chain=meta['chain'], profile=meta['profile'], mode=meta['mode'], judge=args.judge,
                            judge_model=args.judge_model, reps=meta['reps'], splits=meta['splits'],
                            sources=meta['sources'], ids=meta['ids'], live_approval=args.live_approval,
                            rejudged_from=dict(path=str(source.resolve()), source_commit=meta.get('source_commit'),
                                               judge=meta.get('judge')),
                            max_cny=args.max_cny, cap_cny=args.max_cny, stopped='；'.join(notes) or None)
    write_outputs(out, rows, ns, started)
    if stopped:
        print(stopped, flush=True)


def command_inventory(args):
    dialogues = case_lib.load(args.files)
    print(json.dumps(case_lib.inventory(dialogues), ensure_ascii=False, indent=1))


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m eval.multiturn', description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    r = sub.add_parser('run')
    r.add_argument('--chain', default='local', help='fake、local 或 module:factory')
    r.add_argument('--profile', default='hk-live', help='开关组：profiles/ 下的文件名')
    r.add_argument('--mode', default='fixture', choices=('fixture', 'live'))
    r.add_argument('--live-approval', help='真模型运行的批准记录（谁、何时、上限）')
    r.add_argument('--allow-live-amap', help='允许用现网高德 key 的批准记录；本机 key 是现网那把时，不给就拒跑')
    r.add_argument('--files', nargs='*', help='只用这些题集文件（不带 .json）')
    r.add_argument('--splits', nargs='*', choices=case_lib.SPLITS)
    r.add_argument('--sources', nargs='*')
    r.add_argument('--ids', nargs='*')
    r.add_argument('--reps', type=int, default=3)
    r.add_argument('--judge', default='none', choices=('none', 'fake', 'dashscope'))
    r.add_argument('--judge-model', default='qwen-max')
    r.add_argument('--release', action='store_true', help='发版前：允许跑封存集')
    r.add_argument('--shard', help='i/N：只跑第 i 份（按对话轮转分），几份并行后用 merge 合并')
    r.add_argument('--resume', action='store_true', help='续跑：同一 --out 目录，只跑还没写进 results.jsonl 的对话')
    r.add_argument('--max-cny', help='硬费用上限（元，作答加评委）；真模型必填，分片时写总数')
    r.add_argument('--out', required=True)
    r.set_defaults(func=command_run)
    m = sub.add_parser('merge')
    m.add_argument('shards', nargs='+')
    m.add_argument('--out', required=True)
    m.set_defaults(func=command_merge)
    j = sub.add_parser('judge', help='只评判：拿已跑完的作答结果换评委重判，不再作答')
    j.add_argument('answers', help='run 或 merge 的输出目录')
    j.add_argument('--judge', default='fake', choices=('none', 'fake', 'dashscope'))
    j.add_argument('--judge-model', default='qwen-max')
    j.add_argument('--live-approval', help='真评委的批准记录（谁、何时、上限）')
    j.add_argument('--max-cny', help='评委费用硬上限（元）；真评委必填')
    j.add_argument('--out', required=True)
    j.set_defaults(func=command_judge)
    i = sub.add_parser('inventory')
    i.add_argument('--files', nargs='*')
    i.set_defaults(func=command_inventory)
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == '__main__':
    main()
