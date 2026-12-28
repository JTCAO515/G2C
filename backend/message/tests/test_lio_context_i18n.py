"""Unit tests for multi-script detect_locale and answer_locale invariance (I18N-P1-BE-BASE)."""
import os
import unittest
from unittest.mock import patch

from cj_api.i18n_locales import SUPPORTED_LOCALES, SWITCH_7LANG, SWITCH_ENABLED_LOCALES
from cj_message.lio_context import answer_locale
from cj_message.lio_locale_detect import _KANA_WORDS, detect_locale

ALL_ENV = {SWITCH_7LANG: 'on', SWITCH_ENABLED_LOCALES: ','.join(SUPPORTED_LOCALES)}


class AnswerLocaleInvarianceTest(unittest.TestCase):
    def test_answer_locale_unchanged_with_switch_off_and_on(self):
        cases = (
            ('How do I get from Beijing Capital Airport to downtown Beijing?', 'zh', 'en'),
            ('怎么用 Alipay 买地铁票？', 'en', 'zh'),
            ('How do I get to 故宫?', 'zh', 'en'),
            ('你好', 'en', 'zh'),
            ('Three days', 'zh', 'en'),
            ('３？', 'zh', 'zh'),
            ('３？', 'en', 'en'),
            ('Привет, как добраться до метро?', 'zh', 'zh'),
            ('안녕하세요', 'en', 'en'),
            ('こんにちは', 'zh', 'zh'),
            ('Bonjour comment allez-vous ?', 'zh', 'en'),
            ('¿Dónde está el metro?', 'zh', 'en'),
        )
        for env in ({}, {SWITCH_7LANG: 'off'}, ALL_ENV):
            with self.subTest(env=env), patch.dict(os.environ, env, clear=True):
                for text, default, expected in cases:
                    self.assertEqual(answer_locale(text, default), expected)


class DetectLocaleTest(unittest.TestCase):
    def test_non_latin_script_fast_paths(self):
        cases = (
            ('Как доехать до Forbidden City?', None, 'ru'),
            ('Привет', 'en', 'ru'),
            ('알리페이 어떻게 써요?', None, 'ko'),
            ('ㄱㄴㄷ', 'en', 'ko'),
            ('東京駅でSuicaを買えますか？', None, 'ja'),
            ('中国旅行新幹線予約できますか', 'zh', 'ja'),
            ('ｱｲｳｴｵ', 'en', 'ja'),
            ('こんにちは', 'en', 'ja'),
            ('ラーメン', 'en', 'ja'),
            ('コーヒー', 'zh', 'ja'),
            ('서울에서 北京까지 어떻게 가요?', None, 'ko'),
        )
        for text, preferred, expected in cases:
            with self.subTest(text=text, preferred=preferred):
                self.assertEqual(
                    detect_locale(text, preferred_language=preferred, enabled_locales=SUPPORTED_LOCALES),
                    expected,
                )

    def test_kana_punctuation_does_not_misclassify_as_japanese(self):
        cases = (
            ('北京・上海', 'zh', 'zh'),
            ('北京・上海', None, 'zh'),
            ('约翰・史密斯', 'en', 'zh'),
            ('哈利・波特', None, 'zh'),
            ('a・b', 'en', 'en'),
            ('aーb', 'en', 'en'),
            ('a゠b', 'en', 'en'),
            ('a･b', 'en', 'en'),
            ('aｰb', 'en', 'en'),
            ('fooーーbar', 'en', 'en'),
            ('北京ーー上海', 'zh', 'zh'),
            ('咖啡ー', None, 'zh'),
        )
        for text, preferred, expected in cases:
            with self.subTest(text=text, preferred=preferred):
                self.assertEqual(
                    detect_locale(text, preferred_language=preferred, enabled_locales=SUPPORTED_LOCALES),
                    expected,
                )
        self.assertEqual(_KANA_WORDS.findall('北京ー上海 ラーメン'), ['ラーメン'])
        self.assertEqual(_KANA_WORDS.findall('ー'), [])
        self.assertEqual(_KANA_WORDS.findall('ーー'), [])
        self.assertEqual(_KANA_WORDS.findall('ーア'), ['ーア'])
        self.assertEqual(_KANA_WORDS.findall('アーー'), ['アーー'])
        self.assertEqual(_KANA_WORDS.findall('あ　ー　い'), ['あ', 'い'])

    def test_embedded_foreign_word_does_not_hijack_matrix_language(self):
        cases = (
            ('请问怎么去Москва？', 'zh', 'zh'),
            ('请问怎么去Москва？', None, 'zh'),
            ('请问怎么去Москва？', 'ru', 'zh'),
            ('我想去Москва玩三天', 'zh', 'zh'),
            ('我想去Москва玩三天', None, 'zh'),
            ('How do I get to Пушкин?', 'en', 'en'),
            ('How do I get to Пушкин?', None, 'en'),
            ('What does Привет mean?', 'en', 'en'),
            ('What does Привет mean?', None, 'en'),
            ('Comment aller à 서울?', 'fr', 'fr'),
            ('Comment aller à 서울?', None, 'fr'),
            ('What does 안녕하세요 mean?', 'en', 'en'),
            ('What does 안녕하세요 mean?', None, 'en'),
            ('How do I say こんにちは in English?', 'en', 'en'),
            ('How do I say こんにちは in English?', None, 'en'),
            ('¿Cómo se dice こんにちは en español?', 'es', 'es'),
            ('请问 こんにちは 是什么意思？', 'zh', 'zh'),
            ('Where is Санкт-Петербург?', 'en', 'en'),
            ('请问怎么去Санкт-Петербург？', 'zh', 'zh'),
        )
        for text, preferred, expected in cases:
            with self.subTest(text=text, preferred=preferred):
                self.assertEqual(
                    detect_locale(text, preferred_language=preferred, enabled_locales=SUPPORTED_LOCALES),
                    expected,
                )

    def test_short_zh_with_embedded_kana_stays_zh(self):
        zh_cases = (
            '如何去スカイツリー？',
            '怎么去スカイツリー？',
            '请问スカイツリー在哪？',
            '这是ラーメン吗？',
            '请问ラーメン吗？',
            '怎么买ラーメン？',
            '请问こんにちは吗？',
            '你好 こんにちは',
        )
        for enabled in (SUPPORTED_LOCALES, ('zh', 'en')):
            for preferred in ('zh', None):
                for text in zh_cases:
                    with self.subTest(text=text, preferred=preferred, enabled=enabled):
                        self.assertEqual(
                            detect_locale(text, preferred_language=preferred, enabled_locales=enabled),
                            'zh',
                        )
        ja_cases = (
            ('请问どうすればいいですか？', 'zh'),
            ('请问どうすればいいですか？', None),
            ('東京駅でSuicaを買えますか？', None),
            ('中国旅行新幹線予約できますか', 'zh'),
        )
        for text, preferred in ja_cases:
            with self.subTest(text=text, preferred=preferred, enabled=SUPPORTED_LOCALES):
                self.assertEqual(
                    detect_locale(text, preferred_language=preferred, enabled_locales=SUPPORTED_LOCALES),
                    'ja',
                )

    def test_pure_han_disambiguates_with_preferred_japanese(self):
        self.assertEqual(detect_locale('東京', preferred_language='ja', enabled_locales=SUPPORTED_LOCALES), 'ja')
        self.assertEqual(detect_locale('渋谷', preferred_language='ja', enabled_locales=SUPPORTED_LOCALES), 'ja')
        self.assertEqual(detect_locale('故宮博物院', preferred_language='ja-JP', enabled_locales=SUPPORTED_LOCALES), 'ja')
        self.assertEqual(detect_locale('東京', preferred_language='en', enabled_locales=SUPPORTED_LOCALES), 'zh')
        self.assertEqual(detect_locale('東京', preferred_language=None, enabled_locales=SUPPORTED_LOCALES), 'zh')
        self.assertEqual(detect_locale('故宫怎么买票？', preferred_language='ja', enabled_locales=SUPPORTED_LOCALES), 'zh')
        self.assertEqual(detect_locale('如何去北京', preferred_language='ja', enabled_locales=SUPPORTED_LOCALES), 'zh')
        self.assertEqual(detect_locale('你好', preferred_language='ja', enabled_locales=SUPPORTED_LOCALES), 'zh')
        self.assertEqual(detect_locale('谢谢', preferred_language='ja', enabled_locales=SUPPORTED_LOCALES), 'zh')
        self.assertEqual(detect_locale('你好', preferred_language='fr', enabled_locales=SUPPORTED_LOCALES), 'zh')

    def test_mixed_han_and_latin(self):
        cases = (
            ('怎么用 Alipay 买地铁票？', 'en', 'zh'),
            ('How do I get to 故宫?', 'zh', 'en'),
            ('Comment aller à 故宫 ?', 'en', 'fr'),
            ('¿Cómo llego a 故宫?', 'en', 'es'),
            ('Suica 東京', 'ja', 'ja'),
            ('Forbidden City 故宫', 'en', 'en'),
            ('北京 the best', 'zh', 'zh'),
            ('我想去你好 this', 'zh', 'zh'),
            ('Hello 你好', 'zh', 'zh'),
            ('Hello 你好', 'en', 'en'),
            ('故宫 comment aller ?', 'zh', 'fr'),
            ('我想去 Forbidden City', 'en', 'zh'),
            ('去 Tiananmen Square', 'en', 'zh'),
            ('明天去 Summer Palace', 'en', 'zh'),
            ('我想去 Forbidden City', 'fr', 'zh'),
            ('我想去 Forbidden City', None, 'zh'),
            ('故宫 the palace museum', 'en', 'en'),
            ('故宫 le palais impérial', 'fr', 'fr'),
            ('故宫 el palacio imperial', 'es', 'es'),
        )
        for text, preferred, expected in cases:
            with self.subTest(text=text, preferred=preferred):
                self.assertEqual(
                    detect_locale(text, preferred_language=preferred, enabled_locales=SUPPORTED_LOCALES),
                    expected,
                )

    def test_latin_respects_preference_and_high_confidence_overrides(self):
        cases = (
            ('Beijing', 'fr', 'fr'),
            ('Three days', 'es', 'es'),
            ('Alipay', 'en', 'en'),
            ('Café', 'fr', 'fr'),
            ('Café', 'en', 'en'),
            ('Café', None, 'en'),
            ('Where is a café in Beijing?', 'en', 'en'),
            ('Where can I buy jalapeños?', 'en', 'en'),
            ('Going to LA today', 'en', 'en'),
            ('How do I get from the airport to the Forbidden City?', 'fr', 'en'),
            ('Where is the metro please?', 'es', 'en'),
            ('Bonjour, comment aller à la Grande Muraille ?', 'en', 'fr'),
            ("J'ai besoin d'aide", 'en', 'fr'),
            ('Merci beaucoup', 'en', 'fr'),
            ('Où est le métro s’il vous plaît ?', 'es', 'fr'),
            ('¿Dónde está la estación?', 'en', 'es'),
            ('Necesito un taxi al aeropuerto', 'en', 'es'),
            ('Necesito ir al baño', 'fr', 'es'),
            ('Hola, gracias', 'en', 'es'),
            ('Wo ist der Bahnhof?', None, 'de'),
            ('Wie komme ich zur U-Bahn?', 'en', 'de'),
            ('Onde fica o metrô?', None, 'en'),
            ('Dove è la stazione?', None, 'en'),
            ('la', None, 'en'),
        )
        for text, preferred, expected in cases:
            with self.subTest(text=text, preferred=preferred):
                self.assertEqual(
                    detect_locale(text, preferred_language=preferred, enabled_locales=SUPPORTED_LOCALES),
                    expected,
                )

    def test_empty_punctuation_and_unsupported_scripts_fall_back(self):
        self.assertEqual(detect_locale('', preferred_language='fr', enabled_locales=SUPPORTED_LOCALES), 'fr')
        self.assertEqual(detect_locale('12:30 ???', preferred_language='ko', enabled_locales=SUPPORTED_LOCALES), 'ko')
        self.assertEqual(detect_locale(None, preferred_language='ru', enabled_locales=SUPPORTED_LOCALES), 'ru')
        self.assertEqual(detect_locale('مرحبا', preferred_language=None, enabled_locales=SUPPORTED_LOCALES), 'en')
        self.assertEqual(detect_locale('สวัสดี', preferred_language='ar', enabled_locales=SUPPORTED_LOCALES), 'en')
        self.assertEqual(detect_locale('12345', preferred_language='de', enabled_locales=SUPPORTED_LOCALES), 'de')
        self.assertEqual(detect_locale('12345', preferred_language='pt', enabled_locales=SUPPORTED_LOCALES), 'en')

    def test_switch_off_and_partial_enabled_locales_fall_back_to_en(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(detect_locale('Привет', preferred_language='ru'), 'en')
            self.assertEqual(detect_locale('こんにちは', preferred_language='ja'), 'en')
            self.assertEqual(detect_locale('안녕하세요', preferred_language='ko'), 'en')
            self.assertEqual(detect_locale('Bonjour merci', preferred_language='fr'), 'en')
            self.assertEqual(detect_locale('¿Dónde está el metro?', preferred_language='es'), 'en')
            self.assertEqual(detect_locale('東京', preferred_language='ja'), 'en')
            self.assertEqual(detect_locale('東京', preferred_language='en'), 'zh')
            self.assertEqual(detect_locale('東京'), 'zh')
            self.assertEqual(detect_locale('你好', preferred_language='en'), 'zh')
            self.assertEqual(detect_locale('请问怎么去Москва？', preferred_language='ru'), 'zh')
            self.assertEqual(detect_locale('How do I get to Пушкин?', preferred_language='ru'), 'en')
            self.assertEqual(detect_locale('Comment aller à 서울?', preferred_language='fr'), 'en')
            self.assertEqual(detect_locale('北京・上海', preferred_language='en'), 'zh')
            self.assertEqual(detect_locale('约翰・史密斯', preferred_language='en'), 'zh')

        env = {SWITCH_7LANG: 'on', SWITCH_ENABLED_LOCALES: 'zh,en,ja,ko'}
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual(detect_locale('こんにちは'), 'ja')
            self.assertEqual(detect_locale('안녕하세요'), 'ko')
            self.assertEqual(detect_locale('東京', preferred_language='ja'), 'ja')
            self.assertEqual(detect_locale('Привет', preferred_language='ru'), 'en')
            self.assertEqual(detect_locale('Bonjour merci', preferred_language='fr'), 'en')
            self.assertEqual(detect_locale('¿Dónde está?', preferred_language='es'), 'en')

        self.assertEqual(
            detect_locale('Hallo', preferred_language='de', enabled_locales=('zh', 'en', 'de', 'ar')),
            'de',
        )
        self.assertEqual(
            detect_locale('Olá', preferred_language='pt', enabled_locales=('zh', 'en', 'pt', 'ar')),
            'en',
        )


if __name__ == '__main__':
    unittest.main()
