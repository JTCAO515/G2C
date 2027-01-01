"""WP-05 regression tests for RT-02, RT-22 (backend `de`), EX-03, and RT-27 (worker warmup & heartbeat)."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from cj_api import i18n_locales
from cj_message.demo_dialogue import DialogueMessage, LIO_VERSION_V2
from deploy.hk import configuration, entrypoint, hot_switch_agent, hot_switches

ROOT = Path(__file__).resolve().parents[2]
RUNBOOK = ROOT / 'docs' / 'ops' / 'hk-kb-harness-rollout.md'

KB_HARNESS_SWITCHES = {
    'CJ_LIO_DOMAIN_KB_ENABLED': 'off',
    'CJ_LIO_HARNESS_KB_TOOLS': '0',
    'CJ_LIO_HARNESS_KB_VERIFY': '0',
    'CJ_LIO_HARNESS_TIERED_QWEN': '0',
}
ALL_8_LOCALES = 'zh,en,fr,ja,ru,es,ko,de'


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    hot_switches._APPLIED.clear()
    keys = (
        set(KB_HARNESS_SWITCHES)
        | {'CJ_LIO_HARNESS', 'CJ_LIO_HARNESS_SUBJECTS_JSON', 'CJ_DASHSCOPE_REGION',
           'CJ_DASHSCOPE_MODEL', 'CJ_I18N_7LANG', 'CJ_I18N_ENABLED_LOCALES'}
    )
    for key in keys:
        monkeypatch.delenv(key, raising=False)
    yield
    hot_switches._APPLIED.clear()


def _write_switches(tmp_path: Path, lines: list[str], mode: int = 0o600) -> Path:
    path = tmp_path / 'switches.env'
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    path.chmod(mode)
    return path


def _load_secret_role(tmp_path: Path, role: str, extra: str = '', environ: dict | None = None):
    path = tmp_path / f'{role}.env'
    base = ''.join(f'{name}=fixture-only\n' for name in sorted(configuration.SECRET_FILES[role][role]))
    path.write_text(base + extra, encoding='utf-8')
    path.chmod(0o600)
    with patch.dict(os.environ, environ or {}, clear=True):
        configuration.load_secret_environment(role, root=tmp_path)
        return dict(os.environ)


# ---------------------------------------------------------------------------
# RT-02 & EX-03: CJ_LIO_DOMAIN_KB_ENABLED registration, killable switches,
# and dual-role Stage 0/A/B/C/Rollback verification
# ---------------------------------------------------------------------------

def test_rt02_domain_kb_switch_registered_with_single_home():
    key = 'CJ_LIO_DOMAIN_KB_ENABLED'
    assert key in configuration.LIO_SWITCHES
    assert key in hot_switches.HOT['api']
    assert key in hot_switches.HOT['worker']
    assert key in hot_switches.KNOWN
    assert key in hot_switches._OFF_ON_KEYS
    assert key not in configuration.COMMON_ENV_NAMES
    assert key not in configuration.PERF_SWITCHES_API | configuration.PERF_SWITCHES_WORKER
    assert key not in hot_switches.STRUCTURAL
    assert hot_switches.valid_value(key, 'on') is True
    assert hot_switches.valid_value(key, 'off') is True
    for bad in ('1', '0', 'true', 'false', 'yes', 'ON', ''):
        assert hot_switches.valid_value(key, bad) is False


@pytest.mark.parametrize('role', ('api', 'worker'))
def test_rt02_secret_loader_accepts_domain_kb_and_refuses_container_env(tmp_path, role):
    loaded = _load_secret_role(tmp_path, role, extra='CJ_LIO_DOMAIN_KB_ENABLED=on\n')
    assert loaded['CJ_LIO_DOMAIN_KB_ENABLED'] == 'on'
    with pytest.raises(ValueError, match='persistent_container_secret_environment_refused'):
        _load_secret_role(tmp_path, role, environ={'CJ_LIO_DOMAIN_KB_ENABLED': 'on'})


def test_ex03_all_four_kb_switches_in_killable_allowlist_and_killable_via_agent(tmp_path):
    for key, expected_safe_val in KB_HARNESS_SWITCHES.items():
        assert key in hot_switch_agent.DEFAULT_KILLABLE_SWITCHES
        assert key not in hot_switch_agent.SAFETY_PROTECTED_SWITCHES
        assert hot_switch_agent.safe_kill_value(key) == expected_safe_val

    sw_path = _write_switches(tmp_path, [
        'CJ_LIO_HARNESS=1',
        'CJ_LIO_DOMAIN_KB_ENABLED=on',
        'CJ_LIO_HARNESS_KB_TOOLS=1',
        'CJ_LIO_HARNESS_KB_VERIFY=1',
        'CJ_LIO_HARNESS_TIERED_QWEN=1',
    ])
    agent = hot_switch_agent.HotSwitchAgent(sw_path, audit_log=tmp_path / 'audit.jsonl')
    for key, expected_safe_val in KB_HARNESS_SWITCHES.items():
        res = agent.kill_switch(staff='ops', key=key, reason='rt02 emergency drill', send_sighup=False)
        assert res['verified'] is True
        assert res['value'] == expected_safe_val
    assert hot_switches.read('api', sw_path)['CJ_LIO_DOMAIN_KB_ENABLED'] == 'off'
    worker_vals = hot_switches.read('worker', sw_path)
    for key, expected_safe_val in KB_HARNESS_SWITCHES.items():
        assert worker_vals[key] == expected_safe_val


@pytest.mark.parametrize('stage_name,stage_values', [
    ('stage0', {
        'CJ_LIO_DOMAIN_KB_ENABLED': 'off',
        'CJ_LIO_HARNESS_KB_TOOLS': '0',
        'CJ_LIO_HARNESS_KB_VERIFY': '0',
        'CJ_LIO_HARNESS_TIERED_QWEN': '0',
    }),
    ('stageA', {
        'CJ_LIO_DOMAIN_KB_ENABLED': 'on',
        'CJ_LIO_HARNESS_KB_TOOLS': '0',
        'CJ_LIO_HARNESS_KB_VERIFY': '0',
        'CJ_LIO_HARNESS_TIERED_QWEN': '0',
    }),
    ('stageB', {
        'CJ_LIO_DOMAIN_KB_ENABLED': 'on',
        'CJ_LIO_HARNESS_KB_TOOLS': '1',
        'CJ_LIO_HARNESS_KB_VERIFY': '1',
        'CJ_LIO_HARNESS_TIERED_QWEN': '0',
    }),
    ('stageC', {
        'CJ_LIO_DOMAIN_KB_ENABLED': 'on',
        'CJ_LIO_HARNESS_KB_TOOLS': '1',
        'CJ_LIO_HARNESS_KB_VERIFY': '1',
        'CJ_LIO_HARNESS_TIERED_QWEN': '1',
    }),
    ('rollback_c_only', {
        'CJ_LIO_DOMAIN_KB_ENABLED': 'on',
        'CJ_LIO_HARNESS_KB_TOOLS': '1',
        'CJ_LIO_HARNESS_KB_VERIFY': '1',
        'CJ_LIO_HARNESS_TIERED_QWEN': '0',
    }),
    ('rollback_full_stage0', {
        'CJ_LIO_DOMAIN_KB_ENABLED': 'off',
        'CJ_LIO_HARNESS_KB_TOOLS': '0',
        'CJ_LIO_HARNESS_KB_VERIFY': '0',
        'CJ_LIO_HARNESS_TIERED_QWEN': '0',
    }),
])
def test_rt02_dual_role_check_and_apply_across_all_rollout_stages(tmp_path, stage_name, stage_values):
    base_lines = [
        '# Beijing production default (JT Option B); ap-southeast-1 stays compatible',
        'CJ_DASHSCOPE_REGION=cn-beijing',
        'CJ_DASHSCOPE_MODEL=qwen4-35b-a3b',
        'CJ_I18N_7LANG=on',
        f'CJ_I18N_ENABLED_LOCALES={ALL_8_LOCALES}',
        'CJ_LIO_HARNESS=1',
        'CJ_LIO_HARNESS_SUBJECTS_JSON=all',
        *(f'{k}={v}' for k, v in stage_values.items()),
    ]
    path = _write_switches(tmp_path, base_lines)

    api_env = {}
    worker_env = {}
    api_checked = hot_switches.check('api', path, api_env)
    worker_checked = hot_switches.check('worker', path, worker_env)
    for key, val in stage_values.items():
        assert api_checked[key] == val, f'{stage_name} api mismatch on {key}'
        assert worker_checked[key] == val, f'{stage_name} worker mismatch on {key}'
    assert 'CJ_DASHSCOPE_REGION' not in api_checked
    assert worker_checked['CJ_DASHSCOPE_REGION'] == 'cn-beijing'
    assert api_checked['CJ_I18N_ENABLED_LOCALES'] == ALL_8_LOCALES
    assert worker_checked['CJ_I18N_ENABLED_LOCALES'] == ALL_8_LOCALES

    # Applying on worker updates environ cleanly and can transition back to stage0.
    applied = hot_switches.apply('worker', path, worker_env)
    for key, val in stage_values.items():
        assert applied[key] == val and worker_env[key] == val


def test_rt02_dashscope_region_accepts_cn_beijing_default_and_ap_southeast_1_extension(tmp_path):
    for region in ('cn-beijing', 'ap-southeast-1'):
        path = _write_switches(tmp_path, [f'CJ_DASHSCOPE_REGION={region}'])
        assert 'CJ_DASHSCOPE_REGION' not in hot_switches.check('api', path, {})
        assert hot_switches.check('worker', path, {})['CJ_DASHSCOPE_REGION'] == region


def test_rt02_negative_controls_duplicate_keys_invalid_values_and_single_home(tmp_path):
    dup_path = _write_switches(tmp_path, [
        'CJ_LIO_DOMAIN_KB_ENABLED=on',
        'CJ_LIO_DOMAIN_KB_ENABLED=off',
    ])
    for role in ('api', 'worker'):
        with pytest.raises(ValueError, match='explicit_hot_switch_lines_required'):
            hot_switches.check(role, dup_path, {})

    bad_val_path = _write_switches(tmp_path, ['CJ_LIO_DOMAIN_KB_ENABLED=1'])
    for role in ('api', 'worker'):
        with pytest.raises(ValueError, match='^invalid_hot_switch_value:CJ_LIO_DOMAIN_KB_ENABLED$'):
            hot_switches.check(role, bad_val_path, {})

    ok_path = _write_switches(tmp_path, ['CJ_LIO_DOMAIN_KB_ENABLED=on'])
    for role in ('api', 'worker'):
        with pytest.raises(ValueError, match='hot_switch_also_set_outside_switches_file'):
            hot_switches.check(role, ok_path, {'CJ_LIO_DOMAIN_KB_ENABLED': 'off'})


# ---------------------------------------------------------------------------
# RT-22: Backend 8-locale German (`de`) alignment
# ---------------------------------------------------------------------------

def test_rt22_hot_switches_locales_match_supported_locales_including_de(tmp_path):
    assert hot_switches._LOCALES == frozenset(i18n_locales.SUPPORTED_LOCALES)
    assert 'de' in hot_switches._LOCALES

    path = _write_switches(tmp_path, [
        'CJ_I18N_7LANG=on',
        f'CJ_I18N_ENABLED_LOCALES={ALL_8_LOCALES}',
    ])
    for role in ('api', 'worker'):
        hot_switches._APPLIED.clear()
        os.environ.pop('CJ_I18N_7LANG', None)
        os.environ.pop('CJ_I18N_ENABLED_LOCALES', None)
        applied = hot_switches.apply(role, path)
        assert applied['CJ_I18N_ENABLED_LOCALES'] == ALL_8_LOCALES
        assert i18n_locales.enabled_locales() == i18n_locales.SUPPORTED_LOCALES
        assert 'de' in i18n_locales.enabled_locales()

        # Verify DialogueMessage.parse accepts 'de' under LIO-message.2 once applied.
        raw = json.dumps({
            'version': LIO_VERSION_V2,
            'message_id': f'msg-de-{role}',
            'text': '12306?',
            'locale': 'de',
        }).encode('utf-8')
        parsed = DialogueMessage.parse(raw, version=LIO_VERSION_V2)
        assert parsed.locale == 'de'

    # Negative controls: unsupported locales remain rejected fail-closed.
    for bad in ('zh,en,de,xx', 'zh,pt', 'zh,,de'):
        bad_path = _write_switches(tmp_path, [f'CJ_I18N_ENABLED_LOCALES={bad}'])
        for role in ('api', 'worker'):
            with pytest.raises(ValueError, match='^invalid_hot_switch_value:CJ_I18N_ENABLED_LOCALES$'):
                hot_switches.read(role, bad_path)


# ---------------------------------------------------------------------------
# EX-03 + JT Final Decision (Option B): HK Rollout Runbook invariants
# ---------------------------------------------------------------------------

def test_ex03_runbook_uses_real_container_names_atomic_replace_and_beijing_baseline():
    text = RUNBOOK.read_text(encoding='utf-8')
    assert 'g2c-beta-worker-1' in text
    assert 'g2c-beta-api-1' in text
    # Wrong container name `g2c-worker` must never appear anywhere in the runbook.
    assert re.search(r'\bg2c-worker\b', text) is None
    # No executable `sed -i` commands (only atomic mktemp + mv inside fail-fast subshells).
    assert 'sudo sed -i' not in text
    assert 'mktemp' in text and 'mv -f' in text
    assert text.count('set -euo pipefail') >= 2
    # P0-1 guard: root:root switches.env MUST be chmod 0644 (never chmod 0600) so UID 10001 containers can read it.
    assert 'chmod 0644' in text
    assert 'chmod 0600' not in text
    # Dual-role hot_switches.check pre-flight and live post-HUP verification mandatory on both containers.
    assert "docker exec g2c-beta-api-1 python -B -c \"from deploy.hk import hot_switches; hot_switches.check('api'" in text
    assert "docker exec g2c-beta-worker-1 python -B -c \"from deploy.hk import hot_switches; hot_switches.check('worker'" in text
    assert "docker exec g2c-beta-worker-1 python -B -c \"from deploy.hk import hot_switches; hot_switches.check('worker')\"" in text
    # Prerequisite CJ_LIO_HARNESS=1 and OOM-once-stop rule documented.
    assert 'CJ_LIO_HARNESS=1' in text
    assert 'OOM-Once-Stop' in text or 'OOMKill' in text
    # JT Final Decision Option B: Beijing cn-beijing default, ap-southeast-1 compatible, TIERED_QWEN=0.
    assert 'CJ_DASHSCOPE_REGION=cn-beijing' in text
    assert 'dashscope.aliyuncs.com' in text
    assert 'ap-southeast-1' in text
    assert 'CJ_LIO_HARNESS_TIERED_QWEN=0' in text


# ---------------------------------------------------------------------------
# RT-27 (Worker side): Startup KB warmup + 15s heartbeat protection
# ---------------------------------------------------------------------------

def test_rt27_worker_kb_warmup_needed_predicate():
    assert entrypoint._worker_kb_warmup_needed({}) is False
    assert entrypoint._worker_kb_warmup_needed({'CJ_LIO_DOMAIN_KB_ENABLED': 'off'}) is False
    assert entrypoint._worker_kb_warmup_needed({'CJ_LIO_HARNESS_KB_TOOLS': '0'}) is False
    assert entrypoint._worker_kb_warmup_needed({'CJ_LIO_DOMAIN_KB_ENABLED': 'on'}) is True
    assert entrypoint._worker_kb_warmup_needed({'CJ_LIO_HARNESS_KB_TOOLS': '1'}) is True
    assert entrypoint._worker_kb_warmup_needed({'CJ_LIO_HARNESS_KB_VERIFY': '1'}) is True


def test_rt27_worker_loop_prewarms_kb_once_before_run_once_under_heartbeat(tmp_path, monkeypatch, capsys):
    from cj_api import rejected_intake_capture

    class StopAfterTwoPasses(Exception):
        pass

    class DummySink:
        def __init__(self, *a):
            pass

        def prune(self):
            pass

    @contextmanager
    def dummy_ctx(*a):
        yield

    events = []
    heartbeat_file = tmp_path / 'worker.json'

    def fake_warmup():
        # Verify heartbeat file is actively being refreshed by worker_pulse during warmup.
        deadline = time.monotonic() + 2.0
        while not heartbeat_file.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert heartbeat_file.exists(), 'worker_pulse must be active during KB warmup'
        state = json.loads(heartbeat_file.read_bytes())
        assert state['status'] == 'ready'
        events.append('warmup')
        return {'entries': 4698, 'domains': 16, 'corpus_sha16': '0123456789abcdef', 'elapsed_ms': 42}

    pass_count = [0]

    def fake_run_once(*args, **kwargs):
        pass_count[0] += 1
        events.append(f'run_once_{pass_count[0]}')
        return []

    def fake_sleep(_):
        if pass_count[0] >= 2:
            raise StopAfterTwoPasses()

    monkeypatch.setenv('CJ_LIO_DOMAIN_KB_ENABLED', 'on')
    monkeypatch.setenv('CJ_DEPLOY_HEARTBEAT', str(tmp_path))
    monkeypatch.delenv('CJ_WORKER_DELIVERY_NOTIFY', raising=False)
    monkeypatch.delenv('CJ_WORKER_IDLE_BACKOFF_SECONDS', raising=False)
    monkeypatch.setattr(rejected_intake_capture, 'RejectedIntakeSink', DummySink)
    monkeypatch.setattr(rejected_intake_capture, 'use_rejected_intake_sink', dummy_ctx)
    monkeypatch.setattr(entrypoint, '_runtime_gate', lambda *a: None)
    monkeypatch.setattr(entrypoint, 'WORKER_PULSE_INTERVAL_SECONDS', 0.02)
    monkeypatch.setattr(entrypoint.time, 'sleep', fake_sleep)
    monkeypatch.setattr(entrypoint.run_worker, 'run_once', fake_run_once)
    real_warmup = entrypoint._warmup_worker_domain_kb
    monkeypatch.setattr(entrypoint, '_warmup_worker_domain_kb', lambda: real_warmup(warmup_fn=fake_warmup))

    runtime = SimpleNamespace(
        auth='auth', assembly_subjects=frozenset(), demo_subjects=frozenset(),
        assembly_run_credential_subjects=frozenset(), memory_runtime=None,
    )
    with pytest.raises(StopAfterTwoPasses):
        entrypoint._worker_loop(runtime, SimpleNamespace(model='model'), 'tools', SimpleNamespace(), None)

    assert events == ['warmup', 'run_once_1', 'run_once_2']
    err = capsys.readouterr().err
    assert 'WORKER_KB_WARMUP status=ok entries=4698 domains=16 corpus_sha16=0123456789abcdef elapsed_ms=42' in err


def test_rt27_worker_warmup_timeout_and_failure_are_non_fatal(monkeypatch, capsys):
    monkeypatch.setenv('CJ_LIO_DOMAIN_KB_ENABLED', 'on')

    blocker = threading.Event()
    try:
        res_timeout = entrypoint._warmup_worker_domain_kb(
            timeout_seconds=0.05,
            warmup_fn=lambda: (blocker.wait(timeout=2.0), {})[1],
        )
        assert res_timeout == 'timeout'
        assert 'ALERT worker_kb_warmup_timeout' in capsys.readouterr().err
    finally:
        blocker.set()

    def boom():
        raise RuntimeError('corrupt index')

    res_fail = entrypoint._warmup_worker_domain_kb(timeout_seconds=1.0, warmup_fn=boom)
    assert res_fail == 'failed'
    assert 'ALERT worker_kb_warmup_failed error_type=RuntimeError' in capsys.readouterr().err
