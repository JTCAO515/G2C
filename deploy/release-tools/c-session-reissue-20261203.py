"""One-time reissue of the two original C synthetic smoke sessions (2026-12-03, step 14).

Authority: JT standing authorization of 2026-11-26 (coord/lane-rules.md: S/release lane may
reissue the C zh/en smoke sessions before each HK release under the same conditions: one-off
script reviewed first, signing key never leaves the HK host, tokens never logged, <= 7 days).
Released for step 14 by the G2C-61 controller (local_e685a169) on 2026-12-03.
Derived from c-session-reissue-20261126.py; only the pinned live image, the date suffixes
and this docstring differ.
Scope, fixed here and not configurable:
- exactly the two subjects of the expired c-20261119-zh.jwt / c-20261119-en.jwt;
- 7 days (10080 minutes), the same header and claims as the 2026-11-19 tokens;
- signed on the HK host in a throwaway container of the live app image (pinned by
  image ID, never pulled): no network, read-only root, tmpfs /tmp, no capabilities,
  no new privileges, no core dumps, logging driver none. The worker key is read by
  deploy.hk.configuration into process memory (memfd) and never written, printed
  or logged. The program arrives on stdin; nothing is staged on the host;
- each new token is admission-checked in the container before it is returned;
- a local attempt marker is created before the remote call, so a second issue is
  refused until a human removes it with JT's consent;
- tokens travel back only over the existing SSH channel. New 0600 files are
  written and fsynced first, the expired files are renamed (kept), and the new
  files are then linked into place without overwriting anything.
Prints only the issue/expiry instants and PASS, never token bytes.
"""
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time

# Private state (gates, evidence, logs, tokens) stays outside the repository; see README.md.
STATE = Path(os.environ.get('G2C_RELEASE_STATE', '~/.local/share/g2c/b-server-smoke-20261118')).expanduser().resolve()
NAMES = ('zh', 'en')
MINUTES = 10080
LIVE_IMAGE_ID = 'sha256:02dd20dce9dcdf6531ce851461195f78bb17ee10a6a51aec7357d143edeae0d8'  # g2c-beta:fdb71b5d (live, step 13)
MARKER = STATE / 'c-session-reissue-20261203.attempt'
SSH = ['ssh', '-i', os.path.expanduser(os.environ.get('G2C_RELEASE_SSH_KEY', '~/.ssh/g2c-beta.pem')), '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
       '-o', 'ConnectTimeout=8', 'root@47.83.147.176']

PROGRAM = r"""
import json,sys
from deploy.hk.configuration import Runtime,load_secret_environment
from cj_api.local_worker_context import checker_for
from cj_auth.interfaces import AdmissionStatus
import dev_auth
subjects=json.loads(sys.argv[1]);minutes=int(sys.argv[2])
assert minutes==10080 and len(subjects)==2 and len(set(subjects))==2
load_secret_environment('worker')
runtime=Runtime.load('/tmp/g2c-c-reissue',worker=True)
try:
    checker=checker_for(runtime.auth,selected_subjects=runtime.demo_subjects)
    out={}
    for subject in subjects:
        token=dev_auth.token(runtime.auth,subject,minutes)
        decision=checker.check(token)
        assert decision.status is AdmissionStatus.ALLOWED and decision.principal.subject==subject
        out[subject]=token
    sys.stdout.write(json.dumps(out));sys.stdout.flush()
finally:
    runtime.close()
"""


def remote_command(subjects):
    docker = ['docker', 'run', '-i', '--rm', '--log-driver', 'none', '--pull', 'never', '--network', 'none',
              '--read-only', '--tmpfs', '/tmp:mode=1777', '--user', '10001:10001', '--cap-drop', 'ALL',
              '--security-opt', 'no-new-privileges', '--memory', '768m', '--ulimit', 'core=0',
              '--env-file', 'common.env', '-v', '/srv/g2c-beta/worker.env:/run/secrets/worker.env:ro',
              '--entrypoint', 'python', LIVE_IMAGE_ID, '-B', '-', json.dumps(subjects), str(MINUTES)]
    return 'cd /srv/g2c-beta && exec ' + shlex.join(docker) + ' 2>/dev/null'


def decode(part):
    return json.loads(base64.urlsafe_b64decode(part + '=' * (-len(part) % 4)))


def fsync_dir(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def write_new(path, text):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'w') as output:
        output.write(text)
        output.flush()
        os.fsync(output.fileno())


def main():
    if sys.argv[1:] != ['--issue']:
        raise SystemExit('usage: c-session-reissue-20261203.py --issue (JT standing authorization, one time)')
    paths = {name: STATE / f'c-20261119-{name}.jwt' for name in NAMES}
    expired = {name: STATE / f'c-20261119-{name}.jwt.expired-20261203' for name in NAMES}
    staged = {name: STATE / f'.c-20261119-{name}.jwt.new-20261203' for name in NAMES}
    old = {name: paths[name].read_text().strip().split('.') for name in NAMES}
    old_header = {name: decode(old[name][0]) for name in NAMES}
    old_claims = {name: decode(old[name][1]) for name in NAMES}
    subjects = {name: old_claims[name]['sub'] for name in NAMES}
    if (any(re.fullmatch(r'm4-synthetic-demo-[a-z0-9]{12}', s) is None for s in subjects.values())
            or len(set(subjects.values())) != 2):
        raise SystemExit('original C subjects required')
    if any(p.exists() for p in (*expired.values(), *staged.values())):
        raise SystemExit('already reissued once; refusing a second issue')
    write_new(MARKER, 'attempted ' + datetime.now(timezone.utc).isoformat() + '\n')  # O_EXCL: one attempt only
    ordered = [subjects[name] for name in NAMES]
    result = subprocess.run([*SSH, remote_command(ordered)], input=PROGRAM.encode(),
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=180)
    if result.returncode != 0:
        raise SystemExit(f'remote issue failed (exit {result.returncode}); nothing written')
    tokens = json.loads(result.stdout)
    if set(tokens) != set(ordered):
        raise SystemExit('unexpected subjects returned; nothing written')
    now = time.time()
    report = {}
    for name in NAMES:
        header_part, claims_part, _ = tokens[subjects[name]].split('.')
        header, value = decode(header_part), decode(claims_part)
        if (header != old_header[name] or set(value) != set(old_claims[name])
                or value['sub'] != subjects[name] or value['iss'] != old_claims[name]['iss']
                or value['aud'] != old_claims[name]['aud'] or value['nbf'] != value['iat']
                or value['exp'] - value['iat'] != MINUTES * 60 or abs(value['iat'] - now) > 300):
            raise SystemExit('unexpected token header or claims; nothing written')
        report[name] = dict(iat=value['iat'], exp=value['exp'])
    for name in NAMES:
        write_new(staged[name], tokens[subjects[name]] + '\n')
    for name in NAMES:
        os.link(paths[name], expired[name])  # keep both expired tokens first; refuses to overwrite
    fsync_dir(STATE)
    for name in NAMES:
        os.unlink(paths[name])
        os.link(staged[name], paths[name])  # new token into place; refuses to overwrite
        os.unlink(staged[name])
    fsync_dir(STATE)
    print(json.dumps({name: dict(issued_at=datetime.fromtimestamp(v['iat'], timezone.utc).isoformat(),
                                 expires_at=datetime.fromtimestamp(v['exp'], timezone.utc).isoformat())
                      for name, v in report.items()} | {'result': 'PASS'}))


if __name__ == '__main__':
    main()
