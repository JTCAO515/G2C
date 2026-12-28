"""Unit tests for 7-locale message chip table, followups, and tool cards (I18N-P3-HARNESS-API)."""
import copy
import os
import unittest
from unittest.mock import patch

from cj_api.i18n_locales import SUPPORTED_LOCALES, SWITCH_7LANG, SWITCH_ENABLED_LOCALES
from cj_message import lio_cards, lio_chip_table, lio_followups as followups

EXTRA_LOCALES = ('fr', 'ja', 'ru', 'es', 'ko', 'de')
ALL_ENV = {SWITCH_7LANG: 'on', SWITCH_ENABLED_LOCALES: ','.join(SUPPORTED_LOCALES)}
PARTIAL_ENV = {SWITCH_7LANG: 'on', SWITCH_ENABLED_LOCALES: 'zh,en,ja,ko'}
PALACE = followups.Destination('故宫博物院', '116.397026,39.918058', '景山前街4号', 'The Palace Museum')


class ChipTableI18nTest(unittest.TestCase):
    def test_base_and_i18n_tables_valid(self):
        self.assertTrue(lio_chip_table.validate())
        self.assertTrue(lio_chip_table.validate_i18n())

    def test_validate_i18n_rejects_bad_rows(self):
        for mutate in (
            lambda t: t['topics']['food'][0].update(fr='x' * 25),
            lambda t: t['topics']['food'][0].update(ja='a\nb'),
            lambda t: t['topics']['food'][0].pop('ko'),
            lambda t: t['topics']['trip'].pop(),
            lambda t: t['topics']['trip'].__setitem__(1, dict(t['topics']['trip'][0])),
        ):
            table = copy.deepcopy(lio_chip_table.TABLE_I18N)
            mutate(table)
            with self.subTest(mutate=mutate), self.assertRaises(ValueError):
                lio_chip_table.validate_i18n(table)


class FollowupsI18nTest(unittest.TestCase):
    def test_all_i18n_labels_and_chips_within_24_chars(self):
        for key, mapping in followups.LABELS_I18N.items():
            self.assertEqual(set(mapping), set(EXTRA_LOCALES), key)
            for lang, text in mapping.items():
                self.assertTrue(1 <= len(text) <= 24, (key, lang, text))
        for topic, rows in followups.CHIP_TABLE_I18N.items():
            for row in rows:
                self.assertEqual(set(row), set(EXTRA_LOCALES), topic)
                for lang, text in row.items():
                    self.assertTrue(1 <= len(text) <= 24, (topic, lang, text))
        self.assertEqual(set(followups.SAVE_CHIP_I18N), set(EXTRA_LOCALES))
        for lang, text in followups.SAVE_CHIP_I18N.items():
            self.assertTrue(1 <= len(text) <= 24, (lang, text))

    def test_allowed_actions_and_chips_for_gated_by_switch(self):
        with patch.dict(os.environ, {}, clear=True):
            for locale in (*EXTRA_LOCALES, 'de'):
                actions = followups.allowed_actions('How do I pay with Alipay?', locale, arrival=True)
                self.assertEqual(actions[0].label, followups.LABELS['payment_setup'][1])
                chips = followups.chips_for('How do I pay with Alipay?', locale)
                self.assertEqual(chips[0], followups.CHIP_TABLE['payment'][0][1])

        with patch.dict(os.environ, ALL_ENV, clear=True):
            from cj_api.lio_planning_grounding import SAVE_ASSENT, planning_withdrawn, requests_save
            for locale in EXTRA_LOCALES:
                actions = followups.allowed_actions('How do I pay with Alipay?', locale, arrival=True)
                self.assertEqual(actions[0].label, followups.LABELS_I18N['payment_setup'][locale])
                chips = followups.chips_for('How do I pay with Alipay?', locale)
                self.assertEqual(chips[0], followups.CHIP_TABLE_I18N['payment'][0][locale])
                plan_chips = followups.chips_for('Plan a 3-day trip', locale)
                self.assertIn(followups.SAVE_CHIP[1], plan_chips)
                self.assertNotIn(followups.SAVE_CHIP_I18N[locale], plan_chips)
                self.assertIsNotNone(SAVE_ASSENT.fullmatch(followups.SAVE_CHIP[1]))
            for locale, question, expected_save in (
                ('zh', '帮我规划北京三天行程', followups.SAVE_CHIP[0]),
                ('zh-Hans', '帮我规划北京三天行程', followups.SAVE_CHIP[0]),
                ('en', 'Plan a 3-day trip', followups.SAVE_CHIP[1]),
                ('fr', 'Plan a 3-day trip', followups.SAVE_CHIP[1]),
                ('fr-CA', 'Plan a 3-day trip', followups.SAVE_CHIP[1]),
                ('ja', 'Plan a 3-day trip', followups.SAVE_CHIP[1]),
                ('ru', 'Plan a 3-day trip', followups.SAVE_CHIP[1]),
                ('es', 'Plan a 3-day trip', followups.SAVE_CHIP[1]),
                ('ko', 'Plan a 3-day trip', followups.SAVE_CHIP[1]),
                ('de', 'Plan a 3-day trip', followups.SAVE_CHIP[1]),
            ):
                with self.subTest(locale=locale):
                    plan_chips = followups.chips_for(question, locale)
                    self.assertIn(expected_save, plan_chips)
                    self.assertIsNotNone(SAVE_ASSENT.fullmatch(expected_save))
                    self.assertTrue(requests_save(expected_save))
                    self.assertFalse(planning_withdrawn(expected_save))
            self.assertEqual(
                followups.allowed_actions('How do I pay with Alipay?', 'pt')[0].label,
                followups.LABELS['payment_setup'][1],
            )

        with patch.dict(os.environ, PARTIAL_ENV, clear=True):
            self.assertEqual(
                followups.allowed_actions('How do I pay with Alipay?', 'ja')[0].label,
                followups.LABELS_I18N['payment_setup']['ja'],
            )
            self.assertEqual(
                followups.allowed_actions('How do I pay with Alipay?', 'fr')[0].label,
                followups.LABELS['payment_setup'][1],
            )


class ToolCardsI18nTest(unittest.TestCase):
    def test_labels_and_wire_validation_gated_by_switch(self):
        for kind, mapping in lio_cards.LABELS_I18N.items():
            self.assertEqual(set(mapping), set(EXTRA_LOCALES), kind)
            for lang, text in mapping.items():
                self.assertTrue(1 <= len(text) <= 24, (kind, lang, text))

        with patch.dict(os.environ, {}, clear=True):
            for locale in (*EXTRA_LOCALES, 'de'):
                card, = lio_cards.build('怎么打车去故宫', locale, destination=PALACE, taxi_topic=True)
                self.assertEqual(card['label'], lio_cards.LABELS['taxi'][1])
            fr_card = dict(card, label=lio_cards.LABELS_I18N['taxi']['fr'])
            self.assertIsNone(lio_cards.wire(lio_cards.effect([fr_card], 1)))

        with patch.dict(os.environ, ALL_ENV, clear=True):
            for locale in EXTRA_LOCALES:
                built = lio_cards.build(
                    '北京地铁和北京到上海的高铁，还有美元汇率，打车去故宫',
                    locale,
                    destination=PALACE,
                    library_city='beijing',
                    taxi_topic=True,
                )
                self.assertEqual(built[0]['label'], lio_cards.LABELS_I18N['taxi'][locale])
                self.assertEqual(built[1]['label'], lio_cards.LABELS_I18N['metro'][locale])
                self.assertEqual(built[2]['label'], lio_cards.LABELS_I18N['transport'][locale])
                self.assertEqual(lio_cards.wire(lio_cards.effect(built, 1)), built)

        with patch.dict(os.environ, PARTIAL_ENV, clear=True):
            ja_card, = lio_cards.build('北京地铁', 'ja', library_city='beijing')
            self.assertEqual(ja_card['label'], lio_cards.LABELS_I18N['metro']['ja'])
            self.assertEqual(lio_cards.wire(lio_cards.effect([ja_card], 1)), [ja_card])
            fr_card = dict(ja_card, label=lio_cards.LABELS_I18N['metro']['fr'])
            self.assertIsNone(lio_cards.wire(lio_cards.effect([fr_card], 1)))
            fallback_card, = lio_cards.build('北京地铁', 'fr', library_city='beijing')
            self.assertEqual(fallback_card['label'], lio_cards.LABELS['metro'][1])


if __name__ == '__main__':
    unittest.main()
