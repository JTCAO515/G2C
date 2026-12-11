"""Write lab/data/harness-snapshot.json: the map of Lio's harness the harness analysis works from.

Run from the repository root after lio_prompt.py or the Lio modules listed below change:

    python3 -B lab/scripts/sync_harness.py

Two parts:
- prompt_blocks: every named block of backend/message/cj_message/lio_prompt.py in render order, with
  whether it is in the prompt the lab plays (repo-snapshot.json, flat layout, detailed) and whether it is a
  safety invariant. A proposal that names a block can be tried in the lab by swapping that block's text.
- components: the other parts of the harness (task understanding, intake, tools, follow-ups, safety lines,
  memory, rich cards, provider), each with its files, checked to exist at this commit. The lab only plays
  the answer prompt; proposals about these parts go to JT and Claude as text.
"""
import importlib.util
import json
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / 'lab' / 'data' / 'harness-snapshot.json'
PROMPT = ROOT / 'backend' / 'message' / 'cj_message' / 'lio_prompt.py'

# Render order of lio_prompt.render(); dict blocks are keyed by locale or layout.
ORDER = ('ROLE', 'TOOLS', 'ANSWER', 'FACTS', 'ENTRY', 'TRANSIT', 'SAVING', 'LANGUAGE', 'NAMES', 'OPENING',
         'FORMAT', 'LENGTH', 'BRIEF', 'EMERGENCY', 'CLOSING', 'INTERNAL', 'SOURCES', 'TRAVELER',
         'TRAVELER_UNKNOWN', 'SCENE', 'NO_DESTINATION')
INVARIANTS = ('FACTS', 'ENTRY', 'SAVING', 'EMERGENCY', 'INTERNAL')
WHEN = {
    'TOOLS': 'only when the answer may call tools',
    'TRANSIT': 'only for visa-free transit questions',
    'BRIEF': 'instead of LENGTH when the answer is not detailed',
    'SOURCES': 'only when the traveler asks where the information comes from',
    'TRAVELER_UNKNOWN': 'only when the traveler asks who they are and no memory is saved',
    'NO_DESTINATION': 'only when no destination is confirmed',
}

COMPONENTS = [
    dict(id='answer_prompt', name='回答提示词', what='The single system prompt of every Lio answer, built from the named blocks above.',
         files=['backend/message/cj_message/lio_prompt.py', 'backend/message/cj_message/lio_context.py'], in_lab=True),
    dict(id='answer_context', name='回答上下文', what='What the answer model sees besides the prompt: earlier Lio replies (dialogue history), saved-trip scene, profile cards, fact blocks, entry rules.',
         files=['backend/cj_api/lio_dialogue_history.py', 'backend/cj_api/lio_assistant_context.py', 'backend/cj_api/lio_scene.py', 'backend/cj_api/lio_profile_cards.py',
                'backend/cj_api/lio_fact_blocks.py', 'backend/cj_api/lio_entry_rules.py'], in_lab=False),
    dict(id='tasks', name='任务理解', what='An extra flash call that lists the tasks in the latest message, the scene pack and the missing facts; code picks at most one question and adds guidance to the answer prompt (CJ_LIO_TASKS).',
         files=['backend/cj_api/lio_tasks.py', 'backend/message/cj_message/lio_tasks_schema.py'], in_lab=False),
    dict(id='intake', name='规划意图解析', what='The planning intake call that extracts destination, dates, party, pace and fixed items into strict schemas (flow, flat, national and sourced variants).',
         files=['backend/cj_api/local_lio_planning.py', 'backend/cj_api/lio_flow_intake.py', 'backend/cj_api/lio_flat_intake.py',
                'backend/agent/cj_agent/lio_intake_flow_schema.py'], in_lab=False),
    dict(id='itinerary', name='行程生成流水线', what='Code-owned skeleton, POI search, routes and solver, with the model writing bounded wording over generated stops.',
         files=['backend/cj_api/local_lio_pipeline.py', 'backend/cj_api/lio_pipeline_skeleton.py', 'backend/cj_api/lio_pipeline_wording.py',
                'backend/cj_api/local_lio_pipeline_places.py'], in_lab=False),
    dict(id='tools', name='工具调用', what='Tools the answer model may call (places, routes, weather) and the provider loop that runs them.',
         files=['backend/cj_api/lio_poi2_tool.py', 'backend/cj_api/lio_route_tool.py', 'backend/cj_api/lio_weather.py',
                'backend/agent/cj_agent/provider.py'], in_lab=False),
    dict(id='structure', name='回答结构与追问', what='Layout of the answer on the phone (flat / one-screen), fixed action buttons, tap-to-ask chips, tool cards and entity links.',
         files=['backend/cj_api/lio_answer_layout.py', 'backend/message/cj_message/lio_followups.py', 'backend/message/cj_message/lio_chip_table.py',
                'backend/message/cj_message/lio_cards.py', 'backend/message/cj_message/lio_entities.py'], in_lab=False),
    dict(id='safety', name='安全必含句', what='After the answer, code appends fixed lines for emergencies, lost documents, doctors and diets when the answer misses them (CJ_LIO_SAFETY_LINES).',
         files=['backend/message/cj_message/lio_safety.py'], in_lab=False),
    dict(id='memory', name='记忆', what='Preference extraction gate, consent prompt and remembered preferences in planning replies.',
         files=['backend/cj_api/local_lio_memory.py', 'backend/cj_api/lio_memory_preferences.py', 'backend/cj_api/lio_memory_prompt.py',
                'backend/cj_api/lio_memory_consent.py', 'backend/message/cj_message/lio_plan_memory.py'], in_lab=False),
    dict(id='model', name='模型与调用', what='The production model (DashScope qwen flash, no thinking), its provider wrapper, timeouts and worker concurrency. Model routing would live here.',
         files=['backend/agent/cj_agent/provider.py', 'backend/agent/cj_agent/worker.py', 'backend/cj_api/runtime_model.py'], in_lab=True),
]


def load_prompt_module():
    spec = importlib.util.spec_from_file_location('lio_prompt_harness', PROMPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    prompt = load_prompt_module()
    played = json.loads((ROOT / 'lab' / 'data' / 'repo-snapshot.json').read_text(encoding='utf-8'))['prompts']
    blocks = []
    for name in ORDER:
        value = getattr(prompt, name)
        variants = value if isinstance(value, dict) else {'all': value}
        for key, text in variants.items():
            blocks.append(dict(
                name=name if key == 'all' else f'{name}.{key}', text=text, invariant=name in INVARIANTS,
                when=WHEN.get(name, 'always'),
                in_lab_zh=text in played['zh_flat'], in_lab_en=text in played['en_flat'],
            ))
    for component in COMPONENTS:
        missing = [f for f in component['files'] if not (ROOT / f).exists()]
        if missing:
            raise SystemExit(f'{component["id"]}: missing {missing}; update COMPONENTS')
    # The prompt the lab plays comes from repo-snapshot.json; its commit is the baseline every report names.
    # Refuse to write a map whose blocks do not add up to that prompt (run sync_repo.py first).
    snapshot = json.loads((ROOT / 'lab' / 'data' / 'repo-snapshot.json').read_text(encoding='utf-8'))
    if prompt.render('zh', layout='flat', detailed=True) != played['zh_flat'] or \
            prompt.render('en', layout='flat', detailed=True) != played['en_flat']:
        raise SystemExit('lio_prompt.py differs from repo-snapshot.json; run lab/scripts/sync_repo.py first')
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True,
                          check=True).stdout.strip()
    OUT.write_text(json.dumps(dict(source_commit=snapshot['source_commit'], map_commit=head,
                                   prompt_file=str(PROMPT.relative_to(ROOT)), prompt_blocks=blocks,
                                   components=COMPONENTS),
                              ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(f'{OUT.relative_to(ROOT)}: {len(blocks)} blocks, {len(COMPONENTS)} components; '
          f'prompt baseline {snapshot["source_commit"][:8]}, files checked at {head[:8]}')


if __name__ == '__main__':
    main()
