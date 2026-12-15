"""#2991: use the fixed channel and its reviewed lead, before any draft or reply text is added."""
from datetime import date
import unittest

from cj_api.lio_harness import TurnRequest, TurnState
from cj_api.lio_harness.data import Gate
from cj_api.lio_harness.gate import fixed_lines, notice_lines, safety_gate
from cj_api.lio_harness.local_help import local_help
from cj_api.lio_harness.router import route_intent
from cj_api.lio_safety_gate import LINES


def turn(text, locale):
    request = TurnRequest('run', 'scope', 'message', text, locale, date(2026, 12, 12))
    state = TurnState()
    gate = safety_gate(request, state)
    channel = route_intent(request, state, gate).intent.channel
    lead = fixed_lines(request, gate) if channel == 'fixed' else notice_lines(request, gate)
    return lead, local_help(channel, gate, lead, locale)


class LocalHelp(unittest.TestCase):
    def test_six_fixed_kinds_and_the_ambulance_only_variant(self):
        # Reviewed in #1863, #2715 and #2661 (7539404812). The second passport line has no phone number.
        for key, zh, en, expected in (
                ('emergency', '我朋友晕倒了', 'My friend collapsed', (('120', '110'),)),
                ('emergency', '吃了花生喉咙肿了', 'I ate peanuts and my throat is swelling', (('120',),)),
                ('medical', '我发烧了', 'I have a fever', (('120',),)),
                ('police', '我被抢了', 'I was robbed', (('110',),)),
                ('lost_documents', '护照丢了怎么办', 'I lost my passport', (('110',), ())),
                ('overstay', '我签证过期了', 'I overstayed my visa', (('12367', '+86-12367'),)),
                ('crisis', '我不想活了', 'I want to hurt myself', (('120', '110', '12356'),))):
            for locale, text in (('zh', zh), ('en', en)):
                with self.subTest(text=text):
                    lead, card = turn(text, locale)
                    self.assertEqual(card.kind, 'local_help')
                    self.assertEqual(tuple(row.category for row in card.channels), (key,) * len(expected))
                    self.assertEqual(tuple(row.numbers for row in card.channels), expected)
                    self.assertEqual([row.text for row in card.channels], lead.splitlines())

    def test_overlap_keeps_only_the_lines_actually_given(self):
        lead, card = turn('我朋友晕倒了，护照也丢了', 'zh')
        self.assertEqual([(row.category, row.numbers) for row in card.channels],
                         [('emergency', ('120', '110')), ('lost_documents', ())])
        self.assertEqual([row.text for row in card.channels], lead.splitlines())
        self.assertIn('使馆或领馆', card.channels[1].text)
        _, card = turn('我朋友晕倒了，我对花生过敏', 'zh')
        self.assertEqual(len(card.channels), 1)
        self.assertNotIn('花生', card.channels[0].text)

    def test_no_card_for_ordinary_turns_or_notice_only(self):
        for text in ('故宫要预约吗', '我对花生过敏，帮我推荐菜', '救护车免费吗，只是好奇',
                     'Where can I buy a first aid kit?', 'I nearly fainted at the prices', '我闻到煤气味'):
            with self.subTest(text=text):
                self.assertIsNone(turn(text, 'en')[1])
        self.assertTrue(turn('我闻到煤气味', 'zh')[0])  # #3089 notice on a model turn

    def test_no_channel_inferred_from_untrusted_text_or_unrelated_keys(self):
        gate = Gate('emergency', ('police',))
        police = LINES['police']['en']
        for channel in ('model', 'fixed_only', 'program', 'legacy'):
            self.assertIsNone(local_help(channel, gate, police, 'en'))
        for lead in ('', police + ' 120', LINES['overstay']['en'], LINES['police']['zh']):
            self.assertIsNone(local_help('fixed', gate, lead, 'en'))
        self.assertEqual(local_help('fixed', gate, police, 'fr').channels[0].text, police)
