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
    official_only_count = 0
    for rule in rules.load()['rules']:
        assert rule['sources'] and rule['checked_on'] >= '2026-11-01', rule['id']
        assert all(url.startswith('https://') for url in rule['sources']), rule['id']
        assert rule['official_channel']['url'].startswith('https://'), rule['id']
        assert type(rule['partner_links']) is bool and type(rule['official_only']) is bool, rule['id']
        assert rule['official_only'] is (not rule['partner_links']), rule['id']
        if rule['official_only']:
            official_only_count += 1
        assert len(rule['limits']['en']) == len(rule['limits']['zh']), rule['id']
        assert len(rule['notes']['en']) == len(rule['notes']['zh']), rule['id']
    assert official_only_count == 30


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
    lambda r: r['sources'].append('http://example.invalid/x'),
    lambda r: r.update(official_only=r['partner_links']),
    lambda r: r.pop('official_only'),
    lambda r: r.update(dual_verified='yes'),
    lambda r: r.update(extra=True),
])
def test_invalid_source_is_rejected(tmp_path, change):
    with pytest.raises(rules.Invalid):
        rules.load(_broken(tmp_path, change))


def test_batch8_dual_verified_39_and_10_venue_adjudications():
    """#2740: 39 consensus dual-verified gold venues + 10-venue blind adjudication updates while preserving 30 official_only."""
    doc = rules.load()
    by_id = {r['id']: r for r in doc['rules']}
    assert len(by_id) == 49
    assert sum(1 for r in doc['rules'] if r.get('dual_verified') is True) == 39
    assert sum(1 for r in doc['rules'] if r['official_only'] is True) == 30

    wenya = by_id['suzhou.zhuozheng-wenya-night']
    assert wenya['closed_weekdays'] == ['monday']
    assert wenya['open_on_public_holidays'] is True
    assert 'https://wglj.suzhou.gov.cn/szwhgdhlyj/yeyuan/202609/e60613bccec042c0812b1bd8ca7db12b.shtml' in wenya['sources']
    assert 'https://ylj.suzhou.gov.cn/szsylj/kfsj/wztt.shtml' in wenya['sources']
    assert wenya['checked_on'] == '2026-12-30'

    tiantan = by_id['beijing.temple-of-heaven']
    assert tiantan['closed_weekdays'] == []
    assert 'https://www.tiantanpark.cn/guide_service.html' in tiantan['sources']
    assert any('周一闭馆' in n for n in tiantan['notes']['zh'])

    qin = by_id['xian.qin-mausoleum-museum']
    assert qin['checked_on'] == '2026-12-26'
    assert qin['official_only'] is False and qin['partner_links'] is True
    assert any('境外融合服务平台' in n for n in qin['notes']['zh'])
    assert all('未授权第三方' not in n for n in qin['notes']['zh'])
    assert any('bmy.com.cn' in n for n in qin['notes']['en'])
    assert all('does not authorize third-party' not in n for n in qin['notes']['en'])


def test_kb_audit_fix_49_audited_booking_rule_corrections():
    """#2740: spot-check the 13 audited booking conflicts + confirmed broken-link replacement."""
    by_id = {r['id']: r for r in rules.load()['rules']}

    sun = by_id['nanjing.sun-yat-sen-mausoleum']
    assert sun['window_days'] is None and sun['release_time'] is None
    assert any('墓室' in n and '不' in n for n in sun['notes']['zh'])

    gulangyu = by_id['xiamen.gulangyu-ferry']
    assert gulangyu['window_days'] == 15 and gulangyu['release_time'] == '09:00'
    assert any('17:30' in n and '17:50' in n for n in gulangyu['notes']['zh'])

    lingyin = by_id['hangzhou.lingyin-feilaifeng']
    assert lingyin['window_days'] == 7 and lingyin['release_time'] == '08:00'
    assert any('不含当天' in n for n in lingyin['notes']['zh'])
    assert any('20:00' in n for n in lingyin['notes']['zh'])

    zj = by_id['hangzhou.zhejiang-provincial-museum']
    assert zj['requirement'] == 'not_required' and zj['passport'] == 'not_stated'

    potala = by_id['lhasa.potala-palace']
    assert potala['closed_weekdays'] == ['monday'] and potala['open_on_public_holidays'] is True
    assert potala['window_days'] is None
    assert all('tibetcti.com' not in u for u in potala['sources'])

    harbin = by_id['harbin.ice-and-snow-world']
    assert harbin['window_days'] is None

    summer = by_id['beijing.summer-palace']
    assert summer['requirement'] == 'booking_or_on_site'
    assert summer['window_days'] is None and summer['release_time'] is None
    assert all('summerpalace-china.com' not in u for u in summer['sources'])

    henan = by_id['zhengzhou.henan-museum']
    assert henan['window_days'] == 5 and henan['release_time'] == '17:00'
    assert any('当天预约' in n for n in henan['notes']['zh'])

    li_river = by_id['guilin.li-river-cruise']
    assert li_river['window_days'] is None

    laoshan = by_id['qingdao.laoshan-scenic-area']
    assert laoshan['requirement'] == 'required' and laoshan['window_days'] == 7

    three_gorges = by_id['chongqing.three-gorges-museum']
    assert three_gorges['requirement'] == 'not_required'
    assert any('16:00' in n and '16:30' in n for n in three_gorges['notes']['zh'])

    dazu = by_id['chongqing.dazu-rock-carvings']
    assert dazu['requirement'] == 'booking_or_on_site' and dazu['window_days'] is None
    assert any('人工售票处' in n for n in dazu['notes']['zh'])

    dujiangyan = by_id['chengdu.dujiangyan-irrigation-system']
    assert dujiangyan['requirement'] == 'booking_or_on_site' and dujiangyan['window_days'] is None
    assert any('17:30' in n and '17:00' in n for n in dujiangyan['notes']['zh'])

    liangzhu = by_id['hangzhou.liangzhu-archaeological-ruins']
    assert 'https://www.liangzhusite.com/class/2/index.html' in liangzhu['sources']
    assert all('lzmuseum.cn/ZuiXinGongGao/2024934396935.html' not in u for u in liangzhu['sources'])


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
    # Web snapshot covers all 49 canonical rules (PR-W2) with explicit ADR-0018 commercial_policy metadata.
    assert web_snapshot['version'] == canonical['version']
    assert web_snapshot['review_days'] == canonical['review_days']
    assert web_snapshot['total_rules'] == 49
    assert web_snapshot['official_only_count'] == 30
    canonical_by_id = {r['id']: r for r in canonical['rules']}
    assert len(web_snapshot['rules']) == 49
    assert {r['id'] for r in web_snapshot['rules']} == set(canonical_by_id)
    official_only_web = 0
    for web_rule in web_snapshot['rules']:
        expected = dict(canonical_by_id[web_rule['id']])
        is_official_only = bool(expected.get('official_only') is True or expected.get('partner_links') is False)
        expected['official_only'] = is_official_only
        expected['partner_links'] = False if is_official_only else bool(expected.get('partner_links'))
        expected['commercial_policy'] = (
            'official_only_zero_commission' if is_official_only else 'official_primary_optional_partner'
        )
        if is_official_only:
            official_only_web += 1
        assert web_rule == expected, f'web snapshot drifted on {web_rule["id"]}'
    assert official_only_web == 30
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
