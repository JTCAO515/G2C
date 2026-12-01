"""#2196 #4: token bucket, circuit breaker and TTL cache in front of outbound provider calls (all default off)."""
import os
import unittest
from unittest import mock

from cj_api import external_guard as g


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class Bucket(unittest.TestCase):
    def test_burst_then_rate(self):
        clock = Clock()
        bucket = g.TokenBucket(2, 3, clock=clock)
        self.assertEqual([bucket.take() for _ in range(4)], [True, True, True, False])
        clock.now += 0.5
        self.assertTrue(bucket.take())
        self.assertFalse(bucket.take())

    def test_bounded_wait(self):
        clock = Clock()
        bucket = g.TokenBucket(1, 1, clock=clock)
        self.assertTrue(bucket.take())
        slept = []

        def sleep(seconds):
            slept.append(seconds)
            clock.now += seconds
        self.assertFalse(bucket.take(0.5, sleep=sleep))   # would need 1 s
        self.assertEqual(slept, [])
        self.assertTrue(bucket.take(2, sleep=sleep))
        self.assertEqual(len(slept), 1)


class Breaker(unittest.TestCase):
    def test_opens_after_consecutive_failures_and_probes_once(self):
        clock = Clock()
        breaker = g.CircuitBreaker(2, 30, clock=clock)
        breaker.record(False)
        self.assertTrue(breaker.allow())
        breaker.record(False)
        self.assertEqual(breaker.state, 'open')
        self.assertFalse(breaker.allow())
        clock.now += 30
        self.assertTrue(breaker.allow())          # the single half-open probe
        self.assertFalse(breaker.allow())         # everyone else waits for it
        breaker.record(True)
        self.assertEqual(breaker.state, 'closed')

    def test_a_failed_probe_reopens_and_a_released_probe_does_not_wedge(self):
        clock = Clock()
        breaker = g.CircuitBreaker(1, 10, clock=clock)
        breaker.record(False)
        clock.now += 10
        self.assertTrue(breaker.allow())
        breaker.record(False)
        self.assertEqual(breaker.state, 'open')
        clock.now += 10
        self.assertTrue(breaker.allow())
        breaker.release_probe()
        self.assertTrue(breaker.allow())

    def test_an_unreported_probe_expires_instead_of_wedging_half_open(self):
        clock = Clock()
        breaker = g.CircuitBreaker(1, 10, clock=clock)
        breaker.record(False)
        clock.now += 10
        self.assertTrue(breaker.allow())      # probe handed out, its caller never records (failed before the request)
        self.assertFalse(breaker.allow())
        clock.now += 9
        self.assertFalse(breaker.allow())
        clock.now += 1
        self.assertTrue(breaker.allow())      # a new probe after another open period

    def test_success_resets_the_count(self):
        breaker = g.CircuitBreaker(2, 10, clock=Clock())
        breaker.record(False); breaker.record(True); breaker.record(False)
        self.assertEqual(breaker.state, 'closed')


class Acquire(unittest.TestCase):
    def setUp(self):
        g.reset_for_tests()
        for key in [k for k in os.environ if k.startswith(('CJ_EXTERNAL_', 'CJ_GUARD_'))]:
            os.environ.pop(key)

    def tearDown(self):
        g.reset_for_tests()

    def test_default_off_never_refuses_and_records_nothing(self):
        for _ in range(1000):
            g.acquire('amap')
        g.record('amap', False)
        self.assertEqual(g._GUARDS, {})

    def test_on_rate_limits_with_the_configured_burst(self):
        with mock.patch.dict(os.environ, {'CJ_EXTERNAL_GUARD': '1', 'CJ_GUARD_AMAP_RATE': '0.1', 'CJ_GUARD_AMAP_BURST': '2'}):
            g.acquire('amap'); g.acquire('amap')
            with self.assertRaises(g.GuardRefused) as refused:
                g.acquire('amap')
            self.assertEqual(refused.exception.reason, 'rate_limited')

    def test_on_breaker_refuses_after_failures(self):
        with mock.patch.dict(os.environ, {'CJ_EXTERNAL_GUARD': '1', 'CJ_GUARD_AMAP_FAILURES': '2'}):
            g.acquire('amap'); g.record('amap', False)
            g.acquire('amap'); g.record('amap', False)
            with self.assertRaises(g.GuardRefused) as refused:
                g.acquire('amap')
            self.assertEqual(refused.exception.reason, 'breaker_open')

    def test_switches_and_numbers_are_validated(self):
        for name, value in (('CJ_EXTERNAL_GUARD', '2'), ('CJ_EXTERNAL_CACHE', 'yes')):
            with self.subTest(name=name), mock.patch.dict(os.environ, {name: value}), self.assertRaises(ValueError):
                g.guard_enabled() if name == 'CJ_EXTERNAL_GUARD' else g.cache_enabled()
        with mock.patch.dict(os.environ, {'CJ_EXTERNAL_GUARD': '1', 'CJ_GUARD_AMAP_RATE': '0'}), self.assertRaises(ValueError):
            g.acquire('amap')


class Cache(unittest.TestCase):
    def test_ttl_and_bound(self):
        clock = Clock()
        cache = g.TTLCache(10, 2, clock=clock)
        cache.put('a', b'1'); cache.put('b', b'2'); cache.put('c', b'3')   # evicts the oldest
        self.assertEqual((cache.get('a'), cache.get('b'), cache.get('c')), (None, b'2', b'3'))
        clock.now += 10
        self.assertIsNone(cache.get('b'))

    def test_only_bytes(self):
        with self.assertRaises(TypeError):
            g.TTLCache(1, 1).put('a', 'text')


if __name__ == '__main__':
    unittest.main()
