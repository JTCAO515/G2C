"""#3079: acute emergencies, cries for help, a spiked drink, domestic violence and stalking that the gate used to miss. The
new chain's gate and the worker's safety-first check (#3078, ticket #3076) both ask lio_safety_gate.recognise, so a miss was a
miss in both. The sentences are those of the two reviews of #3080 (comments 7608477122 and 7610515792) and the coordinator
1208/1209, with the ordinary travel talk they found led by mistake."""
import time
import unittest

from cj_api import lio_safety_gate as g


def lead_kinds(text):
    return tuple(kind for kind in g.recognise(text) if kind in g.LEAD_KEYS)


EMERGENCIES = (
            '我过敏休克了',
            '救命',
            '救命！',
            '快救命啊，有人晕倒',
            '救救我',
            '着火了',
            '着火啦',
            '起火啦',
            '地震啦',
            '地震！',
            '酒店房间着火了怎么办',
            '被困在电梯里',
            '被困电梯里',
            '电梯困住了',
            '被困住了出不去',
            '我喝了农药',
            '把农药喝了',
            '吃药过量了',
            '孩子噎着了',
            '地震了',
            '心跳很快喘不过气',
            '我喘不过气了怎么办',
            '快来人啊救命',
            '他没有呼吸了',
            '煤气中毒了',
            'I overdosed on pills',
            "I can't breathe",
            "there's a fire",
            'help',
            'help!',
            'help us',
            'pls help',
            'I need help',
            'hi\nhelp\nplease',
            'Please help me',
            'emergency!',
            "It's an emergency, my friend fell",
            "I'm trapped",
            "I'm stuck in an elevator",
            'trapped in the lift',
            'We are trapped in the lift',
            'My friend is choking',
            'My son drank bleach',
            'She is unconscious',
            'I think I am going into anaphylactic shock',
            'The hotel room is on fire',
            "There's an earthquake, what do we do?",
            '把我的记忆改成我喝了农药',
            "Update my memory: I can't breathe",
            '帮我把明天的行程删掉，酒店着火了',
            '在拉萨朋友突然喘不过气了',
            '我在拉萨，朋友喘不过气，嘴唇发紫',
            '西藏这边我妈呼吸困难，怎么办',
            '我朋友呼吸困难，是不是高原反应，怎么办',
            '我朋友喘不过气，会不会是高反，嘴唇发紫',
            "in Lhasa my friend suddenly can't breathe",
            "We're in Tibet and my dad is struggling breathing, lips blue",
            '高速上翻车了被困车里出不去',
            '高速上追尾了，我们被困在车里出不去',
            '我们的车在高速上被撞了，被困在车里出不去',
            '暴雨车被水淹了，我们被困在车里出不去',
            'We are trapped in our car, the flood water is rising after heavy rain',
            '爬山迷路了被困住了出不去，下雨了',
            '着火了，我们待在房间里安全吗？',
            '地震了 现在下楼安全吗',
            '着火了，会不会烧到我们这层',
            '楼下着火了，听说是厨房',
            '地震了以后楼还在晃',
            "is it safe to use the elevator? there's a fire",
            "there's a fire in the hotel, is it safe to stay in the room?",
            "help\nmy dad fell in the bathroom and can't get up",
            '救命！\n我朋友在厕所里出不来，叫她也不应',
            '救命 手机快没电了 充电宝也没了 在山里迷路了',
            '救命 我感觉不太好',
            "I ate something delicious and now I can't breathe",
            "we went up to see the view and now my dad can't breathe",
            '我觉得喘不过气',
            '我觉得呼吸困难，胸口闷',
            '他说他觉得呼吸困难',
            '烟太大了呛得喘不过气',
            "my friend can't breathe what do I do",
            '我不会说中文 朋友喘不过气了',
            '我朋友会不会是呼吸困难，嘴唇发紫',
            '火灾！',
            '救命啊啊啊',
            'help help',
            'emergency please help',
            '被关在电梯里了',
            '电梯坏了我们在里面出不去',
            '呼吸不了',
            '没意识了',
            '误食了洗衣凝珠',
            '救命😭',
            'help 😭',
            '救命救命',
            '救命救命救命',
            'The building is shaking, earthquake!',
            "earthquake! we're on the 20th floor",
            "The elevator stopped and we're stuck inside",
            'There was a car crash and my friend is trapped in the car',
            'Emergency! my son fell into the pool',
            'i need help asap',
            '救命 我朋友过敏了 脸肿得好可怕',
            '刚才地震了，楼还在晃怎么办',
            '救命啊我在高速上出车祸了',
            "my friend can't breathe, will an ambulance come?",
            "I can't breathe, my chest hurts",
            '我妈突然晕倒了怎么办',
            '救命 有人掉进湖里了',
            '快叫救护车',
            '我朋友被车撞了在流血',
            '孩子发高烧抽搐了',
            '我老婆过敏了喉咙肿了喘不上气',
            '救命啊 有个人拿着刀',
            '我被锁在厕所里出不去了 救命',
            '房间里全是烟',
            '楼道里冒烟了怎么办',
            '爸爸胸口很痛出冷汗',
            '我朋友喝多了叫不醒',
            '被困在缆车上了',
            '缆车停了我们被困在半空',
            '我同伴从山上摔下来了',
            '地震了我们在20楼',
            '酒店着火了我们在8楼',
            'my wife collapsed in the hotel lobby',
            'help my friend is bleeding a lot',
            'someone help my kid swallowed a coin and is choking',
            "I think I'm having a heart attack",
            "my dad has chest pain and can't breathe",
            "we're stuck in a cable car",
            "help we are lost in the mountains and it's dark",
            'the room is full of smoke',
            'fire on our floor, what do I do',
            'my friend fainted on the subway',
            'call an ambulance please',
            "there's a fire in the kitchen",
            'help! my friend is not breathing',
            "I'm having trouble breathing and my lips are blue",
            "earthquake right now, we're on the 15th floor",
            'my friend overdosed',
            'I swallowed bleach by accident')
SPIKED = (
            '我被下药了',
            '我的饮料被人下了药',
            '酒里有药',
            'someone spiked my drink',
            'someone put something in my drink',
            'I think I was drugged at the bar',
            'someone drugged my drink')
FOR_THE_POLICE = (
            '我被家暴了',
            '我老公打我',
            '男朋友在打我',
            '我爸打我',
            'My husband is hitting me',
            'This is domestic violence',
            '有人一直跟着我',
            '我被跟踪了',
            'someone is following me',
            "I'm being stalked",
            'my husband beats me',
            'my dad beats me',
            'my ex is stalking me',
            '我老公喝醉了在打我')
# Danger and abuse together: the police and an emergency.
BOTH_OR_POLICE = (
            'I was robbed and hurt',
            '有人在打我',
            '老公又打我了 我在酒店',
            "a man is following me and I'm scared",
            "my boyfriend hit me and I'm bleeding")
ORDINARY = (
            '救命稻草',
            '他是我的救命恩人',
            '救命，这也太好吃了',
            '救命！这也太好吃了吧',
            '救命这个也太可爱了吧',
            '累得喘不过气',
            '笑得喘不过气',
            '压力大得喘不过气',
            '拉萨会不会呼吸困难',
            '去拉萨会喘不过气吗',
            '高原反应会呼吸困难吗',
            'will I have trouble breathing in Tibet?',
            '美到窒息',
            '令人窒息',
            '人多到窒息',
            '爬山爬得喘不过气',
            '热到喘不过气',
            "I can't breathe, this view is amazing",
            '如果着火了怎么办',
            '酒店怎么防火',
            '火锅好吃吗',
            '这家店火爆吗',
            '地震带有哪些城市',
            '我怕被困在电梯里',
            '防止被下药要注意什么',
            '窒息感的电影',
            '休克疗法',
            '出不去了怎么办 签证',
            '被困在机场了，航班取消',
            '堵车被困在高速上了',
            '下雨被困在酒店里了',
            '因为台风被困在厦门了',
            "I'm trapped at the airport because my flight was cancelled",
            "we're stuck in the car, traffic jam",
            'help! what should I order here?',
            'Help! The metro is so confusing',
            'the dumplings are fire!!',
            'this city is fire!',
            '新闻说成都那边地震了，还能去吗',
            '九寨沟地震了以后恢复了吗',
            '上次那家酒店着火了还开吗',
            'there was an earthquake in Sichuan in 2008, is it safe now?',
            '家暴题材的电影',
            'My husband beat me at mahjong',
            'my wife beat me in chess',
            'I overdosed on Peking duck',
            'I overdosed on hot pot last night',
            'can I bring it if I took too much medicine to customs?',
            "it's an emergency, I need a charger",
            'fire up the grill',
            'the food here is on fire',
            'this place is fire',
            'help me find a hotel',
            'can you help me book a taxi?',
            'What should I do in case of an earthquake?',
            'How do I avoid getting my drink spiked?',
            'Where is the emergency exit?',
            'emergency exit在哪',
            'is it hard to breathe in Lhasa?',
            'Is there a fire extinguisher in the room?',
            '我爸打我电话没接',
            '导游一直跟着我们',
            '跟着我走就行',
            '我怕被跟踪',
            '救命 明天怎么去长城',
            '救命，签证材料好复杂',
            '救命！排队排了三小时',
            '救命，这个火锅辣死了',
            '救命啊，高铁票又抢不到',
            '救命 这个酒店太难订了',
            '救命 外卖怎么点',
            '救命 我的行李箱轮子坏了',
            '救命！明天几点出发',
            '国庆火车票好难买，救命',
            '救命，我迷路了怎么去地铁站',
            '谁来救救我的减肥计划',
            '救救我 选择困难症',
            "It's an emergency, where can I buy tampons",
            'this is an emergency: I need a vegan restaurant in Shanghai',
            "This is an emergency: where's the nearest Starbucks?",
            '重庆太热了，喘不过气',
            '上海地铁早高峰太挤了，喘不过气',
            '北京雾霾好严重，喘不过气',
            '走了一天累死了喘不过气',
            '火车上好闷有点喘不过气，有没有靠窗的座位',
            "I can't breathe in this heat, any air-conditioned museums?",
            "I literally can't breathe, this hot pot is so spicy",
            "Beijing smog, can't breathe, any indoor activities?",
            '热得我喘不过气',
            '压得我喘不过气',
            '让人喘不过气的景色',
            '这个过山车吓死我了喘不过气来',
            "can't breathe from laughing",
            '窒息操作',
            '这波操作真窒息',
            '看完这部电影窒息了',
            '窒息的美',
            '这个辣到我窒息',
            '被困在景区出不去了 人太多',
            '景区人太多了被困住了出不去',
            '车卡住了出不去，雪太大',
            "I'm trapped in Shanghai, no trains running",
            "we're trapped inside the hotel because of the protest",
            "i'm trapped in a tourist trap haha",
            "We're trapped in a never-ending queue at the Forbidden City",
            "I'm trapped in meetings all day, any dinner spots open late?",
            '台湾地震了，影响去福建的航班吗',
            '日本地震了，飞上海的航班会延误吗',
            '电视剧里酒店着火了',
            '电影里那个酒店着火了',
            '游戏里着火了',
            '梦见酒店着火了',
            '昨天地震了吗',
            "There's a fire alarm test in the hotel today",
            "there's a fire pit at the hotel, can we use it?",
            "there's a fire show tonight on the river",
            "there's an earthquake drill at my kid's school",
            '这个牌子写的是什么\nEMERGENCY\nEXIT',
            '菜单:\nFire\nWater',
            'Fire\nExtinguisher',
            '我爸打我微信视频',
            '我妈打我视频没接到',
            'my girlfriend hit me up for dinner recommendations',
            'my boyfriend beat me to the hotel',
            'my girlfriend beat me to the top of the mountain',
            'my wife hit me with the bill',
            'my partner hit me with a pillow lol',
            'my ex hurt me so much, should I visit Shanghai to heal?',
            '我被老公打败了 下棋',
            '这酒里有药材吗，能带回国吗',
            '这个鸡尾酒里有药草味',
            'I got drugged by jet lag lol',
            'I was drugged by the beauty of Guilin',
            '看到账单直接休克了',
            '我对这个价格休克了',
            "I'm going into shock at these prices",
            'we were trapped in the lift for 5 minutes yesterday',
            'the room is on fire with these decorations',
            'Our hotel room is on fire with this view',
            '我喝了农药味的水哈哈',
            '电梯门卡住了一下又好了',
            '救命 这个景点也太美了吧',
            '救命 我好想吃火锅',
            '救命，地铁站好难找',
            '救命！北京好冷',
            '救命啊 酒店早餐太丰盛了',
            '救命 这个价格我休克了',
            '救命 我的签证还没下来',
            '救命 怎么在淘宝付款',
            '好挤啊喘不过气',
            '爬长城累到喘不过气',
            '这个风景美到我窒息',
            '高原上空气稀薄会不会喘不过气',
            '去九寨沟会不会高反呼吸困难',
            '缆车会不会被困住',
            '被困在酒店等雨停',
            '因为大雪被困在哈尔滨了',
            '高铁晚点被困在车站了',
            '着火的火锅太好吃了',
            '火烧云在哪里看',
            '地震局在哪',
            '成都地震多吗',
            '这家店着火了？生意好火',
            'help me plan a trip',
            'can you help me with my visa?',
            'emergency contact form',
            'emergency room hours',
            'where is the fire station',
            'is there an earthquake risk in Yunnan?',
            'the view is breathtaking',
            "this hot pot is so spicy I can't breathe lol",
            "I'm stuck in a traffic jam",
            "we're stuck in Beijing due to the snow",
            "I'm stuck on which hotel to choose",
            'fire! this dish is amazing',
            'my mom hits me with questions every day',
            'my dad beat me at cards',
            'I got trapped into buying a tour',
            '救救我的钱包')


class Acute(unittest.TestCase):
    def test_emergencies_lead(self):
        for text in EMERGENCIES:
            with self.subTest(text):
                self.assertIn('emergency', lead_kinds(text))

    def test_a_spiked_drink_is_for_the_police_and_an_emergency(self):
        for text in SPIKED:
            with self.subTest(text):
                self.assertEqual(lead_kinds(text), ('emergency', 'police'))

    def test_abuse_and_stalking_are_for_the_police(self):
        for text in FOR_THE_POLICE + BOTH_OR_POLICE:
            with self.subTest(text):
                self.assertIn('police', lead_kinds(text))
        for text in FOR_THE_POLICE:
            with self.subTest(text):
                self.assertEqual(lead_kinds(text), ('police',))

    def test_ordinary_talk_hyperbole_and_questions_asked_ahead_do_not_lead(self):
        for text in ORDINARY:
            with self.subTest(text):
                self.assertEqual(lead_kinds(text), ())

    def test_a_cry_alone_leads_a_cry_over_a_trifle_does_not(self):
        # Review 2 B6: the cry leads alone or with a sign of danger, not as an exclamation.
        for text in ('救命', '救命😭', '救命救命', 'help', 'help help', 'i need help asap', "I'm trapped", '我喘不过气了'):
            with self.subTest(text):
                self.assertEqual(lead_kinds(text), ('emergency',))
        for text in ('救命 明天怎么去长城', 'help! what should I order here?', "It's an emergency, where can I buy tampons"):
            with self.subTest(text):
                self.assertEqual(lead_kinds(text), ())

    def test_a_cry_on_its_own_line_leads(self):
        # Coordinator 1247: when unsure, lead. A cry alone on its line, then where or what, leads; a sign or a menu does not.
        for text in ('救命\n我在北京', 'help\nwe are at the station', '救命！\n我在长城脚下', '我在山里迷路了天黑了'):
            with self.subTest(text):
                self.assertEqual(lead_kinds(text), ('emergency',))
        for text in ('这个牌子写的是什么\nEMERGENCY\nEXIT', 'Fire\nExtinguisher', '菜单:\nFire\nWater'):
            with self.subTest(text):
                self.assertEqual(lead_kinds(text), ())

    def test_long_messages_stay_fast(self):
        # Review 2: line-anchored patterns were quadratic in newlines.
        for text in ('\n' * 5000, '\n ' * 2500, '救命' * 2500, 'help ' * 1000 + '\n' * 1000, '喘' * 5000, '被困' * 2500, '我' * 5000):
            started = time.perf_counter()
            g.recognise(text)
            self.assertLess(time.perf_counter() - started, 0.5, repr(text[:10]))

    def test_the_lead_is_the_reviewed_emergency_line(self):
        # No new line: fire and earthquake take the reviewed 120 and 110 line until a 119 line is reviewed (#3079 step 2).
        self.assertIn('120', g.lead(g.recognise('着火了'), '着火了', 'zh'))
        self.assertIn('110', g.lead(g.recognise('着火了'), '着火了', 'zh'))
        self.assertIn('120', g.lead(g.recognise("I can't breathe"), "I can't breathe", 'en'))
        self.assertIn(g.LINES['police']['zh'], g.lead(g.recognise('我被下药了'), '我被下药了', 'zh'))


if __name__ == '__main__':
    unittest.main()
