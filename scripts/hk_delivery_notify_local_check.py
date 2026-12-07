"""Private Unix PG only: CJ_MESSAGE_DELIVERY_NOTIFY wakes a LISTENer on committed message deliveries (#2239).

No migration and no trigger: Repository.enqueue sends `pg_notify('cj_message_delivery','')` in the accepting
transaction. Proves with real PG on the full migrated schema, through the real message Service:
- switch off: an accepted message sends nothing;
- switch on: nothing before COMMIT, exactly one empty notification on cj_message_delivery after it, received by
  another LISTEN connection within 1 s;
- a transaction that fails after the notification and rolls back sends nothing (and stores nothing);
- the runtime role cj_m1_runtime may send it;
- the worker-side DeliveryListener ends its idle wait on that notification.
No Supabase/OSS/SSH or model is contacted.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
import psycopg
import migrate
import pg_suites
from cj_message.domain import Service
from cj_message.postgres import Repository
from deploy.hk import delivery_listener

SWITCH='CJ_MESSAGE_DELIVERY_NOTIFY'


def wire(mid,sequence):
    return json.dumps(dict(version='MESSAGE-send.1',conversation_id='chat',message_id=mid,text='你好',trip_id=None,
                           creation_intent='none',expected_generation='g1',expected_sequence=sequence),ensure_ascii=False).encode()


class Connection:
    """A real PG connection; optionally checks something just before COMMIT or fails right after the notification."""

    def __init__(self,config,*,before_commit=None,fail_after_notify=False):
        self.c=psycopg.connect(**config);self.before_commit=before_commit;self.fail_after_notify=fail_after_notify

    @property
    def autocommit(self):return self.c.autocommit

    def cursor(self):
        actual=self.c.cursor();parent=self

        class Cursor:
            def execute(self,sql,args=()):
                actual.execute(sql,args)
                if parent.fail_after_notify and sql.startswith('SELECT pg_notify'):
                    raise RuntimeError('injected after the notification, before COMMIT')

            def __getattr__(self,name):return getattr(actual,name)
        return Cursor()

    def commit(self):
        if self.before_commit is not None:self.before_commit()
        self.c.commit()

    def rollback(self):self.c.rollback()

    def close(self):self.c.close()


def received(connection,seconds):
    return [(n.channel,n.payload) for n in connection.notifies(timeout=seconds)]


def main():
    os.environ.pop(SWITCH,None)
    with tempfile.TemporaryDirectory(prefix='g2c-notify-') as directory:
        root=Path(directory)
        with pg_suites.cluster('hk-delivery-notify',port=55889,role='cj_hk_fixture_operator',root=root/'pg',socket=root/'s') as config:
            with psycopg.connect(**config,autocommit=True) as connection:
                migrate.up(connection,migrate.load(),migrate.load()[-1]['version'])
                scope='notify-'+uuid.uuid4().hex
                connection.execute('INSERT INTO cj_message_scope(scope) VALUES (%s)',(scope,))
                connection.execute('INSERT INTO cj_message_chat(scope,conversation_id,generation,epoch) VALUES (%s,%s,%s,0)',(scope,'chat','g1'))
            def service(**kwargs):
                return Service(Repository(lambda:Connection(config,**kwargs),scope),lambda:uuid.uuid4().hex)
            def deliveries():
                with psycopg.connect(**config) as c:
                    return c.execute('SELECT count(*) FROM cj_message_delivery WHERE scope=%s',(scope,)).fetchone()[0]
            with psycopg.connect(**config,autocommit=True) as listener:
                listener.execute('LISTEN '+delivery_listener.CHANNEL)
                assert received(listener,0.2)==[]
                # Off (absent): the accepted message is stored and nothing is sent.
                service().receive(wire('m1',0))
                assert deliveries()==1 and received(listener,0.5)==[],'switch off must not notify'
                os.environ[SWITCH]='1'
                # On: nothing before COMMIT, one empty notification after it, within 1 s.
                early=[]
                service(before_commit=lambda:early.extend(received(listener,0.3))).receive(wire('m2',1))
                started=time.monotonic()
                got=[(n.channel,n.payload) for n in listener.notifies(timeout=1.0,stop_after=1)]
                took=time.monotonic()-started
                assert early==[],early
                assert got==[('cj_message_delivery','')] and took<1.0,(got,took)
                assert received(listener,0.3)==[] and deliveries()==2
                # Rolled back after the notification statement: nothing is sent and nothing is stored.
                try:
                    service(fail_after_notify=True).receive(wire('m3',2))
                    raise AssertionError('injected failure expected')
                except RuntimeError:pass
                assert received(listener,0.5)==[] and deliveries()==2,'rollback must not notify'
                # The runtime login the API uses may send it (pg_notify is PUBLIC; no grant was added).
                with psycopg.connect(**config) as writer:
                    with writer.transaction():
                        writer.execute('SET LOCAL ROLE cj_m1_runtime')
                        writer.execute("SELECT pg_notify('cj_message_delivery', '')")
                assert received(listener,1.0)==[('cj_message_delivery','')]
            # The worker side ends its idle wait on the notification of a message accepted 1 s later.
            ln=delivery_listener.DeliveryListener(config)
            assert ln.ensure()=='fresh' and ln.ensure()=='listening' and not ln.trusted()
            def wake(message_id,sequence,delay):
                def later():
                    time.sleep(delay);service().receive(wire(message_id,sequence))
                thread=threading.Thread(target=later);thread.start()
                started=time.monotonic()
                outcome=delivery_listener.idle_wait(ln,pause,beat=lambda:None,stop=lambda:False)
                waited=time.monotonic()-started;thread.join()
                return outcome,waited
            # Untrusted (nothing heard yet): the wait is capped at the paced sleep, a notification still ends it early.
            pause=5
            outcome,waited=wake('m4',2,1.0)
            assert outcome=='notified' and 0.8<waited<2.0,(outcome,waited)
            # Now trusted: with pause=1 it waits past the paced sleep (toward the 30 s fallback) and wakes on the next one.
            assert ln.trusted()
            pause=1
            outcome,waited=wake('m5',3,2.0)
            assert outcome=='notified' and 1.8<waited<3.0,(outcome,waited)
            ln.close()
            os.environ.pop(SWITCH,None)
            print(f'PASS delivery notify: off silent, on after commit only in {took:.3f}s, rollback silent, '
                  f'runtime role allowed, idle worker woke after {waited:.2f}s')


if __name__=='__main__':
    main()
