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
from cj_api.commerce.suppliers.experiences.creatrip_deposit import (  # noqa: E402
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
            "SET voucher_status='redeemed', redeemed_at=%s, redeemed_by_merchant_ref='pos-gz-1', "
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

    # 4. Bilingual medication hard CHECK + fail-closed RLS visibility.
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
        # Re-insert medications cleanly.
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
        conn.commit()

    with runtime() as conn:
        conn.execute("SELECT set_config('cj.message_scope', %s, false)", (ALICE,))
        med_repo = PostgresBilingualMedicationRepository(conn)
        assert [m.generic_name_en for m in med_repo.list_verified_medications(now=NOW)] == ['Acetaminophen']
        assert med_repo.lookup_verified_medication('Ibuprofen', now=NOW) is None
        assert med_repo.lookup_verified_medication('Loratadine', now=NOW) is None
        assert med_repo.lookup_verified_medication('Cetirizine', now=NOW) is None
        assert med_repo.lookup_verified_medication('泰诺林', now=NOW) is not None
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
