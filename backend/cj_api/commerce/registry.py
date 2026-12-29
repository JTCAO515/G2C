"""Capability matrix and layered fail-closed feature switches for ADR-0018 commerce.

Every switch defaults to off ('off' / empty). Invalid values fail closed to disabled with an
audit warning. When CJ_COMMERCE_NEW_SALES_PAUSED=on (or when a master/category/supplier switch
is turned off), new sales stop immediately while post-purchase actions (order_status,
view_voucher, cancel, refund, reconcile) remain available for existing orders.
"""
from dataclasses import dataclass
import logging
import os
from typing import Literal, Mapping

LegalEntity = Literal['CN_GZ', 'HK', 'US_NM']
FulfillmentMode = Literal['L0', 'L1', 'L2', 'L3', 'L4']
ProductType = Literal[
    'esim',
    'trip_pass',
    'hotel',
    'attraction_ticket',
    'flight',
    'train',
    'transfer',
    'luggage_delivery',
    'parcel_export',
    'insurance',
    'voucher',
    'fx',
    'luggage_storage',
    'human_service',
    'local_guide',
    'sourcing_pro',
    'sourcing_inspection',
    'sourcing_freight',
]
Action = Literal[
    'search',
    'quote',
    'affiliate_redirect',
    'hold',
    'book',
    'order_status',
    'view_voucher',
    'cancel',
    'refund',
    'reconcile',
]

# Registered env switches (all mirrored in jt/workbench/server_switches.tsv; all default off).
SWITCH_ENABLED = 'CJ_COMMERCE_ENABLED'
SWITCH_NEW_SALES_PAUSED = 'CJ_COMMERCE_NEW_SALES_PAUSED'
SWITCH_AFFILIATE_ENABLED = 'CJ_COMMERCE_AFFILIATE_ENABLED'
SWITCH_ESIM_ENABLED = 'CJ_COMMERCE_ESIM_ENABLED'
SWITCH_HOTEL_ENABLED = 'CJ_COMMERCE_HOTEL_ENABLED'
SWITCH_TICKET_ENABLED = 'CJ_COMMERCE_TICKET_ENABLED'
SWITCH_TRANSPORT_ENABLED = 'CJ_COMMERCE_TRANSPORT_ENABLED'
SWITCH_LOGISTICS_ENABLED = 'CJ_COMMERCE_LOGISTICS_ENABLED'
SWITCH_VOUCHER_ENABLED = 'CJ_COMMERCE_VOUCHER_ENABLED'
SWITCH_INSURANCE_ENABLED = 'CJ_COMMERCE_INSURANCE_ENABLED'
SWITCH_HUMAN_SERVICE_ENABLED = 'CJ_COMMERCE_HUMAN_SERVICE_ENABLED'
SWITCH_TRIP_PASS_ENABLED = 'CJ_COMMERCE_TRIP_PASS_ENABLED'
SWITCH_WEB_CHECKOUT_ENABLED = 'CJ_COMMERCE_WEB_CHECKOUT_ENABLED'
SWITCH_SOURCING_PRO_ENABLED = 'CJ_COMMERCE_SOURCING_PRO_ENABLED'
SWITCH_SUPPLIERS_ENABLED = 'CJ_COMMERCE_SUPPLIERS_ENABLED'

ALL_SWITCHES = (
    SWITCH_ENABLED,
    SWITCH_NEW_SALES_PAUSED,
    SWITCH_AFFILIATE_ENABLED,
    SWITCH_ESIM_ENABLED,
    SWITCH_HOTEL_ENABLED,
    SWITCH_TICKET_ENABLED,
    SWITCH_TRANSPORT_ENABLED,
    SWITCH_LOGISTICS_ENABLED,
    SWITCH_VOUCHER_ENABLED,
    SWITCH_INSURANCE_ENABLED,
    SWITCH_HUMAN_SERVICE_ENABLED,
    SWITCH_TRIP_PASS_ENABLED,
    SWITCH_WEB_CHECKOUT_ENABLED,
    SWITCH_SOURCING_PRO_ENABLED,
    SWITCH_SUPPLIERS_ENABLED,
)

LEGAL_ENTITIES: frozenset[str] = frozenset(('CN_GZ', 'HK', 'US_NM'))
MODES: frozenset[str] = frozenset(('L0', 'L1', 'L2', 'L3', 'L4'))
NEW_SALE_ACTIONS: frozenset[Action] = frozenset((
    'search', 'quote', 'affiliate_redirect', 'hold', 'book',
))
POST_PURCHASE_ACTIONS: frozenset[Action] = frozenset((
    'order_status', 'view_voucher', 'cancel', 'refund', 'reconcile',
))

PRODUCT_CATEGORY_SWITCH: Mapping[str, str] = {
    'esim': SWITCH_ESIM_ENABLED,
    'hotel': SWITCH_HOTEL_ENABLED,
    'attraction_ticket': SWITCH_TICKET_ENABLED,
    'flight': SWITCH_TRANSPORT_ENABLED,
    'train': SWITCH_TRANSPORT_ENABLED,
    'transfer': SWITCH_TRANSPORT_ENABLED,
    'luggage_delivery': SWITCH_LOGISTICS_ENABLED,
    'parcel_export': SWITCH_LOGISTICS_ENABLED,
    'voucher': SWITCH_VOUCHER_ENABLED,
    'insurance': SWITCH_INSURANCE_ENABLED,
    'human_service': SWITCH_HUMAN_SERVICE_ENABLED,
    'fx': SWITCH_AFFILIATE_ENABLED,
    'luggage_storage': SWITCH_AFFILIATE_ENABLED,
    'local_guide': SWITCH_AFFILIATE_ENABLED,
    'sourcing_pro': SWITCH_SOURCING_PRO_ENABLED,
    'sourcing_inspection': SWITCH_SOURCING_PRO_ENABLED,
    'sourcing_freight': SWITCH_SOURCING_PRO_ENABLED,
}

_MODES_OFF_ON = frozenset(('off', 'on'))
_audit = logging.getLogger('cj_usage.audit')


@dataclass(frozen=True)
class CapabilityKey:
    supplier: str
    product: ProductType
    channel: str
    legal_entity: LegalEntity


@dataclass(frozen=True)
class CapabilityRule:
    mode: FulfillmentMode
    mor_entity: str
    allowed_actions: frozenset[Action]
    note: str = ''


_L1_ACTIONS: frozenset[Action] = frozenset(('affiliate_redirect',))
_L2_ACTIONS: frozenset[Action] = frozenset((
    'search', 'quote', 'hold', 'book',
    'order_status', 'view_voucher', 'cancel', 'refund', 'reconcile',
))
_L3_ACTIONS: frozenset[Action] = _L2_ACTIONS
_L4_ACTIONS: frozenset[Action] = frozenset((
    'quote', 'hold', 'book',
    'order_status', 'view_voucher', 'cancel', 'refund', 'reconcile',
))

# ADR-0018 capability matrix: (supplier, product, channel, legal_entity) -> rule.
# US_NM intentionally excludes direct resale of forward airfare/hotel principal (CST/SOT guard).
DEFAULT_CAPABILITY_MATRIX: Mapping[CapabilityKey, CapabilityRule] = {
    # HK — primary international commerce & acquiring hub.
    CapabilityKey('esim_access', 'esim', 'ios_native', 'HK'): CapabilityRule(
        'L3', 'G2C_HK', _L3_ACTIONS, 'Short-cycle digital eSIM resale under HK entity',
    ),
    CapabilityKey('esim_access', 'esim', 'web_checkout', 'HK'): CapabilityRule(
        'L3', 'G2C_HK', _L3_ACTIONS, 'Web checkout eSIM resale under HK entity (Airwallex/Stripe HK)',
    ),
    CapabilityKey('airalo', 'esim', 'ios_native', 'HK'): CapabilityRule(
        'L3', 'G2C_HK', _L3_ACTIONS, 'Secondary eSIM resale supplier',
    ),
    CapabilityKey('alphacomm', 'esim', 'ios_native', 'HK'): CapabilityRule(
        'L2', 'Alphacomm', _L2_ACTIONS, 'Supplier-hosted MoR eSIM slot',
    ),
    CapabilityKey('nuitee_liteapi', 'hotel', 'ios_native', 'HK'): CapabilityRule(
        'L2', 'Nuitee', _L2_ACTIONS, 'Hosted Payment SDK hotel MoR sweet spot',
    ),
    CapabilityKey('mozio', 'transfer', 'ios_native', 'HK'): CapabilityRule(
        'L2', 'Mozio', _L2_ACTIONS, 'Airport transfer L2/L3 slot',
    ),
    CapabilityKey('klook', 'transfer', 'ios_native', 'HK'): CapabilityRule(
        'L2', 'Klook', _L2_ACTIONS, 'Klook airport transfers L2 slot',
    ),
    CapabilityKey('cover_genius', 'insurance', 'ios_native', 'HK'): CapabilityRule(
        'L2', 'Cover Genius', _L2_ACTIONS, 'Embedded travel insurance slot',
    ),
    CapabilityKey('safetywing', 'insurance', 'ios_native', 'HK'): CapabilityRule(
        'L2', 'SafetyWing', _L2_ACTIONS, 'Embedded travel medical/nomad insurance slot',
    ),
    CapabilityKey('travelpayouts', 'attraction_ticket', 'in_app_safari', 'HK'): CapabilityRule(
        'L1', 'Travelpayouts partner', _L1_ACTIONS,
    ),
    CapabilityKey('travelpayouts', 'hotel', 'in_app_safari', 'HK'): CapabilityRule(
        'L1', 'Travelpayouts partner', _L1_ACTIONS,
    ),
    CapabilityKey('tripcom_affiliate', 'flight', 'in_app_safari', 'HK'): CapabilityRule(
        'L1', 'Trip.com', _L1_ACTIONS,
    ),
    CapabilityKey('tripcom_affiliate', 'hotel', 'in_app_safari', 'HK'): CapabilityRule(
        'L1', 'Trip.com', _L1_ACTIONS,
    ),
    CapabilityKey('tripcom_affiliate', 'train', 'in_app_safari', 'HK'): CapabilityRule(
        'L1', 'Trip.com', _L1_ACTIONS,
    ),
    CapabilityKey('tripcom_affiliate', 'attraction_ticket', 'in_app_safari', 'HK'): CapabilityRule(
        'L1', 'Trip.com', _L1_ACTIONS,
    ),
    CapabilityKey('klook_affiliate', 'attraction_ticket', 'in_app_safari', 'HK'): CapabilityRule(
        'L1', 'Klook', _L1_ACTIONS,
    ),
    CapabilityKey('viator_affiliate', 'attraction_ticket', 'in_app_safari', 'HK'): CapabilityRule(
        'L1', 'Viator', _L1_ACTIONS,
    ),
    CapabilityKey('12go_affiliate', 'train', 'in_app_safari', 'HK'): CapabilityRule(
        'L1', '12Go', _L1_ACTIONS,
    ),
    CapabilityKey('wise_affiliate', 'fx', 'in_app_safari', 'HK'): CapabilityRule(
        'L1', 'Wise', _L1_ACTIONS,
    ),
    CapabilityKey('bounce_affiliate', 'luggage_storage', 'in_app_safari', 'HK'): CapabilityRule(
        'L1', 'Bounce', _L1_ACTIONS,
    ),
    CapabilityKey('g2c_sourcing_pro', 'sourcing_pro', 'web_checkout', 'HK'): CapabilityRule(
        'L3', 'G2C_HK', _L3_ACTIONS, 'China Sourcing Pro Web SaaS subscription (Airwallex/Stripe HK; Apple 3.1.3(b))',
    ),
    CapabilityKey('qima_affiliate', 'sourcing_inspection', 'in_app_safari', 'HK'): CapabilityRule(
        'L1', 'QIMA', _L1_ACTIONS, 'Licensed third-party QC inspection referral (ADR-0010 §5: zero G2C endorsement)',
    ),
    CapabilityKey('sgs_affiliate', 'sourcing_inspection', 'in_app_safari', 'HK'): CapabilityRule(
        'L1', 'SGS', _L1_ACTIONS, 'Licensed third-party QC & CE/FCC/RoHS lab testing referral (ADR-0010 §5)',
    ),
    CapabilityKey('freightos_affiliate', 'sourcing_freight', 'in_app_safari', 'HK'): CapabilityRule(
        'L1', 'Freightos', _L1_ACTIONS, 'Compliant cross-border LCL/air freight consolidation referral (ADR-0010 §5)',
    ),
    CapabilityKey('flexport_affiliate', 'sourcing_freight', 'in_app_safari', 'HK'): CapabilityRule(
        'L1', 'Flexport', _L1_ACTIONS, 'Compliant cross-border freight forwarding referral (ADR-0010 §5)',
    ),
    # CN_GZ — mainland compliant entity (licensed payment split only, zero unlicensed bundling).
    CapabilityKey('sf_express_domestic', 'luggage_delivery', 'ios_native', 'CN_GZ'): CapabilityRule(
        'L3', 'G2C_CN_GZ', _L3_ACTIONS, 'Same-city/cross-city hotel-airport luggage delivery',
    ),
    CapabilityKey('sf_international', 'parcel_export', 'ios_native', 'CN_GZ'): CapabilityRule(
        'L3', 'G2C_CN_GZ', _L3_ACTIONS, 'International parcel shipping home',
    ),
    CapabilityKey('tongcheng_hopegoo', 'hotel', 'in_app_safari', 'CN_GZ'): CapabilityRule(
        'L1', 'HopeGoo', _L1_ACTIONS,
    ),
    CapabilityKey('tongcheng_hopegoo', 'hotel', 'ios_native', 'CN_GZ'): CapabilityRule(
        'L2', 'HopeGoo', _L2_ACTIONS, 'Tongcheng / HopeGoo CN_GZ hotel API slot',
    ),
    CapabilityKey('ctrip_ttd', 'attraction_ticket', 'ios_native', 'CN_GZ'): CapabilityRule(
        'L2', 'Trip.com Group', _L2_ACTIONS,
    ),
    CapabilityKey('ctrip_ttd', 'transfer', 'ios_native', 'CN_GZ'): CapabilityRule(
        'L2', 'Trip.com Group', _L2_ACTIONS, 'Ctrip TTD airport transfers L2 slot',
    ),
    CapabilityKey('meituan_affiliate', 'local_guide', 'in_app_safari', 'CN_GZ'): CapabilityRule(
        'L1', 'Meituan', _L1_ACTIONS,
    ),
    CapabilityKey('douyin_affiliate', 'local_guide', 'in_app_safari', 'CN_GZ'): CapabilityRule(
        'L1', 'Douyin', _L1_ACTIONS,
    ),
    CapabilityKey('local_direct', 'voucher', 'ios_native', 'CN_GZ'): CapabilityRule(
        'L4', 'Direct Merchant (Licensed Split)', _L4_ACTIONS, 'Pilot city direct-contract voucher',
    ),
    CapabilityKey('creatrip_deposit', 'voucher', 'ios_native', 'CN_GZ'): CapabilityRule(
        'L4', 'Direct Merchant (Licensed Split)', _L4_ACTIONS, 'Pilot city experience reservation deposit slot',
    ),
    CapabilityKey('g2c_concierge', 'human_service', 'off_app_invoice', 'CN_GZ'): CapabilityRule(
        'L4', 'G2C_CN_GZ', _L4_ACTIONS, 'Per-visit escort/business assistance fee; zero hospital kickbacks',
    ),
    # US_NM — sandbox/transitional entity (L1 affiliate and short-cycle eSIM only).
    CapabilityKey('esim_access', 'esim', 'ios_native', 'US_NM'): CapabilityRule(
        'L3', 'G2C_US_NM', _L3_ACTIONS, 'Short-cycle eSIM fallback only',
    ),
    CapabilityKey('esim_access', 'esim', 'web_checkout', 'US_NM'): CapabilityRule(
        'L3', 'G2C_US_NM', _L3_ACTIONS, 'Transitional web checkout short-cycle eSIM fallback only',
    ),
    CapabilityKey('travelpayouts', 'attraction_ticket', 'in_app_safari', 'US_NM'): CapabilityRule(
        'L1', 'Travelpayouts partner', _L1_ACTIONS,
    ),
    CapabilityKey('tripcom_affiliate', 'flight', 'in_app_safari', 'US_NM'): CapabilityRule(
        'L1', 'Trip.com', _L1_ACTIONS,
    ),
    CapabilityKey('g2c_sourcing_pro', 'sourcing_pro', 'web_checkout', 'US_NM'): CapabilityRule(
        'L3', 'G2C_US_NM', _L3_ACTIONS, 'Transitional web checkout Sourcing Pro SaaS fallback only',
    ),
}


def is_multi_worker_runtime(env: Mapping[str, str] | None = None) -> bool:
    """Return True when runtime env configures >1 HTTP worker processes (fail-closed guard for in-memory stores)."""
    source = os.environ if env is None else env
    for key in ('CJ_API_PROCESSES', 'CJ_WEB_WORKERS', 'WEB_CONCURRENCY', 'UVICORN_WORKERS'):
        raw = (source.get(key) or '').strip()
        if raw.isdigit() and int(raw) > 1:
            return True
    return False


def _switch_on(env: Mapping[str, str], name: str) -> bool:
    raw = env.get(name, 'off')
    if raw not in _MODES_OFF_ON:
        _audit.warning('COMMERCE_SWITCH_INVALID name=%s value_length=%d mode=off', name, len(raw))
        return False
    return raw == 'on'


def _enabled_suppliers(env: Mapping[str, str]) -> frozenset[str]:
    raw = env.get(SWITCH_SUPPLIERS_ENABLED)
    if raw is None or not raw.strip():
        return frozenset()
    tokens = [part.strip() for part in raw.split(',')]
    if any(not token or not token.replace('_', '').replace('-', '').isalnum() for token in tokens):
        _audit.warning('COMMERCE_SUPPLIERS_SWITCH_INVALID count=%d mode=empty', len(tokens))
        return frozenset()
    return frozenset(tokens)


@dataclass(frozen=True)
class CommerceSwitches:
    """Snapshot of layered commerce switches (default: everything off / fail-closed)."""
    enabled: bool = False
    new_sales_paused: bool = False
    affiliate_enabled: bool = False
    esim_enabled: bool = False
    hotel_enabled: bool = False
    ticket_enabled: bool = False
    transport_enabled: bool = False
    logistics_enabled: bool = False
    voucher_enabled: bool = False
    insurance_enabled: bool = False
    human_service_enabled: bool = False
    trip_pass_enabled: bool = False
    web_checkout_enabled: bool = False
    sourcing_pro_enabled: bool = False
    enabled_suppliers: frozenset[str] = frozenset()

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> 'CommerceSwitches':
        source = os.environ if env is None else env
        return cls(
            enabled=_switch_on(source, SWITCH_ENABLED),
            new_sales_paused=_switch_on(source, SWITCH_NEW_SALES_PAUSED),
            affiliate_enabled=_switch_on(source, SWITCH_AFFILIATE_ENABLED),
            esim_enabled=_switch_on(source, SWITCH_ESIM_ENABLED),
            hotel_enabled=_switch_on(source, SWITCH_HOTEL_ENABLED),
            ticket_enabled=_switch_on(source, SWITCH_TICKET_ENABLED),
            transport_enabled=_switch_on(source, SWITCH_TRANSPORT_ENABLED),
            logistics_enabled=_switch_on(source, SWITCH_LOGISTICS_ENABLED),
            voucher_enabled=_switch_on(source, SWITCH_VOUCHER_ENABLED),
            insurance_enabled=_switch_on(source, SWITCH_INSURANCE_ENABLED),
            human_service_enabled=_switch_on(source, SWITCH_HUMAN_SERVICE_ENABLED),
            trip_pass_enabled=_switch_on(source, SWITCH_TRIP_PASS_ENABLED),
            web_checkout_enabled=_switch_on(source, SWITCH_WEB_CHECKOUT_ENABLED),
            sourcing_pro_enabled=_switch_on(source, SWITCH_SOURCING_PRO_ENABLED),
            enabled_suppliers=_enabled_suppliers(source),
        )

    def category_enabled(self, product: str) -> bool:
        switch_name = PRODUCT_CATEGORY_SWITCH.get(product)
        if switch_name is None:
            return False
        mapping = {
            SWITCH_AFFILIATE_ENABLED: self.affiliate_enabled,
            SWITCH_ESIM_ENABLED: self.esim_enabled,
            SWITCH_HOTEL_ENABLED: self.hotel_enabled,
            SWITCH_TICKET_ENABLED: self.ticket_enabled,
            SWITCH_TRANSPORT_ENABLED: self.transport_enabled,
            SWITCH_LOGISTICS_ENABLED: self.logistics_enabled,
            SWITCH_VOUCHER_ENABLED: self.voucher_enabled,
            SWITCH_INSURANCE_ENABLED: self.insurance_enabled,
            SWITCH_HUMAN_SERVICE_ENABLED: self.human_service_enabled,
            SWITCH_SOURCING_PRO_ENABLED: self.sourcing_pro_enabled,
        }
        return mapping.get(switch_name, False)

    def new_sales_allowed(self, supplier: str, product: str, *, is_affiliate: bool = False) -> bool:
        if not self.enabled or self.new_sales_paused:
            return False
        if supplier not in self.enabled_suppliers:
            return False
        if is_affiliate:
            if PRODUCT_CATEGORY_SWITCH.get(product) == SWITCH_SOURCING_PRO_ENABLED:
                return self.affiliate_enabled and self.sourcing_pro_enabled
            return self.affiliate_enabled
        return self.category_enabled(product)

    def public_summary(self) -> dict[str, object]:
        """Non-sensitive status snapshot for capability endpoints."""
        return {
            'enabled': self.enabled,
            'new_sales_paused': self.new_sales_paused,
            'categories': {
                'affiliate': self.enabled and self.affiliate_enabled,
                'esim': self.enabled and self.esim_enabled,
                'hotel': self.enabled and self.hotel_enabled,
                'attraction_ticket': self.enabled and self.ticket_enabled,
                'transport': self.enabled and self.transport_enabled,
                'logistics': self.enabled and self.logistics_enabled,
                'voucher': self.enabled and self.voucher_enabled,
                'insurance': self.enabled and self.insurance_enabled,
                'human_service': self.enabled and self.human_service_enabled,
                'trip_pass': self.enabled and self.trip_pass_enabled,
                'web_checkout': self.enabled and self.web_checkout_enabled,
                'sourcing_pro': self.enabled and self.sourcing_pro_enabled,
            },
            'enabled_supplier_count': len(self.enabled_suppliers),
        }


class CapabilityRegistry:
    """Resolves allowed actions for (supplier, product, channel, legal_entity)."""

    def __init__(self, matrix: Mapping[CapabilityKey, CapabilityRule] | None = None):
        self._matrix = DEFAULT_CAPABILITY_MATRIX if matrix is None else dict(matrix)

    def lookup(
        self,
        supplier: str,
        product: ProductType,
        channel: str,
        legal_entity: LegalEntity,
    ) -> CapabilityRule | None:
        return self._matrix.get(CapabilityKey(supplier, product, channel, legal_entity))

    def allowed_actions(
        self,
        supplier: str,
        product: ProductType,
        channel: str,
        legal_entity: LegalEntity,
        *,
        switches: CommerceSwitches | None = None,
        has_existing_order: bool = False,
    ) -> frozenset[Action]:
        rule = self.lookup(supplier, product, channel, legal_entity)
        if rule is None:
            return frozenset()
        active_switches = CommerceSwitches.from_env() if switches is None else switches
        allowed: set[Action] = set()
        if has_existing_order:
            allowed.update(rule.allowed_actions & POST_PURCHASE_ACTIONS)
        is_affiliate = rule.mode == 'L1'
        if active_switches.new_sales_allowed(supplier, product, is_affiliate=is_affiliate):
            allowed.update(rule.allowed_actions & NEW_SALE_ACTIONS)
        return frozenset(allowed)

    def is_action_allowed(
        self,
        supplier: str,
        product: ProductType,
        channel: str,
        legal_entity: LegalEntity,
        action: Action,
        *,
        switches: CommerceSwitches | None = None,
        has_existing_order: bool = False,
    ) -> bool:
        return action in self.allowed_actions(
            supplier,
            product,
            channel,
            legal_entity,
            switches=switches,
            has_existing_order=has_existing_order,
        )
