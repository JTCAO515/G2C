"""Overview dashboard (`/`) rendering real ops metrics and operational todo links (OW2 #3566).

Never fabricates synthetic KPI numbers. When `JT_WORKBENCH_OPS_METRICS_SOCKET` is unconfigured or the
socket refuses/times out, the dashboard honestly displays "香港只读指标通道未接入 / 暂不可用" while
still surfacing live local counts from `cj_fact`, `picks_store`, and `early_access_store`.
"""
from __future__ import annotations

from datetime import UTC
from html import escape
from zoneinfo import ZoneInfo

from fastapi.responses import HTMLResponse

from . import daily_questions, facts_console, knowledge_console, pages
from .ops_metrics import OverviewSnapshot
from .rbac import (
    DASHBOARD_READ_ROLES,
    EARLY_ACCESS_READ_ROLES,
    FACTS_READ_ROLES,
    KNOWLEDGE_READ_ROLES,
    PICKS_READ_ROLES,
    ROLE_DESCRIPTIONS,
    ROLE_LABELS,
)
from .store import Session

_TIMEZONE = ZoneInfo("Asia/Shanghai")

_BACKUP_LABELS = {
    "ok": ("健康", "pk-badge-ok"),
    "stale": ("已超期（>36h）", "pk-badge-danger"),
    "incomplete": ("未完成", "pk-badge-warn"),
    "unknown": ("未接入 / 未知", ""),
}


def _fmt_num(value: int | None) -> str:
    return "暂不可用" if value is None else f"{value:,}"


def _fmt_usd(value: float | None, *, priced: bool) -> str:
    if not priced:
        return "未配置单价"
    return "暂不可用" if value is None else f"${value:.4f}"


def _fmt_pct(value: float | None) -> str:
    return "暂不可用" if value is None else f"{value:.2f}%"


def _fmt_ms(value: float | None) -> str:
    return "暂不可用" if value is None else f"{value:.1f} ms"


def render_dashboard_page(
    session: Session,
    *,
    metrics_configured: bool,
    snapshot: OverviewSnapshot | None,
    facts_counts: dict[str, int] | None,
    picks_pending: tuple[int, int] | None,
    early_access_pending: int | None,
    demo_routes: bool,
    picks_desk: bool,
    facts_desk: bool,
    early_access_desk: bool,
    knowledge_counts: dict[str, int] | None = None,
    knowledge_desk: bool = True,
    dq_report: daily_questions.DailyThreeQuestions | None = None,
) -> HTMLResponse:
    role_label = ROLE_LABELS.get(session.role, session.role.value)
    role_desc = ROLE_DESCRIPTIONS.get(session.role, "")
    ctx = pages._NAV_CONTEXT.get() or pages.NavContext(
        path="/",
        demo_routes=demo_routes,
        picks_desk=picks_desk,
        facts_desk=facts_desk,
        knowledge_desk=knowledge_desk,
        early_access_desk=early_access_desk,
    )
    sections_html = []
    for group_title, items in pages._nav_groups(session, ctx):
        if group_title == "概览":
            continue
        cards = "".join(
            f'<a class="panel wb-home-card" href="{escape(url, quote=True)}">'
            f'<strong>{escape(label)} →</strong><span>{escape(note)}</span></a>'
            for url, label, note in items
        )
        sections_html.append(
            f'<section class="wb-home-section"><h2>{escape(group_title)}</h2>'
            f'<div class="wb-home-grid">{cards}</div></section>'
        )

    # Operational todo cards (real local state only, RBAC-gated links).
    todo_cards: list[str] = []
    if knowledge_desk and session.role in KNOWLEDGE_READ_ROLES:
        if knowledge_counts is not None:
            kc = knowledge_counts
            has_triage = kc.get("freshness_alerts", 0) > 0 or kc.get("conflicts_entries", 0) > 0
            warn_cls = " dash-todo-warn" if has_triage else ""
            triage_extra = (
                f' · 冲突 {kc["conflicts_entries"]} 条 · 待复核 {kc["recheck_entries"]} 条'
                if "conflicts_entries" in kc
                else ""
            )
            todo_cards.append(
                f'<a class="panel dash-todo{warn_cls}" href="{knowledge_console.PATH}">'
                f'<span class="dash-todo-title">知识库全景（只读治理中心）</span>'
                f'<strong>{kc["cities"]} 城 · {kc["places"]} 地点 · {kc["bookings"]} 预约规则</strong>'
                f'<span class="fc-sub">专项条目 {kc["all_domain_entries"]} 条 · 到期预警 {kc["freshness_alerts"]} 条{triage_extra} →</span></a>'
            )
        else:
            todo_cards.append(
                f'<a class="panel dash-todo" href="{knowledge_console.PATH}">'
                f'<span class="dash-todo-title">知识库全景（只读治理中心）</span>'
                f'<strong>暂不可用</strong><span class="fc-sub">进入知识库全景中心 →</span></a>'
            )
    if facts_desk and session.role in FACTS_READ_ROLES:
        if facts_counts is not None:
            todo_cards.append(
                f'<a class="panel dash-todo dash-todo-warn" href="{facts_console.PATH}">'
                f'<span class="dash-todo-title">官方事实保鲜（cj_fact）</span>'
                f'<strong>已过期 {facts_counts["expired"]} · 7 天内到期 {facts_counts["expiring"]}</strong>'
                f'<span class="fc-sub">共 {facts_counts["total"]} 张规则卡（超宽限 {facts_counts["hard_expired"]}） →</span></a>'
            )
        else:
            todo_cards.append(
                f'<a class="panel dash-todo" href="{facts_console.PATH}">'
                f'<span class="dash-todo-title">官方事实保鲜（cj_fact）</span>'
                f'<strong>暂不可用</strong><span class="fc-sub">查看规则集状态 →</span></a>'
            )
    if picks_desk and session.role in PICKS_READ_ROLES and picks_pending is not None:
        req_n, tkt_n = picks_pending
        todo_cards.append(
            f'<a class="panel dash-todo" href="/admin/picks/corrections">'
            f'<span class="dash-todo-title">Lio\'s Picks 待复核与工单</span>'
            f'<strong>待复核 {req_n} · 开放纠错 {tkt_n}</strong>'
            f'<span class="fc-sub">前往门店核实复核队列 →</span></a>'
        )
    if early_access_desk and session.role in EARLY_ACCESS_READ_ROLES and early_access_pending is not None:
        todo_cards.append(
            f'<a class="panel dash-todo" href="/admin/early-access">'
            f'<span class="dash-todo-title">Early Access 待审批线索</span>'
            f'<strong>待审 {early_access_pending} 条</strong>'
            f'<span class="fc-sub">进入审批闭环队列 →</span></a>'
        )

    todo_section = (
        f'<section class="wb-home-section"><h2>运营待办联动</h2>'
        f'<div class="dash-todo-grid">{"".join(todo_cards)}</div></section>'
        if todo_cards else ""
    )

    # Metrics section (shown to DASHBOARD_READ_ROLES only; strictly honest fail-closed degradation).
    metrics_section = ""
    if session.role in DASHBOARD_READ_ROLES:
        if not metrics_configured:
            metrics_section = '''
              <section class="wb-home-section" aria-label="全局经营与 AI 成本指标">
                <h2>全局经营与 AI Token 成本驾驶舱</h2>
                <div class="panel dash-unavailable" role="status">
                  <strong>香港只读指标通道未接入</strong>
                  <p class="muted">当前未配置 <code>JT_WORKBENCH_OPS_METRICS_SOCKET</code>（默认关闭）。接入 <code>OPS-METRICS.1</code> 只读 Unix Socket 后展示真实 DAU/WAU、注册激活漏斗、对话量、各模型 Token 消耗与估算成本、API 错误率/P95 延迟及日备健康度。本页绝不展示假数据或硬编码占位指标。</p>
                </div>
              </section>'''
        elif snapshot is None:
            metrics_section = '''
              <section class="wb-home-section" aria-label="全局经营与 AI 成本指标">
                <h2>全局经营与 AI Token 成本驾驶舱</h2>
                <div class="panel dash-unavailable dash-unavailable-err" role="alert">
                  <strong>香港只读指标通道暂不可用</strong>
                  <p class="muted">已配置指标通道但读取超时或被拒绝（fail-closed）。请检查宿主机 <code>ops_metrics_socket</code> 服务状态与权限后刷新，本页不会回退为合成数据。</p>
                </div>
              </section>'''
        else:
            gen_str = snapshot.generated_at.astimezone(_TIMEZONE).strftime("%Y-%m-%d %H:%M:%S")
            bkp_label, bkp_cls = _BACKUP_LABELS.get(snapshot.backup_status, ("未知", ""))
            bkp_detail = f"{snapshot.backup_last_day or '—'} · {snapshot.backup_state or '—'}"
            if snapshot.backup_last_updated_at is not None:
                bkp_detail += f" · 更新于 {snapshot.backup_last_updated_at.astimezone(_TIMEZONE).strftime('%m-%d %H:%M')}"
            model_rows = ""
            if snapshot.by_model is not None:
                model_rows = "".join(
                    f'<tr><td><code>{escape(m.model)}</code></td>'
                    f'<td>{m.calls_24h:,} / {m.calls_7d:,}</td>'
                    f'<td>{m.input_tokens_24h + m.output_tokens_24h:,} '
                    f'<span class="fc-sub">({m.input_tokens_24h:,} in / {m.output_tokens_24h:,} out / {m.cached_tokens_24h:,} cache)</span></td>'
                    f'<td>{m.input_tokens_7d + m.output_tokens_7d:,}</td>'
                    f'<td>{_fmt_usd(m.estimated_cost_usd_24h, priced=snapshot.pricing_configured)}</td>'
                    f'<td>{_fmt_usd(m.estimated_cost_usd_7d, priced=snapshot.pricing_configured)}</td></tr>'
                    for m in snapshot.by_model
                ) or '<tr><td colspan="6">近 7 天暂无模型调用 trace 记录。</td></tr>'
                llm_table = f'''
                  <div class="panel table-panel dash-model-table">
                    <div class="fc-count"><strong>各模型 Token 消耗与估算成本</strong>（仅聚合数值列，零聊天明文）</div>
                    <div class="wb-table-scroll"><table><thead><tr>
                      <th scope="col">模型</th><th scope="col">调用数（24h / 7d）</th>
                      <th scope="col">24h Token</th><th scope="col">7d Token</th>
                      <th scope="col">24h 估算成本</th><th scope="col">7d 估算成本</th>
                    </tr></thead><tbody>{model_rows}</tbody></table></div>
                  </div>'''
            else:
                llm_table = '<div class="panel"><p class="muted"><code>cj_lio_turn_trace</code> 暂不可用，未显示 Token 明细。</p></div>'

            metrics_section = f'''
              <section class="wb-home-section" aria-label="全局经营与 AI 成本指标">
                <div class="dash-head">
                  <h2>全局经营与 AI Token 成本驾驶舱</h2>
                  <span class="muted">快照时间（北京时间）：<time>{gen_str}</time></span>
                </div>
                <dl class="fc-kpis">
                  <div class="panel fc-kpi"><dt>DAU（当日 BJ） / WAU（7d）</dt><dd>{_fmt_num(snapshot.dau_24h)}<small>/ {_fmt_num(snapshot.wau_7d)}</small></dd></div>
                  <div class="panel fc-kpi"><dt>对话轮数（当日 / 7d）</dt><dd>{_fmt_num(snapshot.turns_24h)}<small>/ {_fmt_num(snapshot.turns_7d)}</small></dd></div>
                  <div class="panel fc-kpi"><dt>注册激活漏斗（池 / 绑 / 首轮）</dt><dd>{_fmt_num(snapshot.pool_total)}<small>{_fmt_num(snapshot.pool_bound)} / {_fmt_num(snapshot.first_turn_users)}</small></dd></div>
                  <div class="panel fc-kpi"><dt>24h Token 总耗 / 估算成本</dt><dd>{_fmt_num(snapshot.total_tokens_24h)}<small>{_fmt_usd(snapshot.total_estimated_cost_usd_24h, priced=snapshot.pricing_configured)}</small></dd></div>
                  <div class="panel fc-kpi"><dt>单活跃用户日成本（估算）</dt><dd>{_fmt_usd(snapshot.cost_per_active_user_usd_24h, priced=snapshot.pricing_configured)}</dd></div>
                  <div class="panel fc-kpi"><dt>API 错误率 / P95 延迟（24h）</dt><dd>{_fmt_pct(snapshot.api_error_rate_pct_24h)}<small>{_fmt_ms(snapshot.api_p95_duration_ms_24h)}</small></dd></div>
                  <div class="panel fc-kpi"><dt>最新日备健康度</dt><dd><span class="pk-badge {bkp_cls}">{escape(bkp_label)}</span></dd><dd class="fc-sub">{escape(bkp_detail)}</dd></div>
                </dl>
                <div class="panel dash-funnel">
                  <span><strong>账号池细分：</strong>待绑定 {_fmt_num(snapshot.pool_unbound)} · 已绑定 {_fmt_num(snapshot.pool_bound)} · 近 7d 新绑 {_fmt_num(snapshot.activated_7d)} · 已退役 {_fmt_num(snapshot.pool_retired)}</span>
                  <span><strong>24h 请求总数：</strong>{_fmt_num(snapshot.api_total_requests_24h)}（5xx/无响应 {_fmt_num(snapshot.api_error_requests_24h)}）</span>
                </div>
                {llm_table}
              </section>'''

    mode_note = (
        '<p class="notice" role="status">生产模式已默认隐藏未接真业务的合成演练页面（待办队列 / 案件 / 运营台）。</p>'
        if not ctx.demo_routes
        else '<p class="muted">当前处于本地演练模式，合成演练路由仅限本机验证使用。</p>'
    )
    dq_section = (
        daily_questions.render_daily_questions_section(dq_report, json_url="/admin/daily-questions.json")
        if (dq_report is not None and session.role in DASHBOARD_READ_ROLES) else ""
    )
    return pages.page(
        "经营驾驶舱",
        f'''
        <section class="panel wb-home-hero">
          <div class="pk-kicker">Go2China Workbench 2.0 · OW2</div>
          <h1>经营与 AI 成本驾驶舱</h1>
          <p>当前角色 <strong>{escape(role_label)}</strong> — {escape(role_desc)}</p>
          {mode_note}
        </section>
        {metrics_section}
        {dq_section}
        {todo_section}
        {''.join(sections_html)}
        ''',
        session=session,
        picks_desk=picks_desk or ctx.picks_desk,
    )
