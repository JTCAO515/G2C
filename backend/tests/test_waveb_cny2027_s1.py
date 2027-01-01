"""CI regression gate for Wave B [KB-CNY2027-S1] (#2971): 2027 CNY Golden Week packs & live S1 refresh."""
from __future__ import annotations

import json
from pathlib import Path

from cj_api import domain_knowledge as dk

REPO_ROOT = Path(__file__).resolve().parents[2]
DOMAINS_ROOT = REPO_ROOT / 'knowledge' / 'domains'

TOP15_PLUS_CITIES = {
    'beijing', 'shanghai', 'guangzhou', 'shenzhen', 'chengdu', 'chongqing',
    'xian', 'hangzhou', 'suzhou', 'nanjing', 'xiamen', 'hongkong', 'macau',
    'harbin', 'guilin', 'lijiang',
}


def test_cny2027_packs_cover_top15_cities_and_are_active_on_launch_week():
    nat = json.loads((DOMAINS_ROOT / 'events-cruise-gba' / 'cny-2027-golden-week-national-ops.v1.json').read_text(encoding='utf-8'))
    cities_pack = json.loads((DOMAINS_ROOT / 'events-cruise-gba' / 'cny-2027-top15-cities-guide.v1.json').read_text(encoding='utf-8'))
    all_cny = nat['entries'] + cities_pack['entries']
    assert len(all_cny) == 22

    covered_cities: set[str] = set()
    for entry in all_cny:
        assert entry['evidence_type'] == 'official_fact'
        assert entry['source_tier'] == 'S1'
        assert entry['checked_on'] == '2027-01-01'
        assert entry['expires_on'] >= '2027-03-15'
        assert not ({'hong_kong', 'macao', 'national'} & set(entry['cities'])), f'non-canonical slug in {entry["id"]}'
        covered_cities.update(entry['cities'])

        # Active across the entire 2027 CNY Golden Week (Eve Feb 5 through Day 7 Feb 12)
        for day in ('2027-02-05', '2027-02-06', '2027-02-12'):
            rec = dk.get_entry_by_id(entry['id'], as_of=day)
            assert rec is not None and rec['is_expired'] is False, (entry['id'], day)

    assert TOP15_PLUS_CITIES <= covered_cities

    # Verify bilingual BM25F retrieval hits CNY 2027 entries on launch day
    res_en = dk.search_domain_entries(query='2027 Chinese New Year Yu Garden Lantern Festival', city='shanghai', as_of='2027-02-06', limit=5)
    assert any(r['id'] == 'cny2027.city.shanghai-yugarden-lanterns-and-museums' for r in res_en)

    res_zh = dk.search_domain_entries(query='2027 春节 12306 候补 预售', as_of='2027-02-06', limit=5)
    assert any(r['id'] == 'cny2027.national.chunyun-12306-presale-waitlist' for r in res_zh)

    res_hk = dk.search_domain_entries(query='2027 Chinese New Year fireworks parade', city='hongkong', as_of='2027-02-06', limit=5)
    assert any(r['id'] == 'cny2027.city.hongkong-parade-fireworks-and-border' for r in res_hk)

    # P1-2: Macau schedule status must honestly reflect tender-confirmed / exact-times-pending-late-Jan
    macau = next(e for e in cities_pack['entries'] if e['id'] == 'cny2027.city.macau-float-parade-fireworks-and-cotai')
    assert macau['structured_facts']['schedule_status'] == 'mgto_2027_tender_confirmed_exact_times_verify_late_jan'


def test_volatile_s1_live_refresh_active_across_cny_launch_and_adr0018_intact():
    s1_files = [
        DOMAINS_ROOT / 'policies-and-safety' / 'visa-free-and-transit-240h.v1.json',
        DOMAINS_ROOT / 'transit-hubs-and-ports-240h' / 'visa-free-240h-and-entry-matrix-2026.v1.json',
        DOMAINS_ROOT / 'policies-and-safety' / 'customs-tax-refund-and-caac.v1.json',
        DOMAINS_ROOT / 'services-and-channels' / 'payments-alipay-wechat-cards.v1.json',
        DOMAINS_ROOT / 'payments-tax-refund-and-shopping' / 'departure-tax-refund-instant-buy.v1.json',
        DOMAINS_ROOT / 'attractions-booking-master' / 'booking-rules-s1-reconciled.v1.json',
    ]
    refreshed = 0
    for path in s1_files:
        doc = json.loads(path.read_text(encoding='utf-8'))
        for entry in doc['entries']:
            if entry['evidence_type'] == 'official_fact':
                # RT-25: monthly S1 entries must never be auto-extended past their authentic review date;
                # Wave B refreshed monthly payment entries remain active across the entire 2027 CNY Golden Week
                # (2027-02-05..2027-02-12) and honestly expire for monthly recheck on 2027-02-27.
                min_exp = '2027-02-27' if (
                    path.name == 'payments-alipay-wechat-cards.v1.json' and entry.get('update_cadence') == 'monthly'
                ) else '2027-03-15'
                assert entry['expires_on'] >= min_exp, f'{entry["id"]} expires too early: {entry["expires_on"]}'
                if entry['checked_on'] == '2027-01-01':
                    refreshed += 1
    assert refreshed == 103

    # Verify ADR-0018 42/42 official_only / partner_links=false on booking-rules.v1.json (Wave C-3: 49->90)
    br = json.loads((REPO_ROOT / 'knowledge' / 'attractions' / 'booking-rules.v1.json').read_text(encoding='utf-8'))
    assert len(br['rules']) == 90
    assert sum(1 for r in br['rules'] if r.get('official_only') is True) == 42
    assert sum(1 for r in br['rules'] if r.get('partner_links') is False) == 42
