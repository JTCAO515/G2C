"""B110-1 (#I05): National GB/T 2260 QWeather & lio_weather expansion, 372 unique city centers, require_suffix guard, 4-tier TTL cache, and $0 no-key degradation."""
from contextlib import contextmanager
import math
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
    VERSION as QWEATHER_VERSION,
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


def _haversine_km(lat1, lng1, lat2, lng2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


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
    def test_all_372_gbt2260_cities_resolve_to_unique_real_city_centers_zero_capital_spoofing(self):
        """[P1-4] Every single one of the 372 cities resolves to its own real city_center coordinate
        (zero provincial-capital fallback spoofing)."""
        catalog = get_geo_catalog()
        self.assertEqual(supported_city_count(), 372)
        self.assertEqual(len(catalog['cities']), 372)
        seen_coords = set()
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
            self.assertEqual(by_key.coordinate_precision, 'city_center')
            # Sansha (CN_460300) is at 16.83N; northernmost Heilongjiang ~50.4N.
            self.assertTrue(16.0 <= by_key.lat <= 54.0, (city_key, by_key.lat))
            self.assertTrue(73.0 <= by_key.lng <= 135.5, (city_key, by_key.lng))
            seen_coords.add((round(by_key.lat, 4), round(by_key.lng, 4)))
        # All 372 cities have distinct administrative-seat coordinates (no capital clones!).
        self.assertEqual(len(seen_coords), 372)

        # Spot-check distant non-capital cities are NOT placed at their provincial capitals!
        distant_pairs = (
            ('CN_150700', 'CN_150100', 800.0),   # Hulunbuir vs Hohhot (~1000+ km)
            ('CN_654300', 'CN_650100', 400.0),   # Altay vs Urumqi (~450+ km)
            ('CN_653200', 'CN_650100', 900.0),   # Hotan vs Urumqi (~980+ km)
            ('CN_542500', 'CN_540100', 900.0),   # Ngari vs Lhasa (~1050+ km)
            ('CN_532800', 'CN_530100', 350.0),   # Xishuangbanna vs Kunming (~390+ km)
            ('CN_440800', 'CN_440100', 300.0),   # Zhanjiang vs Guangzhou (~360+ km)
        )
        for city_ck, capital_ck, min_km in distant_pairs:
            c = resolve_weather_city(city_ck)
            cap = resolve_weather_city(capital_ck)
            dist = _haversine_km(c.lat, c.lng, cap.lat, cap.lng)
            self.assertGreater(dist, min_km, (city_ck, capital_ck, dist))

    def test_p1_4_require_suffix_ambiguous_bare_names_do_not_mismatch(self):
        """[P1-4] Bare ambiguous names (`朝阳`, `吉林`, `中山`, `东方`, `阿里`, `海南`, `天门`, `和田`)
        must return None fail-closed, while explicit suffixed forms & adcodes resolve cleanly."""
        ambiguous_cases = (
            ('朝阳', '朝阳市', '211300'),
            ('吉林', '吉林市', '220200'),
            ('中山', '中山市', '442000'),
            ('东方', '东方市', '469007'),
            ('阿里', '阿里地区', '542500'),
            ('海南', '海南藏族自治州', '632500'),
            ('天门', '天门市', '429006'),
            ('和田', '和田地区', '653200'),
        )
        for bare, official, adcode in ambiguous_cases:
            with self.subTest(bare=bare, official=official):
                self.assertIsNone(resolve_weather_city(bare))
                resolved = resolve_weather_city(official)
                self.assertIsNotNone(resolved)
                self.assertEqual(resolved.adcode, adcode)
                self.assertEqual(resolve_weather_city(adcode).adcode, adcode)

    def test_eight_language_aliases_exonyms_and_sub_anchors_resolve_nationally(self):
        cases = (
            ('beijing', '110000', ('39.90', '116.41')),
            ('shanghai', '310000', ('31.23', '121.47')),
            ('chengdu', '510100', ('30.57', '104.07')),
            ('베이징', '110000', None),
            ('ペキン', '110000', None),
            ('Pékin', '110000', None),
            ('Pekín', '110000', None),
            ('Peking', '110000', None),
            ('Пекин', '110000', None),
            ('Canton', '440100', None),
            ('상하이', '310000', None),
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
        self.assertIsNone(reference('330782'))
        self.assertEqual(reference('430800'), 'https://www.weather.com.cn/weather/101251101.shtml')
        self.assertEqual(reference('230100'), 'https://www.weather.com.cn/weather/101050101.shtml')

    def test_qweather_input_accepts_national_cities_and_8_locales(self):
        for lang, city_name in (
            ('zh', '张家界'), ('en', 'Harbin'), ('ja', '北京'), ('ko', '상하이'),
            ('fr', 'Pékin'), ('es', 'Pekín'), ('ru', 'Пекин'), ('de', 'Peking'),
        ):
            req = WeatherInput(version='WEATHER.1', kind='daily', language=lang, city=city_name)
            lat_s, lng_s = req.coordinates()
            self.assertTrue(16.0 <= float(lat_s) <= 54.0)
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

        for kind, req in reqs.items():
            qw.query(req, reserve)
        self.assertEqual(calls, {'alerts': 1, 'current': 1, 'hourly': 1, 'daily': 1})

        clock.now += 30.0
        for req in reqs.values():
            qw.query(req, reserve)
        self.assertEqual(calls, {'alerts': 1, 'current': 1, 'hourly': 1, 'daily': 1})

        clock.now += 20.0
        for req in reqs.values():
            qw.query(req, reserve)
        self.assertEqual(calls, {'alerts': 2, 'current': 1, 'hourly': 1, 'daily': 1})

        clock.now += 560.0
        for req in reqs.values():
            qw.query(req, reserve)
        self.assertEqual(calls, {'alerts': 3, 'current': 2, 'hourly': 1, 'daily': 1})

        clock.now += 1240.0
        for req in reqs.values():
            qw.query(req, reserve)
        self.assertEqual(calls['daily'], 1)
        self.assertEqual(calls['hourly'], 2)

        clock.now += 9000.0
        qw.query(reqs['daily'], reserve)
        self.assertEqual(calls['daily'], 2)

        stats = qw.cache_stats()
        self.assertEqual(stats['daily']['ttl_seconds'], 10800)
        self.assertGreaterEqual(stats['daily']['hits'], 3)

    def test_no_key_safe_degradation_makes_zero_external_calls_and_consistent_weather_version(self):
        self.assertIsNone(QWeather.from_credentials(None, None))
        self.assertIsNone(QWeather.from_credentials('example.yun.qweatherapi.com', ''))
        self.assertIsNone(QWeather.from_credentials('', KEY))

        req_city = WeatherInput(version='WEATHER.1', kind='daily', language='en', city='Harbin')
        degraded_city = safe_weather_query(None, req_city)
        self.assertEqual(degraded_city['version'], QWEATHER_VERSION)
        self.assertEqual(degraded_city['kind'], 'daily')
        self.assertFalse(degraded_city['available'])
        self.assertTrue(degraded_city['degraded'])
        self.assertEqual(degraded_city['external_calls'], 0)
        self.assertEqual(degraded_city['city']['adcode'], '230100')
        self.assertEqual(degraded_city['city']['coordinate_precision'], 'city_center')
        self.assertEqual(degraded_city['city']['public_reference_url'], 'https://www.weather.com.cn/weather/101050101.shtml')

        req_coords = WeatherInput(version='WEATHER.1', kind='alerts', language='en', lat=39.9, lng=116.4)
        degraded_coords = safe_weather_query(None, req_coords)
        self.assertEqual(degraded_coords['version'], QWEATHER_VERSION)
        self.assertEqual(degraded_coords['kind'], 'alerts')

        summary = degraded_weather_summary('张家界', locale='zh')
        self.assertEqual(summary['external_calls'], 0)
        self.assertEqual(summary['city']['city_key'], 'CN_430800')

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
