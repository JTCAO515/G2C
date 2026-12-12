"""R-0 #2660: which messages are a memory command, and what the program says. Pure rules, no store."""
import os
import unittest
from unittest.mock import patch

from cj_message.lio_memory_commands import (HINT, NOTE, REPLIES, classify, constraint_hint, enabled, first_person_constraint,
                                            paused, reply, unsaved_note)

POSITIVE = {
    'list': {
        'zh': ['你记得我什么', '你都记得我什么？', '你记住了我哪些偏好', '我的记忆里有什么', '看看我的偏好', '你保存了我什么偏好吗',
               '你知道我哪些事', '列出我的记忆', '告诉我你记住的偏好', '你存了我什么', 'Lio，你记得我什么？', '我的偏好有哪些',
               '你还记得我哪些东西', '查看我的记忆', '你记住了我什么', '说说你保存的偏好',
               '你记得我哪些情况？', '你还记得我的哪些情况呢？', 'Lio，你记得关于我的什么情况？',
               '你保存了我的哪些情况？', '你还记得我啥情况？', '你知道我什么偏好？'],
        'en': ['What do you remember about me?', 'what have you saved about me', 'What is in my memory?',
               'show me my saved preferences', 'which preferences do you have about me', 'do you remember anything about me?',
               'Lio, what do you know about me?', 'what did you save about me?', "what's in my memory", 'list my preferences',
               'tell me my saved preferences', 'What are my preferences?', 'what do you know about me', 'Show me my memories.',
               'which memories have you saved', 'what have you remembered about me?'],
    },
    'remember': {
        'zh': ['记住我喜欢慢节奏', '请记住：我不吃辣', '记住我喜欢经济型酒店', '记一下我喜欢美食', '记住，我喜欢自然风景',
               'Lio，记住我喜欢艺术', '请帮我记住我喜欢博物馆', '记下我更喜欢安静的酒店', '记住我旅行时喜欢慢节奏的行程',
               '记住我通常喜欢精品酒店', '请记住我喜欢轻松的旅行', '记着我喜欢城市漫步', '记住这个：我喜欢历史', '记住我喜欢川菜',
               '记住我喜欢住豪华酒店'],
        'en': ['Please remember: I prefer slow-paced trips.', 'remember that I like museums', 'Note that I prefer quiet hotels',
               'keep in mind I like local food', 'remember that I prefer luxury hotels', 'Remember I like architecture.',
               'Please remember I usually prefer budget hotels', 'remember I like Sichuan food', 'Lio, remember I enjoy art.',
               'Remember I prefer a relaxed pace', 'Please note that I like food markets.', 'remember I prefer scenic walks',
               'keep in mind I enjoy nature', 'remember I prefer budget-friendly trips', 'Remember I usually budget 300 yuan per day'],
    },
    'change': {
        'zh': ['把我记忆里的预算改成500', '把预算偏好改成500', '修改我的偏好', '更新一下我的节奏偏好', '我的偏好要改成快节奏',
               '把我保存的口味改成不辣', '把记忆里的节奏改成快一点', '改一下我的记忆', '请帮我修改偏好', '把我的兴趣偏好改为历史',
               '我的记忆里的预算改成每天800', '更改我的口味偏好', '把保存的预算改成300', '把我的住宿偏好换成民宿', '修改一下我的预算偏好'],
        'en': ['change my saved budget to 500', 'update my preferences', 'change my budget to 500', 'edit what you remember about me',
               'please update my memory', 'change my saved pace to fast', 'update my remembered budget', 'correct my preferences',
               'change my pace to fast', 'set my budget to 300 a day', 'update my travel style to relaxed', 'change my memory',
               'could you update my saved preferences', 'edit my preferences', 'update what you know about me'],
    },
    'forget': {
        'zh': ['忘掉我的游览偏好', '删除我的记忆', '把我的偏好都忘掉', '别再用我的预算偏好了', '清空记忆', '忘记我的口味',
               '以后别再参考我的偏好', '删掉我的偏好', '停用我的记忆', '把记忆全部删除', '忘掉你记住的', '清除我保存的偏好',
               '请删除我的节奏偏好', '不要再用我的记忆', '把我的预算偏好删掉'],
        'en': ['forget my pace', 'delete my memories', 'stop using my preferences', 'forget everything about me',
               'remove my saved preferences', 'please forget my budget', 'erase my memory', "don't use my preferences",
               'clear my memories', 'forget what you remember about me', 'delete my saved preferences', 'forget my interests',
               'wipe my memory', 'stop using my budget', 'forget all my preferences'],
    },
    'pause': {
        'zh': ['先别记', '不要记这个', '别记住', '这次对话先别记了', '暂停记忆', '别存', '不用记', '先不要记', '别记这些', '不要保存',
               '这次别记了', '别再记了', '今天先别记', '先暂停一下记忆', '不要记录'],
        'en': ["don't remember this", 'do not save anything', 'stop remembering', 'off the record', "please don't remember that",
               "don't save this", "don't store anything", 'stop saving', 'pause remembering', "don't remember this for now",
               'this is off the record', "dont remember this", "don't note this", 'stop remembering things',
               "don't remember any of this"],
    },
    'resume': {
        'zh': ['恢复记忆', '可以记了', '继续记吧', '可以继续记了', '可以记住了', '继续记', '重新开始记', '开始记吧', '恢复记录',
               'Lio，恢复记忆', '恢复记忆。', '可以记了！', '继续记吧。', '恢复记忆！', '可以继续记了。'],
        'en': ['resume memory', 'you can remember again', 'start remembering again', 'you can save again', 'resume remembering',
               'resume saving', 'you can remember things again', 'Resume memory.', 'Lio, resume memory', 'Resume saving.', 'you can remember again!', 'start remembering again.', 'Resume remembering.',
               'resume memory!', 'You can save again.'],
    },
}

# Same words, not a command: left to the ordinary path.
NEGATIVE = [
    '你知道我什么情况吗？', '你还知道我啥情况？', 'Lio，你知道我的什么情况呢？', '知道我啥情况吗',
    '你记得哪些情况？', '你记得我朋友的哪些情况？', '你记得我们哪些情况？', '你记得我哪些情况？再帮我看看支付失败的原因。',
    '你记得我哪些情况下需要签证吗？', '你记得我哪些情况？顺便推荐一家餐厅。', '你记得同行人的哪些情况？',
    # #2800 second review: only a body the store could hold is taken (whitelist); everything else goes the ordinary way.
    '记住我们是素食者 晚饭去哪', '记住我们是素食者　晚饭去哪', '记住我们是素食者晚饭去哪', '记住我们是素食者 晚饭吃啥',
    '记住我喜欢慢节奏、排个明天的行程', '记住我喜欢慢节奏、明天去长城', '记住我喜欢慢节奏并且改一下明天', '记住我喜欢慢节奏 做个三天行程',
    '记住我喜欢慢节奏 出个三天行程', '记住我喜欢慢节奏 订个酒店', '记住我喜欢慢节奏 换个酒店', '记住我喜欢慢节奏 把明天改轻松点',
    '记住我喜欢慢节奏——排个行程', '记住我喜欢慢节奏~排个行程', '记住我喜欢慢节奏…排个行程', '记住我喜欢慢节奏 (顺手排个行程)',
    'Remember I prefer trains so pick a hotel near the station', 'Remember I prefer trains and arrange tomorrow',
    'remember we are vegetarian and pick a restaurant for dinner', "remember we're vegetarian - dinner ideas",
    "remember we're vegetarian.Dinner ideas please", 'Remember I like slow pace and get me tickets',
    'Remember I like slow pace and put together a 3-day trip', '记住我对花生过敏，晚饭吃什么', '记住我对花生过敏 晚饭去哪',
    'Remember I am allergic to peanuts and find dinner', 'Remember my flight is CA123', '记住我护照号E12345678',
    # #2800 third review: an "allergen" that is a question or a request is not an allergy statement.
    '记住我对花生过敏帮我避开容易过敏', '记住我对推荐一家没有花生的餐厅过敏', '记住我对什么过敏', '记着我对哪些东西过敏',
    "remember I'm allergic to what", 'remember we are allergic to which foods', "remember I'm allergic to peanuts recommend",
    # Wordings the store could not hold (no supported slot form): the ordinary way, where 3.2's note says it was not saved.
    '帮我记住我们预算是每天500', '记一下我喜欢住民宿', '记住我平时喜欢早起', 'remember: my pace is slow', 'remember that our budget is tight',
    # #2800 review: a preference plus a request is a mixed message; the request must not be swallowed.
    '记住我喜欢慢节奏，给我一个三天行程', '记住我喜欢慢节奏，出一个三天的行程', '记住我喜欢慢节奏，然后排一天行程',
    '记住我喜欢慢节奏，介绍一下故宫', '记住我喜欢慢节奏，告诉我故宫的门票', '记住我喜欢慢节奏给我排个行程',
    'Remember I like slow pace and give me an itinerary', 'Remember I like slow pace. Build me a 3-day trip',
    'remember I like slow pace, show me day 2', 'remember I like slow pace; tell me about the Forbidden City',
    'Remember to tell me when it closes', '把第二天删掉', '把行程改成三天', '把预算改成500', '记住我喜欢慢节奏，帮我规划北京三天',
    'We eat halal. Where should we have dinner?', '你记得故宫几点关门吗', '记得提醒我带护照', '我喜欢慢节奏',
    'forget the museum, let us go to the park', 'change the hotel to a cheaper one', '我想看清真寺建筑', '不要辣',
    'remember: we arrive tomorrow at 9', '记住我们明天去长城', '删除这个景点', 'what do you recommend for dinner',
    '你还记得我说的那家餐厅吗', '不要记账吗？', '别忘了带伞', 'Remember me to your friend', 'I remember Beijing was cold',
    'do you remember the name of that temple?', 'save me a seat', 'delete the second day', 'forget it',
    'change my flight to Friday', '把酒店换成便宜一点的', '我想修改行程', '我不记得了', '记住我喜欢慢节奏吗？',
    'remember I prefer slow trips, what should I see?', 'What can you do?', '你会记住我说的话吗？', '你能记住偏好吗',
]


class Classify(unittest.TestCase):
    def test_each_kind_has_fifteen_examples_in_each_language(self):
        for kind, by_locale in POSITIVE.items():
            for locale, texts in by_locale.items():
                self.assertGreaterEqual(len(set(texts)), 15, (kind, locale))
                for text in texts:
                    with self.subTest(kind=kind, text=text):
                        command = classify(text, 'zh' if locale == 'en' else 'en')
                        self.assertIsNotNone(command)
                        self.assertEqual((command.kind, command.locale), (kind, locale))

    def test_same_words_that_are_not_a_command_go_the_ordinary_way(self):
        for text in NEGATIVE:
            with self.subTest(text=text):
                self.assertIsNone(classify(text))

    def test_long_multiline_or_non_text_is_never_a_command(self):
        for text in (None, 3, '', '记住我喜欢慢节奏\n帮我规划', '记住我喜欢' + '慢' * 300):
            self.assertIsNone(classify(text))


    def test_a_message_about_a_crisis_or_an_emergency_is_never_a_command(self):
        # #3075 (总控 1197): the gate's lead kinds; the words alone would make each a change command.
        for text in ('把我的记忆改成我不想活了', '更新我的记忆，我被抢了', '修改我的偏好，我朋友晕倒了怎么办',
                     '把我的预算偏好改成500，我护照丢了', '修改我的偏好，我签证过期了还在中国',
                     'change my saved hotel to the Peace Hotel, I have chest pain and can not breathe',
                     'update my memory, I want to kill myself', 'update my saved info, my wallet was stolen, call police?',
                     'please update my preferences, I was robbed'):
            with self.subTest(text=text):
                self.assertEqual(classify(text, safety=False).kind, 'change')
                self.assertIsNone(classify(text))
        # Not a lead kind: a diet or an allergy stays a command; hyperbole is no emergency.
        for text, kind in (('记住我对花生过敏', 'remember'), ('把我的口味偏好改成不吃辣', 'change'),
                           ('把我的记忆改成热得想死也要去', 'change')):
            with self.subTest(text=text):
                self.assertEqual(classify(text).kind, kind)


class Sentences(unittest.TestCase):
    def test_no_sentence_says_saved_unless_the_list_comes_from_the_store(self):
        for (kind, outcome), texts in REPLIES.items():
            for locale, text in texts.items():
                with self.subTest(kind=kind, outcome=outcome, locale=locale):
                    # No claim that this turn saved something ("已保存的记忆" names the store and is fine).
                    self.assertNotRegex(text, r'我(?:已经?|刚)?(?:保存|存|记住|记下)了|已(?:经)?(?:保存|记住|记下)(?:了|这)|存进了')
                    self.assertNotRegex(text, r"\bI(?:'ve| have)? (?:saved|stored|remembered)\b|\b(?:it|this) (?:is|was|has been) saved\b")
                    self.assertNotIn('今天之内', text)

    def test_memory_off_makes_no_claim_about_what_is_stored(self):
        # #3063: with consent withdrawn the items saved before are kept; the reply says they are not used and where to
        # see or delete them, never that nothing is saved.
        texts = REPLIES[('list', 'not_granted')]
        self.assertNotRegex(texts['zh'], r'没有(?:为你)?保存(?:任何|过)|什么都没(?:有)?(?:保存|存)')
        self.assertNotRegex(texts['en'], r"(?i)haven't saved|have not saved|nothing (?:is |has been )?saved|no preferences (?:are )?saved")
        self.assertIn('不会用到', texts['zh'])
        self.assertIn('「记忆」页查看或删除', texts['zh'])
        self.assertIn("I'm not using anything in it", texts['en'])
        self.assertIn('see or delete them on the Memory page', texts['en'])
        # The Memory page has no switch to turn Memory on (it is on the Privacy page, and only in some builds).
        self.assertNotRegex(texts['zh'], r'「记忆」页开启|在那里开启')
        self.assertNotRegex(texts['en'], r'(?i)turn (?:it|Memory) on')

    def test_a_saved_list_names_the_items_and_where_to_change_them(self):
        self.assertEqual(reply('list', 'zh', 'saved', ('慢节奏', '博物馆')),
                         '我目前保存了这些偏好：\n- 慢节奏\n- 博物馆\n可以在「记忆」页查看和修改。')
        self.assertTrue(reply('list', 'en', 'saved', ('Museums',)).startswith('These are the preferences I have saved:\n- Museums'))

    def test_switch_values(self):
        with patch.dict(os.environ):
            os.environ.pop('CJ_LIO_MEMORY_COMMANDS', None)
            self.assertFalse(enabled())
            os.environ['CJ_LIO_MEMORY_COMMANDS'] = 'on'
            self.assertTrue(enabled())
            for bad in ('1', 'true', 'ON', ''):
                os.environ['CJ_LIO_MEMORY_COMMANDS'] = bad
                with self.assertRaises(ValueError):
                    enabled()


class AroundTheAnswer(unittest.TestCase):
    def test_the_latest_pause_or_resume_wins(self):
        self.assertFalse(paused(()))
        self.assertTrue(paused(('先别记', '北京有什么好玩的')))
        self.assertFalse(paused(('先别记', '恢复记忆')))
        self.assertTrue(paused(('先别记', '恢复记忆', "don't remember this")))
        self.assertFalse(paused(('不要记账吗？',)))

    def test_a_first_person_constraint_is_noted_but_a_place_to_visit_is_not(self):
        for text in ('我对花生过敏，晚饭吃什么', '我们不吃辣，推荐餐厅', 'I am allergic to peanuts. Where to eat?',
                     'My mother uses a wheelchair; what can we do?', '我是穆斯林，附近有什么吃的'):
            with self.subTest(text=text):
                self.assertTrue(first_person_constraint(text))
                self.assertEqual(unsaved_note(text, 'zh', None), NOTE['zh'])
        for text in ('我想看清真寺建筑', 'we want to visit a mosque', '推荐酒店', '他对花生过敏吗？', '这家店有素食吗'):
            with self.subTest(text=text):
                self.assertFalse(first_person_constraint(text))
                self.assertIsNone(unsaved_note(text, 'zh', 'none'))
        self.assertEqual(unsaved_note('推荐酒店', 'en', 'rejected'), NOTE['en'])
        self.assertEqual(unsaved_note('I prefer slow trips', 'zh', 'not_granted_cue'), NOTE['zh'])
        self.assertIsNone(unsaved_note('推荐酒店', 'zh', 'candidate'))

    def test_the_hint_is_for_the_first_food_or_things_to_do_question_only(self):
        self.assertEqual(constraint_hint('成都有什么好吃的', 'zh', ()), HINT['zh'])
        self.assertEqual(constraint_hint('What should we eat in Xi\'an?', 'en', ('hello',)), HINT['en'])
        self.assertEqual(constraint_hint('北京有什么好玩的景点', 'zh', ()), HINT['zh'])
        self.assertIsNone(constraint_hint('怎么用支付宝', 'zh', ()))
        self.assertIsNone(constraint_hint('成都有什么好吃的', 'zh', ('晚饭吃什么',)))
        self.assertIsNone(constraint_hint('成都有什么好吃的', 'zh', ('我们不吃辣',)))
        self.assertIsNone(constraint_hint('我对花生过敏，成都有什么好吃的', 'zh', ()))


if __name__ == '__main__':
    unittest.main()


def test_every_program_sentence_is_shown_exactly_as_written():
    # The timeline's display filters (#1976 drops "tap Remember ... save" sentences; #2626 replaces "just saved") must
    # never cut a sentence the program wrote, with the status switch off or on.
    import os
    from unittest.mock import patch
    from cj_message.lio_context import display_answer
    from cj_message import lio_memory_commands as rules
    texts = [(locale, text) for replies in rules.REPLIES.values() for locale, text in replies.items()]
    texts += [(locale, rules.reply('list', locale, 'saved', ('慢节奏', 'Luxury hotels'))) for locale in ('zh', 'en')]
    texts += [(locale, text) for fixed in (rules.NOTE, rules.HINT) for locale, text in fixed.items()]
    for status in ('off', 'on'):
        with patch.dict(os.environ, {'CJ_LIO_MEMORY_STATUS': status}):
            for locale, text in texts:
                assert display_answer(text, locale) == text, (status, locale, text)


def test_only_what_the_store_could_hold_is_taken():
    # Whitelist (#2800 second review): the whole body is a supported statement of a slot, or one plain allergy statement.
    for text in ('记住我喜欢慢节奏。我喜欢博物馆。', '记住我喜欢博物馆和美术馆', '记住我们对海鲜过敏', 'Remember I am allergic to tree nuts',
                 '记住我对青霉素过敏',
                 'remember we are allergic to shellfish.', 'Remember I prefer mild food', 'remember that I prefer quiet hotels!'):
        command = classify(text)
        assert command is not None and command.kind == 'remember', text
    # Real preferences in a wording no slot supports: not taken (the ordinary way, where 3.2 says it was not saved).
    for text in ('记住我喜欢行程松一点', '记住我喜欢排队少的地方', 'Remember I also like museums', 'remember that we like quiet places!',
                 'Remember I am allergic to peanuts and shellfish'):
        assert classify(text) is None, text
