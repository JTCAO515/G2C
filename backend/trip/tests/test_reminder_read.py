"""GET /v1/trip-reminders (A-2 #2846) without a database: the switch, the query, the body, the bound and the bundled
booking rules as facts. Ownership over real PG is in calendar_pg.py."""
from copy import deepcopy
from datetime import date, datetime
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from cj_api.app import create_app
from cj_fact import attraction
from cj_feasibility import reminder_text, reminders
from cj_trip import local_reminder_read as route
from cj_trip.domain import Denied

ROOT = Path(__file__).resolve().parents[3]
HEADERS = {'Authorization': 'Bearer token-a'}
NOW = datetime.fromisoformat('2026-12-10T09:00:00+08:00')


def rich(start='2026-12-14', names=(('故宫博物院', 'The Palace Museum'),)):
    """A dated structured.4 trip from the shared example, its sights renamed to `names` in order."""
    case = json.loads((ROOT / 'contracts/trip/structured-examples.4.json').read_bytes())['cases']['dated']['content']
    content = deepcopy(case)
    content['calendar']['start_date'] = start
    first = date.fromisoformat(start)
    for n, day in enumerate(content['days']):
        day['date'] = date.fromordinal(first.toordinal() + n).isoformat()
    sights = [item for item in content['items'] if item['kind'] == 'sight']
    for item, (zh, en) in zip(sights, names):
        item['place']['name_zh'], item['place']['name_en'] = zh, en
    return content


class Trip:
    def __init__(self, trip_id, content, version=3):
        self.trip_id, self.version = trip_id, version
        self.content = json.dumps(content, ensure_ascii=False).encode()


class Context:
    def __init__(self, trips):
        self.trips = trips

    def detail(self, trip_id):
        return self.trips.get(trip_id)


class FakeBoundary:
    """token-a owns `trips`; any other token owns nothing. Records every call."""
    def __init__(self, trips, fail=False):
        self.trips, self.fail, self.calls = trips, fail, []

    def with_operation(self, token, operation):
        self.calls.append(token)
        if self.fail:
            raise Denied('revoked')
        return operation(Context(self.trips if token == 'token-a' else {}))


@patch.dict(os.environ, {'CJ_ENV': 'local'})
class RouteChecks(unittest.TestCase):
    def client(self, trips=None, *, fail=False, max_response_bytes=1_000_000, facts=None):
        app = create_app()
        self.boundary = FakeBoundary({'trip-1': Trip('trip-1', rich())} if trips is None else trips, fail)
        route._routes(app, self.boundary, max_response_bytes=max_response_bytes, clock=lambda: NOW, facts=facts)
        return TestClient(app)

    def get(self, client, query='trip_id=trip-1&kinds=booking_release,closed_day', headers=HEADERS):
        return client.get(route.PATH + ('?' + query if query is not None else ''), headers=headers)

    def test_off_unless_exactly_one_and_then_the_unregistered_404(self):
        client = self.client()
        unrouted = client.get('/v1/no-such-route', headers=HEADERS)
        for value in (None, '0', 'true', 'on', ' 1', '1 ', ''):
            env = {key: v for key, v in os.environ.items() if key != route.SWITCH}
            if value is not None:
                env[route.SWITCH] = value
            with patch.dict(os.environ, env, clear=True):
                result = self.get(client)
            self.assertEqual(result.status_code, 404, value)
            self.assertEqual({k: v for k, v in result.json()['error'].items()},
                             unrouted.json()['error'], value)
        self.assertEqual(self.boundary.calls, [])  # off never reads a trip

    @patch.dict(os.environ, {route.SWITCH: '1'})
    def test_owner_reads_the_triggers_of_a_saved_trip(self):
        result = self.get(self.client())
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.headers['cache-control'], 'no-store')
        body = result.json()
        self.assertEqual(set(body), {'version', 'request_id', 'trip_id', 'trip_version', 'triggers'})
        self.assertEqual((body['version'], body['trip_id'], body['trip_version']), (route.VERSION, 'trip-1', 3))
        self.assertEqual(body['request_id'], result.headers['x-request-id'])
        kinds = [(t['kind'], t['subject']['key'], t['day']) for t in body['triggers']]
        # Palace Museum on Monday 12-14: closed that day, booking opens 7 days before at 20:00.
        self.assertEqual(kinds, [('closed_day', 'beijing.palace-museum', '2026-12-14'),
                                 ('booking_release', 'beijing.palace-museum', '2026-12-14')])
        closed, release = body['triggers']
        self.assertEqual((closed['fire_at'], closed['facts']['weekday']), ('2026-12-13T18:00:00+08:00', 1))
        # Released on 12-07 20:00, before `now`: already open, nothing to schedule.
        self.assertEqual((release['fire_at'], release['facts']['opens_at']), (None, '2026-12-07T20:00:00+08:00'))
        self.assertEqual(release['subject'], {'trip_id': 'trip-1', 'item_id': 'item-1', 'key': 'beijing.palace-museum'})
        # Each record is exactly the engine's, for the bundled rules at the same moment.
        expected = reminders.triggers({'trip_id': 'trip-1', 'content': rich()}, route.rule_facts(), NOW,
                                      ('booking_release', 'closed_day'))
        self.assertEqual(body['triggers'], [t.record() for t in expected])
        self.assertEqual(self.boundary.calls, ['token-a'])

    @patch.dict(os.environ, {route.SWITCH: '1'})
    def test_kinds_filter_and_kinds_computed_elsewhere(self):
        client = self.client()
        only = self.get(client, 'trip_id=trip-1&kinds=closed_day').json()['triggers']
        self.assertEqual([t['kind'] for t in only], ['closed_day'])
        elsewhere = self.get(client, 'trip_id=trip-1&kinds=visa_stay,train_check,leave,flight_change')
        self.assertEqual(elsewhere.status_code, 200)
        self.assertEqual(elsewhere.json()['triggers'], [])

    @patch.dict(os.environ, {route.SWITCH: '1', route.TEXT_SWITCH: '1'})
    def test_reminders_2_adds_each_records_words_in_the_asked_language(self):
        """A-7 #2851: TRIP-REMINDERS.2 is .1 with `text` on each record; the template until the model writer lands."""
        client = self.client()
        plain = self.get(client).json()
        for language, closed_title in (('zh', '故宫博物院 12月14日闭馆'), ('en', 'The Palace Museum is closed on 14 Dec')):
            body = self.get(client, f'trip_id=trip-1&kinds=booking_release,closed_day&version=TRIP-REMINDERS.2'
                                    f'&language={language}').json()
            self.assertEqual((body['version'], body['trip_id'], body['trip_version']), (route.VERSION_2, 'trip-1', 3))
            self.assertEqual([{k: v for k, v in t.items() if k != 'text'} for t in body['triggers']], plain['triggers'])
            closed, release = body['triggers']
            self.assertEqual((closed['text']['language'], closed['text']['by'], closed['text']['title']),
                             (language, 'template', closed_title))
            self.assertEqual([a['action'] for a in release['text']['actions']], release['proposal'])
            for trigger in body['triggers']:
                fixed = reminder_text.template(trigger, language, name=route.item_name(rich(), 'item-1', language),
                                               now=NOW)
                self.assertEqual(trigger['text'], fixed.record(language, 'template'))

    @patch.dict(os.environ, {route.SWITCH: '1'})
    def test_reminders_2_is_answered_in_1_while_its_switch_is_off(self):
        client = self.client()
        plain = self.get(client).json()
        for value in (None, '0', 'true', ' 1', ''):
            env = {key: v for key, v in os.environ.items() if key != route.TEXT_SWITCH}
            if value is not None:
                env[route.TEXT_SWITCH] = value
            with patch.dict(os.environ, env, clear=True):
                body = self.get(client, 'trip_id=trip-1&kinds=booking_release,closed_day&version=TRIP-REMINDERS.2'
                                        '&language=zh').json()
            self.assertEqual((body['version'], body['triggers']), (route.VERSION, plain['triggers']), value)

    @patch.dict(os.environ, {route.SWITCH: '1', route.TEXT_SWITCH: '1'})
    def test_reminders_2_needs_exactly_its_version_and_a_language(self):
        client = self.client()
        for query in ('trip_id=trip-1&kinds=closed_day&version=TRIP-REMINDERS.2',
                      'trip_id=trip-1&kinds=closed_day&language=zh',
                      'trip_id=trip-1&kinds=closed_day&version=TRIP-REMINDERS.3&language=zh',
                      'trip_id=trip-1&kinds=closed_day&version=TRIP-REMINDERS.1&language=zh',
                      'trip_id=trip-1&kinds=closed_day&version=TRIP-REMINDERS.2&language=fr',
                      'trip_id=trip-1&kinds=closed_day&version=TRIP-REMINDERS.2&language=zh&language=en'):
            self.assertEqual(self.get(client, query).status_code, 400, query)
        self.assertEqual(self.boundary.calls, [])

    def test_every_template_passes_the_check_with_the_servers_own_names(self):
        known = route.known_names()
        self.assertIn('故宫', known)
        self.assertIn('上海', known)
        cases = json.loads((ROOT / 'eval/callsites/reminder_text_cases.v1.json').read_bytes())['cases']
        for c in cases:
            fixed = reminder_text.template(c['record'], c['language'], name=c['name'],
                                           now=datetime.fromisoformat(c['now']))
            self.assertEqual(reminder_text.check(fixed, c['record'], c['language'], name=c['name'],
                                                 known_names=known), [], c['id'])

    def test_the_place_library_is_in_the_known_names_before_a_model_writes_any_text(self):
        """A-7 step 2 precondition (contracts/reminders/TRIP-REMINDERS.2.md): library names, aliases and pinyin."""
        known = route.known_names()
        for name in ('北京奥林匹克公园', 'Olympic Green', 'beijingaolinpikegongyuan', 'bei jing ao lin pi ke gong yuan'):
            self.assertIn(name, known)
        c = next(c for c in json.loads((ROOT / 'eval/callsites/reminder_text_cases.v1.json').read_bytes())['cases']
                 if c['id'] == 'closed-1-zh')
        fixed = reminder_text.template(c['record'], c['language'], name=c['name'], now=datetime.fromisoformat(c['now']))
        for claim in ('改去北京奥林匹克公园逛逛。', '不如去奥林匹克公园 (北京)。', 'beijingaolinpikegongyuan 也不错。'):
            written = reminder_text.Text(fixed.title, fixed.body + claim, fixed.actions)
            self.assertEqual(reminder_text.check(written, c['record'], 'zh', name=c['name'], known_names=known),
                             ['place'], claim)
        english = next(c for c in json.loads((ROOT / 'eval/callsites/reminder_text_cases.v1.json').read_bytes())['cases']
                       if c['id'] == 'closed-1-en')
        fixed = reminder_text.template(english['record'], 'en', name=english['name'], now=datetime.fromisoformat(english['now']))
        written = reminder_text.Text(fixed.title, fixed.body + ' Try Olympic Green instead.', fixed.actions)
        self.assertEqual(reminder_text.check(written, english['record'], 'en', name=english['name'], known_names=known),
                         ['place'])

    def test_a_place_library_that_does_not_load_does_not_blank_the_template_words(self):
        cases = json.loads((ROOT / 'eval/callsites/reminder_text_cases.v1.json').read_bytes())['cases']
        c = next(c for c in cases if c['id'] == 'closed-1-zh')
        route.known_names.cache_clear()
        try:
            with patch('cj_fact.places.load_city', side_effect=OSError('gone')):
                self.assertIsNotNone(route.words(c['record'], rich(), 'zh', NOW))
                with self.assertRaises(OSError):
                    route.known_names()  # the model writer cannot be given a weaker list
        finally:
            route.known_names.cache_clear()

    def test_words_for_a_weather_record_and_a_failure_that_keeps_the_record(self):
        cases = json.loads((ROOT / 'eval/callsites/reminder_text_cases.v1.json').read_bytes())['cases']
        weather = next(c for c in cases if c['id'] == 'weather-1-en')['record']
        text = route.words(weather, rich(), 'en', NOW)
        self.assertEqual((text['title'], text['by']), ('Yellow rainstorm warning · 11 Dec', 'template'))
        self.assertTrue(text['body'].startswith('Official wording (Chinese): 北京市气象台'))
        with patch.object(route.reminder_text, 'render', side_effect=KeyError('facts')), \
                self.assertLogs(route.LOGGER, 'WARNING') as logged:
            self.assertIsNone(route.words(weather, rich(), 'en', NOW))
        self.assertEqual(logged.output, ['WARNING:cj_trip.local_reminder_read:trip_reminder_text_failed kind=weather_alert error=KeyError'])

    @patch.dict(os.environ, {route.SWITCH: '1', route.TEXT_SWITCH: '1'})
    def test_a_record_without_words_still_goes_out_in_2(self):
        client = self.client()
        plain = self.get(client).json()
        with patch.object(route.reminder_text, 'render', side_effect=ValueError('boom')), self.assertLogs(route.LOGGER):
            body = self.get(client, 'trip_id=trip-1&kinds=booking_release,closed_day&version=TRIP-REMINDERS.2'
                                    '&language=zh').json()
        self.assertEqual(body['version'], route.VERSION_2)
        self.assertEqual([dict(t, text=None) for t in plain['triggers']], body['triggers'])

    def test_the_item_name_is_the_travelers_own_in_their_language(self):
        content = rich()
        self.assertEqual((route.item_name(content, 'item-1', 'zh'), route.item_name(content, 'item-1', 'en')),
                         ('故宫博物院', 'The Palace Museum'))
        self.assertIsNone(route.item_name(content, 'no-such-item', 'zh'))

    @patch.dict(os.environ, {route.SWITCH: '1'})
    def test_last_service_only_with_its_own_switch_exactly_one(self):
        """A-3 #2847 (coordinator 961): off, `last_service` is answered as usual with no record of that kind."""
        seen = []

        def engine(trip, facts, now, kinds, *, alerts=None):
            seen.append(tuple(kinds))
            return ()
        client = self.client()
        query = 'trip_id=trip-1&kinds=closed_day,last_service'
        with patch.object(route.reminders, 'triggers', engine):
            for value in (None, '0', 'true', ' 1', '', '1'):
                env = {key: v for key, v in os.environ.items() if key != route.LAST_SERVICE_SWITCH}
                if value is not None:
                    env[route.LAST_SERVICE_SWITCH] = value
                with patch.dict(os.environ, env, clear=True):
                    result = self.get(client, query)
                self.assertEqual((result.status_code, result.json()['triggers']), (200, []), value)
        self.assertEqual(seen, [('closed_day',)] * 5 + [('closed_day', 'last_service')])
        # Only last_service asked for and the switch off: still the usual answer, the engine given no kind.
        with patch.dict(os.environ, {route.LAST_SERVICE_SWITCH: '0'}):
            body = self.get(client, 'trip_id=trip-1&kinds=last_service').json()
        self.assertEqual((body['trip_version'], body['triggers']), (3, []))

    def test_last_service_with_words_when_both_switches_are_on(self):
        """A-3 and A-7 together: with both switches on, a last_service record goes out in .2 with its words, a leg past
        midnight on the date it leaves; with the last-service switch off, .2 asks the engine for no last_service."""
        night = reminders.Trigger(
            'last_service', 'trip-1', 'item-1', 'item-1>item-2', date(2026, 12, 14), None,
            datetime.fromisoformat('2026-12-15T00:30:00+08:00'), 'ask',
            tuple(sorted({'day': '2026-12-14', 'line': None, 'last_departure': None, 'planned_departure': '00:30',
                          'buffer_minutes': 20}.items())), (), ('review_change', 'dismiss', 'mute_kind'), 'unverified')
        seen = []

        def engine(trip, facts, now, kinds, *, alerts=None):
            seen.append(tuple(kinds))
            return (night,) if 'last_service' in kinds else ()
        client = self.client()
        query = 'trip_id=trip-1&kinds=last_service&version=TRIP-REMINDERS.2&language={}'
        with patch.object(route.reminders, 'triggers', engine):
            with patch.dict(os.environ, {route.SWITCH: '1', route.TEXT_SWITCH: '1', route.LAST_SERVICE_SWITCH: '1'}):
                zh, en = (self.get(client, query.format(language)).json() for language in ('zh', 'en'))
            with patch.dict(os.environ, {route.SWITCH: '1', route.TEXT_SWITCH: '1', route.LAST_SERVICE_SWITCH: '0'}):
                off = self.get(client, query.format('zh')).json()
        self.assertEqual(seen, [('last_service',), ('last_service',), ()])
        self.assertEqual((zh['version'], [t['kind'] for t in zh['triggers']]), (route.VERSION_2, ['last_service']))
        self.assertEqual(zh['triggers'][0]['text']['title'], '12月14日晚上：末班车未核实')
        self.assertIn('12月15日凌晨北京时间 00:30', zh['triggers'][0]['text']['body'])
        self.assertIn('at 00:30 Beijing time on 15 Dec', en['triggers'][0]['text']['body'])
        self.assertEqual((off['version'], off['triggers']), (route.VERSION_2, []))

    @patch.dict(os.environ, {route.SWITCH: '1'})
    def test_not_the_owner_or_no_trip_reads_as_none(self):
        client = self.client()
        foreign = self.get(client, headers={'Authorization': 'Bearer token-b'}).json()
        self.assertEqual((foreign['trip_version'], foreign['triggers']), (None, []))
        missing = self.get(client, 'trip_id=trip-2&kinds=closed_day').json()
        self.assertEqual((missing['trip_version'], missing['triggers']), (None, []))

    @patch.dict(os.environ, {route.SWITCH: '1'})
    def test_old_content_and_unmatched_places_give_nothing(self):
        old = json.loads((ROOT / 'contracts/trip/structured-examples.3.json').read_bytes())['base']
        trips = {'old': Trip('old', old), 'other': Trip('other', rich(names=(('合成咖啡馆', 'Synthetic Café'),))),
                 'text': Trip('text', rich(names=(('演示地点1', 'Demonstration stop 1'),)))}
        trips['text'].content = trips['text'].content.replace('演示地点1 / demonstration stop 1'.encode(), '故宫'.encode())
        client = self.client(trips)
        for trip_id in trips:
            body = self.get(client, f'trip_id={trip_id}&kinds=booking_release,closed_day').json()
            self.assertEqual(body['triggers'], [], trip_id)
            self.assertEqual(body['trip_version'], 3)

    @patch.dict(os.environ, {route.SWITCH: '1'})
    def test_unknown_or_malformed_query_is_400_before_any_read(self):
        client = self.client()
        for query in (None, 'trip_id=trip-1', 'kinds=closed_day', 'trip_id=trip-1&kinds=',
                      'trip_id=trip-1&kinds=closed_day&kinds=booking_release',
                      'trip_id=trip-1&trip_id=trip-1&kinds=closed_day', 'trip_id=trip-1&kinds=closed_day,closed_day',
                      'trip_id=trip-1&kinds=museum', 'trip_id=trip-1&kinds=closed_day,', 'trip_id=trip-1&kinds=Closed_Day',
                      'trip_id=trip-1&kinds=closed_day&owner=other', 'trip_id=&kinds=closed_day',
                      'trip_id=a%20b&kinds=closed_day'):
            result = self.get(client, query)
            self.assertEqual(result.status_code, 400, query)
            self.assertEqual(result.json()['error']['code'], 'INVALID_INPUT', query)
        self.assertEqual(self.boundary.calls, [])

    @patch.dict(os.environ, {route.SWITCH: '1'})
    def test_no_token_is_401(self):
        client = self.client()
        for headers in ({}, {'Authorization': 'Basic x'}, {'Authorization': 'Bearer a b'}):
            self.assertEqual(self.get(client, headers=headers).status_code, 401)
        self.assertEqual(self.boundary.calls, [])

    @patch.dict(os.environ, {route.SWITCH: '1'})
    def test_boundary_failure_and_oversize_withhold_the_whole_body(self):
        for client in (self.client(fail=True), self.client(max_response_bytes=64)):
            result = self.get(client)
            self.assertEqual(result.status_code, 503)
            self.assertEqual(result.json()['error']['recovery'], 'retry_safe_read')
            self.assertNotIn('palace', result.text)

    @patch.dict(os.environ, {route.SWITCH: '1'})
    def test_rules_that_cannot_load_are_503_not_an_empty_list(self):
        def broken(topic, item):
            raise attraction.FactFailure('attraction_rules_unavailable')
        self.assertEqual(self.get(self.client(facts=broken)).status_code, 503)


class RuleFactChecks(unittest.TestCase):
    doc = attraction.load_rules()
    facts = staticmethod(route.rule_facts(attraction.load_rules()))

    @staticmethod
    def item(zh, en):
        return {'id': 'x', 'kind': 'sight', 'text': '', 'place': {'name_zh': zh, 'name_en': en}}

    def test_every_rule_is_found_by_each_of_its_names_as_the_app_does(self):
        for rule in self.doc['rules']:
            for name in (rule['name']['zh'], rule['name']['en'], *rule['aliases']):
                for item in (self.item(name, ''), self.item('', name), self.item('  ' + name.upper() + ' ', '')):
                    fact = self.facts('booking', item)
                    self.assertEqual(fact.key, attraction.match(self.doc, name, today=date(2000, 1, 1))['id'], name)

    def test_booking_and_closed_values_sources_and_review_day(self):
        palace = self.item('故宫', 'Forbidden City')
        booking, closed = self.facts('booking', palace), self.facts('closed', palace)
        rule = next(r for r in self.doc['rules'] if r['id'] == 'beijing.palace-museum')
        self.assertEqual(booking.values, {'requirement': 'required', 'window_days': 7, 'release_time': '20:00'})
        self.assertEqual(closed.values, {'closed_weekdays': (1,)})
        for fact in (booking, closed):
            self.assertEqual(fact.key, 'beijing.palace-museum')
            self.assertEqual(fact.review_due, attraction.review_due(self.doc, rule))
            self.assertEqual(fact.official_url, rule['official_channel']['url'])
            self.assertEqual([s.url for s in fact.sources], rule['sources'])
            self.assertTrue(all(s.checked_at == rule['checked_on'] and s.title for s in fact.sources))
        self.assertEqual(booking.sources[0].title, rule['official_channel']['name']['zh'])

    def test_iso_weekdays_and_rules_without_closed_days(self):
        for rule in self.doc['rules']:
            fact = self.facts('closed', self.item(rule['name']['zh'], ''))
            if rule['closed_weekdays'] is None:
                self.assertIsNone(fact, rule['id'])
                continue
            expected = tuple(['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']
                             .index(day) + 1 for day in rule['closed_weekdays'])
            self.assertEqual(fact.values['closed_weekdays'], expected, rule['id'])

    def test_a_source_not_the_official_channel_is_titled_by_its_host(self):
        rule = next(r for r in self.doc['rules'] if r['official_channel']['url'] not in r['sources'])
        fact = self.facts('booking', self.item(rule['name']['zh'], ''))
        self.assertEqual([s.title for s in fact.sources], [url.split('/')[2] for url in rule['sources']])

    def test_no_match_no_place_or_free_text_only_gives_none(self):
        for item in (self.item('故宫咖啡', 'Palace Museum Café'), self.item('', ''), {'id': 'x', 'text': '故宫'},
                     {'id': 'x', 'place': None, 'text': '故宫'}, None):
            self.assertIsNone(self.facts('booking', item))
        self.assertIsNone(self.facts('weather', self.item('故宫', '')))

    def test_past_review_the_rule_gives_no_reminder(self):
        rule = next(r for r in self.doc['rules'] if r['id'] == 'beijing.palace-museum')
        due = attraction.review_due(self.doc, rule)
        trip = {'trip_id': 't', 'content': rich(start=date.fromordinal(due.toordinal() + 3).isoformat())}
        late = datetime.combine(due, datetime.min.time(), reminders.BEIJING)
        self.assertEqual(reminders.triggers(trip, self.facts, late, ('booking_release', 'closed_day')), ())


class ParseChecks(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(route.parse_kinds('closed_day,booking_release'), ('closed_day', 'booking_release'))
        self.assertEqual(route.parse_kinds(','.join(reminders.KINDS)), reminders.KINDS)
        for bad in ('', ',', 'closed_day,', 'closed_day,closed_day', 'x', ' closed_day', None):
            with self.assertRaises(ValueError):
                route.parse_kinds(bad)

    def test_enabled(self):
        self.assertTrue(route.enabled({route.SWITCH: '1'}))
        for env in ({}, {route.SWITCH: '0'}, {route.SWITCH: 'true'}, {route.SWITCH: '01'}):
            self.assertFalse(route.enabled(env))


if __name__ == '__main__':
    unittest.main()
