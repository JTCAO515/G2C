"""Unit and integration tests for deterministic `steps` card production (#2836, U-1)."""
from datetime import date
from decimal import Decimal
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator

from cj_api.i18n_locales import SUPPORTED_LOCALES, SWITCH_7LANG, SWITCH_ENABLED_LOCALES
from cj_api.lio_harness import TurnRequest, TurnState, cards, switch, turn
from cj_api.lio_harness.compose import compose
from cj_api.lio_harness.data import City, Draft, DriverCard, Problem, ShowCard, StepsCard, ToolCall, ToolResult
from cj_api.lio_harness.testing import ports

HERE = Path(__file__).resolve().parent
SCHEMA = json.loads((HERE / 'lio_card_catalog.schema.v1.json').read_text(encoding='utf-8'))
DAY = date(2026, 12, 22)
ALL_7LANG = {SWITCH_7LANG: 'on', SWITCH_ENABLED_LOCALES: ','.join(SUPPORTED_LOCALES)}
EXTRA_LOCALES = ('fr', 'ja', 'ru', 'es', 'ko', 'de')

RIDE = {'line': '地铁2号线', 'board': '积水潭', 'alight': '前门', 'exit': 'C口'}
PLACES = {'Yu Garden (1)': '豫园', 'The Bund (2)': '外滩'}


def _place_route_result(
    *,
    mode='walking',
    outcome='ok',
    origin_id='Yu Garden (1)',
    dest_id='The Bund (2)',
    distance='2350',
    duration='1800',
    observed_format=True,
    routes_override=None,
    query_override=None,
):
    query = query_override if query_override is not None else {
        'kind': 'RouteQuery',
        'mode': mode,
        'origin': {'provider_id': origin_id, 'coordinate_role': 'entrance',
                   'coordinate': {'raw': '121.492156,31.227252'}},
        'destination': {'provider_id': dest_id, 'coordinate_role': 'poi_center',
                        'coordinate': {'raw': '121.490317,31.240018'}},
    }
    def _obs(value, unit):
        if value is None:
            return {'state': 'absent', 'value': None} if observed_format else None
        if observed_format:
            return {'state': 'present', 'value': {'raw': value, 'value': value, 'unit': unit}}
        return {'value': value}
    route_row = {
        'query': query,
        'distance': _obs(distance, 'm'),
        'duration': _obs(duration, 's'),
        'time_semantics': 'provider_estimate_at_query_time',
        'future_guaranteed': False,
    }
    return {
        'outcome': outcome,
        'places': [],
        'query': query,
        'routes': routes_override if routes_override is not None else [route_row],
    }


def _wrap(name, tool, result):
    return json.dumps({'results': [{'index': 0, 'name': name, 'tool': tool, 'result': result}]}, ensure_ascii=False)


def _place_search_evidence(items):
    return _wrap('place_search', 'place', {'outcome': 'ok', 'places': items, 'query': {}, 'routes': []})


def _ask(text, locale='en'):
    return TurnRequest('run-steps', 'scope-steps', 'msg-steps', text, locale, DAY)


class StepsFromTransitTest(unittest.TestCase):
    def test_chinese_english_and_schema_round_trip(self):
        validator = Draft202012Validator(SCHEMA)
        zh_card = cards.steps_from_route({'rides': [RIDE]}, destination_zh='箭楼', locale='zh')
        self.assertEqual(zh_card, StepsCard(('在积水潭乘地铁2号线，到前门下车', '从C口出站，前往箭楼'), '箭楼'))
        en_card = cards.steps_from_route({'rides': [dict(RIDE, exit=None)]}, destination_zh='箭楼', locale='en')
        self.assertEqual(en_card, StepsCard(('Take 地铁2号线 from 积水潭 to 前门', 'From 前门 and walk to 箭楼'), '箭楼'))
        for card in (zh_card, en_card):
            wire = cards.wire(cards.effect((card,)))
            self.assertEqual(wire['version'], 'cards.1')
            self.assertEqual(list(validator.iter_errors(wire['cards'][0])), [])

    def test_wrapped_transit_tool_payload(self):
        wrapped = json.loads(_wrap('transit_route', 'transit.1', {'rides': [RIDE]}))
        card = cards.steps_from_route(wrapped, destination_zh='箭楼', locale='zh')
        self.assertEqual(card, StepsCard(('在积水潭乘地铁2号线，到前门下车', '从C口出站，前往箭楼'), '箭楼'))

    def test_two_to_six_steps_boundary(self):
        # 1 ride + exit (no destination_zh) => 2 steps (valid)
        self.assertEqual(
            cards.steps_from_route({'rides': [RIDE]}, locale='zh'),
            StepsCard(('在积水潭乘地铁2号线，到前门下车', '从C口出站'), None),
        )
        # 5 rides + walk to destination => 6 steps (valid)
        six = cards.steps_from_route({'rides': [RIDE] * 5}, destination_zh='箭楼', locale='zh')
        self.assertIsNotNone(six)
        self.assertEqual(len(six.steps), 6)
        # 6 rides + walk => 7 steps (rejected)
        self.assertIsNone(cards.steps_from_route({'rides': [RIDE] * 6}, destination_zh='箭楼', locale='zh'))
        # 1 ride with no exit and no destination => 1 step (rejected)
        self.assertIsNone(cards.steps_from_route({'rides': [dict(RIDE, exit=None)]}, locale='zh'))
        # 2 rides with no exit and no destination => 2 steps (valid)
        two = cards.steps_from_route({'rides': [dict(RIDE, exit=None)] * 2}, locale='zh')
        self.assertEqual(len(two.steps), 2)
        # Empty / missing fields / explicit non-ok outcome => rejected
        self.assertIsNone(cards.steps_from_route({'rides': []}, destination_zh='箭楼'))
        for bad_outcome in ('binding_mismatch', 'no_results', None):
            self.assertIsNone(cards.steps_from_route({'outcome': bad_outcome, 'rides': [RIDE]}, destination_zh='箭楼'))
        self.assertEqual(
            cards.steps_from_route({'outcome': 'ok', 'rides': [RIDE]}, destination_zh='箭楼', locale='zh'),
            StepsCard(('在积水潭乘地铁2号线，到前门下车', '从C口出站，前往箭楼'), '箭楼'),
        )
        for field in ('line', 'board', 'alight'):
            self.assertIsNone(cards.steps_from_route({'rides': [dict(RIDE, **{field: ''})]}, destination_zh='箭楼'))
            self.assertIsNone(cards.steps_from_route({'rides': [dict(RIDE, **{field: None})]}, destination_zh='箭楼'))


class StepsFromPlaceRouteTest(unittest.TestCase):
    def test_walking_driving_and_metric_combinations(self):
        validator = Draft202012Validator(SCHEMA)
        walk_zh = cards.steps_from_route(_place_route_result(), locale='zh', places=PLACES)
        self.assertEqual(walk_zh, StepsCard(('从豫园出发，步行约2.4公里、约30分钟', '前往外滩（查询时估算）'), '外滩'))
        drive_en = cards.steps_from_route(
            _place_route_result(mode='driving', distance='850', duration='3720', observed_format=False),
            locale='en',
            places=PLACES,
        )
        self.assertEqual(drive_en, StepsCard(('Start from 豫园, drive about 850 m (about 1 hr 2 min)',
                                              'Head to 外滩 (estimate at query time)'), '外滩'))
        dist_only = cards.steps_from_route(_place_route_result(distance='2000', duration=None), locale='zh', places=PLACES)
        self.assertEqual(dist_only.steps[0], '从豫园出发，步行约2公里')
        dur_only = cards.steps_from_route(_place_route_result(distance=None, duration='45'), locale='en', places=PLACES)
        self.assertEqual(dur_only.steps[0], 'Start from 豫园, walk about 1 min')
        no_metrics = cards.steps_from_route(_place_route_result(distance=None, duration=None), locale='zh', places=PLACES)
        self.assertEqual(no_metrics, StepsCard(('从豫园出发，步行', '前往外滩（查询时估算）'), '外滩'))
        round_up_zh = cards.steps_from_route(_place_route_result(distance='999.6', duration=None), locale='zh', places=PLACES)
        self.assertEqual(round_up_zh.steps[0], '从豫园出发，步行约1.0公里')
        round_up_en = cards.steps_from_route(_place_route_result(distance='999.6', duration=None), locale='en', places=PLACES)
        self.assertEqual(round_up_en.steps[0], 'Start from 豫园, walk about 1.0 km')
        self.assertEqual(cards._format_distance(Decimal('999.6'), True), '1.0公里')
        self.assertEqual(cards._format_distance(Decimal('999.6'), False), '1.0 km')
        self.assertEqual(cards._format_distance(Decimal('999.4'), True), '999米')
        self.assertEqual(cards._format_distance(Decimal('999.4'), False), '999 m')
        for card in (walk_zh, drive_en, dist_only, dur_only, no_metrics, round_up_zh, round_up_en):
            wire = cards.wire(cards.effect((card,)))
            self.assertEqual(list(validator.iter_errors(wire['cards'][0])), [])

    def test_missing_endpoints_empty_mismatch_and_invalid_inputs_return_none(self):
        # Missing place lookup => never leaks provider_id label or supplier ID
        self.assertIsNone(cards.steps_from_route(_place_route_result(), locale='zh'))
        self.assertIsNone(cards.steps_from_route(_place_route_result(), locale='zh', places={'Yu Garden (1)': '豫园'}))
        # Non-ok outcome / empty routes / invalid mode
        self.assertIsNone(cards.steps_from_route(_place_route_result(outcome='binding_mismatch'), places=PLACES))
        self.assertIsNone(cards.steps_from_route(_place_route_result(outcome='no_results'), places=PLACES))
        self.assertIsNone(cards.steps_from_route(_place_route_result(routes_override=[]), places=PLACES))
        self.assertIsNone(cards.steps_from_route(_place_route_result(mode='helicopter'), places=PLACES))
        # Mismatched top-level query vs route query
        mismatch = _place_route_result()
        mismatch['query'] = dict(mismatch['query'], mode='driving')
        self.assertIsNone(cards.steps_from_route(mismatch, places=PLACES))
        # Corrupt non-dict or None query in routes[0] or top-level result must not be silently skipped
        for bad_query in ('corrupt', None):
            corrupt_route = _place_route_result()
            corrupt_route['routes'][0]['query'] = bad_query
            self.assertIsNone(cards.steps_from_route(corrupt_route, places=PLACES))
            corrupt_top = _place_route_result()
            corrupt_top['query'] = bad_query
            self.assertIsNone(cards.steps_from_route(corrupt_top, places=PLACES))
        # Mismatched endpoint coordinate or coordinate_role between top_query and route_query
        for end in ('origin', 'destination'):
            bad_role = _place_route_result()
            bad_role['routes'][0]['query'] = dict(
                bad_role['routes'][0]['query'],
                **{end: dict(bad_role['routes'][0]['query'][end], coordinate_role='exit')},
            )
            self.assertIsNone(cards.steps_from_route(bad_role, places=PLACES))
            bad_coord = _place_route_result()
            bad_coord['routes'][0]['query'] = dict(
                bad_coord['routes'][0]['query'],
                **{end: dict(bad_coord['routes'][0]['query'][end], coordinate={'raw': '121.500000,31.250000'})},
            )
            self.assertIsNone(cards.steps_from_route(bad_coord, places=PLACES))
        # Non-estimate time_semantics or future_guaranteed not strictly False
        for target_top in (False, True):
            for bad_sem in ('guaranteed', 'provider_route_at_query_time', None):
                bad_ts = _place_route_result()
                (bad_ts if target_top else bad_ts['routes'][0])['time_semantics'] = bad_sem
                self.assertIsNone(cards.steps_from_route(bad_ts, places=PLACES))
            for bad_fg in (True, 0, None, 'false'):
                bad_fg_res = _place_route_result()
                (bad_fg_res if target_top else bad_fg_res['routes'][0])['future_guaranteed'] = bad_fg
                self.assertIsNone(cards.steps_from_route(bad_fg_res, places=PLACES))
        # Negative or wrong-unit quantity
        bad_unit = _place_route_result()
        bad_unit['routes'][0]['distance'] = {'state': 'present', 'value': {'raw': '100', 'value': '100', 'unit': 's'}}
        self.assertIsNone(cards.steps_from_route(bad_unit, places=PLACES))
        self.assertIsNone(cards.steps_from_route(_place_route_result(distance='-10'), places=PLACES))
        # Non-route / empty inputs
        for junk in (None, '', [], {}, {'outcome': 'ok', 'routes': 'bad'}):
            self.assertIsNone(cards.steps_from_route(junk, places=PLACES))

    def test_wrapped_transit_survives_subsequent_place_binding_mismatch(self):
        transit_card = StepsCard(('在积水潭乘地铁2号线，到前门下车', '从C口出站，前往箭楼'), '箭楼')
        wrapped_keep = {'results': [
            {'name': 'transit_route', 'tool': 'transit.1', 'result': {'rides': [RIDE]}},
            {'name': 'place_route', 'tool': 'place', 'result': _place_route_result(outcome='binding_mismatch', routes_override=[])},
        ]}
        self.assertEqual(cards.steps_from_route(wrapped_keep, destination_zh='箭楼', locale='zh', places=PLACES), transit_card)
        wrapped_clear = {'results': [
            {'name': 'place_route', 'tool': 'place', 'result': _place_route_result()},
            {'name': 'place_route', 'tool': 'place', 'result': _place_route_result(outcome='binding_mismatch', routes_override=[])},
        ]}
        self.assertIsNone(cards.steps_from_route(wrapped_clear, locale='zh', places=PLACES))
        wrapped_prefer = {'results': [
            {'name': 'transit_route', 'tool': 'transit.1', 'result': {'rides': [RIDE]}},
            {'name': 'place_route', 'tool': 'place', 'result': _place_route_result()},
        ]}
        self.assertEqual(cards.steps_from_route(wrapped_prefer, destination_zh='箭楼', locale='zh', places=PLACES), transit_card)

    def test_exact_length_boundaries_and_rejection(self):
        # Exact 80-char step line passes; 81 fails
        dest_ok = '终' * 40
        # zh step 1: "在" (1) + board + "乘" (1) + line (1) + "，到" (2) + alight (1) + "下车" (2) => overhead 8 chars
        board_72 = '站' * 72
        card_80 = cards.steps_from_route(
            {'rides': [{'line': '线', 'board': board_72, 'alight': '东', 'exit': 'A'}]},
            destination_zh=dest_ok,
            locale='zh',
        )
        self.assertIsNotNone(card_80)
        self.assertEqual(len(card_80.steps[0]), 80)
        self.assertEqual(len(card_80.destination_zh), 40)
        self.assertEqual(cards.check('steps', cards.values_of(card_80)), ())
        self.assertIsNone(cards.steps_from_route(
            {'rides': [{'line': '线', 'board': '站' * 73, 'alight': '东', 'exit': 'A'}]},
            destination_zh=dest_ok,
            locale='zh',
        ))
        self.assertIsNone(cards.steps_from_route({'rides': [RIDE]}, destination_zh='终' * 41, locale='zh'))
        # Line break / zero-width char rejected
        self.assertIsNone(cards.steps_from_route(
            {'rides': [dict(RIDE, board='积水\n潭')]}, destination_zh='箭楼', locale='zh'))
        self.assertIsNone(cards.steps_from_route(
            {'rides': [dict(RIDE, board='积水\u200b潭')]}, destination_zh='箭楼', locale='zh'))


class StepsForbiddenContentTest(unittest.TestCase):
    def test_rejects_internal_ids_coordinates_and_unverified_fares(self):
        bad_values = (
            '前往B0FFFAB6J2',
            'b0fffab6j2',
            'B0fffab6j2',
            'B0FFFAB6J2_exit',
            'exit_b0fffab6j2',
            'B0FFFAB6J2-exit',
            'go to B00155LJ6V',
            'op-58cf2af709a06046',
            'pl_bj_sample_stay_a',
            'provider_id: 123',
            'https://uri.amap.com/navigation',
            '121.492156,31.227252',
            '１２１．４９２１５６，３１．２２７２５２',
            '39.9080, 116.3970',
            'gcj-02 point',
            'bd-09 point',
            'wgs-84 point',
            'lat: 31.22',
            'lat:31.22',
            'lon: 121.49',
            'lng: 121.49',
            'latitude: 31.22',
            'longitude: 121.49',
            '票价5元',
            '约15元',
            '4.5 元',
            '¥30',
            '￥30',
            'CNY 50',
            'CNY50',
            '50CNY',
            'ＣＮＹ５０',
            'RMB15',
            '15RMB',
            'USD20',
            '20USD',
            'EUR10',
            'fare12',
            '12fare',
            'fares10',
            'fare: 12',
            'ticket price 10',
            'ticket price10',
        )
        for text in bad_values:
            with self.subTest(text=text):
                self.assertEqual(cards.check('steps', {'steps': [text, '抵达外滩']}), ('card:not_allowed:steps',))
                self.assertEqual(cards.check('steps', {'steps': ['坐地铁', '抵达外滩'], 'destination_zh': text}),
                                 ('card:not_allowed:destination_zh',))
                self.assertIsNone(cards.steps_from_route(_place_route_result(), origin_name=text, places=PLACES))

    def test_allows_legitimate_station_and_line_names(self):
        for name in (
            '三元桥', '元大都城垣遗址公园', 'Bus B10', 'B01路', 'Exit B01', 'M100',
            'Farewell Park', 'Ticket Hall Exit B', 'Europe Square', 'Flat: 3', 'Salon: Exit B',
        ):
            with self.subTest(name=name):
                self.assertEqual(cards.check('steps', {'steps': [f'从{name}出发', '前往外滩']}), ())
                self.assertEqual(cards.check('steps', {'steps': [name, '前往外滩']}), ())

    def test_bad_steps_card_dropped_alone_and_preserves_text(self):
        good_driver = DriverCard('外滩', '中山东一路')
        bad_steps = StepsCard(('121.492156,31.227252', '票价10元'), '外滩')
        trace = {}
        reply = compose('Walk east along Nanjing Road.', show=(bad_steps, good_driver), trace=trace)
        self.assertEqual(reply.text, 'Walk east along Nanjing Road.')
        self.assertEqual(reply.cards, (good_driver,))
        self.assertEqual(trace['show_dropped'], [{'kind': 'steps', 'codes': ['card:not_allowed:steps']}])

    def test_seven_locale_fallback_uses_english_never_zh(self):
        with patch.dict(os.environ, ALL_7LANG, clear=True):
            en_card = cards.steps_from_route(_place_route_result(), locale='en', places=PLACES)
            zh_card = cards.steps_from_route(_place_route_result(), locale='zh-Hans', places=PLACES)
            self.assertEqual(zh_card.steps[0], '从豫园出发，步行约2.4公里、约30分钟')
            for locale in EXTRA_LOCALES:
                card = cards.steps_from_route(_place_route_result(), locale=locale, places=PLACES)
                self.assertIsNotNone(card, locale)
                self.assertEqual(len(card.steps), 2, locale)
                self.assertNotEqual(card.steps[0], en_card.steps[0], f'{locale} silently fell back to English')
                self.assertNotEqual(card.steps[0], zh_card.steps[0], f'{locale} leaked Chinese')
                self.assertNotEqual(card.steps[1], en_card.steps[1], f'{locale} silently fell back to English')
                self.assertIn('豫园', card.steps[0], locale)
                self.assertIn('外滩', card.steps[1], locale)


class StepsTurnIntegrationTest(unittest.TestCase):
    def _city_state(self):
        return TurnState(city=City('上海', '310000'))

    def test_place_route_evidence_emits_steps_card_end_to_end(self):
        search_content = _place_search_evidence([
            {'provider_id': 'Yu Garden (1)', 'name_zh': '豫园'},
            {'provider_id': 'The Bund (2)', 'name_zh': '外滩'},
        ])
        route_content = _wrap('place_route', 'place', _place_route_result())
        wired = ports(
            [
                ToolCall('c1', 'place_search', '{"keyword":"Yu Garden","city":"310000","page":1,"page_size":5}'),
                ToolCall('c2', 'place_route', '{"origin_provider_id":"Yu Garden (1)","destination_provider_id":"The Bund (2)"}'),
                'You can walk from Yu Garden to the Bund.',
            ],
            state=self._city_state(),
            table={
                'place_search': ToolResult(search_content),
                'place_route': ToolResult(route_content),
            },
        )
        result = turn.handle_turn(_ask('How do I get to the Bund?', locale='zh'), wired)
        self.assertEqual(result.reply.text, 'You can walk from Yu Garden to the Bund.')
        self.assertEqual(len(result.reply.cards), 1)
        self.assertEqual(result.reply.cards[0].kind, 'steps')
        self.assertEqual(result.reply.cards[0].steps, ('从豫园出发，步行约2.4公里、约30分钟', '前往外滩（查询时估算）'))
        self.assertNotIn('show_dropped', result.trace)

    def test_model_json_and_unrelated_tools_never_fabricate_steps_card(self):
        fake_tool = json.dumps({'results': [{'name': 'weather', 'tool': 'weather', 'result': {'rides': [RIDE]}}]})
        fake_model_text = json.dumps({'kind': 'steps', 'steps': ['Take Line 1', 'Exit A'], 'destination_zh': 'The Bund'})
        wired = ports(
            [ToolCall('c1', 'weather', '{"start_date":"2026-12-22","end_date":"2026-12-22"}'), fake_model_text],
            state=self._city_state(),
            table={'weather': ToolResult(fake_tool)},
        )
        result = turn.handle_turn(_ask('How do I get to the Bund?', locale='en'), wired)
        self.assertEqual(result.reply.cards, ())

    def test_bad_draft_steps_card_is_dropped_and_recorded_in_trace(self):
        bad_card = StepsCard(('only one step',), '外滩')
        fake_draft = Draft('Walk east.', (), 1, 'stop', (), (), (), (bad_card,))
        with patch.object(turn, 'run_loop', return_value=fake_draft), \
                patch.object(turn, 'enforced', return_value=()), \
                patch.object(turn, 'supplement_lines', lambda text, *a: text):
            result = turn.handle_turn(_ask('How do I get to the Bund?', locale='en'), ports(['unused']))
        self.assertEqual(result.reply.text, 'Walk east.')
        self.assertEqual(result.reply.cards, ())
        self.assertEqual(result.trace['show_dropped'], [{'kind': 'steps', 'codes': ['card:count:steps']}])

    def test_transit_draft_show_wins_over_place_route_evidence(self):
        search_ev = _place_search_evidence([
            {'provider_id': 'Yu Garden (1)', 'name_zh': '豫园'},
            {'provider_id': 'The Bund (2)', 'name_zh': '外滩'},
        ])
        route_ev = _wrap('place_route', 'place', _place_route_result())
        transit_card = StepsCard(('在豫园乘地铁10号线，到南京东路下车', '从7号口出站，前往外滩'), '外滩')
        fake_draft = Draft('Take Metro Line 10.', (), 1, 'stop', (), (), (search_ev, route_ev), (transit_card,))
        with patch.object(turn, 'run_loop', return_value=fake_draft), \
                patch.object(turn, 'enforced', return_value=()), \
                patch.object(turn, 'supplement_lines', lambda text, *a: text):
            result = turn.handle_turn(_ask('How do I get to the Bund?', locale='zh'), ports(['unused']))
        self.assertEqual(result.reply.cards, (transit_card,))

    def test_binding_mismatch_clears_earlier_place_route_card(self):
        search_ev = _place_search_evidence([
            {'provider_id': 'Yu Garden (1)', 'name_zh': '豫园'},
            {'provider_id': 'The Bund (2)', 'name_zh': '外滩'},
        ])
        good_ev = _wrap('place_route', 'place', _place_route_result())
        bad_ev = _wrap('place_route', 'place', _place_route_result(outcome='binding_mismatch', routes_override=[]))
        self.assertIsNone(cards.steps_from_evidence((search_ev, good_ev, bad_ev), locale='zh'))
        # Explicit non-ok outcome on transit_route is rejected in steps_from_evidence too
        bad_transit_ev = _wrap('transit_route', 'transit.1', {'outcome': 'binding_mismatch', 'rides': [RIDE]})
        self.assertIsNone(cards.steps_from_evidence((bad_transit_ev,), locale='zh'))

    def test_conflicting_place_labels_do_not_build_steps_card(self):
        search_a = _place_search_evidence([
            {'provider_id': 'Yu Garden (1)', 'name_zh': '豫园'},
            {'provider_id': 'The Bund (2)', 'name_zh': '外滩'},
        ])
        search_b = _place_search_evidence([{'provider_id': 'Yu Garden (1)', 'name_zh': '别处'}])
        route_ev = _wrap('place_route', 'place', _place_route_result())
        self.assertIsNone(cards.steps_from_evidence((search_a, search_b, route_ev), locale='zh'))

    def test_retry_keeps_steps_card_from_attempt_zero_evidence(self):
        search_ev = _place_search_evidence([
            {'provider_id': 'Yu Garden (1)', 'name_zh': '豫园'},
            {'provider_id': 'The Bund (2)', 'name_zh': '外滩'},
        ])
        route_ev = _wrap('place_route', 'place', _place_route_result())
        drafts = [
            Draft('first try', (), 1, 'stop', (), (), (search_ev, route_ev), ()),
            Draft('Walk to the Bund.', (), 1, 'stop', (), (), (search_ev, route_ev), ()),
        ]
        verdicts = [(Problem('again', 'retry please', 'retry'),), ()]
        with patch.object(turn, 'run_loop', side_effect=drafts), \
                patch.object(turn, 'enforced', side_effect=verdicts), \
                patch.object(turn, 'supplement_lines', lambda text, *a: text):
            result = turn.handle_turn(_ask('How do I get to the Bund?', locale='en'), ports(['unused'] * 4))
        self.assertEqual(result.trace['outcome'], 'answered_after_retry')
        self.assertEqual(result.reply.cards[0].kind, 'steps')
        self.assertEqual(result.reply.cards[0].destination_zh, '外滩')

    def test_no_conflict_with_ask_local_help_tasting_stripped_or_no_driver_card(self):
        search_ev = _place_search_evidence([
            {'provider_id': 'Yu Garden (1)', 'name_zh': '豫园'},
            {'provider_id': 'The Bund (2)', 'name_zh': '外滩'},
        ])
        route_ev = _wrap('place_route', 'place', _place_route_result())
        route_draft = Draft('Walk to the Bund.', (), 1, 'stop', (), (), (search_ev, route_ev), ())

        # 1. Conservative ask_card tier carries no steps card
        block = (Problem('again', 'stop', 'block'),)
        with patch.object(turn, 'run_loop', return_value=route_draft), \
                patch.object(turn, 'enforced', return_value=block):
            cons = turn.handle_turn(_ask('How do I get to the Bund?', locale='en'),
                                    ports(['unused'] * 6, state=self._city_state(), shows_cards=True))
        self.assertTrue(cons.reply.conservative)
        self.assertFalse(any(c.kind == 'steps' for c in cons.reply.cards))

        # 2. Fixed lead / local_help turn carries no steps card
        with patch.dict(os.environ, {switch.LOCAL_HELP_CARD: '1'}), \
                patch.object(turn, 'run_loop', return_value=route_draft), \
                patch.object(turn, 'enforced', return_value=()):
            fixed = turn.handle_turn(_ask('酒店着火了', locale='zh'), ports(['请立即撤离。'], shows_cards=True))
        self.assertFalse(any(c.kind == 'steps' for c in fixed.reply.cards))

        # 3. tasting_stripped turn carries no steps card
        allergy_state = TurnState(city=City('上海', '310000'))
        with patch.object(turn, 'run_loop', return_value=route_draft), \
                patch.object(turn, 'enforced', return_value=()), \
                patch.object(turn, 'strip_unsafe', lambda text, *a, **kw: text + ' [stripped]'):
            stripped = turn.handle_turn(_ask('How do I get to the Bund?', locale='en'),
                                        ports(['unused'], state=allergy_state, shows_cards=True))
        self.assertTrue(stripped.trace.get('tasting_stripped'))
        self.assertEqual(stripped.reply.cards, ())

        # 4. shows_cards=False appends NO_DRIVER_CARD only when driver card exists, not for steps alone
        with patch.object(turn, 'run_loop', return_value=route_draft), \
                patch.object(turn, 'enforced', return_value=()), \
                patch.object(turn, 'supplement_lines', lambda text, *a: text):
            hidden = turn.handle_turn(_ask('How do I get to the Bund?', locale='en'),
                                      ports(['unused'], state=self._city_state(), shows_cards=False))
        self.assertEqual((hidden.reply.text, hidden.reply.cards), ('Walk to the Bund.', ()))

        # 5. NO_DRIVER_CARD across all 7 locales stays intact with driver card present
        driver_draft = Draft('Show driver.', (), 1, 'stop', (), (), (search_ev, route_ev), (DriverCard('外滩'),))
        with patch.dict(os.environ, ALL_7LANG, clear=True):
            for locale in SUPPORTED_LOCALES:
                expected = turn.NO_DRIVER_CARD[locale] if locale in turn.NO_DRIVER_CARD else turn.NO_DRIVER_CARD_I18N[locale]
                with patch.object(turn, 'run_loop', return_value=driver_draft), \
                        patch.object(turn, 'enforced', return_value=()), \
                        patch.object(turn, 'supplement_lines', lambda text, *a: text):
                    res = turn.handle_turn(_ask('How do I get to the Bund?', locale=locale),
                                           ports(['unused'], state=self._city_state(), shows_cards=False))
                self.assertEqual(res.reply.cards, ())
                self.assertTrue(res.reply.text.endswith(expected), (locale, res.reply.text))

    def test_max_cards_unchanged_and_no_extra_card_beyond_four(self):
        self.assertEqual(cards.VERSION, 'cards.1')
        self.assertEqual(cards.MAX_CARDS, 4)
        ask_c = ShowCard('ask', '您好', 'g')
        driver_c = DriverCard('外滩')
        steps_c = cards.steps_from_route(_place_route_result(), locale='zh', places=PLACES)
        from cj_api.lio_harness.cards import _Stored
        source_c = _Stored('source', dict(title='t', url='https://www.gov.cn/', observed_at='2026-12-01',
                                          publisher='p', published_on='2026-11-25'))
        extra_c = cards.SavePhraseHintCard('你好', 'Hello', 'custom_phrase')
        kept, dropped = cards.keep((ask_c, driver_c, steps_c, source_c, extra_c))
        self.assertEqual(len(kept), 4)
        self.assertEqual(dropped, [('save_phrase_hint', ('card:too_many',))])


if __name__ == '__main__':
    unittest.main()
