"""The 63 -> 67 chain (coordinator 12-08, option b): deploy/hk/schema_chain.py, the demo_schema entry points, and the
step-21 release program and gate. The real PostgreSQL rehearsal (63 -> 67 success, a database not at 63 refused,
a failure in the middle of the chain resumed, 67 -> 63 downs and their refusals) is scripts/hk_demo_local_check.py.
Nothing here reaches Hong Kong."""
import ast
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from deploy.hk import demo_schema, schema_chain

ROOT = Path(__file__).resolve().parents[2]
PROGRAM_PATH = ROOT / 'deploy/release-tools/step-release-program.py'
PROGRAM = PROGRAM_PATH.read_text()
GATE = (ROOT / 'deploy/release-tools/step-gate.sh').read_text()


def constant(name):
    [value] = [n.value for n in ast.parse(PROGRAM).body if isinstance(n, ast.Assign)
               and [t.id for t in n.targets if isinstance(t, ast.Name)] == [name]]
    return value


def program_module():
    namespace = {'__name__': 'step_release_program', '__file__': str(PROGRAM_PATH)}
    exec(compile(PROGRAM, str(PROGRAM_PATH), 'exec'), namespace)
    return namespace


def test_chain_table():
    # 70: 67 added by S24 (coordinator 1363), widened to 71: 67 when 0071 joined S24 (coordinator 12-15, stop 6)
    assert schema_chain.CHAIN_FROM == {59: 55, 67: 63, 71: 67} and schema_chain.FIRST_SINGLE == 60
    assert [v for v in range(50, 73) if schema_chain.inside_chain(v)] == [56, 57, 58, 64, 65, 66, 68, 69, 70]
    assert schema_chain.signed_anchors(63) == [60, 61, 62, 63]
    assert schema_chain.signed_anchors(67) == [60, 61, 62, 63, 67]
    for inner in (64, 65, 66, 68, 69):
        with pytest.raises(ValueError, match=f'HK schema{inner} cutover incomplete'):
            schema_chain.signed_anchors(inner)
    assert schema_chain.prior_anchors(63) == [59, 60, 61, 62]
    assert schema_chain.prior_anchors(67) == [59, 60, 61, 62, 63]
    assert schema_chain.prior_anchors(71) == [59, 60, 61, 62, 63, 67]
    assert schema_chain.chain_versions(63) == [63]
    assert schema_chain.chain_versions(67) == [64, 65, 66, 67]
    assert schema_chain.chain_versions(71) == [68, 69, 70, 71]


def test_demo_schema_entry_points_follow_the_chain():
    assert demo_schema.CHAIN_FROM is schema_chain.CHAIN_FROM
    assert [t for t in range(60, 72) if demo_schema._supported(t)] == [60, 61, 62, 63, 67, 71]
    assert demo_schema._previous(67) == list(range(1, 64)) and demo_schema._previous(63) == list(range(1, 63))
    for inner in (64, 65, 66):
        for command in (['--target', str(inner)], ['--check-rollback', str(inner)], [f'--resume-schema{inner}']):
            assert demo_schema.single_command(command) is None, command
    assert demo_schema.single_command(['--target', '67']) == ('target', 67)
    assert demo_schema.single_command(['--check-rollback', '67']) == ('check-rollback', 67)
    assert demo_schema.single_command(['--resume-schema67']) == ('resume-schema', 67)


def test_check_rollback_67_lists_every_chain_migration_newest_first(monkeypatch):
    seen = []
    monkeypatch.setattr(demo_schema, 'rollback_rows', lambda db, version: seen.append(version) or {})
    assert list(demo_schema.rollback_step_rows(None, 67)) == [67, 66, 65, 64] and seen == [67, 66, 65, 64]
    seen.clear()
    assert list(demo_schema.rollback_step_rows(None, 63)) == [63] and seen == [63]
    # each down drops its own table; 0067 drops none (its own guard refuses staff write rows)
    assert [demo_schema.rollback_tables(v) for v in (64, 65, 66, 67)] == [
        ('cj_roadbook_place_cache',), ('cj_signin_password',), ('cj_signin_staff_audit',), ()]


def test_the_67_chain_forces_cj_signin_admin_nologin(monkeypatch):
    seen = []
    monkeypatch.setattr(demo_schema, '_gated_role_nologin', lambda db, role, **kw: seen.append((role, kw['apply'])))
    demo_schema._login_gated_roles_nologin(None, 67, applying=True, control=None, lineage='L')
    # 0066 is inside the chain: its role is forced NOLOGIN; 0063's role is only checked
    assert seen == [('cj_signin_admin', True), ('cj_signin_worker', False)]


def test_release_program_keeps_the_step_invariants():
    """Was test_release_program_is_the_63_to_67_chain (S21); its chain-specific half moved to
    test_release_program_is_the_67_to_70_chain (coordinator 1363), now test_release_program_is_the_67_to_71_chain. What any step program must keep stays here."""
    module = program_module()
    qualify = module['QUALIFY']
    assert 'demo_schema.rollback_step_rows(db,%d)' % module['TARGET'] in qualify
    assert 'demo_schema.rollback_rows(' not in qualify
    # the rehearsal runs EXPECT and QUALIFY verbatim (resume path and one direct upgrade), and the program accepts
    # nothing but QUALIFY's marker
    rehearsal = (ROOT / 'scripts/hk_demo_local_check.py').read_text()
    assert rehearsal.count("run_step_program(step['EXPECT'],control))==step['EXPECTED']") == 2
    assert "run_step_program(step['QUALIFY'],control)==marker" in rehearsal and 'direct=True' in rehearsal
    assert "QUALIFY).decode().splitlines()!=['SCHEMA%d_QUALIFIED'%TARGET]" in PROGRAM
    assert 'content_b' not in PROGRAM


def gate(tmp_path, contains):
    path = tmp_path / 'gate.json'
    path.write_text(json.dumps(dict(source='a' * 40, previous_source='b' * 40, previous_operator_source='c' * 40,
                                    source_contains=contains)))
    return str(path)


def test_in_image_programs_refuse_python_without_asserts():
    module = program_module()
    for program in ('QUALIFY', 'EXPECT'):
        assert module[program].startswith(module['PREFIX'])
    done = subprocess.run([sys.executable, '-O', '-c', module['PREFIX']], capture_output=True, text=True)
    assert done.returncode == 1 and 'step program checks need python without -O' in done.stderr


@pytest.mark.parametrize('image', ['abc', 'sha256:' + 'g' * 64, 'sha256:' + 'A' * 64, 'sha256:' + 'a' * 63,
                                   'sha256:' + 'a' * 63 + ' ', 'sha256:' + 'a' * 65])
def test_step_ledger_refuses_anything_but_a_sha256_image_id(image):
    done = subprocess.run(['sh', str(ROOT / 'deploy/release-tools/step-ledger.sh'), image], capture_output=True, text=True)
    assert done.returncode == 2 and done.stderr == 'sha256 image id required\n'


def test_preflight_finds_every_name_qualify_calls_in_the_new_operator(monkeypatch):
    module = program_module()
    names = module['QUALIFY_NAMES']
    assert ('demo_schema', 'require_signin_email_match') in names and ('schema_chain', 'signed_anchors') in names
    assert {n[1] for n in names} >= {'rollback_step_rows', 'require_login_gated_roles', 'CHAIN_FROM'}
    namespace = {}
    printed = []
    monkeypatch.setattr('builtins.print', printed.append)
    exec(module['QUALIFY_NAMES_PROGRAM'], namespace)
    assert printed == [[]]
    # an operator built before the rename lacks the public name: refused before anything stops
    monkeypatch.delattr(demo_schema, 'require_signin_email_match')
    printed.clear()
    exec(module['QUALIFY_NAMES_PROGRAM'], {})
    assert printed == [[('demo_schema', 'require_signin_email_match')]]


# --- S24: the 67 -> 71 chain (0068 #2723, 0069 #2722, 0070 #2802, 0071 #3278 on a host at 67) ---------------------
# Was the 67 -> 70 chain; every 70 assertion below became its 71 counterpart when 0071 joined the S24 source
# (coordinator 12-15: replace, never drop; stop 6 approved).

S24_TABLES = ('cj_journey', 'cj_journey_wish', 'cj_trip_ops_proposal', 'cj_trip_ops_basis', 'cj_lio_turn_trace',
              'cj_lio_chat_review_consent')


def test_the_71_chain_from_67():
    assert schema_chain.CHAIN_FROM[71] == 67 and schema_chain.CHAIN_FROM[67] == 63 and 68 not in schema_chain.CHAIN_FROM
    assert 70 not in schema_chain.CHAIN_FROM
    assert schema_chain.inside_chain(68) and schema_chain.inside_chain(69) and schema_chain.inside_chain(70)
    assert not any(schema_chain.inside_chain(v) for v in (63, 67, 71, 72))
    assert schema_chain.signed_anchors(71) == [60, 61, 62, 63, 67, 71]
    assert schema_chain.signed_anchors(72) == [60, 61, 62, 63, 67, 71, 72]
    for inner in (68, 69, 70):
        with pytest.raises(ValueError, match=f'HK schema{inner} cutover incomplete'):
            schema_chain.signed_anchors(inner)
    assert schema_chain.prior_anchors(71) == [59, 60, 61, 62, 63, 67]
    assert schema_chain.prior_anchors(72) == [59, 60, 61, 62, 63, 67, 71]
    assert schema_chain.chain_versions(71) == [68, 69, 70, 71]
    assert schema_chain.chain_versions(67) == [64, 65, 66, 67]
    assert schema_chain.chain_versions(72) == [72]


def test_demo_schema_entry_points_follow_the_71_chain():
    assert demo_schema._supported(71) and not any(demo_schema._supported(v) for v in (68, 69, 70))
    assert demo_schema._previous(71) == list(range(1, 68))
    for inner in (68, 69, 70):
        for command in (['--target', str(inner)], ['--check-rollback', str(inner)], [f'--resume-schema{inner}']):
            assert demo_schema.single_command(command) is None, command
    assert demo_schema.single_command(['--target', '71']) == ('target', 71)
    assert demo_schema.single_command(['--check-rollback', '71']) == ('check-rollback', 71)
    assert demo_schema.single_command(['--resume-schema71']) == ('resume-schema', 71)


def test_check_rollback_71_lists_0071_0070_0069_0068(monkeypatch):
    # each down drops only its own new tables (0068: four, FK order; 0071: its four)
    assert [demo_schema.rollback_tables(v) for v in (68, 69, 70, 71)] == [
        ('cj_trip_ops_basis', 'cj_trip_ops_proposal', 'cj_journey_wish', 'cj_journey'), ('cj_lio_turn_trace',),
        ('cj_lio_chat_review_consent',),
        ('cj_memory_item_span', 'cj_memory_consent_event', 'cj_memory_deletion_record', 'cj_memory_erasure_pre0071')]
    seen = []
    monkeypatch.setattr(demo_schema, 'rollback_rows', lambda db, version: seen.append(version) or {})
    assert list(demo_schema.rollback_step_rows(None, 71)) == [71, 70, 69, 68] and seen == [71, 70, 69, 68]


def test_check_rollback_71_reads_the_rows_0071_down_refuses():
    """New: 0071's down refuses new-format memory rows and card origins outside the tables it drops; the read-only
    check counts the same conditions first (the 0071 down text is the reference)."""
    retained = dict(demo_schema.ROLLBACK_RETAINED[71])
    assert set(retained) == {'cj_memory_item[new format]', 'cj_memory_history_origin[card]'}
    down = (ROOT / 'backend/migrations/down/0071_memory_model.down.sql').read_text()
    for condition in ('command_schema IS NOT NULL', "status NOT IN ('active','candidate','disabled','withdrawn')",
                      "context_kind NOT IN ('legacy','travel')", 'reviewed_at IS NOT NULL', 'state_changed_at IS NOT NULL',
                      'superseded_by_sha256 IS NOT NULL'):
        assert condition in down and condition in retained['cj_memory_item[new format]'], condition
    assert "origin_kind<>'job'" in down and "origin_kind<>'job'" in retained['cj_memory_history_origin[card]']
    assert set(demo_schema.ROLLBACK_RETAINED) == {71}


def test_the_71_chain_forces_no_gated_role(monkeypatch):
    seen = []
    monkeypatch.setattr(demo_schema, '_gated_role_nologin', lambda db, role, **kw: seen.append((role, kw['apply'])))
    demo_schema._login_gated_roles_nologin(None, 71, applying=True, control=None, lineage='L')
    # 0068-0071 create no role: 0063's and 0066's roles are only checked (NOLOGIN, or LOGIN with JT's marker)
    assert seen == [('cj_signin_admin', False), ('cj_signin_worker', False)]


S24_MEMORY_TABLES = ('cj_memory_item_span', 'cj_memory_consent_event', 'cj_memory_deletion_record',
                     'cj_memory_erasure_pre0071')
S24_MEMORY_ADDED = {
    'public.cj_memory_item': ('command_schema', 'provenance', 'tier', 'trip_class', 'superseded_by_sha256',
                              'state_changed_at', 'expires_at', 'reviewed_at', 'duration'),
    'public.cj_memory_history_origin': ('origin_kind',)}


def test_0068_0071_tables_and_the_columns_0071_adds():
    """Was test_0068_0070_only_create_new_tables: 0068-0070 still only create new tables and write nothing; 0071 alters
    exactly the two original tables ADDED_COLUMNS lists, adding exactly those columns, and writes only its fill."""
    module = program_module()
    assert {t: c for t, (c, _) in module['ADDED_COLUMNS'].items()} == S24_MEMORY_ADDED
    assert tuple(module['NEW_TABLES']) == S24_TABLES and tuple(module['MEMORY_TABLES']) == S24_MEMORY_TABLES
    created = []
    for name in ('0068_journey', '0069_lio_turn_trace', '0070_lio_chat_review_consent'):
        text = re.sub(r'--[^\n]*', '', (ROOT / f'backend/migrations/{name}.sql').read_text())
        created += re.findall(r'CREATE TABLE public\.(\w+)', text)
        assert set(re.findall(r'ALTER TABLE (?:public\.)?(\w+)', text)) <= set(S24_TABLES), name
        assert not re.search(r'\b(?:INSERT INTO|UPDATE public\.\w+ SET|DELETE FROM|ALTER ROLE|CREATE ROLE|SECURITY DEFINER)\b',
                             text), name
    assert sorted(created) == sorted(S24_TABLES)
    assert sorted(t for v in (68, 69, 70) for t in demo_schema.rollback_tables(v)) == sorted(S24_TABLES)
    text = re.sub(r'--[^\n]*', '', (ROOT / 'backend/migrations/0071_memory_model.sql').read_text())
    assert sorted(re.findall(r'CREATE TABLE public\.(\w+)', text)) == sorted(S24_MEMORY_TABLES)
    altered = set(re.findall(r'ALTER TABLE public\.(\w+)\s', text)) - {'%I'}
    assert altered == {'cj_memory_item', 'cj_memory_history_origin'}
    added = {}
    for table, body in re.findall(r'ALTER TABLE public\.(cj_memory_\w+)\n(.*?);', text, re.S):
        added.setdefault(table, set()).update(re.findall(r'ADD COLUMN (\w+)', body))
    assert added == {'cj_memory_item': set(S24_MEMORY_ADDED['public.cj_memory_item']),
                     'cj_memory_history_origin': {'origin_kind'}}
    # its only writes: the provenance fill and the manifest copy (EXPECT requires no manifest on HK)
    assert re.findall(r'\b(?:UPDATE public\.\w+ SET|INSERT INTO public\.\w+)', text) == [
        'UPDATE public.cj_memory_item SET', 'INSERT INTO public.cj_memory_erasure_pre0071']
    assert not re.search(r'\b(?:DELETE FROM|ALTER ROLE|CREATE ROLE|SECURITY DEFINER)\b', text)
    assert sorted(demo_schema.rollback_tables(71)) == sorted(S24_MEMORY_TABLES)


def test_0071_fill_is_checked_row_by_row_and_as_counts():
    """New (coordinator 12-15, condition 2): the fill is checked by a concrete predicate per row (QUALIFY) and by
    counts before and after (MEMORY_FROM -> memory_fill == MEMORY_AT_TARGET): on HK 12-15, 45 preference items must
    all become 'stated' and 54 origins 'job'."""
    module = program_module()
    item = module['ADDED_COLUMNS']['public.cj_memory_item'][1]
    for clause in ("tier='general'", 'command_schema IS NULL', 'trip_class IS NULL', 'expires_at IS NULL',
                   "WHEN 'preference' THEN 'stated'", "WHEN 'fact' THEN 'stated'", "WHEN 'experience' THEN 'stated'",
                   "WHEN 'inference' THEN CASE WHEN status='active' THEN 'confirmed_inference' ELSE 'unconfirmed_inference'"):
        assert clause in item, clause
    assert module['ADDED_COLUMNS']['public.cj_memory_history_origin'][1] == "origin_kind='job'"
    for table in S24_MEMORY_ADDED:
        assert f'SELECT count(*) FROM {table} WHERE (' in module['QUALIFY'] and ') IS NOT TRUE' in module['QUALIFY']
    fill = module['memory_fill']
    hk = {'kinds': {'preference|active': 23, 'preference|candidate': 12, 'preference|disabled': 5,
                    'preference|withdrawn': 5}, 'origins': 54}
    assert fill(hk) == {'provenance': {'stated': 45}, 'origin_kind': {'job': 54}}
    assert fill({'kinds': {'inference|active': 1, 'inference|candidate': 2, 'fact|withdrawn': 1}, 'origins': 0}) == {
        'provenance': {'confirmed_inference': 1, 'unconfirmed_inference': 2, 'stated': 1}, 'origin_kind': {}}
    for bad in ('|active', 'opinion|active'):
        with pytest.raises(ValueError, match='does not map'):
            fill({'kinds': {bad: 1}, 'origins': 0})
    apply = PROGRAM[PROGRAM.index("if '--apply'not in args:return"):]
    assert apply.index("MEMORY_FROM") < apply.index('upgrade=PREFIX') < apply.index('MEMORY_AT_TARGET') \
        < apply.index("if filled!=fill:raise ValueError('0071 memory fill differs") < apply.index('temporary.replace(p)')
    for name in ('MEMORY_FROM', 'MEMORY_AT_TARGET'):
        assert module[name].startswith(module['PREFIX']) and "SET TRANSACTION READ ONLY" in module[name]
        compile(module[name], name, 'exec')


def test_0071_subject_check_runs_before_the_stop():
    """New (Opus P2 on #3291): 0071 validates cj_memory_subject on every existing row. MEMORY_FROM counts the rows it
    would refuse with the migration's own condition; memory_fill refuses any, at preflight and after the worker stops."""
    module = program_module()
    migration = re.sub(r'\s+', ' ', (ROOT / 'backend/migrations/0071_memory_model.sql').read_text())
    assert f"ADD CONSTRAINT cj_memory_subject CHECK({module['MEMORY_SUBJECT']})" in migration
    assert repr('SELECT count(*) FROM public.cj_memory_item WHERE (' + module['MEMORY_SUBJECT'] + ') IS NOT TRUE') \
        in module['MEMORY_FROM']
    fill = module['memory_fill']
    for bad in (1, 45):
        with pytest.raises(ValueError, match='memory subject 0071 refuses'):
            fill({'kinds': {'preference|active': 45}, 'origins': 54, 'bad_subjects': bad})
    assert fill({'kinds': {'preference|active': 45}, 'origins': 54, 'bad_subjects': 0}) == {
        'provenance': {'stated': 45}, 'origin_kind': {'job': 54}}
    preflight = PROGRAM[PROGRAM.index('expected=json.loads(run(gate'):PROGRAM.index('STEP%d_PREFLIGHT_PASS')]
    assert "memory=json.loads(run(gate['previous_operator_image_id'],MEMORY_FROM));memory_fill(memory)" in preflight


def test_release_program_is_the_67_to_71_chain():
    module = program_module()
    assert (module['FROM'], module['TARGET']) == (67, 71)
    migrations = {f'backend/migrations/{m}' for m in (
        '0068_journey.sql', '0069_lio_turn_trace.sql', '0070_lio_chat_review_consent.sql', '0071_memory_model.sql',
        'down/0068_journey.down.sql', 'down/0069_lio_turn_trace.down.sql', 'down/0070_lio_chat_review_consent.down.sql',
        'down/0071_memory_model.down.sql')}
    assert set(module['MIGRATION_SHA256']) == migrations
    ledger = json.loads((ROOT / 'backend/migrations/manifest.json').read_text())['migrations']
    manifest = {m['file']: m['sha256'] for m in ledger} | {m['down']: m['down_sha256'] for m in ledger}
    for name, sha in module['MIGRATION_SHA256'].items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == sha == manifest[name], name
    assert module['EXPECTED'] == dict(signin_role=1, admin_role=1, email_match_role=1, new_tables=[],
                                      memory_manifests=0, memory_unmapped_kinds=0, memory_origins_without_job=0,
                                      default_acl=0)
    # S24 12-16 (coordinator): pool accounts are no fixed 0 any more (HK holds 20 since 12-12); one read-only count
    # is the baseline before anything stops and must be read again, equal, before and after the upgrade.
    assert 'pool_rows' not in module['EXPECT'] and module['POOL_ROWS'] not in module['EXPECT']
    pool_count = module['POOL_COUNT']
    compile(pool_count, 'POOL_COUNT', 'exec')
    assert "SET TRANSACTION READ ONLY" in pool_count and repr(module['POOL_ROWS']) in pool_count
    assert PROGRAM.count("pool=pool_rows(run(gate['previous_operator_image_id'],POOL_COUNT))") == 1
    assert PROGRAM.count("if pool_rows(run(gate['previous_operator_image_id'],POOL_COUNT))!=pool:raise") == 1
    assert PROGRAM.count("if pool_rows(run(gate['operator_image_id'],POOL_COUNT))!=pool:raise") == 1
    assert PROGRAM.count('POOL_COUNT') == 4
    preflight_part = PROGRAM[:PROGRAM.index('STEP%d_PREFLIGHT_PASS')]
    assert "pool=pool_rows(run(gate['previous_operator_image_id'],POOL_COUNT))" in preflight_part
    apply_part = PROGRAM[PROGRAM.index("if '--apply'not in args:return"):]
    stop = apply_part.index("command(base+['stop','-t','20','worker'])")
    before_upgrade = apply_part.index("if pool_rows(run(gate['previous_operator_image_id'],POOL_COUNT))!=pool")
    upgrade = apply_part.index("printed=run(gate['operator_image_id'],upgrade,write=True)")
    after_upgrade = apply_part.index("if pool_rows(run(gate['operator_image_id'],POOL_COUNT))!=pool")
    selectors = apply_part.index("updated=selector.decode()")
    assert stop < before_upgrade < upgrade < after_upgrade < selectors
    pool_rows = module['pool_rows']
    assert pool_rows('{"pool_rows": 20}') == 20 and pool_rows('{"pool_rows": 0}') == 0
    for bad in ('{"pool_rows": -1}', '{"pool_rows": "20"}', '{"pool_rows": 2.0}', '{"pool_rows": true}', '{}',
                '{"pool_rows": 1, "x": 1}'):
        try:
            pool_rows(bad)
        except ValueError:
            continue
        raise AssertionError(bad)
    for name in ('QUALIFY', 'EXPECT', 'MIGRATION_PROGRAM', 'CHAIN_PROGRAM', 'QUALIFY_NAMES_PROGRAM'):
        compile(module[name], name, 'exec')
    assert repr(S24_TABLES + S24_MEMORY_TABLES) in module['EXPECT']
    # new (coordinator 12-15, condition 1): no erasure manifest at 67, so 0071's copy starts empty
    assert "memory_manifests=db.execute('SELECT count(*) FROM public.cj_memory_erasure_manifest')" in module['EXPECT']
    assert repr(module['UNMAPPED_KINDS']) in module['EXPECT']
    qualify = module['QUALIFY']
    assert 'migrate.applied(db)==list(range(1,72))' in qualify
    assert 'demo_schema.rollback_step_rows(db,71)' in qualify and 'demo_schema.require_signin_email_match(db)' in qualify
    assert 'schema_chain.signed_anchors(71)' in qualify and 'range(68,71)' in qualify
    assert repr(sorted(module['READBACK'].items())) in qualify and len(module['READBACK']) == 29
    assert module['POOL_ROWS'] not in qualify
    assert module['CHAIN_PROGRAM'].endswith('schema_chain.CHAIN_FROM.get(71))')
    preflight = PROGRAM[:PROGRAM.index('STEP%d_PREFLIGHT_PASS')]
    assert 'CHAIN_PROGRAM' in preflight and 'MIGRATION_PROGRAM' in preflight and 'QUALIFY_NAMES_PROGRAM' in preflight
    assert 'nothing of 0068-0071' in PROGRAM and '0071..0068' in PROGRAM and '0064-0067 required' not in PROGRAM


def test_readback_71_covers_every_new_table_and_keeps_the_s21_queries():
    module = program_module()
    readback = module['READBACK']
    s21 = [q for q in readback if 'cj_signin_admin' in q or 'cj_roadbook_place_cache' in q or 'cj_message_scope' in q
           or 'prosecdef ORDER BY 1' in q]
    assert len(s21) == 13
    memory = [q for q in readback if 'cj_memory_' in q or 'MEMORY' in q]
    new = [q for q in readback if q not in s21 and q not in memory]
    assert len(new) == 8 and all("'cj_lio_chat_review_consent'" in q or "public.cj_lio_chat_review_consent'" in q
                                 for q in new)
    # new (coordinator 12-15, condition 1): eight readbacks of 0071, each table in RLS, owner and grants; the
    # restrictive legacy insert policy, the four runtime UPDATE columns and cj_memory_subject validated
    assert len(memory) == 8
    for query in memory:
        rows = readback[query]
        if 'relrowsecurity' in query or 'relowner=' in query.split('FROM pg_class m')[0]:
            assert {r[0] for r in rows} == set(S24_MEMORY_TABLES), query
    rows = [r for q in memory for r in readback[q]]
    assert ['cj_memory_item', 'memory_legacy_insert', 'INSERT', 'RESTRICTIVE', 'cj_m1_runtime'] in rows
    assert ['cj_memory_item', 'cj_m1_runtime', 'UPDATE', 4] in rows
    assert ['cj_memory_item', 'cj_memory_subject', True] in rows and ['cj_memory_history_origin', 'cj_memory_origin_shape', True] in rows
    assert all(r[-1] is False for q in memory if 'aclexplode(m.proacl)' in q for r in readback[q])
    # each table appears in the RLS, policy, trigger, owner rows
    for query in new:
        rows = readback[query]
        if rows != [[0]] and 'proname' not in query.split('FROM')[0] and 'string_agg' not in query \
                and 'privilege_type,count' not in query:
            assert {r[0] for r in rows} == set(S24_TABLES), query


def test_readback_70_column_counts_match_the_migration_text():
    """Column privileges expand table grants once per column: the expected counts follow the CREATE TABLE text."""
    columns = {}
    for name in ('0068_journey', '0069_lio_turn_trace', '0070_lio_chat_review_consent'):
        text = (ROOT / f'backend/migrations/{name}.sql').read_text()
        for table, body in re.findall(r'CREATE TABLE public\.(\w+) \((.*?)\n\);', text, re.S):
            columns[table] = sum(1 for line in body.splitlines() if line.strip() and not line.strip().startswith(
                ('--', 'PRIMARY', 'UNIQUE', 'FOREIGN', 'CHECK')))
    assert columns == dict(cj_journey=15, cj_journey_wish=11, cj_trip_ops_proposal=18, cj_trip_ops_basis=13,
                           cj_lio_turn_trace=23, cj_lio_chat_review_consent=6)
    [query] = [q for q in program_module()['READBACK'] if 'information_schema.column_privileges x' in q]
    for table, grantee, privilege, count in program_module()['READBACK'][query]:
        if (table, privilege) in (('cj_journey', 'UPDATE'), ('cj_journey_wish', 'UPDATE'), ('cj_trip_ops_proposal', 'UPDATE'),
                                  ('cj_lio_turn_trace', 'INSERT'), ('cj_lio_turn_trace', 'SELECT'),
                                  ('cj_lio_turn_trace', 'UPDATE')):
            continue  # column-level grants: 8, 2, 3 (0068) and 19, 4, 3 (0069), checked by the rehearsal
        assert count == columns[table], (table, grantee, privilege)


def test_s24_source_list_matches_the_gate_script():
    contains = ast.literal_eval(constant('SOURCE_CONTAINS'))
    assert len(contains) == 10 and len(set(contains.values())) == 10
    assert all(re.fullmatch('#[0-9]{4} .+', k) and re.fullmatch('[0-9a-f]{40}', v) for k, v in contains.items())
    assert {k.split()[0] for k in contains} == {'#2723', '#2722', '#2802', '#3077', '#3078', '#3080', '#3092', '#3098',
                                                '#2844', '#3278'}
    assert contains['#3278 0071_memory_model'] == '5fbc8b6ccd93017fcf2455849da330389362f734'
    assert f'-eq {len(contains)} ]]' in GATE and 'S24 list must have 10 merges' in GATE
    assert 'DIR=/srv/g2c-beta/probes/step71-release-2026MMDD' in GATE and 'step71-release-20261[12][0-9]{2}$' in GATE
    # T1 cannot list itself: the gate checks SOURCE carries this chain table instead
    line = next(l for l in (ROOT / 'deploy/hk/schema_chain.py').read_text().splitlines() if l.startswith('CHAIN_FROM='))
    assert f"grep -qx '{line}'" in GATE
    # and SOURCE carries T1's schema_chain.py byte for byte, and moves forward from the live source (coordinator 1363)
    blob = subprocess.run(['git', 'hash-object', str(ROOT / 'deploy/hk/schema_chain.py')], capture_output=True,
                          text=True, check=True).stdout.strip()
    assert f'CHAIN_BLOB={blob}\n' in GATE and '"$SOURCE:deploy/hk/schema_chain.py") == "$CHAIN_BLOB" ]]' in GATE
    assert 'merge-base --is-ancestor "$OLD" "$SOURCE"' in GATE
    assert contains['#2844 journey adopted_from'] == 'c3bd6be1741c27e6b4ecaf0330d4038d3d09dd48'
    assert 'merge-base --is-ancestor "$FIXED_BY" "$SOURCE"' in GATE
    assert 'CONTENT_B' not in GATE and 'content_b' not in GATE


def test_program_refuses_a_gate_without_exactly_the_s24_list(tmp_path):
    module = program_module()
    contains = dict(module['SOURCE_CONTAINS'])
    for wrong in (dict(contains, content_b='d' * 40), {k: v for k, v in list(contains.items())[1:]},
                  dict(contains, **{'#2723 0068_journey': 'e' * 40}), None):
        with pytest.raises(ValueError, match='exact S24 source list'):
            module['main']([gate(tmp_path, wrong)])
    with pytest.raises(ValueError, match='fixed private release directory'):
        module['main']([gate(tmp_path, contains)])


S21_LIST = ('dbdb026d290d35394ab0e02113de6fcfc21d9ffa', '3ca95e3a31e073b4ad60d2fd40f388ac6a100918',
            'e3fa152405df7b56c39584089cd4d38306742d9f', 'd2c6932244ea18794cd4920afe2931fed6539ea8',
            'bb55686b7436020f16866a5de65326f95a585098', '7ac8c1f718149f9451852a910d4effcb0be1be88',
            'eb4ca7bb41d940b03ac1ca4236d131f9c6a3b1ab', '1edea9bf2d1121b64a433de593013e98ebc34902',
            'cc58a20c8a139e73f114ae0a29be2a51923325a2', 'e3c8d71271c3e07394fce6cd080b489776e04728',
            '798c5d39c0793f32b8d3bdbaba01efe8fd51c624', '6bdacb26f68c3bb706c7252dfcbcf122bf01038f',
            '190c0b817fdf9b8b2bafcdcdccf5e87ee2f6d887', '0e5951685e24547541f04c4094d503ff95e408dd',
            '791c84e5c785f2f0f52fdc4eef4fdd4847ad5722', '9915103c0895e20d416900a77ec96ceed0b7f3ae',
            '949ef9970d2f8ffeb570f5b4029c0375865266ea', 'fbb5cfae86865601eadc6e8da7ce130a5dd0348e')
S23_SOURCE = '4d5cebfeb0011b427222554498e9f05c61f70238'


def test_the_s21_list_is_held_by_the_s24_list_through_constants():
    """The 18 S21 merges are not listed again: #2844 c3bd6be1 (in the S24 list) contains S23 4d5cebfe, which contains
    all 18. This holds by constants, whatever OLD the gate is given (#3102 review P3-2; CI checks out full history)."""
    contains = ast.literal_eval(constant('SOURCE_CONTAINS'))
    anchor = contains['#2844 journey adopted_from']
    def ancestor(a, b):
        return subprocess.run(['git', '-C', str(ROOT), 'merge-base', '--is-ancestor', a, b]).returncode == 0
    assert ancestor(S23_SOURCE, anchor)
    assert all(ancestor(sha, S23_SOURCE) for sha in S21_LIST)
    assert len(set(S21_LIST)) == 18 and set(S21_LIST).isdisjoint(contains.values())


def test_gate_requires_a_first_parent_main_source_and_binds_source_ci():
    # a failed fetch refuses; SOURCE must be on origin/main's first-parent line (a side branch never passes)
    assert 'fetch -q origin +refs/heads/main:refs/remotes/origin/main \\\n  || { echo "fetch of origin main failed' in GATE
    assert 'rev-list --first-parent refs/remotes/origin/main | grep -cx "$SOURCE" || true)' in GATE
    assert '[[ $FIRST == 1 ]] ||' in GATE
    # OLD missing locally says so before the ancestor check
    assert GATE.index('cat-file -e "$OLD^{commit}"') < GATE.index('merge-base --is-ancestor "$OLD" "$SOURCE"')
    # audit.source_ci is never typed by hand
    assert "AUDIT_SOURCE_CI='FILL'" not in GATE and 'AUDIT_SOURCE_CI=$(python3 - "$EVIDENCE" "$SOURCE" "$IMAGE_ID"' in GATE
    assert 'EVIDENCE=$STATE/release-20261119-${SOURCE:0:8}-evidence.json' in GATE
    # every check runs before anything reaches HK
    first_ssh = GATE.index('timeout 30 "${SSH[@]}"')
    for needle in ('[[ $FIRST == 1 ]]', 'AUDIT_SOURCE_CI=$(', 'CHAIN_BLOB=', '"$FIXED_BY" "$SOURCE"'):
        assert GATE.index(needle) < first_ssh, needle


def evidence_program():
    start = GATE.index('AUDIT_SOURCE_CI=$(python3 - "$EVIDENCE" "$SOURCE" "$IMAGE_ID" <<\'PY\'\n')
    body = GATE[GATE.index('\n', start) + 1:]
    return body[:body.index('\nPY\n') + 1]


@pytest.mark.parametrize('change,ok', [
    ({}, True),
    ({'source': 'b' * 40}, False),
    ({'image': 'sha256:' + 'c' * 64}, False),
    ({'primary': {'source': 'b' * 40}}, False),
    ({'primary': None}, False),
])
def test_gate_source_ci_evidence_must_name_this_source_and_image(tmp_path, change, ok):
    source, image = 'a' * 40, 'sha256:' + 'd' * 64
    values = dict(source=source, image=image, primary=dict(source=source, pr_number=3102), related=[], local={})
    values.update(change)
    path = tmp_path / f'release-20261119-{source[:8]}-evidence.json'
    raw = json.dumps(values, sort_keys=True).encode()
    path.write_bytes(raw)
    done = subprocess.run([sys.executable, '-', str(path), source, image], input=evidence_program(), text=True,
                          capture_output=True)
    if ok:
        assert done.returncode == 0 and done.stdout == (
            f's54-release-verify.py local {path.name} sha256={hashlib.sha256(raw).hexdigest()}\n')
    else:
        assert done.returncode != 0 and done.stdout == ''
    missing = subprocess.run([sys.executable, '-', str(tmp_path / 'absent.json'), source, image],
                             input=evidence_program(), text=True, capture_output=True)
    assert missing.returncode != 0 and missing.stdout == ''
