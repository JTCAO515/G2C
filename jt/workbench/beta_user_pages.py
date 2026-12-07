"""Administrator views for the external TestFlight cohort."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from html import escape
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from . import pages
from .store import Session

if TYPE_CHECKING:
    from cj_auth.beta_roster import BetaSnapshot


STATES = {'unbound': '待绑定', 'bound': '已绑定', 'retired': '已退役'}
PROVIDERS = {'apple': 'Apple', 'google': 'Google', 'email': '邮箱'}
_TIMEZONE = ZoneInfo('Asia/Shanghai')


def _time(value: datetime | None) -> str:
    return '—' if value is None else value.astimezone(_TIMEZONE).strftime('%Y-%m-%d %H:%M')


def user_management(
    session: Session, snapshot: BetaSnapshot | None, *, state: str = '', configured: bool,
    now: datetime, invalid_batch: bool = False,
):
    content = user_management_content(session, snapshot, state=state, configured=configured,
                                      now=now, invalid_batch=invalid_batch)
    return pages.page('外测用户', content, session=session, status=400 if invalid_batch else 200)


def user_management_content(
    session: Session, snapshot: BetaSnapshot | None, *, state: str = '', configured: bool,
    now: datetime, invalid_batch: bool = False, workbench_origin: str = '',
) -> str:
    filter_action = '/' if workbench_origin else '/admin/beta-users'
    intake_action = escape(workbench_origin + '/admin/beta-users/intake', quote=True)
    if snapshot is None:
        roster = '<div class="panel"><p class="muted">登录库快照暂不可用。接入快照后显示真实账号状态。</p></div>'
    else:
        counts = Counter(user.state for user in snapshot.users)
        indicators = ''.join(
            f'<div><dt>{label}</dt><dd>{counts[key]}</dd></div>' for key, label in STATES.items()
        )
        rows = ''.join(
            f'<tr><td><code>{escape(user.subject)}</code></td>'
            f'<td><span class="operation-status">{STATES[user.state]}</span></td>'
            f'<td>{"、".join(PROVIDERS[provider] for provider in user.providers) or "—"}</td>'
            f'<td><time>{_time(user.bound_at)}</time></td><td><time>{_time(user.last_signin_at)}</time></td></tr>'
            for user in snapshot.users if not state or user.state == state
        )
        stale = ' · 已超过一小时，请以更新的快照核对。' if now - snapshot.captured_at > timedelta(hours=1) else ''
        roster = f'''
          <dl class="beta-metrics" aria-label="账号池状态">{indicators}</dl>
          <div class="panel beta-roster">
            <div class="beta-roster-heading">
              <div><h2 id="beta-roster">账号池</h2><p class="muted">快照更新于 <time>{_time(snapshot.captured_at)}</time> 北京时间{stale}</p></div>
              <form method="get" action="{filter_action}" class="beta-filter">
                <label>绑定状态<select name="state"><option value="">全部</option>{pages.select_options(STATES, state)}</select></label>
                <button class="secondary">筛选</button>
              </form>
            </div>
            <div class="table-panel">
              <table aria-labelledby="beta-roster"><thead><tr><th scope="col">账号 ID</th><th scope="col">绑定状态</th>
              <th scope="col">登录方式</th><th scope="col">绑定时间</th><th scope="col">最近登录</th></tr></thead>
              <tbody>{rows or '<tr><td colspan="5">没有符合条件的账号。</td></tr>'}</tbody></table>
            </div>
          </div>'''
    error = '<p class="error" role="alert">请检查邮箱格式，每批填写 1 至 50 个邮箱。</p>' if invalid_batch else ''
    if configured:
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
    return f'''
      <section class="beta-heading">
        <h1>外测用户</h1>
        <p class="muted">核对 Go2China 账号与登录方式，为下一批 TestFlight 测试者准备准入名单。</p>
      </section>
      <div class="beta-layout">
        <section class="beta-main" aria-label="Go2China 账号状态">{roster}</section>
        <section class="panel beta-intake" aria-labelledby="beta-enrollment">
          <h2 id="beta-enrollment">录入外测名单</h2>
          {intake}
        </section>
      </div>
    '''
