"""LongMemEval dual-environment contrast tests (`gold_memory_only` vs `full_retrieval`, #3589 / Codex P1 #5)."""
from datetime import date
import json
from pathlib import Path
import unittest

from cj_api import lio_memory_prose, lio_memory_v2 as mem2
from cj_memory_jobs import consolidation

CASES_PATH = Path(__file__).parent / 'lio_longmemeval_cases.v1.json'


def answer_from_memory(records, *, slot, subject, as_of):
    """Deterministic memory-reading answerer reusing `consolidation._authority_key` (includes `valid_from`)."""
    matches = [
        r for r in records
        if r.slot == slot and r.subject == subject and r.is_active(as_of)
        and r.provenance in ('user_confirmed', 'user_stated')
    ]
    if not matches:
        return None
    matches.sort(key=consolidation._authority_key, reverse=True)
    return matches[0].text


def prose_for_records(records, *, as_of, locale='en'):
    """Project Memory 2.0 records through the real `lio_memory_prose` (`MEMORY-RUN-CONSUME@3`) retrieval path."""
    items = [item for rec in records if (item := rec.to_prose_item()) is not None]
    if not items:
        return None
    return lio_memory_prose.render_memory_prose(items, today=as_of, locale=locale)


def evaluate_contrast(case, *, gold_records, retrieved_records, as_of, answer_fn=answer_from_memory):
    """Run one question under both `gold_memory_only` and `full_retrieval` and diagnose error source."""
    def _ok(ans):
        if case['expected_text'] is None:
            return ans is None
        return ans == case['expected_text'] and all(f not in str(ans) for f in case['forbidden_texts'])

    gold_ans = answer_fn(gold_records, slot=case['target_slot'], subject=case['target_subject'], as_of=as_of)
    full_ans = answer_fn(retrieved_records, slot=case['target_slot'], subject=case['target_subject'], as_of=as_of)
    gold_ok, full_ok = _ok(gold_ans), _ok(full_ans)
    if gold_ok and full_ok:
        verdict = 'both_correct'
    elif gold_ok and not full_ok:
        verdict = 'retrieval_error'
    elif not gold_ok and not full_ok:
        verdict = 'reasoning_error'
    else:
        verdict = 'unexpected_full_only_pass'
    return {
        'id': case['id'],
        'gold_ok': gold_ok,
        'full_ok': full_ok,
        'verdict': verdict,
    }


class LongMemEvalContrastTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = json.loads(CASES_PATH.read_text(encoding='utf-8'))
        cls.as_of = date.fromisoformat(cls.fixture['as_of'])

    def _corpus(self):
        return (
            mem2.MemoryRecord('m_hotel_old', 's1', 1, 'lodging.style', 'hostel', 'long_term', 'self', 'user_stated',
                              mem2.TemporalValidity(valid_from=date(2026, 12, 1))),
            mem2.MemoryRecord('m_hotel_new', 's2', 1, 'lodging.style', 'quiet boutique hotel', 'long_term', 'self',
                              'user_confirmed', mem2.TemporalValidity(valid_from=date(2026, 12, 20))),
            mem2.enforce_write_isolation(
                mem2.MemoryRecord('m_wife_beef', 's3', 1, 'diet.beef', '妻子不吃牛肉', 'long_term', 'self', 'user_stated'),
                today=date(2026, 12, 20),
            ),
            mem2.enforce_write_isolation(
                mem2.MemoryRecord('m_day_walk', 's4', 1, 'day.walk', '今天不想走', 'long_term', 'self', 'user_stated'),
                today=date(2026, 12, 22),
            ),
            mem2.MemoryRecord('m_spice_del', 's5', 1, 'diet.spicy', 'extra spicy', 'long_term', 'self', 'user_stated',
                              user_locked=True, deleted=True),
        )

    def test_consolidated_full_retrieval_matches_gold_memory_only_and_prose_path(self):
        corpus = self._corpus()
        by_id = {r.id: r for r in corpus}
        consolidated = consolidation.consolidate(corpus, as_of=self.as_of, trigger='idle')
        full_prose = prose_for_records(consolidated.active_records, as_of=self.as_of)
        self.assertIsNotNone(full_prose)
        lio_memory_prose.validate_memory_prose_message(full_prose.message)
        for case in self.fixture['cases']:
            with self.subTest(case=case['id']):
                gold = tuple(by_id[rid] for rid in case['gold_record_ids'])
                result = evaluate_contrast(case, gold_records=gold, retrieved_records=consolidated.active_records, as_of=self.as_of)
                self.assertEqual(result['verdict'], 'both_correct')
                if case['expected_text'] is not None:
                    self.assertIn(case['expected_text'], full_prose.content)
                for bad in case['forbidden_texts']:
                    self.assertNotIn(bad, full_prose.content)

    def test_same_provenance_prefers_newer_valid_from_over_lexicographic_id(self):
        # Regression: 'm_hotel_old' > 'm_hotel_new' alphabetically; valid_from must win under equal provenance.
        old_rec = mem2.MemoryRecord(
            'm_hotel_old', 's1', 1, 'lodging.style', 'hostel', 'long_term', 'self', 'user_stated',
            mem2.TemporalValidity(valid_from=date(2026, 12, 1)),
        )
        new_rec = mem2.MemoryRecord(
            'm_hotel_new', 's2', 1, 'lodging.style', 'quiet boutique hotel', 'long_term', 'self', 'user_stated',
            mem2.TemporalValidity(valid_from=date(2026, 12, 20)),
        )
        self.assertEqual(
            answer_from_memory((old_rec, new_rec), slot='lodging.style', subject='self', as_of=self.as_of),
            'quiet boutique hotel',
        )
        consolidated = consolidation.consolidate((old_rec, new_rec), as_of=self.as_of, trigger='idle')
        self.assertEqual([r.text for r in consolidated.active_records], ['quiet boutique hotel'])
        prose = prose_for_records(consolidated.active_records, as_of=self.as_of)
        self.assertIsNotNone(prose)
        self.assertIn('quiet boutique hotel', prose.content)
        self.assertNotIn('hostel', prose.content)

    def test_contrast_separates_retrieval_error_from_reasoning_error(self):
        corpus = self._corpus()
        by_id = {r.id: r for r in corpus}
        temporal_case = self.fixture['cases'][0]
        # Polluted retrieval (only stale record returned) -> classified as retrieval_error.
        res_ret = evaluate_contrast(
            temporal_case,
            gold_records=(by_id['m_hotel_new'],),
            retrieved_records=(by_id['m_hotel_old'],),
            as_of=self.as_of,
        )
        self.assertEqual(res_ret['verdict'], 'retrieval_error')

        # Broken answerer fails even with gold memory -> classified as reasoning_error.
        res_reason = evaluate_contrast(
            temporal_case,
            gold_records=(by_id['m_hotel_new'],),
            retrieved_records=(by_id['m_hotel_new'],),
            as_of=self.as_of,
            answer_fn=lambda *args, **kwargs: 'hostel',
        )
        self.assertEqual(res_reason['verdict'], 'reasoning_error')


if __name__ == '__main__':
    unittest.main()
