"""读现网百炼密钥的三个脚本必须显式 --prod（reminders 382）；没加时连密钥都不读就退出。

2026-12-09 本机评测与现网共用一把百炼密钥，评测把账号用到欠费，现网跟着停了。
"""
import os
from pathlib import Path
import sys
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[2]


def no_credential(*_, **__):
    raise AssertionError('must not load the production credential without --prod')


def test_provider_smoke_needs_prod_even_with_an_environment_key():
    import provider_smoke
    with patch.dict(os.environ, {'CJ_MODEL_API_KEY': 'synthetic'}), \
            patch.object(provider_smoke.subprocess, 'run', side_effect=no_credential), \
            patch.object(provider_smoke, 'DashScopeProvider', side_effect=no_credential), \
            pytest.raises(SystemExit) as stopped:
        provider_smoke.main([])
    assert '--prod' in str(stopped.value.code)


def test_provider_smoke_needs_prod_before_the_keychain_fallback():
    import provider_smoke
    env = {k: v for k, v in os.environ.items() if k != 'CJ_MODEL_API_KEY'}
    with patch.dict(os.environ, env, clear=True), patch.object(provider_smoke.sys, 'platform', 'darwin'), \
            patch.object(provider_smoke.subprocess, 'run', side_effect=no_credential), \
            patch.object(provider_smoke, 'DashScopeProvider', side_effect=no_credential), \
            pytest.raises(SystemExit) as stopped:
        provider_smoke.main([])
    assert '--prod' in str(stopped.value.code)


def test_real_services_acceptance_needs_prod_except_inspect():
    with patch.dict(os.environ, {'CJ_ENV': 'local'}):
        import real_services_acceptance as subject
    for command in ('run', 'verify-native', 'resume-setup'):
        with patch.object(sys, 'argv', ['real_services_acceptance.py', command]), \
                patch.object(subject, 'keychain', side_effect=no_credential), \
                patch.object(subject, 'run_batch', side_effect=no_credential), \
                pytest.raises(SystemExit) as stopped:
            subject.main()
        assert stopped.value.code == 2


def test_provider_m4_needs_prod_before_reading_the_keychain():
    pytest.importorskip('agentscope')
    import provider_m4 as subject
    with patch.object(sys, 'argv', ['provider_m4.py', '--region', 'beijing', '--case', 'zh-answer']), \
            patch.object(subject, 'Journal', lambda root: type('J', (), {'inspect': lambda self: []})()), \
            patch.object(subject.subprocess, 'run', side_effect=no_credential), \
            pytest.raises(SystemExit) as stopped:
        subject.main()
    assert stopped.value.code == 2


def test_provider_m4_checks_prod_before_it_reads_the_keychain():
    # CI 没装 agentscope，上一项会跳过；这里按源码顺序守住：--prod 检查在读钥匙串之前
    text = (ROOT / 'scripts' / 'provider_m4.py').read_text()
    main = text[text.index('def main('):]
    assert main.index('if not args.prod') < main.index("'find-generic-password'")


def test_real_services_acceptance_needs_the_amap_approval_too():
    # #2928：除 inspect 外的命令都调高德（香港现网那把 key），只加 --prod 不够，还要 --allow-live-amap
    with patch.dict(os.environ, {'CJ_ENV': 'local'}):
        import real_services_acceptance as subject
    for command in ('run', 'verify-native', 'verify-route'):
        with patch.object(sys, 'argv', ['real_services_acceptance.py', command, '--prod']), \
                patch.object(subject, 'keychain', side_effect=no_credential), \
                patch.object(subject, 'run_batch', side_effect=no_credential), \
                pytest.raises(SystemExit) as stopped:
            subject.main()
        assert stopped.value.code == 2
    text = (ROOT / 'scripts' / 'real_services_acceptance.py').read_text()
    assert "live_amap_key(keychain)" in text and "keychain('g2c-amap-web-key')" not in text


def test_real_services_acceptance_checks_the_amap_count_before_any_batch_state(tmp_path):
    # #2941 审查：额度已满时，要在写 INTENT、读现网百炼 key 之前停，否则这个批次被永久占掉
    import json
    from datetime import datetime, timedelta, timezone
    with patch.dict(os.environ, {'CJ_ENV': 'local'}):
        import real_services_acceptance as subject
    state = tmp_path / 'amap-daily.json'
    state.write_text(json.dumps({datetime.now(timezone(timedelta(hours=8))).date().isoformat(): 100}))
    with patch.dict(os.environ, {'CJ_EVAL_AMAP_STATE': str(state)}), \
            patch.object(sys, 'argv', ['real_services_acceptance.py', 'verify-route', '--prod', '--allow-live-amap', 'r']), \
            patch.object(subject, 'keychain', side_effect=no_credential), \
            patch.object(subject, 'run_batch', side_effect=no_credential), \
            pytest.raises(SystemExit, match='用满'):
        subject.main()
    os.environ.pop('CJ_EVAL_ALLOW_LIVE_AMAP', None)
