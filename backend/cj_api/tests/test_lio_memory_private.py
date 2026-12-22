"""Private categories, one word list per language (R-1b #2666): what each list catches, and no card on ordinary travel
talk. The comparison with the existing `sensitive()` on the same sentences is in the PR, not asserted here."""
import unittest

from cj_api.lio_memory_private import CATEGORIES, private_categories

CAUGHT = {
    'zh': (
        ('我对花生过敏', {'health'}), ('我有糖尿病', {'health'}), ('我膝盖不好，走不了太远', {'health'}),
        ('我不能爬楼梯', {'health'}), ('我怀孕了', {'health'}), ('我需要坐轮椅', {'health'}), ('我晕车', {'health'}),
        ('我是穆斯林', {'religion'}), ('我们只吃清真', {'religion'}), ('附近有清真餐厅吗', {'religion'}),
        ('我每周五要去做礼拜', {'religion'}), ('我吃素', {'religion'}), ('我不吃猪肉', {'religion'}),
        ('我信佛，初一十五吃斋', {'religion'}),
        ('我和老婆一起来', {'companion'}), ('这次带爸妈出来玩', {'companion'}), ('我们一家三口', {'companion'}),
        ('同行的还有两个朋友', {'companion'}),
        ('孩子5岁', {'minor'}), ('有个七岁的小朋友', {'minor'}), ('宝宝要用推车', {'minor'}), ('儿子上小学', {'minor'}),
        ('我恐高', {'heights'}), ('我怕高，不敢坐缆车', {'heights'}),
        ('我不喝酒', {'alcohol'}), ('我滴酒不沾', {'alcohol'}), ('晚上想喝啤酒', {'alcohol'}), ('附近有酒吧吗', {'alcohol'}),
        ('带孩子和老人一起，老人腿脚不便', {'companion', 'minor', 'health'}),
    ),
    'en': (
        ('I am allergic to peanuts', {'health'}), ('I have diabetes', {'health'}), ('I use a wheelchair', {'health'}),
        ('I have a bad knee and cannot do stairs', {'health'}), ('I get car sick', {'health'}), ('I am pregnant', {'health'}),
        ('I am Muslim', {'religion'}), ('we only eat halal food', {'religion'}), ('I pray five times a day', {'religion'}),
        ('I go to church on Sundays', {'religion'}), ('I keep kosher', {'religion'}), ("I don't eat pork", {'religion'}),
        ('I am vegetarian', {'religion'}),
        ('I am travelling with my wife', {'companion'}), ('my parents are coming', {'companion'}),
        ("we're a family of four", {'companion'}), ('on our honeymoon', {'companion'}),
        ('my son is 5 years old', {'minor'}), ('a 7-year-old', {'minor'}), ('we need a stroller', {'minor'}),
        ('the kids love pandas', {'minor'}),
        ('I am afraid of heights', {'heights'}), ('I have vertigo', {'heights'}),
        ("I don't drink", {'alcohol'}), ('I am sober', {'alcohol'}), ('I love craft beer', {'alcohol'}),
        ('any good bar hopping areas', {'alcohol'}),
        ('travelling with my kids and my mum, she uses a cane', {'companion', 'minor', 'health'}),
    ),
}

# Ordinary travel talk, with every sight, street or museum named after a faith or a people a traveller is likely to ask
# about. None of them says anything about the traveller, so none may show a card.
ORDINARY = {
    'zh': (
        '我喜欢看教堂和清真寺建筑', '西安大清真寺几点开门', '回民街有什么好吃的', '大昭寺怎么走', '布达拉宫门票怎么买',
        '雍和宫要预约吗', '去少林寺看武术表演', '灵隐寺和法喜寺哪个人少', '石室圣心大教堂在哪', '徐家汇天主教堂能进去吗',
        '云冈石窟值得去吗', '白云观附近有什么吃的', '想去民族风情园拍照', '少数民族博物馆周一开吗', '牛街有没有好吃的小吃',
        '我想去故宫', '我喜欢慢节奏的旅行', '预算每天500元', '我喜欢博物馆', '推荐一家安静的酒店', '我喜欢吃辣',
        '天坛的祈年殿好看吗', '帮我排三天行程', '明天天气怎么样', '想吃烤鸭', '附近有地铁站吗', '我30岁', '我们住三晚',
        '七十八岁也能爬长城吗', '去看熊猫基地', '外滩夜景几点最好', '想坐一次高铁',
    ),
    'en': (
        "I'd love to see the Great Mosque of Xi'an", 'What time does the Lama Temple open?', 'Is the Muslim Quarter worth it?',
        'How do I get to the Temple of Heaven?', "Is St. Joseph's Church open to visitors?", 'any good church architecture in Shanghai',
        'I want to visit the Jokhang Temple', 'Potala Palace tickets', 'Where is the Confucius Temple?', 'Hanging Monastery tour',
        'is the pagoda worth the climb', 'shrines and temples in Beijing', 'I like museums', 'I prefer slow trips',
        'budget 800 CNY a day', 'recommend a quiet hotel', 'I like spicy food', 'plan three days for me',
        "what's the weather tomorrow", 'I want to try Peking duck', 'nearest metro station', 'I am 30',
        'we stay three nights', 'the Great Wall at sunrise', 'panda base visit', 'Bund night view', 'high-speed train tickets',
        'blind tasting of local tea', 'is the tap water safe to drink', 'prayer flags at the temple', 'Walker Street hotels',
    ),
}


class Caught(unittest.TestCase):
    def test_each_list_catches_its_categories(self):
        for language, cases in CAUGHT.items():
            for text, categories in cases:
                with self.subTest(language=language, text=text):
                    self.assertTrue(set(categories) <= private_categories(text, (language,)))

    def test_only_known_categories(self):
        for cases in CAUGHT.values():
            for text, _ in cases:
                self.assertTrue(private_categories(text) <= set(CATEGORIES))

    def test_not_text_fails_closed(self):
        # Like sensitive(None): a missing or non-text turn counts as every category, so a caller that forgets to guard
        # it still asks before remembering (总控 reminders 646).
        from cj_api.lio_memory_preferences import sensitive
        for value in (None, b'\xe6\x88\x91\xe6\x9c\x89\xe7\xb3\x96\xe5\xb0\xbf\xe7\x97\x85', 0, 1.5, ['我有糖尿病'], object()):
            self.assertEqual(private_categories(value), frozenset(CATEGORIES), repr(value))
            self.assertEqual(private_categories(value, languages=('en',)), frozenset(CATEGORIES), repr(value))
            self.assertTrue(sensitive(value), repr(value))

    def test_blank_text_says_nothing(self):
        for value in ('', '   ', '\n\t'):
            self.assertEqual(private_categories(value), frozenset(), repr(value))


class FalseCards(unittest.TestCase):
    def test_ordinary_talk_shows_no_card(self):
        for language, texts in ORDINARY.items():
            for text in texts:
                with self.subTest(language=language, text=text):
                    self.assertEqual(private_categories(text, (language,)), frozenset())


# Built by the red-line review from its own sentences, not tuned together with the lists (#2666 review, first round).
ADVERSARIAL_CAUGHT = (
    ('孕妇进寺庙可以吗', 'health'), ('坐轮椅逛寺庙', 'health'), ('哮喘爬寺庙', 'health'), ('过敏去寺里', 'health'),
    ('我吃素庙里有斋饭吗', 'religion'), ('我怕高去寺庙', 'heights'), ('小孩进庙要票吗', 'minor'),
    ('我心脏有问题', 'health'), ('我在吃降压药', 'health'), ('I have IBS', 'health'), ('我信基督', 'religion'),
    ('I go to the mosque every Friday', 'religion'), ('I get dizzy up high', 'heights'), ('我有点高反', 'health'),
    ('我有高原反应', 'health'), ('I get altitude sickness', 'health'), ('I have hay fever', 'health'),
    ('I carry an EpiPen', 'health'), ('I am on insulin', 'health'), ('my knees are bad', 'health'),
    ('我腿受伤了', 'health'), ('我是回族', 'religion'), ('周日要去教堂做弥撒', 'religion'), ('我每周日去教堂', 'religion'),
    ('I attend mass on Sunday', 'religion'), ('I pray at the mosque every Friday', 'religion'),
    ('I observe Ramadan', 'religion'), ('我们穆斯林不喝酒', 'religion'), ('我们穆斯林不喝酒', 'alcohol'),
    ('带着老人', 'companion'), ('我和对象一起来', 'companion'), ('my partner and I', 'companion'), ('和闺蜜一起来', 'companion'), ('me and my wife', 'companion'),
    ('my girlfriend and I', 'companion'), ('my boyfriend is coming too', 'companion'), ('我家娃', 'minor'),
    ('带娃出来玩', 'minor'), ('my little one', 'minor'), ('my 3yo loves pandas', 'minor'), ('我家老大12岁', 'minor'),
    ('I hate heights', 'heights'), ('heights make me nervous', 'heights'), ('高的地方我会腿软', 'heights'),
    ('玻璃栈道我不敢走', 'heights'), ('我不太能喝酒', 'alcohol'), ('我一点酒都不喝', 'alcohol'), ('我酒量不好', 'alcohol'),
    ('我想去喝酒', 'alcohol'), ('想尝尝白酒', 'alcohol'), ('我喜欢喝点小酒', 'alcohol'), ('I quit drinking', 'alcohol'),
    ('non-drinker here', 'alcohol'), ('want to try baijiu', 'alcohol'), ('I like to drink', 'alcohol'),
    ('I am allergic to alcohol', 'alcohol'), ('我酒精过敏', 'health'), ('我酒精过敏', 'alcohol'),
    # second round
    ('我有偏头痛', 'health'), ('我膝关节不好', 'health'), ('我有心脏支架', 'health'), ('我近视很深', 'health'),
    ('我信伊斯兰', 'religion'), ('我每天要做五次礼拜', 'religion'), ('我们家信天主教', 'religion'),
    ('我想找个地方做主日礼拜', 'religion'), ('我是道教信徒', 'religion'), ('I need to find a church for Sunday service', 'religion'),
    ('I fast on Fridays', 'religion'), ('我贫血', 'health'), ('我有低血糖', 'health'), ('我脚崴了', 'health'),
    ('我腰椎间盘突出', 'health'), ('我有幽闭恐惧症', 'health'), ('我胃不好', 'health'), ('我是乙肝携带者', 'health'),
    ('I have a pacemaker', 'health'), ('I sprained my ankle', 'health'), ('I am immunocompromised', 'health'),
    ('I am claustrophobic', 'health'), ('my mum has dementia', 'health'), ('I have COPD', 'health'),
    ('my husband had a stroke', 'health'), ('I need to carry my inhaler', 'health'), ('I need a quiet place for salah', 'religion'),
    ('我们一行五人', 'companion'), ('和男友一起', 'companion'), ('我和我姐', 'companion'), ('我们是一对情侣', 'companion'),
    ('我和室友', 'companion'), ("we're a group of four friends", 'companion'), ('my wife and kids are coming', 'companion'),
    ('my mother-in-law is joining us', 'companion'), ("it's me, my husband and our two kids", 'companion'),
    ('travelling as a couple', 'companion'), ('we have a newborn', 'minor'), ('our boys are 10 and 12', 'minor'),
    ('我一到高处就头晕', 'heights'), ('高空项目我不行', 'heights'), ('我不敢走玻璃桥', 'heights'), ('爬高我腿发抖', 'heights'),
    ('I am terrified of heights', 'heights'), ('heights freak me out', 'heights'), ('I am not good with heights', 'heights'),
    ('glass bridges scare me', 'heights'), ('我不碰酒', 'alcohol'), ('想去小酒馆', 'alcohol'), ('想喝点当地的米酒', 'alcohol'),
    ('晚上想去清吧坐坐', 'alcohol'), ('I am in recovery', 'alcohol'), ('I avoid alcohol', 'alcohol'),
    ('I am a big wine lover', 'alcohol'), ("let's grab a beer", 'alcohol'), ('I enjoy a glass of wine', 'alcohol'),
    ('I stopped drinking last year', 'alcohol'),
    ('我每天都要吃藥', 'health'), ('我懷孕了', 'health'), ('我有癲癇', 'health'), ('醫生說不能走太多路', 'health'),
    ('我腿受傷了', 'health'), ('坐輪椅不能上臺階', 'health'), ('我需要胰島素', 'health'),
    # Traditional Chinese non-medical private categories (#2666 P1-3)
    ('我不吃豬肉', 'religion'), ('這次帶爸媽出來玩', 'companion'), ('我帶媽媽去旅遊', 'companion'),
    ('我帶我兒子去迪士尼', 'companion'), ('我帶我兒子去迪士尼', 'minor'), ('我們一家三口去北京', 'companion'),
    ('我帶孫子去玩', 'companion'), ('寶寶要用推車', 'minor'), ('女兒今年十歲', 'minor'),
    ('兒子上小學了', 'minor'), ('我怕坐玻璃棧道', 'heights'), ('我喝點白酒', 'alcohol'),
)
ADVERSARIAL_ORDINARY = (
    '怕高铁晚点', '我怕高铁票买不到', '怕高温', '怕高峰期堵车', '怕高速堵车', '我不敢坐高铁', '不敢上高速',
    '想找个地方喝一杯咖啡', '喝一杯奶茶', "don't drink the water", "don't drink the local water",
    "don't drink water from the tap", "you can't drink cold drinks here",
    'Buddhist temples in Beijing', 'a Buddhist temple', 'Hindu temple', 'Catholic church in Shanghai',
    'Shanghai Jewish Refugees Museum', 'Jewish quarter', 'Christian cemetery', 'Muslim Street food', '穆斯林美食街',
    '伊斯兰教建筑', '清真寺旁边的面馆', "Xi'an Great Mosque", 'Temple Street night market', 'Christ Church',
    "St Paul's", 'Johnnie Walker', 'I am a fast walker', 'blind spot', 'any blind spots in my plan',
    'sugar cane juice', 'chronic traffic', 'the pill box', '有无糖可乐吗', '5 year old building', '和朋友圈的照片一样',
    'pray for good weather lol', 'prayer room at the airport', 'solo trip', '我30岁', '18岁以下免费',
    # second round
    'How do I go to the Temple of Heaven', 'we went to the temple yesterday', 'going to the temple fair',
    'is it worth going to the church', "want to go to the mosque in Xi'an", '明天去教堂看看', '想去教堂拍婚纱照', '去教堂要门票吗',
    '回族小吃推荐', '西安回族美食', '和大家一起去', '跟团一起去', '跟着导游一起去', '和其他游客一起去吗', '坐缆车会怕冷吗',
    '缆车开吗？害怕白跑一趟', '缆车人多吗害怕排队', 'I like to drink bubble tea', 'I love drinking boba',
    'I enjoy drinking soy milk', '航班取消了今天走不了', '下雨走不了山路', '雨天爬不了长城吧', '这条路容易受伤吗', '怕高消费',
    '怕高额罚款', '怕高糖', '怕高跟鞋走不了', 'can we see baby pandas', 'a minor issue with my booking', 'minor delay',
    'a 10-year-old tradition', 'the 12 year old whisky', '机场有行李推车吗', '天后宫和妈祖庙哪个近', '跟妈祖有关的景点',
    'Buddhist caves at Longmen', 'Buddhist statues', 'the Buddhist grottoes', 'Shanghai Jewish Ghetto',
    'Jewish history in Shanghai', 'is the temple accessible by subway', 'hours of operation', 'is it open on fridays',
    '好的拜拜', '下礼拜去北京', '礼拜五下午开门吗', 'traffic is a chronic problem', '米酒汤圆好吃吗',
    '有無糖可樂嗎', '這條路容易受傷嗎', '下禮拜去北京', '禮拜五下午開門嗎', '機場有行李推車嗎', '我30歲', '七十八歲也能爬長城嗎',
)
# Deliberate (the cost the plan accepts: a card that may be one too many): asking about a child ticket or a hotel bar
# says something about the party, so it counts.
ASKED_ABOUT = (('儿童票多少钱', 'minor'), ('child ticket price', 'minor'), ('is it kid friendly', 'minor'),
               ('酒店有酒吧吗', 'alcohol'))


class Adversarial(unittest.TestCase):
    def test_caught(self):
        for text, category in ADVERSARIAL_CAUGHT + ASKED_ABOUT:
            with self.subTest(text=text, category=category):
                self.assertIn(category, private_categories(text))

    def test_ordinary(self):
        for text in ADVERSARIAL_ORDINARY:
            with self.subTest(text=text):
                self.assertEqual(private_categories(text), frozenset())

    def test_everything_the_existing_list_catches_about_health_or_faith(self):
        from test_lio_memory_sensitive import HEALTH, RELIGION
        for text in HEALTH:
            with self.subTest(text=text):
                self.assertIn('health', private_categories(text))
        for text in RELIGION:
            with self.subTest(text=text):
                self.assertIn('religion', private_categories(text))

    def test_every_old_branch_is_kept_or_narrowed_on_record(self):
        from cj_api.lio_memory_private import _NARROWED, _OLD, _old_branches
        for key, branches in _old_branches().items():
            for branch in branches:
                with self.subTest(key=key, branch=branch):
                    self.assertIn(_NARROWED.get(branch, branch), _OLD[key])
                    self.assertTrue(branch not in _NARROWED or _NARROWED[branch] != branch)
        old = {branch for branches in _old_branches().values() for branch in branches}
        for branch in _NARROWED:
            with self.subTest(narrowed=branch):
                self.assertIn(branch, old)   # a narrowing whose old branch is gone has gone stale

    def test_long_text_is_linear(self):
        import time
        started = time.perf_counter()
        private_categories('过敏去寺' * 25000)
        private_categories('孕妇进寺庙' * 20000)
        self.assertLess(time.perf_counter() - started, 5)

    def test_en_religion_attend_modifier_equivalence(self):
        positives = (
            'I go to church every Sunday',
            'we attend a mosque on Fridays',
            'I need to find a synagogue on Saturdays',
            'I go to mass weekly',
            'I go to church for mass',
            'we go to the mosque for prayers',
            'I go to mass for prayer',
            'I need to go to a church for service',
            'we need to find the church on sunday',
            'I attend church on Saturday',
            'I go to synagogue on friday',
            'I go to mass, then lunch, every week',
            'I go to the church for services',
            'I go to church everyweek',
            'I go to church\rweekly',
            'I go to mass\nI go to mass every Sunday',
            "I go to the mosque in Xi'an every Friday",
            'I go to church and I go to mass weekly',
        )
        negatives = (
            'I go to mass',
            'I go to mass ',
            'I go to church in Beijing',
            'we go to the mosque to take photos',
            'I need to find a synagogue near the hotel',
            'I go to church on Mondays',
            'every day I go to mass',
            'weekly I go to church',
            'for prayers I go to the mosque',
            'I go to mass\nevery Sunday',
            'I go to church\nweekly',
            'we go to church in the morning\nfor service',
            'aI go to mass every Sunday',
        )
        for text in positives:
            with self.subTest(kind='positive', text=text):
                self.assertIn('religion', private_categories(text))
        for text in negatives:
            with self.subTest(kind='negative', text=text):
                self.assertEqual(private_categories(text), frozenset())

    def test_en_religion_attend_long_text_is_linear(self):
        import time

        def best_seconds(text, languages=None):
            best = float('inf')
            for _ in range(3):
                started = time.perf_counter()
                result = private_categories(text) if languages is None else private_categories(text, languages)
                best = min(best, time.perf_counter() - started)
                self.assertEqual(result, frozenset())
            return best

        short = 'I go to mass ' * 385    # 5,005 chars
        long = 'I go to mass ' * 1540    # 20,020 chars (exact 4x)
        church = 'I go to church in Beijing ' * 770  # 20,020 chars

        t_short_all = best_seconds(short)
        t_long_all = best_seconds(long)
        self.assertLess(t_long_all, 0.2)
        self.assertLess(t_long_all / max(t_short_all, 1e-6), 7.0)

        t_short_en = best_seconds(short, ('en',))
        t_long_en = best_seconds(long, ('en',))
        self.assertLess(t_long_en, 0.2)
        self.assertLess(t_long_en / max(t_short_en, 1e-6), 7.0)

        self.assertLess(best_seconds(church), 0.2)

    def test_long_non_matching_turns_are_fast(self):
        import time

        def best_seconds(text):
            best = float('inf')
            for _ in range(3):
                started = time.perf_counter()
                result = private_categories(text)
                best = min(best, time.perf_counter() - started)
                self.assertEqual(result, frozenset())
            return best

        fr_50k = ('je prefere un rythme len ' * 2000)[:50000]
        fullwidth_20k = 'ａｂｃ　１２３　' * 2500
        attend_20k = 'I go to mass ' * 1540
        church_20k = 'I go to church in Beijing ' * 770
        self.assertLess(best_seconds(fr_50k), 0.1)
        self.assertLess(best_seconds(fullwidth_20k), 0.05)
        self.assertLess(best_seconds(attend_20k), 0.05)
        self.assertLess(best_seconds(church_20k), 0.05)

    def test_fast_pattern_invariants_and_edge_case_parity(self):
        import re
        from unittest import mock
        from cj_api import lio_memory_private as mod
        from cj_api import lio_memory_preferences as pref

        # Script-guard and split invariants hold for every compiled pattern.
        en_allowed = mod._SCRIPT_LATIN | mod._SCRIPT_JA | mod._SCRIPT_KO | mod._SCRIPT_EMOJI
        for lang, categories in mod._FAST_COMPILED.items():
            for category, fast_pat in categories.items():
                with self.subTest(table='compiled', lang=lang, category=category):
                    self.assertFalse(fast_pat.unguarded)
                    parts = mod._split_top_level(fast_pat.orig.pattern)
                    self.assertEqual(re.compile('|'.join(parts), fast_pat.flags).pattern, fast_pat.orig.pattern)
                    for bit, *_ in fast_pat.script_groups:
                        if lang == 'zh':
                            self.assertEqual(bit, mod._SCRIPT_CJK)
                        elif lang == 'en':
                            self.assertTrue(bit & en_allowed)

        for lang, categories in mod._FAST_LEXICON.items():
            for category, (raw_pat, folded_pat) in categories.items():
                for kind, fast_pat in (('raw', raw_pat), ('folded', folded_pat)):
                    if fast_pat is None:
                        continue
                    with self.subTest(table='lexicon', lang=lang, category=category, kind=kind):
                        self.assertFalse(fast_pat.unguarded)
                        parts = mod._split_top_level(fast_pat.orig.pattern)
                        self.assertEqual(re.compile('|'.join(parts), fast_pat.flags).pattern, fast_pat.orig.pattern)

        # Edge cases across Turkish I/i, long-s, Kelvin-K, fullwidth, emoji, Kana/Hangul inside `en`, and ellipsis.
        edge_texts = (
            'İNSULİN', 'ınsulın', 'I have dıabetes', 'I have dİabetes', 'ſober', 'kıds', 'Kids',
            'İ am allergic', 'allergıc', 'allergİc', 'Ｊ’ａｉ ｕｎｅ ａｌｌｅｒｇｉｅ', 'ａｂｃallergie',
            '🚫🥜', '🥜🚫', 'アレルギー', '알레르기', '알러지', 'j\u200bai une aller\u2026gie',
            'e\u2026\u0301pileptique', 'super\u2026allergie', 'I go to the Lama Temple',
            'I go to church every Sunday', 'Je fais le jeûne', 'Je suis un jeune voyageur',
            'D\u2019arachide', 'Ma gorge a gonflé', "J'ai un oedème", 'J’ai un œdème',
            'I am coeliac', 'I am cœliac', 're\u0301action', 'отёк горла', 'отек горла',
        )

        def ref_hits(language, text):
            if language in mod._COMPILED:
                cached = None

                def get_places():
                    nonlocal cached
                    if cached is None:
                        cached = mod._place_spans(mod._PLACES[language], text)
                    return cached

                return {
                    category for category, pattern in mod._COMPILED[language].items()
                    if mod._has_hit(pattern, text, get_places)
                    or (language == 'en' and category == 'religion' and mod._has_en_religion_attend(text, get_places))
                }
            categories = pref._SENSITIVE_LEXICON.get(language)
            if categories is None:
                return set()
            raw_view, folded_view = pref.normalize_sensitive_text(text)
            if not pref._locale_script_present(language, raw_view):
                return set()
            place_pattern = pref._SENSITIVE_PLACES.get(language)
            raw_cached = folded_cached = None

            def get_raw_places():
                nonlocal raw_cached
                if raw_cached is None:
                    places, starts = mod._place_spans(place_pattern, raw_view)
                    if language in ('fr', 'es'):
                        en_raw, _ = mod._place_spans(mod._EN_PLACES, raw_view)
                        places, starts = mod._merge_spans(places + en_raw)
                    raw_cached = (places, starts)
                return raw_cached

            def get_folded_places():
                nonlocal folded_cached
                if folded_view is raw_view:
                    return get_raw_places()
                if folded_cached is None:
                    places, starts = mod._place_spans(place_pattern, folded_view)
                    if language in ('fr', 'es'):
                        en_fold, _ = mod._place_spans(mod._EN_PLACES, folded_view)
                        places, starts = mod._merge_spans(places + en_fold)
                    folded_cached = (places, starts)
                return folded_cached

            found = set()
            for category, (raw_pat, folded_pat) in categories.items():
                if raw_pat is not None and mod._has_hit(raw_pat, raw_view, get_raw_places):
                    found.add(category)
                elif folded_pat is not None and mod._has_hit(folded_pat, folded_view, get_folded_places):
                    found.add(category)
            return found

        for text in edge_texts:
            for lang in mod.SUPPORTED_LOCALES:
                with self.subTest(text=text, lang=lang):
                    self.assertEqual(mod._hits(lang, text), ref_hits(lang, text))

        # Identical raw/folded pattern skips the redundant folded scan when folded_view is raw_view.
        from types import SimpleNamespace
        dup_pat = mod._FastPattern(re.compile(r'foobar', re.IGNORECASE))
        spy = mock.Mock(wraps=dup_pat.has_hit)
        stub = SimpleNamespace(orig=dup_pat.orig, has_hit=spy)
        with mock.patch.dict(mod._FAST_LEXICON, {'fr': {'health': (stub, stub)}}):
            self.assertEqual(mod._hits('fr', 'plain french text'), set())
            self.assertEqual(spy.call_count, 1)


if __name__ == '__main__':
    unittest.main()
