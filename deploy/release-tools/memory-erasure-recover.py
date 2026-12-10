"""Finish the 5 stuck Hong Kong memory erasures (R lane #3029, coord/notes/r-recovery-5-erasures-plan.md).

usage: G2C_RELEASE_WORKTREE=<release checkout> rel.sh memory-erasure-recover.py [--image sha256:<hex64>] [--dry-run <hex64> ... | --execute <hex64> ...]

--image (first, required with --execute): the api image id the dry run printed (api_image). The B segment refuses
(image_mismatch) before any database access when the running g2c-beta-api-1 is another image.
No other argument: dry run of every candidate. --dry-run with the whitelist: dry run judged against it (the counts outside
the whitelist are what C9 steps 0 and 7 compare). --execute with the whitelist (5 values, each sha256(operation_id)
as the dry run prints them): finish exactly those, or refuse and change nothing. Hong Kong user data is deleted:
only after JT's approval, per the C9 order.

One ssh running `bash -s`; the fixed script below goes on stdin. On the host it reads the image id of g2c-beta-api-1,
runs the reviewed A segment deploy/hk/memory_erasure_recover_select.py in g2c-beta-postgres-1 (operator, one READ ONLY
transaction) and pipes its single `SELECTION = ...` line, behind a prelude (API_IMAGE, ARGUMENTS) and followed by the
reviewed B segment deploy/hk/memory_erasure_recover_tool.py, into `docker exec -i g2c-beta-api-1 python -B -`. The
identifiers A hands to B exist only in that pipe: nothing is written on the host and nothing but B's JSON line (labels,
counts, states, names) is printed. Only fixed words and validated hex values are on the remote command line.

Prints B's JSON line. Exit 0 when it is MEMORY_ERASURE_RECOVER_DRYRUN or _DONE, 3 when the payload barrier was busy
(nothing written for that operation; run again later), 2 on a usage error, 1 otherwise. The remote stderr is never
echoed (a traceback can quote what the pipe carried): only A's fixed failure line, when present and well formed.
"""
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve()
SELECT = HERE.parents[1] / 'hk' / 'memory_erasure_recover_select.py'
TOOL = HERE.parents[1] / 'hk' / 'memory_erasure_recover_tool.py'
SSH = ['ssh', '-i', str(Path.home() / '.ssh' / 'g2c-beta.pem'), '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
       '-o', 'ConnectTimeout=8', 'root@47.83.147.176']
REMOTE = ['bash', '-s']
SELECT_MARK = 'C9_MEMORY_ERASURE_RECOVER_SELECT_END'
TOOL_MARK = 'C9_MEMORY_ERASURE_RECOVER_TOOL_END'
HEX64 = re.compile(r'[0-9a-f]{64}')
IMAGE = re.compile(r'sha256:[0-9a-f]{64}')
SELECT_FAILED = re.compile(r'\{"result": "MEMORY_ERASURE_RECOVER_SELECT_FAILED", "detail": "[A-Za-z][A-Za-z ._-]{0,80}"\}')
SCRIPT = """set -euo pipefail
image=$(docker inspect -f '{{{{.Image}}}}' g2c-beta-api-1)
{{
  printf 'API_IMAGE = "%s"\\n' "$image"
  printf '%s\\n' '{arguments}'
  timeout 120 docker exec -i g2c-beta-postgres-1 python -B - <<'{select_mark}'
{select}
{select_mark}
  cat <<'{tool_mark}'
{tool}
{tool_mark}
}} | timeout 900 docker exec -i g2c-beta-api-1 python -B -
"""


def arguments(argv):
    """The ARGUMENTS prelude line, or None on a usage error."""
    image = None
    if argv[:1] == ['--image']:
        if len(argv) < 2 or not IMAGE.fullmatch(argv[1]):
            return None
        image, argv = argv[1], argv[2:]
    shown = 'None' if image is None else '"%s"' % image
    if not argv:
        return 'ARGUMENTS = {"mode": "dry-run", "whitelist": None, "image": %s}' % shown
    if argv[0] not in ('--dry-run', '--execute') or len(argv) < 2 or not all(HEX64.fullmatch(v) for v in argv[1:]):
        return None
    if argv[0] == '--execute' and image is None:
        return None
    return 'ARGUMENTS = {"mode": "%s", "whitelist": [%s], "image": %s}' % (
        argv[0][2:], ', '.join('"%s"' % v for v in argv[1:]), shown)


def script(prelude):
    select, tool = SELECT.read_text(), TOOL.read_text()
    if (SELECT_MARK in select or SELECT_MARK in tool or TOOL_MARK in select or TOOL_MARK in tool
            or "'" in prelude or '\\' in prelude):
        raise RuntimeError('script quoting')
    return SCRIPT.format(arguments=prelude, select_mark=SELECT_MARK, select=select.rstrip('\n'),
                         tool_mark=TOOL_MARK, tool=tool.rstrip('\n'))


def main(argv):
    prelude = arguments(argv)
    if prelude is None:
        print(__doc__.split('usage:', 1)[1].split('\n\n', 1)[0].strip(), file=sys.stderr)
        return 2
    done = subprocess.run(SSH + REMOTE, input=script(prelude).encode('utf-8'), stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=1200)
    lines = done.stdout.decode('utf-8', 'replace').strip().splitlines()
    try:
        answer = json.loads(lines[-1]) if lines else None
    except ValueError:
        answer = None
    result = answer.get('result') if isinstance(answer, dict) else None
    if result is not None:
        print(json.dumps(answer, ensure_ascii=False, sort_keys=True))
    if done.returncode == 0 and result in ('MEMORY_ERASURE_RECOVER_DRYRUN', 'MEMORY_ERASURE_RECOVER_DONE'):
        return 0
    if done.returncode == 3 and result == 'MEMORY_ERASURE_RECOVER_BARRIER_BUSY':
        return 3
    # Never the remote stderr itself: only A's fixed failure line (a condition or an error class) passes.
    shown = [line for line in done.stderr.decode('utf-8', 'replace').splitlines() if SELECT_FAILED.fullmatch(line)]
    print('FAILED exit %d%s' % (done.returncode, ''.join('\n' + line for line in shown[-1:])), file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
