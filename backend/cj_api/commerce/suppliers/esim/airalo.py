"""Airalo Partner API production adapter with OAuth2 token cache (fail-closed without real keys).

Environment variables:
  - CJ_AIRALO_CLIENT_ID
  - CJ_AIRALO_CLIENT_SECRET
  - CJ_AIRALO_BASE_URL (default: https://partners-api.airalo.com)
"""
from datetime import datetime, timedelta, timezone
import os
import threading
import time
from typing import Any, Callable, Mapping
from urllib.parse import quote

import httpx

from .base import (
    CreditType,
    DEFAULT_ESIM_COMPATIBILITY,
    EsimOffer,
    EsimOrderStatusResult,
    EsimProvisionResult,
    EsimRefundResult,
    EsimSupplierAdapter,
    SupplierActivationFailedError,
    SupplierAuthError,
    SupplierInsufficientBalanceError,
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

ENV_CLIENT_ID = 'CJ_AIRALO_CLIENT_ID'
ENV_CLIENT_SECRET = 'CJ_AIRALO_CLIENT_SECRET'
ENV_BASE_URL = 'CJ_AIRALO_BASE_URL'
DEFAULT_BASE_URL = 'https://partners-api.airalo.com'
_QUOTE_TTL = timedelta(minutes=15)
_TOKEN_REFRESH_MARGIN_SECONDS = 60


class AiraloAdapter(EsimSupplierAdapter):
    """Production OAuth2 adapter for Airalo Partner API (mode=L3)."""

    supplier_id = 'airalo'
    mode = 'L3'

    def __init__(
        self,
        *,
        env: Mapping[str, str] | None = None,
        mor_entity: str = 'G2C_HK',
        default_credit_type: CreditType = 'cash',
        http_client: httpx.Client | None = None,
        timeout_seconds: float = 10.0,
        max_retries: int = 2,
        backoff_seconds: float = 0.05,
        allow_http_local: bool = False,
        clock: Callable[[], datetime] = utc_now,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._env = os.environ if env is None else env
        self.mor_entity = mor_entity
        self._default_credit_type: CreditType = default_credit_type
        self._http_client = http_client
        self._timeout = timeout_seconds
        self._max_retries = max_retries
        self._backoff = backoff_seconds
        self._allow_http_local = allow_http_local
        self._clock = clock
        self._sleep = sleep_fn
        self._token_lock = threading.Lock()
        self._cached_token: str | None = None
        self._token_expires_at: float = 0.0

    def _credentials(self) -> tuple[str, str, str]:
        client_id = (self._env.get(ENV_CLIENT_ID) or '').strip()
        client_secret = (self._env.get(ENV_CLIENT_SECRET) or '').strip()
        raw_base_url = (self._env.get(ENV_BASE_URL) or DEFAULT_BASE_URL).strip()
        if not client_id or not client_secret:
            raise SupplierNotConfiguredError(
                'airalo credentials missing: configure CJ_AIRALO_CLIENT_ID and CJ_AIRALO_CLIENT_SECRET'
            )
        base_url = validate_base_url(raw_base_url, allow_http_local=self._allow_http_local)
        return client_id, client_secret, base_url

    def _invalidate_token(self, rejected_token: str | None = None) -> None:
        with self._token_lock:
            if rejected_token is None or self._cached_token == rejected_token:
                self._cached_token = None
                self._token_expires_at = 0.0

    def _get_access_token(self, *, force_refresh: bool = False) -> tuple[str, str]:
        client_id, client_secret, base_url = self._credentials()
        now_epoch = self._clock().timestamp()
        with self._token_lock:
            if (
                not force_refresh
                and self._cached_token is not None
                and now_epoch < self._token_expires_at - _TOKEN_REFRESH_MARGIN_SECONDS
            ):
                return self._cached_token, base_url

            def _fetch(client: httpx.Client) -> httpx.Response:
                return request_idempotent_with_retry(
                    client,
                    'POST',
                    f'{base_url}/v2/token',
                    headers={'Accept': 'application/json'},
                    json_body={
                        'client_id': client_id,
                        'client_secret': client_secret,
                        'grant_type': 'client_credentials',
                    },
                    timeout=self._timeout,
                    max_retries=self._max_retries,
                    backoff_seconds=self._backoff,
                    sleep_fn=self._sleep,
                )

            if self._http_client is not None:
                resp = _fetch(self._http_client)
            else:
                with httpx.Client() as client:
                    resp = _fetch(client)
            if resp.status_code in (401, 403):
                raise SupplierAuthError(f'airalo OAuth2 token rejected (HTTP {resp.status_code})')
            if resp.status_code >= 400:
                raise SupplierProtocolError(f'airalo OAuth2 token error (HTTP {resp.status_code})')
            try:
                body = resp.json()
            except ValueError as exc:
                raise SupplierProtocolError('airalo token response is not JSON') from exc
            token_data = body.get('data') if isinstance(body, dict) and isinstance(body.get('data'), dict) else body
            access_token = str((token_data or {}).get('access_token') or '').strip()
            raw_expires = (token_data or {}).get('expires_in', 3600)
            try:
                expires_in = int(3600 if raw_expires is None or raw_expires == '' else raw_expires)
            except (TypeError, ValueError) as exc:
                raise SupplierProtocolError('airalo token response has invalid expires_in') from exc
            if not access_token:
                raise SupplierAuthError('airalo token response missing access_token')
            self._cached_token = access_token
            self._token_expires_at = self._clock().timestamp() + max(expires_in, 1)
            return access_token, base_url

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
        token, base_url = self._get_access_token()
        for attempt in range(2 if idempotent_read else 1):
            headers = {'Accept': 'application/json', 'Authorization': f'Bearer {token}'}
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
                        'airalo provisioning timed out; order must enter UNKNOWN for reconciliation'
                    ) from exc
                except httpx.ConnectError as exc:
                    raise SupplierProtocolError('airalo connection failed before transmission') from exc

            if self._http_client is not None:
                resp = _exec(self._http_client)
            else:
                with httpx.Client() as client:
                    resp = _exec(client)
            if resp.status_code == 401 and idempotent_read and attempt == 0:
                self._invalidate_token(token)
                token, base_url = self._get_access_token()
                continue
            return resp
        raise SupplierAuthError('airalo authentication failed after token refresh')

    def _extract_offers(self, payload: Mapping[str, Any], *, now: datetime, default_currency: str) -> list[EsimOffer]:
        offers: list[EsimOffer] = []
        data_rows = payload.get('data') or []
        if not isinstance(data_rows, list):
            raise SupplierProtocolError('airalo packages data must be a list')
        for row in data_rows:
            if not isinstance(row, dict):
                continue
            operators = row.get('operators')
            if isinstance(operators, list):
                for op in operators:
                    if not isinstance(op, dict):
                        continue
                    op_title = str(op.get('title') or '')
                    for pkg in op.get('packages') or []:
                        if isinstance(pkg, dict):
                            offers.append(self._pkg_to_offer(pkg, op_title=op_title, now=now, default_currency=default_currency))
            else:
                offers.append(self._pkg_to_offer(row, op_title='', now=now, default_currency=default_currency))
        return offers

    def _pkg_to_offer(
        self,
        pkg: Mapping[str, Any],
        *,
        op_title: str,
        now: datetime,
        default_currency: str,
    ) -> EsimOffer:
        offer_id = str(pkg.get('id') or '').strip()
        if not offer_id:
            raise SupplierProtocolError('airalo package missing id')
        try:
            amount_mb = float(pkg.get('amount') or 0)
            days = int(pkg.get('day') or 0)
        except (TypeError, ValueError) as exc:
            raise SupplierProtocolError('airalo package contains invalid numeric field') from exc
        data_gb = round(amount_mb / 1024.0, 2) if amount_mb > 0 else 0.0
        currency = validate_currency(str(pkg.get('currency') or default_currency))
        price_minor = decimal_to_minor(pkg.get('net_price', pkg.get('price', 0)), currency=currency)
        title = str(pkg.get('title') or f'China {data_gb:g}GB {days} Days eSIM').strip()
        exit_region = extract_exit_region_from_text(
            f'{title} {op_title} {pkg.get("roaming_exit_region", "")}',
            raw_code=str(pkg.get('roaming_exit_region') or '') or None,
        )
        return EsimOffer(
            offer_id=offer_id,
            supplier_id=self.supplier_id,
            mode=self.mode,
            mor_entity=self.mor_entity,
            name=title,
            data_gb=data_gb,
            days=days,
            price_minor=price_minor,
            currency=currency,
            roaming_exit_region=exit_region,
            coverage_regions=('CN',),
            network_note='Standard international roaming data plan.',
            credit_type=self._default_credit_type,
            compatibility=DEFAULT_ESIM_COMPATIBILITY,
            quoted_at=now,
            expires_at=now + _QUOTE_TTL,
            cancellation_summary='Refund eligibility follows supplier policy for unactivated eSIMs.',
            verified_status='verified',
            verified_source='airalo_partner_api',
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
        want_currency = validate_currency(currency)
        resp = self._request(
            'GET',
            '/v2/packages',
            params={'filter[country]': 'CN', 'filter[type]': 'local'},
            idempotent_read=True,
        )
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'airalo unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 400:
            raise SupplierProtocolError(f'airalo packages error (HTTP {resp.status_code})')
        try:
            payload = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('airalo packages response is not JSON') from exc
        offers = self._extract_offers(payload, now=self._clock().astimezone(timezone.utc), default_currency=want_currency)
        return filter_offers(offers, days=days, data_gb_min=data_gb_min, currency=want_currency, exit_region=exit_region)

    def quote_offer(self, offer_id: str, *, currency: str = 'USD') -> EsimOffer:
        want_currency = validate_currency(currency)
        offers = self.search_offers(days=1, data_gb_min=0.0, currency=want_currency)
        for offer in offers:
            if offer.offer_id == offer_id:
                return offer
        raise SupplierOfferNotFoundError(f'offer not found on airalo: {offer_id}')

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
            '/v2/orders',
            json_body={
                'quantity': 1,
                'package_id': offer_id,
                'type': 'sim',
                'description': f'G2C order {order_id}',
            },
            extra_headers={'Idempotency-Key': idempotency_key},
            idempotent_read=False,
        )
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'airalo order unauthorized (HTTP {resp.status_code})')
        if resp.status_code == 402:
            raise SupplierInsufficientBalanceError('airalo insufficient partner balance')
        if resp.status_code >= 500:
            raise SupplierTimeoutUnknownError(
                f'airalo order upstream error (HTTP {resp.status_code}); order must enter UNKNOWN for reconciliation'
            )
        if resp.status_code >= 400:
            try:
                err_body = resp.json()
            except ValueError:
                err_body = {}
            msg = str(err_body.get('message') or '') if isinstance(err_body, dict) else ''
            if 'balance' in msg.lower() or 'insufficient' in msg.lower():
                raise SupplierInsufficientBalanceError('airalo insufficient partner balance')
            raise SupplierActivationFailedError(f'airalo order failed (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('airalo order response is not JSON') from exc
        data = body.get('data') if isinstance(body, dict) else None
        if not isinstance(data, dict):
            raise SupplierProtocolError('airalo order response missing data object')
        supplier_order_id = str(data.get('id') or data.get('code') or '').strip()
        if not supplier_order_id:
            raise SupplierProtocolError('airalo order response missing id')
        sims = data.get('sims') or []
        sim = sims[0] if isinstance(sims, list) and sims and isinstance(sims[0], dict) else {}
        lpa_raw = str(sim.get('qrcode') or '').strip()
        if not lpa_raw and sim.get('lpa') and sim.get('matching_id'):
            lpa_raw = f"LPA:1${sim['lpa']}${sim['matching_id']}"
        iccid = str(sim.get('iccid') or '').strip() or None
        currency = validate_currency(str(data.get('currency') or 'USD'))
        price_minor = decimal_to_minor(data.get('price', 0), currency=currency)
        if lpa_raw:
            lpa = validate_lpa_activation_code(lpa_raw)
            return EsimProvisionResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                order_id=order_id,
                status='confirmed',
                lpa_activation_code=lpa,
                apple_universal_install_url=build_apple_universal_install_url(lpa),
                iccid=iccid,
                credit_type=self._default_credit_type,
                credit_used_minor=price_minor,
                currency=currency,
                compatibility=DEFAULT_ESIM_COMPATIBILITY,
                raw_status='completed',
            )
        return EsimProvisionResult(
            supplier_id=self.supplier_id,
            supplier_order_id=supplier_order_id,
            order_id=order_id,
            status='pending',
            iccid=iccid,
            credit_type=self._default_credit_type,
            credit_used_minor=price_minor,
            currency=currency,
            compatibility=DEFAULT_ESIM_COMPATIBILITY,
            raw_status='processing',
        )

    def get_order_status(self, supplier_order_id: str) -> EsimOrderStatusResult:
        if not supplier_order_id:
            raise ValueError('supplier_order_id is required')
        resp = self._request('GET', f'/v2/orders/{quote(supplier_order_id, safe="")}', idempotent_read=True)
        if resp.status_code == 404:
            return EsimOrderStatusResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                verdict='not_found',
                activation_status='not_found',
                credit_type=self._default_credit_type,
            )
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'airalo status unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 400:
            raise SupplierProtocolError(f'airalo status error (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('airalo status response is not JSON') from exc
        data = body.get('data') if isinstance(body, dict) else None
        if not isinstance(data, dict):
            return EsimOrderStatusResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                verdict='still_unknown',
                activation_status='unknown',
                credit_type=self._default_credit_type,
            )
        raw_status = str((data.get('status') or {}).get('slug') if isinstance(data.get('status'), dict) else data.get('status') or '').strip().lower()
        sims = data.get('sims') or []
        sim = sims[0] if isinstance(sims, list) and sims and isinstance(sims[0], dict) else {}
        lpa_raw = str(sim.get('qrcode') or '').strip()
        if not lpa_raw and sim.get('lpa') and sim.get('matching_id'):
            lpa_raw = f"LPA:1${sim['lpa']}${sim['matching_id']}"
        lpa = validate_lpa_activation_code(lpa_raw) if lpa_raw else None
        if raw_status in ('completed', 'active', 'issued', 'installed'):
            verdict = 'confirmed'
            act_status = 'issued'
        elif raw_status in ('failed', 'cancelled', 'refunded'):
            verdict = 'failed'
            act_status = raw_status
        else:
            verdict = 'still_unknown'
            act_status = 'pending'
        return EsimOrderStatusResult(
            supplier_id=self.supplier_id,
            supplier_order_id=supplier_order_id,
            verdict=verdict,
            activation_status=act_status,
            lpa_activation_code=lpa,
            apple_universal_install_url=build_apple_universal_install_url(lpa) if lpa else None,
            iccid=str(sim.get('iccid') or '').strip() or None,
            credit_type=self._default_credit_type,
        )

    def cancel_or_refund(self, supplier_order_id: str) -> EsimRefundResult:
        if not supplier_order_id:
            raise ValueError('supplier_order_id is required')
        resp = self._request('POST', f'/v2/orders/{quote(supplier_order_id, safe="")}/refund', idempotent_read=False)
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'airalo refund unauthorized (HTTP {resp.status_code})')
        if resp.status_code in (404, 405, 409, 422):
            return EsimRefundResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                status='rejected',
                refunded_amount_minor=0,
                currency='USD',
                credit_type=self._default_credit_type,
                reason='Supplier rejected automated cancellation/refund for this eSIM order.',
            )
        if resp.status_code >= 400:
            raise SupplierProtocolError(f'airalo refund error (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('airalo refund response is not JSON') from exc
        if not isinstance(body, dict):
            raise SupplierProtocolError('airalo refund response must be a JSON object')
        data = body.get('data') if isinstance(body.get('data'), dict) else {}
        refund_currency = validate_currency(str(data.get('currency') or 'USD'))
        return EsimRefundResult(
            supplier_id=self.supplier_id,
            supplier_order_id=supplier_order_id,
            status='refunded',
            refunded_amount_minor=decimal_to_minor(data.get('refund_amount', 0), currency=refund_currency),
            currency=refund_currency,
            credit_type=self._default_credit_type,
            reason='Refund accepted by supplier.',
        )
