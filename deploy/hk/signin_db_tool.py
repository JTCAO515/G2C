"""Formal sign-in database tool for the Hong Kong PG container (runbook signin-hk-runbook-open; C9 review P1-1, P1-2).

Runs inside g2c-beta-postgres-1 with the operator connection of /local-pg/local-db.env, like
jt-workbench/database.py; standalone (psycopg and the standard library only), because it is passed with
`python -B -c "$(cat ...)"`. One JSON request on stdin:

  {"action":"readback"}                          read-only; prints numbers, booleans and role names only
  {"action":"open","role":R,"password":P}        R gets LOGIN and a SCRAM verifier computed here (never the text),
                                                 then one real login as R; if that fails R is closed again
  {"action":"close","role":R}                    R back to NOLOGIN PASSWORD NULL; its sessions are ended
  {"action":"pool_memory","subjects":[S...],"single":S|null}
                                                 read-only (#3019): Memory rows of the formal pool accounts, counts only

`open` and `close` are driven by deploy/release-tools/s-signin-hk.py, which makes the password, writes the
connection line into worker.env and never prints it. No credential, email, digest or row content is ever printed.
"""
import json
from pathlib import Path
import re
import secrets
import sys

import psycopg
from psycopg import sql

# Login-gated roles and the worker.env name of their connection (kept equal to demo_schema.LOGIN_GATED_ROLES and
# deploy/hk/configuration.py FORMAL_SIGNIN_WORKER by deploy/tests/test_signin_hk_tools.py).
ROLES = {'cj_signin_worker': 'CJ_SIGNIN_WORKER_URI', 'cj_signin_admin': 'CJ_SIGNIN_ADMIN_URI'}
PASSWORD = re.compile(r'[A-Za-z0-9_-]{43}')  # secrets.token_urlsafe(32), as local_postgres.py makes for the others
ATTRIBUTES = 'rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls'


def operator():
    for line in Path('/local-pg/local-db.env').read_text().splitlines():
        name, _, value = line.partition('=')
        if name == 'CJ_SUPABASE_OPERATOR_URI':
            return psycopg.connect(value, autocommit=True)
    raise RuntimeError('local database operator unavailable')


def _require_operator(db):
    if db.execute("SELECT current_database(), current_setting('is_superuser')").fetchone() != ('postgres', 'on'):
        raise RuntimeError('local PostgreSQL operator required')


def _table(db, name):
    return db.execute('SELECT to_regclass(%s)', (name,)).fetchone()[0] is not None


def hba(db):
    """pg_hba_file_rules (the file on disk): error count, the first catch-all local reject, and every rule naming a
    gated role (database, users, method and whether it comes before that reject)."""
    errors = db.execute('SELECT count(*) FROM pg_hba_file_rules WHERE error IS NOT NULL').fetchone()[0]
    reject = db.execute("SELECT min(rule_number) FROM pg_hba_file_rules WHERE type='local' AND database=ARRAY['all'] "
                        "AND user_name=ARRAY['all'] AND auth_method='reject'").fetchone()[0]
    rules = {}
    for role in ROLES:
        rows = db.execute('SELECT rule_number,type,database,user_name,auth_method FROM pg_hba_file_rules '
                          'WHERE %s=ANY(user_name) ORDER BY rule_number', (role,)).fetchall()
        rules[role] = [dict(type=t, database=d, users=u, method=m, before_reject=reject is not None and n < reject)
                       for n, t, d, u, m in rows]
    return dict(errors=errors, local_reject_rule=reject, rules=rules)


def roles(db):
    out = {}
    for role in ROLES:
        row = db.execute(f'SELECT rolcanlogin,{ATTRIBUTES},rolpassword IS NOT NULL FROM pg_authid WHERE rolname=%s',
                         (role,)).fetchone()
        sessions = db.execute('SELECT count(*) FROM pg_stat_activity WHERE usename=%s', (role,)).fetchone()[0]
        out[role] = (dict(exists=False) if row is None else
                     dict(exists=True, login=row[0], elevated=any(row[1:6]), has_password=row[6], sessions=sessions))
    return out


def readback(db):
    with db.transaction():
        db.execute('SET TRANSACTION READ ONLY')
        versions = [v for v, in db.execute('SELECT version FROM cj.schema_migrations ORDER BY version').fetchall()]
        out = dict(schema=dict(latest=max(versions, default=0), count=len(versions),
                               contiguous=versions == list(range(1, len(versions) + 1))),
                   roles=roles(db), hba=hba(db))
        counts = {}
        if _table(db, 'public.cj_signin_pool'):
            counts['pool'] = dict(db.execute('SELECT state,count(*) FROM public.cj_signin_pool GROUP BY state').fetchall())
            counts['pool_profiles'] = db.execute(
                "SELECT count(*) FROM public.cj_message_context_profile p JOIN public.cj_signin_pool s USING (scope) "
                "WHERE p.version='message-travel.1'").fetchone()[0]
            counts['identity'] = dict(db.execute(
                'SELECT provider,count(*) FROM public.cj_signin_identity GROUP BY provider').fetchall())
            counts['challenge'] = dict(db.execute(
                'SELECT kind,count(*) FROM public.cj_signin_challenge GROUP BY kind').fetchall())
            counts['challenge_past_retention'] = db.execute(
                "SELECT count(*) FROM public.cj_signin_challenge WHERE expires_at < clock_timestamp()-interval '24 hours'"
            ).fetchone()[0]
            counts['revocation'] = dict(db.execute(
                "SELECT CASE WHEN done_at IS NULL THEN 'pending' ELSE 'done' END,count(*) "
                'FROM public.cj_signin_revocation GROUP BY 1').fetchall())
        if _table(db, 'public.cj_message_delivery') and _table(db, 'public.cj_run_record'):
            # The two counts assembly_profiles.inspect() refuses on: pool building needs both at 0 (v4 review P2-4).
            counts['in_flight'] = dict(
                deliveries=db.execute('SELECT count(*) FROM public.cj_message_delivery WHERE NOT acknowledged').fetchone()[0],
                runs=db.execute("SELECT count(*) FROM public.cj_run_record WHERE status IN ('queued','running')").fetchone()[0])
        if _table(db, 'public.cj_signin_password'):
            counts['password'] = db.execute('SELECT count(*) FROM public.cj_signin_password').fetchone()[0]
        out['signin'] = counts
    return out


# #3019 (coordinator 993): Memory rows of the formal sign-in pool accounts, for C9's read-back before and after
# CJ_SIGNIN_POOL_MEMORY_OFF. Counts only: never a text, an item id, a subject or a scope. The subjects come from
# common.env's CJ_SIGNIN_POOL_SUBJECTS_JSON (s-signin-hk.py pool-memory reads it on the host).
POOL_SUBJECT = re.compile(r'm4-synthetic-demo-[a-z0-9]{12}')   # == deploy/hk/plugin_roster.py POOL_SUBJECT
MAX_POOL_SUBJECTS = 256
# The application's account scope (cj_api.local_app ISSUER and scope_for): this tool runs standalone in the PG container
# and cannot import it, so it is copied; deploy/tests/test_signin_pool_memory_count.py keeps the two equal.
ISSUER = 'https://local.g2c.invalid'


def scope_for(subject):
    return 'local:' + ISSUER + ':' + subject


ITEM_STATUSES = ('active', 'candidate', 'disabled', 'withdrawn')            # cj_memory_item.status (memory schema)
JOB_STATES = ('pending', 'inflight', 'unknown', 'completed', 'cancelled', 'failed')   # cj_memory_history_job (0034)
DECISIONS = ('confirm', 'reject')                                           # cj_memory_history_candidate_action (0037)
# Every statement the count runs; all SELECT (a test checks), inside one READ ONLY transaction.
POOL_MEMORY_SQL = dict(
    sees_every_scope='SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user',
    items='SELECT status, count(*) FROM public.cj_memory_item WHERE scope = ANY(%s) GROUP BY status',
    jobs='SELECT state, count(*) FROM public.cj_memory_history_job WHERE scope = ANY(%s) GROUP BY state',
    decisions=('SELECT operation, count(*) FROM public.cj_memory_history_candidate_action WHERE scope = ANY(%s) '
               'GROUP BY operation'),
    with_items='SELECT count(DISTINCT scope) FROM public.cj_memory_item WHERE scope = ANY(%s)',
    with_any=('SELECT count(*) FROM (SELECT scope FROM public.cj_memory_item WHERE scope = ANY(%s) '
              'UNION SELECT scope FROM public.cj_memory_history_job WHERE scope = ANY(%s) '
              'UNION SELECT scope FROM public.cj_memory_history_candidate_action WHERE scope = ANY(%s)) AS s'))


def _by(rows, names):
    """{name: count} over the fixed names; any other value (none exists today) is counted as `other`, never shown."""
    out = dict.fromkeys(names, 0)
    for name, count in rows:
        key = name if name in names else 'other'
        out[key] = out.get(key, 0) + count
    return out


def _pool_group(db, scopes):
    sql_ = POOL_MEMORY_SQL
    return dict(accounts=len(scopes),
                accounts_with_items=db.execute(sql_['with_items'], (scopes,)).fetchone()[0],
                accounts_with_any_memory_row=db.execute(sql_['with_any'], (scopes, scopes, scopes)).fetchone()[0],
                items=_by(db.execute(sql_['items'], (scopes,)).fetchall(), ITEM_STATUSES),
                extraction_jobs=_by(db.execute(sql_['jobs'], (scopes,)).fetchall(), JOB_STATES),
                decisions=_by(db.execute(sql_['decisions'], (scopes,)).fetchall(), DECISIONS))


def _check_pool(subjects, single):
    if (type(subjects) is not list or len(subjects) > MAX_POOL_SUBJECTS
            or any(type(s) is not str or POOL_SUBJECT.fullmatch(s) is None for s in subjects)
            or len(set(subjects)) != len(subjects)):
        raise ValueError('pool roster of distinct pool subjects required')
    if single is not None and (type(single) is not str or single not in subjects):
        raise ValueError('single subject not in the pool roster')


def pool_memory(db, subjects, single):
    """Counts of the pool accounts' Memory rows. `single` (a subject on the roster, or None) is counted on its own and
    left out of `others`; its name is never returned. Items are counted by status (a Lio suggestion is an item with
    status `candidate`), extraction jobs by state, suggestion decisions by operation."""
    _check_pool(subjects, single)
    groups = {'pool': subjects} if single is None else {'single': [single],
                                                        'others': [s for s in subjects if s != single]}
    with db.transaction():
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        db.execute("SET LOCAL statement_timeout = '30s'")
        # FORCE RLS hides every row from a role that is neither superuser nor BYPASSRLS: refuse instead of counting 0.
        if db.execute(POOL_MEMORY_SQL['sees_every_scope']).fetchone() != (True,):
            raise RuntimeError('role does not see every scope')
        counted = {name: _pool_group(db, [scope_for(s) for s in members]) for name, members in groups.items()}
    return dict(version='G2C-signin-pool-memory-count.1', roster_accounts=len(subjects), groups=counted)


def _gated(db, role):
    if role not in ROLES:
        raise ValueError('login-gated role required')
    row = db.execute(f'SELECT rolcanlogin,{ATTRIBUTES} FROM pg_roles WHERE rolname=%s', (role,)).fetchone()
    if row is None:
        raise RuntimeError('role not created by its migration yet')
    if any(row[1:]):
        raise RuntimeError('unexpected privileges on a login-gated role')
    return row[0]


def open_login(db, role, password):
    if type(password) is not str or PASSWORD.fullmatch(password) is None:
        raise ValueError('generated password required')
    if _gated(db, role):
        raise RuntimeError('role already has LOGIN; close it first')
    rules = hba(db)
    if (rules['errors'] != 0 or rules['local_reject_rule'] is None
            or rules['rules'][role] != [dict(type='local', database=['postgres'], users=[role], method='scram-sha-256',
                                             before_reject=True)]):
        raise RuntimeError('exactly one local postgres scram-sha-256 rule for the role, before the reject, required')
    with db.transaction():
        db.execute("SET LOCAL log_statement = 'none'")
        db.execute("SET LOCAL log_min_error_statement = 'panic'")
        # Nor through duration or sampling logs (v4 review P3-5); the verifier is not the password, but stays out too.
        db.execute("SET LOCAL log_min_duration_statement = -1")
        db.execute("SET LOCAL log_min_duration_sample = -1")
        db.execute("SET LOCAL log_transaction_sample_rate = 0")
        verifier = db.pgconn.encrypt_password(password.encode(), role.encode(), b'scram-sha-256').decode()
        db.execute(sql.SQL('ALTER ROLE {} LOGIN PASSWORD {}').format(sql.Identifier(role), sql.Literal(verifier)))
    try:
        if _gated(db, role) is not True:
            raise RuntimeError('LOGIN not recorded')
        # pg_hba_file_rules shows the file on disk, not the rules in force: only a real login over the same socket
        # proves the reloaded rule and the password together (C9 review P2-6).
        if _login_as(db, role, password) != (role, role):
            raise RuntimeError('login check returned another user')
        # And the rule asks for this password, not any (#2554 review P3-3): a wrong one must be refused.
        try:
            _login_as(db, role, secrets.token_urlsafe(32))
        except psycopg.OperationalError:
            pass
        else:
            raise RuntimeError('a wrong password logged in')
    except BaseException:
        close_login(db, role)
        raise RuntimeError('login check failed; the role is NOLOGIN again') from None
    return dict(role=role, login=True, login_checked=True)


def _login_as(db, role, password):
    """One connection as `role` over the operator's own socket (no network in this container)."""
    with psycopg.connect(host=db.info.host, port=db.info.port, dbname='postgres', user=role, password=password,
                         sslmode='disable', connect_timeout=5, autocommit=True) as probe:
        return probe.execute('SELECT current_user, session_user').fetchone()


def close_login(db, role):
    _gated(db, role)
    db.execute(sql.SQL('ALTER ROLE {} NOLOGIN PASSWORD NULL').format(sql.Identifier(role)))
    for pid, in db.execute('SELECT pid FROM pg_stat_activity WHERE usename=%s', (role,)).fetchall():
        db.execute('SELECT pg_terminate_backend(%s,5000)', (pid,)).fetchone()
    if _gated(db, role) is not False:
        raise RuntimeError('NOLOGIN not recorded')
    return dict(role=role, login=False)


def run(request, connect=operator):
    if type(request) is not dict or request.get('action') not in ('readback', 'open', 'close', 'pool_memory'):
        raise ValueError('explicit action required')
    expected = {'readback': {'action'}, 'open': {'action', 'role', 'password'}, 'close': {'action', 'role'},
                'pool_memory': {'action', 'subjects', 'single'}}
    if set(request) != expected[request['action']]:
        raise ValueError('exact request required')
    if request['action'] == 'pool_memory':
        _check_pool(request['subjects'], request['single'])   # before any connection
    with connect() as db:
        _require_operator(db)
        if request['action'] == 'readback':
            return readback(db)
        if request['action'] == 'pool_memory':
            return pool_memory(db, request['subjects'], request['single'])
        if request['action'] == 'open':
            return open_login(db, request['role'], request['password'])
        return close_login(db, request['role'])


if __name__ == '__main__':
    try:
        # 65536: a pool_memory request carries up to 256 subjects (#3019); every other request is far smaller.
        print(json.dumps(run(json.loads(sys.stdin.read(65536))), sort_keys=True, separators=(',', ':')))
    except (psycopg.Error, OSError, ValueError, RuntimeError, KeyError) as error:
        # The message names the failed condition; psycopg errors are reduced to their class (no statement text).
        detail = type(error).__name__ if isinstance(error, psycopg.Error) else str(error)
        print(json.dumps(dict(result='SIGNIN_DB_TOOL_REFUSED', detail=detail)), file=sys.stderr)
        raise SystemExit(1) from None
