"""Install the S27 compatibility policy after independent review and under the release lock.

S26 (827ec5dd) stays eligible. The 380bb37c set adds migration 0077_i18n_7lang.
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
OLD = 'd87b4dd62a4bd20d21b3bcdece755ee023fbfbfc55961fb34aef93436ea132c9'
NEW = 'd7b316f43767a512641538f61850932bc8d4dd26643a2c37b5d3a98b026a59bf'
INPUT = STATE / 'policy-827ec5dd-380bb37c-20261222.json'
PROGRAM = r"""
import hashlib,os,stat,subprocess,sys
from pathlib import Path

target=Path('/srv/g2c-beta/quota-self-service-20261112/app-release-policy.json')
backup=Path('/srv/g2c-beta/probes/b-smoke-20261118-80/prior-app-release-policy-20261222-step27.json')
current='827ec5dd000541941faaf00e2b8c4c83f13a6c2e'
current_image='sha256:f86534e119cc86183e872d55b2913297f3fe674f7ca1ab6a3f38dc1e18a9419f'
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
pending=target.with_name('.app-release-policy.20261222-step27.pending')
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
                            raw,name='20261222-abi-827e-380b-install',timeout=40)
    if result.stdout:
        print(result.stdout.decode().strip())
    raise SystemExit(result.returncode)
