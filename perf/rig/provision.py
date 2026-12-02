"""In-container (HK image, uid 10001): migrate a fresh PG17, release it, seed the Demo roster.

Mirrors the HK operator path (checkpoint.bootstrap, demo markers, demo_accounts.manage) so that
`python -m deploy.hk.entrypoint api|worker` runs unmodified afterwards. Writes only rig state:
secrets volume, control volume, fake HK journal, and /rig/tokens.json.
"""
import base64
import json
import os
from pathlib import Path
import sqlite3
import sys
import time
import hashlib
import jwt  # noqa: F401  (dev_auth imports it)

import psycopg

RIG = Path('/rig')
info = json.loads((RIG / 'rig.json').read_text())
policy = json.loads((RIG / 'policy.json').read_text())
SOCK = '/run/g2c-pg'


def uri(role):
    return f'postgresql://{role}:{info["socket_password"]}@/postgres?host=%2Frun%2Fg2c-pg&port=5432&sslmode=disable'


def write_secret(name, mapping):
    path = Path('/run/secrets') / name
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as out:
        out.write(''.join(f'{k}={v}\n' for k, v in mapping.items()))
    os.chmod(path, 0o600)


def wait_pg():
    for _ in range(120):
        try:
            with psycopg.connect(host=SOCK, port=5432, user='cj', dbname='postgres', connect_timeout=2):
                return
        except psycopg.Error:
            time.sleep(1)
    raise SystemExit('postgres unavailable')


def main():
    wait_pg()
    write_secret('operator.env', dict(CJ_SUPABASE_OPERATOR_URI=uri('cj'), CJ_BETA_RECOVERY_PRIVATE_B64=info['recovery_private']))
    write_secret('api.env', dict(CJ_SUPABASE_RUNTIME_URI=uri('cj_m1_runtime'), CJ_BETA_CONFIRMATION_B64=info['confirmation'],
                                 CJ_BETA_HISTORY_B64=info['history'], CJ_BETA_TYPED_MEMORY_POLICY_GZIP_B64=policy['api'],
                                 CJ_BETA_TYPED_MESSAGE_SUBJECTS_JSON=json.dumps(info['demo']),
                                 CJ_SUPABASE_CLEANUP_URI=uri('cj_local_cleanup'), CJ_BETA_CLEANUP_B64=base64.b64encode(os.urandom(32)).decode()))
    write_secret('worker.env', dict(CJ_SUPABASE_RUNTIME_URI=uri('cj_m1_runtime'), CJ_BETA_SIGNING_PRIVATE_B64=info['signing_private'],
                                    CJ_MODEL_API_KEY=info['model_key'], CJ_AMAP_WEB_KEY=info['amap_key'],
                                    CJ_BETA_CONFIRMATION_B64=info['confirmation'], CJ_BETA_MEMORY_RUN_POLICY_GZIP_B64=policy['worker']))
    # Same environment an operator shell on HK has: common.env + the two secret files it needs.
    for line in (RIG / 'common.env').read_text().splitlines():
        k, _, v = line.partition('=')
        os.environ[k] = v
    sys.path[:0] = ['/app', '/app/scripts']
    from deploy.hk import checkpoint, demo_accounts, demo_quota
    from deploy.hk.configuration import Runtime, load_secret_environment
    import migrate
    load_secret_environment('migrate')
    load_secret_environment('worker')
    control = Path('/control')
    # Initial schema load on a fresh cluster uses public-first search_path (the HK operator path's
    # pg_catalog-first path is for upgrades; 0056-0058 create unqualified tables, see main-freeze 11-27).
    with psycopg.connect(host=SOCK, port=5432, user='cj', dbname='postgres', autocommit=True, options='-c search_path=public') as conn:
        migrations = migrate.load()
        migrate.up(conn, migrations, migrations[-1]['version'])
    checkpoint.bootstrap(control, lambda _: None)
    with checkpoint.operator() as (conn, _):
        lineage = checkpoint.identity(conn)[1]
    checkpoint.atomic(control / 'b2.json', dict(version='g2c-hk-local.1', state='FORWARD_ONLY'))
    last = checkpoint.versions()[-1]
    digest = demo_quota.policy_digest(os.environ['CJ_BETA_RUN_CONTEXT_JSON'], demo_quota.APPROVED_BUDGET)
    for target in [52, 53, 54, 55, 59, *range(60, last + 1)]:
        marker = dict(state='COMPLETE', lineage=lineage, dump_sha256='rig', original_fences={})
        if target == 52:
            marker['quota_policy_sha256'] = digest
        checkpoint.atomic(control / f'demo-schema{target}.json', marker)
    # Fake HK journal + adoption anchor, so the unmodified AuthorizationBudget(HK producer) opens it.
    root = Path('/home/cj/.local/share/g2c/m4-real-services')
    (control / 'budget').mkdir(exist_ok=True)
    db = sqlite3.connect(root / 'm4-outflows.sqlite')
    db.execute('CREATE TABLE IF NOT EXISTS attempt(id TEXT PRIMARY KEY,kind TEXT NOT NULL,input_sha TEXT NOT NULL,state TEXT NOT NULL,receipt TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS producer(singleton INTEGER PRIMARY KEY CHECK(singleton=1),identity TEXT NOT NULL,ledger_id TEXT NOT NULL)')
    ledger = 'rig' + os.urandom(8).hex()
    db.execute('INSERT OR IGNORE INTO producer VALUES(1,?,?)', ('hk-beta-47.83.147.176', ledger))
    db.commit()
    from cj_usage.authorization_budget import journal_state
    count, sha = journal_state(db)
    ledger = db.execute('SELECT ledger_id FROM producer').fetchone()[0]
    db.close()
    (control / 'budget' / 'adoption.json').write_text(json.dumps(dict(state='ADOPTED', ledger_id=ledger, attempt_count=count, attempts_sha256=sha)))
    os.chmod(control / 'budget' / 'adoption.json', 0o600)
    # Demo roster, through the real operator code.
    from datetime import datetime, timedelta, timezone
    runtime = Runtime.load('/tmp/g2c-prov', worker=True)
    operation = Path('/tmp/op'); operation.mkdir(mode=0o700, exist_ok=True)
    expiry = datetime.now(timezone.utc) + timedelta(days=5)
    started = time.time()
    for n, subject in enumerate(info['demo']):
        code = f'D1-{subject[-12:]}.' + 'r' * 22
        demo_accounts.manage(runtime, 'bootstrap', subject, control, operation, (hashlib.sha256(code.encode()).hexdigest(), expiry))
        demo_accounts.manage(runtime, 'insert', subject, control, operation)
        if n % 25 == 0:
            print(f'provisioned {n + 1}/{len(info["demo"])} ({time.time() - started:.0f}s)', flush=True)
    import dev_auth
    auth = runtime.auth
    tokens = {s: dev_auth.token(auth, s, 600) for s in info['demo']}
    (RIG / 'tokens.json').write_text(json.dumps(tokens))
    runtime.close()
    print('PROVISION_PASS', len(tokens), 'users; schema', last, flush=True)


if __name__ == '__main__':
    main()
