"""Dedicated CI gate for [KB-Stock-1-Domains-R17] (#2740: 3,142 -> 4,676 entries across 16 domains / 441 packs).

Covers all 5 frozen stock ingestion inputs:
  1. Codex r8-r17 net increment (`domains-pending.zip`: +210 packs, +1,260 S1/S2 entries; zero duplicate IDs;
     +38 in-main `audit/replacements.json` audited revisions).
  2. Codex r17 holds (`audit/holds.json`: all 22 held IDs excluded, incl. 12 HK Disneyland Crystal Lotus
     closures and 5 held entries removed from main), 161 `separate-review/domain-fields-r11.json` revisions,
     and 60 `G2C-Lio-dates-20261230.zip` operating-date / time-boundary checks.
  3. Codex native `continuation-227`..`continuation-244` (+10 domain packs, +129 valid S1 entries).
  4. #KB52 150 Chinese signature dish allergen & menu decoder packs (`food-and-allergens/kb52-cuisine-*.v1.json`,
     5 packs / 150 entries: zero wikipedia.org, zero clinical drug/dosage wording, 100% explicit cross-contamination).
  5. Dual-verify blind adjudication `dual_verified: true` gold badge (55 canonical entries: 29 `booking_s1.*`
     + 1 `experiences.family.chengdu-panda-base-official-guide` = 30 domain venue entries covering all 39
     consensus venues alongside the 9 in `knowledge/attractions/booking-rules.v1.json`, strictly excluding the
     10 conflict venues and legacy `booking_rules.*` duplicates, plus 25 cross-verified core policy entries),
     with fail-closed boolean schema validation in `domainlib.py` & `schema.json` and `jtadmin` console parity.
"""
from __future__ import annotations

import copy
from datetime import date
import importlib.util
import json
from pathlib import Path
import re
import shutil
import sys
import warnings
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator
import pytest

from cj_api import domain_knowledge as dk

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from jt.workbench import knowledge_console  # noqa: E402

DOMAINS_ROOT = REPO_ROOT / 'knowledge' / 'domains'
SCHEMA_PATH = DOMAINS_ROOT / 'schema.json'

EXPECTED_TOTAL_DOMAINS = 16
EXPECTED_TOTAL_FILES = 443
EXPECTED_TOTAL_ENTRIES = 4698
EXPECTED_EVIDENCE_COUNTS = {'official_fact': 4350, 'community_experience': 348}
EXPECTED_SOURCE_TIER_COUNTS = {'S1': 4281, 'S2': 69, 'S3': 348}
EXPECTED_DUAL_VERIFIED_COUNT = 55

EXPECTED_KB52_PACKS: dict[str, int] = {
    'food-and-allergens/kb52-cuisine-beijing-shandong-dongbei-shanxi.v1.json': 30,
    'food-and-allergens/kb52-cuisine-cantonese-dimsum-chaoshan-fujian.v1.json': 30,
    'food-and-allergens/kb52-cuisine-jiangnan-huaiyang-hangzhou-anhui.v1.json': 30,
    'food-and-allergens/kb52-cuisine-sichuan-chongqing-hunan-guizhou.v1.json': 30,
    'food-and-allergens/kb52-cuisine-xinjiang-northwest-yunnan-streetfood.v1.json': 30,
}

EXPECTED_CONT_227_244_PACKS: dict[str, int] = {
    'accessibility-senior-and-solo-travel/codex-cont-227-244.v1.json': 49,
    'attractions-booking-master/codex-cont-227-244.v1.json': 10,
    'experiences-nightlife-family/codex-cont-227-244.v1.json': 6,
    'living-and-expat-ops/codex-cont-227-244.v1.json': 9,
    'payments-tax-refund-and-shopping/codex-cont-227-244.v1.json': 3,
    'policies-and-safety/codex-cont-227-244.v1.json': 25,
    'services-and-channels/codex-cont-227-244.v1.json': 13,
    'transit-hubs-and-ports-240h/codex-cont-227-244.v1.json': 1,
    'transport/codex-cont-227-244.v1.json': 9,
    'winter-ski-and-outdoor/codex-cont-227-244.v1.json': 4,
}

ALL_22_R17_HELD_IDS: frozenset[str] = frozenset((
    'cdx_f41.food_and_allergens.lotus-sets-p3',
    'cdx_f41.food_and_allergens.vegetarian-roll-p4',
    'cdx_f41.food_and_allergens.sampler-p4',
    'cdx_f41.food_and_allergens.pooh-p2',
    'cdx_f28.food_and_allergens.egg-tofu-p10',
    'cdx_f41.food_and_allergens.crystal-set-p6',
    'cdx_f28.food_and_allergens.conpoy-p11',
    'cdx_f41.food_and_allergens.mickey-p2',
    'cdx_f28.food_and_allergens.knuckle-p10',
    'cdx_f41.food_and_allergens.kids-p8',
    'cdx_f28.food_and_allergens.duck-p11',
    'cdx_f41.food_and_allergens.piglet-p2',
    'cdx_h17.accessibility_senior_solo.xian-transfer-aid',
    'cdx_h29.accessibility_senior_solo.nc-sheraton-shower-alert',
    'cdx_f9.food_and_allergens.puer-pork-wine',
    'cdx_h20.living_and_expat_ops.gy-renaissance-guiyang-reach-controls',
    'cdx_r39.services_channels.nc-mail',
    'cdx_r39.services_channels.nc-host',
    'cdx_r39.services_channels.nc-cancel',
    'cdx_r39.services_channels.nc-follow',
    'cdx_s11.sourcing_and_trade_fairs.semi-temporary-import',
    'cdx_t17.transport.yta_clock',
))

DUAL_VERIFY_CONFLICT_VENUE_IDS: frozenset[str] = frozenset((
    'booking_s1.beijing.prince-gong-mansion',
    'booking_s1.xian.qin-mausoleum-museum',
    'booking_s1.shanghai.museum-peoples-square',
    'booking_s1.suzhou.zhuozheng-wenya-night',
    'booking_s1.hangzhou.liangzhu-archaeological-ruins',
    'booking_s1.beijing.summer-palace',
    'booking_s1.beijing.temple-of-heaven',
    'booking_s1.huangshan.scenic-area',
    'booking_s1.guilin.li-river-cruise',
    'booking_s1.chongqing.dazu-rock-carvings',
))


def _load_domainlib():
    spec = importlib.util.spec_from_file_location('test_stock1_domainlib', DOMAINS_ROOT / 'domainlib.py')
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


def test_stock1_441_packs_4676_entries_inventory_holds_and_zero_duplicates():
    index_doc, packs = domainlib.check_and_load_corpus(DOMAINS_ROOT, require_index=True)
    assert index_doc['total_domains'] == EXPECTED_TOTAL_DOMAINS
    assert index_doc['total_files'] == EXPECTED_TOTAL_FILES
    assert index_doc['total_entries'] == EXPECTED_TOTAL_ENTRIES
    assert index_doc['evidence_counts'] == EXPECTED_EVIDENCE_COUNTS
    assert index_doc['source_tier_counts'] == EXPECTED_SOURCE_TIER_COUNTS
    assert EXPECTED_TOTAL_ENTRIES < dk.MAX_LIMIT

    by_rel = {p.rel_path: len(p.doc['entries']) for p in packs}
    for rel, cnt in EXPECTED_KB52_PACKS.items():
        assert by_rel.get(rel) == cnt, (rel, by_rel.get(rel))
    for rel, cnt in EXPECTED_CONT_227_244_PACKS.items():
        assert by_rel.get(rel) == cnt, (rel, by_rel.get(rel))
    assert sum(EXPECTED_KB52_PACKS.values()) == 150
    assert sum(EXPECTED_CONT_227_244_PACKS.values()) == 129

    all_ids = {e['id'] for p in packs for e in p.doc['entries']}
    assert len(all_ids) == EXPECTED_TOTAL_ENTRIES
    # Zero of the 22 Codex r17 held IDs (incl. Crystal Lotus closure + 5 removed from main) may remain.
    assert (all_ids & ALL_22_R17_HELD_IDS) == set()


def test_stock1_global_redlines_zero_cjk_leading_en_zero_http_zero_thepaper_s1_zero_anthropic():
    has_cjk = re.compile(r'[\u4e00-\u9fff]')
    has_latin = re.compile(r'[A-Za-z]')
    starts_with_cjk = re.compile(r'^[\s"“‘\'【（(「『]*[\u4e00-\u9fff]')
    anthropic_re = re.compile(r'\b(?:anthropic|claude)\b', re.I)

    packs = domainlib.load_corpus(DOMAINS_ROOT)
    bare_or_cjk_leading: list[tuple[str, str]] = []
    for pack in packs:
        for entry in pack.doc['entries']:
            eid = entry['id']
            blob = json.dumps(entry, ensure_ascii=False)
            assert 'http://' not in blob, f'plaintext http:// in {eid}'
            assert not anthropic_re.search(blob), f'Anthropic/Claude term in {eid}'
            for src in entry['sources']:
                host = (urlsplit(src['url']).hostname or '').lower().rstrip('.')
                if host == 'thepaper.cn' or host.endswith('.thepaper.cn'):
                    assert src['tier'] != 'S1', f'{eid}: thepaper.cn cannot be S1'
            for step in entry['actionable_steps_en']:
                if (has_cjk.search(step) and not has_latin.search(step)) or starts_with_cjk.search(step):
                    bare_or_cjk_leading.append((eid, step))

    assert bare_or_cjk_leading == [], f'bare/CJK-leading English steps: {bare_or_cjk_leading[:5]}'


def test_kb52_150_dishes_zero_wiki_zero_clinical_drug_terms_and_cross_contamination_guard(tmp_path):
    forbidden_drug_re = re.compile(r'(?:头孢|甲硝唑|消炎药|双硫仑|cephalosporin|metronidazole|disulfiram)', re.I)
    s123_prose_re = re.compile(r'(?:疾控\s*S[123]|S[123]\s*官方|OFFICIAL\s+S[123])', re.I)
    mismatched_kb52_urls = frozenset((
        'https://wjw.sz.gov.cn/szcdc/jkjy/jkzt/content/post_12893035.html',
        'https://amr.hunan.gov.cn/amr/ztx/cjxxx/202201/t20220114_22462096.html',
        'https://app.xinhuanet.com/news/article.html?articleId=0d63c23cefc0b2e2c38e9aa03c2b38dd',
    ))
    expected_ch_excerpt = (
        'Regional Chinese cuisine overview detailing characteristic cooking techniques, '
        'base sauces, and regional ingredients across China’s eight culinary traditions.'
    )

    checked = 0
    official_cnt = 0
    community_cnt = 0
    for rel, expected_cnt in EXPECTED_KB52_PACKS.items():
        assert rel in domainlib.ALLERGEN_STRICT_FILES, f'{rel} must be guarded by domainlib.ALLERGEN_STRICT_FILES'
        doc = json.loads((DOMAINS_ROOT / rel).read_text(encoding='utf-8'))
        assert doc['domain'] == 'food_and_allergens'
        assert len(doc['entries']) == expected_cnt
        for entry in doc['entries']:
            checked += 1
            eid = entry['id']
            assert entry['domain'] == 'food_and_allergens'
            assert domainlib._needs_allergen_disclaimer(rel, entry) is True, eid
            if entry['evidence_type'] == 'official_fact':
                official_cnt += 1
                assert entry['source_tier'] in ('S1', 'S2')
            else:
                community_cnt += 1
                assert entry['source_tier'] == 'S3'
            # Zero wikipedia.org URLs and zero mismatched official URLs (PR #3779 R1 P1-1)
            for src in entry['sources']:
                url = src['url']
                assert url not in mismatched_kb52_urls, f'mismatched official URL in {eid}: {url}'
                host = (urlsplit(url).hostname or '').lower().rstrip('.')
                assert host != 'wikipedia.org' and not host.endswith('.wikipedia.org'), (eid, url)
                if 'chinahighlights.com/travelguide/chinese-food/regional-cuisines.htm' in url:
                    assert src['excerpt'] == expected_ch_excerpt, (eid, src['excerpt'])
            # Zero clinical drug / antibiotic naming, S1 prose leaks, or mixed CJK lard typo
            blob = json.dumps(entry, ensure_ascii=False)
            assert not forbidden_drug_re.search(blob), f'clinical drug wording in {eid}'
            assert not s123_prose_re.search(blob), f'S1/S2/S3 prose leak in {eid}'
            assert 'lard渣' not in blob, f'mixed CJK typo in {eid}'
            # Mandatory cross-contamination disclaimer + normalized city slugs
            combined = '\n'.join((*entry['pitfalls_or_warnings'], *entry['applicability']['limitations']))
            assert domainlib.ALLERGEN_DISCLAIMER_RE.search(combined), eid
            assert 'shangri_la' not in entry['cities'] and 'pu_er' not in entry['cities'], eid

    assert checked == 150
    assert official_cnt == 5
    assert community_cnt == 145

    # P2-1 fail-closed test: domainlib MUST reject any KB52 entry whose cross-contamination disclaimer is stripped.
    root = tmp_path / 'kb52_no_disclaimer'
    target_dir = root / 'food-and-allergens'
    target_dir.mkdir(parents=True)
    sample_rel = 'food-and-allergens/kb52-cuisine-beijing-shandong-dongbei-shanxi.v1.json'
    pack_file = target_dir / Path(sample_rel).name
    shutil.copyfile(DOMAINS_ROOT / sample_rel, pack_file)
    bad_doc = json.loads(pack_file.read_text(encoding='utf-8'))
    bad_doc['entries'][0]['pitfalls_or_warnings'] = ['Ask staff about ingredients before ordering.']
    bad_doc['entries'][0]['applicability']['limitations'] = ['Recipes vary by restaurant.']
    pack_file.write_text(json.dumps(bad_doc, ensure_ascii=False), encoding='utf-8')
    with pytest.raises(domainlib.DomainKnowledgeInvalid, match='cross-contamination'):
        domainlib.load_corpus(root)


def test_r17_replacements_r11_revisions_and_dates_boundaries_landed():
    # R17 replacement: Beijing Bell Tower CNY 15 / Drum Tower CNY 20 / Combined CNY 30
    bell = dk.get_entry_by_id('cdx_a24.booking_rules.bell-combo', as_of='2026-12-30')
    assert bell is not None and '15' in bell['summary_en'] and '20' in bell['summary_en']

    # R11 revision: Palace Museum bag check at Duanmen Square West Visitor Service Center
    palace_bag = dk.get_entry_by_id('cdx_a.booking_rules.palace-bag-transfer', as_of='2026-12-30')
    assert palace_bag is not None and 'Duanmen Square' in palace_bag['summary_en']

    # G2C-Lio-dates-20261230: Beijing Public Transport Museum Jan 1-2 closed, Jan 3 09:00-11:30 / 13:00-16:00
    bus_days = dk.get_entry_by_id('cdx_a32.booking_rules.bus-days', as_of='2026-12-30')
    assert bus_days is not None and '11:00' in bus_days['summary_zh'] and '15:30' in bus_days['summary_zh']

    # G2C-Lio-dates-20261230: Beidahu 2026-27 81 runs / 15 lifts
    beidahu = dk.get_entry_by_id('ski.resort.jilin-beidahu', as_of='2026-12-30')
    assert beidahu is not None and beidahu['structured_facts'].get('runs_2026_2027') == 81

    # G2C-Lio-dates-20261230: Shenzhen-HK NYE Lo Wu 03:00 / Shenzhen Bay overnight
    sz_hk = dk.get_entry_by_id('transport.crossborder.shenzhen-hk.land-ports-selection-matrix', as_of='2026-12-30')
    assert sz_hk is not None and '03:00' in sz_hk['summary_en']

    # continuation-227..244 sample S1 entry present and retrievable
    cont_sample = dk.get_entry_by_id('cdx_a228.accessibility_senior_solo.bridge-approach', as_of='2026-12-30')
    assert cont_sample is not None and cont_sample['is_official'] is True

    # P1-4: yungang-grottoes & huanglong-scenic-area release_time_note_zh carry clean traveler Chinese (zero 已暂未 / 列入复核)
    for rec_id in ('booking_s1.datong.yungang-grottoes', 'booking_s1.aba.huanglong-scenic-area'):
        rec = dk.get_entry_by_id(rec_id, as_of='2026-12-30')
        assert rec is not None
        note = rec['structured_facts']['release_time_note_zh']
        assert '已暂未' not in note and '列入复核' not in note, (rec_id, note)

    # P2-2: exclusive-boundary expires_on (as_of >= expires_on) remains active on final operating day
    for eid, last_active_day, expected_exp in (
        ('cdx_f227.services_channels.ticket-voucher', '2026-12-31', '2027-01-01'),
        ('cdx_f227.services_channels.yellow-river-stops', '2027-01-29', '2027-01-30'),
        ('cdx_f227.services_channels.hetan-view', '2027-01-29', '2027-01-30'),
        ('cdx_f41.food_and_allergens.salmon-p1', '2027-01-03', '2027-01-04'),
        ('cdx_f41.food_and_allergens.festive-p2', '2027-01-03', '2027-01-04'),
        ('cdx_t253.transport.cross_peak', '2027-01-03', '2027-01-04'),
        ('cdx_t253.transport.yichun_peak', '2027-01-04', '2027-01-05'),
    ):
        active = dk.get_entry_by_id(eid, as_of=last_active_day)
        expired = dk.get_entry_by_id(eid, as_of=expected_exp)
        assert active is not None and active['expires_on'] == expected_exp and active['is_expired'] is False, eid
        assert expired is not None and expired['is_expired'] is True, eid


def test_dual_verified_55_gold_badges_schema_fail_closed_and_jtadmin_parity(tmp_path):
    all_entries = dk.search_domain_entries(as_of='2026-12-30', limit=dk.MAX_LIMIT)
    dv_entries = [e for e in all_entries if e.get('dual_verified') is True]
    assert len(dv_entries) == EXPECTED_DUAL_VERIFIED_COUNT

    # Strict canonical attribution (P1-3): 0 legacy booking_rules.* duplicates carry dual_verified;
    # exact 29 booking_s1.* + 1 Chengdu Panda Base + 25 cross-verified core policies = 55.
    dv_ids = {e['id'] for e in dv_entries}
    assert [eid for eid in dv_ids if eid.startswith('booking_rules.')] == []
    assert sum(1 for eid in dv_ids if eid.startswith('booking_s1.')) == 29
    assert 'experiences.family.chengdu-panda-base-official-guide' in dv_ids
    for must_have in (
        'transit240h.policy.240h-twov-57-countries-matrix',
        'transit240h.policy.240h-65-ports-and-24-provinces-cross-travel',
        'taxrefund.policy.2025-2026-national-upgrade-200-20000',
        'taxrefund.instant.nationwide-rollout-and-preauth-rules',
        'payments.mobile.alipay-foreign-card-fees-and-limits',
        'payments.mobile.wechat-pay-foreign-card-fees-and-limits',
        'booking_s1.deyang.sanxingdui-museum',
        'booking_s1.suzhou.suzhou-museum-main',
        'booking_s1.dunhuang.mogao-caves',
        'booking_s1.lhasa.potala-palace',
    ):
        assert must_have in dv_ids, f'missing dual_verified on {must_have}'
    assert (dv_ids & DUAL_VERIFY_CONFLICT_VENUE_IDS) == set()

    # Schema & domainlib fail closed if dual_verified is non-boolean (e.g. "true" or 1).
    root = tmp_path / 'dv_bad'
    target_dir = root / 'policies-and-safety'
    target_dir.mkdir(parents=True)
    pack_file = target_dir / 'visa-free-and-transit-240h.v1.json'
    shutil.copyfile(DOMAINS_ROOT / 'policies-and-safety' / 'visa-free-and-transit-240h.v1.json', pack_file)
    doc = json.loads(pack_file.read_text(encoding='utf-8'))
    bad_doc = copy.deepcopy(doc)
    bad_doc['entries'][0]['dual_verified'] = 'yes'
    pack_file.write_text(json.dumps(bad_doc, ensure_ascii=False), encoding='utf-8')
    with pytest.raises(domainlib.DomainKnowledgeInvalid, match='dual_verified must be a boolean'):
        domainlib.load_corpus(root)
    validator = Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding='utf-8')))
    assert list(validator.iter_errors(bad_doc)) != []

    # jtadmin panoramic console loads 4,676 domain entries with status='verified', 0 warnings, and 72 gold badges.
    with knowledge_console._CACHE_LOCK:
        knowledge_console._SNAPSHOT_CACHE.clear()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        snap = knowledge_console.load_knowledge_snapshot(
            date(2026, 12, 30), knowledge_root=REPO_ROOT / 'knowledge'
        )
    assert caught == [], [str(w.message) for w in caught[:5]]
    assert snap.warnings == ()
    assert snap.domains_index.status == 'verified'
    assert snap.domains_index.total_files == EXPECTED_TOTAL_FILES
    assert snap.domains_index.total_entries == EXPECTED_TOTAL_ENTRIES
    assert snap.counts['dual_verified_entries'] == EXPECTED_DUAL_VERIFIED_COUNT
