"""Phase 1 optimization tests for authorization_budget.py and sublimits.py (NEW-001)."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import sqlite3

import pytest

from cj_strict_json import compact
from cj_usage import authorization_budget as ab
from cj_usage import sublimits
from cj_usage.metered_exit import BudgetUnknown


def _model_receipt(tag, *, prompt=1000, completion=300, model='qwen3.8-flash',
                   region='cn-beijing', endpoint='https://dashscope.aliyuncs.com/compatible-mode/v1',
                   extra=None):
    value = dict(
        endpoint=endpoint,
        model_id=model,
        receipt_sha256=sha256(tag.encode()).hexdigest(),
        region=region,
        usage=dict(prompt_tokens=prompt, completion_tokens=completion, total_tokens=prompt + completion),
    )
    if extra:
        value.update(extra)
    return value


def _hk_env(tmp_path, monkeypatch, *, with_sublimits=True, drop_index=False, n_seed=40):
    now = lambda: datetime(2026, 12, 26, tzinfo=timezone.utc)
    monkeypatch.delenv('CJ_M4_BUDGET_PRODUCER', raising=False)
    mac = ab.AuthorizationBudget(tmp_path / 'journal', clock=now)
    owner_a = sublimits.scope_hash('owner-A')
    owner_c = sublimits.scope_hash('owner-C')
    rows = []
    sub_rows = []
    for i in range(n_seed):
        aid = f'g2c1-{owner_a}-{i:032x}'
        if i % 4 == 0:
            rec = ab.canonical(_model_receipt(f'seed-{i}', extra={'note': f'北京行程-{i}\\"quote\\"'})).decode()
            rows.append((aid, 'model', sha256(f'in-{i}'.encode()).hexdigest(), 'RECEIVED', rec))
        elif i % 4 == 1:
            rec = ab.canonical({
                'endpoint': 'https://restapi.amap.com/v5/place/text',
                'response_sha256': sha256(f'pl-{i}'.encode()).hexdigest(),
            }).decode()
            rows.append((aid, 'place', sha256(f'in-{i}'.encode()).hexdigest(), 'RECEIVED', rec))
        elif i % 4 == 2:
            rows.append((aid, 'model', sha256(f'in-{i}'.encode()).hexdigest(), 'INTENT', None))
        else:
            rec = ab.canonical({
                'endpoint': 'https://restapi.amap.com/v3/weather/weatherInfo',
                'response_sha256': sha256(f'wt-{i}'.encode()).hexdigest(),
            }).decode()
            rows.append((aid, 'weather', sha256(f'in-{i}'.encode()).hexdigest(), 'RECEIVED', rec))
        sub_rows.append((aid, 'A'))

    with mac.connect() as db:
        db.executemany('INSERT INTO attempt VALUES(?,?,?,?,?)', rows)
        db.execute('UPDATE producer SET identity=?', (ab.HK_PRODUCER,))
        if drop_index:
            db.execute('DROP INDEX IF EXISTS attempt_model_receipt_sha')
        count, digest = ab.journal_state(db)
        anchor_data = dict(state='ADOPTED', ledger_id=mac.ledger_id, attempt_count=count, attempts_sha256=digest)
        if with_sublimits:
            S = ab.CNY_SCALE
            def lim(cap):
                return dict(cap=cap, active_cap=cap, model_cap=None, tool_cap=None,
                            max_calls=None, model_calls=None, tool_calls=None)
            grants = dict(A=lim(None), B=lim(None), L=lim(50 * S), C=lim(100 * S), E=lim(50 * S), F=lim(15 * S))
            db.execute('CREATE TABLE sublimit(line TEXT PRIMARY KEY,policy TEXT NOT NULL)')
            db.execute('CREATE TABLE scope_sublimit(scope_hash TEXT PRIMARY KEY,line TEXT NOT NULL REFERENCES sublimit(line))')
            db.execute('CREATE TABLE attempt_sublimit(attempt_id TEXT PRIMARY KEY REFERENCES attempt(id),line TEXT NOT NULL REFERENCES sublimit(line))')
            db.executemany('INSERT INTO sublimit VALUES(?,?)', sorted((k, sublimits.policy(v)) for k, v in grants.items()))
            db.executemany('INSERT INTO scope_sublimit VALUES(?,?)', [(owner_a, 'A'), (owner_c, 'C')])
            db.executemany('INSERT INTO attempt_sublimit VALUES(?,?)', sub_rows)
            anchor_data['state'] = sublimits.ADOPTED
            anchor_data['sublimits_sha256'] = sublimits.snapshot(db)

    control = tmp_path / 'control'
    control.mkdir()
    anchor = control / 'adoption.json'
    anchor.write_text(json.dumps(anchor_data))
    monkeypatch.setattr(ab, 'HK_JOURNAL_ROOT', mac.root)
    monkeypatch.setattr(ab, 'HK_ANCHOR', anchor)
    monkeypatch.setenv('CJ_M4_BUDGET_PRODUCER', ab.HK_PRODUCER)
    return mac.root, anchor, now


def test_journal_state_and_sublimits_snapshot_match_direct_canonical_byte_for_byte(tmp_path, monkeypatch):
    root, _, now = _hk_env(tmp_path, monkeypatch, with_sublimits=True, n_seed=24)
    budget = ab.AuthorizationBudget(root, clock=now, authorization_guard=lambda: None, demo=True)

    # Clear caches to verify both cold and warm paths produce byte-identical digests.
    ab._encode_attempt_row.cache_clear()
    sublimits._encode_pair_row.cache_clear()

    with budget.connect() as db:
        raw_rows = db.execute('SELECT id,kind,input_sha,state,receipt FROM attempt ORDER BY id').fetchall()
        expected_journal = (len(raw_rows), sha256(compact(raw_rows, sort_keys=True)).hexdigest())
        assert ab.journal_state(db) == expected_journal  # cold
        assert ab.journal_state(db) == expected_journal  # warm

        sub_tables = [db.execute('SELECT * FROM ' + t + ' ORDER BY 1').fetchall() for t in sublimits.TABLES]
        expected_sub = sha256(compact(sub_tables, sort_keys=True)).hexdigest()
        assert sublimits.snapshot(db) == expected_sub  # cold
        assert sublimits.snapshot(db) == expected_sub  # warm

    # Empty attempt table edge case
    mem = sqlite3.connect(':memory:')
    mem.execute('CREATE TABLE attempt(id TEXT PRIMARY KEY,kind TEXT NOT NULL,input_sha TEXT NOT NULL,state TEXT NOT NULL,receipt TEXT)')
    assert ab.journal_state(mem) == (0, sha256(compact([], sort_keys=True)).hexdigest())


def test_legacy_pre_index_hk_db_gets_index_idempotently_with_zero_hash_or_anchor_change(tmp_path, monkeypatch):
    root, anchor, now = _hk_env(tmp_path, monkeypatch, with_sublimits=True, drop_index=True, n_seed=20)
    anchor_bytes_before = anchor.read_bytes()
    with sqlite3.connect(root / 'm4-outflows.sqlite') as raw_db:
        assert not ab._has_receipt_index(raw_db)
        before_journal = ab.journal_state(raw_db)
        before_sub = sublimits.snapshot(raw_db)

    budget = ab.AuthorizationBudget(root, clock=now, authorization_guard=lambda: None, demo=True)
    assert anchor.read_bytes() == anchor_bytes_before

    with budget.connect() as db:
        assert ab._has_receipt_index(db)
        assert ab.journal_state(db) == before_journal
        assert sublimits.snapshot(db) == before_sub
        plan = db.execute(
            "EXPLAIN QUERY PLAN SELECT 1 FROM attempt "
            "WHERE id<>? AND kind='model' AND receipt IS NOT NULL AND json_extract(receipt,'$.receipt_sha256')=?",
            ('probe-id', sha256(b'seed-0').hexdigest()),
        ).fetchall()
        details = ' '.join(row[3] for row in plan)
        assert 'USING INDEX attempt_model_receipt_sha' in details, plan
        assert 'SCAN attempt' not in details, plan

    # Re-opening is a pure read-only check (idempotent).
    budget2 = ab.AuthorizationBudget(root, clock=now, authorization_guard=lambda: None, demo=True)
    assert budget2.ledger_id == budget.ledger_id
    assert anchor.read_bytes() == anchor_bytes_before


def test_finish_duplicate_receipt_uses_index_and_still_rejects_reuse(tmp_path, monkeypatch):
    root, _, now = _hk_env(tmp_path, monkeypatch, with_sublimits=True, n_seed=12)
    budget = ab.AuthorizationBudget(root, clock=now, authorization_guard=lambda: None, demo=True)

    first = sublimits.operation_id('owner-A')
    second = sublimits.operation_id('owner-A')
    rec = _model_receipt('unique-receipt-1')
    budget.begin(first, 'model', b'payload-1')
    budget.finish(first, rec)

    budget.begin(second, 'model', b'payload-2')
    with pytest.raises(BudgetUnknown, match='receipt identity reused'):
        budget.finish(second, rec)
    # Distinct receipt succeeds cleanly.
    budget.finish(second, _model_receipt('unique-receipt-2'))


def test_begin_reuses_require_producer_rows_without_second_attempt_full_scan(tmp_path, monkeypatch):
    root, _, now = _hk_env(tmp_path, monkeypatch, with_sublimits=True, n_seed=30)
    budget = ab.AuthorizationBudget(root, clock=now, authorization_guard=lambda: None, demo=True)

    # Verify authorization_usage(db) and authorization_usage(rows=...) match identically (5-tuples and 3-tuples).
    with budget.connect() as db:
        rows_5 = db.execute('SELECT id,kind,input_sha,state,receipt FROM attempt ORDER BY id').fetchall()
        rows_3 = [(k, s, r) for _, k, _, s, r in rows_5]
        u_db = ab.authorization_usage(db)
        assert ab.authorization_usage(rows=rows_5) == u_db
        assert ab.authorization_usage(rows=rows_3) == u_db
        assert ab.authorization_usage(db, rows=rows_5) == u_db

    # Trace SQL statements during HK_PRODUCER begin() to prove zero redundant full table scans.
    executed_sql = []
    sync_modes = []
    orig_connect = budget.connect

    from contextlib import contextmanager
    @contextmanager
    def traced_connect():
        with orig_connect() as db:
            sync_modes.append(db.execute('PRAGMA synchronous').fetchone()[0])
            db.set_trace_callback(executed_sql.append)
            try:
                yield db
            finally:
                db.set_trace_callback(None)

    monkeypatch.setattr(budget, 'connect', traced_connect)
    aid = sublimits.operation_id('owner-A')
    budget.begin(aid, 'model', b'trace-input')

    # Expect exactly 2 reads of attempt (entry require_producer + exit WRITE_INTENT), ZERO 'SELECT kind,state,receipt FROM attempt'.
    assert sum('SELECT kind,state,receipt FROM attempt' in s for s in executed_sql) == 0
    assert sum('SELECT id,kind,input_sha,state,receipt FROM attempt ORDER BY id' in s for s in executed_sql) == 2
    # Uncapped line A should also NOT run sublimits.usage JOIN or extra snapshot() in begin().
    assert sum('JOIN attempt_sublimit' in s for s in executed_sql) == 0
    assert sum('SELECT * FROM attempt_sublimit ORDER BY 1' in s for s in executed_sql) == 2
    # PRAGMA synchronous=FULL (2) must still be enforced.
    assert sync_modes == [2]


def test_sealed_mac_journal_is_not_modified_by_index_creation(tmp_path, monkeypatch):
    monkeypatch.delenv('CJ_M4_BUDGET_PRODUCER', raising=False)
    now = lambda: datetime(2026, 11, 15, tzinfo=timezone.utc)
    mac = ab.AuthorizationBudget(tmp_path / 'mac', clock=now)
    mac.begin('mac-1', 'model', b'one')
    with mac.connect() as db:
        db.execute('DROP INDEX IF EXISTS attempt_model_receipt_sha')
    (tmp_path / 'mac' / 'transfer.json').write_text('{"state":"SEALED"}')
    before_bytes = (tmp_path / 'mac' / 'm4-outflows.sqlite').read_bytes()

    reopened = ab.AuthorizationBudget(tmp_path / 'mac', clock=now)
    assert reopened.ledger_id == mac.ledger_id
    assert (tmp_path / 'mac' / 'm4-outflows.sqlite').read_bytes() == before_bytes

    # Even without transfer.json, a non-MAC producer identity must not be mutated.
    (tmp_path / 'mac' / 'transfer.json').unlink()
    with sqlite3.connect(tmp_path / 'mac' / 'm4-outflows.sqlite') as raw_db:
        raw_db.execute("UPDATE producer SET identity='sealed-for-hk-beta-47.83.147.176' WHERE singleton=1")
    before_sealed_identity_bytes = (tmp_path / 'mac' / 'm4-outflows.sqlite').read_bytes()
    reopened2 = ab.AuthorizationBudget(tmp_path / 'mac', clock=now)
    assert reopened2.ledger_id == mac.ledger_id
    assert (tmp_path / 'mac' / 'm4-outflows.sqlite').read_bytes() == before_sealed_identity_bytes


def test_pricing_monkeypatch_bypasses_price_cache(monkeypatch):
    rec = ab.canonical({
        'endpoint': 'https://restapi.amap.com/v5/place/text',
        'response_sha256': sha256(b'amap-mp-1').hexdigest(),
    }).decode()
    assert ab._price_receipt('place', rec) == ab.AMAP_PRICE
    monkeypatch.setattr(ab, 'AMAP_PRICE', 42_000)
    assert ab._price_receipt('place', rec) == 42_000
