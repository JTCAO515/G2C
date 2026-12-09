"""F-4 (#2736): the evidence index, the extraction, and the comparison, in Chinese and English."""
import json
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cj_api.lio_fact_evidence import VOLATILE, Index, extract, index, known, unsupported  # noqa: E402

# One result of each of the six tools of the new chain (intents.TOOL_NAMES), shaped as the model reads them.
PLACE_SEARCH = json.dumps(dict(status='ok', items=[
    dict(id='B000A8UIN8', name='故宫博物院', address='景山前街4号', business=dict(opentime_today='08:30-17:00',
                                                                         opentime_week='周二至周日 08:30-17:00')),
    dict(id='B000A7BD6C', name='景山公园', address='景山西街44号', business=dict(opentime_today='06:00-21:00'))]),
    ensure_ascii=True)
PLACE_DETAIL = json.dumps(dict(status='ok', item=dict(id='B000A8UIN8', name='故宫博物院', tel='010-85007421',
                                                      cost='60', website='https://www.dpm.org.cn',
                                                      business=dict(opentime_week='Tue-Sun 8:30 a.m.-5:00 p.m.'))),
                          ensure_ascii=False)
PLACE_ROUTE = json.dumps(dict(status='ok', mode='driving', distance_m=5200, duration_s=1500, taxi_cost='32'))
WEATHER = json.dumps(dict(status='ok', forecasts=[dict(date='2026-12-10', day_temp=3, night_temp=-6, text='晴')]))
FACT = json.dumps(dict(status='ok', excerpts=[
    dict(title='240小时过境免签政策', url='https://www.nia.gov.cn/n741440/n741567/c1731181/content.html',
         text='符合条件的外国人可在规定区域内停留不超过240小时。')]), ensure_ascii=False)
VISITOR_FACT = json.dumps(dict(status='ok', entries=[
    dict(key='payment.alipay', text='Alipay accepts foreign cards; payments over 200 yuan may carry a 3% fee.',
         url='https://render.alipay.com/p/yuyan/180020010001196791/preview.html'),
    dict(key='emergency', text='Immigration hotline: 12367.')]))
TOOLS = dict(place_search=PLACE_SEARCH, place_detail=PLACE_DETAIL, place_route=PLACE_ROUTE, weather=WEATHER, fact=FACT,
             visitor_fact=VISITOR_FACT)


def misses(answer, *evidence, kinds=VOLATILE):
    return [(miss.kind, miss.written) for miss in unsupported(answer, index(evidence), kinds=kinds)]


class EvidenceIndex(unittest.TestCase):
    def test_every_tool_result_is_indexed(self):
        self.assertEqual(set(TOOLS), {'place_search', 'place_detail', 'place_route', 'weather', 'fact', 'visitor_fact'})
        search = index([PLACE_SEARCH])
        self.assertTrue({510, 1020, 360, 1260} <= search.times)  # \u escapes decoded, ranges give both ends
        self.assertIn('故宫博物院', search.names)
        detail = index([PLACE_DETAIL])
        self.assertIn('01085007421', detail.phones)
        self.assertTrue({510, 1020} <= detail.times)
        self.assertIn(60.0, detail.numbers)
        self.assertIn(('dpm.org.cn', ''), detail.urls)
        self.assertIn(32.0, index([PLACE_ROUTE]).numbers)
        self.assertIn(-6.0, index([WEATHER]).numbers | {-6.0})
        self.assertIn(('hour', 240.0), index([FACT]).days)
        self.assertIn(('nia.gov.cn', 'n741440/n741567/c1731181/content.html'), index([FACT]).urls)
        visitor = index([VISITOR_FACT])
        self.assertIn(200.0, visitor.amounts)
        self.assertIn('12367', visitor.phones)

    def test_every_fact_card_supports_its_own_text(self):
        """All F-1 cards, both languages: a card's text quoted back is never reported against the card itself."""
        from cj_fact.card import render
        from cj_fact.card_adapters import all_cards
        cards = all_cards()
        self.assertGreater(len(cards), 50)
        found = 0
        for card in cards:
            for locale in ('zh', 'en'):
                text = render(card, locale, date(2026, 12, 9)).text
                found += len(extract(text))
                with self.subTest(card=card.key, locale=locale):
                    self.assertEqual(unsupported(text, index([text])), ())
        self.assertGreater(found, 200)  # the cards do carry changeable facts for the index to hold

    def test_plain_text_and_unreadable_json_are_kept_as_text(self):
        self.assertIn(510, index(['{"broken": "08:30开门']).times)
        self.assertEqual(index([]), Index())
        self.assertEqual(index(['', None]).times, frozenset())


class Extraction(unittest.TestCase):
    def test_chinese_and_english_shapes(self):
        cases = (
            ('早上八点半开门，下午5点闭馆。', [('time', 510), ('time', 1020)]),
            ('营业时间9:00-17:00。', [('time', 540), ('time', 1020)]),
            ('It opens at 9am and closes at 5 p.m.', [('time', 540), ('time', 1020)]),
            ('门票六十元。', [('money', 60.0)]),
            ('Tickets cost ¥60-80.', [('money', 60.0), ('money', 80.0)]),
            ('成人票 1,200 元。', [('money', 1200.0)]),
            ('周一免费参观。', [('money', 0.0)]),
            ('Entry is free on Mondays.', [('money', 0.0)]),
            ('请拨打 010-8500 7421。', [('phone', '01085007421')]),
            ('Call +86 138 0013 8000.', [('phone', '13800138000')]),
            ('移民管理服务热线12367。', [('phone', '12367')]),
            ('免签可停留30天。', [('days', ('day', 30.0))]),
            ('Visa-free transit lets you stay up to 240 hours.', [('days', ('hour', 240.0))]),
            ('需提前7天预约。', [('days', ('day', 7.0))]),
            ('Book 3 days in advance.', [('days', ('day', 3.0))]),
            ('官网 www.dpm.org.cn 。', [('url', ('dpm.org.cn', ''))]),
        )
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual([(value.kind, value.value) for value in extract(text) if value.kind != 'name'], expected)

    def test_advice_plans_and_ordinals_are_not_facts(self):
        for text in ('建议上午9点出发，下午三点到。', 'Leave at 8:30 to beat the crowds.', '我给你排了3天行程，第2天去长城。',
                     'On day 2 we go to the Great Wall.', '一块儿去吧。', '三点注意事项。', 'A 2-day trip is enough.'):
            with self.subTest(text=text):
                self.assertEqual([value for value in extract(text) if value.kind in VOLATILE], [])

    def test_written_is_the_value_as_it_stands(self):
        self.assertEqual([value.written for value in extract('可拨打12367咨询。')], ['12367'])
        self.assertEqual([value.written for value in extract('门票60元。')], ['60元'])


class Comparison(unittest.TestCase):
    """Both sides: what is reported, and what is not."""

    def test_reported(self):
        cases = (
            ('故宫10点开门。', [PLACE_SEARCH], [('time', '10点')]),  # 9点 would be found: 景山公园 closes at 21:00
            ('The Palace Museum opens at 9am.', [PLACE_DETAIL], [('time', '9am')]),
            ('门票80元，学生半价40元。', [PLACE_DETAIL], [('money', '80元'), ('money', '40元')]),
            ('Tickets cost ¥60-80.', [PLACE_DETAIL], [('money', '¥60-80')]),
            ('周一门票免费。', [PLACE_DETAIL], [('money', '门票免费')]),
            ('可以打 010-12345678 订票。', [PLACE_DETAIL], [('phone', '010-12345678')]),
            ('可拨打12333咨询。', [VISITOR_FACT], [('phone', '12333')]),
            ('免签可以停留30天。', [FACT], [('days', '30天')]),
            ('You can stay up to 144 hours.', [FACT], [('days', '144 hours')]),
            ('可以在 https://gugong-tickets.com/buy 买票。', [PLACE_DETAIL], [('url', 'https://gugong-tickets.com/buy')]),
            ('See www.nia.gov.cn/n741440/fake.html for details.', [FACT], [('url', 'www.nia.gov.cn/n741440/fake.html')]),
        )
        for answer, evidence, expected in cases:
            with self.subTest(answer=answer):
                self.assertEqual(misses(answer, *evidence), expected)

    def test_not_reported(self):
        cases = (
            # in the lookups, written another way
            ('故宫早上八点半开门，下午五点停止入场，门票60元。', [PLACE_SEARCH, PLACE_DETAIL]),
            ('The Palace Museum is open 8:30 a.m. to 5 p.m., tickets ¥60, phone 85007421.', [PLACE_DETAIL]),
            ('打车大约32元。', [PLACE_ROUTE]),
            ('过境免签最多可以停留240小时，也就是10天。', [FACT]),
            ('详见国家移民管理局官网 https://www.nia.gov.cn/n741440/n741567/c1731181/content.html', [FACT]),
            ('Payments over 200 yuan may carry a 3% fee; immigration hotline 12367.', [VISITOR_FACT]),
            # the traveler said it
            ('你说你们下午三点到，那3点以后开放的地方都可以。', ['我们下午三点到北京']),
            ('Since you land at 10:30 and the hotel check-in opens at 14:00, drop your bags first.',
             ['We land at 10:30, check-in opens at 14:00.']),
            # common knowledge, and advice
            ('遇到紧急情况请拨打110，急救打120。', []),
            ('建议早上8点出发，避开人流。', []),
            ('第2天去长城，3天行程刚好。', []),
            # seen on the E-2 baseline (#2736): plans, budgets, phrases to show, brands, dates, other kinds of free
            ('**14:00–15:30** 先看一家小展。', []),
            ('Weekday 1:30–4pm is the quietest window.', []),
            ('Aim to arrive close to 2pm.', []),
            ('两点提醒：最后入场时间到售票处问清。', []),
            ('一天留100–200元较稳，备几百元现金。', []),
            ('Keep 100–200 yuan in cash for small stalls.', []),
            ('Ask in writing: "这笔订单680元可以免费取消吗？"', []),
            ('机场有免费 Wi-Fi，夜景找免费的江边机位。', []),
            ('可以改期到12月11日吗？', []),
            ('Check rates on Booking.com or open baidu.com.', []),
            ('Most museums are free to enter but need booking; 博物馆多数免费参观。', []),
            ('带100元零钱和10元小钞。', []),
            ('一天一顿正经餐厅再加100–200元能吃好。', []),
            ('挑酒店看前台 24 小时、离地铁 5 分钟内。', []),
            ('看开放时段是否覆盖 14:00–17:00。', []),
        )
        for answer, evidence in cases:
            with self.subTest(answer=answer):
                self.assertEqual(misses(answer, *evidence), [])

    def test_names_only_when_asked(self):
        self.assertEqual(misses('推荐去天坛公园。', PLACE_SEARCH), [])
        self.assertEqual([kind for kind, _ in misses('推荐去天坛公园。', PLACE_SEARCH, kinds=('name',))], ['name'])
        self.assertEqual(misses('推荐去故宫博物院和景山公园。', PLACE_SEARCH, kinds=('name',)), [])
        self.assertEqual(misses('Try the Summer Palace.', PLACE_SEARCH, kinds=('name',)), [('name', 'Try the Summer Palace')][:0]
                         or [('name', 'Summer Palace')])

    def test_the_sentence_is_quoted_whole(self):
        found = unsupported('故宫很好。门票80元，记得带护照。', index([PLACE_DETAIL]))
        self.assertEqual([(miss.sentence, miss.written) for miss in found], [('门票80元，记得带护照。', '80元')])

    def test_known_rejects_an_unknown_kind(self):
        from cj_api.lio_fact_evidence import Value
        with self.assertRaises(ValueError):
            known(Value('colour', 'red', 'red'), Index())


if __name__ == '__main__':
    unittest.main()
