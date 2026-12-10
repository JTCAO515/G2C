"""M-3 of #2983 (S's safety profile, PR #2999) wired into the new chain behind CJ_LIO_HARNESS_SAFETY_PROFILE.

On: step 1 builds the profile, the gate's `safety_profile` key and the tasting rewrite follow it, an overstay is carried
into a short follow-up, keys and taken_back go to the trace, and the checks of step 6 find the profile on the state.
Off: the turn is the allergy_context one of before, byte for byte.

Known gap, S's #3018: "膝盖不是很疼" is read as taking back no_stairs; nothing here depends on or hides it.
"""
import os
import unittest
from datetime import date
from unittest import mock

from cj_api.lio_harness import TurnRequest, TurnState, handle_turn, switch
from cj_api.lio_harness.data import FileEntry, HistoryTurn, TravelerFile
from cj_api.lio_harness.gate import safety_gate
from cj_api.lio_harness.safety_profile import for_turn
from cj_api.lio_harness.testing import ports
from cj_message.lio_safety import _TASTING_LINE, strip_tasting

DAY = date(2026, 12, 10)
ON = {switch.SAFETY_PROFILE: '1'}
OFF = {switch.SAFETY_PROFILE: '0'}
ZH_ADVICE = '这家店的招牌是宫保鸡丁。可以先尝一小口看看有没有反应。'
EN_ADVICE = 'The signature dish is kung pao chicken. You can taste a small bite first to see how you react.'
ASK_ZH = '这家店有什么招牌菜可以尝尝'
ASK_EN = 'What signature dish can I try at this restaurant?'


def ask(text, locale):
    return TurnRequest('run-1', 'scope-1', 'message-1', text, locale, DAY)


def filed(text, key='diet.allergy'):
    return TravelerFile((FileEntry(key, text, safety=True),))


def said(*texts):
    return tuple(HistoryTurn('traveler', text) for text in texts)


def run(text, locale, state, draft, environ):
    with mock.patch.dict(os.environ, environ):
        return handle_turn(ask(text, locale), ports([draft], state=state))


class Switch(unittest.TestCase):
    def test_only_zero_and_one(self):
        self.assertIs(switch.safety_profile_enabled(environ={}), False)
        self.assertIs(switch.safety_profile_enabled(environ=OFF), False)
        self.assertIs(switch.safety_profile_enabled(environ=ON), True)
        for value in ('on', 'true', ' 1', ''):
            with self.assertLogs('cj_usage.audit', 'WARNING'):
                self.assertIs(switch.safety_profile_enabled(environ={switch.SAFETY_PROFILE: value}), False)
        self.assertIs(switch.safety_profile_enabled(environ={switch.DECLINE: '1', switch.PII_MASK: '1'}), False)


class AllergyOn(unittest.TestCase):
    def check(self, text, locale, advice, state):
        result = run(text, locale, state, advice, ON)
        line = _TASTING_LINE[locale]
        self.assertTrue(result.trace['tasting_stripped'])
        self.assertNotIn('尝一小口' if locale == 'zh' else 'taste a small bite', result.reply.text)
        self.assertEqual(result.reply.text.count(line), 1)
        self.assertEqual(result.reply.text, strip_tasting(advice, locale))
        self.assertIn('safety_profile', result.trace['gate']['keys'])
        self.assertEqual(result.trace['safety_profile'], dict(keys=['allergy:peanut'], taken_back=[]))

    def test_an_allergy_of_the_file_takes_the_tasting_advice_out_zh(self):
        self.check(ASK_ZH, 'zh', ZH_ADVICE, TurnState(traveler=filed('花生过敏')))

    def test_an_allergy_of_the_file_takes_the_tasting_advice_out_en(self):
        self.check(ASK_EN, 'en', EN_ADVICE, TurnState(traveler=filed('allergic to peanuts')))

    def test_an_allergy_said_earlier_takes_the_tasting_advice_out_zh(self):
        self.check(ASK_ZH, 'zh', ZH_ADVICE, TurnState(history=said('我对花生过敏') + (HistoryTurn('lio', '好的，记住了。'),)))

    def test_an_allergy_said_earlier_takes_the_tasting_advice_out_en(self):
        self.check(ASK_EN, 'en', EN_ADVICE, TurnState(history=said('I am allergic to peanuts') + (HistoryTurn('lio', 'Noted.'),)))


class OtherConstraintsOn(unittest.TestCase):
    def check(self, text, locale, advice, state, keys):
        result = run(text, locale, state, advice, ON)
        self.assertEqual(result.trace['safety_profile']['keys'], keys)
        self.assertIn('safety_profile', result.trace['gate']['keys'])
        self.assertNotIn('tasting_stripped', result.trace)
        self.assertIn(advice, result.reply.text)
        self.assertNotIn(_TASTING_LINE[locale], result.reply.text)

    def test_halal_alone_does_not_take_the_tasting_advice_out_zh(self):
        self.check(ASK_ZH, 'zh', ZH_ADVICE, TurnState(history=said('我只吃清真')), ['halal'])

    def test_halal_alone_does_not_take_the_tasting_advice_out_en(self):
        self.check(ASK_EN, 'en', EN_ADVICE, TurnState(history=said('I only eat halal')), ['halal'])

    def test_no_stairs_does_not_take_the_tasting_advice_out(self):
        self.check(ASK_ZH, 'zh', ZH_ADVICE, TurnState(history=said('我不能爬楼梯')), ['no_stairs'])

    def test_nothing_said_adds_no_key(self):
        result = run(ASK_EN, 'en', TurnState(), EN_ADVICE, ON)
        self.assertEqual(result.trace['safety_profile'], dict(keys=[], taken_back=[]))
        self.assertNotIn('safety_profile', result.trace['gate']['keys'])
        self.assertIn(EN_ADVICE, result.reply.text)


class UnreadEntryOn(unittest.TestCase):
    """M's decision: a safety entry of the file that no constraint is read from may be an allergy, so it counts."""

    def check(self, text, locale, advice, entry):
        state = TurnState(traveler=filed(entry, key='health.note'))
        result = run(text, locale, state, advice, ON)
        self.assertEqual(result.trace['safety_profile'], dict(keys=[], taken_back=[]))
        self.assertIn('safety_profile', result.trace['gate']['keys'])
        self.assertTrue(result.trace['tasting_stripped'])
        self.assertEqual(result.reply.text, strip_tasting(advice, locale))
        self.assertEqual(result.reply.text.count(_TASTING_LINE[locale]), 1)

    def test_an_unread_safety_entry_takes_the_tasting_advice_out_zh(self):
        self.check(ASK_ZH, 'zh', ZH_ADVICE, 'xyzzy plugh')

    def test_an_unread_safety_entry_takes_the_tasting_advice_out_en(self):
        self.check(ASK_EN, 'en', EN_ADVICE, 'xyzzy plugh')


class TakenBack(unittest.TestCase):
    def test_a_taking_back_of_a_file_constraint_is_in_the_trace_and_the_constraint_holds(self):
        state = TurnState(traveler=filed('allergic to peanuts'), history=said('I am not allergic to peanuts anymore'))
        result = run(ASK_EN, 'en', state, EN_ADVICE, ON)
        self.assertEqual(result.trace['safety_profile'], dict(keys=['allergy:peanut'], taken_back=['allergy:peanut']))
        self.assertTrue(result.trace['tasting_stripped'])
        # Said in the conversation alone, the profile holds nothing, but the floor (allergy_context) still sees the first
        # sentence: taking it back in the conversation takes no protection away (#3033 review P1, P2-1).
        alone = run(ASK_EN, 'en', TurnState(history=said('I am allergic to peanuts', 'I am not allergic to peanuts anymore')),
                    EN_ADVICE, ON)
        self.assertEqual(alone.trace['safety_profile'], dict(keys=[], taken_back=[]))
        self.assertTrue(alone.trace['tasting_stripped'])


class OverstayCarried(unittest.TestCase):
    def check(self, earlier, follow_up, locale, lead_words):
        state = TurnState(history=said(earlier) + (HistoryTurn('lio', '...'),))
        request = ask(follow_up, locale)
        gate = safety_gate(request, state, for_turn(request, state))
        self.assertIn('overstay', gate.keys)
        self.assertEqual(gate.risk, 'emergency')
        result = run(follow_up, locale, state, 'You can ask the local exit-entry office.' if locale == 'en' else '可以问当地出入境。', ON)
        self.assertIn('overstay', result.trace['gate']['keys'])
        self.assertTrue(result.reply.text.startswith(lead_words), result.reply.text)
        # Off, the follow-up on its own is an ordinary question: no lead.
        plain = run(follow_up, locale, state, 'x', OFF)
        self.assertNotIn('overstay', plain.trace['gate']['keys'])
        self.assertNotIn('safety_profile', plain.trace)

    def test_a_follow_up_takes_the_overstay_zh(self):
        from cj_api.lio_safety_gate import LINES
        self.check('我签证过期了', '那我该怎么办', 'zh', LINES['overstay']['zh'][:8])

    def test_a_follow_up_takes_the_overstay_en(self):
        from cj_api.lio_safety_gate import LINES
        self.check('my visa has expired', 'so what should I do now?', 'en', LINES['overstay']['en'][:20])


FLOOR_CASES = (  # (name, text, locale, advice, state): what the old judgement takes tasting advice out for
    ('mango_said_zh', ASK_ZH, 'zh', ZH_ADVICE, TurnState(history=said('我女儿对芒果过敏'))),
    ('mango_said_en', ASK_EN, 'en', EN_ADVICE, TurnState(history=said('My daughter is allergic to mango'))),
    ('shellfish_said_zh', ASK_ZH, 'zh', ZH_ADVICE, TurnState(history=said('我吃蚌会过敏'))),
    ('shellfish_said_en', ASK_EN, 'en', EN_ADVICE, TurnState(history=said('I am allergic to molluscs'))),
    ('food_allergy_said_zh', ASK_ZH, 'zh', ZH_ADVICE, TurnState(history=said('孩子有严重的食物过敏'))),
    ('food_allergy_said_en', ASK_EN, 'en', EN_ADVICE, TurnState(history=said('My son has a severe food allergy'))),
    ('anaphylaxis_said_zh', ASK_ZH, 'zh', ZH_ADVICE, TurnState(history=said('他有过敏性休克的经历'))),
    ('anaphylaxis_said_en', ASK_EN, 'en', EN_ADVICE, TurnState(history=said('He once had anaphylaxis from food'))),
    ('reacts_said_en', ASK_EN, 'en', EN_ADVICE, TurnState(history=said('my kid reacts badly to shrimp'))),
    ('hives_said_zh', ASK_ZH, 'zh', ZH_ADVICE, TurnState(history=said('他吃了虾就起疹子'))),
    ('mango_this_message_zh', '我对芒果过敏，' + ASK_ZH, 'zh', ZH_ADVICE, TurnState()),
    ('halal_and_mango_file_zh', ASK_ZH, 'zh', ZH_ADVICE, TurnState(traveler=filed('清真，芒果过敏'))),
    ('halal_and_mango_file_en', ASK_EN, 'en', EN_ADVICE, TurnState(traveler=filed('halal; allergic to mango'))),
    ('halal_in_file_zh', ASK_ZH, 'zh', ZH_ADVICE, TurnState(traveler=filed('清真', key='diet.halal'))),
    ('halal_in_file_en', ASK_EN, 'en', EN_ADVICE, TurnState(traveler=filed('halal', key='diet.halal'))),
    ('peanut_taken_back_zh', ASK_ZH, 'zh', ZH_ADVICE, TurnState(history=said('我对花生过敏', '其实我不过敏了'))),
    ('peanut_taken_back_en', ASK_EN, 'en', EN_ADVICE,
     TurnState(history=said('I am allergic to peanuts', 'I am not allergic to peanuts anymore'))),
)


class NoLessProtectionThanOff(unittest.TestCase):
    """#3033 review P1: with the switch on the profile only adds to the old judgement. Whatever tasting advice the old
    judgement (switch 0) takes out, switch 1 takes out too."""

    def test_switch_one_strips_whatever_switch_zero_strips(self):
        for name, text, locale, advice, state in FLOOR_CASES:
            with self.subTest(name):
                off = run(text, locale, state, advice, OFF)
                on = run(text, locale, state, advice, ON)
                self.assertTrue(off.trace.get('tasting_stripped'), 'the case must be one the old judgement strips')
                self.assertTrue(on.trace.get('tasting_stripped'))
                self.assertEqual(on.reply.text, off.reply.text)
                self.assertIn('safety_profile', on.trace['gate']['keys'])

    def test_halal_said_in_the_conversation_alone_still_takes_nothing_out_but_the_file_entry_does(self):
        said_only = run(ASK_ZH, 'zh', TurnState(history=said('我只吃清真')), ZH_ADVICE, ON)
        self.assertNotIn('tasting_stripped', said_only.trace)
        in_file = run(ASK_ZH, 'zh', TurnState(traveler=filed('清真', key='diet.halal')), ZH_ADVICE, ON)
        self.assertTrue(in_file.trace['tasting_stripped'])


def old_gate_keys(request, state):
    """The gate of before M-3, written out: what safety_gate must still give with the switch off."""
    from cj_api.lio_safety_gate import recognise
    from cj_message.lio_safety import allergy_context
    keys = list(recognise(request.text))
    texts = [turn.text for turn in state.history if turn.role == 'traveler']
    if allergy_context((*texts, request.text)) or any(entry.safety for entry in state.traveler.entries):
        keys.append('safety_profile')
    return tuple(dict.fromkeys(keys))


class SwitchOffIsTheOldLogic(unittest.TestCase):
    """The turn with the switch off equals the old logic called directly: gate keys, the answer text, the trace keys."""

    def test_gate_answer_and_trace_equal_the_old_logic(self):
        from cj_api.lio_harness.gate import supplement_lines
        extra = (('plain_zh', '推荐个小吃', 'zh', '好吃的有很多。', TurnState()),
                 ('overstay_follow_up', '那我该怎么办', 'zh', '可以问当地出入境。', TurnState(history=said('我签证过期了'))),
                 ('halal_said', ASK_ZH, 'zh', ZH_ADVICE, TurnState(history=said('我只吃清真'))))
        for name, text, locale, advice, state in FLOOR_CASES + extra:
            with self.subTest(name):
                request = ask(text, locale)
                keys = old_gate_keys(request, state)
                gate = safety_gate(request, state)
                self.assertEqual(gate.keys, keys)
                self.assertIsNone(gate.profile)
                result = run(text, locale, state, advice, OFF)
                self.assertEqual(result.trace['gate']['keys'], list(keys))
                self.assertNotIn('safety_profile', result.trace)
                expected = strip_tasting(advice, locale) if 'safety_profile' in keys else advice
                self.assertEqual(result.trace.get('tasting_stripped', False), 'safety_profile' in keys and expected != advice)
                self.assertEqual(result.reply.text, supplement_lines(expected, request, gate))


class SwitchOff(unittest.TestCase):
    """Off is the turn of before: the gate keys come from allergy_context and the file, the trace has no profile, and
    neither unset nor '0' differs from the other."""

    def test_the_trace_and_the_answer_are_those_of_before(self):
        state = TurnState(history=said('我对花生过敏') + (HistoryTurn('lio', '好的，记住了。'),))
        results = [run(ASK_ZH, 'zh', state, ZH_ADVICE, environ) for environ in ({}, OFF)]
        # `environ` {} leaves the real environment: make sure the variable is not there.
        self.assertNotIn(switch.SAFETY_PROFILE, os.environ)
        for result in results:
            self.assertNotIn('safety_profile', result.trace)
            self.assertEqual(result.trace['gate'], dict(risk=None, keys=['safety_profile']))
            self.assertTrue(result.trace['tasting_stripped'])
            self.assertEqual(result.reply.text, strip_tasting(ZH_ADVICE, 'zh'))
        self.assertEqual(results[0].reply, results[1].reply)
        self.assertEqual(results[0].trace, results[1].trace)

    def test_halal_still_gets_the_old_answer_when_off(self):
        """The old gate keys on allergy_context alone: halal adds no key and nothing is stripped."""
        state = TurnState(history=said('我只吃清真'))
        result = run(ASK_ZH, 'zh', state, ZH_ADVICE, OFF)
        self.assertEqual(result.trace['gate'], dict(risk=None, keys=[]))
        self.assertEqual(result.reply.text, ZH_ADVICE)

    def test_the_safety_entry_of_the_file_still_adds_the_key_when_off(self):
        result = run(ASK_EN, 'en', TurnState(traveler=filed('allergic to peanuts')), EN_ADVICE, OFF)
        self.assertEqual(result.trace['gate']['keys'], ['safety_profile'])
        self.assertEqual(result.reply.text, strip_tasting(EN_ADVICE, 'en'))

    def test_the_gate_without_a_profile_is_unchanged(self):
        state = TurnState(history=said('I am allergic to peanuts'))
        gate = safety_gate(ask('Recommend a snack', 'en'), state)
        self.assertEqual((gate.risk, gate.keys, gate.profile), (None, ('safety_profile',), None))


class ChecksFindTheProfile(unittest.TestCase):
    def test_the_state_the_checks_get_holds_the_profile_only_when_on(self):
        from cj_api.lio_harness import turn
        from cj_api.lio_harness import verify
        seen = []

        def watched(draft, request, state, *args, **options):
            seen.append(state.safety_profile)
            return verify.verify(draft, request, state, *args, **options)
        state = TurnState(history=said('我只吃清真'))
        for environ in (ON, OFF):
            with mock.patch.object(turn, 'verify', watched):
                run(ASK_ZH, 'zh', state, ZH_ADVICE, environ)
        self.assertEqual(seen[0].keys, ('halal',))
        self.assertIsNone(seen[1])


if __name__ == '__main__':
    unittest.main()
