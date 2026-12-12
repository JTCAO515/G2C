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
