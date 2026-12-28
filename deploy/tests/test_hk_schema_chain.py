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


S25_SOURCE = '9401dbb74d9da97b340c000a3f8b04d43176c64c'
S26_SOURCE = '4b313afe6edf6641d4b04208b70b9e613057a077'


def at_s25(name):
    return subprocess.check_output(['git', 'show', S25_SOURCE + ':' + name], cwd=ROOT, text=True)


def at_s26(name):
    return subprocess.check_output(['git', 'show', S26_SOURCE + ':' + name], cwd=ROOT, text=True)


S25_PROGRAM = at_s25('deploy/release-tools/step-release-program.py')
S25_GATE = at_s25('deploy/release-tools/step-gate.sh')
S26_PROGRAM = at_s26('deploy/release-tools/step-release-program.py')
S26_GATE = at_s26('deploy/release-tools/step-gate.sh')


def constant(name, program=PROGRAM):
    [value] = [n.value for n in ast.parse(program).body if isinstance(n, ast.Assign)
               and [t.id for t in n.targets if isinstance(t, ast.Name)] == [name]]
    return value


def program_module(source=PROGRAM):
    namespace = {'__name__': 'step_release_program', '__file__': str(PROGRAM_PATH)}
    exec(compile(source, str(PROGRAM_PATH), 'exec'), namespace)
    return namespace


def test_chain_table():
    # 70: 67 added by S24 (coordinator 1363), widened to 71: 67 when 0071 joined S24 (coordinator 12-15, stop 6);
    # 76: 72 added by S26; 84: 81 added for Build 109 v4 focus migrations (0082..0084 merged together in #3693).
    assert schema_chain.CHAIN_FROM == {59: 55, 67: 63, 71: 67, 76: 72, 84: 81} and schema_chain.FIRST_SINGLE == 60
    assert [v for v in range(50, 85) if schema_chain.inside_chain(v)] == [
        56, 57, 58, 64, 65, 66, 68, 69, 70, 73, 74, 75, 82, 83
    ]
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
    assert set(demo_schema.ROLLBACK_RETAINED) == {71, 73, 74, 75, 76, 77, 85}
    down85 = (ROOT / 'backend/migrations/down/0085_expiry_extension_and_feedback_consent_rls.down.sql').read_text()
    retained85 = dict(demo_schema.ROLLBACK_RETAINED[85])
    assert set(retained85) == {'cj_message_scope[demo_invite_expires_at > 2027-02-01]'}
    pred85 = "demo_invite_expires_at > '2027-02-01T00:00:00+08:00'::timestamptz"
    assert pred85 in down85 and pred85 in retained85['cj_message_scope[demo_invite_expires_at > 2027-02-01]']


@pytest.mark.parametrize('version,columns', [
    (74, [('cj_message_receipt', 'lio_muted_reminder_kinds')]),
    (75, [('cj_traveler_profile', 'avatar_id'), ('cj_traveler_profile', 'updated_at')]),
    (76, [('cj_memory_scope', 'memory_updated_at'), ('cj_memory_item', 'me_changed_at')]),
])
def test_check_rollback_reads_each_retained_column(version, columns):
    from unittest.mock import Mock

    retained = dict(demo_schema.ROLLBACK_RETAINED[version])
    assert list(retained) == [f'{table}[{column}]' for table, column in columns]
    assert demo_schema.rollback_tables(version) == ()
    assert version in schema_chain.chain_versions(76)
    [migration] = [m for m in demo_schema.migrate.load() if m['version'] == version]
    down = (ROOT / migration['down']).read_text()
    for table, column in columns:
        query = retained[f'{table}[{column}]']
        if (table, column) == ('cj_traveler_profile', 'updated_at'):
            assert 'WHERE avatar_id IS NOT NULL OR updated_at IS NULL' in down
            assert 'ALTER COLUMN updated_at SET NOT NULL' in down
            predicate = 'FROM public.cj_traveler_profile WHERE updated_at IS NULL'
        else:
            predicate = f'FROM public.{table} WHERE {column} IS NOT NULL'
            assert predicate in down
        assert query == (f'SELECT count(*) {predicate}'
                         f" HAVING NOT row_security_active('public.{table}')"
                         " AND current_setting('transaction_isolation') IN ('read committed','read uncommitted')")
        db = Mock()
        db.execute.return_value.fetchone.return_value = tuple(int(part == query) for part in retained.values())
        with pytest.raises(ValueError, match=f'rollback{version}_tables_hold_rows'):
            demo_schema.rollback_rows(db, version)
        db.execute.assert_called_once()
        statement = db.execute.call_args.args[0].as_string()
        assert statement == 'SELECT ' + ', '.join(f'({part})' for part in retained.values())
        db.execute.return_value.fetchone.return_value = tuple(None if part == query else 0 for part in retained.values())
        with pytest.raises(ValueError, match='requires_full_visibility_and_fresh_snapshot'):
            demo_schema.rollback_rows(db, version)
    db = Mock()
    db.execute.return_value.fetchone.return_value = (0,) * len(columns)
    assert demo_schema.rollback_rows(db, version) == dict.fromkeys(retained, 0)
    db.execute.assert_called_once()
    db.execute.return_value.fetchone.return_value = None
    with pytest.raises(ValueError, match='requires_full_visibility_and_fresh_snapshot'):
        demo_schema.rollback_rows(db, version)


def test_check_rollback_73_reads_the_rows_0073_down_refuses():
    """0073 drops no table; its down refuses a proposal whose message scope has a '/'. The read-only check counts
    the same condition first, under the full-visibility and fresh-snapshot clause the other retained reads use."""
    from unittest.mock import Mock

    retained = dict(demo_schema.ROLLBACK_RETAINED[73])
    assert list(retained) == ['cj_trip_ops_proposal[message_scope /]']
    assert demo_schema.rollback_tables(73) == ()
    assert schema_chain.chain_versions(76)[0] == 73
    [migration] = [m for m in demo_schema.migrate.load() if m['version'] == 73]
    down = (ROOT / migration['down']).read_text()
    up = (ROOT / migration['file']).read_text()
    predicate = "FROM public.cj_trip_ops_proposal WHERE strpos(message_scope,'/')>0"
    assert f'IF EXISTS(SELECT 1 {predicate}) THEN' in down and down.count('RAISE EXCEPTION') == 1
    # 0073 only added '/' to the 0068 pattern, so a row without '/' still satisfies the CHECK the down restores.
    assert "CHECK(message_scope ~ '^[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}$')" in up
    assert "CHECK(message_scope ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$')" in down
    [query] = retained.values()
    assert query == (f'SELECT count(*) {predicate}'
                     " HAVING NOT row_security_active('public.cj_trip_ops_proposal')"
                     " AND current_setting('transaction_isolation') IN ('read committed','read uncommitted')")
    db = Mock()
    db.execute.return_value.fetchone.return_value = (0,)
    assert demo_schema.rollback_rows(db, 73) == {'cj_trip_ops_proposal[message_scope /]': 0}
    db.execute.assert_called_once()
    assert db.execute.call_args.args[0].as_string() == f'SELECT ({query})'
    db.execute.return_value.fetchone.return_value = (1,)
    with pytest.raises(ValueError, match='rollback73_tables_hold_rows'):
        demo_schema.rollback_rows(db, 73)
    db.execute.return_value.fetchone.return_value = (None,)
    with pytest.raises(ValueError, match='requires_full_visibility_and_fresh_snapshot'):
        demo_schema.rollback_rows(db, 73)


def test_rollback71_counts_dropped_tables_and_both_retained_conditions_in_one_read():
    from unittest.mock import Mock

    tables = demo_schema.rollback_tables(71)
    retained = dict(demo_schema.ROLLBACK_RETAINED[71])
    names = [*tables, *retained]
    db = Mock()
    db.execute.return_value.fetchone.return_value = (0,) * len(names)
    assert demo_schema.rollback_rows(db, 71) == dict.fromkeys(names, 0)
    db.execute.assert_called_once()
    statement = db.execute.call_args.args[0].as_string()
    assert statement.count('SELECT count(*)') == 6
    for name in tables:
        assert f'SELECT count(*) FROM public."{name}"' in statement
    for predicate in retained.values():
        assert predicate in statement
    for blocked in names:
        db.execute.return_value.fetchone.return_value = tuple(int(name == blocked) for name in names)
        with pytest.raises(ValueError, match='rollback71_tables_hold_rows'):
            demo_schema.rollback_rows(db, 71)


def test_rollback75_cannot_combine_two_clear_counts_from_different_snapshots():
    """Removing an avatar before any profile edit blocks rollback. Replacing the avatar and
    then filling the profile also blocks it, even though the blocking column changes."""
    from unittest.mock import Mock

    snapshots = iter([(0, 1), (1, 0)])  # a concurrent writer commits (1, 1), then (1, 0)

    def execute(query):
        avatar, missing_time = next(snapshots)
        query = query if isinstance(query, str) else query.as_string()
        values = []
        if 'avatar_id IS NOT NULL' in query:
            values.append(avatar)
        if 'updated_at IS NULL' in query:
            values.append(missing_time)
        return Mock(fetchone=lambda: tuple(values))

    db = Mock()
    db.execute.side_effect = execute
    with pytest.raises(ValueError, match='rollback75_tables_hold_rows'):
        demo_schema.rollback_rows(db, 75)
    db.execute.assert_called_once()


@pytest.mark.parametrize('target', [71, 72, 76])
def test_preexisting_gated_roles_are_only_checked(monkeypatch, target):
    seen = []
    monkeypatch.setattr(demo_schema, '_gated_role_nologin', lambda db, role, **kw: seen.append((role, kw['apply'])))
    demo_schema._login_gated_roles_nologin(None, target, applying=True, control=None, lineage='L')
    # 0068-0076 create no role: 0063's and 0066's roles are only checked (NOLOGIN, or LOGIN with JT's marker)
    assert seen == [('cj_signin_admin', False), ('cj_signin_worker', False)]


S24_MEMORY_TABLES = ('cj_memory_item_span', 'cj_memory_consent_event', 'cj_memory_deletion_record',
                     'cj_memory_erasure_pre0071')


def test_release_program_is_the_71_to_72_step():
    """Was test_release_program_is_the_67_to_71_chain (S24); S25 (coordinator 12-16, stop 6 approval A): the 67 -> 71
    chain and 0071 lines became their 71 -> 72 counterparts; the pool-account checks are unchanged."""
    module = program_module(S25_PROGRAM)
    assert (module['FROM'], module['TARGET']) == (71, 72)
    migrations = {f'backend/migrations/{m}' for m in (
        '0072_traveler_profile.sql', 'down/0072_traveler_profile.down.sql')}
    assert set(module['MIGRATION_SHA256']) == migrations
    ledger = json.loads((ROOT / 'backend/migrations/manifest.json').read_text())['migrations']
    manifest = {m['file']: m['sha256'] for m in ledger} | {m['down']: m['down_sha256'] for m in ledger}
    for name, sha in module['MIGRATION_SHA256'].items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == sha == manifest[name], name
    assert module['EXPECTED'] == dict(signin_role=1, admin_role=1, email_match_role=1, new_tables=[],
                                      scope_current=1, default_acl=0)
    # S24 12-16 (coordinator): pool accounts are no fixed 0 any more (HK holds 20 since 12-12); one read-only count
    # is the baseline before anything stops and must be read again, equal, before and after the upgrade.
    assert 'pool_rows' not in module['EXPECT'] and module['POOL_ROWS'] not in module['EXPECT']
    pool_count = module['POOL_COUNT']
    compile(pool_count, 'POOL_COUNT', 'exec')
    assert "SET TRANSACTION READ ONLY" in pool_count and repr(module['POOL_ROWS']) in pool_count
    assert S25_PROGRAM.count("pool=pool_rows(run(gate['previous_operator_image_id'],POOL_COUNT))") == 1
    assert S25_PROGRAM.count("if pool_rows(run(gate['previous_operator_image_id'],POOL_COUNT))!=pool:raise") == 1
    assert S25_PROGRAM.count("if pool_rows(run(gate['operator_image_id'],POOL_COUNT))!=pool:raise") == 1
    assert S25_PROGRAM.count('POOL_COUNT') == 4
    preflight_part = S25_PROGRAM[:S25_PROGRAM.index('STEP%d_PREFLIGHT_PASS')]
    assert "pool=pool_rows(run(gate['previous_operator_image_id'],POOL_COUNT))" in preflight_part
    apply_part = S25_PROGRAM[S25_PROGRAM.index("if '--apply'not in args:return"):]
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
    assert repr(('cj_traveler_profile',)) in module['EXPECT']
    # S25: the function 0072's restrictive policy calls exists at 71 (0035)
    assert "f.proname='cj_account_scope_current'" in module['EXPECT']
    qualify = module['QUALIFY']
    assert 'migrate.applied(db)==list(range(1,73))' in qualify
    assert 'demo_schema.rollback_step_rows(db,72)' in qualify and 'demo_schema.require_signin_email_match(db)' in qualify
    assert 'schema_chain.signed_anchors(72)' in qualify and 'range(72,72)' in qualify
    assert repr(sorted(module['READBACK'].items())) in qualify and len(module['READBACK']) == 37
    assert module['POOL_ROWS'] not in qualify
    assert module['CHAIN_PROGRAM'].endswith('schema_chain.chain_versions(72)]))') and module['CHAIN_EXPECTED'] == [None, [72]]
    preflight = S25_PROGRAM[:S25_PROGRAM.index('STEP%d_PREFLIGHT_PASS')]
    assert 'CHAIN_PROGRAM' in preflight and 'MIGRATION_PROGRAM' in preflight and 'QUALIFY_NAMES_PROGRAM' in preflight
    assert 'nothing of 0072' in S25_PROGRAM and 'cj_traveler_profile empty' in S25_PROGRAM and '0064-0067 required' not in S25_PROGRAM


def test_readback_71_covers_every_new_table_and_keeps_the_s21_queries():
    module = program_module(S25_PROGRAM)
    readback = module['READBACK']
    s21 = [q for q in readback if 'cj_signin_admin' in q or 'cj_roadbook_place_cache' in q or 'cj_message_scope' in q
           or 'prosecdef ORDER BY 1' in q]
    assert len(s21) == 13
    memory = [q for q in readback if 'cj_memory_' in q or 'MEMORY' in q]
    # S25: the eight 0072 readbacks (test_release_tools_step72.py) are left out; the 71 ones stay as they were
    new = [q for q in readback if q not in s21 and q not in memory and 'cj_traveler_profile' not in q]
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


def test_s25_source_list_matches_the_gate_script():
    """Was test_s24_source_list_matches_the_gate_script (S24, ten merges, the 67 -> 71 chain line); S25 (coordinator
    12-16, stop 6 approval A): four merges, step72 directory, and 72 is no chain."""
    contains = ast.literal_eval(constant('SOURCE_CONTAINS', S25_PROGRAM))
    assert len(contains) == 4 and len(set(contains.values())) == 4
    assert all(re.fullmatch('#[0-9]{4} .+', k) and re.fullmatch('[0-9a-f]{40}', v) for k, v in contains.items())
    assert {k.split()[0] for k in contains} == {'#3315', '#3320', '#3327', '#3328'}
    assert contains['#3315 0072_traveler_profile'] == 'd91f543f3c61638ad0d8abd6736d839f9a0510ea'
    assert f'-eq {len(contains)} ]]' in S25_GATE and 'S25 list must have 4 merges' in S25_GATE
    assert 'DIR=/srv/g2c-beta/probes/step72-release-2026MMDD' in S25_GATE and 'step72-release-20261[12][0-9]{2}$' in S25_GATE
    # 72 is no chain: SOURCE must carry this chain table, which has no 72
    line = next(l for l in at_s25('deploy/hk/schema_chain.py').splitlines() if l.startswith('CHAIN_FROM='))
    assert f"grep -qx '{line}'" in S25_GATE and '72:' not in line
    # and SOURCE carries the reviewed schema_chain.py byte for byte, and moves forward from the live source
    blob = subprocess.check_output(['git', 'rev-parse', S25_SOURCE + ':deploy/hk/schema_chain.py'],
                                   cwd=ROOT, text=True).strip()
    assert f'CHAIN_BLOB={blob}\n' in S25_GATE and '"$SOURCE:deploy/hk/schema_chain.py") == "$CHAIN_BLOB" ]]' in S25_GATE
    assert 'merge-base --is-ancestor "$OLD" "$SOURCE"' in S25_GATE
    assert 'merge-base --is-ancestor "$FIXED_BY" "$SOURCE"' in S25_GATE
    assert 'CONTENT_B' not in S25_GATE and 'content_b' not in S25_GATE


def test_program_refuses_a_gate_without_exactly_the_s25_list(tmp_path):
    """Was test_program_refuses_a_gate_without_exactly_the_s24_list; the S24 list itself is now a wrong list."""
    module = program_module(S25_PROGRAM)
    contains = dict(module['SOURCE_CONTAINS'])
    s24 = ast.literal_eval([n.value for n in ast.parse(S24_PROGRAM).body if isinstance(n, ast.Assign)
                            and [t.id for t in n.targets if isinstance(t, ast.Name)] == ['SOURCE_CONTAINS']][0])
    for wrong in (dict(contains, content_b='d' * 40), {k: v for k, v in list(contains.items())[1:]},
                  dict(contains, **{'#3315 0072_traveler_profile': 'e' * 40}), s24, None):
        with pytest.raises(ValueError, match='exact S25 source list'):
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
S24_SOURCE = '59fef7826ece17bc5c2b2e063de4152eeb3e7414'
# The released step-24 program (67 -> 71), read from git: S25 replaced the file in place (coordinator 12-16, A).
S24_PROGRAM = subprocess.run(['git', '-C', str(ROOT), 'show', S24_SOURCE + ':deploy/release-tools/step-release-program.py'],
                             capture_output=True, text=True, check=True).stdout


def test_the_s24_and_s21_lists_are_held_by_the_live_source():
    """Was test_the_s21_list_is_held_by_the_s24_list_through_constants. S25's OLD is the live S24 source 59fef782, which
    the gate requires to be an ancestor of SOURCE: it contains the ten S24 merges and S23 4d5cebfe, which contains the
    18 of S21 (CI checks out full history)."""
    s24 = ast.literal_eval([n.value for n in ast.parse(S24_PROGRAM).body if isinstance(n, ast.Assign)
                            and [t.id for t in n.targets if isinstance(t, ast.Name)] == ['SOURCE_CONTAINS']][0])
    def ancestor(a, b):
        return subprocess.run(['git', '-C', str(ROOT), 'merge-base', '--is-ancestor', a, b]).returncode == 0
    assert len(s24) == 10 and all(ancestor(sha, S24_SOURCE) for sha in s24.values())
    assert ancestor(S23_SOURCE, S24_SOURCE)
    assert all(ancestor(sha, S23_SOURCE) for sha in S21_LIST)
    assert len(set(S21_LIST)) == 18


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


def test_the_76_chain_from_72():
    assert schema_chain.signed_anchors(76) == [60, 61, 62, 63, 67, 71, 72, 76]
    assert schema_chain.prior_anchors(76) == [59, 60, 61, 62, 63, 67, 71, 72]
    assert schema_chain.chain_versions(76) == [73, 74, 75, 76]
    assert demo_schema._previous(76) == list(range(1, 73))
    assert demo_schema._supported(76)
    assert demo_schema.single_command(['--target', '76']) == ('target', 76)
    assert demo_schema.single_command(['--check-rollback', '76']) == ('check-rollback', 76)
    assert demo_schema.single_command(['--resume-schema76']) == ('resume-schema', 76)
    for inner in (73, 74, 75):
        assert not demo_schema._supported(inner)
        for args in (['--target', str(inner)], ['--check-rollback', str(inner)], [f'--resume-schema{inner}']):
            assert demo_schema.single_command(args) is None
        with pytest.raises(ValueError, match=f'HK schema{inner} cutover incomplete'):
            schema_chain.signed_anchors(inner)
        with pytest.raises(ValueError, match='explicit Demo schema resume required'):
            demo_schema.resume_schema(None, None, target=inner)
        with pytest.raises(ValueError, match='cutover incomplete'):
            demo_schema.rollback_step_rows(None, inner)


def test_s26_six_blockers_share_one_statement_snapshot():
    from unittest.mock import Mock

    targets = [76, 75, 74, 73]
    predicates = [(v, name, query) for v in targets for name, query in demo_schema.ROLLBACK_RETAINED[v]]
    assert len(predicates) == 6
    db = Mock()
    db.execute.return_value.fetchone.return_value = (0,) * 6
    counts = demo_schema.rollback_step_rows(db, 76)
    assert list(counts) == targets
    assert counts == {v: dict.fromkeys(dict(demo_schema.ROLLBACK_RETAINED[v]), 0) for v in targets}
    db.execute.assert_called_once()
    assert db.execute.call_args.args[0].as_string() == 'SELECT ' + ', '.join(f'({sql})' for _, _, sql in predicates)
    for index, (version, _, _) in enumerate(predicates):
        for value, reason in [(1, 'tables_hold_rows'), (None, 'requires_full_visibility_and_fresh_snapshot')]:
            db.reset_mock()
            db.execute.return_value.fetchone.return_value = tuple(value if i == index else 0 for i in range(6))
            with pytest.raises(ValueError, match=f'rollback{version}_{reason}'):
                demo_schema.rollback_step_rows(db, 76)
            db.execute.assert_called_once()


def test_s26_source_chain_and_gate_must_ship_together():
    module = program_module(S26_PROGRAM)
    assert (module['FROM'], module['TARGET']) == (72, 76)
    assert module['CHAIN_EXPECTED'] == [72, [73, 74, 75, 76]]
    assert 'schema_chain.chain_versions(76)' in module['CHAIN_PROGRAM']
    assert 'demo_schema.rollback_step_rows(db,76)' in module['QUALIFY']
    assert 'schema_chain.signed_anchors(76)' in module['QUALIFY']
    assert module['READBACK_72'] == program_module(S25_PROGRAM)['READBACK']
    assert module['READBACK'].keys() >= module['READBACK_72'].keys()
    line = next(l for l in at_s26('deploy/hk/schema_chain.py').splitlines() if l.startswith('CHAIN_FROM='))
    blob = subprocess.check_output(['git', 'rev-parse', S26_SOURCE + ':deploy/hk/schema_chain.py'],
                                   cwd=ROOT, text=True).strip()
    assert f"grep -qx '{line}'" in S26_GATE and '76:72' in line
    assert f'CHAIN_BLOB={blob}\n' in S26_GATE and '"$SOURCE:deploy/hk/schema_chain.py") == "$CHAIN_BLOB" ]]' in S26_GATE
    assert 'merge-base --is-ancestor "$OLD" "$SOURCE"' in S26_GATE
    assert 'merge-base --is-ancestor "$FIXED_BY" "$SOURCE"' in S26_GATE
    assert 'CONTENT_B' not in S26_GATE and 'content_b' not in S26_GATE


def test_the_84_chain_from_81(tmp_path, monkeypatch):
    from unittest.mock import Mock

    assert schema_chain.CHAIN_FROM[84] == 81 and 82 not in schema_chain.CHAIN_FROM and 83 not in schema_chain.CHAIN_FROM
    assert schema_chain.signed_anchors(84) == [60, 61, 62, 63, 67, 71, 72, 76, 77, 78, 79, 80, 81, 84]
    assert schema_chain.signed_anchors(85) == [60, 61, 62, 63, 67, 71, 72, 76, 77, 78, 79, 80, 81, 84, 85]
    assert schema_chain.prior_anchors(84) == [59, 60, 61, 62, 63, 67, 71, 72, 76, 77, 78, 79, 80, 81]
    assert schema_chain.prior_anchors(85) == [59, 60, 61, 62, 63, 67, 71, 72, 76, 77, 78, 79, 80, 81, 84]
    assert schema_chain.chain_versions(84) == [82, 83, 84]
    assert schema_chain.inside_chain(82) and schema_chain.inside_chain(83)
    assert not any(schema_chain.inside_chain(v) for v in (81, 84, 85))
    assert demo_schema._supported(84)
    assert demo_schema._previous(84) == list(range(1, 82))
    assert demo_schema.single_command(['--target', '84']) == ('target', 84)
    assert demo_schema.single_command(['--check-rollback', '84']) == ('check-rollback', 84)
    assert demo_schema.single_command(['--resume-schema84']) == ('resume-schema', 84)
    for inner in (82, 83):
        assert not demo_schema._supported(inner)
        for args in (['--target', str(inner)], ['--check-rollback', str(inner)], [f'--resume-schema{inner}']):
            assert demo_schema.single_command(args) is None, args
        with pytest.raises(ValueError, match=f'HK schema{inner} cutover incomplete'):
            schema_chain.signed_anchors(inner)
        with pytest.raises(ValueError, match='explicit Demo schema resume required'):
            demo_schema.resume_schema(None, None, target=inner)
        with pytest.raises(ValueError, match='cutover incomplete'):
            demo_schema.rollback_step_rows(None, inner)

    # rollback_step_rows(db, 84) inspects 84 -> 83 -> 82 newest first.
    db = Mock()
    db.execute.side_effect = [
        Mock(fetchone=lambda: (0,)),
        Mock(fetchone=lambda: (0, 0)),
        Mock(fetchone=lambda: (0, 0, 0, 0, 0)),
    ]
    counts = demo_schema.rollback_step_rows(db, 84)
    assert list(counts) == [84, 83, 82]
    assert counts == {
        84: {'cj_v4_restore_fence_pin': 0},
        83: {'cj_v4_payload_registry': 0, 'cj_v4_revoked_root': 0},
        82: {
            'cj_turn_event': 0,
            'cj_turn_binding': 0,
            'cj_decision_slot': 0,
            'cj_focus_frame': 0,
            'cj_dialogue_episode': 0,
        },
    }
    assert db.execute.call_count == 3

    seen = []
    monkeypatch.setattr(demo_schema, 'rollback_rows', lambda conn, version: seen.append(version) or {})
    assert list(demo_schema.rollback_step_rows(None, 84)) == [84, 83, 82] and seen == [84, 83, 82]

    # Unexpected intermediate anchors (82/83) must be refused before upgrading to 84.
    monkeypatch.setattr(demo_schema, '_require_original_schema55', lambda control, lineage: None)
    for inner in (82, 83):
        control = tmp_path / f'ctrl-{inner}'
        control.mkdir()
        (control / f'demo-schema{inner}.json').write_text('{}')
        with pytest.raises(ValueError, match=f'unexpected intermediate anchor for schema{inner}'):
            demo_schema._require_original_schema(control, 'lin-1', 84)

    # 0082..0084 add no new roles; pre-existing gated and workbench RO roles are checked only (apply=False).
    role_calls = []
    monkeypatch.setattr(demo_schema, '_check_nologin_or_marked',
                        lambda conn, role, **kw: role_calls.append((role, kw['apply'])))
    demo_schema._login_gated_roles_nologin(None, 84, applying=True, control=None, lineage='L')
    demo_schema._workbench_ro_roles_nologin(None, 84, applying=True, control=None, lineage='L')
    assert role_calls == [
        ('cj_signin_admin', False),
        ('cj_signin_worker', False),
        ('cj_ops_feedback_ro', False),
        ('cj_ops_metrics_ro', False),
    ]


def test_s26_daily_backup_requires_the_original_chain_start(tmp_path, monkeypatch):
    control = tmp_path / 'control'
    root = tmp_path / 'backups'
    versions = list(range(1, 77))
    base = root / 'demo-schema76'
    marker = dict(state='COMPLETE', lineage='original', dump_sha256='test', from_version=72)
    signed = {
        root / 'previous' / 'manifest.json': dict(schema=versions[:72], lineage='original', fences={'memory': ['a']}),
        base / 'manifest.json': dict(schema=versions, lineage='original', fences={'memory': ['a']}, dump_sha256='test'),
        control / 'demo-schema76.json': marker,
    }
    monkeypatch.setattr(demo_schema.checkpoint, 'verified', signed.__getitem__)
    monkeypatch.setattr(demo_schema.checkpoint, 'versions', lambda: versions)
    monkeypatch.setattr(demo_schema, 'local_database_target', lambda: True)
    assert demo_schema.daily_base(control, root, 'previous') == base
    for wrong in (71, 75, None):
        marker['from_version'] = wrong
        with pytest.raises(ValueError, match='original signed Demo backup base required'):
            demo_schema.daily_base(control, root, 'previous')
