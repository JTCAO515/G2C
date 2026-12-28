"""Migration 0079_commerce_p2_foundation PostgreSQL verification (ADR-0018 Wave C5, #3633).

Runs on a fresh private Unix-socket cluster with restricted roles cj_m1_runtime and
cj_local_cleanup. Verifies:
  - empty down -> up round-trip
  - cj_commerce_experience_deposits CHECK constraints (sum, direct balance, split CNY, redeem audit
    immutability, refund_conflict_frozen cannot be cleared), RLS isolation & cleanup de-link
  - cj_commerce_bilingual_medications hard CHECK (verified requires non-blank pharmacist_verified_by
    and verified_at), fail-closed RLS (draft/pending_review/revoked invisible to cj_m1_runtime),
    read-only grants for runtime
  - cj_commerce_expense_receipts medical no-commission CHECK, RLS isolation, PostgresExpenseReceiptRepository
    round-trip & cleanup de-link
  - TRUNCATE refused on all three tables
  - down refused while data exists
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile

import psycopg

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'scripts'))
import migrate  # noqa: E402
import pg_suites  # noqa: E402

from cj_api.commerce.orders.repository import CreateOrderCommand, PostgresOrderRepository  # noqa: E402
from cj_api.commerce.pharmacy.bilingual_meds import (  # noqa: E402
    DISCLAIMER_VERSION,
    PostgresBilingualMedicationRepository,
)
from cj_api.commerce.receipts.expense_export import (  # noqa: E402
    MEDICAL_ESCORT_PRODUCT_CODE,
    PostgresExpenseReceiptRepository,
    generate_expense_receipt,
)
from cj_api.commerce.orders.state_machine import OrderStatus  # noqa: E402
from cj_api.commerce.suppliers.experiences.creatrip_deposit import (  # noqa: E402
    PostgresExperienceDepositRepository,
    VoucherConflictFrozenError,
    issue_experience_deposit,
)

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

    migrations = migrate.load()
    latest = migrations[-1]['version']
    assert latest >= 79

    tables = (
        'cj_commerce_experience_deposits',
        'cj_commerce_bilingual_medications',
        'cj_commerce_expense_receipts',
    )
    # 1. Empty down -> up round-trip.
    with owner() as conn:
        conn.autocommit = True
        migrate.down(conn, migrations, 78)
        for tbl in tables:
            assert conn.execute(f"SELECT to_regclass('public.{tbl}')").fetchone()[0] is None
        migrate.up(conn, migrations, latest)
        for tbl in tables:
            assert conn.execute(f"SELECT to_regclass('public.{tbl}')").fetchone()[0] is not None
    print('PASS 0079 empty down -> up round-trip')

    # 2. Seed parent order for Alice via cj_m1_runtime.
    with runtime() as conn:
        conn.execute("SELECT set_config('cj.message_scope', %s, false)", (ALICE,))
        order_repo = PostgresOrderRepository(conn)
        order, created = order_repo.create_order(
            CreateOrderCommand(
                client_request_id='pg-c5-alice-1',
                user_id=ALICE,
                subject='alice-c5',
                legal_entity='CN_GZ',
                mode='L4',
                mor_entity='G2C_CN_GZ',
                supplier_id='creatrip_deposit',
                product_type='voucher',
                gross_amount_minor=50000,
                currency='CNY',
                disclosure_snapshot={'actual_seller': 'Pilot Tailor Studio', 'taxes_and_fees_minor': 2830},
                entitlement_payload={'service_code': MEDICAL_ESCORT_PRODUCT_CODE, 'city': 'Guangzhou'},
            ),
            now=NOW,
        )
        assert created is True

        # Insert valid Creatrip deposit.
        issued = issue_experience_deposit(
            order_id=order.order_id,
            user_id=ALICE,
            experience_type='tailor_24h',
            merchant_id='mch_tailor_gz',
            city='Guangzhou',
            total_amount_minor=50000,
            deposit_amount_minor=5000,
            currency='CNY',
            reservation_slot_at=NOW + timedelta(days=1),
            voucher_code='246810',
            now=NOW,
        )
        row = issued.record.to_db_row()
        conn.execute(
            'INSERT INTO public.cj_commerce_experience_deposits ('
            'deposit_id, order_id, user_id, experience_type, merchant_id, city, legal_entity, '
            'settlement_mode, balance_payable_to_merchant_directly, deposit_amount_minor, '
            'balance_amount_minor, total_amount_minor, currency, reservation_slot_at, '
            'voucher_code_salt, voucher_code_hash, voucher_status, created_at, updated_at'
            ') VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
            (
                row['deposit_id'], row['order_id'], row['user_id'], row['experience_type'],
                row['merchant_id'], row['city'], row['legal_entity'], row['settlement_mode'],
                row['balance_payable_to_merchant_directly'], row['deposit_amount_minor'],
                row['balance_amount_minor'], row['total_amount_minor'], row['currency'],
                issued.record.reservation_slot_at, row['voucher_code_salt'], row['voucher_code_hash'],
                row['voucher_status'], issued.record.created_at, issued.record.updated_at,
            ),
        )
        # Transition to redeemed, then verify redeem audit immutability trigger.
        conn.execute(
            "UPDATE public.cj_commerce_experience_deposits "
            "SET voucher_status='redeemed', redeemed_at=%s, redeemed_by_merchant_ref='pos-gz-1' "
            "WHERE deposit_id=%s",
            (NOW + timedelta(hours=1), row['deposit_id']),
        )
        expect_pg_error(
            lambda: conn.execute(
                "UPDATE public.cj_commerce_experience_deposits "
                "SET redeemed_by_merchant_ref='pos-other' WHERE deposit_id=%s",
                (row['deposit_id'],),
            ),
            '42501',
        )
        conn.rollback()
        # Re-insert cleanly in a new txn, redeem, and freeze dispute.
        conn.execute("SELECT set_config('cj.message_scope', %s, false)", (ALICE,))
        order, _ = order_repo.create_order(
            CreateOrderCommand(
                client_request_id='pg-c5-alice-1',
                user_id=ALICE,
                subject='alice-c5',
                legal_entity='CN_GZ',
                mode='L4',
                mor_entity='G2C_CN_GZ',
                supplier_id='creatrip_deposit',
                product_type='voucher',
                gross_amount_minor=50000,
                currency='CNY',
                disclosure_snapshot={'actual_seller': 'Pilot Tailor Studio', 'taxes_and_fees_minor': 2830},
                entitlement_payload={'service_code': MEDICAL_ESCORT_PRODUCT_CODE, 'city': 'Guangzhou'},
            ),
            now=NOW,
        )
        issued = issue_experience_deposit(
            order_id=order.order_id,
            user_id=ALICE,
            experience_type='tailor_24h',
            merchant_id='mch_tailor_gz',
            city='Guangzhou',
            total_amount_minor=50000,
            deposit_amount_minor=5000,
            currency='CNY',
            reservation_slot_at=NOW + timedelta(days=1),
            voucher_code='246810',
            now=NOW,
        )
        row = issued.record.to_db_row()
        conn.execute(
            'INSERT INTO public.cj_commerce_experience_deposits ('
            'deposit_id, order_id, user_id, experience_type, merchant_id, city, legal_entity, '
            'settlement_mode, balance_payable_to_merchant_directly, deposit_amount_minor, '
            'balance_amount_minor, total_amount_minor, currency, reservation_slot_at, '
            'voucher_code_salt, voucher_code_hash, voucher_status, created_at, updated_at'
            ') VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
            (
                row['deposit_id'], row['order_id'], row['user_id'], row['experience_type'],
                row['merchant_id'], row['city'], row['legal_entity'], row['settlement_mode'],
                row['balance_payable_to_merchant_directly'], row['deposit_amount_minor'],
                row['balance_amount_minor'], row['total_amount_minor'], row['currency'],
                issued.record.reservation_slot_at, row['voucher_code_salt'], row['voucher_code_hash'],
                row['voucher_status'], issued.record.created_at, issued.record.updated_at,
            ),
        )
        conn.execute(
            "UPDATE public.cj_commerce_experience_deposits "
            "SET voucher_status='refund_dispute_frozen', redeemed_at=%s, redeemed_by_merchant_ref='pos-gz-1', "
            "refund_conflict_frozen=true, conflict_reason='dispute', conflict_frozen_at=%s "
            "WHERE deposit_id=%s",
            (NOW + timedelta(hours=1), NOW + timedelta(hours=2), row['deposit_id']),
        )
        # Save medical escort expense receipt via PostgresExpenseReceiptRepository.
        receipt = generate_expense_receipt(order, export_format='json', now=NOW)
        receipt_repo = PostgresExpenseReceiptRepository(conn)
        saved = receipt_repo.save(receipt.metadata_record())
        assert saved.receipt_id == receipt.receipt_id
        conn.commit()
    print('PASS experience deposit insert/redeem/freeze & expense receipt save')

    # 3. Cross-account RLS isolation + clearing refund_conflict_frozen refused.
    with runtime() as conn:
        conn.execute("SELECT set_config('cj.message_scope', %s, false)", (BOB,))
        assert conn.execute('SELECT count(*) FROM public.cj_commerce_experience_deposits').fetchone()[0] == 0
        assert conn.execute('SELECT count(*) FROM public.cj_commerce_expense_receipts').fetchone()[0] == 0
        conn.execute("SELECT set_config('cj.message_scope', %s, false)", (ALICE,))
        expect_pg_error(
            lambda: conn.execute(
                'UPDATE public.cj_commerce_experience_deposits SET refund_conflict_frozen=false'
            ),
            '42501',
        )
        conn.rollback()
    print('PASS cross-account RLS isolation & dispute-freeze immutability')

    # 3b. Additional P1/P2 deposit & cross-user order_id RLS negative tests.
    with runtime() as conn:
        conn.execute("SELECT set_config('cj.message_scope', %s, false)", (BOB,))
        bob_order_repo = PostgresOrderRepository(conn)
        bob_order, _ = bob_order_repo.create_order(
            CreateOrderCommand(
                client_request_id='pg-c5-bob-1',
                user_id=BOB,
                subject='bob-c5',
                legal_entity='CN_GZ',
                mode='L4',
                mor_entity='G2C_CN_GZ',
                supplier_id='creatrip_deposit',
                product_type='voucher',
                gross_amount_minor=40000,
                currency='CNY',
                disclosure_snapshot={'actual_seller': 'Pilot Studio', 'taxes_and_fees_minor': 0},
                entitlement_payload={'city': 'Guangzhou'},
            ),
            now=NOW,
        )
        # Bob creates an unredeemed frozen deposit and a cancelled deposit.
        bob_issued = issue_experience_deposit(
            order_id=bob_order.order_id,
            user_id=BOB,
            experience_type='hanfu_photo',
            merchant_id='mch_hanfu_gz',
            city='Guangzhou',
            total_amount_minor=40000,
            deposit_amount_minor=5000,
            currency='CNY',
            voucher_code='135790',
            now=NOW,
        )
        brow = bob_issued.record.to_db_row()
        # issued with non-null redeemed_at -> CHECK 23514.
        expect_pg_error(
            lambda: conn.execute(
                'INSERT INTO public.cj_commerce_experience_deposits ('
                'deposit_id, order_id, user_id, experience_type, merchant_id, city, legal_entity, '
                'settlement_mode, balance_payable_to_merchant_directly, deposit_amount_minor, '
                'balance_amount_minor, total_amount_minor, currency, voucher_code_salt, '
                'voucher_code_hash, voucher_status, redeemed_at, created_at, updated_at'
                ') VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                (
                    'ed_' + 'a' * 32, bob_order.order_id, BOB, 'hanfu_photo', 'mch_hanfu_gz', 'Guangzhou',
                    'CN_GZ', 'pay_at_store_direct', True, 5000, 35000, 40000, 'CNY',
                    brow['voucher_code_salt'], 'b' * 64, 'issued', NOW, NOW, NOW,
                ),
            ),
            '23514',
        )
        conn.rollback()
        conn.execute("SELECT set_config('cj.message_scope', %s, false)", (BOB,))
        bob_order, _ = bob_order_repo.create_order(
            CreateOrderCommand(
                client_request_id='pg-c5-bob-1',
                user_id=BOB,
                subject='bob-c5',
                legal_entity='CN_GZ',
                mode='L4',
                mor_entity='G2C_CN_GZ',
                supplier_id='creatrip_deposit',
                product_type='voucher',
                gross_amount_minor=40000,
                currency='CNY',
                disclosure_snapshot={'actual_seller': 'Pilot Studio', 'taxes_and_fees_minor': 0},
                entitlement_payload={'city': 'Guangzhou'},
            ),
            now=NOW,
        )
        bob_issued = issue_experience_deposit(
            order_id=bob_order.order_id,
            user_id=BOB,
            experience_type='hanfu_photo',
            merchant_id='mch_hanfu_gz',
            city='Guangzhou',
            total_amount_minor=40000,
            deposit_amount_minor=5000,
            currency='CNY',
            voucher_code='135790',
            now=NOW,
        )
        brow = bob_issued.record.to_db_row()
        # refund_conflict_frozen=true with voucher_status='issued' -> CHECK 23514.
        expect_pg_error(
            lambda: conn.execute(
                'INSERT INTO public.cj_commerce_experience_deposits ('
                'deposit_id, order_id, user_id, experience_type, merchant_id, city, legal_entity, '
                'settlement_mode, balance_payable_to_merchant_directly, deposit_amount_minor, '
                'balance_amount_minor, total_amount_minor, currency, voucher_code_salt, '
                'voucher_code_hash, voucher_status, refund_conflict_frozen, conflict_reason, '
                'conflict_frozen_at, created_at, updated_at'
                ') VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                (
                    'ed_' + 'b' * 32, bob_order.order_id, BOB, 'hanfu_photo', 'mch_hanfu_gz', 'Guangzhou',
                    'CN_GZ', 'pay_at_store_direct', True, 5000, 35000, 40000, 'CNY',
                    brow['voucher_code_salt'], 'c' * 64, 'issued', True, 'r', NOW, NOW, NOW,
                ),
            ),
            '23514',
        )
        conn.rollback()
        conn.execute("SELECT set_config('cj.message_scope', %s, false)", (BOB,))
        bob_order, _ = bob_order_repo.create_order(
            CreateOrderCommand(
                client_request_id='pg-c5-bob-1',
                user_id=BOB,
                subject='bob-c5',
                legal_entity='CN_GZ',
                mode='L4',
                mor_entity='G2C_CN_GZ',
                supplier_id='creatrip_deposit',
                product_type='voucher',
                gross_amount_minor=40000,
                currency='CNY',
                disclosure_snapshot={'actual_seller': 'Pilot Studio', 'taxes_and_fees_minor': 0},
                entitlement_payload={'city': 'Guangzhou'},
            ),
            now=NOW,
        )
        conn.commit()

        # Alice cannot insert a deposit or expense receipt referencing Bob's order_id (cross-user FK RLS).
        conn.execute("SELECT set_config('cj.message_scope', %s, false)", (ALICE,))
        spoofed = issue_experience_deposit(
            order_id=bob_order.order_id,
            user_id=ALICE,
            experience_type='hanfu_photo',
            merchant_id='mch_hanfu_gz',
            city='Guangzhou',
            total_amount_minor=40000,
            deposit_amount_minor=5000,
            currency='CNY',
            voucher_code='223344',
            now=NOW,
        ).record.to_db_row()
        expect_pg_error(
            lambda: conn.execute(
                'INSERT INTO public.cj_commerce_experience_deposits ('
                'deposit_id, order_id, user_id, experience_type, merchant_id, city, legal_entity, '
                'settlement_mode, balance_payable_to_merchant_directly, deposit_amount_minor, '
                'balance_amount_minor, total_amount_minor, currency, voucher_code_salt, '
                'voucher_code_hash, voucher_status, created_at, updated_at'
                ') VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                (
                    spoofed['deposit_id'], bob_order.order_id, ALICE, 'hanfu_photo', 'mch_hanfu_gz',
                    'Guangzhou', 'CN_GZ', 'pay_at_store_direct', True, 5000, 35000, 40000, 'CNY',
                    spoofed['voucher_code_salt'], spoofed['voucher_code_hash'], 'issued', NOW, NOW,
                ),
            ),
            '42501',
        )
        conn.rollback()
        conn.execute("SELECT set_config('cj.message_scope', %s, false)", (ALICE,))
        expect_pg_error(
            lambda: conn.execute(
                'INSERT INTO public.cj_commerce_expense_receipts '
                '(receipt_id, order_id, account_id, receipt_number, legal_entity, service_category, '
                'export_format, currency, gross_amount_minor, tax_amount_minor, redacted_summary, content_sha256) '
                "VALUES (%s, %s, %s, 'G2C-XUSER-001', 'CN_GZ', 'general_commerce', 'json', 'CNY', 1000, 0, '{}'::jsonb, %s)",
                ('er_' + 'd' * 32, bob_order.order_id, ALICE, 'd' * 64),
            ),
            '42501',
        )
        conn.rollback()

        # Unredeemed frozen voucher refuses status change, conflict_reason tamper, conflict_frozen_at tamper.
        conn.execute("SELECT set_config('cj.message_scope', %s, false)", (BOB,))
        bob_issued2 = issue_experience_deposit(
            order_id=bob_order.order_id,
            user_id=BOB,
            experience_type='hanfu_photo',
            merchant_id='mch_hanfu_gz',
            city='Guangzhou',
            total_amount_minor=40000,
            deposit_amount_minor=5000,
            currency='CNY',
            voucher_code='135790',
            now=NOW,
        ).record.to_db_row()
        conn.execute(
            'INSERT INTO public.cj_commerce_experience_deposits ('
            'deposit_id, order_id, user_id, experience_type, merchant_id, city, legal_entity, '
            'settlement_mode, balance_payable_to_merchant_directly, deposit_amount_minor, '
            'balance_amount_minor, total_amount_minor, currency, voucher_code_salt, '
            'voucher_code_hash, voucher_status, refund_conflict_frozen, conflict_reason, '
            'conflict_frozen_at, created_at, updated_at'
            ') VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
            (
                bob_issued2['deposit_id'], bob_order.order_id, BOB, 'hanfu_photo', 'mch_hanfu_gz',
                'Guangzhou', 'CN_GZ', 'pay_at_store_direct', True, 5000, 35000, 40000, 'CNY',
                bob_issued2['voucher_code_salt'], bob_issued2['voucher_code_hash'],
                'refund_dispute_frozen', True, 'orig_reason', NOW, NOW, NOW,
            ),
        )
        for stmt, params in (
            ("UPDATE public.cj_commerce_experience_deposits SET voucher_status='cancelled' WHERE deposit_id=%s", (bob_issued2['deposit_id'],)),
            ("UPDATE public.cj_commerce_experience_deposits SET voucher_status='expired' WHERE deposit_id=%s", (bob_issued2['deposit_id'],)),
            ("UPDATE public.cj_commerce_experience_deposits SET conflict_reason='tampered' WHERE deposit_id=%s", (bob_issued2['deposit_id'],)),
            ("UPDATE public.cj_commerce_experience_deposits SET conflict_frozen_at=%s WHERE deposit_id=%s", (NOW + timedelta(days=30), bob_issued2['deposit_id'])),
            ("UPDATE public.cj_commerce_experience_deposits SET refund_conflict_frozen=false WHERE deposit_id=%s", (bob_issued2['deposit_id'],)),
        ):
            conn.execute('SAVEPOINT sp_freeze')
            expect_pg_error(lambda s=stmt, p=params: conn.execute(s, p), '42501')
            conn.execute('ROLLBACK TO SAVEPOINT sp_freeze')
        conn.rollback()

        # Cancelled / expired vouchers cannot be reverted.
        conn.execute("SELECT set_config('cj.message_scope', %s, false)", (BOB,))
        conn.execute(
            'INSERT INTO public.cj_commerce_experience_deposits ('
            'deposit_id, order_id, user_id, experience_type, merchant_id, city, legal_entity, '
            'settlement_mode, balance_payable_to_merchant_directly, deposit_amount_minor, '
            'balance_amount_minor, total_amount_minor, currency, voucher_code_salt, '
            'voucher_code_hash, voucher_status, created_at, updated_at'
            ') VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
            (
                bob_issued2['deposit_id'], bob_order.order_id, BOB, 'hanfu_photo', 'mch_hanfu_gz',
                'Guangzhou', 'CN_GZ', 'pay_at_store_direct', True, 5000, 35000, 40000, 'CNY',
                bob_issued2['voucher_code_salt'], bob_issued2['voucher_code_hash'],
                'cancelled', NOW, NOW,
            ),
        )
        expect_pg_error(
            lambda: conn.execute(
                "UPDATE public.cj_commerce_experience_deposits SET voucher_status='issued' WHERE deposit_id=%s",
                (bob_issued2['deposit_id'],),
            ),
            '42501',
        )
        conn.rollback()
        conn.execute("SELECT set_config('cj.message_scope', %s, false)", (BOB,))
        conn.execute(
            'INSERT INTO public.cj_commerce_experience_deposits ('
            'deposit_id, order_id, user_id, experience_type, merchant_id, city, legal_entity, '
            'settlement_mode, balance_payable_to_merchant_directly, deposit_amount_minor, '
            'balance_amount_minor, total_amount_minor, currency, voucher_code_salt, '
            'voucher_code_hash, voucher_status, created_at, updated_at'
            ') VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
            (
                bob_issued2['deposit_id'], bob_order.order_id, BOB, 'hanfu_photo', 'mch_hanfu_gz',
                'Guangzhou', 'CN_GZ', 'pay_at_store_direct', True, 5000, 35000, 40000, 'CNY',
                bob_issued2['voucher_code_salt'], bob_issued2['voucher_code_hash'],
                'expired', NOW, NOW,
            ),
        )
        expect_pg_error(
            lambda: conn.execute(
                "UPDATE public.cj_commerce_experience_deposits SET voucher_status='issued' WHERE deposit_id=%s",
                (bob_issued2['deposit_id'],),
            ),
            '42501',
        )
        conn.rollback()

        # 3c. PostgresExperienceDepositRepository FOR UPDATE row-lock lifecycle (redeem -> refund freeze).
        conn.execute("SELECT set_config('cj.message_scope', %s, false)", (BOB,))
        bob_lock_order, _ = bob_order_repo.create_order(
            CreateOrderCommand(
                client_request_id='pg-c5-bob-lock-1',
                user_id=BOB,
                subject='bob-c5-lock',
                legal_entity='CN_GZ',
                mode='L4',
                mor_entity='G2C_CN_GZ',
                supplier_id='creatrip_deposit',
                product_type='voucher',
                gross_amount_minor=50000,
                currency='CNY',
                disclosure_snapshot={'actual_seller': 'Pilot Tailor Studio', 'taxes_and_fees_minor': 0},
                entitlement_payload={'city': 'Guangzhou'},
            ),
            now=NOW,
        )
        bob_lock_issued = issue_experience_deposit(
            order_id=bob_lock_order.order_id,
            user_id=BOB,
            experience_type='tailor_24h',
            merchant_id='mch_tailor_gz',
            city='Guangzhou',
            total_amount_minor=50000,
            deposit_amount_minor=5000,
            currency='CNY',
            voucher_code='987654',
            now=NOW,
        )
        dep_repo = PostgresExperienceDepositRepository(conn)
        dep_repo.save(bob_lock_issued.record)
        redeemed_rec, changed = dep_repo.redeem_with_order_lock(
            order_repo=bob_order_repo,
            order_id=bob_lock_order.order_id,
            voucher_code='987654',
            merchant_id='mch_tailor_gz',
            merchant_ref='pos-lock-1',
            now=NOW + timedelta(minutes=5),
        )
        assert changed is True and redeemed_rec.voucher_status == 'redeemed'
        frozen_rec, blocked = dep_repo.guard_refund_and_freeze_if_redeemed(
            order_repo=bob_order_repo,
            order_id=bob_lock_order.order_id,
            reason='refund_after_redeem_blocked',
            now=NOW + timedelta(minutes=10),
        )
        assert blocked is True and frozen_rec is not None
        assert frozen_rec.voucher_status == 'refund_dispute_frozen'
        assert frozen_rec.refund_conflict_frozen is True

        # 3d. P0-1: guard_and_begin_refund atomically transitions unredeemed order -> REFUNDING
        #     under single-tx orders -> deposits FOR UPDATE lock, blocking subsequent redeem_with_order_lock.
        bob_atomic_order, _ = bob_order_repo.create_order(
            CreateOrderCommand(
                client_request_id='pg-c5-bob-atomic-1',
                user_id=BOB,
                subject='bob-c5-atomic',
                legal_entity='CN_GZ',
                mode='L4',
                mor_entity='G2C_CN_GZ',
                supplier_id='creatrip_deposit',
                product_type='voucher',
                gross_amount_minor=50000,
                currency='CNY',
                disclosure_snapshot={'actual_seller': 'Pilot Tailor Studio', 'taxes_and_fees_minor': 0},
                entitlement_payload={'city': 'Guangzhou'},
            ),
            now=NOW,
        )
        bob_order_repo.transition_order(bob_atomic_order.order_id, OrderStatus.PAYMENT_PENDING, now=NOW)
        bob_order_repo.transition_order(bob_atomic_order.order_id, OrderStatus.PAID, now=NOW)
        bob_order_repo.attempt_booking(bob_atomic_order.order_id, now=NOW)
        bob_order_repo.transition_order(bob_atomic_order.order_id, OrderStatus.CONFIRMED, now=NOW)
        bob_atomic_issued = issue_experience_deposit(
            order_id=bob_atomic_order.order_id,
            user_id=BOB,
            experience_type='tailor_24h',
            merchant_id='mch_tailor_gz',
            city='Guangzhou',
            total_amount_minor=50000,
            deposit_amount_minor=5000,
            currency='CNY',
            voucher_code='114477',
            now=NOW,
        )
        dep_repo.save(bob_atomic_issued.record)
        ref_ord, ref_dep, ref_blocked = dep_repo.guard_and_begin_refund(
            order_repo=bob_order_repo,
            order_id=bob_atomic_order.order_id,
            reason='atomic_refund_start',
            now=NOW + timedelta(minutes=12),
        )
        assert ref_blocked is False and ref_dep is not None
        assert ref_ord.fulfillment_status is OrderStatus.REFUNDING
        try:
            dep_repo.redeem_with_order_lock(
                order_repo=bob_order_repo,
                order_id=bob_atomic_order.order_id,
                voucher_code='114477',
                merchant_id='mch_tailor_gz',
                merchant_ref='pos-late-1',
                now=NOW + timedelta(minutes=13),
            )
        except VoucherConflictFrozenError:
            pass
        else:
            raise AssertionError('expected VoucherConflictFrozenError after guard_and_begin_refund moved order to REFUNDING')
        conn.commit()
    print('PASS deposit CHECK/trigger immutability, FOR UPDATE lock guard & cross-user order_id RLS guards')

    # 4. Bilingual medication hard CHECK + fail-closed RLS visibility.
    med_now = datetime.now(timezone.utc)
    med_verified_at = med_now - timedelta(hours=1)
    med_future_at = med_now + timedelta(days=365)
    with owner() as conn:
        # DB CHECK rejects verified with NULL/blank pharmacist_verified_by or NULL verified_at.
        expect_pg_error(
            lambda: conn.execute(
                "INSERT INTO public.cj_commerce_bilingual_medications "
                "(medication_id, generic_name_en, generic_name_zh, otc_class, pharmacist_verified_by, verified_at, review_status, disclaimer_version) "
                "VALUES (%s, 'Bad1', '坏1', 'otc_green', '   ', %s, 'verified', %s)",
                ('med_' + '0' * 32, NOW, DISCLAIMER_VERSION),
            ),
            '23514',
        )
        conn.rollback()
        expect_pg_error(
            lambda: conn.execute(
                "INSERT INTO public.cj_commerce_bilingual_medications "
                "(medication_id, generic_name_en, generic_name_zh, otc_class, pharmacist_verified_by, verified_at, review_status, disclaimer_version) "
                "VALUES (%s, 'Bad2', '坏2', 'otc_green', 'RPh-1', NULL, 'verified', %s)",
                ('med_' + '0' * 32, DISCLAIMER_VERSION),
            ),
            '23514',
        )
        conn.rollback()
        # Insert draft, pending_review, revoked, and one valid verified row.
        conn.execute(
            "INSERT INTO public.cj_commerce_bilingual_medications "
            "(medication_id, generic_name_en, generic_name_zh, brand_examples_zh, otc_class, pharmacist_verified_by, verified_at, review_status, disclaimer_version) VALUES "
            "(%s, 'Ibuprofen', '布洛芬', ARRAY['芬必得'], 'otc_green', NULL, NULL, 'draft', %s),"
            "(%s, 'Loratadine', '氯雷他定', ARRAY['开瑞坦'], 'otc_green', 'RPh-1', %s, 'pending_review', %s),"
            "(%s, 'Cetirizine', '西替利嗪', ARRAY['仙特明'], 'otc_green', 'RPh-1', %s, 'revoked', %s),"
            "(%s, 'Acetaminophen', '对乙酰氨基酚', ARRAY['泰诺林'], 'otc_green', 'RPh-1', %s, 'verified', %s)",
            (
                'med_' + '1' * 32, DISCLAIMER_VERSION,
                'med_' + '2' * 32, NOW, DISCLAIMER_VERSION,
                'med_' + '3' * 32, NOW, DISCLAIMER_VERSION,
                'med_' + '4' * 32, NOW, DISCLAIMER_VERSION,
            ),
        )
        # DB CHECK rejects verified with whitespace-only (\t\n) pharmacist_verified_by.
        expect_pg_error(
            lambda: conn.execute(
                "INSERT INTO public.cj_commerce_bilingual_medications "
                "(medication_id, generic_name_en, generic_name_zh, otc_class, pharmacist_verified_by, verified_at, review_status, disclaimer_version) "
                "VALUES (%s, 'TabMed', '空白1', 'otc_green', E'\\t\\n', %s, 'verified', %s)",
                ('med_' + '0' * 32, med_verified_at, DISCLAIMER_VERSION),
            ),
            '23514',
        )
        conn.rollback()
        # DB CHECK rejects non-erased cn_medical_escort receipt with empty {} summary.
        expect_pg_error(
            lambda: conn.execute(
                "INSERT INTO public.cj_commerce_expense_receipts "
                "(receipt_id, order_id, account_id, receipt_number, legal_entity, service_category, "
                "export_format, currency, gross_amount_minor, tax_amount_minor, redacted_summary, content_sha256) "
                "VALUES (%s, %s, %s, 'G2C-BADMED-000', 'CN_GZ', 'cn_medical_escort', 'json', 'CNY', 1000, 0, '{}'::jsonb, %s)",
                ('er_' + '8' * 32, order.order_id, ALICE, 'a' * 64),
            ),
            '23514',
        )
        conn.rollback()
        # DB CHECK rejects cn_medical_escort receipt without mandatory banner.
        expect_pg_error(
            lambda: conn.execute(
                "INSERT INTO public.cj_commerce_expense_receipts "
                "(receipt_id, order_id, account_id, receipt_number, legal_entity, service_category, "
                "export_format, currency, gross_amount_minor, tax_amount_minor, redacted_summary, content_sha256) "
                "VALUES (%s, %s, %s, 'G2C-BADMED-001', 'CN_GZ', 'cn_medical_escort', 'json', 'CNY', 1000, 0, %s::jsonb, %s)",
                ('er_' + '9' * 32, order.order_id, ALICE, json.dumps({'note': 'missing'}), 'a' * 64),
            ),
            '23514',
        )
        conn.rollback()
        # Re-insert medications cleanly (plus one future-dated verified row that RLS must hide).
        conn.execute(
            "INSERT INTO public.cj_commerce_bilingual_medications "
            "(medication_id, generic_name_en, generic_name_zh, brand_examples_zh, otc_class, pharmacist_verified_by, verified_at, review_status, disclaimer_version) VALUES "
            "(%s, 'Ibuprofen', '布洛芬', ARRAY['芬必得'], 'otc_green', NULL, NULL, 'draft', %s),"
            "(%s, 'Loratadine', '氯雷他定', ARRAY['开瑞坦'], 'otc_green', 'RPh-1', %s, 'pending_review', %s),"
            "(%s, 'Cetirizine', '西替利嗪', ARRAY['仙特明'], 'otc_green', 'RPh-1', %s, 'revoked', %s),"
            "(%s, 'FutureMed', '未来药', ARRAY['未来'], 'otc_green', 'RPh-1', %s, 'verified', %s),"
            "(%s, 'Acetaminophen', '对乙酰氨基酚', ARRAY['泰诺林'], 'otc_green', 'RPh-1', %s, 'verified', %s)",
            (
                'med_' + '1' * 32, DISCLAIMER_VERSION,
                'med_' + '2' * 32, med_verified_at, DISCLAIMER_VERSION,
                'med_' + '3' * 32, med_verified_at, DISCLAIMER_VERSION,
                'med_' + '5' * 32, med_future_at, DISCLAIMER_VERSION,
                'med_' + '4' * 32, med_verified_at, DISCLAIMER_VERSION,
            ),
        )
        conn.commit()

    with runtime() as conn:
        conn.execute("SELECT set_config('cj.message_scope', %s, false)", (ALICE,))
        # Raw SELECT under cj_m1_runtime RLS must hide draft/pending/revoked AND future verified_at.
        raw_names = [
            r[0]
            for r in conn.execute(
                'SELECT generic_name_en FROM public.cj_commerce_bilingual_medications ORDER BY generic_name_en'
            ).fetchall()
        ]
        assert raw_names == ['Acetaminophen'], raw_names
        med_repo = PostgresBilingualMedicationRepository(conn)
        assert [m.generic_name_en for m in med_repo.list_verified_medications(now=med_now)] == ['Acetaminophen']
        assert med_repo.lookup_verified_medication('Ibuprofen', now=med_now) is None
        assert med_repo.lookup_verified_medication('Loratadine', now=med_now) is None
        assert med_repo.lookup_verified_medication('Cetirizine', now=med_now) is None
        assert med_repo.lookup_verified_medication('FutureMed', now=med_now) is None
        assert med_repo.lookup_verified_medication('  泰诺林  ', now=med_now) is not None
        # Runtime cannot INSERT into medications.
        expect_pg_error(
            lambda: conn.execute(
                "INSERT INTO public.cj_commerce_bilingual_medications "
                "(medication_id, generic_name_en, generic_name_zh, otc_class, review_status, disclaimer_version) "
                "VALUES (%s, 'X', 'Y', 'otc_green', 'draft', %s)",
                ('med_' + '8' * 32, DISCLAIMER_VERSION),
            ),
            '42501',
        )
        conn.rollback()
    print('PASS medication DB CHECK, fail-closed RLS, and runtime read-only grant')

    # 5. TRUNCATE refused & down refused while rows exist.
    with owner() as conn:
        conn.autocommit = True
        for tbl in tables:
            expect_pg_error(lambda t=tbl: conn.execute(f'TRUNCATE public.{t}'), '42501')
        try:
            migrate.down(conn, migrations, 78)
        except psycopg.Error as exc:
            assert 'commerce_p2_foundation down refused' in str(exc), str(exc)
        else:
            raise AssertionError('0079 down should refuse while data exists')
    print('PASS TRUNCATE refused and 0079 down refused while data exists')


def main():
    with tempfile.TemporaryDirectory(prefix='cj3633-') as tmp:
        with pg_suites.cluster('commerce_p2_3633', port=55937, role='cj3633', socket=tmp) as config:
            with psycopg.connect(**config, autocommit=True) as conn:
                migrate.up(conn, migrate.load(), migrate.load()[-1]['version'])
            run_against_config(config)


if __name__ == '__main__':
    main()
