"""Summarize perf/out/*.json (+ .samples.jsonl) into Markdown tables.   python3 report.py [label ...]"""
import json
import statistics
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent / 'out'


def samples(label, warm):
    path = OUT / f'{label}.samples.jsonl'
    if not path.exists():
        return {}
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    if not rows:
        return {}
    t0 = rows[0]['t']
    rows = [r for r in rows if r['t'] - t0 >= warm] or rows
    peak = lambda f: max((f(r) for r in rows if f(r) is not None), default=None)  # noqa: E731
    avg = lambda f: round(statistics.mean([f(r) for r in rows if f(r) is not None] or [0]), 1)  # noqa: E731
    out = {}
    for name in ('api', 'worker', 'postgres'):
        out[name + '_cpu_avg'] = avg(lambda r, n=name: r.get(n, {}).get('cpu'))
        out[name + '_cpu_max'] = peak(lambda r, n=name: r.get(n, {}).get('cpu'))
        out[name + '_mem_max'] = peak(lambda r, n=name: r.get(n, {}).get('mem_mib'))
    out['db_sessions_max'] = peak(lambda r: r.get('db_sessions'))
    out['db_active_max'] = peak(lambda r: r.get('db_active'))
    out['queued_max'] = peak(lambda r: r.get('queued_runs'))
    out['lock_waits_max'] = peak(lambda r: r.get('db_lock_waits'))
    return out


def main():
    labels = sys.argv[1:] or sorted(p.stem for p in OUT.glob('*.json') if not p.name.endswith('.samples.jsonl'))
    print('| run | users | msg/s | err % | first p50/p95/p99 s | done p50/p95/p99 s | timeline p95 ms | health p95 ms | api cpu avg/max % | worker cpu avg/max % | pg cpu avg/max % | mem max MiB api/worker/pg | db sess max (active) | queued max |')
    print('|---|---|---|---|---|---|---|---|---|---|---|---|---|---|')
    detail = []
    s = lambda v: '-' if v is None else f'{v / 1000:.1f}'  # noqa: E731
    for label in labels:
        d = json.loads((OUT / f'{label}.json').read_text())
        a = d['summary']['scenarios'].get('all', {})
        r = d['summary']['reads']
        m = samples(label, d['warmup_s'])
        print(f"| {label} | {d['users']} | {d['summary']['throughput_msg_per_s']} | {round((a.get('error_rate') or 0) * 100, 1)} | "
              f"{s(a.get('first_p50'))}/{s(a.get('first_p95'))}/{s(a.get('first_p99'))} | {s(a.get('total_p50'))}/{s(a.get('total_p95'))}/{s(a.get('total_p99'))} | "
              f"{r.get('timeline', {}).get('p95')} | {r.get('health_ready', {}).get('p95')} | "
              f"{m.get('api_cpu_avg')}/{m.get('api_cpu_max')} | {m.get('worker_cpu_avg')}/{m.get('worker_cpu_max')} | {m.get('postgres_cpu_avg')}/{m.get('postgres_cpu_max')} | "
              f"{m.get('api_mem_max')}/{m.get('worker_mem_max')}/{m.get('postgres_mem_max')} | {m.get('db_sessions_max')} ({m.get('db_active_max')}) | {m.get('queued_max')} |")
        detail.append((label, d))
    for label, d in detail:
        print(f'\n**{label}** per scenario (n / ok / error causes / first p50,p95 s / done p50,p95,p99 s)')
        for name, v in d['summary']['scenarios'].items():
            print(f"- {name}: {v['n']} / {v['ok']} / {v['causes'] or '-'} / {s(v['first_p50'])},{s(v['first_p95'])} / {s(v['total_p50'])},{s(v['total_p95'])},{s(v['total_p99'])}")
        f = d['fakes']
        print('- fakes: ' + '; '.join(f"{k} {v['requests']} req, max in-flight {v['max_inflight']}" for k, v in f.items() if k != 'config'))


if __name__ == '__main__':
    main()
