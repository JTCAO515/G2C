"""Three-ledger accounting service enforcing ADR-0018 section 5.3 immutability invariants.

1. cj_commerce_orders             — traveler order ledger (referenced for gross order totals & legal_entity)
2. cj_commerce_commission_ledger  — partner earnings ledger (STRICTLY APPEND-ONLY; reversals write
                                    negative adjustment entries with adjustment_ref pointing to the
                                    original entry; in-place updates/deletes are forbidden)
3. cj_commerce_settlement_batches — bank receipt ledger (tracks FX, fees, net received, statement_ref)

Reconciliation always lists `non_withdrawable_credit` separately from cash commissions so
non-withdrawable supplier rebates/credits can never inflate withdrawable revenue.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import re
import secrets
from typing import Any, Literal, Mapping, Protocol, Sequence

from ..orders.pii_guard import generate_safe_opaque_id
from ..registry import LegalEntity

CommissionStatus = Literal['estimated', 'locked', 'payable', 'reversed', 'non_withdrawable_credit']
COMMISSION_STATUSES: frozenset[str] = frozenset((
    'estimated', 'locked', 'payable', 'reversed', 'non_withdrawable_credit',
))
_SUB_ID_RE = re.compile(r'^[0-9a-f]{16,64}$')
_CURRENCY_RE = re.compile(r'^[A-Z]{3}$')


class ImmutableLedgerError(RuntimeError):
    """Raised on any attempt to mutate or delete an existing commission ledger entry."""


class DuplicateStatementRefError(ValueError):
    """Raised when a settlement batch statement_ref has already been booked."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _new_entry_id() -> str:
    return generate_safe_opaque_id('cl', 16)


def _new_batch_id() -> str:
    return generate_safe_opaque_id('sb', 16)


@dataclass(frozen=True)
class CommissionEntry:
    entry_id: str
    order_id: str
    contract_version: str
    sub_id: str | None
    eligible_base_minor: int
    currency: str
    expected_commission_minor: int
    confirmed_commission_minor: int | None
    status: CommissionStatus
    adjustment_ref: str | None
    created_at: datetime


@dataclass(frozen=True)
class SettlementBatch:
    batch_id: str
    receiving_entity: LegalEntity
    payout_channel: str
    gross_payout_minor: int
    currency: str
    fx_rate: Decimal
    bank_fee_minor: int
    net_received_minor: int
    statement_ref: str
    reconciled_at: datetime | None
    created_at: datetime


ReconciliationStatus = Literal['balanced', 'variance', 'pending_external_reconciliation']


@dataclass(frozen=True)
class ReconciliationSummary:
    currency: str
    receiving_entity: LegalEntity | None
    orders_gross_minor: int
    commission_estimated_minor: int
    commission_locked_minor: int
    commission_payable_minor: int
    commission_reversed_minor: int
    commission_confirmed_cash_minor: int
    non_withdrawable_credit_minor: int
    settlement_gross_minor: int
    settlement_bank_fee_minor: int
    settlement_net_received_minor: int
    variance_minor: int
    settlement_batches_count: int = 0
    reconciled_batches_count: int = 0
    reconciliation_status: ReconciliationStatus = 'pending_external_reconciliation'


class LedgerStore(Protocol):
    def insert_commission(self, entry: CommissionEntry) -> CommissionEntry: ...
    def get_commission(self, entry_id: str) -> CommissionEntry | None: ...
    def list_commissions(
        self,
        *,
        order_id: str | None = None,
        currency: str | None = None,
        legal_entity: LegalEntity | None = None,
    ) -> Sequence[CommissionEntry]: ...
    def insert_settlement(self, batch: SettlementBatch) -> SettlementBatch: ...
    def list_settlements(
        self,
        *,
        currency: str | None = None,
        receiving_entity: LegalEntity | None = None,
    ) -> Sequence[SettlementBatch]: ...


class InMemoryLedgerStore:
    def __init__(self, *, order_entities: Mapping[str, LegalEntity] | None = None) -> None:
        self._commissions: dict[str, CommissionEntry] = {}
        self._settlements: dict[str, SettlementBatch] = {}
        self._statement_refs: set[str] = set()
        self._order_entities: dict[str, LegalEntity] = dict(order_entities or {})

    def register_order_entity(self, order_id: str, legal_entity: LegalEntity) -> None:
        if legal_entity not in ('CN_GZ', 'HK', 'US_NM'):
            raise ValueError(f'unsupported legal_entity: {legal_entity}')
        self._order_entities[order_id] = legal_entity

    def insert_commission(self, entry: CommissionEntry) -> CommissionEntry:
        if entry.entry_id in self._commissions:
            raise ImmutableLedgerError(f'commission entry {entry.entry_id} already exists')
        self._commissions[entry.entry_id] = entry
        return entry

    def get_commission(self, entry_id: str) -> CommissionEntry | None:
        return self._commissions.get(entry_id)

    def list_commissions(
        self,
        *,
        order_id: str | None = None,
        currency: str | None = None,
        legal_entity: LegalEntity | None = None,
    ) -> Sequence[CommissionEntry]:
        rows = list(self._commissions.values())
        if order_id is not None:
            rows = [r for r in rows if r.order_id == order_id]
        if currency is not None:
            rows = [r for r in rows if r.currency == currency]
        if legal_entity is not None:
            filtered: list[CommissionEntry] = []
            for r in rows:
                entity = self._order_entities.get(r.order_id)
                if entity is None:
                    raise ValueError(f'legal_entity unknown for order_id: {r.order_id}')
                if entity == legal_entity:
                    filtered.append(r)
            rows = filtered
        return tuple(rows)

    def insert_settlement(self, batch: SettlementBatch) -> SettlementBatch:
        if batch.statement_ref in self._statement_refs:
            raise DuplicateStatementRefError(f'statement_ref already recorded: {batch.statement_ref}')
        self._statement_refs.add(batch.statement_ref)
        self._settlements[batch.batch_id] = batch
        return batch

    def list_settlements(
        self,
        *,
        currency: str | None = None,
        receiving_entity: LegalEntity | None = None,
    ) -> Sequence[SettlementBatch]:
        rows = list(self._settlements.values())
        if currency is not None:
            rows = [r for r in rows if r.currency == currency]
        if receiving_entity is not None:
            rows = [r for r in rows if r.receiving_entity == receiving_entity]
        return tuple(rows)


class PostgresLedgerStore:
    """PostgreSQL store targeting migration 0078 tables on a caller-managed connection."""

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def insert_commission(self, entry: CommissionEntry) -> CommissionEntry:
        with self._conn.cursor() as cur:
            cur.execute(
                'INSERT INTO public.cj_commerce_commission_ledger ('
                'entry_id, order_id, contract_version, sub_id, eligible_base_minor, currency, '
                'expected_commission_minor, confirmed_commission_minor, status, adjustment_ref, created_at'
                ') VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)',
                (
                    entry.entry_id,
                    entry.order_id,
                    entry.contract_version,
                    entry.sub_id,
                    entry.eligible_base_minor,
                    entry.currency,
                    entry.expected_commission_minor,
                    entry.confirmed_commission_minor,
                    entry.status,
                    entry.adjustment_ref,
                    entry.created_at,
                ),
            )
        return entry

    def get_commission(self, entry_id: str) -> CommissionEntry | None:
        with self._conn.cursor() as cur:
            cur.execute(
                'SELECT entry_id, order_id, contract_version, sub_id, eligible_base_minor, currency, '
                'expected_commission_minor, confirmed_commission_minor, status, adjustment_ref, created_at '
                'FROM public.cj_commerce_commission_ledger WHERE entry_id = %s',
                (entry_id,),
            )
            row = cur.fetchone()
        return None if row is None else _row_to_commission(row)

    def list_commissions(
        self,
        *,
        order_id: str | None = None,
        currency: str | None = None,
        legal_entity: LegalEntity | None = None,
    ) -> Sequence[CommissionEntry]:
        clauses: list[str] = []
        params: list[Any] = []
        join = ''
        if legal_entity is not None:
            join = ' JOIN public.cj_commerce_orders o ON o.order_id = c.order_id'
            clauses.append('o.legal_entity = %s')
            params.append(legal_entity)
        if order_id is not None:
            clauses.append('c.order_id = %s')
            params.append(order_id)
        if currency is not None:
            clauses.append('c.currency = %s')
            params.append(currency)
        where = (' WHERE ' + ' AND '.join(clauses)) if clauses else ''
        with self._conn.cursor() as cur:
            cur.execute(
                'SELECT c.entry_id, c.order_id, c.contract_version, c.sub_id, c.eligible_base_minor, c.currency, '
                'c.expected_commission_minor, c.confirmed_commission_minor, c.status, c.adjustment_ref, c.created_at '
                f'FROM public.cj_commerce_commission_ledger c{join}{where} ORDER BY c.created_at ASC',
                tuple(params),
            )
            rows = cur.fetchall()
        return tuple(_row_to_commission(row) for row in rows)

    def insert_settlement(self, batch: SettlementBatch) -> SettlementBatch:
        with self._conn.cursor() as cur:
            cur.execute(
                'INSERT INTO public.cj_commerce_settlement_batches ('
                'batch_id, receiving_entity, payout_channel, gross_payout_minor, currency, '
                'fx_rate, bank_fee_minor, net_received_minor, statement_ref, reconciled_at, created_at'
                ') VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)',
                (
                    batch.batch_id,
                    batch.receiving_entity,
                    batch.payout_channel,
                    batch.gross_payout_minor,
                    batch.currency,
                    batch.fx_rate,
                    batch.bank_fee_minor,
                    batch.net_received_minor,
                    batch.statement_ref,
                    batch.reconciled_at,
                    batch.created_at,
                ),
            )
        return batch

    def list_settlements(
        self,
        *,
        currency: str | None = None,
        receiving_entity: LegalEntity | None = None,
    ) -> Sequence[SettlementBatch]:
        clauses: list[str] = []
        params: list[Any] = []
        if currency is not None:
            clauses.append('currency = %s')
            params.append(currency)
        if receiving_entity is not None:
            clauses.append('receiving_entity = %s')
            params.append(receiving_entity)
        where = (' WHERE ' + ' AND '.join(clauses)) if clauses else ''
        with self._conn.cursor() as cur:
            cur.execute(
                'SELECT batch_id, receiving_entity, payout_channel, gross_payout_minor, currency, '
                'fx_rate, bank_fee_minor, net_received_minor, statement_ref, reconciled_at, created_at '
                f'FROM public.cj_commerce_settlement_batches{where} ORDER BY created_at ASC',
                tuple(params),
            )
            rows = cur.fetchall()
        return tuple(_row_to_settlement(row) for row in rows)


def _row_to_commission(row: tuple[Any, ...]) -> CommissionEntry:
    return CommissionEntry(
        entry_id=row[0],
        order_id=row[1],
        contract_version=row[2],
        sub_id=row[3],
        eligible_base_minor=int(row[4]),
        currency=row[5],
        expected_commission_minor=int(row[6]),
        confirmed_commission_minor=None if row[7] is None else int(row[7]),
        status=row[8],
        adjustment_ref=row[9],
        created_at=row[10],
    )


def _row_to_settlement(row: tuple[Any, ...]) -> SettlementBatch:
    return SettlementBatch(
        batch_id=row[0],
        receiving_entity=row[1],
        payout_channel=row[2],
        gross_payout_minor=int(row[3]),
        currency=row[4],
        fx_rate=Decimal(str(row[5])),
        bank_fee_minor=int(row[6]),
        net_received_minor=int(row[7]),
        statement_ref=row[8],
        reconciled_at=row[9],
        created_at=row[10],
    )


def _validate_currency(currency: str) -> None:
    if not _CURRENCY_RE.fullmatch(currency):
        raise ValueError('currency must be 3 uppercase ISO letters')


def _validate_sub_id(sub_id: str | None) -> None:
    if sub_id is not None and not _SUB_ID_RE.fullmatch(sub_id):
        raise ValueError('sub_id must be an anonymous lowercase hex digest (16-64 chars)')


class LedgerService:
    """High-level three-ledger service enforcing append-only reversals and credit separation."""

    def __init__(self, store: LedgerStore) -> None:
        self._store = store

    def list_order_commissions(
        self,
        order_id: str,
        *,
        currency: str | None = None,
    ) -> Sequence[CommissionEntry]:
        """Return all append-only commission and reversal entries recorded for an order."""
        if not order_id:
            raise ValueError('order_id is required')
        if currency is not None:
            _validate_currency(currency)
        return self._store.list_commissions(order_id=order_id, currency=currency)

    def record_commission_entry(
        self,
        *,
        order_id: str,
        contract_version: str,
        eligible_base_minor: int,
        currency: str,
        expected_commission_minor: int,
        status: CommissionStatus = 'estimated',
        confirmed_commission_minor: int | None = None,
        sub_id: str | None = None,
        adjustment_ref: str | None = None,
        now: datetime | None = None,
    ) -> CommissionEntry:
        if status not in COMMISSION_STATUSES:
            raise ValueError(f'invalid commission status: {status}')
        if status == 'reversed':
            raise ValueError('use reverse_commission_entry to append negative reversal entries')
        if adjustment_ref is not None:
            raise ValueError('only reversed entries may carry adjustment_ref')
        if not order_id or not contract_version:
            raise ValueError('order_id and contract_version are required')
        _validate_currency(currency)
        _validate_sub_id(sub_id)
        if type(eligible_base_minor) is not int or type(expected_commission_minor) is not int:
            raise ValueError('minor amounts must be integers')
        if confirmed_commission_minor is not None and type(confirmed_commission_minor) is not int:
            raise ValueError('confirmed_commission_minor must be an integer or None')
        if eligible_base_minor < 0 or expected_commission_minor < 0:
            raise ValueError('non-reversal commission entries must use non-negative amounts')
        if confirmed_commission_minor is not None and confirmed_commission_minor < 0:
            raise ValueError('non-reversal confirmed_commission_minor must be non-negative')
        stamp = _utc_now() if now is None else now
        entry = CommissionEntry(
            entry_id=_new_entry_id(),
            order_id=order_id,
            contract_version=contract_version,
            sub_id=sub_id,
            eligible_base_minor=eligible_base_minor,
            currency=currency,
            expected_commission_minor=expected_commission_minor,
            confirmed_commission_minor=confirmed_commission_minor,
            status=status,
            adjustment_ref=adjustment_ref,
            created_at=stamp,
        )
        return self._store.insert_commission(entry)

    def reverse_commission_entry(
        self,
        original_entry_id: str,
        *,
        expected_reversal_minor: int | None = None,
        confirmed_reversal_minor: int | None = None,
        eligible_base_delta_minor: int | None = None,
        contract_version: str | None = None,
        now: datetime | None = None,
    ) -> CommissionEntry:
        """Append a negative reversal entry referencing original_entry_id; never mutates history."""
        original = self._store.get_commission(original_entry_id)
        if original is None:
            raise LookupError(f'original commission entry not found: {original_entry_id}')
        if original.status == 'reversed':
            raise ValueError('cannot reverse an already-reversed negative adjustment entry')
        exp_abs = original.expected_commission_minor if expected_reversal_minor is None else expected_reversal_minor
        base_abs = original.eligible_base_minor if eligible_base_delta_minor is None else eligible_base_delta_minor
        if type(exp_abs) is not int or exp_abs < 0 or type(base_abs) is not int or base_abs < 0:
            raise ValueError('reversal magnitudes must be non-negative integers')
        if exp_abs > original.expected_commission_minor:
            raise ValueError('reversal exceeds original expected commission')
        if base_abs > original.eligible_base_minor:
            raise ValueError('reversal exceeds original eligible base')
        prior_reversals = [
            row for row in self._store.list_commissions(order_id=original.order_id, currency=original.currency)
            if row.status == 'reversed' and row.adjustment_ref == original.entry_id
        ]
        prior_exp = sum(-row.expected_commission_minor for row in prior_reversals)
        prior_base = sum(-row.eligible_base_minor for row in prior_reversals)
        if prior_exp + exp_abs > original.expected_commission_minor:
            raise ValueError('cumulative reversals exceed original expected commission')
        if prior_base + base_abs > original.eligible_base_minor:
            raise ValueError('cumulative reversals exceed original eligible base')
        if confirmed_reversal_minor is not None:
            if original.confirmed_commission_minor is None:
                raise ValueError(
                    'cannot specify confirmed_reversal_minor when original entry has no confirmed commission'
                )
            if type(confirmed_reversal_minor) is not int or confirmed_reversal_minor < 0:
                raise ValueError('confirmed_reversal_minor must be a non-negative integer')
            prior_conf = sum(-(row.confirmed_commission_minor or 0) for row in prior_reversals)
            if prior_conf + confirmed_reversal_minor > original.confirmed_commission_minor:
                raise ValueError('cumulative reversals exceed original confirmed commission')
            conf_neg: int | None = -confirmed_reversal_minor
        elif original.confirmed_commission_minor is not None:
            remaining_exp = original.expected_commission_minor - prior_exp
            if exp_abs < remaining_exp:
                raise ValueError('confirmed_reversal_minor is required for partial reversal of a confirmed entry')
            prior_conf = sum(-(row.confirmed_commission_minor or 0) for row in prior_reversals)
            remaining_conf = original.confirmed_commission_minor - prior_conf
            if remaining_conf < 0:
                raise ValueError('cumulative reversals exceed original confirmed commission')
            conf_neg = -remaining_conf
        else:
            conf_neg = None
        stamp = _utc_now() if now is None else now
        reversal = CommissionEntry(
            entry_id=_new_entry_id(),
            order_id=original.order_id,
            contract_version=original.contract_version if contract_version is None else contract_version,
            sub_id=original.sub_id,
            eligible_base_minor=-base_abs,
            currency=original.currency,
            expected_commission_minor=-exp_abs,
            confirmed_commission_minor=conf_neg,
            status='reversed',
            adjustment_ref=original.entry_id,
            created_at=stamp,
        )
        return self._store.insert_commission(reversal)

    def update_commission_entry(self, entry_id: str, **_: Any) -> None:
        raise ImmutableLedgerError(
            f'commission entry {entry_id} is append-only; append a reversal entry instead'
        )

    def delete_commission_entry(self, entry_id: str) -> None:
        raise ImmutableLedgerError(
            f'commission entry {entry_id} cannot be deleted; append a reversal entry instead'
        )

    def record_settlement_batch(
        self,
        *,
        receiving_entity: LegalEntity,
        payout_channel: str,
        gross_payout_minor: int,
        currency: str,
        fx_rate: Decimal | str = Decimal('1.00000000'),
        bank_fee_minor: int = 0,
        net_received_minor: int | None = None,
        statement_ref: str,
        reconciled_at: datetime | None = None,
        now: datetime | None = None,
    ) -> SettlementBatch:
        if receiving_entity not in ('CN_GZ', 'HK', 'US_NM'):
            raise ValueError(f'unsupported receiving_entity: {receiving_entity}')
        if not payout_channel or len(payout_channel) > 64:
            raise ValueError('invalid payout_channel')
        if not statement_ref or len(statement_ref) > 128:
            raise ValueError('invalid statement_ref')
        _validate_currency(currency)
        try:
            rate = Decimal(str(fx_rate))
        except (InvalidOperation, ValueError) as exc:
            raise ValueError('fx_rate must be a finite positive decimal') from exc
        if not rate.is_finite() or rate <= 0:
            raise ValueError('fx_rate must be a finite positive decimal')
        if type(gross_payout_minor) is not int or gross_payout_minor < 0:
            raise ValueError('gross_payout_minor must be a non-negative integer')
        if type(bank_fee_minor) is not int or bank_fee_minor < 0:
            raise ValueError('bank_fee_minor must be a non-negative integer')
        computed_net = gross_payout_minor - bank_fee_minor if net_received_minor is None else net_received_minor
        if type(computed_net) is not int or computed_net < 0:
            raise ValueError('net_received_minor must be a non-negative integer')
        stamp = _utc_now() if now is None else now
        batch = SettlementBatch(
            batch_id=_new_batch_id(),
            receiving_entity=receiving_entity,
            payout_channel=payout_channel,
            gross_payout_minor=gross_payout_minor,
            currency=currency,
            fx_rate=rate,
            bank_fee_minor=bank_fee_minor,
            net_received_minor=computed_net,
            statement_ref=statement_ref,
            reconciled_at=reconciled_at,
            created_at=stamp,
        )
        return self._store.insert_settlement(batch)

    def reconcile_summary(
        self,
        *,
        currency: str,
        orders_gross_minor: int = 0,
        receiving_entity: LegalEntity | None = None,
        legal_entity: LegalEntity | None = None,
    ) -> ReconciliationSummary:
        """Compute three-ledger variance while isolating non_withdrawable_credit and entity scope."""
        _validate_currency(currency)
        if receiving_entity is not None and legal_entity is not None and receiving_entity != legal_entity:
            raise ValueError('legal_entity must match receiving_entity when both are specified')
        entity_filter = legal_entity if legal_entity is not None else receiving_entity
        entries = self._store.list_commissions(currency=currency, legal_entity=entity_filter)
        batches = self._store.list_settlements(currency=currency, receiving_entity=entity_filter)

        status_by_id: dict[str, CommissionStatus] = {entry.entry_id: entry.status for entry in entries}
        estimated = 0
        locked = 0
        payable = 0
        reversed_total = 0
        non_withdrawable = 0
        confirmed_cash = 0

        for entry in entries:
            effective = (
                entry.confirmed_commission_minor
                if entry.confirmed_commission_minor is not None
                else entry.expected_commission_minor
            )
            if entry.status == 'non_withdrawable_credit':
                # Always isolated from withdrawable cash commission reconciliation.
                non_withdrawable += effective
                continue
            if entry.status == 'estimated':
                estimated += entry.expected_commission_minor
            elif entry.status == 'locked':
                locked += effective
                confirmed_cash += effective
            elif entry.status == 'payable':
                payable += effective
                confirmed_cash += effective
            elif entry.status == 'reversed':
                orig_status = status_by_id.get(entry.adjustment_ref or '')
                if orig_status is None:
                    raise ValueError(
                        f'reversal entry {entry.entry_id} references missing original {entry.adjustment_ref}'
                    )
                reversed_total += effective
                if orig_status == 'non_withdrawable_credit':
                    non_withdrawable += effective
                elif orig_status == 'estimated':
                    estimated += entry.expected_commission_minor
                elif orig_status in ('locked', 'payable'):
                    confirmed_cash += effective
                else:
                    raise ValueError(
                        f'unexpected original status for reversal {entry.entry_id}: {orig_status}'
                    )

        gross_payout = sum(b.gross_payout_minor for b in batches)
        bank_fee = sum(b.bank_fee_minor for b in batches)
        net_received = sum(b.net_received_minor for b in batches)
        variance = net_received - confirmed_cash
        batches_count = len(batches)
        reconciled_count = sum(1 for b in batches if b.reconciled_at is not None)
        if variance != 0:
            reconciliation_status: ReconciliationStatus = 'variance'
        elif (
            batches_count == 0
            or reconciled_count < batches_count
            or (
                confirmed_cash == 0
                and net_received == 0
                and (orders_gross_minor > 0 or estimated != 0 or non_withdrawable != 0)
            )
        ):
            # Never certify 0 == 0 as balanced when external partner statements / settlement batches are absent.
            reconciliation_status = 'pending_external_reconciliation'
        else:
            reconciliation_status = 'balanced'

        return ReconciliationSummary(
            currency=currency,
            receiving_entity=entity_filter,
            orders_gross_minor=orders_gross_minor,
            commission_estimated_minor=estimated,
            commission_locked_minor=locked,
            commission_payable_minor=payable,
            commission_reversed_minor=reversed_total,
            commission_confirmed_cash_minor=confirmed_cash,
            non_withdrawable_credit_minor=non_withdrawable,
            settlement_gross_minor=gross_payout,
            settlement_bank_fee_minor=bank_fee,
            settlement_net_received_minor=net_received,
            variance_minor=variance,
            settlement_batches_count=batches_count,
            reconciled_batches_count=reconciled_count,
            reconciliation_status=reconciliation_status,
        )
