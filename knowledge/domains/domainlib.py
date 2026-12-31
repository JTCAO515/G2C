#!/usr/bin/env python3
"""Zero-dependency validator, compliance gate, and deterministic index builder for `knowledge/domains/`.

Enforces fail-closed Schema B invariants across all vertical domain knowledge packs:
  1. Strict JSON parsing with duplicate-key rejection (no silent last-key-wins).
  2. Symlink and path-traversal rejection under the domains root.
  3. Exact root and entry contract (`schema.json` parity) with globally unique `pack_id` and `entry.id`.
  4. Evidence stratification: only `official_fact` and `community_experience` are admitted; `S3` is
     strictly forbidden from escalating into `official_fact` (`official_fact` requires `source_tier`
     in `S1`/`S2` and at least one `S1`/`S2` source record).
  5. Strict `https://` direct source URL verification:
     - Blocks credentials, explicit ports, whitespace, raw IP literals, placeholder hosts, search
       result URLs, crowdsourced wikis, third-party OTAs, AI redirect wrappers, URL shorteners,
       personal/unverified cloud docs, impostor airport domains, and affiliate/tracking query params.
  6. Strict ISO calendar dates (`YYYY-MM-DD`) with `expires_on > checked_on`.
  7. Compliance and safety redlines:
     - Zero VPN / GFW circumvention tool recommendations;
     - Zero counterfeit / replica / knockoff market or goods promotion;
     - Zero clinical prescription, dosing, or diagnostic treatment directives;
     - Mandatory non-clinical `compliance_boundary` across `care-and-wellness` and ADR-0018
       `official_only=true` / `partner_links=false` across public hospital international departments;
     - Mandatory explicit cross-contamination / cross-contact safety disclaimer on allergen entries.
  8. Deterministic `index.v1.json` manifest with single-pass read/verify (`--write` / `--check`).

Usage:
  python3 knowledge/domains/domainlib.py --check
  python3 knowledge/domains/domainlib.py --write
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import parse_qsl, urlsplit

DOMAINS_DIR = Path(__file__).resolve().parent
REPO_ROOT = DOMAINS_DIR.parents[1]
INDEX_FILENAME = 'index.v1.json'
SCHEMA_FILENAME = 'schema.json'
INDEX_VERSION = 'g2c-domain-knowledge-index.1'

DOMAIN_DIR_TO_CODE: dict[str, str] = {
    'accessibility-senior-and-solo-travel': 'accessibility_senior_solo',
    'attractions-booking-master': 'booking_rules',
    'care-and-wellness': 'care_and_wellness',
    'community-and-pitfalls': 'community_pitfalls',
    'corridors-and-decisions': 'corridors_decisions',
    'events-cruise-gba': 'events_cruise_gba',
    'experiences-nightlife-family': 'experiences_nightlife_family',
    'food-and-allergens': 'food_and_allergens',
    'living-and-expat-ops': 'living_and_expat_ops',
    'payments-tax-refund-and-shopping': 'payments_tax_shopping',
    'policies-and-safety': 'policies_safety',
    'services-and-channels': 'services_channels',
    'sourcing-and-trade-fairs': 'sourcing_and_trade_fairs',
    'transit-hubs-and-ports-240h': 'transit_hubs_240h',
    'transport': 'transport',
    'winter-ski-and-outdoor': 'winter_ski_and_outdoor',
}
CODE_TO_DOMAIN_DIR: dict[str, str] = {code: folder for folder, code in DOMAIN_DIR_TO_CODE.items()}
ALLOWED_ENTRY_DOMAINS: frozenset[str] = frozenset(DOMAIN_DIR_TO_CODE.values())

VALID_EVIDENCE_TYPES: tuple[str, ...] = ('official_fact', 'community_experience')
VALID_SOURCE_TIERS: tuple[str, ...] = ('S1', 'S2', 'S3')
OFFICIAL_SOURCE_TIERS: frozenset[str] = frozenset(('S1', 'S2'))
VALID_CONFIDENCE: frozenset[str] = frozenset(('high', 'medium', 'low'))
VALID_UPDATE_CADENCE: frozenset[str] = frozenset(
    ('monthly', 'quarterly', 'seasonal', 'semiannual', 'event_driven')
)
VALID_TTL_TIERS: frozenset[str] = frozenset(('volatile_s1', 'semi_stable', 'evergreen'))
TTL_GOVERNANCE_KEYS: frozenset[str] = frozenset(
    ('tier', 'policy_days', 'original_expires_on', 'adjusted_on', 'reason')
)
FORBIDDEN_NONCANONICAL_CITY_SLUGS: dict[str, str] = {
    'hong_kong': 'hongkong',
    'macao': 'macau',
    'garze': 'ganzi',
    'national': 'nationwide',
}
CANONICAL_CITY_SLUG_RE = re.compile(r'^[a-z0-9]+(?:_[a-z0-9]+)?$')

PACK_KEYS: frozenset[str] = frozenset(('version', 'domain', 'pack_id', 'generated_on', 'entries'))
ENTRY_REQUIRED_KEYS: frozenset[str] = frozenset((
    'id', 'domain', 'subtopic', 'cities', 'evidence_type', 'source_tier', 'confidence',
    'checked_on', 'expires_on', 'update_cadence', 'title_zh', 'title_en', 'summary_zh', 'summary_en',
    'applicability', 'actionable_steps_zh', 'actionable_steps_en', 'pitfalls_or_warnings',
    'structured_facts', 'sources', 'conflicts', 'needs_recheck_fields',
))
ENTRY_OPTIONAL_KEYS: frozenset[str] = frozenset(('tags', 'dual_verified', 'ttl_tier', 'ttl_governance'))
APPLICABILITY_KEYS: frozenset[str] = frozenset(('who', 'when', 'conditions', 'limitations'))
SOURCE_KEYS: frozenset[str] = frozenset(('url', 'publisher', 'tier', 'excerpt'))

PACK_ID_RE = re.compile(r'^[a-z0-9][a-z0-9._-]{2,127}$')
ENTRY_ID_RE = re.compile(r'^[a-z0-9][a-z0-9_-]*\.[a-z0-9][a-z0-9._-]{0,158}$')
ISO_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')

FORBIDDEN_SEARCH_PATTERNS: tuple[str, ...] = (
    'google.com/search',
    'bing.com/search',
    'baidu.com/s?',
    'duckduckgo.com/?q=',
    'sogou.com/web?',
    'so.com/s?',
)
FORBIDDEN_HOSTS: frozenset[str] = frozenset((
    'localhost', '127.0.0.1', '0.0.0.0', 'example.com', 'example.org', 'example.net', 'example.invalid',
))

# Hardcoded source provenance blocklists (matched on exact host or subdomain suffix).
FORBIDDEN_WIKI_DOMAINS: tuple[str, ...] = (
    'wikipedia.org',
    'wikivoyage.org',
    'wikimedia.org',
    'baike.baidu.com',
    'baike.com',
    'fandom.com',
    'nightlifeasia.wiki',
)
FORBIDDEN_OTA_DOMAINS: tuple[str, ...] = (
    'trip.com',
    'ctrip.com',
    'c-ctrip.com',
    'ctripcorp.com',
    'tripcdn.com',
    'klook.com',
    'getyourguide.com',
    'viator.com',
    'qunar.com',
    'traveloka.com',
    'booking.com',
    'agoda.com',
    'expedia.com',
    'hotels.com',
    'fliggy.com',
    'tuniu.com',
    'ly.com',
    'elong.com',
    'airbnb.com',
    'kayak.com',
    'trivago.com',
    'makemytrip.com',
)
FORBIDDEN_AI_REDIRECT_DOMAINS: tuple[str, ...] = (
    'vertexaisearch.cloud.google.com',
    'grounding.googleapis.com',
)
FORBIDDEN_SHORTENER_DOMAINS: tuple[str, ...] = (
    'bit.ly',
    't.co',
    'tinyurl.com',
    'goo.gl',
    'ow.ly',
    'rb.gy',
    'shorturl.at',
    'dwz.cn',
    'url.cn',
    'is.gd',
    'buff.ly',
)
FORBIDDEN_UNTRUSTED_DOC_OR_IMPOSTOR_DOMAINS: tuple[str, ...] = (
    'docs.feishu.cn',
    'feishu.cn',
    'docs.google.com',
    'notion.site',
    'shanghai-airport.com',  # unofficial impostor; official Shanghai Airport domain is shanghaiairport.com
)
FORBIDDEN_DOMAIN_CATEGORIES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ('crowdsourced_wiki', FORBIDDEN_WIKI_DOMAINS),
    ('third_party_ota', FORBIDDEN_OTA_DOMAINS),
    ('ai_redirect_wrapper', FORBIDDEN_AI_REDIRECT_DOMAINS),
    ('url_shortener', FORBIDDEN_SHORTENER_DOMAINS),
    ('untrusted_personal_doc_or_impostor', FORBIDDEN_UNTRUSTED_DOC_OR_IMPOSTOR_DOMAINS),
)
FORBIDDEN_AFFILIATE_QUERY_EXACT: frozenset[str] = frozenset((
    'aff', 'aff_id', 'affid', 'affiliate', 'affiliate_id', 'allianceid', 'sid', 'ref',
    'partner_id', 'ouid', 'click_id', 'fbclid', 'gclid',
))
FORBIDDEN_AFFILIATE_QUERY_PREFIXES: tuple[str, ...] = ('utm_', 'aff_', 'affiliate_')

# Compliance redlines (zero false positives on legitimate customs/scam/non-clinical disclaimers).
FORBIDDEN_VPN_RE = re.compile(
    r'(?:'
    r'\b(?:vpn|shadowsocks|v2ray|vmess|vless|trojan-go|clashx?|wireguard|openvpn|'
    r'mullvad|expressvpn|nordvpn|astrill|letsvpn|surge\s+proxy)\b|'
    r'翻墙|科学上网|买梯子|搭梯子|代理翻墙|绕过防火墙|'
    r'\bcircumvent(?:ing)?\s+(?:the\s+)?(?:firewall|gfw|great\s+firewall)\b'
    r')',
    re.IGNORECASE,
)

FORBIDDEN_COUNTERFEIT_RE = re.compile(
    r'(?:'
    r'高仿|超A货?|精仿|复刻表|复刻包|假名牌|A货市场|买A货|山寨名牌|买假货|假货市场|'
    r'三元里皮具城假|站西钟表仿|罗湖商业城仿|桂花岗高仿|'
    r'\b(?:superfake|super-fake|knockoff|knock-off|'
    r'replica\s+(?:watch|bag|shoe|luxury|market|goods|designer)|'
    r'fake\s+(?:luxury|designer|rolex|gucci|louis\s+vuitton|hermes|chanel|nike|bag|watch)|'
    r'1:1\s+(?:copy|replica)|rep\s+market|bootleg\s+luxury|'
    r'buy\s+counterfeit|where\s+to\s+buy\s+fake)\b|'
    r'contrefa[çc]on|fausse\s+marque|f[äa]lschung|コピー品|偽ブランド|짝퉁|이미테이션'
    r')',
    re.IGNORECASE,
)

FORBIDDEN_CLINICAL_RX_RE = re.compile(
    r'(?:'
    r'建议服用|推荐服用|口服\s*\d+\s*(?:mg|毫克|片|粒)|每日[一二三四1-4]次每次\d+|'
    r'开具处方|处方药推荐|临床用药方案|确诊为|治疗方案推荐|停用处方药|'
    r'\b(?:prescribed?\s+dosage|recommended\s+dosage|take\s+\d+\s*(?:mg|ml|tablets?|capsules?)|'
    r'we\s+recommend\s+taking\s+(?:ibuprofen|amoxicillin|antibiotics?|steroids?|metformin)|'
    r'clinical\s+treatment\s+plan|cures?\s+(?:cancer|diabetes|hypertension)|'
    r'stop\s+taking\s+your\s+(?:medication|prescription))\b'
    r')',
    re.IGNORECASE,
)

FORBIDDEN_ILLEGAL_RE = re.compile(
    r'(?:地下钱庄|黑市换汇|非法换汇|\b(?:underground\s+bank|black[- ]market\s+currency|unlicensed\s+gambl\w*)\b)',
    re.IGNORECASE,
)

COMPLIANCE_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('vpn_circumvention', FORBIDDEN_VPN_RE),
    ('counterfeit_promotion', FORBIDDEN_COUNTERFEIT_RE),
    ('clinical_prescription_redline', FORBIDDEN_CLINICAL_RX_RE),
    ('illegal_financial_or_gambling', FORBIDDEN_ILLEGAL_RE),
)

ALLERGEN_STRICT_FILES: frozenset[str] = frozenset((
    'food-and-allergens/regional-cuisine-allergen-matrix.v1.json',
    'food-and-allergens/vegetarian-vegan-buddhist-dining.v1.json',
    'food-and-allergens/kb52-cuisine-beijing-shandong-dongbei-shanxi.v1.json',
    'food-and-allergens/kb52-cuisine-cantonese-dimsum-chaoshan-fujian.v1.json',
    'food-and-allergens/kb52-cuisine-jiangnan-huaiyang-hangzhou-anhui.v1.json',
    'food-and-allergens/kb52-cuisine-sichuan-chongqing-hunan-guizhou.v1.json',
    'food-and-allergens/kb52-cuisine-xinjiang-northwest-yunnan-streetfood.v1.json',
))
ALLERGEN_SUBTOPIC_MARKERS: tuple[str, ...] = (
    'allergen', 'allergy', 'gluten', 'celiac', 'peanut', 'sesame', 'shellfish', 'nut_allerg',
)
# Tightened allergen disclaimer guard: requires explicit cross-contamination / cross-contact language.
ALLERGEN_DISCLAIMER_RE = re.compile(
    r'(?:交叉污染|交叉接触|cross[- ]?contamination|cross[- ]?contact)',
    re.IGNORECASE,
)

NONCLINICAL_BOUNDARY_ENTRY_IDS: frozenset[str] = frozenset((
    'safety.altitude.itinerary-pacing-nonclinical',
    'senior.emergency.120-and-public-international-medical-card',
))


class DomainKnowledgeInvalid(ValueError):
    """Raised when domain knowledge packs or index fail strict schema or compliance validation."""


@dataclass(frozen=True)
class LoadedPack:
    domain_dir: str
    rel_path: str
    pack_id: str
    domain: str
    generated_on: str
    sha256: str
    doc: dict[str, Any]


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise DomainKnowledgeInvalid(f'duplicate JSON key: {key!r}')
        out[key] = value
    return out


def parse_strict_json_bytes(raw: bytes, *, context: str = '<memory>') -> Any:
    try:
        text = raw.decode('utf-8')
    except UnicodeError as exc:
        raise DomainKnowledgeInvalid(f'{context}: invalid UTF-8: {exc}') from exc
    try:
        return json.loads(text, object_pairs_hook=_reject_duplicate_keys)
    except DomainKnowledgeInvalid:
        raise
    except ValueError as exc:
        raise DomainKnowledgeInvalid(f'{context}: invalid JSON: {exc}') from exc


def parse_iso_date(value: Any, *, field: str, context: str, errors: list[str]) -> date | None:
    if not isinstance(value, str) or ISO_DATE_RE.fullmatch(value) is None:
        errors.append(f'{context}: {field} must be YYYY-MM-DD, got {value!r}')
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        errors.append(f'{context}: {field} is not a valid calendar date: {value!r}')
        return None


def _check_non_empty_str(value: Any, *, field: str, context: str, errors: list[str]) -> str | None:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        errors.append(f'{context}: {field} must be a non-empty trimmed string')
        return None
    return value


def _check_non_empty_str_list(
    value: Any,
    *,
    field: str,
    context: str,
    errors: list[str],
    allow_empty: bool = False,
    unique: bool = False,
) -> list[str]:
    if not isinstance(value, list):
        errors.append(f'{context}: {field} must be a list of strings')
        return []
    if not allow_empty and not value:
        errors.append(f'{context}: {field} must be a non-empty list')
        return []
    seen: set[str] = set()
    cleaned: list[str] = []
    for idx, item in enumerate(value):
        if not isinstance(item, str) or not item.strip() or item != item.strip():
            errors.append(f'{context}: {field}[{idx}] must be a non-empty trimmed string')
            continue
        if unique and item in seen:
            errors.append(f'{context}: {field} contains duplicate value {item!r}')
            continue
        seen.add(item)
        cleaned.append(item)
    return cleaned


def _host_matches_domain(host: str, domain: str) -> bool:
    return host == domain or host.endswith('.' + domain)


def validate_https_url(url: Any, *, context: str, errors: list[str]) -> None:
    if not isinstance(url, str) or not url.strip() or url != url.strip():
        errors.append(f'{context}: URL must be a non-empty trimmed string, got {url!r}')
        return
    if any(ch.isspace() for ch in url):
        errors.append(f'{context}: URL must not contain whitespace: {url!r}')
        return
    parts = urlsplit(url)
    if parts.scheme != 'https':
        errors.append(f'{context}: URL must use strict https:// scheme: {url!r}')
        return
    if parts.username or parts.password:
        errors.append(f'{context}: URL must not contain embedded credentials: {url!r}')
        return
    if parts.port is not None:
        errors.append(f'{context}: URL must not specify an explicit port: {url!r}')
        return
    host = (parts.hostname or '').lower().rstrip('.')
    if not host:
        errors.append(f'{context}: URL host is missing: {url!r}')
        return
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        errors.append(f'{context}: raw IP host forbidden as source: {url!r}')
        return
    if '.' not in host or host in FORBIDDEN_HOSTS or host.endswith('.invalid'):
        errors.append(f'{context}: URL host is invalid or placeholder: {url!r}')
        return
    for category, blocked_domains in FORBIDDEN_DOMAIN_CATEGORIES:
        for domain in blocked_domains:
            if _host_matches_domain(host, domain):
                errors.append(f'{context}: forbidden source domain ({category}:{domain}): {url!r}')
                return
    low = url.lower()
    for bad in FORBIDDEN_SEARCH_PATTERNS:
        if bad in low:
            errors.append(f'{context}: search-result page URL forbidden as source: {url!r}')
            return
    for qkey, _ in parse_qsl(parts.query, keep_blank_values=True):
        qkl = qkey.lower()
        if qkl in FORBIDDEN_AFFILIATE_QUERY_EXACT or any(
            qkl.startswith(prefix) for prefix in FORBIDDEN_AFFILIATE_QUERY_PREFIXES
        ):
            errors.append(f'{context}: forbidden affiliate/tracking query parameter {qkey!r}: {url!r}')
            return


def scan_compliance_redlines(value: Any, *, context: str, errors: list[str]) -> None:
    """Recursively scan strings in an entry against compliance and safety redlines."""
    if isinstance(value, str):
        for rule_name, pattern in COMPLIANCE_RULES:
            hit = pattern.search(value)
            if hit:
                errors.append(f'{context}: compliance redline {rule_name} matched {hit.group(0)!r}')
        return
    if isinstance(value, dict):
        for key, item in value.items():
            scan_compliance_redlines(key, context=f'{context}.key', errors=errors)
            scan_compliance_redlines(item, context=f'{context}.{key}', errors=errors)
        return
    if isinstance(value, list):
        for idx, item in enumerate(value):
            scan_compliance_redlines(item, context=f'{context}[{idx}]', errors=errors)


def _needs_allergen_disclaimer(rel_path: str, entry: dict[str, Any]) -> bool:
    if rel_path in ALLERGEN_STRICT_FILES:
        return True
    eid = str(entry.get('id', '')).lower()
    subtopic = str(entry.get('subtopic', '')).lower()
    if subtopic == 'cuisine_menu_decoder':
        return True
    if '.allergens.' in eid or eid.endswith('-allergens'):
        return True
    if subtopic == 'allergens_dietary' and '.dietary.' in eid:
        return False
    return any(marker in subtopic for marker in ALLERGEN_SUBTOPIC_MARKERS)


def validate_entry(
    entry: Any,
    *,
    domain_dir: str,
    rel_path: str,
    index: int,
    seen_ids: set[str],
    errors: list[str],
) -> None:
    ctx = f'{rel_path}[{index}:{entry.get("id", "?") if isinstance(entry, dict) else "?"}]'
    if not isinstance(entry, dict):
        errors.append(f'{ctx}: entry must be a JSON object')
        return

    keys = set(entry.keys())
    missing = ENTRY_REQUIRED_KEYS - keys
    extra = keys - (ENTRY_REQUIRED_KEYS | ENTRY_OPTIONAL_KEYS)
    if missing:
        errors.append(f'{ctx}: missing required keys {sorted(missing)}')
    if extra:
        errors.append(f'{ctx}: unexpected extra keys {sorted(extra)}')

    eid = entry.get('id')
    if not isinstance(eid, str) or ENTRY_ID_RE.fullmatch(eid) is None:
        errors.append(f'{ctx}: id must be a dotted lowercase slug, got {eid!r}')
    elif eid in seen_ids:
        errors.append(f'{ctx}: duplicate entry id across corpus: {eid!r}')
    else:
        seen_ids.add(eid)

    entry_domain = entry.get('domain')
    if entry_domain not in ALLOWED_ENTRY_DOMAINS:
        errors.append(f'{ctx}: invalid entry domain {entry_domain!r}')

    for text_field in ('subtopic', 'title_zh', 'title_en', 'summary_zh', 'summary_en'):
        _check_non_empty_str(entry.get(text_field), field=text_field, context=ctx, errors=errors)

    cities_cleaned = _check_non_empty_str_list(entry.get('cities'), field='cities', context=ctx, errors=errors, unique=True)
    for city_slug in cities_cleaned:
        if city_slug in FORBIDDEN_NONCANONICAL_CITY_SLUGS:
            errors.append(
                f'{ctx}: non-canonical city slug {city_slug!r} must be normalized to '
                f'{FORBIDDEN_NONCANONICAL_CITY_SLUGS[city_slug]!r}'
            )
        elif CANONICAL_CITY_SLUG_RE.fullmatch(city_slug) is None:
            errors.append(f'{ctx}: invalid city slug format {city_slug!r}')
    if 'tags' in entry:
        _check_non_empty_str_list(
            entry.get('tags'), field='tags', context=ctx, errors=errors, allow_empty=True, unique=True
        )
    if 'dual_verified' in entry and not isinstance(entry.get('dual_verified'), bool):
        errors.append(f'{ctx}: dual_verified must be a boolean, got {entry.get("dual_verified")!r}')
    ttl_tier = entry.get('ttl_tier')
    if 'ttl_tier' in entry and ttl_tier not in VALID_TTL_TIERS:
        errors.append(f'{ctx}: invalid ttl_tier {ttl_tier!r}')
    ttl_gov = entry.get('ttl_governance')
    if 'ttl_governance' in entry:
        if not isinstance(ttl_gov, dict) or set(ttl_gov.keys()) != TTL_GOVERNANCE_KEYS:
            errors.append(
                f'{ctx}: ttl_governance must be an object with exact keys {sorted(TTL_GOVERNANCE_KEYS)}'
            )
        else:
            gov_tier = ttl_gov.get('tier')
            if gov_tier not in VALID_TTL_TIERS:
                errors.append(f'{ctx}: invalid ttl_governance.tier {gov_tier!r}')
            elif ttl_tier is not None and gov_tier != ttl_tier:
                errors.append(f'{ctx}: ttl_governance.tier ({gov_tier!r}) must match ttl_tier ({ttl_tier!r})')
            pdays = ttl_gov.get('policy_days')
            if isinstance(pdays, bool) or not isinstance(pdays, int) or not (1 <= pdays <= 730):
                errors.append(f'{ctx}: ttl_governance.policy_days must be int in 1..730, got {pdays!r}')
            orig_exp = parse_iso_date(
                ttl_gov.get('original_expires_on'),
                field='ttl_governance.original_expires_on',
                context=ctx,
                errors=errors,
            )
            parse_iso_date(
                ttl_gov.get('adjusted_on'),
                field='ttl_governance.adjusted_on',
                context=ctx,
                errors=errors,
            )
            _check_non_empty_str(
                ttl_gov.get('reason'),
                field='ttl_governance.reason',
                context=ctx,
                errors=errors,
            )
            if gov_tier == 'volatile_s1' and orig_exp is not None:
                cur_exp = parse_iso_date(entry.get('expires_on'), field='expires_on', context=ctx, errors=[])
                if cur_exp is not None and cur_exp > orig_exp:
                    errors.append(
                        f'{ctx}: volatile_s1 entry must not extend expires_on ({cur_exp}) beyond original_expires_on ({orig_exp})'
                    )

    evidence_type = entry.get('evidence_type')
    if evidence_type not in VALID_EVIDENCE_TYPES:
        errors.append(
            f'{ctx}: evidence_type must be in {VALID_EVIDENCE_TYPES}, got {evidence_type!r}'
        )
    source_tier = entry.get('source_tier')
    if source_tier not in VALID_SOURCE_TIERS:
        errors.append(f'{ctx}: source_tier must be in {VALID_SOURCE_TIERS}, got {source_tier!r}')

    if evidence_type == 'official_fact' and source_tier not in OFFICIAL_SOURCE_TIERS:
        errors.append(
            f'{ctx}: S3 escalation forbidden — official_fact requires source_tier in S1/S2, got {source_tier!r}'
        )

    if entry.get('confidence') not in VALID_CONFIDENCE:
        errors.append(f'{ctx}: invalid confidence {entry.get("confidence")!r}')
    if entry.get('update_cadence') not in VALID_UPDATE_CADENCE:
        errors.append(f'{ctx}: invalid update_cadence {entry.get("update_cadence")!r}')

    checked_on = parse_iso_date(entry.get('checked_on'), field='checked_on', context=ctx, errors=errors)
    expires_on = parse_iso_date(entry.get('expires_on'), field='expires_on', context=ctx, errors=errors)
    if checked_on is not None and expires_on is not None and expires_on <= checked_on:
        errors.append(f'{ctx}: expires_on ({expires_on}) must be strictly after checked_on ({checked_on})')

    app = entry.get('applicability')
    if not isinstance(app, dict) or set(app.keys()) != APPLICABILITY_KEYS:
        errors.append(f'{ctx}: applicability must be an object with exact keys {sorted(APPLICABILITY_KEYS)}')
    else:
        _check_non_empty_str(app.get('who'), field='applicability.who', context=ctx, errors=errors)
        _check_non_empty_str(app.get('when'), field='applicability.when', context=ctx, errors=errors)
        _check_non_empty_str_list(
            app.get('conditions'), field='applicability.conditions', context=ctx, errors=errors
        )
        _check_non_empty_str_list(
            app.get('limitations'), field='applicability.limitations', context=ctx, errors=errors
        )

    _check_non_empty_str_list(
        entry.get('actionable_steps_zh'), field='actionable_steps_zh', context=ctx, errors=errors
    )
    _check_non_empty_str_list(
        entry.get('actionable_steps_en'), field='actionable_steps_en', context=ctx, errors=errors
    )
    _check_non_empty_str_list(
        entry.get('pitfalls_or_warnings'), field='pitfalls_or_warnings', context=ctx, errors=errors
    )
    _check_non_empty_str_list(
        entry.get('conflicts'), field='conflicts', context=ctx, errors=errors, allow_empty=True
    )
    _check_non_empty_str_list(
        entry.get('needs_recheck_fields'),
        field='needs_recheck_fields',
        context=ctx,
        errors=errors,
        allow_empty=True,
    )

    sf = entry.get('structured_facts')
    if not isinstance(sf, dict) or not sf:
        errors.append(f'{ctx}: structured_facts must be a non-empty JSON object')

    sources = entry.get('sources')
    if not isinstance(sources, list) or not sources:
        errors.append(f'{ctx}: sources must be a non-empty list of source objects')
    else:
        source_tiers_found: list[str] = []
        for sidx, src in enumerate(sources):
            sctx = f'{ctx}.sources[{sidx}]'
            if not isinstance(src, dict) or set(src.keys()) != SOURCE_KEYS:
                errors.append(f'{sctx}: source must have exact keys {sorted(SOURCE_KEYS)}')
                continue
            validate_https_url(src.get('url'), context=f'{sctx}.url', errors=errors)
            _check_non_empty_str(src.get('publisher'), field='publisher', context=sctx, errors=errors)
            _check_non_empty_str(src.get('excerpt'), field='excerpt', context=sctx, errors=errors)
            stier = src.get('tier')
            if stier not in VALID_SOURCE_TIERS:
                errors.append(f'{sctx}: invalid source tier {stier!r}')
            else:
                source_tiers_found.append(stier)
        if evidence_type == 'official_fact' and not any(t in OFFICIAL_SOURCE_TIERS for t in source_tiers_found):
            errors.append(
                f'{ctx}: S3 escalation forbidden — official_fact must include at least one S1/S2 source, '
                f'got tiers {source_tiers_found!r}'
            )

    # Compliance & safety redlines across entire entry.
    scan_compliance_redlines(entry, context=ctx, errors=errors)

    # Domain-specific non-clinical medical & high-altitude safety guard.
    if isinstance(sf, dict) and (domain_dir == 'care-and-wellness' or eid in NONCLINICAL_BOUNDARY_ENTRY_IDS):
        cb = sf.get('compliance_boundary')
        if not isinstance(cb, str) or not cb.strip():
            errors.append(
                f'{ctx}: non-clinical health/altitude entry must declare non-empty structured_facts.compliance_boundary'
            )
        if (
            rel_path == 'care-and-wellness/public-international-medical-depts.v1.json'
            or eid == 'senior.emergency.120-and-public-international-medical-card'
        ):
            if sf.get('official_only') is not True or sf.get('partner_links') is not False:
                errors.append(
                    f'{ctx}: public international medical dept entry must enforce official_only=true and partner_links=false'
                )

    # Domain-specific allergen cross-contamination / cross-contact safety disclaimer guard.
    if _needs_allergen_disclaimer(rel_path, entry):
        safety_texts = []
        if isinstance(entry.get('pitfalls_or_warnings'), list):
            safety_texts.extend(s for s in entry['pitfalls_or_warnings'] if isinstance(s, str))
        if isinstance(app, dict) and isinstance(app.get('limitations'), list):
            safety_texts.extend(s for s in app['limitations'] if isinstance(s, str))
        if not ALLERGEN_DISCLAIMER_RE.search('\n'.join(safety_texts)):
            errors.append(
                f'{ctx}: allergen entry missing mandatory cross-contamination / cross-contact safety disclaimer'
            )


def validate_pack_document(
    doc: Any,
    *,
    domain_dir: str,
    rel_path: str,
    seen_pack_ids: set[str],
    seen_entry_ids: set[str],
    errors: list[str],
) -> None:
    if not isinstance(doc, dict):
        errors.append(f'{rel_path}: root JSON must be an object')
        return
    if set(doc.keys()) != PACK_KEYS:
        errors.append(f'{rel_path}: root must have exact keys {sorted(PACK_KEYS)}, got {sorted(doc.keys())}')
        return
    version = doc.get('version')
    if isinstance(version, bool) or version != 1:
        errors.append(f'{rel_path}: version must be integer 1, got {version!r}')

    expected_domain = DOMAIN_DIR_TO_CODE.get(domain_dir)
    if expected_domain is None:
        errors.append(f'{rel_path}: unknown domain directory {domain_dir!r}')
    elif doc.get('domain') != expected_domain:
        errors.append(
            f'{rel_path}: root domain {doc.get("domain")!r} does not match directory {domain_dir!r} ({expected_domain!r})'
        )

    pack_id = doc.get('pack_id')
    if not isinstance(pack_id, str) or PACK_ID_RE.fullmatch(pack_id) is None:
        errors.append(f'{rel_path}: invalid pack_id {pack_id!r}')
    elif pack_id in seen_pack_ids:
        errors.append(f'{rel_path}: duplicate pack_id across corpus: {pack_id!r}')
    else:
        seen_pack_ids.add(pack_id)

    parse_iso_date(doc.get('generated_on'), field='generated_on', context=rel_path, errors=errors)

    entries = doc.get('entries')
    if not isinstance(entries, list) or not entries:
        errors.append(f'{rel_path}: entries must be a non-empty list')
        return

    for idx, entry in enumerate(entries):
        validate_entry(
            entry,
            domain_dir=domain_dir,
            rel_path=rel_path,
            index=idx,
            seen_ids=seen_entry_ids,
            errors=errors,
        )


def _check_safe_path(path: Path, root_resolved: Path, *, label: str, errors: list[str]) -> bool:
    if path.is_symlink():
        errors.append(f'symlink forbidden under domains root: {label}')
        return False
    try:
        resolved = path.resolve(strict=True)
    except OSError as exc:
        errors.append(f'unresolvable path under domains root ({label}): {exc}')
        return False
    if not resolved.is_relative_to(root_resolved):
        errors.append(f'path escapes domains root: {label}')
        return False
    return True


def discover_pack_files(root: Path = DOMAINS_DIR) -> tuple[list[tuple[str, Path]], list[str]]:
    """Return sorted (domain_dir, path) tuples and any directory-hygiene / symlink errors."""
    root = Path(root)
    errors: list[str] = []
    if root.is_symlink():
        return [], [f'domains root must not be a symlink: {root}']
    if not root.is_dir():
        return [], [f'domains root does not exist: {root}']
    root_resolved = root.resolve()

    packs: list[tuple[str, Path]] = []
    for child in sorted(root.iterdir()):
        if child.name.startswith('.') or child.name == '__pycache__':
            continue
        if not _check_safe_path(child, root_resolved, label=child.name, errors=errors):
            continue
        if child.is_file():
            if child.name not in (INDEX_FILENAME, SCHEMA_FILENAME, 'domainlib.py'):
                errors.append(f'unexpected top-level file in domains root: {child.name}')
            continue
        if not child.is_dir():
            continue
        domain_dir = child.name
        if domain_dir not in DOMAIN_DIR_TO_CODE:
            errors.append(f'unapproved domain directory in knowledge/domains: {domain_dir!r}')
            continue
        domain_files = sorted(p for p in child.iterdir() if not p.name.startswith('.'))
        v1_files = []
        for path in domain_files:
            rel_label = f'{domain_dir}/{path.name}'
            if not _check_safe_path(path, root_resolved, label=rel_label, errors=errors):
                continue
            if path.is_file() and path.name.endswith('.v1.json'):
                v1_files.append(path)
            else:
                errors.append(f'unexpected non-.v1.json artifact in {domain_dir}/: {path.name}')
        if not v1_files:
            errors.append(f'domain directory {domain_dir}/ contains no .v1.json packs')
        for path in v1_files:
            packs.append((domain_dir, path))

    if not packs:
        errors.append(f'no .v1.json domain packs found under {root}')
    return packs, errors


def validate_corpus(root: Path = DOMAINS_DIR) -> tuple[list[LoadedPack], list[str]]:
    """Load and validate every domain pack under `root`. Returns (loaded_packs, errors)."""
    root = Path(root)
    discovered, errors = discover_pack_files(root)
    seen_pack_ids: set[str] = set()
    seen_entry_ids: set[str] = set()
    loaded: list[LoadedPack] = []

    for domain_dir, path in discovered:
        rel_path = path.relative_to(root).as_posix()
        try:
            raw = path.read_bytes()
        except OSError as exc:
            errors.append(f'{rel_path}: unreadable file: {exc}')
            continue
        digest = hashlib.sha256(raw).hexdigest()
        try:
            doc = parse_strict_json_bytes(raw, context=rel_path)
        except DomainKnowledgeInvalid as exc:
            errors.append(str(exc))
            continue

        before = len(errors)
        validate_pack_document(
            doc,
            domain_dir=domain_dir,
            rel_path=rel_path,
            seen_pack_ids=seen_pack_ids,
            seen_entry_ids=seen_entry_ids,
            errors=errors,
        )
        if len(errors) == before:
            loaded.append(
                LoadedPack(
                    domain_dir=domain_dir,
                    rel_path=rel_path,
                    pack_id=doc['pack_id'],
                    domain=doc['domain'],
                    generated_on=doc['generated_on'],
                    sha256=digest,
                    doc=doc,
                )
            )
    return loaded, errors


def load_corpus(root: Path = DOMAINS_DIR) -> list[LoadedPack]:
    """Fail-closed corpus loader raising DomainKnowledgeInvalid on any violation."""
    loaded, errors = validate_corpus(root)
    if errors:
        preview = '; '.join(errors[:10])
        suffix = f' (+{len(errors) - 10} more)' if len(errors) > 10 else ''
        raise DomainKnowledgeInvalid(f'domain knowledge validation failed ({len(errors)} errors): {preview}{suffix}')
    return loaded


def build_index_from_packs(packs: list[LoadedPack]) -> dict[str, Any]:
    """Compute deterministic `index.v1.json` manifest from already-loaded, validated packs."""
    evidence_counts = {ev: 0 for ev in VALID_EVIDENCE_TYPES}
    source_tier_counts = {tier: 0 for tier in VALID_SOURCE_TIERS}
    by_domain: dict[str, list[LoadedPack]] = {}
    for pack in packs:
        by_domain.setdefault(pack.domain_dir, []).append(pack)

    domains_list: list[dict[str, Any]] = []
    corpus_hasher = hashlib.sha256()
    total_entries = 0

    for domain_dir in sorted(by_domain.keys()):
        domain_packs = sorted(by_domain[domain_dir], key=lambda item: item.rel_path)
        domain_ev = {ev: 0 for ev in VALID_EVIDENCE_TYPES}
        domain_entries = 0
        files_list: list[dict[str, Any]] = []

        for pack in domain_packs:
            file_ev = {ev: 0 for ev in VALID_EVIDENCE_TYPES}
            entries = pack.doc['entries']
            for entry in entries:
                ev = entry['evidence_type']
                tier = entry['source_tier']
                file_ev[ev] += 1
                domain_ev[ev] += 1
                evidence_counts[ev] += 1
                source_tier_counts[tier] += 1
            count = len(entries)
            domain_entries += count
            total_entries += count
            corpus_hasher.update(f'{pack.rel_path}:{pack.sha256}\n'.encode('utf-8'))
            files_list.append({
                'path': pack.rel_path,
                'pack_id': pack.pack_id,
                'domain': pack.domain,
                'generated_on': pack.generated_on,
                'entry_count': count,
                'evidence_counts': file_ev,
                'sha256': pack.sha256,
            })

        domains_list.append({
            'domain_dir': domain_dir,
            'domain': DOMAIN_DIR_TO_CODE[domain_dir],
            'file_count': len(files_list),
            'entry_count': domain_entries,
            'evidence_counts': domain_ev,
            'files': files_list,
        })

    return {
        'version': INDEX_VERSION,
        'schema': SCHEMA_FILENAME,
        'total_domains': len(domains_list),
        'total_files': len(packs),
        'total_entries': total_entries,
        'corpus_sha256': corpus_hasher.hexdigest(),
        'evidence_counts': evidence_counts,
        'source_tier_counts': source_tier_counts,
        'domains': domains_list,
    }


def build_index(root: Path = DOMAINS_DIR) -> dict[str, Any]:
    """Validate corpus and compute deterministic `index.v1.json` manifest."""
    return build_index_from_packs(load_corpus(root))


def render_index(index_doc: dict[str, Any]) -> str:
    return json.dumps(index_doc, ensure_ascii=False, indent=2) + '\n'


def write_index(root: Path = DOMAINS_DIR) -> dict[str, Any]:
    root = Path(root)
    index_doc = build_index(root)
    (root / INDEX_FILENAME).write_text(render_index(index_doc), encoding='utf-8')
    return index_doc


def check_and_load_corpus(
    root: Path = DOMAINS_DIR,
    *,
    require_index: bool = True,
) -> tuple[dict[str, Any], list[LoadedPack]]:
    """Single-pass read/validate returning `(index_doc, loaded_packs)` with zero double-read/TOCTOU."""
    root = Path(root)
    packs = load_corpus(root)
    expected = build_index_from_packs(packs)
    if require_index:
        root_resolved = root.resolve()
        index_path = root / INDEX_FILENAME
        if index_path.is_symlink():
            raise DomainKnowledgeInvalid(f'symlink forbidden for deterministic index: {index_path}')
        if not index_path.is_file():
            raise DomainKnowledgeInvalid(f'missing deterministic index file: {index_path}')
        if not index_path.resolve(strict=True).is_relative_to(root_resolved):
            raise DomainKnowledgeInvalid(f'index path escapes domains root: {index_path}')
        raw = index_path.read_bytes()
        # Reject duplicate keys or malformed JSON in index itself.
        parse_strict_json_bytes(raw, context=INDEX_FILENAME)
        if raw.decode('utf-8') != render_index(expected):
            raise DomainKnowledgeInvalid(
                f'{INDEX_FILENAME} is out of date; regenerate with `python3 knowledge/domains/domainlib.py --write`'
            )
    return expected, packs


def check_corpus(root: Path = DOMAINS_DIR, *, require_index: bool = True) -> dict[str, Any]:
    """Validate all packs and verify `index.v1.json` has zero drift."""
    index_doc, _ = check_and_load_corpus(root, require_index=require_index)
    return index_doc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Validate G2C domain knowledge packs and deterministic index.')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true', help='Validate packs and verify index.v1.json matches disk.')
    mode.add_argument('--write', action='store_true', help='Validate packs and write deterministic index.v1.json.')
    parser.add_argument('--root', type=Path, default=DOMAINS_DIR, help='Domain knowledge directory root.')
    args = parser.parse_args(argv)

    try:
        if args.write:
            index_doc = write_index(args.root)
            action = 'WROTE_INDEX'
        else:
            index_doc = check_corpus(args.root, require_index=True)
            action = 'PASS'
    except DomainKnowledgeInvalid as exc:
        print(f'FAIL: {exc}', file=sys.stderr)
        return 1

    summary = {
        'status': action,
        'total_domains': index_doc['total_domains'],
        'total_files': index_doc['total_files'],
        'total_entries': index_doc['total_entries'],
        'evidence_counts': index_doc['evidence_counts'],
        'source_tier_counts': index_doc['source_tier_counts'],
        'corpus_sha256': index_doc['corpus_sha256'],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
