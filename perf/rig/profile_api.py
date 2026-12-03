"""cProfile of the HK api path in-process: where does one request's CPU go?  (run in the api image, stack up, api stopped)"""
import cProfile, io, json, pstats, sys, time
sys.path[:0] = ['/app', '/app/scripts']
from deploy.hk import entrypoint as e
from deploy.hk.configuration import load_secret_environment, Runtime
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from fastapi.testclient import TestClient

load_secret_environment('api')
runtime = Runtime.load('/tmp/g2c-beta')
app = runtime.app()
database = runtime.database()

@app.middleware('http')
async def gate(request, call_next):
    if request.url.path == '/health/live':
        return JSONResponse({'status': 'alive'})
    reason = await run_in_threadpool(e.ready, database, runtime)
    if reason is not None:
        return JSONResponse({'error': 'deployment_unavailable', 'reason': reason}, status_code=503)
    return await call_next(request)

tokens = json.load(open('/rig/tokens.json'))
token = tokens[sorted(tokens)[0]]
H = {'Authorization': 'Bearer ' + token}
N = int(sys.argv[1]) if len(sys.argv) > 1 else 100
with TestClient(app) as client:
    # worker heartbeat file is absent in this container: write a fresh one so ready() passes
    import os, pathlib
    hb = pathlib.Path('/tmp/hb'); hb.mkdir(exist_ok=True)
    os.environ['CJ_DEPLOY_HEARTBEAT'] = str(hb)
    def beat():
        (hb / 'worker.json').write_text(json.dumps(dict(at=time.time(), component='worker', status='ready')))
    import threading
    threading.Thread(target=lambda: [(beat(), time.sleep(1)) for _ in iter(int, 1)], daemon=True).start()
    time.sleep(1.5)
    for path in ('/health/ready', '/v1/lio/timeline'):
        r = client.get(path, headers=H)
        print(path, r.status_code, r.text[:120])
        t = time.perf_counter(); c = time.process_time()
        for _ in range(N):
            client.get(path, headers=H)
        print(f'{path}: wall {(time.perf_counter() - t) / N * 1000:.1f} ms/req, cpu {(time.process_time() - c) / N * 1000:.1f} ms/req')
    pr = cProfile.Profile(); pr.enable()
    for _ in range(N):
        client.get('/v1/lio/timeline', headers=H)
    pr.disable()
    s = io.StringIO(); pstats.Stats(pr, stream=s).sort_stats('cumulative').print_stats(32); print(s.getvalue()[:6500])
