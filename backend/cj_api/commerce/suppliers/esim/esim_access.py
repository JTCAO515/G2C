"""eSIM Access production HTTP adapter (fail-closed without real API credentials).

Environment variables:
  - CJ_ESIM_ACCESS_ACCESS_CODE
  - CJ_ESIM_ACCESS_SECRET_KEY
  - CJ_ESIM_ACCESS_BASE_URL (default: https://api.esimaccess.com/api/v1/open)
"""
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any, Callable, Mapping

import httpx

from ...orders.pii_guard import generate_safe_opaque_id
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

ENV_ACCESS_CODE = 'CJ_ESIM_ACCESS_ACCESS_CODE'
ENV_SECRET_KEY = 'CJ_ESIM_ACCESS_SECRET_KEY'
ENV_BASE_URL = 'CJ_ESIM_ACCESS_BASE_URL'
DEFAULT_BASE_URL = 'https://api.esimaccess.com/api/v1/open'
_QUOTE_TTL = timedelta(minutes=15)
_BYTES_PER_GB = 1024 ** 3
_BYTES_PER_MB = 1024 ** 2
_INSUFFICIENT_BALANCE_CODES = frozenset(('200007', 'INSUFFICIENT_BALANCE'))


def compute_esim_access_signature(
    *,
    timestamp: str,
    request_id: str,
    access_code: str,
    body_text: str,
    secret_key: str,
) -> str:
    """Compute HMAC-SHA256 RT-Signature over timestamp + requestId + accessCode + raw body."""
    sign_data = f'{timestamp}{request_id}{access_code}{body_text}'.encode('utf-8')
    return hmac.new(secret_key.encode('utf-8'), sign_data, hashlib.sha256).hexdigest().upper()


def verify_esim_access_signature(
    body_bytes: bytes,
    *,
    access_code: str,
    secret_key: str,
    timestamp: str,
    request_id: str,
    signature: str,
    now_ts: int | None = None,
    tolerance_seconds: int = 300,
) -> bool:
    """Constant-time verification of RT-Signature with replay-window check."""
    if not secret_key or not access_code or not signature or not timestamp or not request_id:
        return False
    try:
        ts_val = int(timestamp)
    except ValueError:
        return False
    # Accept millisecond timestamps (13 digits) or second timestamps (10 digits).
    ts_seconds = ts_val / 1000.0 if ts_val >= 10 ** 12 else float(ts_val)
    current = time.time() if now_ts is None else float(now_ts)
    if abs(current - ts_seconds) > tolerance_seconds:
        return False
    expected = compute_esim_access_signature(
        timestamp=timestamp,
        request_id=request_id,
        access_code=access_code,
        body_text=body_bytes.decode('utf-8'),
        secret_key=secret_key,
    )
    return hmac.compare_digest(expected, signature.strip().upper())


class EsimAccessAdapter(EsimSupplierAdapter):
    """Production HTTP adapter for eSIM Access (mode=L3)."""

    supplier_id = 'esim_access'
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

    def _credentials(self) -> tuple[str, str, str]:
        access_code = (self._env.get(ENV_ACCESS_CODE) or '').strip()
        secret_key = (self._env.get(ENV_SECRET_KEY) or '').strip()
        raw_base_url = (self._env.get(ENV_BASE_URL) or DEFAULT_BASE_URL).strip()
        if not access_code or not secret_key:
            raise SupplierNotConfiguredError(
                'esim_access credentials missing: configure CJ_ESIM_ACCESS_ACCESS_CODE and CJ_ESIM_ACCESS_SECRET_KEY'
            )
        base_url = validate_base_url(raw_base_url, allow_http_local=self._allow_http_local)
        return access_code, secret_key, base_url

    def _signed_headers(self, access_code: str, secret_key: str, body_text: str, request_id: str) -> dict[str, str]:
        timestamp = str(int(self._clock().timestamp() * 1000))
        signature = compute_esim_access_signature(
            timestamp=timestamp,
            request_id=request_id,
            access_code=access_code,
            body_text=body_text,
            secret_key=secret_key,
        )
        return {
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'RT-AccessCode': access_code,
            'RT-RequestID': request_id,
            'RT-Timestamp': timestamp,
            'RT-Signature': signature,
        }

    def _parse_response(self, response: httpx.Response, *, access_code: str, secret_key: str) -> Mapping[str, Any]:
        sig_header = response.headers.get('RT-Signature')
        if sig_header:
            ts = response.headers.get('RT-Timestamp', '')
            req_id = response.headers.get('RT-RequestID', '')
            ok = verify_esim_access_signature(
                response.content,
                access_code=access_code,
                secret_key=secret_key,
                timestamp=ts,
                request_id=req_id,
                signature=sig_header,
                now_ts=int(self._clock().timestamp()),
            )
            if not ok:
                raise SupplierAuthError('esim_access response signature verification failed')
        if response.status_code in (401, 403):
            raise SupplierAuthError(f'esim_access rejected credentials (HTTP {response.status_code})')
        if response.status_code >= 500:
            raise SupplierProtocolError(f'esim_access upstream error (HTTP {response.status_code})')
        try:
            payload = response.json()
        except ValueError as exc:
            raise SupplierProtocolError('esim_access returned non-JSON response') from exc
        if not isinstance(payload, dict):
            raise SupplierProtocolError('esim_access response root must be a JSON object')
        if not payload.get('success', False):
            err_code = str(payload.get('errorCode') or '').strip()
            err_msg = str(payload.get('errorMsg') or '').strip()
            if err_code in _INSUFFICIENT_BALANCE_CODES or 'balance' in err_msg.lower():
                raise SupplierInsufficientBalanceError(f'esim_access insufficient balance ({err_code or "unknown"})')
            if err_code in ('101001', '101002', '101003'):
                raise SupplierAuthError(f'esim_access auth/signature error ({err_code})')
            raise SupplierActivationFailedError(f'esim_access error ({err_code or response.status_code})')
        return payload

    def _post(
        self,
        path: str,
        payload: Mapping[str, Any],
        *,
        idempotent_read: bool,
        request_id: str | None = None,
    ) -> Mapping[str, Any]:
        access_code, secret_key, base_url = self._credentials()
        body_text = json.dumps(payload, separators=(',', ':'), sort_keys=True)
        req_id = request_id or generate_safe_opaque_id('ea', 12)
        headers = self._signed_headers(access_code, secret_key, body_text, req_id)
        url = f'{base_url}{path}'

        def _exec(client: httpx.Client) -> httpx.Response:
            if idempotent_read:
                return request_idempotent_with_retry(
                    client,
                    'POST',
                    url,
                    headers=headers,
                    content=body_text.encode('utf-8'),
                    timeout=self._timeout,
                    max_retries=self._max_retries,
                    backoff_seconds=self._backoff,
                    sleep_fn=self._sleep,
                )
            try:
                return client.post(
                    url,
                    headers=headers,
                    content=body_text.encode('utf-8'),
                    timeout=self._timeout,
                )
            except (httpx.TimeoutException, httpx.RemoteProtocolError) as exc:
                raise SupplierTimeoutUnknownError(
                    'esim_access provisioning timed out; order must enter UNKNOWN for reconciliation'
                ) from exc
            except httpx.ConnectError as exc:
                raise SupplierProtocolError('esim_access connection failed before transmission') from exc

        if self._http_client is not None:
            response = _exec(self._http_client)
        else:
            with httpx.Client() as client:
                response = _exec(client)
        return self._parse_response(response, access_code=access_code, secret_key=secret_key)

    def _package_to_offer(self, pkg: Mapping[str, Any], *, now: datetime) -> EsimOffer:
        offer_id = str(pkg.get('packageCode') or pkg.get('slug') or '').strip()
        if not offer_id:
            raise SupplierProtocolError('esim_access package missing packageCode')
        volume_bytes = pkg.get('volume')
        if volume_bytes is None:
            raise SupplierProtocolError('esim_access package missing volume')
        data_gb = round(float(volume_bytes) / _BYTES_PER_GB, 2)
        days = int(pkg.get('duration') or 0)
        # eSIM Access reports price in 1/10000 currency units.
        currency = validate_currency(str(pkg.get('currencyCode') or 'USD'))
        price_minor = decimal_to_minor(pkg.get('price', 0), currency=currency, divisor=10000)
        name = str(pkg.get('name') or f'China {data_gb:g}GB {days} Days eSIM').strip()
        desc = str(pkg.get('description') or 'Standard international roaming data plan.').strip()
        exit_region = extract_exit_region_from_text(
            f'{name} {desc} {pkg.get("ipExport", "")}',
            raw_code=str(pkg.get('ipExport') or '') or None,
        )
        location_raw = str(pkg.get('location') or 'CN')
        coverage = tuple(part.strip().upper() for part in location_raw.split(',') if part.strip()) or ('CN',)
        credit_raw = str(pkg.get('creditType') or '').strip()
        credit_type: CreditType = (
            'non_withdrawable_credit'
            if credit_raw == 'non_withdrawable_credit'
            else self._default_credit_type
        )
        return EsimOffer(
            offer_id=offer_id,
            supplier_id=self.supplier_id,
            mode=self.mode,
            mor_entity=self.mor_entity,
            name=name,
            data_gb=data_gb,
            days=days,
            price_minor=price_minor,
            currency=currency,
            roaming_exit_region=exit_region,
            coverage_regions=coverage,
            network_note=desc,
            credit_type=credit_type,
            compatibility=DEFAULT_ESIM_COMPATIBILITY,
            quoted_at=now,
            expires_at=now + _QUOTE_TTL,
            cancellation_summary='Unused profiles may be cancelled before activation per supplier terms.',
            verified_status='verified',
            verified_source='esim_access_api',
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
        data = self._post('/package/list', {'locationCode': 'CN'}, idempotent_read=True)
        obj = data.get('obj') or {}
        pkg_list = obj.get('packageList') if isinstance(obj, dict) else []
        if not isinstance(pkg_list, list):
            raise SupplierProtocolError('esim_access packageList must be a list')
        now = self._clock().astimezone(timezone.utc)
        offers = [self._package_to_offer(pkg, now=now) for pkg in pkg_list if isinstance(pkg, dict)]
        return filter_offers(offers, days=days, data_gb_min=data_gb_min, currency=currency, exit_region=exit_region)

    def quote_offer(self, offer_id: str, *, currency: str = 'USD') -> EsimOffer:
        want_currency = validate_currency(currency)
        data = self._post('/package/list', {'packageCode': offer_id}, idempotent_read=True)
        obj = data.get('obj') or {}
        pkg_list = obj.get('packageList') if isinstance(obj, dict) else []
        now = self._clock().astimezone(timezone.utc)
        for pkg in pkg_list:
            if isinstance(pkg, dict) and str(pkg.get('packageCode') or pkg.get('slug') or '').strip() == offer_id:
                offer = self._package_to_offer(pkg, now=now)
                if offer.currency != want_currency:
                    raise SupplierOfferNotFoundError(f'offer {offer_id} unavailable in {want_currency}')
                return offer
        raise SupplierOfferNotFoundError(f'offer not found on esim_access: {offer_id}')

    def provision_order(
        self,
        order_id: str,
        offer_id: str,
        idempotency_key: str,
    ) -> EsimProvisionResult:
        if not idempotency_key or not order_id or not offer_id:
            raise ValueError('order_id, offer_id, and idempotency_key are required')
        data = self._post(
            '/esim/order',
            {
                'transactionId': idempotency_key,
                'packageInfoList': [{'packageCode': offer_id, 'count': 1}],
            },
            idempotent_read=False,
            request_id=idempotency_key,
        )
        obj = data.get('obj') or {}
        supplier_order_id = str(obj.get('orderNo') or '').strip() if isinstance(obj, dict) else ''
        if not supplier_order_id:
            raise SupplierProtocolError('esim_access order response missing orderNo')
        lpa_raw = str(obj.get('ac') or '').strip() if isinstance(obj, dict) else ''
        iccid = str(obj.get('iccid') or '').strip() or None if isinstance(obj, dict) else None
        credit_type: CreditType = (
            'non_withdrawable_credit'
            if str(obj.get('creditType') or '').strip() == 'non_withdrawable_credit'
            else self._default_credit_type
        )
        if lpa_raw:
            lpa = validate_lpa_activation_code(lpa_raw)
            prov_currency = validate_currency(str(obj.get('currencyCode') or 'USD'))
            return EsimProvisionResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                order_id=order_id,
                status='confirmed',
                lpa_activation_code=lpa,
                apple_universal_install_url=build_apple_universal_install_url(lpa),
                iccid=iccid,
                roaming_exit_region=extract_exit_region_from_text(str(obj.get('ipExport') or '')),
                credit_type=credit_type,
                credit_used_minor=decimal_to_minor(obj.get('amount', 0), currency=prov_currency, divisor=10000),
                currency=prov_currency,
                compatibility=DEFAULT_ESIM_COMPATIBILITY,
                raw_status='GOT_RESOURCE',
            )
        return EsimProvisionResult(
            supplier_id=self.supplier_id,
            supplier_order_id=supplier_order_id,
            order_id=order_id,
            status='pending',
            credit_type=credit_type,
            compatibility=DEFAULT_ESIM_COMPATIBILITY,
            raw_status='RELEASE_WAITING',
        )

    def _parse_query_items(
        self,
        items: object,
        *,
        fallback_supplier_order_id: str,
    ) -> EsimOrderStatusResult:
        if not isinstance(items, list) or not items:
            return EsimOrderStatusResult(
                supplier_id=self.supplier_id,
                supplier_order_id=fallback_supplier_order_id,
                verdict='not_found',
                activation_status='not_found',
                credit_type=self._default_credit_type,
            )
        item = items[0]
        if not isinstance(item, dict):
            raise SupplierProtocolError('esim_access query item must be an object')
        resolved_order_no = str(item.get('orderNo') or fallback_supplier_order_id).strip()
        raw_status = str(item.get('esimStatus') or '').strip().upper()
        lpa_raw = str(item.get('ac') or '').strip()
        lpa = validate_lpa_activation_code(lpa_raw) if lpa_raw else None
        install_url = build_apple_universal_install_url(lpa) if lpa else None
        iccid = str(item.get('iccid') or '').strip() or None
        total_vol = item.get('totalVolume')
        used_vol = item.get('orderUsage')
        remaining_mb: int | None = None
        if isinstance(total_vol, (int, float)) and isinstance(used_vol, (int, float)):
            remaining_mb = max(0, int((total_vol - used_vol) // _BYTES_PER_MB))

        if raw_status in ('GOT_RESOURCE', 'IN_USE', 'USED_UP'):
            verdict = 'confirmed'
            act_status = 'activated' if raw_status == 'IN_USE' else 'issued'
        elif raw_status in ('CANCEL', 'REVOKED', 'FAILED'):
            verdict = 'failed'
            act_status = 'cancelled' if raw_status == 'CANCEL' else 'failed'
        else:
            verdict = 'still_unknown'
            act_status = 'pending'

        return EsimOrderStatusResult(
            supplier_id=self.supplier_id,
            supplier_order_id=resolved_order_no,
            verdict=verdict,
            activation_status=act_status,
            lpa_activation_code=lpa,
            apple_universal_install_url=install_url,
            iccid=iccid,
            data_remaining_mb=remaining_mb,
            credit_type=self._default_credit_type,
        )

    def get_order_status(self, supplier_order_id: str) -> EsimOrderStatusResult:
        if not supplier_order_id:
            raise ValueError('supplier_order_id is required')
        data = self._post(
            '/esim/query',
            {'orderNo': supplier_order_id, 'pager': {'pageNum': 1, 'pageSize': 10}},
            idempotent_read=True,
        )
        obj = data.get('obj') or {}
        items = obj.get('esimList') if isinstance(obj, dict) else []
        return self._parse_query_items(items, fallback_supplier_order_id=supplier_order_id)

    def lookup_order_by_client_reference(
        self,
        *,
        order_id: str,
        idempotency_key: str,
    ) -> EsimOrderStatusResult | None:
        ref = (idempotency_key or order_id or '').strip()
        if not ref:
            return None
        data = self._post(
            '/esim/query',
            {'transactionId': ref, 'pager': {'pageNum': 1, 'pageSize': 10}},
            idempotent_read=True,
        )
        obj = data.get('obj') or {}
        items = obj.get('esimList') if isinstance(obj, dict) else []
        return self._parse_query_items(items, fallback_supplier_order_id='')

    def cancel_or_refund(self, supplier_order_id: str) -> EsimRefundResult:
        if not supplier_order_id:
            raise ValueError('supplier_order_id is required')
        data = self._post('/esim/cancel', {'orderNo': supplier_order_id}, idempotent_read=False)
        obj = data.get('obj') if isinstance(data.get('obj'), dict) else {}
        currency = validate_currency(str((obj or {}).get('currencyCode') or 'USD'))
        refund_minor = decimal_to_minor(obj.get('refundAmount', 0), currency=currency, divisor=10000) if obj else 0
        credit_type: CreditType = (
            'non_withdrawable_credit'
            if str((obj or {}).get('creditType') or '').strip() == 'non_withdrawable_credit'
            else self._default_credit_type
        )
        return EsimRefundResult(
            supplier_id=self.supplier_id,
            supplier_order_id=supplier_order_id,
            status='refunded',
            refunded_amount_minor=refund_minor,
            currency=currency,
            credit_type=credit_type,
            reason='Cancelled with supplier before activation.',
        )
