"""Unified hotel supplier adapter contract, fail-closed guest acceptance, and Look-to-Book guard.

ADR-0018 & Wave C3a invariants:
  - ``foreign_guest_acceptance`` strictly allows only ``'verified'`` (with non-blank source and
    timezone-aware verified_at timestamp) or ``'unknown'``. Guessing is forbidden.
  - ``LookToBookGuard`` blocks vague/open-ended chat searches before touching any upstream quota:
    requires explicit city, ``checkin < checkout``, bounded stay length, explicit adult count,
    and per-session / per-subject sliding-window rate limiting.
  - Cross-midnight / late arrival (23:00-05:00 local) sets ``late_arrival_risk=True`` and requires
    an explicit ``late_arrival_note`` before prebooking or booking.
  - Neutral sorting only (price ascending, hotel/offer ID); never sorts by margin or commission.
"""
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import re
import threading
from typing import Callable, Literal, Mapping
from urllib.parse import quote

from ...disclosure import Quote
from ...orders.pii_guard import assert_no_sensitive_data, generate_safe_opaque_id
from ...orders.state_machine import SupplierVerdict
from ...payments.supplier_sdk import ReceiptDeduplicator, SupplierSdkReceipt
from ...registry import FulfillmentMode, LegalEntity
from ..esim.base import (
    SupplierAuthError,
    SupplierNotConfiguredError,
    SupplierOfferNotFoundError,
    SupplierProtocolError,
    SupplierTimeoutUnknownError,
    utc_now,
    validate_currency,
)

ForeignGuestStatus = Literal['verified', 'unknown']

_MAX_MARGIN_BPS = 5000
_VAGUE_CITY_TOKENS: frozenset[str] = frozenset((
    '*',
    'any',
    'anywhere',
    'all',
    'tbd',
    'unknown',
    'china',
    'cn',
    'mainland china',
    '中国',
    '全国',
    '随便',
    '任意',
    '不确定',
))
_TIME_HHMM_RE = re.compile(r'^([01]\d|2[0-3]):([0-5]\d)$')
_ISO_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


class HotelSupplierError(RuntimeError):
    """Base error for hotel-specific domain or adapter failures."""


class LookToBookError(HotelSupplierError):
    """Base error raised by LookToBookGuard."""


class LookToBookQueryError(LookToBookError, ValueError):
    """Raised when a hotel search query lacks explicit city, valid dates, or guest counts."""


class LookToBookRateLimitError(LookToBookError):
    """Raised when a session or subject exceeds the Look-to-Book search rate limit."""

    def __init__(self, message: str, *, retry_after_seconds: int = 1, scope: str = 'session') -> None:
        super().__init__(message)
        self.retry_after_seconds = max(1, int(retry_after_seconds))
        self.scope = scope


class LateArrivalNoteRequiredError(HotelSupplierError, ValueError):
    """Raised when cross-midnight arrival (23:00-05:00) lacks an explicit late_arrival_note."""


class HotelPaymentContractError(HotelSupplierError, ValueError):
    """Raised when an L2 hotel offer violates supplier-hosted MoR payment contract invariants."""


class HotelBookingRejectedError(HotelSupplierError):
    """Raised when a hotel supplier explicitly rejects a prebook or booking (non-5xx 4xx)."""


def _require_strict_int(value: object, field_name: str, *, min_value: int = 0, max_value: int | None = None) -> int:
    if type(value) is not int:
        raise ValueError(f'{field_name} must be an integer')
    if value < min_value:
        raise ValueError(f'{field_name} must be >= {min_value}')
    if max_value is not None and value > max_value:
        raise ValueError(f'{field_name} must be <= {max_value}')
    return value


def _require_strict_date(value: object, field_name: str) -> date:
    if isinstance(value, datetime) or not isinstance(value, date):
        raise LookToBookQueryError(f'{field_name} must be a calendar date (not datetime)')
    return value


def _require_aware_utc(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f'{field_name} must be timezone-aware')
    return value.astimezone(timezone.utc)


def encode_path_segment(value: str, field_name: str) -> str:
    """Validate and percent-encode a single URL path segment (rejects blank, '.', '..', slashes, ctrl)."""
    if not isinstance(value, str):
        raise ValueError(f'{field_name} must be a string')
    cleaned = value.strip()
    if (
        not cleaned
        or value != cleaned
        or cleaned in ('.', '..')
        or '/' in cleaned
        or '\\' in cleaned
        or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value)
    ):
        raise ValueError(f'invalid {field_name}')
    return quote(cleaned, safe='')


def validate_margin_bps(margin_bps: int) -> int:
    """Validate dynamic markup margin in basis points (0..5000 bps = 0%..50%)."""
    return _require_strict_int(margin_bps, 'margin_bps', min_value=0, max_value=_MAX_MARGIN_BPS)


def compute_margin_minor(base_amount_minor: int, margin_bps: int) -> int:
    """Compute integer minor-unit markup using HALF_UP decimal rounding."""
    _require_strict_int(base_amount_minor, 'base_amount_minor', min_value=0)
    bps = validate_margin_bps(margin_bps)
    if bps == 0 or base_amount_minor == 0:
        return 0
    return int(
        (Decimal(base_amount_minor) * Decimal(bps) / Decimal(10000)).quantize(
            Decimal('1'),
            rounding=ROUND_HALF_UP,
        )
    )


def parse_local_time_hhmm(raw_time: time | str | None) -> time | None:
    """Parse strict 24-hour HH:MM local time string or pass through a naive/valid time object."""
    if raw_time is None:
        return None
    if isinstance(raw_time, time):
        return time(hour=raw_time.hour, minute=raw_time.minute)
    if not isinstance(raw_time, str):
        raise LookToBookQueryError('estimated_arrival_local_time must be HH:MM')
    cleaned = raw_time.strip()
    if not cleaned:
        return None
    match = _TIME_HHMM_RE.fullmatch(cleaned)
    if match is None:
        raise LookToBookQueryError('estimated_arrival_local_time must match 24-hour HH:MM')
    return time(hour=int(match.group(1)), minute=int(match.group(2)))


def is_cross_midnight_arrival(raw_time: time | str | None) -> bool:
    """Return True when estimated arrival falls in 23:00-05:00 local time (late hold risk)."""
    parsed = parse_local_time_hhmm(raw_time)
    if parsed is None:
        return False
    return parsed.hour >= 23 or parsed.hour < 5 or (parsed.hour == 5 and parsed.minute == 0)


def validate_late_arrival_note(
    estimated_arrival_local_time: time | str | None,
    late_arrival_note: str | None,
    *,
    required_on_risk: bool,
) -> tuple[bool, str | None]:
    """Check cross-midnight risk and enforce explicit late_arrival_note when required."""
    risk = is_cross_midnight_arrival(estimated_arrival_local_time)
    cleaned: str | None = None
    if late_arrival_note is not None:
        stripped = late_arrival_note.strip()
        if stripped:
            assert_no_sensitive_data(stripped, context='hotel.late_arrival_note')
            if len(stripped) > 500:
                raise ValueError('late_arrival_note must be <= 500 characters')
            cleaned = stripped
    if risk and required_on_risk and cleaned is None:
        raise LateArrivalNoteRequiredError(
            'estimated arrival between 23:00 and 05:00 requires an explicit late_arrival_note '
            'confirming late check-in / cross-midnight room hold with the property'
        )
    return risk, cleaned


@dataclass(frozen=True)
class ForeignGuestAcceptance:
    """Fail-closed foreign-guest eligibility record (ADR-0018).

    Only ``'verified'`` (with non-blank ``source`` and timezone-aware ``verified_at``) or
    ``'unknown'`` are allowed.
    """

    status: ForeignGuestStatus
    source: str | None = None
    verified_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.status not in ('verified', 'unknown'):
            raise ValueError("foreign_guest_acceptance status must be 'verified' or 'unknown'")
        if self.status == 'verified':
            if not isinstance(self.source, str) or not self.source.strip():
                raise ValueError("foreign_guest_acceptance='verified' requires a non-blank source")
            if self.verified_at is None:
                raise ValueError("foreign_guest_acceptance='verified' requires verified_at timestamp")
            clean_source = self.source.strip()
            assert_no_sensitive_data(clean_source, context='hotel.foreign_guest_acceptance.source')
            aware_ts = _require_aware_utc(self.verified_at, 'foreign_guest_acceptance.verified_at')
            object.__setattr__(self, 'source', clean_source)
            object.__setattr__(self, 'verified_at', aware_ts)
        else:
            object.__setattr__(self, 'source', None)
            object.__setattr__(self, 'verified_at', None)

    def to_dict(self) -> dict[str, str | None]:
        return {
            'status': self.status,
            'source': self.source,
            'verified_at': self.verified_at.isoformat() if self.verified_at is not None else None,
            'verified_date': self.verified_at.date().isoformat() if self.verified_at is not None else None,
        }


def parse_foreign_guest_acceptance(
    raw_status: object,
    *,
    source: object = None,
    verified_at: object = None,
    now: datetime | None = None,
) -> ForeignGuestAcceptance:
    """Parse untrusted supplier metadata fail-closed into ``ForeignGuestAcceptance``."""
    if not isinstance(raw_status, str) or raw_status.strip().lower() != 'verified':
        return ForeignGuestAcceptance(status='unknown')
    if not isinstance(source, str) or not source.strip():
        return ForeignGuestAcceptance(status='unknown')
    parsed_ts: datetime | None = None
    if isinstance(verified_at, datetime):
        if verified_at.tzinfo is None or verified_at.utcoffset() is None:
            return ForeignGuestAcceptance(status='unknown')
        parsed_ts = verified_at.astimezone(timezone.utc)
    elif isinstance(verified_at, date):
        parsed_ts = datetime(verified_at.year, verified_at.month, verified_at.day, tzinfo=timezone.utc)
    elif isinstance(verified_at, str):
        text = verified_at.strip()
        if not text:
            return ForeignGuestAcceptance(status='unknown')
        try:
            if _ISO_DATE_RE.fullmatch(text):
                parsed_date = date.fromisoformat(text)
                parsed_ts = datetime(parsed_date.year, parsed_date.month, parsed_date.day, tzinfo=timezone.utc)
            else:
                dt = datetime.fromisoformat(text.replace('Z', '+00:00'))
                if dt.tzinfo is None or dt.utcoffset() is None:
                    return ForeignGuestAcceptance(status='unknown')
                parsed_ts = dt.astimezone(timezone.utc)
        except ValueError:
            return ForeignGuestAcceptance(status='unknown')
    else:
        return ForeignGuestAcceptance(status='unknown')

    current = utc_now() if now is None else _require_aware_utc(now, 'now')
    if parsed_ts > current:
        return ForeignGuestAcceptance(status='unknown')
    return ForeignGuestAcceptance(status='verified', source=source.strip(), verified_at=parsed_ts)


@dataclass(frozen=True)
class HotelSearchQuery:
    city: str
    checkin: date
    checkout: date
    adults: int
    children: int = 0
    currency: str = 'USD'
    country_code: str = 'CN'
    estimated_arrival_local_time: str | None = None
    late_arrival_note: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.city, str):
            raise LookToBookQueryError('city is required')
        clean_city = self.city.strip()
        if len(clean_city) < 2 or len(clean_city) > 100 or clean_city.lower() in _VAGUE_CITY_TOKENS:
            raise LookToBookQueryError('explicit city name is required for hotel search')
        assert_no_sensitive_data(clean_city, context='hotel_search.city')
        checkin = _require_strict_date(self.checkin, 'checkin')
        checkout = _require_strict_date(self.checkout, 'checkout')
        if checkin >= checkout:
            raise LookToBookQueryError('checkin must be strictly before checkout')
        if type(self.adults) is not int or self.adults < 1:
            raise LookToBookQueryError('adults must be an integer >= 1')
        if type(self.children) is not int or self.children < 0:
            raise LookToBookQueryError('children must be an integer >= 0')
        clean_currency = validate_currency(self.currency)
        clean_country = str(self.country_code or '').strip().upper()
        if not re.fullmatch(r'^[A-Z]{2}$', clean_country):
            raise LookToBookQueryError('country_code must be a 2-letter ISO code')
        parsed_time = parse_local_time_hhmm(self.estimated_arrival_local_time)
        formatted_time = f'{parsed_time.hour:02d}:{parsed_time.minute:02d}' if parsed_time is not None else None
        _, clean_note = validate_late_arrival_note(
            parsed_time,
            self.late_arrival_note,
            required_on_risk=False,
        )
        object.__setattr__(self, 'city', clean_city)
        object.__setattr__(self, 'currency', clean_currency)
        object.__setattr__(self, 'country_code', clean_country)
        object.__setattr__(self, 'estimated_arrival_local_time', formatted_time)
        object.__setattr__(self, 'late_arrival_note', clean_note)

    @property
    def nights(self) -> int:
        return (self.checkout - self.checkin).days

    @property
    def late_arrival_risk(self) -> bool:
        return is_cross_midnight_arrival(self.estimated_arrival_local_time)


class LookToBookGuard:
    """Thread-safe Look-to-Book guardrail protecting supplier search quotas."""

    def __init__(
        self,
        *,
        max_nights: int = 30,
        max_adults: int = 10,
        max_children: int = 10,
        per_session_limit: int = 10,
        per_subject_limit: int = 30,
        window_seconds: float = 60.0,
        max_buckets: int = 4096,
        allow_past_checkin: bool = False,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._max_nights = _require_strict_int(max_nights, 'max_nights', min_value=1, max_value=365)
        self._max_adults = _require_strict_int(max_adults, 'max_adults', min_value=1, max_value=50)
        self._max_children = _require_strict_int(max_children, 'max_children', min_value=0, max_value=50)
        self._per_session_limit = _require_strict_int(per_session_limit, 'per_session_limit', min_value=1)
        self._per_subject_limit = _require_strict_int(per_subject_limit, 'per_subject_limit', min_value=1)
        self._max_buckets = _require_strict_int(max_buckets, 'max_buckets', min_value=1)
        if window_seconds <= 0:
            raise ValueError('window_seconds must be > 0')
        self._window_seconds = float(window_seconds)
        self._allow_past_checkin = allow_past_checkin
        self._clock = clock
        self._lock = threading.Lock()
        self._session_buckets: dict[str, deque[float]] = {}
        self._subject_buckets: dict[str, deque[float]] = {}
        self._last_prune_ts: float | None = None
        self._look_count = 0
        self._book_count = 0

    @staticmethod
    def _prune_buckets(buckets: dict[str, deque[float]], cutoff: float) -> None:
        empty_keys: list[str] = []
        for key, bucket in buckets.items():
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if not bucket:
                empty_keys.append(key)
        for key in empty_keys:
            buckets.pop(key, None)

    def _evict_if_full(self, buckets: dict[str, deque[float]], *, key: str, cutoff: float) -> None:
        if key in buckets or len(buckets) < self._max_buckets:
            return
        self._prune_buckets(buckets, cutoff)
        while len(buckets) >= self._max_buckets:
            oldest_key = next(iter(buckets))
            buckets.pop(oldest_key, None)

    def validate_query(self, query: HotelSearchQuery) -> HotelSearchQuery:
        if not isinstance(query, HotelSearchQuery):
            raise LookToBookQueryError('query must be a HotelSearchQuery instance')
        if query.nights < 1 or query.nights > self._max_nights:
            raise LookToBookQueryError(f'stay length must be between 1 and {self._max_nights} nights')
        if query.adults > self._max_adults:
            raise LookToBookQueryError(f'adults must be <= {self._max_adults}')
        if query.children > self._max_children:
            raise LookToBookQueryError(f'children must be <= {self._max_children}')
        if not self._allow_past_checkin:
            today_utc = _require_aware_utc(self._clock(), 'clock').date()
            if query.checkin < today_utc:
                raise LookToBookQueryError('checkin date cannot be in the past')
        return query

    def check_and_record_search(
        self,
        query: HotelSearchQuery,
        *,
        session_id: str,
        subject_id: str,
    ) -> HotelSearchQuery:
        clean_session = (session_id or '').strip()
        clean_subject = (subject_id or '').strip()
        if not clean_session or not clean_subject:
            raise LookToBookQueryError('session_id and subject_id are required by LookToBookGuard')
        self.validate_query(query)

        now_ts = _require_aware_utc(self._clock(), 'clock').timestamp()
        cutoff = now_ts - self._window_seconds
        with self._lock:
            if (
                self._last_prune_ts is None
                or now_ts < self._last_prune_ts
                or (now_ts - self._last_prune_ts) >= self._window_seconds
            ):
                self._prune_buckets(self._session_buckets, cutoff)
                self._prune_buckets(self._subject_buckets, cutoff)
                self._last_prune_ts = now_ts

            s_bucket = self._session_buckets.get(clean_session)
            if s_bucket is not None:
                while s_bucket and s_bucket[0] <= cutoff:
                    s_bucket.popleft()
                if not s_bucket:
                    self._session_buckets.pop(clean_session, None)
                    s_bucket = None
            if s_bucket is not None and len(s_bucket) >= self._per_session_limit:
                retry_after = max(1, int(self._window_seconds - (now_ts - s_bucket[0])) + 1)
                raise LookToBookRateLimitError(
                    'hotel search session rate limit exceeded (look-to-book guard)',
                    retry_after_seconds=retry_after,
                    scope='session',
                )

            u_bucket = self._subject_buckets.get(clean_subject)
            if u_bucket is not None:
                while u_bucket and u_bucket[0] <= cutoff:
                    u_bucket.popleft()
                if not u_bucket:
                    self._subject_buckets.pop(clean_subject, None)
                    u_bucket = None
            if u_bucket is not None and len(u_bucket) >= self._per_subject_limit:
                retry_after = max(1, int(self._window_seconds - (now_ts - u_bucket[0])) + 1)
                raise LookToBookRateLimitError(
                    'hotel search subject rate limit exceeded (look-to-book guard)',
                    retry_after_seconds=retry_after,
                    scope='subject',
                )

            if s_bucket is None:
                self._evict_if_full(self._session_buckets, key=clean_session, cutoff=cutoff)
                s_bucket = deque()
                self._session_buckets[clean_session] = s_bucket
            if u_bucket is None:
                self._evict_if_full(self._subject_buckets, key=clean_subject, cutoff=cutoff)
                u_bucket = deque()
                self._subject_buckets[clean_subject] = u_bucket

            s_bucket.append(now_ts)
            u_bucket.append(now_ts)
            self._look_count += 1
        return query

    def record_book(self) -> None:
        with self._lock:
            self._book_count += 1

    def stats(self) -> dict[str, float | int]:
        with self._lock:
            ratio = (self._look_count / self._book_count) if self._book_count > 0 else float(self._look_count)
            return {
                'look_count': self._look_count,
                'book_count': self._book_count,
                'look_to_book_ratio': round(ratio, 2),
            }


@dataclass(frozen=True)
class HotelRateOffer:
    offer_id: str
    supplier_id: str
    mode: FulfillmentMode
    mor_entity: str
    legal_entity: LegalEntity
    hotel_id: str
    hotel_name: str
    city: str
    room_name: str
    checkin: date
    checkout: date
    adults: int
    children: int
    net_amount_minor: int
    margin_bps: int
    margin_amount_minor: int
    taxes_and_fees_minor: int
    gross_amount_minor: int
    currency: str
    foreign_guest_acceptance: ForeignGuestAcceptance
    cancellation_summary: str
    quoted_at: datetime
    expires_at: datetime
    estimated_arrival_local_time: str | None = None
    late_arrival_risk: bool = False
    late_arrival_note: str | None = None
    price_changed: bool = False
    price_delta_minor: int = 0
    use_payment_sdk: bool = True

    def __post_init__(self) -> None:
        if not self.offer_id.strip() or not self.hotel_id.strip() or not self.hotel_name.strip():
            raise ValueError('offer_id, hotel_id, and hotel_name are required')
        if not isinstance(self.foreign_guest_acceptance, ForeignGuestAcceptance):
            raise ValueError('foreign_guest_acceptance must be a ForeignGuestAcceptance instance')
        validate_currency(self.currency)
        _require_strict_int(self.net_amount_minor, 'net_amount_minor', min_value=0)
        validate_margin_bps(self.margin_bps)
        _require_strict_int(self.margin_amount_minor, 'margin_amount_minor', min_value=0)
        _require_strict_int(self.taxes_and_fees_minor, 'taxes_and_fees_minor', min_value=0)
        _require_strict_int(self.gross_amount_minor, 'gross_amount_minor', min_value=0)
        if self.gross_amount_minor != self.net_amount_minor + self.margin_amount_minor:
            raise ValueError('gross_amount_minor must equal net_amount_minor + margin_amount_minor')
        if self.taxes_and_fees_minor > self.gross_amount_minor:
            raise ValueError('taxes_and_fees_minor cannot exceed tax-inclusive gross_amount_minor')
        if self.checkin >= self.checkout:
            raise ValueError('checkin must be strictly before checkout')
        if self.mode == 'L2' and self.use_payment_sdk is not True:
            raise HotelPaymentContractError('L2 hotel offers must use supplier-hosted payment SDK (usePaymentSdk=true)')
        assert_no_sensitive_data(self.hotel_name, context='hotel_offer.hotel_name')
        assert_no_sensitive_data(self.room_name, context='hotel_offer.room_name')
        assert_no_sensitive_data(self.cancellation_summary, context='hotel_offer.cancellation_summary')
        if self.late_arrival_note:
            assert_no_sensitive_data(self.late_arrival_note, context='hotel_offer.late_arrival_note')

    @property
    def nights(self) -> int:
        return (self.checkout - self.checkin).days

    def to_quote(self, *, quote_id: str | None = None) -> Quote:
        return Quote(
            quote_id=quote_id or generate_safe_opaque_id('qh', 12),
            supplier_id=self.supplier_id,
            mor_entity=self.mor_entity,
            seller_name=self.hotel_name,
            legal_entity=self.legal_entity,
            mode=self.mode,
            product_type='hotel',
            bundle_category='lodging',
            amount_minor=self.gross_amount_minor,
            taxes_and_fees_minor=self.taxes_and_fees_minor,
            currency=self.currency,
            quoted_at=self.quoted_at,
            expires_at=self.expires_at,
            cancellation_summary=self.cancellation_summary,
            verified_status=self.foreign_guest_acceptance.status,
            verified_source=self.foreign_guest_acceptance.source,
            verified_at=self.foreign_guest_acceptance.verified_at,
        )

    def to_dict(self, *, quote_id: str | None = None) -> dict[str, object]:
        return {
            'offer_id': self.offer_id,
            'quote_id': quote_id,
            'supplier_id': self.supplier_id,
            'mode': self.mode,
            'mor_entity': self.mor_entity,
            'legal_entity': self.legal_entity,
            'hotel_id': self.hotel_id,
            'hotel_name': self.hotel_name,
            'city': self.city,
            'room_name': self.room_name,
            'checkin': self.checkin.isoformat(),
            'checkout': self.checkout.isoformat(),
            'nights': self.nights,
            'adults': self.adults,
            'children': self.children,
            'net_amount_minor': self.net_amount_minor,
            'margin_bps': self.margin_bps,
            'margin_amount_minor': self.margin_amount_minor,
            'taxes_and_fees_minor': self.taxes_and_fees_minor,
            'gross_amount_minor': self.gross_amount_minor,
            'currency': self.currency,
            'foreign_guest_acceptance': self.foreign_guest_acceptance.to_dict(),
            'cancellation_summary': self.cancellation_summary,
            'estimated_arrival_local_time': self.estimated_arrival_local_time,
            'late_arrival_risk': self.late_arrival_risk,
            'late_arrival_note': self.late_arrival_note,
            'use_payment_sdk': self.use_payment_sdk,
            'late_arrival_warning_en': (
                'Late arrival (23:00-05:00): explicit late_arrival_note is required to protect cross-midnight room hold.'
                if self.late_arrival_risk else None
            ),
            'late_arrival_warning_zh': (
                '跨午夜到店（23:00-05:00）：请提供明确 late_arrival_note 以确认留房。'
                if self.late_arrival_risk else None
            ),
            'quoted_at': _require_aware_utc(self.quoted_at, 'quoted_at').isoformat(),
            'expires_at': _require_aware_utc(self.expires_at, 'expires_at').isoformat(),
        }


@dataclass(frozen=True)
class HotelPrebookResult:
    prebook_id: str
    supplier_id: str
    offer_id: str
    mode: FulfillmentMode
    mor_entity: str
    legal_entity: LegalEntity
    hotel_id: str
    hotel_name: str
    checkin: date
    checkout: date
    gross_amount_minor: int
    taxes_and_fees_minor: int
    margin_bps: int
    currency: str
    use_payment_sdk: bool
    payment_sdk_session: Mapping[str, str] | None
    expires_at: datetime
    foreign_guest_acceptance: ForeignGuestAcceptance
    cancellation_summary: str
    estimated_arrival_local_time: str | None = None
    late_arrival_risk: bool = False
    late_arrival_note: str | None = None
    price_changed: bool = False
    price_delta_minor: int = 0

    def __post_init__(self) -> None:
        if self.mode == 'L2' and self.use_payment_sdk is not True:
            raise HotelPaymentContractError('L2 hotel prebook must enable usePaymentSdk=true')
        if self.late_arrival_risk and not (self.late_arrival_note and self.late_arrival_note.strip()):
            raise LateArrivalNoteRequiredError('late_arrival_note is required for cross-midnight arrival prebook')
        validate_currency(self.currency)
        _require_strict_int(self.gross_amount_minor, 'gross_amount_minor', min_value=0)
        _require_strict_int(self.taxes_and_fees_minor, 'taxes_and_fees_minor', min_value=0)
        if self.taxes_and_fees_minor > self.gross_amount_minor:
            raise ValueError('taxes_and_fees_minor cannot exceed gross_amount_minor')
        validate_margin_bps(self.margin_bps)
        if self.payment_sdk_session is not None:
            assert_no_sensitive_data(dict(self.payment_sdk_session), context='hotel_prebook.payment_sdk_session')

    def to_dict(self) -> dict[str, object]:
        return {
            'prebook_id': self.prebook_id,
            'supplier_id': self.supplier_id,
            'offer_id': self.offer_id,
            'mode': self.mode,
            'mor_entity': self.mor_entity,
            'legal_entity': self.legal_entity,
            'hotel_id': self.hotel_id,
            'hotel_name': self.hotel_name,
            'checkin': self.checkin.isoformat(),
            'checkout': self.checkout.isoformat(),
            'gross_amount_minor': self.gross_amount_minor,
            'taxes_and_fees_minor': self.taxes_and_fees_minor,
            'margin_bps': self.margin_bps,
            'currency': self.currency,
            'use_payment_sdk': self.use_payment_sdk,
            'payment_sdk_session': dict(self.payment_sdk_session) if self.payment_sdk_session else None,
            'expires_at': _require_aware_utc(self.expires_at, 'expires_at').isoformat(),
            'foreign_guest_acceptance': self.foreign_guest_acceptance.to_dict(),
            'cancellation_summary': self.cancellation_summary,
            'estimated_arrival_local_time': self.estimated_arrival_local_time,
            'late_arrival_risk': self.late_arrival_risk,
            'late_arrival_note': self.late_arrival_note,
            'price_changed': self.price_changed,
            'price_delta_minor': self.price_delta_minor,
        }


@dataclass(frozen=True)
class HotelBookingResult:
    supplier_id: str
    supplier_order_id: str
    order_id: str
    prebook_id: str
    status: Literal['confirmed', 'pending', 'unknown', 'failed']
    hotel_id: str
    hotel_name: str
    checkin: date
    checkout: date
    gross_amount_minor: int
    currency: str
    mor_entity: str
    confirmation_code: str | None
    receipt_verified: bool
    foreign_guest_acceptance: ForeignGuestAcceptance
    late_arrival_note: str | None = None
    cancellation_summary: str = ''


@dataclass(frozen=True)
class HotelOrderStatusResult:
    supplier_id: str
    supplier_order_id: str
    verdict: SupplierVerdict
    raw_status: str
    confirmation_code: str | None = None
    cancellation_summary: str = ''


@dataclass(frozen=True)
class HotelCancelResult:
    supplier_id: str
    supplier_order_id: str
    status: Literal['cancelled', 'rejected', 'pending']
    refunded_amount_minor: int
    currency: str
    reason: str = ''


def sort_hotel_offers_neutral(offers: list[HotelRateOffer]) -> list[HotelRateOffer]:
    """Deterministic zero-commission-bias sorting: gross total ascending, hotel/offer ID."""
    return sorted(offers, key=lambda o: (o.gross_amount_minor, o.hotel_id, o.offer_id))


class HotelSupplierAdapter(ABC):
    """Unified interface for ADR-0018 Wave C3a hotel suppliers."""

    supplier_id: str
    mode: FulfillmentMode
    mor_entity: str
    legal_entity: LegalEntity

    @abstractmethod
    def search_rates(
        self,
        query: HotelSearchQuery,
        *,
        session_id: str,
        subject_id: str,
        margin_bps: int | None = None,
    ) -> list[HotelRateOffer]: ...

    @abstractmethod
    def prebook(
        self,
        offer: HotelRateOffer,
        *,
        client_request_id: str,
        late_arrival_note: str | None = None,
    ) -> HotelPrebookResult: ...

    @abstractmethod
    def book(
        self,
        order_id: str,
        prebook: HotelPrebookResult,
        *,
        client_request_id: str,
        guest_name: str,
        guest_email: str,
        payment_receipt: SupplierSdkReceipt | None = None,
        deduplicator: ReceiptDeduplicator | None = None,
        late_arrival_note: str | None = None,
    ) -> HotelBookingResult: ...

    @abstractmethod
    def get_booking(self, supplier_order_id: str) -> HotelOrderStatusResult: ...

    @abstractmethod
    def cancel_booking(self, supplier_order_id: str) -> HotelCancelResult: ...


__all__ = (
    'ForeignGuestAcceptance',
    'ForeignGuestStatus',
    'HotelBookingRejectedError',
    'HotelBookingResult',
    'HotelCancelResult',
    'HotelOrderStatusResult',
    'HotelPaymentContractError',
    'HotelPrebookResult',
    'HotelRateOffer',
    'HotelSearchQuery',
    'HotelSupplierAdapter',
    'HotelSupplierError',
    'LateArrivalNoteRequiredError',
    'LookToBookError',
    'LookToBookGuard',
    'LookToBookQueryError',
    'LookToBookRateLimitError',
    'SupplierAuthError',
    'SupplierNotConfiguredError',
    'SupplierOfferNotFoundError',
    'SupplierProtocolError',
    'SupplierTimeoutUnknownError',
    'compute_margin_minor',
    'encode_path_segment',
    'is_cross_midnight_arrival',
    'parse_foreign_guest_acceptance',
    'parse_local_time_hhmm',
    'sort_hotel_offers_neutral',
    'validate_late_arrival_note',
    'validate_margin_bps',
)
