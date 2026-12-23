"""Growth & attribution analytics console (`/admin/growth`, OW4 #3568).

Two strictly separated data sources (zero fabricated numbers, zero user PII/email/IP):
1. Live real conversions aggregated from `jt_workbench.early_access_requests` grouped by the exact
   9-value `ref_channel` enum (`google`, `bing`, `chatgpt`, `perplexity`, `claude`, `reddit`,
   `social`, `postcard`, `direct`) plus optional postcard attribution codes (`SRC-...`) stored in
   `jt_workbench.growth_postcard_attributions`.
2. Coarse aggregate website 2.0 `/guides` and 4 free micro-tools snapshots (`impressions`, `clicks`,
   `conversions` per day + channel + page_slug + optional postcard_code) imported explicitly as JSON
   into `jt_workbench.growth_funnels`. When no snapshots have been imported, honestly reports that
   external web traffic telemetry is not yet connected/imported.
"""
from __future__ import annotations

from asyncio import to_thread
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from html import escape
import json
import re
from threading import RLock
from typing import TYPE_CHECKING

from cj_strict_json import reject_duplicates
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from . import early_access, pages
from .auth import AccessDenied, Auth
from .early_access import REF_CHANNEL_LABELS, REF_CHANNELS, EarlyAccessStore
from .rbac import GROWTH_READ_ROLES, GROWTH_WRITE_ROLES
from .store import AuditAction, AuditEvent, AuditResult, Session

if TYPE_CHECKING:
    from .postgres import PostgresStore

PATH = "/admin/growth"

PAGE_GROUPS = ("guides", "tool", "landing", "postcard")
PAGE_GROUP_LABELS = {
    "guides": "指南页 (/guides)",
    "tool": "微工具 (/tools)",
    "landing": "落地页",
    "postcard": "明信片落地",
}
MICRO_TOOLS = (
    "visa-free-checker",
    "china-ticket-release-calculator",
    "alipay-wechat-fee-calculator",
    "china-train-vs-flight",
)
GUIDE_SLUGS = (
    "alipay-wechat-pay-china",
    "book-china-attractions-foreign-passport",
    "china-emergency-numbers-embassies",
    "china-esim-internet-guide",
    "china-food-allergy-diet-cards",
    "china-high-speed-train-12306",
    "china-visa-free-240-hour-transit",
    "didi-taxi-metro-china",
)

MAX_IMPORT_BATCH = 200
MAX_IMPORT_BYTES = 64 * 1024
MAX_IMPORT_FORM_BYTES = 256 * 1024
MAX_COUNT = 100_000_000

POSTCARD_CODE_RE = re.compile(r"^SRC-[A-Z0-9_-]{2,24}$")
PAGE_SLUG_RE = re.compile(r"^[a-z0-9/_-]{1,64}$")
SOURCE_LABEL_RE = re.compile(r"^[a-z0-9._:-]{1,64}$")
REQ_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_IPV4_RE = re.compile(r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)")
_REJECT_DUPLICATES = reject_duplicates(ValueError, "duplicate growth field")


class GrowthError(ValueError):
    """Invalid growth snapshot or postcard attribution input."""


class GrowthConflict(GrowthError):
    """Duplicate postcard attribution mapping or missing Early Access request."""


@dataclass(frozen=True)
class FunnelRow:
    key: str
    total: int
    pending: int
    approved: int
    invited: int
    rejected: int


@dataclass(frozen=True)
class GrowthSnapshotRow:
    day: date
    ref_channel: str
    page_group: str
    page_slug: str
    postcard_code: str
    impressions: int
    clicks: int
    conversions: int
    source_label: str
    imported_by: str
    imported_at: int


def _validate_no_pii_token(value: str, field_name: str) -> None:
    if "@" in value or _IPV4_RE.search(value) or "::" in value:
        raise GrowthError(f"pii_forbidden:{field_name}")


def _validate_postcard_code(raw: object, *, allow_empty: bool = False) -> str:
    if raw is None or raw == "":
        if allow_empty:
            return ""
        raise GrowthError("invalid_postcard_code")
    if type(raw) is not str:
        raise GrowthError("invalid_postcard_code")
    code = raw.strip().upper()
    if allow_empty and code == "":
        return ""
    if not POSTCARD_CODE_RE.fullmatch(code):
        raise GrowthError("invalid_postcard_code")
    return code


def validate_snapshot_batch(raw_json: str) -> list[dict]:
    raw_bytes = raw_json.encode("utf-8")
    if len(raw_bytes) > MAX_IMPORT_BYTES:
        raise GrowthError("payload_too_large")
    try:
        parsed = json.loads(raw_json, object_pairs_hook=_REJECT_DUPLICATES)
    except ValueError:
        raise GrowthError("invalid_json") from None
    if type(parsed) is not dict or set(parsed) != {"rows"} or type(parsed["rows"]) is not list:
        raise GrowthError("invalid_shape")
    rows = parsed["rows"]
    if not rows or len(rows) > MAX_IMPORT_BATCH:
        raise GrowthError("invalid_batch_size")
    allowed_keys = {
        "day", "ref_channel", "page_group", "page_slug", "postcard_code",
        "impressions", "clicks", "conversions", "source_label",
    }
    validated: list[dict] = []
    for item in rows:
        if type(item) is not dict or not set(item) <= allowed_keys:
            raise GrowthError("invalid_row_fields")
        required = {"day", "ref_channel", "page_group", "page_slug", "impressions", "clicks", "conversions", "source_label"}
        if not required <= set(item):
            raise GrowthError("missing_row_fields")
        raw_day = item["day"]
        if type(raw_day) is not str:
            raise GrowthError("invalid_day")
        try:
            day_val = date.fromisoformat(raw_day)
        except ValueError:
            raise GrowthError("invalid_day") from None
        ref_channel = item["ref_channel"]
        if type(ref_channel) is not str or ref_channel not in REF_CHANNELS:
            raise GrowthError("invalid_ref_channel")
        page_group = item["page_group"]
        if type(page_group) is not str or page_group not in PAGE_GROUPS:
            raise GrowthError("invalid_page_group")
        page_slug = item["page_slug"]
        if type(page_slug) is not str or not PAGE_SLUG_RE.fullmatch(page_slug):
            raise GrowthError("invalid_page_slug")
        _validate_no_pii_token(page_slug, "page_slug")
        postcard_code = _validate_postcard_code(item.get("postcard_code", ""), allow_empty=True)
        source_label = item["source_label"]
        if type(source_label) is not str or not SOURCE_LABEL_RE.fullmatch(source_label):
            raise GrowthError("invalid_source_label")
        _validate_no_pii_token(source_label, "source_label")
        impressions, clicks, conversions = item["impressions"], item["clicks"], item["conversions"]
        if (type(impressions) is not int or type(clicks) is not int or type(conversions) is not int):
            raise GrowthError("invalid_counts")
        if not (0 <= conversions <= clicks <= impressions <= MAX_COUNT):
            raise GrowthError("invalid_funnel_order")
        validated.append({
            "day": day_val,
            "ref_channel": ref_channel,
            "page_group": page_group,
            "page_slug": page_slug,
            "postcard_code": postcard_code,
            "impressions": impressions,
            "clicks": clicks,
            "conversions": conversions,
            "source_label": source_label,
        })
    return validated


def _pct(num: int, den: int) -> str:
    if den <= 0:
        return "—"
    return f"{(num * 100.0) / den:.1f}%"


class GrowthStore:
    """Repository for coarse web attribution snapshots and `SRC-...` postcard links."""

    def __init__(self, *, pg: PostgresStore | None = None, early_access_store: EarlyAccessStore | None = None) -> None:
        self._pg = pg
        self._ea = early_access_store
        self._lock = RLock()
        self._snapshots: dict[tuple[date, str, str, str, str], GrowthSnapshotRow] = {}
        self._postcards: dict[str, tuple[str, str, int]] = {}  # request_id -> (postcard_code, actor, at)

    def _db(self):
        assert self._pg is not None
        return self._pg.ow4_connection()

    def channel_funnel(self) -> tuple[FunnelRow, ...] | None:
        """Aggregate real Early Access requests grouped by the 9-value `ref_channel` enum."""
        with self._lock:
            if self._pg is not None:
                rows = self._db().execute(
                    "SELECT ref_channel, "
                    "count(*)::int, "
                    "count(*) FILTER (WHERE status = 'pending')::int, "
                    "count(*) FILTER (WHERE status = 'approved')::int, "
                    "count(*) FILTER (WHERE status = 'approved' AND invite_status = 'sent')::int, "
                    "count(*) FILTER (WHERE status = 'rejected')::int "
                    "FROM jt_workbench.early_access_requests GROUP BY ref_channel"
                ).fetchall()
                by_ch = {r[0]: r[1:] for r in rows}
                return tuple(
                    FunnelRow(ch, *by_ch.get(ch, (0, 0, 0, 0, 0)))
                    for ch in REF_CHANNELS
                )
            if self._ea is None:
                return None
            counts: dict[str, list[int]] = {ch: [0, 0, 0, 0, 0] for ch in REF_CHANNELS}
            for rec in self._ea.list_records():
                bucket = counts[rec.ref_channel]
                bucket[0] += 1
                if rec.status == "pending":
                    bucket[1] += 1
                elif rec.status == "approved":
                    bucket[2] += 1
                    if rec.invite_status == "sent":
                        bucket[3] += 1
                elif rec.status == "rejected":
                    bucket[4] += 1
            return tuple(FunnelRow(ch, *counts[ch]) for ch in REF_CHANNELS)

    def postcard_funnel(self) -> tuple[FunnelRow, ...]:
        """Aggregate Early Access requests linked to `SRC-...` postcard attribution codes."""
        with self._lock:
            if self._pg is not None:
                rows = self._db().execute(
                    "SELECT p.postcard_code, "
                    "count(*)::int, "
                    "count(*) FILTER (WHERE r.status = 'pending')::int, "
                    "count(*) FILTER (WHERE r.status = 'approved')::int, "
                    "count(*) FILTER (WHERE r.status = 'approved' AND r.invite_status = 'sent')::int, "
                    "count(*) FILTER (WHERE r.status = 'rejected')::int "
                    "FROM jt_workbench.growth_postcard_attributions p "
                    "JOIN jt_workbench.early_access_requests r ON r.request_id = p.request_id "
                    "GROUP BY p.postcard_code ORDER BY count(*) DESC, p.postcard_code"
                ).fetchall()
                return tuple(FunnelRow(*r) for r in rows)
            if self._ea is None:
                return ()
            by_code: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0, 0])
            for req_id, (code, _actor, _at) in self._postcards.items():
                rec = self._ea.get(req_id)
                if rec is None:
                    continue
                bucket = by_code[code]
                bucket[0] += 1
                if rec.status == "pending":
                    bucket[1] += 1
                elif rec.status == "approved":
                    bucket[2] += 1
                    if rec.invite_status == "sent":
                        bucket[3] += 1
                elif rec.status == "rejected":
                    bucket[4] += 1
            return tuple(
                FunnelRow(code, *vals)
                for code, vals in sorted(by_code.items(), key=lambda kv: (-kv[1][0], kv[0]))
            )

    def list_snapshots(self, *, page_group: str = "all", channel: str = "all", limit: int = 200) -> tuple[GrowthSnapshotRow, ...]:
        bounded = max(1, min(limit, 500))
        with self._lock:
            if self._pg is not None:
                clauses: list[str] = []
                params: list[object] = []
                if page_group != "all":
                    clauses.append("page_group = %s")
                    params.append(page_group)
                if channel != "all":
                    clauses.append("ref_channel = %s")
                    params.append(channel)
                where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
                params.append(bounded)
                rows = self._db().execute(
                    f"SELECT day, ref_channel, page_group, page_slug, postcard_code, "
                    f"impressions, clicks, conversions, source_label, imported_by, imported_at "
                    f"FROM jt_workbench.growth_funnels {where} "
                    f"ORDER BY day DESC, conversions DESC, clicks DESC, page_slug LIMIT %s",
                    tuple(params),
                ).fetchall()
                return tuple(GrowthSnapshotRow(*r) for r in rows)
            out = [
                s for s in self._snapshots.values()
                if (page_group == "all" or s.page_group == page_group)
                and (channel == "all" or s.ref_channel == channel)
            ]
            out.sort(key=lambda s: (s.day, s.conversions, s.clicks, s.page_slug), reverse=True)
            return tuple(out[:bounded])

    def import_snapshots(self, auth: Auth, actor: str, rows: list[dict]) -> int:
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            for row in rows:
                if self._pg is not None:
                    self._db().execute(
                        "INSERT INTO jt_workbench.growth_funnels "
                        "(day, ref_channel, page_group, page_slug, postcard_code, "
                        "impressions, clicks, conversions, source_label, imported_by, imported_at) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                        "ON CONFLICT (day, ref_channel, page_group, page_slug, postcard_code) DO UPDATE SET "
                        "impressions = EXCLUDED.impressions, clicks = EXCLUDED.clicks, "
                        "conversions = EXCLUDED.conversions, source_label = EXCLUDED.source_label, "
                        "imported_by = EXCLUDED.imported_by, imported_at = EXCLUDED.imported_at",
                        (row["day"], row["ref_channel"], row["page_group"], row["page_slug"],
                         row["postcard_code"], row["impressions"], row["clicks"], row["conversions"],
                         row["source_label"], actor, now),
                    )
                else:
                    key = (row["day"], row["ref_channel"], row["page_group"], row["page_slug"], row["postcard_code"])
                    self._snapshots[key] = GrowthSnapshotRow(
                        row["day"], row["ref_channel"], row["page_group"], row["page_slug"],
                        row["postcard_code"], row["impressions"], row["clicks"], row["conversions"],
                        row["source_label"], actor, now,
                    )
            auth.store.append_audit(AuditEvent(
                now, AuditAction.GROWTH_SNAPSHOT_IMPORT, actor,
                result=AuditResult.SUCCESS, growth_ref=f"batch:{len(rows)}",
            ))
            return len(rows)

    def link_postcard(self, auth: Auth, actor: str, request_id: str, postcard_code: str) -> None:
        rejection: Exception | None = None
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            if not REQ_ID_RE.fullmatch(request_id):
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.GROWTH_SNAPSHOT_IMPORT, actor,
                    result=AuditResult.DENIED, growth_ref="postcard:invalid_id",
                ))
                rejection = GrowthError("invalid_request_id")
            else:
                try:
                    code = _validate_postcard_code(postcard_code, allow_empty=False)
                except GrowthError as exc:
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.GROWTH_SNAPSHOT_IMPORT, actor,
                        result=AuditResult.DENIED, growth_ref="postcard:invalid_code",
                    ))
                    rejection = exc
                else:
                    if self._pg is not None:
                        exists = self._db().execute(
                            "SELECT 1 FROM jt_workbench.early_access_requests WHERE request_id = %s",
                            (request_id,),
                        ).fetchone()
                        if exists is None:
                            auth.store.append_audit(AuditEvent(
                                now, AuditAction.GROWTH_SNAPSHOT_IMPORT, actor,
                                result=AuditResult.DENIED, growth_ref=f"postcard:{request_id[:16]}",
                            ))
                            rejection = GrowthConflict("request_not_found")
                        else:
                            already = self._db().execute(
                                "SELECT 1 FROM jt_workbench.growth_postcard_attributions WHERE request_id = %s",
                                (request_id,),
                            ).fetchone()
                            if already is not None:
                                auth.store.append_audit(AuditEvent(
                                    now, AuditAction.GROWTH_SNAPSHOT_IMPORT, actor,
                                    result=AuditResult.DENIED, growth_ref=f"postcard:{request_id[:16]}",
                                ))
                                rejection = GrowthConflict("already_linked")
                            else:
                                self._db().execute(
                                    "INSERT INTO jt_workbench.growth_postcard_attributions "
                                    "(request_id, postcard_code, recorded_by, recorded_at) VALUES (%s, %s, %s, %s)",
                                    (request_id, code, actor, now),
                                )
                                auth.store.append_audit(AuditEvent(
                                    now, AuditAction.GROWTH_SNAPSHOT_IMPORT, actor,
                                    result=AuditResult.SUCCESS, growth_ref=f"postcard:{code.lower()}",
                                ))
                    else:
                        if self._ea is None or self._ea.get(request_id) is None:
                            auth.store.append_audit(AuditEvent(
                                now, AuditAction.GROWTH_SNAPSHOT_IMPORT, actor,
                                result=AuditResult.DENIED, growth_ref=f"postcard:{request_id[:16]}",
                            ))
                            rejection = GrowthConflict("request_not_found")
                        elif request_id in self._postcards:
                            auth.store.append_audit(AuditEvent(
                                now, AuditAction.GROWTH_SNAPSHOT_IMPORT, actor,
                                result=AuditResult.DENIED, growth_ref=f"postcard:{request_id[:16]}",
                            ))
                            rejection = GrowthConflict("already_linked")
                        else:
                            self._postcards[request_id] = (code, actor, now)
                            auth.store.append_audit(AuditEvent(
                                now, AuditAction.GROWTH_SNAPSHOT_IMPORT, actor,
                                result=AuditResult.SUCCESS, growth_ref=f"postcard:{code.lower()}",
                            ))
        if rejection is not None:
            raise rejection


def _render_growth_page(
    session: Session,
    *,
    channels: tuple[FunnelRow, ...] | None,
    postcards: tuple[FunnelRow, ...],
    snapshots: tuple[GrowthSnapshotRow, ...],
    page_group: str,
    channel_filter: str,
    can_write: bool,
    notice: str = "",
    error_notice: str = "",
    status: int = 200,
) -> Response:
    notice_html = f'<p class="notice" role="status">{escape(notice)}</p>' if notice else ""
    error_html = f'<p class="error" role="alert">{escape(error_notice)}</p>' if error_notice else ""

    if channels is None:
        channel_section = '''
          <section class="panel dash-unavailable" role="status">
            <strong>Early Access 申请表暂未接入</strong>
            <p class="muted">当前环境未连接 <code>early_access_requests</code>，无法聚合真实申请转化漏斗（零假数据）。</p>
          </section>'''
        kpi_html = ""
    else:
        tot = sum(r.total for r in channels)
        app_n = sum(r.approved for r in channels)
        inv_n = sum(r.invited for r in channels)
        pend_n = sum(r.pending for r in channels)
        ch_rows = "".join(
            f'<tr><td><code>{escape(r.key)}</code> · {escape(REF_CHANNEL_LABELS.get(r.key, r.key))}</td>'
            f'<td>{r.total:,}</td><td>{r.pending:,}</td><td>{r.approved:,}</td>'
            f'<td>{r.invited:,}</td><td>{r.rejected:,}</td>'
            f'<td>{_pct(r.approved, r.total)}</td><td>{_pct(r.invited, r.approved)}</td></tr>'
            for r in channels
        )
        kpi_html = f'''
          <dl class="fc-kpis">
            <div class="panel fc-kpi"><dt>真实申请总数</dt><dd>{tot:,}</dd></div>
            <div class="panel fc-kpi"><dt>待审批</dt><dd>{pend_n:,}</dd></div>
            <div class="panel fc-kpi"><dt>已批准（批准率）</dt><dd>{app_n:,}<small>{_pct(app_n, tot)}</small></dd></div>
            <div class="panel fc-kpi"><dt>已发邀请（投递率）</dt><dd>{inv_n:,}<small>{_pct(inv_n, app_n)}</small></dd></div>
          </dl>'''
        channel_section = f'''
          <section class="panel table-panel gr-panel">
            <div class="fc-count"><strong>真实入库转化漏斗：Early Access 9 渠道归因</strong>（实时聚合 <code>early_access_requests</code>，零 PII）</div>
            <div class="wb-table-scroll"><table><thead><tr>
              <th scope="col">渠道（ref_channel）</th><th scope="col">申请</th><th scope="col">待审</th>
              <th scope="col">批准</th><th scope="col">已发邀请</th><th scope="col">驳回</th>
              <th scope="col">批准率</th><th scope="col">邀请率</th>
            </tr></thead><tbody>{ch_rows}</tbody></table></div>
          </section>'''

    pc_rows = "".join(
        f'<tr><td><code>{escape(r.key)}</code></td><td>{r.total:,}</td><td>{r.pending:,}</td>'
        f'<td>{r.approved:,}</td><td>{r.invited:,}</td><td>{r.rejected:,}</td>'
        f'<td>{_pct(r.approved, r.total)}</td></tr>'
        for r in postcards
    ) or '<tr><td colspan="7">暂无已绑定 <code>SRC-...</code> 明信片归因码的申请记录。</td></tr>'

    group_opts = {"all": "全部页面组", **PAGE_GROUP_LABELS}
    ch_opts = {"all": "全部渠道", **REF_CHANNEL_LABELS}
    snap_filter = f'''
      <form class="panel fb-filters" method="get" action="{PATH}" aria-label="筛选外部流量快照">
        <label>页面组<select name="page_group">{pages.select_options(group_opts, page_group)}</select></label>
        <label>来源渠道<select name="channel">{pages.select_options(ch_opts, channel_filter)}</select></label>
        <button type="submit">筛选</button>
        <a href="{PATH}">重置</a>
      </form>'''

    if not snapshots:
        snap_body = '''
          <section class="panel dash-unavailable" role="status">
            <strong>外部流量曝光统计尚未接入或未导入快照</strong>
            <p class="muted">当前 <code>growth_funnels</code> 暂无聚合快照。上方 Early Access 漏斗为真实入库数据；官网 2.0 <code>/guides</code> 与 4 个免费微工具（<code>visa-free-checker</code>、<code>china-ticket-release-calculator</code>、<code>alipay-wechat-fee-calculator</code>、<code>china-train-vs-flight</code>）的曝光/点击数据仅在导入聚合 JSON 后展示，绝不填充假数字。</p>
          </section>'''
    else:
        total_imp = sum(s.impressions for s in snapshots)
        total_clk = sum(s.clicks for s in snapshots)
        total_cv = sum(s.conversions for s in snapshots)
        s_rows = "".join(
            f'<tr><td><time>{s.day.isoformat()}</time></td>'
            f'<td><code>{escape(s.ref_channel)}</code></td>'
            f'<td><code>{escape(s.page_group)}</code></td>'
            f'<td><code>{escape(s.page_slug)}</code></td>'
            f'<td><code>{escape(s.postcard_code or "—")}</code></td>'
            f'<td>{s.impressions:,}</td><td>{s.clicks:,}</td><td>{s.conversions:,}</td>'
            f'<td>{_pct(s.clicks, s.impressions)}</td><td>{_pct(s.conversions, s.clicks)}</td>'
            f'<td><code>{escape(s.source_label)}</code></td></tr>'
            for s in snapshots
        )
        snap_body = f'''
          <section class="panel table-panel gr-panel">
            <div class="fc-count"><strong>已导入官网 2.0 粗粒度聚合快照</strong>（曝光 {total_imp:,} · 点击 {total_clk:,} · 转化 {total_cv:,} · CTR {_pct(total_clk, total_imp)} · CVR {_pct(total_cv, total_clk)}）</div>
            <div class="wb-table-scroll"><table><thead><tr>
              <th scope="col">日期</th><th scope="col">渠道</th><th scope="col">页面组</th><th scope="col">Slug</th>
              <th scope="col">明信片码</th><th scope="col">曝光</th><th scope="col">点击</th><th scope="col">转化</th>
              <th scope="col">CTR</th><th scope="col">CVR</th><th scope="col">来源标记</th>
            </tr></thead><tbody>{s_rows}</tbody></table></div>
          </section>'''

    tools_chip = "".join(f'<span class="ea-channel-chip"><code>{escape(t)}</code></span>' for t in MICRO_TOOLS)
    guides_chip = "".join(f'<span class="ea-channel-chip"><code>{escape(g)}</code></span>' for g in GUIDE_SLUGS)

    write_forms = ""
    if can_write:
        write_forms = f'''
          <div class="ea-tools-grid">
            <section class="panel ea-tool">
              <h2>导入官网 2.0 聚合快照（JSON）</h2>
              <p class="muted">严格零用户 PII、零邮箱、零 IP；按天 + 渠道 + 页面 + 可选明信片码聚合，单次最多 {MAX_IMPORT_BATCH} 行，满足 <code>0 &lt;= conversions &lt;= clicks &lt;= impressions</code>。</p>
              <form method="post" action="{PATH}/import">
                {pages.csrf_field(session.csrf)}
                <label>快照 JSON<textarea name="payload" rows="7" required placeholder='{{"rows":[{{"day":"2026-12-23","ref_channel":"google","page_group":"tool","page_slug":"visa-free-checker","postcard_code":"","impressions":120,"clicks":34,"conversions":6,"source_label":"gsc-daily"}}]}}'></textarea></label>
                <button type="submit">校验并导入聚合快照</button>
              </form>
            </section>
            <section class="panel ea-tool">
              <h2>绑定明信片归因码（<code>SRC-...</code>）</h2>
              <p class="muted">将已存在的 Early Access 申请 ID 关联至明信片二维码批次（只追加，不写入邮箱）。</p>
              <form method="post" action="{PATH}/postcards">
                {pages.csrf_field(session.csrf)}
                <label>申请 ID（32 位十六进制）<input name="request_id" maxlength="32" required></label>
                <label>明信片归因码（SRC-...）<input name="postcard_code" maxlength="28" placeholder="SRC-GZ-CAFE01" required></label>
                <button type="submit">绑定归因码</button>
              </form>
            </section>
          </div>'''

    return pages.page(
        "增长与归因看板",
        f'''
        <div class="page-heading">
          <div>
            <div class="pk-kicker">OW4 · 官网 2.0 SEO/GEO · 明信片 SRC-... 归因</div>
            <h1>增长与归因看板</h1>
          </div>
        </div>
        <p class="notice"><strong>真实性边界：</strong>页面明确区分「实时数据库真实转化（<code>early_access_requests</code>）」与「人工/离线导入的粗粒度外部流量快照（<code>growth_funnels</code>）」，严禁任何用户明文邮箱、IP 或假曝光数字。</p>
        {notice_html}
        {error_html}
        {kpi_html}
        {channel_section}
        <section class="panel table-panel gr-panel">
          <div class="fc-count"><strong>明信片二维码（<code>SRC-...</code>）真实转化漏斗</strong></div>
          <div class="wb-table-scroll"><table><thead><tr>
            <th scope="col">明信片码</th><th scope="col">申请</th><th scope="col">待审</th>
            <th scope="col">批准</th><th scope="col">已发邀请</th><th scope="col">驳回</th><th scope="col">批准率</th>
          </tr></thead><tbody>{pc_rows}</tbody></table></div>
        </section>
        <section class="panel ea-channels">
          <strong>4 个免费微工具：</strong>{tools_chip}
        </section>
        <section class="panel ea-channels">
          <strong>8 篇 /guides 指南：</strong>{guides_chip}
        </section>
        {snap_filter}
        {snap_body}
        {write_forms}
        ''',
        session=session,
        status=status,
    )


def register_growth_console(
    app: FastAPI,
    auth: Auth,
    origin: str,
    *,
    store: GrowthStore,
) -> None:
    from .app import read_form, session_token

    @app.get(PATH)
    def growth_page(request: Request) -> Response:
        rejection: Exception | None = None
        page_group = request.query_params.get("page_group", "all")
        channel_filter = request.query_params.get("channel", "all")
        with auth.store.locked(), store._lock:
            session = auth.require_session(session_token(request))
            if session.role not in GROWTH_READ_ROLES:
                auth.store.append_audit(AuditEvent(int(auth.clock()), AuditAction.VIEW, session.username, result=AuditResult.DENIED))
                rejection = AccessDenied()
            else:
                if (page_group != "all" and page_group not in PAGE_GROUPS) or (
                    channel_filter != "all" and channel_filter not in REF_CHANNELS
                ):
                    rejection = HTTPException(400, "筛选参数无效。")
                else:
                    auth.store.append_audit(AuditEvent(int(auth.clock()), AuditAction.VIEW, session.username))
                    channels = store.channel_funnel()
                    postcards = store.postcard_funnel()
                    snapshots = store.list_snapshots(page_group=page_group, channel=channel_filter)
        if rejection is not None:
            raise rejection
        return _render_growth_page(
            session,
            channels=channels,
            postcards=postcards,
            snapshots=snapshots,
            page_group=page_group,
            channel_filter=channel_filter,
            can_write=session.role in GROWTH_WRITE_ROLES,
        )

    @app.post(PATH + "/import")
    async def growth_import(request: Request) -> Response:
        fields = await read_form(request, origin, ("payload", "csrf"), limit=MAX_IMPORT_FORM_BYTES)
        token = session_token(request)

        def execute() -> Response:
            rejection: Exception | None = None
            with auth.store.locked(), store._lock:
                session = auth.require_session(token, csrf=fields["csrf"])
                if session.role not in GROWTH_WRITE_ROLES:
                    auth.store.append_audit(AuditEvent(
                        int(auth.clock()), AuditAction.GROWTH_SNAPSHOT_IMPORT, session.username,
                        result=AuditResult.DENIED, growth_ref="import:denied_role",
                    ))
                    rejection = AccessDenied()
                else:
                    try:
                        rows = validate_snapshot_batch(fields["payload"])
                    except GrowthError as exc:
                        err_code = str(exc).replace(":", "_")[:48]
                        auth.store.append_audit(AuditEvent(
                            int(auth.clock()), AuditAction.GROWTH_SNAPSHOT_IMPORT, session.username,
                            result=AuditResult.DENIED, growth_ref=f"invalid:{err_code}"[:64],
                        ))
                        rejection = HTTPException(400, f"快照校验失败：{exc}")
                    else:
                        store.import_snapshots(auth, session.username, rows)
            if rejection is not None:
                raise rejection
            return RedirectResponse(PATH, status_code=303)

        return await to_thread(execute)

    @app.post(PATH + "/postcards")
    async def growth_link_postcard(request: Request) -> Response:
        fields = await read_form(request, origin, ("request_id", "postcard_code", "csrf"))
        token = session_token(request)

        def execute() -> Response:
            rejection: Exception | None = None
            with auth.store.locked(), store._lock:
                session = auth.require_session(token, csrf=fields["csrf"])
                if session.role not in GROWTH_WRITE_ROLES:
                    auth.store.append_audit(AuditEvent(
                        int(auth.clock()), AuditAction.GROWTH_SNAPSHOT_IMPORT, session.username,
                        result=AuditResult.DENIED, growth_ref="postcard:denied_role",
                    ))
                    rejection = AccessDenied()
                else:
                    try:
                        store.link_postcard(
                            auth, session.username,
                            fields["request_id"].strip(), fields["postcard_code"].strip(),
                        )
                    except GrowthConflict as exc:
                        rejection = HTTPException(409, f"绑定冲突：{exc}")
                    except GrowthError as exc:
                        rejection = HTTPException(400, f"参数无效：{exc}")
            if rejection is not None:
                raise rejection
            return RedirectResponse(PATH, status_code=303)

        return await to_thread(execute)
