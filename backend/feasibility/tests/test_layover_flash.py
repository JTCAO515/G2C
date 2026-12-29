"""Tests for #B01 Transit Flash dynamic turnback & 240h eligibility engine."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import math
import re

import pytest

from cj_fact import arrival
from cj_feasibility import layover_flash as lf

BEIJING = timezone(timedelta(hours=8))


def _dt(hour: int, minute: int = 0, day: int = 29) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=BEIJING)


def test_all_six_hubs_have_verified_luggage_three_routes_and_pure_chinese_driver_cards():
    hubs = lf.list_supported_hubs()
    assert [h['code'] for h in hubs] == ['PVG', 'PKX', 'PEK', 'CAN', 'TFU', 'HKG']
    for code in lf.SUPPORTED_HUB_CODES:
        spec = lf.HUBS[code]
        assert len(spec.luggage_spots) >= 1
        assert [r.tier_hours for r in spec.micro_routes] == [2.5, 4.5, 7.0]
        assert all(r.max_radius_from_express_mins <= 15 for r in spec.micro_routes)
        assert len(spec.airside_options) >= 3
        for term in spec.terminals:
            main = spec.driver_card_main_zh[term]
            addr = spec.driver_card_address_zh[term]
            # Driver card BrightFace must be pure Simplified Chinese (zero Latin letters)
            assert not re.search(r'[A-Za-z]', main), f'{code} {term} main has Latin: {main}'
            assert not re.search(r'[A-Za-z]', addr), f'{code} {term} addr has Latin: {addr}'


def test_exact_turnback_formula_matches_spec():
    # PVG: 08:00 arrival -> 18:00 next departure (10h layover), live_transfer=38m, checked through + luggage storage
    # latest_turnback = 18:00 - 150m - ceil(38 * 1.35)[=52m] - 20m = 18:00 - 222m = 14:18
    # earliest_city = 08:00 + 45m + 38m = 09:23
    # net_city_window = 14:18 - 09:23 = 295m (4.92h -> selects 4.5h route)
    res = lf.evaluate_layover_flash(
        hub_code='PVG',
        arrival_at=_dt(8, 0),
        next_departure_at=_dt(18, 0),
        live_transfer_mins=38,
        bags_checked_through=True,
        uses_luggage_storage=True,
        terminal='T2',
    )
    assert res['can_enter_city'] is True
    assert res['decision'] == 'enter_city_flash'
    assert res['formula_breakdown']['intl_checkin_security_buffer_mins'] == 150
    assert res['formula_breakdown']['buffered_return_transfer_mins'] == math.ceil(38 * 1.35) == 52
    assert res['formula_breakdown']['luggage_pickup_mins'] == 20
    assert res['formula_breakdown']['total_return_deduction_mins'] == 222
    assert res['latest_turnback_at'] == _dt(14, 18).isoformat()
    assert res['turnback_alert_at'] == _dt(13, 48).isoformat()
    assert res['earliest_city_arrival_at'] == _dt(9, 23).isoformat()
    assert res['net_city_window_mins'] == 295
    assert res['recommended_route']['tier_hours'] == 4.5
    assert '边检现场最终裁量' in res['disclaimers']['border_discretion_zh']
    assert 'not a flight-punctuality' in res['disclaimers']['border_discretion_en']


def test_fail_closed_when_net_city_window_below_3_5h():
    # PVG: 10:00 -> 17:00 (7h total) -> earliest_city = 11:23, latest_turnback = 13:18 -> 115m < 210m
    res = lf.evaluate_layover_flash(
        hub_code='PVG',
        arrival_at=_dt(10, 0),
        next_departure_at=_dt(17, 0),
        live_transfer_mins=38,
        bags_checked_through=True,
        uses_luggage_storage=True,
    )
    assert res['can_enter_city'] is False
    assert res['decision'] == 'stay_airside_fail_closed'
    assert 'net_city_window_below_3_5h' in res['block_reasons']
    assert res['recommended_route'] is None
    assert len(res['airside_fallback_options']) == 3
    assert any(opt['category'] == 'lounge' for opt in res['airside_fallback_options'])
    assert any(opt['category'] == 'dining' for opt in res['airside_fallback_options'])


def test_fail_closed_exact_209_vs_210_minute_boundary():
    # HKG default transfer=28 -> buffered=ceil(28*1.35)=38, luggage=20, buffer=150 => total return=208
    # inbound_exit=45 + transfer=28 => 73
    # For net=210 => total layover = 73 + 208 + 210 = 491 min
    arr = _dt(8, 0)
    res_209 = lf.evaluate_layover_flash(
        hub_code='HKG',
        arrival_at=arr,
        next_departure_at=arr + timedelta(minutes=490),
    )
    assert res_209['net_city_window_mins'] == 209
    assert res_209['can_enter_city'] is False

    res_210 = lf.evaluate_layover_flash(
        hub_code='HKG',
        arrival_at=arr,
        next_departure_at=arr + timedelta(minutes=491),
    )
    assert res_210['net_city_window_mins'] == 210
    assert res_210['can_enter_city'] is True
    assert res_210['recommended_route']['tier_hours'] == 2.5


def test_fail_closed_on_roundtrip_a_cn_a_even_with_long_layover():
    rules = arrival.load_rules()
    today = date.fromisoformat(rules['checked_at'])
    arr = datetime.combine(today, datetime.min.time(), BEIJING).replace(hour=8)
    dep = arr + timedelta(hours=14)

    # Explicit A -> CN -> A flag
    res_flag = lf.evaluate_layover_flash(
        hub_code='PKX',
        arrival_at=arr,
        next_departure_at=dep,
        is_roundtrip_a_cn_a=True,
        nationality='US',
        rules=rules,
        today=today,
    )
    assert res_flag['can_enter_city'] is False
    assert res_flag['decision'] == 'stay_airside_fail_closed'
    assert 'roundtrip_a_cn_a_ineligible_for_transit' in res_flag['block_reasons']
    assert res_flag['transit_eligibility']['outcome'] == 'visa_required'
    assert res_flag['recommended_route'] is None

    # Implicit matching origin_region == onward_region ('US' -> CAN -> 'US')
    res_regions = lf.evaluate_layover_flash(
        hub_code='CAN',
        arrival_at=arr,
        next_departure_at=dep,
        origin_region='us',
        onward_region='US',
        nationality='US',
        rules=rules,
        today=today,
    )
    assert res_regions['can_enter_city'] is False
    assert 'roundtrip_a_cn_a_ineligible_for_transit' in res_regions['block_reasons']

    # Third-country onward ('US' -> PVG -> 'JP') with US passport qualifies for 240h TRANSIT via visa_stay.py
    res_third = lf.evaluate_layover_flash(
        hub_code='PVG',
        arrival_at=arr,
        next_departure_at=dep,
        origin_region='US',
        onward_region='JP',
        nationality='US',
        rules=rules,
        today=today,
    )
    assert res_third['can_enter_city'] is True
    assert res_third['transit_eligibility']['outcome'] == 'transit'
    assert res_third['transit_eligibility']['policy_id'] == 'transit-240h'
    assert res_third['recommended_route']['tier_hours'] == 7.0


def test_visa_stay_integration_blocks_uncovered_nationality():
    rules = arrival.load_rules()
    today = date.fromisoformat(rules['checked_at'])
    arr = datetime.combine(today, datetime.min.time(), BEIJING).replace(hour=7)
    dep = arr + timedelta(hours=13)
    res = lf.evaluate_layover_flash(
        hub_code='TFU',
        arrival_at=arr,
        next_departure_at=dep,
        origin_region='IN',
        onward_region='JP',
        nationality='XX',
        rules=rules,
        today=today,
    )
    assert res['can_enter_city'] is False
    assert res['transit_eligibility']['outcome'] == 'check_official'
    assert any(r.startswith('visa_check_failed:') for r in res['block_reasons'])


def test_adr_0018_unbundled_pricing_and_no_package_total():
    res = lf.evaluate_layover_flash(
        hub_code='PEK',
        arrival_at=_dt(6, 30),
        next_departure_at=_dt(20, 30),
        terminal='T3',
    )
    assert res['can_enter_city'] is True
    assert res['unbundled_compliance']['separate_sellers_only'] is True
    assert res['unbundled_compliance']['combined_package_price_prohibited'] is True
    assert 'package_total' not in res
    assert 'bundle_price' not in res
    assert len(res['unbundled_items']) >= 4
    assert all(item['bundled'] is False for item in res['unbundled_items'])
    assert len({item['seller_name'] for item in res['unbundled_items']}) == len(res['unbundled_items'])


def test_validation_rejects_naive_timestamps_or_bad_hub():
    with pytest.raises(ValueError, match='unsupported layover hub'):
        lf.evaluate_layover_flash(hub_code='LAX', arrival_at=_dt(8), next_departure_at=_dt(18))
    with pytest.raises(ValueError, match='timezone-aware'):
        lf.evaluate_layover_flash(hub_code='PVG', arrival_at=datetime(2026, 12, 29, 8, 0), next_departure_at=_dt(18))
    with pytest.raises(ValueError, match='strictly later'):
        lf.evaluate_layover_flash(hub_code='PVG', arrival_at=_dt(18), next_departure_at=_dt(8))
