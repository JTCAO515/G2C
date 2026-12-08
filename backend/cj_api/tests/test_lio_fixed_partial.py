"""CJ_LIO_FIXED_PARTIAL_SAVE (off by default): an incomplete or unbindable fixed item no longer stops the saved itinerary; it is asked about."""
import json
import os
import unittest
from unittest.mock import patch

from dataclasses import replace

from cj_api.lio_fixed_partial import MAX_NAME_CHARS, MAX_NAMES, followup_text, nameable, partial_save_enabled
from cj_api.local_app import ISSUER, scope_for
from test_lio_planning_flow import answer, context, flow, original, run

FIRST = '去成都玩三天'
DATE_REPLY = '从明天开始。'
MEETUP = '第一天我9:00–10:00要在酒店集合，这项安排已确定，保持不变；酒店名称和位置尚未确定。'
REQUEST = '请给每天的上午、下午安排写出计划时间段，不要声称已有预约。'
PLACE_UNKNOWN = '酒店名称和位置尚未确定'
WISH_TEXT = '第一天故宫和景山，第二天颐和园。'


def meetup_item():
    return dict(label='酒店集合', kind='hotel', quote=MEETUP, source_index=1, detail_refs=[], applies_to=['party'], locked=True,
                booking_evidence=None, start_date='2026-11-12', start_time='09:00', start_timezone=None, start_place=None,
                end_date='2026-11-12', end_time='10:00', end_timezone=None, end_place=None, unknown_fields=[],
                uncertain_fields={'start_place': PLACE_UNKNOWN, 'end_place': PLACE_UNKNOWN})


def loose_item(label, quote, *, kind='appointment', details=(), **changes):
    value = dict(label=label, kind=kind, quote=quote, source_index=1, detail_refs=[dict(source_index=1, quote=d) for d in details],
                 applies_to=['party'], locked=False, booking_evidence=None, start_date=None, start_time=None, start_timezone=None,
                 start_place=None, end_date=None, end_time=None, end_timezone=None, end_place=None,
                 unknown_fields=['start_date', 'start_time', 'end_time'], uncertain_fields={})
    value.update(changes)
    return value


EN = dict(first='Chengdu for three days', date_reply='Start tomorrow.', city='Chengdu',
          meetup='On day 1 I have a fixed hotel meetup from 9:00 to 10:00 a.m., keep it unchanged.',
          place_unknown='The hotel name and location are unknown', request='Give morning and afternoon planned times each day; do not claim bookings.',
          duration='three days')


def scenario(extra=(), *, tail=WISH_TEXT, env=None, locale='zh'):
    if locale == 'en':
        first, date_reply, meetup, city, duration = EN['first'], EN['date_reply'], EN['meetup'], EN['city'], EN['duration']
        text = f"{date_reply} {meetup} {EN['place_unknown']}. {tail} {EN['request']}"
    else:
        first, date_reply, meetup, city, duration = FIRST, DATE_REPLY, MEETUP, '成都', '三天'
        text = f'{DATE_REPLY} {MEETUP}{tail}{REQUEST}'
    preview = flow(first, city=city, intent='plan', questions=())
    previous = context(run(preview, first, locale=locale)[1])
    for fact in previous['facts'].values():
        for ref in fact['sources']:
            ref['message_id'] = 'prior-0'
    wire = flow(text, city=city, start='2026-11-12', index=1, intent='plan', questions=())
    wire.update(planning_request_index=0, needs_tools=False, unknown_fields=['party_size'],
                uncertain_fields={'party_size': 'No party size was specified'})
    wire['city']['source_index'] = 0
    wire['field_sources'] = [dict(field='start_date', source_index=1, quote=date_reply),
                             dict(field='duration_days', source_index=0, quote=duration)]
    item = meetup_item()
    item.update(label='hotel meetup' if locale == 'en' else '酒店集合', quote=meetup)
    if locale == 'en':
        item['uncertain_fields'] = {'start_place': EN['place_unknown'], 'end_place': EN['place_unknown']}
    wire['fixed_items'] = [item, *extra]
    turns = (original(first), original(text))
    with patch.dict(os.environ, env or {}, clear=False):
        return run(wire, text, turns=turns, previous=previous, locale=locale)


SWITCH = {'CJ_LIO_FIXED_PARTIAL_SAVE': '1', 'CJ_LIO_FIXED_PARTIAL_SAVE_SUBJECTS_JSON': json.dumps(['x'])}


class Switch(unittest.TestCase):
    def test_off_unless_one_and_the_list_names_the_account(self):
        named, other = scope_for(ISSUER, 'named-account'), scope_for(ISSUER, 'other-account')
        with patch.dict(os.environ, {}, clear=False):
            for name in ('CJ_LIO_FIXED_PARTIAL_SAVE', 'CJ_LIO_FIXED_PARTIAL_SAVE_SUBJECTS_JSON'):
                os.environ.pop(name, None)
            self.assertFalse(partial_save_enabled(named))
        with patch.dict(os.environ, {'CJ_LIO_FIXED_PARTIAL_SAVE': '1'}):
            os.environ.pop('CJ_LIO_FIXED_PARTIAL_SAVE_SUBJECTS_JSON', None)
            self.assertFalse(partial_save_enabled(named))                    # no list: closed for everybody (as autosave)
            for closed in ('[]', 'not json', '{"a":1}', '[1]', '[""]', 'null', '["a","a"]', '[' * 100000):
                with patch.dict(os.environ, {'CJ_LIO_FIXED_PARTIAL_SAVE_SUBJECTS_JSON': closed}):
                    self.assertFalse(partial_save_enabled(named), closed[:20])
            with patch.dict(os.environ, {'CJ_LIO_FIXED_PARTIAL_SAVE_SUBJECTS_JSON': '["named-account"]'}):
                self.assertTrue(partial_save_enabled(named))
                self.assertFalse(partial_save_enabled(other))
                self.assertFalse(partial_save_enabled(None))
        with patch.dict(os.environ, {'CJ_LIO_FIXED_PARTIAL_SAVE': 'on', 'CJ_LIO_FIXED_PARTIAL_SAVE_SUBJECTS_JSON': '["named-account"]'}):
            self.assertFalse(partial_save_enabled(named))
        with patch.dict(os.environ, {'CJ_LIO_FIXED_PARTIAL_SAVE': '0', 'CJ_LIO_FIXED_PARTIAL_SAVE_SUBJECTS_JSON': '["named-account"]'}):
            self.assertFalse(partial_save_enabled(named))

    def test_the_explicit_value_all_opens_it_for_every_signed_in_account(self):
        # #2510: `all` must be written out; a missing, empty or broken list stays closed (asserted above, unchanged).
        accounts = [scope_for(ISSUER, s) for s in ('named-account', 'other-account', 'm4-synthetic-demo-0123456789ab')]
        with patch.dict(os.environ, {'CJ_LIO_FIXED_PARTIAL_SAVE': '1', 'CJ_LIO_FIXED_PARTIAL_SAVE_SUBJECTS_JSON': 'all'}):
            for scope in accounts:
                self.assertTrue(partial_save_enabled(scope))
            self.assertFalse(partial_save_enabled(None))                     # never without a signed-in account
        for switch in ('0', 'on', ''):
            with patch.dict(os.environ, {'CJ_LIO_FIXED_PARTIAL_SAVE': switch, 'CJ_LIO_FIXED_PARTIAL_SAVE_SUBJECTS_JSON': 'all'}):
                self.assertFalse(partial_save_enabled(accounts[0]), switch)
        # Only the exact word: no spelling, case, quoting, padding or list form of it opens anything.
        for near in ('ALL', 'All', ' all', 'all ', 'all\n', '"all"', '["all"]', '*', '["*"]', 'everyone', 'true', '1'):
            with patch.dict(os.environ, {'CJ_LIO_FIXED_PARTIAL_SAVE': '1', 'CJ_LIO_FIXED_PARTIAL_SAVE_SUBJECTS_JSON': near}):
                self.assertFalse(partial_save_enabled(accounts[1]), repr(near))
        # A named list is unchanged by the new value: a literal subject called "all" is just a name.
        with patch.dict(os.environ, {'CJ_LIO_FIXED_PARTIAL_SAVE': '1', 'CJ_LIO_FIXED_PARTIAL_SAVE_SUBJECTS_JSON': '["all"]'}):
            self.assertTrue(partial_save_enabled(scope_for(ISSUER, 'all')))
            self.assertFalse(partial_save_enabled(accounts[1]))

    def test_all_is_not_json_so_the_previous_reader_takes_it_as_a_broken_list(self):
        # Rollback direction (#2510): the reader before this change json-parses every value, so `all` is a broken list there
        # (off for everybody, a warning, no start-up refusal). Pinned with the same parser the old reader used.
        with self.assertRaises(ValueError):
            json.loads('all')
        with patch.dict(os.environ, {'CJ_LIO_FIXED_PARTIAL_SAVE': '1', 'CJ_LIO_FIXED_PARTIAL_SAVE_SUBJECTS_JSON': 'all'}), \
                self.assertNoLogs('cj_usage.audit', level='WARNING'):
            self.assertTrue(partial_save_enabled(scope_for(ISSUER, 'other-account')))

    def test_the_followup_names_the_travelers_own_words_in_both_languages(self):
        zh = followup_text(['第一天故宫和景山', '第二天颐和园', '第一天故宫和景山'], 'zh')
        self.assertIn('行程已经保存', zh)
        self.assertEqual(zh.count('「第一天故宫和景山」'), 1)
        self.assertIn('「第二天颐和园」', zh)
        en = followup_text(['Day 1 the Forbidden City'], 'en')
        self.assertIn('Your itinerary is saved', en)
        self.assertIn('“Day 1 the Forbidden City”', en)
        self.assertFalse(nameable(['x' * (MAX_NAME_CHARS + 1)]))   # never cut: a long name means no partial save
        self.assertTrue(nameable(['x' * MAX_NAME_CHARS]))
        with self.assertRaises(ValueError):
            followup_text(['x' * (MAX_NAME_CHARS + 1)], 'zh')
        long = followup_text(['x' * MAX_NAME_CHARS, 'a', 'b', 'c'], 'zh')
        self.assertIn('「' + 'x' * MAX_NAME_CHARS + '」', long)
        self.assertNotIn('…', long)
        for name in ('「a」', '「b」', '「c」'):          # every name is shown: none hides behind 等
            self.assertIn(name, long)
        self.assertNotIn('等', long)
        many = ['第%d项' % n for n in range(MAX_NAMES + 1)]
        self.assertTrue(nameable(many[:MAX_NAMES]))
        self.assertFalse(nameable(many))                 # too many to name: partial save is not taken
        with self.assertRaises(ValueError):
            followup_text(many, 'zh')
        both = followup_text(['第一天故宫'], 'zh', unmatched=True)   # a named wish AND a declaration no item represents
        self.assertIn('「第一天故宫」', both)
        self.assertGreater(both.index('另外'), both.index('就不用管'))   # the unnamed real one comes after "no need to reply"
        self.assertIn('You also mentioned', followup_text(['Day 1 park'], 'en', unmatched=True))
        self.assertNotIn('另外', followup_text(['第一天故宫'], 'zh'))
        self.assertIn('行程已经保存', followup_text([], 'zh', unmatched=True))
        self.assertIn('Your itinerary is saved', followup_text([], 'en', unmatched=True))


class PartialSave(unittest.TestCase):
    wish = lambda self: [loose_item('故宫', '第一天故宫和景山', details=['第二天颐和园']),
                         loose_item('颐和园', '第二天颐和园', kind='hotel')]

    def patched(self):
        return patch('cj_api.local_lio_national.partial_save_enabled', side_effect=lambda scope: os.environ.get('CJ_LIO_FIXED_PARTIAL_SAVE') == '1')

    def test_default_off_still_stops_for_the_incomplete_items(self):
        published, events, _, _ = scenario(self.wish())
        self.assertEqual(published, [])
        self.assertTrue(any(kind == 'completed' for kind, _ in events))

    def test_on_the_itinerary_is_saved_with_the_locked_meetup_and_the_rest_is_asked_about(self):
        with self.patched():
            published, events, _, _ = scenario(self.wish(), env={'CJ_LIO_FIXED_PARTIAL_SAVE': '1'})
        self.assertEqual(len(published), 1, events)
        details = published[0][3]
        fixed, = details.fields['fixed_items']                          # the complete meetup stays, locked, with its clock
        self.assertEqual(fixed['locked'], {'state': 'known', 'value': True})
        self.assertEqual(fixed['start']['time']['value'], '09:00')
        self.assertIn('「第一天故宫和景山」', details.followup)
        self.assertIn('行程已经保存', details.followup)
        self.assertNotIn('酒店', details.followup)                       # the kept meetup is not asked about
        self.assertNotIn('另外', details.followup)                       # plain wishes: no 'another arrangement' sentence

    def test_a_declaration_the_model_left_out_is_still_asked_about_next_to_the_named_wishes(self):
        # Opus review of #2212: the model structured only the two wishes; the dinner at Jinli (declared fixed) is in no item at all.
        tail = WISH_TEXT + '第三天晚上7点在锦里吃饭，这项安排已确定，保持不变。'
        with self.patched():
            published, events, _, _ = scenario(self.wish(), tail=tail, env={'CJ_LIO_FIXED_PARTIAL_SAVE': '1'})
        self.assertEqual(len(published), 1, events)
        followup = published[0][3].followup
        self.assertIn('「第一天故宫和景山」', followup)
        self.assertIn('另外，你还提到了一项已经确定的安排', followup)

    def test_every_left_out_item_is_named_however_many_wishes_come_first(self):
        tail = '第一天故宫，第一天景山，第二天颐和园，第三天晚上参加婚礼。'
        items = [loose_item(q, q) for q in ('第一天故宫', '第一天景山', '第二天颐和园', '第三天晚上参加婚礼')]
        with self.patched():
            published, events, _, _ = scenario(items, tail=tail, env={'CJ_LIO_FIXED_PARTIAL_SAVE': '1'})
        self.assertEqual(len(published), 1, events)
        self.assertIn('「第三天晚上参加婚礼」', published[0][3].followup)

    def test_more_items_than_can_be_named_save_with_the_generic_sentence(self):
        # Coordinator, 2026-12-02: never "nothing saved" for fixed items; too many to name are still mentioned, never cut.
        names = ['第一天去第%d个地方' % n for n in range(MAX_NAMES + 1)]
        items = [loose_item(q, q) for q in names]
        with self.patched():
            published, events, _, _ = scenario(items, tail='，'.join(names) + '。', env={'CJ_LIO_FIXED_PARTIAL_SAVE': '1'})
        self.assertEqual(len(published), 1, events)
        followup = published[0][3].followup
        self.assertIn('你提到的固定安排我还没排进去', followup)
        self.assertNotIn('「', followup)

    def test_a_long_item_is_never_cut_it_is_mentioned_generically(self):
        # Opus re-review of #2212: a long quote merging wishes and a booked dinner is never shown cut before "no need to reply".
        quote = '第一天故宫和景山，第二天上午颐和园、下午圆明园，第二天晚上还要去王府井和南锣鼓巷逛逛，第三天中午后海，第三天晚上7点锦里吃饭已经订好了位子'
        self.assertGreater(len(quote), MAX_NAME_CHARS)
        with self.patched():
            published, events, _, _ = scenario([loose_item('故宫', quote)], tail=quote + '。', env={'CJ_LIO_FIXED_PARTIAL_SAVE': '1'})
        self.assertEqual(len(published), 1, events)
        details = published[0][3]
        self.assertNotIn(quote, [item['description'] for item in details.fields['fixed_items']])
        self.assertIn('你提到的固定安排我还没排进去', details.followup)
        self.assertNotIn('…', details.followup)
        self.assertNotIn('就不用管', details.followup)

    def test_when_partial_save_cannot_settle_the_items_all_are_set_aside_and_named(self):
        # Coordinator's last resort: whatever stops the fixed items (here an ambiguous detail and an item that never checks
        # out), every fixed item is set aside, the rest of the plan is saved and the items are named.
        import cj_api.local_lio_national as national
        real = national.parse_flow

        def ambiguous(*args, **kwargs):
            intake, fields, facts = real(*args, **kwargs)
            return replace(intake, fixed_detail_ambiguous=True), fields, facts
        with self.patched(), patch.object(national, 'parse_flow', ambiguous), \
                patch.object(national, 'fixed_sources_complete', lambda *a, **k: False), \
                self.assertLogs('cj_usage.audit', level='INFO') as logs:
            published, events, _, _ = scenario((), env={'CJ_LIO_FIXED_PARTIAL_SAVE': '1'})
        self.assertEqual(len(published), 1, events)
        details = published[0][3]
        self.assertEqual(details.fields.get('fixed_items', []), [])
        self.assertIn('「' + MEETUP, details.followup)
        self.assertIn('LIO_FIXED_ALL_SET_ASIDE', '\n'.join(logs.output))
        self.assertNotIn('请说明这条补充', json.dumps(events, ensure_ascii=False))

    def test_nothing_incomplete_means_no_followup_and_the_normal_save(self):
        with self.patched():
            published, _, _, _ = scenario((), env={'CJ_LIO_FIXED_PARTIAL_SAVE': '1'})
        self.assertEqual(len(published), 1)
        self.assertEqual(published[0][3].followup, '')


# Real arrangements the traveler states in a way the model may structure badly (the Opus review of #2207 listed them). With the switch on each
# must end up either a locked item of the saved itinerary or named in the question: never lost without a word.
REAL = [
    ('zh', '第一天住王府井希尔顿，已经订了。', '第一天住王府井希尔顿', 'hotel'),
    ('zh', '第一天故宫，不要改。', '第一天故宫', 'appointment'),
    ('zh', '第一天必须去故宫。', '第一天必须去故宫', 'appointment'),
    ('zh', '第二天上午去见客户。', '第二天上午去见客户', 'appointment'),
    ('zh', '第二天晚上参加婚礼。', '第二天晚上参加婚礼', 'appointment'),
    ('zh', '第三天复查看病。', '第三天复查看病', 'appointment'),
    ('zh', '第一天门票已经买好了。', '第一天门票已经买好了', 'appointment'),
    ('en', 'Day 2 wedding in the evening.', 'Day 2 wedding in the evening', 'appointment'),
    ('en', 'Day 1 Forbidden City, do not change.', 'Day 1 Forbidden City', 'appointment'),
    ('en', 'Day 3 airport pickup.', 'Day 3 airport pickup', 'appointment'),
    ('en', 'Day 2 meeting with a client.', 'Day 2 meeting with a client', 'appointment'),
    ('en', 'Day 1 check in at the Peninsula, already booked.', 'Day 1 check in at the Peninsula', 'hotel'),
]


class RealArrangementsAreNeverLostWithoutAWord(unittest.TestCase):
    def test_every_real_arrangement_is_locked_or_asked_about(self):
        for locale, tail, quote, kind in REAL:
            with self.subTest(locale=locale, quote=quote):
                with patch('cj_api.local_lio_national.partial_save_enabled', side_effect=lambda scope: True):
                    published, events, _, _ = scenario([loose_item(quote, quote, kind=kind)], tail=tail, env={}, locale=locale)
                self.assertEqual(len(published), 1, events)
                details = published[0][3]
                locked = [item['description'] for item in details.fields['fixed_items']]
                self.assertTrue(quote in details.followup or quote in locked, (details.followup, locked))
                if locale == 'zh':
                    self.assertIn('行程已经保存', details.followup)
                else:
                    self.assertIn('Your itinerary is saved', details.followup)


class ProjectionRefusal(unittest.TestCase):
    """Hong Kong v3 plan3, 2026-12-02: LIO_PLANNING_PROJECTION_REJECTED code=invalid_planning_fields, no Trip. The projection
    (fields_for) refused the whole request before partial save could judge the items one by one."""

    def refusing(self, marker, *, always=False):
        import cj_api.lio_national_intake as intake_module
        import cj_api.local_lio_national as national
        real = intake_module.fields_for

        def fields_for(intake, *args, **kwargs):
            items = intake.extraction['fields'].get('fixed_items', [])
            if always or any(marker in item['description'] for item in items):
                from cj_needs.domain import InvalidInput
                raise InvalidInput('unbound fixed arrangement')
            return real(intake, *args, **kwargs)
        return patch.object(intake_module, 'fields_for', fields_for), patch.object(national, 'fields_for', fields_for)

    def run_case(self, marker, *, on=True, always=False):
        first, second = self.refusing(marker, always=always)
        with first, second, patch('cj_api.local_lio_national.partial_save_enabled', side_effect=lambda scope: on), \
                self.assertLogs('cj_usage.audit', level='INFO') as logs:
            published, events, _, _ = scenario([loose_item('颐和园', '第二天颐和园')], tail=WISH_TEXT, env={})
        return published, events, '\n'.join(logs.output)

    def test_off_the_refusal_is_unchanged_and_now_says_why(self):
        published, _, logs = self.run_case('颐和园', on=False)
        self.assertEqual(published, [])
        self.assertIn('LIO_PLANNING_PROJECTION_REJECTED', logs)
        self.assertIn('reason=unbound_fixed', logs)
        self.assertNotIn('颐和园', logs)

    def test_on_the_refused_item_is_set_aside_named_and_the_rest_is_saved(self):
        published, events, logs = self.run_case('颐和园')
        self.assertEqual(len(published), 1, events)
        details = published[0][3]
        self.assertNotIn('第二天颐和园', [item['description'] for item in details.fields['fixed_items']])
        self.assertEqual(len(details.fields['fixed_items']), 1)                # the complete meetup stays locked
        self.assertIn('「第二天颐和园」', details.followup)
        self.assertIn('行程已经保存', details.followup)
        self.assertIn('LIO_FIXED_PROJECTION_SALVAGED', logs)
        self.assertIn('dropped=1', logs)
        self.assertNotIn('颐和园', logs)

    def test_a_refusal_that_is_not_about_the_fixed_items_is_still_refused(self):
        published, _, logs = self.run_case('', always=True)
        self.assertEqual(published, [])
        self.assertIn('LIO_PLANNING_PROJECTION_REJECTED', logs)
        self.assertNotIn('SALVAGED', logs)

    def run_real(self, items, tail, *, on=True):
        with patch('cj_api.local_lio_national.partial_save_enabled', side_effect=lambda scope: on), \
                self.assertLogs('cj_usage.audit', level='INFO') as logs:
            published, events, _, _ = scenario(items, tail=tail, env={})
        return published, events, '\n'.join(logs.output)

    def test_two_items_quoting_the_same_words_no_longer_stop_the_plan(self):
        # Opus review of #2234: the model gives 故宫 and 景山 the one quote 「第一天故宫和景山」; the projection refuses the pair as a
        # duplicate though each projects alone (the real fields_for, nothing patched). Very likely Hong Kong v3 plan3.
        items = [loose_item('故宫', '第一天故宫和景山'), loose_item('景山', '第一天故宫和景山')]
        published, _, logs = self.run_real(items, WISH_TEXT, on=False)
        self.assertEqual(published, [])
        self.assertIn('reason=duplicate_fixed', logs)
        published, events, logs = self.run_real(items, WISH_TEXT)
        self.assertEqual(len(published), 1, events)
        followup = published[0][3].followup
        self.assertEqual(followup.count('「第一天故宫和景山」'), 1)
        self.assertIn('LIO_FIXED_PROJECTION_SALVAGED', logs)
        self.assertNotIn('故宫', logs)

    def test_a_complete_twin_does_not_carry_the_other_arrangement_silently(self):
        # Opus re-review of #2234: one sentence, two items; the meetup is complete and would be locked, the ticketed palace
        # visit is set aside as its duplicate. Neither may be locked while the other is lost: the words are named once.
        quote = '第一天我9:00–10:00要在酒店集合，之后去故宫，门票已经买好了，这项安排已确定，保持不变'
        twin = meetup_item()
        twin.update(label='酒店集合', quote=quote)
        published, events, logs = self.run_real([twin, loose_item('故宫', quote)], quote + '。')
        self.assertEqual(len(published), 1, events)
        details = published[0][3]
        self.assertNotIn(quote, [item['description'] for item in details.fields['fixed_items']])
        self.assertEqual(details.followup.count('「' + quote + '」'), 1)
        self.assertNotIn('另外', details.followup)

    def test_a_set_aside_item_and_an_incomplete_item_are_both_named(self):
        first, second = self.refusing('颐和园')
        with first, second, patch('cj_api.local_lio_national.partial_save_enabled', side_effect=lambda scope: True):
            published, events, _, _ = scenario([loose_item('颐和园', '第二天颐和园'), loose_item('故宫', '第一天故宫和景山')],
                                               tail=WISH_TEXT, env={})
        self.assertEqual(len(published), 1, events)
        followup = published[0][3].followup
        self.assertIn('「第二天颐和园」', followup)                          # set aside by the projection
        self.assertIn('「第一天故宫和景山」', followup)                      # incomplete, judged by partial save
        self.assertNotIn('另外', followup)

    def test_a_set_aside_item_that_was_declared_fixed_is_named_not_reported_as_missing(self):
        quote = '第二天颐和园，这项安排已确定，保持不变'
        first, second = self.refusing('颐和园')
        with first, second, patch('cj_api.local_lio_national.partial_save_enabled', side_effect=lambda scope: True):
            published, events, _, _ = scenario([loose_item('颐和园', quote)], tail=quote + '。', env={})
        self.assertEqual(len(published), 1, events)
        followup = published[0][3].followup
        self.assertIn('「' + quote + '」', followup)
        self.assertNotIn('另外', followup)

    def test_the_reason_is_a_code_word_never_the_message(self):
        from cj_api.lio_national_intake import projection_reason
        self.assertEqual(projection_reason(ValueError('unbound fixed arrangement')), 'unbound_fixed')
        self.assertEqual(projection_reason(ValueError('duplicate item')), 'duplicate_fixed')
        other = projection_reason(ValueError('value 第二天颐和园 is not allowed'))
        self.assertRegex(other, r'^other_[0-9a-f]{12}$')


class ModelConflicts(unittest.TestCase):
    """Hong Kong 2026-12-02 05:00 with step 8: v3 plan3 intake refused (unknown_known_conflict), v2 plan2d answered the
    timezone question (FixedTimezoneConflict). Both stop at a fixed wish the model structured inconsistently."""

    def run_case(self, item, *, on):
        with patch('cj_api.local_lio_national.partial_save_enabled', side_effect=lambda scope: on), \
                self.assertLogs('cj_usage.audit', level='INFO') as logs:
            published, events, _, _ = scenario([item], tail=WISH_TEXT, env={})
        return published, events, '\n'.join(logs.output)

    def test_a_value_also_declared_unknown_is_dropped_and_the_item_named(self):
        item = loose_item('颐和园', '第二天颐和园', start_time='10:00', unknown_fields=['start_date', 'start_time', 'end_time'])
        published, _, logs = self.run_case(item, on=False)
        self.assertEqual(published, [])
        self.assertIn('code=unknown_known_conflict', logs)
        published, events, logs = self.run_case(item, on=True)
        self.assertEqual(len(published), 1, events)
        details = published[0][3]
        self.assertNotIn('第二天颐和园', [i['description'] for i in details.fields['fixed_items']])
        self.assertIn('「第二天颐和园」', details.followup)
        self.assertIn('LIO_INTAKE_FIXED_UNKNOWN_KNOWN_DROPPED', logs)
        self.assertNotIn('颐和园', logs)

    def test_a_bare_string_entry_is_named_or_mentioned_never_dropped(self):
        # Opus review of #2234 (round 5, P1): the model wrote a string instead of an object; the intake is refused, the bare
        # reparse used to keep only objects and the arrangement vanished.
        tail = WISH_TEXT + '第二天晚上参加婚礼。'
        with patch('cj_api.local_lio_national.partial_save_enabled', side_effect=lambda scope: True):
            published, events, _, _ = scenario(['第二天晚上参加婚礼'], tail=tail, env={})
        self.assertEqual(len(published), 1, events)
        self.assertIn('「第二天晚上参加婚礼」', published[0][3].followup)
        with patch('cj_api.local_lio_national.partial_save_enabled', side_effect=lambda scope: True):
            published, events, _, _ = scenario(['一个模型自己写的安排'], tail=tail, env={})
        self.assertEqual(len(published), 1, events)
        followup = published[0][3].followup
        self.assertNotIn('一个模型自己写的安排', followup)                  # not the traveler's words: never shown
        self.assertTrue('你提到的固定安排我还没排进去' in followup or '你还提到了一项已经确定的安排' in followup, followup)
        with patch('cj_api.local_lio_national.partial_save_enabled', side_effect=lambda scope: False):
            published, _, _, _ = scenario(['第二天晚上参加婚礼'], tail=tail, env={})
        self.assertEqual(published, [])                                    # switch off: refused as before

    def test_a_contradicted_lock_never_turns_an_item_into_a_dropped_wish(self):
        # Opus review of #2234 (P1): locked=True also declared unknown; dropping the value first made the wish rule delete the
        # item silently. The wish rule now runs before, so the item stays, is incomplete and is named.
        item = loose_item('颐和园', '第二天颐和园', kind='intent', locked=True,
                          unknown_fields=['start_date', 'start_time', 'end_time', 'locked'])
        published, events, logs = self.run_case(item, on=True)
        self.assertEqual(len(published), 1, events)
        self.assertIn('「第二天颐和园」', published[0][3].followup)
        self.assertNotIn('WISH_ITEMS_DROPPED', logs)

    def test_a_booking_also_declared_unknown_is_dropped_and_the_item_named(self):
        item = loose_item('颐和园', '第二天颐和园', locked=True, unknown_fields=['start_date', 'start_time', 'end_time', 'booking_status'],
                          booking_evidence=dict(status='booked', source_index=1, quote='第二天颐和园'))
        published, _, logs = self.run_case(item, on=False)
        self.assertEqual(published, [])
        published, events, logs = self.run_case(item, on=True)
        self.assertEqual(len(published), 1, events)
        self.assertIn('「第二天颐和园」', published[0][3].followup)

    def test_an_unresolved_timezone_on_a_wish_is_set_aside_and_named(self):
        item = loose_item('颐和园', '第二天颐和园', unknown_fields=['start_date', 'start_time', 'end_time', 'start_timezone'])
        published, events, _ = self.run_case(item, on=False)
        self.assertEqual(published, [])
        self.assertIn('时区', answer(events))
        published, events, logs = self.run_case(item, on=True)
        self.assertEqual(len(published), 1, events)
        details = published[0][3]
        self.assertIn('「第二天颐和园」', details.followup)
        self.assertEqual(len(details.fields['fixed_items']), 1)                # the complete meetup stays locked
        self.assertIn('reason=fixed_timezone', logs)
