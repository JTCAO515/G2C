"""Escaped, server-rendered pages with a unified sidebar/topbar shell and self-contained stylesheet."""

import base64
import hashlib
from collections.abc import Callable
from contextvars import ContextVar, Token
from dataclasses import dataclass
from datetime import UTC, datetime
from html import escape
from pathlib import Path

from fastapi.responses import HTMLResponse

from .auth import AccountStatus
from .rbac import (
    ADMIN_ONLY,
    AUDIT_READ_ROLES,
    BETA_READ_ROLES,
    BILLING_READ_ROLES,
    CONCIERGE_READ_ROLES,
    EARLY_ACCESS_READ_ROLES,
    EXPERIMENT_READ_ROLES,
    FACTS_READ_ROLES,
    FEEDBACK_READ_ROLES,
    GROWTH_READ_ROLES,
    KNOWLEDGE_READ_ROLES,
    MARGIN_READ_ROLES,
    OPS_DEMO_ROLES,
    PICKS_READ_ROLES,
    QUEUE_READ_ROLES,
    ROLE_DESCRIPTIONS,
    ROLE_LABELS,
    SWITCH_CATALOGUE_ROLES,
)
from .store import AuditAction, AuditEvent, AuditResult, Role, Session


STYLE = Path(__file__).with_name("workbench.css").read_text(encoding="utf-8")
STYLE += "\n" + Path(__file__).with_name("content_console.css").read_text(encoding="utf-8")
STYLE += "\n" + Path(__file__).with_name("app_review.css").read_text(encoding="utf-8")
STYLE += "\n" + Path(__file__).with_name("picks_console.css").read_text(encoding="utf-8")
STYLE += "\n" + Path(__file__).with_name("facts_console.css").read_text(encoding="utf-8")
STYLE += "\n" + Path(__file__).with_name("knowledge_console.css").read_text(encoding="utf-8")
STYLE += "\n" + Path(__file__).with_name("commerce_console.css").read_text(encoding="utf-8")
STYLE += "\n" + Path(__file__).with_name("margin_experiments.css").read_text(encoding="utf-8")
STYLE_HASH = base64.b64encode(hashlib.sha256(STYLE.encode()).digest()).decode()
CSP = (
    f"default-src 'none'; style-src 'sha256-{STYLE_HASH}'; "
    "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
)
ACTION_LABELS = {
    AuditAction.LOGIN: "登录",
    AuditAction.LOGIN_FAILED: "登录失败",
    AuditAction.LOGOUT: "退出",
    AuditAction.ACCOUNT_CREATED: "创建账号",
    AuditAction.ACCOUNT_DISABLED: "停用账号",
    AuditAction.ACCOUNT_UNLOCKED: "解除锁定",
    AuditAction.ACCOUNT_ENABLED: "启用账号",
    AuditAction.ACCOUNT_DELETED: "删除账号",
    AuditAction.PASSWORD_RESET: "重设密码",
    AuditAction.ROLE_CHANGED: "分配角色",
    AuditAction.TOTP_BOUND: "绑定验证器（历史）",
    AuditAction.TOTP_REBIND_AUTHORIZED: "授权重绑（历史）",
    AuditAction.VIEW: "查看",
    AuditAction.ANNOTATE: "标注",
    AuditAction.EXPORT: "导出评测",
    AuditAction.REVEAL: "揭示",
    AuditAction.DECIDE: "人工决策",
    AuditAction.BETA_ROSTER_EXPORT: "下载外测名单",
    AuditAction.SIGNIN_USER_LOOKUP: "按邮箱查正式账号",
    AuditAction.SIGNIN_SESSIONS_REVOKED: "让正式账号会话失效",
    AuditAction.SIGNIN_ACCOUNT_SUSPENDED: "停用正式账号",
    AuditAction.SIGNIN_ACCOUNT_RESUMED: "恢复正式账号",
    AuditAction.PICKS_PROPOSE: "门店核实 · 提交变更",
    AuditAction.PICKS_PUBLISH: "门店核实 · 复核发布",
    AuditAction.PICKS_REVOKE: "门店核实 · 复核撤章",
    AuditAction.PICKS_REJECT: "门店核实 · 复核驳回",
    AuditAction.PICKS_CANCEL: "门店核实 · 取消申请",
    AuditAction.PICKS_TICKET_CREATE: "门店核实 · 新建纠错工单",
    AuditAction.PICKS_TICKET_DISMISS: "门店核实 · 驳回纠错工单",
    AuditAction.PICKS_EXPORT: "门店核实 · 导出未签名载荷",
    AuditAction.EARLY_ACCESS_ENQUEUE: "Early Access · 线索入队",
    AuditAction.EARLY_ACCESS_IMPORT: "Early Access · 批量导入",
    AuditAction.EARLY_ACCESS_APPROVE: "Early Access · 批准入池",
    AuditAction.EARLY_ACCESS_REJECT: "Early Access · 驳回申请",
    AuditAction.EARLY_ACCESS_LOOKUP: "Early Access · HMAC 反查",
    AuditAction.FEEDBACK_VIEW: "用户反馈 · 查看",
    AuditAction.FEEDBACK_EXPORT: "用户反馈 · 导出坏案例至 Lio Lab",
    AuditAction.SWITCH_REQUEST_CREATE: "热开关 · 提交变更申请",
    AuditAction.SWITCH_REQUEST_APPROVE: "热开关 · 双人复核批准",
    AuditAction.SWITCH_REQUEST_REJECT: "热开关 · 双人复核驳回",
    AuditAction.SWITCH_REQUEST_CANCEL: "热开关 · 撤销变更申请",
    AuditAction.SWITCH_APPLY: "热开关 · 原子写入与读回校验",
    AuditAction.SWITCH_KILL: "热开关 · 紧急熔断（Kill Switch）",
    AuditAction.CONCIERGE_VIEW: "礼宾履约 · 查看",
    AuditAction.CONCIERGE_ADVANCE: "礼宾履约 · 推进状态",
    AuditAction.CONCIERGE_CLEAR_NOTE: "礼宾履约 · 清空内部备注",
    AuditAction.GROWTH_SNAPSHOT_IMPORT: "增长归因 · 导入快照/绑定明信片码",
    AuditAction.BILLING_QUERY: "商业化 · 只读查询订阅",
    AuditAction.BILLING_PROMO_CREATE: "商业化 · 登记兑换码批次",
    AuditAction.BILLING_PROMO_DISABLE: "商业化 · 停用兑换码批次",
    AuditAction.BILLING_REFUND_CREATE: "商业化 · 新建退款核验工单",
    AuditAction.BILLING_REFUND_APPROVE: "商业化 · 四眼核准退款核验单",
    AuditAction.BILLING_REFUND_REJECT: "商业化 · 四眼驳回退款核验单",
    AuditAction.MARGIN_SNAPSHOT_IMPORT: "净毛利驾驶舱 · 导入对账快照",
    AuditAction.MARGIN_SCHEDULE_UPDATE: "净毛利驾驶舱 · 追加费率成本版本",
    AuditAction.EXPERIMENT_PROPOSE: "中立实验台 · 提交实验提案",
    AuditAction.EXPERIMENT_GUARD_BLOCKED: "中立实验台 · ADR-0018 红线拦截",
    AuditAction.EXPERIMENT_APPROVE: "中立实验台 · 四眼批准提案",
    AuditAction.EXPERIMENT_REJECT: "中立实验台 · 四眼驳回提案",
    AuditAction.EXPERIMENT_CANCEL: "中立实验台 · 撤销提案",
    AuditAction.EXPERIMENT_ACTIVATE: "中立实验台 · 激活上线",
    AuditAction.EXPERIMENT_KILL: "中立实验台 · 一键熔断 (Kill Switch)",
    AuditAction.EXPERIMENT_METRICS_IMPORT: "中立实验台 · 导入脱敏聚合指标",
    AuditAction.KB_TRIAGE_CREATE: "知识库分诊 · 新建分诊工单",
    AuditAction.KB_TRIAGE_TRANSITION: "知识库分诊 · 推进分诊工单",
}
RESULT_LABELS = {AuditResult.SUCCESS: "成功", AuditResult.DENIED: "拒绝"}
CASE_ACTION_LABELS = {"claim": "认领", "advance": "推进", "confirm": "确认草稿", "reject": "驳回草稿"}
CASE_DENIAL_LABELS = {
    "stale_revision": "案件已更新，请按当前步骤重新操作。",
    "case_closed": "案件已经关闭。",
    "draft_required": "当前步骤还没有待确认草稿。",
    "draft_pending": "请先处理当前草稿。",
    "customer_consent_required": "当前步骤仍需独立的客户同意。",
}
DEMO_BADGE = '<span class="demo-badge">演示数据</span>'


@dataclass(frozen=True)
class NavContext:
    path: str = "/"
    demo_routes: bool = True
    picks_desk: bool = False
    facts_desk: bool = True
    knowledge_desk: bool = True
    early_access_desk: bool = False
    feedback_desk: bool = False
    concierge_desk: bool = False
    growth_desk: bool = False
    billing_desk: bool = False
    commerce_desk: bool = False
    margin_desk: bool = False
    experiments_desk: bool = False
    hk_release: bool = False
    content_actors: tuple[str, str] | None = None
    review_visible: Callable[[Session], bool] | None = None


_NAV_CONTEXT: ContextVar[NavContext | None] = ContextVar("workbench_nav", default=None)


def set_nav_context(context: NavContext) -> Token:
    return _NAV_CONTEXT.set(context)


def reset_nav_context(token: Token) -> None:
    _NAV_CONTEXT.reset(token)


def csrf_field(token: str) -> str:
    return f'<input type="hidden" name="csrf" value="{escape(token, quote=True)}">'


def _resolve_active_nav(current_path: str, targets: list[str]) -> str:
    """Longest-prefix match so `/admin/commerce/margin` never double-highlights `/admin/commerce`."""
    best = ""
    for target in targets:
        if target == "/":
            if current_path == "/" and len(target) > len(best):
                best = target
        elif current_path == target or current_path.startswith(target + "/"):
            if len(target) > len(best):
                best = target
    return best


def _nav_active(current_path: str, target: str, *, active_target: str | None = None) -> str:
    if active_target is not None:
        return ' aria-current="page"' if target == active_target else ""
    if target == "/":
        return ' aria-current="page"' if current_path == "/" else ""
    if current_path == target or current_path.startswith(target + "/"):
        return ' aria-current="page"'
    return ""


def _nav_groups(session: Session, ctx: NavContext) -> list[tuple[str, list[tuple[str, str, str]]]]:
    role = session.role
    groups: list[tuple[str, list[tuple[str, str, str]]]] = [
        ("概览", [("/", "工作台首页", "查看当前角色权限与快捷入口")]),
    ]
    user_items: list[tuple[str, str, str]] = []
    if role in BETA_READ_ROLES:
        user_items.append(("/admin/beta-users", "外测与账号池", "查看账号池与用户 360° 脱敏视图；授权角色可查 ID 与管理账号"))
    if ctx.early_access_desk and role in EARLY_ACCESS_READ_ROLES:
        user_items.append(("/admin/early-access", "Early Access 审批", "官网 2.0 线索队列、脱敏审核与受控入池邀请"))
    if user_items:
        groups.append(("用户与准入", user_items))

    cms_items: list[tuple[str, str, str]] = []
    if ctx.knowledge_desk and role in KNOWLEDGE_READ_ROLES:
        cms_items.append((
            "/admin/knowledge",
            "知识库全景",
            "全景浏览、检索与保鲜监控：城市地点库、Lio's Picks、景区预约规则与全垂直域知识库",
        ))
    if ctx.picks_desk and role in PICKS_READ_ROLES:
        cms_items.append(("/admin/picks", "门店核实", "Lio's Picks 分店推荐、事实核实与双人复核撤章"))
    if ctx.facts_desk and role in FACTS_READ_ROLES:
        cms_items.append(("/admin/facts", "官方事实保鲜", "只读监控 cj_fact 规则集与复核到期状态"))
    if cms_items:
        groups.append(("内容与事实", cms_items))

    ops_items: list[tuple[str, str, str]] = []
    if ctx.feedback_desk and role in FEEDBACK_READ_ROLES:
        ops_items.append(("/admin/feedback", "用户反馈与全虚构案例", "严格校验 0070 授权与 30 天留存红线，导出全虚构重写评测案例至 Lio Lab 2.0"))
    if ctx.concierge_desk and role in CONCIERGE_READ_ROLES:
        ops_items.append(("/admin/concierge", "人工礼宾履约台", "接通 SERVICE-REQUEST@1 受控履约、报价、派单与异常对账"))
    if ops_items:
        groups.append(("反馈与人工履约", ops_items))

    growth_items: list[tuple[str, str, str]] = []
    if ctx.growth_desk and role in GROWTH_READ_ROLES:
        growth_items.append(("/admin/growth", "增长与归因看板", "Early Access 9 渠道漏斗、明信片 SRC-... 与官网 2.0 聚合快照"))
    if ctx.billing_desk and role in BILLING_READ_ROLES:
        growth_items.append(("/admin/billing", "商业化与售后", "Apple IAP 订阅查询、兑换码哈希登记与四眼退款核验"))
    if ctx.commerce_desk and role in BILLING_READ_ROLES:
        growth_items.append(("/admin/commerce", "Commerce 交易台", "三本账对账差异、跨订单异常聚合、停新售与 /redeem 核销入口"))
    if ctx.margin_desk and role in MARGIN_READ_ROLES:
        growth_items.append(("/admin/commerce/margin", "五维净毛利驾驶舱", "五条收入线净毛利、通道费对比、三主体隔离结算与 9 类红线异常"))
    if ctx.experiments_desk and role in EXPERIMENT_READ_ROLES:
        growth_items.append(("/admin/experiments", "ADR-0018 中立实验台", "佣金物理隔离、30+ 官方场馆零返佣锁死与四眼审批实验台"))
    if growth_items:
        groups.append(("增长与商业化", growth_items))

    release_items: list[tuple[str, str, str]] = []
    if role in SWITCH_CATALOGUE_ROLES:
        release_items.append(("/admin/server-switches", "服务器功能开关", "查找配置目录、依赖关系与回退方式"))
    if ctx.hk_release and role in ADMIN_ONLY:
        release_items.append(("/admin/hk-release", "香港 Beta 回执", "内部 103 · 展示开关与北京内容申请回执"))
    if ctx.content_actors is not None and session.username in ctx.content_actors and role in ADMIN_ONLY:
        release_items.append(("/admin/content", "内容发布演练", "本地演练地铁、酒店与推荐排序版本差异"))
    if ctx.review_visible is not None and ctx.review_visible(session) and role in ADMIN_ONLY:
        release_items.append(("/admin/app-review", "上架准备演练", "本地演练首发范围、材料、验收证据与放行回执"))
    if release_items:
        groups.append(("开关与发布", release_items))

    if ctx.demo_routes:
        demo_items: list[tuple[str, str, str]] = []
        if role in QUEUE_READ_ROLES:
            demo_items.append(("/queue", "待办队列", "仅本地演练 · 合成信号队列"))
        if role in OPS_DEMO_ROLES:
            demo_items.append(("/cases", "案件", "仅本地演练 · 合成案件流转"))
            demo_items.append(("/operations", "运营台", "仅本地演练 · 合成工单与线索"))
        if demo_items:
            groups.append(("本地演练", demo_items))

    admin_items: list[tuple[str, str, str]] = []
    if role in ADMIN_ONLY:
        admin_items.append(("/admin/accounts", "员工账号", "创建员工、分配细粒度角色、重设密码与启停"))
    if role in AUDIT_READ_ROLES:
        admin_items.append(("/admin/audit", "审计日志", "只追加不可篡改的双边审计记录"))
    if admin_items:
        groups.append(("团队与审计", admin_items))
    return groups


def page(
    title: str, content: str, *, session: Session | None = None, login: bool = False, status: int = 200,
    script: str = "", picks_desk: bool = False,
) -> HTMLResponse:
    base_ctx = _NAV_CONTEXT.get()
    ctx = (
        NavContext(picks_desk=picks_desk)
        if base_ctx is None
        else NavContext(
            path=base_ctx.path,
            demo_routes=base_ctx.demo_routes,
            picks_desk=base_ctx.picks_desk or picks_desk,
            facts_desk=base_ctx.facts_desk,
            knowledge_desk=base_ctx.knowledge_desk,
            early_access_desk=base_ctx.early_access_desk,
            feedback_desk=base_ctx.feedback_desk,
            concierge_desk=base_ctx.concierge_desk,
            growth_desk=base_ctx.growth_desk,
            billing_desk=base_ctx.billing_desk,
            commerce_desk=base_ctx.commerce_desk,
            margin_desk=base_ctx.margin_desk,
            experiments_desk=base_ctx.experiments_desk,
            hk_release=base_ctx.hk_release,
            content_actors=base_ctx.content_actors,
            review_visible=base_ctx.review_visible,
        )
    )
    topbar_right = ""
    nav_toggle = ""
    menu_btn = ""
    sidebar = ""
    if session is not None:
        role_label = ROLE_LABELS.get(session.role, session.role.value)
        nav_toggle = '<input type="checkbox" id="wb-nav-toggle" class="wb-nav-toggle" aria-label="切换导航菜单">'
        menu_btn = (
            '<label for="wb-nav-toggle" class="wb-menu-btn" aria-controls="wb-sidebar">'
            '<span class="wb-menu-icon" aria-hidden="true"><span></span><span></span><span></span></span>'
            '<span>菜单</span></label>'
        )
        topbar_right = (
            f'<div class="wb-topbar-meta">'
            f'<span class="wb-user-chip"><code>{escape(session.username)}</code>'
            f'<span class="wb-user-role"> · {escape(role_label)}</span></span>'
            f'<form method="post" action="/logout">{csrf_field(session.csrf)}'
            f'<button type="submit" class="secondary wb-logout-btn" aria-label="退出登录">'
            f'<span class="wb-logout-full">退出登录</span>'
            f'<span class="wb-logout-short" aria-hidden="true">退出</span></button></form>'
            f'</div>'
        )
        nav_groups = _nav_groups(session, ctx)
        active_target = _resolve_active_nav(
            ctx.path,
            [url for _group_title, items in nav_groups for url, _label, _note in items],
        )
        groups_html = []
        for group_title, items in nav_groups:
            links = "".join(
                f'<a class="wb-nav-link" href="{escape(url, quote=True)}"'
                f'{_nav_active(ctx.path, url, active_target=active_target)}>'
                f'{escape(label)}</a>'
                for url, label, _note in items
            )
            groups_html.append(f'<div class="wb-nav-group"><h2>{escape(group_title)}</h2>{links}</div>')
        drawer_head = (
            f'<div class="wb-nav-drawer-head">'
            f'<div class="wb-nav-drawer-user"><strong>JT 工作台</strong>'
            f'<span><code>{escape(session.username)}</code> · {escape(role_label)}</span></div>'
            f'<label for="wb-nav-toggle" class="wb-nav-close" aria-label="关闭导航菜单">关闭</label>'
            f'</div>'
        )
        sidebar = (
            '<label for="wb-nav-toggle" class="wb-nav-backdrop" aria-hidden="true"></label>'
            f'<aside id="wb-sidebar" class="wb-sidebar" aria-label="工作台导航">'
            f'{drawer_head}<nav>{"".join(groups_html)}</nav></aside>'
        )

    if login:
        body_main = f'<main class="login-layout">{content}</main>'
    elif session is not None:
        body_main = f'<div class="wb-shell">{sidebar}<main class="wb-main">{content}</main></div>'
    else:
        body_main = f'<main>{content}</main>'

    script_tag = f"<script>{script}</script>" if script else ""
    return HTMLResponse(
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">'
        f'<title>{escape(title)} · JT 工作台</title><style>{STYLE}</style></head>'
        f'<body>{nav_toggle}<header><div class="bar">{menu_btn}<strong class="wordmark">JT 工作台</strong>'
        f'{topbar_right}</div></header>{body_main}{script_tag}</body></html>',
        status_code=status,
    )


def login_page(csrf: str, *, failed: bool = False) -> HTMLResponse:
    error = '<p class="error" role="alert">登录未通过，请确认输入或稍后重试。</p>' if failed else ''
    return page("工作人员登录", f'''
        <section class="panel login-panel" aria-labelledby="headline">
          <h1 id="headline">工作人员登录</h1>
          <p class="muted">使用工作台账号和密码登录。</p>
          {error}
          <form method="post" action="/login">
            {csrf_field(csrf)}
            <label>账号<input name="username" autocomplete="username" maxlength="32" required autofocus></label>
            <label>密码<input type="password" name="password" autocomplete="current-password" maxlength="128" required></label>
            <button type="submit">登录</button>
          </form>
        </section>
    ''', login=True, status=401 if failed else 200)


def home_page(
    session: Session, *, content_desk: bool = False, review_desk: bool = False,
    hk_release: bool = False, picks_desk: bool = False, facts_desk: bool = True,
    knowledge_desk: bool = True, demo_routes: bool = True,
) -> HTMLResponse:
    ctx = _NAV_CONTEXT.get() or NavContext(
        path="/",
        demo_routes=demo_routes,
        picks_desk=picks_desk,
        facts_desk=facts_desk,
        knowledge_desk=knowledge_desk,
        hk_release=hk_release,
        content_actors=(session.username, "") if content_desk else None,
        review_visible=(lambda _s: review_desk) if review_desk else None,
    )
    sections_html = []
    for group_title, items in _nav_groups(session, ctx):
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
    mode_note = (
        '<p class="notice" role="status">生产模式已默认隐藏未接真业务的合成演练页面（待办队列 / 案件 / 运营台）。</p>'
        if not ctx.demo_routes
        else '<p class="muted">当前处于本地演练模式，合成演练路由仅限本机验证使用。</p>'
    )
    role_label = ROLE_LABELS.get(session.role, session.role.value)
    role_desc = ROLE_DESCRIPTIONS.get(session.role, "")
    return page("首页", f'''
        <section class="panel wb-home-hero">
          <div class="pk-kicker">Go2China Workbench 2.0</div>
          <h1>工作台首页</h1>
          <p>当前角色 <strong>{escape(role_label)}</strong> — {escape(role_desc)}</p>
          {mode_note}
        </section>
        {''.join(sections_html)}
    ''', session=session, picks_desk=picks_desk or ctx.picks_desk)


def select_options(labels, selected: str = "") -> str:
    return ''.join(
        f'<option value="{escape(str(value), quote=True)}"'
        f'{" selected" if value == selected else ""}>'
        f'{escape(str(label), quote=True)}</option>'
        for value, label in labels.items()
    )


def password_fields(label: str = "密码") -> str:
    return (f'<label>{label}<input type="password" name="password" autocomplete="new-password" minlength="12" '
            'maxlength="128" required><small>至少 12 位。</small></label>'
            '<label>再次输入密码<input type="password" name="confirm" autocomplete="new-password" minlength="12" '
            'maxlength="128" required></label>')


def account_controls(session: Session, account: AccountStatus) -> str:
    username = escape(account.username)
    own = session.username == account.username
    if not account.enabled and not account.has_password:
        return '—'
    reset = f'''
          <form method="post" action="/admin/accounts/password" autocomplete="off">
            {csrf_field(session.csrf)}
            <input type="hidden" name="username" value="{username}">
            {password_fields("新密码")}
            <div class="buttons"><button type="submit">重设密码</button></div>
          </form>''' if account.enabled else ''
    manage = ''
    if not own:
        role = select_options(ROLE_LABELS, account.role)
        if account.enabled:
            unlock = '<button name="action" value="unlock">解除锁定</button>' if account.locked else ''
            buttons = (f'<label>角色<select name="role">{role}</select></label><div class="buttons">'
                       f'<button name="action" value="change_role">保存角色</button>{unlock}'
                       '<button class="danger" name="action" value="disable">停用账号</button></div>')
        else:
            buttons = ('<input type="hidden" name="role" value="auditor"><div class="buttons">'
                       '<button name="action" value="enable">启用账号</button>'
                       '<button class="danger" name="action" value="delete">删除账号（清除密码，不可恢复）</button></div>')
        manage = f'''
          <form method="post" action="/admin/accounts">
            {csrf_field(session.csrf)}
            <input type="hidden" name="username" value="{username}">
            {buttons}
          </form>'''
    return f'''
        <button class="secondary" popovertarget="staff-{username}">管理</button>
        <section class="panel dialog" id="staff-{username}" popover aria-label="管理 {username}">
          <h2>管理 <code>{username}</code></h2>{manage}{reset}
        </section>
    '''


def account_status(account: AccountStatus) -> str:
    if not account.enabled:
        return '已停用' if account.has_password else '已删除'
    return '已锁定' if account.locked else '正常' if account.has_password else '待设密码'


def accounts_page(
    session: Session, accounts: tuple[AccountStatus, ...], *, saved: bool = False, rejected: bool = False,
) -> HTMLResponse:
    notice = ''
    if saved:
        notice = '<p class="notice" role="status">账号状态已更新。</p>'
    elif rejected:
        notice = '<p class="error" role="alert">无法更新账号，请核对账号、角色、当前状态，密码至少 12 位且两次输入一致。</p>'
    rows = [f'<tr><td><code>{escape(account.username)}</code></td><td>{escape(ROLE_LABELS[account.role])}</td>'
            f'<td>{account_status(account)}</td><td>{account_controls(session, account)}</td></tr>'
            for account in accounts]
    role_guide = ''.join(
        f'<li><strong>{escape(ROLE_LABELS[role])}</strong>（<code>{escape(role.value)}</code>）：{escape(ROLE_DESCRIPTIONS[role])}</li>'
        for role in (Role.ADMIN, Role.OPS, Role.CONTENT, Role.SUPPORT, Role.AUDITOR)
    )
    return page("员工账号", f'''
        <div class="page-heading">
          <h1>员工账号</h1>
          <button popovertarget="new-staff">添加账号</button>
        </div>
        {notice}
        <section class="panel wb-role-guide" aria-label="角色权限说明">
          <h2>细粒度 RBAC 角色说明</h2>
          <ul>{role_guide}</ul>
        </section>
        <section class="panel dialog" id="new-staff" popover aria-label="添加工作人员账号">
          <h2>添加工作人员账号</h2>
          <form method="post" action="/admin/accounts/create" autocomplete="off">
            {csrf_field(session.csrf)}
            <label>账号<input name="username" pattern="[a-z][a-z0-9_\\-]{{2,31}}" maxlength="32" required><small>3 至 32 位，小写字母开头，可用小写字母、数字、下划线和连字符。</small></label>
            <label>角色<select name="role" required>{select_options(ROLE_LABELS)}</select></label>
            {password_fields()}
            <button type="submit">添加账号</button>
          </form>
        </section>
        <section class="panel table-panel" aria-label="工作人员账号">
          <table>
            <thead><tr><th scope="col">账号</th><th scope="col">角色</th><th scope="col">状态</th><th scope="col">操作</th></tr></thead>
            <tbody>{''.join(rows)}</tbody>
          </table>
        </section>
    ''', session=session, status=400 if rejected else 200)


def audit_page(session: Session, events: tuple[AuditEvent, ...], filters: dict[str, str]) -> HTMLResponse:
    rows = []
    for event in sorted(reversed(events), key=lambda item: item.timestamp, reverse=True):
        timestamp = datetime.fromtimestamp(event.timestamp, UTC).strftime("%Y-%m-%d %H:%M:%S")
        actor = escape(event.actor) if event.actor is not None else '—'
        case_id = escape(event.case_id) if event.case_id is not None else '—'
        target = escape(event.staff_target) if event.staff_target is not None else '—'
        action = ACTION_LABELS[event.action]
        detail = event.case_detail
        if detail and detail.step_id and detail.step_id.startswith("hk103:"):
            label = "提交申请" if detail.action == "advance" else "申请预览"
            if detail.step_id == "hk103:snapshot":
                label = "回执检查点"
            action = (f'香港 Beta {label} · 快照 {detail.revision}<br><code>{escape(detail.step_id)}</code>'
                      f'<br><code>{escape(detail.reason or "")}</code>')
        elif detail is not None:
            step = f' · <code>{escape(detail.step_id)}</code>' if detail.step_id else ''
            revision = f' · 版本 {detail.revision}' if detail.revision is not None else ''
            reason = f'<br>{CASE_DENIAL_LABELS.get(detail.reason, "操作被拒绝。")}' if detail.reason else ''
            action = f'案件 {CASE_ACTION_LABELS[detail.action]}{step}{revision}{reason}'
        operations = event.operations_detail
        if operations is not None:
            action = f'演示操作 <code>{escape(operations.action)} · {escape(operations.reference)}</code>'
        if event.signin_account is not None:
            target = f'正式账号 <code>{escape(event.signin_account)}</code>'
        if event.signin_reason is not None:
            action = f'{action}<br>原因：{escape(event.signin_reason)}'
        if event.picks_ref is not None:
            target = f'门店核实 <code>{escape(event.picks_ref)}</code>'
        if event.picks_reason is not None:
            action = f'{action}<br>原因：{escape(event.picks_reason)}'
        if event.early_access_ref is not None:
            target = f'Early Access <code>{escape(event.early_access_ref)}</code>'
        if event.early_access_reason is not None:
            action = f'{action}<br>原因：{escape(event.early_access_reason)}'
        if event.feedback_ref is not None:
            target = f'反馈 <code>{escape(event.feedback_ref)}</code>'
        if event.feedback_reason is not None:
            action = f'{action}<br>原因：{escape(event.feedback_reason)}'
        if event.switch_key is not None:
            target = f'热开关 <code>{escape(event.switch_key)}</code>'
        if event.switch_reason is not None:
            action = f'{action}<br>原因：{escape(event.switch_reason)}'
        if event.concierge_ref is not None:
            target = f'礼宾工单 <code>{escape(event.concierge_ref)}</code>'
        if event.concierge_reason is not None:
            action = f'{action}<br>原因：{escape(event.concierge_reason)}'
        if event.growth_ref is not None:
            target = f'增长归因 <code>{escape(event.growth_ref)}</code>'
        if event.billing_ref is not None:
            target = f'商业化 <code>{escape(event.billing_ref)}</code>'
        if event.billing_reason is not None:
            action = f'{action}<br>原因：{escape(event.billing_reason)}'
        if event.margin_ref is not None:
            target = f'净毛利 <code>{escape(event.margin_ref)}</code>'
        if event.margin_reason is not None:
            action = f'{action}<br>原因：{escape(event.margin_reason)}'
        if event.experiment_ref is not None:
            target = f'中立实验 <code>{escape(event.experiment_ref)}</code>'
        if event.experiment_reason is not None:
            action = f'{action}<br>原因：{escape(event.experiment_reason)}'
        if event.kb_triage_ref is not None:
            target = f'知识库分诊 <code>{escape(event.kb_triage_ref)}</code>'
        if event.kb_triage_reason is not None:
            action = f'{action}<br>原因：{escape(event.kb_triage_reason)}'
        rows.append(f'<tr><td><time>{timestamp}</time></td><td>{action}</td><td>{actor}</td>'
                    f'<td>{target}</td><td>{case_id}</td><td>{RESULT_LABELS[event.result]}</td></tr>')
    return page("审计日志", f'''
        <h1>审计日志</h1>
        <form class="audit-filters" method="get" action="/admin/audit" aria-label="筛选审计日志">
          <label>从（UTC）<input type="date" name="start" value="{escape(filters['start'])}"></label>
          <label>至（UTC）<input type="date" name="end" value="{escape(filters['end'])}"></label>
          <label>工作人员<input name="actor" maxlength="32" value="{escape(filters['actor'])}"></label>
          <label>操作<select name="action"><option value="">全部</option>{select_options(ACTION_LABELS, filters['action'])}</select></label>
          <label>结果<select name="result"><option value="">全部</option>{select_options(RESULT_LABELS, filters['result'])}</select></label>
          <button type="submit">筛选</button><a href="/admin/audit">清除</a>
        </form>
        <section class="panel table-panel" aria-label="审计日志记录">
          <table>
            <thead><tr><th scope="col">时间（UTC）</th><th scope="col">操作</th><th scope="col">工作人员</th><th scope="col">目标对象</th><th scope="col">案件编号</th><th scope="col">结果</th></tr></thead>
            <tbody>{''.join(rows) or '<tr><td colspan="6">没有符合条件的记录。</td></tr>'}</tbody>
          </table>
        </section>
    ''', session=session)


def denied_page(*, logged_in: bool = False) -> HTMLResponse:
    if logged_in:
        return page("访问被拒绝", '<h1>访问被拒绝</h1><p>此操作未获授权。</p>', status=403)
    return page("请先登录", '<h1>请先登录</h1><p><a href="/login">前往工作人员登录</a></p>', status=401)
