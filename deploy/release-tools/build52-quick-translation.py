"""Legacy login helpers used by release checks. The original Build 52 entry stays disabled."""
import json
import os
from pathlib import Path
import stat

from cj_strict_json import compact
from deploy.hk.demo_login import invitation_subject
from deploy.hk.plugin_roster import generate_plugin_subjects


# Private state (gates, evidence, logs, tokens) stays outside the repository; see README.md.
STATE = Path(os.environ.get('G2C_RELEASE_STATE', '~/.local/share/g2c/b-server-smoke-20261118')).expanduser().resolve()
SAMPLES = STATE.parent/'b1048-m1-deploy-20261116/A1124-198-shortcode-samples-20261117'
ROLES = """import json,subprocess,sys
if not __debug__:
 raise SystemExit(2)
source,image,program=sys.argv[1:]
fmt='{{index .Config.Labels "org.opencontainers.image.revision"}}\\t{{.Image}}\\t{{.State.Running}}\\t{{json .Config.Cmd}}'
for role in ('api','worker'):
 row=subprocess.check_output(['docker','inspect','--format',fmt,'g2c-beta-'+role+'-1'],timeout=15)
 actual=row.decode().strip().split('\\t')
 assert actual[:3]==[source,image,'true'] and json.loads(actual[3])==[role]
raise SystemExit(subprocess.call(['docker','exec','-i','g2c-beta-worker-1','python','-B','-c',program]))
"""


def private(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600:
        raise ValueError('private_smoke_input_required')
    return path.read_bytes()


LOGIN = r"""
import json,os,sys
from datetime import datetime,timezone
from urllib.request import Request,build_opener
from deploy.hk.configuration import TRANSLATION_INTERNAL_SUBJECTS,load_secret_environment
from deploy.hk.demo_login import ROLLING_VERSION,invitation_subject
from deploy.hk.plugin_roster import configured_plugin_subjects
from deploy.hk.server_smoke import NoRedirect,ORIGIN
from deploy.hk.translation_relay import translation_state
from cj_strict_json import compact

try:
 if not __debug__:
  raise ValueError('non_optimized_worker_required')
 packet=json.load(sys.stdin)
 load_secret_environment('worker')
 roster=configured_plugin_subjects(os.environ[TRANSLATION_INTERNAL_SUBJECTS])
 assert translation_state() is True
 subject=invitation_subject(packet['code'])
 assert subject is not None and subject==packet['subject']
 assert (subject in roster) is packet['expected_member']
 start,end=[datetime.fromisoformat(packet[n]) for n in ('starts_at','ends_at')]
 now=datetime.now(timezone.utc)
 assert start<=now and (end-now).total_seconds()>=12
 raw=compact(dict(version=ROLLING_VERSION, invite_code=packet['code']))
 req=Request(ORIGIN+'/v2/demo-invite-sessions', data=raw,method='POST',
             headers={'Content-Type':'application/json'})
 with build_opener(NoRedirect()).open(req,timeout=10) as response:
  result=response.read(8193)
  assert response.status==200 and len(result)<=8192
 grant=json.loads(result)
 assert grant['version']==ROLLING_VERSION and grant['subject']==subject
 assert datetime.fromisoformat(grant['expires_at'].replace('Z','+00:00'))>=end
 print(json.dumps(dict(subject=subject,credential=grant['access_token'])),flush=True)
except Exception:
 raise SystemExit(2) from None
"""


def login(path, envelope, ops, *, expected_member):
    code = private(path).decode('ascii').strip()
    subject = invitation_subject(code)
    if subject is None or (subject in generate_plugin_subjects()) != expected_member:
        raise ValueError('wrong_frozen_login_group')
    request = compact(dict(code=code,subject=subject,expected_member=expected_member,
                           starts_at=envelope['starts_at'],ends_at=envelope['ends_at']))
    # Capture strictly in memory. The durable capture helper writes stdout to a file.
    response = ops['remote'](['flock','-n',ops['LOCK'],'python3','-I','-B','-c',
        ROLES,envelope['source'],envelope['image'],LOGIN],request,timeout=38)
    if response.returncode != 0:
        raise ValueError('roster_smoke_admission_unverified')
    grant = json.loads(response.stdout)
    if grant.get('subject') != subject or not isinstance(grant.get('credential'),str):
        raise ValueError('wrong_qualified_smoke_group')
    return grant


DEPRECATED = ('deprecated (#2617): 已废弃，请用 translation_login.py 和对应的 s-build 工具 '
              '(s-build52-quick.py, s55/s60/s63/s65, s-build53-batch-smoke*.py)')


def main():
    # #2617: this entry checks the translation roster without the formal pool, so it can no longer pass. The
    # release smokes still borrow LOGIN, login() and SAMPLES from this file through runpy; only the entry is shut.
    raise SystemExit(DEPRECATED)


if __name__ == '__main__':
    main()
