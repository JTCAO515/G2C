"""Migration 0080_workbench_readonly_rls PostgreSQL verification (#3650 F1-3).

Runs on a fresh private Unix-socket cluster with restricted roles cj_ops_metrics_ro and
cj_ops_feedback_ro. Verifies:
  1. 0080 down -> up round-trip cleanliness and demo_schema.rollback_tables(80) == ().
  2. Role attributes (LOGIN locally, NOSUPERUSER, NOCREATEDB, NOCREATEROLE, NOINHERIT,
     NOREPLICATION, NOBYPASSRLS), zero pg_auth_members entries, zero table-level grants,
     and exact minimal column-level SELECT privilege sets (zero write grants).
  3. Negative privilege tests for cj_ops_metrics_ro:
     - cannot read cj_lio_turn_trace.input / output / meta or any ungranted column
     - cannot read cj_message_receipt.raw_input / lio_wire_input / message_id
     - cannot read cj_signin_pool.created_at / retired_at
     - cannot read cj_lio_chat_review_consent.request_id / consent_text_version
     - cannot read unrelated sensitive tables
     - cannot INSERT / UPDATE / DELETE / TRUNCATE or CREATE TABLE
     - RLS filters cj_lio_turn_trace to kind='model' while keeping expired/blanked rows
  4. Negative privilege tests for cj_ops_feedback_ro:
     - cannot read cj_lio_turn_trace.meta or ungranted columns
     - cannot read cj_feedback_action.input_sha256
     - cannot read cj_lio_chat_review_consent.request_id / changed_at
     - cannot read unrelated sensitive tables
     - cannot INSERT / UPDATE / DELETE / TRUNCATE or CREATE TABLE
     - RLS on cj_lio_turn_trace enforces 0070 consent (missing / withdrawn -> 0 rows;
       granted -> unexpired, unerased rows across all kinds; expired & erased hidden)
     - cj_lio_chat_review_consent remains visible including later 'withdrawn' rows
  5. End-to-end execution of OpsMetricsReader and OpsFeedbackReader connected directly
     as cj_ops_metrics_ro and cj_ops_feedback_ro respectively.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys
import tempfile

import psycopg

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'backend' / 'trace'))
sys.path.insert(0, str(ROOT / 'backend' / 'strict_json'))
import migrate  # noqa: E402
import pg_suites  # noqa: E402
from deploy.hk import demo_schema, ops_feedback_socket, ops_metrics_socket  # noqa: E402

PREFIX = 'local:https://local.g2c.invalid:m4-synthetic-demo-'
GRANTED_ID = '000000000001'
WITHDRAWN_ID = '000000000002'
NONE_ID = '000000000003'
RETIRED_ID = '000000000004'
UNBOUND_ID = '000000000005'

GRANTED_SCOPE = PREFIX + GRANTED_ID
WITHDRAWN_SCOPE = PREFIX + WITHDRAWN_ID
NONE_SCOPE = PREFIX + NONE_ID
RETIRED_SCOPE = PREFIX + RETIRED_ID
UNBOUND_SCOPE = PREFIX + UNBOUND_ID

METRICS_COLUMNS = {
    ('cj_signin_pool', c, 'SELECT') for c in ('scope', 'state', 'bound_at')
} | {
    ('cj_message_receipt', c, 'SELECT') for c in ('scope', 'demo_question_day', 'demo_chip_free')
} | {
    ('cj_lio_turn_trace', c, 'SELECT')
    for c in ('scope', 'kind', 'name', 'created_at', 'input_tokens', 'output_tokens', 'cached_tokens')
} | {
    ('cj_lio_chat_review_consent', c, 'SELECT') for c in ('scope', 'seq', 'state')
}

FEEDBACK_COLUMNS = {
    ('cj_feedback_action', c, 'SELECT')
    for c in ('scope', 'operation', 'action_id', 'original_input', 'source_reference', 'submitted_at')
} | {
    ('cj_lio_chat_review_consent', c, 'SELECT')
    for c in ('scope', 'seq', 'state', 'consent_text_version', 'changed_at')
} | {
    ('cj_lio_turn_trace', c, 'SELECT')
    for c in (
        'id', 'scope', 'run_id', 'kind', 'name', 'status', 'started_at',
        'duration_ms', 'input_tokens', 'output_tokens', 'input', 'output',
        'created_at', 'expires_at', 'erased_at',
    )
}


def sha(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def refused(connect, statement: str, *args) -> bool:
    with connect() as conn:
        try:
            conn.execute(statement, args)
        except psycopg.Error:
            conn.rollback()
            return True
        conn.rollback()
    return False


def _seed_receipt_and_trace(conn, scope: str, run_id: str, msg_id: str, conv_id: str,
                            *, model_name: str, user_text: str, reply_text: str,
                            input_tokens: int, output_tokens: int, cached_tokens: int,
                            include_tool: bool = False):
    now = datetime.now(timezone.utc)
    conn.execute(
        'INSERT INTO public.cj_message_chat(scope,conversation_id,generation,epoch) VALUES (%s,%s,%s,0)',
        (scope, conv_id, 'gen-1'),
    )
    conn.execute(
        'INSERT INTO public.cj_message_receipt(scope,message_id,conversation_id,generation,sequence,run_id,input_sha256,raw_input) '
        'VALUES (%s,%s,%s,%s,1,%s,%s,%s)',
        (scope, msg_id, conv_id, 'gen-1', run_id, sha(user_text), user_text.encode('utf-8')),
    )
    inp = json.dumps({'messages': [{'role': 'user', 'content': user_text}]})
    out = json.dumps({'text': reply_text})
    meta = json.dumps({'internal_secret': 'never-visible'})
    conn.execute(
        'INSERT INTO public.cj_lio_turn_trace('
        'scope,run_id,conversation_id,message_id,chain,kind,name,status,started_at,duration_ms,'
        'input_tokens,output_tokens,cached_tokens,input,output,meta,redaction) '
        'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s)',
        (scope, run_id, conv_id, msg_id, 'new', 'model', model_name, 'ok', now, 120,
         input_tokens, output_tokens, cached_tokens, inp, out, meta, 'lio-trace-redact.1'),
    )
    if include_tool:
        conn.execute(
            'INSERT INTO public.cj_lio_turn_trace('
            'scope,run_id,conversation_id,message_id,chain,kind,name,status,started_at,duration_ms,'
            'input_tokens,output_tokens,cached_tokens,input,output,meta,redaction) '
            'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s)',
            (scope, run_id, conv_id, msg_id, 'new', 'tool', 'place_lookup', 'ok', now + timedelta(milliseconds=10),
             45, None, None, None, '{"q":"bund"}', '{"ok":true}', '{"tool_meta":1}', 'lio-trace-redact.1'),
        )


def _seed_feedback(conn, scope: str, action_id: str, run_id: str, problem: str, expectation: str,
                   submitted_at: datetime):
    conn.execute(
        'INSERT INTO public.cj_feedback_scope(scope_digest) VALUES (%s) ON CONFLICT DO NOTHING',
        (sha(scope),),
    )
    payload = json.dumps({'problem': problem, 'expectation': expectation}).encode('utf-8')
    src = json.dumps({'run_id': run_id, 'run_status_at_read': 'completed'})
    conn.execute(
        'INSERT INTO public.cj_feedback_action(scope,operation,action_id,original_input,input_sha256,source_reference,submitted_at) '
        'VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s)',
        (scope, 'submit', action_id, payload, sha(payload.decode('utf-8')), src, submitted_at),
    )


def run_against_config(config):
    owner = lambda: psycopg.connect(**config)  # noqa: E731
    metrics_db = lambda: psycopg.connect(**dict(config, user='cj_ops_metrics_ro'))  # noqa: E731
    feedback_db = lambda: psycopg.connect(**dict(config, user='cj_ops_feedback_ro'))  # noqa: E731

    migrations = migrate.load()
    latest = migrations[-1]['version']
    assert latest >= 85
    assert demo_schema.rollback_tables(80) == ()
    assert demo_schema.rollback_tables(85) == ()

    # 1. Empty down -> up round-trip (verify roles, policies and grants disappear cleanly and return identically).
    with owner() as conn:
        conn.autocommit = True
        migrate.down(conn, migrations, 79)
        assert conn.execute(
            "SELECT count(*) FROM pg_roles WHERE rolname IN ('cj_ops_metrics_ro','cj_ops_feedback_ro')"
        ).fetchone() == (0,)
        assert conn.execute(
            "SELECT count(*) FROM pg_policies WHERE policyname IN ('ops_metrics_ro_read','ops_feedback_ro_read')"
        ).fetchone() == (0,)
        migrate.up(conn, migrations, latest)
        assert conn.execute(
            "SELECT count(*) FROM pg_roles WHERE rolname IN ('cj_ops_metrics_ro','cj_ops_feedback_ro')"
        ).fetchone() == (2,)
    print('PASS 0080 empty down -> up round-trip')

    # 2. Verify role attributes, zero memberships, zero table-level grants, exact column grants, no new SECURITY DEFINER.
    with owner() as conn:
        for role, expected_cols in (
            ('cj_ops_metrics_ro', METRICS_COLUMNS),
            ('cj_ops_feedback_ro', FEEDBACK_COLUMNS),
        ):
            attrs = conn.execute(
                'SELECT rolcanlogin,rolsuper,rolcreatedb,rolcreaterole,rolinherit,rolreplication,rolbypassrls '
                'FROM pg_roles WHERE rolname=%s',
                (role,),
            ).fetchone()
            assert attrs == (True, False, False, False, False, False, False), (role, attrs)
            assert conn.execute(
                'SELECT count(*) FROM pg_auth_members WHERE roleid=%s::regrole OR member=%s::regrole',
                (role, role),
            ).fetchone() == (0,), role
            assert conn.execute(
                'SELECT count(*) FROM information_schema.role_table_grants WHERE grantee=%s',
                (role,),
            ).fetchone() == (0,), role
            actual_cols = set(conn.execute(
                'SELECT table_name,column_name,privilege_type '
                'FROM information_schema.column_privileges WHERE grantee=%s',
                (role,),
            ).fetchall())
            assert actual_cols == expected_cols, (role, actual_cols ^ expected_cols)
            assert conn.execute(
                "SELECT count(*) FROM information_schema.column_privileges "
                "WHERE grantee=%s AND privilege_type<>'SELECT'",
                (role,),
            ).fetchone() == (0,), role
        # Confirm 0080 introduces no SECURITY DEFINER function (0066 email match and 0081 dynamic account provisioners only).
        assert conn.execute(
            "SELECT p.oid::regprocedure::text FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
            "WHERE n.nspname='public' AND p.prosecdef ORDER BY 1"
        ).fetchall() == [
            ('cj_account_provision_dynamic(text,timestamp with time zone)',),
            ('cj_account_provision_ledger(text,text,bigint,bigint,integer,integer,integer,integer,integer,boolean)',),
            ('cj_signin_admin_find_email(text)',),
        ]
        # Confirm PUBLIC has no SELECT grant on any of the five tables.
        assert conn.execute(
            "SELECT count(*) FROM information_schema.role_table_grants "
            "WHERE grantee='PUBLIC' AND table_name IN "
            "('cj_signin_pool','cj_message_receipt','cj_lio_turn_trace','cj_lio_chat_review_consent','cj_feedback_action')"
        ).fetchone() == (0,)
    print('PASS 0080 role attributes, zero table grants, exact column SELECT sets, zero write grants')

    # Seed realistic synthetic fixtures across consent states (granted, withdrawn after grant, never consented, retired, unbound).
    now = datetime.now(timezone.utc)
    with owner() as conn:
        for scope in (GRANTED_SCOPE, WITHDRAWN_SCOPE, NONE_SCOPE, RETIRED_SCOPE, UNBOUND_SCOPE):
            conn.execute(
                "INSERT INTO public.cj_message_scope(scope,demo_invite_expires_at,demo_session_floor) "
                "VALUES (%s,'2027-01-31T00:00:00+08:00',1765000000)",
                (scope,),
            )
            conn.execute('INSERT INTO public.cj_signin_pool(scope) VALUES (%s)', (scope,))
        for scope in (GRANTED_SCOPE, WITHDRAWN_SCOPE, NONE_SCOPE, RETIRED_SCOPE):
            conn.execute("UPDATE public.cj_signin_pool SET state='bound' WHERE scope=%s", (scope,))
        conn.execute("UPDATE public.cj_signin_pool SET state='retired' WHERE scope=%s", (RETIRED_SCOPE,))

        # 0070 consent histories:
        # Backdate GRANTED_SCOPE consent changed_at by 1 day so post-consent traces/feedback sit after changed_at,
        # while a pre-consent trace & pre-consent feedback (2 days ago) sit BEFORE changed_at and MUST be hidden.
        conn.execute(
            'INSERT INTO public.cj_lio_chat_review_consent(scope,seq,state,consent_text_version,request_id) '
            'VALUES (%s,1,%s,%s,%s)',
            (GRANTED_SCOPE, 'granted', 'review-v1', 'req-grant-1'),
        )
        conn.execute(
            "UPDATE public.cj_lio_chat_review_consent SET changed_at=%s WHERE scope=%s AND seq=1",
            (now - timedelta(days=1), GRANTED_SCOPE),
        )
        conn.execute(
            'INSERT INTO public.cj_lio_chat_review_consent(scope,seq,state,consent_text_version,request_id) '
            'VALUES (%s,1,%s,%s,%s),(%s,2,%s,%s,%s)',
            (WITHDRAWN_SCOPE, 'granted', 'review-v1', 'req-w-1',
             WITHDRAWN_SCOPE, 'withdrawn', 'review-v1', 'req-w-2'),
        )

        # Receipts + traces:
        _seed_receipt_and_trace(
            conn, GRANTED_SCOPE, 'run-g-live', 'msg-g-1', 'conv-g-1',
            model_name='qwen-plus', user_text='Where is a halal noodle shop near JingAn temple?',
            reply_text='Try Lanzhou Beef Noodles at West Nanjing Road.',
            input_tokens=1000, output_tokens=200, cached_tokens=300, include_tool=True,
        )
        # Add an erased trace row for GRANTED_SCOPE (blanked content, keeps token counts):
        conn.execute(
            'INSERT INTO public.cj_lio_turn_trace('
            'scope,run_id,conversation_id,message_id,chain,kind,name,status,started_at,duration_ms,'
            'input_tokens,output_tokens,cached_tokens,input,output,meta,redaction) '
            'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s)',
            (GRANTED_SCOPE, 'run-g-live', 'conv-g-1', 'msg-g-1', 'new', 'model', 'qwen-plus', 'ok',
             now + timedelta(seconds=1), 80, 500, 100, 50,
             '{"temp":1}', '{"text":"gone"}', '{"m":1}', 'lio-trace-redact.1'),
        )
        conn.execute(
            "UPDATE public.cj_lio_turn_trace SET input='{}'::jsonb, output=NULL, meta='{}'::jsonb "
            "WHERE scope=%s AND input_tokens=500",
            (GRANTED_SCOPE,),
        )
        # Add an expired (>30d) trace row for GRANTED_SCOPE:
        conn.execute(
            'INSERT INTO public.cj_lio_turn_trace('
            'scope,run_id,conversation_id,message_id,chain,kind,name,status,started_at,duration_ms,'
            'input_tokens,output_tokens,cached_tokens,input,output,meta,redaction) '
            'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s)',
            (GRANTED_SCOPE, 'run-g-live', 'conv-g-1', 'msg-g-1', 'new', 'model', 'qwen-flash', 'ok',
             now - timedelta(days=31), 60, 200, 40, 0,
             '{"old":1}', '{"text":"expired"}', '{"m":2}', 'lio-trace-redact.1'),
        )
        # Add a PRE-CONSENT unexpired trace row for GRANTED_SCOPE (created 2 days ago, before consent 1 day ago):
        conn.execute(
            'INSERT INTO public.cj_lio_turn_trace('
            'scope,run_id,conversation_id,message_id,chain,kind,name,status,started_at,duration_ms,'
            'input_tokens,output_tokens,cached_tokens,input,output,meta,redaction) '
            'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s)',
            (GRANTED_SCOPE, 'run-g-live', 'conv-g-1', 'msg-g-1', 'new', 'model', 'pre-consent-model', 'ok',
             now - timedelta(days=2), 55, 10, 5, 0,
             '{"messages":[{"role":"user","content":"PRE_CONSENT_SECRET"}]}', '{"text":"PRE_CONSENT_REPLY"}',
             '{"m":3}', 'lio-trace-redact.1'),
        )
        conn.execute('ALTER TABLE public.cj_lio_turn_trace DISABLE TRIGGER cj_lio_turn_trace_stamp')
        conn.execute(
            "UPDATE public.cj_lio_turn_trace SET created_at=created_at-interval '31 days',"
            "expires_at=expires_at-interval '31 days' WHERE scope=%s AND name='qwen-flash'",
            (GRANTED_SCOPE,),
        )
        conn.execute(
            "UPDATE public.cj_lio_turn_trace SET created_at=%s, expires_at=%s "
            "WHERE scope=%s AND name='pre-consent-model'",
            (now - timedelta(days=2), now + timedelta(days=28), GRANTED_SCOPE),
        )
        conn.execute('ALTER TABLE public.cj_lio_turn_trace ENABLE TRIGGER cj_lio_turn_trace_stamp')

        _seed_receipt_and_trace(
            conn, WITHDRAWN_SCOPE, 'run-w-live', 'msg-w-1', 'conv-w-1',
            model_name='qwen-plus', user_text='Secret withdrawn message text',
            reply_text='Secret withdrawn reply text',
            input_tokens=400, output_tokens=80, cached_tokens=100, include_tool=True,
        )
        _seed_receipt_and_trace(
            conn, NONE_SCOPE, 'run-n-live', 'msg-n-1', 'conv-n-1',
            model_name='qwen-plus', user_text='Never consented secret text',
            reply_text='Never consented reply text',
            input_tokens=300, output_tokens=60, cached_tokens=50,
        )

        # Feedback actions:
        _seed_feedback(conn, GRANTED_SCOPE, 'fb_granted_fresh', 'run-g-live',
                       'Opening hours for the museum looked outdated', 'Confirm Monday closure', now - timedelta(hours=2))
        _seed_feedback(conn, GRANTED_SCOPE, 'fb_granted_preconsent', 'run-g-live',
                       'Pre-consent feedback content must stay hidden', 'Do not return', now - timedelta(days=2))
        _seed_feedback(conn, GRANTED_SCOPE, 'fb_granted_old', 'run-g-live',
                       'Expired feedback content must stay hidden', 'Do not return', now - timedelta(days=35))
        _seed_feedback(conn, WITHDRAWN_SCOPE, 'fb_withdrawn', 'run-w-live',
                       'Withdrawn feedback content must stay hidden', 'Do not return', now - timedelta(hours=1))
        _seed_feedback(conn, NONE_SCOPE, 'fb_unconsented', 'run-n-live',
                       'Unconsented feedback content must stay hidden', 'Do not return', now - timedelta(minutes=30))

    # 3. Negative privilege & RLS tests for cj_ops_metrics_ro.
    metrics_denied = (
        'SELECT input FROM public.cj_lio_turn_trace',
        'SELECT output FROM public.cj_lio_turn_trace',
        'SELECT meta FROM public.cj_lio_turn_trace',
        'SELECT * FROM public.cj_lio_turn_trace',
        'SELECT id FROM public.cj_lio_turn_trace',
        'SELECT run_id FROM public.cj_lio_turn_trace',
        'SELECT reasoning_tokens FROM public.cj_lio_turn_trace',
        'SELECT raw_input FROM public.cj_message_receipt',
        'SELECT lio_wire_input FROM public.cj_message_receipt',
        'SELECT message_id FROM public.cj_message_receipt',
        'SELECT * FROM public.cj_message_receipt',
        'SELECT created_at FROM public.cj_signin_pool',
        'SELECT retired_at FROM public.cj_signin_pool',
        'SELECT * FROM public.cj_signin_pool',
        'SELECT request_id FROM public.cj_lio_chat_review_consent',
        'SELECT consent_text_version FROM public.cj_lio_chat_review_consent',
        'SELECT * FROM public.cj_lio_chat_review_consent',
        'SELECT 1 FROM public.cj_feedback_action',
        'SELECT 1 FROM public.cj_signin_identity',
        'SELECT 1 FROM public.cj_signin_password',
        'SELECT 1 FROM public.cj_signin_staff_audit',
        'SELECT 1 FROM public.cj_message_chat',
        'SELECT 1 FROM public.cj_message_scope',
        'SELECT 1 FROM public.cj_traveler_profile',
        'SELECT 1 FROM public.cj_memory_item',
        'SELECT 1 FROM public.cj_commerce_orders',
        f"INSERT INTO public.cj_signin_pool(scope) VALUES ('{PREFIX}999999999999')",
        "UPDATE public.cj_signin_pool SET state='retired'",
        'DELETE FROM public.cj_signin_pool',
        'TRUNCATE public.cj_signin_pool',
        'DELETE FROM public.cj_message_receipt',
        'TRUNCATE public.cj_message_receipt',
        'DELETE FROM public.cj_lio_turn_trace',
        'TRUNCATE public.cj_lio_turn_trace',
        'DELETE FROM public.cj_lio_chat_review_consent',
        'TRUNCATE public.cj_lio_chat_review_consent',
        'CREATE TABLE public.should_fail_metrics(id int)',
    )
    for stmt in metrics_denied:
        assert refused(metrics_db, stmt), f'cj_ops_metrics_ro unexpectedly allowed: {stmt}'

    # Verify RLS filters cj_lio_turn_trace to kind='model' only, keeping erased & expired numeric rows.
    with metrics_db() as conn:
        kinds = {r[0] for r in conn.execute('SELECT DISTINCT kind FROM public.cj_lio_turn_trace').fetchall()}
        assert kinds == {'model'}, kinds
        assert conn.execute("SELECT count(*) FROM public.cj_lio_turn_trace WHERE kind<>'model'").fetchone() == (0,)
        assert conn.execute('SELECT count(*) FROM public.cj_lio_turn_trace').fetchone() == (6,)
    print('PASS cj_ops_metrics_ro negative privilege tests and kind=model RLS')

    # 4. Negative privilege & RLS tests for cj_ops_feedback_ro.
    feedback_denied = (
        'SELECT meta FROM public.cj_lio_turn_trace',
        'SELECT * FROM public.cj_lio_turn_trace',
        'SELECT conversation_id FROM public.cj_lio_turn_trace',
        'SELECT message_id FROM public.cj_lio_turn_trace',
        'SELECT cached_tokens FROM public.cj_lio_turn_trace',
        'SELECT reasoning_tokens FROM public.cj_lio_turn_trace',
        'SELECT input_sha256 FROM public.cj_feedback_action',
        'SELECT * FROM public.cj_feedback_action',
        'SELECT request_id FROM public.cj_lio_chat_review_consent',
        'SELECT * FROM public.cj_lio_chat_review_consent',
        'SELECT 1 FROM public.cj_signin_pool',
        'SELECT 1 FROM public.cj_signin_identity',
        'SELECT 1 FROM public.cj_signin_password',
        'SELECT 1 FROM public.cj_message_receipt',
        'SELECT 1 FROM public.cj_message_chat',
        'SELECT 1 FROM public.cj_message_scope',
        'SELECT 1 FROM public.cj_traveler_profile',
        'SELECT 1 FROM public.cj_commerce_orders',
        'DELETE FROM public.cj_feedback_action',
        'TRUNCATE public.cj_feedback_action',
        'DELETE FROM public.cj_lio_turn_trace',
        'TRUNCATE public.cj_lio_turn_trace',
        'DELETE FROM public.cj_lio_chat_review_consent',
        'TRUNCATE public.cj_lio_chat_review_consent',
        "UPDATE public.cj_feedback_action SET operation='submit'",
        'CREATE TABLE public.should_fail_feedback(id int)',
    )
    for stmt in feedback_denied:
        assert refused(feedback_db, stmt), f'cj_ops_feedback_ro unexpectedly allowed: {stmt}'

    with feedback_db() as conn:
        # Withdrawal history MUST remain visible so withdrawn overrides prior grant.
        w_states = conn.execute(
            'SELECT seq,state FROM public.cj_lio_chat_review_consent WHERE scope=%s ORDER BY seq',
            (WITHDRAWN_SCOPE,),
        ).fetchall()
        assert w_states == [(1, 'granted'), (2, 'withdrawn')], w_states
        # RLS on cj_lio_turn_trace MUST hide missing consent, withdrawn consent, expired rows, and erased rows.
        visible = conn.execute(
            'SELECT scope,kind,name FROM public.cj_lio_turn_trace ORDER BY scope,kind,name'
        ).fetchall()
        assert visible == [
            (GRANTED_SCOPE, 'model', 'qwen-plus'),
            (GRANTED_SCOPE, 'tool', 'place_lookup'),
        ], visible
        assert conn.execute(
            'SELECT count(*) FROM public.cj_lio_turn_trace WHERE scope IN (%s,%s)',
            (WITHDRAWN_SCOPE, NONE_SCOPE),
        ).fetchone() == (0,)
    print('PASS cj_ops_feedback_ro negative privilege tests and 0070 RLS trace gate')

    # 5. End-to-end execution of OpsMetricsReader & OpsFeedbackReader as restricted roles.
    m_reader = ops_metrics_socket.OpsMetricsReader(
        metrics_db,
        pricing={
            'qwen-plus': {'input_per_1m_usd': 1.0, 'output_per_1m_usd': 2.0, 'cached_per_1m_usd': 0.5},
            'pre-consent-model': {'input_per_1m_usd': 1.0, 'output_per_1m_usd': 2.0, 'cached_per_1m_usd': 0.5},
        },
        clock=lambda: now,
    )
    overview = m_reader.overview('jtcao01')
    assert overview['funnel']['pool_total'] == 5
    assert overview['funnel']['pool_bound'] == 3
    assert overview['funnel']['pool_unbound'] == 1
    assert overview['funnel']['pool_retired'] == 1
    assert overview['active_users']['dau_24h'] == 3
    assert overview['llm_usage']['total_tokens_24h'] == (1000 + 200) + (500 + 100) + (400 + 80) + (300 + 60)
    assert overview['llm_usage']['total_estimated_cost_usd_24h'] is not None

    g_summary = m_reader.user_summary('jtcao01', GRANTED_ID)
    assert g_summary['dialogue_turns_total'] == 1
    assert g_summary['trace_consent_enabled'] is True
    assert g_summary['tokens_24h'] == 1800
    w_summary = m_reader.user_summary('jtcao01', WITHDRAWN_ID)
    assert w_summary['trace_consent_enabled'] is False  # latest seq=2 withdrawn overrides seq=1 granted!
    assert m_reader.user_summary('jtcao01', RETIRED_ID) is None
    print('PASS OpsMetricsReader end-to-end as cj_ops_metrics_ro')

    f_reader = ops_feedback_socket.OpsFeedbackReader(
        feedback_db, required_consent_version='review-v1', clock=lambda: now,
    )
    all_res = f_reader.list_items('jtcao01', consent='all', category='all', limit=50)
    assert all_res['source_ready'] is True
    assert len(all_res['items']) == 5
    consented_res = f_reader.list_items('jtcao01', consent='consented', category='all', limit=50)
    assert len(consented_res['items']) == 1  # ONLY fb_granted_fresh (pre-consent & expired-before-consent excluded!)
    unconsented_res = f_reader.list_items('jtcao01', consent='unconsented', category='all', limit=50)
    assert len(unconsented_res['items']) == 4
    assert all(item['redacted_problem'] is None and item['can_export'] is False for item in unconsented_res['items'])

    fid_granted = ops_feedback_socket.feedback_id_for(GRANTED_SCOPE, 'fb_granted_fresh')
    fid_preconsent = ops_feedback_socket.feedback_id_for(GRANTED_SCOPE, 'fb_granted_preconsent')
    fid_old = ops_feedback_socket.feedback_id_for(GRANTED_SCOPE, 'fb_granted_old')
    fid_withdrawn = ops_feedback_socket.feedback_id_for(WITHDRAWN_SCOPE, 'fb_withdrawn')
    fid_none = ops_feedback_socket.feedback_id_for(NONE_SCOPE, 'fb_unconsented')

    detail_g = f_reader.detail('jtcao01', fid_granted)
    assert detail_g['consented'] is True and detail_g['redacted_problem']
    assert [c['kind'] for c in detail_g['trace_summary']] == ['model', 'tool']
    assert all(c['name'] != 'pre-consent-model' for c in detail_g['trace_summary'])
    detail_pre = f_reader.detail('jtcao01', fid_preconsent)
    assert detail_pre['consented'] is False and detail_pre['redacted_problem'] is None and detail_pre['trace_summary'] is None
    detail_old = f_reader.detail('jtcao01', fid_old)
    assert detail_old['review_expired'] is True and detail_old['redacted_problem'] is None and detail_old['trace_summary'] is None
    detail_w = f_reader.detail('jtcao01', fid_withdrawn)
    assert detail_w['consented'] is False and detail_w['redacted_problem'] is None and detail_w['trace_summary'] is None
    detail_n = f_reader.detail('jtcao01', fid_none)
    assert detail_n['consented'] is False and detail_n['redacted_problem'] is None and detail_n['trace_summary'] is None

    # Wrong consent_text_version reader fails closed even for GRANTED_SCOPE!
    wrong_ver_reader = ops_feedback_socket.OpsFeedbackReader(
        feedback_db, required_consent_version='review-v2', clock=lambda: now,
    )
    assert wrong_ver_reader.list_items('jtcao01', consent='consented')['items'] == []
    assert wrong_ver_reader.detail('jtcao01', fid_granted)['consented'] is False
    assert wrong_ver_reader.detail('jtcao01', fid_granted)['redacted_problem'] is None
    assert wrong_ver_reader.export_fictionalized('jtcao01', fid_granted, {}) == {'outcome': 'consent_required'}

    assert f_reader.export_case('jtcao01', fid_preconsent, 'outdated_fact') == {'outcome': 'consent_required'}

    assert f_reader.export_case('jtcao01', fid_withdrawn, 'outdated_fact') == {'outcome': 'consent_required'}
    assert f_reader.export_case('jtcao01', fid_none, 'outdated_fact') == {'outcome': 'consent_required'}
    assert f_reader.export_case('jtcao01', fid_granted, 'outdated_fact') == {
        'outcome': 'rejected', 'reason': 'legacy_raw_export_disabled',
    }
    fictionalized = {
        'schema_version': ops_feedback_socket.FICTIONALIZED_SCHEMA_VERSION,
        'case_id': 'fc_synthetic_case_01',
        'cluster_id': 'cluster-opening-hours',
        'failure_mechanism': 'outdated_fact',
        'minimal_premise': 'A traveler checks weekday hours for an aquarium in another city.',
        'turn_inputs': ['Is the harbor aquarium open tomorrow morning?'],
        'expected_assertions': ['State that the aquarium schedule needs verification before advising a visit.'],
        'fictionalized_attestation': {
            'attested': True,
            'replaced_entities': {'people': True, 'dates': True, 'venues': True, 'family_composition': True},
        },
        'source_review_expires_at': (now + timedelta(days=7)).strftime('%Y-%m-%dT%H:%M:%SZ'),
    }
    assert f_reader.export_fictionalized('jtcao01', fid_withdrawn, fictionalized) == {'outcome': 'consent_required'}
    assert f_reader.export_fictionalized('jtcao01', fid_granted, fictionalized)['outcome'] == 'ok'

    cleanup_res = f_reader.cleanup_expired('jtcao01')
    assert cleanup_res['cleanup_mode'] == 'report_only'
    assert cleanup_res['expired_count'] == 1
    assert fid_old in cleanup_res['expired_refs']
    print('PASS OpsFeedbackReader end-to-end as cj_ops_feedback_ro')


def main():
    with tempfile.TemporaryDirectory(prefix='cj3650-') as tmp:
        with pg_suites.cluster('workbench_ro_rls_3650', port=55938, role='cj3650', socket=tmp) as config:
            with psycopg.connect(**config, autocommit=True) as conn:
                migrate.up(conn, migrate.load(), migrate.load()[-1]['version'])
            run_against_config(config)


if __name__ == '__main__':
    main()
