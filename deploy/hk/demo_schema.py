"""One reviewed additive local PG upgrade, followed by a new signed backup base."""
import os
from pathlib import Path
import re
import sys
from uuid import uuid4

import psycopg
from psycopg import sql

import migrate
from . import checkpoint,demo_period_extension,demo_quota,local_postgres,schema,staging
from .schema_chain import CHAIN_FROM,FIRST_SINGLE,chain_versions,inside_chain,prior_anchors
from .configuration import load_secret_environment,local_database_target


def schema_anchor(target):
    return f'demo-schema{target}'


def _require_idle(db):
    if db.execute("SELECT (SELECT count(*) FROM cj_message_delivery WHERE NOT acknowledged),"
                  "(SELECT count(*) FROM cj_run_record WHERE status IN ('queued','running'))").fetchone()!=(0,0):
        raise ValueError('original application work still in flight')


V4_REVOKED_ROOT_SCHEMA=83


def _expected_upgrade_fences(original_fences,prior_versions,target_versions):
    """Expected post-upgrade fence state: identical bytes on every pre-existing fence, plus an empty
    cj_v4_revoked_root key ONLY when this upgrade newly applies migration 0083."""
    expected=dict(original_fences)
    if (V4_REVOKED_ROOT_SCHEMA not in prior_versions
            and V4_REVOKED_ROOT_SCHEMA in target_versions
            and 'cj_v4_revoked_root' not in expected):
        expected['cj_v4_revoked_root']=[]
    return expected


def _daily_base_fences_valid(prior_fences,manifest_fences,prior_schema,current_schema):
    prior_keys=set(prior_fences)
    manifest_keys=set(manifest_fences)
    if not prior_keys<=manifest_keys:
        return False
    allowed_extra=({'cj_v4_revoked_root'}-prior_keys
                   if V4_REVOKED_ROOT_SCHEMA not in prior_schema and V4_REVOKED_ROOT_SCHEMA in current_schema
                   else set())
    if manifest_keys-prior_keys!=allowed_extra:
        return False
    if (allowed_extra=={'cj_v4_revoked_root'}
            and current_schema and V4_REVOKED_ROOT_SCHEMA in chain_versions(current_schema[-1])
            and manifest_fences['cj_v4_revoked_root']!=[]):
        return False
    return all(set(prior_fences[name])<=set(manifest_fences[name]) for name in prior_keys)


def _complete(marker,manifest,intent,*,prior_versions=None,target_versions=None):
    target_versions=manifest['schema'] if target_versions is None else target_versions
    if not target_versions or inside_chain(target_versions[-1]):
        raise ValueError('Demo upgrade target inside chain')
    if target_versions[-1] in CHAIN_FROM and intent.get('from_version')!=CHAIN_FROM[target_versions[-1]]:
        raise ValueError('Demo upgrade chain origin mismatch')
    prior_versions=_previous(target_versions[-1]) if prior_versions is None else prior_versions
    expected_fences=_expected_upgrade_fences(intent['original_fences'],prior_versions,target_versions)
    if manifest['fences']!=expected_fences or manifest['lineage']!=intent['lineage']:
        raise ValueError('Demo upgrade fence state changed')
    complete=dict(state='COMPLETE',lineage=manifest['lineage'],
        dump_sha256=manifest['dump_sha256'],original_fences=intent['original_fences'])
    if 'quota_policy_sha256' in intent:
        complete['quota_policy_sha256']=intent['quota_policy_sha256']
    if 'from_version' in intent:
        complete['from_version']=intent['from_version']
    checkpoint.atomic(marker,complete)


def _preserve_unpublished(path):
    path.rename(path.with_name(f'{path.name}.unpublished-{uuid4().hex}'))
    checkpoint.local.sync_directory(path.parent)


def _original_latest(control):
    path=control/'latest.json'
    return checkpoint.verified(path) if path.exists() else None


def _require_original_schema53(control,lineage):
    for target,name in ((52,'quota'),(53,'wire-origin')):
        prior=checkpoint.verified(control/(schema_anchor(target)+'.json'))
        if prior['state']!='COMPLETE' or prior['lineage']!=lineage:
            raise ValueError(f'complete original {name} upgrade before schema54')


def _require_original_schema54(control,lineage):
    _require_original_schema53(control,lineage)
    prior=checkpoint.verified(control/'demo-schema54.json')
    if prior['state']!='COMPLETE'or prior['lineage']!=lineage:
        raise ValueError('complete original exploration-origin upgrade before schema55')


# Reviewed multi-step upgrades (schema_chain.CHAIN_FROM): the 58.1 release carries 0056-0059 (#1769 #1770 #1771
# #1727) on a host at 55, S21 carries 0064-0067 on a host at 63, S24 carries 0068-0071 at 67, S26 carries 0073-0076
# at 72, and Build 109 carries 0082-0084 at 81. Every
# original image accepts exactly its own chain, so each chain is applied together under one signed anchor instead of
# one image per migration.


def _require_original_schema55(control,lineage):
    _require_original_schema54(control,lineage)
    prior=checkpoint.verified(control/'demo-schema55.json')
    if prior['state']!='COMPLETE'or prior['lineage']!=lineage:
        raise ValueError('complete original native4 accounting upgrade before schema59')


# After the 55 -> 59 chain, every later migration is appended one at a time (0060 #1973, 0061 #1994, ...): one
# image, one signed anchor demo-schemaN, from N-1 (schema_chain.FIRST_SINGLE), except a reviewed chain (63 -> 67, 67 -> 71, 72 -> 76, 81 -> 84).
# 0062 relaxes the Demo invitation bound; the same step gives existing Demo accounts the extension period's ledger.
EXTENSION_SCHEMA=62


def _require_original_schema(control,lineage,target):
    """Every original anchor below a target >= 60: 52..55, the 59 chain from 55, then each later anchor below
    `target` (a version inside a chain has none: 64..66 for the 67 chain, 68..70 for the 71 chain, 73..75 for the 76 chain, 82..83 for the 84 chain)."""
    _require_original_schema55(control,lineage)
    if target in CHAIN_FROM:
        for version in chain_versions(target)[:-1]:
            marker=control/(schema_anchor(version)+'.json')
            if marker.exists() or marker.is_symlink():
                raise ValueError(f'unexpected intermediate anchor for schema{version}')
    for prior_target in prior_anchors(target):
        prior=checkpoint.verified(control/(schema_anchor(prior_target)+'.json'))
        if (prior['state']!='COMPLETE' or prior['lineage']!=lineage
                or prior.get('from_version')!=CHAIN_FROM.get(prior_target)):
            raise ValueError(f'complete original schema{prior_target} upgrade before schema{target}')


def _supported(target):
    return target in (49,50,51,52,53,54,55,59) or (target>=FIRST_SINGLE and not inside_chain(target))


def _previous(target):
    return list(range(1,CHAIN_FROM.get(target,target-1)+1))


def _ops_console_nologin(db,*,apply):
    """0058 creates cj_ops_console LOGIN for local runtimes; Hong Kong keeps it NOLOGIN.

    Same rule as schema.application_roles for restores: the role exists only so the committed
    grants apply, with no login, pg_hba/pg_ident entry or credential (JT stop point, #1925).
    """
    if apply:db.execute('ALTER ROLE cj_ops_console NOLOGIN')
    if db.execute("SELECT rolcanlogin FROM pg_roles WHERE rolname='cj_ops_console'").fetchall()!=[(False,)]:
        raise ValueError('HK operations console role must stay NOLOGIN')


SIGNIN_SCHEMA=63


# Roles Hong Kong creates NOLOGIN (role -> the migration that creates it). JT may later open one: a login, a
# credential and a pg_hba line are JT's step (runbook signin-hk-runbook-open, step 1). Add a role here with its
# migration; require_login_gated_roles and the release program then cover it.
SIGNIN_ADMIN_SCHEMA=66
LOGIN_GATED_ROLES={'cj_signin_worker':SIGNIN_SCHEMA,'cj_signin_admin':SIGNIN_ADMIN_SCHEMA}
# #3650 F1-3 (0080): read-only workbench host-socket roles kept separate from LOGIN_GATED_ROLES so formal sign-in
# worker tools (s-signin-hk.py / signin_db_tool.py) stay strictly scoped to worker.env roles. Both stay NOLOGIN in
# Hong Kong until JT provisions credentials and records a signed role-login marker via mark_role_login.
WORKBENCH_RO_SCHEMA=80
WORKBENCH_RO_ROLES={'cj_ops_metrics_ro':WORKBENCH_RO_SCHEMA,'cj_ops_feedback_ro':WORKBENCH_RO_SCHEMA}
ACCOUNT_ROSTER_SCHEMA=81
ROLE_LOGIN_VERSION='g2c-role-login.1'


def role_login_marker(control,role):
    return Path(control)/f'role-login-{role}.json'


def _role_login_opened(control,role,lineage):
    """True only when JT's login step left a signed marker for this role and this lineage."""
    path=None if control is None else role_login_marker(control,role)
    if path is None or not path.exists():return False
    value=checkpoint.verified(path)
    if set(value)!={'version','role','lineage','opened_at'} or value['version']!=ROLE_LOGIN_VERSION or value['role']!=role:
        raise ValueError('signed role login marker required')
    return value['lineage']==lineage


def _check_nologin_or_marked(db,role,*,apply,control=None,lineage=None,registry):
    """A gated role stays NOLOGIN in Hong Kong unless JT opened it: then a signed marker for this role and lineage
    (mark_role_login) lets later upgrades accept LOGIN too. Applying the migration that creates it forces NOLOGIN."""
    if role not in registry:raise ValueError('login-gated role required')
    if apply:db.execute(f'ALTER ROLE {role} NOLOGIN')  # role is one of the fixed registry names
    login=db.execute('SELECT rolcanlogin FROM pg_roles WHERE rolname=%s',(role,)).fetchall()
    if login==[(False,)]:return
    if not apply and login==[(True,)] and _role_login_opened(control,role,lineage):return
    raise ValueError(f'HK role {role} must stay NOLOGIN')


def _gated_role_nologin(db,role,*,apply,control=None,lineage=None):
    _check_nologin_or_marked(db,role,apply=apply,control=control,lineage=lineage,registry=LOGIN_GATED_ROLES)


def _workbench_ro_roles_nologin(db,target,*,applying,control,lineage):
    """0080 (#3650 F1-3): force cj_ops_metrics_ro and cj_ops_feedback_ro NOLOGIN when applying 0080; otherwise
    require NOLOGIN or LOGIN with a signed role-login marker for this lineage."""
    applied=chain_versions(target)
    for role,created in sorted(WORKBENCH_RO_ROLES.items()):
        if target>=created:
            _check_nologin_or_marked(db,role,apply=applying and created in applied,
                                     control=control,lineage=lineage,registry=WORKBENCH_RO_ROLES)


def require_workbench_ro_roles(db,control,lineage):
    """Check every existing 0080 read-only workbench role stays NOLOGIN or has a valid marker for this lineage."""
    for role in sorted(WORKBENCH_RO_ROLES):
        if db.execute('SELECT 1 FROM pg_roles WHERE rolname=%s',(role,)).fetchone() is not None:
            _check_nologin_or_marked(db,role,apply=False,control=control,lineage=lineage,registry=WORKBENCH_RO_ROLES)


def _signin_worker_nologin(db,*,apply,control=None,lineage=None):
    """0063 creates cj_signin_worker LOGIN for local runtimes; Hong Kong keeps it NOLOGIN (#1883).

    Same rule as cj_ops_console: the role exists only so the committed grants apply. A login and a
    credential for the signing worker are a later, separate JT step (ADR-0011, formal sign-in default off);
    after it, the signed marker of _gated_role_nologin lets later upgrades accept LOGIN.
    """
    _gated_role_nologin(db,'cj_signin_worker',apply=apply,control=control,lineage=lineage)


def _login_gated_roles_nologin(db,target,*,applying,control,lineage):
    """Every gated role whose migration is at or below `target`: forced NOLOGIN by the upgrade that applies the
    migration creating it (when `applying`: the step itself, or any migration of a chain, so the 67 chain from 63
    forces 0066's cj_signin_admin), otherwise NOLOGIN or LOGIN with its marker. Driven by LOGIN_GATED_ROLES only, so
    a new gated role (L3's 0066 cj_signin_admin) needs one registry entry here (#2549 review P2-2)."""
    applied=chain_versions(target)
    for role,created in sorted(LOGIN_GATED_ROLES.items()):
        if target>=created:
            _gated_role_nologin(db,role,apply=applying and created in applied,control=control,lineage=lineage)


def require_login_gated_roles(db,control,lineage):
    """Release-program check: every gated role that exists is NOLOGIN, or LOGIN with its marker for this lineage."""
    for role in sorted(LOGIN_GATED_ROLES):
        if db.execute('SELECT 1 FROM pg_roles WHERE rolname=%s',(role,)).fetchone() is not None:
            _gated_role_nologin(db,role,apply=False,control=control,lineage=lineage)


def mark_role_login(control,role):
    """Record JT's login step for a gated role (after ALTER ROLE ... LOGIN) for the current release lineage."""
    registry={**LOGIN_GATED_ROLES,**WORKBENCH_RO_ROLES}
    if role not in registry:raise ValueError('login-gated role required')
    if not local_database_target():raise ValueError('HK local Demo database required')
    control=Path(control)
    with checkpoint.lock(control),checkpoint.operator() as (db,_),db.transaction():
        db.execute('SET TRANSACTION READ ONLY')
        release=checkpoint.verified(control/'release.json')
        if (release.get('version')!='g2c-beta-release.1'
                or checkpoint.identity(db)!=(release['instance'],release['lineage'])
                or registry[role] not in migrate.applied(db)):
            raise ValueError('original release with the role migration required')
        if db.execute('SELECT rolcanlogin FROM pg_roles WHERE rolname=%s',(role,)).fetchall()!=[(True,)]:
            raise ValueError('JT login step for the role required first')
        opened=db.execute("SELECT to_char(clock_timestamp() AT TIME ZONE 'UTC','YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"')").fetchone()[0]
        checkpoint.atomic(role_login_marker(control,role),
                          dict(version=ROLE_LOGIN_VERSION,role=role,lineage=release['lineage'],opened_at=opened))


def require_account_provisioner(db):
    """0081 (#2563, ADR-0019): cj_account_provisioner is NOLOGIN everywhere with zero members and owns
    public.cj_account_provision_dynamic(text,timestamptz) with EXECUTE granted to cj_signin_worker alone."""
    if db.execute("SELECT rolcanlogin FROM pg_roles WHERE rolname='cj_account_provisioner'").fetchall()!=[(False,)]:
        raise ValueError('HK account provisioner role must stay NOLOGIN')
    if db.execute("SELECT count(*) FROM pg_auth_members WHERE roleid='cj_account_provisioner'::regrole "
                  "OR member='cj_account_provisioner'::regrole").fetchall()!=[(0,)]:
        raise ValueError('HK account provisioner role must have no members')
    schema.require_definer_functions(db,{ACCOUNT_ROSTER_SCHEMA})


def require_signin_email_match(db):
    """0066 (#1883 user admin P1): runs after _login_gated_roles_nologin, which already keeps cj_signin_admin NOLOGIN
    until JT opens it and C9 writes its role-login marker.

    cj_signin_email_match, owner of the email match function, is not gated: it is NOLOGIN everywhere, always, with no
    members; and the function keeps that owner, its fixed search_path and EXECUTE for cj_signin_admin alone.
    """
    if db.execute("SELECT rolcanlogin FROM pg_roles WHERE rolname='cj_signin_email_match'").fetchall()!=[(False,)]:
        raise ValueError('HK sign-in email match role must stay NOLOGIN')
    if db.execute("SELECT count(*) FROM pg_auth_members WHERE roleid='cj_signin_email_match'::regrole "
                  "OR member='cj_signin_email_match'::regrole").fetchall()!=[(0,)]:
        raise ValueError('HK sign-in email match role must have no members')
    schema.require_definer_functions(db,{SIGNIN_ADMIN_SCHEMA})


# Tables created by 0056-0059. Reverting 59 -> 55 drops them, so the Hong Kong rollback runbook
# first proves each is empty (JT stop point: deleting real HK user data, 2026-11-27).
ROLLBACK59_TABLES=('cj_service_request_scope','cj_service_request','cj_service_request_history',
    'cj_service_request_view','cj_service_message','cj_service_message_authority',
    'cj_service_request_staff_audit','cj_lio_chip')


_DROP_TABLE=re.compile(r'^DROP TABLE (?:public\.)?([a-z_][a-z0-9_]*);$')
_ANY_DROP_TABLE=re.compile(r'\bDROP\s+TABLE\b',re.IGNORECASE)
_UNCHECKED=re.compile(r'\b(?:DROP\s+(?:SCHEMA|OWNED|DATABASE)|TRUNCATE|DELETE\s+FROM)\b',re.IGNORECASE)


def rollback_tables(target):
    """Tables that the committed down script of migration `target` drops (target -> target-1).

    Only plain single-line `DROP TABLE [public.]name;` statements are recognised. Every
    `DROP TABLE` anywhere in the file (any case, spacing, line split, inside DO blocks or
    comments) must be one of those lines, and DROP SCHEMA/OWNED/DATABASE, TRUNCATE and
    DELETE FROM are refused: the read-only check fails closed whenever it cannot prove
    which rows the step would delete.
    """
    if target<FIRST_SINGLE:raise ValueError('use --check-rollback-59 for the reviewed 55 -> 59 chain')
    found=[m for m in migrate.load() if m['version']==target]
    if len(found)!=1:raise ValueError('exact Demo migration required for rollback check')
    text=(migrate.ROOT/found[0]['down']).read_text()
    if _UNCHECKED.search(text):raise ValueError('down script deletes rows outside DROP TABLE; check by hand')
    tables=tuple(match[1] for match in map(_DROP_TABLE.fullmatch,(line.strip() for line in text.splitlines()))
                 if match is not None)
    if len(_ANY_DROP_TABLE.findall(text))!=len(tables):
        raise ValueError('unrecognised DROP TABLE in down script; check by hand')
    return tables


def _retained_rows(name, table, condition):
    """Fixed migration predicates only. A filtered or stale view cannot prove a safe rollback."""
    return (name,
            f"SELECT count(*) FROM public.{table} WHERE {condition}"
            f" HAVING NOT row_security_active('public.{table}')"
            " AND current_setting('transaction_isolation') IN ('read committed','read uncommitted')")


def _retained_column(table, column, *, missing=False):
    predicate = 'IS NULL' if missing else 'IS NOT NULL'
    return _retained_rows(f'{table}[{column}]', table, f'{column} {predicate}')


# Rows a down keeps refusing that live in tables it does not drop: the same conditions as the down's own guard, read
# first so the runbook stops before anything runs. 0071 (#3278) refuses new-format memory rows and card origins; its
# dropped tables (including cj_memory_erasure_pre0071, the copy of the manifests at up time) are counted as usual.
# 0073 drops no table: its down refuses a proposal whose message scope has the '/' that 0073 added to the pattern.
ROLLBACK_RETAINED={
    71:(('cj_memory_item[new format]',
         "SELECT count(*) FROM public.cj_memory_item WHERE command_schema IS NOT NULL"
         " OR status NOT IN ('active','candidate','disabled','withdrawn') OR context_kind NOT IN ('legacy','travel')"
         " OR reviewed_at IS NOT NULL OR state_changed_at IS NOT NULL OR superseded_by_sha256 IS NOT NULL"),
        ('cj_memory_history_origin[card]',
         "SELECT count(*) FROM public.cj_memory_history_origin WHERE origin_kind<>'job'")),
    73:(_retained_rows('cj_trip_ops_proposal[message_scope /]', 'cj_trip_ops_proposal', "strpos(message_scope,'/')>0"),),
    74:(_retained_column('cj_message_receipt', 'lio_muted_reminder_kinds'),),
    75:(_retained_column('cj_traveler_profile', 'avatar_id'),
        _retained_column('cj_traveler_profile', 'updated_at', missing=True)),
    76:(_retained_column('cj_memory_scope', 'memory_updated_at'),
        _retained_column('cj_memory_item', 'me_changed_at')),
    77:(_retained_column('cj_traveler_profile', 'preferred_language'),
        _retained_rows('cj_message_receipt[demo_dialogue_locale non-zh/en]', 'cj_message_receipt',
                       "demo_dialogue_locale IS NOT NULL AND demo_dialogue_locale NOT IN ('zh','en')")),
    85:(_retained_rows('cj_message_scope[demo_invite_expires_at > 2027-02-01]', 'cj_message_scope',
                       "demo_invite_expires_at > '2027-02-01T00:00:00+08:00'::timestamptz"),),
}


def _rollback_counts(db,versions):
    """One statement snapshot for all dropped tables and retained predicates in this check."""
    counts={version:{} for version in versions}
    queries={}
    for version in counts:
        for name in rollback_tables(version):
            queries[version,name]=sql.SQL('SELECT count(*) FROM public.{}').format(sql.Identifier(name))
        for name,query in ROLLBACK_RETAINED.get(version,()):
            queries[version,name]=sql.SQL(query)
    if not queries:return counts
    columns=sql.SQL(', ').join(sql.SQL('({})').format(query) for query in queries.values())
    row=db.execute(sql.SQL('SELECT {}').format(columns)).fetchone()
    if row is None:
        raise ValueError(f'rollback{versions[0]}_requires_full_visibility_and_fresh_snapshot')
    for (version,name),value in zip(queries,row,strict=True):
        # A scalar subquery whose visibility/snapshot HAVING failed yields NULL, never zero.
        if value is None:
            raise ValueError(f'rollback{version}_requires_full_visibility_and_fresh_snapshot')
        counts[version][name]=value
    for version,values in counts.items():
        if any(values.values()):raise ValueError(f'rollback{version}_tables_hold_rows: stop and ask JT')
    return counts


def rollback_rows(db,target):
    """Per-migration check, including internal migrations used by the rehearsal."""
    return _rollback_counts(db,[target])[target]


def rollback_step_rows(db,target):
    """Check every down newest first before running any. S26 needs a single READ COMMITTED
    snapshot across all four versions, including both ways an avatar can block a downgrade."""
    if inside_chain(target):raise ValueError(f'HK schema{target} cutover incomplete')
    versions=chain_versions(target)[::-1]
    if target==76:return _rollback_counts(db,versions)
    return {version:rollback_rows(db,version) for version in versions}


def rollback59_rows(db):
    """Read-only row counts of the 0056-0059 tables; a nonzero count forbids the 59 -> 55 rollback."""
    counts={name:db.execute(sql.SQL('SELECT count(*) FROM public.{}').format(sql.Identifier(name))).fetchone()[0]
            for name in ROLLBACK59_TABLES}
    if any(counts.values()):raise ValueError('rollback59_tables_hold_rows: stop and ask JT')
    return counts


# The HK operator session (supabase_test_database.discard_session) runs with search_path
# pg_catalog, public, pg_temp. 0056-0058 create unqualified objects, which that path puts in pg_catalog
# and PostgreSQL refuses (first59 apply, 2026-11-27). Every Demo schema step therefore applies its
# migrations with public first, for the open transaction only; the role and server settings stay.
MIGRATION_SEARCH_PATH='public, pg_catalog, pg_temp'


def _migration_session(db):
    db.execute('SET LOCAL search_path TO '+MIGRATION_SEARCH_PATH)
    if db.execute('SHOW search_path').fetchone()[0]!=MIGRATION_SEARCH_PATH:
        raise ValueError('Demo migration search_path unavailable')


def _migrate_quota_schema(db):
    _migration_session(db)
    migrate.up(db,migrate.load(),52)
    db.execute('INSERT INTO public.cj_demo_quota_upgrade VALUES (true)')


def _resume_publication(db,control,destination,intent,release,instance,*,prior_versions=None,target_versions=None):
    manifest=checkpoint.verified(destination/'manifest.json')
    digest=manifest['dump_sha256']
    lineage=intent['lineage']
    expected_versions=checkpoint.versions() if target_versions is None else target_versions
    base_versions=_previous(expected_versions[-1]) if prior_versions is None else prior_versions
    expected_fences=_expected_upgrade_fences(intent['original_fences'],base_versions,expected_versions)
    if (manifest['version']!='g2c-beta-data-checkpoint.1'
            or manifest['schema']!=expected_versions or manifest['archived_instance']!=intent['original_instance']
            or manifest['lineage']!=lineage or manifest['fences']!=expected_fences
            or checkpoint.local.checksum(destination/'database.dump')!=digest):
        raise ValueError('original quota backup mismatch')
    latest=control/'latest.json'
    previous=intent['original_checkpoint']
    desired=dict(version='g2c-beta-latest.1',dump_sha256=digest,lineage=lineage,consumed=False)
    actual=checkpoint.verified(latest) if latest.exists() else None
    if actual not in (desired,intent['original_latest']):
        raise ValueError('original quota latest checkpoint mismatch')
    if (manifest['tables']!=migrate.inventory(db) or staging.state(db,manifest['tables'])!=manifest['row_state']
            or staging.sequence_state(db,staging.sequence_names(db))!=manifest['sequences']):
        raise ValueError('original quota database differs from signed backup')
    if (release['instance'],release['checkpoint'])==(instance,digest):
        if actual!=desired:
            raise ValueError('original quota backup publication incomplete')
    elif ((release['instance'],release['checkpoint'])==(intent['original_instance'],previous)
          and instance!=intent['original_instance']):
        # The original export rotated the database identity before publishing
        # its release. Reconcile that exact signed archive against the live data.
        for path in (latest,control/'release.json'):
            pending=path.with_suffix('.tmp')
            if pending.exists():
                _preserve_unpublished(pending)
        checkpoint.atomic(latest,desired)
        checkpoint.atomic(control/'release.json',
            dict(version='g2c-beta-release.1',instance=instance,lineage=lineage,checkpoint=digest),public=True)
    else:
        raise ValueError('original quota release identity unavailable')
    return manifest


def upgrade(control,backups,*,target=49,schema_root=None):
    if not local_database_target():raise ValueError('HK local Demo upgrade required')
    local_postgres.require_serving(control)
    expected=checkpoint.versions()
    if not _supported(target) or expected!=list(range(1,target+1)):
        raise ValueError('exact Demo migration chain required')
    anchor=schema_anchor(target)
    marker=control/(anchor+'.json')
    destination=backups/anchor
    with checkpoint.lock(control),checkpoint.operator() as (db,_),db.transaction():
        db.execute('SELECT pg_advisory_xact_lock(%s)',(checkpoint.RELEASE_LOCK,))
        release=checkpoint.verified(control/'release.json')
        if (marker.exists() or destination.exists() or release.get('version')!='g2c-beta-release.1'
                or checkpoint.identity(db)!=(release['instance'],release['lineage'])
                or migrate.applied(db)!=_previous(target)):
            raise ValueError('reconcile original Demo schema action before retry')
        if target==53:
            quota=checkpoint.verified(control/'demo-schema52.json')
            if quota['state']!='COMPLETE' or quota['lineage']!=release['lineage']:
                raise ValueError('complete original quota upgrade before schema53')
        if target==54:_require_original_schema53(control,release['lineage'])
        if target==55:_require_original_schema54(control,release['lineage'])
        if target==59:_require_original_schema55(control,release['lineage'])
        if target>=FIRST_SINGLE:_require_original_schema(control,release['lineage'],target)
        _require_idle(db)
        intent=dict(state='INTENT',lineage=release['lineage'],original_fences=checkpoint.local.fence_state(db))
        if target in CHAIN_FROM:intent['from_version']=CHAIN_FROM[target]
        if target in (52,53,54,55) or target>=59:
            latest=_original_latest(control)
            if latest is None:
                if release['checkpoint']!='fresh':
                    raise ValueError('original quota latest checkpoint unavailable')
            elif (latest['version']!='g2c-beta-latest.1' or latest['lineage']!=release['lineage']
                  or latest['dump_sha256']!=release['checkpoint'] or type(latest['consumed']) is not bool):
                raise ValueError('original quota latest checkpoint mismatch')
            intent.update(original_instance=release['instance'],original_checkpoint=release['checkpoint'],
                          original_latest=latest)
            if target==52:
                current_count,next_count=demo_quota.upgrade(db)
                policy,roster=demo_quota.original_policy()
                intent.update(quota_policy_sha256=policy,quota_roster_sha256=roster)
            pending=marker.with_suffix('.tmp')
            if pending.exists():
                _preserve_unpublished(pending)
        checkpoint.atomic(marker,intent)
        if target==52:
            _migrate_quota_schema(db)
        else:
            _migration_session(db)
            migrate.up(db,migrate.load(),target)
            if target>=59:_ops_console_nologin(db,apply=target==59)
            _login_gated_roles_nologin(db,target,applying=True,control=control,lineage=release['lineage'])
            if target>=SIGNIN_ADMIN_SCHEMA:require_signin_email_match(db)
            _workbench_ro_roles_nologin(db,target,applying=True,control=control,lineage=release['lineage'])
            if target>=ACCOUNT_ROSTER_SCHEMA:require_account_provisioner(db)
            if target==EXTENSION_SCHEMA:
                created,existing=demo_period_extension.provision(db)
                print(f'Demo extension period: {created} ledgers created, {existing} already present')
    manifest=checkpoint.export(destination,control,schema_root=schema_root)
    _complete(marker,manifest,intent,prior_versions=_previous(target),target_versions=expected)
    if target==52:
        print(f'Quota raised for {current_count} current and {next_count} next-period ledgers')
    print(f'PASS exact additive {target} with original deletion fences and new signed local backup base')


def resume_quota(control,backups,*,schema_root=None):
    """Continue the original quota intent with the exact original policy and release."""
    if not local_database_target() or checkpoint.versions()!=list(range(1,53)):
        raise ValueError('exact HK quota schema required')
    local_postgres.require_serving(control)
    marker=control/'demo-schema52.json'
    destination=backups/'demo-schema52'
    with checkpoint.lock(control),checkpoint.operator() as (db,_),db.transaction():
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
        db.execute('SELECT pg_advisory_xact_lock(%s)',(checkpoint.RELEASE_LOCK,))
        intent=checkpoint.verified(marker)
        release=checkpoint.verified(control/'release.json')
        instance,lineage=checkpoint.identity(db)
        applied=migrate.applied(db)
        expected=checkpoint.versions()
        if (intent['state']!='INTENT' or release['version']!='g2c-beta-release.1'
                or release['lineage']!=lineage or lineage!=intent['lineage']
                or checkpoint.local.fence_state(db)!=intent['original_fences']
                or demo_quota.original_policy()!=(intent['quota_policy_sha256'],intent['quota_roster_sha256'])):
            raise ValueError('original quota upgrade state unavailable')
        _require_idle(db)
        original_release=(instance,release['instance'],release['checkpoint'])==(
            intent['original_instance'],intent['original_instance'],intent['original_checkpoint'])
        if applied==expected[:-1]:
            if not original_release or destination.exists() or _original_latest(control)!=intent['original_latest']:
                raise ValueError('original rolled-back quota state unavailable')
            demo_quota.upgrade(db,resume=True)
            _migrate_quota_schema(db)
        elif applied==expected and db.execute('SELECT singleton FROM public.cj_demo_quota_upgrade').fetchall()==[(True,)]:
            demo_quota.verify_applied(db)
        else:
            raise ValueError('original quota schema unavailable')
        if not original_release:
            manifest=_resume_publication(db,control,destination,intent,release,instance)
            pending=marker.with_suffix('.tmp')
            if pending.exists():
                _preserve_unpublished(pending)
            _complete(marker,manifest,intent)
            return
        if destination.exists():
            # The original release still names the old instance and checkpoint.
            # Keep the unpublished attempt and create a fresh backup of the same committed state.
            _preserve_unpublished(destination)
    manifest=checkpoint.export(destination,control,schema_root=schema_root)
    _complete(marker,manifest,intent)


def resume_schema53(control,backups,*,schema_root=None):
    return _resume_origin_schema(control,backups,target=53,schema_root=schema_root)


def resume_schema54(control,backups,*,schema_root=None):
    return _resume_origin_schema(control,backups,target=54,schema_root=schema_root)


def resume_schema55(control,backups,*,schema_root=None):
    return _resume_origin_schema(control,backups,target=55,schema_root=schema_root)


def resume_schema59(control,backups,*,schema_root=None):
    return _resume_origin_schema(control,backups,target=59,schema_root=schema_root)


def resume_schema(control,backups,*,target,schema_root=None):
    """Reconcile the original single-step upgrade to a target >= 60, never a new attempt."""
    if target<FIRST_SINGLE or inside_chain(target):raise ValueError('explicit Demo schema resume required')
    return _resume_origin_schema(control,backups,target=target,schema_root=schema_root)


def _resume_origin_schema(control,backups,*,target,schema_root):
    """Reconcile the original signed wire-origin upgrade, never a new attempt."""
    if not local_database_target() or checkpoint.versions()!=list(range(1,target+1)):
        raise ValueError('exact HK wire-origin schema required')
    local_postgres.require_serving(control)
    marker=control/(schema_anchor(target)+'.json')
    destination=backups/schema_anchor(target)
    with checkpoint.lock(control),checkpoint.operator() as (db,_),db.transaction():
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
        db.execute('SELECT pg_advisory_xact_lock(%s)',(checkpoint.RELEASE_LOCK,))
        intent=checkpoint.verified(marker)
        release=checkpoint.verified(control/'release.json')
        instance,lineage=checkpoint.identity(db)
        if target==54:_require_original_schema53(control,lineage)
        if target==55:_require_original_schema54(control,lineage)
        if target==59:_require_original_schema55(control,lineage)
        if target>=FIRST_SINGLE:_require_original_schema(control,lineage,target)
        applied=migrate.applied(db)
        expected=checkpoint.versions()
        prior=_previous(target)
        if (intent['state']!='INTENT' or release['version']!='g2c-beta-release.1'
                or release['lineage']!=lineage or lineage!=intent['lineage']):
            raise ValueError('original wire-origin upgrade state unavailable')
        if applied==prior:
            expected_db_fences=intent['original_fences']
        elif applied==expected:
            expected_db_fences=_expected_upgrade_fences(intent['original_fences'],prior,expected)
        else:
            raise ValueError('original wire-origin schema unavailable')
        if checkpoint.local.fence_state(db)!=expected_db_fences:
            raise ValueError('original wire-origin upgrade state unavailable')
        _require_idle(db)
        original_release=(instance,release['instance'],release['checkpoint'])==(
            intent['original_instance'],intent['original_instance'],intent['original_checkpoint'])
        if target in CHAIN_FROM and intent.get('from_version')!=CHAIN_FROM[target]:
            raise ValueError('original wire-origin upgrade state unavailable')
        if applied==prior:
            if not original_release or destination.exists() or _original_latest(control)!=intent['original_latest']:
                raise ValueError('original rolled-back wire-origin state unavailable')
            _migration_session(db)
            migrate.up(db,migrate.load(),target)
            if target>=59:_ops_console_nologin(db,apply=target==59)
            _login_gated_roles_nologin(db,target,applying=True,control=control,lineage=release['lineage'])
            if target>=SIGNIN_ADMIN_SCHEMA:require_signin_email_match(db)
            _workbench_ro_roles_nologin(db,target,applying=True,control=control,lineage=release['lineage'])
            if target>=ACCOUNT_ROSTER_SCHEMA:require_account_provisioner(db)
            if target==EXTENSION_SCHEMA:demo_period_extension.provision(db)
        elif applied!=expected:
            raise ValueError('original wire-origin schema unavailable')
        else:
            if target>=59:_ops_console_nologin(db,apply=False)
            _login_gated_roles_nologin(db,target,applying=False,control=control,lineage=release['lineage'])
            if target>=SIGNIN_ADMIN_SCHEMA:require_signin_email_match(db)
            _workbench_ro_roles_nologin(db,target,applying=False,control=control,lineage=release['lineage'])
            if target>=ACCOUNT_ROSTER_SCHEMA:require_account_provisioner(db)
            if target==EXTENSION_SCHEMA:demo_period_extension.verify_applied(db)
        if not original_release:
            manifest=_resume_publication(db,control,destination,intent,release,instance,
                                         prior_versions=prior,target_versions=expected)
            pending=marker.with_suffix('.tmp')
            if pending.exists():_preserve_unpublished(pending)
            _complete(marker,manifest,intent,prior_versions=prior,target_versions=expected)
            return
        if destination.exists():_preserve_unpublished(destination)
    manifest=checkpoint.export(destination,control,schema_root=schema_root)
    _complete(marker,manifest,intent,prior_versions=_previous(target),target_versions=checkpoint.versions())


def daily_base(control,root,previous):
    if previous is None:return None
    regular=root/previous
    prior=checkpoint.verified(regular/'manifest.json')
    current=checkpoint.versions()
    if not current or inside_chain(current[-1]) or not prior.get('schema') or inside_chain(prior['schema'][-1]):
        raise ValueError('original signed Demo backup base required')
    if prior['schema']==current:return regular
    anchor=schema_anchor(current[-1])
    marker=checkpoint.verified(control/(anchor+'.json'))
    base=root/anchor
    manifest=checkpoint.verified(base/'manifest.json')
    if (not local_database_target() or marker['state']!='COMPLETE'
            or marker.get('from_version')!=CHAIN_FROM.get(current[-1])
            or prior['lineage']!=manifest['lineage'] or marker['lineage']!=manifest['lineage']
            or manifest['schema']!=current or marker['dump_sha256']!=manifest['dump_sha256']
            or not _daily_base_fences_valid(prior['fences'],manifest['fences'],prior['schema'],current)):
        raise ValueError('original signed Demo backup base required')
    return base


def single_command(arguments):
    """`--target N`, `--resume-schemaN` or `--check-rollback N` for N >= 60 and not inside a chain, else None."""
    number=r'[1-9][0-9]{1,3}'
    if len(arguments)==2 and arguments[0] in ('--target','--check-rollback') and re.fullmatch(number,arguments[1]):
        command,target=arguments[0][2:],int(arguments[1])
    elif len(arguments)==1 and (match:=re.fullmatch(r'--resume-schema('+number+')',arguments[0])):
        command,target='resume-schema',int(match[1])
    else:
        return None
    return (command,target) if target>=FIRST_SINGLE and not inside_chain(target) else None


if __name__=='__main__':
    try:
        arguments=sys.argv[1:]
        single=single_command(arguments)
        if single is None and arguments not in ([],['--target','50'],['--target','51'],['--target','52'],['--target','53'],['--target','54'],['--target','55'],['--target','59'],
                             ['--resume-quota'],['--resume-schema53'],['--resume-schema54'],['--resume-schema55'],
                             ['--resume-schema59'],['--check-rollback-59'])\
                and not (len(arguments)==2 and arguments[0]=='--mark-role-login'):
            raise ValueError('explicit Demo schema upgrade required')
        load_secret_environment('recovery')
        control=Path(os.environ['CJ_DEPLOY_CONTROL'])
        if single is not None and single[0]=='check-rollback':
            if not local_database_target():raise ValueError('HK local Demo rollback check required')
            with checkpoint.operator() as (db,_),db.transaction():
                db.execute('SET TRANSACTION READ ONLY')
                if migrate.applied(db)!=list(range(1,single[1]+1)):
                    raise ValueError('exact rollback schema required')
                counts=rollback_step_rows(db,single[1])
            for version,tables in counts.items():
                retained=[name for name,_ in ROLLBACK_RETAINED.get(version,())]
                dropped=len(tables)-len(retained)
                print(f'PASS {dropped} table(s) dropped by migration {version} hold no rows (other columns: its down guard)'
                      +(f'; no row its down refuses in {", ".join(retained)}' if retained else ''))
        elif single is not None and single[0]=='resume-schema':
            resume_schema(control,Path('/backups'),target=single[1])
            print(f'PASS original HK schema{single[1]} backup resumed')
        elif single is not None:
            upgrade(control,Path('/backups'),target=single[1])
        elif arguments[:1]==['--mark-role-login']:
            mark_role_login(control,arguments[1])
            print(f'PASS {arguments[1]} login recorded for the current lineage')
        elif arguments==['--check-rollback-59']:
            if not local_database_target():raise ValueError('HK local Demo rollback check required')
            with checkpoint.operator() as (db,_),db.transaction():
                db.execute('SET TRANSACTION READ ONLY')
                rollback59_rows(db)
            print('PASS 0056-0059 tables hold no rows; 59 -> 55 rollback drops no data')
        elif arguments==['--resume-quota']:
            resume_quota(control,Path('/backups'))
            print('PASS original HK quota backup resumed')
        elif arguments==['--resume-schema53']:
            resume_schema53(control,Path('/backups'))
            print('PASS original HK wire-origin backup resumed')
        elif arguments==['--resume-schema54']:
            resume_schema54(control,Path('/backups'))
            print('PASS original HK exploration-origin backup resumed')
        elif arguments==['--resume-schema55']:
            resume_schema55(control,Path('/backups'))
            print('PASS original HK native4 accounting backup resumed')
        elif arguments==['--resume-schema59']:
            resume_schema59(control,Path('/backups'))
            print('PASS original HK service and chip backup resumed')
        else:
            upgrade(control,Path('/backups'),target=int(arguments[1]) if arguments else 49)
    except (OSError,ValueError,KeyError,psycopg.Error):
        print('ALERT Demo schema upgrade unavailable; reconcile original state',file=sys.stderr)
        raise SystemExit(1) from None
