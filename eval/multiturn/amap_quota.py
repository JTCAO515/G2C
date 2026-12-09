"""本机评测的高德调用额度（reminders 590）：评测可以用现网高德 key，但每天合计不超过 100 次，按接口分开记账。

- 所有高德请求都经 `asyncio.open_connection('restapi.amap.com', 443)`（cj_place.https_transport、lio_city），
  这里只在评测进程里、评测运行期间包一层：开连接前按上海日期计数，到上限就拒绝连接（链路按工具不可用处理），
  请求行的路径记进本次运行的分接口账本。不改后端代码。
- 计数存在本机状态文件里（默认 ~/.local/state/g2c-eval/amap-daily.json，可用 CJ_EVAL_AMAP_STATE 换），
  多次运行、多个分片共用同一个日计数；文件只有日期和次数，没有密钥、检索词或原文。
- 打车搜索走滴滴（每天 50 次，留给现网）：滴滴只在香港入口 deploy/hk/taxi_runtime.py 里接上，本地评测链路不装，
  不会调用；测试 test_the_eval_chain_never_wires_the_taxi_search 守着这一点。
"""
import asyncio
import fcntl
import json
import os
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

AMAP_HOST = 'restapi.amap.com'
DAILY_CAP = 100
SHANGHAI = timezone(timedelta(hours=8))


def state_path():
    return Path(os.environ.get('CJ_EVAL_AMAP_STATE') or Path.home() / '.local/state/g2c-eval/amap-daily.json')


class AmapQuota:
    """一次评测运行的高德计数：take() 先占当天额度，占不到返回 False；paths 是本次运行按接口的请求数。"""

    def __init__(self, cap=DAILY_CAP, path=None, now=None):
        self.cap, self.path = cap, Path(path) if path else state_path()
        self.now = now or (lambda: datetime.now(SHANGHAI))
        self.calls, self.refused, self.paths = 0, 0, {}

    def take(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        day = self.now().astimezone(SHANGHAI).date().isoformat()
        with open(self.path, 'a+', encoding='utf-8') as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            handle.seek(0)
            text = handle.read()
            try:
                state = json.loads(text) if text.strip() else {}
            except ValueError:
                raise SystemExit(f'高德日计数文件读不懂：{self.path}；核对后删掉再跑') from None
            used = state.get(day, 0) if isinstance(state.get(day, 0), int) else 0
            if used >= self.cap:
                self.refused += 1
                return False
            state = {day: used + 1}  # 只留当天
            handle.seek(0)
            handle.truncate()
            handle.write(json.dumps(state))
        self.calls += 1
        return True

    def record(self, path):
        self.paths[path] = self.paths.get(path, 0) + 1

    def ledger(self):
        return dict(calls=self.calls, refused=self.refused, by_path=dict(sorted(self.paths.items())), daily_cap=self.cap)


@contextmanager
def metered(quota):
    """评测运行期间给高德连接计数；到上限的连接被拒绝（ConnectionRefusedError），其他主机原样放行。"""
    original = asyncio.open_connection

    async def open_connection(host=None, port=None, *args, **kwargs):
        if host != AMAP_HOST:
            return await original(host, port, *args, **kwargs)
        if not quota.take():
            raise ConnectionRefusedError('eval amap daily cap reached (reminders 590)')
        reader, writer = await original(host, port, *args, **kwargs)
        write = writer.write

        def counted(data):
            line = bytes(data).split(b'\r\n', 1)[0].decode('ascii', 'replace').split(' ')
            if len(line) >= 2 and line[0] in ('GET', 'POST'):
                quota.record(line[1].split('?', 1)[0])  # 只记路径，查询串里有 key 和检索词
            return write(data)
        writer.write = counted
        return reader, writer

    asyncio.open_connection = open_connection
    try:
        yield quota
    finally:
        asyncio.open_connection = original
