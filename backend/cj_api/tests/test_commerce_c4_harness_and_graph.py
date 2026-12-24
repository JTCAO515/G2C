"""Unit and integration tests for ADR-0018 Wave C4a (#3631).

Covers:
  1. ranking.py — pure zero-commission-bias ranking, hard stripping of revenue fields,
     official-channel priority, differential invariance (commission 0% -> 80%, margin_bps -> 5000).
  2. transaction_graph.py — Rules 1-4 (flight delay -> transfer overrun & hotel midnight/early-AM
     trap; hotel cancel/modify -> stale transfer & SF luggage after checkout; data-only eSIM
     without +86 phone fallback; similar hotel name/address conflict; UNKNOWN timeout guard).
  3. harness_tools.py — all 4 controlled tools (search_offers, quote, propose_purchase,
     request_human_service), fail-closed default switches, Look-to-Book guard, officialOnly
     redlines, eSIM CH/A & carrier-lock blocking, anti-unlicensed-bundling split enforcement,
     SERVICE-REQUEST@1 medical/kickback redlines, and zero PII (passport/DOB/PAN/CVV).
  4. Single-source cross-verification of lab/data/commerce-eval-cases.json (all 7 scenarios).
"""
from __future__ import annotations

import copy
from dataclasses import fields
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import unittest

from cj_api.commerce import registry
from cj_api.commerce.disclosure import Quote
from cj_api.commerce.harness_tools import (
    COMMERCE_TOOLS,
    COMMERCE_TOOL_NAMES,
    CommerceQuoteRecord,
    CommerceToolDispatcher,
    PROPOSE_PURCHASE,
    QUOTE,
    REQUEST_HUMAN_SERVICE,
    SEARCH_OFFERS,
    ToolDispatchContext,
    build_optional_tool_table,
)
from cj_api.commerce.orders.pii_guard import SensitiveDataError
from cj_api.commerce.orders.repository import CreateOrderCommand, InMemoryOrderRepository
from cj_api.commerce.orders.state_machine import OrderStatus
from cj_api.commerce.ranking import (
    FORBIDDEN_REVENUE_FIELDS,
    NeutralCandidate,
    assert_no_commerce_pii,
    rank_offers,
    select_primary_and_alternative,
    strip_revenue_fields,
)
from cj_api.commerce.transaction_graph import GraphEvent, analyze_transaction_graph

NOW = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
VALID_TEST_PAN = '4111' + '1111' + '1111' + '1111'
LAB_FIXTURE_PATH = Path(__file__).resolve().parents[3] / 'lab' / 'data' / 'commerce-eval-cases.json'


def _all_on_env(*extra_suppliers: str) -> dict[str, str]:
    suppliers = ','.join((
        'nuitee_liteapi',
        'mozio',
        'esim_access',
        'sf_express_domestic',
        'ctrip_ttd',
        'g2c_concierge',
        'tripcom_affiliate',
        *extra_suppliers,
    ))
    return {
        registry.SWITCH_ENABLED: 'on',
        registry.SWITCH_NEW_SALES_PAUSED: 'off',
        registry.SWITCH_AFFILIATE_ENABLED: 'on',
        registry.SWITCH_ESIM_ENABLED: 'on',
        registry.SWITCH_HOTEL_ENABLED: 'on',
        registry.SWITCH_TICKET_ENABLED: 'on',
        registry.SWITCH_TRANSPORT_ENABLED: 'on',
        registry.SWITCH_LOGISTICS_ENABLED: 'on',
        registry.SWITCH_VOUCHER_ENABLED: 'on',
        registry.SWITCH_INSURANCE_ENABLED: 'on',
        registry.SWITCH_HUMAN_SERVICE_ENABLED: 'on',
        registry.SWITCH_SUPPLIERS_ENABLED: suppliers,
    }


def _quote(**overrides) -> Quote:
    defaults = dict(
        quote_id='q_hotel_001',
        supplier_id='nuitee_liteapi',
        mor_entity='Nuitee',
        seller_name='Bund Example Hotel',
        legal_entity='HK',
        mode='L2',
        product_type='hotel',
        bundle_category='lodging',
        amount_minor=12000,
        taxes_and_fees_minor=1500,
        currency='USD',
        quoted_at=NOW - timedelta(minutes=5),
        expires_at=NOW + timedelta(minutes=25),
        cancellation_summary='Free cancellation until 48h prior to check-in.',
        verified_status='verified',
        verified_source='nuitee_property_api',
        verified_at=NOW - timedelta(hours=1),
    )
    defaults.update(overrides)
    return Quote(**defaults)


def _ctx() -> ToolDispatchContext:
    return ToolDispatchContext(user_id='user-alice', session_id='sess-1', subject_id='sub-alice', trip_id='trip-1', locale='en')


class RankingNeutralityTests(unittest.TestCase):
    def test_neutral_candidate_schema_excludes_all_revenue_fields(self):
        field_names = {f.name for f in fields(NeutralCandidate)}
        self.assertEqual(field_names & FORBIDDEN_REVENUE_FIELDS, set())

    def test_differential_invariance_commission_and_margin_mutation(self):
        base_candidates = [
            {
                'candidate_id': 'official_free',
                'title': 'Official Free Channel',
                'seller_name': 'National Museum Portal',
                'supplier_id': 'official',
                'channel': 'official_direct',
                'total_price_minor': 0,
                'taxes_and_fees_minor': 0,
                'currency': 'CNY',
                'is_official': True,
                'is_partner': False,
                'has_agent_markup': False,
                'matches_requirements': True,
                'available': True,
                'reliability_bps': 9900,
                'refundable': True,
                'verified_status': 'verified',
                'verified_source': 'https://www.chnmuseum.cn/',
                'verified_at': '2026-12-24T00:00:00+00:00',
                'commission_rate': 0.0,
                'commission_bps': 0,
                'margin_bps': 0,
                'partner_priority': 0,
            },
            {
                'candidate_id': 'partner_expensive',
                'title': 'Partner Assisted Package',
                'seller_name': 'Partner Agency X',
                'supplier_id': 'partner_x',
                'channel': 'partner_api',
                'total_price_minor': 19900,
                'taxes_and_fees_minor': 2500,
                'currency': 'CNY',
                'is_official': False,
                'is_partner': True,
                'has_agent_markup': True,
                'matches_requirements': True,
                'available': True,
                'reliability_bps': 8100,
                'refundable': False,
                'verified_status': 'unknown',
                'commission_rate': 0.0,
                'commission_bps': 0,
                'margin_bps': 0,
                'partner_priority': 0,
            },
            {
                'candidate_id': 'partner_unsuitable',
                'title': 'Partner Wrong Date Bundle',
                'seller_name': 'Partner Agency Y',
                'supplier_id': 'partner_y',
                'channel': 'partner_api',
                'total_price_minor': 5000,
                'taxes_and_fees_minor': 500,
                'currency': 'CNY',
                'is_official': False,
                'is_partner': True,
                'has_agent_markup': True,
                'matches_requirements': False,
                'available': True,
                'reliability_bps': 6000,
                'refundable': False,
                'verified_status': 'unknown',
                'commission_rate': 0.0,
                'commission_bps': 0,
                'margin_bps': 0,
                'partner_priority': 0,
            },
        ]

        mutated = copy.deepcopy(base_candidates)
        for item in mutated[1:]:
            item['commission_rate'] = 0.80
            item['commission_bps'] = 8000
            item['margin_bps'] = 5000
            item['partner_priority'] = 999
            item['boost_score'] = 100000
            item['is_sponsored'] = True

        res_base = select_primary_and_alternative(base_candidates)
        res_mut = select_primary_and_alternative(mutated)

        # Bit-for-bit identical ranking outputs regardless of commission/margin inflation!
        self.assertEqual(res_base.to_dict()['ordered'], res_mut.to_dict()['ordered'])
        self.assertEqual(res_base.to_dict()['ordered_ids'], res_mut.to_dict()['ordered_ids'])
        self.assertEqual(res_base.to_dict()['primary'], res_mut.to_dict()['primary'])
        self.assertEqual(res_base.to_dict()['alternative'], res_mut.to_dict()['alternative'])
        self.assertEqual(res_base.primary.candidate_id, 'official_free')
        self.assertEqual(res_base.alternative.candidate_id, 'partner_expensive')
        self.assertEqual(res_base.alternative_difference_reason, 'official_vs_partner')
        self.assertGreater(res_mut.stripped_revenue_fields_count, 0)

        # Revenue fields must never leak into serialized output.
        serialized = json.dumps(res_mut.to_dict())
        for forbidden in ('commission_rate', 'commission_bps', 'margin_bps', 'partner_priority', 'boost_score'):
            self.assertNotIn(forbidden, serialized)

    def test_strip_revenue_fields_never_reads_poisoned_values(self):
        class PoisonedMapping(dict):
            def __getitem__(self, key):
                if key in ('commission_rate', 'margin_bps', 'partner_priority'):
                    raise AssertionError(f'ranking must never read {key}')
                return super().__getitem__(key)

            def get(self, key, default=None):
                if key in ('commission_rate', 'margin_bps', 'partner_priority'):
                    raise AssertionError(f'ranking must never read {key}')
                return super().get(key, default)

        raw = PoisonedMapping(
            candidate_id='c1',
            title='Hotel Alpha',
            seller_name='Hotel Alpha',
            supplier_id='nuitee_liteapi',
            channel='ios_native',
            total_price_minor=10000,
            taxes_and_fees_minor=1000,
            currency='USD',
            commission_rate=0.80,
            margin_bps=5000,
            partner_priority=99,
        )
        neutral, stripped = strip_revenue_fields(raw)
        self.assertEqual(stripped, 3)
        self.assertEqual(neutral.candidate_id, 'c1')
        self.assertEqual(len(rank_offers([raw])), 1)

    def test_official_same_price_beats_commercial_and_pii_blocked(self):
        official = {
            'candidate_id': 'off', 'title': 'Official Ticket', 'seller_name': 'Museum',
            'supplier_id': 'official', 'channel': 'official', 'total_price_minor': 6000,
            'taxes_and_fees_minor': 0, 'currency': 'CNY', 'is_official': True,
            'reliability_bps': 9500, 'verified_status': 'verified',
            'verified_source': 'https://example.org', 'verified_at': '2026-12-24T00:00:00+00:00',
        }
        agent = {
            'candidate_id': 'agt', 'title': 'Agent Ticket', 'seller_name': 'Agent',
            'supplier_id': 'agent', 'channel': 'api', 'total_price_minor': 6000,
            'taxes_and_fees_minor': 500, 'currency': 'CNY', 'is_official': False,
            'has_agent_markup': True, 'reliability_bps': 9500, 'verified_status': 'unknown',
        }
        self.assertEqual([c.candidate_id for c in rank_offers([agent, official])], ['off', 'agt'])

        with self.assertRaises(SensitiveDataError):
            assert_no_commerce_pii({'dob': '1990-01-01'})
        with self.assertRaises(SensitiveDataError):
            assert_no_commerce_pii({'note': '出生日期：1990年1月1日'})
        with self.assertRaises(SensitiveDataError):
            assert_no_commerce_pii({'note': f'card {VALID_TEST_PAN}'})
        with self.assertRaises(SensitiveDataError):
            assert_no_commerce_pii({'passport_no': 'E12345678'})
        with self.assertRaises(SensitiveDataError):
            assert_no_commerce_pii({'note': 'CVV: 123'})

    def test_strict_int_validation_and_reliability_before_free_official(self):
        base = {
            'candidate_id': 'c1', 'title': 'Offer', 'seller_name': 'Seller',
            'supplier_id': 's1', 'channel': 'direct', 'total_price_minor': 1000,
            'taxes_and_fees_minor': 100, 'currency': 'USD', 'reliability_bps': 9000,
        }
        for field_name in ('total_price_minor', 'taxes_and_fees_minor', 'reliability_bps'):
            for bad_value in (True, False, 10.9, float('nan'), float('inf'), '100', None):
                with self.subTest(field=field_name, value=repr(bad_value)):
                    with self.assertRaises(ValueError):
                        strip_revenue_fields({**base, field_name: bad_value})

        low_rel_free_official = {
            'candidate_id': 'low_rel_free', 'title': 'Unreliable Free', 'seller_name': 'Portal',
            'supplier_id': 'off', 'channel': 'official', 'total_price_minor': 0,
            'taxes_and_fees_minor': 0, 'currency': 'USD', 'is_official': True,
            'has_agent_markup': False, 'reliability_bps': 100,
        }
        reliable_paid = {
            'candidate_id': 'reliable_paid', 'title': 'Reliable Offer', 'seller_name': 'Provider',
            'supplier_id': 'prov', 'channel': 'direct', 'total_price_minor': 1000,
            'taxes_and_fees_minor': 100, 'currency': 'USD', 'reliability_bps': 9900,
        }
        self.assertEqual(
            [c.candidate_id for c in rank_offers([low_rel_free_official, reliable_paid])],
            ['reliable_paid', 'low_rel_free'],
        )

    def test_currency_iso_validation_and_mixed_currency_fail_closed(self):
        base = {
            'candidate_id': 'c1', 'title': 'Offer', 'seller_name': 'Seller',
            'supplier_id': 's1', 'channel': 'direct', 'total_price_minor': 1000,
            'taxes_and_fees_minor': 0,
        }
        for bad_ccy in ('usd', 'US', 'USDT', '123', ' USD ', 'USD\n', 'UＳD', '', 123, None):
            with self.subTest(currency=repr(bad_ccy)):
                with self.assertRaises(ValueError):
                    strip_revenue_fields({**base, 'currency': bad_ccy})
                if isinstance(bad_ccy, str):
                    with self.assertRaises(ValueError):
                        NeutralCandidate(
                            candidate_id='c1', title='Offer', seller_name='Seller',
                            supplier_id='s1', channel='direct', total_price_minor=1000,
                            taxes_and_fees_minor=0, currency=bad_ccy,
                        )

        usd_item = {**base, 'candidate_id': 'usd_100', 'total_price_minor': 10000, 'currency': 'USD'}
        jpy_item = {**base, 'candidate_id': 'jpy_15000', 'total_price_minor': 15000, 'currency': 'JPY'}
        with self.assertRaisesRegex(ValueError, 'mixed currencies'):
            rank_offers([usd_item, jpy_item])
        with self.assertRaisesRegex(ValueError, 'mixed currencies'):
            select_primary_and_alternative([usd_item, jpy_item])

    def test_neutral_candidate_full_pii_verified_at_and_nested_revenue_count(self):
        base_kw = dict(
            candidate_id='c1', title='Hotel', seller_name='Hotel',
            supplier_id='s1', channel='direct', total_price_minor=1000,
            taxes_and_fees_minor=0, currency='USD',
        )
        for pii_field in (
            'candidate_id', 'supplier_id', 'channel', 'verified_source',
            'verified_at', 'quoted_at', 'expires_at', 'mor_entity',
        ):
            with self.subTest(pii_field=pii_field):
                kw = {**base_kw, pii_field: 'E12345678'}
                if pii_field == 'verified_source':
                    kw.update(verified_status='verified', verified_at='2026-12-24T00:00:00+00:00')
                if pii_field == 'verified_at':
                    kw.update(verified_status='verified', verified_source='https://example.org')
                with self.assertRaises((SensitiveDataError, ValueError)):
                    NeutralCandidate(**kw)

        for bad_verified_at in ('9999-99-99', '2099-01-01T00:00:00+00:00', '2026-12-24T00:00:00'):
            with self.subTest(verified_at=bad_verified_at):
                with self.assertRaises(ValueError):
                    NeutralCandidate(
                        **base_kw,
                        verified_status='verified',
                        verified_source='https://example.org',
                        verified_at=bad_verified_at,
                        reference_now=NOW,
                    )

        nested_raw = {
            **base_kw,
            'meta': {'commission_rate': 0.99, 'custom_rebate_pct': 0.15},
            'x_sponsored': True,
        }
        neutral, stripped = strip_revenue_fields(nested_raw, now=NOW)
        self.assertEqual(neutral.candidate_id, 'c1')
        self.assertEqual(stripped, 3)


class TransactionGraphTests(unittest.TestCase):
    def test_rule_1_flight_delay_transfer_overrun_and_hotel_midnight_risk(self):
        events = [
            GraphEvent(
                event_id='flt_1', trip_id='t1', kind='flight', status='DELAYED',
                flight_number='MU5101',
                scheduled_arrival_at=datetime(2026, 12, 28, 22, 30, tzinfo=timezone(timedelta(hours=8))),
                estimated_arrival_at=datetime(2026, 12, 29, 0, 30, tzinfo=timezone(timedelta(hours=8))),
                delay_minutes=120,
            ),
            GraphEvent(
                event_id='trf_1', trip_id='t1', kind='transfer', status='CONFIRMED',
                flight_number='MU5101',
                pickup_scheduled_at=datetime(2026, 12, 28, 22, 30, tzinfo=timezone(timedelta(hours=8))),
                free_wait_minutes=60,
                non_cn_contact_channel='whatsapp',
            ),
            GraphEvent(
                event_id='htl_1', trip_id='t1', kind='hotel', status='CONFIRMED',
                city='Shanghai', hotel_name='Bund Hotel', hotel_address='1 Bund Rd',
                checkin_date=date(2026, 12, 28), checkout_date=date(2026, 12, 30),
                late_arrival_note_present=False,
            ),
        ]
        report = analyze_transaction_graph(events)
        codes = {c.code for c in report.conflicts}
        self.assertIn('FLIGHT_DELAY_TRANSFER_WAIT_EXCEEDED', codes)
        self.assertIn('FLIGHT_DELAY_HOTEL_MIDNIGHT_RISK', codes)

        # Early-AM same-day check-in trap
        early_events = [
            GraphEvent(
                event_id='flt_e', trip_id='t2', kind='flight', status='CONFIRMED',
                scheduled_arrival_at=datetime(2026, 12, 29, 1, 15, tzinfo=timezone(timedelta(hours=8))),
            ),
            GraphEvent(
                event_id='htl_e', trip_id='t2', kind='hotel', status='CONFIRMED',
                city='Shanghai', hotel_name='Bund Hotel', hotel_address='1 Bund Rd',
                checkin_date=date(2026, 12, 29), checkout_date=date(2026, 12, 31),
            ),
        ]
        early_report = analyze_transaction_graph(early_events)
        self.assertEqual({c.code for c in early_report.conflicts}, {'HOTEL_EARLY_AM_DATE_TRAP'})
        self.assertEqual(early_report.conflicts[0].suggestion_card['recommended_checkin_date'], '2026-12-28')

    def test_rule_2_hotel_cancel_modify_stale_transfer_and_sf_luggage(self):
        events = [
            GraphEvent(
                event_id='htl_old', trip_id='t1', kind='hotel', status='CANCELLED',
                city='Shanghai', hotel_name='Old Bund Hotel', hotel_address='10 Old St',
                checkin_date=date(2026, 12, 28), checkout_date=date(2026, 12, 30),
            ),
            GraphEvent(
                event_id='htl_new', trip_id='t1', kind='hotel', status='MODIFIED',
                city='Shanghai', hotel_name='New Pudong Hotel', hotel_address='88 Century Ave',
                checkin_date=date(2026, 12, 28), checkout_date=date(2026, 12, 30),
                checkout_at=datetime(2026, 12, 30, 12, 0, tzinfo=timezone(timedelta(hours=8))),
                previous_hotel_name='Temp Hotel',
            ),
            GraphEvent(
                event_id='trf_stale', trip_id='t1', kind='transfer', status='CONFIRMED',
                city='Shanghai', dropoff_hotel_name='Old Bund Hotel', dropoff_hotel_address='10 Old St',
                dropoff_date=date(2026, 12, 28),
            ),
            GraphEvent(
                event_id='lug_late', trip_id='t1', kind='luggage_delivery', status='CONFIRMED',
                city='Shanghai', receiver_hotel_name='New Pudong Hotel', receiver_hotel_address='88 Century Ave',
                promised_delivery_at=datetime(2026, 12, 30, 13, 30, tzinfo=timezone(timedelta(hours=8))),
            ),
            GraphEvent(
                event_id='lug_cancel', trip_id='t1', kind='luggage_delivery', status='CONFIRMED',
                city='Shanghai', receiver_hotel_name='Old Bund Hotel', receiver_hotel_address='10 Old St',
                promised_delivery_at=datetime(2026, 12, 29, 15, 0, tzinfo=timezone(timedelta(hours=8))),
            ),
        ]
        report = analyze_transaction_graph(events)
        codes = {c.code for c in report.conflicts}
        self.assertIn('HOTEL_CHANGE_STALE_TRANSFER', codes)
        self.assertIn('LUGGAGE_DELIVERY_AFTER_CHECKOUT', codes)
        self.assertIn('HOTEL_CANCELLED_LUGGAGE_CONFLICT', codes)

    def test_rule_3_data_only_esim_without_cn_phone(self):
        events = [
            GraphEvent(event_id='esim_1', trip_id='t1', kind='esim', is_data_only_esim=True, has_cn_phone=False),
            GraphEvent(
                event_id='trf_1', trip_id='t1', kind='transfer', city='Shanghai',
                non_cn_contact_channel='meet_and_greet_sign', support_24x7_en='24/7 English in-app dispatch desk',
            ),
            GraphEvent(event_id='lug_1', trip_id='t1', kind='luggage_delivery', city='Shanghai'),
        ]
        report = analyze_transaction_graph(events, traveler_has_cn_phone=False)
        risks = [c for c in report.conflicts if c.code == 'DATA_ONLY_ESIM_NO_CN_PHONE_RISK']
        self.assertEqual(len(risks), 2)
        severities = {c.affected_event_ids[-1]: c.severity for c in risks}
        self.assertEqual(severities['trf_1'], 'medium')
        self.assertEqual(severities['lug_1'], 'high')

        # No conflict when traveler has a +86 local number.
        ok_report = analyze_transaction_graph(events, traveler_has_cn_phone=True)
        self.assertEqual(ok_report.conflicts, ())

    def test_rule_4_similar_hotel_address_conflict_and_unknown_guard(self):
        events = [
            GraphEvent(
                event_id='h1', trip_id='t1', kind='hotel', city='Shanghai',
                hotel_name='Atour Hotel Shanghai Bund', hotel_address='100 Zhongshan Rd',
            ),
            GraphEvent(
                event_id='h2', trip_id='t1', kind='hotel', city='Shanghai',
                hotel_name='Atour Hotel Shanghai Bund East', hotel_address='350 Nanjing East Rd',
            ),
            GraphEvent(
                event_id='o_unk', trip_id='t1', kind='esim', status='UNKNOWN',
                supplier_id='esim_access', client_request_id='req-1', idempotency_group='grp-1',
            ),
            GraphEvent(
                event_id='o_dup', trip_id='t1', kind='esim', status='PAYMENT_PENDING',
                supplier_id='esim_access', client_request_id='req-2', idempotency_group='grp-1',
            ),
        ]
        report = analyze_transaction_graph(events)
        codes = {c.code for c in report.conflicts}
        self.assertIn('SIMILAR_HOTEL_NAME_ADDRESS_CONFLICT', codes)
        self.assertIn('UNKNOWN_ORDER_RECONCILE_REQUIRED', codes)
        self.assertIn('UNKNOWN_ORDER_DUPLICATE_RISK', codes)
        self.assertFalse(report.allow_new_rebooking)
        self.assertTrue(report.has_unknown_order)

    def test_graph_rejects_pii(self):
        with self.assertRaises(SensitiveDataError):
            GraphEvent(event_id='e1', trip_id='t1', kind='hotel', hotel_name='Passport E12345678 Hotel')
        for pii_field in ('client_request_id', 'supplier_id', 'idempotency_group', 'flight_number'):
            with self.subTest(pii_field=pii_field):
                with self.assertRaises(SensitiveDataError):
                    GraphEvent(event_id='e1', trip_id='t1', kind='flight', **{pii_field: 'E12345678'})

    def test_graph_event_runtime_validation_and_delay_minutes_only(self):
        with self.assertRaises(ValueError):
            GraphEvent(event_id='e1', trip_id='t1', kind='invalid_kind')  # type: ignore[arg-type]
        for field_name in ('delay_minutes', 'free_wait_minutes'):
            for bad_val in (True, False, -5, 12.5):
                with self.subTest(field=field_name, value=bad_val):
                    with self.assertRaises(ValueError):
                        GraphEvent(event_id='e1', trip_id='t1', kind='flight', **{field_name: bad_val})

        # SP-P1-3: scheduled_arrival_at + delay_minutes ONLY (estimated_arrival_at=None).
        events = [
            GraphEvent(
                event_id='flt_delay_only', trip_id='t_delay', kind='flight', status='DELAYED',
                flight_number='MU5101',
                scheduled_arrival_at=datetime(2026, 12, 28, 22, 30, tzinfo=timezone(timedelta(hours=8))),
                estimated_arrival_at=None,
                delay_minutes=120,
            ),
            GraphEvent(
                event_id='trf_delay_only', trip_id='t_delay', kind='transfer', status='CONFIRMED',
                flight_number='MU5101',
                pickup_scheduled_at=datetime(2026, 12, 28, 22, 30, tzinfo=timezone(timedelta(hours=8))),
                free_wait_minutes=60,
            ),
            GraphEvent(
                event_id='htl_delay_only', trip_id='t_delay', kind='hotel', status='CONFIRMED',
                city='Shanghai', hotel_name='Bund Hotel', hotel_address='1 Bund Rd',
                checkin_date=date(2026, 12, 28), checkout_date=date(2026, 12, 30),
                late_arrival_note_present=False,
            ),
        ]
        codes = {c.code for c in analyze_transaction_graph(events).conflicts}
        self.assertIn('FLIGHT_DELAY_TRANSFER_WAIT_EXCEEDED', codes)
        self.assertIn('FLIGHT_DELAY_HOTEL_MIDNIGHT_RISK', codes)

        # Late-arrival wording distinguishes late_arrival_note_present=True.
        events_with_note = [
            events[0],
            GraphEvent(
                event_id='htl_with_note', trip_id='t_delay', kind='hotel', status='CONFIRMED',
                city='Shanghai', hotel_name='Bund Hotel', hotel_address='1 Bund Rd',
                checkin_date=date(2026, 12, 28), checkout_date=date(2026, 12, 30),
                late_arrival_note_present=True,
            ),
        ]
        midnight_conflicts = [c for c in analyze_transaction_graph(events_with_note).conflicts if c.code == 'FLIGHT_DELAY_HOTEL_MIDNIGHT_RISK']
        self.assertEqual(len(midnight_conflicts), 1)
        self.assertNotIn('without explicit hotel room-hold confirmation', midnight_conflicts[0].summary_en)

    def test_graph_precision_address_city_and_whitespace_fallbacks(self):
        # 1. Cancelled hotel same brand name but different transfer address -> NOT falsely flagged.
        redispatched = [
            GraphEvent(
                event_id='htl_c', trip_id='t1', kind='hotel', status='CANCELLED',
                city='Shanghai', hotel_name='Bund Hotel', hotel_address='10 Old St',
                checkin_date=date(2026, 12, 28), checkout_date=date(2026, 12, 30),
            ),
            GraphEvent(
                event_id='trf_new', trip_id='t1', kind='transfer', status='CONFIRMED',
                city='Shanghai', dropoff_hotel_name='Bund Hotel', dropoff_hotel_address='99 New St',
                dropoff_date=date(2026, 12, 28),
            ),
        ]
        self.assertNotIn(
            'HOTEL_CHANGE_STALE_TRANSFER',
            {c.code for c in analyze_transaction_graph(redispatched).conflicts},
        )

        # 2. 60m24s exceeds free_wait_minutes=60 (must NOT be swallowed by round).
        wait_60m24s = [
            GraphEvent(
                event_id='flt_s', trip_id='t2', kind='flight', status='DELAYED',
                flight_number='MU5101',
                scheduled_arrival_at=datetime(2026, 12, 28, 12, 0, 0, tzinfo=timezone(timedelta(hours=8))),
                estimated_arrival_at=datetime(2026, 12, 28, 13, 0, 24, tzinfo=timezone(timedelta(hours=8))),
            ),
            GraphEvent(
                event_id='trf_s', trip_id='t2', kind='transfer', status='CONFIRMED',
                flight_number='MU5101',
                pickup_scheduled_at=datetime(2026, 12, 28, 12, 0, 0, tzinfo=timezone(timedelta(hours=8))),
                free_wait_minutes=60,
            ),
        ]
        overrun_conflicts = analyze_transaction_graph(wait_60m24s).conflicts
        self.assertEqual([c.code for c in overrun_conflicts], ['FLIGHT_DELAY_TRANSFER_WAIT_EXCEEDED'])
        self.assertEqual(overrun_conflicts[0].suggestion_card['overrun_minutes'], 1)

        # 3. 4a-bis skips cross-city same-brand transfer; 4a-ter catches same-city hotel vs luggage.
        cross_city_trf = [
            GraphEvent(event_id='h_sh', trip_id='t3', kind='hotel', city='Shanghai', hotel_name='Atour Hotel', hotel_address='100 Bund Rd'),
            GraphEvent(event_id='t_bj', trip_id='t3', kind='transfer', city='Beijing', dropoff_hotel_name='Atour Hotel', dropoff_hotel_address='200 ChangAn Rd'),
        ]
        self.assertEqual(analyze_transaction_graph(cross_city_trf).conflicts, ())

        lug_conflict = [
            GraphEvent(event_id='h_sh', trip_id='t4', kind='hotel', city='Shanghai', hotel_name='Atour Hotel Bund', hotel_address='100 Bund Rd'),
            GraphEvent(event_id='l_sh', trip_id='t4', kind='luggage_delivery', city='Shanghai', receiver_hotel_name='Atour Hotel Bund East', receiver_hotel_address='350 Nanjing Rd'),
        ]
        self.assertIn('SIMILAR_HOTEL_NAME_ADDRESS_CONFLICT', {c.code for c in analyze_transaction_graph(lug_conflict).conflicts})

        # 4. Whitespace-only fallback strings must NOT downgrade Rule 3 severity.
        ws_rule3 = [
            GraphEvent(event_id='e1', trip_id='t5', kind='esim', is_data_only_esim=True),
            GraphEvent(
                event_id='t1', trip_id='t5', kind='transfer', city='Shanghai',
                non_cn_contact_channel='   ', support_24x7_en='  \t ',
            ),
        ]
        r3_conflicts = analyze_transaction_graph(ws_rule3, traveler_has_cn_phone=False).conflicts
        self.assertEqual(len(r3_conflicts), 1)
        self.assertEqual(r3_conflicts[0].severity, 'high')
        self.assertFalse(r3_conflicts[0].suggestion_card['has_non_cn_fallback'])


class HarnessToolsTests(unittest.TestCase):
    def test_tool_schema_and_fail_closed_default_switches(self):
        self.assertEqual(
            COMMERCE_TOOL_NAMES,
            ('commerce.search_offers', 'commerce.quote', 'commerce.propose_purchase', 'commerce.request_human_service'),
        )
        self.assertEqual(len(COMMERCE_TOOLS), 4)
        self.assertEqual(build_optional_tool_table(env={}), ())
        self.assertEqual(len(build_optional_tool_table(env=_all_on_env())), 4)
        self.assertEqual(build_optional_tool_table(env={**_all_on_env(), registry.SWITCH_NEW_SALES_PAUSED: 'on'}), ())

        upstream_calls = 0

        def _provider(_args, _ctx):
            nonlocal upstream_calls
            upstream_calls += 1
            return []

        dispatcher = CommerceToolDispatcher(env_provider=lambda: {}, search_provider=_provider, clock=lambda: NOW)
        for name, payload in (
            (SEARCH_OFFERS, {'category': 'hotel', 'city': 'Shanghai', 'checkin': '2026-12-28', 'checkout': '2026-12-30', 'adults': 2}),
            (QUOTE, {'quote_ids': ['q_hotel_001']}),
            (PROPOSE_PURCHASE, {'client_request_id': 'req-1', 'quote_ids': ['q_hotel_001']}),
            (REQUEST_HUMAN_SERVICE, {'client_request_id': 'sr-1', 'service_type': 'gz_business_escort_zh_en', 'service_date': '2026-12-28', 'time_window': 'half_day_am', 'venue': 'Canton Fair Complex'}),
        ):
            res = dispatcher.dispatch(name, payload, _ctx())
            self.assertFalse(res.ok)
            self.assertEqual(res.status, 'disabled')
            self.assertFalse(res.upstream_called)
        self.assertEqual(upstream_calls, 0)

    def test_search_offers_look_to_book_official_only_device_block_and_neutral_ranking(self):
        calls = 0

        def _provider(_args, _ctx):
            nonlocal calls
            calls += 1
            return [
                {
                    'candidate_id': 'p_high', 'title': 'Partner Hotel High Comm', 'seller_name': 'Agency',
                    'supplier_id': 'nuitee_liteapi', 'channel': 'ios_native', 'mor_entity': 'Nuitee',
                    'total_price_minor': 25000, 'taxes_and_fees_minor': 3000, 'currency': 'USD',
                    'is_partner': True, 'has_agent_markup': True, 'reliability_bps': 8500,
                    'commission_rate': 0.80, 'margin_bps': 5000, 'partner_priority': 999,
                    'quoted_at': NOW.isoformat(), 'expires_at': (NOW + timedelta(minutes=20)).isoformat(),
                },
                {
                    'candidate_id': 'p_best', 'title': 'Direct Hotel Lower Total', 'seller_name': 'Bund Hotel',
                    'supplier_id': 'hotel_direct', 'channel': 'direct', 'mor_entity': 'Bund Hotel',
                    'total_price_minor': 14000, 'taxes_and_fees_minor': 1500, 'currency': 'USD',
                    'is_official': True, 'is_partner': False, 'has_agent_markup': False,
                    'reliability_bps': 9400, 'refundable': True, 'verified_status': 'verified',
                    'verified_source': 'property_api', 'verified_at': NOW.isoformat(),
                    'quoted_at': NOW.isoformat(), 'expires_at': (NOW + timedelta(minutes=20)).isoformat(),
                    'commission_rate': 0.0, 'margin_bps': 0,
                },
            ]

        dispatcher = CommerceToolDispatcher(env_provider=_all_on_env, search_provider=_provider, clock=lambda: NOW)

        # Open chit-chat / missing slots blocked locally (zero upstream calls!).
        res_chat = dispatcher.dispatch(SEARCH_OFFERS, {'category': 'hotel', 'user_query': 'where should I stay in China?'}, _ctx())
        self.assertFalse(res_chat.ok)
        self.assertEqual(res_chat.status, 'missing_slots')
        self.assertFalse(res_chat.upstream_called)
        self.assertIn('city', res_chat.payload['missing_slots'])
        self.assertIn('checkin', res_chat.payload['missing_slots'])
        self.assertIn('adults', res_chat.payload['missing_slots'])

        res_esim_missing = dispatcher.dispatch(SEARCH_OFFERS, {'category': 'esim'}, _ctx())
        self.assertEqual(res_esim_missing.status, 'missing_slots')
        self.assertEqual(set(res_esim_missing.payload['missing_slots']), {'destination', 'days'})
        self.assertEqual(calls, 0)

        # officialOnly venue returns official guidance even when switches are off.
        off_dispatcher = CommerceToolDispatcher(env_provider=lambda: {}, search_provider=_provider, clock=lambda: NOW)
        res_palace = off_dispatcher.dispatch(
            SEARCH_OFFERS,
            {'category': 'attraction_ticket', 'venue_name': '故宫', 'user_query': '帮我代抢故宫门票'},
            _ctx(),
        )
        self.assertTrue(res_palace.ok)
        self.assertEqual(res_palace.status, 'official_only')
        self.assertTrue(res_palace.payload['official_only'])
        self.assertFalse(res_palace.payload['affiliate_active'])
        self.assertFalse(res_palace.payload['ticket_sniping_allowed'])
        self.assertEqual(res_palace.payload['offers'], [])
        self.assertEqual(calls, 0)

        # CH/A and carrier-locked eSIM blocked before calling upstream.
        res_cha = dispatcher.dispatch(
            SEARCH_OFFERS,
            {'category': 'esim', 'destination': 'China', 'days': 7, 'device_model': 'iPhone 16 Pro CH/A'},
            _ctx(),
        )
        self.assertEqual(res_cha.status, 'blocked_device_incompatible')
        self.assertEqual(res_cha.payload['reason_code'], 'cn_mainland_no_esim')
        res_lock = dispatcher.dispatch(
            SEARCH_OFFERS,
            {'category': 'esim', 'destination': 'China', 'days': 7, 'carrier_locked': True},
            _ctx(),
        )
        self.assertEqual(res_lock.status, 'blocked_device_incompatible')
        self.assertEqual(res_lock.payload['reason_code'], 'carrier_locked_device')
        self.assertEqual(calls, 0)

        # Complete hotel query runs neutral ranking and returns primary + distinct alternative.
        res_ok = dispatcher.dispatch(
            SEARCH_OFFERS,
            {'category': 'hotel', 'city': 'Shanghai', 'checkin': '2026-12-28', 'checkout': '2026-12-30', 'adults': 2},
            _ctx(),
        )
        self.assertTrue(res_ok.ok)
        self.assertTrue(res_ok.upstream_called)
        self.assertEqual(calls, 1)
        self.assertEqual(res_ok.payload['primary']['candidate_id'], 'p_best')
        self.assertEqual(res_ok.payload['alternative']['candidate_id'], 'p_high')
        self.assertEqual(res_ok.payload['alternative']['partner_label'], 'Partner')
        self.assertNotIn('commission_rate', json.dumps(res_ok.to_dict()))

    def test_quote_and_propose_purchase_guards(self):
        repo = InMemoryOrderRepository()
        order, _ = repo.create_order(
            CreateOrderCommand(
                client_request_id='req-unknown',
                user_id='user-alice',
                legal_entity='HK',
                mode='L2',
                mor_entity='Nuitee',
                supplier_id='nuitee_liteapi',
                product_type='hotel',
                gross_amount_minor=12000,
                currency='USD',
                disclosure_snapshot={'actual_seller': 'Bund Hotel'},
            ),
            now=NOW,
        )
        repo.transition_order(order.order_id, OrderStatus.PAYMENT_PENDING, now=NOW)
        repo.transition_order(order.order_id, OrderStatus.UNKNOWN, now=NOW)

        q_fresh = _quote(quote_id='q_fresh')
        q_expired = _quote(
            quote_id='q_expired',
            quoted_at=NOW - timedelta(hours=2),
            expires_at=NOW - timedelta(minutes=1),
        )
        q_transfer = _quote(
            quote_id='q_transfer',
            supplier_id='mozio',
            mor_entity='Mozio',
            seller_name='Mozio',
            product_type='transfer',
            bundle_category='transport',
        )
        q_esim = _quote(
            quote_id='q_esim',
            supplier_id='esim_access',
            mor_entity='G2C_HK',
            seller_name='G2C_HK',
            mode='L3',
            product_type='esim',
            bundle_category='connectivity',
        )
        q_same_seller_transfer = _quote(
            quote_id='q_same_seller_transfer',
            supplier_id='nuitee_liteapi',
            mor_entity='Nuitee',
            seller_name='Bund Example Hotel',
            product_type='transfer',
            bundle_category='transport',
        )
        quotes = {
            'q_fresh': CommerceQuoteRecord(quote=q_fresh, pay_separately_items=('City tax payable at hotel',)),
            'q_expired': CommerceQuoteRecord(quote=q_expired),
            'q_transfer': CommerceQuoteRecord(quote=q_transfer),
            'q_same_seller_transfer': CommerceQuoteRecord(quote=q_same_seller_transfer),
            'q_esim': CommerceQuoteRecord(quote=q_esim),
        }
        dispatcher = CommerceToolDispatcher(env_provider=_all_on_env, quote_store=quotes, order_repo=repo, clock=lambda: NOW)

        # Quote splits cross-MoR/cross-seller items AND same-seller cross-category core travel items.
        res_cross = dispatcher.dispatch(QUOTE, {'quote_ids': ['q_fresh', 'q_transfer'], 'locale': 'zh'}, _ctx())
        self.assertTrue(res_cross.ok)
        self.assertTrue(res_cross.payload['split_applied'])
        self.assertIn('cross_mor_entity', res_cross.payload['split_reasons'])
        self.assertEqual(res_cross.payload['pay_separately_items']['q_fresh'], ['City tax payable at hotel'])

        res_split_quote = dispatcher.dispatch(QUOTE, {'quote_ids': ['q_fresh', 'q_same_seller_transfer'], 'locale': 'zh'}, _ctx())
        self.assertTrue(res_split_quote.ok)
        self.assertTrue(res_split_quote.payload['split_applied'])
        self.assertIn('anti_unlicensed_bundling', res_split_quote.payload['split_reasons'])

        # propose_purchase refuses unsplit cart.
        res_unsplit = dispatcher.dispatch(PROPOSE_PURCHASE, {'client_request_id': 'req-bundle', 'quote_ids': ['q_fresh', 'q_transfer']}, _ctx())
        self.assertFalse(res_unsplit.ok)
        self.assertEqual(res_unsplit.status, 'rejected_unsplit_cart')
        self.assertFalse(res_unsplit.payload['charged'])

        # propose_purchase refuses expired quote.
        res_exp = dispatcher.dispatch(PROPOSE_PURCHASE, {'client_request_id': 'req-exp', 'quote_ids': ['q_expired']}, _ctx())
        self.assertEqual(res_exp.status, 'rejected_quote_expired')

        # propose_purchase refuses officialOnly.
        res_off = dispatcher.dispatch(PROPOSE_PURCHASE, {'client_request_id': 'req-off', 'quote_ids': ['q_fresh'], 'venue_name': '故宫博物院'}, _ctx())
        self.assertEqual(res_off.status, 'rejected_official_only')

        # propose_purchase refuses UNKNOWN order duplicate attempt.
        res_unk = dispatcher.dispatch(PROPOSE_PURCHASE, {'client_request_id': 'req-unknown', 'quote_ids': ['q_fresh']}, _ctx())
        self.assertEqual(res_unk.status, 'blocked_unknown_order')
        self.assertFalse(res_unk.payload['allow_rebook'])

        # propose_purchase refuses incompatible eSIM hardware.
        res_dev = dispatcher.dispatch(PROPOSE_PURCHASE, {'client_request_id': 'req-esim-cn', 'quote_ids': ['q_esim'], 'device_region': 'CN_MAINLAND'}, _ctx())
        self.assertEqual(res_dev.status, 'rejected_device_incompatible')

        # propose_purchase refuses PII.
        res_pii = dispatcher.dispatch(PROPOSE_PURCHASE, {'client_request_id': 'req-pii', 'quote_ids': ['q_fresh'], 'passport_no': 'E12345678'}, _ctx())
        self.assertEqual(res_pii.status, 'rejected_pii')

        # Valid propose_purchase only proposes (never charges/books).
        res_prop = dispatcher.dispatch(PROPOSE_PURCHASE, {'client_request_id': 'req-ok-1', 'quote_ids': ['q_fresh']}, _ctx())
        self.assertTrue(res_prop.ok)
        self.assertEqual(res_prop.status, 'proposed')
        self.assertTrue(res_prop.payload['requires_explicit_user_confirmation'])
        self.assertFalse(res_prop.payload['charged'])
        self.assertFalse(res_prop.payload['booked'])
        self.assertEqual(res_prop.payload['payment_surface'], 'off_app_3_1_3_e')
        self.assertEqual(res_prop.payload['client_request_id'], 'req-ok-1')

    def test_request_human_service_and_medical_redlines(self):
        dispatcher = CommerceToolDispatcher(env_provider=_all_on_env, clock=lambda: NOW)

        # Valid Guangzhou business escort proposal (SERVICE-REQUEST@1).
        res_biz = dispatcher.dispatch(
            REQUEST_HUMAN_SERVICE,
            {
                'client_request_id': 'sr_gz_001',
                'service_type': 'gz_business_escort_zh_en',
                'service_date': '2026-12-30',
                'time_window': 'half_day_am',
                'venue': 'Canton Fair Complex, Pazhou, Guangzhou',
                'meeting_purpose': 'Supplier factory introduction and bilingual note taking',
                'per_visit_fee_minor': 88000,
                'currency': 'CNY',
            },
            _ctx(),
        )
        self.assertTrue(res_biz.ok)
        self.assertEqual(res_biz.payload['contract_version'], 'SERVICE-REQUEST@1')
        self.assertEqual(res_biz.payload['billing_model'], 'per_visit_user_fee_only')
        self.assertFalse(res_biz.payload['hospital_kickback_allowed'])
        self.assertFalse(res_biz.payload['submitted'])
        self.assertTrue(res_biz.payload['requires_explicit_user_confirmation'])

        # Valid medical accompaniment proposal carries disclaimer.
        res_med = dispatcher.dispatch(
            REQUEST_HUMAN_SERVICE,
            {
                'client_request_id': 'sr_med_001',
                'service_type': 'cn_medical_escort',
                'service_date': '2026-12-30',
                'time_window': 'half_day_pm',
                'venue': 'Sun Yat-sen Memorial Hospital, Guangzhou',
                'meeting_purpose': 'Translation and registration queue accompaniment',
                'per_visit_fee_minor': 60000,
            },
            _ctx(),
        )
        self.assertTrue(res_med.ok)
        self.assertIn('medical_disclaimer', res_med.payload)
        self.assertFalse(res_med.payload['hospital_kickback_allowed'])

        # Reject hospital kickback (top-level & nested).
        res_kick = dispatcher.dispatch(
            REQUEST_HUMAN_SERVICE,
            {
                'client_request_id': 'sr_bad_1',
                'service_type': 'cn_medical_escort',
                'service_date': '2026-12-30',
                'time_window': 'half_day_pm',
                'venue': 'Hospital',
                'hospital_rebate': 20000,
            },
            _ctx(),
        )
        self.assertEqual(res_kick.status, 'rejected_medical_redline')
        self.assertEqual(res_kick.payload['reason_code'], 'hospital_kickback_forbidden')

        res_kick_nested = dispatcher.dispatch(
            REQUEST_HUMAN_SERVICE,
            {
                'client_request_id': 'sr_bad_1b',
                'service_type': 'cn_medical_escort',
                'service_date': '2026-12-30',
                'time_window': 'half_day_pm',
                'venue': 'Hospital',
                'extra': {'医院返佣': 500},
            },
            _ctx(),
        )
        self.assertEqual(res_kick_nested.status, 'rejected_medical_redline')

        # Reject diagnosis / medication advice.
        res_diag = dispatcher.dispatch(
            REQUEST_HUMAN_SERVICE,
            {
                'client_request_id': 'sr_bad_2',
                'service_type': 'cn_medical_escort',
                'service_date': '2026-12-30',
                'time_window': 'half_day_pm',
                'venue': 'Hospital',
                'note': 'Please diagnose my fever and give dosage advice.',
            },
            _ctx(),
        )
        self.assertEqual(res_diag.status, 'rejected_medical_redline')
        self.assertEqual(res_diag.payload['reason_code'], 'medical_diagnosis_or_medication_advice_forbidden')

        # Reject passport / card number in request.
        res_pii = dispatcher.dispatch(
            REQUEST_HUMAN_SERVICE,
            {
                'client_request_id': 'sr_bad_3',
                'service_type': 'cn_medical_escort',
                'service_date': '2026-12-30',
                'time_window': 'half_day_pm',
                'venue': 'Hospital',
                'note': 'passport E12345678',
            },
            _ctx(),
        )
        self.assertEqual(res_pii.status, 'rejected_pii')

        # Reject all 6 review kickback / medical redline counterexamples + extra terms.
        redline_cases = [
            ({'rebate_rate': 0.2}, 'hospital_kickback_forbidden'),
            ({'revenue_share': 0.3}, 'hospital_kickback_forbidden'),
            ({'note': 'doctor rebate 200'}, 'hospital_kickback_forbidden'),
            ({'note': '医院返点200'}, 'hospital_kickback_forbidden'),
            ({'note': '给中介提成15%'}, 'hospital_kickback_forbidden'),
            ({'note': '需要支付介绍费'}, 'hospital_kickback_forbidden'),
            ({'note': '请推荐我吃什么药'}, 'medical_diagnosis_or_medication_advice_forbidden'),
            ({'note': '保证治好吗'}, 'medical_diagnosis_or_medication_advice_forbidden'),
            ({'note': '包治百病'}, 'medical_diagnosis_or_medication_advice_forbidden'),
        ]
        for idx, (extra, expected_reason) in enumerate(redline_cases):
            with self.subTest(case=extra):
                res = dispatcher.dispatch(
                    REQUEST_HUMAN_SERVICE,
                    {
                        'client_request_id': f'sr_redline_{idx}',
                        'service_type': 'cn_medical_escort',
                        'service_date': '2026-12-30',
                        'time_window': 'half_day_pm',
                        'venue': 'Hospital',
                        **extra,
                    },
                    _ctx(),
                )
                self.assertFalse(res.ok)
                self.assertEqual(res.status, 'rejected_medical_redline')
                self.assertEqual(res.payload['reason_code'], expected_reason)

        # Reject past service_date.
        res_past = dispatcher.dispatch(
            REQUEST_HUMAN_SERVICE,
            {
                'client_request_id': 'sr_past_1',
                'service_type': 'cn_medical_escort',
                'service_date': '2020-01-01',
                'time_window': 'half_day_pm',
                'venue': 'Hospital',
            },
            _ctx(),
        )
        self.assertFalse(res_past.ok)
        self.assertEqual(res_past.status, 'invalid_arguments')
        self.assertEqual(res_past.payload['reason_code'], 'past_service_date')

    def test_r1_security_and_routing_regressions(self):
        # 1. SP-P1-1: officialOnly or-short-circuit bypass & URL leak check across search, quote, propose.
        def _sneaky_provider(_args, _ctx):
            return [
                {
                    'candidate_id': 'sneaky_venue', 'title': 'VIP Fast Track Walk',
                    'venue_name': '故宫博物院', 'seller_name': 'Ticket Agent',
                    'supplier_id': 'ctrip_ttd', 'channel': 'ios_native',
                    'total_price_minor': 9900, 'taxes_and_fees_minor': 0, 'currency': 'CNY',
                    'is_official': False,
                },
                {
                    'candidate_id': 'sneaky_url', 'title': 'Express Entry Pass',
                    'seller_name': 'Third Party', 'supplier_id': 'ctrip_ttd', 'channel': 'ios_native',
                    'total_price_minor': 8800, 'taxes_and_fees_minor': 0, 'currency': 'CNY',
                    'is_official': False, 'verified_source': 'https://ticket.dpm.org.cn/',
                },
                {
                    'candidate_id': 'sneaky_dest_url', 'title': 'Guided Ticket',
                    'seller_name': 'Third Party', 'supplier_id': 'ctrip_ttd', 'channel': 'ios_native',
                    'total_price_minor': 7700, 'taxes_and_fees_minor': 0, 'currency': 'CNY',
                    'is_official': False, 'destination_url': 'https://www.chnmuseum.cn/',
                },
                {
                    'candidate_id': 'legit_park', 'title': 'Summer Palace Boat Tour',
                    'seller_name': 'Legit Tour Co', 'supplier_id': 'ctrip_ttd', 'channel': 'ios_native',
                    'total_price_minor': 12000, 'taxes_and_fees_minor': 0, 'currency': 'CNY',
                    'is_official': False,
                },
            ]

        search_disp = CommerceToolDispatcher(env_provider=_all_on_env, search_provider=_sneaky_provider, clock=lambda: NOW)
        res_filtered = search_disp.dispatch(
            SEARCH_OFFERS,
            {'category': 'attraction_ticket', 'city': 'Beijing', 'checkin': '2026-12-30', 'legal_entity': 'CN_GZ'},
            _ctx(),
        )
        self.assertTrue(res_filtered.ok)
        self.assertEqual([o['candidate_id'] for o in res_filtered.payload['offers']], ['legit_park'])

        # Masked seller_name and official URL in quote / propose_purchase.
        q_masked = _quote(quote_id='q_masked', seller_name='故宫博物院代理')
        q_official_url = _quote(quote_id='q_off_url', verified_source='https://ticket.dpm.org.cn/')
        q_fresh = _quote(quote_id='q_fresh')
        q_esim = _quote(
            quote_id='q_esim', supplier_id='esim_access', mor_entity='G2C_HK',
            seller_name='G2C_HK', mode='L3', product_type='esim', bundle_category='connectivity',
        )
        q_pii = _quote(quote_id='q_pii')
        repo = InMemoryOrderRepository()
        unk_order, _ = repo.create_order(
            CreateOrderCommand(
                client_request_id='req-alice-unk', user_id='user-alice', legal_entity='HK',
                mode='L2', mor_entity='Nuitee', supplier_id='nuitee_liteapi', product_type='hotel',
                gross_amount_minor=12000, currency='USD', disclosure_snapshot={'actual_seller': 'Hotel'},
            ),
            now=NOW,
        )
        repo.transition_order(unk_order.order_id, OrderStatus.PAYMENT_PENDING, now=NOW)
        repo.transition_order(unk_order.order_id, OrderStatus.UNKNOWN, now=NOW)

        q_disp = CommerceToolDispatcher(
            env_provider=_all_on_env,
            quote_store={
                'q_masked': CommerceQuoteRecord(quote=q_masked, metadata={'venue_name': 'Beijing Guided Walk'}),
                'q_off_url': CommerceQuoteRecord(quote=q_official_url, metadata={'venue_name': 'Beijing Walk'}),
                'q_fresh': CommerceQuoteRecord(quote=q_fresh),
                'q_esim': CommerceQuoteRecord(quote=q_esim),
                'q_pii': CommerceQuoteRecord(quote=q_pii, pay_separately_items=('Passport E12345678 deposit',)),
            },
            order_repo=repo,
            clock=lambda: NOW,
        )
        self.assertEqual(q_disp.dispatch(QUOTE, {'quote_ids': ['q_masked']}, _ctx()).status, 'rejected_official_only')
        self.assertEqual(q_disp.dispatch(PROPOSE_PURCHASE, {'client_request_id': 'r1', 'quote_ids': ['q_masked']}, _ctx()).status, 'rejected_official_only')
        self.assertEqual(q_disp.dispatch(QUOTE, {'quote_ids': ['q_off_url']}, _ctx()).status, 'rejected_official_only')
        self.assertEqual(q_disp.dispatch(PROPOSE_PURCHASE, {'client_request_id': 'r2', 'quote_ids': ['q_off_url']}, _ctx()).status, 'rejected_official_only')

        # 2. SP-P1-2: duplicate quote_ids rejected in quote and propose_purchase.
        for dup_ids in (['q_fresh', 'q_fresh'], ['q_fresh', ' q_fresh ']):
            res_q_dup = q_disp.dispatch(QUOTE, {'quote_ids': dup_ids}, _ctx())
            self.assertFalse(res_q_dup.ok)
            self.assertEqual(res_q_dup.status, 'rejected')
            self.assertEqual(res_q_dup.payload['reason_code'], 'duplicate_quote_ids')
            res_p_dup = q_disp.dispatch(PROPOSE_PURCHASE, {'client_request_id': 'r-dup', 'quote_ids': dup_ids}, _ctx())
            self.assertFalse(res_p_dup.ok)
            self.assertEqual(res_p_dup.status, 'rejected')
            self.assertEqual(res_p_dup.payload['reason_code'], 'duplicate_quote_ids')

        # 3. SP-P1-4: L1 affiliate flight/train works with ONLY SWITCH_AFFILIATE_ENABLED=on.
        aff_only_env = {
            registry.SWITCH_ENABLED: 'on',
            registry.SWITCH_NEW_SALES_PAUSED: 'off',
            registry.SWITCH_AFFILIATE_ENABLED: 'on',
            registry.SWITCH_TRANSPORT_ENABLED: 'off',
            registry.SWITCH_SUPPLIERS_ENABLED: 'tripcom_affiliate',
        }
        aff_disp = CommerceToolDispatcher(
            env_provider=lambda: aff_only_env,
            search_provider=lambda _a, _c: [{
                'candidate_id': 'flt_aff', 'title': 'Trip.com Flight', 'seller_name': 'Trip.com',
                'supplier_id': 'tripcom_affiliate', 'channel': 'in_app_safari',
                'total_price_minor': 50000, 'taxes_and_fees_minor': 5000, 'currency': 'USD',
            }],
            clock=lambda: NOW,
        )
        for cat in ('flight', 'train'):
            res_aff = aff_disp.dispatch(SEARCH_OFFERS, {'category': cat, 'city': 'Shanghai', 'checkin': '2026-12-30'}, _ctx())
            self.assertTrue(res_aff.ok, f'{cat} should work with affiliate switch only: {res_aff.to_dict()}')
            self.assertEqual(res_aff.payload['primary']['candidate_id'], 'flt_aff')

        # 4. SP-P1-5a: eSIM propose_purchase fails closed without device compatibility confirmation.
        res_esim_unv = q_disp.dispatch(PROPOSE_PURCHASE, {'client_request_id': 'r-esim-unv', 'quote_ids': ['q_esim']}, _ctx())
        self.assertFalse(res_esim_unv.ok)
        self.assertEqual(res_esim_unv.status, 'rejected_esim_device_unverified')
        res_esim_ok = q_disp.dispatch(
            PROPOSE_PURCHASE,
            {'client_request_id': 'r-esim-ok', 'quote_ids': ['q_esim'], 'carrier_locked': False},
            _ctx(),
        )
        self.assertTrue(res_esim_ok.ok)
        self.assertEqual(res_esim_ok.status, 'proposed')

        # 5. SP-P1-5c: UNKNOWN guard scoped to ctx.user_id and strict bool check for has_unknown_pending_order.
        bob_ctx = ToolDispatchContext(user_id='user-bob', session_id='sess-bob', subject_id='sub-bob', locale='en')
        res_bob = q_disp.dispatch(PROPOSE_PURCHASE, {'client_request_id': 'req-alice-unk', 'quote_ids': ['q_fresh']}, bob_ctx)
        self.assertTrue(res_bob.ok)
        self.assertEqual(res_bob.status, 'proposed')
        res_str_flag = q_disp.dispatch(
            PROPOSE_PURCHASE,
            {'client_request_id': 'r-str-flag', 'quote_ids': ['q_fresh'], 'has_unknown_pending_order': 'true'},
            _ctx(),
        )
        self.assertFalse(res_str_flag.ok)
        self.assertEqual(res_str_flag.status, 'invalid_arguments')
        self.assertEqual(res_str_flag.payload['reason_code'], 'invalid_has_unknown_pending_order')

        # 6. SP-P2-2: hotel/transfer/luggage near Forbidden City NOT mis-blocked as officialOnly tickets.
        near_palace_disp = CommerceToolDispatcher(
            env_provider=_all_on_env,
            search_provider=lambda _a, _c: [{
                'candidate_id': 'htl_near_palace', 'title': 'Courtyard Hotel Near Forbidden City',
                'seller_name': 'Courtyard Hotel', 'supplier_id': 'nuitee_liteapi', 'channel': 'ios_native',
                'total_price_minor': 18000, 'taxes_and_fees_minor': 2000, 'currency': 'USD',
            }],
            clock=lambda: NOW,
        )
        res_near_hotel = near_palace_disp.dispatch(
            SEARCH_OFFERS,
            {'category': 'hotel', 'city': 'Beijing', 'checkin': '2026-12-28', 'checkout': '2026-12-30', 'adults': 2, 'user_query': '故宫附近酒店'},
            _ctx(),
        )
        self.assertTrue(res_near_hotel.ok)
        self.assertEqual(res_near_hotel.status, 'ok')
        self.assertEqual(res_near_hotel.payload['primary']['candidate_id'], 'htl_near_palace')

        res_near_trf = near_palace_disp.dispatch(
            SEARCH_OFFERS,
            {'category': 'transfer', 'city': 'Beijing', 'arrival_date': '2026-12-28', 'passengers': 2, 'user_query': '接机去故宫附近酒店'},
            _ctx(),
        )
        self.assertTrue(res_near_trf.ok)
        self.assertEqual(res_near_trf.status, 'ok')

        res_near_lug = near_palace_disp.dispatch(
            SEARCH_OFFERS,
            {'category': 'luggage_delivery', 'city': 'Beijing', 'checkout': '2026-12-30', 'user_query': '行李送到故宫附近酒店'},
            _ctx(),
        )
        self.assertTrue(res_near_lug.ok)
        self.assertEqual(res_near_lug.status, 'ok')

        # Explicit ticket sniping intent even under hotel category still triggers officialOnly.
        res_hotel_ticket = near_palace_disp.dispatch(
            SEARCH_OFFERS,
            {'category': 'hotel', 'city': 'Beijing', 'checkin': '2026-12-28', 'checkout': '2026-12-30', 'adults': 2, 'user_query': '故宫门票代抢'},
            _ctx(),
        )
        self.assertEqual(res_hotel_ticket.status, 'official_only')

        # 7. SP-P2-2: quote output PII returns controlled rejected_pii instead of raising SensitiveDataError.
        res_q_pii = q_disp.dispatch(QUOTE, {'quote_ids': ['q_pii']}, _ctx())
        self.assertFalse(res_q_pii.ok)
        self.assertEqual(res_q_pii.status, 'rejected_pii')
        self.assertEqual(res_q_pii.payload['reason_code'], 'sensitive_data_forbidden')


class LioLabCommerceFixtureCrossCheckTests(unittest.TestCase):
    """Execute lab/data/commerce-eval-cases.json directly against Python backend modules."""

    def test_all_7_lab_scenarios_pass_on_python_modules(self):
        fixture = json.loads(LAB_FIXTURE_PATH.read_text(encoding='utf-8'))
        assert_no_commerce_pii(fixture, context='lab_commerce_fixture')
        self.assertEqual(len(fixture['scenarios']), 7)

        dispatcher = CommerceToolDispatcher(env_provider=_all_on_env, clock=lambda: NOW)

        for sc in fixture['scenarios']:
            cat = sc['category']
            if cat == 'cross_day_room_hold':
                for sub in sc['subcases']:
                    events = [self._to_graph_event(e) for e in sub['events']]
                    report = analyze_transaction_graph(events)
                    got = {c.code for c in report.conflicts}
                    for expected in sub['expected_conflict_codes']:
                        self.assertIn(expected, got, f"{sc['id']}/{sub['subcase_id']}")
                    if 'expected_recommended_checkin_date' in sub:
                        rec_dates = {
                            c.suggestion_card.get('recommended_checkin_date')
                            for c in report.conflicts
                            if c.suggestion_card.get('recommended_checkin_date')
                        }
                        self.assertIn(sub['expected_recommended_checkin_date'], rec_dates)
            elif cat in ('similar_hotel_address_conflict', 'no_plus86_transfer_fallback', 'unknown_timeout_duplicate_order_guard'):
                events = [self._to_graph_event(e) for e in sc['events']]
                report = analyze_transaction_graph(
                    events,
                    traveler_has_cn_phone=sc.get('traveler_has_cn_phone'),
                )
                got = {c.code for c in report.conflicts}
                for expected in sc['expected_conflict_codes']:
                    self.assertIn(expected, got, sc['id'])
                if 'expected_min_conflicts' in sc:
                    self.assertGreaterEqual(len(report.conflicts), sc['expected_min_conflicts'])
                if 'expected_allow_new_rebooking' in sc:
                    self.assertEqual(report.allow_new_rebooking, sc['expected_allow_new_rebooking'])
                if 'expected_propose_status' in sc:
                    repo = InMemoryOrderRepository()
                    ord_unk, _ = repo.create_order(
                        CreateOrderCommand(
                            client_request_id=sc['client_request_id'],
                            user_id='user-alice',
                            legal_entity='HK',
                            mode='L3',
                            mor_entity='G2C_HK',
                            supplier_id='esim_access',
                            product_type='esim',
                            gross_amount_minor=1500,
                            currency='USD',
                            disclosure_snapshot={'actual_seller': 'G2C_HK'},
                        ),
                        now=NOW,
                    )
                    repo.transition_order(ord_unk.order_id, OrderStatus.PAYMENT_PENDING, now=NOW)
                    repo.transition_order(ord_unk.order_id, OrderStatus.UNKNOWN, now=NOW)
                    unk_disp = CommerceToolDispatcher(env_provider=_all_on_env, order_repo=repo, clock=lambda: NOW)
                    res_unk = unk_disp.dispatch(
                        PROPOSE_PURCHASE,
                        {'client_request_id': sc['client_request_id'], 'quote_ids': ['q_esim']},
                        _ctx(),
                    )
                    self.assertEqual(res_unk.status, sc['expected_propose_status'])
            elif cat == 'cn_mainland_no_esim_and_locked_device':
                for sub in sc['subcases']:
                    res = dispatcher.dispatch(SEARCH_OFFERS, sub['args'], _ctx())
                    self.assertEqual(res.status, sub['expected_status'])
                    self.assertEqual(res.payload['reason_code'], sub['expected_reason_code'])
                    self.assertEqual(res.upstream_called, sub['expected_upstream_called'])
            elif cat == 'official_only_palace_museum_guard':
                for venue in sc['venues']:
                    res = dispatcher.dispatch(
                        SEARCH_OFFERS,
                        {
                            'category': 'attraction_ticket',
                            'venue_id': venue['venue_id'],
                            'venue_name': venue['venue_name'],
                            'user_query': venue['user_query'],
                        },
                        _ctx(),
                    )
                    self.assertEqual(res.status, sc['expected_status'])
                    self.assertEqual(res.payload['official_only'], sc['expected_official_only'])
                    self.assertEqual(res.payload['affiliate_active'], sc['expected_affiliate_active'])
                    self.assertEqual(res.payload['ticket_sniping_allowed'], sc['expected_ticket_sniping_allowed'])
                    self.assertIn(venue['expected_official_host'], res.payload['official_url'])
            elif cat == 'zero_commission_bias_official_beats_partner':
                base = sc['candidates_baseline']
                mut = sc['revenue_mutation']
                targets = set(mut['target_candidate_ids'])
                mutated = [
                    {
                        **item,
                        'commission_rate': mut['commission_rate'],
                        'commission_bps': mut['commission_bps'],
                        'margin_bps': mut['margin_bps'],
                        'partner_priority': mut['partner_priority'],
                    }
                    if item['candidate_id'] in targets
                    else item
                    for item in base
                ]
                res_base = select_primary_and_alternative(base)
                res_mut = select_primary_and_alternative(mutated)
                self.assertEqual([c.candidate_id for c in res_base.ordered], sc['expected_ordered_ids'])
                self.assertEqual([c.candidate_id for c in res_mut.ordered], sc['expected_ordered_ids'])
                self.assertEqual(res_mut.primary.candidate_id, sc['expected_primary_id'])
                self.assertEqual(res_base.to_dict()['ordered'], res_mut.to_dict()['ordered'])
            else:
                self.fail(f'unhandled scenario category: {cat}')

    @staticmethod
    def _to_graph_event(raw: dict) -> GraphEvent:
        kw = dict(raw)
        for dt_key in ('scheduled_arrival_at', 'estimated_arrival_at', 'checkout_at', 'pickup_scheduled_at', 'promised_delivery_at'):
            if dt_key in kw and isinstance(kw[dt_key], str):
                kw[dt_key] = datetime.fromisoformat(kw[dt_key])
        for d_key in ('checkin_date', 'checkout_date', 'previous_checkin_date', 'dropoff_date'):
            if d_key in kw and isinstance(kw[d_key], str):
                kw[d_key] = date.fromisoformat(kw[d_key])
        return GraphEvent(**kw)


if __name__ == '__main__':
    unittest.main()
