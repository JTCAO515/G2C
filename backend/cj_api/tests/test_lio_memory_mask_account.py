"""#3016 (P-3 1.2, CJ_LIO_MEMORY_MASK): read_mask weighs the whole account, not one conversation.

The new chain's one timeline hands a RUN the turns of other conversations, and its record then names them. Here: an
erased original or stopped origin of another conversation withholds the replies that saw it, the spread crosses
conversations and does not depend on the order of the rows, a reply without a complete record keeps both cutoffs of
the rule before records, an account past MAX_SCAN is weighed within one conversation as before #3016 (B1 of #3023:
erased originals still dropped, a record naming another conversation not trusted, the new chain's RUN that saw another
conversation recorded incomplete), another account never counts, and with the switch off nothing changes. The SQL itself (real tables, the restricted role and a role that bypasses row security, timings) runs in
lio_memory_mask_pg.py."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import itertools
import json
import logging
import os
import random
import re
import unittest
from types import SimpleNamespace
from unittest import mock

from cj_api import lio_memory_mask as m
from cj_memory.given import GIVEN_EFFECT, item_digest
from cj_message.lio_context_given import CONTEXT_EFFECT, message_digest

A, B = 'scope-account-a', 'scope-account-b'
T0 = datetime(2026, 12, 1, 2, 0, tzinfo=timezone.utc)
NOW = 'run-now'


def at(minutes):
    return T0 + timedelta(minutes=minutes)


class Message:
    """One receipt of an account: its conversation, sequence and the time the worker took it (None: not taken)."""

    def __init__(self, mid, conversation, sequence, taken, *, scope=A, generation='g', run=None):
        self.scope, self.mid, self.conversation, self.generation = scope, mid, conversation, generation
        self.sequence, self.taken, self.run = sequence, taken, run or 'run-' + mid
        self.raw = None
        self.sha = sha256(mid.encode()).hexdigest()

    def ref(self):
        return dict(conversation_id=self.conversation, generation=self.generation, message_id=self.mid,
                    sequence=self.sequence, input_sha256=self.sha)


def given(*items, complete=True):
    return GIVEN_EFFECT + json.dumps(dict(complete=complete, item_sha256=[item_digest(i) for i in items]),
                                     separators=(',', ':'), sort_keys=True)


def seen(*mids, replies=(), memory=False, complete=True, derived=False):
    return CONTEXT_EFFECT + json.dumps(dict(memory=memory, originals=sorted(message_digest(x) for x in mids),
                                            replies=sorted(message_digest(x) for x in replies), derived=derived,
                                            trips=[], drafts=[], complete=complete),
                                       separators=(',', ':'), sort_keys=True)


class AccountDb:
    """Several accounts' rows. Every statement is answered from its own parameters only (like a role that bypasses row
    security): an account's rows come back only when the statement asks for that account's scope or scope digest."""

    def __init__(self, messages=(), *, items=None, actions=(), fenced=(), origins=(), records=None, epoch=3, rng=None):
        self.messages, self.items, self.actions = list(messages), dict(items or {}), list(actions)
        self.fenced = [(sha256(msg.scope.encode()).hexdigest(), m.ref_digest(msg.ref())) for msg in fenced]
        self.origins, self.records, self.epoch, self.rng = list(origins), dict(records or {}), epoch, rng
        self.statements = []

    @contextmanager
    def connect(self, scope):
        yield self

    def execute(self, sql, params=None):
        self.statements.append((sql, params))
        rows = self._rows(sql, params)
        if self.rng is not None:
            self.rng.shuffle(rows)
        return SimpleNamespace(fetchone=lambda: rows[0] if rows else None, fetchall=lambda: rows)

    def _stopped(self, scope, item):
        return self.items.get((scope, item)) in ('disabled', 'withdrawn')

    def _rows(self, sql, params):
        if sql.startswith('SELECT epoch FROM cj_memory_scope WHERE scope=%s'):
            return [(self.epoch,)]
        if sql == m._RECEIPTS:
            scope, run, limit = params
            return [(x.mid, x.conversation, x.generation, x.sequence, x.sha, x.taken) for x in self.messages
                    if x.scope == scope and x.run != run][:limit]
        if sql.startswith('SELECT reference_sha256 FROM cj_memory_erasure_fence WHERE scope_digest=%s'):
            return [(ref,) for digest, ref in self.fenced if digest == params[0]]
        if sql.startswith("SELECT item_id FROM cj_memory_item WHERE scope=%s AND status='active'"):
            return [(item,) for (scope, item), status in self.items.items() if scope == params[0] and status == 'active']
        if 'FROM cj_memory_history_origin o JOIN cj_memory_item i USING(scope,item_id) WHERE o.scope=%s' in sql:
            return [(json.dumps([x.ref() for x in refs]),) for scope, item, refs in self.origins
                    if scope == params[0] and self._stopped(scope, item)]
        if sql.startswith('SELECT EXISTS'):
            scope, digest = params['scope'], params['digest']
            return [(any(s == scope and status in ('disabled', 'withdrawn') for (s, _), status in self.items.items())
                     or any(s == scope for s, _ in self.actions) or any(d == digest for d, _ in self.fenced),)]
        if sql.startswith('SELECT message_id,conversation_id,input_sha256,raw_input FROM cj_message_receipt'):
            messages = self.conversation(*params[:4]) if 'sequence<%s' in sql else self.messages
            return [(x.mid, x.conversation, x.sha, x.raw) for x in messages
                    if x.scope == params[0] and x.mid in params[-1] and x.raw is not None]
        if sql == m._RECORDS:
            scope, run = params[:2]
            runs = {x.mid: x.run for x in self.messages if x.scope == scope}
            return [(mid, value) for (s, mid), values in self.records.items() if s == scope and runs.get(mid, run) != run
                    for value in values]
        # Past MAX_SCAN (B1 of #3023): the statements before #3016, of one conversation.
        if sql.startswith('SELECT message_id,sequence,input_sha256 FROM cj_message_receipt WHERE scope=%s '
                          'AND conversation_id=%s AND generation=%s AND sequence<%s'):
            return [(x.mid, x.sequence, x.sha) for x in self.conversation(*params)]
        if sql.startswith('SELECT m.message_id,e.value FROM cj_message_receipt m JOIN cj_run_event e USING(scope,run_id) '
                          'WHERE m.scope=%s AND m.conversation_id=%s AND m.generation=%s AND m.sequence<%s '):
            window = None if len(params) == 6 else set(params[4])
            return [(x.mid, value) for x in sorted(self.conversation(*params[:4]), key=lambda x: x.sequence)
                    if window is None or x.mid in window for value in self.records.get((x.scope, x.mid), ())]
        raise AssertionError(sql)

    def conversation(self, scope, conversation, generation, before):
        return [x for x in self.messages if (x.scope, x.conversation, x.generation) == (scope, conversation, generation)
                and x.sequence < before]


def binding(scope=A, conversation='c1', run=NOW):
    return SimpleNamespace(scope=scope, run_id=run, conversation_id=conversation, generation='g', message_sequence=99)


def refs(*messages):
    return [x.ref() for x in messages]


class RepeatedEffects(unittest.TestCase):
    def test_only_identical_effects_share_a_parse_and_only_within_one_read(self):
        messages = [Message(f'm{i}', 'c1', i, at(i)) for i in range(1, 5)]
        records = {(A, msg.mid): [given('pace'), seen(memory=True)] for msg in messages}
        records[A, 'm3'].append(GIVEN_EFFECT + 'invalid')
        records[A, 'm4'] = [given('museums'), given('pace')]
        db = AccountDb(messages, items={(A, 'pace'): 'active', (A, 'museums'): 'withdrawn'}, records=records)
        with mock.patch.object(m, 'parse_given', wraps=m.parse_given) as parse:
            first = m.read_mask(db, binding(), refs(*messages))
            self.assertEqual(first.withheld, {'m3', 'm4'})
            self.assertEqual(parse.call_count, 4)
            db.items[A, 'pace'] = 'disabled'
            db.epoch += 1
            self.assertFalse(m.still_current(db, binding(), first))
            second = m.read_mask(db, binding(), refs(*messages))
            self.assertEqual(second.withheld, {'m1', 'm2', 'm3', 'm4'})
            self.assertEqual(parse.call_count, 8)

    def test_concurrent_accounts_with_identical_effects_decide_independently(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        messages = [Message(mid, 'c1', i, at(i), scope=scope)
                    for scope in (A, B) for i, mid in enumerate(('m1', 'm2'), 1)]
        db = AccountDb(messages, items={(A, 'pace'): 'active', (B, 'pace'): 'withdrawn'},
                       records={(msg.scope, msg.mid): [given('pace')] for msg in messages})
        both_reading = Barrier(2, timeout=5)
        parse = m.parse_given

        def synchronized(value):
            both_reading.wait()
            return parse(value)

        with mock.patch.object(m, 'parse_given', synchronized), ThreadPoolExecutor(2) as pool:
            a, b = pool.map(lambda scope: m.read_mask(db, binding(scope), refs(*messages[:2])), (A, B))
        self.assertEqual(a.withheld, set())
        self.assertEqual(b.withheld, {'m1', 'm2'})


class AcrossConversations(unittest.TestCase):
    def setUp(self):
        # c2's b1 is taken first; c1 then runs on the one timeline and its records name c2's turns.
        self.b1, self.a1 = Message('b1', 'c2', 1, at(0)), Message('a1', 'c1', 1, at(1))
        self.b2, self.a2, self.a3 = Message('b2', 'c2', 2, at(2)), Message('a2', 'c1', 2, at(3)), Message('a3', 'c1', 3, at(4))
        self.all = [self.b1, self.a1, self.b2, self.a2, self.a3]

    def test_an_erased_original_of_another_conversation_withholds_the_replies_that_saw_it(self):
        db = AccountDb(self.all, fenced=[self.b1], records={
            (A, 'a1'): [seen('b1')],                       # saw the erased original of c2
            (A, 'a2'): [seen('a1')],                       # only a1's own words: fine
            (A, 'a3'): [seen('a1', 'a2', replies=['a1'])],  # saw a1's reply, which may repeat b1
            (A, 'b2'): [seen()]})
        mask = m.read_mask(db, binding(), refs(self.a1, self.a2, self.a3))
        self.assertEqual((mask.dropped, mask.masked, mask.withheld), (frozenset(), frozenset(), {'a1', 'a3'}))
        # c2's own turns, weighed for the same RUN: the erased original is dropped, the reply after it was not given it.
        mask = m.read_mask(db, binding(conversation='c2'), refs(self.b1, self.b2))
        self.assertEqual((mask.dropped, mask.withheld), ({'b1'}, {'b1'}))

    def test_a_stopped_origin_of_another_conversation_withholds_the_replies_that_saw_it(self):
        db = AccountDb(self.all, items={(A, 'x'): 'disabled', (A, 'keep'): 'active'}, origins=[(A, 'x', [self.b1])],
                       records={(A, 'a1'): [given('keep'), seen('b1', memory=True)], (A, 'a2'): [seen('a1')],
                                (A, 'a3'): [seen('a2', replies=['a2'])], (A, 'b2'): [seen()]})
        mask = m.read_mask(db, binding(), refs(self.b1, self.a1, self.b2, self.a2, self.a3))
        self.assertEqual((mask.masked, mask.withheld), ({'b1'}, {'b1', 'a1'}))
        # The same rows under the item still active: nothing withheld.
        db.items[A, 'x'] = 'active'
        self.assertEqual(m.read_mask(db, binding(), refs(*self.all)).withheld, frozenset())

    def test_the_spread_crosses_conversations_whatever_the_order_of_the_rows(self):
        # One loop: every turn has the same time. e3 (c3) saw d2's reply (c2), which saw a1's reply (c1), which saw the
        # erased x0 (c4). f4 saw only e3's original text.
        rows = [Message('x0', 'c4', 1, at(0)), Message('a1', 'c1', 1, at(0)), Message('d2', 'c2', 1, at(0)),
                Message('e3', 'c3', 1, at(0)), Message('f4', 'c4', 2, at(0))]
        records = {(A, 'a1'): [seen('x0')], (A, 'd2'): [seen(replies=['a1'])], (A, 'e3'): [seen(replies=['d2'])],
                   (A, 'f4'): [seen('e3')], (A, 'x0'): [seen()]}
        expected = {'x0', 'a1', 'd2', 'e3'}
        for order in itertools.permutations(rows):
            for seed in range(3):
                db = AccountDb(order, fenced=[rows[0]], records=records, rng=random.Random(seed))
                self.assertEqual(m.read_mask(db, binding(), refs(*rows)).withheld, expected, [x.mid for x in order])

    def test_random_accounts_reach_the_same_fixed_point_in_any_order(self):
        rng = random.Random(3016)
        for case in range(300):
            conversations = ['c%d' % i for i in range(rng.randint(1, 4))]
            messages, counters = [], {}
            for i in range(rng.randint(2, 12)):
                conversation = rng.choice(conversations)
                counters[conversation] = counters.get(conversation, 0) + 1
                messages.append(Message('m%d' % i, conversation, counters[conversation], at(i // rng.randint(1, 3))))
            records = {}
            for i, x in enumerate(messages):
                earlier = [y.mid for y in messages[:i]]
                kind = rng.choices(('full', 'none', 'incomplete'), (6, 1, 1))[0]
                shown = rng.sample(earlier, rng.randint(0, len(earlier)))
                said = rng.sample(earlier, rng.randint(0, len(earlier)))
                if kind != 'none':
                    records[A, x.mid] = [seen(*said, replies=shown, complete=kind == 'full', derived=rng.random() < 0.2)]
            stop = rng.choice(messages)
            stops = dict(fenced=[stop]) if rng.random() < 0.5 else dict(items={(A, 'x'): 'disabled'},
                                                                         origins=[(A, 'x', [stop])])
            ids = refs(*messages)
            masks = {m.read_mask(AccountDb(rng.sample(messages, len(messages)), records=records, rng=random.Random(seed),
                                           **stops), binding(), ids).withheld for seed in range(4)}
            self.assertEqual(len(masks), 1, case)
            withheld = masks.pop()
            # A fixed point: every reply with a complete record that saw a withheld reply is withheld too.
            for (_, mid), values in records.items():
                record = json.loads(values[0].removeprefix(CONTEXT_EFFECT))
                if record['complete'] and {message_digest(w) for w in withheld} & set(record['replies']):
                    self.assertIn(mid, withheld, (case, mid))
            self.assertIn(stop.mid, withheld, case)


class UnreadableOrigin(unittest.TestCase):
    def test_an_origin_reference_without_its_conversation_or_generation_gives_none(self):
        # Review of #3023, nit 2: checked while it is read, so it is unreadable (None), never a KeyError.
        a1 = Message('a1', 'c1', 1, at(0))
        for missing in ('conversation_id', 'generation'):
            db = AccountDb([a1], items={(A, 'x'): 'disabled'}, origins=[(A, 'x', [a1])])
            ref = a1.ref()
            del ref[missing]
            db.origins = [(A, 'x', [SimpleNamespace(ref=lambda ref=ref: ref)])]
            with self.assertLogs('cj_usage.audit', logging.INFO) as logs:
                self.assertIsNone(m.read_mask(db, binding(), refs(a1)))
            self.assertEqual(logs.output, ['INFO:cj_usage.audit:LIO_MEMORY_MASK_UNAVAILABLE run_id=run-now error=ValueError'])


class WithoutACompleteRecord(unittest.TestCase):
    """A RUN #2966 recorded incomplete (it saw other conversations) and an old record (no context record) both keep
    the rule before records: from the first stop of its own conversation on (by sequence) and from the time the worker
    took the first stop of any other conversation on."""

    def test_the_account_cutoff_is_the_first_stop_taken_in_another_conversation(self):
        stop = Message('b2', 'c2', 2, at(5))
        a = {name: Message(name, 'c1', i + 1, taken) for i, (name, taken) in enumerate(
            (('before', at(3)), ('same-loop', at(5)), ('after', at(7)), ('recorded', at(8)), ('untaken', None)))}
        db = AccountDb([Message('b1', 'c2', 1, at(1)), stop, *a.values()], items={(A, 'x'): 'withdrawn'},
                       origins=[(A, 'x', [stop])],
                       records={(A, mid): [given(), seen(complete=False)]
                                for mid in ('before', 'same-loop', 'after', 'untaken')} | {(A, 'recorded'): [seen()]})
        mask = m.read_mask(db, binding(), refs(*a.values()))
        self.assertEqual(mask.withheld, {'same-loop', 'after', 'untaken'})
        # The new chain writes no Memory record: an incomplete context record of its own is withheld once the account
        # ever stopped anything, before any cutoff (the rule before records, unchanged).
        db.records[A, 'before'] = [seen(complete=False)]
        self.assertEqual(m.read_mask(db, binding(), refs(*a.values())).withheld, {'before', 'same-loop', 'after', 'untaken'})
        db.records[A, 'before'] = [given(), seen(complete=False)]
        # A stop whose time is not known (its message not taken) reaches every reply without a record elsewhere.
        stop.taken = None
        self.assertEqual(m.read_mask(db, binding(), refs(*a.values())).withheld, {'before', 'same-loop', 'after', 'untaken'})

    def test_an_old_record_keeps_its_own_conversation_cutoff_and_gets_the_account_one_too(self):
        # Old chain: a Memory record and no context record. o1 comes before c1's own origin (o3) but after c2's
        # erased original: withheld now (stricter); o0 comes before both: used.
        erased = Message('b1', 'c2', 1, at(2))
        o = [Message('o%d' % i, 'c1', i + 1, at(i * 2)) for i in range(4)]
        db = AccountDb([erased, *o], items={(A, 'keep'): 'active', (A, 'x'): 'disabled'}, fenced=[erased],
                       origins=[(A, 'x', [o[3]])], records={(A, x.mid): [given('keep')] for x in o})
        self.assertEqual(m.read_mask(db, binding(), refs(*o)).withheld, {'o1', 'o2', 'o3'})
        # Without the other conversation's erasure only c1's own cutoff (o3) is left.
        db.fenced = []
        self.assertEqual(m.read_mask(db, binding(), refs(*o)).withheld, {'o3'})


class ScanLimit(unittest.TestCase):
    """B1 of #3023 (总控 1014): past MAX_SCAN the account is not read again; each conversation is weighed on its own as
    before #3016. Erased originals are still dropped (never handed to the publication fence), stopped origins masked."""

    def setUp(self):
        self.original = m.MAX_SCAN
        self.addCleanup(setattr, m, 'MAX_SCAN', self.original)
        self.messages = [Message('a%d' % i, 'c1', i, at(i)) for i in range(1, 4)] + \
                        [Message('b%d' % i, 'c2', i, at(i)) for i in range(1, 4)]

    def test_the_limit_counts_the_whole_account_and_past_it_weighs_one_conversation(self):
        current = Message('a4', 'c1', 4, at(9), run=NOW)
        db = AccountDb([*self.messages, current], fenced=[self.messages[0]], items={(A, 'x'): 'disabled'},
                       origins=[(A, 'x', [self.messages[1]])], records={(A, x.mid): [seen()] for x in self.messages})
        m.MAX_SCAN = 6     # every conversation is under it, the account is at it; the current message does not count
        account = m.read_mask(db, binding(), refs(*self.messages[:3]))
        self.assertEqual((account.dropped, account.masked, account.withheld, account.within_conversation),
                         ({'a1'}, {'a2'}, {'a1', 'a2'}, False))
        m.MAX_SCAN = 5
        db.statements.clear()
        with self.assertLogs('cj_usage.audit', logging.INFO) as logs:
            mask = m.read_mask(db, binding(), refs(*self.messages[:3]))
        self.assertEqual(logs.output, ['INFO:cj_usage.audit:LIO_MEMORY_MASK_WITHIN_CONVERSATION run_id=run-now reason=scan_limit'])
        # The same here: the erased original dropped, the origin masked, the reply after the cutoff kept (its record
        # names c1's own messages only), and the mask marked.
        self.assertEqual((mask.dropped, mask.masked, mask.withheld, mask.within_conversation),
                         ({'a1'}, {'a2'}, {'a1', 'a2'}, True))
        # One row past the limit is read once; after it only c1's own messages, never the account again.
        self.assertEqual([(sql, params) for sql, params in db.statements if sql in (m._RECEIPTS, m._RECORDS)],
                         [(m._RECEIPTS, (A, NOW, 6))])
        for sql, params in db.statements:
            if 'cj_message_receipt' in sql and sql != m._RECEIPTS:
                self.assertEqual(params[:3], (A, 'c1', 'g'), sql)

    def test_past_the_limit_the_result_is_the_one_before_3016(self):
        # Before #3016 a conversation of more than MAX_SCAN messages kept the old rule for the window only; under it,
        # every earlier record of the conversation counts. Both, now when the account is past MAX_SCAN.
        current = Message('a4', 'c1', 4, at(9), run=NOW)
        db = AccountDb([*self.messages, current], items={(A, 'x'): 'disabled'}, origins=[(A, 'x', [self.messages[1]])],
                       records={(A, 'a1'): [given(), seen()], (A, 'a2'): [given(), seen('a1')],
                                (A, 'a3'): [given(), seen('a1', replies=['a2'])]})
        m.MAX_SCAN = 4     # c1 (3 earlier messages) is under it: its records count; a3 saw a2's withheld reply
        self.assertEqual(m.read_mask(db, binding(), refs(*self.messages[:3])).withheld, {'a2', 'a3'})
        m.MAX_SCAN = 2     # c1 too is past it: the window's Memory records and c1's cutoff (a2) only
        self.assertEqual(m.read_mask(db, binding(), refs(*self.messages[:3])).withheld, {'a2', 'a3'})
        db.records[A, 'a3'] = [given(), seen('a1')]
        m.MAX_SCAN = 4
        self.assertEqual(m.read_mask(db, binding(), refs(*self.messages[:3])).withheld, {'a2'})

    def test_past_the_limit_a_record_naming_another_conversation_is_not_trusted(self):
        # c2's b1 is erased; a1 (c1) saw b1's words, a2 saw a1's original only, a3 saw b2's reply. Weighed within c1
        # nothing tells whether b1 was erased or b2's reply withheld, so a1's and a3's records are read as incomplete
        # (as #2966 wrote them before #3016): the account stopped something, so the rule before records holds them.
        current = Message('a4', 'c1', 4, at(9), run=NOW)
        db = AccountDb([*self.messages, current], fenced=[self.messages[3]],
                       records={(A, 'a1'): [seen('b1')], (A, 'a2'): [seen('a1')], (A, 'a3'): [seen(replies=['b2'])],
                                (A, 'b2'): [seen()]})
        m.MAX_SCAN = 6
        self.assertEqual(m.read_mask(db, binding(), refs(*self.messages[:3])).withheld, {'a1'})   # the account: exact
        m.MAX_SCAN = 5
        mask = m.read_mask(db, binding(), refs(*self.messages[:3]))
        self.assertEqual((mask.withheld, mask.within_conversation), ({'a1', 'a3'}, True))
        # c2's own turns, for the same RUN: the erased original is dropped all the same (b3 has no record at all).
        mask = m.read_mask(db, binding(conversation='c2'), refs(*self.messages[3:]))
        self.assertEqual((mask.dropped, mask.withheld), ({'b1'}, {'b1', 'b3'}))

    def test_past_the_limit_the_new_chain_masks_each_conversation_and_records_the_run_incomplete(self):
        from cj_api import lio_harness_host as host
        from cj_api import lio_state
        from cj_api.lio_harness.history import Turn
        db = AccountDb(self.messages, fenced=[self.messages[3]], items={(A, 'x'): 'disabled'})
        turns = tuple(Turn(x.conversation, x.generation, x.sequence, x.mid, x.run, x.sha, x.taken, 'text', 'completed',
                           'reply') for x in self.messages if x.mid != 'b1')
        with mock.patch.dict(os.environ, {'CJ_LIO_MEMORY_MASK': 'on'}):
            token = host._LOADING.set((binding(), 'en'))
            try:
                m.MAX_SCAN = 6
                account = host.memory_masker(db, A, turns)
                m.MAX_SCAN = 5
                within = host.memory_masker(db, A, turns)
            finally:
                host._LOADING.reset(token)
        self.assertNotIsInstance(account, lio_state.WithinConversation)
        self.assertIsInstance(within, lio_state.WithinConversation)
        # No record and the account stopped something: every reply withheld, every original still handed over.
        self.assertEqual([(t.message_id, t.reply) for t in within], [(t.message_id, None) for t in turns])


class AnotherAccount(unittest.TestCase):
    """Total isolation: account B uses the very same message ids, conversations, sequences and inputs as A (so the same
    fence digests and message digests); its stops, erasures and records never reach A, and A's never reach B."""

    def rows(self, scope):
        return [Message('a%d' % i, 'c1', i, at(i), scope=scope) for i in range(1, 4)] + \
               [Message('b%d' % i, 'c2', i, at(i + 3), scope=scope) for i in range(1, 3)]

    def records(self, scope):
        # a1: no record at all, a2: incomplete, a3 saw b1's words and a1's reply, b1: given 'x', b2 saw a3's reply.
        return {(scope, 'a2'): [seen(complete=False)], (scope, 'a3'): [given(), seen('b1', replies=['a1'])],
                (scope, 'b1'): [given('x'), seen()], (scope, 'b2'): [given(), seen(replies=['a3'])]}

    def test_another_accounts_stops_and_records_never_reach_this_one(self):
        a, b = self.rows(A), self.rows(B)
        only_a = AccountDb(a, items={(A, 'x'): 'active'}, records=self.records(A))
        alone = m.read_mask(only_a, binding(), refs(*a))
        self.assertEqual((alone.dropped, alone.masked, alone.withheld), (frozenset(), frozenset(), frozenset()))
        # B paused and withdrew, erased its b1 and a1 (the same references as A's), stopped x with origin a2.
        both = AccountDb([*a, *b], items={(A, 'x'): 'active', (B, 'x'): 'withdrawn'}, actions=[(B, 'pause')],
                         fenced=[b[0], b[3]], origins=[(B, 'x', [b[1]])], records=self.records(A) | self.records(B))
        mask = m.read_mask(both, binding(), refs(*a))
        self.assertEqual(mask, alone)
        # Every statement asked for A's own scope or scope digest, and never for B's.
        digest_a, digest_b = sha256(A.encode()).hexdigest(), sha256(B.encode()).hexdigest()
        for sql, params in both.statements:
            values = set(params.values()) if isinstance(params, dict) else set(params or ())
            self.assertTrue(values & {A, digest_a}, sql)
            self.assertFalse(values & {B, digest_b}, sql)
        # And B's own decision, from the same rows, is B's alone.
        mask_b = m.read_mask(both, binding(scope=B), refs(*b))
        self.assertEqual((mask_b.dropped, mask_b.masked), ({'a1', 'b1'}, {'a2'}))
        self.assertEqual(mask_b.withheld, {'a1', 'a2', 'a3', 'b1', 'b2'})

    def test_this_accounts_own_stop_is_weighed_and_still_not_anothers(self):
        a, b = self.rows(A), self.rows(B)
        db = AccountDb([*a, *b], items={(A, 'x'): 'disabled', (B, 'x'): 'active'}, fenced=[a[3]],
                       records=self.records(A) | self.records(B))
        mask = m.read_mask(db, binding(), refs(*a))
        # A: b1 erased and given x; a3 saw b1; b2 saw a3's reply; a1 (no record) and a2 (incomplete, no Memory record):
        # A stopped something, so the rule before records.
        self.assertEqual((mask.dropped, mask.withheld), ({'b1'}, {'a1', 'a2', 'a3', 'b1', 'b2'}))
        self.assertEqual(m.read_mask(db, binding(scope=B), refs(*b)).withheld, frozenset())

    def test_every_statement_names_the_scope(self):
        for sql in (m._RECEIPTS, m._RECORDS):
            self.assertRegex(sql, r'WHERE m\.scope=%s')
            joins = re.findall(r'JOIN cj_\w+ \w+ (?:USING\([^)]*\)|ON [^W]*)', sql)
            self.assertEqual(len(joins), 1, sql)
            self.assertIn('scope', joins[0])


class SwitchOff(unittest.TestCase):
    """CJ_LIO_MEMORY_MASK off (the default): read_mask is never called, so nothing here changes anything."""

    def test_no_caller_reads_the_mask_with_the_switch_off(self):
        from cj_api import lio_harness_host as host
        from cj_api import lio_state
        from cj_api.local_lio_national import NationalLioPlanning
        from test_lio_state import FakeDatabase, Row, ask, chat
        rows = chat(Row('m1', at(0), 'Here'), Row('b2', at(1), 'There', conversation='c2', sequence=1))
        with mock.patch.dict(os.environ, {'CJ_LIO_MEMORY_MASK': 'off'}), \
                mock.patch.object(m, 'read_mask', side_effect=AssertionError('read_mask called')):
            token = host._LOADING.set((binding(), 'en'))
            try:
                masked = lio_state.HarnessState(FakeDatabase(rows), masker=host.memory_masker).load(ask('m9'))
            finally:
                host._LOADING.reset(token)
            plain = lio_state.HarnessState(FakeDatabase(rows)).load(ask('m9'))
            self.assertEqual(masked, plain)
            planning = object.__new__(NationalLioPlanning)
            planning.database = None
            rows_in, previous = [('m1', 1, None, '0' * 64, None, None)], {'status': 'discussion'}
            self.assertEqual(planning._without_erased(binding(), rows_in, previous), (rows_in, previous))


class OneTimeline(unittest.TestCase):
    def test_a_run_handed_another_conversation_gets_a_complete_record(self):
        from cj_api import lio_state
        from cj_message.lio_context_given import begin, forget, parse_context, take
        from test_lio_state import FakeDatabase, Row, ask, chat
        rows = chat(Row('m1', at(0), 'Here'), Row('b2', at(1), 'There', conversation='c2', sequence=1))
        forget('run-m9')
        begin('run-m9')
        lio_state.HarnessState(FakeDatabase(rows)).load(ask('m9'))
        record = parse_context(take('run-m9', memory=False))
        self.assertIsNotNone(record)
        both = {message_digest('m1'), message_digest('b2')}
        self.assertEqual((record.originals, record.replies, record.derived), (both, both, False))

    def test_past_the_scan_limit_a_run_handed_another_conversation_is_recorded_incomplete(self):
        # B1 of #3023: a masker that weighed each conversation on its own (WithinConversation) cannot vouch for what
        # the RUN saw of another conversation; within its own conversation only, the record stays complete.
        from cj_api import lio_state
        from cj_message.lio_context_given import begin, forget, parse_context, take
        from test_lio_state import FakeDatabase, Row, ask, chat
        within = lambda db, scope, turns: lio_state.WithinConversation(turns)
        cases = ((chat(Row('m1', at(0), 'Here'), Row('b2', at(1), 'There', conversation='c2', sequence=1)), within, False),
                 (chat(Row('m1', at(0), 'Here')), within, True),
                 (chat(Row('m1', at(0), 'Here'), Row('b2', at(1), 'There', conversation='c2', sequence=1)),
                  lambda db, scope, turns: tuple(turns), True))
        for rows, masker, complete in cases:
            forget('run-m9')
            begin('run-m9')
            lio_state.HarnessState(FakeDatabase(rows, clear=False), masker=masker).load(ask('m9'))
            value = take('run-m9', memory=False)
            self.assertIn('"complete":%s' % ('true' if complete else 'false'), value)
            self.assertIs(parse_context(value) is not None, complete)


if __name__ == '__main__':
    unittest.main()
