"""Alphacomm L2 supplier-hosted MoR eSIM slot (fail-closed until contract/credentials exist).

Environment variables:
  - CJ_ALPHACOMM_API_KEY
  - CJ_ALPHACOMM_BASE_URL (required; no default fabricated host)
"""
from datetime import datetime, timedelta, timezone
import os
import time
from typing import Any, Callable, Mapping
from urllib.parse import quote

import httpx

from .base import (
    DEFAULT_ESIM_COMPATIBILITY,
    EsimOffer,
    EsimOrderStatusResult,
    EsimProvisionResult,
    EsimRefundResult,
    EsimSupplierAdapter,
    SupplierActivationFailedError,
    SupplierAuthError,
    SupplierNotConfiguredError,
    SupplierOfferNotFoundError,
    SupplierProtocolError,
    SupplierTimeoutUnknownError,
    build_apple_universal_install_url,
    decimal_to_minor,
    extract_exit_region_from_text,
    filter_offers,
    request_idempotent_with_retry,
    utc_now,
    validate_base_url,
    validate_currency,
    validate_lpa_activation_code,
)

ENV_API_KEY = 'CJ_ALPHACOMM_API_KEY'
ENV_BASE_URL = 'CJ_ALPHACOMM_BASE_URL'
_QUOTE_TTL = timedelta(minutes=15)


class AlphacommAdapter(EsimSupplierAdapter):
    """L2 supplier-hosted slot where Alphacomm acts as Merchant of Record (MoR)."""

    supplier_id = 'alphacomm'
    mode = 'L2'
    mor_entity = 'Alphacomm'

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

    def _credentials(self) -> tuple[str, str]:
        api_key = (self._env.get(ENV_API_KEY) or '').strip()
        raw_base_url = (self._env.get(ENV_BASE_URL) or '').strip()
        if not api_key or not raw_base_url:
            raise SupplierNotConfiguredError(
                'alphacomm L2 slot not configured: set CJ_ALPHACOMM_API_KEY and CJ_ALPHACOMM_BASE_URL'
            )
        base_url = validate_base_url(raw_base_url, allow_http_local=self._allow_http_local)
        return api_key, base_url

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        json_body: Mapping[str, Any] | None = None,
        extra_headers: Mapping[str, str] | None = None,
        idempotent_read: bool,
    ) -> httpx.Response:
        api_key, base_url = self._credentials()
        headers = {'Accept': 'application/json', 'Authorization': f'Bearer {api_key}'}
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
                    params=params,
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
                    params=params,
                    json=json_body,
                    timeout=self._timeout,
                )
            except (httpx.TimeoutException, httpx.RemoteProtocolError) as exc:
                raise SupplierTimeoutUnknownError(
                    'alphacomm provisioning timed out; order must enter UNKNOWN for reconciliation'
                ) from exc
            except httpx.ConnectError as exc:
                raise SupplierProtocolError('alphacomm connection failed before transmission') from exc

        if self._http_client is not None:
            return _exec(self._http_client)
        with httpx.Client() as client:
            return _exec(client)

    def _item_to_offer(self, item: Mapping[str, Any], *, now: datetime) -> EsimOffer:
        offer_id = str(item.get('offer_id') or item.get('id') or '').strip()
        if not offer_id:
            raise SupplierProtocolError('alphacomm offer missing id')
        name = str(item.get('name') or 'China Roaming eSIM').strip()
        currency = validate_currency(str(item.get('currency') or 'USD'))
        price_minor = (
            int(item['price_minor'])
            if 'price_minor' in item and type(item['price_minor']) is int
            else decimal_to_minor(item.get('price', 0), currency=currency)
        )
        try:
            data_gb = float(item.get('data_gb') or 0)
            days = int(item.get('days') or 0)
        except (TypeError, ValueError) as exc:
            raise SupplierProtocolError('alphacomm offer contains invalid numeric field') from exc
        return EsimOffer(
            offer_id=offer_id,
            supplier_id=self.supplier_id,
            mode='L2',
            mor_entity='Alphacomm',
            name=name,
            data_gb=data_gb,
            days=days,
            price_minor=price_minor,
            currency=currency,
            roaming_exit_region=extract_exit_region_from_text(
                f'{name} {item.get("roaming_exit_region", "")}',
                raw_code=str(item.get('roaming_exit_region') or '') or None,
            ),
            coverage_regions=('CN',),
            network_note=str(item.get('network_note') or 'Supplier-hosted L2 roaming eSIM (MoR: Alphacomm).'),
            credit_type=None,
            compatibility=DEFAULT_ESIM_COMPATIBILITY,
            quoted_at=now,
            expires_at=now + _QUOTE_TTL,
            cancellation_summary='Refunds and billing are handled by Alphacomm as Merchant of Record.',
            verified_status='verified',
            verified_source='alphacomm_l2_api',
            verified_at=now,
        )

    def search_offers(
        self,
        *,
        days: int,
        data_gb_min: float,
        currency: str = 'USD',
        exit_region: str | None = None,
    ) -> list[EsimOffer]:
        resp = self._request('GET', '/offers', params={'country': 'CN', 'currency': validate_currency(currency)}, idempotent_read=True)
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'alphacomm unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 400:
            raise SupplierProtocolError(f'alphacomm offers error (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('alphacomm offers response is not JSON') from exc
        rows = body.get('offers') if isinstance(body, dict) else []
        now = self._clock().astimezone(timezone.utc)
        offers = [self._item_to_offer(item, now=now) for item in rows if isinstance(item, dict)]
        return filter_offers(offers, days=days, data_gb_min=data_gb_min, currency=currency, exit_region=exit_region)

    def quote_offer(self, offer_id: str, *, currency: str = 'USD') -> EsimOffer:
        if not offer_id:
            raise ValueError('offer_id is required')
        want_currency = validate_currency(currency)
        resp = self._request('GET', f'/offers/{quote(offer_id, safe="")}', params={'currency': want_currency}, idempotent_read=True)
        if resp.status_code == 404:
            raise SupplierOfferNotFoundError(f'offer not found on alphacomm: {offer_id}')
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'alphacomm unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 400:
            raise SupplierProtocolError(f'alphacomm quote error (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('alphacomm quote response is not JSON') from exc
        return self._item_to_offer(body, now=self._clock().astimezone(timezone.utc))

    def provision_order(
        self,
        order_id: str,
        offer_id: str,
        idempotency_key: str,
    ) -> EsimProvisionResult:
        if not idempotency_key or not order_id or not offer_id:
            raise ValueError('order_id, offer_id, and idempotency_key are required')
        resp = self._request(
            'POST',
            '/orders',
            json_body={'order_id': order_id, 'offer_id': offer_id},
            extra_headers={'X-Idempotency-Key': idempotency_key},
            idempotent_read=False,
        )
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'alphacomm order unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 500:
            raise SupplierTimeoutUnknownError(
                f'alphacomm order upstream error (HTTP {resp.status_code}); order must enter UNKNOWN for reconciliation'
            )
        if resp.status_code >= 400:
            raise SupplierActivationFailedError(f'alphacomm order failed (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('alphacomm order response is not JSON') from exc
        supplier_order_id = str(body.get('supplier_order_id') or body.get('id') or '').strip()
        if not supplier_order_id:
            raise SupplierProtocolError('alphacomm order missing supplier_order_id')
        lpa_raw = str(body.get('lpa_activation_code') or '').strip()
        if lpa_raw:
            lpa = validate_lpa_activation_code(lpa_raw)
            return EsimProvisionResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                order_id=order_id,
                status='confirmed',
                lpa_activation_code=lpa,
                apple_universal_install_url=build_apple_universal_install_url(lpa),
                iccid=str(body.get('iccid') or '').strip() or None,
                compatibility=DEFAULT_ESIM_COMPATIBILITY,
                raw_status='confirmed',
            )
        return EsimProvisionResult(
            supplier_id=self.supplier_id,
            supplier_order_id=supplier_order_id,
            order_id=order_id,
            status='pending',
            compatibility=DEFAULT_ESIM_COMPATIBILITY,
            raw_status='pending',
        )

    def get_order_status(self, supplier_order_id: str) -> EsimOrderStatusResult:
        if not supplier_order_id:
            raise ValueError('supplier_order_id is required')
        resp = self._request('GET', f'/orders/{quote(supplier_order_id, safe="")}', idempotent_read=True)
        if resp.status_code == 404:
            return EsimOrderStatusResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                verdict='not_found',
                activation_status='not_found',
            )
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'alphacomm status unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 400:
            raise SupplierProtocolError(f'alphacomm status error (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('alphacomm status response is not JSON') from exc
        if not isinstance(body, dict):
            raise SupplierProtocolError('alphacomm status response must be a JSON object')
        raw_status = str(body.get('status') or '').strip().lower()
        lpa_raw = str(body.get('lpa_activation_code') or '').strip()
        lpa = validate_lpa_activation_code(lpa_raw) if lpa_raw else None
        if raw_status in ('confirmed', 'issued', 'active'):
            verdict = 'confirmed'
        elif raw_status in ('failed', 'cancelled', 'refunded'):
            verdict = 'failed'
        else:
            verdict = 'still_unknown'
        return EsimOrderStatusResult(
            supplier_id=self.supplier_id,
            supplier_order_id=supplier_order_id,
            verdict=verdict,
            activation_status=raw_status or 'unknown',
            lpa_activation_code=lpa,
            apple_universal_install_url=build_apple_universal_install_url(lpa) if lpa else None,
            iccid=str(body.get('iccid') or '').strip() or None,
        )

    def cancel_or_refund(self, supplier_order_id: str) -> EsimRefundResult:
        if not supplier_order_id:
            raise ValueError('supplier_order_id is required')
        resp = self._request('POST', f'/orders/{quote(supplier_order_id, safe="")}/refund', idempotent_read=False)
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'alphacomm refund unauthorized (HTTP {resp.status_code})')
        if resp.status_code in (404, 409, 422):
            return EsimRefundResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                status='rejected',
                refunded_amount_minor=0,
                currency='USD',
                reason='Alphacomm declined automated refund for this order.',
            )
        if resp.status_code >= 400:
            raise SupplierProtocolError(f'alphacomm refund error (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('alphacomm refund response is not JSON') from exc
        if not isinstance(body, dict):
            raise SupplierProtocolError('alphacomm refund response must be a JSON object')
        raw_refund = body.get('refunded_amount_minor', 0)
        if isinstance(raw_refund, bool):
            raise SupplierProtocolError('alphacomm refund response has invalid refunded_amount_minor')
        try:
            refunded_amount_minor = int(0 if raw_refund is None or raw_refund == '' else raw_refund)
        except (TypeError, ValueError) as exc:
            raise SupplierProtocolError('alphacomm refund response has invalid refunded_amount_minor') from exc
        if refunded_amount_minor < 0:
            raise SupplierProtocolError('alphacomm refund response has negative refunded_amount_minor')
        return EsimRefundResult(
            supplier_id=self.supplier_id,
            supplier_order_id=supplier_order_id,
            status='refunded',
            refunded_amount_minor=refunded_amount_minor,
            currency=validate_currency(str(body.get('currency') or 'USD')),
            reason='Refunded by Alphacomm (MoR).',
        )
