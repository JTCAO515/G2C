"""SF Express logistics adapters: domestic luggage delivery + international parcel export.

Environment variables (all required in production; strictly fail-closed when missing):
  - CJ_SF_PARTNER_ID
  - CJ_SF_CHECKWORD
  - CJ_SF_MONTHLY_CARD_NO
  - CJ_SF_BASE_URL (HTTPS required; no fabricated default host)

ADR-0018 & Wave C3a hard guardrails (``legal_entity='CN_GZ'``, ``mode='L3'``, ``mor_entity='G2C_CN_GZ'``):
  1. Domestic luggage delivery (hotel <-> airport / cross-city):
     - Mandatory ``sender_handover_note`` and ``receiver_handover_note`` describing hotel front-desk
       or airport counter handover (NO room numbers).
     - Strict hard check: ``promised_delivery_at < checkout_at`` (equal or later is rejected before
       any upstream call).
  2. Zero room numbers, passport numbers, payment card PANs, or CVVs in ANY waybill field or note
     (combines ``pii_guard.assert_no_sensitive_data`` with dedicated room-number detection).
  3. International parcel export:
     - Destination ISO-2 country code (must not be ``CN``), positive weight_kg, declared category,
       declared value + ISO currency, item description, and transit estimate days.
  4. Mutating order/cancel requests on 5xx or timeout NEVER blind-retry — they raise
     ``SupplierTimeoutUnknownError`` so orders transition to ``UNKNOWN``.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import math
import os
import re
import threading
import time
from typing import Any, Callable, Literal, Mapping
from urllib.parse import quote

import httpx

from ...disclosure import Quote
from ...orders.pii_guard import SensitiveDataError, assert_no_sensitive_data
from ...orders.state_machine import SupplierVerdict
from ...registry import ProductType
from ..esim.base import (
    SupplierAuthError,
    SupplierNotConfiguredError,
    SupplierProtocolError,
    SupplierTimeoutUnknownError,
    request_idempotent_with_retry,
    utc_now,
    validate_base_url,
    validate_currency,
)

ENV_PARTNER_ID = 'CJ_SF_PARTNER_ID'
ENV_CHECKWORD = 'CJ_SF_CHECKWORD'
ENV_MONTHLY_CARD_NO = 'CJ_SF_MONTHLY_CARD_NO'
ENV_BASE_URL = 'CJ_SF_BASE_URL'

LEGAL_ENTITY = 'CN_GZ'
MOR_ENTITY = 'G2C_CN_GZ'
SUPPLIER_ID_DOMESTIC = 'sf_express_domestic'
SUPPLIER_ID_INTERNATIONAL = 'sf_international'
_QUOTE_TTL = timedelta(minutes=20)
_COUNTRY_ISO2_RE = re.compile(r'^[A-Z]{2}$')
_MAX_WEIGHT_KG = 70.0

_CAMEL_BOUNDARY_1 = re.compile(r'([A-Z]+)([A-Z][a-z])')
_CAMEL_BOUNDARY_2 = re.compile(r'([a-z0-9])([A-Z])')

_ROOM_KEY_RE = re.compile(
    r'(?i)(?:^|[_.\s-])(?:'
    r'(?:guest_?|hotel_?)?(?:room|rm|suite)(?:_?(?:no|num|number))?'
    r'|ste_?(?:no|num|number)'
    r')(?:$|[_.\s-])|房号|房间号|客房号|房间|客房|套房'
)
_ROOM_VALUE_RE = re.compile(
    r'(?i)(?:'
    r'(?<![A-Za-z0-9])(?:room|rm|suite|ste)\.?\s*(?:_?(?:no\.?|number)|#)?\s*[:=#：]?\s*\d{1,5}[A-Za-z]?(?![A-Za-z0-9])|'
    r'(?<!\d)\d{1,5}[A-Za-z]?\s*(?:room|rm|suite|ste)(?![A-Za-z0-9])|'
    r'(?:房号|房间号|客房号|房间|客房|套房号|套房)\s*[:=#：]?\s*[A-Za-z0-9-]{1,10}|'
    r'(?<!\d)\d{1,5}\s*(?:号房|房|室)(?![A-Za-z0-9])'
    r')'
)

_TRANSIT_DAYS_BY_DEST: Mapping[str, tuple[int, int]] = {
    'HK': (2, 3),
    'MO': (2, 3),
    'TW': (3, 5),
    'JP': (3, 5),
    'KR': (3, 5),
    'SG': (3, 5),
    'MY': (4, 6),
    'AU': (5, 8),
    'US': (5, 8),
    'CA': (5, 9),
    'GB': (5, 8),
    'DE': (5, 9),
    'FR': (5, 9),
}
MockLogisticsScenario = Literal['success', 'timeout_unknown', 'rejected']


class LogisticsError(RuntimeError):
    """Base error for SF Express logistics operations."""


class DeliveryWindowViolationError(LogisticsError, ValueError):
    """Raised when domestic luggage ``promised_delivery_at`` is not strictly earlier than ``checkout_at``."""


class LogisticsPiiError(SensitiveDataError):
    """Raised when room numbers, passport numbers, PANs, or CVVs appear in logistics payloads."""


class LogisticsValidationError(LogisticsError, ValueError):
    """Raised when logistics shipment fields are missing or invalid."""


class LogisticsOrderRejectedError(LogisticsError):
    """Raised when SF Express explicitly rejects an order (non-5xx 4xx)."""


def _require_aware_utc(value: datetime, field_name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise LogisticsValidationError(f'{field_name} must be a timezone-aware datetime')
    return value.astimezone(timezone.utc)


def _require_non_blank(value: object, field_name: str, *, max_len: int = 300) -> str:
    if not isinstance(value, str) or not value.strip():
        raise LogisticsValidationError(f'{field_name} is required')
    cleaned = value.strip()
    if len(cleaned) > max_len:
        raise LogisticsValidationError(f'{field_name} must be <= {max_len} characters')
    return cleaned


def _require_strict_int(value: object, field_name: str, *, min_value: int = 0, max_value: int | None = None) -> int:
    if type(value) is not int:
        raise LogisticsValidationError(f'{field_name} must be an integer')
    if value < min_value:
        raise LogisticsValidationError(f'{field_name} must be >= {min_value}')
    if max_value is not None and value > max_value:
        raise LogisticsValidationError(f'{field_name} must be <= {max_value}')
    return value


def _encode_path_segment(value: str, field_name: str) -> str:
    if not isinstance(value, str):
        raise LogisticsValidationError(f'{field_name} must be a string')
    cleaned = value.strip()
    if (
        not cleaned
        or value != cleaned
        or cleaned in ('.', '..')
        or '/' in cleaned
        or '\\' in cleaned
        or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value)
    ):
        raise LogisticsValidationError(f'invalid {field_name}')
    return quote(cleaned, safe='')


def _is_room_key(key_str: str) -> bool:
    raw = key_str.strip()
    snake = _CAMEL_BOUNDARY_2.sub(r'\1_\2', _CAMEL_BOUNDARY_1.sub(r'\1_\2', raw)).lower()
    lower = raw.lower()
    return bool(_ROOM_KEY_RE.search(lower)) or bool(_ROOM_KEY_RE.search(snake))


def _check_room_number_in_text(text: str, *, context: str) -> None:
    if _ROOM_VALUE_RE.search(text):
        raise LogisticsPiiError(f'room_number forbidden in {context}')


def assert_no_logistics_prohibited_data(value: Any, *, context: str = 'sf_logistics') -> None:
    """Reject passport/PAN/CVV (via ``pii_guard``) AND hotel room numbers without echoing secrets."""
    try:
        assert_no_sensitive_data(value, context=context)
    except SensitiveDataError as exc:
        raise LogisticsPiiError(str(exc)) from exc

    if isinstance(value, str):
        _check_room_number_in_text(value, context=context)
        return
    if isinstance(value, (bytes, bytearray, memoryview)):
        decoded = bytes(value).decode('utf-8', errors='replace')
        _check_room_number_in_text(decoded, context=context)
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            key_str = (
                bytes(key).decode('utf-8', errors='replace')
                if isinstance(key, (bytes, bytearray, memoryview))
                else str(key)
            )
            if _is_room_key(key_str):
                raise LogisticsPiiError(f'room_number key forbidden in {context}: {key_str.lower()}')
            _check_room_number_in_text(key_str, context=context)
            assert_no_logistics_prohibited_data(item, context=f'{context}.{key_str.lower()}')
        return
    if isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            assert_no_logistics_prohibited_data(item, context=context)


def sign_sf_request(*, partner_id: str, checkword: str, timestamp: str, msg_data: str) -> str:
    """HMAC-SHA256 request signer for SF Express Open Platform gateway slot.

    Note: Legacy SF Open Platform v2 endpoints requiring URL-encoded MD5 ``msgDigest`` should
    be isolated strictly inside this gateway adapter layer once live credentials are issued.
    """
    payload = f'{timestamp}{partner_id}{msg_data}'.encode('utf-8')
    return hmac.new(checkword.encode('utf-8'), payload, hashlib.sha256).hexdigest()


@dataclass(frozen=True)
class DomesticLuggageRequest:
    """Domestic hotel <-> airport or cross-city luggage delivery request (CN_GZ)."""

    origin_city: str
    destination_city: str
    sender_location_name: str
    receiver_location_name: str
    sender_handover_note: str
    receiver_handover_note: str
    bag_count: int
    total_weight_kg: float
    pickup_at: datetime
    promised_delivery_at: datetime
    checkout_at: datetime
    remark: str = ''
    currency: str = 'CNY'
    extra_fields: Mapping[str, Any] | None = None

    def __post_init__(self) -> None:
        origin_city = _require_non_blank(self.origin_city, 'origin_city', max_len=64)
        dest_city = _require_non_blank(self.destination_city, 'destination_city', max_len=64)
        sender_loc = _require_non_blank(self.sender_location_name, 'sender_location_name', max_len=160)
        receiver_loc = _require_non_blank(self.receiver_location_name, 'receiver_location_name', max_len=160)
        sender_note = _require_non_blank(self.sender_handover_note, 'sender_handover_note', max_len=300)
        receiver_note = _require_non_blank(self.receiver_handover_note, 'receiver_handover_note', max_len=300)
        remark = self.remark.strip() if isinstance(self.remark, str) else ''
        if len(remark) > 300:
            raise LogisticsValidationError('remark must be <= 300 characters')
        _require_strict_int(self.bag_count, 'bag_count', min_value=1, max_value=20)
        if (
            isinstance(self.total_weight_kg, bool)
            or not isinstance(self.total_weight_kg, (int, float))
            or not math.isfinite(self.total_weight_kg)
            or self.total_weight_kg <= 0
            or self.total_weight_kg > _MAX_WEIGHT_KG
        ):
            raise LogisticsValidationError(f'total_weight_kg must be finite in (0, {_MAX_WEIGHT_KG}]')
        pickup_utc = _require_aware_utc(self.pickup_at, 'pickup_at')
        promised_utc = _require_aware_utc(self.promised_delivery_at, 'promised_delivery_at')
        checkout_utc = _require_aware_utc(self.checkout_at, 'checkout_at')
        if promised_utc <= pickup_utc:
            raise LogisticsValidationError('promised_delivery_at must be after pickup_at')
        # HARD CHECK: promised delivery MUST be strictly before hotel checkout time.
        if promised_utc >= checkout_utc:
            raise DeliveryWindowViolationError(
                'promised_delivery_at must be strictly earlier than checkout_at; refusing luggage order'
            )
        clean_currency = validate_currency(self.currency)
        payload_to_scan: dict[str, Any] = {
            'origin_city': origin_city,
            'destination_city': dest_city,
            'sender_location_name': sender_loc,
            'receiver_location_name': receiver_loc,
            'sender_handover_note': sender_note,
            'receiver_handover_note': receiver_note,
            'remark': remark,
        }
        if self.extra_fields:
            payload_to_scan['extra_fields'] = dict(self.extra_fields)
        assert_no_logistics_prohibited_data(payload_to_scan, context='sf_domestic_luggage')

        object.__setattr__(self, 'origin_city', origin_city)
        object.__setattr__(self, 'destination_city', dest_city)
        object.__setattr__(self, 'sender_location_name', sender_loc)
        object.__setattr__(self, 'receiver_location_name', receiver_loc)
        object.__setattr__(self, 'sender_handover_note', sender_note)
        object.__setattr__(self, 'receiver_handover_note', receiver_note)
        object.__setattr__(self, 'remark', remark)
        object.__setattr__(self, 'pickup_at', pickup_utc)
        object.__setattr__(self, 'promised_delivery_at', promised_utc)
        object.__setattr__(self, 'checkout_at', checkout_utc)
        object.__setattr__(self, 'currency', clean_currency)

    def to_payload(self, *, monthly_card_no: str) -> dict[str, Any]:
        return {
            'service_code': 'LUGGAGE_DOMESTIC',
            'monthly_card_no': monthly_card_no,
            'origin_city': self.origin_city,
            'destination_city': self.destination_city,
            'sender_location_name': self.sender_location_name,
            'receiver_location_name': self.receiver_location_name,
            'sender_handover_note': self.sender_handover_note,
            'receiver_handover_note': self.receiver_handover_note,
            'bag_count': self.bag_count,
            'total_weight_kg': self.total_weight_kg,
            'pickup_at': self.pickup_at.isoformat(),
            'promised_delivery_at': self.promised_delivery_at.isoformat(),
            'checkout_at': self.checkout_at.isoformat(),
            'remark': self.remark,
            'currency': self.currency,
        }


@dataclass(frozen=True)
class InternationalParcelRequest:
    """International parcel export request shipped from mainland China home (CN_GZ)."""

    origin_city: str
    destination_country: str
    weight_kg: float
    declared_category: str
    item_description: str
    declared_value_minor: int
    currency: str = 'CNY'
    sender_handover_note: str = ''
    remark: str = ''
    extra_fields: Mapping[str, Any] | None = None

    def __post_init__(self) -> None:
        origin_city = _require_non_blank(self.origin_city, 'origin_city', max_len=64)
        if not isinstance(self.destination_country, str):
            raise LogisticsValidationError('destination_country is required')
        dest = self.destination_country.strip().upper()
        if not _COUNTRY_ISO2_RE.fullmatch(dest) or dest == 'CN':
            raise LogisticsValidationError('destination_country must be a non-CN 2-letter ISO country code')
        if (
            isinstance(self.weight_kg, bool)
            or not isinstance(self.weight_kg, (int, float))
            or not math.isfinite(self.weight_kg)
            or self.weight_kg <= 0
            or self.weight_kg > _MAX_WEIGHT_KG
        ):
            raise LogisticsValidationError(f'weight_kg must be finite in (0, {_MAX_WEIGHT_KG}]')
        category = _require_non_blank(self.declared_category, 'declared_category', max_len=80)
        description = _require_non_blank(self.item_description, 'item_description', max_len=300)
        _require_strict_int(self.declared_value_minor, 'declared_value_minor', min_value=0)
        clean_currency = validate_currency(self.currency)
        sender_note = self.sender_handover_note.strip() if isinstance(self.sender_handover_note, str) else ''
        remark = self.remark.strip() if isinstance(self.remark, str) else ''
        if len(sender_note) > 300 or len(remark) > 300:
            raise LogisticsValidationError('sender_handover_note and remark must be <= 300 characters')
        scan_payload: dict[str, Any] = {
            'origin_city': origin_city,
            'destination_country': dest,
            'declared_category': category,
            'item_description': description,
            'sender_handover_note': sender_note,
            'remark': remark,
        }
        if self.extra_fields:
            scan_payload['extra_fields'] = dict(self.extra_fields)
        assert_no_logistics_prohibited_data(scan_payload, context='sf_international_parcel')

        object.__setattr__(self, 'origin_city', origin_city)
        object.__setattr__(self, 'destination_country', dest)
        object.__setattr__(self, 'declared_category', category)
        object.__setattr__(self, 'item_description', description)
        object.__setattr__(self, 'currency', clean_currency)
        object.__setattr__(self, 'sender_handover_note', sender_note)
        object.__setattr__(self, 'remark', remark)

    def to_payload(self, *, monthly_card_no: str) -> dict[str, Any]:
        return {
            'service_code': 'INTL_PARCEL_EXPORT',
            'monthly_card_no': monthly_card_no,
            'origin_city': self.origin_city,
            'destination_country': self.destination_country,
            'weight_kg': self.weight_kg,
            'declared_category': self.declared_category,
            'item_description': self.item_description,
            'declared_value_minor': self.declared_value_minor,
            'currency': self.currency,
            'sender_handover_note': self.sender_handover_note,
            'remark': self.remark,
        }


@dataclass(frozen=True)
class LogisticsQuote:
    quote_id: str
    supplier_id: str
    product_type: ProductType
    legal_entity: Literal['CN_GZ']
    mor_entity: str
    amount_minor: int
    currency: str
    estimated_transit_days_min: int
    estimated_transit_days_max: int
    quoted_at: datetime
    expires_at: datetime
    cancellation_summary: str
    destination_country: str = 'CN'
    promised_delivery_at: datetime | None = None
    checkout_at: datetime | None = None

    def __post_init__(self) -> None:
        _require_strict_int(self.amount_minor, 'amount_minor', min_value=0)
        validate_currency(self.currency)
        _require_strict_int(self.estimated_transit_days_min, 'estimated_transit_days_min', min_value=0)
        _require_strict_int(self.estimated_transit_days_max, 'estimated_transit_days_max', min_value=0)
        if self.estimated_transit_days_max < self.estimated_transit_days_min:
            raise LogisticsValidationError('estimated_transit_days_max must be >= estimated_transit_days_min')

    def to_quote(self) -> Quote:
        return Quote(
            quote_id=self.quote_id,
            supplier_id=self.supplier_id,
            mor_entity=self.mor_entity,
            seller_name=self.mor_entity,
            legal_entity=self.legal_entity,
            mode='L3',
            product_type=self.product_type,
            bundle_category='logistics',
            amount_minor=self.amount_minor,
            taxes_and_fees_minor=0,
            currency=self.currency,
            quoted_at=self.quoted_at,
            expires_at=self.expires_at,
            cancellation_summary=self.cancellation_summary,
            verified_status='unknown',
        )

    def to_dict(self) -> dict[str, object]:
        return {
            'quote_id': self.quote_id,
            'supplier_id': self.supplier_id,
            'product_type': self.product_type,
            'legal_entity': self.legal_entity,
            'mor_entity': self.mor_entity,
            'amount_minor': self.amount_minor,
            'currency': self.currency,
            'destination_country': self.destination_country,
            'estimated_transit_days_min': self.estimated_transit_days_min,
            'estimated_transit_days_max': self.estimated_transit_days_max,
            'promised_delivery_at': self.promised_delivery_at.isoformat() if self.promised_delivery_at else None,
            'checkout_at': self.checkout_at.isoformat() if self.checkout_at else None,
            'quoted_at': self.quoted_at.isoformat(),
            'expires_at': self.expires_at.isoformat(),
            'cancellation_summary': self.cancellation_summary,
        }


@dataclass(frozen=True)
class LogisticsWaybillResult:
    supplier_id: str
    product_type: ProductType
    waybill_no: str
    order_id: str
    legal_entity: Literal['CN_GZ']
    mor_entity: str
    status: Literal['confirmed', 'pending', 'unknown', 'failed']
    amount_minor: int
    currency: str
    estimated_transit_days_min: int
    estimated_transit_days_max: int


@dataclass(frozen=True)
class LogisticsStatusResult:
    supplier_id: str
    waybill_no: str
    verdict: SupplierVerdict
    raw_status: str


@dataclass(frozen=True)
class LogisticsCancelResult:
    supplier_id: str
    waybill_no: str
    status: Literal['cancelled', 'rejected', 'pending']
    refunded_amount_minor: int
    currency: str
    reason: str = ''


def estimate_international_transit_days(destination_country: str) -> tuple[int, int]:
    return _TRANSIT_DAYS_BY_DEST.get(destination_country.strip().upper(), (6, 12))


class SfExpressAdapter:
    """Production SF Express adapter for CN_GZ domestic luggage & international export (fail-closed)."""

    legal_entity: Literal['CN_GZ'] = LEGAL_ENTITY
    mor_entity = MOR_ENTITY

    def __init__(
        self,
        *,
        env: Mapping[str, str] | None = None,
        http_client: httpx.Client | None = None,
        timeout_seconds: float = 10.0,
        max_retries: int = 2,
        backoff_seconds: float = 0.05,
        allow_http_local: bool = False,
        clock: Callable[[], datetime] = utc_now,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._env = os.environ if env is None else env
        self._http_client = http_client
        self._timeout = timeout_seconds
        self._max_retries = max_retries
        self._backoff = backoff_seconds
        self._allow_http_local = allow_http_local
        self._clock = clock
        self._sleep = sleep_fn

    def _credentials(self) -> tuple[str, str, str, str]:
        partner_id = (self._env.get(ENV_PARTNER_ID) or '').strip()
        checkword = (self._env.get(ENV_CHECKWORD) or '').strip()
        monthly_card_no = (self._env.get(ENV_MONTHLY_CARD_NO) or '').strip()
        raw_base_url = (self._env.get(ENV_BASE_URL) or '').strip()
        if not partner_id or not checkword or not monthly_card_no or not raw_base_url:
            raise SupplierNotConfiguredError(
                'sf_express not configured: set CJ_SF_PARTNER_ID, CJ_SF_CHECKWORD, '
                'CJ_SF_MONTHLY_CARD_NO, and CJ_SF_BASE_URL'
            )
        base_url = validate_base_url(raw_base_url, allow_http_local=self._allow_http_local)
        return partner_id, checkword, monthly_card_no, base_url

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: Mapping[str, Any] | None = None,
        extra_headers: Mapping[str, str] | None = None,
        idempotent_read: bool,
    ) -> httpx.Response:
        partner_id, checkword, _, base_url = self._credentials()
        ts = str(int(self._clock().timestamp()))
        msg_data = json.dumps(json_body, separators=(',', ':'), sort_keys=True) if json_body is not None else ''
        digest = sign_sf_request(partner_id=partner_id, checkword=checkword, timestamp=ts, msg_data=msg_data)
        headers = {
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'X-SF-Partner-Id': partner_id,
            'X-SF-Timestamp': ts,
            'X-SF-Signature': digest,
        }
        if extra_headers:
            headers.update(extra_headers)
        content = msg_data.encode('utf-8') if json_body is not None else None
        url = f'{base_url}{path}'

        def _exec(client: httpx.Client) -> httpx.Response:
            if idempotent_read:
                return request_idempotent_with_retry(
                    client,
                    method,
                    url,
                    headers=headers,
                    content=content,
                    timeout=self._timeout,
                    max_retries=self._max_retries,
                    backoff_seconds=self._backoff,
                    sleep_fn=self._sleep,
                )
            try:
                return client.request(method, url, headers=headers, content=content, timeout=self._timeout)
            except httpx.ConnectError as exc:
                raise SupplierProtocolError('sf_express connection failed before transmission') from exc
            except (httpx.TimeoutException, httpx.RemoteProtocolError, httpx.NetworkError) as exc:
                raise SupplierTimeoutUnknownError(
                    'sf_express request timed out; order must enter UNKNOWN for reconciliation'
                ) from exc

        if self._http_client is not None:
            return _exec(self._http_client)
        with httpx.Client() as client:
            return _exec(client)

    def _parse_quote(
        self,
        resp: httpx.Response,
        *,
        supplier_id: str,
        product_type: ProductType,
        expected_currency: str,
        destination_country: str,
        promised_delivery_at: datetime | None = None,
        checkout_at: datetime | None = None,
    ) -> LogisticsQuote:
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'sf_express unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 400:
            raise SupplierProtocolError(f'sf_express quote error (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('sf_express quote response is not JSON') from exc
        if not isinstance(body, Mapping):
            raise SupplierProtocolError('sf_express quote response must be an object')
        amount_minor = body.get('amount_minor')
        if type(amount_minor) is not int or amount_minor < 0:
            raise SupplierProtocolError('sf_express quote invalid amount_minor')
        try:
            currency = validate_currency(str(body.get('currency') or expected_currency))
        except ValueError as exc:
            raise SupplierProtocolError(f'sf_express quote invalid currency: {exc}') from exc
        if currency != expected_currency:
            raise SupplierProtocolError('sf_express quote currency mismatch')
        quote_id = str(body.get('quote_id') or '').strip()
        if not quote_id:
            raise SupplierProtocolError('sf_express quote missing quote_id')
        now = self._clock().astimezone(timezone.utc)
        d_min = body.get('estimated_transit_days_min', 0)
        d_max = body.get('estimated_transit_days_max', d_min)
        try:
            return LogisticsQuote(
                quote_id=quote_id,
                supplier_id=supplier_id,
                product_type=product_type,
                legal_entity=LEGAL_ENTITY,
                mor_entity=MOR_ENTITY,
                amount_minor=amount_minor,
                currency=currency,
                estimated_transit_days_min=d_min,
                estimated_transit_days_max=d_max,
                quoted_at=now,
                expires_at=now + _QUOTE_TTL,
                cancellation_summary='Free cancellation before courier pickup.',
                destination_country=destination_country,
                promised_delivery_at=promised_delivery_at,
                checkout_at=checkout_at,
            )
        except (LogisticsValidationError, ValueError) as exc:
            raise SupplierProtocolError(f'sf_express quote malformed response: {exc}') from exc

    def _parse_waybill(
        self,
        resp: httpx.Response,
        *,
        order_id: str,
        supplier_id: str,
        product_type: ProductType,
        expected_currency: str,
    ) -> LogisticsWaybillResult:
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'sf_express order unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 500:
            raise SupplierTimeoutUnknownError(
                f'sf_express order upstream error (HTTP {resp.status_code}); order must enter UNKNOWN'
            )
        if resp.status_code >= 400:
            raise LogisticsOrderRejectedError(f'sf_express order rejected (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('sf_express order response is not JSON') from exc
        if not isinstance(body, Mapping):
            raise SupplierProtocolError('sf_express order response must be an object')
        waybill_no = str(body.get('waybill_no') or '').strip()
        if not waybill_no:
            raise SupplierProtocolError('sf_express order response missing waybill_no')
        assert_no_logistics_prohibited_data(waybill_no, context='sf_waybill_no')
        if 'amount_minor' not in body:
            raise SupplierProtocolError('sf_express order response missing amount_minor')
        amount_minor = body.get('amount_minor')
        if type(amount_minor) is not int or amount_minor < 0:
            raise SupplierProtocolError('sf_express order invalid amount_minor')
        try:
            currency = validate_currency(str(body.get('currency') or expected_currency))
        except ValueError as exc:
            raise SupplierProtocolError(f'sf_express order invalid currency: {exc}') from exc
        if currency != expected_currency:
            raise SupplierProtocolError('sf_express order currency mismatch')
        d_min = body.get('estimated_transit_days_min', 0)
        d_max = body.get('estimated_transit_days_max', 0)
        if type(d_min) is not int or d_min < 0 or type(d_max) is not int or d_max < d_min:
            raise SupplierProtocolError('sf_express order invalid transit days')
        raw_status = str(body.get('status') or '').strip().upper()
        if raw_status in ('CONFIRMED', 'OK', 'CREATED', 'PICKED_UP', 'IN_TRANSIT', 'DELIVERED'):
            status: Literal['confirmed', 'pending', 'unknown', 'failed'] = 'confirmed'
        elif raw_status in ('PENDING', 'PROCESSING'):
            status = 'pending'
        elif raw_status in ('FAILED', 'REJECTED', 'CANCELLED'):
            status = 'failed'
        else:
            status = 'unknown'
        return LogisticsWaybillResult(
            supplier_id=supplier_id,
            product_type=product_type,
            waybill_no=waybill_no,
            order_id=order_id,
            legal_entity=LEGAL_ENTITY,
            mor_entity=MOR_ENTITY,
            status=status,
            amount_minor=amount_minor,
            currency=currency,
            estimated_transit_days_min=d_min,
            estimated_transit_days_max=d_max,
        )

    def quote_domestic_luggage(self, req: DomesticLuggageRequest) -> LogisticsQuote:
        _, _, monthly_card_no, _ = self._credentials()
        resp = self._request(
            'POST',
            '/logistics/domestic/quote',
            json_body=req.to_payload(monthly_card_no=monthly_card_no),
            idempotent_read=True,
        )
        return self._parse_quote(
            resp,
            supplier_id=SUPPLIER_ID_DOMESTIC,
            product_type='luggage_delivery',
            expected_currency=req.currency,
            destination_country='CN',
            promised_delivery_at=req.promised_delivery_at,
            checkout_at=req.checkout_at,
        )

    def create_domestic_luggage_order(
        self,
        order_id: str,
        req: DomesticLuggageRequest,
        *,
        client_request_id: str,
    ) -> LogisticsWaybillResult:
        if not order_id or not order_id.strip() or not client_request_id or not client_request_id.strip():
            raise LogisticsValidationError('order_id and client_request_id are required')
        _, _, monthly_card_no, _ = self._credentials()
        payload = req.to_payload(monthly_card_no=monthly_card_no)
        payload['order_id'] = order_id
        resp = self._request(
            'POST',
            '/logistics/domestic/orders',
            json_body=payload,
            extra_headers={'Idempotency-Key': client_request_id.strip()},
            idempotent_read=False,
        )
        return self._parse_waybill(
            resp,
            order_id=order_id,
            supplier_id=SUPPLIER_ID_DOMESTIC,
            product_type='luggage_delivery',
            expected_currency=req.currency,
        )

    def quote_international_parcel(self, req: InternationalParcelRequest) -> LogisticsQuote:
        _, _, monthly_card_no, _ = self._credentials()
        resp = self._request(
            'POST',
            '/logistics/international/quote',
            json_body=req.to_payload(monthly_card_no=monthly_card_no),
            idempotent_read=True,
        )
        return self._parse_quote(
            resp,
            supplier_id=SUPPLIER_ID_INTERNATIONAL,
            product_type='parcel_export',
            expected_currency=req.currency,
            destination_country=req.destination_country,
        )

    def create_international_parcel_order(
        self,
        order_id: str,
        req: InternationalParcelRequest,
        *,
        client_request_id: str,
    ) -> LogisticsWaybillResult:
        if not order_id or not order_id.strip() or not client_request_id or not client_request_id.strip():
            raise LogisticsValidationError('order_id and client_request_id are required')
        _, _, monthly_card_no, _ = self._credentials()
        payload = req.to_payload(monthly_card_no=monthly_card_no)
        payload['order_id'] = order_id
        resp = self._request(
            'POST',
            '/logistics/international/orders',
            json_body=payload,
            extra_headers={'Idempotency-Key': client_request_id.strip()},
            idempotent_read=False,
        )
        return self._parse_waybill(
            resp,
            order_id=order_id,
            supplier_id=SUPPLIER_ID_INTERNATIONAL,
            product_type='parcel_export',
            expected_currency=req.currency,
        )

    def get_waybill_status(self, waybill_no: str) -> LogisticsStatusResult:
        self._credentials()
        encoded_wb = _encode_path_segment(waybill_no, 'waybill_no')
        resp = self._request('GET', f'/logistics/waybills/{encoded_wb}', idempotent_read=True)
        if resp.status_code == 404:
            return LogisticsStatusResult(
                supplier_id=SUPPLIER_ID_DOMESTIC,
                waybill_no=waybill_no,
                verdict='not_found',
                raw_status='not_found',
            )
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'sf_express status unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 400:
            raise SupplierProtocolError(f'sf_express status error (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('sf_express status response is not JSON') from exc
        raw = str((body or {}).get('status') or '').strip().lower() if isinstance(body, Mapping) else ''
        verdict = 'confirmed' if raw in ('confirmed', 'picked_up', 'in_transit', 'delivered') else (
            'failed' if raw in ('cancelled', 'failed') else 'still_unknown'
        )
        return LogisticsStatusResult(
            supplier_id=str((body or {}).get('supplier_id') or SUPPLIER_ID_DOMESTIC) if isinstance(body, Mapping) else SUPPLIER_ID_DOMESTIC,
            waybill_no=waybill_no,
            verdict=verdict,
            raw_status=raw or 'unknown',
        )

    def cancel_waybill(self, waybill_no: str) -> LogisticsCancelResult:
        self._credentials()
        encoded_wb = _encode_path_segment(waybill_no, 'waybill_no')
        resp = self._request('POST', f'/logistics/waybills/{encoded_wb}/cancel', idempotent_read=False)
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'sf_express cancel unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 500:
            raise SupplierTimeoutUnknownError(
                f'sf_express cancel upstream error (HTTP {resp.status_code}); reconcile required'
            )
        if resp.status_code in (404, 409, 422):
            return LogisticsCancelResult(
                supplier_id=SUPPLIER_ID_DOMESTIC,
                waybill_no=waybill_no,
                status='rejected',
                refunded_amount_minor=0,
                currency='CNY',
                reason='SF Express declined cancellation (parcel may already be picked up).',
            )
        if resp.status_code >= 400:
            raise SupplierProtocolError(f'sf_express cancel error (HTTP {resp.status_code})')
        try:
            body = resp.json() if resp.content else {}
        except ValueError as exc:
            raise SupplierProtocolError('sf_express cancel response is not JSON') from exc
        raw_refund = body.get('refunded_amount_minor', 0) if isinstance(body, Mapping) else 0
        if type(raw_refund) is not int or raw_refund < 0:
            raise SupplierProtocolError('sf_express cancel invalid refunded_amount_minor')
        try:
            currency = validate_currency(str((body or {}).get('currency') or 'CNY')) if isinstance(body, Mapping) else 'CNY'
        except ValueError as exc:
            raise SupplierProtocolError(f'sf_express cancel invalid currency: {exc}') from exc
        return LogisticsCancelResult(
            supplier_id=str((body or {}).get('supplier_id') or SUPPLIER_ID_DOMESTIC),
            waybill_no=waybill_no,
            status='cancelled',
            refunded_amount_minor=raw_refund,
            currency=currency,
            reason='Cancelled via SF Express.',
        )


class MockSfExpressAdapter:
    """Deterministic sandbox SF Express adapter (requires ``sandbox_enabled=True``)."""

    legal_entity: Literal['CN_GZ'] = LEGAL_ENTITY
    mor_entity = MOR_ENTITY

    def __init__(
        self,
        *,
        sandbox_enabled: bool = False,
        default_scenario: MockLogisticsScenario = 'success',
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        if not sandbox_enabled:
            raise SupplierNotConfiguredError('MockSfExpressAdapter requires explicit sandbox_enabled=True')
        self._default_scenario: MockLogisticsScenario = default_scenario
        self._scenario_by_key: dict[str, MockLogisticsScenario] = {}
        self._unknown_verdict: dict[str, Literal['confirmed', 'failed', 'not_found', 'still_unknown']] = {}
        self._waybills: dict[str, LogisticsWaybillResult] = {}
        self._results_by_key: dict[str, LogisticsWaybillResult] = {}
        self._timeout_by_key: dict[str, str] = {}
        self._lock = threading.Lock()
        self._clock = clock
        self.create_call_count = 0

    def set_key_scenario(self, client_request_id: str, scenario: MockLogisticsScenario) -> None:
        with self._lock:
            self._scenario_by_key[client_request_id] = scenario

    def set_unknown_resolution(
        self,
        waybill_no: str,
        verdict: Literal['confirmed', 'failed', 'not_found', 'still_unknown'],
    ) -> None:
        with self._lock:
            self._unknown_verdict[waybill_no] = verdict

    def quote_domestic_luggage(self, req: DomesticLuggageRequest) -> LogisticsQuote:
        cross_city = req.origin_city.strip().lower() != req.destination_city.strip().lower()
        base_minor = 8800 if cross_city else 4900
        extra_bag_minor = max(0, req.bag_count - 1) * (3500 if cross_city else 2000)
        now = self._clock().astimezone(timezone.utc)
        digest = hashlib.sha256(
            f'dom:{req.origin_city}:{req.destination_city}:{req.bag_count}:{req.promised_delivery_at.isoformat()}'.encode('utf-8')
        ).hexdigest()[:12]
        return LogisticsQuote(
            quote_id=f'qsf_dom_{digest}',
            supplier_id=SUPPLIER_ID_DOMESTIC,
            product_type='luggage_delivery',
            legal_entity=LEGAL_ENTITY,
            mor_entity=MOR_ENTITY,
            amount_minor=base_minor + extra_bag_minor,
            currency=req.currency,
            estimated_transit_days_min=1 if cross_city else 0,
            estimated_transit_days_max=2 if cross_city else 0,
            quoted_at=now,
            expires_at=now + _QUOTE_TTL,
            cancellation_summary='Free cancellation before courier pickup (sandbox).',
            destination_country='CN',
            promised_delivery_at=req.promised_delivery_at,
            checkout_at=req.checkout_at,
        )

    def create_domestic_luggage_order(
        self,
        order_id: str,
        req: DomesticLuggageRequest,
        *,
        client_request_id: str,
    ) -> LogisticsWaybillResult:
        quote = self.quote_domestic_luggage(req)
        return self._create_waybill(
            order_id=order_id,
            client_request_id=client_request_id,
            quote=quote,
        )

    def quote_international_parcel(self, req: InternationalParcelRequest) -> LogisticsQuote:
        d_min, d_max = estimate_international_transit_days(req.destination_country)
        billable_half_kg = max(1, math.ceil(req.weight_kg * 2))
        amount_minor = 18000 + (billable_half_kg - 1) * 4500
        now = self._clock().astimezone(timezone.utc)
        digest = hashlib.sha256(
            f'intl:{req.origin_city}:{req.destination_country}:{req.weight_kg}:{req.declared_category}'.encode('utf-8')
        ).hexdigest()[:12]
        return LogisticsQuote(
            quote_id=f'qsf_intl_{digest}',
            supplier_id=SUPPLIER_ID_INTERNATIONAL,
            product_type='parcel_export',
            legal_entity=LEGAL_ENTITY,
            mor_entity=MOR_ENTITY,
            amount_minor=amount_minor,
            currency=req.currency,
            estimated_transit_days_min=d_min,
            estimated_transit_days_max=d_max,
            quoted_at=now,
            expires_at=now + _QUOTE_TTL,
            cancellation_summary='Free cancellation before export customs handoff (sandbox).',
            destination_country=req.destination_country,
        )

    def create_international_parcel_order(
        self,
        order_id: str,
        req: InternationalParcelRequest,
        *,
        client_request_id: str,
    ) -> LogisticsWaybillResult:
        quote = self.quote_international_parcel(req)
        return self._create_waybill(
            order_id=order_id,
            client_request_id=client_request_id,
            quote=quote,
        )

    def _create_waybill(
        self,
        *,
        order_id: str,
        client_request_id: str,
        quote: LogisticsQuote,
    ) -> LogisticsWaybillResult:
        if not order_id or not order_id.strip() or not client_request_id or not client_request_id.strip():
            raise LogisticsValidationError('order_id and client_request_id are required')
        with self._lock:
            if client_request_id in self._results_by_key:
                return self._results_by_key[client_request_id]
            if client_request_id in self._timeout_by_key:
                prior_wb = self._timeout_by_key[client_request_id]
                raise SupplierTimeoutUnknownError(
                    f'mock sf timeout (idempotent replay); reconcile waybill_no={prior_wb}',
                    supplier_order_id=prior_wb,
                )
            self.create_call_count += 1
            scenario = self._scenario_by_key.get(client_request_id, self._default_scenario)
            if scenario == 'rejected':
                raise LogisticsOrderRejectedError('mock sf order rejected')
            digits = str(int(hashlib.sha256(client_request_id.encode('utf-8')).hexdigest()[:12], 16))[-12:].zfill(12)
            waybill_no = f'SF{digits}'
            result = LogisticsWaybillResult(
                supplier_id=quote.supplier_id,
                product_type=quote.product_type,
                waybill_no=waybill_no,
                order_id=order_id,
                legal_entity=LEGAL_ENTITY,
                mor_entity=MOR_ENTITY,
                status='unknown' if scenario == 'timeout_unknown' else 'confirmed',
                amount_minor=quote.amount_minor,
                currency=quote.currency,
                estimated_transit_days_min=quote.estimated_transit_days_min,
                estimated_transit_days_max=quote.estimated_transit_days_max,
            )
            self._waybills[waybill_no] = result
            if scenario == 'timeout_unknown':
                self._timeout_by_key[client_request_id] = waybill_no
                raise SupplierTimeoutUnknownError(
                    f'mock sf order timed out; reconcile waybill_no={waybill_no}',
                    supplier_order_id=waybill_no,
                )
            self._results_by_key[client_request_id] = result
            return result

    def get_waybill_status(self, waybill_no: str) -> LogisticsStatusResult:
        with self._lock:
            wb = self._waybills.get(waybill_no)
            if wb is None:
                return LogisticsStatusResult(
                    supplier_id=SUPPLIER_ID_DOMESTIC,
                    waybill_no=waybill_no,
                    verdict='not_found',
                    raw_status='NOT_FOUND',
                )
            if wb.status == 'unknown':
                verdict = self._unknown_verdict.get(waybill_no, 'confirmed')
                return LogisticsStatusResult(
                    supplier_id=wb.supplier_id,
                    waybill_no=waybill_no,
                    verdict=verdict,
                    raw_status=verdict.upper(),
                )
            return LogisticsStatusResult(
                supplier_id=wb.supplier_id,
                waybill_no=waybill_no,
                verdict='confirmed' if wb.status == 'confirmed' else 'failed',
                raw_status=wb.status.upper(),
            )

    def cancel_waybill(self, waybill_no: str) -> LogisticsCancelResult:
        with self._lock:
            wb = self._waybills.get(waybill_no)
            if wb is None:
                return LogisticsCancelResult(
                    supplier_id=SUPPLIER_ID_DOMESTIC,
                    waybill_no=waybill_no,
                    status='rejected',
                    refunded_amount_minor=0,
                    currency='CNY',
                    reason='Mock waybill not found.',
                )
            return LogisticsCancelResult(
                supplier_id=wb.supplier_id,
                waybill_no=waybill_no,
                status='cancelled',
                refunded_amount_minor=wb.amount_minor,
                currency=wb.currency,
                reason='Cancelled in sandbox mode.',
            )


__all__ = (
    'DeliveryWindowViolationError',
    'DomesticLuggageRequest',
    'ENV_BASE_URL',
    'ENV_CHECKWORD',
    'ENV_MONTHLY_CARD_NO',
    'ENV_PARTNER_ID',
    'InternationalParcelRequest',
    'LEGAL_ENTITY',
    'LogisticsCancelResult',
    'LogisticsError',
    'LogisticsOrderRejectedError',
    'LogisticsPiiError',
    'LogisticsQuote',
    'LogisticsStatusResult',
    'LogisticsValidationError',
    'LogisticsWaybillResult',
    'MOR_ENTITY',
    'MockSfExpressAdapter',
    'SUPPLIER_ID_DOMESTIC',
    'SUPPLIER_ID_INTERNATIONAL',
    'SfExpressAdapter',
    'SupplierAuthError',
    'SupplierNotConfiguredError',
    'SupplierProtocolError',
    'SupplierTimeoutUnknownError',
    'assert_no_logistics_prohibited_data',
    'estimate_international_transit_days',
    'sign_sf_request',
)
