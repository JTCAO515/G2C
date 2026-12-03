"""Variant evaluation of CJ_LIO_FIXED_PARTIAL_SAVE (coordinator, 2026-12-02): the Hong Kong v2/v3 shapes of fixed items, crossed
with the ways a model writes them inconsistently. Every variant must save the plan (each fixed item locked, or named in the
follow-up, or mentioned by the generic sentence), or end on a clear question that does not say "nothing has been saved".

Local fake model output, no network. Each variant is a deterministic combination; the seed only picks which combinations.
"""
import itertools
import json
import random
import unittest
from unittest.mock import patch

from test_lio_fixed_partial import WISH_TEXT, loose_item, scenario
from test_lio_planning_flow import answer
from cj_api.lio_flow_intake import _drop_wish_items


def is_wish(item):
    probe = [json.loads(json.dumps(item))]
    return _drop_wish_items(probe) == 1

SAVED_NOT = ('尚未保存', 'nothing has been saved')
GENERIC = ('你提到的固定安排我还没排进去', '你还提到了一项已经确定的安排')

# The traveler's words in the Hong Kong shapes: v2 plan2d had two sightseeing wishes, v3 plan3 three.
QUOTES = ('第一天故宫和景山', '第二天颐和园', '第三天长城')
TAIL = '第一天故宫和景山，第二天颐和园，第三天长城。'

KINDS = ('appointment', 'hotel', 'intent')
LOCKS = (True, False, None)
VALUES = ('none', 'time', 'date_time', 'place')
DECLARED = ('none', 'all_when', 'conflict', 'timezone_unknown', 'timezone_uncertain', 'unknown_and_uncertain')
QUOTE_MODES = ('own', 'not_in_text', 'duplicate', 'detail_mismatch')


def item_for(index, kind, lock, values, declared, quote_mode):
    quote = QUOTES[index % len(QUOTES)]
    if quote_mode == 'not_in_text':
        quote = quote + '附近的小吃'
    elif quote_mode == 'duplicate':
        quote = QUOTES[0]
    label = {'第一天故宫和景山': '故宫', '第二天颐和园': '颐和园', '第三天长城': '长城'}.get(quote, '小吃')
    fields = dict(kind=kind, locked=lock, unknown_fields=[], uncertain_fields={})
    if values in ('time', 'date_time'):
        fields.update(start_time='10:00', end_time='12:00')
    if values == 'date_time':
        fields.update(start_date='2026-11-13', end_date='2026-11-13')
    if values == 'place':
        fields.update(start_place=label, end_place=label)
    if declared == 'all_when':
        fields['unknown_fields'] = [p for p in ('start_date', 'start_time', 'end_time') if fields.get(p) is None]
    elif declared == 'conflict':
        fields['unknown_fields'] = ['start_date', 'start_time', 'end_time']
    elif declared == 'timezone_unknown':
        fields['unknown_fields'] = ['start_timezone']
    elif declared == 'timezone_uncertain':
        fields['uncertain_fields'] = {'start_timezone': 'not stated'}
    elif declared == 'unknown_and_uncertain':
        fields['unknown_fields'] = ['start_time']
        fields['uncertain_fields'] = {'start_time': 'not stated'}
    details = ('第二天下午再说',) if quote_mode == 'detail_mismatch' else ()
    return loose_item(label, quote, kind=kind, details=details, **{k: v for k, v in fields.items() if k != 'kind'})


def variants(count=72, seed=20261202):
    grid = list(itertools.product(KINDS, LOCKS, VALUES, DECLARED, QUOTE_MODES))
    picked = random.Random(seed).sample(grid, count)
    for number, combo in enumerate(picked):
        size = 2 + number % 2            # v2 shape (two items) and v3 shape (three items)
        yield combo, [item_for(i, *combo) if i == 0 else item_for(i, 'appointment', None, 'none', 'all_when', 'own')
                      for i in range(size)]


class FixedVariants(unittest.TestCase):
    def test_every_variant_saves_or_asks_a_clear_question(self):
        outcomes = {'saved': 0, 'question': 0}
        for combo, items in variants():
            with self.subTest(combo=combo, size=len(items)):
                with patch('cj_api.local_lio_national.partial_save_enabled', side_effect=lambda scope: True):
                    published, events, _, _ = scenario(items, tail=TAIL, env={})
                text = answer(events)
                if published:
                    outcomes['saved'] += 1
                    details = published[0][3]
                    locked = [item['description'] for item in details.fields.get('fixed_items', [])]
                    generic = any(sentence in details.followup for sentence in GENERIC)
                    for item in items:
                        if is_wish(item):
                            continue        # a plain sightseeing wish is not a fixed arrangement (the existing wish rule)
                        quote = item['quote']
                        self.assertTrue(quote in locked or '「' + quote + '」' in details.followup or generic,
                                        (quote, locked, details.followup))
                else:
                    outcomes['question'] += 1
                    self.assertTrue(text.strip(), 'no answer at all')
                    self.assertFalse(any(word in text for word in SAVED_NOT), text)
        print('FIXED_VARIANTS', json.dumps(outcomes))
        self.assertGreater(outcomes['saved'], 0)


if __name__ == '__main__':
    unittest.main()
