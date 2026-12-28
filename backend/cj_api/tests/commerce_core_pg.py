"""Migration 0078_commerce_core PostgreSQL verification (ADR-0018 Wave C1, #3628).

Runs on a fresh private Unix-socket cluster with restricted roles cj_m1_runtime and
cj_local_cleanup. Verifies:
  - up -> idempotency, CHECK constraints, RLS cross-account isolation, append-only ledger
  - settlement batch isolation from runtime/cleanup roles
  - anonymous affiliate click inserts
  - account erasure de-link preserving anonymous statutory financial rows + re-link refusal
  - down refused while data exists, then clean down -> up on an empty DB
"""
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

import psycopg

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'scripts'))
import migrate  # noqa: E402
import pg_suites  # noqa: E402

from cj_api.commerce.affiliate.router import AffiliateClickRecord, PostgresClickRecorder  # noqa: E402
from cj_api.commerce.ledger.service import (  # noqa: E402
    LedgerService,
    PostgresLedgerStore,
)
from cj_api.commerce.orders.cleanup import CommerceOrdersHook  # noqa: E402
from cj_api.commerce.orders.repository import (  # noqa: E402
    CreateOrderCommand,
    IdempotencyConflictError,
    PostgresOrderRepository,
)
from cj_api.commerce.orders.state_machine import (  # noqa: E402
    BlindRetryForbiddenError,
    OrderStatus,
    PaymentNotConfirmationError,
)
from cj_api.commerce.receipts.expense_export import (  # noqa: E402
    PostgresExpenseReceiptRepository,
    generate_expense_receipt,
)
from cj_api.commerce.suppliers.experiences.creatrip_deposit import (  # noqa: E402
    PostgresExperienceDepositRepository,
    issue_experience_deposit,
)
from cj_cleanup.coordinator import Coordinator  # noqa: E402
from cj_cleanup.core import Denied, digest, encode  # noqa: E402
from cj_cleanup.hooks_v1_1 import Selection  # noqa: E402
from cj_cleanup.registry import freeze  # noqa: E402
from cj_cleanup.store import Store as CleanupStore  # noqa: E402

NOW = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
ALICE = 'local:https://local.g2c.invalid:m4-synthetic-demo-aaaaaaaaaaaa'
BOB = 'local:https://local.g2c.invalid:m4-synthetic-demo-bbbbbbbbbbbb'


def expect_pg_error(fn, *sqlstates):
    try:
        fn()
    except psycopg.Error as exc:
        assert exc.sqlstate in sqlstates, (sqlstates, exc.sqlstate, str(exc)[:200])
        return
    raise AssertionError(f'expected psycopg error in {sqlstates}')


def run_against_config(config):
    owner = lambda: psycopg.connect(**config)
    runtime = lambda: psycopg.connect(**dict(config, user='cj_m1_runtime'))
    cleanup_conn = lambda: psycopg.connect(**dict(config, user='cj_local_cleanup'))

    migrations = migrate.load()
    latest = migrations[-1]['version']
    assert latest >= 78

    # 1. Verify down -> up cleanly when empty.
    tables = (
        'cj_commerce_orders',
        'cj_commerce_commission_ledger',
        'cj_commerce_settlement_batches',
        'cj_commerce_affiliate_clicks',
    )
    with owner() as conn:
        conn.autocommit = True
        migrate.down(conn, migrations, 77)
        for tbl in tables:
            assert conn.execute(f"SELECT to_regclass('public.{tbl}')").fetchone()[0] is None
        migrate.up(conn, migrations, latest)
        for tbl in tables:
            assert conn.execute(f"SELECT to_regclass('public.{tbl}')").fetchone()[0] is not None
    print('PASS empty down -> up round-trip')

    # 2. Runtime operations: create, idempotency, PAID!=CONFIRMED, UNKNOWN block, cross-account RLS.
    with runtime() as conn:
        conn.execute("SELECT set_config('cj.message_scope', %s, false)", (ALICE,))
        repo = PostgresOrderRepository(conn)
        cmd = CreateOrderCommand(
            client_request_id='pg-req-alice-1',
            user_id=ALICE,
            subject='alice-sub',
            legal_entity='HK',
            mode='L3',
            mor_entity='G2C_HK',
            supplier_id='esim_access',
            product_type='esim',
            gross_amount_minor=1990,
            currency='USD',
            disclosure_snapshot={'actual_seller': 'G2C_HK', 'is_partner': True},
            entitlement_payload={'plan_code': 'CN-7D-10GB'},
            trip_id='trip-alice',
        )
        order, created = repo.create_order(cmd, now=NOW)
        assert created is True
        replay, created2 = repo.create_order(cmd, now=NOW)
        assert created2 is False and replay.order_id == order.order_id
        try:
            repo.create_order(CreateOrderCommand(**{**cmd.__dict__, 'gross_amount_minor': 999}), now=NOW)
        except IdempotencyConflictError:
            pass
        else:
            raise AssertionError('expected IdempotencyConflictError')

        order = repo.transition_order(order.order_id, OrderStatus.PAYMENT_PENDING, now=NOW)
        order = repo.transition_order(order.order_id, OrderStatus.PAID, now=NOW)
        try:
            repo.transition_order(order.order_id, OrderStatus.CONFIRMED, now=NOW)
        except PaymentNotConfirmationError:
            pass
        else:
            raise AssertionError('expected PaymentNotConfirmationError')

        order = repo.attempt_booking(order.order_id, now=NOW)
        order = repo.transition_order(order.order_id, OrderStatus.UNKNOWN, now=NOW)
        try:
            repo.attempt_booking(order.order_id, now=NOW)
        except BlindRetryForbiddenError:
            pass
        else:
            raise AssertionError('expected BlindRetryForbiddenError')

        order = repo.reconcile_unknown_order(order.order_id, 'confirmed', supplier_order_id='SUP-PG-1', now=NOW)
        assert order.is_confirmed

        # Append-only commission ledger + negative reversal entry.
        ledger = LedgerService(PostgresLedgerStore(conn))
        c1 = ledger.record_commission_entry(
            order_id=order.order_id,
            contract_version='esim-2026-v1',
            eligible_base_minor=1990,
            currency='USD',
            expected_commission_minor=300,
            confirmed_commission_minor=300,
            status='payable',
            sub_id='abcdef0123456789' * 2,
            now=NOW,
        )
        c_rev = ledger.reverse_commission_entry(
            c1.entry_id,
            expected_reversal_minor=100,
            confirmed_reversal_minor=100,
            eligible_base_delta_minor=500,
            now=NOW,
        )
        assert c_rev.adjustment_ref == c1.entry_id and c_rev.confirmed_commission_minor == -100

        # Non-withdrawable credit + reversal must never pollute confirmed cash.
        c_credit = ledger.record_commission_entry(
            order_id=order.order_id,
            contract_version='esim-2026-v1',
            eligible_base_minor=500,
            currency='USD',
            expected_commission_minor=100,
            confirmed_commission_minor=100,
            status='non_withdrawable_credit',
            now=NOW,
        )
        ledger.reverse_commission_entry(c_credit.entry_id, now=NOW)

        # Entity-filtered commission list on PG joins cj_commerce_orders.legal_entity.
        assert len(PostgresLedgerStore(conn).list_commissions(currency='USD', legal_entity='HK')) == 4
        assert len(PostgresLedgerStore(conn).list_commissions(currency='USD', legal_entity='US_NM')) == 0

        # Anonymous affiliate click insert.
        PostgresClickRecorder(conn).record(
            AffiliateClickRecord(
                click_id='ac_' + '1' * 32,
                sub_id='abcdef0123456789' * 2,
                partner_id='klook',
                product_type='attraction_ticket',
                destination_url_hash=sha256(b'https://www.klook.com/').hexdigest(),
                affiliate_active=False,
                created_at=NOW,
            )
        )
        conn.commit()
    print('PASS runtime order lifecycle, idempotency, commission append/reverse, entity filter, anonymous click')

    # 3. Runtime permission negatives (cross-account RLS, no DELETE/TRUNCATE, no settlement access).
    with runtime() as conn:
        conn.execute("SELECT set_config('cj.message_scope', %s, false)", (BOB,))
        assert conn.execute('SELECT count(*) FROM public.cj_commerce_orders').fetchone()[0] == 0
        assert conn.execute('SELECT count(*) FROM public.cj_commerce_commission_ledger').fetchone()[0] == 0
        expect_pg_error(lambda: conn.execute('DELETE FROM public.cj_commerce_orders'), '42501')
        conn.rollback()
        conn.execute("SELECT set_config('cj.message_scope', %s, false)", (ALICE,))
        expect_pg_error(lambda: conn.execute("UPDATE public.cj_commerce_commission_ledger SET status='payable'"), '42501')
        conn.rollback()
        conn.execute("SELECT set_config('cj.message_scope', %s, false)", (ALICE,))
        expect_pg_error(lambda: conn.execute('DELETE FROM public.cj_commerce_commission_ledger'), '42501')
        conn.rollback()
        conn.execute("SELECT set_config('cj.message_scope', %s, false)", (ALICE,))
        expect_pg_error(lambda: conn.execute('SELECT * FROM public.cj_commerce_settlement_batches'), '42501')
        conn.rollback()
        expect_pg_error(lambda: conn.execute('TRUNCATE public.cj_commerce_orders'), '42501')
    print('PASS runtime RLS isolation and privilege negatives')

    # 4. Owner-level immutability & CHECK/trigger constraints & settlement batch.
    with owner() as conn:
        expect_pg_error(lambda: conn.execute("UPDATE public.cj_commerce_commission_ledger SET status='estimated'"), '42501')
        conn.rollback()
        expect_pg_error(lambda: conn.execute('DELETE FROM public.cj_commerce_commission_ledger'), '42501')
        conn.rollback()
        expect_pg_error(lambda: conn.execute('TRUNCATE public.cj_commerce_commission_ledger'), '42501')
        conn.rollback()
        expect_pg_error(
            lambda: conn.execute(
                "INSERT INTO public.cj_commerce_commission_ledger("
                "entry_id, order_id, contract_version, eligible_base_minor, currency, expected_commission_minor, status"
                ") VALUES (%s, %s, 'v1', 100, 'USD', 10, 'reversed')",
                ('cl_' + '9' * 32, order.order_id),
            ),
            '23514',
        )
        conn.rollback()
        expect_pg_error(
            lambda: conn.execute(
                "INSERT INTO public.cj_commerce_commission_ledger("
                "entry_id, order_id, contract_version, eligible_base_minor, currency, expected_commission_minor, status"
                ") VALUES (%s, %s, 'v1', -100, 'USD', 10, 'estimated')",
                ('cl_' + '7' * 32, order.order_id),
            ),
            '23514',
        )
        conn.rollback()
        expect_pg_error(
            lambda: conn.execute(
                "INSERT INTO public.cj_commerce_commission_ledger("
                "entry_id, order_id, contract_version, eligible_base_minor, currency, expected_commission_minor, "
                "status, adjustment_ref"
                ") VALUES (%s, %s, 'v1', -10, 'EUR', -5, 'reversed', %s)",
                ('cl_' + '6' * 32, order.order_id, c1.entry_id),
            ),
            '23514',
        )
        conn.rollback()
        expect_pg_error(
            lambda: conn.execute(
                "INSERT INTO public.cj_commerce_commission_ledger("
                "entry_id, order_id, contract_version, eligible_base_minor, currency, expected_commission_minor, "
                "status, adjustment_ref"
                ") VALUES (%s, %s, 'v1', -10, 'USD', -5, 'reversed', %s)",
                ('cl_' + '5' * 32, order.order_id, c_rev.entry_id),
            ),
            '23514',
        )
        conn.rollback()
        expect_pg_error(
            lambda: conn.execute(
                "INSERT INTO public.cj_commerce_orders("
                "order_id, client_request_id, user_id, legal_entity, mode, mor_entity, supplier_id, product_type,"
                "gross_amount_minor, currency, payment_status, fulfillment_status"
                ") VALUES (%s, 'bad-confirmed', %s, 'HK', 'L3', 'G2C_HK', 'esim_access', 'esim',"
                "1000, 'USD', 'UNPAID', 'CONFIRMED')",
                ('co_' + '8' * 32, ALICE),
            ),
            '23514',
        )
        conn.rollback()
        LedgerService(PostgresLedgerStore(conn)).record_settlement_batch(
            receiving_entity='HK',
            payout_channel='stripe_hk',
            gross_payout_minor=200,
            currency='USD',
            fx_rate=Decimal('1.00000000'),
            bank_fee_minor=15,
            statement_ref='PG-STMT-001',
            reconciled_at=NOW,
            now=NOW,
        )
        conn.commit()
    print('PASS append-only trigger, CHECK constraints, adjustment_ref trigger and settlement batch')

    # 5. Account erasure hook (cj_local_cleanup): requires retirement fence, de-links orders +
    # experience_deposits + expense_receipts while keeping anonymous statutory financial rows.
    with runtime() as conn:
        conn.execute("SELECT set_config('cj.message_scope', %s, false)", (ALICE,))
        dep_order, _ = PostgresOrderRepository(conn).create_order(
            CreateOrderCommand(
                client_request_id='pg-req-alice-deposit-1',
                user_id=ALICE,
                subject='alice-sub',
                legal_entity='CN_GZ',
                mode='L4',
                mor_entity='G2C_CN_GZ',
                supplier_id='creatrip_deposit',
                product_type='voucher',
                gross_amount_minor=50000,
                currency='CNY',
                disclosure_snapshot={'actual_seller': 'Pilot Tailor'},
                entitlement_payload={'experience_type': 'tailor_24h'},
            ),
            now=NOW,
        )
        issued_dep = issue_experience_deposit(
            order_id=dep_order.order_id,
            user_id=ALICE,
            experience_type='tailor_24h',
            merchant_id='mch_tailor_gz',
            city='Guangzhou',
            total_amount_minor=50000,
            deposit_amount_minor=5000,
            currency='CNY',
            reservation_slot_at=NOW,
            voucher_code='112233',
            now=NOW,
        )
        PostgresExperienceDepositRepository(conn).save(issued_dep.record)
        receipt = generate_expense_receipt(order, export_format='json', now=NOW)
        PostgresExpenseReceiptRepository(conn).save(receipt.metadata_record())
        conn.commit()

    subject_digest = digest(b'commerce-alice-erasure')
    store = CleanupStore(cleanup_conn, subject_digest, lambda stage: None)
    target = 'business/commerce-orders'
    reg = encode(dict(version='commerce-local-proof', stores=[dict(id='business', objects=[
        dict(id='commerce-orders', cleanup_protocol='CLEANUP@1.1')])]))
    frozen = freeze(reg, (target,), versions=('CLEANUP@1.1',))
    host = Coordinator(store, lambda: frozen, {target: CommerceOrdersHook(store, ALICE)})
    host.create('op-commerce-erase-1', digest(b'synthetic confirmation'), 'account',
                {target: {'domain_scope': ALICE, 'selection': {'kind': 'account'}}})
    req = host.request('op-commerce-erase-1', target, ALICE, Selection('account'))
    # Without cj_account_fence row, CommerceOrdersHook MUST fail closed (Denied)!
    try:
        host.advance(req)
    except Denied:
        pass
    else:
        raise AssertionError('expected Denied when cj_account_fence row is absent')

    # Stamp cj_cleanup_request + cj_account_fence bound to BOB -> attempting to de-link ALICE MUST fail closed!
    plan_alice = {target: {'domain_scope': ALICE, 'selection': {'kind': 'account'}}}
    wrong_subject_digest = digest(b'commerce-bob-erasure')
    store_wrong = CleanupStore(cleanup_conn, wrong_subject_digest, lambda stage: None)
    host_wrong = Coordinator(store_wrong, lambda: frozen, {target: CommerceOrdersHook(store_wrong, ALICE)})
    host_wrong.create('op-commerce-erase-wrong-scope', digest(b'synthetic confirmation wrong'), 'account', plan_alice)
    bob_digest = digest(BOB.encode('utf-8'))
    with store_wrong.transaction('op-commerce-erase-wrong-scope') as cur:
        cur.execute(
            "INSERT INTO cj_cleanup_request(subject_digest,operation_id,action_id,input_digest,registry_bytes,"
            "inventory,plan_bytes,plan_digest,binding_id,phase) VALUES(%s,%s,%s,%s,%s,%s::jsonb,%s,%s,"
            "'fixture-binding','confirmed')",
            (wrong_subject_digest, 'op-commerce-erase-wrong-scope', 'op-commerce-erase-wrong-scope-action',
             digest(b'proof-wrong'), reg, json.dumps([target]), encode(plan_alice), digest(encode(plan_alice))),
        )
        cur.execute(
            'INSERT INTO public.cj_account_fence (subject_digest, owner_digest, operation_id, namespace_digests) '
            'VALUES (%s, %s, %s, %s::jsonb)',
            (wrong_subject_digest, bob_digest, 'op-commerce-erase-wrong-scope', json.dumps([bob_digest])),
        )
    req_wrong = host_wrong.request('op-commerce-erase-wrong-scope', target, ALICE, Selection('account'))
    try:
        host_wrong.advance(req_wrong)
    except Denied:
        pass
    else:
        raise AssertionError('expected Denied when cj_account_fence owner_digest does not match scope')

    # Stamp cj_cleanup_request + cj_account_fence bound to ALICE, then advance cleanly.
    host.create('op-commerce-erase-2', digest(b'synthetic confirmation 2'), 'account', plan_alice)
    alice_digest = digest(ALICE.encode('utf-8'))
    with store.transaction('op-commerce-erase-2') as cur:
        cur.execute(
            "INSERT INTO cj_cleanup_request(subject_digest,operation_id,action_id,input_digest,registry_bytes,"
            "inventory,plan_bytes,plan_digest,binding_id,phase) VALUES(%s,%s,%s,%s,%s,%s::jsonb,%s,%s,"
            "'fixture-binding','confirmed')",
            (subject_digest, 'op-commerce-erase-2', 'op-commerce-erase-2-action',
             digest(b'proof-2'), reg, json.dumps([target]), encode(plan_alice), digest(encode(plan_alice))),
        )
        cur.execute(
            'INSERT INTO public.cj_account_fence (subject_digest, owner_digest, operation_id, namespace_digests) '
            'VALUES (%s, %s, %s, %s::jsonb)',
            (subject_digest, alice_digest, 'op-commerce-erase-2', json.dumps([alice_digest])),
        )
    req2 = host.request('op-commerce-erase-2', target, ALICE, Selection('account'))
    assert host.advance(req2)['status'] == 'complete', host.query('op-commerce-erase-2')
    assert host.reconcile(req2)['status'] == 'complete'

    with owner() as conn:
        row = conn.execute(
            'SELECT user_id, subject, trip_id, entitlement_payload, erased_at, gross_amount_minor, payment_status '
            'FROM public.cj_commerce_orders WHERE order_id = %s',
            (order.order_id,),
        ).fetchone()
        assert row[0] is None and row[1] is None and row[2] is None and row[3] == {}
        assert row[4] is not None and row[5] == 1990 and row[6] == 'PAID'
        dep_row = conn.execute(
            'SELECT user_id, reservation_slot_at, erased_at, deposit_amount_minor '
            'FROM public.cj_commerce_experience_deposits WHERE order_id = %s',
            (dep_order.order_id,),
        ).fetchone()
        assert dep_row[0] is None and dep_row[1] is None and dep_row[2] is not None and dep_row[3] == 5000
        rcpt_row = conn.execute(
            'SELECT account_id, redacted_summary, erased_at, gross_amount_minor '
            'FROM public.cj_commerce_expense_receipts WHERE receipt_id = %s',
            (receipt.receipt_id,),
        ).fetchone()
        assert rcpt_row[0] is None and rcpt_row[1] == {} and rcpt_row[2] is not None and rcpt_row[3] == 1990
        assert conn.execute('SELECT count(*) FROM public.cj_commerce_commission_ledger').fetchone()[0] == 4
        # Erased order/deposit/receipt cannot be re-linked.
        expect_pg_error(
            lambda: conn.execute(
                'UPDATE public.cj_commerce_orders SET user_id = %s WHERE order_id = %s',
                (ALICE, order.order_id),
            ),
            '42501',
        )
        conn.rollback()
        expect_pg_error(
            lambda: conn.execute(
                'UPDATE public.cj_commerce_experience_deposits SET user_id = %s WHERE order_id = %s',
                (ALICE, dep_order.order_id),
            ),
            '42501',
        )
        conn.rollback()
        expect_pg_error(
            lambda: conn.execute(
                'UPDATE public.cj_commerce_expense_receipts SET account_id = %s WHERE receipt_id = %s',
                (ALICE, receipt.receipt_id),
            ),
            '42501',
        )
        conn.rollback()
    print('PASS account erasure de-link preserves anonymous statutory ledger across orders/deposits/receipts and forbids re-link')

    # 6. Down migration refuses while data exists (0079 refuses first, then 0078 refuses once 0079 rows cleared).
    with owner() as conn:
        conn.autocommit = True
        try:
            migrate.down(conn, migrations, 77)
        except psycopg.Error as exc:
            assert 'commerce_p2_foundation down refused' in str(exc), str(exc)
        else:
            raise AssertionError('0079 down should refuse while deposit/receipt data exists')
        conn.execute('DELETE FROM public.cj_commerce_experience_deposits')
        conn.execute('DELETE FROM public.cj_commerce_expense_receipts')
        try:
            migrate.down(conn, migrations, 77)
        except psycopg.Error as exc:
            assert 'commerce_core down refused' in str(exc), str(exc)
        else:
            raise AssertionError('0078 down should refuse while commerce order data exists')
    print('PASS down refused while commerce records exist (0079 and 0078)')


def main():
    with tempfile.TemporaryDirectory(prefix='cj3628-') as tmp:
        with pg_suites.cluster('commerce_core_3628', port=55936, role='cj3628', socket=tmp) as config:
            with psycopg.connect(**config, autocommit=True) as conn:
                migrate.up(conn, migrate.load(), migrate.load()[-1]['version'])
            run_against_config(config)


if __name__ == '__main__':
    main()
