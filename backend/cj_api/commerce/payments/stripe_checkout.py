"""Stripe PaymentIntent + Apple Pay contract and HMAC-SHA256 webhook verifier (HK / US_NM).

Environment variables:
  - HK:    CJ_STRIPE_HK_SECRET_KEY, CJ_STRIPE_HK_WEBHOOK_SECRET
  - US_NM: CJ_STRIPE_US_SECRET_KEY, CJ_STRIPE_US_WEBHOOK_SECRET

Hard rules (ADR-0018 sections 2.2, 4.2):
  - Never touches Apple IAP (3.1.1 subscriptions remain completely isolated).
  - CN_GZ is forbidden on Stripe (must use licensed mainland split-pay).
  - US_NM MUST NOT collect forward airfare or hotel principal (CA CST / FL SOT guard).
  - All webhook verification uses constant-time hmac.compare_digest + replay timestamp window.
  - Missing keys always fail closed (never fabricate client secrets or accept unverified webhooks).
"""
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
import re
import time
from typing import Any, Literal, Mapping, Sequence
from urllib.parse import quote, urlencode, urlparse

import httpx

from ..currency import currency_exponent, validate_currency
from ..orders.pii_guard import assert_no_sensitive_data
from ..registry import LegalEntity

StripeEntity = Literal['HK', 'US_NM']
StripePaymentMethod = Literal['card', 'apple_pay']

ENV_STRIPE_HK_SECRET_KEY = 'CJ_STRIPE_HK_SECRET_KEY'
ENV_STRIPE_HK_WEBHOOK_SECRET = 'CJ_STRIPE_HK_WEBHOOK_SECRET'
ENV_STRIPE_US_SECRET_KEY = 'CJ_STRIPE_US_SECRET_KEY'
ENV_STRIPE_US_WEBHOOK_SECRET = 'CJ_STRIPE_US_WEBHOOK_SECRET'
DEFAULT_STRIPE_API_BASE = 'https://api.stripe.com'

_CURRENCY_RE = re.compile(r'^[A-Z]{3}$')
_HEX64_RE = re.compile(r'^[0-9a-fA-F]{64}$')
_SAFE_CODE_RE = re.compile(r'^[a-z0-9_]{1,64}$')
_SAFE_STRIPE_ID_RE = re.compile(r'^[A-Za-z0-9_-]{3,128}$')
_ALLOWED_METHODS: frozenset[str] = frozenset(('card', 'apple_pay'))
_ALLOWED_STRIPE_REFUND_REASONS: frozenset[str] = frozenset(('duplicate', 'fraudulent', 'requested_by_customer'))
_ALLOWED_STRIPE_REFUND_STATUSES: frozenset[str] = frozenset(
    ('succeeded', 'pending', 'failed', 'canceled', 'requires_action')
)
_US_NM_FORBIDDEN_PRINCIPAL_PRODUCTS: frozenset[str] = frozenset(('flight', 'hotel'))
_US_NM_FORBIDDEN_PRINCIPAL_CATEGORIES: frozenset[str] = frozenset(('transport', 'lodging'))
_FORBIDDEN_IAP_CHANNELS: frozenset[str] = frozenset(('apple_iap', 'iap', 'storekit', 'app_store_iap'))


class PaymentNotConfiguredError(RuntimeError):
    """Raised when required payment credentials or webhook secrets are missing (fail-closed)."""


class PaymentPolicyError(ValueError):
    """Raised when a payment violates entity, IAP-isolation, or CST/SOT policy constraints."""


class WebhookSignatureError(ValueError):
    """Raised when a webhook signature is missing, malformed, replayed, or invalid."""


class StripeRefundError(RuntimeError):
    """Raised when a Stripe /v1/refunds call fails or returns an invalid/mismatched response."""

    def __init__(self, message: str, *, ambiguous: bool = False) -> None:
        super().__init__(message)
        self.ambiguous = ambiguous


def _validate_https_api_base(raw_url: str) -> str:
    cleaned = raw_url.strip().rstrip('/')
    if not cleaned:
        raise ValueError('Stripe api_base must not be empty')
    parsed = urlparse(cleaned)
    if parsed.scheme != 'https' or not parsed.hostname:
        raise ValueError('Stripe api_base must use HTTPS with a valid hostname')
    if parsed.username is not None or parsed.password is not None:
        raise ValueError('Stripe api_base must not contain userinfo')
    if parsed.query or parsed.fragment:
        raise ValueError('Stripe api_base must not contain query or fragment')
    return cleaned


def stripe_env_names(legal_entity: str) -> tuple[str, str]:
    if legal_entity == 'HK':
        return ENV_STRIPE_HK_SECRET_KEY, ENV_STRIPE_HK_WEBHOOK_SECRET
    if legal_entity == 'US_NM':
        return ENV_STRIPE_US_SECRET_KEY, ENV_STRIPE_US_WEBHOOK_SECRET
    raise PaymentPolicyError(f'Stripe checkout is only permitted for HK or US_NM, got {legal_entity!r}')


def assert_not_apple_iap(payment_channel: str | None) -> None:
    if payment_channel is None:
        return
    normalized = payment_channel.strip().lower()
    if normalized in _FORBIDDEN_IAP_CHANNELS or 'apple_iap' in normalized or 'storekit' in normalized:
        raise PaymentPolicyError('Commerce external payments must never use or touch Apple IAP')


def assert_stripe_entity_policy(
    legal_entity: LegalEntity,
    *,
    product_type: str,
    bundle_category: str | None = None,
    is_forward_principal: bool = False,
) -> StripeEntity:
    if legal_entity not in ('HK', 'US_NM'):
        raise PaymentPolicyError(f'Stripe checkout is forbidden for legal_entity={legal_entity!r}')
    if legal_entity == 'US_NM':
        if product_type in _US_NM_FORBIDDEN_PRINCIPAL_PRODUCTS:
            raise PaymentPolicyError(
                f'US_NM is forbidden from collecting forward {product_type} principal (CST/SOT guard)'
            )
        if is_forward_principal and (
            bundle_category in _US_NM_FORBIDDEN_PRINCIPAL_CATEGORIES
            or product_type in ('train', 'transfer', 'attraction_ticket')
        ):
            raise PaymentPolicyError(
                'US_NM is forbidden from collecting forward travel principal (CST/SOT guard)'
            )
    return legal_entity


@dataclass(frozen=True)
class StripePaymentIntentResult:
    payment_intent_id: str
    client_secret: str
    status: str
    legal_entity: StripeEntity
    amount_minor: int
    currency: str
    payment_method_types: tuple[StripePaymentMethod, ...]
    merchant_descriptor: str


@dataclass(frozen=True)
class StripeRefundResult:
    refund_id: str
    payment_intent_id: str
    status: str
    amount_minor: int
    currency: str
    legal_entity: StripeEntity
    idempotency_key: str


def build_stripe_signature_header(
    payload_bytes: bytes,
    webhook_secret: str,
    timestamp: int,
) -> str:
    """Build a Stripe-Signature header value (t=...,v1=...) for signing or deterministic tests."""
    signed = f'{timestamp}.'.encode('utf-8') + payload_bytes
    digest = hmac.new(webhook_secret.encode('utf-8'), signed, hashlib.sha256).hexdigest()
    return f't={timestamp},v1={digest}'


@dataclass(frozen=True)
class StripeWebhookEvent:
    event_id: str
    event_type: str
    legal_entity: StripeEntity
    payment_intent_id: str | None
    status: str | None
    amount_minor: int | None
    currency: str | None
    order_id: str | None
    client_request_id: str | None
    offer_id: str | None
    supplier_id: str | None
    charge_id: str | None = None
    dispute_id: str | None = None
    dispute_reason: str | None = None
    amount_refunded_minor: int | None = None
    refunded_full: bool | None = None
    last_payment_error_code: str | None = None


def verify_stripe_webhook_signature(
    payload_bytes: bytes,
    signature_header: str | None,
    *,
    legal_entity: LegalEntity,
    env: Mapping[str, str] | None = None,
    webhook_secret: str | None = None,
    now_ts: int | None = None,
    tolerance_seconds: int = 300,
) -> StripeWebhookEvent:
    """Verify Stripe Webhook HMAC-SHA256 signature and timestamp replay window (fail-closed)."""
    entity = legal_entity
    _, secret_env_name = stripe_env_names(entity)
    source = os.environ if env is None else env
    secret = (webhook_secret if webhook_secret is not None else (source.get(secret_env_name) or '')).strip()
    if not secret:
        raise PaymentNotConfiguredError(f'missing Stripe webhook secret: {secret_env_name}')
    if not signature_header or not signature_header.strip():
        raise WebhookSignatureError('missing Stripe-Signature header')

    timestamp: int | None = None
    signatures: list[str] = []
    for part in signature_header.split(','):
        if '=' not in part:
            continue
        k, v = part.split('=', 1)
        key = k.strip()
        val = v.strip()
        if key == 't':
            if not val.isascii() or not val.isdigit():
                raise WebhookSignatureError('invalid Stripe-Signature timestamp')
            timestamp = int(val)
        elif key == 'v1':
            if not _HEX64_RE.fullmatch(val):
                raise WebhookSignatureError('invalid Stripe-Signature v1 digest format')
            signatures.append(val.lower())

    if timestamp is None or not signatures:
        raise WebhookSignatureError('Stripe-Signature missing t or v1 fields')

    current = int(time.time()) if now_ts is None else int(now_ts)
    if abs(current - timestamp) > tolerance_seconds:
        raise WebhookSignatureError('Stripe webhook timestamp outside replay tolerance window')

    signed_payload = f'{timestamp}.'.encode('utf-8') + payload_bytes
    expected = hmac.new(secret.encode('utf-8'), signed_payload, hashlib.sha256).hexdigest().lower()
    matched = False
    for candidate in signatures:
        if hmac.compare_digest(expected, candidate):
            matched = True
    if not matched:
        raise WebhookSignatureError('Stripe webhook HMAC-SHA256 signature mismatch')

    try:
        data = json.loads(payload_bytes.decode('utf-8'))
    except (UnicodeDecodeError, ValueError) as exc:
        raise WebhookSignatureError('Stripe webhook body is not valid UTF-8 JSON') from exc
    if not isinstance(data, dict):
        raise WebhookSignatureError('Stripe webhook root must be a JSON object')

    event_id = str(data.get('id') or '').strip()
    event_type = str(data.get('type') or '').strip()
    if not event_id or not event_type:
        raise WebhookSignatureError('Stripe webhook missing id or type')

    obj = ((data.get('data') or {}).get('object') if isinstance(data.get('data'), dict) else None) or {}
    if not isinstance(obj, dict):
        obj = {}
    metadata = obj.get('metadata') if isinstance(obj.get('metadata'), dict) else {}

    charge_id: str | None = None
    dispute_id: str | None = None
    dispute_reason: str | None = None
    amount_refunded_minor: int | None = None
    refunded_full: bool | None = None
    last_payment_error_code: str | None = None

    if event_type == 'payment_intent.succeeded':
        raw_amount = obj.get('amount_received')
        if type(raw_amount) is not int or raw_amount < 0:
            raise WebhookSignatureError('payment_intent.succeeded missing valid integer amount_received')
        amount_minor: int | None = raw_amount
        payment_intent_id = str(obj.get('id') or '').strip() or None
    elif event_type == 'charge.refunded':
        charge_id = str(obj.get('id') or '').strip() or None
        payment_intent_id = str(obj.get('payment_intent') or '').strip() or None
        raw_amount = obj.get('amount')
        amount_minor = raw_amount if type(raw_amount) is int and raw_amount >= 0 else None
        raw_refunded = obj.get('amount_refunded')
        if type(raw_refunded) is not int or raw_refunded < 0:
            raise WebhookSignatureError('charge.refunded missing valid integer amount_refunded')
        amount_refunded_minor = raw_refunded
        raw_full = obj.get('refunded')
        refunded_full = raw_full if isinstance(raw_full, bool) else None
    elif event_type == 'charge.dispute.created':
        dispute_id = str(obj.get('id') or '').strip() or None
        if not dispute_id or not _SAFE_STRIPE_ID_RE.fullmatch(dispute_id):
            raise WebhookSignatureError('charge.dispute.created missing valid dispute id')
        charge_id = str(obj.get('charge') or '').strip() or None
        payment_intent_id = str(obj.get('payment_intent') or '').strip() or None
        raw_amount = obj.get('amount')
        if type(raw_amount) is not int or raw_amount <= 0:
            raise WebhookSignatureError('charge.dispute.created missing valid positive integer amount')
        amount_minor = raw_amount
        raw_reason = str(obj.get('reason') or '').strip().lower()
        dispute_reason = raw_reason if _SAFE_CODE_RE.fullmatch(raw_reason) else 'unknown'
    else:
        raw_amount = obj.get('amount_received')
        if raw_amount is None:
            raw_amount = obj.get('amount')
        amount_minor = raw_amount if type(raw_amount) is int and raw_amount >= 0 else None
        if event_type.startswith('payment_intent.'):
            payment_intent_id = str(obj.get('id') or '').strip() or None
            last_err = obj.get('last_payment_error')
            if isinstance(last_err, dict):
                raw_code = str(last_err.get('code') or '').strip().lower()
                if _SAFE_CODE_RE.fullmatch(raw_code):
                    last_payment_error_code = raw_code
        else:
            payment_intent_id = str(obj.get('payment_intent') or obj.get('id') or '').strip() or None

    raw_currency = obj.get('currency')
    currency = raw_currency.strip().upper() if isinstance(raw_currency, str) and raw_currency.strip() else None
    if currency is not None and not _CURRENCY_RE.fullmatch(currency):
        raise WebhookSignatureError('Stripe webhook contains invalid currency code')
    if event_type in ('payment_intent.succeeded', 'charge.refunded', 'charge.dispute.created') and currency is None:
        raise WebhookSignatureError(f'{event_type} missing currency')

    # Extract only allowlisted non-PII fields so raw billing/card data never propagates.
    event = StripeWebhookEvent(
        event_id=event_id,
        event_type=event_type,
        legal_entity=entity,  # type: ignore[arg-type]
        payment_intent_id=payment_intent_id,
        status=str(obj.get('status') or '').strip() or None,
        amount_minor=amount_minor,
        currency=currency,
        order_id=str(metadata.get('order_id') or '').strip() or None,
        client_request_id=str(metadata.get('client_request_id') or '').strip() or None,
        offer_id=str(metadata.get('offer_id') or '').strip() or None,
        supplier_id=str(metadata.get('supplier_id') or '').strip() or None,
        charge_id=charge_id,
        dispute_id=dispute_id,
        dispute_reason=dispute_reason,
        amount_refunded_minor=amount_refunded_minor,
        refunded_full=refunded_full,
        last_payment_error_code=last_payment_error_code,
    )
    assert_no_sensitive_data(
        {
            'event_id': event.event_id,
            'order_id': event.order_id,
            'client_request_id': event.client_request_id,
            'offer_id': event.offer_id,
            'supplier_id': event.supplier_id,
            'charge_id': event.charge_id,
            'dispute_id': event.dispute_id,
            'dispute_reason': event.dispute_reason,
            'last_payment_error_code': event.last_payment_error_code,
        },
        context='stripe_webhook.metadata',
    )
    return event


class StripeCheckoutClient:
    """Stripe PaymentIntent + Apple Pay checkout client for HK and US_NM entities."""

    def __init__(
        self,
        *,
        env: Mapping[str, str] | None = None,
        http_client: httpx.Client | None = None,
        api_base: str = DEFAULT_STRIPE_API_BASE,
        timeout_seconds: float = 10.0,
    ) -> None:
        self._env = os.environ if env is None else env
        self._http_client = http_client
        self._api_base = _validate_https_api_base(api_base)
        self._timeout = timeout_seconds

    def _secret_key(self, legal_entity: StripeEntity) -> str:
        key_env, _ = stripe_env_names(legal_entity)
        key = (self._env.get(key_env) or '').strip()
        if not key:
            raise PaymentNotConfiguredError(f'missing Stripe secret key: {key_env}')
        return key

    def build_payment_intent_payload(
        self,
        *,
        legal_entity: LegalEntity,
        amount_minor: int,
        currency: str,
        order_id: str,
        client_request_id: str,
        product_type: str,
        supplier_id: str,
        offer_id: str | None = None,
        bundle_category: str | None = None,
        is_forward_principal: bool = False,
        payment_method_types: Sequence[StripePaymentMethod] = ('card', 'apple_pay'),
        payment_channel: str | None = 'stripe',
    ) -> dict[str, Any]:
        assert_not_apple_iap(payment_channel)
        entity = assert_stripe_entity_policy(
            legal_entity,
            product_type=product_type,
            bundle_category=bundle_category,
            is_forward_principal=is_forward_principal,
        )
        if type(amount_minor) is not int or amount_minor <= 0:
            raise ValueError('amount_minor must be a positive integer')
        curr = validate_currency(currency)
        # Validate ISO-4217 minor-unit exponent (0 for JPY/KRW/VND, 3 for BHD/KWD/OMR, 2 otherwise);
        # amount_minor is ALREADY in ISO-4217 minor units and must never be multiplied by 100 here.
        _ = currency_exponent(curr)
        methods = tuple(payment_method_types)
        if not methods or any(m not in _ALLOWED_METHODS for m in methods):
            raise ValueError('payment_method_types must be a non-empty subset of (card, apple_pay)')
        metadata: dict[str, str] = {
            'order_id': order_id,
            'client_request_id': client_request_id,
            'legal_entity': entity,
            'product_type': product_type,
            'supplier_id': supplier_id,
        }
        if offer_id:
            metadata['offer_id'] = offer_id
        assert_no_sensitive_data(metadata, context='stripe_checkout.metadata')
        descriptor = f'G2C {entity}'
        return {
            'amount': amount_minor,
            'currency': curr.lower(),
            'description': f'{descriptor} order {order_id}',
            'statement_descriptor_suffix': descriptor[:22],
            'payment_method_types': list(methods),
            'metadata': metadata,
        }

    def create_payment_intent(
        self,
        *,
        legal_entity: LegalEntity,
        amount_minor: int,
        currency: str,
        order_id: str,
        client_request_id: str,
        product_type: str,
        supplier_id: str,
        offer_id: str | None = None,
        bundle_category: str | None = None,
        is_forward_principal: bool = False,
        payment_method_types: Sequence[StripePaymentMethod] = ('card', 'apple_pay'),
        payment_channel: str | None = 'stripe',
    ) -> StripePaymentIntentResult:
        payload = self.build_payment_intent_payload(
            legal_entity=legal_entity,
            amount_minor=amount_minor,
            currency=currency,
            order_id=order_id,
            client_request_id=client_request_id,
            product_type=product_type,
            supplier_id=supplier_id,
            offer_id=offer_id,
            bundle_category=bundle_category,
            is_forward_principal=is_forward_principal,
            payment_method_types=payment_method_types,
            payment_channel=payment_channel,
        )
        entity: StripeEntity = payload['metadata']['legal_entity']
        secret_key = self._secret_key(entity)

        form_data: list[tuple[str, str]] = [
            ('amount', str(payload['amount'])),
            ('currency', payload['currency']),
            ('description', payload['description']),
            ('statement_descriptor_suffix', payload['statement_descriptor_suffix']),
            # Stripe Card rails include Apple Pay wallets natively; keep explicit intent in contract.
            ('payment_method_types[]', 'card'),
        ]
        for k, v in payload['metadata'].items():
            form_data.append((f'metadata[{k}]', v))

        headers = {
            'Authorization': f'Bearer {secret_key}',
            'Content-Type': 'application/x-www-form-urlencoded',
            'Idempotency-Key': f'pi:{client_request_id}',
        }
        encoded_body = urlencode(form_data).encode('utf-8')
        url = f'{self._api_base}/v1/payment_intents'
        if self._http_client is not None:
            resp = self._http_client.post(url, content=encoded_body, headers=headers, timeout=self._timeout)
        else:
            with httpx.Client() as client:
                resp = client.post(url, content=encoded_body, headers=headers, timeout=self._timeout)
        if resp.status_code >= 400:
            raise RuntimeError(f'stripe PaymentIntent creation failed (HTTP {resp.status_code})')
        body = resp.json()
        pi_id = str(body.get('id') or '').strip()
        client_secret = str(body.get('client_secret') or '').strip()
        if not pi_id or not client_secret:
            raise RuntimeError('stripe response missing id or client_secret')
        return StripePaymentIntentResult(
            payment_intent_id=pi_id,
            client_secret=client_secret,
            status=str(body.get('status') or 'requires_payment_method'),
            legal_entity=entity,
            amount_minor=amount_minor,
            currency=validate_currency(currency),
            payment_method_types=tuple(payment_method_types),
            merchant_descriptor=payload['statement_descriptor_suffix'],
        )

    def retrieve_payment_intent(
        self,
        *,
        legal_entity: LegalEntity,
        payment_intent_id: str,
        expected_amount_minor: int | None = None,
        expected_currency: str | None = None,
        expected_order_id: str | None = None,
        payment_channel: str | None = 'stripe',
    ) -> StripePaymentIntentResult:
        """Retrieve an existing Stripe PaymentIntent so idempotent PAYMENT_PENDING replays resume without double-charging."""
        assert_not_apple_iap(payment_channel)
        if legal_entity not in ('HK', 'US_NM'):
            raise PaymentPolicyError(f'Stripe PaymentIntent retrieval is forbidden for legal_entity={legal_entity!r}')
        entity: StripeEntity = legal_entity
        if not isinstance(payment_intent_id, str) or not _SAFE_STRIPE_ID_RE.fullmatch(payment_intent_id.strip()):
            raise ValueError('payment_intent_id must be a valid Stripe PaymentIntent identifier')
        clean_pi = payment_intent_id.strip()
        secret_key = self._secret_key(entity)
        headers = {'Authorization': f'Bearer {secret_key}'}
        url = f'{self._api_base}/v1/payment_intents/{quote(clean_pi, safe="")}'
        try:
            if self._http_client is not None:
                resp = self._http_client.get(url, headers=headers, timeout=self._timeout)
            else:
                with httpx.Client() as client:
                    resp = client.get(url, headers=headers, timeout=self._timeout)
        except httpx.HTTPError as exc:
            raise RuntimeError('stripe PaymentIntent retrieval network error') from exc
        if resp.status_code >= 400:
            raise RuntimeError(f'stripe PaymentIntent retrieval failed (HTTP {resp.status_code})')
        try:
            body = resp.json()
        except ValueError as exc:
            raise RuntimeError('stripe PaymentIntent retrieval returned malformed JSON') from exc
        if not isinstance(body, Mapping):
            raise RuntimeError('stripe PaymentIntent retrieval response must be a JSON object')
        returned_id = str(body.get('id') or '').strip()
        if returned_id != clean_pi:
            raise RuntimeError('stripe PaymentIntent retrieval id mismatch')
        status = str(body.get('status') or '').strip()
        if not status:
            raise RuntimeError('stripe PaymentIntent retrieval missing status')
        raw_amount = body.get('amount')
        if type(raw_amount) is not int or raw_amount <= 0:
            raise RuntimeError('stripe PaymentIntent retrieval missing valid amount')
        if expected_amount_minor is not None and raw_amount != expected_amount_minor:
            raise RuntimeError('stripe PaymentIntent retrieval amount mismatch')
        raw_currency = str(body.get('currency') or '').strip()
        if not raw_currency:
            raise RuntimeError('stripe PaymentIntent retrieval missing currency')
        curr = validate_currency(raw_currency)
        if expected_currency is not None and curr != validate_currency(expected_currency):
            raise RuntimeError('stripe PaymentIntent retrieval currency mismatch')
        metadata = body.get('metadata') if isinstance(body.get('metadata'), Mapping) else {}
        returned_order_id = str(metadata.get('order_id') or '').strip()
        if expected_order_id and returned_order_id and returned_order_id != expected_order_id:
            raise RuntimeError('stripe PaymentIntent retrieval order_id mismatch')
        client_secret = str(body.get('client_secret') or '').strip()
        if status in ('requires_payment_method', 'requires_confirmation', 'requires_action') and not client_secret:
            raise RuntimeError('stripe PaymentIntent retrieval missing client_secret for payable intent')
        descriptor = str(body.get('statement_descriptor_suffix') or f'G2C {entity}')[:22]
        return StripePaymentIntentResult(
            payment_intent_id=returned_id,
            client_secret=client_secret,
            status=status,
            legal_entity=entity,
            amount_minor=raw_amount,
            currency=curr,
            payment_method_types=('card', 'apple_pay'),
            merchant_descriptor=descriptor,
        )

    def create_refund(
        self,
        *,
        legal_entity: LegalEntity,
        payment_intent_id: str,
        amount_minor: int,
        currency: str,
        order_id: str,
        idempotency_key: str,
        reason: str | None = None,
        metadata: Mapping[str, str] | None = None,
        payment_channel: str | None = 'stripe',
    ) -> StripeRefundResult:
        """Issue a real Stripe POST /v1/refunds call with Idempotency-Key and fail-closed validation."""
        assert_not_apple_iap(payment_channel)
        if legal_entity not in ('HK', 'US_NM'):
            raise PaymentPolicyError(f'Stripe refund is forbidden for legal_entity={legal_entity!r}')
        entity: StripeEntity = legal_entity
        if not isinstance(payment_intent_id, str) or not _SAFE_STRIPE_ID_RE.fullmatch(payment_intent_id.strip()):
            raise ValueError('payment_intent_id must be a valid Stripe PaymentIntent identifier')
        clean_pi = payment_intent_id.strip()
        if type(amount_minor) is not int or amount_minor <= 0:
            raise ValueError('amount_minor must be a positive integer')
        clean_currency = validate_currency(currency)
        _ = currency_exponent(clean_currency)
        if not isinstance(order_id, str) or not order_id.strip():
            raise ValueError('order_id is required')
        clean_order_id = order_id.strip()
        if not isinstance(idempotency_key, str) or not idempotency_key.strip() or len(idempotency_key.strip()) > 255:
            raise ValueError('idempotency_key must be a non-empty string (<= 255 chars)')
        clean_idem = idempotency_key.strip()

        meta: dict[str, str] = {
            'order_id': clean_order_id,
            'legal_entity': entity,
        }
        if metadata:
            for k, v in metadata.items():
                if not isinstance(k, str) or not k.strip() or not isinstance(v, str):
                    raise ValueError('refund metadata keys and values must be strings')
                meta[k.strip()] = v.strip()
        assert_no_sensitive_data(meta, context='stripe_refund.metadata')
        if reason is not None:
            assert_no_sensitive_data(reason, context='stripe_refund.reason')

        secret_key = self._secret_key(entity)

        form_data: list[tuple[str, str]] = [
            ('payment_intent', clean_pi),
            ('amount', str(amount_minor)),
        ]
        if reason is not None and reason.strip() in _ALLOWED_STRIPE_REFUND_REASONS:
            form_data.append(('reason', reason.strip()))
        for k, v in meta.items():
            form_data.append((f'metadata[{k}]', v))

        headers = {
            'Authorization': f'Bearer {secret_key}',
            'Content-Type': 'application/x-www-form-urlencoded',
            'Idempotency-Key': clean_idem,
        }
        encoded_body = urlencode(form_data).encode('utf-8')
        url = f'{self._api_base}/v1/refunds'
        try:
            if self._http_client is not None:
                resp = self._http_client.post(url, content=encoded_body, headers=headers, timeout=self._timeout)
            else:
                with httpx.Client() as client:
                    resp = client.post(url, content=encoded_body, headers=headers, timeout=self._timeout)
        except httpx.HTTPError as exc:
            raise StripeRefundError('stripe refund network/timeout error; reconcile required', ambiguous=True) from exc

        if resp.status_code >= 500:
            raise StripeRefundError(
                f'stripe refund upstream error (HTTP {resp.status_code}); reconcile required',
                ambiguous=True,
            )
        if resp.status_code >= 400:
            raise StripeRefundError(f'stripe refund creation failed (HTTP {resp.status_code})', ambiguous=False)
        try:
            body = resp.json()
        except ValueError as exc:
            raise StripeRefundError('stripe refund response is not valid JSON', ambiguous=True) from exc
        if not isinstance(body, dict):
            raise StripeRefundError('stripe refund response must be a JSON object', ambiguous=True)

        refund_id = str(body.get('id') or '').strip()
        if not refund_id or not _SAFE_STRIPE_ID_RE.fullmatch(refund_id):
            raise StripeRefundError('stripe refund response missing valid id', ambiguous=True)
        status = str(body.get('status') or '').strip().lower()
        if status not in _ALLOWED_STRIPE_REFUND_STATUSES:
            raise StripeRefundError(f'stripe refund response has invalid status: {status!r}', ambiguous=True)

        resp_pi = str(body.get('payment_intent') or '').strip()
        if resp_pi and resp_pi != clean_pi:
            raise StripeRefundError('stripe refund response payment_intent mismatch', ambiguous=True)
        resp_amount = body.get('amount')
        if resp_amount is None or type(resp_amount) is not int or resp_amount != amount_minor:
            raise StripeRefundError('stripe refund response missing or mismatched amount', ambiguous=True)
        resp_currency_raw = body.get('currency')
        if resp_currency_raw is None or not str(resp_currency_raw).strip():
            raise StripeRefundError('stripe refund response missing currency', ambiguous=True)
        try:
            resp_currency = validate_currency(str(resp_currency_raw))
        except ValueError as exc:
            raise StripeRefundError('stripe refund response invalid currency', ambiguous=True) from exc
        if resp_currency != clean_currency:
            raise StripeRefundError('stripe refund response currency mismatch', ambiguous=True)

        return StripeRefundResult(
            refund_id=refund_id,
            payment_intent_id=clean_pi,
            status=status,
            amount_minor=amount_minor,
            currency=clean_currency,
            legal_entity=entity,
            idempotency_key=clean_idem,
        )
