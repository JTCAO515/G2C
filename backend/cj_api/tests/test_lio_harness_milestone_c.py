"""#3589 Lio Harness 2.0 · Milestone C + Codex P1 #4 / #5 tests:
1. Memory System 2.0 (4D orthogonal metadata + temporal validity + strict isolation + MEMORY-RUN-CONSUME@3 compat).
2. Sleep-time offline consolidation (`memory_jobs` / `run_worker` job builder, dedup, `superseded_by`, auto-expiry,
   `user_locked` tombstone non-resurrection, refreshed `What Lio knows about you` summary, `memory_toast`).
3. Scan `visual_input` (`image_crop`, `barcode`, `manual_quote`) native main-loop integration (`shop_assist`, `menu`).
4. Codex P1 #4 `ActiveDecisionState` (9 fields, cross-turn continuity, auto-invalidation, 3-way epistemic separation).
5. Codex P1 #5 `OR-Tools 9.15` (`cj_feasibility.rich_solver`) in `trip_draft_plan` & `RapidFuzz`/fallback in `lio_city`.
"""
from datetime import date
import json
import unittest
from unittest import mock

from cj_api import lio_city, lio_memory_prose, lio_memory_v2 as mem2
from cj_api.lio_harness import (
    Ports,
    TurnRequest,
    TurnState,
    active_decision as ad,
    blocks,
    cards,
    context as context_module,
    decision,
    feasibility_adapter,
    handle_turn,
    intents,
    router,
    switch,
    visual,
)
from cj_api.lio_harness.data import (
    City,
    FileEntry,
    TravelerFile,
    TripFile,
    VisualInput,
    WriteStatus,
)
from cj_api.lio_harness.gate import safety_gate
from cj_api.lio_harness.testing import FixedState, ListTrace, ScriptedModel, TableTools, ports
from cj_memory_jobs import consolidation

TODAY = date(2026, 12, 23)
TOMORROW = date(2026, 12, 24)
YESTERDAY = date(2026, 12, 22)


def _sample_city_catalog():
    return json.dumps({
        'status': '1',
        'infocode': '10000',
        'districts': [{
            'name': '中华人民共和国',
            'adcode': '100000',
            'level': 'country',
            'districts': [
                {
                    'name': '浙江省',
                    'adcode': '330000',
                    'level': 'province',
                    'districts': [
                        {'name': '杭州市', 'adcode': '330100', 'level': 'city', 'districts': []},
                        {'name': '苏州市', 'adcode': '320500', 'level': 'city', 'districts': []},
                    ],
                },
                {
                    'name': '上海市',
                    'adcode': '310000',
                    'level': 'province',
                    'districts': [],
                },
            ],
        }],
    }, ensure_ascii=False).encode('utf-8')


class MemoryV2IsolationTests(unittest.TestCase):
    def test_four_dimensions_and_isolation_redlines(self):
        cases = (
            ('帮我翻译我不吃牛肉', 'turn_only', 'self', False, False, 'translation_or_relay'),
            ("Please translate: I don't eat beef", 'turn_only', 'self', False, False, 'translation_or_relay'),
            ('妻子不吃牛肉', 'journey', 'companion', True, False, 'companion_subject'),
            ('My wife avoids spicy food', 'journey', 'companion', True, False, 'companion_subject'),
            ('给朋友买无糖茶', 'journey', 'gift_recipient', True, False, 'gift_recipient'),
            ('Buying sugar-free tea as a gift for my friend', 'journey', 'gift_recipient', True, False, 'gift_recipient'),
            ('今天不想走', 'day_exception', 'self', True, False, 'day_exception'),
            ('Too tired today, skip walking', 'day_exception', 'self', True, False, 'day_exception'),
            ("Don't want to walk today", 'day_exception', 'self', True, False, 'day_exception'),
            ('I just want to rest today', 'day_exception', 'self', True, False, 'day_exception'),
            ('我只是想今天歇一天', 'day_exception', 'self', True, False, 'day_exception'),
            ('明天不想走', 'day_exception', 'self', True, False, 'day_exception'),
            ('Wife likes quiet hotels', 'journey', 'companion', True, False, 'companion_subject'),
            ('买点茶叶送人', 'journey', 'gift_recipient', True, False, 'gift_recipient'),
            ('我对花生过敏', 'turn_only', 'self', False, False, 'sensitive_redline'),
        )
        for text, exp_scope, exp_subject, exp_persist, exp_lt_self, exp_reason in cases:
            with self.subTest(text=text):
                verdict = mem2.classify_write_policy(text, scope='long_term', subject='self', today=TODAY)
                self.assertEqual(verdict.scope, exp_scope)
                self.assertEqual(verdict.subject, exp_subject)
                self.assertEqual(verdict.allow_persist, exp_persist)
                self.assertEqual(verdict.allow_long_term_self, exp_lt_self)
                self.assertEqual(verdict.reason, exp_reason)
                if exp_scope == 'day_exception':
                    expected_exp = TOMORROW if '明天' in text else TODAY
                    self.assertEqual(verdict.expires_at, expected_exp)

    def test_normal_self_preference_allowed_and_inferred_stays_pending(self):
        rec = mem2.MemoryRecord(
            id='r1', source_id='s1', source_version=1,
            slot='travel.pace', text='Prefer relaxed morning pace',
            scope='long_term', subject='self', provenance='user_confirmed',
            temporal=mem2.TemporalValidity(valid_from=TODAY),
        )
        self.assertTrue(mem2.can_persist_long_term_self(rec))
        inferred = mem2.MemoryRecord(
            id='r2', source_id='s2', source_version=1,
            slot='travel.pace', text='Prefers museums',
            scope='long_term', subject='self', provenance='inferred_pending',
            temporal=mem2.TemporalValidity(valid_from=TODAY),
        )
        self.assertFalse(mem2.can_persist_long_term_self(inferred))

    def test_memory_prose_v3_compat_respects_v2_fields(self):
        kept = mem2.MemoryRecord(
            id='m1', source_id='s-ok', source_version=1,
            slot='lodging.style', text='安静的酒店',
            scope='long_term', subject='self', provenance='user_confirmed',
            temporal=mem2.TemporalValidity(valid_from=YESTERDAY),
        )
        superseded = mem2.MemoryRecord(
            id='m2', source_id='s-old', source_version=1,
            slot='lodging.style', text='市中心的酒店',
            scope='long_term', subject='self', provenance='user_stated',
            temporal=mem2.TemporalValidity(valid_from=YESTERDAY, superseded_by='m1'),
        )
        companion = mem2.MemoryRecord(
            id='m3', source_id='s-wife', source_version=1,
            slot='diet.taste', text='清淡口味',
            scope='long_term', subject='companion', provenance='user_stated',
        )
        locked = mem2.MemoryRecord(
            id='m4', source_id='s-lock', source_version=1,
            slot='travel.pace', text='快节奏',
            scope='long_term', subject='self', provenance='user_stated', user_locked=True,
        )
        turn_only = mem2.MemoryRecord(
            id='m5', source_id='s-turn', source_version=1,
            slot='translate.note', text='我不吃牛肉',
            scope='turn_only', subject='self', provenance='user_stated',
        )
        items = [r.to_prose_item() for r in (kept, superseded, companion, locked, turn_only)]
        items = [i for i in items if i is not None]
        # Inject an explicit raw MemoryItem with superseded_by / user_locked / non-self long_term to test prose guard.
        items.extend([
            lio_memory_prose.MemoryItem('s-sup', 1, 'diet.spicy', '微辣', superseded_by='m1'),
            lio_memory_prose.MemoryItem('s-locked', 1, 'diet.spicy', '特辣', user_locked=True),
            lio_memory_prose.MemoryItem('s-future', 1, 'diet.spicy', '不辣', valid_from=TOMORROW),
            lio_memory_prose.MemoryItem('s-pend', 1, 'diet.spicy', '少辣', provenance='inferred_pending'),
            lio_memory_prose.MemoryItem('s-comp', 1, 'diet.taste', '甜口', extent='long_term', subject='companion'),
        ])
        prose = lio_memory_prose.render_memory_prose(items, today=TODAY, locale='zh')
        self.assertIsNotNone(prose)
        self.assertEqual(prose.sources, (('s-ok', 1),))
        lio_memory_prose.validate_memory_prose_message(prose.message)


class ConsolidationAndToastTests(unittest.TestCase):
    def test_consolidation_dedups_supersedes_expires_and_respects_tombstones(self):
        records = (
            mem2.MemoryRecord('r_old', 's1', 1, 'travel.pace', '快节奏', 'long_term', 'self', 'user_stated',
                              mem2.TemporalValidity(valid_from=date(2026, 12, 1))),
            mem2.MemoryRecord('r_new', 's2', 1, 'travel.pace', '慢节奏', 'long_term', 'self', 'user_confirmed',
                              mem2.TemporalValidity(valid_from=date(2026, 12, 20))),
            mem2.MemoryRecord('r_dup', 's3', 1, 'travel.pace', ' 慢节奏 ', 'long_term', 'self', 'user_stated',
                              mem2.TemporalValidity(valid_from=date(2026, 12, 19))),
            mem2.MemoryRecord('r_inferred', 's4', 1, 'travel.pace', '极限特种兵', 'long_term', 'self', 'inferred_pending',
                              mem2.TemporalValidity(valid_from=date(2026, 12, 23))),
            mem2.MemoryRecord('r_day_exp', 's5', 1, 'day.walk', '今天不想走', 'day_exception', 'self', 'user_stated',
                              mem2.TemporalValidity(valid_from=YESTERDAY, expires_at=YESTERDAY)),
            mem2.MemoryRecord('r_trip_exp', 's6', 1, 'trip.hotel', '住虹桥', 'journey', 'self', 'user_stated',
                              mem2.TemporalValidity(valid_from=date(2026, 12, 10), expires_at=YESTERDAY)),
            mem2.MemoryRecord('r_wife', 's7', 1, 'diet.taste', '清淡', 'journey', 'companion', 'user_stated',
                              mem2.TemporalValidity(valid_from=TODAY, expires_at=date(2026, 12, 30))),
            mem2.MemoryRecord('r_locked', 's8', 1, 'lodging.style', '青旅', 'long_term', 'self', 'user_stated',
                              user_locked=True, deleted=True),
        )
        res = consolidation.consolidate(records, as_of=TODAY, trigger='post_trip')
        active_ids = {r.id for r in res.active_records}
        self.assertIn('r_new', active_ids)
        self.assertIn('r_wife', active_ids)
        self.assertNotIn('r_old', active_ids)
        self.assertNotIn('r_dup', active_ids)
        self.assertNotIn('r_inferred', active_ids)
        self.assertNotIn('r_day_exp', active_ids)
        self.assertNotIn('r_trip_exp', active_ids)
        self.assertNotIn('r_locked', active_ids)
        self.assertIn('r_dup', res.merged_ids)
        self.assertIn(('r_old', 'r_new'), res.superseded_pairs)
        self.assertIn('r_day_exp', res.expired_ids)
        self.assertIn('r_trip_exp', res.expired_ids)
        # Summary is strictly "about you" (excludes companion & locked & expired).
        summary = consolidation.format_known_summary(res, locale='zh')
        self.assertIn('慢节奏', summary)
        self.assertNotIn('清淡', summary)
        self.assertNotIn('青旅', summary)
        # Replaying the deleted/locked memory NEVER resurrects it.
        replay = (*res.records, mem2.MemoryRecord(
            'r_locked_clone', 's9', 1, 'lodging.style', '青旅', 'long_term', 'self', 'user_confirmed',
            temporal=mem2.TemporalValidity(valid_from=TODAY),
        ))
        res2 = consolidation.consolidate(replay, tombstones=res.tombstones, as_of=TODAY, trigger='idle')
        self.assertIn('r_locked_clone', res2.blocked_resurrections)
        self.assertNotIn('r_locked_clone', {r.id for r in res2.active_records})
        # Job descriptor targets existing memory_jobs / run_worker (never Procrastinate).
        job = consolidation.build_consolidation_job('scope-1', trigger='idle', as_of=TODAY, cursor_epoch=3)
        self.assertEqual(job['queue'], 'memory_jobs')
        self.assertEqual(job['runner'], 'run_worker')
        self.assertEqual(job['version'], consolidation.JOB_VERSION)
        self.assertTrue(res.toast_candidates)
        for toast in res.toast_candidates:
            self.assertEqual(blocks.check_block(toast), ())

    def test_consolidation_expires_missing_expiry_day_exception_and_post_trip_journey_and_splits_pending(self):
        records = (
            mem2.MemoryRecord('d_past', 's1', 1, 'day.walk', '歇一天', 'day_exception', 'self', 'user_stated',
                              mem2.TemporalValidity(valid_from=date(2026, 12, 1), expires_at=None)),
            mem2.MemoryRecord('d_none', 's2', 1, 'day.rest', '不想走', 'day_exception', 'self', 'user_stated',
                              mem2.TemporalValidity(valid_from=None, expires_at=None)),
            mem2.MemoryRecord('d_today_none', 's3', 1, 'day.slow', '想慢逛', 'day_exception', 'self', 'user_stated',
                              mem2.TemporalValidity(valid_from=TODAY, expires_at=None)),
            mem2.MemoryRecord('j_no_exp', 's4', 1, 'trip.hotel', '住静安', 'journey', 'self', 'user_stated',
                              mem2.TemporalValidity(valid_from=date(2026, 12, 10), expires_at=None)),
            mem2.MemoryRecord('j_future', 's5', 1, 'trip.next', '住西湖', 'journey', 'self', 'user_stated',
                              mem2.TemporalValidity(valid_from=TODAY, expires_at=date(2026, 12, 30))),
            mem2.MemoryRecord('p_only', 's6', 1, 'art.museum', '喜欢美术馆', 'long_term', 'self', 'inferred_pending',
                              mem2.TemporalValidity(valid_from=TODAY)),
        )
        # Idle: journey without expires_at stays active; missing-expiry day_exception expires; inferred_pending goes to pending_records.
        idle_res = consolidation.consolidate(records, as_of=TODAY, trigger='idle')
        idle_active = {r.id for r in idle_res.active_records}
        self.assertIn('j_no_exp', idle_active)
        self.assertIn('j_future', idle_active)
        for did in ('d_past', 'd_none', 'd_today_none'):
            self.assertNotIn(did, idle_active)
            self.assertIn(did, idle_res.expired_ids)
        self.assertNotIn('p_only', idle_active)
        self.assertEqual([r.id for r in idle_res.pending_records], ['p_only'])
        # Replay d_none -> never renewed to TODAY.
        replayed = consolidation.consolidate(idle_res.records, as_of=TOMORROW, trigger='idle')
        self.assertNotIn('d_none', {r.id for r in replayed.active_records})
        # Post-trip: journey lacking explicit future expires_at expires; future journey remains active.
        post_res = consolidation.consolidate(records, as_of=TODAY, trigger='post_trip')
        post_active = {r.id for r in post_res.active_records}
        self.assertNotIn('j_no_exp', post_active)
        self.assertIn('j_no_exp', post_res.expired_ids)
        self.assertIn('j_future', post_active)
        self.assertNotIn('p_only', post_active)
        self.assertEqual([r.id for r in post_res.pending_records], ['p_only'])

    def test_consolidation_expired_records_never_resurrect_across_multi_round_replay(self):
        day_after = date(2026, 12, 25)
        # 1. post_trip + journey (valid_from=TODAY, expires_at=None) and (valid_from=TODAY, expires_at=TODAY)
        j_today = mem2.MemoryRecord(
            'j_today', 's1', 1, 'trip.hotel', '住外滩', 'journey', 'self', 'user_stated',
            mem2.TemporalValidity(valid_from=TODAY, expires_at=None),
        )
        j_exp_today = mem2.MemoryRecord(
            'j_exp_today', 's2', 1, 'trip.area', '逛静安', 'journey', 'self', 'user_stated',
            mem2.TemporalValidity(valid_from=TODAY, expires_at=TODAY),
        )
        post_round1 = consolidation.consolidate((j_today, j_exp_today), as_of=TODAY, trigger='post_trip')
        self.assertEqual(post_round1.expired_ids, ('j_exp_today', 'j_today'))
        self.assertEqual(post_round1.active_records, ())
        for rec in post_round1.records:
            self.assertEqual(rec.temporal.valid_from, YESTERDAY)
            self.assertEqual(rec.temporal.expires_at, YESTERDAY)
            self.assertTrue(rec.temporal.is_expired(TODAY))
            self.assertFalse(rec.is_active(TODAY))
        # Multi-round replay on same day, next day, and across triggers must never resurrect either journey.
        replayed = post_round1.records
        for replay_day, replay_trigger in ((TODAY, 'idle'), (TODAY, 'post_trip'), (TOMORROW, 'idle'), (day_after, 'manual')):
            res = consolidation.consolidate(replayed, as_of=replay_day, trigger=replay_trigger)
            self.assertEqual(res.active_records, ())
            self.assertEqual(res.expired_ids, ('j_exp_today', 'j_today'))
            replayed = res.records

        # 2. idle + day_exception (valid_from=TODAY, expires_at=None) with plain and '明天' text
        d_today_none = mem2.MemoryRecord(
            'd_today_none', 's3', 1, 'day.slow', '想慢逛', 'day_exception', 'self', 'user_stated',
            mem2.TemporalValidity(valid_from=TODAY, expires_at=None),
        )
        d_today_tmr_text = mem2.MemoryRecord(
            'd_today_tmr_text', 's4', 1, 'day.walk', '明天不想走', 'day_exception', 'self', 'user_stated',
            mem2.TemporalValidity(valid_from=TODAY, expires_at=None),
        )
        idle_round1 = consolidation.consolidate((d_today_none, d_today_tmr_text), as_of=TODAY, trigger='idle')
        self.assertEqual(idle_round1.expired_ids, ('d_today_none', 'd_today_tmr_text'))
        self.assertEqual(idle_round1.active_records, ())
        for rec in idle_round1.records:
            self.assertEqual(rec.temporal.valid_from, YESTERDAY)
            self.assertEqual(rec.temporal.expires_at, YESTERDAY)
            self.assertTrue(rec.temporal.is_expired(TODAY))
            self.assertFalse(rec.is_active(TODAY))
        replayed = idle_round1.records
        for replay_day, replay_trigger in ((TODAY, 'idle'), (TODAY, 'manual'), (TOMORROW, 'idle'), (day_after, 'idle')):
            res = consolidation.consolidate(replayed, as_of=replay_day, trigger=replay_trigger)
            self.assertEqual(res.active_records, ())
            self.assertEqual(res.expired_ids, ('d_today_none', 'd_today_tmr_text'))
            replayed = res.records

        # 3. idle + future day_exception (valid_from=TOMORROW, expires_at=None, text contains '明天')
        d_tom = mem2.MemoryRecord(
            'd_tom', 's5', 1, 'day.future', '明天不想走', 'day_exception', 'self', 'user_stated',
            mem2.TemporalValidity(valid_from=TOMORROW, expires_at=None),
        )
        fut_day1 = consolidation.consolidate((d_tom,), as_of=TODAY, trigger='idle')
        self.assertEqual(fut_day1.expired_ids, ())
        self.assertEqual(fut_day1.active_records, ())
        self.assertIsNone(fut_day1.records[0].temporal.expires_at)
        self.assertFalse(fut_day1.records[0].is_active(TODAY))
        self.assertFalse(fut_day1.records[0].is_active(TOMORROW))
        # Replay on TODAY stays clean; arriving at TOMORROW expires terminally and never resurrects.
        fut_day1_replay = consolidation.consolidate(fut_day1.records, as_of=TODAY, trigger='idle')
        self.assertEqual(fut_day1_replay.expired_ids, ())
        self.assertEqual(fut_day1_replay.active_records, ())
        fut_day2 = consolidation.consolidate(fut_day1_replay.records, as_of=TOMORROW, trigger='idle')
        self.assertEqual(fut_day2.expired_ids, ('d_tom',))
        self.assertEqual(fut_day2.active_records, ())
        self.assertEqual(fut_day2.records[0].temporal.valid_from, TODAY)
        self.assertEqual(fut_day2.records[0].temporal.expires_at, TODAY)
        self.assertTrue(fut_day2.records[0].temporal.is_expired(TOMORROW))
        self.assertFalse(fut_day2.records[0].is_active(TOMORROW))
        replayed = fut_day2.records
        for replay_day in (TOMORROW, day_after, date(2026, 12, 26)):
            res = consolidation.consolidate(replayed, as_of=replay_day, trigger='idle')
            self.assertEqual(res.active_records, ())
            self.assertEqual(res.expired_ids, ('d_tom',))
            replayed = res.records

        # 4. Invariant: post_trip + future journey (valid_from=TOMORROW, expires_at=None) is not falsely expired today.
        j_tom = mem2.MemoryRecord(
            'j_tom', 's6', 1, 'trip.next_start', '住西湖', 'journey', 'self', 'user_stated',
            mem2.TemporalValidity(valid_from=TOMORROW, expires_at=None),
        )
        fut_post = consolidation.consolidate((j_tom,), as_of=TODAY, trigger='post_trip')
        self.assertEqual(fut_post.expired_ids, ())
        self.assertEqual(fut_post.active_records, ())
        fut_post_tmr = consolidation.consolidate(fut_post.records, as_of=TOMORROW, trigger='post_trip')
        self.assertEqual(fut_post_tmr.expired_ids, ('j_tom',))
        self.assertEqual(fut_post_tmr.active_records, ())
        self.assertTrue(fut_post_tmr.records[0].temporal.is_expired(TOMORROW))
        fut_post_replay = consolidation.consolidate(fut_post_tmr.records, as_of=TOMORROW, trigger='idle')
        self.assertEqual(fut_post_replay.active_records, ())
        self.assertEqual(fut_post_replay.expired_ids, ('j_tom',))

    def test_memory_toast_unhashable_toast_id_dropped_without_type_error(self):
        composed = blocks.compose(
            'Noted.',
            memory_toasts=({'type': 'memory_toast', 'toast_id': ['bad'], 'summary': 'Bad', 'scope': 'long_term', 'subject': 'self'},),
        )
        self.assertEqual([b.type for b in composed], ['text'])

    def test_memory_toast_block_validation_and_isolation(self):
        good = blocks.MemoryToastBlock(
            toast_id='toast_r_new',
            summary='Updated saved preference (travel.pace): relaxed',
            scope='long_term',
            subject='self',
            actions=('undo', 'dismiss'),
        )
        self.assertEqual(blocks.check_block(good), ())
        self.assertTrue(blocks.needs_blocks_effect((blocks.TextBlock(body='OK.'), good)))
        encoded = blocks.effect((blocks.TextBlock(body='OK.'), good))
        decoded = blocks.wire(encoded)
        self.assertEqual([b['type'] for b in decoded['blocks']], ['text', 'memory_toast'])
        # Long-term non-self toast is strictly refused.
        bad_iso = blocks.MemoryToastBlock(
            toast_id='toast_bad',
            summary='Wife avoids beef',
            scope='long_term',
            subject='companion',
        )
        self.assertIn('block:isolation:long_term_non_self', blocks.check_block(bad_iso))
        # Toast does not consume the primary visual slot.
        pick = blocks.MediaPickCardBlock(
            subject_kind='city', primary_id='city_hz', primary_reason_keys=('scenic',),
            tradeoff='Busy weekends', verified_status='unknown',
        )
        self.assertEqual(blocks.check((blocks.TextBlock(body='Pick.'), pick, good)), ())


class VisualInputMainLoopTests(unittest.TestCase):
    def test_shop_visual_input_closes_shop_card_loop(self):
        vis = visual.visual_input_from_scan({
            'scan_mode': 'shop',
            'crop_label': 'West Lake Longjing Tea 250g',
            'barcode': '6901234567890',
            'quoted_price_cny': '280.00',
        })
        self.assertEqual(vis.input_kind, 'barcode')
        req = TurnRequest('run-vis-shop', 'scope-c', 'msg-v1', 'Is this price reasonable?', 'en', TODAY, visual_input=vis)
        p = ports(['Here is a neutral spec check. Quotes depend on grade, weight, and warranty.'], state=TurnState(memory='empty'))
        result = handle_turn(req, p)
        self.assertTrue(result.handled)
        self.assertEqual(result.trace['visual_input']['scan_mode'], 'shop')
        self.assertTrue(any(getattr(c, 'kind', None) == 'shop_assist' for c in result.reply.cards))
        shop_blocks = [b for b in result.reply.blocks if b.type == 'shop_card']
        self.assertEqual(len(shop_blocks), 1)
        self.assertEqual(shop_blocks[0].quoted_price_cny, '280.00')
        self.assertEqual(shop_blocks[0].barcode, '6901234567890')
        self.assertEqual(shop_blocks[0].mode, 'price_compare')
        # Context mentions neutral shop rule without altering prefix_key() stability.
        req_plain = TurnRequest('run-vis-shop', 'scope-c', 'msg-v2', 'Is this price reasonable?', 'en', TODAY)
        route = router.route_intent(req, TurnState(memory='empty'), safety_gate(req, TurnState(memory='empty')))
        ctx_vis = context_module.assemble(req, TurnState(memory='empty'), route, TableTools().definitions())
        ctx_plain = context_module.assemble(req_plain, TurnState(memory='empty'), route, TableTools().definitions())
        self.assertEqual(ctx_vis.prefix_key(), ctx_plain.prefix_key())
        self.assertIn('Shop scan rule:', ctx_vis.sections[6].text)

    def test_menu_visual_input_emits_phrase_hint_without_reading_allergy_memory(self):
        vis = visual.visual_input_from_scan({
            'scan_mode': 'menu',
            'input_kind': 'image_crop',
            'crop_label': '宫保鸡丁 Kung Pao Chicken',
            'ocr_excerpt': '宫保鸡丁 38元',
        })
        req = TurnRequest('run-vis-menu', 'scope-c', 'msg-v3', 'What is this dish?', 'en', TODAY, visual_input=vis)
        p = ports(['This dish is Kung Pao Chicken. Check ingredients directly with staff.'], state=TurnState(memory='not_granted'))
        result = handle_turn(req, p)
        self.assertTrue(result.handled)
        self.assertEqual(result.trace['visual_input']['scan_mode'], 'menu')
        self.assertTrue(any(getattr(c, 'kind', None) == 'save_phrase_hint' for c in result.reply.cards))
        self.assertIn('Menu scan rule:', result.trace['sections'][6]['text'])

    def test_shop_visual_input_rejects_forbidden_claims_in_label(self):
        vis = VisualInput(scan_mode='shop', input_kind='image_crop', crop_label='This is a fake scam watch')
        card = visual.shop_card_from_visual(vis)
        self.assertIsNotNone(card)
        self.assertNotIn('fake', card.item_label.casefold())
        self.assertNotIn('scam', card.item_label.casefold())


class ActiveDecisionStateTests(unittest.TestCase):
    def test_cross_turn_continuity_and_prefix_invariance(self):
        active = ad.ActiveDecisionState(
            goal='pick hotel near Bund',
            candidate_entities=('pl_sh_hotel_a', 'pl_sh_hotel_b'),
            top_pick='pl_sh_hotel_a',
            key_rationale=('24h_front_desk', 'metro_3min'),
            tradeoff='Smaller room than Hotel B',
            switch_condition='If arriving before 20:00 and wanting a larger room',
            pending_verification_slots=('late_checkin_verified',),
            linked_itinerary_version='v3',
            trip_date=TODAY,
            alt_pick='pl_sh_hotel_b',
        )
        self.assertFalse(active.is_long_term_memory_eligible())
        state_with = TurnState(trip=TripFile(saved=('Day 1 Bund',), version='v3'), active_decision=active, memory='empty')
        state_without = TurnState(trip=TripFile(saved=('Day 1 Bund',), version='v3'), memory='empty')
        req = TurnRequest('run-ad', 'scope-c', 'msg-ad1', '那家凌晨能进吗？', 'zh', TODAY)
        route = router.route_intent(req, state_with, safety_gate(req, state_with))
        ctx_with = context_module.assemble(req, state_with, route, TableTools().definitions())
        ctx_without = context_module.assemble(req, state_without, route, TableTools().definitions())
        self.assertEqual(ctx_with.prefix_key(), ctx_without.prefix_key())
        self.assertIn('top_pick=pl_sh_hotel_a', ctx_with.sections[6].text)
        self.assertIn("Lio's Picks", ctx_with.sections[7].text)
        self.assertIn('Lio Verified', ctx_with.sections[7].text)

    def test_auto_invalidation_on_version_date_replan_abandon(self):
        base = ad.ActiveDecisionState(
            goal='pick hotel',
            candidate_entities=('pl_sh_a',),
            top_pick='pl_sh_a',
            linked_itinerary_version='v1',
            trip_date=TODAY,
        )
        req = TurnRequest('r', 's', 'm', 'hello', 'en', TODAY)
        # Version drift.
        dec, reason = ad.resolve_active_decision(
            TurnState(trip=TripFile(version='v2'), active_decision=base), req,
        )
        self.assertIsNone(dec)
        self.assertEqual(reason, 'itinerary_version_change')
        # Date change.
        dec, reason = ad.resolve_active_decision(
            TurnState(trip=TripFile(version='v1'), active_decision=base),
            TurnRequest('r', 's', 'm', 'hello', 'en', TOMORROW),
        )
        self.assertIsNone(dec)
        self.assertEqual(reason, 'date_change')
        # Historical completed trip_save WITHOUT a higher baseline must NOT kill a brand-new ActiveDecisionState.
        dec, reason = ad.resolve_active_decision(
            TurnState(trip=TripFile(version='v1'), active_decision=base, writes=(WriteStatus('trip_save', 'Trip', 'done'),)),
            req,
        )
        self.assertEqual(dec, base)
        self.assertIsNone(reason)
        # Same baseline count as historical trip_save -> stays active.
        with_baseline = ad.ActiveDecisionState(
            goal='pick hotel',
            candidate_entities=('pl_sh_a',),
            top_pick='pl_sh_a',
            linked_itinerary_version='v1',
            trip_date=TODAY,
            baseline_trip_saves=1,
        )
        dec, reason = ad.resolve_active_decision(
            TurnState(trip=TripFile(version='v1'), active_decision=with_baseline, writes=(WriteStatus('trip_save', 'Trip', 'done'),)),
            req,
        )
        self.assertEqual(dec, with_baseline)
        self.assertIsNone(reason)
        # A NEW trip_save beyond baseline invalidates with 'replan'.
        dec, reason = ad.resolve_active_decision(
            TurnState(
                trip=TripFile(version='v1'),
                active_decision=with_baseline,
                writes=(WriteStatus('trip_save', 'Trip', 'done'), WriteStatus('trip_save', 'Trip', 'done')),
            ),
            req,
        )
        self.assertIsNone(dec)
        self.assertEqual(reason, 'replan')
        # Explicit trip_save event invalidates with 'replan'.
        dec, reason = ad.resolve_active_decision(
            TurnState(trip=TripFile(version='v1'), active_decision=base), req, event='trip_save',
        )
        self.assertIsNone(dec)
        self.assertEqual(reason, 'replan')
        # Explicit abandon.
        dec, reason = ad.resolve_active_decision(
            TurnState(trip=TripFile(version='v1'), active_decision=base), req, event='abandon',
        )
        self.assertIsNone(dec)
        self.assertEqual(reason, 'abandon')

    def test_turn_traces_active_decision_for_indeterminate_outcome(self):
        indeterminate_outcome = decision.DecisionOutcome(
            status='indeterminate',
            matrix={'pl_sh_a': {'late_checkin': 'unknown'}},
            verified_status='unknown',
            discriminating_question='arrival_time',
            fallback='ask',
        )
        with mock.patch.dict('os.environ', {switch.DECISION: '1'}):
            with mock.patch('cj_api.lio_harness.decision.decide_from_evidence', return_value=indeterminate_outcome):
                state = TurnState(
                    memory='empty',
                    decision_constraints=(decision.HardConstraint('late_checkin', 'covers_time', '23:30'),),
                )
                req = TurnRequest('run-indet', 'scope-c', 'msg-indet', 'Which hotel is better?', 'en', TODAY)
                result = handle_turn(req, ports(['Could you share your expected arrival time?'], state=state))
        self.assertTrue(result.handled)
        self.assertEqual(result.trace['decision']['status'], 'indeterminate')
        self.assertIn('active_decision', result.trace)
        self.assertIn('arrival_time', result.trace['active_decision']['pending_verification_slots'])
        self.assertFalse(result.trace['active_decision']['persisted_to_memory'])

    def test_recommendation_summary_separates_picks_verified_and_execution(self):
        outcome = decision.DecisionOutcome(
            status='decided', matrix={'pl_sh_a': {'late_checkin': 'satisfied'}},
            verified_status='verified', primary_id='pl_sh_a',
            primary_reason_keys=('24h_desk',), tradeoff='Higher nightly rate',
            alt_id='pl_sh_b', alt_when='If checking in before 20:00',
        )
        summary = ad.format_recommendation(outcome, verified_fields=('late_checkin',), execution_status='link_only')
        self.assertIsNotNone(summary)
        self.assertFalse(summary.booking_completed)
        rendered_zh = summary.render_text(locale='zh')
        self.assertIn("[Lio's Picks] 首选：pl_sh_a", rendered_zh)
        self.assertIn('换选条件：', rendered_zh)
        self.assertIn('[Lio Verified]', rendered_zh)
        self.assertIn('不代表已预订成功', rendered_zh)
        with self.assertRaises(ValueError):
            ad.RecommendationSummary(
                top_pick='pl_sh_a', key_rationale=('x',), tradeoff='y', switch_condition=None,
                alt_pick=None, lio_picks_label="Lio's Picks", lio_verified_status='verified',
                verified_fields=(), execution_status='link_only', booking_completed=True,
            )


class FeasibilityAndFuzzyCityTests(unittest.TestCase):
    def test_ortools_rich_solver_checks_draft_feasibility(self):
        # Feasible 2-stop day with 30-min transfer.
        ok_res = feasibility_adapter.check_draft_feasibility(
            day_count=1,
            visits=(
                feasibility_adapter.DraftVisitSpec('stop_a', 1, 3600, ((9 * 3600, 12 * 3600),)),
                feasibility_adapter.DraftVisitSpec('stop_b', 1, 3600, ((11 * 3600, 15 * 3600),)),
            ),
            transfers=(feasibility_adapter.DraftTransferSpec('stop_a', 'stop_b', 1800),),
            start_date=date(2026, 12, 23),  # Wednesday
        )
        self.assertIn(ok_res.status, ('CONDITIONAL_SCHEDULE', 'UNAVAILABLE'))
        self.assertEqual(ok_res.real_feasibility, 'UNKNOWN')
        if ok_res.status == 'CONDITIONAL_SCHEDULE':
            self.assertEqual(len(ok_res.placements), 2)
            self.assertIn('CJ-RICH-SCHEDULE', ok_res.solver_version)

        # Infeasible transfer / tight window conflict.
        bad_res = feasibility_adapter.check_draft_feasibility(
            day_count=1,
            visits=(
                feasibility_adapter.DraftVisitSpec('stop_a', 1, 7200, ((9 * 3600, 11 * 3600),)),
                feasibility_adapter.DraftVisitSpec('stop_b', 1, 3600, ((10 * 3600, 12 * 3600),)),
            ),
            transfers=(feasibility_adapter.DraftTransferSpec('stop_a', 'stop_b', 3600),),
            start_date=date(2026, 12, 23),
        )
        if bad_res.status != 'UNAVAILABLE':
            self.assertEqual(bad_res.status, 'CONFLICT')

        # Closed weekday conflict (2026-12-21 is Monday = 1).
        closed_res = feasibility_adapter.check_draft_feasibility(
            day_count=1,
            visits=(
                feasibility_adapter.DraftVisitSpec('museum', 1, 3600, ((9 * 3600, 17 * 3600),), closed_weekdays=(1,)),
            ),
            start_date=date(2026, 12, 21),
        )
        self.assertEqual(closed_res.status, 'CONFLICT')
        self.assertEqual(closed_res.reason, 'CLOSED_WEEKDAY_CONFLICT')
        self.assertEqual(closed_res.closed_conflicts, ('museum',))

        # Out-of-range day_index is skipped by closed-weekday pre-check (handed to rich_solver validation, not miscomputed).
        with self.assertRaises(ValueError):
            feasibility_adapter.check_draft_feasibility(
                day_count=1,
                visits=(
                    feasibility_adapter.DraftVisitSpec('museum', 2, 3600, ((9 * 3600, 17 * 3600),), closed_weekdays=(2,)),
                ),
                start_date=date(2026, 12, 21),  # day_index=2 would be Tuesday if unchecked
            )

    def test_trip_draft_plan_wires_feasibility_trace_and_conflict_note(self):
        with mock.patch.dict('os.environ', {switch.TRIP_PLAN: '1'}):
            state = TurnState(
                city=City('Shanghai', '310000'),
                memory='empty',
                draft_schedule={
                    'day_count': 1,
                    'start_date': date(2026, 12, 23),
                    'visits': (
                        feasibility_adapter.DraftVisitSpec('yu_garden', 1, 3600, ((9 * 3600, 16 * 3600),)),
                    ),
                },
            )
            req = TurnRequest('run-draft', 'scope-c', 'msg-d1', 'Plan a 1 day itinerary in Shanghai', 'en', TODAY)
            result = handle_turn(req, ports(['Draft preview: visit Yu Garden in the morning.'], state=state))
            self.assertTrue(result.handled)
            self.assertIn('feasibility', result.trace['trip_draft'])
            self.assertFalse(result.trace['trip_draft']['persisted'])
            self.assertEqual(result.trace['trip_draft']['feasibility']['real_feasibility'], 'UNKNOWN')
            conflict_state = TurnState(
                city=City('Shanghai', '310000'),
                memory='empty',
                draft_schedule={
                    'day_count': 1,
                    'start_date': date(2026, 12, 21),
                    'visits': (
                        feasibility_adapter.DraftVisitSpec('museum', 1, 3600, ((9 * 3600, 17 * 3600),), closed_weekdays=(1,)),
                    ),
                },
            )
            conflict_res = handle_turn(req, ports(['Draft preview: museum is closed Monday.'], state=conflict_state))
            self.assertEqual(conflict_res.trace['trip_draft']['feasibility']['status'], 'CONFLICT')
            self.assertIn('CLOSED_WEEKDAY_CONFLICT', conflict_res.trace['sections'][6]['text'])

    def test_fuzzy_city_typo_tolerance_is_conservative(self):
        raw = _sample_city_catalog()
        # Strict resolve stays unchanged (not_found on typo).
        self.assertEqual(lio_city.resolve(raw, 'Hangzhoo')['status'], 'not_found')
        # Fuzzy fallback resolves as confirmation_required (never silent resolved).
        fuzzy = lio_city.resolve_fuzzy(raw, 'Hangzhoo')
        self.assertEqual(fuzzy['status'], 'confirmation_required')
        self.assertEqual(fuzzy['match_kind'], 'fuzzy')
        self.assertEqual(fuzzy['candidates'][0]['adcode'], '330100')
        self.assertIn(fuzzy['fuzzy_backend'], ('rapidfuzz', 'difflib'))
        # Short tokens and CJK never fuzzy match.
        self.assertEqual(lio_city.resolve_fuzzy(raw, 'Hng')['status'], 'not_found')
        self.assertEqual(lio_city.resolve_fuzzy(raw, '杭洲')['status'], 'not_found')

    def test_harness_switch_remains_default_off(self):
        self.assertFalse(switch.harness_enabled('scope-c', environ={}))


if __name__ == '__main__':
    unittest.main()
