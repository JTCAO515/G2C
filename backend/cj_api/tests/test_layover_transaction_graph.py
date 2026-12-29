"""Unit tests for #B01 Transit Flash `layover_turnback` events in Transaction Graph (zero PII + R1 P1-3 gates)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import unittest

from cj_api.commerce.orders.pii_guard import SensitiveDataError
from cj_api.commerce.transaction_graph import GraphEvent, analyze_transaction_graph

BEIJING = timezone(timedelta(hours=8))


def _dt(hour: int, minute: int = 0, day: int = 29) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=BEIJING)


class LayoverTurnbackTransactionGraphTests(unittest.TestCase):
    def test_inbound_delay_compresses_window_and_updates_turnback_card(self):
        inbound = GraphEvent(
            event_id='flt_in_1',
            trip_id='trip_layover_1',
            kind='flight',
            city_key='CN_310000',
            destination_city_key='CN_310000',
            flight_number='MU588',
            scheduled_arrival_at=_dt(8, 0),
            estimated_arrival_at=_dt(9, 15),
        )
        layover = GraphEvent(
            event_id='lay_pvg_1',
            trip_id='trip_layover_1',
            kind='layover_turnback',
            city_key='CN_310000',
            hub_code='PVG',
            terminal_code='T2',
            bound_flight_event_id='flt_in_1',
            scheduled_arrival_at=_dt(8, 0),
            next_departure_at=_dt(19, 0),
            live_transfer_minutes=38,
            bags_checked_through=True,
        )
        report = analyze_transaction_graph([inbound, layover])
        conflict = next(c for c in report.conflicts if c.code == 'LAYOVER_DELAY_COMPRESSED_CITY_WINDOW')
        self.assertEqual(conflict.severity, 'high')
        self.assertEqual(conflict.suggestion_card['delay_minutes'], 75)
        self.assertEqual(conflict.suggestion_card['original_net_window_minutes'], 355)
        self.assertEqual(conflict.suggestion_card['compressed_net_window_minutes'], 280)
        self.assertEqual(conflict.suggestion_card['latest_turnback_at'], _dt(15, 18).isoformat())
        self.assertEqual(conflict.suggestion_card['turnback_alert_at'], _dt(14, 48).isoformat())
        self.assertEqual(conflict.suggestion_card['recommended_route_tier'], '4.5h')
        self.assertTrue(conflict.suggestion_card['can_enter_city'])

    def test_inbound_delay_collapsing_window_below_210m_triggers_fail_closed_critical(self):
        inbound = GraphEvent(
            event_id='flt_in_2',
            trip_id='trip_layover_2',
            kind='flight',
            city_key='CN_310000',
            destination_city_key='CN_310000',
            flight_number='CA986',
            scheduled_arrival_at=_dt(8, 0),
            estimated_arrival_at=_dt(10, 0),
        )
        layover = GraphEvent(
            event_id='lay_pvg_2',
            trip_id='trip_layover_2',
            kind='layover_turnback',
            city_key='CN_310000',
            hub_code='PVG',
            terminal_code='T2',
            bound_flight_event_id='flt_in_2',
            scheduled_arrival_at=_dt(8, 0),
            next_departure_at=_dt(17, 30),
            live_transfer_minutes=38,
        )
        report = analyze_transaction_graph([inbound, layover])
        conflict = next(c for c in report.conflicts if c.code == 'LAYOVER_DELAY_COLLAPSED_CITY_WINDOW')
        self.assertEqual(conflict.severity, 'critical')
        self.assertFalse(conflict.suggestion_card['can_enter_city'])
        self.assertTrue(conflict.suggestion_card['block_new_order'])
        self.assertEqual(conflict.suggestion_card['compressed_net_window_minutes'], 145)

    def test_p1_3_cancelled_inbound_flight_emits_critical_conflict(self):
        cancelled = GraphEvent(
            event_id='flt_cancel_1',
            trip_id='trip_layover_cancel',
            kind='flight',
            status='CANCELLED',
            city_key='CN_440100',
            destination_city_key='CN_440100',
            flight_number='CZ328',
            scheduled_arrival_at=_dt(7, 30),
            revision=2,
        )
        layover = GraphEvent(
            event_id='lay_can_t3',
            trip_id='trip_layover_cancel',
            kind='layover_turnback',
            city_key='CN_440100',
            hub_code='CAN',
            terminal_code='T3',
            bound_flight_event_id='flt_cancel_1',
            scheduled_arrival_at=_dt(7, 30),
            next_departure_at=_dt(18, 30),
        )
        report = analyze_transaction_graph([cancelled, layover])
        conflict = next(c for c in report.conflicts if c.code == 'LAYOVER_INBOUND_FLIGHT_CANCELLED')
        self.assertEqual(conflict.severity, 'critical')
        self.assertFalse(conflict.suggestion_card['can_enter_city'])
        self.assertTrue(conflict.suggestion_card['block_new_order'])

    def test_p1_3_unbound_matching_excludes_outbound_flight_and_ignores_other_day_flights(self):
        other_day_delayed = GraphEvent(
            event_id='flt_day25',
            trip_id='trip_layover_match',
            kind='flight',
            city_key='CN_310000',
            destination_city_key='CN_310000',
            flight_number='MU100',
            scheduled_arrival_at=_dt(8, 0, day=25),
            estimated_arrival_at=_dt(12, 0, day=25),
        )
        outbound_delayed = GraphEvent(
            event_id='flt_out',
            trip_id='trip_layover_match',
            kind='flight',
            city_key='CN_310000',
            destination_city_key='CN_310000',
            flight_number='MU999',
            scheduled_arrival_at=_dt(8, 30, day=29),
            estimated_arrival_at=_dt(11, 30, day=29),
        )
        real_inbound = GraphEvent(
            event_id='flt_in_real',
            trip_id='trip_layover_match',
            kind='flight',
            city_key='CN_310000',
            destination_city_key='CN_310000',
            flight_number='MU588',
            scheduled_arrival_at=_dt(8, 0, day=29),
            estimated_arrival_at=_dt(8, 0, day=29),
        )
        layover = GraphEvent(
            event_id='lay_pvg_unbound',
            trip_id='trip_layover_match',
            kind='layover_turnback',
            city_key='CN_310000',
            hub_code='PVG',
            terminal_code='T2',
            scheduled_arrival_at=_dt(8, 0, day=29),
            next_departure_at=_dt(19, 0, day=29),
            outbound_flight_number='MU999',
        )
        report = analyze_transaction_graph([other_day_delayed, outbound_delayed, real_inbound, layover])
        # Real inbound is on time, other-day flight and outbound MU999 must NOT taint the layover!
        self.assertEqual(report.conflicts, ())

    def test_p1_3_layover_exceeding_24h_emits_fail_closed_switch_to_standard_trip(self):
        layover = GraphEvent(
            event_id='lay_long_30h',
            trip_id='trip_layover_long',
            kind='layover_turnback',
            city_key='CN_310000',
            hub_code='PVG',
            terminal_code='T2',
            scheduled_arrival_at=_dt(8, 0, day=28),
            next_departure_at=_dt(14, 0, day=29),  # 30 hours
        )
        report = analyze_transaction_graph([layover])
        conflict = next(c for c in report.conflicts if c.code == 'LAYOVER_EXCEEDS_24H_WINDOW')
        self.assertEqual(conflict.severity, 'high')
        self.assertFalse(conflict.suggestion_card['can_enter_city'])

    def test_roundtrip_a_cn_a_fails_closed_on_mainland_hubs(self):
        layover = GraphEvent(
            event_id='lay_can_rt',
            trip_id='trip_layover_3',
            kind='layover_turnback',
            city_key='CN_440100',
            hub_code='CAN',
            terminal_code='T3',
            scheduled_arrival_at=_dt(6, 0),
            next_departure_at=_dt(22, 0),
            is_roundtrip_a_cn_a=True,
        )
        report = analyze_transaction_graph([layover])
        conflict = next(c for c in report.conflicts if c.code == 'LAYOVER_ROUNDTRIP_A_CN_A_INELIGIBLE')
        self.assertEqual(conflict.severity, 'critical')
        self.assertFalse(conflict.suggestion_card['can_enter_city'])
        self.assertTrue(conflict.suggestion_card['block_new_order'])

    def test_layover_turnback_rejects_pii_and_out_of_range_transfer(self):
        with self.assertRaises(SensitiveDataError):
            GraphEvent(
                event_id='lay_pii',
                trip_id='trip_pii',
                kind='layover_turnback',
                hub_code='PVG',
                terminal_code='Passport E12345678',
                scheduled_arrival_at=_dt(8, 0),
                next_departure_at=_dt(18, 0),
            )
        with self.assertRaises(ValueError):
            GraphEvent(
                event_id='lay_bad_transfer',
                trip_id='trip_bounds',
                kind='layover_turnback',
                hub_code='PVG',
                scheduled_arrival_at=_dt(8, 0),
                next_departure_at=_dt(18, 0),
                live_transfer_minutes=200,
            )


if __name__ == '__main__':
    unittest.main()
