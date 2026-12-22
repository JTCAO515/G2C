"""Unit tests for multi-script detect_locale and answer_locale invariance (I18N-P1-BE-BASE)."""
import os
import unittest
from unittest.mock import patch

from cj_api.i18n_locales import SUPPORTED_LOCALES, SWITCH_7LANG, SWITCH_ENABLED_LOCALES
from cj_message.lio_context import answer_locale, detect_locale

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
        )
        for text, preferred, expected in cases:
            with self.subTest(text=text, preferred=preferred):
                self.assertEqual(
                    detect_locale(text, preferred_language=preferred, enabled_locales=SUPPORTED_LOCALES),
                    expected,
                )

    def test_pure_han_disambiguates_with_preferred_japanese(self):
        self.assertEqual(detect_locale('東京', preferred_language='ja', enabled_locales=SUPPORTED_LOCALES), 'ja')
        self.assertEqual(detect_locale('故宮博物院', preferred_language='ja-JP', enabled_locales=SUPPORTED_LOCALES), 'ja')
        self.assertEqual(detect_locale('東京', preferred_language='en', enabled_locales=SUPPORTED_LOCALES), 'zh')
        self.assertEqual(detect_locale('東京', preferred_language=None, enabled_locales=SUPPORTED_LOCALES), 'zh')
        self.assertEqual(detect_locale('故宫怎么买票？', preferred_language='ja', enabled_locales=SUPPORTED_LOCALES), 'zh')
        self.assertEqual(detect_locale('你好', preferred_language='fr', enabled_locales=SUPPORTED_LOCALES), 'zh')

    def test_mixed_han_and_latin(self):
        cases = (
            ('怎么用 Alipay 买地铁票？', 'en', 'zh'),
            ('How do I get to 故宫?', 'zh', 'en'),
            ('Comment aller à 故宫 ?', 'en', 'fr'),
            ('¿Cómo llego a 故宫?', 'en', 'es'),
            ('Suica 東京', 'ja', 'ja'),
            ('Forbidden City 故宫', 'en', 'en'),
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
            ('Wo ist der Bahnhof?', None, 'en'),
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
        self.assertEqual(detect_locale('12345', preferred_language='de', enabled_locales=SUPPORTED_LOCALES), 'en')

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
            'en',
        )


if __name__ == '__main__':
    unittest.main()
