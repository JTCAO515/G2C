"""Ops-only withdrawal of one account's consent to having its chats read (#2806; policy 1.3 section 8, #2790).

Someone who cannot withdraw in the App may email hello@go2china.space; once the account is checked, this tool appends
one 'withdrawn' row to cj_lio_chat_review_consent, so the export (contract LIO-CHAT-REVIEW-CONSENT-V1) stops returning
that account from the next sample on. Nothing is deleted or changed: the table is append-only.

Two ways to name the account (#2806, #2816):
  default           the scope digest: sha256 of the message scope (invitation accounts; the wrapper works it out on
                    the Mac from the code)
  --email-identity  the account's email identity digest as cj_signin_identity stores it (0063: HMAC under the
                    worker-only identity key of 'email' and the normalised address). The host program of
                    deploy/release-tools/chat-review-withdraw.py --email computes it on the Hong Kong host from
                    worker.env, the address having arrived on stdin; the address never reaches this tool. Only
                    provider 'email' identities are looked up. An Apple/Google account whose sign-in carried a
                    verified email also holds an 'email' identity (formal_signin.py, first sign-in) and so is found
                    too; the answer then says has_provider_identity: true. Withdrawing it is the safe direction;
                    such accounts stay out of reading anyway (总控 reminders 423).

Runs inside g2c-beta-postgres-1 with the operator connection of /local-pg/local-db.env, like
memory_erasure_readback_tool.py; standalone (psycopg and the standard library only), because
deploy/release-tools/chat-review-withdraw.py sends its source on stdin to `python -B -`. Its only input is argv:
one digest (64 lowercase hex, of either kind above, so no code, address, subject or scope reaches a command line),
optionally --apply and --email-identity. Every statement
is fixed here.

Without --apply (the default) it is a dry run: one READ ONLY transaction reads the account's last consent row and
says what would be written. With --apply, one READ WRITE transaction as the superuser operator (the table is FORCE RLS)
takes the account's scope row lock (the same lock the order trigger takes), reads the last row, appends
(seq = last + 1, 'withdrawn', the last row's text version, request_id 'ops-withdraw:<random>') unless the last row is
already 'withdrawn' or there is no row, and reads it back in the same transaction; after the commit a new connection
reads the last row again. The row has exactly the columns the App's own withdrawal writes (scope, seq, state,
consent_text_version, request_id; changed_at is set by the order trigger); only the request_id prefix says it came
from here.

Prints one JSON line: result CHAT_REVIEW_WITHDRAW, outcome (would_withdraw | withdrawn | already_withdrawn |
no_record), applied, rows_before, rows_after, last_state_after, readback_ok, account_known (the digest names an existing
message scope: no_record with false means a mistyped code or a deleted account, so ask again before replying) and the
first 12 hex digits of the scope digest (of the input digest when no account was found; null for
--email-identity then, so an identity digest is never printed). With --email-identity also has_provider_identity:
the account also signs in with Apple or Google.
Never printed: scope, subject, invitation code, text version, request id or times. Refusals print one line
`REFUSED <condition>` and exit 2: chat_review_table_missing (0070 not migrated; the table is never created here),
digest_invalid, ambiguous_digest, signin_identity_table_missing (--email-identity without 0063), operator_does_not_see_every_scope, operator_cannot_insert (checked in the dry run
too, so a missing grant shows before any --apply), dry_run_not_read_only.
"""
import hashlib
import json
from pathlib import Path
import re
import secrets
import sys

import psycopg

DIGEST = re.compile(r'[0-9a-f]{64}')
VERSION = 'G2C-chat-review-withdraw.1'
TABLE = "SELECT to_regclass('public.cj_lio_chat_review_consent') IS NOT NULL"
SEES_EVERY_SCOPE = 'SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user'
CAN_INSERT = "SELECT has_table_privilege(current_user,'public.cj_lio_chat_review_consent','INSERT')"
READ_ONLY = 'SHOW transaction_read_only'
IDENTITY_TABLE = "SELECT to_regclass('public.cj_signin_identity') IS NOT NULL"
EMAIL_SCOPE = "SELECT scope FROM cj_signin_identity WHERE provider='email' AND identity_digest=%s"
PROVIDER = "SELECT EXISTS(SELECT 1 FROM cj_signin_identity WHERE scope=%s AND provider IN ('apple','google'))"
KNOWN = ("SELECT EXISTS(SELECT 1 FROM cj_message_scope "
         "WHERE encode(sha256(convert_to(scope,'UTF8')),'hex')=%s)")
SCOPES = ("SELECT DISTINCT scope FROM cj_lio_chat_review_consent "
          "WHERE encode(sha256(convert_to(scope,'UTF8')),'hex')=%s")
LOCK = 'SELECT 1 FROM cj_message_scope WHERE scope=%s FOR UPDATE'
LAST = ('SELECT seq,state,consent_text_version,(SELECT count(*) FROM cj_lio_chat_review_consent c WHERE c.scope=%s) '
        'FROM cj_lio_chat_review_consent WHERE scope=%s ORDER BY seq DESC LIMIT 1')
APPEND = ("INSERT INTO cj_lio_chat_review_consent(scope,seq,state,consent_text_version,request_id) "
          "VALUES(%s,%s,'withdrawn',%s,%s)")


class Refused(Exception):
    pass


def operator():
    for line in Path('/local-pg/local-db.env').read_text().splitlines():
        name, _, value = line.partition('=')
        if name == 'CJ_SUPABASE_OPERATOR_URI':
            return psycopg.connect(value, autocommit=True)
    raise RuntimeError('local database operator unavailable')


def parse(argv):
    """(digest, apply, email_identity) from argv; anything else is refused."""
    args = list(argv)
    flags = args[1:]
    if (not args or DIGEST.fullmatch(args[0]) is None or len(set(flags)) != len(flags)
            or not set(flags) <= {'--apply', '--email-identity'}):
        raise Refused('digest_invalid')
    return args[0], '--apply' in flags, '--email-identity' in flags


def _checks(db):
    if db.execute(TABLE).fetchone() != (True,):
        raise Refused('chat_review_table_missing')
    if db.execute(SEES_EVERY_SCOPE).fetchone() != (True,):
        raise Refused('operator_does_not_see_every_scope')
    if db.execute(CAN_INSERT).fetchone() != (True,):
        raise Refused('operator_cannot_insert')


def _scope(db, digest):
    scopes = [row[0] for row in db.execute(SCOPES, (digest,)).fetchall()]
    if len(scopes) > 1:
        raise Refused('ambiguous_digest')
    return scopes[0] if scopes else None


def _last(db, scope):
    row = db.execute(LAST, (scope, scope)).fetchone()
    return (None, None, None, 0) if row is None else row


def _email_scope(db, digest):
    """(the account's scope or None, has an Apple/Google identity) for an email identity digest."""
    if db.execute(IDENTITY_TABLE).fetchone() != (True,):
        raise Refused('signin_identity_table_missing')
    row = db.execute(EMAIL_SCOPE, (digest,)).fetchone()
    if row is None:
        return None, False
    return row[0], db.execute(PROVIDER, (row[0],)).fetchone()[0] is True


def run(connect, digest, apply, email_identity=False):
    """The JSON answer; connect() gives a new autocommit operator connection."""
    answer = dict(result='CHAT_REVIEW_WITHDRAW', version=VERSION, applied=False,
                  scope_digest=None if email_identity else digest[:12])
    with connect() as db:
        with db.transaction():
            db.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED' + ('' if apply else ' READ ONLY'))
            db.execute("SET LOCAL statement_timeout='20s'")
            db.execute("SET LOCAL lock_timeout='5s'")
            if not apply and db.execute(READ_ONLY).fetchone() != ('on',):
                raise Refused('dry_run_not_read_only')
            _checks(db)
            if email_identity:
                account, provider = _email_scope(db, digest)
                answer.update(account_known=account is not None, has_provider_identity=provider)
                if account is not None:   # found: its scope digest prefix even when it has no consent row
                    answer.update(scope_digest=hashlib.sha256(account.encode('utf-8')).hexdigest()[:12])
                scope = account if account is not None and db.execute(LAST, (account, account)).fetchone() else None
            else:
                answer.update(account_known=db.execute(KNOWN, (digest,)).fetchone()[0] is True)
                scope = _scope(db, digest)
            if scope is None:
                return dict(answer, outcome='no_record', rows_before=0, rows_after=0, last_state_after=None,
                            readback_ok=True)
            answer.update(scope_digest=hashlib.sha256(scope.encode('utf-8')).hexdigest()[:12])
            if apply:
                db.execute(LOCK, (scope,))
            seq, state, version, count = _last(db, scope)
            if seq is None:   # the account went away between finding it and taking the lock
                return dict(answer, outcome='no_record', rows_before=0, rows_after=0, last_state_after=None,
                            readback_ok=True)
            answer.update(rows_before=count)
            if state == 'withdrawn':
                return dict(answer, outcome='already_withdrawn', rows_after=count, last_state_after=state,
                            readback_ok=True)
            if not apply:
                return dict(answer, outcome='would_withdraw', rows_after=count, last_state_after=state,
                            readback_ok=True)
            db.execute(APPEND, (scope, seq + 1, version, 'ops-withdraw:' + secrets.token_hex(16)))
            inside = _last(db, scope)
            if inside[:2] != (seq + 1, 'withdrawn') or inside[3] != count + 1:
                raise RuntimeError('readback_mismatch_before_commit')
    with connect() as db:
        with db.transaction():
            db.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED READ ONLY')
            after = _last(db, scope)
    return dict(answer, outcome='withdrawn', applied=True, rows_after=after[3], last_state_after=after[1],
                readback_ok=after[:2] == (seq + 1, 'withdrawn') and after[3] == count + 1)


def main(argv):
    try:
        digest, apply, email_identity = parse(argv)
        answer = run(operator, digest, apply, email_identity)
    except Refused as refused:
        print('REFUSED %s' % refused.args[0])
        return 2
    except Exception as error:   # the class only: a message could carry a value
        print('FAILED %s' % type(error).__name__)
        return 1
    print(json.dumps(answer, sort_keys=True))
    return 0 if answer['readback_ok'] else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
