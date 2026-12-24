"""SafetyWing embedded travel medical insurance adapter slot (fail-closed).

Environment variables (all required; no fabricated default host):
  - CJ_SAFETYWING_API_KEY
  - CJ_SAFETYWING_PARTNER_ID
  - CJ_SAFETYWING_BASE_URL (HTTPS required)

Compliance: legal_entity='HK', mode='L2', licensed insurer disclosed as MoR & underwriter.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import os
import time
from typing import Any, Callable, Literal, Mapping

import httpx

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
    InsuranceCancelResult,
    InsurancePolicyError,
    InsurancePolicyRejectedError,
    InsurancePolicyRequest,
    InsurancePolicyResult,
    InsurancePolicyStatusResult,
    InsuranceQuote,
    InsuranceQuoteRequest,
    InsuranceSupplierAdapter,
    InsuranceValidationError,
    LEGAL_ENTITY,
    MODE,
    encode_path_segment,
)

ENV_SAFETYWING_API_KEY = 'CJ_SAFETYWING_API_KEY'
ENV_SAFETYWING_PARTNER_ID = 'CJ_SAFETYWING_PARTNER_ID'
ENV_SAFETYWING_BASE_URL = 'CJ_SAFETYWING_BASE_URL'
SUPPLIER_ID_SAFETYWING = 'safetywing'
_DEFAULT_QUOTE_TTL = timedelta(minutes=30)


def _parse_iso_utc(raw: object, fallback: datetime) -> datetime:
    if not isinstance(raw, str) or not raw.strip():
        return fallback
    try:
        dt = datetime.fromisoformat(raw.strip().replace('Z', '+00:00'))
    except ValueError as exc:
        raise SupplierProtocolError('safetywing invalid timestamp') from exc
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise SupplierProtocolError('safetywing timestamp must be timezone-aware')
    return dt.astimezone(timezone.utc)


class SafetyWingAdapter(InsuranceSupplierAdapter):
    """SafetyWing Partner API adapter slot (legal_entity='HK', mode='L2')."""

    supplier_id = SUPPLIER_ID_SAFETYWING
    legal_entity: Literal['HK'] = LEGAL_ENTITY
    mode: Literal['L2'] = MODE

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

    def _credentials(self) -> tuple[str, str, str]:
        api_key = (self._env.get(ENV_SAFETYWING_API_KEY) or '').strip()
        partner_id = (self._env.get(ENV_SAFETYWING_PARTNER_ID) or '').strip()
        raw_base_url = (self._env.get(ENV_SAFETYWING_BASE_URL) or '').strip()
        if not api_key or not partner_id or not raw_base_url:
            raise SupplierNotConfiguredError(
                'safetywing not configured: set CJ_SAFETYWING_API_KEY, '
                'CJ_SAFETYWING_PARTNER_ID, and CJ_SAFETYWING_BASE_URL'
            )
        base_url = validate_base_url(raw_base_url, allow_http_local=self._allow_http_local)
        return api_key, partner_id, base_url

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: Mapping[str, Any] | None = None,
        extra_headers: Mapping[str, str] | None = None,
        idempotent_read: bool,
    ) -> httpx.Response:
        api_key, partner_id, base_url = self._credentials()
        headers = {
            'Accept': 'application/json',
            'X-API-Key': api_key,
            'X-Partner-Id': partner_id,
        }
        if json_body is not None:
            headers['Content-Type'] = 'application/json'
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
                return client.request(method, url, headers=headers, json=json_body, timeout=self._timeout)
            except httpx.ConnectError as exc:
                raise SupplierProtocolError('safetywing connection failed before transmission') from exc
            except (httpx.TimeoutException, httpx.RemoteProtocolError, httpx.NetworkError) as exc:
                raise SupplierTimeoutUnknownError(
                    'safetywing request timed out; policy order must enter UNKNOWN for reconciliation'
                ) from exc

        if self._http_client is not None:
            return _exec(self._http_client)
        with httpx.Client() as client:
            return _exec(client)

    def quote_policies(self, req: InsuranceQuoteRequest) -> list[InsuranceQuote]:
        _, partner_id, _ = self._credentials()
        body = {**req.to_payload(), 'partner_id': partner_id, 'legal_entity': LEGAL_ENTITY}
        resp = self._request('POST', '/v2/quotes', json_body=body, idempotent_read=True)
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'safetywing quote unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 400:
            raise SupplierProtocolError(f'safetywing quote error (HTTP {resp.status_code})')
        try:
            payload = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('safetywing quote response is not JSON') from exc
        raw_plans = payload.get('plans') if isinstance(payload, Mapping) else None
        if not isinstance(raw_plans, list):
            raise SupplierProtocolError('safetywing quote response missing plans array')

        now = self._clock().astimezone(timezone.utc)
        results: list[InsuranceQuote] = []
        for item in raw_plans:
            if not isinstance(item, Mapping):
                raise SupplierProtocolError('safetywing plan item must be an object')
            gross = item.get('premium_minor')
            tax = item.get('fees_minor', 0)
            if type(gross) is not int or gross < 0 or type(tax) is not int or tax < 0:
                raise SupplierProtocolError('safetywing plan invalid integer monetary fields')
            try:
                currency = validate_currency(str(item.get('currency') or req.currency))
                results.append(
                    InsuranceQuote(
                        quote_id=str(item.get('quote_id') or '').strip(),
                        supplier_id=self.supplier_id,
                        mor_entity=str(item.get('mor_entity') or '').strip(),
                        underwriter_name=str(item.get('underwriter') or '').strip(),
                        product_name=str(item.get('plan_name') or '').strip(),
                        coverage_summary=str(item.get('coverage_summary') or '').strip(),
                        policy_terms_url=str(item.get('terms_url') or '').strip(),
                        gross_amount_minor=gross,
                        taxes_and_fees_minor=tax,
                        currency=currency,
                        quoted_at=now,
                        expires_at=_parse_iso_utc(item.get('expires_at'), now + _DEFAULT_QUOTE_TTL),
                        cancellation_summary=str(
                            item.get('cancellation_summary') or 'Refer to licensed insurer policy terms.'
                        ),
                    )
                )
            except InsurancePolicyError:
                raise
            except (InsuranceValidationError, ValueError) as exc:
                raise SupplierProtocolError(f'safetywing quote malformed plan: {exc}') from exc
        results.sort(key=lambda q: (q.gross_amount_minor, q.quote_id))
        return results

    def issue_policy(self, req: InsurancePolicyRequest) -> InsurancePolicyResult:
        _, partner_id, _ = self._credentials()
        body = {**req.to_payload(), 'partner_id': partner_id, 'legal_entity': LEGAL_ENTITY}
        resp = self._request(
            'POST',
            '/v2/policies',
            json_body=body,
            extra_headers={'Idempotency-Key': req.client_request_id},
            idempotent_read=False,
        )
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'safetywing policy unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 500:
            raise SupplierTimeoutUnknownError(
                f'safetywing policy error (HTTP {resp.status_code}); order must enter UNKNOWN'
            )
        if resp.status_code >= 400:
            raise InsurancePolicyRejectedError(f'safetywing policy rejected (HTTP {resp.status_code})')
        try:
            data = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('safetywing policy response is not JSON') from exc
        if not isinstance(data, Mapping):
            raise SupplierProtocolError('safetywing policy response must be an object')
        raw_status = str(data.get('status') or '').strip().upper()
        if raw_status in ('ACTIVE', 'ISSUED', 'CONFIRMED'):
            status: Literal['confirmed', 'pending', 'unknown', 'failed'] = 'confirmed'
        elif raw_status in ('PENDING', 'PROCESSING'):
            status = 'pending'
        elif raw_status in ('FAILED', 'REJECTED', 'CANCELLED'):
            status = 'failed'
        else:
            status = 'unknown'
        gross = data.get('premium_minor')
        if type(gross) is not int or gross < 0:
            raise SupplierProtocolError('safetywing policy missing valid premium_minor')
        try:
            return InsurancePolicyResult(
                supplier_id=self.supplier_id,
                policy_id=str(data.get('policy_id') or '').strip(),
                order_id=req.order_id,
                mor_entity=str(data.get('mor_entity') or '').strip(),
                underwriter_name=str(data.get('underwriter') or '').strip(),
                status=status,
                policy_number=(str(data['policy_number']).strip() if data.get('policy_number') else None),
                gross_amount_minor=gross,
                currency=validate_currency(str(data.get('currency') or req.currency)),
                certificate_url=(str(data['certificate_url']).strip() if data.get('certificate_url') else None),
            )
        except InsurancePolicyError:
            raise
        except (InsuranceValidationError, ValueError) as exc:
            raise SupplierProtocolError(f'safetywing policy malformed response: {exc}') from exc

    def get_policy_status(self, policy_id: str) -> InsurancePolicyStatusResult:
        self._credentials()
        encoded = encode_path_segment(policy_id, 'policy_id')
        resp = self._request('GET', f'/v2/policies/{encoded}', idempotent_read=True)
        if resp.status_code == 404:
            return InsurancePolicyStatusResult(
                supplier_id=self.supplier_id,
                policy_id=policy_id,
                verdict='not_found',
                raw_status='not_found',
            )
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'safetywing status unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 400:
            raise SupplierProtocolError(f'safetywing status error (HTTP {resp.status_code})')
        try:
            data = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('safetywing status response is not JSON') from exc
        if not isinstance(data, Mapping):
            raise SupplierProtocolError('safetywing status response must be an object')
        raw_status = str(data.get('status') or '').strip().lower()
        if raw_status in ('active', 'issued', 'confirmed'):
            verdict: Literal['confirmed', 'failed', 'not_found', 'still_unknown'] = 'confirmed'
        elif raw_status in ('failed', 'rejected', 'cancelled'):
            verdict = 'failed'
        else:
            verdict = 'still_unknown'
        return InsurancePolicyStatusResult(
            supplier_id=self.supplier_id,
            policy_id=policy_id,
            verdict=verdict,
            raw_status=raw_status or 'unknown',
            policy_number=(str(data['policy_number']).strip() if data.get('policy_number') else None),
        )

    def cancel_policy(self, policy_id: str, *, idempotency_key: str | None = None) -> InsuranceCancelResult:
        self._credentials()
        encoded = encode_path_segment(policy_id, 'policy_id')
        idem_key = (
            idempotency_key.strip()
            if isinstance(idempotency_key, str) and idempotency_key.strip()
            else f'cancel-{hashlib.sha256(f"{self.supplier_id}:{policy_id}".encode("utf-8")).hexdigest()[:32]}'
        )
        resp = self._request(
            'POST',
            f'/v2/policies/{encoded}/cancel',
            json_body={},
            extra_headers={'Idempotency-Key': idem_key},
            idempotent_read=False,
        )
        if resp.status_code in (401, 403):
            raise SupplierAuthError(f'safetywing cancel unauthorized (HTTP {resp.status_code})')
        if resp.status_code >= 500:
            raise SupplierTimeoutUnknownError(
                f'safetywing cancel error (HTTP {resp.status_code}); reconcile before retrying'
            )
        if resp.status_code >= 400:
            raise InsurancePolicyRejectedError(f'safetywing cancel rejected (HTTP {resp.status_code})')
        try:
            data = resp.json()
        except ValueError as exc:
            raise SupplierProtocolError('safetywing cancel response is not JSON') from exc
        if not isinstance(data, Mapping):
            raise SupplierProtocolError('safetywing cancel response must be an object')
        refund = data.get('refunded_amount_minor', 0)
        if type(refund) is not int or refund < 0:
            raise SupplierProtocolError('safetywing cancel invalid refunded_amount_minor')
        raw_status = str(data.get('status') or '').strip().lower()
        if raw_status in ('cancelled', 'canceled', 'refunded'):
            status: Literal['cancelled', 'rejected', 'pending'] = 'cancelled'
        elif raw_status in ('pending', 'processing'):
            status = 'pending'
        else:
            status = 'rejected'
        return InsuranceCancelResult(
            supplier_id=self.supplier_id,
            policy_id=policy_id,
            status=status,
            refunded_amount_minor=refund,
            currency=validate_currency(str(data.get('currency') or 'USD')),
            reason=str(data.get('reason') or ''),
        )
