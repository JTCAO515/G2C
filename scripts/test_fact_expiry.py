"""Offline checks for scripts/fact_expiry.py (#1757): changing a test entry's date raises the alarm.

Usage: python3 -B -m unittest -v scripts.test_fact_expiry
"""
from contextlib import redirect_stdout
from datetime import date, timedelta
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from scripts import fact_expiry

ROOT = fact_expiry.ROOT
AS_OF = date(2026, 12, 1)


class Fixture:
    """A copy of the real fact files, so a test changes one date and keeps every other shape."""

    def __init__(self, path):
        self.root = Path(path)
        for folder in fact_expiry.VISITOR_DIRS:
            shutil.copytree(ROOT / folder, self.root / folder)
        (self.root / fact_expiry.ARRIVAL_RULES).parent.mkdir(parents=True)
        shutil.copy(ROOT / fact_expiry.ARRIVAL_RULES, self.root / fact_expiry.ARRIVAL_RULES)
        (self.root / fact_expiry.AUTHORIZATION_DEADLINES).parent.mkdir(parents=True)
        shutil.copy(ROOT / fact_expiry.AUTHORIZATION_DEADLINES, self.root / fact_expiry.AUTHORIZATION_DEADLINES)
        self.far_future()

    def edit(self, rel, change):
        path = self.root / rel
        data = json.loads(path.read_text(encoding='utf-8'))
        change(data)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')

    def far_future(self):
        """Every date moved out of any window, so each test sees only the date it sets."""
        for folder in fact_expiry.VISITOR_DIRS:
            for path in (self.root / folder).glob('*.json'):
                self.edit(path.relative_to(self.root), lambda records: [r.update(expires_on='2099-01-01') for r in records])

        def arrival(data):
            data['checked_at'] = '2099-01-01'
            for policy in data['policies']:
                policy['checked_at'] = '2099-01-01'
                if policy.get('valid_until') is not None:
                    policy['valid_until'] = '2099-01-01'
        self.edit(fact_expiry.ARRIVAL_RULES, arrival)
        self.edit(fact_expiry.AUTHORIZATION_DEADLINES,
                  lambda d: d['deadlines'].update({k: '2099-01-01T00:00:00+08:00' for k in d['deadlines']}))

    def first_entry_file(self):
        return next((self.root / 'knowledge/visitor/entries').glob('*.json')).relative_to(self.root)

    def run(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = fact_expiry.main(['--as-of', AS_OF.isoformat(), *argv], root=self.root)
        return code, out.getvalue()


class FactExpiryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fixture = Fixture(self.tmp.name)
        env = {k: v for k, v in os.environ.items() if k != 'GITHUB_STEP_SUMMARY'}
        patcher = patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def set_entry_expiry(self, days, period=30):
        """Expire the first entry `days` after AS_OF, checked `period` days before that."""
        rel = self.fixture.first_entry_file()
        expires = AS_OF + timedelta(days=days)
        self.fixture.edit(rel, lambda records: records[0].update(
            expires_on=expires.isoformat(), checked_on=(expires - timedelta(days=period)).isoformat()))
        return rel

    def test_real_repository_data_is_readable(self):
        items = fact_expiry.collect()
        self.assertTrue(any(i.kind == 'expires' for i in items))
        self.assertTrue(any(i.kind == 'review' and i.id == 'arrival-rules' for i in items))
        self.assertTrue(any(i.kind == 'policy_end' for i in items))

    def test_quiet_when_nothing_is_due(self):
        code, out = self.fixture.run()
        self.assertEqual(code, 0)
        self.assertNotIn('::', out)

    def test_entry_due_within_14_days_warns_and_passes(self):
        for days in (1, 13, 14):
            rel = self.set_entry_expiry(days)
            code, out = self.fixture.run()
            with self.subTest(days=days):
                self.assertEqual(code, 0)
                self.assertIn(f'::warning file={rel.as_posix()},', out)
                self.assertIn(f'还剩 {days} 天', out)
                self.assertNotIn('::error', out)

    def test_entry_due_after_14_days_is_quiet(self):
        self.set_entry_expiry(15)
        code, out = self.fixture.run()
        self.assertEqual(code, 0)
        self.assertNotIn('::', out)

    def test_expired_entry_is_an_error_annotation_but_does_not_fail(self):
        for days in (0, -30):
            self.set_entry_expiry(days)
            code, out = self.fixture.run()
            with self.subTest(days=days):
                self.assertEqual(code, 0)
                self.assertIn('::error file=', out)
                self.assertIn('已过期', out)

    def test_short_review_cycle_warns_for_half_its_period(self):
        """A 14-day cycle (passport booking rules) warns in its last 7 days, not from the day it was checked."""
        for days, warns in ((13, False), (8, False), (7, True), (1, True)):
            self.set_entry_expiry(days, period=14)
            out = self.fixture.run()[1]
            with self.subTest(days=days):
                self.assertEqual('::warning' in out, warns)
        self.set_entry_expiry(1, period=1)
        self.assertIn('::warning', self.fixture.run()[1])  # never a zero-day lead
        self.set_entry_expiry(14, period=28)
        self.assertIn('::warning', self.fixture.run()[1])  # half of 28 reaches the full window

    def test_window_is_configurable(self):
        self.set_entry_expiry(20, period=60)
        self.assertNotIn('::warning', self.fixture.run()[1])
        self.assertIn('::warning', self.fixture.run('--window', '30')[1])

    def test_arrival_rules_review_and_policy_end_warn(self):
        def review_due_soon(data):
            data['checked_at'] = (AS_OF - timedelta(days=data['review_every_days'] - 5)).isoformat()
        self.fixture.edit(fact_expiry.ARRIVAL_RULES, review_due_soon)
        out = self.fixture.run()[1]
        self.assertIn('arrival-rules 将于 ' + (AS_OF + timedelta(days=5)).isoformat(), out)
        self.assertIn('还剩 5 天', out)
        self.assertIn('复核到期', out)

        def policy_ends_soon(data):
            data['checked_at'] = '2099-01-01'
            data['policies'][0]['valid_until'] = (AS_OF + timedelta(days=3)).isoformat()
        self.fixture.edit(fact_expiry.ARRIVAL_RULES, policy_ends_soon)
        code, out = self.fixture.run()
        self.assertEqual(code, 0)
        self.assertIn('政策截止', out)
        self.assertIn('还剩 4 天', out)  # the policy holds through valid_until

    def test_unreadable_date_fails_so_the_check_is_never_blind(self):
        rel = self.fixture.first_entry_file()
        for field, bad in (('expires_on', '2026-1-01'), ('expires_on', None), ('expires_on', '2026-02-30'),
                           ('checked_on', '20261101')):
            self.fixture.edit(rel, lambda records: records[0].update({field: bad}))
            code, out = self.fixture.run()
            with self.subTest(field=field, bad=bad):
                self.assertEqual(code, 1)
                self.assertIn('::error title=', out)

    def test_missing_folder_fails(self):
        shutil.rmtree(self.fixture.root / fact_expiry.VISITOR_DIRS[-1])
        self.assertEqual(self.fixture.run()[0], 1)

    def test_job_summary_lists_the_items(self):
        self.set_entry_expiry(3)
        summary = Path(self.tmp.name) / 'summary.md'
        with patch.dict(os.environ, {'GITHUB_STEP_SUMMARY': str(summary)}):
            self.assertEqual(self.fixture.run()[0], 0)
        text = summary.read_text(encoding='utf-8')
        self.assertIn('将到期', text)
        self.assertIn('提前 14 天与复核周期一半取较短者', text)

    def test_annotation_text_is_escaped(self):
        item = fact_expiry.Item('a.json', 'x%\ny', 'expires', '2026-12-02', 30)
        line = fact_expiry.annotations([], [item], as_of=AS_OF)[0]
        self.assertNotIn('\n', line)
        self.assertIn('x%25%0Ay', line)

    def test_arrival_rules_are_read_from_their_single_source(self):
        """#1730: annotations must point at the file people edit, not a generated copy."""
        from knowledge.arrival import sync_copies
        self.assertEqual(ROOT / fact_expiry.ARRIVAL_RULES, sync_copies.SOURCE)

    def test_every_served_visitor_folder_is_watched(self):
        """A new live entry folder must be added to VISITOR_DIRS; candidates and examples are not served."""
        not_served = {'candidates', 'examples', 'tool-candidates', 'place-candidates', 'reviews', 'coverage'}
        served = set()
        for path in (ROOT / 'knowledge/visitor').glob('*/*.json'):
            if path.parent.name not in not_served and '"expires_on"' in path.read_text(encoding='utf-8'):
                served.add(path.parent.relative_to(ROOT).as_posix())
        self.assertEqual(served - set(fact_expiry.VISITOR_DIRS), set())

    def test_authorization_deadlines_warn_14_days_ahead_and_gate_fails_closed(self):
        items = fact_expiry.collect()
        auth_ids = {i.id for i in items if i.kind == 'authorization'}
        self.assertEqual(auth_ids, {'authorization.hk_demo', 'authorization.mac_provider_acceptance',
                                    'authorization.oss_backup', 'authorization.supabase_test'})
        # Real repository as of 2026-12-28: technical authorization deadlines have 0 expired and 0 within 14 days!
        out = io.StringIO()
        with redirect_stdout(out):
            code = fact_expiry.main([
                '--as-of', '2026-12-28', '--scope', 'authorization', '--strict', '--fail-within-days', '14', '--json'
            ])
        self.assertEqual(code, 0, out.getvalue())
        report = json.loads(out.getvalue())
        self.assertEqual(report['expired'], [])
        self.assertEqual(report['gate_hits'], [])

        # Real repository as of 2026-12-28 (scope=all): JT-approved naturally expired `pazhou-transport`
        # is surfaced honestly in `deferred_natural_expiries` (never whitewashed, separated from actionable expired).
        out_all = io.StringIO()
        with redirect_stdout(out_all):
            code_all = fact_expiry.main(['--as-of', '2026-12-28', '--json'])
        self.assertEqual(code_all, 0, out_all.getvalue())
        report_all = json.loads(out_all.getvalue())
        self.assertNotIn('business.guangzhou.pazhou-transport', [e['id'] for e in report_all['expired']])
        self.assertEqual(
            [d['id'] for d in report_all['deferred_natural_expiries']],
            ['business.guangzhou.pazhou-transport'],
        )
        # In fixture with ONLY a deferred natural expiry, --strict & --fail-within-days 14 do NOT block CI!
        self.fixture.root.joinpath('knowledge/business').mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / 'knowledge/business/guangzhou.v1.json', self.fixture.root / 'knowledge/business/guangzhou.v1.json')
        code_def, out_def = self.fixture.run('--strict', '--fail-within-days', '14', '--json')
        self.assertEqual(code_def, 0, out_def)
        # And 14 days before 2027-05-01 (e.g. 2027-04-20), authorization gate fails closed!
        out_apr = io.StringIO()
        with redirect_stdout(out_apr):
            code_apr = fact_expiry.main([
                '--as-of', '2027-04-20', '--scope', 'authorization', '--strict', '--fail-within-days', '14', '--json'
            ])
        self.assertEqual(code_apr, 2, out_apr.getvalue())

        # Fixture: moving mac_provider_acceptance to 14 days ahead warns and trips --fail-within-days 14.
        due_14 = (AS_OF + timedelta(days=14)).isoformat() + 'T00:00:00+08:00'
        self.fixture.edit(fact_expiry.AUTHORIZATION_DEADLINES,
                          lambda d: d['deadlines'].update(mac_provider_acceptance=due_14))
        code, text = self.fixture.run()
        self.assertEqual(code, 0)
        self.assertIn('授权到期', text)
        self.assertIn('authorization.mac_provider_acceptance', text)
        self.assertIn('还剩 14 天', text)
        code, text = self.fixture.run('--fail-within-days', '14', '--json')
        self.assertEqual(code, 2)
        self.assertEqual([h['id'] for h in json.loads(text)['gate_hits']], ['authorization.mac_provider_acceptance'])
        # 15 days ahead does not trip --fail-within-days 14.
        due_15 = (AS_OF + timedelta(days=15)).isoformat() + 'T00:00:00+08:00'
        self.fixture.edit(fact_expiry.AUTHORIZATION_DEADLINES,
                          lambda d: d['deadlines'].update(mac_provider_acceptance=due_15))
        self.assertEqual(self.fixture.run('--fail-within-days', '14')[0], 0)
        # Malformed timestamp fails closed with exit code 1.
        self.fixture.edit(fact_expiry.AUTHORIZATION_DEADLINES,
                          lambda d: d['deadlines'].update(mac_provider_acceptance='2027-01-01'))
        self.assertEqual(self.fixture.run()[0], 1)


if __name__ == '__main__':
    unittest.main()
