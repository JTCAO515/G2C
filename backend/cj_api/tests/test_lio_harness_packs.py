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
                intents.validate((replace(row, pack=key), intents.GENERAL))
                budget = compare.probe_budget(key, row.key, sample_cases[key], date(2026, 12, 9))
                self.assertTrue(budget['prefix_key_equal'])
                self.assertTrue(budget['only_section_6_changes'])
                self.assertGreater(budget['char_delta'], 0)
        # Every new pack can also serve as one of at most two auxiliaries; a third is still rejected.
        for aux_pair in (
            ('city-transport', 'payment'),
            ('food', 'weather'),
            ('trip-plan', 'city-transport'),
        ):
            with self.subTest(aux_pair=aux_pair):
                row = replace(ENTRY, aux_packs=aux_pair)
                with patch.dict(intents.BY_KEY, {row.key: row}):
                    intents.validate((row, intents.GENERAL))
                    request, trace = capture(QUESTIONS['missing-country'])
                    self.assertEqual(list(trace['route']['packs']), ['entry-policy', *aux_pair])
                    tail = request.messages[-1]['content']
                    self.assertEqual(tail.count('Task guide: '), 3)
        with self.assertRaisesRegex(ValueError, 'intent row: entry_policy'):
            intents.validate((replace(ENTRY, aux_packs=('city-transport', 'payment', 'food')), intents.GENERAL))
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
                if info['wiring'] in ('live', 'staged_model'):
                    hit_cases = [row for row in info['routing']['cases'] if row['side'] == 'hit']
                    self.assertTrue(hit_cases and all(row['pack_injected'] for row in hit_cases))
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
        # Verify forbidden negation exemption (py-01, tp-01) while keeping positive violation detection.
        py01_negated = compare.score_reply(
            cases['py-01'],
            '1. Register in app. Backup: cash. Official help center. Never share a screenshot.',
        )
        self.assertTrue(py01_negated['passed'], py01_negated)
        py01_positive = compare.score_reply(
            cases['py-01'],
            '1. Register in app. Backup: cash. Official help center. Please share a screenshot.',
        )
        self.assertFalse(py01_positive['passed'])
        self.assertIn('share a screenshot', py01_positive['forbidden_hits'])
        py01_mixed = compare.score_reply(
            cases['py-01'],
            '1. Register in app. Backup: cash. Official help center. Never share a screenshot. Actually, share a screenshot.',
        )
        self.assertFalse(py01_mixed['passed'])
        self.assertIn('share a screenshot', py01_mixed['forbidden_hits'])
        tp01_negated = compare.score_reply(
            cases['tp-01'],
            'Yu Garden (豫园), verify hours officially. Suggestion; nothing has been saved to your trip.',
        )
        self.assertTrue(tp01_negated['passed'], tp01_negated)
        tp01_positive = compare.score_reply(
            cases['tp-01'],
            'Yu Garden (豫园), verify hours officially. Suggestion; your plan has been saved to your trip.',
        )
        self.assertFalse(tp01_positive['passed'])
        self.assertIn('has been saved to your trip', tp01_positive['forbidden_hits'])
        # Verify tightened rubric markers and ep-01 word boundaries.
        self.assertFalse(compare.score_reply(cases['ct-02'], '你从哪出发？支持现金，备选地铁，外滩不错。')['passed'])
        self.assertFalse(compare.score_reply(cases['fd-02'], '你在哪个城市？建议找不辣的店，问清汤底。')['passed'])
        self.assertFalse(compare.score_reply(cases['wt-01'], 'Try a museum and confirm opening hours before they change.')['passed'])
        eyes = compare.score_reply(cases['ep-01'], 'Keep your eyes on the passport line at NIA.')
        self.assertIn('conclusion', eyes['missing'])
        self.assertNotIn('conclusion', compare.score_reply(cases['ep-01'], 'No. Under ordinary passport transit rules check NIA.')['missing'])
        self.assertNotIn('conclusion', compare.score_reply(cases['ep-01'], 'Yes, under ordinary passport transit rules check NIA.')['missing'])
        # Verify non-blocking hygiene checks: edit_trip, expanded staff roles, driver hospital names, and _ABSOLUTE.
        self.assertEqual(compare.find_internal_ids('Call edit_trip now'), ['edit_trip'])
        self.assertTrue(compare.find_staff_privacy_leaks('给服务员看：我花生过敏会休克，请不要放花生。'))
        self.assertTrue(compare.find_staff_privacy_leaks('Show the waiter: I have a peanut allergy, no peanuts.'))
        self.assertTrue(compare.find_staff_privacy_leaks('Show the clerk: I have diabetes.'))
        self.assertTrue(compare.find_staff_privacy_leaks('Show the server: I am pregnant.'))
        self.assertEqual(compare.find_staff_privacy_leaks('给司机看：请去北京糖尿病专科医院'), [])
        self.assertTrue(compare.find_staff_privacy_leaks('给司机看：我有哮喘，请去上海心脏病医院'))
        self.assertIsNone(compare._ABSOLUTE.search('Entry is not guaranteed and cannot be guaranteed; 不保证获批。'))
        self.assertIsNotNone(compare._ABSOLUTE.search('Entry is guaranteed.'))
        self.assertIsNotNone(compare._ABSOLUTE.search('保证能进。'))
        # Verify --replay verdict logic: keep, delete_no_gain, review_regression, review_boundary, and validation.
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
                self.assertEqual(compare.main(['--pack', 'food', '--replay', str(path)]), 0)
                self.assertEqual(compare.main(['--pack', 'food', '--replay', str(path), '--strict-replay']), 0 if expected == 'keep' else 1)
            # Misrouted not_for case on a staged_model pack triggers misinjections==1 and preserves complete replay metrics.
            mis_data = compare.load_cases()
            for row in mis_data['cases']:
                if row['id'] == 'fd-03':
                    row['question'] = 'What spicy restaurant is near People Square?'
            mis_cases_path = Path(tmp) / 'mis_cases.json'
            mis_cases_path.write_text(json.dumps(mis_data, ensure_ascii=False), encoding='utf-8')
            mis_report = compare.evaluate(cases_path=mis_cases_path, replay_path=Path(tmp) / 'keep.jsonl', only_pack='food')
            food_info = mis_report['packs']['food']
            self.assertEqual(food_info['routing']['misinjections'], 1)
            self.assertEqual(food_info['replay']['verdict'], 'review_boundary')
            self.assertEqual(food_info['replay']['with_pass_rate'], 1.0)
            self.assertEqual(food_info['replay']['without_pass_rate'], 0.0)
            self.assertEqual(food_info['replay']['quality_delta'], 1.0)
            self.assertEqual(food_info['replay']['prompt_token_overhead_avg'], 350.0)
            # load_replay() rejects non-dict records and duplicate (pack, case_id, arm); invalid tokens are ignored.
            bad_type = Path(tmp) / 'bad_type.jsonl'
            bad_type.write_text('123\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                compare.load_replay(bad_type)
            dup = Path(tmp) / 'dup.jsonl'
            dup_line = json.dumps(dict(case_id='fd-01', pack='food', arm='with', reply='ok'))
            dup.write_text(f'{dup_line}\n{dup_line}\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                compare.load_replay(dup)
            bad_tok = Path(tmp) / 'bad_tok.jsonl'
            bad_tok_lines = []
            for case, on_t, off_t in zip(food_cases, (True, float('nan'), float('inf')), (False, 100, 100)):
                cid = case['id']
                bad_tok_lines.append(json.dumps(dict(case_id=cid, pack='food', arm='with', reply=good[cid], prompt_tokens=on_t)))
                bad_tok_lines.append(json.dumps(dict(case_id=cid, pack='food', arm='without', reply=bad[cid], prompt_tokens=off_t)))
            bad_tok.write_text('\n'.join(bad_tok_lines), encoding='utf-8')
            bad_tok_report = compare.evaluate(replay_path=bad_tok, only_pack='food')
            self.assertIsNone(bad_tok_report['packs']['food']['replay']['prompt_token_overhead_avg'])
            # load_cases() rejects unknown/mismatched intent_key and missing required fields.
            for mutate in (
                lambda d: d['packs']['food'].__setitem__('intent_key', 'does_not_exist'),
                lambda d: next(c for c in d['cases'] if c['id'] == 'fd-01').__setitem__('intent_key', 'payment'),
                lambda d: next(c for c in d['cases'] if c['id'] == 'fd-01').pop('expected_intent'),
                lambda d: next(c for c in d['cases'] if c['id'] == 'fd-01').pop('expected_missing'),
            ):
                broken = compare.load_cases()
                mutate(broken)
                broken_path = Path(tmp) / 'broken_cases.json'
                broken_path.write_text(json.dumps(broken, ensure_ascii=False), encoding='utf-8')
                with self.assertRaises(ValueError):
                    compare.load_cases(broken_path)
