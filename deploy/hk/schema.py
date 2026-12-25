"""Image schema artifact derived only from the verified committed migrations.

Build on a new private PG17 blueprint, never dump a provider's schema. Restore
uses the standard pre-data / data / post-data sequence with all final original
constraints, ACLs, RLS and triggers. No trigger is disabled or weakened.
"""
import json
from pathlib import Path
import re
import subprocess

import psycopg
import migrate
from cj_api.local_app import local_connection
from deploy.recovery import pg_environment,checksum


def migration_identity():return [dict(version=m['version'],sha256=m['sha256']) for m in migrate.load()]


# Roles a Hong Kong restore recreates NOLOGIN (0058 #1771, 0063 and 0066 #1883, 0080 #3650). A restore never carries a credential:
# JT opens a login again (runbook signin-hk-runbook-open, step 1: s-signin-hk.py open) and C9 writes a new role-login
# marker (demo_schema.mark_role_login). demo_schema.LOGIN_GATED_ROLES and WORKBENCH_RO_ROLES must be subsets of these
# (tests keep them so); cj_ops_console is never opened, so it is here and not there (C9 #2549 P3-2).
HK_NOLOGIN_ROLES=('cj_ops_console','cj_signin_worker','cj_signin_admin','cj_ops_metrics_ro','cj_ops_feedback_ro')


# SECURITY DEFINER functions whose owner must be a NOLOGIN non-superuser role (ADR-0011 section 2), by migration:
# (function, owner, the one role that may execute it). The image schema is a --no-owner dump, so a restore would
# leave the function owned by the restoring superuser (RLS bypassed, owner EXECUTE back): apply_data resets owner and
# ACL in the same transaction and require_definer_functions proves them after every restore and upgrade.
DEFINER_FUNCTIONS={
    66:('public.cj_signin_admin_find_email(text)','cj_signin_email_match','cj_signin_admin'),
    81:(
        ('public.cj_account_provision_dynamic(text,timestamptz)','cj_account_provisioner','cj_signin_worker'),
        ('public.cj_account_provision_ledger(text,text,bigint,bigint,integer,integer,integer,integer,integer,boolean)',
         'cj_account_provisioner','cj_m1_runtime'),
    ),
}
DEFINER_SEARCH_PATH=['search_path=pg_catalog, public, pg_temp']


def _iter_definer_functions(versions):
    for version,entry in sorted(DEFINER_FUNCTIONS.items()):
        if version not in versions:continue
        items=entry if isinstance(entry[0],tuple) else (entry,)
        for item in items:
            yield item


def definer_statements(versions):
    out=[]
    for function,owner,_caller in _iter_definer_functions(versions):
        # ALTER OWNER moves the old owner's ACL entry to the new owner, so revoke after it
        out+=[f'ALTER FUNCTION {function} OWNER TO {owner}',f'REVOKE ALL ON FUNCTION {function} FROM {owner}']
    return out


def require_definer_functions(db,versions):
    for function,owner,caller in _iter_definer_functions(versions):
        found=db.execute("SELECT r.rolname,r.rolsuper,p.prosecdef,p.proconfig,(SELECT array_agg(CASE WHEN a.grantee=0 "
            "THEN 'PUBLIC' ELSE a.grantee::regrole::text END ORDER BY a.grantee) FROM aclexplode(p.proacl) a) "
            "FROM pg_proc p JOIN pg_roles r ON r.oid=p.proowner WHERE p.oid=%s::regprocedure",(function,)).fetchall()
        if found!=[(owner,False,True,DEFINER_SEARCH_PATH,[caller])]:raise ValueError('definer_function_owner_required')


def application_roles():
    """Committed CREATE ROLE lines; the HK_NOLOGIN_ROLES are NOLOGIN here.

    Hong Kong creates them only so the committed grants apply; a restore gives them no login, no pg_hba/pg_ident
    entry and no credential (JT stop point). Local migrations keep LOGIN.
    cj_signin_email_match (0066) owns the email match function and is NOLOGIN everywhere; it is taken as committed.
    """
    roles=[];migrations=migrate.load()
    for migration in migrations:
        roles+=re.findall(r'^CREATE ROLE cj_(?:m1_runtime|local_cleanup|ops_console|signin_worker|signin_admin|signin_email_match|ops_metrics_ro|ops_feedback_ro|account_provisioner)\b[^\n]*;', (migrate.ROOT/migration['file']).read_text(),re.M)
    # The expected set follows the migrations actually loaded (a chain cut before 0058 has two).
    versions={m['version'] for m in migrations}
    expected=(['cj_m1_runtime','cj_local_cleanup']+(['cj_ops_console'] if 58 in versions else [])
              +(['cj_signin_worker'] if 63 in versions else [])+(['cj_signin_admin','cj_signin_email_match'] if 66 in versions else [])
              +(['cj_ops_metrics_ro','cj_ops_feedback_ro'] if 80 in versions else [])
              +(['cj_account_provisioner'] if 81 in versions else []))
    if [line.split()[2] for line in roles]!=expected:raise ValueError('exact_committed_application_roles_required')
    out=[]
    for line in roles:
        if line.startswith(tuple(f'CREATE ROLE {role} ' for role in HK_NOLOGIN_ROLES)):
            if line.count(' LOGIN ')!=1:raise ValueError('exact_committed_application_roles_required')
            line=line.replace(' LOGIN ',' NOLOGIN ')
        elif line.startswith(('CREATE ROLE cj_signin_email_match ','CREATE ROLE cj_account_provisioner ')) and (' NOLOGIN ' not in line or ' LOGIN ' in line):
            raise ValueError('exact_committed_application_roles_required')
        out.append(line)
    return out


def generate(config,root):
    config=local_connection(config);root=Path(root);root.mkdir(mode=0o700)
    with psycopg.connect(**config) as connection:
        if connection.execute('SHOW server_version_num').fetchone()[0][:2]!='17':raise ValueError('private_PG17_blueprint_required')
        if migrate.applied(connection)!=[m['version'] for m in migrate.load()]:raise ValueError('exact_blueprint_migrations_required')
        tables=migrate.inventory(connection)
        for table in tables:
            if table not in ('cj.schema_migrations','cj.deployment_identity') and connection.execute('SELECT 1 FROM '+table+' LIMIT 1').fetchone():
                raise ValueError('schema_blueprint_must_have_no_business_data')
    from .staging import sequence_names
    with psycopg.connect(**config) as connection:sequences=sequence_names(connection)
    (root/'roles.sql').write_text('\n'.join(application_roles())+'\n')
    for section in ('pre-data','post-data'):
        with (root/(section+'.sql')).open('xb') as output:
            subprocess.run(['pg_dump','--schema-only','--no-owner','--section='+section],
                env=pg_environment(config),stdout=output,stderr=subprocess.PIPE,check=True,timeout=120)
    profile=dict(version='g2c-beta-image-schema.1',migrations=migration_identity(),tables=tables,sequences=sequences,
        files={name:checksum(root/name) for name in ('roles.sql','pre-data.sql','post-data.sql')})
    (root/'profile.json').write_text(json.dumps(profile,sort_keys=True))
    # Schema contains only public DDL/hashes. Non-root images must traverse it.
    root.chmod(0o755)
    for name in (*profile['files'],'profile.json'):(root/name).chmod(0o644)


def load(root):
    root=Path(root);value=json.loads((root/'profile.json').read_bytes())
    if (value['version']!='g2c-beta-image-schema.1' or value['migrations']!=migration_identity()
            or set(value['files'])!={'roles.sql','pre-data.sql','post-data.sql'}
            or any(checksum(root/name)!=sha for name,sha in value['files'].items())):
        raise ValueError('exact_image_schema_required')
    return value


def apply_data(target,archive,order,root):
    root=Path(root);load(root)
    import tempfile
    with tempfile.NamedTemporaryFile(prefix='g2c-beta-restore-',suffix='.sql') as data:
        subprocess.run(['pg_restore','--exit-on-error','--no-owner','--no-acl','--use-list',str(order),'--file=-',str(archive)],
            stdout=data,stderr=subprocess.PIPE,check=True,timeout=300)
        versions=','.join('('+str(m['version'])+')' for m in migrate.load())
        command=['psql','--no-psqlrc','--single-transaction','--set=ON_ERROR_STOP=1','--dbname='+target['dbname']]
        for file in (root/'roles.sql',root/'pre-data.sql',Path(data.name),root/'post-data.sql'):command+=['--file='+str(file)]
        command+=['--command='+statement for statement in definer_statements({m['version'] for m in migrate.load()})]
        command+=['--command=INSERT INTO cj.schema_migrations(version) VALUES'+versions,
                  '--command=INSERT INTO cj.deployment_identity(singleton) VALUES(true)']
        subprocess.run(command,env=pg_environment(target),stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=300)
