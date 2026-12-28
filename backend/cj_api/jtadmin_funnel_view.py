"""jtadmin Read-Only 6-Stage Zero-PII Funnel Aggregation View (B110-1, #I05 §4.2).

Strict operational & security guarantees:
- Read-only surface (`GET /admin/funnel` HTML + `GET /admin/funnel/summary` JSON); zero write endpoints.
- Honest unconfigured empty state (`configured=False`, all counts 0, zero fabricated figures).
- Fail-closed authorization: denies access (`403`) unless an explicit `auth_guard` approves the request.
- Zero PII output invariant: every JSON & HTML response is verified clean before emission, and all
  HTML fields are escaped with `html.escape(..., quote=True)`.
- Localizes `city_key` via the compiled GB/T 2260 catalog so bare `CN_XXXXXX` codes are never shown
  as city labels, and keeps `official_only` trust-anchor clicks strictly separated from commercial
  affiliate conversion denominators (ADR-0018).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from html import escape
import json
from typing import Any, Callable, Mapping

from fastapi import APIRouter, FastAPI, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse

from .funnel_telemetry import (
    ALLOWED_CATEGORIES,
    ALLOWED_MODES,
    ALLOWED_SURFACES,
    FUNNEL_STAGES,
    FUNNEL_STAGE_LABELS,
    SUPPORTED_LOCALES,
    FunnelEvent,
    InMemoryFunnelStore,
    detect_pii_in_value,
    is_valid_city_key,
)
from .lio_v4_geo_resolver import catalog_localized_city_name

FUNNEL_HTML_PATH = '/admin/funnel'
FUNNEL_JSON_PATH = '/admin/funnel/summary'

STAGE_DISPLAY_ZH: Mapping[str, str] = {
    'intent': '1. 意图捕获 (Intent)',
    'exposure': '2. 卡片曝光 (Exposure)',
    'click': '3. 卡片点击 (Click)',
    'checkout_or_redirect': '4. 预下单/跳转 (Checkout/Redirect)',
    'confirmed_or_redeemed': '5. 成交/核销 (Confirmed/Redeemed)',
    'settled': '6. 佣金结算 (Settled)',
}


def _safe_rate(numerator: int, denominator: int) -> float | None:
    if denominator <= 0:
        return None
    return round(numerator / denominator, 6)


def _blank_stage_counts() -> dict[str, int]:
    return {stage: 0 for stage in FUNNEL_STAGES}


def _compute_transitions(counts: Mapping[str, int]) -> dict[str, float | None]:
    transitions: dict[str, float | None] = {}
    for prev_stage, next_stage in zip(FUNNEL_STAGES, FUNNEL_STAGES[1:]):
        transitions[f'{prev_stage}_to_{next_stage}'] = _safe_rate(counts[next_stage], counts[prev_stage])
    transitions['intent_to_settled'] = _safe_rate(counts['settled'], counts['intent'])
    return transitions


def assert_zero_pii_response(payload: Any) -> None:
    """Defense-in-depth scan guaranteeing zero PII leaks out of jtadmin funnel responses."""
    raw = json.dumps(payload, ensure_ascii=False) if not isinstance(payload, str) else payload
    found = detect_pii_in_value(raw)
    if found is not None:
        raise ValueError(f'jtadmin_funnel_output_pii_leak:{found}')


def build_funnel_report(
    store: InMemoryFunnelStore | None,
    *,
    city_key: str | None = None,
    locale: str | None = None,
    category: str | None = None,
    surface: str | None = None,
    mode: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    display_locale: str = 'zh',
) -> dict[str, Any]:
    """Compute a strictly read-only 6-stage zero-PII aggregation report."""
    if city_key is not None and not is_valid_city_key(city_key):
        raise ValueError('invalid_city_key')
    configured = store is not None and bool(getattr(store, 'configured', True))
    filters = {
        'city_key': city_key,
        'locale': locale,
        'category': category,
        'surface': surface,
        'mode': mode,
        'since': None if since is None else since.astimezone(timezone.utc).isoformat(),
        'until': None if until is None else until.astimezone(timezone.utc).isoformat(),
    }
    if not configured:
        counts = _blank_stage_counts()
        report: dict[str, Any] = {
            'schema_version': 'jtadmin-funnel-readonly.1',
            'configured': False,
            'read_only': True,
            'zero_pii_verified': True,
            'filters': filters,
            'total_commercial_events': 0,
            'trust_anchor_clicks': 0,
            'official_only_events': 0,
            'stage_counts': counts,
            'conversion_rates': _compute_transitions(counts),
            'monetary_by_currency': {},
            'by_city': [],
            'by_locale': {},
            'by_category': {},
            'by_surface': {},
            'by_mode': {},
        }
        assert_zero_pii_response(report)
        return report

    assert store is not None
    events: list[FunnelEvent] = store.list_events(
        city_key=city_key,
        locale=locale,
        category=category,
        surface=surface,
        mode=mode,
        since=since,
        until=until,
    )

    stage_counts = _blank_stage_counts()
    trust_anchor_clicks = 0
    official_only_events = 0
    total_commercial_events = 0
    monetary_by_currency: dict[str, dict[str, int]] = {}
    by_city: dict[str, dict[str, int]] = defaultdict(_blank_stage_counts)
    by_locale: dict[str, dict[str, int]] = defaultdict(_blank_stage_counts)
    by_category: dict[str, dict[str, int]] = defaultdict(_blank_stage_counts)
    by_surface: dict[str, dict[str, int]] = defaultdict(_blank_stage_counts)
    by_mode: dict[str, dict[str, int]] = defaultdict(_blank_stage_counts)

    for ev in events:
        if ev.is_official_only:
            official_only_events += 1
            if ev.stage == 'click':
                trust_anchor_clicks += 1
            continue
        total_commercial_events += 1
        stage_counts[ev.stage] += 1
        if ev.city_key is not None:
            by_city[ev.city_key][ev.stage] += 1
        by_locale[ev.locale][ev.stage] += 1
        by_category[ev.category][ev.stage] += 1
        by_surface[ev.surface][ev.stage] += 1
        by_mode[ev.mode][ev.stage] += 1
        if ev.currency is not None:
            bucket = monetary_by_currency.setdefault(
                ev.currency, {'confirmed_gross_minor': 0, 'settled_net_margin_minor': 0}
            )
            if ev.stage == 'confirmed_or_redeemed' and ev.gross_minor is not None:
                bucket['confirmed_gross_minor'] += ev.gross_minor
            if ev.stage == 'settled' and ev.net_margin_minor is not None:
                bucket['settled_net_margin_minor'] += ev.net_margin_minor

    city_rows = [
        {
            'city_key': ck,
            'city_name': catalog_localized_city_name(ck, display_locale),
            'stage_counts': counts,
            'conversion_rates': _compute_transitions(counts),
        }
        for ck, counts in sorted(
            by_city.items(),
            key=lambda kv: (-sum(kv[1].values()), kv[0]),
        )
    ]

    report = {
        'schema_version': 'jtadmin-funnel-readonly.1',
        'configured': True,
        'read_only': True,
        'zero_pii_verified': True,
        'filters': filters,
        'total_commercial_events': total_commercial_events,
        'trust_anchor_clicks': trust_anchor_clicks,
        'official_only_events': official_only_events,
        'stage_counts': stage_counts,
        'conversion_rates': _compute_transitions(stage_counts),
        'monetary_by_currency': dict(sorted(monetary_by_currency.items())),
        'by_city': city_rows,
        'by_locale': {k: dict(v) for k, v in sorted(by_locale.items())},
        'by_category': {k: dict(v) for k, v in sorted(by_category.items())},
        'by_surface': {k: dict(v) for k, v in sorted(by_surface.items())},
        'by_mode': {k: dict(v) for k, v in sorted(by_mode.items())},
    }
    assert_zero_pii_response(report)
    return report


def _fmt_pct(rate: float | None) -> str:
    return '—' if rate is None else f'{rate * 100:.1f}%'


def render_jtadmin_funnel_html(report: Mapping[str, Any]) -> str:
    """Render mobile-portrait responsive, zero-PII, read-only jtadmin HTML funnel page."""
    configured = bool(report.get('configured'))
    counts = report.get('stage_counts') or _blank_stage_counts()
    rates = report.get('conversion_rates') or {}
    esc = lambda v: escape(str(v), quote=True)

    if not configured:
        body = (
            '<section class="card empty">'
            '<h2>漏斗数据源未配置（只读空态）</h2>'
            '<p>当前未接入漏斗事件存储，绝不展示模拟或伪造数据。</p>'
            '</section>'
        )
    else:
        stage_cards = []
        for idx, stage in enumerate(FUNNEL_STAGES):
            step_rate = '—' if idx == 0 else _fmt_pct(rates.get(f'{FUNNEL_STAGES[idx - 1]}_to_{stage}'))
            stage_cards.append(
                f'<div class="stage-card">'
                f'<div class="stage-name">{esc(STAGE_DISPLAY_ZH[stage])}</div>'
                f'<div class="stage-count">{esc(counts.get(stage, 0))}</div>'
                f'<div class="stage-rate">环比转化：{esc(step_rate)}</div>'
                f'</div>'
            )
        city_items = ''.join(
            f'<li><strong>{esc(row["city_name"])}</strong>：'
            f'意图 {esc(row["stage_counts"]["intent"])} → '
            f'曝光 {esc(row["stage_counts"]["exposure"])} → '
            f'点击 {esc(row["stage_counts"]["click"])} → '
            f'下单 {esc(row["stage_counts"]["checkout_or_redirect"])} → '
            f'成交 {esc(row["stage_counts"]["confirmed_or_redeemed"])} → '
            f'结算 {esc(row["stage_counts"]["settled"])}</li>'
            for row in (report.get('by_city') or [])
        ) or '<li>暂无分城记录</li>'
        body = (
            f'<section class="summary">'
            f'<div class="pill">零 PII 只读视图</div>'
            f'<div class="pill">总商业事件：{esc(report.get("total_commercial_events", 0))}</div>'
            f'<div class="pill">官方免费信任锚点击：{esc(report.get("trust_anchor_clicks", 0))}</div>'
            f'<div class="pill">端到端结算率：{esc(_fmt_pct(rates.get("intent_to_settled")))}</div>'
            f'</section>'
            f'<section class="funnel-grid">{"".join(stage_cards)}</section>'
            f'<section class="card"><h2>分城漏斗（GB/T 2260 本地化）</h2><ul>{city_items}</ul></section>'
        )

    html = (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>jtadmin · 零 PII 六阶转化漏斗（只读）</title>'
        '<style>'
        'body{margin:0;padding:16px;font-family:-apple-system,BlinkMacSystemFont,sans-serif;background:#f7f8fa;color:#111;max-width:960px}'
        '.summary{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:16px}'
        '.pill{background:#fff;border:1px solid #d9dee5;border-radius:999px;padding:6px 12px;font-size:13px}'
        '.funnel-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin-bottom:16px}'
        '.stage-card,.card{background:#fff;border:1px solid #d9dee5;border-radius:10px;padding:12px}'
        '.stage-count{font-size:24px;font-weight:700;margin:6px 0}'
        '.stage-name,.stage-rate{font-size:12px;color:#4b5563}'
        'ul{padding-left:18px;margin:8px 0 0;word-break:break-word}'
        '</style></head><body>'
        '<h1>jtadmin · 六阶商业漏斗（只读）</h1>'
        f'{body}</body></html>'
    )
    assert_zero_pii_response(html)
    return html


def register_jtadmin_funnel_routes(
    app: FastAPI,
    *,
    store: InMemoryFunnelStore | None = None,
    auth_guard: Callable[[Request], bool] | None = None,
) -> None:
    """Register strictly read-only GET endpoints for jtadmin funnel telemetry (fail-closed auth)."""
    router = APIRouter()

    def _authorized(request: Request) -> bool:
        if auth_guard is None:
            return False
        try:
            return bool(auth_guard(request))
        except Exception:
            return False

    def _parse_iso(raw: str | None) -> datetime | None:
        if raw is None:
            return None
        parsed = datetime.fromisoformat(raw)
        if parsed.tzinfo is None:
            raise ValueError('timezone_required')
        return parsed

    @router.get(FUNNEL_JSON_PATH)
    def funnel_summary_json(
        request: Request,
        city_key: str | None = Query(default=None),
        locale: str | None = Query(default=None),
        category: str | None = Query(default=None),
        surface: str | None = Query(default=None),
        mode: str | None = Query(default=None),
        since: str | None = Query(default=None),
        until: str | None = Query(default=None),
    ):
        if not _authorized(request):
            return JSONResponse({'error': 'forbidden'}, status_code=403, headers={'Cache-Control': 'private, no-store'})
        if city_key is not None and not is_valid_city_key(city_key):
            return JSONResponse({'error': 'invalid_city_key'}, status_code=400, headers={'Cache-Control': 'private, no-store'})
        if locale is not None and locale not in SUPPORTED_LOCALES:
            return JSONResponse({'error': 'invalid_locale'}, status_code=400, headers={'Cache-Control': 'private, no-store'})
        if category is not None and category not in ALLOWED_CATEGORIES:
            return JSONResponse({'error': 'invalid_category'}, status_code=400, headers={'Cache-Control': 'private, no-store'})
        if surface is not None and surface not in ALLOWED_SURFACES:
            return JSONResponse({'error': 'invalid_surface'}, status_code=400, headers={'Cache-Control': 'private, no-store'})
        if mode is not None and mode not in ALLOWED_MODES:
            return JSONResponse({'error': 'invalid_mode'}, status_code=400, headers={'Cache-Control': 'private, no-store'})
        try:
            since_dt = _parse_iso(since)
            until_dt = _parse_iso(until)
        except ValueError:
            return JSONResponse({'error': 'invalid_timestamp'}, status_code=400, headers={'Cache-Control': 'private, no-store'})
        report = build_funnel_report(
            store,
            city_key=city_key,
            locale=locale,
            category=category,
            surface=surface,
            mode=mode,
            since=since_dt,
            until=until_dt,
        )
        return JSONResponse(report, status_code=200, headers={'Cache-Control': 'private, no-store'})

    @router.get(FUNNEL_HTML_PATH)
    def funnel_summary_html(
        request: Request,
        city_key: str | None = Query(default=None),
        locale: str | None = Query(default=None),
        category: str | None = Query(default=None),
        surface: str | None = Query(default=None),
        mode: str | None = Query(default=None),
    ):
        if not _authorized(request):
            return HTMLResponse('<h1>403 Forbidden</h1>', status_code=403, headers={'Cache-Control': 'private, no-store'})
        if city_key is not None and not is_valid_city_key(city_key):
            return HTMLResponse('<h1>400 Invalid City Key</h1>', status_code=400, headers={'Cache-Control': 'private, no-store'})
        if locale is not None and locale not in SUPPORTED_LOCALES:
            return HTMLResponse('<h1>400 Invalid Locale</h1>', status_code=400, headers={'Cache-Control': 'private, no-store'})
        if category is not None and category not in ALLOWED_CATEGORIES:
            return HTMLResponse('<h1>400 Invalid Category</h1>', status_code=400, headers={'Cache-Control': 'private, no-store'})
        if surface is not None and surface not in ALLOWED_SURFACES:
            return HTMLResponse('<h1>400 Invalid Surface</h1>', status_code=400, headers={'Cache-Control': 'private, no-store'})
        if mode is not None and mode not in ALLOWED_MODES:
            return HTMLResponse('<h1>400 Invalid Mode</h1>', status_code=400, headers={'Cache-Control': 'private, no-store'})
        report = build_funnel_report(
            store,
            city_key=city_key,
            locale=locale,
            category=category,
            surface=surface,
            mode=mode,
        )
        return HTMLResponse(
            render_jtadmin_funnel_html(report),
            status_code=200,
            headers={'Cache-Control': 'private, no-store'},
        )

    app.include_router(router)


__all__ = [
    'FUNNEL_HTML_PATH',
    'FUNNEL_JSON_PATH',
    'FUNNEL_STAGE_LABELS',
    'assert_zero_pii_response',
    'build_funnel_report',
    'register_jtadmin_funnel_routes',
    'render_jtadmin_funnel_html',
]
