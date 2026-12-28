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


def test_demo_schema_81_to_84_chain_fence_evolution_and_daily_base(tmp_path, monkeypatch):
    base4 = {
        'cj_account_fence': ['a' * 64],
        'cj_memory_erasure_fence': ['b' * 64],
        'cj_memory_history_fence': [],
        'cj_run_payload_erasure': [],
    }
    base5 = {**base4, 'cj_v4_revoked_root': []}
    v80 = list(range(1, 81))
    v81 = list(range(1, 82))
    v82 = list(range(1, 83))
    v83 = list(range(1, 84))
    v84 = list(range(1, 85))
    v85 = list(range(1, 86))

    # _expected_upgrade_fences: crossing 0083 in the 81->84 chain adds empty cj_v4_revoked_root;
    # steps before or after 0083 require exact equality.
    assert demo_schema._expected_upgrade_fences(base4, v80, v81) == base4
    assert demo_schema._expected_upgrade_fences(base4, v81, v84) == base5
    assert demo_schema._expected_upgrade_fences(base5, v84, v85) == base5

    # 82 and 83 are inside the 84:81 chain and are never valid demo_schema targets.
    for inner in (82, 83):
        assert not demo_schema._supported(inner)
        for cmd in (['--target', str(inner)], ['--check-rollback', str(inner)], [f'--resume-schema{inner}']):
            assert demo_schema.single_command(cmd) is None, cmd
        with pytest.raises(ValueError, match='explicit Demo schema resume required'):
            demo_schema.resume_schema(None, None, target=inner)
        with pytest.raises(ValueError, match='cutover incomplete'):
            demo_schema.rollback_step_rows(None, inner)
    assert demo_schema._supported(84) and demo_schema._previous(84) == v81

    # _complete accepts exact 81->84 (from_version=81) with empty cj_v4_revoked_root and refuses
    # missing/wrong from_version, intermediate targets, non-empty/missing cj_v4_revoked_root,
    # rogue keys, or regressed original fences.
    written = {}
    monkeypatch.setattr(demo_schema.checkpoint, 'atomic', lambda path, value: written.__setitem__(path, value))
    marker = tmp_path / 'demo-schema84.json'
    intent = dict(state='INTENT', lineage='lin-1', original_fences=base4, from_version=81)
    good_manifest = dict(schema=v84, lineage='lin-1', dump_sha256='d' * 64, fences=base5)
    demo_schema._complete(marker, good_manifest, intent)
    assert written[marker]['state'] == 'COMPLETE'
    assert written[marker]['from_version'] == 81

    for bad_intent in (
        {k: v for k, v in intent.items() if k != 'from_version'},  # missing from_version=81
        dict(intent, from_version=None),
        dict(intent, from_version=80),
        dict(intent, from_version=82),
        dict(intent, from_version=83),
    ):
        with pytest.raises(ValueError, match='Demo upgrade chain origin mismatch'):
            demo_schema._complete(marker, good_manifest, bad_intent)

    for inner_versions in (v82, v83):
        with pytest.raises(ValueError, match='Demo upgrade target inside chain'):
            demo_schema._complete(
                tmp_path / f'demo-schema{inner_versions[-1]}.json',
                dict(good_manifest, schema=inner_versions),
                dict(state='INTENT', lineage='lin-1', original_fences=base4),
            )

    for bad_fences in (
        base4,  # missing new cj_v4_revoked_root key after crossing 0083
        {**base4, 'cj_v4_revoked_root': ['c' * 64 + ':' + 'e' * 64]},  # non-empty new fence on additive upgrade
        {**base5, 'rogue_fence': []},  # unexpected extra key
        {**base5, 'cj_account_fence': []},  # regressed original fence
    ):
        with pytest.raises(ValueError, match='Demo upgrade fence state changed'):
            demo_schema._complete(
                marker,
                dict(good_manifest, fences=bad_fences),
                intent,
                prior_versions=v81,
                target_versions=v84,
            )

    # daily_base under 84:81 chain: accepts 81->84 (from_version=81, base4->base5 with empty cj_v4_revoked_root).
    control = tmp_path / 'control'
    backups = tmp_path / 'backups'
    monkeypatch.setattr(demo_schema, 'local_database_target', lambda: True)
    monkeypatch.setattr(demo_schema.checkpoint, 'versions', lambda: v84)
    marker84 = dict(state='COMPLETE', lineage='lin-1', dump_sha256='d' * 64, from_version=81)
    signed = {
        backups / 'previous' / 'manifest.json': dict(schema=v81, lineage='lin-1', fences=base4),
        backups / 'demo-schema84' / 'manifest.json': dict(schema=v84, lineage='lin-1', dump_sha256='d' * 64, fences=base5),
        control / 'demo-schema84.json': marker84,
    }
    monkeypatch.setattr(demo_schema.checkpoint, 'verified', signed.__getitem__)
    assert demo_schema.daily_base(control, backups, 'previous') == backups / 'demo-schema84'

    # Refuses missing or wrong from_version on demo-schema84.json.
    for bad_marker in (
        {k: v for k, v in marker84.items() if k != 'from_version'},
        dict(marker84, from_version=None),
        dict(marker84, from_version=80),
        dict(marker84, from_version=82),
        dict(marker84, from_version=83),
    ):
        signed[control / 'demo-schema84.json'] = bad_marker
        with pytest.raises(ValueError, match='original signed Demo backup base required'):
            demo_schema.daily_base(control, backups, 'previous')
    signed[control / 'demo-schema84.json'] = marker84

    # Refuses missing/non-empty cj_v4_revoked_root, rogue key, dropped base fence key, or regressed prior fence.
    for bad_fences in (
        base4,  # missing cj_v4_revoked_root when crossing 81->84
        {**base4, 'cj_v4_revoked_root': ['c' * 64 + ':' + 'e' * 64]},  # non-empty new fence on 81->84 chain upgrade
        {**base5, 'extra': []},  # rogue extra key
        {k: v for k, v in base5.items() if k != 'cj_run_payload_erasure'},  # dropped base fence key
        {**base5, 'cj_account_fence': []},  # regressed prior fence
    ):
        signed[backups / 'demo-schema84' / 'manifest.json'] = dict(
            schema=v84, lineage='lin-1', dump_sha256='d' * 64, fences=bad_fences
        )
        with pytest.raises(ValueError, match='original signed Demo backup base required'):
            demo_schema.daily_base(control, backups, 'previous')
    signed[backups / 'demo-schema84' / 'manifest.json'] = dict(
        schema=v84, lineage='lin-1', dump_sha256='d' * 64, fences=base5
    )

    # 82 and 83 can never be daily_base targets (neither via forged anchor nor same-schema match) or priors.
    for inner, v_inner, f_inner in ((82, v82, base4), (83, v83, base5)):
        monkeypatch.setattr(demo_schema.checkpoint, 'versions', lambda v=v_inner: v)
        signed[backups / 'previous' / 'manifest.json'] = dict(schema=v81, lineage='lin-1', fences=base4)
        signed[backups / f'demo-schema{inner}' / 'manifest.json'] = dict(
            schema=v_inner, lineage='lin-1', dump_sha256='e' * 64, fences=f_inner
        )
        signed[control / f'demo-schema{inner}.json'] = dict(
            state='COMPLETE', lineage='lin-1', dump_sha256='e' * 64
        )
        with pytest.raises(ValueError, match='original signed Demo backup base required'):
            demo_schema.daily_base(control, backups, 'previous')
        signed[backups / 'previous' / 'manifest.json'] = dict(schema=v_inner, lineage='lin-1', fences=f_inner)
        with pytest.raises(ValueError, match='original signed Demo backup base required'):
            demo_schema.daily_base(control, backups, 'previous')
        # Nor as prior for 84.
        monkeypatch.setattr(demo_schema.checkpoint, 'versions', lambda: v84)
        with pytest.raises(ValueError, match='original signed Demo backup base required'):
            demo_schema.daily_base(control, backups, 'previous')

    # daily_base on post-chain 84->85 accepts exact 5-key continuity and refuses extra key or missing cj_v4_revoked_root in prior.
    monkeypatch.setattr(demo_schema.checkpoint, 'versions', lambda: v85)
    signed[backups / 'previous' / 'manifest.json'] = dict(schema=v84, lineage='lin-1', fences=base5)
    signed[backups / 'demo-schema85' / 'manifest.json'] = dict(schema=v85, lineage='lin-1', dump_sha256='f' * 64, fences=base5)
    signed[control / 'demo-schema85.json'] = dict(state='COMPLETE', lineage='lin-1', dump_sha256='f' * 64)
    assert demo_schema.daily_base(control, backups, 'previous') == backups / 'demo-schema85'

    signed[backups / 'previous' / 'manifest.json'] = dict(schema=v84, lineage='lin-1', fences=base4)
    with pytest.raises(ValueError, match='original signed Demo backup base required'):
        demo_schema.daily_base(control, backups, 'previous')
    signed[backups / 'previous' / 'manifest.json'] = dict(schema=v84, lineage='lin-1', fences=base5)
    signed[backups / 'demo-schema85' / 'manifest.json'] = dict(
        schema=v85, lineage='lin-1', dump_sha256='f' * 64, fences={**base5, 'extra': []}
    )
    with pytest.raises(ValueError, match='original signed Demo backup base required'):
        demo_schema.daily_base(control, backups, 'previous')
