"""Build 111-B (#B03 China Sourcing Pro): Buyer SaaS subscription, SF sample export bridge & QC/freight L1/L2 referrals.

Hard compliance & fail-closed invariants:
  1. **Default OFF (fail-closed)**: All Sourcing Pro commercial capabilities require
     `CJ_COMMERCE_ENABLED=on`, `CJ_COMMERCE_SOURCING_PRO_ENABLED=on`, and `CJ_COMMERCE_NEW_SALES_PAUSED != on`.
  2. **Apple 3.1.1 / 3.1.3 strict channel isolation**:
     - iOS in-app digital subscriptions (`source_channel='apple_iap'`, `legal_entity='CN_GZ'`,
       `ledger_domain='apple_iap_sourcing_pro'`) NEVER include web-checkout steering links or copy.
     - Web direct subscriptions (`source_channel='web_checkout'`, `legal_entity in ('HK', 'US_NM')`,
       `ledger_domain='web_sourcing_pro'`) settle via Airwallex HK / Stripe HK (0% Apple fee) and sync
       read-only entitlements to the signed-in buyer account (Apple 3.1.3(b)).
  3. **ADR-0010 §5 hard compliance boundaries**:
     - G2C NEVER signs purchase contracts on a buyer's behalf, NEVER pays/escrows supplier invoices,
       NEVER performs factory/quality inspections or endorsements, and NEVER guarantees supplier credit.
     - Third-party QC inspection (QIMA / SGS) and compliant cross-border freight consolidation
       (Freightos / Flexport) are strictly licensed third-party referrals with explicit liability separation.
  4. **Zero-tolerance anti-counterfeit policy**:
     - Rejects counterfeit/replica/IP-infringing goods or markets in sample shipment requests, referrals,
       and copy to protect Stripe / Airwallex payment compliance.
  5. **SF International sample shipping bridge**:
     - Directly reuses `sf_express.InternationalParcelRequest` & `SfExpressAdapter` (inheriting zero
       passport/PAN/CVV/room-number guards and `UNKNOWN`-safe mutating request semantics).
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import os
import re
import threading
from types import MappingProxyType
from typing import Any, Literal, Mapping
from urllib.parse import urlencode, urlsplit, urlunsplit

from cj_fact.policy import FactFailure
from cj_fact.sourcing import SOURCING_HUB_IDS, assert_no_counterfeit_content, load_all_sourcing_hubs

from .orders.pii_guard import assert_no_sensitive_data, generate_safe_opaque_id
from .registry import (
    CommerceSwitches,
    LegalEntity,
    SWITCH_SOURCING_PRO_ENABLED,
)
from .suppliers.logistics.sf_express import (
    InternationalParcelRequest,
    LogisticsQuote,
    LogisticsValidationError,
    SUPPLIER_ID_INTERNATIONAL,
    SfExpressAdapter,
    estimate_international_transit_days,
)

SourcingBillingCycle = Literal['quarterly', 'annual']
SourcingSourceChannel = Literal['apple_iap', 'web_checkout']
SourcingLedgerDomain = Literal['apple_iap_sourcing_pro', 'web_sourcing_pro']
SourcingPartnerCategory = Literal['licensed_third_party_inspection', 'compliant_freight_consolidation']
SourcingEntitlementStatus = Literal['active', 'expired', 'revoked']

SUPPORTED_SOURCING_LOCALES: frozenset[str] = frozenset(('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko', 'de'))

# Strict ADR-0010 §5 compliance attestation embedded in every Sourcing Pro response.
ADR_0010_SOURCING_BOUNDARIES: Mapping[str, bool] = MappingProxyType({
    'g2c_signs_contracts': False,
    'g2c_pays_suppliers': False,
    'g2c_performs_inspections': False,
    'g2c_guarantees_suppliers': False,
    'counterfeit_markets_excluded': True,
    'private_vault_isolated_from_llm': True,
})

ADR_0010_DISCLAIMER_I18N: Mapping[str, str] = MappingProxyType({
    'en': (
        'Go2China provides sourcing navigation, encrypted on-device note tools, and introductions to '
        'licensed third parties only. Go2China never signs contracts, pays suppliers, performs inspections, '
        'or guarantees supplier credit.'
    ),
    'zh': (
        'Go2China 仅提供产业带导航、端侧加密样品档案工具与持牌第三方服务指引；'
        '绝不代签约、代付货款、代为验货背书或提供供应商信用担保。'
    ),
    'fr': (
        'Go2China fournit uniquement des guides de marchés, un coffre local chiffré et des mises en '
        'relation avec des prestataires agréés. Go2China ne signe jamais de contrats, ne paie pas '
        'les fournisseurs, n’effectue pas d’inspections et ne garantit aucun fournisseur.'
    ),
    'ja': (
        'Go2Chinaは市場ガイド、端末内暗号化メモ、および認可済み第三者機関の案内のみを提供します。'
        '契約代行、代金立替、検品保証、サプライヤー信用保証は一切行いません。'
    ),
    'ru': (
        'Go2China предоставляет только навигацию по рынкам, локальное зашифрованное хранилище заметок '
        'и контакты лицензированных партнёров. Go2China не подписывает контракты, не оплачивает '
        'поставщиков, не проводит инспекции и не гарантирует их надёжность.'
    ),
    'es': (
        'Go2China solo ofrece guías de mercados, notas cifradas en el dispositivo y referencias a '
        'terceros autorizados. Nunca firma contratos, paga a proveedores, realiza inspecciones ni '
        'avala la solvencia de proveedores.'
    ),
    'ko': (
        'Go2China는 시장 가이드, 기기 내 암호화 메모, 인가된 제3자 기관 안내만 제공합니다. '
        '계약 대행, 대금 대납, 검품 보증 및 공급업체 신용 보증은 일절 제공하지 않습니다.'
    ),
    'de': (
        'Go2China bietet ausschließlich Marktguides, lokal verschlüsselte Notizen und Hinweise auf '
        'lizenzierte Drittanbieter. Go2China unterzeichnet niemals Verträge, bezahlt keine Lieferanten, '
        'führt keine Prüfungen durch und übernimmt keine Lieferantengarantie.'
    ),
})

# Apple 3.1.1: forbidden iOS in-app steering terms (never steer digital SaaS buyers from iOS to Web).
IOS_SOURCING_STEERING_TERMS: tuple[str, ...] = (
    'go2china.space/checkout',
    'go2china.space/sourcing',
    'buy on web',
    'cheaper on web',
    '0% apple',
    'avoid apple',
    'bypass iap',
    '网页购买更便宜',
    '官网直充免苹果税',
)

# ADR-0010 §5 forbidden proxy-signing, payment-escrow, inspection-endorsement, and credit-guarantee patterns.
_ADR_0010_FORBIDDEN_RE = re.compile(
    r'(?:'
    r'代签约|代表买方签约|代签采购合同|代付货款|代收货款|货款托管|代打货款|'
    r'G2C验货背书|平台验货担保|供应商信用担保|保真担保|官方担保供应商|'
    r'\b(?:sign_contract|act_as_buyer_agent|execute_purchase_contract|pay_supplier_invoice|'
    r'escrow_goods_payment|remit_goods_funds|g2c_qc_endorsement|supplier_credit_guarantee|'
    r'verified_supplier_warranty|g2c_performs_inspection)\b'
    r')',
    re.IGNORECASE,
)

_SAFE_TX_REF_RE = re.compile(r'^[A-Za-z0-9_.:-]{4,128}$')
_APPLE_NUMERIC_TX_RE = re.compile(r'^[0-9]{1,20}$', re.ASCII)


class SourcingProError(ValueError):
    """Base validation error for China Sourcing Pro operations."""


class SourcingComplianceError(SourcingProError):
    """Raised fail-closed on Apple 3.1.1/3.1.3, ADR-0010 §5, or anti-counterfeit violations."""


class SourcingProDisabledError(RuntimeError):
    """Raised fail-closed when Sourcing Pro commerce switches are off or paused."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _require_aware_utc(dt: datetime, label: str) -> datetime:
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise SourcingProError(f'{label} must be timezone-aware')
    return dt.astimezone(timezone.utc)


def _normalize_locale(raw: str | None) -> str:
    code = (raw or 'en').strip().lower()
    if code.startswith('zh'):
        return 'zh'
    short = code.split('-')[0].split('_')[0]
    return short if short in SUPPORTED_SOURCING_LOCALES else 'en'


def adr_0010_disclaimer(locale: str = 'en') -> str:
    return ADR_0010_DISCLAIMER_I18N[_normalize_locale(locale)]


def assert_adr_0010_sourcing_boundaries(value: Any, *, context: str = 'sourcing_pro') -> None:
    """Enforce ADR-0010 §5 (zero contract signing, supplier payment, QC endorsement, or credit guarantee)
    AND zero counterfeit/replica references across arbitrary strings, dicts, or sequences."""
    try:
        assert_no_counterfeit_content(value, context=context)
    except FactFailure as exc:
        raise SourcingComplianceError(f'counterfeit_prohibited in {context}') from exc

    if isinstance(value, str):
        hit = _ADR_0010_FORBIDDEN_RE.search(value)
        if hit:
            raise SourcingComplianceError(
                f'ADR-0010 §5 violation in {context}: G2C never signs contracts, pays suppliers, '
                f'performs QC endorsement, or guarantees supplier credit'
            )
        return
    if isinstance(value, Mapping):
        for k, v in value.items():
            assert_adr_0010_sourcing_boundaries(str(k), context=f'{context}.key')
            assert_adr_0010_sourcing_boundaries(v, context=f'{context}.{k}')
        return
    if isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            assert_adr_0010_sourcing_boundaries(item, context=context)


def assert_no_ios_sourcing_steering(surface: str, text_or_url: str) -> None:
    """Enforce Apple 3.1.1: iOS in-app surfaces must never steer Sourcing Pro buyers to web checkout."""
    if surface.strip().lower() not in ('ios_native', 'ios', 'ios_app', 'storekit'):
        return
    lower = (text_or_url or '').strip().lower()
    for forbidden in IOS_SOURCING_STEERING_TERMS:
        if forbidden in lower:
            raise SourcingComplianceError(
                'Apple 3.1.1 violation: iOS surface must not steer Sourcing Pro subscriptions to web checkout'
            )


def is_sourcing_pro_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Strict fail-closed check: requires CJ_COMMERCE_ENABLED=on, CJ_COMMERCE_SOURCING_PRO_ENABLED=on, not paused."""
    switches = CommerceSwitches.from_env(env)
    return switches.enabled and switches.sourcing_pro_enabled and not switches.new_sales_paused


def is_sample_shipping_bridge_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Requires Sourcing Pro + Logistics + sf_international supplier allowlist (fail-closed)."""
    switches = CommerceSwitches.from_env(env)
    return (
        switches.enabled
        and switches.sourcing_pro_enabled
        and switches.logistics_enabled
        and not switches.new_sales_paused
        and SUPPLIER_ID_INTERNATIONAL in switches.enabled_suppliers
    )


@dataclass(frozen=True)
class SourcingProSku:
    sku_id: str
    apple_product_id: str
    billing_cycle: SourcingBillingCycle
    price_usd_minor: int
    duration_days: int
    name_en: str
    name_zh: str
    highlighted: bool
    includes_vault_csv_export: bool = True
    includes_four_hub_playbooks: bool = True
    includes_negotiation_showcards: bool = True
    includes_sf_sample_bridge: bool = True
    includes_qc_freight_directory: bool = True

    @property
    def price_display_usd(self) -> str:
        return f'${self.price_usd_minor / 100:.2f}'

    def to_public_dict(self, *, surface: str = 'ios_native') -> dict[str, Any]:
        is_ios = surface.strip().lower() in ('ios_native', 'ios', 'ios_app', 'storekit')
        payload: dict[str, Any] = {
            'sku_id': self.sku_id,
            'apple_product_id': self.apple_product_id,
            'billing_cycle': self.billing_cycle,
            'price_usd_minor': self.price_usd_minor,
            'price_display_usd': self.price_display_usd,
            'currency': 'USD',
            'duration_days': self.duration_days,
            'name_en': self.name_en,
            'name_zh': self.name_zh,
            'highlighted': self.highlighted,
            'channel': 'apple_iap' if is_ios else 'web_checkout',
            'legal_entity': 'CN_GZ' if is_ios else 'HK',
            'apple_3_1_1_isolated': True,
            'features': {
                'vault_csv_export': self.includes_vault_csv_export,
                'four_hub_playbooks': self.includes_four_hub_playbooks,
                'negotiation_showcards': self.includes_negotiation_showcards,
                'sf_sample_bridge': self.includes_sf_sample_bridge,
                'qc_freight_directory': self.includes_qc_freight_directory,
            },
        }
        if not is_ios:
            payload['supported_web_rails'] = ['airwallex_hk', 'stripe_hk']
        return payload


SOURCING_PRO_CATALOG: tuple[SourcingProSku, ...] = (
    SourcingProSku(
        sku_id='sourcing_pro_quarterly',
        apple_product_id='space.go2china.app.sourcing.quarterly',
        billing_cycle='quarterly',
        price_usd_minor=4900,
        duration_days=90,
        name_en='G2C Sourcing Pro — Quarterly',
        name_zh='G2C 供应链买手 Pro · 季付',
        highlighted=False,
    ),
    SourcingProSku(
        sku_id='sourcing_pro_annual',
        apple_product_id='space.go2china.app.sourcing.annual',
        billing_cycle='annual',
        price_usd_minor=14900,
        duration_days=365,
        name_en='G2C Sourcing Pro — Annual',
        name_zh='G2C 供应链买手 Pro · 年付',
        highlighted=True,
    ),
)

SOURCING_PRO_BY_SKU_ID: Mapping[str, SourcingProSku] = MappingProxyType(
    {sku.sku_id: sku for sku in SOURCING_PRO_CATALOG}
)
SOURCING_PRO_BY_APPLE_PRODUCT_ID: Mapping[str, SourcingProSku] = MappingProxyType(
    {sku.apple_product_id: sku for sku in SOURCING_PRO_CATALOG}
)


def lookup_sourcing_pro_sku(identifier: str) -> SourcingProSku | None:
    clean = (identifier or '').strip()
    return SOURCING_PRO_BY_SKU_ID.get(clean) or SOURCING_PRO_BY_APPLE_PRODUCT_ID.get(clean)


@dataclass(frozen=True)
class SourcingProEntitlement:
    entitlement_id: str
    user_id: str
    sku_id: str
    apple_product_id: str
    source_channel: SourcingSourceChannel
    ledger_domain: SourcingLedgerDomain
    legal_entity: LegalEntity
    external_transaction_ref: str
    gross_amount_minor: int
    currency: str
    activated_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None
    revocation_reason: str | None = None

    def effective_status(self, now: datetime | None = None) -> SourcingEntitlementStatus:
        current = _utc_now() if now is None else _require_aware_utc(now, 'now')
        if self.revoked_at is not None:
            return 'revoked'
        if current >= self.expires_at:
            return 'expired'
        return 'active'

    def is_active(self, now: datetime | None = None) -> bool:
        return self.effective_status(now) == 'active'

    def to_public_dict(self, *, now: datetime | None = None) -> dict[str, Any]:
        sku = SOURCING_PRO_BY_SKU_ID[self.sku_id]
        return {
            'entitlement_id': self.entitlement_id,
            'sku_id': self.sku_id,
            'apple_product_id': self.apple_product_id,
            'billing_cycle': sku.billing_cycle,
            'source_channel': self.source_channel,
            'ledger_domain': self.ledger_domain,
            'legal_entity': self.legal_entity,
            'status': self.effective_status(now),
            'activated_at': self.activated_at.isoformat(),
            'expires_at': self.expires_at.isoformat(),
            'revoked_at': self.revoked_at.isoformat() if self.revoked_at else None,
            'vault_data_preserved_on_expiry': True,
            'adr_0010_boundaries': dict(ADR_0010_SOURCING_BOUNDARIES),
        }


class InMemorySourcingProStore:
    """Thread-safe idempotent Sourcing Pro entitlement store isolating Apple IAP and Web Checkout ledgers."""

    is_persistent: bool = False

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._by_id: dict[str, SourcingProEntitlement] = {}
        self._by_tx_key: dict[tuple[SourcingSourceChannel, str], str] = {}

    def activate_from_apple_iap(
        self,
        *,
        user_id: str,
        product_id_or_sku: str,
        apple_transaction_id: str,
        purchased_at: datetime,
        expires_at: datetime | None = None,
        revoked_at: datetime | None = None,
    ) -> tuple[SourcingProEntitlement, bool]:
        sku = lookup_sourcing_pro_sku(product_id_or_sku)
        if sku is None:
            raise SourcingProError(f'unknown Sourcing Pro product/sku: {product_id_or_sku!r}')
        return self._activate(
            user_id=user_id,
            sku=sku,
            source_channel='apple_iap',
            ledger_domain='apple_iap_sourcing_pro',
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
    ) -> tuple[SourcingProEntitlement, bool]:
        if legal_entity not in ('HK', 'US_NM'):
            raise SourcingComplianceError(
                f'Web Sourcing Pro checkout requires HK or US_NM entity (Apple 3.1.3(b)), got {legal_entity!r}'
            )
        sku = lookup_sourcing_pro_sku(sku_id)
        if sku is None:
            raise SourcingProError(f'unknown Sourcing Pro sku: {sku_id!r}')
        if type(gross_amount_minor) is not int or gross_amount_minor <= 0:
            raise SourcingProError('gross_amount_minor must be a positive integer')
        if currency != 'USD':
            raise SourcingProError('Sourcing Pro web checkout must settle in USD')
        return self._activate(
            user_id=user_id,
            sku=sku,
            source_channel='web_checkout',
            ledger_domain='web_sourcing_pro',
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
        sku: SourcingProSku,
        source_channel: SourcingSourceChannel,
        ledger_domain: SourcingLedgerDomain,
        legal_entity: LegalEntity,
        external_transaction_ref: str,
        gross_amount_minor: int,
        currency: str,
        activated_at: datetime,
        expires_at: datetime | None,
        revoked_at: datetime | None,
    ) -> tuple[SourcingProEntitlement, bool]:
        clean_user = (user_id or '').strip()
        clean_tx = (external_transaction_ref or '').strip()
        if not clean_user or len(clean_user) > 256:
            raise SourcingProError('invalid user_id')
        if not _SAFE_TX_REF_RE.fullmatch(clean_tx):
            raise SourcingProError('invalid external_transaction_ref')
        if not (source_channel == 'apple_iap' and _APPLE_NUMERIC_TX_RE.fullmatch(clean_tx)):
            assert_no_sensitive_data(clean_tx, context='sourcing_pro.external_transaction_ref')
        act_utc = _require_aware_utc(activated_at, 'activated_at')
        exp_utc = (
            act_utc + timedelta(days=sku.duration_days)
            if expires_at is None
            else _require_aware_utc(expires_at, 'expires_at')
        )
        if exp_utc <= act_utc:
            raise SourcingProError('expires_at must be strictly after activated_at')
        rev_utc = _require_aware_utc(revoked_at, 'revoked_at') if revoked_at is not None else None

        tx_key = (source_channel, clean_tx)
        with self._lock:
            existing_id = self._by_tx_key.get(tx_key)
            if existing_id is not None:
                existing = self._by_id[existing_id]
                if existing.user_id != clean_user or existing.sku_id != sku.sku_id:
                    raise SourcingComplianceError('transaction_ref already bound to another user or sku')
                if rev_utc is not None and existing.revoked_at is None:
                    updated = replace(existing, revoked_at=rev_utc, revocation_reason='apple_revocation')
                    self._by_id[existing_id] = updated
                    return updated, False
                return existing, False

            ent = SourcingProEntitlement(
                entitlement_id=generate_safe_opaque_id('sp', 16),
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
            self._by_id[ent.entitlement_id] = ent
            self._by_tx_key[tx_key] = ent.entitlement_id
            return ent, True

    def active_entitlement_for_user(self, user_id: str, *, now: datetime | None = None) -> SourcingProEntitlement | None:
        current = _utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._lock:
            active = [e for e in self._by_id.values() if e.user_id == user_id and e.is_active(current)]
            if not active:
                return None
            return max(active, key=lambda e: (e.expires_at, e.activated_at))

    def revoke(self, entitlement_id: str, *, reason: str = 'refunded', now: datetime | None = None) -> SourcingProEntitlement:
        stamp = _utc_now() if now is None else _require_aware_utc(now, 'now')
        clean_reason = (reason or 'refunded').strip()[:64]
        assert_no_sensitive_data(clean_reason, context='sourcing_pro.revocation_reason')
        with self._lock:
            ent = self._by_id.get(entitlement_id)
            if ent is None:
                raise LookupError('sourcing_pro_entitlement_not_found')
            updated = replace(ent, revoked_at=stamp, revocation_reason=clean_reason)
            self._by_id[entitlement_id] = updated
            return updated


# ---------------------------------------------------------------------------
# SF International Sample Shipping Bridge (reuses sf_express.py)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SampleShipmentBridgeRequest:
    origin_city: str
    destination_country: str
    weight_kg: float
    sample_category: str
    item_description: str
    declared_value_minor: int
    currency: str = 'CNY'
    sender_handover_note: str = 'Market booth or hotel front desk pickup (no room number)'
    remark: str = ''

    def to_sf_international_request(self) -> InternationalParcelRequest:
        assert_adr_0010_sourcing_boundaries(
            {
                'origin_city': self.origin_city,
                'sample_category': self.sample_category,
                'item_description': self.item_description,
                'sender_handover_note': self.sender_handover_note,
                'remark': self.remark,
            },
            context='sourcing_sample_shipment',
        )
        return InternationalParcelRequest(
            origin_city=self.origin_city,
            destination_country=self.destination_country,
            weight_kg=self.weight_kg,
            declared_category=self.sample_category,
            item_description=self.item_description,
            declared_value_minor=self.declared_value_minor,
            currency=self.currency,
            sender_handover_note=self.sender_handover_note,
            remark=self.remark,
        )


def estimate_sample_shipping_bridge(
    req: SampleShipmentBridgeRequest,
    *,
    env: Mapping[str, str] | None = None,
    sf_adapter: SfExpressAdapter | None = None,
    locale: str = 'en',
) -> dict[str, Any]:
    """Fail-closed SF International sample export bridge delegating live quotes to `sf_express.py`."""
    sf_req = req.to_sf_international_request()
    if not is_sample_shipping_bridge_enabled(env):
        raise SourcingProDisabledError('sourcing_sample_shipping_disabled')

    d_min, d_max = estimate_international_transit_days(sf_req.destination_country)
    live_quote: LogisticsQuote | None = None
    if sf_adapter is not None:
        live_quote = sf_adapter.quote_international_parcel(sf_req)
        d_min, d_max = live_quote.estimated_transit_days_min, live_quote.estimated_transit_days_max

    return {
        'supplier_id': SUPPLIER_ID_INTERNATIONAL,
        'product_type': 'parcel_export',
        'legal_entity': 'CN_GZ',
        'mor_entity': 'G2C_CN_GZ',
        'origin_city': sf_req.origin_city,
        'destination_country': sf_req.destination_country,
        'weight_kg': sf_req.weight_kg,
        'declared_category': sf_req.declared_category,
        'estimated_transit_days_min': d_min,
        'estimated_transit_days_max': d_max,
        'live_quote': live_quote.to_dict() if live_quote is not None else None,
        'adr_0010_boundaries': dict(ADR_0010_SOURCING_BOUNDARIES),
        'disclaimer': adr_0010_disclaimer(locale),
    }


# ---------------------------------------------------------------------------
# Licensed Third-Party QC Inspection (QIMA / SGS) & Compliant Freight Consolidation (L1/L2)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SourcingPartnerSpec:
    partner_id: str
    supplier_key: str
    name: str
    category: SourcingPartnerCategory
    mode: Literal['L1', 'L2']
    legal_entity: LegalEntity
    official_url: str
    affiliate_env_var: str
    affiliate_param: str
    summary_en: str
    summary_zh: str
    services: tuple[str, ...]
    g2c_endorsement: bool = False
    g2c_credit_guarantee: bool = False


SOURCING_PARTNERS: Mapping[str, SourcingPartnerSpec] = MappingProxyType({
    'qima': SourcingPartnerSpec(
        partner_id='qima',
        supplier_key='qima_affiliate',
        name='QIMA',
        category='licensed_third_party_inspection',
        mode='L1',
        legal_entity='HK',
        official_url='https://www.qima.com/',
        affiliate_env_var='CJ_AFFILIATE_QIMA_ID',
        affiliate_param='ref',
        summary_en='Licensed third-party pre-shipment quality inspection, factory audit & lab testing.',
        summary_zh='持牌第三方装运前质量检验（PSI）、工厂审核与合规实验室检测。',
        services=('pre_shipment_inspection', 'factory_audit', 'ce_fcc_rohs_lab_testing'),
    ),
    'sgs': SourcingPartnerSpec(
        partner_id='sgs',
        supplier_key='sgs_affiliate',
        name='SGS',
        category='licensed_third_party_inspection',
        mode='L1',
        legal_entity='HK',
        official_url='https://www.sgs.com/',
        affiliate_env_var='CJ_AFFILIATE_SGS_ID',
        affiliate_param='ref',
        summary_en='Global accredited inspection, verification, and CE/FCC/UL/RoHS product certification.',
        summary_zh='国际认可第三方检验检测与 CE/FCC/UL/RoHS 合规认证服务。',
        services=('product_certification', 'pre_shipment_inspection', 'chemical_safety_testing'),
    ),
    'freightos': SourcingPartnerSpec(
        partner_id='freightos',
        supplier_key='freightos_affiliate',
        name='Freightos',
        category='compliant_freight_consolidation',
        mode='L1',
        legal_entity='HK',
        official_url='https://www.freightos.com/',
        affiliate_env_var='CJ_AFFILIATE_FREIGHTOS_ID',
        affiliate_param='utm_source',
        summary_en='Compliant cross-border LCL ocean and air freight marketplace with licensed forwarders.',
        summary_zh='合规跨境海运拼箱（LCL）与空运货代比价平台，由持牌货代独立履约。',
        services=('lcl_ocean_consolidation', 'air_freight', 'customs_brokerage'),
    ),
    'flexport': SourcingPartnerSpec(
        partner_id='flexport',
        supplier_key='flexport_affiliate',
        name='Flexport',
        category='compliant_freight_consolidation',
        mode='L1',
        legal_entity='HK',
        official_url='https://www.flexport.com/',
        affiliate_env_var='CJ_AFFILIATE_FLEXPORT_ID',
        affiliate_param='utm_source',
        summary_en='Licensed international freight forwarding, consolidation & customs clearance platform.',
        summary_zh='持牌跨境物流与报关清关平台，适合批量货品正规出口与集运。',
        services=('ocean_fcl_lcl', 'air_freight', 'customs_clearance'),
    ),
})


def build_sourcing_partner_referral(
    partner_id: str,
    *,
    env: Mapping[str, str] | None = None,
    locale: str = 'en',
    hub_id: str | None = None,
) -> dict[str, Any]:
    """Build a fail-closed referral payload for QIMA / SGS / Freightos / Flexport.

    When switches or partner affiliate IDs are off/unset, degrades cleanly to a clean non-commissioned
    official URL (`affiliate_active=False`) while preserving strict ADR-0010 §5 boundary disclosures.
    """
    clean_id = (partner_id or '').strip().lower()
    spec = SOURCING_PARTNERS.get(clean_id)
    if spec is None:
        raise SourcingProError('unknown_sourcing_partner')
    normalized_hub_id: str | None = None
    if hub_id is not None:
        assert_no_sensitive_data(hub_id, context='partner_referral.hub_id')
        assert_adr_0010_sourcing_boundaries(hub_id, context='partner_referral.hub_id')
        candidate_hub = hub_id.strip().lower()
        if candidate_hub not in SOURCING_HUB_IDS:
            raise SourcingProError('invalid_sourcing_hub')
        normalized_hub_id = candidate_hub

    source_env = os.environ if env is None else env
    switches = CommerceSwitches.from_env(source_env)
    aff_id = (source_env.get(spec.affiliate_env_var) or '').strip()
    affiliate_active = (
        switches.enabled
        and switches.sourcing_pro_enabled
        and switches.affiliate_enabled
        and not switches.new_sales_paused
        and spec.supplier_key in switches.enabled_suppliers
        and bool(aff_id)
        and re.fullmatch(r'[A-Za-z0-9_-]{3,64}', aff_id) is not None
    )

    destination_url = spec.official_url
    if affiliate_active:
        parsed = urlsplit(spec.official_url)
        query = urlencode({spec.affiliate_param: aff_id})
        destination_url = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, query, ''))

    return {
        'partner_id': spec.partner_id,
        'supplier_key': spec.supplier_key,
        'name': spec.name,
        'category': spec.category,
        'mode': spec.mode,
        'legal_entity': spec.legal_entity,
        'destination_url': destination_url,
        'affiliate_active': affiliate_active,
        'services': list(spec.services),
        'summary_en': spec.summary_en,
        'summary_zh': spec.summary_zh,
        'hub_id': normalized_hub_id,
        'g2c_endorsement': False,
        'g2c_credit_guarantee': False,
        'adr_0010_boundaries': dict(ADR_0010_SOURCING_BOUNDARIES),
        'disclaimer': adr_0010_disclaimer(locale),
    }


def build_sourcing_pro_catalog_snapshot(
    *,
    surface: str = 'ios_native',
    env: Mapping[str, str] | None = None,
    locale: str = 'en',
) -> dict[str, Any]:
    """Assemble the complete Sourcing Pro catalog snapshot (plans, hubs, partners, compliance)."""
    hubs = load_all_sourcing_hubs()
    enabled = is_sourcing_pro_enabled(env)
    plans = [sku.to_public_dict(surface=surface) for sku in SOURCING_PRO_CATALOG]
    partners = [
        build_sourcing_partner_referral(pid, env=env, locale=locale)
        for pid in SOURCING_PARTNERS
    ]
    hub_summaries = [
        {
            'hub_id': doc['hub_id'],
            'adcode': doc['adcode'],
            'name': dict(doc['name']),
            'specialty': dict(doc['specialty']),
            'market_count': len(doc['markets']),
            'reviewed_on': doc['reviewed_on'],
            'review_by': doc['review_by'],
            'verification_status': doc['verification_status'],
        }
        for doc in hubs.values()
    ]
    return {
        'schema_version': 'g2c-sourcing-pro-catalog.v1',
        'enabled': enabled,
        'switch_name': SWITCH_SOURCING_PRO_ENABLED,
        'surface': surface,
        'plans': plans,
        'hubs': hub_summaries,
        'partners': partners,
        'sample_shipping_bridge_enabled': is_sample_shipping_bridge_enabled(env),
        'adr_0010_boundaries': dict(ADR_0010_SOURCING_BOUNDARIES),
        'disclaimer': adr_0010_disclaimer(locale),
    }
