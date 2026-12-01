"""Host-side resource sampler: container CPU/mem (docker stats), PG sessions, queue depth, every N seconds.

  python3 sample.py out/u50.samples.jsonl --seconds 150 [--interval 2]
"""
import argparse
import json
import subprocess
import time

NAMES = ['api', 'worker', 'postgres', 'fakes']


def sh(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout


def pct(value):
    return float(value.strip().rstrip('%') or 0)


def mib(value):
    used = value.split('/')[0].strip()
    num = float(''.join(c for c in used if c.isdigit() or c == '.') or 0)
    return num * (1024 if 'GiB' in used else 1 / 1024 if 'KiB' in used else 1)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('path')
    p.add_argument('--seconds', type=float, default=150)
    p.add_argument('--interval', type=float, default=2)
    a = p.parse_args()
    end = time.time() + a.seconds
    with open(a.path, 'w') as out:
        while time.time() < end:
            t0 = time.time()
            row = dict(t=round(t0, 1))
            for line in sh('docker', 'stats', '--no-stream', '--format', '{{json .}}', *[f'g2c-perf-{n}-1' for n in NAMES]).splitlines():
                d = json.loads(line)
                name = d['Name'].replace('g2c-perf-', '').replace('-1', '')
                row[name] = dict(cpu=pct(d['CPUPerc']), mem_mib=round(mib(d['MemUsage']), 1), pids=int(d.get('PIDs', 0) or 0))
            q = sh('docker', 'exec', 'g2c-perf-postgres-1', 'psql', '-h', '/run/g2c-pg', '-U', 'cj', '-d', 'postgres', '-Atc',
                   "select (select count(*) from pg_stat_activity where datname='postgres' and usename='cj_m1_runtime'),"
                   "(select count(*) from pg_stat_activity where datname='postgres' and usename='cj_m1_runtime' and state='active'),"
                   "(select count(*) from public.cj_message_delivery where not acknowledged),"
                   "(select count(*) from pg_stat_activity where datname='postgres' and wait_event_type='Lock')").strip()
            if q:
                sessions, active, queued, waiting = (int(x) for x in q.split('|'))
                row.update(db_sessions=sessions, db_active=active, queued_runs=queued, db_lock_waits=waiting)
            out.write(json.dumps(row) + '\n')
            out.flush()
            time.sleep(max(0, a.interval - (time.time() - t0)))


if __name__ == '__main__':
    main()
