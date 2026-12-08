"""#1607: PgRoadbookCache without a database server (the policies themselves: backend/cj_api/tests/roadbook_cache_pg.py)."""
from contextlib import contextmanager
import importlib.util
from pathlib import Path

import psycopg
import pytest

from cj_api import lio_roadbook_cache
from cj_api.lio_roadbook import PROMPT_VERSION, MemoryRoadbookCache, cache_key
from cj_api.composition import CompositionUnavailable
from cj_api.lio_roadbook_cache import READ, WRITE, PgRoadbookCache
from cj_api.plugin_tools import PluginError

_spec = importlib.util.spec_from_file_location('roadbook_fixtures', Path(__file__).with_name('test_lio_roadbook.py'))
fixtures = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fixtures)
ledger = fixtures.ledger
SCOPE = 'local:fixture:alice'
# What Hong Kong's runtime connection raises outside psycopg: pool checkout or authorization, the release gate,
# its control files.
RAISED = dict(pool=CompositionUnavailable('beta runtime pool checkout unavailable'),
              release=ValueError('beta_database_not_released'), control=OSError('release.json'))


class Database:
    """Records each connection's scope and statements; `rows` answers READ by key."""

    def __init__(self, rows=None, fail=None):
        self.rows, self.fail, self.log = dict(rows or {}), fail, []

    @contextmanager
    def connect(self, scope):
        if self.fail == 'connect':
            raise psycopg.OperationalError('down')
        if self.fail in RAISED:
            raise RAISED[self.fail]
        self.log.append(('connect', scope))
        yield self

    def execute(self, statement, params):
        self.log.append((statement, params))
        if self.fail == 'execute':
            raise psycopg.errors.InsufficientPrivilege('refused')
        if statement == WRITE:
            key, version, value = params
            self.rows.setdefault(key, value.obj)
        return self

    def fetchone(self):
        statement, (key, version) = self.log[-1]
        assert statement == READ and version == PROMPT_VERSION
        return None if key not in self.rows else (self.rows[key],)


def test_get_and_put_use_the_callers_own_connection_and_the_prompt_version():
    database = Database()
    cache = PgRoadbookCache(database)
    assert cache.get('v2:poi:B000A8UIN8', scope=SCOPE) is None
    cache.put('v2:poi:B000A8UIN8', {'poi_id': 'B000A8UIN8'}, scope=SCOPE)
    assert cache.get('v2:poi:B000A8UIN8', scope=SCOPE) == {'poi_id': 'B000A8UIN8'}
    assert [entry for entry in database.log if entry[0] == 'connect'] == [('connect', SCOPE)] * 3
    write, = [params for statement, params in database.log if statement == WRITE]
    assert write[:2] == ('v2:poi:B000A8UIN8', PROMPT_VERSION)
    assert 'ON CONFLICT (place_key,prompt_version) DO NOTHING' in WRITE   # first write wins, no UPDATE needed


@pytest.mark.parametrize('fail', ['connect', 'execute', 'pool', 'release', 'control'])
def test_an_unreadable_cache_is_unavailable_before_any_supplier_call(fail):
    with pytest.raises(PluginError) as raised:
        PgRoadbookCache(Database(fail=fail)).get('v2:poi:B000A8UIN8', scope=SCOPE)
    assert (raised.value.status, raised.value.code) == (503, 'unavailable')


def test_a_row_that_is_not_an_object_is_unavailable_not_shown():
    with pytest.raises(PluginError):
        PgRoadbookCache(Database(rows={'v2:poi:X1': ['not', 'an', 'object']})).get('v2:poi:X1', scope=SCOPE)


@pytest.mark.parametrize('fail', ['connect', 'execute', 'pool', 'release', 'control'])
def test_a_failed_write_keeps_the_paid_content_and_alerts(capsys, fail):
    PgRoadbookCache(Database(fail=fail)).put('v2:poi:B000A8UIN8', {'poi_id': 'B000A8UIN8'}, scope=SCOPE)
    assert capsys.readouterr().err == 'ALERT roadbook_cache_write_failed\n'


def test_the_service_hands_the_callers_scope_to_the_cache(ledger):
    seen = []

    class Recording(MemoryRoadbookCache):
        def get(self, key, *, scope=None):
            seen.append(('get', key, scope))
            return super().get(key, scope=scope)

        def put(self, key, value, *, scope=None):
            seen.append(('put', key, scope))
            return super().put(key, value, scope=scope)

    body = fixtures.payload()
    fixtures.enrich(fixtures.service(ledger, cache=Recording()), body)
    key = cache_key(fixtures.RoadbookRequest.model_validate(body).places[0])
    assert seen == [('get', key, 'scope-a'), ('put', key, 'scope-a')]   # enrich()'s caller scope


def test_cleanup_sets_its_purpose_before_deleting():
    statements = []

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        @contextmanager
        def transaction(self):
            yield

        def execute(self, statement):
            statements.append(statement)
            return type('Result', (), {'rowcount': 3})()

    assert lio_roadbook_cache.purge_expired(Connection) == 3
    assert lio_roadbook_cache.clear(Connection) == 3
    assert "'cj.cleanup_purpose','roadbook_cache_retention'" in statements[0] and "interval '90 days'" in statements[1]
    assert "'cj.cleanup_purpose','roadbook_cache_clear'" in statements[2] and statements[3].startswith('DELETE FROM')
