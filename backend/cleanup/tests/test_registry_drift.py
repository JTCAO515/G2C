"""Closed account registry exceptions, including the PR pairing guard (#3051)."""
import json
import os
from pathlib import Path
import subprocess

import pytest

from cj_cleanup.control_records import STORE
from cj_cleanup.core import encode
from cj_cleanup.registry import freeze, freeze_controls, VERSIONS
from cj_cleanup.registry_drift import _semantic_document, compatible, DESCRIPTIVE_LEAF_KEYS, DESCRIPTIVE_TOP_KEYS

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = 'backend/storage-registry.json'
POLICY = 'backend/cleanup/cj_cleanup/registry_drift.py'
INVENTORY = ('business/test',)
LEAF = dict(id='test', objects=['before'], cleanup_protocol='CLEANUP@1.0')
DOCUMENT = dict(version='original', stores=[dict(id='business', objects=[LEAF])])
ORIGINAL = freeze(encode(DOCUMENT), INVENTORY)


def changed_leaf(**updates):
    return freeze(encode(dict(DOCUMENT, stores=[dict(id='business', objects=[dict(LEAF, **updates)])])), INVENTORY)


def test_only_descriptions_on_actual_leaves_and_top_level():
    assert DESCRIPTIVE_LEAF_KEYS == {'sensitive_fields', 'retention', 'retention_details',
                                     'retention_category', 'owner_line'}
    assert DESCRIPTIVE_TOP_KEYS == {'version', 'evidence_tree', 'candidate_sources', 'production_activation'}
    for key in DESCRIPTIVE_LEAF_KEYS:
        changed = changed_leaf(**{key: 'new'})
        assert compatible(ORIGINAL, changed) and compatible(changed, ORIGINAL)
        parent = dict(DOCUMENT['stores'][0], **{key: 'new'})
        assert not compatible(ORIGINAL, freeze(encode(dict(DOCUMENT, stores=[parent])), INVENTORY))
    for key in DESCRIPTIVE_TOP_KEYS:
        assert compatible(ORIGINAL, freeze(encode(dict(DOCUMENT, **{key: 'new'})), INVENTORY))
        assert not compatible(ORIGINAL, changed_leaf(**{key: 'new'}))
    assert compatible(ORIGINAL, freeze(json.dumps(DOCUMENT, indent=2).encode(), INVENTORY))


@pytest.mark.parametrize('key', [
    'objects', 'cleanup_hook', 'cleanup_protocol', 'restore_fence', 'principal_binding', 'status', 'source',
    'memory_cleanup_contract', 'background_contract', 'device_versions', 'decision_scope',
    'candidate_sql_registration', 'travel_context_local', 'read_consumer', 'read_consumers',
    'feasibility_current_candidate', 'service_template', 'slot_template', 'finalization_protocol', 'unknown',
])
def test_semantic_leaf_changes_refused(key):
    value = ['after'] if key == 'objects' else 'CLEANUP@1.1' if key == 'cleanup_protocol' else 'changed'
    assert key not in DESCRIPTIVE_LEAF_KEYS
    assert not compatible(ORIGINAL, changed_leaf(retention='new', **{key: value}))


def test_no_changes_to_inventory_controls_structure_or_json_types():
    extended = encode(dict(DOCUMENT, stores=[*DOCUMENT['stores'], dict(id='later')]))
    changes = [freeze(extended, INVENTORY), freeze(extended, (*INVENTORY, 'later')),
               freeze(ORIGINAL.raw, ('other',)), freeze(ORIGINAL.raw, INVENTORY, versions=VERSIONS)]
    for key in ('public_stores', 'staff_stores', 'unknown'):
        changes.append(freeze(encode(dict(DOCUMENT, **{key: []})), INVENTORY))
    for changed in changes:
        assert not compatible(ORIGINAL, changed) and not compatible(changed, ORIGINAL)
    assert not compatible(changed_leaf(role=True), changed_leaf(role=1))
    assert not compatible(changed_leaf(role={'retention': 'one'}), changed_leaf(role={'retention': 'two'}))
    control = next(node for node in json.loads((ROOT / REGISTRY).read_bytes())['stores'] if node['id'] == STORE)
    doc = dict(DOCUMENT, stores=[*DOCUMENT['stores'], control])
    original = freeze_controls(encode(doc), INVENTORY)
    control['objects'][0]['retention'] = 'changed'
    assert not compatible(original, freeze_controls(encode(doc), INVENTORY))


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def historical_manifest(ref):
    # Use each revision's own complete tree to measure document drift alone.
    # Independent host inventory gaps remain a separate runtime refusal.
    raw = git('show', f'{ref}:{REGISTRY}')
    controls = any(s['id'] == STORE for s in json.loads(raw)['stores'])
    load = freeze_controls if controls else freeze
    probe = load(raw, ('probe',), versions=VERSIONS)
    return load(raw, tuple(e.registry_id for e in probe.entries), versions=VERSIONS)


def check_pair(paths):
    if REGISTRY in paths and POLICY in paths:
        raise AssertionError('Account registry and its drift policy must be reviewed in separate PRs')


def test_pair_guard():
    check_pair({REGISTRY})
    check_pair({POLICY})
    with pytest.raises(AssertionError, match='separate PRs'):
        check_pair({REGISTRY, POLICY})


def semantic_changes(before, after):
    """Report paths and keys, never registry values. Preserve array order in the decision."""
    def fields(raw):
        rows = {}
        def collect(node, target, children):
            for key, value in node.items():
                if key == children and value and isinstance(value[0], dict):
                    rows[target, key] = [child['id'] for child in value]
                    for child in value:
                        collect(child, target + '/' + child['id'], 'objects')
                else:
                    rows[target, key] = value
        collect(_semantic_document(raw), '', 'stores')
        return rows

    old, new = fields(before.raw), fields(after.raw)
    return sorted((old.keys() ^ new.keys()) | {k for k in old.keys() & new.keys() if old[k] != new[k]})


def test_report_only_semantic_paths():
    assert semantic_changes(ORIGINAL, changed_leaf(retention='description', principal_binding='other')) == [
        ('/business/test', 'principal_binding')]


def test_pull_request_drift(capsys):
    if os.environ.get('GITHUB_EVENT_NAME') != 'pull_request':
        return
    pr = json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_bytes())['pull_request']
    base, head = pr['base']['sha'], pr['head']['sha']
    paths = git('diff', '--no-renames', '--name-only', '-z', f'{base}...{head}').decode().split('\0')
    check_pair(paths)
    if REGISTRY in paths:
        before, after = historical_manifest(base), historical_manifest('HEAD')
        with capsys.disabled():
            print('Account registry compatible (document only):', compatible(before, after),
                  'changed target/key:', json.dumps(semantic_changes(before, after)), flush=True)


def test_reviewed_history():
    assert compatible(historical_manifest('64d6a23a0'), historical_manifest('a9451bcd0'))
    revisions = git('log', '--first-parent', '--format=%H', '-40', '16923d5624503bca409999ebad447a46d6509447',
                    '--', REGISTRY).decode().splitlines()
    assert len(revisions) == 40
    manifests = [historical_manifest(ref) for ref in revisions]
    assert [ref[:9] for ref, after, before in zip(revisions, manifests, manifests[1:])
            if compatible(before, after)] == ['97413ae4b', 'f8ff9f40f', '18cab8daf', 'eb4ca7bb4', '22c11a3c1']


def test_contract_table_matches_policy():
    """#3031: the reviewed key table in the contract and the code tables change together.

    With test_pair_guard, this keeps a widened table out of any PR that changes the registry.
    """
    text = (ROOT / 'contracts/cleanup/ACCOUNT-REGISTRY-DRIFT-V1.md').read_text()
    section = text.split('## Closed comparison', 1)[1].split('\n### ', 1)[0]
    rows = [line for line in section.splitlines() if line.startswith('| ') and '`' in line]
    assert len(rows) == 2

    def keys(row):
        return frozenset(row.split('|')[2].replace('`', '').replace(' ', '').split(','))

    assert rows[0].startswith('| Document root') and keys(rows[0]) == DESCRIPTIVE_TOP_KEYS
    assert rows[1].startswith('| Ordinary target leaf') and keys(rows[1]) == DESCRIPTIVE_LEAF_KEYS
