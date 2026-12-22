"""CJ_HOT_SWITCHES (#2196): switches.env re-read on SIGHUP; api children replaced one at a time, worker re-executes."""
import os
import signal
import threading
import time

import pytest

from deploy.hk import entrypoint,hot_switches


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    hot_switches._APPLIED.clear()
    for name in hot_switches.KNOWN|{'CJ_HOT_SWITCHES','HOT_TEST'}:monkeypatch.delenv(name,raising=False)
    yield
    hot_switches._APPLIED.clear()


def write(tmp_path,text,mode=0o644):
    path=tmp_path/'switches.env';path.write_text(text);path.chmod(mode);return path


@pytest.mark.parametrize('value,expected',[(None,False),('0',False),('1',True)])
def test_off_unless_exactly_one(monkeypatch,value,expected):
    if value is not None:monkeypatch.setenv('CJ_HOT_SWITCHES',value)
    assert hot_switches.enabled() is expected


@pytest.mark.parametrize('value',['','true','2',' 1'])
def test_switch_refuses_anything_else(monkeypatch,value):
    monkeypatch.setenv('CJ_HOT_SWITCHES',value)
    with pytest.raises(ValueError,match='explicit_hot_switches_0_or_1_required'):hot_switches.enabled()


def test_structural_switches_are_never_hot():
    for role in ('api','worker'):
        assert not hot_switches.HOT[role]&hot_switches.STRUCTURAL
    assert 'CJ_API_MAX_INFLIGHT' in hot_switches.HOT['api'] and 'CJ_API_MAX_INFLIGHT' not in hot_switches.HOT['worker']
    assert 'CJ_EXTERNAL_CACHE' in hot_switches.HOT['worker'] and 'CJ_LIO_CARDS' in hot_switches.HOT['api']


def test_absent_file_means_no_switches(tmp_path):
    assert hot_switches.read('api',tmp_path/'missing.env')=={}


def test_each_role_takes_only_its_own_names(tmp_path):
    path=write(tmp_path,'# comment\n\nCJ_API_MAX_INFLIGHT=8\nCJ_EXTERNAL_CACHE=1\nCJ_LIO_CARDS=1\n')
    assert hot_switches.read('api',path)=={'CJ_API_MAX_INFLIGHT':'8','CJ_LIO_CARDS':'1'}
    assert hot_switches.read('worker',path)=={'CJ_EXTERNAL_CACHE':'1','CJ_LIO_CARDS':'1'}


@pytest.mark.parametrize('text',['CJ_API_PROCESSES=2\n','CJ_BETA_DB_POOL_SIZE=8\n','CJ_SUPABASE_RUNTIME_URI=x\n','CJ_API_MAX_INFLIGHT\n',
    'CJ_API_MAX_INFLIGHT=\n','CJ_API_MAX_INFLIGHT=8\nCJ_API_MAX_INFLIGHT=9\n','CJ_API_MAX_INFLIGHT= 8\n','UNKNOWN=1\n'])
def test_refuses_any_other_line(tmp_path,text):
    with pytest.raises(ValueError,match='explicit_hot_switch_lines_required'):hot_switches.read('api',write(tmp_path,text))


@pytest.mark.parametrize('mode',[0o664,0o646,0o666])
def test_refuses_a_file_others_can_write(tmp_path,mode):
    with pytest.raises(ValueError,match='root_owned_unshared_switches_file_required'):
        hot_switches.read('api',write(tmp_path,'CJ_API_MAX_INFLIGHT=8\n',mode))


def test_refuses_a_symlink(tmp_path):
    target=write(tmp_path,'CJ_API_MAX_INFLIGHT=8\n');link=tmp_path/'link.env';link.symlink_to(target)
    with pytest.raises(OSError):hot_switches.read('api',link)


def test_apply_adds_replaces_and_removes_only_its_own_names(tmp_path,monkeypatch):
    environ={'CJ_LIO_CARDS':'1'}
    path=write(tmp_path,'CJ_API_MAX_INFLIGHT=8\nCJ_API_ADMIT_WAIT_MS=500\n')
    assert hot_switches.apply('api',path,environ)=={'CJ_API_MAX_INFLIGHT':'8','CJ_API_ADMIT_WAIT_MS':'500'}
    write(tmp_path,'CJ_API_MAX_INFLIGHT=12\n')
    hot_switches.apply('api',path,environ)
    assert environ=={'CJ_LIO_CARDS':'1','CJ_API_MAX_INFLIGHT':'12'}


def test_a_name_set_elsewhere_is_refused_and_nothing_changes(tmp_path):
    environ={'CJ_LIO_CARDS':'1'}
    with pytest.raises(ValueError,match='hot_switch_also_set_outside_switches_file'):
        hot_switches.apply('api',write(tmp_path,'CJ_API_MAX_INFLIGHT=8\nCJ_LIO_CARDS=0\n'),environ)
    assert environ=={'CJ_LIO_CARDS':'1'} and not hot_switches._APPLIED


def test_summary_hides_long_values():
    assert hot_switches.summary({'CJ_API_MAX_INFLIGHT':'8','CJ_LIO_ANSWER_LAYOUT_SUBJECTS_JSON':'["m4-synthetic-beta-a"]'})==\
        'CJ_API_MAX_INFLIGHT=8 CJ_LIO_ANSWER_LAYOUT_SUBJECTS_JSON=<set>'
    assert hot_switches.summary({})=='-'


def test_hot_switches_accepts_all_for_layout_and_skip_intake_subjects(tmp_path):
    path=write(tmp_path,'CJ_LIO_ANSWER_LAYOUT_SUBJECTS_JSON=all\nCJ_LIO_SKIP_INTAKE_SUBJECTS_JSON=all\n')
    expected={'CJ_LIO_ANSWER_LAYOUT_SUBJECTS_JSON':'all','CJ_LIO_SKIP_INTAKE_SUBJECTS_JSON':'all'}
    for role in ('api','worker'):
        assert hot_switches.read(role,path)==expected
    assert hot_switches.summary(expected)=='CJ_LIO_ANSWER_LAYOUT_SUBJECTS_JSON=all CJ_LIO_SKIP_INTAKE_SUBJECTS_JSON=all'
    with pytest.raises(ValueError,match='explicit_hot_switch_lines_required'):
        hot_switches.read('worker',write(tmp_path,'CJ_LIO_MEMORY_EXTRACT_GATE_SUBJECTS_JSON=all\n'))


def child_recorder(tmp_path,fail_generation=False):
    def child(index):
        def stop(*_):
            (tmp_path/f'stopped-{index}').write_text(repr(time.monotonic()));os._exit(0)
        signal.signal(signal.SIGTERM,stop)
        if fail_generation and 'g' in str(index):os._exit(3)
        (tmp_path/f'env-{index}').write_text(os.environ.get('HOT_TEST','-'))
        entrypoint.notify_ready()
        (tmp_path/f'ready-{index}').write_text(repr(time.monotonic()))
        time.sleep(60)
    return child


def stamp(tmp_path,name):return float((tmp_path/name).read_text())


def test_sighup_replaces_api_children_one_at_a_time(tmp_path,monkeypatch):
    monkeypatch.setenv('HOT_TEST','old')
    def reload():os.environ['HOT_TEST']='new';return 'HOT_TEST=new'
    threading.Timer(1.0,lambda:os.kill(os.getpid(),signal.SIGHUP)).start()
    threading.Timer(5.0,lambda:os.kill(os.getpid(),signal.SIGTERM)).start()
    assert entrypoint.prefork(2,child_recorder(tmp_path),reload=reload)==0
    assert (tmp_path/'env-0').read_text()=='old' and (tmp_path/'env-1').read_text()=='old'
    assert (tmp_path/'env-0g1').read_text()=='new' and (tmp_path/'env-1g1').read_text()=='new'
    # Each old child stops only after its replacement is ready, and the next replacement starts after that.
    assert stamp(tmp_path,'ready-0g1')<stamp(tmp_path,'stopped-0')<stamp(tmp_path,'ready-1g1')<stamp(tmp_path,'stopped-1')
    assert (tmp_path/'stopped-0g1').exists() and (tmp_path/'stopped-1g1').exists()   # the final SIGTERM reached the new ones


def test_a_replacement_that_never_gets_ready_leaves_the_old_children_serving(tmp_path,monkeypatch,capfd):
    monkeypatch.setenv('HOT_TEST','old')
    def reload():os.environ['HOT_TEST']='new';return 'HOT_TEST=new'
    threading.Timer(1.0,lambda:os.kill(os.getpid(),signal.SIGHUP)).start()
    threading.Timer(3.0,lambda:os.kill(os.getpid(),signal.SIGTERM)).start()
    assert entrypoint.prefork(2,child_recorder(tmp_path,fail_generation=True),reload=reload)==0
    assert 'ALERT beta_api_hot_switches_child_unready' in capfd.readouterr().err
    # The old children were never asked to stop before the final SIGTERM.
    assert not (tmp_path/'ready-0g1').exists()
    assert stamp(tmp_path,'stopped-0')>stamp(tmp_path,'ready-0')+1.5


def test_a_refused_file_on_sighup_changes_nothing(tmp_path,capfd):
    def reload():raise ValueError('explicit_hot_switch_lines_required')
    threading.Timer(1.0,lambda:os.kill(os.getpid(),signal.SIGHUP)).start()
    threading.Timer(2.5,lambda:os.kill(os.getpid(),signal.SIGTERM)).start()
    assert entrypoint.prefork(2,child_recorder(tmp_path),reload=reload)==0
    assert 'ALERT beta_api_hot_switches_refused' in capfd.readouterr().err
    assert sorted(p.name for p in tmp_path.iterdir() if p.name.startswith('ready'))==['ready-0','ready-1']


def test_an_unrequested_exit_during_reload_mode_still_fails_the_parent(tmp_path):
    def child(index):
        if index==1:time.sleep(0.3);raise SystemExit(0)
        time.sleep(30)
    assert entrypoint.prefork(2,child,reload=lambda:'-')==1


def test_worker_reexecutes_only_for_a_valid_file(tmp_path,monkeypatch,capfd):
    monkeypatch.setattr(hot_switches,'PATH',write(tmp_path,'CJ_EXTERNAL_CACHE=1\n'))
    entrypoint._WORKER_REEXEC.set()
    with pytest.raises(entrypoint.WorkerReexec):entrypoint._worker_reexec_if_valid()
    assert not entrypoint._WORKER_REEXEC.is_set()
    write(tmp_path,'CJ_API_PROCESSES=2\n')
    entrypoint._worker_reexec_if_valid()   # refused: keeps running
    assert 'ALERT beta_worker_hot_switches_refused' in capfd.readouterr().err
