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
import atexit
import fcntl
import json
import os
import sys
from contextlib import ExitStack, contextmanager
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
        """占当天一次额度。计数文件读不懂（空、不是对象、次数不是非负整数）就停下，不从 0 重计；写入先写临时文件
        再原子替换，磁盘写满等失败时旧计数还在（#2897 审查）。锁在单独的锁文件上，替换数据文件不影响互斥。"""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        day = self.now().astimezone(SHANGHAI).date().isoformat()
        with open(self.path.with_name(self.path.name + '.lock'), 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            used = self._read(day)
            if used >= self.cap:
                self.refused += 1
                return False
            temporary = self.path.with_name(self.path.name + '.tmp')
            with open(temporary, 'w', encoding='utf-8') as handle:
                handle.write(json.dumps({day: used + 1}))  # 只留当天
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
        self.calls += 1
        return True

    def check(self):
        """开跑前看一眼当天计数：文件读不懂就停（_read 抛 SystemExit），已到上限也停，返回已用次数。"""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        day = self.now().astimezone(SHANGHAI).date().isoformat()
        with open(self.path.with_name(self.path.name + '.lock'), 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            used = self._read(day)
        if used >= self.cap:
            raise SystemExit(f'今天（上海）评测已用满高德 {self.cap} 次，明天再跑')
        return used

    def _read(self, day):
        if not self.path.exists():
            return 0
        try:
            state = json.loads(self.path.read_text(encoding='utf-8'))
        except ValueError:
            state = None
        if (not isinstance(state, dict) or not all(isinstance(k, str) for k in state)
                or not all(type(v) is int and v >= 0 for v in state.values())):
            raise SystemExit(f'高德日计数文件读不懂：{self.path}；核对后删掉再跑')
        return state.get(day, 0)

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


# 直接读高德 key 的老入口（eval/real.py 的 create_real_services，及经它的 smoke、real_worker 子进程；
# scripts/real_services_acceptance.py）走这里，和 eval.multiturn 共用同一个日计数（#2928）。
APPROVAL_ENV = 'CJ_EVAL_ALLOW_LIVE_AMAP'
_process = ExitStack()
_process_quota = None


def allow_live_amap(approval):
    """入口的 --allow-live-amap 写进环境变量，子进程（eval/real_worker.py）继承，同样要批准、同样计数。
    入口没给这个参数时清掉 shell 里残留的同名变量：批准只认这次命令行（#2941 审查）。"""
    if approval:
        os.environ[APPROVAL_ENV] = approval
    else:
        os.environ.pop(APPROVAL_ENV, None)


def require_live_amap():
    """入口在写任何批次状态、读任何 key 之前先过这一关：没有批准、计数文件读不懂、当天已满都停（#2941 审查）。"""
    if not os.environ.get(APPROVAL_ENV):
        raise SystemExit('这个入口要用现网高德 key：须传 --allow-live-amap <批准记录>（#2928，每天合计 100 次）')
    return AmapQuota().check()


def live_amap_key(read_key):
    """没有 --allow-live-amap 批准记录就停，不读 key；有就先查计数文件（读不懂、已满都停），在本进程装上日计数
    （只装一次，进程结束时把本进程用量打到 stderr），再读 key。高德连接经 asyncio.open_connection，装上后各线程的
    事件循环都经过计数。"""
    global _process_quota
    if _process_quota is None:
        require_live_amap()
        quota = AmapQuota()
        _process.enter_context(metered(quota))
        _process_quota = quota
        atexit.register(lambda: print('AMAP_EVAL_USAGE ' + json.dumps(quota.ledger()), file=sys.stderr))
    return read_key('g2c-amap-web-key')


def _reset_process_quota():
    """测试用：卸下本进程的计数。"""
    global _process_quota
    _process.close()
    _process_quota = None
