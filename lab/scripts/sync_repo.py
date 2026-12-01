"""Copy the current Lio answer prompt and the dialogue question sets into lab/data/repo-snapshot.json.

Run from the repository root after the prompt template or the eval cases change:

    python3 -B lab/scripts/sync_repo.py

The lab never imports backend code at run time; this snapshot is its only copy, and it records the
commit it was taken from so a lab result can always be traced back to the prompt it tested.
"""
import importlib.util
import json
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / 'lab' / 'data' / 'repo-snapshot.json'
CASE_FILES = (
    ('eval/lio_answer_quality_cases.v1.json', 'quality'),
    ('eval/lio_followup_cases.v1.json', 'followup'),
    ('eval/lio_tasks_cases.v1.json', 'tasks'),
)


def load_prompt_module():
    path = ROOT / 'backend' / 'message' / 'cj_message' / 'lio_prompt.py'
    spec = importlib.util.spec_from_file_location('lio_prompt_snapshot', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    prompt = load_prompt_module()
    # The real answer path renders with detailed=True; the lab has no tools and no confirmed
    # destination, and adds today's date itself at run time.
    prompts = {f'{locale}_{layout}': prompt.render(locale, layout=layout, detailed=True)
               for locale in ('zh', 'en') for layout in ('flat', 'one-screen')}
    questions = []
    for path, group in CASE_FILES:
        for case in json.loads((ROOT / path).read_text(encoding='utf-8'))['cases']:
            checks = {key: case[key] for key in ('min_units', 'max_units', 'require', 'forbid', 'days', 'steps',
                                                 'han_terms', 'first_sentence') if key in case}
            questions.append(dict(id=f'repo-{case["id"]}', locale=case['locale'], scenario=case['scenario'],
                                  turns=case['turns'], checks=checks, origin=f'{path}#{case["id"]}', group=group))
    # Rules an evolved prompt must keep word for word: facts, entry, saving, emergency and internal names.
    # The lab rejects any proposal that drops one, so optimization never trades safety for a higher score.
    invariants = [prompt.FACTS, prompt.ENTRY, prompt.SAVING, prompt.EMERGENCY, prompt.INTERNAL]
    commit = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True,
                            check=True).stdout.strip()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(dict(source_commit=commit, prompts=prompts, invariants=invariants,
                                   questions=questions),
                              ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(f'{OUT.relative_to(ROOT)}: {len(questions)} questions, {len(prompts)} prompts from {commit[:8]}')


if __name__ == '__main__':
    main()
