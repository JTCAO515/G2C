"""R-1a (#2665): deploy.hk.memory_r1a_readback_tool on a fresh restricted PG.

scripts/pg_suites.py memory_r1a_readback. The cluster owner plays the HK operator (both are the initdb superuser); it
writes synthetic items, then readback() reads them in its READ ONLY block. Checks the SQL the unit tests can only fake:
the server-side cursor beside PG_KIND in one transaction, unnest of the two arrays in input order, pg_input_is_valid on
jsonb (a \\u0000 escape is a cast failure, as 0071's backfill would be), the withdrawn/manifest split, and that a role
FORCE RLS hides rows from is refused. Synthetic data only; nothing is written by the tool.
"""
import json
import os
from pathlib import Path
import sys

import psycopg

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]
from cj_api.local_app import ISSUER, scope_for  # noqa: E402
from cj_memory.typed import STORED_VERSION, packed  # noqa: E402
from deploy.hk import memory_r1a_readback_tool as tool  # noqa: E402

ACCOUNT = 'm4-synthetic-l-0001'


def body(item, text, *, typed, kind='preference', subject='self'):
    value = dict(operation_id='op-' + item, item_id=item, subject=subject, slot='travel.' + item, kind=kind, text=text,
                 extent='long_term', context_id=None, source_id='src-' + item, source_version=1,
                 occurred_at='fixture; date unknown')
    if typed:
        value.update(version=STORED_VERSION, context_kind='legacy', context_version=None)
    return packed(value)


def nul_escape(item):
    # Valid UTF-8 JSON text whose string holds \u0000: Python accepts it, jsonb does not.
    return json.dumps(dict(operation_id='op-' + item, item_id=item, subject='self', slot='travel.' + item,
                           kind='preference', text='a\x00b', extent='long_term', context_id=None,
                           source_id='src-' + item, source_version=1, occurred_at='fixture'),
                      separators=(',', ':')).encode()


ITEMS = [  # (item, status, subject, raw)
    ('a', 'active', 'self', body('a', 'quiet room please', typed=False)),
    ('b', 'active', 'self', body('b', '靠窗的座位', typed=True, kind='fact')),
    ('c', 'disabled', 'self', body('c', 'I have diabetes', typed=True)),
    ('d', 'withdrawn', 'self', body('d', 'no pork please', typed=False)),
    ('e', 'active', 'party', body('e', 'late breakfast', typed=True, subject='party')),
    ('f', 'active', 'self', b'not json at all'),
    ('g', 'active', 'self', nul_escape('g')),
    ('h', 'active', 'self', b'\xff\xfe'),
]


def snapshot(conn):
    return conn.execute("SELECT count(*), md5(coalesce(string_agg(scope||item_id||status||md5(original_input), ',' "
                        "ORDER BY scope, item_id), '')) FROM cj_memory_item").fetchone()


def main(config):
    scope = scope_for(ISSUER, ACCOUNT)
    with psycopg.connect(**config, autocommit=True) as conn:
        assert conn.execute('SELECT rolsuper FROM pg_roles WHERE rolname=current_user').fetchone() == (True,)
        with conn.transaction():
            conn.execute('INSERT INTO cj_memory_scope(scope) VALUES (%s)', (scope,))
            for item, status, subject, raw in ITEMS:
                conn.execute('INSERT INTO cj_memory_source VALUES (%s,%s,1,%s,true,true,true,true,now()+%s::interval)',
                             (scope, 'src-' + item, raw, '1 hour'))
                conn.execute('INSERT INTO cj_memory_item(scope,item_id,version,status,subject,slot,extent,context_id,'
                             "source_id,source_version,original_input) VALUES (%s,%s,1,%s,%s,%s,'long_term','',%s,1,%s)",
                             (scope, item, status, subject, 'travel.' + item, 'src-' + item, raw))
        before = snapshot(conn)
        value = tool.readback(conn)
        assert snapshot(conn) == before
        print(json.dumps(value, sort_keys=True))
        assert value['items']['rows'] == 8 and value['items']['scopes'] == 1, value['items']
        assert value['items']['groups'] == {
            # g (\u0000) parses in Python as a preference; only PostgreSQL's jsonb refuses it.
            'active long_term legacy self <unparsed>': 2, 'active long_term legacy self preference': 2,
            'active long_term legacy self fact': 1, 'active long_term legacy party preference': 1,
            'disabled long_term legacy self preference': 1, 'withdrawn long_term legacy self preference': 1}, value
        assert value['withdrawn'] == dict(with_manifest=0, without_manifest=1), value['withdrawn']
        # f (not JSON), g (\u0000) and h (not UTF-8) fail the 0071 cast; Python rejects only f and h; no row is a kind
        # mismatch.
        assert value['parse'] == dict(cast_failed=3, kind_mismatch=0, python_rejected=2, oversize=0,
                                      schema={'1': 3, '2': 3}), value['parse']
        # c (health) and d (religion) match sensitive(), whatever their status.
        assert value['sensitive'] == dict(items=2, history_jobs=0), value['sensitive']
        assert value['jobs'] == dict(jobs=0, unreadable=0, oversize=0, by_version={}), value['jobs']
        assert value['stop'] == [tool.STOP_PARSE], value['stop']
        text = json.dumps(value, ensure_ascii=False)
        assert not any(word in text for word in ('diabetes', 'pork', 'quiet', '靠窗', 'breakfast')), text
    print('PASS R-1a readback on PG: groups, withdrawn split, 0071 cast failures (not JSON, \\u0000, not UTF-8), '
          'sensitive count, stop; nothing written and no stored text in the output')

    with psycopg.connect(**dict(config, user='cj_m1_runtime'), autocommit=True) as runtime:
        try:
            tool.readback(runtime)
        except RuntimeError as error:
            assert str(error) == 'local PostgreSQL operator required', error
        else:
            raise AssertionError('read back with a role that RLS hides rows from')
    print('PASS a role without superuser is refused instead of reporting zero')


if __name__ == '__main__':
    main(json.loads(Path(os.environ['CJ_E2E_CONNINFO']).read_bytes()))
