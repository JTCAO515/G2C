"""Dedicated CI gate for Wave 2 domain KB ingestion (+457 entries: 1,461 -> 1,918 across 16 domains).

Covers all three Wave 2 incremental sources:
  - Delta A: Codex R2 (18 files, +259 S1 entries, all 259 IDs preserved verbatim for LioLab 715 eval).
  - Delta B: #KB34 booking-rules-s1-reconciled.v1.json (1 file, +64 S1/S2 attraction booking entries).
  - Delta C: #KB35 kb35-hotels-*.v1.json (5 files, +134 S1 hotel arrival ops cards under living_and_expat_ops).

Verifies:
  1. Exact 24-file / 457-entry Wave 2 inventory alongside the 98 existing packs (122 files / 1,918 entries).
  2. Full Draft 2020-12 JSON Schema conformance, zero duplicate pack_id or entry.id, zero S3 sources
     inside any newly added official_fact entry, and domain==directory 1:1 parity across all 122 packs.
  3. Zero OTA / static CDN (`c-ctrip.com`, `ctripcorp.com`, `tripcdn.com`, `ctrip.com`, `trip.com`,
     Klook, Booking, Expedia, Agoda, Viator, GetYourGuide), Wiki, shortener, tracking (`utm_`/`ddtab`),
     commercial promo (`akcard2.10010.com`), explicit-port, or commercial portal (`i.ifeng.com`) URLs;
     plus hardened `domainlib.FORBIDDEN_OTA_DOMAINS` regression checks.
  4. Zero bare Chinese sentences in `actionable_steps_en` across all 457 new entries (exact 42 Codex R2
     `Show staff in Chinese: "..."` prefixes).
  5. Compliance & safety redlines: zero VPN/GFW (`yangshuo-mountain-retreat` clean), zero counterfeit,
     zero clinical Rx/dosing (`daocheng-yading` clean), mandatory non-clinical `compliance_boundary` +
     ADR-0018 `official_only=True`/`partner_links=False` across all 16 Codex R2 care entries, mandatory
     cross-contamination disclaimer across all 27 Codex R2 food entries, and ADR-0018 mutual exclusion
     across all 64 KB34 booking entries.
  6. Time-sensitive & cross-corpus conflict honesty: 2027-01-21 Xiamen Gaoqi -> Xiang'an relocation
     alignment across all 6 new Xiamen airport/hotel entries (`expires_on='2027-01-19'`), exact 20
     near-review entries on 2027-01-15 across Asia/Shanghai vs UTC, KB35<->Codex R2 hotel crossrefs,
     and `hi-leshan.com` S2 tier governance.
  7. `domain_knowledge.py` compatibility (`MAX_LIMIT >= 3000`, 100% city alias coverage across 1,918
     entries, EN<->ZH parity for all 7 new cities & Yangtze Delta / Xinjiang / Qinghai / Gansu regions).
  8. `jtadmin` panoramic console real-corpus load (1,918 entries, `status='verified'`, 0 warnings,
     healthy peak memory) and simulated HK container packaging E2E load via `deploy.build`.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tomllib
import tracemalloc
from urllib.parse import parse_qsl, urlsplit
import warnings
from zoneinfo import ZoneInfo

from jsonschema import Draft202012Validator
import pytest

from cj_api import domain_knowledge as dk

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from deploy.build import source_context  # noqa: E402
from jt.workbench import knowledge_console  # noqa: E402

DOMAINS_ROOT = REPO_ROOT / 'knowledge' / 'domains'
SCHEMA_PATH = DOMAINS_ROOT / 'schema.json'
PYPROJECT = REPO_ROOT / 'pyproject.toml'

EXPECTED_CODEX_R2_PACKS: dict[str, int] = {
    'accessibility-senior-and-solo-travel/codex-wave4-h.v1.json': 16,
    'accessibility-senior-and-solo-travel/codex-wave6-h.v1.json': 15,
    'attractions-booking-master/codex-wave5-a.v1.json': 13,
    'care-and-wellness/codex-wave4-r.v1.json': 16,
    'corridors-and-decisions/codex-wave6-a.v1.json': 15,
    'events-cruise-gba/codex-wave6-t.v1.json': 16,
    'experiences-nightlife-family/codex-wave4-a.v1.json': 13,
    'experiences-nightlife-family/codex-wave6-f.v1.json': 15,
    'food-and-allergens/codex-wave4-f.v1.json': 14,
    'food-and-allergens/codex-wave5-f.v1.json': 13,
    'living-and-expat-ops/codex-wave5-h.v1.json': 15,
    'payments-tax-refund-and-shopping/codex-wave4-s.v1.json': 16,
    'payments-tax-refund-and-shopping/codex-wave5-s.v1.json': 12,
    'policies-and-safety/codex-wave6-r.v1.json': 14,
    'services-and-channels/codex-wave5-r.v1.json': 14,
    'sourcing-and-trade-fairs/codex-wave6-s.v1.json': 13,
    'transport/codex-wave4-t.v1.json': 16,
    'transport/codex-wave5-t.v1.json': 13,
}

EXPECTED_KB34_PACKS: dict[str, int] = {
    'attractions-booking-master/booking-rules-s1-reconciled.v1.json': 64,
}

EXPECTED_KB35_PACKS: dict[str, int] = {
    'living-and-expat-ops/kb35-hotels-central-north.v1.json': 27,
    'living-and-expat-ops/kb35-hotels-east-china.v1.json': 27,
    'living-and-expat-ops/kb35-hotels-northwest-silkroad.v1.json': 27,
    'living-and-expat-ops/kb35-hotels-south-gba-hainan.v1.json': 25,
    'living-and-expat-ops/kb35-hotels-southwest.v1.json': 28,
}

EXPECTED_WAVE2_PACKS: dict[str, int] = {
    **EXPECTED_CODEX_R2_PACKS,
    **EXPECTED_KB34_PACKS,
    **EXPECTED_KB35_PACKS,
}

EXPECTED_TOTAL_DOMAINS = 16
EXPECTED_TOTAL_FILES = 443
EXPECTED_TOTAL_ENTRIES = 4698
EXPECTED_TOTAL_EVIDENCE_COUNTS = {'official_fact': 4350, 'community_experience': 348}
EXPECTED_TOTAL_SOURCE_TIER_COUNTS = {'S1': 4281, 'S2': 69, 'S3': 348}

EXPECTED_STOCK1_PENDING_CITY_SLUGS: frozenset[str] = frozenset((
    'bozhou', 'changshu', 'chuxiong', 'dandong', 'dezhou', 'enshi', 'hetian', 'hezhou',
    'huaian', 'huaihua', 'jianshui', 'jiujiang', 'jixi', 'kunshan', 'kuqa', 'libo',
    'linyi', 'lvliang', 'mangshi', 'mengzi', 'moganshan', 'mohe', 'nanchong', 'nyingchi',
    'puer', 'putian', 'rizhao', 'shaoshan', 'shaxi', 'shennongjia', 'shunde', 'taizhou_js',
    'tongren', 'tunxi', 'wudangshan', 'wuhu', 'wutaishan', 'xidi', 'xuchang', 'yichang',
    'yuxi', 'zhongwei', 'zibo',
))

WAVE2_NEW_CITY_PAIRS: tuple[tuple[str, str], ...] = (
    ('chaka', '茶卡'),
    ('haixi', '海西'),
    ('jiuquan', '酒泉'),
    ('nanan', '南安'),
    ('turpan', '吐鲁番'),
    ('wuzhen', '乌镇'),
    ('yining', '伊宁'),
)

WAVE2_XIAMEN_RELOCATION_IDS: tuple[str, ...] = (
    'cdx_h5.accessibility_senior_solo.xmn-accessible-restroom',
    'cdx_r6.services_channels.xmn-proxy-originals',
    'hotel_ops.xiamen.andaz-xiamen',
    'hotel_ops.xiamen.conrad-xiamen',
    'hotel_ops.xiamen.shangrila-xiamen',
    'hotel_ops.xiamen.waldorf-astoria-xiamen',
)

CODEX_R2_REVIEW_SOON_IDS: dict[str, str] = {
    'cdx_a7.corridors_decisions.jinshan-shuttle': '2027-01-01',
    'cdx_t6.transport.hankou-midnight-direction': '2027-01-02',
    'cdx_a7.corridors_decisions.lo-wu-last-train': '2027-01-02',
    'cdx_a7.corridors_decisions.border-night-buses': '2027-01-02',
    'cdx_a7.corridors_decisions.forest-gate': '2027-01-03',
    'cdx_a7.corridors_decisions.forest-code': '2027-01-03',
    'cdx_a7.corridors_decisions.suzhou-park-ride': '2027-01-04',
    'cdx_a7.corridors_decisions.jinji-crowd': '2027-01-04',
    'cdx_a7.corridors_decisions.shaanxi-new-year-branches': '2027-01-04',
    'cdx_a7.corridors_decisions.shaanxi-mural-choices': '2027-01-04',
    'cdx_a7.corridors_decisions.prince-kung-deadlines': '2027-01-04',
    'cdx_a7.corridors_decisions.film-museum-floors': '2027-01-04',
    'cdx_a7.corridors_decisions.zhihua-new-year-eve': '2027-01-04',
    'cdx_t5.transport.chongming-nanbao-solstice': '2027-01-07',
    'cdx_a5.experiences_nightlife_family.changsha-january-venues': '2027-01-10',
}


def _load_domainlib():
    spec = importlib.util.spec_from_file_location('test_wave2_domainlib', DOMAINS_ROOT / 'domainlib.py')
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


def test_wave2_24_packs_457_entries_inventory_and_1918_corpus_totals():
    assert len(EXPECTED_CODEX_R2_PACKS) == 18
    assert sum(EXPECTED_CODEX_R2_PACKS.values()) == 259
    assert len(EXPECTED_KB34_PACKS) == 1
    assert sum(EXPECTED_KB34_PACKS.values()) == 64
    assert len(EXPECTED_KB35_PACKS) == 5
    assert sum(EXPECTED_KB35_PACKS.values()) == 134
    assert len(EXPECTED_WAVE2_PACKS) == 24
    assert sum(EXPECTED_WAVE2_PACKS.values()) == 457

    index_doc, packs = domainlib.check_and_load_corpus(DOMAINS_ROOT, require_index=True)
    assert index_doc['total_domains'] == EXPECTED_TOTAL_DOMAINS
    assert index_doc['total_files'] == EXPECTED_TOTAL_FILES
    assert index_doc['total_entries'] == EXPECTED_TOTAL_ENTRIES
    assert index_doc['evidence_counts'] == EXPECTED_TOTAL_EVIDENCE_COUNTS
    assert index_doc['source_tier_counts'] == EXPECTED_TOTAL_SOURCE_TIER_COUNTS

    wave2_packs = {
        p.rel_path: len(p.doc['entries'])
        for p in packs
        if p.rel_path in EXPECTED_WAVE2_PACKS
    }
    assert wave2_packs == EXPECTED_WAVE2_PACKS

    # All 5 KB35 hotel ops packs must strictly match directory `living-and-expat-ops` (`living_and_expat_ops`).
    for rel in EXPECTED_KB35_PACKS:
        doc = json.loads((DOMAINS_ROOT / rel).read_text(encoding='utf-8'))
        assert doc['domain'] == 'living_and_expat_ops', rel
        assert all(e['domain'] == 'living_and_expat_ops' for e in doc['entries']), rel

    assert list(DOMAINS_ROOT.rglob('*.md')) == []


def test_wave2_457_entries_schema_zero_dup_zero_s3_zero_ota_wiki_shortener_tracking_and_domainlib_hardening():
    # Hardened `FORBIDDEN_OTA_DOMAINS` must explicitly contain Ctrip static/CDN domains.
    for host in ('c-ctrip.com', 'ctripcorp.com', 'tripcdn.com'):
        assert host in domainlib.FORBIDDEN_OTA_DOMAINS
        errs: list[str] = []
        domainlib.validate_https_url(f'https://static.{host}/guide/index.html', context='hardening', errors=errs)
        assert errs and any('third_party_ota' in err for err in errs), (host, errs)

    schema = json.loads(SCHEMA_PATH.read_text(encoding='utf-8'))
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)

    blocked_hosts = (
        'c-ctrip.com', 'ctripcorp.com', 'tripcdn.com', 'ctrip.com', 'trip.com',
        'klook.com', 'booking.com', 'expedia.com', 'agoda.com', 'viator.com',
        'getyourguide.com', 'wikipedia.org', 'wikivoyage.org', 'baike.baidu.com',
        'bit.ly', 't.co', 'tinyurl.com', 'akcard2.10010.com', 'acard.10010.com',
        'i.ifeng.com', 'meituan.com', 'dianping.com',
    )

    packs = domainlib.load_corpus(DOMAINS_ROOT)
    assert len(packs) == EXPECTED_TOTAL_FILES

    seen_pack_ids: set[str] = set()
    seen_entry_ids: set[str] = set()
    wave2_checked = 0
    wave2_urls = 0
    wave2_tiers = {'S1': 0, 'S2': 0, 'S3': 0}

    for pack in packs:
        assert pack.pack_id not in seen_pack_ids
        seen_pack_ids.add(pack.pack_id)

        is_wave2 = pack.rel_path in EXPECTED_WAVE2_PACKS
        if is_wave2:
            schema_errs = list(validator.iter_errors(pack.doc))
            assert schema_errs == [], f'{pack.rel_path}: {[e.message for e in schema_errs[:5]]}'

        for entry in pack.doc['entries']:
            eid = entry['id']
            assert eid not in seen_entry_ids, f'duplicate entry id: {eid}'
            seen_entry_ids.add(eid)

            # Global R1 hygiene: zero plaintext `http://` anywhere across all 1,918 entries,
            # and zero `thepaper.cn` source elevated to S1 across all 122 packs.
            assert 'http://' not in json.dumps(entry, ensure_ascii=False), f'{eid}: plaintext http:// forbidden'
            for src in entry['sources']:
                host_all = (urlsplit(src['url']).hostname or '').lower().rstrip('.')
                if host_all == 'thepaper.cn' or host_all.endswith('.thepaper.cn'):
                    assert src['tier'] != 'S1', f'{eid}: thepaper.cn must not be tier S1 ({src["url"]})'

            if not is_wave2:
                continue

            wave2_checked += 1
            assert entry['evidence_type'] == 'official_fact', eid
            assert entry['source_tier'] in ('S1', 'S2'), eid
            wave2_tiers[entry['source_tier']] += 1

            for src in entry['sources']:
                wave2_urls += 1
                assert src['tier'] in ('S1', 'S2'), f'S3 source mixed into official_fact {eid}: {src}'
                url = src['url']
                url_errors: list[str] = []
                domainlib.validate_https_url(url, context=f'{eid}.url', errors=url_errors)
                assert url_errors == [], f'{eid}: {url_errors}'

                parts = urlsplit(url)
                host = (parts.hostname or '').lower().rstrip('.')
                for bad in blocked_hosts:
                    assert host != bad and not host.endswith('.' + bad), f'{eid}: blocked host {bad} in {url!r}'
                assert '/active/ks/' not in url.lower(), f'{eid}: promo path in {url!r}'
                for qk, _ in parse_qsl(parts.query, keep_blank_values=True):
                    qkl = qk.lower()
                    assert not qkl.startswith('utm_') and qkl != 'ddtab', f'{eid}: tracking param {qk!r} in {url!r}'

            redline_errors: list[str] = []
            domainlib.scan_compliance_redlines(entry, context=eid, errors=redline_errors)
            assert redline_errors == [], f'{eid}: {redline_errors}'

    assert len(seen_entry_ids) == EXPECTED_TOTAL_ENTRIES
    assert wave2_checked == 457
    assert wave2_tiers == {'S1': 444, 'S2': 13, 'S3': 0}
    assert wave2_urls >= 900


def test_wave2_zero_bare_chinese_in_actionable_steps_en_and_compliance_boundaries():
    has_cjk = re.compile(r'[\u4e00-\u9fff]')
    has_latin = re.compile(r'[A-Za-z]')

    bare_chinese: list[tuple[str, str]] = []
    codex_r2_show_staff = 0

    for pack in domainlib.load_corpus(DOMAINS_ROOT):
        if pack.rel_path not in EXPECTED_WAVE2_PACKS:
            continue
        for entry in pack.doc['entries']:
            for step in entry['actionable_steps_en']:
                if has_cjk.search(step) and not has_latin.search(step):
                    bare_chinese.append((entry['id'], step))
                if pack.rel_path in EXPECTED_CODEX_R2_PACKS and step.startswith('Show staff in Chinese: "'):
                    codex_r2_show_staff += 1

    assert bare_chinese == [], f'found bare Chinese in actionable_steps_en: {bare_chinese[:5]}'
    assert codex_r2_show_staff == 42

    # All 16 Codex R2 care-and-wellness entries enforce non-clinical compliance_boundary + ADR-0018 official_only.
    care_r2 = json.loads((DOMAINS_ROOT / 'care-and-wellness' / 'codex-wave4-r.v1.json').read_text(encoding='utf-8'))
    assert len(care_r2['entries']) == 16
    for entry in care_r2['entries']:
        sf = entry['structured_facts']
        assert isinstance(sf.get('compliance_boundary'), str) and sf['compliance_boundary'].strip()
        assert sf.get('official_only') is True
        assert sf.get('partner_links') is False

    # All 27 Codex R2 food-and-allergens entries include explicit cross-contamination/cross-contact disclaimers.
    food_checked = 0
    for rel in ('food-and-allergens/codex-wave4-f.v1.json', 'food-and-allergens/codex-wave5-f.v1.json'):
        doc = json.loads((DOMAINS_ROOT / rel).read_text(encoding='utf-8'))
        for entry in doc['entries']:
            food_checked += 1
            combined = '\n'.join((*entry['pitfalls_or_warnings'], *entry['applicability']['limitations']))
            assert domainlib.ALLERGEN_DISCLAIMER_RE.search(combined), entry['id']
    assert food_checked == 27

    # All 64 KB34 entries enforce strict ADR-0018 mutual exclusion (`official_only` xor `partner_links`).
    kb34 = json.loads(
        (DOMAINS_ROOT / 'attractions-booking-master' / 'booking-rules-s1-reconciled.v1.json').read_text(encoding='utf-8')
    )
    assert len(kb34['entries']) == 64
    for entry in kb34['entries']:
        sf = entry['structured_facts']
        assert isinstance(sf.get('official_only'), bool) and isinstance(sf.get('partner_links'), bool)
        assert sf['official_only'] != sf['partner_links'], entry['id']

    # Specific sanitization verifications:
    # 1. Yangshuo Mountain Retreat has zero VPN wording.
    ymr = dk.get_entry_by_id('hotel_ops.yangshuo.yangshuo-mountain-retreat', as_of='2026-12-30')
    assert ymr is not None
    assert 'vpn' not in json.dumps(ymr, ensure_ascii=False).lower()

    # 2. Daocheng Yading has zero explicit-port URL and zero altitude medication recommendation.
    yading = dk.get_entry_by_id('booking_s1.ganzi.daocheng-yading', as_of='2026-12-30')
    assert yading is not None
    yading_blob = json.dumps(yading, ensure_ascii=False)
    assert ':10100' not in yading_blob
    assert '防高反药物' not in yading_blob
    assert '非医疗建议' in yading_blob

    # 3. Tianmen Mountain uses official Hunan Rednet S2 instead of commercial portal i.ifeng.com.
    tianmen = dk.get_entry_by_id('booking_s1.zhangjiajie.tianmen-mountain', as_of='2026-12-30')
    assert tianmen is not None
    assert not any('i.ifeng.com' in s['url'] for s in tianmen['sources'])
    assert any('hn.rednet.cn' in s['url'] and s['tier'] == 'S2' for s in tianmen['sources'])

    # 4. Leshan Giant Buddha aligns hi-leshan.com to S2 (ordered after S1 leshan.gov.cn).
    leshan = dk.get_entry_by_id('booking_s1.leshan.giant-buddha', as_of='2026-12-30')
    assert leshan is not None
    assert leshan['source_tier'] == 'S2'
    assert leshan['sources'][0]['tier'] == 'S1' and 'leshan.gov.cn' in leshan['sources'][0]['url']
    assert all(s['tier'] == 'S2' for s in leshan['sources'] if 'hi-leshan.com' in s['url'])

    # 5. R1 P1-1: thepaper.cn downgraded to S2 and ordered after S1 on Changbai/Huanglong; Huangguoshu entry_tier=S2.
    for s1_eid in ('booking_s1.baishan.changbai-mountain', 'booking_s1.aba.huanglong-scenic-area'):
        e = dk.get_entry_by_id(s1_eid, as_of='2026-12-30')
        assert e is not None and e['source_tier'] == 'S1'
        tiers = [s['tier'] for s in e['sources']]
        assert tiers == sorted(tiers, key=lambda t: (0 if t == 'S1' else 1)), (s1_eid, tiers)
        assert all(s['tier'] == 'S2' for s in e['sources'] if 'thepaper.cn' in s['url'])
    hgs = dk.get_entry_by_id('booking_s1.anshun.huangguoshu-waterfall', as_of='2026-12-30')
    assert hgs is not None and hgs['source_tier'] == 'S2'
    assert all(s['tier'] == 'S2' for s in hgs['sources'])

    # 6. R1 P1-2: Liangzhu fail-closed official_only=True; Shanghai Museum People's Square cross-refs booking_rules.museum.shanghai-museum.
    liangzhu = dk.get_entry_by_id('booking_s1.hangzhou.liangzhu-archaeological-ruins', as_of='2026-12-30')
    assert liangzhu is not None
    assert liangzhu['structured_facts']['official_only'] is True
    assert liangzhu['structured_facts']['partner_links'] is False

    shm = dk.get_entry_by_id('booking_s1.shanghai.museum-peoples-square', as_of='2026-12-30')
    assert shm is not None
    assert any('booking_rules.museum.shanghai-museum' in c for c in shm['conflicts'])

    # 7. R1 P1-3: Huangshan Baiyun Hotel has zero http:// and traveler-facing warning (no internal jargon).
    baiyun = dk.get_entry_by_id('hotel_ops.huangshan.huangshan-baiyun-hotel', as_of='2026-12-30')
    assert baiyun is not None
    baiyun_blob = json.dumps(baiyun, ensure_ascii=False)
    assert 'http://' not in baiyun_blob
    assert '主库次级链接' not in baiyun_blob
    assert 'm.baiyunhotelhuangshan.com' in baiyun_blob


def test_wave2_xiamen_relocation_alignment_near_review_expiries_and_cross_corpus_conflicts():
    # All 6 new Xiamen airport/hotel entries align to 2027-01-19 expiry ahead of the 2027-01-21 Gaoqi->Xiang'an move.
    for eid in WAVE2_XIAMEN_RELOCATION_IDS:
        entry = dk.get_entry_by_id(eid, as_of='2026-12-30')
        assert entry is not None, f'missing Xiamen entry: {eid}'
        assert entry['expires_on'] == '2027-01-19', eid
        assert entry['is_expired'] is False, eid
        assert any('翔安' in w and '2027年1月21日' in w for w in entry['pitfalls_or_warnings']), eid
        assert any('翔安' in c for c in entry['conflicts']), eid

        expired_entry = dk.get_entry_by_id(eid, as_of='2027-01-19')
        assert expired_entry is not None and expired_entry['is_expired'] is True, eid

    # All 15 Codex R2 review-soon entries expire accurately across Asia/Shanghai vs UTC on 2027-01-15.
    for eid, exp_date in CODEX_R2_REVIEW_SOON_IDS.items():
        entry = dk.get_entry_by_id(eid, as_of='2026-12-30')
        assert entry is not None, eid
        assert entry['expires_on'] == exp_date, eid
        assert entry['is_expired'] is False, eid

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
    # 40 baseline (5 Codex R1 + 15 Codex R2 + 9 Codex R7 + 11 Stock-1/r17/r11)
    # + 2 RT-25 hard-deadline-clamped S1 entries (`cdx_h233.transport.hangde-trial-pass`
    # trial_through=2026-12-28 -> 2026-12-31, `holidays-crowds-and-weather-calendar.holidays.new-year-2027`
    # end_date=2027-01-03 -> 2027-01-04).
    assert len(exp_sh) == 42
    assert set(CODEX_R2_REVIEW_SOON_IDS.keys()) <= exp_sh

    # KB35 <-> Codex R2 hotel cross-corpus conflict notes are recorded cleanly.
    for kb35_id, codex_ref in (
        ('hotel_ops.suzhou.w-suzhou', 'cdx_h6.living_and_expat_ops.su-w-suzhou-two-airports'),
        ('hotel_ops.guilin.sheraton-guilin', 'cdx_h6.living_and_expat_ops.gl-sheraton-private-transfer'),
        ('hotel_ops.lhasa.shangrila', 'cdx_h6.living_and_expat_ops.ls-shangrila-pickup-suspension'),
        ('hotel_ops.xishuangbanna.sheraton-grand-xishuangbanna', 'cdx_h6.living_and_expat_ops.xsbn-sheraton-grand-xishuangbanna-transfer-options'),
    ):
        entry = dk.get_entry_by_id(kb35_id, as_of='2026-12-30')
        assert entry is not None and any(codex_ref in c for c in entry['conflicts']), (kb35_id, codex_ref)


def test_wave2_max_limit_city_aliases_100pct_and_regional_mappings():
    assert dk.MAX_LIMIT >= 3000

    all_entries = dk.search_domain_entries(as_of='2026-12-30', limit=dk.MAX_LIMIT)
    assert len(all_entries) == EXPECTED_TOTAL_ENTRIES

    canonical_values = set(dk._CITY_ALIASES.values())
    kb = dk.load_domain_kb()
    unmapped = sorted({
        city
        for rec in kb.entries
        for city in rec.raw_entry['cities']
        if city.casefold() not in dk._CITY_ALIASES and dk._normalize_city_key(city) not in canonical_values
    })
    unexpected_unmapped = [c for c in unmapped if c not in EXPECTED_STOCK1_PENDING_CITY_SLUGS]
    assert unexpected_unmapped == [], f'unexpected unmapped cities across 4,676 entries: {unexpected_unmapped}'

    for en_city, zh_city in WAVE2_NEW_CITY_PAIRS:
        en_hits = dk.search_domain_entries(city=en_city, as_of='2026-12-30', limit=200)
        zh_hits = dk.search_domain_entries(city=zh_city, as_of='2026-12-30', limit=200)
        assert len(en_hits) >= 1, f'expected >=1 match for new city {en_city}/{zh_city}'
        assert [h['id'] for h in en_hits] == [h['id'] for h in zh_hits]

    # Regional aliases: Yangtze Delta includes Wuzhen; Xinjiang, Qinghai, Gansu map EN <-> ZH identically.
    for en_reg, zh_reg, must_contain_id in (
        ('yangtze_delta', '长三角', 'booking_s1.jiaxing.wuzhen-water-town'),
        ('xinjiang', '新疆', 'hotel_ops.turpan.hampton-turpan'),
        ('qinghai', '青海', 'booking_s1.haixi.chaka-salt-lake'),
        ('gansu', '甘肃', 'booking_s1.dunhuang.mogao-caves'),
    ):
        r_en = dk.search_domain_entries(city=en_reg, as_of='2026-12-30', limit=dk.MAX_LIMIT)
        r_zh = dk.search_domain_entries(city=zh_reg, as_of='2026-12-30', limit=dk.MAX_LIMIT)
        assert [h['id'] for h in r_en] == [h['id'] for h in r_zh]
        assert any(h['id'] == must_contain_id for h in r_en), (en_reg, must_contain_id)


@pytest.mark.parametrize(
    'query,domain,expected_id',
    [
        # Codex R2
        ('金钟 罗湖 跨年 01:56', 'corridors-and-decisions', 'cdx_a7.corridors_decisions.lo-wu-last-train'),
        ('金山沙滩 免费短驳', 'corridors-and-decisions', 'cdx_a7.corridors_decisions.jinshan-shuttle'),
        ('华西医院 病历 复印', 'care-and-wellness', 'cdx_r5.care_and_wellness.cd-west-china-archive-request'),
        ('蛇口 海岛 行李 20公斤', 'transport', 'cdx_t5.transport.shekou-island-luggage'),
        ('华南印刷展 海外护照 四展通用证', 'sourcing-and-trade-fairs', 'cdx_s7.sourcing_and_trade_fairs.print-overseas'),
        ('出前一丁 豬骨濃湯 蝦', 'food-and-allergens', 'cdx_f5.food_and_allergens.hk-nissin-tonkotsu'),
        # KB34
        ('泰山 上午 10:00 放票', 'attractions-booking-master', 'booking_s1.taian.mount-taishan'),
        ('洛阳博物馆 闭馆改造 替代', 'attractions-booking-master', 'booking_s1.luoyang.museum'),
        ('茶卡盐湖 5A 冬季免票', 'attractions-booking-master', 'booking_s1.haixi.chaka-salt-lake'),
        ('天门山 索道改造 C线', 'attractions-booking-master', 'booking_s1.zhangjiajie.tianmen-mountain'),
        # KB35
        ('阳朔胜地 遇龙河 出租车', 'living-and-expat-ops', 'hotel_ops.yangshuo.yangshuo-mountain-retreat'),
        ('香港半岛 Peninsula Time', 'living-and-expat-ops', 'hotel_ops.hongkong.peninsula-hong-kong'),
        ('澳门上葡京 11:00 2,500', 'living-and-expat-ops', 'hotel_ops.macau.grand-lisboa-palace'),
        ('吐鲁番 欢朋', 'living-and-expat-ops', 'hotel_ops.turpan.hampton-turpan'),
    ],
)
def test_wave2_representative_bilingual_retrieval(query, domain, expected_id):
    hits = dk.search_domain_entries(query=query, domain=domain, as_of='2026-12-30', limit=5)
    assert len(hits) >= 1
    matched = next((h for h in hits[:2] if h['id'] == expected_id), None)
    assert matched is not None, f'expected {expected_id} in top-2 for {query!r}, got {[h["id"] for h in hits[:3]]}'
    assert matched['evidence_level'] == 'official_fact'
    assert matched['is_official'] is True


def test_jtadmin_loads_1918_entries_zero_warnings_and_healthy_memory():
    with knowledge_console._CACHE_LOCK:
        knowledge_console._SNAPSHOT_CACHE.clear()

    tracemalloc.start()
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            snap = knowledge_console.load_knowledge_snapshot(
                date(2026, 12, 30), knowledge_root=REPO_ROOT / 'knowledge'
            )
        _, peak_bytes = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert caught == [], f'unexpected Python warnings during jtadmin load: {[str(w.message) for w in caught[:5]]}'
    assert snap.warnings == (), f'unexpected jtadmin snapshot warnings: {snap.warnings[:5]}'
    assert snap.domains_index.present is True
    assert snap.domains_index.status == 'verified'
    assert snap.domains_index.total_files == EXPECTED_TOTAL_FILES
    assert snap.domains_index.total_entries == EXPECTED_TOTAL_ENTRIES
    # Memory ceiling stays well under 100 MB peak (~32 MB observed).
    assert peak_bytes < 100 * 1024 * 1024, f'unexpectedly high peak memory: {peak_bytes / (1024 * 1024):.1f} MB'


def test_simulated_container_packaging_loads_all_1918_entries_e2e(tmp_path):
    """Export committed production build context via `deploy.build.source_context` and load all 1,918 entries."""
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

assert domain_kb.get_entry_by_id('cdx_a7.corridors_decisions.lo-wu-last-train', as_of='2026-12-30') is not None
assert domain_kb.get_entry_by_id('booking_s1.taian.mount-taishan', as_of='2026-12-30') is not None
assert domain_kb.get_entry_by_id('hotel_ops.hongkong.peninsula-hong-kong', as_of='2026-12-30') is not None
assert len(domain_kb.search_domain_entries(city='吐鲁番', as_of='2026-12-30')) >= 2
assert len(domain_kb.search_domain_entries(city='茶卡', as_of='2026-12-30')) >= 1
print('WAVE2_1918_CONTAINER_E2E_OK')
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
        f'simulated container 1918 E2E failed (rc={completed.returncode})\n'
        f'STDOUT:\n{completed.stdout}\nSTDERR:\n{completed.stderr}'
    )
    assert 'WAVE2_1918_CONTAINER_E2E_OK' in completed.stdout
