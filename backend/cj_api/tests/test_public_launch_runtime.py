"""End-to-end runtime integration and cross-process ledger tests for #3648 public-launch guard.

Written with stdlib ``unittest.TestCase`` so both ``python -m unittest discover`` and ``pytest``
load and execute every test cleanly.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import logging
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
import jwt

from cj_api.public_launch_guard import (
    ALL_RUNTIME_SWITCHES,
    CostAlertEvent,
    SWITCH_BLOCKED_SUBJECTS_JSON,
    SWITCH_FREE_DAILY_TURNS_LIMIT,
    SWITCH_FREE_RPM_LIMIT,
    SWITCH_GUARD_ENABLED,
    SWITCH_LLM_COST_BREAKER_FORCE_OPEN,
    SWITCH_LLM_DAILY_BUDGET_USD,
    SWITCH_LLM_DAILY_BUDGET_WARN_RATIO,
    SWITCH_SIGNUP_EMAIL_COOLDOWN_SECONDS,
    SWITCH_SIGNUP_EMAIL_DAILY_LIMIT,
    SWITCH_SIGNUP_IP_DAILY_LIMIT,
    SWITCH_SIGNUP_IP_HOURLY_LIMIT,
    USD_TO_MICRO_USD,
    hash_identifier,
    normalize_email,
    public_launch_guard_enabled,
)
from cj_api.public_launch_runtime import (
    COST_LEDGER_VERSION,
    FileCostLedgerStore,
    PublicLaunchGuardRuntime,
    UNATTRIBUTED_IP,
    cny_fixed_to_micro_usd,
    extract_client_ip,
    install_public_launch_guard,
    model_receipt_micro_usd,
)
from cj_auth.interfaces import VerificationStatus
from cj_auth.jwt_adapter import JWTConfiguration, PyJWTVerifier, StaticPublicKeys, VerificationKey
from cj_usage import authorization_budget as auth_budget
from cj_usage.authorization_budget import AuthorizationBudget, CNY_SCALE, DEADLINE, canonical
from cj_usage.menu_budget import MenuBudget
from cj_usage.metered_exit import BudgetUnknown
from cj_usage.reminder_budget import ReminderBudget
from cj_usage.roadbook_budget import RoadbookBudget
from cj_usage.translation_budget import TranslationBudget
from uuid import UUID


class _FakeClock:
    def __init__(self, start: float = 1_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class _FakeWallClock:
    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, *, days: float = 0, hours: float = 0, minutes: float = 0) -> None:
        self.now += timedelta(days=days, hours=hours, minutes=minutes)


def _make_jwt_material():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_pem = private_key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    config = JWTConfiguration('https://local.g2c.invalid', 'g2c-local', 'RS256', 0)
    keys = StaticPublicKeys({'local-dev': VerificationKey('RS256', public_pem)})
    verifier = PyJWTVerifier(config, keys)

    def sign(subject: str) -> str:
        now = int(datetime.now(timezone.utc).timestamp())
        return jwt.encode(
            {
                'iss': config.issuer,
                'aud': config.audience,
                'sub': subject,
                'iat': now - 1,
                'nbf': now - 1,
                'exp': now + 3600,
            },
            private_key,
            algorithm='RS256',
            headers={'kid': 'local-dev', 'typ': 'JWT'},
        )

    def verify_subject(token: str) -> str | None:
        result = verifier.verify(token)
        if result.status is VerificationStatus.VALID and result.principal is not None:
            return result.principal.subject
        return None

    return sign, verify_subject


def _build_test_app(runtime: PublicLaunchGuardRuntime, verify_subject):
    app = FastAPI()

    @app.get('/health/live')
    async def health_live():
        return {'status': 'alive'}

    @app.get('/health/ready')
    async def health_ready():
        return {'status': 'ready'}

    @app.get('/v1/probe')
    async def probe():
        return {'status': 'ok'}

    @app.get('/v1/notice')
    async def notice():
        return {'notice': None}

    @app.post('/v2/account-email-challenges')
    async def email_challenge(request: Request):
        payload = await request.json()
        return JSONResponse({'challenge_id': 'c1', 'echo_seen': 'email' in payload}, status_code=202)

    @app.post('/v2/account-sessions')
    async def account_sessions(request: Request):
        payload = await request.json()
        return JSONResponse({'session': 'ok', 'method': payload.get('method')})

    @app.post('/v1/demo-invite-sessions')
    async def demo_invite():
        return JSONResponse({'invite': 'ok'})

    @app.post('/v1/messages')
    async def v1_messages():
        return JSONResponse({'sent': 'v1'})

    @app.post('/v2/lio/messages')
    async def v2_lio_messages():
        return JSONResponse({'sent': 'v2-lio'})

    @app.post('/v2/turns')
    async def v2_turns():
        return JSONResponse({'turn_id': 't-1', 'status': 'accepted'}, status_code=202)

    @app.post('/v1/tools/translate')
    async def translate():
        return JSONResponse({'translated': True})

    @app.get('/v2/lio/timeline')
    async def lio_timeline():
        return JSONResponse({'messages': []})

    @app.post('/v1/account/delete')
    async def account_delete():
        return JSONResponse({'deleted': True})

    @app.post('/v1/account-cleanup-operations')
    async def cleanup_ops():
        return JSONResponse({'cleanup': True})

    @app.post('/v1/memory-erasures')
    async def memory_erasures():
        return JSONResponse({'erasure': 'accepted'})

    @app.get('/v1/memory-erasure-progress')
    async def memory_erasure_progress():
        return JSONResponse({'progress': 'complete'})

    @app.get('/v1/commerce/orders/{order_id}')
    async def order_status(order_id: str):
        return JSONResponse({'order_id': order_id, 'status': 'paid'})

    @app.post('/v1/commerce/orders/{order_id}/refund')
    async def order_refund(order_id: str):
        return JSONResponse({'order_id': order_id, 'refund': 'accepted'})

    @app.post('/v1/commerce/esim/orders')
    async def esim_new_sale():
        return JSONResponse({'new_sale': True})

    install_public_launch_guard(app, runtime=runtime, verify_subject=verify_subject)
    return app


def _make_model_receipt(prompt_tokens: int, completion_tokens: int, tag: str) -> dict:
    import hashlib

    return {
        'model_id': 'deepseek-flash',
        'region': 'cn-mainland',
        'endpoint': 'https://api.deepseek.com',
        'receipt_sha256': hashlib.sha256(tag.encode('utf-8')).hexdigest(),
        'usage': {
            'prompt_tokens': prompt_tokens,
            'completion_tokens': completion_tokens,
            'total_tokens': prompt_tokens + completion_tokens,
        },
    }


class TestPublicLaunchRuntime(unittest.TestCase):
    def setUp(self) -> None:
        self.sign, self.verify_subject = _make_jwt_material()
        self.clock = _FakeClock()
        self.wall = _FakeWallClock(datetime(2026, 12, 25, 12, 0, 0, tzinfo=timezone.utc))

    def tearDown(self) -> None:
        PublicLaunchGuardRuntime.uninstall_worker_hooks()

    def test_master_switch_default_off_and_invalid_fails_closed(self) -> None:
        self.assertFalse(public_launch_guard_enabled({}))
        self.assertFalse(public_launch_guard_enabled({SWITCH_GUARD_ENABLED: 'off'}))
        self.assertTrue(public_launch_guard_enabled({SWITCH_GUARD_ENABLED: 'on'}))
        with self.assertLogs('cj_usage.audit', level='WARNING') as captured:
            self.assertTrue(public_launch_guard_enabled({SWITCH_GUARD_ENABLED: 'secret-bad-val'}))
        joined = '\n'.join(captured.output)
        self.assertIn('PUBLIC_GUARD_SWITCH_INVALID', joined)
        self.assertNotIn('secret-bad-val', joined)

    def test_off_mode_is_completely_transparent_for_existing_behavior(self) -> None:
        runtime = PublicLaunchGuardRuntime(
            env={
                SWITCH_GUARD_ENABLED: 'off',
                SWITCH_LLM_DAILY_BUDGET_USD: '0',
                SWITCH_LLM_COST_BREAKER_FORCE_OPEN: 'on',
                SWITCH_BLOCKED_SUBJECTS_JSON: '["user-1"]',
                SWITCH_FREE_RPM_LIMIT: '0',
                SWITCH_FREE_DAILY_TURNS_LIMIT: '0',
                SWITCH_SIGNUP_IP_HOURLY_LIMIT: '0',
            },
            clock=self.clock,
            wall_clock=self.wall,
        )
        client = TestClient(_build_test_app(runtime, self.verify_subject))
        headers = {'Authorization': f'Bearer {self.sign("user-1")}'}
        self.assertEqual(client.post('/v2/lio/messages', headers=headers).status_code, 200)
        self.assertEqual(client.post('/v1/messages', headers=headers).status_code, 200)
        self.assertEqual(
            client.post('/v2/account-email-challenges', json={'email': 'a@example.com'}).status_code,
            202,
        )

    def test_signup_anti_abuse_and_client_ip_spoof_protection(self) -> None:
        self.assertEqual(extract_client_ip([('x-forwarded-for', b'203.0.113.5')]), '203.0.113.5')
        self.assertEqual(extract_client_ip([('x-forwarded-for', b'::ffff:203.0.113.5')]), '203.0.113.5')
        self.assertEqual(extract_client_ip({'X-FORWARDED-FOR': '203.0.113.6'}), '203.0.113.6')
        self.assertEqual(extract_client_ip({'X-Forwarded-For': ''}), UNATTRIBUTED_IP)
        self.assertEqual(
            extract_client_ip([('x-forwarded-for', b'198.51.100.1, 203.0.113.5')]),
            UNATTRIBUTED_IP,
        )
        self.assertEqual(
            extract_client_ip([('x-forwarded-for', b'198.51.100.1'), ('x-forwarded-for', b'203.0.113.5')]),
            UNATTRIBUTED_IP,
        )
        self.assertEqual(extract_client_ip([], 'testclient'), UNATTRIBUTED_IP)

        env = {
            SWITCH_GUARD_ENABLED: 'on',
            SWITCH_SIGNUP_IP_HOURLY_LIMIT: '2',
            SWITCH_SIGNUP_IP_DAILY_LIMIT: '5',
            SWITCH_SIGNUP_EMAIL_COOLDOWN_SECONDS: '60',
            SWITCH_SIGNUP_EMAIL_DAILY_LIMIT: '3',
            SWITCH_LLM_DAILY_BUDGET_USD: '20',
        }
        runtime = PublicLaunchGuardRuntime(env=env, clock=self.clock, wall_clock=self.wall)
        client = TestClient(_build_test_app(runtime, self.verify_subject))

        # 1st email challenge succeeds and replays the exact JSON body to downstream.
        r1 = client.post(
            '/v2/account-email-challenges',
            headers={'X-Forwarded-For': '203.0.113.10'},
            json={'email': 'Traveler@Example.COM'},
        )
        self.assertEqual(r1.status_code, 202)
        self.assertTrue(r1.json()['echo_seen'])

        # Immediate resend from a DIFFERENT IP hits email cooldown (429 + Retry-After).
        r_cool = client.post(
            '/v2/account-email-challenges',
            headers={'X-Forwarded-For': '198.51.100.99'},
            json={'email': 'traveler@example.com'},
        )
        self.assertEqual(r_cool.status_code, 429)
        self.assertEqual(r_cool.json()['code'], 'signup_email_cooldown_active')
        self.assertEqual(r_cool.json()['error']['code'], 'signup_email_cooldown_active')
        self.assertGreater(int(r_cool.headers['Retry-After']), 0)

        # P1-1 regression: OTP cooldown/daily caps on account-email-challenges MUST NOT lock out
        # password sign-in on POST /v2/account-sessions (same email, same or different IP).
        pw_same_ip = client.post(
            '/v2/account-sessions',
            headers={'X-Forwarded-For': '203.0.113.10'},
            json={'method': 'password', 'email': 'traveler@example.com', 'password': 'pw'},
        )
        pw_other_ip = client.post(
            '/v2/account-sessions',
            headers={'X-Forwarded-For': '198.51.100.99'},
            json={'method': 'password', 'email': 'traveler@example.com', 'password': 'pw'},
        )
        self.assertEqual((pw_same_ip.status_code, pw_other_ip.status_code), (200, 200))
        self.assertEqual(pw_same_ip.json()['method'], 'password')

        # Spoofed comma-separated X-Forwarded-For headers collapse to the shared unattributed bucket.
        s1 = client.post(
            '/v1/demo-invite-sessions',
            headers={'X-Forwarded-For': '10.0.0.1, 203.0.113.1'},
        )
        s2 = client.post(
            '/v1/demo-invite-sessions',
            headers={'X-Forwarded-For': '10.0.0.2, 203.0.113.2'},
        )
        s3 = client.post(
            '/v1/demo-invite-sessions',
            headers={'X-Forwarded-For': '10.0.0.3, 203.0.113.3'},
        )
        self.assertEqual((s1.status_code, s2.status_code, s3.status_code), (200, 200, 429))
        self.assertEqual(s3.json()['error']['code'], 'signup_ip_hourly_limit_exceeded')
        self.assertIn('Retry-After', s3.headers)

        # Garbage email passes email extraction as None so IP limits still catch flooding.
        bad_email = client.post(
            '/v2/account-email-challenges',
            headers={'X-Forwarded-For': '10.0.0.4, 203.0.113.4'},
            json={'email': 'not-an-email'},
        )
        self.assertEqual(bad_email.status_code, 429)

    def test_free_rpm_daily_quota_and_error_alignment(self) -> None:
        env = {
            SWITCH_GUARD_ENABLED: 'on',
            SWITCH_FREE_RPM_LIMIT: '2',
            SWITCH_FREE_DAILY_TURNS_LIMIT: '3',
            SWITCH_LLM_DAILY_BUDGET_USD: '20',
        }
        runtime = PublicLaunchGuardRuntime(env=env, clock=self.clock, wall_clock=self.wall)
        client = TestClient(_build_test_app(runtime, self.verify_subject))
        headers = {'Authorization': f'Bearer {self.sign("free-user-1")}'}

        # Read routes never consume chat quota.
        self.assertEqual(client.get('/v2/lio/timeline', headers=headers).status_code, 200)
        self.assertEqual(client.get('/v2/lio/timeline', headers=headers).status_code, 200)
        self.assertEqual(client.get('/v2/lio/timeline', headers=headers).status_code, 200)

        self.assertEqual(client.post('/v2/lio/messages', headers=headers).status_code, 200)
        self.assertEqual(client.post('/v1/messages', headers=headers).status_code, 200)
        rpm = client.post('/v1/tools/translate', headers=headers)
        self.assertEqual(rpm.status_code, 429)
        self.assertEqual(rpm.json()['code'], 'free_rpm_limit_exceeded')
        self.assertEqual(rpm.json()['error']['code'], 'free_rpm_limit_exceeded')
        self.assertEqual(rpm.headers['Retry-After'], '60')

        # Advance past 1 minute: 3rd daily turn succeeds, 4th returns free_daily_quota_exceeded.
        self.clock.advance(61)
        self.assertEqual(client.post('/v2/lio/messages', headers=headers).status_code, 200)
        self.clock.advance(61)
        daily = client.post('/v2/lio/messages', headers=headers)
        self.assertEqual(daily.status_code, 429)
        self.assertEqual(daily.json()['code'], 'free_daily_quota_exceeded')
        self.assertEqual(daily.json()['error']['code'], 'free_daily_quota_exceeded')
        self.assertGreater(int(daily.headers['Retry-After']), 0)

        # Forged JWT with victim sub does not burn a different user's quota.
        forged_headers = {'Authorization': 'Bearer not.a.valid.jwt'}
        self.assertEqual(client.post('/v2/lio/messages', headers=forged_headers).status_code, 200)

    def test_suspension_and_budget_pause_preserve_health_deletion_and_order_exemptions(self) -> None:
        banned = 'banned-secret-subject-42'
        normal = 'normal-user-7'
        env = {
            SWITCH_GUARD_ENABLED: 'on',
            SWITCH_BLOCKED_SUBJECTS_JSON: json.dumps([banned]),
            SWITCH_LLM_DAILY_BUDGET_USD: '0',
            SWITCH_LLM_COST_BREAKER_FORCE_OPEN: 'on',
        }
        runtime = PublicLaunchGuardRuntime(env=env, clock=self.clock, wall_clock=self.wall)
        client = TestClient(_build_test_app(runtime, self.verify_subject))
        banned_headers = {'Authorization': f'Bearer {self.sign(banned)}'}
        normal_headers = {'Authorization': f'Bearer {self.sign(normal)}'}

        with self.assertLogs('cj_usage.audit', level='INFO') as captured:
            blocked_msg = client.post('/v2/lio/messages', headers=banned_headers)
            self.assertEqual(blocked_msg.status_code, 403)
            self.assertEqual(blocked_msg.json()['error']['code'], 'account_suspended')

            blocked_read = client.get('/v2/lio/timeline', headers=banned_headers)
            self.assertEqual(blocked_read.status_code, 403)

            # New sale route is NOT exempt.
            self.assertEqual(client.post('/v1/commerce/esim/orders', headers=banned_headers).status_code, 403)

            # Health, probe, notice, deletion/cleanup, memory erasure, and order status/refund MUST always pass.
            for method, path in (
                ('GET', '/health/live'),
                ('GET', '/health/ready'),
                ('GET', '/v1/probe'),
                ('GET', '/v1/notice'),
                ('POST', '/v1/account/delete'),
                ('POST', '/v1/account-cleanup-operations'),
                ('POST', '/v1/memory-erasures'),
                ('GET', '/v1/memory-erasure-progress'),
                ('GET', '/v1/commerce/orders/ord-123'),
                ('POST', '/v1/commerce/orders/ord-123/refund'),
            ):
                resp = client.request(method, path, headers=banned_headers)
                self.assertEqual(resp.status_code, 200, path)

            # Prefix collision and traversal on memory-erasures MUST remain blocked.
            for bypass in ('/v1/memory-erasures-evil', '/v1/memory-erasures/../messages'):
                resp = client.post(bypass, headers=banned_headers)
                self.assertEqual(resp.status_code, 403, bypass)

            # Normal user hits 503 service_budget_paused on LLM routes, reads/exemptions still work.
            paused = client.post('/v2/lio/messages', headers=normal_headers)
            self.assertEqual(paused.status_code, 503)
            self.assertEqual(paused.json()['error']['code'], 'service_budget_paused')
            self.assertGreater(int(paused.headers['Retry-After']), 0)
            self.assertEqual(client.get('/v2/lio/timeline', headers=normal_headers).status_code, 200)
            self.assertEqual(client.get('/v1/commerce/orders/ord-123', headers=normal_headers).status_code, 200)
            self.assertEqual(client.post('/v1/account/delete', headers=normal_headers).status_code, 200)

        log_text = '\n'.join(captured.output)
        self.assertNotIn(banned, log_text)
        self.assertIn(hash_identifier(banned), log_text)

    def test_cross_process_file_cost_ledger_worker_to_api_and_corrupt_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'public-launch-daily-llm-cost.json'
            # Pricing math sanity: 7.00 CNY (70_000_000) == exact $1.00 (1_000_000 micro-USD).
            self.assertEqual(cny_fixed_to_micro_usd(0), 0)
            self.assertEqual(cny_fixed_to_micro_usd(7 * CNY_SCALE), USD_TO_MICRO_USD)
            self.assertEqual(cny_fixed_to_micro_usd(1), 1)
            # Unpriceable model receipt keeps conservative 1 CNY hold (ceil(10_000_000 / 70) = 142_858).
            self.assertEqual(model_receipt_micro_usd('{}'), 142_858)

            alerts: list[CostAlertEvent] = []
            worker_env = {
                SWITCH_GUARD_ENABLED: 'on',
                SWITCH_LLM_DAILY_BUDGET_USD: '20',
                SWITCH_LLM_DAILY_BUDGET_WARN_RATIO: '0.8',
                SWITCH_LLM_COST_BREAKER_FORCE_OPEN: 'off',
            }
            api_env = dict(worker_env)
            worker_rt = PublicLaunchGuardRuntime(
                env=worker_env,
                cost_ledger_path=ledger_path,
                on_alert=alerts.append,
                wall_clock=self.wall,
            )
            api_rt = PublicLaunchGuardRuntime(
                env=api_env,
                cost_ledger_path=ledger_path,
                wall_clock=self.wall,
            )
            client = TestClient(_build_test_app(api_rt, self.verify_subject))
            headers = {'Authorization': f'Bearer {self.sign("traveler-cost")}'}

            # Before first LLM call (file missing), budget=$20 allows request.
            self.assertEqual(client.post('/v2/lio/messages', headers=headers).status_code, 200)

            # Worker records $16 via real AuthorizationBudget hooks (using DeepSeek pricing:
            # 1_000_000 prompt -> 2 CNY, 1_000_000 completion -> 8 CNY; 560_000 output? Build exact receipts).
            # 1_000_000 completion tokens on deepseek-flash = 8_000_000 * 10^-7 CNY = 8 CNY = 1_142_858 micro-USD.
            # Simpler: test real AuthorizationBudget hook end-to-end with a temp journal directory.
            journal_dir = Path(tmp) / 'journal'
            budget = AuthorizationBudget(journal_dir, clock=lambda: DEADLINE - timedelta(days=1))
            worker_rt.install_worker_hooks()

            # Record 14 settled model receipts of 1_000_000 completion tokens each:
            # each receipt = 80_000_000 (8 CNY) -> ceil(80_000_000 / 70) = 1_142_858 micro-USD.
            # 14 receipts = 16_000_012 micro-USD (>= $16.00 -> triggers 80% warning once).
            for idx in range(14):
                attempt = f'model-cost-{idx}'
                budget.begin(attempt, 'model', f'req-{idx}'.encode('utf-8'))
                budget.finish(attempt, _make_model_receipt(0, 1_000_000, f'tag-{idx}'))

            self.assertEqual([e.event_type for e in alerts], ['budget_warning'])
            self.assertTrue(ledger_path.is_file())
            self.assertEqual(stat.S_IMODE(ledger_path.stat().st_mode), 0o600)
            payload = json.loads(ledger_path.read_text(encoding='utf-8'))
            self.assertEqual(payload['version'], COST_LEDGER_VERSION)
            # API sees >= $16 spent but < $20, so requests still pass.
            self.assertEqual(client.post('/v2/lio/messages', headers=headers).status_code, 200)

            # 4 more receipts push spend to 18 * 1_142_858 = 20_571_444 micro-USD (>= $20.00 -> tripped!).
            for idx in range(14, 18):
                attempt = f'model-cost-{idx}'
                budget.begin(attempt, 'model', f'req-{idx}'.encode('utf-8'))
                budget.finish(attempt, _make_model_receipt(0, 1_000_000, f'tag-{idx}'))

            self.assertEqual([e.event_type for e in alerts], ['budget_warning', 'budget_tripped'])
            # API (separate runtime/store instance reading only the JSON file) immediately returns 503!
            paused = client.post('/v2/lio/messages', headers=headers)
            self.assertEqual(paused.status_code, 503)
            self.assertEqual(paused.json()['error']['code'], 'service_budget_paused')
            # Worker also refuses new model begins BEFORE writing any INTENT row!
            with self.assertRaisesRegex(BudgetUnknown, 'service_budget_paused'):
                budget.begin('model-blocked', 'model', b'blocked')
            self.assertFalse(any(row['attempt_id'] == 'model-blocked' for row in budget.inspect()))

            # Advance across UTC midnight -> auto-resets cleanly.
            self.wall.advance(days=1)
            self.assertEqual(client.post('/v2/lio/messages', headers=headers).status_code, 200)
            budget.begin('model-next-day', 'model', b'next-day')
            budget.finish('model-next-day', _make_model_receipt(1000, 300, 'next-day'))

            # Auxiliary model budget classes also fail closed before mutating the journal when tripped.
            worker_env[SWITCH_LLM_COST_BREAKER_FORCE_OPEN] = 'on'
            fake_auth = mock.MagicMock()
            fake_auth.clock.return_value = self.wall()
            for aux_budget, call in (
                (TranslationBudget(fake_auth), lambda b: b.begin(
                    mock.MagicMock(modality='text', units=1, identifier=lambda s: 't:0', metadata=lambda s, m: {}),
                    0, 'qwen-mt-flash',
                )),
                (MenuBudget(fake_auth), lambda b: b.begin(
                    mock.MagicMock(calls=1, identifier=lambda s: 'm:0', metadata=lambda s: {}),
                    0,
                )),
                (RoadbookBudget(fake_auth), lambda b: b.begin(
                    mock.MagicMock(places=1, identifier=lambda s: 'r:0', metadata=lambda s: {}),
                    0,
                )),
                (ReminderBudget(fake_auth), lambda b: b.begin('a' * 64)),
            ):
                with self.assertRaisesRegex(BudgetUnknown, 'service_budget_paused'):
                    call(aux_budget)
            fake_auth.mutation.assert_not_called()

            # Corrupt ledger file fails closed and is never overwritten.
            worker_env[SWITCH_LLM_COST_BREAKER_FORCE_OPEN] = 'off'
            ledger_path.write_text('{corrupt-json', encoding='utf-8')
            with self.assertLogs('cj_usage.audit', level='WARNING'):
                corrupt_resp = client.post('/v2/lio/messages', headers=headers)
                self.assertEqual(corrupt_resp.status_code, 503)
                self.assertEqual(corrupt_resp.json()['error']['code'], 'service_budget_paused')
                worker_rt.record_model_receipt('ignored', '{}')
            self.assertEqual(ledger_path.read_text(encoding='utf-8'), '{corrupt-json')

    def test_cross_process_file_ledger_concurrent_subprocesses(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'shared.json'
            repo_root = Path(__file__).resolve().parents[3]
            env = dict(os.environ)
            pkg_paths = [str(p) for p in (repo_root / 'backend').iterdir() if p.is_dir()]
            env['PYTHONPATH'] = ':'.join([*pkg_paths, str(repo_root / 'backend'), str(repo_root)])
            script = (
                'from decimal import Decimal\n'
                'import sys\n'
                'from cj_api.public_launch_runtime import FileCostLedgerStore\n'
                'store = FileCostLedgerStore(sys.argv[1])\n'
                'for _ in range(10):\n'
                '    store.add_cost("2026-12-25", 100_000, budget_micro_usd=20_000_000, warn_ratio=Decimal("0.8"))\n'
            )

            def run_child(_):
                return subprocess.run(
                    [sys.executable, '-c', script, str(ledger_path)],
                    env=env,
                    capture_output=True,
                    text=True,
                    check=True,
                )

            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(run_child, range(4)))

            state = FileCostLedgerStore(ledger_path).get_state('2026-12-25')
            self.assertEqual(state.spent_micro_usd, 4_000_000)
            self.assertEqual(state.request_count, 40)

    def test_missing_budget_fails_closed_when_enabled_and_env_flips_dynamically(self) -> None:
        env: dict[str, str] = {SWITCH_GUARD_ENABLED: 'on'}
        runtime = PublicLaunchGuardRuntime(env=env, clock=self.clock, wall_clock=self.wall)
        client = TestClient(_build_test_app(runtime, self.verify_subject))
        headers = {'Authorization': f'Bearer {self.sign("user-z")}'}

        missing_budget = client.post('/v2/lio/messages', headers=headers)
        self.assertEqual(missing_budget.status_code, 503)
        self.assertEqual(missing_budget.json()['error']['code'], 'service_budget_paused')

        env[SWITCH_LLM_DAILY_BUDGET_USD] = '20'
        self.assertEqual(client.post('/v2/lio/messages', headers=headers).status_code, 200)

        # Master switch flipped back off bypasses even force_open.
        env[SWITCH_LLM_COST_BREAKER_FORCE_OPEN] = 'on'
        env[SWITCH_GUARD_ENABLED] = 'off'
        self.assertEqual(client.post('/v2/lio/messages', headers=headers).status_code, 200)

    def test_zero_pii_on_signup_and_cost_logs(self) -> None:
        secret_email = 'VeryPrivateTraveler@Example.ORG'
        secret_ip = '203.0.113.77'
        runtime = PublicLaunchGuardRuntime(
            env={
                SWITCH_GUARD_ENABLED: 'on',
                SWITCH_SIGNUP_IP_HOURLY_LIMIT: '1',
                SWITCH_LLM_DAILY_BUDGET_USD: '20',
            },
            clock=self.clock,
            wall_clock=self.wall,
        )
        client = TestClient(_build_test_app(runtime, self.verify_subject))
        with self.assertLogs('cj_usage.audit', level='INFO') as captured:
            self.assertEqual(
                client.post(
                    '/v2/account-email-challenges',
                    headers={'X-Forwarded-For': secret_ip},
                    json={'email': secret_email},
                ).status_code,
                202,
            )
            self.assertEqual(
                client.post(
                    '/v2/account-email-challenges',
                    headers={'X-Forwarded-For': secret_ip},
                    json={'email': secret_email},
                ).status_code,
                429,
            )
        log_text = '\n'.join(captured.output)
        self.assertNotIn(secret_email, log_text)
        self.assertNotIn(secret_email.lower(), log_text)
        self.assertNotIn(secret_ip, log_text)
        self.assertIn(hash_identifier(normalize_email(secret_email)), log_text)
        self.assertIn(hash_identifier(secret_ip), log_text)

    def test_create_local_app_accepts_public_launch_guard_parameter(self) -> None:
        import inspect
        from cj_api.local_app import create_local_app

        sig = inspect.signature(create_local_app)
        self.assertIn('public_launch_guard', sig.parameters)
        self.assertIsNone(sig.parameters['public_launch_guard'].default)

    def test_roadbook_enrich_stops_before_gaode_and_propagates_503_when_budget_paused(self) -> None:
        from cj_api.lio_roadbook import MemoryRoadbookCache, RoadbookRequest, RoadbookService
        from cj_api.travel_provider import PluginError

        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'cost.json'
            journal_dir = Path(tmp) / 'journal'
            budget = AuthorizationBudget(journal_dir, clock=lambda: DEADLINE - timedelta(days=1))
            runtime = PublicLaunchGuardRuntime(
                env={
                    SWITCH_GUARD_ENABLED: 'on',
                    SWITCH_LLM_DAILY_BUDGET_USD: '20',
                    SWITCH_LLM_COST_BREAKER_FORCE_OPEN: 'on',
                },
                cost_ledger_path=ledger_path,
                wall_clock=self.wall,
            )
            runtime.install_worker_hooks()
            gaode = mock.MagicMock()
            model = mock.MagicMock()
            places = mock.MagicMock()
            svc = RoadbookService(gaode, model, RoadbookBudget(budget), places, MemoryRoadbookCache())
            req = RoadbookRequest.model_validate({
                'version': 'ROADBOOK.1',
                'request_id': str(UUID(int=1)),
                'places': [{'id': 'p1', 'name_zh': '故宫博物院', 'city': '北京'}],
            })
            with self.assertRaises(PluginError) as ctx:
                svc.enrich('local:https://local.g2c.invalid:user-1', req, lambda: None)
            self.assertEqual((ctx.exception.status, ctx.exception.code), (503, 'service_budget_paused'))
            gaode.query.assert_not_called()
            places.begin.assert_not_called()
            model.generate.assert_not_called()

            # Race window: if budget pauses after admits() and before _model(), still propagate 503 (never swallow to 200).
            class _AllowAdmitsBudget(RoadbookBudget):
                def admits(self, operation):
                    return True

                def cache_only(self):
                    return False

            gaode2 = mock.MagicMock()
            gaode2.query.side_effect = [
                ({'status': '1', 'pois': [{'id': 'B000A8UIN8', 'name': '故宫博物院', 'location': '116.397029,39.917839', 'address': '景山前街4号'}]}, b'{}'),
                ({'status': '1', 'pois': []}, b'{}'),
            ]
            places2 = mock.MagicMock()
            places2.begin.return_value = 'a1'
            model2 = mock.MagicMock()

            def _trigger_reserve(language, messages, reserve):
                reserve()
                return ('s1', {'input_tokens': 1, 'output_tokens': 1}, '{}', 'stop')

            model2.generate.side_effect = _trigger_reserve
            svc2 = RoadbookService(gaode2, model2, _AllowAdmitsBudget(budget), places2, MemoryRoadbookCache())
            with self.assertRaises(PluginError) as ctx2:
                svc2.enrich('local:https://local.g2c.invalid:user-1', req, lambda: None)
            self.assertEqual((ctx2.exception.status, ctx2.exception.code), (503, 'service_budget_paused'))

    def test_fifo_cost_ledger_fails_closed_without_blocking(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fifo_path = Path(tmp) / 'fifo-cost.json'
            os.mkfifo(fifo_path)
            with self.assertLogs('cj_usage.audit', level='WARNING'):
                state = FileCostLedgerStore(fifo_path).get_state('2026-12-25')
            self.assertTrue(state.tripped)

    def test_v2_turns_is_llm_guarded_for_budget_rpm_daily_and_suspension(self) -> None:
        """#A05 SRE-03: POST /v2/turns must enforce daily LLM budget, RPM, free daily quota, and suspension."""
        from cj_api.public_launch_runtime import LLM_GUARDED_ROUTES

        self.assertIn(('POST', '/v2/turns'), LLM_GUARDED_ROUTES)
        env = {
            SWITCH_GUARD_ENABLED: 'on',
            SWITCH_FREE_RPM_LIMIT: '2',
            SWITCH_FREE_DAILY_TURNS_LIMIT: '3',
            SWITCH_LLM_DAILY_BUDGET_USD: '20',
            SWITCH_BLOCKED_SUBJECTS_JSON: json.dumps(['banned-v4-user']),
        }
        runtime = PublicLaunchGuardRuntime(env=env, clock=self.clock, wall_clock=self.wall)
        client = TestClient(_build_test_app(runtime, self.verify_subject))
        headers = {'Authorization': f'Bearer {self.sign("v4-user-1")}'}
        banned_headers = {'Authorization': f'Bearer {self.sign("banned-v4-user")}'}

        self.assertEqual(client.post('/v2/turns', headers=banned_headers).status_code, 403)
        self.assertEqual(client.post('/v2/turns', headers=headers).status_code, 202)
        self.assertEqual(client.post('/v2/turns', headers=headers).status_code, 202)
        rpm = client.post('/v2/turns', headers=headers)
        self.assertEqual(rpm.status_code, 429)
        self.assertEqual(rpm.json()['error']['code'], 'free_rpm_limit_exceeded')

        self.clock.advance(61)
        self.assertEqual(client.post('/v2/turns', headers=headers).status_code, 202)
        self.clock.advance(61)
        daily = client.post('/v2/turns', headers=headers)
        self.assertEqual(daily.status_code, 429)
        self.assertEqual(daily.json()['error']['code'], 'free_daily_quota_exceeded')

        # Global LLM budget force-open / zero budget immediately blocks POST /v2/turns with 503.
        env[SWITCH_LLM_COST_BREAKER_FORCE_OPEN] = 'on'
        fresh_headers = {'Authorization': f'Bearer {self.sign("v4-user-2")}'}
        paused = client.post('/v2/turns', headers=fresh_headers)
        self.assertEqual(paused.status_code, 503)
        self.assertEqual(paused.json()['error']['code'], 'service_budget_paused')

    def test_multi_process_shared_quota_and_rpm_across_four_workers(self) -> None:
        """#A05 SRE-03: 4 concurrent worker processes sharing shared_state_dir enforce exact combined limits."""
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp) / 'guard-state'
            ledger_path = Path(tmp) / 'cost.json'
            repo_root = Path(__file__).resolve().parents[3]
            env = dict(os.environ)
            pkg_paths = [str(p) for p in (repo_root / 'backend').iterdir() if p.is_dir()]
            env['PYTHONPATH'] = ':'.join([*pkg_paths, str(repo_root / 'backend'), str(repo_root)])
            script = (
                'from datetime import datetime, timezone\n'
                'import json, sys\n'
                'from cj_api.public_launch_runtime import PublicLaunchGuardRuntime\n'
                'rt = PublicLaunchGuardRuntime(\n'
                '    env={\n'
                '        "CJ_PUBLIC_LAUNCH_GUARD_ENABLED": "on",\n'
                '        "CJ_PUBLIC_FREE_RPM_LIMIT": "100",\n'
                '        "CJ_PUBLIC_FREE_DAILY_TURNS_LIMIT": "5",\n'
                '        "CJ_LLM_DAILY_BUDGET_USD": "20",\n'
                '    },\n'
                '    cost_ledger_path=sys.argv[1],\n'
                '    shared_state_dir=sys.argv[2],\n'
                '    wall_clock=lambda: datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc),\n'
                ')\n'
                'results = [rt.check_request("shared-user", path="/v2/turns", is_llm_route=True).code for _ in range(4)]\n'
                'print(json.dumps(results))\n'
            )

            def run_worker(_):
                done = subprocess.run(
                    [sys.executable, '-c', script, str(ledger_path), str(state_dir)],
                    env=env,
                    capture_output=True,
                    text=True,
                    check=True,
                )
                return json.loads(done.stdout)

            with ThreadPoolExecutor(max_workers=4) as pool:
                all_codes = [code for batch in pool.map(run_worker, range(4)) for code in batch]

            # 4 processes x 4 requests = 16 total attempts; exact shared daily cap = 5 allowed, 11 denied!
            self.assertEqual(len(all_codes), 16)
            self.assertEqual(all_codes.count('allowed'), 5, all_codes)
            self.assertEqual(all_codes.count('free_daily_quota_exceeded'), 11, all_codes)

            # Corrupt shared daily quota file fails closed without overwriting evidence.
            quota_file = state_dir / 'free-daily-quota.json'
            quota_file.write_text('{corrupt', encoding='utf-8')
            rt = PublicLaunchGuardRuntime(
                env={
                    SWITCH_GUARD_ENABLED: 'on',
                    SWITCH_FREE_RPM_LIMIT: '100',
                    SWITCH_FREE_DAILY_TURNS_LIMIT: '5',
                    SWITCH_LLM_DAILY_BUDGET_USD: '20',
                },
                cost_ledger_path=ledger_path,
                shared_state_dir=state_dir,
                wall_clock=self.wall,
            )
            with self.assertLogs('cj_usage.audit', level='WARNING'):
                decision = rt.check_request('another-user', path='/v2/turns', is_llm_route=True)
            self.assertFalse(decision.allowed)
            self.assertEqual(decision.status_code, 429)
            self.assertEqual(quota_file.read_text(encoding='utf-8'), '{corrupt')

    def test_p1_04_untrusted_state_dir_or_lock_symlink_fails_closed_without_500(self) -> None:
        """P1-4: symlink/world-writable state_dir or symlinked .lock fails closed as 429 (never HTTP 500)."""
        from cj_api.public_launch_runtime import FALLBACK_SHARED_STATE_DIR

        self.assertIn(str(os.getuid()), str(FALLBACK_SHARED_STATE_DIR))
        env = {
            SWITCH_GUARD_ENABLED: 'on',
            SWITCH_FREE_RPM_LIMIT: '10',
            SWITCH_FREE_DAILY_TURNS_LIMIT: '10',
            SWITCH_SIGNUP_IP_HOURLY_LIMIT: '10',
            SWITCH_LLM_DAILY_BUDGET_USD: '20',
        }
        headers = {'Authorization': f'Bearer {self.sign("p104-user")}'}
        with tempfile.TemporaryDirectory() as tmp:
            # (a) Symlinked shared_state_dir -> 429 fail-closed, never 500
            real_target = Path(tmp) / 'real-target'
            real_target.mkdir(mode=0o700)
            symlink_dir = Path(tmp) / 'symlink-state'
            symlink_dir.symlink_to(real_target)
            rt_sym = PublicLaunchGuardRuntime(env=env, shared_state_dir=symlink_dir, wall_clock=self.wall)
            client_sym = TestClient(_build_test_app(rt_sym, self.verify_subject), raise_server_exceptions=False)
            with self.assertLogs('cj_usage.audit', level='WARNING'):
                r_turns = client_sym.post('/v2/turns', headers=headers)
                r_signup = client_sym.post('/v2/account-email-challenges', json={'email': 'u@example.com'})
            self.assertEqual(r_turns.status_code, 429)
            self.assertEqual(r_signup.status_code, 429)

            # (b) Pre-existing world-writable (0o777) shared_state_dir -> 429 fail-closed, never 500
            world_dir = Path(tmp) / 'world-state'
            world_dir.mkdir()
            world_dir.chmod(0o777)
            rt_world = PublicLaunchGuardRuntime(env=env, shared_state_dir=world_dir, wall_clock=self.wall)
            client_world = TestClient(_build_test_app(rt_world, self.verify_subject), raise_server_exceptions=False)
            with self.assertLogs('cj_usage.audit', level='WARNING'):
                r_world = client_world.post('/v2/turns', headers=headers)
            self.assertEqual(r_world.status_code, 429)

            # (c) Symlinked .lock file inside a private 0o700 dir -> 429 fail-closed, never 500
            priv_dir = Path(tmp) / 'priv-state'
            priv_dir.mkdir(mode=0o700)
            priv_dir.chmod(0o700)
            decoy = Path(tmp) / 'decoy'
            decoy.write_text('decoy', encoding='utf-8')
            (priv_dir / 'free-rpm.json.lock').symlink_to(decoy)
            rt_lock = PublicLaunchGuardRuntime(env=env, shared_state_dir=priv_dir, wall_clock=self.wall)
            client_lock = TestClient(_build_test_app(rt_lock, self.verify_subject), raise_server_exceptions=False)
            with self.assertLogs('cj_usage.audit', level='WARNING'):
                r_lock = client_lock.post('/v2/turns', headers=headers)
            self.assertEqual(r_lock.status_code, 429)

    def test_p1_04_middleware_offloads_blocking_guard_calls_to_threadpool(self) -> None:
        """P1-4: PublicLaunchGuardMiddleware runs check_signup, verify_subject, and check_request off the event loop thread."""
        import threading

        env = {
            SWITCH_GUARD_ENABLED: 'on',
            SWITCH_FREE_RPM_LIMIT: '10',
            SWITCH_FREE_DAILY_TURNS_LIMIT: '10',
            SWITCH_SIGNUP_IP_HOURLY_LIMIT: '10',
            SWITCH_LLM_DAILY_BUDGET_USD: '20',
        }
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp) / 'tp-state'
            runtime = PublicLaunchGuardRuntime(env=env, shared_state_dir=state_dir, wall_clock=self.wall)
            seen_threads: dict[str, int] = {}
            orig_verify = self.verify_subject
            orig_check_req = runtime.check_request
            orig_check_signup = runtime.check_signup

            def wrapped_verify(token: str) -> str | None:
                seen_threads['verify'] = threading.get_ident()
                return orig_verify(token)

            def wrapped_check_req(*args, **kwargs):
                seen_threads['check_request'] = threading.get_ident()
                return orig_check_req(*args, **kwargs)

            def wrapped_check_signup(*args, **kwargs):
                seen_threads['check_signup'] = threading.get_ident()
                return orig_check_signup(*args, **kwargs)

            runtime.check_request = wrapped_check_req  # type: ignore[method-assign]
            runtime.check_signup = wrapped_check_signup  # type: ignore[method-assign]

            app = _build_test_app(runtime, wrapped_verify)

            @app.get('/loop-thread')
            async def loop_thread():
                return {'tid': threading.get_ident()}

            with TestClient(app) as client:
                loop_tid = client.get('/loop-thread').json()['tid']
                headers = {'Authorization': f'Bearer {self.sign("tp-user")}'}
                self.assertEqual(client.post('/v2/turns', headers=headers).status_code, 202)
                self.assertEqual(client.post('/v2/account-email-challenges', json={'email': 'tp@example.com'}).status_code, 202)
            self.assertEqual(set(seen_threads), {'verify', 'check_request', 'check_signup'})
            for name, tid in seen_threads.items():
                self.assertNotEqual(tid, loop_tid, f'{name} ran on asyncio event loop thread!')

    def test_r2_p1_01_concurrent_private_lock_creation_zero_enoent(self) -> None:
        """R2-P1-1: 8 threads racing to create the same lock file across 25 rounds must never hit APFS ENOENT."""
        import threading
        from cj_api.public_launch_runtime import _open_private_lock_fd

        with tempfile.TemporaryDirectory() as tmp:
            for round_idx in range(25):
                state_dir = Path(tmp) / f'round-{round_idx}'
                lock_path = state_dir / 'race.json.lock'
                barrier = threading.Barrier(8)
                errors: list[BaseException] = []

                def worker() -> None:
                    barrier.wait()
                    try:
                        fd = _open_private_lock_fd(lock_path)
                        os.close(fd)
                    except BaseException as exc:  # pragma: no cover - regression assertion
                        errors.append(exc)

                with ThreadPoolExecutor(max_workers=8) as pool:
                    list(pool.map(lambda _: worker(), range(8)))
                self.assertEqual(errors, [], f'round {round_idx} hit lock-create errors: {errors}')


if __name__ == '__main__':
    unittest.main()
