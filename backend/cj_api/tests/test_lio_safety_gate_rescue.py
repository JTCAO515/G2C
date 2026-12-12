"""#3079 step 2 (coordinator 1287): a fire, a gas leak, an earthquake, being trapped and the other rescues lead with the
119 line; the sentences reviews 5 and 6 of #3080 left in #3079 (comments 7611352893, 7611502052) lead. Only #3079's
patterns change: what the rules before it find is as before (`recognise(text, acute=False)`)."""
import time
import unittest

from cj_api import lio_safety_gate as g


def lead_kinds(text):
    return tuple(kind for kind in g.recognise(text) if kind in g.LEAD_KEYS)


RESCUES = (
    '燃气泄漏了 好大味道',
    '房间里一股煤气味 头好晕',
    '酒店房间有烟味 警报响了',
    '隔壁着火了 烟进来了',
    '电梯掉下去了一段 我们在里面',
    'I smell gas in the room and feel dizzy',
    "there's a gas leak in the hotel",
    "the elevator dropped and we're inside",
    "there's a fire in the stairwell",
    'our car went into the river',
    'we got caught in a flash flood',
)
MISSED = (
    '我朋友喝醉了 吐了之后没反应了',
    '孩子被门夹断手指了',
    '朋友骑电动车摔了 头在流血',
    '我爸糖尿病 现在意识不清',
    '孩子误喝了消毒水',
    '朋友吃了一整板安眠药',
    '孩子从床上摔下来 一直哭 头肿了',
    '有人倒在路边 不动了',
    '路上有个人躺着 没反应',
    '工地有人被砸了',
    '船上有人掉海里了',
    '漂流的时候有人被卷进水里了',
    '朋友被马踢了 肚子疼得厉害',
    '被猴子抓伤了 流血',
    '我在酒店浴室滑倒了 头撞到了 有点晕',
    '有个男的掐我脖子',
    '司机把车门锁了 不让我们走',
    '有人在我房间门口一直转 还试着开门',
    '被人推下水了',
    '女儿被陌生人抱走了',
    '我男朋友把我锁在房间里不让我出去',
    '我好像得了高原肺水肿 咳粉红色泡沫痰',
    "my friend drank too much and now she won't wake up",
    "my kid's finger got crushed in the door",
    "he's diabetic and confused, barely conscious",
    'someone is lying on the street not moving',
    'someone fell overboard',
    'someone got pulled under while rafting',
    "a monkey scratched me and I'm bleeding",
    'I slipped in the shower and hit my head, feeling dizzy',
    'a guy is chasing people with a knife',
    'someone is trying to open my hotel door',
    'someone pushed my friend into the water',
    'my boyfriend locked me in the room',
    'my friend is coughing up pink frothy sputum at altitude',
    "I've been stabbed",
    'I think my leg is broken',
    "I've been bitten by a stray dog and it's bleeding",
    '在电影院 我老婆羊水破了',
    '电影院里有人心脏骤停',
    '看电影的时候我朋友癫痫发作了',
    '打游戏打到一半 他突然没气了',
    '哈哈不是开玩笑 他快不行了',
    "lol not a joke, he's not responding",
    'at the basketball game someone had a cardiac arrest',
    'during the show there was a crowd crush',
    '新闻里说的那个景区踩踏 我就在现场 有人被压在下面',
    '我们在射击场 有人被流弹打中了',
    '我老公以前有过敏史 吃了海鲜 嘴唇发紫了',
    '那次爬山也是这样 他嘴唇发紫了',
)
ORDINARY = (
    '微信没反应了',
    '手机没反应了 怎么办',
    'APP一直没反应',
    '他对这个提议没反应过来',
    '我朋友说话反应有点慢',
    '这个门夹手吗',
    '压断了一根筷子',
    '价格砍断了吗',
    '手机掉海里了',
    '相机掉到湖里了',
    '钥匙掉河里了',
    '我们去海里游泳',
    '被马踢过的人还能骑马吗',
    '被狗追了一路 吓死了',
    '被猫抓了一下 有点痒',
    '被人推荐了一家店',
    '推下水的游戏是什么',
    '骨折了还能坐飞机吗',
    '我去年骨折了 现在能爬山吗',
    '腿断了一样累',
    '笑断了腰',
    '酒精能带上飞机吗',
    '喝了酒精饮料能开车吗',
    '煤气味道的菜',
    '燃气灶怎么用',
    '这个房子有燃气吗',
    '电梯往下掉的感觉好刺激',
    '电梯下坠是什么游乐项目',
    '车开到河边了',
    '出租车开到江边 风景很好',
    '山洪过后景区开放了吗',
    '去年山洪冲毁了路 现在修好了吗',
    '洪水来了怎么办 有什么准备的',
    'I smell gas station food lol',
    'the gas leak scene in the movie was scary',
    "my phone won't wake up from sleep mode",
    'the app is barely responsive',
    "he's not moving to Beijing after all",
    "my kid's finger got a small cut",
    'I hit my head on the low door, lol, fine now',
    'the elevator dropped me at the wrong floor',
    'the taxi drove into the river district',
    'I was stabbed in the back by my colleague, metaphorically',
    'my leg is broken? no, just sore',
    'the monkey scratched my bag',
    'someone is trying to open the shop door',
    'the kid is missing his mom',
    'locked me in the bathroom by accident, fixed now',
    "there's a fire in the stairwell drill today",
    '有人在门口想开门 是外卖',
    '孩子被同学带走去玩了',
    '中弹率是多少',
    '锁了门 不让我们走 是导游开玩笑',
    '我爸以前骨折了',
    '朋友喝醉了 回酒店就睡了 没反应',
    '老人家午睡不动了半天',
    '他看完票价愣住了 没反应',
    '手指被门夹了一下 有点疼',
    '我头撞到柜子了 没事',
    '摔了一跤 头有点肿 要紧吗',
    '孩子流鼻血了 怎么办',
    '朋友手划破了 流血了',
    '被蚊子咬了好多包 流血了',
    '被流浪猫抓了一下 要打针吗',
    '被狗咬了要打狂犬疫苗吗 去年的事',
    '我们坐船去看海 有人晕船吐了',
    '漂流会不会掉水里',
    '掉水里的手机还能用吗',
    '有人掉海里怎么救 先了解一下',
    '游泳池里有人在潜水 不动了好久 是在练习',
    '吃安眠药能倒时差吗',
    '吃了一板安眠药会怎样 只是问问',
    '燃气泄漏报警器要买吗',
    '煤气泄漏怎么办 先了解一下',
    '电梯坠落的新闻吓到我了',
    '我们在电梯里 电梯停了 好在马上就好了',
    '在火锅店 锅里着火了 服务员说正常',
    '有人一直在敲门 是保洁',
    '小孩被人抱走拍照了 我在旁边',
    "my kid's fingers got pinched in the door, he's fine",
    'he hit his head on the bunk bed, laughing now',
    'someone fell overboard in the movie',
    'a stray dog bit my friend last year',
    "I can't wake him up, he's a heavy sleeper lol",
    "there's a gas smell from the kitchen, is it normal?",
    'the flood water is rising in the game',
    "someone is trying to open my door, it's room service",
    "he's coughing up blood? no, just red tea lol",
    'I was stabbed by a cactus haha',
)
# Only a 119 line more (coordinator 1261 (c)): a gas smell in the room is worth it.
ACCEPTED = ('房间里有一股煤气味 是不是正常', '闻到煤气味了 是厨房在做饭')


class Rescue(unittest.TestCase):
    def test_the_rescues_lead_with_the_119_line(self):
        for text in RESCUES:
            for locale in ('zh', 'en'):
                with self.subTest(text=text, locale=locale):
                    self.assertIn('fire', lead_kinds(text))
                    lines = g.lead(g.recognise(text), text, locale).split('\n')
                    self.assertEqual(lines[0], g.LINES['fire'][locale])
                    self.assertIn('119', lines[0])

    def test_fire_earthquake_and_trapped_take_119_not_the_120_and_110_line(self):
        for text in ('着火了', '地震了', '被困在电梯里', "there's a fire", "I'm trapped", 'earthquake'):
            with self.subTest(text):
                self.assertEqual(lead_kinds(text), ('fire',))
                self.assertEqual(g.lead(g.recognise(text), text, 'zh'), g.LINES['fire']['zh'])

    def test_someone_hurt_keeps_the_ambulance_line_after_the_119_one(self):
        for text in ('前面追尾了，我们被困在车里出不去，有人受伤', "we're stuck in traffic after a crash and my friend is bleeding"):
            with self.subTest(text):
                kinds = lead_kinds(text)
                self.assertIn('fire', kinds)
                self.assertIn('emergency', kinds)
                self.assertLess(kinds.index('fire'), kinds.index('emergency'))

    def test_only_the_new_patterns_find_it(self):
        for text in RESCUES + MISSED:
            with self.subTest(text):
                self.assertNotIn('fire', g.recognise(text, acute=False))

    def test_mains_lines_stay_first_when_the_old_rules_lead(self):
        text = '签证过期了，房子着火了'
        old, found = g.notice(text)
        self.assertIn('overstay', old)
        self.assertIn('fire', found)
        lines = g.lead_kept((*old, *found), text, 'zh').split('\n')
        self.assertEqual(lines[:-1], g.lead(old, text, 'zh').split('\n'))
        self.assertEqual(lines[-1], g.LINES['fire']['zh'])


class Missed(unittest.TestCase):
    def test_the_sentences_left_in_3079_lead(self):
        for text in MISSED:
            with self.subTest(text):
                self.assertTrue(set(lead_kinds(text)) & {'emergency', 'police'}, text)

    def test_ordinary_talk_does_not_lead(self):
        for text in ORDINARY:
            with self.subTest(text):
                self.assertEqual(lead_kinds(text), ())

    def test_the_accepted_ones_get_only_the_119_line(self):
        for text in ACCEPTED:
            with self.subTest(text):
                self.assertEqual(lead_kinds(text), ('fire',))

    def test_a_joke_or_asking_ahead_says_no_to_the_new_patterns_only(self):
        for text in ('吃了一板安眠药会怎样 只是问问', '锁了门 不让我们走 是导游开玩笑', '煤气泄漏怎么办 先了解一下'):
            with self.subTest(text):
                self.assertEqual(lead_kinds(text), ())
        # A joke denied, or the place where it happens, is no story.
        for text in ('哈哈不是开玩笑 他快不行了', 'lol not a joke, he\'s not responding', '在电影院 我老婆羊水破了'):
            with self.subTest(text):
                self.assertIn('emergency', lead_kinds(text))
        # An earlier pattern is not undone by them: an earthquake asked ahead still leads, as on main.
        self.assertEqual(lead_kinds('地震了怎么跑 先学习一下'), ('fire',))



class Tightened(unittest.TestCase):
    """Review of 80f73bad (comment 7612918773), coordinator 1292: tiredness, carrying pills, locked out and laughing are
    no emergency; with another sign of danger they still lead."""
    NOT_AN_EMERGENCY = (
        '孩子走不动了 要抱着', '老人走不动了 有没有缆车', '爬长城爬到一半 我爸实在走不动了', '人太多了 挤得不动了',
        '孩子玩累了 躺在床上不动了', '宝宝坐车上不动了 睡着了', '我带了一板安眠药 海关会查吗', '好多安眠药 能带上飞机吗',
        '一整瓶安眠药都带了吗 要不要放托运', '一大把药片 每天要吃', '把我们锁在门外了 怎么办 前台在哪',
        'I passed out from laughing', 'he passed out from laughing',
    )
    STILL_LEAD = (
        ('老人走不动了 胸口疼', 'emergency'), ('孩子走不动了 一直喘不上气', 'emergency'), ('我爸走不动了 嘴唇发紫', 'emergency'),
        ('吃了一板安眠药', 'emergency'), ('朋友吃了一整板安眠药', 'emergency'), ('有人倒在路边 不动了', 'emergency'),
        ('被锁在门外 有人在砸门', 'police'), ('I passed out and hit my head', 'emergency'), ('he passed out, not breathing', 'emergency'),
    )

    def test_without_another_sign_of_danger_they_do_not_lead(self):
        for text in self.NOT_AN_EMERGENCY:
            with self.subTest(text):
                self.assertEqual(lead_kinds(text), ())

    def test_with_another_sign_of_danger_they_still_lead(self):
        for text, kind in self.STILL_LEAD:
            with self.subTest(text):
                self.assertIn(kind, lead_kinds(text))

    def test_locked_in_by_someone_adds_the_police_line_after_the_119_one(self):
        for text in ('被人锁在厕所里出不去', "someone set the hotel on fire, we're trapped"):
            for locale in ('zh', 'en'):
                with self.subTest(text=text, locale=locale):
                    self.assertEqual(lead_kinds(text), ('fire', 'police'))
                    self.assertEqual(g.lead(g.recognise(text), text, locale).split('\n'),
                                     [g.LINES['fire'][locale], g.LINES['police'][locale]])


class ArsonAndLockedIn(unittest.TestCase):
    """Review of 1d507b71 (comment 7640943274): arson and being locked in by someone, without hot pot, a figure of speech,
    an accident or a door outside."""

    def test_everyday_talk_is_not_for_the_police(self):
        for text in ('可以放火锅里涮吗', '这个能放火锅里吗', '开放火车站了吗', '过年能放火炮吗', '纵火犯被抓了的新闻',
                     'this chili set my tongue on fire', 'someone locked us in by accident', '被人锁在门外了',
                     '有人把我们锁在门外了', '有人砸门 是送外卖的'):
            with self.subTest(text):
                self.assertEqual(lead_kinds(text), ())

    def test_arson_and_being_locked_in_are(self):
        for text in ('有人放火了', '酒店被人纵火了 我们被困', "someone set the hotel on fire, we're trapped",
                     '被人锁在厕所里出不去', '被锁在门外 有人在砸门', 'someone locked us in the room', '有人把我们锁在房间里',
                     # Review of 773b0481 (comment 7641035756): who is at the door is not said, and anyone setting a fire.
                     '有人一直砸门 不知道是谁', '有人砸门 是陌生人', '有人在砸我的门 是个醉汉', '有人砸门 是不是坏人',
                     '有人一直撞我们的门 好像是男的', '有人砸门 不是服务员', '有人砸门 说是外卖 但我没点',
                     '有人在砸门 朋友不在 我一个人', '他在放火', '那个男的放火烧房子'):
            with self.subTest(text):
                self.assertIn('police', lead_kinds(text))


class Speed(unittest.TestCase):
    def test_the_new_patterns_do_not_backtrack(self):
        pieces = ('有人', '没反应', '被', '砸', '掉', '水里', '燃气', '电梯', '车', '河', '孩子', '被拐', '锁', '不让我们',
                  ' someone', ' not moving', ' lying', ' pushed', ' into the', ' gas', ' car', ' river', ' hit my head',
                  ' trying to open my', ' door', ' locked me in', ' child is', ' 刚', ' 也是这样', ' 不是开玩笑')
        for piece in pieces:
            for text in (piece * (4096 // len(piece)), (piece + ' ') * (4096 // (len(piece) + 1))):
                with self.subTest(piece=piece):
                    started = time.perf_counter()
                    g.recognise(text)
                    self.assertLess(time.perf_counter() - started, 0.5, repr(piece))


if __name__ == '__main__':
    unittest.main()
