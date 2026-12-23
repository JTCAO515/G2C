"""Server-rendered feedback & bad-case export console (`/admin/feedback`, OW3 #3567).

Strictly enforces:
- 0070 chat review consent redline (fail-closed at both socket and workbench layers).
- Auth BEFORE path ID format validation (`auth.require_session()` always runs first).
- Transaction audit rule: every denial audit commits cleanly by exiting `with auth.store.locked()`
  BEFORE raising `AccessDenied` / `HTTPException`.
- Zero fabricated feedback rows when `JT_WORKBENCH_FEEDBACK_SOCKET` is unconfigured or unavailable.
"""
from __future__ import annotations

from asyncio import to_thread
from html import escape
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from . import pages
from .auth import AccessDenied, Auth
from .feedback_client import (
    CATEGORIES,
    CATEGORY_LABELS,
    CONSENT_FILTERS,
    FAILURE_TAGS,
    FAILURE_TAG_LABELS,
    FEEDBACK_ID_RE,
    FeedbackAuditEntry,
    FeedbackAuditStore,
    FeedbackClient,
    FeedbackConsentRequired,
    FeedbackItem,
    FeedbackNotFound,
    FeedbackUnavailable,
    scrub_audit_note,
)
from .rbac import AUDIT_READ_ROLES, FEEDBACK_EXPORT_ROLES, FEEDBACK_READ_ROLES
from .store import AuditAction, AuditEvent, AuditResult, Session

PATH = "/admin/feedback"
_TZ = ZoneInfo("Asia/Shanghai")
_CONSENT_LABELS = {
    "all": "全部授权态",
    "consented": "已获 0070 授权",
    "unconsented": "未授权（内容屏蔽）",
}
_EXPORT_FORM = ("failure_tag", "note", "confirm", "csrf")


def _fmt_dt(dt) -> str:
    return dt.astimezone(_TZ).strftime("%Y-%m-%d %H:%M:%S")


def _render_audit_table(entries: tuple[FeedbackAuditEntry, ...]) -> str:
    if not entries:
        return '<p class="muted">暂无反馈审计记录。</p>'
    rows = "".join(
        f'<tr><td>{e.timestamp}</td><td><code>{escape(e.actor)}</code></td>'
        f'<td><code>{escape(e.action)}</code></td><td><code>{escape(e.feedback_ref)}</code></td>'
        f'<td>{"已验" if e.consent_verified else "未授权"}</td>'
        f'<td><code>{escape(e.failure_tag or "—")}</code></td>'
        f'<td><code>{escape(e.outcome)}</code></td><td>{escape(e.note or "—")}</td></tr>'
        for e in entries
    )
    return f'''
      <section class="panel table-panel fb-audit">
        <div class="fc-count"><strong>最近反馈访问与 Bad-Case 导出审计</strong>（只追加不可篡改，零明文 PII）</div>
        <table><thead><tr>
          <th scope="col">时间戳</th><th scope="col">操作人</th><th scope="col">动作</th>
          <th scope="col">反馈引用</th><th scope="col">0070 授权</th>
          <th scope="col">标签</th><th scope="col">结果</th><th scope="col">备注</th>
        </tr></thead><tbody>{rows}</tbody></table>
      </section>'''


def _list_page(
    session: Session,
    *,
    configured: bool,
    result,
    consent_filter: str,
    category_filter: str,
    audits: tuple[FeedbackAuditEntry, ...] | None,
    error_notice: str = "",
    status: int = 200,
) -> Response:
    notice_html = f'<p class="error" role="alert">{escape(error_notice)}</p>' if error_notice else ""
    filter_html = f'''
      <form class="panel fb-filters" method="get" action="{PATH}" aria-label="筛选反馈">
        <label>0070 授权状态<select name="consent">{pages.select_options(_CONSENT_LABELS, consent_filter)}</select></label>
        <label>问题类别<select name="category">{pages.select_options(CATEGORY_LABELS, category_filter)}</select></label>
        <button type="submit">筛选</button>
        <a href="{PATH}">重置</a>
      </form>'''

    if not configured:
        body = '''
          <section class="panel dash-unavailable" role="status">
            <strong>香港反馈只读通道未接入</strong>
            <p class="muted">当前未配置 <code>JT_WORKBENCH_FEEDBACK_SOCKET</code>（默认关闭）。接入 <code>OPS-FEEDBACK.1</code> 只读 Unix Socket 后展示真实用户反馈与 0070 授权脱敏摘要。本页绝不展示假数据或未授权原文。</p>
          </section>'''
    elif result is None:
        body = '''
          <section class="panel dash-unavailable dash-unavailable-err" role="alert">
            <strong>香港反馈只读通道暂不可用</strong>
            <p class="muted">已配置反馈通道但读取超时或被拒绝（fail-closed）。请检查宿主机 <code>ops_feedback_socket</code> 服务状态与权限，本页不会回退为合成数据。</p>
          </section>'''
    else:
        rows = []
        for item in result.items:
            if item.consented is True:
                consent_badge = '<span class="pk-badge pk-badge-ok">已授权 0070</span>'
                summary = escape(item.redacted_problem or "（无文本，仅元信息）")
                action_link = f'<a href="{PATH}/{escape(item.feedback_id, quote=True)}">排障与导出 →</a>'
            else:
                consent_badge = '<span class="pk-badge pk-badge-warn">未授权 · 已屏蔽</span>'
                summary = '<span class="muted">未获 0070 明确授权，原始内容与 trace 已在通道层与工作台层双重屏蔽，严禁导出。</span>'
                action_link = f'<a href="{PATH}/{escape(item.feedback_id, quote=True)}">查看元信息 →</a>'
            rows.append(
                f'<tr><td><time>{_fmt_dt(item.submitted_at)}</time></td>'
                f'<td><code>{escape(item.account_digest)}</code></td>'
                f'<td>{consent_badge}</td>'
                f'<td><code>{escape(CATEGORY_LABELS.get(item.category, item.category))}</code></td>'
                f'<td><code>{escape(item.run_status or "—")}</code></td>'
                f'<td class="fb-summary">{summary}</td>'
                f'<td>{action_link}</td></tr>'
            )
        table_body = "".join(rows) or '<tr><td colspan="7">当前筛选条件下暂无真实反馈记录。</td></tr>'
        source_note = "" if result.source_ready else '<p class="notice" role="status">上游 <code>cj_feedback_action</code> 表尚未就绪。</p>'
        body = f'''
          {source_note}
          <section class="panel table-panel">
            <div class="fc-count">共 <strong>{len(result.items)}</strong> 条记录（快照时间：{_fmt_dt(result.generated_at)}）</div>
            <table><thead><tr>
              <th scope="col">提交时间（BJ）</th><th scope="col">账号摘要</th>
              <th scope="col">0070 授权</th><th scope="col">类别</th>
              <th scope="col">运行状态</th><th scope="col">脱敏摘要</th><th scope="col">操作</th>
            </tr></thead><tbody>{table_body}</tbody></table>
          </section>'''

    audit_html = _render_audit_table(audits) if audits is not None else ""
    return pages.page(
        "用户反馈与排障台",
        f'''
        <div class="page-heading">
          <div>
            <div class="pk-kicker">OW3 · OPS-FEEDBACK.1 · Lio Lab 2.0 飞轮</div>
            <h1>真实用户反馈与排障台</h1>
          </div>
        </div>
        <p class="notice"><strong>0070 同意红线（P0）：</strong>仅当 <code>cj_lio_chat_review_consent</code> 最新状态为 <code>granted</code> 时才允许读取脱敏摘要并单向导出标准评测病例 JSON（<code>g2c-liolab-badcase.1</code>）；未授权、撤回或缺失条目双重 fail-closed 严禁展示原文或导出。</p>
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
    item: FeedbackItem,
    *,
    can_export: bool,
    error_notice: str = "",
    status: int = 200,
) -> Response:
    notice_html = f'<p class="error" role="alert">{escape(error_notice)}</p>' if error_notice else ""
    if item.consented is not True:
        # Double fail-closed: never render problem, expectation, trace, or export form.
        return pages.page(
            "反馈详情（未授权）",
            f'''
            <p><a href="{PATH}">← 返回反馈列表</a></p>
            <h1>反馈详情 <code>{escape(item.feedback_id)}</code></h1>
            {notice_html}
            <section class="panel dash-unavailable" role="status">
              <strong>未获 0070 授权（内容已屏蔽）</strong>
              <p class="muted">该条反馈所属账号未授予或已撤回 <code>0070_lio_chat_review_consent</code> 授权。工作台与只读通道均已 fail-closed 拒绝返回原始对话、trace 片段与坏案例导出。</p>
              <dl class="u360-dl">
                <dt>账号摘要（SHA-256）</dt><dd><code>{escape(item.account_digest)}</code></dd>
                <dt>提交时间（BJ）</dt><dd>{_fmt_dt(item.submitted_at)}</dd>
                <dt>关联 RUN</dt><dd>{"有" if item.has_source_ref else "无"}</dd>
                <dt>运行状态</dt><dd><code>{escape(item.run_status or "—")}</code></dd>
              </dl>
            </section>
            ''',
            session=session,
            status=status,
        )

    trace_html = '<p class="muted">无关联或已过期/擦除的 trace 摘要。</p>'
    if item.trace_summary:
        t_rows = "".join(
            f'<tr><td><code>{escape(c.kind)}</code></td><td><code>{escape(c.name)}</code></td>'
            f'<td><code>{escape(c.status)}</code></td>'
            f'<td>{c.duration_ms if c.duration_ms is not None else "—"}</td>'
            f'<td>{c.input_tokens if c.input_tokens is not None else "—"} / {c.output_tokens if c.output_tokens is not None else "—"}</td></tr>'
            for c in item.trace_summary
        )
        trace_html = f'''
          <div class="table-panel">
            <table><thead><tr>
              <th scope="col">类型</th><th scope="col">名称</th><th scope="col">状态</th>
              <th scope="col">耗时（ms）</th><th scope="col">Token（in/out）</th>
            </tr></thead><tbody>{t_rows}</tbody></table>
          </div>'''

    if can_export and item.can_export:
        export_section = f'''
          <section class="panel fb-export">
            <h2>单向导出至 Lio Lab 2.0（<code>g2c-liolab-badcase.1</code>）</h2>
            <p class="muted">导出前将再次执行 <code>cj_trace.redact</code> 风格二次脱敏与邮箱掩码校验；输出不含任何用户明文 PII、邮箱或账号标识，且附带 <code>source_consent_verified: true</code>。</p>
            <form method="post" action="{PATH}/{escape(item.feedback_id, quote=True)}/export">
              {pages.csrf_field(session.csrf)}
              <label>失败标签（failure_tag）<select name="failure_tag" required>{pages.select_options(FAILURE_TAG_LABELS)}</select></label>
              <label>导出审计备注（选填，禁止填邮箱）<input name="note" maxlength="200" placeholder="例如：回归集补测闭店核验"></label>
              <label class="fb-confirm"><input type="checkbox" name="confirm" value="1" required> 我确认已核对脱敏摘要无 PII，并仅用于 Lio Lab 2.0 评测回归。</label>
              <button type="submit">一键导出标准评测病例 JSON</button>
            </form>
          </section>'''
    elif not can_export:
        export_section = '<section class="panel"><p class="muted">当前角色仅只读排障；坏案例导出仅限 <code>admin</code> / <code>ops</code>。</p></section>'
    else:
        export_section = '<section class="panel"><p class="muted">当前记录缺少可导出文本，已禁止导出。</p></section>'

    return pages.page(
        "反馈详情与 bad-case 导出",
        f'''
        <p><a href="{PATH}">← 返回反馈列表</a></p>
        <h1>反馈详情 <code>{escape(item.feedback_id)}</code></h1>
        {notice_html}
        <div class="u360-grid">
          <section class="panel u360-card">
            <h2>基础与授权核验</h2>
            <dl class="u360-dl">
              <dt>0070 授权态</dt><dd><span class="pk-badge pk-badge-ok">已授权（granted）</span></dd>
              <dt>授权文本版本</dt><dd><code>{escape(item.consent_text_version or "—")}</code></dd>
              <dt>脱敏规则版本</dt><dd><code>{escape(item.redaction_version)}</code></dd>
              <dt>账号摘要</dt><dd><code>{escape(item.account_digest)}</code></dd>
              <dt>提交时间（BJ）</dt><dd>{_fmt_dt(item.submitted_at)}</dd>
              <dt>类别 / 运行状态</dt><dd><code>{escape(CATEGORY_LABELS.get(item.category, item.category))}</code> · <code>{escape(item.run_status or "—")}</code></dd>
            </dl>
          </section>
          <section class="panel u360-card">
            <h2>二次脱敏反馈内容</h2>
            <p><strong>问题描述：</strong></p>
            <blockquote class="fb-quote">{escape(item.redacted_problem or "—")}</blockquote>
            <p><strong>用户期望：</strong></p>
            <blockquote class="fb-quote">{escape(item.redacted_expectation or "（未填写）")}</blockquote>
          </section>
        </div>
        <section class="panel fb-trace">
          <h2>0069 Trace 脱敏摘要（仅元信息与未过期行）</h2>
          {trace_html}
        </section>
        {export_section}
        ''',
        session=session,
        status=status,
    )


def register_feedback_console(
    app: FastAPI,
    auth: Auth,
    origin: str,
    *,
    client: FeedbackClient | None,
    audit_store: FeedbackAuditStore,
) -> None:
    from .app import read_form, session_token

    @app.get(PATH)
    def feedback_list(request: Request) -> Response:
        with auth.store.locked():
            session = auth.require_session(session_token(request), roles=FEEDBACK_READ_ROLES)
            params = request.query_params
            if len(params.multi_items()) != len(params) or set(params) - {"consent", "category"}:
                now = int(auth.clock())
                audit_store.record(now, session.username, "list", "list", consent_verified=False, outcome="denied", note="invalid_filter")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.FEEDBACK_VIEW, session.username, result=AuditResult.DENIED,
                    feedback_ref="list", feedback_reason="invalid_filter",
                ))
                bad_filter = True
            else:
                bad_filter = False
                consent_filter = params.get("consent", "all")
                category_filter = params.get("category", "all")
                if consent_filter not in CONSENT_FILTERS or category_filter not in CATEGORIES:
                    now = int(auth.clock())
                    audit_store.record(now, session.username, "list", "list", consent_verified=False, outcome="denied", note="invalid_filter")
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.FEEDBACK_VIEW, session.username, result=AuditResult.DENIED,
                        feedback_ref="list", feedback_reason="invalid_filter",
                    ))
                    bad_filter = True
        if bad_filter:
            raise HTTPException(400, "筛选条件有误。")

        result = None
        outcome = "unavailable" if client is None else "success"
        list_reason = "channel_unavailable"
        if client is not None:
            try:
                result = client.list_items(
                    session.username, consent=consent_filter, category=category_filter, limit=50,
                )
            except FeedbackUnavailable as exc:
                result = None
                outcome = "unavailable"
                list_reason = "redactor_unavailable" if str(exc) == "redactor_unavailable" else "channel_unavailable"

        audits: tuple[FeedbackAuditEntry, ...] | None = None
        with auth.store.locked():
            now = int(auth.clock())
            audit_store.record(
                now, session.username, "list", "list",
                consent_verified=False, outcome=outcome,
                note=list_reason if outcome != "success" else f"consent:{consent_filter},category:{category_filter}",
            )
            auth.store.append_audit(AuditEvent(
                now, AuditAction.FEEDBACK_VIEW, session.username,
                result=AuditResult.SUCCESS if outcome == "success" else AuditResult.DENIED,
                feedback_ref="list",
                feedback_reason=None if outcome == "success" else list_reason,
            ))
            if session.role in AUDIT_READ_ROLES:
                audits = audit_store.recent(limit=25)
        return _list_page(
            session,
            configured=client is not None,
            result=result,
            consent_filter=consent_filter,
            category_filter=category_filter,
            audits=audits,
        )

    @app.get(PATH + "/{feedback_id}")
    def feedback_detail(feedback_id: str, request: Request) -> Response:
        # Path auth order: authenticate & authorize FIRST, before validating feedback_id format.
        rejection: Exception | None = None
        with auth.store.locked():
            session = auth.require_session(session_token(request), roles=FEEDBACK_READ_ROLES)
            if not FEEDBACK_ID_RE.fullmatch(feedback_id):
                now = int(auth.clock())
                audit_store.record(
                    now, session.username, "view", "invalid_id",
                    consent_verified=False, outcome="denied", note="invalid_feedback_id",
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.FEEDBACK_VIEW, session.username, result=AuditResult.DENIED,
                    feedback_ref="invalid_id", feedback_reason="invalid_feedback_id",
                ))
                rejection = HTTPException(400, "反馈 ID 格式无效。")
        if rejection is not None:
            raise rejection

        if client is None:
            with auth.store.locked():
                now = int(auth.clock())
                audit_store.record(
                    now, session.username, "view", feedback_id,
                    consent_verified=False, outcome="unavailable", note="channel_not_configured",
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.FEEDBACK_VIEW, session.username, result=AuditResult.DENIED,
                    feedback_ref=feedback_id, feedback_reason="channel_not_configured",
                ))
            raise HTTPException(503, "香港反馈只读通道未接入。")

        item: FeedbackItem | None = None
        err: Exception | None = None
        detail_reason = "channel_unavailable"
        try:
            item = client.detail(session.username, feedback_id)
        except FeedbackUnavailable as exc:
            detail_reason = "redactor_unavailable" if str(exc) == "redactor_unavailable" else "channel_unavailable"
            err = HTTPException(503, "香港反馈只读通道暂不可用。")
        if err is not None:
            with auth.store.locked():
                now = int(auth.clock())
                audit_store.record(
                    now, session.username, "view", feedback_id,
                    consent_verified=False, outcome="unavailable", note=detail_reason,
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.FEEDBACK_VIEW, session.username, result=AuditResult.DENIED,
                    feedback_ref=feedback_id, feedback_reason=detail_reason,
                ))
            raise err
        if item is None:
            with auth.store.locked():
                now = int(auth.clock())
                audit_store.record(
                    now, session.username, "view", feedback_id,
                    consent_verified=False, outcome="not_found", note="not_found",
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.FEEDBACK_VIEW, session.username, result=AuditResult.DENIED,
                    feedback_ref=feedback_id, feedback_reason="not_found",
                ))
            raise HTTPException(404, "找不到该反馈记录。")

        with auth.store.locked():
            now = int(auth.clock())
            audit_store.record(
                now, session.username, "view", feedback_id,
                consent_verified=item.consented is True,
                outcome="success",
                note="metadata_only" if item.consented is not True else "consented_redacted",
            )
            auth.store.append_audit(AuditEvent(
                now, AuditAction.FEEDBACK_VIEW, session.username, result=AuditResult.SUCCESS,
                feedback_ref=feedback_id,
            ))
        return _detail_page(
            session, item, can_export=session.role in FEEDBACK_EXPORT_ROLES,
        )

    @app.post(PATH + "/{feedback_id}/export")
    async def feedback_export(feedback_id: str, request: Request) -> Response:
        fields = await read_form(request, origin, _EXPORT_FORM)
        token = session_token(request)

        def execute() -> Response:
            # 1. Authenticate FIRST (any valid logged-in session), then audit unauthorized roles & bad IDs
            #    and exit the DB transaction cleanly BEFORE raising.
            rejection: Exception | None = None
            with auth.store.locked():
                session = auth.require_session(token, csrf=fields["csrf"])
                now = int(auth.clock())
                if session.role not in FEEDBACK_EXPORT_ROLES:
                    safe_ref = feedback_id if FEEDBACK_ID_RE.fullmatch(feedback_id) else "invalid_id"
                    audit_store.record(
                        now, session.username, "export_badcase", safe_ref,
                        consent_verified=False, outcome="denied", note="role_not_allowed",
                    )
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.FEEDBACK_EXPORT, session.username, result=AuditResult.DENIED,
                        feedback_ref=safe_ref, feedback_reason="role_not_allowed",
                    ))
                    rejection = AccessDenied()
                elif not FEEDBACK_ID_RE.fullmatch(feedback_id):
                    audit_store.record(
                        now, session.username, "export_badcase", "invalid_id",
                        consent_verified=False, outcome="denied", note="invalid_feedback_id",
                    )
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.FEEDBACK_EXPORT, session.username, result=AuditResult.DENIED,
                        feedback_ref="invalid_id", feedback_reason="invalid_feedback_id",
                    ))
                    rejection = HTTPException(400, "反馈 ID 格式无效。")
                elif fields["failure_tag"] not in FAILURE_TAGS:
                    audit_store.record(
                        now, session.username, "export_badcase", feedback_id,
                        consent_verified=False, outcome="denied", note="invalid_failure_tag",
                    )
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.FEEDBACK_EXPORT, session.username, result=AuditResult.DENIED,
                        feedback_ref=feedback_id, feedback_reason="invalid_failure_tag",
                    ))
                    rejection = HTTPException(400, "失败标签无效。")
                elif fields["confirm"] != "1":
                    audit_store.record(
                        now, session.username, "export_badcase", feedback_id,
                        consent_verified=False, outcome="denied", note="confirmation_required",
                    )
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.FEEDBACK_EXPORT, session.username, result=AuditResult.DENIED,
                        feedback_ref=feedback_id, feedback_reason="confirmation_required",
                    ))
                    rejection = HTTPException(400, "请勾选脱敏核对确认。")
                elif client is None:
                    audit_store.record(
                        now, session.username, "export_badcase", feedback_id,
                        consent_verified=False, outcome="unavailable", note="channel_not_configured",
                    )
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.FEEDBACK_EXPORT, session.username, result=AuditResult.DENIED,
                        feedback_ref=feedback_id, feedback_reason="channel_not_configured",
                    ))
                    rejection = HTTPException(503, "香港反馈只读通道未接入。")
            if rejection is not None:
                raise rejection

            assert client is not None
            failure_tag = fields["failure_tag"]
            note = scrub_audit_note(fields["note"])
            export_payload: dict | None = None
            err_outcome: str | None = None
            err_reason: str | None = None
            err_exc: Exception | None = None
            try:
                export_payload = client.export_badcase(session.username, feedback_id, failure_tag)
            except FeedbackConsentRequired:
                err_outcome, err_reason = "consent_required", "consent_0070_not_granted"
                err_exc = HTTPException(403, "未获 0070 明确授权，严禁导出至 Lio Lab 2.0。")
            except FeedbackNotFound:
                err_outcome, err_reason = "not_found", "not_found"
                err_exc = HTTPException(404, "找不到该反馈记录。")
            except FeedbackUnavailable as exc:
                err_outcome = "unavailable"
                err_reason = "redactor_unavailable" if str(exc) == "redactor_unavailable" else "channel_unavailable"
                err_exc = HTTPException(503, "导出通道暂不可用或脱敏校验未通过。")

            if err_exc is not None:
                with auth.store.locked():
                    now = int(auth.clock())
                    audit_store.record(
                        now, session.username, "export_badcase", feedback_id,
                        consent_verified=False, failure_tag=failure_tag,
                        outcome=err_outcome or "denied", note=err_reason,
                    )
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.FEEDBACK_EXPORT, session.username, result=AuditResult.DENIED,
                        feedback_ref=feedback_id, feedback_reason=err_reason,
                    ))
                raise err_exc

            assert export_payload is not None and export_payload.get("source_consent_verified") is True
            audit_reason = f"tag:{failure_tag}" + (f" {note}" if note else "")
            with auth.store.locked():
                now = int(auth.clock())
                audit_store.record(
                    now, session.username, "export_badcase", feedback_id,
                    consent_verified=True, failure_tag=failure_tag,
                    outcome="success", note=note or f"tag:{failure_tag}",
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.FEEDBACK_EXPORT, session.username, result=AuditResult.SUCCESS,
                    feedback_ref=feedback_id, feedback_reason=audit_reason[:280],
                ))
            return JSONResponse(
                export_payload,
                headers={"Content-Disposition": f'attachment; filename="liolab-badcase-{feedback_id}.json"'},
            )

        return await to_thread(execute)
