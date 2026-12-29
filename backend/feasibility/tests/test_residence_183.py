"""Build 112-B (#B04 G2C Living): Unit tests for Z/X/Q/S residence permit renewal & 183-day stay calculator."""
from datetime import date, datetime, timezone

import pytest

from cj_feasibility import residence_183 as r183


def test_183_day_exact_threshold_non_leap_year_2026():
    # Non-leap year 2026: Jan(31)+Feb(28)+Mar(31)+Apr(30)+May(31)+Jun(30) = 181 days.
    # Through Jul 1 = 182 days (1 day left); through Jul 2 = 183 days (threshold reached).
    day_182 = r183.calculate_183_day_stay(
        [r183.StayInterval(date(2026, 1, 1), date(2026, 7, 1))],
        calendar_year=2026,
        as_of=date(2026, 7, 1),
    )
    assert day_182.cumulative_days == 182
    assert day_182.days_remaining_before_183 == 1
    assert not day_182.reached_183
    assert day_182.status == 'critical'
    assert day_182.full_24h_interior_days == 180

    day_183 = r183.calculate_183_day_stay(
        [r183.StayInterval(date(2026, 1, 1), date(2026, 7, 2))],
        calendar_year=2026,
        as_of=date(2026, 7, 2),
    )
    assert day_183.cumulative_days == 183
    assert day_183.days_remaining_before_183 == 0
    assert day_183.reached_183
    assert day_183.status == 'threshold_reached'
    assert day_183.projected_183_date is None


def test_183_day_leap_year_2028_and_cross_year_clipping():
    # Leap year 2028: Jan(31)+Feb(29)+Mar(31)+Apr(30)+May(31)+Jun(30) = 182 days -> Jul 1 is day 183!
    report = r183.calculate_183_day_stay(
        [r183.StayInterval(date(2027, 12, 20), date(2028, 7, 1))],
        calendar_year=2028,
        as_of=date(2028, 7, 1),
    )
    assert report.cumulative_days == 183
    assert report.reached_183
    # Started before 2028 so Jan 1 is a full 24h day; exit on Jul 1 is partial -> 182 full-24h days.
    assert report.full_24h_interior_days == 182


def test_183_day_merges_overlapping_intervals_and_projects_open_stay():
    intervals = [
        r183.StayInterval(date(2026, 1, 10), date(2026, 2, 10)),  # 32 days
        r183.StayInterval(date(2026, 2, 1), date(2026, 2, 20)),   # overlaps -> merged Jan 10..Feb 20 = 42 days
        r183.StayInterval(date(2026, 5, 1), None),                # ongoing as of Jun 10 -> 41 days
    ]
    report = r183.calculate_183_day_stay(
        intervals,
        calendar_year=2026,
        as_of=date(2026, 6, 10),
        locale='zh',
    )
    assert report.merged_interval_count == 2
    assert report.cumulative_days == 42 + 41
    assert report.days_remaining_before_183 == 100
    assert report.currently_in_china is True
    assert report.projected_183_date == date(2026, 9, 18)  # Jun 10 + 100 days
    assert report.status == 'low'
    assert report.notices['china_has_digital_nomad_visa'] is False
    assert report.notices['visa_free_30_allows_local_employment'] is False
    assert report.notices['is_legal_or_tax_advice'] is False
    assert '数字游民签证' in str(report.notices['no_digital_nomad_visa_notice'])


def test_183_day_rejects_invalid_intervals_and_years():
    with pytest.raises(ValueError, match='exit_date_before_entry_date'):
        r183.StayInterval(date(2026, 5, 10), date(2026, 5, 9))
    with pytest.raises(ValueError, match='calendar_year_invalid'):
        r183.calculate_183_day_stay([], calendar_year=1999, as_of=date(2026, 5, 1))
    with pytest.raises(TypeError):
        r183.calculate_183_day_stay([], calendar_year=2026, as_of='2026-05-01')  # type: ignore[arg-type]


@pytest.mark.parametrize('permit_input,expected_cat', [
    ('Z', 'Z'),
    ('z-work', 'Z'),
    ('X', 'X'),
    ('X1', 'X'),
    ('Q', 'Q'),
    ('Q1', 'Q'),
    ('S', 'S'),
    ('S1', 'S'),
])
def test_residence_permit_30_day_advance_renewal_window(permit_input, expected_cat):
    expiry = date(2026, 10, 31)
    # 31 days before expiry -> upcoming_soon, renewal window not yet open
    r31 = r183.evaluate_residence_permit(permit_input, expiry, as_of=date(2026, 9, 30))
    assert r31.permit_type == expected_cat
    assert r31.days_remaining == 31
    assert r31.recommended_apply_by == date(2026, 10, 1)
    assert r31.renewal_window_open is False
    assert r31.status == 'upcoming_soon'

    # Exactly 30 days before expiry -> statutory 30-day renewal window opens!
    r30 = r183.evaluate_residence_permit(
        permit_input,
        expiry,
        as_of=date(2026, 10, 1),
        now=datetime(2026, 10, 1, 0, 0, tzinfo=timezone.utc),  # 08:00 Beijing -> 09:00 reminder still future
    )
    assert r30.days_remaining == 30
    assert r30.renewal_window_open is True
    assert r30.status == 'renewal_window'
    offsets = [rem['facts']['days_before_expiry'] for rem in r30.reminders]
    assert offsets == [30, 14, 7, 1]
    assert r30.reminders[0]['fire_at'] == '2026-10-01T09:00:00+08:00'

    # 7 days before expiry -> urgent
    r7 = r183.evaluate_residence_permit(permit_input, expiry, as_of=date(2026, 10, 24))
    assert r7.status == 'urgent'
    assert r7.renewal_window_open is True

    # 1 day past expiry -> expired
    expired = r183.evaluate_residence_permit(permit_input, expiry, as_of=date(2026, 11, 1))
    assert expired.is_expired is True
    assert expired.renewal_window_open is False
    assert expired.status == 'expired'
    assert expired.reminders[0]['level'] == 'ask'
    assert expired.reminders[0]['facts']['days_overdue'] == 1


def test_residence_permit_rejects_unknown_type_and_naive_now():
    with pytest.raises(ValueError, match='unsupported_permit_type'):
        r183.evaluate_residence_permit('DIGITAL_NOMAD', date(2026, 12, 31), as_of=date(2026, 10, 1))
    with pytest.raises(TypeError, match='aware datetime'):
        r183.evaluate_residence_permit('Z', date(2026, 12, 31), as_of=date(2026, 10, 1), now=datetime(2026, 10, 1, 8))


def test_eight_language_compliance_notices_and_honest_guard():
    seen_nomad = set()
    seen_disclaimer = set()
    for loc in ('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko', 'de'):
        notices = r183.compliance_notices(loc)
        assert notices['locale'] == loc
        assert notices['china_has_digital_nomad_visa'] is False
        assert notices['visa_free_30_allows_local_employment'] is False
        assert notices['is_legal_or_tax_advice'] is False
        seen_nomad.add(notices['no_digital_nomad_visa_notice'])
        seen_disclaimer.add(notices['non_legal_non_tax_disclaimer'])
        r183.assert_honest_living_compliance(str(notices['no_digital_nomad_visa_notice']))
        r183.assert_honest_living_compliance(str(notices['non_legal_non_tax_disclaimer']))
    assert len(seen_nomad) == 8
    assert len(seen_disclaimer) == 8

    for bad in (
        '免签可以在华本地受雇工作',
        '中国已推出数字游民签证',
        'Work locally on 30-day visa-free stay',
        'Official China digital nomad visa available now',
        'Guaranteed tax exemption with binding legal advice',
    ):
        with pytest.raises(r183.ResidenceComplianceError):
            r183.assert_honest_living_compliance(bad)
