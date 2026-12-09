"""F-4 (#2736): how often the fact-source comparison would fire on a set of recorded answers, and a seeded sample of
what it reported, for a person to mark true or false.

Input: JSON lines, one answer each, recorded from the new chain or any run that kept what the model read:
    {"id": "...", "locale": "zh", "answer": "...", "tools": ["<tool content>", ...], "cards": ["<card text>", ...],
     "said": ["<traveler message>", ...]}
Only "answer" is required. Nothing is sent anywhere; no model is called.

    python -B eval/lio_fact_evidence_report.py answers.jsonl [--sample 30] [--seed 2736] [--kinds time,money,...]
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('path')
    parser.add_argument('--sample', type=int, default=30)
    parser.add_argument('--seed', type=int, default=2736)
    parser.add_argument('--kinds', default=','.join(VOLATILE))
    args = parser.parse_args(argv)
    with open(args.path, encoding='utf-8') as source:
        rows = [json.loads(line) for line in source if line.strip()]
    print(json.dumps(report(rows, sample=args.sample, seed=args.seed, kinds=tuple(args.kinds.split(','))),
                     ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
