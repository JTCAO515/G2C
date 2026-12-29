"""Comprehensive CI gate for the 8 ingested China vertical domain knowledge packs (394 entries),
`knowledge/domains/domainlib.py`, `backend/cj_api/domain_knowledge.py`, and HK container packaging."""
from __future__ import annotations

import copy
from datetime import date, datetime, timezone
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
from zoneinfo import ZoneInfo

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
# 1. Corpus completeness, JSON Schema compliance, single-pass load & index drift
# ---------------------------------------------------------------------------

def test_all_8_domains_394_entries_pass_domainlib_and_index_zero_drift():
    index_doc, packs = domainlib.check_and_load_corpus(DOMAINS_ROOT, require_index=True)
    assert len(packs) == EXPECTED_TOTAL_FILES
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

    # Delete index -> fail closed.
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


def test_symlinks_and_root_escape_are_rejected(tmp_path):
    # Symlinked .v1.json file inside domain dir pointing outside root -> fail closed.
    outside = tmp_path / 'outside.v1.json'
    shutil.copyfile(DOMAINS_ROOT / 'transport' / 'airports-tier1-hubs.v1.json', outside)
    root = tmp_path / 'domains_symlink_pack'
    (root / 'transport').mkdir(parents=True)
    (root / 'transport' / 'airports-tier1-hubs.v1.json').symlink_to(outside)
    with pytest.raises(domainlib.DomainKnowledgeInvalid, match='symlink forbidden'):
        domainlib.load_corpus(root)

    # Symlinked domain directory -> fail closed.
    outside_dir = tmp_path / 'outside_transport'
    outside_dir.mkdir()
    shutil.copyfile(DOMAINS_ROOT / 'transport' / 'airports-tier1-hubs.v1.json', outside_dir / 'airports-tier1-hubs.v1.json')
    root2 = tmp_path / 'domains_symlink_dir'
    root2.mkdir()
    (root2 / 'transport').symlink_to(outside_dir)
    with pytest.raises(domainlib.DomainKnowledgeInvalid, match='symlink forbidden'):
        domainlib.load_corpus(root2)

    # Symlinked index.v1.json -> fail closed.
    root3, _ = _copy_single_domain_fixture(tmp_path / 'r3', 'transport', 'airports-tier1-hubs.v1.json')
    real_idx = tmp_path / 'r3' / 'outside-index.v1.json'
    shutil.move(root3 / 'index.v1.json', real_idx)
    (root3 / 'index.v1.json').symlink_to(real_idx)
    with pytest.raises(domainlib.DomainKnowledgeInvalid, match='symlink forbidden'):
        domainlib.check_corpus(root3, require_index=True)
    with pytest.raises(dk.DomainKnowledgeError, match='symlink forbidden'):
        dk.load_domain_kb(root=root3)


# ---------------------------------------------------------------------------
# 2. Uniqueness, evidence stratification, strict HTTPS & source URL blocklist
# ---------------------------------------------------------------------------

def test_corpus_invariants_zero_id_collision_no_s3_escalation_and_100pct_trusted_https():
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
    assert total_urls >= 970


@pytest.mark.parametrize(
    'bad_url,expected_reason',
    [
        ('https://en.wikipedia.org/wiki/Line_10_(Chongqing_Rail_Transit)', 'crowdsourced_wiki'),
        ('https://en.wikivoyage.org/wiki/China', 'crowdsourced_wiki'),
        ('https://upload.wikimedia.org/wikipedia/commons/e/e7/doc.pdf', 'crowdsourced_wiki'),
        ('https://baike.baidu.com/item/Shanghai', 'crowdsourced_wiki'),
        ('https://china.fandom.com/wiki/Rail', 'crowdsourced_wiki'),
        ('https://tw.trip.com/moments/detail/nanjing-9-149031968/', 'third_party_ota'),
        ('https://www.ctrip.com/guides/shanghai', 'third_party_ota'),
        ('https://www.klook.com/activity/1234-shanghai/', 'third_party_ota'),
        ('https://www.getyourguide.com/beijing-l189/', 'third_party_ota'),
        ('https://www.viator.com/tours/Beijing/123', 'third_party_ota'),
        ('https://travelnews.qunar.com/ugc/suzhou-xiyuan-temple-5-yuan-5311', 'third_party_ota'),
        ('https://www.traveloka.com/en-my/explore/culinary/halal', 'third_party_ota'),
        ('https://www.booking.com/city/cn/shanghai.html', 'third_party_ota'),
        ('https://www.agoda.com/city/beijing-cn.html', 'third_party_ota'),
        ('https://www.expedia.com/Shanghai.d180026.Destination-Travel-Guides', 'third_party_ota'),
        ('https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc123', 'ai_redirect_wrapper'),
        ('https://bit.ly/3china', 'url_shortener'),
        ('https://t.co/xyz123', 'url_shortener'),
        ('https://tinyurl.com/china-visa', 'url_shortener'),
        ('https://docs.feishu.cn/article/wiki/BrDbwpKsGixcKTkFaGOcCwWsnqh', 'untrusted_personal_doc_or_impostor'),
        ('https://www.shanghai-airport.com/bus.php', 'untrusted_personal_doc_or_impostor'),
        ('https://www.gov.cn/policy.html?utm_source=partner', 'forbidden affiliate/tracking'),
        ('https://www.gov.cn/policy.html?aff=999', 'forbidden affiliate/tracking'),
        ('https://www.gov.cn/policy.html?affiliate=go2china', 'forbidden affiliate/tracking'),
        ('https://www.gov.cn/policy.html?allianceid=12345', 'forbidden affiliate/tracking'),
        ('https://www.gov.cn/policy.html?sid=42', 'forbidden affiliate/tracking'),
        ('https://www.gov.cn/policy.html?ref=affiliate_blog', 'forbidden affiliate/tracking'),
        ('https://1.1.1.1/visa-guide', 'raw IP host'),
        ('https://[2001:db8::1]/visa-guide', 'raw IP host'),
    ],
)
def test_validate_https_url_blocks_wikis_otas_redirectors_shorteners_affiliates_and_ips(bad_url, expected_reason):
    errors: list[str] = []
    domainlib.validate_https_url(bad_url, context='test.url', errors=errors)
    assert errors, f'Expected URL to be blocked: {bad_url}'
    assert any(expected_reason in err for err in errors), errors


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
# 3. Compliance redlines, tightened allergen disclaimers, medical boundaries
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


def test_allergen_entries_require_explicit_cross_contamination_disclaimers(tmp_path):
    # Verify real allergen matrix, vegetarian/vegan, community allergen, and medicinal-food allergen entries
    # all carry explicit cross-contamination / cross-contact wording in pitfalls_or_warnings / limitations.
    for rel in (
        'food-and-allergens/regional-cuisine-allergen-matrix.v1.json',
        'food-and-allergens/vegetarian-vegan-buddhist-dining.v1.json',
        'community-and-pitfalls/dining-qr-menus-and-allergens.v1.json',
        'care-and-wellness/tcm-cultural-wellness-nonclinical.v1.json',
    ):
        doc = json.loads((DOMAINS_ROOT / rel).read_text(encoding='utf-8'))
        for entry in doc['entries']:
            if domainlib._needs_allergen_disclaimer(rel, entry):
                combined = '\n'.join((*entry['pitfalls_or_warnings'], *entry['applicability']['limitations']))
                assert domainlib.ALLERGEN_DISCLAIMER_RE.search(combined), entry['id']

    # Mere "非医疗建议 / not medical advice" without explicit cross-contamination wording MUST fail closed!
    root, pack_file = _copy_single_domain_fixture(
        tmp_path, 'community-and-pitfalls', 'dining-qr-menus-and-allergens.v1.json'
    )
    doc = json.loads(pack_file.read_text(encoding='utf-8'))
    peanut = next(e for e in doc['entries'] if e['id'] == 'community_pitfalls.allergens.peanut-oil-and-cross-contamination')
    peanut['pitfalls_or_warnings'] = ['Avoid peanut oil.']
    peanut['applicability']['limitations'] = ['非医疗建议；not medical advice']
    pack_file.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
    with pytest.raises(domainlib.DomainKnowledgeInvalid, match='cross-contamination / cross-contact'):
        domainlib.load_corpus(root)


def test_care_and_wellness_nonclinical_and_neutrality_redlines(tmp_path):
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

def test_load_domain_kb_is_deeply_frozen_and_public_views_are_independent():
    kb1 = dk.load_domain_kb()
    kb2 = dk.load_domain_kb()
    assert kb1 is kb2
    assert len(kb1.entries) == EXPECTED_TOTAL_ENTRIES
    assert len(kb1.entries_by_id) == EXPECTED_TOTAL_ENTRIES

    # Attempted mutations on nested cached raw_entry, domains, and index MUST fail!
    first = kb1.entries[0]
    assert isinstance(first.raw_entry['cities'], tuple)
    with pytest.raises((TypeError, AttributeError)):
        first.raw_entry['cities'].append('hacked')  # type: ignore[attr-defined]
    with pytest.raises(TypeError):
        first.raw_entry['title_en'] = 'hacked'  # type: ignore[index]
    with pytest.raises((TypeError, AttributeError)):
        first.raw_entry['applicability']['conditions'].append('hacked')  # type: ignore[attr-defined]
    with pytest.raises(TypeError):
        first.raw_entry['sources'][0]['url'] = 'https://evil.invalid'  # type: ignore[index]
    with pytest.raises((TypeError, AttributeError)):
        kb1.domains[0]['files'].append({})  # type: ignore[attr-defined]
    with pytest.raises(TypeError):
        kb1.domains[0]['files'][0]['sha256'] = '0' * 64  # type: ignore[index]
    with pytest.raises(TypeError):
        kb1.index['evidence_counts']['official_fact'] = 0  # type: ignore[index]

    # Public APIs return thawed JSON-serializable independent copies; mutating them never pollutes cache.
    domains = dk.list_domains()
    assert len(domains) == 8
    assert {d['domain_dir']: d['entry_count'] for d in domains} == EXPECTED_DOMAIN_COUNTS
    assert json.dumps(domains, ensure_ascii=False)
    domains[0]['files'].clear()
    assert len(dk.list_domains()[0]['files']) >= 3

    entry = dk.get_entry_by_id('care.hospital.beijing-pumch-ims', as_of='2026-12-29')
    assert entry is not None
    assert json.dumps(entry, ensure_ascii=False)
    assert entry['evidence_level'] == 'official_fact'
    assert entry['is_official'] is True
    assert entry['is_expired'] is False
    assert entry['as_of'] == '2026-12-29'
    assert isinstance(entry['needs_recheck_fields'], list)
    entry['cities'].append('polluted')
    entry['sources'][0]['url'] = 'mutated'
    entry_again = dk.get_entry_by_id('care.hospital.beijing-pumch-ims', as_of='2026-12-29')
    assert entry_again is not None
    assert 'polluted' not in entry_again['cities']
    assert entry_again['sources'][0]['url'].startswith('https://')

    assert dk.get_entry_by_id('nonexistent.domain.item') is None
    with pytest.raises(dk.DomainKnowledgeError):
        dk.get_entry_by_id('   ')
    with pytest.raises(dk.DomainKnowledgeError):
        dk.get_entry_by_id(None)  # type: ignore[arg-type]


def test_bilingual_search_precision_word_boundaries_stopwords_and_anti_dos():
    # English query
    en_hits = dk.search_domain_entries(query='240-hour transit visa', as_of='2026-12-29', limit=10)
    assert len(en_hits) >= 1
    assert any('240' in (h['title_en'] + h['summary_en']) for h in en_hits[:3])

    # "Xi'an" MUST match Xi'an precisely (apostrophe normalized to 'xian', NEVER splitting out 'an' -> 394/394!)
    xian_hits = dk.search_domain_entries(query="Xi'an", as_of='2026-12-29', limit=500)
    assert 15 <= len(xian_hits) <= 80, f"Expected targeted Xi'an matches, got {len(xian_hits)}"
    assert any('xian' in h['cities'] or '西安' in h['title_zh'] for h in xian_hits[:5])

    # Pure stop-word queries return empty (zero false broad matches).
    assert dk.search_domain_entries(query='an', as_of='2026-12-29', limit=50) == []
    assert dk.search_domain_entries(query='the of and in', as_of='2026-12-29', limit=50) == []

    # ASCII word boundary: 'bus' matches actual bus entries, not 'business'-only entries.
    bus_hits = dk.search_domain_entries(query='bus', as_of='2026-12-29', limit=50)
    assert len(bus_hits) >= 5
    for hit in bus_hits:
        blob = json.dumps(hit, ensure_ascii=False).lower()
        assert 'bus' in blob

    # Chinese queries
    zh_hits = dk.search_domain_entries(query='浦东机场', as_of='2026-12-29', limit=10)
    assert len(zh_hits) >= 1
    assert any('pvg' in h['id'] or '浦东' in h['title_zh'] for h in zh_hits[:3])

    allergen_hits = dk.search_domain_entries(query='花生过敏', as_of='2026-12-29', limit=10)
    assert len(allergen_hits) >= 1
    assert any('peanut' in h['id'] or '花生' in h['title_zh'] for h in allergen_hits[:5])

    med_hits = dk.search_domain_entries(query='北京协和国际', domain='care-and-wellness', as_of='2026-12-29')
    assert len(med_hits) >= 1
    assert med_hits[0]['id'] == 'care.hospital.beijing-pumch-ims'
    assert med_hits[0]['evidence_level'] == 'official_fact'

    # Anti-CPU-DoS bounds: >512 chars or limit >500 fail closed; 512-char CJK query stays bounded and fast.
    with pytest.raises(dk.DomainKnowledgeError, match='exceeds_max_length'):
        dk.search_domain_entries(query='上' * (dk.MAX_QUERY_CHARS + 1), as_of='2026-12-29')
    with pytest.raises(dk.DomainKnowledgeError, match='invalid_limit'):
        dk.search_domain_entries(limit=dk.MAX_LIMIT + 1, as_of='2026-12-29')
    bounded_cjk = dk.search_domain_entries(query='上海浦东机场高铁地铁预约' * 40, as_of='2026-12-29', limit=5)
    assert len(bounded_cjk) <= 5


def test_domain_city_region_and_exact_tags_filtering():
    care_by_dir = dk.search_domain_entries(domain='care-and-wellness', limit=100, as_of='2026-12-29')
    care_by_code = dk.search_domain_entries(domain='care_and_wellness', limit=100, as_of='2026-12-29')
    assert len(care_by_dir) == 45
    assert [e['id'] for e in care_by_dir] == [e['id'] for e in care_by_code]

    booking_entries = dk.search_domain_entries(domain='booking_rules', limit=20, as_of='2026-12-29')
    assert len(booking_entries) == 2
    assert all(e['domain'] == 'booking_rules' for e in booking_entries)

    # Bilingual city aliases
    sh_en = dk.search_domain_entries(city='shanghai', limit=200, as_of='2026-12-29')
    sh_zh = dk.search_domain_entries(city='上海', limit=200, as_of='2026-12-29')
    assert len(sh_en) >= 100
    assert [e['id'] for e in sh_en] == [e['id'] for e in sh_zh]

    hk_1 = dk.search_domain_entries(city='hong_kong', limit=100, as_of='2026-12-29')
    hk_2 = dk.search_domain_entries(city='hongkong', limit=100, as_of='2026-12-29')
    hk_3 = dk.search_domain_entries(city='香港', limit=100, as_of='2026-12-29')
    assert len(hk_1) >= 35
    assert [e['id'] for e in hk_1] == [e['id'] for e in hk_2] == [e['id'] for e in hk_3]

    gba_hits = dk.search_domain_entries(city='大湾区', domain='events-cruise-gba', limit=50, as_of='2026-12-29')
    assert len(gba_hits) >= 10

    sh_only = dk.search_domain_entries(city='shanghai', domain='policies-and-safety', limit=200, as_of='2026-12-29')
    sh_plus_nat = dk.search_domain_entries(
        city='shanghai', domain='policies-and-safety', include_nationwide=True, limit=200, as_of='2026-12-29'
    )
    assert len(sh_plus_nat) > len(sh_only)

    # Exact normalized tag matching: NEVER substring-match ('bus' != 'business', 'ai' != 'airports')!
    halal_hits = dk.search_domain_entries(tags='halal', limit=50, as_of='2026-12-29')
    assert len(halal_hits) >= 10
    assert all('halal' in e['tags'] for e in halal_hits)

    gluten_hits = dk.search_domain_entries(tags=['allergen', 'gluten'], limit=50, as_of='2026-12-29')
    assert len(gluten_hits) >= 1
    assert all('allergen' in e['tags'] and 'gluten' in e['tags'] for e in gluten_hits)

    bus_tag_hits = dk.search_domain_entries(tags='bus', limit=100, as_of='2026-12-29')
    assert len(bus_tag_hits) >= 1
    assert all('bus' in e['tags'] for e in bus_tag_hits)
    assert not any(e['id'].startswith('persona.business') for e in bus_tag_hits)

    ai_tag_hits = dk.search_domain_entries(tags='ai', limit=100, as_of='2026-12-29')
    assert all('ai' in e['tags'] for e in ai_tag_hits)
    assert not any('airport' in e['id'] for e in ai_tag_hits)


def test_evidence_level_honesty_and_authority_ranking():
    mixed = dk.search_domain_entries(domain='food-and-allergens', limit=100, as_of='2026-12-29')
    levels = [e['evidence_level'] for e in mixed]
    first_community = levels.index('community_experience')
    assert all(lvl == 'official_fact' for lvl in levels[:first_community])
    assert all(lvl == 'community_experience' for lvl in levels[first_community:])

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


def test_expiry_calculation_tz_aware_asia_shanghai_and_needs_recheck_fields():
    # On 2026-12-29 (check date), zero entries are expired.
    fresh = dk.search_domain_entries(include_expired=False, as_of='2026-12-29', limit=500)
    assert len(fresh) == EXPECTED_TOTAL_ENTRIES
    assert all(e['is_expired'] is False for e in fresh)

    with_recheck = [e for e in fresh if e['needs_recheck_fields']]
    assert len(with_recheck) >= 100

    # Naive datetime MUST fail closed (aligned with cj_fact.visitor).
    with pytest.raises(dk.DomainKnowledgeError, match='timezone_aware_datetime_required'):
        dk.search_domain_entries(as_of=datetime(2027, 1, 28, 12, 0))
    with pytest.raises(dk.DomainKnowledgeError, match='timezone_aware_datetime_required'):
        dk.get_entry_by_id('care.hospital.beijing-pumch-ims', as_of=datetime(2027, 1, 28, 12, 0))

    # Same physical instant in UTC (2027-01-27 16:30Z) and Asia/Shanghai (2027-01-28 00:30+08:00)
    # MUST resolve identically to Shanghai date 2027-01-28.
    utc_instant = datetime(2027, 1, 27, 16, 30, tzinfo=timezone.utc)
    sh_instant = datetime(2027, 1, 28, 0, 30, tzinfo=ZoneInfo('Asia/Shanghai'))
    mid_utc = dk.search_domain_entries(include_expired=True, as_of=utc_instant, limit=500)
    mid_sh = dk.search_domain_entries(include_expired=True, as_of=sh_instant, limit=500)
    assert [(e['id'], e['is_expired'], e['as_of']) for e in mid_utc] == [
        (e['id'], e['is_expired'], e['as_of']) for e in mid_sh
    ]
    expired_on_jan28 = [e for e in mid_utc if e['is_expired']]
    assert len(expired_on_jan28) >= 14
    assert all(e['as_of'] == '2027-01-28' and e['expires_on'] <= '2027-01-28' for e in expired_on_jan28)

    # Just before Shanghai midnight (2027-01-27 15:59Z == 2027-01-27 23:59+08:00): none of the 2027-01-28 entries expired yet!
    before_midnight_utc = datetime(2027, 1, 27, 15, 59, tzinfo=timezone.utc)
    active_before = dk.search_domain_entries(include_expired=False, as_of=before_midnight_utc, limit=500)
    assert len(active_before) == EXPECTED_TOTAL_ENTRIES

    # Far future: all entries expired; include_expired=False returns empty.
    far_all = dk.search_domain_entries(include_expired=True, as_of=date(2028, 1, 1), limit=500)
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
        {'domain': 'nonexistent-domain'},
        {'domain': 'fake_domain'},
        {'domain': '   '},
        {'as_of': '2027-02-30'},
        {'as_of': 'not-a-date'},
        {'as_of': True},
        {'as_of': datetime(2027, 1, 1, 0, 0)},
        {'limit': 0},
        {'limit': -1},
        {'limit': 501},
        {'limit': True},
        {'query': 'x' * 513},
        {'include_expired': 'yes'},
        {'tags': []},
        {'tags': ()},
        {'tags': set()},
        {'tags': {'halal': True}},
        {'tags': b'halal'},
        {'tags': bytearray(b'halal')},
        {'tags': ['']},
        {'tags': [123]},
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
    assert exported('knowledge/domains/index.v1.json') is True
    assert exported('knowledge/domains/schema.json') is True
    assert exported('knowledge/domains/domainlib.py') is True
    assert exported('knowledge/domains/transport/airports-tier1-hubs.v1.json') is True
    assert exported('knowledge/domains/transport/REPORT.md') is False
    assert exported('knowledge/domains/README.md') is False
    assert exported('knowledge/domains/unapproved-batch3/foo.v1.json') is False
    assert exported('knowledge/sourcing/guangzhou.v1.json') is True
    assert exported('knowledge/sourcing/README.md') is False
    assert exported('knowledge/sourcing/validate.py') is False

    repo = tmp_path / 'repo'
    repo.mkdir()
    subprocess.run(['git', 'init', '-q', str(repo)], check=True)
    for rel in (
        'knowledge/domains/index.v1.json',
        'knowledge/domains/schema.json',
        'knowledge/domains/domainlib.py',
        'knowledge/domains/transport/airports-tier1-hubs.v1.json',
        'knowledge/domains/transport/REPORT.md',
        'knowledge/domains/unapproved-batch3/foo.v1.json',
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

    dockerfile_text = DOCKERFILE_PATH.read_text(encoding='utf-8')
    sync_pos = dockerfile_text.index('RUN uv sync --locked --no-dev\n')
    sourcing_pos = dockerfile_text.index('COPY knowledge/sourcing/*.v1.json ./knowledge/sourcing/')
    domains_pos = dockerfile_text.index('COPY knowledge/domains ./knowledge/domains')
    assert sourcing_pos < sync_pos
    assert domains_pos < sync_pos
