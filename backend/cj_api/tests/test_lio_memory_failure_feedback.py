"""L1 tests for R-4 (#2674) memory failure classification, de-identified eval feedback, and zero-PII stats."""
import json
from pathlib import Path
import time
import unittest

from cj_api.lio_memory_failure_feedback import (
    CASE_BANK_SCHEMA,
    FAILURE_CATEGORIES,
    FORBIDDEN_PII_KEYS,
    LOCALES,
    STATS_SCHEMA,
    TOPICS,
    MemoryFailureEvent,
    build_default_case_bank,
    classify_memory_failure,
    find_matching_case,
    find_pii,
    generate_deidentified_case,
    is_memory_failure_complaint,
    load_case_bank,
    scan_for_pii,
    scrub_pii,
    summarize_failure_stats,
    validate_case_bank,
)
from cj_api.lio_service_prefs import DEFAULT_SERVICE_PREFS, apply_preference_update
from eval.multiturn.deident import findings as deident_findings

REPO_ROOT = Path(__file__).resolve().parents[3]
CASE_BANK_PATH = REPO_ROOT / 'eval' / 'multiturn' / 'memory_failure_cases.v1.json'


def _recursive_keys(obj):
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield key
            yield from _recursive_keys(value)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            yield from _recursive_keys(item)


def _recursive_strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for value in obj.values():
            yield from _recursive_strings(value)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            yield from _recursive_strings(item)


class ClassificationTests(unittest.TestCase):
    def test_distinguishes_three_root_causes_and_remediation_targets(self):
        c1 = classify_memory_failure({'saved': False, 'delivered': False, 'used': False, 'reason': 'write_failed'})
        self.assertEqual((c1.category, c1.reason, c1.remediation_target), ('not_saved', 'write_failed', 'program'))

        c2 = classify_memory_failure({'saved': True, 'delivered': False, 'used': False, 'reason': 'context_truncated'})
        self.assertEqual((c2.category, c2.reason, c2.remediation_target), ('saved_not_delivered', 'context_truncated', 'program'))

        c3 = classify_memory_failure({'saved': True, 'delivered': True, 'used': False, 'reason': 'model_ignored'})
        self.assertEqual((c3.category, c3.reason, c3.remediation_target), ('delivered_not_used', 'model_ignored', 'prompt'))

        # Inconsistent saved=False, delivered=True still classifies as not_saved.
        c4 = classify_memory_failure({'saved': False, 'delivered': True, 'used': False, 'reason': 'extraction_missed'})
        self.assertEqual((c4.category, c4.reason), ('not_saved', 'extraction_missed'))

        # Free-text or cross-category reason collapses to unspecified.
        c5 = classify_memory_failure({'saved': False, 'delivered': False, 'reason': '张明 13800138000 我不吃辣'})
        self.assertEqual(c5.reason, 'unspecified')
        c6 = classify_memory_failure({'saved': True, 'delivered': True, 'reason': 'write_failed'})
        self.assertEqual(c6.reason, 'unspecified')

    def test_non_failure_and_bad_types_rejected(self):
        with self.assertRaises(ValueError):
            classify_memory_failure({'saved': True, 'delivered': True, 'used': True})
        with self.assertRaises(ValueError):
            classify_memory_failure({'saved': 'yes', 'delivered': False})
        with self.assertRaises(TypeError):
            classify_memory_failure('not-a-dict')

    def test_complaint_detector_zh_and_en(self):
        for text in (
            '我说过我不吃辣',
            '我之前讲过对花生过敏',
            '前面已经告诉过你我们要清真餐食',
            '你怎么又忘了我怕高',
            'I already told you I avoid spicy food',
            "Didn't I tell you earlier that we need halal food?",
            'You forgot that I prefer a slow pace',
        ):
            with self.subTest(text=text):
                self.assertTrue(is_memory_failure_complaint(text))

        for non_complaint in ('明天北京天气怎么样', 'Recommend two quiet museums in Xi\'an'):
            with self.subTest(text=non_complaint):
                self.assertFalse(is_memory_failure_complaint(non_complaint))


class DeidentifiedFeedbackTests(unittest.TestCase):
    def test_scrub_pii_strips_all_identifier_classes(self):
        raw = (
            '我叫陈明宇，G2C@42，邮箱 alice.zhang@example.com，手机 +86 138-1234-5678，'
            '护照号 E12345678，身份证 11010519900101123X，航班 CA981，高铁 G1234，'
            '订单号 ORD-99887766，住在北京王府井饭店，房间号 1208。'
        )
        cleaned = scrub_pii(raw)
        self.assertEqual(scan_for_pii({'note': cleaned}), [])
        self.assertEqual(deident_findings(cleaned), [])
        for secret in ('陈明宇', 'G2C@42', 'alice.zhang@example.com', '138-1234-5678', 'E12345678', '11010519900101123X', 'CA981', 'G1234', 'ORD-99887766', '1208'):
            self.assertNotIn(secret, cleaned)

    def test_ascii_email_matching_preserves_prefix_and_percent_local_part(self):
        self.assertEqual(scrub_pii('邮箱alice@example.com'), '邮箱[EMAIL]')
        self.assertEqual(find_pii('邮箱alice@example.com'), ['[EMAIL]'])
        self.assertEqual(scrub_pii('alice.zhang+tag@sub.example.co.uk'), '[EMAIL]')
        self.assertEqual(find_pii('alice.zhang+tag@sub.example.co.uk'), ['[EMAIL]'])
        self.assertEqual(scrub_pii('a%b@example.com'), '[EMAIL]')
        self.assertEqual(find_pii('a%b@example.com'), ['[EMAIL]'])

    def test_b1_regex_linear_time_on_20k_inputs(self):
        payloads = (
            ('a_dot_b_20k', 'a.b' * 1667, 'a.b' * 6667),
            ('han_20k', '张' * 5000, '张' * 20000),
            ('digits_20k', '1' * 5000, '1' * 20000),
            ('a_at_b_10k', 'a' * 1250 + '@' + 'b' * 1250, 'a' * 5000 + '@' + 'b' * 5000),
            ('a_20k', 'a' * 5000, 'a' * 20000),
            ('name_round2_20k', '我叫' + '张' * 5000, '我叫' + '张' * 20000),
            (
                'name_split_20k',
                '我叫张三' + '张' * 2500 + '我叫李四' + '李' * 2500,
                '我叫张三' + '张' * 10000 + '我叫李四' + '李' * 10000,
            ),
            ('order_ws_20k', 'order' + ' ' * 5000 + '!', 'order' + ' ' * 20000 + '!'),
            ('passport_ws_20k', 'passport' + ' ' * 5000 + '!', 'passport' + ' ' * 20000 + '!'),
            ('flight_ws_20k', 'flight' + ' ' * 5000 + '!', 'flight' + ' ' * 20000 + '!'),
            ('train_ws_20k', 'train' + ' ' * 5000 + '!', 'train' + ' ' * 20000 + '!'),
            ('room_ws_20k', 'room' + ' ' * 5000 + '!', 'room' + ' ' * 20000 + '!'),
            ('contact_ws_20k', 'contact' + ' ' * 5000 + '!', 'contact' + ' ' * 20000 + '!'),
        )
        for label, short_text, long_text in payloads:
            for fn_name, fn in (('scrub_pii', scrub_pii), ('find_pii', find_pii)):
                with self.subTest(payload=label, fn=fn_name):
                    best_short = float('inf')
                    best_long = float('inf')
                    for _ in range(2):
                        t0 = time.perf_counter()
                        fn(short_text)
                        best_short = min(best_short, time.perf_counter() - t0)
                        t1 = time.perf_counter()
                        fn(long_text)
                        best_long = min(best_long, time.perf_counter() - t1)

                    self.assertLess(best_long, 0.5, f'{fn_name}({label}) took {best_long:.4f}s')
                    # 4x input should scale roughly linearly (~4x), never quadratically (~16x).
                    ratio = best_long / max(best_short, 0.005)
                    self.assertLess(
                        ratio,
                        7.0,
                        f'{fn_name}({label}) scaled super-linearly: short={best_short:.4f}s, long={best_long:.4f}s ({ratio:.2f}x)',
                    )

    def test_case_bank_file_validates_and_matches_builder(self):
        self.assertTrue(CASE_BANK_PATH.exists(), 'eval/multiturn/memory_failure_cases.v1.json missing')
        loaded = load_case_bank(CASE_BANK_PATH)
        self.assertEqual(loaded['schema'], CASE_BANK_SCHEMA)
        self.assertEqual(validate_case_bank(loaded), True)
        self.assertEqual(loaded, build_default_case_bank())
        self.assertEqual(len(loaded['cases']), len(FAILURE_CATEGORIES) * len(TOPICS) * len(LOCALES))
        self.assertEqual(scan_for_pii(loaded), [])
        self.assertEqual(deident_findings(json.dumps(loaded, ensure_ascii=False)), [])

    def test_l1_1_every_complaint_maps_to_deidentified_case_in_bank(self):
        bank = load_case_bank(CASE_BANK_PATH)
        samples = (
            {
                'saved': False, 'delivered': False, 'reason': 'extraction_missed',
                'raw_utterance': '我说过我不吃辣！我叫周小航，电话 13911112222，航班 CA981',
                'name': '周小航', 'phone': '13911112222', 'flight_no': 'CA981',
            },
            {
                'saved': True, 'delivered': False, 'reason': 'context_truncated',
                'raw_utterance': '我前面说过我们只吃清真，邮箱 hana.ali@example.com，订单号 ORD-778899',
                'email': 'hana.ali@example.com', 'booking_ref': 'ORD-778899',
            },
            {
                'saved': True, 'delivered': True, 'reason': 'model_ignored',
                'raw_utterance': '我已经说过对花生过敏，护照号 G87654321，住在国贸大酒店 房间号 808',
                'passport': 'G87654321', 'room_no': '808',
            },
            {
                'saved': False, 'delivered': False, 'reason': 'write_failed',
                'raw_utterance': 'I already told you my daughter avoids heights and cable cars, email sam.lee@example.org',
                'email': 'sam.lee@example.org',
            },
            {
                'saved': True, 'delivered': False, 'reason': 'budget_dropped',
                'raw_utterance': 'I told you earlier our budget is low, booking BK-123456, flight BA169',
                'booking_ref': 'BK-123456', 'flight_no': 'BA169',
            },
            {
                'saved': True, 'delivered': True, 'reason': 'instruction_weak',
                'raw_utterance': 'I already said I need wheelchair step-free routes, my name is David Miller, G2C@19',
                'name': 'David Miller',
            },
            {
                'saved': True, 'delivered': False, 'reason': 'omitted_by_selector',
                'raw_utterance': '我说过希望价格同时显示英镑和人民币，身份证 11010519900101123X',
                'id_number': '11010519900101123X',
            },
            {
                'saved': True, 'delivered': True, 'reason': 'conflict_mishandled',
                'raw_utterance': '我说过每次只给我两个选项，高铁 G1234',
                'train_no': 'G1234',
            },
            {
                'saved': False, 'delivered': False, 'reason': 'consent_blocked',
                'raw_utterance': 'I told you before I prefer a slow pace, phone +44 7700 900123',
                'phone': '+44 7700 900123',
            },
        )
        for sample in samples:
            with self.subTest(reason=sample['reason']):
                self.assertTrue(is_memory_failure_complaint(sample['raw_utterance']))
                generated = generate_deidentified_case(sample)
                self.assertTrue(generated['deidentified'])
                self.assertEqual(scan_for_pii(generated), [])
                serialized = json.dumps(generated, ensure_ascii=False)
                self.assertEqual(deident_findings(serialized), [])
                self.assertNotIn(sample['raw_utterance'], serialized)
                for pii_key in ('name', 'phone', 'email', 'passport', 'id_number', 'flight_no', 'train_no', 'booking_ref', 'room_no'):
                    if pii_key in sample:
                        self.assertNotIn(sample[pii_key], serialized)
                matched = find_matching_case(bank, generated)
                self.assertIsNotNone(matched, f'no matching bank entry for {generated["id"]}')
                self.assertEqual(matched['id'], generated['id'])
                self.assertEqual(matched['failure_category'], generated['failure_category'])
                self.assertEqual(matched['deidentified'], True)


class StatsZeroPiiTests(unittest.TestCase):
    def test_l1_3_stats_contain_only_category_reason_count_and_zero_pii_or_address_as(self):
        secret_name = 'Evelyn Zhang'
        secret_utterance = '我说过我不吃辣！而且我对花生严重过敏'
        secret_email = 'evelyn.zhang@example.com'
        secret_phone = '+86 138-0013-8000'
        secret_passport = 'E99887766'
        secret_flight = 'MU5101'
        secret_booking = 'ORD-55443322'
        secret_address_as = '林小姐专属称呼'

        prefs = apply_preference_update(DEFAULT_SERVICE_PREFS, 'address_as', secret_address_as).prefs
        model_profile_json = json.dumps(prefs.to_model_profile(), ensure_ascii=False)
        self.assertNotIn('address_as', model_profile_json)
        self.assertNotIn(secret_address_as, model_profile_json)

        events = [
            {
                'saved': False, 'delivered': False, 'used': False,
                'reason': 'extraction_missed',
                'raw_utterance': secret_utterance,
                'name': secret_name, 'address_as': secret_address_as,
                'email': secret_email, 'phone': secret_phone,
                'passport': secret_passport, 'flight_no': secret_flight,
                'booking_ref': secret_booking,
            },
            {
                'saved': False, 'delivered': False, 'used': False,
                'reason': f'{secret_name} {secret_phone} {secret_utterance}',
                'raw_utterance': secret_utterance,
            },
            {
                'saved': True, 'delivered': False, 'used': False,
                'reason': 'context_truncated',
                'raw_utterance': 'I already told you halal only, G2C@88',
            },
            MemoryFailureEvent(saved=True, delivered=True, used=False, reason='model_ignored', topic='diet_spicy', locale='zh'),
            MemoryFailureEvent(saved=True, delivered=True, used=False, reason='model_ignored', topic='pace', locale='en'),
        ]
        stats = summarize_failure_stats(events)
        self.assertEqual(set(stats.keys()), {'schema', 'total_count', 'counts'})
        self.assertEqual(stats['schema'], STATS_SCHEMA)
        self.assertEqual(stats['total_count'], 5)
        self.assertEqual(
            stats['counts'],
            [
                {'category': 'delivered_not_used', 'reason': 'model_ignored', 'count': 2},
                {'category': 'not_saved', 'reason': 'extraction_missed', 'count': 1},
                {'category': 'not_saved', 'reason': 'unspecified', 'count': 1},
                {'category': 'saved_not_delivered', 'reason': 'context_truncated', 'count': 1},
            ],
        )

        # Recursive structural & PII scan.
        for row in stats['counts']:
            self.assertEqual(set(row.keys()), {'category', 'reason', 'count'})
            self.assertIn(row['category'], FAILURE_CATEGORIES)
            self.assertIs(type(row['count']), int)
            self.assertGreater(row['count'], 0)

        for key in _recursive_keys(stats):
            self.assertNotIn(key.lower(), FORBIDDEN_PII_KEYS)

        serialized = json.dumps(stats, ensure_ascii=False)
        self.assertEqual(scan_for_pii(stats), [])
        self.assertEqual(deident_findings(serialized), [])
        for text_val in _recursive_strings(stats):
            for secret in (
                secret_name,
                secret_utterance,
                secret_email,
                secret_phone,
                secret_passport,
                secret_flight,
                secret_booking,
                secret_address_as,
                'G2C@88',
                'halal only',
                '我不吃辣',
                'address_as',
            ):
                self.assertNotIn(secret, text_val)

    def test_empty_stats(self):
        self.assertEqual(
            summarize_failure_stats([]),
            {'schema': STATS_SCHEMA, 'total_count': 0, 'counts': []},
        )


if __name__ == '__main__':
    unittest.main()
