"""#2689: signed turns on private PG, with a canned supplier wire.

CJ_ENV=local TMPDIR=/tmp uv run --locked python -B backend/cj_api/tests/lio_harness_packs_pg.py
"""
from dataclasses import replace
from datetime import date, datetime, timezone
import json
import os
from unittest.mock import patch

import lio_projection_pg as projection
import lio_dispatch_concurrency_pg as dispatch
import dev_auth
import run_worker
from cj_agent.provider import _M4_REQUEST_SENT, DashScopeConfig, M4_BASE, M4_MODEL, MeteredDashScopeProvider
from cj_api.lio_harness import intents, packs
from cj_api.lio_harness.switch import SUBJECTS, SWITCH
from cj_api.local_app import ISSUER, load_confirmation_signer, scope_for
from cj_api.local_worker_context import checker_for
from cj_api.real_services import RealServices, RealTools
from cj_usage.authorization_budget import AuthorizationBudget
from runtime_adapter.contract import encode
from test_lio_harness_packs import ENTRY, GUIDE, QUESTIONS

ACCOUNTS = [f'm4-synthetic-pack-{i}' for i in range(2 * len(QUESTIONS) + 1)]
PAIR_DAY = date(2026, 12, 9)


@patch('asyncio.open_connection', new=dispatch.reject_unmocked_connection)
def check_packs(api, _headers, database, auth, _subject, _scope, memory, root):
    accounts = iter(ACCOUNTS)

    def packet(question, row, *, question_day=None):
        # One fresh synthetic account per arm, so neither request sees an earlier answer.
        subject = next(accounts)
        admitted = frozenset({subject})
        # Same synthetic journal clock as lio_harness_pg. No supplier connection or live budget.
        budget = AuthorizationBudget(root / subject, clock=lambda: datetime(2026, 11, 18, tzinfo=timezone.utc))
        model = MeteredDashScopeProvider(DashScopeConfig(M4_BASE, M4_MODEL, 'local-fixture-only'), budget)
        services = RealServices(model, 'local-fixture-only', admitted, demo_subjects=admitted, national_subjects=admitted)
        worker = run_worker._worker_for_scope(
            database, model, auth, scope_for(ISSUER, subject), checker_for(auth), memory_configuration=memory,
            tools_configuration=RealTools(services, buffered_streaming_subjects=admitted),
            draft_profile='needs-structured.1', assembly_planning=True, demo_planning=True, national_planning=True,
            lio_confirmation=load_confirmation_signer(auth), lio_memory_enabled=False)
        headers = {'Authorization': 'Bearer ' + dev_auth.token(auth, subject, 300), 'Content-Type': 'application/octet-stream'}
        posted = api.post('/v2/lio/messages', headers=headers, content=encode(dict(
            version='LIO-message.2', message_id='pack-check', text=question, locale='en', new_conversation=True)))
        assert posted.status_code == 200
        if question_day is not None:
            # Non-Demo receipts are undated. Keep the bound original read, pinning only the pair's Beijing day.
            read_original = worker.lio_original
            worker.lio_original = lambda binding: replace(read_original(binding), question_day=question_day)
        packets = []

        async def wire(config, raw, guard, observation, *, send_under_fence=None):
            await dispatch.confirm_model_write(guard, send_under_fence)
            packets.append(json.loads(raw))
            yield _M4_REQUEST_SENT
            observation['http_status'] = 200
            value = dict(id='pack-check', model=M4_MODEL,
                         choices=[dict(index=0, delta={'content': 'Could you check with the embassy?'}, finish_reason='stop')],
                         usage=dict(prompt_tokens=100, completion_tokens=20, total_tokens=120))
            yield ('data: ' + json.dumps(value) + '\n\ndata: [DONE]\n\n').encode()

        with patch.dict(os.environ, {SWITCH: '1', SUBJECTS: json.dumps([subject])}), \
                patch.dict(intents.BY_KEY, {row.key: row}), patch('cj_agent.provider._m4_wire', wire):
            outcome, = worker.process()
        assert outcome.status == 'completed', outcome.status
        assert [(r['kind'], r['state']) for r in budget.inspect()] == [('model', 'RECEIVED')]
        sent, = packets
        assert sent['messages'][-2]['content'] == question
        assert '[entry-rules] ' in sent['messages'][-1]['content']
        return sent

    for case, question in QUESTIONS.items():
        on = packet(question, ENTRY, question_day=PAIR_DAY)
        off = packet(question, replace(ENTRY, pack=None), question_day=PAIR_DAY)
        tail = on['messages'][-1]
        assert f'Today in China: {PAIR_DAY.isoformat()}.' in tail['content']
        block = GUIDE.text() + '\n\n'
        assert tail['content'].count(block) == 1 and 'Task guide:' not in off['messages'][-1]['content']
        size = len(tail['content'])
        tail['content'] = tail['content'].replace(block, '')
        assert on == off, case
        print(f'PASS {case}: last message {size} vs {len(tail["content"])} chars, only the guide differs')

    extra = {key: replace(GUIDE, key=key) for key in ('aux-a', 'aux-b')}
    with patch.dict(packs.PACKS, extra):
        row = replace(ENTRY, aux_packs=tuple(extra))
        intents.validate((row, intents.GENERAL))
        sent = packet(QUESTIONS['missing-country'], row)
        tail = sent['messages'][-1]['content']
        assert tail.count('Task guide: ') == 3 and packs.pack_text((GUIDE.key, *extra)) in tail
        print('PASS one primary and two synthetic auxiliaries in order')


if __name__ == '__main__':
    with patch.object(dispatch, 'check_dispatch', check_packs), patch.object(
            projection.harness, 'exercise', lambda auth, config: projection.exercise(
                auth.parent / 'pack-check', config, dispatch_check=True, extra_subjects=ACCOUNTS)):
        projection.harness.main()
