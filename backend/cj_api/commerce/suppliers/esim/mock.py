"""Deterministic sandbox Mock eSIM adapter (explicit sandbox/test mode only).

Supports simulating:
  - success (valid synthetic LPA + Apple universal install URL)
  - timeout_unknown (raises SupplierTimeoutUnknownError; later reconciled via get_order_status)
  - activation_failed (returns failed status or raises SupplierActivationFailedError)
  - insufficient_balance (raises SupplierInsufficientBalanceError)
  - non_withdrawable_credit balance tracking and exact-bucket refunds
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import threading
from typing import Callable, Literal

from .base import (
    CreditType,
    DEFAULT_ESIM_COMPATIBILITY,
    EsimOffer,
    EsimOrderStatusResult,
    EsimProvisionResult,
    EsimRefundResult,
    EsimSupplierAdapter,
    SupplierInsufficientBalanceError,
    SupplierNotConfiguredError,
    SupplierOfferNotFoundError,
    SupplierTimeoutUnknownError,
    build_apple_universal_install_url,
    filter_offers,
    utc_now,
    validate_lpa_activation_code,
)

MockScenario = Literal['success', 'timeout_unknown', 'activation_failed', 'insufficient_balance']
_QUOTE_TTL = timedelta(minutes=20)


@dataclass(frozen=True)
class _MockCatalogItem:
    offer_id: str
    name: str
    data_gb: float
    days: int
    price_minor: int
    currency: str
    roaming_exit_region: str
    credit_type: CreditType


DEFAULT_MOCK_CATALOG: tuple[_MockCatalogItem, ...] = (
    _MockCatalogItem(
        offer_id='mock-cn-7d-5gb-hk',
        name='China 5GB 7 Days Standard Roaming eSIM (HK Exit)',
        data_gb=5.0,
        days=7,
        price_minor=1290,
        currency='USD',
        roaming_exit_region='HK',
        credit_type='non_withdrawable_credit',
    ),
    _MockCatalogItem(
        offer_id='mock-cn-15d-10gb-sg',
        name='China 10GB 15 Days Standard Roaming eSIM (SG Exit)',
        data_gb=10.0,
        days=15,
        price_minor=2490,
        currency='USD',
        roaming_exit_region='SG',
        credit_type='cash',
    ),
    _MockCatalogItem(
        offer_id='mock-cn-30d-20gb-hk',
        name='China 20GB 30 Days Standard Roaming eSIM (HK Exit)',
        data_gb=20.0,
        days=30,
        price_minor=3990,
        currency='USD',
        roaming_exit_region='HK',
        credit_type='non_withdrawable_credit',
    ),
)


@dataclass
class _MockOrderRecord:
    supplier_order_id: str
    order_id: str
    offer: _MockCatalogItem
    status: str  # 'confirmed', 'unknown', 'failed', 'refunded'
    lpa_code: str | None
    install_url: str | None
    iccid: str | None
    unknown_resolution: Literal['confirmed', 'failed', 'not_found', 'still_unknown'] = 'confirmed'


class MockEsimAdapter(EsimSupplierAdapter):
    """Deterministic sandbox adapter — strictly forbidden unless sandbox_enabled=True."""

    def __init__(
        self,
        *,
        sandbox_enabled: bool = False,
        supplier_id: str = 'esim_access',
        mode: Literal['L2', 'L3'] = 'L3',
        mor_entity: str = 'G2C_HK',
        initial_cash_balance_minor: int = 50000,
        initial_non_withdrawable_credit_minor: int = 20000,
        default_scenario: MockScenario = 'success',
        supports_client_ref_lookup: bool = True,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        if not sandbox_enabled:
            raise SupplierNotConfiguredError('MockEsimAdapter requires explicit sandbox_enabled=True')
        self.supplier_id = supplier_id
        self.mode = mode
        self.mor_entity = mor_entity
        self._balances: dict[CreditType, int] = {
            'cash': initial_cash_balance_minor,
            'non_withdrawable_credit': initial_non_withdrawable_credit_minor,
        }
        self._default_scenario: MockScenario = default_scenario
        self._supports_client_ref_lookup = supports_client_ref_lookup
        self._scenario_by_offer: dict[str, MockScenario] = {}
        self._scenario_by_key: dict[str, MockScenario] = {}
        self._unknown_verdict: dict[str, Literal['confirmed', 'failed', 'not_found', 'still_unknown']] = {}
        self._orders: dict[str, _MockOrderRecord] = {}
        self._results_by_key: dict[str, EsimProvisionResult] = {}
        self._timeout_by_key: dict[str, str] = {}
        self._lock = threading.Lock()
        self._clock = clock
        self.provision_call_count = 0

    @property
    def cash_balance_minor(self) -> int:
        with self._lock:
            return self._balances['cash']

    @property
    def non_withdrawable_credit_minor(self) -> int:
        with self._lock:
            return self._balances['non_withdrawable_credit']

    def set_offer_scenario(self, offer_id: str, scenario: MockScenario) -> None:
        with self._lock:
            self._scenario_by_offer[offer_id] = scenario

    def set_key_scenario(self, idempotency_key: str, scenario: MockScenario) -> None:
        with self._lock:
            self._scenario_by_key[idempotency_key] = scenario

    def set_unknown_resolution(
        self,
        supplier_order_id: str,
        verdict: Literal['confirmed', 'failed', 'not_found', 'still_unknown'],
    ) -> None:
        with self._lock:
            self._unknown_verdict[supplier_order_id] = verdict

    def _to_offer(self, item: _MockCatalogItem, *, now: datetime) -> EsimOffer:
        return EsimOffer(
            offer_id=item.offer_id,
            supplier_id=self.supplier_id,
            mode=self.mode,
            mor_entity=self.mor_entity,
            name=item.name,
            data_gb=item.data_gb,
            days=item.days,
            price_minor=item.price_minor,
            currency=item.currency,
            roaming_exit_region=item.roaming_exit_region,
            coverage_regions=('CN',),
            network_note='Sandbox offer for deterministic testing (standard international roaming).',
            credit_type=item.credit_type,
            compatibility=DEFAULT_ESIM_COMPATIBILITY,
            quoted_at=now,
            expires_at=now + _QUOTE_TTL,
            cancellation_summary='Full refund before activation in sandbox mode.',
            verified_status='unknown',
            verified_source=None,
            verified_at=None,
        )

    def _find_item(self, offer_id: str) -> _MockCatalogItem:
        for item in DEFAULT_MOCK_CATALOG:
            if item.offer_id == offer_id:
                return item
        raise SupplierOfferNotFoundError(f'mock offer not found: {offer_id}')

    def _deterministic_ids(self, idempotency_key: str) -> tuple[str, str, str]:
        digest = hashlib.sha256(f'{self.supplier_id}:{idempotency_key}'.encode('utf-8')).hexdigest().upper()
        supplier_order_id = f'MOCK-{digest[:12]}'
        matching_id = f'MATCH-{digest[12:24]}'
        lpa = validate_lpa_activation_code(f'LPA:1$smdp.sandbox.invalid${matching_id}')
        iccid = '8985200' + str(int(digest[24:36], 16))[:12].zfill(12)
        return supplier_order_id, lpa, iccid

    def search_offers(
        self,
        *,
        days: int,
        data_gb_min: float,
        currency: str = 'USD',
        exit_region: str | None = None,
    ) -> list[EsimOffer]:
        now = self._clock().astimezone(timezone.utc)
        offers = [self._to_offer(item, now=now) for item in DEFAULT_MOCK_CATALOG]
        return filter_offers(offers, days=days, data_gb_min=data_gb_min, currency=currency, exit_region=exit_region)

    def quote_offer(self, offer_id: str, *, currency: str = 'USD') -> EsimOffer:
        item = self._find_item(offer_id)
        if item.currency != currency.strip().upper():
            raise SupplierOfferNotFoundError(f'mock offer {offer_id} unavailable in {currency}')
        return self._to_offer(item, now=self._clock().astimezone(timezone.utc))

    def provision_order(
        self,
        order_id: str,
        offer_id: str,
        idempotency_key: str,
    ) -> EsimProvisionResult:
        if not idempotency_key or not order_id or not offer_id:
            raise ValueError('order_id, offer_id, and idempotency_key are required')
        with self._lock:
            if idempotency_key in self._results_by_key:
                return self._results_by_key[idempotency_key]
            if idempotency_key in self._timeout_by_key:
                prior_sid = self._timeout_by_key[idempotency_key]
                raise SupplierTimeoutUnknownError(
                    f'mock timeout after submit (idempotent replay); reconcile supplier_order_id={prior_sid}',
                    supplier_order_id=prior_sid,
                )
            self.provision_call_count += 1
            item = self._find_item(offer_id)
            scenario = self._scenario_by_key.get(
                idempotency_key,
                self._scenario_by_offer.get(offer_id, self._default_scenario),
            )
            supplier_order_id, lpa, iccid = self._deterministic_ids(idempotency_key)
            install_url = build_apple_universal_install_url(lpa)

            if scenario == 'insufficient_balance' or self._balances[item.credit_type] < item.price_minor:
                raise SupplierInsufficientBalanceError(
                    f'mock insufficient {item.credit_type} balance'
                )

            if scenario == 'activation_failed':
                record = _MockOrderRecord(
                    supplier_order_id=supplier_order_id,
                    order_id=order_id,
                    offer=item,
                    status='failed',
                    lpa_code=None,
                    install_url=None,
                    iccid=None,
                )
                self._orders[supplier_order_id] = record
                result = EsimProvisionResult(
                    supplier_id=self.supplier_id,
                    supplier_order_id=supplier_order_id,
                    order_id=order_id,
                    status='failed',
                    roaming_exit_region=item.roaming_exit_region,
                    credit_type=item.credit_type,
                    credit_used_minor=0,
                    currency=item.currency,
                    compatibility=DEFAULT_ESIM_COMPATIBILITY,
                    raw_status='ACTIVATION_FAILED',
                    error_code='MOCK_ACTIVATION_FAILED',
                )
                self._results_by_key[idempotency_key] = result
                return result

            # Reserve balance for both confirmed and ambiguous UNKNOWN submissions.
            self._balances[item.credit_type] -= item.price_minor

            if scenario == 'timeout_unknown':
                record = _MockOrderRecord(
                    supplier_order_id=supplier_order_id,
                    order_id=order_id,
                    offer=item,
                    status='unknown',
                    lpa_code=lpa,
                    install_url=install_url,
                    iccid=iccid,
                    unknown_resolution=self._unknown_verdict.get(supplier_order_id, 'confirmed'),
                )
                self._orders[supplier_order_id] = record
                self._timeout_by_key[idempotency_key] = supplier_order_id
                raise SupplierTimeoutUnknownError(
                    f'mock timeout after submit; reconcile supplier_order_id={supplier_order_id}',
                    supplier_order_id=supplier_order_id,
                )

            record = _MockOrderRecord(
                supplier_order_id=supplier_order_id,
                order_id=order_id,
                offer=item,
                status='confirmed',
                lpa_code=lpa,
                install_url=install_url,
                iccid=iccid,
            )
            self._orders[supplier_order_id] = record
            result = EsimProvisionResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                order_id=order_id,
                status='confirmed',
                lpa_activation_code=lpa,
                apple_universal_install_url=install_url,
                iccid=iccid,
                roaming_exit_region=item.roaming_exit_region,
                credit_type=item.credit_type,
                credit_used_minor=item.price_minor,
                currency=item.currency,
                compatibility=DEFAULT_ESIM_COMPATIBILITY,
                raw_status='GOT_RESOURCE',
            )
            self._results_by_key[idempotency_key] = result
            return result

    def get_order_status(self, supplier_order_id: str) -> EsimOrderStatusResult:
        with self._lock:
            record = self._orders.get(supplier_order_id)
            if record is None:
                return EsimOrderStatusResult(
                    supplier_id=self.supplier_id,
                    supplier_order_id=supplier_order_id,
                    verdict='not_found',
                    activation_status='not_found',
                )
            if record.status == 'unknown':
                verdict = self._unknown_verdict.get(supplier_order_id, record.unknown_resolution)
                if verdict == 'confirmed':
                    record.status = 'confirmed'
                    return EsimOrderStatusResult(
                        supplier_id=self.supplier_id,
                        supplier_order_id=supplier_order_id,
                        verdict='confirmed',
                        activation_status='issued',
                        lpa_activation_code=record.lpa_code,
                        apple_universal_install_url=record.install_url,
                        iccid=record.iccid,
                        data_remaining_mb=int(record.offer.data_gb * 1024),
                        credit_type=record.offer.credit_type,
                    )
                if verdict in ('failed', 'not_found'):
                    record.status = 'failed'
                    self._balances[record.offer.credit_type] += record.offer.price_minor
                    return EsimOrderStatusResult(
                        supplier_id=self.supplier_id,
                        supplier_order_id=supplier_order_id,
                        verdict=verdict,
                        activation_status='failed',
                        credit_type=record.offer.credit_type,
                    )
                return EsimOrderStatusResult(
                    supplier_id=self.supplier_id,
                    supplier_order_id=supplier_order_id,
                    verdict='still_unknown',
                    activation_status='pending',
                    credit_type=record.offer.credit_type,
                )
            if record.status == 'confirmed':
                return EsimOrderStatusResult(
                    supplier_id=self.supplier_id,
                    supplier_order_id=supplier_order_id,
                    verdict='confirmed',
                    activation_status='issued',
                    lpa_activation_code=record.lpa_code,
                    apple_universal_install_url=record.install_url,
                    iccid=record.iccid,
                    data_remaining_mb=int(record.offer.data_gb * 1024),
                    credit_type=record.offer.credit_type,
                )
            return EsimOrderStatusResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                verdict='failed',
                activation_status=record.status,
                credit_type=record.offer.credit_type,
            )

    def lookup_order_by_client_reference(
        self,
        *,
        order_id: str,
        idempotency_key: str,
    ) -> EsimOrderStatusResult | None:
        if not self._supports_client_ref_lookup:
            return None
        matched_sid: str | None = None
        with self._lock:
            if idempotency_key in self._timeout_by_key:
                matched_sid = self._timeout_by_key[idempotency_key]
            elif idempotency_key in self._results_by_key:
                matched_sid = self._results_by_key[idempotency_key].supplier_order_id
            else:
                for sid, record in self._orders.items():
                    if record.order_id == order_id:
                        matched_sid = sid
                        break
        if matched_sid is not None:
            return self.get_order_status(matched_sid)
        return EsimOrderStatusResult(
            supplier_id=self.supplier_id,
            supplier_order_id='',
            verdict='not_found',
            activation_status='not_found',
        )

    def cancel_or_refund(self, supplier_order_id: str) -> EsimRefundResult:
        with self._lock:
            record = self._orders.get(supplier_order_id)
            if record is None:
                return EsimRefundResult(
                    supplier_id=self.supplier_id,
                    supplier_order_id=supplier_order_id,
                    status='rejected',
                    refunded_amount_minor=0,
                    currency='USD',
                    reason='Mock supplier order not found.',
                )
            if record.status == 'refunded':
                return EsimRefundResult(
                    supplier_id=self.supplier_id,
                    supplier_order_id=supplier_order_id,
                    status='refunded',
                    refunded_amount_minor=record.offer.price_minor,
                    currency=record.offer.currency,
                    credit_type=record.offer.credit_type,
                    reason='Already refunded.',
                )
            if record.status == 'failed':
                return EsimRefundResult(
                    supplier_id=self.supplier_id,
                    supplier_order_id=supplier_order_id,
                    status='cancelled',
                    refunded_amount_minor=0,
                    currency=record.offer.currency,
                    credit_type=record.offer.credit_type,
                    reason='Order had already failed before debit.',
                )
            record.status = 'refunded'
            self._balances[record.offer.credit_type] += record.offer.price_minor
            return EsimRefundResult(
                supplier_id=self.supplier_id,
                supplier_order_id=supplier_order_id,
                status='refunded',
                refunded_amount_minor=record.offer.price_minor,
                currency=record.offer.currency,
                credit_type=record.offer.credit_type,
                reason=f'Refunded to {record.offer.credit_type} sandbox balance.',
            )
