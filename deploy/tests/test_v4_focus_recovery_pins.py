"""Build 109 Phase 1-A recovery pin, rollback parser, and fail-closed verification tests (Case #23)."""
from hashlib import sha256
import importlib.util
from pathlib import Path

import pytest

from cj_cleanup.registry import freeze_controls
from deploy.hk import demo_schema, memory_erasure_recover_tool as recover_tool

ROOT = Path(__file__).resolve().parents[2]
PIN_CHECK_PATH = ROOT / 'deploy/release-tools/check-erasure-recover-pins.py'


def _load_pin_check():
    spec = importlib.util.spec_from_file_location('check_erasure_recover_pins', PIN_CHECK_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_rollback_tables_cover_all_three_v4_migrations():
    assert demo_schema.rollback_tables(82) == (
        'cj_turn_event',
        'cj_turn_binding',
        'cj_decision_slot',
        'cj_focus_frame',
        'cj_dialogue_episode',
    )
    assert demo_schema.rollback_tables(83) == (
        'cj_v4_payload_registry',
        'cj_v4_revoked_root',
    )
    assert demo_schema.rollback_tables(84) == ('cj_v4_restore_fence_pin',)


def test_v4_pin_check_passes_and_fails_closed_on_single_pin_tamper(tmp_path):
    pin_check = _load_pin_check()
    code, result = pin_check.check(recover_tool, pin_check.read_root(ROOT))
    assert code == 0 and result['result'] == pin_check.OK and result['mismatched'] == []
    assert result['pinned_registry_sha16'] == recover_tool.S27_15_REGISTRY_SHA256[:16]

    # Copy all pinned files to an extracted tree and tamper 1 byte of backend/storage-registry.json.
    for rel in recover_tool.PINNED_SOURCES:
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes((ROOT / rel).read_bytes())

    recover_tool.verify_sources(tmp_path)

    reg_path = tmp_path / 'backend/storage-registry.json'
    original = reg_path.read_bytes()
    reg_path.write_bytes(original + b'\n')
    bad_code, bad_result = pin_check.check(recover_tool, pin_check.read_root(tmp_path))
    assert bad_code == 1 and bad_result['result'] == pin_check.MISMATCH
    assert bad_result['mismatched'] == ['backend/storage-registry.json']
    with pytest.raises(recover_tool.Refused, match='^image_sources_not_pinned$'):
        recover_tool.verify_sources(tmp_path)

    # Restore storage-registry.json and verify tampered registry bytes are rejected by pinned_registry too.
    leaves = tuple(sorted(recover_tool._leaves(recover_tool._document(original))))
    frozen_good = freeze_controls(original, leaves, versions=('CLEANUP@1.0', 'CLEANUP@1.1'))
    assert recover_tool.pinned_registry(frozen_good) is frozen_good
    frozen_bad = freeze_controls(original + b' ', leaves, versions=('CLEANUP@1.0', 'CLEANUP@1.1'))
    assert sha256(frozen_bad.raw).hexdigest() != recover_tool.S27_15_REGISTRY_SHA256
    with pytest.raises(recover_tool.Refused, match='^image_registry_not_pinned$'):
        recover_tool.pinned_registry(frozen_bad)


def test_v4_recovery_fences_cleanup_hook_and_ci_wiring():
    from cj_memory_withdrawal.account_cleanup import TripAuthorityAccountHook
    from deploy import recovery
    import pg_suites
    import test as test_entry

    assert 'cj_v4_revoked_root' in recovery.FENCES
    tables = TripAuthorityAccountHook.content_tables
    journey_idx = tables.index('cj_journey')
    for v4_tbl in (
        'cj_turn_event',
        'cj_turn_binding',
        'cj_decision_slot',
        'cj_focus_frame',
        'cj_dialogue_episode',
        'cj_v4_payload_registry',
        'cj_v4_revoked_root',
    ):
        assert v4_tbl in tables and tables.index(v4_tbl) < journey_idx, v4_tbl
    assert 'v4_focus_schema_rls' in pg_suites.GROUPS
    assert 'storage' in test_entry.DOMAINS


def test_demo_schema_82_to_83_fence_key_evolution_and_daily_base(tmp_path, monkeypatch):
    base4 = {
        'cj_account_fence': ['a' * 64],
        'cj_memory_erasure_fence': ['b' * 64],
        'cj_memory_history_fence': [],
        'cj_run_payload_erasure': [],
    }
    base5 = {**base4, 'cj_v4_revoked_root': []}

    # _expected_upgrade_fences: only 82->83 adds empty cj_v4_revoked_root; all other steps require exact equality.
    assert demo_schema._expected_upgrade_fences(base4, list(range(1, 82)), list(range(1, 83))) == base4
    assert demo_schema._expected_upgrade_fences(base4, list(range(1, 83)), list(range(1, 84))) == base5
    assert demo_schema._expected_upgrade_fences(base5, list(range(1, 84)), list(range(1, 85))) == base5

    # _complete accepts exact 82->83 empty cj_v4_revoked_root and refuses non-empty, missing, extra, or mutated fences.
    written = {}
    monkeypatch.setattr(demo_schema.checkpoint, 'atomic', lambda path, value: written.__setitem__(path, value))
    marker = tmp_path / 'demo-schema83.json'
    intent = dict(state='INTENT', lineage='lin-1', original_fences=base4)
    good_manifest = dict(schema=list(range(1, 84)), lineage='lin-1', dump_sha256='d' * 64, fences=base5)
    demo_schema._complete(marker, good_manifest, intent, prior_versions=list(range(1, 83)), target_versions=list(range(1, 84)))
    assert written[marker]['state'] == 'COMPLETE'

    for bad_fences in (
        base4,  # missing new cj_v4_revoked_root key after 0083
        {**base4, 'cj_v4_revoked_root': ['c' * 64 + ':' + 'e' * 64]},  # non-empty new fence on additive upgrade
        {**base5, 'rogue_fence': []},  # unexpected extra key
        {**base5, 'cj_account_fence': []},  # regressed original fence
    ):
        with pytest.raises(ValueError, match='Demo upgrade fence state changed'):
            demo_schema._complete(
                marker,
                dict(good_manifest, fences=bad_fences),
                intent,
                prior_versions=list(range(1, 83)),
                target_versions=list(range(1, 84)),
            )

    # daily_base: accepts 82->83 with empty/new cj_v4_revoked_root; refuses missing key, rogue key, or regression.
    control = tmp_path / 'control'
    backups = tmp_path / 'backups'
    v82 = list(range(1, 83))
    v83 = list(range(1, 84))
    v84 = list(range(1, 85))
    monkeypatch.setattr(demo_schema, 'local_database_target', lambda: True)
    monkeypatch.setattr(demo_schema.checkpoint, 'versions', lambda: v83)
    signed = {
        backups / 'previous' / 'manifest.json': dict(schema=v82, lineage='lin-1', fences=base4),
        backups / 'demo-schema83' / 'manifest.json': dict(schema=v83, lineage='lin-1', dump_sha256='d' * 64, fences=base5),
        control / 'demo-schema83.json': dict(state='COMPLETE', lineage='lin-1', dump_sha256='d' * 64),
    }
    monkeypatch.setattr(demo_schema.checkpoint, 'verified', signed.__getitem__)
    assert demo_schema.daily_base(control, backups, 'previous') == backups / 'demo-schema83'

    for bad_fences in (
        base4,  # missing cj_v4_revoked_root when crossing 82->83
        {**base5, 'extra': []},  # rogue extra key
        {k: v for k, v in base5.items() if k != 'cj_run_payload_erasure'},  # dropped base fence key
        {**base5, 'cj_account_fence': []},  # regressed prior fence
    ):
        signed[backups / 'demo-schema83' / 'manifest.json'] = dict(
            schema=v83, lineage='lin-1', dump_sha256='d' * 64, fences=bad_fences
        )
        with pytest.raises(ValueError, match='original signed Demo backup base required'):
            demo_schema.daily_base(control, backups, 'previous')

    # daily_base on 83->84 refuses extra key or missing cj_v4_revoked_root in prior.
    monkeypatch.setattr(demo_schema.checkpoint, 'versions', lambda: v84)
    signed[backups / 'previous' / 'manifest.json'] = dict(schema=v83, lineage='lin-1', fences=base5)
    signed[backups / 'demo-schema84' / 'manifest.json'] = dict(schema=v84, lineage='lin-1', dump_sha256='f' * 64, fences=base5)
    signed[control / 'demo-schema84.json'] = dict(state='COMPLETE', lineage='lin-1', dump_sha256='f' * 64)
    assert demo_schema.daily_base(control, backups, 'previous') == backups / 'demo-schema84'

    signed[backups / 'previous' / 'manifest.json'] = dict(schema=v83, lineage='lin-1', fences=base4)
    with pytest.raises(ValueError, match='original signed Demo backup base required'):
        demo_schema.daily_base(control, backups, 'previous')
