"""A-4 (#2848): weather alert reminders, from QWeather's reply to the trigger record, without a database or network.

The replies (`qweather_alert_replies.json`) are QWeather's documented example adapted per case; they go through the
relay's own projection (`qweather_tools._project`) first, as the live path does. The five cases of the ticket: an
alert, no alert, light weather (a blue alert), no data, the kind off. Then the cost guard: one cap for the whole service
in a month, a six-hour shared cache, and the count read back.
"""
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from cj_api.app import create_app
from cj_api.plugin_tools import PluginCalls, PluginError
from cj_api.qweather_tools import MonthlyCap, _project
from cj_feasibility import reminders
from cj_trip import local_reminder_read as route
from cj_trip import reminder_weather
from cj_trip.reminder_weather import WeatherAlerts, alert_of

from test_reminder_read import HEADERS, FakeBoundary, Trip, rich

REPLIES = json.loads((Path(__file__).with_name('qweather_alert_replies.json')).read_text('utf-8'))
NOW = datetime.fromisoformat('2026-12-10T09:00:00+08:00')
POINT = '39.9,116.3'  # item-1 of the shared dated example, day 1


def alerts(case):
    return tuple(alert_of(row) for row in _project('alerts', REPLIES[case])['items'])


def weather(content, lookup, kinds=('weather_alert',), now=NOW):
    return reminders.triggers({'trip_id': 'trip-1', 'content': content}, lambda topic, item: None, now, kinds,
                              alerts=lookup)


class FiveCases(unittest.TestCase):
    def test_a_yellow_rainstorm_on_a_trip_day_is_a_card(self):
        found = weather(rich('2026-12-11'), {POINT: alerts('yellow_rainstorm')}.get)
        self.assertEqual(len(found), 1)
        record = found[0].record()
        self.assertEqual(record['kind'], 'weather_alert')
        self.assertEqual(record['subject'], {'trip_id': 'trip-1', 'item_id': 'item-1', 'key': '1003@' + POINT})
        self.assertEqual((record['day'], record['fire_at'], record['level']), ('2026-12-11', None, 'ask'))
        self.assertEqual(record['expires_at'], '2026-12-11T23:59:59+08:00')
        self.assertEqual(record['facts'], {
            'visit_day': '2026-12-11', 'event': 'rainstorm', 'event_code': '1003', 'event_name': '暴雨',
            'color': 'yellow', 'headline': '北京市气象台发布暴雨黄色预警信号', 'alert_id': '202612101000000000000001',
            'issued_at': '2026-12-10T08:00:00+08:00', 'expires_at': '2026-12-12T08:00:00+08:00'})
        self.assertEqual(record['sources'], [{'title': '北京市气象台', 'url': 'https://www.qweather.com/',
                                              'checked_at': '2026-12-10'}])
        self.assertEqual(record['proposal'], ['review_change', 'dismiss', 'mute_kind'])
        self.assertEqual(record['dedupe_key'], 'weather_alert:1003@39.9,116.3:2026-12-11')

    def test_no_alert_gives_nothing(self):
        self.assertEqual(weather(rich('2026-12-11'), {POINT: alerts('none')}.get), ())

    def test_light_weather_a_blue_alert_gives_nothing(self):
        self.assertEqual(weather(rich('2026-12-11'), {POINT: alerts('blue_rainstorm')}.get), ())
        self.assertEqual(weather(rich('2026-12-11'), {POINT: alerts('official_example')}.get), ())   # blue gale

    def test_no_data_gives_nothing(self):
        self.assertEqual(weather(rich('2026-12-11'), {POINT: None}.get), ())
        self.assertEqual(weather(rich('2026-12-11'), {}.get), ())
        self.assertEqual(weather(rich('2026-12-11'), None), ())

    def test_the_kind_off_gives_nothing_and_asks_nothing(self):
        asked = []
        found = weather(rich('2026-12-11'), lambda point: asked.append(point) or alerts('yellow_rainstorm'),
                        kinds=('booking_release', 'closed_day'))
        self.assertEqual([t.kind for t in found if t.kind == 'weather_alert'], [])
        self.assertEqual(asked, [])


class Rules(unittest.TestCase):
    def test_a_cancellation_gives_nothing(self):
        self.assertEqual(weather(rich('2026-12-11'), {POINT: alerts('cancelled')}.get), ())

    def test_the_alert_must_be_in_force_on_the_day(self):
        yellow, = alerts('yellow_rainstorm')   # 12-11 06:00 to 12-12 08:00
        later = rich('2026-12-12')   # day 1 is 12-12: still in force that morning
        self.assertEqual([t.day.isoformat() for t in weather(later, {POINT: (yellow,)}.get)], ['2026-12-12'])
        ended = reminders.Alert(**{**yellow.__dict__, 'expires_at': datetime.fromisoformat('2026-12-11T00:00+08:00')})
        self.assertEqual(weather(rich('2026-12-11'), {POINT: (ended,)}.get), ())
        no_end = reminders.Alert(**{**yellow.__dict__, 'expires_at': None})
        self.assertEqual(weather(rich('2026-12-11'), {POINT: (no_end,)}.get), ())

    def test_only_the_ten_kinds_and_yellow_or_above(self):
        yellow, = alerts('yellow_rainstorm')
        for color, kept in (('yellow', 1), ('orange', 1), ('red', 1), ('amber', 1), ('blue', 0), ('white', 0), (None, 0)):
            one = reminders.Alert(**{**yellow.__dict__, 'color': color})
            self.assertEqual(len(weather(rich('2026-12-11'), {POINT: (one,)}.get)), kept, color)
        fire = reminders.Alert(**{**yellow.__dict__, 'event_code': '1021', 'event_name': '不在十类之内'})
        self.assertEqual(weather(rich('2026-12-11'), {POINT: (fire,)}.get), ())
        self.assertEqual(sorted(reminders.ALERT_EVENTS.values()), sorted({
            'typhoon', 'rainstorm', 'snowstorm', 'cold_wave', 'gale', 'sandstorm', 'sand_dust', 'high_temperature',
            'lightning', 'hail', 'fog'}))

    def test_only_today_and_the_next_two_days_are_asked(self):
        self.assertEqual(reminders.weather_points(rich('2026-12-12'), NOW), (POINT,))   # day 1 is today + 2
        self.assertEqual(reminders.weather_points(rich('2026-12-13'), NOW), ())
        self.assertEqual(reminders.weather_points(rich('2026-12-09'), NOW), ())   # day 1 past, day 2 has no place

    def test_points_are_one_decimal_and_at_most_six(self):
        content = rich('2026-12-10')
        template = next(item for item in content['items'] if item['id'] == 'item-1')
        content['items'] = []
        for n in range(8):
            item = json.loads(json.dumps(template))
            item['id'] = f'item-{n}'
            item['place']['coordinate'].update(latitude=f'{30 + n}.04', longitude='104.06')
            content['items'].append(item)
        self.assertEqual(reminders.weather_points(content, NOW), tuple(f'{30 + n}.0,104.1' for n in range(6)))
        yellow, = alerts('yellow_rainstorm')
        everywhere = lambda point: (reminders.Alert(**{**yellow.__dict__, 'starts_at': NOW}),)
        found = weather(content, everywhere)
        self.assertEqual([t.item_id for t in found], [f'item-{n}' for n in range(6)])   # the seventh is not asked

    def test_a_cancellation_or_a_downgrade_of_the_alert_withdraws_its_card(self):
        """Review P1: the newest word on a kind decides, before colour and cancellation are weighed."""
        yellow, = alerts('yellow_rainstorm')
        cancel, = alerts('cancelled')   # supersedes yellow
        self.assertEqual(cancel.supersedes, (yellow.id,))
        self.assertEqual(weather(rich('2026-12-11'), {POINT: (yellow, cancel)}.get), ())
        unnamed = reminders.Alert(**{**cancel.__dict__, 'supersedes': ()})   # a cancellation naming nothing
        self.assertEqual(weather(rich('2026-12-11'), {POINT: (yellow, unnamed)}.get), ())
        blue = reminders.Alert(**{**yellow.__dict__, 'id': 'downgraded', 'message_type': 'update', 'color': 'blue',
                                  'supersedes': (yellow.id,), 'issued_at': yellow.issued_at + timedelta(hours=1)})
        self.assertEqual(weather(rich('2026-12-11'), {POINT: (yellow, blue)}.get), ())
        blue_unnamed = reminders.Alert(**{**blue.__dict__, 'supersedes': ()})
        self.assertEqual(weather(rich('2026-12-11'), {POINT: (yellow, blue_unnamed)}.get), ())

    def test_another_senders_word_on_the_kind_leaves_the_alert_standing(self):
        """Re-review P1: provincial, city and district alerts come back together for one point."""
        yellow, = alerts('yellow_rainstorm')
        cancel, = alerts('cancelled')
        later = yellow.issued_at + timedelta(hours=1)
        city = dict(sender='另一家气象台', issued_at=later)
        own = reminders.Alert(**{**cancel.__dict__, **city, 'supersedes': ('city-old',)})   # cancels its own
        city_old = reminders.Alert(**{**yellow.__dict__, 'id': 'city-old', 'sender': '另一家气象台'})
        blue = reminders.Alert(**{**yellow.__dict__, **city, 'id': 'city-blue', 'color': 'blue'})
        unnamed = reminders.Alert(**{**cancel.__dict__, **city, 'supersedes': ()})
        for others in ((own, city_old), (blue,), (unnamed,)):
            found = weather(rich('2026-12-11'), {POINT: (yellow, *others)}.get)
            self.assertEqual([dict(t.facts)['alert_id'] for t in found], [yellow.id], others)

    def test_one_card_a_kind_the_most_severe_colour_whatever_the_order(self):
        yellow, = alerts('yellow_rainstorm')
        orange = reminders.Alert(**{**yellow.__dict__, 'id': 'orange', 'sender': '另一家气象台', 'color': 'orange'})
        blue_same_time = reminders.Alert(**{**yellow.__dict__, 'id': 'z-blue', 'color': 'blue', 'message_type': 'update'})
        for found in ((yellow, orange), (orange, yellow)):
            cards = weather(rich('2026-12-11'), {POINT: found}.get)
            self.assertEqual([dict(t.facts)['alert_id'] for t in cards], ['orange'])
        for found in ((yellow, blue_same_time), (blue_same_time, yellow)):   # same issue time: the id orders them
            self.assertEqual(weather(rich('2026-12-11'), {POINT: found}.get), ())

    def test_a_later_alert_without_an_expiry_that_starts_after_the_day_leaves_it(self):
        yellow, = alerts('yellow_rainstorm')
        open_ended = reminders.Alert(**{**yellow.__dict__, 'id': 'open', 'color': 'blue', 'expires_at': None,
                                        'issued_at': yellow.issued_at + timedelta(hours=1),
                                        'starts_at': datetime.fromisoformat('2026-12-13T00:00+08:00')})
        found = weather(rich('2026-12-11'), {POINT: (yellow, open_ended)}.get)
        self.assertEqual([dict(t.facts)['alert_id'] for t in found], [yellow.id])

    def test_another_kind_or_an_older_alert_on_another_day_stands(self):
        yellow, = alerts('yellow_rainstorm')   # 12-11 06:00 to 12-12 08:00
        gale = reminders.Alert(**{**yellow.__dict__, 'id': 'gale', 'event_code': '1006', 'event_name': '大风',
                                  'color': 'blue', 'issued_at': yellow.issued_at + timedelta(hours=1)})
        self.assertEqual(len(weather(rich('2026-12-11'), {POINT: (yellow, gale)}.get)), 1)
        later = reminders.Alert(**{**yellow.__dict__, 'id': 'later', 'color': 'blue',
                                   'issued_at': yellow.issued_at + timedelta(hours=1),
                                   'starts_at': datetime.fromisoformat('2026-12-13T00:00+08:00'),
                                   'expires_at': datetime.fromisoformat('2026-12-13T12:00+08:00')})
        found = weather(rich('2026-12-11'), {POINT: (yellow, later)}.get)   # a later blue on 12-13 leaves 12-11
        self.assertEqual([dict(t.facts)['alert_id'] for t in found], [yellow.id])

    def test_an_update_and_the_alert_it_replaces_are_one_card(self):
        yellow, = alerts('yellow_rainstorm')
        update = reminders.Alert(**{**yellow.__dict__, 'id': 'newer', 'message_type': 'update', 'color': 'orange',
                                    'issued_at': yellow.issued_at + timedelta(hours=1)})
        found = weather(rich('2026-12-11'), {POINT: (yellow, update)}.get)
        self.assertEqual([dict(t.facts)['alert_id'] for t in found], ['newer'])   # the newest wins the dedupe key


class Projection(unittest.TestCase):
    def test_the_relay_keeps_colour_kind_and_start_and_old_items_are_unchanged(self):
        row, = _project('alerts', REPLIES['yellow_rainstorm'])['items']
        self.assertEqual((row['color'], row['event_code'], row['event_name'], row['starts_at']),
                         ('yellow', '1003', '暴雨', '2026-12-11T06:00+08:00'))
        bare = dict(metadata=REPLIES['none']['metadata'] | {'zeroResult': False}, alerts=[dict(
            id='alert-1', headline='Strong wind', description='Test official alert', senderName='Test Authority',
            issuedTime='2026-11-24T10:00+08:00')])
        row, = _project('alerts', bare)['items']
        self.assertEqual(set(row), {'id', 'headline', 'issued_at', 'description', 'sender'})
        self.assertIsNone(alert_of(row))   # no kind: never a reminder

    def test_no_alert_reply_is_an_empty_list(self):
        self.assertEqual(_project('alerts', REPLIES['none'])['items'], [])


class FakeService:
    """The QWeather client's order: the count first (`qweather:dispatch`), then the request is sent."""
    def __init__(self, case='yellow_rainstorm', error=None):
        self.case, self.error, self.requests = case, error, []

    def query(self, request, reserve):
        reserve('qweather:dispatch', None)
        self.requests.append((request.kind, request.language, request.coordinates()))
        if self.error is not None:
            raise self.error
        return _project('alerts', REPLIES[self.case])


class CostGuard(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.directory.name, 'weather.sqlite')
        self.month = datetime.fromisoformat('2026-12-10T09:00+08:00')
        self.calls = PluginCalls(self.path, clock=lambda: self.month)

    def tearDown(self):
        self.directory.cleanup()

    def test_the_cap_is_forty_thousand_a_month_and_the_cache_six_hours(self):
        self.assertEqual(MonthlyCap.LIMIT, 40_000)
        self.assertEqual((reminder_weather.CACHE_SECONDS, reminder_weather.FAILURE_SECONDS), (6 * 3600, 300))

    def test_counts_survive_a_new_counter_and_a_new_month_starts_at_zero(self):
        self.assertEqual(self.calls.month_usage('op'), ('2026-12', 0))
        self.assertEqual(self.calls.reserve_month('op', 2), ('2026-12', 1))
        self.assertEqual(PluginCalls(self.path, clock=lambda: self.month).reserve_month('op', 2), ('2026-12', 2))
        with self.assertRaises(PluginError) as raised:
            self.calls.reserve_month('op', 2)
        self.assertEqual((raised.exception.status, raised.exception.code), (429, 'quota_exceeded'))
        self.assertEqual(self.calls.month_usage('op'), ('2026-12', 2))   # nothing counted over the cap
        self.month = datetime.fromisoformat('2027-01-01T00:00+08:00')
        self.assertEqual(self.calls.reserve_month('op', 2), ('2027-01', 1))
        self.assertEqual(self.calls.month_usage('other'), ('2027-01', 0))

    def test_the_month_table_is_made_in_an_existing_private_file_and_never_makes_one(self):
        sqlite3.connect(self.path).close()   # the relay's weather.sqlite exists (deploy makes it, 0600)
        existing = PluginCalls(self.path, clock=lambda: self.month, require_existing=True)
        self.assertEqual(existing.reserve_month('op', 5), ('2026-12', 1))
        missing = PluginCalls(self.path + '-absent', clock=lambda: self.month, require_existing=True)
        with self.assertRaises(PluginError) as raised:
            missing.reserve_month('op', 5)
        self.assertEqual(raised.exception.status, 503)
        self.assertFalse(os.path.exists(self.path + '-absent'))

    def test_a_point_is_asked_once_in_six_hours_for_everyone(self):
        clock = [0.0]
        service = FakeService()
        source = WeatherAlerts(MonthlyCap(service, self.calls), clock=lambda: clock[0])
        with self.assertLogs('cj_usage.audit', 'INFO') as logged:
            first = source.lookup((POINT,))[POINT]
            again = source.lookup((POINT,))[POINT]
        self.assertEqual(first, again)
        self.assertEqual(service.requests, [('alerts', 'zh', ('39.90', '116.30'))])
        self.assertEqual(logged.output, ['INFO:cj_usage.audit:QWEATHER_MONTH month=2026-12 used=1 limit=40000'])
        clock[0] = 6 * 3600 + 1
        source.lookup((POINT,))
        self.assertEqual(len(service.requests), 2)
        self.assertEqual(self.calls.month_usage(MonthlyCap.OPERATION), ('2026-12', 2))

    def test_at_the_cap_nothing_is_sent_and_one_line_says_so(self):
        service = FakeService()
        source = WeatherAlerts(MonthlyCap(service, self.calls, limit=1))
        with self.assertLogs('cj_usage.audit', 'INFO') as logged:
            found = source.lookup(('30.6,104.1', '31.2,121.5', '39.9,116.4'))
        self.assertIsNotNone(found['30.6,104.1'])
        self.assertEqual((found['31.2,121.5'], found['39.9,116.4']), (None, None))
        self.assertEqual(len(service.requests), 1)   # nothing sent over the cap
        self.assertEqual([line for line in logged.output if 'CAP' in line],
                         ['WARNING:cj_usage.audit:QWEATHER_MONTH_CAP month=2026-12 used=1 limit=1'])

    def test_a_failure_is_no_data_kept_five_minutes(self):
        clock = [0.0]
        service = FakeService(error=PluginError(502, 'supplier_unavailable'))
        source = WeatherAlerts(MonthlyCap(service, self.calls), clock=lambda: clock[0])
        self.assertIsNone(source.lookup((POINT,))[POINT])
        service.error = None
        self.assertIsNone(source.lookup((POINT,))[POINT])   # an outage does not spend the month
        self.assertEqual(len(service.requests), 1)
        clock[0] = 301
        self.assertEqual(len(source.lookup((POINT,))[POINT]), 1)
        self.assertEqual(len(service.requests), 2)


class FakeSource:
    def __init__(self, found):
        self.found, self.asked = found, []

    def lookup(self, points):
        self.asked.append(tuple(points))
        return {point: self.found.get(point) for point in points}


class VersionedBoundary(FakeBoundary):
    """The trip's version moves on after the first read."""
    def with_operation(self, token, operation):
        result = super().with_operation(token, operation)
        for trip in self.trips.values():
            trip.version += 1
        return result


@patch.dict(os.environ, {'CJ_ENV': 'local', route.SWITCH: '1', route.WEATHER_SWITCH: '1'})
class Route(unittest.TestCase):
    def client(self, source, *, boundary=FakeBoundary):
        app = create_app()
        self.boundary = boundary({'trip-1': Trip('trip-1', rich('2026-12-11'))})
        route._routes(app, self.boundary, max_response_bytes=1_000_000, clock=lambda: NOW)
        if source is not None:
            route.register_weather_alerts(app, source)
        return TestClient(app)

    def get(self, client, kinds='weather_alert'):
        return client.get(route.PATH + '?trip_id=trip-1&kinds=' + kinds, headers=HEADERS)

    def test_the_owner_gets_the_alert_card(self):
        source = FakeSource({POINT: alerts('yellow_rainstorm')})
        body = self.get(self.client(source)).json()
        self.assertEqual([(t['kind'], t['day']) for t in body['triggers']], [('weather_alert', '2026-12-11')])
        self.assertEqual(source.asked, [(POINT,)])
        self.assertEqual(self.boundary.calls, ['token-a', 'token-a'])   # places, then the answer

    def test_not_configured_or_not_asked_reads_once_and_gives_none(self):
        body = self.get(self.client(None)).json()
        self.assertEqual(body['triggers'], [])
        self.assertEqual(self.boundary.calls, ['token-a'])
        source = FakeSource({POINT: alerts('yellow_rainstorm')})
        self.get(self.client(source), 'booking_release,closed_day')
        self.assertEqual((source.asked, self.boundary.calls), ([], ['token-a']))

    def test_a_trip_changed_between_the_reads_gives_no_alert(self):
        source = FakeSource({POINT: alerts('yellow_rainstorm')})
        body = self.get(self.client(source, boundary=VersionedBoundary)).json()
        self.assertEqual(body['triggers'], [])

    def test_the_weather_switch_off_reads_once_and_asks_nothing(self):
        for value in (None, '0', 'true', ' 1', ''):
            env = {key: v for key, v in os.environ.items() if key != route.WEATHER_SWITCH}
            if value is not None:
                env[route.WEATHER_SWITCH] = value
            source = FakeSource({POINT: alerts('yellow_rainstorm')})
            with patch.dict(os.environ, env, clear=True):
                body = self.get(self.client(source)).json()
            self.assertEqual((body['triggers'], source.asked, self.boundary.calls), ([], [], ['token-a']), value)

    def test_no_data_is_an_answer_without_the_card(self):
        body = self.get(self.client(FakeSource({}))).json()
        self.assertEqual(body['triggers'], [])


if __name__ == '__main__':
    unittest.main()
