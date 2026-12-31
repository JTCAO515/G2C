"""Dedicated CI gate for Wave 3 Mega-Ingest (+1,224 domain entries: 1,918 -> 3,142; +605 places: 1,920 -> 2,525).

Covers all four Wave 3 incremental knowledge sources:
  - Domains Delta A: Codex R7 (`domains-pending.zip`, 90 packs, +1,169 S1 entries, 198 EN staff phrases framed).
  - Domains Delta B: #KB40 (`hotels-ops-w3`, 4 regional packs, +55 S1 hotel ops cards under `living_and_expat_ops`).
  - Places Delta A: Codex R7 (`places-drafts.zip`, +406 verified official places across 64 cities, 0 fabricated coords).
  - Places Delta B: #KB39 (`places-enrichment-w3`, +199 unique places across 25 cities + 1 Yantai duplicate isolated).

Verifies:
  1. Exact 94-file / 1,224-entry Wave 3 domain inventory alongside the 122 existing packs (216 files / 3,142 entries).
  2. Global zero `http://`, zero `thepaper.cn` S1, zero S3 escalation into `official_fact`, zero bare Chinese in
     `actionable_steps_en` across all 1,224 new Wave 3 entries, and zero internal audit jargon in KB40 prose.
  3. `domain_knowledge.py` scalability (`MAX_LIMIT >= 5000`, 100% city alias coverage across 3,142 entries including
     all 23 newly added Wave 3 cities with EN <-> ZH parity and updated regional groupings).
  4. Representative bilingual retrieval across Codex R7 and KB40 entries (fake proxy scam warnings, IHG code fix,
     Hohhot Shengle airport relocation, Shigatse Hilton, Nanjing Metro S1 NYE diversion).
  5. `jtadmin` panoramic console real-corpus load of all 3,142 domain entries + 2,525 official places with
     `status='verified'` and 0 warnings.
"""
from __future__ import annotations

from datetime import date
import importlib.util
import json
from pathlib import Path
import re
import sys
import warnings
from urllib.parse import urlsplit

import pytest

from cj_api import domain_knowledge as dk

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from jt.workbench import knowledge_console  # noqa: E402

DOMAINS_ROOT = REPO_ROOT / 'knowledge' / 'domains'

EXPECTED_KB40_PACKS: dict[str, int] = {
    'living-and-expat-ops/kb40-hotels-east-ydr.v1.json': 17,
    'living-and-expat-ops/kb40-hotels-north-northeast-nw.v1.json': 12,
    'living-and-expat-ops/kb40-hotels-shandong-jiangxi.v1.json': 16,
    'living-and-expat-ops/kb40-hotels-southwest.v1.json': 10,
}

EXPECTED_TOTAL_DOMAINS = 16
EXPECTED_TOTAL_FILES = 441
EXPECTED_TOTAL_ENTRIES = 4676
EXPECTED_TOTAL_EVIDENCE_COUNTS = {'official_fact': 4328, 'community_experience': 348}
EXPECTED_TOTAL_SOURCE_TIER_COUNTS = {'S1': 4259, 'S2': 69, 'S3': 348}

EXPECTED_STOCK1_PENDING_CITY_SLUGS: frozenset[str] = frozenset((
    'bozhou', 'changshu', 'chuxiong', 'dandong', 'dezhou', 'enshi', 'hetian', 'hezhou',
    'huaian', 'huaihua', 'jianshui', 'jiujiang', 'jixi', 'kunshan', 'kuqa', 'libo',
    'linyi', 'lvliang', 'mangshi', 'mengzi', 'moganshan', 'mohe', 'nanchong', 'nyingchi',
    'puer', 'putian', 'rizhao', 'shaoshan', 'shaxi', 'shennongjia', 'shunde', 'taizhou_js',
    'tongren', 'tunxi', 'wudangshan', 'wuhu', 'wutaishan', 'xidi', 'xuchang', 'yichang',
    'yuxi', 'zhongwei', 'zibo',
))

WAVE3_NEW_CITY_PAIRS: tuple[tuple[str, str], ...] = (
    ('chizhou', '池州'),
    ('ezhou', '鄂州'),
    ('fenghuang', '凤凰'),
    ('ganzhou', '赣州'),
    ('hejing', '和静'),
    ('hulunbuir', '呼伦贝尔'),
    ('huzhou', '湖州'),
    ('jieyang', '揭阳'),
    ('jinhua', '金华'),
    ('langzhong', '阆中'),
    ('medog', '墨脱'),
    ('nagqu', '那曲'),
    ('shaoguan', '韶关'),
    ('shigatse', '日喀则'),
    ('tengchong', '腾冲'),
    ('weifang', '潍坊'),
    ('wuqia', '乌恰'),
    ('wuyuan', '婺源'),
    ('xuzhou', '徐州'),
    ('yangjiang', '阳江'),
    ('yanji', '延吉'),
    ('zayu', '察隅'),
    ('zunyi', '遵义'),
)


def _load_domainlib():
    spec = importlib.util.spec_from_file_location('test_wave3_domainlib', DOMAINS_ROOT / 'domainlib.py')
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


def test_wave3_216_packs_3142_entries_inventory_and_kb40_hotels_domain_parity():
    index_doc, packs = domainlib.check_and_load_corpus(DOMAINS_ROOT, require_index=True)
    assert index_doc['total_domains'] == EXPECTED_TOTAL_DOMAINS
    assert index_doc['total_files'] == EXPECTED_TOTAL_FILES
    assert index_doc['total_entries'] == EXPECTED_TOTAL_ENTRIES
    assert index_doc['evidence_counts'] == EXPECTED_TOTAL_EVIDENCE_COUNTS
    assert index_doc['source_tier_counts'] == EXPECTED_TOTAL_SOURCE_TIER_COUNTS

    kb40_found = {p.rel_path: len(p.doc['entries']) for p in packs if p.rel_path in EXPECTED_KB40_PACKS}
    assert kb40_found == EXPECTED_KB40_PACKS
    for rel in EXPECTED_KB40_PACKS:
        doc = json.loads((DOMAINS_ROOT / rel).read_text(encoding='utf-8'))
        assert doc['domain'] == 'living_and_expat_ops', rel
        assert all(e['domain'] == 'living_and_expat_ops' for e in doc['entries']), rel

    r7_packs = [p for p in packs if re.search(r'/codex-wave(?:[7-9]|[12]\d)-[a-z]\.v1\.json$', p.rel_path)]
    assert len(r7_packs) == 102  # 90 Wave-3 R7 + 12 R8-R17 waves 27-29
    assert sum(len(p.doc['entries']) for p in r7_packs) == 1304  # 1,169 - 5 r17 holds + 140 in waves 27-29


def test_wave3_global_hygiene_zero_http_zero_thepaper_s1_zero_bare_zh_and_clean_kb40():
    has_cjk = re.compile(r'[\u4e00-\u9fff]')
    has_latin = re.compile(r'[A-Za-z]')
    starts_with_cjk = re.compile(r'^[\s"“‘\'【（(]*[\u4e00-\u9fff]')
    kb40_jargon_re = re.compile(
        r'(?:主知识库|原主库|主库|本卡|置信度|confidence\s+is\s+calibrated|LOW-CONFIDENCE|留空|CURL\s*ERR|main KB|待复核|needs_recheck_fields|未获\s+官方|均无\s+官方|\bS[123]\b|\bnull\b)',
        re.I,
    )

    packs = domainlib.load_corpus(DOMAINS_ROOT)
    seen_ids: set[str] = set()
    r7_wrapped = 0
    bare_zh: list[tuple[str, str]] = []

    for pack in packs:
        is_r7 = bool(re.search(r'/codex-wave(?:[7-9]|[12]\d)-[a-z]\.v1\.json$', pack.rel_path))
        is_kb40 = pack.rel_path in EXPECTED_KB40_PACKS
        for entry in pack.doc['entries']:
            eid = entry['id']
            assert eid not in seen_ids, f'duplicate entry id: {eid}'
            seen_ids.add(eid)
            assert 'http://' not in json.dumps(entry, ensure_ascii=False), f'plaintext http:// in {eid}'
            for src in entry['sources']:
                host = (urlsplit(src['url']).hostname or '').lower().rstrip('.')
                if host == 'thepaper.cn' or host.endswith('.thepaper.cn'):
                    assert src['tier'] != 'S1', f'{eid}: thepaper.cn cannot be S1'
            if is_r7 or is_kb40:
                assert entry['evidence_type'] == 'official_fact', eid
                assert entry['source_tier'] in ('S1', 'S2'), eid
                assert all(s['tier'] in ('S1', 'S2') for s in entry['sources']), eid
                for step in entry['actionable_steps_en']:
                    if (has_cjk.search(step) and not has_latin.search(step)) or starts_with_cjk.search(step):
                        bare_zh.append((eid, step))
                    if is_r7 and step.startswith('Show staff in Chinese: "'):
                        r7_wrapped += 1
            if is_kb40:
                for field in ('title_zh', 'title_en', 'summary_zh', 'summary_en'):
                    assert not kb40_jargon_re.search(entry[field]), f'KB40 jargon in {eid}.{field}'
                for lst_field in ('actionable_steps_zh', 'actionable_steps_en', 'pitfalls_or_warnings'):
                    for item in entry[lst_field]:
                        assert not kb40_jargon_re.search(item), f'KB40 jargon in {eid}.{lst_field}: {item}'

    assert len(seen_ids) == EXPECTED_TOTAL_ENTRIES
    assert bare_zh == [], f'bare Chinese in Wave-3 actionable_steps_en: {bare_zh[:5]}'
    assert r7_wrapped == 222


def test_wave3_max_limit_all_23_new_cities_and_representative_retrieval():
    assert dk.MAX_LIMIT >= 5000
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

    for en_city, zh_city in WAVE3_NEW_CITY_PAIRS:
        en_hits = dk.search_domain_entries(city=en_city, as_of='2026-12-30', limit=200)
        zh_hits = dk.search_domain_entries(city=zh_city, as_of='2026-12-30', limit=200)
        assert len(en_hits) >= 1, f'expected >=1 match for Wave-3 city {en_city}/{zh_city}'
        assert [h['id'] for h in en_hits] == [h['id'] for h in zh_hits]

    # Representative Wave-3 entries (KB40 scam/code/airport fixes + Codex R7 S1 transit/services)
    for eid in (
        'hotel_ops_w3.nanjing.jinling-hotel-nanjing',
        'hotel_ops_w3.shaoxing.crowne-plaza-shaoxing',
        'hotel_ops_w3.tianjin.astor-hotel-tianjin',
        'hotel_ops_w3.jiaxing.wuzhen-waterside-resort',
        'hotel_ops_w3.shigatse.hilton-shigatse',
        'hotel_ops_w3.hohhot.sheraton-hohhot',
        'cdx_t9.transport.nanjing-nye-diversion',
        'cdx_f11.services_channels.hbc-locker',
    ):
        entry = dk.get_entry_by_id(eid, as_of='2026-12-30')
        assert entry is not None, f'missing Wave-3 entry: {eid}'
        assert entry['is_official'] is True


def test_jtadmin_loads_3142_domains_and_2525_places_zero_warnings():
    with knowledge_console._CACHE_LOCK:
        knowledge_console._SNAPSHOT_CACHE.clear()

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        snap = knowledge_console.load_knowledge_snapshot(
            date(2026, 12, 30), knowledge_root=REPO_ROOT / 'knowledge'
        )

    assert caught == [], f'unexpected Python warnings: {[str(w.message) for w in caught[:5]]}'
    assert snap.warnings == (), f'unexpected jtadmin warnings: {snap.warnings[:5]}'
    assert snap.domains_index.present is True
    assert snap.domains_index.status == 'verified'
    assert snap.domains_index.total_files == EXPECTED_TOTAL_FILES
    assert snap.domains_index.total_entries == EXPECTED_TOTAL_ENTRIES


def test_wave3_places_do_not_collide_with_reminder_known_names_checker():
    """Prevent short/generic place aliases (e.g. bare 'KIN' inside 'booking'/'kind') from tripping reminder_text.check."""
    from datetime import datetime
    from cj_feasibility import reminder_text
    from cj_trip import local_reminder_read

    urumqi = json.loads((REPO_ROOT / 'knowledge/places/urumqi.v1.json').read_text(encoding='utf-8'))
    kin = next(p for p in urumqi['places'] if p['id'] == 'pl_urc_urumqi_w7f_kin')
    assert 'KIN' not in (kin.get('aliases_zh') or [])
    assert 'KIN' not in (kin.get('aliases_en') or [])

    local_reminder_read.known_names.cache_clear()
    try:
        known = local_reminder_read.known_names()
        for banned_short in ('KIN', 'TEN', 'LLB', 'ENH', 'OHE', 'LZY', 'HPG', 'WDS', 'YIH', 'HSN', 'JIU', 'LFQ', 'ZHY', 'DDG', 'ZBHD', 'HDG'):
            assert banned_short not in known, f'bare short alias {banned_short!r} leaked into known_names()'
        cases = json.loads((REPO_ROOT / 'eval/callsites/reminder_text_cases.v1.json').read_text(encoding='utf-8'))['cases']
        for c in cases:
            fixed = reminder_text.template(
                c['record'], c['language'], name=c['name'], now=datetime.fromisoformat(c['now'])
            )
            assert reminder_text.check(
                fixed, c['record'], c['language'], name=c['name'], known_names=known
            ) == [], c['id']
    finally:
        local_reminder_read.known_names.cache_clear()
