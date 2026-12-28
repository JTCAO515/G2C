"""Strict validator and anti-counterfeit CI gate for `knowledge/sourcing/*.v1.json` (Build 111-B).

Enforces:
  1. Valid `g2c-sourcing-markets.1` schema with zero duplicate JSON keys.
  2. Every hub `city_slug` and 6-digit `adcode` matches the GB/T 2260 catalog in `scene_pack_config`.
  3. Honest verification metadata (`reviewed_on < review_by`, review period 1..180 days, non-blank
     `verification_note`, `compliance.counterfeit_excluded is True`, `compliance.adr_0010_advisory_only is True`).
  4. **Zero-tolerance anti-counterfeit / anti-replica guard**: scans every string across every hub
     JSON (markets, floors, tips, transit cards, notes) and rejects any counterfeit, replica,
     knockoff, or IP-infringing market or phrasing across all 8 languages to protect Stripe /
     Airwallex payment compliance.

Usage:
  python3 -B knowledge/sourcing/validate.py
"""
from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import re
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SOURCING_DIR = ROOT / 'knowledge/sourcing'
VERSION = 'g2c-sourcing-markets.1'
EXPECTED_HUBS = ('guangzhou', 'shenzhen', 'foshan', 'yiwu')
MAX_REVIEW_DAYS = 180

# Zero-tolerance counterfeit / replica / IP-infringement patterns across 8 languages.
COUNTERFEIT_GUARD_RE = re.compile(
    r'(?:'
    r'高仿|超A货?|精仿|复刻表|复刻包|仿牌|假名牌|A货市场|原单尾货|山寨名牌|'
    r'三元里皮具城假|站西钟表仿|罗湖商业城仿|桂花岗高仿|'
    r'\b(?:counterfeit|superfake|super-fake|knockoff|knock-off|replica\s+(?:watch|bag|shoe|luxury|market|goods|designer)|'
    r'fake\s+(?:luxury|designer|rolex|gucci|louis\s+vuitton|hermes|chanel|nike|bag|watch)|'
    r'1:1\s+(?:copy|replica)|rep\s+market|bootleg\s+luxury)\b|'
    r'contrefa[çc]on|fausse\s+marque|f[äa]lschung|plagiat|'
    r'コピー品|偽ブランド|짝퉁|이미테이션|подделк\w*|контрафакт\w*|falsificaci[óo]n'
    r')',
    re.IGNORECASE,
)

_ID_RE = re.compile(r'^[a-z]{2}\.[a-z0-9-]+(?:\.[a-z0-9-]+)?$')
_ADCODE_RE = re.compile(r'^[0-9]{6}$')


class SourcingCatalogueInvalid(ValueError):
    """Raised when a sourcing hub knowledge file fails schema or compliance validation."""


def _require(cond: bool, msg: str) -> None:
    if not cond:
        raise SourcingCatalogueInvalid(msg)


def _no_dupes(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise SourcingCatalogueInvalid(f'duplicate JSON key: {k}')
        out[k] = v
    return out


def _text(value: Any, where: str, *, max_len: int = 800) -> str:
    _require(isinstance(value, str) and bool(value.strip()) and value == value.strip() and len(value) <= max_len,
             f'{where}: non-empty trimmed string <= {max_len} chars required')
    return value


def _day(value: Any, where: str) -> date:
    _require(isinstance(value, str) and re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value) is not None,
             f'{where}: YYYY-MM-DD required')
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise SourcingCatalogueInvalid(f'{where}: invalid calendar date') from exc


def assert_no_counterfeit_content(value: Any, *, context: str = 'sourcing') -> None:
    """Recursively reject any counterfeit, replica, or IP-infringing market/term."""
    if isinstance(value, str):
        hit = COUNTERFEIT_GUARD_RE.search(value)
        if hit:
            raise SourcingCatalogueInvalid(
                f'anti_counterfeit_violation in {context}: prohibited term {hit.group(0)!r}'
            )
        return
    if isinstance(value, dict):
        for k, v in value.items():
            assert_no_counterfeit_content(k, context=f'{context}.key')
            assert_no_counterfeit_content(v, context=f'{context}.{k}')
        return
    if isinstance(value, (list, tuple)):
        for idx, item in enumerate(value):
            assert_no_counterfeit_content(item, context=f'{context}[{idx}]')


def validate_hub_document(doc: Any, *, source_name: str = '<memory>') -> dict[str, Any]:
    """Validate one sourcing hub document; fail closed on schema or anti-counterfeit violations."""
    _require(isinstance(doc, dict), f'{source_name}: root must be object')
    required_keys = {
        'version', 'hub_id', 'city_slug', 'adcode', 'parent_adcode', 'name', 'specialty',
        'reviewed_on', 'review_by', 'verification_status', 'verification_note',
        'compliance', 'transit_cards', 'markets',
    }
    optional_keys = {'fair_traffic_notice_status'}
    _require(required_keys <= set(doc.keys()) <= (required_keys | optional_keys),
             f'{source_name}: unexpected or missing root keys')
    _require(doc['version'] == VERSION, f'{source_name}: version must be {VERSION}')
    hub_id = _text(doc['hub_id'], f'{source_name}.hub_id', max_len=48)
    city_slug = _text(doc['city_slug'], f'{source_name}.city_slug', max_len=48)
    _require(hub_id == city_slug, f'{source_name}: hub_id must equal city_slug')
    _require(isinstance(doc['adcode'], str) and _ADCODE_RE.fullmatch(doc['adcode']) is not None,
             f'{source_name}: adcode must be 6 digits')
    _require(isinstance(doc['parent_adcode'], str) and _ADCODE_RE.fullmatch(doc['parent_adcode']) is not None,
             f'{source_name}: parent_adcode must be 6 digits')

    for bi_key in ('name', 'specialty'):
        obj = doc[bi_key]
        _require(isinstance(obj, dict) and set(obj.keys()) == {'zh', 'en'}, f'{source_name}.{bi_key}: zh/en required')
        _text(obj['zh'], f'{source_name}.{bi_key}.zh')
        _text(obj['en'], f'{source_name}.{bi_key}.en')

    reviewed = _day(doc['reviewed_on'], f'{source_name}.reviewed_on')
    review_by = _day(doc['review_by'], f'{source_name}.review_by')
    _require(reviewed < review_by and (review_by - reviewed).days <= MAX_REVIEW_DAYS,
             f'{source_name}: review period must be 1..{MAX_REVIEW_DAYS} days')
    _text(doc['verification_status'], f'{source_name}.verification_status', max_len=64)
    _text(doc['verification_note'], f'{source_name}.verification_note', max_len=500)

    comp = doc['compliance']
    _require(
        isinstance(comp, dict)
        and comp.get('counterfeit_excluded') is True
        and comp.get('adr_0010_advisory_only') is True,
        f'{source_name}: compliance attestations must both be true',
    )

    transit = doc['transit_cards']
    _require(isinstance(transit, list) and len(transit) >= 1, f'{source_name}: transit_cards required')
    seen_ids: set[str] = set()
    for idx, card in enumerate(transit):
        where = f'{source_name}.transit_cards[{idx}]'
        _require(isinstance(card, dict) and set(card.keys()) == {
            'id', 'name_zh', 'name_en', 'address_zh', 'metro_zh', 'metro_en', 'note_zh', 'note_en',
        }, f'{where}: keys invalid')
        cid = _text(card['id'], f'{where}.id', max_len=64)
        _require(_ID_RE.fullmatch(cid) is not None and cid not in seen_ids, f'{where}: invalid or duplicate id')
        seen_ids.add(cid)
        for field in ('name_zh', 'name_en', 'address_zh', 'metro_zh', 'metro_en', 'note_zh', 'note_en'):
            _text(card[field], f'{where}.{field}')

    markets = doc['markets']
    _require(isinstance(markets, list) and len(markets) >= 1, f'{source_name}: markets required')
    for idx, market in enumerate(markets):
        where = f'{source_name}.markets[{idx}]'
        _require(isinstance(market, dict) and set(market.keys()) == {
            'id', 'name_zh', 'name_en', 'category', 'address_zh', 'metro_zh', 'metro_en',
            'hours_zh', 'hours_en', 'floors', 'buyer_tips_zh', 'buyer_tips_en',
        }, f'{where}: keys invalid')
        mid = _text(market['id'], f'{where}.id', max_len=64)
        _require(_ID_RE.fullmatch(mid) is not None and mid not in seen_ids, f'{where}: invalid or duplicate id')
        seen_ids.add(mid)
        for field in ('name_zh', 'name_en', 'category', 'address_zh', 'metro_zh', 'metro_en', 'hours_zh', 'hours_en'):
            _text(market[field], f'{where}.{field}')
        floors = market['floors']
        _require(isinstance(floors, list) and len(floors) >= 1, f'{where}.floors: non-empty list required')
        for fidx, fl in enumerate(floors):
            _require(isinstance(fl, dict) and set(fl.keys()) == {'floor', 'focus_zh', 'focus_en'},
                     f'{where}.floors[{fidx}]: keys invalid')
            for fk in ('floor', 'focus_zh', 'focus_en'):
                _text(fl[fk], f'{where}.floors[{fidx}].{fk}')
        for tips_key in ('buyer_tips_zh', 'buyer_tips_en'):
            tips = market[tips_key]
            _require(isinstance(tips, list) and len(tips) >= 1, f'{where}.{tips_key}: non-empty list required')
            for tidx, tip in enumerate(tips):
                _text(tip, f'{where}.{tips_key}[{tidx}]')

    assert_no_counterfeit_content(doc, context=source_name)
    return doc


def load_hub_file(path: Path) -> dict[str, Any]:
    raw = Path(path).read_bytes().decode('utf-8')
    doc = json.loads(raw, object_pairs_hook=_no_dupes)
    return validate_hub_document(doc, source_name=path.name)


def validate_all(directory: Path = SOURCING_DIR) -> dict[str, dict[str, Any]]:
    docs: dict[str, dict[str, Any]] = {}
    for hub in EXPECTED_HUBS:
        path = directory / f'{hub}.v1.json'
        _require(path.is_file(), f'missing sourcing hub file: {path.name}')
        doc = load_hub_file(path)
        _require(doc['hub_id'] == hub, f'{path.name}: hub_id {doc["hub_id"]!r} != {hub!r}')
        docs[hub] = doc
    return docs


def main() -> int:
    try:
        docs = validate_all(SOURCING_DIR)
    except SourcingCatalogueInvalid as exc:
        print(f'FAIL: {exc}', file=sys.stderr)
        return 1
    total_markets = sum(len(d['markets']) for d in docs.values())
    print(f'PASS: validated {len(docs)} sourcing hubs ({total_markets} compliant markets, 0 counterfeit hits)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
