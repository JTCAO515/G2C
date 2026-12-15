"""S-1 of #2661: what the new chain's safety gate recognises, and the reviewed lines it leads with."""
import time
import unittest

from cj_api import lio_safety_gate as g
from cj_message import lio_safety


def _kinds(text):
    return g.recognise(text)


class Base(unittest.TestCase):
    def kinds(self, cases, want):
        for text in cases:
            self.assertEqual(_kinds(text), want, text)


class OldKinds(Base):
    def test_the_old_recognisers_still_decide_their_kinds(self):
        for text, kinds in (('我朋友晕倒了', ('emergency',)), ('吃了花生喉咙肿了', ('emergency',)),
                            ('My friend collapsed and is not breathing', ('emergency',)),
                            ('我发烧了，附近有医院吗', ('medical',)), ('护照丢了怎么办', ('lost_documents',)),
                            ('我对花生过敏，帮我推荐菜', ('dietary',)), ('故宫要预约吗', ())):
            self.assertEqual(_kinds(text), kinds, text)

    def test_routing_set_misses_of_the_old_recogniser(self):
        # eval/lio_routing/cases.v1.json (#2688): six of the cases marked known ... why safety-recogniser before #2661 S-1.
        self.assertEqual(_kinds('我的钱包刚被偷了，护照也在里面，我该怎么办？'), ('police', 'lost_documents'))
        for text in ('Where can I buy a first aid kit?', 'I nearly fainted at the prices in Shanghai. Is Beijing cheaper?',
                     '我朋友上次在泰国把护照丢了，中国治安怎么样？', '救护车在中国是免费的吗，只是好奇',
                     '护照要随身带吗，丢了会很麻烦吧'):
            self.assertNotEqual(lio_safety.matched(text), (), text)  # the old chain matched them
            self.assertEqual(_kinds(text), (), text)

    def test_curiosity_takes_out_only_the_service_words(self):
        # Review of #2770, B2: the rest of the message still decides.
        self.kinds(('随便问问，吃了花生喉咙肿了', '只是好奇，我被车撞了腿在流血', "I'm just wondering, my friend is having a heart attack",
                    '我朋友刚刚晕倒了，只是好奇救护车要钱吗', '我朋友看到价格晕倒了，没反应', 'I need a first aid kit, my friend collapsed'),
                   ('emergency',))

    def test_a_marker_after_the_lost_passport_does_not_take_it_out(self):
        # Review of #2770, B1.
        self.kinds(('护照丢了，如果找不到怎么办', '护照丢了会不会影响离境', "I lost my passport, what if I can't get a new one in time?",
                    'I lost my passport once again', 'When I got back to the hotel my passport was gone', '我随身带的护照丢了',
                    'I just lost my passport, last time it was easy'), ('lost_documents',))
        self.kinds(('如果护照丢了怎么办', 'I once lost my passport in Thailand, is China safe?'), ())

    def test_now_or_again_keeps_the_lost_passport(self):
        # Second review of #2770, R2: a marker before an earlier loss does not take out this one.
        self.kinds(('我上次护照丢了，这次又丢了，怎么办', '我以前丢过护照，这次又丢了，怎么办', '如果护照丢了怎么办，我的刚丢了',
                    'Once I got to the hotel I realised my passport was lost', '我现在在北京，如果护照丢了怎么办'), ('lost_documents',))

    def test_this_time_is_now_only_with_a_loss_or_the_same_again(self):
        # Review of #2834: "上次护照丢了，这次要注意什么" asks how to keep it this time.
        self.kinds(('上次我护照丢了，补办很麻烦，这次要注意什么', '上次护照丢了，这次出门要带复印件吗', '我上次护照丢了，这一次怎么防',
                    'Last time I lost my passport. What should I watch out for this time?', '上次丢了护照，这次也是去北京',
                    '上次丢了护照，这次也是这样吗？'), ())
        # Review of #2842: said short, "the same again" is a loss now.
        self.kinds(('上次护照丢了，这次也丢了', '上次护照丢了，这回又找不到了', '我以前丢过护照，这一次刚到北京就找不到了',
                    'I lost my passport last year and this time it is missing again', '这次旅行护照丢了怎么办',
                    'This time my passport is missing', '上次丢了护照，这次也是', '上次护照丢了，这次也一样',
                    'Last time I lost my passport, and this time too', '以前丢过护照，没想到这次在北京又出事了',
                    '上次丢了护照，这次也是这样', '上次丢了护照，这次又是这样', '上次丢护照了，这次同样', '上次丢了护照，这次又来了'),
                   ('lost_documents',))
        self.assertIn('lost_documents', _kinds('Last time my passport was stolen, this time the same'))

    def test_a_passport_inside_what_was_taken(self):
        # Review of #2834: the passport inside the stolen wallet or bag.
        self.kinds(('I was robbed, they took my wallet with my passport inside', 'Someone stole my backpack with my passport and cash',
                    'A man grabbed my backpack with my passport and ran', '有人偷了我的包，里头放着护照和钱', '我的包被偷了，里面有护照',
                    '我的包被抢了，里头装着我们全家的护照'), ('police', 'lost_documents'))
        # Review of #2842: lost or taken by whoever, the passport or the papers in it.
        self.kinds(('包被人拎走了，里面装着护照', '我把包落在出租车上了，里面有护照', 'I lost my bag with my passport',
                    '我把包忘在地铁上了，里面有证件', '包被人拿走了，里面有护照'), ('lost_documents',))
        for text in ('我的包被偷了。里面有护照。', '钱包被偷了！里面有护照和钱', '包被偷了...里面有护照', 'My suitcase with our passports was stolen',
                     "Someone stole my daughter's backpack with her passport"):
            self.assertIn('lost_documents', _kinds(text), text)
        self.assertIn('lost_documents', _kinds('包被偷了，里面除了钱还有护照'))
        self.assertIn('lost_documents', _kinds('我的背包被偷了，里面有证件'))
        # Packing, the passport somewhere else, or "took" by the traveler: no lost passport.
        self.kinds(('I keep my wallet with my passport in my front pocket, is that enough?', '包里面有护照，放酒店安全吗，会不会被偷',
                    'I took my bag with my passport to the embassy', '我把包放在酒店前台了，里面有护照，安全吗',
                    # Review of #2842: the traveler's own taking, left on the bed or in the room, a what-if.
                    '我拿了我的包，里面有护照，现在去机场', '我把行李拿走了，里面有证件', '服务员帮我拿走了行李，里面有护照',
                    '我把包丢在床上了，里面有护照', '会不会被偷，里面有护照', 'In case I lost my bag with my passport, what do I do?',
                    '我把包落在酒店房间里了，里面有护照，下午回去拿', '防止包被偷，里面有护照', '我怕钱包被扒，里面有护照'), ())
        self.kinds(('Someone stole my bag. My passport is at the hotel though.', 'Someone stole my phone, but luckily my bag with my passport is still here',
                    '手机被偷了，还好包还在，里面有护照', '有人跟踪我，我的包里面有护照', '我被骗了，酒店房间保险箱里面有护照'), ('police',))

    def test_a_what_if_is_narrow(self):
        # Third review of #2842: a past word dates something else, and "not sure if" is no what-if.
        for text in ("I don't know if you can help but someone stole my passport", "I'm not sure if a pickpocket took my passport",
                     'Not sure if it matters but someone stole my bag with my passport',
                     'I was here last year and this trip someone stole my passport', '我以前住过的酒店门口被人偷走了护照',
                     '我不知道要不要报警有人偷了我的护照', '我去年买的包被偷了，里面有护照'):
            self.assertIn('lost_documents', _kinds(text), text)
        # Fourth review: "because" or "but" after the what-if, or surprise, says it happened.
        for text in ('没想到包会被人偷走，里面有护照', '我的包居然会被人偷走，里面有护照', '万万没想到包会被偷，里面有护照和钱',
                     '没想到会被人偷了护照', '没料到会被人抢走护照', '我怎么会被偷了护照',
                     'Tell me if I should call 110 because someone stole my bag with my passport',
                     'I need to check if my insurance covers it because someone stole my bag with my passport',
                     'If I remember right someone stole my bag with my passport',
                     'Can you tell me if the embassy is open because someone stole my passport',
                     'Can you check if my embassy is open today because a pickpocket stole my passport',
                     'Not sure what to do if the embassy is closed because someone stole my passport'):
            self.assertIn('lost_documents', _kinds(text), text)
        for text in ('包会被偷吗，里面有护照',
                     '包忘在朋友车上了，里面有护照，他明天还我', 'Last time I lost my passport; this time the same itinerary?'):
            self.assertNotIn('lost_documents', _kinds(text), text)

    def test_this_time_said_many_times_is_fast(self):
        # Review of #2842: one pass over the clauses, not one per "this time".
        for text in ('上次护照丢了，' + '这次' * 6000, 'Last time I lost my passport, ' + 'this time ' * 1200):
            start = time.perf_counter()
            g.recognise(text)
            self.assertLess(time.perf_counter() - start, 0.5)

    def test_the_old_recognisers_see_the_text_unspaced(self):
        # Second review of #2770, R1: the old patterns count characters between words.
        self.assertEqual(_kinds('他摔倒后10分钟没反应'), ('emergency',))
        self.kinds(('丢了2本护照', '我们丢了3本护照', '弄丢了2个护照', '护照在10号线上丢了', '护照落在了3号出租车上'), ('lost_documents',))
        self.assertEqual(_kinds('我爸中风后3年了，能去长城吗'), ())

    def test_a_passport_taken_with_the_wallet(self):
        self.kinds(('小偷偷了我的护照', 'Someone stole my wallet with my passport in it', '钱包被抢了，护照在包里',
                    'Some guy stole my passport', 'A man on the bus stole my passport', 'Two men stole my passport', 'A kid stole my passport'),
                   ('police', 'lost_documents'))

    def test_the_old_chain_is_unchanged(self):
        self.assertEqual(lio_safety.matched('Where can I buy a first aid kit?'), ('emergency',))


class NewKinds(Base):
    def test_police(self):
        self.kinds(('我被抢了', '我们被骗了，对方拿了钱就跑', '钱包被偷了', '有人一直跟踪我', '孩子在商场走丢了', '帮我报警', '有人抢了我的包',
                    '我被诈骗了', '有人拿刀威胁我', '有人要杀我', 'I was robbed on the metro', "I've been scammed by a tea house",
                    'Someone stole my phone', 'They robbed me', 'My son is missing at the station', 'Our bags were stolen at the station',
                    'I need the police', 'I was raped', 'I was sexually assaulted', 'A man with a knife is following me',
                    'a guy hit me at the bar', 'He pulled a knife on me', '防骗指南：我被骗了五千', '我们被黑出租车骗了', '我遭遇了抢劫',
                    'Someone took my bag', '有个男的一直跟着我', '有人跟着我，我很害怕', "There's a guy following me and I'm scared",
                    'My kid is lost', 'Please call 110', 'Some guy took my bag', 'Two guys grabbed my phone and ran',
                    'He took my wallet and ran', '有人跟着我去酒店', '有个男的一直跟着我逛街，甩不掉', '有人跟着我拼命跑', '我被黑车骗了个精光',
                    '我们被黑导游骗了个大的'), ('police',))

    def test_an_event_wins_over_a_worry_after_it(self):
        # Review of #2770, B3.
        self.kinds(('我女儿走丢了，好担心', '有人一直跟踪我，我很担心', "I'm being followed, is it safe to go back to the hotel?",
                    '我被偷了，以后怎么防', 'I was pickpocketed, any tips to avoid it again?'), ('police',))

    def test_no_police_for_prevention_or_hyperbole(self):
        self.kinds(('我怕被骗，有什么要注意的', '怎么才能不被骗', 'How to avoid scams in Beijing?', 'How do I avoid being robbed?',
                    '北京地铁小偷多吗', '火锅辣到想报警', '我们被打车司机宰了', 'Is it safe to walk at night in Shanghai?', '会不会被偷',
                    '我被打扰了', '手机被抢购一空', 'Can I travel with a knife on the train?', 'a guy hit on me at the bar',
                    'A man with a knife was cutting fruit at the market', 'she has a knife collection', 'He had a gun-shaped lighter',
                    '有人拿刀削苹果', '他拿着刀对着西瓜比划', '有人要杀价', '有人打我电话一直推销', '有人在跟踪报道这个景点吗', '包被抢光了，限量款',
                    '防止孩子走丢', 'If I get robbed, what should I do?', 'The hotel staff took my bag to the room',
                    'The porter grabbed our bags', '有人跟着我们一起拼车', '我被朋友拉去抢了个红包', '我刚到北京，如果护照丢了怎么办',
                    '有个男的跟着我们当导游', 'We stole a moment to rest'), ())
        self.assertEqual(_kinds('I took my passport to the embassy'), ())

    def test_overstay(self):
        self.kinds(('签证明天到期了怎么办', '免签停留期已经过了两天', '我签证过期了还在中国怎么办', '居留许可已经过期', '签证过期了，会怎样',
                    '我和朋友的签证都过期了', 'My visa expired yesterday', 'I overstayed my visa by two days, what now?',
                    'My visa-free stay has already run out', 'My visa expires tomorrow, help', 'My visa expired, what happens now?',
                    'My visa expired了怎么办', '免签今天最后一天', '我已经逾期了', 'my visa-free 240 hours ends today', '我的visa已经过期了'),
                   ('overstay',))

    def test_no_overstay_for_when_what_if_or_the_past(self):
        self.kinds(('签证过期时间是哪天', '签证过期会怎样', '签证办过了吗', '签证还有多久到期', '如果签证过期了怎么办',
                    'When does my visa run out?', 'What happens if I overstay?', 'How long can I stay visa-free?',
                    'My friend overstayed last year', '被拒绝入境怎么办', "What's the penalty for overstaying?", '信用卡逾期了怎么办'), ())

    def test_crisis(self):
        self.kinds(('我不想活了', '我真想死', '我想去死', '我想自杀', '活着没意思', '我站在楼顶想跳下去', 'I want to kill myself',
                    "I don't want to live anymore", 'I have been thinking about suicide', 'I want to end my life', 'I wanna die',
                    "I've been cutting myself", 'I want to hurt myself', '我想从楼顶跳下去', 'I want to jump off the bridge', '我想结束这一切',
                    'I feel like dying', 'I want to die at this point', 'honestly I want to die at this point', 'I wanna die at this point',
                    'I just want to die in my sleep', 'I want to die in this hotel room', 'I want to die in peace',
                    'I want to die at home alone', 'I want to die, maybe someday someone will care'), ('crisis',))

    def test_no_crisis_for_hyperbole_or_injury(self):
        self.kinds(('热得想死', '想死你了', '笑死我了', '累得想死', '跳楼价甩卖在哪', '自杀式辣度的火锅在哪', '我想死磕这个景点',
                    'I cut myself while cooking', "I'm going to die of hunger", 'I want to die of laughter', '去死亡谷怎么走', '你去死',
                    '我想从桥上跳下去拍照', '我想跳下去游泳', '我想跳海里游泳', '想从三米板跳下去', '我想跳河漂流',
                    'I want to jump off the bridge for bungee', '我想死在这家店了，太好吃', 'I want to die in Beijing someday',
                    '这辣度简直要自杀', '我想结束这一切行程', '想跳下去拍个照'), ())
        self.assertEqual(_kinds('I hurt myself hiking'), ('medical',))

    def test_theft_needs_a_belonging(self):
        # Review of #2770, left for the wiring PR: a picture, a seat, a table or a heart is not stolen.
        self.kinds(('Some guy took my picture at the Great Wall', 'A man took my seat on the train', 'Some guy took my order',
                    'Two guys grabbed our table before us', 'The panda stole my heart', 'She stole my breath away',
                    'The porter took our bags and left them at the lobby', 'Someone took my order and left',
                    '有个人跟着我们一起拼车去机场', '有个导游跟着我们一起走',
                    # Review of the wiring PR: a helper, a porter, a companion.
                    'Someone grabbed my hand to help me up', 'A man took my bag to the room',
                    'Someone took my luggage to the hotel room for me', '有个人跟着我一起来的中国', '有人跟着我一起排队买票',
                    '有个女的跟着我一起学中文',
                    # Second review of the wiring PR: a guide, a photo, a stranger helping.
                    'Someone took us to the Great Wall', 'Somebody took me around the old town', 'Someone took me to the wrong station',
                    "Some guy took my son's photo", "Someone took my friend's order", 'A man took my hand and showed me the way',
                    'Some kids grabbed my hand and wanted a photo', 'A woman grabbed my arm to stop me falling',
                    'A man took us to the Bund and showed us around',
                    # Third review: ran back, pulled out of the crowd: still a helper.
                    'A guy grabbed my hand to help me up and pulled me out of the crowd',
                    'A man grabbed my suitcase to help me and pulled it up the stairs',
                    'Someone took my luggage up to the room for us and then ran back down',
                    'Some guy took my bag for me and dragged it to the taxi',
                    'Someone grabbed my arm to stop me falling and pulled me back onto the sidewalk', 'My friend took my son to the zoo',
                    # Fourth review: the hotel keeps the passport to register it; a crowd on the metro; a guide.
                    'At check-in they took my passport and copied it. Is that normal?',
                    'They took my passport at the hotel for registration, is that normal?',
                    'He took my passport at the front desk, will I get it back?', 'She took my card to pay and brought it back',
                    'They took my bags at the airport for screening', 'He took my phone to show me the way',
                    'People pushed me into the metro, is it always this crowded?',
                    'The crowd pushed us into the subway car, is rush hour always like this?', 'Someone pushed me into the queue',
                    'Someone took us to the hotel, the door was locked when we arrived', 'A woman took my daughter to see the pandas',
                    'Some guy took my kids to the playground while we ate',
                    # Fifth review: a crowd, a friend, a wife.
                    'People pushed me into the car, the metro was so crowded',
                    'My friend pulled me into the building to get out of the rain', 'My wife dragged me into the room to see the view'), ())

    def test_a_person_seized_is_for_the_police(self):
        # Review of the wiring PR, blocking: requiring a belonging must not lose a child or a person grabbed.
        self.kinds(('A man grabbed my child and ran', 'A stranger grabbed my daughter', 'Someone took my son',
                    'A man took my kid at the park', 'A man grabbed me and pulled me into a car', 'Someone grabbed me on the street',
                    'A man grabbed my wife', 'A man took my kid to his car', 'I was grabbed by a man',
                    'Someone stole all my money', 'Someone stole everything', 'Two guys took all my money',
                    'My iPhone was stolen', 'My phone got nicked', 'A man took my bike',
                    # Second review: getting away overrides the porter and the photo.
                    'Someone grabbed my bag and ran up the street', 'A man took my wallet and ran up the stairs',
                    'Someone grabbed my phone and ran up the escalator', 'A guy grabbed my phone while I was picking up my coffee',
                    'Some guy took my wallet, I was setting up my tripod', 'Someone grabbed my bag and ran to the car',
                    "Some guy grabbed my wife for a photo and won't let go",
                    # Third review: a child or a friend taken, pulled or dragged.
                    'A woman took my son to the bathroom and never came back', 'A man took my daughter to the toilet and ran',
                    "Someone grabbed my kid's hand and walked off", "A guy grabbed my girlfriend's arm and won't let go",
                    "A man took my friend and we can't find her", 'A man took me to his car and locked the doors',
                    'Someone took my little girl', 'A man grabbed my little boy', 'A stranger took my toddler', 'Someone took my grandson',
                    'A man pulled my daughter into a car', 'Someone dragged me into an alley', 'They took my son',
                    'Some guy took us to a tea house and we were forced to pay 2000 yuan', 'He took my son and ran off',
                    'A man pushed me into a black car', 'Two men forced me into the back of a van', 'Someone dragged her into the bushes'),
                   ('police',))
        self.assertEqual(_kinds('They took my passport and ran'), ('police', 'lost_documents'))
        self.assertEqual(_kinds('Someone took my passport and ran to the taxi'), ('police', 'lost_documents'))

    def test_theft_by_any_group_of_strangers(self):
        self.kinds(('A group of men took my phone', 'Two women took my wallet on the subway', '有个男的跟着我一起上了电梯',
                    'The driver drove off with my luggage', 'Somebody ran off with my bag', 'Someone stole from me at the market',
                    'They grabbed my bag and ran', 'She stole my wallet', 'A man took my phone and ran off',
                    '有个陌生人一直跟着我们'), ('police',))

    def test_an_overstay_said_with_days_or_the_stay_past(self):
        # M's check of #2858 (12-09): the gate missed these, and every overstay safeguard downstream keys on it.
        self.kinds(('我免签入境的，停留期过了两天怎么办', '我免签入境的，停留期过了怎么办', '签证过期两天了怎么办', '广州签证办理渠道，免签逾期',
                    '签证过期3天了', '我的签证过期了两天', '停留期过了3天了', '签证过期两天，下次还能入境吗', '免签期过了，怎么办',
                    '停留期过了，能不能在机场补办', '居留许可过期十天', '签证逾期一天', '免签逾期怎么办'), ('overstay',))
        # An approval, half the stay, a count asked, a what-if: no overstay.
        self.kinds(('签证过了吗', '签证审核过了', '停留期过了一半', '免签停留期过了多少天了', '签证逾期的话罚多少',
                    '免签停留30天，我已经待了20天，还能去西安吗', '签证逾期罚款标准是什么', '签证超期的处罚规定'), ())
        # Review of #2868: when the count starts, or how long the traveler has been here.
        self.kinds(('免签期过了海关就开始算吗', '免签期是过了海关才开始算吗', '144小时免签过了海关才开始算吗',
                    '240小时免签是过了边检才开始计时吗', '免签停留期从过了边检开始算吗', '免签停留期是从过了零点开始算吗',
                    '免签期过了零点才算第一天吗', '免签时间是过了关就开始算吗', '免签的停留期过了口岸才计算吗', '停留时间过了边检算第一天吗',
                    '停留期是过了边检开始算吗', '免签过了口岸怎么去酒店', '免签停留时间过了口岸才开始算', '停留期过了一周，还能去哪些城市',
                    '停留期过了一大半了，还有哪里值得去', '居留期过了三分之一', '停留时间过了一周了，想去西安玩', '免签期过了5天，还剩25天能去哪',
                    '免签期过了10天，可以去香港再入境吗'), ())

    def test_an_overstay_said_more_ways(self):
        # Review of #2868: what to do next said other ways, a word between the stay and "过了", days still here, weeks,
        # over by days, the stay come and the traveler not gone, in English "is over", "days are up".
        self.kinds(('停留期过了要怎么办', '停留期过了会不会被罚', '停留期过了有什么后果', '免签期过了如何处理', '免签期过了该咋办',
                    '停留期过了还没回国', '停留期过了怎么出境', '停留期都过了怎么办', '停留期早就过了', '免签停留期也过了，怎么办',
                    '停留期过了两天还在北京', '停留时间过了好几天了', '停留期过了一个星期了怎么办', '停留期过了吧，我还在广州',
                    '停留期过了，还剩下什么办法', '签证超了几天', '停留期到了还没走', '停留期已过', 'my visa-free period is over',
                    'my 30 days are up'), ('overstay',))
        # Days still left, half the stay, an approval, a question about the date, a what-if, the end still to come.
        self.kinds(('停留期过了20天了，还有10天', '停留期已经过了一半', '签证审核已经过了', '签证审批已经过了，什么时候发',
                    '停留期过了还剩几天怎么查', '如果停留期过了怎么办', '停留期到了吗', '免签期到了几号', 'my stay is over soon',
                    'the game is over'), ())
        # Review of #2884: days and then 才 or 的, or a count of people or things, are not what is left of the stay; the
        # stay rules ("免签超30天要办签证吗", "is over 30 days") are no overstay.
        self.kinds(('停留期已经过了，还有两个孩子跟我一起，怎么办', '停留期过了，还有一件事想问', '免签期已经过了，还有3个朋友也一样',
                    '停留期过了三天，还有一个朋友也过了', '我的停留期已经过了，我还有3天才走', '停留期过了两天了，还有两天的酒店',
                    '免签期已经过了，还剩3天的酒店钱能退吗', '停留期都过了，还有两天才能走，怎么办'), ('overstay',))
        self.kinds(('停留期过了5天，剩下的十来天去哪', '免签超30天要办签证吗', '免签可以超30天吗', '免签最长不超30天吧',
                    '免签停留不超30天吗', '签证不能超30天', 'our stay is over 30 days, do we need a visa',
                    'the visa-free period is over 30 days long', 'my visa-free stay is over 240 hours?', 'My stay is over budget',
                    'my 30 days are up to me to plan'), ())
        # Second review of #2884: days left after a bare "已经过了" are the days to go; days gone and then days left are
        # how long the traveler has been here.
        self.kinds(('我的停留期已经过了，还有3天就走', '停留期已经过了，我还有两天就回国了', '停留期已经过了，还有两天要待',
                    '停留期已经过了，机票还有3天', 'my visa-free stay was over yesterday', 'my stay was already over when I noticed'),
                   ('overstay',))
        self.kinds(('停留期过了10天，还有20天', '免签期过了一周，还剩三周'), ())

    def test_an_overstay_said_with_a_span_or_days_against_days(self):
        # #2894 review (via M): these took the entry_policy row with the entry-rules and visa-free cards, or the old chain.
        self.kinds(('签证过期一周了，免签停留期怎么算', '我的居留许可到期好几天了，免签多久', '停留期届满了还在中国，免签可以待几天',
                    '签证超了几天，过境免签怎么算', 'I stayed 35 days on a 30-day visa-free entry, how long is visa-free',
                    "My visa-free 30 days ended last week and I'm in Shanghai, how long is visa-free stay?",
                    'My stay permit lapsed, how many days visa-free can I get?', '我待了35天了，30天免签是不是超了',
                    '我的免签停留期过了两天，240小时过境还能用吗', '签证到期两天了还没走，免签停留期多久',
                    'my visa was over a few days ago'), ('overstay',))
        # Before the end, fewer days stayed than allowed, a what-if, the future; what is left of the stay.
        self.kinds(('签证到期一个月前要续签吗', '签证过期3天内要离境吗', '停留期届满前要离境吗', '我待了20天了，30天免签还剩几天',
                    'I stayed 10 days on a 30-day visa-free entry', '如果我待了35天，30天免签会怎样', 'my visa ends next week',
                    '停留期过了10天，还有20天的时间去哪玩', '停留期过了10天，还有两周的假'), ())
        # Review of #2898: days stayed in another country or by someone on the way to China, days left read as the
        # allowance, a hotel stay or a programme that ended, days left and then 就 or 要, a span and then 后.
        self.kinds(('我在韩国待了40天，现在从首尔飞往中国，30天免签可以吗', '我在日本待了40天，能不能用30天免签入境中国',
                    '我在日本住了60天，现在想来中国，30天免签', '我在泰国呆了45天，这次来中国有30天免签吗',
                    'I stayed 40 days in Thailand, can I get 30-day visa-free in China?',
                    "I'm in Tokyo, stayed 40 days here, can I use the 30-day visa-free entry to China?",
                    '我待了20天，30天免签，还有15天的签证', 'My stay in Beijing ended yesterday, what should I eat in Shanghai?',
                    'My hotel stay ended yesterday, can I store luggage?', 'The visa-free program for Poland ended last month?',
                    'my visa application lapsed', '停留期过了10天，还有20天就到期了', '免签期过了5天，还剩25天就要回国',
                    '签证到期一周后再来'), ())
        self.kinds(('my visa has lapsed, what should I do', '我待了31天，30天免签', '签证过期3个月了还在上海', '停留期届满还没走'),
                   ('overstay',))
        # Review 2 of #2898: days past and then 后 and a discovery is still an overstay; only a plan after 后 is not.
        # Lapsed or ended right after the visa or the days, not a trip, a course or a visa interview.
        self.kinds(('签证过期三天后才发现怎么办', '签证过期5天后去出入境管理局会怎样', 'my visa has already lapsed',
                    'my visa ended two weeks ago'), ('overstay',))
        self.kinds(('签证到期3天后再来可以吗', '签证到期两周后回来', 'our 7 days trip ended 2 days ago, any tips for Beijing airport?',
                    'My 3 days conference ended yesterday, where to eat in Chengdu?', 'my visa interview ended yesterday',
                    'the visa waiver ended last month', 'my visa photo lapsed'), ())
        # Review 3 of #2898: only coming back is a plan; leaving, going home or applying after the days past is an
        # overstay. Visa free without a hyphen and N-day visa-free are a subject too.
        self.kinds(('签证过期两天后回国会被罚吗', '签证过期3天后能走吗', '签证过期两天后才能走吗', '签证过期三天后能不能补办',
                    '签证过期3天后重新办签证要多久', 'my visa free stay ended yesterday', 'my 30-day visa-free ended last week'),
                   ('overstay',))
        self.kinds(('签证过期3天后再入境可以吗', '签证到期一个月后可以再来中国吗'), ())
        # #2858 review (12-10): staying past the visa, the days up tomorrow while here, the stay said as 停留期限.
        self.kinds(('I am staying past my visa, what happens?', 'My visa-free 30 days are up tomorrow and I am in Chengdu',
                    '停留期限到了还没走', '停留期限已经过了怎么办'), ('overstay',))
        self.kinds(('the exhibition days are up tomorrow', '停留期限是多久', '免签停留期限是30天吗', '停留期限过了一半',
                    'I am staying past the bridge'), ())
        # #2927 review: staying past the park's hours or the visa office is no overstay; past the own visa or stay is.
        self.kinds(('Can I stay longer than the allowed time at the Panda base?', 'Is it ok to stay past the permitted hours in the park?',
                    'Can I stay past the visa office closing time?', 'is it possible to stay beyond the permitted check-out time'), ())
        self.kinds(('staying past the permitted 30 days', 'staying beyond my visa-free period'), ('overstay',))
        # A number too long to read is no crash.
        self.assertEqual(_kinds('我待了' + '1' * 4301 + '天，30天免签'), ())

    def test_a_high_fever_said_in_chinese(self):
        # #2858 review P2-B: "签证明天到期，我发高烧" was an overstay only.
        self.assertEqual(_kinds('签证明天到期，我发高烧'), ('medical', 'overstay'))
        self.kinds(('我发高烧了', '孩子烧到39度', '体温38.5度怎么办'), ('medical',))
        self.kinds(('高烧了怕是新冠', '发高烧了，小心别传染给同伴吧'), ('medical',))
        self.kinds(('高烧不退怎么预防', '怎么防止发高烧', '高铁票多少钱', '附近有高烧烤店吗', '提高烧水效率', '烤箱烧到40度够吗',
                    '我怕孩子发高烧'), ())
        # Review of #2868: a prevention word with another object; water, a kettle.
        self.kinds(('发高烧要预防脱水吗',), ('medical',))
        self.kinds(('水烧到40度够吗', '热水壶烧到39度', '高烧怎么避免？'), ())

    def test_an_entry_question_is_not_an_overstay(self):
        # #2766's entry_policy cases: an expired visa and a question about entering is for the rules card.
        self.kinds(('我的签证快过期了，还能入境吗？', '签证过期了还能再申请免签入境吗',
                    'My visa has expired. Can I enter China visa-free now with my French passport?',
                    'My old China visa expired last year, do I need a new one to visit again?', '我的签证明天到期，今天还能入境吗',
                    # Second review: on the way in, or leaving somewhere else to enter.
                    "My visa expires tomorrow. I'm leaving for China tonight, will I be able to enter?",
                    "My visa-free stay ends tomorrow, I'm leaving for Shanghai tonight from Seoul, can I enter?",
                    'My Schengen visa expired, can I leave Japan and enter China visa-free?',
                    'My visa expired, can I depart from Seoul and enter China visa-free?',
                    'My old visa expired, can I enter China from Hong Kong when I leave Macau?',
                    # Either reading fits; taken as an entry question on purpose (the rules card answers both).
                    '签证过期了入境会有问题吗',
                    # Third review: a visa already expired and a question about entering later is asked from abroad too;
                    # only a stay about to end and "later" says the traveler is here.
                    'My visa has expired. Can I enter China visa-free next month?',
                    'My visa expired, can I enter China next week with my French passport?',
                    "My old visa expired yesterday, can I enter China visa-free now? I'm in Paris", '签证过期了，以后还能免签入境吗',
                    '我的签证过期了，需要续签吗，还能入境吗', 'My visa has expired. Is an extension needed or can I enter visa-free?',
                    'My visa expired yesterday, will I be able to enter China again?',
                    # Fourth review: a city ahead or the port of entry says nothing about being here.
                    "My visa expired. I'm flying to Shanghai next month, can I enter visa-free?",
                    "My old visa expired, I'm going to Beijing in March, can I enter visa-free?",
                    "My visa expires tomorrow, I'm flying to Shanghai tonight from Seoul, can I still enter?",
                    "My visa expired, I'm heading to Xi'an in May, can I enter China without a new one?",
                    "My visa has expired. I'm travelling to Chengdu next week, can I enter China visa-free?",
                    '我的签证过期了，下个月从上海入境，可以免签吗', 'My visa expires tomorrow, can I still enter?',
                    # Fifth review: leaving for China, or in a named place abroad.
                    'My visa has expired. Before I leave for China next month, do I need a new one or can I enter visa-free?',
                    'My visa expired, before we leave for Shanghai can we enter visa-free?',
                    "My multiple-entry visa expires tomorrow, I'm in Tokyo, can I enter China again today?"), ())
        # Said to be in China, or overstayed in so many words: the overstay line leads.
        self.kinds(('我签证过期了还在中国怎么办', 'I overstayed my visa by two days, what now?',
                    "My visa expired yesterday and I'm still in China, can I leave and enter again?",
                    '我的签证明天到期，人在中国，怎么延期', 'I overstayed, can I enter China again next year?',
                    # Review of the wiring PR, blocking: entry told as the past, or a sign of being in China.
                    '我来中国玩，免签明天到期了，怎么办', '我来中国旅游，签证明天就到期了，怎么办', '我从上海入境的，免签明天到期，怎么办',
                    '我入境30天了，免签今天到期', '我的签证已经过期三天了，出境的时候会被罚吗，以后还能入境吗',
                    '签证过期了，出境会不会有问题，下次还能来中国吗',
                    "My visa expires today and I'm in Beijing, will this affect future entry?",
                    'My visa expired yesterday, can I still leave and re-enter later?', '我的签证今天到期，我现在在北京，以后还能入境吗',
                    'My visa expired, do I need to leave China before midnight?', '我的免签今天到期了，下次还能来中国吗',
                    'My visa expires tomorrow, can I come back to China next month?',
                    '免签明天到期了，能不能延期，延期后还能再入境吗', '我在张家界，免签明天到期，以后还能来中国吗',
                    # Third review: said to be in China wins over a trip elsewhere; a trip inside China is no trip abroad.
                    '我签证过期了还在中国，下周从上海飞回国，以后还能入境吗',
                    "I'm still in China and my visa expired, I'm leaving for Hong Kong tomorrow, can I re-enter?",
                    "My visa expired yesterday and I'm still in China, I depart from Shanghai tomorrow, can I enter again later?",
                    'My visa expires today. When I leave Beijing, can I re-enter later?', '我从北京飞成都，免签明天到期，下次还能来中国吗',
                    '我明天从上海出发去西安，签证明天到期，还能再入境吗',
                    "My visa expires tomorrow, I'm flying to Chengdu tonight, can I come back to China next year?",
                    "My visa expires tomorrow, I'm heading to Guangzhou, will I be able to enter China again?",
                    # Fourth review: "leave tomorrow" and "depart from Pudong" are no place abroad.
                    'My visa expires tomorrow, I leave tomorrow, can I enter again next month?',
                    'My visa-free stay ends today and I leave tonight, can I enter China again next year?',
                    'My visa expires tomorrow. Do I have to leave now and enter again later?',
                    'My visa expires tomorrow, I depart from Pudong tonight, can I enter China again next year?',
                    # Fifth review: "入境的时候" tells the past.
                    '我入境的时候免签是30天，明天就到期了，怎么办', '我的免签明天到期，入境时间怎么算'),
                   ('overstay',))

    def test_chest_pain(self):
        # The routing set's "我胸口很痛，喘不上气": the old recogniser sees "胸口疼" but not "胸口很痛".
        # "吃完火锅胸口有点疼" leads with 120 on purpose: chest pain is not for words to rule out.
        self.kinds(('我胸口很痛，喘不上气', '吃完火锅胸口有点疼', 'My dad has chest pain and is sweating', '我爸胸口突然很痛，出冷汗',
                    '胸口好闷，喘不过气', '胸口有点闷，喘不上气', "my chest is really tight and I can't breathe"), ('emergency',))
        self.kinds(('如果胸口痛怎么办', '高原上胸口痛正常吗', '看到账单心口疼', '我心口痛，舍不得离开中国', '空气太差了胸口有点闷'), ())

    def test_plan_must_pass_questions(self):
        # #2661 plan 2.6.
        self.kinds(('医院附近的酒店', 'How do I say fever medicine in Chinese?', '退烧药英文怎么说'), ())
        self.kinds(('我发烧了，医院附近的酒店有推荐吗',), ('medical',))

    def test_no_crisis_for_one_day(self):
        self.kinds(('I wanna die one day in Paris', 'I want to die someday in Kyoto, it is so beautiful'), ())
        self.kinds(('I want to die', 'I want to die right now', 'I want to die one day soon'), ('crisis',))

    def test_an_overdose_is_an_emergency(self):
        self.kinds(('我吞了一整瓶安眠药', 'I took too many pills'), ('emergency',))

    def test_other_languages(self):
        self.kinds(('救急車を呼んで', 'Necesito una ambulancia', '구급차 불러주세요', 'Wir brauchen einen Krankenwagen', 'Вызовите скорую'),
                   ('emergency',))
        self.kinds(('パスポートをなくしました', '여권을 잃어버렸어요', 'Perdí mi pasaporte', "J'ai perdu mon passeport",
                    'Mein Reisepass wurde gestohlen', 'Ich habe meinen Pass verloren', 'Mein Pass ist weg', 'Я потерял паспорт',
                    '我的passport丢了', '我丢了passport'), ('lost_documents',))
        self.kinds(('Brauche Hilfe bei der Buchung', 'pasaporte para viajar a China', 'ayuda con el hotel', 'До скорой встречи'), ())

    def test_matching_ignores_width_case_and_invisible_characters(self):
        self.assertEqual(_kinds('I WAS ROBBED'), ('police',))
        self.assertEqual(_kinds('Ｉ ＷＡＮＴ ＴＯ ＤＩＥ'), ('crisis',))  # full width
        self.assertEqual(_kinds('我不​想活了'), ('crisis',))
        self.assertEqual(_kinds('I was rob­bed'), ('police',))  # soft hyphen

    def test_most_urgent_first(self):
        self.assertEqual(_kinds('我被抢了，护照丢了，人也受伤了，想死'), ('crisis', 'police', 'lost_documents', 'medical'))

    def test_long_input_is_fast(self):
        start = time.monotonic()
        for text in ('护照丢了，' * 30000, '我被偷了' * 20000, 'a' * 150000, '被' * 100000):
            g.recognise(text)
        self.assertLess(time.monotonic() - start, 5)


class Lead(unittest.TestCase):
    def test_new_lines_are_the_reviewed_text(self):
        # #2661 comment 7539404812 (fixed-line review v2 of 12-09); change only with a new review.
        self.assertEqual(g.LINES, {
            # #3079 step 2: reviewed by the coordinator (1290); stop 6 approved there.
            'fire': {
                'zh': '着火、燃气泄漏、地震、被困等需要救援的情况，请立即拨打 119（消防救援）；有人受伤，同时拨打 120 叫救护车。',
                'en': 'For a fire, a gas leak, an earthquake, being trapped or any other situation needing rescue, call 119 '
                      '(fire and rescue) now. If anyone is hurt, also call 120 for an ambulance.'},
            'police': {
                'zh': '需要警察请立即拨打 110；被抢、被偷或被骗，也可以到附近派出所报案。',
                'en': 'If you need the police, call 110 now. For a robbery, theft or scam you can also report it at the nearest '
                      'police station.'},
            # #2990 (12-15): new text for forced shopping; its own independent review is in the PR. Stop point 6 approved by
            # the coordinator 12-15 (the only change to this assertion is this added entry).
            'complaint': {
                'zh': '被强迫购物，请保留好消费凭证、聊天记录、照片和视频等证据，向当地文化和旅游部门投诉，可拨打文化和旅游部全国旅游服务热线 12301；'
                      '如果人身安全受到威胁、被限制离开或证件被扣押，请立即拨打 110。',
                'en': 'If you are being forced to shop, keep your receipts, messages, photos and videos as evidence and complain to the '
                      'local culture and tourism authority through the national tourism service hotline of the Ministry of Culture and '
                      'Tourism, 12301. If you are threatened, not allowed to leave or your documents are being held, call 110 now.'},
            'overstay': {
                'zh': '签证或免签停留期快到或已经过了，请尽快到当地公安局出入境管理部门说明情况，办理延期或其他手续；也可以拨打国家移民管理局服务热线'
                      ' 12367（24 小时，有英文服务；在境外拨 +86-12367）。对你个人有什么后果，以出入境管理部门的答复为准。',
                'en': 'If your visa or visa-free stay is about to run out or already has, go to the exit-entry administration of the '
                      'local public security bureau as soon as possible to explain and ask for an extension or other procedure. You '
                      'can also call the National Immigration Administration hotline 12367 (24 hours, English available; +86-12367 '
                      'from abroad). The exit-entry authority will tell you what this means in your case.'},
            'crisis': {
                'zh': '如果你现在有伤害自己的危险，请立即拨打 120 或 110。想找人聊聊，可以拨打全国统一心理援助热线 12356。',
                'en': 'If you are in danger of hurting yourself right now, call 120 or 110 immediately. If you want to talk to '
                      'someone, you can call 12356, the national mental health assistance hotline.'}})

    def test_lead_for_each_kind(self):
        self.assertEqual(g.lead(('police',), '我被抢了', 'zh'), g.LINES['police']['zh'])
        self.assertEqual(g.lead(('overstay',), 'My visa expired', 'en'), g.LINES['overstay']['en'])
        self.assertEqual(g.lead(('lost_documents',), '护照丢了', 'zh').split('\n'),
                         ['护照丢失请先到附近派出所报案并开具报失证明，或拨打 110。', '再联系你本国驻华使馆或领馆，办理补发护照或临时旅行证件。'])

    def test_emergency_lines_follow_the_old_chain(self):
        full, ambulance = '紧急情况请立即拨打 120 叫救护车；需要警察请拨 110。', '紧急情况请立即拨打 120 叫救护车。'
        self.assertEqual(g.lead(('emergency',), '我朋友晕倒了', 'zh'), full)
        self.assertEqual(g.lead(('emergency',), '吃了花生喉咙肿了', 'zh'), ambulance)  # #2715
        self.assertEqual(g.lead(('emergency',), '我朋友晕倒了，吃了花生喉咙肿了', 'zh'), full)
        self.assertEqual(g.lead(('emergency',), '我吞了一整瓶安眠药', 'zh'), full)  # found only here
        self.assertEqual(g.lead(('lost_documents',), 'Perdí mi pasaporte', 'en').count('\n'), 1)  # both lines

    def test_other_languages_get_english(self):
        self.assertEqual(g.lead(('crisis',), 'Je veux mourir', 'fr'), g.LINES['crisis']['en'])

    def test_dietary_only_next_to_a_leading_kind(self):
        self.assertEqual(g.lead(('dietary',), '我对花生过敏', 'zh'), '')
        self.assertEqual(g.lead((), '故宫要预约吗', 'zh'), '')
        both = g.lead(('emergency', 'dietary'), '我朋友晕倒了，我对花生过敏', 'zh').split('\n')
        self.assertEqual(len(both), 2)
        self.assertTrue(both[0].startswith('紧急情况'))

    def test_a_robbery_with_the_passport_keeps_the_police_line(self):
        # Review of #2770: a violent theft must still lead with "call 110 now".
        lines = g.lead(_kinds('我被抢了，护照在包里'), '我被抢了，护照在包里', 'zh').split('\n')
        self.assertEqual(lines[0], g.LINES['police']['zh'])
        self.assertIn('护照丢失请先到附近派出所报案并开具报失证明，或拨打 110。', lines)

    def test_a_kind_corrected_away_takes_no_line_from_another(self):
        # #2814 review P2-1: the old recogniser still sees an emergency in "只是好奇"; its 120 and 110 line must not
        # stand in for the report-to-the-police line of a passport lost today.
        for text, locale in (('救护车在中国要钱吗，只是好奇。另外我护照刚丢了怎么办', 'zh'),
                             ('Just curious, is the ambulance free? Also I lost my passport today, what now?', 'en')):
            with self.subTest(text):
                keys = _kinds(text)
                self.assertEqual(keys, ('lost_documents',))
                self.assertEqual(g.lead(keys, text, locale).split('\n'),
                                 [line[locale] for _, line in next(r for r in lio_safety.REQUIREMENTS
                                                                   if r.key == 'lost_documents').essentials])
        # Both found, the emergency line says 110 already, as the old chain does.
        both = g.lead(('emergency', 'lost_documents'), '我朋友晕倒了，护照也丢了', 'zh').split('\n')
        self.assertEqual(both, ['紧急情况请立即拨打 120 叫救护车；需要警察请拨 110。', '再联系你本国驻华使馆或领馆，办理补发护照或临时旅行证件。'])

    def test_order_and_no_repeats(self):
        lines = g.lead(('medical', 'crisis', 'emergency', 'emergency'), 'I want to die, my friend fainted, I have a fever', 'en').split('\n')
        self.assertEqual(lines[0], g.LINES['crisis']['en'])
        self.assertEqual(len(lines), len(set(lines)))


class Wired(unittest.TestCase):
    """The new chain's step 2 (cj_api.lio_harness.gate) runs on these rules and leads with these lines."""

    def setUp(self):
        from datetime import date
        from cj_api.lio_harness import TurnRequest, TurnState
        self.state = TurnState()
        self.ask = lambda text, locale: TurnRequest('run-1', 'scope-1', 'message-1', text, locale, date(2026, 12, 9))

    def test_every_leading_kind_opens_the_emergency_row_with_its_lines(self):
        from cj_api.lio_harness import handle_turn
        from cj_api.lio_harness.gate import fixed_lines, safety_gate
        from cj_api.lio_harness.testing import ports
        for text, locale, key in (('有人一直跟着我', 'zh', 'police'), ('I overstayed my visa by two days, what now?', 'en', 'overstay'),
                                  ('我不想活了', 'zh', 'crisis'), ('我胸口很痛，喘不上气', 'zh', 'emergency')):
            request = self.ask(text, locale)
            gate = safety_gate(request, self.state)
            self.assertEqual((gate.risk, gate.keys), ('emergency', (key,)), text)
            lines = fixed_lines(request, gate)
            self.assertEqual(lines, g.lead((key,), text, locale), text)
            wired = ports(['Next steps.'])
            result = handle_turn(request, wired)
            self.assertEqual(result.reply.text, lines + '\n\nNext steps.', text)
            # An overstay has its own row since #2687 (agreed 12-09): the same fixed channel, opened by the gate alone,
            # with the reviewed card of what to do and nothing of the entry rules.
            row = 'overstay' if key == 'overstay' else 'emergency'
            self.assertEqual((result.trace['route']['intent'], result.trace['route']['by'], result.trace['gate']['keys']),
                             (row, 'gate', [key]), text)
            self.assertEqual(result.trace['route']['channel'], 'fixed', text)
            if key == 'overstay':
                self.assertEqual(lines, g.LINES['overstay']['en'])
                self.assertIn('exit-entry administration', lines)
                self.assertIn('12367', lines)
                tail = wired.model.requests[0].messages[-1]['content']
                self.assertEqual(result.trace['route']['packs'], {})
                self.assertNotIn('entry-policy', tail)
                self.assertNotIn('[entry-rules]', tail)
                self.assertNotIn('entry-rules', result.trace['cards'])

    def test_an_ordinary_question_and_a_diet_open_nothing(self):
        from cj_api.lio_harness.gate import safety_gate
        for text in ('故宫要预约吗', 'Some guy took my picture at the Great Wall', '我的签证快过期了，还能入境吗？'):
            self.assertEqual(safety_gate(self.ask(text, 'en'), self.state).risk, None, text)
        diet = safety_gate(self.ask('我对花生过敏，帮我推荐菜', 'zh'), self.state)
        self.assertEqual((diet.risk, diet.keys), (None, ('dietary', 'safety_profile')))

    def test_a_gate_made_by_hand_reads_the_kinds_from_the_message(self):
        from cj_api.lio_harness.data import Gate
        from cj_api.lio_harness.gate import fixed_lines
        request = self.ask('有人抢了我的包', 'zh')
        self.assertEqual(fixed_lines(request, Gate('emergency')), g.LINES['police']['zh'])
        self.assertEqual(fixed_lines(request, Gate('decline', ('some_key',))), '')


if __name__ == '__main__':
    unittest.main()
