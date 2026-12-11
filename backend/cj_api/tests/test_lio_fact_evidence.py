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
WEATHER_SUMMER = json.dumps(dict(status='ok', forecasts=[dict(date='2026-07-10', day_temp=30, night_temp=24, text='晴'),
                                                         dict(date='2026-07-11', day_temp=15, night_temp=7, text='雨')]))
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
        self.assertIn(60.0, detail.prices)
        self.assertIn(('dpm.org.cn', ''), detail.urls)
        route, weather = index([PLACE_ROUTE]), index([WEATHER])
        self.assertIn(32.0, route.prices)  # taxi_cost is a fare
        # C1: a distance, a duration or a temperature is not a price, a stay or a discount
        for found in (route, weather):
            self.assertFalse(found.prices - {32.0} or found.day_numbers or found.percent_numbers)
        self.assertNotIn(8.0, search.prices)  # B5: no number is taken out of 08:30, a date or an id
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

    def test_review_of_2864_reported(self):
        """#2864 review B2–B5: common shapes that were missed, and evidence that was read too loosely."""
        place = json.dumps(dict(name='某馆', opentime='08:30-17:00', date='2026-12-10', location='116.397128,39.916527',
                                id='B0FF30', price=0))
        cases = (
            # B2: a phone right after Chinese text, +86 or 0086 with a landline, a time after a full-width colon
            ('请拨打010-12345678。', [], [('phone', '010-12345678')]),
            ('电话010-12345678。', [], [('phone', '010-12345678')]),
            ('咨询电话为13912345678。', [], [('phone', '13912345678')]),
            ('客服热线400-820-8820。', [], [('phone', '400-820-8820')]),
            ('Call +86-21-6321-1234.', [], [('phone', '+86-21-6321-1234')]),
            ('电话 0086 21 6321 1234。', [], [('phone', '0086 21 6321 1234')]),
            ('开放时间：8:30–17:00', [], [('time', '8:30'), ('time', '17:00')]),
            # B3: only the clause that asks is left out; a ? inside a link is not a question
            ('故宫门票60元，需要我帮你预约吗？', [], [('money', '60元')]),
            ('Tickets are ¥60 and it opens at 8:30 — want me to book?', [], [('time', '8:30'), ('money', '¥60')]),
            ('免签可停留30天，周一闭馆，营业时间9:00-17:00，电话 010-12345678，你还想知道什么？', [],
             [('time', '9:00'), ('time', '17:00'), ('phone', '010-12345678'), ('days', '30天')]),
            ('Buy tickets at https://fake-tickets.cn/buy?id=3 today.', [], [('url', 'https://fake-tickets.cn/buy?id=3')]),
            ('预约网址：https://fake.cn/book?from=lio', [], [('url', 'https://fake.cn/book?from=lio')]),
            # B4: a word in another clause, or a softer "一般 / usually", does not make a price an estimate
            ('门票80元，记得带上护照。', [], [('money', '80元')]),
            ('Tickets cost ¥80; remember to carry your passport.', [], [('money', '¥80')]),
            ('Tickets are ¥80 and many visitors book online.', [], [('money', '¥80')]),
            ('门票80元，部分展厅另收费。', [], [('money', '80元')]),
            ('Entry is ¥80, and some halls are closed.', [], [('money', '¥80')]),
            ('门票80元，上下车注意安全。', [], [('money', '80元')]),
            ('Visa-free stay is 30 days for most passport holders.', [], [('days', '30 days')]),
            ('故宫门票一般是60元。', [], [('money', '60元')]),
            ('The Forbidden City usually opens at 8:30 and closes at 5pm.', [], [('time', '8:30'), ('time', '5pm')]),
            # B5: numbers taken out of a time, a date, a coordinate or an id are not prices or days
            ('门票30元。', [place], [('money', '30元')]),
            ('门票8元。', [place], [('money', '8元')]),
            ('门票17元。', [place], [('money', '17元')]),
            ('需要提前17天预约。', [place], [('days', '17天')]),
            ('免签可停留30天。', [place], [('days', '30天')]),
            # B5: a time with its part of the day is compared exactly
            ('故宫晚上8点半关门。', [place], [('time', '晚上8点半')]),
            ('故宫开到20:30。', [place], [('time', '20:30')]),
            ('The museum closes at 8:30 pm.', [place], [('time', '8:30 pm')]),
            ('It is open until 5 a.m.', [place], [('time', '5 a.m')]),
            # C1: a temperature, a distance or a duration in the lookup is not a price, a stay or a discount
            ('免签可停留30天。', [WEATHER_SUMMER, PLACE_ROUTE], [('days', '30天')]),
            ('The visa-free stay is 15 days.', [WEATHER_SUMMER, PLACE_ROUTE], [('days', '15 days')]),
            ('需提前7天预约。', [WEATHER_SUMMER, PLACE_ROUTE], [('days', '7天')]),
            ('门票30元。', [WEATHER_SUMMER, PLACE_ROUTE], [('money', '30元')]),
            ('Tickets are ¥24.', [WEATHER_SUMMER, PLACE_ROUTE], [('money', '¥24')]),
            ('学生票享受30%优惠。', [WEATHER_SUMMER, PLACE_ROUTE], [('percent', '30%')]),
            ('Refund up to 24 hours before.', [WEATHER_SUMMER, PLACE_ROUTE], [('days', '24 hours')]),
            # C1: a 0 under "ticket_ordering", "ticket_count" or a taxi fare is not free entry
            ('免费参观。', ['{"ticket_ordering":"0","ticket_count":0,"taxi_cost":0}'], [('money', '免费参观')]),
            # C2: a daily opening time is a time, and a daily ticket price is a price
            ('每天9:00-17:00开放。', [], [('time', '9:00'), ('time', '17:00')]),
            ('开放时间：每天9:00-17:00。', [], [('time', '9:00'), ('time', '17:00')]),
            ('营业时间每天10:00-22:00。', [], [('time', '10:00'), ('time', '22:00')]),
            ('每天8点半开门。', [], [('time', '8点半')]),
            ('周二至周日每天9:00开馆。', [], [('time', '9:00')]),
            ('门票每天60元。', [], [('money', '60元')]),
            # notes 1 and 2: a ticket price beside an estimate in another clause; a bare "where"
            ('门票80元，地铁3元左右。', [], [('money', '80元')]),
            ('门票80元，部分时段60元。', [], [('money', '80元')]),
            ('The Palace Museum, where tickets are ¥60, opens at 8:30.', [], [('time', '8:30'), ('money', '¥60')]),
            ('Tickets are ¥60 where I checked.', [], [('money', '¥60')]),
        )
        for answer, evidence, expected in cases:
            with self.subTest(answer=answer):
                self.assertEqual(misses(answer, *evidence), expected)

    def test_review_of_2864_not_reported(self):
        cases = (
            # B5: "前 / 内 / before / within" and a date range are not days of stay or booking
            ('出发前一天去取票。', []), ('12月10日到14日住酒店。', []), ('我预订了10日到14日。', []), ('控制在两小时内。', []),
            ('Arrive 2 hours before your flight.', []), ('酒店前一晚可以免费取消。', []),
            # a whole question still asks; a link with another query is the same page; "3点" may be 15:00
            ('Is your budget under 1,500 or above 3,000 yuan?', []), ('门票是60元吗？', []),
            ('官网 https://www.dpm.org.cn/visit?lang=en', ['https://www.dpm.org.cn/visit']),
            ('故宫3点关门。', ['15:00 停止入场']),
            # seen on the E-2 and E-1–E-5 runs after the B4 change: words that are not money, breakdowns, conditions
            ('想我先帮你理哪一块？', []), ('现在唯一缺的一块是住哪儿。', []), ('我们分两块走。', []),
            ('Ask the bank for ¥10s and ¥20s.', []), ('Keep small notes — 10, 20, 50 yuan — for stalls.', []),
            ('住经济型酒店一晚约150到200元，吃80到100元，市内交通20元左右。', []),
            ('车费大约100–150元，另加10–15元过路费。', []),
            ('带好小面额现金（10元、20元）。', []),
            ('Museum desks ask for it, even where entry is free.', []),
            ('能否提前一天取，请提前问清楚。', []),
            ('Take the train that lands ~11:00 rather than the very first train.', []),
            ('- **Buffer**: add 15–20% for card fees.', []),
            ('机场快轨到三元桥或东直门换地铁。', []), ('Use the metro between stops (~3–7 yuan).', []),
            # C2: a daily allowance is still a budget
            ('每天300元就够。', []), ('吃饭一天50块。', []), ('每日200元。', []),
        )
        for answer, evidence in cases:
            with self.subTest(answer=answer):
                self.assertEqual(misses(answer, *evidence), [])

    def test_the_sourced_cases_of_2788(self):
        """#2864 review B6: the part-two check keeps #2788's `sourced` assertions as they are."""
        tool = '{"name":"上海博物馆","opening_hours":"09:00-17:00","price":0,"booking_days":7}'
        for text in ('It opens at 8:30.', 'It opens at 9am and closes at 6 pm.', 'Tickets are ¥50.', '门票 50 元。',
                     'Students get 50% off.', '需要提前3天预约。', 'Book 3 days in advance.'):
            with self.subTest(stopped=text):
                self.assertEqual(len(misses(text, tool)), 1)
        for text in ('It opens at 9:00 and closes at 17:00.', 'It opens at 9 am and closes at 5pm.', 'Entry is free (0 yuan).',
                     '需要提前7天预约。', 'Book 7 days ahead.', 'Line 2 has 30 stations.', '去2号线。'):
            with self.subTest(through=text):
                self.assertEqual(misses(text, tool), [])
        self.assertEqual(misses('With 300 yuan a day you can eat well.', 'My budget is 300 yuan a day'), [])
        self.assertEqual(misses('Tickets are ¥60 and it opens at 8:30.', 'Tickets 60 yuan; book 7 days ahead; opens 08:30.'), [])
        # Free in the lookup, said as a whole value
        self.assertEqual(misses('周一免费参观。', '{"cost":"免费"}'), [])
        self.assertEqual(misses('Free admission on Mondays.', '{"price":"free"}'), [])
        self.assertEqual(misses('周一免费参观。', '{"note":"免费 Wi-Fi"}'), [('money', '免费参观')])
        # A 0 outside a price field does not make entry free (found re-checking the E-2 counts).
        self.assertEqual(misses('Entry is free.', '{"count":0,"status":0,"cost":"60"}'), [('money', 'Entry is free')])
        self.assertEqual(misses('Entry is free.', '{"ticket_price":0}'), [])

    def test_long_input_stays_fast(self):
        """#2864 review B1: no pattern is tried again from inside a run of digits, spaces, numerals or labels."""
        import time
        for text in ('1' * 50000, ' ' * 50000, '一' * 50000, 'a.' * 25000, '8:30 ' * 10000, '免签1天，' * 10000,
                     '？' * 50000, '60元，' * 10000, '门票60元电话010-12345678开放8:30 ' * 2000,
                     # C3: a numeral before a run of spaces; a run of stops not followed by a space
                     '8' + ' ' * 11998 + 'x', 'a' + '.' * 11998 + 'x', 'a' + '?' * 11998 + 'x'):
            with self.subTest(text=text[:8]):
                started = time.perf_counter()
                unsupported(text, index([text, text * 4]))
                self.assertLess(time.perf_counter() - started, 2.0)
        started = time.perf_counter()
        index(['8' + ' ' * 199998 + 'x'])  # the evidence limit
        self.assertLess(time.perf_counter() - started, 2.0)

    def test_known_rejects_an_unknown_kind(self):
        from cj_api.lio_fact_evidence import Value
        with self.assertRaises(ValueError):
            known(Value('colour', 'red', 'red'), Index())


if __name__ == '__main__':
    unittest.main()
