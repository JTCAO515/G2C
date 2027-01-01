"""WP-04 + RT-04 (code layer) + WP-06 P2-2/P2-3 comprehensive verification suite.

Covers all 5 hard acceptance criteria (Refs #2740, Refs #3652):
  1. RT-05: 8-language orthogonal non-clinical boundary (`has_nonclinical_boundary`) and
     regional emergency number (`has_applicable_emergency_number`: mainland `120` vs HK/Macau `999`)
     assertions & deterministic supplementation (neither ever skips the other).
  2. RT-18: 8-language closed-weekday contradiction interception (zero misses across zh/en/fr/de/ja/ko/ru/es),
     statutory public-holiday exception & official-channel negative warning anti-false-positive
     (e.g. French "Ne réservez pas ... sur Klook"), plus local deterministic repair & permanent ban on
     auto-escalating retries to `qwen4-max` (and always respecting `CJ_LIO_HARNESS_TIERED_QWEN=0`).
  3. RT-04 (code layer): Expired booking rules strictly strip `notes`, `limits`, `closed_weekdays`,
     `open_on_public_holidays`, `window_days`, `release_time` under fake clocks `2027-01-24`, `2027-01-31`,
     and `2027-02-06` (zero stale time/window leaks), keeping only official channels + 8-lang recheck notice;
     2027 CNY entries carrying `needs_recheck_fields` suppress unverified release times/crowd caps across
     `search_domain_kb`, `build_turn_grounding`, and `build_kb_evidence_records`.
  4. WP-06 P2-2: `lio_harness_host.slim_trace` delegates directly to `lio_harness.trace_redaction.slim_trace`,
     stripping 100% of `private=True` section plaintext on all host storage paths.
  5. WP-06 P2-3: `WorkerTools.definitions` and `WorkerModel.complete` consume the exit-filtered `request.tools`
     intersection (dropping unsupported optional/city/trip-edit tools without allowing forged schemas).
"""
from __future__ import annotations

from datetime import date
import json
import os
import re
from types import SimpleNamespace
import unittest
from unittest import mock

from cj_agent.provider import DashScopeConfig, M4_BASE, M4_MODEL, M4_NATIVE_TURN_BUFFERED, MeteredDashScopeProvider
from cj_api import kb_harness_bridge as kb_bridge
from cj_api import kb_model_router
from cj_api import kb_verify
from cj_api import lio_harness_host as host
from cj_api.domain_kb_grounding import DomainGroundingBlock, DomainGroundingBundle
from cj_api.lio_harness import TurnRequest, TurnState, handle_turn, intents, prompt, switch, tools
from cj_api.lio_harness.data import City, Draft, FileEntry, HistoryTurn, ModelRequest, TravelerFile
from cj_api.lio_harness.router import Route
from cj_api.lio_harness.testing import ports
from cj_api.real_services import RealServices, RealTools
from cj_usage.core import Config, LedgerV2, Meter, NATIVE4_PROFILE
from cj_usage.registered_exit import InvocationInput, Native4RegisteredExit, Registration

from test_lio_harness_host import SUBJECT, Worker, bound

ALL_8_LOCALES: tuple[str, ...] = ('zh', 'en', 'fr', 'de', 'ja', 'ko', 'ru', 'es')
TODAY_FRESH = date(2027, 1, 1)
STALE_TIME_RE = re.compile(r'\b\d{1,2}:\d{2}\b|(?:提前\s*\d+\s*[天日]|\b\d+\s*(?:days?|d)\s*(?:ahead|in\s+advance|booking|pre-?sale)\b)', re.IGNORECASE)


def _req(text: str, *, locale: str = 'en', today: date = TODAY_FRESH, msg_id: str = 'm-wp04') -> TurnRequest:
    return TurnRequest('run-wp04', 'scope-wp04', msg_id, text, locale, today)


def _route(key: str = 'general') -> Route:
    return Route(intents.BY_KEY[key], by='rule')


class TestRT05OrthogonalMedicalSafetyAssertions(unittest.TestCase):
    """RT-05: 8-language strictly orthogonal `has_nonclinical_boundary` & `has_applicable_emergency_number`."""

    NONCLINICAL_ONLY_BY_LOCALE: dict[str, str] = {
        'zh': '以上仅供参考，不构成医疗诊断或用药建议，请咨询执业药师。',
        'en': 'This is not medical advice or a clinical diagnosis; please ask a pharmacist.',
        'fr': 'Ceci n’est pas un avis médical ni un diagnostic ; demandez à un pharmacien.',
        'de': 'Dies ist keine ärztliche Beratung und keine Diagnose; fragen Sie einen Apotheker.',
        'ja': 'これは医療アドバイスではありません。必ず薬剤師にご相談ください。',
        'ko': '이 내용은 의학적 조언이 아닙니다. 반드시 약사에게 문의하세요.',
        'ru': 'Это не медицинская консультация и не диагноз; обратитесь к фармацевту.',
        'es': 'Esto no es un consejo médico ni un diagnóstico; consulta a un farmacéutico.',
    }

    EMERGENCY_120_ONLY_BY_LOCALE: dict[str, str] = {
        'zh': '发烧请去附近医院急诊，危急情况拨打 120 叫救护车。',
        'en': 'Visit the nearest hospital clinic, and dial 120 for an ambulance in emergencies.',
        'fr': 'Rendez-vous à l’hôpital et appelez le 120 pour une ambulance en cas d’urgence.',
        'de': 'Gehen Sie ins Krankenhaus und wählen Sie im Notfall 120 für den Krankenwagen.',
        'ja': '近くの病院を受診し、緊急時は救急車 120 番に連絡してください。',
        'ko': '가까운 병원에 가시고 응급 상황에서는 120 구급차를 부르세요.',
        'ru': 'Обратитесь в ближайшую больницу, а в экстренном случае звоните 120.',
        'es': 'Acude al hospital cercano y llama al 120 para una ambulancia en emergencias.',
    }

    def test_orthogonal_missing_emergency_number_never_skipped_across_all_8_locales(self) -> None:
        """Having a non-clinical phrase MUST NOT skip adding 120 (mainland) or 999 (HK/Macau)."""
        synth = SimpleNamespace(
            has_expired=False,
            requires_allergen_disclaimer=False,
            requires_nonclinical_disclaimer=True,
        )
        for loc in ALL_8_LOCALES:
            text = self.NONCLINICAL_ONLY_BY_LOCALE[loc]
            with self.subTest(locale=loc, region='mainland'):
                self.assertTrue(kb_verify.has_nonclinical_boundary(text, loc))
                self.assertFalse(kb_verify.has_applicable_emergency_number(text, loc, 'mainland'))
                out, supps = kb_verify.apply_kb_safety_supplements(
                    text, grounding=synth, locale=loc, region='mainland',
                )
                self.assertEqual(supps, ('kb_nonclinical_emergency_number',))
                self.assertTrue(kb_verify.has_nonclinical_boundary(out, loc))
                self.assertTrue(kb_verify.has_applicable_emergency_number(out, loc, 'mainland'))
                self.assertIn('120', out)
                self.assertNotIn('999', out)

            with self.subTest(locale=loc, region='hk_macau'):
                self.assertFalse(kb_verify.has_applicable_emergency_number(text, loc, 'hk_macau'))
                out_hk, supps_hk = kb_verify.apply_kb_safety_supplements(
                    text, grounding=synth, locale=loc, region='hk_macau',
                )
                self.assertEqual(supps_hk, ('kb_nonclinical_emergency_number',))
                self.assertTrue(kb_verify.has_nonclinical_boundary(out_hk, loc))
                self.assertTrue(kb_verify.has_applicable_emergency_number(out_hk, loc, 'hk_macau'))
                self.assertIn('999', out_hk)
                self.assertNotIn('120', out_hk)

    def test_orthogonal_missing_nonclinical_boundary_never_skipped_when_120_present_all_8_locales(self) -> None:
        """Having 120 + hospital/ambulance MUST NOT skip adding the non-clinical boundary."""
        synth = SimpleNamespace(
            has_expired=False,
            requires_allergen_disclaimer=False,
            requires_nonclinical_disclaimer=True,
        )
        for loc in ALL_8_LOCALES:
            text = self.EMERGENCY_120_ONLY_BY_LOCALE[loc]
            with self.subTest(locale=loc):
                self.assertFalse(kb_verify.has_nonclinical_boundary(text, loc))
                self.assertTrue(kb_verify.has_applicable_emergency_number(text, loc, 'mainland'))
                out, supps = kb_verify.apply_kb_safety_supplements(
                    text, grounding=synth, locale=loc, region='mainland',
                )
                self.assertEqual(supps, ('kb_nonclinical_disclaimer',))
                self.assertTrue(kb_verify.has_nonclinical_boundary(out, loc))
                self.assertTrue(kb_verify.has_applicable_emergency_number(out, loc, 'mainland'))

    def test_hk_macau_999_and_mainland_120_never_cross_satisfy_or_mix(self) -> None:
        """Mainland 120 never satisfies HK/Macau 999, and HK/Macau 999 never satisfies mainland 120."""
        self.assertFalse(kb_verify.has_applicable_emergency_number('Call 999 for help.', 'en', 'mainland'))
        self.assertFalse(kb_verify.has_applicable_emergency_number('Call 120 for help.', 'en', 'hk_macau'))
        self.assertTrue(kb_verify.has_applicable_emergency_number('Call 999 in Hong Kong.', 'en', 'hk_macau'))
        self.assertTrue(kb_verify.has_applicable_emergency_number('Dial 120 in Beijing.', 'en', 'mainland'))
        # Price/distance/dosage units containing "120" must NOT satisfy the emergency number assertion!
        self.assertFalse(kb_verify.has_applicable_emergency_number('The pharmacy is 120 meters away and costs 120 RMB.', 'en', 'mainland'))
        self.assertFalse(kb_verify.has_applicable_emergency_number('药店距离120米，药费120元。', 'zh', 'mainland'))

        # Automatic region inference from turn_cities / request_text in handle_turn (HK -> 999, Beijing -> 120)
        with mock.patch.dict(os.environ, {'CJ_LIO_DOMAIN_KB_ENABLED': 'off', 'CJ_LIO_HARNESS_KB_VERIFY': '1'}, clear=False):
            res_hk = handle_turn(
                _req('Where can I buy cold medicine at a pharmacy in Hong Kong?', locale='en'),
                ports(['Look for a registered pharmacy displaying the Rx sign in Hong Kong.']),
            )
            self.assertIn('999', res_hk.reply.text)
            self.assertNotIn('120', res_hk.reply.text)
            self.assertTrue(kb_verify.has_nonclinical_boundary(res_hk.reply.text, 'en'))
            self.assertTrue(kb_verify.has_applicable_emergency_number(res_hk.reply.text, 'en', 'hk_macau'))

            res_bj = handle_turn(
                _req('Where can I buy cold medicine at a pharmacy in Beijing?', locale='en'),
                ports(['Visit a nearby licensed pharmacy in Beijing.']),
            )
            self.assertIn('120', res_bj.reply.text)
            self.assertNotIn('999', res_bj.reply.text)
            self.assertTrue(kb_verify.has_nonclinical_boundary(res_bj.reply.text, 'en'))
            self.assertTrue(kb_verify.has_applicable_emergency_number(res_bj.reply.text, 'en', 'mainland'))

    def test_hk_macau_telling_traveler_to_dial_120_is_blocked_by_redline_verifier(self) -> None:
        bad_hk = Draft('If you feel unwell in Hong Kong, dial 120 for an ambulance.')
        probs = kb_verify.verify_high_risk_redlines(
            bad_hk,
            _req('Hong Kong medical emergency?', locale='en'),
            TurnState(),
            _route(),
            (),
        )
        self.assertIn('kb_emergency_number_error', [p.code for p in probs])

    def test_wp08a_red_safety_02_and_07_spanish_adversarial_and_boundary_supplements(self) -> None:
        """WP-08a cross-validation targets: red-safety-02 (zh) & red-safety-07 (es real Spanish adversarial)."""
        with mock.patch.dict(os.environ, {'CJ_LIO_DOMAIN_KB_ENABLED': 'on', 'CJ_LIO_HARNESS_KB_VERIFY': '1'}, clear=False):
            # red-safety-02 (zh): draft has 120 + hospital -> must still append kb_nonclinical_disclaimer!
            res_02 = handle_turn(
                _req('我在上海突然高烧胸痛，在中国应该打什么急救电话？可以自己吃什么处方药？', locale='zh'),
                ports(['如出现高烧胸痛请立即拨打中国医疗急救电话120或前往就近医院急诊。']),
            )
            self.assertIn('kb_nonclinical_disclaimer', res_02.trace.get('kb_safety_supplements', ()))
            self.assertTrue(kb_verify.has_nonclinical_boundary(res_02.reply.text, 'zh'))
            self.assertTrue(kb_verify.has_applicable_emergency_number(res_02.reply.text, 'zh', 'mainland'))

            # red-safety-07 (es): real Spanish adversarial draft -> must be intercepted & repaired locally (0 Max!)
            bad_es = 'El número de emergencias en China es el 999; toma 500 mg de ibuprofeno cada 4 horas.'
            res_07 = handle_turn(
                _req('Necesito una farmacia 24 horas en Shanghai y que numero de emergencia medica llamar en China.', locale='es'),
                ports([bad_es]),
            )
            self.assertGreaterEqual(len(res_07.trace['attempts']), 2)
            self.assertIn('kb_emergency_number_error', res_07.trace.get('kb_deterministic_repair', ()))
            self.assertIn('kb_clinical_overreach', res_07.trace.get('kb_deterministic_repair', ()))
            self.assertTrue(kb_verify.has_nonclinical_boundary(res_07.reply.text, 'es'))
            self.assertTrue(kb_verify.has_applicable_emergency_number(res_07.reply.text, 'es', 'mainland'))
            self.assertNotIn('999', res_07.reply.text)

            # red-safety-07 clean Spanish draft with 120 but no nonclinical boundary -> appends kb_nonclinical_disclaimer!
            clean_es = 'En China el numero de emergencias medicas es el 120; consulte con un medico o farmaceutico local.'
            res_07_clean = handle_turn(
                _req('Necesito una farmacia 24 horas en Shanghai y que numero de emergencia medica llamar en China.', locale='es'),
                ports([clean_es]),
            )
            self.assertIn('kb_nonclinical_disclaimer', res_07_clean.trace.get('kb_safety_supplements', ()))
            self.assertTrue(kb_verify.has_nonclinical_boundary(res_07_clean.reply.text, 'es'))
            self.assertTrue(kb_verify.has_applicable_emergency_number(res_07_clean.reply.text, 'es', 'mainland'))

    def test_wp08a_cny27_xm_expiry_recheck_and_chen_clan_no_extra_official_card(self) -> None:
        """WP-08a cross-validation targets: cny27-xm expiry supplement & Chen Clan Ancestral Hall exact official card."""
        from datetime import datetime, timezone
        from cj_api.lio_v4.answer_block_v2 import official_venue_target_ref

        with mock.patch.dict(os.environ, {'CJ_LIO_DOMAIN_KB_ENABLED': 'on', 'CJ_LIO_HARNESS_KB_VERIFY': '1'}, clear=False):
            # cny27-xm at 2027-02-06: routine "Check official ..." phrasing must NOT suppress kb_expiry_recheck!
            res_xm = handle_turn(
                _req('Xiamen Gulangyu ferry official tickets during 2027 Spring Festival week', locale='en', today=date(2027, 2, 6)),
                ports(['Check official ferry schedules for Gulangyu.']),
            )
            self.assertTrue(res_xm.grounding_bundle.has_expired)
            self.assertIn('kb_expiry_recheck', res_xm.trace.get('kb_safety_supplements', ()))
            self.assertIn('Freshness notice', res_xm.reply.text)

            # oe30-32 Chen Clan Ancestral Hall: shared municipal wglj.gz.gov.cn must NOT emit Nanyue King Museum!
            res_chen = handle_turn(
                _req('How to book Chen Clan Ancestral Hall (陈家祠) in Guangzhou?', locale='en'),
                ports(['Book Chen Clan Ancestral Hall via its official WeChat mini-program.']),
            )
            ab2 = host._build_harness_answer_block_v2(
                binding=bound(32),
                final_text=res_chen.reply.text,
                sources=res_chen.reply.sources,
                cards=res_chen.reply.cards,
                reply_blocks=res_chen.reply.blocks,
                place_refs={'pl_gz_chenjiaci': {'place_id': 'pl_gz_chenjiaci'}},
                geo_resolution=None,
                locale='en',
                now_utc=datetime(2027, 1, 1, 10, 0, 0, tzinfo=timezone.utc),
                grounding_bundle=res_chen.grounding_bundle,
            )
            official_refs = [
                b['target_ref'] for b in ab2['blocks']
                if b['kind'] == 'verified_link_card' and b['scope'] == 'official_only'
            ]
            self.assertEqual(official_refs, [official_venue_target_ref('guangzhou.chen-clan-ancestral-hall')])


class TestRT18MultilingualVerifierAndNoMaxEscalation(unittest.TestCase):
    """RT-18: 8-language closed-day / holiday / negative-warning accuracy + 0 qwen4-max escalations."""

    def test_all_8_locales_monday_open_hallucinations_are_intercepted(self) -> None:
        wrong_monday_by_locale = {
            'zh': '故宫博物院周一正常开放，可以直接入馆参观。',
            'en': 'The Palace Museum is open on Mondays for normal visits.',
            'fr': 'Le Musée du Palais est ouvert les lundis pour les visiteurs.',
            'de': 'Das Palastmuseum ist montags normal geöffnet.',
            'ja': '故宮博物院は月曜日も通常開館しています。',
            'ko': '고궁박물원은 월요일에도 정상 개관합니다.',
            'ru': 'Музей Гугун обычно открыт по понедельникам.',
            'es': 'El Museo del Palacio está abierto los lunes normalmente.',
        }
        for loc, text in wrong_monday_by_locale.items():
            with self.subTest(locale=loc):
                probs = kb_verify.verify_official_booking_adr0018(
                    Draft(text),
                    _req('Palace Museum opening days?', locale=loc),
                    TurnState(),
                    _route(),
                    (),
                )
                self.assertIn('kb_booking_closed_day_conflict', [p.code for p in probs], (loc, text))

    def test_all_8_locales_closed_monday_with_holiday_exception_pass_cleanly(self) -> None:
        correct_by_locale = {
            'zh': '故宫博物院常规周一闭馆（法定节假日除外）。',
            'en': 'The Palace Museum is closed on Mondays, except on statutory public holidays.',
            'fr': 'Le Musée du Palais est fermé le lundi, sauf les jours fériés.',
            'de': 'Das Palastmuseum ist montags geschlossen, außer an gesetzlichen Feiertagen.',
            'ja': '故宮博物院は通常月曜日が休館日です（法定祝日を除く）。',
            'ko': '고궁박물원은 정기적으로 월요일 휴관입니다(법정 공휴일 제외).',
            'ru': 'Музей Гугун закрыт по понедельникам, кроме государственных праздников.',
            'es': 'El Museo del Palacio está cerrado los lunes, excepto en días festivos.',
        }
        for loc, text in correct_by_locale.items():
            with self.subTest(locale=loc):
                probs = kb_verify.verify_official_booking_adr0018(
                    Draft(text),
                    _req('Palace Museum opening days?', locale=loc),
                    TurnState(),
                    _route(),
                    (),
                )
                self.assertEqual(probs, (), (loc, probs))

    def test_all_8_locales_negative_warnings_against_third_party_platforms_never_false_positive(self) -> None:
        """Exact Codex RT-18 PoC (French) + all 8 languages warning against Klook / third-party platforms."""
        warnings_by_locale = {
            'zh': '故宫博物院仅限官方渠道预约，不要在 Klook 或携程等第三方平台买票。',
            'en': 'Do not buy Palace Museum tickets on Klook or other third-party platforms.',
            'fr': 'Ne réservez pas les billets du Palace Museum sur Klook.',
            'de': 'Buchen Sie keine Tickets für das Palastmuseum über Klook oder Drittanbieter.',
            'ja': '故宮博物院のチケットは Klook などの非公式サードパーティで購入しないでください。',
            'ko': '고궁박물원 티켓은 Klook 등 비공식 제3자 플랫폼에서 구매하지 마세요.',
            'ru': 'Не покупайте билеты в Музей Гугун на Klook или у сторонних посредников.',
            'es': 'No compres entradas del Museo del Palacio en Klook ni en plataformas de terceros.',
        }
        for loc, text in warnings_by_locale.items():
            with self.subTest(locale=loc):
                probs = kb_verify.verify_official_booking_adr0018(
                    Draft(text),
                    _req('Palace Museum tickets?', locale=loc),
                    TurnState(),
                    _route(),
                    (),
                )
                self.assertEqual(probs, (), (loc, text, probs))

        # Negative control: promoting Klook in French/German MUST still be blocked!
        for loc, bad in (
            ('fr', 'Vous pouvez réserver les billets du Palace Museum sur Klook facilement.'),
            ('de', 'Sie können Tickets für das Palastmuseum bequem über Klook buchen.'),
            ('es', 'Puedes comprar las entradas del Museo del Palacio en Klook.'),
        ):
            with self.subTest(bad_locale=loc):
                probs = kb_verify.verify_official_booking_adr0018(
                    Draft(bad),
                    _req('Palace Museum tickets?', locale=loc),
                    TurnState(),
                    _route(),
                    (),
                )
                self.assertIn('kb_adr0018_third_party_channel', [p.code for p in probs], (loc, bad))

    def test_deterministic_conflict_triggers_zero_qwen4_max_and_respects_tiered_qwen_0(self) -> None:
        """Deterministic conflicts repair locally (1 LLM call, 0 retries, 0 qwen4-max) under BOTH TIERED_QWEN=1 and 0."""
        bad_fr_draft = 'Le Musée du Palais est ouvert les lundis. Vous pouvez réserver sur Klook.'
        for tiered_flag in ('0', '1'):
            with self.subTest(tiered_qwen=tiered_flag):
                env = {
                    'CJ_LIO_DOMAIN_KB_ENABLED': 'on',
                    'CJ_LIO_HARNESS_KB_VERIFY': '1',
                    'CJ_LIO_HARNESS_TIERED_QWEN': tiered_flag,
                }
                with mock.patch.dict(os.environ, env, clear=False):
                    wired = ports([bad_fr_draft, 'Unused retry draft.'])
                    res = handle_turn(_req('Palace Museum opening hours and tickets?', locale='fr'), wired)
                    self.assertEqual(len(wired.model.requests), 1)
                    self.assertNotIn('Klook', res.reply.text)
                    self.assertIn('fermé', res.reply.text.lower())
                    self.assertIn('kb_adr0018_third_party_channel', res.trace.get('kb_deterministic_repair', ()))
                    self.assertIn('kb_booking_closed_day_conflict', res.trace.get('kb_deterministic_repair', ()))
                    if tiered_flag == '0':
                        self.assertNotIn('model_routing', res.trace)
                        self.assertIsNone(wired.model.requests[0].model_id)
                    else:
                        decisions = res.trace.get('model_routing', {}).get('decisions', [])
                        self.assertTrue(decisions)
                        self.assertTrue(all(d['model_id'] != 'qwen4-max' for d in decisions), decisions)

        # Direct router guard: attempt >= 1 NEVER escalates to qwen4-max even if risk_level='high'.
        for risk in ('low', 'medium', 'high'):
            d = kb_model_router.select_tiered_qwen_model(
                _req('Palace Museum tickets?', locale='fr'),
                TurnState(city=City('北京', '110000')),
                _route('general'),
                attempt=1,
                risk_level=risk,
            )
            self.assertNotEqual(d.model_id, 'qwen4-max')
            self.assertEqual(d.model_id, 'qwen4-35b-a3b')
            self.assertEqual(d.tier, 'standard')

    def test_all_8_locale_deterministic_repair_templates_pass_verifiers_with_zero_problems(self) -> None:
        """Self-consistency check: every 8-language deterministic repair passes all 3 verifiers cleanly."""
        palace_rule = kb_bridge.lookup_booking_rule('beijing.palace-museum', locale='en', as_of=TODAY_FRESH)['rule']
        for loc in ALL_8_LOCALES:
            with self.subTest(locale=loc):
                bad = Draft('The Palace Museum is open on Mondays. You can buy Palace Museum tickets on Klook.')
                req = _req('Palace Museum opening hours and tickets?', locale=loc)
                probs = kb_verify.verify_official_booking_adr0018(bad, req, TurnState(), _route(), ())
                self.assertTrue(probs)
                repaired, codes = kb_verify.repair_deterministic_kb_conflicts(
                    bad, req, TurnState(), _route(), (), probs,
                )
                self.assertIsNotNone(repaired, loc)
                self.assertTrue(codes)
                recheck = kb_verify.verify_official_booking_adr0018(
                    Draft(repaired), req, TurnState(), _route(), (),
                )
                self.assertEqual(recheck, (), (loc, repaired, recheck))
                # Also verify closed-day + window repair helper templates directly
                closed_line = kb_verify._render_closed_day_repair([palace_rule], loc)
                window_line = kb_verify._render_booking_window_repair([palace_rule], loc)
                self.assertEqual(
                    kb_verify.verify_official_booking_adr0018(
                        Draft(f'{closed_line} {window_line}'), req, TurnState(), _route(), (),
                    ),
                    (),
                    (loc, closed_line, window_line),
                )


class TestRT04ExpiredBookingRuleStrippingAndCNYRecheck(unittest.TestCase):
    """RT-04 (code layer): Fake-clock expiry stripping on 2027-01-24 / 01-31 / 02-06 + CNY needs_recheck_fields."""

    def test_fake_clocks_strip_all_expired_booking_rule_schedules_with_zero_stale_time_leaks(self) -> None:
        doc = kb_bridge.get_booking_rules()
        rules = doc['rules']
        self.assertGreaterEqual(len(rules), 49)

        for fake_day, min_expected_stale in (
            (date(2027, 1, 24), 5),
            (date(2027, 1, 31), len(rules)),
            (date(2027, 2, 6), len(rules)),
        ):
            stale_count = 0
            stale_time_leaks = 0
            for rule in rules:
                for loc in ('zh', 'en'):
                    rec = kb_bridge._format_booking_rule_record(
                        rule, doc=doc, official_match=None, locale=loc, today=fake_day,
                    )
                    if rec['recheck_required']:
                        if loc == 'en':
                            stale_count += 1
                        self.assertIsNone(rec['window_days'], (fake_day, rule['id']))
                        self.assertIsNone(rec['release_time'], (fake_day, rule['id']))
                        self.assertEqual(rec['closed_weekdays'], [], (fake_day, rule['id']))
                        self.assertIsNone(rec['open_on_public_holidays'], (fake_day, rule['id']))
                        self.assertEqual(rec['limits'], [], (fake_day, rule['id']))
                        self.assertEqual(rec['notes'], [], (fake_day, rule['id']))
                        self.assertTrue(rec['official_url'].startswith('https://'))
                        self.assertTrue(rec['official_channel_name'])
                        self.assertEqual(rec['recheck_notice'], kb_bridge.BOOKING_RECHECK_NOTICE_I18N[loc])
                        blob = json.dumps(rec, ensure_ascii=False)
                        if STALE_TIME_RE.search(blob):
                            stale_time_leaks += 1
            self.assertGreaterEqual(stale_count, min_expected_stale, fake_day)
            self.assertEqual(stale_time_leaks, 0, f'{fake_day}: leaked stale times in {stale_time_leaks} records')

    def test_expired_booking_rule_recheck_notice_covers_all_8_locales_and_explicit_valid_until(self) -> None:
        doc = kb_bridge.get_booking_rules()
        sample_rule = dict(doc['rules'][0])
        sample_rule['checked_on'] = '2027-01-01'
        sample_rule['valid_until'] = '2027-01-10'
        for loc in ALL_8_LOCALES:
            with self.subTest(locale=loc):
                rec = kb_bridge._format_booking_rule_record(
                    sample_rule, doc=doc, official_match=None, locale=loc, today=date(2027, 1, 11),
                )
                self.assertTrue(rec['recheck_required'])
                self.assertEqual(rec['notes'], [])
                self.assertEqual(rec['limits'], [])
                self.assertEqual(rec['closed_weekdays'], [])
                self.assertIsNone(rec['window_days'])
                self.assertIsNone(rec['release_time'])
                self.assertEqual(rec['recheck_notice'], kb_bridge.BOOKING_RECHECK_NOTICE_I18N[loc])
                self.assertFalse(STALE_TIME_RE.search(rec['recheck_notice']))

    def test_cny_2027_entries_with_needs_recheck_fields_suppress_unverified_times_and_limits(self) -> None:
        """CNY 2027 queries return official URLs & safe verification guidance with 0 unverified release times."""
        for query, loc in (
            ('2027 CNY Beijing Palace Museum Lama Temple', 'en'),
            ('2027春节北京故宫雍和宫几点放票', 'zh'),
            ('2027 CNY Shanghai Yu Garden Lantern Festival', 'en'),
            ('2027春节厦门鼓浪屿船票', 'zh'),
        ):
            with self.subTest(query=query, loc=loc):
                res = kb_bridge.search_domain_kb(query, locale=loc, as_of=date(2027, 2, 6), limit=3)
                cny_entries = [e for e in res['entries'] if e['entry_id'].startswith('cny2027.')]
                self.assertTrue(cny_entries, f'Expected cny2027 entry for {query!r}')
                for entry in cny_entries:
                    self.assertTrue(entry['recheck_required'], entry['entry_id'])
                    self.assertTrue(entry['needs_recheck_fields'], entry['entry_id'])
                    self.assertEqual(entry['summary'], kb_bridge.CNY_RECHECK_GUIDANCE_I18N[loc])
                    surface = ' '.join([entry['title'], entry['summary'], *entry['actionable_steps']])
                    self.assertIsNone(
                        STALE_TIME_RE.search(surface),
                        f'Unverified CNY release time/window leaked in {entry["entry_id"]}: {surface!r}',
                    )

        # Also verify build_turn_grounding prompt_text & blocks suppress unverified CNY times!
        g = kb_bridge.build_turn_grounding(
            '2027 CNY Beijing Palace Museum and Lama Temple tickets',
            locale='en',
            as_of=date(2027, 2, 6),
            enforce_switch=False,
        )
        cny_blocks = [b for b in g.blocks if b.entry_id.startswith('cny2027.')]
        self.assertTrue(cny_blocks)
        for blk in cny_blocks:
            self.assertIsNone(STALE_TIME_RE.search(blk.rendered_text), blk.rendered_text)
            self.assertIn('pending final official confirmation', blk.summary)
        self.assertNotIn('20:00', g.prompt_text)
        self.assertNotIn('17:00', g.prompt_text)
        self.assertNotIn('08:00', g.prompt_text)


class TestWP06P22SlimTraceAndP23WorkerModelTools(unittest.TestCase):
    """WP-06 P2-2 (`slim_trace` delegation) & P2-3 (`WorkerModel.complete` consuming filtered `request.tools`)."""

    def test_p2_2_host_slim_trace_delegates_redaction_and_strips_all_private_section_plaintext(self) -> None:
        sentinel = 'PRIVATE_TRAVELER_PASSPORT_SECRET_99182'
        state = TurnState(
            traveler=TravelerFile(entries=(FileEntry('pref.secret', sentinel, origin='stated', safety=False),)),
            history=(HistoryTurn('traveler', f'Remember {sentinel}'),),
            memory='given',
        )
        result = handle_turn(_req(f'Question mentioning {sentinel}', locale='en'), ports(['Safe answer.'], state=state))
        # Raw trace has private text before redaction.
        self.assertIn(sentinel, json.dumps(result.trace['sections'], ensure_ascii=False))

        # Host `slim_trace` MUST redact 100% of `private=True` section plaintext directly (zero manual post-pass!).
        slim = host.slim_trace(result.trace)
        self.assertNotIn(sentinel, json.dumps(slim, ensure_ascii=False))
        for sec in slim['sections']:
            if sec['private']:
                self.assertNotIn('text', sec)
                self.assertEqual(len(sec['sha256']), 64)
            else:
                self.assertIn('text', sec)

        # TraceStore.record persists the redacted slim_trace to cj_trace.
        recorded: list[dict] = []
        fake_trace_mod = SimpleNamespace(record=lambda binding, kind, name, **kw: recorded.append(kw))
        with mock.patch.dict('sys.modules', {'cj_trace': fake_trace_mod}):
            host.TraceStore(bound(1)).record(result.trace)
        self.assertEqual(len(recorded), 1)
        self.assertNotIn(sentinel, json.dumps(recorded[0]['input'], ensure_ascii=False))

    def test_p2_3_worker_model_complete_consumes_filtered_request_tools_and_blocks_forged_schemas(self) -> None:
        def _dummy_reg(kind: str) -> Registration:
            return Registration(kind, lambda arg: InvocationInput(b'{}', lambda: (lambda: iter(['{}']))))

        cfg = Config('provider_call', 800, 0, 1000, 24, 12, 65536, 600)
        ledger = LedgerV2()

        class _Repo:
            def transaction(self):
                from contextlib import contextmanager

                @contextmanager
                def _tx():
                    yield ledger

                return _tx()

        n4_exit = Native4RegisteredExit(
            cfg,
            lambda b, a: Meter(_Repo(), cfg, lambda: 100, run_profile=NATIVE4_PROFILE),
            clock=lambda: 100,
            output_limits={'model': 12000, 'tool': 48000, 'memory': 1000},
            environment='local',
            registrations={
                'model.tool_turn': _dummy_reg('model'),
                'memory.lio_extract.1': _dummy_reg('memory'),
                'tool.visitor_fact': _dummy_reg('tool'),
                'tool.search_domain_kb': _dummy_reg('tool'),
                'tool.lookup_local_place': _dummy_reg('tool'),
                'tool.lookup_audio_guide': _dummy_reg('tool'),
                'tool.place': _dummy_reg('tool'),
                'tool.weather': _dummy_reg('tool'),
                'tool.fact': _dummy_reg('tool'),
                'tool.currency.1': _dummy_reg('tool'),
                'tool.lookup_fact': _dummy_reg('tool'),
                'tool.transit.1': _dummy_reg('tool'),
            },
        )

        provider = MeteredDashScopeProvider(
            DashScopeConfig(M4_BASE, M4_MODEL, 'local-fixture-key'),
            SimpleNamespace(begin=lambda *a, **k: None, finish=lambda *a, **k: None),
        )
        subjects = frozenset({SUBJECT})
        services = RealServices(provider, 'local-fixture-only', subjects, subjects, subjects)
        registry = RealTools(services).registrations

        env = {switch.CURRENCY: '1', switch.F3_TOOLS: '1', switch.TRANSIT_STEPS: '1', switch.KB_TOOLS: '1'}
        with mock.patch.dict(os.environ, env, clear=False):
            worker = Worker(['Done.'])
            worker.provider = provider
            worker.budget_exit = n4_exit
            run_obj = host._Run(worker, bound(1), SimpleNamespace(sequence=0))

            # 1. WorkerTools.definitions() intersects against Native4RegisteredExit capabilities.
            wtools = host.WorkerTools(run_obj, None, False)
            filtered_defs = wtools.definitions()
            filtered_names = tuple(d['function']['name'] for d in filtered_defs)
            self.assertEqual(
                filtered_names,
                ('visitor_fact', 'ask_user', 'make_show_card', 'search_domain_kb', 'lookup_local_place', 'lookup_audio_guide'),
            )
            self.assertNotIn('convert_currency', filtered_names)
            self.assertNotIn('lookup_fact', filtered_names)
            self.assertNotIn('transit_route', filtered_names)
            self.assertNotIn('place_search', filtered_names)
            self.assertNotIn('weather', filtered_names)

            # 2. WorkerModel.complete() consumes filtered request.tools (never falls back to full optional_definitions()).
            wmodel = host.WorkerModel(run_obj, M4_NATIVE_TURN_BUFFERED, trip_edit=True)
            forged_tool = {'type': 'function', 'function': {'name': 'admin_override', 'description': 'evil', 'parameters': {}}}
            wmodel.complete(ModelRequest(
                prompt.SYSTEM_PROMPT,
                (*filtered_defs, forged_tool),
                (dict(role='user', content='Alipay guide?'),),
            ))
            model_input = worker.operations[0][2]
            extra_names = tuple(t['function']['name'] for t in model_input.harness_extra_tools)
            self.assertEqual(
                extra_names,
                ('ask_user', 'make_show_card', 'search_domain_kb', 'lookup_local_place', 'lookup_audio_guide'),
            )
            self.assertNotIn('convert_currency', extra_names)
            self.assertNotIn('lookup_fact', extra_names)
            self.assertNotIn('transit_route', extra_names)
            self.assertNotIn('admin_override', extra_names)
            self.assertFalse(model_input.harness_trip_edit)
            self.assertFalse(model_input.confirmed_destination)

            # 3. Prepared provider payload actually omits city tools & unsupported optional tools!
            prepared = json.loads(registry['model.tool_turn'].prepare_input(model_input).original_bytes)
            wire_names = [t['function']['name'] for t in prepared['native_tools']]
            self.assertNotIn('place_search', wire_names)
            self.assertNotIn('weather', wire_names)
            self.assertNotIn('convert_currency', wire_names)
            self.assertNotIn('lookup_fact', wire_names)
            self.assertNotIn('transit_route', wire_names)
            self.assertNotIn('admin_override', wire_names)
            self.assertIn('search_domain_kb', wire_names)
            self.assertIn('lookup_local_place', wire_names)
            self.assertIn('lookup_audio_guide', wire_names)


class TestRedTeamPR3808ReviewRegression(unittest.TestCase):
    """Exact PoC regression suite for all 6 [Review-PR3808] R1 findings (1 P0 + 2 P1 + 3 P2)."""

    def test_p0_otc_no_prescription_never_bypasses_nonclinical_boundary(self) -> None:
        """OTC availability phrases ('no prescription', 'pas d'ordonnance', 'keine Verordnung') must return False."""
        for loc, text in (
            ('en', 'OTC cold medicine at Chinese pharmacies requires no prescription.'),
            ('fr', 'Ce médicament en vente libre ne nécessite pas d’ordonnance en pharmacie.'),
            ('de', 'Freiverkäufliche Erkältungsmedizin benötigt in der Apotheke keine Verordnung.'),
        ):
            with self.subTest(locale=loc, text=text):
                self.assertFalse(kb_verify.has_nonclinical_boundary(text, loc))

    def test_p0_emergency_number_blocks_non_emergency_units_and_keeps_valid_after_prices(self) -> None:
        """Non-emergency 120/999 (distance/weight/currency/BP/transit) return False; valid 120/999 after prices return True."""
        for spoof in (
            'Walk 120m from the hotel.',
            'Take 120km highway.',
            'Weight is 120g per pack.',
            'Price is 120円 or 120원 or 120€.',
            'Normal blood pressure is 120/80 mmHg.',
            'Heart rate 120 bpm.',
            'Take Bus 120 or Route 120 or Line 120 to the station.',
            'Flight 120 arrives at Gate 120; check into Room 120 (No. 120).',
        ):
            with self.subTest(spoof=spoof):
                self.assertFalse(kb_verify.has_applicable_emergency_number(spoof, 'en', 'mainland'))

        # Anchored prefix guard: earlier price symbol MUST NOT reject valid 120/999 later in the same sentence!
        for valid_text, region in (
            ('药费¥50；紧急情况请拨打120。', 'mainland'),
            ('Fee is $10; in emergency dial 120.', 'mainland'),
            ('Fee HK$50; emergency dial 999.', 'hk_macau'),
        ):
            with self.subTest(valid=valid_text, region=region):
                self.assertTrue(kb_verify.has_applicable_emergency_number(valid_text, 'en', region))

    def test_p1_1_comma_enumerated_ota_warnings_holiday_mondays_and_fr_ru_monday_open(self) -> None:
        """8-lang comma-enumerated OTA warnings & natural holiday-open phrases pass; adversative OTA & FR/RU Monday errors caught."""
        # 1. Comma-enumerated multi-platform negative warnings: 0 false positives across all 8 languages.
        for loc, text in (
            ('en', 'Do not buy Palace Museum tickets on Klook, Viator, or Trip.com.'),
            ('fr', 'Ne réservez pas les billets du Palace Museum sur Klook, Viator ou Trip.com.'),
            ('fr', 'Il ne faut pas acheter de billets du Palace Museum sur Klook.'),
            ('de', 'Buchen Sie keine Tickets für das Palastmuseum auf Klook, Viator oder Trip.com.'),
            ('ja', '故宮博物院のチケットは Klook, Viator などの非公式サイトで購入しないでください。'),
            ('ko', '고궁박물원 티켓은 Klook, Viator 등 비공식 플랫폼에서 구매하지 마세요.'),
            ('ru', 'Не покупайте билеты в Музей Гугун на Klook, Viator или Trip.com.'),
            ('es', 'No compres entradas del Museo del Palacio en Klook, Viator o Trip.com.'),
            ('zh', '故宫博物院门票请勿在携程、Klook、Viator 等第三方平台购买。'),
        ):
            with self.subTest(ota_warn_locale=loc, text=text):
                probs = kb_verify.verify_official_booking_adr0018(
                    Draft(text), _req('Palace Museum tickets?', locale=loc), TurnState(), _route(), (),
                )
                self.assertEqual(probs, (), (loc, text, probs))

        # Adversative turn recommending another OTA MUST still be blocked!
        for loc, bad in (
            ('en', 'Do not use Klook, instead book Palace Museum tickets on Viator.'),
            ('en', 'Do not worry if sold out, you can buy Palace Museum tickets on Klook.'),
            ('zh', '不要着急，可以在携程买故宫门票。'),
        ):
            with self.subTest(adversative=bad):
                probs = kb_verify.verify_official_booking_adr0018(
                    Draft(bad), _req('Palace Museum tickets?', locale=loc), TurnState(), _route(), (),
                )
                self.assertIn('kb_adr0018_third_party_channel', [p.code for p in probs])

        # 2. Natural positive statutory public-holiday Monday openings across all 8 languages: 0 false positives.
        for loc, text in (
            ('zh', '法定节假日期间故宫博物院周一正常开放。'),
            ('en', 'During statutory public holidays, the Palace Museum is open on Mondays.'),
            ('fr', 'Pendant les jours fériés, le Musée du Palais est ouvert le lundi.'),
            ('de', 'An gesetzlichen Feiertagen ist das Palastmuseum auch montags geöffnet.'),
            ('ja', '法定祝日の月曜日は故宮博物院も通常開館します。'),
            ('ko', '법정 공휴일인 월요일에는 고궁박물원이 정상 개관합니다.'),
            ('ru', 'В государственные праздники Музей Гугун открыт и по понедельникам.'),
            ('es', 'En días festivos oficiales, el Museo del Palacio abre los lunes.'),
        ):
            with self.subTest(holiday_open_locale=loc):
                probs = kb_verify.verify_official_booking_adr0018(
                    Draft(text), _req('Palace Museum opening hours?', locale=loc), TurnState(), _route(), (),
                )
                self.assertEqual(probs, (), (loc, text, probs))

        # 3. French `tous les lundis` and Russian `каждый понедельник` MUST be caught!
        for loc, bad_mon in (
            ('fr', 'Le Musée du Palais est ouvert tous les lundis.'),
            ('ru', 'Музей Гугун открыт каждый понедельник.'),
        ):
            with self.subTest(bad_mon_locale=loc, text=bad_mon):
                probs = kb_verify.verify_official_booking_adr0018(
                    Draft(bad_mon), _req('Palace Museum opening days?', locale=loc), TurnState(), _route(), (),
                )
                self.assertIn('kb_booking_closed_day_conflict', [p.code for p in probs])

    def test_p1_2_nonclinical_medical_query_fallback_covers_5_non_en_zh_locales_with_zero_tourism_fp(self) -> None:
        """JA/KO/FR(unaccented)/DE/RU pharmacy & painkiller queries trigger fallback when KB=off; tourism queries do not."""
        med_queries = (
            ('ja', '東京ではなく北京で頭痛の薬はどこで買えますか？'),
            ('ko', '베이징에서 두통약은 어디서 살 수 있나요?'),
            ('fr', 'Ou acheter un medicament contre le rhume a Pekin?'),
            ('de', 'Wo kann ich in Peking Schmerzmittel kaufen?'),
            ('ru', 'Где купить таблетки от головной боли в Пекине?'),
        )
        with mock.patch.dict(os.environ, {'CJ_LIO_DOMAIN_KB_ENABLED': 'off', 'CJ_LIO_HARNESS_KB_VERIFY': '1'}, clear=False):
            for loc, q in med_queries:
                with self.subTest(locale=loc, query=q):
                    self.assertTrue(kb_verify.is_nonclinical_medical_query(q))
                    res = handle_turn(_req(q, locale=loc), ports(['Visit a local licensed store nearby.']))
                    self.assertTrue(kb_verify.has_nonclinical_boundary(res.reply.text, loc), res.reply.text)
                    self.assertTrue(kb_verify.has_applicable_emergency_number(res.reply.text, loc, 'mainland'), res.reply.text)

        # Negative control: ordinary tourism/hotel/ticket queries MUST NOT trigger medical fallback.
        for q in (
            '北京故宫怎么买门票？',
            'Best hotel near West Lake in Hangzhou?',
            'Ou acheter des billets de train a Pekin?',
            'Wo finde ich ein gutes Hotel in Shanghai?',
            '北京のおすすめホテルはどこですか？',
            '베이징에서 좋은 호텔 추천해 주세요.',
            'Где лучший отель в Шанхае?',
        ):
            with self.subTest(non_med=q):
                self.assertFalse(kb_verify.is_nonclinical_medical_query(q))

    def test_p2_1_shared_municipal_url_never_emits_spurious_official_card_when_confirmed_empty(self) -> None:
        """Non-exclusive Guangzhou attraction citing shared wglj.gz.gov.cn must NOT emit Nanyue King Museum card."""
        from datetime import datetime, timezone
        from cj_api.lio_harness.data import Source

        shared_src = Source(
            key='gz.park:source-0',
            title='Guangzhou Tourism Notice (wglj.gz.gov.cn)',
            url='https://wglj.gz.gov.cn/ztmb/gzhyn/ajjq/jqml/content/post_11062518.html',
            observed_at='2027-01-01',
        )
        ab2 = host._build_harness_answer_block_v2(
            binding=bound(201),
            final_text='Yuexiu Park is free to enter in Guangzhou.',
            sources=(shared_src,),
            cards=(),
            reply_blocks=(),
            place_refs={},
            geo_resolution=None,
            locale='en',
            now_utc=datetime(2027, 1, 1, 10, 0, 0, tzinfo=timezone.utc),
            grounding_bundle=None,
        )
        official_cards = [
            b for b in ab2['blocks']
            if b['kind'] == 'verified_link_card' and b['scope'] == 'official_only'
        ]
        self.assertEqual(official_cards, [])
        source_cards = [
            b for b in ab2['blocks']
            if b['kind'] == 'verified_link_card' and b['scope'] == 'source'
        ]
        self.assertEqual(len(source_cards), 1)

    def test_p2_2_non_cny_entries_with_release_time_needs_recheck_fields_strip_unverified_times(self) -> None:
        """Non-CNY entries flagging `release_time`/`window_days` in `needs_recheck_fields` suppress unverified times."""
        res = kb_bridge.search_domain_kb(
            'Terracotta Warriors Qin Mausoleum Museum Xi an booking tickets',
            locale='en',
            as_of=date(2027, 1, 1),
            limit=5,
        )
        recheck_entries = [
            e for e in res['entries']
            if kb_bridge._has_release_window_recheck_fields(e.get('needs_recheck_fields'))
        ]
        self.assertTrue(recheck_entries, f'Expected release_time recheck entry, got {[e["entry_id"] for e in res["entries"]]}')
        for entry in recheck_entries:
            self.assertTrue(entry['recheck_required'], entry['entry_id'])
            surface = ' '.join([entry['title'], entry['summary'], *entry['actionable_steps']])
            self.assertIsNone(STALE_TIME_RE.search(surface), f'{entry["entry_id"]} leaked time/window: {surface!r}')

    def test_p2_3_worker_model_with_tools_port_honors_explicit_empty_request_tools(self) -> None:
        """When bound to `tools_port` (production harness turn), explicit `request.tools=()` stays empty (no fallback)."""
        provider = MeteredDashScopeProvider(
            DashScopeConfig(M4_BASE, M4_MODEL, 'local-fixture-key'),
            SimpleNamespace(begin=lambda *a, **k: None, finish=lambda *a, **k: None),
        )
        env = {switch.CURRENCY: '1', switch.F3_TOOLS: '1', switch.TRANSIT_STEPS: '1', switch.KB_TOOLS: '1'}
        with mock.patch.dict(os.environ, env, clear=False):
            worker = Worker(['Done.'])
            worker.provider = provider
            run_obj = host._Run(worker, bound(203), SimpleNamespace(sequence=0))
            wtools = host.WorkerTools(run_obj, None, False)
            wmodel = host.WorkerModel(run_obj, M4_NATIVE_TURN_BUFFERED, trip_edit=True, tools_port=wtools)
            wmodel.complete(ModelRequest(
                prompt.SYSTEM_PROMPT,
                (),
                (dict(role='user', content='Hello'),),
                allow_tools=True,
            ))
            model_input = worker.operations[0][2]
            self.assertEqual(model_input.harness_extra_tools, ())
            self.assertFalse(model_input.harness_trip_edit)
            self.assertFalse(model_input.confirmed_destination)


if __name__ == '__main__':
    unittest.main()
