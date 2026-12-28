"""Nuitée Connect / LiteAPI L2 hotel adapter + deterministic sandbox MockLiteApiAdapter.

Environment variables:
  - CJ_LITEAPI_API_KEY (required; fail-closed when missing)
  - CJ_LITEAPI_BASE_URL (default: https://api.liteapi.travel/v3.0)
  - CJ_LITEAPI_WEBHOOK_SECRET (required for L2 Payment SDK receipt & webhook verification)
  - CJ_LITEAPI_DEFAULT_MARGIN_BPS (optional integer 0..5000; default 0)

ADR-0018 L2 invariants:
  - ``mode='L2'``, ``mor_entity='Nuitee'``, ``legal_entity='HK'``.
  - Upstream LiteAPI v3.0 calls always pass ``margin: 0`` to fetch net prices; local markup is
    applied exactly once (never double-counted).
  - ``/prebook`` enforces explicit ``usePaymentSdk: true`` and SDK session credentials.
  - ``/book`` verifies the L2 receipt via ``payments/supplier_sdk.py`` before submitting and
    never retries blindly on 5xx / timeout / network errors (raises ``SupplierTimeoutUnknownError``).
  - ``foreign_guest_acceptance`` fails closed to ``'unknown'`` without verified source + date.
  - ``LookToBookGuard`` blocks vague searches and rate-limits before calling upstream APIs.
"""
from datetime import date, datetime, timedelta, timezone
import hashlib
import hmac
import os
import threading
import time
from typing import Any, Callable, Literal, Mapping

import httpx

from ...orders.pii_guard import assert_no_sensitive_data
from ...payments.supplier_sdk import (
    ReceiptDeduplicator,
    SupplierSdkReceipt,
    verify_supplier_sdk_receipt,
)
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
    ForeignGuestAcceptance,
    HotelBookingRejectedError,
    HotelBookingResult,
    HotelCancelResult,
    HotelOrderStatusResult,
    HotelPaymentContractError,
    HotelPrebookResult,
    HotelRateOffer,
    HotelSearchQuery,
    HotelSupplierAdapter,
    LookToBookGuard,
    compute_margin_minor,
    encode_path_segment,
    parse_foreign_guest_acceptance,
    sort_hotel_offers_neutral,
    validate_late_arrival_note,
    validate_margin_bps,
)

ENV_API_KEY = 'CJ_LITEAPI_API_KEY'
ENV_BASE_URL = 'CJ_LITEAPI_BASE_URL'
ENV_WEBHOOK_SECRET = 'CJ_LITEAPI_WEBHOOK_SECRET'
ENV_DEFAULT_MARGIN_BPS = 'CJ_LITEAPI_DEFAULT_MARGIN_BPS'
DEFAULT_BASE_URL = 'https://api.liteapi.travel/v3.0'
MOR_ENTITY = 'Nuitee'
_QUOTE_TTL = timedelta(minutes=15)
_PREBOOK_TTL = timedelta(minutes=10)
_MAX_PREBOOK_PRICE_DRIFT_BPS = 500

MockHotelScenario = Literal['success', 'timeout_unknown', 'rejected']


def verify_liteapi_webhook_signature(
    raw_body: bytes,
    signature_header: str | None,
    *,
    env: Mapping[str, str] | None = None,
) -> bool:
    """Verify LiteAPI webhook HMAC-SHA256 signature (fail-closed when secret or header missing)."""
    source = os.environ if env is None else env
    secret = (source.get(ENV_WEBHOOK_SECRET) or '').strip()
    if not secret:
        raise SupplierNotConfiguredError('CJ_LITEAPI_WEBHOOK_SECRET is required for webhook verification')
    if not signature_header or not signature_header.strip():
        return False
    provided = signature_header.strip().lower()
    if provided.startswith('sha256='):
        provided = provided[7:]
    expected = hmac.new(secret.encode('utf-8'), raw_body, hashlib.sha256).hexdigest().lower()
    return hmac.compare_digest(expected, provided)


def _split_guest_name(guest_name: str) -> tuple[str, str]:
    cleaned = guest_name.strip()
    if not cleaned:
        raise ValueError('guest_name is required')
    assert_no_sensitive_data(cleaned, context='hotel_book.guest_name')
    parts = cleaned.split(None, 1)
    first = parts[0]
    last = parts[1] if len(parts) > 1 else parts[0]
    return first, last


def _validate_guest_email(guest_email: str) -> str:
    cleaned = guest_email.strip()
    if '@' not in cleaned or len(cleaned) > 254 or any(ch.isspace() for ch in cleaned):
        raise ValueError('valid guest_email is required')
    assert_no_sensitive_data(cleaned, context='hotel_book.guest_email')
    return cleaned


def _parse_money_minor(value: Any, *, field_name: str, currency: str) -> int:
    if isinstance(value, bool) or value is None:
        raise SupplierProtocolError(f'liteapi response missing or invalid {field_name}')
    return decimal_to_minor(value, currency=currency)


def _extract_minor_and_currency(obj: Mapping[str, Any], *, default_currency: str) -> tuple[int, str]:
    currency = validate_currency(str(obj.get('currency') or default_currency))
    if 'amount_minor' in obj and type(obj['amount_minor']) is int:
        amt = int(obj['amount_minor'])
        if amt < 0:
            raise SupplierProtocolError('liteapi response contains negative amount_minor')
    else:
        amt = _parse_money_minor(obj.get('amount'), field_name='amount', currency=currency)
    return amt, currency


class NuiteeLiteApiAdapter(HotelSupplierAdapter):
    """Production L2 adapter for Nuitée Connect / LiteAPI (supplier-hosted Payment SDK MoR)."""

    supplier_id = 'nuitee_liteapi'
    mode = 'L2'
    mor_entity = MOR_ENTITY
    legal_entity = 'HK'

    def __init__(
        self,
        *,
        env: Mapping[str, str] | None = None,
        look_to_book_guard: LookToBookGuard | None = None,
        http_client: httpx.Client | None = None,
        timeout_seconds: float = 10.0,
        max_retries: int = 2,
        backoff_seconds: float = 0.05,
        allow_http_local: bool = False,
        clock: Callable[[], datetime] = utc_now,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._env = os.environ if env is None else env
        self._clock = clock
        self._guard = look_to_book_guard if look_to_book_guard is not None else LookToBookGuard(clock=clock)
        self._http_client = http_client
        self._timeout = timeout_seconds
        self._max_retries = max_retries
        self._backoff = backoff_seconds
        self._allow_http_local = allow_http_local
        self._sleep = sleep_fn

    @property
    def look_to_book_guard(self) -> LookToBookGuard:
        return self._guard

    def _credentials(self) -> tuple[str, str]:
        api_key = (self._env.get(ENV_API_KEY) or '').strip()
        raw_base_url = (self._env.get(ENV_BASE_URL) or DEFAULT_BASE_URL).strip()
        if not api_key:
            raise SupplierNotConfiguredError('liteapi not configured: set CJ_LITEAPI_API_KEY')
        base_url = validate_base_url(raw_base_url, allow_http_local=self._allow_http_local)
        return api_key, base_url

    def _webhook_secret(self) -> str:
        secret = (self._env.get(ENV_WEBHOOK_SECRET) or '').strip()
        if not secret:
            raise SupplierNotConfiguredError(
                'liteapi webhook secret missing: set CJ_LITEAPI_WEBHOOK_SECRET for L2 receipt verification'
            )
        return secret

    def resolve_margin_bps(self, override: int | None = None) -> int:
        if override is not None:
            return validate_margin_bps(override)
        raw = (self._env.get(ENV_DEFAULT_MARGIN_BPS) or '').strip()
        if not raw:
            return 0
        try:
            parsed = int(raw)
        except ValueError as exc:
            raise SupplierNotConfiguredError('CJ_LITEAPI_DEFAULT_MARGIN_BPS must be an integer 0..5000') from exc
        try:
            return validate_margin_bps(parsed)
        except ValueError as exc:
            raise SupplierNotConfiguredError(str(exc)) from exc

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: Mapping[str, Any] | None = None,
        extra_headers: Mapping[str, str] | None = None,
        idempotent_read: bool,
    ) -> httpx.Response:
        api_key, base_url = self._credentials()
        headers = {'Accept': 'application/json', 'X-API-Key': api_key}
        if extra_headers:
            headers.update(extra_headers)
        url = f'{base_url}{path}'

        def _exec(client: httpx.Client) -> httpx.Response:
            if idempotent_read:
                return request_idempotent_with_retry(
                    client,
                    method,
                    url,
                    headers=headers,
                    json_body=json_body,
                    timeout=self._timeout,
                    max_retries=self._max_retries,
                    backoff_seconds=self._backoff,
                    sleep_fn=self._sleep,
                )
            try:
                return client.request(
                    method,
                    url,
                    headers=headers,
                    json=json_body,
                    timeout=self._timeout,
                )
            except httpx.ConnectError as exc:
                raise SupplierProtocolError('liteapi connection failed before transmission') from exc
            except (httpx.TimeoutException, httpx.RemoteProtocolError, httpx.NetworkError) as exc:
                raise SupplierTimeoutUnknownError(
                    'liteapi mutating request timed out; order must enter UNKNOWN for reconciliation'
                ) from exc

        if self._http_client is not None:
            return _exec(self._http_client)
        with httpx.Client() as client:
            return _exec(client)

    def _parse_offer(
        self,
        hotel_row: Mapping[str, Any],
        rate_row: Mapping[str, Any],
        *,
        query: HotelSearchQuery,
        margin_bps: int,
        now: datetime,
    ) -> HotelRateOffer:
        offer_id = str(rate_row.get('offerId') or rate_row.get('offer_id') or '').strip()
        hotel_id = str(hotel_row.get('hotelId') or hotel_row.get('id') or '').strip()
        hotel_name = str(hotel_row.get('name') or hotel_row.get('hotelName') or '').strip()
        room_name = str(rate_row.get('name') or rate_row.get('roomName') or 'Standard Room').strip()
        if not offer_id or not hotel_id or not hotel_name:
            raise SupplierProtocolError('liteapi rate offer missing required identifiers')

        try:
            retail_rate = rate_row.get('retailRate') if isinstance(rate_row.get('retailRate'), Mapping) else {}
            totals = retail_rate.get('total') if isinstance(retail_rate.get('total'), list) else []
            if totals and isinstance(totals[0], Mapping):
                net_minor, currency = _extract_minor_and_currency(totals[0], default_currency=query.currency)
            elif 'net_amount_minor' in rate_row and type(rate_row['net_amount_minor']) is int:
                net_minor = int(rate_row['net_amount_minor'])
                if net_minor < 0:
                    raise SupplierProtocolError('liteapi net_amount_minor cannot be negative')
                currency = validate_currency(str(rate_row.get('currency') or query.currency))
            else:
                raise SupplierProtocolError('liteapi rate missing monetary total')

            if currency != query.currency:
                raise SupplierProtocolError('liteapi rate currency mismatch')

            taxes_list = retail_rate.get('taxesAndFees') if isinstance(retail_rate.get('taxesAndFees'), list) else []
            taxes_minor = 0
            for tax in taxes_list:
                if isinstance(tax, Mapping) and tax.get('included', True):
                    tax_amt, tax_cur = _extract_minor_and_currency(tax, default_currency=currency)
                    if tax_cur != currency:
                        raise SupplierProtocolError('liteapi tax currency mismatch')
                    taxes_minor += tax_amt

            margin_minor = compute_margin_minor(net_minor, margin_bps)
            gross_minor = net_minor + margin_minor
            if taxes_minor > gross_minor:
                raise SupplierProtocolError('liteapi taxes exceed gross total')

            fg_raw = hotel_row.get('foreignGuestAcceptance') or rate_row.get('foreignGuestAcceptance')
            if isinstance(fg_raw, Mapping):
                acceptance = parse_foreign_guest_acceptance(
                    fg_raw.get('status'),
                    source=fg_raw.get('source'),
                    verified_at=fg_raw.get('verified_at') or fg_raw.get('verifiedDate'),
                    now=now,
                )
            else:
                acceptance = ForeignGuestAcceptance(status='unknown')

            cancel_policies = rate_row.get('cancellationPolicies')
            if isinstance(cancel_policies, Mapping) and cancel_policies.get('summary'):
                cancel_summary = str(cancel_policies['summary']).strip()
            elif isinstance(rate_row.get('cancellationSummary'), str) and rate_row['cancellationSummary'].strip():
                cancel_summary = rate_row['cancellationSummary'].strip()
            else:
                cancel_summary = 'Cancellation policy subject to LiteAPI / property terms before confirmation.'

            return HotelRateOffer(
                offer_id=offer_id,
                supplier_id=self.supplier_id,
                mode='L2',
                mor_entity=self.mor_entity,
                legal_entity='HK',
                hotel_id=hotel_id,
                hotel_name=hotel_name,
                city=query.city,
                room_name=room_name,
                checkin=query.checkin,
                checkout=query.checkout,
                adults=query.adults,
                children=query.children,
                net_amount_minor=net_minor,
                margin_bps=margin_bps,
                margin_amount_minor=margin_minor,
                taxes_and_fees_minor=taxes_minor,
                gross_amount_minor=gross_minor,
                currency=currency,
                foreign_guest_acceptance=acceptance,
                cancellation_summary=cancel_summary,
                quoted_at=now,
                expires_at=now + _QUOTE_TTL,
                estimated_arrival_local_time=query.estimated_arrival_local_time,
                late_arrival_risk=query.late_arrival_risk,
                late_arrival_note=query.late_arrival_note,
                use_payment_sdk=True,
            )
        except HotelPaymentContractError:
            raise
        except ValueError as exc:
            raise SupplierProtocolError(f'liteapi malformed rate offer: {exc}') from exc

    def search_rates(
        self,
        query: HotelSearchQuery,
        *,
        session_id: str,
        subject_id: str,
        margin_bps: int | None = None,
    ) -> list[HotelRateOffer]:
        # Fail-closed on API credentials, webhook secret, margin config AND Look-to-Book guard.
        self._credentials()
        self._webhook_secret()
        effective_margin_bps = self.resolve_margin_bps(margin_bps)
        self._guard.check_and_record_search(query, session_id=session_id, subject_id=subject_id)

        payload: dict[str, Any] = {
            'cityName': query.city,
            'countryCode': query.country_code,
            'checkin': query.checkin.isoformat(),
            'checkout': query.checkout.isoformat(),
            'currency': query.currency,
            'occupancies': [
                {
                    'adults': query.adults,
                    'children': [8] * query.children,
                }
            ],
            # Always request net rate (margin=0) and apply local margin_bps exactly once.
            'margin': 0,
        }
        resp = self._request('POST', '/hotels/rates', json_body=payload, idempotent_read=True)
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'liteapi unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 400:
            raise SupplierProtocolError(f'liteapi rates error (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('liteapi rates response is not JSON') from exc
        data_rows = body.get('data') if isinstance(body, Mapping) else None
        if not isinstance(data_rows, list):
            raise SupplierProtocolError('liteapi rates response missing data list')
        now = self._clock().astimezone(timezone.utc)
        offers: list[HotelRateOffer] = []
        for hotel_row in data_rows:
            if not isinstance(hotel_row, Mapping):
                continue
            room_types = hotel_row.get('roomTypes') or []
            for room_type in room_types:
                if not isinstance(room_type, Mapping):
                    continue
                rates = room_type.get('rates') or []
                for rate in rates:
                    if isinstance(rate, Mapping):
                        offers.append(
                            self._parse_offer(hotel_row, rate, query=query, margin_bps=effective_margin_bps, now=now)
                        )
        return sort_hotel_offers_neutral(offers)

    def prebook(
        self,
        offer: HotelRateOffer,
        *,
        client_request_id: str,
        late_arrival_note: str | None = None,
    ) -> HotelPrebookResult:
        if not client_request_id or not client_request_id.strip():
            raise ValueError('client_request_id is required')
        effective_note = late_arrival_note if late_arrival_note is not None else offer.late_arrival_note
        risk, clean_note = validate_late_arrival_note(
            offer.estimated_arrival_local_time,
            effective_note,
            required_on_risk=True,
        )
        if offer.use_payment_sdk is not True:
            raise HotelPaymentContractError('LiteAPI L2 prebook requires usePaymentSdk=true')
        self._credentials()
        self._webhook_secret()
        payload = {
            'offerId': offer.offer_id,
            'usePaymentSdk': True,
            'margin': 0,
        }
        if clean_note:
            payload['specialRequests'] = clean_note
        resp = self._request(
            'POST',
            '/prebook',
            json_body=payload,
            extra_headers={'Idempotency-Key': client_request_id.strip()},
            idempotent_read=False,
        )
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'liteapi prebook unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 500:
            raise SupplierTimeoutUnknownError(
                f'liteapi prebook upstream error (HTTP {resp.status_code}); reconcile required'
            )
        if resp.status_code >= 400:
            raise HotelBookingRejectedError(f'liteapi prebook rejected (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('liteapi prebook response is not JSON') from exc
        data = body.get('data') if isinstance(body, Mapping) and isinstance(body.get('data'), Mapping) else body
        if not isinstance(data, Mapping):
            raise SupplierProtocolError('liteapi prebook response must be a JSON object')
        sdk_flag = data.get('usePaymentSdk')
        sdk_enabled_flag = data.get('paymentSdkEnabled')
        if sdk_flag is False or sdk_enabled_flag is False:
            raise HotelPaymentContractError('liteapi prebook did not preserve usePaymentSdk=true')
        if sdk_flag is not True and sdk_enabled_flag is not True:
            raise HotelPaymentContractError('liteapi prebook missing explicit usePaymentSdk=true confirmation')
        prebook_id = str(data.get('prebookId') or data.get('id') or '').strip()
        if not prebook_id:
            raise SupplierProtocolError('liteapi prebook response missing prebookId')
        try:
            currency = validate_currency(str(data.get('currency') or offer.currency))
        except ValueError as exc:
            raise SupplierProtocolError(f'liteapi prebook invalid currency: {exc}') from exc
        if currency != offer.currency:
            raise SupplierProtocolError('liteapi prebook currency mismatch')
        sdk_session: dict[str, str] = {}
        for key in ('transactionId', 'secretKey'):
            val = data.get(key)
            if not isinstance(val, str) or not val.strip():
                raise HotelPaymentContractError(f'liteapi prebook missing required Payment SDK field: {key}')
            sdk_session[key] = val.strip()
        if 'price' in data and data['price'] is not None:
            prebook_net_minor = _parse_money_minor(data['price'], field_name='price', currency=currency)
            recalculated_margin = compute_margin_minor(prebook_net_minor, offer.margin_bps)
            gross_minor = prebook_net_minor + recalculated_margin
            price_delta_minor = gross_minor - offer.gross_amount_minor
            price_changed = price_delta_minor != 0
            if price_delta_minor > 0 and (
                offer.net_amount_minor == 0
                or prebook_net_minor * 10000 > offer.net_amount_minor * (10000 + _MAX_PREBOOK_PRICE_DRIFT_BPS)
            ):
                raise HotelBookingRejectedError(
                    f'liteapi prebook price drift exceeds tolerance ({offer.gross_amount_minor} -> {gross_minor})'
                )
        else:
            gross_minor = offer.gross_amount_minor
            price_delta_minor = 0
            price_changed = False
        taxes_minor = offer.taxes_and_fees_minor if offer.taxes_and_fees_minor <= gross_minor else gross_minor
        now = self._clock().astimezone(timezone.utc)
        return HotelPrebookResult(
            prebook_id=prebook_id,
            supplier_id=self.supplier_id,
            offer_id=offer.offer_id,
            mode='L2',
            mor_entity=self.mor_entity,
            legal_entity='HK',
            hotel_id=offer.hotel_id,
            hotel_name=offer.hotel_name,
            checkin=offer.checkin,
            checkout=offer.checkout,
            gross_amount_minor=gross_minor,
            taxes_and_fees_minor=taxes_minor,
            margin_bps=offer.margin_bps,
            currency=currency,
            use_payment_sdk=True,
            payment_sdk_session=sdk_session,
            expires_at=now + _PREBOOK_TTL,
            foreign_guest_acceptance=offer.foreign_guest_acceptance,
            cancellation_summary=offer.cancellation_summary,
            estimated_arrival_local_time=offer.estimated_arrival_local_time,
            late_arrival_risk=risk or offer.late_arrival_risk,
            late_arrival_note=clean_note,
            price_changed=price_changed,
            price_delta_minor=price_delta_minor,
        )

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
    ) -> HotelBookingResult:
        if not order_id or not order_id.strip() or not client_request_id or not client_request_id.strip():
            raise ValueError('order_id and client_request_id are required')
        if prebook.use_payment_sdk is not True:
            raise HotelPaymentContractError('LiteAPI L2 booking requires usePaymentSdk=true')
        first_name, last_name = _split_guest_name(guest_name)
        clean_email = _validate_guest_email(guest_email)
        effective_note = late_arrival_note if late_arrival_note is not None else prebook.late_arrival_note
        _, clean_note = validate_late_arrival_note(
            prebook.estimated_arrival_local_time,
            effective_note,
            required_on_risk=True,
        )
        # Fail-closed on credentials & L2 receipt verification BEFORE calling /book.
        self._credentials()
        if payment_receipt is None:
            raise HotelPaymentContractError('verified L2 supplier SDK payment receipt is required before booking')
        secret = self._webhook_secret()
        verified = verify_supplier_sdk_receipt(
            payment_receipt,
            expected_supplier_id=self.supplier_id,
            expected_mor_entity=self.mor_entity,
            expected_order_id=order_id,
            expected_amount_minor=prebook.gross_amount_minor,
            expected_currency=prebook.currency,
            signing_secret=secret,
            require_signature=True,
            deduplicator=deduplicator,
        )
        payload: dict[str, Any] = {
            'prebookId': prebook.prebook_id,
            'usePaymentSdk': True,
            'holder': {
                'firstName': first_name,
                'lastName': last_name,
                'email': clean_email,
            },
            'payment': {
                'method': 'TRANSACTION_ID',
                'transactionId': verified.receipt_id,
            },
        }
        if clean_note:
            payload['specialRequests'] = clean_note
        resp = self._request(
            'POST',
            '/book',
            json_body=payload,
            extra_headers={'Idempotency-Key': client_request_id.strip()},
            idempotent_read=False,
        )
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'liteapi book unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 500:
            raise SupplierTimeoutUnknownError(
                f'liteapi book upstream error (HTTP {resp.status_code}); order must enter UNKNOWN for reconciliation'
            )
        if resp.status_code >= 400:
            raise HotelBookingRejectedError(f'liteapi book rejected (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('liteapi book response is not JSON') from exc
        data = body.get('data') if isinstance(body, Mapping) and isinstance(body.get('data'), Mapping) else body
        if not isinstance(data, Mapping):
            raise SupplierProtocolError('liteapi book response must be a JSON object')
        supplier_order_id = str(data.get('bookingId') or data.get('id') or '').strip()
        if not supplier_order_id:
            raise SupplierProtocolError('liteapi book response missing bookingId')
        if data.get('currency') is not None:
            try:
                got_currency = validate_currency(str(data['currency']))
            except ValueError as exc:
                raise SupplierProtocolError(f'liteapi book invalid currency: {exc}') from exc
            if got_currency != prebook.currency:
                raise SupplierProtocolError('liteapi book currency mismatch')
        raw_status = str(data.get('status') or '').strip().upper()
        if raw_status in ('CONFIRMED', 'OK', 'COMPLETED'):
            status: Literal['confirmed', 'pending', 'unknown', 'failed'] = 'confirmed'
            self._guard.record_book()
        elif raw_status in ('PENDING', 'PROCESSING'):
            status = 'pending'
        elif raw_status in ('FAILED', 'REJECTED', 'CANCELLED'):
            status = 'failed'
        else:
            status = 'unknown'
        return HotelBookingResult(
            supplier_id=self.supplier_id,
            supplier_order_id=supplier_order_id,
            order_id=order_id,
            prebook_id=prebook.prebook_id,
            status=status,
            hotel_id=prebook.hotel_id,
            hotel_name=prebook.hotel_name,
            checkin=prebook.checkin,
            checkout=prebook.checkout,
            gross_amount_minor=prebook.gross_amount_minor,
            currency=prebook.currency,
            mor_entity=self.mor_entity,
            confirmation_code=str(data.get('hotelConfirmationCode') or '').strip() or None,
            receipt_verified=True,
            foreign_guest_acceptance=prebook.foreign_guest_acceptance,
            late_arrival_note=clean_note,
            cancellation_summary=prebook.cancellation_summary,
        )

    def get_booking(self, supplier_order_id: str) -> HotelOrderStatusResult:
        encoded_id = encode_path_segment(supplier_order_id, 'supplier_order_id')
        resp = self._request('GET', f'/bookings/{encoded_id}', idempotent_read=True)
        if resp.status_code == 404:
            return HotelOrderStatusResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                verdict='not_found',
                raw_status='not_found',
            )
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'liteapi booking lookup unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 400:
            raise SupplierProtocolError(f'liteapi booking lookup error (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('liteapi booking lookup response is not JSON') from exc
        data = body.get('data') if isinstance(body, Mapping) and isinstance(body.get('data'), Mapping) else body
        if not isinstance(data, Mapping):
            raise SupplierProtocolError('liteapi booking lookup response must be a JSON object')
        raw_status = str(data.get('status') or '').strip().upper()
        if raw_status in ('CONFIRMED', 'OK', 'COMPLETED'):
            verdict = 'confirmed'
        elif raw_status in ('CANCELLED', 'FAILED', 'REJECTED'):
            verdict = 'failed'
        else:
            verdict = 'still_unknown'
        return HotelOrderStatusResult(
            supplier_id=self.supplier_id,
            supplier_order_id=supplier_order_id,
            verdict=verdict,
            raw_status=raw_status or 'UNKNOWN',
            confirmation_code=str(data.get('hotelConfirmationCode') or '').strip() or None,
        )

    def cancel_booking(self, supplier_order_id: str) -> HotelCancelResult:
        encoded_id = encode_path_segment(supplier_order_id, 'supplier_order_id')
        resp = self._request('PUT', f'/bookings/{encoded_id}', idempotent_read=False)
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'liteapi cancel unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 500:
            raise SupplierTimeoutUnknownError(
                f'liteapi cancel upstream error (HTTP {resp.status_code}); reconcile booking status'
            )
        if resp.status_code in (404, 409, 422):
            return HotelCancelResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                status='rejected',
                refunded_amount_minor=0,
                currency='USD',
                reason='LiteAPI declined automated cancellation.',
            )
        if resp.status_code >= 400:
            raise SupplierProtocolError(f'liteapi cancel error (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('liteapi cancel response is not JSON') from exc
        data = body.get('data') if isinstance(body, Mapping) and isinstance(body.get('data'), Mapping) else body
        if not isinstance(data, Mapping):
            raise SupplierProtocolError('liteapi cancel response must be a JSON object')
        refund_raw = data.get('refundAmount', data.get('refunded_amount', 0))
        if isinstance(refund_raw, bool):
            raise SupplierProtocolError('liteapi cancel response has invalid refundAmount')
        try:
            currency = validate_currency(str(data.get('currency') or 'USD'))
        except ValueError as exc:
            raise SupplierProtocolError(f'liteapi cancel invalid currency: {exc}') from exc
        refund_minor = decimal_to_minor(0 if refund_raw is None or refund_raw == '' else refund_raw, currency=currency)
        return HotelCancelResult(
            supplier_id=self.supplier_id,
            supplier_order_id=supplier_order_id,
            status='cancelled',
            refunded_amount_minor=refund_minor,
            currency=currency,
            reason='Cancelled via LiteAPI.',
        )


class MockLiteApiAdapter(HotelSupplierAdapter):
    """Deterministic sandbox LiteAPI L2 adapter (requires explicit ``sandbox_enabled=True``)."""

    supplier_id = 'nuitee_liteapi'
    mode = 'L2'
    mor_entity = MOR_ENTITY
    legal_entity = 'HK'

    def __init__(
        self,
        *,
        sandbox_enabled: bool = False,
        default_margin_bps: int = 800,
        webhook_secret: str = 'sandbox-liteapi-secret',
        look_to_book_guard: LookToBookGuard | None = None,
        default_scenario: MockHotelScenario = 'success',
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        if not sandbox_enabled:
            raise SupplierNotConfiguredError('MockLiteApiAdapter requires explicit sandbox_enabled=True')
        self._default_margin_bps = validate_margin_bps(default_margin_bps)
        self._webhook_secret = webhook_secret
        self._clock = clock
        self._guard = look_to_book_guard if look_to_book_guard is not None else LookToBookGuard(clock=clock)
        self._default_scenario: MockHotelScenario = default_scenario
        self._scenario_by_key: dict[str, MockHotelScenario] = {}
        self._unknown_verdict: dict[str, Literal['confirmed', 'failed', 'not_found', 'still_unknown']] = {}
        self._bookings: dict[str, HotelBookingResult] = {}
        self._results_by_key: dict[str, HotelBookingResult] = {}
        self._timeout_by_key: dict[str, str] = {}
        self._lock = threading.Lock()
        self.book_call_count = 0

    @property
    def look_to_book_guard(self) -> LookToBookGuard:
        return self._guard

    def set_key_scenario(self, client_request_id: str, scenario: MockHotelScenario) -> None:
        with self._lock:
            self._scenario_by_key[client_request_id] = scenario

    def set_unknown_resolution(
        self,
        supplier_order_id: str,
        verdict: Literal['confirmed', 'failed', 'not_found', 'still_unknown'],
    ) -> None:
        with self._lock:
            self._unknown_verdict[supplier_order_id] = verdict

    def search_rates(
        self,
        query: HotelSearchQuery,
        *,
        session_id: str,
        subject_id: str,
        margin_bps: int | None = None,
    ) -> list[HotelRateOffer]:
        self._guard.check_and_record_search(query, session_id=session_id, subject_id=subject_id)
        bps = self._default_margin_bps if margin_bps is None else validate_margin_bps(margin_bps)
        now = self._clock().astimezone(timezone.utc)
        verified_ts = now - timedelta(days=1)
        nightly_base = (
            (
                'htl-sandbox-01',
                f'{query.city} Bund Harbor Hotel (Sandbox)',
                'Deluxe King Room',
                14500 * query.nights,
                1450 * query.nights,
                ForeignGuestAcceptance(
                    status='verified',
                    source='sandbox_hotel_desk_check',
                    verified_at=verified_ts,
                ),
            ),
            (
                'htl-sandbox-02',
                f'{query.city} Courtyard Boutique Inn (Sandbox)',
                'Superior Twin Room',
                9800 * query.nights,
                980 * query.nights,
                ForeignGuestAcceptance(status='unknown'),
            ),
        )
        offers: list[HotelRateOffer] = []
        for idx, (hotel_id, hotel_name, room_name, net_minor, taxes_minor, acceptance) in enumerate(nightly_base, 1):
            margin_minor = compute_margin_minor(net_minor, bps)
            gross_minor = net_minor + margin_minor
            offer_id = f'off-lite-{hotel_id}-{query.checkin.isoformat()}-{query.nights}n-{idx}'
            offers.append(
                HotelRateOffer(
                    offer_id=offer_id,
                    supplier_id=self.supplier_id,
                    mode='L2',
                    mor_entity=self.mor_entity,
                    legal_entity='HK',
                    hotel_id=hotel_id,
                    hotel_name=hotel_name,
                    city=query.city,
                    room_name=room_name,
                    checkin=query.checkin,
                    checkout=query.checkout,
                    adults=query.adults,
                    children=query.children,
                    net_amount_minor=net_minor,
                    margin_bps=bps,
                    margin_amount_minor=margin_minor,
                    taxes_and_fees_minor=taxes_minor,
                    gross_amount_minor=gross_minor,
                    currency=query.currency,
                    foreign_guest_acceptance=acceptance,
                    cancellation_summary='Free cancellation up to 48 hours before check-in (sandbox).',
                    quoted_at=now,
                    expires_at=now + _QUOTE_TTL,
                    estimated_arrival_local_time=query.estimated_arrival_local_time,
                    late_arrival_risk=query.late_arrival_risk,
                    late_arrival_note=query.late_arrival_note,
                    use_payment_sdk=True,
                )
            )
        return sort_hotel_offers_neutral(offers)

    def prebook(
        self,
        offer: HotelRateOffer,
        *,
        client_request_id: str,
        late_arrival_note: str | None = None,
    ) -> HotelPrebookResult:
        if not client_request_id or not client_request_id.strip():
            raise ValueError('client_request_id is required')
        effective_note = late_arrival_note if late_arrival_note is not None else offer.late_arrival_note
        risk, clean_note = validate_late_arrival_note(
            offer.estimated_arrival_local_time,
            effective_note,
            required_on_risk=True,
        )
        digest = hashlib.sha256(f'{offer.offer_id}:{client_request_id}'.encode('utf-8')).hexdigest().upper()
        now = self._clock().astimezone(timezone.utc)
        return HotelPrebookResult(
            prebook_id=f'PBK-{digest[:12]}',
            supplier_id=self.supplier_id,
            offer_id=offer.offer_id,
            mode='L2',
            mor_entity=self.mor_entity,
            legal_entity='HK',
            hotel_id=offer.hotel_id,
            hotel_name=offer.hotel_name,
            checkin=offer.checkin,
            checkout=offer.checkout,
            gross_amount_minor=offer.gross_amount_minor,
            taxes_and_fees_minor=offer.taxes_and_fees_minor,
            margin_bps=offer.margin_bps,
            currency=offer.currency,
            use_payment_sdk=True,
            payment_sdk_session={
                'transactionId': f'TXN-{digest[:12]}',
                'secretKey': f'sandbox_sdk_token_{digest[12:24].lower()}',
            },
            expires_at=now + _PREBOOK_TTL,
            foreign_guest_acceptance=offer.foreign_guest_acceptance,
            cancellation_summary=offer.cancellation_summary,
            estimated_arrival_local_time=offer.estimated_arrival_local_time,
            late_arrival_risk=risk or offer.late_arrival_risk,
            late_arrival_note=clean_note,
        )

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
    ) -> HotelBookingResult:
        _split_guest_name(guest_name)
        _validate_guest_email(guest_email)
        effective_note = late_arrival_note if late_arrival_note is not None else prebook.late_arrival_note
        validate_late_arrival_note(prebook.estimated_arrival_local_time, effective_note, required_on_risk=True)
        if payment_receipt is None:
            raise HotelPaymentContractError('verified L2 supplier SDK payment receipt is required before booking')
        verify_supplier_sdk_receipt(
            payment_receipt,
            expected_supplier_id=self.supplier_id,
            expected_mor_entity=self.mor_entity,
            expected_order_id=order_id,
            expected_amount_minor=prebook.gross_amount_minor,
            expected_currency=prebook.currency,
            signing_secret=self._webhook_secret,
            require_signature=True,
            deduplicator=deduplicator,
        )
        with self._lock:
            if client_request_id in self._results_by_key:
                return self._results_by_key[client_request_id]
            if client_request_id in self._timeout_by_key:
                prior_sid = self._timeout_by_key[client_request_id]
                raise SupplierTimeoutUnknownError(
                    f'mock liteapi timeout (idempotent replay); reconcile supplier_order_id={prior_sid}',
                    supplier_order_id=prior_sid,
                )
            self.book_call_count += 1
            scenario = self._scenario_by_key.get(client_request_id, self._default_scenario)
            digest = hashlib.sha256(f'lite:{client_request_id}'.encode('utf-8')).hexdigest().upper()
            supplier_order_id = f'LITE-{digest[:12]}'
            if scenario == 'rejected':
                raise HotelBookingRejectedError('mock liteapi booking rejected')
            result = HotelBookingResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                order_id=order_id,
                prebook_id=prebook.prebook_id,
                status='unknown' if scenario == 'timeout_unknown' else 'confirmed',
                hotel_id=prebook.hotel_id,
                hotel_name=prebook.hotel_name,
                checkin=prebook.checkin,
                checkout=prebook.checkout,
                gross_amount_minor=prebook.gross_amount_minor,
                currency=prebook.currency,
                mor_entity=self.mor_entity,
                confirmation_code=None if scenario == 'timeout_unknown' else f'CNF-{digest[12:20]}',
                receipt_verified=True,
                foreign_guest_acceptance=prebook.foreign_guest_acceptance,
                late_arrival_note=effective_note,
                cancellation_summary=prebook.cancellation_summary,
            )
            self._bookings[supplier_order_id] = result
            if scenario == 'timeout_unknown':
                self._timeout_by_key[client_request_id] = supplier_order_id
                raise SupplierTimeoutUnknownError(
                    f'mock liteapi booking timed out; reconcile supplier_order_id={supplier_order_id}',
                    supplier_order_id=supplier_order_id,
                )
            self._guard.record_book()
            self._results_by_key[client_request_id] = result
            return result

    def get_booking(self, supplier_order_id: str) -> HotelOrderStatusResult:
        with self._lock:
            booking = self._bookings.get(supplier_order_id)
            if booking is None:
                return HotelOrderStatusResult(
                    supplier_id=self.supplier_id,
                    supplier_order_id=supplier_order_id,
                    verdict='not_found',
                    raw_status='NOT_FOUND',
                )
            if booking.status == 'unknown':
                verdict = self._unknown_verdict.get(supplier_order_id, 'confirmed')
                return HotelOrderStatusResult(
                    supplier_id=self.supplier_id,
                    supplier_order_id=supplier_order_id,
                    verdict=verdict,
                    raw_status=verdict.upper(),
                    confirmation_code=f'CNF-{supplier_order_id[-8:]}' if verdict == 'confirmed' else None,
                )
            return HotelOrderStatusResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                verdict='confirmed' if booking.status == 'confirmed' else 'failed',
                raw_status=booking.status.upper(),
                confirmation_code=booking.confirmation_code,
            )

    def cancel_booking(self, supplier_order_id: str) -> HotelCancelResult:
        with self._lock:
            booking = self._bookings.get(supplier_order_id)
            if booking is None:
                return HotelCancelResult(
                    supplier_id=self.supplier_id,
                    supplier_order_id=supplier_order_id,
                    status='rejected',
                    refunded_amount_minor=0,
                    currency='USD',
                    reason='Mock booking not found.',
                )
            return HotelCancelResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                status='cancelled',
                refunded_amount_minor=booking.gross_amount_minor,
                currency=booking.currency,
                reason='Cancelled in sandbox mode.',
            )


__all__ = (
    'DEFAULT_BASE_URL',
    'ENV_API_KEY',
    'ENV_BASE_URL',
    'ENV_DEFAULT_MARGIN_BPS',
    'ENV_WEBHOOK_SECRET',
    'MOR_ENTITY',
    'MockLiteApiAdapter',
    'NuiteeLiteApiAdapter',
    'verify_liteapi_webhook_signature',
)
