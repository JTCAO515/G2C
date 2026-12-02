"""#2196: CJ_WORKER_CONCURRENCY_LARGE / CJ_BETA_DB_POOL_XLARGE / CJ_BETA_DB_POOL_SIZE_WORKER (all default off)."""
import os
import unittest
from unittest import mock

from cj_api.composition import CompositionUnavailable
from cj_api.supabase_test_database import parse_pool_size, pool_limit
from cj_api.worker_concurrency import configured_concurrency, effective_concurrency, max_concurrency

KEYS = ('CJ_WORKER_CONCURRENCY_LARGE', 'CJ_WORKER_SCOPE_CONCURRENCY', 'CJ_BETA_DB_POOL_LARGE', 'CJ_BETA_DB_POOL_XLARGE')


class Bounds(unittest.TestCase):
    def setUp(self):
        for key in KEYS:
            os.environ.pop(key, None)

    def test_defaults_are_the_original_bounds(self):
        self.assertEqual((max_concurrency(), pool_limit()), (4, 8))
        for value in ('5', '10', '20'):
            with self.subTest(value=value), mock.patch.dict(os.environ, {'CJ_WORKER_SCOPE_CONCURRENCY': value}), \
                    self.assertRaises(ValueError):
                configured_concurrency()
        with mock.patch.dict(os.environ, {'CJ_BETA_DB_POOL_LARGE': '1'}):
            self.assertEqual(pool_limit(), 32)
            with self.assertRaises(CompositionUnavailable):
                parse_pool_size('33')

    def test_large_concurrency_up_to_20(self):
        with mock.patch.dict(os.environ, {'CJ_WORKER_CONCURRENCY_LARGE': '1'}):
            for value, expected in (('1', 1), ('4', 4), ('12', 12), ('20', 20)):
                with mock.patch.dict(os.environ, {'CJ_WORKER_SCOPE_CONCURRENCY': value}):
                    self.assertEqual(configured_concurrency(), expected)
            for value in ('0', '21', '05', '100', 'x'):
                with self.subTest(value=value), mock.patch.dict(os.environ, {'CJ_WORKER_SCOPE_CONCURRENCY': value}), \
                        self.assertRaises(ValueError):
                    configured_concurrency()
        with mock.patch.dict(os.environ, {'CJ_WORKER_CONCURRENCY_LARGE': '2'}), self.assertRaises(ValueError):
            max_concurrency()

    def test_xlarge_pool_allows_140_and_the_guard_still_divides_by_seven(self):
        with mock.patch.dict(os.environ, {'CJ_BETA_DB_POOL_XLARGE': '1'}):
            self.assertEqual([parse_pool_size(v) for v in ('8', '70', '140')], [8, 70, 140])
            for value in ('141', '0', '0140'):
                with self.subTest(value=value), self.assertRaises(CompositionUnavailable):
                    parse_pool_size(value)
        self.assertEqual([effective_concurrency(20, p) for p in (28, 70, 140)], [4, 10, 20])
        with mock.patch.dict(os.environ, {'CJ_BETA_DB_POOL_XLARGE': '2'}), self.assertRaises(CompositionUnavailable):
            pool_limit()


class WorkerPool(unittest.TestCase):
    def runtime(self, worker):
        from deploy.hk.configuration import Runtime
        runtime = Runtime.__new__(Runtime)
        runtime.worker = worker
        runtime._database = None
        runtime.context = runtime.typed_memory = runtime.memory_runtime = None
        runtime.assembly_subjects = runtime.demo_subjects = frozenset()
        return runtime

    def built_pool(self, worker, env):
        captured = {}

        class Database:
            def __init__(self, *args, **kwargs):
                captured.update(kwargs)
        with mock.patch('deploy.hk.configuration.SupabaseTestDatabase', Database), \
                mock.patch('deploy.hk.configuration.authorization'), \
                mock.patch.dict(os.environ, dict(env, CJ_SUPABASE_RUNTIME_URI='x', CJ_SUPABASE_CA_FILE='x'), clear=True):
            self.runtime(worker).database()
        return captured['pool_size']

    def test_worker_pool_only_for_the_worker_and_only_when_set(self):
        shared = {'CJ_BETA_DB_POOL_XLARGE': '1', 'CJ_BETA_DB_POOL_SIZE': '16'}
        self.assertEqual(self.built_pool(False, shared), 16)
        self.assertEqual(self.built_pool(True, shared), 16)
        both = dict(shared, CJ_BETA_DB_POOL_SIZE_WORKER='70')
        self.assertEqual(self.built_pool(False, both), 16)
        self.assertEqual(self.built_pool(True, both), 70)

    def test_worker_pool_obeys_the_same_bound(self):
        with self.assertRaises(ValueError):
            self.built_pool(True, {'CJ_BETA_DB_POOL_SIZE_WORKER': '28'})   # bound 8 without the large switch


if __name__ == '__main__':
    unittest.main()
