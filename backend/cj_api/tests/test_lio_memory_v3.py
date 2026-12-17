"""#2666: what CJ_LIO_MEMORY_MODEL_V3 narrows, and that off changes nothing."""
import json
import os
from types import SimpleNamespace as N
import unittest
from unittest import mock

from cj_api import lio_memory_v3 as v3
from cj_api import local_lio_memory as host
from cj_api.lio_memory_preferences import sensitive, supported_preference


def switch(value):
    return mock.patch.dict(os.environ, {v3.SWITCH: value})


def entry(text, *quotes, kind='preference', slot='food.spice'):
    return N(slot=slot, kind=kind, text=text, evidence=tuple(N(quote=q) for q in quotes))


class Switch(unittest.TestCase):
    def test_only_on_is_on(self):
        with mock.patch.dict(os.environ):
            os.environ.pop(v3.SWITCH, None)
            self.assertFalse(v3.enabled())
        for value, expected in (('on', True), ('off', False), ('1', False), ('ON', False), ('', False)):
            with self.subTest(value=value), switch(value):
                self.assertIs(v3.enabled(), expected)


class Quotes(unittest.TestCase):
    # [L1] constructed fabrications: none of these quotes is in its turn, so none may be recorded.
    FABRICATED = (
        ('我想去外滩走走', '我不吃辣'), ('这家能吃辣吗', '我喜欢吃辣'), ('我不……辣的可以', '我不辣'),
        ('不，辣的可以', '不辣'), ('不。辣的可以', '不辣'), ('不\n辣的可以', '不辣'), ('不——辣的可以', '不辣'), ('不：辣的可以', '不辣'),
        ('No — spicy is fine', 'No spicy is fine'), ('No, spicy is fine', 'No spicy'), ('No. Spicy is fine', 'no spicy'),
        ('I am non-vegetarian', 'vegetarian'), ('I like quiet hotels', 'I like quiet hostels'),
        ('I stay 78 nights', 'I stay 7'), ('budget is 1.5k', 'budget is 15k'), ('I like trains', 'I prefer trains'),
        ('我喜欢慢节奏', '我喜欢快节奏'), ('带我去吃饭', '我喜欢安静的酒店'), ('quiet please', 'I always want quiet rooms'),
        ('', '我不吃辣'),
    )

    def test_every_fabricated_quote_is_refused(self):
        for original, quote in self.FABRICATED:
            with self.subTest(original=original, quote=quote):
                self.assertFalse(v3.records(entry(quote, quote), original))

    def test_one_fabricated_quote_sinks_the_entry(self):
        self.assertFalse(v3.records(entry('我喜欢慢节奏', '我喜欢慢节奏', '我喜欢博物馆'), '我喜欢慢节奏'))

    def test_no_quote_at_all_is_refused(self):
        self.assertFalse(v3.records(entry('我喜欢慢节奏'), '我喜欢慢节奏'))

    def test_a_verbatim_general_statement_is_recorded(self):
        for text in ('我喜欢慢节奏的旅行', 'I prefer quiet hotels', '我喜欢坐高铁'):
            with self.subTest(text=text):
                self.assertTrue(v3.records(entry(text, text), text))


class Guard(unittest.TestCase):
    def test_private_identifier_inference_and_hearsay_are_not_recorded(self):
        cases = (entry('我对花生过敏', '我对花生过敏'), entry('我坐轮椅', '我坐轮椅'),
                 entry('我的电话是13800138000', '我的电话是13800138000'),
                 entry('I like museums', 'I like museums', kind='inference'),
                 entry('朋友说坐高铁更好', '朋友说坐高铁更好'))
        for case in cases:
            with self.subTest(text=case.text):
                self.assertFalse(v3.records(case, case.text))


class Allows(unittest.TestCase):
    def test_off_is_the_pilot_rule_alone(self):
        value = entry('x', 'x')
        for accepted in (True, False):
            with switch('off'), mock.patch('cj_api.lio_memory_preferences.supported_preference', return_value=accepted), \
                    mock.patch.object(v3, 'records', side_effect=AssertionError('not consulted')):
                self.assertIs(v3.allows(value, 'x'), accepted)

    def test_on_needs_both(self):
        value = entry('x', 'x')
        for pilot, guard, expected in ((True, True, True), (True, False, False), (False, True, False)):
            with switch('on'), mock.patch('cj_api.lio_memory_preferences.supported_preference', return_value=pilot), \
                    mock.patch.object(v3, 'records', return_value=guard):
                self.assertIs(v3.allows(value, 'x'), expected)

    def test_on_never_accepts_what_the_pilot_rule_refuses(self):
        text = '随便聊聊'
        value = entry(text, text)
        self.assertFalse(supported_preference(value, text))
        with switch('on'):
            self.assertFalse(v3.allows(value, text))

    def test_publication_and_outcome_use_the_same_rule(self):
        self.assertIs(host.allows, v3.allows)


class Enqueue(unittest.TestCase):
    def run_turn(self, value, text=None, error=None):
        prepared = []

        class Stop(Exception):
            pass

        def prepare(token, **options):
            prepared.append(options)
            raise Stop

        def query(message_id):
            if error:
                raise error
            return N(raw=json.dumps(dict(text=text)).encode())

        extraction = host.LioMemoryExtraction(None, N(prepare=prepare), lambda: 'token')
        extraction._consented = lambda scope: True
        worker = N(messages=N(query=query))
        binding = N(scope=None, run_id='run', message_id='m')
        with switch(value):
            try:
                outcome = extraction.extract_outcome(worker, binding)
            except Stop:
                outcome = 'enqueue'
        self.assertEqual(bool(prepared), outcome == 'enqueue')
        return outcome

    def test_off_enqueues_as_before_without_reading_the_turn(self):
        self.assertEqual(self.run_turn('off', error=AssertionError('not read')), 'enqueue')

    def test_on_skips_private_and_identifier_turns(self):
        for text in ('我有糖尿病，喜欢安静的酒店', 'I am muslim and I like trains', '我的电话是13800138000，我喜欢坐高铁'):
            with self.subTest(text=text):
                self.assertFalse(v3.turn_may_be_stored(text))
                self.assertEqual(self.run_turn('on', text), (None, 'gated'))

    def test_on_enqueues_an_ordinary_turn(self):
        text = 'I prefer quiet hotels'
        self.assertFalse(sensitive(text))
        self.assertEqual(self.run_turn('on', text), 'enqueue')

    def test_on_does_not_enqueue_an_original_it_cannot_read(self):
        self.assertEqual(self.run_turn('on', error=ValueError('unreadable')), (None, 'gated'))


if __name__ == '__main__':
    unittest.main()
