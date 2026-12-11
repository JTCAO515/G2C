"""Withdraw one account's consent to having its chats read, on an emailed request (#2806; policy 1.3 section 8).

usage: G2C_RELEASE_WORKTREE=<release checkout> rel.sh chat-review-withdraw.py [--apply] [--scope-digest | --email]

Reads one line on stdin: the account's invitation code (long Demo code, G2C@NN or CJ_Tester@NN), or with
--scope-digest the 64-hex sha256 of the account's message scope (for an account without a code). The code never goes
on a command line: it is turned into the scope digest here on the Mac (deploy.hk.demo_login.invitation_subject,
cj_api.local_app.scope_for), and only that digest is sent. Formal sign-in accounts have no code: without a digest
they are refused as unsupported_account_kind (report to the coordinator; do not guess).

--email (#2816): stdin is the address an email-sign-in account signs in with. Its identity digest is an HMAC under a
key that only the Hong Kong worker.env holds, so it cannot be worked out here: the address is normalised here
(cj_auth.formal_signin.normalize_email) and goes inside the program on ssh's stdin (never on a command line, never
printed); that program reads the key from worker.env (10001 0600) on the host, computes the digest, forgets the
address and the key, and gives only the digest to the database tool with --email-identity. Only provider 'email'
identities are looked up. An Apple/Google account that signed in with a verified email holds one too and is found;
the answer says has_provider_identity: true (report it to the coordinator with the result). An Apple/Google account
without one cannot be found from an address. Apple/Google accounts stay out of reading (总控 reminders 423).

Without --apply: a dry run that changes nothing and says what would be written. With --apply: one row 'withdrawn'
appended and read back (deploy/hk/chat_review_withdraw_tool.py, which goes on stdin to
`docker exec -i g2c-beta-postgres-1 python -B - <digest> [--apply]`; no SQL can be given from outside). Every real
write is run by C9 from an execution note approved by the coordinator; runbook deploy/hk/README.md.

Run it through rel.sh from the clean release-source checkout (G2C_RELEASE_WORKTREE): rel.sh sets
PYTHONPATH=.:scripts:backend there, which is where invitation_subject and scope_for are imported from. Give the code
from a file, not on the command line: `< <0600 file>` or `pbpaste |`, so it stays out of shell history and notes.
After any failure, dry-run again to see the state before running anything else.

Prints the tool's JSON line (counts, booleans, outcome and the first 12 hex digits of the digest only); exit 0 only
when that line parses, says CHAT_REVIEW_WITHDRAW and its read-back is consistent.
"""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve()
TOOL = HERE.parents[1] / 'hk' / 'chat_review_withdraw_tool.py'
SSH = ['ssh', '-i', str(Path.home() / '.ssh' / 'g2c-beta.pem'), '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
       '-o', 'ConnectTimeout=8', 'root@47.83.147.176']
REMOTE = ['timeout', '60', 'docker', 'exec', '-i', 'g2c-beta-postgres-1', 'python', '-B', '-']
HOST_REMOTE = ['timeout', '90', 'python3', '-I', '-']
DIGEST = re.compile(r'[0-9a-f]{64}')


HOST = r'''
import base64,hashlib,hmac,os,stat,subprocess,sys
if not __debug__:raise SystemExit('run with assertions on (python3 -I, no -O)')
WORKER='/srv/g2c-beta/worker.env';PG='g2c-beta-postgres-1';NAME=b'CJ_FORMAL_SIGNIN_IDENTITY_KEY_B64'
def refuse(condition):
    print('REFUSED '+condition);sys.exit(2)
def identity_key():
    try:fd=os.open(WORKER,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    except OSError:refuse('worker_env_unavailable')
    with os.fdopen(fd,'rb') as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or stat.S_IMODE(st.st_mode)!=0o600 or (st.st_uid,st.st_gid)!=(10001,10001):
            refuse('worker_env_not_10001_0600')
        raw=f.read(65537)
    if len(raw)>65536:refuse('worker_env_over_limit')
    found=[v for n,_,v in (l.partition(b'=') for l in raw.split(b'\n')) if n==NAME]
    if len(found)!=1:refuse('identity_key_missing')
    try:key=base64.b64decode(found[0],validate=True)
    except ValueError:refuse('identity_key_invalid')
    if len(key)<32:refuse('identity_key_invalid')
    return key
key=identity_key()
digest=hmac.new(key,b'\x00'.join(p.encode('utf-8') for p in ('email',EMAIL)),hashlib.sha256).hexdigest()   # formal_signin._mac
key=EMAIL=None
done=subprocess.run(['timeout','60','docker','exec','-i',PG,'python','-B','-',digest]+(['--apply'] if APPLY else [])
                    +['--email-identity'],input=TOOL_SOURCE.encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE)
lines=done.stdout.decode('utf-8','replace').strip().splitlines()
print(lines[-1] if lines else 'FAILED no answer from the database tool')
sys.exit(done.returncode)
'''


class Refused(Exception):
    pass


def digest_for(line, by_digest):
    """The scope digest for one stdin line; never echoes the line."""
    value = line.strip()
    if not value:
        raise Refused('empty_input')
    if by_digest:
        if DIGEST.fullmatch(value) is None:
            raise Refused('digest_invalid')
        return value
    from cj_api.local_app import ISSUER, scope_for
    from deploy.hk.demo_login import invitation_subject
    subject = invitation_subject(value)
    if subject is None:
        raise Refused('unsupported_account_kind')
    return hashlib.sha256(scope_for(ISSUER, subject).encode('utf-8')).hexdigest()


def parse(argv):
    """(apply, kind) with kind 'code', 'digest' or 'email'."""
    flags = set(argv)
    if len(flags) != len(argv) or not flags <= {'--apply', '--scope-digest', '--email'} \
            or {'--scope-digest', '--email'} <= flags:
        raise Refused('usage')
    return '--apply' in flags, 'digest' if '--scope-digest' in flags else 'email' if '--email' in flags else 'code'


def email_for(line):
    """The normalised address for one stdin line; never echoes it."""
    from cj_auth.formal_signin import normalize_email
    if not line.strip():
        raise Refused('empty_input')
    try:
        return normalize_email(line)
    except ValueError:
        raise Refused('email_invalid') from None


def email_program(email, apply):
    """The host program: the address and the tool source are Python literals in it, on stdin only."""
    return ('EMAIL=%r\nAPPLY=%r\nTOOL_SOURCE=%r\n' % (email, bool(apply), TOOL.read_text(encoding='utf-8'))) + HOST


def main(argv, stdin=sys.stdin, run=subprocess.run):
    try:
        apply, kind = parse(argv)
        if kind == 'email':
            email = email_for(stdin.readline())
        else:
            digest = digest_for(stdin.readline(), kind == 'digest')
    except Refused as refused:
        if refused.args[0] == 'usage':
            print(__doc__.split('usage:', 1)[1].split('\n\n', 1)[0].strip(), file=sys.stderr)
        else:
            print('REFUSED %s' % refused.args[0], file=sys.stderr)
        return 2
    if kind == 'email':
        command, data = SSH + HOST_REMOTE, email_program(email, apply).encode('utf-8')
        email = None
    else:
        command, data = SSH + REMOTE + [digest] + (['--apply'] if apply else []), TOOL.read_bytes()
    try:
        done = run(command, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    except subprocess.TimeoutExpired:   # its message would carry the whole command line, digest included
        print('FAILED timeout: the write may still have committed; dry-run again before anything else', file=sys.stderr)
        return 1
    lines = done.stdout.decode('utf-8', 'replace').strip().splitlines()
    try:
        answer = json.loads(lines[-1]) if lines else None
    except ValueError:
        answer = None
    if (done.returncode == 0 and isinstance(answer, dict) and answer.get('result') == 'CHAT_REVIEW_WITHDRAW'
            and answer.get('readback_ok') is True):
        print(json.dumps(answer, sort_keys=True))
        return 0
    # The tool's own refusal is one fixed line (REFUSED <condition> / FAILED <class>); anything else is cut short.
    tail = (lines[-1] if lines else '')[:120]
    print('FAILED exit %d: %s %s' % (done.returncode, tail, done.stderr.decode('utf-8', 'replace').strip()[-300:]),
          file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
