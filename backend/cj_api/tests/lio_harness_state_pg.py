"""The new chain's StatePort (cj_api.lio_state, #2654/#2645) on real PostgreSQL with the restricted runtime role.

Signed Lio turns go through the API and the worker (FakeProvider, no network); then HarnessState.load reads them back:
two trip conversations as one timeline, the visible reply text, the receive time from the RUN, the current message
last (a later message is not in its view, nor the current one's own reply), another account's turns never, and the
Memory rule (nothing earlier is sent once the account stopped Memory and the R mask is not there).
"""
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from unittest.mock import patch

from cj_agent.provider import FakeProvider
from cj_api.lio_assistant_context import _REPLY_ALLOWED
from cj_api.lio_harness import TurnRequest
from cj_api.lio_state import HarnessState
from cj_api.local_app import ISSUER, load_confirmation_signer, scope_for
from cj_api.local_worker_context import checker_for
from runtime_adapter.contract import encode
import lio_projection_pg as projection  # also puts scripts/ (dev_auth, run_worker) on the path
import dev_auth
import run_worker


QUESTION = 'First time in China, any tips?'
REPLY = 'Here are a few tips.'
CURRENT = 'The current message as the worker hands it over.'


class Tips(FakeProvider):
    """One fixed answer for every call (like lio_history_visibility_pg's provider)."""

    def stream(self, messages, system=None):
        self.calls += 1
        yield REPLY


def check_state(api, headers, database, auth, subject, scope, memory, root):
    def worker(owner):
        return run_worker._worker_for_scope(database, Tips(), auth, owner, checker_for(auth),
                                            memory_configuration=memory, demo_planning=True, national_planning=True,
                                            lio_confirmation=load_confirmation_signer(auth))

    def turn(owner, signed, mid, conversation=None):
        # One question for every turn (as lio_history_visibility_pg does): this checks the read, not the old chain's
        # routing. A message's RUN only exists once the worker took it, so each turn is run through the worker, and
        # through a new host each time, as run_worker builds one per loop: the RUN's expiry (the receive time read
        # here) is fixed when the host is built.
        target = dict(new_conversation=True) if conversation is None else dict(conversation_id=conversation)
        reply = api.post('/v2/lio/messages', headers=signed, content=encode(dict(
            version='LIO-message.2', message_id=mid, locale='en', text=QUESTION, **target)))
        assert reply.status_code == 200, reply.text
        outcome, = worker(owner).process()
        assert (outcome.message_id, outcome.status) == (mid, 'completed'), outcome
        return reply.json()['conversation_id']

    other = 'projection-foreign'
    other_headers = dict(headers, Authorization='Bearer ' + dev_auth.token(auth, other, 30))
    other_scope = scope_for(ISSUER, other)
    turn(other_scope, other_headers, 'state-foreign')
    before = datetime.now(timezone.utc)
    first = turn(scope, headers, 'state-a1')
    turn(scope, headers, 'state-a2', first)
    second = turn(scope, headers, 'state-b1')
    assert first != second
    turn(scope, headers, 'state-a3', first)  # the current message
    turn(scope, headers, 'state-b2', second)  # received after the current one: not in its view
    after = datetime.now(timezone.utc)

    with database.connect(scope) as db:
        # The same rule the state uses when the R mask is not there.
        clear = db.execute('SELECT ' + _REPLY_ALLOWED,
                           dict(scope=scope, digest=sha256(scope.encode()).hexdigest())).fetchone()[0]
        # Every trip turn of this account that has a RUN, in receive order (the projection check ran a few turns
        # minutes earlier, so they belong to the same stretch).
        taken = db.execute('SELECT m.message_id, r.expires_at FROM cj_message_receipt m JOIN cj_run_record r '
                           'USING(scope,run_id) JOIN cj_message_chat c ON c.scope=m.scope AND '
                           'c.conversation_id=m.conversation_id AND c.generation=m.generation '
                           "WHERE m.scope=%s AND c.active AND c.conversation_kind='trip' ORDER BY r.expires_at",
                           (scope,)).fetchall()
    ids = [mid for mid, _ in taken]
    assert ids[-5:] == ['state-a1', 'state-a2', 'state-b1', 'state-a3', 'state-b2'], ids
    prior = taken[:ids.index('state-a3')]
    request = TurnRequest('run-state', scope, 'state-a3', CURRENT, 'en', date.today())
    state = HarnessState(database).load(request)
    assert state.stretch is not None, state
    # The stretch begins at the first turn received, its time taken from the RUN's expiry (RUN_RETENTION).
    assert (state.stretch.start_message_id, state.stretch.started_at) == (prior[0][0], prior[0][1] - timedelta(days=30))
    assert before - timedelta(hours=1) <= state.stretch.started_at <= after, state.stretch
    if clear:
        # a1, a2 (this chat) and b1 (the other trip chat) with their visible replies close the record; not a3's own
        # reply, not b2, not the other account's turn (any of them would add lines).
        assert [(t.role, t.text) for t in state.history][-6:] == [('traveler', QUESTION), ('lio', REPLY)] * 3, \
            state.history
        assert not state.stretch.withheld and state.stretch.turns == len(prior), (state.stretch, ids)
    else:
        assert (state.history, state.earlier, state.stretch.withheld) == ((), '', True), state
    assert all(CURRENT not in t.text for t in state.history) and CURRENT not in state.earlier
    # The other account sees its own single turn only: no earlier turns.
    foreign = HarnessState(database).load(TurnRequest('run-f', other_scope, 'state-foreign', CURRENT, 'en',
                                                      date.today()))
    assert foreign.stretch is not None and foreign.stretch.turns == 0 and foreign.history == (), foreign
    print('PASS harness state on PG: two trip chats as one timeline, replies, receive time, current last, '
          f'other account apart (memory clear={clear})', flush=True)

    # #2717: an erased original keeps its raw_input; the fence row (written by the runtime role in the account's own
    # scope, as a completed erasure writes it) keeps it out of the history even when a mask would keep every turn.
    from cj_api.lio_state import fence_digest
    from cj_memory.erasure_fence import References
    with database.connect(scope) as db:
        conversation, generation, sequence, digest = db.execute(
            'SELECT conversation_id,generation,sequence,input_sha256 FROM cj_message_receipt WHERE scope=%s '
            'AND message_id=%s', (scope, 'state-a2')).fetchone()
        ref = dict(conversation_id=conversation, generation=generation, sequence=sequence, message_id='state-a2',
                   input_sha256=digest)
        fenced, = References.capture([ref], []).messages
        assert fenced == fence_digest(conversation, generation, sequence, 'state-a2', digest)
        db.execute("INSERT INTO cj_memory_erasure_fence(scope_digest,kind,reference_sha256,original_input_sha256) "
                   "VALUES(%s,'message',%s,%s)", (sha256(scope.encode()).hexdigest(), fenced, digest))
    keep_all = lambda database, scope, turns: turns
    erased = HarnessState(database, masker=keep_all).load(request)
    assert erased.stretch.turns == len(prior) - 1 and not erased.stretch.withheld, erased.stretch
    assert [t.role for t in erased.history].count('traveler') == [t.role for t in state.history].count('traveler') - 1 \
        or not clear, erased.history
    assert HarnessState(database).load(request).stretch.withheld   # without a mask: the fence withholds everything
    print('PASS harness state on PG: a fenced original is left out even when the mask keeps every turn', flush=True)


if __name__ == '__main__':
    projection.harness.exercise = lambda auth, conninfo: projection.exercise(auth.parent / 'lio-projection', conninfo,
                                                                            dispatch_check=True)
    with patch('lio_dispatch_concurrency_pg.check_dispatch', check_state):
        projection.harness.main()
