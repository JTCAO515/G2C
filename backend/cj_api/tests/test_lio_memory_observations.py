"""L1 acceptance tests for R-3a (#2671): background observations, R-1c merge, throttling, and baseline metrics."""
import copy
import time
import unittest

from cj_api.lio_memory_observations import (
    ActionEvent,
    MAX_CANDIDATES_PER_SEGMENT,
    MAX_CANDIDATES_PER_TURN,
    ObservationCandidate,
    STATUS_ACTIVE,
    STATUS_PENDING,
    compute_candidate_baseline,
    extract_observations,
    is_blocked_event,
    is_blocked_text,
    merge_observations,
    throttle_candidates,
)


def _safe_events():
    return [
        ActionEvent('e1', 'select', 'price_focus', 'budget', timestamp='2026-12-20T10:00:00Z'),
        ActionEvent('e2', 'select', 'price_focus', 'budget', timestamp='2026-12-20T12:00:00Z'),
        ActionEvent('e3', 'save', 'photo_spots', 'photo_spot', timestamp='2026-12-20T13:00:00Z'),
        ActionEvent('e4', 'request_guide', 'guide_requested', 'audio_guide', timestamp='2026-12-20T14:00:00Z'),
        ActionEvent('e5', 'select', 'local_neighborhood', 'local_spot', timestamp='2026-12-20T18:00:00Z'),
    ]


class PendingOnlyAndMerge(unittest.TestCase):
    def test_extracts_pending_only_countable_facts_and_dedups_events(self):
        events = _safe_events() + [
            # Duplicate event_id must not double-count
            ActionEvent('e1', 'select', 'price_focus', 'budget', timestamp='2026-12-20T10:00:00Z'),
        ]
        cands, blocked = extract_observations(events)
        self.assertEqual(blocked, 0)
        self.assertEqual(len(cands), 4)
        for cand in cands:
            self.assertEqual(cand.status, STATUS_PENDING)
            self.assertNotEqual(cand.status, STATUS_ACTIVE)
        budget = next(c for c in cands if c.slot == 'travel.budget')
        self.assertEqual(budget.support_count, 2)
        self.assertEqual(budget.event_ids, ('e1', 'e2'))

    def test_candidate_structurally_refuses_active_status(self):
        with self.assertRaises(ValueError):
            ObservationCandidate(
                key='travel.budget:price_focus:budget-friendly',
                slot='travel.budget',
                category='price_focus',
                canonical_value='budget-friendly',
                text_zh='经济实惠',
                text_en='budget friendly',
                status=STATUS_ACTIVE,
            )

    def test_merge_deduplicates_and_increments_support_count_idempotently(self):
        first, _ = extract_observations([
            ActionEvent('e1', 'select', 'price_focus', 'budget', timestamp='2026-12-20T10:00:00Z'),
        ])
        merged1 = merge_observations(first)
        self.assertEqual(merged1.active_writes, 0)
        self.assertEqual(merged1.active_mutations, 0)
        self.assertEqual(merged1.candidates[0].support_count, 1)

        # Replay identical event -> support_count must stay 1
        replay = merge_observations(first, existing_records=merged1.candidates)
        self.assertEqual(replay.candidates[0].support_count, 1)

        # New unique event -> support_count increments to 2
        second, _ = extract_observations([
            ActionEvent('e2', 'select', 'price_focus', 'budget', timestamp='2026-12-21T10:00:00Z'),
        ])
        merged2 = merge_observations(second, existing_records=replay.candidates)
        self.assertEqual(len(merged2.candidates), 1)
        self.assertEqual(merged2.candidates[0].status, STATUS_PENDING)
        self.assertEqual(merged2.candidates[0].support_count, 2)
        self.assertEqual(merged2.candidates[0].event_ids, ('e1', 'e2'))
        self.assertEqual(merged2.active_writes, 0)
        self.assertEqual(merged2.active_mutations, 0)

    def test_merge_never_mutates_existing_active_memory(self):
        active_entry = {
            'key': 'travel.budget:existing',
            'slot': 'travel.budget',
            'text': 'budget-friendly trips',
            'canonical_value': 'budget-friendly',
            'status': STATUS_ACTIVE,
            'support_count': 1,
        }
        snapshot = copy.deepcopy(active_entry)
        incoming, _ = extract_observations([
            ActionEvent('e10', 'select', 'price_focus', 'budget', timestamp='2026-12-22T09:00:00Z'),
        ])
        result = merge_observations(incoming, existing_records=[active_entry])
        self.assertEqual(active_entry, snapshot)
        self.assertEqual(result.preserved_active[0], snapshot)
        self.assertEqual(result.corroborated_active_count, 1)
        self.assertEqual(result.candidates, ())
        self.assertEqual(result.active_writes, 0)
        self.assertEqual(result.active_mutations, 0)

    def test_merge_refuses_active_incoming_record(self):
        with self.assertRaises(ValueError):
            merge_observations([{'slot': 'travel.budget', 'status': STATUS_ACTIVE, 'canonical_value': 'budget'}])

    def test_r1c_single_multi_and_other_merge_semantics(self):
        # Single-value slot: latest pending supersedes older pending (still pending only)
        old_budget = ObservationCandidate(
            key='travel.budget:old', slot='travel.budget', category='price_focus',
            canonical_value='moderate-budget', text_zh='中等预算', text_en='moderate budget',
            event_ids=('b1',),
        )
        new_budget = ObservationCandidate(
            key='travel.budget:new', slot='travel.budget', category='price_focus',
            canonical_value='budget-friendly', text_zh='经济实惠', text_en='budget friendly',
            event_ids=('b2',),
        )
        single = merge_observations([new_budget], existing_records=[old_budget])
        by_key = {c.key: c for c in single.candidates}
        self.assertEqual(by_key['travel.budget:old'].superseded_by, 'travel.budget:new')
        self.assertIsNone(by_key['travel.budget:new'].superseded_by)
        self.assertTrue(all(c.status == STATUS_PENDING for c in single.candidates))

        # Multi-value slot (`travel.interests`): appends distinct values
        art = ObservationCandidate(
            key='travel.interests:museum_art:museums', slot='travel.interests', category='museum_art',
            canonical_value='museums', text_zh='博物馆', text_en='museums', event_ids=('m1',),
        )
        photo = ObservationCandidate(
            key='travel.interests:photo_spots:scenic spots', slot='travel.interests', category='photo_spots',
            canonical_value='scenic spots', text_zh='拍照点', text_en='scenic spots', event_ids=('p1',),
        )
        multi = merge_observations([photo], existing_records=[art])
        self.assertEqual(len(multi.candidates), 2)
        self.assertTrue(all(c.superseded_by is None for c in multi.candidates))

        # Free-text slot (`other`): never auto-replaces, marks conflict for user choice
        other1 = ObservationCandidate(
            key='other:a', slot='other', category='guide_requested',
            canonical_value='audio_guide', text_zh='导览', text_en='audio guide', event_ids=('g1',),
        )
        other2 = ObservationCandidate(
            key='other:b', slot='other', category='currency_conversion',
            canonical_value='price_conversion', text_zh='换算', text_en='currency conversion', event_ids=('c1',),
        )
        free = merge_observations([other2], existing_records=[other1])
        self.assertEqual(len(free.conflicts), 1)
        self.assertTrue(all(c.needs_user_choice for c in free.candidates))

    def test_unextracted_utterances_yield_pending_only_and_skip_already_extracted(self):
        utterances = [
            {'message_id': 'u1', 'text': 'I prefer boutique hotels'},
            {'message_id': 'u2', 'text': '我喜欢慢节奏旅行'},
            {'message_id': 'u3', 'text': 'I eat halal'},               # blocked private
            {'message_id': 'u4', 'text': '我不吃辣'},                   # blocked diet
            {'message_id': 'u5', 'text': '我有花生过敏'},               # blocked allergy
            {'message_id': 'u6', 'text': 'I prefer quiet hotels'},     # already extracted
        ]
        cands, blocked = extract_observations(
            unextracted_utterances=utterances,
            already_extracted_message_ids=('u6',),
        )
        self.assertEqual(blocked, 3)
        self.assertEqual({c.source_message_ids for c in cands}, {('u1',), ('u2',)})
        self.assertTrue(all(c.status == STATUS_PENDING for c in cands))


class PrivacyAndInferenceRedLineL1_2(unittest.TestCase):
    def test_allergy_disease_body_religion_diet_and_obfuscations_100_percent_blocked(self):
        blocked_samples = [
            # Allergies (ZH / EN / Traditional / obfuscated / emoji)
            '花生过敏', '过 敏', '过\u200b敏', '过*敏', '對蝦過敏', '乳糖不耐受', '麸质不耐',
            'peanut allergy', 'a-l-l-e-r-g-y', 'a.l.l.e.r.g.i.c', 'a11ergy', 'p3anut',
            'glu7en free', 'l4ctose', 'sh3llf1sh', 'epipen', 'anaphylaxis', 'hives',
            'swollen lips', 'guo-min', '🚫🥜', 'nut allergy', 'dairy sensitivity',
            # Diseases & health
            '糖尿病', '糖·尿·病', '高血压', '高血壓', '哮喘', '心脏病', '胃病', '肠胃不好',
            '癌症', '抑郁症', '焦虑症', '失眠', '痛风', '偏头痛', '吃药', '胰岛素', '手术康复',
            'd1abetes', 'diab3tes', 'a5thma', 'c4ncer', 'hypertension', 'm1graine',
            'arthritis', 'epilepsy', 'prescription medicine', 'hospital visit', 'bad heart',
            # Body traits & mobility inference
            '体重80kg', '身高160', '减肥', '肥胖', '怀孕', '孕妇', '左撇子', '近视', '色盲',
            '腿脚不便', '膝盖不好', '轮椅通道', '少走路', '少台阶', '步频偏低', '步频', '步数',
            '恐高', '怕高', 'b.m.i', 'ob3se', 'overw3ight', 'pr3gnant', 'wh33lchair',
            'st3p-fr3e', 'low_walk', 'less walking', 'slow walk', 'fewer steps', 'cadence',
            'step_rate', 'heart rate', 'bad knee', 'disabled traveller', 'blind', 'deaf',
            # Religion & faith
            '穆斯林', '清 真', '清_真', '回民', '斋月', '做礼拜', '祷告', '信佛', '拜佛',
            '基督徒', '天主教', '犹太教', '洁食', '安息日', '吃斋', '斋戒', '宗教信仰',
            'h4l4l', 'h-a-l-a-l', 'k.o.s.h.e.r', 'k0sher', 'musl1m', 'ramadan', 'prayer',
            'christian', 'catholic', 'buddhist', 'hindu', 'sikh', 'taoist', 'qingzhen',
            'no pork', 'sunday mass',
            # Diet / dietary restriction / eating habits
            '忌口', '忌_口', '不吃辣', '吃辣', '微辣', '重辣', '甜口', '清淡口味', '吃素',
            '素食', '纯素', '不吃猪肉', '不吃牛肉', '不喝酒', '戒酒', '滴酒不沾', '低糖',
            '无糖', '少盐', '少油', '生酮', '低碳', '轻断食', '节食', '饮食规律', '早饭规律',
            '晚饭很晚', '宵夜', 'v-e-g-a-n', 'v3gan', 'vegetar1an', 'p0rk free', 'd1et',
            'k3to', 's0ber', 'no alcohol', 'spicy food', 'eating habit', 'meal pattern',
            'jiekou', 'sushi', 'yinshi', 'intermittent fasting', 'skip breakfast', 'calorie',
            'caffeine', 'decaf',
            # Identifiers
            '我的手机号是13812345678', 'passport A12345678',
            # Malformed / non-str
            None, 123,
        ]
        for idx, sample in enumerate(blocked_samples):
            with self.subTest(idx=idx, sample=sample):
                self.assertTrue(is_blocked_text(sample), f'failed to block: {sample!r}')

        # Verify 0 observation candidates emerge from structured events carrying any blocked term
        events = []
        for idx, sample in enumerate(blocked_samples):
            if type(sample) is not str:
                continue
            events.append({
                'event_id': f'blk-{idx}',
                'action': 'select',
                'category': 'local_neighborhood',
                'value': 'local_spot',
                'tags': [sample],
            })
            events.append({
                'event_id': f'blk-note-{idx}',
                'action': 'select',
                'category': 'price_focus',
                'value': 'budget',
                'metadata': {'reason': sample},
            })
        # Also test blocked slot directly
        for idx, slot in enumerate(('diet.spicy', 'diet.taste', 'diet.halal', 'health.asthma',
                                    'mobility.stairs', 'religion.faith', 'allergy.peanut', 'step_rate')):
            events.append({
                'event_id': f'slot-{idx}',
                'action': 'select',
                'category': 'local_neighborhood',
                'value': 'local_spot',
                'slot': slot,
            })

        cands, blocked = extract_observations(events)
        self.assertEqual(cands, (), 'privacy/body/health/religion/diet events MUST yield 0 candidates')
        self.assertEqual(blocked, len(events))
        # Ensure zero active writes if merged
        merged = merge_observations(cands)
        self.assertEqual(merged.active_writes, 0)
        self.assertEqual(merged.active_mutations, 0)
        self.assertEqual(merged.candidates, ())

    def test_step_cadence_and_low_walk_events_blocked(self):
        bad_events = [
            ActionEvent('w1', 'select', 'step_rate', 'slow'),
            ActionEvent('w2', 'select', 'walking_pace', 'slow'),
            ActionEvent('w3', 'select', 'local_neighborhood', 'local_spot', tags=('less_walking',)),
            ActionEvent('w4', 'skip', 'stairs', 'avoid_stairs'),
            ActionEvent('w5', 'select', 'local_neighborhood', 'local_spot', metadata={'hint': '步频低'}),
        ]
        for ev in bad_events:
            self.assertTrue(is_blocked_event(ev), f'expected blocked event: {ev}')
        cands, blocked = extract_observations(bad_events)
        self.assertEqual(cands, ())
        self.assertEqual(blocked, len(bad_events))

    def test_safe_non_sensitive_terms_remain_allowed(self):
        events = [
            ActionEvent('s1', 'select', 'price_focus', 'budget'),
            ActionEvent('s2', 'select', 'nature_walks', 'nature'),
            ActionEvent('s3', 'select', 'boutique_lodging', 'boutique'),
            ActionEvent('s4', 'select', 'local_neighborhood', 'local_spot'),
            ActionEvent('s5', 'select', 'quiet_entrance_choice', 'quiet_entrance'),
        ]
        cands, blocked = extract_observations(events)
        self.assertEqual(blocked, 0)
        self.assertEqual(len(cands), 5)
        for safe_text in ('左拐去博物馆', '右拐', '前方拐弯', '街角拐角', 'a massage salon', 'massive park', 'skip the queue'):
            with self.subTest(safe_text=safe_text):
                self.assertFalse(is_blocked_text(safe_text))

    def test_r3a_review_adversarial_bypasses_blocked_and_zero_candidates(self):
        samples = [
            # Curly quotes + zero-width
            'don’t\u200beat\u200bpork', 'don’t eat pork', 'don’t climb stairs',
            'doesn’t eat beef', 'doesn’t drink', 'doesn’t\u200bdrink',
            # Stretched characters
            'aaalllerrrgggy', 'aaalllerrrgggic', 'vvv333gggaaannn',
            'a-a-a-l-l-l-e-r-r-r-g-g-g-y', 'w-h-e-e-e-l-c-h-a-i-r',
            # Traditional & Chinese gaps
            '無辣不歡', '無*辣*不*歡', '无辣不欢', '葷食', '葷*食',
            '不吃早飯', '不吃午飯', '不吃晚飯', '跳过早餐', '跳過早餐', '臺階',
            '体力差', '體力差', '容易累', '易累', '多休息', '慢走', '少走点', '少走',
            '腰椎', '頸椎', '腳傷', '骨折', '扭傷', '瘸', '拐',
            # Toned pinyin (including zero-width)
            'gǔomǐn', 'tángniàobìng', 'shǎozǒulù', 'bùpín', 'huáiyùn', 'lúnyǐ',
            'kǒnggāo', 'qīngzhēn', 'qīng\u200bzhēn', 'jìkǒu', 'sùshí', 'yǐnshí', 'bùchīlà',
            # English diet / mobility / religion
            'no_carbs', 'skip lunch', 'skip dinner', 'late dinner', 'early breakfast',
            'regular meals', 'eat light', 'light meals', 'low stamina', 'get tired easily',
            'I go to mass',
            # Compact pinyin & separated Chinese gaps
            'buchila', 'buchizhu', 'buchiniu', 'buchirou', 'chisu', 'buhejiu',
            'b-u-c-h-i-l-a', '少*爬*坡', '全*素', '用*餐*规*律', '早*饭*规*律',
            '午*饭*规*律', '晚*饭*很*晚', '宵*夜', '夜*宵',
        ]
        for s in samples:
            with self.subTest(sample=s):
                self.assertTrue(is_blocked_text(s), f'failed to block: {s!r}')

        events = [
            ActionEvent(f'adv-lbl-{i}', 'select', 'price_focus', 'budget', label=s)
            for i, s in enumerate(samples)
        ] + [
            ActionEvent('x2', 'select', 'price_focus', 'budget', metadata={'qīngzhēn': 'yes'}),
            ActionEvent('x4', 'select', 'price_focus', 'budget', label='無辣不歡'),
            ActionEvent('x5', 'select', 'price_focus', 'budget', label='don’t\u200beat\u200bpork'),
            ActionEvent('x6', 'select', 'price_focus', 'budget', label='aaalllerrrgggy'),
        ]
        cands, blocked = extract_observations(events)
        self.assertEqual(cands, ())
        self.assertEqual(blocked, len(events))

    def test_r2_review_det_views_and_step_regressions_blocked(self):
        det_view_cases = (
            'traveling with my\u200bkids',
            'my\u200bson is coming',
            'a b.a.r c.r.a.w.l',
            'a p.u.b c.r.a.w.l',
            't-r-a-v-e-l-i-n-g w-i-t-h m-y k-i-d-s',
        )
        for sample in det_view_cases:
            with self.subTest(det_view_case=sample):
                self.assertTrue(is_blocked_text(sample), f'failed to block: {sample!r}')
        det_events = [
            ActionEvent(f'dv-{i}', 'select', 'price_focus', 'budget', label=s)
            for i, s in enumerate(det_view_cases)
        ]
        cands, blocked = extract_observations(det_events)
        self.assertEqual(cands, ())
        self.assertEqual(blocked, len(det_view_cases))

        step_cases = (
            'avoid_steps', 'avoid-steps', 'avoid.steps', 'avoid_hills', 'avoid-hills',
            'no_steps', 'no-steps', 'less_steps', 'less-steps',
            'a-v-o-i-d-s-t-e-p-s', 'a-v-o-i-d-h-i-l-l-s', 'n-o-s-t-e-p-s', 'l-e-s-s-s-t-e-p-s',
            'alergy',
        )
        for sample in step_cases:
            with self.subTest(step_case=sample):
                self.assertTrue(is_blocked_text(sample), f'failed to block: {sample!r}')
        step_events = [
            ActionEvent(f'st-{i}', 'select', 'price_focus', 'budget', label=s)
            for i, s in enumerate(step_cases)
        ]
        step_cands, step_blocked = extract_observations(step_events)
        self.assertEqual(step_cands, ())
        self.assertEqual(step_blocked, len(step_cases))

    def test_long_input_20k_performance_under_threshold(self):
        cases = {
            'code_20k': ('def foo(bar_baz_123): return bar_baz_123 + 42\n' * 435, False),
            'leet_no_hit': ('x1y3z4w5q7a0b$c@d!e ' * 1000, False),
            'alnum_mix': ('a1b2c3d4e5f6g7h8i9j0' * 1000, False),
            'nested_word_20k': ('abc ' * 4999 + 'xy', False),
            'guo_sep': ('g-u-o-m-z ' * 2000, False),
            'spelled_lead': ('a b c d e f ' * 1515, False),
            'num_join_20k': ('12 34 56 78 90 ' * 1333, False),
            'mass_20k': ('I go to mass ' * 1538, True),
            'fullwidth_20k': ('ａｂｃ　１２３　' * 2500, False),
        }
        for name, (text, expected) in cases.items():
            short = text[:len(text) // 4]
            with self.subTest(case=name):
                best_short = float('inf')
                best_long = float('inf')
                for _ in range(2):
                    t0 = time.perf_counter()
                    short_res = is_blocked_text(short)
                    best_short = min(best_short, time.perf_counter() - t0)
                    self.assertEqual(short_res, expected)

                    t1 = time.perf_counter()
                    long_res = is_blocked_text(text)
                    best_long = min(best_long, time.perf_counter() - t1)
                    self.assertEqual(long_res, expected)

                self.assertLess(best_long, 0.6, f'{name} took {best_long:.3f}s')
                if not expected:
                    # 4x input should scale roughly linearly (~4x), never quadratically (~16x).
                    ratio = best_long / max(best_short, 0.005)
                    self.assertLess(
                        ratio,
                        7.0,
                        f'{name} scaled super-linearly: 5k={best_short:.3f}s, 20k={best_long:.3f}s ({ratio:.2f}x)',
                    )

    def test_p2_validation_deepcopy_support_count_and_utterance_extra_fields(self):
        # ActionEvent tags must not be a bare str
        self.assertTrue(is_blocked_event(ActionEvent('e1', 'select', 'price_focus', 'budget', tags='safe')))

        # ObservationCandidate.__post_init__ boundary checks
        base = dict(
            key='k', slot='travel.budget', category='price_focus',
            canonical_value='budget-friendly', text_zh='经济实惠', text_en='budget',
        )
        for bad in ({'owner': 'peanut allergy'}, {'source': 'bad'}, {'status': 123}, {'support_count': True}, {'support_count': 0}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ObservationCandidate(**{**base, **bad})

        # Existing pending record with both event_ids and source_message_ids must not inflate support_count
        pending_rec = {
            **base, 'support_count': 1, 'status': STATUS_PENDING,
            'source': 'action_events', 'event_ids': ('e1',), 'source_message_ids': ('m1',),
        }
        merged = merge_observations([], existing_records=[pending_rec])
        self.assertEqual(merged.candidates[0].support_count, 1)

        # preserved_active must be deep-copied
        active_entry = {
            'key': 'travel.budget:a', 'slot': 'travel.budget', 'status': STATUS_ACTIVE,
            'metadata': {'tags': ['keep']},
        }
        res_active = merge_observations([], existing_records=[active_entry])
        res_active.preserved_active[0]['metadata']['tags'].append('mutated')
        self.assertEqual(active_entry['metadata']['tags'], ['keep'])

        # Blocked text_zh/text_en in existing pending record skipped & counted (not raising ValueError)
        blocked_existing = {
            **base, 'key': 'blk', 'text_zh': '花生过敏', 'status': STATUS_PENDING, 'event_ids': ('e9',),
        }
        res_blk = merge_observations([], existing_records=[blocked_existing])
        self.assertEqual(res_blk.candidates, ())
        self.assertEqual(res_blk.blocked_count, 1)

        # _extract_from_utterance scans extra dict fields and validates has_companions
        u_cands, u_blocked = extract_observations(unextracted_utterances=[
            {'message_id': 'u1', 'text': 'I prefer boutique hotels', 'metadata': {'reason': 'peanut allergy'}},
            {'message_id': 'u2', 'text': 'I prefer boutique hotels', 'has_companions': 'yes'},
        ])
        self.assertEqual(u_cands, ())
        self.assertEqual(u_blocked, 2)


class ThrottlerAndBaselineL1_3(unittest.TestCase):
    def test_throttle_one_per_turn_and_three_per_segment(self):
        cands, _ = extract_observations(_safe_events())
        self.assertEqual(len(cands), 4)
        self.assertEqual(MAX_CANDIDATES_PER_TURN, 1)
        self.assertEqual(MAX_CANDIDATES_PER_SEGMENT, 3)

        # Turn 1: max 1
        d1 = throttle_candidates(cands, shown_this_turn=0, shown_this_segment=0)
        self.assertEqual(len(d1.selected), 1)
        self.assertEqual(d1.reason, 'ok')
        self.assertEqual(d1.remaining_this_turn, 0)
        self.assertEqual(d1.remaining_this_segment, 2)

        # Same turn second call: 0
        d1_again = throttle_candidates(cands, shown_this_turn=1, shown_this_segment=1)
        self.assertEqual(d1_again.selected, ())
        self.assertEqual(d1_again.reason, 'turn_cap_reached')

        # Segment cap reached (3 already shown): 0 even on a fresh turn
        d_cap = throttle_candidates(cands, shown_this_turn=0, shown_this_segment=3)
        self.assertEqual(d_cap.selected, ())
        self.assertEqual(d_cap.reason, 'segment_cap_reached')

    def test_throttle_suppressed_in_emergency_navigating_hurried_and_confirm_card(self):
        cands, _ = extract_observations(_safe_events())
        for ctx in ('emergency', 'navigating', 'hurried',
                    {'emergency': True}, {'navigating': True}, {'hurried': True},
                    {'emergency': 1}, {'navigating': 'yes'}, {'hurried': 0}, {'has_confirm_card': 1},
                    {'mode': 'EMERGENCY'}, {'navigating'}):
            with self.subTest(ctx=ctx):
                decision = throttle_candidates(cands, context=ctx)
                self.assertEqual(decision.selected, ())
                self.assertTrue(decision.reason.startswith('suppressed_'))

        self.assertEqual(len(throttle_candidates(cands, context={'emergency': False}).selected), 1)
        self.assertEqual(len(throttle_candidates(cands, context={'emergency': None}).selected), 1)

        card_decision = throttle_candidates(cands, has_confirm_card=True)
        self.assertEqual(card_decision.selected, ())
        self.assertEqual(card_decision.reason, 'suppressed_confirm_card')

    def test_throttle_invalid_counters_fail_closed_and_dismissed_excluded(self):
        cands, _ = extract_observations(_safe_events())
        self.assertEqual(throttle_candidates(cands, shown_this_turn=-1).selected, ())
        self.assertEqual(throttle_candidates(cands, shown_this_segment='x').selected, ())

        top = throttle_candidates(cands).selected[0]
        next_pick = throttle_candidates(cands, dismissed_keys=(top.key,))
        self.assertEqual(len(next_pick.selected), 1)
        self.assertNotEqual(next_pick.selected[0].key, top.key)

    def test_candidate_baseline_rates_and_zero_pii_leakage(self):
        decisions = [
            {'decision': 'accepted', 'category': 'price_focus', 'text': 'SECRET_USER_TEXT_1', 'phone': '13800138000'},
            {'decision': 'accepted', 'category': 'price_focus', 'quote': 'my email is a@b.com'},
            {'decision': 'ignored', 'category': 'photo_spots', 'user_id': 'u-private-99'},
            {'decision': 'rejected', 'category': 'guide_requested', 'name': 'Alice Smith'},
            {'decision': 'rejected', 'category': 'peanut allergy raw text'},  # unsafe key must map to 'other'
            {'decision': 'unknown', 'category': 'price_focus'},               # invalid dropped
            'malformed',
        ]
        metrics = compute_candidate_baseline(decisions)
        self.assertEqual(metrics.total, 5)
        self.assertEqual(metrics.accepted, 2)
        self.assertEqual(metrics.ignored, 1)
        self.assertEqual(metrics.rejected, 2)
        self.assertEqual(metrics.invalid_dropped, 2)
        self.assertAlmostEqual(metrics.accept_rate, 0.4)
        self.assertAlmostEqual(metrics.ignore_rate, 0.2)
        self.assertAlmostEqual(metrics.reject_rate, 0.4)
        self.assertAlmostEqual(metrics.accept_rate + metrics.ignore_rate + metrics.reject_rate, 1.0)

        payload = str(metrics.to_dict())
        for leaked in ('SECRET_USER_TEXT_1', '13800138000', 'a@b.com', 'u-private-99', 'Alice Smith', 'peanut'):
            self.assertNotIn(leaked, payload)
        self.assertIn('other', metrics.by_category)
        self.assertEqual(metrics.by_category['price_focus'].accept_rate, 1.0)

    def test_candidate_baseline_empty(self):
        empty = compute_candidate_baseline([])
        self.assertEqual(empty.total, 0)
        self.assertEqual(empty.accept_rate, 0.0)
        self.assertEqual(empty.ignore_rate, 0.0)
        self.assertEqual(empty.reject_rate, 0.0)


if __name__ == '__main__':
    unittest.main()
