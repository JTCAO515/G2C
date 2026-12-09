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
                 receipts=()):
        self.epoch, self.items, self.actions, self.fenced = epoch, dict(items or {}), list(actions), set(fenced)
        self.receipts = list(receipts)   # earlier message ids of this conversation, for the fence scan
        self.origins, self.records, self.replies = dict(origins or {}), dict(records or {}), dict(replies or {})
        self.after_read = None

    @contextmanager
    def connect(self, scope):
        assert scope == SCOPE
        yield self

    def execute(self, sql, params=None):
        rows = self._rows(sql)
        return SimpleNamespace(fetchone=lambda: rows[0] if rows else None, fetchall=lambda: rows)

    def _rows(self, sql):
        if sql.startswith('SELECT epoch'):
            return [(self.epoch,)]
        if 'reference_sha256 FROM cj_memory_erasure_fence' in sql:
            return [(d,) for d in self.fenced]
        if "status='active'" in sql:
            return [(i,) for i, s in self.items.items() if s == 'active']
        if sql.startswith('SELECT message_id,sequence,input_sha256 FROM cj_message_receipt'):
            return [(mid, int(mid[1:]), '0' * 64) for mid in self.receipts]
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
        # Origins in another conversation or generation do not reach this one.
        other = Db(items={'keep': 'active', 'x': 'withdrawn'}, origins={'x': ['m1']},
                   records={mid: [given('keep')] for mid in IDS})
        self.assertEqual(m.read_mask(other, SimpleNamespace(**dict(vars(BINDING), generation='g2')), window).withheld,
                         frozenset())

    def test_a_failed_read_gives_none(self):
        from psycopg import OperationalError
        class Broken(Db):
            def _rows(self, sql):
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


if __name__ == '__main__':
    unittest.main()
