"""Read-only counts behind the Hong Kong memory-erasure 503s (R lane P0, coord/notes/r-p0-memory-erasure-503.md).

usage: G2C_RELEASE_WORKTREE=<release checkout> rel.sh memory-erasure-readback.py [--compare <dry-run.json> <execute.json>]

--compare (#3084) is local only, no ssh: the two files are the JSON lines memory-erasure-recover.py printed, the dry run
taken before and the execution. Prints, per operation label, target and table, equal / unequal / unreadable (the table
was not written by this execution, or one side has no counts), counts only. Exit 0 when nothing is unequal or
unreadable, 1 otherwise, 2 on a usage error or an unreadable file.

Without arguments: One ssh; the reviewed database tool deploy/hk/memory_erasure_readback_tool.py goes on stdin to
`docker exec -i g2c-beta-postgres-1 python -B -`, so nothing but fixed words is on the remote command line and no
SQL can be given from outside. The tool runs one READ ONLY transaction with fixed statements and prints counts,
states, cleanup target names and top-level JSON key names only (see its docstring). No lock: it changes nothing.
Prints the tool's JSON line; exit 0 only when that line parses and says MEMORY_ERASURE_READBACK.
"""
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve()
TOOL = HERE.parents[1] / 'hk' / 'memory_erasure_readback_tool.py'
SSH = ['ssh', '-i', str(Path.home() / '.ssh' / 'g2c-beta.pem'), '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
       '-o', 'ConnectTimeout=8', 'root@47.83.147.176']
REMOTE = ['timeout', '120', 'docker', 'exec', '-i', 'g2c-beta-postgres-1', 'python', '-B', '-']
RECOVER = HERE.parents[1] / 'hk' / 'memory_erasure_recover_tool.py'
LABEL = re.compile(r'[0-9a-f]{16}')
NAME = re.compile(r'[a-z][a-z_:]{0,79}')


def compare(dry, executed):
    """{label: {target: {table: verdict}}} for two recovery outputs. Only fixed-shape names are echoed."""
    spec = importlib.util.spec_from_file_location('memory_erasure_recover_tool', RECOVER)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    if dry.get('result') != tool.RESULT_DRYRUN or executed.get('result') != tool.RESULT_DONE:
        raise ValueError('results')
    planned = {e['label']: e.get('counts') or {} for e in dry['operations'] if e.get('whitelisted') is not False}
    done = {e['label']: e for e in executed['operations']}
    out = {}
    for label in sorted(set(planned) | set(done)):
        if not LABEL.fullmatch(label):
            raise ValueError('label')
        entry = done.get(label) or {}
        actions, actual = entry.get('actions') or {}, entry.get('counts') or {}
        targets = out[label] = {}
        for target in tool.COUNTED:
            ran = actions.get(target) in ('advance', 'reexecute')
            known = label in planned and (target in planned[label] or target == 'business/usage')
            want = tool.comparable(target, planned.get(label, {}).get(target))
            got = tool.comparable(target, actual.get(target))
            rows = {}
            for path in sorted(set(want) | set(got)):
                key = '.'.join(path)
                if not NAME.fullmatch(key.replace('.', '_')):
                    raise ValueError('table')
                rows[key] = ('unreadable' if not (ran and known) else
                             'equal' if want.get(path, 0) == got.get(path, 0) else 'unequal')
            if not rows and not (ran and known):
                rows['*'] = 'unreadable'
            targets[target] = rows
    return out


def compare_files(paths):
    try:
        dry, executed = (json.loads(Path(p).read_text().strip().splitlines()[-1]) for p in paths)
        out = compare(dry, executed)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
        print('FAILED the two files are not a recovery dry run and a finished execution', file=sys.stderr)
        return 2
    verdicts = [v for targets in out.values() for rows in targets.values() for v in rows.values()]
    summary = {v: verdicts.count(v) for v in ('equal', 'unequal', 'unreadable')}
    print(json.dumps(dict(result='MEMORY_ERASURE_COUNTS_COMPARE', operations=out, summary=summary), sort_keys=True))
    return 0 if verdicts and not summary['unequal'] and not summary['unreadable'] else 1


def main(argv):
    if len(argv) == 3 and argv[0] == '--compare':
        return compare_files(argv[1:])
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
