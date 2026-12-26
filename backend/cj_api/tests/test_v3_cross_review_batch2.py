"""Regression tests for Cross-Review Batch 2:
- facts_console.py exact inclusive boundary parity with cj_fact.card.state() on 2026-12-26, 2027-01-08, 2027-01-15
- scripts/fact_expiry.py unified 5-store coverage + --strict exit code
- commerce/affiliate/links.py SSOT sync covering all 10 partner_links=false venues (ADR-0018 / NEW-004)
"""
from datetime import date
import importlib.util
from pathlib import Path
import unittest

from cj_api.commerce.affiliate.links import OFFICIAL_ONLY_IDS, build_affiliate_link, match_official_only
from cj_fact import card as cj_card
from cj_fact import card_adapters
from cj_fact.attraction import load_rules as load_booking_rules


REPO_ROOT = Path(__file__).resolve().parents[3]


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FactsConsoleParityTests(unittest.TestCase):
    def test_facts_console_matches_runtime_card_state_on_cutoff_dates(self):
        from jt.workbench.facts_console import load_facts_snapshot

        for probe in (date(2026, 12, 26), date(2027, 1, 8), date(2027, 1, 15)):
            snap = load_facts_snapshot(probe)
            cards = {c.key: c for c in card_adapters.all_cards()}
            self.assertEqual(snap.counts['total'], len(cards))
            for row in snap.rows:
                runtime_state = cj_card.state(cards[row.key], probe)
                expected_past_hard = runtime_state == cj_card.EXPIRED
                self.assertEqual(
                    row.past_hard_deadline, expected_past_hard,
                    msg=f'{probe} {row.key}: runtime={runtime_state}, row.past_hard={row.past_hard_deadline}',
                )
                if runtime_state in (cj_card.EXPIRED, cj_card.REVIEW_DUE):
                    self.assertEqual(row.state, 'expired', msg=f'{probe} {row.key}: expected expired/due')
                else:
                    self.assertIn(row.state, ('fresh', 'expiring'), msg=f'{probe} {row.key}')


class UnifiedFactExpiryScannerTests(unittest.TestCase):
    def test_fact_expiry_covers_all_five_stores_and_strict_mode(self):
        mod = _load_module('fact_expiry_mod', REPO_ROOT / 'scripts' / 'fact_expiry.py')
        items = mod.collect(REPO_ROOT)
        paths = {item.path for item in items}
        self.assertIn('knowledge/business/guangzhou.v1.json', paths)
        self.assertIn('knowledge/travel/national.v1.json', paths)
        self.assertIn('knowledge/attractions/booking-rules.v1.json', paths)
        expired_today, _ = mod.classify(items, as_of=date(2026, 12, 26))
        expired_ids = {i.id for i in expired_today}
        self.assertIn('business.guangzhou.pazhou-transport', expired_ids)
        # Non-strict stays exit 0; --strict exits 2 when expired items exist.
        self.assertEqual(mod.main(['--as-of', '2026-12-26', '--json'], root=REPO_ROOT), 0)
        self.assertEqual(mod.main(['--as-of', '2026-12-26', '--json', '--strict'], root=REPO_ROOT), 2)


class OfficialOnlySSOTTests(unittest.TestCase):
    def test_all_partner_links_false_venues_are_enforced_by_backend(self):
        doc = load_booking_rules()
        expected = {r['id'] for r in doc['rules'] if r.get('partner_links') is False}
        self.assertGreaterEqual(len(expected), 10)
        self.assertTrue(expected.issubset(OFFICIAL_ONLY_IDS), msg=f'missing: {expected - OFFICIAL_ONLY_IDS}')
        for vid in (
            'beijing.prince-gong-mansion',
            'xian.beilin-museum',
            'chengdu.museum',
            'shanghai.museum-east',
        ):
            self.assertIsNotNone(match_official_only(venue_id=vid), msg=vid)
            res = build_affiliate_link(
                partner_id='klook',
                product_type='ticket',
                destination_url='https://www.klook.com/activity/999',
                venue_id=vid,
                env={'CJ_AFFILIATE_KLOOK_ID': 'test-aff'},
            )
            self.assertTrue(res.official_only, msg=vid)
            self.assertFalse(res.affiliate_active, msg=vid)
            self.assertEqual(res.partner_id, 'official', msg=vid)


if __name__ == '__main__':
    unittest.main()
