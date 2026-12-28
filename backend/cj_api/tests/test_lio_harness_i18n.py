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
EXTRA_LOCALES = ('fr', 'ja', 'ru', 'es', 'ko', 'de')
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
                for locale in (*SUPPORTED_LOCALES, 'fr-CA', 'ja-JP', 'zh-Hans', 'de-DE', 'pt', 'ar', 'zh-Hant'):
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
                ('de', 'German (de)'),
                ('de-DE', 'German (de)'),
            ):
                s7 = _build_context(locale).sections[-1].text
                self.assertIn(f'Answer language: {label}.', s7)
                self.assertIn('local Chinese place/dish/phrase names', s7)
            for locale in ('zh', 'en', 'zh-Hans', 'pt', 'ar', 'zh-Hant'):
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
            for bad in ('pt', 'ar', 'zh-Hant'):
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

    def test_high_risk_contracts_fall_back_to_reviewed_english_across_all_tiers(self):
        from cj_api.lio_harness import intents
        from cj_api.lio_harness.router import Route
        from cj_api.lio_harness.contracts import CONTRACTS

        with patch.dict(os.environ, ALL_ENV, clear=True):
            for intent_key in ('emergency', 'overstay', 'decline', 'entry_policy'):
                route = Route(intents.BY_KEY[intent_key])
                self.assertTrue(failure.is_high_risk_route(route), intent_key)
                for locale in (*EXTRA_LOCALES, 'fr-CA'):
                    req = TurnRequest('r', 's', 'm', 'help', locale, DAY)
                    # plain tier
                    plain = failure.conservative(req, TurnState(), route, Draft(), (), (), recheck=lambda _: ())
                    self.assertEqual((plain.tier, plain.text), ('plain', failure.CONSERVATIVE['en']), (intent_key, locale))
                # zh remains reviewed
                plain_zh = failure.conservative(TurnRequest('r', 's', 'm', '帮助', 'zh', DAY),
                                                TurnState(), route, Draft(), (), (), recheck=lambda _: ())
                self.assertEqual((plain_zh.tier, plain_zh.text), ('plain', failure.CONSERVATIVE['zh']), intent_key)

            # policy contract trimmed and official tiers must also avoid ai_draft copy
            from cj_api.lio_harness.data import Problem
            policy_route = Route(intents.BY_KEY['entry_policy'])
            policy_req = TurnRequest('r', 's', 'm', 'visa rules?', 'fr', DAY)
            trimmed_draft = Draft(text='Check NIA rules. Unverified claim.')
            trimmed_probs = (Problem('unsourced_fact', 'warn', 'missing', quote='Unverified claim.'),)
            trimmed_res = failure.conservative(policy_req, TurnState(), policy_route, trimmed_draft, trimmed_probs, (),
                                               recheck=lambda _: ())
            self.assertEqual(trimmed_res.tier, 'trimmed')
            self.assertTrue(trimmed_res.text.endswith(failure.TRIMMED_NOTE['en']))
            self.assertNotIn(failure.TRIMMED_NOTE_I18N['fr'], trimmed_res.text)

            card = FactCard('entry-rules', 'entry', 'Official summary', (Source('s1', 'NIA', 'https://www.nia.gov.cn'),))
            official_res = failure.conservative(policy_req, TurnState(), policy_route, Draft(), (), (card,),
                                                recheck=lambda _: ())
            self.assertEqual(official_res.tier, 'official')
            self.assertTrue(official_res.text.startswith(failure.OFFICIAL_LEAD['en']))
            self.assertNotIn(failure.OFFICIAL_LEAD_I18N['fr'], official_res.text)

            # Low-risk route keeps localized trimmed/plain copy when switch is on
            low_route = Route(intents.BY_KEY['food'])
            self.assertFalse(failure.is_high_risk_route(low_route))
            low_req = TurnRequest('r', 's', 'm', 'where to eat?', 'fr', DAY)
            low_plain = failure.conservative(low_req, TurnState(), low_route, Draft(), (), (), recheck=lambda _: ())
            self.assertEqual(low_plain.text, failure.CONSERVATIVE_I18N['fr'])
            self.assertIn('fixed_safety', CONTRACTS)

    def test_host_empty_reply_uses_high_risk_conservative_text(self):
        from types import SimpleNamespace
        from cj_api.lio_harness import intents
        from cj_api.lio_harness.data import Reply, TurnResult
        from cj_api.lio_harness.router import Route

        class FakeRun:
            def __init__(self):
                self.worker = SimpleNamespace(lio_notice_led=None, lio_memory=None, lio_no_memory_extract=None)
                self.binding = SimpleNamespace(run_id='r1', scope='s1', message_id='m1')
                self.memory = ()
                self.refs = ()
                self.begun = False
                self.state = self.first = object()
                self.model_calls = 0
                self.mismatched_place_sources = ()
                self.events = []

            def event(self, name, payload=None):
                self.events.append((name, payload))

        class FakeStatePort:
            def load(self, request):
                return TurnState()

            def refs(self, request):
                return ()

        for trace_route, expected in (
            ({'intent': 'emergency', 'channel': 'fixed', 'contract': 'fixed_safety'}, failure.CONSERVATIVE['en']),
            ({'intent': 'entry_policy', 'channel': 'model', 'contract': 'policy'}, failure.CONSERVATIVE['en']),
            (None, failure.CONSERVATIVE['en']),  # indeterminable route defaults to high_risk=True
            ({'intent': 'food', 'channel': 'model', 'contract': 'plain'}, failure.CONSERVATIVE_I18N['fr']),
        ):
            with self.subTest(trace_route=trace_route), patch.dict(os.environ, ALL_ENV, clear=True):
                h = host.HarnessDispatch.__new__(host.HarnessDispatch)
                h._profile = lambda *_: SimpleNamespace()
                h._mask = None
                h._state = FakeStatePort()
                h._programs = {}
                h._memory_intent = None
                h._city = lambda *_: None
                h._trace = SimpleNamespace(record=lambda *_: None)
                h._log = lambda *_: None
                h._record_save_proof = lambda *_: None
                h._record_given = lambda *_: None
                h._record_memory = lambda *_: None
                run = FakeRun()
                original = SimpleNamespace(question_day=DAY, locale='fr', muted_reminder_kinds=())
                trace = {'gate': {'risk': None}, 'outcome': 'answered'}
                if trace_route is not None:
                    trace['route'] = trace_route
                fake_result = TurnResult('reply', Reply('', conservative=True), trace=trace)
                with patch.object(host, 'route_intent', return_value=Route(intents.BY_KEY['food'])), \
                        patch.object(host, 'safety_gate', return_value=SimpleNamespace()), \
                        patch.object(host, 'answer_memory', return_value=((), ())), \
                        patch.object(host, 'memory_filtered', return_value=False), \
                        patch.object(host, '_weather_destination', return_value=None), \
                        patch.object(host, '_place_destination', return_value=(None, False)), \
                        patch.object(host, 'handle_turn', return_value=fake_result):
                    h._turn(run, 'question', original)
                text_events = [payload for name, payload in run.events if name == 'text_delta']
                self.assertEqual(text_events, [expected])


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
            self.assertEqual(host._effective_locale('Wo ist der Bahnhof?', 'en'), 'de')
            self.assertEqual(host._effective_locale('Beijing', 'fr'), 'fr')
        with patch.dict(os.environ, PARTIAL_ENV, clear=True):
            self.assertEqual(host._effective_locale('東京駅でSuicaを買えますか？', 'en'), 'ja')
            self.assertEqual(host._effective_locale('Как доехать до метро?', 'en'), 'en')

    def test_dialogue_routes_locale_helpers(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(routes._message_locale('Привет', 'en'), 'en')
            self.assertTrue(routes._send_locale_allowed(json.dumps({'locale': 'zh'}).encode()))
            self.assertTrue(routes._send_locale_allowed(json.dumps({'locale': 'en'}).encode()))
            for locale in (*EXTRA_LOCALES, 'pt', 'ar', 'zh-Hant'):
                self.assertFalse(routes._send_locale_allowed(json.dumps({'locale': locale}).encode()), locale)
            self.assertEqual(routes._weather_ref_title('Beijing', 'fr'), 'Weather China · Current Beijing forecast (reference)')

        with patch.dict(os.environ, ALL_ENV, clear=True):
            self.assertEqual(routes._message_locale('Привет', 'en'), 'ru')
            self.assertEqual(routes._message_locale('こんにちは', 'en'), 'ja')
            for locale in SUPPORTED_LOCALES:
                self.assertTrue(routes._send_locale_allowed(json.dumps({'locale': locale}).encode()), locale)
            for bad in ('pt', 'ar', 'zh-Hant'):
                self.assertFalse(routes._send_locale_allowed(json.dumps({'locale': bad}).encode()), bad)
            self.assertTrue(routes._send_locale_allowed(b'not-json'))
            self.assertEqual(routes._weather_ref_title('Beijing', 'ja'), '中国天気網・Beijingの現在の予報（参考）')

        with patch.dict(os.environ, PARTIAL_ENV, clear=True):
            self.assertTrue(routes._send_locale_allowed(json.dumps({'locale': 'ja'}).encode()))
            self.assertFalse(routes._send_locale_allowed(json.dumps({'locale': 'fr'}).encode()))
            self.assertFalse(routes._send_locale_allowed(b'{"locale":"fr","locale":"en"}'))
            self.assertFalse(routes._send_locale_allowed(b'{"locale":"en","locale":"fr"}'))

    def test_send_route_auth_order_and_duplicate_keys(self):
        from types import SimpleNamespace
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from cj_message.auth_boundary import UserBusy
        from cj_message.domain import InvalidInput

        class FakeBoundary:
            def __init__(self, *, auth_exc=None, receive_exc=None):
                self.auth_exc = auth_exc
                self.receive_exc = receive_exc
                self.calls = []

            def _service(self, token):
                self.calls.append('service')
                if self.auth_exc is not None:
                    raise self.auth_exc
                return object()

            def receive_lio(self, token, raw, **kwargs):
                self.calls.append(('receive_lio', json.loads(raw.decode('utf-8')).get('locale')))
                if self.receive_exc is not None:
                    raise self.receive_exc
                return SimpleNamespace(message_id='m-1', conversation_id='lio-dialogue-' + '0' * 32)

        def make_client(boundary_obj):
            app = FastAPI()

            @app.middleware('http')
            async def req_id(request, call_next):
                request.state.request_id = '00000000-0000-0000-0000-000000000001'
                return await call_next(request)

            routes.register_lio_dialogue_routes(
                app, boundary_obj, lambda scope: None, None, prepare_scope=lambda *_: None,
            )
            return TestClient(app)

        headers = {'Authorization': 'Bearer tok-1', 'Content-Type': 'application/octet-stream'}
        fr_body = json.dumps({'version': 'LIO-message.1', 'message_id': 'm1', 'text': 'hi', 'locale': 'fr'}).encode()
        pt_body = json.dumps({'version': 'LIO-message.1', 'message_id': 'm1', 'text': 'hi', 'locale': 'pt'}).encode()
        dup_body_1 = b'{"version":"LIO-message.1","message_id":"m1","text":"hi","locale":"fr","locale":"en"}'
        dup_body_2 = b'{"version":"LIO-message.1","message_id":"m1","text":"hi","locale":"en","locale":"fr"}'

        from cj_auth.interfaces import AdmissionDecision, AdmissionReason, AdmissionStatus
        from cj_message.auth_boundary import AccessBlocked
        blocked_401_exc = AccessBlocked(AdmissionDecision(AdmissionStatus.DENIED, AdmissionReason.IDENTITY_INVALID), 'entry')
        blocked_403_exc = AccessBlocked(AdmissionDecision(AdmissionStatus.DENIED, AdmissionReason.NOT_CJ_MEMBER), 'entry')

        # Off mode: _send_locale_allowed is skipped completely, so auth/rate-limit errors are preserved verbatim.
        with patch.dict(os.environ, {SWITCH_7LANG: 'off'}, clear=True), \
                patch.object(routes, '_send_locale_allowed', side_effect=AssertionError('must not run when off')):
            for exc, expected_status in (
                (UserBusy(5), 503),
                (InvalidInput('bad'), 400),
                (blocked_401_exc, 401),
                (blocked_403_exc, 403),
            ):
                b = FakeBoundary(receive_exc=exc)
                r = make_client(b).post('/v1/lio/messages', content=fr_body, headers=headers)
                self.assertEqual(r.status_code, expected_status)
                self.assertEqual(b.calls, [('receive_lio', 'fr')])

        # On mode: auth runs ahead of locale/duplicate-key rejection; duplicate keys fail closed with 400.
        with patch.dict(os.environ, ALL_ENV, clear=True):
            b_auth = FakeBoundary(auth_exc=blocked_401_exc)
            r_auth = make_client(b_auth).post('/v1/lio/messages', content=pt_body, headers=headers)
            self.assertEqual(r_auth.status_code, 401)
            self.assertEqual(b_auth.calls, ['service'])

            b_dup = FakeBoundary()
            client_dup = make_client(b_dup)
            for payload in (dup_body_1, dup_body_2, pt_body):
                r = client_dup.post('/v1/lio/messages', content=payload, headers=headers)
                self.assertEqual(r.status_code, 400)
                self.assertEqual(r.json(), {'failure': 'unavailable'})
            self.assertEqual(b_dup.calls, ['service', 'service', 'service'])

    def test_real_parse_and_v2_v4_routes_end_to_end_without_mocking_receive_lio(self):
        from types import SimpleNamespace
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from cj_auth.interfaces import AdmissionDecision, AdmissionReason, AdmissionStatus
        from cj_message.auth_boundary import AccessBlocked
        from cj_message.demo_dialogue import (
            DialogueMessage, LIO_VERSION, LIO_VERSION_V2, LIO_VERSION_V3, LIO_VERSION_V4, MESSAGE_VERSION,
        )
        from cj_message.domain import InvalidInput
        from cj_api import lio_exploration_routes as exploration_routes

        class RealParseBoundary:
            def __init__(self, *, auth_exc=None):
                self.auth_exc = auth_exc
                self.parsed = []

            def _service(self, token):
                if self.auth_exc is not None:
                    raise self.auth_exc
                return object()

            def receive_lio(self, token, raw, *, prepare_scope, version=LIO_VERSION, muted=()):
                if self.auth_exc is not None:
                    raise self.auth_exc
                parsed = DialogueMessage.parse(raw, version=version)
                self.parsed.append((version, parsed.locale))
                return SimpleNamespace(message_id=parsed.id, conversation_id='lio-dialogue-' + '0' * 32)

        def make_client(boundary_obj):
            app = FastAPI()

            @app.middleware('http')
            async def req_id(request, call_next):
                request.state.request_id = '00000000-0000-0000-0000-000000000002'
                return await call_next(request)

            routes.register_lio_dialogue_routes(
                app, boundary_obj, lambda scope: None, None, prepare_scope=lambda *_: None,
            )
            exploration_routes.register_lio_exploration_routes(
                app, boundary_obj, lambda scope: None, None, None, prepare_scope=lambda *_: None,
            )
            return TestClient(app)

        headers = {'Authorization': 'Bearer tok-real', 'Content-Type': 'application/octet-stream'}

        def body(version, locale, mid='m-real'):
            return json.dumps({'version': version, 'message_id': mid, 'text': 'Bonjour', 'locale': locale}).encode()

        # Direct DialogueMessage.parse() check for all versions and modes.
        with patch.dict(os.environ, {SWITCH_7LANG: 'off'}, clear=True):
            for ver in (MESSAGE_VERSION, LIO_VERSION, LIO_VERSION_V2, LIO_VERSION_V3, LIO_VERSION_V4):
                for ok_loc in ('zh', 'en'):
                    self.assertEqual(DialogueMessage.parse(body(ver, ok_loc), version=ver).locale, ok_loc)
                for bad_loc in (*EXTRA_LOCALES, 'de', 'ar', 'zh-Hant', ['fr'], None):
                    with self.assertRaises(InvalidInput, msg=(ver, bad_loc)):
                        DialogueMessage.parse(body(ver, bad_loc), version=ver)

        with patch.dict(os.environ, ALL_ENV, clear=True):
            # Legacy DEMO-dialogue-message.1 stays strictly ('zh', 'en').
            with self.assertRaises(InvalidInput):
                DialogueMessage.parse(body(MESSAGE_VERSION, 'fr'), version=MESSAGE_VERSION)
            for ver in (LIO_VERSION, LIO_VERSION_V2, LIO_VERSION_V3, LIO_VERSION_V4):
                for ok_loc in SUPPORTED_LOCALES:
                    self.assertEqual(DialogueMessage.parse(body(ver, ok_loc), version=ver).locale, ok_loc)
                for bad_loc in ('pt', 'ar', 'zh-Hant', ['fr'], 123, None):
                    with self.assertRaises(InvalidInput, msg=(ver, bad_loc)):
                        DialogueMessage.parse(body(ver, bad_loc), version=ver)

        # Off mode: /v2 and /v4 accept zh/en and reject fr with 400.
        with patch.dict(os.environ, {SWITCH_7LANG: 'off'}, clear=True):
            client = make_client(RealParseBoundary())
            for path, ver in (('/v2/lio/messages', LIO_VERSION_V2), ('/v4/lio/messages', LIO_VERSION_V4)):
                self.assertEqual(client.post(path, content=body(ver, 'zh'), headers=headers).status_code, 200)
                self.assertEqual(client.post(path, content=body(ver, 'en'), headers=headers).status_code, 200)
                self.assertEqual(client.post(path, content=body(ver, 'fr'), headers=headers).status_code, 400)

        # On mode (all 8 locales): /v2 and /v4 accept all 8, reject unsupported/duplicate keys, keep 401 first.
        with patch.dict(os.environ, ALL_ENV, clear=True):
            boundary_obj = RealParseBoundary()
            client = make_client(boundary_obj)
            for path, ver in (('/v2/lio/messages', LIO_VERSION_V2), ('/v4/lio/messages', LIO_VERSION_V4)):
                for loc in SUPPORTED_LOCALES:
                    resp = client.post(path, content=body(ver, loc, f'm-{loc}'), headers=headers)
                    self.assertEqual(resp.status_code, 200, (path, loc, resp.text))
                for bad_loc in ('pt', 'ar', 'zh-Hant', ['fr']):
                    resp = client.post(path, content=body(ver, bad_loc), headers=headers)
                    self.assertEqual(resp.status_code, 400, (path, bad_loc))
                dup = (f'{{"version":"{ver}","message_id":"m-dup","text":"hi",'
                       '"locale":"en","locale":"fr"}').encode()
                self.assertEqual(client.post(path, content=dup, headers=headers).status_code, 400)
            self.assertEqual(len(boundary_obj.parsed), 16)

            blocked_401 = AccessBlocked(AdmissionDecision(AdmissionStatus.DENIED, AdmissionReason.IDENTITY_INVALID), 'entry')
            auth_client = make_client(RealParseBoundary(auth_exc=blocked_401))
            for path, ver in (('/v2/lio/messages', LIO_VERSION_V2), ('/v4/lio/messages', LIO_VERSION_V4)):
                self.assertEqual(auth_client.post(path, content=body(ver, 'pt'), headers=headers).status_code, 401)

        # Partial enabled subset: ja allowed, fr rejected on /v2 and /v4.
        with patch.dict(os.environ, PARTIAL_ENV, clear=True):
            client = make_client(RealParseBoundary())
            for path, ver in (('/v2/lio/messages', LIO_VERSION_V2), ('/v4/lio/messages', LIO_VERSION_V4)):
                self.assertEqual(client.post(path, content=body(ver, 'ja'), headers=headers).status_code, 200)
                self.assertEqual(client.post(path, content=body(ver, 'fr'), headers=headers).status_code, 400)

    def test_memory_prose_and_pivot_safety_switches_wired_in_harness(self):
        from cj_api.lio_memory_prose import MemoryItem, SWITCH as PROSE_SWITCH
        from cj_api.i18n_locales import SWITCH_PIVOT_SAFETY
        from cj_api.lio_harness import gate as harness_gate

        item = MemoryItem('src-1', 1, 'travel.pace', 'slow mornings')
        req_fr = TurnRequest('run-p1', 'scope-p1', 'msg-p1', 'Where should I eat?', 'fr', DAY)

        with patch.dict(os.environ, {**ALL_ENV, PROSE_SWITCH: 'off'}, clear=True):
            res_off = turn.handle_turn(req_fr, ports(['Try dumplings.'], state=TurnState(memory='given', memory_items=(item,))))
            self.assertNotIn('slow mornings', str(res_off.trace.get('sections', ())))

        with patch.dict(os.environ, {**ALL_ENV, PROSE_SWITCH: 'on'}, clear=True):
            res_on = turn.handle_turn(req_fr, ports(['Try dumplings.'], state=TurnState(memory='given', memory_items=(item,))))
            self.assertIn('slow mornings', res_on.trace['sections'][2]['text'])

            # Strict fail-closed allowlist: only state.memory == 'given' may invoke render_memory_prose.
            for mem_state in ('', 'not_granted', 'withheld', 'unavailable', 'empty'):
                with self.subTest(memory_state=mem_state), patch(
                    'cj_api.lio_memory_prose.render_memory_prose',
                    side_effect=AssertionError('render_memory_prose must not run'),
                ):
                    if mem_state == 'unavailable':
                        # MEMORY_LINES lacks 'unavailable'; verify it fails closed there without rendering prose.
                        with self.assertRaises(KeyError):
                            turn.handle_turn(
                                req_fr,
                                ports(['Try dumplings.'], state=TurnState(memory=mem_state, memory_items=(item,))),
                            )
                    else:
                        res_blocked = turn.handle_turn(
                            req_fr,
                            ports(['Try dumplings.'], state=TurnState(memory=mem_state, memory_items=(item,))),
                        )
                        self.assertNotIn('slow mornings', str(res_blocked.trace.get('sections', ())))

            # Inactive, unconfirmed, inferred, and sensitive items must never leak into prose sections.
            excluded_items = (
                MemoryItem('src-inactive', 1, 'travel.pace', 'secret inactive', active=False),
                MemoryItem('src-unconf', 1, 'travel.pace', 'secret unconfirmed', confirmed=False),
                MemoryItem('src-inferred', 1, 'travel.pace', 'secret inferred', origin='inferred', confirmed=True),
                MemoryItem('src-sens-health', 1, 'health.note', 'I have diabetes'),
                MemoryItem('src-sens-religion', 1, 'diet.rule', 'I am Muslim'),
            )
            res_filtered = turn.handle_turn(
                req_fr,
                ports(['Try dumplings.'], state=TurnState(memory='given', memory_items=excluded_items)),
            )
            filtered_text = str(res_filtered.trace.get('sections', ()))
            for leaked in ('secret inactive', 'secret unconfirmed', 'secret inferred', 'diabetes', 'Muslim'):
                self.assertNotIn(leaked, filtered_text)

        emg_req = TurnRequest('run-pv', 'scope-pv', 'msg-pv', 'Appelez une ambulance vite!', 'fr', DAY)
        for mode in ('off', 'observe', 'on'):
            with self.subTest(pivot_mode=mode), patch.dict(os.environ, {**ALL_ENV, SWITCH_PIVOT_SAFETY: mode}, clear=True):
                if mode == 'off':
                    res = turn.handle_turn(emg_req, ports(['Stay calm.']))
                    self.assertNotIn('pivot_safety', res.trace)
                else:
                    with self.assertLogs('cj_usage.audit', level='INFO') as logs:
                        res = turn.handle_turn(emg_req, ports(['Stay calm.']))
                    self.assertEqual(res.trace.get('pivot_safety'), mode)
                    self.assertTrue(any(f'I18N_PIVOT_SAFETY mode={mode} locale=fr' in line for line in logs.output))
                    self.assertFalse(any('Appelez une ambulance' in line for line in logs.output))
                self.assertIn('120', res.reply.text)
                self.assertEqual(harness_gate._pivot_locale('fr'), 'en')

    def test_provider_tool_turn_schema_supports_7_locales(self):
        from types import SimpleNamespace
        from cj_agent.provider import _m4_compact_turn_function, _m4_native_answer_format, _m4_turn_function
        from cj_api.local_tools import LocalTools
        tools = [{'function': {'name': 'fact', 'description': 'd', 'parameters': {'type': 'object', 'properties': {}}}}]

        with patch.dict(os.environ, {SWITCH_7LANG: 'off'}, clear=True):
            self.assertEqual(_m4_native_answer_format('fr')['json_schema']['schema']['required'], ['zh', 'en'])

        with patch.dict(os.environ, ALL_ENV, clear=True):
            self.assertEqual(_m4_native_answer_format('zh')['json_schema']['schema']['required'], ['zh', 'en'])
            self.assertEqual(_m4_native_answer_format('en')['json_schema']['schema']['required'], ['zh', 'en'])
            for loc in EXTRA_LOCALES:
                fmt = _m4_native_answer_format(loc)['json_schema']['schema']
                self.assertEqual(fmt['required'], [loc])
                self.assertEqual(list(fmt['properties']), [loc])
                fn_schema = _m4_turn_function(tools, True, loc)['function']['parameters']['properties']['answer']
                self.assertEqual(fn_schema['required'], [loc])
                compact_schema = _m4_compact_turn_function(tools, True, loc)['function']['parameters']['properties']['answer']
                self.assertEqual(compact_schema['required'], [loc])
            self.assertEqual(_m4_native_answer_format('pt')['json_schema']['schema']['required'], ['zh', 'en'])

            # LocalTools forwards locale= to parse_turn and emits localized answer text.
            local = LocalTools()
            fr_raw = json.dumps({'version': 'MODEL-tool-turn.1', 'kind': 'answer', 'answer': {'fr': 'Bonjour'}, 'calls': []})
            fake_worker = SimpleNamespace(
                provider=None,
                _registered_stream=lambda *args, **kwargs: iter([fr_raw]),
            )
            frames = list(local.answer(fake_worker, SimpleNamespace(run_id='r-loc'), [{'role': 'user', 'content': 'hi'}], lio_locale='fr'))
            self.assertEqual(json.loads(frames[0])['text_en'], 'Bonjour')

            # RealTools forwards ModelInput.lio_locale and returns the localized answer.
            from test_m4_real_services import KEY, Boundaries, sse
            from cj_api.local_app import ISSUER, scope_for
            from cj_api.real_services import RealServices, RealTools
            fixture = Boundaries('test_native_tool_and_original_receipt')
            fixture.setUp()
            self.addCleanup(fixture.tearDown)
            provider = fixture.provider(sse())
            subject = 'm4-synthetic-one'
            subjects = frozenset({subject})
            real = RealTools(RealServices(provider, KEY, subjects, demo_subjects=subjects, national_subjects=subjects))
            seen_locales = []

            class RealWorker:
                lio_planning = None
                def _model_history(self, *args, **kwargs): pass
                def _registered_stream(self, original, key, registration, argument, **kwargs):
                    seen_locales.append(argument.lio_locale)
                    yield fr_raw

            rw = RealWorker()
            rw.provider = provider
            out = list(real.answer(rw, SimpleNamespace(scope=scope_for(ISSUER, subject), run_id='r-real-fr'),
                                   [{'role': 'user', 'content': 'Bonjour'}], lio_locale='fr'))
            self.assertEqual(seen_locales, ['fr'])
            self.assertEqual(''.join(out), 'Bonjour')

        with patch.dict(os.environ, PARTIAL_ENV, clear=True):
            self.assertEqual(_m4_native_answer_format('ja')['json_schema']['schema']['required'], ['ja'])
            self.assertEqual(_m4_native_answer_format('fr')['json_schema']['schema']['required'], ['zh', 'en'])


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

            # Traditional bilingual {'zh', 'en'} remains accepted with explicit locale.
            both_for_ko = parse_turn(self._raw({'zh': '你好', 'en': 'Hello'}), {'place'}, locale='ko')
            self.assertEqual((both_for_ko.answer_zh, both_for_ko.answer_en), ('你好', 'Hello'))
            self.assertEqual(both_for_ko.answer_for('ko'), 'Hello')

            for bad, req_loc in (
                ({'ja': 'こんにちは'}, None),                       # locale=None requires {'zh', 'en'}
                ({'fr': 'Bonjour'}, None),                         # disabled locale
                ({'de': 'Hallo'}, None),                           # unsupported locale
                ({}, None),                                        # empty
                ({'ja': '   '}, 'ja'),                             # whitespace
                ({'zh': '你好', 'ko': '안녕하세요'}, None),          # partial without en
                ({'zh': 'a', 'en': 'b', 'ko': 'c'}, 'ko'),         # mixed 3-key rejected
                ({'zh': 'a', 'en': 'b', 'ko': 'c'}, None),         # mixed 3-key rejected
                ({'zh': 'a', 'ko': 'b'}, 'ko'),                    # mixed 2-key rejected
                ({'ja': 'a', 'ko': 'b'}, 'ja'),                    # mixed 2-key rejected
                ({'ja': 'こんにちは'}, 'ko'),                        # missing requested locale
                ({'en': 'Hello'}, 'fr'),                           # disabled explicit locale
                ({'en': 'Hello'}, 'de'),                           # unsupported explicit locale
                ({'en': 'Hello'}, 'zh-Hant'),                      # unsupported subtag
                ({'zh': '你好', 'en': 'Hello', 'extra': 'x'}, None),
            ):
                with self.subTest(bad=bad, req_loc=req_loc), self.assertRaises(ValueError):
                    parse_turn(self._raw(bad), {'place'}, locale=req_loc)

            with self.assertRaises(ValueError):
                parse_turn(self._raw({'ja': 'こんにちは'}, calls=[{'name': 'place', 'arguments': {}}]), {'place'}, locale='ja')

        with patch.dict(os.environ, ALL_ENV, clear=True):
            # BCP-47 tags normalize to canonical enabled code (fr-CA -> fr).
            fr = parse_turn(self._raw({'fr': 'Bonjour'}), {'place'}, locale='fr-CA')
            self.assertEqual(fr.answer_for('fr'), 'Bonjour')
            self.assertIsNone(fr.answer_zh)
            self.assertIsNone(fr.answer_en)
            with self.assertRaises(ValueError):
                parse_turn(self._raw({'fr': 'a', 'es': 'b'}), {'place'}, locale='fr-CA')
            with self.assertRaises(ValueError):
                parse_turn(self._raw({'zh': 'a', 'en': 'b', 'fr': 'c'}), {'place'}, locale='fr')
            with self.assertRaises(ValueError):
                parse_turn(self._raw({'fr': 'Bonjour'}), {'place'}, locale=None)

        legacy = ToolTurn('中文', 'English', ())
        self.assertEqual(legacy.answer_for('zh'), '中文')
        self.assertEqual(legacy.answer_for('ja'), 'English')


if __name__ == '__main__':
    unittest.main()
