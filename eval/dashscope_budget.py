"""本机评测的百炼每日花费上限（总控 1223）：评测密钥和现网密钥在同一个阿里云主账号下，共用余额。

- 按账本里的公开标价估算，每天（上海）合计 ¥30，到了就停：不排队，不重试，不能用参数调高。
- 计数存在本机状态文件里（默认 ~/.local/state/g2c-eval/dashscope-daily.json，可用 CJ_EVAL_DASHSCOPE_STATE
  换），多次运行、多个分片共用；文件只有日期和金额。
- 花钱之后才记账，超出量最多是各进程正在跑的那一轮。
"""
import fcntl
import json
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

DAILY_CAP = Decimal('30')
SHANGHAI = timezone(timedelta(hours=8))


def state_path():
    return Path(os.environ.get('CJ_EVAL_DASHSCOPE_STATE')
                or Path.home() / '.local/state/g2c-eval/dashscope-daily.json')


class DashScopeDay:
    def __init__(self, cap=DAILY_CAP, path=None, now=None):
        self.cap, self.path = Decimal(cap), Path(path) if path else state_path()
        self.now = now or (lambda: datetime.now(SHANGHAI))

    def spent(self):
        return self.add(Decimal('0'))

    def add(self, cny):
        """记一笔并返回今天合计。文件读不懂就停下，不从 0 重计；先写临时文件再原子替换。"""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        day = self.now().astimezone(SHANGHAI).date().isoformat()
        with open(self.path.with_name(self.path.name + '.lock'), 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            total = self._read(day) + Decimal(cny)
            if cny:
                temporary = self.path.with_name(self.path.name + '.tmp')
                with open(temporary, 'w', encoding='utf-8') as handle:
                    handle.write(json.dumps({day: str(total)}))  # 只留当天
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary, self.path)
        return total

    def reached(self):
        """到上限返回停下原因，否则 None。"""
        total = self.spent()
        if total < self.cap:
            return None
        return f'百炼今日费用到上限：已花约 ¥{total:.2f}，每天上限 ¥{self.cap}（总控 1223），明天再跑'

    def check(self):
        """开跑前（读 key 之前）看一眼：已到上限就停。"""
        reason = self.reached()
        if reason:
            raise SystemExit(reason)

    def _read(self, day):
        if not self.path.exists():
            return Decimal('0')
        try:
            state = json.loads(self.path.read_text(encoding='utf-8'))
            totals = {k: Decimal(v) for k, v in state.items() if isinstance(v, str)}
            if len(totals) != len(state) or not all(v.is_finite() and v >= 0 for v in totals.values()):
                raise ValueError
        except (ValueError, AttributeError, TypeError, InvalidOperation):
            raise SystemExit(f'百炼日费用文件读不懂：{self.path}；核对后删掉再跑') from None
        return totals.get(day, Decimal('0'))


class RunGuard:
    """一次运行对日上限的记账：chain 给出时把它新增的百炼花费记进当天，再看是否到上限。评委的钱由评委自己记。"""

    def __init__(self, day, chain=None):
        self.day, self.chain, self._recorded = day, chain, Decimal('0')

    def __call__(self):
        if self.chain is not None:
            total = self.chain.dashscope_spent()
            if total > self._recorded:
                self.day.add(total - self._recorded)
                self._recorded = total
        return self.day.reached()
