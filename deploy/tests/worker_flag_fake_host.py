"""A fake Hong Kong host for s-worker-flag.sh's host program (#2584 review P3-1): its behaviour is run, not grepped.

The program between `<<'PY'` and `PY` runs with this interpreter against a temporary /srv/g2c-beta, with three textual
changes only (the root, the owner the files must have, and the 20 s stability wait). `docker` and `systemctl` are fake
executables first on PATH:
- `docker exec <worker> python ...` answers the read-back probe from the fake worker.env (what a recreated worker's
  loader would read) and from the names the fake image registers;
- `docker compose ... up` records a recreate and a new start time; `docker inspect` reports a healthy worker running
  the image compose.env names, created with common.env's names;
- `systemctl is-active` says the backup is inactive.
Nothing here reaches Hong Kong: the bash wrapper and ssh are never run."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'deploy/release-tools/s-worker-flag.sh'
IMAGE, IMAGE_ID = 'g2c-beta:fake', 'sha256:' + 'f' * 64

FAKE_DOCKER = r'''import json,os,sys
from datetime import datetime,timezone
from pathlib import Path
state=Path(os.environ['FAKE_STATE']);root=Path(os.environ['FAKE_ROOT'])
args=sys.argv[1:]
def env_names(path):
    return [l.split('=',1)[0] for l in path.read_text().split('\n') if l.strip() and not l.lstrip().startswith('#')]
if args[:1]==['exec']:
    shown=json.loads(os.environ['FAKE_SHOWN']);secret=os.environ['FAKE_SECRET']
    values={}
    for line in (root/'worker.env').read_bytes().split(b'\n'):
        k,_,v=line.partition(b'=')
        values.setdefault(k.decode(),v.decode())
    seen={k:values.get(k) for k in shown if k!=secret}
    seen[secret]='loaded' if values.get(secret) else None
    print(json.dumps(dict(known=json.loads(os.environ['FAKE_KNOWN']),seen=seen)));sys.exit(0)
if args[:1]==['compose']:
    (state/'started').write_text(datetime.now(timezone.utc).isoformat().replace('+00:00','Z'))
    with open(str(state/'recreates'),'a') as f:f.write('up\n')
    sys.exit(0)
if args[:2]==['image','inspect']:
    print(os.environ['FAKE_IMAGE_ID']);sys.exit(0)
if args[:1]==['inspect']:
    started=(state/'started').read_text()
    print(json.dumps([dict(Config=dict(Image=os.environ['FAKE_IMAGE'],Env=[n+'=x' for n in env_names(root/'common.env')]+['PATH=x']),
                           Image=os.environ['FAKE_IMAGE_ID'],RestartCount=0,
                           State=dict(Running=True,Restarting=False,StartedAt=started,Health=dict(Status='healthy')))]))
    sys.exit(0)
sys.exit('fake docker: unexpected '+' '.join(args))
'''
FAKE_SYSTEMCTL = '#!/bin/sh\necho inactive\n'


def program():
    text = SCRIPT.read_text().split("<<'PY'\n", 1)[1].split('\nPY\n', 1)[0]
    return text


class FakeHost:
    def __init__(self, tmp_path, *, worker='', api='', common='', known=None):
        self.root = tmp_path / 'srv'
        (self.root / 'probes').mkdir(parents=True)
        self.state = tmp_path / 'state'
        self.state.mkdir()
        (self.state / 'started').write_text('2026-01-01T00:00:00Z')
        self.bin = tmp_path / 'fakebin'
        self.bin.mkdir()
        # a shell wrapper: a shebang cannot hold an interpreter path with spaces
        (self.bin / 'fake_docker.py').write_text(FAKE_DOCKER)
        docker = self.bin / 'docker'
        docker.write_text('#!/bin/sh\nexec %s %s "$@"\n' % (shlex.quote(sys.executable), shlex.quote(str(self.bin / 'fake_docker.py'))))
        docker.chmod(0o755)
        systemctl = self.bin / 'systemctl'
        systemctl.write_text(FAKE_SYSTEMCTL)
        systemctl.chmod(0o755)
        self.write('worker.env', worker)
        self.write('api.env', api)
        self.write('common.env', common)
        self.write('compose.env', 'CJ_BETA_IMAGE=' + IMAGE + '\n')
        text = program()
        changes = ((f"R=Path('/srv/g2c-beta')", 'R=Path(%r)' % str(self.root)),
                   # the owner the fixture files get (on macOS a new file takes its directory's group)
                   ('OWNER=(10001,10001)', 'OWNER=(%d,%d)' % self.owner()),
                   ('time.sleep(20)', 'time.sleep(0)'))
        for old, new in changes:
            assert text.count(old) == 1, old
            text = text.replace(old, new)
        self.program = text
        self.known = known

    def owner(self):
        st = (self.root / 'worker.env').stat()
        return st.st_uid, st.st_gid

    def write(self, name, content):
        path = self.root / name
        path.write_bytes(content.encode() if isinstance(content, str) else content)
        path.chmod(0o600)

    def read(self, name):
        return (self.root / name).read_bytes()

    def recreates(self):
        path = self.state / 'recreates'
        return len(path.read_text().split()) if path.exists() else 0

    def run(self, *args, constants):
        shown = list(constants['SHOWN'])
        known = shown if self.known is None else self.known
        env = dict(os.environ, PATH=str(self.bin) + ':' + os.environ['PATH'], FAKE_ROOT=str(self.root),
                   FAKE_STATE=str(self.state), FAKE_SHOWN=json.dumps(shown), FAKE_SECRET=constants['SECRET'],
                   FAKE_KNOWN=json.dumps(sorted(known)), FAKE_IMAGE=IMAGE, FAKE_IMAGE_ID=IMAGE_ID)
        result = subprocess.run([sys.executable, '-', *args], input=self.program, env=env, cwd=str(self.root),
                                capture_output=True, text=True, timeout=120)
        lines = result.stdout.strip().splitlines()
        try:
            report = json.loads(lines[-1]) if lines else None
        except ValueError:
            report = None
        return result.returncode, report, result.stderr
