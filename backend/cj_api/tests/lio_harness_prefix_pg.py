"""#2653: compare the seven sections at the provider boundary across one signed chat.

Run: CJ_ENV=local uv run --locked python -B backend/cj_api/tests/lio_harness_prefix_pg.py
The traveler and trip readers supply synthetic snapshots. History goes through the local API,
worker and private PG. Capture the provider's serialized requests, including its fixed suffix,
before returning canned answers. This does not measure cache hits or answer quality.
"""
from datetime import datetime, timezone
import json
import os
import re
from unittest.mock import patch

import lio_projection_pg as projection
import lio_dispatch_concurrency_pg as dispatch
import dev_auth
import run_worker
from cj_agent.provider import _M4_REQUEST_SENT, DashScopeConfig, M4_BASE, M4_MODEL, MeteredDashScopeProvider
from cj_api.lio_harness.data import FileEntry, TripFile
from cj_api.lio_harness.prompt import SYSTEM_PROMPT
from cj_api.lio_harness.switch import SUBJECTS, SWITCH
from cj_api.lio_harness.tools import TOOLS
from cj_api.lio_harness_host import memory_masker
from cj_api.lio_state import HarnessState
from cj_api.local_app import ISSUER, load_confirmation_signer, scope_for
from cj_api.local_worker_context import checker_for
from cj_api.real_services import RealServices, RealTools
from cj_strict_json import compact
from cj_usage.authorization_budget import AuthorizationBudget
from runtime_adapter.contract import encode

SUBJECT = 'm4-synthetic-harness-prefix'
TURNS = (
    ('First time in China, any tips?', 'Leave time for a walk in each neighbourhood.'),
    ('How do I pay for things in China?', 'Set up a payment app before you land.'),
    ('And the second day?', 'Spend the second day in one district.'),
)


@patch('asyncio.open_connection', new=dispatch.reject_unmocked_connection)
def check_prefix(api, _headers, database, auth, _subject, _scope, memory, root):
    scope = scope_for(ISSUER, SUBJECT)
    headers = {'Authorization': 'Bearer ' + dev_auth.token(auth, SUBJECT, 300), 'Content-Type': 'application/octet-stream'}
    subjects = frozenset({SUBJECT})
    budget = AuthorizationBudget(root / 'prefix', clock=lambda: datetime(2026, 11, 18, tzinfo=timezone.utc))
    provider = MeteredDashScopeProvider(
        DashScopeConfig(M4_BASE, M4_MODEL, 'local-harness-fixture-only', max_output_tokens=1536), budget)
    services = RealServices(provider, 'local-harness-fixture-only', subjects, demo_subjects=subjects, national_subjects=subjects)
    tools = RealTools(services, buffered_streaming_subjects=subjects)
    updates, starts = [], set()
    entry = (FileEntry('pace', 'slow mornings'), datetime(2020, 1, 1, tzinfo=timezone.utc))

    def trip_snapshot(owner, as_of):
        assert owner == scope
        starts.add(as_of)
        return TripFile(saved=('Day 1: Bund',), preview=('Day 2: museum',))

    state = HarnessState(database, masker=memory_masker,
                         traveler_reader=lambda owner: [entry] if owner == scope else [],
                         trip_snapshot=trip_snapshot,
                         trip_changes=lambda owner, since, locale: tuple(updates))
    with patch('cj_api.lio_harness_host.shared_state', return_value=state):
        worker = run_worker._worker_for_scope(
            database, provider, auth, scope, checker_for(auth), memory_configuration=memory, tools_configuration=tools,
            draft_profile='needs-structured.1', assembly_planning=True, demo_planning=True, national_planning=True,
            lio_confirmation=load_confirmation_signer(auth), lio_memory_enabled=False)

    packets = []

    async def wire(config, raw, guard, observation, *, send_under_fence=None):
        await dispatch.confirm_model_write(guard, send_under_fence)
        packets.append(json.loads(raw))
        yield _M4_REQUEST_SENT
        observation['http_status'] = 200
        value = dict(id=mid, model=M4_MODEL, choices=[dict(index=0, delta=dict(content=answer), finish_reason='stop')],
                     usage=dict(prompt_tokens=100, completion_tokens=20, total_tokens=120))
        yield b'data: ' + encode(value) + b'\n\ndata: [DONE]\n\n'

    history = []
    target = dict(new_conversation=True)
    with patch.dict(os.environ, {SWITCH: '1', SUBJECTS: json.dumps([SUBJECT])}), patch('cj_agent.provider._m4_wire', wire):
        for index, (question, answer) in enumerate(TURNS):
            mid = f'prefix-{index}'
            received = api.post('/v2/lio/messages', headers=headers, content=encode(dict(
                version='LIO-message.2', message_id=mid, text=question, locale='en', **target)))
            assert received.status_code == 200
            if index == 0:
                target = dict(conversation_id=received.json()['conversation_id'])
            assert received.json()['conversation_id'] == target['conversation_id']
            outcome, = worker.process()
            assert (outcome.message_id, outcome.status, len(packets)) == (mid, 'completed', index + 1)
            packet = packets[-1]
            system, file, *prior, current, tail = packet['messages']
            assert system['role'] == 'system' and system['content'].startswith(SYSTEM_PROMPT)
            assert packet['tools'] == list(TOOLS)
            assert file['role'] == 'user'
            text = file['content']
            assert 'pace: slow mornings' in text
            # v3.0 Wave 2 host default (`trip_in_dynamic_tail=True`): mutable TripFile moves to Zone 4
            # so Zone 2 stays byte-stable across trip edits while Zone 4 carries the authoritative snapshot.
            assert 'Saved trip:' not in text and 'Preview, not saved:' not in text
            assert prior == history and current == dict(role='user', content=question)
            assert tail['role'] == 'user' and tail['content'].startswith('[This turn — ')
            dynamic, task = tail['content'].split('\n\nTask note\n')
            assert 'Today in China:' in dynamic and task.startswith('Answer now:')
            assert 'Current trip snapshot (authoritative for this turn):' in dynamic
            saved = dynamic.index('Saved trip:\n- Day 1: Bund')
            assert saved < dynamic.index('Preview, not saved:\n- Day 2: museum')
            assert ('Day 2: park' in dynamic) == bool(index)
            assert 'Day 2: park' not in text
            history.extend((current, dict(role='assistant', content=answer)))
            if index == 0:
                updates.append('Day 2: park')

    assert len(starts) == 1
    # Keep field order as received, including the order of tools and their properties.
    prefixes = {compact([p['messages'][0], p['tools'], p['messages'][1]]) for p in packets}
    assert len(prefixes) == 1
    # Same count as test_lio_harness.SystemPrompt. The provider adds text after assembly.
    words = re.compile(r"[A-Za-z’'-]+")
    print(f'PASS #2653: {len(packets)} turns, one prefix, system words: {len(words.findall(SYSTEM_PROMPT))}, '
          f'including provider suffix: {len(words.findall(packets[0]["messages"][0]["content"]))}')


if __name__ == '__main__':
    with patch.object(dispatch, 'check_dispatch', check_prefix), patch.object(
            projection.harness, 'exercise', lambda auth, config: projection.exercise(
                auth.parent / 'lio-prefix', config, dispatch_check=True, extra_subjects=[SUBJECT])):
        projection.harness.main()
