"""F-2 (#2734): the new chain's fact cards come from the F-1 cards, within a per-turn limit, with sources and check
dates; the #2581, #2437 and #2453 phrasings get the right card. In-memory ports only."""
from datetime import date
import json
import re
import unittest
from unittest import mock

from cj_api.lio_harness import TurnRequest, TurnState, facts, handle_turn
from cj_api.lio_harness.data import HistoryTurn
from cj_api.lio_harness.testing import ports
from cj_fact import card_lookup

DAY = date(2026, 12, 9)


def ask(text):
    return TurnRequest('run-1', 'scope-1', 'message-1', text, 'zh' if re.search('[一-鿿]', text) else 'en', DAY, None)


def turn(text, state=None, answer='好的。'):
    wired = ports([answer], state=state)
    result = handle_turn(ask(text), wired)
    return result, wired.model.requests[0].messages[-1]['content']


class FactCards(unittest.TestCase):
    def test_a_matched_block_is_the_f1_card_with_its_check_date(self):
        result, tail = turn('北京故宫需要提前预约吗')
        self.assertEqual(result.trace['cards'], ['attraction.booking.beijing-palace-museum'])
        self.assertIn('[attraction.booking.beijing-palace-museum] 故宫博物院：需要提前预约。', tail)
        from datetime import date, datetime, timedelta, timezone
        from cj_fact.attraction import load_rules
        # The checked date comes from the catalogue, so a re-check does not edit this test (#2896, 停点 6); it is
        # checked on its own so a wrong date still fails.
        rule, = (r for r in load_rules()['rules'] if r['id'] == 'beijing.palace-museum')
        self.assertLessEqual(date.fromisoformat(rule['checked_on']), datetime.now(timezone(timedelta(hours=8))).date())
        self.assertIn(f"核实于 {rule['checked_on']}", tail)
        self.assertEqual(result.trace['cards_dropped'], [])
        sources = [source for source in result.reply.sources if source.key.startswith('attraction.booking.')]
        self.assertTrue(sources and all(source.title.endswith(f"（{rule['checked_on']}核对）") and source.observed_at is None
                                        for source in sources))

    def test_2453_the_same_name_elsewhere_gets_no_card(self):
        for text in ('台北故宫要预约吗', '台北的故宫博物院几点开门'):
            result, tail = turn(text)
            self.assertNotIn('attraction.booking.beijing-palace-museum', result.trace['cards'])
            self.assertNotIn('[attraction.booking.', tail)

    def test_2581_entry_rules_card_unchanged(self):
        result, tail = turn('我来自智利，旅游12天要签证吗')
        self.assertEqual(result.trace['cards'][0], 'entry-rules')
        self.assertIn('持智利普通护照', tail)
        said = TurnState(history=(HistoryTurn('traveler', 'Do I need a visa for China?'),
                                  HistoryTurn('lio', 'Which country issued your passport?')))
        result, tail = turn('Kenya', said, 'ok')
        self.assertEqual(result.trace['cards'][0], 'entry-rules')
        self.assertIn('12367', tail)

    def test_2437_a_named_city_gets_its_own_card_from_the_tool(self):
        ok, payload = card_lookup.call({'topic': 'booking.passport_booking', 'city': '北京'}, DAY, 'zh')
        self.assertTrue(ok)
        self.assertIn('booking.passport_booking.beijing-badaling-passport', [card['key'] for card in payload['cards']])
        ok, payload = card_lookup.call({'topic': 'transport', 'city': 'Chengdu'}, DAY, 'en')
        self.assertEqual(payload['cards'][0]['key'], 'transport.chengdu-metro-qr')

    def test_the_per_turn_limit_drops_cards_in_order_and_says_which(self):
        with mock.patch.object(facts, 'MAX_CHARS', 20):
            result, tail = turn('北京故宫需要提前预约吗')
        self.assertEqual(result.trace['cards'], [])
        self.assertEqual(result.trace['cards_dropped'], ['attraction.booking.beijing-palace-museum'])
        self.assertNotIn('Fact cards', tail)
        with mock.patch.object(facts, 'MAX_CARDS', 0):
            result, _ = turn('北京故宫需要提前预约吗')
        self.assertEqual((result.trace['cards'], result.trace['cards_dropped']), ([], ['attraction.booking.beijing-palace-museum']))

    def test_without_the_card_catalogue_the_old_block_is_used(self):
        with mock.patch.object(facts, '_fact_cards', return_value={}):
            result, tail = turn('北京故宫需要提前预约吗')
        self.assertEqual(result.trace['cards'], ['beijing.palace-museum'])
        self.assertIn('[beijing.palace-museum] ', tail)

    def test_a_broken_card_catalogue_falls_back_to_the_old_block(self):
        import cj_fact.card_adapters
        with mock.patch.object(cj_fact.card_adapters, 'all_cards', side_effect=KeyError('title')):
            result, tail = turn('北京故宫需要提前预约吗')
        self.assertEqual(result.trace['cards'], ['beijing.palace-museum'])

    def _routed(self, text, cards):
        from dataclasses import replace
        from cj_api.lio_harness import router
        from cj_api.lio_harness.gate import safety_gate
        request, state = ask(text), TurnState()
        route = router.route_intent(request, state, safety_gate(request, state))
        intent = route.intent
        # The intent table gets `cards` in M's PR; a stand-in row carries it here.
        stub = type('Row', (), {**{name: getattr(intent, name) for name in intent.__dataclass_fields__}, 'cards': cards})()
        return request, state, replace(route, intent=stub)

    def test_an_intent_row_names_cards_and_they_come_first(self):
        overstay = 'entry.stay_overstay.stay-overstay'
        request, state, route = self._routed('北京故宫需要提前预约吗', (overstay,))
        cards, dropped = facts.collect_cards_and_dropped(request, state, route)
        self.assertEqual([card.key for card in cards], [overstay, 'attraction.booking.beijing-palace-museum'])
        self.assertEqual(dropped, ())
        self.assertIn('公安机关出入境管理', cards[0].text)
        # The checked date comes from the catalogue, so a re-check does not edit this test (#2931, 停点 6 reminders 720);
        # it is checked on its own below so a wrong or stale date still fails.
        from datetime import date, datetime, timedelta, timezone
        from cj_fact.travel import load_catalogue
        entry, = (e for e in load_catalogue()['entries'] if e['id'] == 'travel.stay-overstay')
        checked = date.fromisoformat(entry['checked_on'])
        self.assertLessEqual(checked, datetime.now(timezone(timedelta(hours=8))).date())
        self.assertEqual(date.fromisoformat(entry['expires_on']) - checked, timedelta(days=30))
        self.assertTrue(cards[0].sources and all(source.observed_at is None
                                                 and source.title.endswith(f"（{entry['checked_on']}核对）")
                                                 for source in cards[0].sources))
        # Named by the row and matched by the words: once.
        request, state, route = self._routed('北京故宫需要提前预约吗', ('attraction.booking.beijing-palace-museum',))
        cards, _ = facts.collect_cards_and_dropped(request, state, route)
        self.assertEqual([card.key for card in cards], ['attraction.booking.beijing-palace-museum'])

    def test_an_unknown_key_or_no_catalogue_does_not_fail_the_turn(self):
        request, state, route = self._routed('你好', ('entry.nope.nope',))
        with self.assertLogs('cj_usage.audit', 'INFO') as logged:
            cards, _ = facts.collect_cards_and_dropped(request, state, route)
        self.assertEqual(cards, ())
        self.assertIn('LIO_HARNESS_INTENT_CARD_MISSING code=unknown_key', logged.output[-1])
        import cj_fact.card_adapters
        request, state, route = self._routed('你好', ('entry.stay_overstay.stay-overstay',))
        with mock.patch.object(cj_fact.card_adapters, 'all_cards', side_effect=KeyError('title')):
            cards, _ = facts.collect_cards_and_dropped(request, state, route)
        self.assertEqual(cards, ())

    def test_past_the_hard_deadline_the_named_card_is_the_official_channel(self):
        from dataclasses import replace as replaced
        request, state, route = self._routed('你好', ('entry.stay_overstay.stay-overstay',))
        late = replaced(request, today=date(2027, 1, 8))
        cards, _ = facts.collect_cards_and_dropped(late, state, route)
        self.assertEqual([card.key for card in cards], ['entry.stay_overstay.stay-overstay'])
        self.assertIn('12367', cards[0].text)
        self.assertNotIn('illegal residence', cards[0].text)

    def test_without_domains_leaves_out_keyword_cards_of_those_domains(self):
        overstay = 'entry.stay_overstay.stay-overstay'
        visa_free = 'entry.visa_free_stay_period.visa-free-stay-periods'
        text = '我免签入境的，240小时过境，停留期过了两天怎么办，北京故宫需要提前预约吗'
        request, state, route = self._routed(text, (overstay,))
        default, _ = facts.collect_cards_and_dropped(request, state, route)
        self.assertEqual(default, facts.collect_cards_and_dropped(request, state, route, without_domains=())[0])
        self.assertIn(visa_free, [card.key for card in default])
        with self.assertLogs('cj_usage.audit', 'INFO') as logged:
            cards, dropped = facts.collect_cards_and_dropped(request, state, route, without_domains=('entry',))
        keys = [card.key for card in cards]
        self.assertNotIn(visa_free, keys)
        self.assertEqual(keys[0], overstay)  # named by the row: an entry card, still carried
        self.assertIn('attraction.booking.beijing-palace-museum', keys)  # another domain matched by the same words
        self.assertEqual(dropped, ())  # left out, not dropped at the limit
        self.assertIn('LIO_HARNESS_CARDS_LEFT_OUT domains=entry count=1 unknown=0', logged.output[-1])
        self.assertEqual(facts.collect_cards(request, state, route, without_domains=('entry',)), cards)

    def test_without_domains_leaves_out_blocks_it_cannot_place(self):
        import cj_fact.card_adapters
        request, state, route = self._routed('我免签入境的，停留期过了两天怎么办，北京故宫需要提前预约吗', ())
        with mock.patch.object(cj_fact.card_adapters, 'all_cards', side_effect=KeyError('title')):
            fallback, _ = facts.collect_cards_and_dropped(request, state, route)
            self.assertTrue(fallback)  # the old block text, as before
            with self.assertLogs('cj_usage.audit', 'INFO') as logged:
                cards, _ = facts.collect_cards_and_dropped(request, state, route, without_domains=('entry',))
        self.assertEqual(cards, ())
        self.assertIn('unknown=%d' % len(fallback), logged.output[-1])

    def test_collect_cards_keeps_its_signature(self):
        from cj_api.lio_harness import router
        from cj_api.lio_harness.gate import safety_gate
        request, state = ask('北京故宫需要提前预约吗'), TurnState()
        route = router.route_intent(request, state, safety_gate(request, state))
        cards = facts.collect_cards(request, state, route)
        self.assertIsInstance(cards, tuple)
        self.assertEqual([card.key for card in cards], ['attraction.booking.beijing-palace-museum'])
        json.dumps([card.text for card in cards])


if __name__ == '__main__':
    unittest.main()
