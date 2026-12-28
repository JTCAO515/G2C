"""Unified eSIM supplier adapter contract, LPA/Apple universal-install helpers, and neutral copy guard.

All supplier copy must stay strictly neutral (standard international roaming descriptions only).
Adapters fail closed when credentials are missing and never fabricate prices or inventory.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import ipaddress
import math
import re
import time
from typing import Any, Callable, Literal, Mapping
from urllib.parse import quote, urlparse

import httpx

from ...currency import (
    THREE_DECIMAL_CURRENCIES,
    ZERO_DECIMAL_CURRENCIES,
    currency_exponent,
    currency_minor_multiplier,
    decimal_amount_to_minor,
    validate_currency,
)
from ...disclosure import Quote
from ...orders.pii_guard import assert_no_sensitive_data
from ...orders.state_machine import SupplierVerdict
from ...registry import FulfillmentMode, LegalEntity

CreditType = Literal['cash', 'non_withdrawable_credit']
ALLOWED_EXIT_REGIONS: frozenset[str] = frozenset(('HK', 'SG'))
APPLE_UNIVERSAL_INSTALL_BASE = 'https://esimsetup.apple.com/esim_qrcode_provisioning?carddata='
_CURRENCY_RE = re.compile(r'^[A-Z]{3}$')
_SMDP_HOST_RE = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$')
_LPA_TOKEN_RE = re.compile(r'^[A-Za-z0-9._:=-]{1,128}$')

# Neutral-copy compliance filter: blocks prohibited circumvention terminology in offer metadata.
_FORBIDDEN_COPY_RE = re.compile(
    r'(?i)(?:'
    r'翻墙|破墙|梯子|科学上网|绕过防火墙|穿墙|'
    r'\bvpn\b|bypass\s+gfw|great\s+firewall|circumvent\s+firewall|\bgfw\b|unblock\s+firewall'
    r')'
)

EXIT_REGION_LABELS: Mapping[str, tuple[str, str]] = {
    'HK': (
        'Hong Kong roaming exit (standard international roaming)',
        '香港漫游出口（标准国际漫游）',
    ),
    'SG': (
        'Singapore roaming exit (standard international roaming)',
        '新加坡漫游出口（标准国际漫游）',
    ),
}


class EsimSupplierError(RuntimeError):
    """Base error for eSIM supplier adapter operations."""


class SupplierNotConfiguredError(EsimSupplierError):
    """Raised when required supplier env credentials or base URL are missing (fail-closed)."""


class SupplierAuthError(EsimSupplierError):
    """Raised when supplier authentication or signature verification fails."""


class SupplierInsufficientBalanceError(EsimSupplierError):
    """Raised when the supplier prepaid/credit balance cannot cover an order."""


class SupplierTimeoutUnknownError(EsimSupplierError):
    """Raised when a provisioning request times out ambiguously (order must enter UNKNOWN)."""

    def __init__(self, message: str, *, supplier_order_id: str | None = None) -> None:
        super().__init__(message)
        self.supplier_order_id = supplier_order_id


class SupplierOfferNotFoundError(EsimSupplierError):
    """Raised when a requested offer/package ID does not exist or is no longer available."""


class SupplierActivationFailedError(EsimSupplierError):
    """Raised when a supplier explicitly rejects or fails eSIM activation/provisioning."""


class SupplierProtocolError(EsimSupplierError):
    """Raised on malformed, non-JSON, or unexpected supplier HTTP responses."""


class ForbiddenEsimCopyError(ValueError):
    """Raised when supplier copy contains prohibited non-neutral marketing wording."""


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def assert_neutral_esim_copy(text: str | None, *, context: str = 'esim_copy') -> None:
    """Reject non-neutral circumvention terminology without echoing the matched phrase."""
    if not text:
        return
    if _FORBIDDEN_COPY_RE.search(text):
        raise ForbiddenEsimCopyError(f'non-neutral wording forbidden in {context}')


def normalize_exit_region(exit_region: str | None) -> str | None:
    if exit_region is None or not exit_region.strip():
        return None
    code = exit_region.strip().upper()
    if code not in ALLOWED_EXIT_REGIONS:
        raise ValueError(f'unsupported roaming exit region: {code!r}; allowed: HK, SG')
    return code


def validate_lpa_activation_code(code: str) -> str:
    """Validate GSMA SGP.22 activation code format: LPA:1$<smdp>$<matching_id>[$<optional>]."""
    if not isinstance(code, str) or not code.startswith('LPA:1$'):
        raise SupplierProtocolError('invalid LPA activation code prefix')
    if any(ch.isspace() or ch in '&?#/' for ch in code):
        raise SupplierProtocolError('invalid characters in LPA activation code')
    parts = code.split('$')
    if len(parts) < 3 or len(parts) > 5:
        raise SupplierProtocolError('invalid LPA activation code segment count')
    smdp, matching_id = parts[1], parts[2]
    if not _SMDP_HOST_RE.fullmatch(smdp) or '.' not in smdp:
        raise SupplierProtocolError('invalid SM-DP+ host in LPA activation code')
    if not _LPA_TOKEN_RE.fullmatch(matching_id):
        raise SupplierProtocolError('invalid matching_id in LPA activation code')
    for extra in parts[3:]:
        if extra and not _LPA_TOKEN_RE.fullmatch(extra):
            raise SupplierProtocolError('invalid trailing token in LPA activation code')
    return code


def build_apple_universal_install_url(lpa_activation_code: str) -> str:
    """Build iOS 17.4+ universal eSIM installation URL from a validated LPA activation code."""
    validated = validate_lpa_activation_code(lpa_activation_code)
    return APPLE_UNIVERSAL_INSTALL_BASE + quote(validated, safe=':$')


def _is_loopback_host(hostname: str) -> bool:
    if hostname.lower() == 'localhost':
        return True
    try:
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


def validate_base_url(raw_url: str, *, allow_http_local: bool = False) -> str:
    """Enforce HTTPS base URL without userinfo, query or fragment."""
    cleaned = raw_url.strip().rstrip('/')
    if not cleaned:
        raise SupplierNotConfiguredError('supplier base URL is empty')
    parsed = urlparse(cleaned)
    hostname = parsed.hostname or ''
    if not hostname or parsed.username is not None or parsed.password is not None:
        raise SupplierNotConfiguredError('supplier base URL is invalid or contains userinfo')
    if parsed.query or parsed.fragment:
        raise SupplierNotConfiguredError('supplier base URL must not contain query or fragment')
    if parsed.scheme == 'https':
        return cleaned
    if allow_http_local and parsed.scheme == 'http' and _is_loopback_host(hostname):
        return cleaned
    raise SupplierNotConfiguredError('supplier base URL must use HTTPS')


def decimal_to_minor(
    amount: Decimal | str | int | float,
    *,
    currency: str,
    divisor: int = 1,
) -> int:
    """Convert decimal currency amount (optionally divided by supplier scale) to ISO-4217 integer minor units."""
    try:
        return decimal_amount_to_minor(amount, currency=currency, divisor=divisor)
    except ValueError as exc:
        raise SupplierProtocolError(str(exc)) from exc


def request_idempotent_with_retry(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    headers: Mapping[str, str] | None = None,
    params: Mapping[str, Any] | None = None,
    content: bytes | None = None,
    json_body: Any = None,
    timeout: float = 10.0,
    max_retries: int = 2,
    backoff_seconds: float = 0.05,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> httpx.Response:
    """Retry strictly idempotent/read-only HTTP calls on transient network/5xx errors."""
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            response = client.request(
                method,
                url,
                headers=headers,
                params=params,
                content=content,
                json=json_body,
                timeout=timeout,
            )
        except (httpx.ConnectError, httpx.TimeoutException, httpx.RemoteProtocolError) as exc:
            last_exc = exc
            if attempt >= max_retries:
                raise SupplierProtocolError('supplier network error after retries') from exc
            if backoff_seconds > 0:
                sleep_fn(backoff_seconds * (2 ** attempt))
            continue
        if response.status_code in (502, 503, 504) and attempt < max_retries:
            if backoff_seconds > 0:
                sleep_fn(backoff_seconds * (2 ** attempt))
            continue
        return response
    raise SupplierProtocolError('supplier request failed') from last_exc


@dataclass(frozen=True)
class DeviceCompatibility:
    requires_esim_capable: bool = True
    requires_carrier_unlocked: bool = True
    excludes_cn_mainland_hardware: bool = True
    min_ios_version_for_universal_install: str = '17.4'
    notes_en: str = (
        'Requires an eSIM-capable, carrier-unlocked device. Mainland China iPhone models '
        'generally do not include hardware eSIM support.'
    )
    notes_zh: str = (
        '需支持 eSIM 且无运营商网络锁的设备；中国大陆行货 iPhone 通常不支持硬件 eSIM。'
    )

    def to_dict(self) -> dict[str, object]:
        return {
            'requires_esim_capable': self.requires_esim_capable,
            'requires_carrier_unlocked': self.requires_carrier_unlocked,
            'excludes_cn_mainland_hardware': self.excludes_cn_mainland_hardware,
            'min_ios_version_for_universal_install': self.min_ios_version_for_universal_install,
            'notes_en': self.notes_en,
            'notes_zh': self.notes_zh,
        }


DEFAULT_ESIM_COMPATIBILITY = DeviceCompatibility()


@dataclass(frozen=True)
class EsimOffer:
    offer_id: str
    supplier_id: str
    mode: FulfillmentMode
    mor_entity: str
    name: str
    data_gb: float
    days: int
    price_minor: int
    currency: str
    roaming_exit_region: str | None
    quoted_at: datetime
    expires_at: datetime
    cancellation_summary: str
    coverage_regions: tuple[str, ...] = ('CN',)
    network_note: str = 'Standard international roaming data plan.'
    credit_type: CreditType | None = None
    compatibility: DeviceCompatibility = field(default_factory=DeviceCompatibility)
    verified_status: Literal['verified', 'unknown'] = 'unknown'
    verified_source: str | None = None
    verified_at: datetime | None = None

    def __post_init__(self) -> None:
        assert_neutral_esim_copy(self.name, context='esim_offer.name')
        assert_neutral_esim_copy(self.network_note, context='esim_offer.network_note')
        assert_neutral_esim_copy(self.cancellation_summary, context='esim_offer.cancellation_summary')
        assert_no_sensitive_data(self.name, context='esim_offer.name')
        assert_no_sensitive_data(self.network_note, context='esim_offer.network_note')
        if self.roaming_exit_region is not None:
            normalize_exit_region(self.roaming_exit_region)
        validate_currency(self.currency)
        if type(self.price_minor) is not int or self.price_minor < 0:
            raise ValueError('price_minor must be a non-negative integer')
        if type(self.days) is not int or self.days <= 0:
            raise ValueError('days must be a positive integer')
        if (
            not isinstance(self.data_gb, (int, float))
            or isinstance(self.data_gb, bool)
            or not math.isfinite(self.data_gb)
            or self.data_gb <= 0
        ):
            raise ValueError('data_gb must be a finite positive number')

    @property
    def roaming_exit_label_en(self) -> str | None:
        if self.roaming_exit_region is None:
            return None
        return EXIT_REGION_LABELS[self.roaming_exit_region][0]

    @property
    def roaming_exit_label_zh(self) -> str | None:
        if self.roaming_exit_region is None:
            return None
        return EXIT_REGION_LABELS[self.roaming_exit_region][1]

    def to_quote(self, *, legal_entity: LegalEntity, quote_id: str | None = None) -> Quote:
        return Quote(
            quote_id=quote_id or f'q_{self.supplier_id}_{self.offer_id}',
            supplier_id=self.supplier_id,
            mor_entity=self.mor_entity,
            seller_name=self.mor_entity,
            legal_entity=legal_entity,
            mode=self.mode,
            product_type='esim',
            bundle_category='connectivity',
            amount_minor=self.price_minor,
            taxes_and_fees_minor=0,
            currency=self.currency,
            quoted_at=self.quoted_at,
            expires_at=self.expires_at,
            cancellation_summary=self.cancellation_summary,
            verified_status=self.verified_status,
            verified_source=self.verified_source,
            verified_at=self.verified_at,
        )

    def to_dict(self, *, quote_id: str | None = None) -> dict[str, object]:
        return {
            'offer_id': self.offer_id,
            'quote_id': quote_id,
            'supplier_id': self.supplier_id,
            'mode': self.mode,
            'mor_entity': self.mor_entity,
            'name': self.name,
            'data_gb': self.data_gb,
            'days': self.days,
            'price_minor': self.price_minor,
            'currency': self.currency,
            'coverage_regions': list(self.coverage_regions),
            'roaming_exit_region': self.roaming_exit_region,
            'roaming_exit_label_en': self.roaming_exit_label_en,
            'roaming_exit_label_zh': self.roaming_exit_label_zh,
            'network_note': self.network_note,
            'credit_type': self.credit_type,
            'compatibility': self.compatibility.to_dict(),
            'quoted_at': self.quoted_at.astimezone(timezone.utc).isoformat(),
            'expires_at': self.expires_at.astimezone(timezone.utc).isoformat(),
            'cancellation_summary': self.cancellation_summary,
            'verified_status': self.verified_status,
        }


@dataclass(frozen=True)
class EsimProvisionResult:
    supplier_id: str
    supplier_order_id: str
    order_id: str
    status: Literal['confirmed', 'pending', 'unknown', 'failed']
    lpa_activation_code: str | None = None
    apple_universal_install_url: str | None = None
    iccid: str | None = None
    roaming_exit_region: str | None = None
    credit_type: CreditType | None = None
    credit_used_minor: int = 0
    currency: str = 'USD'
    compatibility: DeviceCompatibility = field(default_factory=DeviceCompatibility)
    raw_status: str = ''
    error_code: str | None = None

    def to_entitlement_payload(self) -> dict[str, object]:
        payload: dict[str, object] = {
            'supplier_id': self.supplier_id,
            'supplier_order_id': self.supplier_order_id,
            'status': self.status,
            'lpa_activation_code': self.lpa_activation_code,
            'apple_universal_install_url': self.apple_universal_install_url,
            'iccid': self.iccid,
            'roaming_exit_region': self.roaming_exit_region,
            'credit_type': self.credit_type,
            'credit_used_minor': self.credit_used_minor,
            'currency': self.currency,
            'device_compatibility': self.compatibility.to_dict(),
        }
        assert_no_sensitive_data(payload, context='esim_provision.entitlement_payload')
        return payload


@dataclass(frozen=True)
class EsimOrderStatusResult:
    supplier_id: str
    supplier_order_id: str
    verdict: SupplierVerdict
    activation_status: str
    lpa_activation_code: str | None = None
    apple_universal_install_url: str | None = None
    iccid: str | None = None
    data_remaining_mb: int | None = None
    credit_type: CreditType | None = None


@dataclass(frozen=True)
class EsimRefundResult:
    supplier_id: str
    supplier_order_id: str
    status: Literal['refunded', 'cancelled', 'pending', 'rejected']
    refunded_amount_minor: int
    currency: str
    credit_type: CreditType | None = None
    reason: str = ''


class EsimSupplierAdapter(ABC):
    """Unified interface for all ADR-0018 eSIM suppliers."""

    supplier_id: str
    mode: FulfillmentMode
    mor_entity: str

    @abstractmethod
    def search_offers(
        self,
        *,
        days: int,
        data_gb_min: float,
        currency: str = 'USD',
        exit_region: str | None = None,
    ) -> list[EsimOffer]: ...

    @abstractmethod
    def quote_offer(self, offer_id: str, *, currency: str = 'USD') -> EsimOffer: ...

    @abstractmethod
    def provision_order(
        self,
        order_id: str,
        offer_id: str,
        idempotency_key: str,
    ) -> EsimProvisionResult: ...

    @abstractmethod
    def get_order_status(self, supplier_order_id: str) -> EsimOrderStatusResult: ...

    def lookup_order_by_client_reference(
        self,
        *,
        order_id: str,
        idempotency_key: str,
    ) -> EsimOrderStatusResult | None:
        """Reverse-lookup an UNKNOWN timeout order by platform business reference when supplier_order_id is absent.

        Returns None when the supplier API does not support reverse-lookup by platform reference
        (callers must then enqueue the order into the manual follow-up queue).
        """
        return None

    @abstractmethod
    def cancel_or_refund(self, supplier_order_id: str) -> EsimRefundResult: ...


def filter_offers(
    offers: list[EsimOffer],
    *,
    days: int,
    data_gb_min: float,
    currency: str,
    exit_region: str | None = None,
) -> list[EsimOffer]:
    if type(days) is not int or days <= 0:
        raise ValueError('days must be a positive integer')
    if (
        not isinstance(data_gb_min, (int, float))
        or isinstance(data_gb_min, bool)
        or not math.isfinite(data_gb_min)
        or data_gb_min < 0
    ):
        raise ValueError('data_gb_min must be a finite non-negative number')
    want_currency = validate_currency(currency)
    want_exit = normalize_exit_region(exit_region)
    matched = [
        offer for offer in offers
        if offer.currency == want_currency
        and offer.days >= days
        and offer.data_gb >= data_gb_min
        and (want_exit is None or offer.roaming_exit_region == want_exit)
    ]
    # Neutral deterministic sort: strictly by price ascending, days ascending, offer_id (zero commission bias).
    matched.sort(key=lambda o: (o.price_minor, o.days, o.offer_id))
    return matched


def extract_exit_region_from_text(text: str | None, *, raw_code: str | None = None) -> str | None:
    """Detect HK/SG standard roaming breakout region from structured supplier fields."""
    if raw_code:
        upper = raw_code.strip().upper()
        if upper in ALLOWED_EXIT_REGIONS:
            return upper
    if not text:
        return None
    upper_text = text.upper()
    if re.search(r'(?:^|[^A-Z])(HK|HONG\s*KONG)(?:[^A-Z]|$)', upper_text):
        return 'HK'
    if re.search(r'(?:^|[^A-Z])(SG|SINGAPORE)(?:[^A-Z]|$)', upper_text):
        return 'SG'
    return None
