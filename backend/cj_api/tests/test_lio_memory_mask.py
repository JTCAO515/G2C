"""P-3 (#2643, CJ_LIO_MEMORY_MASK): stopping one Memory item withholds only what could carry it."""
import json
import unittest
from contextlib import contextmanager
from hashlib import sha256
from types import SimpleNamespace

from cj_api import lio_memory_mask as m
from cj_api.lio_dialogue_history import NO_ANSWER, NOT_SHOWN, alternate
from cj_memory.given import GIVEN_EFFECT, item_digest

SCOPE = 'scope-p3'


def ref(mid):
    return dict(conversation_id='c', generation='g', message_id=mid, sequence=int(mid[1:]), input_sha256='0' * 64)


def given(*ids, complete=True):
    return GIVEN_EFFECT + json.dumps(dict(complete=complete, item_sha256=[item_digest(i) for i in ids]),
                                     separators=(',', ':'), sort_keys=True)


class Db:
    """A scope's rows; `execute` answers the mask's own statements by their text."""
    def __init__(self, *, epoch=3, items=None, actions=(), fenced=(), origins=None, records=None, replies=None,
                 receipts=(), verdicts=()):
        self.epoch, self.items, self.actions, self.fenced = epoch, dict(items or {}), list(actions), set(fenced)
        self.receipts = list(receipts)   # earlier message ids of this conversation, for the fence scan
        self.origins, self.records, self.replies = dict(origins or {}), dict(records or {}), dict(replies or {})
        self.verdicts = list(verdicts)
        self.verdict_ids = []
        self.after_read = None

    @contextmanager
    def connect(self, scope):
        assert scope == SCOPE
        yield self

    def execute(self, sql, params=None):
        rows = self._rows(sql, params)
        return SimpleNamespace(fetchone=lambda: rows[0] if rows else None, fetchall=lambda: rows)

    def _rows(self, sql, params=None):
        if sql.startswith('SELECT epoch'):
            return [(self.epoch,)]
        if 'reference_sha256 FROM cj_memory_erasure_fence' in sql:
            return [(d,) for d in self.fenced]
        if "status='active'" in sql:
            return [(i,) for i, s in self.items.items() if s == 'active']
        if sql.startswith('SELECT m.message_id,m.conversation_id,m.generation,m.sequence,m.input_sha256,r.expires_at'):
            # The account's messages (#3016): here one conversation, taken by the worker in sequence order.
            return [(mid, 'c', 'g', int(mid[1:]), '0' * 64, int(mid[1:])) for mid in self.receipts]
        if sql.startswith('SELECT message_id,sequence,input_sha256 FROM cj_message_receipt'):
            # Past MAX_SCAN (B1 of #3023): the conversation's own messages, as before #3016.
            return [(mid, int(mid[1:]), '0' * 64) for mid in self.receipts]
        if sql.startswith('SELECT message_id,conversation_id,input_sha256,raw_input FROM cj_message_receipt'):
            return []  # these fixtures have only metadata, no Lio messages
        if 'origin_refs' in sql:
            return [(json.dumps([ref(mid) for mid in mids]),) for item, mids in self.origins.items()
                    if self.items.get(item) in ('disabled', 'withdrawn')]
        if sql.startswith('SELECT EXISTS'):
            stopped = any(s in ('disabled', 'withdrawn') for s in self.items.values())
            return [(stopped or bool(self.actions) or bool(self.fenced),)]
        if "e.kind='effect_committed'" in sql:
            return [(mid, value) for mid, values in self.records.items() for value in values]
        if "e.kind='text_delta'" in sql:
            rows = [(mid, text) for mid, text in self.replies.items()]
            if self.after_read is not None:
                self.after_read()
            return rows
        if sql.startswith('WITH verdicts'):
            self.verdict_ids.append(list(params['ids']))
            allowed = set(params['ids'])
            return [row for row in self.verdicts if row[0] in allowed]
        raise AssertionError(sql)


BINDING = SimpleNamespace(scope=SCOPE, run_id='r-now', conversation_id='c', generation='g', message_sequence=9)
REFS = [ref('m1'), ref('m2'), ref('m3'), ref('m4')]
IDS = ['m1', 'm2', 'm3', 'm4']


class Decision(unittest.TestCase):
    def test_withholds_only_replies_given_a_stopped_item(self):
        db = Db(items={'keep': 'active', 'stop': 'withdrawn'}, actions=['pause'],
                records={'m1': [given('keep')], 'm2': [given('stop', 'keep')], 'm3': [given()]})
        mask = m.read_mask(db, BINDING, REFS)
        self.assertEqual(mask.withheld, {'m2', 'm4'})   # m4 has no record: the old rule (the account stopped something)
        self.assertEqual((mask.dropped, mask.masked, mask.epoch), (frozenset(), frozenset(), 3))

    def test_no_record_and_nothing_ever_stopped_keeps_every_reply(self):
        mask = m.read_mask(Db(items={'keep': 'active'}), BINDING, REFS)
        self.assertEqual(mask.withheld, frozenset())

    def test_erased_then_another_stopped_compares_the_same_digest(self):
        # 'gone' was erased (its row is deleted; the fence holds its digest), then 'later' was stopped. A reply given
        # 'gone' stays withheld, one given only 'keep' is used, one given 'later' is withheld: same hash both sides.
        fence = sha256(b'gone').hexdigest()
        db = Db(items={'keep': 'active', 'later': 'disabled'}, fenced={fence},
                records={'m1': [given('gone')], 'm2': [given('keep')], 'm3': [given('later')], 'm4': [given('keep')]})
        self.assertEqual(item_digest('gone'), fence)
        mask = m.read_mask(db, BINDING, REFS)
        self.assertEqual(mask.withheld, {'m1', 'm3'})
        db.items['keep2'] = 'active'
        self.assertEqual(m.read_mask(db, BINDING, REFS).withheld, {'m1', 'm3'})

    def test_an_item_with_the_same_id_saved_again_is_not_confused_with_a_stopped_one(self):
        db = Db(items={'a': 'active', 'b': 'withdrawn'}, records={'m1': [given('a')], 'm2': [given('b')]})
        self.assertEqual(m.read_mask(db, BINDING, REFS[:2]).withheld, {'m2'})

    def test_incomplete_or_unreadable_record_falls_back_to_the_old_rule(self):
        db = Db(items={'a': 'active', 'b': 'withdrawn'},
                records={'m1': [given('a', complete=False)], 'm2': [GIVEN_EFFECT + 'x'], 'm3': [given('a')]})
        self.assertEqual(m.read_mask(db, BINDING, REFS[:3]).withheld, {'m1', 'm2'})

    def test_every_record_of_a_run_counts(self):
        db = Db(items={'a': 'active', 'b': 'withdrawn'}, records={'m1': [given('b'), given('a')], 'm2': [given('a'), given('a')],
                                                                 'm3': [given('a'), GIVEN_EFFECT + 'x']})
        self.assertEqual(m.read_mask(db, BINDING, REFS[:3]).withheld, {'m1', 'm3'})

    def test_fenced_original_is_dropped_and_origin_of_stopped_item_masked(self):
        db = Db(items={'a': 'active', 'b': 'withdrawn'}, fenced={m.ref_digest(ref('m1'))}, origins={'b': ['m2', 'm1']},
                records={mid: [given('a')] for mid in IDS}, receipts=IDS)
        mask = m.read_mask(db, BINDING, REFS)
        self.assertEqual((mask.dropped, mask.masked), ({'m1'}, {'m2'}))
        # Review of #2726: every later reply may repeat the erased or stopped words, whatever Memory it was given.
        self.assertEqual(mask.withheld, {'m1', 'm2', 'm3', 'm4'})
        texts, refs = m.apply_to_originals(mask, ('t1', 't2', 't3', 't4', 'now'), REFS, 'zh')
        self.assertEqual(texts, (m.PLACEHOLDER['zh'], 't3', 't4', 'now'))
        self.assertEqual([r['message_id'] for r in refs], ['m2', 'm3', 'm4'])
        self.assertEqual(m.apply_to_originals(mask, ('t1', 't2', 't3', 't4', 'now'), REFS, 'en')[0][0], m.PLACEHOLDER['en'])

    def test_a_reply_after_a_stopped_origin_is_withheld_even_given_only_active_memory(self):
        # M2 says "no spicy food"; R3 (given nothing) answers "since you avoid spicy food ..."; X is then saved from M2
        # and stopped. R3 must not reach the model; R1, before the origin, may.
        db = Db(items={'keep': 'active', 'x': 'disabled'}, origins={'x': ['m2']},
                records={'m1': [given('keep')], 'm2': [given()], 'm3': [given()], 'm4': [given('keep')]})
        mask = m.read_mask(db, BINDING, REFS)
        self.assertEqual((mask.masked, mask.withheld), ({'m2'}, {'m2', 'm3', 'm4'}))

    def test_an_origin_or_erased_original_before_the_window_still_counts(self):
        window = REFS[2:]                                   # m3, m4 only; the origin m1 slid out
        db = Db(items={'keep': 'active', 'x': 'withdrawn'}, origins={'x': ['m1']},
                records={mid: [given('keep')] for mid in IDS})
        self.assertEqual(m.read_mask(db, BINDING, window).withheld, {'m3', 'm4'})
        erased = Db(items={'keep': 'active'}, fenced={m.ref_digest(ref('m1'))}, receipts=IDS,
                    records={mid: [given('keep')] for mid in IDS})
        mask = m.read_mask(erased, BINDING, window)
        self.assertEqual((mask.dropped, mask.withheld), (frozenset(), {'m3', 'm4'}))
        # #3016 停点 6 总控 1004 批准: an origin outside the binding's conversation now reaches these replies
        # without a context record (was: frozenset()): read_mask weighs the whole account (both cutoffs).
        other = Db(items={'keep': 'active', 'x': 'withdrawn'}, origins={'x': ['m1']},
                   records={mid: [given('keep')] for mid in IDS})
        self.assertEqual(m.read_mask(other, SimpleNamespace(**dict(vars(BINDING), generation='g2')), window).withheld,
                         {'m3', 'm4'})

    def test_a_failed_read_gives_none(self):
        from psycopg import OperationalError
        class Broken(Db):
            def _rows(self, sql, params=None):
                raise OperationalError('down')
        self.assertIsNone(m.read_mask(Broken(), BINDING, REFS))


class Replies(unittest.TestCase):
    def test_withheld_replies_are_answered_but_not_shown(self):
        db = Db(items={'a': 'active', 'b': 'withdrawn'}, records={'m1': [given('a')], 'm2': [given('b')], 'm3': [given('a')]},
                replies={'m1': 'reply one', 'm2': 'reply two'})
        mask = m.read_mask(db, BINDING, REFS[:3])
        replies, answered = m.masked_replies(db, BINDING, mask, ['m1', 'm2', 'm3'])
        self.assertEqual((replies, answered), ({'m1': 'reply one'}, {'m2'}))
        messages = alternate([], ('o1', 'o2', 'o3', 'now'), REFS[:3], replies, answered, 'en')
        self.assertEqual([x['content'] for x in messages if x['role'] == 'assistant'],
                         ['reply one', NOT_SHOWN['en'], NO_ANSWER['en']])

    def test_a_stop_committed_meanwhile_gives_none(self):
        db = Db(items={'a': 'active'}, records={'m1': [given('a')]}, replies={'m1': 'reply one'})
        mask = m.read_mask(db, BINDING, REFS[:1])
        def stop():
            db.epoch += 1
        db.after_read = stop
        self.assertIsNone(m.masked_replies(db, BINDING, mask, ['m1']))

    def test_save_proof_matches_display_and_skips_withheld_messages(self):
        import os
        from unittest.mock import patch
        from cj_api.lio_dialogue_history import read_answers
        from cj_api.lio_dialogue_routes import _message
        from cj_message import lio_memory_save_proof as proof
        q1 = 'Is my museum preference saved?'
        r1 = 'Sure. Your museum preference is now saved. Try the Capital Museum.'
        body = json.dumps(dict(version='MESSAGE-draft.1', conversation_id='c', message_id='m1', text=q1,
                               trip_id=None, creation_intent='none')).encode()
        with patch.dict(os.environ, {'CJ_LIO_MEMORY_SAVE_PROOF': 'on'}):
            effect = proof.unproved_effect(r1, 'saved', ())
        expected = _message(SimpleNamespace(message_id='m1', text=q1, locale='en'),
                            SimpleNamespace(status='completed', text=r1, effects=(effect,),
                                            draft_outcome=None))['answer']
        self.assertNotIn('Your museum preference is now saved', expected)
        verdict = ('m1', 'c', sha256(body).hexdigest(), body, 'en', effect)
        db = Db(items={'a': 'active', 'b': 'withdrawn'},
                records={'m1': [given('a')], 'm2': [given('b')]},
                replies={'m1': r1, 'm2': 'Your museum preference is now saved.'},
                verdicts=[verdict])
        mask = m.read_mask(db, BINDING, REFS[:2])
        for switch in ('on', 'off'):
            with self.subTest(switch=switch), patch.dict(os.environ, {'CJ_LIO_MEMORY_SAVE_PROOF': switch}):
                db.verdict_ids.clear()
                replies, answered = read_answers(db, BINDING, ['m1', 'm2'], mask=mask)
                self.assertEqual((replies, answered), ({'m1': expected}, {'m2'}))
                self.assertEqual(db.verdict_ids, [['m1']])   # m2 is withheld: verdict/raw_input never queried

        # Without effect, text is untouched byte-for-byte.
        raw_db = Db(items={'a': 'active'}, records={'m1': [given('a')]}, replies={'m1': '  raw reply  '})
        raw_mask = m.read_mask(raw_db, BINDING, REFS[:1])
        self.assertEqual(read_answers(raw_db, BINDING, ['m1'], mask=raw_mask), ({'m1': '  raw reply  '}, set()))



def seen(*mids, replies=(), memory=False, complete=True, derived=False):
    """A lio_context_given record: these originals and replies were given as text (derived: a Trip, draft, NEEDS or
    stored profile too)."""
    from cj_message.lio_context_given import CONTEXT_EFFECT, message_digest
    return CONTEXT_EFFECT + json.dumps(dict(memory=memory, originals=sorted(message_digest(x) for x in mids),
                                            replies=sorted(message_digest(x) for x in replies), derived=derived,
                                            trips=[], drafts=[], complete=complete),
                                       separators=(',', ':'), sort_keys=True)


def numbered(n):
    return ['m%d' % i for i in range(1, n + 1)]


class ContextRecords(unittest.TestCase):
    """P-3 follow-up (#2643): with a record of what each reply really saw, only what saw a stopped or erased original
    (or a reply that did) is withheld; without one, the reply keeps the old rule on its own."""

    def test_a_reply_written_after_the_stop_saw_the_placeholder_and_is_used_again(self):
        # m2 is the origin of x. R3 was written before the stop and saw m2's words; R4 after it, seeing the placeholder.
        db = Db(items={'x': 'disabled'}, origins={'x': ['m2']}, receipts=IDS,
                records={'m1': [given(), seen()], 'm2': [given(), seen('m1')], 'm3': [given(), seen('m1', 'm2')],
                         'm4': [given(), seen('m1', 'm3')]})
        mask = m.read_mask(db, BINDING, REFS)
        self.assertEqual((mask.masked, mask.withheld), ({'m2'}, {'m2', 'm3'}))
        # The old rule (no context records) withholds every reply from m2 on, forever.
        old = Db(items={'x': 'disabled'}, origins={'x': ['m2']}, receipts=IDS,
                 records={mid: [given()] for mid in IDS})
        self.assertEqual(m.read_mask(old, BINDING, REFS).withheld, {'m2', 'm3', 'm4'})

    def test_a_reply_that_never_saw_the_erased_original_is_used(self):
        ids = numbered(8)
        refs = [ref(x) for x in ids]
        db = Db(items={'keep': 'active'}, fenced={m.ref_digest(ref('m1'))}, receipts=ids,
                records={'m2': [given('keep'), seen('m1')], 'm3': [given('keep'), seen('m2')],
                         **{x: [given('keep'), seen(*ids[max(0, int(x[1:]) - 3):int(x[1:]) - 1])] for x in ids[3:]}})
        mask = m.read_mask(db, SimpleNamespace(**dict(vars(BINDING), message_sequence=9)), refs)
        # m1 dropped; m2 saw it; m3 saw nothing bad (only m2's original text, which is fine); m4.. saw m2/m3 originals.
        self.assertEqual((mask.dropped, mask.withheld), ({'m1'}, {'m1', 'm2'}))

    def test_a_reply_that_saw_a_withheld_reply_is_withheld(self):
        db = Db(items={'x': 'withdrawn'}, origins={'x': ['m1']}, receipts=IDS,
                records={'m1': [given(), seen()], 'm2': [given(), seen('m1')], 'm3': [given(), seen(replies=['m2'])],
                         'm4': [given(), seen(replies=['m3'])]})
        self.assertEqual(m.read_mask(db, BINDING, REFS).withheld, {'m1', 'm2', 'm3', 'm4'})
        # The chain is followed outside the window too.
        self.assertEqual(m.read_mask(db, BINDING, REFS[3:]).withheld, {'m4'})

    def test_a_reply_that_repeated_a_stopped_item_taints_the_replies_that_saw_it(self):
        # Stricter than before: R1 was given the stopped item, R2 (given nothing) saw R1's text.
        db = Db(items={'x': 'disabled'}, receipts=IDS,
                records={'m1': [given('x'), seen(memory=True)], 'm2': [given(), seen('m1', replies=['m1'])],
                         'm3': [given(), seen('m2')]})
        self.assertEqual(m.read_mask(db, BINDING, REFS[:3]).withheld, {'m1', 'm2'})

    def test_no_memory_run_counts_as_given_none_but_a_missing_record_of_one_that_had_memory_does_not(self):
        db = Db(items={'keep': 'active'}, actions=['pause'], receipts=IDS,
                records={'m1': [seen()], 'm2': [seen(memory=True)], 'm3': [given('keep'), seen(memory=True)]})
        self.assertEqual(m.read_mask(db, BINDING, REFS[:3]).withheld, {'m2'})

    def test_the_reply_to_a_stopped_or_erased_original_itself_stays_withheld(self):
        db = Db(items={'x': 'disabled'}, origins={'x': ['m3']}, receipts=IDS,
                records={x: [given(), seen()] for x in IDS})
        mask = m.read_mask(db, BINDING, REFS)
        self.assertEqual((mask.masked, mask.withheld), ({'m3'}, {'m3'}))

    def test_an_unreadable_or_partial_record_keeps_the_old_rule_for_that_reply_only(self):
        from cj_message.lio_context_given import CONTEXT_EFFECT
        db = Db(items={'x': 'disabled'}, origins={'x': ['m1']}, receipts=IDS,
                records={'m1': [given(), seen()], 'm2': [given(), CONTEXT_EFFECT + 'x'], 'm3': [given(), seen(complete=False)],
                         'm4': [given(), seen()]})
        self.assertEqual(m.read_mask(db, BINDING, REFS).withheld, {'m1', 'm2', 'm3'})
        # Two records of one RUN: one unreadable makes the RUN have none.
        db.records['m4'] = [given(), seen(), CONTEXT_EFFECT + 'x']
        self.assertEqual(m.read_mask(db, BINDING, REFS).withheld, {'m1', 'm2', 'm3', 'm4'})

    def test_a_conversation_past_the_scan_limit_keeps_the_old_rule(self):
        db = Db(items={'x': 'disabled'}, origins={'x': ['m2']}, receipts=IDS,
                records={x: [given(), seen()] for x in IDS})
        original = m.MAX_SCAN
        try:
            m.MAX_SCAN = 3
            # #3016 停点 6 总控 1004、1014 批准: past MAX_SCAN (now counted over the account) the result is the one
            # before #3016, weighed within this conversation: the very value asserted before (the old rule for the
            # window only), and the Mask says it was weighed so (B1 of #3023).
            self.assertEqual(m.read_mask(db, BINDING, REFS).withheld, {'m2', 'm3', 'm4'})
            mask = m.read_mask(db, BINDING, REFS)
            self.assertEqual((mask.dropped, mask.masked, mask.within_conversation), (frozenset(), {'m2'}, True))
        finally:
            m.MAX_SCAN = original
        self.assertEqual(m.read_mask(db, BINDING, REFS).withheld, {'m2'})


class DerivedData(unittest.TestCase):
    """Reminders 618: a reply that saw a Trip, draft, NEEDS or stored profile keeps the rule before records until R-1a's
    clearing watermark (#2665) lands: the Trip may carry a stopped origin's words, and R-1a may clear the Trip later."""

    def test_a_reply_that_saw_derived_data_after_the_origin_keeps_the_old_rule(self):
        # m1 is the origin; m3 saw only a Trip built from it (no original text): withheld as before.
        db = Db(items={'x': 'disabled'}, origins={'x': ['m1']}, receipts=IDS,
                records={'m1': [given(), seen()], 'm2': [given(), seen()], 'm3': [given(), seen(derived=True)],
                         'm4': [given(), seen()]})
        self.assertEqual(m.read_mask(db, BINDING, REFS).withheld, {'m1', 'm3'})

    def test_derived_data_with_no_memory_run_keeps_the_ever_stopped_rule(self):
        db = Db(items={'keep': 'active'}, actions=['pause'], receipts=IDS,
                records={'m1': [seen()], 'm2': [seen(derived=True)]})
        self.assertEqual(m.read_mask(db, BINDING, REFS[:2]).withheld, {'m2'})

    def test_derived_data_before_the_origin_and_nothing_stopped_is_used(self):
        db = Db(items={'x': 'disabled'}, origins={'x': ['m3']}, receipts=IDS,
                records={'m1': [given(), seen(derived=True)], 'm2': [given(), seen(derived=True)],
                         'm3': [given(), seen()], 'm4': [given(), seen(derived=True)]})
        self.assertEqual(m.read_mask(db, BINDING, REFS).withheld, {'m3', 'm4'})

    def test_a_derived_reply_that_saw_a_withheld_reply_is_withheld_even_before_the_cutoff(self):
        db = Db(items={'x': 'disabled'}, receipts=IDS,
                records={'m1': [given('x'), seen(memory=True)], 'm2': [given(), seen(replies=['m1'], derived=True)]})
        self.assertEqual(m.read_mask(db, BINDING, REFS[:2]).withheld, {'m1', 'm2'})


class NeverLooser(unittest.TestCase):
    """Reminders 608: on the same conversation, every reply that saw a stopped or erased original before the stop (or saw
    a reply that did) is withheld under the new rule, and the new rule withholds nothing the old one used. Reminders
    618: a reply that saw derived data (a Trip that may hold the origin's words) from the origin on is withheld too.
    Red-line review P3: replies without a context record or with an incomplete one get exactly the old rule; a reply
    without a Memory record (no Memory run) is weighed by what it saw, unless it saw derived data (then the old rule,
    which withholds it once the account ever stopped Memory). The new rule withholds more than the old one only where
    a reply saw a reply the old rule withholds."""

    def simulate(self, rng, n, window, origin, stop_after, erase):
        """Messages m1..mn; m<origin> holds a Memory origin (or is erased) and is stopped after message <stop_after>.
        Each reply's record is what the answer context would have shown: the last `window` originals as text (the
        stopped one as a placeholder once stopped), and up to three earlier replies not withheld at that time."""
        ids = numbered(n)
        records, truth, old, saw = {}, set(), {}, {}
        for s in range(1, n + 1):
            stopped = s > stop_after
            earlier = list(range(max(1, s - window), s))
            originals = [i for i in earlier if not (stopped and i == origin)]
            if erase and stopped:
                originals = [i for i in originals if i != origin]
            candidates = [i for i in earlier if not (stopped and ('m%d' % i in truth or i == origin))]
            shown = rng.sample(candidates, min(len(candidates), rng.randint(0, 3)))
            # Reminders 618: some replies also saw a Trip built from earlier messages (perhaps the origin's words).
            derived = rng.random() < 0.3
            context = seen(*('m%d' % i for i in originals), replies=['m%d' % i for i in shown], derived=derived)
            # Red-line review P3: some replies have no context record, an incomplete one, or no Memory record at all
            # (memory=false: no Memory run). The first two keep the rule before records (from the origin on).
            kind = rng.choices(('full', 'missing', 'incomplete', 'no_memory'), (7, 1, 1, 1))[0]
            records['m%d' % s] = dict(
                full=[given(), context], missing=[given()],
                incomplete=[given(), seen(*('m%d' % i for i in originals), replies=['m%d' % i for i in shown],
                                          derived=derived, complete=False)],
                no_memory=[context])[kind]
            # The old rule on the same rows: no Memory record withholds once the account ever stopped Memory.
            old['m%d' % s] = [] if kind == 'no_memory' else [given()]
            saw['m%d' % s] = {'m%d' % i for i in shown}
            if kind in ('missing', 'incomplete'):
                # Nothing (or not all) of what it saw is known: exactly the old rule, from the origin on.
                if s >= origin:
                    truth.add('m%d' % s)
            elif (s == origin or origin in originals or any('m%d' % i in truth for i in shown)
                    or (derived and (s >= origin or kind == 'no_memory'))):
                truth.add('m%d' % s)
        return ids, records, truth, old, saw

    def test_random_conversations(self):
        import random
        rng = random.Random(608)
        for case in range(600):
            n = rng.randint(3, 14)
            window, origin = rng.randint(1, 8), rng.randint(1, n - 1)
            stop_after, erase = rng.randint(origin, n), rng.random() < 0.5
            ids, records, truth, old_records, saw = self.simulate(rng, n, window, origin, stop_after, erase)
            refs = [ref(x) for x in ids]
            binding = SimpleNamespace(**dict(vars(BINDING), message_sequence=n + 1))
            stop = dict(fenced={m.ref_digest(ref('m%d' % origin))}) if erase else dict(
                items={'x': 'disabled'}, origins={'x': ['m%d' % origin]})
            new = m.read_mask(Db(receipts=ids, records=records, **stop), binding, refs)
            old = m.read_mask(Db(receipts=ids, records=old_records, **stop), binding, refs)
            label = (case, n, window, origin, stop_after, erase)
            self.assertLessEqual(truth, set(new.withheld), label)          # everything that saw it stays withheld
            # Narrower than the old rule, except by the spread: every reply withheld beyond it saw a withheld reply (the
            # old rule has no spread; a reply that keeps the old rule still spreads), and the spread starts at a reply
            # the old rule withholds.
            extra = set(new.withheld) - set(old.withheld)
            self.assertTrue(all(saw[x] & set(new.withheld) for x in extra), (label, extra))
            self.assertTrue(not extra or set(new.withheld) & set(old.withheld), (label, extra))
            self.assertEqual(new.withheld, frozenset(truth), label)        # and exactly what saw it


if __name__ == '__main__':
    unittest.main()
