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

DAY = date(2026, 12, 26)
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
                                published_on='2025-12-31', observed_at='2026-12-26')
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
        self.assertEqual(answer(today=date(2026, 12, 25)).cards, ())
        self.assertEqual(len(answer(today=date(2027, 1, 24)).cards), 1)
        expired = answer(today=date(2027, 1, 25), draft='Please check the official sources.')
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


def _synthetic_policy_card(base_card, *, publisher=None, published=None, url=None, verified_on=None, review_on=None,
                           hard_deadline=None, title=None, official=None):
    """Clone a real F-1 FactCard with test-only metadata overrides (never persisted to knowledge/)."""
    from dataclasses import replace
    from cj_fact.card import CardSource
    source0 = base_card.sources[0]
    new_source = CardSource(
        source0.url if url is None else url,
        publisher=source0.publisher if publisher is None else publisher,
        published=source0.published if published is None else published,
    )
    overrides = {'sources': (new_source, *base_card.sources[1:])}
    if verified_on is not None:
        overrides['verified_on'] = verified_on
    if review_on is not None:
        overrides['review_on'] = review_on
    if hard_deadline is not None:
        overrides['hard_deadline'] = hard_deadline
    if title is not None:
        overrides['title'] = title
    if official is not None:
        overrides['official'] = official
    return replace(base_card, **overrides)


class NonEntryPolicySource(unittest.TestCase):
    """#2838: payment, departure tax refund, and booking policy cards carry four-field source cards or fall back."""

    @classmethod
    def setUpClass(cls):
        from cj_fact.card_adapters import all_cards
        cls.by_key = {card.key: card for card in all_cards()}
        cls.samples = (
            ('payment', 'payment.mainland-payment-options',
             {'zh': '测试支付发布方', 'en': 'Test Payment Publisher'}, date(2026, 12, 1)),
            ('tax_refund', 'payment.departure_tax_refund.departure-tax-refund',
             {'zh': '测试税务发布方', 'en': 'Test Tax Publisher'}, date(2026, 12, 2)),
            ('passport_booking', 'booking.passport_booking.beijing-badaling-passport',
             {'zh': '测试预约发布方', 'en': 'Test Booking Publisher'}, date(2026, 12, 3)),
            ('attraction_booking', 'attraction.booking.beijing-palace-museum',
             {'zh': '测试场馆发布方', 'en': 'Test Venue Publisher'}, date(2026, 12, 4)),
        )

    def test_source_card_schema_fields_are_unchanged(self):
        from dataclasses import fields
        from cj_api.lio_harness.policy_source import SourceCard
        self.assertEqual(tuple(f.name for f in cards.KINDS['source'].fields),
                         ('title', 'url', 'observed_at', 'publisher', 'published_on'))
        self.assertEqual(tuple(f.name for f in fields(SourceCard)),
                         ('title', 'publisher', 'url', 'published_on', 'observed_at', 'kind'))

    def test_complete_four_fields_emit_cards1_valid_source_card_for_payment_tax_and_booking(self):
        from cj_api.lio_harness.facts import _rendered
        from cj_api.lio_harness.policy_source import PolicyCardFact, visitor_policy_source
        for label, key, publisher, published in self.samples:
            base = self.by_key[key]
            day = base.verified_on
            card = _synthetic_policy_card(base, publisher=publisher, published=published)
            for locale in ('zh', 'en'):
                with self.subTest(label=label, locale=locale):
                    page = visitor_policy_source(card, locale, day)
                    self.assertIsNotNone(page)
                    self.assertEqual(cards.check('source', cards.values_of(page)), ())
                    self.assertEqual(page.title, card.title[locale])
                    self.assertEqual(page.publisher, publisher[locale])
                    self.assertEqual(page.url, card.sources[0].url)
                    self.assertEqual(page.published_on, published.isoformat())
                    self.assertEqual(page.observed_at, card.verified_on.isoformat())
                    fact = _rendered(card, card.domain, locale, day)
                    self.assertIsInstance(fact, PolicyCardFact)
                    self.assertEqual(fact.missing_fields, ())
                    self.assertFalse(fact.overdue)
                    text, shown = with_source(fact.summary, (fact,), locale)
                    self.assertEqual(text, fact.summary)
                    self.assertEqual(shown, (page,))
                    effect = cards.effect(shown)
                    self.assertIsNotNone(effect)
                    expected = dict(kind='source', title=page.title, publisher=page.publisher, url=page.url,
                                    published_on=page.published_on, observed_at=page.observed_at)
                    self.assertEqual(cards.wire(effect), dict(version='cards.1', cards=[expected]))
                    with patch.dict('os.environ', CJ_LIO_ANSWER_RICH='on'):
                        self.assertEqual(row('rich2', effect, text=text)['rich']['show'],
                                         dict(version='cards.1', cards=[expected]))

    def test_missing_or_invalid_any_of_four_fields_withholds_card_and_appends_official_note(self):
        from dataclasses import replace
        from cj_api.lio_harness.policy_source import (
            CHECK_OFFICIAL_NOTE,
            missing_source_fields,
            policy_fact,
            visitor_policy_source,
        )
        from cj_fact.card import CardSource
        base = self.by_key['payment.departure_tax_refund.departure-tax-refund']
        complete = _synthetic_policy_card(
            base,
            publisher={'zh': '测试发布方', 'en': 'Test Publisher'},
            published=date(2026, 12, 1),
        )
        day = complete.verified_on
        from types import SimpleNamespace
        cases = (
            ('missing_publisher', replace(complete, sources=(CardSource(complete.sources[0].url, None, date(2026, 12, 1)),)), ('publisher',)),
            ('blank_publisher', _synthetic_policy_card(complete, publisher={'zh': '   ', 'en': '   '}), ('publisher',)),
            ('long_publisher', _synthetic_policy_card(complete, publisher={'zh': '机' * 61, 'en': 'P' * 61}), ('publisher',)),
            ('missing_published', replace(complete, sources=(CardSource(complete.sources[0].url, {'zh': '测试发布方', 'en': 'Test Publisher'}, None),)), ('published_on',)),
            ('future_published', _synthetic_policy_card(complete, published=date(2099, 1, 1)), ('published_on',)),
            ('invalid_published_str', _synthetic_policy_card(complete, published='2026-02-30'), ('published_on',)),
            ('future_observed', _synthetic_policy_card(complete, verified_on=date(2099, 1, 1), review_on=date(2099, 2, 1), hard_deadline=date(2099, 2, 1)), ('observed_at',)),
            ('http_url', _synthetic_policy_card(complete, url='http://fgk.chinatax.gov.cn/a'), ('url',)),
            ('credential_url', _synthetic_policy_card(complete, url='https://user:pass@fgk.chinatax.gov.cn/a'), ('url',)),
            ('empty_sources', SimpleNamespace(key=complete.key, title=complete.title, conclusion=complete.conclusion,
                                              sources=(), verified_on=day, review_on=complete.review_on),
             ('publisher', 'published_on', 'observed_at', 'url')),
        )
        for name, card, expected_missing in cases:
            for locale in ('zh', 'en'):
                with self.subTest(case=name, locale=locale):
                    self.assertEqual(missing_source_fields(card, locale, day), expected_missing)
                    self.assertIsNone(visitor_policy_source(card, locale, day))
                    fact = policy_fact(card, 'payment', card.conclusion[locale],
                                       (Source(f'{card.key}:source-0', 't', complete.sources[0].url),), locale, day)
                    self.assertIsNone(fact.page)
                    text, shown = with_source(fact.summary, (fact,), locale)
                    self.assertEqual(shown, ())
                    self.assertTrue(text.endswith(CHECK_OFFICIAL_NOTE[locale]))

    def test_blank_or_overlong_title_withholds_card_and_reports_title_gap(self):
        from types import SimpleNamespace
        from cj_api.lio_harness import facts
        from cj_api.lio_harness.policy_source import missing_source_fields, policy_fact, visitor_policy_source
        from cj_fact.card import CardSource
        base = self.by_key['payment.mainland-payment-options']
        blank_stub = SimpleNamespace(
            key=base.key,
            source_id=base.source_id,
            domain=base.domain,
            title={'zh': '  ', 'en': '  '},
            conclusion=base.conclusion,
            sources=(CardSource(base.sources[0].url, {'zh': '测试发布方', 'en': 'Test Publisher'}, date(2026, 12, 1)),),
            verified_on=base.verified_on,
            review_on=base.review_on,
            hard_deadline=base.hard_deadline,
        )
        overlong = _synthetic_policy_card(
            base,
            title={'zh': '题' * 81, 'en': 'T' * 81},
            publisher={'zh': '测试发布方', 'en': 'Test Publisher'},
            published=date(2026, 12, 1),
        )
        for name, card in (('blank', blank_stub), ('overlong', overlong)):
            for locale in ('zh', 'en'):
                with self.subTest(case=name, locale=locale):
                    self.assertIsNone(visitor_policy_source(card, locale, base.verified_on))
                    self.assertEqual(missing_source_fields(card, locale, base.verified_on), ('title',))
                    fact = policy_fact(card, 'payment', card.conclusion[locale],
                                       (Source(f'{card.key}:source-0', 't', base.sources[0].url),),
                                       locale, base.verified_on)
                    self.assertIsNone(fact.page)
                    self.assertEqual(fact.missing_fields, ('title',))
                    gaps = facts.policy_source_field_gaps([card], locale=locale, today=base.verified_on)
                    self.assertEqual(len(gaps), 1)
                    self.assertEqual(gaps[0]['key'], card.key)
                    self.assertEqual(gaps[0]['missing_fields'], ('title',))

    def test_official_note_is_not_duplicated_and_rewritten_answer_gets_nothing(self):
        from cj_api.lio_harness.policy_source import CHECK_OFFICIAL_NOTE, policy_fact
        base = self.by_key['payment.mainland-payment-options']
        for locale, note in CHECK_OFFICIAL_NOTE.items():
            fact = policy_fact(base, 'payment', base.conclusion[locale] + ' ' + note,
                               (Source(f'{base.key}:source-0', 't', base.sources[0].url),), locale, base.verified_on)
            text, shown = with_source(fact.text, (fact,), locale)
            self.assertEqual((text, shown), (fact.text, ()))
            self.assertEqual(with_source('模型改写的回答', (fact,), locale), ('模型改写的回答', ()))
        complete = _synthetic_policy_card(
            base, publisher={'zh': '测试发布方', 'en': 'Test Publisher'}, published=date(2026, 12, 1))
        fact = policy_fact(complete, 'payment', 'rendered',
                           (Source(f'{complete.key}:source-0', 't', 'https://other.example.com/page'),),
                           'zh', complete.verified_on)
        self.assertIsNone(fact.page)
        self.assertEqual(fact.summary, '')

    def test_policy_fact_requires_exact_source_key_url_and_checked_title(self):
        from cj_api.lio_harness.facts import _rendered
        from cj_api.lio_harness.policy_source import policy_fact, visitor_policy_source
        from cj_fact.card_lookup import checked_title

        for key, publisher in (
            ('payment.mainland-payment-options', {'zh': '测试支付发布方', 'en': 'Test Payment Publisher'}),
            ('attraction.booking.beijing-palace-museum', {'zh': '测试场馆发布方', 'en': 'Test Venue Publisher'}),
        ):
            base = self.by_key[key]
            card = _synthetic_policy_card(base, publisher=publisher, published=date(2026, 12, 1))
            self.assertEqual(card.official[0].url, card.sources[0].url)
            for locale in ('zh', 'en'):
                page = visitor_policy_source(card, locale, card.verified_on)
                self.assertIsNotNone(page)
                expected_title = checked_title(page.publisher, page.observed_at, locale)
                bad_cases = (
                    ('official_0_same_url', Source(f'{card.key}:official-0', expected_title, page.url)),
                    ('source_1_same_url', Source(f'{card.key}:source-1', expected_title, page.url)),
                    ('other_key_same_url', Source('other.card:source-0', expected_title, page.url)),
                    ('wrong_publisher_title', Source(f'{card.key}:source-0', 'COMPLETELY DIFFERENT ISSUER', page.url)),
                    ('missing_checked_suffix', Source(f'{card.key}:source-0', page.publisher, page.url)),
                    ('wrong_url', Source(f'{card.key}:source-0', expected_title, 'https://other.example.com/')),
                )
                for case_name, bad_source in bad_cases:
                    with self.subTest(key=key, locale=locale, case=case_name):
                        fact = policy_fact(card, card.domain, 'rendered', (bad_source,),
                                           locale, card.verified_on)
                        self.assertIsNone(fact.page)
                        self.assertEqual(fact.summary, '')
                        self.assertEqual(with_source(card.conclusion[locale], (fact,), locale),
                                         (card.conclusion[locale], ()))
                        self.assertEqual(with_source(fact.text, (fact,), locale)[1], ())

                with self.subTest(key=key, locale=locale, case='exact_source_0_matches'):
                    good_source = Source(f'{card.key}:source-0', expected_title, page.url)
                    fact = policy_fact(card, card.domain, card.conclusion[locale], (good_source,),
                                       locale, card.verified_on)
                    self.assertEqual(fact.page, page)
                    self.assertEqual(fact.summary, card.conclusion[locale])

                with self.subTest(key=key, locale=locale, case='expired_same_url_withholds_card_and_summary'):
                    exp_fact = _rendered(card, card.domain, locale, card.hard_deadline)
                    self.assertTrue(exp_fact.overdue)
                    self.assertTrue(all(s.key.startswith(f'{card.key}:official-') for s in exp_fact.sources))
                    self.assertIsNone(exp_fact.page)
                    self.assertEqual(exp_fact.summary, '')
                    self.assertEqual(with_source(exp_fact.text, (exp_fact,), locale), (exp_fact.text, ()))
                    self.assertEqual(with_source(card.conclusion[locale], (exp_fact,), locale),
                                     (card.conclusion[locale], ()))

    def test_day_rejects_non_date_today_without_type_error(self):
        from datetime import datetime
        from cj_api.lio_harness.policy_source import _day, missing_source_fields, visitor_policy_source
        base = self.by_key['payment.mainland-payment-options']
        card = _synthetic_policy_card(
            base, publisher={'zh': '测试支付发布方', 'en': 'Test Payment Publisher'}, published=date(2026, 12, 1))
        for bad_today in (datetime(2026, 12, 22, 12, 0), None, '2026-12-22'):
            with self.subTest(today=bad_today):
                self.assertIsNone(_day('2026-12-01', bad_today))
                self.assertIsNone(visitor_policy_source(card, 'en', bad_today))
                self.assertEqual(missing_source_fields(card, 'en', bad_today), ('published_on', 'observed_at'))

    def test_overdue_reminder_triggers_at_review_due_and_not_before(self):
        from datetime import timedelta
        from cj_api.lio_harness.facts import _rendered
        from cj_api.lio_harness.policy_source import REVIEW_OVERDUE_NOTE, is_review_overdue
        from cj_fact.card import CardSource
        base = self.by_key['attraction.booking.beijing-palace-museum']
        card = _synthetic_policy_card(
            base,
            publisher={'zh': '测试场馆发布方', 'en': 'Test Venue Publisher'},
            published=date(2026, 12, 1),
        )
        before = card.review_on - timedelta(days=1)
        due = card.review_on
        hard = card.hard_deadline
        self.assertFalse(is_review_overdue(card.review_on, before))
        self.assertTrue(is_review_overdue(card.review_on.isoformat(), due))
        self.assertFalse(is_review_overdue(None, due))
        self.assertFalse(is_review_overdue('not-a-date', due))
        for locale in ('zh', 'en'):
            with self.subTest(locale=locale, state='before_review'):
                fact = _rendered(card, card.domain, locale, before)
                self.assertFalse(fact.overdue)
                self.assertIsNotNone(fact.page)
                text, shown = with_source(fact.summary, (fact,), locale)
                self.assertEqual(text, fact.summary)
                self.assertEqual(shown, (fact.page,))
                self.assertNotIn(REVIEW_OVERDUE_NOTE[locale], text)
            with self.subTest(locale=locale, state='review_due'):
                fact = _rendered(card, card.domain, locale, due)
                self.assertTrue(fact.overdue)
                self.assertIsNotNone(fact.page)
                text, shown = with_source(fact.summary, (fact,), locale)
                self.assertEqual(shown, (fact.page,))
                self.assertTrue(text.endswith(REVIEW_OVERDUE_NOTE[locale]))
                self.assertEqual(cards.check('source', cards.values_of(shown[0])), ())
            with self.subTest(locale=locale, state='expired_different_official'):
                different = _synthetic_policy_card(
                    card, official=(CardSource('https://www.dpm.org.cn/Visit.html', {'zh': '故宫', 'en': 'PM'}),))
                fact = _rendered(different, different.domain, locale, hard)
                self.assertTrue(fact.overdue)
                self.assertIsNone(fact.page)
                text, shown = with_source(fact.text, (fact,), locale)
                self.assertEqual(shown, ())
                self.assertEqual(text, fact.text)
            with self.subTest(locale=locale, state='missing_fields_and_overdue'):
                fact = _rendered(base, base.domain, locale, due)
                self.assertTrue(fact.overdue)
                self.assertIsNone(fact.page)
                text, shown = with_source(fact.summary, (fact,), locale)
                self.assertEqual(shown, ())
                self.assertTrue(text.endswith(REVIEW_OVERDUE_NOTE[locale]))

    def test_non_entry_policy_source_notes_support_7_locales(self):
        from cj_api.lio_harness import facts
        from cj_api.lio_harness.policy_source import (
            CHECK_OFFICIAL_NOTE,
            CHECK_OFFICIAL_NOTE_I18N,
            REVIEW_OVERDUE_NOTE,
            REVIEW_OVERDUE_NOTE_I18N,
            visitor_policy_source,
        )
        base = self.by_key['payment.departure_tax_refund.departure-tax-refund']
        complete = _synthetic_policy_card(
            base, publisher={'zh': '测试税务发布方', 'en': 'Test Tax Publisher'}, published=date(2026, 12, 1))
        grace_base = self.by_key['attraction.booking.beijing-palace-museum']
        grace_complete = _synthetic_policy_card(
            grace_base, publisher={'zh': '测试场馆发布方', 'en': 'Test Venue Publisher'}, published=date(2026, 12, 1))
        self.assertLess(grace_complete.review_on, grace_complete.hard_deadline)
        self.assertEqual(complete.review_on, complete.hard_deadline)
        from cj_api.i18n_locales import SUPPORTED_LOCALES, SWITCH_7LANG, SWITCH_ENABLED_LOCALES
        all_env = {SWITCH_7LANG: 'on', SWITCH_ENABLED_LOCALES: ','.join(SUPPORTED_LOCALES)}
        with patch.dict('os.environ', all_env, clear=True):
            for locale in ('fr', 'ja', 'ru', 'es', 'ko'):
                with self.subTest(locale=locale, enabled=True):
                    fact_locale = facts._fact_locale(TurnRequest('r', 's', 'm', 'tax refund', locale, base.verified_on))
                    self.assertEqual(fact_locale, 'en')
                    missing_fact = facts._rendered(base, base.domain, fact_locale, base.verified_on)
                    text, shown = with_source(missing_fact.summary, (missing_fact,), locale)
                    self.assertEqual(shown, ())
                    self.assertTrue(text.endswith(CHECK_OFFICIAL_NOTE_I18N[locale]))

                    direct_page = visitor_policy_source(complete, locale, complete.verified_on)
                    self.assertIsNotNone(direct_page)
                    self.assertEqual(direct_page.publisher, 'Test Tax Publisher')

                    # REVIEW_DUE (review_on < hard_deadline) keeps the card and appends the native overdue note.
                    overdue_fact = facts._rendered(grace_complete, grace_complete.domain, fact_locale, grace_complete.review_on)
                    text, shown = with_source(overdue_fact.summary, (overdue_fact,), locale)
                    self.assertEqual(len(shown), 1)
                    self.assertEqual(shown[0].publisher, 'Test Venue Publisher')
                    self.assertTrue(text.endswith(REVIEW_OVERDUE_NOTE_I18N[locale]))

                    # EXPIRED card text is rendered in English; appending the native note is an intentional bilingual
                    # annotation, and _has_overdue_notice does not duplicate a native note already present.
                    from cj_api.lio_harness.policy_source import PolicyCardFact
                    expired_fact = facts._rendered(complete, complete.domain, fact_locale, complete.hard_deadline)
                    self.assertIsNone(expired_fact.page)
                    self.assertEqual(expired_fact.summary, '')
                    exp_text, exp_shown = with_source(expired_fact.text, (expired_fact,), locale)
                    self.assertEqual(exp_shown, ())
                    self.assertIn('past its review deadline', exp_text)
                    self.assertTrue(exp_text.endswith(REVIEW_OVERDUE_NOTE_I18N[locale]))
                    self.assertEqual(exp_text.count(REVIEW_OVERDUE_NOTE_I18N[locale]), 1)
                    annotated = PolicyCardFact(
                        expired_fact.key, expired_fact.kind, exp_text, expired_fact.sources,
                        summary='', page=None, review_due=expired_fact.review_due, overdue=True,
                        missing_fields=expired_fact.missing_fields,
                    )
                    self.assertEqual(with_source(exp_text, (annotated,), locale), (exp_text, ()))

            # Same-language deduplication for non-exact canonical tags (zh-Hans, en-US) when 7lang=on.
            for locale, fact_locale in (('zh-Hans', 'zh'), ('en-US', 'en')):
                with self.subTest(locale=locale, enabled=True, state='dedup'):
                    expired_fact = facts._rendered(complete, complete.domain, fact_locale, complete.hard_deadline)
                    self.assertEqual(with_source(expired_fact.text, (expired_fact,), locale), (expired_fact.text, ()))
                    missing_due = facts._rendered(grace_base, grace_base.domain, fact_locale, grace_base.review_on)
                    due_text, due_shown = with_source(missing_due.text, (missing_due,), locale)
                    self.assertEqual(due_shown, ())
                    self.assertTrue(due_text.endswith(REVIEW_OVERDUE_NOTE[fact_locale]))
                    annotated_due = PolicyCardFact(
                        missing_due.key, missing_due.kind, due_text, missing_due.sources,
                        summary='', page=None, review_due=missing_due.review_due, overdue=True,
                        missing_fields=missing_due.missing_fields,
                    )
                    self.assertEqual(with_source(due_text, (annotated_due,), locale), (due_text, ()))
                    # Official notice dedup on REVIEW_DUE text (already contains official source decides / 以官方为准).
                    non_overdue_missing = facts._rendered(grace_base, grace_base.domain, fact_locale, grace_base.verified_on)
                    review_official_text = missing_due.text
                    official_fact = PolicyCardFact(
                        grace_base.key, grace_base.domain, review_official_text, non_overdue_missing.sources,
                        summary='', page=None, review_due=None, overdue=False, missing_fields=('publisher',),
                    )
                    self.assertEqual(with_source(review_official_text, (official_fact,), locale),
                                     (review_official_text, ()))
                    self.assertNotIn(CHECK_OFFICIAL_NOTE[fact_locale], review_official_text)
                    self.assertNotIn(REVIEW_OVERDUE_NOTE[fact_locale], expired_fact.text)

        with patch.dict('os.environ', {}, clear=True):
            fact_locale = facts._fact_locale(TurnRequest('r', 's', 'm', 'tax refund', 'ja', base.verified_on))
            missing_fact = facts._rendered(base, base.domain, fact_locale, base.verified_on)
            text, _ = with_source(missing_fact.summary, (missing_fact,), 'ja')
            self.assertTrue(text.endswith(CHECK_OFFICIAL_NOTE['en']))
            overdue_fact = facts._rendered(grace_complete, grace_complete.domain, fact_locale, grace_complete.review_on)
            text, _ = with_source(overdue_fact.summary, (overdue_fact,), 'ja')
            self.assertTrue(text.endswith(REVIEW_OVERDUE_NOTE['en']))
            # 7lang=off maps 'fr' to 'en' just like pick_localized(); EXPIRED text must not duplicate the English note.
            expired_fr = facts._rendered(complete, complete.domain, 'en', complete.hard_deadline)
            self.assertEqual(with_source(expired_fr.text, (expired_fr,), 'fr'), (expired_fr.text, ()))
            self.assertNotIn(REVIEW_OVERDUE_NOTE['en'], expired_fr.text)

    def test_real_catalogue_integrates_with_facts_and_reports_field_gaps(self):
        from cj_api.lio_harness import TurnState, facts, router
        from cj_api.lio_harness.gate import safety_gate
        from cj_api.lio_harness.policy_source import PolicyCardFact
        tax_req = TurnRequest('r', 's', 'm', '离境退税怎么办理', 'zh', DAY)
        tax_route = router.route_intent(tax_req, TurnState(), safety_gate(tax_req, TurnState()))
        tax_cards, _ = facts.collect_cards_and_dropped(tax_req, TurnState(), tax_route)
        self.assertTrue(tax_cards)
        self.assertIsInstance(tax_cards[0], PolicyCardFact)
        self.assertIsNone(tax_cards[0].page)
        self.assertIn('publisher', tax_cards[0].missing_fields)
        self.assertIn('published_on', tax_cards[0].missing_fields)

        gaps = {row['key']: row for row in facts.policy_source_field_gaps(today=DAY)}
        self.assertIn('payment.mainland-payment-options', gaps)
        self.assertIn('payment.departure_tax_refund.departure-tax-refund', gaps)
        self.assertIn('booking.passport_booking.beijing-badaling-passport', gaps)
        self.assertIn('attraction.booking.beijing-palace-museum', gaps)
        self.assertEqual(gaps['attraction.booking.xian-beilin-museum']['missing_fields'],
                         ('publisher', 'published_on', 'url'))

        complete = _synthetic_policy_card(
            self.by_key['payment.mainland-payment-options'],
            publisher={'zh': '测试发布方', 'en': 'Test Publisher'},
            published=date(2026, 12, 1),
        )
        self.assertEqual(facts.policy_source_field_gaps([complete], today=complete.verified_on), ())

    def test_handle_turn_attaches_source_card_for_reviewed_tax_refund_policy(self):
        import cj_fact.card_adapters
        from cj_fact.card_adapters import all_cards
        base_cards = all_cards()
        tax_card = _synthetic_policy_card(
            self.by_key['payment.departure_tax_refund.departure-tax-refund'],
            publisher={'zh': '测试税务发布方', 'en': 'Test Tax Publisher'},
            published=date(2026, 12, 1),
        )
        patched = [tax_card if item.key == tax_card.key else item for item in base_cards]
        request = TurnRequest('run', 'scope', 'msg', '离境退税怎么办理', 'zh', DAY)
        with patch.object(cj_fact.card_adapters, 'all_cards', return_value=patched):
            reply = handle_turn(request, ports([tax_card.conclusion['zh']] * 4, shows_cards=True)).reply
        self.assertEqual(len(reply.cards), 1)
        effect = cards.effect(reply.cards)
        expected = dict(kind='source', title=tax_card.title['zh'], publisher='测试税务发布方',
                        url=tax_card.sources[0].url, published_on='2026-12-01',
                        observed_at=tax_card.verified_on.isoformat())
        with patch.dict('os.environ', CJ_LIO_ANSWER_RICH='on'):
            self.assertEqual(row('rich2', effect, text=reply.text)['rich']['show'],
                             dict(version='cards.1', cards=[expected]))
