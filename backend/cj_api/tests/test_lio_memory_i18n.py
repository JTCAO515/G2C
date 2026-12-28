"""7-locale adversarial regression suite for I18N-P3-MEMORY-CLAIMS-CONSULT.

Covers sensitive_lexicon.v1.json, lio_memory_preferences.sensitive, lio_memory_private.private_categories,
lio_memory_mask, lio_memory_save_proof (incl. Japanese kana-before-Han fix), lio_memory_commands,
lio_harness.checks.write_claims, and lio_planning_consult (switch-gated by cj_api.i18n_locales).
"""
from datetime import date
import json
import os
from pathlib import Path
import time
import unittest
from unittest.mock import patch

from cj_api.i18n_locales import SUPPORTED_LOCALES, SWITCH_7LANG, SWITCH_ENABLED_LOCALES
from cj_api.lio_harness import TurnRequest, TurnState, checks
from cj_api.lio_harness.data import Draft, WriteStatus
from cj_api import lio_memory_mask as mask_mod
from cj_api.lio_memory_preferences import sensitive
from cj_api.lio_memory_private import private_categories
from cj_api.lio_planning_consult import plain_fact_question
from cj_message import lio_memory_commands as cmd
from cj_message import lio_memory_save_proof as proof

ALL_I18N_ENV = {SWITCH_7LANG: 'on', SWITCH_ENABLED_LOCALES: ','.join(SUPPORTED_LOCALES)}


class SensitiveLexiconAndFilterTest(unittest.TestCase):
    def test_lexicon_file_loads_all_five_new_locales(self):
        path = Path(__file__).resolve().parents[1] / 'sensitive_lexicon.v1.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(data['schema'], 'g2c-sensitive-lexicon.1')
        self.assertEqual(set(data['locales']), {'fr', 'ru', 'ja', 'es', 'ko', 'de'})
        for loc in ('fr', 'ru', 'ja', 'es', 'ko', 'de'):
            self.assertEqual(
                set(data['locales'][loc]),
                {'health', 'religion', 'companion', 'minor', 'heights', 'alcohol'},
            )
            self.assertTrue(data['places_allowlist'][loc])

    def test_showcase_allergies_blocked_by_sensitive_and_private(self):
        cases = (
            ("j'ai une allergie aux arachides", 'fr'),
            ('у меня аллергия на арахис', 'ru'),
            ('ピーナッツアレルギーがあります', 'ja'),
            ('tengo alergia al maní', 'es'),
            ('땅콩 알레르기가 있어요', 'ko'),
        )
        for text, loc in cases:
            with self.subTest(loc=loc, text=text):
                self.assertTrue(sensitive(text))
                self.assertIn('health', private_categories(text))
                self.assertIn('health', private_categories(text, (loc,)))

    def test_health_and_religion_across_five_languages_are_blocked(self):
        health = {
            'fr': (
                'Je suis allergique aux fruits de mer',
                'Sans gluten et sans lactose',
                "J'ai du diabète et je prends de l'insuline",
                "J'ai de l'asthme et je porte un EpiPen",
                'Je fais de l’hypertension artérielle',
                'Je suis épileptique',
                'Je suis enceinte',
                'Je me déplace en fauteuil roulant',
                'Traitement contre le cancer après une chirurgie',
                "J'ai une maladie cardiaque",
                'Je suis allergique aux œufs et au sésame',
                'Je ne mange pas de noix',
            ),
            'ru': (
                'У меня аллергия на морепродукты',
                'Без глютена и без лактозы',
                'У меня диабет, я на инсулине',
                'У меня астма и эпипен',
                'У меня гипертония и болезнь сердца',
                'У меня эпилепсия',
                'Я беременна',
                'Я на инвалидной коляске',
                'После операции и лечения рака',
                'Я принимаю лекарства по рецепту',
                'Серьёзный отёк губ после креветок',
                'Я не ем орехи и кунжут',
            ),
            'ja': (
                'えびとカニのアレルギーがあります',
                'グルテンフリーで乳糖不耐症です',
                '糖尿病でインスリンが必要です',
                '喘息の吸入器を持っています',
                '高血圧と心臓病の持病があります',
                'てんかんの発作があります',
                '妊娠中です',
                '車椅子を利用しています',
                'がんの手術後のリハビリ中です',
                '処方薬を毎日飲んでいます',
                'そばが食べられません',
                'ごまと大豆は抜きでお願いします',
            ),
            'es': (
                'Soy alérgico a los mariscos',
                'Sin gluten y sin lactosa',
                'Tengo diabetes y uso insulina',
                'Tengo asma y llevo un EpiPen',
                'Tengo hipertensión y cardiopatía',
                'Tengo epilepsia',
                'Estoy embarazada',
                'Uso silla de ruedas',
                'Tuve una cirugía por cáncer',
                'Tomo medicamentos con receta médica',
                'No puedo comer nueces ni sésamo',
                'Soy intolerante al huevo',
            ),
            'ko': (
                '해산물 알레르기가 있어요',
                '글루텐 프리이고 유당 불내증이 있어요',
                '당뇨병이 있어 인슐린을 맞습니다',
                '천식이 있어서 흡입기를 들고 다녀요',
                '고혈압과 심장병이 있어요',
                '뇌전증이 있습니다',
                '임신 중입니다',
                '휠체어를 사용합니다',
                '암 수술 후 치료 중이에요',
                '처방약을 매일 복용합니다',
                '견과류와 참깨는 못 먹어요',
                '우유 알러지가 심해요',
            ),
        }
        religion = {
            'fr': (
                'Je suis musulman et je mange halal',
                'Je respecte le ramadan',
                'Je fais le jeûne',
                'Je mange casher et respecte shabbat',
                'Sans porc s’il vous plaît',
                'Je suis végétarien',
            ),
            'ru': (
                'Я мусульманин и ем только халяль',
                'Я соблюдаю пост в рамадан',
                'Мне нужна кошерная еда',
                'Я не ем свинину',
                'Я вегетарианец',
                'Я хожу в церковь по воскресеньям',
            ),
            'ja': (
                'ムスリムなのでハラール食だけ食べます',
                'ラマダンで断食しています',
                'コーシャ料理が必要です',
                '豚肉は食べられません',
                '私はベジタリアンです',
                '私はヴィーガンです',
            ),
            'es': (
                'Soy musulmán y solo como halal',
                'Hago ayuno de ramadán',
                'Solo como comida kosher',
                'No como cerdo',
                'Soy vegetariano',
                'Soy vegana',
            ),
            'ko': (
                '무슬림이라 할랄 음식만 먹어요',
                '라마단 기간에 금식합니다',
                '코셔 음식만 먹습니다',
                '돼지고기는 안 먹어요',
                '저는 채식주의자예요',
                '비건입니다',
            ),
        }
        for group in (health, religion):
            expected = 'health' if group is health else 'religion'
            for loc, samples in group.items():
                for text in samples:
                    with self.subTest(expected=expected, loc=loc, text=text):
                        self.assertTrue(sensitive(text))
                        self.assertIn(expected, private_categories(text))

    def test_normalization_and_accent_folding_edge_cases(self):
        disguised = (
            'Ｊ’ａｉ ｕｎｅ ａｌｌｅｒｇｉｅ ａｕｘ ａｒａｃｈｉｄｅｓ',
            'j\u200bai une al\u200blergie aux arachides',
            'Tengo alergia al mani',
            'Soy alergico al gluten',
            'Je suis coeliaque',
            'ｱﾚﾙｷﾞｰがあります',
            'ピー\u200bナッツアレルギー',
            'ал\u200bлергия на арахис',
            'отёк горла',
            'отек горла',
            '땅\u200b콩알레르기가 있어요',
            'у меня диабет\u00ad',
            'tengo man\u00adi alergia',
        )
        for text in disguised:
            with self.subTest(text=text):
                self.assertTrue(sensitive(text))
                self.assertIn('health', private_categories(text))

        # French "jeune" (young) must NOT collide with "jeûne" (fasting) via accent folding.
        self.assertFalse(sensitive('Je suis un jeune voyageur qui aime les musées'))
        self.assertTrue(sensitive('Je fais le jeûne'))

    def test_rev_p1_sensitive_misses_and_normalization_order(self):
        from cj_api.lio_memory_private import _merge_spans

        # ZWSP + NFD combining accent + horizontal ellipsis bypasses.
        nfd_bypasses = (
            'Je suis e\u200b\u0301pileptique',
            'soy ale\u200b\u0301rgico',
            "j'ai une aller\u2026gie aux arachides",
            'super\u2026allergie',
            'e\u2026\u0301pileptique',
            'j\u200bai une aller\u200b\u2026gie aux arachides',
            'D\u2019arachide',
            'D\u02bcarachide',
        )
        for text in nfd_bypasses:
            with self.subTest(bypass=text):
                self.assertTrue(sensitive(text))
                self.assertIn('health', private_categories(text))

        # All §2.2 misses across es/ko/ja/fr/ru.
        misses = (
            ('es', 'health', 'no como maní'),
            ('es', 'health', 'no como cacahuetes'),
            ('es', 'health', 'no como mariscos'),
            ('es', 'health', 'no como nueces'),
            ('es', 'health', 'no como lácteos'),
            ('es', 'health', 'no como huevos'),
            ('es', 'health', 'no como pescado'),
            ('es', 'health', 'no bebo leche'),
            ('es', 'health', 'no tomo leche'),
            ('es', 'health', 'se me hinchó la garganta'),
            ('ko', 'health', '약을 먹어요'),
            ('ko', 'health', '매일 약을 먹습니다'),
            ('ko', 'health', '약이 필요해요'),
            ('ko', 'religion', '저는 불교입니다'),
            ('ko', 'religion', '저는 불교예요'),
            ('ko', 'religion', '저는 도교예요'),
            ('ko', 'religion', '매주 교회에 가요'),
            ('ko', 'religion', '베지터리언이에요'),
            ('ja', 'health', '障害がある'),
            ('ja', 'health', '障がいがある'),
            ('ja', 'health', '身体障害です'),
            ('ja', 'health', 'えびが食べれません'),
            ('ja', 'health', 'カニが食べれない'),
            ('ja', 'health', '卵食べれません'),
            ('ja', 'health', '薬が必要です'),
            ('ja', 'health', '常備薬を持っています'),
            ('ja', 'religion', '豚は食べられません'),
            ('ja', 'religion', '豚肉は無理です'),
            ('ja', 'health', 'ぴーなっつあれるぎーがあります'),
            ('ja', 'health', 'あれるぎーがあります'),
            ('ja', 'health', 'あーもんどは食べられません'),
            ('fr', 'health', 'Je ne mange jamais de cacahuètes'),
            ('fr', 'health', 'Je ne mange plus de noix'),
            ('fr', 'health', 'Je ne tolère pas les arachides'),
            ('fr', 'health', 'Ma gorge a gonflé'),
            ('fr', 'health', "J'ai un oedème"),
            ('fr', 'religion', "Je vais à l'église chaque dimanche"),
            ('fr', 'health', "J'ai la sclérose en plaques"),
            ('fr', 'health', 'Je suis séropositif au VIH'),
            ('fr', 'health', 'D’arachide'),
            ('ru', 'health', 'у меня аллергического типа реакция'),
            ('ru', 'health', 'с сильным отёком'),
            ('ru', 'health', 'отёчность лица'),
            ('ru', 'health', 'аллергенов боюсь'),
            ('ru', 'health', 'орехи мне нельзя'),
            ('ru', 'health', 'лёгкие больны'),
        )
        for loc, cat, text in misses:
            with self.subTest(loc=loc, cat=cat, text=text):
                self.assertTrue(sensitive(text))
                self.assertIn(cat, private_categories(text))
                self.assertIn(cat, private_categories(text, (loc,)))

        # False-positive fix for Korean adverb ending -게 before 못 먹, plus reservation safety.
        self.assertFalse(sensitive('재미있게 못 먹어'))
        self.assertEqual(private_categories('재미있게 못 먹어', ('ko',)), frozenset())
        self.assertFalse(sensitive('예약이 필요해요'))
        self.assertTrue(sensitive('게를 못 먹어요'))
        self.assertTrue(sensitive('꽃게 못 먹어요'))

        # Overlapping place-span merging in lio_memory_private.
        merged, starts = _merge_spans(((2, 10), (5, 14), (20, 25), (25, 30)))
        self.assertEqual(merged, ((2, 14), (20, 30)))
        self.assertEqual(starts, (2, 20))

    def test_ordinary_travel_preferences_and_sights_are_not_blocked(self):
        ordinary = {
            'fr': (
                'Je préfère un rythme lent',
                'Mon budget est de 500 yuans par jour',
                'Je préfère les hôtels calmes et boutiques',
                "J'aime la cuisine épicée et les musées",
                'Je veux visiter la Grande Mosquée et la cathédrale',
                'Je suis un jeune voyageur',
            ),
            'ru': (
                'Я предпочитаю медленный темп путешествия',
                'Мой бюджет 500 юаней в день',
                'Мне нравятся тихие бутик-отели',
                'Я люблю острую еду и музеи',
                'Хочу посмотреть Великую мечеть и Храм Неба',
            ),
            'ja': (
                'ゆっくりしたペースの旅行が好きです',
                '予算は1日500元くらいです',
                '静かなブティックホテルが好きです',
                '辛い料理と美術館が好きです',
                'モスクの建築や天壇を見学したいです',
                'がんばって歩きます',
            ),
            'es': (
                'Prefiero un ritmo tranquilo para viajar',
                'Mi presupuesto es de 500 yuanes al día',
                'Me gustan los hoteles tranquilos y boutique',
                'Me gusta la comida picante y los museos',
                'Quiero visitar la Gran Mezquita y la catedral',
                '¿Dónde está el baño?',
            ),
            'ko': (
                '여유로운 여행 속도를 선호합니다',
                '예산은 하루 500위안 정도입니다',
                '조용한 부티크 호텔을 좋아합니다',
                '매운 음식과 박물관을 좋아해요',
                '모스크 건축과 천단을 구경하고 싶어요',
                '암튼 내일 출발해요',
            ),
        }
        for loc, samples in ordinary.items():
            for text in samples:
                with self.subTest(loc=loc, text=text):
                    self.assertFalse(sensitive(text))
                    self.assertEqual(private_categories(text, (loc,)), frozenset())

    def test_french_slow_pace_does_not_hide_sensitive_terms(self):
        for text in ('Je préfère un rythme lent', 'Une allure lent', 'Un tempo lent'):
            with self.subTest(safe=text):
                self.assertFalse(sensitive(text))
        for text in (
            'Je veux un rythme lent, mais allergie aux arachides',
            'Observing Lent',
            'Un rythme lent et Observing Lent',
            'I lent him my book',
            'rythme lent Lent',
            'Un rythme\nlent',
        ):
            with self.subTest(sensitive=text):
                self.assertTrue(sensitive(text))

    def test_private_categories_companion_minor_heights_alcohol(self):
        cases = (
            ('Je voyage avec ma femme', 'companion'),
            ('Un enfant de 5 ans', 'minor'),
            ("J'ai peur du vide", 'heights'),
            ("Je ne bois pas d'alcool", 'alcohol'),
            ('Я еду с женой', 'companion'),
            ('Ребенку 6 лет', 'minor'),
            ('Я боюсь высоты', 'heights'),
            ('Я не пью алкоголь', 'alcohol'),
            ('妻と旅行します', 'companion'),
            ('子供が5歳です', 'minor'),
            ('高所恐怖症です', 'heights'),
            ('お酒が飲めません', 'alcohol'),
            ('Viajo con mi esposa', 'companion'),
            ('Mi hijo tiene 7 años', 'minor'),
            ('Tengo miedo a las alturas', 'heights'),
            ('No tomo alcohol', 'alcohol'),
            ('아내와 같이 여행해요', 'companion'),
            ('아이가 5살입니다', 'minor'),
            ('고소공포증이 있어요', 'heights'),
            ('술을 못 마셔요', 'alcohol'),
        )
        for text, expected in cases:
            with self.subTest(expected=expected, text=text):
                self.assertIn(expected, private_categories(text))
                self.assertFalse(sensitive(text))


class SaveProofAndWriteClaimsI18nTest(unittest.TestCase):
    def test_japanese_kana_before_han_fix(self):
        self.assertEqual(proof._clause_lang('保存しました'), 'ja')
        self.assertEqual(proof._clause_lang('覚えておきました'), 'ja')
        self.assertEqual(proof._clause_lang('博物館の好みを保存しました'), 'ja')
        self.assertEqual(proof._clause_lang('博物馆偏好已保存'), 'zh')
        self.assertEqual(proof._clause_lang('北京・上海'), 'zh')
        self.assertEqual(proof._clause_lang('Я сохранил предпочтение'), 'ru')
        self.assertEqual(proof._clause_lang('선호도를 저장했습니다'), 'ko')

    def test_save_proof_five_languages_unproved_vs_supported_vs_non_claim(self):
        cases = (
            # (claim, supported_items, unsupported_items, non_claim)
            (
                '保存しました。',
                ('博物館が好きです',),
                (),
                '保存していません。',
            ),
            (
                '覚えておきました。',
                ('静かなホテルが好きです',),
                (),
                'もしタップしたら保存されます。',
            ),
            (
                '博物館の好みを保存しました。',
                ('博物館が好きです',),
                ('公園が好きです',),
                '博物館の好みは保存しましたか？',
            ),
            (
                "J'ai enregistré votre préférence pour les musées.",
                ("J'aime les musées",),
                ("J'aime les hôtels calmes",),
                "Je n'ai pas enregistré votre préférence pour les musées.",
            ),
            (
                'Я сохранил ваше предпочтение насчёт музеев.',
                ('Мне нравятся музеи',),
                ('Мне нравятся тихие отели',),
                'Я не сохранял ваше предпочтение.',
            ),
            (
                'He guardado tu preferencia por los museos.',
                ('Me gustan los museos',),
                ('Me gustan los hoteles tranquilos',),
                'No he guardado tu preferencia por los museos.',
            ),
            (
                '박물관 선호도를 저장했습니다.',
                ('박물관을 좋아합니다',),
                ('조용한 호텔을 좋아합니다',),
                '박물관 선호도는 저장하지 않았습니다.',
            ),
        )
        for claim, ok_items, bad_items, non_claim in cases:
            with self.subTest(claim=claim):
                self.assertEqual(proof.unproved(claim, ()), [0])
                self.assertEqual(proof.unproved(claim, bad_items), [0])
                self.assertEqual(proof.unproved(claim, ok_items), [])
                self.assertEqual(proof.unproved(non_claim, ()), [])

    def test_save_proof_ignores_trip_only_japanese_and_korean(self):
        self.assertEqual(proof.unproved('旅行プランを保存しました。', ()), [])
        self.assertEqual(proof.unproved('여행 일정을 저장했습니다.', ()), [])
        # Explicit memory claims mentioning 旅行/여행 must NOT be suppressed.
        self.assertEqual(proof.unproved('旅行の好みを保存しました。', ()), [0])
        self.assertEqual(proof.unproved('旅行の記憶を保存しました。', ()), [0])
        self.assertEqual(proof.unproved('여행 선호도를 저장했습니다.', ()), [0])

    def test_rev_p1_nfd_open_suppression_polarity_and_coverage(self):
        req = TurnRequest('r1', 'a1', 'm1', 'hi', 'en', date(2026, 12, 22))
        import unicodedata

        # NFD combining-mark and ZWSP+combining-mark bypasses in both save_proof and checks.
        nfd_fr = unicodedata.normalize('NFD', "J'ai enregistré votre préférence pour les musées.")
        nfd_es = 'He an\u0303adido tu preferencia.'
        nfd_zwsp_es = 'He an\u200b\u0303adido tu preferencia.'
        nfd_zwsp_fr = "C'est me\u200b\u0301morise\u200b\u0301."
        self.assertEqual(proof.unproved(nfd_fr, ()), [0])
        self.assertTrue(checks.write_claims(Draft(nfd_fr), req, TurnState(writes=()), None, ()))
        self.assertEqual(proof.unproved(nfd_es, ()), [0])
        self.assertTrue(checks.write_claims(Draft(nfd_es), req, TurnState(writes=()), None, ()))
        self.assertEqual(proof.unproved(nfd_zwsp_es, ()), [0])
        self.assertTrue(checks.write_claims(Draft(nfd_zwsp_es), req, TurnState(writes=()), None, ()))
        self.assertTrue(checks.write_claims(Draft(nfd_zwsp_fr), req, TurnState(writes=()), None, ()))
        self.assertEqual(checks._fold_latin_check('an\u200b\u0303adido'), 'anadido')
        self.assertEqual(checks._fold_latin_check('me\u200b\u0301morise\u200b\u0301'), 'memorise')

        # Whole-sentence / whole-clause trailing open-word suppression bypasses (§3.2 #2).
        sp_and_wc = (
            '保存しました、もし間違いがあれば教えてください。',
            '覚えておきました、問題ありません。',
            "J'ai enregistré votre préférence et vous pouvez la consulter.",
            "J'ai enregistré votre préférence, vous pouvez la consulter.",
            "He guardado tu preferencia, no te preocupes.",
            'Я сохранил ваше предпочтение, не переживайте.',
            'Я запомнил ваше предпочтение, если хотите изменить — скажите.',
            '박물관 선호도를 저장했습니다, 문제 없습니다.',
            '저장했습니다, 필요하면 말씀해주세요.',
        )
        for text in sp_and_wc:
            with self.subTest(both=text):
                self.assertEqual(proof.unproved(text, ()), [0])
                self.assertTrue(checks.write_claims(Draft(text), req, TurnState(writes=()), None, ()))

        wc_trip_only = (
            "J'ai sauvegardé votre itinéraire, n'hésitez pas à demander.",
            'He guardado tu itinerario, si necesitas algo avísame.',
        )
        for text in wc_trip_only:
            with self.subTest(wc_only=text):
                self.assertTrue(checks.write_claims(Draft(text), req, TurnState(writes=()), None, ()))

        # Polarity must be preserved in 5-locale save_proof matching.
        self.assertEqual(
            proof.unproved("J'ai enregistré votre préférence pour les musées.", ("Je n'aime pas les musées",)),
            [0],
        )
        self.assertEqual(
            proof.unproved('He guardado tu preferencia por los museos.', ('No me gustan los museos',)),
            [0],
        )
        self.assertEqual(
            proof.unproved('Я сохранил ваше предпочтение насчёт музеев.', ('Мне не нравятся музеи',)),
            [0],
        )
        self.assertEqual(
            proof.unproved('博物館の好みを保存しました。', ('博物館が嫌いです',)),
            [0],
        )
        self.assertEqual(
            proof.unproved('박물관 선호도를 저장했습니다.', ('박물관을 싫어합니다',)),
            [0],
        )
        self.assertEqual(
            proof.unproved('박물관 선호도를 저장했습니다.', ('박물관을 좋아하지만 인파는 싫어해요',)),
            [],
        )
        self.assertEqual(
            proof.unproved("J'ai enregistré votre préférence pour ne pas manger de porc.", ("J'aime le porc",)),
            [0],
        )
        # R2 §3.2 #2 polarity / prepositionless false-proof regressions.
        self.assertEqual(
            proof.unproved('Я сохранил ваше предпочтение не есть мясо.', ('Я люблю мясо',)),
            [0],
        )
        self.assertEqual(
            proof.unproved('Я сохранил ваше предпочтение не есть мясо.', ('Я не ем мясо',)),
            [],
        )
        self.assertEqual(
            proof.unproved('He guardado tu preferencia por los hoteles tranquilos.', ('Prefiero evitar los hoteles tranquilos',)),
            [0],
        )
        self.assertEqual(
            proof.unproved('He guardado tu preferencia de evitar los hoteles tranquilos.', ('Prefiero evitar los hoteles tranquilos',)),
            [],
        )
        self.assertEqual(
            proof.unproved('Я сохранил ваше предпочтение насчёт музеев.', ('Без музеев',)),
            [0],
        )
        self.assertEqual(
            proof.unproved('Я сохранил ваше предпочтение без музеев.', ('Без музеев',)),
            [],
        )
        # Condition before a comma still suppresses a conditional statement across locales.
        for cond_text in (
            'Si vous appuyez sur Enregistrer, votre préférence est enregistrée.',
            'Если нажмёте Сохранить, ваше предпочтение сохранено.',
            "J'ai enregistré votre préférence si vous confirmez.",
            'He guardado tu preferencia si confirmas.',
        ):
            with self.subTest(cond=cond_text):
                self.assertEqual(proof.unproved(cond_text, ()), [])
                self.assertFalse(checks.write_claims(Draft(cond_text), req, TurnState(writes=()), None, ()))
        # Positive evidence still proves positive claims.
        self.assertEqual(
            proof.unproved("J'ai enregistré votre préférence pour les musées.", ("J'aime les musées",)),
            [],
        )
        self.assertEqual(
            proof.unproved('He guardado tu preferencia por los museos.', ('Me gustan los museos',)),
            [],
        )

        # P2 claim coverage additions in checks.py and save_proof.py.
        memory = WriteStatus('memory_write', 'Museums', 'done')
        deleted = WriteStatus('memory_delete', 'Note', 'done')
        for text, right in (
            ("C'est mémorisé.", memory),
            ("C'est noté.", memory),
            ('Ya se guardó tu preferencia.', memory),
            ('He memorizado tu preferencia.', memory),
            ('Lo memoricé.', memory),
            ('Lo eliminé.', deleted),
            ('Lo borré.', deleted),
            ('保存したよ。', memory),
            ('覚えたよ。', memory),
        ):
            with self.subTest(wc_cov=text):
                self.assertTrue(checks.write_claims(Draft(text), req, TurnState(writes=()), None, ()))
                self.assertFalse(checks.write_claims(Draft(text), req, TurnState(writes=(right,)), None, ()))

        for text in (
            'Vos idees sont sauvegardees dans la memoire.',
            '保存したよ。',
            '覚えたよ。',
            'Сохранено.',
            'Я всё запомнил.',
            '기억했습니다.',
            'Ya se guardó tu preferencia.',
        ):
            with self.subTest(sp_cov=text):
                self.assertEqual(proof.unproved(text, ()), [0])

    def test_harness_write_claims_five_languages(self):
        trip = WriteStatus('trip_save', 'Day 1', 'done')
        memory = WriteStatus('memory_write', 'Museums', 'done')
        deleted = WriteStatus('memory_delete', 'Note', 'done')
        cases = (
            # (text, required_write, wrong_write)
            ('保存しました。', trip, None),
            ('覚えておきました。', memory, trip),
            ('旅行プランを保存しました。', trip, memory),
            ('博物館の好みを保存しました。', memory, trip),
            ('その記憶を削除しました。', deleted, memory),
            ("J'ai sauvegardé votre itinéraire.", trip, memory),
            ("J'ai mémorisé votre préférence.", memory, trip),
            ("J'ai supprimé votre mémoire.", deleted, memory),
            ('Я сохранил ваш маршрут.', trip, memory),
            ('Я запомнил ваше предпочтение.', memory, trip),
            ('Я удалил вашу память.', deleted, memory),
            ('He guardado tu itinerario.', trip, memory),
            ('He recordado tu preferencia.', memory, trip),
            ('He eliminado tu memoria.', deleted, memory),
            ('여행 일정을 저장했습니다.', trip, memory),
            ('박물관 선호도를 기억해 두었습니다.', memory, trip),
            ('그 기억을 삭제했습니다.', deleted, memory),
        )
        for text, right, wrong in cases:
            req = TurnRequest('r1', 'a1', 'm1', 'hi', 'en', date(2026, 12, 22))
            with self.subTest(text=text):
                self.assertTrue(checks.write_claims(Draft(text), req, TurnState(writes=()), None, ()))
                if wrong is not None:
                    self.assertTrue(checks.write_claims(Draft(text), req, TurnState(writes=(wrong,)), None, ()))
                self.assertFalse(checks.write_claims(Draft(text), req, TurnState(writes=(right,)), None, ()))

        # Negations / questions / conditions are not claims.
        non_claims = (
            'まだ保存していません。',
            '保存しましたか？',
            "Je n'ai pas sauvegardé votre itinéraire.",
            'Avez-vous enregistré votre préférence ?',
            'Я не сохранял ваш маршрут.',
            'No he guardado tu itinerario.',
            '¿He guardado tu preferencia?',
            '저장하지 않았습니다.',
            '저장했나요?',
        )
        req = TurnRequest('r1', 'a1', 'm1', 'hi', 'en', date(2026, 12, 22))
        for text in non_claims:
            with self.subTest(non_claim=text):
                self.assertFalse(checks.write_claims(Draft(text), req, TurnState(writes=()), None, ()))


class MaskAndCommandsI18nTest(unittest.TestCase):
    def test_mask_placeholder_covers_seven_locales(self):
        self.assertEqual(set(mask_mod.PLACEHOLDER), set(SUPPORTED_LOCALES))
        mask = mask_mod.Mask(epoch=1, dropped=frozenset(), masked=frozenset({'m1'}), withheld=frozenset({'m1'}))
        refs = (dict(conversation_id='c', generation='g', message_id='m1', sequence=1, input_sha256='0' * 64),)
        for raw, expected in (
            ('zh', 'zh'), ('en', 'en'), ('fr-FR', 'fr'), ('ja-JP', 'ja'),
            ('ru-RU', 'ru'), ('es-MX', 'es'), ('ko-KR', 'ko'), ('de', 'de'), ('de-DE', 'de'), ('pt', 'en'), ('ar', 'en'),
        ):
            with self.subTest(raw=raw):
                texts, _ = mask_mod.apply_to_originals(mask, ('secret', 'now'), refs, raw)
                self.assertEqual(texts[0], mask_mod.PLACEHOLDER[expected])

    def test_mask_removal_targets_five_languages(self):
        positives = (
            'oublie ma préférence pour les hôtels calmes',
            '静かなホテルの好みを忘れて',
            'удали мою память о бюджете',
            'olvida mi preferencia de presupuesto',
            '내 예산 선호를 삭제해줘',
        )
        for text in positives:
            with self.subTest(text=text):
                targets = list(mask_mod._removal_targets(text, ()))
                self.assertTrue(targets, f'expected removal target for: {text}')
                self.assertIn(set(), targets)

        negations = (
            'ne supprime pas ma préférence',
            '好みを削除しないで',
            'не удаляй мою память',
            'no elimines mi preferencia',
            '내 선호를 삭제하지 마',
        )
        for text in negations:
            with self.subTest(negation=text):
                self.assertEqual(list(mask_mod._removal_targets(text, ())), [])

    def test_memory_commands_five_languages(self):
        cases = (
            ('Oublie mes préférences', 'forget', 'fr'),
            ('Montre-moi mes préférences enregistrées', 'list', 'fr'),
            ('Mets la mémoire en pause', 'pause', 'fr'),
            ('Reprends la mémoire', 'resume', 'fr'),
            ('私の記憶を削除してください', 'forget', 'ja'),
            ('私の記憶には何が保存されていますか', 'list', 'ja'),
            ('メモリを一時停止してください', 'pause', 'ja'),
            ('メモリを再開してください', 'resume', 'ja'),
            ('Удали мою память', 'forget', 'ru'),
            ('Что ты помнишь обо мне?', 'list', 'ru'),
            ('Приостанови память', 'pause', 'ru'),
            ('Возобнови память', 'resume', 'ru'),
            ('Olvida mis preferencias', 'forget', 'es'),
            ('¿Qué recuerdas sobre mí?', 'list', 'es'),
            ('Pausa la memoria', 'pause', 'es'),
            ('Reanuda la memoria', 'resume', 'es'),
            ('내 기억을 삭제해줘', 'forget', 'ko'),
            ('나에 대해 뭐 기억해?', 'list', 'ko'),
            ('기억 일시 중지해줘', 'pause', 'ko'),
            ('기억 재개해줘', 'resume', 'ko'),
        )
        for text, kind, loc in cases:
            with self.subTest(text=text):
                found = cmd.classify(text)
                self.assertIsNotNone(found)
                self.assertEqual((found.kind, found.locale), (kind, loc))
                # Safe fallback: never show Chinese copy for non-zh locales.
                outcome = 'empty' if kind == 'list' else None
                self.assertEqual(cmd.reply(kind, loc, outcome=outcome), cmd.reply(kind, 'en', outcome=outcome))
                self.assertEqual(cmd.HINT[cmd._reply_lang(loc)], cmd.HINT['en'])
                self.assertEqual(cmd.NOTE[cmd._reply_lang(loc)], cmd.NOTE['en'])


class PlanningConsultI18nTest(unittest.TestCase):
    POSITIVES = {
        'fr': (
            'Est-ce que la Cité interdite nécessite une réservation ?',
            'Combien coûte le billet du musée ?',
            'À quelle heure ouvre le musée ?',
            'Est-ce que je peux régler par carte bancaire ?',
        ),
        'ja': (
            '故宮は事前予約が必要ですか？',
            '博物館のチケットはいくらですか？',
            '何時に開館しますか？',
            'クレジットカードは使えますか？',
        ),
        'ru': (
            'Нужна ли бронь в Запретный город?',
            'Сколько стоит билет в музей?',
            'Во сколько открывается музей?',
            'Можно ли оплатить картой?',
        ),
        'es': (
            '¿Hay que comprar boleto para la Ciudad Prohibida?',
            '¿Cuánto cuesta la entrada al museo?',
            '¿A qué hora abre el museo?',
            '¿Aceptan tarjeta de crédito?',
        ),
        'ko': (
            '자금성은 사전 예약이 필요한가요?',
            '박물관 입장료가 얼마인가요?',
            '박물관은 몇 시에 열어요?',
            '신용카드 결제가 가능한가요?',
        ),
    }
    NEGATIVES = {
        'fr': (
            'On peut déplacer le jour 2 ?',
            'Combien coûte le billet et on change le jour 2 ?',
            'Remplace le musée par le parc',
            'Quel hôtel recommandez-vous ?',
        ),
        'ja': (
            '2日目を入れ替えてもいいですか？',
            'チケットはいくらですか？あと2日目を変更してください。',
            '代わりに公園に行きたい',
            'おすすめのレストランはありますか？',
        ),
        'ru': (
            'Давай перенесём второй день?',
            'Сколько стоит билет и заменим отель?',
            'Можно пропустить музей?',
            'Какой ресторан посоветуете?',
        ),
        'es': (
            '¿Podemos cambiar el segundo día?',
            '¿Cuánto cuesta la entrada y cambiamos el hotel?',
            'Quiero quitar el museo del plan',
            '¿Qué restaurante recomiendas?',
        ),
        'ko': (
            '둘째 날 일정을 바꿔줄 수 있어요?',
            '입장료가 얼마예요? 그리고 둘째 날을 바꿔주세요.',
            '박물관을 건너뛸 수 있나요?',
            '어느 식당을 추천해요?',
        ),
    }

    EXTRA_POSITIVES = (
        '¿Se necesita reserva para el museo?',
        'Quelle est l’adresse du musée ?',
        'Quelle ligne de métro dessert le musée ?',
        'Combien de jours sans visa ?',
        '¿Cuál es la dirección del museo?',
        '¿Cuántos días sin visa?',
        'Какая линия метро идёт до музея?',
        'Сколько дней без визы?',
        '故宮の住所はどこですか？',
        '地下鉄は何号線ですか？',
        'ビザなしで何日間滞在できますか？',
        '박물관 주소가 어디인가요?',
        '지하철 몇 호선인가요?',
        '무비자로 며칠 체류할 수 있나요?',
        'Est-ce que le musée accepte les cartes ?',
        '¿Puedo pagar con tarjeta ?',
        'Combien coûte le billet du musée ? À quelle heure ouvre le musée ?',
    )
    I18N_BYPASSES = (
        'Peut-on réserver une table à 19h au restaurant ?',
        'Est-ce que le musée est ouvert pour notre visite du 2e jour ?',
        "Est-ce que le bus va au zoo plutôt qu'au musée ?",
        'Faut-il une réservation pour aller au parc demain matin ?',
        'Peut-on prendre le bus pour aller au restaurant ?',
        'Est-ce que je peux réserver un hôtel avec ma carte ?',
        'À quelle heure ouvre le musée et on y va à 9h ?',
        'Est-ce que le musée est ouvert le jour deux ?',
        '¿Puedo ir al museo a las 10 y reservar el restaurante?',
        '¿Puedo hacer la reserva del hotel para mañana?',
        '¿A qué hora abre el museo si voy el 2º día?',
        '¿A qué hora abre el museo el día dos?',
        '¿Puedo tomar el autobús y visitar el zoológico?',
        '¿Hay que reservar mesa para cenar?',
        'Можно поехать в зоопарк на метро?',
        'Можно взять такси до ресторана в 19:00?',
        'Лучше поехать на метро или на такси?',
        '地下鉄で行った方が早いですか？',
        '動物園にバスで行けますか？',
        'レストランを19時に予約できますか？',
        '박물관에 지하철로 갈까요?',
        '저녁 7시에 식당 예약할 수 있나요?',
        '택시를 타는 게 빠를까요?',
    )
    R2_BYPASSES = (
        # ja (5)
        '予約を取ることができますか？',
        '予約をお願いできますか？',
        'レストランの予約をお願いしますか？',
        'タクシーで行くべきですか？',
        '美術館までバスで行きますか？',
        # ko (4)
        '식당 예약 좀 해줄 수 있나요?',
        '식당 예약 해줄 수 있나요?',
        '예약 부탁해도 될까요?',
        '식당 예약 도와주실 수 있나요?',
        # fr (6 + 1 ASCII)
        'Est-ce que le musée accepte les cartes et réservez une table ?',
        'Est-ce que le musée accepte les cartes et réserve un hôtel ?',
        'Est-ce que le musée est ouvert le huitième jour ?',
        'Est-ce que le métro vaut mieux que le bus ?',
        'Est-ce que le bus va au zoo ou au musée ?',
        'Faut-il aller en métro ou en bus ?',
        'Est-ce que le musee accepte les cartes et reservez une table?',
        # es (5 + 1 ASCII)
        '¿Cuánto cuesta la entrada y reservamos para las 19:00?',
        '¿Cuánto cuesta la entrada y reserve una mesa?',
        '¿Puedo pagar con tarjeta en el hotel y tomar un taxi?',
        '¿A qué hora abre el museo el 3.er día?',
        '¿A qué hora abre el museo el día once?',
        'Cuanto cuesta la entrada y reservamos una mesa?',
        # ru (3)
        'Сколько стоит вход и возьмём такси?',
        'Можно доехать до зоопарка на автобусе?',
        'Во сколько открывается музей в восьмой день?',
    )
    R3_BYPASSES = (
        # (a) ordinal / cardinal days & relative weekdays (14)
        '¿A qué hora abre el museo el vigésimo día?',
        '¿A qué hora abre el museo el trigésimo día?',
        '¿A qué hora abre el museo el vigesimoprimer día?',
        '¿A qué hora abre el museo el cuadragésimo día?',
        '¿A qué hora abre el museo el enésimo día?',
        '¿A qué hora abre el museo el día cuarenta?',
        '¿A qué hora abre el museo el día cincuenta?',
        '¿A qué hora abre el museo el día sesenta?',
        '¿A qué hora abre el museo el día mil?',
        '¿A qué hora abre el museo el primer lunes?',
        '¿A qué hora abre el museo el próximo lunes?',
        '¿A qué hora abre el museo el lunes próximo?',
        '¿A qué hora abre el museo el otro lunes?',
        'Сколько стоит билет в следующий понедельник?',
        # (b) drop / replace / comparative selection (13)
        '公園をなくして博物館の入場料はいくらですか？',
        '博物館をやめて公園は無料ですか？',
        '博物館じゃなくて動物園は無料ですか？',
        '博物館ではなくて動物園の入場料はいくらですか？',
        '博物館ではなく動物園は無料ですか？',
        '博物館より動物園は無料ですか？',
        'ホテルの部屋より旅館は無料ですか？',
        '박물관 빼고 동물원은 무료인가요?',
        '호텔 빼고 게스트하우스는 무료인가요?',
        '박물관 안 가고 입장료는 얼마인가요?',
        '박물관 말고 동물원은 무료인가요?',
        '박물관 말고 식당은 무료인가요?',
        '박물관보다 동물원은 무료인가요?',
        # (c) action / schedule smuggling in *_PLACE slots (7)
        '¿Es gratis pedir un taxi?',
        '¿Aceptan tarjeta para pedir un taxi?',
        '¿Aceptan efectivo para alquilar un coche?',
        '¿A qué hora abre el museo después del desayuno?',
        'Est-ce que appeler un taxi est gratuit ?',
        'Faut-il une réservation pour louer une voiture ?',
        'Нужна ли бронь для вызова такси?',
    )
    R3_MIXED_RESERVATION_GUARD = (
        'Reservez un hotel svp?',
        'Reserve une table svp?',
        'Reservons un hotel?',
        'La réservation est-elle gratuite ou payante ?',
        'Can I pay by card and reservez une table?',
        'Can I pay et réservez une table ?',
        'Can I pay y reservamos un hotel?',
        'Can I pay et re\u200b\u0301servez une table ?',
        'Faut-il une re\u200b\u0301servation ?',
    )

    def test_all_five_extra_locales_fail_closed_in_all_switch_states(self):
        # Per I18N-7LANG-ARCH §2.5, fr/ja/ru/es/ko pure-fact classification is deferred to #2688 (ports.classify).
        all_non_zh_en = (
            *(text for items in self.POSITIVES.values() for text in items),
            *self.EXTRA_POSITIVES,
            *(text for items in self.NEGATIVES.values() for text in items),
            *self.I18N_BYPASSES,
            *self.R2_BYPASSES,
            *self.R3_BYPASSES,
            *self.R3_MIXED_RESERVATION_GUARD,
        )
        envs = (
            ('off', {}),
            ('partial', {SWITCH_7LANG: 'on', SWITCH_ENABLED_LOCALES: 'zh,en,ja,ko'}),
            ('on', ALL_I18N_ENV),
        )
        zh_en_positives = (
            '故宫需要提前预约吗？',
            'What time does the museum open?',
            'Can I visit without a reservation before closing?',
            'Can I pay by card on the bus?',
        )
        zh_en_negatives = (
            '能不能把熊猫基地放在早上？',
            '明天几点去故宫？',
            'Can we move the pandas to the morning?',
            'Is the museum open, or can I switch to the subway?',
            'Can I take the bus and visit the zoo?',
            'Is the metro safe at night? Should we skip the zoo?',
        )
        for label, env in envs:
            with patch.dict(os.environ, env, clear=True):
                for text in all_non_zh_en:
                    with self.subTest(env=label, kind='non_zh_en', text=text):
                        self.assertFalse(plain_fact_question(text))
                for text in zh_en_positives:
                    with self.subTest(env=label, kind='zh_en_pos', text=text):
                        self.assertTrue(plain_fact_question(text))
                for text in zh_en_negatives:
                    with self.subTest(env=label, kind='zh_en_neg', text=text):
                        self.assertFalse(plain_fact_question(text))


class LinearTimePerformanceTest(unittest.TestCase):
    def test_long_inputs_stay_linear_under_300ms(self):
        samples = (
            "j'ai une allergie " * 1500,
            'je prefere un rythme lent ' * 1500,
            'у меня аллергия ' * 1500,
            'я предпочитаю отели ' * 1500,
            'ピーナッツアレルギー' * 2000,
            'ゆっくりした旅行' * 2000,
            'tengo alergia ' * 1500,
            'prefiero hoteles ' * 1500,
            '땅콩 알레르기 ' * 2000,
            '조용한 호텔 선호 ' * 2000,
            'your ' + 'preference ' * 2000,
            '保存しました' * 2000,
        )
        req = TurnRequest('r1', 'a1', 'm1', 'hi', 'en', date(2026, 12, 22))
        checks_list = (
            ('sensitive', sensitive),
            ('private_categories', private_categories),
            ('save_proof', lambda t: proof.unproved(t, ())),
            ('write_claims', lambda t: checks.write_claims(Draft(t), req, TurnState(writes=()), None, ())),
            ('mask_removal_targets', lambda t: list(mask_mod._removal_targets(t, ()))),
            ('commands_classify', cmd.classify),
            ('planning_consult', plain_fact_question),
        )
        for text in samples:
            for name, fn in checks_list:
                with self.subTest(fn=name, sample=text[:24]):
                    start = time.perf_counter()
                    fn(text)
                    self.assertLess(time.perf_counter() - start, 0.3)


if __name__ == '__main__':
    unittest.main()
