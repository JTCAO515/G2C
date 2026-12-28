"""Airport transfer supplier adapters: Mozio, Ctrip TTD, Klook Transfers, and MockTransferAdapter.

All production adapters strictly fail closed when credentials or base URLs are missing and raise
``SupplierTimeoutUnknownError`` on 5xx / timeout during booking or cancellation (no blind retries).
"""
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
import threading
import time
from typing import Any, Callable, Literal, Mapping

import httpx

from ..esim.base import (
    SupplierAuthError,
    SupplierNotConfiguredError,
    SupplierProtocolError,
    SupplierTimeoutUnknownError,
    decimal_to_minor,
    request_idempotent_with_retry,
    utc_now,
    validate_base_url,
    validate_currency,
)
from .base import (
    NonCnContactChannel,
    TransferBookingRejectedError,
    TransferBookingResult,
    TransferCancelResult,
    TransferOffer,
    TransferSearchQuery,
    TransferStatusResult,
    TransferSupplierAdapter,
    TransferValidationError,
    encode_path_segment,
    parse_non_cn_contact_channel,
    sort_transfer_offers_neutral,
    validate_transfer_booking_contact,
)

ENV_MOZIO_API_KEY = 'CJ_MOZIO_API_KEY'
ENV_MOZIO_BASE_URL = 'CJ_MOZIO_BASE_URL'
ENV_CTRIP_TTD_APP_KEY = 'CJ_CTRIP_TTD_APP_KEY'
ENV_CTRIP_TTD_APP_SECRET = 'CJ_CTRIP_TTD_APP_SECRET'
ENV_CTRIP_TTD_BASE_URL = 'CJ_CTRIP_TTD_BASE_URL'
ENV_KLOOK_API_KEY = 'CJ_KLOOK_API_KEY'
ENV_KLOOK_BASE_URL = 'CJ_KLOOK_BASE_URL'

_QUOTE_TTL = timedelta(minutes=15)
MockTransferScenario = Literal['success', 'timeout_unknown', 'rejected']


def _parse_offer_row(
    row: Mapping[str, Any],
    *,
    supplier_id: str,
    mor_entity: str,
    legal_entity: Literal['HK', 'CN_GZ', 'US_NM'],
    query: TransferSearchQuery,
    now: datetime,
) -> TransferOffer:
    try:
        currency = validate_currency(str(row.get('currency') or query.currency))
    except ValueError as exc:
        raise SupplierProtocolError(f'{supplier_id} transfer offer invalid currency') from exc
    if currency != query.currency:
        raise SupplierProtocolError(f'{supplier_id} transfer offer currency mismatch')
    if 'price_minor' in row and row['price_minor'] is not None:
        if type(row['price_minor']) is not int or row['price_minor'] < 0:
            raise SupplierProtocolError(f'{supplier_id} invalid price_minor')
        price_minor = int(row['price_minor'])
    elif 'price' in row and row['price'] is not None and row['price'] != '':
        if isinstance(row['price'], bool):
            raise SupplierProtocolError(f'{supplier_id} invalid price')
        price_minor = decimal_to_minor(row['price'], currency=currency)
    else:
        raise SupplierProtocolError(f'{supplier_id} transfer offer missing price_minor/price')
    raw_tax = row.get('taxes_and_fees_minor', 0)
    if type(raw_tax) is not int or raw_tax < 0:
        raise SupplierProtocolError(f'{supplier_id} invalid taxes_and_fees_minor')
    try:
        channel = parse_non_cn_contact_channel(row.get('non_cn_contact_channel'))
        free_wait = row.get('free_wait_minutes')
        passengers = row.get('passengers', query.passengers)
        luggage = row.get('luggage_pieces', query.luggage_pieces)
        return TransferOffer(
            offer_id=str(row.get('offer_id') or row.get('id') or '').strip(),
            supplier_id=supplier_id,
            mode='L2',
            mor_entity=mor_entity,
            legal_entity=legal_entity,
            vehicle_class=str(row.get('vehicle_class') or 'Sedan').strip(),
            airport_code=query.airport_code,
            dropoff_area=query.dropoff_area,
            direction=query.direction,
            flight=query.flight,
            free_wait_minutes=free_wait,  # validated strict int >= 0
            passengers=passengers,
            luggage_pieces=luggage,
            non_cn_contact_channel=channel,
            support_24x7_en=str(row.get('support_24x7_en') or ''),
            price_minor=price_minor,
            taxes_and_fees_minor=raw_tax,
            currency=currency,
            cancellation_summary=str(row.get('cancellation_summary') or 'Subject to carrier cancellation terms.'),
            quoted_at=now,
            expires_at=now + _QUOTE_TTL,
            verified_status='unknown',
        )
    except (TransferValidationError, ValueError) as exc:
        raise SupplierProtocolError(f'{supplier_id} malformed transfer offer: {exc}') from exc


def _exec_http(
    http_client: httpx.Client | None,
    method: str,
    url: str,
    *,
    headers: Mapping[str, str],
    json_body: Mapping[str, Any] | None = None,
    content: bytes | None = None,
    idempotent_read: bool,
    timeout: float,
    max_retries: int,
    backoff_seconds: float,
    sleep_fn: Callable[[float], None],
    supplier_label: str,
) -> httpx.Response:
    def _run(client: httpx.Client) -> httpx.Response:
        if idempotent_read:
            return request_idempotent_with_retry(
                client,
                method,
                url,
                headers=headers,
                json_body=json_body,
                content=content,
                timeout=timeout,
                max_retries=max_retries,
                backoff_seconds=backoff_seconds,
                sleep_fn=sleep_fn,
            )
        try:
            return client.request(method, url, headers=headers, json=json_body, content=content, timeout=timeout)
        except httpx.ConnectError as exc:
            raise SupplierProtocolError(f'{supplier_label} connection failed before transmission') from exc
        except (httpx.TimeoutException, httpx.RemoteProtocolError, httpx.NetworkError) as exc:
            raise SupplierTimeoutUnknownError(
                f'{supplier_label} mutating request timed out; order must enter UNKNOWN for reconciliation'
            ) from exc

    if http_client is not None:
        return _run(http_client)
    with httpx.Client() as client:
        return _run(client)


class _HttpTransferAdapterBase(TransferSupplierAdapter):
    _search_path: str
    _book_path: str
    _status_path_template: str
    _cancel_method: str
    _cancel_path_template: str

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

    def _auth_and_base_url(self, body_text: str) -> tuple[str, dict[str, str]]:
        raise NotImplementedError

    def _call(
        self,
        method: str,
        path: str,
        *,
        json_body: Mapping[str, Any] | None = None,
        extra_headers: Mapping[str, str] | None = None,
        idempotent_read: bool,
    ) -> httpx.Response:
        body_text = json.dumps(json_body, separators=(',', ':'), sort_keys=True) if json_body is not None else ''
        base_url, headers = self._auth_and_base_url(body_text)
        if extra_headers:
            headers.update(extra_headers)
        content = body_text.encode('utf-8') if json_body is not None else None
        return _exec_http(
            self._http_client,
            method,
            f'{base_url}{path}',
            headers=headers,
            content=content,
            idempotent_read=idempotent_read,
            timeout=self._timeout,
            max_retries=self._max_retries,
            backoff_seconds=self._backoff,
            sleep_fn=self._sleep,
            supplier_label=self.supplier_id,
        )

    def search_transfers(self, query: TransferSearchQuery) -> list[TransferOffer]:
        self._auth_and_base_url('')
        payload = {
            'airport_code': query.airport_code,
            'dropoff_area': query.dropoff_area,
            'direction': query.direction,
            'flight': query.flight.to_dict(),
            'passengers': query.passengers,
            'luggage_pieces': query.luggage_pieces,
            'currency': query.currency,
            'requires_non_cn_phone_support': query.requires_non_cn_phone_support,
        }
        resp = self._call('POST', self._search_path, json_body=payload, idempotent_read=True)
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'{self.supplier_id} unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 400:
            raise SupplierProtocolError(f'{self.supplier_id} search error (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError(f'{self.supplier_id} search response is not JSON') from exc
        rows = body.get('offers') if isinstance(body, Mapping) else None
        if not isinstance(rows, list):
            raise SupplierProtocolError(f'{self.supplier_id} search response missing offers list')
        now = self._clock().astimezone(timezone.utc)
        offers = [
            _parse_offer_row(
                row,
                supplier_id=self.supplier_id,
                mor_entity=self.mor_entity,
                legal_entity=self.legal_entity,
                query=query,
                now=now,
            )
            for row in rows
            if isinstance(row, Mapping)
        ]
        return sort_transfer_offers_neutral(offers)

    def book_transfer(
        self,
        order_id: str,
        offer: TransferOffer,
        *,
        client_request_id: str,
        lead_passenger_name: str,
        contact_handle: str,
        has_cn_phone: bool = False,
    ) -> TransferBookingResult:
        if not order_id or not order_id.strip() or not client_request_id or not client_request_id.strip():
            raise TransferValidationError('order_id and client_request_id are required')
        clean_name, clean_handle = validate_transfer_booking_contact(
            offer,
            lead_passenger_name=lead_passenger_name,
            contact_handle=contact_handle,
            has_cn_phone=has_cn_phone,
        )
        self._auth_and_base_url('')
        payload = {
            'order_id': order_id,
            'offer_id': offer.offer_id,
            'flight': offer.flight.to_dict(),
            'passengers': offer.passengers,
            'luggage_pieces': offer.luggage_pieces,
            'free_wait_minutes': offer.free_wait_minutes,
            'non_cn_contact_channel': offer.non_cn_contact_channel.to_dict(),
            'support_24x7_en': offer.support_24x7_en,
            'lead_passenger_name': clean_name,
            'contact_handle': clean_handle,
            'has_cn_phone': has_cn_phone,
        }
        resp = self._call(
            'POST',
            self._book_path,
            json_body=payload,
            extra_headers={'Idempotency-Key': client_request_id.strip()},
            idempotent_read=False,
        )
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'{self.supplier_id} book unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 500:
            raise SupplierTimeoutUnknownError(
                f'{self.supplier_id} transfer booking upstream error (HTTP {resp.status_code}); '
                'order must enter UNKNOWN for reconciliation'
            )
        if resp.status_code >= 400:
            raise TransferBookingRejectedError(f'{self.supplier_id} transfer booking rejected (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError(f'{self.supplier_id} book response is not JSON') from exc
        if not isinstance(body, Mapping):
            raise SupplierProtocolError(f'{self.supplier_id} book response must be an object')
        supplier_order_id = str(body.get('reservation_id') or body.get('order_id') or '').strip()
        if not supplier_order_id:
            raise SupplierProtocolError(f'{self.supplier_id} book response missing supplier_order_id')
        if body.get('currency') is not None:
            try:
                got_currency = validate_currency(str(body['currency']))
            except ValueError as exc:
                raise SupplierProtocolError(f'{self.supplier_id} book invalid currency') from exc
            if got_currency != offer.currency:
                raise SupplierProtocolError(f'{self.supplier_id} book currency mismatch')
        raw_status = str(body.get('status') or '').strip().upper()
        if raw_status in ('CONFIRMED', 'OK', 'COMPLETED', 'RESERVED'):
            status: Literal['confirmed', 'pending', 'unknown', 'failed'] = 'confirmed'
        elif raw_status in ('PENDING', 'PROCESSING'):
            status = 'pending'
        elif raw_status in ('FAILED', 'REJECTED', 'CANCELLED'):
            status = 'failed'
        else:
            status = 'unknown'
        return TransferBookingResult(
            supplier_id=self.supplier_id,
            supplier_order_id=supplier_order_id,
            order_id=order_id,
            status=status,
            flight=offer.flight,
            free_wait_minutes=offer.free_wait_minutes,
            passengers=offer.passengers,
            luggage_pieces=offer.luggage_pieces,
            non_cn_contact_channel=offer.non_cn_contact_channel,
            support_24x7_en=offer.support_24x7_en,
            price_minor=offer.price_minor,
            currency=offer.currency,
            mor_entity=self.mor_entity,
            meeting_point=str(body.get('meeting_point') or '').strip() or None,
        )

    def get_transfer_status(self, supplier_order_id: str) -> TransferStatusResult:
        self._auth_and_base_url('')
        encoded_id = encode_path_segment(supplier_order_id, 'supplier_order_id')
        path = self._status_path_template.format(id=encoded_id)
        resp = self._call('GET', path, idempotent_read=True)
        if resp.status_code == 404:
            return TransferStatusResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                verdict='not_found',
                raw_status='not_found',
            )
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'{self.supplier_id} status unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 400:
            raise SupplierProtocolError(f'{self.supplier_id} status error (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError(f'{self.supplier_id} status response is not JSON') from exc
        raw = str((body or {}).get('status') or '').strip().lower() if isinstance(body, Mapping) else ''
        verdict = 'confirmed' if raw in ('confirmed', 'completed') else ('failed' if raw in ('cancelled', 'failed') else 'still_unknown')
        return TransferStatusResult(
            supplier_id=self.supplier_id,
            supplier_order_id=supplier_order_id,
            verdict=verdict,
            raw_status=raw or 'unknown',
            meeting_point=str((body or {}).get('meeting_point') or '').strip() or None if isinstance(body, Mapping) else None,
        )

    def cancel_transfer(self, supplier_order_id: str) -> TransferCancelResult:
        self._auth_and_base_url('')
        encoded_id = encode_path_segment(supplier_order_id, 'supplier_order_id')
        path = self._cancel_path_template.format(id=encoded_id)
        resp = self._call(self._cancel_method, path, idempotent_read=False)
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'{self.supplier_id} cancel unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 500:
            raise SupplierTimeoutUnknownError(
                f'{self.supplier_id} transfer cancel upstream error (HTTP {resp.status_code}); reconcile required'
            )
        if resp.status_code in (404, 409, 422):
            return TransferCancelResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                status='rejected',
                refunded_amount_minor=0,
                currency='USD',
                reason=f'{self.supplier_id} declined cancellation.',
            )
        if resp.status_code >= 400:
            raise SupplierProtocolError(f'{self.supplier_id} cancel error (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError(f'{self.supplier_id} cancel response is not JSON') from exc
        raw_refund = body.get('refunded_amount_minor', 0) if isinstance(body, Mapping) else 0
        if type(raw_refund) is not int or raw_refund < 0:
            raise SupplierProtocolError(f'{self.supplier_id} invalid refunded_amount_minor')
        try:
            currency = validate_currency(str((body or {}).get('currency') or 'USD')) if isinstance(body, Mapping) else 'USD'
        except ValueError as exc:
            raise SupplierProtocolError(f'{self.supplier_id} cancel invalid currency') from exc
        return TransferCancelResult(
            supplier_id=self.supplier_id,
            supplier_order_id=supplier_order_id,
            status='cancelled',
            refunded_amount_minor=raw_refund,
            currency=currency,
            reason=f'Cancelled via {self.supplier_id}.',
        )


class MozioAdapter(_HttpTransferAdapterBase):
    """Mozio airport transfer adapter slot (``CJ_MOZIO_API_KEY``, ``CJ_MOZIO_BASE_URL``)."""

    supplier_id = 'mozio'
    mode = 'L2'
    mor_entity = 'Mozio'
    legal_entity = 'HK'
    _search_path = '/search/'
    _book_path = '/reservations/'
    _status_path_template = '/reservations/{id}/'
    _cancel_method = 'DELETE'
    _cancel_path_template = '/reservations/{id}/'

    def _auth_and_base_url(self, body_text: str) -> tuple[str, dict[str, str]]:
        api_key = (self._env.get(ENV_MOZIO_API_KEY) or '').strip()
        raw_url = (self._env.get(ENV_MOZIO_BASE_URL) or '').strip()
        if not api_key or not raw_url:
            raise SupplierNotConfiguredError(
                'mozio not configured: set CJ_MOZIO_API_KEY and CJ_MOZIO_BASE_URL'
            )
        base_url = validate_base_url(raw_url, allow_http_local=self._allow_http_local)
        return base_url, {
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'API-KEY': api_key,
        }


class CtripTtdTransferAdapter(_HttpTransferAdapterBase):
    """Ctrip TTD transfer slot (``CJ_CTRIP_TTD_APP_KEY``, ``CJ_CTRIP_TTD_APP_SECRET``, ``CJ_CTRIP_TTD_BASE_URL``)."""

    supplier_id = 'ctrip_ttd'
    mode = 'L2'
    mor_entity = 'Trip.com Group'
    legal_entity = 'CN_GZ'
    _search_path = '/transfers/search'
    _book_path = '/transfers/orders'
    _status_path_template = '/transfers/orders/{id}'
    _cancel_method = 'POST'
    _cancel_path_template = '/transfers/orders/{id}/cancel'

    def _auth_and_base_url(self, body_text: str) -> tuple[str, dict[str, str]]:
        app_key = (self._env.get(ENV_CTRIP_TTD_APP_KEY) or '').strip()
        app_secret = (self._env.get(ENV_CTRIP_TTD_APP_SECRET) or '').strip()
        raw_url = (self._env.get(ENV_CTRIP_TTD_BASE_URL) or '').strip()
        if not app_key or not app_secret or not raw_url:
            raise SupplierNotConfiguredError(
                'ctrip_ttd transfer slot not configured: set CJ_CTRIP_TTD_APP_KEY, '
                'CJ_CTRIP_TTD_APP_SECRET, and CJ_CTRIP_TTD_BASE_URL'
            )
        base_url = validate_base_url(raw_url, allow_http_local=self._allow_http_local)
        ts = str(int(self._clock().timestamp()))
        sig = hmac.new(app_secret.encode('utf-8'), f'{ts}{app_key}{body_text}'.encode('utf-8'), hashlib.sha256).hexdigest()
        return base_url, {
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'X-App-Key': app_key,
            'X-Timestamp': ts,
            'X-Signature': sig,
        }


class KlookTransferAdapter(_HttpTransferAdapterBase):
    """Klook Transfers slot (``CJ_KLOOK_API_KEY``, ``CJ_KLOOK_BASE_URL``)."""

    supplier_id = 'klook'
    mode = 'L2'
    mor_entity = 'Klook'
    legal_entity = 'HK'
    _search_path = '/v3/transfers/search'
    _book_path = '/v3/transfers/orders'
    _status_path_template = '/v3/transfers/orders/{id}'
    _cancel_method = 'POST'
    _cancel_path_template = '/v3/transfers/orders/{id}/cancel'

    def _auth_and_base_url(self, body_text: str) -> tuple[str, dict[str, str]]:
        api_key = (self._env.get(ENV_KLOOK_API_KEY) or '').strip()
        raw_url = (self._env.get(ENV_KLOOK_BASE_URL) or '').strip()
        if not api_key or not raw_url:
            raise SupplierNotConfiguredError(
                'klook transfer slot not configured: set CJ_KLOOK_API_KEY and CJ_KLOOK_BASE_URL'
            )
        base_url = validate_base_url(raw_url, allow_http_local=self._allow_http_local)
        return base_url, {
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'X-API-Key': api_key,
        }


class MockTransferAdapter(TransferSupplierAdapter):
    """Deterministic sandbox airport transfer adapter (requires ``sandbox_enabled=True``)."""

    def __init__(
        self,
        *,
        sandbox_enabled: bool = False,
        supplier_id: str = 'mozio',
        mor_entity: str = 'Mozio',
        legal_entity: Literal['HK', 'CN_GZ', 'US_NM'] = 'HK',
        default_scenario: MockTransferScenario = 'success',
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        if not sandbox_enabled:
            raise SupplierNotConfiguredError('MockTransferAdapter requires explicit sandbox_enabled=True')
        self.supplier_id = supplier_id
        self.mode = 'L2'
        self.mor_entity = mor_entity
        self.legal_entity = legal_entity
        self._default_scenario: MockTransferScenario = default_scenario
        self._scenario_by_key: dict[str, MockTransferScenario] = {}
        self._unknown_verdict: dict[str, Literal['confirmed', 'failed', 'not_found', 'still_unknown']] = {}
        self._bookings: dict[str, TransferBookingResult] = {}
        self._results_by_key: dict[str, TransferBookingResult] = {}
        self._timeout_by_key: dict[str, str] = {}
        self._lock = threading.Lock()
        self._clock = clock
        self.book_call_count = 0

    def set_key_scenario(self, client_request_id: str, scenario: MockTransferScenario) -> None:
        with self._lock:
            self._scenario_by_key[client_request_id] = scenario

    def set_unknown_resolution(
        self,
        supplier_order_id: str,
        verdict: Literal['confirmed', 'failed', 'not_found', 'still_unknown'],
    ) -> None:
        with self._lock:
            self._unknown_verdict[supplier_order_id] = verdict

    def search_transfers(self, query: TransferSearchQuery) -> list[TransferOffer]:
        now = self._clock().astimezone(timezone.utc)
        offers = [
            TransferOffer(
                offer_id=f'trf-{query.airport_code.lower()}-sedan-01',
                supplier_id=self.supplier_id,
                mode='L2',
                mor_entity=self.mor_entity,
                legal_entity=self.legal_entity,
                vehicle_class='Comfort Sedan',
                airport_code=query.airport_code,
                dropoff_area=query.dropoff_area,
                direction=query.direction,
                flight=query.flight,
                free_wait_minutes=60,
                passengers=query.passengers,
                luggage_pieces=query.luggage_pieces,
                non_cn_contact_channel=NonCnContactChannel(
                    channel_type='meet_and_greet_sign',
                    instruction=(
                        f'Driver waits at {query.airport_code} Arrivals Exit holding a G2C name sign; '
                        'reachable via in-app chat without +86 mobile.'
                    ),
                ),
                support_24x7_en='24/7 English Dispatch: support-sandbox@go2china.invalid / +852-0000-0101',
                price_minor=4800,
                taxes_and_fees_minor=400,
                currency=query.currency,
                cancellation_summary='Free cancellation up to 24 hours before flight arrival (sandbox).',
                quoted_at=now,
                expires_at=now + _QUOTE_TTL,
                verified_status='unknown',
            ),
            TransferOffer(
                offer_id=f'trf-{query.airport_code.lower()}-mpv-02',
                supplier_id=self.supplier_id,
                mode='L2',
                mor_entity=self.mor_entity,
                legal_entity=self.legal_entity,
                vehicle_class='Business MPV (6-Seater)',
                airport_code=query.airport_code,
                dropoff_area=query.dropoff_area,
                direction=query.direction,
                flight=query.flight,
                free_wait_minutes=90,
                passengers=query.passengers,
                luggage_pieces=query.luggage_pieces,
                non_cn_contact_channel=NonCnContactChannel(
                    channel_type='whatsapp',
                    instruction=(
                        f'Carrier WhatsApp dispatcher sends live pickup bay & sign details for {query.airport_code} '
                        '(no +86 phone required).'
                    ),
                ),
                support_24x7_en='24/7 English Dispatch: support-sandbox@go2china.invalid / +852-0000-0101',
                price_minor=6900,
                taxes_and_fees_minor=600,
                currency=query.currency,
                cancellation_summary='Free cancellation up to 24 hours before flight arrival (sandbox).',
                quoted_at=now,
                expires_at=now + _QUOTE_TTL,
                verified_status='unknown',
            ),
        ]
        return sort_transfer_offers_neutral(offers)

    def book_transfer(
        self,
        order_id: str,
        offer: TransferOffer,
        *,
        client_request_id: str,
        lead_passenger_name: str,
        contact_handle: str,
        has_cn_phone: bool = False,
    ) -> TransferBookingResult:
        if not order_id or not order_id.strip() or not client_request_id or not client_request_id.strip():
            raise TransferValidationError('order_id and client_request_id are required')
        validate_transfer_booking_contact(
            offer,
            lead_passenger_name=lead_passenger_name,
            contact_handle=contact_handle,
            has_cn_phone=has_cn_phone,
        )
        with self._lock:
            if client_request_id in self._results_by_key:
                return self._results_by_key[client_request_id]
            if client_request_id in self._timeout_by_key:
                prior_sid = self._timeout_by_key[client_request_id]
                raise SupplierTimeoutUnknownError(
                    f'mock transfer timeout (idempotent replay); reconcile supplier_order_id={prior_sid}',
                    supplier_order_id=prior_sid,
                )
            self.book_call_count += 1
            scenario = self._scenario_by_key.get(client_request_id, self._default_scenario)
            digest = hashlib.sha256(f'{self.supplier_id}:{client_request_id}'.encode('utf-8')).hexdigest().upper()
            supplier_order_id = f'TRF-{digest[:12]}'
            if scenario == 'rejected':
                raise TransferBookingRejectedError('mock transfer rejected')
            result = TransferBookingResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                order_id=order_id,
                status='unknown' if scenario == 'timeout_unknown' else 'confirmed',
                flight=offer.flight,
                free_wait_minutes=offer.free_wait_minutes,
                passengers=offer.passengers,
                luggage_pieces=offer.luggage_pieces,
                non_cn_contact_channel=offer.non_cn_contact_channel,
                support_24x7_en=offer.support_24x7_en,
                price_minor=offer.price_minor,
                currency=offer.currency,
                mor_entity=self.mor_entity,
                meeting_point=f'{offer.airport_code} International Arrivals Hall, Pillar A2',
            )
            self._bookings[supplier_order_id] = result
            if scenario == 'timeout_unknown':
                self._timeout_by_key[client_request_id] = supplier_order_id
                raise SupplierTimeoutUnknownError(
                    f'mock transfer timed out; reconcile supplier_order_id={supplier_order_id}',
                    supplier_order_id=supplier_order_id,
                )
            self._results_by_key[client_request_id] = result
            return result

    def get_transfer_status(self, supplier_order_id: str) -> TransferStatusResult:
        with self._lock:
            booking = self._bookings.get(supplier_order_id)
            if booking is None:
                return TransferStatusResult(
                    supplier_id=self.supplier_id,
                    supplier_order_id=supplier_order_id,
                    verdict='not_found',
                    raw_status='NOT_FOUND',
                )
            if booking.status == 'unknown':
                verdict = self._unknown_verdict.get(supplier_order_id, 'confirmed')
                return TransferStatusResult(
                    supplier_id=self.supplier_id,
                    supplier_order_id=supplier_order_id,
                    verdict=verdict,
                    raw_status=verdict.upper(),
                    meeting_point=booking.meeting_point if verdict == 'confirmed' else None,
                )
            return TransferStatusResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                verdict='confirmed' if booking.status == 'confirmed' else 'failed',
                raw_status=booking.status.upper(),
                meeting_point=booking.meeting_point,
            )

    def cancel_transfer(self, supplier_order_id: str) -> TransferCancelResult:
        with self._lock:
            booking = self._bookings.get(supplier_order_id)
            if booking is None:
                return TransferCancelResult(
                    supplier_id=self.supplier_id,
                    supplier_order_id=supplier_order_id,
                    status='rejected',
                    refunded_amount_minor=0,
                    currency='USD',
                    reason='Mock transfer not found.',
                )
            return TransferCancelResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                status='cancelled',
                refunded_amount_minor=booking.price_minor,
                currency=booking.currency,
                reason='Cancelled in sandbox mode.',
            )


__all__ = (
    'CtripTtdTransferAdapter',
    'ENV_CTRIP_TTD_APP_KEY',
    'ENV_CTRIP_TTD_APP_SECRET',
    'ENV_CTRIP_TTD_BASE_URL',
    'ENV_KLOOK_API_KEY',
    'ENV_KLOOK_BASE_URL',
    'ENV_MOZIO_API_KEY',
    'ENV_MOZIO_BASE_URL',
    'KlookTransferAdapter',
    'MockTransferAdapter',
    'MozioAdapter',
)
