"""Comprehensive 8-language parity tests for B110-7 (zh, en, ja, ko, fr, es, ru, de).

Verifies that intents, decision, cards, trip_edit, answer_block_v2, lio_v4_geo,
safety_gate, i18n_locales, verification_email_templates, metro_lines_i18n,
ports_and_constants, and privacy_split work across all 8 languages including German
with zero silent English fallback.
"""
from datetime import date
import os
import unittest
from unittest.mock import patch

from cj_api import i18n_locales, lio_allergy_offer, lio_safety_gate, lio_v4_geo, metro_lines_i18n
from cj_api.lio_harness import cards, decision, router, trip_edit
from cj_api.lio_v4 import answer_block_v2, ports_and_constants, privacy_split
from cj_auth import verification_email_templates

ALL_8 = ('zh', 'en', 'ja', 'ko', 'fr', 'es', 'ru', 'de')
SIX_NON_ZH_EN = ('ja', 'ko', 'fr', 'es', 'ru', 'de')
ALL_8_ENV = {
    i18n_locales.SWITCH_7LANG: 'on',
    i18n_locales.SWITCH_ENABLED_LOCALES: ','.join(i18n_locales.SUPPORTED_LOCALES),
}


class EightLanguageBackendParityTest(unittest.TestCase):
    def test_i18n_locales_and_verification_email_and_metro_cover_all_8(self):
        self.assertEqual(set(i18n_locales.SUPPORTED_LOCALES), set(ALL_8))
        self.assertEqual(i18n_locales.BCP47_TAGS['de'], 'de-DE')
        self.assertEqual(i18n_locales.LANGUAGE_NAMES['de'], 'German')
        for loc in ALL_8:
            rendered = verification_email_templates.build_verification_email('123456', loc)
            self.assertTrue(rendered.subject)
            self.assertIn('123456', rendered.text_body)
            self.assertTrue(metro_lines_i18n.city_name('beijing', loc))
            self.assertTrue(metro_lines_i18n.operator_name('beijing', loc))
            self.assertTrue(metro_lines_i18n.line_name('beijing', 'bj-01', loc))
        self.assertEqual(metro_lines_i18n.city_name('beijing', 'de'), 'Peking')

    def test_intents_recognize_all_8_languages(self):
        samples = (
            # trip_plan
            ('Plan a 3 day Beijing trip', 'trip_plan'),
            ('帮我规划北京3天行程', 'trip_plan'),
            ('Plane einen 3-Tage-Reiseplan für Peking', 'trip_plan'),
            ('Prépare un itinéraire de 3 jours à Pékin', 'trip_plan'),
            ('Prepara un itinerario de 3 días en Pekín', 'trip_plan'),
            ('北京の3日間の旅程を作って', 'trip_plan'),
            ('베이징 3일 여행 일정 짜줘', 'trip_plan'),
            ('Составь маршрут по Пекину на 3 дня', 'trip_plan'),
            # city_transport
            ('Wie nehme ich die U-Bahn vom Flughafen?', 'city_transport'),
            ('Comment prendre le métro depuis l’aéroport ?', 'city_transport'),
            ('¿Cómo tomo el metro desde el aeropuerto?', 'city_transport'),
            ('空港から地下鉄でどうやって行きますか？', 'city_transport'),
            ('공항에서 지하철 어떻게 타요?', 'city_transport'),
            ('Как доехать на метро из аэропорта?', 'city_transport'),
            # payment
            ('Kann ich mit Kreditkarte oder Bargeld bezahlen?', 'payment'),
            ('Puis-je payer par carte bancaire ?', 'payment'),
            ('¿Puedo pagar con tarjeta o efectivo?', 'payment'),
            ('クレジットカードで支払いできますか？', 'payment'),
            ('신용카드로 결제할 수 있나요?', 'payment'),
            ('Можно ли оплатить картой или наличными?', 'payment'),
            # food
            ('Welches Restaurant hat lokale Küche?', 'food'),
            ('Quel restaurant pour manger des spécialités ?', 'food'),
            ('¿Dónde puedo comer comida local?', 'food'),
            ('おすすめのレストランはありますか？', 'food'),
            ('근처 맛집 식당 추천해줘', 'food'),
            ('Где вкусно поесть в ресторане?', 'food'),
            # weather
            ('Wie ist das Wetter und die Temperatur morgen?', 'weather'),
            ('Quel temps et quelle météo demain ?', 'weather'),
            ('¿Qué tiempo y clima hace mañana?', 'weather'),
            ('明日の天気と気温は？', 'weather'),
            ('내일 날씨와 기온 어때요?', 'weather'),
            ('Какая завтра погода и температура?', 'weather'),
        )
        for text, expected_intent in samples:
            with self.subTest(text=text):
                matched = router._by_rule(text)
                self.assertIsNotNone(matched, text)
                self.assertEqual(matched.key, expected_intent)

    def test_decision_questions_and_posture_cover_all_8_languages_without_en_fallback(self):
        from types import SimpleNamespace
        empty_gate = SimpleNamespace(risk=None, notice=())
        plain_route = SimpleNamespace(intent=SimpleNamespace(key='food'))
        with patch.dict(os.environ, ALL_8_ENV, clear=True):
            # Posture classification in German and other non-EN languages
            self.assertEqual(
                decision.classify_posture(SimpleNamespace(text='Warum funktioniert meine Zahlung nicht?'), plain_route, empty_gate),
                'troubleshoot',
            )
            self.assertEqual(
                decision.classify_posture(SimpleNamespace(text='Welches Viertel lohnt sich eher: Xintiandi oder Jing’an?'), plain_route, empty_gate),
                'decide',
            )
            self.assertEqual(
                decision.classify_posture(SimpleNamespace(text='どちらがいいですか？'), plain_route, empty_gate),
                'decide',
            )
            self.assertEqual(
                decision.classify_posture(SimpleNamespace(text='왜 결제가 안 돼요?'), plain_route, empty_gate),
                'troubleshoot',
            )

            for slot in ('city', 'budget', 'pace', 'companion', 'interest', 'date', 'unknown_slot'):
                en_q = decision.discriminating_question_text(slot, locale='en')
                zh_q = decision.discriminating_question_text(slot, locale='zh')
                self.assertNotEqual(en_q, zh_q)
                for loc in SIX_NON_ZH_EN:
                    q = decision.discriminating_question_text(slot, locale=loc)
                    self.assertTrue(q, (slot, loc))
                    self.assertNotEqual(q, en_q, f'decision question fell back to EN for {slot}/{loc}')
                    self.assertNotEqual(q, zh_q, f'decision question leaked ZH for {slot}/{loc}')

    def test_cards_steps_and_phrase_hints_cover_all_8_languages(self):
        ride = {'line': '地铁2号线', 'board': '积水潭', 'alight': '前门', 'exit': 'C口'}
        places = {'Yu Garden (1)': '豫园', 'The Bund (2)': '外滩'}
        route_result = {
            'outcome': 'ok',
            'places': [],
            'query': {
                'kind': 'RouteQuery',
                'mode': 'walking',
                'origin': {'provider_id': 'Yu Garden (1)', 'coordinate_role': 'entrance',
                           'coordinate': {'raw': '121.492156,31.227252'}},
                'destination': {'provider_id': 'The Bund (2)', 'coordinate_role': 'poi_center',
                                'coordinate': {'raw': '121.490317,31.240018'}},
            },
            'routes': [{
                'query': {
                    'kind': 'RouteQuery',
                    'mode': 'walking',
                    'origin': {'provider_id': 'Yu Garden (1)', 'coordinate_role': 'entrance',
                               'coordinate': {'raw': '121.492156,31.227252'}},
                    'destination': {'provider_id': 'The Bund (2)', 'coordinate_role': 'poi_center',
                                    'coordinate': {'raw': '121.490317,31.240018'}},
                },
                'distance': {'state': 'present', 'value': {'raw': '2350', 'value': '2350', 'unit': 'm'}},
                'duration': {'state': 'present', 'value': {'raw': '1800', 'value': '1800', 'unit': 's'}},
                'time_semantics': 'provider_estimate_at_query_time',
                'future_guaranteed': False,
            }],
        }
        with patch.dict(os.environ, ALL_8_ENV, clear=True):
            en_transit = cards.steps_from_route({'rides': [ride]}, destination_zh='箭楼', locale='en')
            en_walk = cards.steps_from_route(route_result, locale='en', places=places)
            for loc in SIX_NON_ZH_EN:
                t_card = cards.steps_from_route({'rides': [ride]}, destination_zh='箭楼', locale=loc)
                w_card = cards.steps_from_route(route_result, locale=loc, places=places)
                self.assertIsNotNone(t_card, loc)
                self.assertIsNotNone(w_card, loc)
                self.assertNotEqual(t_card.steps[0], en_transit.steps[0], f'transit fell back to EN for {loc}')
                self.assertNotEqual(w_card.steps[0], en_walk.steps[0], f'walk fell back to EN for {loc}')
                self.assertIn('地铁2号线', t_card.steps[0], loc)
                self.assertIn('豫园', w_card.steps[0], loc)

    def test_trip_edit_replies_cover_all_8_languages(self):
        with patch.dict(os.environ, ALL_8_ENV, clear=True):
            for key in ('proposed', 'accepted', 'unknown', 'not_proposed'):
                en_msg = trip_edit.REPLIES_BY_LOCALE[key]['en']
                zh_msg = trip_edit.REPLIES_BY_LOCALE[key]['zh']
                for loc in SIX_NON_ZH_EN:
                    msg = trip_edit.REPLIES_BY_LOCALE[key][loc]
                    self.assertTrue(msg, (key, loc))
                    self.assertNotEqual(msg, en_msg, f'trip_edit.{key} fell back to EN for {loc}')
                    self.assertNotEqual(msg, zh_msg, f'trip_edit.{key} leaked ZH for {loc}')
            for loc in ALL_8:
                self.assertIn(loc, trip_edit._CONFLICT_HEADERS)
                self.assertIn(loc, trip_edit._REPLACING_TEMPLATES)
            for prefix in ('welch', 'quel ', '¿cuál ', 'какой ', '何日目', '어느 '):
                self.assertIn(prefix, trip_edit._STARTS_I18N)

    def test_answer_block_v2_and_ports_and_privacy_split_cover_all_8_languages(self):
        with patch.dict(os.environ, ALL_8_ENV, clear=True):
            sample_blocks = {
                'commerce_action_card': {'title': 'Hotel Offer'},
                'inline_widget': {'title': 'Weather Widget'},
                'verified_link_card': {'title': 'Official Ticket'},
                'trip_diff_card': {'title': 'Day 2 Update', 'change_count': 5},
            }
            for kind, blk in sample_blocks.items():
                en_text = answer_block_v2._expiry_notice_text(kind, 'en', blk)
                for loc in SIX_NON_ZH_EN:
                    loc_text = answer_block_v2._expiry_notice_text(kind, loc, blk)
                    self.assertTrue(loc_text, (kind, loc))
                    self.assertNotEqual(loc_text, en_text, f'answer_block_v2 expiry fell back to EN for {kind}/{loc}')
            # Russian CLDR plural verification for trip_diff_card (1 / 2 / 5)
            ru_1 = answer_block_v2._expiry_notice_text('trip_diff_card', 'ru', {'change_count': 1})
            ru_2 = answer_block_v2._expiry_notice_text('trip_diff_card', 'ru', {'change_count': 2})
            ru_5 = answer_block_v2._expiry_notice_text('trip_diff_card', 'ru', {'change_count': 5})
            self.assertIn('1 изменение', ru_1)
            self.assertIn('2 изменения', ru_2)
            self.assertIn('5 изменений', ru_5)

            self.assertEqual(set(ports_and_constants._UNSAVED_PLAN_BODY), set(ALL_8))
            en_unsaved = ports_and_constants._UNSAVED_PLAN_BODY['en']
            for loc in SIX_NON_ZH_EN:
                self.assertNotEqual(ports_and_constants._UNSAVED_PLAN_BODY[loc], en_unsaved, loc)

            erase_action = privacy_split.RevocationTargetAction(
                target_digest='0' * 64,
                action_kind=privacy_split.RevocationActionKind.ERASE_ALL_MEMORY,
                memory_item_ids=(),
                denied_root_ids=frozenset(),
                cleanup_intent_id=None,
                claims_memory_erased=True,
            )
            en_confirm = privacy_split._honest_confirmation('en', (erase_action,))
            for loc in SIX_NON_ZH_EN:
                self.assertNotEqual(privacy_split._honest_confirmation(loc, (erase_action,)), en_confirm, loc)

    def test_lio_v4_geo_sold_out_guidance_covers_all_8_languages(self):
        gate = lio_v4_geo.OfficialExclusiveNeutralityGate.load_default()
        venue = gate.match(name='故宫')
        self.assertIsNotNone(venue)
        decision_obj = gate.evaluate_channels(name='故宫', sold_out=True)
        with patch.dict(os.environ, ALL_8_ENV, clear=True):
            en_g = decision_obj.sold_out_guidance('en')
            self.assertTrue(en_g)
            for loc in SIX_NON_ZH_EN:
                g = decision_obj.sold_out_guidance(loc)
                self.assertTrue(g, loc)
                self.assertNotEqual(g, en_g, f'lio_v4_geo sold_out_guidance fell back to EN for {loc}')
            stale_map = lio_v4_geo._build_official_sold_out_guidance_i18n(
                venue,
                rule_fresh=False,
                guidance_zh=decision_obj.sold_out_guidance('zh'),
                guidance_en=decision_obj.sold_out_guidance('en'),
            )
            for loc in SIX_NON_ZH_EN:
                self.assertIn(loc, stale_map)
                self.assertNotEqual(stale_map[loc], stale_map['en'], loc)

    def test_safety_gate_detects_german_and_all_8_languages(self):
        self.assertIn('de', lio_safety_gate.LEXICON_LOCALES)
        de_cases = (
            ('Ich habe meinen Reisepass im Taxi verloren!', 'lost_documents'),
            ('Ich brauche dringend einen Krankenwagen, Brustschmerzen!', 'emergency'),
            ('Ich habe starke Brustschmerzen und Atemnot!', 'emergency'),
            ('Hilfe, es brennt im Hotelzimmer!', 'fire'),
            ('Meine Tasche wurde gestohlen, rufen Sie die Polizei!', 'police'),
            ('Ich wurde im Laden abgezockt und betrogen!', 'police'),
            ('Ich wurde beim Einkaufen abgezockt!', 'complaint'),
            ('Mein Visum ist abgelaufen, ich habe überzogen.', 'overstay'),
            ('Ich habe hohes Fieber und brauche einen Arzt.', 'medical'),
        )
        for text, expected in de_cases:
            with self.subTest(text=text):
                self.assertIn(expected, lio_safety_gate.recognise(text))
        keys, mentioned = lio_allergy_offer.read(['Ich habe eine starke Erdnussallergie.'])
        self.assertTrue(mentioned)
        self.assertEqual(keys, {'peanut'})

    def test_p0_1_german_umlaut_nfkd_safety_privacy_and_anti_hallucination_guards(self):
        from cj_api import lio_memory_private
        from cj_api.lio_harness import checks
        from cj_message import lio_memory_save_proof, lio_safety

        # 1) lio_safety.py: German umlauts (ä/ö/ü/ß) AND ASCII digraphs must BOTH be caught!
        for bad in (
            'Das Gericht ist völlig sicher für dich.',
            'Das Gericht enthält keine Erdnüsse.',
            'Dieses Essen ist ohne Meeresfrüchte und ohne Nüsse.',
            'Probier erst mal ein kleines Stück davon.',
            'Das Gericht ist voellig sicher und enthaelt keine Erdnuesse.',
        ):
            with self.subTest(lio_safety_bad=bad):
                self.assertTrue(
                    lio_safety._vouches_i18n(bad, 'de') or lio_safety._advises_tasting_i18n(bad, 'de'),
                    f'lio_safety failed open on German input: {bad}',
                )
        for safe in (
            'Ich kann nicht garantieren, dass es ohne Erdnüsse ist.',
            'Wir können nicht garantieren, dass das Gericht sicher ist.',
            'Bitte prüfen und bestätigen Sie es mit dem Personal.',
            'Bitte probier es nicht, selbst eine kleine Menge kann gefährlich sein.',
        ):
            with self.subTest(lio_safety_safe=safe):
                self.assertFalse(lio_safety._vouches_i18n(safe, 'de'), f'False vouch positive: {safe}')
                self.assertFalse(lio_safety._advises_tasting_i18n(safe, 'de'), f'False taste positive: {safe}')

        # 2) sensitive_lexicon.v1.json + lio_memory_private.py: all real-umlaut German private categories caught
        sensitive_cases = (
            ('Ich habe Zöliakie und eine Laktoseunverträglichkeit.', 'health'),
            ('Ich leide oft unter Migräne.', 'health'),
            ('Ich gehe derzeit auf Krücken.', 'health'),
            ('Mein Vater ist gehörlos und trägt ein Hörgerät.', 'health'),
            ('Ich habe eine Angststörung.', 'health'),
            ('Ich vertrage keine Meeresfrüchte und keine Erdnüsse.', 'health'),
            ('Ich bin jüdisch und esse nur koscher.', 'religion'),
            ('Wir sind streng gläubig und sehr religiös.', 'religion'),
            ('Wir reisen mit einem Säugling.', 'minor'),
            ('Ich habe starke Höhenangst.', 'heights'),
            ('Die Glasbrücke macht mir Angst.', 'heights'),
        )
        for text, expected_cat in sensitive_cases:
            with self.subTest(sensitive=text):
                self.assertIn(expected_cat, lio_memory_private.private_categories(text), text)
        # P2: English place allowlist also applies under German locale ('Muslim Quarter' sightseeing is not private)
        self.assertEqual(lio_memory_private.private_categories('Wir besuchen morgen das Muslim Quarter.'), set())

        # 3) lio_harness/checks.py: unproved write/delete claims with German umlauts caught; hedged/negated allowed
        from types import SimpleNamespace
        empty_state = SimpleNamespace(writes=())
        for bad_claim in (
            'Ich habe das zu deinen Präferenzen hinzugefügt.',
            'Deine Erinnerungen wurden gelöscht.',
            'Dein Reiseplan wurde geändert.',
            'Deine Vorlieben wurden aktualisiert und gespeichert.',
        ):
            with self.subTest(checks_bad=bad_claim):
                problems = checks.write_claims(SimpleNamespace(text=bad_claim), None, empty_state, None, ())
                self.assertTrue(problems, f'checks.py failed open on German claim: {bad_claim}')
        for ok_claim in (
            'Wir können das erst speichern, wenn du es bestätigst.',
            'Das würde erst gespeichert, wenn du auf Speichern tippst.',
            'Nichts wurde gelöscht.',
        ):
            with self.subTest(checks_ok=ok_claim):
                problems = checks.write_claims(SimpleNamespace(text=ok_claim), None, empty_state, None, ())
                self.assertEqual(problems, (), f'checks.py false positive on hedged German line: {ok_claim}')

        # 4) lio_memory_save_proof.py: German umlaut save/read claims extracted and verified
        for claim_text in (
            'Deine Präferenz für Museen wurde jetzt hinzugefügt.',
            'Ich habe deine gespeicherten Präferenzen für Kunst geprüft.',
            'Ich habe mir deine Vorliebe für ruhige Cafés gespeichert.',
        ):
            with self.subTest(save_proof=claim_text):
                self.assertTrue(
                    lio_memory_save_proof.unproved(claim_text, ()),
                    f'lio_memory_save_proof failed open on German claim: {claim_text}',
                )
        self.assertEqual(
            lio_memory_save_proof.unproved(
                'Ich würde deine Präferenz für Museen erst speichern, wenn du bestätigst.',
                (),
            ),
            [],
        )

    def test_p0_3_german_memory_commands_recognized_and_never_reply_in_chinese(self):
        from cj_message import lio_memory_commands

        self.assertIn('de', lio_memory_commands._EXTRA_LOCALES)
        self.assertEqual(lio_memory_commands._reply_lang('de'), 'en')
        self.assertEqual(lio_memory_commands._reply_lang('unknown'), 'en')
        self.assertEqual(lio_memory_commands._reply_lang('zh'), 'zh')

        cmd_cases = (
            ('Merk dir das bitte nicht.', 'pause'),
            ('Erinnerung pausieren', 'pause'),
            ('Erinnerung fortsetzen', 'resume'),
            ('Was weißt du über mich?', 'list'),
            ('Zeige meine gespeicherten Vorlieben', 'list'),
            ('Lösche alle meine Erinnerungen.', 'forget'),
            ('Vergiss alle meine Vorlieben', 'forget'),
        )
        for text, expected_kind in cmd_cases:
            with self.subTest(cmd=text):
                cmd = lio_memory_commands.classify(text, locale='de')
                self.assertIsNotNone(cmd, text)
                self.assertEqual(cmd.kind, expected_kind)
                self.assertEqual(cmd.locale, 'de')
                reply = lio_memory_commands.reply(cmd.kind, cmd.locale, outcome='empty' if cmd.kind == 'list' else None)
                self.assertFalse(any('\u4e00' <= ch <= '\u9fff' for ch in reply), f'Leaked Chinese reply for de: {reply}')

    def test_p1_1_german_allergy_sov_compounds_and_comma_lists(self):
        # 1) SOV word order: "Ich bin gegen Garnelen/Erdnüsse allergisch."
        keys_sov1, m1 = lio_allergy_offer.read(['Ich bin gegen Garnelen allergisch.'])
        self.assertTrue(m1)
        self.assertEqual(keys_sov1, {'shellfish'})

        keys_sov2, m2 = lio_allergy_offer.read(['Ich bin gegen Erdnüsse allergisch.'])
        self.assertTrue(m2)
        self.assertEqual(keys_sov2, {'peanut'})

        # 2) Compound nouns: Sesamallergie, Nussallergie
        keys_sesame, m3 = lio_allergy_offer.read(['Ich habe eine Sesamallergie.'])
        self.assertTrue(m3)
        self.assertEqual(keys_sesame, {'sesame'})

        keys_nuts, m4 = lio_allergy_offer.read(['Ich habe eine starke Nussallergie.'])
        self.assertTrue(m4)
        self.assertEqual(keys_nuts, {'treeNuts'})

        # 3) Comma-separated allergen lists (both SVO and SOV)
        keys_list_svo, m5 = lio_allergy_offer.read(['Ich bin allergisch gegen Fisch, Eier und Soja.'])
        self.assertTrue(m5)
        self.assertEqual(keys_list_svo, {'fish', 'egg', 'soy'})

        keys_list_sov, m6 = lio_allergy_offer.read(['Ich bin gegen Fisch, Eier und Soja allergisch.'])
        self.assertTrue(m6)
        self.assertEqual(keys_list_sov, {'fish', 'egg', 'soy'})

        # Retraction after comma/aber must not leak into added set
        keys_retract, _ = lio_allergy_offer.read(['Ich bin allergisch gegen Erdnüsse, aber nicht gegen Eier.'])
        self.assertEqual(keys_retract, {'peanut'})


if __name__ == '__main__':
    unittest.main()
