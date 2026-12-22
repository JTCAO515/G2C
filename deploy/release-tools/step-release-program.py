# Step 27 (schema 76 -> 77, one single step: 0077_i18n_7lang, Refs #1702). 77 is not in deploy/hk/schema_chain.CHAIN_FROM,
# so the new operator applies 0077 alone under its own anchor demo-schema77. 0077 adds nullable preferred_language on
# cj_traveler_profile (existing rows stay NULL) and widens cj_message_receipt.cj_demo_dialogue_origin to the 7-locale set.
# The released S25 single-step program remains at 9401dbb74; the S26 72 -> 76 chain program remains at 4b313afe6.
# Plain L releases do not use this file. The three release identities come from the gate.
"""B-only schema cutover after the 59 chain (S line, generalized from first59-release-program): one step, or one
reviewed chain under a single anchor (deploy/hk/schema_chain.py).

Preflight is read-only; apply is one-shot. Runs on the Hong Kong host as root from
/srv/g2c-beta/probes/step<TARGET>-release-<day>/ with its gate.json next to it:

    python3 -B step-release-program.py <dir>/gate.json            # preflight
    python3 -B step-release-program.py <dir>/gate.json --apply    # one cutover

Order: close API (drain proof) -> stop worker -> original data snapshot and safety export
with the old operator image (schema 1..FROM) -> `demo_schema.upgrade(target=TARGET)` with the
new operator image (the single step 76 -> 77 under demo-schema77) -> the original rows
and sequences are unchanged and the pool-account count with them, both 0077 rollback counts are zero, cj_ops_console and the
gated roles stay NOLOGIN, the 59 and every later anchor are COMPLETE -> both selectors switch atomically ->
API/worker start on the new image -> readiness and a final idle proof. Any failure after
ingress closes leaves API/worker stopped for reconciliation: it never starts the FROM binary
on TARGET and never rewinds data. Source CI, reviews, the release range and hk-verify are
checked before the gate is written; the gate pins the exact images that hk-verify compared.
"""
import fcntl,hashlib,json,os,re,stat,subprocess,sys,time
from datetime import datetime,timezone
from pathlib import Path

ROOT=Path('/srv/g2c-beta')
# Release identities, set from the gate by main() (40 hex each): SOURCE is the step-27 main head; OLD is the running app (the previous step's source); OLD_OPERATOR is the operator that compose.env selects
# (CJ_BETA_OPERATOR_IMAGE, checked below), NOT backup.image: the backup pin may name another operator (on 12-07 HK
# the selector named 9c2deba0 while backup.image held 86effffb), and it is only saved and then moved, never compared.
# Every image is still checked by id and by its revision label against them below; the new operator must know exactly TARGET.
SOURCE=OLD=OLD_OPERATOR=None
# Retain the S25/S26 source list and bind the S26 chain and core i18n backend merges.
# The program and schema-chain blobs are checked separately on the source checkout.
SOURCE_CONTAINS={
    '#3315 0072_traveler_profile':'d91f543f3c61638ad0d8abd6736d839f9a0510ea',
    '#3320 visitor recheck':'28ced05dc70afb57ee671505b200f3872fee6b7c',
    '#3327 me profile wire':'647a635df5d3335936e10a3588072821c0612c2f',
    '#3328 safety allergy claims':'acd58594a00621592ef3a099ce4a453f57c1f28e',
    '#3342 0073_trip_ops_message_scope':'5c2a18cbfe9f81a61a6939591ccda2ede2494652',
    '#3351 0074_lio_muted_reminder_kinds':'52d696d20a01308add2bd64efab8087f5b81bb3c',
    '#3379 0075_traveler_avatar':'00ad16788b2d6b2fd1f7b96d0520f7b04f9a2a05',
    '#3399 0076_me_memory_updates':'c6574b85c99957ce2f223cc8bf5243d5f289a8c4',
    '#3449 S26 72-76 chain':'827ec5dd000541941faaf00e2b8c4c83f13a6c2e',
    '#3486 i18n p1 backend base':'faaa144b698f352da8322313a7fa782478cf6634',
    '#3509 i18n p3 harness api':'4b05ae52971bc9b1c7709cb02d3d7a04cfdc335a',
    '#3523 i18n p4 ci snapshots':'ad3ca0bbf3bad16356ee497a777f64bea99c96ce',
}
FROM,TARGET=76,77
FILES=('common.env','api.env','worker.env','operator.env','switches/switches.env','deploy/hk/compose.yaml','deploy/hk/compose.local-pg.yaml')
# No backfill. Hash every old column on cj_traveler_profile and every other table,
# then prove preferred_language stays NULL before opening.
ADDED_COLUMNS={
    'public.cj_traveler_profile':(('preferred_language',),'preferred_language IS NULL'),
}
# Pool accounts (0063: a Demo scope row with no invitation digest). Step 16 (62 -> 63) required none; since 12-12 HK
# holds the 20 R5 pool accounts, so S24 no longer expects 0. 0077 writes none of them: the count read before anything stops is the baseline, and the same count must
# be read after the worker stops (old operator) and after the upgrade (new operator); the byte-identical comparison
# of every business table covers the rows themselves.
POOL_ROWS="SELECT count(*) FROM public.cj_message_scope WHERE demo_invite_digest IS NULL AND demo_invite_expires_at IS NOT NULL"

def command(arguments):
    return subprocess.check_output(arguments,stderr=subprocess.PIPE,timeout=300)

def inspect(name):return json.loads(command(['docker','inspect',name]))[0]
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def instant(value):return datetime.strptime(value,'%Y-%m-%dT%H:%M:%S.%f+00:00').replace(tzinfo=timezone.utc)
def idle(proof):
    return proof['global_pending']==proof['global_active']==0 and not any(
        proof[k].get(s,0)for k,states in (('background_states',('queued','running','publishing')),
            ('memory_states',('pending','inflight')))for s in states)

def selectors(raw):
    if b'\r'in raw:raise ValueError('canonical LF selector required')
    result={}
    for line in raw.decode().splitlines():
        if not line.strip()or line.startswith('#'):continue
        match=re.fullmatch(r'(CJ_BETA_IMAGE|CJ_BETA_OPERATOR_IMAGE)=([^\s]+)',line)
        if match is None or match[1]in result:raise ValueError('single canonical selector assignment required')
        result[match[1]]=match[2]
    if set(result)!={'CJ_BETA_IMAGE','CJ_BETA_OPERATOR_IMAGE'}:raise ValueError('complete canonical selectors required')
    return result

# Every in-image program checks with assert: refuse to run at all if the interpreter would skip them (-O or
# PYTHONOPTIMIZE from an env file; Opus P3 on #2590).
PREFIX=("import sys\nif sys.flags.optimize:raise SystemExit('step program checks need python without -O')\n"
        "from pathlib import Path;import json;from deploy.hk.configuration import load_secret_environment;"
        "load_secret_environment('recovery');from deploy.hk import checkpoint;")

def snapshot_program(tables=None,sequences=None):
    """Row-multiset hashes of the original tables (without any added column), plus sequences.

    jsonb minus missing keys is a no-op, so the same expression hashes the FROM and TARGET rows alike.
    """
    added={table:list(columns) for table,(columns,_) in ADDED_COLUMNS.items()}
    return PREFIX+(
        "from deploy.hk import staging;import migrate,hashlib;from psycopg import sql\n"
        "added="+repr(added)+"\n"
        "with checkpoint.operator()as pair:\n db=pair[0]\n with db.transaction():\n"
        "  db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')\n"
        "  tables="+("[t for t in staging.business_tables(migrate.inventory(db))]" if tables is None else repr(tables))+"\n"
        "  names="+("staging.sequence_names(db)" if sequences is None else repr(sequences))+"\n"
        "  assert set(added)<=set(tables) and sorted(tables)==sorted(staging.business_tables(migrate.inventory(db)))\n"
        "  assert sorted(names)==sorted(staging.sequence_names(db))\n"
        "  data={}\n"
        "  for t in tables:\n"
        "   rows=db.execute(sql.SQL(\"SELECT encode(sha256(convert_to((to_jsonb(r)-%s::text[])::text,'UTF8')),'hex') FROM {} r ORDER BY 1\").format(sql.Identifier(*t.split('.'))),(added.get(t,[]),)).fetchall()\n"
        "   data[t]=dict(count=len(rows),sha256=hashlib.sha256(''.join(x[0] for x in rows).encode('ascii')).hexdigest())\n"
        "  print(json.dumps({'tables':tables,'data':data,'sequences':staging.sequence_state(db,names)},sort_keys=True))")

NEW_TABLES=()
# The six tables 0068-0070 created in step 24; their step-24 readbacks still hold at 72 and stay as reviewed.
S24_TABLES=('cj_journey','cj_journey_wish','cj_trip_ops_proposal','cj_trip_ops_basis','cj_lio_turn_trace',
            'cj_lio_chat_review_consent')
NEW_IN="("+",".join("'"+t+"'" for t in S24_TABLES)+")"
NEW_OIDS="("+",".join("'public."+t+"'::regclass" for t in S24_TABLES)+")"
# The four tables 0071 (#3278) creates, read back by their own queries (alias m) so the 0068-0070 ones stay as reviewed.
MEMORY_TABLES=('cj_memory_item_span','cj_memory_consent_event','cj_memory_deletion_record','cj_memory_erasure_pre0071')
MEMORY_IN="("+",".join("'"+t+"'" for t in MEMORY_TABLES)+")"
MEMORY_OIDS="("+",".join("'public."+t+"'::regclass" for t in MEMORY_TABLES)+")"
# 0071's own trigger functions (its truncate guard reuses the existing cj_lio_memory_consent_reject_truncate).
MEMORY_FUNCTIONS="('cj_memory_consent_order','cj_memory_complete_deletion','cj_memory_account_delete_only')"
# Read-only at 72, as the HK operator (initdb superuser) sees the catalog; each query's rows must be exactly these.
# The S21 readbacks of 0064-0067 and the S24 readbacks of 0068-0071 still hold at 72: 0072 grants nothing to the
# sign-in roles, adds no SECURITY DEFINER function, no function at all and no non-internal trigger on cj_message_scope,
# and touches no 0068-0071 table. The S25 readbacks of cj_traveler_profile follow them (alias p); they order by name
# columns only (C collation on any host locale) so each query text stays distinct. scripts/hk_demo_local_check.py runs
# the same table in the rehearsal.
ITEM_CHECKS=("SELECT m.conrelid::regclass::text,m.conname,m.convalidated FROM pg_constraint m WHERE m.conrelid IN "
    "('public.cj_memory_item'::regclass,'public.cj_memory_history_origin'::regclass) AND m.contype='c' ORDER BY 1,2")
PROFILE_COLUMNS=("SELECT p.grantee,p.privilege_type,string_agg(p.column_name,',' ORDER BY p.column_name) FROM information_schema.column_privileges p "
    "JOIN pg_class r ON r.oid=('public.'||p.table_name)::regclass WHERE p.table_schema='public' "
    "AND p.table_name='cj_traveler_profile' AND p.grantee<>pg_get_userbyid(r.relowner) GROUP BY 1,2 ORDER BY 1,2")
PROFILE_CHECKS=("SELECT count(*),bool_and(p.convalidated) FROM pg_constraint p WHERE p.conrelid='public.cj_traveler_profile'::regclass "
    "AND p.contype='c'")
READBACK_72={
    # cj_signin_admin: 18 column privileges, no table-level grant (so no DELETE anywhere)
    "SELECT count(*) FROM information_schema.column_privileges WHERE grantee='cj_signin_admin'":[[18]],
    "SELECT count(*) FROM information_schema.role_table_grants WHERE grantee='cj_signin_admin'":[[0]],
    # the one SECURITY DEFINER function in public (0066; owner and ACL checked by require_signin_email_match)
    "SELECT p.oid::regprocedure::text FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
    "WHERE n.nspname='public' AND p.prosecdef ORDER BY 1":[['cj_signin_admin_find_email(text)']],
    "SELECT tablename||'.'||policyname||'.'||cmd FROM pg_policies WHERE 'cj_signin_admin'=ANY(roles) ORDER BY 1":[
        ['cj_message_scope.signin_admin_act.UPDATE'],['cj_message_scope.signin_admin_read.SELECT'],
        ['cj_signin_identity.signin_admin_read.SELECT'],['cj_signin_password.signin_admin_read.SELECT'],
        ['cj_signin_pool.signin_admin_read.SELECT'],['cj_signin_staff_audit.signin_admin_audit.INSERT']],
    "SELECT tablename,count(*) FROM pg_policies WHERE tablename IN "
    "('cj_roadbook_place_cache','cj_signin_password','cj_signin_staff_audit') GROUP BY 1 ORDER BY 1":[
        ['cj_roadbook_place_cache',4],['cj_signin_password',6],['cj_signin_staff_audit',5]],
    # cj_message_scope keeps exactly its 63 trigger; the new tables carry only their reviewed ones
    "SELECT tgname FROM pg_trigger WHERE tgrelid='public.cj_message_scope'::regclass AND NOT tgisinternal ORDER BY 1":[
        ['cj_demo_guard_invitation']],
    "SELECT tgrelid::regclass::text||'.'||tgname FROM pg_trigger WHERE tgrelid IN ('public.cj_roadbook_place_cache'::regclass,"
    "'public.cj_signin_password'::regclass,'public.cj_signin_staff_audit'::regclass) AND NOT tgisinternal ORDER BY 1":[
        ['cj_roadbook_place_cache.cj_roadbook_place_cache_stamp'],['cj_signin_password.cj_signin_password_guard'],
        ['cj_signin_password.cj_signin_password_no_truncate'],['cj_signin_staff_audit.cj_signin_staff_audit_append_only'],
        ['cj_signin_staff_audit.cj_signin_staff_audit_no_truncate']],
    "SELECT relname,relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid IN ('public.cj_roadbook_place_cache'::regclass,"
    "'public.cj_signin_password'::regclass,'public.cj_signin_staff_audit'::regclass) ORDER BY 1":[
        ['cj_roadbook_place_cache',True,True],['cj_signin_password',True,True],['cj_signin_staff_audit',True,True]],
    # Opus P3 on #2590: who else may touch the new tables, and the trigger functions behind them. Owners are compared
    # with 0063's cj_signin_pool (the HK operator), never named.
    "SELECT g.table_name||'.'||g.grantee||'.'||string_agg(g.privilege_type,',' ORDER BY g.privilege_type) "
    "FROM information_schema.role_table_grants g JOIN pg_class c ON c.oid=('public.'||g.table_name)::regclass "
    "WHERE g.table_schema='public' AND g.table_name IN ('cj_roadbook_place_cache','cj_signin_password','cj_signin_staff_audit') "
    "AND g.grantee<>pg_get_userbyid(c.relowner) GROUP BY g.table_name,g.grantee ORDER BY 1":[
        ['cj_roadbook_place_cache.cj_local_cleanup.DELETE,SELECT'],['cj_roadbook_place_cache.cj_m1_runtime.INSERT,SELECT'],
        ['cj_signin_password.cj_local_cleanup.DELETE,SELECT'],['cj_signin_password.cj_signin_worker.SELECT'],
        ['cj_signin_staff_audit.cj_local_cleanup.DELETE,SELECT']],
    "SELECT g.table_name||'.'||g.grantee||'.'||g.privilege_type||'.'||count(*) "
    "FROM information_schema.column_privileges g JOIN pg_class c ON c.oid=('public.'||g.table_name)::regclass "
    "WHERE g.table_schema='public' AND g.table_name IN ('cj_roadbook_place_cache','cj_signin_password','cj_signin_staff_audit') "
    "AND g.grantee<>pg_get_userbyid(c.relowner) GROUP BY g.table_name,g.grantee,g.privilege_type ORDER BY 1":[
        ['cj_roadbook_place_cache.cj_local_cleanup.SELECT.4'],['cj_roadbook_place_cache.cj_m1_runtime.INSERT.4'],
        ['cj_roadbook_place_cache.cj_m1_runtime.SELECT.4'],['cj_signin_password.cj_local_cleanup.SELECT.5'],
        ['cj_signin_password.cj_signin_admin.SELECT.2'],['cj_signin_password.cj_signin_worker.INSERT.2'],
        ['cj_signin_password.cj_signin_worker.SELECT.5'],['cj_signin_password.cj_signin_worker.UPDATE.3'],
        ['cj_signin_staff_audit.cj_local_cleanup.SELECT.5'],['cj_signin_staff_audit.cj_local_cleanup.UPDATE.1'],
        ['cj_signin_staff_audit.cj_signin_admin.INSERT.3']],
    "SELECT relname,relowner=(SELECT relowner FROM pg_class WHERE oid='public.cj_signin_pool'::regclass) FROM pg_class "
    "WHERE oid IN ('public.cj_roadbook_place_cache'::regclass,'public.cj_signin_password'::regclass,"
    "'public.cj_signin_staff_audit'::regclass) ORDER BY 1":[
        ['cj_roadbook_place_cache',True],['cj_signin_password',True],['cj_signin_staff_audit',True]],
    # their trigger functions: invoker rights, fixed search_path, owned by the operator
    "SELECT DISTINCT p.oid::regprocedure::text,p.prosecdef,array_to_string(p.proconfig,';'),"
    "p.proowner=(SELECT relowner FROM pg_class WHERE oid='public.cj_signin_pool'::regclass) FROM pg_proc p "
    "JOIN pg_trigger t ON t.tgfoid=p.oid WHERE t.tgrelid IN ('public.cj_roadbook_place_cache'::regclass,"
    "'public.cj_signin_password'::regclass,'public.cj_signin_staff_audit'::regclass) AND NOT t.tgisinternal ORDER BY 1":[
        ['cj_roadbook_place_cache_stamp()',False,'search_path=pg_catalog, public, pg_temp',True],
        ['cj_signin_password_guard()',False,'search_path=pg_catalog, public, pg_temp',True],
        ['cj_signin_reject_truncate()',False,'search_path=pg_catalog, public, pg_temp',True],
        ['cj_signin_staff_audit_append_only()',False,'search_path=pg_catalog, public, pg_temp',True]],
    # ... and EXECUTE for nobody but their owner (a NULL ACL would mean PUBLIC)
    "SELECT count(*) FROM pg_proc p WHERE p.oid IN (SELECT tgfoid FROM pg_trigger WHERE tgrelid IN "
    "('public.cj_roadbook_place_cache'::regclass,'public.cj_signin_password'::regclass,'public.cj_signin_staff_audit'::regclass) "
    "AND NOT tgisinternal) AND (p.proacl IS NULL OR EXISTS (SELECT 1 FROM aclexplode(p.proacl) a WHERE a.grantee<>p.proowner))":[
        [0]],
    # S24 (0068 #2723, 0069 #2722, 0070 #2802): row level security on and forced on all six tables
    "SELECT relname,relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid IN "+NEW_OIDS+" ORDER BY relname":[
        ['cj_journey',True,True],['cj_journey_wish',True,True],['cj_lio_chat_review_consent',True,True],
        ['cj_lio_turn_trace',True,True],['cj_trip_ops_basis',True,True],['cj_trip_ops_proposal',True,True]],
    # every policy: command, permissive or restrictive, and its roles (cj_m1_runtime owner/retired, cj_local_cleanup
    # account erasure on the 0068 tables only)
    "SELECT tablename,policyname,cmd,permissive,array_to_string(roles,',') FROM pg_policies WHERE schemaname='public' "
    "AND tablename IN "+NEW_IN+" ORDER BY tablename,policyname":[
        ['cj_journey','account_retired','ALL','RESTRICTIVE','cj_m1_runtime'],
        ['cj_journey','cj_cleanup_delete','DELETE','PERMISSIVE','cj_local_cleanup'],
        ['cj_journey','cj_cleanup_owner','SELECT','PERMISSIVE','cj_local_cleanup'],
        ['cj_journey','cj_journey_owner','ALL','PERMISSIVE','cj_m1_runtime'],
        ['cj_journey_wish','account_retired','ALL','RESTRICTIVE','cj_m1_runtime'],
        ['cj_journey_wish','cj_cleanup_delete','DELETE','PERMISSIVE','cj_local_cleanup'],
        ['cj_journey_wish','cj_cleanup_owner','SELECT','PERMISSIVE','cj_local_cleanup'],
        ['cj_journey_wish','cj_journey_wish_owner','ALL','PERMISSIVE','cj_m1_runtime'],
        ['cj_lio_chat_review_consent','account_retired','ALL','RESTRICTIVE','cj_m1_runtime'],
        ['cj_lio_chat_review_consent','lio_chat_review_consent_runtime','ALL','PERMISSIVE','cj_m1_runtime'],
        ['cj_lio_turn_trace','account_retired','INSERT','RESTRICTIVE','cj_m1_runtime'],
        ['cj_lio_turn_trace','lio_trace_runtime_insert','INSERT','PERMISSIVE','cj_m1_runtime'],
        ['cj_lio_turn_trace','lio_trace_runtime_select','SELECT','PERMISSIVE','cj_m1_runtime'],
        ['cj_lio_turn_trace','lio_trace_runtime_update','UPDATE','PERMISSIVE','cj_m1_runtime'],
        ['cj_trip_ops_basis','account_retired','ALL','RESTRICTIVE','cj_m1_runtime'],
        ['cj_trip_ops_basis','cj_cleanup_delete','DELETE','PERMISSIVE','cj_local_cleanup'],
        ['cj_trip_ops_basis','cj_cleanup_owner','SELECT','PERMISSIVE','cj_local_cleanup'],
        ['cj_trip_ops_basis','cj_trip_ops_basis_owner','ALL','PERMISSIVE','cj_m1_runtime'],
        ['cj_trip_ops_proposal','account_retired','ALL','RESTRICTIVE','cj_m1_runtime'],
        ['cj_trip_ops_proposal','cj_cleanup_delete','DELETE','PERMISSIVE','cj_local_cleanup'],
        ['cj_trip_ops_proposal','cj_cleanup_owner','SELECT','PERMISSIVE','cj_local_cleanup'],
        ['cj_trip_ops_proposal','cj_trip_ops_proposal_owner','ALL','PERMISSIVE','cj_m1_runtime']],
    # their reviewed triggers, enabled, and the function each one runs
    "SELECT r.relname,t.tgname,t.tgenabled::text,f.proname FROM pg_trigger t JOIN pg_class r ON r.oid=t.tgrelid "
    "JOIN pg_proc f ON f.oid=t.tgfoid WHERE t.tgrelid IN "+NEW_OIDS+" AND NOT t.tgisinternal ORDER BY r.relname,t.tgname":[
        ['cj_journey','cj_journey_no_truncate','O','cj_journey_append_only'],
        ['cj_journey','cj_journey_order','O','cj_journey_order'],
        ['cj_journey_wish','cj_journey_wish_no_truncate','O','cj_journey_append_only'],
        ['cj_journey_wish','cj_journey_wish_order','O','cj_journey_wish_order'],
        ['cj_lio_chat_review_consent','cj_lio_chat_review_consent_no_truncate','O','cj_lio_chat_review_consent_reject_truncate'],
        ['cj_lio_chat_review_consent','cj_lio_chat_review_consent_order','O','cj_lio_chat_review_consent_order'],
        ['cj_lio_turn_trace','cj_lio_turn_trace_no_truncate','O','cj_lio_turn_trace_stamp'],
        ['cj_lio_turn_trace','cj_lio_turn_trace_stamp','O','cj_lio_turn_trace_stamp'],
        ['cj_trip_ops_basis','cj_trip_ops_basis_no_truncate','O','cj_journey_append_only'],
        ['cj_trip_ops_basis','cj_trip_ops_basis_no_update','O','cj_journey_append_only'],
        ['cj_trip_ops_basis','cj_trip_ops_basis_order','O','cj_trip_ops_basis_order'],
        ['cj_trip_ops_proposal','cj_trip_ops_proposal_no_truncate','O','cj_journey_append_only'],
        ['cj_trip_ops_proposal','cj_trip_ops_proposal_order','O','cj_trip_ops_proposal_order']],
    # table-level grants to anyone but the owner: no PUBLIC, no DELETE for the runtime, none at all on the trace
    "SELECT x.table_name,x.grantee,string_agg(x.privilege_type,',' ORDER BY x.privilege_type) "
    "FROM information_schema.role_table_grants x JOIN pg_class r ON r.oid=('public.'||x.table_name)::regclass "
    "WHERE x.table_schema='public' AND x.table_name IN "+NEW_IN+" AND x.grantee<>pg_get_userbyid(r.relowner) "
    "GROUP BY x.table_name,x.grantee ORDER BY x.table_name,x.grantee":[
        ['cj_journey','cj_local_cleanup','DELETE,SELECT'],['cj_journey','cj_m1_runtime','INSERT,SELECT'],
        ['cj_journey_wish','cj_local_cleanup','DELETE,SELECT'],['cj_journey_wish','cj_m1_runtime','INSERT,SELECT'],
        ['cj_lio_chat_review_consent','cj_m1_runtime','INSERT,SELECT'],
        ['cj_trip_ops_basis','cj_local_cleanup','DELETE,SELECT'],['cj_trip_ops_basis','cj_m1_runtime','INSERT,SELECT'],
        ['cj_trip_ops_proposal','cj_local_cleanup','DELETE,SELECT'],['cj_trip_ops_proposal','cj_m1_runtime','INSERT,SELECT']],
    # column privileges (table grants count once per column): the 0068 UPDATE column lists; on the trace the runtime
    # inserts 19 columns, reads only id, scope, expires_at, erased_at and blanks only input, output, meta
    "SELECT x.table_name,x.grantee,x.privilege_type,count(*) FROM information_schema.column_privileges x "
    "JOIN pg_class r ON r.oid=('public.'||x.table_name)::regclass WHERE x.table_schema='public' AND x.table_name IN "+NEW_IN+" "
    "AND x.grantee<>pg_get_userbyid(r.relowner) GROUP BY 1,2,3 ORDER BY x.table_name,x.grantee,x.privilege_type":[
        ['cj_journey','cj_local_cleanup','SELECT',15],['cj_journey','cj_m1_runtime','INSERT',15],
        ['cj_journey','cj_m1_runtime','SELECT',15],['cj_journey','cj_m1_runtime','UPDATE',8],
        ['cj_journey_wish','cj_local_cleanup','SELECT',11],['cj_journey_wish','cj_m1_runtime','INSERT',11],
        ['cj_journey_wish','cj_m1_runtime','SELECT',11],['cj_journey_wish','cj_m1_runtime','UPDATE',2],
        ['cj_lio_chat_review_consent','cj_m1_runtime','INSERT',6],['cj_lio_chat_review_consent','cj_m1_runtime','SELECT',6],
        ['cj_lio_turn_trace','cj_m1_runtime','INSERT',19],['cj_lio_turn_trace','cj_m1_runtime','SELECT',4],
        ['cj_lio_turn_trace','cj_m1_runtime','UPDATE',3],
        ['cj_trip_ops_basis','cj_local_cleanup','SELECT',13],['cj_trip_ops_basis','cj_m1_runtime','INSERT',13],
        ['cj_trip_ops_basis','cj_m1_runtime','SELECT',13],
        ['cj_trip_ops_proposal','cj_local_cleanup','SELECT',18],['cj_trip_ops_proposal','cj_m1_runtime','INSERT',18],
        ['cj_trip_ops_proposal','cj_m1_runtime','SELECT',18],['cj_trip_ops_proposal','cj_m1_runtime','UPDATE',3]],
    # owned by the operator (compared with 0063's cj_signin_pool, never named)
    "SELECT relname,relowner=(SELECT o.relowner FROM pg_class o WHERE o.oid='public.cj_signin_pool'::regclass) "
    "FROM pg_class WHERE oid IN "+NEW_OIDS+" ORDER BY relname":[
        ['cj_journey',True],['cj_journey_wish',True],['cj_lio_chat_review_consent',True],['cj_lio_turn_trace',True],
        ['cj_trip_ops_basis',True],['cj_trip_ops_proposal',True]],
    # their trigger functions: invoker rights, fixed search_path, owned by the operator
    "SELECT DISTINCT f.proname,f.pronargs,f.prosecdef,array_to_string(f.proconfig,';'),"
    "f.proowner=(SELECT o.relowner FROM pg_class o WHERE o.oid='public.cj_signin_pool'::regclass) FROM pg_proc f "
    "JOIN pg_trigger t ON t.tgfoid=f.oid WHERE t.tgrelid IN "+NEW_OIDS+" AND NOT t.tgisinternal ORDER BY f.proname":[
        ['cj_journey_append_only',0,False,'search_path=pg_catalog, public, pg_temp',True],
        ['cj_journey_order',0,False,'search_path=pg_catalog, public, pg_temp',True],
        ['cj_journey_wish_order',0,False,'search_path=pg_catalog, public, pg_temp',True],
        ['cj_lio_chat_review_consent_order',0,False,'search_path=pg_catalog, public, pg_temp',True],
        ['cj_lio_chat_review_consent_reject_truncate',0,False,'search_path=pg_catalog, public, pg_temp',True],
        ['cj_lio_turn_trace_stamp',0,False,'search_path=pg_catalog, public, pg_temp',True],
        ['cj_trip_ops_basis_order',0,False,'search_path=pg_catalog, public, pg_temp',True],
        ['cj_trip_ops_proposal_order',0,False,'search_path=pg_catalog, public, pg_temp',True]],
    # ... and EXECUTE for nobody but their owner (a NULL ACL would mean PUBLIC)
    "SELECT count(*) FROM pg_proc f WHERE f.oid IN (SELECT t.tgfoid FROM pg_trigger t WHERE t.tgrelid IN "+NEW_OIDS+" "
    "AND NOT t.tgisinternal) AND (f.proacl IS NULL OR EXISTS (SELECT 1 FROM aclexplode(f.proacl) e WHERE e.grantee<>f.proowner))":[
        [0]],
    # S24 0071 (#3278): its four new tables, RLS on and forced
    "SELECT m.relname,m.relrowsecurity,m.relforcerowsecurity FROM pg_class m WHERE m.oid IN "+MEMORY_OIDS+" ORDER BY m.relname":
        [
        ['cj_memory_consent_event', True, True], ['cj_memory_deletion_record', True, True],
        ['cj_memory_erasure_pre0071', True, True], ['cj_memory_item_span', True, True]],
    # every policy on them, and the restrictive legacy-insert policy 0071 adds to cj_memory_item
    "SELECT m.tablename,m.policyname,m.cmd,m.permissive,array_to_string(m.roles,',') FROM pg_policies m "
    "WHERE m.schemaname='public' AND (m.tablename IN "+MEMORY_IN+" OR m.policyname='memory_legacy_insert') "
    "ORDER BY m.tablename,m.policyname":[
        ['cj_memory_consent_event', 'account_retired', 'ALL', 'RESTRICTIVE', 'cj_m1_runtime'],
        ['cj_memory_consent_event', 'own', 'ALL', 'PERMISSIVE', 'cj_m1_runtime'],
        ['cj_memory_deletion_record', 'account_retired', 'ALL', 'RESTRICTIVE', 'cj_m1_runtime'],
        ['cj_memory_deletion_record', 'cleanup', 'ALL', 'PERMISSIVE', 'cj_local_cleanup'],
        ['cj_memory_deletion_record', 'frozen_item', 'INSERT', 'RESTRICTIVE', 'cj_m1_runtime'],
        ['cj_memory_deletion_record', 'own', 'ALL', 'PERMISSIVE', 'cj_m1_runtime'],
        ['cj_memory_erasure_pre0071', 'cleanup', 'ALL', 'PERMISSIVE', 'cj_local_cleanup'],
        ['cj_memory_item', 'memory_legacy_insert', 'INSERT', 'RESTRICTIVE', 'cj_m1_runtime'],
        ['cj_memory_item_span', 'account_retired', 'ALL', 'RESTRICTIVE', 'cj_m1_runtime'],
        ['cj_memory_item_span', 'cleanup', 'ALL', 'PERMISSIVE', 'cj_local_cleanup'],
        ['cj_memory_item_span', 'own', 'ALL', 'PERMISSIVE', 'cj_m1_runtime']],
    # their triggers, enabled, and the function each runs
    "SELECT r.relname,m.tgname,m.tgenabled::text,f.proname FROM pg_trigger m JOIN pg_class r ON r.oid=m.tgrelid "
    "JOIN pg_proc f ON f.oid=m.tgfoid WHERE m.tgrelid IN "+MEMORY_OIDS+" AND NOT m.tgisinternal ORDER BY r.relname,m.tgname":
        [
        ['cj_memory_consent_event', 'cj_memory_consent_no_truncate', 'O', 'cj_lio_memory_consent_reject_truncate'],
        ['cj_memory_consent_event', 'cj_memory_consent_order', 'O', 'cj_memory_consent_order'],
        ['cj_memory_deletion_record', 'cj_memory_account_delete_only', 'O', 'cj_memory_account_delete_only'],
        ['cj_memory_deletion_record', 'cj_memory_complete_deletion', 'O', 'cj_memory_complete_deletion'],
        ['cj_memory_erasure_pre0071', 'cj_memory_account_delete_only', 'O', 'cj_memory_account_delete_only']],
    # table-level grants to anyone but the owner
    "SELECT m.table_name,m.grantee,string_agg(m.privilege_type,',' ORDER BY m.privilege_type) "
    "FROM information_schema.role_table_grants m JOIN pg_class r ON r.oid=('public.'||m.table_name)::regclass "
    "WHERE m.table_schema='public' AND m.table_name IN "+MEMORY_IN+" AND m.grantee<>pg_get_userbyid(r.relowner) "
    "GROUP BY m.table_name,m.grantee ORDER BY m.table_name,m.grantee":[
        ['cj_memory_consent_event', 'cj_m1_runtime', 'INSERT,SELECT'],
        ['cj_memory_erasure_pre0071', 'cj_local_cleanup', 'SELECT'],
        ['cj_memory_item_span', 'cj_local_cleanup', 'DELETE,SELECT'],
        ['cj_memory_item_span', 'cj_m1_runtime', 'INSERT,SELECT']],
    # column privileges on them, and the runtime's UPDATE on the four new cj_memory_item columns 0071 grants
    "SELECT m.table_name,m.grantee,m.privilege_type,count(*) FROM information_schema.column_privileges m "
    "JOIN pg_class r ON r.oid=('public.'||m.table_name)::regclass WHERE m.table_schema='public' AND (m.table_name IN "+MEMORY_IN+" "
    "OR m.table_name='cj_memory_item' AND m.column_name IN ('command_schema','provenance','tier','trip_class',"
    "'superseded_by_sha256','state_changed_at','expires_at','reviewed_at','duration')) "
    "AND m.grantee<>pg_get_userbyid(r.relowner) GROUP BY 1,2,3 ORDER BY m.table_name,m.grantee,m.privilege_type":[
        ['cj_memory_consent_event', 'cj_m1_runtime', 'INSERT', 8],
        ['cj_memory_consent_event', 'cj_m1_runtime', 'SELECT', 8],
        ['cj_memory_deletion_record', 'cj_local_cleanup', 'SELECT', 3],
        ['cj_memory_deletion_record', 'cj_local_cleanup', 'UPDATE', 1],
        ['cj_memory_deletion_record', 'cj_m1_runtime', 'INSERT', 8],
        ['cj_memory_erasure_pre0071', 'cj_local_cleanup', 'SELECT', 2],
        ['cj_memory_item', 'cj_local_cleanup', 'SELECT', 9], ['cj_memory_item', 'cj_m1_runtime', 'INSERT', 9],
        ['cj_memory_item', 'cj_m1_runtime', 'SELECT', 9], ['cj_memory_item', 'cj_m1_runtime', 'UPDATE', 4],
        ['cj_memory_item_span', 'cj_local_cleanup', 'SELECT', 10],
        ['cj_memory_item_span', 'cj_m1_runtime', 'INSERT', 10],
        ['cj_memory_item_span', 'cj_m1_runtime', 'SELECT', 10]],
    # owned by the operator (compared with 0063's cj_signin_pool, never named)
    "SELECT m.relname,m.relowner=(SELECT o.relowner FROM pg_class o WHERE o.oid='public.cj_signin_pool'::regclass) "
    "FROM pg_class m WHERE m.oid IN "+MEMORY_OIDS+" ORDER BY m.relname":[
        ['cj_memory_consent_event', True], ['cj_memory_deletion_record', True], ['cj_memory_erasure_pre0071', True],
        ['cj_memory_item_span', True]],
    # 0071's trigger functions: invoker rights, fixed search_path, owned by the operator, EXECUTE for nobody else
    "SELECT m.proname,m.pronargs,m.prosecdef,array_to_string(m.proconfig,';'),"
    "m.proowner=(SELECT o.relowner FROM pg_class o WHERE o.oid='public.cj_signin_pool'::regclass),"
    "m.proacl IS NULL OR EXISTS (SELECT 1 FROM aclexplode(m.proacl) e WHERE e.grantee<>m.proowner) FROM pg_proc m "
    "JOIN pg_namespace n ON n.oid=m.pronamespace WHERE n.nspname='public' AND m.proname IN "+MEMORY_FUNCTIONS+" ORDER BY m.proname":
        [
        ['cj_memory_account_delete_only', 0, False, 'search_path=pg_catalog, public, pg_temp', True, False],
        ['cj_memory_complete_deletion', 0, False, 'search_path=pg_catalog, public, pg_temp', True, False],
        ['cj_memory_consent_order', 0, False, 'search_path=pg_catalog, public, pg_temp', True, False]],
    # the 0071 constraints on the two original tables exist and are validated (cj_memory_subject: precheck 12-15)
    ITEM_CHECKS:[
        ['cj_memory_history_origin', 'cj_memory_history_origin_decision_source_sha256_check', True],
        ['cj_memory_history_origin', 'cj_memory_history_origin_origin_refs_check', True],
        ['cj_memory_history_origin', 'cj_memory_origin_shape', True],
        ['cj_memory_item', 'cj_memory_command_shape', True],
        ['cj_memory_item', 'cj_memory_context_kind_check', True], ['cj_memory_item', 'cj_memory_item_check', True],
        ['cj_memory_item', 'cj_memory_item_extent_check', True],
        ['cj_memory_item', 'cj_memory_item_provenance_check', True],
        ['cj_memory_item', 'cj_memory_item_status_check', True],
        ['cj_memory_item', 'cj_memory_item_superseded_by_sha256_check', True],
        ['cj_memory_item', 'cj_memory_item_trip_class_check', True],
        ['cj_memory_item', 'cj_memory_item_version_check', True],
        ['cj_memory_item', 'cj_memory_private_shape', True], ['cj_memory_item', 'cj_memory_state_shape', True],
        ['cj_memory_item', 'cj_memory_subject', True]],
    # S25 0072 (#3315): cj_traveler_profile, RLS on and forced
    "SELECT p.relname,p.relrowsecurity,p.relforcerowsecurity FROM pg_class p WHERE p.oid='public.cj_traveler_profile'::regclass":[
        ['cj_traveler_profile',True,True]],
    # its two policies: the runtime's own row (permissive) and the retired-account guard (restrictive), runtime only
    "SELECT p.policyname,p.cmd,p.permissive,array_to_string(p.roles,',') FROM pg_policies p "
    "WHERE p.schemaname='public' AND p.tablename='cj_traveler_profile' ORDER BY p.policyname":[
        ['account_retired','ALL','RESTRICTIVE','cj_m1_runtime'],
        ['traveler_profile_runtime','ALL','PERMISSIVE','cj_m1_runtime']],
    # no trigger of its own
    "SELECT count(*) FROM pg_trigger p WHERE p.tgrelid='public.cj_traveler_profile'::regclass AND NOT p.tgisinternal":[[0]],
    # table-level grants to anyone but the owner: SELECT and INSERT for the runtime, no DELETE, no PUBLIC
    "SELECT p.grantee,string_agg(p.privilege_type,',' ORDER BY p.privilege_type) FROM information_schema.role_table_grants p "
    "JOIN pg_class r ON r.oid=('public.'||p.table_name)::regclass WHERE p.table_schema='public' "
    "AND p.table_name='cj_traveler_profile' AND p.grantee<>pg_get_userbyid(r.relowner) GROUP BY p.grantee ORDER BY p.grantee":[
        ['cj_m1_runtime','INSERT,SELECT']],
    # column privileges: all seven columns readable and insertable, UPDATE on the six it may change (never scope)
    PROFILE_COLUMNS:[
        ['cj_m1_runtime','INSERT','birth_year_month,help_with,needs,needs_other,preferred_name,scope,updated_at'],
        ['cj_m1_runtime','SELECT','birth_year_month,help_with,needs,needs_other,preferred_name,scope,updated_at'],
        ['cj_m1_runtime','UPDATE','birth_year_month,help_with,needs,needs_other,preferred_name,updated_at']],
    # owned by the operator (compared with 0063's cj_signin_pool, never named)
    "SELECT p.relname,p.relowner=(SELECT o.relowner FROM pg_class o WHERE o.oid='public.cj_signin_pool'::regclass) "
    "FROM pg_class p WHERE p.oid='public.cj_traveler_profile'::regclass":[['cj_traveler_profile',True]],
    # the erasure path: its one foreign key cascades from cj_message_scope (the existing account hook), and every
    # CHECK is validated
    "SELECT p.confrelid::regclass::text,p.confdeltype::text,p.convalidated FROM pg_constraint p "
    "WHERE p.conrelid='public.cj_traveler_profile'::regclass AND p.contype='f'":[
        ['cj_message_scope','c',True]],
    PROFILE_CHECKS:[[5,True]],
}

# S26: the 44-query catalog at 76 (S25's 37 with S26's 3 updates and 7 S26 checks).
READBACK_76=dict(READBACK_72)
READBACK_76[ITEM_CHECKS]=sorted(READBACK_72[ITEM_CHECKS]+[['cj_memory_item','cj_memory_item_me_changed_at_check',True]])
READBACK_76[PROFILE_COLUMNS]=[[role,privilege,'avatar_id,'+columns] for role,privilege,columns in READBACK_72[PROFILE_COLUMNS]]
READBACK_76[PROFILE_CHECKS]=[[7,True]]

# pg_get_constraintdef and pg_get_triggerdef use the reviewed PG17 operator search path.
# Check the exact bodies, not just the names of constraints or the sizes of their lists.
SCOPE_CHECK="CHECK ((message_scope ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'::text))"
CHECKS="""SELECT /* S26 checks */ c.relname,k.conname,k.convalidated,pg_get_constraintdef(k.oid)
 FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid
 WHERE c.relnamespace='public'::regnamespace AND k.contype='c' AND k.conname IN
 ('cj_trip_ops_proposal_message_scope_check','cj_lio_muted_reminder_kinds',
  'cj_traveler_profile_content_time_check','cj_traveler_profile_avatar_id_check',
  'cj_memory_item_me_changed_at_check','cj_memory_scope_memory_updated_at_check') ORDER BY 1,2"""
COLUMNS="""SELECT /* S26 columns */ table_name,column_name,udt_name,is_nullable,column_default
 FROM information_schema.columns WHERE table_schema='public' AND (table_name,column_name) IN
 (('cj_message_receipt','lio_muted_reminder_kinds'),('cj_memory_item','me_changed_at'),
  ('cj_memory_scope','memory_updated_at'),('cj_traveler_profile','avatar_id'),
  ('cj_traveler_profile','updated_at')) ORDER BY 1,2"""
PROFILE_TIME=['cj_traveler_profile','updated_at','timestamptz','NO','clock_timestamp()']
TRIP_SCOPE=['cj_trip_ops_proposal','cj_trip_ops_proposal_message_scope_check',True,SCOPE_CHECK]
READBACK_76[CHECKS]=[
    ['cj_memory_item','cj_memory_item_me_changed_at_check',True,'CHECK (isfinite(me_changed_at))'],
    ['cj_memory_scope','cj_memory_scope_memory_updated_at_check',True,'CHECK (isfinite(memory_updated_at))'],
    ['cj_message_receipt','cj_lio_muted_reminder_kinds',True,
     "CHECK (((lio_muted_reminder_kinds IS NULL) OR ((array_ndims(lio_muted_reminder_kinds) = 1) AND "
     "((cardinality(lio_muted_reminder_kinds) >= 1) AND (cardinality(lio_muted_reminder_kinds) <= 8)) AND "
     "(array_position(lio_muted_reminder_kinds, NULL::text) IS NULL) AND (lio_muted_reminder_kinds <@ "
     "ARRAY['booking_release'::text, 'closed_day'::text, 'last_service'::text, 'weather_alert'::text, "
     "'visa_stay'::text, 'flight_change'::text, 'train_check'::text, 'leave'::text]) AND "
     "(demo_dialogue_input_sha256 IS NOT NULL) AND (NOT (demo_dialogue_protocol IS DISTINCT FROM 'LIO-message.1'::text)))))"],
    ['cj_traveler_profile','cj_traveler_profile_avatar_id_check',True,
     "CHECK (((avatar_id IS NULL) OR (avatar_id = ANY (ARRAY['panda'::text, 'monkey'::text, 'koi'::text, "
     "'crane'::text, 'lantern'::text, 'xiaolongbao'::text, 'train'::text, 'teapot'::text, 'dragon'::text, "
     "'rabbit'::text, 'cat'::text, 'yak'::text, 'tiger'::text, 'deer'::text, 'camel'::text, 'swallow'::text]))))"],
    ['cj_traveler_profile','cj_traveler_profile_content_time_check',True,
     "CHECK (((updated_at IS NOT NULL) OR ((preferred_name IS NULL) AND (birth_year_month IS NULL) AND "
     "(cardinality(help_with) = 0) AND (needs = '{}'::jsonb) AND (needs_other IS NULL))))"],
    TRIP_SCOPE[:3]+[SCOPE_CHECK.replace('_.:-','_.:/-')]]
READBACK_76[COLUMNS]=[
    ['cj_memory_item','me_changed_at','timestamptz','YES',None],
    ['cj_memory_scope','memory_updated_at','timestamptz','YES',None],
    ['cj_message_receipt','lio_muted_reminder_kinds','_text','YES',None],
    ['cj_traveler_profile','avatar_id','text','YES',None],
    ['cj_traveler_profile','updated_at','timestamptz','YES','clock_timestamp()']]
READBACK_76["""SELECT /* S26 RLS */ relname,relrowsecurity,relforcerowsecurity,
 relowner=(SELECT relowner FROM pg_class WHERE oid='public.cj_signin_pool'::regclass)
 FROM pg_class WHERE relnamespace='public'::regnamespace
 AND relname IN ('cj_memory_item','cj_memory_scope','cj_message_receipt') ORDER BY 1"""]=[
    [name,True,True,True] for name in ('cj_memory_item','cj_memory_scope','cj_message_receipt')]
# Count every grantee (including PUBLIC). Table-wide INSERT would cover the new markers too.
READBACK_76["""SELECT /* S26 grants */ p.table_name,p.grantee,p.privilege_type,
 string_agg(p.column_name,',' ORDER BY p.column_name)
 FROM information_schema.column_privileges p JOIN pg_class r ON r.oid=('public.'||p.table_name)::regclass
 WHERE p.table_schema='public' AND p.grantee<>pg_get_userbyid(r.relowner) AND
 ((p.table_name,p.column_name) IN (('cj_message_receipt','lio_muted_reminder_kinds'),
 ('cj_memory_scope','memory_updated_at'),('cj_memory_item','me_changed_at')) OR
 (p.table_name IN ('cj_memory_scope','cj_memory_item') AND p.privilege_type='INSERT'))
 GROUP BY 1,2,3 ORDER BY 1,2,3"""]=[
    ['cj_memory_item','cj_local_cleanup','SELECT','me_changed_at'],
    ['cj_memory_item','cj_m1_runtime','INSERT',
     'command_schema,context_id,context_kind,duration,expires_at,extent,item_id,original_input,provenance,recorded_at,'
     'reviewed_at,scope,slot,source_id,source_version,state_changed_at,status,subject,superseded_by_sha256,tier,'
     'travel_context_id,trip_class,version'],
    ['cj_memory_item','cj_m1_runtime','SELECT','me_changed_at'],
    ['cj_memory_scope','cj_local_cleanup','SELECT','memory_updated_at'],
    ['cj_memory_scope','cj_m1_runtime','INSERT','active,epoch,scope'],
    ['cj_memory_scope','cj_m1_runtime','SELECT','memory_updated_at'],
    ['cj_message_receipt','cj_local_cleanup','SELECT','lio_muted_reminder_kinds'],
    ['cj_message_receipt','cj_m1_runtime','INSERT','lio_muted_reminder_kinds'],
    ['cj_message_receipt','cj_m1_runtime','SELECT','lio_muted_reminder_kinds'],
    ['cj_message_receipt','cj_m1_runtime','UPDATE','lio_muted_reminder_kinds']]
READBACK_76["""SELECT /* S26 triggers */ t.tgenabled::text,pg_get_triggerdef(t.oid)
 FROM pg_trigger t JOIN pg_proc f ON f.oid=t.tgfoid
 WHERE NOT t.tgisinternal AND (t.tgname IN ('cj_lio_muted_reminder_kinds_immutable',
 'cj_memory_refresh_scope','cj_memory_stamp_scope','cj_memory_visible_change') OR
 f.proname IN ('cj_lio_muted_reminder_kinds_guard','cj_memory_refresh_scope','cj_memory_stamp_scope',
 'cj_memory_visible_change')) ORDER BY t.tgname"""]=[
    ['O','CREATE TRIGGER cj_lio_muted_reminder_kinds_immutable BEFORE UPDATE OF lio_muted_reminder_kinds '
     'ON public.cj_message_receipt FOR EACH ROW EXECUTE FUNCTION cj_lio_muted_reminder_kinds_guard()'],
    ['O','CREATE TRIGGER cj_memory_refresh_scope AFTER INSERT OR UPDATE OF original_input, status '
     'ON public.cj_memory_item FOR EACH ROW EXECUTE FUNCTION cj_memory_refresh_scope()'],
    ['O','CREATE TRIGGER cj_memory_stamp_scope BEFORE UPDATE OF epoch ON public.cj_memory_scope '
     'FOR EACH ROW WHEN ((new.epoch = old.epoch)) EXECUTE FUNCTION cj_memory_stamp_scope()'],
    ['O','CREATE TRIGGER cj_memory_visible_change BEFORE INSERT OR UPDATE OF original_input, status '
     'ON public.cj_memory_item FOR EACH ROW EXECUTE FUNCTION cj_memory_visible_change()']]
READBACK_76["""SELECT /* S26 functions */ f.proname,f.pronargs,f.prosecdef,array_to_string(f.proconfig,';'),
 f.proowner=(SELECT relowner FROM pg_class WHERE oid='public.cj_signin_pool'::regclass),
 f.proacl IS NULL OR EXISTS(SELECT 1 FROM aclexplode(f.proacl) e WHERE e.grantee<>f.proowner),
 encode(sha256(convert_to(f.prosrc,'UTF8')),'hex')
 FROM pg_proc f WHERE f.pronamespace='public'::regnamespace AND f.proname IN
 ('cj_lio_muted_reminder_kinds_guard','cj_memory_refresh_scope','cj_memory_stamp_scope','cj_memory_visible_change')
 ORDER BY f.proname"""]=[
    [name,0,False,'search_path=pg_catalog, public'+suffix,True,False,body] for name,suffix,body in (
        ('cj_lio_muted_reminder_kinds_guard', '', '2e7de29568507ed51415fa3226ee1a3808b18b8c6a461fd8bb14e499eae226df'),
        ('cj_memory_refresh_scope', ', pg_temp', 'cb71000adaf4acea00a010c422bf7a1a47e4d3d694fa097a70071df92c175c73'),
        ('cj_memory_stamp_scope', ', pg_temp', '8d6fcc3c667216dcd4d8782304d8853392a7954a86834d77838d5b3f9e25f134'),
        ('cj_memory_visible_change', ', pg_temp', '812e89a99d4a00f09587089def4afe24f2163949794611470b022332d013de1e'),
    )]
READBACK_76["""SELECT /* S26 index */ i.indisvalid,i.indisready,pg_get_indexdef(i.indexrelid)
 FROM pg_index i WHERE i.indexrelid=to_regclass('public.cj_memory_me_latest')"""]=[
    [True,True,'CREATE INDEX cj_memory_me_latest ON public.cj_memory_item USING btree '
     '(scope, me_changed_at DESC) WHERE (me_changed_at IS NOT NULL)']]

# S27 (0077_i18n_7lang, Refs #1702): retain all 44 S26 readbacks; among them only PROFILE_COLUMNS and PROFILE_CHECKS
# change, plus DIALOGUE_ORIGIN_CHECK (2 locales at 76, 7 locales at 77) and five S27 catalog readbacks.
READBACK=dict(READBACK_76)
READBACK[PROFILE_COLUMNS]=[
    [role,privilege,columns.replace('needs_other,preferred_name','needs_other,preferred_language,preferred_name')]
    for role,privilege,columns in READBACK_76[PROFILE_COLUMNS]]
READBACK[PROFILE_CHECKS]=[[8,True]]
DIALOGUE_ORIGIN_CHECK=("""SELECT /* S27 origin */ c.relname,k.conname,k.convalidated,pg_get_constraintdef(k.oid)
 FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid
 WHERE c.relnamespace='public'::regnamespace AND k.contype='c' AND k.conname='cj_demo_dialogue_origin'""")
DIALOGUE_ORIGIN_76=['cj_message_receipt','cj_demo_dialogue_origin',True,
    "CHECK ((((demo_dialogue_input_sha256 IS NULL) AND (demo_dialogue_locale IS NULL)) OR "
    "((demo_dialogue_input_sha256 IS NOT NULL) AND (demo_dialogue_input_sha256 ~ '^[0-9a-f]{64}$'::text) AND "
    "(demo_dialogue_locale IS NOT NULL) AND (demo_dialogue_locale = ANY (ARRAY['zh'::text, 'en'::text])) AND "
    "(NOT (travel_reference_version IS DISTINCT FROM 1)))))"]
DIALOGUE_ORIGIN_77=['cj_message_receipt','cj_demo_dialogue_origin',True,
    "CHECK ((((demo_dialogue_input_sha256 IS NULL) AND (demo_dialogue_locale IS NULL)) OR "
    "((demo_dialogue_input_sha256 IS NOT NULL) AND (demo_dialogue_input_sha256 ~ '^[0-9a-f]{64}$'::text) AND "
    "(demo_dialogue_locale IS NOT NULL) AND "
    "(demo_dialogue_locale = ANY (ARRAY['zh'::text, 'en'::text, 'fr'::text, 'ja'::text, 'ru'::text, 'es'::text, 'ko'::text])) AND "
    "(NOT (travel_reference_version IS DISTINCT FROM 1)))))"]
READBACK[DIALOGUE_ORIGIN_CHECK]=[DIALOGUE_ORIGIN_77]
READBACK["""SELECT /* S27 checks */ c.relname,k.conname,k.convalidated,pg_get_constraintdef(k.oid)
 FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid
 WHERE c.relnamespace='public'::regnamespace AND k.contype='c'
 AND k.conname='cj_traveler_profile_preferred_language_check'"""]=[
    ['cj_traveler_profile','cj_traveler_profile_preferred_language_check',True,
     "CHECK (((preferred_language IS NULL) OR "
     "(preferred_language = ANY (ARRAY['zh'::text, 'en'::text, 'fr'::text, 'ja'::text, 'ru'::text, 'es'::text, 'ko'::text]))))"]]
READBACK["""SELECT /* S27 columns */ table_name,column_name,udt_name,is_nullable,column_default
 FROM information_schema.columns WHERE table_schema='public'
 AND table_name='cj_traveler_profile' AND column_name='preferred_language'"""]=[
    ['cj_traveler_profile','preferred_language','text','YES',None]]
READBACK["""SELECT /* S27 grants */ p.table_name,p.grantee,p.privilege_type,
 string_agg(p.column_name,',' ORDER BY p.column_name)
 FROM information_schema.column_privileges p JOIN pg_class r ON r.oid=('public.'||p.table_name)::regclass
 WHERE p.table_schema='public' AND p.grantee<>pg_get_userbyid(r.relowner)
 AND p.table_name='cj_traveler_profile' AND p.column_name='preferred_language'
 GROUP BY 1,2,3 ORDER BY 1,2,3"""]=[
    ['cj_traveler_profile','cj_m1_runtime','INSERT','preferred_language'],
    ['cj_traveler_profile','cj_m1_runtime','SELECT','preferred_language'],
    ['cj_traveler_profile','cj_m1_runtime','UPDATE','preferred_language']]
READBACK["""SELECT r.relname,r.relrowsecurity,r.relforcerowsecurity,
 r.relowner=(SELECT relowner FROM pg_class WHERE oid='public.cj_signin_pool'::regclass)
 FROM pg_class r WHERE r.relnamespace='public'::regnamespace
 AND r.relname IN ('cj_message_receipt','cj_traveler_profile') /* S27 RLS */ ORDER BY 1"""]=[
    ['cj_message_receipt',True,True,True],
    ['cj_traveler_profile',True,True,True]]
READBACK["""SELECT /* S27 triggers */ t.tgenabled::text,pg_get_triggerdef(t.oid)
 FROM pg_trigger t JOIN pg_proc f ON f.oid=t.tgfoid
 WHERE NOT t.tgisinternal AND t.tgrelid='public.cj_message_receipt'::regclass
 AND t.tgname IN ('cj_demo_dialogue_origin_immutable','cj_lio_wire_origin_immutable')
 ORDER BY t.tgname"""]=[
    ['O','CREATE TRIGGER cj_demo_dialogue_origin_immutable BEFORE UPDATE OF demo_dialogue_input_sha256, '
     'demo_dialogue_locale ON public.cj_message_receipt FOR EACH ROW EXECUTE FUNCTION cj_demo_dialogue_origin_guard()'],
    ['O','CREATE TRIGGER cj_lio_wire_origin_immutable BEFORE INSERT OR UPDATE '
     'ON public.cj_message_receipt FOR EACH ROW EXECUTE FUNCTION cj_lio_wire_origin_guard()']]

# #3340: registry drift cannot be repaired by re-pinning file digests. Verify
# the frozen target set for each operation, not an aggregate step count.
CLEANUP_IDLE="""SELECT
 NOT EXISTS(SELECT FROM unnest(ARRAY['public.cj_cleanup_operation'::regclass,'public.cj_cleanup_step'::regclass,
   'public.cj_cleanup_domain_result'::regclass,'public.cj_memory_erasure_manifest'::regclass,
   'public.cj_cleanup_request'::regclass,'public.cj_account_fence'::regclass,'public.cj_cleanup_account_gate'::regclass])
   rel WHERE row_security_active(rel))
 AND NOT EXISTS(SELECT FROM public.cj_memory_erasure_manifest)
 AND NOT EXISTS(SELECT FROM public.cj_cleanup_account_gate WHERE reason IS NOT NULL)
 AND NOT EXISTS(
   SELECT FROM public.cj_cleanup_request q
   FULL JOIN (SELECT * FROM public.cj_cleanup_operation WHERE purpose='account') o USING(subject_digest,operation_id)
   LEFT JOIN public.cj_account_fence f ON (f.subject_digest,f.operation_id)=(q.subject_digest,q.operation_id)
   WHERE q.phase IS DISTINCT FROM 'confirmed' OR o.operation_id IS NULL OR f.operation_id IS NULL
     OR q.registry_bytes IS DISTINCT FROM o.registry_bytes OR q.inventory IS DISTINCT FROM o.inventory
     OR q.plan_digest IS DISTINCT FROM o.plan_digest OR q.confirmation_digest IS DISTINCT FROM o.confirmation_digest)
 AND NOT EXISTS(
   SELECT FROM public.cj_cleanup_operation o
   CROSS JOIN LATERAL (
     SELECT array_agg(s.target ORDER BY s.target COLLATE "C") AS actual,
            bool_and(s.state='confirmed' AND s.receipt_bytes IS NOT NULL
                     AND r.receipt_bytes IS NOT DISTINCT FROM s.receipt_bytes
                     AND r.request_digest IS NOT DISTINCT FROM s.request_digest) AS verified
     FROM public.cj_cleanup_step s LEFT JOIN public.cj_cleanup_domain_result r USING(subject_digest,operation_id,invocation_id)
     WHERE (s.subject_digest,s.operation_id)=(o.subject_digest,o.operation_id)) steps
   WHERE o.purpose IN ('memory','account') AND (
     o.blocked OR steps.verified IS NOT TRUE OR
     steps.actual IS DISTINCT FROM ARRAY(SELECT n FROM jsonb_array_elements_text(o.targets) n ORDER BY n COLLATE "C") OR
     steps.actual IS DISTINCT FROM CASE WHEN o.purpose='memory' THEN
       ARRAY['business/cleanup-metadata','business/memory-authoritative','business/memory-management-actions',
             'business/message','business/trip-authoritative','business/usage','checkpoints/run','memory-derived']
       ELSE ARRAY(SELECT n FROM jsonb_array_elements_text(o.inventory) n ORDER BY n COLLATE "C") END))"""

# A missing counter must not be confused with a clean rollback.
EMPTY_ROLLBACK={
    77:{'cj_traveler_profile[preferred_language]':0,
        'cj_message_receipt[demo_dialogue_locale non-zh/en]':0},
}

QUALIFY=PREFIX+(
    "from deploy.hk import demo_schema,schema_chain;import migrate\n"
    "with checkpoint.operator()as pair:\n db=pair[0]\n with db.transaction():\n"
    "  db.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED READ ONLY')\n"
    "  assert migrate.applied(db)==list(range(1,"+str(TARGET+1)+"))\n"
    # Require full visibility, a fresh snapshot and both 0077 downgrade guards.
    "  assert demo_schema.rollback_step_rows(db,"+str(TARGET)+")=="+repr(EMPTY_ROLLBACK)+"\n"
    "  assert db.execute("+repr(CLEANUP_IDLE)+").fetchone()==(True,), 'unfinished erasure or account cleanup'\n"
    "  assert db.execute(\"SELECT rolcanlogin FROM pg_roles WHERE rolname='cj_ops_console'\").fetchall()==[(False,)]\n"
    # Login-gated roles (cj_signin_worker, later ones too): NOLOGIN, or LOGIN with JT's signed marker for this lineage.
    "  demo_schema.require_login_gated_roles(db,Path('/control'),checkpoint.identity(db)[1])\n"
    # 0066's email match owner: NOLOGIN, no members, the definer function as reviewed.
    "  demo_schema.require_signin_email_match(db)\n"
    # Grants, policies, triggers and RLS: the checkpoint export compares tables, rows and sequences only (L3 on #2590).
    "  for query,want in "+repr(sorted(READBACK.items()))+":\n"
    "   assert [list(r) for r in db.execute(query).fetchall()]==want,query\n"
    # Pool rows: none before formal sign-in opens; from then on the byte-identical row comparison covers them.
    +("  assert db.execute("+repr(POOL_ROWS)+").fetchone()==(0,)\n" if TARGET==63 else "")
    +"".join("  assert db.execute("+repr('SELECT count(*) FROM '+table+' WHERE ('+predicate+') IS NOT TRUE')+").fetchone()==(0,)\n"
             for table,(_,predicate) in ADDED_COLUMNS.items())+
    "  prior=checkpoint.verified(Path('/control/demo-schema59.json'))\n"
    "  assert prior['state']=='COMPLETE' and prior['from_version']==55\n"
    # Preserve all earlier anchors and require 77 as a single step from 76.
    "  assert schema_chain.signed_anchors(77)==[60,61,62,63,67,71,72,76,77] and schema_chain.CHAIN_FROM=={59:55,67:63,71:67,76:72}\n"
    "  assert prior['lineage']==checkpoint.identity(db)[1]\n"
    "  for n in schema_chain.signed_anchors("+str(TARGET)+"):\n"
    "   marker=checkpoint.verified(Path('/control/demo-schema%d.json'%n))\n"
    "   assert marker['state']=='COMPLETE' and marker.get('from_version')==schema_chain.CHAIN_FROM.get(n) and marker['lineage']==prior['lineage']\n"
    "  assert not any(Path('/control/demo-schema%d.json'%n).exists() or Path('/control/demo-schema%d.json'%n).is_symlink() for n in range("+str(FROM+1)+","+str(TARGET)+"))\n"
    "  print('SCHEMA"+str(TARGET)+"_QUALIFIED')")

# Check the original catalog before anything stops, and again after draining.
EXPECT=PREFIX+(
    "import migrate\n"
    "with checkpoint.operator()as pair:\n db=pair[0]\n with db.transaction():\n"
    "  db.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED READ ONLY')\n"
    "  assert migrate.applied(db)==list(range(1,"+str(FROM+1)+"))\n"
    "  for query,want in "+repr(sorted({**READBACK_76,DIALOGUE_ORIGIN_CHECK:[DIALOGUE_ORIGIN_76]}.items()))+":\n"
    "   assert [list(r) for r in db.execute(query).fetchall()]==want,query\n"
    "  assert not (Path('/control/demo-schema77.json').exists() or Path('/control/demo-schema77.json').is_symlink())\n"
    "  assert db.execute("+repr(CLEANUP_IDLE)+").fetchone()==(True,), 'unfinished erasure or account cleanup'\n"
    "  role=lambda name:db.execute('SELECT count(*) FROM pg_roles WHERE rolname=%s',(name,)).fetchone()[0]\n"
    "  print(json.dumps(dict(signin_role=role('cj_signin_worker'),admin_role=role('cj_signin_admin'),email_match_role=role('cj_signin_email_match'),"
    "new_tables=[t for t in "+repr(NEW_TABLES)+" if db.execute('SELECT to_regclass(%s)',('public.'+t,)).fetchone()[0] is not None],"
    "preferred_language_col=db.execute(\"SELECT count(*) FROM information_schema.columns WHERE table_schema='public' AND table_name='cj_traveler_profile' AND column_name='preferred_language'\").fetchone()[0],"
    "scope_current=db.execute(\"SELECT count(*) FROM pg_proc f JOIN pg_namespace n ON n.oid=f.pronamespace WHERE n.nspname='public' AND f.proname='cj_account_scope_current'\").fetchone()[0],"
    "default_acl=db.execute('SELECT count(*) FROM pg_default_acl').fetchone()[0])))")
EXPECTED=dict(signin_role=1,admin_role=1,email_match_role=1,new_tables=[],preferred_language_col=0,scope_current=1,default_acl=0)
# Read-only pool-account count (POOL_ROWS), at FROM with the old operator and at TARGET with the new one: one baseline
# per run, never a fixed number (12-16: the fixed 0 from step 16 refused the S24 preflight on HK's 20 pool accounts).
POOL_COUNT=PREFIX+(
    "import migrate\n"
    "with checkpoint.operator()as pair:\n db=pair[0]\n with db.transaction():\n"
    "  db.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED READ ONLY')\n"
    "  print(json.dumps(dict(pool_rows=db.execute("+repr(POOL_ROWS)+").fetchone()[0])))")
def pool_rows(output):
    value=json.loads(output)
    if set(value)!={'pool_rows'} or type(value['pool_rows']) is not int or value['pool_rows']<0:
        raise ValueError('pool-account count required')
    return value['pool_rows']
# The original migration files and their downs are checked against the full reviewed manifest.
MANIFEST_SHA256='1be643ace7f550d06dfad65804e1b7bb3d391772b76e825809ac74e43b389b29'
MIGRATION_SHA256={
    'backend/migrations/0077_i18n_7lang.sql':'d378db42413641ec25c995df162d7e9bd684e6e60576521c6b63ae59bd9dcc1e',
    'backend/migrations/down/0077_i18n_7lang.down.sql':'e920e0add9b0ce381c5c422f42924a0b32efe01a9dcc5832f49124f920651836',
}
CHAIN_PROGRAM=("import json;from deploy.hk import schema_chain;"
               "print(json.dumps([schema_chain.CHAIN_FROM.get("+str(TARGET)+"),schema_chain.chain_versions("+str(TARGET)+")]))")
CHAIN_EXPECTED=[None,[77]]
# QUALIFY is written here but runs in the new operator after the database is at TARGET: every demo_schema and
# schema_chain name it uses must exist in that image (e.g. require_signin_email_match, #2592), checked before the stop.
QUALIFY_NAMES=sorted(set(re.findall(r'\b(demo_schema|schema_chain)\.([A-Za-z_]+)',QUALIFY)))
QUALIFY_NAMES_PROGRAM=("from deploy.hk import demo_schema,schema_chain;m=dict(demo_schema=demo_schema,schema_chain=schema_chain);"
                       "print([n for n in "+repr(QUALIFY_NAMES)+" if not hasattr(m[n[0]],n[1])])")
MIGRATION_PROGRAM=("import hashlib,json,migrate;\n"
                   "if hashlib.sha256(migrate.MANIFEST.read_bytes()).hexdigest()!="+repr(MANIFEST_SHA256)+":raise SystemExit('manifest mismatch')\n"
                   "migrate.load();print(json.dumps({n:hashlib.sha256((migrate.ROOT/n).read_bytes()).hexdigest()"
                   "for n in "+repr(sorted(MIGRATION_SHA256))+"}))")
IDENTITY=re.compile('[0-9a-f]{40}')

def main(arguments=None):
    args=sys.argv[1:]if arguments is None else arguments
    if len(args)not in(1,2)or len(args)==2 and args[1]!='--apply':raise ValueError('explicit preflight or one apply required')
    global SOURCE,OLD,OLD_OPERATOR
    gate_path=Path(args[0]);gate=json.loads(gate_path.read_bytes())
    identities=(gate['source'],gate['previous_source'],gate['previous_operator_source'])
    if not all(type(x)is str and IDENTITY.fullmatch(x)for x in identities)or gate['source']in identities[1:]:
        raise ValueError('three exact release identities required, the new source differing from both')
    SOURCE,OLD,OLD_OPERATOR=identities
    contains=gate.get('source_contains')
    if contains!=SOURCE_CONTAINS:raise ValueError('gate must record the exact S27 source list (step-gate.sh)')
    audit=gate.get('audit')
    if (gate.get('independent_review_approved') is not True or type(audit) is not dict
            or set(audit)!={'reviews','hk_verify','range_check','source_ci'}
            or any(type(v) is not str or not v.strip() or v.strip()=='FILL' for v in audit.values())
            or not re.fullmatch(r's54-release-verify[.]py local release-20261119-'+SOURCE[:8]+r'-evidence[.]json sha256=[0-9a-f]{64}',audit['source_ci'])):
        raise ValueError('independent review, range, HK verification and source CI required')
    ledger=gate['ledger']
    if (type(ledger) is not dict or set(ledger)!={'count','sha256'} or type(ledger['count']) is not int
            or ledger['count']<0 or not re.fullmatch('[0-9a-f]{64}',ledger['sha256'])):
        raise ValueError('exact ledger required')
    for name in ('image_id','operator_image_id','previous_image_id','previous_operator_image_id'):
        if not re.fullmatch('sha256:[0-9a-f]{64}',gate[name]):raise ValueError('exact image id required')
    directory=gate_path.parent
    if re.fullmatch(r'step'+str(TARGET)+r'-release-20261[12][0-9]{2}',directory.name)is None or directory.parent!=ROOT/'probes':
        raise ValueError('fixed private release directory required')
    if digest(Path(__file__))!=gate['script_sha256']:raise ValueError('fixed reviewed release program required')
    def save(name,value):
        fd=os.open(str(directory/name),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'wb')as f:f.write(json.dumps(value,sort_keys=True).encode());f.flush();os.fsync(f.fileno())
        fd=os.open(str(directory),os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(fd)
        finally:os.close(fd)
    def window():
        now=datetime.now(timezone.utc);start=instant(gate['starts_at']);end=instant(gate['ends_at'])
        if not start<=now<end or not 0<(end-start).total_seconds()<=7200:
            raise ValueError('current bounded announced-idle window required')
    base=['docker','compose','--env-file',str(ROOT/'compose.env'),'-f',str(ROOT/'deploy/hk/compose.yaml'),
        '-f',str(ROOT/'deploy/hk/compose.local-pg.yaml')]
    lock=(ROOT/'probes/application-deploy.lock').open('r');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    window()
    static={name:digest(ROOT/name)for name in FILES}
    if static!=gate['configuration_sha256']:raise ValueError('original configuration changed')
    selector=(ROOT/'compose.env').read_bytes()
    if hashlib.sha256(selector).hexdigest()!=gate['selector_sha256']:raise ValueError('original selector changed')
    if any(key in os.environ for key in ('CJ_BETA_IMAGE','CJ_BETA_OPERATOR_IMAGE')):
        raise ValueError('ambient selectors forbidden')
    if selectors(selector)!={'CJ_BETA_IMAGE':'g2c-beta:'+OLD,'CJ_BETA_OPERATOR_IMAGE':'g2c-beta-operator:'+OLD_OPERATOR}:
        raise ValueError('single exact original selectors required')
    for name,key,source in (('g2c-beta:'+SOURCE,'image_id',SOURCE),
            ('g2c-beta-operator:'+SOURCE,'operator_image_id',SOURCE),
            ('g2c-beta:'+OLD,'previous_image_id',OLD),
            ('g2c-beta-operator:'+OLD_OPERATOR,'previous_operator_image_id',OLD_OPERATOR)):
        item=inspect(name)
        if item['Id']!=gate[key]or item['Architecture']!='amd64'or item['Config']['Labels']['org.opencontainers.image.revision']!=source:
            raise ValueError('exact actual loaded image required')
    for role in ('api','worker'):
        item=inspect('g2c-beta-'+role+'-1')
        if(item['Image']!=gate['previous_image_id']or not item['State']['Running']or
                item['Config']['Labels']['org.opencontainers.image.revision']!=OLD or item['Config']['Cmd']!=[role]):
            raise ValueError('original running application required')
    control=(ROOT/'control/budget/adoption.json').read_bytes()
    expected_selector=selector
    def unchanged():
        if({name:digest(ROOT/name)for name in FILES}!=static or
                (ROOT/'control/budget/adoption.json').read_bytes()!=control or
                (ROOT/'compose.env').read_bytes()!=expected_selector):
            raise ValueError('original configuration or financial control changed')
        for name,key in (('g2c-beta:'+SOURCE,'image_id'),('g2c-beta-operator:'+SOURCE,'operator_image_id'),
                ('g2c-beta-operator:'+OLD_OPERATOR,'previous_operator_image_id')):
            if inspect(name)['Id']!=gate[key]:raise ValueError('pinned image tag changed')
    def run(image,program,*,write=False):
        flags=['docker','run','--pull=never','--rm','--network','none','--read-only','--tmpfs','/tmp',
            '--user','10001:10001','--env-file',str(ROOT/'common.env'),'--entrypoint','python']
        for source,target,mutable in (('operator.env','/run/secrets/operator.env',False),
                ('control','/control',write),('local-pg-socket','/run/g2c-pg',False),
                ('backups','/backups',write),('budget','/budget',False),
                ('probes/836-platform-release-proof-plan.json','/plan.json',False),
                ('probes/836-release-export.py','/export.py',False),
                ('836-platform-release-evidence','/evidence',False)):
            mount='type=bind,src='+str(ROOT/source)+',dst='+target+(''if mutable else',readonly')
            flags+=['--mount',mount]
        if write:unchanged();window()
        execution=['-B',program]if program=='/export.py'else['-B','-c',program]
        output=command(flags+[image,*execution])
        if write:window()
        return output
    def proof(image):return json.loads(run(image,'/export.py'))
    old_image=gate['previous_image_id'];new_image=gate['image_id']
    before=proof(old_image)
    if not idle(before)or before['ledger']!=gate['ledger']:raise ValueError('empty original financial anchor required')
    # The daily backup runs a pinned operator image (backup.image). A schema step must move that pin to
    # the new operator in the same cutover: on 2026-11-28 the first 03:00 backup after 60 -> 61 still ran
    # an operator that knew 55, failed, and left the service stopped for 45 minutes.
    backup_pin=ROOT/'backup.image'
    pinned_versions=int(run(gate['operator_image_id'],
        "from deploy.hk import checkpoint;print(len(checkpoint.versions()))").decode().strip())
    if pinned_versions!=TARGET:raise ValueError('new operator image must know exactly schema %d'%TARGET)
    if json.loads(run(gate['operator_image_id'],MIGRATION_PROGRAM))!=MIGRATION_SHA256:
        raise ValueError('new operator image must carry the reviewed 0077 migration')
    if json.loads(run(gate['operator_image_id'],CHAIN_PROGRAM))!=CHAIN_EXPECTED:
        raise ValueError('new operator image must apply %d as a single step (not a chain)'%TARGET)
    if run(gate['operator_image_id'],QUALIFY_NAMES_PROGRAM).decode().strip()!='[]':
        raise ValueError('new operator image must provide every check QUALIFY calls')
    def backup_idle():
        state=subprocess.run(['systemctl','is-active','g2c-beta-backup.service'],stdout=subprocess.PIPE,
            universal_newlines=True).stdout.strip()
        # Only a known idle state passes; anything else, including an unreadable state, refuses.
        if state not in ('inactive','failed'):
            raise ValueError('daily backup must be idle (state %r); retry after it finishes'%state)
    backup_idle()
    window();unchanged()
    expected=json.loads(run(gate['previous_operator_image_id'],EXPECT))
    if expected!=EXPECTED:raise ValueError('schema%d with the original S26 catalog and nothing of 0077 required'%FROM)
    pool=pool_rows(run(gate['previous_operator_image_id'],POOL_COUNT))
    print(json.dumps(dict(stage='STEP%d_PREFLIGHT_PASS'%TARGET,ledger=before['ledger'],source=SOURCE,
        previous_source=OLD,previous_operator_source=OLD_OPERATOR,schema=expected,pool_rows=pool)),flush=True)
    if '--apply'not in args:return
    save('intent.json',dict(source=SOURCE,gate_sha256=digest(gate_path),ledger=before['ledger'],
        original_selector_sha256=hashlib.sha256(selector).hexdigest(),configuration_sha256=static))
    closed=False
    try:
        backup_idle();unchanged();window();closed=True;command(base+['stop','-t','20','api'])
        drained=proof(old_image);save('drained.json',drained)
        if not idle(drained)or drained['ledger']!=before['ledger']:raise ValueError('new original during ingress close')
        unchanged();window();command(base+['stop','-t','20','worker']);window();unchanged()
        original=json.loads(run(gate['previous_operator_image_id'],snapshot_program()))
        save('original-data.json',original)
        pre=PREFIX+"m=checkpoint.export(Path('/backups/step"+str(TARGET)+"-before-'+"+repr(SOURCE[:8])+"),Path('/control'));print(json.dumps({'schema':m['schema'],'dump_sha256':m['dump_sha256'],'lineage':m['lineage']}))"
        backup=json.loads(run(gate['previous_operator_image_id'],pre,write=True));save('before-backup.json',backup)
        if backup['schema']!=list(range(1,FROM+1)):raise ValueError('original schema'+str(FROM)+' safety checkpoint required')
        window();unchanged()
        upgrade=PREFIX+"from deploy.hk import demo_schema;demo_schema.upgrade(Path('/control'),Path('/backups'),target="+str(TARGET)+")"
        if json.loads(run(gate['previous_operator_image_id'],EXPECT))!=EXPECTED:raise ValueError('schema%d expectation changed'%FROM)
        if pool_rows(run(gate['previous_operator_image_id'],POOL_COUNT))!=pool:raise ValueError('pool accounts changed before the upgrade')
        printed=run(gate['operator_image_id'],upgrade,write=True).decode()
        if len(re.findall(r'(?m)^PASS exact additive '+str(TARGET)+r' with original deletion fences and new signed local backup base$',printed))!=1:
            raise ValueError('one exact additive%d upgrade required'%TARGET)
        after=json.loads(run(gate['operator_image_id'],snapshot_program(original['tables'],list(original['sequences']))))
        save('schema%d-data.json'%TARGET,after)
        if after!=original:raise ValueError('original data or sequence changed during additive'+str(TARGET))
        if pool_rows(run(gate['operator_image_id'],POOL_COUNT))!=pool:raise ValueError('pool accounts changed during additive'+str(TARGET))
        if run(gate['operator_image_id'],QUALIFY).decode().splitlines()!=['SCHEMA%d_QUALIFIED'%TARGET]:
            raise ValueError('schema%d qualification required'%TARGET)
        upgraded=proof(new_image);save('schema%d-proof.json'%TARGET,upgraded)
        if not idle(upgraded)or upgraded['ledger']!=before['ledger']:raise ValueError('original ledger or drain changed')
        window();unchanged()
        updated=selector.decode()
        for key,old,new in (('CJ_BETA_IMAGE','g2c-beta:'+OLD,'g2c-beta:'+SOURCE),
                ('CJ_BETA_OPERATOR_IMAGE','g2c-beta-operator:'+OLD_OPERATOR,'g2c-beta-operator:'+SOURCE)):
            pattern=r'(?m)^'+key+'='+re.escape(old)+r'$'
            if len(re.findall(pattern,updated))!=1:raise ValueError('exact selector occurrence required')
            updated=re.sub(pattern,key+'='+new,updated)
        save('selector.before.json',dict(sha256=hashlib.sha256(selector).hexdigest()))
        kept=directory/'compose.before.env'
        fd=os.open(str(kept),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'wb')as f:f.write(selector);f.flush();os.fsync(f.fileno())
        p=ROOT/'compose.env';metadata=p.stat();temporary=directory/'compose.pending.env'
        fd=os.open(str(temporary),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,metadata.st_mode&0o777)
        with os.fdopen(fd,'wb')as f:f.write(updated.encode());f.flush();os.fsync(f.fileno())
        os.chown(str(temporary),metadata.st_uid,metadata.st_gid);unchanged();window();temporary.replace(p)
        expected_selector=updated.encode()
        if backup_pin.exists() or backup_pin.is_symlink():
            # Move the daily-backup pin to the new operator together with the selectors; keep the old one.
            pin_meta=backup_pin.lstat()
            if not stat.S_ISREG(pin_meta.st_mode):raise ValueError('regular backup image pin required')
            previous_pin=backup_pin.read_bytes()
            fd=os.open(str(directory/'backup.image.before'),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,'wb')as f:f.write(previous_pin);f.flush();os.fsync(f.fileno())
            pin=('g2c-beta-operator:'+SOURCE+' '+gate['operator_image_id']+'\n').encode()
            pending=directory/'backup.image.pending'
            fd=os.open(str(pending),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,pin_meta.st_mode&0o777)
            with os.fdopen(fd,'wb')as f:f.write(pin);f.flush();os.fsync(f.fileno())
            os.chown(str(pending),pin_meta.st_uid,pin_meta.st_gid);pending.replace(backup_pin)
            # daily_backup_image.py reads the relative path backup.image: run it from ROOT, and an empty
            # selection (file not found) is a failure, never a match (#2121 review P1).
            selected=subprocess.check_output(['python3','-B',str(ROOT/'deploy/hk/daily_backup_image.py')],
                cwd=str(ROOT),stderr=subprocess.PIPE,timeout=60).strip()
            if not selected or selected!=pin.strip():raise ValueError('daily backup pin readback differs')
            save('backup-image.json',dict(before=previous_pin.decode().strip(),after=pin.decode().strip()))
        directory_fd=os.open(str(ROOT),os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(directory_fd)
        finally:os.close(directory_fd)
        unchanged();window();command(base+['up','-d','--no-deps','api','worker'])
        end=time.monotonic()+180
        while True:
            api=inspect('g2c-beta-api-1');worker=inspect('g2c-beta-worker-1')
            if api['Image']!=new_image or worker['Image']!=new_image:raise ValueError('new actual image differs')
            if (api['State'].get('Health',{}).get('Status')=='healthy' and worker['State']['Running']
                    and worker['State'].get('Health',{}).get('Status')=='healthy'):
                window();break
            if time.monotonic()>end:raise ValueError('new application readiness unknown')
            window();time.sleep(3)
        unchanged();window();post=proof(new_image);save('post.json',post)
        if not idle(post)or post['ledger']!=before['ledger']:raise ValueError('post-cutover original work requires reconciliation')
        window();save('result.json',dict(stage='STEP%d_CUTOVER_PASS'%TARGET,source=SOURCE,ledger=post['ledger'],
            image_id=new_image,operator_image_id=gate['operator_image_id'],schema=TARGET,
            rollback='stop writes; require JT approval and --check-rollback %d (preferred_language NULL and no '
                     'non-zh/en demo_dialogue_locale); unset any 7-locale switches first, then locked down 0077 '
                     'to %d before restoring %s and the old operator and backup pin; otherwise stop and '
                     'forward-fix; no schema%d restart on %d'%(TARGET,FROM,OLD[:8],FROM,TARGET),
            provider_calls=0))
        print('STEP%d_CUTOVER_PASS'%TARGET,flush=True)
    except BaseException:
        if closed:command(base+['stop','-t','20','api','worker'])
        raise

if __name__=='__main__':main()
