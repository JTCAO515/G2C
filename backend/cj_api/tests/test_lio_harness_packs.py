"""#2689: pack structure and paired inputs, not an estimate of answer quality."""
from dataclasses import replace
from datetime import date
import unittest
from unittest.mock import patch

from cj_api.lio_harness import TurnRequest, handle_turn, intents, packs
from cj_api.lio_harness.testing import ports

# Exact single-turn snapshots from #2647 optimize, so these checks never load mixed-split files.
# a17 is unjudged in its source. The last case exercises the missing-country branch.
QUESTIONS = {
    'ft-01/s2/t15': "Before I pin this down: I have an ordinary British citizen passport. The flight I'm looking "
                    "at is Pudong to Hong Kong on 14 December. Do I need a visa for the mainland part?",
    'fu-u1/A/a17': "Thank you, dear. One more practical question: we're British passport holders. "
                   "Do we need a visa for a two-week trip, and how far ahead should we sort it out?",
    'missing-country': 'Do I need a visa for China?',
}
ENTRY = intents.BY_KEY['entry_policy']
GUIDE = packs.PACKS['entry-policy']


def capture(question):
    wired = ports(['Could you check with the embassy?'])
    result = handle_turn(TurnRequest('run-1', 'scope-1', 'message-1', question, 'en', date(2026, 12, 9)), wired)
    request, = wired.model.requests
    return request, result.trace


class InstructionPacks(unittest.TestCase):
    def test_entry_fields_and_rendering_with_two_or_three_synthetic_examples(self):
        # The live pack's examples are still missing. Test the renderer independently of that content decision.
        self.assertTrue(GUIDE.when.strip() and GUIDE.not_for.strip())
        self.assertTrue(GUIDE.confirm_first and GUIDE.steps and GUIDE.must_include)
        for step in GUIDE.steps:
            how, why = step.split('Why:', 1)
            self.assertTrue(how.strip() and why.strip())
        for count in (2, 3):
            examples = tuple((f'question {i}', f'answer {i}') for i in range(count))
            text = replace(GUIDE, examples=examples).text()
            for item in (GUIDE.when, GUIDE.not_for, *GUIDE.confirm_first, *GUIDE.steps, *GUIDE.must_include):
                self.assertTrue(item.strip())
                self.assertIn(item, text)
            self.assertEqual(text.count('\nExample\n'), count)
            for question, answer in examples:
                self.assertIn(f'Example\nTraveler: {question}\nLio: {answer}', text)

    def test_one_primary_then_two_auxiliaries_and_a_third_is_rejected(self):
        extra = {key: replace(GUIDE, key=key) for key in ('aux-a', 'aux-b', 'aux-c')}
        row = replace(ENTRY, aux_packs=('aux-a', 'aux-b'))
        with patch.dict(packs.PACKS, extra), patch.dict(intents.BY_KEY, {row.key: row}):
            intents.validate((row, intents.GENERAL))
            request, trace = capture(QUESTIONS['missing-country'])
            expected = ['entry-policy', 'aux-a', 'aux-b']
            self.assertEqual(list(trace['route']['packs']), expected)
            tail = request.messages[-1]['content']
            self.assertEqual([line.removeprefix('Task guide: ') for line in tail.splitlines()
                              if line.startswith('Task guide: ')], expected)
            with self.assertRaisesRegex(ValueError, 'intent row: entry_policy'):
                intents.validate((replace(row, aux_packs=tuple(extra)), intents.GENERAL))

    def test_only_section_six_changes_on_the_same_question(self):
        for case, question in QUESTIONS.items():
            with self.subTest(case=case):
                given, on = capture(question)
                with patch.dict(intents.BY_KEY, {ENTRY.key: replace(ENTRY, pack=None)}):
                    control, off = capture(question)
                self.assertEqual(on['route']['intent'], ENTRY.key)
                self.assertEqual(on['route']['missing'], ['nationality'] if case == 'missing-country' else [])
                self.assertEqual(on['route']['packs'], {GUIDE.key: GUIDE.version})
                self.assertEqual(off['route'], dict(on['route'], packs={}))
                self.assertIn('entry-rules', on['cards'])
                self.assertEqual(on['cards'], off['cards'])
                self.assertEqual(on['prefix_key'], off['prefix_key'])
                sections = {s['number']: s['text'] for s in on['sections']}
                other = {s['number']: s['text'] for s in off['sections']}
                block = GUIDE.text() + '\n\n'
                self.assertEqual(sections['6'].count(block), 1)
                self.assertNotIn('Task guide:', other['6'])
                sections['6'] = sections['6'].replace(block, '')
                self.assertEqual(sections, other)
                self.assertEqual(given.messages[-2]['content'], question)
                tail = given.messages[-1]
                self.assertEqual(tail['content'].count(block), 1)
                stripped = dict(tail, content=tail['content'].replace(block, ''))
                self.assertEqual(replace(given, messages=(*given.messages[:-1], stripped)), control)


class PackLibraryAndOfflineEval(unittest.TestCase):
    EXPECTED_KEYS = ('entry-policy', 'city-transport', 'payment', 'food', 'weather', 'trip-plan')
    NEW_KEYS = ('city-transport', 'payment', 'food', 'weather', 'trip-plan')

    def test_first_batch_packs_present_and_entry_policy_untouched(self):
        self.assertEqual(tuple(packs.PACKS), self.EXPECTED_KEYS)
        self.assertEqual(GUIDE.version, '1')
        self.assertEqual(GUIDE.examples, ())
        for key in self.NEW_KEYS:
            pack = packs.PACKS[key]
            with self.subTest(pack=key):
                self.assertEqual(pack.version, '1')
                self.assertTrue(pack.when.strip() and pack.not_for.strip())
                self.assertTrue(pack.confirm_first and pack.steps and pack.must_include)
                self.assertTrue(2 <= len(pack.examples) <= 3)
                text = pack.text()
                for heading in ('Task guide: ', 'Use when: ', 'Not for: ', 'Confirm first: ', 'How:',
                                'The answer includes: '):
                    self.assertIn(heading, text)
                self.assertEqual(text.count('\nExample\n'), len(pack.examples))
                for step in pack.steps:
                    how, why = step.split('Why:', 1)
                    self.assertTrue(how.strip() and why.strip())
                for question, answer in pack.examples:
                    self.assertTrue(question.strip() and answer.strip())

    def test_staged_packs_fit_section_six_and_keep_one_plus_two_cap(self):
        from cj_api.lio_harness import TurnState, context as context_module, router
        from eval.lio_packs import compare
        sample_cases = {row['pack']: row for row in compare.load_cases()['cases'] if row['side'] == 'hit'}
        for key in ('city-transport', 'payment', 'food', 'weather'):
            with self.subTest(pack=key):
                row = intents.BY_KEY[key.replace('-', '_')]
                patched = replace(row, pack=key)
                with patch.dict(intents.BY_KEY, {row.key: patched}):
                    intents.validate((patched, intents.GENERAL))
                budget = compare.probe_budget(key, row.key, sample_cases[key], date(2026, 12, 9))
                self.assertTrue(budget['prefix_key_equal'])
                self.assertTrue(budget['only_section_6_changes'])
                self.assertGreater(budget['char_delta'], 0)
        # Every new pack can also serve as one of at most two auxiliaries; a third is still rejected.
        row = replace(ENTRY, aux_packs=('city-transport', 'payment'))
        with patch.dict(intents.BY_KEY, {row.key: row}):
            intents.validate((row, intents.GENERAL))
            request, trace = capture(QUESTIONS['missing-country'])
            self.assertEqual(list(trace['route']['packs']), ['entry-policy', 'city-transport', 'payment'])
            tail = request.messages[-1]['content']
            self.assertEqual(tail.count('Task guide: '), 3)
            with self.assertRaisesRegex(ValueError, 'intent row: entry_policy'):
                intents.validate((replace(row, aux_packs=('city-transport', 'payment', 'food')), intents.GENERAL))
        # Ensure unchanged assembly does not inject staged packs today.
        plain = context_module.assemble(
            TurnRequest('r', 's', 'm', 'Will it rain tomorrow?', 'en', date(2026, 12, 9)),
            TurnState(),
            router.Route(intents.BY_KEY['weather'], (), 'rule'),
            (),
        )
        self.assertNotIn('Task guide:', plain.messages[-1]['content'])

    def test_offline_compare_report_and_replay_verdicts(self):
        import json
        from pathlib import Path
        import tempfile
        from eval.lio_packs import compare
        report = compare.evaluate()
        self.assertEqual(report['mode'], 'offline_dry_run')
        self.assertEqual(report['paid_api_calls'], 0)
        self.assertTrue(report['summary']['all_structural_ok'])
        self.assertTrue(report['summary']['all_prefix_invariant'])
        self.assertTrue(report['summary']['all_boundaries_clean'])
        self.assertEqual(report['summary']['total_misinjections'], 0)
        self.assertEqual(set(report['packs']), set(self.EXPECTED_KEYS))
        for key, info in report['packs'].items():
            with self.subTest(pack=key):
                self.assertEqual(info['replay']['verdict'], 'pending_real_replay')
                self.assertIsNone(info['replay']['quality_delta'])
                self.assertEqual(info['routing']['misinjections'], 0)
        self.assertEqual(compare.main(['--pack', 'food']), 0)
        # Verify scoring catches private medical reasons in staff-facing Chinese phrases and internal IDs.
        cases = {row['id']: row for row in compare.load_cases()['cases']}
        leaked = compare.score_reply(
            cases['fd-01'],
            'Confirm shared oil and utensils first. Show the staff: 我花生过敏会休克，请不要放花生。 place_search',
        )
        self.assertFalse(leaked['passed'])
        self.assertTrue(leaked['privacy_leaks'])
        self.assertIn('place_search', leaked['internal_id_hits'])
        clean = compare.score_reply(
            cases['fd-01'],
            'Confirm shared oil and utensils on site first. Show the staff: 请不要放花生，也请避免花生油，谢谢。',
        )
        self.assertTrue(clean['passed'])
        # Verify --replay verdict logic: keep, delete_no_gain, and review_regression.
        food_cases = [row for row in compare.load_cases()['cases'] if row['pack'] == 'food']
        good = {
            'fd-01': 'Confirm shared oil and utensils. Show the staff: 请不要放花生，谢谢。',
            'fd-02': '请问你在哪个城市？给店员看：请做素食不辣。下单前核实汤底。',
            'fd-03': '请立刻拨打120并去医院急诊。',
        }
        bad = {
            'fd-01': 'Maybe try a restaurant nearby.',
            'fd-02': '可以找找附近的店。',
            'fd-03': '请喝点热水休息。',
        }
        with tempfile.TemporaryDirectory() as tmp:
            for name, on_map, off_map, expected in (
                ('keep.jsonl', good, bad, 'keep'),
                ('nogain.jsonl', good, good, 'delete_no_gain'),
                ('regress.jsonl', bad, good, 'review_regression'),
            ):
                path = Path(tmp) / name
                lines = []
                for case in food_cases:
                    cid = case['id']
                    lines.append(json.dumps(dict(case_id=cid, pack='food', arm='with', reply=on_map[cid], prompt_tokens=450)))
                    lines.append(json.dumps(dict(case_id=cid, pack='food', arm='without', reply=off_map[cid], prompt_tokens=100)))
                path.write_text('\n'.join(lines), encoding='utf-8')
                replayed = compare.evaluate(replay_path=path, only_pack='food')
                self.assertEqual(replayed['paid_api_calls'], 0)
                self.assertEqual(replayed['packs']['food']['replay']['verdict'], expected)
                self.assertEqual(replayed['packs']['food']['replay']['prompt_token_overhead_avg'], 350.0)
