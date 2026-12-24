"""Tongcheng / HopeGoo hotel adapter slot (``legal_entity='CN_GZ'``, fail-closed without real keys).

Environment variables:
  - CJ_TONGCHENG_APP_ID
  - CJ_TONGCHENG_APP_SECRET
  - CJ_TONGCHENG_BASE_URL (required; no fabricated default host)
"""
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
import time
from typing import Any, Callable, Literal, Mapping

import httpx

from ...orders.pii_guard import assert_no_sensitive_data
from ...payments.supplier_sdk import ReceiptDeduplicator, SupplierSdkReceipt, verify_supplier_sdk_receipt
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

ENV_APP_ID = 'CJ_TONGCHENG_APP_ID'
ENV_APP_SECRET = 'CJ_TONGCHENG_APP_SECRET'
ENV_BASE_URL = 'CJ_TONGCHENG_BASE_URL'
_QUOTE_TTL = timedelta(minutes=15)
_PREBOOK_TTL = timedelta(minutes=10)


def _strict_non_neg_int(value: Any, field_name: str) -> int:
    if type(value) is not int or value < 0:
        raise SupplierProtocolError(f'tongcheng_hopegoo invalid {field_name}')
    return value


def sign_tongcheng_request(*, app_id: str, app_secret: str, timestamp: str, body_text: str) -> str:
    payload = f'{timestamp}{app_id}{body_text}'.encode('utf-8')
    return hmac.new(app_secret.encode('utf-8'), payload, hashlib.sha256).hexdigest()


class TongchengHopeGooAdapter(HotelSupplierAdapter):
    """Mainland CN_GZ hotel supplier slot for Tongcheng / HopeGoo (fail-closed until configured)."""

    supplier_id = 'tongcheng_hopegoo'
    mode = 'L2'
    mor_entity = 'HopeGoo'
    legal_entity = 'CN_GZ'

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

    def _credentials(self) -> tuple[str, str, str]:
        app_id = (self._env.get(ENV_APP_ID) or '').strip()
        app_secret = (self._env.get(ENV_APP_SECRET) or '').strip()
        raw_base_url = (self._env.get(ENV_BASE_URL) or '').strip()
        if not app_id or not app_secret or not raw_base_url:
            raise SupplierNotConfiguredError(
                'tongcheng_hopegoo slot not configured: set CJ_TONGCHENG_APP_ID, '
                'CJ_TONGCHENG_APP_SECRET, and CJ_TONGCHENG_BASE_URL'
            )
        base_url = validate_base_url(raw_base_url, allow_http_local=self._allow_http_local)
        return app_id, app_secret, base_url

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: Mapping[str, Any] | None = None,
        extra_headers: Mapping[str, str] | None = None,
        idempotent_read: bool,
    ) -> httpx.Response:
        app_id, app_secret, base_url = self._credentials()
        timestamp = str(int(self._clock().timestamp()))
        body_text = json.dumps(json_body, separators=(',', ':'), sort_keys=True) if json_body is not None else ''
        sig = sign_tongcheng_request(app_id=app_id, app_secret=app_secret, timestamp=timestamp, body_text=body_text)
        headers = {
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'X-App-Id': app_id,
            'X-Timestamp': timestamp,
            'X-Signature': sig,
        }
        if extra_headers:
            headers.update(extra_headers)
        url = f'{base_url}{path}'
        content = body_text.encode('utf-8') if json_body is not None else None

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
                raise SupplierProtocolError('tongcheng_hopegoo connection failed before transmission') from exc
            except (httpx.TimeoutException, httpx.RemoteProtocolError, httpx.NetworkError) as exc:
                raise SupplierTimeoutUnknownError(
                    'tongcheng_hopegoo request timed out; order must enter UNKNOWN for reconciliation'
                ) from exc

        if self._http_client is not None:
            return _exec(self._http_client)
        with httpx.Client() as client:
            return _exec(client)

    def search_rates(
        self,
        query: HotelSearchQuery,
        *,
        session_id: str,
        subject_id: str,
        margin_bps: int | None = None,
    ) -> list[HotelRateOffer]:
        self._credentials()
        bps = validate_margin_bps(0 if margin_bps is None else margin_bps)
        self._guard.check_and_record_search(query, session_id=session_id, subject_id=subject_id)
        resp = self._request(
            'POST',
            '/hotels/rates',
            json_body={
                'city': query.city,
                'checkin': query.checkin.isoformat(),
                'checkout': query.checkout.isoformat(),
                'adults': query.adults,
                'children': query.children,
                'currency': query.currency,
            },
            idempotent_read=True,
        )
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'tongcheng_hopegoo unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 400:
            raise SupplierProtocolError(f'tongcheng_hopegoo rates error (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('tongcheng_hopegoo rates response is not JSON') from exc
        rows = body.get('offers') if isinstance(body, Mapping) else None
        if not isinstance(rows, list):
            raise SupplierProtocolError('tongcheng_hopegoo rates response missing offers list')
        now = self._clock().astimezone(timezone.utc)
        offers: list[HotelRateOffer] = []
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            raw_net = row.get('net_amount_minor')
            if type(raw_net) is not int or raw_net < 0:
                raise SupplierProtocolError('tongcheng_hopegoo offer invalid net_amount_minor')
            try:
                currency = validate_currency(str(row.get('currency') or query.currency))
            except ValueError as exc:
                raise SupplierProtocolError(f'tongcheng_hopegoo offer invalid currency: {exc}') from exc
            if currency != query.currency:
                raise SupplierProtocolError('tongcheng_hopegoo offer currency mismatch')
            margin_minor = compute_margin_minor(raw_net, bps)
            fg_raw = row.get('foreign_guest_acceptance')
            acceptance = (
                parse_foreign_guest_acceptance(
                    fg_raw.get('status'),
                    source=fg_raw.get('source'),
                    verified_at=fg_raw.get('verified_at'),
                    now=now,
                )
                if isinstance(fg_raw, Mapping)
                else ForeignGuestAcceptance(status='unknown')
            )
            try:
                offers.append(
                    HotelRateOffer(
                        offer_id=str(row.get('offer_id') or '').strip(),
                        supplier_id=self.supplier_id,
                        mode='L2',
                        mor_entity=self.mor_entity,
                        legal_entity='CN_GZ',
                        hotel_id=str(row.get('hotel_id') or '').strip(),
                        hotel_name=str(row.get('hotel_name') or '').strip(),
                        city=query.city,
                        room_name=str(row.get('room_name') or 'Standard Room').strip(),
                        checkin=query.checkin,
                        checkout=query.checkout,
                        adults=query.adults,
                        children=query.children,
                        net_amount_minor=raw_net,
                        margin_bps=bps,
                        margin_amount_minor=margin_minor,
                        taxes_and_fees_minor=_strict_non_neg_int(row.get('taxes_and_fees_minor', 0), 'taxes_and_fees_minor'),
                        gross_amount_minor=raw_net + margin_minor,
                        currency=currency,
                        foreign_guest_acceptance=acceptance,
                        cancellation_summary=str(row.get('cancellation_summary') or 'Subject to HopeGoo terms.'),
                        quoted_at=now,
                        expires_at=now + _QUOTE_TTL,
                        estimated_arrival_local_time=query.estimated_arrival_local_time,
                        late_arrival_risk=query.late_arrival_risk,
                        late_arrival_note=query.late_arrival_note,
                        use_payment_sdk=True,
                    )
                )
            except HotelPaymentContractError:
                raise
            except ValueError as exc:
                raise SupplierProtocolError(f'tongcheng_hopegoo malformed offer: {exc}') from exc
        return sort_hotel_offers_neutral(offers)

    def prebook(
        self,
        offer: HotelRateOffer,
        *,
        client_request_id: str,
        late_arrival_note: str | None = None,
    ) -> HotelPrebookResult:
        self._credentials()
        if not client_request_id or not client_request_id.strip():
            raise ValueError('client_request_id is required')
        risk, clean_note = validate_late_arrival_note(
            offer.estimated_arrival_local_time,
            late_arrival_note if late_arrival_note is not None else offer.late_arrival_note,
            required_on_risk=True,
        )
        resp = self._request(
            'POST',
            '/hotels/prebook',
            json_body={'offer_id': offer.offer_id, 'use_payment_sdk': True, 'late_arrival_note': clean_note},
            extra_headers={'Idempotency-Key': client_request_id.strip()},
            idempotent_read=False,
        )
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'tongcheng_hopegoo prebook unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 500:
            raise SupplierTimeoutUnknownError(
                f'tongcheng_hopegoo prebook upstream error (HTTP {resp.status_code}); reconcile required'
            )
        if resp.status_code >= 400:
            raise HotelBookingRejectedError(f'tongcheng_hopegoo prebook rejected (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('tongcheng_hopegoo prebook response is not JSON') from exc
        prebook_id = str(body.get('prebook_id') or '').strip() if isinstance(body, Mapping) else ''
        if not prebook_id:
            raise SupplierProtocolError('tongcheng_hopegoo prebook missing prebook_id')
        return HotelPrebookResult(
            prebook_id=prebook_id,
            supplier_id=self.supplier_id,
            offer_id=offer.offer_id,
            mode='L2',
            mor_entity=self.mor_entity,
            legal_entity='CN_GZ',
            hotel_id=offer.hotel_id,
            hotel_name=offer.hotel_name,
            checkin=offer.checkin,
            checkout=offer.checkout,
            gross_amount_minor=offer.gross_amount_minor,
            taxes_and_fees_minor=offer.taxes_and_fees_minor,
            margin_bps=offer.margin_bps,
            currency=offer.currency,
            use_payment_sdk=True,
            payment_sdk_session=None,
            expires_at=self._clock().astimezone(timezone.utc) + _PREBOOK_TTL,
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
        _, app_secret, _ = self._credentials()
        if not order_id or not order_id.strip() or not client_request_id or not client_request_id.strip():
            raise ValueError('order_id and client_request_id are required')
        if prebook.use_payment_sdk is not True:
            raise HotelPaymentContractError('HopeGoo L2 booking requires usePaymentSdk=true')
        assert_no_sensitive_data({'guest_name': guest_name, 'guest_email': guest_email}, context='tongcheng_book')
        validate_late_arrival_note(
            prebook.estimated_arrival_local_time,
            late_arrival_note if late_arrival_note is not None else prebook.late_arrival_note,
            required_on_risk=True,
        )
        receipt_verified = False
        if payment_receipt is not None:
            verify_supplier_sdk_receipt(
                payment_receipt,
                expected_supplier_id=self.supplier_id,
                expected_mor_entity=self.mor_entity,
                expected_order_id=order_id,
                expected_amount_minor=prebook.gross_amount_minor,
                expected_currency=prebook.currency,
                signing_secret=app_secret,
                require_signature=True,
                deduplicator=deduplicator,
            )
            receipt_verified = True
        else:
            raise HotelPaymentContractError('verified L2 supplier SDK payment receipt is required before booking')
        resp = self._request(
            'POST',
            '/hotels/book',
            json_body={
                'order_id': order_id,
                'prebook_id': prebook.prebook_id,
                'guest_name': guest_name.strip(),
                'guest_email': guest_email.strip(),
            },
            extra_headers={'Idempotency-Key': client_request_id.strip()},
            idempotent_read=False,
        )
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'tongcheng_hopegoo book unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 500:
            raise SupplierTimeoutUnknownError(
                f'tongcheng_hopegoo book upstream error (HTTP {resp.status_code}); order must enter UNKNOWN'
            )
        if resp.status_code >= 400:
            raise HotelBookingRejectedError(f'tongcheng_hopegoo book rejected (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('tongcheng_hopegoo book response is not JSON') from exc
        if not isinstance(body, Mapping):
            raise SupplierProtocolError('tongcheng_hopegoo book response must be an object')
        supplier_order_id = str(body.get('booking_id') or '').strip()
        if not supplier_order_id:
            raise SupplierProtocolError('tongcheng_hopegoo book missing booking_id')
        if body.get('currency') is not None:
            try:
                got_currency = validate_currency(str(body['currency']))
            except ValueError as exc:
                raise SupplierProtocolError(f'tongcheng_hopegoo book invalid currency: {exc}') from exc
            if got_currency != prebook.currency:
                raise SupplierProtocolError('tongcheng_hopegoo book currency mismatch')
        raw_status = str(body.get('status') or '').strip().upper()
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
            confirmation_code=str(body.get('confirmation_code') or '').strip() or None,
            receipt_verified=receipt_verified,
            foreign_guest_acceptance=prebook.foreign_guest_acceptance,
            late_arrival_note=late_arrival_note if late_arrival_note is not None else prebook.late_arrival_note,
            cancellation_summary=prebook.cancellation_summary,
        )

    def get_booking(self, supplier_order_id: str) -> HotelOrderStatusResult:
        self._credentials()
        encoded_id = encode_path_segment(supplier_order_id, 'supplier_order_id')
        resp = self._request('GET', f'/hotels/bookings/{encoded_id}', idempotent_read=True)
        if resp.status_code == 404:
            return HotelOrderStatusResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                verdict='not_found',
                raw_status='NOT_FOUND',
            )
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'tongcheng_hopegoo status unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 400:
            raise SupplierProtocolError(f'tongcheng_hopegoo status error (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('tongcheng_hopegoo status response is not JSON') from exc
        raw = str((body or {}).get('status') or '').strip().lower() if isinstance(body, Mapping) else ''
        verdict = 'confirmed' if raw == 'confirmed' else ('failed' if raw in ('failed', 'cancelled') else 'still_unknown')
        return HotelOrderStatusResult(
            supplier_id=self.supplier_id,
            supplier_order_id=supplier_order_id,
            verdict=verdict,
            raw_status=raw or 'unknown',
        )

    def cancel_booking(self, supplier_order_id: str) -> HotelCancelResult:
        self._credentials()
        encoded_id = encode_path_segment(supplier_order_id, 'supplier_order_id')
        resp = self._request('POST', f'/hotels/bookings/{encoded_id}/cancel', idempotent_read=False)
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'tongcheng_hopegoo cancel unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 500:
            raise SupplierTimeoutUnknownError(
                f'tongcheng_hopegoo cancel upstream error (HTTP {resp.status_code}); reconcile required'
            )
        if resp.status_code in (404, 409, 422):
            return HotelCancelResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                status='rejected',
                refunded_amount_minor=0,
                currency='CNY',
                reason='HopeGoo declined cancellation.',
            )
        if resp.status_code >= 400:
            raise SupplierProtocolError(f'tongcheng_hopegoo cancel error (HTTP {resp.status_code})')
        try:
            body = resp.json() if resp.content else {}
        except ValueError as exc:
            raise SupplierProtocolError('tongcheng_hopegoo cancel response is not JSON') from exc
        raw_refund = body.get('refunded_amount_minor', 0) if isinstance(body, Mapping) else 0
        if type(raw_refund) is not int or raw_refund < 0:
            raise SupplierProtocolError('tongcheng_hopegoo cancel invalid refunded_amount_minor')
        try:
            currency = validate_currency(str((body or {}).get('currency') or 'CNY')) if isinstance(body, Mapping) else 'CNY'
        except ValueError as exc:
            raise SupplierProtocolError(f'tongcheng_hopegoo cancel invalid currency: {exc}') from exc
        return HotelCancelResult(
            supplier_id=self.supplier_id,
            supplier_order_id=supplier_order_id,
            status='cancelled',
            refunded_amount_minor=raw_refund,
            currency=currency,
            reason='Cancelled via HopeGoo.',
        )


__all__ = (
    'ENV_APP_ID',
    'ENV_APP_SECRET',
    'ENV_BASE_URL',
    'TongchengHopeGooAdapter',
    'sign_tongcheng_request',
)
