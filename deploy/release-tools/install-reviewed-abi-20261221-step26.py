"""Install the S26 compatibility policy after independent review and under the release lock.

S25.1 (88ee21d4) stays eligible. The 80892308 set adds migrations 0073 through 0076.
Verify all four hashes again on the actual release source. Keep the prior policy for reviewed recovery.
"""
import hashlib
import os
from pathlib import Path
import runpy
import sys

CODE = Path(__file__).resolve().parent
# Private state (gates, evidence, logs, tokens) stays outside the repository; see README.md.
STATE = Path(os.environ.get('G2C_RELEASE_STATE', '~/.local/share/g2c/b-server-smoke-20261118')).expanduser().resolve()
OPS = runpy.run_path(str(CODE / 'hk-operator.py'))
OLD = 'f62fcb474d1e59153bf96fc728e6e74381f09d433d999ac14ba7496f1571ffb8'
NEW = 'd87b4dd62a4bd20d21b3bcdece755ee023fbfbfc55961fb34aef93436ea132c9'
INPUT = STATE / 'policy-88ee21d4-80892308-20261221.json'
PROGRAM = r"""
import hashlib,os,stat,subprocess,sys
from pathlib import Path

target=Path('/srv/g2c-beta/quota-self-service-20261112/app-release-policy.json')
backup=Path('/srv/g2c-beta/probes/b-smoke-20261118-80/prior-app-release-policy-20261221-step26.json')
current='88ee21d496e924646c2bf73fdfa00e37ed7d6b7f'
current_image='sha256:74cbc58823e4845b1255d5c239d7ae3d3c85832ae51659b9934b7b1d23e5f379'
old,new=sys.argv[1:]
meta=target.lstat()
assert stat.S_ISREG(meta.st_mode) and meta.st_uid==0 and stat.S_IMODE(meta.st_mode)==0o600
initial=target.read_bytes()
candidate=sys.stdin.buffer.read(65537)
assert 0<len(candidate)<=65536 and hashlib.sha256(initial).hexdigest()==old
assert hashlib.sha256(candidate).hexdigest()==new
for role in ('api','worker'):
    state=subprocess.check_output(['docker','inspect','--format',
        '{{index .Config.Labels "org.opencontainers.image.revision"}} {{.State.Running}} {{.Image}}',
        'g2c-beta-'+role+'-1'],universal_newlines=True).split()
    assert state==[current,'true',current_image]

def save(path,data):
    descriptor=os.open(str(path),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(descriptor,'wb') as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())

save(backup,initial)
pending=target.with_name('.app-release-policy.20261221-step26.pending')
save(pending,candidate)
pending.replace(target)
descriptor=os.open(str(target.parent),os.O_RDONLY|os.O_DIRECTORY)
try:os.fsync(descriptor)
finally:os.close(descriptor)
assert hashlib.sha256(target.read_bytes()).hexdigest()==new
print('Exact reviewed application compatibility input installed')
"""

if __name__=='__main__':
    if sys.flags.optimize or sys.argv[1:] != [NEW]:
        raise SystemExit('Explicit R-approved digest required')
    raw=INPUT.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=NEW:
        raise SystemExit('Compatibility input bytes changed')
    result=OPS['captured'](['flock','-n',OPS['LOCK'],'python3','-I','-B','-c',PROGRAM,OLD,NEW],
                            raw,name='20261221-abi-88ee-8089-install',timeout=40)
    if result.stdout:
        print(result.stdout.decode().strip())
    raise SystemExit(result.returncode)
