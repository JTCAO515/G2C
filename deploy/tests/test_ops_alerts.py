"""Host alerts: backup heartbeat, disk threshold, configurable channel (#1720)."""
import ast
import json
import os
import subprocess
from pathlib import Path

import pytest

from deploy.hk import ops_alerts

ROOT=Path(__file__).resolve().parents[2]
HOUR=3600
REAL_SIGNIN_COUNTS=ops_alerts.worker_signin_counts  # the autouse fixture stubs it out
ORIG_DEADLINES_PATH=ops_alerts.DEADLINES_PATH
ORIG_ADOPTION_PATH=ops_alerts.ADOPTION_PATH
ORIG_OSS_USAGE_PATH=ops_alerts.OSS_USAGE_PATH
ORIG_OSS_AUTHORITY_PATH=ops_alerts.OSS_AUTHORITY_PATH


def config(**changes):
    return ops_alerts.load_config(path=None,environ={**ops_alerts.DEFAULTS,**changes})


def usage(percent):
    return lambda path:(100,percent,100-percent)


HEALTHY_API=dict(Running=True,Restarting=False,Health=dict(Status='healthy'))
HEALTHY_WORKER=dict(Running=True,Restarting=False)


@pytest.fixture(autouse=True)
def isolated_host(tmp_path,monkeypatch):
    """No docker, systemd or /srv access from tests that do not inject their own."""
    monkeypatch.setattr(ops_alerts,'docker_inspect',lambda name:HEALTHY_API if 'api' in name else HEALTHY_WORKER)
    monkeypatch.setattr(ops_alerts,'backup_unit_active',lambda:False)
    monkeypatch.setattr(ops_alerts,'worker_signin_counts',lambda:{})
    monkeypatch.setattr(ops_alerts,'CHECK_LOG',str(tmp_path/'check-log.jsonl'))
    monkeypatch.setattr(ops_alerts,'DEADLINES_PATH',str(tmp_path/'absent-host'/'deadlines.json'))
    monkeypatch.setattr(ops_alerts,'ADOPTION_PATH',str(tmp_path/'absent-host'/'adoption.json'))
    monkeypatch.setattr(ops_alerts,'OSS_USAGE_PATH',str(tmp_path/'absent-host'/'usage.json'))
    monkeypatch.setattr(ops_alerts,'OSS_AUTHORITY_PATH',str(tmp_path/'absent-host'/'oss.json'))


class Inbox:
    def __init__(self):self.messages=[]
    def __call__(self,config,text):self.messages.append(text);return 'delivered'


def test_host_script_stays_python36_and_stdlib_only():
    source=(ROOT/'deploy/hk/ops_alerts.py').read_text()
    tree=ast.parse(source,feature_version=(3,6))
    modules={alias.name.split('.')[0] for node in ast.walk(tree) if isinstance(node,ast.Import) for alias in node.names}
    modules|={node.module.split('.')[0] for node in ast.walk(tree) if isinstance(node,ast.ImportFrom)}
    assert modules<={'http','json','os','shutil','ssl','subprocess','sys','time','urllib'}
    assert 'fromisoformat' not in source and 'capture_output' not in source


def test_backup_unit_records_heartbeat_only_after_success_and_timer_checks():
    unit=(ROOT/'deploy/hk/g2c-beta-backup.service').read_text()
    assert 'Type=oneshot' in unit and 'ExecStartPost=/usr/bin/python3 -B /srv/g2c-beta/deploy/hk/ops_alerts.py backup-succeeded' in unit
    assert 'ops_alerts.py check' in (ROOT/'deploy/hk/g2c-beta-ops-alerts.service').read_text()
    assert 'OnUnitActiveSec=2min' in (ROOT/'deploy/hk/g2c-beta-ops-alerts.timer').read_text()


def test_missing_or_stale_backup_heartbeat_alerts(tmp_path):
    beat=tmp_path/'beat.json';now=1_800_000_000;value=config()
    assert set(ops_alerts.conditions(value,now,heartbeat_path=beat,usage=usage(10)))=={'backup_heartbeat'}
    ops_alerts.backup_succeeded(now=now-26*HOUR,path=str(beat))
    assert oct(beat.stat().st_mode&0o777)=='0o600'
    assert ops_alerts.conditions(value,now,heartbeat_path=beat,usage=usage(10))=={}
    found=ops_alerts.conditions(value,now+2*HOUR,heartbeat_path=beat,usage=usage(10))
    assert found=={'backup_heartbeat':'Daily backup: last success 28.0 hours ago'}
    beat.write_text(json.dumps(dict(version='other',succeeded_at=now)))
    assert 'backup_heartbeat' in ops_alerts.conditions(value,now,heartbeat_path=beat,usage=usage(10))


def test_disk_threshold_alerts_per_path(tmp_path):
    beat=tmp_path/'beat.json';ops_alerts.backup_succeeded(now=1000,path=str(beat))
    value=config(ALERT_DISK_PATHS='/,/srv')
    assert ops_alerts.conditions(value,1000,heartbeat_path=beat,usage=usage(84))=={}
    found=ops_alerts.conditions(value,1000,heartbeat_path=beat,usage=usage(85))
    assert found=={'disk:/':'Disk /: 85% used (threshold 85%)','disk:/srv':'Disk /srv: 85% used (threshold 85%)'}
    def broken(path):raise OSError('gone')
    assert set(ops_alerts.conditions(value,1000,heartbeat_path=beat,usage=broken))=={'disk:/','disk:/srv'}


def test_alert_starts_reminds_and_recovers_once(tmp_path):
    beat=tmp_path/'beat.json';state=tmp_path/'state.json';inbox=Inbox();value=config()
    ops_alerts.backup_succeeded(now=0,path=str(beat))
    def run(now,percent):
        return ops_alerts.check(value,now=now,state_path=str(state),deliver=inbox,heartbeat_path=beat,usage=usage(percent))
    assert run(HOUR,90)==(1,0) and inbox.messages==['G2C api-beta ALERT: Disk /: 90% used (threshold 85%)']
    assert run(2*HOUR,90)==(1,0) and len(inbox.messages)==1
    assert run(7*HOUR,90)==(1,0) and inbox.messages[-1].startswith('G2C api-beta STILL: Disk /')
    ops_alerts.backup_succeeded(now=8*HOUR,path=str(beat))
    assert run(8*HOUR,50)==(0,0) and inbox.messages[-1]=='G2C api-beta RECOVERED: disk:/'
    assert run(9*HOUR,50)==(0,0) and len(inbox.messages)==3


def test_failed_delivery_is_retried_for_start_and_recovery(tmp_path):
    beat=tmp_path/'beat.json';state=tmp_path/'state.json';value=config();sent=[];down=[True]
    def deliver(config,text):
        sent.append(text);return 'delivery_failed' if down[0] else 'delivered'
    ops_alerts.backup_succeeded(now=0,path=str(beat))
    def run(now,percent):
        return ops_alerts.check(value,now=now,state_path=str(state),deliver=deliver,heartbeat_path=beat,usage=usage(percent))
    assert run(60,90)==(1,1) and run(120,90)==(1,1) and len(sent)==2 and all('ALERT:' in s for s in sent)
    down[0]=False;assert run(180,90)==(1,0) and sent[-1].startswith('G2C api-beta ALERT:')
    down[0]=True;assert run(240,50)==(0,1)
    down[0]=False;assert run(300,50)==(0,0) and sent[-1]=='G2C api-beta RECOVERED: disk:/'
    assert run(360,50)==(0,0) and len(sent)==5


@pytest.mark.parametrize('changes,error',[
    (dict(ALERT_CHANNEL='email'),'alert_channel_must_be_none_or_webhook'),
    (dict(ALERT_CHANNEL='webhook',ALERT_WEBHOOK_URL='http://example.invalid/hook'),'https_webhook_url_required'),
    (dict(ALERT_CHANNEL='webhook',ALERT_WEBHOOK_URL='https://example.invalid/hook',ALERT_WEBHOOK_FORMAT='slack'),'known_webhook_format_required'),
    (dict(ALERT_DISK_PERCENT='100'),'bounded_alert_thresholds_required'),
    (dict(ALERT_BACKUP_MAX_HOURS='soon'),'numeric_alert_thresholds_required'),
])
def test_channel_and_thresholds_fail_closed(changes,error):
    with pytest.raises(ops_alerts.ConfigError,match=error):config(**changes)


def test_config_file_must_be_private_and_known(tmp_path):
    path=tmp_path/'alert.env';path.write_text('ALERT_CHANNEL=webhook\nALERT_WEBHOOK_URL=https://example.invalid/h\nALERT_WEBHOOK_FORMAT=wecom\n')
    path.chmod(0o600);value=ops_alerts.load_config(path=str(path))
    assert value['ALERT_CHANNEL']=='webhook' and value['ALERT_WEBHOOK_FORMAT']=='wecom'
    path.chmod(0o644)
    with pytest.raises(ops_alerts.ConfigError,match='private_alert_config_required'):ops_alerts.load_config(path=str(path))
    path.chmod(0o600);path.write_text('ALERT_SECRET=x\n')
    with pytest.raises(ops_alerts.ConfigError,match='unknown_alert_config_line_1'):ops_alerts.load_config(path=str(path))
    assert ops_alerts.load_config(path=str(tmp_path/'absent'))['ALERT_CHANNEL']=='none'


@pytest.mark.parametrize('fmt,expected',[
    ('text',{'text':'m'}),('wecom',{'msgtype':'text','text':{'content':'m'}}),
    ('feishu',{'msg_type':'text','content':{'text':'m'}}),('dingtalk',{'msgtype':'text','text':{'content':'m'}})])
def test_webhook_formats(fmt,expected):
    assert ops_alerts.payload(fmt,'m')==expected


def test_webhook_delivery_posts_json_and_never_echoes_the_url(capsys):
    sent=[]
    class Response:
        status=200
        def __enter__(self):return self
        def __exit__(self,*args):return False
        def read(self,limit):return b'{}'
    class Opener:
        def open(self,request,timeout):
            sent.append((request.full_url,request.get_method(),json.loads(request.data),timeout));return Response()
    value=config(ALERT_CHANNEL='webhook',ALERT_WEBHOOK_URL='https://hooks.example.invalid/secret-token',ALERT_WEBHOOK_FORMAT='feishu')
    assert ops_alerts.send(value,'hello',opener=Opener())=='delivered'
    assert sent==[('https://hooks.example.invalid/secret-token','POST',{'msg_type':'text','content':{'text':'hello'}},10)]
    class Failing:
        def open(self,request,timeout):raise OSError('refused')
    assert ops_alerts.send(value,'hello',opener=Failing())=='delivery_failed'
    assert 'secret-token' not in capsys.readouterr().err


def test_none_channel_writes_journal_alert_and_marks_check_failed(tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(ops_alerts,'CONFIG',str(tmp_path/'absent.env'))
    monkeypatch.setattr(ops_alerts,'check',lambda value:(1,0))
    assert ops_alerts.main(['check'])==1
    monkeypatch.setattr(ops_alerts,'check',lambda value:(0,0))
    assert ops_alerts.main(['check'])==0
    assert ops_alerts.send(config(),'G2C api-beta ALERT: x')=='journal_only'
    assert 'ALERT G2C api-beta ALERT: x' in capsys.readouterr().err


def test_probe_notifies_only_on_state_changes():
    inbox=Inbox();value=config()
    assert ops_alerts.probe_transition(value,'success','success',deliver=inbox)=='unchanged'
    assert ops_alerts.probe_transition(value,'failure','success',deliver=inbox)=='alerted'
    assert ops_alerts.probe_transition(value,'failure','failure',deliver=inbox)=='unchanged'
    assert ops_alerts.probe_transition(value,'success','failure',deliver=inbox)=='recovered'
    assert ops_alerts.probe_transition(value,'cancelled','success',deliver=inbox)=='unchanged'
    assert ops_alerts.probe_transition(value,'success','cancelled',deliver=inbox)=='unchanged'
    assert len(inbox.messages)==2
    assert ops_alerts.probe_transition(value,'failure','unknown',deliver=inbox,drill=True)=='alerted'
    assert inbox.messages[-1].startswith('G2C api-beta DRILL:')


def test_probe_transition_reports_delivery_failed_and_exits_nonzero(monkeypatch,capsys):
    value=config()
    failing=lambda cfg,text:'delivery_failed'
    assert ops_alerts.probe_transition(value,'failure','success',deliver=failing)=='delivery_failed'
    assert ops_alerts.probe_transition(value,'success','failure',deliver=failing)=='delivery_failed'
    assert ops_alerts.probe_transition(value,'failure','unknown',deliver=failing,drill=True)=='delivery_failed'
    monkeypatch.setenv('ALERT_CHANNEL','webhook')
    monkeypatch.setenv('ALERT_WEBHOOK_URL','https://hooks.example.invalid/probe-test')
    monkeypatch.setattr(ops_alerts,'send',failing)
    assert ops_alerts.main(['probe-transition','failure','success'])==1
    assert json.loads(capsys.readouterr().out)=={'result':'delivery_failed'}
    assert ops_alerts.main(['probe-transition','success','failure'])==1
    assert json.loads(capsys.readouterr().out)=={'result':'delivery_failed'}
    assert ops_alerts.main(['probe-transition','success','success'])==0
    assert json.loads(capsys.readouterr().out)=={'result':'unchanged'}
    monkeypatch.setattr(ops_alerts,'send',lambda cfg,text:'delivered')
    assert ops_alerts.main(['probe-transition','failure','success'])==0
    assert json.loads(capsys.readouterr().out)=={'result':'alerted'}


def test_check_reports_channel_configured_flag(tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(ops_alerts,'check',lambda value:(0,0))
    env=tmp_path/'alert.env';monkeypatch.setattr(ops_alerts,'CONFIG',str(env))
    assert ops_alerts.main(['check'])==0
    assert json.loads(capsys.readouterr().out)['channel_configured'] is False
    env.write_text('ALERT_CHANNEL=none\n');env.chmod(0o600)
    assert ops_alerts.main(['check'])==0
    assert json.loads(capsys.readouterr().out)['channel_configured'] is False
    env.write_text('ALERT_CHANNEL=webhook\nALERT_WEBHOOK_URL=https://example.invalid/h\n')
    assert ops_alerts.main(['check'])==0
    assert json.loads(capsys.readouterr().out)['channel_configured'] is True


def test_readiness_workflow_runs_all_day_and_reports_transitions():
    workflow=(ROOT/'.github/workflows/hk-readiness.yml').read_text()
    assert "- cron: '7,17,27,37,47,57 * * * *'" in workflow
    assert 'ops_alerts.py probe-transition' in workflow and 'secrets.HK_ALERT_WEBHOOK_URL' in workflow
    assert 'continue-on-error: true' in workflow and '--event schedule' in workflow


class Fleet:
    """Injectable docker inspect: attributes hold the State dict, or None for unreadable."""
    def __init__(self):self.api=dict(HEALTHY_API);self.worker=dict(HEALTHY_WORKER);self.backup=False
    def inspect(self,name):return self.api if name=='g2c-beta-api-1' else self.worker
    def backup_active(self):return self.backup


def container_run(tmp_path,fleet,inbox):
    beat=tmp_path/'beat.json'
    if not beat.exists():ops_alerts.backup_succeeded(now=10**9,path=str(beat))
    def run(now):
        return ops_alerts.check(config(),now=10**9+now,state_path=str(tmp_path/'state.json'),deliver=inbox,
                                heartbeat_path=beat,usage=usage(10),inspect=fleet.inspect,backup_active=fleet.backup_active)
    return run


def test_one_unhealthy_check_is_silent_and_two_alert_without_details(tmp_path):
    fleet=Fleet();inbox=Inbox();run=container_run(tmp_path,fleet,inbox)
    fleet.api=dict(Running=True,Restarting=False,Health=dict(Status='starting'))
    assert run(0)==(0,0) and inbox.messages==[]
    assert json.loads((tmp_path/'state.json').read_text())['container_counts']=={'api':1}
    assert run(120)==(1,0)
    assert inbox.messages==['G2C api-beta ALERT: api container unhealthy (health=starting, 2 consecutive checks)']
    assert run(240)==(1,0) and len(inbox.messages)==1


def test_worker_restarting_counts_and_recovery_sends_recovered(tmp_path):
    fleet=Fleet();inbox=Inbox();run=container_run(tmp_path,fleet,inbox)
    fleet.worker=dict(Running=True,Restarting=True)
    run(0);assert run(120)==(1,0)
    assert inbox.messages==['G2C api-beta ALERT: worker container unhealthy (restarting, 2 consecutive checks)']
    fleet.worker=dict(HEALTHY_WORKER);assert run(240)==(0,0)
    assert inbox.messages[-1]=='G2C api-beta RECOVERED: container:worker'
    assert json.loads((tmp_path/'state.json').read_text())['container_counts']=={}
    assert run(360)==(0,0) and len(inbox.messages)==2


def test_worker_heartbeat_unhealthy_counts_but_starting_and_no_healthcheck_do_not(tmp_path):
    # #2196: the worker's heartbeat healthcheck. 'unhealthy' alerts like the api; 'starting' and no Health do not.
    fleet=Fleet();inbox=Inbox();run=container_run(tmp_path,fleet,inbox)
    fleet.worker=dict(HEALTHY_WORKER,Health=dict(Status='starting'));run(0);assert run(120)==(0,0)
    fleet.worker=dict(HEALTHY_WORKER,Health=dict(Status='healthy'));assert run(240)==(0,0)
    fleet.worker=dict(HEALTHY_WORKER,Health=dict(Status='unhealthy'));run(360);assert run(480)==(1,0)
    assert inbox.messages==['G2C api-beta ALERT: worker container unhealthy (health=unhealthy, 2 consecutive checks)']
    fleet.worker=dict(HEALTHY_WORKER);assert run(600)==(0,0)
    assert inbox.messages[-1]=='G2C api-beta RECOVERED: container:worker'


def test_healthy_check_between_unhealthy_ones_resets_the_count(tmp_path):
    fleet=Fleet();inbox=Inbox();run=container_run(tmp_path,fleet,inbox)
    fleet.worker=dict(Running=False,Restarting=False)
    run(0);fleet.worker=dict(HEALTHY_WORKER);run(120);fleet.worker=dict(Running=False,Restarting=False)
    assert run(240)==(0,0) and inbox.messages==[]


def test_backup_window_neither_counts_nor_alerts_and_is_recorded(tmp_path):
    fleet=Fleet();inbox=Inbox();run=container_run(tmp_path,fleet,inbox)
    fleet.api=dict(Running=False,Restarting=False);fleet.worker=dict(Running=False,Restarting=False)
    fleet.backup=True
    assert run(0)==(0,0) and run(120)==(0,0) and run(240)==(0,0) and inbox.messages==[]
    saved=json.loads((tmp_path/'state.json').read_text())
    assert saved['container_suppressed'] is True and saved['container_counts']=={}
    fleet.backup=False;run(360);assert inbox.messages==[]
    assert run(480)==(2,0) and len(inbox.messages)==2


def test_active_alert_is_not_recovered_falsely_when_backup_starts(tmp_path):
    fleet=Fleet();inbox=Inbox();run=container_run(tmp_path,fleet,inbox)
    fleet.api=dict(Running=False,Restarting=False);run(0);run(120)
    fleet.backup=True;assert run(240)==(1,0) and len(inbox.messages)==1


def test_docker_failure_needs_two_checks_and_exposes_nothing(tmp_path):
    fleet=Fleet();inbox=Inbox();run=container_run(tmp_path,fleet,inbox)
    fleet.api=None;assert run(0)==(0,0) and run(120)==(1,0)
    assert inbox.messages==['G2C api-beta ALERT: api container unhealthy (unreadable, 2 consecutive checks)']


def test_docker_inspect_maps_failures_timeouts_and_garbage_to_none(monkeypatch):
    monkeypatch.undo()
    calls=[]
    def fake(outcome):
        def run(command,**kwargs):
            calls.append((command,kwargs))
            if isinstance(outcome,Exception):raise outcome
            return outcome
        return run
    ok=subprocess.CompletedProcess([],0,stdout='{"Running": true}')
    monkeypatch.setattr(ops_alerts.subprocess,'run',fake(ok))
    assert ops_alerts.docker_inspect('g2c-beta-api-1')=={'Running':True}
    command,kwargs=calls[0]
    assert command[:2]==['docker','inspect'] and command[-1]=='g2c-beta-api-1' and kwargs['timeout']==10
    assert 'capture_output' not in kwargs and 'text' not in kwargs
    for bad in (subprocess.CompletedProcess([],1,stdout=''),subprocess.CompletedProcess([],0,stdout='not json'),
                subprocess.CompletedProcess([],0,stdout='[1]'),subprocess.TimeoutExpired('docker',10),FileNotFoundError()):
        monkeypatch.setattr(ops_alerts.subprocess,'run',fake(bad))
        assert ops_alerts.docker_inspect('g2c-beta-api-1') is None


@pytest.mark.parametrize('output,expected',[('active\n',True),('activating\n',True),('inactive\n',False),('failed\n',False)])
def test_backup_unit_active_reads_systemctl(monkeypatch,output,expected):
    monkeypatch.undo()
    monkeypatch.setattr(ops_alerts.subprocess,'run',lambda command,**kw:subprocess.CompletedProcess(command,0,stdout=output))
    assert ops_alerts.backup_unit_active()==expected
    def boom(command,**kw):raise subprocess.TimeoutExpired('systemctl',10)
    monkeypatch.setattr(ops_alerts.subprocess,'run',boom)
    assert ops_alerts.backup_unit_active() is False


def test_unconfigured_channel_is_named_in_journal_each_check(tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(ops_alerts,'check',lambda value:(0,0))
    env=tmp_path/'alert.env';monkeypatch.setattr(ops_alerts,'CONFIG',str(env))
    assert ops_alerts.main(['check'])==0
    assert 'ALERT_CHANNEL_UNCONFIGURED: alert.env missing, alerts are journal-only\n' in capsys.readouterr().err
    env.write_text('ALERT_CHANNEL=none\n');env.chmod(0o600)
    assert ops_alerts.main(['check'])==0
    err=capsys.readouterr().err
    assert 'ALERT_CHANNEL_NONE: alerts are journal-only\n' in err and 'UNCONFIGURED' not in err
    env.write_text('ALERT_CHANNEL=webhook\nALERT_WEBHOOK_URL=https://example.invalid/h\n')
    assert ops_alerts.main(['check'])==0 and capsys.readouterr().err==''
    monkeypatch.setattr(ops_alerts,'check',lambda value:(1,0));env.write_text('ALERT_CHANNEL=none\n')
    assert ops_alerts.main(['check'])==1


def test_check_appends_json_line_and_rotates_once_over_one_megabyte(tmp_path):
    log=tmp_path/'check-log.jsonl';fleet=Fleet();inbox=Inbox();run=container_run(tmp_path,fleet,inbox)
    fleet.worker=None;run(0);run(120)
    lines=[json.loads(line) for line in log.read_text().splitlines()]
    assert [l['active'] for l in lines]==[[],['container:worker']]
    assert lines[1]==dict(time=10**9+120,active=['container:worker'],channel='none',failed=0,suppressed=False)
    assert oct(log.stat().st_mode&0o777)=='0o600'
    log.write_text('x'*(1024*1024+1));run(240)
    old=tmp_path/'check-log.jsonl.1'
    assert old.read_text()=='x'*(1024*1024+1) and len(log.read_text().splitlines())==1
    log.write_text('y'*(1024*1024+1));run(360)
    assert old.read_text().startswith('y') and not (tmp_path/'check-log.jsonl.2').exists()


def test_check_log_write_failure_never_fails_the_check(tmp_path,monkeypatch):
    monkeypatch.setattr(ops_alerts,'CHECK_LOG',str(tmp_path/'missing-dir'/'sub'/'log.jsonl'))
    assert container_run(tmp_path,Fleet(),Inbox())(0)==(0,0)
    def denied(*a,**k):raise PermissionError()
    monkeypatch.setattr(ops_alerts.os,'open',denied)
    ops_alerts._append_check_log(str(tmp_path/'x'),{})


def test_signin_caps_alert_with_a_word_and_a_count_only(tmp_path):
    """ADR-0017: the pool and the two daily caps alert from the worker's last hour of log, then recover."""
    beat=tmp_path/'beat.json';ops_alerts.backup_succeeded(now=1000,path=str(beat))
    seen={'ACCOUNT_POOL_DAILY_CAP':3,'ACCOUNT_SIGNIN_MAIL_DAILY_CAP':0,'ACCOUNT_POOL_EXHAUSTED':1}
    found=ops_alerts.conditions(config(),1000,heartbeat_path=str(beat),usage=usage(10),signin_counts=lambda:seen)
    assert found=={'signin:ACCOUNT_POOL_DAILY_CAP':'Formal sign-in: daily new-account cap reached (3 requests refused in the last hour)',
                   'signin:ACCOUNT_POOL_EXHAUSTED':'Formal sign-in: account pool exhausted (1 requests refused in the last hour)'}
    for quiet in (None,{},{'ACCOUNT_POOL_DAILY_CAP':0}):
        assert ops_alerts.conditions(config(),1000,heartbeat_path=str(beat),usage=usage(10),
                                     signin_counts=lambda:quiet)=={}
    inbox=Inbox();state=str(tmp_path/'state.json')
    ops_alerts.check(config(),now=1000,state_path=state,deliver=inbox,heartbeat_path=str(beat),usage=usage(10),
                     signin_counts=lambda:{'ACCOUNT_SIGNIN_MAIL_DAILY_CAP':2})
    ops_alerts.check(config(),now=1120,state_path=state,deliver=inbox,heartbeat_path=str(beat),usage=usage(10),
                     signin_counts=lambda:{})
    assert inbox.messages==['G2C api-beta ALERT: Formal sign-in: daily code-mail cap reached (2 requests refused in the last hour)',
                            'G2C api-beta RECOVERED: signin:ACCOUNT_SIGNIN_MAIL_DAILY_CAP']


def test_unreadable_worker_log_keeps_an_active_signin_alert_instead_of_recovering(tmp_path):
    beat=tmp_path/'beat.json';ops_alerts.backup_succeeded(now=1000,path=str(beat))
    inbox=Inbox();state=str(tmp_path/'state.json')
    run=lambda now,seen:ops_alerts.check(config(),now=now,state_path=state,deliver=inbox,heartbeat_path=str(beat),
                                         usage=usage(10),signin_counts=lambda:seen)
    assert run(1000,{'ACCOUNT_POOL_EXHAUSTED':4})==(1,0)
    assert run(1120,None)==(1,0) and run(1240,None)==(1,0)
    assert inbox.messages==['G2C api-beta ALERT: Formal sign-in: account pool exhausted (4 requests refused in the last hour)']
    assert run(1360,{})==(0,0) and inbox.messages[-1]=='G2C api-beta RECOVERED: signin:ACCOUNT_POOL_EXHAUSTED'
    assert run(1480,None)==(0,0) and len(inbox.messages)==2  # nothing active: an unreadable log raises nothing


def test_worker_signin_counts_reads_only_the_last_hour_and_maps_failures_to_none(monkeypatch):
    calls=[]
    def run(argv,**kw):
        calls.append(argv)
        return subprocess.CompletedProcess(argv,0,'x ACCOUNT_POOL_DAILY_CAP\ny ACCOUNT_POOL_DAILY_CAP\nACCOUNT_POOL_EXHAUSTED\n')
    monkeypatch.setattr(ops_alerts.subprocess,'run',run)
    assert REAL_SIGNIN_COUNTS()=={'ACCOUNT_POOL_EXHAUSTED':1,'ACCOUNT_POOL_DAILY_CAP':2,
                                               'ACCOUNT_SIGNIN_MAIL_DAILY_CAP':0}
    assert calls==[['docker','logs','--since','1h','g2c-beta-worker-1']]
    monkeypatch.setattr(ops_alerts.subprocess,'run',lambda argv,**kw:subprocess.CompletedProcess(argv,1,''))
    assert REAL_SIGNIN_COUNTS() is None
    def boom(argv,**kw):raise subprocess.TimeoutExpired(argv,10)
    monkeypatch.setattr(ops_alerts.subprocess,'run',boom)
    assert REAL_SIGNIN_COUNTS() is None


def test_authorization_deadline_14_day_advance_alert_and_expiry(tmp_path):
    """#A05 SRE-11: ops_alerts alerts 14 days ahead of authorization_deadlines.json expiry (Python 3.6 pure math)."""
    assert ops_alerts._parse_iso_deadline_epoch('2027-05-01T00:00:00+08:00') == 1809100800
    assert ops_alerts._parse_iso_deadline_epoch('2027-01-01T00:00:00+08:00') == 1798732800
    assert ops_alerts._parse_iso_deadline_epoch('2027-04-30T16:00:00Z') == 1809100800
    assert ops_alerts._parse_iso_deadline_epoch('bad-date') is None
    beat = tmp_path / 'beat.json'
    deadlines = tmp_path / 'deadlines.json'
    deadlines.write_text(json.dumps({
        'deadlines': {
            'hk_demo': '2027-05-01T00:00:00+08:00',
            'mac_provider_acceptance': '2027-01-01T00:00:00+08:00',
        }
    }))
    # 15 days before 2027-01-01 00:00+08:00 -> quiet
    t_safe = 1798732800 - 15 * 86400
    ops_alerts.backup_succeeded(now=t_safe, path=str(beat))
    assert ops_alerts.conditions(config(), t_safe, heartbeat_path=str(beat), usage=usage(10),
                                 deadlines_path=str(deadlines)) == {}
    # 14 days before -> alerts on mac_provider_acceptance only
    t_lead = 1798732800 - 14 * 86400
    ops_alerts.backup_succeeded(now=t_lead, path=str(beat))
    found = ops_alerts.conditions(config(), t_lead, heartbeat_path=str(beat), usage=usage(10),
                                  deadlines_path=str(deadlines))
    assert set(found) == {'deadline:mac_provider_acceptance'}
    assert 'expires in 14.0 days' in found['deadline:mac_provider_acceptance']
    # Past deadline -> EXPIRED alert
    t_past = 1798732800 + 86400
    ops_alerts.backup_succeeded(now=t_past, path=str(beat))
    found = ops_alerts.conditions(config(), t_past, heartbeat_path=str(beat), usage=usage(10),
                                  deadlines_path=str(deadlines))
    assert set(found) == {'deadline:mac_provider_acceptance'}
    assert 'EXPIRED 1.0 days ago' in found['deadline:mac_provider_acceptance']
    # Real repo deadlines file is safe as of 2026-12-28
    t_today = ops_alerts._parse_iso_deadline_epoch('2026-12-28T12:00:00+08:00')
    ops_alerts.backup_succeeded(now=t_today, path=str(beat))
    assert ops_alerts.conditions(config(), t_today, heartbeat_path=str(beat), usage=usage(10),
                                 deadlines_path=str(ROOT / 'backend/usage/cj_usage/authorization_deadlines.json')) == {}


def test_outflows_attempt_count_alert_threshold(tmp_path):
    """#A05 SRE-08: alert when m4-outflows.sqlite attempt_count reaches threshold in adoption.json."""
    beat = tmp_path / 'beat.json'
    ops_alerts.backup_succeeded(now=1000, path=str(beat))
    adoption = tmp_path / 'adoption.json'
    adoption.write_text(json.dumps({'value': {'attempt_count': 7999}, 'signature': 'ab' * 64}))
    assert ops_alerts.conditions(config(), 1000, heartbeat_path=str(beat), usage=usage(10),
                                 adoption_path=str(adoption)) == {}
    adoption.write_text(json.dumps({'value': {'attempt_count': 8000}, 'signature': 'ab' * 64}))
    found = ops_alerts.conditions(config(), 1000, heartbeat_path=str(beat), usage=usage(10),
                                  adoption_path=str(adoption))
    assert set(found) == {'budget_ledger:outflows_rows'}
    assert 'attempt_count=8000' in found['budget_ledger:outflows_rows']


def test_codex_t02_oss_recovery_headroom_alert(tmp_path):
    """Codex T02 + P0-2: ops_alerts alerts before OSS quota loses 12 req + 130 MiB dual-package recovery headroom."""
    beat = tmp_path / 'beat.json'
    ops_alerts.backup_succeeded(now=1000, path=str(beat))
    auth = tmp_path / 'oss.json'
    auth.write_text(json.dumps({
        'mode': 'paid_capped', 'request_limit': 600, 'byte_limit': 2 * 1024**3, 'hold_limit_fen': 1300
    }))
    usage_file = tmp_path / 'usage.json'
    # Safe headroom: 100 req, 500 MiB -> quiet
    usage_file.write_text(json.dumps({'value': {'requests': 100, 'reserved_bytes': 500 * 1024 * 1024}, 'signature': 'ab' * 64}))
    raw_before = usage_file.read_bytes()
    assert ops_alerts.conditions(
        config(), 1000, heartbeat_path=str(beat), usage=usage(10),
        oss_usage_path=str(usage_file), oss_authority_path=str(auth),
    ) == {}
    assert usage_file.read_bytes() == raw_before  # never mutates signed usage counter

    # Low request headroom: 589/600 (only 11 left < 12 reserved) -> alerts
    usage_file.write_text(json.dumps({'value': {'requests': 589, 'reserved_bytes': 10 * 1024 * 1024}, 'signature': 'ab' * 64}))
    found = ops_alerts.conditions(
        config(), 1000, heartbeat_path=str(beat), usage=usage(10),
        oss_usage_path=str(usage_file), oss_authority_path=str(auth),
    )
    assert set(found) == {'oss_backup:recovery_headroom'}
    assert 'requests_remaining=11<12' in found['oss_backup:recovery_headroom']

    # Low hold_fen headroom: 445 req + 1.85 GiB -> projected hold exceeds 1300 fen -> alerts
    usage_file.write_text(json.dumps({'value': {'requests': 445, 'reserved_bytes': int(1.85 * 1024**3)}, 'signature': 'ab' * 64}))
    found2 = ops_alerts.conditions(
        config(), 1000, heartbeat_path=str(beat), usage=usage(10),
        oss_usage_path=str(usage_file), oss_authority_path=str(auth),
    )
    assert set(found2) == {'oss_backup:recovery_headroom'}
    assert 'projected_hold_fen=' in found2['oss_backup:recovery_headroom']

    # Dynamic dump size scaling: 200 MiB dump requires >= 402 MiB headroom
    usage_file.write_text(json.dumps({'value': {'requests': 100, 'reserved_bytes': 2 * 1024**3 - 200 * 1024 * 1024}, 'signature': 'ab' * 64}))
    found3 = ops_alerts.oss_headroom_conditions(
        usage_path=str(usage_file), authority_path=str(auth),
        require_exists=True, expected_dump_bytes=200 * 1024 * 1024,
    )
    assert set(found3) == {'oss_backup:recovery_headroom'}
    assert 'bytes_remaining_mib=' in found3['oss_backup:recovery_headroom']


def test_p1_01_host_paths_match_hk_layout_and_missing_files_alert(tmp_path):
    """P1-1: host paths match /srv/g2c-beta layout and missing host metadata alerts fail-closed instead of {}."""
    assert ORIG_DEADLINES_PATH == '/srv/g2c-beta/deploy/hk/authorization_deadlines.json'
    assert ORIG_ADOPTION_PATH == '/srv/g2c-beta/control/budget/adoption.json'
    assert ORIG_OSS_USAGE_PATH == '/srv/g2c-beta/control/oss-quota/usage.json'
    assert ORIG_OSS_AUTHORITY_PATH == '/srv/g2c-beta/authorizations/oss.json'

    beat = tmp_path / 'beat.json'
    ops_alerts.backup_succeeded(now=1000, path=str(beat))
    missing = str(tmp_path / 'does-not-exist.json')
    found = ops_alerts.conditions(
        config(), 1000, heartbeat_path=str(beat), usage=usage(10),
        deadlines_path=missing, adoption_path=missing, oss_usage_path=missing, oss_authority_path=missing,
    )
    assert {'deadline:config', 'budget_ledger:outflows_rows', 'oss_backup:recovery_headroom'} <= set(found)


def test_p1_02_host_files_manifest_and_m4_budget_archive_unit_match_hk_host(tmp_path):
    """P1-1 / P1-2 / R2-P1-2: host-files.py syncs deadlines + archive wrapper/units; docker --mount omits invalid ',rw' and fails closed on bad common.env."""
    import runpy

    manifest = runpy.run_path(str(ROOT / 'deploy/release-tools/host-files.py'))['MANIFEST']
    assert manifest['backend/usage/cj_usage/authorization_deadlines.json'][0] == '/srv/g2c-beta/deploy/hk/authorization_deadlines.json'
    assert manifest['deploy/hk/m4-budget-archive.sh'][0] == '/srv/g2c-beta/deploy/hk/m4-budget-archive.sh'
    assert manifest['deploy/hk/g2c-m4-budget-archive.service'][0] == '/etc/systemd/system/g2c-m4-budget-archive.service'
    assert manifest['deploy/hk/g2c-m4-budget-archive.timer'][0] == '/etc/systemd/system/g2c-m4-budget-archive.timer'

    unit = (ROOT / 'deploy/hk/g2c-m4-budget-archive.service').read_text()
    assert 'User=g2c-beta' not in unit
    assert 'Requires=docker.service' in unit
    assert 'EnvironmentFile=/srv/g2c-beta/m4-budget-archive.env' in unit
    assert 'ExecStart=/bin/sh /srv/g2c-beta/deploy/hk/m4-budget-archive.sh' in unit

    script_path = ROOT / 'deploy/hk/m4-budget-archive.sh'
    script = script_path.read_text()
    assert '/usr/bin/docker run --rm --pull=never --network=none --read-only --tmpfs /tmp' in script
    assert '--user 10001:10001' in script
    assert '${ROOT}/budget' in script and '${ROOT}/control/budget' in script
    # R2-P1-2: Docker --mount forbids ',rw'; read-write mounts must omit ',rw'.
    assert ',rw' not in script
    assert '--mount "type=bind,src=${BUDGET_DIR},dst=/budget"' in script
    assert '--mount "type=bind,src=${CONTROL_BUDGET_DIR},dst=/control/budget"' in script
    assert '--mount "type=bind,src=${ARCHIVES_PARENT},dst=/budget-archives"' in script
    assert '--mount "type=bind,src=${BUDGET_DIR},dst=/budget,ro"' in script
    done = subprocess.run(['/bin/sh', '-n', str(script_path)],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert done.returncode == 0, done.stderr.decode()

    # R2-P1-2 fail-closed checks on --apply: missing, symlink, or duplicate CJ_M4_LIMITS_JSON common.env exits non-zero before docker.
    archives = tmp_path / 'archives'
    archives.mkdir()
    base_env = {
        'PATH': os.environ.get('PATH', '/usr/bin:/bin'),
        'BUDGET_ARCHIVE_IMAGE': 'g2c-test:immutable',
        'CJ_BUDGET_ARCHIVES_DIR': str(archives),
    }
    missing_res = subprocess.run(
        ['/bin/sh', str(script_path), '--apply'],
        env={**base_env, 'CJ_COMMON_ENV': str(tmp_path / 'missing.env')},
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    assert missing_res.returncode != 0 and b'common.env missing or symlink' in missing_res.stderr

    real_env = tmp_path / 'real.env'
    real_env.write_text('CJ_M4_LIMITS_JSON={}\n')
    sym_env = tmp_path / 'sym.env'
    sym_env.symlink_to(real_env)
    sym_res = subprocess.run(
        ['/bin/sh', str(script_path), '--apply'],
        env={**base_env, 'CJ_COMMON_ENV': str(sym_env)},
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    assert sym_res.returncode != 0 and b'common.env missing or symlink' in sym_res.stderr

    dup_env = tmp_path / 'dup.env'
    dup_env.write_text('CJ_M4_LIMITS_JSON={}\nCJ_M4_LIMITS_JSON={"model_calls":10}\n')
    dup_res = subprocess.run(
        ['/bin/sh', str(script_path), '--apply'],
        env={**base_env, 'CJ_COMMON_ENV': str(dup_env)},
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    assert dup_res.returncode != 0 and b'duplicate CJ_M4_LIMITS_JSON' in dup_res.stderr
