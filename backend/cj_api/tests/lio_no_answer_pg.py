"""#3317: two failures that used to end a turn with no answer, through the real worker and database. Only the
supplier's wire and the official page read are canned; the usage journal, the Meter and the RUN events are real.

- The planning intake's output is cut off at its token cap (finish_reason=length): the answer model replies, the intake
  attempt stays unknown in the journal and is not asked again. Any other unfinished intake still ends the RUN unknown.
- The official immigration page cannot be read (DNS, timeout, bad status): the answer model replies without it, is told
  it could not check the page, and no link to the page is published. A transit question gets the existing fixed reply.
  A lost authority during the read still ends the RUN unknown.
"""
from datetime import datetime, timezone
import json
import logging
import os
from unittest.mock import patch
from zoneinfo import ZoneInfo

import lio_projection_pg as projection
import lio_dispatch_concurrency_pg
import dev_auth
from cj_agent.provider import _M4_REQUEST_SENT, DashScopeConfig, M4_BASE, M4_MODEL, MeteredDashScopeProvider
from cj_api.lio_intake_skip import consult_flow
from cj_api.local_app import ISSUER, load_confirmation_signer, scope_for
from cj_api.local_worker_context import checker_for
from cj_api.real_services import _UNREAD_PAGE_RULE, _lio_transit_answer, RealServices, RealTools
from cj_fact.live_source import NOTICE_URL
from cj_fact.policy import FactFailure
from cj_message.lio_context import LioCitation
from cj_usage.authorization_budget import AuthorizationBudget
from runtime_adapter.contract import encode
import run_worker

QUESTION = 'We like quiet neighbourhoods. What should we keep in mind before we fly to China?'
TRANSIT = 'Can I use the 240-hour visa-free transit in China?'
ANSWER = 'Start in one city and leave time for its neighbourhoods and museums.'
TODAY = datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat()
LOOKUP = [dict(index=0, id='local-fact', type='function', function=dict(
    name='fact', arguments=json.dumps(dict(start_date=TODAY, end_date=TODAY))))]


class Unfinished:
    def __init__(self, reason):
        self.reason = reason


INTAKE = json.dumps(consult_flow(0))
CUT_OFF, FILTERED = Unfinished('length'), Unfinished('content_filter')
SUBJECT = 'm4-synthetic-no-answer-'
# tag, question, canned model turns, what the official page read raises, expected
CASES = (
    ('cut-off', QUESTION, [CUT_OFF, ANSWER], None, 'answered'),
    ('filtered', QUESTION, [FILTERED], None, 'unknown'),
    ('dns', QUESTION, [INTAKE, LOOKUP, ANSWER], FactFailure('non_public_dns_answer'), 'answered'),
    ('timeout', QUESTION, [INTAKE, LOOKUP, ANSWER], TimeoutError(), 'answered'),
    ('status', QUESTION, [INTAKE, LOOKUP, ANSWER], FactFailure('public_page_status_unavailable'), 'answered'),
    ('transit', TRANSIT, [INTAKE, LOOKUP], FactFailure('non_public_dns_answer'), 'fixed'),
    ('authority', QUESTION, [INTAKE, LOOKUP], FactFailure('original_page_authority_invalid'), 'unknown'),
)


class Lines(logging.Handler):
    def __init__(self):
        super().__init__(logging.INFO)
        self.lines = []

    def emit(self, record):
        message = record.getMessage()
        if message.startswith('LIO_INTAKE_TRUNCATED'):
            self.lines.append(message)


def check_unread_page_is_not_cited(tag, message, effects, packets, expected):
    """The published turn cites nothing from the page that was not read: no source, no link. A model that answers is
    handed no excerpt and no address to quote, and is told not to say or imply that it checked the page."""
    source_effect = LioCitation('', '', None, None).effect().split('{', 1)[0]
    assert not any(value.startswith(source_effect) for value in effects), (tag, 'a source was published')
    published = json.dumps([message, effects], ensure_ascii=False)
    for claim in ('nia.gov.cn', 'National Immigration Administration"', '国家移民管理局"'):
        assert claim not in published, (tag, claim)
    if expected != 'answered':
        return
    final = packets[-1]['messages']
    handed, = [m['content'] for m in final if m['role'] == 'tool']
    result, = json.loads(handed)['results']
    assert result['result'].get('excerpts') == [], (tag, handed)
    assert 'nia.gov.cn' not in handed and 'http' not in handed, (tag, handed)
    system = final[0]['content']
    assert 'could not be opened this time' in system and 'Do not say or imply that you checked it.' in system, tag


@patch('asyncio.open_connection', new=lio_dispatch_concurrency_pg.reject_unmocked_connection)
def check_no_answer(api, _headers, database, auth, _subject, _scope, memory, root):
    signer = load_confirmation_signer(auth)
    audit = Lines()
    logger = logging.getLogger('cj_usage.audit')
    logger.addHandler(audit)
    logger.setLevel(logging.INFO)
    for tag, text, turns, failure, expected in CASES:
        subject = SUBJECT + tag
        subjects, scope = frozenset({subject}), scope_for(ISSUER, subject)
        headers = {'Authorization': 'Bearer ' + dev_auth.token(auth, subject, 300), 'Content-Type': 'application/octet-stream'}
        budget = AuthorizationBudget(root / tag, clock=lambda: datetime(2026, 11, 18, tzinfo=timezone.utc))
        model = MeteredDashScopeProvider(
            DashScopeConfig(M4_BASE, M4_MODEL, 'local-no-answer-fixture-only', max_output_tokens=1536), budget)
        services = RealServices(model, 'local-no-answer-fixture-only', subjects, demo_subjects=subjects, national_subjects=subjects)
        tools = RealTools(services, buffered_streaming_subjects=subjects)
        worker = run_worker._worker_for_scope(database, model, auth, scope, checker_for(auth),
            memory_configuration=memory, tools_configuration=tools, draft_profile='needs-structured.1',
            assembly_planning=True, demo_planning=True, national_planning=True,
            lio_confirmation=signer, lio_memory_enabled=False)
        mid = 'no-answer-' + tag
        received = api.post('/v2/lio/messages', headers=headers, content=encode(dict(
            version='LIO-message.2', message_id=mid, text=text, locale='en', new_conversation=True)))
        assert received.status_code == 200
        cid = received.json()['conversation_id']
        packets, pending, reads = [], list(turns), []

        async def wire(config, raw, guard, observation, *, send_under_fence=None):
            await lio_dispatch_concurrency_pg.confirm_model_write(guard, send_under_fence)
            packets.append(json.loads(raw))
            turn = pending.pop(0)
            yield _M4_REQUEST_SENT
            observation['http_status'] = 200
            if isinstance(turn, Unfinished):
                delta, finish = {'content': '{"unknown_fields": ["start_date", "start_date"'}, turn.reason
            elif isinstance(turn, str):
                delta, finish = {'content': turn}, 'stop'
            else:
                delta, finish = {'tool_calls': turn}, 'tool_calls'
            value = dict(id=mid + '-' + str(len(packets)), model=M4_MODEL,
                         choices=[dict(index=0, delta=delta, finish_reason=finish)],
                         usage=dict(prompt_tokens=100, completion_tokens=20, total_tokens=120))
            yield ('data: ' + json.dumps(value, ensure_ascii=False) + '\n\ndata: [DONE]\n\n').encode('utf-8')

        async def page(*, guard, send_under_fence=None):
            reads.append(tag)
            raise failure

        audit.lines.clear()
        with patch('cj_agent.provider._m4_wire', wire), patch('cj_api.real_services.public_page', page):
            outcome, = worker.process()
        assert pending == [], (tag, 'canned turns left', len(pending))
        assert len(packets) == len(turns), (tag, len(packets))
        assert 'response_format' in packets[0], (tag, 'the first call is the intake')
        assert reads == ([] if failure is None else [tag]), (tag, reads)
        rows = [(row['kind'], row['state']) for row in budget.inspect()]
        message, = api.get('/v2/lio/timeline', headers=headers, params={'conversation_id': cid}).json()['messages']
        if expected == 'unknown':
            assert outcome.status == 'unknown', (tag, outcome.status)
            assert message['status'] == 'failed' and not message['answer'], (tag, message['status'])
            assert not audit.lines, (tag, audit.lines)
            continue
        assert outcome.status == 'completed' and outcome.proposal_id is None, (tag, outcome.status)
        assert message['status'] == 'completed' and message['trip'] is None, (tag, message['status'])
        if expected == 'fixed':
            assert message['answer'] == _lio_transit_answer(False, False), (tag, message['answer'])
        else:
            assert message['answer'] == ANSWER, (tag, message['answer'])
        binding = worker._binding(worker.messages.query(mid).receipt)
        with database.connect(scope) as db:
            effects = [row[0] for row in db.execute(
                "SELECT value FROM cj_run_event WHERE scope=%s AND run_id=%s AND kind='effect_committed'",
                (scope, binding.run_id)).fetchall()]
        assert not any(NOTICE_URL in value for value in effects), (tag, 'a link to the unread page was published')
        assert NOTICE_URL not in json.dumps(message), tag
        if tag == 'cut-off':
            assert rows == [('model', 'INTENT'), ('model', 'RECEIVED')], (tag, rows)
            assert audit.lines == [f'LIO_INTAKE_TRUNCATED run_id={binding.run_id}'], (tag, audit.lines)
            continue
        check_unread_page_is_not_cited(tag, message, effects, packets, expected)
        assert not audit.lines, (tag, audit.lines)
        assert [row for row in rows if row[0] == 'fact'] == [('fact', 'INTENT')], (tag, rows)
        if expected == 'answered':
            final = packets[-1]
            assert final['tool_choice'] == 'none', (tag, final.get('tool_choice'))
            assert _UNREAD_PAGE_RULE in final['messages'][0]['content'], tag
    logger.removeHandler(audit)
    print('PASS a cut-off intake and an unreadable official page still get an answer through the real worker; a '
          'filtered intake and a lost page authority still end the RUN unknown; no link to the unread page', flush=True)


def main():
    harness = projection.harness
    with patch.object(lio_dispatch_concurrency_pg, 'check_dispatch', check_no_answer), \
         patch.object(harness, 'exercise', lambda auth, config: projection.exercise(
             auth.parent / 'lio-no-answer', config, dispatch_check=True,
             extra_subjects=[SUBJECT + case[0] for case in CASES])):
        harness.main()


if __name__ == '__main__':
    main()
