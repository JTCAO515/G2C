"""Unit tests for #B01 Transit Flash `layover_turnback` events in Transaction Graph (zero PII)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import unittest

from cj_api.commerce.orders.pii_guard import SensitiveDataError
from cj_api.commerce.transaction_graph import GraphEvent, analyze_transaction_graph

BEIJING = timezone(timedelta(hours=8))


def _dt(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 29, hour, minute, tzinfo=BEIJING)


class LayoverTurnbackTransactionGraphTests(unittest.TestCase):
    def test_inbound_delay_compresses_window_and_downgrades_micro_route_tier(self):
        # PVG: 08:00 scheduled -> delayed 75 min to 09:15; next departure 19:00.
        # latest_turnback = 19:00 - (150 + ceil(38*1.35)[=52] + 20) = 19:00 - 222m = 15:18.
        # orig city arrival = 08:00 + 45 + 38 = 09:23 -> orig net = 355m (4.5h)
        # delayed city arrival = 09:15 + 45 + 38 = 10:38 -> compressed net = 280m (4.5h)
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
        codes = [c.code for c in report.conflicts]
        self.assertIn('LAYOVER_DELAY_COMPRESSED_CITY_WINDOW', codes)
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
        # PVG: 08:00 -> delayed 120 min to 10:00; next departure 17:30.
        # latest_turnback = 17:30 - 222m = 13:48; eff city arrival = 10:00 + 83m = 11:23 -> net = 145m < 210m!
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
        self.assertIn('airside_lounge', conflict.suggestion_card['fallback_channels'])

    def test_roundtrip_a_cn_a_fails_closed_regardless_of_duration(self):
        layover = GraphEvent(
            event_id='lay_can_rt',
            trip_id='trip_layover_3',
            kind='layover_turnback',
            city_key='CN_440100',
            hub_code='CAN',
            terminal_code='T2',
            scheduled_arrival_at=_dt(6, 0),
            next_departure_at=_dt(22, 0),
            is_roundtrip_a_cn_a=True,
        )
        report = analyze_transaction_graph([layover])
        conflict = next(c for c in report.conflicts if c.code == 'LAYOVER_ROUNDTRIP_A_CN_A_INELIGIBLE')
        self.assertEqual(conflict.severity, 'critical')
        self.assertFalse(conflict.suggestion_card['can_enter_city'])
        self.assertTrue(conflict.suggestion_card['block_new_order'])

    def test_on_time_generous_layover_emits_zero_conflicts(self):
        inbound = GraphEvent(
            event_id='flt_hkg_ok',
            trip_id='trip_layover_4',
            kind='flight',
            city_key='CN_810000',
            destination_city_key='CN_810000',
            flight_number='CX889',
            scheduled_arrival_at=_dt(8, 0),
            estimated_arrival_at=_dt(8, 0),
        )
        layover = GraphEvent(
            event_id='lay_hkg_ok',
            trip_id='trip_layover_4',
            kind='layover_turnback',
            city_key='CN_810000',
            hub_code='HKG',
            terminal_code='T1',
            bound_flight_event_id='flt_hkg_ok',
            scheduled_arrival_at=_dt(8, 0),
            next_departure_at=_dt(19, 0),
            live_transfer_minutes=28,
        )
        report = analyze_transaction_graph([inbound, layover])
        self.assertEqual(report.conflicts, ())

    def test_layover_turnback_rejects_pii_and_naive_timestamps(self):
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
                event_id='lay_naive',
                trip_id='trip_naive',
                kind='layover_turnback',
                hub_code='PVG',
                scheduled_arrival_at=_dt(8, 0),
                next_departure_at=datetime(2026, 12, 29, 18, 0),
            )


if __name__ == '__main__':
    unittest.main()
