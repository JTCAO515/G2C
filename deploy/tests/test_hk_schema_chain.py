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
    assert schema_chain.CHAIN_FROM == {59: 55, 67: 63} and schema_chain.FIRST_SINGLE == 60
    assert [v for v in range(50, 70) if schema_chain.inside_chain(v)] == [56, 57, 58, 64, 65, 66]
    assert schema_chain.signed_anchors(63) == [60, 61, 62, 63]
    assert schema_chain.signed_anchors(67) == [60, 61, 62, 63, 67]
    assert schema_chain.signed_anchors(68) == [60, 61, 62, 63, 67, 68]
    for inner in (64, 65, 66):
        with pytest.raises(ValueError, match=f'HK schema{inner} cutover incomplete'):
            schema_chain.signed_anchors(inner)
    assert schema_chain.prior_anchors(63) == [59, 60, 61, 62]
    assert schema_chain.prior_anchors(67) == [59, 60, 61, 62, 63]
    assert schema_chain.prior_anchors(68) == [59, 60, 61, 62, 63, 67]
    assert schema_chain.chain_versions(63) == [63]
    assert schema_chain.chain_versions(67) == [64, 65, 66, 67]
    assert schema_chain.chain_versions(68) == [68]


def test_demo_schema_entry_points_follow_the_chain():
    assert demo_schema.CHAIN_FROM is schema_chain.CHAIN_FROM
    assert [t for t in range(60, 70) if demo_schema._supported(t)] == [60, 61, 62, 63, 67, 68, 69]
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


def test_release_program_is_the_63_to_67_chain():
    module = program_module()
    assert (module['FROM'], module['TARGET']) == (63, 67) and module['ADDED_COLUMNS'] == {}
    migrations = {f'backend/migrations/{m}' for m in (
        '0064_roadbook_place_cache.sql', '0065_signin_password.sql', '0066_signin_admin.sql',
        '0067_signin_admin_actions.sql', 'down/0064_roadbook_place_cache.down.sql',
        'down/0065_signin_password.down.sql', 'down/0066_signin_admin.down.sql',
        'down/0067_signin_admin_actions.down.sql')}
    assert set(module['MIGRATION_SHA256']) == migrations
    for name, sha in module['MIGRATION_SHA256'].items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == sha, name
    assert module['EXPECTED'] == dict(pool_rows=0, signin_role=1, admin_role=0, email_match_role=0, new_tables=[],
                                      default_acl=0)
    for name in ('QUALIFY', 'EXPECT', 'MIGRATION_PROGRAM', 'CHAIN_PROGRAM', 'QUALIFY_NAMES_PROGRAM'):
        compile(module[name], name, 'exec')
    qualify = module['QUALIFY']
    assert 'migrate.applied(db)==list(range(1,68))' in qualify
    assert 'demo_schema.rollback_step_rows(db,67)' in qualify and 'demo_schema.rollback_rows(' not in qualify
    assert 'demo_schema.require_signin_email_match(db)' in qualify
    assert 'schema_chain.signed_anchors(67)' in qualify and 'range(64,67)' in qualify
    # grants, policies, triggers and RLS are read back here (the checkpoint export compares tables, rows, sequences)
    assert repr(sorted(module['READBACK'].items())) in qualify and len(module['READBACK']) == 13
    # the rehearsal runs EXPECT and QUALIFY verbatim (resume path and one direct upgrade), and the program accepts
    # nothing but QUALIFY's marker
    rehearsal = (ROOT / 'scripts/hk_demo_local_check.py').read_text()
    assert rehearsal.count("run_step_program(step['EXPECT'],control))==step['EXPECTED']") == 2
    assert "run_step_program(step['QUALIFY'],control)==marker" in rehearsal and 'direct=True' in rehearsal
    assert "QUALIFY).decode().splitlines()!=['SCHEMA%d_QUALIFIED'%TARGET]" in PROGRAM
    assert module['POOL_ROWS'] not in qualify  # checked at 63 by EXPECT; the row comparison covers 67
    assert module['CHAIN_PROGRAM'].endswith('schema_chain.CHAIN_FROM.get(67))')
    preflight = PROGRAM[:PROGRAM.index('STEP%d_PREFLIGHT_PASS')]
    assert 'CHAIN_PROGRAM' in preflight and 'MIGRATION_PROGRAM' in preflight and 'QUALIFY_NAMES_PROGRAM' in preflight
    assert 'content_b' not in PROGRAM


def test_source_list_matches_the_gate_script():
    contains = ast.literal_eval(constant('SOURCE_CONTAINS'))
    assert len(contains) == 18 and len(set(contains.values())) == 18
    assert all(re.fullmatch('#[0-9]{4} .+', k) and re.fullmatch('[0-9a-f]{40}', v) for k, v in contains.items())
    assert {k.split()[0] for k in contains} >= {'#2534', '#2545', '#2551', '#2573'}
    assert f'-eq {len(contains)} ]]' in GATE and 'S21 list must have 18 merges' in GATE
    assert 'DIR=/srv/g2c-beta/probes/step67-release-2026MMDD' in GATE and 'step67-release-20261[12][0-9]{2}$' in GATE
    assert 'CONTENT_B' not in GATE and 'content_b' not in GATE
    assert 'merge-base --is-ancestor "$FIXED_BY" "$SOURCE"' in GATE


def gate(tmp_path, contains):
    path = tmp_path / 'gate.json'
    path.write_text(json.dumps(dict(source='a' * 40, previous_source='b' * 40, previous_operator_source='c' * 40,
                                    source_contains=contains)))
    return str(path)


def test_program_refuses_a_gate_without_exactly_the_s21_list(tmp_path):
    module = program_module()
    contains = dict(module['SOURCE_CONTAINS'])
    for wrong in (dict(contains, content_b='d' * 40), {k: v for k, v in list(contains.items())[1:]},
                  dict(contains, **{'#2534 0064_roadbook_place_cache': 'e' * 40}), None):
        with pytest.raises(ValueError, match='exact S21 source list'):
            module['main']([gate(tmp_path, wrong)])
    # the exact list passes this check and stops at the next one (the fixed private directory on HK)
    with pytest.raises(ValueError, match='fixed private release directory'):
        module['main']([gate(tmp_path, contains)])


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


# --- S24: the 67 -> 70 chain (0068 #2723, 0069 #2722, 0070 #2802 on a host at 67) ---------------------------------

S24_TABLES = ('cj_journey', 'cj_journey_wish', 'cj_trip_ops_proposal', 'cj_trip_ops_basis', 'cj_lio_turn_trace',
              'cj_lio_chat_review_consent')


def test_the_70_chain_from_67():
    assert schema_chain.CHAIN_FROM[70] == 67 and schema_chain.CHAIN_FROM[67] == 63 and 68 not in schema_chain.CHAIN_FROM
    assert schema_chain.inside_chain(68) and schema_chain.inside_chain(69)
    assert not any(schema_chain.inside_chain(v) for v in (63, 67, 70, 71))
    assert schema_chain.signed_anchors(70) == [60, 61, 62, 63, 67, 70]
    assert schema_chain.signed_anchors(71) == [60, 61, 62, 63, 67, 70, 71]
    for inner in (68, 69):
        with pytest.raises(ValueError, match=f'HK schema{inner} cutover incomplete'):
            schema_chain.signed_anchors(inner)
    assert schema_chain.prior_anchors(70) == [59, 60, 61, 62, 63, 67]
    assert schema_chain.prior_anchors(71) == [59, 60, 61, 62, 63, 67, 70]
    assert schema_chain.chain_versions(70) == [68, 69, 70]
    assert schema_chain.chain_versions(67) == [64, 65, 66, 67]
    assert schema_chain.chain_versions(71) == [71]


def test_demo_schema_entry_points_follow_the_70_chain():
    assert demo_schema._supported(70) and not demo_schema._supported(68) and not demo_schema._supported(69)
    assert demo_schema._previous(70) == list(range(1, 68))
    for inner in (68, 69):
        for command in (['--target', str(inner)], ['--check-rollback', str(inner)], [f'--resume-schema{inner}']):
            assert demo_schema.single_command(command) is None, command
    assert demo_schema.single_command(['--target', '70']) == ('target', 70)
    assert demo_schema.single_command(['--check-rollback', '70']) == ('check-rollback', 70)
    assert demo_schema.single_command(['--resume-schema70']) == ('resume-schema', 70)


def test_check_rollback_70_lists_0070_0069_0068(monkeypatch):
    # each down drops only its own new tables (0068: four, FK order)
    assert [demo_schema.rollback_tables(v) for v in (68, 69, 70)] == [
        ('cj_trip_ops_basis', 'cj_trip_ops_proposal', 'cj_journey_wish', 'cj_journey'), ('cj_lio_turn_trace',),
        ('cj_lio_chat_review_consent',)]
    seen = []
    monkeypatch.setattr(demo_schema, 'rollback_rows', lambda db, version: seen.append(version) or {})
    assert list(demo_schema.rollback_step_rows(None, 70)) == [70, 69, 68] and seen == [70, 69, 68]


def test_the_70_chain_forces_no_gated_role(monkeypatch):
    seen = []
    monkeypatch.setattr(demo_schema, '_gated_role_nologin', lambda db, role, **kw: seen.append((role, kw['apply'])))
    demo_schema._login_gated_roles_nologin(None, 70, applying=True, control=None, lineage='L')
    # 0068-0070 create no role: 0063's and 0066's roles are only checked (NOLOGIN, or LOGIN with JT's marker)
    assert seen == [('cj_signin_admin', False), ('cj_signin_worker', False)]


def test_0068_0070_only_create_new_tables():
    """ADDED_COLUMNS={} and the byte-identical row comparison rely on this: no ALTER of an existing table, no write."""
    module = program_module()
    assert module['ADDED_COLUMNS'] == {} and tuple(module['NEW_TABLES']) == S24_TABLES
    created = []
    for name in ('0068_journey', '0069_lio_turn_trace', '0070_lio_chat_review_consent'):
        text = re.sub(r'--[^\n]*', '', (ROOT / f'backend/migrations/{name}.sql').read_text())
        created += re.findall(r'CREATE TABLE public\.(\w+)', text)
        assert set(re.findall(r'ALTER TABLE (?:public\.)?(\w+)', text)) <= set(S24_TABLES), name
        assert not re.search(r'\b(?:INSERT INTO|UPDATE public\.\w+ SET|DELETE FROM|ALTER ROLE|CREATE ROLE|SECURITY DEFINER)\b',
                             text), name
    assert sorted(created) == sorted(S24_TABLES)
    assert sorted(t for v in (68, 69, 70) for t in demo_schema.rollback_tables(v)) == sorted(S24_TABLES)


def test_release_program_is_the_67_to_70_chain():
    module = program_module()
    assert (module['FROM'], module['TARGET']) == (67, 70)
    migrations = {f'backend/migrations/{m}' for m in (
        '0068_journey.sql', '0069_lio_turn_trace.sql', '0070_lio_chat_review_consent.sql',
        'down/0068_journey.down.sql', 'down/0069_lio_turn_trace.down.sql', 'down/0070_lio_chat_review_consent.down.sql')}
    assert set(module['MIGRATION_SHA256']) == migrations
    ledger = json.loads((ROOT / 'backend/migrations/manifest.json').read_text())['migrations']
    manifest = {m['file']: m['sha256'] for m in ledger} | {m['down']: m['down_sha256'] for m in ledger}
    for name, sha in module['MIGRATION_SHA256'].items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == sha == manifest[name], name
    assert module['EXPECTED'] == dict(pool_rows=0, signin_role=1, admin_role=1, email_match_role=1, new_tables=[],
                                      default_acl=0)
    for name in ('QUALIFY', 'EXPECT', 'MIGRATION_PROGRAM', 'CHAIN_PROGRAM', 'QUALIFY_NAMES_PROGRAM'):
        compile(module[name], name, 'exec')
    assert repr(S24_TABLES) in module['EXPECT']
    qualify = module['QUALIFY']
    assert 'migrate.applied(db)==list(range(1,71))' in qualify
    assert 'demo_schema.rollback_step_rows(db,70)' in qualify and 'demo_schema.require_signin_email_match(db)' in qualify
    assert 'schema_chain.signed_anchors(70)' in qualify and 'range(68,70)' in qualify
    assert repr(sorted(module['READBACK'].items())) in qualify and len(module['READBACK']) == 21
    assert module['POOL_ROWS'] not in qualify
    assert module['CHAIN_PROGRAM'].endswith('schema_chain.CHAIN_FROM.get(70))')
    preflight = PROGRAM[:PROGRAM.index('STEP%d_PREFLIGHT_PASS')]
    assert 'CHAIN_PROGRAM' in preflight and 'MIGRATION_PROGRAM' in preflight and 'QUALIFY_NAMES_PROGRAM' in preflight
    assert 'nothing of 0068-0070' in PROGRAM and '0070..0068' in PROGRAM and '0064-0067 required' not in PROGRAM


def test_readback_70_covers_every_new_table_and_keeps_the_s21_queries():
    readback = program_module()['READBACK']
    s21 = [q for q in readback if 'cj_signin_admin' in q or 'cj_roadbook_place_cache' in q or 'cj_message_scope' in q
           or 'prosecdef ORDER BY 1' in q]
    assert len(s21) == 13
    new = [q for q in readback if q not in s21]
    assert len(new) == 8 and all("'cj_lio_chat_review_consent'" in q or "public.cj_lio_chat_review_consent'" in q
                                 for q in new)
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
    assert len(contains) == 9 and len(set(contains.values())) == 9
    assert all(re.fullmatch('#[0-9]{4} .+', k) and re.fullmatch('[0-9a-f]{40}', v) for k, v in contains.items())
    assert {k.split()[0] for k in contains} == {'#2723', '#2722', '#2802', '#3077', '#3078', '#3080', '#3092', '#3098',
                                                '#2844'}
    assert f'-eq {len(contains)} ]]' in GATE and 'S24 list must have 9 merges' in GATE
    assert 'DIR=/srv/g2c-beta/probes/step70-release-2026MMDD' in GATE and 'step70-release-20261[12][0-9]{2}$' in GATE
    # T1 cannot list itself: the gate checks SOURCE carries this chain table instead
    line = next(l for l in (ROOT / 'deploy/hk/schema_chain.py').read_text().splitlines() if l.startswith('CHAIN_FROM='))
    assert f"grep -qx '{line}'" in GATE
    assert 'merge-base --is-ancestor "$FIXED_BY" "$SOURCE"' in GATE


def test_program_refuses_a_gate_without_exactly_the_s24_list(tmp_path):
    module = program_module()
    contains = dict(module['SOURCE_CONTAINS'])
    for wrong in (dict(contains, content_b='d' * 40), {k: v for k, v in list(contains.items())[1:]},
                  dict(contains, **{'#2723 0068_journey': 'e' * 40}), None):
        with pytest.raises(ValueError, match='exact S24 source list'):
            module['main']([gate(tmp_path, wrong)])
    with pytest.raises(ValueError, match='fixed private release directory'):
        module['main']([gate(tmp_path, contains)])
