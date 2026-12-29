"""Comprehensive CI gate for the 8 ingested China vertical domain knowledge packs (394 entries),
`knowledge/domains/domainlib.py`, `backend/cj_api/domain_knowledge.py`, and HK container packaging."""
from __future__ import annotations

import copy
from datetime import date
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys

from jsonschema import Draft202012Validator
import pytest

from cj_api import domain_knowledge as dk

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from deploy.build import exported, source_context  # noqa: E402
DOMAINS_ROOT = REPO_ROOT / 'knowledge' / 'domains'
SCHEMA_PATH = DOMAINS_ROOT / 'schema.json'
INDEX_PATH = DOMAINS_ROOT / 'index.v1.json'
DOCKERFILE_PATH = REPO_ROOT / 'deploy' / 'Dockerfile'

EXPECTED_DOMAIN_COUNTS = {
    'policies-and-safety': 57,
    'transport': 52,
    'services-and-channels': 48,
    'community-and-pitfalls': 48,
    'corridors-and-decisions': 48,
    'food-and-allergens': 54,
    'care-and-wellness': 45,
    'events-cruise-gba': 42,
}
EXPECTED_TOTAL_FILES = 31
EXPECTED_TOTAL_ENTRIES = 394


def _load_domainlib():
    spec = importlib.util.spec_from_file_location('test_domainlib', DOMAINS_ROOT / 'domainlib.py')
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


def _copy_single_domain_fixture(tmp_path: Path, domain_dir: str, filename: str) -> tuple[Path, Path]:
    """Create a minimal valid domain KB root with one copied pack + fresh index.v1.json."""
    root = tmp_path / 'domains'
    target_dir = root / domain_dir
    target_dir.mkdir(parents=True, exist_ok=True)
    target_file = target_dir / filename
    shutil.copyfile(DOMAINS_ROOT / domain_dir / filename, target_file)
    domainlib.write_index(root)
    return root, target_file


# ---------------------------------------------------------------------------
# 1. Corpus completeness, JSON Schema compliance, and deterministic index drift
# ---------------------------------------------------------------------------

def test_all_8_domains_394_entries_pass_domainlib_and_index_zero_drift():
    index_doc = domainlib.check_corpus(DOMAINS_ROOT, require_index=True)
    assert index_doc['total_domains'] == 8
    assert index_doc['total_files'] == EXPECTED_TOTAL_FILES
    assert index_doc['total_entries'] == EXPECTED_TOTAL_ENTRIES
    assert index_doc['evidence_counts'] == {'official_fact': 255, 'community_experience': 139}
    assert index_doc['source_tier_counts'] == {'S1': 233, 'S2': 22, 'S3': 139}

    actual_counts = {d['domain_dir']: d['entry_count'] for d in index_doc['domains']}
    assert actual_counts == EXPECTED_DOMAIN_COUNTS

    # Zero REPORT.md files or unfinished Batch 3 domains in knowledge/domains/.
    assert list(DOMAINS_ROOT.rglob('REPORT.md')) == []
    subdirs = sorted(p.name for p in DOMAINS_ROOT.iterdir() if p.is_dir() and p.name != '__pycache__')
    assert subdirs == sorted(EXPECTED_DOMAIN_COUNTS.keys())

    # CLI `--check` runs with zero external dependencies and exits 0.
    proc = subprocess.run(
        [sys.executable, '-B', str(DOMAINS_ROOT / 'domainlib.py'), '--check'],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    cli_summary = json.loads(proc.stdout)
    assert cli_summary['status'] == 'PASS'
    assert cli_summary['total_entries'] == EXPECTED_TOTAL_ENTRIES
    assert cli_summary['corpus_sha256'] == index_doc['corpus_sha256']


def test_all_31_packs_validate_against_formal_json_schema():
    schema = json.loads(SCHEMA_PATH.read_text(encoding='utf-8'))
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)

    pack_paths = sorted(DOMAINS_ROOT.glob('*/*.v1.json'))
    assert len(pack_paths) == EXPECTED_TOTAL_FILES
    for path in pack_paths:
        doc = json.loads(path.read_text(encoding='utf-8'))
        errs = list(validator.iter_errors(doc))
        assert errs == [], f'{path.relative_to(DOMAINS_ROOT)}: {[e.message for e in errs[:5]]}'


def test_index_drift_or_missing_index_fails_closed(tmp_path):
    root, pack_file = _copy_single_domain_fixture(
        tmp_path, 'policies-and-safety', 'visa-free-and-transit-240h.v1.json'
    )
    assert domainlib.check_corpus(root, require_index=True)['total_files'] == 1

    # Tamper with index digest -> must fail closed in both domainlib and domain_knowledge.
    idx_path = root / 'index.v1.json'
    original_idx = idx_path.read_text(encoding='utf-8')
    idx_path.write_text(original_idx.replace('2026-12-29', '2026-12-28', 1), encoding='utf-8')
    with pytest.raises(domainlib.DomainKnowledgeInvalid, match='out of date'):
        domainlib.check_corpus(root, require_index=True)
    with pytest.raises(dk.DomainKnowledgeError, match='out of date'):
        dk.load_domain_kb(root=root)

    # Restore index, then delete index -> fail closed.
    idx_path.unlink()
    with pytest.raises(domainlib.DomainKnowledgeInvalid, match='missing deterministic index'):
        domainlib.check_corpus(root, require_index=True)
    with pytest.raises(dk.DomainKnowledgeError, match='missing deterministic index'):
        dk.load_domain_kb(root=root)

    # Restore index, then mutate pack bytes without regenerating index -> drift detected.
    idx_path.write_text(original_idx, encoding='utf-8')
    pack_file.write_text(pack_file.read_text(encoding='utf-8') + '\n', encoding='utf-8')
    with pytest.raises(domainlib.DomainKnowledgeInvalid, match='out of date'):
        domainlib.check_corpus(root, require_index=True)


# ---------------------------------------------------------------------------
# 2. Uniqueness, evidence stratification (zero S3 escalation), HTTPS URLs, dates
# ---------------------------------------------------------------------------

def test_corpus_invariants_zero_id_collision_no_s3_escalation_and_100pct_https():
    packs = domainlib.load_corpus(DOMAINS_ROOT)
    seen_ids: set[str] = set()
    seen_pack_ids: set[str] = set()
    total_urls = 0

    for pack in packs:
        assert pack.pack_id not in seen_pack_ids
        seen_pack_ids.add(pack.pack_id)
        for entry in pack.doc['entries']:
            eid = entry['id']
            assert eid not in seen_ids, f'duplicate entry id: {eid}'
            seen_ids.add(eid)
            assert entry['evidence_type'] in ('official_fact', 'community_experience')
            assert entry['source_tier'] in ('S1', 'S2', 'S3')
            if entry['evidence_type'] == 'official_fact':
                assert entry['source_tier'] in ('S1', 'S2'), eid
                assert any(s['tier'] in ('S1', 'S2') for s in entry['sources']), eid
            assert date.fromisoformat(entry['expires_on']) > date.fromisoformat(entry['checked_on'])
            for src in entry['sources']:
                total_urls += 1
                assert src['url'].startswith('https://'), src['url']

    assert len(seen_ids) == EXPECTED_TOTAL_ENTRIES
    assert len(seen_pack_ids) == EXPECTED_TOTAL_FILES
    assert total_urls >= 1000


def test_s3_escalation_and_unverified_lead_are_rejected_by_domainlib_and_schema(tmp_path):
    root, pack_file = _copy_single_domain_fixture(
        tmp_path, 'transport', 'airports-tier1-hubs.v1.json'
    )
    base_doc = json.loads(pack_file.read_text(encoding='utf-8'))
    schema = json.loads(SCHEMA_PATH.read_text(encoding='utf-8'))
    validator = Draft202012Validator(schema)

    # Case A: official_fact with source_tier = S3
    doc_a = copy.deepcopy(base_doc)
    doc_a['entries'][0]['evidence_type'] = 'official_fact'
    doc_a['entries'][0]['source_tier'] = 'S3'
    pack_file.write_text(json.dumps(doc_a, ensure_ascii=False), encoding='utf-8')
    with pytest.raises(domainlib.DomainKnowledgeInvalid, match='S3 escalation forbidden'):
        domainlib.load_corpus(root)
    assert list(validator.iter_errors(doc_a)) != []

    # Case B: official_fact with source_tier = S1, but ALL sources[].tier downgraded to S3
    doc_b = copy.deepcopy(base_doc)
    doc_b['entries'][0]['evidence_type'] = 'official_fact'
    doc_b['entries'][0]['source_tier'] = 'S1'
    for src in doc_b['entries'][0]['sources']:
        src['tier'] = 'S3'
    pack_file.write_text(json.dumps(doc_b, ensure_ascii=False), encoding='utf-8')
    with pytest.raises(domainlib.DomainKnowledgeInvalid, match='S3 escalation forbidden'):
        domainlib.load_corpus(root)
    assert list(validator.iter_errors(doc_b)) != []

    # Case C: unverified_lead must never enter production domain KB
    doc_c = copy.deepcopy(base_doc)
    doc_c['entries'][0]['evidence_type'] = 'unverified_lead'
    pack_file.write_text(json.dumps(doc_c, ensure_ascii=False), encoding='utf-8')
    with pytest.raises(domainlib.DomainKnowledgeInvalid, match='evidence_type'):
        domainlib.load_corpus(root)
    assert list(validator.iter_errors(doc_c)) != []


@pytest.mark.parametrize(
    'mutation,error_match',
    [
        (lambda doc: doc['entries'][0]['sources'][0].update(url='http://www.nia.gov.cn/policy'), 'https://'),
        (
            lambda doc: doc['entries'][0]['sources'][0].update(url='https://www.google.com/search?q=china+visa'),
            'search-result',
        ),
        (lambda doc: doc['entries'][0]['sources'][0].update(url='https://example.com/fake-page'), 'placeholder'),
        (lambda doc: doc['entries'][0].update(checked_on='2026-02-30'), 'valid calendar date'),
        (lambda doc: doc['entries'][0].update(expires_on='2026-12-29'), 'strictly after checked_on'),
        (lambda doc: doc['entries'].append(copy.deepcopy(doc['entries'][0])), 'duplicate entry id'),
    ],
)
def test_domainlib_rejects_bad_urls_dates_and_duplicate_ids(tmp_path, mutation, error_match):
    root, pack_file = _copy_single_domain_fixture(
        tmp_path, 'policies-and-safety', 'visa-free-and-transit-240h.v1.json'
    )
    doc = json.loads(pack_file.read_text(encoding='utf-8'))
    mutation(doc)
    pack_file.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
    with pytest.raises(domainlib.DomainKnowledgeInvalid, match=error_match):
        domainlib.load_corpus(root)


def test_duplicate_json_key_in_pack_is_rejected(tmp_path):
    root, pack_file = _copy_single_domain_fixture(
        tmp_path, 'policies-and-safety', 'visa-free-and-transit-240h.v1.json'
    )
    raw = pack_file.read_text(encoding='utf-8')
    pack_file.write_text(raw.replace('{', '{"version": 1, ', 1), encoding='utf-8')
    with pytest.raises(domainlib.DomainKnowledgeInvalid, match='duplicate JSON key'):
        domainlib.load_corpus(root)


# ---------------------------------------------------------------------------
# 3. Compliance redlines, allergen disclaimers, and medical non-clinical bounds
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    'prohibited_text,rule_name',
    [
        ('Install ExpressVPN before landing in Shanghai.', 'vpn_circumvention'),
        ('建议使用翻墙梯子或 shadowsocks 访问海外网站。', 'vpn_circumvention'),
        ('推荐去三元里买高仿名牌包或A货市场逛逛。', 'counterfeit_promotion'),
        ('Where to buy superfake and replica luxury watches in Shenzhen.', 'counterfeit_promotion'),
        ('发烧时建议服用阿莫西林，每日口服500mg。', 'clinical_prescription_redline'),
        ('Take 500 mg amoxicillin twice daily and stop taking your medication.', 'clinical_prescription_redline'),
        ('通过地下钱庄或黑市换汇可节省手续费。', 'illegal_financial_or_gambling'),
    ],
)
def test_compliance_redlines_reject_vpn_counterfeit_clinical_rx_and_illegal_terms(
    tmp_path, prohibited_text, rule_name
):
    root, pack_file = _copy_single_domain_fixture(
        tmp_path, 'services-and-channels', 'connectivity-esim-sim-and-plus86.v1.json'
    )
    doc = json.loads(pack_file.read_text(encoding='utf-8'))
    doc['entries'][0]['summary_en'] = prohibited_text
    pack_file.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
    with pytest.raises(domainlib.DomainKnowledgeInvalid, match=rule_name):
        domainlib.load_corpus(root)


def test_allergen_entries_carry_safety_disclaimers_and_reject_stripped_disclaimers(tmp_path):
    # Verify real allergen matrix + vegetarian/vegan packs (28 entries) carry explicit disclaimers.
    for rel in (
        'food-and-allergens/regional-cuisine-allergen-matrix.v1.json',
        'food-and-allergens/vegetarian-vegan-buddhist-dining.v1.json',
    ):
        doc = json.loads((DOMAINS_ROOT / rel).read_text(encoding='utf-8'))
        for entry in doc['entries']:
            combined = '\n'.join((*entry['pitfalls_or_warnings'], *entry['applicability']['limitations']))
            assert domainlib.ALLERGEN_DISCLAIMER_RE.search(combined), entry['id']

    # Stripping the cross-contamination disclaimer from a copy must fail closed.
    root, pack_file = _copy_single_domain_fixture(
        tmp_path, 'food-and-allergens', 'regional-cuisine-allergen-matrix.v1.json'
    )
    doc = json.loads(pack_file.read_text(encoding='utf-8'))
    doc['entries'][0]['pitfalls_or_warnings'] = ['General restaurant tip only.']
    doc['entries'][0]['applicability']['limitations'] = ['General note only.']
    pack_file.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
    with pytest.raises(domainlib.DomainKnowledgeInvalid, match='allergen entry missing mandatory'):
        domainlib.load_corpus(root)


def test_care_and_wellness_nonclinical_and_neutrality_redlines(tmp_path):
    # All 45 entries in care-and-wellness must declare compliance_boundary; all 12 public hospital
    # IMC entries must enforce ADR-0018 official_only=True and partner_links=False.
    care_packs = [p for p in domainlib.load_corpus(DOMAINS_ROOT) if p.domain_dir == 'care-and-wellness']
    assert sum(len(p.doc['entries']) for p in care_packs) == 45
    imc_count = 0
    for pack in care_packs:
        for entry in pack.doc['entries']:
            sf = entry['structured_facts']
            assert isinstance(sf.get('compliance_boundary'), str) and sf['compliance_boundary'].strip()
            if pack.rel_path == 'care-and-wellness/public-international-medical-depts.v1.json':
                imc_count += 1
                assert sf['official_only'] is True
                assert sf['partner_links'] is False
    assert imc_count == 12

    # Mutating partner_links=True or removing compliance_boundary fails closed.
    root, pack_file = _copy_single_domain_fixture(
        tmp_path, 'care-and-wellness', 'public-international-medical-depts.v1.json'
    )
    doc = json.loads(pack_file.read_text(encoding='utf-8'))
    doc['entries'][0]['structured_facts']['partner_links'] = True
    pack_file.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
    with pytest.raises(domainlib.DomainKnowledgeInvalid, match='official_only=true and partner_links=false'):
        domainlib.load_corpus(root)

    doc['entries'][0]['structured_facts']['partner_links'] = False
    del doc['entries'][0]['structured_facts']['compliance_boundary']
    pack_file.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
    with pytest.raises(domainlib.DomainKnowledgeInvalid, match='compliance_boundary'):
        domainlib.load_corpus(root)


# ---------------------------------------------------------------------------
# 4. Backend read-only retrieval module (`backend/cj_api/domain_knowledge.py`)
# ---------------------------------------------------------------------------

def test_load_list_and_get_entry_by_id_are_cached_and_immutable():
    kb1 = dk.load_domain_kb()
    kb2 = dk.load_domain_kb()
    assert kb1 is kb2
    assert len(kb1.entries) == EXPECTED_TOTAL_ENTRIES
    assert len(kb1.entries_by_id) == EXPECTED_TOTAL_ENTRIES

    domains = dk.list_domains()
    assert len(domains) == 8
    assert {d['domain_dir']: d['entry_count'] for d in domains} == EXPECTED_DOMAIN_COUNTS

    # get_entry_by_id returns an independent copy with clear provenance & expiry metadata.
    entry = dk.get_entry_by_id('care.hospital.beijing-pumch-ims', as_of='2026-12-29')
    assert entry is not None
    assert entry['evidence_level'] == 'official_fact'
    assert entry['is_official'] is True
    assert entry['is_expired'] is False
    assert entry['as_of'] == '2026-12-29'
    assert isinstance(entry['needs_recheck_fields'], list)
    assert entry['domain_dir'] == 'care-and-wellness'

    # Mutating returned dict never mutates cached KB.
    entry['title_en'] = 'MUTATED'
    entry_again = dk.get_entry_by_id('care.hospital.beijing-pumch-ims', as_of='2026-12-29')
    assert entry_again is not None and entry_again['title_en'] != 'MUTATED'

    # Missing valid slug returns None; invalid ID type/blank fails closed.
    assert dk.get_entry_by_id('nonexistent.domain.item') is None
    with pytest.raises(dk.DomainKnowledgeError):
        dk.get_entry_by_id('   ')
    with pytest.raises(dk.DomainKnowledgeError):
        dk.get_entry_by_id(None)  # type: ignore[arg-type]


def test_bilingual_search_chinese_and_english_queries():
    # English query
    en_hits = dk.search_domain_entries(query='240-hour transit visa', as_of='2026-12-29', limit=10)
    assert len(en_hits) >= 1
    assert any('240' in (h['title_en'] + h['summary_en']) for h in en_hits[:3])

    # Chinese query (airport late-night / transfer)
    zh_hits = dk.search_domain_entries(query='浦东机场', as_of='2026-12-29', limit=10)
    assert len(zh_hits) >= 1
    assert any('pvg' in h['id'] or '浦东' in h['title_zh'] for h in zh_hits[:3])

    # Chinese allergen query
    allergen_hits = dk.search_domain_entries(query='花生过敏', as_of='2026-12-29', limit=10)
    assert len(allergen_hits) >= 1
    assert any('peanut' in h['id'] or '花生' in h['title_zh'] for h in allergen_hits[:5])

    # Chinese medical navigation query
    med_hits = dk.search_domain_entries(query='北京协和国际', domain='care-and-wellness', as_of='2026-12-29')
    assert len(med_hits) >= 1
    assert med_hits[0]['id'] == 'care.hospital.beijing-pumch-ims'
    assert med_hits[0]['evidence_level'] == 'official_fact'


def test_domain_city_region_and_tags_filtering():
    # Domain directory slug vs domain code
    care_by_dir = dk.search_domain_entries(domain='care-and-wellness', limit=100, as_of='2026-12-29')
    care_by_code = dk.search_domain_entries(domain='care_and_wellness', limit=100, as_of='2026-12-29')
    assert len(care_by_dir) == 45
    assert [e['id'] for e in care_by_dir] == [e['id'] for e in care_by_code]

    # Cross-cutting entry domain filter inside events-cruise-gba
    booking_entries = dk.search_domain_entries(domain='booking_rules', limit=20, as_of='2026-12-29')
    assert len(booking_entries) == 2
    assert all(e['domain'] == 'booking_rules' for e in booking_entries)

    # Bilingual city alias normalization: 上海 == shanghai, 香港 == hong_kong == hongkong
    sh_en = dk.search_domain_entries(city='shanghai', limit=200, as_of='2026-12-29')
    sh_zh = dk.search_domain_entries(city='上海', limit=200, as_of='2026-12-29')
    assert len(sh_en) >= 100
    assert [e['id'] for e in sh_en] == [e['id'] for e in sh_zh]

    hk_1 = dk.search_domain_entries(city='hong_kong', limit=100, as_of='2026-12-29')
    hk_2 = dk.search_domain_entries(city='hongkong', limit=100, as_of='2026-12-29')
    hk_3 = dk.search_domain_entries(city='香港', limit=100, as_of='2026-12-29')
    assert len(hk_1) >= 35
    assert [e['id'] for e in hk_1] == [e['id'] for e in hk_2] == [e['id'] for e in hk_3]

    # GBA regional alias matches cross-border entries
    gba_hits = dk.search_domain_entries(city='大湾区', domain='events-cruise-gba', limit=50, as_of='2026-12-29')
    assert len(gba_hits) >= 10

    # include_nationwide expands specific city results with nationwide entries
    sh_only = dk.search_domain_entries(city='shanghai', domain='policies-and-safety', limit=200, as_of='2026-12-29')
    sh_plus_nat = dk.search_domain_entries(
        city='shanghai', domain='policies-and-safety', include_nationwide=True, limit=200, as_of='2026-12-29'
    )
    assert len(sh_plus_nat) > len(sh_only)

    # Tags filtering (single & multi-tag AND)
    halal_hits = dk.search_domain_entries(tags='halal', limit=50, as_of='2026-12-29')
    assert len(halal_hits) >= 10
    gluten_hits = dk.search_domain_entries(tags=['allergen', 'gluten'], limit=50, as_of='2026-12-29')
    assert len(gluten_hits) >= 1
    assert all(any('gluten' in t for t in e['tags']) for e in gluten_hits)


def test_evidence_level_honesty_and_authority_ranking():
    # Filter-only listing across a mixed domain strictly ranks official_fact ahead of community_experience.
    mixed = dk.search_domain_entries(domain='food-and-allergens', limit=100, as_of='2026-12-29')
    levels = [e['evidence_level'] for e in mixed]
    first_community = levels.index('community_experience')
    assert all(lvl == 'official_fact' for lvl in levels[:first_community])
    assert all(lvl == 'community_experience' for lvl in levels[first_community:])

    # community_experience entries are NEVER disguised as official_fact.
    community_only = dk.search_domain_entries(evidence_level='community_experience', limit=200, as_of='2026-12-29')
    assert len(community_only) == 139
    for item in community_only:
        assert item['evidence_level'] == 'community_experience'
        assert item['evidence_type'] == 'community_experience'
        assert item['is_official'] is False

    official_only = dk.search_domain_entries(evidence_level='official_fact', limit=300, as_of='2026-12-29')
    assert len(official_only) == 255
    for item in official_only:
        assert item['evidence_level'] == 'official_fact'
        assert item['is_official'] is True
        assert item['source_tier'] in ('S1', 'S2')


def test_expiry_calculation_and_needs_recheck_fields():
    # On 2026-12-29 (check date), zero entries are expired.
    fresh = dk.search_domain_entries(include_expired=False, as_of='2026-12-29', limit=500)
    assert len(fresh) == EXPECTED_TOTAL_ENTRIES
    assert all(e['is_expired'] is False for e in fresh)

    # Entries with needs_recheck_fields retain them faithfully.
    with_recheck = [e for e in fresh if e['needs_recheck_fields']]
    assert len(with_recheck) >= 100

    # On 2027-01-28 (exact expiry day of 30-day packs), those entries become expired (as_of >= expires_on).
    mid_all = dk.search_domain_entries(include_expired=True, as_of='2027-01-28', limit=500)
    mid_active = dk.search_domain_entries(include_expired=False, as_of='2027-01-28', limit=500)
    expired_on_jan28 = [e for e in mid_all if e['is_expired']]
    assert len(expired_on_jan28) >= 14
    assert all(e['expires_on'] <= '2027-01-28' for e in expired_on_jan28)
    assert len(mid_active) == EXPECTED_TOTAL_ENTRIES - len(expired_on_jan28)
    assert all(e['is_expired'] is False for e in mid_active)

    # Far future: all entries marked expired; include_expired=False returns empty.
    far_all = dk.search_domain_entries(include_expired=True, as_of='2028-01-01', limit=500)
    assert len(far_all) == EXPECTED_TOTAL_ENTRIES
    assert all(e['is_expired'] is True for e in far_all)
    assert dk.search_domain_entries(include_expired=False, as_of='2028-01-01', limit=500) == []


@pytest.mark.parametrize(
    'kwargs',
    [
        {'evidence_level': 'unverified_lead'},
        {'evidence_level': 'rumor'},
        {'evidence_level': ''},
        {'evidence_level': 123},
        {'as_of': '2027-02-30'},
        {'as_of': 'not-a-date'},
        {'as_of': True},
        {'limit': 0},
        {'limit': -1},
        {'limit': True},
        {'include_expired': 'yes'},
        {'tags': ['']},
        {'tags': [123]},
        {'domain': '   '},
        {'city': ''},
    ],
)
def test_search_fail_closed_on_invalid_parameters(kwargs):
    with pytest.raises(dk.DomainKnowledgeError):
        dk.search_domain_entries(**kwargs)


def test_load_domain_kb_fail_closed_on_corrupt_json(tmp_path):
    root, pack_file = _copy_single_domain_fixture(
        tmp_path, 'transport', 'metro-didi-and-ferry.v1.json'
    )
    pack_file.write_text('{corrupt json', encoding='utf-8')
    with pytest.raises(dk.DomainKnowledgeError, match='invalid JSON'):
        dk.load_domain_kb(root=root)


# ---------------------------------------------------------------------------
# 5. HK container packaging whitelist (`deploy/build.py` + `deploy/Dockerfile`)
# ---------------------------------------------------------------------------

def test_deploy_build_whitelist_and_dockerfile_include_domains_and_sourcing(tmp_path):
    # Direct unit assertions on deploy.build.exported()
    assert exported('knowledge/domains/index.v1.json') is True
    assert exported('knowledge/domains/schema.json') is True
    assert exported('knowledge/domains/domainlib.py') is True
    assert exported('knowledge/domains/transport/airports-tier1-hubs.v1.json') is True
    assert exported('knowledge/domains/transport/REPORT.md') is False
    assert exported('knowledge/domains/README.md') is False
    assert exported('knowledge/sourcing/guangzhou.v1.json') is True
    assert exported('knowledge/sourcing/README.md') is False
    assert exported('knowledge/sourcing/validate.py') is False

    # Synthetic committed repo verifies source_context exports only whitelisted domain & sourcing blobs.
    repo = tmp_path / 'repo'
    repo.mkdir()
    subprocess.run(['git', 'init', '-q', str(repo)], check=True)
    for rel in (
        'knowledge/domains/index.v1.json',
        'knowledge/domains/schema.json',
        'knowledge/domains/domainlib.py',
        'knowledge/domains/transport/airports-tier1-hubs.v1.json',
        'knowledge/domains/transport/REPORT.md',
        'knowledge/sourcing/guangzhou.v1.json',
        'knowledge/sourcing/README.md',
        'knowledge/sourcing/validate.py',
    ):
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(rel, encoding='utf-8')
    subprocess.run(['git', 'add', '.'], cwd=repo, check=True)
    subprocess.run(
        ['git', '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', 'commit', '-qm', 'kb'],
        cwd=repo,
        check=True,
    )
    dest = tmp_path / 'context'
    dest.mkdir()
    source_context(repo, dest)
    exported_files = sorted(p.relative_to(dest).as_posix() for p in dest.rglob('*') if p.is_file())
    assert exported_files == [
        'knowledge/domains/domainlib.py',
        'knowledge/domains/index.v1.json',
        'knowledge/domains/schema.json',
        'knowledge/domains/transport/airports-tier1-hubs.v1.json',
        'knowledge/sourcing/guangzhou.v1.json',
    ]

    # Dockerfile explicitly COPYs both knowledge/sourcing/*.v1.json and knowledge/domains before final uv sync.
    dockerfile_text = DOCKERFILE_PATH.read_text(encoding='utf-8')
    sync_pos = dockerfile_text.index('RUN uv sync --locked --no-dev\n')
    sourcing_pos = dockerfile_text.index('COPY knowledge/sourcing/*.v1.json ./knowledge/sourcing/')
    domains_pos = dockerfile_text.index('COPY knowledge/domains ./knowledge/domains')
    assert sourcing_pos < sync_pos
    assert domains_pos < sync_pos
