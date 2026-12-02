"""CJ_LIO_READ_LEASE (#5a A): Lio read-only GETs may join the existing retirement read lease; checks stay fresh."""
import os
import unittest
from unittest import mock

from cj_api import local_account_admission_v2 as admission
from cj_api.lio_dialogue_routes import _leased_read


class Connection:
    closed = False

    def close(self):
        self.closed = True


class Database:
    def __init__(self):
        self.connections = []

    def connect(self, owner):
        connection = Connection()
        self.connections.append((owner, connection))
        return connection


class LeasedRead(unittest.TestCase):
    def test_without_the_hosts_permission_it_is_a_plain_call(self):
        seen = []
        self.assertEqual(_leased_read(lambda a, b: seen.append(admission._retirement_lease.get()) or a + b, 1, 2), 3)
        self.assertEqual(seen, [None])

    def test_with_permission_one_lease_lives_for_the_read_and_is_closed_after(self):
        database = Database()
        seen = []

        def read():
            lease = admission._retirement_lease.get()
            seen.append(lease)
            lease.connection = database.connect('owner')   # what lease.read does on its first check
            return 'page'
        with admission.permit_retirement_read_lease(database, lambda: None):
            self.assertEqual(_leased_read(read), 'page')
        lease, = seen
        self.assertIs(lease.database, database)
        self.assertEqual(lease.purpose, 'lio_read')
        self.assertTrue(database.connections[0][1].closed)
        self.assertIsNone(admission._retirement_lease.get())

    def test_the_lio_purpose_never_borrows_a_preflight_or_sse_connection(self):
        database = Database()
        with admission.permit_retirement_read_lease(database, lambda: None):
            _leased_read(lambda: self.assertIsNone(
                admission.request_scope_connection(database, 'owner', purpose='sse_snapshot')))


class HostSwitch(unittest.TestCase):
    def test_default_off_adds_no_route(self):
        from deploy.hk.configuration import lio_read_lease_paths
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('CJ_LIO_READ_LEASE', None)
            self.assertEqual(lio_read_lease_paths(), frozenset())
        with mock.patch.dict(os.environ, {'CJ_LIO_READ_LEASE': '0'}):
            self.assertEqual(lio_read_lease_paths(), frozenset())

    def test_on_adds_only_the_read_only_lio_gets(self):
        from deploy.hk.configuration import lio_read_lease_paths
        with mock.patch.dict(os.environ, {'CJ_LIO_READ_LEASE': '1'}):
            self.assertEqual(lio_read_lease_paths(), {'/v1/lio/timeline', '/v2/lio/timeline', '/v3/lio/timeline',
                                                      '/v2/lio/messages', '/v3/lio/messages'})

    def test_anything_else_refuses_to_start(self):
        from deploy.hk.configuration import lio_read_lease_paths
        for value in ('2', 'yes', ''):
            with self.subTest(value=value), mock.patch.dict(os.environ, {'CJ_LIO_READ_LEASE': value}), \
                    self.assertRaises(ValueError):
                lio_read_lease_paths()


if __name__ == '__main__':
    unittest.main()
