"""Administrator views for the external TestFlight cohort."""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from html import escape
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from . import pages
from .store import Session

if TYPE_CHECKING:
    from cj_auth.beta_roster import BetaSnapshot

    from .signin_admin import Account


STATES = {'unbound': '待绑定', 'bound': '已绑定', 'retired': '已退役'}
_TIMEZONE = ZoneInfo('Asia/Shanghai')


UNAVAILABLE = '登录库快照暂不可用。接入快照后显示账号池状态。'
LIVE_UNAVAILABLE = '登录库暂时查不到，请稍后刷新。本次没有显示任何账号。'
METHODS = {'apple': 'Apple', 'google': 'Google', 'email': '邮箱', 'password': '密码'}
LOOKUP_RESULTS = {
    'miss': '没有账号验证过这个邮箱。',
    'invalid': '邮箱格式有误，请检查后重试。',
    'unavailable': '登录库暂时查不到，请稍后重试。',
    'limited': '查询太频繁，请一分钟后再试。',
}
ACTIONS = {'revoke_sessions': '结束全部会话', 'suspend': '停用', 'resume': '恢复'}
APPLIED = {
    'revoke_sessions': '已结束这个账号的全部会话。用户需要重新登录。',
    'suspend': '已停用这个账号，并结束了它的全部会话。恢复之前它不能登录，也不能使用。',
    'resume': '已恢复这个账号。之前的会话仍然无效，用户需要重新登录。',
}
CHANGE_RESULTS = {
    'conflict': '没有改动：这个账号不是已绑定的正式账号，或已经是这个状态。请刷新列表核对。',
    'mismatch': '两次输入的账号 ID 不一致，没有改动。',
    'reason': '请填写原因（1 至 200 字），没有改动。',
    'limited': '操作太频繁，请一分钟后再试。没有改动。',
    'unavailable': '登录库暂时连不上，请稍后重试。是否已改动，以刷新后的列表为准。',
}
EXPIRED = '登录库快照已超过一小时或时间异常，不再显示。请发布人员重新导出后刷新。'


def _time(value: datetime) -> str:
    return value.astimezone(_TIMEZONE).strftime('%Y-%m-%d %H:%M')


def _maybe(value: datetime | None) -> str:
    return '—' if value is None else f'<time>{_time(value)}</time>'


def _methods(account: Account) -> str:
    if not account.methods:
        return '—'
    return '<br>'.join(
        f'{METHODS[method.provider]} · 最近登录 {_maybe(method.last_signin_at)}' for method in account.methods)


def live_roster(accounts: tuple[Account, ...] | None, *, state: str, filter_action: str) -> str:
    """The live pool from the CJ staff admin socket (#1883 P2): numbers, states, methods and times; never an email."""
    if accounts is None:
        return f'<div class="panel"><p class="muted">{LIVE_UNAVAILABLE}</p></div>'
    counts = Counter(account.state for account in accounts)
    indicators = ''.join(f'<div><dt>{label}</dt><dd>{counts[key]}</dd></div>' for key, label in STATES.items())
    rows = []
    for account in accounts:
        if state and account.state != state:
            continue
        if account.state == 'retired':
            rows.append(f'<tr><td><code>{escape(account.account)}</code></td><td><span class="operation-status">'
                        f'{STATES["retired"]}</span></td><td>—</td><td>退役于 {_maybe(account.retired_at)}</td>'
                        '<td>—</td><td>—</td></tr>')
            continue
        suspended = '—' if account.suspended_at is None else f'已停用 {_maybe(account.suspended_at)}'
        rows.append(f'<tr><td><code>{escape(account.account)}</code></td>'
                    f'<td><span class="operation-status">{STATES[account.state]}</span></td>'
                    f'<td>{_methods(account)}</td><td>{_maybe(account.bound_at)}</td><td>{suspended}</td>'
                    f'<td>{_maybe(account.sessions_since)}</td></tr>')
    return f'''
          <dl class="beta-metrics" aria-label="账号池状态">{indicators}</dl>
          <div class="panel beta-roster">
            <div class="beta-roster-heading">
              <div><h2 id="beta-roster">账号池</h2><p class="muted">即时查询，北京时间。不显示邮箱。</p></div>
              <form method="get" action="{filter_action}" class="beta-filter">
                <label>绑定状态<select name="state"><option value="">全部</option>{pages.select_options(STATES, state)}</select></label>
                <button class="secondary">筛选</button>
              </form>
            </div>
            <div class="table-panel">
              <table aria-labelledby="beta-roster"><thead><tr><th scope="col">账号 ID</th><th scope="col">绑定状态</th>
              <th scope="col">登录方式</th><th scope="col">绑定时间</th><th scope="col">停用</th>
              <th scope="col">最近强制下线</th></tr></thead>
              <tbody>{''.join(rows) or '<tr><td colspan="6">没有符合条件的账号。</td></tr>'}</tbody></table>
            </div>
          </div>'''


def lookup_panel(session: Session, result: str | None) -> str:
    """Find the account of one email address. The address is not shown back, stored or audited."""
    if result is None:
        message = ''
    elif result in LOOKUP_RESULTS:
        role = 'alert' if result != 'miss' else 'status'
        message = f'<p class="{"muted" if result == "miss" else "error"}" role="{role}">{LOOKUP_RESULTS[result]}</p>'
    else:
        message = f'<p role="status">这个邮箱对应账号 <code>{escape(result)}</code>。</p>'
    return f'''
        <section class="panel beta-lookup" aria-labelledby="beta-lookup">
          <h2 id="beta-lookup">按邮箱查账号</h2>
          {message}<form method="post" action="/admin/beta-users/lookup" autocomplete="off">
            {pages.csrf_field(session.csrf)}
            <label>邮箱<input type="email" name="email" maxlength="254" spellcheck="false" required></label>
            <button type="submit">查询</button>
          </form>
          <p class="muted">只返回账号 ID。邮箱不会保存，也不会写进审计。</p>
        </section>'''


def account_actions_panel(session: Session, change: tuple[str, str] | None) -> str:
    """End sessions, suspend or resume one formal account (CJ migration 0067). The number is typed twice."""
    message = ''
    if change is not None:
        action, outcome = change
        if outcome == 'applied' and action in APPLIED:
            message = f'<p role="status">{APPLIED[action]}</p>'
        elif outcome in CHANGE_RESULTS:
            message = f'<p class="error" role="alert">{CHANGE_RESULTS[outcome]}</p>'
    return f'''
        <section class="panel beta-actions" aria-labelledby="beta-actions">
          <h2 id="beta-actions">账号操作</h2>
          {message}<form method="post" action="/admin/beta-users/account" autocomplete="off">
            {pages.csrf_field(session.csrf)}
            <label>操作<select name="action" required>{pages.select_options(ACTIONS, '')}</select></label>
            <label>账号 ID<input name="account" pattern="[a-z0-9]{{12}}" maxlength="12" spellcheck="false" required></label>
            <label>再输一次账号 ID<input name="confirm" pattern="[a-z0-9]{{12}}" maxlength="12" spellcheck="false" required></label>
            <label>原因<textarea name="reason" rows="2" maxlength="200" required aria-describedby="beta-reason-help"></textarea>
              <small id="beta-reason-help">写操作原因即可，不要填邮箱、姓名等个人信息。原因会长期保留在审计里。</small></label>
            <button type="submit">执行</button>
          </form>
          <ul class="muted">
            <li>结束全部会话：这个账号已登录的设备都要重新登录。</li>
            <li>停用：立即结束全部会话，恢复之前不能登录、不能使用。账号和数据都保留。</li>
            <li>恢复：解除停用。停用前的会话不会恢复，需要重新登录。</li>
            <li>把邮箱从外测名单里去掉，只会挡住还没绑定的新账号，不会停用已经绑定的账号。要停用请用这里。</li>
            <li>每次操作都写入工作台审计和登录库审计，原因会显示在审计页。</li>
          </ul>
        </section>'''


def user_management(
    session: Session, snapshot: BetaSnapshot | None, *, state: str = '', configured: bool,
    expired: bool = False, invalid_batch: bool = False, live: bool = False,
    accounts: tuple[Account, ...] | None = None, lookup: str | None = None,
    change: tuple[str, str] | None = None, status: int | None = None,
    can_lookup: bool = True, can_manage: bool = True,
):
    content = user_management_content(session, snapshot, state=state, configured=configured,
                                      expired=expired, invalid_batch=invalid_batch, live=live, accounts=accounts,
                                      lookup=lookup, change=change, can_lookup=can_lookup, can_manage=can_manage)
    return pages.page('外测用户', content, session=session,
                      status=status if status is not None else 400 if invalid_batch else 200)


def user_management_content(
    session: Session, snapshot: BetaSnapshot | None, *, state: str = '', configured: bool,
    expired: bool = False, invalid_batch: bool = False, workbench_origin: str = '', live: bool = False,
    accounts: tuple[Account, ...] | None = None, lookup: str | None = None,
    change: tuple[str, str] | None = None, can_lookup: bool = True, can_manage: bool = True,
) -> str:
    # Only a snapshot already checked against the reader's clock reaches here (beta_users.read_snapshot).
    # `workbench_origin` set: the read-only fragment for the Vercel shell; every form stays on the workbench page.
    filter_action = '/' if workbench_origin else '/admin/beta-users'
    intake_action = escape('/admin/beta-users/intake', quote=True)
    if live:
        roster = live_roster(accounts, state=state, filter_action=filter_action)
    elif snapshot is None:
        roster = f'<div class="panel"><p class="muted">{EXPIRED if expired else UNAVAILABLE}</p></div>'
    else:
        counts = Counter(user.state for user in snapshot.users)
        indicators = ''.join(
            f'<div><dt>{label}</dt><dd>{counts[key]}</dd></div>' for key, label in STATES.items()
        )
        rows = ''.join(
            f'<tr><td><code>{escape(user.subject)}</code></td>'
            f'<td><span class="operation-status">{STATES[user.state]}</span></td></tr>'
            for user in snapshot.users if not state or user.state == state
        )
        roster = f'''
          <dl class="beta-metrics" aria-label="账号池状态">{indicators}</dl>
          <div class="panel beta-roster">
            <div class="beta-roster-heading">
              <div><h2 id="beta-roster">账号池</h2><p class="muted">快照更新于 <time>{_time(snapshot.captured_at)}</time> 北京时间，一小时后失效</p></div>
              <form method="get" action="{filter_action}" class="beta-filter">
                <label>绑定状态<select name="state"><option value="">全部</option>{pages.select_options(STATES, state)}</select></label>
                <button class="secondary">筛选</button>
              </form>
            </div>
            <div class="table-panel">
              <table aria-labelledby="beta-roster"><thead><tr><th scope="col">账号 ID</th><th scope="col">绑定状态</th></tr></thead>
              <tbody>{rows or '<tr><td colspan="2">没有符合条件的账号。</td></tr>'}</tbody></table>
            </div>
          </div>'''
    error = '<p class="error" role="alert">请检查邮箱格式，每批填写 1 至 50 个邮箱。</p>' if invalid_batch else ''
    if workbench_origin:
        page_link = escape(workbench_origin + '/admin/beta-users', quote=True)
        intake = (f'<p class="muted">本页只读。录入名单、按邮箱查账号和账号操作请在 '
                  f'<a href="{page_link}" target="_top" rel="noopener">工作台的外测用户页</a> 完成。</p>')
    elif not can_manage:
        intake = '<p class="muted">当前角色仅可查看账号池或按邮箱查询 ID，不可导出名单或执行账号变更。</p>'
    elif configured:
        intake = f'''
          {error}<form method="post" action="{intake_action}" autocomplete="off">
            {pages.csrf_field(session.csrf)}
            <label>测试者邮箱
              <textarea name="emails" rows="7" maxlength="6144" spellcheck="false" required
                        aria-describedby="beta-email-help"></textarea>
              <small id="beta-email-help">一行一个，每批最多 50 个。</small>
            </label>
            <button type="submit">下载待应用名单</button>
          </form>
          <p class="muted beta-intake-note">名单文件含邮箱。由授权发布人员核对容量并应用后，测试者才获得正式登录资格。</p>
        '''
    else:
        intake = '<p class="muted">接入外测名单配置后可录入邮箱。</p>'
    lookup_section = ''
    if live and not workbench_origin:
        if can_lookup:
            lookup_section += lookup_panel(session, lookup)
        if can_manage:
            lookup_section += account_actions_panel(session, change)
    return f'''
      <section class="beta-heading">
        <h1>外测用户</h1>
        <p class="muted">核对 Go2China 账号池状态，为下一批 TestFlight 测试者准备准入名单。</p>
      </section>
      <div class="beta-layout">
        <section class="beta-main" aria-label="Go2China 账号状态">{roster}{lookup_section}</section>
        <section class="panel beta-intake" aria-labelledby="beta-enrollment">
          <h2 id="beta-enrollment">录入外测名单</h2>
          {intake}
        </section>
      </div>
    '''
