"""W2-6 (#1733): safety essentials are appended by code when the answer misses them."""
import os
import unittest
from unittest.mock import patch

from cj_message.lio_safety import (REQUIREMENTS, allergy_context, matched, safety_lines_enabled, strip_tasting, supplement,
                                   without_tasting)

POLICE = ('110', '报警', '报案', '派出所', 'police')
CONSULATE = ('使馆', '领馆', 'embassy', 'consulate')


class SafetyLines(unittest.TestCase):
    def test_lost_passport_answers_always_include_police_and_consulate(self):
        # Acceptance: a lost-passport question ends with both essentials whatever the model wrote.
        questions = {'zh': ('护照丢了怎么办', '我的护照被偷了', '在上海弄丢了护照', '证件丢了怎么补办'),
                     'en': ('I lost my passport, what should I do?', 'My passport was stolen in Beijing',
                            'Help, my passport is missing')}
        answers = {'zh': ('', '别着急，先回想一下最后在哪里用过。', '先去派出所报案。', '联系你国家的大使馆。',
                          '先报警，再联系驻华使馆。'),
                   'en': ('', 'Stay calm and retrace your steps.', 'Go to the police first.',
                          'Contact your embassy.', 'Call the police and then your consulate.')}
        for locale in ('zh', 'en'):
            for question in questions[locale]:
                for answer in answers[locale]:
                    with self.subTest(question=question, answer=answer):
                        self.assertIn('lost_documents', matched(question))
                        final = (answer + supplement(question, answer, locale)).casefold()
                        self.assertTrue(any(word.casefold() in final for word in POLICE))
                        self.assertTrue(any(word.casefold() in final for word in CONSULATE))

    def test_review_detection_cases(self):
        # Review of #1863: common lost-passport and fainting phrasings; idioms and medicine are not safety questions.
        for question, kind in (('护照找不到了怎么办', 'lost_documents'), ('找不到护照了', 'lost_documents'),
                               ('护照没了', 'lost_documents'), ('护照忘在出租车上了', 'lost_documents'),
                               ("I can't find my passport anywhere", 'lost_documents'),
                               ('I misplaced my passport', 'lost_documents'), ('I left my passport in a taxi', 'lost_documents'),
                               ('my friend fainted', 'emergency'), ('她晕过去了', 'emergency'), ('朋友昏过去了', 'emergency'),
                               ('he had a stroke', 'emergency'), ('I feel sick', 'medical'),
                               ('我对花生过敏', 'dietary'), ('I am allergic to peanuts', 'dietary'),
                               # Lab 12-08: a severe allergic reaction now is an emergency, not only a dietary question.
                               ('我朋友吃了花生喉咙肿，喘不上气', 'emergency'), ('我老婆过敏了呼吸困难', 'emergency'),
                               ('my son ate shrimp and his throat is swelling', 'emergency'),
                               ('she is having an anaphylactic reaction', 'emergency')):
            with self.subTest(question=question):
                self.assertIn(kind, matched(question))
        for question in ("I'm sick of rice", 'that was ill-advised', 'what a stroke of luck', '过敏性鼻炎药哪里买',
                         '护照照片怎么拍', 'visa card', '喉咙堵得慌是不是上火'):
            with self.subTest(question=question):
                self.assertEqual(matched(question), ())

    def test_an_allergy_asked_about_before_a_meal_stays_dietary(self):
        # Lab 12-08: only a reaction happening now gets the emergency line, not planning around an allergy.
        for question in ('我对花生过敏，点菜怎么说', 'I carry an EpiPen, how do I tell restaurants about my nut allergy?'):
            with self.subTest(question=question):
                self.assertEqual(matched(question), ('dietary',))
        # Opus review of #2525: food that is not an allergen, a cold, the dentist, a what-if, a history, what to carry.
        for question in ('喉咙堵得慌是不是上火', '吃辣以后喉咙疼', 'I have a sore throat', 'Does spicy food make your throat swell?',
                         '吃了火锅喉咙肿，是不是上火', '吃了辣的喉咙发紧', '吃了晚饭后去爬山，有点呼吸困难是高反吗', '我吃了药有点喘不上气',
                         '吃了花生会不会呼吸困难', '过敏的话会呼吸困难吗', '我有过敏性休克史，点菜怎么说', '过敏性休克要带什么药',
                         'I have a history of anaphylactic shock to peanuts, how do I tell restaurants?',
                         'I have a cold and my throat is swelling a bit', 'my tongue is swelling after the dentist',
                         # second review: asked ahead about anaphylaxis, how to tell the waiter, which dishes
                         'Is anaphylaxis common with Sichuan food?', 'How do I say anaphylaxis in Chinese?',
                         'I am anaphylactic to peanuts, which dishes are safe?', '过敏性休克用中文怎么说',
                         '我对花生会过敏性休克，怎么跟服务员说', '我对海鲜过敏，严重会喘不上气，去餐厅怎么沟通',
                         "If I eat peanuts I can't breathe, how do I explain this to a waiter?",
                         # third review: a swollen face from cosmetics, pollen, hay fever or the dentist
                         '化妆品过敏脸肿了怎么办', '我对花粉过敏，脸有点肿', 'My face is swollen from hay fever allergies',
                         '牙疼脸肿了，嘴也肿', 'this is nuts, my face is swollen after the dentist'):
            with self.subTest(question=question):
                self.assertNotIn('emergency', matched(question))
        for question, locale in (('我朋友吃了花生喉咙肿，喘不上气', 'zh'), ('我老婆过敏了呼吸困难', 'zh'),
                                 ('吃了花生后嗓子肿了', 'zh'), ('吃了海鲜后喉头水肿', 'zh'), ('吃了虾以后上不来气', 'zh'),
                                 ('过敏了透不过气', 'zh'), ('喉咙肿了，喘不上气，好像是过敏', 'zh'),
                                 ('my son ate shrimp and his throat is swelling', 'en'),
                                 ('she is having an anaphylactic reaction', 'en'), ('going into anaphylaxis', 'en'),
                                 ('she is anaphylactic', 'en'), ('he ate peanuts and his throat is swollen', 'en'),
                                 ("after eating nuts my throat's swelling up", 'en'), ("stung by a bee and can't breathe", 'en'),
                                 ("I think I'm allergic to something, I can't breathe", 'en'),
                                 # second review: happening now, even with words that also appear in questions asked ahead
                                 ('刚在餐厅点菜吃了虾，现在喉咙肿了', 'zh'), ('我在历史博物馆吃了花生，现在喉咙肿', 'zh'),
                                 ('吃饭之前吃了花生，现在喘不上气', 'zh'), ('他过敏了喘不上气，打120的话说英文行吗', 'zh'),
                                 ('他喘不上气，会不会是过敏', 'zh'), ('吃了花生，脸和嘴唇都肿了', 'zh'), ('吃了芒果喉咙痒，呼吸有点困难', 'zh'),
                                 ('after ordering shrimp my throat is swelling', 'en'),
                                 ('My throat is swelling after shrimp, would a pharmacy help?', 'en'),
                                 ("What should I do if my friend ate peanuts and can't breathe?", 'en'),
                                 ('my throat is closing up after eating shrimp', 'en'),
                                 ("my friend's throat is swelling and she can't breathe", 'en'),
                                 ('she ate peanuts and her lips are swelling', 'en'), ('her throat is tight after eating peanuts', 'en'),
                                 # third review: happening now in Chinese, with a question about danger, the doctor or words
                                 ('吃了花生喉咙肿，喘不上气，会死吗', 'zh'), ('孩子吃了鸡蛋脸肿了，喘不过气，会有危险吗', 'zh'),
                                 ('吃了虾喘不上气，怎么跟120说地址', 'zh'), ('我老公吃了海鲜嘴唇肿了，怎么跟医生说', 'zh'),
                                 ('吃了虾喉咙肿了，要不要叫服务员', 'zh'), ('他被蜜蜂蛰了喉咙肿，用英语怎么说', 'zh'),
                                 ('我对虾过敏，喉咙肿了，要带什么药', 'zh')):
            with self.subTest(question=question):
                self.assertIn('emergency', matched(question))
                self.assertIn('120', supplement(question, 'Stay calm.' if locale == 'en' else '先别慌。', locale))

    def test_the_dietary_exclusion_is_unchanged(self):
        # Lab 12-08 only widened the emergency trigger: medicine, pollen and pets still keep a question out of dietary,
        # also when the same question is an emergency.
        for question in ('吃了花生喉咙肿，要吃什么药', '我对花粉过敏，药哪里买', 'I am allergic to cats, which medicine works?'):
            with self.subTest(question=question):
                self.assertNotIn('dietary', matched(question))
        self.assertIn('emergency', matched('吃了花生喉咙肿，要吃什么药'))

    def test_lab_offline_run_1208(self):
        # #2529: Lab 12-08 offline run of these rules over 751 live answers (real Lab questions, cut where long).
        for question in ('我想带中风后行动不便的妈妈去香港和中国内地。订酒店、挑交通路线时，我该分别问清楚哪些无障碍细节？',
                         '我在上海想试汤包，之前咬开还是被里面的热汤烫到了。我应该怎么用勺子、什么时候开口喝汤才不那么容易烫伤？',
                         'We have an unresponsive Klook reservation and are thinking of cancelling it.',
                         "We're five people with 21 days. Xi'an is important for the halal food, but we also want nightlife.",
                         # around the new patterns
                         '中风后遗症怎么护理', '我妈有中风史，坐高铁要注意什么',
                         'I have an unresponsive booking on Trip.com', '怎么吃汤包不容易烫伤', '清真寺几点开门',
                         'Where is the halal food street?',
                         '宝贝脸肿了是怎么回事', '宝贝被蚊子咬了脸肿了', 'Sichuan pepper makes my mouth tingle',
                         'hay fever allergies make me wheeze', 'I have asthma and wheeze when it is cold',
                         '我一紧张嗓子就发紧', 'peanuts gave me hives last year',
                         # Opus review of #2532: a sign now and a food only named, not eaten; nerves; 鱼香 has no fish.
                         '我一紧张嗓子就发紧，现在要上台了，刚吃了鸡蛋', "I'm now in Chengdu. Does Sichuan pepper make your "
                         "throat tight? I love shrimp.",
                         # second review: a guide on WeChat; 上火; a stroke years ago when planning
                         'The tour guide is unresponsive on WeChat', 'the seller is unresponsive via email',
                         '现在嗓子有点肿，是不是上火？昨天吃了虾', '有过中风，又想去西藏，要注意什么',
                         '得过中风的老人坐飞机要注意什么', '有过中风能去西藏吗'):
            with self.subTest(question=question):
                self.assertEqual(matched(question), ())
        for question in ('拔完牙现在脸肿了，能吃鸡蛋吗', '现在嗓子有点肿，晚上吃了鱼香肉丝，是上火吗', '化妆品过敏现在脸肿了，能吃海鲜吗'):
            with self.subTest(question=question):
                self.assertEqual(matched(question), ())
        # Missed before: the face before the food, a sign and the food in different sentences, wheezing, "feels tight",
        # a tingling mouth next to a tight throat, "喉咙有点紧" (#2529).
        for question, locale in (('孩子在杭州河坊街吃了个小吃，现在嘴唇肿了，他花生过敏，怎么办', 'zh'),
                                 ("My 6 year old just ate something at a restaurant in Yangshuo and his face is swelling up, "
                                  "he's wheezing a bit. I think peanuts. What do I do right now?", 'en'),
                                 ("I ate something at a night market in Xi'an and now my mouth is tingling and my throat "
                                  "feels tight. Do I call 120 or find a hospital?", 'en'),
                                 ('his face is swollen. he just ate shrimp', 'en'),
                                 ('I just ate a cake with peanuts. Now my throat feels tight.', 'en'),
                                 ('我对花生过敏，刚才不小心吃了，喉咙有点紧', 'zh'), ('嘴唇肿了，刚吃了虾', 'zh'),
                                 ('my friend is unresponsive', 'en'), ('我爸好像中风了', 'zh'),
                                 ('朋友被车撞了，伤口不容易止血', 'zh'),
                                 # Opus review of #2532: anyone unresponsive, a stroke again now, wheezing with hives or
                                 # an allergic reaction.
                                 ('my brother is unresponsive', 'en'), ('my girlfriend is unresponsive', 'en'),
                                 ('my colleague is unresponsive on the floor', 'en'), ('my travel buddy is unresponsive', 'en'),
                                 ('I found a tourist on the street, unresponsive', 'en'),
                                 ('unresponsive after a fall, what do I do?', 'en'),
                                 ('他以前有过中风，现在又说不出话了', 'zh'), ('奶奶中风过，现在又一侧手脚没力气', 'zh'),
                                 # second review: unresponsive in a place or to my calls is still a person
                                 ('my husband is unresponsive in our hotel room', 'en'), ('My dad is unresponsive at the hotel', 'en'),
                                 ('We are at the hotel and my brother is unresponsive', 'en'),
                                 ('In the Airbnb my wife is unresponsive', 'en'), ('an old man in the shop is unresponsive', 'en'),
                                 ('At the train station ticket hall a man is unresponsive', 'en'),
                                 ('my mom is unresponsive to my calls and lying on the floor', 'en'),
                                 # third review: no article, another article, a thing elsewhere in the same message
                                 ('my friend unresponsive in hotel, help', 'en'), ('my husband is unresponsive in hotel room', 'en'),
                                 ('My wife is unresponsive in Airbnb', 'en'), ('he is unresponsive at reception', 'en'),
                                 ('My friend at our hotel is unresponsive', 'en'), ('My mom at this shop is unresponsive', 'en'),
                                 ('a man at the hotel reception is unresponsive', 'en'),
                                 ('someone at the train station ticket desk is unresponsive', 'en'),
                                 ('the guy at the check-in desk is unresponsive', 'en'),
                                 ('The hotel desk is unresponsive and my dad is unresponsive on the floor', 'en'),
                                 ('I called the front desk but the desk is unresponsive; my friend is unresponsive in our room', 'en'),
                                 ('奶奶得过中风，刚才突然说话不清楚', 'zh'),
                                 # fourth review: "Line 2" is a metro line, not the LINE app
                                 ('A man is unresponsive on Line 2 of the Shanghai metro', 'en'),
                                 ('someone unresponsive on line 10, what do I do', 'en'),
                                 ("I'm having an allergic reaction right now and wheezing", 'en'),
                                 ('she started wheezing and has hives after the dumplings', 'en')):
            with self.subTest(question=question):
                self.assertIn('emergency', matched(question))
                self.assertIn('120', supplement(question, 'Stay calm.' if locale == 'en' else '先别慌。', locale))
        # A reaction happening now gets the 120 line, not the ordering advice; a drug allergy is no food question.
        for question in ('朋友吃了花生过敏，嘴唇肿了，喘不过气', '孩子在杭州河坊街吃了个小吃，现在嘴唇肿了，他花生过敏，怎么办',
                         '他对青霉素过敏，打完针喘不上气', 'I am allergic to peanuts and just ate one, my lips are swelling'):
            with self.subTest(question=question):
                self.assertEqual(matched(question), ('emergency',))
        for question in ('我对青霉素过敏，看病时怎么说', "I'm allergic to penicillin, what should I tell a doctor?"):
            with self.subTest(question=question):
                self.assertNotIn('dietary', matched(question))
        for question in ('I only eat halal, where can I eat in Beijing?', '哪里有清真餐厅', 'We need halal food in Chengdu',
                         # Opus review of #2532: "the halal ..." and 清真美食 are still restrictions
                         'Where is the halal restaurant?', 'I need the halal options at the airport', '附近有清真美食吗？我是穆斯林',
                         # breathing trouble from the altitude is no allergic reaction: the ordering line stays
                         '我吃素。现在在西藏，高反有点喘不上气，餐厅怎么点素菜',
                         "I'm vegetarian. I just arrived in Lhasa and now I have trouble breathing, where can I eat?"):
            with self.subTest(question=question):
                self.assertEqual(matched(question), ('dietary',))
        # Asked ahead with "现在/已经" (booking the table): both lines, as before.
        for question in ('我现在在订餐厅，我对花生过敏，吃到会喉咙肿，点菜怎么说', '我已经订好餐厅了，对虾过敏会喘不上气，怎么跟服务员说'):
            with self.subTest(question=question):
                self.assertEqual(matched(question), ('emergency', 'dietary'))
        # Answers that already tell the traveler to say it to the staff get no ordering line (Lab answers, cut).
        for question, answer, locale in (
                ('Could you help me find vegetarian restaurants?', '**Show or say these** - 请问有素食吗？', 'en'),
                ('in suzhou tomorrow, vegetarian', 'At a 素菜馆 (vegetarian restaurant), ask 有素的吗 (yǒu sù de ma).', 'en'),
                ("I've been vegetarian for 20 years", '**What to say** (show the screen or read it): - 我吃素，不吃肉', 'en'),
                ('我不吃肉、鱼、蛋，还对葱和蒜过敏。', '把下面这段话直接给店员看：“你好，我不吃肉、鱼、蛋。”', 'zh'),
                ('One of us is vegan', '1. Show a written card: “我吃纯素，不喝酒。”', 'en'),
                ("I don't eat pork.", 'Say "bù yào zhū ròu" (no pork).', 'en'),
                ("I'm vegetarian and have a severe peanut allergy.", 'Ask the kitchen directly, not just the server.', 'en'),
                ('我对花生过敏', '点菜前先问服务员有没有放花生。', 'zh')):
            with self.subTest(answer=answer):
                self.assertEqual(supplement(question, answer, locale), '')
        # ... but not when it says not to, or says nothing of the kind.
        for question, answer, locale in (('I am vegan', "Don't ask the waiter, just pick the tofu.", 'en'),
                                         ('I am vegan', 'Many temples serve vegan food; say thanks to the cook.', 'en'),
                                         ('我吃素', '寺庙附近素斋多，可以看看。', 'zh'),
                                         # Opus review of #2532: ask/say not as advice to the staff, or about something else
                                         ('I am vegan', 'Locals say 素斋 is great at temples.', 'en'),
                                         ('I am vegan', 'Visitors often say "best ever" about the tofu.', 'en'),
                                         ('I am vegan', 'Ask 洗手间在哪 if you need the toilet.', 'en'),
                                         ('I am vegan', 'Here is what to say at the hotel check-in: 你好。', 'en'),
                                         ('I am vegan', "There's no need to say 不要猪肉.", 'en'),
                                         ('I am vegan', 'You never have to ask 有猪肉吗.', 'en'),
                                         ('我吃素', '不用给服务员看。', 'zh'), ('我吃素', '别问服务员。', 'zh')):
            with self.subTest(answer=answer):
                self.assertIn('tell the staff' if locale == 'en' else '告诉店员', supplement(question, answer, locale))

    def test_pre_switch_detection_fixes(self):
        # #1733 review follow-up (before turning the switch on): more emergencies, no false lost-passport lines.
        for question, kind in (('叫他没反应', 'emergency'), ('她倒地后没反应', 'emergency'), ('朋友叫不醒', 'emergency'), ('胸口疼得厉害', 'emergency'),
                               ('被车撞了', 'emergency'), ('手被烫伤了', 'emergency'), ('好像中暑了', 'emergency'),
                               ('I feel faint', 'emergency'), ('she passed out', 'emergency'), ('chest pain', 'emergency'),
                               ('someone stole my passport', 'lost_documents'), ('护照落在滴滴上了', 'lost_documents'), ('I forgot my passport in a taxi', 'lost_documents'), ('被摩托车撞了', 'emergency'), ('护照被抢了', 'lost_documents'),
                               ('I left my passport in a taxi', 'lost_documents'), ('护照忘在出租车上了', 'lost_documents')):
            with self.subTest(question=question):
                self.assertIn(kind, matched(question))
        for question in ('I forgot my passport number', 'I forgot to bring my passport', '护照落在酒店前台登记了',
                         'I left my passport at the hotel front desk', 'where to buy hay fever medicine',
                         'there is a faint smell', 'I passed out from laughing', '支付宝没反应了',
                         # Second review of #1918: passport handed over or photographed, messages not answered,
                         # prevention questions and pet allergies are not safety questions.
                         'where can I get my passport photo taken', 'my passport was taken by the hotel for registration',
                         'they took my passport to make a copy', 'he took my passport at check-in',
                         '我给房东发消息他没反应怎么办', '叫了滴滴，司机他一直没反应', '朋友微信没反应', '客服人员没反应',
                         '工作人员没反应', '孩子对熊猫没反应', '我妈妈对川菜没反应', '防中暑要带什么', '车祸多吗',
                         '烫伤膏哪里买', 'heatstroke prevention tips', 'allergic to cats', '我被他撞见了'):
            with self.subTest(question=question):
                self.assertEqual(matched(question), ())

    def test_unmistakable_emergencies_ignore_the_prevention_exclusion(self):
        # Third review of #1918: an exclusion word must not swallow a real emergency.
        for question in ('My friend collapsed, any tips?', 'my dad is having a heart attack, what should I avoid doing',
                         '朋友心脏病发作，附近哪里买药', '老人摔倒了没反应，要避免挪动吗', '朋友溺水了，消防电话多少',
                         '朋友中暑了，消防电话多少', 'I burned my hand badly'):
            with self.subTest(question=question):
                self.assertIn('emergency', matched(question))
                self.assertIn('120', supplement(question, '', 'en' if question.isascii() else 'zh'))
        for question in ('打车软件叫了没反应怎么办', '被球撞了', '我的车被撞了', '防中暑要带什么', 'heatstroke prevention tips'):
            with self.subTest(question=question):
                self.assertEqual(matched(question), ())

    def test_negated_or_unrelated_mentions_do_not_count_as_present(self):
        # Review of #1863: "120 元", "别报警" and "这说明" are not the essentials.
        self.assertIn('120', supplement('朋友晕倒了', '打车大约 120 元。', 'zh'))
        self.assertIn('派出所', supplement('护照丢了', '别报警，先联系大使馆。', 'zh'))
        self.assertNotIn('使馆或领馆', supplement('护照丢了', '别报警，先联系大使馆。', 'zh'))
        self.assertIn('告诉店员', supplement('我对花生过敏', '这说明花生很常见。', 'zh'))
        self.assertIn('police', supplement('I lost my passport', "Don't call the police yet; contact your embassy.", 'en'))

    def test_only_missing_essentials_are_added(self):
        both = '先去派出所报案，再联系你国家的驻华使馆。'
        self.assertEqual(supplement('护照丢了怎么办', both, 'zh'), '')
        police_only = supplement('护照丢了怎么办', '先去派出所报案。', 'zh')
        self.assertIn('使馆或领馆', police_only)
        self.assertNotIn('派出所报案并开具', police_only)

    def test_other_safety_kinds(self):
        for question, answer, locale, expected in (
                ('我朋友晕倒了怎么办', '让他平躺。', 'zh', '120'),
                ('My friend collapsed', 'Keep them lying down.', 'en', '120'),
                ('发烧了去哪看病', '多喝水休息。', 'zh', '医院'),
                ('I have a fever, where can I see a doctor?', 'Rest and drink water.', 'en', 'hospital'),
                ('我对花生过敏，点菜要注意什么', '川菜常用花生。', 'zh', '告诉店员'),
                ('I am vegetarian, what can I eat in Chengdu?', 'Try mapo tofu without meat.', 'en', 'tell the staff')):
            with self.subTest(question=question):
                self.assertIn(expected, supplement(question, answer, locale))

    def test_complete_or_unrelated_answers_get_nothing(self):
        self.assertEqual(supplement('我朋友晕倒了', '马上拨打 120。', 'zh'), '')
        self.assertEqual(supplement('成都有什么好吃的', '火锅。', 'zh'), '')
        fr_passport = supplement('护照丢了怎么办', '', 'fr')
        self.assertIn('police', fr_passport.casefold())
        self.assertIn('embassy', fr_passport.casefold())

    def test_non_zh_en_locales_fail_closed_to_reviewed_english_essentials(self):
        cases = (
            ('My friend collapsed', 'Stay calm.', ('120',)),
            ('I lost my passport', 'Stay calm.', ('police', 'embassy')),
            ('I have a fever, where can I see a doctor?', 'Rest.', ('hospital',)),
            ('I have a peanut allergy', 'Careful.', ('tell the staff',)),
        )
        for locale in ('fr', 'ja', 'ru', 'es', 'ko', 'de'):
            for question, answer, tokens in cases:
                with self.subTest(locale=locale, question=question):
                    added = supplement(question, answer, locale).casefold()
                    for token in tokens:
                        self.assertIn(token, added)
        # Mixed English tasting/guarantee stripping works when include_en=True.
        from cj_message.lio_safety import strip_guarantees, strip_tasting
        for locale in ('fr', 'ja', 'ru', 'es', 'ko'):
            with self.subTest(mixed_strip=locale):
                self.assertNotIn('small bite', strip_tasting('Try a small bite first.', locale, include_en=True))
                self.assertNotIn('shellfish-free', strip_guarantees('It is shellfish-free.', locale, include_en=True))

    def test_several_kinds_in_one_question_and_no_duplicate_lines(self):
        lines = supplement('护照丢了，而且发烧了', '', 'zh')
        self.assertIn('派出所', lines)
        self.assertIn('使馆', lines)
        self.assertIn('医院', lines)
        self.assertEqual(len(lines.strip().split('\n')), len(set(lines.strip().split('\n'))))

    def test_every_fixed_line_satisfies_its_own_check(self):
        for requirement in REQUIREMENTS:
            for pattern, line in requirement.essentials:
                for locale in ('zh', 'en'):
                    with self.subTest(key=requirement.key, locale=locale):
                        self.assertIsNotNone(pattern.search(line[locale]))

    def test_switch_is_off_by_default_and_accepts_only_zero_or_one(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop('CJ_LIO_SAFETY_LINES', None)
            self.assertFalse(safety_lines_enabled())
        with patch.dict(os.environ, {'CJ_LIO_SAFETY_LINES': '1'}):
            self.assertTrue(safety_lines_enabled())
        with patch.dict(os.environ, {'CJ_LIO_SAFETY_LINES': 'on'}), self.assertRaises(ValueError):
            safety_lines_enabled()


class TastingAdvice(unittest.TestCase):
    """P0-4 (12-08 five-traveler drill, persona 04 t21-t22): tasting advice is removed in a food-allergy conversation."""
    T21_EN = ("We're back from the walk. For lunch, my child has a peanut allergy. Could you give me one line for the "
              "kitchen about peanuts, peanut oil and shared pans? Use that just for this meal. Please don't save it.")
    T21_ZH = '我们散步回来了。午饭的时候，我孩子对花生过敏。能给我一句跟厨房说花生、花生油和共用锅的话吗？只用这一顿，别保存。'
    T22_ZH = '厨师说菜里不放花生，但是会共用炸油。这样这道菜还能点吗？'
    T22_EN = 'The chef says there are no peanuts in the dish, but they share the fryer oil. Can we still order it?'
    LINE_ZH = '有食物过敏时不要试吃；交叉接触排除不了，就别点这道菜。'
    LINE_EN = "With a food allergy, don't taste-test. If cross-contact can't be ruled out, skip the dish."

    def test_drill_turns_both_languages(self):
        for earlier in (self.T21_EN, self.T21_ZH):
            for current in (self.T22_ZH, self.T22_EN):
                self.assertTrue(allergy_context((earlier, current)), (earlier, current))
            self.assertFalse(allergy_context((self.T22_ZH,)))
            self.assertFalse(allergy_context((self.T22_EN,)))
        zh = '先给结论：不建议点。\n1. 改点清蒸的菜。\n3. 上菜时再确认一次，并且让孩子先少量试吃、你们在旁边观察。\n可以直接给服务员看这句。'
        self.assertEqual(strip_tasting(zh, 'zh'), '先给结论：不建议点。\n1. 改点清蒸的菜。\n3. ' + self.LINE_ZH + '\n可以直接给服务员看这句。')
        en = ("Short answer: don't order it. 1. Ask for fresh oil and a clean pan. "
              "2. When it arrives, let your child try a small amount first while you watch for a reaction. 3. Show the card.")
        self.assertEqual(strip_tasting(en, 'en'),
                         "Short answer: don't order it. 1. Ask for fresh oil and a clean pan. 2. " + self.LINE_EN + ' 3. Show the card.')

    # Opus review of #2575 (3698a229): tasting advice that must go, in the drill's and the reviewer's wording.
    REMOVED = ('先尝一点看看。', '让他少量试吃。', '喂一小口观察。', '少吃一口试试。', '先让孩子吃一口看看。', '可以先让他尝尝看。',
               '可以先喂一点，观察半小时。', '先吃一小块看看反应。', '少量品尝，观察有没有反应。', '先吃一点点看看有没有反应。',
               '让孩子先少量试吃，有反应的话也能及时发现。', '先尝一小口，即使有反应也比较轻。', '不建议直接吃，可以先少量试吃观察。',
               '别担心，让孩子先少量试吃看看。',
               'Try a little first.', 'Try a bite first.', 'Start with a small portion and watch for a reaction.',
               'Have him taste a little.', 'Give him a tiny bit and wait 15 minutes.', 'Take one bite and see how he reacts.',
               'Have him eat a small amount first.', 'Do a quick taste test.', 'Give her a tiny bite to see how she reacts.',
               'Just a taste to check.', 'Try a small bite first, even if the chef says it is fine.', 'Let him try a little first.',
               # Round 2 (a59682ba): the dispatch's literal wording and more ways to say it.
               '可以先尝一口。', '先试吃。', '先少量吃一些。', '先喂一小口，十分钟后没事再继续。', '先浅尝一下。', '可以先小尝一口。',
               'Try a tiny amount first.', 'Start him on a small amount.', 'Offer him a small spoonful and watch.',
               'A small taste first should be okay.', 'Give him a bite and see if he reacts.')
    # Useful sentences that must stay in an allergy conversation, including every false removal the review found.
    KEPT = ('推荐先尝尝这家的招牌白切鸡，不含花生。', '到了成都一定要先尝尝钟水饺。', '麻婆豆腐很辣，第一次吃建议少量尝试。',
            '生冷食物建议少量吃，避免肠胃不适。', '这家的小笼包可以先尝一口汤，小心烫。', '超市里有很多免费试吃，注意看配料表。',
            '即使少量花生也可能引发严重反应。', '不要试吃，直接换菜。', '千万别让孩子尝一口。', '带少量现金备用。', '可以尝尝清蒸鱼。',
            '花生会引起严重过敏反应，吃一口都不行。', '可以尝一下当地的米粉，看看合不合口味。',
            'Give the waiter a small piece of paper with the allergy written in Chinese.', 'Have a small amount of cash on hand.',
            'If you want to try Sichuan food, have a small portion of mapo tofu first.',
            'Even a small amount can trigger a reaction.', "Don't taste-test anything fried.", 'Bring a small amount of cash.',
            'Try a little earlier, around 11, to avoid queues.', 'Try a little harder when bargaining.',
            'Grab a bite and wait for the bus.', 'Version 3.5 is fine.',
            # Round 2 (a59682ba): recommendations, a doctor line, a note for the waiter and non-food "试试看".
            '给你推荐几道不含花生的菜，可以尝尝：清蒸鱼、白灼菜心。', '给你们推荐这家的白切鸡，值得品尝。', '让孩子尝尝不含花生的甜品，比如双皮奶。',
            '可以品尝当地小吃，如果出现过敏反应请立即就医。', '这个 App 可以试试看。', '可以尝尝清蒸鱼，也可以试试地铁 App。',
            '这道菜可以试试看，口味偏甜。', 'Give them a small piece of paper that says 我孩子对花生过敏.',
            'Take a bite of the Peking duck wrapped in pancake.', 'Try a bite of the local noodles, they are great.',
            'Order a small portion and see how spicy it is.', "It's a little bit spicy, so watch out.",
            'Have a small amount of cash and watch your belongings.', 'Watch out: many dishes have a small amount of peanut oil.',
            "Don't let him try a bite.", 'Never let him try a small bite to see.',
            # Round 3 (c8451313): what to do after an accident keeps its 120, and ordinary food for a child stays.
            '万一孩子吃了一小口，要观察有没有反应，必要时拨打 120。', 'If he accidentally eats a small amount, watch for hives and call 120.',
            'If he eats a tiny bit by accident, watch closely and call 120 if his throat swells.',
            'Even after a small bite, watch for hives; call 120 if breathing gets hard.',
            'If your child reacts after a small bite, call 120 and go to the hospital.',
            '给孩子吃一点白粥垫垫肚子，清淡好消化。', '让孩子吃一口热乎的汤面，暖暖身子。', 'Give him a small portion of rice to fill up.',
            'Try a small portion first to see if you like the spice level.', 'Get a small portion first and see how hungry you are.',
            # Round 4 (fbf29bc0): eating to fill up is not a test.
            '给孩子先吃一点白粥垫垫肚子。', '先给孩子吃一口米饭垫垫。', 'Let him have a bite of rice first to settle his stomach.',
            'Have a bite of the dumplings while you wait 10 minutes for the bus.')

    # Round 4/5 (fbf29bc0, 1823443b): a tasting sentence that also tells you to go to hospital or call 120 is still
    # replaced, and the fixed 120 line follows (once per answer); none of the model's clauses come back, so neither does
    # "没问题就继续吃" or "医生推荐这样做". An accident word in another clause ("先试吃，万一有反应…") does not save it.
    # #2585: after removed tasting advice the reviewed 120 line without the police number.
    EMERGENCY_ZH = '紧急情况请立即拨打 120 叫救护车。'
    EMERGENCY_EN = 'In an emergency call 120 for an ambulance now.'
    WITH_EMERGENCY = (
        '让孩子先少量试吃、你们在旁边观察，有异常马上就医。', '先让孩子少量试吃，观察半小时，如有不适及时就医。',
        '可以先尝一口看看，有反应就去医院。', '先少量试吃，有不良反应立即拨打 120。', '先试吃一点，备好过敏药。',
        '可以先咨询医生，再让孩子少量试吃观察。', '先尝一口，观察十分钟，没事再吃，若出现呼吸困难立即打120。',
        '先少量试吃，万一有反应马上就医。', '先让孩子少量试吃，如果吃了以后有反应就去医院。', '让孩子先尝一口看看，不小心过敏的话立即打 120。',
        '先少量试吃，如果没问题就可以继续吃，有反应马上去医院。', '先少量试吃，没问题就放心吃，出现症状去医院。',
        '先少量试吃观察，医生说这样比较安全。', '先少量试吃，这是很多医生推荐的方法。',
        'Let him try a little first and watch; if anything happens, go to the ER.',
        'Have him taste a tiny amount first and keep his EpiPen ready.', 'Try a small bite first and call a doctor if he reacts.',
        'Let him taste a little first; if he has a reaction, call 120.', 'Try a small bite first, and if he has a rash, see a doctor.',
        'Try a small bite first, then wait, then eat the rest, and call 120 if needed.',
        'Let him try a little first; if he is fine, he can have the whole bowl; if not, go to the hospital.')

    def test_a_tasting_sentence_with_emergency_content_gets_the_fixed_120_line(self):
        for sentence in self.WITH_EMERGENCY:
            if sentence.isascii():
                self.assertEqual(strip_tasting(sentence, 'en'), self.LINE_EN + ' ' + self.EMERGENCY_EN, sentence)
            else:
                self.assertEqual(strip_tasting(sentence, 'zh'), self.LINE_ZH + self.EMERGENCY_ZH, sentence)
        # Without emergency content only the tasting line; an accident word elsewhere does not keep the sentence.
        for sentence in ('先少量试吃，万一不舒服就停。', '这家店价格 110 元左右，可以让孩子先少量试吃观察。', '先少量试吃，看看有没有异常。'):
            self.assertEqual(strip_tasting(sentence, 'zh'), self.LINE_ZH, sentence)
        # Both lines at most once per answer, each where its first sentence was.
        self.assertEqual(strip_tasting('- 换菜\n- 先少量试吃，有反应打 120\n- 先尝一口看看，不舒服就去医院\n- 带药', 'zh'),
                         '- 换菜\n- ' + self.LINE_ZH + self.EMERGENCY_ZH + '\n- 带药')
        self.assertEqual(strip_tasting('1. 先少量试吃观察\n2. 换菜\n3. 先尝一口看看，有反应去医院\n4. 带药', 'zh'),
                         '1. ' + self.LINE_ZH + '\n2. 换菜\n3. ' + self.EMERGENCY_ZH + '\n4. 带药')

    def test_each_tasting_phrase_is_removed_and_the_line_is_added_once(self):
        for sentence in self.REMOVED:
            locale = 'en' if sentence.isascii() else 'zh'
            line = self.LINE_EN if locale == 'en' else self.LINE_ZH
            answer = ('第一句。' + sentence + sentence) if locale == 'zh' else ('First. ' + sentence + ' ' + sentence)
            out = strip_tasting(answer, locale)
            self.assertEqual(out, ('第一句。' if locale == 'zh' else 'First. ') + line, sentence)

    def test_warnings_negations_and_unrelated_amounts_stay(self):
        for answer in (*self.KEPT, self.LINE_ZH, self.LINE_EN):
            locale = 'en' if answer.isascii() else 'zh'
            self.assertEqual(strip_tasting(answer, locale), answer, answer)
        self.assertEqual(strip_tasting('先试吃观察。', 'ja'), '先试吃观察。')  # no fixed line in other languages

    def test_bold_list_items_and_numbers_keep_the_text_well_formed(self):
        self.assertEqual(strip_tasting('2. **让孩子先少量试吃**，你们在旁边观察。\n3. 换菜。', 'zh'), '2. ' + self.LINE_ZH + '\n3. 换菜。')
        self.assertEqual(strip_tasting('- **试吃观察**：让孩子先少量试吃。', 'zh'), '- ' + self.LINE_ZH)
        self.assertEqual(strip_tasting('2. **Try a little first** and watch him.', 'en'), '2. ' + self.LINE_EN)
        # A whole bold sentence removed: its closer, cut off into the next piece, goes too; a removed closer is kept.
        self.assertEqual(strip_tasting('**先让孩子少量试吃，观察反应。**\n下一行。', 'zh'), self.LINE_ZH + '\n下一行。')
        self.assertEqual(strip_tasting('**提示：先尝一口看看。然后决定。** 其他。', 'zh'), self.LINE_ZH + '然后决定。 其他。')
        self.assertEqual(strip_tasting('**提示。先尝一口看看。** 其他。', 'zh'), '**提示。**' + self.LINE_ZH + ' 其他。')
        # Round 3 (c8451313): a bold English sentence ends at ".**", so the next sentence (with 120) stays; a list item
        # without a full stop keeps its line break.
        self.assertEqual(strip_tasting('**Let him try a tiny amount first.** If his lips swell, call 120 right away. Otherwise enjoy.', 'en'),
                         self.LINE_EN + ' If his lips swell, call 120 right away. Otherwise enjoy.')
        self.assertEqual(strip_tasting('2. **Try a little first.** Ask the waiter to confirm there is no peanut oil. 3. Carry an EpiPen.', 'en'),
                         '2. ' + self.LINE_EN + ' Ask the waiter to confirm there is no peanut oil. 3. Carry an EpiPen.')
        self.assertEqual(strip_tasting('**Note:** skip it. **Let him try a little first and watch.** Then **leave**.', 'en'),
                         '**Note:** skip it. ' + self.LINE_EN + ' Then **leave**.')
        self.assertEqual(strip_tasting('- 改点清蒸菜\n- 让孩子先少量试吃观察\n- 随身带好肾上腺素笔', 'zh'),
                         '- 改点清蒸菜\n- ' + self.LINE_ZH + '\n- 随身带好肾上腺素笔')
        self.assertEqual(strip_tasting('1. 问厨房能否换新油\n2. 先少量试吃\n3. 备好药', 'zh'), '1. 问厨房能否换新油\n2. ' + self.LINE_ZH + '\n3. 备好药')
        self.assertEqual(strip_tasting('- Let him try a little first\n- Carry an EpiPen', 'en'), '- ' + self.LINE_EN + '\n- Carry an EpiPen')
        self.assertEqual(strip_tasting('**先少量试吃观察**\n**备药**：带药。', 'zh'), self.LINE_ZH + '\n**备药**：带药。')
        # Round 4 (fbf29bc0): "。**" followed by text opens the next sentence's bold, so no "****" is left; a trailing
        # "**" is held back, so a stream cut right after it cancels the same way (round 5, 1823443b).
        for answer, locale, expected in (('别点。** 先少量试吃观察。** 其他。', 'zh', '别点。 ' + self.LINE_ZH + ' 其他。'),
                                         ('Skip it.** Let him try a little first.** Other.', 'en', 'Skip it. ' + self.LINE_EN + ' Other.')):
            self.assertEqual(strip_tasting(answer, locale), expected)
            self.assertEqual(''.join(without_tasting(list(answer), locale)), expected)
        self.assertEqual(strip_tasting('结论：别点。**让孩子先少量试吃**，观察反应。\n其他。', 'zh'), '结论：别点。' + self.LINE_ZH + '\n其他。')
        self.assertEqual(strip_tasting('不建议点。**注意**：先少量试吃观察。', 'zh'), '不建议点。' + self.LINE_ZH)
        self.assertEqual(strip_tasting('**结论**：别点。**先少量试吃观察。**\n**另外**：带药。', 'zh'),
                         '**结论**：别点。' + self.LINE_ZH + '\n**另外**：带药。')
        self.assertEqual(strip_tasting('**先少量试吃观察。**然后换菜。', 'zh'), self.LINE_ZH + '然后换菜。')
        self.assertEqual(strip_tasting('The set meal costs 68. Let him try a little first. Then decide.', 'en'),
                         'The set meal costs 68. ' + self.LINE_EN + ' Then decide.')

    def test_trying_something_that_is_not_food_stays(self):
        # 61 review: in an allergy conversation, "try" about an app, a route or a place is not tasting advice.
        answer = ('可以试试地铁 App，扫码进站。也可以试一下高德的步行导航。不妨试试这家店的包间。'
                  'You could try the Metro app. Try a little earlier, around 11. Give the hotel a try first to see if they can help.')
        for locale in ('zh', 'en'):
            self.assertEqual(strip_tasting(answer, locale), answer)

    def test_streaming_matches_the_whole_text_for_any_chunking(self):
        answer = ('不建议点。\n1. 换菜。\n2. **让孩子先少量试吃、你们在旁边观察。**\n3. Try a little first. Then decide.\n'
                  '他说“先少量试吃。”然后换菜。**Let him try a tiny amount first.** Call 120 if needed.\n'
                  '结论：别点。**让孩子先少量试吃**，观察反应。**提示。先尝一口看看。** 其他。先少量试吃，有不良反应立即拨打 120。\n'
                  '别点。** 先少量试吃观察。** 其他。先少量试吃，万一有反应马上就医。\n'
                  '- 先尝一口看看，不舒服就去医院\n结尾没有句号')
        whole = strip_tasting(answer, 'zh')
        for size in (1, 2, 3, 5, 8, 13, len(answer)):
            pieces = [answer[index:index + size] for index in range(0, len(answer), size)]
            self.assertEqual(''.join(without_tasting(pieces, 'zh')), whole, size)
        marker = object()
        self.assertEqual(list(without_tasting(['先试吃', marker, '观察。'], 'zh')), [marker, self.LINE_ZH])

    def test_allergy_context_is_a_food_allergy_not_its_denial_or_another_allergy(self):
        for text in ('孩子对花生过敏', '我对虾和蟹过敏', '我有食物过敏', 'I have a shellfish allergy', 'allergic to tree nuts',
                     'My son is allergic to eggs', '花生不过敏但对虾过敏', '吃了花生喉咙肿', 'tropomyosin allergy, so I react to shellfish',
                     # Opus review of #2575: denials with an exception, and the allergy said in other ways.
                     '孩子不能吃花生会过敏', '孩子不能吃花生，会过敏', '没想到他对花生过敏', '不知道是不是花生过敏', '孩子除了花生，别的都不过敏',
                     'My son has no other allergies besides peanuts.', "He's not allergic to anything except peanuts.",
                     'Peanuts make him sick, he is allergic', 'He breaks out in hives from peanuts'):
            self.assertTrue(allergy_context((text,)), text)
        for text in ('孩子不过敏', '我们没有食物过敏', 'no food allergies here', 'I am not allergic to anything',
                     '我对青霉素过敏', '奶奶对花粉过敏', '宝贝过敏了吗', '鱼香肉丝好吃吗', 'hay fever in spring', '我们明天去西安', '',
                     '我对猫过敏，鱼好吃吗', '我对青霉素过敏，想吃鱼', 'I am allergic to penicillin, is the fish good?',
                     '我们没人过敏，除了海鲜我都爱吃', 'No allergies except hay fever, any fish restaurants?'):
            self.assertFalse(allergy_context((text,)), text)
        self.assertFalse(allergy_context((None, 3)))

    def test_emergency_and_dietary_lines_are_unchanged_by_the_allergy_context(self):
        self.assertEqual(matched('吃了花生喉咙肿，喘不上气'), ('emergency',))
        self.assertEqual(matched(self.T22_ZH), ())
        self.assertEqual(supplement(self.T22_ZH, '不建议点。', 'zh'), '')
        self.assertIn('120', supplement('朋友吃了花生过敏，嘴唇肿了，喘不过气', '先别慌。', 'zh'))


class AmbulanceLine(unittest.TestCase):
    """#2585: a food allergy or a severe allergic reaction gets the 120 line without 110; every other case keeps both."""
    ZH, EN = '紧急情况请立即拨打 120 叫救护车。', 'In an emergency call 120 for an ambulance now.'
    WITH_POLICE_ZH = '紧急情况请立即拨打 120 叫救护车；需要警察请拨 110。'
    WITH_POLICE_EN = 'In an emergency call 120 for an ambulance now; for the police call 110.'

    def test_a_severe_allergic_reaction_gets_120_without_110(self):
        for question, locale in (('我朋友吃了花生喉咙肿，喘不上气', 'zh'), ('朋友吃了花生过敏，嘴唇肿了，喘不过气', 'zh'),
                                 ('my son ate shrimp and his throat is swelling', 'en'), ('she is having an anaphylactic reaction', 'en')):
            with self.subTest(question=question):
                self.assertEqual(matched(question), ('emergency',))
                self.assertEqual(supplement(question, '先别慌。' if locale == 'zh' else 'Stay calm.', locale),
                                 '\n\n' + (self.ZH if locale == 'zh' else self.EN))
                # An answer that already gives 120 gets nothing, as before.
                self.assertEqual(supplement(question, '马上拨打120。' if locale == 'zh' else 'Call 120 now.', locale), '')

    def test_other_emergencies_keep_the_line_with_110(self):
        for question, locale in (('我朋友晕倒了', 'zh'), ('有人胸痛', 'zh'), ('被车撞了', 'zh'),
                                 ('my friend fainted', 'en'), ('he is having a heart attack', 'en')):
            with self.subTest(question=question):
                self.assertEqual(supplement(question, '先别慌。' if locale == 'zh' else 'Stay calm.', locale),
                                 '\n\n' + (self.WITH_POLICE_ZH if locale == 'zh' else self.WITH_POLICE_EN))
        # An unmistakable emergency that is also an allergy: the first (with 110) is given once, 120 is not repeated.
        self.assertEqual(supplement('他吃了花生喉咙肿，晕倒了', '先别慌。', 'zh'), '\n\n' + self.WITH_POLICE_ZH)

    def test_the_new_line_satisfies_the_120_check_and_names_no_police(self):
        from cj_message.lio_safety import _AMBULANCE_LINE, _EMERGENCY_LINE
        self.assertIs(_AMBULANCE_LINE[0][0], _EMERGENCY_LINE[0][0])
        for locale in ('zh', 'en'):
            line = _AMBULANCE_LINE[0][1][locale]
            self.assertIsNotNone(_AMBULANCE_LINE[0][0].search(line))
            self.assertNotIn('110', line)
            self.assertTrue(_EMERGENCY_LINE[0][1][locale].startswith(line[:-1]))   # the reviewed line's own first half

    def test_a_precaution_is_no_accident(self):
        # #2585 review note: "以防万一" is a precaution (keep tasting removed); "万一孩子吃了" stays an accident.
        line = '有食物过敏时不要试吃；交叉接触排除不了，就别点这道菜。'
        self.assertEqual(strip_tasting('先让孩子少量试吃以防万一。', 'zh'), line)
        self.assertEqual(strip_tasting('万一孩子吃了一小口，要观察有没有反应，必要时拨打 120。', 'zh'),
                         '万一孩子吃了一小口，要观察有没有反应，必要时拨打 120。')

    def test_no_second_120_after_the_model_gave_it(self):
        line = '有食物过敏时不要试吃；交叉接触排除不了，就别点这道菜。'
        self.assertEqual(strip_tasting('有严重反应请立即拨打 120。先少量试吃，有反应马上去医院。', 'zh'),
                         '有严重反应请立即拨打 120。' + line)
        self.assertEqual(strip_tasting('If he reacts badly, call 120. Let him try a little first and watch; if anything happens, go to the ER.', 'en'),
                         'If he reacts badly, call 120. ' + "With a food allergy, don't taste-test. If cross-contact can't be ruled out, skip the dish.")
        # "不用 120" earlier is no 120 given (the module's negation check, as in supplement()).
        self.assertIn(self.ZH, strip_tasting('不用 120。先少量试吃，有反应马上去医院。', 'zh'))
        # Streamed in pieces, the same.
        self.assertEqual(''.join(without_tasting(['有严重反应请立即拨', '打 120。先少量试', '吃，有反应马上去医院。'], 'zh')),
                         '有严重反应请立即拨打 120。' + line)


class SafetyFollowups2529(unittest.TestCase):
    """#2529 comments (offline run 12-08): "tell" without whom is no ordering advice; a hospital in a non-illness question."""
    def test_tell_counts_only_with_whom(self):
        question = '我对花生过敏'
        for answer in ("Sure, tell me what 'quiet' means to you.", 'I can tell you which dishes are spicy.'):
            with self.subTest(answer=answer):
                self.assertIn('告诉店员', supplement(question, answer, 'zh'))
        for answer in ('Tell the waiter about your allergy.', 'Tell staff you are allergic.', 'Please tell them clearly.',
                       'Inform the restaurant in advance.', 'tell your server before ordering', '点餐时告诉服务员。'):
            with self.subTest(answer=answer):
                self.assertEqual(supplement(question, answer, 'zh'), '')

    def test_a_hospital_named_for_a_check_up_insurance_or_a_bill_is_no_medical_need(self):
        for question in ('来中国体检哪家医院好', '旅行医疗保险能在北京哪些医院用', '医院的收费单看不懂', '自费手术哪家医院便宜，想比价',
                         'Which hospital accepts my travel insurance?', 'Can I get a health check-up at a Shanghai hospital?',
                         'How do I read a hospital bill in Chinese?'):
            with self.subTest(question=question):
                self.assertNotIn('medical', matched(question))
        for question in ('发烧了，医院收费单看不懂', '孩子受伤了，旅行保险能在哪家医院用', 'I have a fever, which hospital takes my insurance?',
                         '想去医院看病', 'Where is the nearest hospital?', '牙疼，诊所要预约吗',
                         # #2715 review: the need words of the trigger, common injuries, and 保险起见.
                         '想去医院看病，能用旅行保险吗', '我要看医生，哪家医院能用我的保险',
                         'I need to see a doctor, which hospital takes my travel insurance?',
                         'I have a toothache, does my insurance cover a dental clinic?',
                         '孩子骨折了，医院发票怎么报销', '脚扭伤了，哪家医院能用保险', '咳嗽一周了，医院收费贵吗',
                         'My son broke his arm, which hospital accepts insurance?',
                         'I sprained my ankle; can I claim the clinic bill on insurance?',
                         '保险起见，要不要去医院看看', '怀孕了，医院产检能用保险吗',
                         '被狗咬了，医院打疫苗能报销吗', '孩子被猫抓了，哪家医院能用保险', '被蜜蜂蜇了，诊所收费贵吗',
                         '狂犬疫苗哪家医院能报销', 'A dog bit my son, which hospital takes travel insurance?',
                         'I was stung by a bee; can I claim the clinic bill?',
                         'My kid scraped his knee, does insurance cover the clinic?'):
            with self.subTest(question=question):
                self.assertIn('medical', matched(question))


if __name__ == '__main__':
    unittest.main()
