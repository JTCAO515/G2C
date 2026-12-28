"""Unit tests for backend/cj_api/i18n_locales.py (I18N-P1-BE-BASE)."""
import logging
import os
import unittest
from unittest.mock import patch

from cj_api import i18n_locales as mod


class ConstantsTest(unittest.TestCase):
    def test_canonical_constants(self):
        self.assertEqual(mod.SUPPORTED_LOCALES, ('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko', 'de'))
        self.assertEqual(mod.DEFAULT_LOCALES, ('zh', 'en'))
        self.assertEqual(mod.FALLBACK_LOCALE, 'en')
        self.assertEqual(mod.SHOW_CARD_LOCALE, 'zh')
        self.assertEqual(set(mod.BCP47_TAGS), set(mod.SUPPORTED_LOCALES))
        self.assertEqual(mod.BCP47_TAGS['zh'], 'zh-Hans')
        self.assertEqual(mod.BCP47_TAGS['fr'], 'fr-FR')
        self.assertEqual(mod.BCP47_TAGS['ja'], 'ja-JP')
        self.assertEqual(mod.BCP47_TAGS['ru'], 'ru-RU')
        self.assertEqual(mod.BCP47_TAGS['es'], 'es')
        self.assertEqual(mod.BCP47_TAGS['ko'], 'ko-KR')
        self.assertEqual(mod.BCP47_TAGS['de'], 'de-DE')
        self.assertEqual(set(mod.LANGUAGE_NAMES), set(mod.SUPPORTED_LOCALES))


class SwitchesTest(unittest.TestCase):
    def test_master_switch_defaults_off_and_fails_closed(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(mod.i18n_7lang_enabled())
        with patch.dict(os.environ, {mod.SWITCH_7LANG: 'off'}, clear=True):
            self.assertFalse(mod.i18n_7lang_enabled())
        with patch.dict(os.environ, {mod.SWITCH_7LANG: 'on'}, clear=True):
            self.assertTrue(mod.i18n_7lang_enabled())
        for bad in ('', '1', 'true', 'ON', 'yes', ' on', 'on ', 'observe', 'bad-sentinel', 'SECRET_TOKEN_123'):
            with self.subTest(bad=bad), patch.dict(os.environ, {mod.SWITCH_7LANG: bad}, clear=True):
                with self.assertLogs('cj_usage.audit', level=logging.WARNING) as logs:
                    self.assertFalse(mod.i18n_7lang_enabled())
                self.assertTrue(any('I18N_7LANG_SWITCH_INVALID' in line for line in logs.output))
                if len(bad) > 1:
                    self.assertFalse(any(bad in line for line in logs.output))

    def test_enabled_locales_gated_by_master_switch_and_fails_closed(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(mod.enabled_locales(), ('zh', 'en'))
        with patch.dict(os.environ, {mod.SWITCH_ENABLED_LOCALES: 'zh,en,ja,ko'}, clear=True):
            self.assertEqual(mod.enabled_locales(), ('zh', 'en'))
        with patch.dict(os.environ, {mod.SWITCH_7LANG: 'off', mod.SWITCH_ENABLED_LOCALES: 'zh,en,ja,ko'}, clear=True):
            self.assertEqual(mod.enabled_locales(), ('zh', 'en'))
        with patch.dict(os.environ, {mod.SWITCH_7LANG: 'on'}, clear=True):
            self.assertEqual(mod.enabled_locales(), ('zh', 'en'))
        with patch.dict(os.environ, {mod.SWITCH_7LANG: 'on', mod.SWITCH_ENABLED_LOCALES: 'ja,ko'}, clear=True):
            self.assertEqual(mod.enabled_locales(), ('zh', 'en', 'ja', 'ko'))
        with patch.dict(os.environ, {mod.SWITCH_7LANG: 'on', mod.SWITCH_ENABLED_LOCALES: ' zh , ko , fr , ko '}, clear=True):
            self.assertEqual(mod.enabled_locales(), ('zh', 'en', 'fr', 'ko'))
        with patch.dict(os.environ, {mod.SWITCH_7LANG: 'on', mod.SWITCH_ENABLED_LOCALES: 'de,ko,es,ru,ja,fr,en,zh'}, clear=True):
            self.assertEqual(mod.enabled_locales(), mod.SUPPORTED_LOCALES)

        for bad in ('', '   ', 'pt', 'zh,en,ar', 'zh,en,zh-Hant', 'JA', 'fr-FR', 'zh,,en', 'zh,', '*', 'all', 'SECRET_LOC_789'):
            env = {mod.SWITCH_7LANG: 'on', mod.SWITCH_ENABLED_LOCALES: bad}
            with self.subTest(bad=bad), patch.dict(os.environ, env, clear=True):
                with self.assertLogs('cj_usage.audit', level=logging.WARNING) as logs:
                    self.assertEqual(mod.enabled_locales(), ('zh', 'en'))
                self.assertTrue(any('I18N_ENABLED_LOCALES_INVALID' in line for line in logs.output))
                if bad in ('zh,en,ar', 'zh,en,zh-Hant', 'fr-FR', 'JA', 'SECRET_LOC_789'):
                    self.assertFalse(any(bad in line for line in logs.output))

    def test_pivot_safety_mode_defaults_off_and_fails_closed(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(mod.pivot_safety_mode(), 'off')
        for mode in ('off', 'observe', 'on'):
            with self.subTest(mode=mode), patch.dict(os.environ, {mod.SWITCH_PIVOT_SAFETY: mode}, clear=True):
                self.assertEqual(mod.pivot_safety_mode(), mode)
        for bad in ('', '1', 'true', 'ON', 'OBSERVE', 'yes', 'shadow', 'SECRET_PIVOT_456'):
            with self.subTest(bad=bad), patch.dict(os.environ, {mod.SWITCH_PIVOT_SAFETY: bad}, clear=True):
                with self.assertLogs('cj_usage.audit', level=logging.WARNING) as logs:
                    self.assertEqual(mod.pivot_safety_mode(), 'off')
                self.assertTrue(any('I18N_PIVOT_SAFETY_SWITCH_INVALID' in line for line in logs.output))
                if len(bad) > 1:
                    self.assertFalse(any(bad in line for line in logs.output))


class NormalizeLocaleTest(unittest.TestCase):
    def test_all_supported_variants_when_enabled(self):
        cases = (
            ('zh', 'zh'), ('zh-CN', 'zh'), ('zh_CN', 'zh'), ('zh-SG', 'zh'),
            ('zh-Hans', 'zh'), ('zh-Hans-CN', 'zh'), ('ZH_hans', 'zh'),
            ('en', 'en'), ('en-US', 'en'), ('en-GB', 'en'),
            ('fr', 'fr'), ('fr-FR', 'fr'), ('fr-CA', 'fr'), ('fr_fr', 'fr'),
            ('ja', 'ja'), ('ja-JP', 'ja'), ('JA_jp', 'ja'),
            ('ru', 'ru'), ('ru-RU', 'ru'), ('ru-BY', 'ru'),
            ('es', 'es'), ('es-ES', 'es'), ('es-419', 'es'), ('es-MX', 'es'),
            ('ko', 'ko'), ('ko-KR', 'ko'), (' ko_KR ', 'ko'),
            ('de', 'de'), ('de-DE', 'de'), ('de-AT', 'de'), (' de_CH ', 'de'),
        )
        env = {mod.SWITCH_7LANG: 'on', mod.SWITCH_ENABLED_LOCALES: ','.join(mod.SUPPORTED_LOCALES)}
        with patch.dict(os.environ, env, clear=True):
            for raw, expected in cases:
                with self.subTest(raw=raw):
                    self.assertEqual(mod.normalize_locale(raw), expected)

    def test_unknown_traditional_rtl_and_malformed_fall_back_to_en(self):
        bad_values = (
            'zh-Hant', 'zh-Hant-TW', 'zh-TW', 'zh-HK', 'zh-MO', 'zh-yue',
            'ar', 'ar-SA', 'pt', 'pt-BR', 'it', 'nl', 'xx',
            '', '   ', None, 123, True, ['zh'], b'zh',
            'en--US', 'zh;drop', 'english', 'zh-', '-en',
        )
        with patch.dict(os.environ, {}, clear=True):
            for raw in bad_values:
                with self.subTest(raw=raw):
                    self.assertEqual(mod.normalize_locale(raw, enabled=mod.SUPPORTED_LOCALES), 'en')

    def test_disabled_locales_fall_back_to_en(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(mod.normalize_locale('zh'), 'zh')
            self.assertEqual(mod.normalize_locale('en'), 'en')
            for loc in ('fr', 'ja', 'ru', 'es', 'ko', 'fr-FR', 'ja-JP', 'ru-RU', 'es-ES', 'ko-KR'):
                with self.subTest(loc=loc):
                    self.assertEqual(mod.normalize_locale(loc), 'en')

        env = {mod.SWITCH_7LANG: 'on', mod.SWITCH_ENABLED_LOCALES: 'zh,en,ja,ko'}
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual(mod.normalize_locale('ja-JP'), 'ja')
            self.assertEqual(mod.normalize_locale('ko-KR'), 'ko')
            for loc in ('fr', 'ru', 'es'):
                with self.subTest(loc=loc):
                    self.assertEqual(mod.normalize_locale(loc), 'en')

    def test_explicit_enabled_filters_unsupported_codes(self):
        self.assertEqual(mod.normalize_locale('de', enabled=('zh', 'en', 'de', 'ar')), 'de')
        self.assertEqual(mod.normalize_locale('pt', enabled=('zh', 'en', 'pt', 'ar')), 'en')
        self.assertEqual(mod.normalize_locale('ar', enabled=('zh', 'en', 'de', 'ar')), 'en')
        self.assertEqual(mod.normalize_locale('fr-CA', enabled=('zh', 'en', 'fr')), 'fr')
        self.assertEqual(mod.normalize_locale('fr-CA', enabled=('zh', 'en')), 'en')


if __name__ == '__main__':
    unittest.main()
