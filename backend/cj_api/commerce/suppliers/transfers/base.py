"""Unified airport transfer supplier contract with strict foreign-visitor fulfillment invariants.

ADR-0018 & Wave C3a mandatory fields validated on every transfer offer/booking:
  - ``flight``: flight number, explicit ``arrival_date``, local arrival time, and consistent
    ``crosses_midnight`` flag (required True when ``arrival_date > departure_date``).
  - ``free_wait_minutes``: strict integer >= 0 (no bool, no negative).
  - ``passengers`` (>= 1) and ``luggage_pieces`` (>= 0).
  - ``non_cn_contact_channel``: explicit way to contact the driver/carrier WITHOUT a +86 phone
    number (WhatsApp, in-app message, meet-and-greet sign, email, international SMS).
  - ``support_24x7_en``: non-blank 24/7 English fallback support contact.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date, datetime, timezone
import re
from typing import Literal, Mapping
from urllib.parse import quote

from ...disclosure import Quote
from ...orders.pii_guard import assert_no_sensitive_data
from ...orders.state_machine import SupplierVerdict
from ...registry import FulfillmentMode, LegalEntity
from ..esim.base import (
    SupplierAuthError,
    SupplierNotConfiguredError,
    SupplierOfferNotFoundError,
    SupplierProtocolError,
    SupplierTimeoutUnknownError,
    validate_currency,
)
from ..hotels.base import is_cross_midnight_arrival, parse_local_time_hhmm

NonCnChannelType = Literal[
    'whatsapp',
    'in_app_message',
    'meet_and_greet_sign',
    'email',
    'international_sms',
]
TransferDirection = Literal['airport_to_city', 'city_to_airport']

ALLOWED_NON_CN_CHANNEL_TYPES: frozenset[str] = frozenset((
    'whatsapp',
    'in_app_message',
    'meet_and_greet_sign',
    'email',
    'international_sms',
))
_IATA_RE = re.compile(r'^[A-Z]{3}$')
_FLIGHT_NO_RE = re.compile(r'^[A-Z0-9]{2,3}\d{1,4}[A-Z]?$')


class TransferSupplierError(RuntimeError):
    """Base error for transfer adapter errors."""


class TransferValidationError(TransferSupplierError, ValueError):
    """Raised when a transfer query, offer, or booking omits required fulfillment invariants."""


class TransferBookingRejectedError(TransferSupplierError):
    """Raised when a transfer supplier explicitly rejects a booking (non-5xx 4xx)."""


def _require_strict_int(value: object, field_name: str, *, min_value: int = 0, max_value: int | None = None) -> int:
    if type(value) is not int:
        raise TransferValidationError(f'{field_name} must be an integer')
    if value < min_value:
        raise TransferValidationError(f'{field_name} must be >= {min_value}')
    if max_value is not None and value > max_value:
        raise TransferValidationError(f'{field_name} must be <= {max_value}')
    return value


def _require_strict_date(value: object, field_name: str) -> date:
    if isinstance(value, datetime) or not isinstance(value, date):
        raise TransferValidationError(f'{field_name} must be a calendar date (not datetime)')
    return value


def _require_aware_utc(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise TransferValidationError(f'{field_name} must be timezone-aware')
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class NonCnContactChannel:
    """Explicit carrier/driver contact method usable without a mainland +86 phone number."""

    channel_type: NonCnChannelType
    instruction: str

    def __post_init__(self) -> None:
        if not isinstance(self.channel_type, str) or self.channel_type.strip() not in ALLOWED_NON_CN_CHANNEL_TYPES:
            raise TransferValidationError(
                'non_cn_contact_channel.channel_type must be one of: '
                + ', '.join(sorted(ALLOWED_NON_CN_CHANNEL_TYPES))
            )
        if not isinstance(self.instruction, str) or not self.instruction.strip():
            raise TransferValidationError('non_cn_contact_channel.instruction is required')
        clean_instruction = self.instruction.strip()
        if len(clean_instruction) > 500:
            raise TransferValidationError('non_cn_contact_channel.instruction must be <= 500 characters')
        assert_no_sensitive_data(clean_instruction, context='transfer.non_cn_contact_channel')
        object.__setattr__(self, 'channel_type', self.channel_type.strip())
        object.__setattr__(self, 'instruction', clean_instruction)

    def to_dict(self) -> dict[str, str]:
        return {
            'channel_type': self.channel_type,
            'instruction': self.instruction,
        }


def parse_non_cn_contact_channel(raw: object) -> NonCnContactChannel:
    """Strictly parse supplier ``non_cn_contact_channel`` payload (fail-closed)."""
    if not isinstance(raw, Mapping):
        raise TransferValidationError('non_cn_contact_channel is required for transfer offers')
    return NonCnContactChannel(
        channel_type=raw.get('channel_type'),  # type: ignore[arg-type]
        instruction=raw.get('instruction'),  # type: ignore[arg-type]
    )


@dataclass(frozen=True)
class FlightArrivalInfo:
    """Flight identity and arrival calendar date with explicit cross-midnight tracking."""

    flight_number: str
    arrival_date: date
    arrival_local_time: str
    crosses_midnight: bool = False
    departure_date: date | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.flight_number, str):
            raise TransferValidationError('flight_number is required')
        normalized = re.sub(r'\s+', '', self.flight_number.strip().upper())
        if not _FLIGHT_NO_RE.fullmatch(normalized):
            raise TransferValidationError('flight_number must be a valid airline+number designator (e.g. MU5101)')
        arr_date = _require_strict_date(self.arrival_date, 'arrival_date')
        if type(self.crosses_midnight) is not bool:
            raise TransferValidationError('crosses_midnight must be a boolean')
        if self.departure_date is not None:
            dep_date = _require_strict_date(self.departure_date, 'departure_date')
            if arr_date < dep_date:
                raise TransferValidationError('arrival_date cannot be earlier than departure_date')
            if arr_date > dep_date and not self.crosses_midnight:
                raise TransferValidationError(
                    'crosses_midnight must be True when arrival_date is after departure_date'
                )
            if arr_date == dep_date and self.crosses_midnight:
                raise TransferValidationError(
                    'crosses_midnight cannot be True when departure_date equals arrival_date'
                )
        try:
            parsed_time = parse_local_time_hhmm(self.arrival_local_time)
        except ValueError as exc:
            raise TransferValidationError('arrival_local_time must match 24-hour HH:MM') from exc
        if parsed_time is None:
            raise TransferValidationError('arrival_local_time is required (HH:MM)')
        object.__setattr__(self, 'flight_number', normalized)
        object.__setattr__(self, 'arrival_local_time', f'{parsed_time.hour:02d}:{parsed_time.minute:02d}')

    @property
    def late_arrival_hotel_hold_risk(self) -> bool:
        """True when landing falls in 23:00-05:00 local time (risk of hotel no-show/midnight rollover)."""
        return is_cross_midnight_arrival(self.arrival_local_time)

    def to_dict(self) -> dict[str, object]:
        return {
            'flight_number': self.flight_number,
            'departure_date': self.departure_date.isoformat() if self.departure_date is not None else None,
            'arrival_date': self.arrival_date.isoformat(),
            'arrival_local_time': self.arrival_local_time,
            'crosses_midnight': self.crosses_midnight,
            'late_arrival_hotel_hold_risk': self.late_arrival_hotel_hold_risk,
        }


@dataclass(frozen=True)
class TransferSearchQuery:
    airport_code: str
    dropoff_area: str
    flight: FlightArrivalInfo
    passengers: int
    luggage_pieces: int
    direction: TransferDirection = 'airport_to_city'
    currency: str = 'USD'
    requires_non_cn_phone_support: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.airport_code, str):
            raise TransferValidationError('airport_code is required')
        code = self.airport_code.strip().upper()
        if not _IATA_RE.fullmatch(code):
            raise TransferValidationError('airport_code must be a 3-letter IATA code')
        if not isinstance(self.dropoff_area, str) or not self.dropoff_area.strip():
            raise TransferValidationError('dropoff_area is required')
        clean_area = self.dropoff_area.strip()
        if len(clean_area) > 200:
            raise TransferValidationError('dropoff_area must be <= 200 characters')
        assert_no_sensitive_data(clean_area, context='transfer_search.dropoff_area')
        if not isinstance(self.flight, FlightArrivalInfo):
            raise TransferValidationError('flight must be a FlightArrivalInfo instance')
        _require_strict_int(self.passengers, 'passengers', min_value=1, max_value=16)
        _require_strict_int(self.luggage_pieces, 'luggage_pieces', min_value=0, max_value=24)
        if self.direction not in ('airport_to_city', 'city_to_airport'):
            raise TransferValidationError("direction must be 'airport_to_city' or 'city_to_airport'")
        if type(self.requires_non_cn_phone_support) is not bool:
            raise TransferValidationError('requires_non_cn_phone_support must be a boolean')
        clean_currency = validate_currency(self.currency)
        object.__setattr__(self, 'airport_code', code)
        object.__setattr__(self, 'dropoff_area', clean_area)
        object.__setattr__(self, 'currency', clean_currency)


@dataclass(frozen=True)
class TransferOffer:
    offer_id: str
    supplier_id: str
    mode: FulfillmentMode
    mor_entity: str
    legal_entity: LegalEntity
    vehicle_class: str
    airport_code: str
    dropoff_area: str
    direction: TransferDirection
    flight: FlightArrivalInfo
    free_wait_minutes: int
    passengers: int
    luggage_pieces: int
    non_cn_contact_channel: NonCnContactChannel
    support_24x7_en: str
    price_minor: int
    taxes_and_fees_minor: int
    currency: str
    cancellation_summary: str
    quoted_at: datetime
    expires_at: datetime
    verified_status: Literal['verified', 'unknown'] = 'unknown'
    verified_source: str | None = None
    verified_at: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.offer_id, str) or not self.offer_id.strip():
            raise TransferValidationError('offer_id is required')
        if not isinstance(self.vehicle_class, str) or not self.vehicle_class.strip():
            raise TransferValidationError('vehicle_class is required')
        if not isinstance(self.flight, FlightArrivalInfo):
            raise TransferValidationError('flight must be a FlightArrivalInfo instance')
        _require_strict_int(self.free_wait_minutes, 'free_wait_minutes', min_value=0, max_value=360)
        _require_strict_int(self.passengers, 'passengers', min_value=1, max_value=16)
        _require_strict_int(self.luggage_pieces, 'luggage_pieces', min_value=0, max_value=24)
        if not isinstance(self.non_cn_contact_channel, NonCnContactChannel):
            raise TransferValidationError(
                'non_cn_contact_channel is mandatory for transfers (contact method without +86 mobile number)'
            )
        if not isinstance(self.support_24x7_en, str) or not self.support_24x7_en.strip():
            raise TransferValidationError('support_24x7_en is mandatory for transfers')
        clean_support = self.support_24x7_en.strip()
        if len(clean_support) > 256:
            raise TransferValidationError('support_24x7_en must be <= 256 characters')
        assert_no_sensitive_data(clean_support, context='transfer.support_24x7_en')
        assert_no_sensitive_data(self.cancellation_summary, context='transfer.cancellation_summary')
        validate_currency(self.currency)
        _require_strict_int(self.price_minor, 'price_minor', min_value=0)
        _require_strict_int(self.taxes_and_fees_minor, 'taxes_and_fees_minor', min_value=0)
        if self.taxes_and_fees_minor > self.price_minor:
            raise TransferValidationError('taxes_and_fees_minor cannot exceed tax-inclusive price_minor')
        object.__setattr__(self, 'support_24x7_en', clean_support)

    def to_quote(self, *, quote_id: str | None = None) -> Quote:
        return Quote(
            quote_id=quote_id or f'qt_{self.supplier_id}_{self.offer_id}',
            supplier_id=self.supplier_id,
            mor_entity=self.mor_entity,
            seller_name=self.mor_entity,
            legal_entity=self.legal_entity,
            mode=self.mode,
            product_type='transfer',
            bundle_category='transport',
            amount_minor=self.price_minor,
            taxes_and_fees_minor=self.taxes_and_fees_minor,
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
            'legal_entity': self.legal_entity,
            'vehicle_class': self.vehicle_class,
            'airport_code': self.airport_code,
            'dropoff_area': self.dropoff_area,
            'direction': self.direction,
            'flight': self.flight.to_dict(),
            'free_wait_minutes': self.free_wait_minutes,
            'passengers': self.passengers,
            'luggage_pieces': self.luggage_pieces,
            'non_cn_contact_channel': self.non_cn_contact_channel.to_dict(),
            'support_24x7_en': self.support_24x7_en,
            'price_minor': self.price_minor,
            'taxes_and_fees_minor': self.taxes_and_fees_minor,
            'currency': self.currency,
            'cancellation_summary': self.cancellation_summary,
            'quoted_at': _require_aware_utc(self.quoted_at, 'quoted_at').isoformat(),
            'expires_at': _require_aware_utc(self.expires_at, 'expires_at').isoformat(),
        }


@dataclass(frozen=True)
class TransferBookingResult:
    supplier_id: str
    supplier_order_id: str
    order_id: str
    status: Literal['confirmed', 'pending', 'unknown', 'failed']
    flight: FlightArrivalInfo
    free_wait_minutes: int
    passengers: int
    luggage_pieces: int
    non_cn_contact_channel: NonCnContactChannel
    support_24x7_en: str
    price_minor: int
    currency: str
    mor_entity: str
    meeting_point: str | None = None


@dataclass(frozen=True)
class TransferStatusResult:
    supplier_id: str
    supplier_order_id: str
    verdict: SupplierVerdict
    raw_status: str
    meeting_point: str | None = None


@dataclass(frozen=True)
class TransferCancelResult:
    supplier_id: str
    supplier_order_id: str
    status: Literal['cancelled', 'rejected', 'pending']
    refunded_amount_minor: int
    currency: str
    reason: str = ''


def validate_transfer_booking_contact(
    offer: TransferOffer,
    *,
    lead_passenger_name: str,
    contact_handle: str,
    has_cn_phone: bool,
) -> tuple[str, str]:
    clean_name = (lead_passenger_name or '').strip()
    clean_handle = (contact_handle or '').strip()
    if not clean_name:
        raise TransferValidationError('lead_passenger_name is required')
    if not clean_handle:
        raise TransferValidationError('contact_handle is required')
    assert_no_sensitive_data(clean_name, context='transfer_book.lead_passenger_name')
    assert_no_sensitive_data(clean_handle, context='transfer_book.contact_handle')
    if not has_cn_phone and not isinstance(offer.non_cn_contact_channel, NonCnContactChannel):
        raise TransferValidationError('non_cn_contact_channel is required when passenger has no +86 mobile number')
    if not offer.support_24x7_en.strip():
        raise TransferValidationError('support_24x7_en is mandatory for transfer booking')
    return clean_name, clean_handle


def encode_path_segment(value: str, field_name: str) -> str:
    """Validate and percent-encode a single URL path segment (rejects blank, '.', '..', slashes, ctrl)."""
    if not isinstance(value, str):
        raise TransferValidationError(f'{field_name} must be a string')
    cleaned = value.strip()
    if (
        not cleaned
        or value != cleaned
        or cleaned in ('.', '..')
        or '/' in cleaned
        or '\\' in cleaned
        or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value)
    ):
        raise TransferValidationError(f'invalid {field_name}')
    return quote(cleaned, safe='')


def sort_transfer_offers_neutral(offers: list[TransferOffer]) -> list[TransferOffer]:
    """Deterministic zero-commission-bias sorting: price ascending, offer ID."""
    return sorted(offers, key=lambda o: (o.price_minor, o.offer_id))


class TransferSupplierAdapter(ABC):
    """Unified interface for ADR-0018 Wave C3a airport transfer suppliers."""

    supplier_id: str
    mode: FulfillmentMode
    mor_entity: str
    legal_entity: LegalEntity

    @abstractmethod
    def search_transfers(self, query: TransferSearchQuery) -> list[TransferOffer]: ...

    @abstractmethod
    def book_transfer(
        self,
        order_id: str,
        offer: TransferOffer,
        *,
        client_request_id: str,
        lead_passenger_name: str,
        contact_handle: str,
        has_cn_phone: bool = False,
    ) -> TransferBookingResult: ...

    @abstractmethod
    def get_transfer_status(self, supplier_order_id: str) -> TransferStatusResult: ...

    @abstractmethod
    def cancel_transfer(self, supplier_order_id: str) -> TransferCancelResult: ...


__all__ = (
    'ALLOWED_NON_CN_CHANNEL_TYPES',
    'FlightArrivalInfo',
    'NonCnChannelType',
    'NonCnContactChannel',
    'SupplierAuthError',
    'SupplierNotConfiguredError',
    'SupplierOfferNotFoundError',
    'SupplierProtocolError',
    'SupplierTimeoutUnknownError',
    'TransferBookingRejectedError',
    'TransferBookingResult',
    'TransferCancelResult',
    'TransferDirection',
    'TransferOffer',
    'TransferSearchQuery',
    'TransferStatusResult',
    'TransferSupplierAdapter',
    'TransferSupplierError',
    'TransferValidationError',
    'encode_path_segment',
    'parse_non_cn_contact_channel',
    'sort_transfer_offers_neutral',
    'validate_transfer_booking_contact',
)
