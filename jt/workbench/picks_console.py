"""Server-rendered staff CMS routes for Lio's Picks branch verification and correction workflow.

Security boundaries:
- Read routes allow `PICKS_READ_ROLES`; write routes require `PICKS_WRITE_ROLES` and validate
  same-origin + exact form + CSRF; export routes allow `PICKS_EXPORT_ROLES`.
- Every publish, revocation, rejection, and ticket dismissal requires dual review (`author != reviewer`).
- Web routes NEVER hold or load Ed25519 private keys; export endpoints return unsigned canonical
  `g2c-picks-overlay.1` JSON only for offline signing via `picks_protocol.py`.
"""

from __future__ import annotations

from datetime import UTC, datetime
from html import escape
from urllib.parse import urlencode

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from . import pages
from .auth import Auth
from .picks_protocol import (
    MIN_BUILD,
    PILOT_CITIES,
    default_review_due_on,
)
from .picks_store import (
    ChangeRequest,
    CorrectionTicket,
    FactRecord,
    PicksConflict,
    PicksError,
    PicksNotFound,
    PicksStore,
    PlaceView,
)
from .rbac import PICKS_EXPORT_ROLES, PICKS_READ_ROLES, PICKS_WRITE_ROLES


ROOT = "/admin/picks"

CITY_LABELS = {
    "beijing": "北京 (beijing)",
    "shanghai": "上海 (shanghai)",
    "guangzhou": "广州 (guangzhou)",
    "shenzhen": "深圳 (shenzhen)",
    "chengdu": "成都 (chengdu)",
    "chongqing": "重庆 (chongqing)",
    "xian": "西安 (xian)",
    "hangzhou": "杭州 (hangzhou)",
    "suzhou": "苏州 (suzhou)",
    "nanjing": "南京 (nanjing)",
    "qingdao": "青岛 (qingdao)",
    "kunming": "昆明 (kunming)",
    "xiamen": "厦门 (xiamen)",
    "guilin": "桂林 (guilin)",
}

CATEGORY_LABELS = {
    "hotel": "酒店",
    "food": "美食",
    "attraction": "景点",
    "shopping": "购物",
    "hub": "交通枢纽",
}

FACT_LABELS = {
    "english_front_desk": "英语前台 (english_front_desk)",
    "english_menu": "外语/图片菜单 (english_menu)",
    "human_ordering": "人工点单 (human_ordering)",
    "local_phone_required": "是否需本地手机号 (local_phone_required)",
    "booking_rule": "预约规则 (booking_rule)",
    "noise_level": "房间噪声 (noise_level)",
}

STATUS_LABELS = {
    "satisfied": "已满足 (satisfied)",
    "unsatisfied": "不满足 (unsatisfied)",
    "unknown": "未知/未核实 (unknown)",
}

KIND_LABELS = {
    "editorial": "编辑推荐 (Lio Recommended)",
    "fact": "事实核实 (Verified by Lio)",
    "revoke_fact": "撤下核实章",
}

TICKET_STATE_LABELS = {
    "open": "待处理",
    "pending_review": "撤章待复核",
    "confirmed": "已确认撤章",
    "dismissed": "已驳回误报",
}

REQ_STATE_LABELS = {
    "pending": "等待第二人复核",
    "approved": "已复核发布",
    "rejected": "已驳回",
    "cancelled": "已取消",
}

EDITORIAL_FORM = ("csrf", "expected_revision", "editorial_recommended", "editorial_reason")
FACT_FORM = (
    "csrf",
    "expected_revision",
    "fact_key",
    "status",
    "hours",
    "reason",
    "verified_on",
    "review_due_on",
    "source_url",
)
REVOKE_FORM = ("csrf", "expected_revision", "fact_key", "revoked_reason")
TICKET_FORM = ("csrf", "place_id", "fact_key", "summary", "source_url")
PROPOSE_REVOKE_FORM = ("csrf", "expected_revision", "revoked_reason")
DISMISS_TICKET_FORM = ("csrf", "note")
APPROVE_FORM = ("csrf", "digest")
REJECT_FORM = ("csrf", "digest", "note")
CANCEL_FORM = ("csrf", "digest")


def _stamp(seconds: int) -> str:
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%d %H:%M UTC")


def _parse_int(value: str) -> int:
    if not value.isascii() or not value.isdecimal() or len(value) > 10:
        raise PicksError("invalid_revision")
    return int(value)


def _city_label(city: str) -> str:
    return CITY_LABELS.get(city, city)


def _badge(text: str, tone: str = "neutral") -> str:
    return f'<span class="pk-badge pk-badge-{tone}">{escape(text)}</span>'


def _fact_badge(record: FactRecord | None, as_of: str) -> str:
    if record is None:
        return _badge("unknown", "neutral")
    evaluated = record.evaluated_status(as_of=as_of)
    if evaluated == "satisfied":
        return _badge("satisfied", "ok")
    if evaluated == "unsatisfied":
        return _badge("unsatisfied", "warn")
    if record.is_expired(as_of=as_of):
        return _badge("已过期 → unknown", "danger")
    return _badge("unknown", "neutral")


def _select(name: str, options: dict[str, str], label: str, selected: str = "") -> str:
    opts = "".join(
        f'<option value="{escape(k, quote=True)}"{" selected" if k == selected else ""}>{escape(v)}</option>'
        for k, v in options.items()
    )
    return f'<label>{escape(label)}<select name="{escape(name, quote=True)}">{opts}</select></label>'


def _hidden(name: str, value: str | int) -> str:
    return f'<input type="hidden" name="{escape(name, quote=True)}" value="{escape(str(value), quote=True)}">'


def _heading(title: str, subtitle: str) -> str:
    return (
        f'<div class="pk-heading"><div>'
        f'<div class="pk-kicker">门店核实　/　Lio\'s Picks</div>'
        f'<h1>{escape(title)}</h1>'
        f'<p class="muted">{escape(subtitle)}</p>'
        f'</div><span class="pk-chip">Build ≥ {MIN_BUILD} · 离线 Ed25519 签名 · 无私钥驻留</span></div>'
    )


def _render_request_card(
    req: ChangeRequest, *, username: str, csrf: str, can_write: bool = True, redirect_to: str = "",
) -> str:
    next_note = ""
    if redirect_to:
        next_note = f' · <a href="{escape(redirect_to, quote=True)}">查看门店</a>'
    meta = (
        f'<p class="pk-req-meta"><strong>{escape(KIND_LABELS.get(req.kind, req.kind))}</strong> '
        f'· <code>{escape(req.place_id)}</code> '
        f'· 基线 v{req.expected_revision} '
        f'· 申请 <code>{escape(req.author)}</code> '
        f'· {_stamp(req.created_at)}{next_note}</p>'
    )
    detail_lines = [f'<p>{escape(req.summary)}</p>']
    if req.correction_ticket_id:
        detail_lines.append(f'<p class="pk-audit-line">关联纠错工单：<code>{escape(req.correction_ticket_id)}</code></p>')
    if req.revoked_reason:
        detail_lines.append(f'<p class="pk-audit-line">撤章原因：{escape(req.revoked_reason)}</p>')
    if req.kind == "editorial" and req.data.get("editorial_reason"):
        detail_lines.append(f'<p class="pk-audit-line">推荐理由：{escape(req.data["editorial_reason"])}</p>')
    if req.kind == "fact":
        info = f'status={req.data["status"]}'
        if req.data.get("verified_on"):
            info += f' · 核实 {req.data["verified_on"]} · 复核到期 {req.data["review_due_on"]}'
        if req.data.get("hours"):
            info += f' · 时段 {req.data["hours"]}'
        if req.data.get("reason"):
            info += f' · 说明 {req.data["reason"]}'
        if req.data.get("source_url"):
            info += f' · 来源 {req.data["source_url"]}'
        detail_lines.append(f'<p class="pk-audit-line">{escape(info)}</p>')
    detail_lines.append(f'<p class="pk-audit-line">摘要 <code>{escape(req.digest[:16])}</code></p>')

    if req.state != "pending":
        reviewer_text = f' · 复核 <code>{escape(req.reviewer)}</code>' if req.reviewer else ""
        pub_text = f' · 已发布 v{req.published_revision}' if req.published_revision else ""
        note_text = f' · 备注：{escape(req.resolution_note)}' if req.resolution_note else ""
        return (
            f'<article class="pk-req pk-req-done">'
            f'{meta}{"".join(detail_lines)}'
            f'<p class="pk-audit-line">{escape(REQ_STATE_LABELS.get(req.state, req.state))}{reviewer_text}{pub_text}{note_text}</p>'
            f'</article>'
        )

    actions = []
    if not can_write:
        actions.append('<p class="pk-audit-line">当前角色为只读视图，不可审批或取消变更。</p>')
    elif username == req.author:
        actions.append(
            f'<p class="pk-guard">双人复核约束：申请人不可自行复核发布或撤章，请由另一名有写权限的员工处理。</p>'
            f'<form method="post" action="{ROOT}/requests/{escape(req.request_id, quote=True)}/cancel">'
            f'{pages.csrf_field(csrf)}{_hidden("digest", req.digest)}'
            f'<button type="submit" class="secondary">取消申请</button></form>'
        )
    else:
        btn_label = "复核通过并撤章发布 (rev +1)" if req.kind == "revoke_fact" else "复核通过并发布 (rev +1)"
        btn_class = "danger" if req.kind == "revoke_fact" else ""
        cls_attr = f' class="{btn_class}"' if btn_class else ""
        actions.append(
            f'<form method="post" action="{ROOT}/requests/{escape(req.request_id, quote=True)}/approve">'
            f'{pages.csrf_field(csrf)}{_hidden("digest", req.digest)}'
            f'<button type="submit"{cls_attr}>{escape(btn_label)}</button></form>'
            f'<form method="post" action="{ROOT}/requests/{escape(req.request_id, quote=True)}/reject" class="pk-inline-form">'
            f'{pages.csrf_field(csrf)}{_hidden("digest", req.digest)}'
            f'<input name="note" maxlength="280" placeholder="驳回原因（必填）" required>'
            f'<button type="submit" class="secondary">驳回</button></form>'
        )
    return f'<article class="pk-req">{meta}{"".join(detail_lines)}<div class="pk-actions">{"".join(actions)}</div></article>'


def _render_list_page(
    session,
    store: PicksStore,
    summaries,
    views: tuple[PlaceView, ...],
    *,
    as_of: str,
    city: str,
    category: str,
    status: str,
) -> Response:
    summary_cards = []
    can_export = session.role in PICKS_EXPORT_ROLES
    for s in summaries:
        export_link = (
            f'<a href="{ROOT}/export/{escape(s.city, quote=True)}.json">导出 v{s.revision} 载荷</a>'
            if s.revision > 0 and can_export
            else ('<span class="muted">仅授权角色可导出</span>' if s.revision > 0 else '<span class="muted">尚无可导出版本</span>')
        )
        summary_cards.append(
            f'<section class="panel pk-summary">'
            f'<div class="pk-summary-head"><strong>{escape(_city_label(s.city))}</strong>'
            f'<code>rev {s.revision}</code></div>'
            f'<dl>'
            f'<div><dt>已推荐</dt><dd>{s.recommended_count}</dd></div>'
            f'<div><dt>已核实</dt><dd>{s.verified_count}</dd></div>'
            f'<div><dt>到期/过期</dt><dd>{s.expiring_count}/{s.expired_count}</dd></div>'
            f'<div><dt>待复核/工单</dt><dd>{s.pending_count}/{s.open_ticket_count}</dd></div>'
            f'</dl>'
            f'<div class="pk-summary-foot">{export_link}</div>'
            f'</section>'
        )

    city_opts = {"": "试点城市（北京 + 上海）", "all": "全部城市"}
    for c in store.cities:
        city_opts[c] = _city_label(c)
    cat_opts = {"": "核心三类（酒店/美食/景点）", "all": "全部分类", **CATEGORY_LABELS}
    status_opts = {
        "": "全部状态",
        "recommended": "Lio Recommended",
        "verified": "已核实有效",
        "expiring": "7 天内到期",
        "expired": "已过期",
        "unverified": "未核实/已撤章",
        "pending": "有待复核变更",
    }

    rows_html = []
    for v in views:
        rec_badge = _badge("推荐", "ok") if v.state.editorial_recommended else _badge("—", "neutral")
        if v.has_expired:
            ver_badge = _badge("含过期项", "danger")
        elif v.has_verified:
            ver_badge = _badge("已核实", "ok")
        else:
            ver_badge = _badge("未核实", "neutral")
        pending_badge = _badge(f"{v.pending_count} 条待复核", "warn") if v.pending_count else "—"
        rows_html.append(
            f'<tr>'
            f'<td><code>{escape(v.place_id)}</code></td>'
            f'<td>{escape(v.city)}</td>'
            f'<td>{escape(CATEGORY_LABELS.get(v.category, v.category))}</td>'
            f'<td><strong>{escape(v.name_zh)}</strong><div class="muted">{escape(v.name_en)}</div></td>'
            f'<td>{rec_badge}</td>'
            f'<td>{ver_badge}</td>'
            f'<td>{pending_badge}</td>'
            f'<td><a href="{ROOT}/{escape(v.place_id, quote=True)}">核实与编辑</a></td>'
            f'</tr>'
        )

    body = (
        f'<section class="pk">'
        f'{_heading("分店核实与纠错工作台", f"按稳定 place.id 索引维护，杜绝同品牌串店 · 默认复核周期 30 天 · 今天（UTC+8）{as_of}")}'
        f'<div class="pk-nav-row">'
        f'<a class="pk-tab is-active" href="{ROOT}">门店列表</a>'
        f'<a class="pk-tab" href="{ROOT}/corrections">纠错工单与撤章队列</a>'
        f'</div>'
        f'<div class="pk-summary-grid">{"".join(summary_cards)}</div>'
        f'<form class="panel pk-filters" method="get" action="{ROOT}" aria-label="筛选门店">'
        f'{_select("city", city_opts, "城市", city)}'
        f'{_select("category", cat_opts, "分类", category)}'
        f'{_select("status", status_opts, "核实状态", status)}'
        f'<button type="submit">筛选</button>'
        f'<a href="{ROOT}">重置</a>'
        f'</form>'
        f'<section class="panel table-panel" aria-label="门店列表">'
        f'<table><thead><tr>'
        f'<th scope="col">稳定 ID (place.id)</th><th scope="col">城市</th><th scope="col">分类</th>'
        f'<th scope="col">门店名称</th><th scope="col">Lio Recommended</th><th scope="col">Verified by Lio</th>'
        f'<th scope="col">待复核</th><th scope="col">操作</th>'
        f'</tr></thead><tbody>{"".join(rows_html) or "<tr><td colspan=\"8\">没有符合条件的门店。</td></tr>"}</tbody></table>'
        f'</section></section>'
    )
    return pages.page("门店核实", body, session=session, picks_desk=True)


def _render_place_page(session, detail: dict, *, notice: str = "", error: str = "", status_code: int = 200) -> Response:
    view: PlaceView = detail["view"]
    as_of: str = detail["as_of"]
    default_due = default_review_due_on(as_of)
    facts = view.state.fact_map()
    requests: tuple[ChangeRequest, ...] = detail["requests"]
    audits = detail["audits"]
    pending = [r for r in requests if r.state == "pending"]
    history = [r for r in requests if r.state != "pending"]
    can_write = session.role in PICKS_WRITE_ROLES
    can_export = session.role in PICKS_EXPORT_ROLES

    flash = ""
    if notice:
        flash += f'<p class="notice" role="status">{escape(notice)}</p>'
    if error:
        flash += f'<p class="error" role="alert">{escape(error)}</p>'
    if not can_write:
        flash += '<p class="notice" role="status">当前角色为只读模式，可查阅核实状态与审计记录。</p>'

    editorial_form = (
        f'<form method="post" action="{ROOT}/{escape(view.place_id, quote=True)}/editorial">'
        f'{pages.csrf_field(session.csrf)}{_hidden("expected_revision", view.city_revision)}'
        f'{_select("editorial_recommended", {"1": "设为推荐 (true)", "0": "取消推荐 (false)"}, "编辑推荐状态", "1" if view.state.editorial_recommended else "0")}'
        f'<label>推荐理由（推荐时必填，≤ 280 字）<textarea name="editorial_reason" rows="3" maxlength="280">{escape(view.state.editorial_reason or "")}</textarea></label>'
        f'<button type="submit">提交编辑推荐变更（待复核）</button>'
        f'</form>'
        if can_write
        else ''
    )
    editorial_panel = (
        f'<section class="panel pk-column">'
        f'<h2>Lio Recommended（编辑精选）</h2>'
        f'<p class="muted">独立于事实核实章与个性化匹配，仅供团队编辑推荐与理由维护。</p>'
        f'<p>当前状态：{_badge("已推荐", "ok") if view.state.editorial_recommended else _badge("未推荐", "neutral")}'
        f'{(" · " + escape(view.state.editorial_reason)) if view.state.editorial_reason else ""}</p>'
        f'<p class="pk-audit-line">内部审计（不入公网载荷）：申请人 {escape(view.state.editorial_author or "—")} · 复核人 {escape(view.state.editorial_reviewer or "—")}</p>'
        f'{editorial_form}</section>'
    )

    fact_cards = []
    for fk in view.fact_keys:
        rec = facts.get(fk)
        cur_status = rec.status if rec else "unknown"
        cur_verified = rec.verified_on if (rec and rec.verified_on) else as_of
        cur_due = rec.review_due_on if (rec and rec.review_due_on) else default_due
        audit_note = "暂无内部审计记录"
        if rec is not None:
            parts = [
                f"verifier={rec.verifier or '—'}",
                f"reviewer={rec.reviewer or '—'}",
            ]
            if rec.correction_ticket_id:
                parts.append(f"ticket={rec.correction_ticket_id}")
            if rec.revoked_reason:
                parts.append(f"revoked_reason={rec.revoked_reason}")
            audit_note = " · ".join(parts)
        fact_forms = (
            f'<form method="post" action="{ROOT}/{escape(view.place_id, quote=True)}/facts">'
            f'{pages.csrf_field(session.csrf)}{_hidden("expected_revision", view.city_revision)}{_hidden("fact_key", fk)}'
            f'{_select("status", STATUS_LABELS, "核实结论", cur_status)}'
            f'<div class="pk-two">'
            f'<label>核实日期 (YYYY-MM-DD)<input name="verified_on" value="{escape(cur_verified, quote=True)}" maxlength="10"></label>'
            f'<label>复核到期（留空默认 +30 天）<input name="review_due_on" value="{escape(cur_due, quote=True)}" maxlength="10"></label>'
            f'</div>'
            f'<label>时段/hours（可选，≤ 280 字）<input name="hours" value="{escape((rec.hours if rec else None) or "", quote=True)}" maxlength="280"></label>'
            f'<label>说明/reason（可选，≤ 280 字）<input name="reason" value="{escape((rec.reason if rec else None) or "", quote=True)}" maxlength="280"></label>'
            f'<label>来源链接 source_url（仅限 https://，禁带 userinfo）<input name="source_url" value="{escape((rec.source_url if rec else None) or "", quote=True)}" maxlength="2048"></label>'
            f'<button type="submit">提交事实核实变更（待复核）</button>'
            f'</form>'
            f'<form method="post" action="{ROOT}/{escape(view.place_id, quote=True)}/revoke" class="pk-revoke-form">'
            f'{pages.csrf_field(session.csrf)}{_hidden("expected_revision", view.city_revision)}{_hidden("fact_key", fk)}'
            f'<label>一键撤章理由（仅内部留痕）<input name="revoked_reason" maxlength="280" placeholder="如：用户反馈前台英语服务已调整，待重核" required></label>'
            f'<button type="submit" class="danger">撤下核实章（提交复核）</button>'
            f'</form>'
            if can_write
            else ''
        )
        fact_cards.append(
            f'<div class="pk-fact-card">'
            f'<div class="pk-fact-head"><strong>{escape(FACT_LABELS[fk])}</strong>{_fact_badge(rec, as_of)}</div>'
            f'<p class="pk-audit-line">核实日：{escape((rec.verified_on if rec else None) or "—")} · '
            f'复核到期：{escape((rec.review_due_on if rec else None) or "—")} · '
            f'时段：{escape((rec.hours if rec else None) or "—")}</p>'
            f'<p class="pk-audit-line">内部审计（不入公网载荷）：{escape(audit_note)}</p>'
            f'{fact_forms}</div>'
        )

    facts_panel = (
        f'<section class="panel pk-column">'
        f'<h2>Verified by Lio（客观事实核实）</h2>'
        f'<p class="muted">严格三态：缺失、未核实或过期的事实一律降级为 unknown，绝不伪造核实章。</p>'
        f'{"".join(fact_cards) or "<p class=\"muted\">该分类暂无核实事实字段。</p>"}'
        f'</section>'
    )

    pending_html = "".join(
        _render_request_card(r, username=session.username, csrf=session.csrf, can_write=can_write) for r in pending
    ) or '<p class="muted">当前没有待复核变更。</p>'

    history_html = "".join(
        _render_request_card(r, username=session.username, csrf=session.csrf, can_write=can_write) for r in history[:10]
    ) or '<p class="muted">暂无历史变更记录。</p>'

    audit_rows = "".join(
        f'<tr><td>{_stamp(a.timestamp)}</td><td><code>{escape(a.action)}</code></td>'
        f'<td><code>{escape(a.actor)}</code></td><td><code>{escape(a.fact_key or "—")}</code></td>'
        f'<td>{escape(str(a.revision) if a.revision is not None else "—")}</td>'
        f'<td>{escape(a.ticket_id or "—")}</td><td>{escape(a.note or "—")}</td></tr>'
        for a in audits[:20]
    ) or '<tr><td colspan="7">暂无审计留痕。</td></tr>'

    export_line = (
        f'<a href="{ROOT}/export/{escape(view.city, quote=True)}.json">导出 {escape(view.city)} v{view.city_revision} 匿名公网载荷（供离线签名）</a>'
        if view.city_revision > 0 and can_export
        else ('<span class="muted">仅授权角色可导出载荷</span>' if view.city_revision > 0 else '<span class="muted">该城市尚无已发布版本</span>')
    )

    body = (
        f'<section class="pk">'
        f'<p><a href="{ROOT}">‹ 返回门店列表</a> · <a href="{ROOT}/corrections">纠错工单队列</a></p>'
        f'{_heading(f"{view.name_zh}（{view.name_en}）", f"稳定 ID：{view.place_id} · 城市：{_city_label(view.city)} · 分类：{CATEGORY_LABELS.get(view.category, view.category)} · 城市基线 rev {view.city_revision}")}'
        f'{flash}'
        f'<div class="pk-place-bar panel"><span>公网导出仅含 <code>g2c-picks-overlay.1</code> 规范字段，内部审计字段零泄露。</span>{export_line}</div>'
        f'<section class="panel pk-queue"><h2>待复核变更（双人复核）</h2>{pending_html}</section>'
        f'<div class="pk-columns">{editorial_panel}{facts_panel}</div>'
        f'<section class="panel pk-queue"><h2>历史复核记录</h2>{history_html}</section>'
        f'<section class="panel table-panel pk-queue"><h2 class="pk-pad-title">门店内部审计记录（绝不进入公网载荷）</h2>'
        f'<div class="wb-table-scroll"><table><thead><tr><th>时间</th><th>动作</th><th>操作员</th><th>字段</th><th>版本</th><th>工单</th><th>说明</th></tr></thead>'
        f'<tbody>{audit_rows}</tbody></table></div></section>'
        f'</section>'
    )
    return pages.page(view.name_zh, body, session=session, status=status_code, picks_desk=True)


def _render_corrections_page(session, store: PicksStore, data: dict, *, notice: str = "", error: str = "", status_code: int = 200) -> Response:
    tickets: tuple[CorrectionTicket, ...] = data["tickets"]
    pending: tuple[ChangeRequest, ...] = data["pending_requests"]
    recent: tuple[ChangeRequest, ...] = data["recent_requests"]
    revisions: dict[str, int] = data["revisions"]
    can_write = session.role in PICKS_WRITE_ROLES
    can_export = session.role in PICKS_EXPORT_ROLES

    flash = ""
    if notice:
        flash += f'<p class="notice" role="status">{escape(notice)}</p>'
    if error:
        flash += f'<p class="error" role="alert">{escape(error)}</p>'

    place_options = {
        row["id"]: f'{row["city"]} · {row["name_zh"]} [{row["id"]}]'
        for row in store.all_places_options()
    }
    pending_html = "".join(
        _render_request_card(
            r, username=session.username, csrf=session.csrf, can_write=can_write, redirect_to=f"{ROOT}/{r.place_id}",
        )
        for r in pending
    ) or '<p class="muted">当前没有待复核变更或撤章申请。</p>'

    ticket_cards = []
    for t in tickets:
        tone = {"open": "warn", "pending_review": "warn", "confirmed": "ok", "dismissed": "neutral"}[t.state]
        city_rev = revisions[t.city]
        actions = ""
        if t.state == "open" and can_write:
            dismiss_block = (
                '<p class="pk-guard">双人复核约束：工单创建人不可自行驳回，请由另一名有写权限的员工处理。</p>'
                if session.username == t.author
                else (
                    f'<form method="post" action="{ROOT}/corrections/{escape(t.ticket_id, quote=True)}/dismiss">'
                    f'{pages.csrf_field(session.csrf)}'
                    f'<input name="note" maxlength="280" placeholder="驳回说明（必填）" required>'
                    f'<button type="submit" class="secondary">驳回误报</button></form>'
                )
            )
            actions = (
                f'<div class="pk-actions">'
                f'<form method="post" action="{ROOT}/corrections/{escape(t.ticket_id, quote=True)}/propose-revoke">'
                f'{pages.csrf_field(session.csrf)}{_hidden("expected_revision", city_rev)}'
                f'<input name="revoked_reason" maxlength="280" placeholder="撤章原因（必填）" required>'
                f'<button type="submit" class="danger">确认纠错 → 发起撤章复核</button></form>'
                f'{dismiss_block}'
                f'</div>'
            )
        elif t.state == "confirmed":
            exp_link = (
                f' · <a href="{ROOT}/export/{escape(t.city, quote=True)}.json">导出 {escape(t.city)} v{t.resolved_revision} 载荷</a>'
                if can_export
                else ''
            )
            actions = (
                f'<p class="pk-audit-line">已确认撤章 · 复核人 <code>{escape(t.reviewer or "—")}</code> · '
                f'发布版本 rev {t.resolved_revision}{exp_link}</p>'
            )
        elif t.state == "dismissed":
            actions = f'<p class="pk-audit-line">驳回人 <code>{escape(t.reviewer or "—")}</code> · 备注：{escape(t.resolution_note or "—")}</p>'
        ticket_cards.append(
            f'<article class="pk-ticket">'
            f'<div class="pk-fact-head"><strong>工单 <code>{escape(t.ticket_id)}</code> · <code>{escape(t.place_id)}</code> · {escape(t.fact_key)}</strong>'
            f'{_badge(TICKET_STATE_LABELS[t.state], tone)}</div>'
            f'<p>{escape(t.summary)}</p>'
            f'<p class="pk-audit-line">城市 {escape(t.city)} (rev {city_rev}) · 提交人 <code>{escape(t.author)}</code> · '
            f'来源 {escape(t.source_url or "—")} · <a href="{ROOT}/{escape(t.place_id, quote=True)}">查看门店</a></p>'
            f'{actions}</article>'
        )

    recent_html = "".join(
        _render_request_card(
            r, username=session.username, csrf=session.csrf, can_write=can_write, redirect_to=f"{ROOT}/{r.place_id}",
        )
        for r in recent[:10]
    ) or '<p class="muted">暂无已完结复核记录。</p>'

    create_panel = (
        f'<section class="panel pk-queue"><h2>新建纠错工单</h2>'
        f'<form method="post" action="{ROOT}/corrections" class="pk-ticket-form">'
        f'{pages.csrf_field(session.csrf)}'
        f'{_select("place_id", place_options, "门店（按稳定 place.id 索引）")}'
        f'{_select("fact_key", FACT_LABELS, "涉及事实字段")}'
        f'<label>纠错摘要（必填，≤ 280 字）<input name="summary" maxlength="280" required placeholder="描述客诉/现场核实发现的差异"></label>'
        f'<label>佐证链接（可选，仅 https://）<input name="source_url" maxlength="2048"></label>'
        f'<button type="submit">登记纠错工单</button>'
        f'</form></section>'
        if can_write
        else '<p class="notice" role="status">当前角色为只读模式，不可新建纠错工单或审批撤章。</p>'
    )

    body = (
        f'<section class="pk">'
        f'<p><a href="{ROOT}">‹ 返回门店列表</a></p>'
        f'{_heading("纠错工单与一键撤章队列", "纠错确认后须经第二名有写权限的员工复核通过：fact 自动置为 unknown、清空核实日期、城市 revision 单调递增")}'
        f'{flash}'
        f'<div class="pk-nav-row">'
        f'<a class="pk-tab" href="{ROOT}">门店列表</a>'
        f'<a class="pk-tab is-active" href="{ROOT}/corrections">纠错工单与撤章队列</a>'
        f'</div>'
        f'{create_panel}'
        f'<section class="panel pk-queue"><h2>待复核发布/撤章队列</h2>{pending_html}</section>'
        f'<section class="panel pk-queue"><h2>纠错工单列表</h2>{"".join(ticket_cards) or "<p class=\"muted\">暂无纠错工单。</p>"}</section>'
        f'<section class="panel pk-queue"><h2>近期已完结复核</h2>{recent_html}</section>'
        f'</section>'
    )
    return pages.page("纠错工单", body, session=session, status=status_code, picks_desk=True)


def _error_status(error: Exception) -> int:
    if isinstance(error, PicksNotFound):
        return 404
    if isinstance(error, PicksConflict):
        return 409
    return 400


def register_picks_console(app: FastAPI, auth: Auth, origin: str, store: PicksStore) -> None:
    """Attach `/admin/picks` routes to the workbench app without loading any signing key."""
    from .app import read_form, session_token

    @app.get(ROOT)
    def picks_list(request: Request) -> Response:
        token = session_token(request)
        city = request.query_params.get("city", "")
        category = request.query_params.get("category", "")
        status = request.query_params.get("status", "")
        session = auth.require_session(token, roles=PICKS_READ_ROLES)
        try:
            views = store.list_places(auth, token, city=city, category=category, status=status)
            summaries = store.city_summaries(auth, token, cities=PILOT_CITIES)
            as_of = store.current_day(auth, token)
        except PicksError as error:
            raise HTTPException(_error_status(error), "筛选条件无效。") from None
        return _render_list_page(session, store, summaries, views, as_of=as_of, city=city, category=category, status=status)

    @app.get(ROOT + "/corrections")
    def picks_corrections(request: Request) -> Response:
        token = session_token(request)
        session = auth.require_session(token, roles=PICKS_READ_ROLES)
        data = store.list_corrections(auth, token)
        return _render_corrections_page(session, store, data)

    @app.post(ROOT + "/corrections")
    async def picks_create_ticket(request: Request) -> Response:
        fields = await read_form(request, origin, TICKET_FORM)
        token = session_token(request)
        session = auth.require_session(token, roles=PICKS_WRITE_ROLES, csrf=fields["csrf"])
        try:
            store.create_correction_ticket(
                auth,
                token,
                fields["csrf"],
                place_id=fields["place_id"],
                fact_key=fields["fact_key"],
                summary=fields["summary"],
                source_url=fields["source_url"],
            )
        except (PicksError, PicksNotFound) as error:
            data = store.list_corrections(auth, token)
            return _render_corrections_page(
                session, store, data, error=f"无法创建工单：{error}", status_code=_error_status(error)
            )
        return RedirectResponse(ROOT + "/corrections", status_code=303)

    @app.post(ROOT + "/corrections/{ticket_id}/propose-revoke")
    async def picks_ticket_propose_revoke(request: Request, ticket_id: str) -> Response:
        fields = await read_form(request, origin, PROPOSE_REVOKE_FORM)
        token = session_token(request)
        session = auth.require_session(token, roles=PICKS_WRITE_ROLES, csrf=fields["csrf"])
        try:
            store.propose_revoke_ticket(
                auth,
                token,
                fields["csrf"],
                ticket_id=ticket_id,
                expected_revision=_parse_int(fields["expected_revision"]),
                revoked_reason=fields["revoked_reason"],
            )
        except (PicksError, PicksNotFound) as error:
            data = store.list_corrections(auth, token)
            return _render_corrections_page(
                session, store, data, error=f"无法发起撤章：{error}", status_code=_error_status(error)
            )
        return RedirectResponse(ROOT + "/corrections", status_code=303)

    @app.post(ROOT + "/corrections/{ticket_id}/dismiss")
    async def picks_ticket_dismiss(request: Request, ticket_id: str) -> Response:
        fields = await read_form(request, origin, DISMISS_TICKET_FORM)
        token = session_token(request)
        session = auth.require_session(token, roles=PICKS_WRITE_ROLES, csrf=fields["csrf"])
        try:
            store.dismiss_correction_ticket(
                auth,
                token,
                fields["csrf"],
                ticket_id=ticket_id,
                note=fields["note"],
            )
        except (PicksError, PicksNotFound) as error:
            data = store.list_corrections(auth, token)
            return _render_corrections_page(
                session, store, data, error=f"无法驳回工单：{error}", status_code=_error_status(error)
            )
        return RedirectResponse(ROOT + "/corrections", status_code=303)

    @app.get(ROOT + "/export/{city}.json")
    def picks_export(request: Request, city: str) -> Response:
        token = session_token(request)
        auth.require_session(token, roles=PICKS_EXPORT_ROLES)
        try:
            snapshot = store.export_unsigned(auth, token, city)
        except PicksNotFound:
            raise HTTPException(404, "该城市尚无已发布的核实载荷。") from None
        return Response(
            content=snapshot.overlay_bytes,
            media_type="application/json",
            headers={
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Disposition": f'attachment; filename="picks-{snapshot.city}-r{snapshot.revision}.overlay.json"',
                "X-G2C-Picks-City": snapshot.city,
                "X-G2C-Picks-Revision": str(snapshot.revision),
                "X-G2C-Picks-Min-Build": str(MIN_BUILD),
                "X-G2C-Picks-SHA256": snapshot.payload_sha256,
            },
        )

    @app.post(ROOT + "/requests/{request_id}/{action}")
    async def picks_request_action(request: Request, request_id: str, action: str) -> Response:
        if action not in ("approve", "reject", "cancel"):
            raise HTTPException(404)
        names = REJECT_FORM if action == "reject" else APPROVE_FORM if action == "approve" else CANCEL_FORM
        fields = await read_form(request, origin, names)
        token = session_token(request)
        session = auth.require_session(token, roles=PICKS_WRITE_ROLES, csrf=fields["csrf"])
        try:
            if action == "approve":
                snapshot = store.approve_request(
                    auth, token, fields["csrf"], request_id=request_id, digest=fields["digest"]
                )
                return RedirectResponse(f"{ROOT}/{snapshot.place_id}", status_code=303)
            if action == "reject":
                req = store.reject_request(
                    auth,
                    token,
                    fields["csrf"],
                    request_id=request_id,
                    digest=fields["digest"],
                    note=fields["note"],
                )
            else:
                req = store.cancel_request(
                    auth, token, fields["csrf"], request_id=request_id, digest=fields["digest"]
                )
            return RedirectResponse(f"{ROOT}/{req.place_id}", status_code=303)
        except (PicksError, PicksNotFound) as error:
            data = store.list_corrections(auth, token)
            return _render_corrections_page(
                session, store, data, error=f"操作未完成：{error}", status_code=_error_status(error)
            )

    @app.get(ROOT + "/{place_id}")
    def picks_place_detail(request: Request, place_id: str) -> Response:
        token = session_token(request)
        session = auth.require_session(token, roles=PICKS_READ_ROLES)
        try:
            detail = store.get_place_detail(auth, token, place_id)
        except PicksNotFound:
            raise HTTPException(404, "找不到该门店。") from None
        submitted_labels = {
            "editorial": "编辑推荐变更已提交，等待另一名有写权限的员工复核。",
            "fact": "事实核实变更已提交，等待另一名有写权限的员工复核。",
            "revoke": "撤章申请已提交，等待另一名有写权限的员工复核通过后发布并递增 revision。",
        }
        notice = submitted_labels.get(request.query_params.get("submitted", ""), "")
        return _render_place_page(session, detail, notice=notice)

    @app.post(ROOT + "/{place_id}/editorial")
    async def picks_propose_editorial(request: Request, place_id: str) -> Response:
        fields = await read_form(request, origin, EDITORIAL_FORM)
        token = session_token(request)
        session = auth.require_session(token, roles=PICKS_WRITE_ROLES, csrf=fields["csrf"])
        try:
            if fields["editorial_recommended"] not in ("0", "1"):
                raise PicksError("invalid_value")
            store.propose_editorial(
                auth,
                token,
                fields["csrf"],
                place_id=place_id,
                expected_revision=_parse_int(fields["expected_revision"]),
                editorial_recommended=fields["editorial_recommended"] == "1",
                editorial_reason=fields["editorial_reason"],
            )
        except PicksNotFound:
            raise HTTPException(404, "找不到该门店。") from None
        except PicksError as error:
            detail = store.get_place_detail(auth, token, place_id)
            return _render_place_page(
                session, detail, error=f"提交未通过：{error}", status_code=_error_status(error)
            )
        return RedirectResponse(f"{ROOT}/{place_id}?{urlencode({'submitted': 'editorial'})}", status_code=303)

    @app.post(ROOT + "/{place_id}/facts")
    async def picks_propose_fact(request: Request, place_id: str) -> Response:
        fields = await read_form(request, origin, FACT_FORM)
        token = session_token(request)
        session = auth.require_session(token, roles=PICKS_WRITE_ROLES, csrf=fields["csrf"])
        try:
            store.propose_fact(
                auth,
                token,
                fields["csrf"],
                place_id=place_id,
                expected_revision=_parse_int(fields["expected_revision"]),
                fact_key=fields["fact_key"],
                status=fields["status"],
                hours=fields["hours"],
                reason=fields["reason"],
                verified_on=fields["verified_on"],
                review_due_on=fields["review_due_on"],
                source_url=fields["source_url"],
            )
        except PicksNotFound:
            raise HTTPException(404, "找不到该门店。") from None
        except PicksError as error:
            detail = store.get_place_detail(auth, token, place_id)
            return _render_place_page(
                session, detail, error=f"提交未通过：{error}", status_code=_error_status(error)
            )
        return RedirectResponse(f"{ROOT}/{place_id}?{urlencode({'submitted': 'fact'})}", status_code=303)

    @app.post(ROOT + "/{place_id}/revoke")
    async def picks_propose_revoke(request: Request, place_id: str) -> Response:
        fields = await read_form(request, origin, REVOKE_FORM)
        token = session_token(request)
        session = auth.require_session(token, roles=PICKS_WRITE_ROLES, csrf=fields["csrf"])
        try:
            store.propose_revoke_fact(
                auth,
                token,
                fields["csrf"],
                place_id=place_id,
                expected_revision=_parse_int(fields["expected_revision"]),
                fact_key=fields["fact_key"],
                revoked_reason=fields["revoked_reason"],
            )
        except PicksNotFound:
            raise HTTPException(404, "找不到该门店。") from None
        except PicksError as error:
            detail = store.get_place_detail(auth, token, place_id)
            return _render_place_page(
                session, detail, error=f"撤章申请未通过：{error}", status_code=_error_status(error)
            )
        return RedirectResponse(f"{ROOT}/{place_id}?{urlencode({'submitted': 'revoke'})}", status_code=303)
