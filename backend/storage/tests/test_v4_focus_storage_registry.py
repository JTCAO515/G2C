"""Offline integrity tests for Build 109 Phase 1-A v4 Focus-First migrations and storage registry."""
from hashlib import sha256
import json
from pathlib import Path
import re

from cj_cleanup.registry import freeze_controls
from cj_strict_json import reject_duplicates

ROOT = Path(__file__).resolve().parents[3]
MANIFEST_PATH = ROOT / 'backend/migrations/manifest.json'
REGISTRY_PATH = ROOT / 'backend/storage-registry.json'

V4_ACCOUNT_TABLES = (
    'cj_dialogue_episode',
    'cj_focus_frame',
    'cj_decision_slot',
    'cj_turn_binding',
    'cj_turn_event',
    'cj_v4_payload_registry',
    'cj_v4_revoked_root',
)


def test_manifest_registers_three_staged_v4_migrations_with_exact_hashes():
    manifest = json.loads(MANIFEST_PATH.read_text(encoding='utf-8'))
    by_version = {m['version']: m for m in manifest['migrations']}
    expected = {
        82: ('v4_focus_tables_rls', 'backend/migrations/0082_v4_focus_tables_rls.sql',
             'backend/migrations/down/0082_v4_focus_tables_rls.down.sql'),
        83: ('v4_focus_provenance_cleanup', 'backend/migrations/0083_v4_focus_provenance_cleanup.sql',
             'backend/migrations/down/0083_v4_focus_provenance_cleanup.down.sql'),
        84: ('v4_focus_pins_and_registry', 'backend/migrations/0084_v4_focus_pins_and_registry.sql',
             'backend/migrations/down/0084_v4_focus_pins_and_registry.down.sql'),
    }
    for ver, (name, up_path, down_path) in expected.items():
        entry = by_version[ver]
        assert entry['name'] == name
        assert entry['file'] == up_path
        assert entry['down'] == down_path
        assert entry['sha256'] == sha256((ROOT / up_path).read_bytes()).hexdigest()
        assert entry['down_sha256'] == sha256((ROOT / down_path).read_bytes()).hexdigest()


def test_v4_sql_enforces_strict_search_path_and_no_security_definer():
    for rel in (
        'backend/migrations/0082_v4_focus_tables_rls.sql',
        'backend/migrations/0083_v4_focus_provenance_cleanup.sql',
        'backend/migrations/0084_v4_focus_pins_and_registry.sql',
    ):
        sql = (ROOT / rel).read_text(encoding='utf-8')
        code_only = re.sub(r'--[^\n]*', '', sql)
        assert 'SECURITY DEFINER' not in code_only.upper(), rel
        created_fns = re.findall(r'(?is)\bCREATE\s+FUNCTION\s+public\.([a-z0-9_]+)\s*\(', code_only)
        assert created_fns, rel
        search_paths = re.findall(r"(?is)SECURITY\s+INVOKER\s+SET\s+search_path\s*=\s*''", code_only)
        assert len(search_paths) == len(created_fns), (rel, created_fns, len(search_paths))


def test_storage_registry_registers_all_v4_tables_and_freezes_without_gaps():
    raw = REGISTRY_PATH.read_bytes()
    doc = json.loads(raw.decode('utf-8'), object_pairs_hook=reject_duplicates(ValueError, 'duplicate key'))
    assert doc['version'] == '1.33.0'

    business = next(s for s in doc['stores'] if s['id'] == 'business')
    trip_auth = next(o for o in business['objects'] if o['id'] == 'trip-authoritative')
    for tbl in V4_ACCOUNT_TABLES:
        assert tbl in trip_auth['objects'], tbl
    assert 'cj_v4_cleanup_erase_roots' in trip_auth['cleanup_hook']
    assert 'cj_v4_cleanup_purge_account' in trip_auth['cleanup_hook']
    assert 'cj_v4_restore_fence_ready' in trip_auth['restore_fence']

    public_pin = next(o for o in doc['public_stores'] if o['id'] == 'v4-restore-fence-pin')
    assert public_pin['objects'] == ['cj_v4_restore_fence_pin']

    # Freeze with the exact leaf inventory: zero gaps.
    leaves = []
    for store in doc['stores']:
        if store['id'] == 'cleanup-control':
            continue
        children = [c for c in store.get('objects', []) if isinstance(c, dict)]
        if children:
            leaves.extend(f"{store['id']}/{c['id']}" for c in children)
        else:
            leaves.append(store['id'])
    frozen = freeze_controls(raw, tuple(sorted(leaves)), versions=('CLEANUP@1.0', 'CLEANUP@1.1'))
    assert frozen.gaps == (), frozen.gaps
