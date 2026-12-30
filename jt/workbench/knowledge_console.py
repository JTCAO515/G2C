"""Read-only Knowledge Base Panoramic Console (`/admin/knowledge`) for jtadmin (#2740).

Dynamically discovers and renders all read-only Go2China knowledge assets without hardcoding
city or domain lists:
  - Official places (`knowledge/places/*.v1.json`) + 8-language sidecars (`knowledge/places/i18n/*.json`)
    + optional Picks editorial overlays (`knowledge/places/picks/*.overlay.v1.json`)
  - Strictly isolated S3 community leads (`knowledge/places/community/*.json`)
  - Official attraction booking rules (`knowledge/attractions/booking-rules.v1.json`,
    fallback `backend/fact/cj_fact/attraction_booking_rules.v1.json`)
  - Vertical domain packs (`knowledge/domains/*/*.v1.json` + `index.v1.json` SHA-256 verification)
  - Sourcing hubs (`knowledge/sourcing/*.v1.json`)
  - Visitor baseline entries (`knowledge/visitor/entries/*.json`)

Security & reliability invariants:
  - Strictly read-only, zero JS, zero inline style, strict CSP SHA-256 parity, zero PII.
  - Strict query parameter allowlists (unknown/duplicate/invalid values return 400).
  - Every external URL validated via `_safe_https_url()` (blocks `javascript:`, `data:`, `http:`, credentials).
  - Fail-safe, never 500: missing subdirectories degrade honestly to `0 条 / 尚未入仓`;
    corrupt individual JSON files emit a top warning strip without crashing the console.
  - Never exposes host filesystem paths in HTML, warnings, or JSON responses.
"""

from __future__ import annotations

import gc
import hashlib
import json
import math
import re
from asyncio import to_thread
from collections import Counter
from dataclasses import dataclass, replace
from datetime import date, timedelta
from html import escape
from pathlib import Path
import secrets
from threading import Lock, RLock
from typing import TYPE_CHECKING, Any
from urllib.parse import quote, urlencode, urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from . import facts_console, pages
from .auth import AccessDenied, Auth
from .commerce_console import scrub_pii
from .picks_protocol import china_today
from .rbac import KNOWLEDGE_READ_ROLES, KNOWLEDGE_TRIAGE_WRITE_ROLES
from .store import AuditAction, AuditEvent, AuditResult, Role, Session

if TYPE_CHECKING:
    from .postgres import PostgresStore

PATH = "/admin/knowledge"
SUMMARY_JSON_PATH = "/admin/knowledge/summary.json"
TRIAGE_TICKETS_PATH = "/admin/knowledge/triage/tickets"
EXPIRING_DAYS = 14
URGENT_72H_DAYS = 3
TEMP_NOTICE_MAX_SPAN_DAYS = 21
PAGE_SIZE = 30
MAX_PAGE = 10_000
MAX_QUERY_LEN = 96

CONTAINER_KNOWLEDGE_DIR = Path("/workbench/knowledge")
REPO_KNOWLEDGE_DIR = Path(__file__).resolve().parents[2] / "knowledge"
CONTAINER_FACT_DIR = Path("/workbench/backend/fact/cj_fact")
REPO_FACT_DIR = Path(__file__).resolve().parents[2] / "backend" / "fact" / "cj_fact"

SUPPORTED_LANGS: tuple[str, ...] = ("zh", "en", "fr", "ja", "ru", "es", "ko", "de")
SIDECAR_LANGS: tuple[str, ...] = ("fr", "ja", "ru", "es", "ko", "de")

TABS: dict[str, str] = {
    "overview": "总览矩阵",
    "triage": "冲突与到期分诊",
    "places": "城市与地点",
    "bookings": "景区预约",
    "domains": "垂直知识库",
}

TRIAGE_QUEUES: dict[str, str] = {
    "expiring_14d": "14 天内到期与已过期（含临时公告）",
    "conflicts": "conflicts 待消歧冲突条目",
    "recheck": "needs_recheck_fields 待复核清单",
    "missing_coords": "缺坐标与非 CC0 坐标待补全",
    "all": "全部待分诊项",
}

TRIAGE_SEVERITY_LABELS: dict[str, str] = {
    "p0_expired": "P0 已过期",
    "p0_72h": "P0 72h 极急",
    "p1_14d": "P1 14 天内到期",
    "p1_conflict": "P1 冲突消歧",
    "p2_recheck": "P2 待复核字段",
    "p2_coords": "P2 缺坐标/非 CC0",
}

DOMAIN_TRIAGE_LABELS: dict[str, str] = {
    "conflicts": "仅含待消歧冲突 (conflicts)",
    "recheck": "仅含待复核字段 (needs_recheck)",
    "expiring": "仅已过期或 14 天内到期",
    "dual_verified": "仅双源交叉核验 (dual_verified)",
}

PLACE_SCOPE_LABELS: dict[str, str] = {
    "": "全部官方地点",
    "lio_picks": "仅 Lio's Picks",
    "official_only": "仅零佣金官方专属 (ADR-0018)",
    "wgs84_cc0": "仅已核 WGS-84 (CC0) 坐标",
    "missing_coords": "仅无坐标待补全",
    "hotels_with_card": "仅已配酒店分店卡",
    "hotels_missing_card": "仅缺酒店分店卡待补全",
    "community": "仅 S3 社区隔离线索",
}

TRIAGE_TICKET_STATES: tuple[str, ...] = ("open", "in_progress", "resolved", "dismissed")
TRIAGE_TICKET_STATE_LABELS: dict[str, str] = {
    "open": "待认领",
    "in_progress": "处理中",
    "resolved": "已解决",
    "dismissed": "已忽略",
}
TRIAGE_KINDS: tuple[str, ...] = ("conflict", "expiring", "missing_coords", "recheck")
TRIAGE_ASSET_KINDS: tuple[str, ...] = ("domain_entry", "booking", "place")

FRESHNESS_LABELS: dict[str, str] = {
    "expired": "已过期",
    "expiring": "14 天内到期",
    "fresh": "正常",
}

OFFICIAL_ONLY_LABELS: dict[str, str] = {
    "1": "仅零佣金官方专属 (partner_links=false)",
}

EVIDENCE_LABELS: dict[str, str] = {
    "official_fact": "官方事实 (official_fact)",
    "community_experience": "社区经验 (community_experience)",
    "unverified_lead": "待核实线索 (unverified_lead)",
}

CATEGORY_LABELS: dict[str, str] = {
    "attraction": "景点",
    "food": "美食",
    "hotel": "酒店",
    "shopping": "购物",
    "hub": "交通枢纽",
    "experience": "体验",
    "entertainment": "演艺娱乐",
    "service": "服务设施",
    "booking_lead": "预约线索",
}

REQUIREMENT_LABELS: dict[str, str] = {
    "required": "必须预约",
    "recommended": "建议预约",
    "not_required": "免预约",
    "walk_in": "现场购票",
    "varies": "视时段而定",
}

PASSPORT_LABELS: dict[str, str] = {
    "accepted": "支持护照",
    "required": "须持护照原件",
    "manual_window": "护照走人工窗口",
    "not_stated": "官方未明示（建议现场确认）",
}

WEEKDAY_LABELS: dict[str, str] = {
    "monday": "周一",
    "tuesday": "周二",
    "wednesday": "周三",
    "thursday": "周四",
    "friday": "周五",
    "saturday": "周六",
    "sunday": "周日",
}

# Optional display-name enrichment for common Chinese city slugs; unknown cities render automatically.
CITY_DISPLAY_FALLBACK: dict[str, tuple[str, str]] = {
    "beijing": ("北京", "Beijing"),
    "shanghai": ("上海", "Shanghai"),
    "guangzhou": ("广州", "Guangzhou"),
    "shenzhen": ("深圳", "Shenzhen"),
    "chengdu": ("成都", "Chengdu"),
    "chongqing": ("重庆", "Chongqing"),
    "xian": ("西安", "Xi'an"),
    "hangzhou": ("杭州", "Hangzhou"),
    "suzhou": ("苏州", "Suzhou"),
    "nanjing": ("南京", "Nanjing"),
    "qingdao": ("青岛", "Qingdao"),
    "kunming": ("昆明", "Kunming"),
    "xiamen": ("厦门", "Xiamen"),
    "guilin": ("桂林", "Guilin"),
    "zhangjiajie": ("张家界", "Zhangjiajie"),
    "lijiang": ("丽江", "Lijiang"),
    "dali": ("大理", "Dali"),
    "sanya": ("三亚", "Sanya"),
    "harbin": ("哈尔滨", "Harbin"),
    "wuhan": ("武汉", "Wuhan"),
    "changsha": ("长沙", "Changsha"),
    "tianjin": ("天津", "Tianjin"),
    "huangshan": ("黄山", "Huangshan"),
    "dunhuang": ("敦煌", "Dunhuang"),
    "lhasa": ("拉萨", "Lhasa"),
    "hongkong": ("香港", "Hong Kong"),
    "macau": ("澳门", "Macau"),
    "foshan": ("佛山", "Foshan"),
    "yiwu": ("义乌", "Yiwu"),
    "national": ("全国通用", "National"),
    "gba": ("粤港澳大湾区", "Greater Bay Area"),
}

DOMAIN_DISPLAY_FALLBACK: dict[str, str] = {
    "care-and-wellness": "医疗陪诊与康养导航",
    "community-and-pitfalls": "社区避坑与实操陷阱",
    "corridors-and-decisions": "经典线路与决策树",
    "events-cruise-gba": "赛事邮轮与大湾区",
    "food-and-allergens": "餐饮清真素食与过敏原",
    "policies-and-safety": "签证免签政策与安全应急",
    "services-and-channels": "支付通信物流与在地服务",
    "transport": "机场高铁地铁与跨城交通",
    "attractions-booking-master": "景区预约总库",
    "living-and-expat-ops": "长期旅居与外籍生活",
    "experiences-nightlife-family": "夜游演艺与亲子体验",
    "transit-hubs-and-ports-240h": "240h 过境免签口岸与枢纽",
    "payments-tax-refund-and-shopping": "支付退税与购物指南",
    "sourcing-and-trade-fairs": "外贸采购与展会指南",
    "winter-ski-and-outdoor": "冰雪滑雪与户外徒步",
    "accessibility-senior-and-solo-travel": "无障碍银发与独行指南",
    "sourcing": "商贸与产业带采购",
    "visitor-basics": "访客基础事实库 (cj_fact)",
}

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,127}$")
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,191}$")
FIELD_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$")
HEX32_RE = re.compile(r"^[0-9a-f]{32}$")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_CACHE_LOCK = Lock()
# Serializes snapshot rebuilds (always acquired OUTSIDE _CACHE_LOCK) so midnight rollovers
# or concurrent cache misses coalesce into a single build instead of spawning parallel copies.
_BUILD_LOCK = Lock()
# Keyed by (knowledge_root, fact_dir) -> (today_iso, fingerprint, snapshot).
# Evicts stale entry + collects garbage BEFORE rebuilding so a 512MB container never holds
# two full KnowledgeSnapshot graphs simultaneously across day rollover or corpus refresh.
_SNAPSHOT_CACHE: dict[tuple[str, str], tuple[str, str, "KnowledgeSnapshot"]] = {}
_CACHE_MAX = 8


@dataclass(frozen=True)
class SourceRef:
    label: str
    url: str
    tier: str = ""
    excerpt: str = ""


@dataclass(frozen=True)
class PlaceI18nPreview:
    lang: str
    name: str
    intro_short: str
    aliases: tuple[str, ...]
    review_status: str


@dataclass(frozen=True)
class PlaceRecord:
    place_id: str
    city: str
    city_zh: str
    city_en: str
    category: str
    subcategory: str
    name_zh: str
    name_en: str
    aliases_zh: tuple[str, ...]
    aliases_en: tuple[str, ...]
    district_zh: str
    address_zh: str
    address_en: str
    nearest_metro: str
    lat: float | None
    lng: float | None
    coord_source: str
    coord_system: str
    hours_zh: str
    ticket_summary: str
    ticket_booking: str
    ticket_price: str
    ticket_closed_weekdays: tuple[str, ...]
    ticket_booking_channel: str
    passport_required: bool | None
    visit_minutes: int | None
    best_time_zh: str
    intro_short_zh: str
    intro_short_en: str
    intro_long_zh: str
    intro_long_en: str
    applicability: str
    notes: str
    foreigner_signals: dict[str, Any]
    is_lio_pick: bool
    editorial_reason: str
    official_only: bool
    linked_booking_rule_id: str | None
    is_community: bool
    evidence_type: str
    source_tier: str
    confidence: str
    checked_on: date | None
    expires_on: date | None
    freshness_state: str
    days_remaining: int | None
    review_note: str
    review_status: str
    sources: tuple[SourceRef, ...]
    i18n_langs: tuple[str, ...]
    i18n_previews: tuple[PlaceI18nPreview, ...]
    source_file: str
    coord_license: str = ""
    is_wgs84_cc0: bool = False
    has_hotel_ops_card: bool = False
    linked_hotel_card_ids: tuple[str, ...] = ()
    dual_verified: bool | None = None
    conflicts: tuple[str, ...] = ()


@dataclass(frozen=True)
class BookingRuleRecord:
    rule_id: str
    city_slug: str
    city_zh: str
    city_en: str
    name_zh: str
    name_en: str
    aliases: tuple[str, ...]
    requirement: str
    window_days: int | None
    release_time: str
    passport: str
    closed_weekdays: tuple[str, ...]
    open_on_public_holidays: bool | None
    limits_zh: tuple[str, ...]
    limits_en: tuple[str, ...]
    notes_zh: tuple[str, ...]
    notes_en: tuple[str, ...]
    official_channel_zh: str
    official_channel_en: str
    official_channel_url: str | None
    partner_links: bool | None
    official_only: bool
    sources: tuple[SourceRef, ...]
    checked_on: date | None
    expires_on: date | None
    freshness_state: str
    days_remaining: int | None
    source_file: str
    dual_verified: bool | None = None
    conflicts: tuple[str, ...] = ()


@dataclass(frozen=True)
class DomainEntryRecord:
    entry_id: str
    domain_slug: str
    domain_label: str
    source_kind: str  # "domain_pack" | "sourcing" | "visitor"
    pack_id: str
    subtopic: str
    cities: tuple[str, ...]
    tags: tuple[str, ...]
    evidence_type: str
    source_tier: str
    confidence: str
    update_cadence: str
    title_zh: str
    title_en: str
    summary_zh: str
    summary_en: str
    applicability_who: str
    applicability_when: str
    applicability_conditions: tuple[str, ...]
    applicability_limitations: tuple[str, ...]
    applicability_text: str
    steps_zh: tuple[str, ...]
    steps_en: tuple[str, ...]
    pitfalls: tuple[str, ...]
    official_only: bool
    compliance_boundary: str
    structured_facts: dict[str, Any]
    sources: tuple[SourceRef, ...]
    conflicts: tuple[str, ...]
    needs_recheck_fields: tuple[str, ...]
    checked_on: date | None
    expires_on: date | None
    freshness_state: str
    days_remaining: int | None
    source_file: str
    dual_verified: bool | None = None


@dataclass(frozen=True)
class CityCoverageSummary:
    slug: str
    name_zh: str
    name_en: str
    places_count: int
    lio_picks_count: int
    official_only_count: int
    missing_coords_count: int
    community_count: int
    bookings_count: int
    full_8lang_count: int
    i18n_8lang_pct: float
    wgs84_coords_count: int = 0
    wgs84_cc0_count: int = 0
    wgs84_non_cc0_count: int = 0
    gcj02_coords_count: int = 0
    wgs84_coverage_pct: float = 0.0
    total_coords_pct: float = 0.0
    hotels_count: int = 0
    hotel_cards_covered_count: int = 0
    hotel_cards_coverage_pct: float | None = None


@dataclass(frozen=True)
class DomainCoverageSummary:
    slug: str
    label: str
    source_kind: str
    file_count: int
    entry_count: int
    official_fact_count: int
    community_experience_count: int
    unverified_lead_count: int
    expired_count: int
    expiring_count: int


@dataclass(frozen=True)
class DomainsIndexStatus:
    present: bool
    status: str  # "verified" | "mismatch" | "corrupt" | "missing"
    corpus_sha256: str | None
    expected_sha256: str | None
    total_files: int
    total_entries: int


@dataclass(frozen=True)
class KnowledgeSnapshot:
    today: date
    places: tuple[PlaceRecord, ...]
    community_places: tuple[PlaceRecord, ...]
    bookings: tuple[BookingRuleRecord, ...]
    domain_entries: tuple[DomainEntryRecord, ...]
    city_summaries: tuple[CityCoverageSummary, ...]
    domain_summaries: tuple[DomainCoverageSummary, ...]
    domains_index: DomainsIndexStatus
    i18n_langs_loaded: tuple[str, ...]
    counts: dict[str, int]
    warnings: tuple[str, ...]
    places_dir_present: bool
    community_dir_present: bool
    bookings_file_present: bool
    domains_dir_present: bool
    sourcing_dir_present: bool
    visitor_dir_present: bool


def _is_real_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _is_real_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val)


def _extract_dual_verified(raw: dict[str, Any], sf: dict[str, Any] | None = None) -> bool | None:
    """Forward-compatible boolean extractor for Carbon-vs-Codex dual-source verification."""
    val = raw.get("dual_verified")
    if isinstance(val, bool):
        return val
    if isinstance(sf, dict):
        sf_val = sf.get("dual_verified")
        if isinstance(sf_val, bool):
            return sf_val
    return None


def is_temporary_announcement(
    checked_on: date | None,
    expires_on: date | None,
    update_cadence: str = "",
) -> bool:
    """Flag short-lived event/holiday notices so operators never reuse expired temporary promises."""
    if update_cadence == "event_driven":
        return True
    if checked_on is not None and expires_on is not None:
        return (expires_on - checked_on).days <= TEMP_NOTICE_MAX_SPAN_DAYS
    return False


def _expiring_severity(freshness_state: str, days_remaining: int | None) -> str:
    if freshness_state == "expired" or (days_remaining is not None and days_remaining <= 0):
        return "p0_expired"
    if days_remaining is not None and days_remaining <= URGENT_72H_DAYS:
        return "p0_72h"
    return "p1_14d"


def _safe_https_url(raw: Any) -> str | None:
    """Allow strictly `https://` URLs with no credentials, control chars, whitespace, backslashes, or invalid ports."""
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if (
        not text
        or len(text) > 2048
        or any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F for ch in text)
    ):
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
        or "\\" in parts.netloc
    ):
        return None
    return text


def _parse_iso_date(raw: Any) -> date | None:
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not ISO_DATE_RE.fullmatch(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _freshness(today: date, expires_on: date | None) -> tuple[str, int | None]:
    if expires_on is None:
        return "unknown", None
    days_remaining = (expires_on - today).days
    if today >= expires_on:
        return "expired", days_remaining
    if expires_on <= today + timedelta(days=EXPIRING_DAYS):
        return "expiring", days_remaining
    return "fresh", days_remaining


def _clean_str(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, str):
        return val.strip()
    return str(val).strip()


def _str_tuple(val: Any) -> tuple[str, ...]:
    if not isinstance(val, list):
        return ()
    out: list[str] = []
    for item in val:
        text = _clean_str(item)
        if text:
            out.append(text)
    return tuple(out)


def _normalize_city_slug(raw: Any) -> str:
    text = _clean_str(raw).lower().replace("'", "").replace(" ", "").replace("-", "_")
    text = re.sub(r"[^a-z0-9_]", "", text)
    return text


def _city_names(slug: str, doc_zh: str = "", doc_en: str = "") -> tuple[str, str]:
    fb_zh, fb_en = CITY_DISPLAY_FALLBACK.get(slug, ("", ""))
    zh = doc_zh or fb_zh or slug
    en = doc_en or fb_en or slug.replace("_", " ").replace("-", " ").title()
    return zh, en


def _domain_label(slug: str) -> str:
    zh = DOMAIN_DISPLAY_FALLBACK.get(slug, "")
    return f"{zh} ({slug})" if zh else slug


def _extract_sources(raw_sources: Any, *, extra_urls: tuple[tuple[str, Any], ...] = ()) -> tuple[SourceRef, ...]:
    refs: list[SourceRef] = []
    seen: set[str] = set()

    def _add(label: str, raw_url: Any, tier: str = "", excerpt: str = "") -> None:
        safe = _safe_https_url(raw_url)
        if not safe or safe in seen:
            return
        seen.add(safe)
        host = urlsplit(safe).hostname or "官方来源"
        refs.append(SourceRef(label=(label or host)[:80], url=safe, tier=tier[:12], excerpt=excerpt[:280]))

    for label, raw_url in extra_urls:
        _add(label, raw_url)

    if isinstance(raw_sources, list):
        for item in raw_sources:
            if isinstance(item, str):
                _add("", item)
            elif isinstance(item, dict):
                pub = item.get("publisher")
                if isinstance(pub, dict):
                    label = _clean_str(pub.get("zh") or pub.get("en"))
                else:
                    label = _clean_str(pub)
                _add(
                    label,
                    item.get("url"),
                    tier=_clean_str(item.get("tier")),
                    excerpt=_clean_str(item.get("excerpt")),
                )
    return tuple(refs)


def _read_json_safe(
    path: Path,
    allowed_root: Path,
    rel_label: str,
    warnings: list[str],
) -> tuple[Any | None, bytes | None]:
    try:
        if path.is_symlink():
            warnings.append(f"已跳过符号链接文件：{rel_label}")
            return None, None
        root_resolved = allowed_root.resolve()
        file_resolved = path.resolve(strict=True)
        if not file_resolved.is_relative_to(root_resolved):
            warnings.append(f"已拒绝越界路径：{rel_label}")
            return None, None
        raw = file_resolved.read_bytes()
    except OSError:
        warnings.append(f"无法读取数据文件：{rel_label}")
        return None, None
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        warnings.append(f"JSON 格式损坏，已跳过：{rel_label}")
        return None, None
    return doc, raw


def resolve_knowledge_root(explicit: Path | None = None) -> Path:
    if explicit is not None:
        return Path(explicit)
    if CONTAINER_KNOWLEDGE_DIR.is_dir():
        return CONTAINER_KNOWLEDGE_DIR
    return REPO_KNOWLEDGE_DIR


def _resolve_fact_dir(explicit_knowledge: Path | None, explicit_fact: Path | None) -> Path | None:
    if explicit_fact is not None:
        return Path(explicit_fact)
    if explicit_knowledge is not None:
        return None
    if CONTAINER_FACT_DIR.is_dir():
        return CONTAINER_FACT_DIR
    if REPO_FACT_DIR.is_dir():
        return REPO_FACT_DIR
    return None


def _dir_fingerprint(knowledge_root: Path, fact_dir: Path | None) -> str:
    hasher = hashlib.sha256()
    targets: list[Path] = [
        knowledge_root / "places",
        knowledge_root / "places" / "i18n",
        knowledge_root / "places" / "picks",
        knowledge_root / "places" / "community",
        knowledge_root / "hotels",
        knowledge_root / "attractions",
        knowledge_root / "domains",
        knowledge_root / "sourcing",
        knowledge_root / "visitor" / "entries",
    ]
    if fact_dir is not None:
        targets.append(fact_dir)
    entries: list[str] = []
    for base in targets:
        if not base.is_dir():
            continue
        if base.name == "domains":
            paths = sorted(base.rglob("*.json"))
        else:
            paths = sorted(base.glob("*.json"))
        for p in paths:
            try:
                st = p.lstat()
            except OSError:
                continue
            entries.append(f"{p}:{st.st_size}:{st.st_mtime_ns}")
    hasher.update("\n".join(entries).encode("utf-8"))
    return hasher.hexdigest()


def _format_metro(raw: Any) -> str:
    if isinstance(raw, str):
        return raw.strip()
    if isinstance(raw, dict):
        parts = [
            _clean_str(raw.get("station_zh") or raw.get("station")),
            _clean_str(raw.get("station_en")),
            _clean_str(raw.get("line")),
            f"出口 {_clean_str(raw.get('exit'))}" if _clean_str(raw.get("exit")) else "",
        ]
        return " · ".join(p for p in parts if p)
    return ""


def _parse_place_dict(
    raw: dict[str, Any],
    *,
    default_city: str,
    default_city_zh: str,
    default_city_en: str,
    source_file: str,
    today: date,
    is_community: bool,
    i18n_by_place: dict[str, dict[str, PlaceI18nPreview]],
    editorial_picks: dict[str, str],
    official_booking_lookup: dict[tuple[str, str], str],
) -> PlaceRecord | None:
    place_id = _clean_str(raw.get("id"))
    if not place_id:
        return None
    city = _normalize_city_slug(raw.get("city") or default_city) or "unknown"
    city_zh, city_en = _city_names(city, default_city_zh if city == default_city else "", default_city_en if city == default_city else "")
    name_zh = _clean_str(raw.get("name_zh") or raw.get("title_zh"))
    name_en = _clean_str(raw.get("name_en") or raw.get("title_en"))
    if not name_zh and not name_en:
        name_zh = place_id
    aliases_zh = _str_tuple(raw.get("aliases_zh"))
    aliases_en = _str_tuple(raw.get("aliases_en"))

    # Coordinates (strictly distinguish GCJ-02 from WGS-84 CC0 reference points; flag non-CC0 / ODbL)
    lat: float | None = None
    lng: float | None = None
    coord_source = ""
    coord_system = ""
    coord_license = ""
    is_wgs84_cc0 = False
    loc = raw.get("location")
    if isinstance(loc, dict):
        coord_source = _clean_str(loc.get("coord_source") or loc.get("method"))
        coord_license = _clean_str(loc.get("license"))
        if isinstance(loc.get("gcj02"), dict):
            pt = loc["gcj02"]
            inferred_system = "GCJ-02"
        elif isinstance(loc.get("wgs84"), dict):
            pt = loc["wgs84"]
            inferred_system = "WGS-84"
        else:
            pt = loc
            raw_sys = _clean_str(loc.get("coord_system")).upper()
            inferred_system = "WGS-84" if raw_sys in ("WGS84", "WGS-84") else "GCJ-02"
        if isinstance(pt, dict):
            raw_lat, raw_lng = pt.get("lat"), pt.get("lng")
            if _is_real_number(raw_lat) and _is_real_number(raw_lng):
                lat, lng = float(raw_lat), float(raw_lng)
                coord_system = inferred_system
                if coord_system == "WGS-84":
                    src_l = coord_source.casefold()
                    lic_l = coord_license.casefold()
                    is_wgs84_cc0 = (
                        ("cc0" in lic_l or src_l.startswith("wikidata"))
                        and "osm" not in src_l
                        and "openstreetmap" not in src_l
                        and "odbl" not in lic_l
                    )

    # Ticket info
    ticket = raw.get("ticket") if isinstance(raw.get("ticket"), dict) else {}
    ticket_booking = _clean_str(ticket.get("booking") or raw.get("booking"))
    raw_price = ticket.get("price_cny") if "price_cny" in ticket else raw.get("price_cny")
    ticket_price = f"¥{raw_price}" if _is_real_number(raw_price) else ("" if isinstance(raw_price, bool) else _clean_str(raw_price))
    ticket_closed = _str_tuple(ticket.get("closed_weekdays"))
    ticket_channel = _clean_str(ticket.get("booking_channel_zh") or raw.get("booking_channel_zh"))
    passport_req = ticket.get("passport_required") if isinstance(ticket.get("passport_required"), bool) else (
        raw.get("needs_passport") if isinstance(raw.get("needs_passport"), bool) else None
    )
    ticket_parts = []
    if ticket_booking:
        ticket_parts.append(REQUIREMENT_LABELS.get(ticket_booking, ticket_booking))
    if ticket_price:
        ticket_parts.append(ticket_price)
    if passport_req is True:
        ticket_parts.append("须持护照")
    if ticket_closed:
        closed_cn = "/".join(WEEKDAY_LABELS.get(d.lower(), d) for d in ticket_closed)
        ticket_parts.append(f"{closed_cn}闭馆")
    ticket_summary = " · ".join(ticket_parts)

    # Cross-link official-only booking rules
    linked_rule_id: str | None = None
    candidate_names = {name_zh, name_en, *aliases_zh, *aliases_en} - {""}
    for nm in candidate_names:
        hit = official_booking_lookup.get((city, nm.casefold()))
        if hit:
            linked_rule_id = hit
            break

    official_only = bool(
        raw.get("official_only") is True
        or raw.get("partner_links") is False
        or ticket.get("official_only") is True
        or ticket.get("partner_links") is False
        or (not is_community and linked_rule_id is not None)
    )
    is_lio_pick = (not is_community) and bool(raw.get("lio_pick") is True or place_id in editorial_picks)
    editorial_reason = "" if is_community else editorial_picks.get(place_id, "")

    # Evidence & freshness
    evidence_type = _clean_str(raw.get("evidence_type"))
    if is_community:
        evidence_type = "community_experience"
    elif evidence_type not in EVIDENCE_LABELS:
        evidence_type = "official_fact"
    source_tier = _clean_str(raw.get("source_tier")) or ("S3" if is_community else "S1")
    confidence = _clean_str(raw.get("confidence")) or "medium"
    checked_on = _parse_iso_date(raw.get("checked_on"))
    expires_on = _parse_iso_date(raw.get("expires_on") or raw.get("review_by"))
    freshness_state, days_remaining = _freshness(today, expires_on)

    # Review metadata
    review = raw.get("review") if isinstance(raw.get("review"), dict) else {}
    review_status = _clean_str(review.get("status"))
    review_note = _clean_str(review.get("note"))

    # Foreigner signals & sources
    fs = raw.get("foreigner_signals") if isinstance(raw.get("foreigner_signals"), dict) else {}
    extra_urls: list[tuple[str, Any]] = []
    if raw.get("official_url"):
        extra_urls.append(("官网链接", raw.get("official_url")))
    if ticket.get("booking_url"):
        extra_urls.append(("官方预约链接", ticket.get("booking_url")))
    if isinstance(fs.get("evidence"), list):
        for ev_url in fs["evidence"]:
            extra_urls.append(("外宾服务佐证", ev_url))
    sources = _extract_sources(raw.get("sources"), extra_urls=tuple(extra_urls))

    # 8-lang coverage
    covered_langs: list[str] = []
    previews: list[PlaceI18nPreview] = []
    if name_zh:
        covered_langs.append("zh")
        previews.append(PlaceI18nPreview("zh", name_zh, _clean_str(raw.get("intro_short_zh")), aliases_zh, review_status or "source"))
    if name_en:
        covered_langs.append("en")
        previews.append(PlaceI18nPreview("en", name_en, _clean_str(raw.get("intro_short_en")), aliases_en, review_status or "source"))
    sidecar_map = i18n_by_place.get(place_id, {})
    for lang in SIDECAR_LANGS:
        if lang in sidecar_map:
            covered_langs.append(lang)
            previews.append(sidecar_map[lang])

    visit_min = raw.get("visit_minutes") if _is_real_int(raw.get("visit_minutes")) else (
        raw.get("duration_minutes") if _is_real_int(raw.get("duration_minutes")) else None
    )

    return PlaceRecord(
        place_id=place_id,
        city=city,
        city_zh=city_zh,
        city_en=city_en,
        category=_clean_str(raw.get("category")) or "attraction",
        subcategory=_clean_str(raw.get("subcategory")),
        name_zh=name_zh,
        name_en=name_en,
        aliases_zh=aliases_zh,
        aliases_en=aliases_en,
        district_zh=_clean_str(raw.get("district_zh")),
        address_zh=_clean_str(raw.get("address_zh")),
        address_en=_clean_str(raw.get("address_en")),
        nearest_metro=_format_metro(raw.get("nearest_metro")),
        lat=lat,
        lng=lng,
        coord_source=coord_source,
        coord_system=coord_system,
        hours_zh=_clean_str(raw.get("hours_zh")),
        ticket_summary=ticket_summary,
        ticket_booking=ticket_booking,
        ticket_price=ticket_price,
        ticket_closed_weekdays=ticket_closed,
        ticket_booking_channel=ticket_channel,
        passport_required=passport_req,
        visit_minutes=visit_min,
        best_time_zh=_clean_str(raw.get("best_time_zh")),
        intro_short_zh=_clean_str(raw.get("intro_short_zh") or raw.get("summary_zh")),
        intro_short_en=_clean_str(raw.get("intro_short_en") or raw.get("summary_en")),
        intro_long_zh=_clean_str(raw.get("intro_long_zh")),
        intro_long_en=_clean_str(raw.get("intro_long_en")),
        applicability=_clean_str(raw.get("applicability")) if isinstance(raw.get("applicability"), str) else "",
        notes=_clean_str(raw.get("notes")),
        foreigner_signals={
            k: fs.get(k) for k in ("english_signage", "foreign_cards", "english_service") if k in fs
        },
        is_lio_pick=is_lio_pick,
        editorial_reason=editorial_reason,
        official_only=official_only,
        linked_booking_rule_id=linked_rule_id,
        is_community=is_community,
        evidence_type=evidence_type,
        source_tier=source_tier,
        confidence=confidence,
        checked_on=checked_on,
        expires_on=expires_on,
        freshness_state=freshness_state,
        days_remaining=days_remaining,
        review_note=review_note,
        review_status=review_status,
        sources=sources,
        i18n_langs=tuple(covered_langs),
        i18n_previews=tuple(previews),
        source_file=source_file,
        coord_license=coord_license,
        is_wgs84_cc0=is_wgs84_cc0,
        dual_verified=_extract_dual_verified(raw),
        conflicts=_str_tuple(raw.get("conflicts")),
    )


def _load_booking_rules(
    knowledge_root: Path,
    fact_dir: Path | None,
    today: date,
    warnings: list[str],
) -> tuple[list[BookingRuleRecord], bool]:
    primary = knowledge_root / "attractions" / "booking-rules.v1.json"
    fallback = (fact_dir / "attraction_booking_rules.v1.json") if fact_dir is not None else None
    target: Path | None = None
    allowed_root: Path = knowledge_root
    rel_label = "attractions/booking-rules.v1.json"
    if primary.exists() or primary.is_symlink():
        target = primary
        allowed_root = knowledge_root
    elif fallback is not None and (fallback.exists() or fallback.is_symlink()):
        target = fallback
        allowed_root = fact_dir
        rel_label = "cj_fact/attraction_booking_rules.v1.json"

    if target is None:
        return [], False

    doc, _ = _read_json_safe(target, allowed_root, rel_label, warnings)
    if not isinstance(doc, dict) or not isinstance(doc.get("rules"), list):
        if doc is not None:
            warnings.append(f"预约规则文件结构无效，已跳过：{rel_label}")
        return [], True

    review_days = doc.get("review_days")
    default_review_days = int(review_days) if _is_real_int(review_days) and review_days > 0 else 30

    rows: list[BookingRuleRecord] = []
    seen_ids: set[str] = set()
    for raw in doc["rules"]:
        if not isinstance(raw, dict):
            continue
        rule_id = _clean_str(raw.get("id"))
        if not rule_id or rule_id in seen_ids:
            continue
        seen_ids.add(rule_id)
        name_obj = raw.get("name") if isinstance(raw.get("name"), dict) else {}
        city_obj = raw.get("city") if isinstance(raw.get("city"), dict) else {}
        city_slug = _normalize_city_slug(
            rule_id.split(".", 1)[0] if "." in rule_id else city_obj.get("en")
        ) or "unknown"
        city_zh, city_en = _city_names(
            city_slug,
            _clean_str(city_obj.get("zh")),
            _clean_str(city_obj.get("en")),
        )
        limits = raw.get("limits") if isinstance(raw.get("limits"), dict) else {}
        notes = raw.get("notes") if isinstance(raw.get("notes"), dict) else {}
        channel = raw.get("official_channel") if isinstance(raw.get("official_channel"), dict) else {}
        channel_name = channel.get("name") if isinstance(channel.get("name"), dict) else {}
        channel_url = _safe_https_url(channel.get("url"))

        checked_on = _parse_iso_date(raw.get("checked_on"))
        expires_on = _parse_iso_date(raw.get("expires_on"))
        if expires_on is None and checked_on is not None:
            expires_on = checked_on + timedelta(days=default_review_days)
        freshness_state, days_remaining = _freshness(today, expires_on)

        partner_links = raw.get("partner_links") if isinstance(raw.get("partner_links"), bool) else None
        official_only = bool(partner_links is False or raw.get("official_only") is True)
        extra_urls = (("官方预约通道", channel.get("url")),) if channel.get("url") else ()
        sources = _extract_sources(raw.get("sources"), extra_urls=extra_urls)

        rows.append(
            BookingRuleRecord(
                rule_id=rule_id,
                city_slug=city_slug,
                city_zh=city_zh,
                city_en=city_en,
                name_zh=_clean_str(name_obj.get("zh")) or rule_id,
                name_en=_clean_str(name_obj.get("en")),
                aliases=_str_tuple(raw.get("aliases")),
                requirement=_clean_str(raw.get("requirement")),
                window_days=raw.get("window_days") if _is_real_int(raw.get("window_days")) else None,
                release_time=_clean_str(raw.get("release_time")),
                passport=_clean_str(raw.get("passport")),
                closed_weekdays=_str_tuple(raw.get("closed_weekdays")),
                open_on_public_holidays=raw.get("open_on_public_holidays")
                if isinstance(raw.get("open_on_public_holidays"), bool)
                else None,
                limits_zh=_str_tuple(limits.get("zh")),
                limits_en=_str_tuple(limits.get("en")),
                notes_zh=_str_tuple(notes.get("zh")),
                notes_en=_str_tuple(notes.get("en")),
                official_channel_zh=_clean_str(channel_name.get("zh")),
                official_channel_en=_clean_str(channel_name.get("en")),
                official_channel_url=channel_url,
                partner_links=partner_links,
                official_only=official_only,
                sources=sources,
                checked_on=checked_on,
                expires_on=expires_on,
                freshness_state=freshness_state,
                days_remaining=days_remaining,
                source_file=rel_label,
                dual_verified=_extract_dual_verified(raw),
                conflicts=_str_tuple(raw.get("conflicts")),
            )
        )

    state_rank = {"expired": 0, "expiring": 1, "fresh": 2, "unknown": 3}
    rows.sort(
        key=lambda r: (
            state_rank[r.freshness_state],
            r.expires_on or date.max,
            r.city_slug,
            r.rule_id,
        )
    )
    return rows, True


def _load_domains_packs(
    knowledge_root: Path,
    today: date,
    warnings: list[str],
) -> tuple[list[DomainEntryRecord], DomainsIndexStatus, dict[str, int], bool]:
    domains_dir = knowledge_root / "domains"
    if not domains_dir.is_dir():
        return (
            [],
            DomainsIndexStatus(
                present=False,
                status="missing",
                corpus_sha256=None,
                expected_sha256=None,
                total_files=0,
                total_entries=0,
            ),
            {},
            False,
        )

    entries: list[DomainEntryRecord] = []
    seen_ids: set[str] = set()
    file_counts_by_domain: dict[str, int] = {}
    file_hashes: dict[str, str] = {}
    corpus_hasher = hashlib.sha256()
    has_pack_error = False

    for sub in sorted(domains_dir.iterdir(), key=lambda p: p.name):
        if sub.name.startswith(".") or sub.name == "__pycache__" or not sub.is_dir() or sub.is_symlink():
            if sub.is_symlink():
                has_pack_error = True
                warnings.append(f"已跳过垂直域符号链接目录：domains/{sub.name}")
            continue
        domain_slug = sub.name
        for path in sorted(sub.glob("*.v1.json"), key=lambda p: p.name):
            rel_in_domains = f"{domain_slug}/{path.name}"
            rel_label = f"domains/{rel_in_domains}"
            doc, raw_bytes = _read_json_safe(path, domains_dir, rel_label, warnings)
            if doc is None or raw_bytes is None:
                has_pack_error = True
                continue
            digest = hashlib.sha256(raw_bytes).hexdigest()
            file_hashes[rel_in_domains] = digest
            corpus_hasher.update(f"{rel_in_domains}:{digest}\n".encode("utf-8"))
            if not isinstance(doc, dict) or not isinstance(doc.get("entries"), list):
                has_pack_error = True
                warnings.append(f"垂直域数据包缺少 entries 列表，已跳过：{rel_label}")
                continue
            file_counts_by_domain[domain_slug] = file_counts_by_domain.get(domain_slug, 0) + 1
            pack_id = _clean_str(doc.get("pack_id")) or path.stem
            for item in doc["entries"]:
                if not isinstance(item, dict):
                    continue
                entry_id = _clean_str(item.get("id"))
                if not entry_id or entry_id in seen_ids:
                    continue
                seen_ids.add(entry_id)
                app = item.get("applicability")
                if isinstance(app, dict):
                    app_who = _clean_str(app.get("who"))
                    app_when = _clean_str(app.get("when"))
                    app_conds = _str_tuple(app.get("conditions"))
                    app_lims = _str_tuple(app.get("limitations"))
                    app_text = ""
                else:
                    app_who = app_when = ""
                    app_conds = app_lims = ()
                    app_text = _clean_str(app)

                sf = item.get("structured_facts") if isinstance(item.get("structured_facts"), dict) else {}
                official_only = bool(
                    item.get("official_only") is True
                    or item.get("partner_links") is False
                    or sf.get("official_only") is True
                    or sf.get("partner_links") is False
                )
                compliance_boundary = _clean_str(sf.get("compliance_boundary"))

                ev_type = _clean_str(item.get("evidence_type"))
                if ev_type not in EVIDENCE_LABELS:
                    ev_type = "unverified_lead"
                checked_on = _parse_iso_date(item.get("checked_on"))
                expires_on = _parse_iso_date(item.get("expires_on") or item.get("review_by"))
                freshness_state, days_remaining = _freshness(today, expires_on)

                cities = tuple(_normalize_city_slug(c) for c in _str_tuple(item.get("cities")) if _normalize_city_slug(c))
                if not cities:
                    cities = ("national",)

                entries.append(
                    DomainEntryRecord(
                        entry_id=entry_id,
                        domain_slug=domain_slug,
                        domain_label=_domain_label(domain_slug),
                        source_kind="domain_pack",
                        pack_id=pack_id,
                        subtopic=_clean_str(item.get("subtopic")),
                        cities=cities,
                        tags=_str_tuple(item.get("tags")),
                        evidence_type=ev_type,
                        source_tier=_clean_str(item.get("source_tier")) or "S1",
                        confidence=_clean_str(item.get("confidence")) or "medium",
                        update_cadence=_clean_str(item.get("update_cadence")),
                        title_zh=_clean_str(item.get("title_zh")) or entry_id,
                        title_en=_clean_str(item.get("title_en")),
                        summary_zh=_clean_str(item.get("summary_zh")),
                        summary_en=_clean_str(item.get("summary_en")),
                        applicability_who=app_who,
                        applicability_when=app_when,
                        applicability_conditions=app_conds,
                        applicability_limitations=app_lims,
                        applicability_text=app_text,
                        steps_zh=_str_tuple(item.get("actionable_steps_zh") or item.get("steps_zh") or item.get("steps")),
                        steps_en=_str_tuple(item.get("actionable_steps_en") or item.get("steps_en")),
                        pitfalls=_str_tuple(item.get("pitfalls_or_warnings") or item.get("pitfalls") or item.get("tips")),
                        official_only=official_only,
                        compliance_boundary=compliance_boundary,
                        structured_facts=sf,
                        sources=_extract_sources(item.get("sources") or item.get("source_urls")),
                        conflicts=_str_tuple(item.get("conflicts")),
                        needs_recheck_fields=_str_tuple(item.get("needs_recheck_fields")),
                        checked_on=checked_on,
                        expires_on=expires_on,
                        freshness_state=freshness_state,
                        days_remaining=days_remaining,
                        source_file=rel_label,
                        dual_verified=_extract_dual_verified(item, sf),
                    )
                )

    computed_sha = corpus_hasher.hexdigest() if file_hashes else None
    index_path = domains_dir / "index.v1.json"
    if not (index_path.exists() or index_path.is_symlink()):
        index_status = DomainsIndexStatus(
            present=False,
            status="missing",
            corpus_sha256=computed_sha,
            expected_sha256=None,
            total_files=len(file_hashes),
            total_entries=len(entries),
        )
    else:
        idx_doc, _ = _read_json_safe(index_path, domains_dir, "domains/index.v1.json", warnings)
        if not isinstance(idx_doc, dict) or not isinstance(idx_doc.get("corpus_sha256"), str):
            index_status = DomainsIndexStatus(
                present=True,
                status="corrupt",
                corpus_sha256=computed_sha,
                expected_sha256=None,
                total_files=len(file_hashes),
                total_entries=len(entries),
            )
            if idx_doc is not None:
                warnings.append("domains/index.v1.json 缺少 corpus_sha256 校验字段")
        else:
            expected_sha = _clean_str(idx_doc.get("corpus_sha256"))
            indexed_files: dict[str, str] = {}
            for dom in idx_doc.get("domains") or []:
                if isinstance(dom, dict):
                    for f in dom.get("files") or []:
                        if isinstance(f, dict) and isinstance(f.get("path"), str) and isinstance(f.get("sha256"), str):
                            indexed_files[f["path"]] = f["sha256"]
            hashes_match = (
                not has_pack_error
                and bool(computed_sha)
                and computed_sha == expected_sha
                and (not indexed_files or indexed_files == file_hashes)
                and idx_doc.get("total_entries") == len(entries)
            )
            if not hashes_match:
                warnings.append("domains/index.v1.json SHA-256 与当前目录文件不一致，请复核索引同步。")
            index_status = DomainsIndexStatus(
                present=True,
                status="verified" if hashes_match else "mismatch",
                corpus_sha256=computed_sha,
                expected_sha256=expected_sha,
                total_files=len(file_hashes),
                total_entries=len(entries),
            )
    return entries, index_status, file_counts_by_domain, True


def _load_sourcing_entries(
    knowledge_root: Path,
    today: date,
    warnings: list[str],
) -> tuple[list[DomainEntryRecord], int, bool]:
    sourcing_dir = knowledge_root / "sourcing"
    if not sourcing_dir.is_dir():
        return [], 0, False
    entries: list[DomainEntryRecord] = []
    file_count = 0
    seen_ids: set[str] = set()
    for path in sorted(sourcing_dir.glob("*.v1.json"), key=lambda p: p.name):
        rel_label = f"sourcing/{path.name}"
        doc, _ = _read_json_safe(path, sourcing_dir, rel_label, warnings)
        if not isinstance(doc, dict) or not isinstance(doc.get("markets"), list):
            if doc is not None:
                warnings.append(f"商贸采购文件结构无效，已跳过：{rel_label}")
            continue
        file_count += 1
        city_slug = _normalize_city_slug(doc.get("city_slug") or doc.get("hub_id") or path.stem) or "national"
        checked_on = _parse_iso_date(doc.get("reviewed_on"))
        expires_on = _parse_iso_date(doc.get("review_by"))
        freshness_state, days_remaining = _freshness(today, expires_on)
        ver_note = _clean_str(doc.get("verification_note"))
        ver_status = _clean_str(doc.get("verification_status"))
        compliance = doc.get("compliance") if isinstance(doc.get("compliance"), dict) else {}
        comp_parts = []
        if ver_status:
            comp_parts.append(ver_status)
        if compliance.get("counterfeit_excluded"):
            comp_parts.append("严禁仿品/假货")
        if compliance.get("adr_0010_advisory_only"):
            comp_parts.append("ADR-0010 仅供参考")
        compliance_boundary = " · ".join(comp_parts)

        for m in doc["markets"]:
            if not isinstance(m, dict):
                continue
            mid = _clean_str(m.get("id"))
            if not mid:
                continue
            entry_id = f"sourcing.{mid}"
            if entry_id in seen_ids:
                continue
            seen_ids.add(entry_id)
            floors_zh = []
            floors_en = []
            for fl in m.get("floors") or []:
                if isinstance(fl, dict):
                    f_code = _clean_str(fl.get("floor"))
                    if _clean_str(fl.get("focus_zh")):
                        floors_zh.append(f"{f_code}: {_clean_str(fl.get('focus_zh'))}")
                    if _clean_str(fl.get("focus_en")):
                        floors_en.append(f"{f_code}: {_clean_str(fl.get('focus_en'))}")
            summary_zh_parts = [
                f"地址：{_clean_str(m.get('address_zh'))}" if _clean_str(m.get("address_zh")) else "",
                f"地铁：{_clean_str(m.get('metro_zh'))}" if _clean_str(m.get("metro_zh")) else "",
                f"营业：{_clean_str(m.get('hours_zh'))}" if _clean_str(m.get("hours_zh")) else "",
                "楼层：" + "；".join(floors_zh) if floors_zh else "",
            ]
            summary_en_parts = [
                f"Metro: {_clean_str(m.get('metro_en'))}" if _clean_str(m.get("metro_en")) else "",
                f"Hours: {_clean_str(m.get('hours_en'))}" if _clean_str(m.get("hours_en")) else "",
                "Floors: " + "; ".join(floors_en) if floors_en else "",
            ]
            entries.append(
                DomainEntryRecord(
                    entry_id=entry_id,
                    domain_slug="sourcing",
                    domain_label=_domain_label("sourcing"),
                    source_kind="sourcing",
                    pack_id=path.stem,
                    subtopic=_clean_str(m.get("category")) or "wholesale_market",
                    cities=(city_slug,),
                    tags=("sourcing", city_slug),
                    evidence_type="community_experience",
                    source_tier="S2",
                    confidence="medium",
                    update_cadence="quarterly",
                    title_zh=_clean_str(m.get("name_zh")) or entry_id,
                    title_en=_clean_str(m.get("name_en")),
                    summary_zh=" | ".join(p for p in summary_zh_parts if p),
                    summary_en=" | ".join(p for p in summary_en_parts if p),
                    applicability_who="跨境采购买手、外贸访客",
                    applicability_when=_clean_str(m.get("hours_zh")),
                    applicability_conditions=(ver_note,) if ver_note else (),
                    applicability_limitations=("档口营业与起订量以现场沟通为准",),
                    applicability_text="",
                    steps_zh=_str_tuple(m.get("buyer_tips_zh")),
                    steps_en=_str_tuple(m.get("buyer_tips_en")),
                    pitfalls=(),
                    official_only=False,
                    compliance_boundary=compliance_boundary,
                    structured_facts={
                        "hub_id": _clean_str(doc.get("hub_id")),
                        "adcode": _clean_str(doc.get("adcode")),
                        "address_zh": _clean_str(m.get("address_zh")),
                        "hours_zh": _clean_str(m.get("hours_zh")),
                        "floors": m.get("floors") or [],
                    },
                    sources=_extract_sources(m.get("sources") or doc.get("sources")),
                    conflicts=(),
                    needs_recheck_fields=(),
                    checked_on=checked_on,
                    expires_on=expires_on,
                    freshness_state=freshness_state,
                    days_remaining=days_remaining,
                    source_file=rel_label,
                )
            )
    return entries, file_count, True


def _short_title(text: str, fallback: str) -> str:
    if not text:
        return fallback
    first = re.split(r"[。；\n.!?]", text, maxsplit=1)[0].strip()
    if len(first) > 48:
        return first[:48] + "…"
    return first or fallback


def _load_visitor_entries(
    knowledge_root: Path,
    today: date,
    warnings: list[str],
) -> tuple[list[DomainEntryRecord], int, bool]:
    visitor_dir = knowledge_root / "visitor" / "entries"
    if not visitor_dir.is_dir():
        return [], 0, False
    entries: list[DomainEntryRecord] = []
    file_count = 0
    seen_ids: set[str] = set()
    for path in sorted(visitor_dir.glob("*.json"), key=lambda p: p.name):
        rel_label = f"visitor/entries/{path.name}"
        doc, _ = _read_json_safe(path, visitor_dir, rel_label, warnings)
        if not isinstance(doc, list):
            if doc is not None:
                warnings.append(f"访客事实文件结构无效，已跳过：{rel_label}")
            continue
        file_count += 1
        for item in doc:
            if not isinstance(item, dict):
                continue
            entry_id = _clean_str(item.get("id"))
            if not entry_id or entry_id in seen_ids:
                continue
            seen_ids.add(entry_id)
            text_zh = _clean_str(item.get("text_zh"))
            text_en = _clean_str(item.get("text_en"))
            checked_on = _parse_iso_date(item.get("checked_on"))
            expires_on = _parse_iso_date(item.get("expires_on"))
            freshness_state, days_remaining = _freshness(today, expires_on)
            cities = tuple(_normalize_city_slug(c) for c in _str_tuple(item.get("cities")) if _normalize_city_slug(c))
            if not cities:
                cities = ("national",)
            topic = _clean_str(item.get("topic")) or "visitor"
            entries.append(
                DomainEntryRecord(
                    entry_id=entry_id,
                    domain_slug="visitor-basics",
                    domain_label=_domain_label("visitor-basics"),
                    source_kind="visitor",
                    pack_id=path.stem,
                    subtopic=topic,
                    cities=cities,
                    tags=("visitor", topic),
                    evidence_type="official_fact",
                    source_tier="S1",
                    confidence="high",
                    update_cadence="monthly",
                    title_zh=_short_title(text_zh, entry_id),
                    title_en=_short_title(text_en, ""),
                    summary_zh=text_zh,
                    summary_en=text_en,
                    applicability_who="入境中国境外旅客",
                    applicability_when="",
                    applicability_conditions=(),
                    applicability_limitations=(),
                    applicability_text="",
                    steps_zh=(),
                    steps_en=(),
                    pitfalls=(),
                    official_only=False,
                    compliance_boundary="同步纳入 cj_fact 官方事实保鲜看板",
                    structured_facts={},
                    sources=_extract_sources(item.get("source_urls")),
                    conflicts=(),
                    needs_recheck_fields=(),
                    checked_on=checked_on,
                    expires_on=expires_on,
                    freshness_state=freshness_state,
                    days_remaining=days_remaining,
                    source_file=rel_label,
                )
            )
    return entries, file_count, True


def _get_cached_snapshot(
    cache_key: tuple[str, str],
    today_iso: str,
    fp: str,
) -> KnowledgeSnapshot | None:
    """Fast-path cache lookup; drops any stale tuple ref immediately upon returning None."""
    with _CACHE_LOCK:
        cached = _SNAPSHOT_CACHE.get(cache_key)
        if cached is not None and cached[0] == today_iso and cached[1] == fp:
            return cached[2]
    return None


def _evict_stale_or_get_cached(
    cache_key: tuple[str, str],
    today_iso: str,
    fp: str,
    *,
    force_refresh: bool = False,
) -> tuple[KnowledgeSnapshot | None, bool]:
    """Double-check cache under _BUILD_LOCK; evict stale snapshot before rebuilding to avoid 2x RSS peak."""
    with _CACHE_LOCK:
        if not force_refresh:
            cached = _SNAPSHOT_CACHE.get(cache_key)
            if cached is not None and cached[0] == today_iso and cached[1] == fp:
                return cached[2], False
        evicted = False
        if cache_key in _SNAPSHOT_CACHE:
            _SNAPSHOT_CACHE.pop(cache_key, None)
            evicted = True
        elif len(_SNAPSHOT_CACHE) >= _CACHE_MAX:
            _SNAPSHOT_CACHE.clear()
            evicted = True
        return None, evicted


def clear_snapshot_cache() -> int:
    """Explicitly evict all cached snapshots and trigger GC to reclaim memory immediately."""
    with _BUILD_LOCK:
        with _CACHE_LOCK:
            removed = len(_SNAPSHOT_CACHE)
            _SNAPSHOT_CACHE.clear()
        if removed:
            gc.collect()
        return removed


def load_knowledge_snapshot(
    today: date,
    *,
    knowledge_root: Path | None = None,
    fact_dir: Path | None = None,
    force_refresh: bool = False,
) -> KnowledgeSnapshot:
    """Read-only, fail-safe dynamic loader for all Go2China knowledge base corpora."""
    root = resolve_knowledge_root(knowledge_root)
    resolved_fact = _resolve_fact_dir(knowledge_root, fact_dir)
    today_iso = today.isoformat()
    fp = _dir_fingerprint(root, resolved_fact)
    cache_key = (str(root), str(resolved_fact or ""))

    if not force_refresh:
        hit = _get_cached_snapshot(cache_key, today_iso, fp)
        if hit is not None:
            return hit

    with _BUILD_LOCK:
        hit, evicted = _evict_stale_or_get_cached(
            cache_key,
            today_iso,
            fp,
            force_refresh=force_refresh,
        )
        if hit is not None:
            return hit
        if evicted:
            gc.collect()

        snapshot = _build_knowledge_snapshot(
            today,
            root=root,
            resolved_fact=resolved_fact,
        )
        with _CACHE_LOCK:
            if cache_key not in _SNAPSHOT_CACHE and len(_SNAPSHOT_CACHE) >= _CACHE_MAX:
                _SNAPSHOT_CACHE.clear()
            _SNAPSHOT_CACHE[cache_key] = (today_iso, fp, snapshot)
        return snapshot


def _build_knowledge_snapshot(
    today: date,
    *,
    root: Path,
    resolved_fact: Path | None,
) -> KnowledgeSnapshot:
    """Construct a fresh read-only KnowledgeSnapshot from disk."""
    warnings: list[str] = []

    # 1. Booking rules (loaded first so ADR-0018 official-only venues cross-link to places)
    bookings, bookings_present = _load_booking_rules(root, resolved_fact, today, warnings)
    official_booking_lookup: dict[tuple[str, str], str] = {}
    for br in bookings:
        if br.official_only:
            for nm in (br.name_zh, br.name_en, *br.aliases):
                if nm:
                    official_booking_lookup[(br.city_slug, nm.casefold())] = br.rule_id

    # 2. 8-lang i18n sidecars (`knowledge/places/i18n/*.json`)
    i18n_by_place: dict[str, dict[str, PlaceI18nPreview]] = {}
    loaded_sidecar_langs: set[str] = set()
    i18n_dir = root / "places" / "i18n"
    if i18n_dir.is_dir():
        for path in sorted(i18n_dir.glob("*.json"), key=lambda p: p.name):
            rel_label = f"places/i18n/{path.name}"
            doc, _ = _read_json_safe(path, i18n_dir, rel_label, warnings)
            if not isinstance(doc, dict) or not isinstance(doc.get("entries"), dict):
                if doc is not None:
                    warnings.append(f"多语种 sidecar 结构无效，已跳过：{rel_label}")
                continue
            lang = _clean_str(doc.get("lang")).lower()
            if lang not in SIDECAR_LANGS:
                continue
            loaded_sidecar_langs.add(lang)
            for pid, rec in doc["entries"].items():
                if not isinstance(pid, str) or not isinstance(rec, dict):
                    continue
                name = _clean_str(rec.get("name"))
                if not name:
                    continue
                i18n_by_place.setdefault(pid, {})[lang] = PlaceI18nPreview(
                    lang=lang,
                    name=name,
                    intro_short=_clean_str(rec.get("intro_short")),
                    aliases=_str_tuple(rec.get("aliases")),
                    review_status=_clean_str(rec.get("review_status")),
                )

    # 3. Picks editorial overlays (`knowledge/places/picks/*.overlay.v1.json`)
    editorial_picks: dict[str, str] = {}
    picks_dir = root / "places" / "picks"
    if picks_dir.is_dir():
        for path in sorted(picks_dir.glob("*.overlay.v1.json"), key=lambda p: p.name):
            rel_label = f"places/picks/{path.name}"
            doc, _ = _read_json_safe(path, picks_dir, rel_label, warnings)
            if not isinstance(doc, dict) or not isinstance(doc.get("entries"), dict):
                continue
            for pid, rec in doc["entries"].items():
                if isinstance(rec, dict) and rec.get("editorial_recommended") is True:
                    editorial_picks[pid] = _clean_str(rec.get("editorial_reason"))

    # 4. Official places (`knowledge/places/*.v1.json`, excluding `LioPlaces.v1.json`)
    places_dir = root / "places"
    places_dir_present = places_dir.is_dir()
    places: list[PlaceRecord] = []
    seen_place_keys: set[tuple[str, str]] = set()
    city_names_from_docs: dict[str, tuple[str, str]] = {}
    if places_dir_present:
        for path in sorted(places_dir.glob("*.v1.json"), key=lambda p: p.name):
            if path.name == "LioPlaces.v1.json":
                continue
            rel_label = f"places/{path.name}"
            doc, _ = _read_json_safe(path, places_dir, rel_label, warnings)
            if not isinstance(doc, dict):
                continue
            raw_city = _normalize_city_slug(doc.get("city"))
            raw_places = doc.get("places")
            if not raw_city or not isinstance(raw_places, list):
                # Skip non single-city manifests cleanly without noisy errors
                continue
            doc_zh = _clean_str(doc.get("city_zh"))
            doc_en = _clean_str(doc.get("city_en"))
            city_names_from_docs[raw_city] = _city_names(raw_city, doc_zh, doc_en)
            for item in raw_places:
                if not isinstance(item, dict):
                    continue
                rec = _parse_place_dict(
                    item,
                    default_city=raw_city,
                    default_city_zh=doc_zh,
                    default_city_en=doc_en,
                    source_file=rel_label,
                    today=today,
                    is_community=False,
                    i18n_by_place=i18n_by_place,
                    editorial_picks=editorial_picks,
                    official_booking_lookup=official_booking_lookup,
                )
                if rec is None or (rec.city, rec.place_id) in seen_place_keys:
                    continue
                seen_place_keys.add((rec.city, rec.place_id))
                places.append(rec)

    places.sort(key=lambda p: (p.city, p.category, p.name_zh, p.place_id))

    # 5. S3 community isolation (`knowledge/places/community/*.json`)
    community_dir = places_dir / "community"
    community_dir_present = community_dir.is_dir()
    community_places: list[PlaceRecord] = []
    community_entries_count = 0
    seen_comm_keys: set[tuple[str, str]] = set()
    if community_dir_present:
        for path in sorted(community_dir.glob("*.json"), key=lambda p: p.name):
            rel_label = f"places/community/{path.name}"
            doc, _ = _read_json_safe(path, community_dir, rel_label, warnings)
            if not isinstance(doc, dict):
                continue
            if isinstance(doc.get("places"), list):
                for item in doc["places"]:
                    if not isinstance(item, dict):
                        continue
                    rec = _parse_place_dict(
                        item,
                        default_city=_normalize_city_slug(item.get("city") or doc.get("city")) or "unknown",
                        default_city_zh="",
                        default_city_en="",
                        source_file=rel_label,
                        today=today,
                        is_community=True,
                        i18n_by_place=i18n_by_place,
                        editorial_picks={},
                        official_booking_lookup={},
                    )
                    if rec is None or (rec.city, rec.place_id) in seen_comm_keys:
                        continue
                    seen_comm_keys.add((rec.city, rec.place_id))
                    community_places.append(rec)
            elif isinstance(doc.get("entries"), list):
                for item in doc["entries"]:
                    if not isinstance(item, dict):
                        continue
                    eid = _clean_str(item.get("id"))
                    if not eid:
                        continue
                    sf = item.get("structured_facts") if isinstance(item.get("structured_facts"), dict) else {}
                    cities_list = _str_tuple(item.get("cities"))
                    city_slug = _normalize_city_slug(cities_list[0] if cities_list else "") or "unknown"
                    synth = {
                        "id": eid,
                        "city": city_slug,
                        "category": "booking_lead",
                        "subcategory": _clean_str(item.get("subtopic")),
                        "name_zh": _clean_str(item.get("title_zh")),
                        "name_en": _clean_str(item.get("title_en")),
                        "intro_short_zh": _clean_str(item.get("summary_zh")),
                        "intro_short_en": _clean_str(item.get("summary_en")),
                        "sources": item.get("sources") or [],
                        "checked_on": item.get("checked_on"),
                        "expires_on": item.get("expires_on"),
                        "confidence": item.get("confidence"),
                        "official_only": bool(sf.get("official_only") is True or sf.get("partner_links") is False),
                        "notes": " | ".join(_str_tuple(item.get("pitfalls_or_warnings"))),
                    }
                    rec = _parse_place_dict(
                        synth,
                        default_city=city_slug,
                        default_city_zh="",
                        default_city_en="",
                        source_file=rel_label,
                        today=today,
                        is_community=True,
                        i18n_by_place={},
                        editorial_picks={},
                        official_booking_lookup={},
                    )
                    if rec is None or (rec.city, rec.place_id) in seen_comm_keys:
                        continue
                    seen_comm_keys.add((rec.city, rec.place_id))
                    community_places.append(rec)
                    community_entries_count += 1

    community_places.sort(key=lambda p: (p.city, p.name_zh, p.place_id))
    # Drop large intermediate place-loading maps before parsing vertical domain packs.
    del i18n_by_place, editorial_picks, official_booking_lookup, seen_place_keys, seen_comm_keys

    # 6. Vertical domain knowledge: domains/ + sourcing/ + visitor/entries/
    domain_pack_entries, domains_index, domain_file_counts, domains_dir_present = _load_domains_packs(
        root, today, warnings
    )
    sourcing_entries, sourcing_files, sourcing_dir_present = _load_sourcing_entries(root, today, warnings)
    visitor_entries, visitor_files, visitor_dir_present = _load_visitor_entries(root, today, warnings)

    domain_pack_count = len(domain_pack_entries)
    sourcing_count = len(sourcing_entries)
    visitor_count = len(visitor_entries)
    all_domain_entries: list[DomainEntryRecord] = [
        *domain_pack_entries,
        *sourcing_entries,
        *visitor_entries,
    ]
    del domain_pack_entries, sourcing_entries, visitor_entries
    state_rank = {"expired": 0, "expiring": 1, "fresh": 2, "unknown": 3}
    all_domain_entries.sort(
        key=lambda e: (
            state_rank[e.freshness_state],
            e.expires_on or date.max,
            e.domain_slug,
            e.entry_id,
        )
    )

    # 6b. Dynamic hotel ops card association (dual-key `main_place_id` / `place_id`, deduplicated per hotel).
    official_hotel_ids: set[str] = {p.place_id for p in places if p.category == "hotel"}
    hotel_cards_by_place: dict[str, list[str]] = {}
    for e in all_domain_entries:
        sf = e.structured_facts
        if not sf:
            continue
        pid = _clean_str(sf.get("main_place_id") or sf.get("place_id"))
        if pid and pid in official_hotel_ids:
            hotel_cards_by_place.setdefault(pid, []).append(e.entry_id)
    # Optional future `knowledge/hotels/*.v1.json` directory scan.
    hotels_dir = root / "hotels"
    if hotels_dir.is_dir() and not hotels_dir.is_symlink():
        for hpath in sorted(hotels_dir.glob("*.v1.json"), key=lambda p: p.name):
            hdoc, _ = _read_json_safe(hpath, hotels_dir, f"hotels/{hpath.name}", warnings)
            if isinstance(hdoc, dict) and isinstance(hdoc.get("entries"), list):
                for item in hdoc["entries"]:
                    if not isinstance(item, dict):
                        continue
                    eid = _clean_str(item.get("id"))
                    sf = item.get("structured_facts") if isinstance(item.get("structured_facts"), dict) else {}
                    pid = _clean_str(sf.get("main_place_id") or sf.get("place_id") or item.get("main_place_id") or item.get("place_id"))
                    if eid and pid and pid in official_hotel_ids:
                        hotel_cards_by_place.setdefault(pid, []).append(eid)
    if hotel_cards_by_place:
        places = [
            replace(
                p,
                has_hotel_ops_card=True,
                linked_hotel_card_ids=tuple(sorted(set(hotel_cards_by_place[p.place_id]))),
            )
            if p.place_id in hotel_cards_by_place
            else p
            for p in places
        ]
    del official_hotel_ids, hotel_cards_by_place

    # 7. City coverage matrix (official cities)
    by_city: dict[str, list[PlaceRecord]] = {}
    for p in places:
        by_city.setdefault(p.city, []).append(p)
    comm_by_city: dict[str, int] = {}
    for cp in community_places:
        comm_by_city[cp.city] = comm_by_city.get(cp.city, 0) + 1
    bookings_by_city: dict[str, int] = {}
    for br in bookings:
        bookings_by_city[br.city_slug] = bookings_by_city.get(br.city_slug, 0) + 1

    city_summaries: list[CityCoverageSummary] = []
    for slug in sorted(by_city, key=lambda c: (-len(by_city[c]), c)):
        c_places = by_city[slug]
        czh, cen = city_names_from_docs.get(slug) or _city_names(slug)
        total_n = len(c_places)
        full_8 = sum(1 for p in c_places if len(p.i18n_langs) >= len(SUPPORTED_LANGS))
        pct = round((full_8 / total_n) * 100.0, 1) if total_n else 0.0
        wgs_n = sum(1 for p in c_places if p.lat is not None and p.lng is not None and p.coord_system == "WGS-84")
        wgs_cc0_n = sum(1 for p in c_places if p.is_wgs84_cc0)
        wgs_non_cc0_n = wgs_n - wgs_cc0_n
        gcj_n = sum(1 for p in c_places if p.lat is not None and p.lng is not None and p.coord_system == "GCJ-02")
        wgs_pct = round((wgs_n / total_n) * 100.0, 1) if total_n else 0.0
        tot_coords_pct = round(((wgs_n + gcj_n) / total_n) * 100.0, 1) if total_n else 0.0
        c_hotels = [p for p in c_places if p.category == "hotel"]
        hotels_n = len(c_hotels)
        covered_hotels_n = sum(1 for p in c_hotels if p.has_hotel_ops_card)
        hotels_pct = round((covered_hotels_n / hotels_n) * 100.0, 1) if hotels_n else None
        city_summaries.append(
            CityCoverageSummary(
                slug=slug,
                name_zh=czh,
                name_en=cen,
                places_count=total_n,
                lio_picks_count=sum(1 for p in c_places if p.is_lio_pick),
                official_only_count=sum(1 for p in c_places if p.official_only),
                missing_coords_count=sum(1 for p in c_places if p.lat is None or p.lng is None),
                community_count=comm_by_city.get(slug, 0),
                bookings_count=bookings_by_city.get(slug, 0),
                full_8lang_count=full_8,
                i18n_8lang_pct=pct,
                wgs84_coords_count=wgs_n,
                wgs84_cc0_count=wgs_cc0_n,
                wgs84_non_cc0_count=wgs_non_cc0_n,
                gcj02_coords_count=gcj_n,
                wgs84_coverage_pct=wgs_pct,
                total_coords_pct=tot_coords_pct,
                hotels_count=hotels_n,
                hotel_cards_covered_count=covered_hotels_n,
                hotel_cards_coverage_pct=hotels_pct,
            )
        )

    # 8. Domain coverage matrix
    by_domain: dict[str, list[DomainEntryRecord]] = {}
    for e in all_domain_entries:
        by_domain.setdefault(e.domain_slug, []).append(e)
    domain_summaries: list[DomainCoverageSummary] = []
    for slug in sorted(by_domain, key=lambda d: (by_domain[d][0].source_kind != "domain_pack", d)):
        items = by_domain[slug]
        kind = items[0].source_kind
        f_cnt = (
            domain_file_counts.get(slug, 0)
            if kind == "domain_pack"
            else (sourcing_files if kind == "sourcing" else visitor_files)
        )
        domain_summaries.append(
            DomainCoverageSummary(
                slug=slug,
                label=_domain_label(slug),
                source_kind=kind,
                file_count=f_cnt,
                entry_count=len(items),
                official_fact_count=sum(1 for e in items if e.evidence_type == "official_fact"),
                community_experience_count=sum(1 for e in items if e.evidence_type == "community_experience"),
                unverified_lead_count=sum(1 for e in items if e.evidence_type == "unverified_lead"),
                expired_count=sum(1 for e in items if e.freshness_state == "expired"),
                expiring_count=sum(1 for e in items if e.freshness_state == "expiring"),
            )
        )

    # 9. Counts & freshness alerts (unified across places + bookings + domain_entries)
    expired_places = sum(1 for p in places if p.freshness_state == "expired")
    expiring_places = sum(1 for p in places if p.freshness_state == "expiring")
    expired_bookings = sum(1 for r in bookings if r.freshness_state == "expired")
    expiring_bookings = sum(1 for r in bookings if r.freshness_state == "expiring")
    expired_domains = sum(1 for e in all_domain_entries if e.freshness_state == "expired")
    expiring_domains = sum(1 for e in all_domain_entries if e.freshness_state == "expiring")
    expired_total = expired_places + expired_bookings + expired_domains
    expiring_total = expiring_places + expiring_bookings + expiring_domains

    expiring_72h = (
        sum(1 for p in places if p.freshness_state == "expiring" and p.days_remaining is not None and 1 <= p.days_remaining <= URGENT_72H_DAYS)
        + sum(1 for r in bookings if r.freshness_state == "expiring" and r.days_remaining is not None and 1 <= r.days_remaining <= URGENT_72H_DAYS)
        + sum(1 for e in all_domain_entries if e.freshness_state == "expiring" and e.days_remaining is not None and 1 <= e.days_remaining <= URGENT_72H_DAYS)
    )
    temp_announcements_14d = sum(
        1 for e in all_domain_entries
        if e.freshness_state in ("expired", "expiring")
        and is_temporary_announcement(e.checked_on, e.expires_on, e.update_cadence)
    )

    conflicts_entries = (
        sum(1 for e in all_domain_entries if e.conflicts)
        + sum(1 for p in places if p.conflicts)
        + sum(1 for r in bookings if r.conflicts)
    )
    recheck_entries = sum(1 for e in all_domain_entries if e.needs_recheck_fields)
    recheck_fields_total = sum(len(e.needs_recheck_fields) for e in all_domain_entries)

    wgs84_places = sum(1 for p in places if p.lat is not None and p.lng is not None and p.coord_system == "WGS-84")
    wgs84_cc0_places = sum(1 for p in places if p.is_wgs84_cc0)
    wgs84_non_cc0_places = wgs84_places - wgs84_cc0_places
    gcj02_places = sum(1 for p in places if p.lat is not None and p.lng is not None and p.coord_system == "GCJ-02")
    hotels_total = sum(1 for p in places if p.category == "hotel")
    hotels_with_ops_card = sum(1 for p in places if p.category == "hotel" and p.has_hotel_ops_card)
    dual_verified_entries = sum(1 for e in all_domain_entries if e.dual_verified is True)
    dual_verified_places = sum(1 for p in places if p.dual_verified is True)

    official_fact_total = (
        sum(1 for p in places if p.evidence_type == "official_fact")
        + len(bookings)
        + sum(1 for e in all_domain_entries if e.evidence_type == "official_fact")
    )
    community_exp_total = (
        sum(1 for p in places if p.evidence_type == "community_experience")
        + len(community_places)
        + sum(1 for e in all_domain_entries if e.evidence_type == "community_experience")
    )
    unverified_total = sum(1 for e in all_domain_entries if e.evidence_type == "unverified_lead")

    full_8lang_places = sum(1 for p in places if len(p.i18n_langs) >= len(SUPPORTED_LANGS))
    all_loaded_langs = tuple(
        lang for lang in SUPPORTED_LANGS if lang in ("zh", "en") or lang in loaded_sidecar_langs
    )

    counts = {
        "cities": len(city_summaries),
        "places": len(places),
        "wgs84_places": wgs84_places,
        "wgs84_cc0_places": wgs84_cc0_places,
        "wgs84_non_cc0_places": wgs84_non_cc0_places,
        "gcj02_places": gcj02_places,
        "hotels_total": hotels_total,
        "hotels_with_ops_card": hotels_with_ops_card,
        "lio_picks": sum(1 for p in places if p.is_lio_pick),
        "official_only_places": sum(1 for p in places if p.official_only),
        "missing_coords_places": sum(1 for p in places if p.lat is None or p.lng is None),
        "community_places": len(community_places) - community_entries_count,
        "community_entries": community_entries_count,
        "s3_isolated_total": len(community_places),
        "bookings": len(bookings),
        "official_only_bookings": sum(1 for r in bookings if r.official_only),
        "domains_count": len(domain_file_counts),
        "domains_entries": domain_pack_count,
        "vertical_domains_total": len(domain_summaries),
        "sourcing_entries": sourcing_count,
        "visitor_entries": visitor_count,
        "all_domain_entries": len(all_domain_entries),
        "official_fact_entries": official_fact_total,
        "community_experience_entries": community_exp_total,
        "unverified_lead_entries": unverified_total,
        "conflicts_entries": conflicts_entries,
        "recheck_entries": recheck_entries,
        "recheck_fields_total": recheck_fields_total,
        "expired": expired_total,
        "expiring_72h": expiring_72h,
        "expiring_14d": expiring_total,
        "temp_announcements_expiring_14d": temp_announcements_14d,
        "freshness_alerts": expired_total + expiring_total,
        "dual_verified_entries": dual_verified_entries,
        "dual_verified_places": dual_verified_places,
        "i18n_langs_loaded": len(all_loaded_langs),
        "i18n_full_8lang_places": full_8lang_places,
    }

    snapshot = KnowledgeSnapshot(
        today=today,
        places=tuple(places),
        community_places=tuple(community_places),
        bookings=tuple(bookings),
        domain_entries=tuple(all_domain_entries),
        city_summaries=tuple(city_summaries),
        domain_summaries=tuple(domain_summaries),
        domains_index=domains_index,
        i18n_langs_loaded=all_loaded_langs,
        counts=counts,
        warnings=tuple(warnings),
        places_dir_present=places_dir_present,
        community_dir_present=community_dir_present,
        bookings_file_present=bookings_present,
        domains_dir_present=domains_dir_present,
        sourcing_dir_present=sourcing_dir_present,
        visitor_dir_present=visitor_dir_present,
    )
    return snapshot


# ---------------------------------------------------------------------------
# KB Conflict / Expiry / Missing-Coords Triage Ticket Store (Migration 011)
# ---------------------------------------------------------------------------

class KbTriageError(ValueError):
    """Invalid KB triage ticket input."""


class KbTriageConflict(KbTriageError):
    """Invalid KB triage ticket state transition."""


@dataclass(frozen=True)
class KbTriageTicket:
    ticket_id: str
    asset_kind: str
    asset_id: str
    city_slug: str
    triage_kind: str
    severity: str
    summary: str
    state: str
    assignee: str | None
    created_by: str
    created_at: int
    updated_by: str | None = None
    updated_at: int | None = None
    resolution_note: str | None = None


@dataclass(frozen=True)
class KbTriageAuditEntry:
    timestamp: int
    actor: str
    action: str
    ticket_ref: str
    outcome: str
    note: str | None


class KbTriageStore:
    """Repository for `/admin/knowledge` conflict/expiry/missing-coords triage workflow tickets."""

    def __init__(self, *, pg: PostgresStore | None = None) -> None:
        self._pg = pg
        self._lock = RLock()
        self._tickets: dict[str, KbTriageTicket] = {}
        self._audit: list[KbTriageAuditEntry] = []

    def _db(self):
        assert self._pg is not None
        return self._pg.v3_connection()

    def _record_audit(
        self, now: int, actor: str, action: str, ticket_ref: str, outcome: str, note: str | None = None,
    ) -> None:
        safe_note = scrub_pii(note, max_len=280) if note else None
        if self._pg is not None:
            self._db().execute(
                "INSERT INTO jt_workbench.kb_triage_audit "
                "(timestamp, actor, action, ticket_ref, outcome, note) VALUES (%s, %s, %s, %s, %s, %s)",
                (now, actor, action, ticket_ref, outcome, safe_note),
            )
        else:
            self._audit.append(KbTriageAuditEntry(now, actor, action, ticket_ref, outcome, safe_note))

    def list_tickets(self, *, state: str = "all", limit: int = 100) -> tuple[KbTriageTicket, ...]:
        bounded = max(1, min(limit, 300))
        with self._lock:
            if self._pg is not None:
                if state != "all":
                    rows = self._db().execute(
                        "SELECT ticket_id, asset_kind, asset_id, city_slug, triage_kind, severity, summary, "
                        "state, assignee, created_by, created_at, updated_by, updated_at, resolution_note "
                        "FROM jt_workbench.kb_triage_tickets WHERE state = %s ORDER BY created_at DESC LIMIT %s",
                        (state, bounded),
                    ).fetchall()
                else:
                    rows = self._db().execute(
                        "SELECT ticket_id, asset_kind, asset_id, city_slug, triage_kind, severity, summary, "
                        "state, assignee, created_by, created_at, updated_by, updated_at, resolution_note "
                        "FROM jt_workbench.kb_triage_tickets ORDER BY created_at DESC LIMIT %s",
                        (bounded,),
                    ).fetchall()
                return tuple(KbTriageTicket(*r) for r in rows)
            items = [t for t in self._tickets.values() if state == "all" or t.state == state]
            items.sort(key=lambda t: t.created_at, reverse=True)
            return tuple(items[:bounded])

    def recent_audit(self, *, limit: int = 50) -> tuple[KbTriageAuditEntry, ...]:
        bounded = max(1, min(limit, 200))
        with self._lock:
            if self._pg is not None:
                rows = self._db().execute(
                    "SELECT timestamp, actor, action, ticket_ref, outcome, note "
                    "FROM jt_workbench.kb_triage_audit ORDER BY id DESC LIMIT %s",
                    (bounded,),
                ).fetchall()
                return tuple(KbTriageAuditEntry(*r) for r in rows)
            return tuple(reversed(self._audit[-bounded:]))

    def create_ticket(
        self,
        auth: Auth,
        actor: str,
        role: Role,
        *,
        asset_kind: str,
        asset_id: str,
        city_slug: str,
        triage_kind: str,
        severity: str,
        summary: str,
    ) -> KbTriageTicket:
        rejection: Exception | None = None
        created: KbTriageTicket | None = None
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            if role not in KNOWLEDGE_TRIAGE_WRITE_ROLES:
                self._record_audit(now, actor, "create", "triage:denied_role", "denied", "role_not_allowed")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.KB_TRIAGE_CREATE, actor,
                    result=AuditResult.DENIED, kb_triage_ref="triage:denied_role",
                    kb_triage_reason="role_not_allowed",
                ))
                rejection = AccessDenied()
            else:
                try:
                    ak = asset_kind.strip()
                    aid = asset_id.strip()
                    cslug = city_slug.strip()
                    tk = triage_kind.strip()
                    sev = severity.strip()
                    clean_sum = scrub_pii(summary, max_len=280)
                    if ak not in TRIAGE_ASSET_KINDS:
                        raise KbTriageError("invalid_asset_kind")
                    if not ID_RE.fullmatch(aid):
                        raise KbTriageError("invalid_asset_id")
                    if cslug and not SLUG_RE.fullmatch(cslug):
                        raise KbTriageError("invalid_city_slug")
                    if tk not in TRIAGE_KINDS:
                        raise KbTriageError("invalid_triage_kind")
                    if sev not in TRIAGE_SEVERITY_LABELS:
                        raise KbTriageError("invalid_severity")
                    if not clean_sum:
                        raise KbTriageError("summary_required")
                except KbTriageError as exc:
                    code = str(exc)
                    self._record_audit(now, actor, "create", "triage:invalid", "invalid", code)
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.KB_TRIAGE_CREATE, actor,
                        result=AuditResult.DENIED, kb_triage_ref="triage:invalid",
                        kb_triage_reason=code,
                    ))
                    rejection = exc
                else:
                    tid = secrets.token_hex(16)
                    ticket = KbTriageTicket(
                        ticket_id=tid,
                        asset_kind=ak,
                        asset_id=aid,
                        city_slug=cslug[:63],
                        triage_kind=tk,
                        severity=sev,
                        summary=clean_sum,
                        state="open",
                        assignee=None,
                        created_by=actor,
                        created_at=now,
                    )
                    if self._pg is not None:
                        self._db().execute(
                            "INSERT INTO jt_workbench.kb_triage_tickets ("
                            "ticket_id, asset_kind, asset_id, city_slug, triage_kind, severity, summary, "
                            "state, created_by, created_at"
                            ") VALUES (%s,%s,%s,%s,%s,%s,%s,'open',%s,%s)",
                            (
                                ticket.ticket_id, ticket.asset_kind, ticket.asset_id, ticket.city_slug,
                                ticket.triage_kind, ticket.severity, ticket.summary, ticket.created_by, ticket.created_at,
                            ),
                        )
                    else:
                        self._tickets[tid] = ticket
                    safe_ref = f"triage:{tid[:16]}"
                    note = f"{tk}/{sev} {clean_sum}"[:280]
                    self._record_audit(now, actor, "create", safe_ref, "success", note)
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.KB_TRIAGE_CREATE, actor,
                        result=AuditResult.SUCCESS, kb_triage_ref=safe_ref,
                        kb_triage_reason=note,
                    ))
                    created = ticket
        if rejection is not None:
            raise rejection
        assert created is not None
        return created

    def transition_ticket(
        self,
        auth: Auth,
        actor: str,
        role: Role,
        ticket_id: str,
        action: str,
        note: str,
    ) -> KbTriageTicket:
        rejection: Exception | None = None
        updated: KbTriageTicket | None = None
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            valid_actions = ("claim", "resolve", "dismiss", "reopen")
            audit_action = action if action in valid_actions else "claim"
            if role not in KNOWLEDGE_TRIAGE_WRITE_ROLES:
                self._record_audit(now, actor, audit_action, "triage:denied_role", "denied", "role_not_allowed")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.KB_TRIAGE_TRANSITION, actor,
                    result=AuditResult.DENIED, kb_triage_ref="triage:denied_role",
                    kb_triage_reason="role_not_allowed",
                ))
                rejection = AccessDenied()
            elif not HEX32_RE.fullmatch(ticket_id):
                self._record_audit(now, actor, audit_action, "invalid_id", "invalid", "invalid_ticket_id")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.KB_TRIAGE_TRANSITION, actor,
                    result=AuditResult.DENIED, kb_triage_ref="invalid_id",
                    kb_triage_reason="invalid_ticket_id",
                ))
                rejection = KbTriageError("invalid_ticket_id")
            elif action not in valid_actions:
                safe_ref = f"triage:{ticket_id[:16]}"
                self._record_audit(now, actor, "claim", safe_ref, "invalid", "invalid_action")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.KB_TRIAGE_TRANSITION, actor,
                    result=AuditResult.DENIED, kb_triage_ref=safe_ref,
                    kb_triage_reason="invalid_action",
                ))
                rejection = KbTriageError("invalid_action")
            else:
                safe_ref = f"triage:{ticket_id[:16]}"
                clean_note = scrub_pii(note, max_len=280)
                if action in ("resolve", "dismiss") and not clean_note:
                    self._record_audit(now, actor, action, safe_ref, "invalid", "resolution_note_required")
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.KB_TRIAGE_TRANSITION, actor,
                        result=AuditResult.DENIED, kb_triage_ref=safe_ref,
                        kb_triage_reason="resolution_note_required",
                    ))
                    rejection = KbTriageError("resolution_note_required")
                else:
                    if self._pg is not None:
                        row = self._db().execute(
                            "SELECT ticket_id, asset_kind, asset_id, city_slug, triage_kind, severity, summary, "
                            "state, assignee, created_by, created_at, updated_by, updated_at, resolution_note "
                            "FROM jt_workbench.kb_triage_tickets WHERE ticket_id = %s FOR UPDATE",
                            (ticket_id,),
                        ).fetchone()
                        tkt = KbTriageTicket(*row) if row else None
                    else:
                        tkt = self._tickets.get(ticket_id)
                    if tkt is None:
                        self._record_audit(now, actor, action, safe_ref, "not_found", "ticket_not_found")
                        auth.store.append_audit(AuditEvent(
                            now, AuditAction.KB_TRIAGE_TRANSITION, actor,
                            result=AuditResult.DENIED, kb_triage_ref=safe_ref,
                            kb_triage_reason="ticket_not_found",
                        ))
                        rejection = KbTriageError("ticket_not_found")
                    else:
                        allowed_from = {
                            "claim": ("open",),
                            "resolve": ("open", "in_progress"),
                            "dismiss": ("open", "in_progress"),
                            "reopen": ("resolved", "dismissed"),
                        }[action]
                        if tkt.state not in allowed_from:
                            self._record_audit(now, actor, action, safe_ref, "conflict", "invalid_state_transition")
                            auth.store.append_audit(AuditEvent(
                                now, AuditAction.KB_TRIAGE_TRANSITION, actor,
                                result=AuditResult.DENIED, kb_triage_ref=safe_ref,
                                kb_triage_reason="invalid_state_transition",
                            ))
                            rejection = KbTriageConflict("invalid_state_transition")
                        else:
                            new_state = {
                                "claim": "in_progress",
                                "resolve": "resolved",
                                "dismiss": "dismissed",
                                "reopen": "open",
                            }[action]
                            new_assignee = actor if action == "claim" else (None if action == "reopen" else tkt.assignee)
                            new_res_note = clean_note if action in ("resolve", "dismiss") else (None if action == "reopen" else tkt.resolution_note)
                            if self._pg is not None:
                                self._db().execute(
                                    "UPDATE jt_workbench.kb_triage_tickets "
                                    "SET state = %s, assignee = %s, updated_by = %s, updated_at = %s, resolution_note = %s "
                                    "WHERE ticket_id = %s",
                                    (new_state, new_assignee, actor, now, new_res_note, ticket_id),
                                )
                            updated = replace(
                                tkt,
                                state=new_state,
                                assignee=new_assignee,
                                updated_by=actor,
                                updated_at=now,
                                resolution_note=new_res_note,
                            )
                            if self._pg is None:
                                self._tickets[ticket_id] = updated
                            audit_msg = f"{action}->{new_state} {clean_note or 'ok'}"[:280]
                            self._record_audit(now, actor, action, safe_ref, "success", audit_msg)
                            auth.store.append_audit(AuditEvent(
                                now, AuditAction.KB_TRIAGE_TRANSITION, actor,
                                result=AuditResult.SUCCESS, kb_triage_ref=safe_ref,
                                kb_triage_reason=audit_msg,
                            ))
        if rejection is not None:
            raise rejection
        assert updated is not None
        return updated


# ---------------------------------------------------------------------------
# Rendering helpers (pure escaped HTML, zero JS, zero inline style)
# ---------------------------------------------------------------------------

def _dual_verified_badge(dual_verified: bool | None, *, show_false: bool = False) -> str:
    if dual_verified is True:
        return '<span class="pk-badge kb-badge-dual-verified">双源交叉核验</span>'
    if dual_verified is False and show_false:
        return '<span class="pk-badge pk-badge-neutral">单源待交叉核验</span>'
    return ""


def _freshness_badge(state: str, days_remaining: int | None) -> str:
    if state == "expired":
        suffix = f"（逾期 {abs(days_remaining)} 天）" if days_remaining is not None and days_remaining < 0 else "（今日到期）"
        return f'<span class="pk-badge pk-badge-danger">已过期{escape(suffix)}</span>'
    if state == "expiring":
        suffix = f"（余 {days_remaining} 天）" if days_remaining is not None else ""
        return f'<span class="pk-badge pk-badge-warn">14 天内到期{escape(suffix)}</span>'
    if state == "fresh":
        suffix = f"（余 {days_remaining} 天）" if days_remaining is not None else ""
        return f'<span class="pk-badge pk-badge-ok">正常{escape(suffix)}</span>'
    return '<span class="pk-badge pk-badge-neutral">未设到期日</span>'


def _evidence_badge(evidence_type: str, tier: str = "") -> str:
    tier_part = f" · {tier}" if tier else ""
    if evidence_type == "official_fact":
        return f'<span class="pk-badge pk-badge-ok">官方事实{escape(tier_part)}</span>'
    if evidence_type == "community_experience":
        return f'<span class="pk-badge kb-badge-s3">社区经验{escape(tier_part)}</span>'
    return f'<span class="pk-badge pk-badge-warn">待核实线索{escape(tier_part)}</span>'


def _bool_label(value: bool | None) -> str:
    if value is True:
        return "是"
    if value is False:
        return "否"
    return "未核实"


def _query_url(base: str, params: dict[str, str]) -> str:
    clean = {k: v for k, v in params.items() if v}
    return f"{base}?{urlencode(clean)}" if clean else base


def _render_warnings(snapshot: KnowledgeSnapshot) -> str:
    if not snapshot.warnings:
        return ""
    items = "".join(f"<li>{escape(w)}</li>" for w in snapshot.warnings[:20])
    more = f"<li>… 另有 {len(snapshot.warnings) - 20} 条告警</li>" if len(snapshot.warnings) > 20 else ""
    return (
        '<div class="kb-warn-strip" role="alert">'
        f'<strong>数据加载告警（共 {len(snapshot.warnings)} 条，受损文件已安全隔离跳过，不影响其余数据展示）</strong>'
        f'<ul>{items}{more}</ul></div>'
    )


def _render_header_and_tabs(snapshot: KnowledgeSnapshot, active_tab: str) -> str:
    counts = snapshot.counts
    triage_count = counts["expired"] + counts["expiring_14d"] + counts["conflicts_entries"]
    triage_badge_cls = (
        "kb-tab-count-danger" if (counts["expired"] > 0 or counts.get("expiring_72h", 0) > 0)
        else "kb-tab-count-warn" if triage_count > 0
        else "kb-tab-count-ok"
    )
    tab_counts = {
        "overview": "",
        "triage": str(triage_count),
        "places": str(counts["places"]),
        "bookings": str(counts["bookings"]),
        "domains": str(counts["all_domain_entries"]),
    }
    tab_links = []
    for key, label in TABS.items():
        cls = "kb-tab is-active" if key == active_tab else "kb-tab"
        if key == "triage":
            cls += " kb-tab-triage"
        aria = ' aria-current="page"' if key == active_tab else ""
        cnt_cls = f"kb-tab-count {triage_badge_cls}" if key == "triage" else "kb-tab-count"
        cnt = f'<span class="{cnt_cls}">{tab_counts[key]}</span>' if tab_counts[key] != "" else ""
        href = PATH if key == "overview" else f"{PATH}?tab={key}"
        tab_links.append(f'<a class="{cls}" href="{href}"{aria}>{escape(label)}{cnt}</a>')

    return (
        '<div class="pk-heading"><div>'
        '<div class="pk-kicker">知识库全景治理中心　/　Read-Only Knowledge Hub</div>'
        '<h1>知识库全景</h1>'
        f'<p class="muted">动态扫描官方地点库、8 语种译文、S3 社区隔离线索、景区预约规则与全垂直域知识包'
        f' · 基准日（UTC+8）<time>{snapshot.today.isoformat()}</time> · 零 PII · 严控证据分层</p>'
        '</div>'
        '<div class="kb-head-actions">'
        '<span class="pk-chip">只读全景 · 动态发现</span>'
        f'<a class="kb-json-link" href="{SUMMARY_JSON_PATH}">summary.json 摘要</a>'
        f'<a class="kb-json-link" href="{facts_console.PATH}">cj_fact 保鲜看板 →</a>'
        '</div></div>'
        f'{_render_warnings(snapshot)}'
        f'<nav class="kb-tabs" aria-label="知识库分类视图">{"".join(tab_links)}</nav>'
    )


def _render_pagination(
    base_params: dict[str, str],
    *,
    page: int,
    total_items: int,
    page_size: int = PAGE_SIZE,
) -> tuple[int, int, str]:
    total_pages = max(1, math.ceil(total_items / page_size))
    current = min(max(1, page), total_pages)
    start = (current - 1) * page_size
    end = min(total_items, start + page_size)

    if total_pages <= 1:
        return start, end, (
            f'<div class="kb-pager"><span>共 <strong>{total_items}</strong> 条（第 1 / 1 页）</span></div>'
        )

    prev_href = _query_url(PATH, {**base_params, "page": str(current - 1)}) if current > 1 else ""
    next_href = _query_url(PATH, {**base_params, "page": str(current + 1)}) if current < total_pages else ""
    prev_el = (
        f'<a class="kb-page-btn" href="{escape(prev_href, quote=True)}">‹ 上一页</a>'
        if prev_href
        else '<span class="kb-page-btn kb-page-btn-disabled" aria-disabled="true">‹ 上一页</span>'
    )
    next_el = (
        f'<a class="kb-page-btn" href="{escape(next_href, quote=True)}">下一页 ›</a>'
        if next_href
        else '<span class="kb-page-btn kb-page-btn-disabled" aria-disabled="true">下一页 ›</span>'
    )
    return start, end, (
        '<div class="kb-pager">'
        f'<span>显示第 {start + 1}–{end} 条 · 共 <strong>{total_items}</strong> 条 · 第 {current} / {total_pages} 页</span>'
        f'<div class="kb-pager-links">{prev_el}{next_el}</div></div>'
    )


def _render_overview_tab(snapshot: KnowledgeSnapshot) -> str:
    c = snapshot.counts
    total_ev = c["official_fact_entries"] + c["community_experience_entries"] + c["unverified_lead_entries"]
    off_pct = round((c["official_fact_entries"] / total_ev) * 100.0, 1) if total_ev else 0.0
    i18n_pct = round((c["i18n_full_8lang_places"] / c["places"]) * 100.0, 1) if c["places"] else 0.0

    idx = snapshot.domains_index
    if not snapshot.domains_dir_present:
        idx_html = '<span class="pk-badge pk-badge-neutral">domains/ 尚未入仓（0 条）</span>'
    elif idx.status == "verified":
        prefix = (idx.corpus_sha256 or "")[:12]
        idx_html = f'<span class="pk-badge pk-badge-ok">SHA-256 校验通过</span> <code>{escape(prefix)}</code>'
    elif idx.status == "mismatch":
        idx_html = '<span class="pk-badge pk-badge-danger">SHA-256 校验漂移</span>'
    elif idx.status == "corrupt":
        idx_html = '<span class="pk-badge pk-badge-danger">index.v1.json 损坏</span>'
    else:
        idx_html = '<span class="pk-badge pk-badge-warn">未找到 index.v1.json</span>'

    alert_cls = "kb-kpi-danger" if c["expired"] > 0 else ("kb-kpi-warn" if c["expiring_14d"] > 0 else "kb-kpi-ok")
    kpi_html = (
        '<dl class="kb-kpis" aria-label="知识库核心指标">'
        f'<div class="panel kb-kpi"><dt>已入仓城市数</dt><dd>{c["cities"]}</dd>'
        f'<div class="kb-kpi-sub">动态扫描 places/*.v1.json</div></div>'
        f'<div class="panel kb-kpi"><dt>官方地点总数</dt><dd>{c["places"]}</dd>'
        f'<div class="kb-kpi-sub">Lio\'s Picks {c["lio_picks"]} · 零佣金专属 {c["official_only_places"]}</div></div>'
        f'<div class="panel kb-kpi"><dt>官方预约规则</dt><dd>{c["bookings"]}</dd>'
        f'<div class="kb-kpi-sub">零佣金专属 {c["official_only_bookings"]} 条</div></div>'
        f'<div class="panel kb-kpi"><dt>垂直域与专项条目</dt><dd>{c["all_domain_entries"]}</dd>'
        f'<div class="kb-kpi-sub">覆盖 {c["vertical_domains_total"]} 个领域（domains {c["domains_entries"]} / 商贸 {c["sourcing_entries"]} / 访客 {c["visitor_entries"]}）</div></div>'
        f'<div class="panel kb-kpi"><dt>证据分层占比</dt><dd>{off_pct}%</dd>'
        f'<div class="kb-kpi-sub">官方事实 {c["official_fact_entries"]} · 社区经验 {c["community_experience_entries"]}</div></div>'
        f'<div class="panel kb-kpi {alert_cls}"><dt>新鲜度预警（≤14 天）</dt><dd>{c["freshness_alerts"]}</dd>'
        f'<div class="kb-kpi-sub">已过期 {c["expired"]} · 14 天内到期 {c["expiring_14d"]}</div></div>'
        '</dl>'
    )

    non_cc0_alert = (
        '<div class="kb-warn-strip" role="alert">'
        f'<strong>坐标合规告警：检测到 {c["wgs84_non_cc0_places"]} 条非 CC0 / 疑似 ODbL 的 WGS-84 坐标！</strong>'
        '请立即前往 <a href="/admin/knowledge?tab=triage&amp;queue=missing_coords">冲突与到期分诊台</a> 核查并替换为纯 CC0 Wikidata 坐标。'
        '</div>'
        if c.get("wgs84_non_cc0_places", 0) > 0
        else ""
    )

    # Row 2: Triage & WGS-84 / Hotel Ops Card Coverage Progress cards (native zero-inline-style <progress>)
    wgs_total_pct = round((c["wgs84_cc0_places"] / c["places"]) * 100.0, 1) if c["places"] else 0.0
    hotel_total_pct = round((c["hotels_with_ops_card"] / c["hotels_total"]) * 100.0, 1) if c["hotels_total"] else 0.0
    exp_card_cls = "kb-triage-card-danger" if (c["expired"] > 0 or c["expiring_72h"] > 0) else ("kb-triage-card-warn" if c["expiring_14d"] > 0 else "")
    conf_card_cls = "kb-triage-card-danger" if c["conflicts_entries"] > 0 else ""
    triage_row_html = (
        '<div class="kb-triage-kpis" aria-label="分诊与坐标/酒店卡总进度">'
        f'<article class="panel kb-triage-card {exp_card_cls}">'
        '<span class="kb-triage-card-title">14 天内紧急续期（含临时公告）</span>'
        f'<div class="kb-triage-card-val">{c["freshness_alerts"]} 条</div>'
        f'<div class="fc-sub">已过期 {c["expired"]} · 72h 极急 {c["expiring_72h"]} · 临时公告 {c["temp_announcements_expiring_14d"]}</div>'
        f'<a class="kb-detail-link" href="{PATH}?tab=triage&amp;queue=expiring_14d">进入续期队列 →</a>'
        '</article>'
        f'<article class="panel kb-triage-card {conf_card_cls}">'
        '<span class="kb-triage-card-title">待消歧冲突条目（conflicts 非空）</span>'
        f'<div class="kb-triage-card-val">{c["conflicts_entries"]} 条</div>'
        f'<div class="fc-sub">双源交叉核验条目 {c["dual_verified_entries"]} · 地点 {c["dual_verified_places"]}</div>'
        f'<a class="kb-detail-link" href="{PATH}?tab=triage&amp;queue=conflicts">进入冲突消歧 →</a>'
        '</article>'
        '<article class="panel kb-triage-card">'
        '<span class="kb-triage-card-title">待复核字段清单（needs_recheck_fields）</span>'
        f'<div class="kb-triage-card-val">{c["recheck_entries"]} 条 / {c["recheck_fields_total"]} 字段</div>'
        '<div class="fc-sub">支持按高频字段芯片一键集中复核</div>'
        f'<a class="kb-detail-link" href="{PATH}?tab=triage&amp;queue=recheck">进入复核清单 →</a>'
        '</article>'
        '<article class="panel kb-triage-card">'
        '<span class="kb-triage-card-title">全库 WGS-84 CC0 &amp; 酒店分店卡覆盖率</span>'
        '<div class="kb-progress-row">'
        f'<div class="kb-progress-head"><span>WGS-84 CC0</span><span>{c["wgs84_cc0_places"]}/{c["places"]} ({wgs_total_pct}%)</span></div>'
        f'<progress class="kb-progress kb-progress-wgs84" value="{wgs_total_pct}" max="100" aria-label="全库 WGS-84 CC0 坐标覆盖率 {wgs_total_pct}%">{wgs_total_pct}%</progress>'
        '</div>'
        '<div class="kb-progress-row">'
        f'<div class="kb-progress-head"><span>酒店分店卡</span><span>{c["hotels_with_ops_card"]}/{c["hotels_total"]} ({hotel_total_pct}%)</span></div>'
        f'<progress class="kb-progress kb-progress-hotel" value="{hotel_total_pct}" max="100" aria-label="全库酒店分店卡覆盖率 {hotel_total_pct}%">{hotel_total_pct}%</progress>'
        '</div>'
        '</article>'
        '</div>'
    )

    compliance_html = (
        '<section class="panel kb-compliance-bar" aria-label="合规与红线自检">'
        '<div class="kb-compliance-item">'
        '<span class="kb-compliance-label">ADR-0018 零佣金官方专属</span>'
        f'<span class="kb-compliance-val">场馆 {c["official_only_places"]} · 预约规则 {c["official_only_bookings"]}</span>'
        '</div>'
        '<div class="kb-compliance-item">'
        '<span class="kb-compliance-label">S3 社区隔离线索（严禁混入官方层）</span>'
        f'<span class="kb-compliance-val">{c["s3_isolated_total"]} 条'
        + (
            f' · <a href="{PATH}?tab=places&amp;scope=community">查看隔离库 →</a>'
            if c["s3_isolated_total"] > 0
            else "（尚未入仓）"
        )
        + '</span></div>'
        '<div class="kb-compliance-item">'
        '<span class="kb-compliance-label">8 语种 Sidecar 对齐率</span>'
        f'<span class="kb-compliance-val">{i18n_pct}%（{c["i18n_full_8lang_places"]}/{c["places"]} 全 8 语种 · 已载 {c["i18n_langs_loaded"]}/8 语种）</span>'
        '</div>'
        '<div class="kb-compliance-item">'
        '<span class="kb-compliance-label">domains/index.v1.json 校验</span>'
        f'<span class="kb-compliance-val">{idx_html}</span>'
        '</div></section>'
    )

    # City coverage matrix (<article> avoids nested <a> while offering drill-down links & native <progress> bars)
    if snapshot.city_summaries:
        city_cards = []
        for cs in snapshot.city_summaries:
            href = _query_url(PATH, {"tab": "places", "city": cs.slug})
            meta_parts = [
                f"8语 {cs.i18n_8lang_pct}%",
                f"Picks {cs.lio_picks_count}",
                f"预约 {cs.bookings_count}",
            ]
            if cs.community_count:
                meta_parts.append(f"S3 隔离 {cs.community_count}")
            wgs_cls = "kb-progress-warn" if cs.wgs84_non_cc0_count > 0 else "kb-progress-wgs84"
            non_cc0_badge = (
                f' <span class="pk-badge pk-badge-danger">非CC0 {cs.wgs84_non_cc0_count}</span>'
                if cs.wgs84_non_cc0_count > 0
                else ""
            )
            wgs_bar = (
                '<div class="kb-progress-row">'
                f'<div class="kb-progress-head"><span>WGS-84 坐标{non_cc0_badge}</span>'
                f'<span>{cs.wgs84_coords_count}/{cs.places_count} ({cs.wgs84_coverage_pct}%)</span></div>'
                f'<progress class="kb-progress {wgs_cls}" value="{cs.wgs84_coverage_pct}" max="100" '
                f'aria-label="{escape(cs.name_zh, quote=True)} WGS-84 坐标覆盖率 {cs.wgs84_coverage_pct}%">{cs.wgs84_coverage_pct}%</progress>'
                f'<div class="kb-matrix-meta">CC0 {cs.wgs84_cc0_count} · GCJ-02 {cs.gcj02_coords_count} · 缺 {cs.missing_coords_count}</div>'
                '</div>'
            )
            if cs.hotels_count > 0:
                h_pct = cs.hotel_cards_coverage_pct if cs.hotel_cards_coverage_pct is not None else 0.0
                missing_hotels = cs.hotels_count - cs.hotel_cards_covered_count
                gap_href = _query_url(PATH, {"tab": "places", "city": cs.slug, "scope": "hotels_missing_card"})
                gap_link = (
                    f' · <a class="kb-matrix-gap-link" href="{escape(gap_href, quote=True)}">缺 {missing_hotels} 家 →</a>'
                    if missing_hotels > 0
                    else ""
                )
                hotel_bar = (
                    '<div class="kb-progress-row">'
                    f'<div class="kb-progress-head"><span>酒店分店卡</span>'
                    f'<span>{cs.hotel_cards_covered_count}/{cs.hotels_count} ({h_pct}%){gap_link}</span></div>'
                    f'<progress class="kb-progress kb-progress-hotel" value="{h_pct}" max="100" '
                    f'aria-label="{escape(cs.name_zh, quote=True)} 酒店分店卡覆盖率 {h_pct}%">{h_pct}%</progress>'
                    '</div>'
                )
            else:
                hotel_bar = '<div class="kb-matrix-meta">酒店分店卡：本城暂无主库酒店（—）</div>'
            card_warn = " kb-matrix-card-warn" if cs.wgs84_non_cc0_count > 0 else ""
            city_cards.append(
                f'<article class="kb-matrix-card{card_warn}">'
                f'<div class="kb-matrix-card-head">'
                f'<a class="kb-matrix-title-link" href="{escape(href, quote=True)}">{escape(cs.name_zh)} <span class="muted">{escape(cs.name_en)}</span></a>'
                f'<span class="kb-matrix-num">{cs.places_count}</span></div>'
                f'<div class="kb-matrix-meta">{" · ".join(escape(m) for m in meta_parts)}</div>'
                f'{wgs_bar}{hotel_bar}</article>'
            )
        city_matrix_body = f'<div class="kb-matrix-grid">{"".join(city_cards)}</div>'
    else:
        city_matrix_body = '<p class="kb-empty">官方城市地点目录尚未入仓（0 条）。</p>'

    city_section = (
        '<section class="panel table-panel kb-section" aria-label="城市覆盖矩阵">'
        f'<div class="kb-section-head"><h2>城市覆盖矩阵（{len(snapshot.city_summaries)} 城）</h2>'
        '<span>点击任意城市进入地点筛选列表</span></div>'
        f'{city_matrix_body}</section>'
    )

    # Vertical domain coverage matrix
    if snapshot.domain_summaries:
        dom_cards = []
        for ds in snapshot.domain_summaries:
            href = _query_url(PATH, {"tab": "domains", "domain": ds.slug})
            warn_cls = " kb-matrix-card-warn" if (ds.expired_count or ds.expiring_count) else ""
            meta = [
                f"文件 {ds.file_count}",
                f"官方 {ds.official_fact_count}",
                f"社区 {ds.community_experience_count}",
            ]
            if ds.expired_count:
                meta.append(f"过期 {ds.expired_count}")
            elif ds.expiring_count:
                meta.append(f"14d到期 {ds.expiring_count}")
            dom_cards.append(
                f'<a class="kb-matrix-card{warn_cls}" href="{escape(href, quote=True)}">'
                f'<div class="kb-matrix-card-head"><strong>{escape(ds.label)}</strong>'
                f'<span class="kb-matrix-num">{ds.entry_count}</span></div>'
                f'<div class="kb-matrix-meta">{" · ".join(escape(m) for m in meta)}</div></a>'
            )
        dom_body = f'<div class="kb-matrix-grid">{"".join(dom_cards)}</div>'
    else:
        dom_body = '<p class="kb-empty">垂直领域知识包尚未入仓（0 条）。</p>'

    missing_domains_note = (
        '<div class="fc-count"><code>knowledge/domains/</code> 尚未入仓（0 条），'
        '合入垂直域数据包后将自动扫描呈现；当前已载入商贸采购与访客基础事实库。</div>'
        if not snapshot.domains_dir_present
        else ""
    )

    domain_section = (
        '<section class="panel table-panel kb-section" aria-label="垂直域覆盖矩阵">'
        f'<div class="kb-section-head"><h2>垂直领域知识矩阵（{len(snapshot.domain_summaries)} 域）</h2>'
        '<span>点击任意领域进入条目检索列表</span></div>'
        f'{missing_domains_note}{dom_body}</section>'
    )

    return non_cc0_alert + kpi_html + triage_row_html + compliance_html + city_section + domain_section


@dataclass(frozen=True)
class _TriageRow:
    asset_kind: str  # "domain_entry" | "booking" | "place"
    asset_id: str
    title_zh: str
    title_en: str
    cities: tuple[str, ...]
    domain_slug: str
    domain_label: str
    detail_href: str
    triage_kind: str  # "expiring" | "conflict" | "recheck" | "missing_coords"
    severity: str  # "p0_expired" | "p0_72h" | "p1_14d" | "p1_conflict" | "p2_recheck" | "p2_coords"
    freshness_state: str
    days_remaining: int | None
    expires_on: date | None
    is_temp_notice: bool
    limitation_hint: str
    conflicts: tuple[str, ...]
    recheck_fields: tuple[str, ...]
    evidence_type: str
    source_tier: str
    sources_count: int
    source_file: str
    dual_verified: bool | None
    non_cc0_coord: bool = False


def _collect_triage_rows(snapshot: KnowledgeSnapshot) -> tuple[list[_TriageRow], Counter[str]]:
    """Build triage queue items lazily (zero steady-state RAM duplication on KnowledgeSnapshot)."""
    rows: list[_TriageRow] = []
    recheck_field_counts: Counter[str] = Counter()

    for e in snapshot.domain_entries:
        for f_name in e.needs_recheck_fields:
            recheck_field_counts[f_name] += 1
        detail_href = f"{PATH}/entry/{quote(e.entry_id, safe='')}"
        temp = is_temporary_announcement(e.checked_on, e.expires_on, e.update_cadence)
        lim = e.applicability_limitations[0] if e.applicability_limitations else ""
        if e.freshness_state in ("expired", "expiring"):
            rows.append(_TriageRow(
                asset_kind="domain_entry", asset_id=e.entry_id, title_zh=e.title_zh, title_en=e.title_en,
                cities=e.cities, domain_slug=e.domain_slug, domain_label=e.domain_label,
                detail_href=detail_href, triage_kind="expiring",
                severity=_expiring_severity(e.freshness_state, e.days_remaining),
                freshness_state=e.freshness_state, days_remaining=e.days_remaining, expires_on=e.expires_on,
                is_temp_notice=temp, limitation_hint=lim, conflicts=e.conflicts,
                recheck_fields=e.needs_recheck_fields, evidence_type=e.evidence_type,
                source_tier=e.source_tier, sources_count=len(e.sources), source_file=e.source_file,
                dual_verified=e.dual_verified,
            ))
        if e.conflicts:
            rows.append(_TriageRow(
                asset_kind="domain_entry", asset_id=e.entry_id, title_zh=e.title_zh, title_en=e.title_en,
                cities=e.cities, domain_slug=e.domain_slug, domain_label=e.domain_label,
                detail_href=detail_href, triage_kind="conflict", severity="p1_conflict",
                freshness_state=e.freshness_state, days_remaining=e.days_remaining, expires_on=e.expires_on,
                is_temp_notice=temp, limitation_hint=lim, conflicts=e.conflicts,
                recheck_fields=e.needs_recheck_fields, evidence_type=e.evidence_type,
                source_tier=e.source_tier, sources_count=len(e.sources), source_file=e.source_file,
                dual_verified=e.dual_verified,
            ))
        if e.needs_recheck_fields:
            rows.append(_TriageRow(
                asset_kind="domain_entry", asset_id=e.entry_id, title_zh=e.title_zh, title_en=e.title_en,
                cities=e.cities, domain_slug=e.domain_slug, domain_label=e.domain_label,
                detail_href=detail_href, triage_kind="recheck", severity="p2_recheck",
                freshness_state=e.freshness_state, days_remaining=e.days_remaining, expires_on=e.expires_on,
                is_temp_notice=temp, limitation_hint=lim, conflicts=e.conflicts,
                recheck_fields=e.needs_recheck_fields, evidence_type=e.evidence_type,
                source_tier=e.source_tier, sources_count=len(e.sources), source_file=e.source_file,
                dual_verified=e.dual_verified,
            ))

    for r in snapshot.bookings:
        detail_href = f"{PATH}/booking/{quote(r.rule_id, safe='')}"
        temp = is_temporary_announcement(r.checked_on, r.expires_on)
        if r.freshness_state in ("expired", "expiring"):
            rows.append(_TriageRow(
                asset_kind="booking", asset_id=r.rule_id, title_zh=r.name_zh, title_en=r.name_en,
                cities=(r.city_slug,), domain_slug="bookings", domain_label="景区预约规则",
                detail_href=detail_href, triage_kind="expiring",
                severity=_expiring_severity(r.freshness_state, r.days_remaining),
                freshness_state=r.freshness_state, days_remaining=r.days_remaining, expires_on=r.expires_on,
                is_temp_notice=temp, limitation_hint="", conflicts=r.conflicts, recheck_fields=(),
                evidence_type="official_fact", source_tier="S1", sources_count=len(r.sources),
                source_file=r.source_file, dual_verified=r.dual_verified,
            ))
        if r.conflicts:
            rows.append(_TriageRow(
                asset_kind="booking", asset_id=r.rule_id, title_zh=r.name_zh, title_en=r.name_en,
                cities=(r.city_slug,), domain_slug="bookings", domain_label="景区预约规则",
                detail_href=detail_href, triage_kind="conflict", severity="p1_conflict",
                freshness_state=r.freshness_state, days_remaining=r.days_remaining, expires_on=r.expires_on,
                is_temp_notice=temp, limitation_hint="", conflicts=r.conflicts, recheck_fields=(),
                evidence_type="official_fact", source_tier="S1", sources_count=len(r.sources),
                source_file=r.source_file, dual_verified=r.dual_verified,
            ))

    for p in snapshot.places:
        detail_href = f"{PATH}/place/{quote(p.city, safe='')}/{quote(p.place_id, safe='')}"
        temp = is_temporary_announcement(p.checked_on, p.expires_on)
        if p.freshness_state in ("expired", "expiring"):
            rows.append(_TriageRow(
                asset_kind="place", asset_id=p.place_id, title_zh=p.name_zh, title_en=p.name_en,
                cities=(p.city,), domain_slug="places", domain_label="官方地点库",
                detail_href=detail_href, triage_kind="expiring",
                severity=_expiring_severity(p.freshness_state, p.days_remaining),
                freshness_state=p.freshness_state, days_remaining=p.days_remaining, expires_on=p.expires_on,
                is_temp_notice=temp, limitation_hint="", conflicts=p.conflicts, recheck_fields=(),
                evidence_type=p.evidence_type, source_tier=p.source_tier, sources_count=len(p.sources),
                source_file=p.source_file, dual_verified=p.dual_verified,
            ))
        if p.conflicts:
            rows.append(_TriageRow(
                asset_kind="place", asset_id=p.place_id, title_zh=p.name_zh, title_en=p.name_en,
                cities=(p.city,), domain_slug="places", domain_label="官方地点库",
                detail_href=detail_href, triage_kind="conflict", severity="p1_conflict",
                freshness_state=p.freshness_state, days_remaining=p.days_remaining, expires_on=p.expires_on,
                is_temp_notice=temp, limitation_hint="", conflicts=p.conflicts, recheck_fields=(),
                evidence_type=p.evidence_type, source_tier=p.source_tier, sources_count=len(p.sources),
                source_file=p.source_file, dual_verified=p.dual_verified,
            ))
        is_non_cc0_wgs = p.lat is not None and p.lng is not None and p.coord_system == "WGS-84" and not p.is_wgs84_cc0
        if p.lat is None or p.lng is None or is_non_cc0_wgs:
            rows.append(_TriageRow(
                asset_kind="place", asset_id=p.place_id, title_zh=p.name_zh, title_en=p.name_en,
                cities=(p.city,), domain_slug="places", domain_label="官方地点库",
                detail_href=detail_href, triage_kind="missing_coords", severity="p2_coords",
                freshness_state=p.freshness_state, days_remaining=p.days_remaining, expires_on=p.expires_on,
                is_temp_notice=False, limitation_hint="非 CC0 WGS-84 坐标合规告警" if is_non_cc0_wgs else "",
                conflicts=(), recheck_fields=(), evidence_type=p.evidence_type, source_tier=p.source_tier,
                sources_count=len(p.sources), source_file=p.source_file, dual_verified=p.dual_verified,
                non_cc0_coord=is_non_cc0_wgs,
            ))

    return rows, recheck_field_counts


def _render_triage_tab(
    session: Session,
    snapshot: KnowledgeSnapshot,
    filters: dict[str, str],
    page: int,
    *,
    triage_tickets: tuple[KbTriageTicket, ...] = (),
    triage_writable: bool = False,
) -> str:
    all_rows, field_counts = _collect_triage_rows(snapshot)
    queue = filters["queue"] or "expiring_14d"

    queue_counts = {
        "expiring_14d": sum(1 for r in all_rows if r.triage_kind == "expiring"),
        "conflicts": sum(1 for r in all_rows if r.triage_kind == "conflict"),
        "recheck": sum(1 for r in all_rows if r.triage_kind == "recheck"),
        "missing_coords": sum(1 for r in all_rows if r.triage_kind == "missing_coords"),
        "all": len(all_rows),
    }

    if queue == "expiring_14d":
        pool = [r for r in all_rows if r.triage_kind == "expiring"]
    elif queue == "conflicts":
        pool = [r for r in all_rows if r.triage_kind == "conflict"]
    elif queue == "recheck":
        pool = [r for r in all_rows if r.triage_kind == "recheck"]
    elif queue == "missing_coords":
        pool = [r for r in all_rows if r.triage_kind == "missing_coords"]
    else:
        pool = list(all_rows)

    q_lower = filters["q"].casefold()
    matched: list[_TriageRow] = []
    for r in pool:
        if filters["city"] and filters["city"] not in r.cities:
            continue
        if filters["domain"] and r.domain_slug != filters["domain"]:
            continue
        if filters["severity"] and r.severity != filters["severity"]:
            continue
        if filters["field"] and filters["field"] not in r.recheck_fields:
            continue
        if q_lower:
            hay = " ".join((
                r.asset_id, r.title_zh, r.title_en, r.domain_slug, r.domain_label,
                " ".join(r.cities), " ".join(r.conflicts), " ".join(r.recheck_fields), r.limitation_hint,
            )).casefold()
            if q_lower not in hay:
                continue
        matched.append(r)

    sev_rank = {"p0_expired": 0, "p0_72h": 1, "p1_14d": 2, "p1_conflict": 3, "p2_recheck": 4, "p2_coords": 5}
    fresh_rank = {"expired": 0, "expiring": 1, "fresh": 2, "unknown": 3}
    if queue == "conflicts":
        matched.sort(key=lambda r: (-len(r.conflicts), fresh_rank[r.freshness_state], r.domain_slug, r.asset_id))
    elif queue == "missing_coords":
        matched.sort(key=lambda r: (0 if r.non_cc0_coord else 1, r.cities[0] if r.cities else "", r.asset_id))
    else:
        matched.sort(key=lambda r: (sev_rank[r.severity], r.days_remaining if r.days_remaining is not None else 9999, r.domain_slug, r.asset_id))

    # Queue selector pills
    queue_pills = []
    for qk, qlabel in TRIAGE_QUEUES.items():
        active_cls = " is-active" if qk == queue else ""
        href = _query_url(PATH, {"tab": "triage", "queue": qk})
        queue_pills.append(
            f'<a class="kb-queue-pill{active_cls}" href="{escape(href, quote=True)}">'
            f'<span>{escape(qlabel)}</span><span class="kb-tab-count">{queue_counts[qk]}</span></a>'
        )
    queues_html = f'<nav class="kb-triage-queues" aria-label="分诊队列切换">{"".join(queue_pills)}</nav>'

    # Top-12 high-frequency recheck field chips when viewing recheck queue
    chips_html = ""
    if queue == "recheck" and field_counts:
        top_chips = []
        for fname, cnt in field_counts.most_common(12):
            active_c = " is-active" if filters["field"] == fname else ""
            href = _query_url(PATH, {"tab": "triage", "queue": "recheck", "field": fname})
            top_chips.append(
                f'<a class="kb-field-chip{active_c}" href="{escape(href, quote=True)}">'
                f'<code>{escape(fname)}</code><span>({cnt})</span></a>'
            )
        clear_chip = (
            f'<a class="kb-field-chip" href="{PATH}?tab=triage&amp;queue=recheck">清除字段筛选</a>'
            if filters["field"] else ""
        )
        chips_html = (
            '<div class="panel kb-chip-bar" aria-label="高频待复核字段芯片">'
            f'<strong>高频待复核字段（Top 12）：</strong>{"".join(top_chips)}{clear_chip}</div>'
        )

    # Filter bar
    city_opts = {cs.slug: f"{cs.name_zh} ({cs.slug})" for cs in snapshot.city_summaries}
    domain_opts = {ds.slug: ds.label for ds in snapshot.domain_summaries}
    domain_opts["bookings"] = "景区预约规则 (bookings)"
    domain_opts["places"] = "官方地点库 (places)"
    filter_html = (
        f'<form class="panel kb-filters" method="get" action="{PATH}" aria-label="筛选分诊队列">'
        '<input type="hidden" name="tab" value="triage">'
        f'<input type="hidden" name="queue" value="{escape(queue, quote=True)}">'
        + (f'<input type="hidden" name="field" value="{escape(filters["field"], quote=True)}">' if filters["field"] else "")
        + f'<label>关键词<input type="search" name="q" maxlength="{MAX_QUERY_LEN}" placeholder="ID、标题、冲突要点或字段名" value="{escape(filters["q"])}"></label>'
        f'<label>城市<select name="city"><option value="">全部城市</option>{pages.select_options(city_opts, filters["city"])}</select></label>'
        f'<label>领域/资产<select name="domain"><option value="">全部领域</option>{pages.select_options(domain_opts, filters["domain"])}</select></label>'
        f'<label>紧急度<select name="severity"><option value="">全部等级</option>{pages.select_options(TRIAGE_SEVERITY_LABELS, filters["severity"])}</select></label>'
        f'<div class="kb-filter-actions"><button type="submit">筛选</button>'
        f'<a class="kb-reset-link" href="{PATH}?tab=triage&amp;queue={escape(queue, quote=True)}">重置</a></div>'
        '</form>'
    )

    base_params = {
        "tab": "triage",
        "queue": queue,
        "q": filters["q"],
        "city": filters["city"],
        "domain": filters["domain"],
        "field": filters["field"],
        "severity": filters["severity"],
    }
    start, end, pager_html = _render_pagination(base_params, page=page, total_items=len(matched))
    page_items = matched[start:end]

    rows_html: list[str] = []
    for r in page_items:
        sev_cls = "pk-badge-danger" if r.severity in ("p0_expired", "p0_72h", "p1_conflict") or r.non_cc0_coord else "pk-badge-warn"
        badges = [
            f'<span class="pk-badge {sev_cls}">{escape(TRIAGE_SEVERITY_LABELS[r.severity])}</span>',
            _evidence_badge(r.evidence_type, r.source_tier),
        ]
        if r.triage_kind == "expiring":
            badges.append(_freshness_badge(r.freshness_state, r.days_remaining))
        if r.is_temp_notice:
            badges.append('<span class="pk-badge kb-badge-temp-notice">临时公告 · 严禁超期沿用</span>')
        if r.non_cc0_coord:
            badges.append('<span class="pk-badge pk-badge-danger">非 CC0 / 疑似 ODbL 告警</span>')
        dv_badge = _dual_verified_badge(r.dual_verified)
        if dv_badge:
            badges.append(dv_badge)

        inline_details: list[str] = []
        if r.is_temp_notice:
            lim_line = f'<div><strong>适用局限：</strong>{escape(r.limitation_hint)}</div>' if r.limitation_hint else ""
            inline_details.append(
                f'<div class="kb-temp-note">{lim_line}'
                '<div>公告本身过期时，即使复核日更晚也不能继续作当期承诺。</div></div>'
            )
        if r.conflicts:
            c_items = "".join(f"<li>{escape(c)}</li>" for c in r.conflicts[:3])
            more_c = f"<li>+{len(r.conflicts) - 3} 条见详情</li>" if len(r.conflicts) > 3 else ""
            inline_details.append(f'<div class="kb-conflict-box"><strong>待消歧冲突（{len(r.conflicts)} 条）：</strong><ul>{c_items}{more_c}</ul></div>')
        if r.recheck_fields and (queue in ("recheck", "all") or not r.conflicts):
            f_chips = ", ".join(r.recheck_fields[:6])
            more_f = f" +{len(r.recheck_fields) - 6}" if len(r.recheck_fields) > 6 else ""
            inline_details.append(f'<div class="fc-sub"><strong>待复核字段：</strong><code>{escape(f_chips + more_f)}</code></div>')

        tkt_form = ""
        if triage_writable:
            default_sum = (
                r.conflicts[0][:120] if r.conflicts
                else f"临时公告到期 {r.expires_on.isoformat()}" if (r.is_temp_notice and r.expires_on)
                else f"到期复核 {r.expires_on.isoformat()}" if r.expires_on
                else f"待复核字段 {', '.join(r.recheck_fields[:3])}" if r.recheck_fields
                else "缺失 WGS-84 CC0 坐标待补全"
            )
            c_val = r.cities[0] if r.cities else ""
            tkt_form = (
                f'<form class="kb-triage-inline" method="post" action="{TRIAGE_TICKETS_PATH}">'
                f'{pages.csrf_field(session.csrf)}'
                f'<input type="hidden" name="asset_kind" value="{escape(r.asset_kind, quote=True)}">'
                f'<input type="hidden" name="asset_id" value="{escape(r.asset_id, quote=True)}">'
                f'<input type="hidden" name="city_slug" value="{escape(c_val, quote=True)}">'
                f'<input type="hidden" name="triage_kind" value="{escape(r.triage_kind, quote=True)}">'
                f'<input type="hidden" name="severity" value="{escape(r.severity, quote=True)}">'
                f'<input type="hidden" name="summary" value="{escape(default_sum, quote=True)}">'
                '<button type="submit" class="secondary">建分诊工单</button></form>'
            )

        cities_disp = " / ".join(_city_names(c)[0] for c in r.cities[:3])
        rows_html.append(
            '<tr>'
            f'<td data-label="待分诊资产"><strong>{escape(r.title_zh)}</strong>'
            f'<div class="fc-sub"><code>{escape(r.asset_id)}</code> · <code>{escape(r.source_file)}</code></div>'
            f'<div class="kb-badges">{"".join(badges)}</div>{"".join(inline_details)}</td>'
            f'<td data-label="领域 / 城市">{escape(r.domain_label)}<div class="fc-sub">{escape(cities_disp)}</div></td>'
            f'<td data-label="到期 / 来源">到期 {escape(r.expires_on.isoformat() if r.expires_on else "—")}'
            f'<div class="fc-sub">来源 {r.sources_count} 条</div></td>'
            f'<td data-label="操作"><a class="kb-detail-link" href="{escape(r.detail_href, quote=True)}">查看详情 →</a>{tkt_form}</td>'
            '</tr>'
        )

    table_html = (
        '<section class="panel table-panel kb-section" aria-label="分诊队列列表">'
        f'<div class="fc-count"><span>当前队列：<strong>{escape(TRIAGE_QUEUES[queue])}</strong> · '
        f'匹配 <strong>{len(matched)}</strong> 项（每页 {PAGE_SIZE} 条）</span></div>'
        '<div class="wb-table-scroll"><table class="kb-stack-table"><thead><tr>'
        '<th scope="col">待分诊资产与详情</th><th scope="col">领域 / 城市</th>'
        '<th scope="col">到期 / 来源</th><th scope="col">详情与工单</th>'
        f'</tr></thead><tbody>{"".join(rows_html) or "<tr><td colspan=\"4\">当前分诊队列已清零（0 项）。</td></tr>"}'
        f'</tbody></table></div>{pager_html}</section>'
    )

    # Triage tickets workflow panel (Migration 011 `kb_triage_tickets`)
    tkt_rows = []
    for t in triage_tickets:
        act_html = "—"
        if triage_writable:
            t_url = f"{TRIAGE_TICKETS_PATH}/{escape(t.ticket_id, quote=True)}/transition"
            if t.state == "open":
                act_html = (
                    f'<form class="kb-triage-inline" method="post" action="{t_url}">'
                    f'{pages.csrf_field(session.csrf)}'
                    '<input type="hidden" name="action" value="claim">'
                    '<input type="hidden" name="note" value="claimed">'
                    '<button type="submit" class="secondary">认领</button></form>'
                )
            elif t.state == "in_progress":
                act_html = (
                    f'<form class="kb-triage-inline" method="post" action="{t_url}">'
                    f'{pages.csrf_field(session.csrf)}'
                    '<input name="note" maxlength="200" placeholder="处置/消歧结论（必填）" required>'
                    '<button type="submit" name="action" value="resolve">标记已解决</button>'
                    '<button type="submit" name="action" value="dismiss" class="danger">忽略</button></form>'
                )
            else:
                act_html = (
                    f'<div class="fc-sub">{escape(t.resolution_note or "—")}</div>'
                    f'<form class="kb-triage-inline" method="post" action="{t_url}">'
                    f'{pages.csrf_field(session.csrf)}'
                    '<input type="hidden" name="action" value="reopen">'
                    '<input type="hidden" name="note" value="reopened">'
                    '<button type="submit" class="secondary">重开</button></form>'
                )
        tkt_rows.append(
            '<tr>'
            f'<td data-label="工单 / 资产"><code>{escape(t.ticket_id[:12])}</code>'
            f'<div class="fc-sub"><code>{escape(t.asset_kind)}:{escape(t.asset_id)}</code></div></td>'
            f'<td data-label="类型 / 等级"><code>{escape(t.triage_kind)}</code>'
            f'<div class="fc-sub">{escape(TRIAGE_SEVERITY_LABELS.get(t.severity, t.severity))}</div></td>'
            f'<td data-label="摘要">{escape(t.summary)}</td>'
            f'<td data-label="状态 / 认领人"><code>{escape(TRIAGE_TICKET_STATE_LABELS.get(t.state, t.state))}</code>'
            f'<div class="fc-sub">创建 <code>{escape(t.created_by)}</code> · 认领 <code>{escape(t.assignee or "—")}</code></div></td>'
            f'<td data-label="流转操作">{act_html}</td>'
            '</tr>'
        )
    tickets_section = (
        '<section class="panel table-panel kb-section" aria-label="分诊流转工单队列">'
        f'<div class="fc-count"><strong>分诊流转工单队列（共 {len(triage_tickets)} 单）</strong> · 冲突/到期/缺坐标闭环跟踪（零 PII）</div>'
        '<div class="wb-table-scroll"><table class="kb-stack-table"><thead><tr>'
        '<th scope="col">工单 / 资产</th><th scope="col">类型 / 等级</th><th scope="col">摘要</th>'
        '<th scope="col">状态 / 认领人</th><th scope="col">流转操作</th>'
        f'</tr></thead><tbody>{"".join(tkt_rows) or "<tr><td colspan=\"5\">暂无分诊流转工单。</td></tr>"}'
        '</tbody></table></div></section>'
    )
    return queues_html + chips_html + filter_html + table_html + tickets_section


def _render_places_tab(snapshot: KnowledgeSnapshot, filters: dict[str, str], page: int) -> str:
    scope = filters["scope"]
    is_community_view = scope == "community"
    source_pool = snapshot.community_places if is_community_view else snapshot.places

    query = filters["q"].casefold()
    matched: list[PlaceRecord] = []
    for p in source_pool:
        if filters["city"] and p.city != filters["city"]:
            continue
        if filters["category"] and p.category != filters["category"]:
            continue
        if scope == "lio_picks" and not p.is_lio_pick:
            continue
        if scope == "official_only" and not p.official_only:
            continue
        if scope == "wgs84_cc0" and not p.is_wgs84_cc0:
            continue
        if scope == "missing_coords" and (p.lat is not None and p.lng is not None):
            continue
        if scope == "hotels_with_card" and not (p.category == "hotel" and p.has_hotel_ops_card):
            continue
        if scope == "hotels_missing_card" and not (p.category == "hotel" and not p.has_hotel_ops_card):
            continue
        if query:
            hay = " ".join((
                p.place_id,
                p.city,
                p.city_zh,
                p.city_en,
                p.name_zh,
                p.name_en,
                " ".join(p.aliases_zh),
                " ".join(p.aliases_en),
                p.district_zh,
                p.address_zh,
            )).casefold()
            if query not in hay:
                continue
        matched.append(p)

    # Dynamic city & category dropdown options scoped strictly to active pool (no S3 bleed into official view).
    city_counts: dict[str, tuple[str, int]] = {}
    cat_counts: dict[str, int] = {}
    for p in source_pool:
        czh, c_num = city_counts.get(p.city, (p.city_zh, 0))
        city_counts[p.city] = (czh, c_num + 1)
        cat_counts[p.category] = cat_counts.get(p.category, 0) + 1
    city_opts = {
        slug: f"{label} ({slug}, {cnt})"
        for slug, (label, cnt) in sorted(city_counts.items(), key=lambda kv: (-kv[1][1], kv[0]))
    }
    cat_opts = {
        cat: f"{CATEGORY_LABELS.get(cat, cat)} ({cnt})"
        for cat, cnt in sorted(cat_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    }

    base_params = {
        "tab": "places",
        "q": filters["q"],
        "city": filters["city"],
        "category": filters["category"],
        "scope": filters["scope"],
    }
    start, end, pager_html = _render_pagination(base_params, page=page, total_items=len(matched))
    page_items = matched[start:end]

    s3_banner = (
        '<div class="kb-s3-banner" role="status">'
        '<strong>S3 社区隔离（未入官方证据层）</strong>'
        '<p>本视图仅展示隔离存放于 <code>knowledge/places/community/</code> 的社区经验线索，'
        '与官方地点库严格物理隔离，严禁直接当作官方政策或已核实事实输出给旅客。</p></div>'
        if is_community_view
        else ""
    )

    rows_html = []
    for p in page_items:
        detail_href = f"{PATH}/place/{quote(p.city, safe='')}/{quote(p.place_id, safe='')}"
        if p.is_community:
            detail_href += "?scope=community"
        badges = []
        if p.is_community:
            badges.append('<span class="pk-badge kb-badge-s3">S3 社区隔离（未入官方证据层）</span>')
        if p.is_lio_pick:
            badges.append('<span class="pk-badge kb-badge-pick">Lio\'s Pick</span>')
        if p.official_only:
            badges.append('<span class="pk-badge kb-badge-official-only">零佣金 · 官方专属</span>')
        if p.lat is None or p.lng is None:
            badges.append('<span class="pk-badge pk-badge-warn">无坐标待补</span>')
        elif p.coord_system == "WGS-84":
            if p.is_wgs84_cc0:
                badges.append('<span class="pk-badge pk-badge-neutral">WGS-84 参考 (CC0)</span>')
            else:
                badges.append('<span class="pk-badge pk-badge-danger">WGS-84 非CC0告警</span>')
        else:
            badges.append('<span class="pk-badge pk-badge-ok">含 GCJ-02</span>')
        if p.has_hotel_ops_card:
            badges.append('<span class="pk-badge pk-badge-ok">已配酒店分店卡</span>')
        dv_badge = _dual_verified_badge(p.dual_verified)
        if dv_badge:
            badges.append(dv_badge)
        lang_badge = (
            f'<span class="pk-badge pk-badge-ok">{len(p.i18n_langs)}/8 语</span>'
            if len(p.i18n_langs) >= len(SUPPORTED_LANGS)
            else f'<span class="pk-badge pk-badge-neutral">{len(p.i18n_langs)}/8 语</span>'
        )
        row_cls = ' class="kb-row-s3"' if p.is_community else ""
        rows_html.append(
            f'<tr{row_cls}>'
            f'<td data-label="地点与标识"><strong>{escape(p.name_zh)}</strong>'
            f'<div class="fc-sub">{escape(p.name_en)}</div>'
            f'<div class="fc-sub"><code>{escape(p.place_id)}</code></div>'
            f'<div class="kb-badges">{"".join(badges)}</div></td>'
            f'<td data-label="城市 / 区县">{escape(p.city_zh)}'
            f'<div class="fc-sub">{escape(p.district_zh or p.city_en)}</div></td>'
            f'<td data-label="分类">{escape(CATEGORY_LABELS.get(p.category, p.category))}'
            f'<div class="fc-sub">{escape(p.subcategory)}</div></td>'
            f'<td data-label="8 语种与核实">{lang_badge}'
            f'<div class="fc-sub">核实 {escape(p.checked_on.isoformat() if p.checked_on else "—")} · 来源 {len(p.sources)}</div></td>'
            f'<td data-label="详情"><a class="kb-detail-link" href="{escape(detail_href, quote=True)}">查看详情 →</a></td>'
            f'</tr>'
        )

    empty_msg = (
        "S3 社区隔离目录尚未入仓（0 条）。"
        if is_community_view and not snapshot.community_places
        else "没有符合筛选条件的地点记录。"
    )
    form_html = (
        f'<form class="panel kb-filters" method="get" action="{PATH}" aria-label="筛选城市与地点">'
        '<input type="hidden" name="tab" value="places">'
        f'<label>关键词<input type="search" name="q" maxlength="{MAX_QUERY_LEN}" '
        f'placeholder="中/英名、别名、ID 或区县" value="{escape(filters["q"])}"></label>'
        f'<label>城市<select name="city"><option value="">全部城市</option>'
        f'{pages.select_options(city_opts, filters["city"])}</select></label>'
        f'<label>分类<select name="category"><option value="">全部分类</option>'
        f'{pages.select_options(cat_opts, filters["category"])}</select></label>'
        f'<label>范围<select name="scope">'
        f'{pages.select_options(PLACE_SCOPE_LABELS, filters["scope"])}</select></label>'
        f'<div class="kb-filter-actions"><button type="submit">筛选</button>'
        f'<a class="kb-reset-link" href="{PATH}?tab=places">重置</a></div>'
        '</form>'
    )
    table_html = (
        '<section class="panel table-panel" aria-label="地点列表">'
        f'<div class="fc-count"><span>当前匹配 <strong>{len(matched)}</strong> 个地点'
        f'（每页 {PAGE_SIZE} 条）</span></div>'
        '<div class="wb-table-scroll"><table class="kb-stack-table"><thead><tr>'
        '<th scope="col">地点与标识</th><th scope="col">城市 / 区县</th><th scope="col">分类</th>'
        '<th scope="col">8 语种与核实</th><th scope="col">操作</th>'
        f'</tr></thead><tbody>{"".join(rows_html) or f"<tr><td colspan=\"5\">{escape(empty_msg)}</td></tr>"}'
        f'</tbody></table></div>{pager_html}</section>'
    )
    return s3_banner + form_html + table_html


def _render_bookings_tab(snapshot: KnowledgeSnapshot, filters: dict[str, str], page: int) -> str:
    query = filters["q"].casefold()
    matched: list[BookingRuleRecord] = []
    for r in snapshot.bookings:
        if filters["city"] and r.city_slug != filters["city"]:
            continue
        if filters["freshness"] and r.freshness_state != filters["freshness"]:
            continue
        if filters["official_only"] == "1" and not r.official_only:
            continue
        if query:
            hay = " ".join((
                r.rule_id,
                r.city_slug,
                r.city_zh,
                r.city_en,
                r.name_zh,
                r.name_en,
                " ".join(r.aliases),
                " ".join(r.notes_zh),
                " ".join(r.notes_en),
            )).casefold()
            if query not in hay:
                continue
        matched.append(r)

    city_counts: dict[str, tuple[str, int]] = {}
    for r in snapshot.bookings:
        czh, cnt = city_counts.get(r.city_slug, (r.city_zh, 0))
        city_counts[r.city_slug] = (czh, cnt + 1)
    city_opts = {
        slug: f"{label} ({slug}, {cnt})"
        for slug, (label, cnt) in sorted(city_counts.items(), key=lambda kv: (-kv[1][1], kv[0]))
    }

    base_params = {
        "tab": "bookings",
        "q": filters["q"],
        "city": filters["city"],
        "freshness": filters["freshness"],
        "official_only": filters["official_only"],
    }
    start, end, pager_html = _render_pagination(base_params, page=page, total_items=len(matched))
    page_items = matched[start:end]

    rows_html = []
    for r in page_items:
        detail_href = f"{PATH}/booking/{quote(r.rule_id, safe='')}"
        window_txt = f"提前 {r.window_days} 天" if r.window_days is not None else "视公告"
        if r.release_time:
            window_txt += f" · {r.release_time} 放票"
        closed_txt = (
            "/".join(WEEKDAY_LABELS.get(d.lower(), d) for d in r.closed_weekdays) + "闭馆"
            if r.closed_weekdays
            else "无固定闭馆日"
        )
        passport_txt = PASSPORT_LABELS.get(r.passport, r.passport or "—")
        badges = [_freshness_badge(r.freshness_state, r.days_remaining)]
        if r.official_only:
            badges.append('<span class="pk-badge kb-badge-official-only">零佣金 · 官方专属</span>')
        dv_badge = _dual_verified_badge(r.dual_verified)
        if dv_badge:
            badges.append(dv_badge)
        rows_html.append(
            '<tr>'
            f'<td data-label="景区与状态"><strong>{escape(r.name_zh)}</strong>'
            f'<div class="fc-sub">{escape(r.name_en)} · <code>{escape(r.rule_id)}</code></div>'
            f'<div class="kb-badges">{"".join(badges)}</div></td>'
            f'<td data-label="城市">{escape(r.city_zh)}<div class="fc-sub">{escape(r.city_en)}</div></td>'
            f'<td data-label="放票与闭馆">{escape(window_txt)}<div class="fc-sub">{escape(closed_txt)}</div></td>'
            f'<td data-label="外籍护照 / 核实">{escape(passport_txt)}'
            f'<div class="fc-sub">核实 {escape(r.checked_on.isoformat() if r.checked_on else "—")} · '
            f'到期 {escape(r.expires_on.isoformat() if r.expires_on else "—")}</div></td>'
            f'<td data-label="详情"><a class="kb-detail-link" href="{escape(detail_href, quote=True)}">查看规则 →</a></td>'
            '</tr>'
        )

    empty_msg = "官方预约规则文件尚未入仓（0 条）。" if not snapshot.bookings else "没有符合筛选条件的景区预约规则。"
    form_html = (
        f'<form class="panel kb-filters" method="get" action="{PATH}" aria-label="筛选景区预约规则">'
        '<input type="hidden" name="tab" value="bookings">'
        f'<label>关键词<input type="search" name="q" maxlength="{MAX_QUERY_LEN}" '
        f'placeholder="景区名、别名、城市或规则 ID" value="{escape(filters["q"])}"></label>'
        f'<label>城市<select name="city"><option value="">全部城市</option>'
        f'{pages.select_options(city_opts, filters["city"])}</select></label>'
        f'<label>新鲜度<select name="freshness"><option value="">全部状态</option>'
        f'{pages.select_options(FRESHNESS_LABELS, filters["freshness"])}</select></label>'
        f'<label>ADR-0018 筛选<select name="official_only"><option value="">全部渠道</option>'
        f'{pages.select_options(OFFICIAL_ONLY_LABELS, filters["official_only"])}</select></label>'
        f'<div class="kb-filter-actions"><button type="submit">筛选</button>'
        f'<a class="kb-reset-link" href="{PATH}?tab=bookings">重置</a></div>'
        '</form>'
    )
    table_html = (
        '<section class="panel table-panel" aria-label="景区预约规则列表">'
        f'<div class="fc-count"><span>当前匹配 <strong>{len(matched)}</strong> 条规则'
        '（按已过期 → 14 天内到期 → 正常排序）</span></div>'
        '<div class="wb-table-scroll"><table class="kb-stack-table"><thead><tr>'
        '<th scope="col">景区与状态</th><th scope="col">城市</th><th scope="col">放票与闭馆</th>'
        '<th scope="col">外籍护照 / 核实</th><th scope="col">操作</th>'
        f'</tr></thead><tbody>{"".join(rows_html) or f"<tr><td colspan=\"5\">{escape(empty_msg)}</td></tr>"}'
        f'</tbody></table></div>{pager_html}</section>'
    )
    return form_html + table_html


def _render_domains_tab(snapshot: KnowledgeSnapshot, filters: dict[str, str], page: int) -> str:
    query = filters["q"].casefold()
    matched: list[DomainEntryRecord] = []
    for e in snapshot.domain_entries:
        if filters["domain"] and e.domain_slug != filters["domain"]:
            continue
        if filters["city"] and filters["city"] not in e.cities:
            continue
        if filters["evidence"] and e.evidence_type != filters["evidence"]:
            continue
        if filters["freshness"] and e.freshness_state != filters["freshness"]:
            continue
        triage_f = filters.get("triage", "")
        if triage_f == "conflicts" and not e.conflicts:
            continue
        if triage_f == "recheck" and not e.needs_recheck_fields:
            continue
        if triage_f == "expiring" and e.freshness_state not in ("expired", "expiring"):
            continue
        if triage_f == "dual_verified" and e.dual_verified is not True:
            continue
        if query:
            hay = " ".join((
                e.entry_id,
                e.domain_slug,
                e.domain_label,
                e.subtopic,
                " ".join(e.cities),
                " ".join(e.tags),
                e.title_zh,
                e.title_en,
                e.summary_zh,
                e.summary_en,
                e.applicability_who,
                e.applicability_when,
                " ".join(e.applicability_conditions),
                e.applicability_text,
            )).casefold()
            if query not in hay:
                continue
        matched.append(e)

    domain_opts = {
        ds.slug: f"{ds.label} ({ds.entry_count})"
        for ds in snapshot.domain_summaries
    }
    city_counts: dict[str, int] = {}
    for e in snapshot.domain_entries:
        for c_slug in e.cities:
            city_counts[c_slug] = city_counts.get(c_slug, 0) + 1
    city_opts = {
        slug: f"{_city_names(slug)[0]} ({slug}, {cnt})"
        for slug, cnt in sorted(city_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    }

    base_params = {
        "tab": "domains",
        "q": filters["q"],
        "domain": filters["domain"],
        "city": filters["city"],
        "evidence": filters["evidence"],
        "freshness": filters["freshness"],
        "triage": filters.get("triage", ""),
    }
    start, end, pager_html = _render_pagination(base_params, page=page, total_items=len(matched))
    page_items = matched[start:end]

    rows_html = []
    for e in page_items:
        detail_href = f"{PATH}/entry/{quote(e.entry_id, safe='')}"
        badges = [
            _evidence_badge(e.evidence_type, e.source_tier),
            _freshness_badge(e.freshness_state, e.days_remaining),
        ]
        if e.official_only:
            badges.append('<span class="pk-badge kb-badge-official-only">零佣金 · 官方专属</span>')
        if e.conflicts:
            badges.append(f'<span class="pk-badge pk-badge-danger">冲突 {len(e.conflicts)} 条</span>')
        if e.needs_recheck_fields:
            badges.append(f'<span class="pk-badge pk-badge-warn">待复核 {len(e.needs_recheck_fields)} 字段</span>')
        dv_badge = _dual_verified_badge(e.dual_verified)
        if dv_badge:
            badges.append(dv_badge)
        cities_display = " / ".join(_city_names(c)[0] for c in e.cities[:4])
        if len(e.cities) > 4:
            cities_display += f" +{len(e.cities) - 4}"
        rows_html.append(
            '<tr>'
            f'<td data-label="条目标题与证据"><strong>{escape(e.title_zh)}</strong>'
            f'<div class="fc-sub">{escape(e.title_en)}</div>'
            f'<div class="fc-sub"><code>{escape(e.entry_id)}</code></div>'
            f'<div class="kb-badges">{"".join(badges)}</div></td>'
            f'<td data-label="所属领域">{escape(e.domain_label)}'
            f'<div class="fc-sub">{escape(e.subtopic)}</div></td>'
            f'<td data-label="覆盖范围">{escape(cities_display)}'
            f'<div class="fc-sub">核实 {escape(e.checked_on.isoformat() if e.checked_on else "—")} · '
            f'到期 {escape(e.expires_on.isoformat() if e.expires_on else "—")}</div></td>'
            f'<td data-label="详情"><a class="kb-detail-link" href="{escape(detail_href, quote=True)}">查看详情 →</a></td>'
            '</tr>'
        )

    notice_domains = (
        '<p class="notice" role="status"><code>knowledge/domains/</code> 尚未入仓（0 条）；'
        '当前展示 <code>knowledge/sourcing/</code> 与 <code>knowledge/visitor/entries/</code> 条目，'
        f'访客核心规则保鲜同步见 <a href="{facts_console.PATH}">cj_fact 官方事实保鲜看板</a>。</p>'
        if not snapshot.domains_dir_present
        else ""
    )
    form_html = (
        f'<form class="panel kb-filters" method="get" action="{PATH}" aria-label="筛选垂直领域知识库">'
        '<input type="hidden" name="tab" value="domains">'
        f'<label>关键词<input type="search" name="q" maxlength="{MAX_QUERY_LEN}" '
        f'placeholder="标题、摘要、标签、适用条件或 ID" value="{escape(filters["q"])}"></label>'
        f'<label>领域<select name="domain"><option value="">全部领域</option>'
        f'{pages.select_options(domain_opts, filters["domain"])}</select></label>'
        f'<label>适用城市/范围<select name="city"><option value="">全部范围</option>'
        f'{pages.select_options(city_opts, filters["city"])}</select></label>'
        f'<label>证据分层<select name="evidence"><option value="">全部证据</option>'
        f'{pages.select_options(EVIDENCE_LABELS, filters["evidence"])}</select></label>'
        f'<label>新鲜度<select name="freshness"><option value="">全部状态</option>'
        f'{pages.select_options(FRESHNESS_LABELS, filters["freshness"])}</select></label>'
        f'<label>分诊/验真<select name="triage"><option value="">全部条目</option>'
        f'{pages.select_options(DOMAIN_TRIAGE_LABELS, filters.get("triage", ""))}</select></label>'
        f'<div class="kb-filter-actions"><button type="submit">筛选</button>'
        f'<a class="kb-reset-link" href="{PATH}?tab=domains">重置</a></div>'
        '</form>'
    )
    table_html = (
        '<section class="panel table-panel" aria-label="垂直领域条目列表">'
        f'<div class="fc-count"><span>当前匹配 <strong>{len(matched)}</strong> 条'
        f'（按已过期 → 14 天内到期 → 正常排序 · 每页 {PAGE_SIZE} 条）</span></div>'
        '<div class="wb-table-scroll"><table class="kb-stack-table"><thead><tr>'
        '<th scope="col">条目标题与证据</th><th scope="col">所属领域</th>'
        '<th scope="col">覆盖范围与保鲜</th><th scope="col">操作</th>'
        f'</tr></thead><tbody>{"".join(rows_html) or "<tr><td colspan=\"4\">没有符合筛选条件的垂直域知识条目。</td></tr>"}'
        f'</tbody></table></div>{pager_html}</section>'
    )
    return notice_domains + form_html + table_html


def _render_sources_block(sources: tuple[SourceRef, ...]) -> str:
    if not sources:
        return '<p class="muted">暂无可核验的公开 HTTPS 来源链接。</p>'
    items = []
    for s in sources:
        tier_badge = f' <span class="pk-badge pk-badge-neutral">{escape(s.tier)}</span>' if s.tier else ""
        excerpt = f'<div class="fc-sub">{escape(s.excerpt)}</div>' if s.excerpt else ""
        items.append(
            '<li>'
            f'<a href="{escape(s.url, quote=True)}" target="_blank" rel="noopener noreferrer">{escape(s.label)}</a>'
            f'{tier_badge}'
            f'<div class="fc-sub"><code>{escape(s.url)}</code></div>'
            f'{excerpt}</li>'
        )
    return f'<ul class="kb-sources-list">{"".join(items)}</ul>'


def _render_place_detail(session, snapshot: KnowledgeSnapshot, place: PlaceRecord) -> Response:
    back_params = {"tab": "places", "city": place.city}
    if place.is_community:
        back_params["scope"] = "community"
    back_href = _query_url(PATH, back_params)

    s3_banner = (
        '<div class="kb-s3-banner" role="status">'
        '<strong>S3 社区隔离（未入官方证据层）</strong>'
        '<p>本记录来自社区隔离线索库，仅用于内部研判与人工核查，严禁直接作为官方政策或事实向旅客承诺。</p></div>'
        if place.is_community
        else ""
    )
    badges = [_evidence_badge(place.evidence_type, place.source_tier)]
    if place.is_community:
        badges.append('<span class="pk-badge kb-badge-s3">S3 社区隔离（未入官方证据层）</span>')
    if place.is_lio_pick:
        badges.append('<span class="pk-badge kb-badge-pick">Lio\'s Picks 推荐</span>')
    if place.official_only:
        badges.append('<span class="pk-badge kb-badge-official-only">ADR-0018 零佣金官方专属</span>')
    if place.has_hotel_ops_card:
        badges.append('<span class="pk-badge pk-badge-ok">已配酒店分店卡</span>')
    dv_badge = _dual_verified_badge(place.dual_verified, show_false=True)
    if dv_badge:
        badges.append(dv_badge)
    if place.freshness_state != "unknown":
        badges.append(_freshness_badge(place.freshness_state, place.days_remaining))

    # 8-lang badges & translation cards
    lang_badges = []
    covered_set = set(place.i18n_langs)
    for lang in SUPPORTED_LANGS:
        cls = "kb-badge-lang-ok" if lang in covered_set else "kb-badge-lang-miss"
        lang_badges.append(f'<span class="pk-badge {cls}">{escape(lang)}</span>')
    i18n_cards = []
    for pv in place.i18n_previews:
        alias_line = f'<div class="fc-sub">别名：{escape(" / ".join(pv.aliases))}</div>' if pv.aliases else ""
        intro_line = f'<div class="fc-sub">{escape(pv.intro_short)}</div>' if pv.intro_short else ""
        i18n_cards.append(
            '<div class="kb-i18n-item">'
            f'<span class="pk-badge kb-badge-lang-ok">{escape(pv.lang.upper())}</span>'
            f' <span class="fc-sub">{escape(pv.review_status)}</span>'
            f'<strong>{escape(pv.name)}</strong>{alias_line}{intro_line}</div>'
        )

    coord_label = (
        "坐标 (WGS-84 参考点，非 GCJ-02)"
        if place.coord_system == "WGS-84"
        else "坐标 (GCJ-02)"
    )
    coord_text = (
        f"{place.lat:.6f}, {place.lng:.6f}" + (f"（{place.coord_source}）" if place.coord_source else "")
        if place.lat is not None and place.lng is not None
        else "无坐标（待补全）"
    )
    booking_link_html = (
        f'<a href="{PATH}/booking/{quote(place.linked_booking_rule_id, safe="")}">查看关联官方预约规则 <code>{escape(place.linked_booking_rule_id)}</code> →</a>'
        if place.linked_booking_rule_id
        else "—"
    )
    hotel_cards_html = (
        " · ".join(
            f'<a href="{PATH}/entry/{quote(cid, safe="")}"><code>{escape(cid)}</code> →</a>'
            for cid in place.linked_hotel_card_ids
        )
        if place.linked_hotel_card_ids
        else "—"
    )
    fs = place.foreigner_signals
    fs_text = " · ".join((
        f"英文标识：{_bool_label(fs.get('english_signage'))}",
        f"境外银行卡：{_bool_label(fs.get('foreign_cards'))}",
        f"英语服务：{_bool_label(fs.get('english_service'))}",
    ))
    intro_blocks = []
    if place.intro_long_zh or place.intro_short_zh:
        intro_blocks.append(f'<div class="kb-prose"><strong>中文简介：</strong>\n{escape(place.intro_long_zh or place.intro_short_zh)}</div>')
    if place.intro_long_en or place.intro_short_en:
        intro_blocks.append(f'<div class="kb-prose"><strong>English Intro:</strong>\n{escape(place.intro_long_en or place.intro_short_en)}</div>')
    if place.editorial_reason:
        intro_blocks.append(f'<div class="kb-prose"><strong>Lio\'s Picks 推荐理由：</strong>\n{escape(place.editorial_reason)}</div>')

    body = (
        '<section class="kb">'
        f'<div class="kb-breadcrumb"><a href="{escape(back_href, quote=True)}">‹ 返回地点列表</a>'
        f'<span>·</span><a href="{PATH}">知识库全景总览</a></div>'
        '<div class="pk-heading"><div>'
        f'<div class="pk-kicker">地点详情　/　{escape(place.city_zh)} ({escape(place.city)})</div>'
        f'<h1>{escape(place.name_zh)}</h1>'
        f'<p class="muted">{escape(place.name_en)} · <code>{escape(place.place_id)}</code></p>'
        f'<div class="kb-badges">{"".join(badges)}</div>'
        '</div></div>'
        f'{s3_banner}'
        '<div class="kb-detail-grid">'
        '<section class="panel kb-detail-card"><h2>基础位置与坐标</h2><dl class="kb-dl">'
        f'<dt>分类</dt><dd>{escape(CATEGORY_LABELS.get(place.category, place.category))}'
        + (f" / {escape(place.subcategory)}" if place.subcategory else "") + '</dd>'
        f'<dt>城市 / 区县</dt><dd>{escape(place.city_zh)}（{escape(place.city_en)}）'
        + (f" · {escape(place.district_zh)}" if place.district_zh else "") + '</dd>'
        f'<dt>中文地址</dt><dd>{escape(place.address_zh or "—")}</dd>'
        f'<dt>英文地址</dt><dd>{escape(place.address_en or "—")}</dd>'
        f'<dt>最近地铁</dt><dd>{escape(place.nearest_metro or "—")}</dd>'
        f'<dt>{escape(coord_label)}</dt><dd><code>{escape(coord_text)}</code></dd>'
        f'<dt>中英文别名</dt><dd>{escape(" / ".join((*place.aliases_zh, *place.aliases_en)) or "—")}</dd>'
        '</dl></section>'
        '<section class="panel kb-detail-card"><h2>营业、票务与合规元数据</h2><dl class="kb-dl">'
        f'<dt>营业时间</dt><dd>{escape(place.hours_zh or "—")}</dd>'
        f'<dt>票务与预约</dt><dd>{escape(place.ticket_summary or "—")}</dd>'
        f'<dt>购票渠道</dt><dd>{escape(place.ticket_booking_channel or "—")}</dd>'
        f'<dt>关联预约规则</dt><dd>{booking_link_html}</dd>'
        f'<dt>关联酒店分店卡</dt><dd>{hotel_cards_html}</dd>'
        f'<dt>外宾友好信号</dt><dd>{escape(fs_text)}</dd>'
        f'<dt>建议时长 / 时段</dt><dd>{escape(f"{place.visit_minutes} 分钟" if place.visit_minutes else "—")}'
        + (f" · {escape(place.best_time_zh)}" if place.best_time_zh else "") + '</dd>'
        f'<dt>核实与复核</dt><dd>核实 {escape(place.checked_on.isoformat() if place.checked_on else "—")} · '
        f'到期 {escape(place.expires_on.isoformat() if place.expires_on else "—")} · 置信度 {escape(place.confidence)}</dd>'
        f'<dt>来源文件</dt><dd><code>{escape(place.source_file)}</code></dd>'
        '</dl></section>'
        '</div>'
        '<section class="panel kb-detail-card kb-section">'
        f'<h2>8 语种覆盖与译文预览（{len(place.i18n_langs)} / {len(SUPPORTED_LANGS)}）</h2>'
        f'<div class="kb-badges">{"".join(lang_badges)}</div>'
        f'<div class="kb-i18n-grid">{"".join(i18n_cards) or "<p class=\"muted\">暂无译文条目。</p>"}</div>'
        '</section>'
        + (
            '<section class="panel kb-detail-card kb-section"><h2>简介与核验备注</h2>'
            + "".join(intro_blocks)
            + (f'<p class="muted"><strong>适用说明：</strong>{escape(place.applicability)}</p>' if place.applicability else "")
            + (f'<p class="muted"><strong>内部备注：</strong>{escape(place.notes)}</p>' if place.notes else "")
            + (f'<p class="muted"><strong>审核记录：</strong>{escape(place.review_status)} {escape(place.review_note)}</p>' if (place.review_status or place.review_note) else "")
            + '</section>'
            if (intro_blocks or place.applicability or place.notes or place.review_status or place.review_note)
            else ""
        )
        + '<section class="panel kb-detail-card kb-section"><h2>可溯源官方 / 公开外链</h2>'
        f'{_render_sources_block(place.sources)}</section>'
        '</section>'
    )
    return pages.page(f"{place.name_zh} · 知识库全景", body, session=session)


def _render_booking_detail(session, rule: BookingRuleRecord) -> Response:
    back_href = _query_url(PATH, {"tab": "bookings", "city": rule.city_slug})
    badges = [_freshness_badge(rule.freshness_state, rule.days_remaining)]
    if rule.official_only:
        badges.append('<span class="pk-badge kb-badge-official-only">ADR-0018 零佣金官方专属 (partner_links=false)</span>')
    dv_badge = _dual_verified_badge(rule.dual_verified, show_false=True)
    if dv_badge:
        badges.append(dv_badge)

    closed_txt = (
        "、".join(WEEKDAY_LABELS.get(d.lower(), d) for d in rule.closed_weekdays)
        if rule.closed_weekdays
        else "无固定闭馆日"
    )
    channel_html = escape(rule.official_channel_zh or rule.official_channel_en or "—")
    if rule.official_channel_url:
        channel_html = (
            f'<a href="{escape(rule.official_channel_url, quote=True)}" target="_blank" '
            f'rel="noopener noreferrer">{channel_html}</a> '
            f'<div class="fc-sub"><code>{escape(rule.official_channel_url)}</code></div>'
        )

    def _ul(items: tuple[str, ...]) -> str:
        if not items:
            return '<p class="muted">—</p>'
        return '<ul class="kb-list">' + "".join(f"<li>{escape(x)}</li>" for x in items) + "</ul>"

    body = (
        '<section class="kb">'
        f'<div class="kb-breadcrumb"><a href="{escape(back_href, quote=True)}">‹ 返回景区预约规则</a>'
        f'<span>·</span><a href="{PATH}">知识库全景总览</a></div>'
        '<div class="pk-heading"><div>'
        f'<div class="pk-kicker">官方景区预约规则　/　{escape(rule.city_zh)} ({escape(rule.city_slug)})</div>'
        f'<h1>{escape(rule.name_zh)}</h1>'
        f'<p class="muted">{escape(rule.name_en)} · <code>{escape(rule.rule_id)}</code></p>'
        f'<div class="kb-badges">{"".join(badges)}</div>'
        '</div></div>'
        '<section class="panel kb-detail-card kb-section"><h2>核心放票与入园规则</h2><dl class="kb-dl">'
        f'<dt>预约要求</dt><dd>{escape(REQUIREMENT_LABELS.get(rule.requirement, rule.requirement or "—"))}</dd>'
        f'<dt>提前放票天数</dt><dd>{escape(f"提前 {rule.window_days} 天" if rule.window_days is not None else "视官方公告")}</dd>'
        f'<dt>每日放票时间</dt><dd><code>{escape(rule.release_time or "—")}</code></dd>'
        f'<dt>外籍护照规则</dt><dd>{escape(PASSPORT_LABELS.get(rule.passport, rule.passport or "—"))}</dd>'
        f'<dt>每周闭馆日</dt><dd>{escape(closed_txt)}</dd>'
        f'<dt>节假日开放</dt><dd>{escape(_bool_label(rule.open_on_public_holidays))}</dd>'
        f'<dt>官方直连渠道</dt><dd>{channel_html}</dd>'
        f'<dt>别名</dt><dd>{escape(" / ".join(rule.aliases) or "—")}</dd>'
        f'<dt>核实与复核</dt><dd>核实 {escape(rule.checked_on.isoformat() if rule.checked_on else "—")} · '
        f'到期 {escape(rule.expires_on.isoformat() if rule.expires_on else "—")} · 来源文件 <code>{escape(rule.source_file)}</code></dd>'
        '</dl></section>'
        '<div class="kb-detail-grid">'
        f'<section class="panel kb-detail-card"><h2>中文限购与须知</h2><h3>限购与爽约规则</h3>{_ul(rule.limits_zh)}'
        f'<h3>游览与开放提示</h3>{_ul(rule.notes_zh)}</section>'
        f'<section class="panel kb-detail-card"><h2>English Limits &amp; Notes</h2><h3>Limits</h3>{_ul(rule.limits_en)}'
        f'<h3>Notes</h3>{_ul(rule.notes_en)}</section>'
        '</div>'
        '<section class="panel kb-detail-card kb-section"><h2>官方核验来源链接</h2>'
        f'{_render_sources_block(rule.sources)}</section>'
        '</section>'
    )
    return pages.page(f"{rule.name_zh} · 预约规则", body, session=session)


def _render_entry_detail(session, entry: DomainEntryRecord) -> Response:
    back_href = _query_url(PATH, {"tab": "domains", "domain": entry.domain_slug})
    badges = [
        _evidence_badge(entry.evidence_type, entry.source_tier),
        _freshness_badge(entry.freshness_state, entry.days_remaining),
        f'<span class="pk-badge pk-badge-neutral">置信度 {escape(entry.confidence)}</span>',
    ]
    if entry.official_only:
        badges.append('<span class="pk-badge kb-badge-official-only">ADR-0018 零佣金官方专属</span>')
    dv_badge = _dual_verified_badge(entry.dual_verified, show_false=True)
    if dv_badge:
        badges.append(dv_badge)
    if is_temporary_announcement(entry.checked_on, entry.expires_on, entry.update_cadence):
        badges.append('<span class="pk-badge kb-badge-temp-notice">临时公告 · 严禁超期沿用</span>')
    if entry.compliance_boundary:
        badges.append(f'<span class="pk-badge pk-badge-neutral">{escape(entry.compliance_boundary)}</span>')

    def _ul(items: tuple[str, ...]) -> str:
        if not items:
            return '<p class="muted">—</p>'
        return '<ul class="kb-list">' + "".join(f"<li>{escape(x)}</li>" for x in items) + "</ul>"

    cities_txt = " / ".join(f"{_city_names(c)[0]} ({c})" for c in entry.cities)
    visitor_banner = (
        f'<p class="notice" role="status">本条目同步纳入 <code>cj_fact</code> 官方规则集，'
        f'可前往 <a href="{facts_console.PATH}">官方事实保鲜看板</a> 查看宽限期与复核登记。</p>'
        if entry.source_kind == "visitor"
        else ""
    )

    recheck_html = ""
    if entry.needs_recheck_fields or entry.conflicts:
        parts = []
        if entry.needs_recheck_fields:
            parts.append(f'<p><strong>待复核字段（needs_recheck_fields）：</strong><code>{escape(", ".join(entry.needs_recheck_fields))}</code></p>')
        if entry.conflicts:
            parts.append(f'<p><strong>待消歧冲突（conflicts）：</strong></p>{_ul(entry.conflicts)}')
        recheck_html = (
            '<section class="panel kb-detail-card kb-section">'
            '<h2>治理与复核提示</h2>' + "".join(parts) + '</section>'
        )

    sf_html = ""
    if entry.structured_facts:
        pretty = json.dumps(entry.structured_facts, ensure_ascii=False, indent=2)
        sf_html = (
            '<section class="panel kb-detail-card kb-section">'
            f'<h2>结构化事实字段（structured_facts）</h2><pre class="kb-pre">{escape(pretty)}</pre></section>'
        )

    body = (
        '<section class="kb">'
        f'<div class="kb-breadcrumb"><a href="{escape(back_href, quote=True)}">‹ 返回垂直知识库</a>'
        f'<span>·</span><a href="{PATH}">知识库全景总览</a></div>'
        '<div class="pk-heading"><div>'
        f'<div class="pk-kicker">垂直领域知识条目　/　{escape(entry.domain_label)}</div>'
        f'<h1>{escape(entry.title_zh)}</h1>'
        f'<p class="muted">{escape(entry.title_en)} · <code>{escape(entry.entry_id)}</code></p>'
        f'<div class="kb-badges">{"".join(badges)}</div>'
        '</div></div>'
        f'{visitor_banner}'
        '<section class="panel kb-detail-card kb-section"><h2>双语正文摘要</h2>'
        f'<div class="kb-prose"><strong>中文摘要：</strong>\n{escape(entry.summary_zh or "—")}</div>'
        f'<div class="kb-prose"><strong>English Summary:</strong>\n{escape(entry.summary_en or "—")}</div>'
        '</section>'
        '<div class="kb-detail-grid">'
        '<section class="panel kb-detail-card"><h2>适用条件与局限</h2><dl class="kb-dl">'
        f'<dt>适用人群 (who)</dt><dd>{escape(entry.applicability_who or "—")}</dd>'
        f'<dt>适用时段 (when)</dt><dd>{escape(entry.applicability_when or "—")}</dd>'
        f'<dt>前提条件</dt><dd>{_ul(entry.applicability_conditions)}</dd>'
        f'<dt>边界与局限</dt><dd>{_ul(entry.applicability_limitations)}</dd>'
        + (f'<dt>补充说明</dt><dd>{escape(entry.applicability_text)}</dd>' if entry.applicability_text else "")
        + '</dl></section>'
        '<section class="panel kb-detail-card"><h2>元数据与保鲜周期</h2><dl class="kb-dl">'
        f'<dt>所属领域 / 子主题</dt><dd>{escape(entry.domain_label)} · <code>{escape(entry.subtopic or "—")}</code></dd>'
        f'<dt>覆盖城市 / 范围</dt><dd>{escape(cities_txt)}</dd>'
        f'<dt>标签</dt><dd>{escape(", ".join(entry.tags) or "—")}</dd>'
        f'<dt>数据包 / 文件</dt><dd><code>{escape(entry.pack_id)}</code> · <code>{escape(entry.source_file)}</code></dd>'
        f'<dt>更新周期</dt><dd>{escape(entry.update_cadence or "—")}</dd>'
        f'<dt>核实日期</dt><dd><time>{escape(entry.checked_on.isoformat() if entry.checked_on else "—")}</time></dd>'
        f'<dt>复核到期</dt><dd><time>{escape(entry.expires_on.isoformat() if entry.expires_on else "—")}</time></dd>'
        '</dl></section>'
        '</div>'
        '<div class="kb-detail-grid">'
        f'<section class="panel kb-detail-card"><h2>操作步骤（中文）</h2>{_ul(entry.steps_zh)}</section>'
        f'<section class="panel kb-detail-card"><h2>Actionable Steps (EN)</h2>{_ul(entry.steps_en)}</section>'
        '</div>'
        '<section class="panel kb-detail-card kb-section"><h2>避坑清单与风险提示</h2>'
        f'{_ul(entry.pitfalls)}</section>'
        f'{recheck_html}'
        f'{sf_html}'
        '<section class="panel kb-detail-card kb-section"><h2>原始核验来源链接</h2>'
        f'{_render_sources_block(entry.sources)}</section>'
        '</section>'
    )
    return pages.page(f"{entry.title_zh} · 知识库条目", body, session=session)


def build_summary_payload(snapshot: KnowledgeSnapshot) -> dict[str, Any]:
    """Build strictly PII-free JSON monitoring summary for `/admin/knowledge/summary.json` (v1.2 backward-compatible)."""
    alerts: list[dict[str, Any]] = []
    for p in snapshot.places:
        if p.freshness_state in ("expired", "expiring"):
            alerts.append({
                "kind": "place",
                "id": p.place_id,
                "city": p.city,
                "title_zh": p.name_zh,
                "state": p.freshness_state,
                "severity": _expiring_severity(p.freshness_state, p.days_remaining),
                "is_temporary_announcement": is_temporary_announcement(p.checked_on, p.expires_on),
                "expires_on": p.expires_on.isoformat() if p.expires_on else None,
                "days_remaining": p.days_remaining,
            })
    for r in snapshot.bookings:
        if r.freshness_state in ("expired", "expiring"):
            alerts.append({
                "kind": "booking",
                "id": r.rule_id,
                "city": r.city_slug,
                "title_zh": r.name_zh,
                "state": r.freshness_state,
                "severity": _expiring_severity(r.freshness_state, r.days_remaining),
                "is_temporary_announcement": is_temporary_announcement(r.checked_on, r.expires_on),
                "expires_on": r.expires_on.isoformat() if r.expires_on else None,
                "days_remaining": r.days_remaining,
            })
    for e in snapshot.domain_entries:
        if e.freshness_state in ("expired", "expiring"):
            alerts.append({
                "kind": "domain_entry",
                "id": e.entry_id,
                "domain": e.domain_slug,
                "title_zh": e.title_zh,
                "state": e.freshness_state,
                "severity": _expiring_severity(e.freshness_state, e.days_remaining),
                "is_temporary_announcement": is_temporary_announcement(e.checked_on, e.expires_on, e.update_cadence),
                "expires_on": e.expires_on.isoformat() if e.expires_on else None,
                "days_remaining": e.days_remaining,
            })
    state_rank = {"expired": 0, "expiring": 1}
    alerts.sort(key=lambda a: (state_rank[a["state"]], a["days_remaining"] if a["days_remaining"] is not None else 9999, a["id"]))

    conflict_items: list[dict[str, Any]] = []
    field_counts: Counter[str] = Counter()
    for e in snapshot.domain_entries:
        for fn in e.needs_recheck_fields:
            field_counts[fn] += 1
        if e.conflicts:
            conflict_items.append({
                "kind": "domain_entry",
                "id": e.entry_id,
                "domain": e.domain_slug,
                "conflicts_count": len(e.conflicts),
                "expires_on": e.expires_on.isoformat() if e.expires_on else None,
            })
    for p in snapshot.places:
        if p.conflicts:
            conflict_items.append({
                "kind": "place",
                "id": p.place_id,
                "city": p.city,
                "conflicts_count": len(p.conflicts),
                "expires_on": p.expires_on.isoformat() if p.expires_on else None,
            })
    for r in snapshot.bookings:
        if r.conflicts:
            conflict_items.append({
                "kind": "booking",
                "id": r.rule_id,
                "city": r.city_slug,
                "conflicts_count": len(r.conflicts),
                "expires_on": r.expires_on.isoformat() if r.expires_on else None,
            })
    conflict_items.sort(
        key=lambda x: (-x["conflicts_count"], x["kind"], x.get("domain") or x.get("city") or "", x["id"])
    )

    return {
        "version": "g2c-knowledge-summary.1",
        "schema_revision": "1.2",
        "as_of": snapshot.today.isoformat(),
        "counts": dict(snapshot.counts),
        "triage_summary": {
            "urgent_expiring_14d": alerts[:100],
            "conflicts": conflict_items[:100],
            "top_recheck_fields": [
                {"field": fname, "entries_count": cnt}
                for fname, cnt in field_counts.most_common(12)
            ],
        },
        "domains_index": {
            "present": snapshot.domains_index.present,
            "status": snapshot.domains_index.status,
            "corpus_sha256_prefix": snapshot.domains_index.corpus_sha256[:16]
            if snapshot.domains_index.corpus_sha256
            else None,
            "total_files": snapshot.domains_index.total_files,
            "total_entries": snapshot.domains_index.total_entries,
        },
        "i18n_langs_loaded": list(snapshot.i18n_langs_loaded),
        "cities": [
            {
                "slug": cs.slug,
                "name_zh": cs.name_zh,
                "name_en": cs.name_en,
                "places": cs.places_count,
                "wgs84_coords": cs.wgs84_coords_count,
                "wgs84_cc0": cs.wgs84_cc0_count,
                "wgs84_non_cc0": cs.wgs84_non_cc0_count,
                "gcj02_coords": cs.gcj02_coords_count,
                "wgs84_pct": cs.wgs84_coverage_pct,
                "hotels": cs.hotels_count,
                "hotel_cards_covered": cs.hotel_cards_covered_count,
                "hotel_cards_pct": cs.hotel_cards_coverage_pct,
                "lio_picks": cs.lio_picks_count,
                "official_only": cs.official_only_count,
                "missing_coords": cs.missing_coords_count,
                "community_isolated": cs.community_count,
                "bookings": cs.bookings_count,
                "i18n_8lang_pct": cs.i18n_8lang_pct,
            }
            for cs in snapshot.city_summaries
        ],
        "domains": [
            {
                "slug": ds.slug,
                "label": ds.label,
                "source_kind": ds.source_kind,
                "files": ds.file_count,
                "entries": ds.entry_count,
                "official_fact": ds.official_fact_count,
                "community_experience": ds.community_experience_count,
                "expired": ds.expired_count,
                "expiring_14d": ds.expiring_count,
            }
            for ds in snapshot.domain_summaries
        ],
        "expiring_alerts": alerts[:200],
        "warnings": list(snapshot.warnings),
    }


def _parse_page_param(raw: str) -> int:
    if not raw:
        return 1
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 6:
        raise HTTPException(400, "分页参数无效。")
    val = int(raw)
    if val < 1 or val > MAX_PAGE:
        raise HTTPException(400, "分页参数无效。")
    return val


def register_knowledge_console(
    app: FastAPI,
    auth: Auth,
    *,
    knowledge_root: Path | None = None,
    fact_dir: Path | None = None,
    origin: str | None = None,
    triage_store: KbTriageStore | None = None,
) -> None:
    """Attach `/admin/knowledge*` panoramic read-only routes + controlled triage ticket routes."""
    from .app import read_form, session_token

    def _require_access(request: Request) -> tuple[Any, float]:
        with auth.store.locked():
            session = auth.require_session(session_token(request), roles=KNOWLEDGE_READ_ROLES)
            now = auth.clock()
        return session, now

    def _record_view_and_load(session: Any, now: float) -> KnowledgeSnapshot:
        with auth.store.locked():
            auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username))
        today = date.fromisoformat(china_today(now))
        return load_knowledge_snapshot(today, knowledge_root=knowledge_root, fact_dir=fact_dir)

    @app.get(PATH)
    def knowledge_hub(request: Request) -> Response:
        session, now = _require_access(request)
        params = request.query_params
        if len(params.multi_items()) != len(params):
            raise HTTPException(400, "筛选参数有误。")
        raw_tab = params.get("tab", "").strip()
        tab = raw_tab or "overview"
        if tab not in TABS:
            raise HTTPException(400, "筛选参数有误。")

        tab_allowed = {
            "overview": {"tab"},
            "triage": {"tab", "queue", "q", "city", "domain", "field", "severity", "page"},
            "places": {"tab", "q", "city", "category", "scope", "page"},
            "bookings": {"tab", "q", "city", "freshness", "official_only", "page"},
            "domains": {"tab", "q", "domain", "city", "evidence", "freshness", "triage", "page"},
        }[tab]
        if set(params) - tab_allowed:
            raise HTTPException(400, "筛选参数有误。")

        q = params.get("q", "").strip()
        if len(q) > MAX_QUERY_LEN or "\0" in q:
            raise HTTPException(400, "筛选参数有误。")
        page = _parse_page_param(params.get("page", "").strip()) if "page" in tab_allowed else 1

        city = params.get("city", "").strip()
        category = params.get("category", "").strip()
        scope = params.get("scope", "").strip()
        domain = params.get("domain", "").strip()
        evidence = params.get("evidence", "").strip()
        freshness = params.get("freshness", "").strip()
        official_only = params.get("official_only", "").strip()
        queue = params.get("queue", "").strip()
        field_filter = params.get("field", "").strip()
        severity = params.get("severity", "").strip()
        domain_triage = params.get("triage", "").strip()

        if scope and scope not in PLACE_SCOPE_LABELS:
            raise HTTPException(400, "筛选参数有误。")
        if freshness and freshness not in FRESHNESS_LABELS:
            raise HTTPException(400, "筛选参数有误。")
        if official_only and official_only not in OFFICIAL_ONLY_LABELS:
            raise HTTPException(400, "筛选参数有误。")
        if evidence and evidence not in EVIDENCE_LABELS:
            raise HTTPException(400, "筛选参数有误。")
        if queue and queue not in TRIAGE_QUEUES:
            raise HTTPException(400, "筛选参数有误。")
        if severity and severity not in TRIAGE_SEVERITY_LABELS:
            raise HTTPException(400, "筛选参数有误。")
        if domain_triage and domain_triage not in DOMAIN_TRIAGE_LABELS:
            raise HTTPException(400, "筛选参数有误。")
        if field_filter and not FIELD_RE.fullmatch(field_filter):
            raise HTTPException(400, "筛选参数有误。")
        if city and not SLUG_RE.fullmatch(city):
            raise HTTPException(400, "筛选参数有误。")
        if category and not SLUG_RE.fullmatch(category):
            raise HTTPException(400, "筛选参数有误。")
        if domain and not SLUG_RE.fullmatch(domain):
            raise HTTPException(400, "筛选参数有误。")

        today = date.fromisoformat(china_today(now))
        snapshot = load_knowledge_snapshot(today, knowledge_root=knowledge_root, fact_dir=fact_dir)

        if tab == "triage":
            valid_cities = {cs.slug for cs in snapshot.city_summaries} | {
                c for e in snapshot.domain_entries for c in e.cities
            }
            valid_domains = {ds.slug for ds in snapshot.domain_summaries} | {"bookings", "places"}
            if city and city not in valid_cities:
                raise HTTPException(400, "筛选参数有误。")
            if domain and domain not in valid_domains:
                raise HTTPException(400, "筛选参数有误。")
            tickets: tuple[KbTriageTicket, ...] = ()
            if triage_store is not None:
                with auth.store.locked(), triage_store._lock:
                    tickets = triage_store.list_tickets(limit=100)
            content = _render_triage_tab(
                session,
                snapshot,
                {
                    "queue": queue or "expiring_14d",
                    "q": q,
                    "city": city,
                    "domain": domain,
                    "field": field_filter,
                    "severity": severity,
                },
                page,
                triage_tickets=tickets,
                triage_writable=(
                    triage_store is not None
                    and origin is not None
                    and session.role in KNOWLEDGE_TRIAGE_WRITE_ROLES
                ),
            )
        elif tab == "places":
            pool = snapshot.community_places if scope == "community" else snapshot.places
            valid_cities = {p.city for p in pool}
            valid_cats = {p.category for p in pool}
            if city and city not in valid_cities:
                raise HTTPException(400, "筛选参数有误。")
            if category and category not in valid_cats:
                raise HTTPException(400, "筛选参数有误。")
            content = _render_places_tab(
                snapshot,
                {"q": q, "city": city, "category": category, "scope": scope},
                page,
            )
        elif tab == "bookings":
            valid_cities = {r.city_slug for r in snapshot.bookings}
            if city and city not in valid_cities:
                raise HTTPException(400, "筛选参数有误。")
            content = _render_bookings_tab(
                snapshot,
                {"q": q, "city": city, "freshness": freshness, "official_only": official_only},
                page,
            )
        elif tab == "domains":
            valid_domains = {ds.slug for ds in snapshot.domain_summaries}
            valid_cities = {c for e in snapshot.domain_entries for c in e.cities}
            if domain and domain not in valid_domains:
                raise HTTPException(400, "筛选参数有误。")
            if city and city not in valid_cities:
                raise HTTPException(400, "筛选参数有误。")
            content = _render_domains_tab(
                snapshot,
                {
                    "q": q,
                    "domain": domain,
                    "city": city,
                    "evidence": evidence,
                    "freshness": freshness,
                    "triage": domain_triage,
                },
                page,
            )
        else:
            content = _render_overview_tab(snapshot)

        with auth.store.locked():
            auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username))
        body = f'<section class="kb">{_render_header_and_tabs(snapshot, tab)}{content}</section>'
        return pages.page("知识库全景", body, session=session)

    if triage_store is not None and origin is not None:
        @app.post(TRIAGE_TICKETS_PATH)
        async def knowledge_triage_create(request: Request) -> Response:
            fields = await read_form(
                request, origin,
                ("asset_kind", "asset_id", "city_slug", "triage_kind", "severity", "summary", "csrf"),
            )
            token = session_token(request)

            def execute() -> Response:
                rejection: Exception | None = None
                with auth.store.locked():
                    session = auth.require_session(token, csrf=fields["csrf"])
                try:
                    triage_store.create_ticket(
                        auth, session.username, session.role,
                        asset_kind=fields["asset_kind"],
                        asset_id=fields["asset_id"],
                        city_slug=fields["city_slug"],
                        triage_kind=fields["triage_kind"],
                        severity=fields["severity"],
                        summary=fields["summary"],
                    )
                except AccessDenied as exc:
                    rejection = exc
                except KbTriageError as exc:
                    rejection = HTTPException(400, f"创建分诊工单失败：{exc}")
                if rejection is not None:
                    raise rejection
                return RedirectResponse(f"{PATH}?tab=triage", status_code=303)

            return await to_thread(execute)

        @app.post(TRIAGE_TICKETS_PATH + "/{ticket_id}/transition")
        async def knowledge_triage_transition(ticket_id: str, request: Request) -> Response:
            fields = await read_form(request, origin, ("action", "note", "csrf"))
            token = session_token(request)

            def execute() -> Response:
                # Auth ALWAYS runs before validating path ticket_id format.
                rejection: Exception | None = None
                with auth.store.locked():
                    session = auth.require_session(token, csrf=fields["csrf"])
                try:
                    triage_store.transition_ticket(
                        auth, session.username, session.role,
                        ticket_id, fields["action"].strip(), fields["note"],
                    )
                except AccessDenied as exc:
                    rejection = exc
                except KbTriageConflict as exc:
                    rejection = HTTPException(409, f"分诊工单状态冲突：{exc}")
                except KbTriageError as exc:
                    status_code = 404 if str(exc) == "ticket_not_found" else 400
                    rejection = HTTPException(status_code, f"分诊工单流转失败：{exc}")
                if rejection is not None:
                    raise rejection
                return RedirectResponse(f"{PATH}?tab=triage", status_code=303)

            return await to_thread(execute)

    @app.get(SUMMARY_JSON_PATH)
    def knowledge_summary_json(request: Request) -> Response:
        session, now = _require_access(request)
        if len(request.query_params) > 0:
            raise HTTPException(400, "不支持的查询参数。")
        snapshot = _record_view_and_load(session, now)
        return JSONResponse(build_summary_payload(snapshot))

    @app.get(PATH + "/place/{city}/{place_id}")
    def knowledge_place_detail(request: Request, city: str, place_id: str) -> Response:
        session, now = _require_access(request)
        params = request.query_params
        if len(params.multi_items()) != len(params) or set(params) - {"scope"}:
            raise HTTPException(400, "筛选参数有误。")
        scope = params.get("scope", "").strip()
        if scope not in ("", "official", "community"):
            raise HTTPException(400, "筛选参数有误。")
        if not SLUG_RE.fullmatch(city) or not ID_RE.fullmatch(place_id):
            raise HTTPException(404, "未找到该地点记录。")
        snapshot = _record_view_and_load(session, now)

        target: PlaceRecord | None = None
        if scope == "community":
            target = next((p for p in snapshot.community_places if p.city == city and p.place_id == place_id), None)
        else:
            target = next((p for p in snapshot.places if p.city == city and p.place_id == place_id), None)
            if target is None and scope == "":
                target = next((p for p in snapshot.community_places if p.city == city and p.place_id == place_id), None)
        if target is None:
            raise HTTPException(404, "未找到该地点记录。")
        return _render_place_detail(session, snapshot, target)

    @app.get(PATH + "/booking/{rule_id}")
    def knowledge_booking_detail(request: Request, rule_id: str) -> Response:
        session, now = _require_access(request)
        if len(request.query_params) > 0:
            raise HTTPException(400, "不支持的查询参数。")
        if not ID_RE.fullmatch(rule_id):
            raise HTTPException(404, "未找到该景区预约规则。")
        snapshot = _record_view_and_load(session, now)
        rule = next((r for r in snapshot.bookings if r.rule_id == rule_id), None)
        if rule is None:
            raise HTTPException(404, "未找到该景区预约规则。")
        return _render_booking_detail(session, rule)

    @app.get(PATH + "/entry/{entry_id}")
    def knowledge_entry_detail(request: Request, entry_id: str) -> Response:
        session, now = _require_access(request)
        if len(request.query_params) > 0:
            raise HTTPException(400, "不支持的查询参数。")
        if not ID_RE.fullmatch(entry_id):
            raise HTTPException(404, "未找到该知识条目。")
        snapshot = _record_view_and_load(session, now)
        entry = next((e for e in snapshot.domain_entries if e.entry_id == entry_id), None)
        if entry is None:
            raise HTTPException(404, "未找到该知识条目。")
        return _render_entry_detail(session, entry)
