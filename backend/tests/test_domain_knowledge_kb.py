"""Comprehensive CI gate for all 16 ingested China vertical domain knowledge packs (1,918 entries),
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
from deploy.build import ALLOWED_DOMAIN_DIRS, exported, source_context  # noqa: E402

DOMAINS_ROOT = REPO_ROOT / 'knowledge' / 'domains'
SCHEMA_PATH = DOMAINS_ROOT / 'schema.json'
INDEX_PATH = DOMAINS_ROOT / 'index.v1.json'
DOCKERFILE_PATH = REPO_ROOT / 'deploy' / 'Dockerfile'

EXPECTED_DOMAIN_COUNTS = {
    'accessibility-senior-and-solo-travel': 301,
    'attractions-booking-master': 463,
    'care-and-wellness': 137,
    'community-and-pitfalls': 81,
    'corridors-and-decisions': 107,
    'events-cruise-gba': 130,
    'experiences-nightlife-family': 197,
    'food-and-allergens': 613,
    'living-and-expat-ops': 575,
    'payments-tax-refund-and-shopping': 439,
    'policies-and-safety': 205,
    'services-and-channels': 522,
    'sourcing-and-trade-fairs': 96,
    'transit-hubs-and-ports-240h': 83,
    'transport': 605,
    'winter-ski-and-outdoor': 144,
}
EXPECTED_TOTAL_DOMAINS = 16
EXPECTED_TOTAL_FILES = 443
EXPECTED_TOTAL_ENTRIES = 4698
EXPECTED_OFFICIAL_FACT_COUNT = 4350
EXPECTED_COMMUNITY_EXPERIENCE_COUNT = 348
EXPECTED_SOURCE_TIER_COUNTS = {'S1': 4281, 'S2': 69, 'S3': 348}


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

def test_all_16_domains_1918_entries_pass_domainlib_and_index_zero_drift():
    index_doc, packs = domainlib.check_and_load_corpus(DOMAINS_ROOT, require_index=True)
    assert len(packs) == EXPECTED_TOTAL_FILES
    assert index_doc['total_domains'] == EXPECTED_TOTAL_DOMAINS
    assert index_doc['total_files'] == EXPECTED_TOTAL_FILES
    assert index_doc['total_entries'] == EXPECTED_TOTAL_ENTRIES
    assert index_doc['evidence_counts'] == {
        'official_fact': EXPECTED_OFFICIAL_FACT_COUNT,
        'community_experience': EXPECTED_COMMUNITY_EXPERIENCE_COUNT,
    }
    assert index_doc['source_tier_counts'] == EXPECTED_SOURCE_TIER_COUNTS

    actual_counts = {d['domain_dir']: d['entry_count'] for d in index_doc['domains']}
    assert actual_counts == EXPECTED_DOMAIN_COUNTS

    # Zero REPORT.md files or unapproved directories in knowledge/domains/.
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
    assert cli_summary['total_domains'] == EXPECTED_TOTAL_DOMAINS
    assert cli_summary['total_files'] == EXPECTED_TOTAL_FILES
    assert cli_summary['total_entries'] == EXPECTED_TOTAL_ENTRIES
    assert cli_summary['corpus_sha256'] == index_doc['corpus_sha256']


def test_all_122_packs_validate_against_formal_json_schema():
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
    idx_path.write_text(original_idx.replace('2027-01-01', '2026-12-28', 1), encoding='utf-8')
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
    assert total_urls >= 3000


@pytest.mark.parametrize(
    'bad_url,expected_reason',
    [
        ('https://en.wikipedia.org/wiki/Line_10_(Chongqing_Rail_Transit)', 'crowdsourced_wiki'),
        ('https://en.wikivoyage.org/wiki/China', 'crowdsourced_wiki'),
        ('https://upload.wikimedia.org/wikipedia/commons/e/e7/doc.pdf', 'crowdsourced_wiki'),
        ('https://baike.baidu.com/item/Shanghai', 'crowdsourced_wiki'),
        ('https://china.fandom.com/wiki/Rail', 'crowdsourced_wiki'),
        ('https://nightlifeasia.wiki/hangzhou/mao-livehouse-hangzhou', 'crowdsourced_wiki'),
        ('https://fx.yadingtour.com:10100/', 'explicit port'),
        ('https://gxqyxygs.scjdglj.gxzf.gov.cn:8443/nb/user_nz/user_nzAction!hgtz.dhtml', 'explicit port'),
        ('https://tw.trip.com/moments/detail/nanjing-9-149031968/', 'third_party_ota'),
        ('https://www.ctrip.com/guides/shanghai', 'third_party_ota'),
        ('https://pages.c-ctrip.com/commerce/promote/hotel.html', 'third_party_ota'),
        ('https://www.ctripcorp.com/about/', 'third_party_ota'),
        ('https://ak-d.tripcdn.com/images/guide.html', 'third_party_ota'),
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
    assert sum(len(p.doc['entries']) for p in care_packs) == EXPECTED_DOMAIN_COUNTS['care-and-wellness']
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

    # Cross-domain non-clinical guard: high-altitude pacing & senior 120 IMS emergency card.
    alt_entry = dk.get_entry_by_id('safety.altitude.itinerary-pacing-nonclinical', as_of='2026-12-29')
    assert alt_entry is not None
    assert alt_entry['structured_facts']['compliance_boundary']
    assert alt_entry['structured_facts']['contains_drug_or_dosage_advice'] is False

    senior_med = dk.get_entry_by_id('senior.emergency.120-and-public-international-medical-card', as_of='2026-12-29')
    assert senior_med is not None
    assert senior_med['structured_facts']['compliance_boundary']
    assert senior_med['structured_facts']['official_only'] is True
    assert senior_med['structured_facts']['partner_links'] is False

    root_alt, pack_alt = _copy_single_domain_fixture(
        tmp_path / 'alt', 'winter-ski-and-outdoor', 'high-altitude-permits-and-outdoor-safety.v1.json'
    )
    doc_alt = json.loads(pack_alt.read_text(encoding='utf-8'))
    target_alt = next(e for e in doc_alt['entries'] if e['id'] == 'safety.altitude.itinerary-pacing-nonclinical')
    del target_alt['structured_facts']['compliance_boundary']
    pack_alt.write_text(json.dumps(doc_alt, ensure_ascii=False), encoding='utf-8')
    with pytest.raises(domainlib.DomainKnowledgeInvalid, match='compliance_boundary'):
        domainlib.load_corpus(root_alt)

    root_sen, pack_sen = _copy_single_domain_fixture(
        tmp_path / 'sen', 'accessibility-senior-and-solo-travel', 'senior-traveler-discounts-and-pacing.v1.json'
    )
    doc_sen = json.loads(pack_sen.read_text(encoding='utf-8'))
    target_sen = next(
        e for e in doc_sen['entries'] if e['id'] == 'senior.emergency.120-and-public-international-medical-card'
    )
    target_sen['structured_facts']['partner_links'] = True
    pack_sen.write_text(json.dumps(doc_sen, ensure_ascii=False), encoding='utf-8')
    with pytest.raises(domainlib.DomainKnowledgeInvalid, match='official_only=true and partner_links=false'):
        domainlib.load_corpus(root_sen)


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
    assert len(domains) == EXPECTED_TOTAL_DOMAINS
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

    # "Xi'an" MUST match Xi'an precisely (apostrophe normalized to 'xian', NEVER splitting out 'an' -> 1461/1461!)
    xian_hits = dk.search_domain_entries(query="Xi'an", as_of='2026-12-29', limit=dk.MAX_LIMIT)
    assert 30 <= len(xian_hits) <= 150, f"Expected targeted Xi'an matches, got {len(xian_hits)}"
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
    assert 'pumch' in med_hits[0]['id']
    assert any(h['id'] == 'care.hospital.beijing-pumch-ims' for h in med_hits[:5])
    assert med_hits[0]['evidence_level'] == 'official_fact'

    # Anti-CPU-DoS bounds: >512 chars or limit >MAX_LIMIT fail closed; exact 512-char CJK query stays bounded and fast.
    with pytest.raises(dk.DomainKnowledgeError, match='exceeds_max_length'):
        dk.search_domain_entries(query='上' * (dk.MAX_QUERY_CHARS + 1), as_of='2026-12-29')
    with pytest.raises(dk.DomainKnowledgeError, match='invalid_limit'):
        dk.search_domain_entries(limit=dk.MAX_LIMIT + 1, as_of='2026-12-29')
    exact_512_query = ('上海浦东机场高铁地铁预约离境退税过境免签' * 30)[: dk.MAX_QUERY_CHARS]
    assert len(exact_512_query) == dk.MAX_QUERY_CHARS
    bounded_cjk = dk.search_domain_entries(query=exact_512_query, as_of='2026-12-29', limit=5)
    assert len(bounded_cjk) <= 5


@pytest.mark.parametrize(
    'query,domain,expected_top_id,expected_evidence_level',
    [
        # 1. transit-hubs-and-ports-240h (240h 过境 65 口岸)
        ('240小时过境免签 65个适用口岸', 'transit-hubs-and-ports-240h', 'transit240h.policy.240h-65-ports-and-24-provinces-cross-travel', 'official_fact'),
        ('240-hour transit 65 ports 24 provinces', 'transit_hubs_240h', 'transit240h.policy.240h-65-ports-and-24-provinces-cross-travel', 'official_fact'),
        # 2. sourcing-and-trade-fairs (广交会 / 义乌 1039)
        ('广交会 境外采购商证', 'sourcing-and-trade-fairs', 'sourcing.canton_fair.overseas-buyer-pre-registration-and-badge', 'official_fact'),
        ('Yiwu 1039 market procurement', 'sourcing_and_trade_fairs', 'sourcing.yiwu.market-procurement-trade-1039-policy', 'official_fact'),
        # 3. payments-tax-refund-and-shopping (离境即买即退 200 元)
        ('离境退税 即买即退 200元', 'payments-tax-refund-and-shopping', 'taxrefund.instant.nationwide-rollout-and-preauth-rules', 'official_fact'),
        ('departure tax refund instant 200', 'payments_tax_shopping', 'taxrefund.policy.2025-2026-national-upgrade-200-20000', 'official_fact'),
        # 4. winter-ski-and-outdoor (12306 雪具便利行 & 高反非临床红线)
        ('12306 雪具便利行', 'winter-ski-and-outdoor', 'logistics.rail.12306-ski-convenience-and-express', 'official_fact'),
        ('12306 ski convenience express', 'winter_ski_and_outdoor', 'logistics.rail.12306-ski-convenience-and-express', 'official_fact'),
        ('高海拔 阶梯适应 非临床', 'winter-ski-and-outdoor', 'safety.altitude.itinerary-pacing-nonclinical', 'official_fact'),
        ('high altitude acclimatization non-clinical', 'winter_ski_and_outdoor', 'safety.altitude.itinerary-pacing-nonclinical', 'official_fact'),
        # 5. accessibility-senior-and-solo-travel (轮椅重点旅客预约 & 银发 120 国际医疗部)
        ('12306 轮椅 特殊重点旅客预约', 'accessibility-senior-and-solo-travel', 'access.rail.12306-priority-passenger-booking', 'official_fact'),
        ('12306 wheelchair priority passenger', 'accessibility_senior_solo', 'access.rail.12306-priority-passenger-booking', 'official_fact'),
        ('银发 120 公立三甲国际医疗部', 'accessibility-senior-and-solo-travel', 'senior.emergency.120-and-public-international-medical-card', 'official_fact'),
        # 6. attractions-booking-master (国家级博物馆 & 主题乐园护照预约)
        ('三星堆博物馆 外籍护照 放票', 'attractions-booking-master', 'booking_rules.museum.sanxingdui-museum', 'official_fact'),
        ('Universal Beijing Resort passport', 'booking_rules', 'booking_rules.park_show.universal-beijing-resort', 'official_fact'),
        # 7. experiences-nightlife-family (亲子熊猫 & 景德镇陶溪川)
        ('成都大熊猫繁育研究基地 分时预约', 'experiences-nightlife-family', 'experiences.family.chengdu-panda-base-official-guide', 'official_fact'),
        ('Jingdezhen Taoxichuan Imperial Kiln', 'experiences_nightlife_family', 'experiences.art.jingdezhen-taoxichuan-sculpture-imperial-kiln', 'community_experience'),
        # 8. living-and-expat-ops (工作许可 & 合法薪酬购汇)
        ('外国人来华工作许可 证卡融合', 'living-and-expat-ops', 'living.permits.work-permit-ssc-integration-2024', 'official_fact'),
        ('repatriating after-tax RMB salary SAFE', 'living_and_expat_ops', 'living.repatriation.legal-salary-fx-purchase-and-wire', 'official_fact'),
    ],
)
def test_new_8_domains_representative_bilingual_retrieval(
    query, domain, expected_top_id, expected_evidence_level
):
    hits = dk.search_domain_entries(query=query, domain=domain, as_of='2026-12-29', limit=5)
    assert len(hits) >= 1
    matched = next((h for h in hits[:2] if h['id'] == expected_top_id), None)
    assert matched is not None, f'expected {expected_top_id} in top-2 for {query!r}, got {[h["id"] for h in hits[:3]]}'
    assert matched['evidence_level'] == expected_evidence_level
    assert matched['is_official'] is (expected_evidence_level == 'official_fact')


def test_domain_city_region_and_exact_tags_filtering():
    care_by_dir = dk.search_domain_entries(domain='care-and-wellness', limit=500, as_of='2026-12-29')
    care_by_code = dk.search_domain_entries(domain='care_and_wellness', limit=500, as_of='2026-12-29')
    assert len(care_by_dir) == EXPECTED_DOMAIN_COUNTS['care-and-wellness']
    assert [e['id'] for e in care_by_dir] == [e['id'] for e in care_by_code]

    booking_by_dir = dk.search_domain_entries(domain='attractions-booking-master', limit=1000, as_of='2026-12-29')
    booking_by_code = dk.search_domain_entries(domain='booking_rules', limit=1000, as_of='2026-12-29')
    assert len(booking_by_dir) == 465  # 463 in attractions-booking-master + 2 booking_rules entries in events-cruise-gba
    assert [e['id'] for e in booking_by_dir] == [e['id'] for e in booking_by_code]
    assert all(e['domain'] == 'booking_rules' for e in booking_by_code)

    # Bilingual city aliases (including newly ingested ski/heritage/trade cities)
    sh_en = dk.search_domain_entries(city='shanghai', limit=500, as_of='2026-12-29')
    sh_zh = dk.search_domain_entries(city='上海', limit=500, as_of='2026-12-29')
    assert len(sh_en) >= 180
    assert [e['id'] for e in sh_en] == [e['id'] for e in sh_zh]

    for en_city, zh_city in (('altay', '阿勒泰'), ('jingdezhen', '景德镇'), ('daocheng', '稻城'), ('yiwu', '义乌')):
        c_en = dk.search_domain_entries(city=en_city, limit=100, as_of='2026-12-29')
        c_zh = dk.search_domain_entries(city=zh_city, limit=100, as_of='2026-12-29')
        assert len(c_en) >= 2
        assert [e['id'] for e in c_en] == [e['id'] for e in c_zh]

    hk_1 = dk.search_domain_entries(city='hong_kong', limit=100, as_of='2026-12-29')
    hk_2 = dk.search_domain_entries(city='hongkong', limit=100, as_of='2026-12-29')
    hk_3 = dk.search_domain_entries(city='香港', limit=100, as_of='2026-12-29')
    assert len(hk_1) >= 35
    assert [e['id'] for e in hk_1] == [e['id'] for e in hk_2] == [e['id'] for e in hk_3]

    gba_hits = dk.search_domain_entries(city='大湾区', domain='events-cruise-gba', limit=50, as_of='2026-12-29')
    assert len(gba_hits) >= 10

    # Yangtze Delta region alias covers all 21 cities (including Wave-2 Wuzhen and Wave-3 Chizhou/Huzhou/Jinhua/Xuzhou).
    expected_yangtze = frozenset((
        'shanghai', 'hangzhou', 'suzhou', 'nanjing', 'wenzhou', 'zhoushan',
        'hefei', 'jiaxing', 'ningbo', 'shaoxing', 'tongxiang', 'wuzhen',
        'wuxi', 'yangzhou', 'zhenjiang', 'changzhou', 'nantong',
        'chizhou', 'huzhou', 'jinhua', 'xuzhou',
    ))
    assert dk._REGION_CITY_SETS['yangtze_delta'] == expected_yangtze
    assert dk._REGION_CITY_SETS['长三角'] == expected_yangtze
    yd_en = dk.search_domain_entries(city='yangtze_delta', limit=dk.MAX_LIMIT, as_of='2026-12-29')
    yd_zh = dk.search_domain_entries(city='长三角', limit=dk.MAX_LIMIT, as_of='2026-12-29')
    assert [e['id'] for e in yd_en] == [e['id'] for e in yd_zh]
    yd_ids = {e['id'] for e in yd_en}
    for sub_city in ('hefei', 'jiaxing', 'ningbo', 'shaoxing', 'tongxiang'):
        sub_hits = dk.search_domain_entries(city=sub_city, limit=50, as_of='2026-12-29')
        assert len(sub_hits) >= 1, f'expected KB entries for Yangtze Delta city {sub_city}'
        assert {e['id'] for e in sub_hits} <= yd_ids

    # Cross-batch Hainan 30-day visa-free 81-country (108 combined) consistency across all 3 domains.
    hainan_hits = dk.search_domain_entries(query='海南 30天 免签', as_of='2026-12-29', limit=10)
    hainan_policy_ids = {
        'transit240h.policy.hainan-30d-visa-free-81-countries-dec2026',
        'policies_safety.visa.hainan-81-countries-30d-and-hk-macao-144h',
        'cruise.port.sanya-phoenix-island-hainan-free',
    }
    found_hainan = {e['id']: e for e in hainan_hits if e['id'] in hainan_policy_ids}
    assert set(found_hainan.keys()) == hainan_policy_ids
    for eid, entry in found_hainan.items():
        assert '81' in entry['summary_zh'] and '81' in entry['summary_en'], eid
        assert '108' in entry['summary_zh'] and '108' in entry['summary_en'], eid
        assert '59国' not in entry['title_zh'] and '59 国' not in entry['title_zh'], eid
        assert '61国' not in entry['title_zh'] and '61 国' not in entry['title_zh'], eid
        sf = entry['structured_facts']
        country_counts = [
            sf.get(k) for k in (
                'dedicated_hainan_countries_count',
                'hainan_individual_eligible_countries',
                'hainan_visa_free_countries_expanded_count',
            )
            if k in sf
        ]
        assert country_counts and all(c == 81 for c in country_counts), (eid, country_counts)
        assert sf.get('combined_national_plus_hainan_countries_count') == 108, eid

    # Secondary/UGC source tier governance checks (PR #3740 follow-up):
    # - user.guancha.cn removed from Tiger Leaping Gorge official_fact
    # - hi-leshan.com downgraded to S2 on Leshan Giant Buddha
    # - i.ifeng.com and sina.cn downgraded to S3 on Tianmen Mountain & Mount Huashan
    tlg = dk.get_entry_by_id('trek.yunnan.tiger-leaping-gorge', as_of='2026-12-29')
    assert tlg is not None
    assert not any('user.guancha.cn' in s['url'] for s in tlg['sources'])
    assert len([s for s in tlg['sources'] if s['tier'] == 'S1']) >= 2

    leshan = dk.get_entry_by_id('booking_rules.heritage.leshan-giant-buddha', as_of='2026-12-29')
    assert leshan is not None
    assert leshan['source_tier'] == 'S2'
    assert all(s['tier'] == 'S2' for s in leshan['sources'] if 'hi-leshan.com' in s['url'])

    tianmen = dk.get_entry_by_id('booking_rules.nature.zhangjiajie-tianmen-mountain', as_of='2026-12-29')
    assert tianmen is not None
    assert all(s['tier'] == 'S3' for s in tianmen['sources'] if 'i.ifeng.com' in s['url'])
    assert any(s['tier'] == 'S1' for s in tianmen['sources'])

    huashan = dk.get_entry_by_id('trek.shaanxi.mount-huashan', as_of='2026-12-29')
    assert huashan is not None
    assert all(s['tier'] == 'S3' for s in huashan['sources'] if 'sina.cn' in s['url'])
    assert len([s for s in huashan['sources'] if s['tier'] == 'S1']) >= 2
    # S1 official sources precede secondary S3 sina.cn, and price/closure status are tracked for recheck.
    assert [s['tier'] for s in huashan['sources'][:2]] == ['S1', 'S1']
    assert 'ticket_price_cny' in huashan['needs_recheck_fields']
    assert 'changkong_and_yaozifanshen_status' in huashan['needs_recheck_fields']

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
    # Mixed food-and-allergens domain (613 entries) sorts official_fact before community_experience.
    mixed = dk.search_domain_entries(domain='food-and-allergens', limit=1000, as_of='2026-12-29')
    assert len(mixed) == EXPECTED_DOMAIN_COUNTS['food-and-allergens']
    levels = [e['evidence_level'] for e in mixed]
    first_community = levels.index('community_experience')
    assert all(lvl == 'official_fact' for lvl in levels[:first_community])
    assert all(lvl == 'community_experience' for lvl in levels[first_community:])

    community_only = dk.search_domain_entries(
        evidence_level='community_experience', limit=dk.MAX_LIMIT, as_of='2026-12-29'
    )
    assert len(community_only) == EXPECTED_COMMUNITY_EXPERIENCE_COUNT
    for item in community_only:
        assert item['evidence_level'] == 'community_experience'
        assert item['evidence_type'] == 'community_experience'
        assert item['is_official'] is False

    official_only = dk.search_domain_entries(
        evidence_level='official_fact', limit=dk.MAX_LIMIT, as_of='2026-12-29'
    )
    assert len(official_only) == EXPECTED_OFFICIAL_FACT_COUNT
    for item in official_only:
        assert item['evidence_level'] == 'official_fact'
        assert item['is_official'] is True
        assert item['source_tier'] in ('S1', 'S2')


def test_expiry_calculation_tz_aware_asia_shanghai_and_needs_recheck_fields():
    # On 2026-12-29 (and 2026-12-30), zero entries are expired.
    fresh = dk.search_domain_entries(include_expired=False, as_of='2026-12-29', limit=dk.MAX_LIMIT)
    assert len(fresh) == EXPECTED_TOTAL_ENTRIES
    assert all(e['is_expired'] is False for e in fresh)

    with_recheck = [e for e in fresh if e['needs_recheck_fields']]
    assert len(with_recheck) >= 700

    # Naive datetime MUST fail closed (aligned with cj_fact.visitor).
    with pytest.raises(dk.DomainKnowledgeError, match='timezone_aware_datetime_required'):
        dk.search_domain_entries(as_of=datetime(2027, 1, 28, 12, 0))
    with pytest.raises(dk.DomainKnowledgeError, match='timezone_aware_datetime_required'):
        dk.get_entry_by_id('care.hospital.beijing-pumch-ims', as_of=datetime(2027, 1, 28, 12, 0))

    # Just before Shanghai midnight (2026-12-31 15:59Z == 2026-12-31 23:59+08:00):
    # RT-25 hard-deadline enforcement clamps `cdx_h233.transport.hangde-trial-pass` (`trial_through=2026-12-28`)
    # to `expires_on=2026-12-31` so this already-ended trial is honestly marked expired on 2026-12-31.
    before_jan1_utc = datetime(2026, 12, 31, 15, 59, tzinfo=timezone.utc)
    active_before_jan1 = dk.search_domain_entries(include_expired=False, as_of=before_jan1_utc, limit=dk.MAX_LIMIT)
    assert len(active_before_jan1) == EXPECTED_TOTAL_ENTRIES - 1

    # Across Shanghai midnight to 2027-01-01: 6 entries expired (hangde-trial-pass + 5 Jan-1 entries).
    jan1_utc = datetime(2026, 12, 31, 16, 30, tzinfo=timezone.utc)
    jan1_sh = datetime(2027, 1, 1, 0, 30, tzinfo=ZoneInfo('Asia/Shanghai'))
    res_jan1_utc = dk.search_domain_entries(include_expired=True, as_of=jan1_utc, limit=dk.MAX_LIMIT)
    res_jan1_sh = dk.search_domain_entries(include_expired=True, as_of=jan1_sh, limit=dk.MAX_LIMIT)
    assert [(e['id'], e['is_expired'], e['as_of']) for e in res_jan1_utc] == [
        (e['id'], e['is_expired'], e['as_of']) for e in res_jan1_sh
    ]
    assert [e['id'] for e in res_jan1_utc if e['is_expired']] == [
        'cdx_a3.booking_rules.laoshan-zone-quota',
        'cdx_a7.corridors_decisions.jinshan-shuttle',
        'cdx_f227.services_channels.ticket-voucher',
        'cdx_h233.transport.hangde-trial-pass',
        'cdx_t9.transport.hgh-yiwu-december',
        'community_pitfalls.payment.200-rmb-threshold-and-3-percent-fee',
    ]

    # Across Shanghai midnight to 2027-01-22: Xiamen Gaoqi->Xiang'an relocation alert newly expires (7 -> 8).
    before_jan22_utc = datetime(2027, 1, 21, 15, 59, tzinfo=timezone.utc)
    jan22_utc = datetime(2027, 1, 21, 16, 30, tzinfo=timezone.utc)
    jan22_sh = datetime(2027, 1, 22, 0, 30, tzinfo=ZoneInfo('Asia/Shanghai'))
    res_before_jan22 = dk.search_domain_entries(include_expired=True, as_of=before_jan22_utc, limit=dk.MAX_LIMIT)
    res_jan22_utc = dk.search_domain_entries(include_expired=True, as_of=jan22_utc, limit=dk.MAX_LIMIT)
    res_jan22_sh = dk.search_domain_entries(include_expired=True, as_of=jan22_sh, limit=dk.MAX_LIMIT)
    assert [(e['id'], e['is_expired'], e['as_of']) for e in res_jan22_utc] == [
        (e['id'], e['is_expired'], e['as_of']) for e in res_jan22_sh
    ]
    expired_before_jan22 = {e['id'] for e in res_before_jan22 if e['is_expired']}
    expired_jan22 = {e['id'] for e in res_jan22_utc if e['is_expired']}
    assert expired_jan22 - expired_before_jan22 == {'transit240h.airport.xmn-relocation-jan2027-and-kmg-changshui'}

    # Same physical instant in UTC (2027-01-27 16:30Z) and Asia/Shanghai (2027-01-28 00:30+08:00)
    # MUST resolve identically to Shanghai date 2027-01-28.
    utc_instant = datetime(2027, 1, 27, 16, 30, tzinfo=timezone.utc)
    sh_instant = datetime(2027, 1, 28, 0, 30, tzinfo=ZoneInfo('Asia/Shanghai'))
    mid_utc = dk.search_domain_entries(include_expired=True, as_of=utc_instant, limit=dk.MAX_LIMIT)
    mid_sh = dk.search_domain_entries(include_expired=True, as_of=sh_instant, limit=dk.MAX_LIMIT)
    assert [(e['id'], e['is_expired'], e['as_of']) for e in mid_utc] == [
        (e['id'], e['is_expired'], e['as_of']) for e in mid_sh
    ]
    expired_on_jan28 = [e for e in mid_utc if e['is_expired']]
    # RT-25 [WP-07a]: after restoring mis-extended monthly/seasonal S1 entries & clamping structured hard deadlines,
    # 329 entries honestly expire on or before 2027-01-28 (previously 166 when monthly S1 entries were stretched to May).
    assert len(expired_on_jan28) == 329
    assert all(e['as_of'] == '2027-01-28' and e['expires_on'] <= '2027-01-28' for e in expired_on_jan28)

    # Far future: all entries expired; include_expired=False returns empty.
    far_all = dk.search_domain_entries(include_expired=True, as_of=date(2028, 1, 1), limit=dk.MAX_LIMIT)
    assert len(far_all) == EXPECTED_TOTAL_ENTRIES
    assert all(e['is_expired'] is True for e in far_all)
    assert dk.search_domain_entries(include_expired=False, as_of='2028-01-01', limit=dk.MAX_LIMIT) == []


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
        {'limit': dk.MAX_LIMIT + 1},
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
    assert len(ALLOWED_DOMAIN_DIRS) == EXPECTED_TOTAL_DOMAINS
    assert ALLOWED_DOMAIN_DIRS == frozenset(domainlib.DOMAIN_DIR_TO_CODE.keys())

    assert exported('knowledge/domains/index.v1.json') is True
    assert exported('knowledge/domains/schema.json') is True
    assert exported('knowledge/domains/domainlib.py') is True
    for d in sorted(EXPECTED_DOMAIN_COUNTS.keys()):
        assert exported(f'knowledge/domains/{d}/sample-pack.v1.json') is True
        assert exported(f'knowledge/domains/{d}/REPORT.md') is False
    assert exported('knowledge/domains/README.md') is False
    assert exported('knowledge/domains/unapproved-future-domain/foo.v1.json') is False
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
        'knowledge/domains/transit-hubs-and-ports-240h/visa-free-240h-and-entry-matrix-2026.v1.json',
        'knowledge/domains/winter-ski-and-outdoor/seasonal-calendar-and-gear-logistics.v1.json',
        'knowledge/domains/transport/REPORT.md',
        'knowledge/domains/unapproved-future-domain/foo.v1.json',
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
        'knowledge/domains/transit-hubs-and-ports-240h/visa-free-240h-and-entry-matrix-2026.v1.json',
        'knowledge/domains/transport/airports-tier1-hubs.v1.json',
        'knowledge/domains/winter-ski-and-outdoor/seasonal-calendar-and-gear-logistics.v1.json',
        'knowledge/sourcing/guangzhou.v1.json',
    ]

    dockerfile_text = DOCKERFILE_PATH.read_text(encoding='utf-8')
    sync_pos = dockerfile_text.index('RUN uv sync --locked --no-dev\n')
    sourcing_pos = dockerfile_text.index('COPY knowledge/sourcing/*.v1.json ./knowledge/sourcing/')
    domains_pos = dockerfile_text.index('COPY knowledge/domains ./knowledge/domains')
    assert sourcing_pos < sync_pos
    assert domains_pos < sync_pos
