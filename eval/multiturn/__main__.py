"""命令行：跑多轮回归集、出报告（#2647 / #2651）。

    # 执行器自测（假模型，零费用，需要本机 PG）
    CJ_ENV=local uv run --locked python -B -m eval.multiturn run --chain local --profile hk-live \
        --mode fixture --ids gp-01 --reps 1 --judge none --out /private/tmp/mt-selftest

    # 基线（真模型，需批准记录）
    CJ_ENV=local uv run --locked python -B -m eval.multiturn run --chain local --profile hk-live \
        --mode live --live-approval '<总控批准的消息时间与上限>' --splits optimize validate \
        --reps 3 --judge claude --out <目录>

    # 只评判：拿已跑完的作答结果换评委重判，不再作答（#2648；作答用 run --judge none）
    uv run --locked python -B -m eval.multiturn judge <作答结果目录> --judge claude \
        --live-approval '<批准记录>' --max-cny 5 --out <目录>

    # 只看题集数量与分类
    uv run --locked python -B -m eval.multiturn inventory
"""
import argparse
import hashlib
from collections import Counter
from datetime import datetime, timezone
import importlib
import json
import os
from pathlib import Path
import subprocess

from cj_strict_json import reject_duplicates
from eval.dashscope_budget import DashScopeDay, RunGuard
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


JUDGES = ('none', 'fake', *judge_lib.VENDORS)


def resolve_judge_model(args):
    """没写 --judge-model 时用该厂商的默认评委；none / fake 沿用 qwen-max（与旧结果的参数一致，续跑不受影响）。"""
    if args.judge_model is None:
        args.judge_model = judge_lib.VENDORS[args.judge]['default'] if args.judge in judge_lib.VENDORS else 'qwen-max'


def check_vendor(args, chain, profile):
    """不评同厂商（#2648）：评委厂商和开关组里作答模型的厂商相同时，照跑，但结果标成“同厂商评判，仅供参考”、
    单独统计（JT 12-09：先只有千问一家评委，通义作答的轮没有独立评委）。

    记下 args.answer_vendor 和 args.same_vendor_reference（只有真同厂商时才为真）；每行另记 judge_same_vendor。
    自定义链路（module:factory）判断不了作答厂商，真评委要加 --allow-same-vendor 表示自己核对过。"""
    args.answer_vendor, args.same_vendor_reference = None, False
    if args.judge not in judge_lib.VENDORS or chain == 'fake':
        return
    if chain != 'local':
        if not args.allow_same_vendor:
            raise SystemExit(f'链路 {chain} 判断不了作答厂商；确认评委 {args.judge} 不同厂商（或只作对照）后加 --allow-same-vendor')
        args.answer_vendor = 'unknown'
        return
    from eval.multiturn.local_chain import load_profile
    args.answer_vendor = judge_lib.answer_vendor(load_profile(profile)['env'])
    if args.judge == args.answer_vendor:
        # JT 12-09：只有千问一家评委时，通义作答的轮没有独立评委，照跑，但标成“同厂商评判，仅供参考”、单独统计
        args.same_vendor_reference = True
        print(f'评委 {args.judge} 和作答模型同厂商（开关组 {profile}）：结果标成“同厂商评判，仅供参考”', flush=True)


OUTBOUND_CHAINS = ('local', 'fake')


def check_outbound(judge, chain):
    """出境数据（#2648）：送给境外评委（Claude、ChatGPT）的只能是合成题和本机产品链路的作答、工具返回、事实卡，
    不能含任何香港真实用户数据。只认两种链路：``local``（组装时已断言合成号、CJ_ENV=local、本次起的私有 PG，
    见 local_chain.assert_synthetic_only）和 ``fake``；自定义链路、读别处结果的一律拒跑。逐行原话另在 rejudge 里核对。"""
    if judge_lib.VENDORS.get(judge, {}).get('abroad') and chain not in OUTBOUND_CHAINS:
        raise SystemExit(f'境外评委 {judge} 只评本机合成号链路（{"/".join(OUTBOUND_CHAINS)}）的结果，这份来自 {chain}')


def make_judge(args):
    if args.judge == 'none':
        return judge_lib.NoJudge()
    if args.judge == 'fake':
        return judge_lib.FakeJudge()
    from eval.multiturn.keychain import keychain
    spec = judge_lib.VENDORS[args.judge]
    try:
        key = keychain(spec['keychain'])
    except ValueError:
        if spec.get('optional'):
            args.judge_skipped = f"钥匙串里没有 {spec['keychain']}，评委 {args.judge} 跳过，评委判据记为未判"
            print(args.judge_skipped, flush=True)
            return judge_lib.SkippedJudge(args.judge, args.judge_skipped)
        raise SystemExit(f"钥匙串里没有评测专用密钥 {spec['keychain']}（不打印）；不用现网密钥评测") from None
    try:
        if spec['kind'] == 'anthropic':
            judge = judge_lib.ClaudeJudge(args.judge_model, key)
        else:
            judge = judge_lib.ChatJudge(args.judge, args.judge_model, key)
    except ValueError as error:
        raise SystemExit(str(error)) from None
    args.judge_wire = judge.wire_model
    return judge


def check_judge_allowed(args):
    """千问评委已停用（总控 1227，JT：只换评委）。被测回答仍可以用百炼生成。"""
    if args.judge == 'dashscope':
        raise SystemExit('千问评委已停用（总控 1227）：评委只用 Claude 或 ChatGPT')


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
    check_judge_allowed(args)
    resolve_judge_model(args)
    check_vendor(args, args.chain, args.profile)
    check_outbound(args.judge, args.chain)
    paid = args.mode == 'live' or args.judge in judge_lib.VENDORS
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
    # 百炼日上限（作答一侧）：读 key、建输出目录之前先看当天是否已满
    daily = DashScopeDay() if args.mode == 'live' else None
    if daily:
        daily.check()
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
    if daily and args.chain not in ('fake', 'local') and not hasattr(chain, 'dashscope_spent'):
        raise SystemExit('真模型链路要实现 dashscope_spent()，否则百炼日上限记不到账')
    judge.same_vendor = args.same_vendor_reference
    record = json.loads((out / 'run.json').read_text())
    skipped = getattr(args, 'judge_skipped', None)
    if prior_rows and record.get('judge_skipped') != skipped:  # 跳过评委跑的一半和真评委跑的一半不能混在一起
        raise SystemExit(f"续跑时评委状态和原来不同（原来：{record.get('judge_skipped') or '正常评判'}；"
                         f"现在：{skipped or '正常评判'}），换个目录重跑")
    record['judge_skipped'] = skipped
    (out / 'run.json').write_text(json.dumps(record, ensure_ascii=False))
    if hasattr(chain, 'prepare'):
        chain.prepare(dialogues, args.reps, out)

    def on_row(r):
        print(f"{r['dialogue']}/{r['session']}/{r['turn']} r{r['rep']} {r.get('verdict', '-')}", flush=True)
        if hasattr(chain, 'ledger'):  # 每行都落一次作答记账，进程中途被停也不丢
            part.write_text(json.dumps(chain.ledger(), ensure_ascii=False))

    try:
        rows = run(chain, judge, dialogues, reps=args.reps, out_dir=out, max_cny=cap, on_row=on_row,
                   skip=done, prior_cny=prior_cny, prior_dearest=prior_dearest,
                   daily=RunGuard(daily, chain if hasattr(chain, 'dashscope_spent') else None) if daily else None)
        if hasattr(chain, 'ledger'):
            part.write_text(json.dumps(chain.ledger(), ensure_ascii=False))
        # 高德只记本次进程的调用；续跑之前用掉的次数在日计数文件里（跨进程共用），不在这里
        args.amap_ledger = chain.amap_ledger() if hasattr(chain, 'amap_ledger') else None
    finally:
        if hasattr(chain, 'finish'):
            chain.finish()
    args.planned_dialogues = [d['id'] for d in dialogues]
    args.pending_judgments = []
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


def _read_json(raw):
    return json.loads(raw, object_pairs_hook=reject_duplicates(SystemExit, '评测文件含重复字段'))


def _read_rows(path):
    return [_read_json(x) for x in path.read_text().splitlines() if x.strip()] if path.exists() else []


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
    commit = getattr(args, 'source_commit', None) or subprocess.run(
        ['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    meta = dict(chain=args.chain, profile_digest=(args.profile_digest if hasattr(args, 'profile_digest')
                                    else _profile_digest(args.profile)),
                planned_splits=_planned_splits(getattr(args, 'planned_dialogues', None)), profile=args.profile, mode=args.mode, judge=f'{args.judge}:{args.judge_model}',
                reps=args.reps, splits=args.splits or list(case_lib.SPLITS), sources=args.sources, ids=args.ids,
                cases_digest=case_lib.digest(), source_commit=commit, live_approval=args.live_approval,
                planned_dialogues=args.planned_dialogues, pending_judgments=args.pending_judgments,
                shard=getattr(args, 'shard', None), merged_from=getattr(args, 'merged_from', None),
                rejudged_from=getattr(args, 'rejudged_from', None),
                same_vendor_reference=bool(getattr(args, 'same_vendor_reference', False)),
                answer_vendor=getattr(args, 'answer_vendor', None), judge_wire_model=getattr(args, 'judge_wire', None),
                judge_served_models=sorted({r['judge_served_model'] for r in rows if r.get('judge_served_model')}),
                inputs_missing_turns=getattr(args, 'inputs_missing_turns', None),
                judge_skipped=getattr(args, 'judge_skipped', None),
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
            'ids', 'max_cny', 'live_approval', 'judge_skipped', 'same_vendor_reference', 'judge_wire_model',
            'profile_digest')
    for key in keys:
        if len({json.dumps(m.get(key)) for m in metas}) != 1:
            raise SystemExit(f'分片的 {key} 不一致，不能合并')
    if len({str(Path(d).resolve()) for d in args.shards}) != len(args.shards):
        raise SystemExit('同一个分片目录传了不止一次')
    answer_commits = {(m.get('rejudged_from') or {}).get('source_commit') or m.get('source_commit') for m in metas}
    if len(answer_commits) > 1:
        raise SystemExit('分片的作答提交不一致，不能合并')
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
                            same_vendor_reference=any(m.get('same_vendor_reference') for m in metas),
                            answer_vendor=first.get('answer_vendor'), judge_wire=first.get('judge_wire_model'),
                            judge_skipped=first.get('judge_skipped'), profile_digest=first.get('profile_digest'),
                            rejudged_from=dict(source_commit=answer_commits.pop()),
                            source_commit=first.get('source_commit'),
                            stopped='；'.join(f"{Path(d).name}：{m['stopped']}" for d, m in zip(args.shards, metas)
                                             if m.get('stopped')) or None)
    ns.planned_dialogues = None
    ns.pending_judgments = []
    if all(m.get('planned_dialogues') for m in metas):
        ns.planned_dialogues = [d for m in metas for d in m['planned_dialogues']]
    write_outputs(out, rows, ns, min(m['started'] for m in metas))


def command_judge(args):
    """只评判：读一份作答结果（run 或 merge 的输出目录），按题集重算判据，结果写到新目录。"""
    from eval.multiturn.rejudge import rejudge
    source = Path(args.answers)
    meta = json.loads((source / 'summary.json').read_text())['meta']
    if meta.get('cases_digest') != case_lib.digest():
        raise SystemExit('作答结果的题集摘要和当前题集不同，不能重判（判据可能已经改了）')
    check_judge_allowed(args)
    resolve_judge_model(args)
    check_vendor(args, meta.get('chain'), meta.get('profile'))
    check_outbound(args.judge, meta.get('chain'))
    paid = args.judge in judge_lib.VENDORS
    if paid and (not args.live_approval or args.max_cny is None):
        raise SystemExit('真评委要 --live-approval 和 --max-cny')
    try:
        cap = None if args.max_cny is None else Decimal(args.max_cny)
    except ArithmeticError:
        raise SystemExit('--max-cny 要写成正数（元）') from None
    if cap is not None and (not cap.is_finite() or cap <= 0):
        raise SystemExit('--max-cny 要写成有限的正数（元）')
    judge = make_judge(args)  # 先建评委（缺密钥等就停），再建输出目录，失败不留空目录
    judge.same_vendor = args.same_vendor_reference
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=False)
    started = datetime.now(timezone.utc).isoformat(timespec='seconds')
    answers = _read_rows(source / 'results.jsonl')
    rows, stopped = rejudge(answers, case_lib.load(None), judge, source,
                            max_cny=cap, on_row=lambda r: print(
                                f"{r['dialogue']}/{r['session']}/{r['turn']} r{r['rep']} {r.get('verdict', '-')}",
                                flush=True))
    with (out / 'results.jsonl').open('w') as stream:
        stream.writelines(json.dumps(r, ensure_ascii=False) + '\n' for r in rows)
    missing = sum(1 for r in rows if (r.get('evidence') or {}).get('inputs_missing'))
    if missing:
        print(f'注意：{missing} 轮找不到模型请求文件，评委没看到这些轮的资料', flush=True)
    notes = [n for n in (f"作答时：{meta['stopped']}" if meta.get('stopped') else None, stopped) if n]
    ns = argparse.Namespace(chain=meta['chain'], profile=meta['profile'], mode=meta['mode'], judge=args.judge,
                            judge_model=args.judge_model, reps=meta['reps'], splits=meta['splits'],
                            sources=meta['sources'], ids=meta['ids'], live_approval=args.live_approval,
                            rejudged_from=dict(path=str(source.resolve()),
                                               source_commit=((meta.get('rejudged_from') or {}).get('source_commit')
                                                              or meta.get('source_commit')),
                                               judge=meta.get('judge')),
                            same_vendor_reference=args.same_vendor_reference, answer_vendor=args.answer_vendor,
                            judge_wire=getattr(args, 'judge_wire', None), inputs_missing_turns=missing or None,
                            judge_skipped=getattr(args, 'judge_skipped', None),
                            max_cny=args.max_cny, cap_cny=args.max_cny, stopped='；'.join(notes) or None,
                            profile_digest=meta.get('profile_digest'))
    ns.planned_dialogues = meta.get('planned_dialogues')
    # 重判中断时，剩下的轮已有作答，不能算作链路未跑。
    ns.pending_judgments = [*meta.get('pending_judgments', []),
                            *[[r['dialogue'], r['rep'], r['session'], r['turn']]
                              for r in answers[len(rows):] if r.get('judged', True)]]
    write_outputs(out, rows, ns, started)
    if stopped:
        print(stopped, flush=True)


def _profile_digest(name):
    """开关组解析后的内容摘要：推荐门槛用它把“候选”绑到具体的开关取值，而不是只认名字。自定义链路没有开关组则为 None。"""
    from eval.multiturn.local_chain import load_profile
    try:
        profile = load_profile(name, fixture=True)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return hashlib.sha256(json.dumps(profile, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _planned_splits(ids):
    """计划对话实际属于哪几个分组。推荐门槛用它核对“验证份跑过”，不信 --splits（只给 --ids 时它是全部三份）。"""
    if not ids:
        return None
    wanted = set(ids)
    return sorted({d['split'] for d in case_lib.load() if d['id'] in wanted})


def _judged_dir(path):
    """读一份判过的结果。评委被跳过的（缺 Key，判据全是“未判”）不能拿去配对或合议，当成真评判会得出没有意义的数字。"""
    path = Path(path)
    meta = _read_json((path / 'summary.json').read_bytes())['meta']
    if meta.get('judge_skipped'):
        raise SystemExit(f"{path} 的评委被跳过（{meta['judge_skipped']}），不能配对或合议")
    return meta, _read_rows(path / 'results.jsonl')


def command_pair(args):
    """同轮配对：两份判过的结果按同一轮配对，报通过率差和按对话重抽样的区间（不花钱）。"""
    from eval.multiturn.compare import pair, pair_markdown
    from eval.multiturn.labels import receipts
    (meta_a, rows_a), (meta_b, rows_b) = _judged_dir(args.a), _judged_dir(args.b)
    if meta_a.get('cases_digest') != meta_b.get('cases_digest'):
        raise SystemExit('两份结果的题集摘要不同，不能配对')
    if meta_a.get('judge') != meta_b.get('judge'):
        raise SystemExit(f"两份结果的评委不同（{meta_a.get('judge')} / {meta_b.get('judge')}），先用 judge 子命令换成同一评委")
    same_a, same_b = bool(meta_a.get('same_vendor_reference')), bool(meta_b.get('same_vendor_reference'))
    if same_a != same_b:  # 例如千问评 DeepSeek 对千问评通义：一边是独立评委、一边是同厂商，不能放在一起比
        raise SystemExit(f"一份是同厂商评判（仅供参考）、一份不是（{args.a}: {same_a} / {args.b}: {same_b}），不能配对；"
                         '换一家和两边作答都不同厂商的评委再比')
    if meta_a.get('judge_wire_model') != meta_b.get('judge_wire_model'):
        raise SystemExit('两份结果的评委请求型号不同，不能配对')
    if meta_a.get('judge_served_models') != meta_b.get('judge_served_models'):
        raise SystemExit('两份结果的评委回执型号不同，不能配对')
    try:
        result = pair(rows_a, rows_b, meta_a=meta_a, meta_b=meta_b)
    except ValueError as error:
        raise SystemExit(str(error)) from None
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=False)
    labels = (args.label_a or meta_a.get('profile') or 'A', args.label_b or meta_b.get('profile') or 'B')
    result.update(a=str(Path(args.a).resolve()), b=str(Path(args.b).resolve()), labels=list(labels),
                  cases_digest=meta_a.get('cases_digest'), judge=meta_a.get('judge'), same_vendor_reference=same_a,
                  binding={side: {**{k: meta.get(k) for k in ('profile', 'profile_digest')},
                                  'splits': meta.get('planned_splits'),
                                  'source_commit': (meta['rejudged_from'].get('source_commit') if meta.get('rejudged_from')
                                    else meta.get('source_commit'))}
                           for side, meta in (('a', meta_a), ('b', meta_b))},
                  judge_wire_model=meta_a.get('judge_wire_model'), judge_served_models=meta_a.get('judge_served_models'),
                  receipts_a=receipts(rows_a, meta_a.get('judge_served_models') or []),
                  receipts_b=receipts(rows_b, meta_b.get('judge_served_models') or []),
                  fixture=any(m.get('mode') != 'live' or m.get('chain') != 'local'
                              or m['judge'].split(':')[0] in ('fake', 'none') for m in (meta_a, meta_b)))
    (out / 'pair.json').write_text(json.dumps(result, ensure_ascii=False, indent=1))
    (out / 'pair.md').write_text(pair_markdown(result, *labels))
    print(json.dumps({k: result[k] for k in ('n', 'a_pass', 'b_pass', 'diff', 'interval')}, ensure_ascii=False))


def command_panel(args):
    """多评委合议：同一份回答的几份评判逐条取多数，并报两两一致率（不花钱）。"""
    from eval.multiturn.compare import panel, panel_markdown
    results, sources, vendors, reference = {}, set(), set(), set()
    for directory in args.judged:
        meta, rows = _judged_dir(directory)
        name = meta.get('judge')
        vendor = name.split(':')[0]
        if name in results:
            raise SystemExit(f'评委 {name} 传了不止一份')
        if vendor in judge_lib.VENDORS and vendor in vendors:
            raise SystemExit(f'同一厂商 {vendor} 的两个型号不能各算一票')
        if meta.get('same_vendor_reference'):
            reference.add(name)  # 同厂商：只列出、不投票
        vendors.add(vendor)
        results[name] = rows
        sources.add((meta.get('rejudged_from') or {}).get('path') or str(Path(directory).resolve()))
    if len(results) < 2:
        raise SystemExit('合议至少要两家评委')
    if len(sources) != 1:
        raise SystemExit(f'几份评判不是来自同一份作答结果：{sorted(sources)}')
    try:
        merged, table, missing = panel(results, frozenset(reference))
    except ValueError as error:
        raise SystemExit(str(error)) from None
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=False)
    with (out / 'results.jsonl').open('w') as stream:
        stream.writelines(json.dumps(r, ensure_ascii=False) + '\n' for r in merged)
    names = sorted(results)
    (out / 'panel.json').write_text(json.dumps(dict(judges=names, source=next(iter(sources)), agreement=table,
                                                    missing_turns=missing, reference_only=sorted(reference),
                                                    verdicts=dict(Counter(r.get('verdict') for r in merged))),
                                               ensure_ascii=False, indent=1))
    (out / 'panel.md').write_text(panel_markdown(table, names, missing, reference))
    print(json.dumps(dict(judges=names, reference_only=sorted(reference), missing_turns=missing,
                          verdicts=dict(Counter(r.get('verdict') for r in merged))), ensure_ascii=False))


def _labelled_runs(specs):
    """--run 名字=目录：读判过的结果；题集必须和现在的一样（判定问题要对得上）。"""
    runs = {}
    for spec in specs:
        name, _, path = spec.partition('=')
        if not name or not path or '/' in name or name in runs:
            raise SystemExit(f'--run 要写成 名字=目录，名字不重复、不含 /：{spec}')
        meta, rows = _judged_dir(path)
        if meta.get('cases_digest') != case_lib.digest():
            raise SystemExit(f'{path} 的题集和现在的不同，判定问题对不上')
        runs[name] = (Path(path), meta, rows)
    return runs


def _write_new(path, text):
    path = Path(path)
    if path.exists():
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def command_labels(args):
    """人工标注与评委误差（不花钱）：出盲标材料、核对标注、两人比对、误差报告、推荐门槛。"""
    from eval.multiturn import labels as lab
    if args.action in ('agree', 'report'):
        if not args.packet:
            raise SystemExit('标注和校准要提供 --packet')
        raw = Path(args.packet).read_bytes()
        packet_sha256 = hashlib.sha256(raw).hexdigest()
        made = _read_json(raw)
    if args.action == 'packet':
        dialogues = case_lib.load(None)
        made = lab.packet(_labelled_runs(args.run), dialogues, size=args.size, seed=args.seed)
        _write_new(args.out, json.dumps(made, ensure_ascii=False, indent=1))
        print(json.dumps(dict(items=len(made['ids']), strata=made['strata']), ensure_ascii=False))
    elif args.action == 'verify':
        made = _read_json(Path(args.packet).read_bytes())
        count = lab.verify(made, _labelled_runs(args.run), case_lib.load(None))
        for path in args.labels:
            lab.check_labels(made, _read_rows(Path(path)), path)
        print(json.dumps(dict(items=count, labels_checked=len(args.labels)), ensure_ascii=False))
    elif args.action == 'agree':
        a = lab.check_labels(made, _read_rows(Path(args.a)), args.a)
        b = lab.check_labels(made, _read_rows(Path(args.b)), args.b)
        result = lab.agree(a, b, extra=args.extra, seed=made['seed'])
        result.update(a=args.a, b=args.b, packet=str(Path(args.packet).resolve()), packet_sha256=packet_sha256)
        result['for_jt']['packet_sha256'] = packet_sha256
        _write_new(args.out, json.dumps(result, ensure_ascii=False, indent=1))
        print(json.dumps({k: result[k] for k in ('criteria', 'agreed', 'kappa')} |
                         {'for_jt': len(result['for_jt']['contested']) + len(result['for_jt']['spot_check'])},
                         ensure_ascii=False))
    elif args.action == 'report':
        agreed = _read_json(Path(args.agreement).read_bytes())
        if agreed.get('packet_sha256') != packet_sha256:
            raise SystemExit('标注未绑定此份盲标材料，请用原材料重新执行 agree')
        spot_checks = lab.review_sample(made, agreed)
        decisions = _read_rows(Path(args.jt)) if args.jt else []
        # 旧裁定无法证明对应哪份回答。保留未裁定分析，不覆盖金标，也不抵扣待核判据。
        unbound = 0
        if decisions and all('packet_sha256' not in row for row in decisions):
            unbound, decisions = len(decisions), []
        if decisions and (agreed['for_jt'].get('packet_sha256') != packet_sha256
                          or any(row.get('packet_sha256') != packet_sha256 for row in decisions)):
            raise SystemExit('JT 裁定或抽查名单与本批盲标材料不一致或缺少绑定，拒绝整份裁定')
        pending = lab.pending_reviews(agreed, decisions)
        gold = lab.apply_jt(agreed['gold'], decisions)
        if len(args.run) != 1:
            raise SystemExit('report 只对照一份评委结果：--run 写一个')
        (name, (_path, meta, rows)), = _labelled_runs(args.run).items()
        if 'weights' not in made:
            raise SystemExit('report 要 --packet（带抽样权重）：分层抽样下不加权的率有偏')
        if not gold.keys() <= made['weights'].keys():
            raise SystemExit('标注和抽样材料不匹配，缺少权重')
        answers = {lab.item_id(name, r): r for r in rows}
        if len(answers) != len(rows):
            raise SystemExit('评委结果包含重复轮')
        sample = []
        for item in made['items']:
            key = item['id']
            if not key.startswith(name + '/'):
                continue
            row = answers.get(key)
            if row is None or row.get('answer') != lab.this_turn(item['prompt']):
                raise SystemExit(f'评委结果缺少标注时的回答或回答不一致：{key}')
            sample.append(row)
        result = lab.report(gold, name, rows, meta.get('judge'), made['weights'])
        result.update(jt_reviewed=bool(decisions) and spot_checks >= lab.EXTRA_FOR_JT and not pending,
                      jt_packet_sha256=decisions[0]['packet_sha256'] if decisions else None,
                      unbound_decisions=unbound, pending_reviews=pending,
                      spot_checks=spot_checks, packet_sha256=packet_sha256, sample_turns=len(sample),
                      receipts=lab.receipts(sample, meta.get('judge_served_models') or []),
                      judge_wire_model=meta.get('judge_wire_model'), judge_served_models=meta.get('judge_served_models'))
        _write_new(Path(args.out) / 'calibration.json', json.dumps(result, ensure_ascii=False, indent=1))
        _write_new(Path(args.out) / 'calibration.md', lab.report_markdown(result))
        print(json.dumps(dict(judge=result['judge'], criteria=len(result['by_criterion']),
                              jt_reviewed=result['jt_reviewed'], unbound_decisions=unbound), ensure_ascii=False))
    elif args.action == 'gate':
        ok, reasons = lab.recommendation(_read_json(Path(args.pair).read_bytes()),
                                         _read_json(Path(args.calibration).read_bytes()))
        print(json.dumps(dict(recommend=ok, reasons=reasons), ensure_ascii=False))
        if not ok:
            raise SystemExit(1)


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
    r.add_argument('--judge', default='none', choices=JUDGES)
    r.add_argument('--judge-model', help='评委型号；不写用该厂商的默认评委')
    r.add_argument('--allow-same-vendor', action='store_true', help='自定义链路判断不了作答厂商时，表示已核对过')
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
    j.add_argument('--judge', default='fake', choices=JUDGES)
    j.add_argument('--judge-model', help='评委型号；不写用该厂商的默认评委')
    j.add_argument('--allow-same-vendor', action='store_true', help='自定义链路判断不了作答厂商时，表示已核对过')
    j.add_argument('--live-approval', help='真评委的批准记录（谁、何时、上限）')
    j.add_argument('--max-cny', help='评委费用硬上限（元）；真评委必填')
    j.add_argument('--out', required=True)
    j.set_defaults(func=command_judge)
    pr = sub.add_parser('pair', help='同轮配对：两份判过的结果比通过率（不花钱）')
    pr.add_argument('a')
    pr.add_argument('b')
    pr.add_argument('--label-a')
    pr.add_argument('--label-b')
    pr.add_argument('--out', required=True)
    pr.set_defaults(func=command_pair)
    pa = sub.add_parser('panel', help='多评委合议：同一份回答的几份评判取多数（不花钱）')
    pa.add_argument('judged', nargs='+')
    pa.add_argument('--out', required=True)
    pa.set_defaults(func=command_panel)
    lb = sub.add_parser('labels', help='人工标注与评委误差（不花钱）')
    lb.add_argument('action', choices=('packet', 'verify', 'agree', 'report', 'gate'))
    lb.add_argument('--run', action='append', default=[], help='名字=判过的结果目录（packet、verify 可多个；report 一个）')
    lb.add_argument('--size', type=int, default=150)
    lb.add_argument('--seed', type=int, default=2648)
    lb.add_argument('--packet', help='packet 的输出文件')
    lb.add_argument('--labels', nargs='*', default=[], help='verify：要核对的标注文件')
    lb.add_argument('--extra', type=int, default=15, help='agree：两人一致的里面再抽多少轮交 JT（reminders 773 定 15）')
    lb.add_argument('--a', help='agree：标注员 A 的文件')
    lb.add_argument('--b', help='agree：标注员 B 的文件')
    lb.add_argument('--agreement', help='report：agree 的输出')
    lb.add_argument('--jt', help='report：JT 裁定 JSONL，每行带原材料 packet_sha256；缺绑定的旧文件只出未裁定分析')
    lb.add_argument('--pair', help='gate：pair 子命令的 pair.json')
    lb.add_argument('--calibration', help='gate：report 输出的 calibration.json')
    lb.add_argument('--out', help='packet、agree：输出文件；report：输出目录')
    lb.set_defaults(func=command_labels)
    i = sub.add_parser('inventory')
    i.add_argument('--files', nargs='*')
    i.set_defaults(func=command_inventory)
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == '__main__':
    main()
