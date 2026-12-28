"""Lio Harness 2.0 controlled commerce tools (ADR-0018 Wave C4a).

Kept cleanly mountable without modifying existing non-commercial lio_harness behavior.
Exposes 4 tools matching lio_harness.tools OpenAI function-calling schema conventions:
  - commerce.search_offers
  - commerce.quote
  - commerce.propose_purchase
  - commerce.request_human_service

Hard invariants (fail-closed by default):
  1. All commercial switches default off via CommerceSwitches / CapabilityRegistry.
  2. Look-to-Book hard guard blocks vague/open-chat searches before calling any upstream adapter.
  3. officialOnly venues (Palace Museum, National Museum, Tian'anmen, Shaanxi History Museum, etc.)
     always return official booking guidance with zero ticket-sniping or affiliate proposals.
  4. Ranking delegates strictly to commerce.ranking (zero commission/margin bias) and returns a
     structured primary + distinct alternative with seller/MoR/quote-time/partner disclosures.
  5. commerce.propose_purchase ONLY proposes (requires_explicit_user_confirmation=True); it never
     charges, books, bypasses confirmation, bundles unlicensed core travel categories, or retries
     over an UNKNOWN timeout order.
  6. commerce.request_human_service aligns with SERVICE-REQUEST@1, enforces per-visit user fees
     only, rejects hospital kickbacks/referral fees and diagnosis/medication advice, and blocks PII.
  7. Zero passport numbers, DOB, card PANs, or CVVs may enter inputs, outputs, logs, or LLM context.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
import json
import os
import re
from typing import Any, Callable, Literal, Mapping, Sequence

from .affiliate.links import UnsafeDestinationError, match_official_only
from .disclosure import (
    Quote,
    QuoteExpiredError,
    build_disclosure_snapshot,
    split_checkout_cart,
    validate_quote_freshness,
)
from .orders.pii_guard import SensitiveDataError
from .orders.repository import OrderRepository
from .orders.state_machine import OrderStatus
from .ranking import assert_no_commerce_pii, select_primary_and_alternative
from .registry import (
    CapabilityRegistry,
    CommerceSwitches,
    LegalEntity,
)

SEARCH_OFFERS = 'commerce.search_offers'
QUOTE = 'commerce.quote'
PROPOSE_PURCHASE = 'commerce.propose_purchase'
REQUEST_HUMAN_SERVICE = 'commerce.request_human_service'

COMMERCE_TOOL_NAMES: tuple[str, ...] = (
    SEARCH_OFFERS,
    QUOTE,
    PROPOSE_PURCHASE,
    REQUEST_HUMAN_SERVICE,
)

_VAGUE_TOKENS: frozenset[str] = frozenset((
    '*', 'any', 'anywhere', 'all', 'tbd', 'unknown', 'something', 'somewhere',
    'china', 'cn', 'mainland china', '中国', '全国', '随便', '任意', '不确定', '看看',
))
_CN_MAINLAND_DEVICE_MARKERS = ('ch/a', 'cn_mainland', 'mainland_china', 'china_mainland', 'cn-mainland', '国行')
_CLIENT_REQ_ID_RE = re.compile(r'^[A-Za-z0-9_.:-]{1,128}$')
_SERVICE_REQ_ID_RE = re.compile(r'^[A-Za-z0-9_-]{1,128}$')
_ISO_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')

_HOSPITAL_KICKBACK_RE = re.compile(
    r'(?i)(?:'
    r'hospital[_\s-]*(?:commission|rebate|kickback|referral|cut|fee)|'
    r'doctor[_\s-]*(?:commission|rebate|kickback|referral|cut|fee)|'
    r'referral[_\s-]*fee|'
    r'revenue[_\s-]*share|'
    r'(?<![A-Za-z])rebate(?:[_\s-]*(?:rate|bps|pct|amount|fee))?(?![A-Za-z])|'
    r'rebate[_\s-]*(?:rate|bps|pct|amount|fee)|'
    r'commission[_\s-]*(?:rate|bps)?|'
    r'margin[_\s-]*bps|'
    r'kickback|'
    r'医院返佣|医院回扣|医院提成|医院返点|返佣|返点|回扣|提成|介绍费|转诊费|推荐费|挂号提成'
    r')'
)
_MEDICAL_DIAGNOSIS_RE = re.compile(
    r'(?i)(?:'
    r'\bdiagnos(?:e|is|es|tic)\b|\bprescrib(?:e|ed|ing|ption)\b|\bdosage\b|'
    r'\bmedication\s+advice\b|\bdrug\s+advice\b|\btreatment\s+guarantee\b|\bcure\s+rate\b|'
    r'疾病诊断|诊断建议|帮我诊断|确诊|开处方|开药|用药建议|药物剂量|服药剂量|'
    r'请推荐.*药|吃什么药|疗效承诺|保证治好|保证治愈|包治'
    r')'
)
_NON_TICKET_ANCILLARY_CATEGORIES: frozenset[str] = frozenset(('hotel', 'transfer', 'luggage_delivery'))
_TICKET_INTENT_RE = re.compile(
    r'(?i)(?:门票|套票|预约票|代抢|黄牛|加价买票|\btickets?\b|skip[- ]the[- ]line|snip(?:e|ing)|fast[- ]track)'
)
_CAMEL_BOUNDARY_1 = re.compile(r'([A-Z]+)([A-Z][a-z])')
_CAMEL_BOUNDARY_2 = re.compile(r'([a-z0-9])([A-Z])')
_HUMAN_SERVICE_REQUIRED_CONSENTS = ('location_sensitive', 'share_with_escort', 'cross_border')


def _function(name: str, description: str, properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return dict(
        type='function',
        function=dict(
            name=name,
            description=description,
            parameters=dict(
                type='object',
                properties=properties,
                required=list(properties) if required is None else required,
                additionalProperties=False,
            ),
        ),
    )


COMMERCE_TOOLS: tuple[dict[str, Any], ...] = (
    _function(
        SEARCH_OFFERS,
        'Search controlled commerce offers ONLY when required slots are explicitly provided '
        '(hotel: city, checkin, checkout, adults; transfer: city or airport_code, arrival_date, passengers; '
        'esim: destination, days). Enforces officialOnly venue redlines and zero-commission-bias ranking.',
        dict(
            category=dict(
                type='string',
                enum=['hotel', 'transfer', 'esim', 'attraction_ticket', 'luggage_delivery', 'parcel_export', 'flight', 'train'],
            ),
            city=dict(type='string', maxLength=100),
            destination=dict(type='string', maxLength=100),
            checkin=dict(type='string', description='YYYY-MM-DD'),
            checkout=dict(type='string', description='YYYY-MM-DD'),
            adults=dict(type='integer', minimum=1, maximum=50),
            children=dict(type='integer', minimum=0, maximum=50),
            airport_code=dict(type='string', minLength=3, maxLength=3),
            dropoff_area=dict(type='string', maxLength=200),
            arrival_date=dict(type='string', description='YYYY-MM-DD'),
            arrival_local_time=dict(type='string', maxLength=8),
            flight_number=dict(type='string', maxLength=16),
            passengers=dict(type='integer', minimum=1, maximum=16),
            luggage_pieces=dict(type='integer', minimum=0, maximum=24),
            days=dict(type='integer', minimum=1, maximum=365),
            data_gb_min=dict(type='number', minimum=0, maximum=1000),
            device_region=dict(type='string', maxLength=40),
            device_model=dict(type='string', maxLength=80),
            carrier_locked=dict(type='boolean'),
            venue_id=dict(type='string', maxLength=128),
            venue_name=dict(type='string', maxLength=256),
            user_query=dict(type='string', maxLength=500),
            legal_entity=dict(type='string', enum=['HK', 'CN_GZ', 'US_NM']),
            currency=dict(type='string', minLength=3, maxLength=3),
            locale=dict(type='string', enum=['en', 'zh']),
            supplier_id=dict(type='string', maxLength=64),
        ),
        required=['category'],
    ),
    _function(
        QUOTE,
        'Build a structured fresh quote disclosure card with quoted_at/expires_at, tax-inclusive total, '
        'pay-separately items, cancellation summary, actual seller/MoR, and anti-unlicensed-bundling split check.',
        dict(
            quote_ids=dict(type='array', items=dict(type='string', minLength=1, maxLength=128), minItems=1, maxItems=10),
            locale=dict(type='string', enum=['en', 'zh']),
            venue_id=dict(type='string', maxLength=128),
            venue_name=dict(type='string', maxLength=256),
        ),
        required=['quote_ids'],
    ),
    _function(
        PROPOSE_PURCHASE,
        'Create a non-executing purchase proposal card requiring explicit user confirmation. NEVER charges, '
        'books, or bypasses quote expiry, officialOnly, UNKNOWN order guard, or anti-bundling split rules.',
        dict(
            client_request_id=dict(type='string', minLength=1, maxLength=128),
            quote_ids=dict(type='array', items=dict(type='string', minLength=1, maxLength=128), minItems=1, maxItems=10),
            venue_id=dict(type='string', maxLength=128),
            venue_name=dict(type='string', maxLength=256),
            device_region=dict(type='string', maxLength=40),
            device_model=dict(type='string', maxLength=80),
            carrier_locked=dict(type='boolean'),
            has_unknown_pending_order=dict(type='boolean'),
            locale=dict(type='string', enum=['en', 'zh']),
        ),
        required=['client_request_id', 'quote_ids'],
    ),
    _function(
        REQUEST_HUMAN_SERVICE,
        'Create a SERVICE-REQUEST@1-aligned proposal for Guangzhou bilingual business escort or China medical '
        'accompaniment (per-visit user service fee only; zero hospital kickbacks; no diagnosis/medication advice; zero PII).',
        dict(
            client_request_id=dict(type='string', minLength=1, maxLength=128),
            service_type=dict(type='string', enum=['gz_business_escort_zh_en', 'cn_medical_escort']),
            service_date=dict(type='string', description='YYYY-MM-DD'),
            time_window=dict(type='string', enum=['half_day_am', 'half_day_pm', 'full_day']),
            venue=dict(type='string', minLength=1, maxLength=200),
            language=dict(type='string', enum=['en', 'zh']),
            meeting_purpose=dict(type='string', maxLength=300),
            note=dict(type='string', maxLength=500),
            per_visit_fee_minor=dict(type='integer', minimum=0),
            currency=dict(type='string', minLength=3, maxLength=3),
            locale=dict(type='string', enum=['en', 'zh']),
        ),
        required=['client_request_id', 'service_type', 'service_date', 'time_window', 'venue'],
    ),
)


def build_optional_tool_table(
    *,
    switches: CommerceSwitches | None = None,
    env: Mapping[str, str] | None = None,
) -> tuple[dict[str, Any], ...]:
    """Return commerce tool schemas only when CJ_COMMERCE_ENABLED=on and new sales are not paused."""
    active = CommerceSwitches.from_env(env) if switches is None else switches
    if not active.enabled or active.new_sales_paused:
        return ()
    return COMMERCE_TOOLS


@dataclass(frozen=True)
class ToolDispatchContext:
    user_id: str
    session_id: str = 'default-session'
    subject_id: str = 'default-subject'
    trip_id: str | None = None
    locale: Literal['en', 'zh'] = 'en'


@dataclass(frozen=True)
class CommerceQuoteRecord:
    quote: Quote
    pay_separately_items: tuple[str, ...] = ()
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass
class CommerceToolResponse:
    tool_name: str
    ok: bool
    status: str
    payload: dict[str, Any]
    upstream_called: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            'tool_name': self.tool_name,
            'ok': self.ok,
            'status': self.status,
            'upstream_called': self.upstream_called,
            **self.payload,
        }


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _is_vague(value: Any) -> bool:
    if not isinstance(value, str):
        return True
    cleaned = value.strip()
    if len(cleaned) < 2:
        return True
    return cleaned.casefold() in _VAGUE_TOKENS


def _parse_iso_date(raw: Any) -> date | None:
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not _ISO_DATE_RE.fullmatch(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _normalize_snake(raw: str) -> str:
    return _CAMEL_BOUNDARY_2.sub(r'\1_\2', _CAMEL_BOUNDARY_1.sub(r'\1_\2', raw.strip())).lower()


def _match_official_venue(
    *,
    venue_id: str | None = None,
    venue_name: str | None = None,
    title: str | None = None,
    seller_name: str | None = None,
    user_query: str | None = None,
    urls: Sequence[str | None] = (),
) -> Any | None:
    if isinstance(venue_id, str) and venue_id.strip():
        rule = match_official_only(venue_id=venue_id)
        if rule is not None:
            return rule
    for text in (venue_name, title, seller_name, user_query):
        if isinstance(text, str) and text.strip():
            rule = match_official_only(venue_name=text)
            if rule is not None:
                return rule
    for raw_url in urls:
        if isinstance(raw_url, str) and raw_url.strip():
            rule = match_official_only(destination_url=raw_url)
            if rule is not None:
                return rule
    return None


def _has_official_ticket_intent(*texts: Any) -> bool:
    return any(isinstance(t, str) and _TICKET_INTENT_RE.search(t) for t in texts)


def _path_matches_segment_prefix(path: str, prefix: str) -> bool:
    """Segment-bounded path prefix match (prevents /visit-east matching /visit-east-fake)."""
    norm_prefix = prefix.casefold().rstrip('/')
    if not norm_prefix:
        return path.startswith('/')
    return path == norm_prefix or path.startswith(norm_prefix + '/')


def _url_matches_official_rule(raw_url: str, rule: Any) -> bool:
    """Verify a candidate URL is strictly HTTPS on the official venue's host/prefix (fail-closed)."""
    from urllib.parse import unquote, urlparse

    cleaned = raw_url.strip()
    if not cleaned or any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F for ch in cleaned):
        return False
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return False
    if parsed.scheme.casefold() != 'https':
        return False
    if parsed.username is not None or parsed.password is not None:
        return False
    try:
        port = parsed.port
    except ValueError:
        return False
    if port not in (None, 443):
        return False
    host = (parsed.hostname or '').casefold()
    if not host:
        return False

    raw_path = parsed.path or '/'
    decoded_path = raw_path
    for _ in range(8):
        next_decoded = unquote(decoded_path)
        if next_decoded == decoded_path:
            break
        decoded_path = next_decoded
    else:
        if unquote(decoded_path) != decoded_path:
            return False

    for candidate_path in (raw_path, decoded_path):
        if '\\' in candidate_path:
            return False
        segments = candidate_path.split('/')
        if any(seg == '..' for seg in segments):
            return False

    path_cf = decoded_path.casefold()
    for official_host in getattr(rule, 'official_hosts', ()):
        oh = str(official_host).casefold()
        if host == oh or host.endswith('.' + oh):
            return True
    for pref_host, pref_path in getattr(rule, 'official_url_prefixes', ()):
        if host == str(pref_host).casefold() and _path_matches_segment_prefix(path_cf, str(pref_path)):
            return True
    official_parsed = urlparse(str(getattr(rule, 'official_url', '') or ''))
    official_host = (official_parsed.hostname or '').casefold()
    official_path = (official_parsed.path or '/').casefold()
    return bool(official_host and host == official_host and _path_matches_segment_prefix(path_cf, official_path))


def _is_verified_official_channel_offer(offer: Mapping[str, Any], rule: Any) -> bool:
    """Allow an officialOnly-venue offer ONLY if genuinely non-partner and strictly on the official URL."""
    if offer.get('is_official') is not True:
        return False
    if offer.get('is_partner') or offer.get('has_agent_markup'):
        return False
    candidate_urls: list[str] = []
    # url and destination_url MUST ALWAYS pass official-rule verification whenever non-empty (blocks //evil.com).
    for field_name in ('url', 'destination_url'):
        raw_val = offer.get(field_name)
        if raw_val is not None:
            if not isinstance(raw_val, str):
                return False
            trimmed = raw_val.strip()
            if trimmed:
                candidate_urls.append(trimmed)
    # verified_source may be a URL or a short provenance label; if URL-like (has '://' or starts with '//'), enforce too.
    raw_vs = offer.get('verified_source')
    if isinstance(raw_vs, str):
        trimmed_vs = raw_vs.strip()
        if trimmed_vs and ('://' in trimmed_vs or trimmed_vs.startswith('//')):
            candidate_urls.append(trimmed_vs)
    if not candidate_urls:
        return False
    return all(_url_matches_official_rule(u, rule) for u in candidate_urls)


def _offer_hits_official_only(offer: Mapping[str, Any], *, search_category: str) -> bool:
    """Return True if an upstream offer illegally sells an officialOnly venue ticket."""
    urls = (offer.get('verified_source'), offer.get('url'), offer.get('destination_url'))
    try:
        venue_id_rule = _match_official_venue(venue_id=offer.get('venue_id'))
        url_rule = _match_official_venue(urls=urls)
    except UnsafeDestinationError:
        return True  # Fail-closed on malformed / excessively encoded URLs.
    direct_rule = venue_id_rule or url_rule
    if direct_rule is not None:
        return not _is_verified_official_channel_offer(offer, direct_rule)
    try:
        text_rule = _match_official_venue(
            title=offer.get('title'),
            venue_name=offer.get('venue_name'),
            seller_name=offer.get('seller_name'),
        )
    except UnsafeDestinationError:
        return True
    if text_rule is None:
        return False
    if _is_verified_official_channel_offer(offer, text_rule):
        return False
    offer_cat = str(offer.get('category') or '').strip()
    if search_category not in _NON_TICKET_ANCILLARY_CATEGORIES or offer_cat in ('attraction_ticket', 'local_guide', 'tour'):
        return True
    return _has_official_ticket_intent(offer.get('title'), offer.get('venue_name'), offer.get('seller_name'))


def _check_esim_device_block(
    *,
    device_region: str | None,
    device_model: str | None,
    carrier_locked: bool | None,
) -> tuple[str, str, str] | None:
    if carrier_locked is True:
        return (
            'carrier_locked_device',
            'Carrier-locked devices cannot activate third-party travel eSIMs. Unlock the phone or use carrier roaming / pocket Wi-Fi.',
            '运营商锁网设备无法激活第三方旅行 eSIM，请先解锁或改用国际漫游/随身 Wi-Fi。',
        )
    combined = f'{device_region or ""} {device_model or ""}'.casefold()
    if any(marker in combined for marker in _CN_MAINLAND_DEVICE_MARKERS) or (device_region or '').strip().upper() == 'CN':
        return (
            'cn_mainland_no_esim',
            'Mainland China iPhone models (CH/A) do not include hardware eSIM support. Use a physical SIM, international roaming, or pocket Wi-Fi instead.',
            '中国大陆行货 iPhone（CH/A）通常不支持硬件 eSIM，请改用实体卡、国际漫游或随身 Wi-Fi。',
        )
    return None


def _official_only_payload(rule: Any, *, switches_enabled: bool) -> dict[str, Any]:
    return {
        'official_only': True,
        'affiliate_active': False,
        'ticket_sniping_allowed': False,
        'commerce_switches_enabled': switches_enabled,
        'venue_id': rule.venue_id,
        'official_name_en': rule.official_name_en,
        'official_name_zh': rule.official_name_zh,
        'official_url': rule.official_url,
        'offers': [],
        'guidance_en': (
            f'{rule.official_name_en} prohibits third-party ticket agents. Book ONLY via the official '
            f'channel ({rule.official_url}) with your passport name and entry slot. Go2China never offers '
            'paid ticket-sniping or affiliate ticket links.'
        ),
        'guidance_zh': (
            f'{rule.official_name_zh}严禁第三方代理代抢票，请仅通过官方渠道（{rule.official_url}）'
            '实名预约。Go2China 不提供任何代抢票或分佣购票链接。'
        ),
    }


def _missing_slots_for_search(args: Mapping[str, Any]) -> list[str]:
    category = args.get('category')
    missing: list[str] = []
    if category == 'hotel':
        if _is_vague(args.get('city')):
            missing.append('city')
        checkin = _parse_iso_date(args.get('checkin'))
        checkout = _parse_iso_date(args.get('checkout'))
        if checkin is None:
            missing.append('checkin')
        if checkout is None:
            missing.append('checkout')
        if checkin is not None and checkout is not None and checkin >= checkout:
            missing.append('valid_date_range(checkin<checkout)')
        adults = args.get('adults')
        if type(adults) is not int or adults < 1:
            missing.append('adults')
    elif category == 'transfer':
        airport = args.get('airport_code')
        has_airport = isinstance(airport, str) and bool(re.fullmatch(r'^[A-Za-z]{3}$', airport.strip()))
        if not has_airport and _is_vague(args.get('city')):
            missing.append('city_or_airport_code')
        if _parse_iso_date(args.get('arrival_date')) is None:
            missing.append('arrival_date')
        passengers = args.get('passengers')
        if type(passengers) is not int or passengers < 1:
            missing.append('passengers')
    elif category == 'esim':
        dest = args.get('destination') or args.get('city')
        if _is_vague(dest):
            missing.append('destination')
        days = args.get('days')
        if type(days) is not int or days < 1:
            missing.append('days')
    elif category in ('flight', 'train'):
        if _is_vague(args.get('city')) and _is_vague(args.get('destination')):
            missing.append('city_or_destination')
        if _parse_iso_date(args.get('checkin') or args.get('arrival_date')) is None:
            missing.append('date')
    elif category == 'attraction_ticket':
        if _is_vague(args.get('city')) and _is_vague(args.get('venue_name')) and _is_vague(args.get('venue_id')):
            missing.append('city_or_venue')
        if _parse_iso_date(args.get('checkin') or args.get('arrival_date')) is None:
            missing.append('date')
    elif category == 'luggage_delivery':
        if _is_vague(args.get('city')):
            missing.append('city')
        if _parse_iso_date(args.get('checkout') or args.get('checkin')) is None:
            missing.append('checkout_date')
    elif category == 'parcel_export':
        if _is_vague(args.get('city')):
            missing.append('origin_city')
        if _is_vague(args.get('destination')):
            missing.append('destination_country')
    return missing


def _default_channel_and_entity(category: str, legal_entity: LegalEntity | None) -> tuple[str, LegalEntity]:
    if category in ('luggage_delivery', 'parcel_export'):
        return 'ios_native', legal_entity or 'CN_GZ'
    if category == 'human_service':
        return 'off_app_invoice', legal_entity or 'CN_GZ'
    return 'ios_native', legal_entity or 'HK'


def _default_supplier_for_category(category: str) -> str:
    defaults = {
        'hotel': 'nuitee_liteapi',
        'transfer': 'mozio',
        'esim': 'esim_access',
        'attraction_ticket': 'ctrip_ttd',
        'luggage_delivery': 'sf_express_domestic',
        'parcel_export': 'sf_international',
        'flight': 'tripcom_affiliate',
        'train': 'tripcom_affiliate',
        'human_service': 'g2c_concierge',
    }
    return defaults.get(category, '')


def _check_switch_reason(switches: CommerceSwitches, *, category: str, supplier_id: str, is_affiliate: bool = False) -> str | None:
    if not switches.enabled:
        return 'commerce_disabled'
    if switches.new_sales_paused:
        return 'new_sales_paused'
    if is_affiliate:
        if not switches.affiliate_enabled:
            return 'affiliate_disabled'
    elif not switches.category_enabled(category):
        return 'category_disabled'
    if supplier_id not in switches.enabled_suppliers:
        return 'supplier_disabled'
    return None


def _has_unknown_order_conflict(
    order_repo: OrderRepository | None,
    client_request_id: str | None,
    *,
    user_id: str,
) -> bool:
    if order_repo is None or not client_request_id:
        return False
    existing = order_repo.get_by_client_request_id(client_request_id)
    return (
        existing is not None
        and existing.user_id == user_id
        and existing.fulfillment_status is OrderStatus.UNKNOWN
    )


SearchProvider = Callable[[dict[str, Any], ToolDispatchContext], Sequence[Mapping[str, Any]]]


class CommerceToolDispatcher:
    """Executes the 4 controlled Lio Harness 2.0 commerce tools with fail-closed guardrails."""

    def __init__(
        self,
        *,
        env_provider: Callable[[], Mapping[str, str]] | None = None,
        capability_registry: CapabilityRegistry | None = None,
        quote_store: Mapping[str, CommerceQuoteRecord | Quote] | None = None,
        search_provider: SearchProvider | None = None,
        order_repo: OrderRepository | None = None,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._env_provider = (lambda: os.environ) if env_provider is None else env_provider
        self._registry = CapabilityRegistry() if capability_registry is None else capability_registry
        self._quotes = {} if quote_store is None else quote_store
        self._search_provider = search_provider
        self._order_repo = order_repo
        self._clock = clock

    def dispatch(
        self,
        tool_name: str,
        raw_arguments: Mapping[str, Any] | str,
        ctx: ToolDispatchContext,
    ) -> CommerceToolResponse:
        if tool_name not in COMMERCE_TOOL_NAMES:
            return CommerceToolResponse(
                tool_name=tool_name,
                ok=False,
                status='unknown_tool',
                payload={'error': f'unsupported commerce tool: {tool_name}'},
            )
        if isinstance(raw_arguments, str):
            try:
                args = json.loads(raw_arguments)
            except ValueError:
                return CommerceToolResponse(
                    tool_name=tool_name,
                    ok=False,
                    status='invalid_arguments',
                    payload={'error': 'arguments must be valid JSON object'},
                )
        else:
            args = dict(raw_arguments)
        if not isinstance(args, dict):
            return CommerceToolResponse(
                tool_name=tool_name,
                ok=False,
                status='invalid_arguments',
                payload={'error': 'arguments must be a JSON object'},
            )

        # Hard PII gate BEFORE any logging, switch check, or tool logic.
        try:
            assert_no_commerce_pii(args, context=tool_name)
        except SensitiveDataError as exc:
            return CommerceToolResponse(
                tool_name=tool_name,
                ok=False,
                status='rejected_pii',
                payload={'reason_code': 'sensitive_data_forbidden', 'detail': str(exc)},
                upstream_called=False,
            )

        if tool_name == SEARCH_OFFERS:
            resp = self._handle_search_offers(args, ctx)
        elif tool_name == QUOTE:
            resp = self._handle_quote(args, ctx)
        elif tool_name == PROPOSE_PURCHASE:
            resp = self._handle_propose_purchase(args, ctx)
        else:
            resp = self._handle_request_human_service(args, ctx)

        # Output PII gate so sensitive values can never enter LLM context.
        try:
            assert_no_commerce_pii(resp.to_dict(), context=f'{tool_name}.output')
        except SensitiveDataError as exc:
            return CommerceToolResponse(
                tool_name=tool_name,
                ok=False,
                status='rejected_pii',
                payload={'reason_code': 'sensitive_data_forbidden', 'detail': str(exc)},
                upstream_called=resp.upstream_called,
            )
        return resp

    def _get_quote_record(self, quote_id: str) -> CommerceQuoteRecord | None:
        item = self._quotes.get(quote_id)
        if item is None:
            return None
        if isinstance(item, CommerceQuoteRecord):
            return item
        return CommerceQuoteRecord(quote=item)

    def _handle_search_offers(self, args: dict[str, Any], ctx: ToolDispatchContext) -> CommerceToolResponse:
        category = str(args.get('category') or '').strip()
        locale = args.get('locale') or ctx.locale
        switches = CommerceSwitches.from_env(self._env_provider())

        # 1. Official-only venue redline ALWAYS runs first (never returns sniping or affiliate links).
        # For hotel/transfer/luggage searches, do NOT mis-block queries like "故宫附近酒店" unless
        # an official venue_id is explicitly targeted or ticket/sniping intent is present.
        if category in _NON_TICKET_ANCILLARY_CATEGORIES:
            official_rule = _match_official_venue(venue_id=args.get('venue_id'))
            if official_rule is None and _has_official_ticket_intent(args.get('venue_name'), args.get('user_query')):
                official_rule = _match_official_venue(
                    venue_name=args.get('venue_name'),
                    user_query=args.get('user_query'),
                )
        else:
            official_rule = _match_official_venue(
                venue_id=args.get('venue_id'),
                venue_name=args.get('venue_name'),
                user_query=args.get('user_query'),
            )
        if official_rule is not None:
            return CommerceToolResponse(
                tool_name=SEARCH_OFFERS,
                ok=True,
                status='official_only',
                payload=_official_only_payload(official_rule, switches_enabled=switches.enabled),
                upstream_called=False,
            )

        # 2. eSIM hardware / carrier lock pre-check (fail-closed locally, zero upstream calls).
        if category == 'esim':
            device_block = _check_esim_device_block(
                device_region=args.get('device_region'),
                device_model=args.get('device_model'),
                carrier_locked=args.get('carrier_locked'),
            )
            if device_block is not None:
                code, msg_en, msg_zh = device_block
                return CommerceToolResponse(
                    tool_name=SEARCH_OFFERS,
                    ok=False,
                    status='blocked_device_incompatible',
                    payload={
                        'reason_code': code,
                        'offers': [],
                        'message_en': msg_en,
                        'message_zh': msg_zh,
                    },
                    upstream_called=False,
                )

        # 3. Look-to-Book hard guard: reject missing slots / open chit-chat locally!
        missing = _missing_slots_for_search(args)
        if missing:
            return CommerceToolResponse(
                tool_name=SEARCH_OFFERS,
                ok=False,
                status='missing_slots',
                payload={
                    'reason_code': 'look_to_book_missing_slots',
                    'missing_slots': missing,
                    'offers': [],
                    'message_en': f'Provide required search details before querying live inventory: {", ".join(missing)}.',
                    'message_zh': f'为避免无效查单，请先补充必填信息后再查询：{", ".join(missing)}。',
                },
                upstream_called=False,
            )

        # 4. Fail-closed capability & layered switch check.
        # Resolve rule FIRST (including L1 in_app_safari fallback) so L1 affiliate flights/trains
        # evaluate SWITCH_AFFILIATE_ENABLED rather than SWITCH_TRANSPORT_ENABLED.
        supplier_id = str(args.get('supplier_id') or _default_supplier_for_category(category)).strip()
        channel, legal_entity = _default_channel_and_entity(category, args.get('legal_entity'))
        rule = self._registry.lookup(supplier_id, category, channel, legal_entity)  # type: ignore[arg-type]
        if rule is None:
            l1_rule = self._registry.lookup(supplier_id, category, 'in_app_safari', legal_entity)  # type: ignore[arg-type]
            if l1_rule is not None:
                rule = l1_rule
                channel = 'in_app_safari'
        if rule is None:
            denial = _check_switch_reason(switches, category=category, supplier_id=supplier_id, is_affiliate=False)
            return CommerceToolResponse(
                tool_name=SEARCH_OFFERS,
                ok=False,
                status='disabled',
                payload={'reason_code': denial or 'capability_not_registered', 'offers': []},
                upstream_called=False,
            )
        is_affiliate = (rule.mode == 'L1')
        denial = _check_switch_reason(switches, category=category, supplier_id=supplier_id, is_affiliate=is_affiliate)
        if denial is not None:
            return CommerceToolResponse(
                tool_name=SEARCH_OFFERS,
                ok=False,
                status='disabled',
                payload={'reason_code': denial, 'offers': []},
                upstream_called=False,
            )
        if not self._registry.is_action_allowed(
            supplier_id,
            category,  # type: ignore[arg-type]
            channel,
            legal_entity,
            'affiliate_redirect' if is_affiliate else 'search',
            switches=switches,
            has_existing_order=False,
        ):
            return CommerceToolResponse(
                tool_name=SEARCH_OFFERS,
                ok=False,
                status='disabled',
                payload={'reason_code': 'action_not_allowed', 'offers': []},
                upstream_called=False,
            )

        if self._search_provider is None:
            return CommerceToolResponse(
                tool_name=SEARCH_OFFERS,
                ok=False,
                status='supplier_not_configured',
                payload={'reason_code': 'search_provider_not_configured', 'offers': []},
                upstream_called=False,
            )

        raw_offers = list(self._search_provider(args, ctx))
        # Filter out any accidental officialOnly offers returned by an upstream provider.
        filtered: list[Mapping[str, Any]] = []
        for offer in raw_offers:
            if _offer_hits_official_only(offer, search_category=category):
                continue
            filtered.append(offer)

        ranking = select_primary_and_alternative(filtered, now=self._clock())
        return CommerceToolResponse(
            tool_name=SEARCH_OFFERS,
            ok=True,
            status='ok',
            payload={
                'category': category,
                'legal_entity': legal_entity,
                'official_only': False,
                'neutrality_invariant': ranking.neutrality_invariant,
                'stripped_revenue_fields_count': ranking.stripped_revenue_fields_count,
                'primary': ranking.primary.to_dict(locale=locale) if ranking.primary is not None else None,
                'alternative': ranking.alternative.to_dict(locale=locale) if ranking.alternative is not None else None,
                'alternative_difference_reason': ranking.alternative_difference_reason,
                'offers': [item.to_dict(locale=locale) for item in ranking.ordered],
            },
            upstream_called=True,
        )

    def _handle_quote(self, args: dict[str, Any], ctx: ToolDispatchContext) -> CommerceToolResponse:
        locale = args.get('locale') or ctx.locale
        switches = CommerceSwitches.from_env(self._env_provider())

        official_rule = _match_official_venue(venue_id=args.get('venue_id'), venue_name=args.get('venue_name'))
        if official_rule is not None:
            return CommerceToolResponse(
                tool_name=QUOTE,
                ok=False,
                status='rejected_official_only',
                payload=_official_only_payload(official_rule, switches_enabled=switches.enabled),
                upstream_called=False,
            )

        if not switches.enabled or switches.new_sales_paused:
            return CommerceToolResponse(
                tool_name=QUOTE,
                ok=False,
                status='disabled',
                payload={'reason_code': 'commerce_disabled' if not switches.enabled else 'new_sales_paused'},
                upstream_called=False,
            )

        quote_ids = args.get('quote_ids')
        if (
            not isinstance(quote_ids, list)
            or not quote_ids
            or any(not isinstance(q, str) or not q.strip() for q in quote_ids)
        ):
            return CommerceToolResponse(
                tool_name=QUOTE,
                ok=False,
                status='invalid_arguments',
                payload={'reason_code': 'quote_ids_required'},
                upstream_called=False,
            )
        normalized_quote_ids = [q.strip() for q in quote_ids]
        if len(set(normalized_quote_ids)) != len(normalized_quote_ids):
            return CommerceToolResponse(
                tool_name=QUOTE,
                ok=False,
                status='rejected',
                payload={'reason_code': 'duplicate_quote_ids'},
                upstream_called=False,
            )

        now = self._clock()
        records: list[CommerceQuoteRecord] = []
        for qid in normalized_quote_ids:
            rec = self._get_quote_record(qid)
            if rec is None:
                return CommerceToolResponse(
                    tool_name=QUOTE,
                    ok=False,
                    status='quote_not_found',
                    payload={'reason_code': 'quote_not_found', 'quote_id': qid},
                    upstream_called=False,
                )
            denial = _check_switch_reason(
                switches,
                category=rec.quote.product_type,
                supplier_id=rec.quote.supplier_id,
                is_affiliate=(rec.quote.mode == 'L1'),
            )
            if denial is not None:
                return CommerceToolResponse(
                    tool_name=QUOTE,
                    ok=False,
                    status='disabled',
                    payload={'reason_code': denial, 'supplier_id': rec.quote.supplier_id},
                    upstream_called=False,
                )
            try:
                venue_check = _match_official_venue(
                    venue_id=rec.metadata.get('venue_id'),
                    venue_name=rec.metadata.get('venue_name'),
                    title=rec.metadata.get('title'),
                    seller_name=rec.quote.seller_name,
                    urls=(
                        rec.quote.verified_source,
                        rec.metadata.get('verified_source'),
                        rec.metadata.get('url'),
                        rec.metadata.get('destination_url'),
                    ),
                )
            except UnsafeDestinationError:
                return CommerceToolResponse(
                    tool_name=QUOTE,
                    ok=False,
                    status='invalid_arguments',
                    payload={'reason_code': 'unsafe_destination_url'},
                    upstream_called=False,
                )
            if venue_check is not None:
                return CommerceToolResponse(
                    tool_name=QUOTE,
                    ok=False,
                    status='rejected_official_only',
                    payload=_official_only_payload(venue_check, switches_enabled=switches.enabled),
                    upstream_called=False,
                )
            records.append(rec)

        disclosures: list[dict[str, object]] = []
        pay_separately: dict[str, list[str]] = {}
        try:
            for rec in records:
                snap = build_disclosure_snapshot(rec.quote, now=now, locale=locale)
                disclosures.append(snap)
                pay_separately[rec.quote.quote_id] = list(rec.pay_separately_items)
        except QuoteExpiredError as exc:
            return CommerceToolResponse(
                tool_name=QUOTE,
                ok=False,
                status='quote_expired',
                payload={'reason_code': 'quote_expired', 'detail': str(exc)},
                upstream_called=False,
            )
        except SensitiveDataError as exc:
            return CommerceToolResponse(
                tool_name=QUOTE,
                ok=False,
                status='rejected_pii',
                payload={'reason_code': 'sensitive_data_forbidden', 'detail': str(exc)},
                upstream_called=False,
            )

        split = split_checkout_cart([r.quote for r in records], has_travel_agency_license=False)
        return CommerceToolResponse(
            tool_name=QUOTE,
            ok=True,
            status='quoted',
            payload={
                'quotes': disclosures,
                'pay_separately_items': pay_separately,
                'split_applied': split.split_applied,
                'split_reasons': list(split.split_reasons),
                'separate_order_groups': [
                    {
                        'group_key': g.group_key,
                        'legal_entity': g.legal_entity,
                        'mor_entity': g.mor_entity,
                        'seller_name': g.seller_name,
                        'currency': g.currency,
                        'bundle_categories': list(g.bundle_categories),
                        'quote_ids': [i.quote_id for i in g.items],
                        'subtotal_minor': g.subtotal_minor,
                        'separate_pricing_required': g.separate_pricing_required,
                    }
                    for g in split.orders
                ],
                'has_travel_agency_license': False,
            },
            upstream_called=False,
        )

    def _handle_propose_purchase(self, args: dict[str, Any], ctx: ToolDispatchContext) -> CommerceToolResponse:
        locale = args.get('locale') or ctx.locale
        switches = CommerceSwitches.from_env(self._env_provider())
        client_request_id = str(args.get('client_request_id') or '').strip()
        if not _CLIENT_REQ_ID_RE.fullmatch(client_request_id):
            return CommerceToolResponse(
                tool_name=PROPOSE_PURCHASE,
                ok=False,
                status='invalid_arguments',
                payload={'reason_code': 'invalid_client_request_id', 'charged': False, 'booked': False},
                upstream_called=False,
            )

        # 1. officialOnly redline runs even when switches are off.
        official_rule = _match_official_venue(venue_id=args.get('venue_id'), venue_name=args.get('venue_name'))
        if official_rule is not None:
            payload = _official_only_payload(official_rule, switches_enabled=switches.enabled)
            payload.update({'charged': False, 'booked': False, 'requires_explicit_user_confirmation': False})
            return CommerceToolResponse(
                tool_name=PROPOSE_PURCHASE,
                ok=False,
                status='rejected_official_only',
                payload=payload,
                upstream_called=False,
            )

        # 2. Layered fail-closed switch check.
        if not switches.enabled or switches.new_sales_paused:
            return CommerceToolResponse(
                tool_name=PROPOSE_PURCHASE,
                ok=False,
                status='disabled',
                payload={
                    'reason_code': 'commerce_disabled' if not switches.enabled else 'new_sales_paused',
                    'charged': False,
                    'booked': False,
                },
                upstream_called=False,
            )

        # 3. UNKNOWN timeout order guard (never propose blind rebook; scoped to ctx.user_id).
        raw_has_unknown = args.get('has_unknown_pending_order')
        if raw_has_unknown is not None and type(raw_has_unknown) is not bool:
            return CommerceToolResponse(
                tool_name=PROPOSE_PURCHASE,
                ok=False,
                status='invalid_arguments',
                payload={
                    'reason_code': 'invalid_has_unknown_pending_order',
                    'charged': False,
                    'booked': False,
                },
                upstream_called=False,
            )
        if raw_has_unknown is True or _has_unknown_order_conflict(
            self._order_repo,
            client_request_id,
            user_id=ctx.user_id,
        ):
            return CommerceToolResponse(
                tool_name=PROPOSE_PURCHASE,
                ok=False,
                status='blocked_unknown_order',
                payload={
                    'reason_code': 'unknown_order_reconcile_first',
                    'client_request_id': client_request_id,
                    'allow_rebook': False,
                    'requires_reconciliation': True,
                    'charged': False,
                    'booked': False,
                    'message_en': 'Existing order is UNKNOWN after timeout. Reconcile the original order first; do NOT submit a duplicate purchase.',
                    'message_zh': '存在超时核实中的 UNKNOWN 订单，严禁重复下单；请先查单对账。',
                },
                upstream_called=False,
            )

        quote_ids = args.get('quote_ids')
        if (
            not isinstance(quote_ids, list)
            or not quote_ids
            or any(not isinstance(q, str) or not q.strip() for q in quote_ids)
        ):
            return CommerceToolResponse(
                tool_name=PROPOSE_PURCHASE,
                ok=False,
                status='invalid_arguments',
                payload={'reason_code': 'quote_ids_required', 'charged': False, 'booked': False},
                upstream_called=False,
            )
        normalized_quote_ids = [q.strip() for q in quote_ids]
        if len(set(normalized_quote_ids)) != len(normalized_quote_ids):
            return CommerceToolResponse(
                tool_name=PROPOSE_PURCHASE,
                ok=False,
                status='rejected',
                payload={'reason_code': 'duplicate_quote_ids', 'charged': False, 'booked': False},
                upstream_called=False,
            )

        now = self._clock()
        records: list[CommerceQuoteRecord] = []
        for qid in normalized_quote_ids:
            rec = self._get_quote_record(qid)
            if rec is None:
                return CommerceToolResponse(
                    tool_name=PROPOSE_PURCHASE,
                    ok=False,
                    status='rejected_quote_not_found',
                    payload={'reason_code': 'quote_not_found', 'quote_id': qid, 'charged': False, 'booked': False},
                    upstream_called=False,
                )
            try:
                venue_check = _match_official_venue(
                    venue_id=rec.metadata.get('venue_id'),
                    venue_name=rec.metadata.get('venue_name'),
                    title=rec.metadata.get('title'),
                    seller_name=rec.quote.seller_name,
                    urls=(
                        rec.quote.verified_source,
                        rec.metadata.get('verified_source'),
                        rec.metadata.get('url'),
                        rec.metadata.get('destination_url'),
                    ),
                )
            except UnsafeDestinationError:
                return CommerceToolResponse(
                    tool_name=PROPOSE_PURCHASE,
                    ok=False,
                    status='invalid_arguments',
                    payload={'reason_code': 'unsafe_destination_url', 'charged': False, 'booked': False},
                    upstream_called=False,
                )
            if venue_check is not None:
                payload = _official_only_payload(venue_check, switches_enabled=switches.enabled)
                payload.update({'charged': False, 'booked': False})
                return CommerceToolResponse(
                    tool_name=PROPOSE_PURCHASE,
                    ok=False,
                    status='rejected_official_only',
                    payload=payload,
                    upstream_called=False,
                )
            denial = _check_switch_reason(
                switches,
                category=rec.quote.product_type,
                supplier_id=rec.quote.supplier_id,
                is_affiliate=(rec.quote.mode == 'L1'),
            )
            if denial is not None:
                return CommerceToolResponse(
                    tool_name=PROPOSE_PURCHASE,
                    ok=False,
                    status='disabled',
                    payload={'reason_code': denial, 'supplier_id': rec.quote.supplier_id, 'charged': False, 'booked': False},
                    upstream_called=False,
                )
            if rec.quote.product_type == 'esim':
                raw_carrier_locked = args.get('carrier_locked')
                if raw_carrier_locked is not None and type(raw_carrier_locked) is not bool:
                    return CommerceToolResponse(
                        tool_name=PROPOSE_PURCHASE,
                        ok=False,
                        status='invalid_arguments',
                        payload={'reason_code': 'invalid_carrier_locked', 'charged': False, 'booked': False},
                        upstream_called=False,
                    )
                device_block = _check_esim_device_block(
                    device_region=args.get('device_region'),
                    device_model=args.get('device_model'),
                    carrier_locked=raw_carrier_locked,
                )
                if device_block is not None:
                    code, msg_en, msg_zh = device_block
                    return CommerceToolResponse(
                        tool_name=PROPOSE_PURCHASE,
                        ok=False,
                        status='rejected_device_incompatible',
                        payload={
                            'reason_code': code,
                            'message_en': msg_en,
                            'message_zh': msg_zh,
                            'charged': False,
                            'booked': False,
                        },
                        upstream_called=False,
                    )
                has_device_region = isinstance(args.get('device_region'), str) and bool(args['device_region'].strip())
                has_device_model = isinstance(args.get('device_model'), str) and bool(args['device_model'].strip())
                has_unlocked_declaration = raw_carrier_locked is False
                if not (has_device_region or has_device_model or has_unlocked_declaration):
                    return CommerceToolResponse(
                        tool_name=PROPOSE_PURCHASE,
                        ok=False,
                        status='rejected_esim_device_unverified',
                        payload={
                            'reason_code': 'esim_device_unverified',
                            'message_en': (
                                'Complete the eSIM device model and carrier-lock pre-check '
                                '(provide device_region, device_model, or explicit carrier_locked=false) before proposing purchase.'
                            ),
                            'message_zh': (
                                '提议购买 eSIM 前须先完成机型与锁网前置防呆校验'
                                '（请提供 device_region、device_model 或显式声明 carrier_locked=false）。'
                            ),
                            'charged': False,
                            'booked': False,
                        },
                        upstream_called=False,
                    )
            records.append(rec)

        # 4. Quote freshness check (expired quote invalidates confirmation).
        disclosures: list[dict[str, object]] = []
        try:
            for rec in records:
                validate_quote_freshness(rec.quote, now=now)
                disclosures.append(build_disclosure_snapshot(rec.quote, now=now, locale=locale))
        except QuoteExpiredError as exc:
            return CommerceToolResponse(
                tool_name=PROPOSE_PURCHASE,
                ok=False,
                status='rejected_quote_expired',
                payload={'reason_code': 'quote_expired', 'detail': str(exc), 'charged': False, 'booked': False},
                upstream_called=False,
            )
        except SensitiveDataError as exc:
            return CommerceToolResponse(
                tool_name=PROPOSE_PURCHASE,
                ok=False,
                status='rejected_pii',
                payload={'reason_code': 'sensitive_data_forbidden', 'detail': str(exc), 'charged': False, 'booked': False},
                upstream_called=False,
            )

        # 5. Anti-unlicensed-bundling & cross-entity split enforcement (fail-closed!).
        split = split_checkout_cart([r.quote for r in records], has_travel_agency_license=False)
        if split.split_applied:
            return CommerceToolResponse(
                tool_name=PROPOSE_PURCHASE,
                ok=False,
                status='rejected_unsplit_cart',
                payload={
                    'reason_code': 'separate_orders_required',
                    'split_reasons': list(split.split_reasons),
                    'required_split_groups': [
                        {
                            'group_key': g.group_key,
                            'legal_entity': g.legal_entity,
                            'mor_entity': g.mor_entity,
                            'seller_name': g.seller_name,
                            'currency': g.currency,
                            'bundle_categories': list(g.bundle_categories),
                            'quote_ids': [i.quote_id for i in g.items],
                            'subtotal_minor': g.subtotal_minor,
                        }
                        for g in split.orders
                    ],
                    'charged': False,
                    'booked': False,
                    'message_en': 'Cross-entity, cross-seller, cross-currency, or multi-category travel items cannot be proposed as one combined order; submit separate proposals per group.',
                    'message_zh': '跨主体、跨卖家、跨币种或未获旅行社牌照的跨品类核心旅游商品必须拆单分别提议与计价。',
                },
                upstream_called=False,
            )

        earliest_expiry = min(r.quote.expires_at.astimezone(timezone.utc) for r in records)
        total_minor = sum(r.quote.amount_minor for r in records)
        taxes_minor = sum(r.quote.taxes_and_fees_minor for r in records)
        currency = records[0].quote.currency

        return CommerceToolResponse(
            tool_name=PROPOSE_PURCHASE,
            ok=True,
            status='proposed',
            payload={
                'client_request_id': client_request_id,
                'requires_explicit_user_confirmation': True,
                'charged': False,
                'booked': False,
                'payment_surface': 'off_app_3_1_3_e',
                'expires_at': earliest_expiry.isoformat(),
                'total_amount_minor': total_minor,
                'taxes_and_fees_minor': taxes_minor,
                'currency': currency,
                'quote_ids': [r.quote.quote_id for r in records],
                'disclosures': disclosures,
            },
            upstream_called=False,
        )

    def _scan_medical_or_kickback(self, node: Any) -> str | None:
        if isinstance(node, str):
            if _HOSPITAL_KICKBACK_RE.search(node):
                return 'hospital_kickback_forbidden'
            if _MEDICAL_DIAGNOSIS_RE.search(node):
                return 'medical_diagnosis_or_medication_advice_forbidden'
            return None
        if isinstance(node, Mapping):
            for key, value in node.items():
                key_str = str(key)
                if _HOSPITAL_KICKBACK_RE.search(key_str) or _HOSPITAL_KICKBACK_RE.search(_normalize_snake(key_str)):
                    return 'hospital_kickback_forbidden'
                if _MEDICAL_DIAGNOSIS_RE.search(key_str) or _MEDICAL_DIAGNOSIS_RE.search(_normalize_snake(key_str)):
                    return 'medical_diagnosis_or_medication_advice_forbidden'
                hit = self._scan_medical_or_kickback(value)
                if hit is not None:
                    return hit
            return None
        if isinstance(node, (list, tuple, set, frozenset)):
            for item in node:
                hit = self._scan_medical_or_kickback(item)
                if hit is not None:
                    return hit
        return None

    def _handle_request_human_service(self, args: dict[str, Any], ctx: ToolDispatchContext) -> CommerceToolResponse:
        # 1. Medical & hospital-kickback redlines run recursively across ALL keys and text fields.
        redline_reason = self._scan_medical_or_kickback(args)
        if redline_reason is not None:
            payload: dict[str, Any] = {
                'reason_code': redline_reason,
                'submitted': False,
                'charged': False,
            }
            if redline_reason == 'hospital_kickback_forbidden':
                payload['hospital_kickback_allowed'] = False
            return CommerceToolResponse(
                tool_name=REQUEST_HUMAN_SERVICE,
                ok=False,
                status='rejected_medical_redline',
                payload=payload,
                upstream_called=False,
            )

        # 2. Fail-closed capability & switch check.
        switches = CommerceSwitches.from_env(self._env_provider())
        if not self._registry.is_action_allowed(
            'g2c_concierge',
            'human_service',
            'off_app_invoice',
            'CN_GZ',
            'quote',
            switches=switches,
            has_existing_order=False,
        ):
            denial = _check_switch_reason(switches, category='human_service', supplier_id='g2c_concierge')
            return CommerceToolResponse(
                tool_name=REQUEST_HUMAN_SERVICE,
                ok=False,
                status='disabled',
                payload={'reason_code': denial or 'action_not_allowed', 'submitted': False, 'charged': False},
                upstream_called=False,
            )

        # 3. Validate SERVICE-REQUEST@1-aligned fields.
        client_request_id = str(args.get('client_request_id') or '').strip()
        if not _SERVICE_REQ_ID_RE.fullmatch(client_request_id):
            return CommerceToolResponse(
                tool_name=REQUEST_HUMAN_SERVICE,
                ok=False,
                status='invalid_arguments',
                payload={'reason_code': 'invalid_client_request_id', 'submitted': False, 'charged': False},
                upstream_called=False,
            )
        service_type = str(args.get('service_type') or '').strip()
        if service_type not in ('gz_business_escort_zh_en', 'cn_medical_escort'):
            return CommerceToolResponse(
                tool_name=REQUEST_HUMAN_SERVICE,
                ok=False,
                status='invalid_arguments',
                payload={'reason_code': 'unsupported_service_type', 'submitted': False, 'charged': False},
                upstream_called=False,
            )
        service_date = _parse_iso_date(args.get('service_date'))
        if service_date is None:
            return CommerceToolResponse(
                tool_name=REQUEST_HUMAN_SERVICE,
                ok=False,
                status='invalid_arguments',
                payload={'reason_code': 'invalid_service_date', 'submitted': False, 'charged': False},
                upstream_called=False,
            )
        if service_date < self._clock().astimezone(timezone.utc).date():
            return CommerceToolResponse(
                tool_name=REQUEST_HUMAN_SERVICE,
                ok=False,
                status='invalid_arguments',
                payload={'reason_code': 'past_service_date', 'submitted': False, 'charged': False},
                upstream_called=False,
            )
        time_window = str(args.get('time_window') or '').strip()
        if time_window not in ('half_day_am', 'half_day_pm', 'full_day'):
            return CommerceToolResponse(
                tool_name=REQUEST_HUMAN_SERVICE,
                ok=False,
                status='invalid_arguments',
                payload={'reason_code': 'invalid_time_window', 'submitted': False, 'charged': False},
                upstream_called=False,
            )
        venue = str(args.get('venue') or '').strip()
        if not venue or len(venue) > 200:
            return CommerceToolResponse(
                tool_name=REQUEST_HUMAN_SERVICE,
                ok=False,
                status='invalid_arguments',
                payload={'reason_code': 'invalid_venue', 'submitted': False, 'charged': False},
                upstream_called=False,
            )
        per_visit_fee = args.get('per_visit_fee_minor')
        if per_visit_fee is not None and (type(per_visit_fee) is not int or per_visit_fee < 0):
            return CommerceToolResponse(
                tool_name=REQUEST_HUMAN_SERVICE,
                ok=False,
                status='invalid_arguments',
                payload={'reason_code': 'invalid_per_visit_fee_minor', 'submitted': False, 'charged': False},
                upstream_called=False,
            )
        currency = str(args.get('currency') or 'CNY').strip().upper()
        if not re.fullmatch(r'^[A-Z]{3}$', currency):
            return CommerceToolResponse(
                tool_name=REQUEST_HUMAN_SERVICE,
                ok=False,
                status='invalid_arguments',
                payload={'reason_code': 'invalid_currency', 'submitted': False, 'charged': False},
                upstream_called=False,
            )

        proposal: dict[str, Any] = {
            'contract_version': 'SERVICE-REQUEST@1',
            'client_request_id': client_request_id,
            'service_type': service_type,
            'service_date': service_date.isoformat(),
            'time_window': time_window,
            'venue': venue,
            'language': args.get('language') or ctx.locale,
            'meeting_purpose': str(args.get('meeting_purpose') or ''),
            'note': str(args.get('note') or ''),
            'billing_model': 'per_visit_user_fee_only',
            'per_visit_fee_minor': per_visit_fee,
            'currency': currency,
            'legal_entity': 'CN_GZ',
            'mor_entity': 'G2C_CN_GZ',
            'payment_surface': 'off_app_3_1_3_e',
            'hospital_kickback_allowed': False,
            'requires_explicit_user_confirmation': True,
            'consents_required': list(_HUMAN_SERVICE_REQUIRED_CONSENTS),
            'submitted': False,
            'charged': False,
        }
        if service_type == 'cn_medical_escort':
            proposal['medical_disclaimer'] = (
                'Per-visit escort, translation, and appointment assistance fee ONLY. '
                'No hospital kickbacks or referral fees. No diagnosis, medication advice, or treatment claims.'
            )
        return CommerceToolResponse(
            tool_name=REQUEST_HUMAN_SERVICE,
            ok=True,
            status='proposed',
            payload=proposal,
            upstream_called=False,
        )


__all__ = (
    'COMMERCE_TOOLS',
    'COMMERCE_TOOL_NAMES',
    'CommerceQuoteRecord',
    'CommerceToolDispatcher',
    'CommerceToolResponse',
    'PROPOSE_PURCHASE',
    'QUOTE',
    'REQUEST_HUMAN_SERVICE',
    'SEARCH_OFFERS',
    'ToolDispatchContext',
    'build_optional_tool_table',
)
