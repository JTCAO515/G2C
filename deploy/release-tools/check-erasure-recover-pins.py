"""Does the memory-erasure recovery tool's pin still match the image Hong Kong runs? (#3304)

usage: python3 -B deploy/release-tools/check-erasure-recover-pins.py --commit <rev>     # the release source, in this checkout
       python3 -B deploy/release-tools/check-erasure-recover-pins.py --root <dir>       # an extracted image tree, e.g. a docker cp of /app

deploy/hk/memory_erasure_recover_tool.py (PINNED_SOURCES) refuses, before any database access, to run on an image whose
files are not the ones it was reviewed on. A new Hong Kong image therefore leaves Hong Kong without a recovery tool until the
pin is re-reviewed and moved. Run this when the release sheet names a new source commit (or after the image is built), and
re-pin first when it fails. Reads files only: no ssh, no docker, no database.

Prints one JSON line: result MEMORY_ERASURE_RECOVER_PINS_OK or _MISMATCH (with the paths that differ or are absent, and the
registry sha256 prefix of the tree judged). Exit 0 when every pinned file matches, 1 on a mismatch, 2 on a usage error.
"""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
TOOL = HERE.parents[1] / 'hk' / 'memory_erasure_recover_tool.py'
OK = 'MEMORY_ERASURE_RECOVER_PINS_OK'
MISMATCH = 'MEMORY_ERASURE_RECOVER_PINS_MISMATCH'


def load_tool():
    spec = importlib.util.spec_from_file_location('memory_erasure_recover_tool', TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_commit(rev):
    def read(path):
        done = subprocess.run(['git', 'show', rev + ':' + path], cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        return done.stdout if done.returncode == 0 else None
    return read


def read_root(root):
    def read(path):
        file = Path(root) / path
        return file.read_bytes() if file.is_file() and not file.is_symlink() else None
    return read


def check(tool, read):
    """(exit code, the JSON-able result) for one reader."""
    bad = tool.pin_mismatches(read)
    registry = read('backend/storage-registry.json')
    value = dict(result=MISMATCH if bad else OK, pinned=len(tool.PINNED_SOURCES), mismatched=bad,
                 registry_sha16=None if registry is None else sha256(registry).hexdigest()[:16],
                 pinned_registry_sha16=tool.PINNED_SOURCES['backend/storage-registry.json'][:16])
    return (1 if bad else 0), value


def main(argv):
    if len(argv) != 2 or argv[0] not in ('--commit', '--root') or not argv[1] or argv[1].startswith('-'):
        print(__doc__.split('\n\n')[0], file=sys.stderr)
        return 2
    if argv[0] == '--commit':
        resolved = subprocess.run(['git', 'rev-parse', '--verify', '--quiet', argv[1] + '^{commit}'], cwd=REPO,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        if resolved.returncode != 0:
            print('not a commit in this checkout: ' + argv[1], file=sys.stderr)
            return 2
        read = read_commit(resolved.stdout.strip())
    else:
        if not Path(argv[1]).is_dir():
            print('not a directory: ' + argv[1], file=sys.stderr)
            return 2
        read = read_root(argv[1])
    code, value = check(load_tool(), read)
    print(json.dumps(value, separators=(',', ':'), sort_keys=True))
    return code


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
