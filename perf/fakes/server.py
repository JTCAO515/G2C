"""Fake DashScope + AMap(+weather) for the local load rig. No real service, no key, no cost.

Two listeners share one state: TLS :443 (the hostnames below resolve here through Docker network
aliases, and the rig CA is trusted by the image) and plain :9000 for control/stats.

  POST /_ctl   {"model": {"first_ms": 800, "error": 0.02, ...}, "amap": {"ms": 150}, "weather": {...}}
  GET  /_stats counters, in-flight and latency per service;  POST /_reset zeroes them.
"""
import asyncio
import json
import os
import random
import time
import uuid
from collections import Counter, defaultdict
from datetime import date, timedelta

import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse

MODEL_ID = 'qwen4-max'  # must equal cj_agent.provider.M4_MODEL: the provider rejects any other model in the stream
DEFAULT = dict(
    model=dict(first_ms=700, chunk_ms=30, chunks=20, jitter=0.35, error=0.0, hang=0.0, hang_s=120, tool_rate=1.0),
    amap=dict(ms=140, jitter=0.4, error=0.0, hang=0.0),
    weather=dict(ms=180, jitter=0.4, error=0.0, hang=0.0),
)
CFG = json.loads(json.dumps(DEFAULT))
app = FastAPI()


class Stat:
    def __init__(self):
        self.reset()

    def reset(self):
        self.n = self.err = self.inflight = self.max_inflight = 0
        self.ms = []
        self.kinds = Counter()

    def begin(self):
        self.n += 1
        self.inflight += 1
        self.max_inflight = max(self.max_inflight, self.inflight)
        return time.perf_counter()

    def end(self, t0, error=False):
        self.inflight -= 1
        self.err += bool(error)
        self.ms.append((time.perf_counter() - t0) * 1000)

    def summary(self):
        s = sorted(self.ms)
        q = lambda p: round(s[min(len(s) - 1, int(len(s) * p))], 1) if s else None  # noqa: E731
        return dict(requests=self.n, errors=self.err, inflight=self.inflight, max_inflight=self.max_inflight,
                    p50_ms=q(.5), p95_ms=q(.95), p99_ms=q(.99), kinds=dict(self.kinds))


STATS = defaultdict(Stat)
LAST = {}


@app.get('/_last')
async def last():
    return LAST


async def delay(ms, jitter):
    await asyncio.sleep(max(0.0, random.lognormvariate(0, jitter) * ms / 1000))


@app.post('/_ctl')
async def ctl(request: Request):
    for service, values in (await request.json()).items():
        CFG[service].update(values)
    return CFG


@app.get('/_stats')
async def stats():
    return {k: v.summary() for k, v in STATS.items()} | {'config': CFG}


@app.post('/_reset')
async def reset():
    for s in STATS.values():
        s.reset()
    return {'ok': True}


def chunk(content=None, tool_calls=None, finish=None, usage=None, ident='rig-1'):
    base = dict(id=ident, model=MODEL_ID)
    if usage:
        return dict(base, choices=[], usage=usage)
    delta = {}
    if content is not None:
        delta['content'] = content
    if tool_calls is not None:
        delta['tool_calls'] = tool_calls
    return dict(base, choices=[dict(index=0, delta=delta, finish_reason=finish)])


def gen(schema, depth=0):
    """Smallest instance of a JSON schema, preferring null/empty ("nothing extracted")."""
    if not isinstance(schema, dict) or depth > 8:
        return None
    if 'const' in schema:
        return schema['const']
    if 'enum' in schema:
        return None if None in schema['enum'] else schema['enum'][0]
    for key in ('anyOf', 'oneOf'):
        if key in schema:
            options = schema[key]
            if any(o.get('type') == 'null' for o in options if isinstance(o, dict)):
                return None
            return gen(options[0], depth + 1)
    kind = schema.get('type')
    if isinstance(kind, list):
        if 'null' in kind:
            return None
        kind = kind[0]
    if kind == 'object':
        return {k: gen(schema.get('properties', {}).get(k, {}), depth + 1) for k in schema.get('required', [])}
    if kind == 'array':
        return [gen(schema.get('items', {}), depth + 1) for _ in range(schema.get('minItems', 0))]
    if kind == 'string':
        return 'x' * max(1, schema.get('minLength', 1))
    if kind in ('integer', 'number'):
        return max(0, schema.get('minimum', 0))
    if kind == 'boolean':
        return False
    return None


def classify(payload):
    messages = payload.get('messages', [])
    system = next((m['content'] for m in messages if m.get('role') == 'system' and isinstance(m.get('content'), str)), '')
    last_user = next((m['content'] for m in reversed(messages) if m.get('role') == 'user' and isinstance(m.get('content'), str)), '')
    has_tool_result = any(m.get('role') == 'tool' for m in messages)
    return system, last_user, has_tool_result


def tool_for(text, tools):
    names = {t['function']['name'] for t in tools or ()}
    low = text.lower()
    today = date.today()
    if 'weather' in names and ('weather' in low or '天气' in text):
        return 'weather', dict(start_date=today.isoformat(), end_date=(today + timedelta(days=2)).isoformat())
    if 'place_search' in names and any(w in low for w in ('near', 'where', 'find', 'restaurant', 'cafe', 'coffee')) or any(w in text for w in ('附近', '哪里', '餐厅', '咖啡')):
        if 'place_search' in names:
            return 'place_search', dict(keyword='咖啡', city='110000', page=1, page_size=5)
    return None


def stream_text(text):
    n = int(CFG['model']['chunks'])
    step = max(1, len(text) // n)
    return [text[i:i + step] for i in range(0, len(text), step)]


@app.post('/compatible-mode/v1/chat/completions')
async def chat(request: Request):
    cfg = CFG['model']
    payload = await request.json()
    st = STATS['model']
    t0 = st.begin()
    system, user, has_tool_result = classify(payload)
    tools = payload.get('tools')
    fmt = payload.get('response_format')
    if random.random() < cfg['error']:
        st.kinds['injected_error'] += 1
        st.end(t0, True)
        return Response(status_code=500, content=b'{"error":"rig"}')
    if random.random() < cfg['hang']:
        st.kinds['injected_hang'] += 1
        await asyncio.sleep(cfg['hang_s'])
    await delay(cfg['first_ms'], cfg['jitter'])
    plan = None if (has_tool_result or random.random() > cfg['tool_rate']) else tool_for(user, tools)
    if plan:
        kind = 'tool_call'
    elif fmt:
        kind = 'json:' + (fmt.get('type', '?') if isinstance(fmt, dict) else '?')
    else:
        kind = 'text'
    st.kinds[kind + ('+sys=' + system[:24].replace('\n', ' ') if fmt else '')] += 1
    LAST[kind] = payload
    if fmt:
        schema = fmt.get('json_schema', {}).get('schema') if isinstance(fmt, dict) else None
        if schema is not None:
            st.kinds['schema:' + str(fmt['json_schema'].get('name'))] += 1
            instance = gen(schema)
            name = str(fmt['json_schema'].get('name'))
            if name.startswith('lio_optional_planning') and isinstance(instance, dict):
                # "nothing extracted", plus the city and trip length the traveler actually wrote (quote must be verbatim).
                found = next((w for w in ('北京', 'Beijing') if w in user), None)
                if found:
                    instance['city'] = dict(query=found, normalized_name=None, province=None, source_index=instance['current_source_index'], quote=found)
                low = user.lower()
                if any(w in low for w in ('weather', 'umbrella', 'coffee', 'restaurant')) or '天气' in user:
                    instance['needs_tools'] = True
                if '规划' in user or 'plan a' in low:
                    instance['intent'] = os.environ.get('RIG_PLAN_INTENT', 'plan')
                for word, days in (('三日', 3), ('两日', 2)):
                    if word in user:
                        instance['duration_days'] = days
                        instance['field_sources'] = [dict(source_index=instance['current_source_index'], quote=word, field='duration_days')]
            body = json.dumps(instance, ensure_ascii=False)
        elif 'MEMORY' in system.upper() and 'EXTRACT' in system.upper() or system.startswith('Extract independent memo'):
            entries = []
            try:
                data = json.loads(user)
                first = data['messages'][0]
                if 'quieter' in first.get('text', ''):
                    # one long-term preference candidate, quoting the traveler verbatim (exercises the memory tags path)
                    entries = [dict(subject='self', slot='quiet.entrance', kind='preference', text=first['text'],
                                    extent='long_term', occurred_at='date unknown',
                                    evidence=[dict(ref=first['ref'], quote=first['text'])])]
            except (ValueError, KeyError, IndexError, TypeError):
                pass
            body = json.dumps(dict(version='MEMORY-EXTRACT@2', entries=entries), ensure_ascii=False)
        else:
            body = json.dumps(dict(answer='Here is a relaxed three-day outline: day one history, day two gardens, day three the Great Wall. Hours are not yet verified.'), ensure_ascii=False)
    else:
        body = 'Sure. A short walk from there you will find several well-reviewed options; opening hours are not yet verified, so check on the day. ' * 2
    ident = 'rig-' + uuid.uuid4().hex
    usage = dict(prompt_tokens=420, completion_tokens=max(1, len(body) // 4), total_tokens=420 + max(1, len(body) // 4))

    async def events():
        try:
            if plan:
                name, args = plan
                yield b'data: ' + json.dumps(chunk(tool_calls=[dict(index=0, id='call_' + uuid.uuid4().hex[:12], type='function', function=dict(name=name, arguments=json.dumps(args)))], ident=ident)).encode() + b'\n\n'
                yield b'data: ' + json.dumps(chunk(finish='tool_calls', ident=ident)).encode() + b'\n\n'
            else:
                for part in stream_text(body):
                    await delay(cfg['chunk_ms'], cfg['jitter'] / 2)
                    yield b'data: ' + json.dumps(chunk(content=part, ident=ident), ensure_ascii=False).encode() + b'\n\n'
                yield b'data: ' + json.dumps(chunk(finish='stop', ident=ident)).encode() + b'\n\n'
            yield b'data: ' + json.dumps(chunk(usage=usage, ident=ident)).encode() + b'\n\n'
            yield b'data: [DONE]\n\n'
        finally:
            st.end(t0)
    return StreamingResponse(events(), media_type='text/event-stream')


def poi(i=1):
    return dict(id=f'B000RIG{i:04d}', name=f'合成咖啡店{i}', adcode='110101', cityname='北京市', address=f'合成街{i}号',
                location=f'116.4{i:02d}000,39.9{i:02d}000', type='餐饮服务;咖啡厅', navi=dict(entr_location=f'116.4{i:02d}001,39.9{i:02d}001'),
                business=dict(opentime_today='09:00-21:00', opentime_week='周一至周日 09:00-21:00', tel='010-00000000'))


async def amap_like(service, kind, build):
    cfg = CFG[service]
    st = STATS[service]
    t0 = st.begin()
    st.kinds[kind] += 1
    if random.random() < cfg['error']:
        st.end(t0, True)
        return JSONResponse(dict(status='0', info='RIG_INJECTED', infocode='10003'))
    if random.random() < cfg['hang']:
        await asyncio.sleep(120)
    await delay(cfg['ms'], cfg['jitter'])
    try:
        return JSONResponse(build())
    finally:
        st.end(t0)


@app.get('/v5/place/text')
@app.get('/v5/place/around')
async def place_list():
    return await amap_like('amap', 'place_list', lambda: dict(status='1', infocode='10000', count='5', pois=[poi(i) for i in range(1, 6)]))


@app.get('/v5/place/detail')
async def place_detail():
    return await amap_like('amap', 'place_detail', lambda: dict(status='1', infocode='10000', pois=[poi(1)]))


@app.get('/v3/place/text')
async def place_v3():
    return await amap_like('amap', 'place_v3', lambda: dict(status='1', infocode='10000', count='5', pois=[poi(i) for i in range(1, 6)]))


@app.get('/v3/direction/walking')
@app.get('/v3/direction/driving')
async def route():
    return await amap_like('amap', 'route', lambda: dict(status='1', infocode='10000', route=dict(
        origin='116.4,39.9', destination='116.41,39.91', paths=[dict(distance='900', duration='700', steps=[])])))


def build_catalog():
    """~3.5k nodes, roughly the size/shape of AMap's subdistrict=3 China catalog (a few hundred KB of JSON)."""
    def node(name, code, level, kids=()):
        return dict(citycode=[], adcode=code, name=name, center='116.4,39.9', level=level, districts=list(kids))
    provinces = []
    for p in range(11, 46):
        code = f'{p}0000'
        cities = []
        if p == 11:
            districts = [node(f'{n}区', f'1101{i + 1:02d}', 'district') for i, n in enumerate('东西朝丰石海门房通顺昌大怀平密延')]
            cities = [node('北京市', '110100', 'city', districts)]
            name = '北京市'
        else:
            name = f'{p}省'
            for c in range(1, 11):
                ccode = f'{p}{c:02d}00'
                cities.append(node(f'{p}{c}市', ccode, 'city', [node(f'{p}{c}{d}区', f'{p}{c:02d}{d:02d}', 'district') for d in range(1, 10)]))
        provinces.append(node(name, code, 'province', cities))
    return dict(status='1', info='OK', infocode='10000', count='1', districts=[node('中华人民共和国', '100000', 'country', provinces)])


CATALOG = None


@app.get('/v3/config/district')
async def district():
    global CATALOG
    if CATALOG is None:
        CATALOG = build_catalog()
    return await amap_like('amap', 'district', lambda: CATALOG)


@app.get('/v3/weather/weatherInfo')
async def weather():
    def build():
        casts = [dict(date=(date.today() + timedelta(days=i)).isoformat(), week=str((date.today() + timedelta(days=i)).isoweekday()),
                      dayweather='晴', nightweather='多云', daytemp='6', nighttemp='-2', daywind='北', nightwind='北',
                      daypower='≤3', nightpower='≤3') for i in range(4)]
        return dict(status='1', infocode='10000', count='1', forecasts=[dict(city='北京市', adcode='110000', province='北京',
                    reporttime=time.strftime('%Y-%m-%d %H:%M:%S'), casts=casts)])
    return await amap_like('weather', 'weatherInfo', build)


@app.get('/_health')
async def health():
    return {'ok': True}


async def main():
    tls = uvicorn.Server(uvicorn.Config(app, host='0.0.0.0', port=443, ssl_certfile='/rig-ca/server.pem', ssl_keyfile='/rig-ca/server.key',
                                         log_level='warning', access_log=False, backlog=2048))
    plain = uvicorn.Server(uvicorn.Config(app, host='0.0.0.0', port=9000, log_level='warning', access_log=False, backlog=2048))
    await asyncio.gather(tls.serve(), plain.serve())


if __name__ == '__main__':
    asyncio.run(main())
