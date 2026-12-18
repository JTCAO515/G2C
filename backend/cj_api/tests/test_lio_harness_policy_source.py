"""The reviewed arrival-card page through entry rules, reply, stored effect and rich.2 (#2838)."""
from datetime import date
import unittest
from unittest.mock import patch

from cj_api.lio_entry_rules import entry_reply
from cj_api.lio_harness import TurnRequest, cards, handle_turn
from cj_api.lio_harness.data import FactCard, Source
from cj_api.lio_harness.policy_source import entry_fact, with_source
from cj_api.lio_harness.testing import ports
from cj_fact.arrival import load_rules
from test_lio_rich_show_row import SPLIT, row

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

    def test_same_url_cannot_carry_the_review_to_another_issuer_or_fact(self):
        for locale, note in [('zh', '请以官方为准。'), ('en', 'Please check the official source.')]:
            for field in ('publisher', 'summary'):
                for changed in ('zh', 'en'):
                    rules = load_rules()
                    fact = rules['arrival_card']
                    source = fact['sources'][0]
                    labels = source['publisher'] if field == 'publisher' else fact['summary']
                    labels[changed] += ' (revised)'
                    draft = fact['summary'][locale]
                    with self.subTest(locale=locale, field=field, changed=changed), \
                            patch('cj_fact.arrival.load_rules', return_value=rules):
                        reply = answer(locale, draft=draft)
                        self.assertEqual(reply.text, draft + '\n\n' + note)
                        self.assertIsNone(cards.effect(reply.cards))
                        self.assertEqual(reply.sources[0], Source('entry-card:0', source['publisher'][locale], URL))

    def test_the_selected_citation_must_match_the_reviewed_row(self):
        rules = load_rules()
        summary = rules['arrival_card']['summary']['en']
        for title in ('Another issuer', ''):
            fact = entry_fact(summary, (Source('entry-card:0', title, URL),), rules, 'en', DAY)
            self.assertIsNone(fact.page)

    def test_unrelated_rule_changes_and_json_key_order_do_not_invalidate_the_review(self):
        rules = load_rules()
        rules['policies'][0]['summary']['en'] += ' (revised)'
        rules['arrival_card'] = dict(reversed(rules['arrival_card'].items()))
        with patch('cj_fact.arrival.load_rules', return_value=rules):
            self.assertEqual(answer().cards[0].url, URL)

    def test_only_complete_reviewed_wording_can_get_a_card_or_missing_page_note(self):
        rules = load_rules()
        summary = rules['arrival_card']['summary']
        del rules['arrival_card']['sources'][0]['published']
        for locale, original, claims, unrelated in (
                ('zh', '官方服务免费', ('官方服务必须付费', '官方服务并非免费'),
                 ('请问您持有哪国护照？', '我不知道。', '官方填报不收费。', '但必须另外付费。')),
                ('en', 'The official service is free.',
                 ('The official service requires a fee.', 'The official service is not free.'),
                 ('Which passport do you hold?', 'I do not know.', 'There is no official fee.', 'But payment is required.'))):
            reviewed = summary[locale]
            self.assertIn(original, reviewed)
            drafts = [reviewed.replace(original, claim) for claim in claims] + [*unrelated, reviewed + ' ' + unrelated[-1]]
            for draft in drafts:
                with self.subTest(locale=locale, draft=draft), patch.dict('os.environ', CJ_LIO_ANSWER_RICH='on'):
                    reply = answer(locale, draft=draft)
                    self.assertEqual(reply.text, draft)
                    effect = cards.effect(reply.cards)
                    effects = (SPLIT, effect) if effect else (SPLIT,)
                    self.assertNotIn('rich', row('rich2', *effects, text=reply.text))
                    self.assertIsNone(effect)
                    with patch('cj_fact.arrival.load_rules', return_value=rules):
                        missing = answer(locale, draft=draft)
                        self.assertEqual((missing.text, missing.cards), (draft, ()))

    def test_full_entry_reply_with_its_own_check_line_needs_no_second_notice(self):
        for locale, question in [('en', 'How do I fill in the arrival card?'), ('zh', '入境卡怎么填')]:
            with self.subTest(locale=locale):
                text = entry_reply(question, [], locale, DAY).text
                self.assertEqual(len(answer(locale, draft=text).cards), 1)
                rules = load_rules()
                del rules['arrival_card']['sources'][0]['published']
                with patch('cj_fact.arrival.load_rules', return_value=rules):
                    missing = answer(locale, draft=text)
                    self.assertEqual((missing.text, missing.cards), (text, ()))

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


def policy_answer(locale='en', today=DAY, *, shows=True, draft=None):
    """A country's visa-free answer on the entry_policy row; the draft is the code-written answer unless given."""
    text = '我持法国护照，去中国需要签证吗' if locale == 'zh' else 'I have a French passport. Do I need a visa for China?'
    request = TurnRequest('run', 'scope', 'message', text, locale, today)
    if draft is None:
        draft = entry_reply(text, [], locale, today).text
    return handle_turn(request, ports([draft] * 4, shows_cards=shows)).reply


class PolicyAnswerSource(unittest.TestCase):
    """#2838: a policy answer carries the four-field source card of the policy it states, or no card at all."""

    def test_the_card_is_the_cited_policy_s_first_reviewed_source(self):
        rules = load_rules()
        policy = next(row for row in rules['policies'] if row['id'] == 'unilateral-visa-free-2026')
        row_ = policy['sources'][0]
        for locale, mark in (('zh', '：'), ('en', ': ')):
            publisher, _, title = row_['publisher'][locale].partition(mark)
            if len(title) > 80:
                title = title.rsplit(' (', 1)[0]
            with self.subTest(locale=locale):
                reply = policy_answer(locale)
                self.assertFalse(reply.conservative)
                expected = dict(kind='source', url=row_['url'], title=title, publisher=publisher,
                                published_on=row_['published'], observed_at=policy['checked_at'])
                with patch.dict('os.environ', CJ_LIO_ANSWER_RICH='on'):
                    self.assertEqual(row('rich2', cards.effect(reply.cards), text=reply.text)['rich']['show'],
                                     dict(version='cards.1', cards=[expected]))
                old = policy_answer(locale, shows=False)
                self.assertEqual((old.text, old.sources, old.cards), (reply.text, reply.sources, ()))

    def test_any_of_the_four_fields_missing_means_no_card_and_the_same_text(self):
        def drop_published(policy): del policy['sources'][0]['published']
        def future_published(policy): policy['sources'][0]['published'] = '2099-01-01'
        def no_title(policy): policy['sources'][0]['publisher'] = dict(zh='外交部', en='Ministry of Foreign Affairs')
        def no_publisher(policy): policy['sources'][0]['publisher'] = dict(zh='：只有标题', en=': only a title')
        def no_checked(policy): policy['checked_at'] = None
        def future_checked(policy): policy['checked_at'] = '2099-01-01'
        for change in (drop_published, future_published, no_title, no_publisher, no_checked, future_checked):
            for locale in ('zh', 'en'):
                rules = load_rules()
                change(next(row for row in rules['policies'] if row['id'] == 'unilateral-visa-free-2026'))
                with self.subTest(change=change.__name__, locale=locale), patch('cj_fact.arrival.load_rules', return_value=rules):
                    question = '我持法国护照，去中国需要签证吗' if locale == 'zh' else 'I have a French passport. Do I need a visa for China?'
                    draft = entry_reply(question, [], locale, DAY, rules).text
                    reply = policy_answer(locale, draft=draft)
                    self.assertEqual((reply.text, reply.cards), (draft, ()))

    def test_a_rewritten_answer_gets_no_card(self):
        for locale, draft in (('zh', '法国护照可以免签入境，请以官方为准。'), ('en', 'You can enter visa-free. Please check the official source.')):
            with self.subTest(locale=locale):
                self.assertEqual(policy_answer(locale, draft=draft).cards, ())

    def test_past_review_the_answer_cites_only_official_channels_and_has_no_card(self):
        late = date(2027, 6, 1)
        reply = policy_answer(today=late)
        self.assertEqual(reply.cards, ())

    def test_official_only_citations_give_no_card(self):
        rules = load_rules()
        fact = entry_fact('x', (Source('entry-official:0', 'NIA', 'https://www.nia.gov.cn/'),), rules, 'en', DAY)
        self.assertNotIsInstance(fact, type(None))
        self.assertEqual(with_source('x', (fact,), 'en'), ('x', ()))
