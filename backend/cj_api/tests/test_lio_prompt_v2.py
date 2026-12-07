"""#2436: the Lab answer prompt v-71470e56 behind CJ_LIO_PROMPT_V2 (off by default)."""
import hashlib
import os
import re
import unittest
from unittest.mock import patch

from cj_message import lio_prompt
from cj_message.lio_prompt import V2_LANGUAGE, V2_PARAGRAPHS, prompt_v2_enabled, render

# sha256 of the Lab export, paragraphs joined by one space (coord/notes/lio-prompt-v-71470e56-2026-12-07.md),
# and of the merged text: the Lab export with the template's **bold** example and straight quotes kept, and the
# day-by-day plan capped at 800 characters or 500 words (Lab ④, #2456; the Lab's 1000/600 is past where scores drop).
LAB_SHA256 = {'zh': '42ad0043263d2e82d16746c7e33e603acdfca18c2f9c8d1f823083d8b92a7e80',
              'en': '95ac74867cd19250b4565652790b3e212c3d0deb68449b7286fbcbb2cb6e34b8'}
MERGED_SHA256 = {'zh': '73db307834d7d91a0321da5c3e3c812e1474df6bdc11c098244b75c120b1bced',
                 'en': 'a4e28e881f92e5495b16b67baafebdb426300e0fe67e88c08b8473249d90c409'}
KEPT = (('“我是谁” or “Who am I?”', '"我是谁" or "Who am I?"'),
        ('Forbidden City (故宫) or WeChat (微信)', 'Forbidden City (**故宫**) or WeChat (**微信**)'),
        ('up to 1000 characters or 600 words in total', 'up to 800 characters or 500 words in total'))
ALL_HOST = dict(sources=True, traveler_question=True, tools=True, transit=True,
                dates=('2026-12-01', '2026-12-02'), destination=('成都市', '510100'), scene=' [scene data]')


def sentences(text):
    return [part.strip() for part in re.split(r'(?<=[.!?])\s+(?=[A-Z0-9"“])', text) if part.strip()]


def variants():
    for locale in ('zh', 'en'):
        for layout in ('flat', 'one-screen'):
            for detailed in (False, True):
                for flags in ({}, ALL_HOST, dict(no_destination=True), dict(legacy_weather=True)):
                    yield (locale, layout, detailed, tuple(flags)), dict(locale=locale, layout=layout,
                                                                         detailed=detailed, **flags)


def rendered(switch, call):
    with patch.dict(os.environ, {} if switch is None else {'CJ_LIO_PROMPT_V2': switch}):
        if switch is None:
            os.environ.pop('CJ_LIO_PROMPT_V2', None)
        return render(call.pop('locale'), **call)


class PromptV2(unittest.TestCase):
    def test_switch_is_off_unless_exactly_one_and_a_wrong_value_is_off_with_a_code(self):
        with patch.dict(os.environ, {}):
            os.environ.pop('CJ_LIO_PROMPT_V2', None)
            self.assertFalse(prompt_v2_enabled())
        with patch.dict(os.environ, {'CJ_LIO_PROMPT_V2': '0'}):
            self.assertFalse(prompt_v2_enabled())
        with patch.dict(os.environ, {'CJ_LIO_PROMPT_V2': '1'}):
            self.assertTrue(prompt_v2_enabled())
        for value in ('yes', 'on', ' 1', ''):
            with self.subTest(value=value), patch.dict(os.environ, {'CJ_LIO_PROMPT_V2': value}), \
                    self.assertLogs('cj_usage.audit', level='WARNING') as audit:
                self.assertFalse(prompt_v2_enabled())
                self.assertEqual(audit.output, ['WARNING:cj_usage.audit:LIO_SWITCH_INVALID name=CJ_LIO_PROMPT_V2'])

    def test_off_and_unset_render_the_same_bytes(self):
        for key, call in variants():
            with self.subTest(key=key):
                self.assertEqual(rendered('0', dict(call)), rendered(None, dict(call)))

    def test_on_changes_only_the_flat_detailed_answer(self):
        for key, call in variants():
            locale, layout, detailed, _ = key
            with self.subTest(key=key):
                off, on = rendered(None, dict(call)), rendered('1', dict(call))
                if layout == 'flat' and detailed:
                    self.assertNotEqual(off, on)
                else:
                    self.assertEqual(off, on)

    def test_fixed_part_is_the_lab_export_word_for_word(self):
        for locale in ('zh', 'en'):
            with self.subTest(locale=locale):
                text = rendered('1', dict(locale=locale, layout='flat', detailed=True))
                self.assertEqual(hashlib.sha256(text.encode()).hexdigest(), MERGED_SHA256[locale])
                lab = text
                for lab_mark, kept in KEPT:
                    lab = lab.replace(kept, lab_mark)
                self.assertEqual(hashlib.sha256(lab.encode()).hexdigest(), LAB_SHA256[locale])
                paragraphs = [V2_LANGUAGE[locale] if p is None else p for p in V2_PARAGRAPHS]
                self.assertEqual(text, ' '.join(paragraphs))
        # The two locales differ only in the language paragraph.
        self.assertEqual([index for index, p in enumerate(V2_PARAGRAPHS) if p is None], [14])
        self.assertTrue(V2_LANGUAGE['zh'].startswith(lio_prompt.LANGUAGE['zh']))
        self.assertTrue(V2_LANGUAGE['en'].startswith('Write the whole answer in English.'))

    def test_host_sections_sit_between_lab_paragraphs_only(self):
        for locale in ('zh', 'en'):
            with self.subTest(locale=locale):
                text = rendered('1', dict(locale=locale, layout='flat', detailed=True, **ALL_HOST))
                paragraphs = [V2_LANGUAGE[locale] if p is None else p for p in V2_PARAGRAPHS]
                expected = []
                for index, paragraph in enumerate(paragraphs):
                    expected.append(paragraph)
                    expected += {0: [lio_prompt.TOOLS], 9: [lio_prompt.TRANSIT], 19: [lio_prompt.SOURCES],
                                 20: [lio_prompt.TRAVELER_UNKNOWN]}.get(index, [])
                expected = ' '.join(expected)
                expected += (' In China, today is 2026-12-01 and tomorrow is 2026-12-02.'
                             ' Use the confirmed destination timezone and administrative code for tools: 成都市 510100.'
                             ' [scene data]')
                self.assertEqual(text, expected)
                parts = sentences(text)
                self.assertEqual(len(parts), len(set(parts)), [part for part in parts if parts.count(part) > 1])

    def test_without_host_flags_no_host_section_is_added(self):
        for locale in ('zh', 'en'):
            text = rendered('1', dict(locale=locale, layout='flat', detailed=True, no_destination=True))
            for section in (lio_prompt.TOOLS, lio_prompt.TRANSIT, lio_prompt.SOURCES, lio_prompt.TRAVELER_UNKNOWN):
                self.assertNotIn(section, text)
            self.assertTrue(text.endswith(' ' + lio_prompt.NO_DESTINATION))

    def test_every_template_rule_is_still_in_the_lab_version(self):
        # The Lab version keeps every fixed sentence of the flat detailed template except, in English, the
        # bold-name example the Lab rewrote (its bold markers are kept).
        bold = ('Follow the first mention of each place, dish, station or useful phrase with its Chinese name in bold, '
                'such as Forbidden City (**故宫**); Chinese appears only there.')
        for locale, rewritten in (('zh', []), ('en', [bold])):
            with self.subTest(locale=locale):
                old = rendered(None, dict(locale=locale, layout='flat', detailed=True))
                new = rendered('1', dict(locale=locale, layout='flat', detailed=True))
                self.assertEqual([s for s in sentences(old) if s not in new], rewritten)
                self.assertNotIn('“', new)
                self.assertEqual(new.count('**'), 4 if locale == 'en' else 0)

    def test_real_answer_path_uses_the_lab_version_only_when_both_switches_are_on(self):
        from test_lio_prompt_template import RealAnswerPath
        case = RealAnswerPath('test_real_answer_system_is_one_render_when_the_switch_is_on')
        self.addCleanup(case.doCleanups)
        question = '外国游客在中国怎么用支付宝？'
        with patch.dict(os.environ, {'CJ_LIO_PROMPT_V2': '1'}):
            on = case.system_for(question, 'zh', switch='1')
            template_off = case.system_for(question, 'zh', switch='0')
        os.environ.pop('CJ_LIO_PROMPT_V2', None)
        off = case.system_for(question, 'zh', switch='1')
        self.assertTrue(on.startswith(V2_PARAGRAPHS[0] + ' ' + lio_prompt.TOOLS + ' ' + V2_PARAGRAPHS[1]))
        self.assertIn(lio_prompt.NO_DESTINATION, on)
        self.assertTrue(off.startswith(lio_prompt.ROLE + ' ' + lio_prompt.TOOLS))
        self.assertNotIn(V2_PARAGRAPHS[1], off)
        # The Lab version lives in the template: with CJ_LIO_PROMPT_TEMPLATE off the old prompt stays.
        self.assertNotIn(V2_PARAGRAPHS[1], template_off)


if __name__ == '__main__':
    unittest.main()
