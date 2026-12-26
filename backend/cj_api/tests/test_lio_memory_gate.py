"""CJ_LIO_MEMORY_EXTRACT_GATE: a listed account's turn with no preference cue skips the extraction call entirely."""
import importlib.util
import itertools
import json
import os
import random
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from cj_api import lio_memory_gate as gate
from cj_api.local_app import ISSUER, scope_for
from cj_api.local_lio_memory import LioMemoryExtraction
from cj_memory_jobs.codec import Unavailable

ALICE, BOB = 'm4-synthetic-demo-aaaaaaaaaaaa', 'm4-synthetic-demo-bbbbbbbbbbbb'


def env(switch=None, subjects=None):
    values = {'CJ_LIO_MEMORY_CONSENT_REQUIRED': '0'}
    if switch is not None:
        values[gate.SWITCH] = switch
    if subjects is not None:
        values[gate.SUBJECTS] = subjects if isinstance(subjects, str) else json.dumps(subjects)
    patch = mock.patch.dict(os.environ, values)
    patch.start()
    for name in (gate.SWITCH, gate.SUBJECTS):
        if name not in values:
            os.environ.pop(name, None)
    return patch


class Switch(unittest.TestCase):
    def setUp(self):
        self.patch = None

    def tearDown(self):
        if self.patch is not None:
            self.patch.stop()

    def use(self, switch=None, subjects=None):
        if self.patch is not None:
            self.patch.stop()
        self.patch = env(switch, subjects)

    def test_default_is_off(self):
        self.use(subjects=[ALICE])
        self.assertFalse(gate.gate_on())
        self.assertEqual(gate.gate_subjects(), frozenset())
        self.assertFalse(gate.gate_for(scope_for(ISSUER, ALICE)))
        self.use('0', [ALICE])
        self.assertFalse(gate.gate_for(scope_for(ISSUER, ALICE)))

    def test_on_needs_the_list(self):
        self.use('1')
        self.assertFalse(gate.gate_for(scope_for(ISSUER, ALICE)))
        for raw in ('', '  ', '[]'):
            with self.subTest(raw=raw):
                self.use('1', raw)
                self.assertFalse(gate.gate_for(scope_for(ISSUER, ALICE)))
        self.use('1', [ALICE])
        self.assertTrue(gate.gate_for(scope_for(ISSUER, ALICE)))
        self.assertFalse(gate.gate_for(scope_for(ISSUER, BOB)))
        self.assertFalse(gate.gate_for(ALICE))                              # a bare subject is not an account scope
        self.assertFalse(gate.gate_for(None))                               # no scope: off

    def test_invalid_switch_values_are_off_with_one_audit_line(self):
        for value in ('', 'true', 'on', '2', 'yes', ' 1', '1 '):
            with self.subTest(value=value):
                self.use(value, [ALICE])
                with self.assertLogs('cj_usage.audit', 'WARNING') as logs:
                    self.assertFalse(gate.gate_for(scope_for(ISSUER, ALICE)))
                self.assertEqual(len(logs.output), 1)
                self.assertIn('LIO_MEMORY_EXTRACT_GATE_INVALID', logs.output[0])

    def test_an_unusable_list_is_off_for_everybody(self):
        for raw in ('not json', '{"a": 1}', '"' + ALICE + '"', json.dumps([ALICE, ALICE]), json.dumps([ALICE, '']),
                    json.dumps([ALICE, '  ']), json.dumps([ALICE, 3]), json.dumps([ALICE, None]), json.dumps([[ALICE]]),
                    json.dumps([ALICE, [ALICE], [ALICE]]), '[' * 100000 + ']' * 100000, '[' * 100000):
            with self.subTest(raw=raw[:40]):
                self.use('1', raw)
                with self.assertLogs('cj_usage.audit', 'WARNING') as logs:
                    self.assertEqual(gate.gate_subjects(), frozenset())
                self.assertIn('LIO_MEMORY_EXTRACT_GATE_SUBJECTS_INVALID', logs.output[0])
                self.assertFalse(gate.gate_for(scope_for(ISSUER, ALICE)))

    def test_a_recursion_error_is_off_not_an_exception(self):
        # How deep json.loads may go depends on the interpreter; a million `[` raises RecursionError on 3.14.
        for raw in ('[' * 1000000 + ']' * 1000000, json.dumps([ALICE])):
            with self.subTest(raw=raw[:10]):
                self.use('1', raw)
                with mock.patch.object(gate.json, 'loads', side_effect=RecursionError), \
                        self.assertLogs('cj_usage.audit', 'WARNING') as logs:
                    self.assertFalse(gate.gate_for(scope_for(ISSUER, ALICE)))
                self.assertIn('error=RecursionError', logs.output[0])
        self.use('1', '[' * 1000000 + ']' * 1000000)
        with self.assertLogs('cj_usage.audit', 'WARNING'):
            self.assertFalse(gate.gate_for(scope_for(ISSUER, ALICE)))

    def test_all_enables_gate_for_every_account_only_when_exact(self):
        self.use(subjects='all')
        self.assertEqual(gate.gate_subjects(), frozenset())
        self.assertFalse(gate.gate_for(scope_for(ISSUER, ALICE)))
        self.use('0', 'all')
        self.assertFalse(gate.gate_for(scope_for(ISSUER, ALICE)))
        self.use('on', 'all')
        with self.assertLogs('cj_usage.audit', 'WARNING'):
            self.assertFalse(gate.gate_for(scope_for(ISSUER, ALICE)))
        self.use('1', 'all')
        self.assertEqual(gate.gate_subjects(), gate.EVERYONE)
        self.assertTrue(gate.gate_for(scope_for(ISSUER, ALICE)))
        self.assertTrue(gate.gate_for(scope_for(ISSUER, BOB)))
        self.assertTrue(gate.gate_for(scope_for(ISSUER, 'anyone')))
        self.assertFalse(gate.gate_for(None))
        for bad in ('ALL', ' all ', 'all ', ' all', '"all"', 'not json'):
            with self.subTest(bad=bad):
                self.use('1', bad)
                with self.assertLogs('cj_usage.audit', 'WARNING'):
                    self.assertEqual(gate.gate_subjects(), frozenset())
                self.assertFalse(gate.gate_for(scope_for(ISSUER, ALICE)))
        for closed in ('["all"]', '[]', '', '  '):
            with self.subTest(closed=closed):
                self.use('1', closed)
                self.assertFalse(gate.gate_for(scope_for(ISSUER, ALICE)))
                self.assertFalse(gate.gate_for(scope_for(ISSUER, BOB)))


class Cue(unittest.TestCase):
    def test_preferences_are_cues(self):
        for text in ('我不吃辣，成都有什么好吃的？', "I'm vegetarian, what can I eat in Beijing?", 'no spicy please', 'vegan',
                     '素食', '不要辣', 'wheelchair access?', 'travelling with kids', 'budget trip', '我prefer quiet hotels',
                     'I 不吃辣', 'museums', '我喜欢豪华酒店。我喜欢博物馆。', "I'm travelling with my parents.",
                     '我第一次来中国', 'I usually budget 500 yuan per day when I travel.', '记住，我喜欢住豪华酒店。'):
            with self.subTest(text=text):
                self.assertTrue(gate.has_preference_cue(text))

    def test_plain_questions_are_not(self):
        for text in ('成都有什么好吃的？', 'How do I get from Pudong Airport to the Bund?', '外国游客怎么用支付宝？',
                     "What's the weather tomorrow?", '故宫几点开门？', 'Where can I buy a SIM card at the airport?'):
            with self.subTest(text=text):
                self.assertFalse(gate.has_preference_cue(text))

    def test_anything_odd_is_a_cue(self):
        for value in (None, b'bytes', 3, ['我不吃辣']):
            self.assertTrue(gate.has_preference_cue(value))

    def test_every_pilot_form_is_a_cue(self):
        from cj_api.lio_memory_preferences import _FORMS, _value
        for text in ('a slow travel pace', '每天只两个景点', 'budget-friendly trips', 'family-friendly hotels', 'architecture',
                     '菜市场', 'savory flavours', '当地美食', 'quieter entrances at parks', '使用安静的入口', 'mild food'):
            with self.subTest(text=text):
                self.assertTrue(any(_value(form, text) is not None for form in _FORMS.values()))   # a supported value
                self.assertTrue(gate.has_preference_cue(text))


def _strings(items):
    """Every string a (lookaround-free) parsed pattern matches, with each repeat taken at its minimum and minimum + 1."""
    from re import _constants as C
    out = ['']
    for op, av in items:
        if op is C.LITERAL:
            options = [chr(av)]
        elif op is C.SUBPATTERN:
            options = _strings(av[-1])
        elif op is C.BRANCH:
            options = [text for branch in av[1] for text in _strings(branch)]
        elif op is C.IN:
            options = list(dict.fromkeys(chr(value) if kind is C.LITERAL else chr(value[edge])
                                         for kind, value in av for edge in ((0, 1) if kind is C.RANGE else (0,))))
            assert all(kind in (C.LITERAL, C.RANGE) for kind, _ in av), av
        elif op in (C.MAX_REPEAT, C.MIN_REPEAT):
            low, high, sub = av
            each = _strings(sub)
            options = [''.join(parts) for count in sorted({low, min(high, low + 1)})
                       for parts in itertools.product(each, repeat=count)]
        else:
            raise AssertionError(f'unsupported pattern element {op}')
        out = [left + right for left in out for right in options]
    return out


class Writable(unittest.TestCase):
    """Review 820452ee P2-2: the width the gate relies on is the form layer plus `supported_preference`, which writes a
    turn only when every statement fully matches a pilot form. Every text built from `_FORMS` (with the remember prefix,
    the travel suffix, case changes, punctuation and several statements) that could be written must be a cue."""

    @staticmethod
    def writable(text):
        from cj_api import lio_memory_preferences as prefs
        if prefs.sensitive(text):
            return False
        statements = prefs._statements(text)
        return ((bool(statements) and all(any(prefs._value(form, statement) is not None for form in prefs._FORMS.values())
                                          for statement in statements))
                or prefs.explicit_pilot_preferences(text, tuple(prefs.PREFERENCE_SLOTS), max_entries=4) is not None
                # #2065: a mixed turn with one stated preference clause
                or any(prefs._mixed_values(form, text) for form in prefs._FORMS.values()))

    @staticmethod
    def candidates():
        from re import _parser
        from cj_api.lio_memory_preferences import _FORMS
        base = list(dict.fromkeys(text for form in _FORMS.values() for text in _strings(_parser.parse(form.pattern, form.flags))))
        remember = ('', '记住，', '请记住：', '请帮我记住 ', 'Remember that ', 'please remember, ', 'REMEMBER ')
        travel = ('', ' when I travel', ' when travelling', ' when traveling')
        case = (str, str.lower, str.upper, str.title, str.capitalize)
        end = ('', '.', '。', '!', '！')
        texts = list(base)
        texts += [case[i % 5](remember[i % 7] + text + travel[i % 4]) + end[i % 5] for i, text in enumerate(base) if i % 4 == 0]
        rng = random.Random(2203)
        for _ in range(3000):
            first, second = rng.sample(base, 2)
            texts.append(case[rng.randrange(5)](first) + rng.choice(('. ', '。', '! ', '！', '.\n')) + second + rng.choice(end))
        # #2065: a preference clause next to a plain request, in either order
        requests = ('帮我规划北京三天行程', '推荐一下上海的住处', 'plan three days in Beijing', 'what should I do in Shanghai')
        for _ in range(3000):
            first, request = rng.choice(remember) + rng.choice(base) + rng.choice(travel), rng.choice(requests)
            joint = rng.choice(('，', ', ', '；', '。', '. ', '\n'))
            pair = (case[rng.randrange(5)](first), request) if rng.randrange(2) else (request, case[rng.randrange(5)](first))
            texts.append(pair[0] + joint + pair[1] + rng.choice(end))
        return texts

    def test_every_writable_form_is_a_cue(self):
        written = [text for text in self.candidates() if self.writable(text)]
        self.assertGreater(len(written), 50000)                             # the generator really reaches the forms
        mixed = [text for text in written if any(r in text for r in ('帮我规划北京', '推荐一下上海', 'plan three days', 'what should I do'))]
        self.assertGreater(len(mixed), 2000)                                # and the #2065 mixed turns
        gated = [text for text in written if not gate.has_preference_cue(text)]
        self.assertEqual(gated, [])


class Messages:
    def __init__(self, text=None, error=None):
        self.text, self.error, self.asked = text, error, []

    def query(self, message_id):
        self.asked.append(message_id)
        if self.error is not None:
            raise self.error
        return SimpleNamespace(raw=json.dumps(dict(text=self.text)))


class Reached(Exception):
    pass


class Extract(unittest.TestCase):
    def setUp(self):
        self.patch = None
        self.prepared, self.streamed = [], []

    def tearDown(self):
        if self.patch is not None:
            self.patch.stop()

    def run_extract(self, text, *, switch='1', subjects=(ALICE,), subject=ALICE, messages=None):
        self.patch = env(switch, list(subjects))

        def prepare(*args, **kwargs):
            self.prepared.append(kwargs)
            raise Reached

        def stream(*args):
            self.streamed.append(args)
            raise AssertionError('the extraction model was called')
        messages = messages if messages is not None else Messages(text)
        worker = SimpleNamespace(messages=messages, _registered_stream=stream, provider=None, budget_exit=None)
        binding = SimpleNamespace(scope=scope_for(ISSUER, subject), message_id='m1', run_id='r1')
        extraction = LioMemoryExtraction(database=SimpleNamespace(), candidates=SimpleNamespace(prepare=prepare),
                                         credential=lambda: 'token')
        return extraction.extract(worker, binding), messages

    def test_on_without_a_cue_prepares_nothing_and_calls_no_model(self):
        text = 'How do I get from Pudong Airport to the Bund?'
        with self.assertLogs('cj_usage.audit', 'INFO') as logs:
            result, messages = self.run_extract(text)
        self.assertIsNone(result)
        self.assertEqual((self.prepared, self.streamed), ([], []))
        self.assertEqual(messages.asked, ['m1'])
        gated = [line for line in logs.output if 'LIO_MEMORY_EXTRACT_GATED' in line]
        self.assertEqual(len(gated), 1)
        self.assertIn('run_id=r1', gated[0])
        self.assertFalse(any('Pudong' in line or 'Bund' in line for line in logs.output))   # the text never reaches the log

    def test_on_with_a_cue_takes_the_existing_path(self):
        for text in ('我不吃辣，成都有什么好吃的？', 'I prefer quiet hotels', '我喜欢博物馆'):
            with self.subTest(text=text), self.assertRaises(Reached):
                self.run_extract(text)
            self.patch.stop()
            self.patch = None
        self.assertEqual(len(self.prepared), 3)
        # NEW-006 always-on privacy filter blocks sensitive health/faith/diet turns pre-enqueue
        # even when they match a preference cue.
        result, messages = self.run_extract("I'm vegetarian")
        self.assertIsNone(result)
        self.assertEqual(len(self.prepared), 3)
        self.assertEqual(messages.asked, ['m1'])

    def test_off_or_another_account_takes_the_existing_path_and_reads_nothing(self):
        # Preference gate off or unlisted account: ordinary non-sensitive turns still reach prepare(),
        # reading the original at most once for the always-on NEW-006 privacy filter.
        for options in (dict(switch='0'), dict(switch='bogus'), dict(subjects=(BOB,)), dict(subjects=())):
            seen = Messages('What is the weather tomorrow?')
            with self.subTest(**{k: str(v) for k, v in options.items()}), self.assertRaises(Reached):
                self.run_extract('What is the weather tomorrow?', messages=seen, **options)
            self.assertEqual(seen.asked, ['m1'])
            self.patch.stop()
            self.patch = None
        # Sensitive/PII turns are still blocked pre-enqueue even when the preference gate is off.
        for sensitive_text in ("I'm vegetarian", 'My email is traveler@example.com'):
            result, seen = self.run_extract(sensitive_text, switch='0')
            self.assertIsNone(result)
            self.assertEqual(seen.asked, ['m1'])
            self.patch.stop()
            self.patch = None

    def test_a_message_that_cannot_be_read_is_never_gated(self):
        for messages in (Messages(error=Unavailable('down')), Messages(text=None), SimpleNamespace()):
            with self.subTest(messages=type(messages).__name__), self.assertRaises(Reached):
                self.run_extract(None, messages=messages)
            self.patch.stop()
            self.patch = None

    def test_without_consent_the_consent_hold_comes_first(self):
        from cj_api import lio_memory_consent as consent
        with mock.patch.dict(os.environ, {'CJ_LIO_MEMORY_CONSENT_REQUIRED': '1'}), \
                mock.patch.object(consent.ConsentStore, 'granted', lambda self, scope: False):
            unread = Messages(error=AssertionError('the message was read'))
            worker = SimpleNamespace(messages=unread)
            binding = SimpleNamespace(scope=scope_for(ISSUER, ALICE), message_id='m1', run_id='r1')
            with mock.patch.dict(os.environ, {gate.SWITCH: '1', gate.SUBJECTS: json.dumps([ALICE])}):
                extraction = LioMemoryExtraction(database=SimpleNamespace(), candidates=None, credential=None)
                self.assertIsNone(extraction.extract(worker, binding))
        self.assertEqual(unread.asked, [])


class OfflineEvaluation(unittest.TestCase):
    def test_no_labelled_preference_is_ever_gated(self):
        path = Path(__file__).resolve().parents[3] / 'eval' / 'lio_memory_gate_eval.py'
        spec = importlib.util.spec_from_file_location('lio_memory_gate_eval', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        report = module.run()
        self.assertEqual(report['preference_gated'], 0, report['preference_misses'])
        self.assertGreaterEqual(report['preference_total'], 40)
        self.assertGreaterEqual(report['no_preference_total'], 25)


if __name__ == '__main__':
    unittest.main()
