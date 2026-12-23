"""Server-rendered SERVICE-REQUEST@1 human concierge fulfillment desk (`/admin/concierge`, OW4 #3568).

Strictly enforces:
- Auth (`auth.require_session()`) ALWAYS runs BEFORE validating path `request_id` format.
- Transaction audit iron rule: denial/failure audits commit by exiting `with auth.store.locked():`
  BEFORE raising `AccessDenied` / `HTTPException`.
- Zero fabricated requests when `JT_WORKBENCH_CONCIERGE_SOCKET` is unconfigured or unavailable.
- Production mode keeps synthetic `/queue`, `/cases`, `/operations` at 404 (OW1 acceptance preserved).
"""
from __future__ import annotations

from asyncio import to_thread
from datetime import UTC, datetime
from html import escape
import json

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from . import pages
from .auth import AccessDenied, Auth
from .concierge_client import (
    REQUEST_ID_RE,
    STAFF_TARGETS,
    STATE_LABELS,
    STATES,
    TARGET_LABELS,
    TIME_WINDOW_LABELS,
    ConciergeAuditEntry,
    ConciergeAuditStore,
    ConciergeClient,
    ConciergeConflict,
    ConciergeDetail,
    ConciergeError,
    ConciergeFeatureDisabled,
    ConciergeNotFound,
    ConciergeOutcomeUnknown,
    ConciergeUnavailable,
    scrub_note,
    validate_escort_input,
    validate_nonblank_text,
    validate_quote_input,
)
from .rbac import AUDIT_READ_ROLES, CONCIERGE_READ_ROLES, CONCIERGE_WRITE_ROLES
from .store import AuditAction, AuditEvent, AuditResult, Session

PATH = "/admin/concierge"
_TRANSITION_FORM = (
    "target", "evidence_body",
    "quote_amount_minor", "quote_instructions_en", "quote_instructions_zh",
    "escort_display_name", "arrival_local_time", "arrival_place",
    "csrf",
)


def _render_audit_table(entries: tuple[ConciergeAuditEntry, ...]) -> str:
    if not entries:
        return '<p class="muted">暂无礼宾履约审计记录。</p>'
    rows = "".join(
        f'<tr><td>{e.timestamp}</td><td><code>{escape(e.actor)}</code></td>'
        f'<td><code>{escape(e.action)}</code></td><td><code>{escape(e.request_ref)}</code></td>'
        f'<td><code>{escape(e.target_state or "—")}</code></td>'
        f'<td><code>{escape(e.outcome)}</code></td><td>{escape(e.note or "—")}</td></tr>'
        for e in entries
    )
    return f'''
      <section class="panel table-panel cg-audit">
        <div class="fc-count"><strong>最近礼宾履约审计</strong>（只追加不可篡改，双边留痕）</div>
        <div class="wb-table-scroll"><table><thead><tr>
          <th scope="col">时间戳</th><th scope="col">操作人</th><th scope="col">动作</th>
          <th scope="col">工单引用</th><th scope="col">目标状态</th><th scope="col">结果</th><th scope="col">摘要备注</th>
        </tr></thead><tbody>{rows}</tbody></table></div>
      </section>'''


def _list_page(
    session: Session,
    *,
    configured: bool,
    items,
    state_filter: str,
    audits: tuple[ConciergeAuditEntry, ...] | None,
    error_notice: str = "",
    status: int = 200,
) -> Response:
    notice_html = f'<p class="error" role="alert">{escape(error_notice)}</p>' if error_notice else ""
    state_options = {"all": "全部状态", **{s: STATE_LABELS[s] for s in STATES}}
    filter_html = f'''
      <form class="panel fb-filters" method="get" action="{PATH}" aria-label="筛选礼宾工单">
        <label>工单状态<select name="state">{pages.select_options(state_options, state_filter)}</select></label>
        <button type="submit">筛选</button>
        <a href="{PATH}">重置</a>
      </form>'''

    if not configured:
        body = '''
          <section class="panel dash-unavailable" role="status">
            <strong>人工礼宾通道未接入 / 暂不可用</strong>
            <p class="muted">当前未配置 <code>JT_WORKBENCH_CONCIERGE_SOCKET</code>（默认关闭）。接入 <code>OPS-CONCIERGE.1</code> 受控 Unix Socket 后，可操作真实 <code>SERVICE-REQUEST@1</code> 工单认领、报价、派单、履约完成、取消与清空内部备注。本页绝不展示假工单。</p>
          </section>'''
    elif items is None:
        body = '''
          <section class="panel dash-unavailable dash-unavailable-err" role="alert">
            <strong>人工礼宾通道暂不可用</strong>
            <p class="muted">已配置礼宾履约通道但读取超时或被拒绝（fail-closed）。请检查宿主机 <code>ops_concierge_socket</code> 服务状态与权限后重试。</p>
          </section>'''
    else:
        reconcile_count = sum(1 for r in items if r.sla_alert == "reconcile")
        overdue_count = sum(1 for r in items if r.sla_alert == "overdue")
        alerts_html = ""
        if reconcile_count:
            alerts_html += (
                f'<p class="error" role="alert"><strong>异常对账提醒：</strong>有 {reconcile_count} 条工单处于 '
                '<code>outcome_unknown</code> 状态，请进入详情核对并人工对账后收口。</p>'
            )
        if overdue_count:
            alerts_html += (
                f'<p class="notice wb-warn-banner" role="status"><strong>SLA 超时提醒：</strong>'
                f'当前有 {overdue_count} 条工单超过响应时限，请优先处理。</p>'
            )
        rows = []
        for item in items:
            if item.sla_alert == "reconcile":
                sla_badge = '<span class="pk-badge pk-badge-danger">需人工对账</span>'
                row_cls = ' class="cg-row-reconcile"'
            elif item.sla_alert == "overdue":
                sla_badge = '<span class="pk-badge pk-badge-warn">SLA 超时</span>'
                row_cls = ' class="cg-row-overdue"'
            else:
                sla_badge = '<span class="pk-badge pk-badge-ok">正常</span>'
                row_cls = ""
            tw = TIME_WINDOW_LABELS.get(item.time_window or "", item.time_window or "—")
            rows.append(
                f'<tr{row_cls}><td><code>{escape(item.request_id)}</code></td>'
                f'<td><code>{escape(STATE_LABELS.get(item.state, item.state))}</code></td>'
                f'<td>{sla_badge}</td>'
                f'<td>{escape(item.service_date or "—")} · {escape(tw)}</td>'
                f'<td><time>{escape(item.submitted_at)}</time></td>'
                f'<td><a href="{PATH}/{escape(item.request_id, quote=True)}">查看 / 履约 →</a></td></tr>'
            )
        tbody = "".join(rows) or '<tr><td colspan="6">当前筛选条件下暂无真实礼宾工单。</td></tr>'
        body = f'''
          {alerts_html}
          <section class="panel table-panel">
            <div class="fc-count">共 <strong>{len(items)}</strong> 条真实工单（<code>SERVICE-REQUEST@1</code>）</div>
            <div class="wb-table-scroll"><table><thead><tr>
              <th scope="col">工单 ID</th><th scope="col">状态</th><th scope="col">SLA / 对账</th>
              <th scope="col">服务日期与时段</th><th scope="col">提交时间（UTC）</th><th scope="col">操作</th>
            </tr></thead><tbody>{tbody}</tbody></table></div>
          </section>'''

    audit_html = _render_audit_table(audits) if audits is not None else ""
    return pages.page(
        "人工礼宾履约台",
        f'''
        <div class="page-heading">
          <div>
            <div class="pk-kicker">OW4 · OPS-CONCIERGE.1 · SERVICE-REQUEST@1</div>
            <h1>人工礼宾履约台</h1>
          </div>
        </div>
        <p class="notice"><strong>安全边界：</strong>本台通过受控 Unix Socket 代理调用 <code>cj_service_request.ops.OpsConsole</code>，工作台容器零 CJ 高权凭据，写操作强制双边不可篡改审计与合法状态迁移。写操作结果未知时必须人工对账，禁止盲目重试。</p>
        {notice_html}
        {filter_html}
        {body}
        {audit_html}
        ''',
        session=session,
        status=status,
    )


def _detail_page(
    session: Session,
    item: ConciergeDetail,
    *,
    can_write: bool,
    notice: str = "",
    error_notice: str = "",
    status: int = 200,
) -> Response:
    notice_html = f'<p class="notice" role="status">{escape(notice)}</p>' if notice else ""
    error_html = f'<p class="error" role="alert">{escape(error_notice)}</p>' if error_notice else ""
    reconcile_html = ""
    if item.state == "outcome_unknown":
        reconcile_html = (
            '<p class="error" role="alert"><strong>对账提醒：</strong>该工单当前处于 <code>outcome_unknown</code> 状态，'
            '请先核对线下履约与 CJ 侧员工审计后再决定推进至 <code>completed</code> 或 <code>unavailable</code>。</p>'
        )
    details = item.details
    note_val = details.get("note")
    note_display = (
        f"已于 {escape(item.note_cleared_at)} 清空" if item.note_cleared_at
        else escape(str(note_val)) if note_val else "（无）"
    )
    quote_html = (
        f'<pre class="cg-pre">{escape(json.dumps(item.quote, ensure_ascii=False, indent=2))}</pre>'
        if item.quote is not None else '<p class="muted">暂无报价。</p>'
    )
    escort_html = (
        f'<pre class="cg-pre">{escape(json.dumps(item.human_service, ensure_ascii=False, indent=2))}</pre>'
    )
    history_rows = "".join(
        f'<tr><td>{escape(str(h.get("seq", "—")))}</td>'
        f'<td><code>{escape(str(h.get("from") or "—"))} → {escape(str(h.get("to") or "—"))}</code></td>'
        f'<td><time>{escape(str(h.get("at") or "—"))}</time></td>'
        f'<td><code>{escape(str((h.get("actor") or {}).get("kind", "—")))}</code>'
        f'{" · " + escape(str((h.get("actor") or {}).get("staff_ref"))) if (h.get("actor") or {}).get("staff_ref") else ""}</td>'
        f'<td><code>{escape(str((h.get("evidence") or {}).get("kind", "—")))}</code>'
        f'{" · " + escape(str((h.get("evidence") or {}).get("body"))) if (h.get("evidence") or {}).get("body") else ""}</td></tr>'
        for h in item.history
    ) or '<tr><td colspan="5">暂无状态历史。</td></tr>'

    actions_html = ""
    if can_write and item.staff_targets:
        target_opts = {t: TARGET_LABELS[t] for t in item.staff_targets}
        actions_html = f'''
          <section class="panel cg-action-panel">
            <h2>推进工单状态</h2>
            <p class="muted">仅允许当前状态的合法迁移。选择 <code>quoted</code> 时须填写下方报价字段；选择 <code>arranged</code> 时须填写下方派单字段；其余目标状态须留空报价与派单字段。</p>
            <form method="post" action="{PATH}/{escape(item.request_id, quote=True)}/transitions">
              {pages.csrf_field(session.csrf)}
              <label>目标状态<select name="target" required>{pages.select_options(target_opts)}</select></label>
              <label>凭证 / 理由备注（必填，1–2000 字）<textarea name="evidence_body" rows="3" maxlength="2000" required></textarea></label>
              <fieldset class="cg-fieldset">
                <legend>报价字段（仅 target=quoted 时填写）</legend>
                <label>金额（分，CNY，1–100000000）<input name="quote_amount_minor" inputmode="numeric" maxlength="9" placeholder="例如：48000"></label>
                <label>英文说明<input name="quote_instructions_en" maxlength="500"></label>
                <label>中文说明<input name="quote_instructions_zh" maxlength="500"></label>
              </fieldset>
              <fieldset class="cg-fieldset">
                <legend>派单字段（仅 target=arranged 时填写）</legend>
                <label>陪同人员展示名<input name="escort_display_name" maxlength="40"></label>
                <label>到达当地时间（YYYY-MM-DDTHH:MM）<input name="arrival_local_time" maxlength="16" placeholder="2026-12-25T09:00"></label>
                <label>到达地点<input name="arrival_place" maxlength="200"></label>
              </fieldset>
              <button type="submit">确认推进并写入双边审计</button>
            </form>
          </section>'''
    elif not can_write:
        actions_html = '<section class="panel"><p class="muted">当前角色仅只读查看；状态推进与清空备注仅限 <code>admin</code> / <code>ops</code> / <code>support</code>。</p></section>'
    else:
        actions_html = '<section class="panel"><p class="muted">当前工单已处于终态，无可执行的状态迁移。</p></section>'

    clear_note_html = ""
    if can_write and item.note_cleared_at is None and isinstance(note_val, str) and note_val:
        clear_note_html = f'''
          <section class="panel cg-clear-note">
            <h2>清空内部备注（PIPIA 误收清理）</h2>
            <p class="muted">仅用于误收敏感信息后的审计清理，清空后不可恢复且双边留痕。</p>
            <form method="post" action="{PATH}/{escape(item.request_id, quote=True)}/clear-note">
              {pages.csrf_field(session.csrf)}
              <button type="submit" class="danger">清空内部备注</button>
            </form>
          </section>'''

    return pages.page(
        f"礼宾工单 {item.request_id}",
        f'''
        <p><a href="{PATH}">← 返回礼宾工单列表</a></p>
        <h1>工单详情 <code>{escape(item.request_id)}</code></h1>
        {notice_html}
        {error_html}
        {reconcile_html}
        <div class="u360-grid">
          <section class="panel u360-card">
            <h2>工单摘要</h2>
            <dl class="u360-dl">
              <dt>当前状态</dt><dd><code>{escape(STATE_LABELS.get(item.state, item.state))}</code></dd>
              <dt>提交时间（UTC）</dt><dd><time>{escape(item.submitted_at)}</time></dd>
              <dt>服务日期</dt><dd>{escape(str(details.get("service_date") or "—"))}</dd>
              <dt>时段</dt><dd>{escape(TIME_WINDOW_LABELS.get(str(details.get("time_window") or ""), str(details.get("time_window") or "—")))}</dd>
              <dt>地点</dt><dd>{escape(str(details.get("venue") or "—"))}</dd>
              <dt>客户称呼</dt><dd>{escape(str(details.get("customer_name") or "—"))}</dd>
              <dt>联系电话</dt><dd><code>{escape(str(details.get("contact_phone") or "—"))}</code></dd>
              <dt>会面目的</dt><dd>{escape(str(details.get("meeting_purpose") or "—"))}</dd>
              <dt>内部备注</dt><dd>{note_display}</dd>
            </dl>
          </section>
          <section class="panel u360-card">
            <h2>报价与陪同信息</h2>
            <h3>报价（quote）</h3>
            {quote_html}
            <h3>人工履约（human_service）</h3>
            {escort_html}
          </section>
        </div>
        {actions_html}
        {clear_note_html}
        <section class="panel table-panel cg-history">
          <div class="fc-count"><strong>状态变更历史</strong>（共 {len(item.history)} 条）</div>
          <div class="wb-table-scroll"><table><thead><tr>
            <th scope="col">序号</th><th scope="col">迁移</th><th scope="col">时间（UTC）</th>
            <th scope="col">操作方</th><th scope="col">凭证摘要</th>
          </tr></thead><tbody>{history_rows}</tbody></table></div>
        </section>
        ''',
        session=session,
        status=status,
    )


def register_concierge_console(
    app: FastAPI,
    auth: Auth,
    origin: str,
    *,
    client: ConciergeClient | None,
    audit_store: ConciergeAuditStore,
) -> None:
    from .app import read_form, session_token

    @app.get(PATH)
    def concierge_list(request: Request) -> Response:
        rejection: Exception | None = None
        state_filter = request.query_params.get("state", "all")
        with auth.store.locked(), audit_store._lock:
            session = auth.require_session(session_token(request))
            if session.role not in CONCIERGE_READ_ROLES:
                now = int(auth.clock())
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.CONCIERGE_VIEW, session.username,
                    result=AuditResult.DENIED, concierge_ref="list",
                    concierge_reason="role_not_allowed",
                ))
                audit_store.record(now, session.username, "list", "list", outcome="denied", note="role_not_allowed")
                rejection = AccessDenied()
        if rejection is not None:
            raise rejection
        if state_filter != "all" and state_filter not in STATES:
            raise HTTPException(400, "工单状态筛选无效。")
        items = None
        outcome = "unavailable"
        if client is not None:
            try:
                now_dt = datetime.now(UTC)
                fetched = client.list_requests(session.username, now=now_dt)
                items = tuple(r for r in fetched if state_filter == "all" or r.state == state_filter)
                outcome = "success"
            except ConciergeUnavailable:
                items = None
                outcome = "unavailable"
        with auth.store.locked(), audit_store._lock:
            now = int(auth.clock())
            audit_store.record(now, session.username, "list", "list", outcome=outcome)
            auth.store.append_audit(AuditEvent(
                now, AuditAction.CONCIERGE_VIEW, session.username,
                result=AuditResult.SUCCESS if outcome == "success" else AuditResult.DENIED,
                concierge_ref="list",
                concierge_reason=None if outcome == "success" else "channel_unavailable",
            ))
            audits = audit_store.recent(limit=30) if session.role in AUDIT_READ_ROLES else None
        return _list_page(
            session,
            configured=client is not None,
            items=items,
            state_filter=state_filter,
            audits=audits,
        )

    @app.get(PATH + "/{request_id}")
    def concierge_detail(request_id: str, request: Request) -> Response:
        # Auth ALWAYS runs before validating path ID format.
        rejection: Exception | None = None
        with auth.store.locked(), audit_store._lock:
            session = auth.require_session(session_token(request))
            if session.role not in CONCIERGE_READ_ROLES:
                now = int(auth.clock())
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.CONCIERGE_VIEW, session.username,
                    result=AuditResult.DENIED, concierge_ref="detail",
                    concierge_reason="role_not_allowed",
                ))
                audit_store.record(now, session.username, "view", "detail", outcome="denied", note="role_not_allowed")
                rejection = AccessDenied()
            elif not REQUEST_ID_RE.fullmatch(request_id):
                now = int(auth.clock())
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.CONCIERGE_VIEW, session.username,
                    result=AuditResult.DENIED, concierge_ref="invalid_id",
                    concierge_reason="invalid_request_id",
                ))
                audit_store.record(now, session.username, "view", "invalid_id", outcome="invalid", note="invalid_request_id")
                rejection = HTTPException(400, "工单 ID 格式无效。")
        if rejection is not None:
            raise rejection
        if client is None:
            with auth.store.locked(), audit_store._lock:
                now = int(auth.clock())
                audit_store.record(now, session.username, "view", request_id, outcome="unavailable", note="channel_not_configured")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.CONCIERGE_VIEW, session.username,
                    result=AuditResult.DENIED, concierge_ref=request_id,
                    concierge_reason="channel_not_configured",
                ))
            raise HTTPException(503, "人工礼宾通道未接入。")
        try:
            item = client.detail(session.username, request_id)
        except ConciergeNotFound:
            with auth.store.locked(), audit_store._lock:
                now = int(auth.clock())
                audit_store.record(now, session.username, "view", request_id, outcome="not_found")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.CONCIERGE_VIEW, session.username,
                    result=AuditResult.DENIED, concierge_ref=request_id,
                    concierge_reason="not_found",
                ))
            raise HTTPException(404, "找不到该礼宾工单。") from None
        except ConciergeUnavailable:
            with auth.store.locked(), audit_store._lock:
                now = int(auth.clock())
                audit_store.record(now, session.username, "view", request_id, outcome="unavailable")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.CONCIERGE_VIEW, session.username,
                    result=AuditResult.DENIED, concierge_ref=request_id,
                    concierge_reason="channel_unavailable",
                ))
            raise HTTPException(503, "人工礼宾通道暂不可用。") from None
        with auth.store.locked(), audit_store._lock:
            now = int(auth.clock())
            audit_store.record(now, session.username, "view", request_id, outcome="success")
            auth.store.append_audit(AuditEvent(
                now, AuditAction.CONCIERGE_VIEW, session.username,
                result=AuditResult.SUCCESS, concierge_ref=request_id,
            ))
        return _detail_page(session, item, can_write=session.role in CONCIERGE_WRITE_ROLES)

    @app.post(PATH + "/{request_id}/transitions")
    async def concierge_transition(request_id: str, request: Request) -> Response:
        fields = await read_form(request, origin, _TRANSITION_FORM)
        token = session_token(request)

        def execute() -> Response:
            rejection: Exception | None = None
            with auth.store.locked(), audit_store._lock:
                session = auth.require_session(token, csrf=fields["csrf"])
                if session.role not in CONCIERGE_WRITE_ROLES:
                    now = int(auth.clock())
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.CONCIERGE_ADVANCE, session.username,
                        result=AuditResult.DENIED, concierge_ref="transition",
                        concierge_reason="role_not_allowed",
                    ))
                    audit_store.record(
                        now, session.username, "advance", "transition",
                        outcome="denied", note="role_not_allowed",
                    )
                    rejection = AccessDenied()
                elif not REQUEST_ID_RE.fullmatch(request_id):
                    now = int(auth.clock())
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.CONCIERGE_ADVANCE, session.username,
                        result=AuditResult.DENIED, concierge_ref="invalid_id",
                        concierge_reason="invalid_request_id",
                    ))
                    audit_store.record(
                        now, session.username, "advance", "invalid_id",
                        outcome="invalid", note="invalid_request_id",
                    )
                    rejection = HTTPException(400, "工单 ID 格式无效。")
            if rejection is not None:
                raise rejection

            target = fields["target"].strip()
            if target not in STAFF_TARGETS:
                with auth.store.locked(), audit_store._lock:
                    now = int(auth.clock())
                    audit_store.record(now, session.username, "advance", request_id, outcome="invalid", note="invalid_target")
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.CONCIERGE_ADVANCE, session.username,
                        result=AuditResult.DENIED, concierge_ref=request_id,
                        concierge_reason="invalid_target",
                    ))
                raise HTTPException(400, "非法目标状态。")

            try:
                evidence = validate_nonblank_text(fields["evidence_body"], 2000)
                quote = None
                escort = None
                q_amt = fields["quote_amount_minor"].strip()
                q_en = fields["quote_instructions_en"].strip()
                q_zh = fields["quote_instructions_zh"].strip()
                e_name = fields["escort_display_name"].strip()
                e_time = fields["arrival_local_time"].strip()
                e_place = fields["arrival_place"].strip()
                if target == "quoted":
                    if e_name or e_time or e_place:
                        raise ConciergeError("unexpected_escort")
                    quote = validate_quote_input(q_amt, q_en, q_zh)
                elif target == "arranged":
                    if q_amt or q_en or q_zh:
                        raise ConciergeError("unexpected_quote")
                    escort = validate_escort_input(e_name, e_time, e_place)
                elif q_amt or q_en or q_zh or e_name or e_time or e_place:
                    raise ConciergeError("unexpected_payload")
            except ConciergeError as exc:
                reason = scrub_note(str(exc)) or "invalid_input"
                with auth.store.locked(), audit_store._lock:
                    now = int(auth.clock())
                    audit_store.record(
                        now, session.username, "advance", request_id,
                        target_state=target, outcome="invalid", note=reason,
                    )
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.CONCIERGE_ADVANCE, session.username,
                        result=AuditResult.DENIED, concierge_ref=request_id,
                        concierge_reason=reason,
                    ))
                raise HTTPException(400, f"参数校验未通过：{reason}") from None

            reason_summary = scrub_note(f"{target}: {evidence}") or target
            if client is None:
                with auth.store.locked(), audit_store._lock:
                    now = int(auth.clock())
                    audit_store.record(
                        now, session.username, "advance", request_id,
                        target_state=target, outcome="unavailable", note="channel_not_configured",
                    )
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.CONCIERGE_ADVANCE, session.username,
                        result=AuditResult.DENIED, concierge_ref=request_id,
                        concierge_reason="channel_not_configured",
                    ))
                raise HTTPException(503, "人工礼宾通道未接入。")

            try:
                client.advance(
                    session.username, request_id, target, evidence,
                    quote=quote, escort=escort,
                )
            except ConciergeNotFound:
                err_out, err_code, err_status, err_msg = "not_found", "not_found", 404, "找不到该礼宾工单。"
            except ConciergeFeatureDisabled:
                err_out, err_code, err_status, err_msg = "denied", "feature_disabled", 404, "礼宾功能开关未开启。"
            except ConciergeConflict:
                err_out, err_code, err_status, err_msg = "conflict", "invalid_transition", 409, "当前状态不允许此迁移，请刷新重试。"
            except ConciergeError as exc:
                err_out = "invalid"
                err_code = scrub_note(str(exc)) or "invalid_input"
                err_status = 400
                err_msg = "提交参数或凭证不符合要求。"
            except (ConciergeOutcomeUnknown, ConciergeUnavailable):
                err_out, err_code, err_status, err_msg = (
                    "unknown_outcome",
                    "outcome_unknown_reconcile",
                    503,
                    "写操作结果未知：请刷新原单并核对 CJ 侧审计记录，切勿盲目重试。",
                )
            else:
                with auth.store.locked(), audit_store._lock:
                    now = int(auth.clock())
                    audit_store.record(
                        now, session.username, "advance", request_id,
                        target_state=target, outcome="success", note=reason_summary,
                    )
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.CONCIERGE_ADVANCE, session.username,
                        result=AuditResult.SUCCESS, concierge_ref=request_id,
                        concierge_reason=reason_summary,
                    ))
                return RedirectResponse(f"{PATH}/{request_id}", status_code=303)

            with auth.store.locked(), audit_store._lock:
                now = int(auth.clock())
                audit_store.record(
                    now, session.username, "advance", request_id,
                    target_state=target, outcome=err_out, note=err_code,
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.CONCIERGE_ADVANCE, session.username,
                    result=AuditResult.DENIED, concierge_ref=request_id,
                    concierge_reason=err_code,
                ))
            raise HTTPException(err_status, err_msg)

        return await to_thread(execute)

    @app.post(PATH + "/{request_id}/clear-note")
    async def concierge_clear_note(request_id: str, request: Request) -> Response:
        fields = await read_form(request, origin, ("csrf",))
        token = session_token(request)

        def execute() -> Response:
            rejection: Exception | None = None
            with auth.store.locked(), audit_store._lock:
                session = auth.require_session(token, csrf=fields["csrf"])
                if session.role not in CONCIERGE_WRITE_ROLES:
                    now = int(auth.clock())
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.CONCIERGE_CLEAR_NOTE, session.username,
                        result=AuditResult.DENIED, concierge_ref="clear_note",
                        concierge_reason="role_not_allowed",
                    ))
                    audit_store.record(
                        now, session.username, "clear_note", "clear_note",
                        outcome="denied", note="role_not_allowed",
                    )
                    rejection = AccessDenied()
                elif not REQUEST_ID_RE.fullmatch(request_id):
                    now = int(auth.clock())
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.CONCIERGE_CLEAR_NOTE, session.username,
                        result=AuditResult.DENIED, concierge_ref="invalid_id",
                        concierge_reason="invalid_request_id",
                    ))
                    audit_store.record(
                        now, session.username, "clear_note", "invalid_id",
                        outcome="invalid", note="invalid_request_id",
                    )
                    rejection = HTTPException(400, "工单 ID 格式无效。")
            if rejection is not None:
                raise rejection

            if client is None:
                with auth.store.locked(), audit_store._lock:
                    now = int(auth.clock())
                    audit_store.record(
                        now, session.username, "clear_note", request_id,
                        outcome="unavailable", note="channel_not_configured",
                    )
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.CONCIERGE_CLEAR_NOTE, session.username,
                        result=AuditResult.DENIED, concierge_ref=request_id,
                        concierge_reason="channel_not_configured",
                    ))
                raise HTTPException(503, "人工礼宾通道未接入。")

            try:
                client.clear_note(session.username, request_id)
            except ConciergeNotFound:
                err_out, err_code, err_status, err_msg = "not_found", "not_found", 404, "找不到该礼宾工单。"
            except ConciergeError:
                err_out, err_code, err_status, err_msg = "invalid", "no_note_to_clear", 400, "该工单没有可清空的内部备注。"
            except (ConciergeOutcomeUnknown, ConciergeUnavailable):
                err_out, err_code, err_status, err_msg = (
                    "unknown_outcome",
                    "outcome_unknown_reconcile",
                    503,
                    "清空备注结果未知：请刷新原单并核对 CJ 侧审计记录。",
                )
            else:
                with auth.store.locked(), audit_store._lock:
                    now = int(auth.clock())
                    audit_store.record(
                        now, session.username, "clear_note", request_id,
                        outcome="success", note="note_cleared",
                    )
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.CONCIERGE_CLEAR_NOTE, session.username,
                        result=AuditResult.SUCCESS, concierge_ref=request_id,
                        concierge_reason="note_cleared",
                    ))
                return RedirectResponse(f"{PATH}/{request_id}", status_code=303)

            with auth.store.locked(), audit_store._lock:
                now = int(auth.clock())
                audit_store.record(
                    now, session.username, "clear_note", request_id,
                    outcome=err_out, note=err_code,
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.CONCIERGE_CLEAR_NOTE, session.username,
                    result=AuditResult.DENIED, concierge_ref=request_id,
                    concierge_reason=err_code,
                ))
            raise HTTPException(err_status, err_msg)

        return await to_thread(execute)
