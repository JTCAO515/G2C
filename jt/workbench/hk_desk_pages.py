"""Administrator views for the HK controller projection and fixed requests."""

from datetime import UTC, datetime
from html import escape

from fastapi.responses import HTMLResponse

from . import pages
from .hk_desk import ROLES, VARIANTS
from .hk_desk_requests import Desk, REASONS, RequestRecord
from .server_switch_review import State, TARGETS
from .store import Session

PATH = "/admin/hk-release"
STATES = {"on": State.ON, "off": State.OFF, "unknown": State.UNKNOWN, "partial": State.PARTIAL,
          "unsupported": State.UNSUPPORTED, "failed": State.FAILED}
EVIDENCE = {"runtime": "运行实读", "loader": "仅加载器", "none": "未读"}
CONTENT = {"unknown": "未知", "bundled": "随包", "published": "已发布",
           "expired": "内容已过期", "withdrawn": "已撤回"}
TITLES = {"content": "北京内容", "CJ_LIO_NO_TRAILING_QUESTION": "省略可选结尾问句",
          "CJ_LIO_ARRIVAL_BUTTON": "抵达模式按钮", "CJ_LIO_PROMPT_TEMPLATE": "对话提示模板",
          "CJ_LIO_ANSWER_RICH": "丰富回答", "CJ_LIO_TIMELINE_STATUS": "时间线状态"}
SCOPE = {
    "content": "北京地铁图、既有酒店双语短介绍与 Stay 智能排序。保留用户选择。C 为新版本回滚。",
    "CJ_LIO_NO_TRAILING_QUESTION": "Worker · 开启需提示模板生效。由总控核实回答并沿原配置来源回退。",
    "CJ_LIO_ARRIVAL_BUTTON": "Worker · 需已支持抵达模式的 App。由总控核实按钮并沿原配置来源回退。",
}


def timestamp(value: float) -> str:
    return datetime.fromtimestamp(value, UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


def reading(desk: Desk, key: str) -> tuple[State, str]:
    if not desk.status:
        return State.UNKNOWN, desk.problem
    row = desk.status.switches.get(key)
    if not row:
        return State.UNKNOWN, "未读"
    return STATES[row.effective], f"{row.role} · {EVIDENCE[row.evidence]} · {timestamp(desk.status.observed_at)}"


def _label(value: str) -> str:
    if value in VARIANTS:
        return f"{value} · v{VARIANTS.index(value) + 1}"
    return "随包" if value == "bundled" else STATES[value]


def _option(desk: Desk, key: str, session: Session) -> str:
    option = desk.option(key)
    if not option:
        last = next((row for row in reversed(desk.requests) if row.change.key == key), None)
        if last and not last.outcome(desk.status)[1]:
            return f'<p class="muted">{last.outcome(desk.status)[0]}</p>'
        return '<p class="muted">当前无可申请变更</p>'
    before, target = option
    return f"""
      <form method="post" action="{PATH}/preview">
        {pages.csrf_field(session.csrf)}
        <input type="hidden" name="sequence" value="{desk.status.sequence}">
        <input type="hidden" name="key" value="{key}">
        <input type="hidden" name="target" value="{target}">
        <label>申请理由<select name="reason" required>
          <option value="">请选择</option>{pages.select_options(REASONS)}</select></label>
        <button>预览　{_label(before)} → {_label(target)}</button>
      </form>"""


def _record(row: RequestRecord) -> str:
    change = row.change
    return f"""
      <strong>{TITLES[change.key]}　{_label(change.before)} → {_label(change.target)}</strong>
      <div>{escape(row.actor)} · {REASONS[change.reason]} · 快照 {row.sequence} · {timestamp(row.timestamp)}</div>
      <div>申请编号 <code>{escape(row.identifier)}</code></div>
      <div>预览摘要 <code>{row.digest}</code></div>"""


def preview_page(session: Session, draft: RequestRecord) -> HTMLResponse:
    return pages.page("香港 Beta 申请预览", f"""
      <section class="panel switch-detail">
        <h1>香港 Beta 申请预览</h1>
        <p class="notice">仅内部 103 · 提交后由独立审查人核准，总控执行和回读。</p>
        {_record(draft)}
        <p>{SCOPE[draft.change.key]}</p>
        <form method="post" action="{PATH}/requests">
          {pages.csrf_field(session.csrf)}
          <input type="hidden" name="request_id" value="{draft.identifier}">
          <input type="hidden" name="preview_sha256" value="{draft.digest}">
          <button>提交申请</button>　<a href="{PATH}">放弃预览</a>
        </form>
      </section>""", session=session)


def desk_page(session: Session, desk: Desk) -> HTMLResponse:
    status = desk.status
    if status:
        stamp = (f"快照 {status.sequence} · {timestamp(status.observed_at)} 读取，"
                 f"{timestamp(status.expires_at)} 到期")
        content = status.content
        version = CONTENT[content.state]
        if content.variant:
            version += f" · {_label(content.variant)}"
        digest = f"<code>{content.sha256}</code>" if content.sha256 else ""
    else:
        stamp, version, digest = desk.problem, "未知", ""
    cards = []
    readonly = []
    for key in ROLES:
        state, evidence = reading(desk, key)
        title = f'<a href="/admin/server-switches?key={key}#switch-detail">{TITLES[key]}</a>'
        if key in TARGETS:
            cards.append(f"""
              <section class="panel switch-detail">
                <h2>{title}</h2><code>{key}</code>
                <div class="switch-evidence"><strong>实际生效 · {state}</strong><div>{evidence}</div></div>
                <p>{SCOPE[key]}</p>{_option(desk, key, session)}
              </section>""")
        else:
            readonly.append(f'<li>{title} · {state}<div class="muted">{evidence}</div></li>')
    latest = {row.change.key: row.identifier for row in desk.requests}
    entries = []
    for row in reversed(desk.requests):
        result = row.outcome(status)[0] if latest[row.change.key] == row.identifier else "历史申请 · 已有后续申请"
        entries.append(f"<li>{_record(row)}<strong>{result}</strong></li>")
    history = "".join(entries)
    return pages.page("香港 Beta 申请与回执", f"""
      <div class="switch-heading"><h1>香港 Beta 申请与回执</h1><a href="{PATH}">刷新回执</a></div>
      <p class="{'notice' if status else 'error'}">内部 103 · {stamp}</p>
      <p>管理员提交申请，独立审查后由总控执行。实际状态以总控读回为准。</p>
      <div class="switch-pending hk-targets">
        {''.join(cards)}
        <section class="panel switch-detail">
          <h2>北京内容</h2>
          <div class="switch-evidence"><strong>发布 · {version}</strong>
            <div>设备采用 · 未知（仅设备本机可查）</div>{digest}</div>
          <p>{SCOPE['content']}</p>{_option(desk, 'content', session)}
        </section>
      </div>
      <h2>只读展示项</h2><ul class="panel switch-history">{''.join(readonly)}</ul>
      <h2 id="requests">申请记录</h2>
      <ol class="panel switch-history">{history or '<li>暂无申请。</li>'}</ol>
    """, session=session)
