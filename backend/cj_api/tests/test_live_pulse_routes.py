"""FastAPI HTTP contract & OPS-LIVE-PULSE.1 Unix socket protocol tests for Live Pulse (#2969)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import tempfile
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from cj_api.app import create_app
from cj_api.live_pulse import (
    OPS_PROTOCOL_VERSION,
    InMemoryLivePulseRepository,
    LivePulseOpsService,
    LivePulseRateLimiter,
    SignalType,
    SignalValue,
    TriggerSurface,
    ops_socket_answer,
    place_ref_for,
    register_live_pulse_routes,
)
from cj_api.live_pulse.repository import LivePulseError

BASE_TIME = datetime(2026, 12, 30, 4, 20, 0, tzinfo=timezone.utc)
TEST_DEDUPE_PEPPER = b'k' * 32
TEST_DEVICE_PEPPER = b'd' * 32


class _ManualClock:
    def __init__(self, start: datetime = BASE_TIME) -> None:
        self.current = start

    def __call__(self) -> datetime:
        return self.current

    def advance(self, **kwargs) -> None:
        self.current = self.current + timedelta(**kwargs)


class TestLivePulseRoutes(unittest.TestCase):
    def _build_client(
        self,
        *,
        env: dict[str, str],
        clock: _ManualClock | None = None,
        limiter: LivePulseRateLimiter | None = None,
    ) -> tuple[TestClient, InMemoryLivePulseRepository, _ManualClock]:
        clk = clock or _ManualClock()
        repo = InMemoryLivePulseRepository(
            dedupe_pepper=TEST_DEDUPE_PEPPER,
            device_pepper=TEST_DEVICE_PEPPER,
            clock=clk,
        )
        app = FastAPI()

        def resolve_token(token: str) -> tuple[str, int]:
            if token.startswith('t3:'):
                return f'local:https://local.g2c.invalid:{token}', 3
            if token.startswith('t2:'):
                return f'local:https://local.g2c.invalid:{token}', 2
            if token.startswith('t1:'):
                return f'local:https://local.g2c.invalid:{token}', 1
            raise LivePulseError('unauthorized', 401)

        register_live_pulse_routes(
            app,
            repository=repo,
            scope_resolver=resolve_token,
            limiter=limiter,
            environ=env,
            clock=clk,
        )
        return TestClient(app), repo, clk

    def test_fail_closed_404_when_switch_off_and_on_create_app(self) -> None:
        client, _, _ = self._build_client(env={'CJ_LIVE_PULSE_ENABLED': '0'})
        self.assertEqual(client.post('/v1/live-pulse/votes', json={}).status_code, 404)
        self.assertEqual(client.post(f'/v1/live-pulse/votes/lpv_{"a"*32}/undo', json={}).status_code, 404)
        self.assertEqual(client.delete('/v1/live-pulse/identity-salt').status_code, 404)
        self.assertEqual(client.get('/v1/live-pulse/summaries?place_ids=pl_bj_gugong').status_code, 404)
        self.assertEqual(client.get('/v1/public/live-pulse/export').status_code, 404)

        # Verify default mount on cj_api.app.create_app() is strictly fail-closed 404
        old_env = os.environ.get('CJ_ENV')
        old_lp = os.environ.pop('CJ_LIVE_PULSE_ENABLED', None)
        os.environ['CJ_ENV'] = 'local'
        try:
            root_app = create_app()
            root_client = TestClient(root_app)
            self.assertEqual(root_client.get('/v1/live-pulse/summaries?place_ids=pl_bj_gugong').status_code, 404)
            self.assertEqual(root_client.get('/v1/public/live-pulse/export').status_code, 404)
        finally:
            if old_env is None:
                os.environ.pop('CJ_ENV', None)
            else:
                os.environ['CJ_ENV'] = old_env
            if old_lp is not None:
                os.environ['CJ_LIVE_PULSE_ENABLED'] = old_lp

    def test_vote_validation_zero_free_text_zero_amap_and_duplicate_keys(self) -> None:
        client, _, _ = self._build_client(env={'CJ_LIVE_PULSE_ENABLED': '1'})
        headers = {'Authorization': 'Bearer t2:alice', 'X-G2C-Device-Token': 'dev-alice'}

        # Unauthenticated -> 401
        self.assertEqual(client.post('/v1/live-pulse/votes', json={}).status_code, 401)

        # Extra free-text / PII / GPS fields -> 400
        bad_extra = {
            'schema_version': 'live-pulse.1',
            'place_id': 'pl_bj_gugong',
            'signal_type': 'queue_band',
            'signal_value': 'lt_15m',
            'trigger_surface': 'show_card_dismiss',
            'note': 'Call me at 13800138000',
        }
        self.assertEqual(client.post('/v1/live-pulse/votes', headers=headers, json=bad_extra).status_code, 400)

        # Duplicate JSON keys -> 400
        dup_raw = (
            '{"schema_version":"live-pulse.1","place_id":"pl_bj_gugong","place_id":"pl_bj_gugong",'
            '"signal_type":"queue_band","signal_value":"lt_15m","trigger_surface":"show_card_dismiss"}'
        )
        self.assertEqual(
            client.post('/v1/live-pulse/votes', headers={**headers, 'Content-Type': 'application/json'}, content=dup_raw).status_code,
            400,
        )

        # Amap POI ID / unknown place -> 422
        for bad_place in ('B000A83C36', 'pl_bj_amap_gate', 'pl_bj_nonexistent_venue'):
            resp = client.post('/v1/live-pulse/votes', headers=headers, json={
                'schema_version': 'live-pulse.1',
                'place_id': bad_place,
                'signal_type': 'queue_band',
                'signal_value': 'lt_15m',
                'trigger_surface': 'show_card_dismiss',
            })
            self.assertEqual(resp.status_code, 422, bad_place)

        # Stale offline queue_band (>1200s) -> 422
        resp = client.post('/v1/live-pulse/votes', headers=headers, json={
            'schema_version': 'live-pulse.1',
            'place_id': 'pl_bj_gugong',
            'signal_type': 'queue_band',
            'signal_value': 'lt_15m',
            'trigger_surface': 'offline_outbox_flush',
            'client_queued_age_seconds': 1201,
        })
        self.assertEqual(resp.status_code, 422)

        # Signal/category mismatch (english_menu_available on attraction) -> 422
        resp = client.post('/v1/live-pulse/votes', headers=headers, json={
            'schema_version': 'live-pulse.1',
            'place_id': 'pl_bj_gugong',
            'signal_type': 'english_menu_available',
            'signal_value': 'available',
            'trigger_surface': 'place_page_strip',
        })
        self.assertEqual(resp.status_code, 422)

    def test_422_validation_does_not_consume_rate_limit_and_xff_spoof_collapses_and_shanghai_export_day(self) -> None:
        # P2-15b: Invalid 422 votes must NOT burn hourly rate-limit quota
        client, _, _ = self._build_client(
            env={'CJ_LIVE_PULSE_ENABLED': '1', 'CJ_LIVE_PULSE_PUBLIC_EXPORT_ENABLED': '1'},
            clock=_ManualClock(datetime(2026, 12, 30, 17, 0, 0, tzinfo=timezone.utc)),  # 2026-12-31 01:00 CST
            limiter=LivePulseRateLimiter(account_hourly_limit=2, ip_hourly_limit=3),
        )
        hdrs = {'Authorization': 'Bearer t2:quota-user', 'X-G2C-Device-Token': 'qdev-1'}
        for bad_body in (
            # signal_value_mismatch
            {'schema_version': 'live-pulse.1', 'place_id': 'pl_bj_gugong',
             'signal_type': 'queue_band', 'signal_value': 'card_ok', 'trigger_surface': 'place_page_strip'},
            # signal_category_mismatch
            {'schema_version': 'live-pulse.1', 'place_id': 'pl_bj_gugong',
             'signal_type': 'english_menu_available', 'signal_value': 'available', 'trigger_surface': 'place_page_strip'},
            # offline_event_too_stale
            {'schema_version': 'live-pulse.1', 'place_id': 'pl_bj_gugong',
             'signal_type': 'queue_band', 'signal_value': 'lt_15m', 'trigger_surface': 'offline_outbox_flush',
             'client_queued_age_seconds': 1500},
        ):
            r = client.post('/v1/live-pulse/votes', headers=hdrs, json=bad_body)
            self.assertEqual(r.status_code, 422)
        # Valid vote still succeeds despite 3 prior 422s with account_hourly_limit=2!
        ok_resp = client.post('/v1/live-pulse/votes', headers=hdrs, json={
            'schema_version': 'live-pulse.1',
            'place_id': 'pl_bj_gugong',
            'signal_type': 'queue_band',
            'signal_value': 'lt_15m',
            'trigger_surface': 'place_page_strip',
        })
        self.assertEqual(ok_resp.status_code, 201)

        # P1-4: Multi-hop spoofed X-Forwarded-For collapses via extract_client_ip -> 429 ip_rate_limited
        client_xff, _, _ = self._build_client(
            env={'CJ_LIVE_PULSE_ENABLED': '1'},
            limiter=LivePulseRateLimiter(account_hourly_limit=10, ip_hourly_limit=3),
        )
        for i in range(3):
            r = client_xff.post(
                '/v1/live-pulse/votes',
                headers={
                    'Authorization': f'Bearer t2:spoof-{i}',
                    'X-G2C-Device-Token': f'sdev-{i}',
                    'X-Forwarded-For': f'203.0.113.{10 + i}, 10.0.0.1',
                },
                json={
                    'schema_version': 'live-pulse.1',
                    'place_id': 'pl_bj_gugong',
                    'signal_type': 'passport_gate_smooth',
                    'signal_value': 'direct_scan_ok',
                    'trigger_surface': 'place_page_strip',
                },
            )
            self.assertEqual(r.status_code, 201)
        r_blocked = client_xff.post(
            '/v1/live-pulse/votes',
            headers={
                'Authorization': 'Bearer t2:spoof-99',
                'X-G2C-Device-Token': 'sdev-99',
                'X-Forwarded-For': '198.51.100.77, 10.0.0.2',
            },
            json={
                'schema_version': 'live-pulse.1',
                'place_id': 'pl_bj_gugong',
                'signal_type': 'passport_gate_smooth',
                'signal_value': 'direct_scan_ok',
                'trigger_surface': 'place_page_strip',
            },
        )
        self.assertEqual(r_blocked.status_code, 429)
        self.assertEqual(r_blocked.json()['error'], 'ip_rate_limited')

        # P2-12: Public export formats last_observed_day in Asia/Shanghai (17:00 UTC == next day CST)
        client_sh, _, _ = self._build_client(
            env={'CJ_LIVE_PULSE_ENABLED': '1', 'CJ_LIVE_PULSE_PUBLIC_EXPORT_ENABLED': '1'},
            clock=_ManualClock(datetime(2026, 12, 30, 17, 0, 0, tzinfo=timezone.utc)),
        )
        for i in range(5):
            self.assertEqual(
                client_sh.post(
                    '/v1/live-pulse/votes',
                    headers={'Authorization': f'Bearer t2:sh-{i}', 'X-G2C-Device-Token': f'shdev-{i}'},
                    json={
                        'schema_version': 'live-pulse.1',
                        'place_id': 'pl_bj_gugong',
                        'signal_type': 'passport_gate_smooth',
                        'signal_value': 'direct_scan_ok',
                        'trigger_surface': 'place_page_strip',
                    },
                ).status_code,
                201,
            )
        exp = client_sh.get('/v1/public/live-pulse/export').json()
        self.assertEqual(exp['places'][0]['signals'][0]['last_observed_day'], '2026-12-31')

    def test_vote_lifecycle_idempotency_device_lock_undo_salt_and_summaries_etag(self) -> None:
        client, _, clock = self._build_client(env={'CJ_LIVE_PULSE_ENABLED': 'on'})
        payload = {
            'schema_version': 'live-pulse.1',
            'place_id': 'pl_bj_gugong',
            'signal_type': 'queue_band',
            'signal_value': 'lt_15m',
            'trigger_surface': 'show_card_dismiss',
        }
        # First vote -> 201 Created
        r1 = client.post('/v1/live-pulse/votes', headers={'Authorization': 'Bearer t2:u1', 'X-G2C-Device-Token': 'd1'}, json=payload)
        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r1.headers.get('cache-control'), 'no-store')
        d1 = r1.json()
        self.assertEqual(d1['outcome'], 'recorded')
        self.assertEqual(d1['updated_summary']['badge_state'], 'insufficient_data')
        undo_token = d1['undo_token']
        event_id = d1['event_id']

        # Identical repeat within cooldown -> 200 idempotent_noop
        r_dup = client.post('/v1/live-pulse/votes', headers={'Authorization': 'Bearer t2:u1', 'X-G2C-Device-Token': 'd1'}, json=payload)
        self.assertEqual(r_dup.status_code, 200)
        self.assertEqual(r_dup.json()['outcome'], 'idempotent_noop')

        # Conflicting value within cooldown -> 409 cooldown_active
        r_conf = client.post('/v1/live-pulse/votes', headers={'Authorization': 'Bearer t2:u1', 'X-G2C-Device-Token': 'd1'},
                             json={**payload, 'signal_value': 'gt_45m'})
        self.assertEqual(r_conf.status_code, 409)
        self.assertEqual(r_conf.json()['error'], 'cooldown_active')

        # Different account on SAME device same day -> 409 device_daily_limit_reached
        r_dev = client.post('/v1/live-pulse/votes', headers={'Authorization': 'Bearer t2:u2', 'X-G2C-Device-Token': 'd1'}, json=payload)
        self.assertEqual(r_dev.status_code, 409)
        self.assertEqual(r_dev.json()['error'], 'device_daily_limit_reached')

        # Wrong undo token -> 403; valid undo -> 200
        self.assertEqual(
            client.post(f'/v1/live-pulse/votes/{event_id}/undo', headers={'Authorization': 'Bearer t2:u1'},
                        json={'undo_token': 'x' * 24}).status_code,
            403,
        )
        r_undo = client.post(f'/v1/live-pulse/votes/{event_id}/undo', headers={'Authorization': 'Bearer t2:u1'},
                             json={'undo_token': undo_token})
        self.assertEqual(r_undo.status_code, 200)
        self.assertEqual(r_undo.json()['outcome'], 'undone')

        # Now 3 independent travelers vote lt_15m -> verified_consensus
        for idx in (1, 2, 3):
            res = client.post(
                '/v1/live-pulse/votes',
                headers={'Authorization': f'Bearer t2:user{idx}', 'X-G2C-Device-Token': f'dev{idx}'},
                json=payload,
            )
            self.assertEqual(res.status_code, 201)

        # Undo window expiry after 11 minutes -> 410 Gone
        last_ev = res.json()['event_id']
        last_tok = res.json()['undo_token']
        clock.advance(minutes=11)
        r_late = client.post(f'/v1/live-pulse/votes/{last_ev}/undo', headers={'Authorization': 'Bearer t2:user3'},
                             json={'undo_token': last_tok})
        self.assertEqual(r_late.status_code, 410)

        # Batch summaries by UUIDv5 place_ref + ETag 304
        ref = str(place_ref_for('pl_bj_gugong'))
        s1 = client.get(f'/v1/live-pulse/summaries?place_refs={ref}', headers={'Authorization': 'Bearer t2:user1'})
        self.assertEqual(s1.status_code, 200)
        etag = s1.headers['etag']
        items = s1.json()['items']
        self.assertEqual(len(items), 1)
        self.assertTrue(items[0]['verified_this_week'])
        self.assertEqual(items[0]['signals'][0]['badge_state'], 'verified_consensus')

        s2 = client.get(
            f'/v1/live-pulse/summaries?place_refs={ref}',
            headers={'Authorization': 'Bearer t2:user1', 'If-None-Match': etag},
        )
        self.assertEqual(s2.status_code, 304)

        # After 3h, queue_band expires and disappears from summaries
        clock.advance(hours=3, minutes=5)
        s3 = client.get(f'/v1/live-pulse/summaries?place_ids=pl_bj_gugong', headers={'Authorization': 'Bearer t2:user1'})
        self.assertEqual(s3.status_code, 200)
        self.assertEqual(s3.json()['items'][0]['signals'], [])

        # Identity salt rotation endpoint
        r_rot = client.delete('/v1/live-pulse/identity-salt', headers={'Authorization': 'Bearer t2:user1'})
        self.assertEqual(r_rot.status_code, 200)
        self.assertEqual(r_rot.json()['status'], 'rotated')

    def test_public_k5_export_and_rate_limit_and_impossible_velocity(self) -> None:
        client, _, clock = self._build_client(
            env={'CJ_LIVE_PULSE_ENABLED': '1', 'CJ_LIVE_PULSE_PUBLIC_EXPORT_ENABLED': '1'},
            limiter=LivePulseRateLimiter(account_hourly_limit=5, ip_hourly_limit=40),
        )
        payload = {
            'schema_version': 'live-pulse.1',
            'place_id': 'pl_bj_gugong',
            'signal_type': 'passport_gate_smooth',
            'signal_value': 'direct_scan_ok',
            'trigger_surface': 'place_page_strip',
        }
        # 4 travelers (<5): verified in app, MUST NOT appear in public k>=5 export
        for i in range(4):
            res = client.post(
                '/v1/live-pulse/votes',
                headers={'Authorization': f'Bearer t2:pub{i}', 'X-G2C-Device-Token': f'pdev{i}'},
                json=payload,
            )
            self.assertEqual(res.status_code, 201)
        exp4 = client.get('/v1/public/live-pulse/export')
        self.assertEqual(exp4.status_code, 200)
        self.assertEqual(exp4.json()['places'], [])

        # 5th independent traveler reaches k=5 -> appears in public export with date-only bucket
        res5 = client.post(
            '/v1/live-pulse/votes',
            headers={'Authorization': 'Bearer t2:pub4', 'X-G2C-Device-Token': 'pdev4'},
            json=payload,
        )
        self.assertEqual(res5.status_code, 201)
        exp5 = client.get('/v1/public/live-pulse/export')
        self.assertEqual(exp5.status_code, 200)
        body = exp5.json()
        self.assertEqual(len(body['places']), 1)
        sig = body['places'][0]['signals'][0]
        self.assertEqual(sig['independent_travelers_90d'], 5)
        self.assertRegex(sig['last_observed_day'], r'^\d{4}-\d{2}-\d{2}$')
        # Zero hash/user keys leaked
        raw_text = json.dumps(body)
        for forbidden in ('dedupe_hmac', 'device_fp', 'scope', 'amap_id', 'undo_token'):
            self.assertNotIn(forbidden, raw_text)

        # Impossible velocity: >3 non-adjacent regions in 6h downgrades vote to tier=1 (ignored in N_ind)
        far_places = ['pl_bj_gugong', 'pl_sh_yuyuan', 'pl_gz_canton_tower', 'pl_cd_panda_base']
        # Pick 4 guaranteed places from distinct clusters in catalog
        _, repo, _ = self._build_client(env={'CJ_LIVE_PULSE_ENABLED': '1'})
        by_city = {}
        for city in ('beijing', 'shanghai', 'guangzhou', 'chengdu'):
            for pid in repo.place_index._by_id:
                meta = repo.place_index.get(pid)
                if meta and meta.city_slug == city:
                    by_city[city] = pid
                    break
        self.assertEqual(len(by_city), 4)
        for idx, pid in enumerate(by_city.values()):
            r = client.post(
                '/v1/live-pulse/votes',
                headers={'Authorization': 'Bearer t3:teleporter', 'X-G2C-Device-Token': f'tdev{idx}'},
                json={
                    'schema_version': 'live-pulse.1',
                    'place_id': pid,
                    'signal_type': 'venue_unexpectedly_closed',
                    'signal_value': 'open_confirmed',
                    'trigger_surface': 'place_page_strip',
                },
            )
            self.assertEqual(r.status_code, 201)
            if idx == 3:
                # 4th distant region in 6h was downgraded to tier=1 -> independent_n stays 0
                self.assertEqual(r.json()['updated_summary']['independent_n'], 0)

        # 6th call within 1h hits account_hourly_limit=5 -> 429 with Retry-After
        r5 = client.post(
            '/v1/live-pulse/votes',
            headers={'Authorization': 'Bearer t3:teleporter', 'X-G2C-Device-Token': 'tdev99'},
            json={
                'schema_version': 'live-pulse.1',
                'place_id': by_city['beijing'],
                'signal_type': 'wifi_or_signal_dead_zone',
                'signal_value': 'signal_ok',
                'trigger_surface': 'place_page_strip',
            },
        )
        self.assertEqual(r5.status_code, 201)
        r6 = client.post(
            '/v1/live-pulse/votes',
            headers={'Authorization': 'Bearer t3:teleporter', 'X-G2C-Device-Token': 'tdev100'},
            json={
                'schema_version': 'live-pulse.1',
                'place_id': by_city['shanghai'],
                'signal_type': 'wifi_or_signal_dead_zone',
                'signal_value': 'signal_ok',
                'trigger_surface': 'place_page_strip',
            },
        )
        self.assertEqual(r6.status_code, 429)
        self.assertIn('retry-after', r6.headers)

    def test_ops_live_pulse_1_socket_protocol(self) -> None:
        clk = _ManualClock()
        repo = InMemoryLivePulseRepository(
            dedupe_pepper=TEST_DEDUPE_PEPPER,
            device_pepper=TEST_DEVICE_PEPPER,
            clock=clk,
        )
        # Trigger P0 CRITICAL_CLOSURE_ALERT on official-only pl_bj_gugong
        for idx in (1, 2):
            repo.submit_vote(
                scope=f'local:https://local.g2c.invalid:t3-{idx}',
                place_id='pl_bj_gugong',
                signal_type=SignalType.VENUE_UNEXPECTEDLY_CLOSED,
                signal_value=SignalValue.UNEXPECTEDLY_CLOSED,
                trigger_surface=TriggerSurface.PLACE_PAGE_STRIP,
                trust_tier=3,
                device_token=f'ops-dev-{idx}',
                now_utc=clk(),
            )

        # Disabled by default (fail-closed)
        disabled_svc = LivePulseOpsService(repo, environ={})
        req_list = (json.dumps({
            'version': OPS_PROTOCOL_VERSION, 'op': 'list_anomalies', 'staff': 'jt_admin', 'limit': 20,
        }) + '\n').encode('utf-8')
        self.assertEqual(ops_socket_answer(disabled_svc, req_list)['outcome'], 'feature_disabled')

        svc = LivePulseOpsService(repo, environ={'CJ_OPS_LIVE_PULSE_ENABLED': '1'})
        # Duplicate JSON key refused
        dup = b'{"version":"OPS-LIVE-PULSE.1","op":"list_anomalies","staff":"jt_admin","staff":"jt_admin","limit":10}\n'
        self.assertEqual(ops_socket_answer(svc, dup)['outcome'], 'invalid')

        # List anomalies
        listed = ops_socket_answer(svc, req_list)
        self.assertEqual(listed['outcome'], 'ok')
        self.assertEqual(len(listed['anomalies']), 1)
        anomaly = listed['anomalies'][0]
        self.assertEqual(anomaly['rule_code'], 'CRITICAL_CLOSURE_ALERT')
        self.assertEqual(anomaly['severity'], 'P0')

        # Place detail contains zero PII/hashes
        req_detail = (json.dumps({
            'version': OPS_PROTOCOL_VERSION, 'op': 'place_detail', 'staff': 'jt_admin', 'place_id': 'pl_bj_gugong',
        }) + '\n').encode('utf-8')
        detail = ops_socket_answer(svc, req_detail)
        self.assertEqual(detail['outcome'], 'ok')
        self.assertEqual(detail['detail']['tier_distribution']['tier_3'], 2)
        self.assertNotIn('dedupe_hmac', json.dumps(detail))

        # Resolve anomaly + bilateral JSONL audit log
        with tempfile.TemporaryDirectory() as tmpdir:
            audit_path = Path(tmpdir) / 'ops-live-pulse-audit.jsonl'
            req_resolve = (json.dumps({
                'version': OPS_PROTOCOL_VERSION,
                'op': 'resolve_anomaly',
                'staff': 'jt_admin',
                'anomaly_id': anomaly['anomaly_id'],
                'action': 'confirm_alert',
                'quarantine_window_hours': None,
                'shield_hours': None,
                'override_value': 'unexpectedly_closed',
                'override_hours': 24,
                'official_notice_url': 'https://www.dpm.org.cn/notice/20261230',
                'reason': 'Confirmed temporary maintenance closure on official Palace Museum website.',
            }) + '\n').encode('utf-8')
            resolved = ops_socket_answer(svc, req_resolve, audit_log=audit_path)
            self.assertEqual(resolved['outcome'], 'ok')
            self.assertEqual(resolved['resolution']['badge_state'], 'admin_override_locked')
            lines = audit_path.read_text(encoding='utf-8').splitlines()
            self.assertEqual(len(lines), 1)
            self.assertEqual(json.loads(lines[0])['action'], 'confirm_alert')

            # Audit tail
            req_tail = (json.dumps({
                'version': OPS_PROTOCOL_VERSION, 'op': 'audit_tail', 'staff': 'jt_admin', 'limit': 10,
            }) + '\n').encode('utf-8')
            tail = ops_socket_answer(svc, req_tail)
            self.assertEqual(tail['outcome'], 'ok')
            self.assertEqual(len(tail['audit']), 1)
            self.assertEqual(tail['audit'][0]['staff_username'], 'jt_admin')


if __name__ == '__main__':
    unittest.main()
