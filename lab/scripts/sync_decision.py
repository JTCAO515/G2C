"""Copy the intent-gate question set into lab/data/decision-cases.json for the decision-model tab.

The set is the one the repository already uses to judge the "skip the planning intake" rule
(eval/lio_intake_skip_eval.py): every first message is labelled `planning` (it must reach the planning intake:
it names a place, a date, a number of days, a plan, a tool-backed lookup or an edit) or `consult` (a generic
question the gate may send straight to the answer model). The current code rule's own decision
(cj_api.lio_intake_skip.generic_first_question) is stored next to each case, so the lab compares every model
with what production would do today, without running backend code at run time.

Run from a checkout of origin/main (the lab branch may be older than the eval files):

    python3 -B lab/scripts/sync_decision.py --root /path/to/main/checkout
"""
import argparse
import hashlib
import importlib.util
import json
import pathlib
import re
import subprocess
import sys

LAB = pathlib.Path(__file__).resolve().parents[1]
OUT = LAB / 'data' / 'decision-cases.json'
HAN = re.compile(r'[㐀-鿿]')


def load_eval(root):
    path = root / 'eval' / 'lio_intake_skip_eval.py'
    spec = importlib.util.spec_from_file_location('lio_intake_skip_eval_snapshot', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # puts backend/cj_api on sys.path itself
    return module


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', default=str(LAB.parent), help='repository checkout that has eval/lio_intake_skip_eval.py')
    parser.add_argument('--commit', default=None, help='commit the root was taken from (default: git rev-parse HEAD there)')
    args = parser.parse_args()
    root = pathlib.Path(args.root).resolve()
    module = load_eval(root)
    from lio_intake_skip import generic_first_question  # noqa: E402  (path set by the eval module)
    cases, seen = [], {}
    for text, label, source in module.corpus():
        key = text.strip()
        if key in seen:
            # The same sentence in two packs: planning wins, because a wrong skip is the costly mistake.
            if label == 'planning':
                seen[key]['label'] = 'planning'
            seen[key]['sources'].append(source)
            continue
        item = dict(id='dc-' + hashlib.sha256(key.encode()).hexdigest()[:10], text=key, label=label,
                    locale='zh' if HAN.search(key) else 'en', sources=[source],
                    rule_skip=bool(generic_first_question(key, turns=[0], refs=(), previous=None)))
        seen[key] = item
        cases.append(item)
    commit = args.commit or subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root, capture_output=True, text=True).stdout.strip()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(dict(source_commit=commit, source='eval/lio_intake_skip_eval.py corpus()', cases=cases),
                              ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    planning = sum(c['label'] == 'planning' for c in cases)
    print(f'{OUT.relative_to(LAB.parent)}: {len(cases)} cases ({planning} planning, {len(cases) - planning} consult) from {commit[:8]}',
          file=sys.stderr)


if __name__ == '__main__':
    main()
