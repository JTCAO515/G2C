"""#2317: map a `LIO_RUN_UNKNOWN ... site=<hash>` back to its ProviderUnknown raise site(s), offline.

    python3 -I -B scripts/lio_unknown_sites.py [<site> ...]

Reads backend/**/*.py only (no network, no Hong Kong). Prints `site<TAB>path:line<TAB>message` for every
ProviderUnknown (or subclass) constructed with a literal message; with arguments, only those sites.
The same message at several lines shares one site; the log line's `phase` narrows it. A bare
`raise ProviderUnknown` (no message) logs site=e3b0c44298fc.
`nonliteral()` lists constructions whose message is not a literal: their site cannot be mapped."""
import ast
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
# Subclasses that take (reason, message) instead of (message,).
REASON_FIRST = frozenset({'_M4Rejection'})
# Subclasses whose constructor fixes its own message (super().__init__ literal); argument is a payload.
FIXED_MESSAGE = frozenset({'CompleteUnsettledAnswer', 'CompleteUnsettledTurn'})


def site_of(message):
    return hashlib.sha256(message.encode('utf-8', 'surrogatepass')).hexdigest()[:12]


def _trees(root):
    for path in sorted((root / 'backend').rglob('*.py')):
        if '/tests/' in path.as_posix() or '.venv' in path.parts:
            continue
        yield path.relative_to(root).as_posix(), ast.parse(path.read_bytes(), str(path))


def _name(node):
    return node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None


def _classes(trees):
    names = {'ProviderUnknown'}
    while True:
        found = {node.name for _, tree in trees for node in ast.walk(tree) if isinstance(node, ast.ClassDef)
                 and any(_name(base) in names for base in node.bases)}
        if found <= names:
            return names
        names |= found


def _scan(root):
    trees = list(_trees(root))
    classes = _classes(trees)
    for path, tree in trees:
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name in classes - REASON_FIRST:
                for call in ast.walk(node):
                    if (isinstance(call, ast.Call) and _name(call.func) == '__init__'
                            and isinstance(call.func.value, ast.Call) and _name(call.func.value.func) == 'super'):
                        yield path, call, node.name, call.args[0] if call.args else None
            elif isinstance(node, ast.Call) and _name(node.func) in classes - FIXED_MESSAGE:
                index = 1 if _name(node.func) in REASON_FIRST else 0
                yield path, node, _name(node.func), node.args[index] if len(node.args) > index else None


def sites(root=ROOT):
    return [(site_of(arg.value), f'{path}:{call.lineno}', arg.value) for path, call, _, arg in _scan(root)
            if isinstance(arg, ast.Constant) and type(arg.value) is str]


def nonliteral(root=ROOT):
    return [f'{path}:{call.lineno} {name}' for path, call, name, arg in _scan(root)
            if not (isinstance(arg, ast.Constant) and type(arg.value) is str)]


def main(argv):
    wanted = set(argv)
    for site, where, message in sites():
        if not wanted or site in wanted:
            print(f'{site}\t{where}\t{message}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
