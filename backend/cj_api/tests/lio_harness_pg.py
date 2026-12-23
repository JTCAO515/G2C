"""The new Lio chain through the real worker and database (#2687): signed messages, the registered model and tool
exits with their usage journal, the RUN events and the signed timeline. Only the supplier's wire is canned.

What this shows that the stub-worker tests cannot: the operation keys and the calls the new chain makes are accepted
by the real metered exit, a RUN it answers completes like any other and its journal rows are settled, and an account
that is not listed — or any account while the switch is off, or a RUN whose exits were bound for it (runtime
candidate text) — is answered by the old chain. With the Memory mask on (CJ_LIO_MEMORY_MASK), the new chain reads the
earlier turn under the R line's mask over the real tables, and its RUN records what its models were handed
(lio_context_given) and which Memory items (lio_memory_given: none on these accounts, an empty list). An original erased after its turn (a row in the
erasure fence) is no longer handed over, nor its reply, and the RUN's record no longer names it.

A listed account whose first metered call is refused by its RUN budget (BudgetExceeded: the account's allowance of
provider calls is used up) is refused once, by the worker, as any RUN is (budget_denied, failed): the old chain is not
asked, no supplier is called, and no audit line says the new chain answered.

The state is the account's one timeline (cj_api.lio_state), so every case runs on an account of its own that has no
history; the `cross` case then shows exactly an earlier conversation's turn in the next conversation's input.
"""
import copy
from datetime import datetime, timezone
import hashlib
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
from cj_api.local_run_context import load_run_context
from cj_api.local_worker_context import checker_for
from cj_api.real_services import NATIONAL_TOOLS, RealServices, RealTools
from cj_memory.given import GIVEN_EFFECT, SWITCH as MASK
from cj_message.lio_context import IDENTITY_EN, IDENTITY_ZH
from cj_message.lio_context_given import CONTEXT_EFFECT, MAX_EFFECT_BYTES, message_digest, parse_context
from cj_usage.authorization_budget import AuthorizationBudget
from runtime_adapter.contract import encode
from runtime_adapter.profiles import C0
import run_worker

QUESTION = 'First time in China, any tips?'
ANSWER = 'Start in one city and leave time for its neighbourhoods and museums.'
SECOND_ANSWER = 'Spend the second day in one district and eat where the queues are longest.'
AFTER_LOOKUP = 'Set up a payment app before you land; cards work in fewer places.'
ALL_TOOLS = [tool['function']['name'] for tool in NATIONAL_TOOLS]
CUT_OFF = object()
NO_RECEIPT = object()   # #2655: cut off and no usage on the wire, so the attempt cannot settle
LISTED_SUBJECT = object()   # replaced by the case's own subject
LISTED = {SWITCH: '1', SUBJECTS: LISTED_SUBJECT}


class Lines(logging.Handler):
    def __init__(self):
        super().__init__(logging.INFO)
        self.lines, self.masks, self.stopped = [], [], []

    def emit(self, record):
        message = record.getMessage()
        # The state's own line (LIO_HARNESS_STATE) comes with every turn the new chain reads; checked where it matters.
        if message.startswith('LIO_HARNESS_') and not message.startswith('LIO_HARNESS_STATE '):
            self.lines.append(message)
        elif message.startswith(('LIO_RUN_STOPPED', 'LIO_LEGACY_PATH')):
            self.stopped.append(message)   # how a RUN with no answer says why; and the old chain's ordinary path
        elif message.startswith(('LIO_MEMORY_MASK', 'LIO_HARNESS_STATE ')):
            self.masks.append(message)   # the R mask's own lines and the state's, read by the masked cases


TAGS = ('off', 'not-listed', 'run-bound', 'answered', 'lookup', 'program', 'cut-off', 'reask', 'reask-unsettled', 'masked', 'cross',
        'budget', 'erased', 'large-context')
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
        # #2655, CJ_LIO_EMPTY_REASK on: the cut-off call settles its receipt, is asked once more and the RUN completes with
        # the second answer.
        ('reask', {**LISTED, 'CJ_LIO_EMPTY_REASK': '1'}, QUESTION, [CUT_OFF, ANSWER], 'new'),
        # The same switch, but the cut-off call has no usage receipt: nothing settles, the RUN ends unknown after one send.
        ('reask-unsettled', {**LISTED, 'CJ_LIO_EMPTY_REASK': '1'}, QUESTION, [NO_RECEIPT], 'new'),
        # The Memory mask on: answered by the new chain all the same (it no longer goes back), then a second message.
        ('masked', {**LISTED, MASK: 'on'}, QUESTION, [ANSWER], 'new'),
        # A first conversation, then a new one: the first conversation's turn is in the second one's input.
        ('cross', {**LISTED, MASK: 'on'}, QUESTION, [ANSWER], 'new'),
        # R-5 of #2687. The account may make one provider call (a RUN budget of 1): the first message uses it, and the
        # second one's first metered call is refused (BudgetExceeded) by the real Meter.
        ('budget', LISTED, QUESTION, [ANSWER], 'new'),
        # R-5 of #2687. The Memory mask on, a second message that is handed the first turn, then the first original is
        # erased (the erasure fence) and a third message is not.
        ('erased', {**LISTED, MASK: 'on'}, QUESTION, [ANSWER], 'new'),
        # #3546: 26+ earlier turns (>3KB lio_context_given) hit cj_run_one_effect btree 2,704 B max unless chunked.
        ('large-context', {**LISTED, MASK: 'on'}, QUESTION, [ANSWER], 'new'),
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
        metered, quota = database, None
        if tag == 'budget':
            metered, quota = one_call_database(database, auth, subject)
        worker = run_worker._worker_for_scope(metered, model, auth, scope, checker_for(auth),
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
            cut = turn is CUT_OFF or turn is NO_RECEIPT
            called = not cut and not isinstance(turn, str)
            value = dict(id=mid + '-' + str(len(packets)), model=M4_MODEL,
                         choices=[dict(index=0, delta={'tool_calls': turn} if called else {'content': 'Start in' if cut else turn},
                                       finish_reason='length' if cut else 'tool_calls' if called else 'stop')],
                         usage=dict(prompt_tokens=100, completion_tokens=20, total_tokens=120,
                                    prompt_tokens_details=dict(cached_tokens=64)))
            if turn is NO_RECEIPT:
                del value['usage']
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
        if tag in ('cut-off', 'reask-unsettled'):
            # One model call, by the new chain; its journal row stays an unknown attempt; nothing was answered twice.
            # With the reask switch on, an attempt without a receipt is not asked again either (#2655).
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
        if tag == 'reask':
            assert message['answer'] == ANSWER and len(packets) == 2
            # Both attempts settled: the first one's receipt is written before it is asked again (#2655).
            assert [(row['kind'], row['state']) for row in rows] == [('model', 'RECEIVED'), ('model', 'RECEIVED')]
        elif tag in ('answered', 'masked', 'cross', 'budget', 'erased', 'large-context'):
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
        if tag == 'budget':
            assert kinds[0] == 'started' and kinds[-2:] == ['text_delta', 'completed'], kinds
            refused_budget(api, headers, worker, database, auth, scope, quota, budget, audit, process, packets, pending, mid, binding)
            continue
        if tag not in ('masked', 'cross', 'erased', 'large-context'):
            assert kinds[0] == 'started' and kinds[-2:] == ['text_delta', 'completed'], (tag, kinds)
            continue
        # With the mask on: the record of what the models were handed, then the record of the Memory items they were
        # given (#2647; none here, so an empty list), between the answer and the completion.
        first = given_records(database, scope, binding.run_id)
        assert kinds[0] == 'started' and kinds[-4:] == ['text_delta', 'effect_committed', 'effect_committed', 'completed'], kinds
        assert [value.split(':', 1)[0] + ':' for value in first] == [CONTEXT_EFFECT, GIVEN_EFFECT], first
        record = parse_context(first[0])
        assert record is not None and (record.memory, record.originals, record.replies, record.derived) == (
            True, frozenset(), frozenset(), False), first
        if tag == 'erased':
            erased_original(api, headers, worker, database, scope, audit, process, packets, pending, mid, cid)
            continue
        if tag == 'large-context':
            large_context_effect(api, headers, worker, database, scope, audit, process, packets, pending, mid, cid)
            continue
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
        assert [value.split(':', 1)[0] + ':' for value in records] == [CONTEXT_EFFECT, GIVEN_EFFECT], records
        raw = json.loads(records[0].removeprefix(CONTEXT_EFFECT))
        assert (raw['memory'], raw['derived']) == (True, False), records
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
        assert [value.split(':', 1)[0] + ':' for value in records] == [CONTEXT_EFFECT, GIVEN_EFFECT], records
        raw = json.loads(records[0].removeprefix(CONTEXT_EFFECT))
        assert raw['complete'] is False and parse_context(records[0]) is None, records
        assert raw['originals'] == sorted([message_digest(mid), message_digest(second)]), records
    logging.getLogger('cj_usage.audit').removeHandler(audit)
    print('PASS new Lio chain through the real worker: answered, tool round, program reply, cut-off output unknown; off, unlisted and a RUN on a bound registry stay on the old chain; '
          'a first metered call refused by the RUN budget is refused once by the worker (failed, no answer, old chain not asked, no supplier call); '
          'an erased original and its reply are not handed to the models again and the RUN\'s record no longer names it; '
          'with the Memory mask on it answers, hands the earlier turn over under the mask and records what it handed (no Memory record); '
          'an earlier conversation\'s turn is in the next conversation\'s input, recorded complete (#3016), and recorded '
          'incomplete once the account is past MAX_SCAN and each conversation is weighed on its own (#3023 B1)',
          flush=True)


def one_call_database(database, auth, subject):
    """The worker's database with a run context that lets this account make ONE provider call: the same meter as the
    others with budget=1, and a period one second wider so that it has a ledger of its own (the ledger is keyed by the
    period). Returns the database and the context."""
    root = auth.parent
    document = json.loads((root / 'meter.json').read_text())
    document['current']['meter'].update(budget=1, period_start=document['current']['meter']['period_start'] - 1)
    quota = root / 'meter-one-call.json'
    quota.write_text(json.dumps(document))
    context = load_run_context(quota)
    projection.local_run_context.provision_budget(root / 'connection.json', context, subject)
    one = copy.copy(database)
    one.run_context = context
    return one, context


def meter_ledger(auth, context, scope):
    """The account's RUN Meter ledger (cj_usage_ledger_candidate), as stored."""
    import psycopg
    from cj_run.step_usage import ledger_scope_for
    with psycopg.connect(**json.loads((auth.parent / 'connection.json').read_text())) as connection:
        return connection.execute('SELECT ledger FROM cj_usage_ledger_candidate WHERE scope_id=%s',
                                  (ledger_scope_for(scope, context.current.meter),)).fetchone()[0]


def refused_budget(api, headers, worker, database, auth, scope, quota, budget, audit, process, packets, pending, mid, binding):
    """The first message used the account's one provider call. The second one's first metered call (the new chain's
    first model call) is refused by the Meter: BudgetExceeded."""
    ledger = meter_ledger(auth, quota, scope)
    attempts = {key: (a['command']['run_id'], a['state']) for key, a in ledger['attempts'].items()}
    assert list(attempts.values()) == [(binding.run_id, 'settled')], attempts
    second = mid + '-again'
    posted = api.post('/v2/lio/messages', headers=headers, content=encode(dict(
        version='LIO-message.2', message_id=second, text='And the second day?', locale='en', new_conversation=True)))
    assert posted.status_code == 200, posted.text
    cid = posted.json()['conversation_id']
    before, held = len(packets), [(row['kind'], row['state']) for row in budget.inspect()]
    pending[:] = [ANSWER]   # canned: used only if some chain wrongly goes to the supplier
    audit.lines.clear()
    audit.stopped.clear()
    outcome, = process()
    again = worker._binding(worker.messages.query(second).receipt)
    # The RUN: failed, once, with the worker's own budget events; nobody answered.
    assert outcome.status == 'failed' and outcome.proposal_id is None, outcome
    assert worker.runs.snapshot(again).status == 'failed'
    with database.connect(scope) as db:
        events = db.execute('SELECT kind,value FROM cj_run_event WHERE scope=%s AND run_id=%s ORDER BY sequence',
                            (scope, again.run_id)).fetchall()
    assert [kind for kind, _ in events] == ['started', 'budget_denied', 'failed'], events
    assert ('budget_denied', 'answer') in events, events
    timeline = api.get('/v2/lio/timeline', headers=headers, params={'conversation_id': cid}).json()['messages']
    shown, = timeline
    assert shown['message_id'] == second and shown['status'] == 'failed' and not shown['answer'], shown
    # No supplier call by either chain, and the canned answer was not used: not by the new chain (it was refused at
    # its first call), not by the old one (it was not asked: an exception after a metered call began is the worker's).
    assert len(packets) == before and pending == [ANSWER], (len(packets), pending)
    # The ledgers: the Meter refused before it wrote anything (no attempt, no run of this RUN), the authorization
    # budget was not asked either (no new hold).
    after = meter_ledger(auth, quota, scope)
    assert {key: (a['command']['run_id'], a['state']) for key, a in after['attempts'].items()} == attempts
    assert again.run_id not in after['runs'], list(after['runs'])
    assert [(row['kind'], row['state']) for row in budget.inspect()] == held == [('model', 'RECEIVED')]
    # The audit: neither "the new chain answered" nor "declined" nor the old chain's ordinary path; the one line is the
    # worker's own RUN_STOPPED for BudgetExceeded.
    assert audit.lines == [], audit.lines
    assert len(audit.stopped) == 1 and audit.stopped[0].startswith(
        f'LIO_RUN_STOPPED run_id={again.run_id} status=failed error=BudgetExceeded '), audit.stopped


def erased_original(api, headers, worker, database, scope, audit, process, packets, pending, mid, cid):
    """The first turn is answered (by the caller). A second message in the conversation is handed it; the first original
    is then erased (a row in the erasure fence, as a completed erasure writes it) and a third message is not."""
    from cj_api.lio_state import fence_digest
    from cj_memory.erasure_fence import References

    def ask(message_id, text, canned):
        before = len(packets)
        pending[:] = [canned]
        posted = api.post('/v2/lio/messages', headers=headers, content=encode(dict(
            version='LIO-message.2', message_id=message_id, text=text, locale='en', conversation_id=cid)))
        assert posted.status_code == 200, posted.text
        audit.lines.clear()
        audit.masks.clear()
        outcome, = process()
        assert outcome.status == 'completed' and pending == [] and len(packets) == before + 1, (outcome.status, pending)
        return worker._binding(worker.messages.query(message_id).receipt), packets[-1]

    # Before the erasure: the first question and its answer are handed over (the masked case's claim, here on the
    # same account so that the next request differs from this one by the erasure alone).
    second = mid + '-again'
    again, packet = ask(second, 'And the second day?', SECOND_ANSWER)
    contents = [m['content'] for m in packet['messages'][1:]]
    assert contents[:3] == [QUESTION, ANSWER, 'And the second day?'] and len(contents) == 4, contents
    assert [line for line in audit.masks if line.startswith('LIO_MEMORY_MASK')] == [
        f'LIO_MEMORY_MASK run_id={again.run_id} dropped=0 masked=0 withheld=0 replies=1'], audit.masks
    records = given_records(database, scope, again.run_id)
    raw = json.loads(records[0].removeprefix(CONTEXT_EFFECT))
    assert raw['originals'] == raw['replies'] == [message_digest(mid)] and raw['complete'] is True, records
    # The erasure of the first original.
    with database.connect(scope) as db:
        conversation, generation, sequence, digest = db.execute(
            'SELECT conversation_id,generation,sequence,input_sha256 FROM cj_message_receipt WHERE scope=%s '
            'AND message_id=%s', (scope, mid)).fetchone()
        fenced, = References.capture([dict(conversation_id=conversation, generation=generation, sequence=sequence,
                                           message_id=mid, input_sha256=digest)], []).messages
        assert fenced == fence_digest(conversation, generation, sequence, mid, digest)
        db.execute("INSERT INTO cj_memory_erasure_fence(scope_digest,kind,reference_sha256,original_input_sha256) "
                   "VALUES(%s,'message',%s,%s)", (hashlib.sha256(scope.encode()).hexdigest(), fenced, digest))
    # After it: neither the first question nor its answer is in the request. The state's own load already leaves an
    # erased original out (lio_harness_state_pg), so read_mask is handed only the second turn: dropped=0 is its count,
    # not "nothing was erased". The second turn's reply was given the erased original (its record names it), so it is
    # withheld: that turn reads as unanswered, and the first turn's answer is in the request nowhere.
    third = mid + '-after-erasure'
    late, packet = ask(third, 'And the third day?', AFTER_LOOKUP)
    sent = json.dumps(packet['messages'], ensure_ascii=False)
    assert QUESTION not in sent and ANSWER not in sent and SECOND_ANSWER not in sent, sent
    contents = [m['content'] for m in packet['messages'][1:]]
    assert contents[:3] == ['And the second day?', '(No answer was given for this message.)', 'And the third day?'], contents
    assert len(contents) == 4 and contents[3].startswith('[This turn — '), contents
    assert audit.lines == [f'LIO_HARNESS_TURN run_id={late.run_id} outcome=answered intent=general'], audit.lines
    assert [line for line in audit.masks if line.startswith('LIO_MEMORY_MASK')] == [
        f'LIO_MEMORY_MASK run_id={late.run_id} dropped=0 masked=0 withheld=1 replies=0'], audit.masks
    assert any(line.startswith(f'LIO_HARNESS_STATE run_id={late.run_id} turns=1 stretch_turns=1 ')
               and line.endswith(' masked=1 withheld=False') for line in audit.masks), audit.masks
    # What the models were handed is recorded without the erased original and without any reply.
    records = given_records(database, scope, late.run_id)
    assert [value.split(':', 1)[0] + ':' for value in records] == [CONTEXT_EFFECT, GIVEN_EFFECT], records
    raw = json.loads(records[0].removeprefix(CONTEXT_EFFECT))
    assert raw['originals'] == [message_digest(second)] and raw['replies'] == [], records
    assert message_digest(mid) not in raw['originals'] + raw['replies'], records
    assert (raw['memory'], raw['derived'], raw['complete']) == (True, False, True), records


def large_context_effect(api, headers, worker, database, scope, audit, process, packets, pending, mid, cid):
    """#3546: >2,704 B lio_context_given / lio_memory_given must not overflow cj_run_one_effect btree v4 index."""
    import psycopg
    from cj_api.lio_memory_mask import _merged
    from cj_memory import given as memory_given

    def ask(message_id, text, canned, *, locale='en'):
        before = len(packets)
        pending[:] = [] if canned is None else [canned]
        posted = api.post('/v2/lio/messages', headers=headers, content=encode(dict(
            version='LIO-message.2', message_id=message_id, text=text, locale=locale, conversation_id=cid)))
        assert posted.status_code == 200, posted.text
        audit.lines.clear()
        audit.masks.clear()
        outcome, = process()
        assert outcome.status == 'completed' and pending == [], (message_id, outcome.status, pending)
        assert len(packets) == before + (0 if canned is None else 1), (message_id, len(packets), before)
        return worker._binding(worker.messages.query(message_id).receipt)

    prior = [mid]
    for i in range(1, 48):
        turn_id = f'{mid}-t{i}'
        ask(turn_id, f'Tip {i} please?', f'Tip reply {i}.')
        prior.append(turn_id)

    # zh.quick ('你是谁') on an account with 48 earlier turns completes with one compact empty context record.
    quick_id = f'{mid}-zh-quick'
    quick = ask(quick_id, '你是谁', None, locale='zh')
    assert audit.lines == [f'LIO_HARNESS_TURN run_id={quick.run_id} outcome=program intent=about_lio'], audit.lines
    rows = api.get('/v2/lio/timeline', headers=headers, params={'conversation_id': cid}).json()['messages']
    assert next(row for row in rows if row['message_id'] == quick_id)['answer'] == IDENTITY_ZH
    quick_records = given_records(database, scope, quick.run_id)
    quick_ctx = [value for value in quick_records if value.startswith(CONTEXT_EFFECT)]
    assert len(quick_ctx) == 1 and len(quick_ctx[0].encode('utf-8')) <= MAX_EFFECT_BYTES, quick_ctx
    parsed_quick = parse_context(quick_ctx[0])
    assert parsed_quick is not None and (parsed_quick.originals, parsed_quick.replies) == (frozenset(), frozenset())
    prior.append(quick_id)

    # Unsplit 49-turn context payload (~3.7 KB even after pglz compression of equal lists, matching HK Beta 3,648 B)
    # and 50-item memory payload MUST fail cj_run_one_effect btree v4 limit.
    unsplit_ctx = CONTEXT_EFFECT + json.dumps(dict(
        complete=True, derived=False, drafts=[], memory=True,
        originals=sorted(message_digest(m) for m in prior),
        replies=sorted(message_digest(m) for m in prior),
        trips=[]), separators=(',', ':'), sort_keys=True)
    unsplit_mem = memory_given.GIVEN_EFFECT + json.dumps(dict(
        complete=True, item_sha256=[memory_given.item_digest(f'item-{i}') for i in range(50)]),
        separators=(',', ':'), sort_keys=True)
    with database.connect(scope) as db:
        for label, raw in (('ctx', unsplit_ctx), ('mem', unsplit_mem)):
            db.execute('SAVEPOINT sp_btree')
            try:
                db.execute("INSERT INTO cj_run_event(scope,run_id,sequence,event_id,kind,value) "
                           "VALUES (%s,%s,999,'btree-fail','effect_committed',%s)", (scope, quick.run_id, raw))
                raise AssertionError(f'{label} unexpectedly fit in cj_run_one_effect')
            except psycopg.errors.ProgramLimitExceeded as exc:
                assert 'exceeds btree version 4 maximum 2704 for index "cj_run_one_effect"' in str(exc), str(exc)
                db.execute('ROLLBACK TO SAVEPOINT sp_btree')
        # Chunked lio_memory_given fits cleanly and round-trips losslessly.
        with patch.dict(os.environ, {MASK: 'on'}):
            mem_chunks = memory_given.split_effects(unsplit_mem)
        assert len(mem_chunks) >= 2
        db.execute('SAVEPOINT sp_mem_chunks')
        for idx, chunk in enumerate(mem_chunks, start=900):
            assert len(chunk.encode('utf-8')) <= memory_given.MAX_EFFECT_BYTES
            db.execute("INSERT INTO cj_run_event(scope,run_id,sequence,event_id,kind,value) "
                       "VALUES (%s,%s,%s,%s,'effect_committed',%s)", (scope, quick.run_id, idx, f'mem-chunk-{idx}', chunk))
        assert [d for chunk in mem_chunks for d in memory_given.parse_given(chunk)] == [
            memory_given.item_digest(f'item-{i}') for i in range(50)]
        db.execute('ROLLBACK TO SAVEPOINT sp_mem_chunks')

    # Normal model turn with 49 earlier turns completes, chunks lio_context_given losslessly, and keeps uniqueness.
    big = ask(f'{mid}-big', 'Any other ideas?', SECOND_ANSWER)
    big_records = given_records(database, scope, big.run_id)
    big_ctx = [value for value in big_records if value.startswith(CONTEXT_EFFECT)]
    assert len(big_ctx) >= 2, big_ctx
    assert all(len(value.encode('utf-8')) <= MAX_EFFECT_BYTES for value in big_ctx)
    merged = _merged([parse_context(value) for value in big_ctx])
    assert merged is not None and merged.originals == {message_digest(m) for m in prior}
    assert merged.replies == {message_digest(m) for m in prior}
    with database.connect(scope) as db:
        db.execute('SAVEPOINT sp_dup')
        try:
            db.execute("INSERT INTO cj_run_event(scope,run_id,sequence,event_id,kind,value) "
                       "VALUES (%s,%s,998,'btree-dup','effect_committed',%s)", (scope, big.run_id, big_ctx[0]))
            raise AssertionError('duplicate chunk bypassed cj_run_one_effect')
        except psycopg.errors.UniqueViolation:
            db.execute('ROLLBACK TO SAVEPOINT sp_dup')

    # One more turn forces read_mask to read and merge the multi-chunk lio_context_given rows from Postgres.
    ask(f'{mid}-after-big', 'Thanks, anything else?', AFTER_LOOKUP)
    assert not any('UNAVAILABLE' in line or 'STALE' in line for line in audit.masks), audit.masks
    assert any(line.startswith('LIO_MEMORY_MASK ') for line in audit.masks), audit.masks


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
