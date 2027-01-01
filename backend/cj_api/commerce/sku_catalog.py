"""SKU-Agnostic IAP & Entitlement Catalog Registry (Plan C Wave 2 WP-13/WP-14, #3653).

Decouples StoreKit 2 / Web Checkout product identifiers from hardcoded tier logic so
pricing models and SKU catalogs can be reconfigured or hot-injected via configuration
(`CJ_IAP_SKU_CATALOG_JSON` or runtime `ProductCatalogRegistry`) without code or schema rewrites.

Ships with the default built-in compatibility mapping (6 Trip Passes + 2 never-expiring
consumable Voice Packs) while accepting arbitrary custom `product_id -> entitlement_spec`
entries at runtime.

Apple 3.1.1 hard invariant:
  - All `voice_topup` specs are strictly never-expiring (`never_expires=True`, `validity_days=None`).
  - Zero "Unlimited" claims permitted in any catalog copy.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
import re
from types import MappingProxyType
from typing import Any, Literal, Mapping, Sequence

ENV_IAP_SKU_CATALOG_JSON = 'CJ_IAP_SKU_CATALOG_JSON'

EntitlementKind = Literal['voice_topup', 'trip_pass']
PassBillingKind = Literal['non_renewing', 'auto_renewable_yearly']

_SAFE_SKU_ID_RE = re.compile(r'^[a-z0-9][a-z0-9_.-]{1,63}\Z', re.ASCII)
_SAFE_PRODUCT_ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{2,127}\Z', re.ASCII)
_FORBIDDEN_UNLIMITED_RE = re.compile(r'\bunlimited\b|无限(?:时长|分钟|通话|额度)', re.IGNORECASE)


def _assert_no_unlimited(value: str, *, context: str) -> None:
    if _FORBIDDEN_UNLIMITED_RE.search(value):
        raise ValueError(f'forbidden unlimited claim in {context}')


@dataclass(frozen=True)
class VoiceTopupSpec:
    """SKU-agnostic consumable voice minutes top-up specification (Apple 3.1.1: NEVER expires)."""

    sku_id: str
    apple_product_id: str
    source_type: Literal['iap_topup', 'iap_topup_30m', 'iap_topup_120m']
    minutes: int
    seconds: int
    price_usd_minor: int
    name_en: str
    name_zh: str
    validity_days: int | None = None
    never_expires: bool = True

    def __post_init__(self) -> None:
        if not _SAFE_SKU_ID_RE.fullmatch(self.sku_id):
            raise ValueError(f'invalid voice topup sku_id: {self.sku_id!r}')
        if not _SAFE_PRODUCT_ID_RE.fullmatch(self.apple_product_id):
            raise ValueError(f'invalid voice topup apple_product_id: {self.apple_product_id!r}')
        if type(self.minutes) is not int or self.minutes <= 0:
            raise ValueError('voice topup minutes must be a positive integer')
        if type(self.seconds) is not int or self.seconds <= 0 or self.seconds != self.minutes * 60:
            raise ValueError('voice topup seconds must equal minutes * 60')
        if type(self.price_usd_minor) is not int or self.price_usd_minor <= 0:
            raise ValueError('voice topup price_usd_minor must be a positive integer')
        if self.validity_days is not None or not self.never_expires:
            raise ValueError('Apple 3.1.1 violation: purchased voice top-up packs must never expire')
        _assert_no_unlimited(self.name_en, context='voice_topup.name_en')
        _assert_no_unlimited(self.name_zh, context='voice_topup.name_zh')

    @property
    def price_display_usd(self) -> str:
        return f'${self.price_usd_minor / 100:.2f}'

    def to_public_dict(self) -> dict[str, Any]:
        return {
            'sku_id': self.sku_id,
            'apple_product_id': self.apple_product_id,
            'billing_kind': 'consumable_iap',
            'source_type': self.source_type,
            'minutes': self.minutes,
            'seconds': self.seconds,
            'price_usd_minor': self.price_usd_minor,
            'price_display_usd': self.price_display_usd,
            'currency': 'USD',
            'validity_days': None,
            'never_expires': True,
            'name_en': self.name_en,
            'name_zh': self.name_zh,
            'sos_always_free': True,
        }


@dataclass(frozen=True)
class TripPassSpec:
    """SKU-agnostic Trip Pass entitlement specification."""

    sku_id: str
    apple_product_id: str
    name_en: str
    name_zh: str
    price_usd_minor: int
    duration_days: int
    billing_kind: PassBillingKind
    seat_count: int = 1
    tier_rank: int = 10
    highlighted: bool = False
    esim_coupon_minor: int = 500
    transfer_coupon_minor: int = 800
    esim_coupon_count: int = 1
    concierge_credits: int = 1
    includes_24_7_human: bool = False
    includes_expense_export: bool = False
    voice_minutes_included: int = 0

    def __post_init__(self) -> None:
        if not _SAFE_SKU_ID_RE.fullmatch(self.sku_id):
            raise ValueError(f'invalid trip pass sku_id: {self.sku_id!r}')
        if not _SAFE_PRODUCT_ID_RE.fullmatch(self.apple_product_id):
            raise ValueError(f'invalid trip pass apple_product_id: {self.apple_product_id!r}')
        if type(self.duration_days) is not int or self.duration_days <= 0:
            raise ValueError('trip pass duration_days must be positive')
        if type(self.price_usd_minor) is not int or self.price_usd_minor <= 0:
            raise ValueError('trip pass price_usd_minor must be positive')
        if type(self.voice_minutes_included) is not int or self.voice_minutes_included < 0:
            raise ValueError('voice_minutes_included must be non-negative')
        _assert_no_unlimited(self.name_en, context='trip_pass.name_en')
        _assert_no_unlimited(self.name_zh, context='trip_pass.name_zh')

    @property
    def price_display_usd(self) -> str:
        return f'${self.price_usd_minor / 100:.2f}'

    def to_public_dict(self) -> dict[str, Any]:
        return {
            'sku_id': self.sku_id,
            'apple_product_id': self.apple_product_id,
            'name_en': self.name_en,
            'name_zh': self.name_zh,
            'price_usd_minor': self.price_usd_minor,
            'price_display_usd': self.price_display_usd,
            'currency': 'USD',
            'duration_days': self.duration_days,
            'billing_kind': self.billing_kind,
            'auto_renews': self.billing_kind == 'auto_renewable_yearly',
            'seat_count': self.seat_count,
            'highlighted': self.highlighted,
            'concierge_credits': self.concierge_credits,
            'voice_minutes_included': self.voice_minutes_included,
            'includes_24_7_human': self.includes_24_7_human,
            'includes_expense_export': self.includes_expense_export,
            'member_physical_service_coupons': {
                'ledger_domain': 'physical_service_promo',
                'apple_3_1_3_e_isolated': True,
                'esim_discount_usd_minor': self.esim_coupon_minor,
                'esim_coupon_count': self.esim_coupon_count,
                'transfer_discount_usd_minor': self.transfer_coupon_minor,
                'transfer_coupon_count': 1,
            },
        }


DEFAULT_VOICE_TOPUP_SPECS: tuple[VoiceTopupSpec, ...] = (
    VoiceTopupSpec(
        sku_id='voice_pack_30m',
        apple_product_id='g2c.voice.pack.30m',
        source_type='iap_topup_30m',
        minutes=30,
        seconds=1800,
        price_usd_minor=499,
        name_en='Voice Pack 30 (+30 min)',
        name_zh='语音加购包 30 分钟',
    ),
    VoiceTopupSpec(
        sku_id='voice_pack_120m',
        apple_product_id='g2c.voice.pack.120m',
        source_type='iap_topup_120m',
        minutes=120,
        seconds=7200,
        price_usd_minor=1499,
        name_en='Voice Pack 120 (+120 min)',
        name_zh='语音加购包 120 分钟',
    ),
)

DEFAULT_TRIP_PASS_SPECS: tuple[TripPassSpec, ...] = (
    TripPassSpec(
        sku_id='pass_sprint_7d',
        apple_product_id='space.go2china.app.pass.sprint7d',
        name_en='7-Day Sprint Pass',
        name_zh='7天短途通行证',
        price_usd_minor=1199,
        duration_days=7,
        billing_kind='non_renewing',
        seat_count=1,
        tier_rank=10,
        highlighted=False,
        esim_coupon_minor=500,
        transfer_coupon_minor=800,
        esim_coupon_count=1,
        concierge_credits=1,
        includes_24_7_human=False,
        includes_expense_export=False,
        voice_minutes_included=30,
    ),
    TripPassSpec(
        sku_id='pass_explorer_14d',
        apple_product_id='space.go2china.app.pass.explorer14d',
        name_en='14-Day Explorer Pass',
        name_zh='14天主力畅游证',
        price_usd_minor=1999,
        duration_days=14,
        billing_kind='non_renewing',
        seat_count=1,
        tier_rank=20,
        highlighted=True,
        esim_coupon_minor=500,
        transfer_coupon_minor=800,
        esim_coupon_count=1,
        concierge_credits=2,
        includes_24_7_human=False,
        includes_expense_export=True,
        voice_minutes_included=60,
    ),
    TripPassSpec(
        sku_id='pass_explorer_30d',
        apple_product_id='space.go2china.app.pass.explorer30d',
        name_en='30-Day Explorer Pass',
        name_zh='30天深度畅游证',
        price_usd_minor=2999,
        duration_days=30,
        billing_kind='non_renewing',
        seat_count=1,
        tier_rank=30,
        highlighted=False,
        esim_coupon_minor=500,
        transfer_coupon_minor=800,
        esim_coupon_count=1,
        concierge_credits=3,
        includes_24_7_human=False,
        includes_expense_export=True,
        voice_minutes_included=120,
    ),
    TripPassSpec(
        sku_id='pass_duo_14d',
        apple_product_id='space.go2china.app.pass.duo14d',
        name_en='Duo 14-Day Pass',
        name_zh='双人14天同行证',
        price_usd_minor=3499,
        duration_days=14,
        billing_kind='non_renewing',
        seat_count=2,
        tier_rank=35,
        highlighted=False,
        esim_coupon_minor=500,
        transfer_coupon_minor=800,
        esim_coupon_count=2,
        concierge_credits=3,
        includes_24_7_human=False,
        includes_expense_export=True,
        voice_minutes_included=120,
    ),
    TripPassSpec(
        sku_id='pass_guardian_14d',
        apple_product_id='space.go2china.app.pass.guardian14d',
        name_en='Guardian VIP Pass',
        name_zh='14天尊享守护证',
        price_usd_minor=4999,
        duration_days=14,
        billing_kind='non_renewing',
        seat_count=1,
        tier_rank=40,
        highlighted=False,
        esim_coupon_minor=500,
        transfer_coupon_minor=800,
        esim_coupon_count=1,
        concierge_credits=5,
        includes_24_7_human=True,
        includes_expense_export=True,
        voice_minutes_included=200,
    ),
    TripPassSpec(
        sku_id='pass_business_annual',
        apple_product_id='space.go2china.app.pass.business_annual',
        name_en='China Business Annual',
        name_zh='商旅年卡',
        price_usd_minor=5999,
        duration_days=365,
        billing_kind='auto_renewable_yearly',
        seat_count=1,
        tier_rank=50,
        highlighted=False,
        esim_coupon_minor=500,
        transfer_coupon_minor=800,
        esim_coupon_count=1,
        concierge_credits=8,
        includes_24_7_human=False,
        includes_expense_export=True,
        voice_minutes_included=200,
    ),
)


class ProductCatalogRegistry:
    """Configurable, immutable `product_id -> entitlement_spec` catalog registry.

    Supports both default compatibility mappings and hot-injected overrides via
    `CJ_IAP_SKU_CATALOG_JSON` or explicit constructor arguments.
    """

    def __init__(
        self,
        *,
        voice_topups: Sequence[VoiceTopupSpec] = DEFAULT_VOICE_TOPUP_SPECS,
        trip_passes: Sequence[TripPassSpec] = DEFAULT_TRIP_PASS_SPECS,
    ) -> None:
        self._voice_topups = tuple(voice_topups)
        self._trip_passes = tuple(trip_passes)
        self._voice_by_product: Mapping[str, VoiceTopupSpec] = MappingProxyType(
            {s.apple_product_id: s for s in self._voice_topups}
        )
        self._voice_by_sku: Mapping[str, VoiceTopupSpec] = MappingProxyType(
            {s.sku_id: s for s in self._voice_topups}
        )
        self._pass_by_product: Mapping[str, TripPassSpec] = MappingProxyType(
            {s.apple_product_id: s for s in self._trip_passes}
        )
        self._pass_by_sku: Mapping[str, TripPassSpec] = MappingProxyType(
            {s.sku_id: s for s in self._trip_passes}
        )

    @property
    def voice_topups(self) -> tuple[VoiceTopupSpec, ...]:
        return self._voice_topups

    @property
    def trip_passes(self) -> tuple[TripPassSpec, ...]:
        return self._trip_passes

    @property
    def voice_topup_product_ids(self) -> frozenset[str]:
        return frozenset(self._voice_by_product.keys())

    @property
    def trip_pass_product_ids(self) -> frozenset[str]:
        return frozenset(self._pass_by_product.keys())

    @property
    def all_apple_product_ids(self) -> frozenset[str]:
        return self.voice_topup_product_ids | self.trip_pass_product_ids

    def lookup_voice_topup(self, identifier: str) -> VoiceTopupSpec | None:
        clean = (identifier or '').strip()
        return self._voice_by_product.get(clean) or self._voice_by_sku.get(clean)

    def lookup_trip_pass(self, identifier: str) -> TripPassSpec | None:
        clean = (identifier or '').strip()
        return self._pass_by_sku.get(clean) or self._pass_by_product.get(clean)

    def trip_pass_voice_minutes(self, sku_id: str) -> int | None:
        spec = self.lookup_trip_pass(sku_id)
        if spec is None or spec.voice_minutes_included <= 0:
            return None
        return spec.voice_minutes_included

    def with_overrides(
        self,
        *,
        voice_topups: Sequence[VoiceTopupSpec] = (),
        trip_passes: Sequence[TripPassSpec] = (),
        replace_defaults: bool = False,
    ) -> 'ProductCatalogRegistry':
        if replace_defaults:
            return ProductCatalogRegistry(
                voice_topups=tuple(voice_topups),
                trip_passes=tuple(trip_passes),
            )
        merged_voice = {s.apple_product_id: s for s in self._voice_topups}
        for spec in voice_topups:
            merged_voice[spec.apple_product_id] = spec
        merged_pass = {s.apple_product_id: s for s in self._trip_passes}
        for spec in trip_passes:
            merged_pass[spec.apple_product_id] = spec
        return ProductCatalogRegistry(
            voice_topups=tuple(merged_voice.values()),
            trip_passes=tuple(merged_pass.values()),
        )

    @classmethod
    def from_mapping(
        cls,
        raw: Mapping[str, Any],
        *,
        base: 'ProductCatalogRegistry | None' = None,
    ) -> 'ProductCatalogRegistry':
        """Parse a `product_id -> entitlement_spec` mapping (or structured catalog dict)."""
        parent = DEFAULT_PRODUCT_CATALOG if base is None else base
        replace_defaults = bool(raw.get('replace_defaults', False)) if isinstance(raw, Mapping) else False

        entries: list[tuple[str, Mapping[str, Any]]] = []
        if 'products' in raw and isinstance(raw['products'], Mapping):
            for pid, spec in raw['products'].items():
                if isinstance(spec, Mapping):
                    entries.append((str(pid), spec))
        else:
            for pid, spec in raw.items():
                if pid == 'replace_defaults':
                    continue
                if isinstance(spec, Mapping):
                    entries.append((str(pid), spec))

        extra_voice: list[VoiceTopupSpec] = []
        extra_pass: list[TripPassSpec] = []
        for product_id, spec in entries:
            kind = str(spec.get('kind') or '').strip().lower()
            if kind == 'voice_topup':
                minutes = int(spec['minutes'])
                raw_source = str(spec.get('source_type') or 'iap_topup').strip()
                if raw_source not in ('iap_topup', 'iap_topup_30m', 'iap_topup_120m'):
                    raw_source = 'iap_topup'
                extra_voice.append(
                    VoiceTopupSpec(
                        sku_id=str(spec.get('sku_id') or product_id.lower().replace('.', '_')),
                        apple_product_id=product_id,
                        source_type=raw_source,  # type: ignore[arg-type]
                        minutes=minutes,
                        seconds=minutes * 60,
                        price_usd_minor=int(spec.get('price_usd_minor', 499)),
                        name_en=str(spec.get('name_en') or f'Voice Pack (+{minutes} min)'),
                        name_zh=str(spec.get('name_zh') or f'语音加购包 {minutes} 分钟'),
                    )
                )
            elif kind == 'trip_pass':
                billing_raw = str(spec.get('billing_kind') or 'non_renewing').strip()
                if billing_raw not in ('non_renewing', 'auto_renewable_yearly'):
                    raise ValueError(f'unsupported trip_pass billing_kind: {billing_raw!r}')
                extra_pass.append(
                    TripPassSpec(
                        sku_id=str(spec.get('sku_id') or product_id.lower().replace('.', '_')),
                        apple_product_id=product_id,
                        name_en=str(spec.get('name_en') or 'Trip Pass'),
                        name_zh=str(spec.get('name_zh') or '旅行通行证'),
                        price_usd_minor=int(spec.get('price_usd_minor', 1999)),
                        duration_days=int(spec.get('duration_days', 14)),
                        billing_kind=billing_raw,  # type: ignore[arg-type]
                        seat_count=int(spec.get('seat_count', 1)),
                        tier_rank=int(spec.get('tier_rank', 20)),
                        highlighted=bool(spec.get('highlighted', False)),
                        esim_coupon_minor=int(spec.get('esim_coupon_minor', 500)),
                        transfer_coupon_minor=int(spec.get('transfer_coupon_minor', 800)),
                        esim_coupon_count=int(spec.get('esim_coupon_count', 1)),
                        concierge_credits=int(spec.get('concierge_credits', 1)),
                        includes_24_7_human=bool(spec.get('includes_24_7_human', False)),
                        includes_expense_export=bool(spec.get('includes_expense_export', False)),
                        voice_minutes_included=int(spec.get('voice_minutes_included', 0)),
                    )
                )
            else:
                raise ValueError(f'unsupported entitlement spec kind for {product_id!r}: {kind!r}')

        return parent.with_overrides(
            voice_topups=extra_voice,
            trip_passes=extra_pass,
            replace_defaults=replace_defaults,
        )

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str] | None = None,
        *,
        base: 'ProductCatalogRegistry | None' = None,
    ) -> 'ProductCatalogRegistry':
        source = os.environ if env is None else env
        raw_json = (source.get(ENV_IAP_SKU_CATALOG_JSON) or '').strip()
        if not raw_json:
            return DEFAULT_PRODUCT_CATALOG if base is None else base
        parsed = json.loads(raw_json)
        if not isinstance(parsed, Mapping):
            raise ValueError(f'{ENV_IAP_SKU_CATALOG_JSON} must decode to a JSON object')
        return cls.from_mapping(parsed, base=base)


DEFAULT_PRODUCT_CATALOG = ProductCatalogRegistry()
