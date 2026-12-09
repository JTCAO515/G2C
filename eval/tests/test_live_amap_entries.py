"""直接读高德 key 的老入口要 --allow-live-amap，并和本机评测共用每天 100 次的计数（#2928）。

eval/real.py（及经它的 smoke、real_worker 子进程）和 scripts/real_services_acceptance.py 以前直接读钥匙串里
香港现网那把高德 key，不经 eval.multiturn 的批准和日计数。测试只用假 key、假连接和临时计数文件，不联网。
"""
import asyncio
import json
import os
from pathlib import Path
import re
import sys
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'eval'))
os.environ.setdefault('CJ_ENV', 'local')
from multiturn import amap_quota  # noqa: E402  与 eval/real.py 同一个模块对象


def no_key(*_, **__):
    raise AssertionError('must not read the AMap key without --allow-live-amap')


@pytest.fixture
def clean(monkeypatch, tmp_path):
    saved = os.environ.pop(amap_quota.APPROVAL_ENV, None)  # monkeypatch.delenv 在变量本来不存在时不记还原
    monkeypatch.setenv('CJ_EVAL_AMAP_STATE', str(tmp_path / 'amap-daily.json'))
    yield tmp_path / 'amap-daily.json'
    amap_quota._reset_process_quota()
    os.environ.pop(amap_quota.APPROVAL_ENV, None)
    if saved is not None:
        os.environ[amap_quota.APPROVAL_ENV] = saved
    assert 'metered' not in asyncio.open_connection.__qualname__  # 卸干净了


def test_without_an_approval_the_key_is_never_read(clean):
    with pytest.raises(SystemExit, match='--allow-live-amap'):
        amap_quota.live_amap_key(no_key)
    assert amap_quota._process_quota is None and not clean.exists()


def test_an_approval_installs_the_shared_daily_count_once(clean, monkeypatch):
    opened = []

    async def fake_open(host=None, port=None, *args, **kwargs):
        opened.append(host)
        return MagicMock(), MagicMock()
    monkeypatch.setattr(asyncio, 'open_connection', fake_open)
    amap_quota.allow_live_amap('reminders 761')
    assert amap_quota.live_amap_key(lambda name: f'synthetic:{name}') == 'synthetic:g2c-amap-web-key'
    first = amap_quota._process_quota
    amap_quota.live_amap_key(lambda name: 'synthetic')
    assert amap_quota._process_quota is first  # 一个进程只装一层
    asyncio.run(asyncio.open_connection(amap_quota.AMAP_HOST, 443))
    asyncio.run(asyncio.open_connection('dashscope.aliyuncs.com', 443))
    assert opened == [amap_quota.AMAP_HOST, 'dashscope.aliyuncs.com']
    assert list(json.loads(clean.read_text()).values()) == [1]  # 只记高德，和 eval.multiturn 同一个文件
    amap_quota._reset_process_quota()
    assert asyncio.open_connection is fake_open


@pytest.mark.parametrize('content', ['', '[]', '{"2026-12-10": -1}', 'not json'])
def test_an_unreadable_count_stops_before_the_key(clean, content):
    clean.write_text(content)
    amap_quota.allow_live_amap('reminders 761')
    with pytest.raises(SystemExit, match='读不懂'):
        amap_quota.live_amap_key(no_key)
    assert clean.read_text() == content


def test_a_used_up_day_stops_before_the_key(clean):
    day = amap_quota.AmapQuota().now().astimezone(amap_quota.SHANGHAI).date().isoformat()
    clean.write_text(json.dumps({day: amap_quota.DAILY_CAP}))
    amap_quota.allow_live_amap('reminders 761')
    with pytest.raises(SystemExit, match='用满'):
        amap_quota.live_amap_key(no_key)


def test_real_create_services_stops_before_reading_any_key(clean, tmp_path):
    import real
    with patch.object(real, 'hk_active', return_value=False), patch.object(real, 'STATE', tmp_path / 'state'), \
            patch.object(real, 'keychain', side_effect=no_key), pytest.raises(SystemExit, match='--allow-live-amap'):
        real.create_real_services(frozenset({'m4-synthetic-test'}))


def test_real_and_smoke_pass_the_approval_to_their_worker_processes(clean, tmp_path):
    import real
    import smoke
    with patch.object(sys, 'argv', ['real.py', '--output', str(tmp_path), '--allow-live-amap', 'reminders 761']), \
            patch.object(real, 'keychain', side_effect=no_key):
        assert real.main() == 0  # 已有输出：只读退出，不读 key
    assert os.environ[amap_quota.APPROVAL_ENV] == 'reminders 761'  # eval/real_worker.py 子进程继承
    os.environ.pop(amap_quota.APPROVAL_ENV)
    with patch.object(sys, 'argv', ['smoke.py', '--output', str(tmp_path), '--allow-live-amap', 'reminders 762']), \
            patch.object(smoke, 'keychain', side_effect=no_key):
        assert smoke.main() == 0
    assert os.environ[amap_quota.APPROVAL_ENV] == 'reminders 762'
    with patch.object(sys, 'argv', ['smoke.py', '--output', str(tmp_path)]):
        assert smoke.main() == 0
    assert amap_quota.APPROVAL_ENV not in os.environ  # 没给参数：shell 里残留的批准不算


def test_the_approval_never_leaks_out_of_these_tests():
    assert amap_quota.APPROVAL_ENV not in os.environ


def test_no_entry_reads_the_amap_key_around_the_count():
    """读高德 key 的地方只有两处：live_amap_key（老入口）和 eval.multiturn 的 LocalChain（自带批准和计数）。"""
    readers = []
    for path in [*ROOT.glob('eval/**/*.py'), *ROOT.glob('scripts/**/*.py')]:
        if '/tests/' in str(path):
            continue
        for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
            if re.search(r"""['"]g2c-amap-web-key['"]""", line) and not line.lstrip().startswith('#'):
                readers.append(f'{path.relative_to(ROOT)}')
    assert sorted(readers) == ['eval/multiturn/amap_quota.py', 'eval/multiturn/local_chain.py']
