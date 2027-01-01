"""Four-layer integer micro-USD cost guard, per-user quotas & latency SLO tracker for Voice Lens 2.0.

Build 114-C (#2969) budget & SLO architecture:
  - Uses exact integer micro-USD (1 USD = 1_000_000 micro-USD) via ``public_launch_guard`` stores
    to eliminate floating-point drift.
  - Default daily budgets fail closed to ``0 USD`` (strictly blocking paid cloud calls and
    directing callers to ``$0`` Track 3 on-device fallback unless explicitly configured).
  - L2 Per-User Quotas:
      * Free tier: 300s/day voice, 15/day Live Lens cloud calls (<= 8 image VLM calls).
      * Paid / Trip Pass tier: 2,700s/day voice, 80/day Live Lens cloud calls (<= 40 image VLM).
      * Concurrency cap: 1 active realtime WS stream per account scope.
      * Sliding-window RPM: ticket <= 10/min, Live Lens <= 6/min.
  - L3 Per-Session & Track-2 Sublimit:
      * Single WS session cap: 60,000 micro-USD ($0.06).
      * Track 2 (Gemini Live) daily sublimit: <= 25% of daily voice budget or
        ``CJ_GEMINI_LIVE_DAILY_SUBLIMIT_USD`` (whichever is tighter), max 180s continuous.
  - L4 Global Daily Budget Circuit Breaker:
      * >= 80% warn line: disables Track 2 (Gemini) and switches Track 1 to text-only + device TTS
        (~$0.0018/min) while emitting an ops warning callback.
      * >= 100% tripped line: pauses all cloud voice/lens calls (503 / WS 4008) with automatic
        ``track3_on_device`` fallback ($0 overflow).
  - Bounded rolling P50/P95 Latency SLO tracker across all 10 spec domains (zero PII).
"""
from __future__ import annotations

from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, ROUND_CEILING
import math
import os
from pathlib import Path
import sqlite3
import threading
import time
from types import MappingProxyType
from typing import Any, Callable, Iterator, Literal, Mapping, Protocol, runtime_checkable

from .public_launch_guard import (
    CostLedgerStore,
    DailyQuotaStore,
    InMemoryCostLedgerStore,
    InMemoryDailyQuotaStore,
    InMemorySlidingWindowStore,
    MINUTE_SECONDS,
    SlidingWindowStore,
    USD_TO_MICRO_USD,
    hash_identifier,
    usd_to_micro_usd,
)
from .voice_lens_config import (
    GEMINI_LIVE_BIDI_MODEL,
    GEMINI_LIVE_CONTINUOUS_MODEL,
    SWITCH_GEMINI_LIVE_DAILY_SUBLIMIT_USD,
    SWITCH_LENS_DAILY_BUDGET_USD,
    SWITCH_VOICE_DAILY_BUDGET_USD,
)

UserTier = Literal['free', 'paid']

# Spec §4.1 exact defaults
FREE_VOICE_DAILY_SECONDS = 300
PAID_VOICE_DAILY_SECONDS = 2_700
FREE_LENS_DAILY_CLOUD_CALLS = 15
FREE_LENS_DAILY_IMAGE_CALLS = 8
PAID_LENS_DAILY_CLOUD_CALLS = 80
PAID_LENS_DAILY_IMAGE_CALLS = 40

TICKET_RPM_LIMIT = 10
LENS_RPM_LIMIT = 6
MAX_CONCURRENT_WS_PER_SCOPE = 1
PER_SESSION_CAP_MICRO_USD = 60_000  # $0.06
DEFAULT_WARN_RATIO = Decimal('0.8')
TRACK2_MAX_BUDGET_SHARE = Decimal('0.25')

# Exact integer pricing rates (Singapore international Qwen Omni Realtime, USD per 1M tokens -> micro-USD per 1M)
# Audio in: $0.93/1M -> 930_000 micro-USD / 1M tokens
# Text in:  $0.23/1M -> 230_000 micro-USD / 1M tokens
# Audio out: $1.87/1M -> 1_870_000 micro-USD / 1M tokens
# Text out:  $0.70/1M -> 700_000 micro-USD / 1M tokens
QWEN_SG_AUDIO_IN_MICRO_PER_1M = 930_000
QWEN_SG_TEXT_IN_MICRO_PER_1M = 230_000
QWEN_SG_AUDIO_OUT_MICRO_PER_1M = 1_870_000
QWEN_SG_TEXT_OUT_MICRO_PER_1M = 700_000

# Fallback per-second conservative upper bounds when upstream omits usage frames
TRACK1_FALLBACK_MICRO_USD_PER_SECOND = 100       # $0.0060 / min
TRACK1_TEXT_ONLY_MICRO_USD_PER_SECOND = 30       # $0.0018 / min
TRACK2_BIDI_MICRO_USD_PER_SECOND = 384           # ~$0.0230 / min (gemini-live-1)
TRACK2_TRANSLATE_MICRO_USD_PER_SECOND = 634      # ~$0.0380 / min (gemini-4-live-translate conservative upper bound)

# Build 115 / Plan C Wave 2 (RT-29) Dual-Region Realtime Voice Pricing Table
# Official published rates keyed by CJ_DASHSCOPE_REGION:
#   - Default production region: 'cn-beijing' (Alibaba Cloud Model Studio Beijing domestic)
#       Text-in:  ¥1.50 / 1M tokens  (1_500_000 micro-CNY / 1M)
#       Audio-in: ¥6.00 / 1M tokens  (6_000_000 micro-CNY / 1M)
#       Text-out: ¥4.50 / 1M tokens  (4_500_000 micro-CNY / 1M)
#       Audio-out: ¥12.00 / 1M tokens (12_000_000 micro-CNY / 1M)
#       Conservative per-second cap (~¥0.02-¥0.06/min): 1_000 micro-CNY/s active (¥0.06/min),
#       500 micro-CNY/s standby (¥0.03/min) -> 143 / 72 micro-USD/s (@ ~7.0 CNY/USD).
#   - Overseas international region: 'ap-southeast-1' (Alibaba Cloud Singapore International)
#       Official published rate: 650 micro-USD/s active ($0.0390/min), 325 micro-USD/s standby ($0.0195/min).
#       Fixes RT-29 -8.33% undercount from legacy 600/300 constants!
SWITCH_DASHSCOPE_REGION = 'CJ_DASHSCOPE_REGION'
VoicePricingRegion = Literal['cn-beijing', 'ap-southeast-1']
DEFAULT_VOICE_PRICING_REGION: VoicePricingRegion = 'cn-beijing'

QWEN_CN_TEXT_IN_MICRO_CNY_PER_1M = 1_500_000      # ¥1.50 / 1M
QWEN_CN_AUDIO_IN_MICRO_CNY_PER_1M = 6_000_000     # ¥6.00 / 1M
QWEN_CN_TEXT_OUT_MICRO_CNY_PER_1M = 4_500_000     # ¥4.50 / 1M
QWEN_CN_AUDIO_OUT_MICRO_CNY_PER_1M = 12_000_000   # ¥12.00 / 1M

QWEN_CN_BEIJING_ACTIVE_MICRO_CNY_PER_SECOND = 1_000   # ¥0.0600 / min conservative ceiling
QWEN_CN_BEIJING_STANDBY_MICRO_CNY_PER_SECOND = 500    # ¥0.0300 / min exact 50% standby
QWEN_CN_BEIJING_ACTIVE_MICRO_USD_PER_SECOND = 143     # ~$0.00858 / min conservative USD equivalent
QWEN_CN_BEIJING_STANDBY_MICRO_USD_PER_SECOND = 72     # ~$0.00432 / min exact 50% standby (ceil)

# Singapore international published rates (RT-29 calibrated: 650 active / 325 standby micro-USD/s)
QWEN_SG_LIVE_ACTIVE_MICRO_USD_PER_SECOND = 650        # $0.0390 / min
QWEN_SG_LIVE_STANDBY_MICRO_USD_PER_SECOND = 325       # $0.0195 / min (exact 50% half-price standby)
QWEN_AUDIO_4_LIVE_ACTIVE_MICRO_USD_PER_SECOND = QWEN_SG_LIVE_ACTIVE_MICRO_USD_PER_SECOND
QWEN_AUDIO_4_LIVE_STANDBY_MICRO_USD_PER_SECOND = QWEN_SG_LIVE_STANDBY_MICRO_USD_PER_SECOND

GEMINI_LIVE_CALL_ACTIVE_MICRO_USD_PER_SECOND = 384     # ~$0.0230 / min (gemini-live-1)
GEMINI_LIVE_CALL_STANDBY_MICRO_USD_PER_SECOND = 192    # ~$0.0115 / min (exact 50% standby conservative upper bound)
CALL_LIO_PER_SESSION_CAP_MICRO_USD = 180_000           # $0.18 default single-call hard circuit breaker


@dataclass(frozen=True)
class RealtimeVoiceRateCard:
    region: VoicePricingRegion
    active_micro_usd_per_second: int
    standby_micro_usd_per_second: int
    active_micro_cny_per_second: int
    standby_micro_cny_per_second: int
    effective_date: str = '2027-01-01'
    text_in_micro_cny_per_1m: int | None = None
    audio_in_micro_cny_per_1m: int | None = None
    text_out_micro_cny_per_1m: int | None = None
    audio_out_micro_cny_per_1m: int | None = None


VOICE_REALTIME_RATE_CARDS: Mapping[VoicePricingRegion, RealtimeVoiceRateCard] = MappingProxyType({
    'cn-beijing': RealtimeVoiceRateCard(
        region='cn-beijing',
        active_micro_usd_per_second=QWEN_CN_BEIJING_ACTIVE_MICRO_USD_PER_SECOND,
        standby_micro_usd_per_second=QWEN_CN_BEIJING_STANDBY_MICRO_USD_PER_SECOND,
        active_micro_cny_per_second=QWEN_CN_BEIJING_ACTIVE_MICRO_CNY_PER_SECOND,
        standby_micro_cny_per_second=QWEN_CN_BEIJING_STANDBY_MICRO_CNY_PER_SECOND,
        effective_date='2027-01-01',
        text_in_micro_cny_per_1m=QWEN_CN_TEXT_IN_MICRO_CNY_PER_1M,
        audio_in_micro_cny_per_1m=QWEN_CN_AUDIO_IN_MICRO_CNY_PER_1M,
        text_out_micro_cny_per_1m=QWEN_CN_TEXT_OUT_MICRO_CNY_PER_1M,
        audio_out_micro_cny_per_1m=QWEN_CN_AUDIO_OUT_MICRO_CNY_PER_1M,
    ),
    'ap-southeast-1': RealtimeVoiceRateCard(
        region='ap-southeast-1',
        active_micro_usd_per_second=QWEN_SG_LIVE_ACTIVE_MICRO_USD_PER_SECOND,
        standby_micro_usd_per_second=QWEN_SG_LIVE_STANDBY_MICRO_USD_PER_SECOND,
        active_micro_cny_per_second=4_550,
        standby_micro_cny_per_second=2_275,
        effective_date='2027-01-01',
    ),
})


def resolve_voice_pricing_region(
    env: Mapping[str, str] | None = None,
    *,
    region: str | None = None,
    pool_region: str | None = None,
) -> VoicePricingRegion:
    """Resolve DashScope realtime voice pricing region (defaults to 'cn-beijing')."""
    if region is not None and str(region).strip():
        norm = str(region).strip().lower()
        if norm in VOICE_REALTIME_RATE_CARDS:
            return norm  # type: ignore[return-value]
        raise ValueError(f'unsupported voice pricing region: {region!r}')
    source = os.environ if env is None else env
    raw_env = source.get(SWITCH_DASHSCOPE_REGION)
    if isinstance(raw_env, str) and raw_env.strip():
        norm = raw_env.strip().lower()
        if norm in VOICE_REALTIME_RATE_CARDS:
            return norm  # type: ignore[return-value]
    if pool_region == 'cn_mainland':
        return 'cn-beijing'
    if pool_region == 'overseas':
        return 'ap-southeast-1'
    return DEFAULT_VOICE_PRICING_REGION


def get_realtime_voice_rate_card(
    *,
    region: str | None = None,
    env: Mapping[str, str] | None = None,
    pool_region: str | None = None,
) -> RealtimeVoiceRateCard:
    resolved = resolve_voice_pricing_region(env, region=region, pool_region=pool_region)
    return VOICE_REALTIME_RATE_CARDS[resolved]


def compute_cn_beijing_realtime_token_micro_cny(
    *,
    text_input_tokens: int = 0,
    audio_input_tokens: int = 0,
    text_output_tokens: int = 0,
    audio_output_tokens: int = 0,
) -> int:
    """Compute exact micro-CNY from Beijing DashScope published realtime token prices."""
    for val in (text_input_tokens, audio_input_tokens, text_output_tokens, audio_output_tokens):
        if type(val) is not int or val < 0:
            raise ValueError('token counts must be non-negative integers')
    scaled = (
        text_input_tokens * QWEN_CN_TEXT_IN_MICRO_CNY_PER_1M
        + audio_input_tokens * QWEN_CN_AUDIO_IN_MICRO_CNY_PER_1M
        + text_output_tokens * QWEN_CN_TEXT_OUT_MICRO_CNY_PER_1M
        + audio_output_tokens * QWEN_CN_AUDIO_OUT_MICRO_CNY_PER_1M
    )
    return _ceil_div(scaled, 1_000_000)

LENS_OCR_FAST_MICRO_USD = 180                    # $0.00018 / call
LENS_ROI_VLM_MICRO_USD = 550                     # $0.00055 / call


def _ceil_div(numerator: int, denominator: int) -> int:
    if numerator <= 0:
        return 0
    return (numerator + denominator - 1) // denominator


def _ceil_seconds_rate(seconds: float | int | Decimal, rate_micro_per_sec: int) -> int:
    if type(seconds) is bool:
        raise ValueError('seconds must not be a boolean')
    if isinstance(seconds, float):
        if not math.isfinite(seconds):
            raise ValueError('seconds must be finite')
        dec_sec = Decimal(str(seconds))
    elif isinstance(seconds, int):
        dec_sec = Decimal(seconds)
    elif isinstance(seconds, Decimal):
        if not seconds.is_finite():
            raise ValueError('seconds must be finite')
        dec_sec = seconds
    else:
        raise ValueError('seconds must be numeric')
    if dec_sec < 0:
        raise ValueError('seconds must be non-negative')
    if dec_sec == 0:
        return 0
    return int((dec_sec * Decimal(rate_micro_per_sec)).to_integral_value(rounding=ROUND_CEILING))


def compute_track1_qwen_micro_usd(
    *,
    audio_input_tokens: int = 0,
    text_input_tokens: int = 0,
    audio_output_tokens: int = 0,
    text_output_tokens: int = 0,
    fallback_seconds: float = 0.0,
    text_only_mode: bool = False,
) -> int:
    """Compute exact micro-USD for Qwen Omni Realtime Singapore (ceiling rounded to avoid undercount)."""
    for val in (audio_input_tokens, text_input_tokens, audio_output_tokens, text_output_tokens):
        if type(val) is not int or val < 0:
            raise ValueError('token counts must be non-negative integers')
    total_tokens = audio_input_tokens + text_input_tokens + audio_output_tokens + text_output_tokens
    if total_tokens > 0:
        scaled = (
            audio_input_tokens * QWEN_SG_AUDIO_IN_MICRO_PER_1M
            + text_input_tokens * QWEN_SG_TEXT_IN_MICRO_PER_1M
            + audio_output_tokens * QWEN_SG_AUDIO_OUT_MICRO_PER_1M
            + text_output_tokens * QWEN_SG_TEXT_OUT_MICRO_PER_1M
        )
        return _ceil_div(scaled, 1_000_000)
    rate = TRACK1_TEXT_ONLY_MICRO_USD_PER_SECOND if text_only_mode else TRACK1_FALLBACK_MICRO_USD_PER_SECOND
    return _ceil_seconds_rate(fallback_seconds, rate)


def compute_track2_gemini_micro_usd(
    *,
    seconds: float,
    model: str = GEMINI_LIVE_BIDI_MODEL,
) -> int:
    """Compute exact conservative micro-USD for Track 2 Gemini Live."""
    if model == GEMINI_LIVE_CONTINUOUS_MODEL:
        rate = TRACK2_TRANSLATE_MICRO_USD_PER_SECOND
    else:
        rate = TRACK2_BIDI_MICRO_USD_PER_SECOND
    return _ceil_seconds_rate(seconds, rate)


def compute_realtime_voice_micro_usd(
    *,
    active_seconds: float | int | Decimal = 0,
    standby_seconds: float | int | Decimal = 0,
    region: str | None = None,
    env: Mapping[str, str] | None = None,
    pool_region: str | None = None,
    upstream_paused_acked: bool = True,
) -> int:
    """Compute exact integer micro-USD using the regional rate card (defaults to 'cn-beijing').

    RT-29 invariant: half-price standby applies ONLY when ``upstream_paused_acked`` is True;
    otherwise standby seconds are priced at the conservative active rate!
    """
    card = get_realtime_voice_rate_card(region=region, env=env, pool_region=pool_region)
    active_cost = _ceil_seconds_rate(active_seconds, card.active_micro_usd_per_second)
    standby_rate = card.standby_micro_usd_per_second if upstream_paused_acked else card.active_micro_usd_per_second
    standby_cost = _ceil_seconds_rate(standby_seconds, standby_rate)
    return active_cost + standby_cost


def compute_qwen_audio_4_live_micro_usd(
    *,
    active_seconds: float | int | Decimal = 0,
    standby_seconds: float | int | Decimal = 0,
    region: str | None = None,
    env: Mapping[str, str] | None = None,
    upstream_paused_acked: bool = True,
) -> int:
    """Compute exact integer micro-USD for DashScope realtime voice (calibrated 650/325 SG or cn-beijing).

    When ``region`` or ``env`` is provided, resolves via ``CJ_DASHSCOPE_REGION`` (default 'cn-beijing');
    legacy 2-arg calls without region/env use the calibrated Singapore international card (650/325).
    """
    if region is not None or env is not None:
        return compute_realtime_voice_micro_usd(
            active_seconds=active_seconds,
            standby_seconds=standby_seconds,
            region=region,
            env=env,
            upstream_paused_acked=upstream_paused_acked,
        )
    active_cost = _ceil_seconds_rate(active_seconds, QWEN_AUDIO_4_LIVE_ACTIVE_MICRO_USD_PER_SECOND)
    standby_rate = (
        QWEN_AUDIO_4_LIVE_STANDBY_MICRO_USD_PER_SECOND
        if upstream_paused_acked
        else QWEN_AUDIO_4_LIVE_ACTIVE_MICRO_USD_PER_SECOND
    )
    standby_cost = _ceil_seconds_rate(standby_seconds, standby_rate)
    return active_cost + standby_cost


def compute_gemini_live_call_micro_usd(
    *,
    active_seconds: float | int | Decimal = 0,
    standby_seconds: float | int | Decimal = 0,
    upstream_paused_acked: bool = True,
) -> int:
    """Compute exact conservative integer micro-USD for ``gemini-live-1`` Call Lio backup track."""
    active_cost = _ceil_seconds_rate(active_seconds, GEMINI_LIVE_CALL_ACTIVE_MICRO_USD_PER_SECOND)
    standby_rate = (
        GEMINI_LIVE_CALL_STANDBY_MICRO_USD_PER_SECOND
        if upstream_paused_acked
        else GEMINI_LIVE_CALL_ACTIVE_MICRO_USD_PER_SECOND
    )
    standby_cost = _ceil_seconds_rate(standby_seconds, standby_rate)
    return active_cost + standby_cost


def compute_lens_enhance_micro_usd(*, path_mode: Literal['ocr_fast', 'roi_vlm'], cache_hit: bool = False) -> int:
    if cache_hit:
        return 0
    if path_mode == 'ocr_fast':
        return LENS_OCR_FAST_MICRO_USD
    if path_mode == 'roi_vlm':
        return LENS_ROI_VLM_MICRO_USD
    raise ValueError(f'unsupported lens path_mode: {path_mode!r}')


@dataclass(frozen=True)
class VoiceLensBudgetConfig:
    voice_daily_budget_micro_usd: int = 0
    lens_daily_budget_micro_usd: int = 0
    gemini_daily_sublimit_micro_usd: int = 0
    warn_ratio: Decimal = DEFAULT_WARN_RATIO
    per_session_cap_micro_usd: int = PER_SESSION_CAP_MICRO_USD
    free_voice_daily_seconds: int = FREE_VOICE_DAILY_SECONDS
    paid_voice_daily_seconds: int = PAID_VOICE_DAILY_SECONDS
    free_lens_daily_cloud_calls: int = FREE_LENS_DAILY_CLOUD_CALLS
    free_lens_daily_image_calls: int = FREE_LENS_DAILY_IMAGE_CALLS
    paid_lens_daily_cloud_calls: int = PAID_LENS_DAILY_CLOUD_CALLS
    paid_lens_daily_image_calls: int = PAID_LENS_DAILY_IMAGE_CALLS
    ticket_rpm_limit: int = TICKET_RPM_LIMIT
    lens_rpm_limit: int = LENS_RPM_LIMIT

    def __post_init__(self) -> None:
        int_fields = (
            ('voice_daily_budget_micro_usd', self.voice_daily_budget_micro_usd),
            ('lens_daily_budget_micro_usd', self.lens_daily_budget_micro_usd),
            ('gemini_daily_sublimit_micro_usd', self.gemini_daily_sublimit_micro_usd),
            ('per_session_cap_micro_usd', self.per_session_cap_micro_usd),
            ('free_voice_daily_seconds', self.free_voice_daily_seconds),
            ('paid_voice_daily_seconds', self.paid_voice_daily_seconds),
            ('free_lens_daily_cloud_calls', self.free_lens_daily_cloud_calls),
            ('free_lens_daily_image_calls', self.free_lens_daily_image_calls),
            ('paid_lens_daily_cloud_calls', self.paid_lens_daily_cloud_calls),
            ('paid_lens_daily_image_calls', self.paid_lens_daily_image_calls),
            ('ticket_rpm_limit', self.ticket_rpm_limit),
            ('lens_rpm_limit', self.lens_rpm_limit),
        )
        for name, val in int_fields:
            if type(val) is not int or val < 0:
                raise ValueError(f'{name} must be a non-negative integer')
        if (
            type(self.warn_ratio) is not Decimal
            or not self.warn_ratio.is_finite()
            or self.warn_ratio <= 0
            or self.warn_ratio > 1
        ):
            raise ValueError('warn_ratio must be a finite Decimal in (0, 1]')

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> 'VoiceLensBudgetConfig':
        """Parse budget switches fail-closed (missing or invalid -> 0 micro-USD).

        Explicitly setting ``CJ_GEMINI_LIVE_DAILY_SUBLIMIT_USD`` to ``'0'`` or an invalid value
        strictly fails closed to ``0`` (never falls back to the 25% share cap).
        """
        source = os.environ if env is None else env

        def _parse_usd(name: str) -> int:
            raw = source.get(name)
            if raw is None or not raw.strip():
                return 0
            try:
                return usd_to_micro_usd(raw)
            except ValueError:
                return 0

        voice_budget = _parse_usd(SWITCH_VOICE_DAILY_BUDGET_USD)
        lens_budget = _parse_usd(SWITCH_LENS_DAILY_BUDGET_USD)
        share_cap = int((Decimal(voice_budget) * TRACK2_MAX_BUDGET_SHARE).to_integral_value())

        if SWITCH_GEMINI_LIVE_DAILY_SUBLIMIT_USD not in source:
            gemini_sublimit = share_cap
        else:
            raw_val = source.get(SWITCH_GEMINI_LIVE_DAILY_SUBLIMIT_USD)
            if raw_val is None or not raw_val.strip():
                gemini_sublimit = 0
            else:
                try:
                    parsed_gemini = usd_to_micro_usd(raw_val)
                except ValueError:
                    parsed_gemini = 0
                gemini_sublimit = min(parsed_gemini, share_cap) if parsed_gemini > 0 else 0

        return cls(
            voice_daily_budget_micro_usd=voice_budget,
            lens_daily_budget_micro_usd=lens_budget,
            gemini_daily_sublimit_micro_usd=gemini_sublimit,
        )

    @property
    def effective_gemini_sublimit_micro_usd(self) -> int:
        share_cap = int((Decimal(self.voice_daily_budget_micro_usd) * TRACK2_MAX_BUDGET_SHARE).to_integral_value())
        if self.gemini_daily_sublimit_micro_usd <= 0:
            return 0
        return min(self.gemini_daily_sublimit_micro_usd, share_cap)


@dataclass(frozen=True)
class BudgetGateDecision:
    allowed: bool
    status_code: int
    code: str
    fallback_policy: str = 'track3_on_device'
    text_only_economy_mode: bool = False
    track2_allowed: bool = True
    remaining_daily_seconds: int = 0
    remaining_daily_calls: int = 0
    retry_after_seconds: int = 0


@runtime_checkable
class VoiceDailySecondsStore(Protocol):
    """Shared store for per-user daily voice seconds (RT-33: moves daily usage out of process memory)."""

    is_persistent: bool

    def get_seconds(self, day_key: str, scope_key: str, *, account_id: str | None = None) -> int: ...

    def add_seconds(self, day_key: str, scope_key: str, delta: int, *, account_id: str | None = None) -> int: ...


class InMemoryVoiceDailySecondsStore:
    """Single-process in-memory fallback for offline unit tests."""

    is_persistent: bool = False

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._by_day: dict[str, dict[str, int]] = {}

    def get_seconds(self, day_key: str, scope_key: str, *, account_id: str | None = None) -> int:
        with self._lock:
            return self._by_day.get(day_key, {}).get(scope_key, 0)

    def add_seconds(self, day_key: str, scope_key: str, delta: int, *, account_id: str | None = None) -> int:
        if type(delta) is not int or delta < 0:
            raise ValueError('delta must be a non-negative integer')
        with self._lock:
            bucket = self._by_day.setdefault(day_key, {})
            new_total = bucket.get(scope_key, 0) + delta
            bucket[scope_key] = new_total
            if len(self._by_day) > 4:
                for old_day in list(self._by_day.keys()):
                    if old_day != day_key:
                        self._by_day.pop(old_day, None)
            return new_total


class SqliteVoiceDailySecondsStore:
    """Cross-process durable SQLite store for per-user daily voice seconds (RT-33)."""

    is_persistent: bool = True

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = str(db_path)
        self._lock = threading.Lock()
        with self._connect() as conn:
            conn.execute(
                'CREATE TABLE IF NOT EXISTS voice_daily_seconds ('
                'day_key TEXT NOT NULL, '
                'scope_key TEXT NOT NULL, '
                'used_seconds INTEGER NOT NULL DEFAULT 0 CHECK (used_seconds >= 0), '
                'PRIMARY KEY (day_key, scope_key)'
                ')'
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._db_path, timeout=10.0, isolation_level=None)
        try:
            conn.execute('PRAGMA journal_mode=WAL')
            yield conn
        finally:
            conn.close()

    def get_seconds(self, day_key: str, scope_key: str, *, account_id: str | None = None) -> int:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                'SELECT used_seconds FROM voice_daily_seconds WHERE day_key = ? AND scope_key = ?',
                (day_key, scope_key),
            ).fetchone()
            return int(row[0]) if row is not None else 0

    def add_seconds(self, day_key: str, scope_key: str, delta: int, *, account_id: str | None = None) -> int:
        if type(delta) is not int or delta < 0:
            raise ValueError('delta must be a non-negative integer')
        if delta == 0:
            return self.get_seconds(day_key, scope_key, account_id=account_id)
        with self._lock, self._connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            try:
                conn.execute(
                    'INSERT INTO voice_daily_seconds (day_key, scope_key, used_seconds) '
                    'VALUES (?, ?, ?) '
                    'ON CONFLICT (day_key, scope_key) DO UPDATE SET used_seconds = used_seconds + excluded.used_seconds',
                    (day_key, scope_key, delta),
                )
                row = conn.execute(
                    'SELECT used_seconds FROM voice_daily_seconds WHERE day_key = ? AND scope_key = ?',
                    (day_key, scope_key),
                ).fetchone()
                conn.execute('COMMIT')
                return int(row[0]) if row is not None else delta
            except Exception:
                conn.execute('ROLLBACK')
                raise


class PostgresVoiceDailySecondsStore:
    """PostgreSQL 17 persistent daily voice seconds store backed by `public.cj_voice_daily_usage` (0089)."""

    is_persistent: bool = True

    def __init__(
        self,
        conn: Any = None,
        *,
        connect_scoped: Callable[[str], Any] | None = None,
    ) -> None:
        if conn is None and connect_scoped is None:
            raise ValueError('PostgresVoiceDailySecondsStore requires conn or connect_scoped')
        self._conn = conn
        self._connect_scoped = connect_scoped

    @contextmanager
    def _connection(self, account_id: str) -> Iterator[Any]:
        if self._conn is not None:
            yield self._conn
            return
        assert self._connect_scoped is not None
        with self._connect_scoped(account_id) as conn:
            conn.execute("SELECT pg_catalog.set_config('cj.message_scope', %s, true)", (account_id,))
            yield conn

    def get_seconds(self, day_key: str, scope_key: str, *, account_id: str | None = None) -> int:
        acct = (account_id or scope_key).strip()
        with self._connection(acct) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    'SELECT used_seconds FROM public.cj_voice_daily_usage '
                    'WHERE day_key = %s::date AND account_id = %s',
                    (day_key, acct),
                )
                row = cur.fetchone()
                return int(row[0]) if row is not None else 0

    def add_seconds(self, day_key: str, scope_key: str, delta: int, *, account_id: str | None = None) -> int:
        if type(delta) is not int or delta < 0:
            raise ValueError('delta must be a non-negative integer')
        if delta == 0:
            return self.get_seconds(day_key, scope_key, account_id=account_id)
        acct = (account_id or scope_key).strip()
        with self._connection(acct) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    'INSERT INTO public.cj_voice_daily_usage (day_key, account_id, scope_hash, used_seconds, updated_at) '
                    'VALUES (%s::date, %s, %s, LEAST(86400, %s), pg_catalog.clock_timestamp()) '
                    'ON CONFLICT (day_key, account_id) DO UPDATE '
                    'SET used_seconds = LEAST(86400, public.cj_voice_daily_usage.used_seconds + EXCLUDED.used_seconds), '
                    'updated_at = pg_catalog.clock_timestamp() '
                    'RETURNING used_seconds',
                    (day_key, acct, scope_key, delta),
                )
                row = cur.fetchone()
                return int(row[0]) if row is not None else delta


class VoiceLensBudgetGuard:
    """Thread-safe four-layer micro-USD budget & per-user quota guard."""

    def __init__(
        self,
        config: VoiceLensBudgetConfig | None = None,
        *,
        voice_ledger: CostLedgerStore | None = None,
        gemini_ledger: CostLedgerStore | None = None,
        lens_ledger: CostLedgerStore | None = None,
        global_ledger: CostLedgerStore | None = None,
        daily_quota_store: DailyQuotaStore | None = None,
        rpm_store: SlidingWindowStore | None = None,
        voice_seconds_store: VoiceDailySecondsStore | None = None,
        hash_salt: str = 'voice-lens-2',
        now_fn: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        mono_fn: Callable[[], float] = time.monotonic,
        on_budget_alert: Callable[[dict[str, object]], None] | None = None,
    ) -> None:
        self.config = config if config is not None else VoiceLensBudgetConfig()
        self._voice_ledger = voice_ledger if voice_ledger is not None else InMemoryCostLedgerStore()
        self._gemini_ledger = gemini_ledger if gemini_ledger is not None else InMemoryCostLedgerStore()
        self._lens_ledger = lens_ledger if lens_ledger is not None else InMemoryCostLedgerStore()
        self._global_ledger = global_ledger
        self._daily_quota = daily_quota_store if daily_quota_store is not None else InMemoryDailyQuotaStore()
        self._rpm = rpm_store if rpm_store is not None else InMemorySlidingWindowStore()
        self._voice_seconds_store: VoiceDailySecondsStore = (
            voice_seconds_store if voice_seconds_store is not None else InMemoryVoiceDailySecondsStore()
        )
        self._hash_salt = hash_salt
        self._now = now_fn
        self._mono = mono_fn
        self._on_alert = on_budget_alert
        self._lock = threading.Lock()

    @property
    def is_voice_seconds_persistent(self) -> bool:
        return bool(getattr(self._voice_seconds_store, 'is_persistent', False))

    def _day_key(self) -> str:
        current = self._now()
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        return current.astimezone(timezone.utc).strftime('%Y-%m-%d')

    def scope_hash(self, scope: str, *, is_hashed: bool = False) -> str:
        """Canonicalize a scope identifier once (avoiding double-hashing pre-hashed WS claims)."""
        if is_hashed:
            if type(scope) is not str or not scope.strip():
                raise ValueError('pre-hashed scope must be a non-empty string')
            return scope.strip()
        return hash_identifier(scope, salt=self._hash_salt)

    def _scope_hash(self, scope: str) -> str:
        return self.scope_hash(scope, is_hashed=False)

    def _voice_limit_seconds(self, tier: UserTier) -> int:
        return self.config.paid_voice_daily_seconds if tier == 'paid' else self.config.free_voice_daily_seconds

    def get_voice_seconds_used(
        self,
        scope: str,
        *,
        scope_is_hashed: bool = False,
        account_id: str | None = None,
    ) -> int:
        day = self._day_key()
        sh = self.scope_hash(scope, is_hashed=scope_is_hashed)
        acct = account_id if account_id is not None else (None if scope_is_hashed else scope)
        return self._voice_seconds_store.get_seconds(day, sh, account_id=acct)

    def record_voice_seconds(
        self,
        scope: str,
        seconds: int,
        *,
        scope_is_hashed: bool = False,
        account_id: str | None = None,
    ) -> int:
        if type(seconds) is not int or seconds < 0:
            raise ValueError('seconds must be a non-negative integer')
        if seconds == 0:
            return self.get_voice_seconds_used(scope, scope_is_hashed=scope_is_hashed, account_id=account_id)
        day = self._day_key()
        sh = self.scope_hash(scope, is_hashed=scope_is_hashed)
        acct = account_id if account_id is not None else (None if scope_is_hashed else scope)
        return self._voice_seconds_store.add_seconds(day, sh, seconds, account_id=acct)

    def check_voice_session_allowed(
        self,
        *,
        scope: str,
        tier: UserTier = 'free',
        scope_is_hashed: bool = False,
        account_id: str | None = None,
    ) -> BudgetGateDecision:
        """Check L4 global budget and L2 daily voice seconds quota WITHOUT consuming ticket RPM."""
        day = self._day_key()
        budget = self.config.voice_daily_budget_micro_usd
        state = self._voice_ledger.get_state(day)
        if budget <= 0 or state.tripped or state.spent_micro_usd >= budget:
            return BudgetGateDecision(
                allowed=False,
                status_code=503,
                code='service_budget_paused',
                fallback_policy='track3_on_device',
                track2_allowed=False,
            )
        limit_sec = self._voice_limit_seconds(tier)
        used_sec = self.get_voice_seconds_used(scope, scope_is_hashed=scope_is_hashed, account_id=account_id)
        remaining_sec = max(0, limit_sec - used_sec)
        if remaining_sec <= 0:
            return BudgetGateDecision(
                allowed=False,
                status_code=429,
                code='user_daily_voice_quota_exceeded',
                fallback_policy='track3_on_device',
                remaining_daily_seconds=0,
            )
        warn_threshold = int((Decimal(budget) * self.config.warn_ratio).to_integral_value())
        in_warn = state.warn_emitted or (warn_threshold > 0 and state.spent_micro_usd >= warn_threshold)
        track2_allowed = (not in_warn) and self.is_track2_budget_available()
        return BudgetGateDecision(
            allowed=True,
            status_code=200,
            code='ok',
            fallback_policy='track3_on_device',
            text_only_economy_mode=in_warn,
            track2_allowed=track2_allowed,
            remaining_daily_seconds=remaining_sec,
        )

    def check_voice_ticket_allowed(
        self,
        *,
        scope: str,
        tier: UserTier = 'free',
        scope_is_hashed: bool = False,
        account_id: str | None = None,
    ) -> BudgetGateDecision:
        """Pre-flight check before issuing a short-lived realtime WS ticket (includes RPM)."""
        sh = self.scope_hash(scope, is_hashed=scope_is_hashed)
        acct = account_id if account_id is not None else (None if scope_is_hashed else scope)
        base = self.check_voice_session_allowed(scope=sh, tier=tier, scope_is_hashed=True, account_id=acct)
        if not base.allowed:
            return base
        rpm = self._rpm.check_and_record(
            f'vl2:ticket:{sh}',
            float(self._mono()),
            windows=((MINUTE_SECONDS, self.config.ticket_rpm_limit),),
        )
        if not rpm.allowed:
            return BudgetGateDecision(
                allowed=False,
                status_code=429,
                code='voice_ticket_rpm_exceeded',
                fallback_policy='track3_on_device',
                retry_after_seconds=rpm.retry_after_seconds,
            )
        return base

    def is_track2_budget_available(self) -> bool:
        """Return True only when Track 2 (Gemini) daily sublimit is positive and not yet exhausted."""
        day = self._day_key()
        voice_budget = self.config.voice_daily_budget_micro_usd
        voice_state = self._voice_ledger.get_state(day)
        if voice_budget <= 0 or voice_state.tripped or voice_state.spent_micro_usd >= voice_budget:
            return False
        warn_threshold = int((Decimal(voice_budget) * self.config.warn_ratio).to_integral_value())
        if voice_state.warn_emitted or (warn_threshold > 0 and voice_state.spent_micro_usd >= warn_threshold):
            return False
        sublimit = self.config.effective_gemini_sublimit_micro_usd
        if sublimit <= 0:
            return False
        g_state = self._gemini_ledger.get_state(day)
        return (not g_state.tripped) and g_state.spent_micro_usd < sublimit

    def charge_voice_micro_usd(
        self,
        *,
        scope: str,
        track: Literal['track1_qwen', 'track2_gemini'],
        delta_micro_usd: int,
        billed_seconds: int = 0,
        scope_is_hashed: bool = False,
        account_id: str | None = None,
    ) -> dict[str, object]:
        """Atomically charge micro-USD to voice ledger (+ Track 2 sublimit & global ledger)."""
        if type(delta_micro_usd) is not int or delta_micro_usd < 0:
            raise ValueError('delta_micro_usd must be a non-negative integer')
        if type(billed_seconds) is not int or billed_seconds < 0:
            raise ValueError('billed_seconds must be a non-negative integer')
        day = self._day_key()
        if billed_seconds > 0:
            self.record_voice_seconds(scope, billed_seconds, scope_is_hashed=scope_is_hashed, account_id=account_id)
        delta = delta_micro_usd
        voice_update = self._voice_ledger.add_cost(
            day,
            delta,
            budget_micro_usd=self.config.voice_daily_budget_micro_usd,
            warn_ratio=self.config.warn_ratio,
        )
        gemini_tripped = False
        if track == 'track2_gemini':
            g_update = self._gemini_ledger.add_cost(
                day,
                delta,
                budget_micro_usd=self.config.effective_gemini_sublimit_micro_usd,
                warn_ratio=self.config.warn_ratio,
            )
            gemini_tripped = g_update.state.tripped or (
                self.config.effective_gemini_sublimit_micro_usd <= 0
                or g_update.state.spent_micro_usd >= self.config.effective_gemini_sublimit_micro_usd
            )
        if self._global_ledger is not None:
            self._global_ledger.add_cost(
                day,
                delta,
                budget_micro_usd=max(self.config.voice_daily_budget_micro_usd, 1),
                warn_ratio=self.config.warn_ratio,
                allow_trip=False,
            )
        if voice_update.warn_triggered and self._on_alert is not None:
            self._on_alert({
                'event_type': 'budget_warning',
                'domain': 'voice_realtime',
                'day_key': day,
                'spent_micro_usd': voice_update.state.spent_micro_usd,
                'budget_micro_usd': self.config.voice_daily_budget_micro_usd,
                'action': 'disable_track2_and_switch_track1_to_text_only_plus_device_tts',
            })
        if voice_update.trip_triggered and self._on_alert is not None:
            self._on_alert({
                'event_type': 'budget_tripped',
                'domain': 'voice_realtime',
                'day_key': day,
                'spent_micro_usd': voice_update.state.spent_micro_usd,
                'budget_micro_usd': self.config.voice_daily_budget_micro_usd,
                'action': 'fallback_all_to_track3_on_device_zero_cost',
            })
        return {
            'day_key': day,
            'spent_micro_usd': voice_update.state.spent_micro_usd,
            'warn_active': voice_update.state.warn_emitted,
            'tripped': voice_update.state.tripped,
            'gemini_sublimit_tripped': gemini_tripped,
            'text_only_economy_mode': voice_update.state.warn_emitted,
        }

    def check_and_consume_lens_call(
        self,
        *,
        scope: str,
        tier: UserTier = 'free',
        uses_image_vlm: bool = False,
        cache_hit: bool = False,
    ) -> BudgetGateDecision:
        """Atomically check L2 per-user quota + RPM and L4 daily Lens budget (spent + cost <= budget)."""
        day = self._day_key()
        sh = self._scope_hash(scope)
        budget = self.config.lens_daily_budget_micro_usd
        cost = compute_lens_enhance_micro_usd(
            path_mode='roi_vlm' if uses_image_vlm else 'ocr_fast',
            cache_hit=cache_hit,
        )
        total_limit = (
            self.config.paid_lens_daily_cloud_calls if tier == 'paid' else self.config.free_lens_daily_cloud_calls
        )
        img_limit = (
            self.config.paid_lens_daily_image_calls if tier == 'paid' else self.config.free_lens_daily_image_calls
        )

        alert_payload: dict[str, object] | None = None
        with self._lock:
            state = self._lens_ledger.get_state(day)
            if budget <= 0 or state.tripped or (state.spent_micro_usd + cost > budget):
                return BudgetGateDecision(
                    allowed=False,
                    status_code=503,
                    code='service_budget_paused',
                    fallback_policy='track3_on_device',
                )

            rpm = self._rpm.check_and_record(
                f'vl2:lens:{sh}',
                float(self._mono()),
                windows=((MINUTE_SECONDS, self.config.lens_rpm_limit),),
            )
            if not rpm.allowed:
                return BudgetGateDecision(
                    allowed=False,
                    status_code=429,
                    code='lens_rpm_limit_exceeded',
                    fallback_policy='track3_on_device',
                    retry_after_seconds=rpm.retry_after_seconds,
                )

            # Check total daily quota before charging image sub-quota when image call requested
            if uses_image_vlm:
                cur_total = self._daily_quota.get_count(day, f'lens_all:{sh}')
                if cur_total >= total_limit:
                    return BudgetGateDecision(
                        allowed=False,
                        status_code=429,
                        code='user_daily_lens_quota_exceeded',
                        fallback_policy='track3_on_device',
                        remaining_daily_calls=0,
                    )
                img_ok, _ = self._daily_quota.check_and_increment(day, f'lens_img:{sh}', img_limit)
                if not img_ok:
                    return BudgetGateDecision(
                        allowed=False,
                        status_code=429,
                        code='user_daily_lens_image_quota_exceeded',
                        fallback_policy='track3_on_device',
                        remaining_daily_calls=0,
                    )

            ok, count = self._daily_quota.check_and_increment(day, f'lens_all:{sh}', total_limit)
            if not ok:
                return BudgetGateDecision(
                    allowed=False,
                    status_code=429,
                    code='user_daily_lens_quota_exceeded',
                    fallback_policy='track3_on_device',
                    remaining_daily_calls=0,
                )

            update = self._lens_ledger.add_cost(
                day,
                cost,
                budget_micro_usd=budget,
                warn_ratio=self.config.warn_ratio,
            )
            if update.trip_triggered and self._on_alert is not None:
                alert_payload = {
                    'event_type': 'budget_tripped',
                    'domain': 'live_lens',
                    'day_key': day,
                    'spent_micro_usd': update.state.spent_micro_usd,
                    'budget_micro_usd': budget,
                }

        if alert_payload is not None and self._on_alert is not None:
            self._on_alert(alert_payload)
        return BudgetGateDecision(
            allowed=True,
            status_code=200,
            code='ok',
            remaining_daily_calls=max(0, total_limit - count),
        )

    def snapshot(self) -> dict[str, object]:
        day = self._day_key()
        v = self._voice_ledger.get_state(day)
        g = self._gemini_ledger.get_state(day)
        l = self._lens_ledger.get_state(day)
        return {
            'day_key': day,
            'voice': {
                'spent_micro_usd': v.spent_micro_usd,
                'budget_micro_usd': self.config.voice_daily_budget_micro_usd,
                'warn_emitted': v.warn_emitted,
                'tripped': v.tripped,
            },
            'track2_gemini': {
                'spent_micro_usd': g.spent_micro_usd,
                'sublimit_micro_usd': self.config.effective_gemini_sublimit_micro_usd,
                'tripped': g.tripped,
            },
            'live_lens': {
                'spent_micro_usd': l.spent_micro_usd,
                'budget_micro_usd': self.config.lens_daily_budget_micro_usd,
                'warn_emitted': l.warn_emitted,
                'tripped': l.tripped,
            },
        }


# ---------------------------------------------------------------------------
# Latency SLO Tracker (Spec §4.3: 10 Domains, Bounded P50 / P95 Statistics)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LatencySLOTarget:
    metric: str
    p50_target_ms: float
    p95_gate_ms: float


SLO_TARGETS: Mapping[str, LatencySLOTarget] = MappingProxyType({
    'track1_ttft_ms': LatencySLOTarget('track1_ttft_ms', 320.0, 600.0),
    'track1_ttfa_ms': LatencySLOTarget('track1_ttfa_ms', 480.0, 850.0),
    'track2_ttfa_ms': LatencySLOTarget('track2_ttfa_ms', 550.0, 1_000.0),
    'track3_local_ms': LatencySLOTarget('track3_local_ms', 320.0, 650.0),
    'key_skip_ms': LatencySLOTarget('key_skip_ms', 40.0, 120.0),
    'captive_takeover_ms': LatencySLOTarget('captive_takeover_ms', 1_800.0, 2_100.0),
    'barge_in_ms': LatencySLOTarget('barge_in_ms', 35.0, 80.0),
    'lens_offline_ms': LatencySLOTarget('lens_offline_ms', 220.0, 420.0),
    'lens_ocr_fast_ms': LatencySLOTarget('lens_ocr_fast_ms', 650.0, 1_100.0),
    'lens_vlm_ms': LatencySLOTarget('lens_vlm_ms', 1_350.0, 2_400.0),
})


def _percentile(sorted_values: list[float], q: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    idx = (len(sorted_values) - 1) * q
    lo = int(math.floor(idx))
    hi = int(math.ceil(idx))
    if lo == hi:
        return sorted_values[lo]
    frac = idx - lo
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * frac


@dataclass
class VoiceLensLatencyTracker:
    """Thread-safe bounded rolling P50/P95 SLO tracker with zero PII."""

    max_samples_per_metric: int = 512
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)
    _samples: dict[str, deque[float]] = field(default_factory=dict, init=False, repr=False)

    def record(self, metric: str, latency_ms: float) -> None:
        if metric not in SLO_TARGETS:
            raise ValueError(f'unknown SLO metric: {metric!r}')
        if not math.isfinite(latency_ms) or latency_ms < 0:
            raise ValueError('latency_ms must be a non-negative finite number')
        with self._lock:
            buf = self._samples.get(metric)
            if buf is None:
                buf = deque(maxlen=self.max_samples_per_metric)
                self._samples[metric] = buf
            buf.append(float(latency_ms))

    def summary(self, metric: str) -> dict[str, object]:
        if metric not in SLO_TARGETS:
            raise ValueError(f'unknown SLO metric: {metric!r}')
        target = SLO_TARGETS[metric]
        with self._lock:
            values = sorted(self._samples.get(metric, ()))
        if not values:
            return {
                'metric': metric,
                'count': 0,
                'p50_ms': None,
                'p95_ms': None,
                'p50_target_ms': target.p50_target_ms,
                'p95_gate_ms': target.p95_gate_ms,
                'slo_pass': True,
            }
        p50 = round(_percentile(values, 0.50), 2)
        p95 = round(_percentile(values, 0.95), 2)
        return {
            'metric': metric,
            'count': len(values),
            'p50_ms': p50,
            'p95_ms': p95,
            'p50_target_ms': target.p50_target_ms,
            'p95_gate_ms': target.p95_gate_ms,
            'slo_pass': p95 <= target.p95_gate_ms,
        }

    def report_all(self) -> dict[str, object]:
        metrics = {name: self.summary(name) for name in SLO_TARGETS}
        overall_pass = all(bool(item['slo_pass']) for item in metrics.values())
        return {
            'schema': 'g2c.voice_lens_slo_report.v1',
            'overall_slo_pass': overall_pass,
            'metrics': metrics,
        }
