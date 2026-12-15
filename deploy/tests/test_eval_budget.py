"""Monthly hard cap for the post-release evaluation (#1761): offline, temporary ledger only."""
from datetime import datetime
import json
import os

import pytest

from deploy.hk import eval_budget, eval_sender
from deploy.hk.eval_budget import SHANGHAI, BudgetRefused
from eval.release_eval.bank import load_bank

DEC = datetime(2026, 12, 16, 10, 0, tzinfo=SHANGHAI)
JAN = datetime(2027, 1, 1, 0, 0, tzinfo=SHANGHAI)
HEADER = '| 日期 | 票 | 内容 | 估算 | 批准 | 实际 |\n'


@pytest.fixture
def env(tmp_path, monkeypatch):
    ledger = tmp_path / 'state' / 'ledger.json'
    monkeypatch.setattr(eval_budget, 'LEDGER', ledger)
    spend = tmp_path / 'spend.md';spend.write_text(HEADER)
    return ledger, spend


def fill(spend, total, now=DEC):
    """Book `total` in runs of at most the per-run cap."""
    left = eval_budget.Decimal(str(total))
    while left > 0:
        part = min(left, eval_budget.PER_RUN_CAP_CNY)
        book(spend, part, now=now)
        left -= part


def book(spend, cny, now=DEC, sha=None):
    if not os.path.lexists(eval_budget.LEDGER) and spend is not None and os.path.exists(spend):
        eval_budget.init(spend_md=spend)
    return eval_budget.reserve(ceiling_cny=cny, cases=2, sends=6, source_sha=sha, spend_md=spend, now=now)


def test_cap_is_200_and_refuses_the_booking_that_would_pass_it(env):
    ledger, spend = env
    assert eval_budget.MONTHLY_CAP_CNY == 200
    fill(spend, 200)
    with pytest.raises(BudgetRefused, match='每月上限 ¥200'):book(spend, '0.01')
    value = json.loads(ledger.read_text())
    assert [e['reserved_cny'] for e in value['entries']] == ['20.0000'] * 10
    assert len(spend.read_text().splitlines()) == 11  # header + ten bookings, nothing for the refusal


def test_month_is_shanghai_and_a_new_month_starts_from_zero(env):
    _, spend = env
    fill(spend, 200, now=datetime(2026, 12, 31, 15, 59, tzinfo=eval_budget.timezone.utc))  # 23:59 +08
    with pytest.raises(BudgetRefused):book(spend, 1, now=DEC)
    assert book(spend, 1, now=datetime(2026, 12, 31, 16, 0, tzinfo=eval_budget.timezone.utc))['month'] == '2027-01'


def test_settlement_replaces_the_reservation_once_and_unsettled_runs_count_at_reservation(env):
    ledger, spend = env
    first = book(spend, 20)['entry']['run_id'];fill(spend, 180)
    with pytest.raises(BudgetRefused):book(spend, 1)
    done = eval_budget.settle(run_id=first, actual_cny='4.3', evidence='hk-cj_usage:2026-12-16T03:00Z',
                              spend_md=spend, now=DEC)
    assert done['month_total_cny'] == '184.3000'
    with pytest.raises(BudgetRefused, match='已实结'):
        eval_budget.settle(run_id=first, actual_cny='0', evidence='x', spend_md=spend, now=DEC)
    with pytest.raises(BudgetRefused, match='没有'):
        eval_budget.settle(run_id='rev-20261216-000000000000', actual_cny='0', evidence='x', spend_md=spend, now=DEC)
    book(spend, '15.7')
    with pytest.raises(BudgetRefused):book(spend, '0.0001')
    rows = spend.read_text().splitlines()
    assert rows[-2].endswith('| ¥4.3000 |') and '实结' in rows[-2] and first in rows[-2]
    assert eval_budget.status(now=DEC) == dict(month='2026-12', month_total_cny='200.0000', cap_cny='200',
                                               remaining_cny='0.0000', runs=11, unsettled=10)


@pytest.mark.parametrize('bad', ['-1', 'nan', 'inf', '1001', 'abc'])
def test_amounts_must_be_finite_and_bounded(env, bad):
    _, spend = env
    with pytest.raises(BudgetRefused):book(spend, bad)
    rid = book(spend, 1)['entry']['run_id']
    with pytest.raises(BudgetRefused):
        eval_budget.settle(run_id=rid, actual_cny=bad, evidence='x', spend_md=spend, now=DEC)


def test_unreadable_or_shared_ledger_stops_and_is_never_reset(env):
    ledger, spend = env
    book(spend, 10)
    good = ledger.read_text()
    ledger.write_text('{"version": "G2C-release-eval-ledger.1", "entries": "x"}');ledger.chmod(0o600)
    with pytest.raises(BudgetRefused, match='读不懂'):book(spend, 1)
    ledger.write_text(good);ledger.chmod(0o644)
    with pytest.raises(BudgetRefused, match='权限'):book(spend, 1)
    ledger.chmod(0o600);ledger.parent.chmod(0o755)
    with pytest.raises(BudgetRefused, match='权限'):book(spend, 1)
    ledger.parent.chmod(0o700)
    assert book(spend, 1)['month_total_cny'] == '11.0000'
    assert oct(ledger.stat().st_mode & 0o777) == '0o600'


def test_spend_table_is_required_and_must_exist(env, tmp_path):
    ledger, _ = env
    with pytest.raises(BudgetRefused, match='--spend-md'):book(None, 1)
    with pytest.raises(BudgetRefused, match='不存在'):book(tmp_path / 'missing.md', 1)
    assert not ledger.exists()


def test_floor_price_and_ceiling(env):
    assert eval_budget.ceiling_for(10, 0.001, 1) == 1  # floor 0.05 × 10 = 0.5 ≤ 1
    with pytest.raises(BudgetRefused, match='至少'):eval_budget.ceiling_for(100, 0.001, 1)
    with pytest.raises(BudgetRefused, match='大于 0'):eval_budget.ceiling_for(0, 0.02, 0)


def _cli(tmp_path, monkeypatch, sent, max_cost='1'):
    session = tmp_path / 'session.json'
    session.write_text(json.dumps(dict(access_token='t', expires_at='2999-01-01T00:00:00Z')));session.chmod(0o600)
    known = load_bank()[0]['id']
    monkeypatch.setattr(eval_sender.HongKongSender, 'send',
                        lambda self, case, turns: sent.append(case['id']) or dict(text='答', first_token_ms=1, total_ms=2, error=None))
    return ['run', '--session-file', str(session), '--cases', known, '--real', '--max-calls', '1',
            '--max-cost-cny', max_cost, '--cost-per-turn-cny', '0.01']


def test_cli_books_before_the_first_call_and_refuses_over_the_cap(env, tmp_path, monkeypatch, capsys):
    ledger, spend = env
    eval_budget.init(spend_md=spend)
    sent = [];args = _cli(tmp_path, monkeypatch, sent)
    with pytest.raises(BudgetRefused, match='--spend-md'):eval_sender.main(args + ['--output', str(tmp_path / 'a.json')])
    assert sent == [] and not (tmp_path / 'a.json').exists()
    assert eval_sender.main(args + ['--output', str(tmp_path / 'b.json'), '--spend-md', str(spend)]) == 0
    lines = [json.loads(line) for line in capsys.readouterr().out.strip().splitlines()]
    assert lines[0]['result'] == 'BUDGET_RESERVED' and lines[0]['reserved_cny'] == '1.0000'
    run = json.loads((tmp_path / 'b.json').read_text())['run']
    assert run['budget_run_id'] == lines[0]['run_id'] and sent == [load_bank()[0]['id']]
    fill(spend, '199', now=datetime.now(SHANGHAI))
    with pytest.raises(BudgetRefused, match='每月上限'):
        eval_sender.main(args + ['--output', str(tmp_path / 'c.json'), '--spend-md', str(spend)])
    assert len(sent) == 1 and not (tmp_path / 'c.json').exists()
    assert eval_sender.main(['settle', '--run-id', lines[0]['run_id'], '--actual-cny', '0.05',
                             '--evidence', 'hk-readback', '--spend-md', str(spend)]) == 0
    assert eval_sender.main(['budget']) == 0
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])['unsettled'] == 10  # the 199 filler bookings stay unsettled


def test_cap_cannot_be_raised_from_the_command_line(env, tmp_path, monkeypatch):
    sent = [];args = _cli(tmp_path, monkeypatch, sent)
    with pytest.raises(SystemExit):
        eval_sender.main(args + ['--output', str(tmp_path / 'x.json'), '--monthly-cap-cny', '1000'])
    assert sent == []


def test_deleted_ledger_stops_runs_and_init_refuses_after_bookings(env, tmp_path):
    ledger, spend = env
    with pytest.raises(BudgetRefused, match='不存在'):
        eval_budget.reserve(ceiling_cny=1, cases=1, sends=1, source_sha=None, spend_md=spend, now=DEC)
    fill(spend, 200)
    ledger.unlink()
    with pytest.raises(BudgetRefused, match='不存在'):
        eval_budget.reserve(ceiling_cny=1, cases=1, sends=1, source_sha=None, spend_md=spend, now=DEC)
    with pytest.raises(BudgetRefused, match='账本丢了'):eval_budget.init(spend_md=spend)
    assert not ledger.exists()
    fresh = tmp_path / 'fresh.md';fresh.write_text(HEADER)
    eval_budget.init(spend_md=fresh)
    with pytest.raises(BudgetRefused, match='已存在'):eval_budget.init(spend_md=fresh)


def test_ledger_path_ignores_home(tmp_path):
    import pwd
    import subprocess
    import sys
    code = 'from deploy.hk import eval_budget; print(eval_budget.LEDGER)'
    out = subprocess.run([sys.executable, '-B', '-c', code], env=dict(os.environ, HOME=str(tmp_path)),
                         capture_output=True, text=True, check=True).stdout.strip()
    assert out.startswith(pwd.getpwuid(os.getuid()).pw_dir + '/') and not out.startswith(str(tmp_path))


def test_over_reservation_is_reported_and_stops_the_month(env):
    _, spend = env
    rid = book(spend, 5)['entry']['run_id']
    done = eval_budget.settle(run_id=rid, actual_cny='7', evidence='hk-usage', spend_md=spend, now=DEC)
    assert done['over_reservation'] is True and '超预占' in spend.read_text().splitlines()[-1]
    with pytest.raises(BudgetRefused, match='本月停跑'):book(spend, 1)
    assert book(spend, 1, now=JAN)['month'] == '2027-01'


def test_evidence_must_be_a_short_hk_label(env):
    _, spend = env
    rid = book(spend, 1)['entry']['run_id']
    for bad in ['usage', 'hk-' + 'a' * 62, 'eyJhbGciOi.x.y', 'hk-a b']:
        with pytest.raises(BudgetRefused, match='hk-'):
            eval_budget.settle(run_id=rid, actual_cny='0.5', evidence=bad, spend_md=spend, now=DEC)


def test_runaway_settlement_is_recorded_and_stops_the_month(env):
    ledger, spend = env
    rid = book(spend, 20)['entry']['run_id']
    with pytest.raises(BudgetRefused, match='花费失控|超过工具上限'):
        eval_budget.settle(run_id=rid, actual_cny='1500', evidence='hk-usage', spend_md=spend, now=DEC)
    entry = json.loads(ledger.read_text())['entries'][0]
    assert entry['actual_cny'] == '1500.0000' and '花费失控' in spend.read_text().splitlines()[-1]
    with pytest.raises(BudgetRefused, match='本月停跑'):book(spend, 1)


def test_clock_behind_the_last_booking_is_refused(env):
    _, spend = env
    book(spend, 1, now=JAN)
    with pytest.raises(BudgetRefused, match='时钟'):book(spend, 1, now=DEC)


def test_symlinked_state_folder_and_secret_like_evidence_are_refused(env, tmp_path):
    ledger, spend = env
    rid = book(spend, 1)['entry']['run_id']
    for bad in ['hk-sk-' + 'a1' * 16, 'hk-' + 'f' * 32, 'hk-eyJabc']:
        with pytest.raises(BudgetRefused, match='hk-'):
            eval_budget.settle(run_id=rid, actual_cny='0.5', evidence=bad, spend_md=spend, now=DEC)
    other = tmp_path / 'other';other.mkdir(mode=0o700)
    moved = tmp_path / 'moved';ledger.parent.rename(moved);ledger.parent.symlink_to(other)
    with pytest.raises(BudgetRefused, match='符号链接'):book(spend, 1)


def test_one_run_books_at_most_20(env, tmp_path, monkeypatch):
    _, spend = env
    assert eval_budget.PER_RUN_CAP_CNY == 20
    with pytest.raises(BudgetRefused, match='单次上限 ¥20'):book(spend, '20.0001')
    assert book(spend, 20)['entry']['reserved_cny'] == '20.0000'
    with pytest.raises(BudgetRefused, match='单次上限 ¥20'):eval_budget.ceiling_for(10, 0.05, 21)
    sent = [];args = _cli(tmp_path, monkeypatch, sent, max_cost='20.5')
    with pytest.raises(BudgetRefused, match='单次上限'):
        eval_sender.main(args + ['--output', str(tmp_path / 'big.json'), '--spend-md', str(spend)])
    assert sent == [] and not (tmp_path / 'big.json').exists()
