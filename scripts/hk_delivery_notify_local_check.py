"""Private Unix PG only: migration 0063 wakes a LISTENer on committed message-delivery inserts (#2239).

Proves with real PG17: the runtime role's INSERT into cj_message_delivery sends exactly one empty
notification per committed statement on channel cj_message_delivery; a rolled-back insert sends none;
no other table's insert does; the trigger function is not executable by PUBLIC; and the worker-side
DeliveryListener ends its idle wait on that notification. No Supabase/OSS/SSH or model is contacted.
"""
from pathlib import Path
import sys
import tempfile
import threading
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
import psycopg
import migrate
import pg_suites
from deploy.hk import delivery_listener


def drain(connection,seconds):
    return [n.payload for n in connection.notifies(timeout=seconds)]


def insert_zero_rows(connection,table):
    # A statement-level trigger fires for every INSERT statement, also one that inserts no row: this proves
    # the trigger without fabricating a delivery that the message constraints would refuse.
    connection.execute(f'INSERT INTO {table} SELECT * FROM {table} WHERE false')


def main():
    with tempfile.TemporaryDirectory(prefix='g2c-hk-notify-') as directory:
        root=Path(directory)
        with pg_suites.cluster('hk-delivery-notify',port=55888,role='cj_hk_fixture_operator',root=root/'pg',socket=root/'s') as config:
            with psycopg.connect(**config,autocommit=True) as connection:
                migrate.up(connection,migrate.load(),migrate.load()[-1]['version'])
            with psycopg.connect(**config,autocommit=True) as listener,psycopg.connect(**config) as writer:
                listener.execute('LISTEN cj_message_delivery')
                assert drain(listener,0.2)==[]
                # The runtime role (RLS bound to a scope) fires it, as the API does.
                with writer.transaction():
                    writer.execute('SET LOCAL ROLE cj_m1_runtime')
                    writer.execute("SELECT set_config('cj.message_scope','local:https://local.g2c.invalid:m4-synthetic-beta-a',true)")
                    insert_zero_rows(writer,'cj_message_delivery');insert_zero_rows(writer,'cj_message_delivery')
                    assert drain(listener,0.3)==[]          # nothing before commit
                assert drain(listener,1.0)==['']            # one empty notification for the committed transaction
                with writer.transaction():
                    insert_zero_rows(writer,'cj_message_delivery')
                    raise_rollback=psycopg.Rollback()
                    raise raise_rollback
                assert drain(listener,0.5)==[]              # rolled back: nothing
                with writer.transaction():
                    insert_zero_rows(writer,'cj_message_receipt')
                assert drain(listener,0.5)==[]              # other tables: nothing
                public=writer.execute("SELECT has_function_privilege('public','public.cj_message_delivery_notify()','EXECUTE')").fetchone()[0]
                assert public is False
            # The worker side ends its idle wait on the notification.
            ln=delivery_listener.DeliveryListener(config)
            assert ln.ensure()=='fresh' and ln.ensure()=='listening'
            def later():
                time.sleep(1.0)
                with psycopg.connect(**config) as other,other.transaction():insert_zero_rows(other,'cj_message_delivery')
            threading.Thread(target=later).start()
            started=time.monotonic();beats=[]
            outcome=delivery_listener.idle_wait(ln,1,beat=lambda:beats.append(1),stop=lambda:False)
            took=time.monotonic()-started
            assert outcome=='notified' and 0.8<took<3.0,(outcome,took)
            ln.close()
            print(f'PASS 0063 empty notification on commit only, PUBLIC cannot execute, listener woke after {took:.2f}s')


if __name__=='__main__':
    main()
