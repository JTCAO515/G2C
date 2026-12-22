"""L1 acceptance tests for R-3a (#2671): recomputable trip recap, companion isolation, and unseen deferral."""
from dataclasses import replace
from datetime import datetime, timezone
import time
import unittest

from cj_api.lio_trip_recap import (
    MAX_RECAP_ITEMS,
    MIN_RECAP_ITEMS,
    PendingRecapPrompt,
    RecapEvent,
    STATUS_PENDING_SHOW,
    _is_private_text,
    build_trip_recap,
    mark_recap_seen,
    pending_recap_for_next_trip,
    recompute_and_verify,
)


def _sample_events(trip_id='trip-bj-xa'):
    events = []
    # 7 meals: 5 local_spot, 2 chain
    for i in range(5):
        events.append(RecapEvent(f'm-local-{i}', 'meal', category='local_spot', trip_id=trip_id))
    for i in range(2):
        events.append(RecapEvent(f'm-chain-{i}', 'meal', category='chain', trip_id=trip_id))
    # 5 days: 4 unscheduled afternoons, 1 scheduled
    for i in range(4):
        events.append(RecapEvent(f'd-free-{i}', 'day_plan', afternoon_free=True, trip_id=trip_id))
    events.append(RecapEvent('d-busy-0', 'day_plan', afternoon_free=False, trip_id=trip_id))
    # Duplicate event_id must be ignored in counting
    events.append(RecapEvent('m-local-0', 'meal', category='local_spot', trip_id=trip_id))
    return events


def _five_category_events(trip_id='trip-full'):
    events = _sample_events(trip_id)
    # 3) price choices: 3/4 budget
    for i in range(3):
        events.append(RecapEvent(f'p-low-{i}', 'price_choice', category='budget', trip_id=trip_id))
    events.append(RecapEvent('p-mid-0', 'price_choice', category='moderate', trip_id=trip_id))
    # 4) attraction visits: 2/3 guides
    for i in range(2):
        events.append(RecapEvent(f'g-yes-{i}', 'attraction_visit', guide_requested=True, trip_id=trip_id))
    events.append(RecapEvent('g-no-0', 'attraction_visit', guide_requested=False, trip_id=trip_id))
    # 5) activity choices: 1/2 museum
    events.append(RecapEvent('a-mus-0', 'activity_choice', category='museum', trip_id=trip_id))
    events.append(RecapEvent('a-park-0', 'activity_choice', category='park', trip_id=trip_id))
    return events


class TripRecapRecomputableL1_1(unittest.TestCase):
    def test_every_number_recomputes_and_templates_match_issue_contract(self):
        events = _sample_events()
        recap = build_trip_recap('trip-bj-xa', events)
        self.assertEqual(len(recap.items), 2)
        self.assertFalse(recap.auto_promote_long_term)
        self.assertFalse(recap.has_companions)

        by_type = {item.fact_type: item for item in recap.items}
        meals = by_type['meals_local_spot']
        self.assertEqual((meals.numerator, meals.denominator), (5, 7))
        self.assertEqual(len(meals.event_ids), 7)
        self.assertEqual(len(meals.matched_event_ids), 5)
        self.assertEqual(meals.text_zh, '7 次吃饭里 5 次是本地小馆')
        self.assertEqual(meals.text_en, '5 of 7 meals were at local neighborhood spots')
        self.assertFalse(meals.auto_promote_long_term)

        days = by_type['afternoons_unscheduled']
        self.assertEqual((days.numerator, days.denominator), (4, 5))
        self.assertEqual(days.text_zh, '5 天里 4 天下午没有排活动')
        self.assertEqual(days.text_en, '4 of 5 days had no afternoon activities scheduled')

        check = recompute_and_verify(recap, events)
        self.assertTrue(check.ok, check.mismatches)
        self.assertEqual(check.mismatches, ())

    def test_tampered_counts_or_text_or_events_detected_immediately(self):
        events = _sample_events()
        recap = build_trip_recap('trip-bj-xa', events)
        first, second = recap.items

        # Tamper numerator + event_ids via matching lengths (e.g. drop one local meal event)
        tampered_events = [e for e in events if e.event_id != 'm-local-4']
        check_ev = recompute_and_verify(recap, tampered_events)
        self.assertFalse(check_ev.ok)
        self.assertTrue(any('meals_local_spot' in m for m in check_ev.mismatches))

        # Tamper rendered template text directly
        tampered_item = replace(first, text_zh='7 次吃饭里 6 次是本地小馆')
        tampered_recap = replace(recap, items=(tampered_item, second))
        check_txt = recompute_and_verify(tampered_recap, events)
        self.assertFalse(check_txt.ok)
        self.assertTrue(any('text_zh_mismatch' in m for m in check_txt.mismatches))
        self.assertTrue(any('unverified_number_zh' in m for m in check_txt.mismatches))

        # Tamper English text directly
        tampered_en = replace(first, text_en='6 of 7 meals were at local neighborhood spots')
        check_en = recompute_and_verify(replace(recap, items=(tampered_en, second)), events)
        self.assertFalse(check_en.ok)
        self.assertTrue(any('text_en_mismatch' in m for m in check_en.mismatches))

    def test_less_than_two_categories_returns_empty_and_never_pads(self):
        only_meals = [
            RecapEvent('m1', 'meal', category='local_spot', trip_id='t1'),
            RecapEvent('m2', 'meal', category='chain', trip_id='t1'),
        ]
        recap = build_trip_recap('t1', only_meals)
        self.assertEqual(recap.items, ())
        self.assertTrue(recompute_and_verify(recap, only_meals).ok)
        self.assertIsNone(pending_recap_for_next_trip(recap))

        # 0 matching numerator categories also returns empty
        zero_match = [
            RecapEvent('m1', 'meal', category='chain', trip_id='t1'),
            RecapEvent('d1', 'day_plan', afternoon_free=False, trip_id='t1'),
        ]
        self.assertEqual(build_trip_recap('t1', zero_match).items, ())

    def test_more_than_four_categories_truncated_to_top_four(self):
        events = _five_category_events()
        recap = build_trip_recap('trip-full', events)
        self.assertGreaterEqual(len(recap.items), MIN_RECAP_ITEMS)
        self.assertEqual(len(recap.items), MAX_RECAP_ITEMS)
        fact_types = [i.fact_type for i in recap.items]
        self.assertNotIn('museum_art_choices', fact_types)
        self.assertEqual(fact_types[0], 'meals_local_spot')
        self.assertTrue(recompute_and_verify(recap, events).ok)

    def test_private_events_excluded_from_recap_counts(self):
        events = _sample_events() + [
            RecapEvent('m-halal', 'meal', category='halal', trip_id='trip-bj-xa'),
            RecapEvent('m-allergy', 'meal', category='local_spot', metadata={'note': 'peanut allergy'}, trip_id='trip-bj-xa'),
            {'event_id': 'm-vegan', 'kind': 'meal', 'category': 'vegan', 'trip_id': 'trip-bj-xa'},
            {'event_id': 'd-knee', 'kind': 'day_plan', 'afternoon_free': True, 'metadata': {'reason': '膝盖不好'}, 'trip_id': 'trip-bj-xa'},
        ]
        recap = build_trip_recap('trip-bj-xa', events)
        self.assertEqual(recap.excluded_private_count, 4)
        by_type = {i.fact_type: i for i in recap.items}
        self.assertEqual((by_type['meals_local_spot'].numerator, by_type['meals_local_spot'].denominator), (5, 7))
        self.assertEqual((by_type['afternoons_unscheduled'].numerator, by_type['afternoons_unscheduled'].denominator), (4, 5))
        self.assertTrue(recompute_and_verify(recap, events).ok)

    def test_r3a_all_20_adversarial_private_events_excluded_and_safe_words_allowed(self):
        base_events = [
            RecapEvent('m0', 'meal', category='local_spot', trip_id='t1'),
            RecapEvent('d0', 'day_plan', afternoon_free=True, trip_id='t1'),
        ]
        meal_leaks = [
            'a*l*l*e*r*g*y', 'beer', '吃辣', 'eating habit', 'h4l4l', 'jiekou',
            'low salt', 'no_pork', 'qingzhen', 'skip breakfast', '甜口', 'qīngzhēn',
            'v3gan', '饮食规律', 'don’t eat pork',
        ]
        day_leaks = ['bupin', 'd1abetes', 'less_walking', '少爬坡', 'step_rate: low']
        leak_events = [
            RecapEvent(f'lm-{i}', 'meal', category='local_spot', metadata={'note': txt}, trip_id='t1')
            for i, txt in enumerate(meal_leaks)
        ] + [
            RecapEvent(f'ld-{i}', 'day_plan', afternoon_free=True, metadata={'note': txt}, trip_id='t1')
            for i, txt in enumerate(day_leaks)
        ]
        recap = build_trip_recap('t1', base_events + leak_events)
        self.assertEqual(recap.excluded_private_count, 20)
        by_type = {i.fact_type: i for i in recap.items}
        self.assertEqual((by_type['meals_local_spot'].numerator, by_type['meals_local_spot'].denominator), (1, 1))
        self.assertEqual((by_type['afternoons_unscheduled'].numerator, by_type['afternoons_unscheduled'].denominator), (1, 1))
        self.assertTrue(recompute_and_verify(recap, base_events + leak_events).ok)

        # R2 review regression: full `_detection_views` coverage in recap privacy gate
        det_view_cases = (
            'traveling with my\u200bkids',
            'my\u200bson is coming',
            'a b.a.r c.r.a.w.l',
            'a p.u.b c.r.a.w.l',
            't-r-a-v-e-l-i-n-g w-i-t-h m-y k-i-d-s',
        )
        for sample in det_view_cases:
            with self.subTest(det_view_case=sample):
                self.assertTrue(_is_private_text(sample), f'failed to block: {sample!r}')
        det_events = [
            RecapEvent(f'dv-{i}', 'meal', category='local_spot', metadata={'note': txt}, trip_id='t1')
            for i, txt in enumerate(det_view_cases)
        ]
        det_recap = build_trip_recap('t1', base_events + det_events)
        self.assertEqual(det_recap.excluded_private_count, len(det_view_cases))
        det_by_type = {i.fact_type: i for i in det_recap.items}
        self.assertEqual((det_by_type['meals_local_spot'].numerator, det_by_type['meals_local_spot'].denominator), (1, 1))
        self.assertEqual((det_by_type['afternoons_unscheduled'].numerator, det_by_type['afternoons_unscheduled'].denominator), (1, 1))
        self.assertTrue(recompute_and_verify(det_recap, base_events + det_events).ok)

        # Extra P1 bypasses & 20k mass latency check
        for sample in ('don’t\u200beat\u200bpork', 'aaalllerrrgggy', '無辣不歡', 'qīngzhēn', 'I go to mass'):
            with self.subTest(sample=sample):
                self.assertTrue(_is_private_text(sample))
        t0 = time.perf_counter()
        self.assertTrue(_is_private_text('I go to mass ' * 1538))
        self.assertLess(time.perf_counter() - t0, 0.3)

        # All 33+ ordinary recap safe words must remain allowed (0 false positives)
        safe_words = (
            'meal', 'meal_choice', 'dining_choice', 'local_spot', 'local_neighborhood',
            'local_bistro', 'chain', 'day_plan', 'afternoon_schedule', 'unscheduled_afternoon',
            'price_choice', 'option_choice', 'hotel_choice', 'budget', 'value', 'lower_price',
            'moderate', 'attraction_visit', 'venue_action', 'guide_requested', 'activity_choice',
            'attraction_choice', 'museum', 'art', 'history', 'architecture', 'park',
            'place_action', 'card_action', 'save', 'photo_spot', 'tool_request',
            'price_check', 'currency_conversion',
        )
        for word in safe_words:
            with self.subTest(word=word):
                self.assertFalse(_is_private_text(word), f'false positive on safe recap word: {word!r}')

    def test_recompute_and_verify_checks_count_order_notice_labels_and_status(self):
        events = _five_category_events()
        recap = build_trip_recap('trip-full', events, has_companions=True)
        self.assertTrue(recompute_and_verify(recap, events).ok)

        # Empty items on 5-category trip must fail
        empty_check = recompute_and_verify(replace(recap, items=()), events)
        self.assertFalse(empty_check.ok)
        self.assertTrue(any('item_count_mismatch' in m for m in empty_check.mismatches))

        # Swapped Top-4 order must fail
        swapped = replace(recap, items=(recap.items[1], recap.items[0], recap.items[2], recap.items[3]))
        swap_check = recompute_and_verify(swapped, events)
        self.assertFalse(swap_check.ok)
        self.assertIn('item_order_mismatch', swap_check.mismatches)

        # Replacing Top-1 with 5th category must fail
        fifth_recap_item = replace(
            recap.items[0],
            fact_type='museum_art_choices',
            numerator=1,
            denominator=2,
            event_ids=('a-mus-0', 'a-park-0'),
            matched_event_ids=('a-mus-0',),
            text_zh='2 次活动选择里 1 次是博物馆或艺术类',
            text_en='1 of 2 activity choices were museums, art, history, or architecture',
        )
        replaced_top = replace(recap, items=(fifth_recap_item, *recap.items[1:]))
        fifth_check = recompute_and_verify(replaced_top, events)
        self.assertFalse(fifth_check.ok)
        self.assertTrue(any('item_not_in_top_ranked:museum_art_choices' in m for m in fifth_check.mismatches))

        # Tampered companion notices and labels must fail
        notice_check = recompute_and_verify(replace(recap, companion_notice_zh='x'), events)
        self.assertFalse(notice_check.ok)
        self.assertIn('companion_notice_zh_mismatch', notice_check.mismatches)
        label_check = recompute_and_verify(
            replace(recap, items=(replace(recap.items[0], companion_label_en='y'), *recap.items[1:])),
            events,
        )
        self.assertFalse(label_check.ok)
        self.assertTrue(any('companion_label_mismatch' in m for m in label_check.mismatches))

        # Tampered item.status via object.__setattr__ must fail
        bad_status_item = replace(recap.items[0])
        object.__setattr__(bad_status_item, 'status', 'active')
        status_check = recompute_and_verify(replace(recap, items=(bad_status_item, *recap.items[1:])), events)
        self.assertFalse(status_check.ok)
        self.assertTrue(any('invalid_item_status' in m for m in status_check.mismatches))

        # Unexpected companion labels when has_companions=False must fail
        solo_recap = build_trip_recap('trip-full', events, has_companions=False)
        solo_tampered = replace(solo_recap, items=(replace(solo_recap.items[0], companion_label_zh='x'), *solo_recap.items[1:]))
        self.assertFalse(recompute_and_verify(solo_tampered, events).ok)

    def test_coerce_recap_event_validates_bools_and_strips_event_id(self):
        events = [
            RecapEvent('m-bad', 'meal', category='local_spot', has_companions='yes', trip_id='t1'),
            RecapEvent('m-bad-2', 'day_plan', afternoon_free=1, trip_id='t1'),
            RecapEvent(' m1 ', 'meal', category='local_spot', trip_id='t1'),
            RecapEvent('m1', 'meal', category='local_spot', trip_id='t1'),
            RecapEvent('d1', 'day_plan', afternoon_free=True, trip_id='t1'),
        ]
        recap = build_trip_recap('t1', events)
        self.assertEqual(recap.excluded_private_count, 2)
        self.assertFalse(recap.has_companions)
        by_type = {i.fact_type: i for i in recap.items}
        self.assertEqual(by_type['meals_local_spot'].event_ids, ('m1',))
        self.assertTrue(recompute_and_verify(recap, events).ok)

    def test_scopes_events_by_trip_id(self):
        events = _sample_events('trip-a') + [
            RecapEvent('other-trip-m', 'meal', category='local_spot', trip_id='trip-b'),
        ]
        recap = build_trip_recap('trip-a', events)
        by_type = {i.fact_type: i for i in recap.items}
        self.assertEqual((by_type['meals_local_spot'].numerator, by_type['meals_local_spot'].denominator), (5, 7))
        self.assertTrue(recompute_and_verify(recap, events).ok)

    def test_auto_promote_long_term_invariant_cannot_be_enabled(self):
        events = _sample_events()
        recap = build_trip_recap('trip-bj-xa', events)
        self.assertFalse(recap.auto_promote_long_term)
        for item in recap.items:
            self.assertFalse(item.auto_promote_long_term)
        with self.assertRaises(ValueError):
            replace(recap, auto_promote_long_term=True)
        with self.assertRaises(ValueError):
            replace(recap.items[0], auto_promote_long_term=True)


class CompanionIsolationAndDeferral(unittest.TestCase):
    def test_companion_flag_from_trip_argument_labels_and_never_promotes(self):
        events = _sample_events('trip-family')
        recap = build_trip_recap('trip-family', events, has_companions=True)
        self.assertEqual(len(recap.items), 2)
        self.assertTrue(recap.has_companions)
        self.assertTrue(recap.companion_notice_zh)
        self.assertTrue(recap.companion_notice_en)
        self.assertFalse(recap.auto_promote_long_term)
        for item in recap.items:
            self.assertTrue(item.has_companions)
            self.assertTrue(item.companion_label_zh)
            self.assertTrue(item.companion_label_en)
            self.assertFalse(item.auto_promote_long_term)
        self.assertTrue(recompute_and_verify(recap, events).ok)

    def test_companion_flag_from_event_marker_propagates_and_caught_if_missing(self):
        events = _sample_events('trip-pair')
        events[0] = replace(events[0], has_companions=True)
        recap = build_trip_recap('trip-pair', events)
        self.assertTrue(recap.has_companions)
        self.assertFalse(recap.auto_promote_long_term)
        self.assertTrue(recompute_and_verify(recap, events).ok)

        # Stripping has_companions on recap must fail verification
        stripped = replace(recap, has_companions=False)
        check = recompute_and_verify(stripped, events)
        self.assertFalse(check.ok)
        self.assertIn('missing_companion_flag', check.mismatches)

    def test_unseen_recap_defers_to_next_trip_and_clears_after_seen(self):
        events = _sample_events('trip-unseen')
        recap = build_trip_recap('trip-unseen', events)

        pending = pending_recap_for_next_trip(recap, seen_at=None)
        self.assertIsNotNone(pending)
        self.assertEqual(pending.status, STATUS_PENDING_SHOW)
        self.assertEqual(pending.trip_id, 'trip-unseen')
        self.assertFalse(pending.auto_promote_long_term)
        self.assertEqual(pending.to_dict()['status'], STATUS_PENDING_SHOW)

        # Passing explicit seen_at clears the pending prompt
        self.assertIsNone(pending_recap_for_next_trip(recap, seen_at='2026-12-22T18:00:00Z'))

        # Marking recap seen persists cleared state even when seen_at arg is omitted or empty string
        seen_recap = mark_recap_seen(recap, datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc))
        self.assertIsNotNone(seen_recap.seen_at)
        self.assertIsNone(pending_recap_for_next_trip(seen_recap))
        self.assertIsNone(pending_recap_for_next_trip(seen_recap, seen_at=''))
        self.assertIsNone(pending_recap_for_next_trip(seen_recap, seen_at='   '))

        # PendingRecapPrompt structurally enforces auto_promote_long_term=False
        with self.assertRaises(ValueError):
            PendingRecapPrompt(STATUS_PENDING_SHOW, 'trip-unseen', recap, False, auto_promote_long_term=True)

        # Empty recap never produces a deferred prompt
        empty = build_trip_recap('trip-empty', [])
        self.assertIsNone(pending_recap_for_next_trip(empty))


if __name__ == '__main__':
    unittest.main()
