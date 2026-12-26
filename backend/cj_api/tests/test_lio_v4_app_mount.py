"""Unit tests for Build 109 Phase 1 Integration FastAPI `app.py` `/v2/turns` mount & real auth adapter."""
from __future__ import annotations

import json
import os
import time
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
import jwt

from cj_api.app import create_app
from cj_api.lio_v4_turns import (
    InMemoryFenceAuthorizer,
    V4TurnEngine,
    create_admission_scope_resolver,
)
from cj_api.local_app import scope_for
from cj_auth.admission import AdmissionChecker
from cj_auth.interfaces import CJAccessFacts, Fact
from cj_auth.jwt_adapter import JWTConfiguration, PyJWTVerifier, StaticPublicKeys, VerificationKey


class _PolicyStub:
    def __init__(self, allowed_subjects: set[str], *, state: Fact = Fact.YES) -> None:
        self.allowed_subjects = allowed_subjects
        self.state = state

    def evaluate(self, principal):
        if self.state is Fact.UNKNOWN:
            return CJAccessFacts(principal, Fact.YES, Fact.YES, Fact.UNKNOWN)
        invited = Fact.YES if principal.subject in self.allowed_subjects else Fact.NO
        return CJAccessFacts(principal, Fact.YES, Fact.YES, invited)


class TestAppV2TurnsMountAndAuth(unittest.TestCase):
    def setUp(self) -> None:
        self._env = patch.dict(os.environ, {'CJ_ENV': 'local'})
        self._env.start()
        self.addCleanup(self._env.stop)

        self.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public_pem = self.private_key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        self.issuer = 'https://synthetic.g2c.invalid'
        self.audience = 'g2c-test'
        self.keys = StaticPublicKeys({'k1': VerificationKey('RS256', public_pem)})
        self.jwt_cfg = JWTConfiguration(self.issuer, self.audience, 'RS256', 0)
        self.policy = _PolicyStub({'user-u', 'user-v'})
        self.checker = AdmissionChecker(PyJWTVerifier(self.jwt_cfg, self.keys), self.policy)

    def _mint(self, sub: str, *, exp_offset: int = 120) -> str:
        now = int(time.time())
        return jwt.encode(
            {'iss': self.issuer, 'aud': self.audience, 'sub': sub, 'iat': now - 1, 'nbf': now - 1, 'exp': now + exp_offset},
            self.private_key,
            algorithm='RS256',
            headers={'kid': 'k1'},
        )

    def _turn_body(self, **overrides):
        body = {
            'request_id': 'req-app-1',
            'episode_id': 'ep-app-1',
            'journey_id': None,
            'mode': 'preview',
            'view': {'device_alias': 'ios-u', 'view_id': 'main', 'revision': 1},
            'legs': [{'leg_no': 1, 'city_key': 'CN_440100'}],
            'focus_refs': {'subject': 'pl_gz_beijinglu'},
            'memory_epoch': None,
            'locale': 'zh',
            'input_ref': 'msg-1',
        }
        body.update(overrides)
        return body

    def test_unconfigured_create_app_fails_closed_503_and_preserves_v1_probe(self) -> None:
        app = create_app()
        with TestClient(app) as client:
            probe = client.get('/v1/probe')
            self.assertEqual(probe.status_code, 200)
            self.assertEqual(probe.headers['cache-control'], 'no-store')

            r_post = client.post('/v2/turns', json=self._turn_body())
            r_ev = client.get('/v2/turns/any-id/events?after_seq=0')
            r_snap = client.get('/v2/turns/any-id/snapshot')
            for resp in (r_post, r_ev, r_snap):
                self.assertEqual(resp.status_code, 503)
                self.assertEqual(resp.json()['error']['code'], 'V2_TURNS_UNAVAILABLE')

    def test_real_admission_checker_auth_rejects_spoofed_headers_and_supports_sse_and_snapshot_reconciliation(self) -> None:
        fence = InMemoryFenceAuthorizer()
        scope_u = scope_for(self.issuer, 'user-u')
        fence.initialize_epoch(scope_u, epoch=1)
        engine = V4TurnEngine(mac_key=b'm' * 32, fence_authorizer=fence)
        app = create_app(_v4_turns_engine=engine, _v4_turns_auth_checker=self.checker)

        tok_u = self._mint('user-u')
        tok_v = self._mint('user-v')
        tok_denied = self._mint('user-uninvited')
        tok_expired = self._mint('user-u', exp_offset=-10)

        with TestClient(app) as client:
            # 401 for missing, spoofed header, expired, or duplicate Authorization header
            self.assertEqual(client.post('/v2/turns', json=self._turn_body()).status_code, 401)
            self.assertEqual(
                client.post('/v2/turns', json=self._turn_body(), headers={'X-CJ-Account-Scope': scope_u}).status_code,
                401,
            )
            self.assertEqual(
                client.post('/v2/turns', json=self._turn_body(), headers={'Authorization': f'Bearer {tok_expired}'}).status_code,
                401,
            )
            # 403 for uninvited principal with valid JWT
            self.assertEqual(
                client.post('/v2/turns', json=self._turn_body(), headers={'Authorization': f'Bearer {tok_denied}'}).status_code,
                403,
            )
            # 503 when policy returns UNKNOWN (fail-closed)
            self.policy.state = Fact.UNKNOWN
            self.assertEqual(
                client.post('/v2/turns', json=self._turn_body(), headers={'Authorization': f'Bearer {tok_u}'}).status_code,
                503,
            )
            self.policy.state = Fact.YES

            # 200 OK with application/octet-stream JSON body as well as application/json
            raw_bytes = json.dumps(self._turn_body(memory_epoch=1)).encode('utf-8')
            r1 = client.post(
                '/v2/turns',
                content=raw_bytes,
                headers={'Authorization': f'Bearer {tok_u}', 'Content-Type': 'application/octet-stream'},
            )
            self.assertEqual(r1.status_code, 200, r1.text)
            tid = r1.json()['turn_id']

            # Append verified block, committed receipt, end
            engine.append_event(scope_u, tid, 'verified_block', {'text': '广州北京路'})
            engine.append_event(
                scope_u,
                tid,
                'receipt',
                {'action_id': 'act-reconcile-1', 'outcome': 'SAVED', 'journey_version': 8, 'note': 'Rosewood'},
                item_root_ids=('root-rosewood',),
            )
            engine.append_event(scope_u, tid, 'end', {'outcome': 'done'})

            # SSE preserves Cache-Control: no-store, no-transform and X-Accel-Buffering: no through app.py middleware!
            r_sse = client.get(
                f'/v2/turns/{tid}/events?after_seq=0',
                headers={'Authorization': f'Bearer {tok_u}', 'Accept': 'text/event-stream'},
            )
            self.assertEqual(r_sse.status_code, 200)
            self.assertEqual(r_sse.headers['x-accel-buffering'], 'no')
            self.assertIn('no-store', r_sse.headers['cache-control'])
            self.assertIn('no-transform', r_sse.headers['cache-control'])
            self.assertIn('event: receipt\nid: seq:2\n', r_sse.text)

            # V passing spoofed X-CJ-Account-Scope: scope_u still gets uniform 404!
            r_v = client.get(
                f'/v2/turns/{tid}/events?after_seq=0',
                headers={'Authorization': f'Bearer {tok_v}', 'X-CJ-Account-Scope': scope_u},
            )
            self.assertEqual(r_v.status_code, 404)

            # Revoke root-rosewood -> /snapshot?action_id=act-reconcile-1 preserves SAVED while redacting display!
            fence.revoke_roots(scope_u, ('root-rosewood',))
            r_snap = client.get(
                f'/v2/turns/{tid}/snapshot?action_id=act-reconcile-1',
                headers={'Authorization': f'Bearer {tok_u}'},
            )
            self.assertEqual(r_snap.status_code, 200)
            self.assertNotIn('Rosewood', r_snap.text)
            rec = r_snap.json()['action_reconciliation']
            self.assertTrue(rec['found'])
            self.assertEqual(rec['outcome'], 'SAVED')
            self.assertTrue(rec['redacted'])

            # Duplicate JSON key rejected with 422
            dup = client.post(
                '/v2/turns',
                content=b'{"request_id":"a","request_id":"b"}',
                headers={'Authorization': f'Bearer {tok_u}', 'Content-Type': 'application/json'},
            )
            self.assertEqual(dup.status_code, 422)

    def test_create_app_with_engine_only_fails_closed_on_spoofed_header(self) -> None:
        engine = V4TurnEngine(mac_key=b'z' * 32)
        app = create_app(_v4_turns_engine=engine)
        with TestClient(app) as client:
            r = client.post(
                '/v2/turns',
                json=self._turn_body(),
                headers={'X-CJ-Account-Scope': 'acct:victim'},
            )
            self.assertEqual(r.status_code, 401)

    def test_wire_alignment_validation_and_duplicate_content_encoding_guards(self) -> None:
        fence = InMemoryFenceAuthorizer()
        scope_u = scope_for(self.issuer, 'user-u')
        fence.initialize_epoch(scope_u, epoch=7)
        engine = V4TurnEngine(mac_key=b'w' * 32, fence_authorizer=fence)
        app = create_app(_v4_turns_engine=engine, _v4_turns_auth_checker=self.checker)
        tok_u = self._mint('user-u')

        with TestClient(app) as client:
            # [P1-1] 17 legs -> 422; view.revision=0 -> 422
            legs_17 = [{'leg_no': i, 'city_key': 'CN_440100'} for i in range(1, 18)]
            r_legs = client.post(
                '/v2/turns',
                json=self._turn_body(request_id='req-17-legs', legs=legs_17),
                headers={'Authorization': f'Bearer {tok_u}'},
            )
            self.assertEqual(r_legs.status_code, 422)

            r_rev0 = client.post(
                '/v2/turns',
                json=self._turn_body(
                    request_id='req-rev-0',
                    view={'device_alias': 'ios-u', 'view_id': 'main', 'revision': 0},
                ),
                headers={'Authorization': f'Bearer {tok_u}'},
            )
            self.assertEqual(r_rev0.status_code, 422)

            # [P2-3] Duplicate Content-Encoding header -> 415 UNSUPPORTED_MEDIA_TYPE
            r_dup_enc = client.post(
                '/v2/turns',
                content=json.dumps(self._turn_body(request_id='req-dup-enc')).encode('utf-8'),
                headers=[
                    ('Authorization', f'Bearer {tok_u}'),
                    ('Content-Type', 'application/json'),
                    ('Content-Encoding', 'identity'),
                    ('Content-Encoding', 'gzip'),
                ],
            )
            self.assertEqual(r_dup_enc.status_code, 415)
            self.assertEqual(r_dup_enc.json()['error']['code'], 'UNSUPPORTED_MEDIA_TYPE')

            # Valid turn with opaque episode_id
            r_ok = client.post(
                '/v2/turns',
                json=self._turn_body(
                    request_id='req-cursor-wire',
                    episode_id='ep_a1b2c3d4e5f67890',
                    memory_epoch=7,
                ),
                headers={'Authorization': f'Bearer {tok_u}'},
            )
            self.assertEqual(r_ok.status_code, 200, r_ok.text)
            tid = r_ok.json()['turn_id']
            self.assertEqual(r_ok.json()['episode_id'], 'ep_a1b2c3d4e5f67890')
            for i in range(1, 6):
                engine.append_event(scope_u, tid, 'verified_block', {'n': i})

            # [P1-1] Invalid Last-Event-ID rejected even when after_seq is set; empty/duplicate rejected;
            # valid Last-Event-ID + after_seq takes max(after_seq, last_event_id)!
            r_bad_hdr = client.get(
                f'/v2/turns/{tid}/events?after_seq=0',
                headers={'Authorization': f'Bearer {tok_u}', 'Last-Event-ID': 'garbage'},
            )
            self.assertEqual(r_bad_hdr.status_code, 400)
            self.assertEqual(r_bad_hdr.json()['error']['code'], 'INVALID_CURSOR')

            r_empty_hdr = client.get(
                f'/v2/turns/{tid}/events?after_seq=0',
                headers={'Authorization': f'Bearer {tok_u}', 'Last-Event-ID': ''},
            )
            self.assertEqual(r_empty_hdr.status_code, 400)

            r_dup_hdr = client.get(
                f'/v2/turns/{tid}/events',
                headers=[
                    ('Authorization', f'Bearer {tok_u}'),
                    ('Last-Event-ID', 'seq:1'),
                    ('Last-Event-ID', 'seq:2'),
                ],
            )
            self.assertEqual(r_dup_hdr.status_code, 400)

            r_max = client.get(
                f'/v2/turns/{tid}/events?after_seq=1',
                headers={'Authorization': f'Bearer {tok_u}', 'Last-Event-ID': 'seq:3'},
            )
            self.assertEqual(r_max.status_code, 200)
            self.assertEqual(r_max.json()['after_seq'], 3)
            self.assertEqual([e['seq'] for e in r_max.json()['events']], [4, 5])

            # [P1-1] 410 Gone includes memory_epoch; /snapshot includes min_retained_seq
            engine.expire_cursor(scope_u, tid, new_min_retained_seq=4)
            r_410 = client.get(
                f'/v2/turns/{tid}/events?after_seq=1',
                headers={'Authorization': f'Bearer {tok_u}'},
            )
            self.assertEqual(r_410.status_code, 410)
            self.assertEqual(r_410.json()['error']['memory_epoch'], 7)
            self.assertEqual(r_410.json()['error']['min_retained_seq'], 4)

            r_snap = client.get(
                f'/v2/turns/{tid}/snapshot',
                headers={'Authorization': f'Bearer {tok_u}'},
            )
            self.assertEqual(r_snap.status_code, 200)
            self.assertEqual(r_snap.json()['min_retained_seq'], 4)
            self.assertEqual(r_snap.json()['memory_epoch'], 7)

    def test_admission_scope_resolver_helper_exports(self) -> None:
        resolver = create_admission_scope_resolver(self.checker)
        self.assertTrue(callable(resolver))


if __name__ == '__main__':
    unittest.main()
