"""L1 controlled affiliate link builder, anonymous sub_id generator, and officialOnly guard.

Design rules (ADR-0018 sections 2.5, 3, 4.1):
  - All affiliate IDs come exclusively from environment variables.
  - When commerce/affiliate switches are off OR a partner's affiliate ID is unset, return the
    plain public URL with zero tracking params and affiliate_active=False.
  - Every generated sub_id is an anonymous HMAC-SHA256 / SHA-256 hex digest with zero PII.
  - Official-only venues (Palace Museum / Forbidden City, National Museum of China, Chairman
    Mao Memorial Hall, Tian'anmen Rostrum & Square, Shaanxi History Museum) ALWAYS return their
    official booking URL with official_only=True and affiliate_active=False.
  - Destination URLs must use HTTPS on the partner's explicit host allowlist (no open redirect).
"""
from dataclasses import dataclass
import hashlib
import hmac
import os
import secrets
import unicodedata
from urllib.parse import parse_qsl, unquote_plus, urlencode, urlparse, urlunparse
from typing import Mapping

from ..registry import CommerceSwitches

ENV_SUB_ID_SECRET = 'CJ_COMMERCE_AFFILIATE_SUB_ID_SECRET'


@dataclass(frozen=True)
class AffiliatePartnerSpec:
    partner_id: str
    supplier_key: str
    display_name: str
    env_var: str
    id_param: str
    sub_id_param: str
    allowed_hosts: frozenset[str]
    default_url: str


PARTNER_SPECS: Mapping[str, AffiliatePartnerSpec] = {
    'travelpayouts': AffiliatePartnerSpec(
        'travelpayouts', 'travelpayouts', 'Travelpayouts',
        'CJ_AFFILIATE_TRAVELPAYOUTS_MARKER', 'marker', 'sub_id',
        frozenset(('tp.media', 'c121.travelpayouts.com', 'travelpayouts.com', 'www.travelpayouts.com')),
        'https://www.travelpayouts.com/',
    ),
    'tripcom_flight': AffiliatePartnerSpec(
        'tripcom_flight', 'tripcom_affiliate', 'Trip.com Flights',
        'CJ_AFFILIATE_TRIPCOM_ID', 'Allianceid', 'SID',
        frozenset(('www.trip.com', 'trip.com', 'us.trip.com', 'uk.trip.com')),
        'https://www.trip.com/flights/',
    ),
    'tripcom_hotel': AffiliatePartnerSpec(
        'tripcom_hotel', 'tripcom_affiliate', 'Trip.com Hotels',
        'CJ_AFFILIATE_TRIPCOM_ID', 'Allianceid', 'SID',
        frozenset(('www.trip.com', 'trip.com', 'us.trip.com', 'uk.trip.com')),
        'https://www.trip.com/hotels/',
    ),
    'tripcom_train': AffiliatePartnerSpec(
        'tripcom_train', 'tripcom_affiliate', 'Trip.com Trains',
        'CJ_AFFILIATE_TRIPCOM_ID', 'Allianceid', 'SID',
        frozenset(('www.trip.com', 'trip.com', 'us.trip.com', 'uk.trip.com')),
        'https://www.trip.com/trains/',
    ),
    'tripcom_ticket': AffiliatePartnerSpec(
        'tripcom_ticket', 'tripcom_affiliate', 'Trip.com Tickets',
        'CJ_AFFILIATE_TRIPCOM_ID', 'Allianceid', 'SID',
        frozenset(('www.trip.com', 'trip.com', 'us.trip.com', 'uk.trip.com')),
        'https://www.trip.com/things-to-do/',
    ),
    'klook': AffiliatePartnerSpec(
        'klook', 'klook_affiliate', 'Klook',
        'CJ_AFFILIATE_KLOOK_ID', 'aid', 'sub_id',
        frozenset(('www.klook.com', 'klook.com')),
        'https://www.klook.com/',
    ),
    'viator': AffiliatePartnerSpec(
        'viator', 'viator_affiliate', 'Viator',
        'CJ_AFFILIATE_VIATOR_ID', 'pid', 'mcid',
        frozenset(('www.viator.com', 'viator.com')),
        'https://www.viator.com/',
    ),
    '12go': AffiliatePartnerSpec(
        '12go', '12go_affiliate', '12Go',
        'CJ_AFFILIATE_12GO_ID', 'z', 'sub_id',
        frozenset(('12go.asia', 'www.12go.asia', '12go.com', 'www.12go.com')),
        'https://12go.asia/en',
    ),
    'wise': AffiliatePartnerSpec(
        'wise', 'wise_affiliate', 'Wise',
        'CJ_AFFILIATE_WISE_ID', 'utm_source', 'utm_content',
        frozenset(('wise.com', 'www.wise.com')),
        'https://wise.com/',
    ),
    'bounce': AffiliatePartnerSpec(
        'bounce', 'bounce_affiliate', 'Bounce',
        'CJ_AFFILIATE_BOUNCE_ID', 'ref', 'sub_id',
        frozenset(('usebounce.com', 'www.usebounce.com', 'bounce.com', 'www.bounce.com')),
        'https://bounce.com/',
    ),
    'meituan': AffiliatePartnerSpec(
        'meituan', 'meituan_affiliate', 'Meituan',
        'CJ_AFFILIATE_MEITUAN_ID', 'app_key', 'sid',
        frozenset(('www.meituan.com', 'meituan.com', 'i.meituan.com')),
        'https://www.meituan.com/',
    ),
    'douyin': AffiliatePartnerSpec(
        'douyin', 'douyin_affiliate', 'Douyin',
        'CJ_AFFILIATE_DOUYIN_ID', 'alliance_id', 'sub_id',
        frozenset(('www.douyin.com', 'douyin.com', 'v.douyin.com')),
        'https://www.douyin.com/',
    ),
}


@dataclass(frozen=True)
class OfficialVenueRule:
    venue_id: str
    official_name_en: str
    official_name_zh: str
    official_url: str
    keywords: tuple[str, ...]
    official_hosts: frozenset[str]


# Mirrors ios/Modules/CJShell/Sources/CJLioUser/LioAttractionBookingPartner.swift officialOnly.
OFFICIAL_ONLY_RULES: tuple[OfficialVenueRule, ...] = (
    OfficialVenueRule(
        'beijing.palace-museum',
        'The Palace Museum',
        '故宫博物院',
        'https://ticket.dpm.org.cn/',
        ('故宫', '故宫博物院', '紫禁城', 'palace museum', 'forbidden city'),
        frozenset(('dpm.org.cn', 'ticket.dpm.org.cn', 'www.dpm.org.cn')),
    ),
    OfficialVenueRule(
        'beijing.national-museum',
        'National Museum of China',
        '中国国家博物馆',
        'https://www.chnmuseum.cn/',
        ('国家博物馆', '中国国家博物馆', '国博', 'national museum of china', 'national museum'),
        frozenset(('chnmuseum.cn', 'www.chnmuseum.cn', 'pcticket.chnmuseum.cn')),
    ),
    OfficialVenueRule(
        'beijing.mao-mausoleum',
        'Chairman Mao Memorial Hall',
        '毛主席纪念堂',
        'https://cpc.people.com.cn/GB/143527/143528/index.html',
        ('毛主席纪念堂', 'mao mausoleum', 'chairman mao memorial'),
        frozenset(),
    ),
    OfficialVenueRule(
        'beijing.tiananmen-rostrum',
        "Tian'anmen Rostrum",
        '天安门城楼',
        'https://www.tiananmenchenglou.com/',
        ('天安门城楼', 'tiananmen rostrum', "tian'anmen rostrum", 'tiananmen gate tower'),
        frozenset(('tiananmenchenglou.com', 'www.tiananmenchenglou.com')),
    ),
    OfficialVenueRule(
        'beijing.tiananmen-square',
        "Tian'anmen Square",
        '天安门广场',
        'https://english.beijing.gov.cn/latest/news/202409/t20240923_3903395.html',
        ('天安门广场', '天安门', 'tiananmen square', "tian'anmen square", 'tiananmen', "tian'anmen"),
        frozenset(),
    ),
    OfficialVenueRule(
        'xian.shaanxi-history-museum',
        'Shaanxi History Museum',
        '陕西历史博物馆',
        'https://www.sxhm.com/guide.html',
        ('陕西历史博物馆', '陕历博', 'shaanxi history museum'),
        frozenset(('sxhm.com', 'www.sxhm.com', 'en.sxhm.com')),
    ),
)

OFFICIAL_ONLY_IDS: frozenset[str] = frozenset(rule.venue_id for rule in OFFICIAL_ONLY_RULES)


class UnsafeDestinationError(ValueError):
    """Raised when a destination URL is non-HTTPS or outside the partner host allowlist."""


@dataclass(frozen=True)
class AffiliateLinkResult:
    partner_id: str
    product_type: str
    url: str
    destination_url_hash: str
    sub_id: str
    affiliate_active: bool
    official_only: bool
    disclosure: str | None = None
    official_guidance_en: str | None = None
    official_guidance_zh: str | None = None


def _normalize_match_text(value: str | None) -> str:
    if not value:
        return ''
    return unicodedata.normalize('NFKC', value).casefold().strip()


def match_official_only(
    *,
    venue_id: str | None = None,
    venue_name: str | None = None,
    destination_url: str | None = None,
) -> OfficialVenueRule | None:
    """Return the matching OfficialVenueRule if the target must stay strictly official-only."""
    vid = _normalize_match_text(venue_id)
    vname = _normalize_match_text(venue_name)
    parsed_host = ''
    parsed_path_query = ''
    if destination_url:
        parsed = urlparse(destination_url)
        parsed_host = (parsed.hostname or '').casefold()
        parsed_path_query = _normalize_match_text(
            unquote_plus(unquote_plus(f'{parsed.path} {parsed.query}'))
        )

    for rule in OFFICIAL_ONLY_RULES:
        if vid and vid == rule.venue_id:
            return rule
        if parsed_host and parsed_host in rule.official_hosts:
            return rule
        for kw in rule.keywords:
            norm_kw = _normalize_match_text(kw)
            if vname and norm_kw in vname:
                return rule
            if parsed_path_query and (norm_kw in parsed_path_query or norm_kw.replace(' ', '-') in parsed_path_query):
                return rule
    return None


def make_anonymous_sub_id(
    session_seed: str | None,
    partner_id: str,
    product_type: str,
    *,
    secret: str | None = None,
) -> str:
    """Return a 32-char lowercase hex digest with zero PII (never embeds raw user/session values)."""
    seed = session_seed if (session_seed and session_seed.strip()) else secrets.token_hex(16)
    message = f'{partner_id}:{product_type}:{seed}'.encode('utf-8')
    if secret:
        return hmac.new(secret.encode('utf-8'), message, hashlib.sha256).hexdigest()[:32]
    return hashlib.sha256(message).hexdigest()[:32]


def hash_destination_url(url: str) -> str:
    return hashlib.sha256(url.encode('utf-8')).hexdigest()


def _validate_https_host(url: str, allowed_hosts: frozenset[str]) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or '').casefold()
    if parsed.scheme != 'https' or not host or host not in allowed_hosts:
        raise UnsafeDestinationError(f'unsafe destination host for partner link: {host or "invalid"}')
    return url


def build_affiliate_link(
    *,
    partner_id: str,
    product_type: str,
    destination_url: str | None = None,
    venue_id: str | None = None,
    venue_name: str | None = None,
    session_seed: str | None = None,
    env: Mapping[str, str] | None = None,
    switches: CommerceSwitches | None = None,
) -> AffiliateLinkResult:
    """Build a controlled L1 affiliate link or safely degrade to public/official-only."""
    source_env = os.environ if env is None else env
    active_switches = CommerceSwitches.from_env(source_env) if switches is None else switches

    official_rule = match_official_only(
        venue_id=venue_id,
        venue_name=venue_name,
        destination_url=destination_url,
    )
    if official_rule is not None:
        sub_id = make_anonymous_sub_id(
            session_seed,
            'official',
            product_type,
            secret=source_env.get(ENV_SUB_ID_SECRET),
        )
        return AffiliateLinkResult(
            partner_id='official',
            product_type=product_type,
            url=official_rule.official_url,
            destination_url_hash=hash_destination_url(official_rule.official_url),
            sub_id=sub_id,
            affiliate_active=False,
            official_only=True,
            disclosure=None,
            official_guidance_en=(
                f'{official_rule.official_name_en} sells tickets only through its official channel; '
                'Go2China never generates third-party affiliate or ticket-sniping links.'
            ),
            official_guidance_zh=(
                f'{official_rule.official_name_zh}仅限官方渠道预约购票，Go2China 不提供任何第三方分佣或代抢票链接。'
            ),
        )

    spec = PARTNER_SPECS.get(partner_id)
    if spec is None:
        raise ValueError(f'unsupported affiliate partner: {partner_id}')

    base_url = _validate_https_host(destination_url or spec.default_url, spec.allowed_hosts)
    sub_id = make_anonymous_sub_id(
        session_seed,
        spec.partner_id,
        product_type,
        secret=source_env.get(ENV_SUB_ID_SECRET),
    )

    affiliate_id = (source_env.get(spec.env_var) or '').strip()
    switch_allows = active_switches.new_sales_allowed(spec.supplier_key, product_type, is_affiliate=True)

    # Strip any caller-injected affiliate parameters when degrading to plain public URL.
    parsed = urlparse(base_url)
    clean_query = [
        (k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k not in (spec.id_param, spec.sub_id_param)
    ]

    if not switch_allows or not affiliate_id:
        plain_url = urlunparse(parsed._replace(query=urlencode(clean_query)))
        return AffiliateLinkResult(
            partner_id=spec.partner_id,
            product_type=product_type,
            url=plain_url,
            destination_url_hash=hash_destination_url(plain_url),
            sub_id=sub_id,
            affiliate_active=False,
            official_only=False,
            disclosure=None,
        )

    tagged_query = clean_query + [(spec.id_param, affiliate_id), (spec.sub_id_param, sub_id)]
    tagged_url = urlunparse(parsed._replace(query=urlencode(tagged_query)))
    return AffiliateLinkResult(
        partner_id=spec.partner_id,
        product_type=product_type,
        url=tagged_url,
        destination_url_hash=hash_destination_url(tagged_url),
        sub_id=sub_id,
        affiliate_active=True,
        official_only=False,
        disclosure=f'Partner link ({spec.display_name}): booking and payment happen on the partner site.',
    )
