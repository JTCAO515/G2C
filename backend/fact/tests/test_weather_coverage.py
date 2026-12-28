"""Per-day weather coverage honesty (`observed / missing / stale`) & timestamp separation (D04)."""
from datetime import date, datetime, timezone
import json
from types import SimpleNamespace

from cj_fact.live_source import _weather_result, evaluate_weather_coverage


def _make_query(start: str, end: str):
    return SimpleNamespace(
        fact_key='weather',
        region='beijing',
        dates=SimpleNamespace(start=date.fromisoformat(start), end=date.fromisoformat(end)),
        conditions=(('calendar_timezone', 'Asia/Shanghai'),),
    )


def _amap_payload(adcode: str, reporttime: str | None, dates: list[str]) -> bytes:
    forecast = {
        'adcode': adcode,
        'casts': [{'date': d, 'dayweather': '晴', 'daytemp': '8', 'nighttemp': '-2'} for d in dates],
    }
    if reporttime is not None:
        forecast['reporttime'] = reporttime
    return json.dumps(
        {'status': '1', 'infocode': '10000', 'count': '1', 'forecasts': [forecast]},
        ensure_ascii=False,
    ).encode('utf-8')


def test_partial_5_requested_3_returned_never_labeled_observed():
    query = _make_query('2026-12-28', '2027-01-01')
    raw = _amap_payload('110000', '2026-12-28 08:30:00', ['2026-12-28', '2026-12-29', '2026-12-30'])
    fetched = datetime(2026, 12, 28, 1, 0, 0, tzinfo=timezone.utc)  # 09:00 CST

    result = _weather_result(query, 'test-secret-key', raw, '110000', fetched_at=fetched)

    assert result['status'] == 'partial'
    assert result['status'] != 'observed'
    assert result['reason'] == 'partial_forecast_coverage'
    assert result['reported_at'] == '2026-12-28 08:30:00'
    assert result['fetched_at'] == '2026-12-28T01:00:00+00:00'
    assert result['reported_at'] != result['fetched_at']
    assert result['day_coverage'] == [
        {'date': '2026-12-28', 'status': 'observed'},
        {'date': '2026-12-29', 'status': 'observed'},
        {'date': '2026-12-30', 'status': 'observed'},
        {'date': '2026-12-31', 'status': 'missing'},
        {'date': '2027-01-01', 'status': 'missing'},
    ]
    assert result['coverage'] == {
        'requested_days': 5,
        'observed_days': 3,
        'stale_days': 0,
        'missing_days': 2,
        'missing_dates': ['2026-12-31', '2027-01-01'],
        'stale_dates': [],
        'complete': False,
    }


def test_full_fresh_coverage_is_observed():
    query = _make_query('2026-12-28', '2026-12-30')
    raw = _amap_payload('110000', '2026-12-28 08:30:00', ['2026-12-28', '2026-12-29', '2026-12-30'])
    fetched = datetime(2026, 12, 28, 1, 0, 0, tzinfo=timezone.utc)

    result = _weather_result(query, 'test-secret-key', raw, '110000', fetched_at=fetched)

    assert result['status'] == 'observed'
    assert result['reason'] == 'provider_forecast_not_future_guarantee'
    assert result['coverage']['complete'] is True
    assert result['coverage']['missing_days'] == 0
    assert result['coverage']['stale_days'] == 0
    assert all(row['status'] == 'observed' for row in result['day_coverage'])


def test_stale_report_older_than_24h_or_missing_reporttime_is_marked_stale():
    query = _make_query('2026-12-28', '2026-12-29')
    raw_old = _amap_payload('110000', '2026-12-26 08:00:00', ['2026-12-28', '2026-12-29'])
    fetched = datetime(2026, 12, 28, 1, 0, 0, tzinfo=timezone.utc)  # 49h after reporttime

    res_old = _weather_result(query, 'test-secret-key', raw_old, '110000', fetched_at=fetched)
    assert res_old['status'] == 'stale'
    assert res_old['coverage']['complete'] is False
    assert res_old['coverage']['stale_days'] == 2
    assert res_old['coverage']['stale_dates'] == ['2026-12-28', '2026-12-29']
    assert all(row['status'] == 'stale' and row['reason'] == 'report_older_than_24h' for row in res_old['day_coverage'])

    raw_missing_rt = _amap_payload('110000', None, ['2026-12-28', '2026-12-29'])
    res_missing_rt = _weather_result(query, 'test-secret-key', raw_missing_rt, '110000', fetched_at=fetched)
    assert res_missing_rt['status'] == 'stale'
    assert res_missing_rt['reported_at'] is None
    assert all(row['reason'] == 'provider_reporttime_missing' for row in res_missing_rt['day_coverage'])


def test_past_forecast_day_and_zero_overlap_coverage():
    past = evaluate_weather_coverage(
        '2026-12-27',
        '2026-12-28',
        [{'date': '2026-12-27', 'dayweather': '晴'}, {'date': '2026-12-28', 'dayweather': '多云'}],
        provider_reporttime='2026-12-28 08:00:00',
        fetched_at='2026-12-28T09:00:00+08:00',
    )
    assert past['status'] == 'stale'
    assert past['day_coverage'][0] == {'date': '2026-12-27', 'status': 'stale', 'reason': 'forecast_day_in_past'}
    assert past['day_coverage'][1] == {'date': '2026-12-28', 'status': 'observed'}

    empty = evaluate_weather_coverage(
        '2027-01-10',
        '2027-01-12',
        [],
        provider_reporttime='2026-12-28 08:00:00',
        fetched_at='2026-12-28T09:00:00+08:00',
    )
    assert empty['status'] == 'unknown'
    assert empty['coverage']['missing_days'] == 3
    assert all(row['status'] == 'missing' for row in empty['day_coverage'])


def test_utc_iso_reporttime_uses_calendar_timezone_for_past_day_staleness():
    """P1-4: 2026-12-27T17:00:00Z is already 2026-12-28 01:00 in Asia/Shanghai, so 2026-12-27 is past (stale)."""
    res = evaluate_weather_coverage(
        '2026-12-27',
        '2026-12-28',
        [{'date': '2026-12-27', 'dayweather': '晴'}, {'date': '2026-12-28', 'dayweather': '多云'}],
        provider_reporttime='2026-12-27T17:00:00Z',
        fetched_at='2026-12-27T17:10:00Z',
        calendar_timezone='Asia/Shanghai',
    )
    assert res['status'] == 'stale'
    assert res['day_coverage'] == [
        {'date': '2026-12-27', 'status': 'stale', 'reason': 'forecast_day_in_past'},
        {'date': '2026-12-28', 'status': 'observed'},
    ]
    assert res['coverage']['stale_dates'] == ['2026-12-27']
    assert res['coverage']['complete'] is False
