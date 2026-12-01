"""Private PostgreSQL only: the Demo extension period is added to existing Demo accounts and nobody else.

HK Demo accounts were bootstrapped before the extension with two ledgers: the original period and the first
Demo period (ended at the fixed hk_demo_first_period_end). Ledgers are keyed by period, so extending hk_demo
must not touch them; the extension period needs its own ledger, for existing Demo accounts only.
"""
from datetime import timezone
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
import psycopg
from cj_api.composition import CompositionUnavailable
from cj_api.local_app import ISSUER,LocalDatabase,scope_for
from cj_api.local_run_context import load_run_context
from cj_run.step_usage import ledger_scope_for
from cj_usage.codec import decode_v2,encode_v2
from cj_usage.core import NATIVE4_PROFILE
from cj_usage.authorization_budget import DEADLINE,DEMO_DEADLINE,DEMO_FIRST_END
from deploy.hk import demo_period_extension
from deploy.hk.configuration import demo_chain,demo_later_periods,demo_periods
import local_run_context
import migrate
import pg_suites

DEMO='m4-synthetic-demo-0123456789ab'
DEMO_V1='m4-synthetic-demo-aaaaaaaaaaaa'  # first period never native4-qualified
DEMO_NEVER_BOOTSTRAPPED='m4-synthetic-demo-ba9876543210'
ORDINARY='m4-synthetic-ordinary-subject'


def ledger_count(db,context,subject):
    return db.execute('SELECT count(*) FROM cj_usage_ledger_candidate WHERE scope_id=%s',
                      (ledger_scope_for(scope_for(ISSUER,subject),context.current.meter),)).fetchone()[0]


def ledger_format(db,context,subject):
    return db.execute('SELECT format_version FROM cj_usage_ledger_candidate WHERE scope_id=%s',
                      (ledger_scope_for(scope_for(ISSUER,subject),context.current.meter),)).fetchone()[0]


def main():
    end=int(DEADLINE.timestamp())
    raw=json.dumps(dict(version='CJ-LOCAL-RUN@2',current=dict(meter=dict(unit='provider_call',budget=800,
        period_start=end-30*86400,period_end=end,max_steps=8,max_tools=2,max_output=60000,max_seconds=600),
        output_limits=dict(model=4000,tool=2000,memory=1000)),history=[]))
    with tempfile.TemporaryDirectory(prefix='g2c-demo-ext-',dir='/tmp') as temp:
        root=Path(temp)
        path=root/'meter.json';path.write_text(raw)
        original=load_run_context(path,require_active=False)
        _,first,extension=demo_chain(original)
        # The three periods chain without a gap and the first Demo period keeps its fixed end.
        assert (first.current.meter.period_start,first.current.meter.period_end)==(end,int(DEMO_FIRST_END.timestamp()))
        assert (extension.current.meter.period_start,extension.current.meter.period_end)==(
            int(DEMO_FIRST_END.timestamp()),int(DEMO_DEADLINE.timestamp()))
        assert extension.history==(first.current,original.current)
        for now,active,following,later in ((end-1,original,first,(extension,)),(end,first,extension,()),
                (int(DEMO_FIRST_END.timestamp())-1,first,extension,()),(int(DEMO_FIRST_END.timestamp()),extension,None,()),
                (int(DEMO_DEADLINE.timestamp())-1,extension,None,())):
            assert demo_periods(original,now)==(active,following) and demo_later_periods(original,now)==later
        for now in (end-30*86400-1,int(DEMO_DEADLINE.timestamp())):
            try:demo_periods(original,now)
            except ValueError:pass
            else:raise AssertionError('a period outside the Demo window was accepted')
        env=dict(CJ_ENV='local',CJ_DEPLOY_TARGET='hk-beta',CJ_M4_SYNTHETIC_ONLY='1',CJ_BETA_DB_TARGET='hk-local',
                 CJ_TRIAL_VALID_UNTIL=DEMO_DEADLINE.astimezone(timezone.utc).isoformat(),
                 CJ_BETA_RUN_CONTEXT_JSON=raw,CJ_BETA_SUBJECTS_JSON=json.dumps([DEMO,DEMO_V1,DEMO_NEVER_BOOTSTRAPPED,ORDINARY]),
                 CJ_BETA_DEMO_SUBJECTS_JSON=json.dumps([DEMO,DEMO_V1,DEMO_NEVER_BOOTSTRAPPED]))
        with pg_suites.cluster('demo-extension',port=55671,role='cj_demo_extension',root=root/'pg',socket=root/'s') as conninfo:
            with psycopg.connect(**conninfo,autocommit=True) as db:
                migrations=migrate.load();migrate.up(db,migrations,migrations[-1]['version'])
            # The state the release finds: both periods that existed before the extension, nothing for the third.
            with psycopg.connect(**conninfo) as db:
                for subject in (DEMO,DEMO_V1,ORDINARY):local_run_context.provision_budget_connection(db,original,subject)
                for subject in (DEMO,DEMO_V1):local_run_context.provision_budget_connection(db,first,subject)
                # DEMO's first period is already native4-qualified (format-2 ledger + profile row, written here
                # independently of the code under test), DEMO_V1's is not.
                row=db.execute('SELECT ledger FROM cj_usage_ledger_candidate WHERE scope_id=%s',
                               (ledger_scope_for(scope_for(ISSUER,DEMO),first.current.meter),)).fetchone()
                db.execute('UPDATE cj_usage_ledger_candidate SET format_version=2,revision=revision+1,ledger=%s::jsonb WHERE scope_id=%s',
                           (encode_v2(decode_v2(dict(row[0],run_profiles={},attempt_providers={}))),
                            ledger_scope_for(scope_for(ISSUER,DEMO),first.current.meter)))
                db.execute('INSERT INTO cj_native4_usage_profile VALUES(%s,%s,%s)',(scope_for(ISSUER,DEMO),
                           ledger_scope_for(scope_for(ISSUER,DEMO),first.current.meter),NATIVE4_PROFILE))
                assert ledger_format(db,first,DEMO)==2 and ledger_format(db,first,DEMO_V1)==1
            with patch.dict(os.environ,env):
                with psycopg.connect(**conninfo) as db:
                    try:demo_period_extension.verify_applied(db)
                    except ValueError as error:assert 'extension period ledger unavailable' in str(error)
                    else:raise AssertionError('a Demo account without the extension ledger passed verification')
                # Before the upgrade a request in the extension period fails: the ledger key includes the period end.
                conn_path=root/'conn.json';conn_path.write_text(json.dumps(conninfo))
                database=LocalDatabase(conn_path,run_context=extension)
                try:database.require_budget_account(scope_for(ISSUER,DEMO))
                except CompositionUnavailable:pass
                else:raise AssertionError('the extension period had a budget account before the upgrade')
                with psycopg.connect(**conninfo) as db:
                    assert (demo_period_extension.provision(db))==(2,0)
                    db.commit()
                with psycopg.connect(**conninfo) as db:
                    # Only the Demo account that already existed got a ledger; neither the ordinary account nor the
                    # roster entry that was never bootstrapped did, and the earlier periods are untouched.
                    assert ledger_count(db,extension,DEMO)==1 and ledger_count(db,extension,DEMO_V1)==1
                    # Qualification follows the first Demo period: without it Lio4 messages are refused in the new period.
                    assert ledger_format(db,extension,DEMO)==2 and demo_period_extension._qualified(db,DEMO,extension)
                    assert ledger_format(db,extension,DEMO_V1)==1 and not demo_period_extension._qualified(db,DEMO_V1,extension)
                    assert ledger_count(db,extension,ORDINARY)==0 and ledger_count(db,extension,DEMO_NEVER_BOOTSTRAPPED)==0
                    assert ledger_count(db,first,ORDINARY)==0 and ledger_count(db,first,DEMO_NEVER_BOOTSTRAPPED)==0
                    assert ledger_count(db,original,DEMO)==1 and ledger_count(db,first,DEMO)==1
                    assert demo_period_extension.provision(db)==(0,2)  # idempotent
                    demo_period_extension.verify_applied(db)
            database.require_budget_account(scope_for(ISSUER,DEMO))
            for subject in (ORDINARY,DEMO_NEVER_BOOTSTRAPPED):
                try:database.require_budget_account(scope_for(ISSUER,subject))
                except CompositionUnavailable:pass
                else:raise AssertionError('an account outside the existing Demo roster has an extension budget account')
            # The per-request budget check now accepts the extension period for that Demo account only.
            # A qualification that diverges from the first period is caught.
            with psycopg.connect(**conninfo) as db,patch.dict(os.environ,env):
                db.execute('DELETE FROM cj_native4_usage_profile WHERE scope=%s AND ledger_scope=%s',
                           (scope_for(ISSUER,DEMO),ledger_scope_for(scope_for(ISSUER,DEMO),extension.current.meter)))
                try:demo_period_extension.verify_applied(db)
                except ValueError as error:assert 'qualification differs' in str(error)
                else:raise AssertionError('an unqualified extension ledger passed verification')
                db.rollback()
            # An existing ledger whose limits differ is never reset.
            changed=json.loads(raw);changed['current']['meter']['budget']=801
            other=root/'other.json';other.write_text(json.dumps(changed))
            with psycopg.connect(**conninfo) as db,patch.dict(os.environ,dict(env,CJ_BETA_RUN_CONTEXT_JSON=json.dumps(changed))):
                try:demo_period_extension.provision(db)
                except ValueError as error:assert 'differs' in str(error)
                else:raise AssertionError('a ledger with other limits was reset')
    print('PASS Demo extension period: ledgers only for existing Demo accounts, earlier periods untouched, idempotent, limits never reset')


if __name__=='__main__':
    main()
