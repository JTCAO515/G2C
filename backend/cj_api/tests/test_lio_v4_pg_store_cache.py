"""Unit tests for #A05 SRE-07: PgV4TurnStore 60s schema-contract cache, live pin eviction & bounded LRU caches."""
from __future__ import annotations

import unittest

from cj_api.lio_v4.pg_store import PgV4TurnStore
from cj_api.lio_v4_turns import ServiceGateClosedError


class _FakeCur:
    def __init__(self, state: dict) -> None:
        self.state = state
        self._row = None

    def execute(self, sql: str, params=None):
        low = ' '.join(sql.lower().split())
        if 'cj_v4_restore_fence_ready' in low:
            self.state['full_checks'] += 1
            self._row = (self.state['ready'],)
        elif 'from cj.deployment_identity d join public.cj_v4_restore_fence_pin' in low:
            self.state['fast_checks'] += 1
            if self.state['pin_matches']:
                self._row = (self.state['instance'],)
            else:
                self._row = None
        elif 'from cj.deployment_identity d where d.singleton = true' in low:
            self._row = (self.state['instance'],)
        else:
            raise AssertionError(f'Unexpected SQL: {sql}')
        return self

    def fetchone(self):
        return self._row


class PgV4StoreCacheTests(unittest.TestCase):
    def test_schema_contract_cache_hits_within_60s_and_evicts_instantly_on_instance_or_pin_change(self) -> None:
        now_ms = [1_000_000.0]
        digest = 'a' * 64
        store = PgV4TurnStore(
            connect_fn=lambda: None,  # unused for direct helper test
            expected_registry_sha256=digest,
            require_restore_pin=True,
            mono_clock_ms=lambda: now_ms[0],
        )
        state = {'full_checks': 0, 'fast_checks': 0, 'ready': True, 'pin_matches': True, 'instance': 'inst-1'}
        cur = _FakeCur(state)

        # 1. Cold call runs full cj_v4_restore_fence_ready()
        store._verify_restore_fence_pin_in_tx(cur)
        self.assertEqual((state['full_checks'], state['fast_checks']), (1, 0))

        # 2. Subsequent calls within 60s hit the fast 1-row pin check (zero catalog scans!)
        now_ms[0] += 30_000.0
        store._verify_restore_fence_pin_in_tx(cur)
        store._verify_restore_fence_pin_in_tx(cur)
        self.assertEqual((state['full_checks'], state['fast_checks']), (1, 2))

        # 3. Instance rotation / restore changes live instance -> instant fail-closed cache eviction!
        state['instance'] = 'inst-2'
        state['ready'] = False
        with self.assertRaises(ServiceGateClosedError):
            store._verify_restore_fence_pin_in_tx(cur)
        self.assertEqual(state['full_checks'], 2)

        # 4. After operator reconciles new instance, full check passes and re-caches for new instance
        state['ready'] = True
        store._verify_restore_fence_pin_in_tx(cur)
        self.assertEqual(state['full_checks'], 3)

        # 5. TTL expiry (>= 60s) forces full schema-contract re-check
        now_ms[0] += 61_000.0
        store._verify_restore_fence_pin_in_tx(cur)
        self.assertEqual(state['full_checks'], 4)

    def test_overlays_and_redact_tokens_are_lru_bounded(self) -> None:
        store = PgV4TurnStore(
            connect_fn=lambda: None,
            expected_registry_sha256='b' * 64,
            require_restore_pin=True,
        )
        store._max_overlay_entries = 3
        store._max_redact_scopes = 3
        for i in range(6):
            store._get_or_init_overlay('tscope', f'turn-{i}')
            store._record_redact_tokens(f'scope-{i}', {f'tok-{i}'})
        self.assertEqual(len(store._overlays), 3)
        self.assertEqual([k[1] for k in store._overlays.keys()], ['turn-3', 'turn-4', 'turn-5'])
        self.assertEqual(len(store._redact_tokens_by_scope), 3)
        self.assertEqual(list(store._redact_tokens_by_scope.keys()), ['scope-3', 'scope-4', 'scope-5'])


if __name__ == '__main__':
    unittest.main()
