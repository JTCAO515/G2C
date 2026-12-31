"""Regression tests for Wave A [KB-Hygiene-P0]:
  1. 3-tier freshness TTL governance (0 non-volatile false expiries as of 2027-02-06,
     100% preservation of volatile_s1 expiry alerts, fail-closed domainlib validation).
  2. Canonical city slug normalization (`hongkong`, `macau`, `ganzi`, `nationwide`) and
     fail-closed dirty-slug rejection.
  3. Top 30 cities CC0 Wikidata WGS-84 coordinate backfill integrity.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / 'backend'))
sys.path.insert(0, str(REPO_ROOT / 'scripts'))
sys.path.insert(0, str(REPO_ROOT / 'knowledge' / 'domains'))
sys.path.insert(0, str(REPO_ROOT / 'knowledge' / 'places'))

from cj_api import domain_knowledge as dk  # noqa: E402
import domain_kb_freshness_ttl as ttl_gov  # noqa: E402
import domainlib  # noqa: E402
import placelib  # noqa: E402


def test_ttl_governance_zero_non_volatile_expired_on_cny_2027_and_queue_parity():
    report = ttl_gov.audit_corpus(REPO_ROOT / 'knowledge' / 'domains', as_of='2027-02-06')
    assert report['total_entries'] == 4698
    assert report['non_volatile_expired_count'] == 0, (
        f"Unexpected non-volatile expiries on 2027-02-06: {report['non_volatile_expired_sample']}"
    )
    assert report['dirty_slugs'] == {}
    assert report['expired_by_tier'].get('volatile_s1', 0) > 0
    assert report['expired_total'] == report['expired_by_tier']['volatile_s1']

    queue_path = REPO_ROOT / 'knowledge' / 'watch' / 'volatile_s1_refresh_queue_202701.json'
    assert queue_path.is_file()
    queue_doc = json.loads(queue_path.read_text(encoding='utf-8'))
    assert queue_doc['as_of'] == '2027-02-06'
    assert queue_doc['total_due'] == report['expired_total']
    assert len(queue_doc['entries']) == report['expired_total']


def test_domainlib_rejects_dirty_slug_and_volatile_s1_whitewashing():
    packs = domainlib.load_corpus(REPO_ROOT / 'knowledge' / 'domains')
    sample_pack = packs[0]
    sample_entry = copy.deepcopy(sample_pack.doc['entries'][0])

    # 1. Dirty city slug must fail closed
    bad_slug_entry = copy.deepcopy(sample_entry)
    bad_slug_entry['cities'] = ['hong_kong']
    errors: list[str] = []
    domainlib.validate_entry(
        bad_slug_entry,
        domain_dir=sample_pack.domain_dir,
        rel_path=sample_pack.rel_path,
        index=0,
        seen_ids=set(),
        errors=errors,
    )
    assert any('non-canonical city slug' in e for e in errors), errors

    # 2. Extending expires_on on a volatile_s1 entry must fail closed
    bad_volatile = copy.deepcopy(sample_entry)
    bad_volatile['ttl_tier'] = 'volatile_s1'
    bad_volatile['expires_on'] = '2027-06-01'
    bad_volatile['ttl_governance'] = {
        'tier': 'volatile_s1',
        'policy_days': 30,
        'original_expires_on': '2027-01-29',
        'adjusted_on': '2027-01-01',
        'reason': 'invalid extension attempt',
    }
    errors2: list[str] = []
    domainlib.validate_entry(
        bad_volatile,
        domain_dir=sample_pack.domain_dir,
        rel_path=sample_pack.rel_path,
        index=0,
        seen_ids=set(),
        errors=errors2,
    )
    assert any('volatile_s1 entry must not extend expires_on' in e for e in errors2), errors2


def test_hongkong_canonical_slug_unification_and_retrieval_parity():
    # Alias normalization resolves all HK forms to canonical 'hongkong'
    for alias in ('hongkong', 'hong_kong', 'hong kong', 'hk', '香港'):
        assert dk._CITY_ALIASES[alias] == 'hongkong'

    hk_canonical = dk.search_domain_entries(city='hongkong', limit=500, as_of='2027-02-06')
    hk_legacy = dk.search_domain_entries(city='hong_kong', limit=500, as_of='2027-02-06')
    hk_zh = dk.search_domain_entries(city='香港', limit=500, as_of='2027-02-06')
    assert len(hk_canonical) >= 350
    assert [e['id'] for e in hk_canonical] == [e['id'] for e in hk_legacy] == [e['id'] for e in hk_zh]
    # Every returned entry's cities list uses canonical 'hongkong' (never 'hong_kong')
    for e in hk_canonical:
        assert 'hong_kong' not in e['cities']


def test_top30_wikidata_cc0_coordinates_schema_and_bounds():
    import backfill_top30_wikidata_cc0 as bf

    wgs84_count = 0
    total_places = 0
    covered_places = 0
    for city in bf.TOP30_CITIES:
        doc = placelib.load_city(REPO_ROOT / 'knowledge' / 'places' / f'{city}.v1.json')
        for place in doc['places']:
            total_places += 1
            loc = place.get('location')
            if loc is not None:
                covered_places += 1
                if 'wgs84' in loc:
                    assert placelib.has_wgs84_reference_coords(place), f'{place["id"]}: invalid wgs84 record'
                    lat = loc['wgs84']['lat']
                    lng = loc['wgs84']['lng']
                    assert bf.in_city_bounds(city, lat, lng), f'{place["id"]}: ({lat}, {lng}) out of {city} bounds'
                    wgs84_count += 1
    assert total_places >= 1500
    assert wgs84_count > 270
    assert covered_places >= 961
    assert covered_places / total_places >= 0.55

    # Lock full 125-city library CC0 Wikidata WGS-84 total (677 baseline + 55 Wave A net verified additions = 732).
    all_wgs84 = [
        p
        for path in placelib.city_files(REPO_ROOT / 'knowledge' / 'places')
        for p in placelib.load_city(path)['places']
        if placelib.has_wgs84_reference_coords(p)
    ]
    assert len(all_wgs84) == 732


def test_five_volatile_s1_classes_never_auto_extended():
    """P1-2 regression: cross-domain museum closures, winter closures, CNY fairs, GBA permits, and 2027 trade fairs."""
    must_be_volatile = (
        'experiences.family.shanghai-natural-history-museum',
        'cdx_a43.experiences_nightlife_family.archive-child',
        'cdx_a43.experiences_nightlife_family.print-week',
        'trek.sichuan.daocheng-yading',
        'trek.anhui.mount-huangshan',
        'trek.shaanxi.mount-huashan',
        'cdx_h232.transport.bomi-g318-closure',
        'cdx_a18.winter_ski_and_outdoor.wuqia-closure',
        'cdx_r233.services_channels.old-town-fair',
        'gba.policy.non-chinese-hk-macau-pr-permit',
        'gba.border.macau-zhuhai-ports-eligibility',
        'gba.policy.hk-macau-northbound-vehicles-and-customs',
        'cdx_s11.sourcing_and_trade_fairs.semi-foreign-pickup',
        'cdx_s2.sourcing_and_trade_fairs.cps27-passport',
    )
    by_id = {}
    for p in sorted((REPO_ROOT / 'knowledge' / 'domains').glob('*/*.v1.json')):
        doc = json.loads(p.read_text(encoding='utf-8'))
        for e in doc['entries']:
            if e['id'] in must_be_volatile:
                by_id[e['id']] = e
    assert set(by_id.keys()) == set(must_be_volatile)
    for eid in must_be_volatile:
        e = by_id[eid]
        assert e.get('ttl_tier') == 'volatile_s1', f'{eid} must be volatile_s1, got {e.get("ttl_tier")}'
        assert 'ttl_governance' not in e, f'{eid} must not carry ttl_governance extension'


def test_p1_mismatched_coords_cleared_and_p31_branch_guards_active():
    """P1-1 regression: 6 P1 + 3 P2 mismatched POIs have location=None and script guards stay enforced."""
    import backfill_top30_wikidata_cc0 as bf

    for bad_cls in ('wd:Q4022', 'wd:Q23397', 'wd:Q79007'):
        assert bad_cls in bf.EXCLUDED_WIKIDATA_P31_CLASSES
    assert 'Q6112171' in bf.EXCLUDED_WIKIDATA_QIDS

    # Branch/campus qualifiers must not strip parentheticals or host suffixes
    direct, host = bf.place_name_norms(
        'jinan',
        {'name_zh': '山东省立医院国际医疗部（三甲涉外就医导航）', 'name_en': 'Shandong Provincial Hospital International Medical Dept'},
    )
    assert '山东省立医院' not in direct and '山东省立医院' not in host

    cleared_by_city = {
        'tianjin': ('pl_tj_haihe_night_cruise',),
        'suzhou': ('pl_su_suzhou_taihu_info',),
        'shanghai': ('pl_sh_shanghai_w11f_nanxiang_old_town',),
        'jinan': ('pl_jn_jinan_shandong_provincial_hospital_intl',),
        'fuzhou': ('pl_fz_fuzhou_provincial_hospital',),
        'beijing': ('pl_bj_beijing_w33s_hongen_post',),
        'nanjing': ('pl_nj_nanjing_w41h_xuanwu_archive', 'pl_nj_nanjing_w41h_xuanwu_jiefang'),
        'guilin': ('pl_gl_yulong_river_rafting',),
    }
    for city, ids in cleared_by_city.items():
        doc = placelib.load_city(REPO_ROOT / 'knowledge' / 'places' / f'{city}.v1.json')
        places_by_id = {p['id']: p for p in doc['places']}
        for pid in ids:
            assert places_by_id[pid]['location'] is None, f'{pid} must stay location=None'
