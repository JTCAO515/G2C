"""Read-only counts behind the Hong Kong memory-erasure 503s (R lane P0, coord/notes/r-p0-memory-erasure-503.md).

usage: G2C_RELEASE_WORKTREE=<release checkout> rel.sh memory-erasure-readback.py

No arguments. One ssh; the reviewed database tool deploy/hk/memory_erasure_readback_tool.py goes on stdin to
`docker exec -i g2c-beta-postgres-1 python -B -`, so nothing but fixed words is on the remote command line and no
SQL can be given from outside. The tool runs one READ ONLY transaction with fixed statements and prints counts,
states, cleanup target names and top-level JSON key names only (see its docstring). No lock: it changes nothing.
Prints the tool's JSON line; exit 0 only when that line parses and says MEMORY_ERASURE_READBACK.
"""
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve()
TOOL = HERE.parents[1] / 'hk' / 'memory_erasure_readback_tool.py'
SSH = ['ssh', '-i', str(Path.home() / '.ssh' / 'g2c-beta.pem'), '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
       '-o', 'ConnectTimeout=8', 'root@47.83.147.176']
REMOTE = ['timeout', '120', 'docker', 'exec', '-i', 'g2c-beta-postgres-1', 'python', '-B', '-']


def main(argv):
    if argv:
        print(__doc__.split('usage:', 1)[1].split('\n\n', 1)[0].strip(), file=sys.stderr)
        return 2
    done = subprocess.run(SSH + REMOTE, input=TOOL.read_bytes(), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=180)
    lines = done.stdout.decode('utf-8', 'replace').strip().splitlines()
    try:
        answer = json.loads(lines[-1]) if lines else None
    except ValueError:
        answer = None
    if done.returncode == 0 and isinstance(answer, dict) and answer.get('result') == 'MEMORY_ERASURE_READBACK':
        print(json.dumps(answer, ensure_ascii=False, sort_keys=True))
        return 0
    # The tool's refusal line names only a condition or an error class; anything else is cut short.
    print('FAILED exit %d: %s' % (done.returncode, done.stderr.decode('utf-8', 'replace').strip()[-400:]),
          file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
