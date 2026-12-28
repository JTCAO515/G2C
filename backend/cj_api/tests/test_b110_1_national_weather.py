"""B110-1 (#I05): National GB/T 2260 QWeather & lio_weather expansion, 4-tier TTL cache, and $0 no-key degradation."""
from contextlib import contextmanager
import json
import unittest

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from cj_api.lio_v4_geo_resolver import get_geo_catalog
from cj_api.lio_weather import (
    city_coordinates,
    degraded_weather_summary,
    reference,
    resolve_weather_city,
    supported_city_count,
)
from cj_api.qweather_tools import (
    CACHE_TTLS,
    QWeather,
    ROUTE as WEATHER_ROUTE,
    WeatherInput,
    register_weather,
    safe_weather_query,
)

KEY = 'offline-qweather-test-key'
OBS_PAYLOAD = {
    'metadata': {'attributions': ['https://developer.qweather.com/attribution.html']},
    'validTime': '2026-12-28T10:00+08:00',
    'condition': {'text': 'Clear', 'code': '100'},
    'temperature': {'value': 6.5, 'unit': '°C'},
    'humidity': 0.45,
}
HOURLY_PAYLOAD = {
    'metadata': OBS_PAYLOAD['metadata'],
    'hours': [dict(OBS_PAYLOAD, forecastTime='2026-12-28T11:00+08:00')],
}
DAILY_PAYLOAD = {
    'metadata': OBS_PAYLOAD['metadata'],
    'days': [{
        'forecastStartTime': '2026-12-28T07:00+08:00',
        'temperatureMin': {'value': -2, 'unit': '°C'},
        'temperatureMax': {'value': 8, 'unit': '°C'},
        'daytime': {'condition': {'text': 'Sunny'}},
    }],
}
ALERTS_PAYLOAD = {
    'metadata': OBS_PAYLOAD['metadata'],
    'alerts': [{
        'id': 'al-1',
        'headline': 'Cold Wave Blue Alert',
        'issuedTime': '2026-12-28T08:00+08:00',
        'description': 'Temperature drop expected.',
        'senderName': 'Meteorological Bureau',
    }],
}


class _Clock:
    def __init__(self, start=1000.0):
        self.now = float(start)

    def __call__(self):
        return self.now


def _mock_client(handler):
    @contextmanager
    def _client():
        with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False) as conn:
            yield conn
    return _client


class NationalWeatherExpansionTests(unittest.TestCase):
    def test_all_372_gbt2260_cities_resolve_with_finite_china_coordinates(self):
        catalog = get_geo_catalog()
        self.assertEqual(supported_city_count(), 372)
        self.assertEqual(len(catalog['cities']), 372)
        for city_key, entry in catalog['cities'].items():
            adcode = entry['adcode']
            by_key = resolve_weather_city(city_key)
            by_adcode = resolve_weather_city(adcode)
            by_zh = resolve_weather_city(entry['official_zh'])
            self.assertIsNotNone(by_key, city_key)
            self.assertIsNotNone(by_adcode, adcode)
            self.assertIsNotNone(by_zh, entry['official_zh'])
            self.assertEqual(by_key.adcode, adcode)
            self.assertEqual(by_adcode.city_key, city_key)
            self.assertTrue(18.0 <= by_key.lat <= 54.0, (city_key, by_key.lat))
            self.assertTrue(73.0 <= by_key.lng <= 135.5, (city_key, by_key.lng))

    def test_eight_language_aliases_exonyms_and_sub_anchors_resolve_nationally(self):
        cases = (
            # Legacy 3 cities preserve exact 2-decimal coordinates
            ('beijing', '110000', ('39.90', '116.41')),
            ('shanghai', '310000', ('31.23', '121.47')),
            ('chengdu', '510100', ('30.57', '104.07')),
            # 8-language aliases & exonyms
            ('베이징', '110000', None),
            ('ペキン', '110000', None),
            ('Pékin', '110000', None),
            ('Pekín', '110000', None),
            ('Peking', '110000', None),
            ('Пекин', '110000', None),
            ('Canton', '440100', None),
            ('상하이', '310000', None),
            # High-growth inbound destinations beyond the old 3/7 city whitelist
            ('张家界', '430800', None),
            ('Zhangjiajie', '430800', None),
            ('哈尔滨', '230100', None),
            ('Harbin', '230100', None),
            ('丽江', '530700', None),
            ('Dali', '532900', None),
            ('Sanya', '460200', None),
            ('Hong Kong', '810000', None),
            ('Macau', '820000', None),
            ('CN_430800', '430800', None),
            # Unambiguous sub-anchors resolve to parent prefecture
            ('阳朔', '450300', None),
            ('九寨沟', '513200', None),
            ('敦煌', '620900', None),
            ('鼓浪屿', '350200', None),
            ('平遥古城', '140700', None),
        )
        for query, expected_adcode, expected_coords in cases:
            with self.subTest(query=query):
                city = resolve_weather_city(query)
                self.assertIsNotNone(city)
                self.assertEqual(city.adcode, expected_adcode)
                if expected_coords is not None:
                    self.assertEqual(city.formatted_coordinates(), expected_coords)
                self.assertIsNotNone(city_coordinates(query))

    def test_unknown_cities_fail_closed_and_unverified_county_reference_stays_none(self):
        for bad in ('Atlantis', 'Tokyo', 'New York', '999999', 'CN_999999', ''):
            with self.subTest(bad=bad):
                self.assertIsNone(resolve_weather_city(bad))
        with self.assertRaises(ValidationError):
            WeatherInput(version='WEATHER.1', kind='current', language='en', city='Atlantis')
        # Unverified county code 330782 (Yiwu) keeps fail-closed None public reference.
        self.assertIsNone(reference('330782'))
        # Major national destinations get verified weather.com.cn reference URLs.
        self.assertEqual(reference('430800'), 'https://www.weather.com.cn/weather/101251101.shtml')
        self.assertEqual(reference('230100'), 'https://www.weather.com.cn/weather/101050101.shtml')

    def test_qweather_input_accepts_national_cities_and_8_locales(self):
        for lang, city_name in (
            ('zh', '张家界'), ('en', 'Harbin'), ('ja', '北京'), ('ko', '상하이'),
            ('fr', 'Pékin'), ('es', 'Pekín'), ('ru', 'Пекин'), ('de', 'Peking'),
        ):
            req = WeatherInput(version='WEATHER.1', kind='daily', language=lang, city=city_name)
            lat_s, lng_s = req.coordinates()
            self.assertTrue(18.0 <= float(lat_s) <= 54.0)
            self.assertTrue(73.0 <= float(lng_s) <= 135.5)

    def test_four_level_tiered_ttl_cache_behavior(self):
        self.assertEqual(CACHE_TTLS, {'alerts': 45, 'current': 600, 'hourly': 1800, 'daily': 10800})
        self.assertTrue(CACHE_TTLS['alerts'] < CACHE_TTLS['current'] < CACHE_TTLS['hourly'] < CACHE_TTLS['daily'])

        clock = _Clock(1000.0)
        calls = {'alerts': 0, 'current': 0, 'hourly': 0, 'daily': 0}

        def handler(http):
            path = http.url.path
            if '/weatheralert/' in path:
                calls['alerts'] += 1
                return httpx.Response(200, json=ALERTS_PAYLOAD)
            if '/current/' in path:
                calls['current'] += 1
                return httpx.Response(200, json=OBS_PAYLOAD)
            if '/hourly/' in path:
                calls['hourly'] += 1
                return httpx.Response(200, json=HOURLY_PAYLOAD)
            calls['daily'] += 1
            return httpx.Response(200, json=DAILY_PAYLOAD)

        qw = QWeather('example.yun.qweatherapi.com', KEY, client=_mock_client(handler), clock=clock)
        reqs = {
            kind: WeatherInput(version='WEATHER.1', kind=kind, language='en', city='Zhangjiajie')
            for kind in ('alerts', 'current', 'hourly', 'daily')
        }
        reserve = lambda _op, _lim: None

        # Initial fill: 1 fetch per tier.
        for kind, req in reqs.items():
            qw.query(req, reserve)
        self.assertEqual(calls, {'alerts': 1, 'current': 1, 'hourly': 1, 'daily': 1})

        # At t+30s: all 4 tiers hit cache (0 new upstream calls).
        clock.now += 30.0
        for req in reqs.values():
            qw.query(req, reserve)
        self.assertEqual(calls, {'alerts': 1, 'current': 1, 'hourly': 1, 'daily': 1})

        # At t+50s (>45s alerts TTL, <600s current TTL): ONLY alerts refetches!
        clock.now += 20.0
        for req in reqs.values():
            qw.query(req, reserve)
        self.assertEqual(calls, {'alerts': 2, 'current': 1, 'hourly': 1, 'daily': 1})

        # At t+610s (>600s current TTL, <1800s hourly TTL): alerts + current refetch; hourly & daily stay cached!
        clock.now += 560.0
        for req in reqs.values():
            qw.query(req, reserve)
        self.assertEqual(calls, {'alerts': 3, 'current': 2, 'hourly': 1, 'daily': 1})

        # At t+1850s (>1800s hourly TTL, <10800s daily TTL): daily STILL cached!
        clock.now += 1240.0
        for req in reqs.values():
            qw.query(req, reserve)
        self.assertEqual(calls['daily'], 1)
        self.assertEqual(calls['hourly'], 2)

        # At t+10850s (>10800s daily TTL): daily finally refetches.
        clock.now += 9000.0
        qw.query(reqs['daily'], reserve)
        self.assertEqual(calls['daily'], 2)

        stats = qw.cache_stats()
        self.assertEqual(stats['daily']['ttl_seconds'], 10800)
        self.assertGreaterEqual(stats['daily']['hits'], 3)

    def test_no_key_safe_degradation_makes_zero_external_calls(self):
        self.assertIsNone(QWeather.from_credentials(None, None))
        self.assertIsNone(QWeather.from_credentials('example.yun.qweatherapi.com', ''))
        self.assertIsNone(QWeather.from_credentials('', KEY))

        req = WeatherInput(version='WEATHER.1', kind='daily', language='en', city='Harbin')
        degraded = safe_weather_query(None, req)
        self.assertFalse(degraded['available'])
        self.assertTrue(degraded['degraded'])
        self.assertEqual(degraded['external_calls'], 0)
        self.assertEqual(degraded['city']['adcode'], '230100')
        self.assertEqual(degraded['city']['public_reference_url'], 'https://www.weather.com.cn/weather/101050101.shtml')

        summary = degraded_weather_summary('张家界', locale='zh')
        self.assertEqual(summary['external_calls'], 0)
        self.assertEqual(summary['city']['city_key'], 'CN_430800')

        # Route registered without service fails closed (401 unauthenticated, 403 not_enabled with bearer) with $0 outbound calls.
        app = FastAPI()
        register_weather(app, service=None)
        with TestClient(app) as client:
            unauth = client.post(
                WEATHER_ROUTE,
                json={'version': 'WEATHER.1', 'kind': 'current', 'language': 'en', 'city': 'Harbin'},
            )
            self.assertEqual(unauth.status_code, 401)
            resp = client.post(
                WEATHER_ROUTE,
                headers={'Authorization': 'Bearer fixture-token'},
                json={'version': 'WEATHER.1', 'kind': 'current', 'language': 'en', 'city': 'Harbin'},
            )
            self.assertEqual(resp.status_code, 403)
            self.assertEqual(resp.json(), {'error': 'not_enabled'})


if __name__ == '__main__':
    unittest.main()
