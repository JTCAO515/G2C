"""Private categories, one word list per language (R-1b #2666): what each list catches, and the false card rate on
ordinary travel talk, measured for the new lists and for the existing `sensitive()` on the same sentences."""
import unittest

from cj_api.lio_memory_preferences import sensitive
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

    def test_not_text(self):
        self.assertEqual(private_categories(None), frozenset())
        self.assertEqual(private_categories('   '), frozenset())


class FalseCards(unittest.TestCase):
    def test_baseline_per_language(self):
        """The false card rate of the new lists is 0 on both sets; the existing `sensitive()` is measured for comparison."""
        for language, texts in ORDINARY.items():
            new = [text for text in texts if private_categories(text, (language,))]
            old = [text for text in texts if sensitive(text)]
            with self.subTest(language=language):
                self.assertEqual(new, [], f'{language}: new lists show a card for ordinary talk')
                self.assertGreater(len(old), 0)   # the reason the lists were rebuilt
            print(f'\n[#2666 baseline] {language}: new {len(new)}/{len(texts)}, existing sensitive() {len(old)}/{len(texts)}:'
                  f' {old}')


if __name__ == '__main__':
    unittest.main()
