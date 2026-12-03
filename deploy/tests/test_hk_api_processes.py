"""CJ_API_PROCESSES: several API processes behind one listening socket; default 1 is the unchanged single process."""
import os
import signal
import threading
import time

import pytest

from deploy.hk import entrypoint


@pytest.mark.parametrize('value,expected',[(None,1),('1',1),('2',2),('4',4)])
def test_process_count(monkeypatch,value,expected):
    monkeypatch.delenv('CJ_API_PROCESSES',raising=False)
    if value is not None:monkeypatch.setenv('CJ_API_PROCESSES',value)
    assert entrypoint.api_processes()==expected


@pytest.mark.parametrize('value',['0','5','','two','1.5','-1','10'])
def test_process_count_refuses_everything_else(monkeypatch,value):
    monkeypatch.setenv('CJ_API_PROCESSES',value)
    with pytest.raises(ValueError):entrypoint.api_processes()


def test_a_child_that_exits_stops_the_others_and_fails_the_parent(tmp_path):
    def child(index):
        if index==1:time.sleep(0.3);raise SystemExit(0)   # even a clean, unrequested exit is a failure
        (tmp_path/f'child-{index}').write_text('up')
        time.sleep(30)
    started=time.time()
    assert entrypoint.prefork(3,child)==1
    assert time.time()-started<10
    assert (tmp_path/'child-0').exists()


def test_a_crashing_child_reports_failure():
    def child(index):
        if index==0:raise RuntimeError('boom')
        time.sleep(30)
    assert entrypoint.prefork(2,child)==1


def test_sigterm_reaches_every_child_and_is_a_clean_stop(tmp_path):
    def child(index):
        def stop(*_):
            (tmp_path/f'stopped-{index}').write_text('x');os._exit(0)
        signal.signal(signal.SIGTERM,stop)
        time.sleep(30)
    threading.Timer(0.5,lambda:os.kill(os.getpid(),signal.SIGTERM)).start()
    assert entrypoint.prefork(2,child)==0
    assert sorted(p.name for p in tmp_path.iterdir())==['stopped-0','stopped-1']
