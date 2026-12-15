"""Monthly hard cap for the post-release Hong Kong evaluation (#1761).

JT approved the post-release evaluation as always on with a cap of ¥200 per month (12-15, via
the 101 coordination thread). The money is spent on the live Hong Kong model accounts, the same
balance the live Lio answers use (12-09 an evaluation drained it), so the cap is checked before
any question is sent, not only accounted afterwards.

- The month is the calendar month in +08 (Asia/Shanghai).
- One run books at most ¥20 (``PER_RUN_CAP_CNY``).
- Before a real run, ``reserve`` books the run's whole ceiling (``--max-cost-cny``). The run is
  refused when this month's booked total plus that ceiling would pass the cap. A reservation is
  never released by the tool: an aborted or crashed run still counts at its reservation.
- After the run the operator reads the actual cost back from Hong Kong and calls ``settle``. The
  settled amount then replaces the reservation. A run that is never settled keeps counting at
  its reservation.
- The cap is a constant. No argument or environment variable raises it or moves the ledger: the
  ledger path comes from the password database, not ``$HOME``. The ledger is per operator Mac
  and user; run the evaluation only from the one operator account on the one operator Mac.
- A missing ledger stops every real run. ``init`` creates an empty one only when the spend table
  has no evaluation booking at all; otherwise the ledger was lost and the coordination thread
  rebuilds it by hand. Deleting the ledger never gives the month back.
- A settled amount above its reservation is reported as ``OVER_RESERVATION`` and blocks further
  bookings for the rest of that month.
- The ledger lives outside the session and the repository, at ``LEDGER``, 0600 in a 0700 folder.
  It holds run ids, months, amounts, case and send counts, source SHAs and short evidence
  labels: no answers, tokens or account data. A ledger that cannot be read stops every real run;
  it is never reset to zero.
- Every reservation and settlement also appends one row to the coordination spend table
  (``coord/spend.md``, passed as ``--spend-md``). The ledger is authoritative; the table is the
  human record.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_CEILING
import fcntl
import json
import os
from pathlib import Path
import pwd
import re
import stat
import uuid

MONTHLY_CAP_CNY = Decimal('200')
# One run may book at most this much (101 coordination 12-15, from the review): an underestimated
# price then overshoots by a bounded amount before the over-reservation stop takes effect.
PER_RUN_CAP_CNY = Decimal('20')
# Floor for the operator's per-turn estimate. The evaluation line measured about ¥0.016 per turn
# locally and the 12-15 receipted run came to about ¥0.020; the spend table books calls without a
# receipt at ¥0.05. The floor uses that conservative price, so a reservation covers the full Lio
# chain in Hong Kong. A lower --cost-per-turn-cny is raised to this.
MIN_COST_PER_TURN_CNY = Decimal('0.05')
SHANGHAI = timezone(timedelta(hours=8))
LEDGER = Path(pwd.getpwuid(os.getuid()).pw_dir) / '.local/state/g2c-eval/release-eval/monthly-ledger.json'
LEDGER_VERSION = 'G2C-release-eval-ledger.1'
TICKET = '#1761'
APPROVAL = 'JT 12-15 经 101 总控（月 ≤ ¥200）'
RUN_ID = re.compile(r'rev-\d{8}-[0-9a-f]{12}')
EVIDENCE = re.compile(r'hk-[A-Za-z0-9._:/@+-]{1,61}')
SECRET_LIKE = re.compile(r'hk-sk-|[0-9a-fA-F]{32}|eyJ')
BOOKING_MARK = '发版后评测预占 rev-'
SHA = re.compile(r'[0-9a-f]{40}')
MAX_CNY = Decimal('1000')


class BudgetRefused(SystemExit):
    """A real run or settlement that must not happen; the message says why (in Chinese)."""


def _money(value, *, name):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise BudgetRefused(f'拒绝：{name} 不是金额') from None
    if not amount.is_finite() or amount < 0 or amount > MAX_CNY:
        raise BudgetRefused(f'拒绝：{name} 必须在 ¥0 到 ¥{MAX_CNY} 之间')
    return amount.quantize(Decimal('0.0001'), rounding=ROUND_CEILING)


def month_of(now):
    return now.astimezone(SHANGHAI).strftime('%Y-%m')


def ceiling_for(model_turns, cost_per_turn_cny, max_cost_cny):
    """The amount a run reserves: its --max-cost-cny, which must cover the floor-priced plan."""
    ceiling = _money(max_cost_cny, name='--max-cost-cny')
    per_turn = max(_money(cost_per_turn_cny, name='--cost-per-turn-cny'), MIN_COST_PER_TURN_CNY)
    floor_estimate = (Decimal(int(model_turns)) * per_turn).quantize(Decimal('0.0001'), rounding=ROUND_CEILING)
    if floor_estimate > ceiling:
        raise BudgetRefused(f'拒绝真调用：按每轮至少 ¥{MIN_COST_PER_TURN_CNY} 估算 ¥{floor_estimate}，'
                            f'超过 --max-cost-cny {ceiling}')
    if ceiling == 0:
        raise BudgetRefused('拒绝真调用：--max-cost-cny 必须大于 0')
    if ceiling > PER_RUN_CAP_CNY:
        raise BudgetRefused(f'拒绝真调用：--max-cost-cny {ceiling} 超过单次上限 ¥{PER_RUN_CAP_CNY}；拆成几次跑')
    return ceiling


def _empty():
    return dict(version=LEDGER_VERSION, entries=[])


def _check_private(info, what):
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
        raise BudgetRefused(f'评测月度账本{what}权限不对（要求本人所有、不对他人开放）：{LEDGER}；核对后再跑')


def _check_folder(folder):
    info = os.lstat(folder)
    if not stat.S_ISDIR(info.st_mode):
        raise BudgetRefused(f'评测月度账本目录不能是符号链接或文件：{folder}')
    _check_private(info, '目录')


def _read(path):
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        raise BudgetRefused(f'评测月度账本不存在：{path}。第一次用先跑 `eval_sender init --spend-md coord/spend.md`；'
                            '如果以前跑过，账本是丢了，找总控核对花费表后手工重建，不从 0 重计') from None
    except OSError:
        raise BudgetRefused(f'评测月度账本打不开：{path}；核对后再跑') from None
    with os.fdopen(descriptor, 'rb') as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise BudgetRefused(f'评测月度账本不是普通文件：{path}')
        _check_private(info, '文件')
        raw = handle.read(4 * 1024 * 1024 + 1)
    try:
        if len(raw) > 4 * 1024 * 1024:
            raise ValueError
        value = json.loads(raw)
        if type(value) is not dict or set(value) != {'version', 'entries'} or value['version'] != LEDGER_VERSION:
            raise ValueError
        if type(value['entries']) is not list:
            raise ValueError
        seen = set()
        for entry in value['entries']:
            _validate_entry(entry)
            if entry['run_id'] in seen:
                raise ValueError
            seen.add(entry['run_id'])
    except (ValueError, TypeError, KeyError, InvalidOperation):
        raise BudgetRefused(f'评测月度账本读不懂：{path}；不从 0 重计，核对后再跑') from None
    return value


ENTRY_KEYS = {'run_id', 'month', 'reserved_cny', 'actual_cny', 'reserved_at', 'settled_at',
              'source_sha', 'cases', 'sends', 'evidence'}


def _validate_entry(entry):
    if type(entry) is not dict or set(entry) != ENTRY_KEYS:
        raise ValueError
    if not RUN_ID.fullmatch(entry['run_id']) or not re.fullmatch(r'\d{4}-\d{2}', entry['month']):
        raise ValueError
    for key in ('reserved_cny',) + (('actual_cny',) if entry['actual_cny'] is not None else ()):
        if type(entry[key]) is not str:
            raise ValueError
        amount = Decimal(entry[key])
        if not amount.is_finite() or amount < 0:
            raise ValueError
    if (entry['actual_cny'] is None) != (entry['settled_at'] is None) or (entry['actual_cny'] is None) != (entry['evidence'] is None):
        raise ValueError
    if entry['source_sha'] is not None and not SHA.fullmatch(entry['source_sha']):
        raise ValueError
    if type(entry['cases']) is not int or type(entry['sends']) is not int:
        raise ValueError


def _write(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'w', encoding='utf-8') as handle:
        os.fchmod(handle.fileno(), 0o600)
        handle.write(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=1) + '\n')
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


class _Locked:
    def __init__(self, path):
        self.path = Path(path)

    def __enter__(self):
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        _check_folder(self.path.parent)
        lock = self.path.with_name(self.path.name + '.lock')
        self.lock = os.fdopen(os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600), 'w')
        fcntl.flock(self.lock, fcntl.LOCK_EX)
        return _read(self.path)

    def __exit__(self, *exc):
        self.lock.close()
        return False


def init(*, spend_md, ledger=None):
    """Create the empty ledger once; refused when it exists or the spend table shows past bookings."""
    spend_path = _spend_target(spend_md)
    path = Path(ledger or LEDGER)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    _check_folder(path.parent)
    lock = os.open(path.with_name(path.name + '.lock'), os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if os.path.lexists(path):
            raise BudgetRefused(f'拒绝：账本已存在：{path}')
        if BOOKING_MARK in spend_path.read_text(encoding='utf-8'):
            raise BudgetRefused('拒绝：花费表里已有发版后评测的预占记录，说明账本丢了；找总控核对后手工重建，不从 0 重计')
        _write(path, _empty())
    finally:
        os.close(lock)
    return str(path)


def _over(entry):
    return entry['actual_cny'] is not None and Decimal(entry['actual_cny']) > Decimal(entry['reserved_cny'])


def _effective(entry):
    return Decimal(entry['actual_cny'] if entry['actual_cny'] is not None else entry['reserved_cny'])


def month_total(value, month):
    return sum((_effective(e) for e in value['entries'] if e['month'] == month), Decimal('0'))


def _spend_target(path):
    """The spend table must already exist as a regular file; checked before anything is booked."""
    if path is None:
        raise BudgetRefused('拒绝真调用：必须给 --spend-md（coord/spend.md），每笔预占和实结都要记账')
    path = Path(path)
    try:
        info = os.stat(path, follow_symlinks=False)
    except FileNotFoundError:
        raise BudgetRefused(f'拒绝：花费表不存在：{path}') from None
    if not stat.S_ISREG(info.st_mode) or not os.access(path, os.W_OK):
        raise BudgetRefused(f'拒绝：花费表不是可写的普通文件：{path}')
    return path


def _append_row(path, cells):
    row = '| ' + ' | '.join(str(c).replace('|', '/').replace('\n', ' ') for c in cells) + ' |\n'
    descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW)
    with os.fdopen(descriptor, 'a', encoding='utf-8') as handle:
        if os.fstat(handle.fileno()).st_size:
            with open(path, 'rb') as reader:
                reader.seek(-1, os.SEEK_END)
                if reader.read(1) != b'\n':
                    handle.write('\n')
        handle.write(row)
        handle.flush()
        os.fsync(handle.fileno())


def reserve(*, ceiling_cny, cases, sends, source_sha, spend_md, now=None, ledger=None):
    """Book a run's ceiling under the monthly cap, or refuse. Returns the new entry and totals."""
    now = now or datetime.now(SHANGHAI)
    ceiling = _money(ceiling_cny, name='预占')
    if ceiling > PER_RUN_CAP_CNY:
        raise BudgetRefused(f'拒绝真调用：预占 ¥{ceiling} 超过单次上限 ¥{PER_RUN_CAP_CNY}；拆成几次跑')
    if source_sha is not None and not SHA.fullmatch(source_sha):
        raise BudgetRefused('拒绝：--source-sha 必须是 40 位小写十六进制')
    spend_path = _spend_target(spend_md)
    month = month_of(now)
    with _Locked(ledger or LEDGER) as value:
        before = month_total(value, month)
        latest = max((datetime.fromisoformat(e['reserved_at']) for e in value['entries']), default=None)
        if latest is not None and now < latest:
            raise BudgetRefused(f'拒绝真调用：系统时间早于账本里最后一笔预占（{latest.isoformat()}），时钟可能被拨过；核对后再跑')
        over = [e['run_id'] for e in value['entries'] if e['month'] == month and _over(e)]
        if over:
            raise BudgetRefused(f'拒绝真调用：{month} 有实结超过预占的运行（{", ".join(over)}），本月停跑，找总控')
        if before + ceiling > MONTHLY_CAP_CNY:
            raise BudgetRefused(f'拒绝真调用：{month} 已记 ¥{before}，本次预占 ¥{ceiling}，'
                                f'会超过每月上限 ¥{MONTHLY_CAP_CNY}（{APPROVAL}）；下月再跑或找总控')
        entry = dict(run_id=f'rev-{now.astimezone(SHANGHAI):%Y%m%d}-{uuid.uuid4().hex[:12]}', month=month,
                     reserved_cny=str(ceiling), actual_cny=None,
                     reserved_at=now.astimezone(SHANGHAI).isoformat(timespec='seconds'), settled_at=None,
                     source_sha=source_sha, cases=int(cases), sends=int(sends), evidence=None)
        value['entries'].append(entry)
        _write(Path(ledger or LEDGER), value)
        after = before + ceiling
    # After the ledger: if the table write fails the run is refused and the booking still counts.
    _append_row(spend_path, [now.astimezone(SHANGHAI).date().isoformat(), TICKET,
                             f'发版后评测预占 {entry["run_id"]}：{cases} 题、{sends} 次发送'
                             + (f'，源 {source_sha[:9]}' if source_sha else '')
                             + f'；{month} 累计 ¥{after}/¥{MONTHLY_CAP_CNY}',
                             f'≤ ¥{ceiling}', APPROVAL, '待实结（未实结按预占计）'])
    return dict(entry=entry, month=month, month_total_cny=str(after), cap_cny=str(MONTHLY_CAP_CNY))


def settle(*, run_id, actual_cny, evidence, spend_md, now=None, ledger=None):
    """Replace a run's reservation with the amount read back from Hong Kong. Once only."""
    now = now or datetime.now(SHANGHAI)
    if type(run_id) is not str or not RUN_ID.fullmatch(run_id):
        raise BudgetRefused('拒绝：run id 格式不对')
    runaway = None
    try:
        actual = _money(actual_cny, name='--actual-cny')
    except BudgetRefused:
        # A finite, non-negative amount above MAX_CNY is a runaway spend: record it (it stops the
        # month as an over-reservation) and then refuse, so the tool stops by itself.
        try:
            runaway = Decimal(str(actual_cny))
        except (InvalidOperation, ValueError, TypeError):
            raise BudgetRefused('拒绝：--actual-cny 不是金额') from None
        if not runaway.is_finite() or runaway < 0 or runaway > Decimal('10000000'):
            raise BudgetRefused('拒绝：--actual-cny 必须是有限的非负金额') from None
        actual = runaway.quantize(Decimal('0.0001'), rounding=ROUND_CEILING)
    spend_path = _spend_target(spend_md)
    with _Locked(ledger or LEDGER) as value:
        matches = [e for e in value['entries'] if e['run_id'] == run_id]
        if not matches:
            raise BudgetRefused(f'拒绝：账本里没有 {run_id}')
        entry = matches[0]
        if entry['actual_cny'] is not None:
            raise BudgetRefused(f'拒绝：{run_id} 已实结 ¥{entry["actual_cny"]}，不能改')
        if type(evidence) is not str or not EVIDENCE.fullmatch(evidence) or SECRET_LIKE.search(evidence):
            raise BudgetRefused('拒绝：--evidence 要写香港读回的短标签：hk- 开头，字母数字和 ._:/@+-，≤64 字；不要贴令牌')
        entry.update(actual_cny=str(actual), settled_at=now.astimezone(SHANGHAI).isoformat(timespec='seconds'),
                     evidence=evidence)
        _write(Path(ledger or LEDGER), value)
        total = month_total(value, entry['month'])
    over = _over(entry)
    _append_row(spend_path, [now.astimezone(SHANGHAI).date().isoformat(), TICKET,
                             ('【花费失控，超出工具上限】' if runaway is not None else '')
                             + ('【超预占，本月停跑】' if over else '') + f'发版后评测实结 {run_id}（预占 ¥{entry["reserved_cny"]}，读回 {evidence}）；'
                             f'{entry["month"]} 累计 ¥{total}/¥{MONTHLY_CAP_CNY}',
                             f'≤ ¥{entry["reserved_cny"]}', APPROVAL, f'¥{actual}'])
    if runaway is not None:
        raise BudgetRefused(f'实结 ¥{actual} 超过工具上限 ¥{MAX_CNY}：已记账，本月停跑；立即报总控和 JT')
    return dict(entry=entry, month=entry['month'], month_total_cny=str(total), cap_cny=str(MONTHLY_CAP_CNY),
                over_reservation=over)


def status(*, now=None, ledger=None):
    now = now or datetime.now(SHANGHAI)
    month = month_of(now)
    with _Locked(ledger or LEDGER) as value:
        entries = [e for e in value['entries'] if e['month'] == month]
        total = month_total(value, month)
    return dict(month=month, month_total_cny=str(total), cap_cny=str(MONTHLY_CAP_CNY),
                remaining_cny=str(max(MONTHLY_CAP_CNY - total, Decimal('0'))),
                runs=len(entries), unsettled=sum(1 for e in entries if e['actual_cny'] is None))
