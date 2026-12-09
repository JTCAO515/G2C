"""W2-4 (#1731): entry answers come from the App's arrival rules; nationality only from the traveler."""
from datetime import date
import logging
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from cj_api.lio_entry_rules import entry_question, entry_reply, entry_rules_enabled, entry_turn, stated_nationality
from cj_fact.arrival import load_rules, review_due
from cj_fact.policy import FactFailure

RULES = load_rules()
TODAY = date.fromisoformat(RULES['checked_at'])


class Detection(unittest.TestCase):
    def test_entry_questions_and_plan_requests(self):
        for text, kind in (('我需要签证吗？', 'visa'), ('美国人入境中国要办签证吗', 'visa'), ('过境北京能免签吗', 'visa'),
                           ('Do I need a visa for China?', 'visa'), ('I have a layover in Shanghai', None), ('I have a layover in Shanghai, do I need a visa?', 'visa'),
                           ('入境卡怎么填？', 'card'), ('How do I fill in the arrival card?', 'card'),
                           # #2581 Part 2 (stop 6 approved, reminders 318): a stay length with a straight visa question is one.
                           ('去北京玩3天需要签证吗', 'visa'), ('Plan 3 days in Beijing, do I need a visa?', None),
                           ('故宫门票多少钱', None), ('Where can I buy a SIM card?', None),
                           # Review of #1856: card payments, public transport and post-arrival travel are not entry questions.
                           ('Can I pay with Visa?', None), ('Do you accept Visa or Mastercard?', None),
                           ('Public transit in Beijing?', None), ('After entering China how do I get to the city?', None),
                           ('北京地铁换乘', None), ('入境需要什么', 'visa'), ('转机需要签证吗', 'visa'),
                           ('I have a layover in Shanghai, can I leave the airport?', 'visa'),
                           ('Do I need a visa to enter China?', 'visa'), ('Can I get a visa on arrival?', 'visa')):
            with self.subTest(text=text):
                self.assertEqual(entry_question(text), kind)

    def test_nationality_only_from_an_explicit_statement(self):
        for text, expected in (('我是美国人', ('rules', 'US')), ('持英国护照', ('rules', 'GB')), ('我拿的是日本护照', ('rules', 'JP')),
                               ('我来自澳大利亚的悉尼', ('rules', 'AU')), ('我们是韩国人', ('rules', 'KR')),
                               ('I am American', ('rules', 'US')), ('I hold a U.S. passport', ('rules', 'US')),
                               ('We are Australians', ('rules', 'AU')), ('we are from New Zealand', ('rules', 'NZ')),
                               ('My passport is Japanese', ('rules', 'JP')), ('German citizen', ('rules', 'DE')),
                               ("I'm from India", ('other', 'India')), ('我是印度人', ('other', '印度')),
                               ("I'm from Mexico", ('rules', 'MX')), ('我是巴西人', ('rules', 'BR')),
                               ('Japanese food is great', None), ('Do you have an English menu?', None), ('I am Tom', None),
                               ('I am from Pudong Airport', None), ('我是本地人', None), ('我不是美国人', None),
                               ("I'm not Canadian", None), ('我是美国人，朋友是英国人', ('rules', 'US')),
                               # Review of #1856: someone else's passport never stands in for the traveler's.
                               ('我是印度人，我朋友持英国护照', ('other', '印度')), ('my wife has a British passport', None),
                               ('He is British', None), ('I am German and my husband is French', ('rules', 'DE')),
                               ('I have a US passport, my wife is Canadian', ('rules', 'US')),
                               # Review of #1856: no fragment of an unrelated phrase becomes a country.
                               ('我持有效护照', None), ('我是美籍华人', ('rules', 'US')), ('我持美国和英国双重国籍', None)):
            with self.subTest(text=text):
                self.assertEqual(stated_nationality([text], RULES), expected)

    def test_denied_or_unclear_passport_asks_for_issuer(self):
        for locale, question, prior in (
            ('en', "I don't have a Japanese passport. Do I need a visa?", []),
            ('zh', '我没有美国护照，需要签证吗？', []),
            ('zh', '美国护照我没有，需要签证吗？', ['我是美国人']),
            ('zh', '我没美国护照，需要签证吗？', ['我是美国人']),
            ('zh', '美国护照我没拿，需要签证吗？', []),
            ('en', "A Japanese passport isn't mine. Do I need a visa?", ['I am Japanese.']),
            ('en', "A Japanese passport I don't have. Do I need a visa?", []),
            ('en', 'I don’t hold a Japanese passport. Do I need a visa?', ['I have a Japanese passport.']),
            ('zh', '我不持有美国护照，需要签证吗？', ['我持美国护照']),
            ('en', "I'm not Canadian. Do I need a visa?", ['I am Canadian.']),
            ('en', "My passport isn't Japanese. Do I need a visa?", ['I am Japanese.']),
            ('en', 'I have both a US and a Japanese passport. Do I need a visa?', []),
            ('zh', '我有日本和美国护照，需要签证吗？', []),
            ('zh', '我有美国及日本护照，需要签证吗？', []),
            ('zh', '我有美国与日本普通护照，需要签证吗？', []),
            ('en', 'I have a US / Japanese passport. Do I need a visa?', []),
            ('en', 'I have US/Japanese passports. Do I need a visa?', []),
            ('zh', '我不是美国人，需要签证吗？', ['我是美国人']),
            ('en', 'I have a US passport and I have a Japanese passport. Do I need a visa?', []),
            ('zh', '我持美国护照，也持日本护照，需要签证吗？', []),
        ):
            with self.subTest(question=question):
                reply = entry_turn(question, prior, locale, TODAY, RULES)
                self.assertIn('你持哪国护照' if locale == 'zh' else 'Which country issued your passport', reply.text)
                self.assertEqual(reply.citations, ())

    def test_correction_uses_the_passport_actually_held(self):
        for locale, previous, question, expected in (
            ('en', 'I am Japanese.', "I don't have a Japanese passport but I have a Canadian passport. Do I need a visa?", 'Canada'),
            ('zh', '我持美国护照', '我没有美国护照，我持的是加拿大护照，需要签证吗？', '加拿大'),
            ('zh', '我持美国护照', '美国护照我没有，但我有日本护照，需要签证吗？', '日本'),
            ('zh', '', '我的美国护照没有过期，需要签证吗？', '美国'),
            ('zh', '', '我没签证但有美国护照，需要签证吗？', '美国'),
            ('zh', '', '我有美国签证及日本护照，需要签证吗？', '日本'),
            ('en', '', "My Japanese passport isn't expired. Do I need a visa?", 'Japan'),
            ('en', '', 'I have a US visa and a Japanese passport. Do I need a visa?', 'Japan'),
            ('en', '', 'I like French and Japanese food. I hold a Canadian passport. Do I need a visa?', 'Canada'),
        ):
            with self.subTest(question=question):
                reply = entry_turn(question, [previous], locale, TODAY, RULES)
                self.assertIn(expected, reply.text)
                self.assertTrue(reply.citations)

    def test_the_latest_statement_wins(self):
        self.assertEqual(stated_nationality(['我是美国人', '更正一下，我持加拿大护照'], RULES), ('rules', 'CA'))

    def test_negated_ownership_and_its_scope(self):
        for locale, declaration, histories in (
            ('zh', '美国护照我没有了', ('', '我持美国护照')),
            ('zh', '美国护照不是我的', ('', '我是美国人')),
            ('zh', '美国护照我并没有', ('', '我是美国人')),
            ('zh', '美国护照我根本就没有啊', ('我持美国护照',)),
            ('zh', '我没办过美国护照', ('我持美国护照',)),
            ('zh', '美国护照不在我名下', ('我持美国护照',)),
            ('zh', '美国和日本护照我现在都不持有了', ('我持美国护照', '我持日本护照')),
            ('zh', '我既没有美国也没有日本护照', ('我持美国护照', '我持日本护照')),
            ('en', 'I have neither a US nor a Japanese passport', ('', 'I hold a US passport.', 'I hold a Japanese passport.')),
            ('en', 'I hold neither a U.S. passport nor a Japanese passport', ('I hold a US passport.', 'I hold a Japanese passport.')),
            ('en', 'I have neither an american nor a japanese passport', ('I hold a US passport.', 'I hold a Japanese passport.')),
            ('en', 'I have neither a US passport nor a Japanese one', ('I hold a US passport.', 'I hold a Japanese passport.')),
            ('en', 'I have neither a passport from the US nor one from Japan', ('I hold a US passport.', 'I hold a Japanese passport.')),
            ('en', 'The Japanese passport is no longer mine', ('I have a Japanese passport.',)),
            ('en', "The Japanese passport doesn't belong to me", ('I have a Japanese passport.',)),
        ):
            question = '需要签证吗？' if locale == 'zh' else 'Do I need a visa?'
            for history in histories:
                for follow_up in (False, True):
                    with self.subTest(declaration=declaration, history=history, follow_up=follow_up):
                        prior = [history] if history else []
                        if follow_up:
                            prior.append(declaration)
                        current = question if follow_up else declaration + ('，' if locale == 'zh' else '. ') + question
                        answer = entry_turn(current, prior, locale, TODAY, RULES)
                        self.assertEqual(answer.citations, ())
                        self.assertIn('你持哪国护照' if locale == 'zh' else 'Which country issued your passport', answer.text)

    def test_a_separate_held_passport_survives_the_denial(self):
        for locale, declaration, prior in (
            ('zh', '美国护照我没有了，但我持加拿大护照', []),
            ('zh', '美国和日本护照都不是我的', ['我持加拿大护照']),
            ('zh', '我的加拿大护照现在还没有过期', []),
            ('zh', '我没有签证只有加拿大护照', []),
            ('en', 'I have neither a US nor a Japanese passport but I hold a Canadian passport', []),
            ('en', 'I have neither a US nor a Japanese passport and I hold a Canadian passport', []),
            ('en', 'I do not have a U.S. passport or a Japanese passport but hold a Canadian passport', []),
            ('en', 'I have neither a US nor a Japanese passport', ['I hold a Canadian passport.']),
            ('en', 'I have neither a visa nor a ticket and hold a Canadian passport', []),
            ('en', 'I have neither a Canadian visa nor a Japanese passport', ['I hold a Canadian passport.']),
            ('zh', '我既没有加拿大签证也没有日本护照', ['我持加拿大护照']),
            ('en', 'I have no Japanese passport but do hold a Canadian one', ['I hold a US passport.']),
        ):
            with self.subTest(declaration=declaration):
                question = '需要签证吗？' if locale == 'zh' else 'Do I need a visa?'
                answer = entry_turn(declaration + ('，' if locale == 'zh' else '. ') + question, prior, locale, TODAY, RULES)
                expected = entry_reply(question, ['我是加拿大人'], locale, TODAY, RULES)
                self.assertEqual(answer, expected)


class Answers(unittest.TestCase):
    def test_every_listed_country_quotes_its_active_policies_and_sources(self):
        # Acceptance: entry answers agree with the rules file word for word.
        policies = {row['id']: row for row in RULES['policies']}
        for country in RULES['countries']:
            for locale in ('zh', 'en'):
                with self.subTest(country=country['code'], locale=locale):
                    statement = '我是' + country['name']['zh'] + '人' if locale == 'zh' else 'I have a ' + country['name']['en'] + ' passport'
                    reply = entry_reply('我需要签证吗？' if locale == 'zh' else 'Do I need a visa?', [statement], locale, TODAY, RULES)
                    urls = {url for _, _, url in reply.citations}
                    for key in country['policies']:
                        policy = policies[key]
                        self.assertIn(policy['summary'][locale], reply.text)
                        self.assertIn(policy['not_covered'][locale], reply.text)
                        self.assertTrue({row['url'] for row in policy['sources']} <= urls)
                    self.assertIn(country['checked_at'], reply.text)
                    if country['otherwise'] == 'check_official':
                        self.assertTrue({row['url'] for row in RULES['official_fallback']} <= urls)

    def test_without_a_stated_nationality_lio_asks_once(self):
        for locale, phrase in (('zh', '你持哪国护照？'), ('en', 'Which country issued your passport?')):
            reply = entry_reply('我需要签证吗？' if locale == 'zh' else 'Do I need a visa?', ['我想去成都'], locale, TODAY, RULES)
            self.assertTrue(reply.text.endswith(phrase))
            self.assertEqual(reply.citations, ())

    def test_transit_questions_put_the_transit_policy_first(self):
        reply = entry_reply('过境上海可以免签吗？', ['我是德国人'], 'zh', TODAY, RULES)
        transit = next(row for row in RULES['policies'] if row['kind'] == 'transit')
        visa_free = next(row for row in RULES['policies'] if row['id'] == 'unilateral-visa-free-2026')
        self.assertLess(reply.text.index(transit['summary']['zh']), reply.text.index(visa_free['summary']['zh']))

    def test_expired_policies_are_left_out(self):
        expired = dict(RULES, checked_at='2029-01-02',
                       countries=[dict(row, checked_at='2029-01-02') for row in RULES['countries']])
        reply = entry_reply('Do I need a visa?', ['I am German'], 'en', date(2029, 1, 3), expired)
        self.assertNotIn(next(row for row in RULES['policies'] if row['id'] == 'unilateral-visa-free-2026')['summary']['en'],
                         reply.text)
        self.assertIn(next(row for row in RULES['policies'] if row['kind'] == 'transit')['summary']['en'], reply.text)

    def test_after_the_review_date_lio_draws_no_conclusion(self):
        due = review_due(RULES)
        for kind_question in ('我需要签证吗？', '入境卡怎么填？'):
            reply = entry_reply(kind_question, ['我是美国人'], 'zh', due, RULES)
            self.assertIn('先不下结论', reply.text)
            for policy in RULES['policies']:
                self.assertNotIn(policy['summary']['zh'], reply.text)
            self.assertEqual({url for _, _, url in reply.citations}, {row['url'] for row in RULES['official_fallback']})

    def test_unlisted_nationality_points_to_official_sources(self):
        reply = entry_reply('Do I need a visa?', ["I'm from India"], 'en', TODAY, RULES)
        self.assertIn('India', reply.text)
        self.assertIn('does not cover your passport', reply.text)
        self.assertIn('embassy or consulate', reply.text)
        self.assertIn('12367', reply.text)
        for word in ('transit', '240', 'third country'):
            self.assertNotIn(word, reply.text)
        self.assertEqual({url for _, _, url in reply.citations}, {row['url'] for row in RULES['official_fallback']})

    def test_arrival_card_needs_no_nationality(self):
        reply = entry_reply('入境卡怎么填？', [], 'zh', TODAY, RULES)
        self.assertTrue(reply.text.startswith(RULES['arrival_card']['summary']['zh']))
        self.assertEqual({url for _, _, url in reply.citations}, {row['url'] for row in RULES['arrival_card']['sources']})

    def test_switch_is_off_by_default_and_accepts_only_zero_or_one(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop('CJ_LIO_ENTRY_RULES', None)
            self.assertFalse(entry_rules_enabled())
        with patch.dict(os.environ, {'CJ_LIO_ENTRY_RULES': '1'}):
            self.assertTrue(entry_rules_enabled())
        with patch.dict(os.environ, {'CJ_LIO_ENTRY_RULES': 'yes'}), self.assertRaises(ValueError):
            entry_rules_enabled()


class FullTables(unittest.TestCase):
    """P0-3: every unilateral visa-free and 240-hour transit country is listed; nothing else is guessed."""

    def test_the_table_holds_both_official_lists(self):
        countries = {row['code']: row for row in RULES['countries']}
        visa_free = {code for code, row in countries.items() if any('visa-free' in key for key in row['policies'])}
        transit = {code for code, row in countries.items() if 'transit-240h' in row['policies']}
        self.assertEqual((len(countries), len(visa_free), len(transit)), (65, 50, 57))
        self.assertEqual(visa_free - transit, {'AD', 'BH', 'KW', 'LI', 'OM', 'PE', 'SA', 'UY'})
        # Only an official unilateral notice (and the long-standing US row) says "otherwise get a visa".
        self.assertEqual({code for code, row in countries.items() if row['otherwise'] == 'visa_required'},
                         visa_free | {'US'})

    def test_every_country_is_recognised_in_both_languages(self):
        for country in RULES['countries']:
            with self.subTest(code=country['code']):
                zh = '我持' + country['name']['zh'] + '普通护照'
                en = 'I have a ' + country['name']['en'] + ' passport'
                self.assertEqual(stated_nationality([zh], RULES), ('rules', country['code']))
                self.assertEqual(stated_nationality([en], RULES), ('rules', country['code']))

    def test_malta_is_not_read_as_another_person(self):
        self.assertEqual(stated_nationality(['我是马耳他人'], RULES), ('rules', 'MT'))
        self.assertIsNone(stated_nationality(['他是马耳他人'], RULES))

    def test_chile_and_japan_tourists_get_the_30_day_unilateral_answer(self):
        visa_free = next(row for row in RULES['policies'] if row['id'] == 'unilateral-visa-free-2026')
        for question, locale, name in (
                ('我持智利普通护照，来中国旅游 12 天，要签证吗？', 'zh', '智利'),
                ('I have an ordinary Chilean passport and will visit China for 12 days. Do I need a visa?', 'en', 'Chile'),
                ("The only place in China I've been is Hong Kong. I'll use an ordinary Chilean passport for a 12-day "
                 "holiday on the mainland. Do I need a visa if I'm just taking my own photos?", 'en', 'Chile'),
                ('我持日本普通护照，来中国旅游 12 天，要签证吗？', 'zh', '日本'),
                ('I hold a Japanese passport. Do I need a visa for a 12 days holiday?', 'en', 'Japan')):
            with self.subTest(question=question):
                self.assertEqual(entry_question(question), 'visa')
                reply = entry_turn(question, [], locale, TODAY, RULES)
                self.assertIn(name, reply.text)
                self.assertTrue(reply.text.index(visa_free['summary'][locale]) < reply.text.index(
                    next(row for row in RULES['policies'] if row['kind'] == 'transit')['summary'][locale]))
                self.assertIn('30', visa_free['summary'][locale])
                self.assertTrue({row['url'] for row in visa_free['sources']} <= {url for _, _, url in reply.citations})

    def test_brunei_visa_free_has_no_end_date(self):
        # NIA FAQ, 2026-12-01: 50 countries incl. Brunei; no end date for Brunei, the other 49 to 2028-12-31.
        brunei = next(row for row in RULES['policies'] if row['id'] == 'brunei-visa-free')
        self.assertEqual((brunei['kind'], brunei['max_stay_days'], brunei['valid_until']), ('visa_free', 30, None))
        country = next(row for row in RULES['countries'] if row['code'] == 'BN')
        self.assertEqual((country['policies'], country['otherwise']), (['brunei-visa-free', 'transit-240h'], 'visa_required'))
        for question, locale, name in (
                ('我持文莱普通护照，来中国旅游 12 天，要签证吗？', 'zh', '文莱'),
                ('I have a Brunei passport. Do I need a visa to visit China?', 'en', 'Brunei')):
            with self.subTest(question=question):
                reply = entry_reply(question, [], locale, TODAY, RULES)
                self.assertIn(name, reply.text)
                self.assertIn(brunei['summary'][locale], reply.text)
                # No end date is the current official wording, not a promise.
                self.assertIn('以官方为准' if locale == 'zh' else 'check the official sources', reply.text)
                self.assertIn(brunei['sources'][0]['url'], {url for _, _, url in reply.citations})

    def test_an_unlisted_passport_gets_no_transit_inference(self):
        transit = next(row for row in RULES['policies'] if row['kind'] == 'transit')
        for question, locale, phrase in (
                ('我持印度普通护照，来中国旅游 12 天，要签证吗？', 'zh', '我手头的名单没有覆盖这个国家'),
                ('I hold a Colombian passport. Do I need a visa for a holiday?', 'en', 'does not cover your passport')):
            with self.subTest(question=question):
                reply = entry_turn(question, [], locale, TODAY, RULES)
                self.assertIn(phrase, reply.text)
                self.assertIn('12367', reply.text)
                self.assertIn('使领馆' if locale == 'zh' else 'embassy or consulate', reply.text)
                for word in ('过境', '240', 'transit', 'third country', transit['summary'][locale]):
                    self.assertNotIn(word, reply.text)
                self.assertEqual({url for _, _, url in reply.citations},
                                 {row['url'] for row in RULES['official_fallback']})

    def test_a_transit_only_passport_is_not_told_whether_a_visit_needs_a_visa(self):
        for question, locale, phrase, forbidden in (
                ('我持墨西哥普通护照来旅游，要签证吗？', 'zh', '不能用来判断单纯来华旅游要不要签证', '需要在出发前办好签证'),
                ("I've got a valid UAE ordinary passport. Do I need to sort out a visa?", 'en',
                 'does not tell whether a visit to China alone needs a visa', 'get a visa before you travel.\n\n(')):
            with self.subTest(question=question):
                reply = entry_turn(question, [], locale, TODAY, RULES)
                self.assertIn(phrase, reply.text)
                self.assertIn('12367', reply.text)
                self.assertNotIn(forbidden, reply.text)

    def test_a_stay_length_alone_is_not_a_plan_request(self):
        for text, kind in (('我持智利护照停留 12 天需要签证吗', 'visa'), ('我持日本护照，去中国玩12天，需要签证吗？', 'visa'),
                           ("I'm Chilean and staying 12 days, do I need a visa?", 'visa'),
                           ('拿到签证了，北京待5天，有什么好吃的', None), ('I have a visa now, give me 5 days in Shanghai', None),
                           ('帮我安排成都5天，需要签证吗', None), ('给我一条北京路线，另外要签证吗', None),
                           ('Make me a 5 day Beijing route and tell me about the visa', None),
                           ('去北京玩3天需要签证吗', 'visa')):
            with self.subTest(text=text):
                self.assertEqual(entry_question(text), kind)

    def test_sentence_words_before_a_nationality_are_not_part_of_it(self):
        for lead, code in (('Do Chilean citizens need a visa for a 12-day trip?', 'CL'),
                           ('Do Japanese citizens need a visa?', 'JP'), ('Are Chilean passport holders visa-free?', 'CL'),
                           ('For Japanese passport holders, is a visa needed?', 'JP'), ('With Japanese passport do I need a visa?', 'JP'),
                           ('As Japanese citizens, do we need a visa?', 'JP'),
                           ('Can Japanese passport holders visit China visa-free for 12 days?', 'JP'),
                           ('The Chilean passport: visa needed?', 'CL')):
            with self.subTest(text=lead):
                self.assertEqual(entry_question(lead), 'visa')
                self.assertEqual(stated_nationality([lead], RULES), ('rules', code))
        self.assertEqual(stated_nationality(['Do Indian citizens need a visa?'], RULES), ('other', 'Indian'))
        self.assertEqual(stated_nationality(['With New Zealand passport do I need a visa?'], RULES), ('rules', 'NZ'))
        for text in ('Which passport do I need for a visa?', 'Do foreign citizens need a visa?', 'I got a New passport'):
            self.assertIsNone(stated_nationality([text], RULES))

    def test_look_alike_territories_are_not_the_listed_country(self):
        for text in ('I have a British Virgin Islands passport', 'I have an American Samoa passport',
                     'I hold a British National Overseas passport'):
            with self.subTest(text=text):
                self.assertEqual(stated_nationality([text], RULES)[0], 'other')

    def test_a_bare_unlisted_country_after_the_passport_question_says_not_covered(self):
        for reply, locale, question, phrase in (('印度', 'zh', '我需要签证吗？', '名单没有覆盖'),
                                                ('India', 'en', 'Do I need a visa?', 'does not cover your passport'),
                                                ('Indian passport', 'en', 'Do I need a visa?', 'does not cover your passport')):
            with self.subTest(reply=reply):
                answer = entry_turn(reply, [question], locale, TODAY, RULES)
                self.assertIn(phrase, answer.text)
                self.assertIn('12367', answer.text)


class FollowUp(unittest.TestCase):
    def test_selected_passport_resolves_a_previous_two_issuer_question(self):
        for locale, question, answers in (
            ('zh', '我有美国及日本护照，过境需要签证吗？', ('日本', '我这次用日本护照')),
            ('zh', '我有日本和美国护照，过境需要签证吗？', ('日本',)),
            ('en', 'I have a US / Japanese passport. Do I need a transit visa?', ('Japanese', "I'll use the Japanese passport.")),
            ('en', 'I have both a US and a Japanese passport. Do I need a transit visa?', ('Japanese',)),
        ):
            with self.subTest(question=question):
                first = entry_turn(question, [], locale, TODAY, RULES)
                self.assertEqual(first.citations, ())
                for answer in answers:
                    with self.subTest(answer=answer):
                        selected = entry_turn(answer, [question], locale, TODAY, RULES)
                        expected = entry_reply('过境需要签证吗？' if locale == 'zh' else 'Do I need a transit visa?',
                                               ['我是日本人'], locale, TODAY, RULES)
                        self.assertTrue(expected.citations)
                        self.assertEqual(selected, expected)
                        next_question = '过境需要签证吗？' if locale == 'zh' else 'Do I need a transit visa?'
                        self.assertEqual(entry_turn(next_question, [question, answer], locale, TODAY, RULES), expected)

    def test_a_reply_that_only_gives_a_nationality_answers_the_previous_visa_question(self):
        # Review of #1856: after Lio asks for the passport, "美国" or "American" alone gets the rules answer.
        for reply, locale in (('美国', 'zh'), ('我持美国护照', 'zh'), ('美国人', 'zh'), ('American', 'en'),
                              ('an American', 'en'), ('US passport', 'en'), ('I hold a US passport.', 'en')):
            with self.subTest(reply=reply):
                question = '我需要签证吗？' if locale == 'zh' else 'Do I need a visa?'
                answer = entry_turn(reply, [question], locale, TODAY, RULES)
                self.assertIn('美国' if locale == 'zh' else 'United States', answer.text)

    def test_other_short_replies_are_not_entry_turns(self):
        # Re-review of #1856: a nationality plus a new question is the new question, not a visa follow-up.
        for reply, prior in (('好的', ['我需要签证吗？']), ('美国', ['成都有什么好吃的']), ('美国', []),
                             ('日本', ['我持美国护照，需要签证吗？']), ('Japanese', ['I hold a US passport. Do I need a visa?']),
                             ('我是美国人，酒店怎么订', ['我需要签证吗？']), ('我是美国人，成都有什么好吃的？', ['我需要签证吗？']),
                             ("I'm American, where to stay?", ['Do I need a visa?'])):
            with self.subTest(reply=reply, prior=prior):
                self.assertIsNone(entry_turn(reply, prior, 'zh', TODAY, RULES))


class IssuerAfterFrom(unittest.TestCase):
    """The issuer after "from" or "issued by" is a country name; the words after it are not part of it."""

    TAILS = ('', ' anymore', ' any more', ' any longer', ' for this trip', ' now', ' either', ' for this trip now',
             ' at the moment')
    PAIRS = (('the US', 'Japan'), ('Japan', 'New Zealand'), ('New Zealand', 'Japan'), ('Japan', 'the United States'),
             ('Japan', 'the United Arab Emirates'), ('Japan', 'South Korea'), ('Japan', 'Bosnia and Herzegovina'),
             ('Kenya', 'Japan'))

    def test_two_denied_issuers_clear_the_history_whatever_follows(self):
        for first, second in self.PAIRS:
            for tail in self.TAILS:
                text = f'I have neither a passport from {first} nor one from {second}{tail}. Do I need a visa?'
                with self.subTest(text=text):
                    self.assertIsNone(stated_nationality(['I hold a Japanese passport.', text], RULES))

    def test_one_denied_issuer_clears_the_history(self):
        for text in ('I do not have a passport from Japan anymore.', 'I no longer have a passport issued by Japan.',
                     'My passport is not from Japan.', 'I do not have a passport from Japan for this trip.',
                     "My Japanese passport, I don't have it for this trip."):
            with self.subTest(text=text):
                self.assertIsNone(stated_nationality(['I hold a Japanese passport.', text], RULES))

    def test_a_passport_from_another_country_replaces_the_history(self):
        for text, code in (('I have a passport from Canada.', 'CA'),
                           ('My passport was issued by New Zealand for this trip.', 'NZ'),
                           ('I have a passport issued by the United States now.', 'US'),
                           ('I have neither a visa nor a ticket yet, but a passport from Canada.', 'CA')):
            with self.subTest(text=text):
                self.assertEqual(stated_nationality(['I hold a Japanese passport.', text], RULES), ('rules', code))

    def test_where_a_passport_is_collected_or_who_issued_it_is_not_a_country(self):
        # Review of 27e3db307: an embassy, a post office, a city or an authority after "from" changed the answer.
        for text in ('I need to collect my passport from the Japanese Embassy.', 'I collect my passport from the US Embassy.',
                     'I picked up my passport from the Canadian Consulate.', 'I get my passport from the German visa center.',
                     'My passport is coming back from Japan Post.', 'I got my new passport from London.',
                     'My passport is from Nanjing.', 'My sister has a passport from Canada.'):
            with self.subTest(text=text):
                self.assertEqual(stated_nationality(['I am from India', text], RULES), ('other', 'India'))
        for text in ('I have a US passport issued by the Department of State.', 'I have a US passport issued by HMPO.',
                     'I have a US passport issued by the Chicago Passport Agency.'):
            with self.subTest(text=text):
                self.assertEqual(stated_nationality([text], RULES), ('rules', 'US'))

    def test_a_country_outside_the_rules_or_a_territory_still_counts(self):
        for text, name in (('I have a passport from Kenya.', 'Kenya'), ('My passport was issued by India now.', 'India'),
                           ('I have a passport from the British Virgin Islands.', 'British Virgin Islands'),
                           ('I have a passport from American Samoa for this trip.', 'American Samoa')):
            with self.subTest(text=text):
                self.assertEqual(stated_nationality(['I hold a Japanese passport.', text], RULES), ('other', name))
        self.assertIsNone(stated_nationality(['I hold a Japanese passport.', 'My passport is no longer from Japan.'], RULES))

    def test_other_things_from_a_country_are_not_a_passport(self):
        for text in ('Can you get my passport from us?', 'I collect my passport from the Canadian embassy.',
                     'I have one from Canada in my bag.', 'My wife has a passport from Canada.'):
            with self.subTest(text=text):
                self.assertEqual(stated_nationality(['I hold a Japanese passport.', text], RULES), ('rules', 'JP'))


class Dispatch(unittest.TestCase):
    def run_dispatch(self, text, *, switch, prior=(), failure=False, unavailable=False, locale='zh'):
        from cj_api.local_lio_exploration import ExplorationDispatch
        events, delegated = [], []

        class Legacy:
            def context(self, binding, current, answer_only=False):
                assert answer_only
                if unavailable:
                    from cj_message.domain import Unavailable
                    raise Unavailable('original nationwide context was erased')
                return (*prior, current.text), (), None
            def _reply(self, worker, binding, state, reply):
                events.append(('text_delta', reply))
                return 'done'
            def execute(self, *args):
                delegated.append(args)
                return 'delegated'
        worker = SimpleNamespace(_event=lambda binding, state, kind, value: events.append((kind, value)) or state)
        original = SimpleNamespace(protocol='LIO-message.2', locale=locale, question_day=TODAY)
        dispatch = ExplorationDispatch(Legacy(), SimpleNamespace(enabled=False))
        with patch.dict(os.environ, {'CJ_LIO_ENTRY_RULES': switch}):
            if failure:
                with patch('cj_api.lio_entry_rules.load_rules', side_effect=FactFailure('arrival_rules_unavailable')), \
                        self.assertLogs('cj_usage.audit', logging.INFO) as logs:
                    result = dispatch.execute(worker, SimpleNamespace(run_id='r1'), 's', text, original)
                self.assertEqual(logs.output, ['INFO:cj_usage.audit:LIO_ENTRY_RULES_UNAVAILABLE run_id=r1 '
                                               'code=arrival_rules_unavailable'])
            elif unavailable:
                with self.assertLogs('cj_usage.audit', logging.INFO) as logs:
                    result = dispatch.execute(worker, SimpleNamespace(run_id='r1'), 's', text, original)
                self.assertEqual(logs.output, ['INFO:cj_usage.audit:LIO_ENTRY_RULES_UNAVAILABLE run_id=r1 code=Unavailable'])
            else:
                result = dispatch.execute(worker, SimpleNamespace(run_id='r1'), 's', text, original)
        return result, events, delegated

    def test_switch_off_or_other_questions_keep_the_old_path(self):
        for text, switch in (('我需要签证吗？', '0'), ('成都有什么好吃的', '1')):
            with self.subTest(text=text, switch=switch):
                result, events, delegated = self.run_dispatch(text, switch=switch, prior=('我是美国人',))
                self.assertEqual((result, events, len(delegated)), ('delegated', [], 1))

    def test_entry_question_is_answered_from_rules_with_sources_first(self):
        result, events, delegated = self.run_dispatch('我需要签证吗？', switch='1', prior=('我是美国人',))
        self.assertEqual((result, delegated), ('done', []))
        kinds = [kind for kind, _ in events]
        self.assertEqual(kinds[-1], 'text_delta')
        self.assertTrue(kinds[:-1] and set(kinds[:-1]) == {'effect_committed'})
        self.assertIn('持美国普通护照', events[-1][1])

    def test_safety_questions_with_entry_words_stay_on_the_answer_path(self):
        # Review of #1856: with #1863 on, these must keep 120 / police / embassy / doctor lines.
        for text in ('I fainted during my layover, can I leave the airport?', 'I lost my passport and visa',
                     '我的护照和签证都丢了', '护照被偷了，签证怎么办', '免签入境后生病了去哪看病'):
            with self.subTest(text=text):
                result, events, delegated = self.run_dispatch(text, switch='1', prior=('I am German',))
                self.assertEqual((result, events, len(delegated)), ('delegated', [], 1))

    def test_unreadable_context_falls_back_to_the_old_path(self):
        result, events, delegated = self.run_dispatch('我需要签证吗？', switch='1', unavailable=True)
        self.assertEqual((result, events, len(delegated)), ('delegated', [], 1))

    def test_nationality_reply_after_a_visa_question_is_answered_from_rules(self):
        result, events, delegated = self.run_dispatch('美国', switch='1', prior=('我需要签证吗？',))
        self.assertEqual((result, delegated), ('done', []))
        self.assertIn('持美国普通护照', events[-1][1])

    def test_dispatch_asks_then_uses_the_selected_issuer(self):
        for locale, question, selection, issuer in (
            ('zh', '美国护照我没有，需要签证吗？', '日本', '持日本普通护照'),
            ('en', 'I have a US / Japanese passport. Do I need a visa?', 'Japanese', 'issued by Japan'),
            ('zh', '美国护照我没有了，需要签证吗？', '日本', '持日本普通护照'),
            ('en', 'I have neither a US nor a Japanese passport. Do I need a visa?', 'Japanese', 'issued by Japan'),
        ):
            with self.subTest(locale=locale):
                result, events, delegated = self.run_dispatch(question, switch='1', locale=locale)
                self.assertEqual((result, delegated, [kind for kind, _ in events]), ('done', [], ['text_delta']))
                self.assertIn('你持哪国护照' if locale == 'zh' else 'Which country issued your passport', events[-1][1])
                result, events, delegated = self.run_dispatch(selection, prior=(question,), switch='1', locale=locale)
                self.assertEqual((result, delegated), ('done', []))
                self.assertIn('effect_committed', [kind for kind, _ in events[:-1]])
                self.assertIn(issuer, events[-1][1])

    def test_a_denial_followed_by_time_words_clears_the_earlier_passport(self):
        # Third review of #2604: "… nor one from Japan anymore" kept the Japanese passport from the turn before.
        for text, locale, history in (
                ('I have neither a passport from the US nor one from Japan for this trip. Do I need a visa?', 'en',
                 'I hold a Japanese passport.'),
                ('I have neither a passport from the US nor one from Japan anymore. Do I need a visa?', 'en',
                 'I hold a Japanese passport.'),
                ('日本护照我这次没有了，需要签证吗？', 'zh', '我持日本护照。')):
            with self.subTest(text=text):
                result, events, delegated = self.run_dispatch(text, switch='1', prior=(history,), locale=locale)
                self.assertEqual((result, delegated), ('done', []))
                self.assertEqual([kind for kind, _ in events], ['text_delta'])
                self.assertIn('Which country issued your passport?' if locale == 'en' else '你持哪国护照？', events[0][1])

    def test_unreadable_rules_fall_back_to_the_old_path(self):
        result, events, delegated = self.run_dispatch('我需要签证吗？', switch='1', failure=True)
        self.assertEqual((result, events, len(delegated)), ('delegated', [], 1))


class FollowUp2581(unittest.TestCase):
    """#2581: phrasings that went to the model although the rules table could answer them."""

    def test_a_stay_length_with_the_nationality_in_the_same_message(self):
        for text, code in (('我来自智利，旅游12天要签证吗', 'CL'), ('智利人旅游12天要签证吗', 'CL'), ('日本人去中国玩12天需要签证吗', 'JP'),
                           ('I am from Japan, visiting for 12 days. Do I need a visa?', 'JP'),
                           ('Do Chileans need a visa for 12 days?', 'CL')):
            with self.subTest(text=text):
                self.assertEqual(entry_question(text), 'visa')
                self.assertEqual(stated_nationality([text], RULES), ('rules', code))
                reply = entry_turn(text, [], 'en' if text.isascii() else 'zh', TODAY, RULES)
                self.assertIsNotNone(reply)
                self.assertNotIn('哪国护照', reply.text)
                self.assertNotIn('Which country issued', reply.text)
        # A plan request still goes to planning (a stay with a straight visa question: Part 2 below).
        for text in ('我是智利人，帮我规划北京12天', '拿到签证了，北京待5天，有什么好吃的'):
            with self.subTest(text=text):
                self.assertIsNone(entry_question(text))

    def test_b_a_stay_length_and_a_straight_visa_question_without_a_nationality(self):
        # Part 2: the nationality comes from an earlier message; without one Lio asks for the passport once.
        for prior, text, code in ((['我持智利普通护照'], '那停留12天要签证吗？', 'CL'),
                                  (["I'm Chilean"], 'Do I need a visa for 12 days?', 'CL'),
                                  (['我是日本人'], '我打算在中国玩12天，要签证吗', 'JP'),
                                  (['I hold a Japanese passport.'], 'I want to stay 12 days. Do I need a visa?', 'JP')):
            with self.subTest(text=text):
                self.assertEqual(entry_question(text), 'visa')
                locale = 'en' if text.isascii() else 'zh'
                reply = entry_turn(text, prior, locale, TODAY, RULES)
                name = next(row for row in RULES['countries'] if row['code'] == code)['name'][locale]
                self.assertIn(name, reply.text)
                self.assertTrue(reply.citations)
        for text, locale in (('去北京玩3天需要签证吗', 'zh'), ('我打算在中国玩12天，要签证吗', 'zh'), ('玩5天能免签吗', 'zh'),
                             ('I want to stay 12 days. Do I need a visa?', 'en'), ('Is a visa required for a 10 day trip?', 'en'),
                             ('Can I stay 15 days visa-free?', 'en')):
            with self.subTest(text=text):
                self.assertEqual(entry_question(text), 'visa')
                reply = entry_turn(text, [], locale, TODAY, RULES)
                self.assertIn('哪国护照' if locale == 'zh' else 'Which country issued', reply.text)
                self.assertEqual(reply.citations, ())
        # The bare answer to that question is then looked up against the stay question.
        reply = entry_turn('智利', ['去北京玩3天需要签证吗'], 'zh', TODAY, RULES)
        self.assertIn('智利', reply.text)
        reply = entry_turn('Kenya', ['I want to stay 12 days. Do I need a visa?'], 'en', TODAY, RULES)
        self.assertIn('does not cover', reply.text)

    def test_b_a_stay_length_without_a_straight_visa_question_is_unchanged(self):
        for text in ('拿到签证了，北京待5天，有什么好吃的', 'I have a visa now, give me 5 days in Shanghai',
                     '北京待5天，签证已经办好了，住哪里好', 'Staying 12 days, my visa is sorted. Where should I eat?',
                     '玩12天，我的签证要多久才能办下来', '帮我安排成都5天，需要签证吗', 'Plan 3 days in Beijing, do I need a visa?',
                     'Make me a 5 day Beijing route and tell me about the visa'):
            with self.subTest(text=text):
                self.assertIsNone(entry_question(text))

    def test_a_word_before_the_nationality_and_third_person_forms(self):
        for text, code in (('Under Japanese passport do I need a visa?', 'JP'), ('Tourist Japanese citizens: visa?', 'JP'),
                           ('智利人要签证吗', 'CL'), ('Do Chileans need a visa?', 'CL'), ('Do Japanese need a visa?', 'JP'),
                           ('Do Americans need a visa for China?', 'US')):
            with self.subTest(text=text):
                self.assertEqual(stated_nationality([text], RULES), ('rules', code))
        # Only a country in the rules file, only at the start of a clause; people and other words are not countries.
        for text in ('中国人要签证吗', '外国人要签证吗', '我们一家人要签证吗', '工作人员说要签证', 'Do Chinese need a visa?',
                     'Do tourists need a visa?'):
            with self.subTest(text=text):
                self.assertIsNone(stated_nationality([text], RULES))

    def test_someone_elses_nationality_is_not_the_travelers(self):
        # #2724 review: a third-person nationality counts only in the visa question itself, never in the first person
        # and never from an earlier message.
        for texts in (['我和日本人结婚了，要签证吗'], ['很多日本人来中国旅游，我要签证吗'], ['美国人说中国很安全，我要签证吗'],
                      ['听说日本人免签，我去玩5天要签证吗'], ['日本人开的店好吃吗', '我要签证吗'],
                      ['Do Americans need to tip in China?', 'Do I need a visa?'],
                      ['Can Americans get a SIM card at the airport?', 'Do I need a visa?'],
                      ['Do Japanese travel a lot in China?', 'Do I need a visa?'],
                      ['Do Americans need a visa?', 'Do I need a visa?'],
                      # Review 3: the visa question must follow X人 directly, with no other subject or a list.
                      ['日本人的老婆是中国籍，需要签证吗'], ['美国人开的旅行社说要签证吗'], ['德国人导游问入境要签证吗'],
                      ['日本人都说中国好玩，需要签证吗'], ['日本人说现在免签了，真的吗？还要签证吗'],
                      ['美国人说中国很安全，要签证吗'], ['智利人和日本人要签证吗'], ['智利人、日本人要签证吗']):
            with self.subTest(texts=texts):
                self.assertIsNone(stated_nationality(texts, RULES))
        self.assertEqual(stated_nationality(['日本人免签吗？我是印度人'], RULES), ('other', '印度'))
        self.assertEqual(stated_nationality(['我持日本护照', '美国人要签证吗'], RULES), ('rules', 'US'))
        self.assertEqual(stated_nationality(['我持日本护照', '那停留12天要签证吗'], RULES), ('rules', 'JP'))

    def test_a_bare_reply_after_the_passport_question(self):
        from cj_api.lio_entry_rules import nationality_reply
        for text, expected in (('肯尼亚', ('other', '肯尼亚')), ('Kenya', ('other', 'Kenya')), ('from India', ('other', 'India')),
                               ("I'm from Kenya", ('other', 'Kenya')), ('缅甸', ('other', '缅甸')), ('来自印度', ('other', '印度')),
                               ('来自智利', ('rules', 'CL')), ('from Japan', ('rules', 'JP')),
                               ('我来自智利', ('rules', 'CL'))):
            with self.subTest(text=text):
                self.assertEqual(nationality_reply(text, RULES), expected)
        reply = entry_turn('Kenya', ['Do I need a visa?'], 'en', TODAY, RULES)
        self.assertIsNotNone(reply)
        self.assertIn('12367', reply.text)
        for text in ('北京', 'tomorrow', 'from the airport', '好的'):
            with self.subTest(text=text):
                self.assertIsNone(nationality_reply(text, RULES))

    def test_where_a_passport_is_collected_is_not_who_issued_it(self):
        # #2604 review residues: an agency, school or embassy keeps the earlier passport; a corrected issuer replaces it.
        for history, text in (('I hold a Japanese passport', 'I will collect my passport from the Korean travel agency'),
                              ('I hold a Japanese passport', 'I get my passport back from the German receptionist'),
                              ('我持日本护照', '我要去韩国大使馆取护照')):
            with self.subTest(text=text):
                self.assertEqual(stated_nationality([history, text], RULES), ('rules', 'JP'))
        for text, expected in (('Actually my passport is from Papua New Guinea', 'Papua New Guinea'),
                               ('Actually I have a passport from Kosovo', 'Kosovo'),
                               ('My passport is from the Democratic Republic of the Congo', 'Democratic Republic of the Congo'),
                               ('Actually my passport is from Burma', 'Burma')):
            with self.subTest(text=text):
                self.assertEqual(stated_nationality(['I hold a Japanese passport', text], RULES), ('other', expected))


if __name__ == '__main__':
    unittest.main()
