"""ADR-0006 (2026-12-28 revision) Non-Renewing Trip Pass catalog & cross-platform entitlement store.

Apple compliance & accounting boundaries (strictly enforced):
  - Apple 3.1.1: In-app digital Trip Passes MUST be purchased via Apple StoreKit 2 IAP (`source_channel='apple_iap'`,
    `legal_entity='CN_GZ'`, `ledger_domain='apple_iap_digital'`). iOS in-app surfaces NEVER steer users to web checkout.
  - Apple 3.1.3(b): Web-acquired Trip Passes (`source_channel='web_checkout'`, `legal_entity='HK'|'US_NM'`,
    `ledger_domain='web_digital_pass'`) sync read-only to the same traveler's signed-in account.
  - Memory retention (ADR-0006): Expiry or revocation NEVER deletes user memories or Travel Wallet after-sales records.
  - P0 emergency assistance remains 100% free across all tiers including Free.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import json
import os
import re
import threading
from typing import Any, Callable, Iterator, Literal, Mapping, Protocol, Sequence

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils as asym_utils

from .orders.pii_guard import assert_no_sensitive_data, generate_safe_opaque_id
from .registry import LegalEntity
from .sku_catalog import (
    DEFAULT_PRODUCT_CATALOG,
    DEFAULT_TRIP_PASS_SPECS,
    ProductCatalogRegistry,
    TripPassSpec,
)

PassBillingKind = Literal['non_renewing', 'auto_renewable_yearly']
PassSourceChannel = Literal['apple_iap', 'web_checkout']
PassLedgerDomain = Literal['apple_iap_digital', 'web_digital_pass']
EntitlementStatus = Literal['active', 'expired', 'revoked']

ENV_APPLE_IAP_ROOT_CERT_PEM = 'CJ_APPLE_IAP_ROOT_CERT_PEM'
ENV_APPLE_IAP_BUNDLE_ID = 'CJ_APPLE_IAP_BUNDLE_ID'
ENV_APPLE_IAP_ALLOWED_ENVS = 'CJ_APPLE_IAP_ALLOWED_ENVS'
DEFAULT_APPLE_BUNDLE_ID = 'space.go2china.app'
ALLOWED_APPLE_ENVIRONMENTS: frozenset[str] = frozenset(('Production', 'Sandbox'))
APPLE_STOREKIT_LEAF_OID = '1.2.840.113635.100.6.11.1'
_ALLOWED_CERT_SIG_HASHES = (hashes.SHA256, hashes.SHA384, hashes.SHA512)

IOS_IN_APP_STEERING_TERMS: tuple[str, ...] = (
    'go2china.space/checkout',
    'go2china.space/start',
    'buy on web',
    'cheaper on web',
    'avoid apple',
    'bypass iap',
    '网页购买更便宜',
    '去官网买会员',
)


class TripPassComplianceError(ValueError):
    """Raised when a Trip Pass operation violates Apple 3.1.1 / 3.1.3(b)/(e) or ADR-0006 rules."""


class AppleIapVerifierNotConfiguredError(RuntimeError):
    """Raised fail-closed when Apple StoreKit 2 JWS root cert / verifier is not configured."""


class AppleIapVerificationError(ValueError):
    """Raised when a StoreKit 2 signedTransactionInfo JWS fails x5c or claim verification."""


@dataclass(frozen=True)
class VerifiedAppleTransaction:
    transaction_id: str
    original_transaction_id: str
    product_id: str
    bundle_id: str
    environment: str
    purchase_date: datetime
    expires_date: datetime | None
    revocation_date: datetime | None


class AppleTransactionJwsVerifier(Protocol):
    def verify_signed_transaction(
        self,
        signed_transaction_info: str,
        *,
        now: datetime | None = None,
    ) -> VerifiedAppleTransaction: ...


def _b64url_decode(segment: str) -> bytes:
    padded = segment + '=' * (-len(segment) % 4)
    return base64.urlsafe_b64decode(padded.encode('ascii'))


def _jws_raw_ecdsa_to_der(raw_sig: bytes) -> bytes:
    if len(raw_sig) != 64:
        raise AppleIapVerificationError('ES256 JWS signature must be exactly 64 bytes')
    r = int.from_bytes(raw_sig[:32], 'big')
    s = int.from_bytes(raw_sig[32:], 'big')
    return asym_utils.encode_dss_signature(r, s)


class X5cAppleStoreKitJwsVerifier:
    """Cryptographic StoreKit 2 `signedTransactionInfo` JWS verifier validating ES256 + RFC 5280 x5c chain."""

    def __init__(
        self,
        *,
        trusted_root_certs_pem: Sequence[bytes | str],
        expected_bundle_id: str = DEFAULT_APPLE_BUNDLE_ID,
        allowed_environments: Sequence[str] = ('Production', 'Sandbox'),
        required_leaf_oid: str | None = APPLE_STOREKIT_LEAF_OID,
        allowed_product_ids: Sequence[str] | frozenset[str] | None = None,
    ) -> None:
        if not trusted_root_certs_pem:
            raise AppleIapVerifierNotConfiguredError('at least one trusted Apple Root CA cert is required')
        roots: list[x509.Certificate] = []
        for raw in trusted_root_certs_pem:
            pem_bytes = raw.encode('utf-8') if isinstance(raw, str) else raw
            roots.append(x509.load_pem_x509_certificate(pem_bytes))
        self._roots = tuple(roots)
        self._expected_bundle_id = expected_bundle_id.strip()
        envs = {e.strip() for e in allowed_environments if e.strip() in ALLOWED_APPLE_ENVIRONMENTS}
        if not envs:
            raise ValueError('allowed_environments must include Production and/or Sandbox')
        self._allowed_environments = frozenset(envs)
        self._required_leaf_oid = (
            x509.ObjectIdentifier(required_leaf_oid.strip())
            if required_leaf_oid is not None and required_leaf_oid.strip()
            else None
        )
        self._allowed_product_ids = (
            frozenset(p.strip() for p in allowed_product_ids if p.strip())
            if allowed_product_ids is not None
            else None
        )

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str] | None = None,
        *,
        allowed_product_ids: Sequence[str] | frozenset[str] | None = None,
        catalog: ProductCatalogRegistry | None = None,
    ) -> 'X5cAppleStoreKitJwsVerifier | None':
        source = os.environ if env is None else env
        raw_pem = (source.get(ENV_APPLE_IAP_ROOT_CERT_PEM) or '').strip()
        if not raw_pem:
            return None
        bundle_id = (source.get(ENV_APPLE_IAP_BUNDLE_ID) or DEFAULT_APPLE_BUNDLE_ID).strip()
        raw_envs = (source.get(ENV_APPLE_IAP_ALLOWED_ENVS) or 'Production').split(',')
        resolved_allowed = allowed_product_ids
        if resolved_allowed is None:
            active_catalog = catalog if catalog is not None else ProductCatalogRegistry.from_env(source)
            resolved_allowed = active_catalog.trip_pass_product_ids
        normalized_pem = raw_pem.replace('\\n', '\n')
        pem_blocks = re.findall(
            r'-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----',
            normalized_pem,
            flags=re.DOTALL,
        )
        trusted_pems = pem_blocks if pem_blocks else [normalized_pem]
        return cls(
            trusted_root_certs_pem=trusted_pems,
            expected_bundle_id=bundle_id,
            allowed_environments=[e.strip() for e in raw_envs if e.strip()],
            required_leaf_oid=APPLE_STOREKIT_LEAF_OID,
            allowed_product_ids=resolved_allowed,
        )

    @staticmethod
    def _assert_ca_constraints(cert: x509.Certificate, *, intermediate_certs_below: int) -> None:
        try:
            bc = cert.extensions.get_extension_for_class(x509.BasicConstraints).value
        except x509.ExtensionNotFound as exc:
            raise AppleIapVerificationError('x5c CA certificate missing BasicConstraints') from exc
        if not bc.ca:
            raise AppleIapVerificationError('x5c issuer certificate is not a CA (BasicConstraints.ca=False)')
        if bc.path_length is not None and intermediate_certs_below > bc.path_length:
            raise AppleIapVerificationError('x5c certificate chain exceeds BasicConstraints path_length')
        try:
            ku = cert.extensions.get_extension_for_class(x509.KeyUsage).value
        except x509.ExtensionNotFound as exc:
            raise AppleIapVerificationError('x5c CA certificate missing KeyUsage') from exc
        if not ku.key_cert_sign:
            raise AppleIapVerificationError('x5c CA certificate missing KeyUsage.key_cert_sign')

    def _assert_leaf_constraints(self, leaf: x509.Certificate) -> ec.EllipticCurvePublicKey:
        try:
            bc = leaf.extensions.get_extension_for_class(x509.BasicConstraints).value
        except x509.ExtensionNotFound:
            bc = None
        if bc is not None and bc.ca:
            raise AppleIapVerificationError('x5c leaf certificate must not have BasicConstraints.ca=True')
        try:
            ku = leaf.extensions.get_extension_for_class(x509.KeyUsage).value
        except x509.ExtensionNotFound:
            ku = None
        if ku is not None and not ku.digital_signature:
            raise AppleIapVerificationError('x5c leaf KeyUsage must permit digital_signature')
        if self._required_leaf_oid is not None:
            try:
                leaf.extensions.get_extension_for_oid(self._required_leaf_oid)
            except x509.ExtensionNotFound as exc:
                raise AppleIapVerificationError('x5c leaf certificate missing required Apple StoreKit OID') from exc
        leaf_pub = leaf.public_key()
        if not isinstance(leaf_pub, ec.EllipticCurvePublicKey) or not isinstance(leaf_pub.curve, ec.SECP256R1):
            raise AppleIapVerificationError('x5c leaf certificate must use ECDSA P-256 (SECP256R1)')
        return leaf_pub

    def _verify_cert_signature(self, child: x509.Certificate, issuer: x509.Certificate) -> None:
        if child.issuer != issuer.subject:
            raise AppleIapVerificationError('x5c certificate issuer DN does not match parent subject DN')
        pub = issuer.public_key()
        if not isinstance(pub, ec.EllipticCurvePublicKey):
            raise AppleIapVerificationError('Apple x5c issuer must use ECDSA public key')
        hash_alg = child.signature_hash_algorithm
        if not isinstance(hash_alg, _ALLOWED_CERT_SIG_HASHES):
            raise AppleIapVerificationError('x5c certificate uses disallowed signature hash algorithm')
        try:
            pub.verify(child.signature, child.tbs_certificate_bytes, ec.ECDSA(hash_alg))
        except InvalidSignature as exc:
            raise AppleIapVerificationError('x5c certificate chain signature invalid') from exc

    def verify_signed_transaction(
        self,
        signed_transaction_info: str,
        *,
        now: datetime | None = None,
    ) -> VerifiedAppleTransaction:
        clean = (signed_transaction_info or '').strip()
        parts = clean.split('.')
        if len(parts) != 3:
            raise AppleIapVerificationError('malformed compact JWS')
        hdr_b64, pay_b64, sig_b64 = parts
        try:
            header = json.loads(_b64url_decode(hdr_b64).decode('utf-8'))
            payload = json.loads(_b64url_decode(pay_b64).decode('utf-8'))
            raw_sig = _b64url_decode(sig_b64)
        except (ValueError, UnicodeDecodeError) as exc:
            raise AppleIapVerificationError('unreadable JWS encoding') from exc

        if not isinstance(header, dict) or not isinstance(payload, dict):
            raise AppleIapVerificationError('JWS header and payload must be JSON objects')
        if 'crit' in header:
            raise AppleIapVerificationError('unsupported JWS crit header')
        if header.get('alg') != 'ES256':
            raise AppleIapVerificationError('JWS alg must be ES256')

        x5c_list = header.get('x5c')
        if not isinstance(x5c_list, list) or not (2 <= len(x5c_list) <= 5):
            raise AppleIapVerificationError('JWS x5c certificate chain missing or invalid length')

        certs: list[x509.Certificate] = []
        for idx, b64_der in enumerate(x5c_list):
            if not isinstance(b64_der, str) or not b64_der.strip():
                raise AppleIapVerificationError(f'x5c[{idx}] must be base64 DER string')
            try:
                certs.append(x509.load_der_x509_certificate(base64.b64decode(b64_der, validate=True)))
            except ValueError as exc:
                raise AppleIapVerificationError(f'x5c[{idx}] invalid X.509 certificate') from exc

        check_time = _utc_now() if now is None else _require_aware_utc(now, 'now')
        for cert in certs:
            if check_time < cert.not_valid_before_utc or check_time > cert.not_valid_after_utc:
                raise AppleIapVerificationError('x5c certificate expired or not yet valid')

        # Enforce RFC 5280 end-entity constraints on leaf & CA/pathLen/KeyUsage constraints on every issuer.
        leaf_pub = self._assert_leaf_constraints(certs[0])
        for k in range(1, len(certs)):
            self._assert_ca_constraints(certs[k], intermediate_certs_below=k - 1)
        for i in range(len(certs) - 1):
            self._verify_cert_signature(certs[i], certs[i + 1])

        top = certs[-1]
        root_verified = False
        for root in self._roots:
            if check_time < root.not_valid_before_utc or check_time > root.not_valid_after_utc:
                continue
            if top.fingerprint(hashes.SHA256()) == root.fingerprint(hashes.SHA256()):
                try:
                    self._assert_ca_constraints(root, intermediate_certs_below=len(certs) - 2)
                except AppleIapVerificationError:
                    continue
                if top.subject == root.subject:
                    root_verified = True
                    break
                continue
            try:
                self._assert_ca_constraints(root, intermediate_certs_below=len(certs) - 1)
                self._verify_cert_signature(top, root)
                root_verified = True
                break
            except AppleIapVerificationError:
                continue
        if not root_verified:
            raise AppleIapVerificationError('x5c chain does not terminate at a trusted Apple Root CA')

        der_sig = _jws_raw_ecdsa_to_der(raw_sig)
        signing_input = f'{hdr_b64}.{pay_b64}'.encode('ascii')
        try:
            leaf_pub.verify(der_sig, signing_input, ec.ECDSA(hashes.SHA256()))
        except InvalidSignature as exc:
            raise AppleIapVerificationError('JWS ES256 signature verification failed') from exc

        bundle_id = str(payload.get('bundleId') or '').strip()
        if bundle_id != self._expected_bundle_id:
            raise AppleIapVerificationError('JWS bundleId mismatch')
        environment = str(payload.get('environment') or '').strip()
        if environment not in self._allowed_environments:
            raise AppleIapVerificationError(f'JWS environment not permitted: {environment!r}')
        product_id = str(payload.get('productId') or '').strip()
        valid_products = (
            self._allowed_product_ids
            if self._allowed_product_ids is not None
            else TRIP_PASS_BY_APPLE_PRODUCT_ID
        )
        if product_id not in valid_products:
            raise AppleIapVerificationError(f'unknown Apple productId in JWS: {product_id!r}')
        tx_id = str(payload.get('transactionId') or '').strip()
        orig_tx_id = str(payload.get('originalTransactionId') or tx_id).strip()
        if not _APPLE_NUMERIC_TX_RE.fullmatch(tx_id) or not _APPLE_NUMERIC_TX_RE.fullmatch(orig_tx_id):
            raise AppleIapVerificationError('invalid transactionId in JWS')

        raw_purchase_ms = payload.get('purchaseDate')
        if type(raw_purchase_ms) is not int or raw_purchase_ms <= 0:
            raise AppleIapVerificationError('missing or invalid purchaseDate in JWS')
        purchase_dt = datetime.fromtimestamp(raw_purchase_ms / 1000.0, tz=timezone.utc)

        expires_dt: datetime | None = None
        raw_exp_ms = payload.get('expiresDate')
        if raw_exp_ms is not None:
            if type(raw_exp_ms) is not int or raw_exp_ms <= raw_purchase_ms:
                raise AppleIapVerificationError('invalid expiresDate in JWS')
            expires_dt = datetime.fromtimestamp(raw_exp_ms / 1000.0, tz=timezone.utc)

        revocation_dt: datetime | None = None
        raw_rev_ms = payload.get('revocationDate')
        if raw_rev_ms is not None:
            if type(raw_rev_ms) is not int or raw_rev_ms <= 0:
                raise AppleIapVerificationError('invalid revocationDate in JWS')
            revocation_dt = datetime.fromtimestamp(raw_rev_ms / 1000.0, tz=timezone.utc)

        return VerifiedAppleTransaction(
            transaction_id=tx_id,
            original_transaction_id=orig_tx_id,
            product_id=product_id,
            bundle_id=bundle_id,
            environment=environment,
            purchase_date=purchase_dt,
            expires_date=expires_dt,
            revocation_date=revocation_dt,
        )


@dataclass(frozen=True)
class TripPassSku:
    sku_id: str
    apple_product_id: str
    name_en: str
    name_zh: str
    price_usd_minor: int
    duration_days: int
    billing_kind: PassBillingKind
    seat_count: int
    tier_rank: int
    highlighted: bool
    esim_coupon_minor: int
    transfer_coupon_minor: int
    esim_coupon_count: int
    concierge_credits: int
    includes_24_7_human: bool
    includes_expense_export: bool
    voice_minutes_included: int = 0

    @property
    def price_display_usd(self) -> str:
        return f'${self.price_usd_minor / 100:.2f}'

    def to_public_dict(self) -> dict[str, Any]:
        return {
            'sku_id': self.sku_id,
            'apple_product_id': self.apple_product_id,
            'name_en': self.name_en,
            'name_zh': self.name_zh,
            'price_usd_minor': self.price_usd_minor,
            'price_display_usd': self.price_display_usd,
            'currency': 'USD',
            'duration_days': self.duration_days,
            'billing_kind': self.billing_kind,
            'auto_renews': self.billing_kind == 'auto_renewable_yearly',
            'seat_count': self.seat_count,
            'highlighted': self.highlighted,
            'concierge_credits': self.concierge_credits,
            'voice_minutes_included': self.voice_minutes_included,
            'includes_24_7_human': self.includes_24_7_human,
            'includes_expense_export': self.includes_expense_export,
            'member_physical_service_coupons': {
                'ledger_domain': 'physical_service_promo',
                'apple_3_1_3_e_isolated': True,
                'esim_discount_usd_minor': self.esim_coupon_minor,
                'esim_coupon_count': self.esim_coupon_count,
                'transfer_discount_usd_minor': self.transfer_coupon_minor,
                'transfer_coupon_count': 1,
            },
        }


TRIP_PASS_CATALOG: tuple[TripPassSku, ...] = (
    TripPassSku(
        sku_id='pass_sprint_7d',
        apple_product_id='space.go2china.app.pass.sprint7d',
        name_en='7-Day Sprint Pass',
        name_zh='7天短途通行证',
        price_usd_minor=1199,
        duration_days=7,
        billing_kind='non_renewing',
        seat_count=1,
        tier_rank=10,
        highlighted=False,
        esim_coupon_minor=500,
        transfer_coupon_minor=800,
        esim_coupon_count=1,
        concierge_credits=1,
        includes_24_7_human=False,
        includes_expense_export=False,
        voice_minutes_included=30,
    ),
    TripPassSku(
        sku_id='pass_explorer_14d',
        apple_product_id='space.go2china.app.pass.explorer14d',
        name_en='14-Day Explorer Pass',
        name_zh='14天主力畅游证',
        price_usd_minor=1999,
        duration_days=14,
        billing_kind='non_renewing',
        seat_count=1,
        tier_rank=20,
        highlighted=True,
        esim_coupon_minor=500,
        transfer_coupon_minor=800,
        esim_coupon_count=1,
        concierge_credits=2,
        includes_24_7_human=False,
        includes_expense_export=True,
        voice_minutes_included=60,
    ),
    TripPassSku(
        sku_id='pass_explorer_30d',
        apple_product_id='space.go2china.app.pass.explorer30d',
        name_en='30-Day Explorer Pass',
        name_zh='30天深度畅游证',
        price_usd_minor=2999,
        duration_days=30,
        billing_kind='non_renewing',
        seat_count=1,
        tier_rank=30,
        highlighted=False,
        esim_coupon_minor=500,
        transfer_coupon_minor=800,
        esim_coupon_count=1,
        concierge_credits=3,
        includes_24_7_human=False,
        includes_expense_export=True,
        voice_minutes_included=120,
    ),
    TripPassSku(
        sku_id='pass_duo_14d',
        apple_product_id='space.go2china.app.pass.duo14d',
        name_en='Duo 14-Day Pass',
        name_zh='双人14天同行证',
        price_usd_minor=3499,
        duration_days=14,
        billing_kind='non_renewing',
        seat_count=2,
        tier_rank=35,
        highlighted=False,
        esim_coupon_minor=500,
        transfer_coupon_minor=800,
        esim_coupon_count=2,
        concierge_credits=3,
        includes_24_7_human=False,
        includes_expense_export=True,
        voice_minutes_included=120,
    ),
    TripPassSku(
        sku_id='pass_guardian_14d',
        apple_product_id='space.go2china.app.pass.guardian14d',
        name_en='Guardian VIP Pass',
        name_zh='14天尊享守护证',
        price_usd_minor=4999,
        duration_days=14,
        billing_kind='non_renewing',
        seat_count=1,
        tier_rank=40,
        highlighted=False,
        esim_coupon_minor=500,
        transfer_coupon_minor=800,
        esim_coupon_count=1,
        concierge_credits=5,
        includes_24_7_human=True,
        includes_expense_export=True,
        voice_minutes_included=200,
    ),
    TripPassSku(
        sku_id='pass_business_annual',
        apple_product_id='space.go2china.app.pass.business_annual',
        name_en='China Business Annual',
        name_zh='商旅年卡',
        price_usd_minor=5999,
        duration_days=365,
        billing_kind='auto_renewable_yearly',
        seat_count=1,
        tier_rank=50,
        highlighted=False,
        esim_coupon_minor=500,
        transfer_coupon_minor=800,
        esim_coupon_count=1,
        concierge_credits=8,
        includes_24_7_human=False,
        includes_expense_export=True,
        voice_minutes_included=200,
    ),
)

TRIP_PASS_BY_SKU_ID: Mapping[str, TripPassSku] = {sku.sku_id: sku for sku in TRIP_PASS_CATALOG}
TRIP_PASS_BY_APPLE_PRODUCT_ID: Mapping[str, TripPassSku] = {
    sku.apple_product_id: sku for sku in TRIP_PASS_CATALOG
}

_SAFE_TX_REF_RE = re.compile(r'^[A-Za-z0-9_.:-]{4,128}$')
_APPLE_NUMERIC_TX_RE = re.compile(r'^[0-9]{1,20}$', re.ASCII)


def lookup_trip_pass(
    identifier: str,
    *,
    catalog: ProductCatalogRegistry | None = None,
    env: Mapping[str, str] | None = None,
) -> TripPassSku | None:
    clean = (identifier or '').strip()
    active_catalog = catalog if catalog is not None else (
        ProductCatalogRegistry.from_env(env) if env is not None else DEFAULT_PRODUCT_CATALOG
    )
    spec = active_catalog.lookup_trip_pass(clean)
    if spec is not None:
        return TripPassSku(
            sku_id=spec.sku_id,
            apple_product_id=spec.apple_product_id,
            name_en=spec.name_en,
            name_zh=spec.name_zh,
            price_usd_minor=spec.price_usd_minor,
            duration_days=spec.duration_days,
            billing_kind=spec.billing_kind,
            seat_count=spec.seat_count,
            tier_rank=spec.tier_rank,
            highlighted=spec.highlighted,
            esim_coupon_minor=spec.esim_coupon_minor,
            transfer_coupon_minor=spec.transfer_coupon_minor,
            esim_coupon_count=spec.esim_coupon_count,
            concierge_credits=spec.concierge_credits,
            includes_24_7_human=spec.includes_24_7_human,
            includes_expense_export=spec.includes_expense_export,
            voice_minutes_included=spec.voice_minutes_included,
        )
    return TRIP_PASS_BY_SKU_ID.get(clean) or TRIP_PASS_BY_APPLE_PRODUCT_ID.get(clean)


def assert_no_ios_iap_steering(surface: str, text_or_url: str) -> None:
    """Enforce Apple 3.1.1: iOS in-app surfaces must never steer users to web checkout for digital Passes."""
    if surface.strip().lower() not in ('ios_native', 'ios', 'ios_app', 'storekit'):
        return
    lower = (text_or_url or '').strip().lower()
    for forbidden in IOS_IN_APP_STEERING_TERMS:
        if forbidden in lower:
            raise TripPassComplianceError(
                'Apple 3.1.1 violation: iOS in-app surface must not steer users away from IAP for digital Trip Passes'
            )


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _require_aware_utc(dt: datetime, label: str) -> datetime:
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f'{label} must be timezone-aware')
    return dt.astimezone(timezone.utc)


@dataclass(frozen=True)
class TripPassEntitlement:
    entitlement_id: str
    user_id: str
    sku_id: str
    apple_product_id: str
    source_channel: PassSourceChannel
    ledger_domain: PassLedgerDomain
    legal_entity: LegalEntity
    external_transaction_ref: str
    gross_amount_minor: int
    currency: str
    activated_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None
    revocation_reason: str | None = None
    companion_user_id: str | None = None

    def effective_status(self, now: datetime | None = None) -> EntitlementStatus:
        current = _utc_now() if now is None else _require_aware_utc(now, 'now')
        if self.revoked_at is not None:
            return 'revoked'
        if current >= self.expires_at:
            return 'expired'
        return 'active'

    def is_active(self, now: datetime | None = None) -> bool:
        return self.effective_status(now) == 'active'

    def to_public_dict(
        self,
        *,
        now: datetime | None = None,
        catalog: ProductCatalogRegistry | None = None,
    ) -> dict[str, Any]:
        sku = lookup_trip_pass(self.sku_id, catalog=catalog)
        status = self.effective_status(now)
        return {
            'entitlement_id': self.entitlement_id,
            'sku_id': self.sku_id,
            'apple_product_id': self.apple_product_id,
            'name_en': sku.name_en if sku is not None else self.sku_id,
            'name_zh': sku.name_zh if sku is not None else self.sku_id,
            'billing_kind': sku.billing_kind if sku is not None else 'non_renewing',
            'source_channel': self.source_channel,
            'ledger_domain': self.ledger_domain,
            'legal_entity': self.legal_entity,
            'status': status,
            'activated_at': self.activated_at.isoformat(),
            'expires_at': self.expires_at.isoformat(),
            'revoked_at': self.revoked_at.isoformat() if self.revoked_at else None,
            'seat_count': sku.seat_count if sku is not None else 1,
            'companion_bound': self.companion_user_id is not None,
            'memory_preserved': True,
            'p0_emergency_free': True,
            'wallet_orders_accessible': True,
        }


class InMemoryTripPassStore:
    """Thread-safe idempotent Trip Pass entitlement store keeping IAP and Web ledgers strictly separated."""

    is_persistent: bool = False

    def __init__(self, *, catalog: ProductCatalogRegistry | None = None) -> None:
        self._lock = threading.RLock()
        self._catalog = catalog if catalog is not None else DEFAULT_PRODUCT_CATALOG
        self._by_id: dict[str, TripPassEntitlement] = {}
        self._by_tx_key: dict[tuple[PassSourceChannel, str], str] = {}
        # RT-35: authoritative (environment, bundle_id, apple_transaction_id) -> revoked_at tombstone map
        self._apple_revocation_tombstones: dict[tuple[str, str, str], datetime] = {}
        self._apple_tx_owners: dict[tuple[str, str, str], str] = {}

    def record_apple_revocation_tombstone(
        self,
        *,
        apple_transaction_id: str,
        environment: str = 'Production',
        bundle_id: str = DEFAULT_APPLE_BUNDLE_ID,
        revoked_at: datetime | None = None,
        reason: str = 'apple_revocation',
    ) -> datetime:
        """Persist an irreversible RT-35 revocation tombstone (even before any purchase arrives)."""
        clean_tx = (apple_transaction_id or '').strip()
        if not clean_tx:
            raise ValueError('apple_transaction_id is required')
        stamp = _utc_now() if revoked_at is None else _require_aware_utc(revoked_at, 'revoked_at')
        tomb_key = (environment.strip() or 'Production', bundle_id.strip() or DEFAULT_APPLE_BUNDLE_ID, clean_tx)
        with self._lock:
            existing_stamp = self._apple_revocation_tombstones.get(tomb_key)
            if existing_stamp is None:
                self._apple_revocation_tombstones[tomb_key] = stamp
                existing_stamp = stamp
            existing_id = self._by_tx_key.get(('apple_iap', clean_tx))
            if existing_id is not None:
                existing = self._by_id[existing_id]
                if existing.revoked_at is None:
                    self._by_id[existing_id] = replace(
                        existing,
                        revoked_at=existing_stamp,
                        revocation_reason=(reason or 'apple_revocation')[:64],
                    )
            return existing_stamp

    def is_apple_transaction_revoked(
        self,
        *,
        apple_transaction_id: str,
        environment: str = 'Production',
        bundle_id: str = DEFAULT_APPLE_BUNDLE_ID,
    ) -> datetime | None:
        tomb_key = (environment.strip() or 'Production', bundle_id.strip() or DEFAULT_APPLE_BUNDLE_ID, apple_transaction_id.strip())
        with self._lock:
            return self._apple_revocation_tombstones.get(tomb_key)

    def activate_from_verified_apple_jws(
        self,
        *,
        user_id: str,
        verified_tx: VerifiedAppleTransaction,
        catalog: ProductCatalogRegistry | None = None,
    ) -> tuple[TripPassEntitlement, bool]:
        """Activate or update an Apple IAP Trip Pass exclusively from a server-verified StoreKit 2 JWS.

        Never accepts client-supplied expiry dates: non-renewing Passes always compute expires_at
        server-side from `purchase_date + sku.duration_days`; yearly subscriptions use verified
        JWS `expiresDate` bounded to [purchase_date + 1d, purchase_date + 370d].
        RT-35: If a prior revocation tombstone exists for (environment, bundle_id, transaction_id),
        the entitlement is strictly forced to revoked and NEVER activated!
        """
        active_catalog = catalog if catalog is not None else self._catalog
        sku = lookup_trip_pass(verified_tx.product_id, catalog=active_catalog)
        if sku is None:
            raise ValueError(f'unknown Trip Pass product: {verified_tx.product_id!r}')
        computed_expiry = verified_tx.purchase_date + timedelta(days=sku.duration_days)
        if sku.billing_kind == 'auto_renewable_yearly' and verified_tx.expires_date is not None:
            max_exp = verified_tx.purchase_date + timedelta(days=370)
            computed_expiry = min(max(verified_tx.expires_date, verified_tx.purchase_date + timedelta(days=1)), max_exp)
        effective_revoked_at = verified_tx.revocation_date
        tomb_key = (verified_tx.environment, verified_tx.bundle_id, verified_tx.transaction_id)
        with self._lock:
            existing_owner = self._apple_tx_owners.get(tomb_key)
            if existing_owner is not None and existing_owner != user_id:
                raise TripPassComplianceError('apple_transaction_id already claimed or revoked by another account')
            prior_tomb = self._apple_revocation_tombstones.get(tomb_key)
            if effective_revoked_at is not None:
                if prior_tomb is None:
                    self._apple_revocation_tombstones[tomb_key] = _require_aware_utc(effective_revoked_at, 'revocation_date')
                else:
                    effective_revoked_at = prior_tomb
            elif prior_tomb is not None:
                # RT-35: Prior refund tombstone arrived before stale purchase JWS -> stay revoked!
                effective_revoked_at = prior_tomb
            self._apple_tx_owners.setdefault(tomb_key, user_id)
        return self._activate(
            user_id=user_id,
            sku=sku,
            source_channel='apple_iap',
            ledger_domain='apple_iap_digital',
            legal_entity='CN_GZ',
            external_transaction_ref=verified_tx.transaction_id,
            gross_amount_minor=sku.price_usd_minor,
            currency='USD',
            activated_at=verified_tx.purchase_date,
            expires_at=computed_expiry,
            revoked_at=effective_revoked_at,
        )

    def bind_companion(
        self,
        *,
        entitlement_id: str,
        owner_user_id: str,
        companion_user_id: str,
        now: datetime | None = None,
    ) -> TripPassEntitlement:
        """Bind a second traveler to an active 2-seat Duo 14-Day Pass (ADR-0006)."""
        clean_owner = (owner_user_id or '').strip()
        clean_companion = (companion_user_id or '').strip()
        if not clean_owner or not clean_companion or len(clean_companion) > 256:
            raise ValueError('valid owner_user_id and companion_user_id are required')
        if clean_owner == clean_companion:
            raise ValueError('companion_user_id must differ from owner_user_id')
        assert_no_sensitive_data(clean_companion, context='trip_pass.companion_user_id')
        current = _utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._lock:
            existing = self._by_id.get(entitlement_id)
            if existing is None or existing.user_id != clean_owner:
                raise LookupError('Trip Pass entitlement not found for owner')
            if not existing.is_active(current):
                raise TripPassComplianceError('cannot bind companion to inactive or revoked Trip Pass')
            sku = self._catalog.lookup_trip_pass(existing.sku_id) or TRIP_PASS_BY_SKU_ID.get(existing.sku_id)
            if sku is None or sku.seat_count < 2:
                raise TripPassComplianceError(f'SKU {existing.sku_id} supports only 1 seat')
            if existing.companion_user_id is not None:
                if existing.companion_user_id == clean_companion:
                    return existing
                raise TripPassComplianceError('Duo Pass second seat is already bound to another traveler')
            updated = replace(existing, companion_user_id=clean_companion)
            self._by_id[entitlement_id] = updated
            return updated

    def activate_from_apple_iap(
        self,
        *,
        user_id: str,
        product_id_or_sku: str,
        apple_transaction_id: str,
        purchased_at: datetime,
        expires_at: datetime | None = None,
        revoked_at: datetime | None = None,
    ) -> tuple[TripPassEntitlement, bool]:
        """Record an Apple StoreKit 2 IAP digital Trip Pass entitlement (CN_GZ / apple_iap_digital ledger)."""
        sku = lookup_trip_pass(product_id_or_sku)
        if sku is None:
            raise ValueError(f'unknown Trip Pass product/sku: {product_id_or_sku!r}')
        return self._activate(
            user_id=user_id,
            sku=sku,
            source_channel='apple_iap',
            ledger_domain='apple_iap_digital',
            legal_entity='CN_GZ',
            external_transaction_ref=apple_transaction_id,
            gross_amount_minor=sku.price_usd_minor,
            currency='USD',
            activated_at=purchased_at,
            expires_at=expires_at,
            revoked_at=revoked_at,
        )

    def activate_from_web_checkout(
        self,
        *,
        user_id: str,
        sku_id: str,
        checkout_session_id: str,
        legal_entity: LegalEntity,
        gross_amount_minor: int,
        currency: str,
        activated_at: datetime,
    ) -> tuple[TripPassEntitlement, bool]:
        """Record a direct web-acquired Trip Pass entitlement (HK/US_NM / web_digital_pass ledger)."""
        if legal_entity not in ('HK', 'US_NM'):
            raise TripPassComplianceError(
                f'Web digital Trip Pass checkout requires HK or US_NM entity, got {legal_entity!r}'
            )
        sku = lookup_trip_pass(sku_id)
        if sku is None:
            raise ValueError(f'unknown Trip Pass sku: {sku_id!r}')
        if type(gross_amount_minor) is not int or gross_amount_minor <= 0:
            raise ValueError('gross_amount_minor must be a positive integer')
        if currency != 'USD':
            raise ValueError('web Trip Pass pricing must be settled in USD')
        return self._activate(
            user_id=user_id,
            sku=sku,
            source_channel='web_checkout',
            ledger_domain='web_digital_pass',
            legal_entity=legal_entity,
            external_transaction_ref=checkout_session_id,
            gross_amount_minor=gross_amount_minor,
            currency=currency,
            activated_at=activated_at,
            expires_at=None,
            revoked_at=None,
        )

    def _activate(
        self,
        *,
        user_id: str,
        sku: TripPassSku,
        source_channel: PassSourceChannel,
        ledger_domain: PassLedgerDomain,
        legal_entity: LegalEntity,
        external_transaction_ref: str,
        gross_amount_minor: int,
        currency: str,
        activated_at: datetime,
        expires_at: datetime | None,
        revoked_at: datetime | None,
    ) -> tuple[TripPassEntitlement, bool]:
        clean_user = (user_id or '').strip()
        clean_tx = (external_transaction_ref or '').strip()
        if not clean_user or len(clean_user) > 256:
            raise ValueError('invalid user_id')
        if not _SAFE_TX_REF_RE.fullmatch(clean_tx):
            raise ValueError('invalid external_transaction_ref')
        # Apple StoreKit 2 Transaction.id is a 64-bit unsigned integer (often 13-15 digits, ~10% Luhn-valid);
        # validate exact numeric/tx format without false-positiving as a payment card PAN.
        if not (source_channel == 'apple_iap' and _APPLE_NUMERIC_TX_RE.fullmatch(clean_tx)):
            assert_no_sensitive_data(clean_tx, context='trip_pass.external_transaction_ref')
        act_utc = _require_aware_utc(activated_at, 'activated_at')
        exp_utc = (
            act_utc + timedelta(days=sku.duration_days)
            if expires_at is None
            else _require_aware_utc(expires_at, 'expires_at')
        )
        if exp_utc <= act_utc:
            raise ValueError('expires_at must be strictly after activated_at')
        rev_utc = _require_aware_utc(revoked_at, 'revoked_at') if revoked_at is not None else None

        tx_key = (source_channel, clean_tx)
        with self._lock:
            existing_id = self._by_tx_key.get(tx_key)
            if existing_id is not None:
                existing = self._by_id[existing_id]
                if existing.user_id != clean_user or existing.sku_id != sku.sku_id:
                    raise TripPassComplianceError('transaction_ref already bound to another user or sku')
                if rev_utc is not None and existing.revoked_at is None:
                    updated = replace(existing, revoked_at=rev_utc, revocation_reason='apple_revocation')
                    self._by_id[existing_id] = updated
                    return updated, False
                return existing, False

            entitlement = TripPassEntitlement(
                entitlement_id=generate_safe_opaque_id('tp', 16),
                user_id=clean_user,
                sku_id=sku.sku_id,
                apple_product_id=sku.apple_product_id,
                source_channel=source_channel,
                ledger_domain=ledger_domain,
                legal_entity=legal_entity,
                external_transaction_ref=clean_tx,
                gross_amount_minor=gross_amount_minor,
                currency=currency,
                activated_at=act_utc,
                expires_at=exp_utc,
                revoked_at=rev_utc,
                revocation_reason='apple_revocation' if rev_utc is not None else None,
            )
            self._by_id[entitlement.entitlement_id] = entitlement
            self._by_tx_key[tx_key] = entitlement.entitlement_id
            return entitlement, True

    def get(
        self,
        entitlement_id: str,
        *,
        caller_user_id: str | None = None,
    ) -> TripPassEntitlement | None:
        with self._lock:
            ent = self._by_id.get(entitlement_id)
            if ent is None:
                return None
            if caller_user_id is not None and ent.user_id != caller_user_id and ent.companion_user_id != caller_user_id:
                return None
            return ent

    def revoke(
        self,
        entitlement_id: str,
        *,
        reason: str = 'refunded',
        now: datetime | None = None,
        owner_user_id: str | None = None,
    ) -> TripPassEntitlement:
        stamp = _utc_now() if now is None else _require_aware_utc(now, 'now')
        clean_reason = (reason or 'refunded').strip()[:64]
        assert_no_sensitive_data(clean_reason, context='trip_pass.revocation_reason')
        with self._lock:
            existing = self._by_id.get(entitlement_id)
            if existing is None or (owner_user_id is not None and existing.user_id != owner_user_id):
                raise LookupError(f'Trip Pass entitlement not found: {entitlement_id}')
            if existing.revoked_at is not None:
                return existing
            revoked = replace(existing, revoked_at=stamp, revocation_reason=clean_reason)
            self._by_id[entitlement_id] = revoked
            return revoked

    def list_for_user(self, user_id: str) -> tuple[TripPassEntitlement, ...]:
        clean = (user_id or '').strip()
        with self._lock:
            rows = [
                e for e in self._by_id.values()
                if e.user_id == clean or e.companion_user_id == clean
            ]
        rows.sort(key=lambda e: (e.activated_at, e.entitlement_id))
        return tuple(rows)

    def active_entitlement_for_user(
        self,
        user_id: str,
        *,
        now: datetime | None = None,
    ) -> TripPassEntitlement | None:
        """Return highest-tier active Trip Pass across apple_iap & web_checkout (Apple 3.1.3(b) sync)."""
        current = _utc_now() if now is None else _require_aware_utc(now, 'now')
        active = [e for e in self.list_for_user(user_id) if e.is_active(current)]
        if not active:
            return None
        active.sort(
            key=lambda e: (
                (lookup_trip_pass(e.sku_id, catalog=self._catalog).tier_rank if lookup_trip_pass(e.sku_id, catalog=self._catalog) else 0),
                e.expires_at,
                e.entitlement_id,
            ),
            reverse=True,
        )
        return active[0]

    def ledger_totals_by_domain(self) -> dict[PassLedgerDomain, int]:
        """Audit helper proving Apple IAP revenue and Web digital Pass revenue stay strictly isolated."""
        totals: dict[PassLedgerDomain, int] = {'apple_iap_digital': 0, 'web_digital_pass': 0}
        with self._lock:
            for e in self._by_id.values():
                if e.revoked_at is None:
                    totals[e.ledger_domain] += e.gross_amount_minor
        return totals


class TripPassStore(Protocol):
    is_persistent: bool

    def activate_from_verified_apple_jws(
        self,
        *,
        user_id: str,
        verified_tx: VerifiedAppleTransaction,
        catalog: ProductCatalogRegistry | None = None,
    ) -> tuple[TripPassEntitlement, bool]: ...
    def activate_from_apple_iap(
        self,
        *,
        user_id: str,
        product_id_or_sku: str,
        apple_transaction_id: str,
        purchased_at: datetime,
        expires_at: datetime | None = None,
        revoked_at: datetime | None = None,
    ) -> tuple[TripPassEntitlement, bool]: ...
    def activate_from_web_checkout(
        self,
        *,
        user_id: str,
        sku_id: str,
        checkout_session_id: str,
        legal_entity: LegalEntity,
        gross_amount_minor: int,
        currency: str,
        activated_at: datetime,
    ) -> tuple[TripPassEntitlement, bool]: ...
    def bind_companion(
        self,
        *,
        entitlement_id: str,
        owner_user_id: str,
        companion_user_id: str,
        now: datetime | None = None,
    ) -> TripPassEntitlement: ...
    def get(
        self,
        entitlement_id: str,
        *,
        caller_user_id: str | None = None,
    ) -> TripPassEntitlement | None: ...
    def revoke(
        self,
        entitlement_id: str,
        *,
        reason: str = 'refunded',
        now: datetime | None = None,
        owner_user_id: str | None = None,
    ) -> TripPassEntitlement: ...
    def list_for_user(self, user_id: str) -> tuple[TripPassEntitlement, ...]: ...
    def active_entitlement_for_user(
        self,
        user_id: str,
        *,
        now: datetime | None = None,
    ) -> TripPassEntitlement | None: ...
    def ledger_totals_by_domain(self) -> dict[PassLedgerDomain, int]: ...


_ENTITLEMENT_SELECT_COLS = (
    'entitlement_id, user_id, sku_id, apple_product_id, source_channel, ledger_domain, '
    'legal_entity, external_transaction_ref, gross_amount_minor, currency, '
    'activated_at, expires_at, revoked_at, revocation_reason, companion_user_id'
)
_ENTITLEMENT_INSERT_COLS = (
    'entitlement_id, user_id, sku_id, apple_product_id, source_channel, ledger_domain, '
    'legal_entity, external_transaction_ref, gross_amount_minor, currency, '
    'activated_at, expires_at, revoked_at, revocation_reason, companion_user_id, '
    'created_at, updated_at'
)


def _row_to_entitlement(row: tuple[Any, ...]) -> TripPassEntitlement:
    return TripPassEntitlement(
        entitlement_id=row[0],
        user_id=row[1],
        sku_id=row[2],
        apple_product_id=row[3],
        source_channel=row[4],
        ledger_domain=row[5],
        legal_entity=row[6],
        external_transaction_ref=row[7],
        gross_amount_minor=int(row[8]),
        currency=row[9],
        activated_at=row[10],
        expires_at=row[11],
        revoked_at=row[12],
        revocation_reason=row[13],
        companion_user_id=row[14],
    )


class PostgresTripPassStore:
    """PostgreSQL 17 persistent Trip Pass entitlement store (migration 0088, FORCE RLS)."""

    is_persistent: bool = True

    def __init__(
        self,
        conn: Any = None,
        *,
        connect_scoped: Callable[[str], Any] | None = None,
        connect_owner: Callable[[], Any] | None = None,
        catalog: ProductCatalogRegistry | None = None,
    ) -> None:
        if conn is None and connect_scoped is None:
            raise ValueError('PostgresTripPassStore requires either conn or connect_scoped')
        self._conn = conn
        self._connect_scoped = connect_scoped
        self._connect_owner = connect_owner
        self._catalog = catalog if catalog is not None else DEFAULT_PRODUCT_CATALOG

    @contextmanager
    def _connection(self, scope: str | None) -> Iterator[Any]:
        if self._conn is not None:
            yield self._conn
            return
        if scope is not None and self._connect_scoped is not None:
            with self._connect_scoped(scope) as conn:
                conn.execute("SELECT pg_catalog.set_config('cj.message_scope', %s, true)", (scope,))
                yield conn
            return
        if self._connect_owner is not None:
            with self._connect_owner() as conn:
                yield conn
            return
        raise ValueError('scope is required for connect_scoped PostgresTripPassStore operation')

    def record_apple_revocation_tombstone(
        self,
        *,
        user_id: str | None = None,
        apple_transaction_id: str,
        environment: str = 'Production',
        bundle_id: str = DEFAULT_APPLE_BUNDLE_ID,
        product_id: str | None = None,
        revoked_at: datetime | None = None,
        reason: str = 'apple_revocation',
    ) -> datetime:
        """Persist an irreversible RT-35 revocation tombstone in PG17 `cj_apple_transaction_states`."""
        clean_tx = (apple_transaction_id or '').strip()
        if not clean_tx:
            raise ValueError('apple_transaction_id is required')
        stamp = _utc_now() if revoked_at is None else _require_aware_utc(revoked_at, 'revoked_at')
        clean_env = environment.strip() or 'Production'
        clean_bundle = bundle_id.strip() or DEFAULT_APPLE_BUNDLE_ID
        clean_reason = (reason or 'apple_revocation').strip()[:64]
        with self._connection(user_id) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    'INSERT INTO public.cj_apple_transaction_states ('
                    'environment, bundle_id, apple_transaction_id, account_id, product_id, '
                    "entitlement_kind, state, revoked_at, revocation_reason, created_at, updated_at"
                    ") VALUES (%s, %s, %s, %s, %s, 'trip_pass', 'revoked', %s, %s, %s, %s) "
                    'ON CONFLICT (environment, bundle_id, apple_transaction_id) DO NOTHING '
                    'RETURNING revoked_at',
                    (clean_env, clean_bundle, clean_tx, user_id, product_id, stamp, clean_reason, stamp, stamp),
                )
                row = cur.fetchone()
                if row is not None:
                    effective_rev = row[0]
                else:
                    cur.execute(
                        'SELECT state, account_id, revoked_at FROM public.cj_apple_transaction_states '
                        'WHERE environment = %s AND bundle_id = %s AND apple_transaction_id = %s FOR UPDATE',
                        (clean_env, clean_bundle, clean_tx),
                    )
                    existing = cur.fetchone()
                    if existing is None:
                        raise TripPassComplianceError(
                            'apple_transaction_id already claimed or revoked by another account'
                        )
                    if user_id is not None and existing[1] is not None and existing[1] != user_id:
                        raise TripPassComplianceError('apple_transaction_id belongs to another account')
                    if existing[0] == 'revoked':
                        effective_rev = existing[2] or stamp
                    else:
                        cur.execute(
                            'UPDATE public.cj_apple_transaction_states '
                            "SET state = 'revoked', "
                            'revoked_at = COALESCE(revoked_at, %s), '
                            'revocation_reason = COALESCE(revocation_reason, %s), '
                            'updated_at = %s '
                            'WHERE environment = %s AND bundle_id = %s AND apple_transaction_id = %s '
                            'RETURNING revoked_at',
                            (stamp, clean_reason, stamp, clean_env, clean_bundle, clean_tx),
                        )
                        upd = cur.fetchone()
                        effective_rev = upd[0] if upd is not None else stamp
                if user_id is not None:
                    cur.execute(
                        'UPDATE public.cj_commerce_entitlements '
                        'SET revoked_at = COALESCE(revoked_at, %s), '
                        'revocation_reason = COALESCE(revocation_reason, %s), updated_at = %s '
                        "WHERE source_channel = 'apple_iap' AND external_transaction_ref = %s AND revoked_at IS NULL",
                        (effective_rev, clean_reason, stamp, clean_tx),
                    )
                return effective_rev

    def activate_from_verified_apple_jws(
        self,
        *,
        user_id: str,
        verified_tx: VerifiedAppleTransaction,
        catalog: ProductCatalogRegistry | None = None,
    ) -> tuple[TripPassEntitlement, bool]:
        """P0-2 + RT-35: Atomically claim/check cj_apple_transaction_states and upsert cj_commerce_entitlements
        within ONE single PostgreSQL transaction (eliminating cross-account RLS bypass & cross-tx TOCTOU!)."""
        clean_user = (user_id or '').strip()
        if not clean_user or len(clean_user) > 256:
            raise ValueError('invalid user_id')
        active_catalog = catalog if catalog is not None else self._catalog
        sku = lookup_trip_pass(verified_tx.product_id, catalog=active_catalog)
        if sku is None:
            raise ValueError(f'unknown Trip Pass product: {verified_tx.product_id!r}')
        computed_expiry = verified_tx.purchase_date + timedelta(days=sku.duration_days)
        if sku.billing_kind == 'auto_renewable_yearly' and verified_tx.expires_date is not None:
            max_exp = verified_tx.purchase_date + timedelta(days=370)
            computed_expiry = min(max(verified_tx.expires_date, verified_tx.purchase_date + timedelta(days=1)), max_exp)

        effective_revoked_at = verified_tx.revocation_date
        now_stamp = _utc_now()
        with self._connection(clean_user) as conn:
            with conn.cursor() as cur:
                if effective_revoked_at is not None:
                    cur.execute(
                        'INSERT INTO public.cj_apple_transaction_states ('
                        'environment, bundle_id, apple_transaction_id, account_id, product_id, '
                        "entitlement_kind, state, revoked_at, revocation_reason, created_at, updated_at"
                        ") VALUES (%s, %s, %s, %s, %s, 'trip_pass', 'revoked', %s, 'apple_revocation', %s, %s) "
                        'ON CONFLICT (environment, bundle_id, apple_transaction_id) DO NOTHING '
                        'RETURNING state, account_id, revoked_at',
                        (
                            verified_tx.environment,
                            verified_tx.bundle_id,
                            verified_tx.transaction_id,
                            clean_user,
                            verified_tx.product_id,
                            effective_revoked_at,
                            now_stamp,
                            now_stamp,
                        ),
                    )
                    inserted_rev = cur.fetchone()
                    if inserted_rev is None:
                        cur.execute(
                            'SELECT state, account_id, revoked_at FROM public.cj_apple_transaction_states '
                            'WHERE environment = %s AND bundle_id = %s AND apple_transaction_id = %s FOR UPDATE',
                            (verified_tx.environment, verified_tx.bundle_id, verified_tx.transaction_id),
                        )
                        visible_rev = cur.fetchone()
                        if visible_rev is None:
                            raise TripPassComplianceError(
                                'apple_transaction_id already claimed or revoked by another account'
                            )
                        if visible_rev[1] is not None and visible_rev[1] != clean_user:
                            raise TripPassComplianceError('apple_transaction_id belongs to another account')
                        if visible_rev[0] == 'revoked':
                            effective_revoked_at = visible_rev[2] or effective_revoked_at
                        else:
                            cur.execute(
                                'UPDATE public.cj_apple_transaction_states '
                                "SET state = 'revoked', "
                                'revoked_at = COALESCE(revoked_at, %s), '
                                "revocation_reason = COALESCE(revocation_reason, 'apple_revocation'), "
                                'updated_at = %s '
                                'WHERE environment = %s AND bundle_id = %s AND apple_transaction_id = %s',
                                (
                                    effective_revoked_at,
                                    now_stamp,
                                    verified_tx.environment,
                                    verified_tx.bundle_id,
                                    verified_tx.transaction_id,
                                ),
                            )
                else:
                    # Non-revoked purchase JWS: atomically claim PK FIRST inside the SAME transaction!
                    cur.execute(
                        'INSERT INTO public.cj_apple_transaction_states ('
                        'environment, bundle_id, apple_transaction_id, account_id, product_id, '
                        "entitlement_kind, state, revoked_at, revocation_reason, created_at, updated_at"
                        ") VALUES (%s, %s, %s, %s, %s, 'trip_pass', 'granted', NULL, NULL, %s, %s) "
                        'ON CONFLICT (environment, bundle_id, apple_transaction_id) DO NOTHING '
                        'RETURNING state, account_id',
                        (
                            verified_tx.environment,
                            verified_tx.bundle_id,
                            verified_tx.transaction_id,
                            clean_user,
                            verified_tx.product_id,
                            now_stamp,
                            now_stamp,
                        ),
                    )
                    claimed = cur.fetchone()
                    if claimed is None:
                        cur.execute(
                            'SELECT state, account_id, revoked_at FROM public.cj_apple_transaction_states '
                            'WHERE environment = %s AND bundle_id = %s AND apple_transaction_id = %s FOR UPDATE',
                            (verified_tx.environment, verified_tx.bundle_id, verified_tx.transaction_id),
                        )
                        visible = cur.fetchone()
                        if visible is None:
                            # RLS-hidden cross-account row or erased tombstone -> fail-closed rollback!
                            raise TripPassComplianceError(
                                'apple_transaction_id already claimed or revoked by another account'
                            )
                        if visible[1] is not None and visible[1] != clean_user:
                            raise TripPassComplianceError('apple_transaction_id belongs to another account')
                        if visible[0] == 'revoked':
                            effective_revoked_at = visible[2] or now_stamp

                return self._activate_with_cursor(
                    cur,
                    user_id=clean_user,
                    sku=sku,
                    source_channel='apple_iap',
                    ledger_domain='apple_iap_digital',
                    legal_entity='CN_GZ',
                    external_transaction_ref=verified_tx.transaction_id,
                    gross_amount_minor=sku.price_usd_minor,
                    currency='USD',
                    activated_at=verified_tx.purchase_date,
                    expires_at=computed_expiry,
                    revoked_at=effective_revoked_at,
                )

    def activate_from_apple_iap(
        self,
        *,
        user_id: str,
        product_id_or_sku: str,
        apple_transaction_id: str,
        purchased_at: datetime,
        expires_at: datetime | None = None,
        revoked_at: datetime | None = None,
    ) -> tuple[TripPassEntitlement, bool]:
        sku = lookup_trip_pass(product_id_or_sku)
        if sku is None:
            raise ValueError(f'unknown Trip Pass product/sku: {product_id_or_sku!r}')
        return self._activate(
            user_id=user_id,
            sku=sku,
            source_channel='apple_iap',
            ledger_domain='apple_iap_digital',
            legal_entity='CN_GZ',
            external_transaction_ref=apple_transaction_id,
            gross_amount_minor=sku.price_usd_minor,
            currency='USD',
            activated_at=purchased_at,
            expires_at=expires_at,
            revoked_at=revoked_at,
        )

    def activate_from_web_checkout(
        self,
        *,
        user_id: str,
        sku_id: str,
        checkout_session_id: str,
        legal_entity: LegalEntity,
        gross_amount_minor: int,
        currency: str,
        activated_at: datetime,
    ) -> tuple[TripPassEntitlement, bool]:
        if legal_entity not in ('HK', 'US_NM'):
            raise TripPassComplianceError(
                f'Web digital Trip Pass checkout requires HK or US_NM entity, got {legal_entity!r}'
            )
        sku = lookup_trip_pass(sku_id)
        if sku is None:
            raise ValueError(f'unknown Trip Pass sku: {sku_id!r}')
        if type(gross_amount_minor) is not int or gross_amount_minor <= 0:
            raise ValueError('gross_amount_minor must be a positive integer')
        if currency != 'USD':
            raise ValueError('web Trip Pass pricing must be settled in USD')
        return self._activate(
            user_id=user_id,
            sku=sku,
            source_channel='web_checkout',
            ledger_domain='web_digital_pass',
            legal_entity=legal_entity,
            external_transaction_ref=checkout_session_id,
            gross_amount_minor=gross_amount_minor,
            currency=currency,
            activated_at=activated_at,
            expires_at=None,
            revoked_at=None,
        )

    def _activate(
        self,
        *,
        user_id: str,
        sku: TripPassSku,
        source_channel: PassSourceChannel,
        ledger_domain: PassLedgerDomain,
        legal_entity: LegalEntity,
        external_transaction_ref: str,
        gross_amount_minor: int,
        currency: str,
        activated_at: datetime,
        expires_at: datetime | None,
        revoked_at: datetime | None,
    ) -> tuple[TripPassEntitlement, bool]:
        clean_user = (user_id or '').strip()
        clean_tx = (external_transaction_ref or '').strip()
        if not clean_user or len(clean_user) > 256:
            raise ValueError('invalid user_id')
        if not _SAFE_TX_REF_RE.fullmatch(clean_tx):
            raise ValueError('invalid external_transaction_ref')
        if not (source_channel == 'apple_iap' and _APPLE_NUMERIC_TX_RE.fullmatch(clean_tx)):
            assert_no_sensitive_data(clean_tx, context='trip_pass.external_transaction_ref')
        act_utc = _require_aware_utc(activated_at, 'activated_at')
        exp_utc = (
            act_utc + timedelta(days=sku.duration_days)
            if expires_at is None
            else _require_aware_utc(expires_at, 'expires_at')
        )
        if exp_utc <= act_utc:
            raise ValueError('expires_at must be strictly after activated_at')
        rev_utc = _require_aware_utc(revoked_at, 'revoked_at') if revoked_at is not None else None
        rev_reason = 'apple_revocation' if rev_utc is not None else None
        entitlement_id = generate_safe_opaque_id('tp', 16)
        stamp = _utc_now()

        with self._connection(clean_user) as conn:
            with conn.cursor() as cur:
                return self._activate_with_cursor(
                    cur,
                    user_id=clean_user,
                    sku=sku,
                    source_channel=source_channel,
                    ledger_domain=ledger_domain,
                    legal_entity=legal_entity,
                    external_transaction_ref=clean_tx,
                    gross_amount_minor=gross_amount_minor,
                    currency=currency,
                    activated_at=act_utc,
                    expires_at=exp_utc,
                    revoked_at=rev_utc,
                )

    def _activate_with_cursor(
        self,
        cur: Any,
        *,
        user_id: str,
        sku: TripPassSku,
        source_channel: PassSourceChannel,
        ledger_domain: PassLedgerDomain,
        legal_entity: LegalEntity,
        external_transaction_ref: str,
        gross_amount_minor: int,
        currency: str,
        activated_at: datetime,
        expires_at: datetime | None,
        revoked_at: datetime | None,
    ) -> tuple[TripPassEntitlement, bool]:
        clean_user = (user_id or '').strip()
        clean_tx = (external_transaction_ref or '').strip()
        if not clean_user or len(clean_user) > 256:
            raise ValueError('invalid user_id')
        if not _SAFE_TX_REF_RE.fullmatch(clean_tx):
            raise ValueError('invalid external_transaction_ref')
        if not (source_channel == 'apple_iap' and _APPLE_NUMERIC_TX_RE.fullmatch(clean_tx)):
            assert_no_sensitive_data(clean_tx, context='trip_pass.external_transaction_ref')
        act_utc = _require_aware_utc(activated_at, 'activated_at')
        exp_utc = (
            act_utc + timedelta(days=sku.duration_days)
            if expires_at is None
            else _require_aware_utc(expires_at, 'expires_at')
        )
        if exp_utc <= act_utc:
            raise ValueError('expires_at must be strictly after activated_at')
        rev_utc = _require_aware_utc(revoked_at, 'revoked_at') if revoked_at is not None else None
        rev_reason = 'apple_revocation' if rev_utc is not None else None
        entitlement_id = generate_safe_opaque_id('tp', 16)
        stamp = _utc_now()

        cur.execute(
            f'INSERT INTO public.cj_commerce_entitlements ({_ENTITLEMENT_INSERT_COLS}) VALUES ('
            '%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NULL, %s, %s'
            ') ON CONFLICT (source_channel, external_transaction_ref) DO NOTHING '
            f'RETURNING {_ENTITLEMENT_SELECT_COLS}',
            (
                entitlement_id,
                clean_user,
                sku.sku_id,
                sku.apple_product_id,
                source_channel,
                ledger_domain,
                legal_entity,
                clean_tx,
                gross_amount_minor,
                currency,
                act_utc,
                exp_utc,
                rev_utc,
                rev_reason,
                stamp,
                stamp,
            ),
        )
        inserted = cur.fetchone()
        if inserted is not None:
            return _row_to_entitlement(inserted), True

        cur.execute(
            f'SELECT {_ENTITLEMENT_SELECT_COLS} FROM public.cj_commerce_entitlements '
            'WHERE source_channel = %s AND external_transaction_ref = %s FOR UPDATE',
            (source_channel, clean_tx),
        )
        existing_row = cur.fetchone()
        if existing_row is None:
            raise TripPassComplianceError('transaction_ref already bound to another user or sku')
        existing = _row_to_entitlement(existing_row)
        if existing.user_id != clean_user or existing.sku_id != sku.sku_id:
            raise TripPassComplianceError('transaction_ref already bound to another user or sku')
        if rev_utc is not None and existing.revoked_at is None:
            cur.execute(
                'UPDATE public.cj_commerce_entitlements '
                'SET revoked_at = %s, revocation_reason = %s, updated_at = %s '
                f'WHERE entitlement_id = %s RETURNING {_ENTITLEMENT_SELECT_COLS}',
                (rev_utc, 'apple_revocation', stamp, existing.entitlement_id),
            )
            updated_row = cur.fetchone()
            return _row_to_entitlement(updated_row), False
        return existing, False

    def bind_companion(
        self,
        *,
        entitlement_id: str,
        owner_user_id: str,
        companion_user_id: str,
        now: datetime | None = None,
    ) -> TripPassEntitlement:
        clean_owner = (owner_user_id or '').strip()
        clean_companion = (companion_user_id or '').strip()
        if not clean_owner or not clean_companion or len(clean_companion) > 256:
            raise ValueError('valid owner_user_id and companion_user_id are required')
        if clean_owner == clean_companion:
            raise ValueError('companion_user_id must differ from owner_user_id')
        assert_no_sensitive_data(clean_companion, context='trip_pass.companion_user_id')
        current = _utc_now() if now is None else _require_aware_utc(now, 'now')

        with self._connection(clean_owner) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f'SELECT {_ENTITLEMENT_SELECT_COLS} FROM public.cj_commerce_entitlements '
                    'WHERE entitlement_id = %s FOR UPDATE',
                    (entitlement_id,),
                )
                row = cur.fetchone()
                if row is None:
                    raise LookupError('Trip Pass entitlement not found for owner')
                existing = _row_to_entitlement(row)
                if existing.user_id != clean_owner:
                    raise LookupError('Trip Pass entitlement not found for owner')
                if not existing.is_active(current):
                    raise TripPassComplianceError('cannot bind companion to inactive or revoked Trip Pass')
                sku = self._catalog.lookup_trip_pass(existing.sku_id) or TRIP_PASS_BY_SKU_ID.get(existing.sku_id)
                if sku is None or sku.seat_count < 2:
                    raise TripPassComplianceError(f'SKU {existing.sku_id} supports only 1 seat')
                if existing.companion_user_id is not None:
                    if existing.companion_user_id == clean_companion:
                        return existing
                    raise TripPassComplianceError('Duo Pass second seat is already bound to another traveler')
                cur.execute(
                    'UPDATE public.cj_commerce_entitlements '
                    'SET companion_user_id = %s, updated_at = %s '
                    f'WHERE entitlement_id = %s RETURNING {_ENTITLEMENT_SELECT_COLS}',
                    (clean_companion, current, entitlement_id),
                )
                return _row_to_entitlement(cur.fetchone())

    def get(
        self,
        entitlement_id: str,
        *,
        caller_user_id: str | None = None,
    ) -> TripPassEntitlement | None:
        with self._connection(caller_user_id) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f'SELECT {_ENTITLEMENT_SELECT_COLS} FROM public.cj_commerce_entitlements '
                    'WHERE entitlement_id = %s',
                    (entitlement_id,),
                )
                row = cur.fetchone()
        return None if row is None else _row_to_entitlement(row)

    def revoke(
        self,
        entitlement_id: str,
        *,
        reason: str = 'refunded',
        now: datetime | None = None,
        owner_user_id: str | None = None,
    ) -> TripPassEntitlement:
        stamp = _utc_now() if now is None else _require_aware_utc(now, 'now')
        clean_reason = (reason or 'refunded').strip()[:64]
        assert_no_sensitive_data(clean_reason, context='trip_pass.revocation_reason')

        with self._connection(owner_user_id) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f'SELECT {_ENTITLEMENT_SELECT_COLS} FROM public.cj_commerce_entitlements '
                    'WHERE entitlement_id = %s FOR UPDATE',
                    (entitlement_id,),
                )
                row = cur.fetchone()
                if row is None:
                    raise LookupError(f'Trip Pass entitlement not found: {entitlement_id}')
                existing = _row_to_entitlement(row)
                if owner_user_id is not None and existing.user_id != owner_user_id:
                    raise LookupError(f'Trip Pass entitlement not found: {entitlement_id}')
                if existing.revoked_at is not None:
                    return existing
                cur.execute(
                    'UPDATE public.cj_commerce_entitlements '
                    'SET revoked_at = %s, revocation_reason = %s, updated_at = %s '
                    f'WHERE entitlement_id = %s RETURNING {_ENTITLEMENT_SELECT_COLS}',
                    (stamp, clean_reason, stamp, entitlement_id),
                )
                return _row_to_entitlement(cur.fetchone())

    def list_for_user(self, user_id: str) -> tuple[TripPassEntitlement, ...]:
        clean = (user_id or '').strip()
        with self._connection(clean) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f'SELECT {_ENTITLEMENT_SELECT_COLS} FROM public.cj_commerce_entitlements '
                    'WHERE (user_id = %s OR companion_user_id = %s) AND erased_at IS NULL '
                    'ORDER BY activated_at ASC, entitlement_id ASC',
                    (clean, clean),
                )
                rows = cur.fetchall()
        return tuple(_row_to_entitlement(r) for r in rows)

    def active_entitlement_for_user(
        self,
        user_id: str,
        *,
        now: datetime | None = None,
    ) -> TripPassEntitlement | None:
        current = _utc_now() if now is None else _require_aware_utc(now, 'now')
        active = [e for e in self.list_for_user(user_id) if e.is_active(current)]
        if not active:
            return None
        active.sort(
            key=lambda e: (
                (lookup_trip_pass(e.sku_id, catalog=self._catalog).tier_rank if lookup_trip_pass(e.sku_id, catalog=self._catalog) else 0),
                e.expires_at,
                e.entitlement_id,
            ),
            reverse=True,
        )
        return active[0]

    def ledger_totals_by_domain(self, *, caller_user_id: str | None = None) -> dict[PassLedgerDomain, int]:
        totals: dict[PassLedgerDomain, int] = {'apple_iap_digital': 0, 'web_digital_pass': 0}
        with self._connection(caller_user_id) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    'SELECT ledger_domain, COALESCE(SUM(gross_amount_minor), 0) '
                    'FROM public.cj_commerce_entitlements '
                    'WHERE revoked_at IS NULL GROUP BY ledger_domain'
                )
                for domain, total in cur.fetchall():
                    if domain in totals:
                        totals[domain] = int(total)
        return totals
