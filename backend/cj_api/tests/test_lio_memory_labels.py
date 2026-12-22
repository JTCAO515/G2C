"""Label guard (R-1b #2666): duration, owner, provenance and the road of a candidate. Synthetic sentences only."""
import unittest

from cj_api.lio_memory_labels import (DAY, JOURNEY, LONG_TERM, PARTY, SELF, duration_general, duration_private, judge,
                                      subject_of, trip_class_of)
from cj_api.lio_memory_private import private_categories


def cand(text, quote, kind='preference'):
    return dict(text=text, quote=quote, kind=kind)


class Duration(unittest.TestCase):
    def test_day_cues_only_from_the_half_sentence(self):
        self.assertEqual(duration_general('今晚想吃火锅'), DAY)
        self.assertEqual(duration_general('I want something light tonight'), DAY)
        # "今天" of the whole message belongs to arriving; the half sentence of the fear has no cue
        self.assertEqual(duration_general('孩子怕高'), JOURNEY)
        # a general candidate in the same turn: the quote carries no cue, so the trip, not the day
        self.assertEqual(judge(cand('喜欢慢节奏', '喜欢慢节奏'), '我们今天到的北京，喜欢慢节奏。').duration, JOURNEY)

    def test_this_trip_is_the_journey_not_the_day(self):
        self.assertEqual(duration_general('这次想慢一点'), JOURNEY)
        self.assertEqual(duration_general('for this trip we like a slow pace'), JOURNEY)

    def test_long_term_cues_and_remember_prefix(self):
        for half in ('我一直不吃辣', '以后都订经济型酒店', 'I always take the slow option', 'I never eat spicy food', '记住我喜欢慢节奏',
                     'Remember I prefer a slow pace'):
            self.assertEqual(duration_general(half), LONG_TERM, half)

    def test_experience_and_reminders_are_not_standing_preferences(self):
        for half in ('我从来没吃过烤鸭，想试试', "I've never had Peking duck", 'I have never eaten spicy food', '想一直逛到晚上',
                     '记得提醒我带伞', 'Remember to tell me when it closes'):
            self.assertEqual(duration_general(half), JOURNEY, half)
        self.assertEqual(duration_general('今儿晚上想吃辣'), DAY)

    def test_no_cue_conflict_and_negated_cues_are_the_journey(self):
        for half in ('喜欢慢节奏', '今晚我一直想吃辣', 'tonight I always want noodles', "never mind, something else", 'not always spicy'):
            self.assertEqual(duration_general(half), JOURNEY, half)

    def test_private_duration_is_never_read_from_words(self):
        self.assertEqual(duration_private(), DAY)
        self.assertEqual(duration_private(False), DAY)
        self.assertEqual(duration_private('yes'), DAY)           # only the boolean True of a tapped card counts
        self.assertEqual(duration_private(True), JOURNEY)
        verdict = judge(cand('需要清真餐食', '我们一直吃清真'), '我们一直吃清真。')
        self.assertEqual((verdict.route, verdict.duration, verdict.always_notice), ('confirm_card', DAY, True))
        self.assertEqual(judge(cand('需要清真餐食', '我们吃清真'), '我们吃清真。', confirmed_keep=True).duration, JOURNEY)


class Owner(unittest.TestCase):
    def test_unsure_is_party(self):
        for half in ('', '喜欢慢节奏', '想去长城', '我们喜欢自然', 'We eat halal', '我和老婆都不吃辣', 'my wife and my son hate crowds'):
            self.assertEqual(subject_of(half), PARTY, half)

    def test_self_only_for_one_clear_speaker(self):
        for half in ('我不能吃辣', 'I prefer a slow pace', '就我一个人', 'just me'):
            self.assertEqual(subject_of(half), SELF, half)

    def test_one_relation_is_a_companion(self):
        self.assertEqual(subject_of('小的怕高'), PARTY)           # no relation word: party, the safe value
        self.assertEqual(subject_of('孩子怕高'), 'companion:child')
        self.assertEqual(subject_of('My mother only speaks Cantonese'), 'companion:parent')
        self.assertEqual(subject_of('The little one is scared of heights'), 'companion:child')
        self.assertEqual(subject_of('我老婆不吃辣'), 'companion:spouse')
        self.assertEqual(subject_of('我姑姑对花生过敏'), 'companion:other')
        self.assertEqual(subject_of('My nephew uses a wheelchair'), 'companion:other')
        self.assertEqual(subject_of('my 6yo is scared of heights'), 'companion:child')

    def test_someone_else_in_the_sentence_is_never_self(self):
        for half in ('她不吃猪肉，我吃', 'Tom is allergic to peanuts, I am fine', 'He is vegan, I am not', '我不吃猪肉，老婆也不吃',
                     "I don't eat pork, neither does my wife", '我也喜欢慢节奏'):
            self.assertEqual(subject_of(half), PARTY, half)


class Roads(unittest.TestCase):
    def test_quote_must_be_in_the_turn(self):
        self.assertEqual(judge(cand('慢节奏', 'a relaxed pace'), 'We like long hikes.').route, 'drop')
        self.assertEqual(judge(cand('慢节奏', 'a relaxed pace'), 'We like a relaxed pace.').route, 'record')
        self.assertEqual(judge(cand('', 'x'), 'x').route, 'drop')
        self.assertEqual(judge(None, 'x').route, 'drop')
        self.assertEqual(judge(cand('a', 'a', 'guess'), 'a').route, 'drop')

    def test_identifier_is_refused_not_stored(self):
        verdict = judge(cand('电话号码', '我的手机号码是13812345678'), '我的手机号码是13812345678。')
        self.assertEqual((verdict.route, verdict.reason), ('refuse_identifier', 'identifier'))

    def test_general_stated_is_recorded_with_labels(self):
        verdict = judge(cand('喜欢自然和散步', 'We like nature walks'), 'We like nature walks and a relaxed pace.')
        self.assertEqual((verdict.route, verdict.tier, verdict.provenance, verdict.subject, verdict.duration),
                         ('record', 'general', 'stated', PARTY, JOURNEY))

    def test_private_need_takes_the_confirm_card(self):
        for text, quote, original, trip_class in (
                ('需要清真餐食', 'We eat halal', 'We eat halal. Where should we have dinner?', 'diet'),
                ('花生过敏', '我对花生过敏', '我对花生过敏。', 'diet'),
                ('2 个孩子', 'two kids aged 6 and 9', 'We are two kids aged 6 and 9 and two adults.', 'companion'),
                ('不去高处', 'The little one is scared of heights', 'The little one is scared of heights.', 'mobility'),
                ('需要轮椅通道', 'I use a wheelchair', 'I use a wheelchair.', 'mobility')):
            verdict = judge(cand(text, quote), original)
            self.assertEqual((verdict.route, verdict.tier, verdict.trip_class), ('confirm_card', 'trip_info', trip_class), quote)
            self.assertEqual(verdict.duration, DAY, quote)

    def test_reason_without_a_need_takes_the_reason_card(self):
        for quote in ('我膝盖不好', 'I have a bad knee', 'We are Muslim', '我有糖尿病', '我怀孕了'):
            verdict = judge(cand('需要照顾', quote), quote + '。')
            self.assertEqual((verdict.route, verdict.tier, verdict.trip_class), ('reason_card', 'trip_info', None), quote)

    def test_the_model_flag_alone_makes_a_candidate_private(self):
        verdict = judge(cand('做某事', 'a quiet evening'), 'We would like a quiet evening.', model_private=True)
        self.assertEqual((verdict.route, verdict.tier), ('reason_card', 'trip_info'))

    def test_the_need_is_read_from_the_quote_never_from_the_model_text(self):
        # the model turns a reason into a need: still a reason (the card asks), never a stated need
        for quote, text, original in (('我膝盖不好', '少台阶', '我膝盖不好，不爬楼梯。'),
                                      ('I have a bad knee', 'no stairs', 'I have a bad knee.'),
                                      ('We are Muslim', '需要清真餐食', 'We are Muslim.')):
            verdict = judge(cand(text, quote), original)
            self.assertEqual((verdict.route, verdict.trip_class), ('reason_card', None), quote)
        # private words only in the model text: the traveller said nothing private
        verdict = judge(cand('需要清真餐食', 'we keep it simple'), 'we keep it simple, thanks.')
        self.assertEqual((verdict.route, verdict.reason), ('drop', 'private_not_in_quote'))

    def test_need_words_alone_make_a_candidate_private(self):
        for quote, trip_class in (('我不吃肉', 'diet'), ('no meat for me', 'diet'), ('不爬楼梯', 'mobility'), ('I avoid stairs', 'mobility'),
                                  ('不坐缆车', 'mobility'), ('no cable cars please', 'mobility'), ("I can't eat shellfish", 'diet'),
                                  ('We only eat halaal', 'diet'), ('We are plant-based', 'diet'), ('I am veggie', 'diet'),
                                  ("He doesn't drink alcohol", 'diet')):
            verdict = judge(cand('x', quote), quote + '.')
            self.assertEqual((verdict.route, verdict.tier, verdict.trip_class), ('confirm_card', 'trip_info', trip_class), quote)

    def test_private_guesses_are_dropped_even_on_need_words(self):
        for text, quote in (("doesn't drink alcohol", 'just water for me'), ('avoids stairs', 'I avoid stairs'), ('no meat', 'no meat for me')):
            verdict = judge(cand(text, quote, 'inference'), quote + '.')
            self.assertEqual((verdict.route, verdict.reason), ('drop', 'private_inference'), quote)

    def test_the_model_flag_only_counts_when_it_is_exactly_false(self):
        for flag in (True, 1, 'true', 'yes', None, 'false', 0):
            verdict = judge(cand('x', 'a quiet evening'), 'We would like a quiet evening.', model_private=flag)
            self.assertEqual((verdict.route, verdict.tier), ('reason_card', 'trip_info'), repr(flag))
        self.assertEqual(judge(cand('x', 'a quiet evening'), 'We would like a quiet evening.', model_private=False).route, 'record')

    def test_disguised_spellings_do_not_hide_a_private_word(self):
        for quote, original in (('我们吃清 真', '我们吃清真。'), ('我们吃清\u200b真', '我们吃清真。'), ('We eat ＨＡＬＡＬ', 'We eat halal.'),
                                ('We eat h-a-l-a-l', 'We eat h-a-l-a-l.'),
                                ('心\ufe0f臟\ufe0f支\ufe0f架', '心\ufe0f臟\ufe0f支\ufe0f架'),
                                ('高\u180e血\u180e壓', '高\u180e血\u180e壓'),
                                ('心\u3164臟\u3164支\u3164架', '心\u3164臟\u3164支\u3164架'),
                                ('糖\u034f尿\u034f病', '糖\u034f尿\u034f病'),
                                ('m\ufe0fu\ufe0fs\ufe0fl\ufe0fi\ufe0fm', 'm\ufe0fu\ufe0fs\ufe0fl\ufe0fi\ufe0fm'),
                                ('高-血-壓', '高-血-壓'),
                                ('高·血·壓', '高·血·壓'),
                                ('高.血.壓', '高.血.壓'),
                                ('高•血•壓', '高•血•壓'),
                                ('高‣血‣壓', '高‣血‣壓'),
                                ('高/血/壓', '高/血/壓'),
                                ('高／血／壓', '高／血／壓'),
                                ('高*血*壓', '高*血*壓'),
                                ('高＊血＊壓', '高＊血＊壓'),
                                ('高(血)壓', '高(血)壓'),
                                ('高「血」壓', '高「血」壓'),
                                ('高"血"壓', '高"血"壓'),
                                ("高'血'壓", "高'血'壓"),
                                ('不•吃•豬•肉', '不•吃•豬•肉'),
                                ('不/吃/豬/肉', '不/吃/豬/肉'),
                                ('不(吃)豬(肉)', '不(吃)豬(肉)'),
                                ('我 不 吃 豬 肉', '我 不 吃 豬 肉'),
                                ('I rely on a w-a-l-k-e-r', 'I rely on a w-a-l-k-e-r')):
            verdict = judge(cand('x', quote), original)
            self.assertEqual(verdict.tier, 'trip_info', quote)        # a card of some kind, never a plain record
            self.assertIn(verdict.route, ('confirm_card', 'reason_card'), quote)
        for quote, trip_class in (('我需要電梯', 'mobility'), ('樓梯爬不動', 'mobility'),
                                  ('走太遠會喘', 'mobility'), ('我怕坐玻璃棧道', 'mobility'),
                                  ('我不吃豬肉', 'diet'), ('我喝點白酒', 'diet'),
                                  ('I need a v-e-g-a-n meal', 'diet')):
            verdict = judge(cand('x', quote), quote + '。')
            self.assertEqual((verdict.route, verdict.tier, verdict.trip_class), ('confirm_card', 'trip_info', trip_class), quote)
        self.assertEqual(judge(cand('x', 'I have a s t h m a'), 'I have a s t h m a.').tier, 'trip_info')

    def test_a_relayed_companion_need_still_gets_its_card(self):
        for quote, route in (('我老公说他对花生过敏', 'confirm_card'), ('老婆说她不吃猪肉', 'confirm_card'), ('女朋友说她怕高', 'confirm_card'),
                             ('My son told me he is allergic to nuts', 'confirm_card'), ('My doctor told me to avoid stairs', 'confirm_card'),
                             ('没事说说而已，我们吃清真'.split('，')[1], 'confirm_card')):
            self.assertEqual(judge(cand('x', quote), quote + '。').route, route, quote)
        for quote in ('我们喜欢有导游讲解', '老人说想慢一点'):
            self.assertEqual(judge(cand('x', quote), quote + '。').route, 'record', quote)

    def test_a_limit_is_found_in_any_word_order(self):
        for quote in ('楼梯爬不动', '台阶太多受不了', '缆车我不敢坐', '爬山就算了', '走路不能太多', 'stairs are hard for me', 'Stairs are a problem for my mom',
                      'walking is tough for me', 'I need an elevator', '我们需要电梯', '不吃花生', '我不能吃花生', '花生不能吃', "I don't eat nuts",
                      'No peanuts please', 'nut-free please', 'peanuts make me sick', '不吃虾', "I can't have dairy", 'no dairy for me'):
            self.assertEqual(judge(cand('x', quote), quote + '.').tier, 'trip_info', quote)
        self.assertEqual(judge(cand('x', '朋友说我该试试素食'), '朋友说我该试试素食。').subject, PARTY)

    def test_difficulty_and_reaction_words(self):
        for quote in ('爬楼梯很吃力', '我妈上楼梯费劲', '爬楼梯太累', '楼梯对我妈来说是个麻烦', '缆车太吓人', 'I struggle with stairs',
                      'Stairs are a nightmare for me', 'Long walks wear me out', 'We need a lift', 'peanuts give me hives', '花生会让我起疹子',
                      '我吃虾会起疹子', 'I react badly to nuts', 'eggs make me ill', 'I steer clear of dairy'):
            self.assertEqual(judge(cand('x', quote), quote + '.').tier, 'trip_info', quote)

    def test_ordinary_talk_does_not_raise_a_card(self):
        for quote in ('I love heights', 'We love seafood', "I'm nuts about hiking", '我们想去爬山', '我喜欢坐缆车', 'We like walking a lot',
                      'Our hotel has stairs to the roof', 'We could stop or keep going', 'just water for me',
                      '我想去故宮/頤和園', '北京•上海•杭州三日遊', '我想吃川菜/粵菜', '我想住安靜的(精品)酒店',
                      '我想去「故宮」和「長城」'):
            self.assertEqual(judge(cand('x', quote), quote + '.').tier, 'general', quote)

    def test_spelled_out_words_and_other_people(self):
        for quote in ('We are M-u-s-l-i-m', "I'm p r e g n a n t"):
            self.assertEqual(judge(cand('x', quote), quote + '.').tier, 'trip_info', quote)
        for half in ('张伟对花生过敏，我没事', "Anna's vegan, I'm not", '我的同伴不吃猪肉', 'My boss is allergic to nuts'):
            self.assertNotEqual(subject_of(half), SELF, half)
        for half in ('我30岁，不吃猪肉', "I'm a 35-year-old vegan"):
            self.assertNotEqual(subject_of(half), 'companion:child', half)

    def test_hearsay_is_never_stated(self):
        for quote in ('朋友说我该试试火锅', 'My friend said I should try hotpot', '听说这家好吃'):
            verdict = judge(cand('试试火锅', quote), quote + '。')
            self.assertEqual((verdict.route, verdict.provenance), ('ask_inference', 'unconfirmed_inference'), quote)

    def test_places_are_not_private(self):
        verdict = judge(cand('喜欢看清真寺建筑', '我喜欢看清真寺建筑'), '我喜欢看清真寺建筑。')
        self.assertEqual((verdict.route, verdict.tier), ('record', 'general'))

    def test_inference(self):
        verdict = judge(cand('看重价格', 'a cheap place', 'inference'), 'Is there a cheap place?')
        self.assertEqual((verdict.route, verdict.provenance), ('ask_inference', 'unconfirmed_inference'))
        verdict = judge(cand('不吃猪肉', 'no pork', 'inference'), 'No pork in the soup please.')
        self.assertEqual((verdict.route, verdict.reason), ('drop', 'private_inference'))

    def test_private_text_never_travels_in_the_verdict(self):
        verdict = judge(cand('需要清真餐食', 'We eat halal'), 'We eat halal.')
        self.assertNotIn('halal', repr(verdict).lower())
        self.assertNotIn('清真', repr(verdict))
        self.assertNotIn('religion', repr(verdict))

    def test_trip_class_helper_agrees_with_the_word_lists(self):
        self.assertEqual(trip_class_of('不喝酒', private_categories('不喝酒')), ('diet', True))
        self.assertEqual(trip_class_of('I am Muslim', private_categories('I am Muslim')), (None, False))


if __name__ == '__main__':
    unittest.main()
