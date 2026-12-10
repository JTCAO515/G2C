"""The new Lio chain through the real worker and database (#2687): signed messages, the registered model and tool
exits with their usage journal, the RUN events and the signed timeline. Only the supplier's wire is canned.

What this shows that the stub-worker tests cannot: the operation keys and the calls the new chain makes are accepted
by the real metered exit, a RUN it answers completes like any other and its journal rows are settled, and an account
that is not listed — or any account while the switch is off, or a RUN whose exits were bound for it (runtime
candidate text) — is answered by the old chain. With the Memory mask on (CJ_LIO_MEMORY_MASK), the new chain reads the
earlier turn under the R line's mask over the real tables, and its RUN records what its models were handed
(lio_context_given) and never which Memory items (lio_memory_given).

The state is the account's one timeline (cj_api.lio_state), so every case runs on an account of its own that has no
history; the `cross` case then shows exactly an earlier conversation's turn in the next conversation's input.
"""
from datetime import datetime, timezone
import json
import logging
import os
from unittest.mock import patch

import lio_projection_pg as projection
import lio_dispatch_concurrency_pg
import dev_auth
from cj_agent.provider import _M4_REQUEST_SENT, DashScopeConfig, M4_BASE, M4_MODEL, MeteredDashScopeProvider
from cj_api.lio_harness import prompt
from cj_api.lio_harness.switch import SUBJECTS, SWITCH
from cj_api.local_app import ISSUER, load_confirmation_signer, scope_for
from cj_api.local_worker_context import checker_for
from cj_api.real_services import NATIONAL_TOOLS, RealServices, RealTools
from cj_memory.given import GIVEN_EFFECT, SWITCH as MASK
from cj_message.lio_context import IDENTITY_EN
from cj_message.lio_context_given import CONTEXT_EFFECT, message_digest, parse_context
from cj_usage.authorization_budget import AuthorizationBudget
from runtime_adapter.contract import encode
from runtime_adapter.profiles import C0
import run_worker

QUESTION = 'First time in China, any tips?'
ANSWER = 'Start in one city and leave time for its neighbourhoods and museums.'
AFTER_LOOKUP = 'Set up a payment app before you land; cards work in fewer places.'
ALL_TOOLS = [tool['function']['name'] for tool in NATIONAL_TOOLS]
CUT_OFF = object()
LISTED_SUBJECT = object()   # replaced by the case's own subject
LISTED = {SWITCH: '1', SUBJECTS: LISTED_SUBJECT}


class Lines(logging.Handler):
    def __init__(self):
        super().__init__(logging.INFO)
        self.lines, self.masks = [], []

    def emit(self, record):
        message = record.getMessage()
        # The state's own line (LIO_HARNESS_STATE) comes with every turn the new chain reads; checked where it matters.
        if message.startswith('LIO_HARNESS_') and not message.startswith('LIO_HARNESS_STATE '):
            self.lines.append(message)
        elif message.startswith(('LIO_MEMORY_MASK', 'LIO_HARNESS_STATE ')):
            self.masks.append(message)   # the R mask's own lines and the state's, read by the masked cases


TAGS = ('off', 'not-listed', 'run-bound', 'answered', 'lookup', 'program', 'cut-off', 'masked', 'cross')
SUBJECT = 'm4-synthetic-harness-'   # + tag: one account per case


@patch('asyncio.open_connection', new=lio_dispatch_concurrency_pg.reject_unmocked_connection)
def check_harness(api, _headers, database, auth, _subject, _scope, memory, root):
    signer = load_confirmation_signer(auth)
    audit = Lines()
    logging.getLogger('cj_usage.audit').addHandler(audit)
    logging.getLogger('cj_usage.audit').setLevel(logging.INFO)
    cases = (
        # tag, environment, text, canned model turns, expected chain
        ('off', {}, QUESTION, [ANSWER], 'old'),
        ('not-listed', {SWITCH: '1', SUBJECTS: json.dumps([SUBJECT + 'answered'])}, QUESTION, [ANSWER], 'old'),
        # A listed account, but this RUN runs on a registry bound to it (runtime candidate text is on a copy of the
        # tools made for the RUN, never on worker.tools): the old chain answers, with one audit line (#2814 review R-1).
        ('run-bound', LISTED, QUESTION, [ANSWER], 'old'),
        ('answered', LISTED, QUESTION, [ANSWER], 'new'),
        ('lookup', LISTED, 'How do I pay for things in China?',
         [[dict(index=0, id='local-visitor', type='function', function=dict(name='visitor_fact', arguments='{"topic":"payment"}'))],
          AFTER_LOOKUP], 'new'),
        ('program', LISTED, 'Who are you?', [], 'new'),
        # The supplier's output is cut off: the RUN ends unknown as the worker decides, and the old chain is not asked.
        ('cut-off', LISTED, QUESTION, [CUT_OFF], 'new'),
        # The Memory mask on: answered by the new chain all the same (it no longer goes back), then a second message.
        ('masked', {**LISTED, MASK: 'on'}, QUESTION, [ANSWER], 'new'),
        # A first conversation, then a new one: the first conversation's turn is in the second one's input.
        ('cross', {**LISTED, MASK: 'on'}, QUESTION, [ANSWER], 'new'),
    )
    assert tuple(case[0] for case in cases) == TAGS
    for tag, environment, text, turns, chain in cases:
        subject = SUBJECT + tag
        subjects, scope = frozenset({subject}), scope_for(ISSUER, subject)
        headers = {'Authorization': 'Bearer ' + dev_auth.token(auth, subject, 300), 'Content-Type': 'application/octet-stream'}
        environment = {name: (json.dumps([subject]) if value is LISTED_SUBJECT else value) for name, value in environment.items()}
        budget = AuthorizationBudget(root / tag, clock=lambda: datetime(2026, 11, 18, tzinfo=timezone.utc))
        model = MeteredDashScopeProvider(
            DashScopeConfig(M4_BASE, M4_MODEL, 'local-harness-fixture-only', max_output_tokens=1536), budget)
        services = RealServices(model, 'local-harness-fixture-only', subjects, demo_subjects=subjects, national_subjects=subjects)
        tools = RealTools(services, buffered_streaming_subjects=subjects)
        worker = run_worker._worker_for_scope(database, model, auth, scope, checker_for(auth),
            memory_configuration=memory, tools_configuration=tools, draft_profile='needs-structured.1',
            assembly_planning=True, demo_planning=True, national_planning=True,
            lio_confirmation=signer, lio_memory_enabled=False,
            runtime_registrations_for_run=(lambda binding, tools=tools: tools.runtime_registrations(C0)) if tag == 'run-bound' else None)
        mid = 'harness-' + tag
        received = api.post('/v2/lio/messages', headers=headers, content=encode(dict(
            version='LIO-message.2', message_id=mid, text=text, locale='en', new_conversation=True)))
        assert received.status_code == 200
        cid = received.json()['conversation_id']
        packets, pending = [], list(turns)

        async def wire(config, raw, guard, observation, *, send_under_fence=None):
            await lio_dispatch_concurrency_pg.confirm_model_write(guard, send_under_fence)
            packet = json.loads(raw)
            packets.append(packet)
            turn = pending.pop(0)
            yield _M4_REQUEST_SENT
            observation['http_status'] = 200
            called = turn is not CUT_OFF and not isinstance(turn, str)
            value = dict(id=mid + '-' + str(len(packets)), model=M4_MODEL,
                         choices=[dict(index=0, delta={'tool_calls': turn} if called else {'content': 'Start in' if turn is CUT_OFF else turn},
                                       finish_reason='length' if turn is CUT_OFF else 'tool_calls' if called else 'stop')],
                         usage=dict(prompt_tokens=100, completion_tokens=20, total_tokens=120,
                                    prompt_tokens_details=dict(cached_tokens=64)))
            yield ('data: ' + json.dumps(value, ensure_ascii=False) + '\n\ndata: [DONE]\n\n').encode('utf-8')

        def process():
            with patch.dict(os.environ, environment), patch('cj_agent.provider._m4_wire', wire):
                for name in (SWITCH, SUBJECTS, MASK):
                    if name not in environment:
                        os.environ.pop(name, None)
                return worker.process()

        audit.lines.clear()
        outcome, = process()
        assert pending == [], (tag, 'canned turns left', len(pending))
        if tag == 'cut-off':
            # One model call, by the new chain; its journal row stays an unknown attempt; nothing was answered twice.
            assert outcome.status == 'unknown' and len(packets) == 1, (tag, outcome.status, len(packets))
            assert packets[0]['messages'][0]['content'].startswith(prompt.SYSTEM_PROMPT)
            assert [(row['kind'], row['state']) for row in budget.inspect()] == [('model', 'INTENT')]
            assert not any(line.startswith('LIO_HARNESS_TURN') for line in audit.lines), audit.lines
            failed = api.get('/v2/lio/timeline', headers=headers, params={'conversation_id': cid}).json()['messages'][0]
            assert failed['status'] == 'failed' and not failed['answer']
            continue
        assert outcome.status == 'completed' and outcome.proposal_id is None, (tag, outcome.status)
        signed = api.get('/v2/lio/timeline', headers=headers, params={'conversation_id': cid})
        assert signed.status_code == 200
        message, = signed.json()['messages']
        assert message['message_id'] == mid and message['status'] == 'completed' and message['trip'] is None
        binding = worker._binding(worker.messages.query(mid).receipt)
        native = worker.runs.snapshot(binding)
        assert native.status == 'completed'
        rows = budget.inspect()
        systems = [packet['messages'][0]['content'] for packet in packets]
        offered = [[tool['function']['name'] for tool in packet['tools']] for packet in packets]
        if chain == 'old':
            # Exactly today's answer path: its own prompt, and without a confirmed city only the two fact tools.
            assert message['answer'] == ANSWER and len(packets) == 1
            assert not systems[0].startswith(prompt.SYSTEM_PROMPT) and offered == [['fact', 'visitor_fact']]
            assert [row['state'] for row in rows] == ['RECEIVED']
            declined = [f'LIO_HARNESS_TURN run_id={binding.run_id} outcome=declined:profile intent=-'] if tag == 'run-bound' else []
            assert audit.lines == declined, (tag, audit.lines)
            continue
        if tag == 'program':
            # A fixed reply by code: no model call, nothing in the journal.
            assert message['answer'] == IDENTITY_EN and packets == [] and rows == []
            assert audit.lines == [f'LIO_HARNESS_TURN run_id={binding.run_id} outcome=program intent=about_lio']
            continue
        # The new chain's requests: the one system prompt first, the same full tool list on every call.
        assert all(system.startswith(prompt.SYSTEM_PROMPT) for system in systems), tag
        assert offered == [ALL_TOOLS] * len(packets), (tag, offered)
        # The account has no history of its own: the system prompt, the message as written, this turn's block.
        roles = [m['role'] for m in packets[0]['messages']]
        assert roles == ['system', 'user', 'user'] and packets[0]['messages'][1]['content'] == text
        assert packets[0]['messages'][2]['content'].startswith('[This turn — ')
        if tag in ('answered', 'masked', 'cross'):
            assert message['answer'] == ANSWER and len(packets) == 1
            assert [(row['kind'], row['state']) for row in rows] == [('model', 'RECEIVED')]
            assert audit.lines == [f'LIO_HARNESS_TURN run_id={binding.run_id} outcome=answered intent=general']
        else:
            # A tool round through the registered exits: two settled model calls (the reviewed-guidance lookup is local
            # and has no supplier row), and the second request carries the assistant round and the lookup's own result.
            assert message['answer'] == AFTER_LOOKUP and len(packets) == 2
            assert [(row['kind'], row['state']) for row in rows] == [('model', 'RECEIVED')] * 2, (tag, rows)
            tail = packets[1]['messages'][-2:]
            assert [m['role'] for m in tail] == ['assistant', 'tool'] and tail[1]['tool_call_id'] == 'local-visitor'
            result, = json.loads(tail[1]['content'])['results']
            assert (result['name'], result['tool']) == ('visitor_fact', 'visitor_fact') and 'entries' in result['result'], tail[1]['content'][:200]
            assert packets[1]['tool_choice'] == 'none'
            assert audit.lines == [f'LIO_HARNESS_TURN run_id={binding.run_id} outcome=answered intent=payment'], audit.lines
            with database.connect(scope) as db:
                operations = [row[0] for row in db.execute(
                    'SELECT operation_key FROM cj_run_metered_operation WHERE scope=%s AND run_id=%s ORDER BY operation_key',
                    (scope, binding.run_id)).fetchall()]
            assert operations == ['model.tool_turn.0', 'model.tool_turn.1', 'tool.0.0'], operations
        with database.connect(scope) as db:
            kinds = [row[0] for row in db.execute(
                'SELECT kind FROM cj_run_event WHERE scope=%s AND run_id=%s ORDER BY sequence', (scope, binding.run_id)).fetchall()]
        if tag not in ('masked', 'cross'):
            assert kinds[0] == 'started' and kinds[-2:] == ['text_delta', 'completed'], (tag, kinds)
            continue
        # With the mask on: the record of what the models were handed sits between the answer and the completion,
        # and no record of Memory items (R's condition: it would let this RUN past the rule before records).
        first = given_records(database, scope, binding.run_id)
        assert kinds[0] == 'started' and kinds[-3:] == ['text_delta', 'effect_committed', 'completed'], kinds
        assert [value.split(':', 1)[0] + ':' for value in first] == [CONTEXT_EFFECT], first
        record = parse_context(first[0])
        assert record is not None and (record.memory, record.originals, record.replies, record.derived) == (
            False, frozenset(), frozenset(), False), first
        # A second message: in the same conversation (masked) or a new one (cross). The first question and its answer
        # are handed over under the mask (nothing stopped: kept as they are), and recorded.
        before = len(packets)
        pending[:] = [AFTER_LOOKUP]
        second = mid + '-again'
        posted = api.post('/v2/lio/messages', headers=headers, content=encode(dict(
            version='LIO-message.2', message_id=second, text='And the second day?', locale='en',
            **({'conversation_id': cid} if tag == 'masked' else {'new_conversation': True}))))
        assert posted.status_code == 200, posted.text
        audit.lines.clear()
        audit.masks.clear()
        outcome, = process()
        assert outcome.status == 'completed' and pending == [] and len(packets) == before + 1, (outcome.status, pending)
        contents = [m['content'] for m in packets[-1]['messages'][1:]]
        assert contents[:3] == [QUESTION, ANSWER, 'And the second day?'] and len(contents) == 4, contents
        assert contents[3].startswith('[This turn — ')
        again = worker._binding(worker.messages.query(second).receipt)
        assert (again.conversation_id == cid) is (tag == 'masked')
        assert audit.lines == [f'LIO_HARNESS_TURN run_id={again.run_id} outcome=answered intent=general'], audit.lines
        # The real read_mask decided over the real tables (one line per conversation weighed; none if it could not and
        # the all-or-nothing rule were used), and nothing was withheld: the turn went over as it was.
        assert [line for line in audit.masks if line.startswith('LIO_MEMORY_MASK')] == [
            f'LIO_MEMORY_MASK run_id={again.run_id} dropped=0 masked=0 withheld=0 replies=1'], audit.masks
        assert any(line.startswith(f'LIO_HARNESS_STATE run_id={again.run_id} turns=1 ') and line.endswith(' masked=0 withheld=False')
                   for line in audit.masks), audit.masks
        records = given_records(database, scope, again.run_id)
        assert [value.split(':', 1)[0] + ':' for value in records] == [CONTEXT_EFFECT], records
        raw = json.loads(records[0].removeprefix(CONTEXT_EFFECT))
        assert (raw['memory'], raw['derived']) == (False, False), records
        assert raw['originals'] == raw['replies'] == [message_digest(mid)], records
        # #3016 停点 6 总控 1004 批准: a complete record in both cases (was: incomplete for another conversation's
        # turn): read_mask now weighs the whole account and HarnessState.load no longer calls `fail` across them.
        assert raw['complete'] is True, records
        assert parse_context(records[0]) is not None, records
        if tag != 'cross':
            continue
        # B1 of #3023 (总控 1014): the same account past read_mask's MAX_SCAN (lowered to 1 here: two earlier messages).
        # A third conversation: read_mask weighs each of the two earlier conversations on its own, as before #3016,
        # and cannot see the other's erased originals or withheld replies, so this RUN, handed both conversations'
        # turns, is recorded incomplete (HarnessState.load calls `fail`).
        from cj_api import lio_memory_mask
        before = len(packets)
        pending[:] = [ANSWER]
        third = mid + '-past-limit'
        posted = api.post('/v2/lio/messages', headers=headers, content=encode(dict(
            version='LIO-message.2', message_id=third, text='And the third day?', locale='en', new_conversation=True)))
        assert posted.status_code == 200, posted.text
        audit.lines.clear()
        audit.masks.clear()
        with patch.object(lio_memory_mask, 'MAX_SCAN', 1):
            outcome, = process()
        assert outcome.status == 'completed' and pending == [] and len(packets) == before + 1, (outcome.status, pending)
        contents = [m['content'] for m in packets[-1]['messages'][1:]]
        assert QUESTION in contents and 'And the second day?' in contents and 'And the third day?' in contents, contents
        late = worker._binding(worker.messages.query(third).receipt)
        assert len({late.conversation_id, again.conversation_id, cid}) == 3
        masks = [line for line in audit.masks if line.startswith('LIO_MEMORY_MASK')]
        assert masks.count(f'LIO_MEMORY_MASK_WITHIN_CONVERSATION run_id={late.run_id} reason=scan_limit') == 2, masks
        assert not any('UNAVAILABLE' in line or 'STALE' in line for line in masks), masks
        records = given_records(database, scope, late.run_id)
        assert [value.split(':', 1)[0] + ':' for value in records] == [CONTEXT_EFFECT], records
        raw = json.loads(records[0].removeprefix(CONTEXT_EFFECT))
        assert raw['complete'] is False and parse_context(records[0]) is None, records
        assert raw['originals'] == sorted([message_digest(mid), message_digest(second)]), records
    logging.getLogger('cj_usage.audit').removeHandler(audit)
    print('PASS new Lio chain through the real worker: answered, tool round, program reply, cut-off output unknown; off, unlisted and a RUN on a bound registry stay on the old chain; '
          'with the Memory mask on it answers, hands the earlier turn over under the mask and records what it handed (no Memory record); '
          'an earlier conversation\'s turn is in the next conversation\'s input, recorded complete (#3016), and recorded '
          'incomplete once the account is past MAX_SCAN and each conversation is weighed on its own (#3023 B1)',
          flush=True)


def given_records(database, scope, run_id):
    """The RUN's lio_context_given and lio_memory_given effects, in order."""
    with database.connect(scope) as db:
        return [row[0] for row in db.execute(
            "SELECT value FROM cj_run_event WHERE scope=%s AND run_id=%s AND kind='effect_committed' "
            "AND (value LIKE %s OR value LIKE %s) ORDER BY sequence",
            (scope, run_id, CONTEXT_EFFECT + '%', GIVEN_EFFECT + '%')).fetchall()]


def main():
    harness = projection.harness
    with patch.object(lio_dispatch_concurrency_pg, 'check_dispatch', check_harness), \
         patch.object(harness, 'exercise', lambda auth, config: projection.exercise(
             auth.parent / 'lio-harness', config, dispatch_check=True, extra_subjects=[SUBJECT + tag for tag in TAGS])):
        harness.main()


if __name__ == '__main__':
    main()
