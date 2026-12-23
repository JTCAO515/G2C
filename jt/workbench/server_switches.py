"""Reviewed metadata only. Runtime configuration never enters the catalogue."""

import csv
from dataclasses import dataclass
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from urllib.parse import urlencode

from fastapi import HTTPException
from fastapi.responses import HTMLResponse
from starlette.datastructures import QueryParams

from . import hk_desk_pages, pages
from .hk_desk_requests import Desk
from .server_switch_review import REASONS, TARGETS, Application, Decision, Receipt, ReviewInbox, State
from .store import Session, Store

PATH = "/admin/server-switches"
REVIEWS = PATH + "/reviews"
PAGE_SIZE = 12


@dataclass(frozen=True)
class Entry:
    key: str
    source: str
    module: str
    environment: str
    purpose: str
    impact: str
    default: str
    dependencies: str
    route: str
    verify: str
    rollback: str
    scope: str
    reference: str

    def matches(self, query: str) -> bool:
        terms = " ".join((self.key, self.impact, self.module, self.purpose, self.dependencies))
        return query.casefold() in terms.casefold()


with Path(__file__).with_suffix(".tsv").open(encoding="utf-8", newline="") as catalogue:
    ENTRIES = tuple(Entry(**row) for row in csv.DictReader(catalogue, delimiter="\t"))

FILTERS = {
    "environment": ("环境", sorted({entry.environment for entry in ENTRIES})),
    "source": ("来源", sorted({entry.source for entry in ENTRIES})),
    "module": ("模块", sorted({entry.module for entry in ENTRIES})),
    "route": ("变更方式", sorted({entry.route for entry in ENTRIES})),
    "status": ("生效状态", list(State)),
}


def _link(filters: dict[str, str], number: int, key: str = "") -> str:
    params = {**filters, "page": str(number), "key": key}
    return PATH + "?" + escape(urlencode({k: v for k, v in params.items() if v}))


def _form(filters: dict[str, str]) -> str:
    controls = []
    for name, (label, values) in FILTERS.items():
        options = pages.select_options({escape(value): escape(value) for value in values}, filters[name])
        controls.append(f'<label>{label}<select name="{name}"><option value="">全部</option>{options}</select></label>')
    return f"""
        <form class="panel switch-filters" method="get" action="{PATH}" aria-label="筛选开关">
          <label>搜索<input type="search" name="q" maxlength="96" placeholder="名称、配置键或依赖"
                    value="{escape(filters['q'])}"></label>
          {''.join(controls)}
          <button>筛选</button><a href="{PATH}">重置</a>
        </form>"""


def _detail(item: Entry, status: str, evidence: str, actions: str) -> str:
    ios = item.source == "iOS"
    facts = [
        ("影响范围", f"{item.environment} · {item.impact}"),
        ("来源", f"{item.source} / {item.module}"),
        ("源码取值与缺省", item.default),
        ("依赖与限制", item.dependencies),
        ("拟议分级" if ios else "变更方式", item.route),
        ("可调范围", item.scope),
        ("验证方法", item.verify),
        ("回退方式", item.rollback),
        ("源码位置", item.reference),
    ]
    fields = "".join(f"<dt>{label}</dt><dd>{escape(value)}</dd>" for label, value in facts if value)
    return f"""
        <section id="switch-detail" class="panel switch-detail" aria-label="开关详情" tabindex="-1">
          <h2>{escape(item.purpose)}</h2>
          <code>{escape(item.key)}</code>
          <div class="switch-evidence"><strong>实际生效 · {escape(status)}</strong>
            <div>最后有效证据　{escape(evidence)}</div></div>
          <dl>{fields}</dl>
          {actions}
        </section>"""


def catalogue_page(session: Session, params: QueryParams, now: float,
                   inbox: ReviewInbox | None, *, applicant: bool, hk: Desk | None = None) -> HTMLResponse:
    filters = {name: params.get(name, "").strip() for name in (*FILTERS, "q")}
    raw_page = params.get("page", "1")
    if (len(params.multi_items()) != len(params) or set(params) - {*filters, "page", "key"}
            or len(filters["q"]) > 96 or not raw_page.isascii() or not raw_page.isdecimal()
            or len(raw_page) > 4 or int(raw_page) < 1
            or any(filters[k] and filters[k] not in values for k, (_, values) in FILTERS.items())):
        raise HTTPException(400, "筛选条件有误。")

    number = int(raw_page)
    receipts, requests = inbox.snapshot() if inbox else ({}, {})
    matches = []
    for item in ENTRIES:
        receipt = receipts.get(item.key)
        status = receipt.current(now) if receipt else State.UNKNOWN
        if hk and item.key in hk_desk_pages.ROLES:
            status, _ = hk_desk_pages.reading(hk, item.key)
        if (item.matches(filters["q"])
                and filters["environment"] in ("", item.environment)
                and filters["module"] in ("", item.module)
                and filters["source"] in ("", item.source)
                and filters["route"] in ("", item.route)
                and filters["status"] in ("", status)):
            matches.append((item, status))
    requested = params.get("key")
    if requested and "page" not in params:
        for index, (item, _) in enumerate(matches):
            if item.key == requested:
                number = index // PAGE_SIZE + 1
                break
    start = (number - 1) * PAGE_SIZE
    visible = matches[start:start + PAGE_SIZE]
    if (number > 1 and not visible) or (requested and not any(item.key == requested for item, _ in visible)):
        raise HTTPException(404, "当前筛选范围内没有该项。")
    rows = []
    detail = ""
    for item, status in visible:
        selected = item.key == requested if requested else not rows
        current = ' aria-current="true"' if selected else ""
        rows.append(f"""
          <a class="switch-row" href="{_link(filters, number, item.key)}#switch-detail"{current}>
            <span><strong>{escape(item.purpose)}</strong><code>{escape(item.key)}</code></span>
            <span class="switch-meta">{escape(item.module)}<span>{escape(item.environment)}</span></span>
            <span class="switch-state">{escape(status)}</span>
          </a>""")
        if selected:
            receipt = receipts.get(item.key)
            evidence = receipt.evidence(now) if receipt else "尚未接入"
            actions = _review_controls(session, inbox if applicant else None, receipt, requests.get(item.key), status)
            if hk and item.key in hk_desk_pages.ROLES:
                _, evidence = hk_desk_pages.reading(hk, item.key)
                if item.key in TARGETS:
                    actions = f'<a href="{hk_desk_pages.PATH}">查看香港 Beta 申请与回执</a>'
            detail = _detail(item, status, evidence, actions)
    links = []
    if number > 1:
        links.append(f'<a href="{_link(filters, number - 1)}">上一页</a>')
    if start + len(visible) < len(matches):
        links.append(f'<a href="{_link(filters, number + 1)}">下一页</a>')
    summary = f"第 {start + 1}–{start + len(visible)} 项，共 {len(matches)} 项" if visible else "0 项"
    if not visible:
        rows.append(f'<p class="switch-empty">没有匹配的开关。<a href="{PATH}">清除筛选</a></p>')
    count_ios = sum(item.source == "iOS" for item in ENTRIES)
    banner = ""
    if hk:
        banner = f'<p class="notice"><a href="{hk_desk_pages.PATH}">香港 Beta 申请与回执 →</a>　{hk.problem}</p>'
    if inbox:
        pending = sum(item.decision == Decision.PENDING for item in requests.values())
        banner = f"""
          <div class="notice switch-review-bar">
            <span>本地合成演练 · 回执与申请仅保留在本次进程。</span>
            <a href="{REVIEWS}">开关审批与历史 · {pending} 项待办 →</a>
          </div>"""
    mode = " is-selected" if requested or len(matches) == 1 else ""
    return pages.page("服务器功能开关", f"""
      <div class="switch-heading">
        <h1>服务器功能开关</h1>
        <span>服务端及相关控制 {len(ENTRIES) - count_ios}　·　iOS 依赖 {count_ios}</span>
      </div>
      {banner}
      {_form(filters)}
      <div class="switch-layout{mode}">
        <section class="panel switch-list" aria-label="开关目录">
          <div class="switch-count"><strong>{summary}</strong>{''.join(links)}</div>
          {''.join(rows)}
        </section>
        {detail}
      </div>
    """, session=session)


def detail_url(key: str) -> str:
    return f"{PATH}?{urlencode({'key': key})}#switch-detail"


def _review_controls(session: Session, inbox: ReviewInbox | None, receipt: Receipt | None,
                     latest: Application | None, state: State) -> str:
    if inbox is None or receipt is None or not inbox.allowed(session.username, receipt.key):
        return '<p class="muted">当前角色只读 · 变更须经原审批流程</p>'
    progress = '<h3>本地申请演练</h3>'
    if latest:
        progress += f"""
          <p class="notice">{latest.decision} · {latest.before.state} → {latest.target}<br>
          {escape(latest.reason)} · 申请编号 <code>{latest.identifier}</code></p>"""
    if state not in (State.OFF, State.ON) or inbox.waiting(latest, receipt):
        return progress + '<p class="muted">请等待核准结果和最新有效回执。</p>'
    target = State.OFF if state == State.ON else State.ON
    verb = "关闭" if target == State.OFF else "开启"
    return progress + f"""
        <form method="post" action="{PATH}/preview">
          {pages.csrf_field(session.csrf)}
          <input type="hidden" name="key" value="{escape(receipt.key)}">
          <input type="hidden" name="environment" value="{escape(receipt.environment)}">
          <input type="hidden" name="revision" value="{receipt.revision}">
          <input type="hidden" name="target" value="{target}">
          <label>申请理由<select name="reason" required>
            <option value="">请选择</option>{pages.select_options(REASONS)}
          </select></label>
          <button>预览{verb}申请</button>
        </form>"""


def preview_page(session: Session, draft: Application) -> HTMLResponse:
    item = next(entry for entry in ENTRIES if entry.key == draft.before.key)
    return pages.page("变更预览", f"""
      <section class="panel switch-detail">
        <h1>变更预览</h1>
        <p class="notice">本地合成演练 · 仅交人工核准，工作台不执行变更。</p>
        <h2>{escape(item.purpose)}</h2>
        <code>{escape(item.key)}</code>
        <dl>
          <dt>影响范围</dt><dd>{escape(item.environment)} · {escape(item.impact)}</dd>
          <dt>证据版本</dt><dd>v{draft.before.revision}</dd>
          <dt>当前 → 目标</dt><dd>{draft.before.state} → {draft.target}</dd>
          <dt>理由</dt><dd>{escape(draft.reason)}</dd>
          <dt>依赖与限制</dt><dd>{escape(item.dependencies)}</dd>
          <dt>变更方式</dt><dd>{escape(item.route)}</dd>
          <dt>回退方式</dt><dd>{escape(item.rollback)}</dd>
        </dl>
        <form method="post" action="{PATH}/requests">
          {pages.csrf_field(session.csrf)}
          <input type="hidden" name="preview" value="{draft.identifier}">
          <button>提交演练申请</button>　<a href="{escape(detail_url(item.key))}">返回详情</a>
        </form>
      </section>""", session=session)


def _event_time(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


def _pending_card(session: Session, request: Application, entry: Entry, receipt: Receipt,
                  now: float, can_approve: bool) -> str:
    if session.username == request.actor:
        buttons = '<button class="secondary" name="action" value="cancel">撤销申请</button>'
    else:
        buttons = ('<button name="action" value="approve">核准申请</button>' if can_approve else "")
        buttons += '<button class="secondary" name="action" value="reject">驳回申请</button>'
    warning = "" if can_approve else '<p class="error">原授权或回执已失效。请驳回或撤销后重新申请。</p>'
    return f"""
      <article class="panel switch-detail">
        <h2><a href="{escape(detail_url(entry.key))}">{escape(entry.purpose)}</a></h2>
        <code>{escape(entry.key)}</code>
        <div class="switch-evidence"><strong>申请变更　{request.before.state} → {request.target}</strong>
          <div>实际生效 · {receipt.current(now)}　{escape(receipt.evidence(now))}</div></div>
        <dl>
          <dt>申请人</dt><dd>{escape(request.actor)} · {_event_time(request.timestamp)}</dd>
          <dt>申请理由</dt><dd>{escape(request.reason)}</dd>
          <dt>原回执</dt><dd>v{request.before.revision} · 截止 {_event_time(request.before.expires)}</dd>
          <dt>影响范围</dt><dd>{escape(entry.environment)} · {escape(entry.impact)}</dd>
          <dt>变更方式</dt><dd>{escape(entry.route)}</dd>
          <dt>依赖与限制</dt><dd>{escape(entry.dependencies)}</dd>
          <dt>回退方式</dt><dd>{escape(entry.rollback)}</dd>
          <dt>申请编号</dt><dd><code>{request.identifier}</code></dd>
        </dl>
        {warning}
        <form class="buttons" method="post" action="{REVIEWS}">
          {pages.csrf_field(session.csrf)}
          <input type="hidden" name="request_id" value="{request.identifier}">
          <input type="hidden" name="key" value="{escape(entry.key)}">
          <input type="hidden" name="revision" value="{request.before.revision}">
          {buttons}
        </form>
      </article>"""


def review_page(session: Session, actors: tuple[str, str], inbox: ReviewInbox,
                now: float, store: Store) -> HTMLResponse:
    receipts, latest = inbox.snapshot()
    pending = []
    links = []
    for entry in ENTRIES:
        if entry.key not in TARGETS:
            continue
        receipt = receipts.get(entry.key)
        status = receipt.current(now) if receipt else State.UNKNOWN
        links.append(f'<span><a href="{escape(detail_url(entry.key))}">{escape(entry.purpose)}</a>'
                     f' · 实际生效 · {status}</span>')
        item = latest.get(entry.key)
        if item and item.decision == Decision.PENDING:
            current = receipts[entry.key]
            valid = inbox.approvable(item, current, now, store)
            pending.append(_pending_card(session, item, entry, current, now, valid))

    events = []
    for item in reversed(inbox.history()):
        before = item.before
        state = "提交申请" if item.decision == Decision.PENDING else item.decision
        events.append(f"""
          <li>
            <div><strong>{state}</strong> · {escape(item.decided_by or item.actor)}
              <time>{_event_time(item.timestamp)}</time></div>
            <div><code>{escape(before.key)}</code> · {before.state} → {item.target}</div>
            <div>申请人 {escape(item.actor)} · {escape(item.reason)} · {escape(before.environment)} v{before.revision}
              <code>{item.identifier}</code></div>
          </li>""")
    duty = "我的待审申请" if session.username == actors[0] else "待我核准"
    return pages.page("开关审批与历史", f"""
      <div class="switch-heading">
        <h1>开关审批与历史</h1><a href="{PATH}">返回开关目录</a>
      </div>
      <p class="notice">本地合成演练 · 核准仅记录决定。实际生效状态以独立回执为准。</p>
      <div class="switch-review-bar">{''.join(links)}</div>
      <h2>{duty} · {len(pending)}</h2>
      <div class="switch-pending">{''.join(pending) or '<p class="muted">暂无待办。</p>'}</div>
      <h2>决策记录</h2>
      <ol class="panel switch-history">{''.join(events) or '<li>暂无申请记录。</li>'}</ol>
    """, session=session)
