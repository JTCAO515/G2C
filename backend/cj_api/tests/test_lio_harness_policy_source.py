"""The reviewed arrival-card page through entry rules, reply, stored effect and rich.2 (#2838)."""
from datetime import date
import unittest
from unittest.mock import patch

from cj_api.lio_harness import TurnRequest, cards, handle_turn
from cj_api.lio_harness.data import FactCard, Source
from cj_api.lio_harness.policy_source import with_source
from cj_api.lio_harness.testing import ports
from cj_fact.arrival import load_rules
from test_lio_rich_show_row import row

DAY = date(2026, 12, 12)
URL = 'https://wb.beijing.gov.cn/en/express/202512/t20251231_4383257.html'


def answer(locale='en', today=DAY, *, shows=True, draft=None):
    text = '入境卡怎么填' if locale == 'zh' else 'How do I fill in the arrival card?'
    request = TurnRequest('run', 'scope', 'message', text, locale, today)
    if draft is None:
        draft = load_rules()['arrival_card']['summary'][locale]
    return handle_turn(request, ports([draft] * 4, shows_cards=shows)).reply


class PolicySource(unittest.TestCase):
    def test_republication_keeps_its_own_publisher_date_and_review(self):
        for locale, publisher, title in (
                ('zh', '北京市人民政府外事办公室', '警惕假冒外国人入境卡填报网站'),
                ('en', 'Foreign Affairs Office of Beijing Municipal Government', 'Beware of fraudulent arrival card websites')):
            with self.subTest(locale=locale):
                reply = answer(locale)
                self.assertFalse(reply.conservative)
                self.assertEqual((reply.sources[0].key, reply.sources[0].url), ('entry-card:0', URL))
                effect = cards.effect(reply.cards)
                expected = dict(kind='source', url=URL, title=title, publisher=publisher,
                                published_on='2025-12-31', observed_at='2026-12-12')
                with patch.dict('os.environ', CJ_LIO_ANSWER_RICH='on'):
                    self.assertEqual(row('rich2', effect, text=reply.text)['rich']['show'],
                                     dict(version='cards.1', cards=[expected]))
                    self.assertEqual(row('rich', effect, text=reply.text), row('rich', text=reply.text))
                old = answer(locale, shows=False)
                self.assertEqual((old.text, old.sources, old.cards), (reply.text, reply.sources, ()))

    def test_incomplete_or_replaced_page_does_not_inherit_the_review(self):
        for field, value in [('published', None), ('published', '2025-12-05'), ('url', 'https://www.nia.gov.cn/')]:
            rules = load_rules()
            source = rules['arrival_card']['sources'][0]
            if value is None:
                del source[field]
            else:
                source[field] = value
            with self.subTest(field=field, value=value), patch('cj_fact.arrival.load_rules', return_value=rules):
                reply = answer()
                self.assertEqual(reply.cards, ())
                self.assertTrue(reply.text.endswith('Please check the official source.'))
                self.assertEqual(answer('zh', draft='官方填报免费，请以官方为准。').text, '官方填报免费，请以官方为准。')

    def test_review_window_and_official_fallback(self):
        self.assertEqual(answer(today=date(2026, 12, 11)).cards, ())
        self.assertEqual(len(answer(today=date(2027, 1, 7)).cards), 1)
        expired = answer(today=date(2027, 1, 8), draft='Please check the official sources.')
        self.assertEqual(expired.cards, ())
        self.assertTrue(expired.sources)
        self.assertTrue(all(s.key.startswith('entry-official:') for s in expired.sources))

    def test_unreviewed_citation_and_conservative_answer_cannot_generate_a_card(self):
        other = FactCard('other', 'entry', 'other', (Source('entry-card:0', 'same URL', URL),))
        self.assertEqual(with_source('text', (other,), 'en'), ('text', ()))
        reply = answer(draft='')
        self.assertTrue(reply.conservative)
        self.assertEqual(reply.cards, ())
