"""Closed-loop virtual users against the local HK-stack replica (asyncio + httpx; no extra tooling).

Each user sends a Lio message, follows /v2/run-events until a terminal status, thinks, repeats.
Measured per scenario: submit latency, time to first visible text, time to completion, errors.
Also samples the non-model read path (timeline) and /health/ready.

  python loadgen.py --users 50 --duration 120 --warmup 20 --label u50 --mix chat=50,plan=20,place=20,weather=10
"""
import argparse
import asyncio
import json
import random
import statistics
import time
from collections import defaultdict
from pathlib import Path

import httpx

TEXTS = dict(
    chat=['What is the easiest way to pay for things in Beijing?', 'Do I need a visa to visit China from Germany?',
          'How do I get a local SIM card at the airport?', 'Is tap water safe to drink in Beijing?'],
    place=['Find a coffee shop near Wangfujing in Beijing', 'Where is a good restaurant near the Forbidden City in Beijing?'],
    weather=['What is the weather like in Beijing this week?', 'Will I need an umbrella in Beijing this week?'],
    plan=['规划一下北京三日豪华旅游', '规划一下北京两日文化之旅'],
)


def pct(values, p):
    if not values:
        return None
    s = sorted(values)
    return round(s[min(len(s) - 1, int(len(s) * p))], 1)


class Run:
    def __init__(self, a):
        self.a = a
        self.rows = []          # one dict per message
        self.reads = defaultdict(list)
        self.errors = defaultdict(int)
        self.t0 = time.monotonic()
        self.stop = False

    def elapsed(self):
        return time.monotonic() - self.t0


async def one_message(client, run, token, user, n, scenario):
    mid = f'perf-{user}-{n}-{random.randrange(10**6)}'
    text = random.choice(TEXTS[scenario])
    body = json.dumps(dict(version='LIO-message.1', message_id=mid, text=text, locale='zh' if scenario == 'plan' else 'en'),
                      ensure_ascii=False).encode()
    headers = {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/octet-stream'}
    row = dict(scenario=scenario, start=run.elapsed(), submit_ms=None, first_ms=None, total_ms=None, outcome='error', detail='')
    t0 = time.perf_counter()
    try:
        r = await client.post('/v1/lio/messages', content=body, headers=headers)
        row['submit_ms'] = (time.perf_counter() - t0) * 1000
        if r.status_code != 200:
            row['detail'] = f'submit_{r.status_code}'
            return row
        # The app polls /v1/lio/timeline every 2 s (CJLioUser/LioTimelineService pollInterval); do the same.
        deadline = time.perf_counter() + run.a.message_timeout
        while time.perf_counter() < deadline:
            await asyncio.sleep(run.a.poll)
            tp = time.perf_counter()
            tr = await client.get('/v1/lio/timeline', headers=headers)
            run.reads['poll'].append(((time.perf_counter() - tp) * 1000, tr.status_code))
            if tr.status_code != 200:
                row['detail'] = f'poll_{tr.status_code}'
                if tr.status_code in (401, 403, 404):
                    return row
                continue
            turn = next((m for m in tr.json().get('messages', []) if m.get('message_id') == mid), None)
            if turn is None:
                continue
            if row['first_ms'] is None and turn.get('answer'):
                row['first_ms'] = (time.perf_counter() - t0) * 1000
            status = turn.get('status')
            if status in ('completed', 'failed', 'cancelled', 'context_invalid', 'unknown'):
                row['total_ms'] = (time.perf_counter() - t0) * 1000
                row['outcome'] = status
                row['detail'] = ''
                return row
        row['outcome'] = 'timeout'
    except httpx.TimeoutException:
        row['outcome'] = 'timeout'
    except httpx.HTTPError as error:
        row['detail'] = type(error).__name__
    return row


async def user_loop(run, client, token, user, scenarios, weights):
    await asyncio.sleep(random.random() * run.a.ramp)
    n = 0
    while not run.stop:
        scenario = random.choices(scenarios, weights)[0]
        row = await one_message(client, run, token, user, n, scenario)
        n += 1
        run.rows.append(row)
        # the "open the app / refresh" read path, non-model
        headers = {'Authorization': 'Bearer ' + token}
        t0 = time.perf_counter()
        try:
            r = await client.get('/v1/lio/timeline', headers=headers)
            run.reads['timeline'].append(((time.perf_counter() - t0) * 1000, r.status_code))
        except httpx.HTTPError:
            run.reads['timeline'].append(((time.perf_counter() - t0) * 1000, 0))
        await asyncio.sleep(random.expovariate(1 / run.a.think) if run.a.think > 0 else 0)


async def prober(run, client):
    while not run.stop:
        t0 = time.perf_counter()
        try:
            r = await client.get('/health/ready')
            run.reads['health_ready'].append(((time.perf_counter() - t0) * 1000, r.status_code))
        except httpx.HTTPError:
            run.reads['health_ready'].append(((time.perf_counter() - t0) * 1000, 0))
        await asyncio.sleep(1)


def summarize(run, window):
    out = {}
    rows = [r for r in run.rows if window[0] <= r['start'] < window[1]]
    for scenario in sorted({r['scenario'] for r in rows}) + ['all']:
        sub = [r for r in rows if scenario == 'all' or r['scenario'] == scenario]
        ok = [r for r in sub if r['outcome'] == 'completed']
        causes = defaultdict(int)
        for r in sub:
            if r['outcome'] != 'completed':
                causes[r['outcome'] + (':' + r['detail'] if r['detail'] else '')] += 1
        out[scenario] = dict(
            n=len(sub), ok=len(ok), error_rate=round(1 - len(ok) / len(sub), 4) if sub else None, causes=dict(causes),
            submit_p50=pct([r['submit_ms'] for r in sub if r['submit_ms']], .5), submit_p95=pct([r['submit_ms'] for r in sub if r['submit_ms']], .95),
            first_p50=pct([r['first_ms'] for r in ok if r['first_ms']], .5), first_p95=pct([r['first_ms'] for r in ok if r['first_ms']], .95),
            first_p99=pct([r['first_ms'] for r in ok if r['first_ms']], .99),
            total_p50=pct([r['total_ms'] for r in ok], .5), total_p95=pct([r['total_ms'] for r in ok], .95), total_p99=pct([r['total_ms'] for r in ok], .99))
    reads = {}
    for name, values in run.reads.items():
        vals = [v for v, _ in values]
        reads[name] = dict(n=len(vals), p50=pct(vals, .5), p95=pct(vals, .95), p99=pct(vals, .99),
                           non200=sum(1 for _, c in values if c != 200))
    span = window[1] - window[0]
    return dict(window_s=round(span, 1), throughput_msg_per_s=round(len(rows) / span, 2) if span else None, scenarios=out, reads=reads)


async def main():
    p = argparse.ArgumentParser()
    p.add_argument('--api', default='http://api:8765')
    p.add_argument('--fakes', default='http://fakes:9000')
    p.add_argument('--users', type=int, default=10)
    p.add_argument('--duration', type=float, default=90)
    p.add_argument('--warmup', type=float, default=15)
    p.add_argument('--ramp', type=float, default=10)
    p.add_argument('--think', type=float, default=6)
    p.add_argument('--poll', type=float, default=2.0, help='client poll interval, the app uses 2 s')
    p.add_argument('--message-timeout', type=float, default=120)
    p.add_argument('--mix', default='chat=50,plan=20,place=20,weather=10')
    p.add_argument('--label', default='run')
    p.add_argument('--fakes-config', default=None, help='JSON merged into fakes /_ctl before the run')
    a = p.parse_args()
    tokens = json.loads(Path('/rig/tokens.json').read_text())
    subjects = sorted(tokens)[:a.users]
    if len(subjects) < a.users:
        raise SystemExit(f'only {len(subjects)} provisioned users, need {a.users}')
    mix = dict(item.split('=') for item in a.mix.split(','))
    scenarios, weights = list(mix), [float(v) for v in mix.values()]
    limits = httpx.Limits(max_connections=a.users * 3 + 20, max_keepalive_connections=a.users * 2)
    async with httpx.AsyncClient(base_url=a.api, limits=limits, timeout=30) as client, httpx.AsyncClient(base_url=a.fakes, timeout=10) as fakes:
        if a.fakes_config:
            await fakes.post('/_ctl', json=json.loads(a.fakes_config))
        await fakes.post('/_reset')
        run = Run(a)
        tasks = [asyncio.create_task(user_loop(run, client, tokens[s], i, scenarios, weights)) for i, s in enumerate(subjects)]
        tasks.append(asyncio.create_task(prober(run, client)))
        await asyncio.sleep(a.warmup + a.duration)
        run.stop = True
        window = (a.warmup, a.warmup + a.duration)
        await asyncio.sleep(2)
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        fake_stats = (await fakes.get('/_stats')).json()
    result = dict(label=a.label, users=a.users, mix=mix, think_s=a.think, duration_s=a.duration, warmup_s=a.warmup,
                  summary=summarize(run, window), fakes=fake_stats)
    Path('/out').mkdir(exist_ok=True)
    Path(f'/out/{a.label}.json').write_text(json.dumps(result, indent=1))
    s = result['summary']['scenarios'].get('all', {})
    print(json.dumps(dict(label=a.label, users=a.users, n=s.get('n'), error_rate=s.get('error_rate'), causes=s.get('causes'),
                          first_p95=s.get('first_p95'), total_p95=s.get('total_p95'), reads=result['summary']['reads']), indent=1))


if __name__ == '__main__':
    asyncio.run(main())
