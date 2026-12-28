"""Frozen Lio Prompt Prefix Cache Assembly & Drift Guard (B110-1, #I05 §5.3).

Enforces strict 3-layer KV-cache prompt ordering so the leading prefix bytes remain 100%
invariant across turns AND across users (supporting 85%+ provider KV cache hit rates):

  Layer 0 — Global Frozen Static Prefix (byte-identical across ALL users, turns, dates, locales):
    1. Static system rules (`lio_harness.prompt.SYSTEM_PROMPT`, pinned SHA-256)
    2. Canonicalized tool schemas (`sort_keys=True, separators=(',', ':')`, fixed order)
    3. Compact frozen national GB/T 2260 city directory summary (`gbt2260_catalog.v1.json`)

  Layer 1 — Session / Stretch Prefix (stable across turns within a user stretch; invalidated on
    `scope_epoch` bump for erasure):
    - Traveler snapshot + earlier summary (excluding mutable trip edits when `trip_in_dynamic_tail=True`)

  Layer 2 — Dynamic Tail (strictly AFTER the frozen prefix; never enters global prefix hash):
    - Current date/time, dynamic user/turn context, mutable trip snapshot, fact cards, task note.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import hashlib
import json
import re
from typing import Any, Mapping, Sequence

from .lio_harness.prompt import PROMPT_VERSION, SYSTEM_PROMPT
from .lio_harness.tools import TOOLS as HARNESS_TOOLS
from .lio_v4_geo_resolver import get_geo_catalog

PREFIX_CACHE_SCHEMA_VERSION = 'lio-prompt-prefix-cache.1'
TARGET_KV_CACHE_HIT_RATE = 0.85

# Patterns that must NEVER appear in the global frozen static prefix (Layer 0).
_DYNAMIC_LEAK_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('iso_date', re.compile(r'\b20\d{2}-\d{2}-\d{2}\b')),
    ('iso_timestamp', re.compile(r'\b\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})\b')),
    ('today_phrase', re.compile(r'\btoday\s+in\s+china\b|\btoday\s+is\b', re.IGNORECASE)),
    ('scope_id', re.compile(r'\blocal:https?://|m4-synthetic-demo-[a-z0-9]{12}\b', re.IGNORECASE)),
    ('email', re.compile(r'[^\s@<>\"\'(),;:]+@[^\s@<>\"\'(),;:]+\.[A-Za-z]{2,}')),
    ('cn_mobile', re.compile(r'(?<!\d)1[3-9]\d{9}(?!\d)')),
    ('passport_token', re.compile(r'(?<![A-Za-z0-9])[EGDPKSW][0-9]{8}(?![A-Za-z0-9])')),
    ('room_number', re.compile(r'(?i)\broom\s*#?\s*\d{3,4}\b|房号\s*[:：#]?\s*\d{3,4}')),
)


class PromptPrefixDriftError(ValueError):
    """Raised when dynamic or PII material leaks into the frozen static prompt prefix."""


def _canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


@lru_cache(maxsize=2)
def frozen_city_directory_summary(catalog_path: str | None = None) -> str:
    """Build a deterministic, compact, zero-date GB/T 2260 national city directory block."""
    catalog = get_geo_catalog(catalog_path)
    version = str(catalog.get('catalog_version') or 'gbt2260.v1')
    provinces = catalog['provinces']
    cities = catalog['cities']
    major_hubs = sorted(
        (
            f"{entry['adcode']}:{entry['short_zh']}/{entry['names']['en']}"
            for entry in cities.values()
            if isinstance(entry.get('center'), list) and len(entry['center']) == 2
        )
    )
    lines = [
        f'National GB/T 2260 City Directory ({version})',
        f'Coverage: {len(provinces)} provincial divisions, {len(cities)} cities, 8 locales (zh/en/ja/ko/fr/es/ru/de).',
        'Indexed major hubs: ' + '; '.join(major_hubs),
    ]
    return '\n'.join(lines)


def assert_static_prefix_clean(prefix_text: str) -> None:
    """Fail closed if any dynamic date, timestamp, scope/user ID, or PII appears in Layer 0."""
    for label, pattern in _DYNAMIC_LEAK_PATTERNS:
        if pattern.search(prefix_text):
            raise PromptPrefixDriftError(f'dynamic_or_pii_leak_in_static_prefix:{label}')


@dataclass(frozen=True)
class FrozenGlobalPrefix:
    """Immutable Layer-0 prefix identical across ALL users, turns, dates, trips, and locales."""

    schema_version: str
    prompt_version: str
    system_prompt: str
    tools_canonical_json: str
    city_directory_block: str
    canonical_bytes: bytes
    sha256: str

    @property
    def byte_length(self) -> int:
        return len(self.canonical_bytes)


def build_frozen_global_prefix(
    *,
    system_prompt: str = SYSTEM_PROMPT,
    tools: Sequence[Mapping[str, Any]] = HARNESS_TOOLS,
    include_city_directory: bool = True,
) -> FrozenGlobalPrefix:
    """Compile and verify the byte-frozen global static prefix (Layer 0)."""
    tools_json = _canonical_json_bytes(list(tools)).decode('utf-8')
    city_block = frozen_city_directory_summary() if include_city_directory else ''
    payload = {
        'schema_version': PREFIX_CACHE_SCHEMA_VERSION,
        'prompt_version': PROMPT_VERSION,
        'system_prompt': system_prompt,
        'tools_canonical_json': tools_json,
        'city_directory_block': city_block,
    }
    raw = _canonical_json_bytes(payload)
    assert_static_prefix_clean(system_prompt)
    assert_static_prefix_clean(tools_json)
    if city_block:
        assert_static_prefix_clean(city_block)
    digest = hashlib.sha256(raw).hexdigest()
    return FrozenGlobalPrefix(
        schema_version=PREFIX_CACHE_SCHEMA_VERSION,
        prompt_version=PROMPT_VERSION,
        system_prompt=system_prompt,
        tools_canonical_json=tools_json,
        city_directory_block=city_block,
        canonical_bytes=raw,
        sha256=digest,
    )


@dataclass(frozen=True)
class PromptCacheEnvelope:
    """Full 3-layer prompt layout guaranteeing static prefix precedes all dynamic state."""

    global_prefix: FrozenGlobalPrefix
    stretch_prefix_sha256: str
    stretch_prefix_bytes: bytes
    dynamic_tail_bytes: bytes
    wire_bytes: bytes

    @property
    def global_prefix_sha256(self) -> str:
        return self.global_prefix.sha256

    @property
    def stable_prefix_ratio(self) -> float:
        """Share of bytes in the stable leading prefix (Layer 0 + Layer 1) vs full wire payload."""
        total = len(self.wire_bytes)
        if total == 0:
            return 0.0
        stable_len = len(self.global_prefix.canonical_bytes) + len(self.stretch_prefix_bytes)
        return stable_len / total


def build_prompt_cache_envelope(
    *,
    global_prefix: FrozenGlobalPrefix | None = None,
    traveler_snapshot: str = '',
    earlier_summary: str = '',
    history_messages: Sequence[Mapping[str, Any]] = (),
    dynamic_turn_context: str = '',
    mutable_trip_snapshot: str = '',
    task_note: str = '',
    scope_epoch: int | None = None,
) -> PromptCacheEnvelope:
    """Assemble strictly ordered [Layer 0 Static] + [Layer 1 Stretch] + [Layer 2 Dynamic Tail].

    Mutable trip snapshots, dates, and per-turn task notes are ALWAYS placed in Layer 2 so
    edits or date ticks never invalidate Layer 0 (cross-user) or Layer 1 (cross-turn) KV caches.
    """
    prefix = global_prefix if global_prefix is not None else build_frozen_global_prefix()
    stretch_payload: dict[str, Any] = {
        'traveler_snapshot': traveler_snapshot,
        'earlier_summary': earlier_summary,
    }
    if scope_epoch is not None:
        stretch_payload['scope_epoch'] = scope_epoch
    stretch_bytes = _canonical_json_bytes(stretch_payload)
    stretch_sha = hashlib.sha256(prefix.canonical_bytes + b'\n' + stretch_bytes).hexdigest()

    tail_payload = {
        'history': list(history_messages),
        'mutable_trip_snapshot': mutable_trip_snapshot,
        'dynamic_turn_context': dynamic_turn_context,
        'task_note': task_note,
    }
    tail_bytes = _canonical_json_bytes(tail_payload)
    wire_bytes = prefix.canonical_bytes + b'\n' + stretch_bytes + b'\n' + tail_bytes
    return PromptCacheEnvelope(
        global_prefix=prefix,
        stretch_prefix_sha256=stretch_sha,
        stretch_prefix_bytes=stretch_bytes,
        dynamic_tail_bytes=tail_bytes,
        wire_bytes=wire_bytes,
    )


@dataclass(frozen=True)
class KvCacheHitSummary:
    calls: int
    total_prompt_tokens: int
    total_cache_hit_tokens: int
    hit_rate: float
    meets_target: bool


def summarize_kv_cache_hits(
    usages: Sequence[Mapping[str, int | None]],
    *,
    target_rate: float = TARGET_KV_CACHE_HIT_RATE,
) -> KvCacheHitSummary:
    """Aggregate provider token usage records to evaluate KV-cache hit rate against >=85% target."""
    prompt_total = 0
    hit_total = 0
    counted = 0
    for item in usages:
        pt = item.get('prompt_tokens')
        ht = item.get('cache_hit_tokens')
        if type(pt) is int and pt > 0 and type(ht) is int and 0 <= ht <= pt:
            prompt_total += pt
            hit_total += ht
            counted += 1
    rate = (hit_total / prompt_total) if prompt_total > 0 else 0.0
    return KvCacheHitSummary(
        calls=counted,
        total_prompt_tokens=prompt_total,
        total_cache_hit_tokens=hit_total,
        hit_rate=rate,
        meets_target=counted > 0 and rate >= target_rate,
    )
