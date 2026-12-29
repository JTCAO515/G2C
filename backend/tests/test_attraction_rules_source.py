"""The App's attraction booking table is generated from the one JSON source (#1755)."""
import copy
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location('attraction_rules', ROOT / 'knowledge/attractions/generate_ios.py')
rules = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rules)


def test_committed_swift_table_is_exactly_the_generated_one():
    doc = rules.load()
    assert rules.SWIFT.read_text(encoding='utf-8') == rules.render(doc), \
        'LioAttractionBookingRules.swift differs from booking-rules.v1.json; run knowledge/attractions/generate_ios.py'


def test_review_period_matches_the_app_constant():
    assert rules.load()['review_days'] == rules.app_review_days()


def test_every_rule_has_sources_a_check_day_and_both_languages():
    for rule in rules.load()['rules']:
        assert rule['sources'] and rule['checked_on'] >= '2026-11-01', rule['id']
        assert len(rule['limits']['en']) == len(rule['limits']['zh']), rule['id']
        assert len(rule['notes']['en']) == len(rule['notes']['zh']), rule['id']


def _broken(tmp_path, change):
    doc = json.loads(rules.SOURCE.read_text(encoding='utf-8'))
    change(doc['rules'][0])
    path = tmp_path / 'rules.json'
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
    return path


@pytest.mark.parametrize('change', [
    lambda r: r.update(sources=[]),
    lambda r: r.update(checked_on='2026-13-01'),
    lambda r: r.update(release_time='20:00', window_days=None),
    lambda r: r.update(requirement='not_required'),  # keeps a window and release time
    lambda r: r['notes']['zh'].pop(),
    lambda r: r.update(closed_weekdays=['funday']),
    lambda r: r.update(aliases=['Shanghai Museum']),  # already another rule's alias
    lambda r: r['sources'].append('ftp://example.invalid/x'),
    lambda r: r.update(extra=True),
])
def test_invalid_source_is_rejected(tmp_path, change):
    with pytest.raises(rules.Invalid):
        rules.load(_broken(tmp_path, change))


def test_a_changed_fact_without_regeneration_is_detected(tmp_path):
    doc = copy.deepcopy(rules.load())
    doc['rules'][0]['window_days'] += 1
    assert rules.render(doc) != rules.SWIFT.read_text(encoding='utf-8')


def test_d05_cross_platform_booking_rules_are_in_sync_across_server_ios_android_web():
    """D05: canonical booking-rules.v1.json matches server, iOS Swift, Android sights.json, and Web snapshot."""
    canonical = rules.load()
    server_doc = json.loads(rules.SERVER_COPY.read_text(encoding='utf-8'))
    android_doc = json.loads(rules.ANDROID_COPY.read_text(encoding='utf-8'))
    web_snapshot = json.loads(
        (ROOT / 'web/src/data/facts/attraction_booking_rules.snapshot.json').read_text(encoding='utf-8')
    )

    assert len(canonical['rules']) == 49
    assert server_doc == canonical
    assert android_doc == canonical
    # Web snapshot stays strictly frozen in KB-Ingest-1 (zero-diff `web/` boundary until follow-up Web PR
    # rebuilds Astro `/tickets/<slug>` pages): verify exact field-level subset parity for all 15 Web rules.
    assert web_snapshot['version'] == canonical['version']
    assert web_snapshot['review_days'] == canonical['review_days']
    canonical_by_id = {r['id']: r for r in canonical['rules']}
    assert len(web_snapshot['rules']) == 15
    for web_rule in web_snapshot['rules']:
        assert web_rule['id'] in canonical_by_id, f'web rule missing from canonical: {web_rule["id"]}'
        assert web_rule == canonical_by_id[web_rule['id']], f'web snapshot drifted on {web_rule["id"]}'
    assert rules.ANDROID_COPY.read_text(encoding='utf-8').strip() == rules.render_android(canonical)
    assert rules.main(['--check']) == 0

    # Specifically confirm previously lagging Android rule (chengdu.panda-base) is synced to canonical.
    panda = next(r for r in android_doc['rules'] if r['id'] == 'chengdu.panda-base')
    assert panda['checked_on'] == '2026-12-26'
    assert any('80,000' in line for line in panda['limits']['en'])
    assert not any('85,000' in line for line in panda['limits']['en'])
    assert any('8 万人次' in line for line in panda['limits']['zh'])

    # Confirm Android Guides.kt reads review_days from sights.json and forwards it to freshRule/releasePreview.
    guides_kt = (ROOT / 'android/app/src/debug/kotlin/cn/go2china/android/hk/tools/Guides.kt').read_text(encoding='utf-8')
    logic_kt = (ROOT / 'android/app/src/main/kotlin/cn/go2china/android/hk/tools/ToolkitLogic.kt').read_text(encoding='utf-8')
    assert 'root.int("review_days"' in guides_kt
    assert 'freshRule(checked, today(), reviewDays)' in guides_kt
    assert 'releasePreview(checked, date, window,' in guides_kt and 'reviewDays)' in guides_kt
    assert 'DEFAULT_REVIEW_DAYS = 30L' in logic_kt
    assert 'now < checked.plusDays(reviewDays)' in logic_kt


def test_d05_thirty_day_expiry_boundary_parity_between_fact_lookup_and_planner():
    """D05: cj_fact.attraction and DualTrackPlanner share the exact same 30-day review_due boundary."""
    from datetime import date, timedelta
    import sys

    sys.path.insert(0, str(ROOT / 'backend'))
    sys.path.insert(0, str(ROOT / 'backend/fact'))
    from cj_fact import attraction
    from cj_api.lio_v4_planner import DualTrackPlanner

    doc = attraction.load_rules()
    planner = DualTrackPlanner()

    for rule in doc['rules']:
        if rule['partner_links'] is not False:
            continue
        checked = date.fromisoformat(rule['checked_on'])
        due = checked + timedelta(days=doc['review_days'])
        day_29 = due - timedelta(days=1)

        # Day 29: fresh in BOTH regular fact lookup and planner neutrality gate.
        assert attraction.match(doc, rule['name']['zh'], today=day_29) is not None
        fresh_dec = planner.verify_official_venue_neutrality(rule['id'], sold_out=True, reference_date=day_29)
        assert fresh_dec.booking_rule_stale is False
        assert fresh_dec.effective_release_time == rule['release_time']
        if rule['release_time']:
            assert rule['release_time'] in (fresh_dec.sold_out_guidance_zh or '')
            assert rule['release_time'] in (fresh_dec.sold_out_guidance_en or '')

        # Day 30 (exact review_due): withheld in BOTH regular fact lookup AND planner sold-out guidance!
        assert attraction.match(doc, rule['name']['zh'], today=due) is None
        stale_dec = planner.verify_official_venue_neutrality(rule['id'], sold_out=True, reference_date=due)
        assert stale_dec.official_exclusive is True
        assert stale_dec.booking_rule_stale is True
        assert stale_dec.effective_release_time is None
        assert stale_dec.effective_window_days is None
        if rule['release_time']:
            assert rule['release_time'] not in (stale_dec.sold_out_guidance_zh or '')
            assert rule['release_time'] not in (stale_dec.sold_out_guidance_en or '')
        assert '复核期' in (stale_dec.sold_out_guidance_zh or '')
        assert 'due for review' in (stale_dec.sold_out_guidance_en or '')
