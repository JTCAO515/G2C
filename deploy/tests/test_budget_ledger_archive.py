"""Unit & drill tests for deploy/hk/budget_ledger_archive.py (NEW-001 Phase 1)."""
from datetime import date, datetime, timezone
import fcntl
from hashlib import sha256
import json
import sqlite3
import uuid

import pytest

from cj_usage import (
    authorization_budget as ab,
    hotel_budget,
    menu_budget,
    metro_nearby_budget,
    nearby_budget,
    reminder_budget,
    roadbook_budget,
    sublimits,
    transit_budget,
    translation_budget,
)
from cj_usage.metered_exit import BudgetUnknown
from deploy.hk import budget_ledger_archive as arch
from scripts import m4_budget_transfer as transfer


def _model_rec(tag, *, prompt=1000, completion=300):
    return ab.canonical({
        'endpoint': 'https://dashscope.aliyuncs.com/compatible-mode/v1',
        'model_id': 'qwen3.8-flash',
        'receipt_sha256': sha256(tag.encode()).hexdigest(),
        'region': 'cn-beijing',
        'usage': {'prompt_tokens': prompt, 'completion_tokens': completion, 'total_tokens': prompt + completion},
    }).decode()


def _amap_rec(tag, endpoint, *, service=None, operation=None, day=None):
    payload = {'endpoint': endpoint, 'response_sha256': sha256(tag.encode()).hexdigest()}
    if service is not None:
        payload['service'] = service
    if operation is not None:
        payload['operation'] = operation
    if day is not None:
        payload['day'] = day
    return ab.canonical(payload).decode()


def _build_realistic_hk_ledger(tmp_path, monkeypatch, *, n_old_lio=1200):
    """Build a realistic HK ADOPTED_SUBLIMITS_1 ledger containing every row class."""
    monkeypatch.delenv('CJ_M4_BUDGET_PRODUCER', raising=False)
    now = lambda: datetime(2026, 12, 26, tzinfo=timezone.utc)
    mac = ab.AuthorizationBudget(tmp_path / 'journal', clock=now)
    owner_a = sublimits.scope_hash('owner-A')
    owner_c = sublimits.scope_hash('owner-C')
    owner_e = sublimits.scope_hash('owner-E')

    rows = []
    sub_rows = []
    pinned_expected = set()

    # 1. Old settled separate tool service rows (day=2026-12-01 < cutoff 2026-12-19) -> oldest, eligible
    for i in range(10):
        req = uuid.UUID(int=100 + i).hex
        hid = f'{hotel_budget.SERVICE}:{owner_a}:{req}:hotels_around:2026-12-01'
        rows.append((hid, 'place', sha256(hid.encode()).hexdigest(), 'RECEIVED',
                     _amap_rec(hid, hotel_budget.ORIGIN + hotel_budget.OPERATIONS['hotels_around'],
                               service=hotel_budget.SERVICE, operation='hotels_around', day='2026-12-01')))
        nid_s = f'{nearby_budget.SERVICE}:{owner_a}:{req}:search:2026-12-01'
        rows.append((nid_s, 'place', sha256(nid_s.encode()).hexdigest(), 'RECEIVED',
                     _amap_rec(nid_s, nearby_budget.ORIGIN + nearby_budget.OPERATIONS['search'],
                               service=nearby_budget.SERVICE, operation='search', day='2026-12-01')))
        if i < 4:
            nid_r = f'{nearby_budget.SERVICE}:{owner_a}:{req}:reverse:2026-12-01'
            rows.append((nid_r, 'place', sha256(nid_r.encode()).hexdigest(), 'RECEIVED',
                         _amap_rec(nid_r, nearby_budget.ORIGIN + nearby_budget.OPERATIONS['reverse'],
                                   service=nearby_budget.SERVICE, operation='reverse', day='2026-12-01')))
        mid = f'{metro_nearby_budget.SERVICE}:{owner_a}:{req}:search:2026-12-01'
        rows.append((mid, 'place', sha256(mid.encode()).hexdigest(), 'RECEIVED',
                     _amap_rec(mid, metro_nearby_budget.ORIGIN + metro_nearby_budget.OPERATIONS['search'],
                               service=metro_nearby_budget.SERVICE, operation='search', day='2026-12-01')))
        tid = f'{transit_budget.SERVICE}:{owner_a}:{req}:transit:2026-12-01'
        rows.append((tid, 'route', sha256(tid.encode()).hexdigest(), 'RECEIVED',
                     _amap_rec(tid, transit_budget.ORIGIN + transit_budget.OPERATIONS['transit'],
                               service=transit_budget.SERVICE, operation='transit', day='2026-12-01')))
        rb_pid = f'{roadbook_budget.AMAP_SERVICE}:{owner_a}:{req}:00:around:2026-12-01'
        rows.append((rb_pid, 'place', sha256(rb_pid.encode()).hexdigest(), 'RECEIVED',
                     _amap_rec(rb_pid, roadbook_budget.AMAP_ORIGIN + roadbook_budget.AMAP_OPERATIONS['around'],
                               service=roadbook_budget.AMAP_SERVICE, operation='around', day='2026-12-01')))

    # 2. Old complete 2-stage translation.1 request (day=2026-12-01) -> oldest, eligible
    tr_op_old = translation_budget.TranslationOperation(owner_a, uuid.UUID(int=500), date(2026, 12, 1), 'image', 1)
    for st, mdl in ((0, translation_budget.IMAGE_MODEL), (1, translation_budget.TEXT_MODEL)):
        meta = tr_op_old.metadata(st, mdl)
        rec = dict(meta, receipt_sha256=sha256(f'tr-old-{st}'.encode()).hexdigest(),
                   usage={'input_tokens': 500, 'output_tokens': 120})
        rows.append((tr_op_old.identifier(st), 'model', sha256(ab.canonical(meta)).hexdigest(), 'RECEIVED',
                     ab.canonical(rec).decode()))

    # 3. Old settled Lio rows on uncapped line A (eligible for archival; newest retained up to target)
    for i in range(n_old_lio):
        aid = f'g2c1-{owner_a}-{i:032x}'
        if i % 4 == 0:
            rows.append((aid, 'model', sha256(f'lio-m-{i}'.encode()).hexdigest(), 'RECEIVED', _model_rec(f'lio-m-{i}')))
        elif i % 4 == 1:
            rows.append((aid, 'place', sha256(f'lio-p-{i}'.encode()).hexdigest(), 'RECEIVED',
                         _amap_rec(f'lio-p-{i}', 'https://restapi.amap.com/v5/place/text')))
        elif i % 4 == 2:
            rows.append((aid, 'route', sha256(f'lio-r-{i}'.encode()).hexdigest(), 'RECEIVED',
                         _amap_rec(f'lio-r-{i}', 'https://restapi.amap.com/v3/direction/walking')))
        else:
            rows.append((aid, 'weather', sha256(f'lio-w-{i}'.encode()).hexdigest(), 'RECEIVED',
                         _amap_rec(f'lio-w-{i}', 'https://restapi.amap.com/v3/weather/weatherInfo')))
        sub_rows.append((aid, 'A'))

    # 4. Recent-day translation.1 + hotel rows (day=2026-12-25 >= cutoff 2026-12-19) -> PINNED
    tr_op_recent = translation_budget.TranslationOperation(owner_a, uuid.UUID(int=501), date(2026, 12, 25), 'text', 10)
    meta_r = tr_op_recent.metadata(0, translation_budget.TEXT_MODEL)
    rec_r = dict(meta_r, receipt_sha256=sha256(b'tr-rec-0').hexdigest(),
                 usage={'input_tokens': 100, 'output_tokens': 40})
    rows.append((tr_op_recent.identifier(0), 'model', sha256(ab.canonical(meta_r)).hexdigest(), 'RECEIVED',
                 ab.canonical(rec_r).decode()))
    pinned_expected.add(tr_op_recent.identifier(0))

    recent_hotel = f'{hotel_budget.SERVICE}:{owner_a}:{uuid.UUID(int=502).hex}:geocode:2026-12-25'
    rows.append((recent_hotel, 'place', sha256(recent_hotel.encode()).hexdigest(), 'RECEIVED',
                 _amap_rec(recent_hotel, hotel_budget.ORIGIN + hotel_budget.OPERATIONS['geocode'],
                           service=hotel_budget.SERVICE, operation='geocode', day='2026-12-25')))
    pinned_expected.add(recent_hotel)

    # 5. Incomplete multi-stage translation.1 (stage 0 RECEIVED, stage 1 INTENT, old day) -> BOTH stages PINNED
    tr_op_inc = translation_budget.TranslationOperation(owner_a, uuid.UUID(int=503), date(2026, 12, 1), 'image', 1)
    m0 = tr_op_inc.metadata(0, translation_budget.IMAGE_MODEL)
    r0 = dict(m0, receipt_sha256=sha256(b'tr-inc-0').hexdigest(), usage={'input_tokens': 200, 'output_tokens': 50})
    rows.append((tr_op_inc.identifier(0), 'model', sha256(ab.canonical(m0)).hexdigest(), 'RECEIVED', ab.canonical(r0).decode()))
    m1 = tr_op_inc.metadata(1, translation_budget.TEXT_MODEL)
    rows.append((tr_op_inc.identifier(1), 'model', sha256(ab.canonical(m1)).hexdigest(), 'INTENT', ab.canonical(m1).decode()))
    pinned_expected.update({tr_op_inc.identifier(0), tr_op_inc.identifier(1)})

    # 6. Unresolved INTENT holds (ADR-0003 red line) -> PINNED
    for k in range(3):
        uid = f'g2c1-{owner_a}-{900000 + k:032x}'
        rows.append((uid, 'model', sha256(f'unknown-{k}'.encode()).hexdigest(), 'INTENT', None))
        sub_rows.append((uid, 'A'))
        pinned_expected.add(uid)

    # 7. Unpriceable RECEIVED row (keeps full conservative hold) -> PINNED
    unpriced_id = f'g2c1-{owner_a}-{910000:032x}'
    rows.append((unpriced_id, 'model', sha256(b'unpriced').hexdigest(), 'RECEIVED', ab.canonical({'status': 'RECEIVED'}).decode()))
    sub_rows.append((unpriced_id, 'A'))
    pinned_expected.add(unpriced_id)

    # 8. Capped sublimit lines (C and E) -> PINNED
    for k in range(5):
        cid = f'g2c1-{owner_c}-{920000 + k:032x}'
        rows.append((cid, 'model', sha256(f'c-{k}'.encode()).hexdigest(), 'RECEIVED', _model_rec(f'c-{k}')))
        sub_rows.append((cid, 'C'))
        pinned_expected.add(cid)
    eid = f'g2c1-{owner_e}-{930000:032x}'
    rows.append((eid, 'weather', sha256(b'e-0').hexdigest(), 'RECEIVED',
                 _amap_rec('e-0', 'https://restapi.amap.com/v3/weather/weatherInfo')))
    sub_rows.append((eid, 'E'))
    pinned_expected.add(eid)

    # 9. Non-overridable kinds (fact, currency) and non-overridable services (roadbook.1, menu.1, reminder.1) -> PINNED
    fact_id = f'g2c1-{owner_a}-{940000:032x}'
    rows.append((fact_id, 'fact', sha256(b'fact').hexdigest(), 'RECEIVED', ab.canonical({'ok': True}).decode()))
    sub_rows.append((fact_id, 'A'))
    pinned_expected.add(fact_id)

    curr_id = f'g2c1-{owner_a}-{940001:032x}'
    rows.append((curr_id, 'currency', sha256(b'curr').hexdigest(), 'RECEIVED', ab.canonical({'ok': True}).decode()))
    sub_rows.append((curr_id, 'A'))
    pinned_expected.add(curr_id)

    rb_op = roadbook_budget.RoadbookOperation(owner_a, uuid.UUID(int=600), date(2026, 12, 1), 1)
    rb_m = rb_op.metadata(0)
    rb_r = dict(rb_m, receipt_sha256=sha256(b'rb-0').hexdigest(), usage={'input_tokens': 300, 'output_tokens': 100})
    rows.append((rb_op.identifier(0), 'model', sha256(ab.canonical(rb_m)).hexdigest(), 'RECEIVED', ab.canonical(rb_r).decode()))
    pinned_expected.add(rb_op.identifier(0))

    mn_op = menu_budget.MenuOperation(owner_a, uuid.UUID(int=601), date(2026, 12, 1), 1)
    mn_m = mn_op.metadata(0)
    mn_r = dict(mn_m, receipt_sha256=sha256(b'mn-0').hexdigest(), usage={'input_tokens': 300, 'output_tokens': 100})
    rows.append((mn_op.identifier(0), 'model', sha256(ab.canonical(mn_m)).hexdigest(), 'RECEIVED', ab.canonical(mn_r).decode()))
    pinned_expected.add(mn_op.identifier(0))

    rem_id = f'{reminder_budget.SERVICE}:2026-12-01:' + 'a' * 64
    rem_r = dict(
        service=reminder_budget.SERVICE,
        model_id=reminder_budget.MODEL,
        region=reminder_budget.REGION,
        endpoint=reminder_budget.ENDPOINT,
        receipt_sha256=sha256(b'rem-0').hexdigest(),
        usage={'prompt_tokens': 400, 'completion_tokens': 80, 'total_tokens': 480},
    )
    rows.append((rem_id, 'model', sha256(b'rem-in').hexdigest(), 'RECEIVED', ab.canonical(rem_r).decode()))
    pinned_expected.add(rem_id)

    with mac.connect() as db:
        db.executemany('INSERT INTO attempt VALUES(?,?,?,?,?)', rows)
        db.execute('UPDATE producer SET identity=?', (ab.HK_PRODUCER,))
        # Drop index to also prove rotate creates it if missing on a legacy HK DB.
        db.execute('DROP INDEX IF EXISTS attempt_model_receipt_sha')
        count, digest = ab.journal_state(db)
        S = ab.CNY_SCALE
        def lim(cap, **kw):
            base = dict(cap=cap, active_cap=cap, model_cap=None, tool_cap=None,
                        max_calls=None, model_calls=None, tool_calls=None)
            base.update(kw)
            return base
        grants = dict(A=lim(None), B=lim(None), L=lim(50 * S), C=lim(100 * S),
                      E=lim(50 * S, tool_cap=5 * S, max_calls=400), F=lim(15 * S, active_cap=5 * S))
        db.execute('CREATE TABLE sublimit(line TEXT PRIMARY KEY,policy TEXT NOT NULL)')
        db.execute('CREATE TABLE scope_sublimit(scope_hash TEXT PRIMARY KEY,line TEXT NOT NULL REFERENCES sublimit(line))')
        db.execute('CREATE TABLE attempt_sublimit(attempt_id TEXT PRIMARY KEY REFERENCES attempt(id),line TEXT NOT NULL REFERENCES sublimit(line))')
        db.executemany('INSERT INTO sublimit VALUES(?,?)', sorted((k, sublimits.policy(v)) for k, v in grants.items()))
        db.executemany('INSERT INTO scope_sublimit VALUES(?,?)', [(owner_a, 'A'), (owner_c, 'C'), (owner_e, 'E')])
        db.executemany('INSERT INTO attempt_sublimit VALUES(?,?)', sub_rows)
        sub_sha = sublimits.snapshot(db)

    control = tmp_path / 'control'
    control.mkdir()
    anchor = control / 'adoption.json'
    anchor_obj = dict(
        state=sublimits.ADOPTED,
        ledger_id=mac.ledger_id,
        transfer_id='fixture-transfer-1',
        attempt_count=count,
        attempts_sha256=digest,
        package_sha256='0' * 64,
        sublimits_sha256=sub_sha,
    )
    anchor.write_text(json.dumps(anchor_obj))
    monkeypatch.setattr(ab, 'HK_JOURNAL_ROOT', mac.root)
    monkeypatch.setattr(ab, 'HK_ANCHOR', anchor)
    monkeypatch.setenv('CJ_M4_BUDGET_PRODUCER', ab.HK_PRODUCER)
    return mac.root, anchor, now, pinned_expected


def test_plan_is_strictly_readonly_and_rotate_conserves_all_invariants(tmp_path, monkeypatch):
    root, anchor, now, pinned_expected = _build_realistic_hk_ledger(tmp_path, monkeypatch, n_old_lio=1200)
    db_file = root / 'm4-outflows.sqlite'
    before_db_bytes = db_file.read_bytes()
    before_anchor_bytes = anchor.read_bytes()

    with sqlite3.connect(db_file) as pre_conn:
        pre_usage = ab.authorization_usage(pre_conn)
        pre_c_usage = sublimits.usage(pre_conn, 'C')
        pre_e_usage = sublimits.usage(pre_conn, 'E')

    # 1. Dry-run plan touches zero files.
    preview = arch.plan(root, anchor, today_beijing=date(2026, 12, 26), target_max_rows=800, min_keep_recent=200)
    assert preview['status'] == 'READY_FOR_APPROVED_ROTATION'
    assert preview['post_preview']['attempt_count'] == 800
    assert preview['post_preview']['within_target'] is True
    assert preview['archive_preview']['archived_count'] == preview['pre_anchor']['attempt_count'] - 800
    assert db_file.read_bytes() == before_db_bytes
    assert anchor.read_bytes() == before_anchor_bytes

    # 2. Rotation without apply, approval_ref, or explicit current_limits_raw fails closed.
    archive_dir = tmp_path / 'archives' / 'rot-001'
    with pytest.raises(ValueError, match='explicit_apply_flag_required'):
        arch.rotate(root, anchor, archive_dir, approval_ref='JT-2026-12-26', apply=False,
                    today_beijing=date(2026, 12, 26), current_limits_raw='{}')
    with pytest.raises(ValueError, match='explicit_approval_ref_required'):
        arch.rotate(root, anchor, archive_dir, approval_ref='   ', apply=True,
                    today_beijing=date(2026, 12, 26), current_limits_raw='{}')
    with pytest.raises(ValueError, match='explicit_current_limits_json_required'):
        arch.rotate(root, anchor, archive_dir, approval_ref='JT-2026-12-26', apply=True,
                    today_beijing=date(2026, 12, 26), current_limits_raw=None)
    assert not archive_dir.exists()

    # 3. Execute approved rotation.
    res = arch.rotate(
        root,
        anchor,
        archive_dir,
        approval_ref='JT-2026-12-26-NEW001',
        apply=True,
        today_beijing=date(2026, 12, 26),
        target_max_rows=800,
        min_keep_recent=200,
        current_limits_raw='{}',
    )
    assert res['status'] == 'ROTATED_AND_VERIFIED'
    assert res['post_attempt_count'] == 800
    assert res['within_target'] is True
    assert res['verification']['result'] == 'BUDGET_ARCHIVE_VERIFY_OK'
    assert res['verification']['live_matches_post_anchor_exactly'] is True
    manifest_data = json.loads((archive_dir / 'archive-manifest.json').read_bytes())
    assert manifest_data['accounting']['current_overrides'] == {}

    # 4. Verify adoption.json kept exact existing schema (zero protocol upgrade).
    live_anchor = json.loads(anchor.read_bytes())
    assert set(live_anchor) == set(json.loads(before_anchor_bytes))
    assert live_anchor['state'] == sublimits.ADOPTED
    assert live_anchor['attempt_count'] == 800

    # 5. Verify every pinned row remained verbatim in live DB, and capped lines are bit-identical.
    with sqlite3.connect(db_file) as live_conn:
        live_ids = {r[0] for r in live_conn.execute('SELECT id FROM attempt').fetchall()}
        assert pinned_expected <= live_ids
        assert ab._has_receipt_index(live_conn)
        assert sublimits.usage(live_conn, 'C') == pre_c_usage
        assert sublimits.usage(live_conn, 'E') == pre_e_usage
        assert transfer.attempts(live_conn) == ab.journal_state(live_conn)
        post_usage = ab.authorization_usage(live_conn)

    # 6. Verify conservative ceiling conservation: remaining room after rotation <= remaining room before.
    rec_limits = res['recommended_m4_limits_json']
    rec_raw = json.dumps(rec_limits)
    pre_eff = arch._effective_limits({})
    post_eff = arch._effective_limits(rec_limits)
    assert post_eff['model_cny'] * ab.CNY_SCALE - (post_usage[1]['model'] + post_usage[2]['model']) <= (
        pre_eff['model_cny'] * ab.CNY_SCALE - (pre_usage[1]['model'] + pre_usage[2]['model'])
    )
    pre_tool_used = sum(pre_usage[1][k] + pre_usage[2][k] for k in ab.LIMITS if k != 'model')
    post_tool_used = sum(post_usage[1][k] + post_usage[2][k] for k in ab.LIMITS if k != 'model')
    assert post_eff['tool_cny'] * ab.CNY_SCALE - post_tool_used <= pre_eff['tool_cny'] * ab.CNY_SCALE - pre_tool_used
    # Nearby deducts max across operations (10 search vs 4 reverse -> 10)
    assert pre_eff['nearby'] - post_eff['nearby'] == 10
    assert pre_eff['hotel'] - post_eff['hotel'] == 10
    assert pre_eff['metro_nearby'] - post_eff['metro_nearby'] == 10
    assert pre_eff['transit'] - post_eff['transit'] == 10
    assert pre_eff['roadbook_amap'] - post_eff['roadbook_amap'] == 10

    # 7. Verify enforces CJ_M4_LIMITS_JSON tightening when supplied.
    with pytest.raises(ValueError, match='active_m4_limit_not_tightened'):
        arch.verify(root, anchor, archive_dir, current_limits_raw='{}')
    verified_with_limits = arch.verify(root, anchor, archive_dir, current_limits_raw=rec_raw)
    assert verified_with_limits['limits_tightening_verified'] is True

    # 8. Idempotent re-run when already within target_max_rows returns NOOP without touching anything.
    second_dir = tmp_path / 'archives' / 'rot-002'
    noop = arch.rotate(
        root,
        anchor,
        second_dir,
        approval_ref='JT-2026-12-26-NOOP',
        apply=True,
        today_beijing=date(2026, 12, 26),
        target_max_rows=800,
        min_keep_recent=200,
        current_limits_raw=rec_raw,
    )
    assert noop['status'] == 'NOOP_ALREADY_WITHIN_TARGET'
    assert not second_dir.exists()

    # 9. Existing archive_dir cannot be overwritten.
    with pytest.raises(ValueError, match='archive_dir_must_not_exist'):
        arch.rotate(root, anchor, archive_dir, approval_ref='JT-2026-12-26-DUP', apply=True,
                    today_beijing=date(2026, 12, 26), current_limits_raw=rec_raw)

    # 10. Live HK AuthorizationBudget seamlessly resumes after rotation (begin + finish + settle old INTENT),
    # and independent verify() still succeeds afterward!
    budget = ab.AuthorizationBudget(root, clock=now, authorization_guard=lambda: None, demo=True)
    new_aid = sublimits.operation_id('owner-A')
    budget.begin(new_aid, 'model', b'post-rotation-call')
    budget.finish(new_aid, json.loads(_model_rec('post-rotation-rec')))
    # Settle one of the retained INTENT rows
    old_unknown = f"g2c1-{sublimits.scope_hash('owner-A')}-{900000:032x}"
    budget.finish(old_unknown, json.loads(_model_rec('settled-after-rotation')))
    after_live_verify = arch.verify(root, anchor, archive_dir, current_limits_raw=rec_raw)
    assert after_live_verify['result'] == 'BUDGET_ARCHIVE_VERIFY_OK'
    assert after_live_verify['live_matches_post_anchor_exactly'] is False
    assert after_live_verify['live_attempt_count'] == 801


def test_rotate_fails_closed_when_adoption_lock_held(tmp_path, monkeypatch):
    root, anchor, _, _ = _build_realistic_hk_ledger(tmp_path, monkeypatch, n_old_lio=1000)
    lock_path = anchor.parent / 'adoption.lock'
    with lock_path.open('a') as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        with pytest.raises(ValueError, match='adoption_lock_busy_stop_worker_first'):
            arch.rotate(
                root,
                anchor,
                tmp_path / 'archives' / 'blocked',
                approval_ref='JT-TEST',
                apply=True,
                today_beijing=date(2026, 12, 26),
                current_limits_raw='{}',
            )
    assert not (tmp_path / 'archives' / 'blocked').exists()


def test_verify_detects_tampered_archive_or_reinjected_row(tmp_path, monkeypatch):
    root, anchor, _, _ = _build_realistic_hk_ledger(tmp_path, monkeypatch, n_old_lio=1000)
    archive_dir = tmp_path / 'archives' / 'rot-tamper'
    arch.rotate(
        root,
        anchor,
        archive_dir,
        approval_ref='JT-TAMPER-TEST',
        apply=True,
        today_beijing=date(2026, 12, 26),
        target_max_rows=800,
        current_limits_raw='{}',
    )
    # Tamper with pre-rotation backup -> checksum mismatch
    backup_file = archive_dir / 'pre-rotation-m4-outflows.sqlite'
    saved = backup_file.read_bytes()
    backup_file.write_bytes(saved + b'X')
    with pytest.raises(ValueError, match='pre_rotation_sqlite_checksum_mismatch'):
        arch.verify(root, anchor, archive_dir)
    backup_file.write_bytes(saved)
    assert arch.verify(root, anchor, archive_dir)['result'] == 'BUDGET_ARCHIVE_VERIFY_OK'

    # Tamper with manifest filename -> path traversal rejected before opening file
    manifest_path = archive_dir / 'archive-manifest.json'
    orig_manifest = manifest_path.read_bytes()
    bad_manifest = json.loads(orig_manifest)
    bad_manifest['files']['pre_rotation_sqlite'] = '../escape.sqlite'
    manifest_path.write_text(json.dumps(bad_manifest))
    with pytest.raises(ValueError, match='unsafe_manifest_filename:pre_rotation_sqlite'):
        arch.verify(root, anchor, archive_dir)

    # Tamper with manifest cutoff_day so an archived 2026-12-01 row violates cutoff -> rejected
    bad_cutoff = json.loads(orig_manifest)
    bad_cutoff['cutoff_day'] = '2026-12-01'
    manifest_path.write_text(json.dumps(bad_cutoff))
    with pytest.raises(ValueError, match='archived_contains_recent_day_row'):
        arch.verify(root, anchor, archive_dir)
    manifest_path.write_bytes(orig_manifest)
    assert arch.verify(root, anchor, archive_dir)['result'] == 'BUDGET_ARCHIVE_VERIFY_OK'


def test_verify_detects_split_translation_group(tmp_path, monkeypatch):
    root, anchor, _, _ = _build_realistic_hk_ledger(tmp_path, monkeypatch, n_old_lio=1000)
    archive_dir = tmp_path / 'archives' / 'rot-split'
    arch.rotate(
        root,
        anchor,
        archive_dir,
        approval_ref='JT-SPLIT-TEST',
        apply=True,
        today_beijing=date(2026, 12, 26),
        target_max_rows=800,
        current_limits_raw='{}',
    )
    # Synthesize a split translation.1 group by moving stage 01 from archived-attempts.sqlite back into live
    # and updating manifest/anchors accordingly to isolate the translation-group invariant check in verify().
    arch_db_path = archive_dir / 'archived-attempts.sqlite'
    live_db_path = root / 'm4-outflows.sqlite'
    with sqlite3.connect(arch_db_path) as adb:
        stage1 = adb.execute("SELECT id,kind,input_sha,state,receipt FROM attempt WHERE id GLOB 'translation.1:*:01'").fetchone()
        assert stage1 is not None
        adb.execute('DELETE FROM attempt WHERE id=?', (stage1[0],))
        new_arch_count, new_arch_sha = ab.journal_state(adb)
    with sqlite3.connect(live_db_path) as ldb:
        ldb.execute('INSERT INTO attempt VALUES(?,?,?,?,?)', stage1)
        new_live_count, new_live_sha = ab.journal_state(ldb)
        new_live_sub = sublimits.snapshot(ldb)
    live_anchor = json.loads(anchor.read_bytes())
    live_anchor['attempt_count'] = new_live_count
    live_anchor['attempts_sha256'] = new_live_sha
    live_anchor['sublimits_sha256'] = new_live_sub
    anchor.write_text(json.dumps(live_anchor))
    manifest_path = archive_dir / 'archive-manifest.json'
    manifest = json.loads(manifest_path.read_bytes())
    manifest['archived']['attempt_count'] = new_arch_count
    manifest['archived']['attempts_sha256'] = new_arch_sha
    manifest['files']['archived_sqlite_sha256'] = arch._file_sha256(arch_db_path)
    manifest['post_anchor']['attempt_count'] = new_live_count
    manifest['post_anchor']['attempts_sha256'] = new_live_sha
    manifest['post_anchor']['sublimits_sha256'] = new_live_sub
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='archived_splits_translation_group'):
        arch.verify(root, anchor, archive_dir)


def test_interrupted_anchor_ack_halts_fail_closed_and_backup_allows_lossless_rollback(tmp_path, monkeypatch):
    root, anchor, now, _ = _build_realistic_hk_ledger(tmp_path, monkeypatch, n_old_lio=1000)
    orig_db_bytes = (root / 'm4-outflows.sqlite').read_bytes()
    orig_anchor_bytes = anchor.read_bytes()
    orig_write = arch._write_anchor_at

    def fail_on_final_ack(path, value):
        if value['state'] == sublimits.ADOPTED:
            raise OSError('synthetic lost final ADOPTED ack')
        orig_write(path, value)

    monkeypatch.setattr(arch, '_write_anchor_at', fail_on_final_ack)
    archive_dir = tmp_path / 'archives' / 'rot-crash'
    with pytest.raises(OSError, match='synthetic lost final ADOPTED ack'):
        arch.rotate(
            root,
            anchor,
            archive_dir,
            approval_ref='JT-CRASH-DRILL',
            apply=True,
            today_beijing=date(2026, 12, 26),
            target_max_rows=800,
            current_limits_raw='{}',
        )
    # Anchor left at WRITE_INTENT -> AuthorizationBudget fails closed (ADR-0003).
    assert json.loads(anchor.read_bytes())['state'] == 'WRITE_INTENT'
    with pytest.raises(BudgetUnknown, match='adoption control differs'):
        ab.AuthorizationBudget(root, clock=now, authorization_guard=lambda: None, demo=True)
    # Pre-rotation backup & anchor are intact and match original state 100% for lossless rollback.
    assert (archive_dir / 'pre-rotation-m4-outflows.sqlite').is_file()
    assert (archive_dir / 'pre-rotation-adoption.json').read_bytes() == orig_anchor_bytes
    with sqlite3.connect(archive_dir / 'pre-rotation-m4-outflows.sqlite') as bconn:
        with sqlite3.connect(tmp_path / 'orig-copy.sqlite') as oconn:
            (tmp_path / 'orig-copy.sqlite').write_bytes(orig_db_bytes)
            assert ab.journal_state(bconn) == ab.journal_state(oconn)
            assert sublimits.snapshot(bconn) == sublimits.snapshot(oconn)


def test_two_consecutive_rotations_monotonically_tighten_limits_and_verify_catches_dropped_prior_key(tmp_path, monkeypatch, capsys):
    root, anchor, now, _ = _build_realistic_hk_ledger(tmp_path, monkeypatch, n_old_lio=1000)
    common_env = tmp_path / 'common.env'
    common_env.write_text('CJ_ENV=local\n# no CJ_M4_LIMITS_JSON yet\n')
    common_env.chmod(0o600)

    # CLI rotate without --current-limits-json or --common-env fails closed (argparse exit 2).
    with pytest.raises(SystemExit) as excinfo:
        arch.main([
            'rotate', '--journal-root', str(root), '--anchor', str(anchor),
            '--archive-dir', str(tmp_path / 'archives' / 'missing-limits'),
            '--approval-ref', 'JT-NO-LIMITS', '--apply',
        ])
    assert excinfo.value.code == 2

    # Round 1 via --common-env (archives old hotel/nearby/metro/transit/roadbook_amap/translation/lio rows).
    rot1_dir = tmp_path / 'archives' / 'rot-1'
    assert arch.main([
        'rotate', '--journal-root', str(root), '--anchor', str(anchor),
        '--archive-dir', str(rot1_dir), '--approval-ref', 'JT-ROT-1',
        '--common-env', str(common_env), '--apply',
        '--today', '2026-12-26', '--target-max-rows', '800',
    ]) == 0
    rot1_out = json.loads(capsys.readouterr().out)
    rot1_limits = rot1_out['recommended_m4_limits_json']
    assert rot1_limits['hotel'] == hotel_budget.M4_OPERATION_LIMIT - 10
    assert rot1_limits['nearby'] == nearby_budget.M4_OPERATION_LIMIT - 10

    # Write rot-1 tightened limits into common.env and verify rot-1 via --common-env.
    common_env.write_text('CJ_ENV=local\nCJ_M4_LIMITS_JSON=' + json.dumps(rot1_limits, sort_keys=True) + '\n')
    assert arch.main([
        'verify', '--journal-root', str(root), '--anchor', str(anchor),
        '--archive-dir', str(rot1_dir), '--common-env', str(common_env),
    ]) == 0
    assert json.loads(capsys.readouterr().out)['limits_tightening_verified'] is True

    # Append 400 new settled Lio model rows (ZERO hotel/nearby rows) to trigger Round 2.
    owner_a = sublimits.scope_hash('owner-A')
    with sqlite3.connect(root / 'm4-outflows.sqlite') as ldb:
        extra_rows = [
            (f'g2c1-{owner_a}-{500000 + i:032x}', 'model', sha256(f'r2-{i}'.encode()).hexdigest(),
             'RECEIVED', _model_rec(f'r2-rec-{i}'))
            for i in range(400)
        ]
        ldb.executemany('INSERT INTO attempt VALUES(?,?,?,?,?)', extra_rows)
        ldb.executemany('INSERT INTO attempt_sublimit VALUES(?,?)', [(r[0], 'A') for r in extra_rows])
        c2, d2 = ab.journal_state(ldb)
        s2 = sublimits.snapshot(ldb)
    anc = json.loads(anchor.read_bytes())
    anc.update(attempt_count=c2, attempts_sha256=d2, sublimits_sha256=s2)
    anchor.write_text(json.dumps(anc))

    # Round 2 reads rot-1's already-tightened limits from common.env and monotonically tightens further!
    rot2_dir = tmp_path / 'archives' / 'rot-2'
    assert arch.main([
        'rotate', '--journal-root', str(root), '--anchor', str(anchor),
        '--archive-dir', str(rot2_dir), '--approval-ref', 'JT-ROT-2',
        '--common-env', str(common_env), '--apply',
        '--today', '2026-12-27', '--target-max-rows', '800',
    ]) == 0
    rot2_out = json.loads(capsys.readouterr().out)
    rot2_limits = rot2_out['recommended_m4_limits_json']
    rot2_manifest = json.loads((rot2_dir / 'archive-manifest.json').read_bytes())
    assert rot2_manifest['accounting']['current_overrides'] == rot1_limits
    # Previously tightened keys (hotel, nearby) must NOT revert to defaults even though rot-2 archived 0 of them!
    assert 'hotel' not in rot2_manifest['accounting']['limit_deductions']
    assert rot2_limits['hotel'] == rot1_limits['hotel']
    assert rot2_limits['nearby'] == rot1_limits['nearby']
    # Monotonic tightening on model_calls across rot-1 -> rot-2.
    assert rot2_limits['model_calls'] < rot1_limits['model_calls']

    # P1-2 regression: dropping previously tightened 'hotel' key MUST be rejected by verify() on rot-2!
    loosened = dict(rot2_limits)
    del loosened['hotel']
    with pytest.raises(ValueError, match='active_m4_limit_not_tightened:hotel'):
        arch.verify(root, anchor, rot2_dir, current_limits_raw=json.dumps(loosened))

    # Updating common.env with full rot2_limits passes verify().
    common_env.write_text('CJ_ENV=local\nCJ_M4_LIMITS_JSON=' + json.dumps(rot2_limits, sort_keys=True) + '\n')
    assert arch.verify(root, anchor, rot2_dir, current_limits_raw=arch.read_limits_from_common_env(common_env))[
        'limits_tightening_verified'
    ] is True


def test_common_env_reader_fails_closed_on_symlink_duplicate_or_malformed(tmp_path):
    bad = tmp_path / 'dup.env'
    bad.write_text('CJ_M4_LIMITS_JSON={}\nCJ_M4_LIMITS_JSON={"hotel":1}\n')
    with pytest.raises(ValueError, match='duplicate_m4_limits_in_common_env'):
        arch.read_limits_from_common_env(bad)

    link = tmp_path / 'link.env'
    link.symlink_to(bad)
    with pytest.raises(ValueError, match='common_env_must_be_regular_file'):
        arch.read_limits_from_common_env(link)

    malformed = tmp_path / 'malformed.env'
    malformed.write_text('CJ_M4_LIMITS_JSON={"unknown_key":1}\n')
    with pytest.raises(BudgetUnknown):
        arch.read_limits_from_common_env(malformed)


def test_cli_plan_rotate_verify_roundtrip(tmp_path, monkeypatch, capsys):
    root, anchor, _, _ = _build_realistic_hk_ledger(tmp_path, monkeypatch, n_old_lio=1000)
    archive_dir = tmp_path / 'archives' / 'rot-cli'

    assert arch.main([
        'plan', '--journal-root', str(root), '--anchor', str(anchor),
        '--today', '2026-12-26', '--target-max-rows', '800', '--current-limits-json', '{}',
    ]) == 0
    plan_out = json.loads(capsys.readouterr().out)
    assert plan_out['status'] == 'READY_FOR_APPROVED_ROTATION'
    assert plan_out['accounting']['current_overrides'] == {}

    assert arch.main([
        'rotate', '--journal-root', str(root), '--anchor', str(anchor),
        '--archive-dir', str(archive_dir), '--approval-ref', 'JT-CLI-DRILL',
        '--current-limits-json', '{}', '--apply', '--today', '2026-12-26', '--target-max-rows', '800',
    ]) == 0
    rot_out = json.loads(capsys.readouterr().out)
    assert rot_out['status'] == 'ROTATED_AND_VERIFIED'
    rec_raw = json.dumps(rot_out['recommended_m4_limits_json'])

    assert arch.main([
        'verify', '--journal-root', str(root), '--anchor', str(anchor),
        '--archive-dir', str(archive_dir), '--current-limits-json', rec_raw,
    ]) == 0
    ver_out = json.loads(capsys.readouterr().out)
    assert ver_out['result'] == 'BUDGET_ARCHIVE_VERIFY_OK'
    assert ver_out['limits_tightening_verified'] is True


def test_sre08_auto_archive_threshold_and_old_archive_retention_prune(tmp_path, monkeypatch, capsys):
    """#A05 SRE-08: auto_archive_if_needed checks threshold read-only, rotates when --apply, and prunes expired archives."""
    from datetime import date
    from cj_usage import authorization_budget as budget_mod
    assert budget_mod._ROW_CACHE_MAXSIZE == 65_536
    assert budget_mod._PRICE_CACHE_MAXSIZE == 65_536

    root, anchor, _, _ = _build_realistic_hk_ledger(tmp_path, monkeypatch, n_old_lio=1000)
    archives_parent = tmp_path / 'archives'
    archives_parent.mkdir()
    # Create one old archive (>90d) and one recent archive (<=90d)
    old_arch = archives_parent / 'old-2026-08-01'
    old_arch.mkdir()
    (old_arch / 'archive-manifest.json').write_text(json.dumps({
        'version': arch.MANIFEST_VERSION, 'today_beijing': '2026-08-01',
    }))
    recent_arch = archives_parent / 'recent-2026-12-01'
    recent_arch.mkdir()
    (recent_arch / 'archive-manifest.json').write_text(json.dumps({
        'version': arch.MANIFEST_VERSION, 'today_beijing': '2026-12-01',
    }))

    # 1. Below threshold -> BELOW_THRESHOLD without touching live journal
    out_below = arch.auto_archive_if_needed(
        root, anchor, archives_parent,
        threshold_rows=5000, today_beijing=date(2026, 12, 28),
        current_limits_raw='{}', apply=False,
    )
    assert out_below['status'] == 'BELOW_THRESHOLD'
    assert out_below['prune']['candidates'] == ['old-2026-08-01']
    assert old_arch.exists()  # dry-run never deletes!

    # 2. Above threshold dry-run -> ROTATION_RECOMMENDED
    out_rec = arch.auto_archive_if_needed(
        root, anchor, archives_parent,
        threshold_rows=500, target_max_rows=800, today_beijing=date(2026, 12, 28),
        current_limits_raw='{}', apply=False,
    )
    assert out_rec['status'] == 'ROTATION_RECOMMENDED'
    assert out_rec['archive_count'] > 0

    # 3. Above threshold with apply=True -> rotates into new dir AND prunes expired archive (>90d) while keeping recent!
    assert arch.main([
        'auto', '--journal-root', str(root), '--anchor', str(anchor),
        '--archives-parent', str(archives_parent),
        '--threshold-rows', '500', '--target-max-rows', '800',
        '--today', '2026-12-28', '--current-limits-json', '{}', '--apply',
    ]) == 0
    out_rot = json.loads(capsys.readouterr().out)
    assert out_rot['status'] == 'ROTATED'
    assert not old_arch.exists()
    assert recent_arch.exists()
    assert arch.Path(out_rot['archive_dir']).is_dir()
