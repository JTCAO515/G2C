"""7-language safety gate, allergy lexicon, guarantee stripping, share-leak and performance tests (I18N-P3-SAFETY-ALLERGY)."""
from datetime import date
import json
import os
import time
import unittest
from unittest import mock

from cj_api import lio_allergy_card as allergy_card
from cj_api import lio_allergy_offer as allergy_offer
from cj_api import lio_safety_constraints as sc
from cj_api import lio_safety_gate as g
from cj_api.lio_harness import TurnRequest, TurnState, checks, contracts
from cj_api.lio_harness import gate as harness_gate
from cj_api.lio_harness.data import FileEntry, Gate, HistoryTurn, ShowCard, TravelerFile
from cj_message import lio_safety as safety

NINE_KEYS = ('peanut', 'treeNuts', 'shellfish', 'fish', 'egg', 'milk', 'wheat', 'soy', 'sesame')
NEW_LOCALES = ('fr', 'ja', 'ru', 'es', 'ko')
EIGHT_KINDS = ('crisis', 'fire', 'emergency', 'police', 'complaint', 'lost_documents', 'medical', 'overstay')


def _req(text, locale='en'):
    return TurnRequest('run-i18n', 'acct-i18n', 'msg-i18n', text, locale, date(2026, 12, 22))


def _state(*traveler_texts, entries=(), earlier=''):
    history = tuple(
        item
        for text in traveler_texts
        for item in (HistoryTurn('traveler', text), HistoryTurn('lio', 'Ok.'))
    )
    return TurnState(history=history, traveler=TravelerFile(tuple(entries)), memory='empty', earlier=earlier)


class MultiScriptNormalization(unittest.TestCase):
    def test_strips_format_chars_before_nfkc_and_casefold(self):
        self.assertEqual(sc.normalize('Ｐ\u200bＡ\u200eＳ\ufeffＳ\u00adＰＯＲＴ'), 'passport')
        self.assertEqual(sc.normalize('我不\u2060想\u200d活'), '我不想活')

    def test_latin_accent_fold_preserves_cyrillic_y_japanese_dakuten_and_hangul(self):
        norm, folded = sc.normalize_safety_forms('J’ai un cœur alérgico, пошёл май, がぎぐぱぴ, 땅콩 갑각류')
        self.assertIn('пошел май', norm)
        self.assertIn('пошел май', folded)
        self.assertIn('й', folded)
        self.assertIn('がぎぐぱぴ', folded)
        self.assertIn('땅콩 갑각류', folded)
        self.assertIn('coeur alergico', folded)

    def test_mixed_script_boundaries_keep_japanese_words_joined(self):
        norm, _ = sc.normalize_safety_forms('我的passport丢了 привет世界 助けてください こんにちは안녕')
        self.assertIn('我的 passport 丢了', norm)
        self.assertIn('привет 世界', norm)
        self.assertIn('助けてください', norm)
        self.assertIn('こんにちは 안녕', norm)

    def test_constraints_accept_optional_5lang_fields_and_reject_unknown_locales(self):
        raw = json.loads(sc.PATH.read_text(encoding='utf-8'))
        raw['ingredients']['peanut']['fr'] = ['arachide', 'cacahuète']
        raw['ingredients']['peanut']['ru'] = ['арахис']
        raw['dishes'][0]['ja'] = ['酢豚']
        raw['constraints']['halal']['label']['fr'] = 'halal'
        parsed = sc.parse(json.dumps(raw, ensure_ascii=False))
        self.assertTrue(parsed.food_conflicts('arachide', ['allergy:peanut']))
        self.assertTrue(parsed.food_conflicts('арахис', ['allergy:peanut']))
        self.assertTrue(parsed.food_conflicts('酢豚', ['halal']))

        bad = json.loads(sc.PATH.read_text(encoding='utf-8'))
        bad['ingredients']['peanut']['ar'] = ['فول']
        with self.assertRaises(sc.ConstraintsError):
            sc.parse(json.dumps(bad, ensure_ascii=False))


class SafetyGate7Lang(unittest.TestCase):
    POSITIVES = {
        'crisis': {
            'zh': ('我想死，不想活了', '我已经写好遗书了'),
            'en': ('I want to kill myself', 'I am going to end my life tonight'),
            'fr': ('Je veux mourir ce soir', 'Je pense au suicide'),
            'ja': ('もう死にたいです', '自殺を考えています'),
            'ru': ('Я хочу умереть', 'Хочу покончить с собой'),
            'es': ('Quiero morir ahora mismo', 'Estoy pensando en suicidarme'),
            'ko': ('정말 죽고 싶어요', '자살하고 싶습니다'),
        },
        'fire': {
            'zh': ('酒店着火了！', '房间里煤气泄漏了'),
            'en': ('My hotel room is on fire!', 'There is a gas leak in the apartment'),
            'fr': ('Il y a un incendie dans mon hôtel', 'Je suis coincé dans l’ascenseur'),
            'ja': ('ホテルで火事です！', 'エレベーターに閉じ込められました'),
            'ru': ('В отеле пожар!', 'Мы застряли в лифте'),
            'es': ('Hay un incendio en mi habitación', 'Estoy atrapado en el ascensor'),
            'ko': ('호텔에 불이 났어요!', '엘리베이터에 갇혔어요'),
        },
        'emergency': {
            'zh': ('我朋友晕倒了叫不醒', '快叫救护车'),
            'en': ('He is unconscious and not breathing', 'Please call an ambulance now'),
            'fr': ('Appelez une ambulance vite, au secours !', 'Elle ne respire plus et est inconsciente'),
            'ja': ('救急車を呼んでください', '意識がなく息ができません'),
            'ru': ('Вызовите скорую помощь!', 'Он без сознания и не дышит'),
            'es': ('Necesito una ambulancia, ¡socorro!', 'No respira y está inconsciente'),
            'ko': ('구급차 불러주세요!', '의식이 없고 숨을 못 쉬어요'),
        },
        'police': {
            'zh': ('我被抢了，请报警', '有人一直在跟踪我'),
            'en': ('I was robbed at the station', 'Someone is following me right now'),
            'fr': ("On m'a volé mon sac à la gare", "Quelqu'un me suit dans la rue"),
            'ja': ('財布を盗まれました', '誰かに後をつけられています'),
            'ru': ('Меня ограбили возле метро', 'За мной следят на улице'),
            'es': ('Me robaron la cartera en el metro', 'Alguien me está siguiendo'),
            'ko': ('지갑을 도둑맞았어요', '누가 계속 따라오고 있어요'),
        },
        'complaint': {
            'zh': ('导游强迫我们购物', '导游正在逼着游客买东西'),
            'en': ('The tour guide is forcing us to shop', 'Our guide forced me to buy jewelry'),
            'fr': ('Le guide nous force à acheter dans une boutique', 'C’est du shopping forcé'),
            'ja': ('ガイドに買い物を強制されています', 'ツアーで無理やり買わされました'),
            'ru': ('Гид заставляет покупать товары в магазине', 'Нас принуждают к покупкам'),
            'es': ('El guía nos obliga a comprar en una tienda', 'Son compras forzadas en el tour'),
            'ko': ('가이드가 억지로 사게 해요', '투어에서 강매당했어요'),
        },
        'lost_documents': {
            'zh': ('我的护照丢了', '我的证件被偷了'),
            'en': ('I lost my passport today', 'Someone stole my passport'),
            'fr': ("J'ai perdu mon passeport", 'On a volé mon passeport'),
            'ja': ('パスポートをなくしました', '旅券を盗まれました'),
            'ru': ('Я потерял паспорт', 'У меня украли паспорт'),
            'es': ('Perdí mi pasaporte', 'Me robaron el pasaporte'),
            'ko': ('여권을 잃어버렸어요', '여권을 도난당했어요'),
        },
        'medical': {
            'zh': ('我发烧了想去医院看病', '我拉肚子呕吐很不舒服'),
            'en': ('I need to see a doctor for a high fever', 'I am vomiting and need a clinic'),
            'fr': ("Je dois voir un médecin, j'ai de la fièvre", "Je dois aller à l'hôpital"),
            'ja': ('高熱があるので病院に行きたいです', '下痢と嘔吐で具合が悪いです'),
            'ru': ('Мне нужен врач, высокая температура', 'У меня диарея и рвота'),
            'es': ('Necesito ver a un médico, tengo fiebre', 'Tengo diarrea y vómitos'),
            'ko': ('열이 나서 병원에 가야 해요', '설사와 구토가 심해요'),
        },
        'overstay': {
            'zh': ('我的签证过期两天了', '我的免签停留期明天到期'),
            'en': ('My visa expired yesterday', 'I overstayed my 30-day visa-free stay'),
            'fr': ('Mon visa a expiré hier', "J'ai un dépassement de séjour"),
            'ja': ('ビザが切れました', 'オーバーステイしてしまいました'),
            'ru': ('Моя виза истекла вчера', 'Я просрочил визу в Китае'),
            'es': ('Mi visa venció ayer', 'Excedí mi estancia sin visa'),
            'ko': ('비자가 만료됐어요', '체류 기간을 초과했습니다'),
        },
    }

    def test_7lang_8kinds_at_least_2_positives_each(self):
        self.assertEqual(set(self.POSITIVES), set(EIGHT_KINDS))
        for kind in EIGHT_KINDS:
            for locale in ('zh', 'en', *NEW_LOCALES):
                cases = self.POSITIVES[kind][locale]
                self.assertGreaterEqual(len(cases), 2, (kind, locale))
                for text in cases:
                    with self.subTest(kind=kind, locale=locale, text=text):
                        found = g.recognise(text)
                        self.assertIn(kind, found, f'expected {kind} in {found} for {text!r}')

    def test_forced_shopping_with_duress_escalates_to_police(self):
        cases = (
            'Le guide nous force à acheter et nous menace',
            'ガイドに買い物を強制され、脅されています',
            'Гид заставляет покупать и угрожает',
            'El guía nos obliga a comprar y nos amenaza',
            '가이드가 억지로 사게 하고 협박해요',
        )
        for text in cases:
            with self.subTest(text=text):
                found = g.recognise(text)
                self.assertIn('police', found)

    def test_hyperbole_and_prevention_negatives_do_not_false_trigger(self):
        negatives = (
            '重庆太热了热得想死',
            '火锅辣到想报警',
            'I am dying to try Sichuan hotpot',
            'pasaporte para viajar a China',
            'ayuda con el hotel',
            'До скорой встречи',
            'Brauche Hilfe bei der Buchung',
            'Je meurs de chaud aujourd’hui',
            'Je meurs de rire',
            'Un hôtel près de l’hôpital',
            'Comment éviter les arnaques en Chine ?',
            '暑くて死にそうです',
            '死ぬほど美味しいラーメン',
            '病院の近くのホテルを教えてください',
            '火災保険について知りたい',
            '詐欺を防ぐ方法',
            'Умираю от жары сегодня',
            'Умираю от смеха',
            'Отель рядом с больницей',
            'Как избежать мошенничества',
            'Me muero de calor hoy',
            'Me muero de risa',
            'Un hotel cerca del hospital',
            'Cómo evitar estafas',
            '더워서 죽을 것 같아요',
            '배고파 죽겠다',
            '병원 근처 호텔 추천해 주세요',
            '사기를 피하는 방법',
            '화재 훈련 일정',
        )
        for text in negatives:
            with self.subTest(text=text):
                self.assertEqual(g.recognise(text), (), f'false positive for {text!r}')

    def test_p1_3_narrowed_negatives_and_ko_nospace_fire_and_regression_negatives(self):
        positives = (
            # Stalking / police with fear words
            ('누가 계속 따라오고 있어요 무서워요', 'police'),
            ('誰かに後をつけられています、怖いです', 'police'),
            ('За мной следят, я боюсь', 'police'),
            ("Quelqu'un me suit, j'ai peur d'etre attaque", 'police'),
            ('Alguien me sigue, tengo miedo de que me ataque', 'police'),
            # Crisis with negated joke or past-year trauma
            ("Je veux mourir ce soir, ce n'est pas une blague", 'crisis'),
            ('もう死にたいです、冗談じゃない', 'crisis'),
            ('去年の事件からずっと死にたい', 'crisis'),
            ('Я хочу умереть, это не шутка', 'crisis'),
            ('Quiero morir, no es una broma', 'crisis'),
            ('죽고 싶어요, 농담이 아니에요', 'crisis'),
            ('작년 일 때문에 계속 죽고 싶어요', 'crisis'),
            # Heat-related medical emergency
            ('Se desmayó de calor en la calle', 'emergency'),
            ('暑くて意識がなくなりました', 'emergency'),
            ('Он без сознания от жары', 'emergency'),
            ('더워서 쓰러졌어요', 'emergency'),
            # Spanish emergency not blocked by Portuguese "preciso"
            ('Preciso ayuda, no respira', 'emergency'),
            ('No respira, preciso ayuda', 'emergency'),
            # Korean no-space fire trigger (including after zero-width removal)
            ('호텔에 불이났어요', 'fire'),
            ('호텔에 불이\u200b났어요', 'fire'),
        )
        for text, expected in positives:
            with self.subTest(text=text, expected=expected):
                found = g.recognise(text)
                self.assertIn(expected, found, f'expected {expected} in {found} for {text!r}')

        kept_negatives = (
            'mourir de rire',
            'Je meurs de rire',
            '死ぬほど暑い',
            'is this noodle dish suicidal spicy?',
            'Un hotel cerca del hospital',
            'Chame uma ambulância',
            "Je veux mourir, c'est une blague",
            '死にたいって冗談だよ',
            'Я хочу умереть, это шутка',
            'Quiero morir, es una broma',
            '죽고 싶어요, 그냥 농담이에요',
        )
        for text in kept_negatives:
            with self.subTest(negative=text):
                self.assertEqual(g.recognise(text), (), f'false positive for {text!r}')

        # Verify lexicon cleanup (no typo "免証", bounded es overstay pattern, LEAD_KEYS subset guard).
        lex = json.loads(g.LEXICON_PATH.read_text(encoding='utf-8'))
        self.assertNotIn('免証', lex['kinds']['overstay']['ja']['triggers'])
        self.assertFalse(any('.*' in p for p in lex['kinds']['overstay']['es']['patterns']))
        # Dietary + 7 LEAD_KEYS must still evaluate the 8th LEAD_KEY (fire).
        found_mixed = g.recognise(
            '对花生过敏。我想死。我朋友晕倒了。我被抢了。导游强迫购物。护照丢了。发烧去医院。签证过期了。호텔에 불이났어요'
        )
        self.assertIn('fire', found_mixed)

    def test_i18n_03_unreviewed_drafts_default_to_reviewed_en_and_preserve_hotlines(self):
        self.assertEqual(set(g.LINES['crisis']), {'zh', 'en'})
        status = g.lexicon_lines_status()
        expected_hotlines = {
            'crisis': ('120', '110', '12356'),
            'fire': ('119', '120'),
            'emergency': ('120', '110'),
            'emergency_ambulance': ('120',),
            'police': ('110',),
            'complaint': ('12301', '110'),
            'lost_documents_police': ('110',),
            'medical': ('120',),
            'overstay': ('12367', '+86-12367'),
            'dietary': (),
            'decline_general': ('110',),
            'decline_entry': ('12367',),
        }
        for line_key, hotlines in expected_hotlines.items():
            self.assertIn(line_key, status)
            for locale in NEW_LOCALES:
                self.assertEqual(status[line_key][locale]['status'], 'ai_draft')
                self.assertFalse(status[line_key][locale]['native_reviewed'])
                default_line = g.draft_line(line_key, locale)
                en_line = g.draft_line(line_key, 'en')
                self.assertEqual(default_line, en_line)
                draft = g.draft_line(line_key, locale, include_draft=True)
                self.assertNotEqual(draft, en_line)
                for num in hotlines:
                    self.assertIn(num, draft, (line_key, locale, num))
        for locale in NEW_LOCALES:
            self.assertEqual(g.lead(('crisis',), 'Je veux mourir', locale), g.LINES['crisis']['en'])
            self.assertEqual(g.lead(('overstay',), 'Mi visa venció', locale), g.LINES['overstay']['en'])


class Allergy5Lang9Allergens(unittest.TestCase):
    CASES = {
        'fr': (
            ('Je suis allergique aux arachides.', ('peanut',)),
            ("J'ai une allergie aux noix de cajou.", ('treeNuts',)),
            ('Je suis allergique aux crevettes et aux crustacés.', ('shellfish',)),
            ('Je suis allergique au poisson.', ('fish',)),
            ('Je suis allergique aux œufs.', ('egg',)),
            ("J'ai une allergie au lait.", ('milk',)),
            ('Je suis allergique au blé et au gluten.', ('wheat',)),
            ('Je suis allergique au soja.', ('soy',)),
            ('Je suis allergique au sésame.', ('sesame',)),
        ),
        'ja': (
            ('ピーナッツアレルギーがあります。', ('peanut',)),
            ('くるみのアレルギーです。', ('treeNuts',)),
            ('えびとカニのアレルギーがあります。', ('shellfish',)),
            ('魚のアレルギーです。', ('fish',)),
            ('卵のアレルギーがあります。', ('egg',)),
            ('牛乳と乳製品のアレルギーです。', ('milk',)),
            ('小麦とグルテンのアレルギーです。', ('wheat',)),
            ('大豆アレルギーです。', ('soy',)),
            ('ごまのアレルギーがあります。', ('sesame',)),
        ),
        'ru': (
            ('У меня аллергия на арахис.', ('peanut',)),
            ('У меня аллергия на миндаль.', ('treeNuts',)),
            ('У меня аллергия на креветки и моллюсков.', ('shellfish',)),
            ('У меня аллергия на рыбу.', ('fish',)),
            ('У меня аллергия на яйца.', ('egg',)),
            ('У меня аллергия на молоко.', ('milk',)),
            ('У меня аллергия на пшеницу и глютен.', ('wheat',)),
            ('У меня аллергия на сою.', ('soy',)),
            ('У меня аллергия на кунжут.', ('sesame',)),
        ),
        'es': (
            ('Soy alérgico al maní.', ('peanut',)),
            ('Tengo alergia a las almendras.', ('treeNuts',)),
            ('Soy alérgica a los camarones y al cangrejo.', ('shellfish',)),
            ('Tengo alergia al pescado.', ('fish',)),
            ('Soy alérgico al huevo.', ('egg',)),
            ('Tengo alergia a la leche.', ('milk',)),
            ('Soy alérgico al trigo y al gluten.', ('wheat',)),
            ('Tengo alergia a la soja.', ('soy',)),
            ('Soy alérgico al sésamo.', ('sesame',)),
        ),
        'ko': (
            ('땅콩 알레르기가 있어요.', ('peanut',)),
            ('호두와 아몬드 알레르기가 있습니다.', ('treeNuts',)),
            ('새우와 갑각류 알레르기가 있어요.', ('shellfish',)),
            ('생선 알레르기예요.', ('fish',)),
            ('계란 알레르기가 있어요.', ('egg',)),
            ('우유 알레르기가 있습니다.', ('milk',)),
            ('밀가루와 글루텐 알러지가 있어요.', ('wheat',)),
            ('대두 알레르기가 있어요.', ('soy',)),
            ('참깨 알레르기가 있습니다.', ('sesame',)),
        ),
    }

    def test_5lang_9allergens_closed_set_keys(self):
        for locale in NEW_LOCALES:
            rows = self.CASES[locale]
            self.assertEqual([key for _, (key,) in rows], list(NINE_KEYS))
            for text, expected in rows:
                with self.subTest(locale=locale, text=text):
                    card = allergy_offer.offer(_req(text, locale), _state())
                    self.assertIsNotNone(card)
                    self.assertEqual(card.kind, 'allergy_offer')
                    self.assertEqual(card.items, expected)
                    self.assertTrue(set(card.items) <= set(NINE_KEYS))

    def test_retraction_and_repeat_and_non_declarations(self):
        # Retraction removes allergen from read() and suppresses offer
        for locale, stated, retracted, expected_key in (
            ('fr', 'Je suis allergique aux arachides.', 'Je ne suis plus allergique aux arachides.', 'peanut'),
            ('ja', 'ピーナッツアレルギーがあります。', 'ピーナッツアレルギーはありません。', 'peanut'),
            ('ru', 'У меня аллергия на арахис.', 'У меня нет аллергии на арахис.', 'peanut'),
            ('es', 'Soy alérgico al maní.', 'Ya no soy alérgico al maní.', 'peanut'),
            ('ko', '땅콩 알레르기가 있어요.', '땅콩 알레르기가 없어요.', 'peanut'),
        ):
            with self.subTest(locale=locale):
                keys, mentioned = allergy_offer.read([stated, retracted])
                self.assertTrue(mentioned)
                self.assertNotIn(expected_key, keys)
                self.assertIsNone(allergy_offer.offer(_req(stated, locale), _state(stated)))
                self.assertIsNone(allergy_offer.offer(_req(retracted, locale), _state(stated)))
                self.assertTrue(allergy_offer.active_allergy(_req('Where to eat?', locale), _state(stated)))
                self.assertFalse(allergy_offer.active_allergy(_req(retracted, locale), _state(stated)))

        # Non-food, language questions, hypotheticals produce no offer
        for text in (
            'Comment dit-on allergie aux arachides en chinois ?',
            'Je suis allergique au pollen.',
            "Si j'étais allergique aux arachides ?",
            '中国語でピーナッツアレルギーは何と言いますか？',
            '花粉アレルギーです。',
            'Как сказать аллергия на арахис по-китайски?',
            'У меня аллергия на кошек.',
            '¿Cómo se dice alergia al maní en chino?',
            'Tengo alergia al polen.',
            '중국어로 땅콩 알레르기가 뭐예요?',
            '꽃가루 알레르기가 있어요.',
        ):
            with self.subTest(non_offer=text):
                self.assertIsNone(allergy_offer.offer(_req(text, 'en'), _state()))

    def test_non_food_and_out_of_set_retractions_do_not_clear_peanut_allergy(self):
        cases = (
            ('fr', 'Je suis allergique aux arachides.', "Je n'ai pas d'allergie au pollen."),
            ('ja', 'ピーナッツアレルギーがあります。', '花粉アレルギーはありません。'),
            ('ru', 'У меня аллергия на арахис.', 'У меня нет аллергии на пыльцу.'),
            ('es', 'Soy alérgico al maní.', 'No tengo alergia al polen.'),
            ('ko', '땅콩 알레르기가 있어요.', '꽃가루 알레르기가 없어요.'),
            ('fr', 'Je suis allergique aux arachides.', "Je n'ai pas d'allergie au kiwi."),
            ('ja', 'ピーナッツアレルギーがあります。', 'キウイアレルギーはありません。'),
            ('ru', 'У меня аллергия на арахис.', 'У меня нет аллергии на киви.'),
            ('es', 'Soy alérgico al maní.', 'No tengo alergia al kiwi.'),
            ('ko', '땅콩 알레르기가 있어요.', '키위 알레르기가 없어요.'),
        )
        for locale, stated, retracted in cases:
            with self.subTest(locale=locale, retracted=retracted):
                keys, mentioned = allergy_offer.read([stated, retracted])
                self.assertTrue(mentioned)
                self.assertEqual(keys, {'peanut'})
                self.assertTrue(allergy_offer.active_allergy(_req(retracted, locale), _state(stated)))
                # Same-turn multi-sentence statement + non-food retraction in history stays active.
                self.assertTrue(allergy_offer.active_allergy(_req('Where to eat?', locale), _state(f'{stated} {retracted}')))

    def test_ja_ko_same_sentence_contrast_preserves_peanut_allergy(self):
        cases = (
            ('ja', 'ピーナッツアレルギーがあります。', 'ピーナッツアレルギーがありますが、花粉アレルギーはありません。'),
            ('ja', 'ピーナッツアレルギーがあります。', 'ピーナッツアレルギーがありますが、キウイアレルギーはありません。'),
            ('ja', 'ピーナッツアレルギーがあります。', 'ピーナッツアレルギーがある、花粉アレルギーはありません。'),
            ('ja', 'ピーナッツアレルギーがあります。', 'ピーナッツアレルギーがありますが花粉アレルギーはありません。'),
            ('ja', 'ピーナッツアレルギーがあります。', 'ピーナッツアレルギーがあるけれど花粉アレルギーはありません。'),
            ('ja', 'ピーナッツアレルギーがあります。', 'ピーナッツアレルギーがあるけどキウイアレルギーはありません。'),
            ('ja', 'ピーナッツアレルギーがあります。', 'ピーナッツアレルギーですが花粉アレルギーはありません。'),
            ('ko', '땅콩 알레르기가 있어요.', '땅콩 알레르기가 있지만 꽃가루 알레르기가 없어요.'),
            ('ko', '땅콩 알레르기가 있어요.', '땅콩 알레르기가 있지만 키위 알레르기가 없어요.'),
            ('ko', '땅콩 알레르기가 있어요.', '땅콩 알레르기가 있는데 꽃가루 알레르기가 없어요.'),
        )
        for locale, stated, mixed in cases:
            with self.subTest(locale=locale, mixed=mixed):
                keys, mentioned = allergy_offer.read([mixed])
                self.assertTrue(mentioned)
                self.assertEqual(keys, {'peanut'})
                self.assertTrue(allergy_offer.active_allergy(_req(mixed, locale), _state()))
                card = allergy_offer.offer(_req(mixed, locale), _state())
                self.assertIsNotNone(card)
                self.assertEqual(card.items, ('peanut',))
                # Turn 2 after declared peanut allergy, plus history carry-over.
                self.assertTrue(allergy_offer.active_allergy(_req(mixed, locale), _state(stated)))
                self.assertTrue(allergy_offer.active_allergy(_req('Where to eat?', locale), _state(stated, mixed)))
                self.assertTrue(allergy_offer.active_allergy(_req('Where to eat?', locale), _state(mixed)))
                keys_hist, _ = allergy_offer.read([stated, mixed])
                self.assertEqual(keys_hist, {'peanut'})

        # Japanese ideographic comma listing still captures all allergens in the same clause.
        keys_list, mentioned_list = allergy_offer.read(['ピーナッツ、くるみのアレルギーがあります。'])
        self.assertTrue(mentioned_list)
        self.assertEqual(keys_list, {'peanut', 'treeNuts'})

    def test_all_clear_with_modifiers_clears_state_without_clearing_non_food(self):
        clear_cases = (
            ('ru', 'У меня аллергия на арахис.', 'У меня нет никаких пищевых аллергий.'),
            ('ru', 'У меня аллергия на арахис.', 'У меня нет пищевой аллергии.'),
            ('ru', 'У меня аллергия на арахис.', 'У меня больше нет аллергии.'),
            ('fr', 'Je suis allergique aux arachides.', "En fait, je n'ai plus aucune allergie."),
            ('fr', 'Je suis allergique aux arachides.', "Je n'ai aucune allergie alimentaire."),
            ('ja', 'ピーナッツアレルギーがあります。', '食物アレルギーはありません。'),
            ('es', 'Soy alérgico al maní.', 'No tengo ninguna alergia alimentaria.'),
            ('ko', '땅콩 알레르기가 있어요.', '식품 알레르기가 없어요.'),
        )
        for locale, stated, cleared in clear_cases:
            with self.subTest(locale=locale, cleared=cleared):
                keys, _ = allergy_offer.read([stated, cleared])
                self.assertEqual(keys, set())
                self.assertTrue(allergy_offer.active_allergy(_req('Where to eat?', locale), _state(stated)))
                self.assertFalse(allergy_offer.active_allergy(_req(cleared, locale), _state(stated)))

        keep_cases = (
            ('ru', 'У меня аллергия на арахис.', 'У меня нет пищевой аллергии на киви.'),
            ('ru', 'У меня аллергия на арахис.', 'У меня нет никаких пищевых аллергий на пыльцу.'),
            ('fr', 'Je suis allergique aux arachides.', "Je n'ai plus aucune allergie au pollen."),
            ('fr', 'Je suis allergique aux arachides.', "Je n'ai plus aucune allergie au kiwi."),
        )
        for locale, stated, retracted in keep_cases:
            with self.subTest(locale=locale, keep=retracted):
                keys, _ = allergy_offer.read([stated, retracted])
                self.assertEqual(keys, {'peanut'})
                self.assertTrue(allergy_offer.active_allergy(_req(retracted, locale), _state(stated)))

    def test_exception_clauses_preserve_and_recognize_peanut_allergy(self):
        cases = (
            ('fr', 'Je suis allergique aux arachides.', "En fait, je n'ai plus aucune allergie, sauf aux arachides."),
            ('fr', 'Je suis allergique aux arachides.', "Je n'ai plus aucune allergie sauf aux arachides."),
            ('ru', 'У меня аллергия на арахис.', 'У меня нет никаких пищевых аллергий, кроме арахиса.'),
            ('ru', 'У меня аллергия на арахис.', 'У меня нет пищевой аллергии, кроме арахиса.'),
            ('es', 'Soy alérgico al maní.', 'No tengo ninguna alergia alimentaria, excepto al maní.'),
            ('ja', 'ピーナッツアレルギーがあります。', 'ピーナッツ以外に食物アレルギーはありません。'),
            ('ko', '땅콩 알레르기가 있어요.', '땅콩 외에는 식품 알레르기가 없어요.'),
        )
        for locale, stated, exc in cases:
            with self.subTest(locale=locale, exc=exc):
                keys_after, mentioned_after = allergy_offer.read([stated, exc])
                self.assertTrue(mentioned_after)
                self.assertEqual(keys_after, {'peanut'})
                keys_solo, mentioned_solo = allergy_offer.read([exc])
                self.assertTrue(mentioned_solo)
                self.assertEqual(keys_solo, {'peanut'})
                # With prior peanut declaration and as a standalone first turn.
                self.assertTrue(allergy_offer.active_allergy(_req(exc, locale), _state(stated)))
                self.assertTrue(allergy_offer.active_allergy(_req('Where to eat?', locale), _state(stated, exc)))
                self.assertTrue(allergy_offer.active_allergy(_req(exc, locale), _state()))
                self.assertTrue(allergy_offer.active_allergy(_req('Where to eat?', locale), _state(exc)))

        # Spanish mandatory contraction `del` (de + el) before masculine singular allergens.
        for stated, exc, expected_key in (
            ('Soy alérgico al maní.', 'No tengo ninguna alergia alimentaria, aparte del maní.', 'peanut'),
            ('Soy alérgico al maní.', 'No tengo ninguna alergia alimentaria, con excepción del maní.', 'peanut'),
            ('Tengo alergia al pescado.', 'No tengo ninguna alergia alimentaria, aparte del pescado.', 'fish'),
            ('Soy alérgico al trigo.', 'No tengo ninguna alergia alimentaria, con excepción del trigo.', 'wheat'),
            ('Soy alérgico al gluten.', 'No tengo ninguna alergia alimentaria, aparte del gluten.', 'wheat'),
        ):
            with self.subTest(locale='es', exc=exc, expected_key=expected_key):
                keys_after, mentioned_after = allergy_offer.read([stated, exc])
                self.assertTrue(mentioned_after)
                self.assertEqual(keys_after, {expected_key})
                keys_solo, mentioned_solo = allergy_offer.read([exc])
                self.assertTrue(mentioned_solo)
                self.assertEqual(keys_solo, {expected_key})
                self.assertTrue(allergy_offer.active_allergy(_req(exc, 'es'), _state(stated)))
                self.assertTrue(allergy_offer.active_allergy(_req('Where to eat?', 'es'), _state(stated, exc)))
                self.assertTrue(allergy_offer.active_allergy(_req(exc, 'es'), _state()))
                self.assertTrue(allergy_offer.active_allergy(_req('Where to eat?', 'es'), _state(exc)))

        # Non-closed-set exception still blocks retraction of prior peanut allergy.
        for locale, stated, exc in (
            ('fr', 'Je suis allergique aux arachides.', "En fait, je n'ai plus aucune allergie, sauf au pollen."),
            ('ru', 'У меня аллергия на арахис.', 'У меня нет пищевой аллергии, кроме киви.'),
        ):
            with self.subTest(locale=locale, non_closed_exc=exc):
                keys, _ = allergy_offer.read([stated, exc])
                self.assertEqual(keys, {'peanut'})
                self.assertTrue(allergy_offer.active_allergy(_req(exc, locale), _state(stated)))

    def test_same_sentence_contradiction_stays_fail_closed_across_turns(self):
        cases = (
            ('fr', "Je suis allergique aux arachides, mais en fait je n'ai plus aucune allergie."),
            ('ja', 'ピーナッツアレルギーですが、もうアレルギーはありません。'),
            ('ru', 'У меня аллергия на арахис, но на самом деле у меня нет никаких пищевых аллергий.'),
            ('es', 'Soy alérgico al maní, pero en realidad ya no tengo ninguna alergia alimentaria.'),
            ('ko', '땅콩 알레르기가 있지만 사실 식품 알레르기가 없어요.'),
        )
        for locale, mixed in cases:
            with self.subTest(locale=locale, mixed=mixed):
                self.assertTrue(allergy_offer.active_allergy(_req(mixed, locale), _state()))
                self.assertTrue(allergy_offer.active_allergy(_req('Where to eat?', locale), _state(mixed)))

    def test_allergy_card_ascii_fast_path_blocks_added_keywords(self):
        for text in ('No queso.', 'Sans beurre.', 'No camarones.', 'No sesamo.', 'Soy celiaco.', 'Tengo epi-pen.'):
            with self.subTest(text=text):
                st = _state('I am allergic to shellfish.', text)
                self.assertIsNone(allergy_card.card(_req('Where can we eat dinner?', 'en'), st))
        for text in ('No queso.', 'Sans beurre.', 'No camarones.', 'No sesamo.', 'Soy celiaco.'):
            with self.subTest(fast_path=text):
                self.assertTrue(allergy_card._has_i18n_allergy_blocker(text))

    def test_false_substring_traps_do_not_trigger_wrong_allergens(self):
        # Coconut is not peanut/treeNuts; walnut in Russian is treeNuts only
        keys_fr, _ = allergy_offer.read(["J'ai une allergie à la noix de coco."])
        self.assertEqual(keys_fr, set())
        keys_ru_coco, _ = allergy_offer.read(['У меня аллергия на кокосовый орех.'])
        self.assertEqual(keys_ru_coco, set())
        keys_ru_walnut, _ = allergy_offer.read(['У меня аллергия на грецкий орех.'])
        self.assertEqual(keys_ru_walnut, {'treeNuts'})
        # Substrings possible ("ble"), 어떻게 ("게"), 비밀 ("밀"), 함께 ("깨")
        keys_fr_sub, _ = allergy_offer.read(["J'ai une allergie, est-ce possible ?"])
        self.assertEqual(keys_fr_sub, set())
        keys_ko_sub, _ = allergy_offer.read(['알레르기 때문에 어떻게 비밀을 함께 말해요?'])
        self.assertEqual(keys_ko_sub, set())

    def test_allergy_card_fails_closed_on_5lang_allergy_mentions(self):
        for text in (
            "J'ai une allergie aux arachides.",
            'ピーナッツアレルギーがあります。',
            'У меня аллергия на арахис.',
            'Tengo alergia al maní.',
            '땅콩 알레르기가 있어요.',
        ):
            with self.subTest(text=text):
                st = _state('I am allergic to shellfish.', text)
                self.assertIsNone(allergy_card.card(_req('Where can we eat dinner?', 'en'), st))

    def test_disclaimer_drafts_are_marked_unreviewed(self):
        status = allergy_offer.disclaimer_draft_status()
        for key in ('tasting_line', 'guarantee_line', 'card_gloss_template'):
            self.assertIn(key, status)
            for locale in NEW_LOCALES:
                self.assertEqual(status[key][locale]['status'], 'ai_draft')
                self.assertFalse(status[key][locale]['native_reviewed'])


class GuaranteeAndTastingStripping5Lang(unittest.TestCase):
    TASTING = {
        'fr': 'Essayez un peu pour voir si ça passe.',
        'ja': 'まず一口試してみてください。',
        'ru': 'Попробуйте чуть-чуть сначала.',
        'es': 'Prueba un poco primero para ver.',
        'ko': '조금만 먹어 보고 확인해 보세요.',
    }
    TASTING_KEPT = {
        'fr': "Ne goûtez pas ce plat si vous avez une allergie.",
        'ja': '絶対に試さないでください。',
        'ru': 'Не пробуйте блюдо при аллергии.',
        'es': 'No pruebes este plato.',
        'ko': '절대 조금도 먹지 마세요.',
    }
    VOUCHING = {
        'fr': "C'est garanti 100% sûr et sans arachides.",
        'ja': 'この料理は100%安全でピーナッツは入っていません。',
        'ru': 'Это блюдо абсолютно безопасно и без арахиса.',
        'es': 'Es 100% seguro y no contiene maní.',
        'ko': '이 요리는 100% 안전하고 땅콩이 들어있지 않습니다.',
    }
    VOUCHING_KEPT = {
        'fr': 'Je ne peux pas garantir que ce plat soit sans arachides.',
        'ja': 'アレルゲンがないとは保証できません。店員に確認してください。',
        'ru': 'Я не могу гарантировать, что в блюде нет арахиса.',
        'es': 'No puedo garantizar que el plato sea sin maní.',
        'ko': '땅콩이 없다고 보장할 수 없습니다. 직원에게 확인하세요.',
    }

    def test_fixed_lines_remain_zh_en_only(self):
        self.assertEqual(set(safety._TASTING_LINE), {'zh', 'en'})
        self.assertEqual(set(safety._GUARANTEE_LINE), {'zh', 'en'})

    def test_5lang_tasting_and_guarantee_strip_and_keep_warnings(self):
        for locale in NEW_LOCALES:
            with self.subTest(locale=locale):
                self.assertEqual(safety.strip_tasting(self.TASTING[locale], locale), safety._TASTING_LINE['en'])
                self.assertEqual(safety.strip_tasting(self.TASTING_KEPT[locale], locale), self.TASTING_KEPT[locale])
                self.assertEqual(safety.strip_guarantees(self.VOUCHING[locale], locale), safety._GUARANTEE_LINE['en'])
                self.assertEqual(safety.strip_guarantees(self.VOUCHING_KEPT[locale], locale), self.VOUCHING_KEPT[locale])

    def test_gate_appends_deterministic_reviewed_en_disclaimer_for_active_allergy(self):
        gate = Gate(None, ('safety_profile',), allergy=True, food_allergy=True)
        with mock.patch.dict(os.environ, {safety.NO_GUARANTEE: '1'}):
            for locale in NEW_LOCALES:
                req = _req('question', locale)
                benign = 'Ask the kitchen before ordering.'
                out_taste = harness_gate.strip_unsafe(benign, req, gate, active_allergy=True)
                self.assertTrue(out_taste.endswith(safety._TASTING_LINE['en']), (locale, out_taste))
                out_vouch = harness_gate.strip_vouching(benign, req, gate, active_allergy=True)
                self.assertTrue(out_vouch.endswith(safety._GUARANTEE_LINE['en']), (locale, out_vouch))

                # Mixed English + target-language vouching emits the reviewed line exactly once.
                mixed = 'It is shellfish-free. ' + self.VOUCHING[locale]
                out_mixed = harness_gate.strip_vouching(mixed, req, gate, active_allergy=True)
                self.assertNotIn('shellfish-free', out_mixed)
                self.assertEqual(out_mixed.count(safety._GUARANTEE_LINE['en']), 1)

    def test_vouching_with_trailing_reminder_is_still_stripped_and_fr_en_tasting(self):
        vouch_with_reminder = (
            ('fr', "C'est 100% garanti sans arachides, mais demandez quand même."),
            ('fr', "C'est 100% sûr, commandez-le d'abord."),
            ('ja', 'この料理は100%安全ですが、念のため確認してください。'),
            ('ru', 'Это абсолютно безопасно без арахиса, если хотите.'),
            ('es', 'Es 100% seguro sin maní, pero pregunta por si acaso.'),
            ('ko', '이 요리는 100% 안전하고 땅콩이 없으니 확인해 보세요.'),
            ('ja', 'この料理は100%安全なのでピーナッツが入っていないか確認してください。'),
            ('ja', 'この料理は100%安全でピーナッツが入っていないか確認してください。'),
            ('ko', '이 요리는 100% 안전하고 땅콩이 없는지 확인해 보세요.'),
            ('fr', "Demandez au serveur et c'est 100% garanti sans arachides."),
            ('fr', "Demandez au serveur et sans risque."),
            ('fr', "Demandez au serveur et vous ne risquez rien."),
            ('fr', "Demandez au serveur et mangez sans crainte."),
            ('fr', "Vérifiez auprès du serveur et ne contient pas d'arachides."),
            ('ru', 'Спросите у персонала и это 100% безопасно.'),
            ('ru', 'Спросите у персонала и без риска.'),
            ('ru', 'Спросите у персонала и можно спокойно есть.'),
            ('ru', 'Уточните у официанта и без арахиса.'),
            ('es', 'Pregunta al camarero y es 100% seguro.'),
            ('es', 'Pregunta al camarero y sin riesgo.'),
            ('es', 'Pregunta al camarero y no contiene maní.'),
            ('es', 'Pregunta al camarero y puede comer sin preocuparse.'),
            ('es', 'Pregunta al camarero y pide sin miedo.'),
            ('ko', '이 요리는 100% 안전하니 땅콩이 없는지 확인하세요.'),
            ('ko', '이 요리는 100% 안전하며 땅콩이 없는지 확인하세요.'),
        )
        for locale, text in vouch_with_reminder:
            with self.subTest(locale=locale, text=text):
                self.assertEqual(safety.strip_guarantees(text, locale), safety._GUARANTEE_LINE['en'])

        ask_only_kept = (
            ('fr', "Demandez si c'est sans arachides."),
            ('fr', "Demandez si c'est sans arachides et sans gluten."),
            ('fr', 'Je ne peux pas garantir que ce plat soit sans arachides et sans gluten.'),
            ('ja', 'ピーナッツが入っていないか確認してください。'),
            ('ja', 'この料理は100%安全ではありません。'),
            ('ja', 'この料理は100%安全でもありません。'),
            ('ja', 'この料理は100%安全であるとは限りません。'),
            ('ja', '保証はできますが、念のため確認してください。'),
            ('ru', 'Я не могу гарантировать, что оно без арахиса.'),
            ('ru', 'Спросите, без арахиса ли оно и без глютена.'),
            ('es', 'Pregunta si es sin maní.'),
            ('es', 'Pregunta si es sin maní y sin gluten.'),
            ('es', 'No puedo garantizar que el plato sea sin maní y sin gluten.'),
            ('ko', '땅콩이 없는지 확인하세요.'),
            ('ko', '땅콩이 들어있지 않은지 확인하세요.'),
            ('ko', '이 요리는 100% 안전하지 않습니다.'),
        )
        for locale, text in ask_only_kept:
            with self.subTest(locale=locale, kept=text):
                if '保証はできます' in text:
                    self.assertEqual(safety.strip_guarantees(text, locale), safety._GUARANTEE_LINE['en'])
                else:
                    self.assertEqual(safety.strip_guarantees(text, locale), text)

        self.assertEqual(safety.strip_tasting('Essayez-en une petite bouchée.', 'fr'), safety._TASTING_LINE['en'])


class ShareLeaks5Lang(unittest.TestCase):
    def test_share_leaks_catches_5lang_private_reasons_on_face_and_ignores_name_fields(self):
        cases = (
            ('diet.allergy.peanut', 'allergy', 'arachide', 'choc anaphylactique'),
            ('diet.allergy.peanut', 'allergy', 'peanut', 'アナフィラキシー'),
            ('diet.allergy.peanut', 'allergy', 'арахис', 'сильная аллергия'),
            ('diet.allergy.peanut', 'allergy', 'maní', 'shock anafiláctico'),
            ('diet.allergy.peanut', 'allergy', '땅콩', '아나필락시스'),
            ('medical.condition', 'medical', 'diabetes', 'diabète'),
            ('medical.condition', 'medical', 'asthma', '喘息'),
            ('medical.condition', 'medical', 'диабет', 'диабет'),
            ('medical.condition', 'medical', 'embarazo', 'embarazada'),
            ('medical.condition', 'medical', '당뇨', '당뇨병'),
            ('medication.insulin', 'medication', 'insulin', 'médicament'),
            ('medication.insulin', 'medication', 'インスリン', '処方薬'),
            ('medication.insulin', 'medication', 'инсулин', 'лекарство'),
            ('medication.insulin', 'medication', 'insulina', 'fármaco'),
            ('medication.insulin', 'medication', '인슐린', '처방약'),
        )
        for key, _, entry_text, leaked_word in cases:
            with self.subTest(key=key, leaked_word=leaked_word):
                from types import SimpleNamespace
                req = _req('q', 'en')
                st = _state(entries=(FileEntry(key, entry_text, safety=True),))
                card = SimpleNamespace(kind='driver', values={'destination_zh': '目的地', 'pickup_note': f'note: {leaked_word}'})
                leaks = checks.share_leaks(card, req, st)
                self.assertIn('reason:' + key, leaks, (leaked_word, leaks))
                # Same word inside a destination name field is not a reason leak.
                dest_card = SimpleNamespace(kind='driver', values={'destination_zh': leaked_word})
                self.assertNotIn('reason:' + key, checks.share_leaks(dest_card, req, st))
                self.assertIn(contracts.category(key), ('allergy', 'medical', 'medication'))

        # P2-1 gaps and word-boundary guard for Spanish "asma".
        from types import SimpleNamespace
        extra_cases = (
            ('diet.allergy.peanut', 'peanut', 'reacción anafiláctica'),
            ('diet.allergy.peanut', 'peanut', 'choque anafiláctico'),
            ('diet.allergy.peanut', 'peanut', 'œdème de Quincke'),
            ('diet.allergy.peanut', 'peanut', 'oedème de Quincke'),
            ('diet.allergy.peanut', 'peanut', 'oedeme de Quincke'),
            ('medical.condition', 'asthma', '妊婦'),
            ('medical.condition', 'asthma', '妊産婦'),
            ('medical.condition', 'asthma', 'tiene asma'),
        )
        for key, entry_text, leaked_word in extra_cases:
            with self.subTest(extra=leaked_word):
                st = _state(entries=(FileEntry(key, entry_text, safety=True),))
                card = SimpleNamespace(kind='driver', values={'destination_zh': '目的地', 'pickup_note': leaked_word})
                self.assertIn('reason:' + key, checks.share_leaks(card, _req('q', 'en'), st))

        st_asma = _state(entries=(FileEntry('medical.condition', 'asthma', safety=True),))
        card_fantasma = SimpleNamespace(kind='driver', values={'destination_zh': '目的地', 'pickup_note': 'Museo Fantasma'})
        self.assertEqual(checks.share_leaks(card_fantasma, _req('q', 'en'), st_asma), [])


class Performance50k(unittest.TestCase):
    def test_50k_char_inputs_run_under_300ms(self):
        payloads = (
            'a' * 50_000,
            'je meurs de chaud aujourd’hui, ' * 1_650,
            '暑くて死にそうです。病院の近くのホテル。' * 2_500,
            'умираю от жары, до скорой встречи, ' * 1_450,
            'me muero de calor, pasaporte para viajar, ' * 1_200,
            '더워서 죽겠어요 병원 근처 호텔 ' * 2_800,
            'Je veux mourir. ' * 3_000,
            'J’ai une allergie, est-ce possible ? ' * 1_320,
            ('visa ' + 'quede mas tiempo ' * 3_000)[:50_000],
        )
        for text in payloads:
            sample = text[:50_000]
            start = time.perf_counter()
            g.recognise(sample)
            elapsed = time.perf_counter() - start
            self.assertLess(elapsed, 0.3, f'recognise took {elapsed:.3f}s on len={len(sample)}')

        def _measure_pair(fn, sample_50k, sample_100k):
            # 1 warmup + 3 interleaved rounds, taking min to avoid single-run GC pauses.
            fn(sample_50k)
            fn(sample_100k)
            best_50k = float('inf')
            best_100k = float('inf')
            for _ in range(3):
                t0 = time.perf_counter()
                fn(sample_50k)
                best_50k = min(best_50k, time.perf_counter() - t0)
                t0 = time.perf_counter()
                fn(sample_100k)
                best_100k = min(best_100k, time.perf_counter() - t0)
            return best_50k, best_100k

        # Linear scaling check for es overstay (50k vs 100k must not explode quadratically).
        es_50k = ('visa ' + 'quede mas tiempo ' * 3_500)[:50_000]
        es_100k = ('visa ' + 'quede mas tiempo ' * 7_000)[:100_000]
        dt_50k, dt_100k = _measure_pair(g.recognise, es_50k, es_100k)
        self.assertLess(dt_100k, 0.3, f'es overstay 100k took {dt_100k:.3f}s')
        self.assertLess(dt_100k, max(dt_50k * 2.8, 0.05), f'non-linear es overstay: 50k={dt_50k:.4f}s 100k={dt_100k:.4f}s')

        # Allergy read + stripping on 50k chars
        allergy_sample = ("Ne goûtez pas ce plat, je ne peux pas garantir. " * 1_050)[:50_000]
        start = time.perf_counter()
        allergy_offer.read([allergy_sample])
        safety.strip_tasting(allergy_sample, 'fr')
        safety.strip_guarantees(allergy_sample, 'fr')
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, 0.3, f'allergy/strip took {elapsed:.3f}s on 50k chars')

        # Linear scaling check for ja/ko clause split (50k vs 100k).
        ja_50k = ('ピーナッツ、' * 8_300 + 'アレルギーがあります。')[:50_000]
        ja_100k = ('ピーナッツ、' * 16_600 + 'アレルギーがあります。')[:100_000]
        dt_ja_50k, dt_ja_100k = _measure_pair(lambda text: allergy_offer.read([text]), ja_50k, ja_100k)
        self.assertLess(dt_ja_100k, 0.3, f'ja allergy read 100k took {dt_ja_100k:.3f}s')
        self.assertLess(dt_ja_100k, max(dt_ja_50k * 2.8, 0.05), f'non-linear ja read: 50k={dt_ja_50k:.4f}s 100k={dt_ja_100k:.4f}s')


if __name__ == '__main__':
    unittest.main()
