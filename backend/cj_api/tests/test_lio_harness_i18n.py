"""Unit tests for 7-locale Harness & API support (I18N-P3-HARNESS-API)."""
from datetime import date, datetime, timezone
import hashlib
import json
import os
import unittest
from unittest.mock import patch

from cj_api.i18n_locales import SUPPORTED_LOCALES, SWITCH_7LANG, SWITCH_ENABLED_LOCALES
from cj_api.lio_harness import TurnRequest, TurnState, cards, context as ctx_mod, facts, failure, history, policy_source, router, turn
from cj_api.lio_harness.data import City, Draft, FactCard, HistoryTurn, Source
from cj_api.lio_harness.gate import safety_gate
from cj_api.lio_harness.prompt import SYSTEM_PROMPT
from cj_api.lio_harness.testing import TableTools, ports
from cj_api import lio_dialogue_routes as routes
from cj_api import lio_harness_host as host
from cj_fact.arrival import load_rules
from cj_run.tool_turn import ToolTurn, parse_turn

DAY = date(2026, 12, 22)
EXTRA_LOCALES = ('fr', 'ja', 'ru', 'es', 'ko')
ALL_ENV = {SWITCH_7LANG: 'on', SWITCH_ENABLED_LOCALES: ','.join(SUPPORTED_LOCALES)}
PARTIAL_ENV = {SWITCH_7LANG: 'on', SWITCH_ENABLED_LOCALES: 'zh,en,ja,ko'}


def _build_context(locale, *, history_turns=(), city=City('Beijing', '110000'), text='How do I take the metro?'):
    req = TurnRequest('run-1', 'scope-1', 'msg-1', text, locale, DAY)
    state = TurnState(history=history_turns, city=city)
    gate = safety_gate(req, state)
    route = router.route_intent(req, state, gate)
    return ctx_mod.assemble(req, state, route, TableTools().definitions())


class PromptCacheAndAnchorTest(unittest.TestCase):
    def test_section1_sha256_and_prefix_key_invariant_across_all_7_locales(self):
        with patch.dict(os.environ, {}, clear=True):
            baseline_ctx = _build_context('en')
            baseline_s1_sha = hashlib.sha256(baseline_ctx.sections[0].text.encode()).hexdigest()
            baseline_prefix = baseline_ctx.prefix_key()
            baseline_s7 = baseline_ctx.sections[-1].text

        self.assertEqual(baseline_ctx.sections[0].text, SYSTEM_PROMPT)

        for env in ({}, {SWITCH_7LANG: 'off'}, ALL_ENV, PARTIAL_ENV):
            with self.subTest(env=env), patch.dict(os.environ, env, clear=True):
                for locale in (*SUPPORTED_LOCALES, 'fr-CA', 'ja-JP', 'zh-Hans', 'de', 'ar', 'zh-Hant'):
                    built = _build_context(locale)
                    s1_sha = hashlib.sha256(built.sections[0].text.encode()).hexdigest()
                    self.assertEqual(s1_sha, baseline_s1_sha, (env, locale))
                    self.assertEqual(built.prefix_key(), baseline_prefix, (env, locale))
                    if env != ALL_ENV and not (env == PARTIAL_ENV and locale in ('ja', 'ja-JP', 'ko')):
                        self.assertEqual(built.sections[-1].text, baseline_s7, (env, locale))

    def test_section7_language_anchor_gated_correctly(self):
        with patch.dict(os.environ, ALL_ENV, clear=True):
            for locale, label in (
                ('fr', 'French (fr)'),
                ('fr-CA', 'French (fr)'),
                ('ja', 'Japanese (ja)'),
                ('ja-JP', 'Japanese (ja)'),
                ('ru', 'Russian (ru)'),
                ('es', 'Spanish (es)'),
                ('ko', 'Korean (ko)'),
            ):
                s7 = _build_context(locale).sections[-1].text
                self.assertIn(f'Answer language: {label}.', s7)
                self.assertIn('local Chinese place/dish/phrase names', s7)
            for locale in ('zh', 'en', 'zh-Hans', 'de', 'ar', 'zh-Hant'):
                s7 = _build_context(locale).sections[-1].text
                self.assertNotIn('Answer language:', s7)

        with patch.dict(os.environ, PARTIAL_ENV, clear=True):
            self.assertIn('Answer language: Japanese (ja).', _build_context('ja').sections[-1].text)
            self.assertNotIn('Answer language:', _build_context('fr').sections[-1].text)

        with patch.dict(os.environ, {}, clear=True):
            for locale in EXTRA_LOCALES:
                self.assertNotIn('Answer language:', _build_context(locale).sections[-1].text)


class FailureTemplatesTest(unittest.TestCase):
    def test_switch_off_and_unknown_fall_back_to_english_never_zh(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(failure.conservative_text(TurnRequest('r', 's', 'm', 'q', 'zh', DAY)), failure.CONSERVATIVE['zh'])
            for locale in (*EXTRA_LOCALES, 'de', 'ar', 'zh-Hant', 'en'):
                self.assertEqual(failure.conservative_text(TurnRequest('r', 's', 'm', 'q', locale, DAY)),
                                 failure.CONSERVATIVE['en'])

        with patch.dict(os.environ, ALL_ENV, clear=True):
            for locale in EXTRA_LOCALES:
                self.assertEqual(failure.conservative_text(TurnRequest('r', 's', 'm', 'q', locale, DAY)),
                                 failure.CONSERVATIVE_I18N[locale])
                # High-risk/emergency fallback keeps reviewed English until native sign-off (I18N-03).
                self.assertEqual(
                    failure.conservative_text(TurnRequest('r', 's', 'm', 'q', locale, DAY), high_risk=True),
                    failure.CONSERVATIVE['en'],
                )
            self.assertEqual(
                failure.conservative_text(TurnRequest('r', 's', 'm', 'q', 'zh', DAY), high_risk=True),
                failure.CONSERVATIVE['zh'],
            )
            for bad in ('de', 'ar', 'zh-Hant'):
                self.assertEqual(failure.conservative_text(TurnRequest('r', 's', 'm', 'q', bad, DAY)),
                                 failure.CONSERVATIVE['en'])

        with patch.dict(os.environ, PARTIAL_ENV, clear=True):
            self.assertEqual(failure.conservative_text(TurnRequest('r', 's', 'm', 'q', 'ja', DAY)),
                             failure.CONSERVATIVE_I18N['ja'])
            self.assertEqual(failure.conservative_text(TurnRequest('r', 's', 'm', 'q', 'fr', DAY)),
                             failure.CONSERVATIVE['en'])

    def test_review_status_and_ask_card_invariants(self):
        self.assertEqual(set(failure.FALLBACK_REVIEW_STATUS), set(SUPPORTED_LOCALES))
        self.assertEqual(failure.FALLBACK_REVIEW_STATUS['zh'], 'reviewed')
        self.assertEqual(failure.FALLBACK_REVIEW_STATUS['en'], 'reviewed')
        for locale in EXTRA_LOCALES:
            self.assertEqual(failure.FALLBACK_REVIEW_STATUS[locale], 'ai_draft')
            self.assertIn(locale, failure.TRIMMED_NOTE_I18N)
            self.assertIn(locale, failure.OFFICIAL_LEAD_I18N)
            self.assertIn(locale, failure.CARD_GLOSS_I18N)
            ask_lead = failure.ASK_LEAD_I18N[locale].lower()
            for banned in ('卡', '下面', '下方', '以下', 'card', 'below', 'above', 'carte', 'ci-dessous', 'カード', 'карт', 'ниже', 'tarjeta', 'debajo', '카드', '아래'):
                self.assertNotIn(banned, ask_lead, (locale, banned))

        with patch.dict(os.environ, ALL_ENV, clear=True):
            for locale in EXTRA_LOCALES:
                req = TurnRequest('r', 's', 'm', 'Where is the metro?', locale, DAY)
                route = router.route_intent(req, TurnState(city=City('Beijing', '110000')), safety_gate(req, TurnState()))
                card = failure.ask_card(req, route)
                self.assertEqual(card.zh, failure.CARD_ZH[route.intent.key])
                self.assertEqual(card.gloss, failure.CARD_GLOSS_I18N[locale])
                self.assertEqual(cards.check('ask', cards.values_of(card)), ())
                cons = failure.conservative(
                    req, TurnState(city=City('Beijing', '110000')), route, Draft(), (), (),
                    recheck=lambda _: (), shows_cards=True,
                )
                self.assertEqual(cons.text, failure.ASK_LEAD_I18N[locale])

    def test_fixed_only_uses_reviewed_english_for_unreviewed_locales(self):
        from cj_api.lio_harness import intents
        from cj_api.lio_harness.router import Route
        fixed_only_intent = intents.Intent('fixed_only_test', 'fixed_only', contract='fixed_safety')
        with patch.dict(os.environ, ALL_ENV, clear=True):
            req = TurnRequest('r', 's', 'm', 'I want to hurt myself', 'fr', DAY)
            with patch('cj_api.lio_harness.turn.route_intent', return_value=Route(fixed_only_intent)), \
                    patch('cj_api.lio_harness.turn.fixed_lines', return_value=''):
                res = turn.handle_turn(req, ports([]))
            self.assertTrue(res.reply.conservative)
            self.assertEqual(res.reply.text, failure.CONSERVATIVE['en'])


class HistoryAndFactsAndPolicyTest(unittest.TestCase):
    def test_history_placeholders_and_answered_count(self):
        now = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
        empty_turn = history.Turn('c', 'g', 1, 'm1', 'r1', 'h', now, 'q', 'failed', None)
        long_turn = history.Turn('c', 'g', 2, 'm2', 'r2', 'h', now, 'q', 'completed', 'a' * (history.REPLY_CHARACTERS + 20))
        with patch.dict(os.environ, {}, clear=True):
            for locale in EXTRA_LOCALES:
                self.assertEqual(history.shown_reply(empty_turn, locale), history.NO_ANSWER['en'])
                self.assertTrue(history.shown_reply(long_turn, locale).endswith(history.TRUNCATED['en']))
                self.assertFalse(history.is_no_answer(history.NO_ANSWER_I18N[locale]))

        with patch.dict(os.environ, ALL_ENV, clear=True):
            for locale in EXTRA_LOCALES:
                no_ans = history.shown_reply(empty_turn, locale)
                self.assertEqual(no_ans, history.NO_ANSWER_I18N[locale])
                self.assertTrue(history.shown_reply(long_turn, locale).endswith(history.TRUNCATED_I18N[locale]))
                self.assertTrue(history.is_no_answer(no_ans))
                built = _build_context(locale, history_turns=(HistoryTurn('traveler', 'hi'), HistoryTurn('lio', no_ans)))
                self.assertNotIn('already have answers above', built.sections[-1].text)

    def test_policy_source_and_facts_stay_safe_for_new_locales(self):
        rules = load_rules()
        summary_en = rules['arrival_card']['summary']['en']
        url = rules['arrival_card']['sources'][0]['url']
        title_en = rules['arrival_card']['sources'][0]['publisher']['en']
        with patch.dict(os.environ, ALL_ENV, clear=True):
            for locale in EXTRA_LOCALES:
                fact = policy_source.entry_fact(summary_en, (Source('entry-card:0', title_en, url),), rules, locale, DAY)
                self.assertEqual(fact.summary, summary_en)
                unreviewed = policy_source.ArrivalCardFact('entry-rules', 'entry', summary_en, (), summary=summary_en, page=None)
                text, shown = policy_source.with_source(summary_en, (unreviewed,), locale)
                self.assertEqual(shown, ())
                self.assertTrue(text.endswith(policy_source.CHECK_OFFICIAL_NOTE_I18N[locale]))
                self.assertEqual(facts._fact_locale(TurnRequest('r', 's', 'm', 'visa?', locale, DAY)), 'en')
            self.assertEqual(facts._fact_locale(TurnRequest('r', 's', 'm', '签证', 'zh-Hans', DAY)), 'zh')

        with patch.dict(os.environ, {}, clear=True):
            unreviewed = policy_source.ArrivalCardFact('entry-rules', 'entry', summary_en, (), summary=summary_en, page=None)
            text, _ = policy_source.with_source(summary_en, (unreviewed,), 'fr')
            self.assertTrue(text.endswith(policy_source.CHECK_OFFICIAL_NOTE['en']))

    def test_no_driver_card_i18n(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(turn.pick_localized(turn.NO_DRIVER_CARD, turn.NO_DRIVER_CARD_I18N, 'ja'), turn.NO_DRIVER_CARD['en'])
        with patch.dict(os.environ, ALL_ENV, clear=True):
            for locale in EXTRA_LOCALES:
                self.assertEqual(turn.pick_localized(turn.NO_DRIVER_CARD, turn.NO_DRIVER_CARD_I18N, locale),
                                 turn.NO_DRIVER_CARD_I18N[locale])


class HostAndRoutesTest(unittest.TestCase):
    def test_host_effective_locale(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(host._effective_locale('東京駅でSuicaを買えますか？', 'en'), 'en')
            self.assertEqual(host._effective_locale('Bonjour comment aller ?', 'en'), 'en')
        with patch.dict(os.environ, ALL_ENV, clear=True):
            self.assertEqual(host._effective_locale('東京駅でSuicaを買えますか？', 'en'), 'ja')
            self.assertEqual(host._effective_locale('Как доехать до метро?', 'en'), 'ru')
            self.assertEqual(host._effective_locale('알리페이 어떻게 써요?', 'en'), 'ko')
            self.assertEqual(host._effective_locale('Bonjour, comment aller à la gare ?', 'en'), 'fr')
            self.assertEqual(host._effective_locale('¿Dónde está el metro?', 'en'), 'es')
            self.assertEqual(host._effective_locale('Beijing', 'fr'), 'fr')
        with patch.dict(os.environ, PARTIAL_ENV, clear=True):
            self.assertEqual(host._effective_locale('東京駅でSuicaを買えますか？', 'en'), 'ja')
            self.assertEqual(host._effective_locale('Как доехать до метро?', 'en'), 'en')

    def test_dialogue_routes_locale_helpers(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(routes._message_locale('Привет', 'en'), 'en')
            self.assertTrue(routes._send_locale_allowed(json.dumps({'locale': 'zh'}).encode()))
            self.assertTrue(routes._send_locale_allowed(json.dumps({'locale': 'en'}).encode()))
            for locale in (*EXTRA_LOCALES, 'de', 'ar', 'zh-Hant'):
                self.assertFalse(routes._send_locale_allowed(json.dumps({'locale': locale}).encode()), locale)
            self.assertEqual(routes._weather_ref_title('Beijing', 'fr'), 'Weather China · Current Beijing forecast (reference)')

        with patch.dict(os.environ, ALL_ENV, clear=True):
            self.assertEqual(routes._message_locale('Привет', 'en'), 'ru')
            self.assertEqual(routes._message_locale('こんにちは', 'en'), 'ja')
            for locale in SUPPORTED_LOCALES:
                self.assertTrue(routes._send_locale_allowed(json.dumps({'locale': locale}).encode()), locale)
            for bad in ('de', 'ar', 'zh-Hant'):
                self.assertFalse(routes._send_locale_allowed(json.dumps({'locale': bad}).encode()), bad)
            self.assertTrue(routes._send_locale_allowed(b'not-json'))
            self.assertEqual(routes._weather_ref_title('Beijing', 'ja'), '中国天気網・Beijingの現在の予報（参考）')

        with patch.dict(os.environ, PARTIAL_ENV, clear=True):
            self.assertTrue(routes._send_locale_allowed(json.dumps({'locale': 'ja'}).encode()))
            self.assertFalse(routes._send_locale_allowed(json.dumps({'locale': 'fr'}).encode()))


class ToolTurnI18nTest(unittest.TestCase):
    def _raw(self, answer, calls=None):
        return json.dumps({
            'version': 'MODEL-tool-turn.1',
            'kind': 'answer',
            'answer': answer,
            'calls': [] if calls is None else calls,
        }).encode('utf-8')

    def test_switch_off_strictly_bilingual(self):
        with patch.dict(os.environ, {}, clear=True):
            t = parse_turn(self._raw({'zh': '你好', 'en': 'Hello'}), {'place'})
            self.assertEqual((t.answer_zh, t.answer_en, t.answers), ('你好', 'Hello', None))
            self.assertEqual(t.answer_for('fr'), 'Hello')
            with self.assertRaises(ValueError):
                parse_turn(self._raw({'ja': 'こんにちは'}), {'place'})
            with self.assertRaises(ValueError):
                parse_turn(self._raw({'zh': '你好', 'en': 'Hello', 'ja': 'こんにちは'}), {'place'})

    def test_switch_on_allows_single_enabled_locale_and_blocks_bad_payloads(self):
        with patch.dict(os.environ, PARTIAL_ENV, clear=True):
            ja = parse_turn(self._raw({'ja': 'こんにちは'}), {'place'}, locale='ja')
            self.assertIsNone(ja.answer_zh)
            self.assertIsNone(ja.answer_en)
            self.assertEqual(ja.answer_for('ja'), 'こんにちは')
            self.assertIsNone(ja.answer_for('fr'))  # never leaks zh

            both = parse_turn(self._raw({'zh': '你好', 'en': 'Hello'}), {'place'})
            self.assertEqual((both.answer_zh, both.answer_en), ('你好', 'Hello'))
            self.assertEqual(both.answer_for('fr'), 'Hello')

            plus = parse_turn(self._raw({'zh': '你好', 'en': 'Hello', 'ko': '안녕하세요'}), {'place'}, locale='ko')
            self.assertEqual(plus.answer_for('ko'), '안녕하세요')

            for bad, req_loc in (
                ({'fr': 'Bonjour'}, None),            # disabled locale
                ({'de': 'Hallo'}, None),              # unsupported locale
                ({}, None),                           # empty
                ({'ja': '   '}, 'ja'),                # whitespace
                ({'zh': '你好', 'ko': '안녕하세요'}, None),  # partial without en
                ({'ja': 'こんにちは'}, 'ko'),           # missing requested locale
                ({'zh': '你好', 'en': 'Hello', 'extra': 'x'}, None),
            ):
                with self.subTest(bad=bad, req_loc=req_loc), self.assertRaises(ValueError):
                    parse_turn(self._raw(bad), {'place'}, locale=req_loc)

            with self.assertRaises(ValueError):
                parse_turn(self._raw({'ja': 'こんにちは'}, calls=[{'name': 'place', 'arguments': {}}]), {'place'})

        legacy = ToolTurn('中文', 'English', ())
        self.assertEqual(legacy.answer_for('zh'), '中文')
        self.assertEqual(legacy.answer_for('ja'), 'English')


if __name__ == '__main__':
    unittest.main()
