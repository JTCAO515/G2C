"""#2806: deploy/hk/chat_review_withdraw_tool.py on a fresh restricted PG.

scripts/pg_suites.py chat_review_withdraw. The cluster owner plays the HK operator (both are the initdb superuser).
Checks: the dry run writes nothing; --apply appends exactly one 'withdrawn' row with the next seq and the last text
version, read back before and after the commit; a second run is already_withdrawn; an unknown digest is no_record;
other accounts are untouched; the export SQL stops returning the account; a role FORCE RLS hides rows from is refused;
and the table missing is refused, never created. Output carries no scope, subject or version. Synthetic data only.
"""
import hashlib
import json
import os
from pathlib import Path
import sys

import psycopg

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts'), str(ROOT / 'backend')]
from cj_api import lio_chat_review_consent as consent  # noqa: E402
from cj_api.local_app import ISSUER, scope_for  # noqa: E402
from deploy.hk import chat_review_withdraw_tool as tool  # noqa: E402

V = 'chat-review-2026-12'
A, B = scope_for(ISSUER, 'm4-synthetic-demo-aaaaaaaaaaaa'), scope_for(ISSUER, 'm4-synthetic-l-0002')


def digest(scope):
    return hashlib.sha256(scope.encode('utf-8')).hexdigest()


def rows(conn):
    return conn.execute('SELECT scope,seq,state,consent_text_version,request_id FROM cj_lio_chat_review_consent '
                        'ORDER BY scope,seq').fetchall()


def main(config):
    connect = lambda: psycopg.connect(**config, autocommit=True)
    with connect() as conn:
        with conn.transaction():
            for scope in (A, B):
                conn.execute('INSERT INTO cj_message_scope(scope) VALUES(%s) ON CONFLICT DO NOTHING', (scope,))
            for scope, seq, state, version, request in [(A, 1, 'granted', 'chat-review-2026-11', 'r1'),
                                                        (A, 2, 'granted', V, 'r2'), (B, 1, 'granted', V, 'r3')]:
                conn.execute('INSERT INTO cj_lio_chat_review_consent(scope,seq,state,consent_text_version,request_id) '
                             'VALUES(%s,%s,%s,%s,%s)', (scope, seq, state, version, request))
        before = rows(conn)
        with conn.cursor() as cur:
            assert set(consent.consented_scopes(cur, V)) == {A, B}

    dry = tool.run(connect, digest(A), False)
    assert dry == dict(result='CHAT_REVIEW_WITHDRAW', version=tool.VERSION, scope_digest=digest(A)[:12], applied=False,
                       account_known=True, outcome='would_withdraw', rows_before=2, rows_after=2, last_state_after='granted',
                       readback_ok=True), dry
    with connect() as conn:
        assert rows(conn) == before
    print('PASS dry run says would_withdraw and writes nothing')

    done = tool.run(connect, digest(A), True)
    assert done == dict(dry, applied=True, outcome='withdrawn', rows_after=3, last_state_after='withdrawn'), done
    text = json.dumps(done)
    assert A not in text and 'm4-synthetic' not in text and V not in text and digest(A) not in text
    with connect() as conn:
        after = rows(conn)
        assert after[:2] == before[:2] and after[3:] == before[2:], after
        scope, seq, state, version, request = after[2]
        assert (scope, seq, state, version) == (A, 3, 'withdrawn', V) and request.startswith('ops-withdraw:'), after[2]
        with conn.cursor() as cur:
            assert set(consent.consented_scopes(cur, V)) == {B}
    print('PASS --apply appends one withdrawn row (next seq, last text version), read back; export drops the account; '
          'others untouched; output carries no identifier')

    again = tool.run(connect, digest(A), True)
    assert again['outcome'] == 'already_withdrawn' and again['applied'] is False and again['rows_after'] == 3, again
    unknown = tool.run(connect, digest(scope_for(ISSUER, 'm4-synthetic-demo-bbbbbbbbbbbb')), True)
    assert unknown['outcome'] == 'no_record' and unknown['applied'] is False, unknown
    assert unknown['account_known'] is False, 'a mistyped code or deleted account is told apart'
    C = scope_for(ISSUER, 'm4-synthetic-demo-cccccccccccc')
    with connect() as conn:
        conn.execute('INSERT INTO cj_message_scope(scope) VALUES(%s)', (C,))
    never = tool.run(connect, digest(C), True)
    assert never['outcome'] == 'no_record' and never['account_known'] is True and never['applied'] is False, never
    with connect() as conn:
        assert len(rows(conn)) == 4
    print('PASS a second run is already_withdrawn; no_record says whether the account exists (account_known); '
          'nothing more written')

    with psycopg.connect(**dict(config, user='cj_m1_runtime'), autocommit=True) as runtime:
        try:
            tool.run(lambda: psycopg.connect(**dict(config, user='cj_m1_runtime'), autocommit=True), digest(B), True)
        except tool.Refused as refused:
            assert refused.args[0] == 'operator_does_not_see_every_scope', refused.args
        else:
            raise AssertionError('ran as a role that RLS hides rows from')
        runtime.close()
    print('PASS a role without superuser/BYPASSRLS is refused')

    with connect() as conn:
        conn.execute('CREATE ROLE cj2806_bypass LOGIN BYPASSRLS')
        conn.execute('GRANT SELECT ON cj_lio_chat_review_consent, cj_message_scope TO cj2806_bypass')
        try:
            tool.run(lambda: psycopg.connect(**dict(config, user='cj2806_bypass'), autocommit=True), digest(B), False)
        except tool.Refused as refused:
            assert refused.args[0] == 'operator_cannot_insert', refused.args
        else:
            raise AssertionError('a dry run did not notice the missing INSERT grant')
        conn.execute('REVOKE ALL ON cj_lio_chat_review_consent, cj_message_scope FROM cj2806_bypass')
        conn.execute('DROP ROLE cj2806_bypass')
    print('PASS a role without INSERT on the table is refused already in the dry run')

    with connect() as conn:
        conn.execute('CREATE SCHEMA hide_2806')
        conn.execute('ALTER TABLE cj_lio_chat_review_consent SET SCHEMA hide_2806')
        try:
            try:
                tool.run(connect, digest(B), True)
            except tool.Refused as refused:
                assert refused.args[0] == 'chat_review_table_missing', refused.args
            else:
                raise AssertionError('ran without the table')
            assert conn.execute("SELECT to_regclass('public.cj_lio_chat_review_consent')").fetchone() == (None,)
        finally:
            conn.execute('ALTER TABLE hide_2806.cj_lio_chat_review_consent SET SCHEMA public')
            conn.execute('DROP SCHEMA hide_2806')
        assert len(rows(conn)) == 4
    print('PASS without table 0070 it refuses chat_review_table_missing and creates nothing')


def email_accounts(config):
    """#2816: an email-sign-in account found by its identity digest; an Apple/Google identity is never looked up, but a
    Google account that signed in with a verified email also holds an 'email' identity (formal_signin.py) and is found,
    flagged has_provider_identity."""
    import hmac
    connect = lambda: psycopg.connect(**config, autocommit=True)
    key = bytes(range(32))
    mac = lambda *parts: hmac.new(key, b'\x00'.join(p.encode('utf-8') for p in parts), hashlib.sha256).hexdigest()
    E, G = scope_for(ISSUER, 'm4-synthetic-demo-eeeeeeeeeeee'), scope_for(ISSUER, 'm4-synthetic-demo-gggggggggggg')
    with connect() as conn:
        with conn.transaction():
            for scope in (E, G):
                conn.execute('INSERT INTO cj_message_scope(scope) VALUES(%s) ON CONFLICT DO NOTHING', (scope,))
                conn.execute('INSERT INTO cj_signin_pool(scope) VALUES(%s)', (scope,))
                conn.execute("UPDATE cj_signin_pool SET state='bound' WHERE scope=%s", (scope,))
            conn.execute("INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES('email',%s,%s)",
                         (mac('email', 'e@example.com'), E))
            # A Google account as formal_signin makes it when the sign-in carried a verified email: two identities.
            conn.execute("INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES('google',%s,%s)",
                         (mac('google', 'sub-0001'), G))
            conn.execute("INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES('email',%s,%s)",
                         (mac('email', 'g@example.com'), G))
            for scope in (E, G):
                conn.execute('INSERT INTO cj_lio_chat_review_consent(scope,seq,state,consent_text_version,request_id) '
                             "VALUES(%s,1,'granted',%s,'r-'||md5(%s))", (scope, V, scope))
        before = rows(conn)

    found = mac('email', 'e@example.com')
    dry = tool.run(connect, found, False, True)
    assert dry['outcome'] == 'would_withdraw' and dry['account_known'] is True and dry['applied'] is False, dry
    assert dry['has_provider_identity'] is False, dry
    assert dry['scope_digest'] == digest(E)[:12] and found not in json.dumps(dry) and found[:12] not in json.dumps(dry)
    done = tool.run(connect, found, True, True)
    assert done['outcome'] == 'withdrawn' and done['readback_ok'] is True and done['rows_after'] == 2, done
    with connect() as conn:
        after = rows(conn)
        assert len(after) == len(before) + 1
        assert [r[:4] for r in after if r[0] == E][-1] == (E, 2, 'withdrawn', V)
        with conn.cursor() as cur:
            exported = set(consent.consented_scopes(cur, V))
        assert E not in exported and G in exported
    print('PASS --email-identity: an email account is found by its identity digest, withdrawn, read back; output '
          'carries the scope digest prefix only')

    sub = tool.run(connect, mac('google', 'sub-0001'), True, True)
    assert sub['outcome'] == 'no_record' and sub['account_known'] is False and sub['scope_digest'] is None, sub
    unknown = tool.run(connect, mac('email', 'nobody@example.com'), True, True)
    assert unknown['outcome'] == 'no_record' and unknown['account_known'] is False and unknown['applied'] is False
    with connect() as conn:
        assert len(rows(conn)) == len(before) + 1
    print('PASS --email-identity never looks up a Google identity digest; an unknown address is account_known=false; '
          'nothing more written')

    flagged = tool.run(connect, mac('email', 'g@example.com'), False, True)
    assert flagged['outcome'] == 'would_withdraw' and flagged['has_provider_identity'] is True, flagged
    assert flagged['scope_digest'] == digest(G)[:12]
    done = tool.run(connect, mac('email', 'g@example.com'), True, True)
    assert done['outcome'] == 'withdrawn' and done['has_provider_identity'] is True and done['readback_ok'], done
    print('PASS a Google account that signed in with a verified email (two identities) is found by the address, '
          'flagged has_provider_identity, and withdrawn')

    F = scope_for(ISSUER, 'm4-synthetic-demo-ffffffffffff')
    with connect() as conn:
        with conn.transaction():
            conn.execute('INSERT INTO cj_message_scope(scope) VALUES(%s)', (F,))
            conn.execute('INSERT INTO cj_signin_pool(scope) VALUES(%s)', (F,))
            conn.execute("UPDATE cj_signin_pool SET state='bound' WHERE scope=%s", (F,))
            conn.execute("INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES('email',%s,%s)",
                         (mac('email', 'f@example.com'), F))
    never = tool.run(connect, mac('email', 'f@example.com'), True, True)
    assert never['outcome'] == 'no_record' and never['account_known'] is True and never['scope_digest'] == digest(F)[:12]
    print('PASS an email account that never chose: no_record, account_known=true, its scope digest prefix')


if __name__ == '__main__':
    conninfo = json.loads(Path(os.environ['CJ_E2E_CONNINFO']).read_bytes())
    main(conninfo)
    email_accounts(conninfo)
