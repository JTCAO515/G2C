#!/usr/bin/env python3
"""Deterministic 3-tier freshness TTL governance and canonical city slug normalizer for `knowledge/domains/`.

Governance invariants (RT-25 hardened):
  1. Respects every entry's `update_cadence` (or `review_cadence`):
     - `monthly` and `event_driven` entries are ALWAYS classified as `volatile_s1` and NEVER auto-extended.
     - `seasonal` entries with volatile/seasonal signals or short review windows (<= 45d) are `volatile_s1`;
       otherwise capped at 90d.
     - `quarterly` entries are capped at 90d; `semiannual` entries are capped at 180d.
     - Unknown cadences fail closed as `volatile_s1`.
  2. Scans ALL metadata signals across ALL domains:
     - `rel_path`, `id`, `subtopic`, `title_en`, `title_zh`, `tags`, `volatility`.
  3. Strictly enforces structured hard deadlines from `structured_facts`:
     - Recognizes explicit deadline keys (`agent_term_through`, `trial_through`, `valid_through`,
       `valid_until`, `effective_through`, `applies_through`, `policy_end_date`, `event_end_date`,
       `end_date`, `expires_on`, `expiry_date`, `window_end`, `planned_through`, `through`, etc.).
     - Never allows `expires_on` to exceed a structured hard deadline (`min(computed_ttl, hard_deadline)`),
       while preserving `domainlib.py`'s invariant `expires_on > checked_on`.
  4. Never modifies `checked_on`, never whitewashes `volatile_s1`, and is 100% idempotent on re-run.

Tiers:
  - `volatile_s1` (30-45d): monthly / event-driven / visa & 240h transit / entry policies / attraction booking
    & ticket release rules / Spring Festival / Chunyun / holiday & trade-fair calendars / payment, foreign-card,
    tax-refund & duty-free limits / winter ski & seasonal operations.
    NEVER modifies `checked_on` or extends `expires_on` beyond `original_expires_on`; clamps any entry whose
    `expires_on` exceeds a structured hard deadline; exports a structured refresh queue + CNY 2027 recheck list.
  - `semi_stable` (up to 150d, bounded by cadence cap & hard deadlines): non-monthly operational baselines.
  - `evergreen` (up to 365d, bounded by cadence cap & hard deadlines): non-monthly culinary/allergen/cultural baselines.

Usage:
  python3 -B scripts/domain_kb_freshness_ttl.py --apply --export-queue knowledge/watch/volatile_s1_refresh_queue_202701.json --as-of 2027-02-06
  python3 -B scripts/domain_kb_freshness_ttl.py --audit --as-of 2027-02-06
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date, timedelta
import json
from pathlib import Path
import re
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DOMAINS_DIR = REPO_ROOT / 'knowledge' / 'domains'

GOVERNANCE_DATE = '2027-01-01'

TTL_POLICY_DAYS: dict[str, int] = {
    'volatile_s1': 30,
    'semi_stable': 150,
    'evergreen': 365,
}

# Hard upper bounds per update_cadence / review_cadence.
# `monthly` and `event_driven` are NEVER auto-extended (treated as volatile_s1).
CADENCE_MAX_DAYS: dict[str, int] = {
    'event_driven': 30,
    'monthly': 45,
    'seasonal': 90,
    'quarterly': 90,
    'semiannual': 180,
}

NEVER_AUTO_EXTEND_CADENCES: frozenset[str] = frozenset(('event_driven', 'monthly'))

# Canonical city slug normalization map (aligned with knowledge/places/*.v1.json and domain_knowledge._CITY_ALIASES).
CANONICAL_CITY_SLUG_MAP: dict[str, str] = {
    'hong_kong': 'hongkong',
    'hong kong': 'hongkong',
    'hong-kong': 'hongkong',
    'macao': 'macau',
    'garze': 'ganzi',
    'national': 'nationwide',
}

ISO_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')

# Structured hard-deadline keys in `structured_facts`.
# Exclusive expiry keys mean the entry is expired ON that date (`as_of >= d`).
_EXCLUSIVE_DEADLINE_KEYS: frozenset[str] = frozenset((
    'expires_on',
    'expiry_date',
    'policy_expires_on',
    'event_expires_on',
))
_EXCLUSIVE_DEADLINE_KEY_RE = re.compile(r'(?:^|_)(?:expires_on|expiry_date|expiry)$', re.IGNORECASE)

# Inclusive end-date keys mean the policy/term/event is valid THROUGH that date (expired on `d + 1d`).
_INCLUSIVE_DEADLINE_KEYS: frozenset[str] = frozenset((
    'through',
    'end_date',
    'valid_through',
    'valid_until',
    'effective_through',
    'applies_through',
    'trial_through',
    'agent_term_through',
    'agent_term_end',
    'policy_end_date',
    'event_end_date',
    'window_end',
    'planned_through',
    'season_effective_through',
    'verified_valid_through',
))
_INCLUSIVE_DEADLINE_KEY_RE = re.compile(
    r'(?:^|_)(?:through|until|end_date|term_end|deadline)$|^valid_until_',
    re.IGNORECASE,
)

# Non-deadline metadata keys that happen to contain similar words (start dates, sub-window closures, soft reminders).
_EXCLUDED_DEADLINE_KEYS: frozenset[str] = frozenset((
    'through_since',
    'closed_through',
    'event_through',
    'error_notice_deadline',
    'review_by',
))

# Conservative patterns identifying volatile S1 entries that must NEVER be auto-extended (scanned across ALL domains + tags).
_VOLATILE_VISA_POLICY_RE = re.compile(
    r'(?:visa|240h|144h|30d|transit_scope|unilateral|port_list|entry_policy|customs_allowance|'
    r'gba_cross_border_permits|macau_zhuhai_border_rules|northbound_vehicles|pr-permit|ports-eligibility|'
    r'hainan.*visa|免签|过境|口岸|入境政策|海关|单方面免签|签证|通行证|港车北上|澳车北上)',
    re.IGNORECASE,
)
_VOLATILE_PAYMENT_TAX_RE = re.compile(
    r'(?:tax_refund|instant_refund|duty_free|alipay|wechat_?pay|foreign_card|payment_limit|'
    r'200-rmb-threshold|3-percent-fee|fx_limit|withdrawal_limit|tax_rate|vat_rate|'
    r'离境退税|即买即退|退税限额|退税代理|免税额度|税率|外卡绑|支付宝.*限额|微信支付.*限额)',
    re.IGNORECASE,
)
_EXPLICIT_VOLATILE_IDS = frozenset((
    'cdx_f227.services_channels.yellow-river-stops',
    'cdx_f227.services_channels.hetan-view',
))
_VOLATILE_HOLIDAY_EVENT_RE = re.compile(
    r'(?:spring_festival|chunyun|\bcny\b|cny2027|lunar_new_year|holiday_crowd|holidays|golden_week|'
    r'canton_fair|\bciie\b|seasonal_closure|winter_closure|bomi-g318-closure|wuqia-closure|'
    r'ski_resort_operations|ice_snow|seasonal_tickets|old-town-fair|ski-station-bus|ski-bus|ski-service|'
    r'ski-direct-delivery|winter-beijing-tianjin-harbin|trial-pass|trial_voucher|'
    r'春节|春运|黄金周|法定节假日|广交会|进博会|庙会|灯会|年博会|节庆活动|冰雪节|季票|放票|'
    r'冬季封闭|冬春.*封闭|检修暂停|冬歇|封路|轮休|雪季|滑雪专线|试乘券)',
    re.IGNORECASE,
)
_VOLATILE_CROSS_DOMAIN_MUSEUM_RE = re.compile(
    r'(?:闭馆|实名抢票|放票|预约规则|closed\s+(?:on\s+)?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|'
    r'ticket\s+release|advance\s+reservation\s+window)',
    re.IGNORECASE,
)
_VOLATILE_TRADE_FAIR_DATED_RE = re.compile(r'(?:2027|2026[–-]2027|cps27)', re.IGNORECASE)
_VOLATILE_BOOKING_SUBTOPIC_EXCLUDE = frozenset((
    'baggage', 'luggage', 'locker', 'stroller', 'wheelchair', 'lost_property', 'wrong_gate',
))
_VOLATILE_BOOKING_TEXT_RE = re.compile(
    r'(?:booking|reserv|ticket|release|closed_?weekday|closure|opening_?hour|museum|theme_park|'
    r'unesco|heritage|scenic|disneyland|universal|palace_museum|forbidden_city|terracotta|'
    r'ticket_price|fare_cap|price_change|'
    r'预约|放票|购票|门票|票价|闭馆|开馆|售票|实名制)',
    re.IGNORECASE,
)
_VOLATILE_VOLATILITY_VALUES: frozenset[str] = frozenset((
    'high', 'volatile', 'volatile_s1', 's1', 'critical', 'dynamic',
))


def normalize_city_slug(slug: str) -> str:
    cleaned = slug.strip().lower()
    if cleaned in CANONICAL_CITY_SLUG_MAP:
        return CANONICAL_CITY_SLUG_MAP[cleaned]
    if '-' in cleaned:
        no_hyphen = cleaned.replace('-', '')
        if no_hyphen in CANONICAL_CITY_SLUG_MAP:
            return CANONICAL_CITY_SLUG_MAP[no_hyphen]
    return cleaned


def normalize_cities(cities: list[str]) -> tuple[list[str], list[tuple[str, str]]]:
    changes: list[tuple[str, str]] = []
    out: list[str] = []
    seen: set[str] = set()
    for raw in cities:
        norm = normalize_city_slug(raw)
        if norm != raw:
            changes.append((raw, norm))
        if norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out, changes


def effective_cadence(entry: dict[str, Any]) -> str:
    """Return normalized cadence from `update_cadence` (Schema B) or `review_cadence` (alias)."""
    raw = entry.get('update_cadence') or entry.get('review_cadence') or ''
    return str(raw).strip().lower()


def extract_hard_deadlines(structured_facts: Any) -> list[tuple[str, date, bool]]:
    """Extract `(field_path, deadline_date, is_inclusive)` tuples from `structured_facts`.

    `is_inclusive=True` means the fact is valid through `deadline_date` (first expired day is `deadline_date + 1d`).
    `is_inclusive=False` means `deadline_date` is already an exclusive expiry date (`as_of >= deadline_date`).
    """
    out: list[tuple[str, date, bool]] = []

    def _walk(obj: Any, prefix: str = '') -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                kl = str(k).strip().lower()
                path = f'{prefix}.{k}' if prefix else str(k)
                if isinstance(v, str) and ISO_DATE_RE.fullmatch(v.strip()):
                    if kl in _EXCLUDED_DEADLINE_KEYS:
                        continue
                    is_exclusive = kl in _EXCLUSIVE_DEADLINE_KEYS or bool(_EXCLUSIVE_DEADLINE_KEY_RE.search(kl))
                    is_inclusive = (
                        not is_exclusive
                        and (kl in _INCLUSIVE_DEADLINE_KEYS or bool(_INCLUSIVE_DEADLINE_KEY_RE.search(kl)))
                    )
                    if is_exclusive or is_inclusive:
                        try:
                            out.append((path, date.fromisoformat(v.strip()), is_inclusive))
                        except ValueError:
                            pass
                elif isinstance(v, (dict, list)):
                    _walk(v, path)
        elif isinstance(obj, list):
            for idx, item in enumerate(obj):
                _walk(item, f'{prefix}[{idx}]')

    _walk(structured_facts)
    out.sort(key=lambda item: (item[1], item[0]))
    return out


def _original_expires_str(entry: dict[str, Any]) -> str:
    gov = entry.get('ttl_governance')
    if isinstance(gov, dict) and isinstance(gov.get('original_expires_on'), str):
        return gov['original_expires_on']
    return str(entry['expires_on'])


def _build_signal_blob(entry: dict[str, Any], rel_path: str) -> str:
    tags = entry.get('tags') or ()
    tags_str = ' '.join(str(t) for t in tags if isinstance(t, str))
    volatility_str = str(entry.get('volatility') or '')
    return ' '.join((
        rel_path,
        str(entry.get('id', '')),
        str(entry.get('subtopic', '')),
        str(entry.get('title_en', '')),
        str(entry.get('title_zh', '')),
        tags_str,
        volatility_str,
    ))


def classify_ttl_tier(entry: dict[str, Any], rel_path: str) -> tuple[str, str]:
    """Return `(ttl_tier, reason)` deterministically without ever whitewashing volatile/monthly S1 facts."""
    domain = entry['domain']
    subtopic = str(entry.get('subtopic', ''))
    eid = str(entry.get('id', ''))
    cadence = effective_cadence(entry)
    volatility = str(entry.get('volatility') or '').strip().lower()
    signal_blob = _build_signal_blob(entry, rel_path)

    checked_d = date.fromisoformat(entry['checked_on'])
    orig_exp_str = _original_expires_str(entry)
    orig_span_days = (date.fromisoformat(orig_exp_str) - checked_d).days

    # 0. Explicit high-volatility marker or unknown cadence -> fail closed as volatile_s1
    if volatility in _VOLATILE_VOLATILITY_VALUES:
        return 'volatile_s1', f'Explicit high volatility marker ({volatility}) requiring live verification'
    if cadence not in CADENCE_MAX_DAYS:
        return 'volatile_s1', f'Unknown cadence ({cadence!r}); fail closed as volatile_s1'

    # 0b. Monthly or event-driven cadence MUST NEVER be auto-extended beyond original review window
    if cadence in NEVER_AUTO_EXTEND_CADENCES:
        return 'volatile_s1', f'Cadence={cadence} requires periodic/event verification and must never be auto-extended'

    # 0c. Deliberately short event/relocation/promo-bounded expiries (< 28d) or explicit volatile IDs
    if orig_span_days < 28 or eid in _EXPLICIT_VOLATILE_IDS:
        return 'volatile_s1', 'Deliberately short event/relocation/seasonal-window expiry requiring live verification'

    # 0d. Seasonal entries authored with a short review window (<= 45d) must not be auto-extended
    if cadence == 'seasonal' and orig_span_days <= 45:
        return 'volatile_s1', 'Short-window seasonal schedule (<=45d) requiring live verification'

    # 1. Spring Festival / Chunyun / holiday / winter closure / ski shuttle / major festival calendars -> volatile_s1
    if _VOLATILE_HOLIDAY_EVENT_RE.search(signal_blob):
        return 'volatile_s1', 'Holiday/Chunyun/winter-closure/seasonal-event schedule requiring live verification'

    # 1b. Dated 2027 trade-fair exhibitions in sourcing_and_trade_fairs -> volatile_s1
    if domain == 'sourcing_and_trade_fairs' and _VOLATILE_TRADE_FAIR_DATED_RE.search(
        f"{signal_blob} {entry.get('summary_zh', '')} {entry.get('summary_en', '')}"
    ):
        return 'volatile_s1', 'Dated 2027 trade-fair exhibition schedule requiring live verification'

    # 1c. Cross-domain museum booking / ticket release / weekday closure rules -> volatile_s1
    if _VOLATILE_CROSS_DOMAIN_MUSEUM_RE.search(signal_blob):
        return 'volatile_s1', 'Cross-domain museum booking/closure schedule requiring live verification'

    # 2. Visa / 240h transit / entry / customs / HK-Macau cross-border permit & port policies (ALL domains + tags)
    if _VOLATILE_VISA_POLICY_RE.search(signal_blob):
        return 'volatile_s1', 'Visa/240h-transit/cross-border-permit/entry-exit policy subject to regulatory updates'

    # 3. Payment / foreign card binding / departure tax refund / duty-free / tax-rate limits (ALL domains + tags)
    if _VOLATILE_PAYMENT_TAX_RE.search(signal_blob):
        return 'volatile_s1', 'Payment/foreign-card/tax-refund/duty-free threshold subject to policy updates'

    # 4. Attraction booking / ticket release / closure rules -> volatile_s1
    if domain == 'booking_rules':
        if subtopic.lower() not in _VOLATILE_BOOKING_SUBTOPIC_EXCLUDE and (
            entry.get('source_tier') == 'S1' or _VOLATILE_BOOKING_TEXT_RE.search(signal_blob)
        ):
            return 'volatile_s1', 'Attraction booking window, ticket release, or closure rule requiring live verification'
        return 'semi_stable', 'Physical venue entry/baggage/gate logistics with semi-stable baseline'

    # 5. Evergreen cultural, culinary, allergen, and general pitfall knowledge -> evergreen (bounded by cadence)
    if domain == 'food_and_allergens':
        return 'evergreen', 'Culinary, ingredient, allergen, and dietary baseline knowledge'
    if domain == 'community_pitfalls':
        return 'evergreen', 'Etiquette, cultural norms, and classic traveler pitfall guidance'

    # 6. Semi-stable operational baselines -> semi_stable (bounded by cadence)
    return 'semi_stable', f'Operational baseline in {domain}'


def compute_governed_expiry(
    entry: dict[str, Any],
    rel_path: str,
) -> tuple[str, str, int, date, list[dict[str, Any]]]:
    """Compute `(tier, reason, effective_policy_days, target_expires_on, hard_deadlines)` for an entry."""
    tier, reason = classify_ttl_tier(entry, rel_path)
    cadence = effective_cadence(entry)
    checked_d = date.fromisoformat(entry['checked_on'])
    min_valid_exp = checked_d + timedelta(days=1)
    orig_exp_str = _original_expires_str(entry)
    orig_exp_d = date.fromisoformat(orig_exp_str)

    raw_deadlines = extract_hard_deadlines(entry.get('structured_facts'))
    hard_deadlines_info = [
        {
            'field': field_path,
            'date': dl_d.isoformat(),
            'inclusive': is_inclusive,
        }
        for field_path, dl_d, is_inclusive in raw_deadlines
    ]

    if tier == 'volatile_s1':
        # HARD REDLINE: never extend expires_on beyond original_expires_on on volatile_s1!
        effective_policy_days = CADENCE_MAX_DAYS.get(cadence, TTL_POLICY_DAYS['volatile_s1'])
        target_exp_d = orig_exp_d
        # Enforce structured hard deadlines: never exceed inclusive `d + 1d` (or exclusive `d`).
        for _, dl_d, is_inclusive in raw_deadlines:
            cap_d = dl_d + timedelta(days=1) if is_inclusive else dl_d
            bounded_cap = max(min_valid_exp, cap_d)
            if target_exp_d > bounded_cap:
                target_exp_d = bounded_cap
        return tier, reason, effective_policy_days, target_exp_d, hard_deadlines_info

    cadence_cap = CADENCE_MAX_DAYS.get(cadence, TTL_POLICY_DAYS['volatile_s1'])
    effective_policy_days = min(TTL_POLICY_DAYS[tier], cadence_cap)
    computed_exp_d = max(orig_exp_d, checked_d + timedelta(days=effective_policy_days))

    # Auto-extension MUST NEVER cross any structured hard deadline `min(computed_ttl, hard_deadline)`.
    target_exp_d = computed_exp_d
    for _, dl_d, _ in raw_deadlines:
        bounded_cap = max(min_valid_exp, dl_d)
        if target_exp_d > bounded_cap:
            target_exp_d = bounded_cap

    return tier, reason, effective_policy_days, target_exp_d, hard_deadlines_info


def apply_governance(
    root: Path = DOMAINS_DIR,
    *,
    dry_run: bool = False,
    governance_date: str = GOVERNANCE_DATE,
) -> dict[str, Any]:
    stats: dict[str, Any] = {
        'total_packs': 0,
        'modified_packs': 0,
        'total_entries': 0,
        'tier_counts': Counter(),
        'extended_counts': Counter(),
        'restored_counts': Counter(),
        'hard_deadline_clamped_count': 0,
        'slug_replacements': Counter(),
        'volatile_preserved_count': 0,
    }

    for path in sorted(root.glob('*/*.v1.json')):
        stats['total_packs'] += 1
        rel_path = path.relative_to(root).as_posix()
        raw_text = path.read_text(encoding='utf-8')
        doc = json.loads(raw_text)
        changed = False

        for entry in doc['entries']:
            stats['total_entries'] += 1

            # 1. Normalize dirty city slugs
            new_cities, slug_changes = normalize_cities(entry['cities'])
            if new_cities != entry['cities']:
                entry['cities'] = new_cities
                changed = True
                for old_s, new_s in slug_changes:
                    stats['slug_replacements'][f'{old_s}->{new_s}'] += 1

            # 2. Classify TTL tier & compute governed expiry respecting cadence + hard deadlines
            orig_exp_str = _original_expires_str(entry)
            orig_exp_d = date.fromisoformat(orig_exp_str)
            cur_exp_d = date.fromisoformat(entry['expires_on'])
            tier, reason, effective_policy_days, target_exp_d, hard_deadlines = compute_governed_expiry(
                entry, rel_path
            )
            stats['tier_counts'][tier] += 1

            if entry.get('ttl_tier') != tier:
                entry['ttl_tier'] = tier
                changed = True

            target_exp_str = target_exp_d.isoformat()
            if target_exp_d < cur_exp_d:
                stats['restored_counts'][tier] += 1
            elif target_exp_d > cur_exp_d:
                stats['extended_counts'][tier] += 1

            if hard_deadlines and target_exp_d < orig_exp_d:
                stats['hard_deadline_clamped_count'] += 1

            if target_exp_str != entry['expires_on']:
                entry['expires_on'] = target_exp_str
                changed = True

            if tier == 'volatile_s1':
                stats['volatile_preserved_count'] += 1
                if 'ttl_governance' in entry:
                    del entry['ttl_governance']
                    changed = True
            else:
                if target_exp_d > orig_exp_d:
                    gov = {
                        'tier': tier,
                        'policy_days': effective_policy_days,
                        'original_expires_on': orig_exp_str,
                        'adjusted_on': governance_date,
                        'reason': f'{reason} ({effective_policy_days}d cadence-bounded TTL)',
                    }
                    if entry.get('ttl_governance') != gov:
                        entry['ttl_governance'] = gov
                        changed = True
                else:
                    if 'ttl_governance' in entry:
                        del entry['ttl_governance']
                        changed = True

        if changed:
            stats['modified_packs'] += 1
            if not dry_run:
                rendered = json.dumps(doc, ensure_ascii=False, indent=2) + '\n'
                path.write_text(rendered, encoding='utf-8')

    return {
        'total_packs': stats['total_packs'],
        'modified_packs': stats['modified_packs'],
        'total_entries': stats['total_entries'],
        'tier_counts': dict(sorted(stats['tier_counts'].items())),
        'extended_counts': dict(sorted(stats['extended_counts'].items())),
        'restored_counts': dict(sorted(stats['restored_counts'].items())),
        'hard_deadline_clamped_count': stats['hard_deadline_clamped_count'],
        'slug_replacements': dict(sorted(stats['slug_replacements'].items())),
        'volatile_preserved_count': stats['volatile_preserved_count'],
    }


def audit_corpus(root: Path = DOMAINS_DIR, *, as_of: str = '2027-02-06') -> dict[str, Any]:
    as_of_d = date.fromisoformat(as_of)
    total = 0
    expired_by_tier: Counter[str] = Counter()
    expired_by_domain: Counter[str] = Counter()
    expired_by_cadence: Counter[str] = Counter()
    expired_by_source_tier: Counter[str] = Counter()
    tier_totals: Counter[str] = Counter()
    dirty_slugs: Counter[str] = Counter()
    volatile_queue: list[dict[str, Any]] = []
    non_volatile_expired_ids: list[str] = []
    hard_deadline_violations: list[dict[str, Any]] = []
    monthly_auto_extended_ids: list[str] = []
    cny_2027_recheck_entries: list[dict[str, Any]] = []

    for path in sorted(root.glob('*/*.v1.json')):
        rel_path = path.relative_to(root).as_posix()
        doc = json.loads(path.read_text(encoding='utf-8'))
        for entry in doc['entries']:
            total += 1
            cadence = effective_cadence(entry)
            tier = entry.get('ttl_tier') or classify_ttl_tier(entry, rel_path)[0]
            tier_totals[tier] += 1
            for c in entry['cities']:
                if normalize_city_slug(c) != c:
                    dirty_slugs[c] += 1

            checked_d = date.fromisoformat(entry['checked_on'])
            exp_d = date.fromisoformat(entry['expires_on'])
            min_valid_exp = checked_d + timedelta(days=1)

            if cadence in NEVER_AUTO_EXTEND_CADENCES and 'ttl_governance' in entry:
                monthly_auto_extended_ids.append(entry['id'])

            raw_deadlines = extract_hard_deadlines(entry.get('structured_facts'))
            for field_path, dl_d, is_inclusive in raw_deadlines:
                cap_d = dl_d + timedelta(days=1) if (is_inclusive and tier == 'volatile_s1') else dl_d
                bounded_cap = max(min_valid_exp, cap_d)
                if exp_d > bounded_cap:
                    hard_deadline_violations.append({
                        'id': entry['id'],
                        'pack': rel_path,
                        'expires_on': entry['expires_on'],
                        'deadline_field': field_path,
                        'deadline_date': dl_d.isoformat(),
                    })

            if str(entry.get('id', '')).startswith('cny2027.'):
                sf = entry.get('structured_facts') or {}
                cny_2027_recheck_entries.append({
                    'id': entry['id'],
                    'pack': rel_path,
                    'cities': entry['cities'],
                    'checked_on': entry['checked_on'],
                    'expires_on': entry['expires_on'],
                    'needs_recheck_fields': entry.get('needs_recheck_fields', []),
                    'schedule_status': sf.get('schedule_status'),
                    'source_urls': [s['url'] for s in entry.get('sources', [])],
                })

            # domain_knowledge.py considers expired when as_of >= expires_on.
            if exp_d <= as_of_d:
                expired_by_tier[tier] += 1
                expired_by_domain[entry['domain']] += 1
                expired_by_cadence[cadence] += 1
                expired_by_source_tier[entry['source_tier']] += 1
                if tier == 'volatile_s1':
                    volatile_queue.append({
                        'id': entry['id'],
                        'pack': rel_path,
                        'domain': entry['domain'],
                        'subtopic': entry['subtopic'],
                        'cities': entry['cities'],
                        'source_tier': entry['source_tier'],
                        'update_cadence': cadence,
                        'checked_on': entry['checked_on'],
                        'expires_on': entry['expires_on'],
                        'hard_deadlines': [
                            {'field': fp, 'date': dd.isoformat(), 'inclusive': inc}
                            for fp, dd, inc in raw_deadlines
                        ],
                        'title_zh': entry['title_zh'],
                        'title_en': entry['title_en'],
                        'needs_recheck_fields': entry.get('needs_recheck_fields', []),
                        'source_urls': [s['url'] for s in entry.get('sources', [])],
                    })
                else:
                    non_volatile_expired_ids.append(entry['id'])

    volatile_queue.sort(key=lambda x: (x['expires_on'], x['domain'], x['id']))
    cny_2027_recheck_entries.sort(key=lambda x: x['id'])
    return {
        'as_of': as_of,
        'total_entries': total,
        'tier_totals': dict(sorted(tier_totals.items())),
        'expired_total': sum(expired_by_tier.values()),
        'expired_by_tier': dict(sorted(expired_by_tier.items())),
        'expired_by_cadence': dict(sorted(expired_by_cadence.items())),
        'expired_by_source_tier': dict(sorted(expired_by_source_tier.items())),
        'non_volatile_expired_count': len(non_volatile_expired_ids),
        'non_volatile_expired_sample': non_volatile_expired_ids[:20],
        'hard_deadline_violation_count': len(hard_deadline_violations),
        'hard_deadline_violations_sample': hard_deadline_violations[:20],
        'monthly_auto_extended_count': len(monthly_auto_extended_ids),
        'monthly_auto_extended_sample': monthly_auto_extended_ids[:20],
        'expired_by_domain': dict(sorted(expired_by_domain.items())),
        'dirty_slugs': dict(sorted(dirty_slugs.items())),
        'cny_2027_recheck_total': len(cny_2027_recheck_entries),
        'cny_2027_recheck_with_fields': sum(
            1 for item in cny_2027_recheck_entries if item['needs_recheck_fields']
        ),
        'cny_2027_recheck_entries': cny_2027_recheck_entries,
        'volatile_queue': volatile_queue,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='3-tier freshness TTL governance & city slug normalizer (RT-25).')
    parser.add_argument('--root', type=Path, default=DOMAINS_DIR, help='knowledge/domains root')
    parser.add_argument('--apply', action='store_true', help='Apply slug normalization and 3-tier TTL updates in place')
    parser.add_argument('--dry-run', action='store_true', help='Preview --apply without writing files')
    parser.add_argument('--audit', action='store_true', help='Audit expired entries as of --as-of')
    parser.add_argument('--as-of', default='2027-02-06', help='Audit reference date YYYY-MM-DD (default: 2027-02-06)')
    parser.add_argument('--export-queue', type=Path, default=None, help='Write volatile_s1 refresh queue JSON')
    args = parser.parse_args(argv)

    if args.apply or args.dry_run:
        res = apply_governance(args.root, dry_run=args.dry_run)
        print(json.dumps({'action': 'dry_run' if args.dry_run else 'apply', **res}, ensure_ascii=False, indent=2))

    if args.audit or args.export_queue is not None:
        report = audit_corpus(args.root, as_of=args.as_of)
        queue = report.pop('volatile_queue')
        cny_recheck = report.pop('cny_2027_recheck_entries')
        if args.export_queue is not None:
            args.export_queue.parent.mkdir(parents=True, exist_ok=True)
            queue_doc = {
                'version': 'g2c-volatile-s1-refresh-queue.1',
                'generated_on': GOVERNANCE_DATE,
                'as_of': args.as_of,
                'total_due': len(queue),
                'by_domain': report['expired_by_domain'],
                'by_cadence': report['expired_by_cadence'],
                'by_source_tier': report['expired_by_source_tier'],
                'cny_2027_recheck_summary': {
                    'total_entries': len(cny_recheck),
                    'entries_with_needs_recheck_fields': sum(
                        1 for item in cny_recheck if item['needs_recheck_fields']
                    ),
                    'entries': cny_recheck,
                },
                'entries': queue,
            }
            args.export_queue.write_text(json.dumps(queue_doc, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps({'action': 'audit', **report}, ensure_ascii=False, indent=2))
        if args.audit and (
            report['non_volatile_expired_count'] > 0
            or report['dirty_slugs']
            or report['hard_deadline_violation_count'] > 0
            or report['monthly_auto_extended_count'] > 0
        ):
            return 1

    return 0


if __name__ == '__main__':
    raise SystemExit(main())
