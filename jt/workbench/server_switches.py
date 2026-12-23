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
from .hot_switch_client import LiveSwitchSnapshot, SwitchAuditEntry, SwitchChangeRequest, SwitchLifecycle, default_lifecycle
from .server_switch_review import REASONS, TARGETS, Application, Decision, Receipt, ReviewInbox, State
from .store import Role, Session, Store

PATH = "/admin/server-switches"
REVIEWS = PATH + "/reviews"
LIVE_REQUESTS = PATH + "/live/requests"
LIVE_REVIEWS = PATH + "/live/reviews"
LIVE_APPLY = PATH + "/live/apply"
LIVE_KILL = PATH + "/live/kill"
LIVE_STATUS_JSON = PATH + "/live/status.json"
PAGE_SIZE = 12

_LIFECYCLE_LABELS = (
    ("config_written", "① 配置已写入"),
    ("service_loaded", "② 服务已载入"),
    ("target_hit", "③ 目标请求命中"),
    ("client_reflected", "④ 客户端体现"),
)
_STAGE_STATE_TEXT = {
    "confirmed": ("已确认", "pk-badge-ok"),
    "pending": ("待完成", "pk-badge-warn"),
    "failed": ("失败", "pk-badge-danger"),
    "unobserved": ("未观测（unobserved）", ""),
    "unknown": ("未知", ""),
}


def _render_lifecycle_strip(lifecycle: SwitchLifecycle, *, compact: bool = False) -> str:
    cls = "sw-lifecycle sw-lifecycle-compact" if compact else "sw-lifecycle"
    parts = []
    for attr, title in _LIFECYCLE_LABELS:
        stage = getattr(lifecycle, attr)
        label_text, badge_cls = _STAGE_STATE_TEXT.get(stage.state, (stage.state, ""))
        extra = ""
        if not compact:
            details = []
            if stage.value is not None:
                details.append(f"值={stage.value}")
            if stage.count is not None:
                details.append(f"命中={stage.count}")
            if stage.at:
                details.append(stage.at)
            if stage.client_version:
                details.append(stage.client_version)
            details.append(stage.evidence)
            extra = f'<span class="fc-sub">{escape(" · ".join(details))}</span>'
        parts.append(
            f'<div class="sw-stage" data-stage="{escape(attr)}">'
            f'<span class="sw-stage-title">{escape(title)}</span>'
            f'<span class="pk-badge {badge_cls}">{escape(label_text)}</span>'
            f'{extra}</div>'
        )
    return f'<div class="{cls}" aria-label="开关生命周期四态">{"".join(parts)}</div>'


def _request_lifecycle(req: SwitchChangeRequest, live: LiveSwitchSnapshot | None) -> SwitchLifecycle:
    live_lc = live.lifecycle_by_key.get(req.switch_key) if live is not None else None
    if req.state in ("pending", "rejected", "cancelled"):
        return default_lifecycle(
            written=False,
            service_state="pending",
            service_evidence="awaiting_approval_and_apply",
        )
    if req.state == "approved":
        return default_lifecycle(
            written=False,
            service_state="pending",
            service_evidence="approved_pending_apply",
        )
    if req.state == "apply_failed":
        return default_lifecycle(
            written=req.readback_verified,
            written_value=req.target_value if req.readback_verified else None,
            service_state="failed",
            service_evidence="sighup_reload_failed" if req.readback_verified else "readback_verify_failed",
        )
    if live_lc is not None and live is not None:
        if live.values.get(req.switch_key) == req.target_value:
            return live_lc
        return default_lifecycle(
            written=req.readback_verified,
            written_value=req.target_value if req.readback_verified else None,
            service_state="unknown",
            service_evidence="superseded_by_later_change",
        )
    return default_lifecycle(
        written=req.readback_verified,
        written_value=req.target_value if req.readback_verified else None,
        service_state="unobserved",
        service_evidence="process_load_time_unobserved",
    )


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


def _detail(item: Entry, status: str, evidence: str, actions: str, *, lifecycle: SwitchLifecycle | None = None) -> str:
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
    lc_html = _render_lifecycle_strip(lifecycle) if lifecycle is not None else ""
    return f"""
        <section id="switch-detail" class="panel switch-detail" aria-label="开关详情" tabindex="-1">
          <h2>{escape(item.purpose)}</h2>
          <code>{escape(item.key)}</code>
          <div class="switch-evidence"><strong>实际生效 · {escape(status)}</strong>
            <div>最后有效证据　{escape(evidence)}</div></div>
          {lc_html}
          <dl>{fields}</dl>
          {actions}
        </section>"""


def _live_banner(
    *,
    configured: bool,
    live: LiveSwitchSnapshot | None,
) -> str:
    if not configured:
        return (
            '<section class="panel dash-unavailable sw-live-banner" role="status">'
            '<strong>在线读回通道未接入</strong>'
            '<p class="muted">当前未配置 <code>JT_WORKBENCH_HOT_SWITCH_SOCKET</code>（默认关闭）。'
            '保留离线目录审阅功能；接入 <code>HOT-SWITCH-AGENT.1</code> 后展示真实 <code>switches.env</code> 生效值、'
            'SHA-256 摘要、容器加载时间、双人复核原子热更新与紧急熔断。</p></section>'
        )
    if live is None:
        return (
            '<section class="panel dash-unavailable dash-unavailable-err sw-live-banner" role="alert">'
            '<strong>在线读回通道暂不可用（fail-closed）</strong>'
            '<p class="muted">已配置热开关代理通道但读取超时或被拒绝。请检查宿主机 <code>hot_switch_agent</code> '
            '状态与目录权限后刷新；当前仅保留离线目录审阅。</p></section>'
        )
    api_info = live.containers.get("api")
    worker_info = live.containers.get("worker")
    api_ts = api_info.loaded_at if (api_info and api_info.loaded_at) else "未知"
    worker_ts = worker_info.loaded_at if (worker_info and worker_info.loaded_at) else "未知"
    return (
        '<section class="panel sw-live-banner" aria-label="线上热开关实时状态">'
        f'<div><strong>线上 <code>switches.env</code> 已接入</strong> · '
        f'文件摘要 <code>{escape(live.sha256[:16])}…</code> · '
        f'已登记生效键 <strong>{len(live.values)}</strong> 项 · '
        f'更新时间 <code>{escape(live.updated_at or "文件未创建")}</code></div>'
        f'<div class="muted">API 容器加载时间 <code>{escape(api_ts)}</code> · '
        f'Worker 容器加载时间 <code>{escape(worker_ts)}</code> · '
        f'允许熔断开关 <strong>{len(live.killable)}</strong> 项 · '
        f'SIGHUP 热重载 {"已启用" if live.reload_enabled else "仅写文件（未启 SIGHUP）"} · '
        f'<a href="{LIVE_STATUS_JSON}">四态 JSON API</a></div>'
        '</section>'
    )


def _live_controls(
    session: Session,
    item: Entry,
    *,
    live_configured: bool,
    live: LiveSwitchSnapshot | None,
    can_request: bool,
    can_kill: bool,
) -> str:
    parts: list[str] = []
    if item.route == "条件热更或重建" and can_request and live_configured and live is not None:
        current_val = live.values.get(item.key, "")
        parts.append(f'''
          <form class="sw-live-form" method="post" action="{LIVE_REQUESTS}">
            <h3>发起热开关变更申请（需双人复核）</h3>
            {pages.csrf_field(session.csrf)}
            <input type="hidden" name="key" value="{escape(item.key)}">
            <label>目标值（经 <code>hot_switches.py</code> 严格校验）
              <input name="value" maxlength="4096" required value="{escape(current_val)}" placeholder="例如：on / off / 1 / 0 / JSON 列表">
            </label>
            <label>变更理由（必填）
              <input name="reason" maxlength="200" required placeholder="例如：按灰度计划开启 2 个试点账号">
            </label>
            <button type="submit">提交变更申请（待第二人复核）</button>
          </form>''')
    if can_kill and live_configured and live is not None and item.key in live.killable:
        parts.append(f'''
          <form class="sw-kill-form" method="post" action="{LIVE_KILL}">
            <h3>紧急熔断（Kill Switch）</h3>
            <p class="muted">强制将此开关回落至安全关闭态（<code>off</code> / <code>0</code>），写入双边不可篡改审计并自动读回校验。</p>
            {pages.csrf_field(session.csrf)}
            <input type="hidden" name="key" value="{escape(item.key)}">
            <label>熔断原因（必填，严禁填邮箱）
              <input name="reason" maxlength="200" required placeholder="例如：线上告警激增，立即止血">
            </label>
            <label class="fb-confirm">
              <input type="checkbox" name="confirm" value="1" required> 我确认立即执行紧急熔断回落至安全关闭态。
            </label>
            <button type="submit" class="danger">执行紧急熔断</button>
          </form>''')
    return "".join(parts)


def _live_requests_panel(
    session: Session,
    requests: tuple[SwitchChangeRequest, ...],
    audits: tuple[SwitchAuditEntry, ...],
    *,
    live_configured: bool,
    live: LiveSwitchSnapshot | None,
    can_manage: bool,
) -> str:
    req_rows = []
    for req in requests:
        actions = "—"
        if can_manage and req.state == "pending":
            if session.username == req.author:
                actions = (
                    f'<form class="sw-inline-form" method="post" action="{LIVE_REVIEWS}">'
                    f'{pages.csrf_field(session.csrf)}'
                    f'<input type="hidden" name="request_id" value="{escape(req.request_id)}">'
                    f'<input type="hidden" name="note" value="author_cancelled">'
                    f'<button type="submit" class="secondary" name="action" value="cancel">撤销</button>'
                    '</form>'
                )
            else:
                actions = (
                    f'<form class="sw-inline-form" method="post" action="{LIVE_REVIEWS}">'
                    f'{pages.csrf_field(session.csrf)}'
                    f'<input type="hidden" name="request_id" value="{escape(req.request_id)}">'
                    f'<input name="note" maxlength="200" placeholder="复核意见（驳回必填）">'
                    f'<button type="submit" name="action" value="approve">批准</button>'
                    f'<button type="submit" class="secondary" name="action" value="reject">驳回</button>'
                    '</form>'
                )
        elif can_manage and req.state == "approved" and session.username != req.author:
            if live_configured:
                actions = (
                    f'<form class="sw-inline-form" method="post" action="{LIVE_APPLY}">'
                    f'{pages.csrf_field(session.csrf)}'
                    f'<input type="hidden" name="request_id" value="{escape(req.request_id)}">'
                    f'<label class="fb-confirm"><input type="checkbox" name="send_sighup" value="1" checked> 发送 SIGHUP 热重载</label>'
                    f'<button type="submit">执行热更新（原子写+读回）</button>'
                    '</form>'
                )
            else:
                actions = '<span class="muted">代理未接入</span>'
        if req.state == "apply_failed":
            state_cell = (
                f'<span class="error"><code>{escape(req.state)}</code>'
                f'{" · 已读回但重载失败" if req.readback_verified else " · 执行失败"}</span>'
            )
        else:
            state_cell = f'<code>{escape(req.state)}</code>{" · 已读回" if req.readback_verified else ""}'
        lc_compact = _render_lifecycle_strip(_request_lifecycle(req, live), compact=True)
        req_rows.append(
            f'<tr><td><code>{escape(req.request_id[:8])}</code></td>'
            f'<td><code>{escape(req.switch_key)}</code></td>'
            f'<td><code>{escape(req.before_value or "（未设）")}</code> → <code>{escape(req.target_value)}</code></td>'
            f'<td><code>{escape(req.author)}</code> / <code>{escape(req.reviewer or "—")}</code></td>'
            f'<td>{state_cell}{lc_compact}</td>'
            f'<td>{escape(req.reason)}</td>'
            f'<td>{actions}</td></tr>'
        )

    audit_rows = "".join(
        f'<tr><td>{a.timestamp}</td><td><code>{escape(a.actor)}</code></td>'
        f'<td><code>{escape(a.action)}</code></td><td><code>{escape(a.switch_key)}</code></td>'
        f'<td><code>{escape(a.target_value or "—")}</code></td>'
        f'<td>{"是" if a.readback_verified else "否"}</td>'
        f'<td><code>{escape(a.outcome)}</code></td><td>{escape(a.reason)}</td></tr>'
        for a in audits
    )
    return f'''
      <section class="panel table-panel sw-live-panel" aria-label="热开关双人复核变更单">
        <div class="fc-count"><strong>在线灰度双人复核队列</strong>（强制 <code>author != reviewer</code>，基线 SHA-256 锁定 + 原子写入 + 自动读回）</div>
        <div class="wb-table-scroll"><table><thead><tr>
          <th scope="col">单号</th><th scope="col">开关</th><th scope="col">变更</th>
          <th scope="col">申请人 / 复核人</th><th scope="col">状态</th><th scope="col">理由</th><th scope="col">操作</th>
        </tr></thead><tbody>{"".join(req_rows) or '<tr><td colspan="7">暂无在线变更申请。</td></tr>'}</tbody></table></div>
      </section>
      <section class="panel table-panel sw-live-panel" aria-label="热开关执行与熔断审计">
        <div class="fc-count"><strong>热开关变更与紧急熔断审计</strong>（只追加不可篡改）</div>
        <div class="wb-table-scroll"><table><thead><tr>
          <th scope="col">时间戳</th><th scope="col">操作人</th><th scope="col">动作</th>
          <th scope="col">开关</th><th scope="col">目标值</th><th scope="col">读回校验</th>
          <th scope="col">结果</th><th scope="col">理由</th>
        </tr></thead><tbody>{audit_rows or '<tr><td colspan="8">暂无执行或熔断审计记录。</td></tr>'}</tbody></table></div>
      </section>'''


def catalogue_page(
    session: Session, params: QueryParams, now: float,
    inbox: ReviewInbox | None, *, applicant: bool, hk: Desk | None = None,
    live_configured: bool = False, live: LiveSwitchSnapshot | None = None,
    live_requests: tuple[SwitchChangeRequest, ...] | None = None,
    live_audits: tuple[SwitchAuditEntry, ...] | None = None,
    live_notice: str = "", live_error: str = "", status_code: int = 200,
) -> HTMLResponse:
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
        if live is not None and item.key in live.values:
            val = live.values[item.key]
            if val in ("on", "1"):
                status = State.ON
            elif val in ("off", "0"):
                status = State.OFF
            else:
                status = State.PARTIAL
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
            if live is not None:
                if item.key in live.values:
                    evidence = f"线上 switches.env 生效值 = {live.values[item.key]}（SHA-256 {live.sha256[:12]}…）"
                elif item.route == "条件热更或重建":
                    evidence = f"线上 switches.env 未显式设置（SHA-256 {live.sha256[:12]}…）"
            if hk and item.key in hk_desk_pages.ROLES:
                _, evidence = hk_desk_pages.reading(hk, item.key)
                if item.key in TARGETS:
                    actions = f'<a href="{hk_desk_pages.PATH}">查看香港 Beta 申请与回执</a>'
            live_btns = _live_controls(
                session, item,
                live_configured=live_configured,
                live=live,
                can_request=session.role is Role.ADMIN and live_requests is not None,
                can_kill=session.role in (Role.ADMIN, Role.OPS) and live_requests is not None,
            )
            detail_lifecycle = None
            if live is not None:
                detail_lifecycle = live.lifecycle_by_key.get(item.key) or default_lifecycle(
                    written=item.key in live.values,
                    written_value=live.values.get(item.key),
                    written_at=live.updated_at,
                    service_state="pending" if item.key not in live.values else "unobserved",
                    service_evidence="config_not_written" if item.key not in live.values else "process_load_time_unobserved",
                )
            elif live_configured:
                detail_lifecycle = default_lifecycle(
                    written=False,
                    service_state="unobserved",
                    service_evidence="agent_unavailable",
                )
            detail = _detail(item, status, evidence, actions + live_btns, lifecycle=detail_lifecycle)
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
    live_section = ""
    if live_requests is not None:
        live_section = _live_banner(configured=live_configured, live=live)
    live_bottom = ""
    if live_requests is not None and live_audits is not None:
        live_bottom = _live_requests_panel(
            session, live_requests, live_audits,
            live_configured=live_configured,
            live=live,
            can_manage=session.role is Role.ADMIN,
        )
    flash = ""
    if live_notice:
        flash += f'<p class="notice" role="status">{escape(live_notice)}</p>'
    if live_error:
        flash += f'<p class="error" role="alert">{escape(live_error)}</p>'
    mode = " is-selected" if requested or len(matches) == 1 else ""
    return pages.page("服务器功能开关", f"""
      <div class="switch-heading">
        <h1>服务器功能开关</h1>
        <span>服务端及相关控制 {len(ENTRIES) - count_ios}　·　iOS 依赖 {count_ios}</span>
      </div>
      {flash}
      {banner}
      {live_section}
      {_form(filters)}
      <div class="switch-layout{mode}">
        <section class="panel switch-list" aria-label="开关目录">
          <div class="switch-count"><strong>{summary}</strong>{''.join(links)}</div>
          {''.join(rows)}
        </section>
        {detail}
      </div>
      {live_bottom}
    """, session=session, status=status_code)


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
