"""本地链路自测（#2647）：私有 PG + 假模型，零费用、不出网。

跑一道补缺题（gp-04：说“记住慢节奏”→ 点记住 → 新对话），核对：
确认卡出现并被点上、记忆状态读得到、每轮送给模型的请求体都落了盘、结果和报告文件齐全；
每行带从请求体抽出的资料（#2648，新会话那一轮带已存记忆），产品代码来自本检出，只评判能拿这份回答重判。
pg_suites 的 multiturn_local 组调用本文件。
"""
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT)]
os.environ.setdefault('CJ_ENV', 'local')

from eval.multiturn.__main__ import main  # noqa: E402


def check(profile, effort=None):
    with tempfile.TemporaryDirectory(prefix='mt-') as folder:
        out = Path(folder) / 'run'
        main(['run', '--chain', 'local', '--profile', profile, '--mode', 'fixture', '--ids', 'gp-04',
              '--reps', '1', '--judge', 'fake', '--out', str(out)])
        efforts = []
        rows = [json.loads(line) for line in (out / 'results.jsonl').read_text().splitlines()]
        assert [(r['session'], r['turn']) for r in rows] == [('s1', 't1'), ('s1', 't2'), ('s2', 't1')], rows
        first, second = rows[0], rows[-1]
        assert first['status'] == 'completed' and first['answer'], first
        assert first['cards'] and first['ops'][0]['status'] == 'done' and 'remembered' in first['ops'][0]['detail'], first
        assert [m['slot'] for m in first['state']['memory']] == ['travel.pace'], first['state']
        assert all(m['status'] == 'active' for m in second['state']['memory']), second['state']
        keys = {'tool_results', 'fact_cards', 'route_facts', 'travel_month', 'memory'}
        assert all(set(r['evidence']) == keys for r in rows), [r['evidence'] for r in rows]
        assert all(isinstance(r['audit'], list) for r in rows), rows  # 每轮都带审计行（含 LIO_INTAKE_REJECTED）
        assert any('travel.pace' in m or 'slow' in m.lower() for m in second['evidence']['memory']), second['evidence']
        if profile == 'new-chain':
            assert all(r['status'] == 'completed' for r in rows), rows
            assert any(' outcome=answered ' in line for line in rows[1]['audit']), rows[1]['audit']
            assert any(' outcome=declined:' in line for line in first['audit']), first['audit']
            assert not any('M4_MODEL_UNKNOWN' in line for r in rows for line in r['audit']), rows
        for row in rows:
            assert row['model_inputs'], row
            for name in row['model_inputs']:
                body = json.loads((out / name).read_text())
                assert body['messages'], name
                if effort is not None and 'response_format' not in body:
                    assert body.get('reasoning_effort') == effort, (name, body.get('reasoning_effort'))
                    efforts.append(body['reasoning_effort'])
        summary = json.loads((out / 'summary.json').read_text())
        assert summary['meta']['profile'] == profile and summary['summary']['runs']['n'] == 3, summary
        print('ledger', json.dumps(summary['summary']['ledger'], ensure_ascii=False), flush=True)
        assert effort is None or efforts, 'E-5 开关组没有一次 DeepSeek 作答调用'
        assert (out / 'report.md').read_text().startswith('# 多轮回归集结果')
        main(['judge', str(out), '--judge', 'fake', '--out', str(Path(folder) / 'judged')])
        judged = [json.loads(line) for line in (Path(folder) / 'judged/results.jsonl').read_text().splitlines()]
        assert [(r['turn'], r['answer']) for r in judged] == [(r['turn'], r['answer']) for r in rows], judged
        assert [r['evidence'] for r in judged] == [r['evidence'] for r in rows]
    print('PASS multiturn local chain', profile, flush=True)


def check_fixture_city():
    with tempfile.TemporaryDirectory(prefix='mt-city-') as folder:
        out = Path(folder) / 'run'
        main(['run', '--chain', 'local', '--profile', 'new-chain', '--mode', 'fixture', '--ids', 'gp-02',
              '--reps', '1', '--judge', 'fake', '--out', str(out)])
        first, second = [json.loads(line) for line in (out / 'results.jsonl').read_text().splitlines()]
        for row in (first, second):
            assert row['status'] == 'completed', row
            assert any('510100' in (out / name).read_text() for name in row['model_inputs']), row


if __name__ == '__main__':
    for name in ('main-default', 'hk-live'):
        check(name)
    check('new-chain')
    check_fixture_city()
    check('e5-effort-max', effort='max')  # E-5 #2650：固定思考档确实送到作答请求体里
