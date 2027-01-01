"""G2C Build 109 WS-3 — Closed `AnswerBlock.v2` Protocol Validator, Builder, 474-Thumb Registry,
22-Tool Authorization Matrix, and ADR-0018 R11 Official-Exclusive & Ranking-Neutrality Gate.

Single source of truth for the locked closed JSON Schema (`contracts/ui/AnswerBlock-v2.schema.json`):
- Enforces `schema == "AnswerBlock.v2"`, `additionalProperties: false` everywhere, strict int types
  (never accepting `bool`), UTF-8 payload budget `<= 262_144` bytes (migration 0083), canonical lowercase
  UUIDs, control/BiDi/angle-bracket rejection, and zero raw URLs (`scheme://`, `mailto:`, `tel:`).
- Enforces `release == "progressive"` (`R0`/`R1` read-only blocks & read-only place actions only) vs
  `release == "verified_batch"` (`R2`/`R3` full 9-block surface).
- Enforces cross-block invariants: unique `block_id`, unique/ordered `(list_id, ordinal)` & slot
  consistency, contiguous `trip_draft_card` day sequence `1..day_count`, and timezone-aware
  `observed_at < expires_at` / `expires_at > now` checks.
- Automatically degrades expired `commerce_action_card` and `inline_widget` blocks into explicit
  localized expiry prose notices so stale prices or stale widgets are NEVER rendered.
- Binds all 474 bundled iOS `PlaceThumbs` deterministically via shared RFC 4122 UUIDv5 namespaces
  (zero misbinding, graceful `media: []` fallback when missing, zero guessed external image URLs).
- Routes and authorizes all 22 registered tools fail-closed.
- Enforces ADR-0018 R11: all 10 official-exclusive attractions strictly forbid `commerce_action_card`
  or affiliate/commission redirects (only `verified_link_card` with `scope == "official_only"`), and
  `place_carousel` / `place_card` ranking is 100% invariant under arbitrary commission permutations.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Iterable, Literal, Mapping, Sequence
import unicodedata
from uuid import UUID, uuid5

from jsonschema import Draft202012Validator, FormatChecker

from ..commerce.affiliate.links import OFFICIAL_ONLY_RULES, match_official_only
from ..commerce.ranking import FORBIDDEN_REVENUE_FIELDS, _is_forbidden_revenue_key
from ..lio_v4_geo import CanonicalGeoRegistry, OfficialExclusiveNeutralityGate

# ---------------------------------------------------------------------------
# Locked Schema & Protocol Constants
# ---------------------------------------------------------------------------

REPO_ROOT: Path = Path(__file__).resolve().parents[3]
ANSWER_BLOCK_V2_SCHEMA_PATH: Path = REPO_ROOT / 'contracts' / 'ui' / 'AnswerBlock-v2.schema.json'
LOCKED_ANSWER_BLOCK_V2_SCHEMA_SHA256: str = (
    '45ec72295b88c501c5924376c7b448c5c4ca618f3a3896f062834df6f00e69ef'
)

ANSWER_BLOCK_V2_SCHEMA_VERSION: Literal['AnswerBlock.v2'] = 'AnswerBlock.v2'
ANSWER_BLOCK_V2_EFFECT_PREFIX: str = 'lio_answer_block_v2:'
MAX_ANSWER_BLOCK_V2_BYTES: int = 262_144
MAX_BLOCKS_PER_BATCH: int = 24
EXPECTED_PLACE_THUMB_COUNT: int = 474
EXPECTED_OFFICIAL_EXCLUSIVE_COUNT: int = 42

# Shared RFC 4122 UUIDv5 namespaces (identical across Python backend & Swift iOS client).
PLACE_REF_NAMESPACE: UUID = UUID('5e3d4c2b-1a0f-4e7d-8c6b-0f1e2d3c4b5a')
PLACE_THUMB_ASSET_NAMESPACE: UUID = UUID('6f4e5d3c-2b1a-4f8e-9d7c-1a2b3c4d5e6f')
PLACE_THUMB_CREDIT_NAMESPACE: UUID = UUID('7a5b6c4d-3e2f-4a9b-8c6d-2b3c4d5e6f7a')
OFFICIAL_VENUE_TARGET_NAMESPACE: UUID = UUID('8b6c7d5e-4f3a-4b0c-9d7e-3c4d5e6f7a8b')
DEGRADED_BLOCK_NAMESPACE: UUID = UUID('9c7d8e6f-5a4b-4c1d-8e9f-4d5e6f7a8b9c')

# Closed 9 block kinds and risk/release rules.
ALL_BLOCK_KINDS: tuple[str, ...] = (
    'prose',
    'place_card',
    'place_carousel',
    'trip_draft_card',
    'trip_diff_card',
    'tool_action_strip',
    'inline_widget',
    'verified_link_card',
    'commerce_action_card',
)
PROGRESSIVE_ALLOWED_BLOCK_KINDS: frozenset[str] = frozenset({
    'prose',
    'place_card',
    'place_carousel',
    'tool_action_strip',
    'inline_widget',
    'verified_link_card',
})
WRITE_ONLY_BLOCK_KINDS: frozenset[str] = frozenset({
    'trip_draft_card',
    'trip_diff_card',
    'commerce_action_card',
})
READ_ONLY_PLACE_ACTIONS: frozenset[str] = frozenset({'focus', 'navigate'})
WRITE_PLACE_ACTIONS: frozenset[str] = frozenset({'propose_stop', 'propose_wish', 'show_driver'})
ALL_PLACE_ACTIONS: frozenset[str] = READ_ONLY_PLACE_ACTIONS | WRITE_PLACE_ACTIONS

# Closed 22 registered tools (byte-for-byte aligned with AnswerBlock-v2.schema.json & LioToolRegistry.swift).
REGISTERED_TOOLS_22: tuple[str, ...] = (
    'show-cards',
    'translation',
    'face-to-face',
    'taxi',
    'metro-guide',
    'transport',
    'hotels',
    'eat-play',
    'convenience',
    'money',
    'nearby',
    'attraction-booking',
    'menu-order',
    'payment-guide',
    'currency',
    'return-hotel',
    'arrival',
    'reminders',
    'roadbook',
    'local-support',
    'scan',
    'picks',
)
REGISTERED_TOOLS_SET: frozenset[str] = frozenset(REGISTERED_TOOLS_22)

# Regexes matching AnswerBlock-v2.schema.json verbatim.
UUID_LOWER_RE = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z')
CITY_KEY_CN_RE = re.compile(r'^CN_[0-9]{6}\Z')
SAFE_TEXT_RE = re.compile(r'^[^\u0000-\u001F\u007F\u202A-\u202E\u2066-\u2069<>]+\Z')
RAW_URL_RE = re.compile(r'(?:[a-zA-Z][a-zA-Z0-9+.\-]*://|[mM][aA][iI][lL][tT][oO]:|[tT][eE][lL]:)')
RFC3339_DT_RE = re.compile(
    r'^[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?(?:[Zz]|[+-][0-9]{2}:[0-9]{2})\Z'
)

# ---------------------------------------------------------------------------
# Tool Authorization Matrix (All 22 Registered Tools)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ToolAuthorizationSpec:
    tool: str
    allowed_parameters: frozenset[str]
    requires_ai_processing: bool = False
    requires_location_consent: bool = False
    offline_safe: bool = False
    requires_build_flag: str | None = None


TOOL_AUTHORIZATION_MATRIX: Mapping[str, ToolAuthorizationSpec] = {
    'show-cards': ToolAuthorizationSpec('show-cards', frozenset({'section'}), offline_safe=True),
    'translation': ToolAuthorizationSpec('translation', frozenset(), requires_ai_processing=True),
    'face-to-face': ToolAuthorizationSpec(
        'face-to-face', frozenset(), requires_ai_processing=True, requires_build_flag='G2CFaceToFaceEnabled'
    ),
    'taxi': ToolAuthorizationSpec(
        'taxi',
        frozenset({'destination', 'destinationEN', 'address', 'addressEN', 'lat', 'lng', 'place_id'}),
        requires_location_consent=False,
    ),
    'metro-guide': ToolAuthorizationSpec('metro-guide', frozenset(), offline_safe=True),
    'transport': ToolAuthorizationSpec('transport', frozenset({'from', 'to', 'tab', 'flight', 'train'})),
    'hotels': ToolAuthorizationSpec('hotels', frozenset({'city'})),
    'eat-play': ToolAuthorizationSpec('eat-play', frozenset()),
    'convenience': ToolAuthorizationSpec('convenience', frozenset(), requires_location_consent=True),
    'money': ToolAuthorizationSpec('money', frozenset(), offline_safe=True),
    'nearby': ToolAuthorizationSpec('nearby', frozenset(), requires_location_consent=True),
    'attraction-booking': ToolAuthorizationSpec('attraction-booking', frozenset({'sight'}), offline_safe=True),
    'menu-order': ToolAuthorizationSpec('menu-order', frozenset(), requires_ai_processing=True),
    'payment-guide': ToolAuthorizationSpec('payment-guide', frozenset(), offline_safe=True),
    'currency': ToolAuthorizationSpec('currency', frozenset()),
    'return-hotel': ToolAuthorizationSpec('return-hotel', frozenset(), offline_safe=True),
    'arrival': ToolAuthorizationSpec('arrival', frozenset(), offline_safe=True),
    'reminders': ToolAuthorizationSpec('reminders', frozenset(), requires_build_flag='G2CRemindersEnabled'),
    'roadbook': ToolAuthorizationSpec('roadbook', frozenset(), offline_safe=True),
    'local-support': ToolAuthorizationSpec('local-support', frozenset(), offline_safe=True),
    'scan': ToolAuthorizationSpec('scan', frozenset({'mode'}), requires_ai_processing=True),
    'picks': ToolAuthorizationSpec('picks', frozenset({'category', 'city'}), offline_safe=True),
}

assert tuple(TOOL_AUTHORIZATION_MATRIX.keys()) == REGISTERED_TOOLS_22


def resolve_authorized_tools(
    *,
    client_capabilities: Iterable[str] | None = None,
    enabled_flags: Iterable[str] | None = None,
    ai_processing_allowed: bool = True,
    location_consent_granted: bool = True,
) -> frozenset[str]:
    """Compute the fail-closed intersection of registered tools, client capabilities, flags, and consent."""
    cap_set = REGISTERED_TOOLS_SET if client_capabilities is None else (frozenset(client_capabilities) & REGISTERED_TOOLS_SET)
    flag_set = None if enabled_flags is None else frozenset(enabled_flags)
    allowed: set[str] = set()
    for tool_id in cap_set:
        spec = TOOL_AUTHORIZATION_MATRIX[tool_id]
        if spec.requires_ai_processing and not ai_processing_allowed:
            continue
        if spec.requires_location_consent and not location_consent_granted:
            continue
        if flag_set is not None and spec.requires_build_flag is not None and spec.requires_build_flag not in flag_set:
            continue
        allowed.add(tool_id)
    return frozenset(allowed)


# ---------------------------------------------------------------------------
# Deterministic 474 PlaceThumbs Offline Asset Registry
# ---------------------------------------------------------------------------

PLACE_THUMBS_MANIFEST_PATH: Path = REPO_ROOT / 'contracts' / 'ui' / 'place-thumbs.v1.json'
IOS_PLACES_MANIFEST_PATH: Path = (
    REPO_ROOT / 'ios' / 'Modules' / 'CJShell' / 'Sources' / 'CJLioUser' / 'Resources' / 'LioPlaces.v1.json'
)
IOS_PLACE_THUMBS_DIR: Path = (
    REPO_ROOT / 'ios' / 'Modules' / 'CJShell' / 'Sources' / 'CJLioUser' / 'Resources' / 'PlaceThumbs'
)


def place_ref_for_id(place_id: str) -> str:
    """Return the deterministic lowercase UUIDv5 `place_ref` for a canonical `pl_*` place ID."""
    clean = str(place_id or '').strip()
    if not clean:
        raise ValueError('place_id must be non-empty')
    return str(uuid5(PLACE_REF_NAMESPACE, f'g2c:place:{clean}'))


def place_thumb_asset_ref(place_id: str, jpg_filename: str) -> str:
    """Return the deterministic lowercase UUIDv5 `asset_ref` matching Swift `LioPlaceThumbAssetRegistry`."""
    return str(uuid5(PLACE_THUMB_ASSET_NAMESPACE, f'g2c:place_thumb:{place_id}:{jpg_filename}'))


def place_thumb_credit_ref(place_id: str, label: str = 'illustration') -> str:
    """Return the deterministic lowercase UUIDv5 `credit_ref` for a bundled PlaceThumbs asset."""
    return str(uuid5(PLACE_THUMB_CREDIT_NAMESPACE, f'g2c:place_thumb_credit:{place_id}:{label}'))


def official_venue_target_ref(venue_id: str) -> str:
    """Return the deterministic lowercase UUIDv5 `target_ref` for one of the 10 official-exclusive venues."""
    return str(uuid5(OFFICIAL_VENUE_TARGET_NAMESPACE, f'g2c:official_venue:{venue_id}'))


@dataclass(frozen=True)
class PlaceThumbAsset:
    place_id: str
    place_ref: str
    city: str
    category: str
    name_zh: str
    name_en: str
    manifest_thumb: str
    jpg_filename: str
    asset_ref: str
    credit_ref: str
    label: Literal['illustration', 'licensed_photo'] = 'illustration'

    def to_media_entry(self) -> dict[str, str]:
        return {
            'credit_ref': self.credit_ref,
            'label': self.label,
            'asset_ref': self.asset_ref,
        }


class PlaceThumbRegistry:
    """Exact 1:1 registry binding all 474 bundled `PlaceThumbs/*.jpg` assets to `LioPlaces.v1.json`.

    Never synthesizes or guesses external image URLs; unknown/unbundled place IDs return `None`
    so callers emit `media: []` and clients render an editorial placeholder.
    """

    def __init__(self, assets: Sequence[PlaceThumbAsset]) -> None:
        self._assets: tuple[PlaceThumbAsset, ...] = tuple(assets)
        self._by_place_id: dict[str, PlaceThumbAsset] = {}
        self._by_place_ref: dict[str, PlaceThumbAsset] = {}
        self._by_asset_ref: dict[str, PlaceThumbAsset] = {}
        self._by_jpg_filename: dict[str, PlaceThumbAsset] = {}
        for asset in self._assets:
            if asset.place_id in self._by_place_id:
                raise ValueError(f'duplicate place_id in PlaceThumbRegistry: {asset.place_id}')
            if asset.asset_ref in self._by_asset_ref:
                raise ValueError(f'duplicate asset_ref collision in PlaceThumbRegistry: {asset.asset_ref}')
            if asset.jpg_filename in self._by_jpg_filename:
                raise ValueError(f'duplicate jpg_filename binding in PlaceThumbRegistry: {asset.jpg_filename}')
            self._by_place_id[asset.place_id] = asset
            self._by_place_ref[asset.place_ref] = asset
            self._by_asset_ref[asset.asset_ref] = asset
            self._by_jpg_filename[asset.jpg_filename] = asset

    @classmethod
    def load_from_index(
        cls,
        index_path: Path = PLACE_THUMBS_MANIFEST_PATH,
    ) -> 'PlaceThumbRegistry':
        """Load the lightweight 474-place JSON manifest packaged into production Docker images (fail-closed)."""
        raw = json.loads(index_path.read_text(encoding='utf-8'))
        if not isinstance(raw, dict) or raw.get('version') != 'place-thumbs.1':
            raise ValueError('place-thumbs.v1.json must declare version "place-thumbs.1"')
        places = raw.get('places')
        if not isinstance(places, list):
            raise ValueError('place-thumbs.v1.json must contain a places list')
        assets: list[PlaceThumbAsset] = []
        for entry in places:
            if not isinstance(entry, dict):
                raise ValueError('place-thumbs.v1.json entries must be JSON objects')
            pid = str(entry.get('id') or '').strip()
            manifest_thumb = str(entry.get('thumb') or '').strip()
            jpg_name = str(entry.get('jpg') or '').strip()
            if not pid or not manifest_thumb.endswith('.png'):
                raise ValueError(f'invalid place-thumbs.v1.json entry for id={pid!r}')
            if any(bad in field for field in (manifest_thumb, jpg_name) for bad in ('/', '\\', '..')):
                raise ValueError(f'unsafe path segment in place-thumbs.v1.json entry for id={pid!r}')
            expected_jpg = f'{pid}_thumb.jpg'
            if jpg_name != expected_jpg or f'{manifest_thumb[:-4]}.jpg' != expected_jpg:
                raise ValueError(f'mismatched jpg binding in place-thumbs.v1.json for id={pid!r}')
            assets.append(
                PlaceThumbAsset(
                    place_id=pid,
                    place_ref=place_ref_for_id(pid),
                    city=str(entry.get('city') or '').strip(),
                    category=str(entry.get('category') or '').strip(),
                    name_zh=str(entry.get('name_zh') or pid).strip(),
                    name_en=str(entry.get('name_en') or pid).strip(),
                    manifest_thumb=manifest_thumb,
                    jpg_filename=jpg_name,
                    asset_ref=place_thumb_asset_ref(pid, jpg_name),
                    credit_ref=place_thumb_credit_ref(pid, 'illustration'),
                    label='illustration',
                )
            )
        declared_count = raw.get('count')
        if type(declared_count) is not int or declared_count != len(assets) or len(assets) != EXPECTED_PLACE_THUMB_COUNT:
            raise ValueError(
                f'place-thumbs.v1.json count mismatch: expected {EXPECTED_PLACE_THUMB_COUNT}, '
                f'declared={declared_count!r}, loaded={len(assets)}'
            )
        return cls(assets)

    @classmethod
    def load_default(
        cls,
        *,
        index_path: Path | None = None,
        manifest_path: Path | None = None,
        thumbs_dir: Path | None = None,
        allow_missing: bool = False,
    ) -> 'PlaceThumbRegistry':
        if manifest_path is None and thumbs_dir is None:
            resolved_index = index_path if index_path is not None else PLACE_THUMBS_MANIFEST_PATH
            return cls.load_from_index(resolved_index)
        eff_manifest = manifest_path if manifest_path is not None else IOS_PLACES_MANIFEST_PATH
        eff_thumbs = thumbs_dir if thumbs_dir is not None else IOS_PLACE_THUMBS_DIR
        if allow_missing and (not eff_manifest.is_file() or not eff_thumbs.is_dir()):
            return cls(())
        raw = json.loads(eff_manifest.read_text(encoding='utf-8'))
        places = raw.get('places') if isinstance(raw, dict) else raw
        if not isinstance(places, list):
            raise ValueError('LioPlaces.v1.json must contain a places list')
        available_jpgs: dict[str, Path] = {
            p.name: p
            for p in sorted(eff_thumbs.glob('*.jpg'))
            if p.is_file() and p.stat().st_size > 0
        }
        assets: list[PlaceThumbAsset] = []
        for entry in places:
            if not isinstance(entry, dict):
                continue
            pid = str(entry.get('id') or '').strip()
            manifest_thumb = str(entry.get('thumb') or '').strip()
            if not pid or not manifest_thumb.endswith('.png'):
                continue
            if '/' in manifest_thumb or '\\' in manifest_thumb or '..' in manifest_thumb:
                continue
            stem = manifest_thumb[:-4]
            # Enforce exact 1:1 identity between place_id and `<place_id>_thumb.jpg` (zero misbinding).
            expected_jpg = f'{pid}_thumb.jpg'
            jpg_name = f'{stem}.jpg'
            if jpg_name != expected_jpg or jpg_name not in available_jpgs:
                continue
            assets.append(
                PlaceThumbAsset(
                    place_id=pid,
                    place_ref=place_ref_for_id(pid),
                    city=str(entry.get('city') or '').strip(),
                    category=str(entry.get('category') or '').strip(),
                    name_zh=str(entry.get('name_zh') or pid).strip(),
                    name_en=str(entry.get('name_en') or pid).strip(),
                    manifest_thumb=manifest_thumb,
                    jpg_filename=jpg_name,
                    asset_ref=place_thumb_asset_ref(pid, jpg_name),
                    credit_ref=place_thumb_credit_ref(pid, 'illustration'),
                    label='illustration',
                )
            )
        return cls(assets)

    @property
    def count(self) -> int:
        return len(self._assets)

    @property
    def assets(self) -> tuple[PlaceThumbAsset, ...]:
        return self._assets

    def by_place_id(self, place_id: str) -> PlaceThumbAsset | None:
        return self._by_place_id.get(place_id)

    def by_place_ref(self, place_ref: str) -> PlaceThumbAsset | None:
        return self._by_place_ref.get(place_ref)

    def by_asset_ref(self, asset_ref: str) -> PlaceThumbAsset | None:
        return self._by_asset_ref.get(asset_ref)

    def media_for_place_id(self, place_id: str) -> list[dict[str, str]]:
        asset = self.by_place_id(place_id)
        return [asset.to_media_entry()] if asset is not None else []


# ---------------------------------------------------------------------------
# ADR-0018 R11 Official-Exclusive 10 Attractions Guard & Neutral Ranking
# ---------------------------------------------------------------------------


_APOSTROPHE_FOLD_TABLE = str.maketrans({
    '\u2018': "'",
    '\u2019': "'",
    '\u02bc': "'",
    '\uff07': "'",
    '`': "'",
})
_WS_COLLAPSE_RE = re.compile(r'\s+')

_EXTRA_OFFICIAL_VENUE_ALIASES: Mapping[str, tuple[str, ...]] = {
    'beijing.prince-gong-mansion': ("Prince Kung's Palace Museum",),
    'lijiang.jade-dragon-snow-mountain-cableway': ('冰川公园大索道', 'Yulong Glacier Park Cableway'),
    'xiamen.gulangyu-ferry': ('厦门轮渡码头', 'Xiamen Ferry Terminal'),
}


_NON_BEIJING_PALACE_GUARD_RE = re.compile(
    r'香港故[宫宮]|hong\s*kong\s*palace|\bhkpm\b|'
    r'홍콩\s*고궁|'
    r'mus[eé]e\s+du\s+palais(?:\s+culturel)?\s+de\s+hong\s*kong|'
    r'museo\s+del\s+palacio(?:\s+cultural)?\s+de\s+hong\s*kong|'
    r'гонконг\w*\s+(?:музе\w*\s+(?:дворца\s+)?)?гугун\w*|'
    r'музе\w*\s+(?:дворца\s+)?гугун\w*\s+в\s+гонконге|'
    r'hong\s*kong[-\s]*palastmuseum|palastmuseum\s+hong\s*kong|'
    r'沈阳故[宫宮]|shenyang\s*(?:imperial\s*)?palace|'
    r'台北故[宫宮]|臺北故宮|taipei\s+(?:national\s+)?palace\s+museum|'
    r'故[宫宮]鼓浪屿|鼓浪屿外国文物馆|kulangsu\s+gallery\s+of\s+foreign\s+artifacts',
    re.IGNORECASE,
)

_SHARED_CITY_COMPATIBILITY: Mapping[str, frozenset[str]] = {
    'deyang': frozenset({'deyang', 'chengdu'}),
    'chengdu': frozenset({'chengdu', 'deyang', 'dujiangyan'}),
    'dujiangyan': frozenset({'dujiangyan', 'chengdu'}),
    'guilin': frozenset({'guilin', 'yangshuo'}),
    'yangshuo': frozenset({'yangshuo', 'guilin'}),
}


def _normalize_official_match_text(text: str) -> str:
    nfkc = unicodedata.normalize('NFKC', text).translate(_APOSTROPHE_FOLD_TABLE)
    return _WS_COLLAPSE_RE.sub(' ', nfkc).strip().casefold()


def _normalize_guard_city(city: str) -> str:
    c = city.strip().casefold().replace('-', '_').replace(' ', '_')
    return 'hongkong' if c in ('hong_kong', 'hongkong') else c


class OfficialExclusiveAnswerBlockGuard:
    """Enforces ADR-0018 R11: all official-exclusive attractions strictly forbid commercial
    offers/affiliate links (`commerce_action_card`) and may only emit `verified_link_card`
    with `scope == "official_only"`.
    """

    def __init__(self, gate: OfficialExclusiveNeutralityGate) -> None:
        if len(gate.venues) != EXPECTED_OFFICIAL_EXCLUSIVE_COUNT:
            raise ValueError(
                f'Expected exactly {EXPECTED_OFFICIAL_EXCLUSIVE_COUNT} official-exclusive venues, got {len(gate.venues)}'
            )
        self._gate = gate
        self._by_target_ref: dict[str, str] = {}
        self._by_place_ref: dict[str, str] = {}
        self._by_rule_id: dict[str, str] = {}
        self._rule_city_slug: dict[str, str] = {}
        self._exact_alias_to_rule_id: dict[str, str] = {}
        for v in gate.venues:
            self._by_rule_id[v.rule_id] = v.rule_id
            self._rule_city_slug[v.rule_id] = _normalize_guard_city(v.rule_id.split('.', 1)[0])
            self._by_target_ref[official_venue_target_ref(v.rule_id)] = v.rule_id
            for pid in v.canonical_place_ids:
                self._by_place_ref[place_ref_for_id(pid)] = v.rule_id
                self._by_target_ref[place_ref_for_id(pid)] = v.rule_id
            for raw_alias in (*v.aliases, *_EXTRA_OFFICIAL_VENUE_ALIASES.get(v.rule_id, ())):
                norm = _normalize_official_match_text(raw_alias)
                if norm:
                    self._exact_alias_to_rule_id.setdefault(norm, v.rule_id)
        for rule in OFFICIAL_ONLY_RULES:
            if rule.venue_id not in self._by_rule_id:
                continue
            for raw_kw in (rule.official_name_zh, rule.official_name_en, *rule.exact_keywords):
                norm = _normalize_official_match_text(raw_kw)
                if norm:
                    self._exact_alias_to_rule_id.setdefault(norm, rule.venue_id)

    @classmethod
    def load_default(cls) -> 'OfficialExclusiveAnswerBlockGuard':
        geo_registry = CanonicalGeoRegistry.load_default()
        gate = OfficialExclusiveNeutralityGate.load_default(registry=geo_registry)
        # Cross-verify against commerce affiliate SSOT (must also contain all official-exclusive venues).
        affiliate_ids = frozenset(r.venue_id for r in OFFICIAL_ONLY_RULES)
        if not gate.venue_ids.issubset(affiliate_ids):
            missing = sorted(gate.venue_ids - affiliate_ids)
            raise RuntimeError(f'OFFICIAL_ONLY_RULES missing official-exclusive venues: {missing}')
        guard = cls(gate)
        # ADR-0018 42/42 place_ref closure invariant: every official-exclusive venue must map >=1 place_ref.
        unmapped = sorted(v.rule_id for v in gate.venues if not v.canonical_place_ids)
        if unmapped:
            raise RuntimeError(f'OfficialExclusiveAnswerBlockGuard missing place_ref mappings: {unmapped}')
        return guard

    @property
    def gate(self) -> OfficialExclusiveNeutralityGate:
        return self._gate

    @property
    def venue_ids(self) -> frozenset[str]:
        return self._gate.venue_ids

    def _city_compatible(self, rule_id: str, allowed_cities: Sequence[str] | None) -> bool:
        if not allowed_cities:
            return True
        norm_allowed = {_normalize_guard_city(c) for c in allowed_cities if isinstance(c, str) and c.strip()}
        if not norm_allowed:
            return True
        rule_city = self._rule_city_slug.get(rule_id)
        if not rule_city:
            return True
        compat = _SHARED_CITY_COMPATIBILITY.get(rule_city, frozenset({rule_city}))
        return bool(compat & norm_allowed)

    def match_official_exclusive_id(
        self,
        *,
        target_ref: str | None = None,
        place_ref: str | None = None,
        venue_id: str | None = None,
        place_id: str | None = None,
        venue_name: str | None = None,
        seller: str | None = None,
        destination_url: str | None = None,
        allowed_cities: Sequence[str] | None = None,
    ) -> str | None:
        if target_ref and target_ref in self._by_target_ref:
            return self._by_target_ref[target_ref]
        if place_ref and place_ref in self._by_place_ref:
            return self._by_place_ref[place_ref]
        if place_id:
            derived_ref = place_ref_for_id(place_id)
            if derived_ref in self._by_place_ref:
                return self._by_place_ref[derived_ref]
        if venue_id and venue_id in self._by_rule_id:
            return venue_id
        normalized_names = [
            _normalize_official_match_text(item)
            for item in (venue_name, seller)
            if isinstance(item, str) and item.strip()
        ]
        # Exact normalized alias match first (e.g. "Prince Kung's Palace Museum" -> beijing.prince-gong-mansion,
        # never falling through to a shorter substring token like "palace museum").
        for candidate in normalized_names:
            exact_hit = self._exact_alias_to_rule_id.get(candidate)
            if exact_hit is not None and self._city_compatible(exact_hit, allowed_cities):
                return exact_hit
        matched_gate = self._gate.match(
            rule_id=venue_id,
            canonical_id=place_id,
            names=[venue_name, seller, *normalized_names],
            urls=[destination_url],
        )
        if matched_gate is not None and self._city_compatible(matched_gate.rule_id, allowed_cities):
            return matched_gate.rule_id
        # Guard homonymous non-Beijing palaces (Hong Kong Palace Museum / Shenyang / Taipei / Kulangsu)
        # before falling back to `match_official_only`.
        raw_name_blob = ' '.join(item for item in (venue_name, seller) if isinstance(item, str) and item.strip())
        is_non_beijing_palace = bool(raw_name_blob and _NON_BEIJING_PALACE_GUARD_RE.search(raw_name_blob))
        matched_aff = match_official_only(
            venue_id=venue_id,
            venue_name=venue_name or seller,
            destination_url=destination_url,
        )
        if matched_aff is not None:
            if matched_aff.venue_id == 'beijing.palace-museum' and is_non_beijing_palace:
                return None
            if self._city_compatible(matched_aff.venue_id, allowed_cities):
                return matched_aff.venue_id
        return None


@dataclass(frozen=True)
class NeutralPlaceCandidate:
    """Allowlist-only place ranking projection containing ZERO commission/margin/revenue fields."""

    place_id: str
    name: str
    area_label: str
    matches_intent: bool = True
    available: bool = True
    is_official: bool = False
    traveler_fit_bps: int = 8000
    distance_meters: int = 0
    visit_minutes: int = 90
    verified: bool = True
    actions: tuple[str, ...] = ('focus', 'navigate')

    def __post_init__(self) -> None:
        if not isinstance(self.place_id, str) or not self.place_id.strip():
            raise ValueError('place_id is required')
        if type(self.traveler_fit_bps) is not int or not (0 <= self.traveler_fit_bps <= 10000):
            raise ValueError('traveler_fit_bps must be int in [0, 10000]')
        if type(self.distance_meters) is not int or self.distance_meters < 0:
            raise ValueError('distance_meters must be non-negative int')
        if type(self.visit_minutes) is not int or self.visit_minutes < 0:
            raise ValueError('visit_minutes must be non-negative int')


_NEUTRAL_PLACE_FIELDS: frozenset[str] = frozenset({
    'place_id',
    'name',
    'area_label',
    'matches_intent',
    'available',
    'is_official',
    'traveler_fit_bps',
    'distance_meters',
    'visit_minutes',
    'verified',
    'actions',
})
assert not (_NEUTRAL_PLACE_FIELDS & FORBIDDEN_REVENUE_FIELDS)


def project_neutral_place_candidate(
    raw: NeutralPlaceCandidate | Mapping[str, Any],
) -> tuple[NeutralPlaceCandidate, int]:
    """Strip all revenue/commission/partner-boost keys before place ranking (never reads their values)."""
    if isinstance(raw, NeutralPlaceCandidate):
        return raw, 0
    if not isinstance(raw, Mapping):
        raise TypeError('place candidate must be NeutralPlaceCandidate or Mapping')
    stripped = sum(1 for k in raw.keys() if _is_forbidden_revenue_key(str(k)))

    def _safe_get(field_name: str, default: Any) -> Any:
        if field_name in _NEUTRAL_PLACE_FIELDS and not _is_forbidden_revenue_key(field_name):
            return raw.get(field_name, default)
        return default

    raw_actions = _safe_get('actions', ('focus', 'navigate'))
    actions_tuple = tuple(str(a) for a in raw_actions) if isinstance(raw_actions, (list, tuple)) else ('focus', 'navigate')
    return (
        NeutralPlaceCandidate(
            place_id=str(_safe_get('place_id', '')),
            name=str(_safe_get('name', '')),
            area_label=str(_safe_get('area_label', '')),
            matches_intent=bool(_safe_get('matches_intent', True)),
            available=bool(_safe_get('available', True)),
            is_official=bool(_safe_get('is_official', False)),
            traveler_fit_bps=int(_safe_get('traveler_fit_bps', 8000)),
            distance_meters=int(_safe_get('distance_meters', 0)),
            visit_minutes=int(_safe_get('visit_minutes', 90)),
            verified=bool(_safe_get('verified', True)),
            actions=actions_tuple,
        ),
        stripped,
    )


def rank_places_neutrally(
    candidates: Sequence[NeutralPlaceCandidate | Mapping[str, Any]],
) -> tuple[NeutralPlaceCandidate, ...]:
    """Deterministic traveler-centric ranking with strictly zero commission/margin influence (R11)."""
    projected = [project_neutral_place_candidate(c)[0] for c in candidates]
    return tuple(
        sorted(
            projected,
            key=lambda c: (
                0 if c.matches_intent else 1,
                0 if c.available else 1,
                0 if c.is_official else 1,
                0 if c.verified else 1,
                -c.traveler_fit_bps,
                c.distance_meters,
                c.place_id,
            ),
        )
    )


# ---------------------------------------------------------------------------
# Validation Errors & Closed Validator
# ---------------------------------------------------------------------------


class AnswerBlockV2ValidationError(ValueError):
    """Fail-closed validation error carrying a canonical machine-readable rejection code."""

    def __init__(self, code: str, message: str, *, path: str = '$') -> None:
        super().__init__(f'[{code}] {path}: {message}')
        self.code = code
        self.message = message
        self.path = path


class OfficialExclusiveCommerceForbiddenError(AnswerBlockV2ValidationError):
    """Raised when a commerce_action_card targets one of the 10 official-exclusive attractions (R11)."""

    def __init__(self, venue_id: str, *, path: str = '$') -> None:
        super().__init__(
            'official_exclusive_commerce_forbidden',
            f'official-exclusive venue {venue_id!r} strictly forbids commerce_action_card / commission links',
            path=path,
        )
        self.venue_id = venue_id


_SCHEMA_CACHE: tuple[dict[str, Any], Draft202012Validator] | None = None
_PLACE_THUMB_REGISTRY_CACHE: PlaceThumbRegistry | None = None
_OFFICIAL_GUARD_CACHE: OfficialExclusiveAnswerBlockGuard | None = None


def load_answer_block_v2_schema(*, verify_digest: bool = True) -> dict[str, Any]:
    """Load the locked `contracts/ui/AnswerBlock-v2.schema.json` and optionally verify its SHA-256."""
    raw_bytes = ANSWER_BLOCK_V2_SCHEMA_PATH.read_bytes()
    if verify_digest:
        digest = hashlib.sha256(raw_bytes).hexdigest()
        if digest != LOCKED_ANSWER_BLOCK_V2_SCHEMA_SHA256:
            raise RuntimeError(
                f'AnswerBlock-v2.schema.json SHA-256 mismatch: expected '
                f'{LOCKED_ANSWER_BLOCK_V2_SCHEMA_SHA256}, got {digest}'
            )
    return json.loads(raw_bytes.decode('utf-8'))


def get_answer_block_v2_validator() -> Draft202012Validator:
    global _SCHEMA_CACHE
    if _SCHEMA_CACHE is None:
        schema = load_answer_block_v2_schema(verify_digest=True)
        Draft202012Validator.check_schema(schema)
        _SCHEMA_CACHE = (schema, Draft202012Validator(schema, format_checker=FormatChecker()))
    return _SCHEMA_CACHE[1]


def get_default_place_thumb_registry() -> PlaceThumbRegistry:
    global _PLACE_THUMB_REGISTRY_CACHE
    if _PLACE_THUMB_REGISTRY_CACHE is None:
        _PLACE_THUMB_REGISTRY_CACHE = PlaceThumbRegistry.load_default()
    return _PLACE_THUMB_REGISTRY_CACHE


def get_default_official_exclusive_guard() -> OfficialExclusiveAnswerBlockGuard:
    global _OFFICIAL_GUARD_CACHE
    if _OFFICIAL_GUARD_CACHE is None:
        _OFFICIAL_GUARD_CACHE = OfficialExclusiveAnswerBlockGuard.load_default()
    return _OFFICIAL_GUARD_CACHE


_ANSWER_BLOCK_V2_ENVELOPE_KEYS: frozenset[str] = frozenset({
    'schema',
    'batch_id',
    'view_ref',
    'projection_id',
    'authority_ref',
    'blocks',
    'answer_block_v2',
})
_ANSWER_BLOCK_V2_BLOCK_HINT_KEYS: frozenset[str] = frozenset({
    'kind',
    'runs',
    'place',
    'places',
    'draft_ref',
    'proposal_ref',
    'entries',
    'widget',
    'snapshot_ref',
    'evidence_ref',
    'target_ref',
    'policy_ref',
    'offer_ref',
    'cancellation_ref',
    'seller',
    'mor',
})
_ALL_BLOCK_KINDS_LOWER: frozenset[str] = frozenset(k.lower() for k in ALL_BLOCK_KINDS)
_CANDIDATE_MAX_DEPTH = 8


def _is_candidate_node(node: Any, *, depth: int) -> bool:
    if depth > _CANDIDATE_MAX_DEPTH:
        return False
    if isinstance(node, str):
        return node.strip().lower() == 'answerblock.v2'
    if isinstance(node, Mapping):
        raw_keys = list(node.keys())
        norm_keys = {k.strip().lower() for k in raw_keys if isinstance(k, str)}
        if norm_keys & _ANSWER_BLOCK_V2_ENVELOPE_KEYS:
            return True
        if 'block_id' in norm_keys:
            # Always catch nested `block_id`, tampered case/whitespace `BLOCK_ID`, UUID block_ids,
            # or any object pairing `block_id` with AnswerBlock.v2 block fields; preserve legacy
            # WS-0 metadata stub `{"block_id": "meta"}` / `{"block_id": "b1", ...}` at root depth.
            if depth > 0 or 'block_id' not in node or (norm_keys & _ANSWER_BLOCK_V2_BLOCK_HINT_KEYS):
                return True
            bid = node.get('block_id')
            if isinstance(bid, str) and UUID_LOWER_RE.fullmatch(bid.strip().lower()):
                return True
        for raw_k, val in node.items():
            if isinstance(raw_k, str) and raw_k.strip().lower() == 'kind':
                if isinstance(val, str) and val.strip().lower() in _ALL_BLOCK_KINDS_LOWER:
                    return True
            if _is_candidate_node(val, depth=depth + 1):
                return True
        return False
    if isinstance(node, (list, tuple)):
        return any(_is_candidate_node(item, depth=depth + 1) for item in node)
    return False


def is_answer_block_v2_candidate(payload: Any) -> bool:
    """Return True when a `verified_block` payload is an `AnswerBlock.v2` batch or tampered/omitted-schema batch.

    Closes omitted-schema, case/whitespace-tampered key, and nested-forgery bypasses (#A01 P0-03 / R1 P1-1):
    recursively inspects up to depth 8 for normalized envelope keys, closed block `kind` values, or any
    `answerblock.v2` schema marker string.
    """
    if not isinstance(payload, Mapping):
        return False
    return _is_candidate_node(payload, depth=0)


def _normalize_now(now: datetime | None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError('now must be timezone-aware')
    return now.astimezone(timezone.utc)


def _parse_rfc3339_datetime(raw: Any, *, path: str) -> datetime:
    if not isinstance(raw, str) or len(raw) > 36 or not RFC3339_DT_RE.fullmatch(raw):
        raise AnswerBlockV2ValidationError(
            'invalid_time_window',
            f'timestamp must be timezone-aware RFC3339 date-time (<=36 chars), got {raw!r}',
            path=path,
        )
    normalized = f'{raw[:-1]}+00:00' if raw.endswith(('Z', 'z')) else raw
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise AnswerBlockV2ValidationError(
            'invalid_time_window', f'unparseable RFC3339 timestamp: {raw!r}', path=path
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise AnswerBlockV2ValidationError(
            'invalid_time_window', f'timestamp missing timezone offset: {raw!r}', path=path
        )
    return parsed.astimezone(timezone.utc)


def _assert_uuid_lower(value: Any, *, path: str) -> str:
    if not isinstance(value, str) or not UUID_LOWER_RE.fullmatch(value):
        raise AnswerBlockV2ValidationError(
            'invalid_uuid', f'expected lowercase canonical UUID, got {value!r}', path=path
        )
    return value


def _assert_strict_int(value: Any, *, lo: int, hi: int, path: str) -> int:
    if type(value) is not int or not (lo <= value <= hi):
        raise AnswerBlockV2ValidationError(
            'invalid_type', f'expected integer in [{lo}, {hi}], got {value!r}', path=path
        )
    return value


def _assert_safe_string(value: Any, *, max_len: int, path: str) -> str:
    if not isinstance(value, str) or not (1 <= len(value) <= max_len):
        raise AnswerBlockV2ValidationError(
            'schema_violation', f'expected string with length 1..{max_len}', path=path
        )
    if RAW_URL_RE.search(value):
        raise AnswerBlockV2ValidationError(
            'raw_url', 'raw URL or mailto:/tel: scheme is strictly forbidden in AnswerBlock.v2 text', path=path
        )
    if not SAFE_TEXT_RE.fullmatch(value):
        raise AnswerBlockV2ValidationError(
            'invalid_control_or_bidi',
            'control characters, BiDi overrides/isolates, or HTML angle brackets are forbidden',
            path=path,
        )
    return value


def _assert_no_bool_ints_anywhere(obj: Any, *, path: str = '$') -> None:
    """Reject Python `bool` masquerading as JSON integer on integer fields before jsonschema checks."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            sub_path = f'{path}.{k}'
            if k in ('revision', 'ordinal', 'day', 'day_count', 'plan_revision', 'change_count') and isinstance(v, bool):
                raise AnswerBlockV2ValidationError(
                    'invalid_type', f'boolean is not valid for integer field {k!r}', path=sub_path
                )
            _assert_no_bool_ints_anywhere(v, path=sub_path)
    elif isinstance(obj, list):
        for idx, elem in enumerate(obj):
            _assert_no_bool_ints_anywhere(elem, path=f'{path}[{idx}]')


def _precheck_canonical_semantics(
    batch: Mapping[str, Any],
    *,
    now_utc: datetime,
    authorized_tools: frozenset[str] | None,
    official_guard: OfficialExclusiveAnswerBlockGuard,
    commerce_target_metadata: Mapping[str, Mapping[str, str]] | None,
    allow_natural_expiry: bool = False,
) -> None:
    """Deterministic semantic & security checks returning exact canonical rejection codes."""
    if not isinstance(batch, Mapping):
        raise AnswerBlockV2ValidationError('schema_violation', 'batch must be a JSON object', path='$')

    _assert_no_bool_ints_anywhere(batch)

    if batch.get('schema') != ANSWER_BLOCK_V2_SCHEMA_VERSION:
        raise AnswerBlockV2ValidationError(
            'schema_violation', f'schema must be {ANSWER_BLOCK_V2_SCHEMA_VERSION!r}', path='$.schema'
        )

    for uuid_key in ('batch_id', 'view_ref', 'projection_id', 'authority_ref'):
        if uuid_key in batch:
            _assert_uuid_lower(batch.get(uuid_key), path=f'$.{uuid_key}')

    release = batch.get('release')
    risk = batch.get('risk')
    if release == 'progressive' and risk not in ('R0', 'R1'):
        raise AnswerBlockV2ValidationError(
            'progressive_write_action',
            f'progressive release permits only R0/R1 risk, got {risk!r}',
            path='$.risk',
        )
    if release == 'verified_batch' and risk not in ('R2', 'R3'):
        raise AnswerBlockV2ValidationError(
            'schema_violation',
            f'verified_batch release requires R2/R3 risk, got {risk!r}',
            path='$.risk',
        )

    blocks = batch.get('blocks')
    if not isinstance(blocks, list) or not (1 <= len(blocks) <= MAX_BLOCKS_PER_BATCH):
        raise AnswerBlockV2ValidationError(
            'schema_violation', f'blocks must be an array with 1..{MAX_BLOCKS_PER_BATCH} items', path='$.blocks'
        )

    seen_block_ids: set[str] = set()
    # Maps (list_id, ordinal) -> item_ref across batch to catch conflicting slot assignments.
    batch_slot_bindings: dict[tuple[str, int], str] = {}

    def _validate_slot(slot_obj: Any, *, path: str, register_in_batch: bool = True) -> tuple[str, int, str]:
        if not isinstance(slot_obj, Mapping):
            raise AnswerBlockV2ValidationError('schema_violation', 'slot must be an object', path=path)
        list_id = _assert_uuid_lower(slot_obj.get('list_id'), path=f'{path}.list_id')
        ordinal = _assert_strict_int(slot_obj.get('ordinal'), lo=1, hi=128, path=f'{path}.ordinal')
        item_ref = _assert_uuid_lower(slot_obj.get('item_ref'), path=f'{path}.item_ref')
        if register_in_batch:
            key = (list_id, ordinal)
            prev = batch_slot_bindings.get(key)
            if prev is not None and prev != item_ref:
                raise AnswerBlockV2ValidationError(
                    'duplicate_slot',
                    f'slot ({list_id}, {ordinal}) bound to conflicting item_ref values',
                    path=path,
                )
            batch_slot_bindings[key] = item_ref
        return list_id, ordinal, item_ref

    def _validate_place(place_obj: Any, *, path: str) -> tuple[str, int, str, str]:
        if not isinstance(place_obj, Mapping):
            raise AnswerBlockV2ValidationError('schema_violation', 'place must be an object', path=path)
        list_id, ordinal, item_ref = _validate_slot(place_obj.get('slot'), path=f'{path}.slot')
        place_ref = _assert_uuid_lower(place_obj.get('place_ref'), path=f'{path}.place_ref')
        _assert_safe_string(place_obj.get('name'), max_len=96, path=f'{path}.name')
        _assert_safe_string(place_obj.get('area_label'), max_len=96, path=f'{path}.area_label')
        media = place_obj.get('media')
        if isinstance(media, list):
            for m_idx, media_item in enumerate(media):
                m_path = f'{path}.media[{m_idx}]'
                if isinstance(media_item, Mapping):
                    _assert_uuid_lower(media_item.get('credit_ref'), path=f'{m_path}.credit_ref')
                    _assert_uuid_lower(media_item.get('asset_ref'), path=f'{m_path}.asset_ref')
        actions = place_obj.get('actions')
        if isinstance(actions, list):
            for a_idx, action in enumerate(actions):
                if release == 'progressive' and action in WRITE_PLACE_ACTIONS:
                    raise AnswerBlockV2ValidationError(
                        'progressive_write_action',
                        f'progressive release forbids write action {action!r}',
                        path=f'{path}.actions[{a_idx}]',
                    )
        return list_id, ordinal, item_ref, place_ref

    for idx, blk in enumerate(blocks):
        b_path = f'$.blocks[{idx}]'
        if not isinstance(blk, Mapping):
            raise AnswerBlockV2ValidationError('schema_violation', 'block must be an object', path=b_path)
        kind = blk.get('kind')
        if not isinstance(kind, str) or kind not in ALL_BLOCK_KINDS:
            raise AnswerBlockV2ValidationError(
                'schema_violation', f'unknown block kind {kind!r}', path=f'{b_path}.kind'
            )

        block_id = _assert_uuid_lower(blk.get('block_id'), path=f'{b_path}.block_id')
        if block_id in seen_block_ids:
            raise AnswerBlockV2ValidationError(
                'duplicate_block_id', f'duplicate block_id {block_id!r}', path=f'{b_path}.block_id'
            )
        seen_block_ids.add(block_id)

        if release == 'progressive' and kind not in PROGRESSIVE_ALLOWED_BLOCK_KINDS:
            raise AnswerBlockV2ValidationError(
                'progressive_write_action',
                f'progressive release forbids block kind {kind!r}',
                path=f'{b_path}.kind',
            )

        if kind == 'prose':
            runs = blk.get('runs')
            if isinstance(runs, list):
                for r_idx, run in enumerate(runs):
                    r_path = f'{b_path}.runs[{r_idx}]'
                    if not isinstance(run, Mapping):
                        continue
                    rtype = run.get('type')
                    if rtype == 'text':
                        _assert_safe_string(run.get('text'), max_len=768, path=f'{r_path}.text')
                    elif rtype == 'entity':
                        _assert_safe_string(run.get('label'), max_len=96, path=f'{r_path}.label')
                        _validate_slot(run.get('slot'), path=f'{r_path}.slot')
                    elif rtype == 'cite':
                        _assert_safe_string(run.get('label'), max_len=96, path=f'{r_path}.label')
                        _assert_uuid_lower(run.get('evidence_ref'), path=f'{r_path}.evidence_ref')

        elif kind == 'place_card':
            _validate_place(blk.get('place'), path=f'{b_path}.place')

        elif kind == 'place_carousel':
            places = blk.get('places')
            if isinstance(places, list):
                keys: list[tuple[str, int]] = []
                list_ids: set[str] = set()
                item_refs: set[str] = set()
                place_refs: set[str] = set()
                for p_idx, place_obj in enumerate(places):
                    list_id, ordinal, item_ref, place_ref = _validate_place(
                        place_obj, path=f'{b_path}.places[{p_idx}]'
                    )
                    key = (list_id, ordinal)
                    if key in keys:
                        raise AnswerBlockV2ValidationError(
                            'duplicate_slot',
                            f'duplicate (list_id, ordinal)={key} inside place_carousel',
                            path=f'{b_path}.places[{p_idx}].slot',
                        )
                    if item_ref in item_refs or place_ref in place_refs:
                        raise AnswerBlockV2ValidationError(
                            'duplicate_slot',
                            'duplicate place_ref or item_ref inside place_carousel',
                            path=f'{b_path}.places[{p_idx}]',
                        )
                    keys.append(key)
                    list_ids.add(list_id)
                    item_refs.add(item_ref)
                    place_refs.add(place_ref)
                if len(list_ids) > 1:
                    raise AnswerBlockV2ValidationError(
                        'mixed_list_id',
                        'all places in place_carousel must share a single list_id',
                        path=f'{b_path}.places',
                    )
                if keys != sorted(keys):
                    raise AnswerBlockV2ValidationError(
                        'slot_order_invalid',
                        'place_carousel slots must be in strictly ascending ordinal order',
                        path=f'{b_path}.places',
                    )

        elif kind == 'trip_draft_card':
            _assert_uuid_lower(blk.get('draft_ref'), path=f'{b_path}.draft_ref')
            _assert_uuid_lower(blk.get('verified_plan_ref'), path=f'{b_path}.verified_plan_ref')
            day_count = _assert_strict_int(blk.get('day_count'), lo=1, hi=60, path=f'{b_path}.day_count')
            days = blk.get('days')
            if not isinstance(days, list):
                raise AnswerBlockV2ValidationError('invalid_day_sequence', 'days must be a list', path=f'{b_path}.days')
            day_nums: list[int] = []
            for d_idx, day_obj in enumerate(days):
                d_path = f'{b_path}.days[{d_idx}]'
                if not isinstance(day_obj, Mapping):
                    raise AnswerBlockV2ValidationError('invalid_day_sequence', 'day must be an object', path=d_path)
                day_no = _assert_strict_int(day_obj.get('day'), lo=1, hi=366, path=f'{d_path}.day')
                day_nums.append(day_no)
                segments = day_obj.get('segments')
                if isinstance(segments, list):
                    for s_idx, seg in enumerate(segments):
                        s_path = f'{d_path}.segments[{s_idx}]'
                        if not isinstance(seg, Mapping):
                            continue
                        _assert_uuid_lower(seg.get('leg_ref'), path=f'{s_path}.leg_ref')
                        city_key = seg.get('city_key')
                        if not isinstance(city_key, str) or not CITY_KEY_CN_RE.fullmatch(city_key):
                            raise AnswerBlockV2ValidationError(
                                'schema_violation', f'invalid city_key {city_key!r}', path=f'{s_path}.city_key'
                            )
                        _assert_safe_string(seg.get('city_label'), max_len=96, path=f'{s_path}.city_label')
                        stops = seg.get('stops')
                        if isinstance(stops, list):
                            seg_slots: set[tuple[str, int]] = set()
                            for st_idx, st in enumerate(stops):
                                l_id, ord_n, _ = _validate_slot(st, path=f'{s_path}.stops[{st_idx}]')
                                if (l_id, ord_n) in seg_slots:
                                    raise AnswerBlockV2ValidationError(
                                        'duplicate_slot',
                                        f'duplicate stop slot ({l_id}, {ord_n}) in segment',
                                        path=f'{s_path}.stops[{st_idx}]',
                                    )
                                seg_slots.add((l_id, ord_n))
            expected_days = list(range(1, day_count + 1))
            if day_nums != expected_days:
                raise AnswerBlockV2ValidationError(
                    'invalid_day_sequence',
                    f'days must be contiguous 1..{day_count}, got {day_nums}',
                    path=f'{b_path}.days',
                )

        elif kind == 'trip_diff_card':
            _assert_uuid_lower(blk.get('proposal_ref'), path=f'{b_path}.proposal_ref')
            _assert_uuid_lower(blk.get('journey_ref'), path=f'{b_path}.journey_ref')
            _assert_uuid_lower(blk.get('read_set_ref'), path=f'{b_path}.read_set_ref')
            exp_dt = _parse_rfc3339_datetime(blk.get('expires_at'), path=f'{b_path}.expires_at')
            if not allow_natural_expiry and exp_dt <= now_utc:
                raise AnswerBlockV2ValidationError(
                    'expired_block', 'trip_diff_card expires_at must be in the future', path=f'{b_path}.expires_at'
                )

        elif kind == 'tool_action_strip':
            entries = blk.get('entries')
            if isinstance(entries, list):
                for e_idx, entry in enumerate(entries):
                    e_path = f'{b_path}.entries[{e_idx}]'
                    if not isinstance(entry, Mapping):
                        continue
                    tool_id = entry.get('tool')
                    if not isinstance(tool_id, str) or tool_id not in REGISTERED_TOOLS_SET:
                        raise AnswerBlockV2ValidationError(
                            'unregistered_tool',
                            f'tool {tool_id!r} is not in the 22 registered tools',
                            path=f'{e_path}.tool',
                        )
                    if authorized_tools is not None and tool_id not in authorized_tools:
                        raise AnswerBlockV2ValidationError(
                            'tool_unauthorized',
                            f'tool {tool_id!r} is not authorized in the active tool matrix',
                            path=f'{e_path}.tool',
                        )
                    pref = entry.get('parameters_ref')
                    if pref is not None:
                        _assert_uuid_lower(pref, path=f'{e_path}.parameters_ref')

        elif kind == 'inline_widget':
            _assert_uuid_lower(blk.get('snapshot_ref'), path=f'{b_path}.snapshot_ref')
            obs_dt = _parse_rfc3339_datetime(blk.get('observed_at'), path=f'{b_path}.observed_at')
            exp_dt = _parse_rfc3339_datetime(blk.get('expires_at'), path=f'{b_path}.expires_at')
            if allow_natural_expiry:
                if exp_dt <= obs_dt:
                    raise AnswerBlockV2ValidationError(
                        'invalid_time_window',
                        'inline_widget expires_at must be strictly after observed_at',
                        path=f'{b_path}.expires_at',
                    )
            else:
                if exp_dt <= now_utc:
                    raise AnswerBlockV2ValidationError(
                        'expired_widget',
                        'inline_widget expires_at is expired at evaluation time',
                        path=f'{b_path}.expires_at',
                    )
                if exp_dt <= obs_dt:
                    raise AnswerBlockV2ValidationError(
                        'invalid_time_window',
                        'inline_widget expires_at must be strictly after observed_at',
                        path=f'{b_path}.expires_at',
                    )

        elif kind == 'verified_link_card':
            _assert_uuid_lower(blk.get('evidence_ref'), path=f'{b_path}.evidence_ref')
            _assert_uuid_lower(blk.get('target_ref'), path=f'{b_path}.target_ref')
            _assert_uuid_lower(blk.get('policy_ref'), path=f'{b_path}.policy_ref')
            _assert_safe_string(blk.get('label'), max_len=96, path=f'{b_path}.label')
            exp_dt = _parse_rfc3339_datetime(blk.get('expires_at'), path=f'{b_path}.expires_at')
            if not allow_natural_expiry and exp_dt <= now_utc:
                raise AnswerBlockV2ValidationError(
                    'expired_block',
                    'verified_link_card expires_at must be in the future',
                    path=f'{b_path}.expires_at',
                )

        elif kind == 'commerce_action_card':
            _assert_uuid_lower(blk.get('offer_ref'), path=f'{b_path}.offer_ref')
            target_ref = _assert_uuid_lower(blk.get('target_ref'), path=f'{b_path}.target_ref')
            _assert_uuid_lower(blk.get('cancellation_ref'), path=f'{b_path}.cancellation_ref')
            _assert_uuid_lower(blk.get('policy_ref'), path=f'{b_path}.policy_ref')
            seller = _assert_safe_string(blk.get('seller'), max_len=96, path=f'{b_path}.seller')
            mor = _assert_safe_string(blk.get('mor'), max_len=96, path=f'{b_path}.mor')
            exp_dt = _parse_rfc3339_datetime(blk.get('expires_at'), path=f'{b_path}.expires_at')
            # ADR-0018 R11: 10 official-exclusive attractions strictly forbid commerce_action_card
            # even when expired (cannot bypass R11 via expiry degradation!).
            meta = (commerce_target_metadata or {}).get(target_ref) or {}
            exclusive_id = official_guard.match_official_exclusive_id(
                target_ref=target_ref,
                place_ref=meta.get('place_ref'),
                venue_id=meta.get('venue_id'),
                place_id=meta.get('place_id'),
                venue_name=meta.get('venue_name'),
                seller=seller,
                destination_url=meta.get('destination_url'),
            )
            if exclusive_id is None:
                exclusive_id = official_guard.match_official_exclusive_id(seller=mor)
            if exclusive_id is not None:
                raise OfficialExclusiveCommerceForbiddenError(exclusive_id, path=b_path)
            if not allow_natural_expiry and exp_dt <= now_utc:
                raise AnswerBlockV2ValidationError(
                    'expired_commerce_offer',
                    'commerce_action_card expires_at is expired; stale quotes must never be emitted',
                    path=f'{b_path}.expires_at',
                )


# Closed allowed-key tables matching `contracts/ui/AnswerBlock-v2.schema.json` 1:1 so
# `oneOf` failures on array bounds / `uniqueItems` are NEVER misclassified as `additional_property`.
_ROOT_ALLOWED_KEYS: frozenset[str] = frozenset({
    'schema', 'batch_id', 'view_ref', 'revision', 'risk', 'release', 'blocks', 'projection_id', 'authority_ref',
})
_SLOT_ALLOWED_KEYS: frozenset[str] = frozenset({'list_id', 'ordinal', 'item_ref'})
_MEDIA_ALLOWED_KEYS: frozenset[str] = frozenset({'credit_ref', 'label', 'asset_ref'})
_PLACE_ALLOWED_KEYS: frozenset[str] = frozenset({'slot', 'place_ref', 'name', 'area_label', 'media', 'actions'})
_TOOL_ENTRY_ALLOWED_KEYS: frozenset[str] = frozenset({'tool', 'parameters_ref'})
_DAY_ALLOWED_KEYS: frozenset[str] = frozenset({'day', 'segments'})
_SEGMENT_ALLOWED_KEYS: frozenset[str] = frozenset({'leg_ref', 'city_key', 'city_label', 'stops', 'purpose'})
_RUN_ALLOWED_KEYS_BY_TYPE: Mapping[str, frozenset[str]] = {
    'text': frozenset({'type', 'text'}),
    'entity': frozenset({'type', 'label', 'slot'}),
    'cite': frozenset({'type', 'label', 'evidence_ref'}),
}
_BLOCK_ALLOWED_KEYS_BY_KIND: Mapping[str, frozenset[str]] = {
    'prose': frozenset({'kind', 'block_id', 'runs'}),
    'place_card': frozenset({'kind', 'block_id', 'place'}),
    'place_carousel': frozenset({'kind', 'block_id', 'places'}),
    'trip_draft_card': frozenset({
        'kind', 'block_id', 'draft_ref', 'plan_revision', 'days', 'action', 'day_count', 'verified_plan_ref', 'transfer_refs',
    }),
    'trip_diff_card': frozenset({
        'kind', 'block_id', 'proposal_ref', 'expires_at', 'change_count', 'action', 'journey_ref', 'read_set_ref', 'diff_version',
    }),
    'tool_action_strip': frozenset({'kind', 'block_id', 'entries'}),
    'inline_widget': frozenset({'kind', 'block_id', 'widget', 'snapshot_ref', 'observed_at', 'expires_at'}),
    'verified_link_card': frozenset({
        'kind', 'block_id', 'evidence_ref', 'target_ref', 'scope', 'label', 'expires_at', 'action', 'policy_ref',
    }),
    'commerce_action_card': frozenset({
        'kind', 'block_id', 'category', 'offer_ref', 'target_ref', 'partner', 'seller', 'mor',
        'cancellation_ref', 'suitability', 'expires_at', 'action', 'policy_ref',
    }),
}


def _check_extra_keys(obj: Mapping[str, Any], allowed: frozenset[str], path: str) -> tuple[str, str] | None:
    extra = sorted(k for k in obj.keys() if k not in allowed)
    if extra:
        return path, f"Additional properties are not allowed ({', '.join(repr(k) for k in extra)} unexpected)"
    return None


def _find_place_additional_property(place: Any, path: str) -> tuple[str, str] | None:
    if not isinstance(place, Mapping):
        return None
    err = _check_extra_keys(place, _PLACE_ALLOWED_KEYS, path)
    if err is not None:
        return err
    slot = place.get('slot')
    if isinstance(slot, Mapping):
        err = _check_extra_keys(slot, _SLOT_ALLOWED_KEYS, f'{path}.slot')
        if err is not None:
            return err
    media = place.get('media')
    if isinstance(media, list):
        for m_idx, item in enumerate(media):
            if isinstance(item, Mapping):
                err = _check_extra_keys(item, _MEDIA_ALLOWED_KEYS, f'{path}.media[{m_idx}]')
                if err is not None:
                    return err
    return None


def _find_additional_property_violation(batch: Mapping[str, Any]) -> tuple[str, str] | None:
    """Precisely detect `additionalProperties: false` violations on matched discriminated objects."""
    err = _check_extra_keys(batch, _ROOT_ALLOWED_KEYS, '$')
    if err is not None:
        return err
    blocks = batch.get('blocks')
    if not isinstance(blocks, list):
        return None
    for idx, blk in enumerate(blocks):
        if not isinstance(blk, Mapping):
            continue
        b_path = f'$.blocks[{idx}]'
        kind = blk.get('kind')
        allowed_block_keys = _BLOCK_ALLOWED_KEYS_BY_KIND.get(kind) if isinstance(kind, str) else None
        if allowed_block_keys is None:
            continue
        err = _check_extra_keys(blk, allowed_block_keys, b_path)
        if err is not None:
            return err
        if kind == 'prose':
            runs = blk.get('runs')
            if isinstance(runs, list):
                for r_idx, run in enumerate(runs):
                    if not isinstance(run, Mapping):
                        continue
                    r_path = f'{b_path}.runs[{r_idx}]'
                    rtype = run.get('type')
                    allowed_run_keys = _RUN_ALLOWED_KEYS_BY_TYPE.get(rtype) if isinstance(rtype, str) else None
                    if allowed_run_keys is not None:
                        err = _check_extra_keys(run, allowed_run_keys, r_path)
                        if err is not None:
                            return err
                    if rtype == 'entity' and isinstance(run.get('slot'), Mapping):
                        err = _check_extra_keys(run['slot'], _SLOT_ALLOWED_KEYS, f'{r_path}.slot')
                        if err is not None:
                            return err
        elif kind == 'place_card':
            err = _find_place_additional_property(blk.get('place'), f'{b_path}.place')
            if err is not None:
                return err
        elif kind == 'place_carousel':
            places = blk.get('places')
            if isinstance(places, list):
                for p_idx, place in enumerate(places):
                    err = _find_place_additional_property(place, f'{b_path}.places[{p_idx}]')
                    if err is not None:
                        return err
        elif kind == 'trip_draft_card':
            days = blk.get('days')
            if isinstance(days, list):
                for d_idx, day_obj in enumerate(days):
                    if not isinstance(day_obj, Mapping):
                        continue
                    d_path = f'{b_path}.days[{d_idx}]'
                    err = _check_extra_keys(day_obj, _DAY_ALLOWED_KEYS, d_path)
                    if err is not None:
                        return err
                    segments = day_obj.get('segments')
                    if isinstance(segments, list):
                        for s_idx, seg in enumerate(segments):
                            if not isinstance(seg, Mapping):
                                continue
                            s_path = f'{d_path}.segments[{s_idx}]'
                            err = _check_extra_keys(seg, _SEGMENT_ALLOWED_KEYS, s_path)
                            if err is not None:
                                return err
                            stops = seg.get('stops')
                            if isinstance(stops, list):
                                for st_idx, st in enumerate(stops):
                                    if isinstance(st, Mapping):
                                        err = _check_extra_keys(st, _SLOT_ALLOWED_KEYS, f'{s_path}.stops[{st_idx}]')
                                        if err is not None:
                                            return err
        elif kind == 'tool_action_strip':
            entries = blk.get('entries')
            if isinstance(entries, list):
                for e_idx, entry in enumerate(entries):
                    if isinstance(entry, Mapping):
                        err = _check_extra_keys(entry, _TOOL_ENTRY_ALLOWED_KEYS, f'{b_path}.entries[{e_idx}]')
                        if err is not None:
                            return err
    return None


def _validate_answer_block_v2_batch_internal(
    batch: Mapping[str, Any],
    *,
    now_utc: datetime,
    authorized_tools: frozenset[str] | None,
    official_guard: OfficialExclusiveAnswerBlockGuard,
    commerce_target_metadata: Mapping[str, Mapping[str, str]] | None,
    allow_natural_expiry: bool,
) -> dict[str, Any]:
    # 1. Payload byte size check (migration 0083 budget: 262_144 UTF-8 bytes).
    try:
        serialized = json.dumps(batch, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    except (TypeError, ValueError) as exc:
        raise AnswerBlockV2ValidationError('schema_violation', f'non-serializable batch: {exc}') from exc
    if len(serialized) > MAX_ANSWER_BLOCK_V2_BYTES:
        raise AnswerBlockV2ValidationError(
            'payload_too_large',
            f'AnswerBlock.v2 payload exceeds {MAX_ANSWER_BLOCK_V2_BYTES} UTF-8 bytes ({len(serialized)})',
        )

    # 2. Canonical semantic & security pre-checks (yields deterministic rejection codes).
    _precheck_canonical_semantics(
        batch,
        now_utc=now_utc,
        authorized_tools=authorized_tools,
        official_guard=official_guard,
        commerce_target_metadata=commerce_target_metadata,
        allow_natural_expiry=allow_natural_expiry,
    )

    # 3. Exact discriminated additional-property check (prevents sibling oneOf misclassification).
    extra_violation = _find_additional_property_violation(batch)
    if extra_violation is not None:
        err_path, err_msg = extra_violation
        raise AnswerBlockV2ValidationError('additional_property', err_msg, path=err_path)

    # 4. Authoritative Draft 2020-12 closed JSON Schema validation (`additionalProperties: false`).
    validator = get_answer_block_v2_validator()
    errors = sorted(validator.iter_errors(batch), key=lambda e: list(e.absolute_path))
    if errors:
        first = errors[0]
        err_path = '$' + ''.join(f'[{p}]' if isinstance(p, int) else f'.{p}' for p in first.absolute_path)
        raise AnswerBlockV2ValidationError('schema_violation', first.message, path=err_path)

    return deepcopy(dict(batch))


def validate_answer_block_v2_batch(
    batch: Mapping[str, Any],
    *,
    now: datetime | None = None,
    authorized_tools: Iterable[str] | None = None,
    official_guard: OfficialExclusiveAnswerBlockGuard | None = None,
    commerce_target_metadata: Mapping[str, Mapping[str, str]] | None = None,
) -> dict[str, Any]:
    """Validate an outbound `AnswerBlock.v2` batch against the locked closed Schema + semantic rules.

    Raises `AnswerBlockV2ValidationError` on ANY structural, semantic, expiry, tool-auth, or R11
    official-exclusive violation. Returns a defensive deep copy on success.
    """
    now_utc = _normalize_now(now)
    auth_tools = None if authorized_tools is None else frozenset(authorized_tools)
    guard = official_guard if official_guard is not None else get_default_official_exclusive_guard()
    return _validate_answer_block_v2_batch_internal(
        batch,
        now_utc=now_utc,
        authorized_tools=auth_tools,
        official_guard=guard,
        commerce_target_metadata=commerce_target_metadata,
        allow_natural_expiry=False,
    )


# ---------------------------------------------------------------------------
# Expired Offer & Widget Automatic Degradation
# ---------------------------------------------------------------------------


def _canonical_ab2_locale(locale: str) -> str:
    from ..i18n_locales import SUPPORTED_LOCALES, normalize_locale
    return normalize_locale(locale, enabled=SUPPORTED_LOCALES)


def _ru_plural_changes(count: int) -> str:
    mod10 = count % 10
    mod100 = count % 100
    if mod10 == 1 and mod100 != 11:
        return f'{count} изменение'
    if 2 <= mod10 <= 4 and not (12 <= mod100 <= 14):
        return f'{count} изменения'
    return f'{count} изменений'


_EXPIRY_COMMERCE_I18N: dict[str, str] = {
    'zh': '该合作报价已过期，暂不展示旧价格，请重新获取最新报价。',
    'en': 'This partner quote has expired. Outdated prices are hidden; request a fresh quote.',
    'fr': 'Ce tarif partenaire a expiré. Les anciens prix sont masqués ; demandez un nouveau devis.',
    'ja': 'この提携料金は期限切れのため旧価格を非表示にしています。最新料金を再取得してください。',
    'ru': 'Это предложение партнёра устарело. Старые цены скрыты; запросите актуальный расчёт.',
    'es': 'Esta oferta de socio ha caducado. Los precios antiguos están ocultos; solicita un nuevo precio.',
    'ko': '이 제휴 견적은 만료되어 이전 가격을 숨겼어요. 최신 견적을 다시 확인해 주세요.',
    'de': 'Dieses Partnerangebot ist abgelaufen. Veraltete Preise werden ausgeblendet; bitte neues Angebot anfordern.',
}

_EXPIRY_OFFICIAL_LINK_I18N: dict[str, str] = {
    'zh': '{prefix}该官方渠道核验快照已过期，请直接通过官方渠道核对最新预约与开放信息（本景点仅支持官方渠道，不提供第三方代理链接）。',
    'en': '{prefix}This verified official-channel snapshot has expired. Please check the official channel directly for current booking and opening details (official channel only; no third-party resale links).',
    'fr': '{prefix}Cet instantané vérifié du canal officiel a expiré. Consultez directement le canal officiel pour les réservations et horaires actuels (canal officiel uniquement ; aucun lien de revente tiers).',
    'ja': '{prefix}この公式チャネル確認スナップショットは期限切れです。最新の予約・開館情報は公式チャネルで直接ご確認ください（公式限定・第三者代理リンクなし）。',
    'ru': '{prefix}Этот проверенный снимок официального канала устарел. Проверьте актуальные правила бронирования и часы работы напрямую на официальном канале (только официальный канал, без посредников).',
    'es': '{prefix}Esta instantánea verificada del canal oficial ha caducado. Comprueba directamente en el canal oficial las reservas y horarios actuales (solo canal oficial; sin enlaces de reventa).',
    'ko': '{prefix}이 공식 채널 확인 정보는 만료되었어요. 최신 예약 및 운영 정보는 공식 채널에서 직접 확인해 주세요(공식 채널 전용·제3자 대행 링크 없음).',
    'de': '{prefix}Diese geprüfte Momentaufnahme des offiziellen Kanals ist abgelaufen. Bitte prüfen Sie aktuelle Buchungs- und Öffnungszeiten direkt über den offiziellen Kanal (nur offizieller Kanal; keine Drittanbieter-Links).',
}

_EXPIRY_SOURCE_LINK_I18N: dict[str, str] = {
    'zh': '{prefix}该核验来源链接已过期，请重新查询以获取最新官方来源信息。',
    'en': '{prefix}This verified source link has expired. Refresh or ask again to view the latest verified source.',
    'fr': '{prefix}Ce lien de source vérifiée a expiré. Actualisez ou redemandez pour voir la dernière source vérifiée.',
    'ja': '{prefix}この確認済み出典リンクは期限切れです。更新するか再度質問して最新の出典をご確認ください。',
    'ru': '{prefix}Эта проверенная ссылка на источник устарела. Обновите или спросите снова, чтобы получить актуальный источник.',
    'es': '{prefix}Este enlace de fuente verificada ha caducado. Actualiza o pregunta de nuevo para ver la fuente más reciente.',
    'ko': '{prefix}이 확인된 출처 링크는 만료되었어요. 새로고침하거나 다시 질문해 최신 출처를 확인해 주세요.',
    'de': '{prefix}Dieser geprüfte Quellenlink ist abgelaufen. Aktualisieren Sie die Ansicht oder fragen Sie erneut nach der neuesten Quelle.',
}

_EXPIRY_LIVE_CARD_I18N: dict[str, str] = {
    'zh': '该实时卡片数据已过期，请刷新获取最新信息。',
    'en': 'This live card has expired. Refresh to view current information.',
    'fr': 'Cette carte en direct a expiré. Actualisez pour voir les informations à jour.',
    'ja': 'このリアルタイムカードの情報は期限切れです。更新して最新情報をご確認ください。',
    'ru': 'Срок действия этой карточки истёк. Обновите, чтобы увидеть актуальные данные.',
    'es': 'Esta tarjeta en vivo ha caducado. Actualiza para ver la información vigente.',
    'ko': '이 실시간 카드 정보가 만료되었어요. 새로고침해서 최신 정보를 확인해 주세요.',
    'de': 'Diese Live-Karte ist abgelaufen. Aktualisieren Sie, um aktuelle Angaben zu sehen.',
}

_OFFICIAL_CHANNEL_SUFFIX_I18N: dict[str, str] = {
    'zh': '{name}官方渠道',
    'en': '{name} Official Channel',
    'fr': '{name} — Canal officiel',
    'ja': '{name} 公式チャネル',
    'ru': '{name} — Официальный канал',
    'es': '{name} — Canal oficial',
    'ko': '{name} 공식 채널',
    'de': '{name} — Offizieller Kanal',
}


def _expiry_trip_diff_text(lang: str, count: int | None) -> str:
    if lang == 'zh':
        detail = f'（{count} 项变更）' if count is not None else ''
        return f'该行程调整方案{detail}已过期，原行程保持不变，请重新发起确认以生成最新方案。'
    if lang == 'fr':
        if count is not None:
            noun = 'modification' if count <= 1 else 'modifications'
            return f'Cette proposition de modification du voyage ({count} {noun}) a expiré. Votre itinéraire reste inchangé ; demandez à nouveau pour générer une nouvelle proposition.'
        return 'Cette proposition de modification du voyage a expiré. Votre itinéraire reste inchangé ; demandez à nouveau pour générer une nouvelle proposition.'
    if lang == 'ja':
        detail = f'（{count}件の変更）' if count is not None else ''
        return f'この旅程変更案{detail}は期限切れです。現在の旅程はそのまま維持されています。再度依頼して最新案を作成してください。'
    if lang == 'ru':
        detail = f' ({_ru_plural_changes(count)})' if count is not None else ''
        return f'Это предложение по изменению маршрута{detail} устарело. Ваш маршрут не изменён; запросите снова, чтобы создать актуальный вариант.'
    if lang == 'es':
        if count is not None:
            noun = 'cambio' if count == 1 else 'cambios'
            return f'Esta propuesta de cambio de viaje ({count} {noun}) ha caducado. Tu itinerario no ha cambiado; vuelve a pedirlo para generar una nueva propuesta.'
        return 'Esta propuesta de cambio de viaje ha caducado. Tu itinerario no ha cambiado; vuelve a pedirlo para generar una nueva propuesta.'
    if lang == 'ko':
        detail = f'({count}개 변경)' if count is not None else ''
        return f'이 일정 변경 제안{detail}은 만료되었어요. 기존 일정은 그대로 유지되니 다시 요청해 새 제안을 받아 주세요.'
    if lang == 'de':
        if count is not None:
            noun = 'Änderung' if count == 1 else 'Änderungen'
            return f'Dieser Reiseänderungsvorschlag ({count} {noun}) ist abgelaufen. Ihr Reiseplan bleibt unverändert; fragen Sie erneut für einen aktuellen Vorschlag.'
        return 'Dieser Reiseänderungsvorschlag ist abgelaufen. Ihr Reiseplan bleibt unverändert; fragen Sie erneut für einen aktuellen Vorschlag.'
    if count is not None:
        noun = 'change' if count == 1 else 'changes'
        return (
            f'This trip change proposal ({count} {noun}) has expired. '
            'Your itinerary remains unchanged; ask again to generate a fresh proposal.'
        )
    return (
        'This trip change proposal has expired. '
        'Your itinerary remains unchanged; ask again to generate a fresh proposal.'
    )


def _expiry_notice_text(
    kind: Literal['commerce_action_card', 'inline_widget', 'verified_link_card', 'trip_diff_card'],
    locale: str,
    block: Mapping[str, Any] | None = None,
) -> str:
    lang = _canonical_ab2_locale(locale)
    if kind == 'commerce_action_card':
        return _EXPIRY_COMMERCE_I18N.get(lang, _EXPIRY_COMMERCE_I18N['en'])
    if kind == 'verified_link_card':
        label = str((block or {}).get('label') or '').strip()
        scope = str((block or {}).get('scope') or '')
        # Never join label with ASCII ':' (e.g. "Beijing Hotel:" creates "tel:" and triggers RAW_URL_RE!).
        prefix = f'{label}：' if (lang in ('zh', 'ja') and label) else (f'{label} — ' if label else '')
        if scope == 'official_only':
            tpl = _EXPIRY_OFFICIAL_LINK_I18N.get(lang, _EXPIRY_OFFICIAL_LINK_I18N['en'])
            return tpl.format(prefix=prefix)
        tpl = _EXPIRY_SOURCE_LINK_I18N.get(lang, _EXPIRY_SOURCE_LINK_I18N['en'])
        return tpl.format(prefix=prefix)
    if kind == 'trip_diff_card':
        change_count = (block or {}).get('change_count')
        count = change_count if type(change_count) is int and change_count >= 1 else None
        return _expiry_trip_diff_text(lang, count)
    return _EXPIRY_LIVE_CARD_I18N.get(lang, _EXPIRY_LIVE_CARD_I18N['en'])


_EXPIRING_BLOCK_KINDS: frozenset[str] = frozenset({
    'commerce_action_card',
    'inline_widget',
    'verified_link_card',
    'trip_diff_card',
})


def degrade_expired_answer_blocks(
    batch: Mapping[str, Any],
    *,
    now: datetime | None = None,
    locale: str = 'zh',
    authorized_tools: Iterable[str] | None = None,
    official_guard: OfficialExclusiveAnswerBlockGuard | None = None,
    commerce_target_metadata: Mapping[str, Mapping[str, str]] | None = None,
) -> tuple[dict[str, Any], tuple[str, ...]]:
    """Replace naturally expired `commerce_action_card` / `inline_widget` / `verified_link_card` /
    `trip_diff_card` blocks with explicit expiry prose while preserving all non-expired sibling blocks.

    SECURITY INVARIANT (P0-1): ALWAYS runs full closed schema, release/risk (`progressive_write_action`),
    UUID, BiDi/HTML/`raw_url`, `duplicate_block_id`, slot/day, strict RFC3339, `expires_at > observed_at`,
    22-tool authorization, and R11 official-exclusive validation on the ORIGINAL batch BEFORE degrading
    any naturally expired (`expires_at <= now`) block. Malformed timestamps, inverted time windows,
    or any security/schema violation are ALWAYS rejected fail-closed.
    """
    now_utc = _normalize_now(now)
    auth_tools = None if authorized_tools is None else frozenset(authorized_tools)
    guard = official_guard if official_guard is not None else get_default_official_exclusive_guard()

    # Step 1: Full closed validation on the ORIGINAL batch (only natural `expires_at <= now` permitted).
    validated_original = _validate_answer_block_v2_batch_internal(
        batch,
        now_utc=now_utc,
        authorized_tools=auth_tools,
        official_guard=guard,
        commerce_target_metadata=commerce_target_metadata,
        allow_natural_expiry=True,
    )

    # Step 2: Degrade ONLY naturally expired time-bounded blocks (preserving readable subject & official authority).
    blocks = validated_original['blocks']
    degraded_ids: list[str] = []
    new_blocks: list[dict[str, Any]] = []
    existing_ids = {str(b['block_id']) for b in blocks}
    for idx, blk in enumerate(blocks):
        kind = blk['kind']
        if kind in _EXPIRING_BLOCK_KINDS:
            exp_dt = _parse_rfc3339_datetime(blk['expires_at'], path=f'$.blocks[{idx}].expires_at')
            if exp_dt <= now_utc:
                orig_id = str(blk['block_id'])
                degraded_ids.append(orig_id)
                replacement_id = str(uuid5(DEGRADED_BLOCK_NAMESPACE, f'expired:{orig_id}:{idx}'))
                while replacement_id in existing_ids:
                    replacement_id = str(uuid5(DEGRADED_BLOCK_NAMESPACE, f'expired:{replacement_id}'))
                existing_ids.add(replacement_id)
                new_blocks.append({
                    'kind': 'prose',
                    'block_id': replacement_id,
                    'runs': [
                        {
                            'type': 'text',
                            'text': _expiry_notice_text(kind, locale, block=blk),
                        }
                    ],
                })
                continue
        new_blocks.append(dict(blk))

    if not degraded_ids:
        return validated_original, ()

    # Step 3: Re-validate the degraded batch strictly (allow_natural_expiry=False).
    validated_original['blocks'] = new_blocks
    validated_final = _validate_answer_block_v2_batch_internal(
        validated_original,
        now_utc=now_utc,
        authorized_tools=auth_tools,
        official_guard=guard,
        commerce_target_metadata=commerce_target_metadata,
        allow_natural_expiry=False,
    )
    return validated_final, tuple(degraded_ids)


# ---------------------------------------------------------------------------
# Typed Outbound Block & Batch Constructors
# ---------------------------------------------------------------------------


def build_slot(*, list_id: str, ordinal: int, item_ref: str) -> dict[str, Any]:
    return {
        'list_id': list_id,
        'ordinal': ordinal,
        'item_ref': item_ref,
    }


def build_prose_block(*, block_id: str, runs: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return {
        'kind': 'prose',
        'block_id': block_id,
        'runs': [dict(r) for r in runs],
    }


def build_place_object(
    *,
    place_id: str,
    name: str,
    area_label: str,
    slot: Mapping[str, Any],
    actions: Sequence[str] = ('focus', 'navigate'),
    thumb_registry: PlaceThumbRegistry | None = None,
    media: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    if media is not None:
        resolved_media = [dict(m) for m in media]
    else:
        registry = thumb_registry if thumb_registry is not None else get_default_place_thumb_registry()
        resolved_media = registry.media_for_place_id(place_id)
    return {
        'slot': dict(slot),
        'place_ref': place_ref_for_id(place_id),
        'name': name,
        'area_label': area_label,
        'media': resolved_media,
        'actions': list(actions),
    }


def build_place_card_block(
    *,
    block_id: str,
    place: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        'kind': 'place_card',
        'block_id': block_id,
        'place': dict(place),
    }


def build_neutral_place_carousel_block(
    *,
    block_id: str,
    list_id: str,
    candidates: Sequence[NeutralPlaceCandidate | Mapping[str, Any]],
    release: Literal['progressive', 'verified_batch'] = 'verified_batch',
    thumb_registry: PlaceThumbRegistry | None = None,
    max_places: int = 6,
) -> dict[str, Any]:
    """Build a neutrally ranked `place_carousel` block (R11 commission-permutation invariant)."""
    ranked = rank_places_neutrally(candidates)[: max(2, min(6, max_places))]
    if len(ranked) < 2:
        raise AnswerBlockV2ValidationError(
            'schema_violation', 'place_carousel requires at least 2 distinct places'
        )
    registry = thumb_registry if thumb_registry is not None else get_default_place_thumb_registry()
    places: list[dict[str, Any]] = []
    for ordinal, cand in enumerate(ranked, start=1):
        allowed_actions = [
            a for a in cand.actions
            if (a in READ_ONLY_PLACE_ACTIONS if release == 'progressive' else a in ALL_PLACE_ACTIONS)
        ]
        # Deduplicate while preserving order, capped at 4.
        deduped_actions = list(dict.fromkeys(allowed_actions))[:4]
        item_ref = str(uuid5(PLACE_REF_NAMESPACE, f'g2c:slot_item:{list_id}:{cand.place_id}'))
        places.append(
            build_place_object(
                place_id=cand.place_id,
                name=cand.name,
                area_label=cand.area_label,
                slot=build_slot(list_id=list_id, ordinal=ordinal, item_ref=item_ref),
                actions=deduped_actions,
                thumb_registry=registry,
            )
        )
    return {
        'kind': 'place_carousel',
        'block_id': block_id,
        'places': places,
    }


def build_trip_draft_card_block(
    *,
    block_id: str,
    draft_ref: str,
    plan_revision: int,
    days: Sequence[Mapping[str, Any]],
    verified_plan_ref: str,
    transfer_refs: Sequence[str] = (),
) -> dict[str, Any]:
    days_list = [dict(d) for d in days]
    return {
        'kind': 'trip_draft_card',
        'block_id': block_id,
        'draft_ref': draft_ref,
        'plan_revision': plan_revision,
        'days': days_list,
        'action': 'review_draft',
        'day_count': len(days_list),
        'verified_plan_ref': verified_plan_ref,
        'transfer_refs': list(transfer_refs),
    }


def build_trip_diff_card_block(
    *,
    block_id: str,
    proposal_ref: str,
    expires_at: str,
    change_count: int,
    journey_ref: str,
    read_set_ref: str,
) -> dict[str, Any]:
    return {
        'kind': 'trip_diff_card',
        'block_id': block_id,
        'proposal_ref': proposal_ref,
        'expires_at': expires_at,
        'change_count': change_count,
        'action': 'review_diff',
        'journey_ref': journey_ref,
        'read_set_ref': read_set_ref,
        'diff_version': 'journey-diff.2',
    }


def build_tool_action_strip_block(
    *,
    block_id: str,
    entries: Sequence[tuple[str, str | None]],
    authorized_tools: Iterable[str] | None = None,
) -> dict[str, Any]:
    auth_set = REGISTERED_TOOLS_SET if authorized_tools is None else (frozenset(authorized_tools) & REGISTERED_TOOLS_SET)
    wire_entries: list[dict[str, Any]] = []
    for tool_id, params_ref in entries:
        if tool_id not in REGISTERED_TOOLS_SET:
            raise AnswerBlockV2ValidationError('unregistered_tool', f'unregistered tool {tool_id!r}')
        if tool_id not in auth_set:
            raise AnswerBlockV2ValidationError('tool_unauthorized', f'unauthorized tool {tool_id!r}')
        wire_entries.append({'tool': tool_id, 'parameters_ref': params_ref})
    return {
        'kind': 'tool_action_strip',
        'block_id': block_id,
        'entries': wire_entries,
    }


def build_inline_widget_block(
    *,
    block_id: str,
    widget: Literal['weather', 'fx', 'route', 'reminder'],
    snapshot_ref: str,
    observed_at: str,
    expires_at: str,
) -> dict[str, Any]:
    return {
        'kind': 'inline_widget',
        'block_id': block_id,
        'widget': widget,
        'snapshot_ref': snapshot_ref,
        'observed_at': observed_at,
        'expires_at': expires_at,
    }


def build_verified_link_card_block(
    *,
    block_id: str,
    evidence_ref: str,
    target_ref: str,
    scope: Literal['official_only', 'source'],
    label: str,
    expires_at: str,
    policy_ref: str,
) -> dict[str, Any]:
    return {
        'kind': 'verified_link_card',
        'block_id': block_id,
        'evidence_ref': evidence_ref,
        'target_ref': target_ref,
        'scope': scope,
        'label': label,
        'expires_at': expires_at,
        'action': 'review_source',
        'policy_ref': policy_ref,
    }


def build_official_only_link_card_for_venue(
    *,
    block_id: str,
    venue_id: str,
    evidence_ref: str,
    policy_ref: str,
    expires_at: str,
    locale: str = 'zh',
    official_guard: OfficialExclusiveAnswerBlockGuard | None = None,
) -> dict[str, Any]:
    """Construct an official-only `verified_link_card` (`scope == "official_only"`) for an exclusive venue."""
    guard = official_guard if official_guard is not None else get_default_official_exclusive_guard()
    venue = guard.gate.match(rule_id=venue_id)
    if venue is None:
        raise AnswerBlockV2ValidationError('schema_violation', f'unknown official-exclusive venue_id {venue_id!r}')
    lang = _canonical_ab2_locale(locale)
    venue_name = venue.name_zh if lang == 'zh' else venue.name_en
    label = _OFFICIAL_CHANNEL_SUFFIX_I18N.get(lang, _OFFICIAL_CHANNEL_SUFFIX_I18N['en']).format(name=venue_name)
    return build_verified_link_card_block(
        block_id=block_id,
        evidence_ref=evidence_ref,
        target_ref=official_venue_target_ref(venue.rule_id),
        scope='official_only',
        label=label[:96],
        expires_at=expires_at,
        policy_ref=policy_ref,
    )


def build_commerce_action_card_block(
    *,
    block_id: str,
    category: Literal['hotel', 'flight', 'pickup', 'connectivity', 'local_service'],
    offer_ref: str,
    target_ref: str,
    seller: str,
    mor: str,
    cancellation_ref: str,
    suitability: Literal['verified', 'unknown'],
    expires_at: str,
    policy_ref: str,
    venue_id: str | None = None,
    place_id: str | None = None,
    venue_name: str | None = None,
    destination_url: str | None = None,
    official_guard: OfficialExclusiveAnswerBlockGuard | None = None,
) -> dict[str, Any]:
    """Build a `commerce_action_card` after hard-asserting ADR-0018 R11 (zero official-exclusive overlap)."""
    guard = official_guard if official_guard is not None else get_default_official_exclusive_guard()
    exclusive_id = guard.match_official_exclusive_id(
        target_ref=target_ref,
        venue_id=venue_id,
        place_id=place_id,
        venue_name=venue_name,
        seller=seller,
        destination_url=destination_url,
    )
    if exclusive_id is None:
        exclusive_id = guard.match_official_exclusive_id(seller=mor)
    if exclusive_id is not None:
        raise OfficialExclusiveCommerceForbiddenError(exclusive_id)
    return {
        'kind': 'commerce_action_card',
        'block_id': block_id,
        'category': category,
        'offer_ref': offer_ref,
        'target_ref': target_ref,
        'partner': True,
        'seller': seller,
        'mor': mor,
        'cancellation_ref': cancellation_ref,
        'suitability': suitability,
        'expires_at': expires_at,
        'action': 'review_partner',
        'policy_ref': policy_ref,
    }


def build_answer_block_v2_batch(
    *,
    batch_id: str,
    view_ref: str,
    revision: int,
    risk: Literal['R0', 'R1', 'R2', 'R3'],
    release: Literal['progressive', 'verified_batch'],
    blocks: Sequence[Mapping[str, Any]],
    projection_id: str,
    authority_ref: str,
    now: datetime | None = None,
    authorized_tools: Iterable[str] | None = None,
    degrade_expired: bool = False,
    locale: str = 'zh',
    official_guard: OfficialExclusiveAnswerBlockGuard | None = None,
    commerce_target_metadata: Mapping[str, Mapping[str, str]] | None = None,
) -> dict[str, Any]:
    """Build and strictly validate an outbound `AnswerBlock.v2` batch."""
    candidate: dict[str, Any] = {
        'schema': ANSWER_BLOCK_V2_SCHEMA_VERSION,
        'batch_id': batch_id,
        'view_ref': view_ref,
        'revision': revision,
        'risk': risk,
        'release': release,
        'blocks': [dict(b) for b in blocks],
        'projection_id': projection_id,
        'authority_ref': authority_ref,
    }
    if degrade_expired:
        validated, _ = degrade_expired_answer_blocks(
            candidate,
            now=now,
            locale=locale,
            authorized_tools=authorized_tools,
            official_guard=official_guard,
            commerce_target_metadata=commerce_target_metadata,
        )
        return validated
    return validate_answer_block_v2_batch(
        candidate,
        now=now,
        authorized_tools=authorized_tools,
        official_guard=official_guard,
        commerce_target_metadata=commerce_target_metadata,
    )


def encode_answer_block_v2_effect(
    batch: Mapping[str, Any],
    *,
    now: datetime | None = None,
    authorized_tools: Iterable[str] | None = None,
) -> str:
    """Validate and serialize an `AnswerBlock.v2` batch as a stored `lio_answer_block_v2:` effect string."""
    validated = validate_answer_block_v2_batch(batch, now=now, authorized_tools=authorized_tools)
    return ANSWER_BLOCK_V2_EFFECT_PREFIX + json.dumps(validated, ensure_ascii=False, separators=(',', ':'))


def _reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise AnswerBlockV2ValidationError(
                'schema_violation',
                f'duplicate JSON object key {key!r} is forbidden',
            )
        obj[key] = value
    return obj


def decode_and_validate_answer_block_v2_json(
    raw_json: str | bytes,
    *,
    now: datetime | None = None,
    locale: str = 'zh',
    degrade_expired: bool = False,
    authorized_tools: Iterable[str] | None = None,
    official_guard: OfficialExclusiveAnswerBlockGuard | None = None,
    commerce_target_metadata: Mapping[str, Mapping[str, str]] | None = None,
) -> dict[str, Any]:
    """Parse raw UTF-8 JSON strictly (rejecting duplicate object keys) and validate `AnswerBlock.v2`."""
    if isinstance(raw_json, bytes):
        raw_bytes = raw_json
        try:
            raw_text = raw_json.decode('utf-8')
        except UnicodeDecodeError as exc:
            raise AnswerBlockV2ValidationError('schema_violation', f'invalid UTF-8 JSON: {exc}') from exc
    elif isinstance(raw_json, str):
        raw_text = raw_json
        raw_bytes = raw_json.encode('utf-8')
    else:
        raise AnswerBlockV2ValidationError('schema_violation', 'raw_json must be str or bytes')

    if len(raw_bytes) > MAX_ANSWER_BLOCK_V2_BYTES:
        raise AnswerBlockV2ValidationError(
            'payload_too_large',
            f'AnswerBlock.v2 payload exceeds {MAX_ANSWER_BLOCK_V2_BYTES} UTF-8 bytes ({len(raw_bytes)})',
        )
    try:
        parsed = json.loads(raw_text, object_pairs_hook=_reject_duplicate_json_keys)
    except AnswerBlockV2ValidationError:
        raise
    except ValueError as exc:
        raise AnswerBlockV2ValidationError('schema_violation', f'malformed JSON: {exc}') from exc

    if not isinstance(parsed, dict):
        raise AnswerBlockV2ValidationError('schema_violation', 'AnswerBlock.v2 root must be a JSON object')

    if degrade_expired:
        validated, _ = degrade_expired_answer_blocks(
            parsed,
            now=now,
            locale=locale,
            authorized_tools=authorized_tools,
            official_guard=official_guard,
            commerce_target_metadata=commerce_target_metadata,
        )
        return validated
    return validate_answer_block_v2_batch(
        parsed,
        now=now,
        authorized_tools=authorized_tools,
        official_guard=official_guard,
        commerce_target_metadata=commerce_target_metadata,
    )


def decode_answer_block_v2_effect(
    effect: str,
    *,
    now: datetime | None = None,
    locale: str = 'zh',
    degrade_expired: bool = True,
    authorized_tools: Iterable[str] | None = None,
) -> dict[str, Any] | None:
    """Decode and strictly re-validate a stored `lio_answer_block_v2:` effect at read time.

    Rejects duplicate JSON keys, malformed JSON, or invalid schema fail-closed; optionally degrades
    naturally expired commerce/widget blocks into explicit localized expiry notices instead of
    dropping the whole row.
    """
    if not isinstance(effect, str) or not effect.startswith(ANSWER_BLOCK_V2_EFFECT_PREFIX):
        return None
    raw_json = effect[len(ANSWER_BLOCK_V2_EFFECT_PREFIX):]
    try:
        return decode_and_validate_answer_block_v2_json(
            raw_json,
            now=now,
            locale=locale,
            degrade_expired=degrade_expired,
            authorized_tools=authorized_tools,
        )
    except AnswerBlockV2ValidationError:
        return None
