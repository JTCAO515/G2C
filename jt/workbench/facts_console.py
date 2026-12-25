"""Read-only official fact freshness dashboard (`/admin/facts`) for OW1 (#3565).

Reads `cj_fact` unified fact cards and `backend/fact/cj_fact/card_reviews.v1.json` metadata
without writing files, calling external APIs, or holding any credentials.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, timedelta
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response

from . import pages
from .auth import Auth
from .picks_protocol import china_today
from .rbac import FACTS_READ_ROLES
from .store import AuditAction, AuditEvent


PATH = "/admin/facts"
EXPIRING_DAYS = 7
CONTAINER_VISITOR_DIR = Path("/workbench/knowledge/visitor/entries")
REPO_VISITOR_DIR = Path(__file__).resolve().parents[2] / "knowledge" / "visitor" / "entries"

STATE_LABELS = {
    "expired": "已过期",
    "expiring": "7 天内到期",
    "fresh": "正常",
}
RISK_LABELS = {
    "high": "高风险",
    "medium": "中风险",
    "low": "低风险",
}
REVIEW_LABELS = {
    "reviewed": "已登记本版复核",
    "unreviewed": "未登记本版复核",
}


@dataclass(frozen=True)
class FactFreshnessRow:
    key: str
    domain: str
    risk: str
    grace_days: int
    title_zh: str
    title_en: str
    verified_on: date
    review_on: date
    hard_deadline: date
    days_remaining: int
    state: str  # "expired" | "expiring" | "fresh"
    past_hard_deadline: bool
    verified_by: str | None
    sources: tuple[tuple[str, str], ...]  # (label, https_url)


@dataclass(frozen=True)
class FactsSnapshot:
    today: date
    review_version: str
    review_count: int
    rows: tuple[FactFreshnessRow, ...]
    domains: tuple[str, ...]
    grace_days_map: dict[str, int]
    counts: dict[str, int]


def _safe_https_url(raw: str) -> str | None:
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text or len(text) > 2048 or any(ch.isspace() for ch in text):
        return None
    try:
        parts = urlsplit(text)
        _ = parts.port
    except ValueError:
        return None
    if (
        parts.scheme.lower() != "https"
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or "@" in parts.netloc
    ):
        return None
    return text


def _load_review_meta(review_path: Path) -> tuple[str, int]:
    doc = json.loads(review_path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("reviews"), list):
        raise ValueError("invalid_fact_card_reviews")
    version = doc.get("version")
    if not isinstance(version, str) or not version.strip():
        raise ValueError("invalid_fact_card_reviews")
    return version.strip(), len(doc["reviews"])


def resolve_visitor_dir(explicit: Path | None = None) -> Path | None:
    """Prefer bundled container/repo visitor entries so a stale base-image share dir cannot mask them."""
    if explicit is not None:
        return Path(explicit)
    if CONTAINER_VISITOR_DIR.is_dir():
        return CONTAINER_VISITOR_DIR
    if REPO_VISITOR_DIR.is_dir():
        return REPO_VISITOR_DIR
    return None


def load_facts_snapshot(today: date, *, visitor_dir: Path | None = None) -> FactsSnapshot:
    """Read-only loader over `cj_fact` rulesets and `card_reviews.v1.json`."""
    from cj_fact import card_adapters, card_keys

    review_path = Path(card_adapters.REVIEWS)
    review_version, review_count = _load_review_meta(review_path)
    chosen_visitor = resolve_visitor_dir(visitor_dir)
    cards = card_adapters.all_cards(visitor_dir=chosen_visitor, review_path=review_path)
    soon_cutoff = today + timedelta(days=EXPIRING_DAYS)
    rows: list[FactFreshnessRow] = []
    counts = {
        "total": 0,
        "expired": 0,
        "hard_expired": 0,
        "expiring": 0,
        "fresh": 0,
        "reviewed": 0,
    }
    for card in cards:
        domain = card.key.split(".", 1)[0]
        risk = card_keys.RISK[domain]
        grace = card_keys.GRACE_DAYS[risk]
        days_remaining = (card.review_on - today).days
        # Match runtime cj_fact.card.state() inclusive cutoff (`today >= hard_deadline` / `today >= review_on`).
        past_hard = today >= card.hard_deadline
        if today >= card.review_on:
            state = "expired"
            counts["expired"] += 1
            if past_hard:
                counts["hard_expired"] += 1
        elif card.review_on <= soon_cutoff:
            state = "expiring"
            counts["expiring"] += 1
        else:
            state = "fresh"
            counts["fresh"] += 1
        counts["total"] += 1
        if card.verified_by:
            counts["reviewed"] += 1
        sources: list[tuple[str, str]] = []
        seen_urls: set[str] = set()
        for src in card.sources:
            safe = _safe_https_url(src.url)
            if safe and safe not in seen_urls:
                seen_urls.add(safe)
                label = ""
                if isinstance(src.publisher, dict):
                    label = str(src.publisher.get("zh") or src.publisher.get("en") or "")
                elif isinstance(src.publisher, str):
                    label = src.publisher
                if not label:
                    label = urlsplit(safe).hostname or "官方来源"
                sources.append((label[:60], safe))
        rows.append(
            FactFreshnessRow(
                key=card.key,
                domain=domain,
                risk=risk,
                grace_days=grace,
                title_zh=str(card.title.get("zh", "")),
                title_en=str(card.title.get("en", "")),
                verified_on=card.verified_on,
                review_on=card.review_on,
                hard_deadline=card.hard_deadline,
                days_remaining=days_remaining,
                state=state,
                past_hard_deadline=past_hard,
                verified_by=card.verified_by,
                sources=tuple(sources),
            )
        )
    state_order = {"expired": 0, "expiring": 1, "fresh": 2}
    rows.sort(
        key=lambda r: (
            state_order[r.state],
            0 if r.past_hard_deadline else 1,
            r.review_on,
            r.key,
        )
    )
    return FactsSnapshot(
        today=today,
        review_version=review_version,
        review_count=review_count,
        rows=tuple(rows),
        domains=tuple(sorted(card_keys.DOMAINS)),
        grace_days_map=dict(card_keys.GRACE_DAYS),
        counts=counts,
    )


def _state_badge(row: FactFreshnessRow) -> str:
    if row.state == "expired":
        if row.past_hard_deadline:
            return '<span class="pk-badge pk-badge-danger">已超宽限期</span>'
        return '<span class="pk-badge pk-badge-danger">已过期（宽限内）</span>'
    if row.state == "expiring":
        return '<span class="pk-badge pk-badge-warn">7 天内到期</span>'
    return '<span class="pk-badge pk-badge-ok">正常</span>'


def _days_text(row: FactFreshnessRow) -> str:
    if row.days_remaining < 0:
        return f"逾期 {abs(row.days_remaining)} 天"
    if row.days_remaining == 0:
        return "今日到期"
    return f"剩余 {row.days_remaining} 天"


def _render_facts_page(
    session,
    snapshot: FactsSnapshot | None,
    filters: dict[str, str],
    *,
    error_message: str = "",
) -> Response:
    if snapshot is None:
        body = (
            '<section class="fc">'
            '<div class="pk-heading"><div>'
            '<div class="pk-kicker">官方事实保鲜　/　cj_fact</div>'
            '<h1>官方事实保鲜看板</h1>'
            '<p class="muted">只读监控 5 类官方规则集与复核记录，同步服务 App 回答与官网 2.0 SEO/GEO 新鲜度。</p>'
            '</div><span class="pk-chip">只读视图</span></div>'
            f'<section class="panel"><p class="error" role="alert">{escape(error_message)}</p></section>'
            '</section>'
        )
        return pages.page("官方事实保鲜", body, session=session, status=503)

    filtered = []
    query = filters["q"].casefold()
    for row in snapshot.rows:
        if filters["state"] and row.state != filters["state"]:
            continue
        if filters["domain"] and row.domain != filters["domain"]:
            continue
        if filters["risk"] and row.risk != filters["risk"]:
            continue
        if filters["review"] == "reviewed" and not row.verified_by:
            continue
        if filters["review"] == "unreviewed" and row.verified_by:
            continue
        if query:
            haystack = " ".join((
                row.key,
                row.title_zh,
                row.title_en,
                row.verified_by or "",
                " ".join(url for _, url in row.sources),
            )).casefold()
            if query not in haystack:
                continue
        filtered.append(row)

    counts = snapshot.counts
    grace_desc = " · ".join(
        f"{RISK_LABELS[level]}宽限 {days} 天" for level, days in snapshot.grace_days_map.items()
    )
    domain_options = {d: d for d in snapshot.domains}

    table_rows = []
    for row in filtered:
        review_cell = (
            f'<code>{escape(row.verified_by)}</code>'
            if row.verified_by
            else '<span class="muted">未登记本版复核</span>'
        )
        src_links = " ".join(
            f'<a class="fc-source-link" href="{escape(url, quote=True)}" target="_blank" '
            f'rel="noopener noreferrer">{escape(label)}</a>'
            for label, url in row.sources[:3]
        ) or '<span class="muted">—</span>'
        table_rows.append(
            f'<tr>'
            f'<td>{_state_badge(row)}<div class="fc-sub">{escape(_days_text(row))}</div></td>'
            f'<td><code>{escape(row.key)}</code>'
            f'<div class="fc-sub">{escape(RISK_LABELS[row.risk])} · 宽限 {row.grace_days} 天</div></td>'
            f'<td><strong>{escape(row.title_zh)}</strong>'
            f'<div class="fc-sub">{escape(row.title_en)}</div></td>'
            f'<td><time>{row.verified_on.isoformat()}</time>'
            f'<div class="fc-sub">到期 <time>{row.review_on.isoformat()}</time>'
            f' · 强停 <time>{row.hard_deadline.isoformat()}</time></div></td>'
            f'<td>{review_cell}</td>'
            f'<td><div class="fc-sources">{src_links}</div></td>'
            f'</tr>'
        )

    body = (
        f'<section class="fc">'
        f'<div class="pk-heading"><div>'
        f'<div class="pk-kicker">官方事实保鲜　/　cj_fact</div>'
        f'<h1>官方事实保鲜看板</h1>'
        f'<p class="muted">只读加载 <code>card_reviews.v1.json</code>（{escape(snapshot.review_version)}，'
        f'共 {snapshot.review_count} 条复核登记）与 5 类官方规则集 · 基准日（UTC+8）{snapshot.today.isoformat()} · '
        f'{escape(grace_desc)}</p>'
        f'</div><span class="pk-chip">只读看板 · App + 官网 SEO/GEO</span></div>'
        f'<dl class="fc-kpis" aria-label="官方事实新鲜度汇总">'
        f'<div class="panel fc-kpi"><dt>规则卡片总数</dt><dd>{counts["total"]}</dd></div>'
        f'<div class="panel fc-kpi fc-kpi-danger"><dt>已过期（含超宽限）</dt>'
        f'<dd>{counts["expired"]}<small>超宽限 {counts["hard_expired"]}</small></dd></div>'
        f'<div class="panel fc-kpi fc-kpi-warn"><dt>7 天内到期</dt><dd>{counts["expiring"]}</dd></div>'
        f'<div class="panel fc-kpi fc-kpi-ok"><dt>正常</dt><dd>{counts["fresh"]}</dd></div>'
        f'<div class="panel fc-kpi"><dt>本版已登记复核</dt><dd>{counts["reviewed"]}</dd></div>'
        f'</dl>'
        f'<form class="panel fc-filters" method="get" action="{PATH}" aria-label="筛选官方事实">'
        f'<label>关键词<input type="search" name="q" maxlength="96" placeholder="主题键、标题、出处或复核线" '
        f'value="{escape(filters["q"])}"></label>'
        f'<label>新鲜度<select name="state"><option value="">全部</option>'
        f'{pages.select_options(STATE_LABELS, filters["state"])}</select></label>'
        f'<label>领域<select name="domain"><option value="">全部</option>'
        f'{pages.select_options(domain_options, filters["domain"])}</select></label>'
        f'<label>风险等级<select name="risk"><option value="">全部</option>'
        f'{pages.select_options(RISK_LABELS, filters["risk"])}</select></label>'
        f'<label>复核登记<select name="review"><option value="">全部</option>'
        f'{pages.select_options(REVIEW_LABELS, filters["review"])}</select></label>'
        f'<button type="submit">筛选</button><a href="{PATH}">重置</a>'
        f'</form>'
        f'<section class="panel table-panel" aria-label="官方事实条目">'
        f'<div class="fc-count"><span>当前匹配 <strong>{len(filtered)}</strong> 条'
        f'（按已过期 → 7 天内到期 → 正常排序）</span></div>'
        f'<div class="wb-table-scroll"><table><thead><tr>'
        f'<th scope="col">状态</th><th scope="col">主题键 / 风险</th><th scope="col">条目标题</th>'
        f'<th scope="col">核实与到期</th><th scope="col">复核记录</th><th scope="col">官方出处</th>'
        f'</tr></thead><tbody>{"".join(table_rows) or "<tr><td colspan=\"6\">没有符合条件的官方事实条目。</td></tr>"}'
        f'</tbody></table></div></section></section>'
    )
    return pages.page("官方事实保鲜", body, session=session)


def register_facts_console(app: FastAPI, auth: Auth) -> None:
    """Attach read-only `/admin/facts` route to the workbench app."""
    from .app import session_token

    @app.get(PATH)
    def facts_dashboard(request: Request) -> Response:
        params = request.query_params
        allowed_params = {"state", "domain", "risk", "review", "q"}
        filters = {name: params.get(name, "").strip() for name in allowed_params}
        if (
            len(params.multi_items()) != len(params)
            or set(params) - allowed_params
            or len(filters["q"]) > 96
            or (filters["state"] and filters["state"] not in STATE_LABELS)
            or (filters["risk"] and filters["risk"] not in RISK_LABELS)
            or (filters["review"] and filters["review"] not in REVIEW_LABELS)
        ):
            raise HTTPException(400, "筛选条件有误。")
        with auth.store.locked():
            session = auth.require_session(session_token(request), roles=FACTS_READ_ROLES)
            now = auth.clock()
            auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username))
        today = date.fromisoformat(china_today(now))
        try:
            snapshot = load_facts_snapshot(today)
        except Exception:
            return _render_facts_page(
                session, None, filters, error_message="官方事实规则集暂不可用，请核对只读数据文件。",
            )
        if filters["domain"] and filters["domain"] not in snapshot.domains:
            raise HTTPException(400, "筛选条件有误。")
        return _render_facts_page(session, snapshot, filters)
