#!/usr/bin/env python3
"""Deterministic 3-tier freshness TTL governance and canonical city slug normalizer for `knowledge/domains/`.

Tiers:
  - `volatile_s1` (30-45d): visa / 240h transit / entry policies, attraction booking & ticket release rules,
    Spring Festival / Chunyun / holiday & trade-fair calendars, payment / foreign-card / tax-refund limits.
    NEVER modifies `checked_on` or extends `expires_on`; exports a structured refresh queue for Wave B.
  - `semi_stable` (150d): airport rail / HSR general rules, hotel foreigner ops, 120 / hospital IMC workflows,
    SIM/apps/channels, luggage/logistics, accessibility/PRM, embassies & crisis playbooks, shopping/warranty.
    Extends `expires_on` to `max(existing_expires_on, checked_on + 150d)` while preserving `checked_on`.
  - `evergreen` (365d): Chinese cuisine & allergen matrices, dietary basics, cultural etiquette & classic pitfalls.
    Extends `expires_on` to `max(existing_expires_on, checked_on + 365d)` while preserving `checked_on`.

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

# Canonical city slug normalization map (aligned with knowledge/places/*.v1.json and domain_knowledge._CITY_ALIASES).
CANONICAL_CITY_SLUG_MAP: dict[str, str] = {
    'hong_kong': 'hongkong',
    'hong kong': 'hongkong',
    'hong-kong': 'hongkong',
    'macao': 'macau',
    'garze': 'ganzi',
    'national': 'nationwide',
}

# Conservative patterns identifying truly volatile S1 entries that must NEVER be auto-extended.
_VOLATILE_VISA_POLICY_RE = re.compile(
    r'(?:visa|240h|144h|30d|transit_scope|unilateral|port_list|entry_policy|customs_allowance|'
    r'gba_cross_border_permits|macau_zhuhai_border_rules|northbound_vehicles|pr-permit|ports-eligibility|'
    r'hainan.*visa|免签|过境|口岸|入境政策|海关|单方面免签|签证|通行证|港车北上|澳车北上)',
    re.IGNORECASE,
)
_VOLATILE_PAYMENT_TAX_RE = re.compile(
    r'(?:tax_refund|instant_refund|duty_free|alipay|wechat_?pay|foreign_card|payment_limit|'
    r'200-rmb-threshold|3-percent-fee|fx_limit|withdrawal_limit|离境退税|即买即退|退税限额|免税额度|'
    r'外卡绑|支付宝.*限额|微信支付.*限额)',
    re.IGNORECASE,
)
_EXPLICIT_VOLATILE_IDS = frozenset((
    'cdx_f227.services_channels.yellow-river-stops',
    'cdx_f227.services_channels.hetan-view',
))
_VOLATILE_HOLIDAY_EVENT_RE = re.compile(
    r'(?:spring_festival|chunyun|\bcny\b|lunar_new_year|holiday_crowd|holidays|golden_week|'
    r'canton_fair|\bciie\b|seasonal_closure|winter_closure|bomi-g318-closure|wuqia-closure|'
    r'ski_resort_operations|ice_snow|seasonal_tickets|old-town-fair|'
    r'春节|春运|黄金周|法定节假日|广交会|进博会|庙会|灯会|年博会|节庆活动|冰雪节|季票|放票|'
    r'冬季封闭|冬春.*封闭|检修暂停|冬歇|封路|轮休)',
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
    r'预约|放票|购票|门票|闭馆|开馆|售票|实名制)',
    re.IGNORECASE,
)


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


def classify_ttl_tier(entry: dict[str, Any], rel_path: str) -> tuple[str, str]:
    """Return `(ttl_tier, reason)` deterministically without ever whitewashing volatile S1 facts."""
    domain = entry['domain']
    subtopic = entry.get('subtopic', '')
    eid = entry.get('id', '')
    cadence = entry.get('update_cadence', '')
    title_blob = f"{rel_path} {eid} {subtopic} {entry.get('title_en', '')} {entry.get('title_zh', '')}"

    checked_d = date.fromisoformat(entry['checked_on'])
    orig_exp_str = (
        entry['ttl_governance']['original_expires_on']
        if isinstance(entry.get('ttl_governance'), dict) and 'original_expires_on' in entry['ttl_governance']
        else entry['expires_on']
    )
    orig_span_days = (date.fromisoformat(orig_exp_str) - checked_d).days

    # 0. Deliberately short event/relocation/promo-bounded expiries (< 28d) or explicit seasonal operating windows
    if orig_span_days < 28 or eid in _EXPLICIT_VOLATILE_IDS:
        return 'volatile_s1', 'Deliberately short event/relocation/seasonal-window expiry requiring live verification'

    # 1. Event-driven or Spring Festival / Chunyun / holiday / winter closure / major festival calendars -> volatile_s1
    if cadence == 'event_driven' or _VOLATILE_HOLIDAY_EVENT_RE.search(title_blob):
        return 'volatile_s1', 'Holiday/Chunyun/winter-closure/event-driven schedule requiring live verification'

    # 1b. Dated 2027 trade-fair exhibitions in sourcing_and_trade_fairs -> volatile_s1
    if domain == 'sourcing_and_trade_fairs' and _VOLATILE_TRADE_FAIR_DATED_RE.search(
        f"{title_blob} {entry.get('summary_zh', '')} {entry.get('summary_en', '')}"
    ):
        return 'volatile_s1', 'Dated 2027 trade-fair exhibition schedule requiring live verification'

    # 1c. Cross-domain museum booking / ticket release / weekday closure rules -> volatile_s1
    if domain in ('experiences_nightlife_family', 'accessibility_senior_solo') and _VOLATILE_CROSS_DOMAIN_MUSEUM_RE.search(title_blob):
        return 'volatile_s1', 'Cross-domain museum booking/closure schedule requiring live verification'

    # 2. Visa / 240h transit / entry / customs / HK-Macau cross-border permit & port policies -> volatile_s1
    if domain in ('policies_safety', 'transit_hubs_240h', 'events_cruise_gba') and _VOLATILE_VISA_POLICY_RE.search(title_blob):
        return 'volatile_s1', 'Visa/240h-transit/cross-border-permit/entry-exit policy subject to regulatory updates'

    # 3. Payment / foreign card binding / departure tax refund / duty-free limits -> volatile_s1
    if domain in ('payments_tax_shopping', 'policies_safety', 'community_pitfalls') and _VOLATILE_PAYMENT_TAX_RE.search(title_blob):
        return 'volatile_s1', 'Payment/foreign-card/tax-refund/duty-free threshold subject to policy updates'

    # 4. Attraction booking / ticket release / closure rules -> volatile_s1
    if domain == 'booking_rules':
        if subtopic.lower() not in _VOLATILE_BOOKING_SUBTOPIC_EXCLUDE and (
            entry.get('source_tier') == 'S1' or _VOLATILE_BOOKING_TEXT_RE.search(title_blob)
        ):
            return 'volatile_s1', 'Attraction booking window, ticket release, or closure rule requiring live verification'
        return 'semi_stable', 'Physical venue entry/baggage/gate logistics with semi-stable baseline'

    # 5. Evergreen cultural, culinary, allergen, and general pitfall knowledge -> evergreen (365d)
    if domain == 'food_and_allergens':
        return 'evergreen', 'Culinary, ingredient, allergen, and dietary baseline knowledge (365d TTL)'
    if domain == 'community_pitfalls':
        return 'evergreen', 'Etiquette, cultural norms, and classic traveler pitfall guidance (365d TTL)'

    # 6. Semi-stable operational baselines -> semi_stable (150d)
    return 'semi_stable', f'Operational baseline in {domain} (150d TTL)'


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

            # 2. Classify TTL tier
            tier, reason = classify_ttl_tier(entry, rel_path)
            stats['tier_counts'][tier] += 1

            if entry.get('ttl_tier') != tier:
                entry['ttl_tier'] = tier
                changed = True

            checked_d = date.fromisoformat(entry['checked_on'])
            orig_exp_str = (
                entry['ttl_governance']['original_expires_on']
                if isinstance(entry.get('ttl_governance'), dict) and 'original_expires_on' in entry['ttl_governance']
                else entry['expires_on']
            )
            orig_exp_d = date.fromisoformat(orig_exp_str)
            cur_exp_d = date.fromisoformat(entry['expires_on'])

            if tier == 'volatile_s1':
                # HARD REDLINE: never modify checked_on or extend expires_on on volatile_s1!
                stats['volatile_preserved_count'] += 1
                if entry['expires_on'] != orig_exp_str:
                    entry['expires_on'] = orig_exp_str
                    changed = True
                if 'ttl_governance' in entry:
                    del entry['ttl_governance']
                    changed = True
            else:
                policy_days = TTL_POLICY_DAYS[tier]
                target_exp_d = max(cur_exp_d, orig_exp_d, checked_d + timedelta(days=policy_days))
                target_exp_str = target_exp_d.isoformat()
                if target_exp_str != entry['expires_on']:
                    entry['expires_on'] = target_exp_str
                    stats['extended_counts'][tier] += 1
                    changed = True
                if target_exp_d > orig_exp_d:
                    gov = {
                        'tier': tier,
                        'policy_days': policy_days,
                        'original_expires_on': orig_exp_str,
                        'adjusted_on': governance_date,
                        'reason': reason,
                    }
                    if entry.get('ttl_governance') != gov:
                        entry['ttl_governance'] = gov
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
        'slug_replacements': dict(sorted(stats['slug_replacements'].items())),
        'volatile_preserved_count': stats['volatile_preserved_count'],
    }


def audit_corpus(root: Path = DOMAINS_DIR, *, as_of: str = '2027-02-06') -> dict[str, Any]:
    as_of_d = date.fromisoformat(as_of)
    total = 0
    expired_by_tier: Counter[str] = Counter()
    expired_by_domain: Counter[str] = Counter()
    tier_totals: Counter[str] = Counter()
    dirty_slugs: Counter[str] = Counter()
    volatile_queue: list[dict[str, Any]] = []
    non_volatile_expired_ids: list[str] = []

    for path in sorted(root.glob('*/*.v1.json')):
        rel_path = path.relative_to(root).as_posix()
        doc = json.loads(path.read_text(encoding='utf-8'))
        for entry in doc['entries']:
            total += 1
            tier = entry.get('ttl_tier') or classify_ttl_tier(entry, rel_path)[0]
            tier_totals[tier] += 1
            for c in entry['cities']:
                if normalize_city_slug(c) != c:
                    dirty_slugs[c] += 1
            exp_d = date.fromisoformat(entry['expires_on'])
            # domain_knowledge.py considers expired when as_of > expires_on (or <= for strict pre-check).
            # Check strict `exp_d <= as_of_d` so even on the exact day it's caught.
            if exp_d <= as_of_d:
                expired_by_tier[tier] += 1
                expired_by_domain[entry['domain']] += 1
                if tier == 'volatile_s1':
                    volatile_queue.append({
                        'id': entry['id'],
                        'pack': rel_path,
                        'domain': entry['domain'],
                        'subtopic': entry['subtopic'],
                        'cities': entry['cities'],
                        'source_tier': entry['source_tier'],
                        'checked_on': entry['checked_on'],
                        'expires_on': entry['expires_on'],
                        'title_zh': entry['title_zh'],
                        'title_en': entry['title_en'],
                        'needs_recheck_fields': entry.get('needs_recheck_fields', []),
                        'source_urls': [s['url'] for s in entry.get('sources', [])],
                    })
                else:
                    non_volatile_expired_ids.append(entry['id'])

    volatile_queue.sort(key=lambda x: (x['expires_on'], x['domain'], x['id']))
    return {
        'as_of': as_of,
        'total_entries': total,
        'tier_totals': dict(sorted(tier_totals.items())),
        'expired_total': sum(expired_by_tier.values()),
        'expired_by_tier': dict(sorted(expired_by_tier.items())),
        'non_volatile_expired_count': len(non_volatile_expired_ids),
        'non_volatile_expired_sample': non_volatile_expired_ids[:20],
        'expired_by_domain': dict(sorted(expired_by_domain.items())),
        'dirty_slugs': dict(sorted(dirty_slugs.items())),
        'volatile_queue': volatile_queue,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='3-tier freshness TTL governance & city slug normalizer.')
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
        if args.export_queue is not None:
            args.export_queue.parent.mkdir(parents=True, exist_ok=True)
            queue_doc = {
                'version': 'g2c-volatile-s1-refresh-queue.1',
                'generated_on': GOVERNANCE_DATE,
                'as_of': args.as_of,
                'total_due': len(queue),
                'by_domain': report['expired_by_domain'],
                'entries': queue,
            }
            args.export_queue.write_text(json.dumps(queue_doc, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps({'action': 'audit', **report}, ensure_ascii=False, indent=2))
        if args.audit and (report['non_volatile_expired_count'] > 0 or report['dirty_slugs']):
            return 1

    return 0


if __name__ == '__main__':
    raise SystemExit(main())
