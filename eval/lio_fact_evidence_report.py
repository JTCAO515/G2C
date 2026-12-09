"""F-4 (#2736): how often the fact-source comparison would fire on a set of recorded answers, and a seeded sample of
what it reported, for a person to mark true or false.

Input: JSON lines, one answer each, recorded from the new chain or any run that kept what the model read:
    {"id": "...", "locale": "zh", "answer": "...", "tools": ["<tool content>", ...], "cards": ["<card text>", ...],
     "said": ["<traveler message>", ...]}
Only "answer" is required. Nothing is sent anywhere; no model is called.

    python -B eval/lio_fact_evidence_report.py answers.jsonl [--sample 30] [--seed 2736] [--kinds time,money,...]

It also reads an E-2 run as it is (#2651): results.jsonl, whose rows name the chat requests of each turn in
`model_inputs`, and the folder those request files sit under. The evidence of a turn is then what its requests carried:
tool messages as lookups, system messages as the fact cards (the whole system text, so the rate is if anything low), user
messages as what the traveler said.

    python -B eval/lio_fact_evidence_report.py --e2 <run>/hk-live/results.jsonl --inputs <runs root>
"""
import argparse
import json
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))

from cj_api.lio_fact_evidence import VOLATILE, index, unsupported  # noqa: E402


def report(rows, *, sample=30, seed=2736, kinds=VOLATILE):
    fired, by_kind, by_locale, misses = 0, Counter(), Counter(), []
    totals = Counter()
    for row in rows:
        locale = row.get('locale', '?')
        totals[locale] += 1
        evidence = index([*row.get('tools', ()), *row.get('cards', ()), *row.get('said', ())])
        found = unsupported(row['answer'], evidence, kinds=kinds)
        if found:
            fired += 1
            by_locale[locale] += 1
        for miss in found:
            by_kind[miss.kind] += 1
            misses.append(dict(id=row.get('id'), locale=locale, kind=miss.kind, value=miss.written, sentence=miss.sentence))
    picked = random.Random(seed).sample(misses, min(sample, len(misses)))
    answers = sum(totals.values())
    return dict(answers=answers, fired=fired, trigger_rate=round(fired / answers, 4) if answers else None,
                by_locale={locale: dict(answers=totals[locale], fired=by_locale[locale]) for locale in sorted(totals)},
                misses=sum(by_kind.values()), by_kind=dict(sorted(by_kind.items())), seed=seed,
                sample=[dict(entry, true_positive=None) for entry in picked])


def _request_files(root, group, names, runs):
    """name -> path of each request file under this switch group, and the names not found. The run folder's s1..s6 are
    runner slots, not the dialogue's session, so they do not narrow the search. A row seeded from an earlier run keeps
    its request files there, so that run is preferred; two candidates are an error, never a guess (#2864 review 7)."""
    found, missing = {}, []
    for name in names:
        base = Path(name).name
        paths = [path for path in sorted(Path(root).glob(f'**/model-inputs/{base}')) if group in path.parts]
        preferred = [path for path in paths if runs.intersection(path.parts)] or paths
        if len(preferred) > 1:
            raise ValueError(f'{base}: {len(preferred)} request files for group {group}')
        if preferred:
            found[name] = preferred[0]
        else:
            missing.append(name)
    return found, missing


def e2_rows(results, root, skipped=None):
    """The rows of an E-2 results.jsonl, joined to their request files, in this report's input shape. `skipped`, a
    Counter when given, counts the rows left out: program answers, and rows whose request files were not found."""
    results = Path(results)
    group = results.parent.name
    skipped = Counter() if skipped is None else skipped
    rows = []
    with results.open(encoding='utf-8') as source:
        for line in source:
            row = json.loads(line) if line.strip() else None
            if not row or not row.get('answer'):
                continue
            tools, cards, said = [], [], [row.get('user') or '']
            if not row.get('model_inputs'):
                # No model request: a program answer (the old chain's reviewed entry rules, a fixed line). The check
                # only ever reads model answers, so these are left out of the rate.
                skipped['program_answer'] += 1
                continue
            runs = {results.parent.parent.name, str(row.get('seeded_from') or '').split('@')[0]} - {''}
            requests, missing = _request_files(root, group, row['model_inputs'], runs)
            if missing:
                skipped['request_files_missing'] += 1
                continue
            for path in requests.values():
                for message in json.loads(path.read_text(encoding='utf-8')).get('messages', ()):
                    content = message.get('content')
                    if not isinstance(content, str):
                        continue
                    {'tool': tools, 'system': cards, 'user': said}.get(message.get('role'), []).append(content)
            text = row['answer']
            locale = 'zh' if sum('\u4e00' <= char <= '\u9fff' for char in text) * 4 > len(text) else 'en'
            rows.append(dict(id=f"{row.get('dialogue')}/{row.get('rep')}/{row.get('session')}/{row.get('turn')}",
                             locale=locale, answer=text, tools=tools, cards=cards, said=said, looked_up=bool(tools)))
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('path', nargs='?')
    parser.add_argument('--e2', help='an E-2 results.jsonl, read with --inputs')
    parser.add_argument('--inputs', help='the folder the model-inputs request files sit under')
    parser.add_argument('--sample', type=int, default=30)
    parser.add_argument('--seed', type=int, default=2736)
    parser.add_argument('--kinds', default=','.join(VOLATILE))
    args = parser.parse_args(argv)
    skipped = Counter()
    if args.e2:
        rows = e2_rows(args.e2, args.inputs or Path(args.e2).parent, skipped)
    else:
        with open(args.path, encoding='utf-8') as source:
            rows = [json.loads(line) for line in source if line.strip()]
    result = report(rows, sample=args.sample, seed=args.seed, kinds=tuple(args.kinds.split(',')))
    if args.e2:
        result['skipped'] = dict(sorted(skipped.items()))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
