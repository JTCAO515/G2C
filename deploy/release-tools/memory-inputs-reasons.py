"""Read-only: why the deployed memory-erasure comparison refuses the stuck scopes' model inputs (R lane P0).

usage: G2C_RELEASE_WORKTREE=<release checkout> rel.sh memory-inputs-reasons.py

No arguments. One ssh running `bash -s`; the fixed script below goes on stdin. On the host it reads the image id of
g2c-beta-worker-1 and, from inside that running worker, the text of cj_strict_json/__init__.py and
cj_cleanup/memory_inputs.py; it pipes them as a prelude (WORKER_IMAGE, SOURCES) followed by the reviewed tool
deploy/hk/memory_inputs_reasons_tool.py into `docker exec -i g2c-beta-postgres-1 python -B -`. Nothing is written on
the host or in any container. The tool runs one READ ONLY transaction with fixed statements and prints counts, key
names, model names, endpoint hosts and profile values only (see its docstring). Prints the tool's JSON line; exit 0
only when that line parses and says MEMORY_INPUTS_REASONS.
"""
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve()
TOOL = HERE.parents[1] / 'hk' / 'memory_inputs_reasons_tool.py'
SSH = ['ssh', '-i', str(Path.home() / '.ssh' / 'g2c-beta.pem'), '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
       '-o', 'ConnectTimeout=8', 'root@47.83.147.176']
REMOTE = ['bash', '-s']
EOF_MARK = 'C9_MEMORY_INPUTS_REASONS_TOOL_END'
WORKER_READ = ('import pathlib;print("SOURCES = "+repr({'
               '"cj_strict_json":pathlib.Path("/app/backend/strict_json/cj_strict_json/__init__.py").read_text(),'
               '"cj_cleanup.memory_inputs":pathlib.Path("/app/backend/cleanup/cj_cleanup/memory_inputs.py").read_text()'
               '}))')
SCRIPT = """set -euo pipefail
image=$(docker inspect -f '{{{{.Image}}}}' g2c-beta-worker-1)
{{
  printf 'WORKER_IMAGE = "%s"\\n' "$image"
  docker exec g2c-beta-worker-1 python -B -c '{read}'
  cat <<'{mark}'
{tool}
{mark}
}} | timeout 120 docker exec -i g2c-beta-postgres-1 python -B -
"""


def script():
    tool = TOOL.read_text()
    if EOF_MARK in tool or "'" in WORKER_READ:
        raise RuntimeError('script quoting')
    return SCRIPT.format(read=WORKER_READ, mark=EOF_MARK, tool=tool.rstrip('\n'))


def main(argv):
    if argv:
        print(__doc__.split('usage:', 1)[1].split('\n\n', 1)[0].strip(), file=sys.stderr)
        return 2
    done = subprocess.run(SSH + REMOTE, input=script().encode('utf-8'), stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=180)
    lines = done.stdout.decode('utf-8', 'replace').strip().splitlines()
    try:
        answer = json.loads(lines[-1]) if lines else None
    except ValueError:
        answer = None
    if done.returncode == 0 and isinstance(answer, dict) and answer.get('result') == 'MEMORY_INPUTS_REASONS':
        print(json.dumps(answer, ensure_ascii=False, sort_keys=True))
        return 0
    print('FAILED exit %d: %s' % (done.returncode, done.stderr.decode('utf-8', 'replace').strip()[-400:]),
          file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
