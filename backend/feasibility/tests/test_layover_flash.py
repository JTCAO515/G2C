"""Tests for #B01 Transit Flash dynamic turnback & 240h eligibility engine (incl. R1 P0/P1/P2 gates)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import re

import pytest

from cj_fact import arrival
from cj_feasibility import layover_flash as lf

BEIJING = timezone(timedelta(hours=8))


def _dt(hour: int, minute: int = 0, day: int = 29) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=BEIJING)


def _rules_and_today():
    rules = arrival.load_rules()
    return rules, date.fromisoformat(rules['checked_at'])


def test_all_six_hubs_can_t2_t3_only_verified_luggage_and_pure_chinese_driver_cards():
    hubs = lf.list_supported_hubs()
    assert [h['code'] for h in hubs] == ['PVG', 'PKX', 'PEK', 'CAN', 'TFU', 'HKG']
    # [P0-2] Guangzhou Baiyun active terminals are T2 & T3 (old T1 closed)
    assert lf.HUBS['CAN'].terminals == ('T2', 'T3')
    assert 'T1' not in lf.HUBS['CAN'].driver_card_main_zh
    assert '3号航站楼' in lf.HUBS['CAN'].driver_card_main_zh['T3']
    assert '白云机场东' in lf.HUBS['CAN'].terminal_transit_note_zh['T3']
    assert '高增' in lf.HUBS['CAN'].terminal_transit_note_zh['T3']

    for code in lf.SUPPORTED_HUB_CODES:
        spec = lf.HUBS[code]
        assert len(spec.luggage_spots) >= 1
        assert [r.tier_hours for r in spec.micro_routes] == [2.5, 4.5, 7.0]
        assert all(r.max_radius_from_express_mins <= 15 for r in spec.micro_routes)
        assert len(spec.airside_options) >= 3
        for term in spec.terminals:
            main = spec.driver_card_main_zh[term]
            addr = spec.driver_card_address_zh[term]
            assert not re.search(r'[A-Za-z]', main), f'{code} {term} main has Latin: {main}'
            assert not re.search(r'[A-Za-z]', addr), f'{code} {term} addr has Latin: {addr}'


def test_exact_integer_ceil_formula_and_no_ieee754_drift():
    # [P2] 180 * 1.35 == 243 exactly (never 244 from float drift)
    assert lf.ceil_congested_transfer_mins(180) == 243
    assert lf.ceil_congested_transfer_mins(38) == 52
    assert lf.ceil_congested_transfer_mins(28) == 38

    rules, today = _rules_and_today()
    res = lf.evaluate_layover_flash(
        hub_code='PVG',
        arrival_at=_dt(8, 0),
        next_departure_at=_dt(18, 0),
        live_transfer_mins=38,
        bags_checked_through=True,
        uses_luggage_storage=True,
        terminal='T2',
        origin_region='US',
        onward_region='JP',
        nationality='US',
        rules=rules,
        today=today,
    )
    assert res['can_enter_city'] is True
    assert res['decision'] == 'enter_city_flash'
    assert res['formula_breakdown']['intl_checkin_security_buffer_mins'] == 150
    assert res['formula_breakdown']['buffered_return_transfer_mins'] == 52
    assert res['formula_breakdown']['luggage_pickup_mins'] == 20
    assert res['formula_breakdown']['total_return_deduction_mins'] == 222
    assert res['latest_turnback_at'] == _dt(14, 18).isoformat()
    assert res['turnback_alert_at'] == _dt(13, 48).isoformat()
    assert res['earliest_city_arrival_at'] == _dt(9, 23).isoformat()
    assert res['net_city_window_mins'] == 295
    assert res['recommended_route']['tier_hours'] == 4.5
    assert '边检现场最终裁量' in res['disclaimers']['border_discretion_zh']


def test_p0_1_no_fictitious_digital_pass_sku_and_adr_0018_unbundled():
    rules, today = _rules_and_today()
    res = lf.evaluate_layover_flash(
        hub_code='PEK',
        arrival_at=_dt(6, 30),
        next_departure_at=_dt(20, 30),
        terminal='T3',
        origin_region='LHR',
        onward_region='NRT',
        nationality='GB',
        rules=rules,
        today=today,
    )
    assert res['can_enter_city'] is True
    assert res['unbundled_compliance']['free_l0_tool'] is True
    assert res['unbundled_compliance']['separate_sellers_only'] is True
    assert res['unbundled_compliance']['combined_package_price_prohibited'] is True
    item_ids = [item['item_id'] for item in res['unbundled_items']]
    assert 'layover_pass_digital' not in item_ids
    assert all(item['bundled'] is False for item in res['unbundled_items'])
    assert len({item['seller_name'] for item in res['unbundled_items']}) == len(res['unbundled_items'])

    # eSIM item can be gated off (e.g. App Store Release without live plans)
    no_esim = lf.evaluate_layover_flash(
        hub_code='PEK',
        arrival_at=_dt(6, 30),
        next_departure_at=_dt(20, 30),
        terminal='T3',
        origin_region='GB',
        onward_region='JP',
        nationality='GB',
        rules=rules,
        today=today,
        include_esim_item=False,
    )
    assert 'esim_24h_short' not in [i['item_id'] for i in no_esim['unbundled_items']]


def test_p0_3_fail_closed_over_24h_stay_days_region_aliases_missing_nationality_and_hkg():
    rules, today = _rules_and_today()

    # 1. Over 24h (>1440m) MUST fail closed & stay_days computed honestly (never hardcoded 1!)
    long_trip = lf.evaluate_layover_flash(
        hub_code='PVG',
        arrival_at=_dt(8, 0, day=1),
        next_departure_at=_dt(18, 0, day=16),  # 15 days (> 240h AND > 24h)
        origin_region='US',
        onward_region='JP',
        nationality='US',
        rules=rules,
        today=today,
    )
    assert long_trip['can_enter_city'] is False
    assert 'layover_exceeds_24h_use_standard_trip' in long_trip['block_reasons']
    assert long_trip['transit_eligibility']['stay_days'] == 16
    assert long_trip['transit_eligibility']['outcome'] == 'visa_required'

    # 2. Airport/alias normalization catches NRT -> PVG -> HND as JP -> CN -> JP roundtrip!
    alias_rt = lf.evaluate_layover_flash(
        hub_code='PVG',
        arrival_at=_dt(8, 0),
        next_departure_at=_dt(20, 0),
        origin_region='NRT',
        onward_region='HND',
        nationality='US',
        rules=rules,
        today=today,
    )
    assert alias_rt['can_enter_city'] is False
    assert 'roundtrip_a_cn_a_ineligible_for_transit' in alias_rt['block_reasons']
    assert alias_rt['transit_eligibility']['origin_region'] == 'JP'
    assert alias_rt['transit_eligibility']['onward_region'] == 'JP'

    # 3. HK / MO / TW explicitly recognized as third regions under 240h TWOV (US -> CAN -> HKG works!)
    hk_onward = lf.evaluate_layover_flash(
        hub_code='CAN',
        terminal='T3',
        arrival_at=_dt(8, 0),
        next_departure_at=_dt(20, 0),
        origin_region='LAX',
        onward_region='HKG',
        nationality='US',
        rules=rules,
        today=today,
    )
    assert hk_onward['can_enter_city'] is True
    assert hk_onward['transit_eligibility']['onward_region'] == 'HK'
    assert hk_onward['transit_eligibility']['outcome'] == 'transit'

    # 4. Domestic Mainland CN leg (e.g. origin='PEK' -> PVG -> 'JP') fails closed!
    domestic_leg = lf.evaluate_layover_flash(
        hub_code='PVG',
        arrival_at=_dt(8, 0),
        next_departure_at=_dt(20, 0),
        origin_region='PEK',
        onward_region='JP',
        nationality='US',
        rules=rules,
        today=today,
    )
    assert domestic_leg['can_enter_city'] is False
    assert 'domestic_cn_leg_not_international_transit' in domestic_leg['block_reasons']

    # 5. Missing nationality or non-57/uncovered nationality on Mainland CN hub fails closed!
    missing_nat = lf.evaluate_layover_flash(
        hub_code='PVG',
        arrival_at=_dt(8, 0),
        next_departure_at=_dt(20, 0),
        origin_region='US',
        onward_region='JP',
        rules=rules,
        today=today,
    )
    assert missing_nat['can_enter_city'] is False
    assert 'nationality_not_verified_fail_closed' in missing_nat['block_reasons']

    uncovered_nat = lf.evaluate_layover_flash(
        hub_code='TFU',
        arrival_at=_dt(8, 0),
        next_departure_at=_dt(20, 0),
        origin_region='IN',
        onward_region='JP',
        nationality='IN',
        rules=rules,
        today=today,
    )
    assert uncovered_nat['can_enter_city'] is False
    assert any(r.startswith('visa_check_failed:') for r in uncovered_nat['block_reasons'])

    # 6. HKG hub uses independent HKSAR rules (not Mainland 240h TWOV) & still enforces 209 vs 210m floor
    arr = _dt(8, 0)
    hkg_209 = lf.evaluate_layover_flash(hub_code='HKG', arrival_at=arr, next_departure_at=arr + timedelta(minutes=490))
    assert hkg_209['net_city_window_mins'] == 209
    assert hkg_209['can_enter_city'] is False
    assert hkg_209['transit_eligibility']['jurisdiction'] == 'HK_SAR'

    hkg_210 = lf.evaluate_layover_flash(hub_code='HKG', arrival_at=arr, next_departure_at=arr + timedelta(minutes=491))
    assert hkg_210['net_city_window_mins'] == 210
    assert hkg_210['can_enter_city'] is True
    assert 'Hong Kong SAR' in hkg_210['disclaimers']['border_discretion_en']


def test_p1_1_and_p1_4_short_turnback_infeasible_delay_and_clamping_validation():
    rules, today = _rules_and_today()
    # Very short 2h layover: latest_turnback <= arrival -> turnback_is_feasible False & None timestamps
    short = lf.evaluate_layover_flash(
        hub_code='PVG',
        arrival_at=_dt(10, 0),
        next_departure_at=_dt(12, 0),
        nationality='US',
        rules=rules,
        today=today,
    )
    assert short['can_enter_city'] is False
    assert short['turnback_is_feasible'] is False
    assert short['latest_turnback_at'] is None

    # Arrival delay compresses net window below 210m -> fail closed
    delayed = lf.evaluate_layover_flash(
        hub_code='PVG',
        arrival_at=_dt(8, 0),
        next_departure_at=_dt(18, 0),
        arrival_delay_mins=105,
        nationality='US',
        rules=rules,
        today=today,
    )
    assert delayed['net_city_window_mins'] == 190
    assert delayed['can_enter_city'] is False

    # Unified bounds validation
    with pytest.raises(ValueError, match='arrival_delay_mins'):
        lf.evaluate_layover_flash(hub_code='PVG', arrival_at=_dt(8), next_departure_at=_dt(18), arrival_delay_mins=500)
    with pytest.raises(ValueError, match='live_transfer_mins'):
        lf.evaluate_layover_flash(hub_code='PVG', arrival_at=_dt(8), next_departure_at=_dt(18), live_transfer_mins=200)
    with pytest.raises(ValueError, match='unsupported layover hub'):
        lf.evaluate_layover_flash(hub_code='LAX', arrival_at=_dt(8), next_departure_at=_dt(18))
    with pytest.raises(ValueError, match='timezone-aware'):
        lf.evaluate_layover_flash(hub_code='PVG', arrival_at=datetime(2026, 12, 29, 8, 0), next_departure_at=_dt(18))
