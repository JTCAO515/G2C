"""#3029, 12-11: the recovery tool on the real Hong Kong shape. The five stuck erasures were made on S20 (d3258b21),
before S21's 12-09 19:51Z cutover: their stored registry is S20's text (ba8f35b1) and their stored inventory is S20's
Hong Kong cleanup inventory, without business/signin-staff-audit (#1883, d26f2a7e3). The dry run of 12-11 refused all
five on that inventory (registry_inventory_or_versions_differ); erasure_recover_pg.py made its operations with S21's
text and the current inventory, so it could not see this.

scripts/pg_suites.py memory_erasure_recover_s20, on its own fresh restricted PG. The same five accounts and stuck
deletions as erasure_recover_pg.py (its helpers), made with S20's registry file and inventory; then the tool runs with
S24's (the pinned image's):

  the stored rows: S20 registry sha256, S20 inventory, not blocked, business/message in_progress without a result
  refusal: an image inventory without business/signin-staff-audit (registry_gaps), every key table unchanged
  dry run (READ ONLY connections): READY, registry_groups {ba8f35b1...: 5}, the reviewed S20 difference reported
  execute: done; 8 steps confirmed for all five; item, manifest and the counted rows gone as the dry run counted;
  registry_bytes and blocked unchanged; a last dry run has no candidate left
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import psycopg
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
import erasure_recover_pg as base  # noqa: E402
from cj_cleanup.registry import freeze_controls  # noqa: E402
from cj_memory_withdrawal.erasure_service import ORDER  # noqa: E402
from deploy.hk import memory_erasure_recover_tool as tool  # noqa: E402

ADDED = 'business/signin-staff-audit'


def exercise(root, path):
    w = base.build(root, path)
    s20 = (Path(__file__).parent / 'fixtures/s20-storage-registry.json').read_bytes()
    assert sha256(s20).hexdigest() == tool.S20_REGISTRY_SHA256
    w.s20_path = root / 's20-registry.json'
    w.s20_path.write_bytes(s20)
    s20_inventory = tuple(sorted(tool._leaves(tool._document(s20))))
    assert set(w.inventory) - set(s20_inventory) == {ADDED} and set(s20_inventory) < set(w.inventory)
    assert not freeze_controls(s20, s20_inventory, versions=base.VERSIONS).gaps

    with TestClient(base.erasure_app(w, w.s20_path, s20_inventory)) as client:
        for who in base.ACTORS:
            base.stuck(w, client, who, 'diet.spicy', 'delete-' + who)
    rows = base.operations(w)
    assert len(rows) == 5 and all(sha256(bytes(r[3])).hexdigest() == tool.S20_REGISTRY_SHA256 and r[4] is False
                                  for r in rows)
    with psycopg.connect(**w.config) as conn:
        stored = conn.execute("SELECT inventory FROM cj_cleanup_operation WHERE purpose='memory'").fetchall()
    assert all(set(r[0]) == set(s20_inventory) and ADDED not in r[0] for r in stored), stored
    for subject, operation_id, *_ in rows:
        assert base.steps(w, subject, operation_id) == ({'business/message': 'in_progress'}, set())
    before_ops = {(r[0], r[1]): (sha256(bytes(r[3])).hexdigest(), r[4]) for r in rows}
    whitelist = sorted(tool.digest_of(r[1]) for r in rows)
    scopes = {tool.label(r[1]): json.loads(bytes(r[2]))['business/message']['domain_scope'] for r in rows}
    print('PASS five erasures stuck as on 12-09 with the S20 registry text and the S20 inventory (no signin-staff-audit)')

    # An image whose inventory still lacks the added leaf has a gap: refused, nothing changes.
    gapped = freeze_controls(w.current_path.read_bytes(), s20_inventory, versions=base.VERSIONS)
    assert gapped.gaps == (ADDED,)
    base.refused(w, base.execute(whitelist), 'registry_gaps', current=gapped)
    print('PASS an image inventory without signin-staff-audit: registry_gaps, every key table unchanged')

    snapshot = base.digest(w.config)
    code, dry = base.recover(w, dict(mode='dry-run', whitelist=whitelist, image=base.IMAGE),
                             runtime_type=base.ReadOnlyRuntime)
    assert base.digest(w.config) == snapshot
    assert code == 0 and dry['conclusion'] == 'READY' and dry['whitelist_relation'] == 'ok', dry
    assert dry['candidates'] == 5 and dry['first_run'] is True
    assert dry['registry_groups'] == {tool.S20_REGISTRY_SHA256[:16]: 5}
    for entry in dry['operations']:
        assert entry['refusals'] == [] and not entry['equals_s21'] and not entry['equals_current'], entry
        assert entry['allowed_difference'] and entry['difference'] == {
            'business/message': ['objects', 'sensitive_fields'],
            'business/signin-identities': ['cleanup_hook', 'objects', 'principal_binding', 'restore_fence',
                                           'retention', 'sensitive_fields', 'source'],
            'business/trip-authoritative': ['objects', 'sensitive_fields'],
            'checkpoints/run': ['retention_details', 'sensitive_fields']}, entry
        assert entry['added_targets'] == [ADDED] and entry['outside_keys'] == ['public_stores', 'staff_stores']
        assert entry['message_results'] == 0 and entry['read_plan'] == 'ok' and entry['item'] == 'withdrawn'
    planned = {e['label']: e['counts'] for e in dry['operations']}
    states_before = {label: base.scope_state(w, scope) for label, scope in scopes.items()}
    print('PASS dry run READ ONLY: READY, registry_groups S20 x5, the reviewed S20 difference (signin-identities and '
          'checkpoints/run keys, added signin-staff-audit, staff_stores/public_stores)')

    code, value = base.recover(w, base.execute(whitelist))
    assert (code, value['result']) == (0, tool.RESULT_DONE), value
    base.assert_counted({e['label']: e for e in value['operations']}, planned)
    assert len(value['operations']) == 5
    rows_after = base.operations(w)
    assert {(r[0], r[1]): (sha256(bytes(r[3])).hexdigest(), r[4]) for r in rows_after} == before_ops
    for subject, operation_id, plan, *_ in rows_after:
        assert plan is None
        assert base.steps(w, subject, operation_id) == ({t: 'confirmed' for t in ORDER}, set(ORDER))
    for label, scope in scopes.items():
        now, before, count = base.scope_state(w, scope), states_before[label], planned[label]
        assert now['manifests'] == 0 and now['items'] == before['items'] - 1
        authority = count['business/memory-authoritative']
        base.assert_authority_changes(before, now, authority)
        assert before['sources'] - now['sources'] == authority['cj_memory_source']
        assert before['operations'] - now['operations'] == authority['cj_memory_operation']
        derived = count['memory-derived']
        assert before['origins'] - now['origins'] == derived['cj_memory_history_origin']
        assert before['history_jobs'] - now['history_jobs'] == derived['cj_memory_history_job']
        inputs = count['checkpoints/run']['inputs']
        for table, column in base.INPUTS:
            assert before[table + '.' + column] - now[table + '.' + column] == inputs.get(table + ':erase', 0), label
        assert sum(inputs.values()) > 0, label
    code, after = base.recover(w, dict(mode='dry-run', whitelist=whitelist))
    assert code == 0 and after['candidates'] == 0 and all(e['complete'] for e in after['operations'])
    print('PASS execute on the S24 image: 5 S20 erasures finished, 8 steps confirmed each, item/manifest/sources and '
          'related inputs gone as the dry run counted, registry_bytes/blocked unchanged, no candidate left')


if __name__ == '__main__':
    with patch.dict(os.environ, {'CJ_ENV': 'local'}), tempfile.TemporaryDirectory(prefix='erasure-recover-s20-') as folder:
        exercise(Path(folder), Path(os.environ['CJ_E2E_CONNINFO']))
    print('PASS #3029 memory erasure recovery tool on the S20 Hong Kong shape')
