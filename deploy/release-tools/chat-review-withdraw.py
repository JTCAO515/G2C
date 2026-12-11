"""Withdraw one account's consent to having its chats read, on an emailed request (#2806; policy 1.3 section 8).

usage: G2C_RELEASE_WORKTREE=<release checkout> rel.sh chat-review-withdraw.py [--apply] [--scope-digest]

Reads one line on stdin: the account's invitation code (long Demo code, G2C@NN or CJ_Tester@NN), or with
--scope-digest the 64-hex sha256 of the account's message scope (for an account without a code). The code never goes
on a command line: it is turned into the scope digest here on the Mac (deploy.hk.demo_login.invitation_subject,
cj_api.local_app.scope_for), and only that digest is sent. Formal sign-in accounts have no code: without a digest
they are refused as unsupported_account_kind (report to the coordinator; do not guess).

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
DIGEST = re.compile(r'[0-9a-f]{64}')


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
    flags = set(argv)
    if len(flags) != len(argv) or not flags <= {'--apply', '--scope-digest'}:
        raise Refused('usage')
    return '--apply' in flags, '--scope-digest' in flags


def main(argv, stdin=sys.stdin, run=subprocess.run):
    try:
        apply, by_digest = parse(argv)
        digest = digest_for(stdin.readline(), by_digest)
    except Refused as refused:
        if refused.args[0] == 'usage':
            print(__doc__.split('usage:', 1)[1].split('\n\n', 1)[0].strip(), file=sys.stderr)
        else:
            print('REFUSED %s' % refused.args[0], file=sys.stderr)
        return 2
    try:
        done = run(SSH + REMOTE + [digest] + (['--apply'] if apply else []), input=TOOL.read_bytes(),
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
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
