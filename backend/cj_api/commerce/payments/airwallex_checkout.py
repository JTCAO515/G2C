"""Airwallex HK Online Payments adapter (USD native acquiring, 0% FX checkout leakage) & webhook verifier.

Environment variables (strictly injected, zero hardcoded secrets, fail-closed):
  - CJ_AIRWALLEX_HK_CLIENT_ID
  - CJ_AIRWALLEX_HK_API_KEY
  - CJ_AIRWALLEX_HK_WEBHOOK_SECRET
  - CJ_AIRWALLEX_HK_API_BASE (optional override; defaults to https://api.airwallex.com)

Compliance & security invariants (ADR-0018 & B110-5):
  - Permitted ONLY for `legal_entity='HK'` (strictly forbids CN_GZ and US_NM).
  - Never touches Apple IAP (3.1.1 subscriptions remain completely isolated).
  - Native USD settlement preserved (`currency='USD'`, `native_usd_settlement=True`) to avoid
    automatic HKD conversion leakage when settling USD upstream suppliers.
  - All webhook verification enforces constant-time HMAC-SHA256 (`x-timestamp` + raw payload)
    with replay tolerance window (default 300s), fail-closed when secret is missing or placeholder.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import hashlib
import hmac
import json
import os
import re
import time
from typing import Any, Mapping
from urllib.parse import quote, urlparse

import httpx

from ..currency import currency_exponent, validate_currency
from ..orders.pii_guard import assert_no_sensitive_data
from ..registry import LegalEntity
from .stripe_checkout import (
    PaymentNotConfiguredError,
    PaymentPolicyError,
    WebhookSignatureError,
    assert_not_apple_iap,
)

ENV_AIRWALLEX_HK_CLIENT_ID = 'CJ_AIRWALLEX_HK_CLIENT_ID'
ENV_AIRWALLEX_HK_API_KEY = 'CJ_AIRWALLEX_HK_API_KEY'
ENV_AIRWALLEX_HK_WEBHOOK_SECRET = 'CJ_AIRWALLEX_HK_WEBHOOK_SECRET'
ENV_AIRWALLEX_HK_API_BASE = 'CJ_AIRWALLEX_HK_API_BASE'
DEFAULT_AIRWALLEX_API_BASE = 'https://api.airwallex.com'

_PLACEHOLDER_SECRET_RE = re.compile(
    r'(?i)(?:placeholder|changeme|replace|example|todo|tbd|dummy|fake_secret|<[^>]+>)'
)
_HEX64_RE = re.compile(r'^[0-9a-fA-F]{64}$')
_SAFE_AWX_ID_RE = re.compile(r'^[A-Za-z0-9_-]{4,128}$')
_ALLOWED_CURRENCIES: frozenset[str] = frozenset(('USD', 'HKD', 'EUR', 'GBP', 'AUD', 'SGD', 'JPY'))


class AirwallexNotConfiguredError(PaymentNotConfiguredError):
    """Raised fail-closed when Airwallex HK credentials or webhook secret are missing or placeholder."""


def _validate_secret_value(raw: str | None, env_name: str) -> str:
    cleaned = (raw or '').strip()
    if not cleaned or len(cleaned) < 8 or _PLACEHOLDER_SECRET_RE.search(cleaned):
        raise AirwallexNotConfiguredError(f'missing or placeholder Airwallex credential: {env_name}')
    return cleaned


def _validate_https_base(raw: str) -> str:
    cleaned = raw.strip().rstrip('/')
    if not cleaned:
        raise ValueError('Airwallex api_base must not be empty')
    parsed = urlparse(cleaned)
    if parsed.scheme != 'https' or not parsed.hostname:
        raise ValueError('Airwallex api_base must use HTTPS with a valid hostname')
    if parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
        raise ValueError('Airwallex api_base must not contain userinfo, query, or fragment')
    return cleaned


def format_major_decimal_amount(amount_minor: int, currency: str) -> str:
    if type(amount_minor) is not int or amount_minor <= 0:
        raise ValueError('amount_minor must be a positive integer')
    curr = validate_currency(currency)
    exp = currency_exponent(curr)
    if exp == 0:
        return str(amount_minor)
    scale = Decimal(10) ** exp
    quant = Decimal('1') / scale
    return str((Decimal(amount_minor) / scale).quantize(quant))


def is_airwallex_hk_configured(env: Mapping[str, str] | None = None) -> bool:
    source = os.environ if env is None else env
    try:
        _validate_secret_value(source.get(ENV_AIRWALLEX_HK_CLIENT_ID), ENV_AIRWALLEX_HK_CLIENT_ID)
        _validate_secret_value(source.get(ENV_AIRWALLEX_HK_API_KEY), ENV_AIRWALLEX_HK_API_KEY)
        return True
    except AirwallexNotConfiguredError:
        return False


@dataclass(frozen=True)
class AirwallexPaymentIntentResult:
    payment_intent_id: str
    client_secret: str
    status: str
    legal_entity: str
    amount_minor: int
    amount_major: str
    currency: str
    native_usd_settlement: bool
    merchant_order_id: str


@dataclass(frozen=True)
class AirwallexRefundResult:
    refund_id: str
    payment_intent_id: str
    status: str
    amount_minor: int
    currency: str
    request_id: str


@dataclass(frozen=True)
class AirwallexWebhookEvent:
    event_id: str
    event_name: str
    payment_intent_id: str | None
    merchant_order_id: str | None
    status: str | None
    amount_minor: int | None
    currency: str | None
    session_id: str | None
    order_id: str | None


def build_airwallex_webhook_headers(
    payload_bytes: bytes,
    webhook_secret: str,
    timestamp_ms: int,
) -> dict[str, str]:
    """Compute Airwallex x-timestamp and x-signature (HMAC-SHA256 of `{timestamp}{raw_body}`)."""
    ts_str = str(int(timestamp_ms))
    signed = ts_str.encode('utf-8') + payload_bytes
    sig = hmac.new(webhook_secret.encode('utf-8'), signed, hashlib.sha256).hexdigest()
    return {'x-timestamp': ts_str, 'x-signature': sig}


def verify_airwallex_webhook_signature(
    payload_bytes: bytes,
    *,
    timestamp_header: str | None,
    signature_header: str | None,
    env: Mapping[str, str] | None = None,
    webhook_secret: str | None = None,
    now_ms: int | None = None,
    tolerance_seconds: int = 300,
) -> AirwallexWebhookEvent:
    """Verify Airwallex HK webhook HMAC-SHA256 signature and replay window (fail-closed)."""
    source = os.environ if env is None else env
    secret = _validate_secret_value(
        webhook_secret if webhook_secret is not None else source.get(ENV_AIRWALLEX_HK_WEBHOOK_SECRET),
        ENV_AIRWALLEX_HK_WEBHOOK_SECRET,
    )
    ts_raw = (timestamp_header or '').strip()
    sig_raw = (signature_header or '').strip()
    if not ts_raw or not ts_raw.isascii() or not ts_raw.isdigit():
        raise WebhookSignatureError('missing or invalid Airwallex x-timestamp header')
    if not sig_raw or not _HEX64_RE.fullmatch(sig_raw):
        raise WebhookSignatureError('missing or malformed Airwallex x-signature header')

    ts_int = int(ts_raw)
    # Support millisecond (13-digit) or second (10-digit) timestamps consistently.
    ts_seconds = ts_int / 1000.0 if ts_int >= 10_000_000_000 else float(ts_int)
    current_seconds = (time.time() if now_ms is None else float(now_ms) / 1000.0)
    if abs(current_seconds - ts_seconds) > tolerance_seconds:
        raise WebhookSignatureError('Airwallex webhook timestamp outside replay tolerance window')

    signed = ts_raw.encode('utf-8') + payload_bytes
    expected = hmac.new(secret.encode('utf-8'), signed, hashlib.sha256).hexdigest().lower()
    if not hmac.compare_digest(expected, sig_raw.lower()):
        raise WebhookSignatureError('Airwallex webhook HMAC-SHA256 signature mismatch')

    try:
        body = json.loads(payload_bytes.decode('utf-8'))
    except (UnicodeDecodeError, ValueError) as exc:
        raise WebhookSignatureError('Airwallex webhook body is not valid UTF-8 JSON') from exc
    if not isinstance(body, dict):
        raise WebhookSignatureError('Airwallex webhook root must be a JSON object')

    event_id = str(body.get('id') or '').strip()
    event_name = str(body.get('name') or '').strip()
    if not event_id or not event_name:
        raise WebhookSignatureError('Airwallex webhook missing id or name')

    data_obj = body.get('data') if isinstance(body.get('data'), dict) else {}
    obj = data_obj.get('object') if isinstance(data_obj.get('object'), dict) else {}
    metadata = obj.get('metadata') if isinstance(obj.get('metadata'), dict) else {}

    raw_currency = str(obj.get('currency') or '').strip().upper() or None
    if raw_currency is not None:
        try:
            raw_currency = validate_currency(raw_currency)
        except ValueError as exc:
            raise WebhookSignatureError('Airwallex webhook invalid currency') from exc

    amount_minor: int | None = None
    raw_amount = obj.get('amount')
    if raw_amount is not None:
        if raw_currency is None:
            raise WebhookSignatureError('Airwallex webhook amount present without currency')
        exp = currency_exponent(raw_currency)
        try:
            dec = Decimal(str(raw_amount))
            if not dec.is_finite() or dec < 0:
                raise WebhookSignatureError('Airwallex webhook invalid amount')
            amount_minor = int((dec * (Decimal(10) ** exp)).to_integral_exact())
        except (InvalidOperation, ArithmeticError, ValueError, TypeError) as exc:
            raise WebhookSignatureError('Airwallex webhook malformed decimal amount') from exc

    # Payment intent / refund / dispute webhooks MUST carry currency & amount to prevent bypass.
    if event_name.startswith(('payment_intent.', 'refund.', 'payment_dispute.')):
        if raw_currency is None or amount_minor is None:
            raise WebhookSignatureError(f'Airwallex webhook {event_name} missing currency or amount')

    # Support refund events where payment_intent_id is in obj['payment_intent_id'] instead of obj['id'].
    pi_id_raw = str(obj.get('payment_intent_id') or obj.get('id') or '').strip() or None
    event = AirwallexWebhookEvent(
        event_id=event_id,
        event_name=event_name,
        payment_intent_id=pi_id_raw,
        merchant_order_id=str(obj.get('merchant_order_id') or '').strip() or None,
        status=str(obj.get('status') or '').strip().upper() or None,
        amount_minor=amount_minor,
        currency=raw_currency,
        session_id=str(metadata.get('session_id') or '').strip() or None,
        order_id=str(metadata.get('order_id') or '').strip() or None,
    )
    assert_no_sensitive_data(
        {
            'event_id': event.event_id,
            'merchant_order_id': event.merchant_order_id,
            'session_id': event.session_id,
            'order_id': event.order_id,
        },
        context='airwallex_webhook.metadata',
    )
    return event


class AirwallexHKCheckoutClient:
    """Airwallex HK Online Payments client with USD native acquiring and fail-closed env auth."""

    def __init__(
        self,
        *,
        env: Mapping[str, str] | None = None,
        http_client: httpx.Client | None = None,
        api_base: str | None = None,
        timeout_seconds: float = 10.0,
    ) -> None:
        self._env = os.environ if env is None else env
        self._http_client = http_client
        resolved_base = api_base or (self._env.get(ENV_AIRWALLEX_HK_API_BASE) or DEFAULT_AIRWALLEX_API_BASE)
        self._api_base = _validate_https_base(resolved_base)
        self._timeout = timeout_seconds

    def _credentials(self) -> tuple[str, str]:
        client_id = _validate_secret_value(self._env.get(ENV_AIRWALLEX_HK_CLIENT_ID), ENV_AIRWALLEX_HK_CLIENT_ID)
        api_key = _validate_secret_value(self._env.get(ENV_AIRWALLEX_HK_API_KEY), ENV_AIRWALLEX_HK_API_KEY)
        return client_id, api_key

    def _request(
        self,
        method: str,
        path: str,
        *,
        headers: Mapping[str, str],
        json_body: Mapping[str, Any] | None = None,
    ) -> httpx.Response:
        url = f'{self._api_base}{path}'
        if self._http_client is not None:
            return self._http_client.request(
                method,
                url,
                headers=dict(headers),
                json=dict(json_body) if json_body is not None else None,
                timeout=self._timeout,
            )
        with httpx.Client() as client:
            return client.request(
                method,
                url,
                headers=dict(headers),
                json=dict(json_body) if json_body is not None else None,
                timeout=self._timeout,
            )

    def authenticate(self) -> str:
        """Exchange Airwallex HK client_id + api_key for a short-lived Bearer token (fail-closed)."""
        client_id, api_key = self._credentials()
        resp = self._request(
            'POST',
            '/api/v1/authentication/login',
            headers={
                'x-client-id': client_id,
                'x-api-key': api_key,
                'Content-Type': 'application/json',
            },
        )
        if resp.status_code >= 400:
            raise RuntimeError(f'Airwallex HK authentication failed (HTTP {resp.status_code})')
        body = resp.json()
        token = str(body.get('token') or '').strip()
        if not token:
            raise RuntimeError('Airwallex HK authentication response missing token')
        return token

    def build_payment_intent_payload(
        self,
        *,
        legal_entity: LegalEntity,
        amount_minor: int,
        currency: str,
        merchant_order_id: str,
        request_id: str,
        product_type: str,
        session_id: str | None = None,
        return_url: str | None = None,
        payment_channel: str = 'airwallex_hk',
    ) -> dict[str, Any]:
        assert_not_apple_iap(payment_channel)
        if legal_entity != 'HK':
            raise PaymentPolicyError(
                f'Airwallex HK acquiring is restricted strictly to legal_entity=HK, got {legal_entity!r}'
            )
        curr = validate_currency(currency)
        if curr not in _ALLOWED_CURRENCIES:
            raise PaymentPolicyError(f'Airwallex HK unsupported settlement currency: {curr}')
        amount_str = format_major_decimal_amount(amount_minor, curr)
        clean_order = (merchant_order_id or '').strip()
        clean_req = (request_id or '').strip()
        if not clean_order or not clean_req:
            raise ValueError('merchant_order_id and request_id are required')
        metadata: dict[str, str] = {
            'legal_entity': 'HK',
            'order_id': clean_order,
            'product_type': product_type,
            'settlement_mode': 'usd_native_direct' if curr == 'USD' else 'direct_currency',
        }
        if session_id:
            metadata['session_id'] = session_id.strip()
        assert_no_sensitive_data(metadata, context='airwallex_checkout.metadata')

        payload: dict[str, Any] = {
            'request_id': clean_req,
            'amount': amount_str,
            'currency': curr,
            'merchant_order_id': clean_order,
            'descriptor': 'G2C HK',
            'metadata': metadata,
        }
        if return_url:
            cleaned_ret = return_url.strip()
            parsed = urlparse(cleaned_ret)
            if (
                parsed.scheme != 'https'
                or parsed.hostname not in ('go2china.space', 'www.go2china.space')
                or parsed.username is not None
                or parsed.password is not None
                or parsed.port not in (None, 443)
            ):
                raise PaymentPolicyError('return_url must be a clean HTTPS URL on go2china.space without userinfo or custom port')
            payload['return_url'] = cleaned_ret
        return payload

    def create_payment_intent(
        self,
        *,
        legal_entity: LegalEntity,
        amount_minor: int,
        currency: str = 'USD',
        merchant_order_id: str,
        request_id: str,
        product_type: str,
        session_id: str | None = None,
        return_url: str | None = None,
        payment_channel: str = 'airwallex_hk',
    ) -> AirwallexPaymentIntentResult:
        payload = self.build_payment_intent_payload(
            legal_entity=legal_entity,
            amount_minor=amount_minor,
            currency=currency,
            merchant_order_id=merchant_order_id,
            request_id=request_id,
            product_type=product_type,
            session_id=session_id,
            return_url=return_url,
            payment_channel=payment_channel,
        )
        token = self.authenticate()
        resp = self._request(
            'POST',
            '/api/v1/pa/payment_intents/create',
            headers={
                'Authorization': f'Bearer {token}',
                'Content-Type': 'application/json',
            },
            json_body=payload,
        )
        if resp.status_code >= 400:
            raise RuntimeError(f'Airwallex HK PaymentIntent creation failed (HTTP {resp.status_code})')
        body = resp.json()
        if not isinstance(body, dict):
            raise RuntimeError('Airwallex HK response must be a JSON object')
        pi_id = str(body.get('id') or '').strip()
        client_secret = str(body.get('client_secret') or '').strip()
        if not pi_id or not client_secret or not _SAFE_AWX_ID_RE.fullmatch(pi_id):
            raise RuntimeError('Airwallex HK response missing valid id or client_secret')
        try:
            curr = validate_currency(str(body.get('currency') or ''))
        except ValueError as exc:
            raise RuntimeError('Airwallex HK response missing or invalid currency') from exc
        if curr != payload['currency']:
            raise RuntimeError('Airwallex HK response currency mismatch')
        raw_resp_amount = body.get('amount')
        if raw_resp_amount is None:
            raise RuntimeError('Airwallex HK response missing amount')
        exp = currency_exponent(curr)
        try:
            resp_dec = Decimal(str(raw_resp_amount))
            if not resp_dec.is_finite() or resp_dec <= 0:
                raise RuntimeError('Airwallex HK response invalid amount')
            resp_minor = int((resp_dec * (Decimal(10) ** exp)).to_integral_exact())
        except (InvalidOperation, ArithmeticError, ValueError, TypeError) as exc:
            raise RuntimeError('Airwallex HK response malformed decimal amount') from exc
        if resp_minor != amount_minor:
            raise RuntimeError('Airwallex HK response amount mismatch')
        resp_merchant_order_id = str(body.get('merchant_order_id') or '').strip()
        if resp_merchant_order_id and resp_merchant_order_id != payload['merchant_order_id']:
            raise RuntimeError('Airwallex HK response merchant_order_id mismatch')
        return AirwallexPaymentIntentResult(
            payment_intent_id=pi_id,
            client_secret=client_secret,
            status=str(body.get('status') or 'REQUIRES_PAYMENT_METHOD').upper(),
            legal_entity='HK',
            amount_minor=resp_minor,
            amount_major=payload['amount'],
            currency=curr,
            native_usd_settlement=(curr == 'USD'),
            merchant_order_id=payload['merchant_order_id'],
        )

    def retrieve_payment_intent(self, *, payment_intent_id: str) -> AirwallexPaymentIntentResult:
        clean_pi = (payment_intent_id or '').strip()
        if not _SAFE_AWX_ID_RE.fullmatch(clean_pi):
            raise ValueError('invalid Airwallex payment_intent_id')
        token = self.authenticate()
        resp = self._request(
            'GET',
            f'/api/v1/pa/payment_intents/{quote(clean_pi, safe="")}',
            headers={'Authorization': f'Bearer {token}'},
        )
        if resp.status_code >= 400:
            raise RuntimeError(f'Airwallex HK PaymentIntent retrieval failed (HTTP {resp.status_code})')
        body = resp.json()
        if not isinstance(body, dict):
            raise RuntimeError('Airwallex HK response must be a JSON object')
        curr = validate_currency(str(body.get('currency') or ''))
        raw_amount = body.get('amount')
        exp = currency_exponent(curr)
        try:
            dec = Decimal(str(raw_amount))
            if not dec.is_finite() or dec <= 0:
                raise RuntimeError('Airwallex HK invalid retrieved amount')
            amount_minor = int((dec * (Decimal(10) ** exp)).to_integral_exact())
        except (InvalidOperation, ArithmeticError, ValueError, TypeError) as exc:
            raise RuntimeError('Airwallex HK malformed retrieved amount') from exc
        return AirwallexPaymentIntentResult(
            payment_intent_id=str(body.get('id') or clean_pi),
            client_secret=str(body.get('client_secret') or ''),
            status=str(body.get('status') or '').upper(),
            legal_entity='HK',
            amount_minor=amount_minor,
            amount_major=format_major_decimal_amount(amount_minor, curr),
            currency=curr,
            native_usd_settlement=(curr == 'USD'),
            merchant_order_id=str(body.get('merchant_order_id') or ''),
        )

    def create_refund(
        self,
        *,
        payment_intent_id: str,
        amount_minor: int,
        currency: str,
        request_id: str,
        reason: str = 'REQUESTED_BY_CUSTOMER',
    ) -> AirwallexRefundResult:
        clean_pi = (payment_intent_id or '').strip()
        if not _SAFE_AWX_ID_RE.fullmatch(clean_pi):
            raise ValueError('invalid Airwallex payment_intent_id')
        curr = validate_currency(currency)
        amount_str = format_major_decimal_amount(amount_minor, curr)
        token = self.authenticate()
        resp = self._request(
            'POST',
            '/api/v1/pa/refunds/create',
            headers={
                'Authorization': f'Bearer {token}',
                'Content-Type': 'application/json',
            },
            json_body={
                'request_id': request_id.strip(),
                'payment_intent_id': clean_pi,
                'amount': amount_str,
                'reason': reason,
            },
        )
        if resp.status_code >= 400:
            raise RuntimeError(f'Airwallex HK refund failed (HTTP {resp.status_code})')
        body = resp.json()
        if not isinstance(body, dict):
            raise RuntimeError('Airwallex HK malformed refund response')
        refund_id = str(body.get('id') or '').strip()
        if not refund_id:
            raise RuntimeError('Airwallex HK refund missing id')
        resp_pi = body.get('payment_intent_id')
        if resp_pi is not None and str(resp_pi).strip() != clean_pi:
            raise RuntimeError('Airwallex HK refund payment_intent_id mismatch')
        resp_curr = body.get('currency')
        if resp_curr is not None:
            try:
                if validate_currency(str(resp_curr)) != curr:
                    raise RuntimeError('Airwallex HK refund currency mismatch')
            except ValueError as exc:
                raise RuntimeError('Airwallex HK refund currency invalid') from exc
        raw_amount = body.get('amount')
        if raw_amount is None:
            raise RuntimeError('Airwallex HK refund missing amount')
        exp = currency_exponent(curr)
        try:
            dec = Decimal(str(raw_amount))
            if not dec.is_finite() or dec <= 0:
                raise RuntimeError('Airwallex HK refund invalid amount')
            returned_minor = int((dec * (Decimal(10) ** exp)).to_integral_exact())
        except (InvalidOperation, ArithmeticError, ValueError, TypeError) as exc:
            raise RuntimeError('Airwallex HK refund malformed amount') from exc
        if returned_minor != amount_minor:
            raise RuntimeError('Airwallex HK refund amount mismatch')
        return AirwallexRefundResult(
            refund_id=refund_id,
            payment_intent_id=clean_pi,
            status=str(body.get('status') or 'RECEIVED').upper(),
            amount_minor=returned_minor,
            currency=curr,
            request_id=request_id.strip(),
        )
