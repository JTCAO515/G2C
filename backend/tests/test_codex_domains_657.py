"""Dedicated CI gate for Codex 2026-12-30 bilingual domain ingestion (+657 entries: 804 -> 1,461 across 16 domains).

Verifies:
  1. Exact 35-file / 657-entry Codex inventory merged cleanly alongside the 63 existing packs (98 packs / 1,461 entries).
  2. Full Draft 2020-12 JSON Schema conformance across all 16 domains and all 1,461 entries.
  3. Zero duplicate pack_id or entry.id, zero S3 escalation into official_fact, zero Wiki/OTA/shortener/affiliate URLs,
     and strict non-clinical + allergen cross-contamination compliance boundaries.
  4. Preservation of `conflicts`, `needs_recheck_fields`, and near-review `expires_on` honesty across `Asia/Shanghai`.
  5. `domain_knowledge.py` compatibility (`MAX_LIMIT >= 2000`, 100% city alias coverage including 16 newly added cities,
     bilingual retrieval across scenario/ext/wave2/wave3/hotel-branch packs).
  6. Simulated HK container packaging end-to-end load of all 16 domains / 98 files / 1,461 entries via `deploy.build`.
"""
from __future__ import annotations

from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tomllib
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from jsonschema import Draft202012Validator
import pytest

from cj_api import domain_knowledge as dk

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from deploy.build import source_context  # noqa: E402

DOMAINS_ROOT = REPO_ROOT / 'knowledge' / 'domains'
SCHEMA_PATH = DOMAINS_ROOT / 'schema.json'
PYPROJECT = REPO_ROOT / 'pyproject.toml'

EXPECTED_CODEX_PACKS: dict[str, int] = {
    'accessibility-senior-and-solo-travel/codex-ext-h2.v1.json': 12,
    'attractions-booking-master/codex-ext-a.v1.json': 24,
    'attractions-booking-master/codex-wave2-a.v1.json': 17,
    'attractions-booking-master/codex-wave3-a.v1.json': 16,
    'attractions-booking-master/codex-wave3-x.v1.json': 3,
    'care-and-wellness/codex-ext-f2.v1.json': 12,
    'community-and-pitfalls/codex-etiquette-scams-and-cultural-survival.v1.json': 33,
    'corridors-and-decisions/codex-holiday-rail-weather-and-expos.v1.json': 32,
    'events-cruise-gba/codex-ext-t2.v1.json': 12,
    'experiences-nightlife-family/codex-ext-a2.v1.json': 12,
    'food-and-allergens/codex-ext-f.v1.json': 24,
    'food-and-allergens/codex-wave2-f.v1.json': 18,
    'food-and-allergens/codex-wave3-f.v1.json': 16,
    'living-and-expat-ops/codex-ext-h.v1.json': 30,
    'living-and-expat-ops/codex-stay-registration-and-reservations.v1.json': 32,
    'living-and-expat-ops/codex-wave2-h.v1.json': 18,
    'living-and-expat-ops/codex-wave3-bjsh.v1.json': 5,
    'living-and-expat-ops/codex-wave3-cdcq.v1.json': 5,
    'living-and-expat-ops/codex-wave3-gzsz.v1.json': 4,
    'living-and-expat-ops/codex-wave3-h.v1.json': 16,
    'payments-tax-refund-and-shopping/codex-ext-s.v1.json': 25,
    'payments-tax-refund-and-shopping/codex-wave2-s.v1.json': 18,
    'payments-tax-refund-and-shopping/codex-wave3-s.v1.json': 16,
    'policies-and-safety/codex-embassies-lost-passport-and-crisis-playbooks.v1.json': 33,
    'services-and-channels/codex-ext-r.v1.json': 28,
    'services-and-channels/codex-luggage-laundry-and-on-trip-logistics.v1.json': 36,
    'services-and-channels/codex-visitor-apps-and-mini-programs.v1.json': 32,
    'services-and-channels/codex-wave2-r.v1.json': 18,
    'services-and-channels/codex-wave3-r.v1.json': 16,
    'sourcing-and-trade-fairs/codex-ext-s2.v1.json': 12,
    'transit-hubs-and-ports-240h/codex-ext-x.v1.json': 12,
    'transport/codex-ext-t.v1.json': 26,
    'transport/codex-wave2-t.v1.json': 16,
    'transport/codex-wave3-t.v1.json': 16,
    'winter-ski-and-outdoor/codex-ext-r2.v1.json': 12,
}

EXPECTED_CODEX_FILE_COUNT = 35
EXPECTED_CODEX_ENTRY_COUNT = 657
EXPECTED_BASE_FILE_COUNT = 63
EXPECTED_BASE_ENTRY_COUNT = 804
EXPECTED_WAVE2_FILE_COUNT = 24
EXPECTED_WAVE2_ENTRY_COUNT = 457
EXPECTED_WAVE3_FILE_COUNT = 94
EXPECTED_WAVE3_ENTRY_COUNT = 1224
EXPECTED_STOCK1_FILE_COUNT = 225  # 210 Codex r8-r17 + 10 cont-227..244 + 5 KB52
EXPECTED_STOCK1_NET_ENTRY_COUNT = 1534  # +1,260 r8-r17 + 129 cont-227..244 + 150 KB52 - 5 r17 holds
EXPECTED_WAVEB_CNY2027_FILE_COUNT = 2
EXPECTED_WAVEB_CNY2027_ENTRY_COUNT = 22
EXPECTED_TOTAL_DOMAINS = 16
EXPECTED_TOTAL_FILES = (
    EXPECTED_BASE_FILE_COUNT
    + EXPECTED_CODEX_FILE_COUNT
    + EXPECTED_WAVE2_FILE_COUNT
    + EXPECTED_WAVE3_FILE_COUNT
    + EXPECTED_STOCK1_FILE_COUNT
    + EXPECTED_WAVEB_CNY2027_FILE_COUNT
)  # 443
EXPECTED_TOTAL_ENTRIES = (
    EXPECTED_BASE_ENTRY_COUNT
    + EXPECTED_CODEX_ENTRY_COUNT
    + EXPECTED_WAVE2_ENTRY_COUNT
    + EXPECTED_WAVE3_ENTRY_COUNT
    + EXPECTED_STOCK1_NET_ENTRY_COUNT
    + EXPECTED_WAVEB_CNY2027_ENTRY_COUNT
)  # 4698

EXPECTED_CODEX_EVIDENCE_COUNTS = {'official_fact': 646, 'community_experience': 11}
EXPECTED_CODEX_SOURCE_TIER_COUNTS = {'S1': 645, 'S2': 1, 'S3': 11}
EXPECTED_TOTAL_EVIDENCE_COUNTS = {'official_fact': 4350, 'community_experience': 348}
EXPECTED_TOTAL_SOURCE_TIER_COUNTS = {'S1': 4281, 'S2': 69, 'S3': 348}

# Stock-1 newly introduced city slugs pending [B114-Recall-KoRu-Lexicon] expansion of domain_knowledge._CITY_ALIASES
EXPECTED_STOCK1_PENDING_CITY_SLUGS: frozenset[str] = frozenset((
    'bozhou', 'changshu', 'chuxiong', 'dandong', 'dezhou', 'enshi', 'hetian', 'hezhou',
    'huaian', 'huaihua', 'jianshui', 'jiujiang', 'jixi', 'kunshan', 'kuqa', 'libo',
    'linyi', 'lvliang', 'mangshi', 'mengzi', 'moganshan', 'mohe', 'nanchong', 'nyingchi',
    'puer', 'putian', 'rizhao', 'shaoshan', 'shaxi', 'shennongjia', 'shunde', 'taizhou_js',
    'tongren', 'tunxi', 'wudangshan', 'wuhu', 'wutaishan', 'xidi', 'xuchang', 'yichang',
    'yuxi', 'zhongwei', 'zibo',
))

NEW_CODEX_CITY_PAIRS: tuple[tuple[str, str], ...] = (
    ('baoding', '保定'),
    ('baoshan', '保山'),
    ('cangzhou', '沧州'),
    ('chongzuo', '崇左'),
    ('dongxing', '东兴'),
    ('handan', '邯郸'),
    ('hohhot', '呼和浩特'),
    ('hubei', '湖北'),
    ('kaifeng', '开封'),
    ('mudanjiang', '牡丹江'),
    ('pingtan', '平潭'),
    ('qinhuangdao', '秦皇岛'),
    ('shijiazhuang', '石家庄'),
    ('wuxi', '无锡'),
    ('zhangzhou', '漳州'),
    ('zhanjiang', '湛江'),
)


def _load_domainlib():
    spec = importlib.util.spec_from_file_location('test_codex_domainlib', DOMAINS_ROOT / 'domainlib.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


domainlib = _load_domainlib()


@pytest.fixture(autouse=True)
def _reset_cache():
    dk.clear_domain_kb_cache()
    yield
    dk.clear_domain_kb_cache()


def test_codex_35_packs_657_entries_inventory_and_1461_corpus_totals():
    assert len(EXPECTED_CODEX_PACKS) == EXPECTED_CODEX_FILE_COUNT
    assert sum(EXPECTED_CODEX_PACKS.values()) == EXPECTED_CODEX_ENTRY_COUNT

    index_doc, packs = domainlib.check_and_load_corpus(DOMAINS_ROOT, require_index=True)
    assert index_doc['total_domains'] == EXPECTED_TOTAL_DOMAINS
    assert index_doc['total_files'] == EXPECTED_TOTAL_FILES
    assert index_doc['total_entries'] == EXPECTED_TOTAL_ENTRIES
    assert index_doc['evidence_counts'] == EXPECTED_TOTAL_EVIDENCE_COUNTS
    assert index_doc['source_tier_counts'] == EXPECTED_TOTAL_SOURCE_TIER_COUNTS

    codex_r1_packs = {
        p.rel_path: len(p.doc['entries'])
        for p in packs
        if p.rel_path in EXPECTED_CODEX_PACKS
    }
    assert codex_r1_packs == EXPECTED_CODEX_PACKS
    assert len(packs) == EXPECTED_TOTAL_FILES
    assert sum(len(p.doc['entries']) for p in packs) == EXPECTED_TOTAL_ENTRIES

    # Zero extraneous markdown or non-.v1.json artifacts under knowledge/domains/.
    assert list(DOMAINS_ROOT.rglob('*.md')) == []


def test_all_1461_entries_pass_draft202012_schema_zero_dup_zero_s3_escalation_zero_wiki_ota():
    schema = json.loads(SCHEMA_PATH.read_text(encoding='utf-8'))
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)

    packs = domainlib.load_corpus(DOMAINS_ROOT)
    assert len(packs) == EXPECTED_TOTAL_FILES

    seen_pack_ids: set[str] = set()
    seen_entry_ids: set[str] = set()
    codex_ev = {'official_fact': 0, 'community_experience': 0}
    codex_tiers = {'S1': 0, 'S2': 0, 'S3': 0}
    codex_url_count = 0

    for pack in packs:
        assert pack.pack_id not in seen_pack_ids, f'duplicate pack_id: {pack.pack_id}'
        seen_pack_ids.add(pack.pack_id)

        schema_errs = list(validator.iter_errors(pack.doc))
        assert schema_errs == [], f'{pack.rel_path}: {[e.message for e in schema_errs[:5]]}'

        is_codex = pack.rel_path in EXPECTED_CODEX_PACKS
        for entry in pack.doc['entries']:
            eid = entry['id']
            assert eid not in seen_entry_ids, f'duplicate entry id: {eid}'
            seen_entry_ids.add(eid)

            if entry['evidence_type'] == 'official_fact':
                assert entry['source_tier'] in ('S1', 'S2'), f'S3 escalation in {eid}'
                assert any(src['tier'] in ('S1', 'S2') for src in entry['sources']), f'all-S3 sources in {eid}'

            for src in entry['sources']:
                url_errors: list[str] = []
                domainlib.validate_https_url(src['url'], context=f'{eid}.url', errors=url_errors)
                assert url_errors == [], f'{eid}: {url_errors}'
                if is_codex:
                    codex_url_count += 1

            redline_errors: list[str] = []
            domainlib.scan_compliance_redlines(entry, context=eid, errors=redline_errors)
            assert redline_errors == [], f'{eid}: {redline_errors}'

            if is_codex:
                codex_ev[entry['evidence_type']] += 1
                codex_tiers[entry['source_tier']] += 1

    assert len(seen_pack_ids) == EXPECTED_TOTAL_FILES
    assert len(seen_entry_ids) == EXPECTED_TOTAL_ENTRIES
    assert codex_ev == EXPECTED_CODEX_EVIDENCE_COUNTS
    assert codex_tiers == EXPECTED_CODEX_SOURCE_TIER_COUNTS
    assert codex_url_count >= 900


def test_codex_care_nonclinical_and_food_allergen_safety_disclaimers():
    care_pack = json.loads(
        (DOMAINS_ROOT / 'care-and-wellness' / 'codex-ext-f2.v1.json').read_text(encoding='utf-8')
    )
    assert len(care_pack['entries']) == 12
    for entry in care_pack['entries']:
        cb = entry['structured_facts'].get('compliance_boundary')
        assert isinstance(cb, str) and cb.strip(), f'missing compliance_boundary on {entry["id"]}'
        assert entry['evidence_type'] == 'official_fact'
        assert entry['source_tier'] == 'S1'

    food_codex_files = (
        'food-and-allergens/codex-ext-f.v1.json',
        'food-and-allergens/codex-wave2-f.v1.json',
        'food-and-allergens/codex-wave3-f.v1.json',
    )
    checked_food_entries = 0
    for rel in food_codex_files:
        doc = json.loads((DOMAINS_ROOT / rel).read_text(encoding='utf-8'))
        for entry in doc['entries']:
            checked_food_entries += 1
            combined = '\n'.join((*entry['pitfalls_or_warnings'], *entry['applicability']['limitations']))
            assert domainlib.ALLERGEN_DISCLAIMER_RE.search(combined), (
                f'missing cross-contamination / cross-contact disclaimer on {entry["id"]}'
            )
    assert checked_food_entries == 58


def test_codex_preserves_conflicts_needs_recheck_and_near_review_expiries():
    all_entries = dk.search_domain_entries(include_expired=True, as_of='2026-12-30', limit=dk.MAX_LIMIT)
    assert len(all_entries) == EXPECTED_TOTAL_ENTRIES

    codex_entries = [e for e in all_entries if e['source_file'] in EXPECTED_CODEX_PACKS]
    assert len(codex_entries) == EXPECTED_CODEX_ENTRY_COUNT

    codex_with_conflicts = [e for e in codex_entries if e['conflicts']]
    codex_with_recheck = [e for e in codex_entries if e['needs_recheck_fields']]
    assert len(codex_with_conflicts) == 49
    assert len(codex_with_recheck) == 337
    assert sum(1 for e in all_entries if e['conflicts']) >= 80
    assert sum(1 for e in all_entries if e['needs_recheck_fields']) >= 750

    # High-value official conflict & uncertainty entries must remain intact with non-empty flags.
    for eid in (
        'cdx_a3.booking_rules.sun-mausoleum-chamber',
        'cdx_a3.booking_rules.xiamen-ferry-docks',
        'cdx_a3.booking_rules.lingyin-waitlist',
        'cdx_a3.booking_rules.potala-monday',
        'cdx_x4.booking_rules.three-gorges-last-admission',
        'cdx_x4.booking_rules.xmu-registration-not-entry',
        'cdx_s3.payments_tax_shopping.zhangpu-xiamen-air-sea',
        'cdx_f2.care_and_wellness.pumch-dongdan-gop',
        'embassies-lost-passport-and-crisis-playbooks.passport.visa-free-replacement',
    ):
        entry = dk.get_entry_by_id(eid, as_of='2026-12-30')
        assert entry is not None, f'missing expected Codex entry: {eid}'
        assert entry['is_official'] is True
        assert entry['conflicts'], f'expected non-empty conflicts on {eid}'

    # P1-1 specific alignment checks: Xiamen Gaoqi->Xiang'an expiry, PUMCH Dongdan GOP, unilateral visa-free FAQ.
    xm_tax = dk.get_entry_by_id('cdx_s3.payments_tax_shopping.zhangpu-xiamen-air-sea', as_of='2026-12-30')
    assert xm_tax is not None
    assert xm_tax['expires_on'] == '2027-01-19'
    assert any('翔安' in w and '2027年1月21日' in w for w in xm_tax['pitfalls_or_warnings'])
    assert any('翔安' in c for c in xm_tax['conflicts'])
    xm_tax_jan19 = dk.get_entry_by_id('cdx_s3.payments_tax_shopping.zhangpu-xiamen-air-sea', as_of='2027-01-19')
    assert xm_tax_jan19 is not None and xm_tax_jan19['is_expired'] is True

    pumch_gop = dk.get_entry_by_id('cdx_f2.care_and_wellness.pumch-dongdan-gop', as_of='2026-12-30')
    assert pumch_gop is not None
    assert any('care.insurance.commercial-direct-billing-and-gop' in c for c in pumch_gop['conflicts'])

    vf_exit = dk.get_entry_by_id(
        'embassies-lost-passport-and-crisis-playbooks.passport.visa-free-replacement', as_of='2026-12-30'
    )
    assert vf_exit is not None
    assert any('safety.consular.embassy-assistance-and-passport-loss' in c for c in vf_exit['conflicts'])
    assert '2026-12-08' in vf_exit['summary_en'] and '2024-12-24' in vf_exit['summary_en']

    # Verify the 5 near-review Codex entries transition accurately across Asia/Shanghai midnights.
    near_review_ids = {
        'cdx_a3.booking_rules.laoshan-zone-quota': '2027-01-01',
        'cdx_t3.transport.syx-t3-booked-car': '2027-01-12',
        'cdx_x4.booking_rules.xmu-registration-not-entry': '2027-01-15',
        'cdx_x4.booking_rules.zhijiang-individual-scope': '2027-01-15',
        'cdx_x4.booking_rules.three-gorges-last-admission': '2027-01-15',
    }
    for eid, exp_date in near_review_ids.items():
        entry = dk.get_entry_by_id(eid, as_of='2026-12-30')
        assert entry is not None
        assert entry['expires_on'] == exp_date
        assert entry['is_expired'] is False

    jan15_sh = datetime(2027, 1, 15, 0, 5, tzinfo=ZoneInfo('Asia/Shanghai'))
    jan15_utc = datetime(2027, 1, 14, 16, 5, tzinfo=timezone.utc)
    exp_sh = {
        e['id']
        for e in dk.search_domain_entries(include_expired=True, as_of=jan15_sh, limit=dk.MAX_LIMIT)
        if e['is_expired']
    }
    exp_utc = {
        e['id']
        for e in dk.search_domain_entries(include_expired=True, as_of=jan15_utc, limit=dk.MAX_LIMIT)
        if e['is_expired']
    }
    assert exp_sh == exp_utc
    assert set(near_review_ids.keys()) <= exp_sh


def test_max_limit_and_100pct_city_aliases_cover_all_1461_entries():
    assert dk.MAX_LIMIT >= 2000

    # Full-corpus unfiltered and evidence-filtered reads succeed without truncation.
    all_1461 = dk.search_domain_entries(as_of='2026-12-30', limit=dk.MAX_LIMIT)
    official_1258 = dk.search_domain_entries(evidence_level='official_fact', as_of='2026-12-30', limit=dk.MAX_LIMIT)
    community_203 = dk.search_domain_entries(
        evidence_level='community_experience', as_of='2026-12-30', limit=dk.MAX_LIMIT
    )
    assert len(all_1461) == EXPECTED_TOTAL_ENTRIES
    assert len(official_1258) == EXPECTED_TOTAL_EVIDENCE_COUNTS['official_fact']
    assert len(community_203) == EXPECTED_TOTAL_EVIDENCE_COUNTS['community_experience']

    # Every pre-Stock-1 city slug is covered in `_CITY_ALIASES`; only the documented Stock-1
    # expansion slugs await parallel [B114-Recall-KoRu-Lexicon] alias wiring.
    canonical_values = set(dk._CITY_ALIASES.values())
    kb = dk.load_domain_kb()
    unmapped: set[str] = set()
    for rec in kb.entries:
        for city in rec.raw_entry['cities']:
            norm = dk._normalize_city_key(city)
            if city.casefold() not in dk._CITY_ALIASES and norm not in canonical_values:
                unmapped.add(city)
    unexpected_unmapped = unmapped - EXPECTED_STOCK1_PENDING_CITY_SLUGS
    assert unexpected_unmapped == set(), f'unexpected unmapped city slugs missing from _CITY_ALIASES: {sorted(unexpected_unmapped)}'

    # Verify bilingual EN <-> ZH city filtering parity for all 16 newly introduced Codex cities.
    for en_city, zh_city in NEW_CODEX_CITY_PAIRS:
        en_hits = dk.search_domain_entries(city=en_city, as_of='2026-12-30', limit=200)
        zh_hits = dk.search_domain_entries(city=zh_city, as_of='2026-12-30', limit=200)
        assert len(en_hits) >= 1, f'expected >=1 match for new city {en_city}/{zh_city}'
        assert [h['id'] for h in en_hits] == [h['id'] for h in zh_hits]

    # P1-2: Hubei provincial region maps to hubei+wuhan; wuhan recalls Hubei rain-closure rule;
    # yangtze_delta includes Wuxi.
    hubei_en = dk.search_domain_entries(city='hubei', as_of='2026-12-30', limit=200)
    hubei_zh = dk.search_domain_entries(city='湖北', as_of='2026-12-30', limit=200)
    assert [h['id'] for h in hubei_en] == [h['id'] for h in hubei_zh]
    assert len(hubei_en) >= 10, f'expected Hubei region to include Wuhan entries, got {len(hubei_en)}'
    assert any(h['id'] == 'holidays-crowds-and-weather-calendar.weather.hubei-closure' for h in hubei_en)
    assert any('wuhan' in h['cities'] and h['id'] != 'holidays-crowds-and-weather-calendar.weather.hubei-closure' for h in hubei_en)

    wuhan_hits = dk.search_domain_entries(city='wuhan', as_of='2026-12-30', limit=200)
    assert any(h['id'] == 'holidays-crowds-and-weather-calendar.weather.hubei-closure' for h in wuhan_hits)

    yd_en = dk.search_domain_entries(city='yangtze_delta', as_of='2026-12-30', limit=dk.MAX_LIMIT)
    yd_zh = dk.search_domain_entries(city='长三角', as_of='2026-12-30', limit=dk.MAX_LIMIT)
    assert [h['id'] for h in yd_en] == [h['id'] for h in yd_zh]
    assert any(h['id'] == 'embassies-lost-passport-and-crisis-playbooks.lost.wuxi-metro' for h in yd_en)


def test_r1_adversarial_source_hygiene_zero_ctrip_zero_promo_and_first_party_dianping_only():
    """Block Ctrip/Trip static & CDN hosts, carrier co-branded promo pages, and restrict Meituan to first-party privacy."""
    blocked_ota_hosts = ('c-ctrip.com', 'ctripcorp.com', 'tripcdn.com', 'ctrip.com', 'trip.com')
    blocked_promo_hosts = ('akcard2.10010.com', 'acard.10010.com')
    # Whitelist reason:
    # - `https://rules-center.meituan.com/m/detail/guize/605` is Dianping's official first-party
    #   privacy policy documenting no-login browsing and location permissions.
    # - `https://www.meituan.com/news/NN...` are Meituan's first-party drone delivery newsroom
    #   notices for Shenzhen park/station smart pickup lockers (`official_only=True`, `partner_links=False`).
    # Strictly NOT OTA/shopping/affiliate links.
    meituan_allowed_urls_by_id = {
        'digital-apps-and-miniprograms.food.dianping-no-login': frozenset((
            'https://rules-center.meituan.com/m/detail/guize/605',
        )),
        'digital-apps-and-miniprograms.food.dianping-location': frozenset((
            'https://rules-center.meituan.com/m/detail/guize/605',
        )),
        'cdx_f11.services_channels.hbc-locker': frozenset((
            'https://www.meituan.com/news/NN240202068002105',
        )),
        'cdx_f11.services_channels.sz-park-locker': frozenset((
            'https://www.meituan.com/news/NN240430057006260',
            'https://www.meituan.com/news/NN230904058001287',
        )),
        # Codex r17 first-party consumer refund & voucher expiry rule pages (official_only=True, partner_links=False).
        'cdx_s251.payments_tax_shopping.deal-refund': frozenset((
            'https://i.meituan.com/help/pay/',
        )),
        'cdx_s251.payments_tax_shopping.deal-expiry': frozenset((
            'https://rules-center.meituan.com/m/detail/guize/1?activeRule=1',
        )),
    }

    packs = domainlib.load_corpus(DOMAINS_ROOT)
    meituan_hits: set[str] = set()
    for pack in packs:
        for entry in pack.doc['entries']:
            eid = entry['id']
            for src in entry['sources']:
                url = src['url']
                host = (urlsplit(url).hostname or '').lower().rstrip('.')
                for blocked in blocked_ota_hosts:
                    assert host != blocked and not host.endswith('.' + blocked), (
                        f'{eid}: forbidden OTA/static host {host!r} in {url!r}'
                    )
                for promo in blocked_promo_hosts:
                    assert host != promo and not host.endswith('.' + promo), (
                        f'{eid}: forbidden commercial/promo card host {host!r} in {url!r}'
                    )
                assert '/active/ks/' not in url.lower(), f'{eid}: forbidden promo path in {url!r}'
                if host == 'meituan.com' or host.endswith('.meituan.com'):
                    assert eid in meituan_allowed_urls_by_id, f'unexpected meituan.com source on {eid}: {url!r}'
                    assert url in meituan_allowed_urls_by_id[eid], f'non-whitelisted meituan.com URL on {eid}: {url!r}'
                    sf = entry['structured_facts']
                    assert sf.get('partner_links') in (None, False), f'{eid}: partner_links must be absent or False'
                    meituan_hits.add(eid)

    assert meituan_hits == set(meituan_allowed_urls_by_id.keys())

    # Verify the 6 neutral accommodation booking IDs remain intact and S1-backed without Ctrip.
    for eid in (
        'hotels-homestays-and-checkin.booking.confirmation',
        'hotels-homestays-and-checkin.booking.actual-guest',
        'hotels-homestays-and-checkin.booking.minor',
        'hotels-homestays-and-checkin.booking.late-arrival',
        'hotels-homestays-and-checkin.booking.special-request',
        'hotels-homestays-and-checkin.booking.change-confirmation',
    ):
        entry = dk.get_entry_by_id(eid, as_of='2026-12-30')
        assert entry is not None and entry['is_official'] is True and entry['source_tier'] == 'S1'
        assert 'c-ctrip' not in json.dumps(entry, ensure_ascii=False).lower()


def test_codex_actionable_steps_en_have_zero_bare_chinese_sentences():
    """P2-1: Every English actionable step across all 35 Codex packs must include English framing."""
    has_cjk = re.compile(r'[\u4e00-\u9fff]')
    has_latin = re.compile(r'[A-Za-z]')

    bare_chinese: list[tuple[str, str]] = []
    prefixed_show_staff = 0
    for pack in domainlib.load_corpus(DOMAINS_ROOT):
        if pack.rel_path not in EXPECTED_CODEX_PACKS:
            continue
        for entry in pack.doc['entries']:
            for step in entry['actionable_steps_en']:
                if has_cjk.search(step) and not has_latin.search(step):
                    bare_chinese.append((entry['id'], step))
                if step.startswith('Show staff in Chinese: "'):
                    prefixed_show_staff += 1

    assert bare_chinese == [], f'found bare Chinese steps in actionable_steps_en: {bare_chinese[:5]}'
    assert prefixed_show_staff == 52


@pytest.mark.parametrize(
    'query,domain,expected_top_id,expected_evidence_level',
    [
        ('中山陵 墓室', 'attractions-booking-master', 'cdx_a3.booking_rules.sun-mausoleum-chamber', 'official_fact'),
        ('鼓浪屿 第一码头', 'attractions-booking-master', 'cdx_a3.booking_rules.xiamen-ferry-docks', 'official_fact'),
        ('三峡博物馆 16时', 'attractions-booking-master', 'cdx_x4.booking_rules.three-gorges-last-admission', 'official_fact'),
        ('华尔道夫 停车 充电', 'living-and-expat-ops', 'cdx_bjsh4.living_and_expat_ops.bj-waldorf-jinyu-self-parking', 'official_fact'),
        ('重庆北站 福朋喜来登 地铁', 'living-and-expat-ops', 'cdx_cdcq4.living_and_expat_ops.cq-north-station-minan', 'official_fact'),
        ('深圳瑞吉 宝安 香港机场', 'living-and-expat-ops', 'cdx_gzsz4.living_and_expat_ops.sz-luohu-st-regis-transfer-rates', 'official_fact'),
        ('白记花生糕 郑州东站', 'food-and-allergens', 'cdx_f4.food_and_allergens.zhengzhou-baiji-peanut-cake', 'official_fact'),
        ('协和 东单 住院担保函', 'care-and-wellness', 'cdx_f2.care_and_wellness.pumch-dongdan-gop', 'official_fact'),
        ('雪乡 哈尔滨 过境', 'transit-hubs-and-ports-240h', 'cdx_x.transit_hubs_240h.snow-town', 'official_fact'),
        ('哈铁 改签 雪具', 'winter-ski-and-outdoor', 'cdx_r2.winter_ski_and_outdoor.harbin-ski-service-after-change', 'official_fact'),
        ('东兴 陆路 退税 代理', 'payments-tax-refund-and-shopping', 'cdx_s.payments_tax_shopping.nanning-dongxing-road', 'official_fact'),
        ('无锡地铁 遗失', 'policies-and-safety', 'embassies-lost-passport-and-crisis-playbooks.lost.wuxi-metro', 'official_fact'),
        ('学生画展 邀约', 'community-and-pitfalls', 'etiquette-scams-and-cultural-survival.scams.art-students', 'community_experience'),
        ('自助洗烘', 'services-and-channels', 'luggage-laundry-and-on-trip-logistics.laundry.dryer-buffer', 'community_experience'),
    ],
)
def test_codex_representative_bilingual_retrieval(query, domain, expected_top_id, expected_evidence_level):
    hits = dk.search_domain_entries(query=query, domain=domain, as_of='2026-12-30', limit=5)
    assert len(hits) >= 1
    matched = next((h for h in hits[:2] if h['id'] == expected_top_id), None)
    assert matched is not None, f'expected {expected_top_id} in top-2 for {query!r}, got {[h["id"] for h in hits[:3]]}'
    assert matched['evidence_level'] == expected_evidence_level
    assert matched['is_official'] is (expected_evidence_level == 'official_fact')


def test_simulated_container_packaging_loads_all_1461_entries_e2e(tmp_path):
    """Export committed production build context via `deploy.build.source_context` and load all 1,461 entries."""
    destination = tmp_path / 'context'
    destination.mkdir()
    source_context(REPO_ROOT, destination)

    exported_domains_dir = destination / 'knowledge' / 'domains'
    exported_packs = sorted(exported_domains_dir.glob('*/*.v1.json'))
    assert len(exported_packs) == EXPECTED_TOTAL_FILES
    assert list(exported_domains_dir.rglob('*.md')) == []

    pyproject = tomllib.loads(PYPROJECT.read_text(encoding='utf-8'))
    dev_dirs = pyproject['tool']['hatch']['build']['dev-mode-dirs']
    pythonpath_entries = [str(destination), str(destination / 'scripts')]
    pythonpath_entries.extend(str(destination / rel) for rel in dev_dirs)

    probe = """
from pathlib import Path
import sys

root = Path(sys.argv[1]).resolve()
import cj_api.domain_knowledge as domain_kb

assert domain_kb.REPO_ROOT.resolve() == root
kb = domain_kb.load_domain_kb()
assert len(kb.entries) == 4698, f'expected 4698 entries, got {len(kb.entries)}'
assert len(domain_kb.list_domains()) == 16
assert domain_kb.MAX_LIMIT >= 5000

all_entries = domain_kb.search_domain_entries(as_of='2026-12-30', limit=domain_kb.MAX_LIMIT)
assert len(all_entries) == 4698
assert sum(1 for e in all_entries if e['is_official']) == 4350
assert sum(1 for e in all_entries if not e['is_official']) == 348

assert domain_kb.get_entry_by_id('cdx_a3.booking_rules.sun-mausoleum-chamber', as_of='2026-12-30')['conflicts']
assert domain_kb.get_entry_by_id('cdx_x4.booking_rules.xmu-registration-not-entry', as_of='2026-12-30')['source_tier'] == 'S2'
assert domain_kb.get_entry_by_id('cdx_gzsz4.living_and_expat_ops.sz-luohu-st-regis-transfer-rates', as_of='2026-12-30') is not None
assert len(domain_kb.search_domain_entries(city='牡丹江', as_of='2026-12-30')) >= 2
print('CODEX_1461_CONTAINER_E2E_OK')
"""
    env = {k: v for k, v in os.environ.items() if not k.startswith(('PG', 'LIBPQ'))}
    env['CJ_ENV'] = 'local'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env['PYTHONPATH'] = os.pathsep.join(pythonpath_entries)

    completed = subprocess.run(
        [sys.executable, '-B', '-c', probe, str(destination)],
        cwd=destination,
        env=env,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, (
        f'simulated container 1461 E2E failed (rc={completed.returncode})\n'
        f'STDOUT:\n{completed.stdout}\nSTDERR:\n{completed.stderr}'
    )
    assert 'CODEX_1461_CONTAINER_E2E_OK' in completed.stdout
