"""Regression tests for RT-25 (`WP-07a`): `scripts/domain_kb_freshness_ttl.py` hardening.

Covers:
  1. Positive & negative controls for `update_cadence` / `review_cadence` (`monthly`, `event_driven`,
     `seasonal`, `quarterly`, `semiannual`, unknown cadence fail-closed).
  2. Full metadata signal scanning (`tags`, `subtopic`, `volatility`, cross-domain visa/tax/CNY/ski/booking).
  3. Structured hard-deadline enforcement (`agent_term_through`, `trial_through`, `valid_through`,
     `policy_end_date`, `event_end_date`, `expires_on`, `through`, `valid_until`) via `min(computed_ttl, hard_deadline)`.
  4. All 6 RT-25 counterexample IDs verified with fake-clock boundary transitions in `domain_knowledge.py`.
  5. Corpus-wide parity: 0 monthly auto-extensions, 0 hard-deadline violations, 0 non-volatile expiries on
     2027-02-06, 22/22 `cny2027.*` entries with explicit `needs_recheck_fields` exported in the refresh queue,
     and 100% idempotent re-runs (zero drift).
"""
from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / 'backend'))
sys.path.insert(0, str(REPO_ROOT / 'scripts'))

from cj_api import domain_knowledge as dk  # noqa: E402
import domain_kb_freshness_ttl as ttl_gov  # noqa: E402

DOMAINS_ROOT = REPO_ROOT / 'knowledge' / 'domains'
QUEUE_PATH = REPO_ROOT / 'knowledge' / 'watch' / 'volatile_s1_refresh_queue_202701.json'


def _make_entry(**overrides) -> dict:
    base = {
        'id': 'test_pack.transport.sample-item',
        'domain': 'transport',
        'subtopic': 'airport_rail_baseline',
        'cities': ['beijing'],
        'evidence_type': 'official_fact',
        'source_tier': 'S1',
        'confidence': 'high',
        'checked_on': '2026-12-30',
        'expires_on': '2027-01-29',
        'update_cadence': 'monthly',
        'title_zh': '测试基线条目',
        'title_en': 'Test baseline entry',
        'summary_zh': '测试摘要',
        'summary_en': 'Test summary',
        'applicability': {
            'who': 'All travelers',
            'when': 'Year-round',
            'conditions': ['Valid passport'],
            'limitations': ['Subject to official notice'],
        },
        'actionable_steps_zh': ['核实官方公告'],
        'actionable_steps_en': ['Verify official notice'],
        'pitfalls_or_warnings': ['Check latest schedule'],
        'structured_facts': {'operator': 'Official'},
        'sources': [
            {
                'url': 'https://www.gov.cn/example',
                'publisher': 'Gov',
                'tier': 'S1',
                'excerpt': 'Official notice.',
            }
        ],
        'conflicts': [],
        'needs_recheck_fields': [],
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# 1. Positive & negative controls: cadence, tags, volatility, hard deadlines
# ---------------------------------------------------------------------------

def test_monthly_and_event_driven_cadence_never_auto_extended_and_restores_misextension():
    # Negative control: monthly entry previously mis-extended to May must revert to original 30d window
    monthly_misextended = _make_entry(
        id='test_pack.transport.monthly-restored',
        update_cadence='monthly',
        checked_on='2026-12-30',
        expires_on='2027-05-29',
        ttl_tier='semi_stable',
        ttl_governance={
            'tier': 'semi_stable',
            'policy_days': 150,
            'original_expires_on': '2027-01-29',
            'adjusted_on': '2027-01-01',
            'reason': 'Old buggy 150d extension',
        },
    )
    tier, _, policy_days, target_exp, _ = ttl_gov.compute_governed_expiry(
        monthly_misextended, 'transport/sample.v1.json'
    )
    assert tier == 'volatile_s1'
    assert policy_days <= 45
    assert target_exp == date(2027, 1, 29)
    assert (target_exp - date(2026, 12, 30)).days <= 45

    # Alias `review_cadence='monthly'` without `update_cadence` is also respected
    review_cadence_entry = _make_entry(
        id='test_pack.transport.review-cadence-monthly',
        checked_on='2027-01-01',
        expires_on='2027-02-01',
    )
    del review_cadence_entry['update_cadence']
    review_cadence_entry['review_cadence'] = 'monthly'
    tier_rc, _, _, target_rc, _ = ttl_gov.compute_governed_expiry(
        review_cadence_entry, 'transport/sample.v1.json'
    )
    assert tier_rc == 'volatile_s1'
    assert target_rc == date(2027, 2, 1)

    # Unknown cadence fails closed as volatile_s1 (never extended)
    unknown_cadence = _make_entry(update_cadence='weekly', checked_on='2027-01-01', expires_on='2027-01-15')
    tier_unk, _, _, target_unk, _ = ttl_gov.compute_governed_expiry(
        unknown_cadence, 'transport/sample.v1.json'
    )
    assert tier_unk == 'volatile_s1'
    assert target_unk == date(2027, 1, 15)


@pytest.mark.parametrize(
    'extra_fields',
    [
        {'tags': ['活动目的', '单方面免签'], 'domain': 'policies_safety', 'update_cadence': 'quarterly'},
        {'tags': ['离境退税', '即买即退'], 'domain': 'services_channels', 'update_cadence': 'quarterly'},
        {'tags': ['春节', '春运'], 'domain': 'transport', 'update_cadence': 'quarterly'},
        {'volatility': 'high', 'domain': 'food_and_allergens', 'update_cadence': 'semiannual'},
        {'id': 'persona.transit.240h-visa-free-strategy', 'domain': 'corridors_decisions', 'update_cadence': 'quarterly'},
    ],
)
def test_tags_volatility_and_cross_domain_signals_classify_as_volatile_s1(extra_fields):
    entry = _make_entry(checked_on='2026-12-30', expires_on='2027-02-15', **extra_fields)
    tier, _, _, target_exp, _ = ttl_gov.compute_governed_expiry(entry, 'generic/pack.v1.json')
    assert tier == 'volatile_s1'
    assert target_exp == date(2027, 2, 15)


@pytest.mark.parametrize(
    'sf_key,sf_val,expected_exp',
    [
        ('agent_term_through', '2027-03-15', date(2027, 3, 15)),
        ('valid_through', '2027-02-20', date(2027, 2, 20)),
        ('policy_end_date', '2027-03-01', date(2027, 3, 1)),
        ('event_end_date', '2027-02-18', date(2027, 2, 18)),
        ('expires_on', '2027-02-10', date(2027, 2, 10)),
        ('trial_through', '2026-12-28', date(2026, 12, 31)),  # past deadline clamped to checked_on + 1d
    ],
)
def test_structured_hard_deadlines_never_exceeded_even_for_semi_stable_or_evergreen(
    sf_key, sf_val, expected_exp
):
    # Even a quarterly/semiannual semi_stable or evergreen entry MUST respect min(computed_ttl, hard_deadline)
    entry = _make_entry(
        domain='food_and_allergens',
        update_cadence='semiannual',
        checked_on='2026-12-30',
        expires_on='2027-01-29',
        structured_facts={sf_key: sf_val},
    )
    tier, _, _, target_exp, deadlines = ttl_gov.compute_governed_expiry(
        entry, 'food-and-allergens/sample.v1.json'
    )
    assert tier == 'evergreen'
    assert deadlines
    assert target_exp == expected_exp
    assert target_exp <= max(date(2026, 12, 31), date.fromisoformat(sf_val))


def test_non_deadline_date_keys_do_not_falsely_truncate_semi_stable_entries():
    entry = _make_entry(
        domain='transport',
        update_cadence='quarterly',
        checked_on='2026-12-30',
        expires_on='2027-02-28',
        structured_facts={
            'through_since': '2026-09-29',
            'notice_date': '2026-08-01',
        },
    )
    tier, _, policy_days, target_exp, deadlines = ttl_gov.compute_governed_expiry(
        entry, 'transport/sample.v1.json'
    )
    assert tier == 'semi_stable'
    assert policy_days == 90
    assert deadlines == []
    assert target_exp == date(2027, 3, 30)


# ---------------------------------------------------------------------------
# 2. RT-25 6 counterexample IDs: real corpus + fake-clock flip verification
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    'entry_id,expected_expires_on,day_before_active,day_expired',
    [
        ('cdx_r33.policies_safety.event-check', '2027-01-29', '2027-01-28', '2027-01-29'),
        ('cdx_s6.payments_tax_shopping.hekou-nanxi-road', '2027-01-29', '2027-01-28', '2027-01-29'),
        ('cdx_h233.transport.hangde-trial-pass', '2026-12-31', '2026-12-30', '2026-12-31'),
        ('cdx_r2.winter_ski_and_outdoor.changbaishan-ski-station-bus', '2027-01-28', '2027-01-27', '2027-01-28'),
        ('cdx_r2.winter_ski_and_outdoor.harbin-ski-service-after-change', '2027-01-28', '2027-01-27', '2027-01-28'),
        ('persona.transit.240h-visa-free-strategy', '2027-02-15', '2027-02-14', '2027-02-15'),
    ],
)
def test_rt25_six_counterexamples_restored_and_flip_expiry_on_exact_boundary(
    entry_id, expected_expires_on, day_before_active, day_expired
):
    before = dk.get_entry_by_id(entry_id, as_of=day_before_active)
    on_day = dk.get_entry_by_id(entry_id, as_of=day_expired)
    assert before is not None and on_day is not None
    assert before['ttl_tier'] == 'volatile_s1'
    assert 'ttl_governance' not in before
    assert before['expires_on'] == expected_expires_on
    assert before['is_expired'] is False
    assert on_day['is_expired'] is True


# ---------------------------------------------------------------------------
# 3. Corpus-wide audit, CNY 2027 22-entry recheck list, and idempotency
# ---------------------------------------------------------------------------

def test_corpus_audit_zero_violations_cny2027_recheck_complete_and_queue_in_sync():
    report = ttl_gov.audit_corpus(DOMAINS_ROOT, as_of='2027-02-06')
    assert report['total_entries'] == 4698
    assert report['non_volatile_expired_count'] == 0
    assert report['hard_deadline_violation_count'] == 0
    assert report['monthly_auto_extended_count'] == 0
    assert report['dirty_slugs'] == {}
    # 545 baseline + 2,050 restored S1 + 5 restored monthly S2 = 2,600 true due items on 2027-02-06
    assert report['expired_total'] == 2600
    assert report['expired_by_tier'] == {'volatile_s1': 2600}
    assert report['cny_2027_recheck_total'] == 22
    assert report['cny_2027_recheck_with_fields'] == 22

    # Exported refresh queue matches live audit & surfaces all 22 CNY 2027 entries with needs_recheck_fields
    queue_doc = json.loads(QUEUE_PATH.read_text(encoding='utf-8'))
    assert queue_doc['as_of'] == '2027-02-06'
    assert queue_doc['total_due'] == report['expired_total'] == 2600
    assert len(queue_doc['entries']) == 2600
    cny_summary = queue_doc['cny_2027_recheck_summary']
    assert cny_summary['total_entries'] == 22
    assert cny_summary['entries_with_needs_recheck_fields'] == 22
    assert len(cny_summary['entries']) == 22
    for item in cny_summary['entries']:
        assert item['id'].startswith('cny2027.')
        assert item['needs_recheck_fields'], f'{item["id"]} must declare non-empty needs_recheck_fields'


def test_apply_governance_is_idempotent_zero_drift_on_real_and_synthetic_corpus(tmp_path):
    # 1. Real corpus dry-run must report 0 modified packs
    real_dry = ttl_gov.apply_governance(DOMAINS_ROOT, dry_run=True)
    assert real_dry['modified_packs'] == 0
    assert real_dry['hard_deadline_clamped_count'] == 0

    # 2. Synthetic corpus: first apply fixes mis-extension + hard deadline; second apply is 0-diff
    pack_dir = tmp_path / 'transport'
    pack_dir.mkdir(parents=True)
    pack_path = pack_dir / 'synthetic.v1.json'
    pack_doc = {
        'version': 1,
        'domain': 'transport',
        'pack_id': 'synthetic.transport.v1',
        'generated_on': '2027-01-01',
        'entries': [
            _make_entry(
                id='synthetic.transport.monthly-bug',
                update_cadence='monthly',
                checked_on='2026-12-30',
                expires_on='2027-05-29',
                ttl_tier='semi_stable',
                ttl_governance={
                    'tier': 'semi_stable',
                    'policy_days': 150,
                    'original_expires_on': '2027-01-29',
                    'adjusted_on': '2027-01-01',
                    'reason': 'mis-extended',
                },
            ),
            _make_entry(
                id='synthetic.transport.hard-deadline',
                update_cadence='quarterly',
                checked_on='2026-12-30',
                expires_on='2027-01-29',
                structured_facts={'agent_term_through': '2027-02-20'},
            ),
        ],
    }
    pack_path.write_text(json.dumps(pack_doc, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    first = ttl_gov.apply_governance(tmp_path, dry_run=False)
    assert first['modified_packs'] == 1
    after_first = pack_path.read_text(encoding='utf-8')
    parsed = json.loads(after_first)
    by_id = {e['id']: e for e in parsed['entries']}
    assert by_id['synthetic.transport.monthly-bug']['expires_on'] == '2027-01-29'
    assert 'ttl_governance' not in by_id['synthetic.transport.monthly-bug']
    assert by_id['synthetic.transport.hard-deadline']['expires_on'] == '2027-02-20'

    second = ttl_gov.apply_governance(tmp_path, dry_run=False)
    assert second['modified_packs'] == 0
    assert pack_path.read_text(encoding='utf-8') == after_first
