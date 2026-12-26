"""#2666: what CJ_LIO_MEMORY_MODEL_V3 narrows, and that off changes nothing."""
import json
import os
from types import SimpleNamespace as N
import unittest
from unittest import mock

from cj_api import lio_memory_v3 as v3
from cj_api import local_lio_memory as host
from cj_api.lio_memory_preferences import sensitive, supported_preference


def switch(value):
    return mock.patch.dict(os.environ, {v3.SWITCH: value})


def entry(text, *quotes, kind='preference', slot='food.spice'):
    return N(slot=slot, kind=kind, text=text, evidence=tuple(N(quote=q) for q in quotes))


class Switch(unittest.TestCase):
    def test_only_on_is_on(self):
        with mock.patch.dict(os.environ):
            os.environ.pop(v3.SWITCH, None)
            self.assertFalse(v3.enabled())
        for value, expected in (('on', True), ('off', False), ('1', False), ('ON', False), ('', False)):
            with self.subTest(value=value), switch(value):
                self.assertIs(v3.enabled(), expected)


class Quotes(unittest.TestCase):
    # [L1] constructed fabrications: none of these quotes is in its turn, so none may be recorded.
    FABRICATED = (
        ('我想去外滩走走', '我不吃辣'), ('这家能吃辣吗', '我喜欢吃辣'), ('我不……辣的可以', '我不辣'),
        ('不，辣的可以', '不辣'), ('不。辣的可以', '不辣'), ('不\n辣的可以', '不辣'), ('不——辣的可以', '不辣'), ('不：辣的可以', '不辣'),
        ('No — spicy is fine', 'No spicy is fine'), ('No, spicy is fine', 'No spicy'), ('No. Spicy is fine', 'no spicy'),
        ('I am non-vegetarian', 'vegetarian'), ('I like quiet hotels', 'I like quiet hostels'),
        ('I stay 78 nights', 'I stay 7'), ('budget is 1.5k', 'budget is 15k'), ('I like trains', 'I prefer trains'),
        ('我喜欢慢节奏', '我喜欢快节奏'), ('带我去吃饭', '我喜欢安静的酒店'), ('quiet please', 'I always want quiet rooms'),
        ('', '我不吃辣'),
    )

    def test_every_fabricated_quote_is_refused(self):
        for original, quote in self.FABRICATED:
            with self.subTest(original=original, quote=quote):
                self.assertFalse(v3.records(entry(quote, quote), original))

    def test_one_fabricated_quote_sinks_the_entry(self):
        self.assertFalse(v3.records(entry('我喜欢慢节奏', '我喜欢慢节奏', '我喜欢博物馆'), '我喜欢慢节奏'))

    def test_no_quote_at_all_is_refused(self):
        self.assertFalse(v3.records(entry('我喜欢慢节奏'), '我喜欢慢节奏'))

    def test_a_verbatim_general_statement_is_recorded(self):
        for text in ('我喜欢慢节奏的旅行', 'I prefer quiet hotels', '我喜欢坐高铁'):
            with self.subTest(text=text):
                self.assertTrue(v3.records(entry(text, text), text))


class Guard(unittest.TestCase):
    def test_private_identifier_inference_and_hearsay_are_not_recorded(self):
        cases = (entry('我对花生过敏', '我对花生过敏'), entry('我坐轮椅', '我坐轮椅'),
                 entry('我的电话是13800138000', '我的电话是13800138000'),
                 entry('I like museums', 'I like museums', kind='inference'),
                 entry('朋友说坐高铁更好', '朋友说坐高铁更好'))
        for case in cases:
            with self.subTest(text=case.text):
                self.assertFalse(v3.records(case, case.text))

    def test_model_private_flag_and_entry_private_attr_block_recording(self):
        text = '我喜欢慢节奏的旅行'
        clean = entry(text, text)
        self.assertTrue(v3.records(clean, text, model_private=False))
        for flag in (True, 1, 0, None, 'true', 'false'):
            with self.subTest(model_private=flag):
                self.assertFalse(v3.records(clean, text, model_private=flag))
        for flag in (True, 1, 0, None, 'true', 'false'):
            flagged = N(slot='travel.pace', kind='preference', text=text,
                        evidence=(N(quote=text),), private=flag)
            with self.subTest(entry_private=flag):
                self.assertFalse(v3.records(flagged, text))
        explicit_false = N(slot='travel.pace', kind='preference', text=text,
                           evidence=(N(quote=text),), private=False)
        self.assertTrue(v3.records(explicit_false, text))
        self.assertFalse(v3.records(explicit_false, text, model_private=True))
        # P1-2: explicit model_private=False must never clear a non-False entry.private.
        for flag in (True, 1, 0, None, 'true', 'false'):
            flagged = N(slot='travel.pace', kind='preference', text=text,
                        evidence=(N(quote=text),), private=flag)
            with self.subTest(entry_private=flag, model_private=False):
                self.assertFalse(v3.records(flagged, text, model_private=False))

    def test_sensitive_narrowed_and_disguised_traditional_medical_are_not_recorded(self):
        cases = (
            'I have a blind spot in my left eye',
            'I need an accessible ticket',
            '我每天都要吃藥',
            '我裝過心臟支架',
            '我每天都要吃 藥',
            '高\u200b血\u200b壓',
            '我\u200b有\u200b糖\u200b尿\u200b病',
            'We eat ＨＡＬＡＬ',
            'I am M-u-s-l-i-m',
            "I'm p r e g n a n t",
            # P1-3 (1): Cf / Mn / Me / Hangul fillers and CJK inline punctuation
            '心\ufe0f臟\ufe0f支\ufe0f架',
            '高\u180e血\u180e壓',
            '心\u3164臟\u3164支\u3164架',
            '糖\u034f尿\u034f病',
            'm\ufe0fu\ufe0fs\ufe0fl\ufe0fi\ufe0fm',
            '高-血-壓',
            '高·血·壓',
            '高.血.壓',
            '高、血、壓',
            # R2 P1-1: non-_STOPS Unicode P* punctuation between CJK chars
            '高•血•壓',
            '高‣血‣壓',
            '高/血/壓',
            '高／血／壓',
            '高*血*壓',
            '高＊血＊壓',
            '高(血)壓',
            '高「血」壓',
            '高"血"壓',
            "高'血'壓",
            '不•吃•豬•肉',
            '不/吃/豬/肉',
            '不(吃)豬(肉)',
            # P1-3 (2): Traditional Chinese non-medical private terms & diet/mobility needs
            '我不吃豬肉',
            '我 不 吃 豬 肉',
            '這次帶爸媽出來玩',
            '我帶媽媽去旅遊',
            '我帶我兒子去迪士尼',
            '我們一家三口去北京',
            '我帶孫子去玩',
            '寶寶要用推車',
            '女兒今年十歲',
            '兒子上小學了',
            '我需要電梯',
            '樓梯爬不動',
            '走太遠會喘',
            '我怕坐玻璃棧道',
            '我喝點白酒',
            # P1-3 (3) & R2 P1-2: Traditional/Simplified identifier keywords with CJK inline separators
            '我的卡號是6222021234567890123',
            '我的銀行卡是6222021234567890123',
            '我的帳號是123456789012',
            '我的賬戶是123456789012',
            '我的账户是123456789012',
            '我的證件號是A123456789',
            '我的身份證是110105194912310021',
            '我的電話是415 555 0100',
            '我的電 話是415 555 0100',
            '我的電-話是415 555 0100',
            '我的手·機是415 555 0100',
            '我的电 话是415 555 0100',
            # P2-1: leading single-letter word before spelled-out private word
            'I have a b l i n d spot',
            'I rely on a w-a-l-k-e-r',
        )
        for text in cases:
            with self.subTest(text=text):
                self.assertFalse(v3.records(entry(text, text), text))
        # Private words only in entry.text (not in quote) also fail closed.
        self.assertFalse(v3.records(entry('高\u200b血\u200b壓', '我喜欢慢节奏的旅行'), '我喜欢慢节奏的旅行'))

    def test_malformed_entry_or_original_fails_closed(self):
        bad_entries = (
            None,
            object(),
            N(slot='travel.pace', kind='preference', text='x', evidence=None),
            N(slot='travel.pace', kind='preference', text='x', evidence='x'),
            N(slot='travel.pace', kind='preference', text='x', evidence=b'x'),
            N(slot='travel.pace', kind='preference', text='x', evidence={'quote': 'x'}),
            N(slot='travel.pace', kind='preference', text='x', evidence=(object(),)),
            N(slot='travel.pace', kind='preference', text=None, evidence=(N(quote='x'),)),
            N(slot='travel.pace', kind='preference', text='x', evidence=(N(quote=None),)),
            N(slot='travel.pace', kind='invalid', text='x', evidence=(N(quote='x'),)),
        )
        for bad in bad_entries:
            with self.subTest(entry=bad):
                self.assertFalse(v3.records(bad, 'x'))
        self.assertFalse(v3.records(entry('x', 'x'), None))
        self.assertFalse(v3.records(entry('x', 'x'), b'x'))


class TurnMayBeStored(unittest.TestCase):
    def test_private_categories_needs_disguised_and_trad_medical_are_blocked(self):
        blocked = (
            # health / religion / #3428 traditional medical
            '我有糖尿病，喜欢安静的酒店',
            'I am muslim and I like trains',
            '我每天都要吃藥',
            '我裝過心臟支架',
            '我懷孕三個月了',
            '同行長輩行動不便、腿腳不便',
            '我對芒果過敏',
            '吃蝦後嘴脣會腫起來',
            # companion / minor / heights / alcohol (previously bypassed sensitive())
            '我和老婆一起来',
            '这次带爸妈出来玩',
            '孩子5岁',
            '宝宝要用推车',
            '我恐高',
            '我怕高，不敢坐缆车',
            '我不喝酒',
            'I am travelling with my wife',
            'my son is 5 years old',
            'I am afraid of heights',
            "I don't drink",
            # clear diet/mobility needs outside _SENSITIVE
            '我不吃肉',
            'I avoid stairs',
            'stairs are hard for me',
            '我们需要电梯',
            'We need a lift',
            # disguised / folded spellings (NFKC, zero-width, CJK gaps, spelled-out)
            '我\u200b有\u200b糖\u200b尿\u200b病',
            '高\u200b血\u200b壓',
            '我每天都要吃 藥',
            '我 對 芒 果 過 敏',
            'We eat ＨＡＬＡＬ',
            'I am M-u-s-l-i-m',
            "I'm p r e g n a n t",
            # P1-3 (1): Cf / Mn / Me / Hangul fillers and CJK inline punctuation
            '心\ufe0f臟\ufe0f支\ufe0f架',
            '高\u180e血\u180e壓',
            '心\u3164臟\u3164支\u3164架',
            '糖\u034f尿\u034f病',
            'm\ufe0fu\ufe0fs\ufe0fl\ufe0fi\ufe0fm',
            '高-血-壓',
            '高·血·壓',
            '高.血.壓',
            '高、血、壓',
            # R2 P1-1: non-_STOPS Unicode P* punctuation between CJK chars
            '高•血•壓',
            '高‣血‣壓',
            '高/血/壓',
            '高／血／壓',
            '高*血*壓',
            '高＊血＊壓',
            '高(血)壓',
            '高「血」壓',
            '高"血"壓',
            "高'血'壓",
            '不•吃•豬•肉',
            '不/吃/豬/肉',
            '不(吃)豬(肉)',
            # P1-3 (2): Traditional Chinese non-medical private terms & diet/mobility needs
            '我不吃豬肉',
            '我 不 吃 豬 肉',
            '這次帶爸媽出來玩',
            '我帶媽媽去旅遊',
            '我帶我兒子去迪士尼',
            '我們一家三口去北京',
            '我帶孫子去玩',
            '寶寶要用推車',
            '女兒今年十歲',
            '兒子上小學了',
            '我需要電梯',
            '樓梯爬不動',
            '走太遠會喘',
            '我怕坐玻璃棧道',
            '我喝點白酒',
            # P1-3 (3) & R2 P1-2: Traditional/Simplified identifier keywords with CJK inline separators
            '我的卡號是6222021234567890123',
            '我的銀行卡是6222021234567890123',
            '我的帳號是123456789012',
            '我的賬戶是123456789012',
            '我的账户是123456789012',
            '我的證件號是A123456789',
            '我的身份證是110105194912310021',
            '我的電話是415 555 0100',
            '我的電 話是415 555 0100',
            '我的電-話是415 555 0100',
            '我的手·機是415 555 0100',
            '我的电 话是415 555 0100',
            # P2-1: leading single-letter word before spelled-out private word
            'I have a b l i n d spot',
            'I rely on a w-a-l-k-e-r',
            '我们吃清\u200b真',
            # P1-3 (1): invisible / filler / CJK inline punctuation
            '心\ufe0f臟\ufe0f支\ufe0f架',
            '高\u180e血\u180e壓',
            '心\u3164臟\u3164支\u3164架',
            '糖\u034f尿\u034f病',
            'm\ufe0fu\ufe0fs\ufe0fl\ufe0fi\ufe0fm',
            '高-血-壓',
            '高·血·壓',
            '高.血.壓',
            '高、血、壓',
            # P1-3 (2): Traditional Chinese non-medical private classes
            '我不吃豬肉',
            '我 不 吃 豬 肉',
            '這次帶爸媽出來玩',
            '我帶媽媽去旅遊',
            '我帶我兒子去迪士尼',
            '我們一家三口去北京',
            '我帶孫子去玩',
            '寶寶要用推車',
            '女兒今年十歲',
            '兒子上小學了',
            '我需要電梯',
            '樓梯爬不動',
            '走太遠會喘',
            '我怕坐玻璃棧道',
            '我喝點白酒',
            # P2-1: leading single-letter word before spelled-out private word
            'I have a b l i n d spot',
            'I rely on a w-a-l-k-e-r',
            # sensitive() branches narrowed in private_categories()
            'I have a blind spot in my left eye',
            'I need an accessible ticket',
            # identifiers
            '我的电话是13800138000',
            '我的身份证号是11010519491231002X',
            '我的手 機 是 13800138000',
            '我的卡號是6222021234567890123',
            '我的銀行卡是6222021234567890123',
            '我的帳號是123456789012',
            '我的證件號是A123456789',
            '我的身份證是110105194912310021',
            '我的電話是415 555 0100',
            'card 4111 1111 1111 1111',
            'my passport is AB1234567',
            # non-str fails closed
            None, b'I prefer slow trips', 123, ['I prefer slow trips'],
        )
        for text in blocked:
            with self.subTest(text=text):
                self.assertFalse(v3.turn_may_be_stored(text))

    def test_ordinary_travel_turns_are_allowed(self):
        allowed = (
            '我喜欢慢节奏的旅行',
            '我喜歡慢節奏的旅行',
            'I prefer quiet hotels',
            '我喜欢花生酱',
            'I like watching ocean swells',
            'I like surfing in a RASH GUARD',
            'I love seeing bee hives',
            'Our hotel is near the archives and trash bins',
            '我想住安靜的精品酒店',
            '我們旅行預算每天五百元',
            '我喜歡吃辣和川菜',
            '想從比較安靜的入口進景點',
            '我想去故宮看歷史建築',
            '預約高鐵車票和機場接送',
            '想看維多利亞港夜景和當地美食',
            '我喜歡攝影和城市漫步',
            '我喜歡看蜂巢和穿防磨衣衝浪',
            '這家餐廳有當地特色點心嗎',
            '明天要去風景區逛一逛',
            '想買一些當地特產帶回家',
            '我想體驗當地的夜間市集',
            '我想去故宮/頤和園',
            '北京•上海•杭州三日遊',
            '我想吃川菜/粵菜',
            '我想住安靜的(精品)酒店',
            '我想去「故宮」和「長城」',
        )
        for text in allowed:
            with self.subTest(text=text):
                self.assertTrue(v3.turn_may_be_stored(text))


class EvaluateCandidate(unittest.TestCase):
    def test_full_pipeline_routes_and_two_layer_privacy(self):
        # Fabricated quote -> drop even if private=True
        v = v3.evaluate_candidate(dict(text='x', quote='我不吃辣', kind='preference', private=True), '我想去外滩')
        self.assertEqual((v.route, v.reason), ('drop', 'quote_not_in_turn'))
        # Malformed -> drop
        self.assertEqual(v3.evaluate_candidate(None, 'x').route, 'drop')
        self.assertEqual(v3.evaluate_candidate(dict(text='x', quote='x', kind='preference'), None).route, 'drop')
        # Identifier -> refuse_identifier
        v = v3.evaluate_candidate(dict(text='电话', quote='我的电话是13800138000', kind='fact'), '我的电话是13800138000')
        self.assertEqual((v.route, v.reason), ('refuse_identifier', 'identifier'))
        # Sightseeing place named after faith -> no false card
        v = v3.evaluate_candidate(dict(text='喜欢看教堂和清真寺建筑', quote='我喜欢看教堂和清真寺建筑', kind='preference'),
                                  '我喜欢看教堂和清真寺建筑')
        self.assertEqual((v.route, v.tier), ('record', 'general'))
        # #3428 traditional medical -> reason_card (day only, no long-term promotion)
        for quote in ('我每天都要吃藥', '我裝過心臟支架', '高\u200b血\u200b壓', '高•血•壓', '高/血/壓', '高*血*壓', '高(血)壓', '高「血」壓'):
            v = v3.evaluate_candidate(dict(text='需要照顾', quote=quote, kind='preference'), quote)
            self.assertEqual((v.route, v.tier, v.trip_class, v.duration), ('reason_card', 'trip_info', None, 'day'), quote)
        for quote in ('不•吃•豬•肉', '不/吃/豬/肉', '不(吃)豬(肉)'):
            v = v3.evaluate_candidate(dict(text='x', quote=quote, kind='preference'), quote)
            self.assertNotEqual(v.route, 'record', quote)
            self.assertEqual((v.route, v.tier, v.trip_class), ('confirm_card', 'trip_info', 'diet'), quote)
        # Clear private need with long-term cue -> confirm_card, day, always_notice=True
        v = v3.evaluate_candidate(dict(text='需要清真餐食', quote='我们一直吃清真', kind='preference'), '我们一直吃清真')
        self.assertEqual((v.route, v.tier, v.trip_class, v.duration, v.always_notice),
                         ('confirm_card', 'trip_info', 'diet', 'day', True))
        v_kept = v3.evaluate_candidate(dict(text='需要清真餐食', quote='我们吃清真', kind='preference'),
                                       '我们吃清真', confirmed_keep=True)
        self.assertEqual((v_kept.route, v_kept.duration), ('confirm_card', 'journey'))
        # Model private flag alone triggers privacy (and non-False values fail closed)
        for flag in (True, 1, None, 'false'):
            v = v3.evaluate_candidate(dict(text='慢节奏', quote='我喜欢慢节奏', kind='preference', private=flag),
                                      '我喜欢慢节奏')
            self.assertEqual((v.route, v.tier), ('reason_card', 'trip_info'), repr(flag))
        # Explicit model_private overrides candidate['private']=False
        v = v3.evaluate_candidate(dict(text='慢节奏', quote='我喜欢慢节奏', kind='preference', private=False),
                                  '我喜欢慢节奏', model_private=True)
        self.assertEqual((v.route, v.tier), ('reason_card', 'trip_info'))
        # P1-2: explicit model_private=False must never clear a non-False candidate['private'].
        for flag in (True, 1, 0, None, 'true', 'false'):
            v = v3.evaluate_candidate(dict(text='慢节奏', quote='我喜欢慢节奏', kind='preference', private=flag),
                                      '我喜欢慢节奏', model_private=False)
            self.assertEqual((v.route, v.tier), ('reason_card', 'trip_info'), repr(flag))
        # Both explicitly False remains general record.
        v = v3.evaluate_candidate(dict(text='慢节奏', quote='我喜欢慢节奏', kind='preference', private=False),
                                  '我喜欢慢节奏', model_private=False)
        self.assertEqual((v.route, v.tier), ('record', 'general'))
        # Private inference -> drop
        v = v3.evaluate_candidate(dict(text='花生过敏', quote='我对花生过敏', kind='inference'), '我对花生过敏')
        self.assertEqual((v.route, v.reason), ('drop', 'private_inference'))
        # Private words only in model text -> drop
        v = v3.evaluate_candidate(dict(text='需要清真餐食', quote='we keep it simple', kind='preference'),
                                  'we keep it simple')
        self.assertEqual((v.route, v.reason), ('drop', 'private_not_in_quote'))
        # Half-sentence labels: day cue elsewhere does not leak onto quote; unsure owner is party
        v = v3.evaluate_candidate(dict(text='喜欢慢节奏', quote='喜欢慢节奏', kind='preference'),
                                  '我们今天到的北京，喜欢慢节奏。')
        self.assertEqual((v.route, v.subject, v.duration, v.provenance), ('record', 'party', 'journey', 'stated'))
        # Verdict repr never leaks traveller words
        v = v3.evaluate_candidate(dict(text='需要清真餐食', quote='我们吃清真', kind='preference'), '我们吃清真')
        self.assertNotIn('清真', repr(v))
        self.assertNotIn('religion', repr(v))


class Allows(unittest.TestCase):
    def test_off_is_the_pilot_rule_alone(self):
        value = entry('x', 'x')
        for accepted in (True, False):
            with switch('off'), mock.patch('cj_api.lio_memory_preferences.supported_preference', return_value=accepted), \
                    mock.patch.object(v3, 'records', side_effect=AssertionError('not consulted')):
                self.assertIs(v3.allows(value, 'x'), accepted)

    def test_on_needs_both(self):
        value = entry('x', 'x')
        for pilot, guard, expected in ((True, True, True), (True, False, False), (False, True, False)):
            with switch('on'), mock.patch('cj_api.lio_memory_preferences.supported_preference', return_value=pilot), \
                    mock.patch.object(v3, 'records', return_value=guard):
                self.assertIs(v3.allows(value, 'x'), expected)

    def test_on_refuses_when_original_cannot_be_stored(self):
        text = 'I prefer slow trips. 孩子5岁'
        value = entry('I prefer slow trips', 'I prefer slow trips')
        with switch('on'), mock.patch('cj_api.lio_memory_preferences.supported_preference', return_value=True), \
                mock.patch.object(v3, 'records', return_value=True):
            self.assertFalse(v3.allows(value, text))

    def test_on_never_accepts_what_the_pilot_rule_refuses(self):
        text = '随便聊聊'
        value = entry(text, text)
        self.assertFalse(supported_preference(value, text))
        with switch('on'):
            self.assertFalse(v3.allows(value, text))

    def test_publication_and_outcome_use_the_same_rule(self):
        self.assertIs(host.allows, v3.allows)


class PayloadAndOutcome(unittest.TestCase):
    @staticmethod
    def _payload(text, slots=('travel.pace', 'travel.interests')):
        data = dict(messages=[dict(ref='m', text=text)], slots=sorted(slots), max_entries=3, max_text_bytes=512)
        return N(messages=(('user', json.dumps(data, ensure_ascii=False)),), system='')

    @staticmethod
    def _entry(text, *, subject='self', slot='travel.pace', kind='preference', quote=None, ref='m', extra=None):
        item = dict(subject=subject, slot=slot, kind=kind, text=text, extent='long_term',
                    occurred_at='date unknown', evidence=[dict(ref=ref, quote=text if quote is None else quote)])
        if extra:
            item.update(extra)
        return item

    @staticmethod
    def _output(entries, *, version='MEMORY-EXTRACT@2'):
        return json.dumps(dict(version=version, entries=entries), ensure_ascii=False).encode()

    def test_payload_recheck_cancels_before_model_call_when_on(self):
        for bad_text in ('我裝過心臟支架', '高\u200b血\u200b壓', '孩子5岁', '我的电话是13800138000'):
            transitions = []
            streamed = []
            raw_payload = json.dumps(dict(system='s', messages=[dict(
                role='user', content=json.dumps(dict(messages=[dict(ref='m', text=bad_text)],
                                                     slots=['travel.pace'], max_entries=3, max_text_bytes=512)))]),
                ensure_ascii=False).encode()

            class Candidates:
                collection = N(boundary=N(with_history_context=lambda token, op: op(ctx)))

                def prepare(self, token, **options):
                    return json.dumps(dict(prepared_input_utf8='{}', job_id='j', attempt_id='a', source=dict(
                        conversation_id='c', generation='g', epoch=1, after=0, through=1,
                        source_version=1, withdrawal_epoch=1)))

                def processing_policy(self, *args, **options):
                    return N(with_input=lambda snapshot, fn: raw_payload)

                def transition_original_in_context(self, context, token, job, attempt, target, **coordinates):
                    transitions.append(target)

            ctx = N(with_enabled_source=lambda source, policy, fn: fn(None))
            extraction = host.LioMemoryExtraction(None, Candidates(), lambda: 'token')
            extraction._consented = lambda scope: True
            # Simulate a stale/bypassed pre-prepare read returning clean text.
            worker = N(messages=N(query=lambda mid: N(raw=json.dumps(dict(text='I prefer slow trips')).encode())),
                       _registered_stream=lambda *args: streamed.append(args) or iter(()),
                       provider=None, budget_exit=N(prepare_publication=lambda binding: (lambda: None)))
            binding = N(scope=None, run_id='run', message_id='m')
            with self.subTest(bad_text=bad_text), switch('on'), self.assertLogs('cj_usage.audit', 'INFO') as logs:
                result = extraction.extract_outcome(worker, binding)
            self.assertEqual(result, (None, 'gated'))
            self.assertEqual(transitions, ['cancelled'])
            self.assertEqual(streamed, [])
            self.assertTrue(any('LIO_MEMORY_EXTRACT_GATED' in line for line in logs.output))
            self.assertFalse(any(bad_text in line for line in logs.output))

    def test_outcome_matches_publication_batch_all_and_strict_envelope_when_on(self):
        text = 'I prefer slow-paced trips.'
        good = self._entry('I prefer slow-paced trips')
        bad_quote = self._entry('I prefer fast trips', slot='travel.interests')
        with_private = self._entry('I prefer slow-paced trips', extra={'private': True})
        with_private_false = self._entry('I prefer slow-paced trips', extra={'private': False})
        bad_ref = self._entry('I prefer slow-paced trips', ref='other')
        empty_ev = dict(good, evidence=[])
        p = self._payload(text)
        with switch('on'):
            self.assertEqual(host._outcome(p, self._output([good])), 'candidate')
            self.assertEqual(host._outcome(p, self._output([])), 'none')
            self.assertEqual(host._outcome(p, self._output([good, bad_quote])), 'rejected')
            self.assertEqual(host._outcome(p, self._output([with_private])), 'rejected')
            self.assertEqual(host._outcome(p, self._output([with_private_false])), 'rejected')
            self.assertEqual(host._outcome(p, self._output([bad_ref])), 'rejected')
            self.assertEqual(host._outcome(p, self._output([empty_ev])), 'rejected')
            self.assertEqual(host._outcome(p, self._output([good], version='MEMORY-EXTRACT@99')), 'rejected')
            self.assertEqual(host._outcome(p, self._output([], version='MEMORY-EXTRACT@99')), 'rejected')
            self.assertEqual(host._outcome(self._payload('我裝過心臟支架'), self._output([self._entry('我裝過心臟支架')])),
                             'rejected')
        # Off preserves the existing behavior for mixed batches.
        with switch('off'):
            self.assertEqual(host._outcome(p, self._output([good, bad_quote])), 'candidate')

    def test_outcome_closes_all_v3_parity_divergences(self):
        text = 'I prefer slow-paced trips.'
        good = self._entry('I prefer slow-paced trips')
        good_json = json.dumps(good, ensure_ascii=False)
        priv_json = json.dumps(self._entry('I prefer slow-paced trips', extra={'private': True}), ensure_ascii=False)
        p = self._payload(text)
        with switch('on'):
            # 1. Duplicate JSON keys in output (and payload content) are rejected.
            self.assertEqual(host._outcome(p, f'{{"version":"MEMORY-EXTRACT@2","entries":[{priv_json}],"entries":[]}}'.encode()), 'rejected')
            self.assertEqual(host._outcome(p, f'{{"version":"MEMORY-EXTRACT@2","entries":[],"entries":[{good_json}]}}'.encode()), 'rejected')
            self.assertEqual(host._outcome(p, b'{"version":"MEMORY-EXTRACT@1","version":"MEMORY-EXTRACT@2","entries":[]}'), 'rejected')
            dup_content = '{"messages":[{"ref":"m","text":"我有糖尿病","text":"I prefer slow-paced trips."}],"slots":["travel.pace"],"max_entries":3,"max_text_bytes":512}'
            dup_payload = N(messages=(('user', dup_content),), system='')
            self.assertEqual(host._outcome(dup_payload, self._output([good])), 'rejected')
            # 2. Non-list entries return 'rejected' (not 'none').
            for bad_entries in ({}, 1, None, '[]'):
                self.assertEqual(host._outcome(p, self._output(bad_entries)), 'rejected', repr(bad_entries))
            # 3. Multiple / duplicate evidence refs rejected for single-message Lio.
            dup_ev = dict(good, evidence=[dict(ref='m', quote='I prefer slow-paced trips'),
                                          dict(ref='m', quote='I prefer slow-paced trips')])
            self.assertEqual(host._outcome(p, self._output([dup_ev])), 'rejected')
            # 4. Duplicate canonical (subject, slot, extent) inside a batch rejected.
            self.assertEqual(host._outcome(p, self._output([good, dict(good)])), 'rejected')
            # 5. Invalid extent and non-demo extent='current' rejected.
            self.assertEqual(host._outcome(p, self._output([dict(good, extent='forever')])), 'rejected')
            self.assertEqual(host._outcome(p, self._output([dict(good, extent='current')])), 'rejected')
            # 6. Bounds and types: max_entries, max_text_bytes, occurred_at, 16384B limit, non-bytes output.
            many_data = dict(messages=[dict(ref='m', text='I prefer slow-paced trips.')],
                             slots=['travel.pace'], max_entries=1, max_text_bytes=512)
            many_payload = N(messages=(('user', json.dumps(many_data)),), system='')
            other = self._entry('I prefer slow-paced trips', slot='travel.interests')
            self.assertEqual(host._outcome(many_payload, self._output([good, other])), 'rejected')
            tiny_data = dict(messages=[dict(ref='m', text='I prefer slow-paced trips.')],
                             slots=['travel.pace'], max_entries=3, max_text_bytes=5)
            tiny_payload = N(messages=(('user', json.dumps(tiny_data)),), system='')
            self.assertEqual(host._outcome(tiny_payload, self._output([good])), 'rejected')
            for bad_occ in ('   ', 'date\0unknown', 123):
                self.assertEqual(host._outcome(p, self._output([dict(good, occurred_at=bad_occ)])), 'rejected', repr(bad_occ))
            self.assertEqual(host._outcome(p, self._output([good]) + b' ' * 17000), 'rejected')
            self.assertEqual(host._outcome(p, self._output([good]).decode('utf-8')), 'rejected')
            # 7. Case-sensitive quote-in-text matching.
            lower_quote = self._entry('I prefer slow-paced trips', quote='i prefer slow-paced trips')
            self.assertEqual(host._outcome(p, self._output([lower_quote])), 'rejected')

    def test_payload_withheld_rejects_duplicate_json_keys(self):
        dup_content = '{"messages":[{"text":"我有糖尿病","text":"I prefer quiet hotels"}]}'
        dup_payload = N(messages=(('user', dup_content),), system='')
        with switch('on'):
            self.assertTrue(host._payload_withheld(dup_payload))
        with switch('off'):
            self.assertFalse(host._payload_withheld(dup_payload))


class Enqueue(unittest.TestCase):
    def run_turn(self, value, text=None, error=None):
        prepared = []

        class Stop(Exception):
            pass

        def prepare(token, **options):
            prepared.append(options)
            raise Stop

        def query(message_id):
            if error:
                raise error
            return N(raw=json.dumps(dict(text=text)).encode())

        extraction = host.LioMemoryExtraction(None, N(prepare=prepare), lambda: 'token')
        extraction._consented = lambda scope: True
        worker = N(messages=N(query=query))
        binding = N(scope=None, run_id='run', message_id='m')
        with switch(value):
            try:
                outcome = extraction.extract_outcome(worker, binding)
            except Stop:
                outcome = 'enqueue'
        self.assertEqual(bool(prepared), outcome == 'enqueue')
        return outcome

    def test_off_enqueues_as_before_without_reading_the_turn(self):
        # Ordinary non-sensitive turns (and unreadable originals when V3 is off) still enqueue;
        # always-on NEW-006 privacy filter blocks sensitive/PII turns pre-enqueue even when V3 is off.
        self.assertEqual(self.run_turn('off', 'I prefer quiet hotels'), 'enqueue')
        self.assertEqual(self.run_turn('off', error=ValueError('unreadable')), 'enqueue')
        self.assertEqual(self.run_turn('off', '我有糖尿病，喜欢安静的酒店'), (None, 'gated'))
        self.assertEqual(self.run_turn('off', '我的电话是13800138000，我喜欢坐高铁'), (None, 'gated'))

    def test_on_skips_private_and_identifier_turns(self):
        for text in ('我有糖尿病，喜欢安静的酒店', 'I am muslim and I like trains', '我的电话是13800138000，我喜欢坐高铁'):
            with self.subTest(text=text):
                self.assertFalse(v3.turn_may_be_stored(text))
                self.assertEqual(self.run_turn('on', text), (None, 'gated'))

    def test_on_enqueues_an_ordinary_turn(self):
        text = 'I prefer quiet hotels'
        self.assertFalse(sensitive(text))
        self.assertEqual(self.run_turn('on', text), 'enqueue')

    def test_on_does_not_enqueue_an_original_it_cannot_read(self):
        self.assertEqual(self.run_turn('on', error=ValueError('unreadable')), (None, 'gated'))


if __name__ == '__main__':
    unittest.main()
