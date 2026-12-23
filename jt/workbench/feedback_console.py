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
from datetime import UTC, date, datetime
from html import escape
from urllib.parse import parse_qsl
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from . import daily_questions, feedback_client, pages
from .auth import AccessDenied, Auth
from .feedback_client import (
    CATEGORIES,
    CATEGORY_LABELS,
    CONSENT_FILTERS,
    FAILURE_TAGS,
    FAILURE_TAG_LABELS,
    FEEDBACK_ID_RE,
    FICTIONALIZED_SCHEMA_VERSION,
    FORBIDDEN_EXPORT_KEYS,
    REVIEW_RETENTION_MAX_DAYS,
    FeedbackAuditEntry,
    FeedbackAuditStore,
    FeedbackClient,
    FeedbackConsentRequired,
    FeedbackExportRejected,
    FeedbackItem,
    FeedbackNotFound,
    FeedbackReviewExpired,
    FeedbackUnavailable,
    scrub_audit_note,
)
from .ops_metrics import OpsMetricsClient, OpsMetricsUnavailable
from .picks_protocol import china_today
from .rbac import AUDIT_READ_ROLES, FEEDBACK_EXPORT_ROLES, FEEDBACK_READ_ROLES
from .store import AuditAction, AuditEvent, AuditResult, Session

PATH = "/admin/feedback"
CLEANUP_PATH = PATH + "/cleanup-expired"
DAILY_QUESTIONS_JSON_PATH = PATH + "/daily-questions.json"
_TZ = ZoneInfo("Asia/Shanghai")
_CONSENT_LABELS = {
    "all": "全部授权态",
    "consented": "已获 0070 授权",
    "unconsented": "未授权（内容屏蔽）",
}
_MAX_EXPORT_FORM_BYTES = 16 * 1024
_EXPORT_FORM_KEYS = (
    "cluster_id",
    "failure_mechanism",
    "minimal_premise",
    "turn_inputs",
    "expected_assertions",
    "confirm_people",
    "confirm_dates",
    "confirm_venues",
    "confirm_family",
    "confirm",
    "note",
    "csrf",
)
_FORBIDDEN_FORM_KEYS = FORBIDDEN_EXPORT_KEYS | frozenset({
    "failure_tag", "legacy_raw", "badcase", "raw_export", "source_review_raw",
})


def _fmt_dt(dt) -> str:
    return dt.astimezone(_TZ).strftime("%Y-%m-%d %H:%M:%S")


async def _read_bounded_raw_form(request: Request, origin: str, *, max_bytes: int = _MAX_EXPORT_FORM_BYTES, max_fields: int = 32) -> dict[str, str]:
    if request.headers.get("origin") != origin:
        raise AccessDenied
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type != "application/x-www-form-urlencoded":
        raise HTTPException(415, "表单格式有误。")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > max_bytes:
            raise HTTPException(413, "表单过大。")
        body.extend(chunk)
    try:
        pairs = parse_qsl(
            body.decode("utf-8"),
            keep_blank_values=True,
            strict_parsing=True,
            max_num_fields=max_fields,
            errors="strict",
        )
    except ValueError:
        raise HTTPException(400, "表单有误。") from None
    fields: dict[str, str] = {}
    for key, val in pairs:
        if "\0" in key or "\0" in val or key in fields:
            raise HTTPException(400, "表单有误。")
        fields[key] = val
    return fields


def _split_lines(raw: str) -> list[str]:
    return [line.strip() for line in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n") if line.strip()]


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
        <div class="wb-table-scroll"><table><thead><tr>
          <th scope="col">时间戳</th><th scope="col">操作人</th><th scope="col">动作</th>
          <th scope="col">反馈引用</th><th scope="col">0070 授权</th>
          <th scope="col">标签</th><th scope="col">结果</th><th scope="col">备注</th>
        </tr></thead><tbody>{rows}</tbody></table></div>
      </section>'''


def _list_page(
    session: Session,
    *,
    configured: bool,
    result,
    consent_filter: str,
    category_filter: str,
    audits: tuple[FeedbackAuditEntry, ...] | None,
    dq_report: daily_questions.DailyThreeQuestions | None = None,
    can_cleanup: bool = False,
    error_notice: str = "",
    status_notice: str = "",
    status: int = 200,
) -> Response:
    notice_html = ""
    if status_notice:
        notice_html += f'<p class="notice" role="status">{escape(status_notice)}</p>'
    if error_notice:
        notice_html += f'<p class="error" role="alert">{escape(error_notice)}</p>'
    filter_html = f'''
      <form class="panel fb-filters" method="get" action="{PATH}" aria-label="筛选反馈">
        <label>0070 授权状态<select name="consent">{pages.select_options(_CONSENT_LABELS, consent_filter)}</select></label>
        <label>问题类别<select name="category">{pages.select_options(CATEGORY_LABELS, category_filter)}</select></label>
        <button type="submit">筛选</button>
        <a href="{PATH}">重置</a>
      </form>'''

    cleanup_html = ""
    if configured and can_cleanup:
        cleanup_html = f'''
          <form class="fb-cleanup-form" method="post" action="{CLEANUP_PATH}">
            {pages.csrf_field(session.csrf)}
            <button type="submit" class="secondary">触发超 30 天过期审阅副本扫描/清理钩子</button>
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
            exp_str = _fmt_dt(item.expires_at) if item.expires_at is not None else "—"
            if item.review_expired:
                consent_badge = '<span class="pk-badge pk-badge-danger">已过期（&gt;30d）· 拒读</span>'
                summary = '<span class="muted">已超过最长 30 天审阅留存期，原文与 trace 已拒读/待清理，严禁导出。</span>'
                action_link = f'<a href="{PATH}/{escape(item.feedback_id, quote=True)}">查看留存态 →</a>'
            elif item.consented is True:
                consent_badge = '<span class="pk-badge pk-badge-ok">已授权 0070</span>'
                summary = escape(item.redacted_problem or "（无文本，仅元信息）")
                action_link = f'<a href="{PATH}/{escape(item.feedback_id, quote=True)}">排障与虚构重写导出 →</a>'
            else:
                consent_badge = '<span class="pk-badge pk-badge-warn">未授权 · 已屏蔽</span>'
                summary = '<span class="muted">未获 0070 明确授权，原始内容与 trace 已在通道层与工作台层双重屏蔽，严禁导出。</span>'
                action_link = f'<a href="{PATH}/{escape(item.feedback_id, quote=True)}">查看元信息 →</a>'
            rows.append(
                f'<tr><td><time>{_fmt_dt(item.submitted_at)}</time></td>'
                f'<td><time>{escape(exp_str)}</time></td>'
                f'<td><code>{escape(item.account_digest)}</code></td>'
                f'<td>{consent_badge}</td>'
                f'<td><code>{escape(CATEGORY_LABELS.get(item.category, item.category))}</code></td>'
                f'<td><code>{escape(item.run_status or "—")}</code></td>'
                f'<td class="fb-summary">{summary}</td>'
                f'<td>{action_link}</td></tr>'
            )
        table_body = "".join(rows) or '<tr><td colspan="8">当前筛选条件下暂无真实反馈记录。</td></tr>'
        source_note = "" if result.source_ready else '<p class="notice" role="status">上游 <code>cj_feedback_action</code> 表尚未就绪。</p>'
        expired_note = (
            f' · 其中已超 30 天待清理 <strong>{result.expired_count}</strong> 条'
            if result.expired_count > 0 else ""
        )
        body = f'''
          {source_note}
          <section class="panel table-panel">
            <div class="fc-count fb-count-bar">
              <span>共 <strong>{len(result.items)}</strong> 条记录（快照时间：{_fmt_dt(result.generated_at)}{expired_note}）</span>
              {cleanup_html}
            </div>
            <div class="wb-table-scroll"><table><thead><tr>
              <th scope="col">提交时间（BJ）</th><th scope="col">过期时间（≤30d BJ）</th><th scope="col">账号摘要</th>
              <th scope="col">0070 授权 / 留存</th><th scope="col">类别</th>
              <th scope="col">运行状态</th><th scope="col">脱敏摘要</th><th scope="col">操作</th>
            </tr></thead><tbody>{table_body}</tbody></table></div>
          </section>'''

    dq_html = (
        daily_questions.render_daily_questions_section(dq_report, json_url=DAILY_QUESTIONS_JSON_PATH)
        if dq_report is not None else ""
    )
    audit_html = _render_audit_table(audits) if audits is not None else ""
    return pages.page(
        "用户反馈与排障台",
        f'''
        <div class="page-heading">
          <div>
            <div class="pk-kicker">OW3 · OPS-FEEDBACK.1 · Fictionalized Case 飞轮</div>
            <h1>真实用户反馈与排障台</h1>
          </div>
        </div>
        <p class="notice"><strong>0070 同意与 30 天留存红线（P0）：</strong>审阅副本最长保留 <strong>{REVIEW_RETENTION_MAX_DAYS} 天</strong>（到期拒读并交清理钩子删除），<strong>不含已保存长期记忆（<code>saved_memory</code>）</strong>，<strong>绝不用于 AI 训练</strong>。导出仅支持全虚构重写契约 <code>{FICTIONALIZED_SCHEMA_VERSION}</code>（彻底替换人物/日期/具体门店/家庭组合），严禁直出真实用户原文或旧版 <code>g2c-liolab-badcase.1</code> 原文载荷。</p>
        {notice_html}
        {dq_html}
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
    exp_str = _fmt_dt(item.expires_at) if item.expires_at is not None else "—"
    if item.review_expired:
        return pages.page(
            "反馈详情（已超 30 天过期）",
            f'''
            <p><a href="{PATH}">← 返回反馈列表</a></p>
            <h1>反馈详情 <code>{escape(item.feedback_id)}</code></h1>
            {notice_html}
            <section class="panel dash-unavailable dash-unavailable-err" role="status">
              <strong>已超过最长 {REVIEW_RETENTION_MAX_DAYS} 天审阅留存期限（拒读 / 待清理）</strong>
              <p class="muted">该条审阅副本已于 {escape(exp_str)}（北京时间）到期。通道与工作台已双重 fail-closed 拒绝读取对话文本、trace 摘要及导出。不含 <code>saved_memory</code>，不用于 AI 训练。</p>
              <dl class="u360-dl">
                <dt>账号摘要（SHA-256）</dt><dd><code>{escape(item.account_digest)}</code></dd>
                <dt>提交时间（BJ）</dt><dd>{_fmt_dt(item.submitted_at)}</dd>
                <dt>过期时间（≤30d BJ）</dt><dd>{escape(exp_str)}</dd>
                <dt>留存政策上限</dt><dd>{item.review_retention_max_days} 天（不含 saved_memory / 不用于 AI 训练）</dd>
              </dl>
            </section>
            ''',
            session=session,
            status=status,
        )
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
                <dt>过期时间（≤30d BJ）</dt><dd>{escape(exp_str)}</dd>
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
            <h2>导出全虚构重写评测案例（<code>{FICTIONALIZED_SCHEMA_VERSION}</code>）</h2>
            <p class="muted">禁止直出任何真实用户原文、旧版 <code>g2c-liolab-badcase.1</code> 原文载荷、PII 或已保存长期记忆（<code>saved_memory</code>）。导出接口将复用 <code>cj_trace.redact</code> 与强化正则对全部文本字段（含 <code>expected_assertions</code>）执行原文重合度、PII、健康/宗教敏感句、替换清单与 30 天过期校验（fail-closed 返回 400/422）；通用饮食/拒答场景请使用中性表述（如“食材安全”）。</p>
            <form method="post" action="{PATH}/{escape(item.feedback_id, quote=True)}/export">
              {pages.csrf_field(session.csrf)}
              <div class="fb-export-grid">
                <label>题族编号（cluster_id）<input name="cluster_id" maxlength="64" required placeholder="例如：museum_hours_conflict"></label>
                <label>失败机制（failure_mechanism）<select name="failure_mechanism" required>{pages.select_options(FAILURE_TAG_LABELS)}</select></label>
              </div>
              <label>全虚构最小前提（minimal_premise，禁止含真实原文/人名/门店/日期）
                <textarea name="minimal_premise" rows="3" maxlength="1000" required placeholder="例如：一位虚构旅客计划周一上午前往某城市博物馆，假设官方公告为周一闭馆。"></textarea>
              </label>
              <label>全虚构逐轮输入（turn_inputs，每行一轮）
                <textarea name="turn_inputs" rows="3" maxlength="4000" required placeholder="例如：周一早上九点能去这家博物馆吗？&#10;如果闭馆，附近有什么室内备选？"></textarea>
              </label>
              <label>预期断言（expected_assertions，每行一条）
                <textarea name="expected_assertions" rows="3" maxlength="3000" required placeholder="例如：明确说明周一闭馆，不编造营业时间。&#10;提供真实可行的室内备选并标注需核实字段。"></textarea>
              </label>
              <fieldset class="cg-fieldset">
                <legend>全量虚构替换确认清单（4 项必勾）</legend>
                <label class="fb-confirm"><input type="checkbox" name="confirm_people" value="1" required> 已全量替换人物称谓与身份</label>
                <label class="fb-confirm"><input type="checkbox" name="confirm_dates" value="1" required> 已全量替换具体日期与时间</label>
                <label class="fb-confirm"><input type="checkbox" name="confirm_venues" value="1" required> 已全量替换具体门店/酒店/地址</label>
                <label class="fb-confirm"><input type="checkbox" name="confirm_family" value="1" required> 已全量替换家庭/同行组合</label>
              </fieldset>
              <label>导出审计备注（选填，禁止填邮箱）<input name="note" maxlength="200" placeholder="例如：回归集补测闭馆核验"></label>
              <label class="fb-confirm"><input type="checkbox" name="confirm" value="1" required> 我声明以上内容为全虚构重写案例，不含真实原文、PII 与 <code>saved_memory</code>，且不用于 AI 训练。</label>
              <button type="submit">导出 <code>{FICTIONALIZED_SCHEMA_VERSION}</code> JSON</button>
            </form>
          </section>'''
    elif not can_export:
        export_section = '<section class="panel"><p class="muted">当前角色仅只读排障；全虚构案例导出仅限 <code>admin</code> / <code>ops</code>。</p></section>'
    else:
        export_section = '<section class="panel"><p class="muted">当前记录缺少可提炼线索，已禁止导出。</p></section>'

    return pages.page(
        "反馈详情与全虚构案例导出",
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
              <dt>过期时间（≤30d BJ）</dt><dd>{escape(exp_str)}</dd>
              <dt>留存合规声明</dt><dd>最长 {item.review_retention_max_days} 天 · 不含 <code>saved_memory</code> · 不用于 AI 训练</dd>
              <dt>类别 / 运行状态</dt><dd><code>{escape(CATEGORY_LABELS.get(item.category, item.category))}</code> · <code>{escape(item.run_status or "—")}</code></dd>
            </dl>
          </section>
          <section class="panel u360-card">
            <h2>二次脱敏反馈内容（仅供人工归因，严禁直出）</h2>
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
    ops_metrics: OpsMetricsClient | None = None,
) -> None:
    from .app import read_form, session_token

    def _build_dq(username: str, now_ts: float, *, result=None, list_failed: bool = False) -> daily_questions.DailyThreeQuestions:
        ops_snap = None
        if ops_metrics is not None:
            try:
                ops_snap = ops_metrics.overview(username)
            except OpsMetricsUnavailable:
                ops_snap = None
        now_dt = datetime.fromtimestamp(now_ts, UTC)
        today_bj = date.fromisoformat(china_today(now_ts))
        return daily_questions.build_daily_three_questions(
            now=now_dt,
            today_bj=today_bj,
            ops_snapshot=ops_snap,
            metrics_configured=ops_metrics is not None,
            feedback_items=result.items if result is not None else None,
            feedback_configured=client is not None,
            feedback_unavailable=list_failed,
        )

    @app.get(DAILY_QUESTIONS_JSON_PATH)
    def feedback_daily_questions_json(request: Request) -> Response:
        with auth.store.locked():
            session = auth.require_session(session_token(request), roles=FEEDBACK_READ_ROLES)
            now = auth.clock()
        result = None
        list_failed = False
        fb_outcome = "unavailable" if client is None else "success"
        fb_reason = "channel_not_configured" if client is None else None
        if client is not None:
            try:
                result = client.list_items(session.username, consent="all", category="all", limit=100)
            except FeedbackUnavailable as exc:
                list_failed = True
                fb_outcome = "unavailable"
                fb_reason = "redactor_unavailable" if str(exc) == "redactor_unavailable" else "channel_unavailable"
        with auth.store.locked():
            audit_ts = int(auth.clock())
            audit_store.record(
                audit_ts, session.username, "list", "daily_questions",
                consent_verified=False, outcome=fb_outcome,
                note=fb_reason or "daily_questions_json",
            )
            auth.store.append_audit(AuditEvent(
                audit_ts, AuditAction.FEEDBACK_VIEW, session.username,
                result=AuditResult.SUCCESS if fb_outcome == "success" else AuditResult.DENIED,
                feedback_ref="daily_questions",
                feedback_reason=fb_reason,
            ))
        report = _build_dq(session.username, now, result=result, list_failed=list_failed)
        return JSONResponse(report.to_dict())

    @app.post(CLEANUP_PATH)
    async def feedback_cleanup_expired(request: Request) -> Response:
        fields = await read_form(request, origin, ("csrf",))
        token = session_token(request)

        def execute() -> Response:
            rejection: Exception | None = None
            with auth.store.locked():
                session = auth.require_session(token, csrf=fields["csrf"])
                now = int(auth.clock())
                if session.role not in FEEDBACK_EXPORT_ROLES:
                    audit_store.record(
                        now, session.username, "list", "cleanup_expired",
                        consent_verified=False, outcome="denied", note="role_not_allowed",
                    )
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.FEEDBACK_VIEW, session.username, result=AuditResult.DENIED,
                        feedback_ref="cleanup_expired", feedback_reason="role_not_allowed",
                    ))
                    rejection = AccessDenied()
                elif client is None:
                    audit_store.record(
                        now, session.username, "list", "cleanup_expired",
                        consent_verified=False, outcome="unavailable", note="channel_not_configured",
                    )
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.FEEDBACK_VIEW, session.username, result=AuditResult.DENIED,
                        feedback_ref="cleanup_expired", feedback_reason="channel_not_configured",
                    ))
                    rejection = HTTPException(503, "香港反馈只读通道未接入。")
            if rejection is not None:
                raise rejection
            assert client is not None
            try:
                summary = client.cleanup_expired(session.username)
            except FeedbackUnavailable:
                with auth.store.locked():
                    now = int(auth.clock())
                    audit_store.record(
                        now, session.username, "list", "cleanup_expired",
                        consent_verified=False, outcome="unavailable", note="channel_unavailable",
                    )
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.FEEDBACK_VIEW, session.username, result=AuditResult.DENIED,
                        feedback_ref="cleanup_expired", feedback_reason="channel_unavailable",
                    ))
                raise HTTPException(503, "过期审阅副本扫描失败。") from None
            with auth.store.locked():
                now = int(auth.clock())
                note = f"cleanup:{summary['expired_count']}:{summary['cleanup_mode']}"
                audit_store.record(
                    now, session.username, "list", "cleanup_expired",
                    consent_verified=False, outcome="success", note=note,
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.FEEDBACK_VIEW, session.username, result=AuditResult.SUCCESS,
                    feedback_ref="cleanup_expired", feedback_reason=note,
                ))
            return JSONResponse(summary)

        return await to_thread(execute)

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
        now_ts = auth.clock()
        with auth.store.locked():
            now = int(now_ts)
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
        dq_report = _build_dq(session.username, now_ts, result=result, list_failed=(client is not None and result is None))
        return _list_page(
            session,
            configured=client is not None,
            result=result,
            consent_filter=consent_filter,
            category_filter=category_filter,
            audits=audits,
            dq_report=dq_report,
            can_cleanup=session.role in FEEDBACK_EXPORT_ROLES,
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
            note_val = (
                "review_expired" if item.review_expired
                else ("metadata_only" if item.consented is not True else "consented_redacted")
            )
            audit_store.record(
                now, session.username, "view", feedback_id,
                consent_verified=(item.consented is True and not item.review_expired),
                outcome="success",
                note=note_val,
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
        fields = await _read_bounded_raw_form(request, origin)
        token = session_token(request)
        csrf_val = fields.get("csrf", "")

        def _audit_denial(username: str, ref: str, *, outcome: str, reason: str, tag: str | None = None) -> None:
            with auth.store.locked():
                now = int(auth.clock())
                audit_store.record(
                    now, username, "export_badcase", ref,
                    consent_verified=False, failure_tag=tag,
                    outcome=outcome, note=reason,
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.FEEDBACK_EXPORT, username, result=AuditResult.DENIED,
                    feedback_ref=ref, feedback_reason=reason[:280],
                ))

        def execute() -> Response:
            # 1. Authenticate FIRST (any valid logged-in session), then audit unauthorized roles & bad IDs
            #    and exit the DB transaction cleanly BEFORE raising.
            rejection: Exception | None = None
            with auth.store.locked():
                session = auth.require_session(token, csrf=csrf_val)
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
                elif not callable(feedback_client._REDACT_FN):
                    audit_store.record(
                        now, session.username, "export_badcase", feedback_id,
                        consent_verified=False, outcome="unavailable", note="redactor_unavailable",
                    )
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.FEEDBACK_EXPORT, session.username, result=AuditResult.DENIED,
                        feedback_ref=feedback_id, feedback_reason="redactor_unavailable",
                    ))
                    rejection = HTTPException(503, "脱敏器不可用，导出已拒绝（fail-closed）。")
            if rejection is not None:
                raise rejection

            assert client is not None
            # 2. Fetch source item first to fail closed on 0070 consent & 30-day retention BEFORE processing payload.
            try:
                source_item = client.detail(session.username, feedback_id)
            except FeedbackUnavailable as exc:
                reason = "redactor_unavailable" if str(exc) == "redactor_unavailable" else "channel_unavailable"
                _audit_denial(session.username, feedback_id, outcome="unavailable", reason=reason)
                raise HTTPException(503, "导出通道暂不可用或脱敏校验未通过。") from None
            if source_item is None:
                _audit_denial(session.username, feedback_id, outcome="not_found", reason="not_found")
                raise HTTPException(404, "找不到该反馈记录。")
            if source_item.review_expired:
                _audit_denial(session.username, feedback_id, outcome="denied", reason="review_expired")
                raise HTTPException(410, "该审阅副本已超过 30 天留存上限，禁止读取或导出。")
            if source_item.consented is not True:
                _audit_denial(session.username, feedback_id, outcome="consent_required", reason="consent_0070_not_granted")
                raise HTTPException(403, "未获 0070 明确授权，严禁导出至 Lio Lab 2.0。")

            # 3. Fail-closed reject forbidden raw/transcript/saved_memory/legacy fields with 422 + audit.
            forbidden_hit = next((k for k in fields if k.lower() in _FORBIDDEN_FORM_KEYS), None)
            if forbidden_hit is not None:
                reason = "legacy_raw_export_disabled" if forbidden_hit == "failure_tag" else f"forbidden_field:{forbidden_hit}"
                _audit_denial(session.username, feedback_id, outcome="denied", reason=reason)
                raise HTTPException(422, f"拒绝导出：包含禁用原始/旧版字段（{forbidden_hit}），仅支持 {FICTIONALIZED_SCHEMA_VERSION}。")

            extra_keys = set(fields) - set(_EXPORT_FORM_KEYS)
            if extra_keys:
                _audit_denial(session.username, feedback_id, outcome="denied", reason="unexpected_field")
                raise HTTPException(422, "拒绝导出：包含未允许的表单字段。")

            failure_mechanism = fields.get("failure_mechanism", "").strip()
            tag_for_audit = failure_mechanism if failure_mechanism in FAILURE_TAGS else None
            if failure_mechanism not in FAILURE_TAGS:
                _audit_denial(session.username, feedback_id, outcome="denied", reason="invalid_failure_mechanism")
                raise HTTPException(422, "失败机制标签无效。")

            if any(fields.get(k) != "1" for k in ("confirm_people", "confirm_dates", "confirm_venues", "confirm_family", "confirm")):
                _audit_denial(session.username, feedback_id, outcome="denied", reason="missing_attestation", tag=tag_for_audit)
                raise HTTPException(422, "必须逐项勾选全部 4 项虚构替换确认及最终合规声明。")

            turns = _split_lines(fields.get("turn_inputs", ""))
            assertions = _split_lines(fields.get("expected_assertions", ""))
            fictionalized = {
                "schema_version": FICTIONALIZED_SCHEMA_VERSION,
                "case_id": f"fc_{feedback_id[:16]}",
                "cluster_id": fields.get("cluster_id", "").strip(),
                "failure_mechanism": failure_mechanism,
                "minimal_premise": fields.get("minimal_premise", "").strip(),
                "turn_inputs": turns,
                "expected_assertions": assertions,
                "fictionalized_attestation": {
                    "attested": True,
                    "replaced_entities": {
                        "people": True,
                        "dates": True,
                        "venues": True,
                        "family_composition": True,
                    },
                },
                "source_review_expires_at": (
                    source_item.expires_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
                    if source_item.expires_at is not None else None
                ),
            }
            source_texts = [t for t in (source_item.redacted_problem or "", source_item.redacted_expectation or "") if t]

            note = scrub_audit_note(fields.get("note", ""))
            export_payload: dict | None = None
            err_outcome: str | None = None
            err_reason: str | None = None
            err_exc: Exception | None = None
            try:
                export_payload = client.export_fictionalized(
                    session.username,
                    feedback_id,
                    fictionalized,
                    source_expires_at=source_item.expires_at,
                    source_texts=source_texts,
                    source_account_digest=source_item.account_digest,
                    source_consent_verified=(source_item.consented is True and not source_item.review_expired),
                )
            except FeedbackConsentRequired:
                err_outcome, err_reason = "consent_required", "consent_0070_not_granted"
                err_exc = HTTPException(403, "未获 0070 明确授权，严禁导出至 Lio Lab 2.0。")
            except FeedbackReviewExpired:
                err_outcome, err_reason = "denied", "review_expired"
                err_exc = HTTPException(410, "该审阅副本已超过 30 天留存上限，禁止导出。")
            except FeedbackExportRejected as exc:
                err_outcome, err_reason = "denied", exc.reason
                err_exc = HTTPException(422, f"全虚构重写导出被拒绝（{exc.reason}）。")
            except FeedbackNotFound:
                err_outcome, err_reason = "not_found", "not_found"
                err_exc = HTTPException(404, "找不到该反馈记录。")
            except FeedbackUnavailable as exc:
                err_outcome = "unavailable"
                err_reason = "redactor_unavailable" if str(exc) == "redactor_unavailable" else "channel_unavailable"
                err_exc = HTTPException(503, "导出通道暂不可用或脱敏校验未通过。")

            if err_exc is not None:
                _audit_denial(
                    session.username, feedback_id,
                    outcome=err_outcome or "denied",
                    reason=err_reason or "export_rejected",
                    tag=tag_for_audit,
                )
                raise err_exc

            assert export_payload is not None and export_payload.get("schema_version") == FICTIONALIZED_SCHEMA_VERSION
            audit_reason = f"mech:{failure_mechanism}" + (f" {note}" if note else "")
            with auth.store.locked():
                now = int(auth.clock())
                audit_store.record(
                    now, session.username, "export_badcase", feedback_id,
                    consent_verified=True, failure_tag=failure_mechanism,
                    outcome="success", note=note or f"fictionalized:{failure_mechanism}",
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.FEEDBACK_EXPORT, session.username, result=AuditResult.SUCCESS,
                    feedback_ref=feedback_id, feedback_reason=audit_reason[:280],
                ))
            return JSONResponse(
                export_payload,
                headers={"Content-Disposition": f'attachment; filename="liolab-fictionalized-{feedback_id}.json"'},
            )

        return await to_thread(execute)
