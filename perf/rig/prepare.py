"""Host-side: write the rig's ephemeral keys, rosters and env files under perf/.rig/.

Run with the repo venv (it only imports repo constants). Re-running keeps the keys
and rewrites only the tunable knobs, so a knob sweep never re-provisions.
"""
import argparse
import base64
import gzip
import json
import os
from pathlib import Path
import secrets
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')] + [str(p) for p in (ROOT / 'backend').glob('*/') if p.is_dir()]
os.environ.setdefault('CJ_ENV', 'local')

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402
from cj_usage.authorization_budget import DEADLINE, DEMO_DEADLINE  # noqa: E402

RIG = HERE.parent / '.rig'
B64 = lambda raw: base64.b64encode(raw).decode()  # noqa: E731


def keys():
    path = RIG / 'rig.json'
    if path.exists():
        return json.loads(path.read_text())
    rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ed = Ed25519PrivateKey.generate()
    pub = lambda k: k.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)  # noqa: E731
    return dict(
        signing_private=B64(rsa_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())),
        signing_public=B64(pub(rsa_key)),
        recovery_private=B64(ed.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())),
        recovery_public=B64(ed.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)),
        confirmation=B64(secrets.token_bytes(32)), history=B64(secrets.token_bytes(32)),
        model_key='sk-rig-' + secrets.token_hex(16), amap_key='rigamap' + secrets.token_hex(12),
        socket_password=secrets.token_urlsafe(32))


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--users', type=int, default=256, help='demo accounts to provision (HK allows at most 256)')
    p.add_argument('--db-pool', type=int, default=None, help='CJ_BETA_DB_POOL_SIZE (1-8); unset = no pool (as unset on HK)')
    p.add_argument('--worker-concurrency', type=int, default=None, help='CJ_WORKER_SCOPE_CONCURRENCY (1-4)')
    p.add_argument('--extra-env', action='append', default=[], help='NAME=value appended to common.env (candidate fix switches)')
    a = p.parse_args()
    RIG.mkdir(exist_ok=True)
    info = keys()
    demo = [f'm4-synthetic-demo-{i:012x}' for i in range(a.users)]
    info['demo'] = demo
    (RIG / 'rig.json').write_text(json.dumps(info))
    os.chmod(RIG / 'rig.json', 0o600)
    deadline_ts = int(DEADLINE.timestamp())
    context = dict(version='CJ-LOCAL-RUN@2', current=dict(
        meter=dict(unit='provider_call', budget=800, period_start=deadline_ts - 30 * 86400, period_end=deadline_ts,
                   max_steps=8, max_tools=2, max_output=60000, max_seconds=600),
        output_limits=dict(model=4000, tool=2000, memory=1000)), history=[])
    from datetime import timedelta
    valid_until = (DEMO_DEADLINE - timedelta(days=1)).astimezone().isoformat()
    lines = [
        'CJ_ENV=local', 'CJ_DEPLOY_TARGET=hk-beta', 'CJ_M4_SYNTHETIC_ONLY=1', 'CJ_BETA_DB_TARGET=hk-local',
        f'CJ_TRIAL_VALID_UNTIL={valid_until}', 'CJ_DEPLOY_CONTROL=/control', 'CJ_DEPLOY_HEARTBEAT=/heartbeat',
        f'CJ_BETA_SUBJECTS_JSON={json.dumps(demo)}', f'CJ_BETA_DEMO_SUBJECTS_JSON={json.dumps(demo)}',
        f'CJ_BETA_SIGNING_PUBLIC_B64={info["signing_public"]}', f'CJ_BETA_RECOVERY_PUBLIC_B64={info["recovery_public"]}',
        f'CJ_BETA_RUN_CONTEXT_JSON={json.dumps(context, separators=(",", ":"))}', 'CJ_LOCAL_NEEDS_PROFILE=manual-v1']
    if a.db_pool is not None:
        lines.append(f'CJ_BETA_DB_POOL_SIZE={a.db_pool}')
    if a.worker_concurrency is not None:
        lines.append(f'CJ_WORKER_SCOPE_CONCURRENCY={a.worker_concurrency}')
    lines += a.extra_env
    (RIG / 'common.env').write_text('\n'.join(lines) + '\n')
    # Memory policies (gzip variants, as HK does: one env file is capped at 64 KiB).
    profile = dict(subjects=['self'], slots={'quiet.entrance': dict(kind='preference', collection_allowed=True, semantic_resolved=True)},
                   extents=['long_term'], context_ids=[])
    collection = dict(version='local-memory-typed.1', collection=dict(version='local-memory-policy.1',
        expires_at=DEMO_DEADLINE.isoformat(), profiles={s: profile for s in demo}), travel_contexts={s: [] for s in demo})
    run = dict(version='local-memory-run.2', collection=collection,
               selections={s: dict(subject='self', slots=['quiet.entrance'], max_bytes=1000) for s in demo})
    gz = lambda v: B64(gzip.compress(json.dumps(v, separators=(',', ':')).encode(), mtime=0))  # noqa: E731
    (RIG / 'policy.json').write_text(json.dumps(dict(api=gz(collection), worker=gz(run))))
    print(f'prepared {len(demo)} users; pool={a.db_pool} worker_concurrency={a.worker_concurrency}')


if __name__ == '__main__':
    main()
