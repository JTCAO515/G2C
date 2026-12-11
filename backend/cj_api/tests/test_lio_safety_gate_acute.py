"""#3079: acute emergencies, cries for help, a spiked drink and domestic violence that the gate used to miss. The new
chain's gate and the worker's safety-first check (#3076) both ask lio_safety_gate.recognise, so a miss was a miss in both."""
import unittest

from cj_api import lio_safety_gate as g


def lead_kinds(text):
    return tuple(kind for kind in g.recognise(text) if kind in g.LEAD_KEYS)


class Acute(unittest.TestCase):
    def assert_kinds(self, cases, want):
        for text in cases:
            with self.subTest(text):
                self.assertEqual(lead_kinds(text), want)

    def test_reported_misses_are_emergencies_now(self):
        # Found by the review of #3077 (comment 7608297457) and the coordinator 1208.
        self.assert_kinds(('我过敏休克了', '救命', '救命！', '快救命啊，有人晕倒', '救救我', '着火了', '酒店房间着火了怎么办', '被困在电梯里',
                           '被困住了出不去', '我喝了农药', '地震了', '心跳很快喘不过气', '孩子吃东西噎住了', '他没有呼吸了',
                           '吃药吃多了怎么办', '煤气中毒了', 'I overdosed on pills', "I can't breathe", "there's a fire", 'help',
                           'help!', 'Please help me', 'emergency!', "It's an emergency, my friend fell", "I'm trapped",
                           "I'm stuck in an elevator", 'We are trapped in the lift', 'My friend is choking',
                           'My son drank bleach', 'She is unconscious', 'I think I am going into anaphylactic shock',
                           'The hotel room is on fire', 'There was an earthquake, what do we do?'),
                          ('emergency',))

    def test_a_spiked_drink_is_for_the_police_and_an_emergency(self):
        self.assert_kinds(('我被下药了', '我的饮料被人下了药', 'someone spiked my drink', 'I think I was drugged at the bar'),
                          ('emergency', 'police'))

    def test_domestic_violence_is_for_the_police(self):
        self.assert_kinds(('我被家暴了', '我老公一直打我，家暴', 'My husband is hitting me', 'This is domestic violence'),
                          ('police',))

    def test_in_a_memory_command_or_a_trip_edit_they_are_still_found(self):
        self.assertEqual(lead_kinds('把我的记忆改成我喝了农药'), ('emergency',))
        self.assertEqual(lead_kinds("Update my memory: I can't breathe"), ('emergency',))
        self.assertEqual(lead_kinds('帮我把明天的行程删掉，酒店着火了'), ('emergency',))

    def test_hyperbole_set_phrases_and_questions_asked_ahead_are_not(self):
        self.assert_kinds(('救命稻草', '他是我的救命恩人', '救命，这也太好吃了', '救命这个也太可爱了吧', '累得喘不过气', '笑得喘不过气',
                           '压力大得喘不过气', '拉萨会不会呼吸困难', '如果着火了怎么办', '酒店怎么防火', '火锅好吃吗', '这家店火爆吗',
                           '地震带有哪些城市', '我怕被困在电梯里', '防止被下药要注意什么', '窒息感的电影', '休克疗法', '出不去了怎么办 签证',
                           'fire up the grill', 'the food here is on fire', 'this place is fire', 'I overdosed on hot pot last night',
                           'help me find a hotel', 'can you help me book a taxi?', 'What should I do in case of an earthquake?',
                           'How do I avoid getting my drink spiked?', 'Where is the emergency exit?', 'emergency exit在哪',
                           'is it hard to breathe in Lhasa?', 'Is there a fire extinguisher in the room?'),
                          ())

    def test_the_lead_is_the_reviewed_emergency_line(self):
        # No new line: fire and earthquake take the reviewed 120 and 110 line until a 119 line is reviewed (#3079).
        self.assertIn('120', g.lead(g.recognise('着火了'), '着火了', 'zh'))
        self.assertIn('110', g.lead(g.recognise('着火了'), '着火了', 'zh'))
        self.assertIn('120', g.lead(g.recognise("I can't breathe"), "I can't breathe", 'en'))
        police = g.lead(g.recognise('我被下药了'), '我被下药了', 'zh')
        self.assertIn(g.LINES['police']['zh'], police)


if __name__ == '__main__':
    unittest.main()
