"""CJ_BETA_DB_POOL_LARGE: the runtime pool may exceed 8 only when explicitly enabled (default off = the old 1-8 bound)."""
import os
import unittest
from unittest import mock

from cj_api.composition import CompositionUnavailable
from cj_api.supabase_test_database import LARGE_POOL_MAX, POOL_MAX, parse_pool_size, pool_limit
from cj_api.worker_concurrency import effective_concurrency


def env(**values):
    return mock.patch.dict(os.environ, values)


class PoolBound(unittest.TestCase):
    def setUp(self):
        os.environ.pop('CJ_BETA_DB_POOL_LARGE', None)

    def test_default_is_the_original_bound(self):
        self.assertEqual((pool_limit(), POOL_MAX, LARGE_POOL_MAX), (8, 8, 32))
        self.assertIsNone(parse_pool_size(None))
        self.assertEqual([parse_pool_size(str(n)) for n in range(1, 9)], list(range(1, 9)))
        for bad in ('0', '9', '32', '08', '-1', '4.0', '', 'x', '100'):
            with self.subTest(bad=bad), self.assertRaises(CompositionUnavailable):
                parse_pool_size(bad)

    def test_large_pool_up_to_32_when_enabled(self):
        with env(CJ_BETA_DB_POOL_LARGE='1'):
            self.assertEqual(pool_limit(), 32)
            self.assertEqual([parse_pool_size(n) for n in ('8', '9', '28', '32')], [8, 9, 28, 32])
            for bad in ('0', '33', '99', '100', '032'):
                with self.subTest(bad=bad), self.assertRaises(CompositionUnavailable):
                    parse_pool_size(bad)

    def test_only_zero_or_one_is_accepted(self):
        for value in ('2', 'true', ''):
            with self.subTest(value=value), env(CJ_BETA_DB_POOL_LARGE=value), self.assertRaises(CompositionUnavailable):
                pool_limit()

    def test_a_large_pool_is_what_lets_worker_concurrency_exceed_one(self):
        # With the old bound the effective concurrency can never leave 1; 28 sessions run four accounts' runs.
        self.assertEqual([effective_concurrency(4, size) for size in range(1, 9)], [1] * 8)
        self.assertEqual(effective_concurrency(4, 28), 4)
        self.assertEqual(effective_concurrency(4, 14), 2)


if __name__ == '__main__':
    unittest.main()
