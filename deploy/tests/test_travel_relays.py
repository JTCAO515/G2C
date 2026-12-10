from contextlib import contextmanager
from datetime import datetime
import json
import os
import re

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from cj_api.plugin_tools import PluginCalls, SHANGHAI
from cj_api.qweather_tools import QWeather, ROUTE as WEATHER, register_weather
from cj_api.variflight_tools import AIRLINES_EN, VariFlight, ROUTE as FLIGHTS, register_flights
from cj_auth.interfaces import AdmissionDecision, AdmissionReason, AdmissionStatus, TrustedPrincipal
from deploy.hk import travel_runtime
from deploy.hk.travel_provider_credentials import install


KEY = 'offline-provider-key'
WEATHER_BODY = dict(version='WEATHER.1', kind='current', language='en', city='beijing')
FLIGHT_BODY = dict(version='FLIGHTS.1', date='2026-11-24', flight_number='MU5102')
HEADERS = {'Authorization': 'Bearer fixture-token'}
OBSERVATION = {
    'metadata': {'attributions': ['https://developer.qweather.com/attribution.html']},
    'validTime': '2026-11-24T10:10+08:00',
    'condition': {'text': 'Few Clouds', 'code': '102'},
    'temperature': {'value': 14.2, 'unit': '°C'},
    'humidity': 0.69,
}


class Checker:
    def check(self, token):
        subject = 'inside' if token == 'fixture-token' else 'outside'
        return AdmissionDecision(AdmissionStatus.ALLOWED, AdmissionReason.ACCEPTED,
                                 TrustedPrincipal('issuer', subject, 'app', 1, 1, 2))


def fixture_transport(handler):
    @contextmanager
    def client():
        with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False) as connection:
            yield connection
    return client


def route_client(tmp_path, register, service):
    app = FastAPI()
    register(app, service=service, checker=Checker(), internal=frozenset({'inside'}),
             calls=PluginCalls(tmp_path / 'calls.sqlite', clock=lambda: datetime(2026, 11, 24, tzinfo=SHANGHAI)))
    return TestClient(app)


def test_weather_signed_internal_city_cache_and_daily_limit(tmp_path):
    seen = []

    def reply(http):
        seen.append(http.url)
        assert http.url.host == 'example.yun.qweatherapi.com'
        assert http.url.path == '/weather/v1/current/39.90/116.41'
        assert dict(http.url.params) == {'lang': 'en', 'localTime': 'true'}
        assert http.headers['x-qw-api-key'] == KEY
        assert 'fixture-token' not in str(http.url)
        return httpx.Response(200, json=OBSERVATION)

    provider = QWeather('example.yun.qweatherapi.com', KEY, client=fixture_transport(reply))
    with route_client(tmp_path, register_weather, provider) as client:
        outside = client.post(WEATHER, json=WEATHER_BODY, headers={'Authorization': 'Bearer outside'})
        assert outside.status_code == 403 and seen == []
        assert client.post(WEATHER, json=dict(WEATHER_BODY, lat=1, lng=1), headers=HEADERS).status_code == 400
        first = client.post(WEATHER, json=WEATHER_BODY, headers=HEADERS)
        assert first.status_code == 200 and first.json()['items'][0]['humidity_percent'] == 69
        for _ in range(199):
            assert client.post(WEATHER, json=WEATHER_BODY, headers=HEADERS).json() == first.json()
        assert client.post(WEATHER, json=WEATHER_BODY, headers=HEADERS).status_code == 429
    assert len(seen) == 1


def test_weather_relay_counts_against_the_month_cap_and_sends_nothing_over_it(tmp_path):
    """A-4 (#2848): the relay's QWeather calls and the trip reminder's share one cap for the month (MonthlyCap)."""
    from cj_api.qweather_tools import MonthlyCap
    seen = []

    def reply(http):
        seen.append(http.url.path)
        return httpx.Response(200, json=OBSERVATION)

    calls = PluginCalls(tmp_path / 'calls.sqlite', clock=lambda: datetime(2026, 11, 24, tzinfo=SHANGHAI))
    service = MonthlyCap(QWeather('example.yun.qweatherapi.com', KEY, client=fixture_transport(reply)), calls, limit=1)
    app = FastAPI()
    register_weather(app, service=service, checker=Checker(), internal=frozenset({'inside'}), calls=calls)
    with TestClient(app) as client:
        assert client.post(WEATHER, json=WEATHER_BODY, headers=HEADERS).status_code == 200
        assert service.month_usage() == ('2026-11', 1)
        over = client.post(WEATHER, json=dict(WEATHER_BODY, city='chengdu'), headers=HEADERS)
        assert (over.status_code, over.json()) == (429, {'error': 'quota_exceeded'})
    assert seen == ['/weather/v1/current/39.90/116.41']   # nothing sent over the cap
    assert service.month_usage() == ('2026-11', 1)


@pytest.mark.parametrize(('kind', 'route', 'data'), [
    ('hourly', 'weather/v1/hourly', dict(hours=[dict(OBSERVATION, forecastTime='2026-11-24T11:00+08:00')])),
    ('daily', 'weather/v1/daily', dict(days=[dict(forecastStartTime='2026-11-24T07:00+08:00',
          temperatureMin=dict(value=3, unit='°C'), temperatureMax=dict(value=12, unit='°C'),
          daytime=dict(condition=dict(text='Sunny')))])),
    ('alerts', 'weatheralert/v1/current', dict(alerts=[dict(id='alert-1', headline='Strong wind',
          description='Test official alert', senderName='Test Authority', issuedTime='2026-11-24T10:00+08:00')])),
])
def test_weather_projections(tmp_path, kind, route, data):
    def reply(http):
        assert http.url.path.startswith('/' + route)
        return httpx.Response(200, json=dict(data, metadata=OBSERVATION['metadata']))

    service = QWeather('example.qweatherapi.com', KEY, client=fixture_transport(reply))
    with route_client(tmp_path, register_weather, service) as client:
        result = client.post(WEATHER, json=dict(WEATHER_BODY, kind=kind), headers=HEADERS)
    assert result.status_code == 200 and len(result.json()['items']) == 1
    if kind == 'alerts':
        assert result.json()['items'][0]['sender'] == 'Test Authority'


def test_flights_caches_fixed_read_only_tool_and_enforces_limit(tmp_path):
    events = []

    def reply(http):
        assert str(http.url) == 'https://c-gw.variflight.com/chat_message/mcp/api'
        assert http.headers['authorization'] == 'Bearer ' + KEY
        call = json.loads(http.content)
        events.append(call['method'])
        if call['method'] == 'initialize':
            value = {'protocolVersion': '2025-06-18'}
            return httpx.Response(200, json=dict(jsonrpc='2.0', id=1, result=value),
                                  headers={'Mcp-Session-Id': 'fixture-session'})
        assert http.headers['mcp-session-id'] == 'fixture-session'
        if call['method'] == 'notifications/initialized':
            return httpx.Response(202)
        assert call['method'] == 'tools/call'
        assert call['params'] == {'name': 'getFlightStatus', 'arguments': {'fnum': 'MU5102', 'date': '2026-11-24'}}
        result = {'structuredContent': {'flights': [{'flightNo': 'MU5102', 'gate': 'B2', 'dep': 'SHA'}]}}
        body = 'event: message\r\ndata: ' + json.dumps(dict(jsonrpc='2.0', id=2, result=result)) + '\r\n\r\n'
        return httpx.Response(200, text=body, headers={'Content-Type': 'text/event-stream'})

    with route_client(tmp_path, register_flights, VariFlight(KEY, client=fixture_transport(reply))) as client:
        assert client.post(FLIGHTS, json=dict(FLIGHT_BODY, date='2026-02-30'), headers=HEADERS).status_code == 400
        for _ in range(50):
            response = client.post(FLIGHTS, json=FLIGHT_BODY, headers=HEADERS)
            assert response.status_code == 200
            assert response.json()['items'] == [{'flight_number': 'MU5102', 'departure': 'SHA', 'gate': 'B2'}]
        assert client.post(FLIGHTS, json=FLIGHT_BODY, headers=HEADERS).status_code == 429
    assert events == ['initialize', 'notifications/initialized', 'tools/call']


def _flight_mcp(result):
    def reply(http):
        call = json.loads(http.content)
        if call['method'] == 'initialize':
            return httpx.Response(200, json=dict(jsonrpc='2.0', id=1, result={'protocolVersion': '2025-06-18'}))
        if call['method'] == 'notifications/initialized':
            return httpx.Response(202)
        return httpx.Response(200, json=dict(jsonrpc='2.0', id=2, result=result))
    return reply


def test_flight_number_status_maps_documented_fields_and_skips_bad_rows(tmp_path):
    """FLIGHTS.1 (#2007): the flight-number lookup forwards supplier text as is, keeps only known fields,
    drops one malformed row without failing the answer, and rejects mixed or malformed requests early."""
    rows = [
        {'flightNo': 'MU5102', 'flightDepcode': 'SHA', 'flightArrcode': 'PEK', 'isShare': 0, 'status': 'Scheduled',
         'flightDeptimePlan': '2026-11-24 08:00:00', 'flightArrtimePlan': '2026-11-24 10:15:00',
         'flightDepTerminal': 'T2', 'flightArrTerminal': 'T3', 'boardingGate': 'B2', 'checkinTable': 'H01-H08',
         'baggageClaim': '12', 'airlineCnName': '东方航空', 'secret': 'dropped'},
        {'flightNo': 'not a flight', 'flightDepcode': 'SHA'},
    ]
    provider = VariFlight(KEY, client=fixture_transport(_flight_mcp({'structuredContent': {'flights': rows}})))
    with route_client(tmp_path, register_flights, provider) as client:
        ok = client.post(FLIGHTS, json=FLIGHT_BODY, headers=HEADERS)
        assert ok.status_code == 200
        body = ok.json()
        assert body['version'] == 'FLIGHTS.1' and body['source'] == 'VariFlight' and body['more'] is False
        assert body['items'] == [{
            'flight_number': 'MU5102', 'departure': 'SHA', 'arrival': 'PEK', 'codeshare': False,
            'status': 'Scheduled', 'planned_departure': '2026-11-24 08:00:00', 'planned_arrival': '2026-11-24 10:15:00',
            'departure_terminal': 'T2', 'arrival_terminal': 'T3', 'gate': 'B2', 'check_in_counter': 'H01-H08',
            'baggage_carousel': '12', 'airline_name_zh': '东方航空', 'airline_name_en': 'China Eastern Airlines'}]
        for bad in (dict(FLIGHT_BODY, flight_number='mu5102'),
                    dict(FLIGHT_BODY, departure='SHA', arrival='PEK'),
                    dict(FLIGHT_BODY, flight_number=None, departure='SHA', arrival='SHA'),
                    dict(FLIGHT_BODY, extra=1)):
            assert client.post(FLIGHTS, json=bad, headers=HEADERS).status_code == 400


# The field names and JSON types of one live getFlightStatus row (HK diagnostic call, 2026-11-28; values
# here are synthetic). The live reply is structuredContent {"kind": "collection", "items": [row]}.
LIVE_STATUS_ROW = {
    'AvgDelay': '10', 'BaggageID': '12', 'BoardGate': 'B2', 'BoardState': '', 'CheckDoor': 'H01-8',
    'CheckinTable': 'H01', 'FlightArr': '北京', 'FlightArrAirport': '首都机场', 'FlightArrTerminal': 'T3',
    'FlightArrcode': 'PEK', 'FlightArrtimeDate': '', 'FlightArrtimeEstDate': '2026-11-28 10:20:00',
    'FlightArrtimePlanDate': '2026-11-28 10:15:00', 'FlightCompany': '中国国际航空', 'FlightDep': '上海',
    'FlightDepAirport': '虹桥机场', 'FlightDepTerminal': 'T2', 'FlightDepcode': 'SHA', 'FlightDeptimeDate': '',
    'FlightDeptimeEstDate': '2026-11-28 08:05:00', 'FlightDeptimePlanDate': '2026-11-28 08:00:00',
    'FlightNo': 'CA1501', 'FlightState': '计划', 'FlightStatusCode': 0, 'FlightYear': '95%',
    'aircraftNumber': 'B1234', 'aircraftType': '空客', 'airlinesCode': 'CA', 'arrLat': 40.08, 'arrLon': 116.58,
    'cancelRate': '', 'depLat': 31.19, 'depLon': 121.33, 'distance': 1178, 'dst_timezone': 28800, 'fcategory': 0,
    'flightDesc': '', 'flightPic': '', 'food': '有餐食', 'generic': 'A330',
    'linkUrl': 'https://example.invalid/' + 'x' * 229,
    'minPriceInfoList': [{'EPrice': 900, 'FPrice': 3000, 'minPrice': 800, 'detailList': [
        {'arr': 'PEK', 'arrCityName': '北京', 'date': '2026-11-28', 'dep': 'SHA', 'depCityName': '上海', 'fnum': 'CA1501'}]}],
    'miniAirplaneModels': 'A330-300', 'ontimeRate': '95%', 'org_timezone': 28800, 'reachExit': 'A1口',
    'routeTime': '2小时15分', 'shareFlight': '', 'size': '宽体', 'stopAndForceLanding': [], 'uuid': '', 'wifi': '无',
}


def test_live_flight_status_row_maps_its_pascal_case_fields(tmp_path):
    """FLIGHTS.1 against the real getFlightStatus shape: the first HK call answered 502 because none of the
    PascalCase fields matched an alias (#2026, 2026-11-28). Blank supplier values stay absent."""
    reply = {'structuredContent': {'kind': 'collection', 'items': [LIVE_STATUS_ROW]}}
    provider = VariFlight(KEY, client=fixture_transport(_flight_mcp(reply)))
    with route_client(tmp_path, register_flights, provider) as client:
        response = client.post(FLIGHTS, json=dict(FLIGHT_BODY, flight_number='CA1501'), headers=HEADERS)
        assert response.status_code == 200, response.text
        assert response.json()['items'] == [{
            'flight_number': 'CA1501', 'departure': 'SHA', 'arrival': 'PEK', 'status': '计划',
            'planned_departure': '2026-11-28 08:00:00', 'planned_arrival': '2026-11-28 10:15:00',
            'departure_terminal': 'T2', 'arrival_terminal': 'T3', 'gate': 'B2', 'check_in_counter': 'H01',
            'baggage_carousel': '12', 'airline_name_zh': '中国国际航空', 'airline_name_en': 'Air China',
            'departure_airport_name_zh': '虹桥机场', 'arrival_airport_name_zh': '首都机场'}]


def test_flights_plugin_never_returns_chinese_text_as_an_english_name(tmp_path):
    """#1651 review P3-1 (#1657): getFlightList's `airlineName` is often Chinese; like TRANSPORT.1, the FLIGHTS.1
    exit only keeps an `*_en` name that is ASCII, so the client never shows Chinese text as the English name."""
    assert 'ZZ' not in AIRLINES_EN
    base = {'flightNo': 'ZZ5102', 'flightDepcode': 'SHA', 'flightArrcode': 'PEK', 'airlineCnName': '东方航空'}
    rows = [dict(base, airlineName='东方航空', departureAirportNameEn='上海虹桥', arrivalAirportNameEn='Beijing Capital'),
            dict(base, flightNo='ZZ1501', airlineNameEn='Air China', airlineName='中国国际航空')]
    provider = VariFlight(KEY, client=fixture_transport(_flight_mcp({'structuredContent': {'flights': rows}})))
    with route_client(tmp_path, register_flights, provider) as client:
        response = client.post(FLIGHTS, json=FLIGHT_BODY, headers=HEADERS)
    assert response.status_code == 200, response.text
    first, second = response.json()['items']
    assert 'airline_name_en' not in first and 'departure_airport_name_en' not in first
    assert first['arrival_airport_name_en'] == 'Beijing Capital' and first['airline_name_zh'] == '东方航空'
    assert second['airline_name_en'] == 'Air China'


def test_airline_table_holds_plain_ascii_names_keyed_by_two_character_codes():
    """#1657: the static English carrier names (IATA airline code search, legal suffix removed)."""
    assert AIRLINES_EN['MU'] == 'China Eastern Airlines' and AIRLINES_EN['CA'] == 'Air China'
    for code, name in AIRLINES_EN.items():
        assert re.fullmatch('[A-Z0-9]{2}', code), code
        assert name and name.isascii() and name == name.strip() and '  ' not in name and len(name) <= 120, code
        assert not re.search(r'\b(?:Co|Ltd|LTD|Limited|Company|dba)\b', name), code


def test_airline_table_fills_only_a_missing_or_non_english_name(tmp_path):
    """#1657: supplier English (ASCII) wins; for a carrier the supplier named in Chinese, the table fills in when
    there is no English name or it is Chinese, keyed by the flight number's two-character code. A row with no airline
    name, or a code outside the table, keeps the original behaviour."""
    assert 'ZZ' not in AIRLINES_EN
    base = {'flightDepcode': 'SHA', 'flightArrcode': 'PEK'}
    rows = [dict(base, flightNo='MU5102', airlineCnName='东方航空', airlineName='东方航空'),
            dict(base, flightNo='CA1501', airlineNameEn='Air China Limited', airlineName='中国国际航空'),
            dict(base, flightNo='3U8888', airlineCnName='四川航空'),
            dict(base, flightNo='3U8889'),
            dict(base, flightNo='ZZ123', airlineCnName='某某航空', airlineName='某某航空'),
            dict(base, flightNo='ZZ124', airlineName='Some Air'),
            # A three-letter (ICAO-style) prefix: KNA is Kunming Airlines, not KN China United; never guess.
            dict(base, flightNo='KNA1234', airlineCnName='昆明航空')]
    provider = VariFlight(KEY, client=fixture_transport(_flight_mcp({'structuredContent': {'flights': rows}})))
    with route_client(tmp_path, register_flights, provider) as client:
        response = client.post(FLIGHTS, json=FLIGHT_BODY, headers=HEADERS)
    assert response.status_code == 200, response.text
    assert [item.get('airline_name_en') for item in response.json()['items']] == [
        'China Eastern Airlines', 'Air China Limited', 'Sichuan Airlines', None, None, 'Some Air', None]


def test_flight_number_status_with_no_usable_rows_is_supplier_unavailable(tmp_path):
    provider = VariFlight(KEY, client=fixture_transport(_flight_mcp(
        {'structuredContent': {'flights': [{'flightNo': 'bad number'}]}})))
    with route_client(tmp_path, register_flights, provider) as client:
        response = client.post(FLIGHTS, json=FLIGHT_BODY, headers=HEADERS)
        assert response.status_code == 502 and response.json() == {'error': 'supplier_unavailable'}


def test_provider_payment_hold_survives_restart_and_never_redirects(tmp_path, monkeypatch):
    seen = []

    def reply(http):
        seen.append(http.url.host)
        return httpx.Response(402, text='recharge the provider account')

    monkeypatch.setattr(travel_runtime, 'authorization', lambda: None)
    stop = tmp_path / 'weather.payment-hold'
    for _ in range(2):
        provider = QWeather('example.qweatherapi.com', KEY, client=fixture_transport(reply))
        guard = travel_runtime.GuardedTravel(provider, stop)
        with route_client(tmp_path, register_weather, guard) as client:
            result = client.post(WEATHER, json=WEATHER_BODY, headers=HEADERS)
            assert result.status_code == 503 and 'recharge' not in result.text
    assert seen == ['example.qweatherapi.com']
    assert stop.stat().st_mode & 0o777 == 0o600

    def redirected(http):
        assert http.url.host == 'example.qweatherapi.com'
        return httpx.Response(302, headers={'Location': 'https://elsewhere.invalid/collect'})

    with route_client(tmp_path, register_weather, QWeather('example.qweatherapi.com', KEY, client=fixture_transport(redirected))) as client:
        assert client.post(WEATHER, json=WEATHER_BODY, headers=HEADERS).status_code == 502


@pytest.mark.parametrize('payload', [dict(OBSERVATION, condition=dict(text=KEY)), dict(OBSERVATION, precipitation='broken')])
def test_provider_response_echo_and_invalid_fields_are_rejected(tmp_path, payload):
    def reply(_):
        return httpx.Response(200, json=payload)

    with route_client(tmp_path, register_weather, QWeather('example.qweatherapi.com', KEY, client=fixture_transport(reply))) as client:
        result = client.post(WEATHER, json=WEATHER_BODY, headers=HEADERS)
        assert result.status_code == 502 and KEY not in result.text


def test_optional_credentials_backup_only_one_row_and_fail_closed(tmp_path):
    env = tmp_path / 'api.env'
    before = (b'CJ_SUPABASE_RUNTIME_URI=fixture\nCJ_BETA_CONFIRMATION_B64=fixture\n'
              b'CJ_QWEATHER_KEY=old-weather\nCJ_BETA_HISTORY_B64=fixture\n')
    env.write_bytes(before)
    env.chmod(0o600)
    owner = (os.getuid(), os.getgid())
    install(env, 'CJ_QWEATHER_KEY', b'replacement-weather\n', owner)
    assert env.read_bytes() == before.replace(b'old-weather', b'replacement-weather')
    backup, = tmp_path.glob('api.env.before-travel-*')
    assert backup.read_bytes() == before and backup.stat().st_mode & 0o777 == 0o600
    assert env.stat().st_mode & 0o777 == 0o600
    env.chmod(0o640)
    with pytest.raises(ValueError, match='identity'):
        install(env, 'CJ_VARIFLIGHT_MCP_KEY', b'other-fixture-key\n', owner)
    assert b'CJ_VARIFLIGHT_MCP_KEY' not in env.read_bytes()
    env.chmod(0o600)
    env.write_bytes(before.replace(b'old-weather', 'unusual\u0085separator'.encode()))
    with pytest.raises(ValueError, match='format'):
        install(env, 'CJ_VARIFLIGHT_MCP_KEY', b'other-fixture-key\n', owner)
