"""ADR-0018 Wave C5 (#3633) comprehensive unit and sandbox mock tests.

Covers:
  1. Migration 0079 static invariants (cj_ prefix, ENABLE+FORCE RLS, CHECK constraints, down refusal).
  2. Creatrip deposit experience model (4 pilot types, anti-secondary-clearing, 6-digit /redeem,
     constant-time verify, idempotent redemption, conflict freeze preserving audit fields).
  3. Embedded insurance slots (XCover & SafetyWing: fail-closed env gates, legal_entity='HK',
     mode='L2', licensed underwriter disclosure, DOB/passport/card PII guard, HTTPS validation,
     mutating 5xx/timeout -> UNKNOWN without blind retry, full httpx MockTransport lifecycle).
  4. Pharmacist-gated bilingual medications (hard gate on review_status + non-blank pharmacist +
     aware non-future verified_at, single-field-missing fail-closed invisibility, mandatory EN/ZH
     disclaimers, strict interception of dosage_advice/diagnosis/cure_claim/hospital_commission/
     referral_fee on both write and output).
  5. English expense receipt export generator (JSON + plain text + XSS-escaped HTML, seller/MoR,
     CN_GZ/HK/US_NM, tax breakdown, JPY zero-decimal, gz_business_escort_zh_en, cn_medical_escort
     mandatory no-commission banner, PII/DOB/PAN/CVV scrubbing, erased order refusal).
  6. Capability registry registration for safetywing and creatrip_deposit (default fail-closed off).
"""
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import secrets

import httpx
import pytest

from cj_api.commerce.orders.pii_guard import SensitiveDataError
from cj_api.commerce.orders.repository import CommerceOrder
from cj_api.commerce.orders.state_machine import OrderStatus, PaymentStatus, RefundStatus
from cj_api.commerce.payments.cn_split_pay import SecondClearingForbiddenError, SplitReceiver
from cj_api.commerce.pharmacy.bilingual_meds import (
    DISCLAIMER_EN,
    DISCLAIMER_VERSION,
    DISCLAIMER_ZH,
    InMemoryBilingualMedicationRepository,
    MedicalRedlineError,
    MedicationNotVerifiedError,
    MedicationRecord,
    VerifiedMedicationView,
    assert_medication_verified,
    assert_no_medical_redline,
    gate_verified_medication,
    is_pharmacist_verified,
)
from cj_api.commerce.receipts.expense_export import (
    BUSINESS_ESCORT_PRODUCT_CODE,
    MEDICAL_ESCORT_PRODUCT_CODE,
    MEDICAL_FEE_DISCLOSURE_EN,
    ExpenseReceiptError,
    InMemoryExpenseReceiptRepository,
    ReceiptLineItem,
    ReceiptMetadataRecord,
    _assert_receipt_safe,
    format_minor_amount,
    generate_expense_receipt,
)
from cj_api.commerce.registry import CapabilityRegistry, CommerceSwitches
from cj_api.commerce.suppliers.experiences.creatrip_deposit import (
    EXPERIENCE_TYPES,
    ExperienceDepositRecord,
    VoucherAlreadyRedeemedError,
    VoucherCodeError,
    VoucherConflictFrozenError,
    VoucherStateError,
    cancel_experience_deposit,
    expire_experience_deposit,
    freeze_refund_conflict,
    issue_experience_deposit,
    redeem_experience_deposit,
    verify_voucher_code,
)
from cj_api.commerce.suppliers.insurance import (
    ENV_SAFETYWING_API_KEY,
    ENV_SAFETYWING_BASE_URL,
    ENV_SAFETYWING_PARTNER_ID,
    ENV_XCOVER_API_KEY,
    ENV_XCOVER_BASE_URL,
    ENV_XCOVER_PARTNER_CODE,
    InsuranceCancelResult,
    InsurancePolicyError,
    InsurancePolicyRejectedError,
    InsurancePolicyRequest,
    InsurancePolicyResult,
    InsurancePolicyStatusResult,
    InsuranceQuote,
    InsuranceQuoteRequest,
    InsuranceValidationError,
    SafetyWingAdapter,
    SupplierAuthError,
    SupplierNotConfiguredError,
    SupplierProtocolError,
    SupplierTimeoutUnknownError,
    XCoverAdapter,
)
from cj_api.commerce.suppliers.insurance.base import encode_path_segment

ROOT = Path(__file__).resolve().parents[3]
NOW = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
SYNTH_ORDER_ID = 'co_' + 'a' * 32
SYNTH_MED_ID = 'med_' + 'b' * 32
SYNTH_MED_ID_2 = 'med_' + 'c' * 32
SYNTH_USER = 'local:https://local.g2c.invalid:m4-synthetic-demo-aaaaaaaaaaaa'
# Valid Luhn synthetic test card (built dynamically from digits to avoid raw fixture noise).
SYNTH_CARD = '4111' + '1111' + '1111' + '1111'


def _make_order(
    *,
    order_id: str = SYNTH_ORDER_ID,
    user_id: str | None = SYNTH_USER,
    legal_entity: str = 'CN_GZ',
    mode: str = 'L4',
    mor_entity: str = 'G2C_CN_GZ',
    supplier_id: str = 'g2c_concierge',
    product_type: str = 'human_service',
    gross_amount_minor: int = 80000,
    currency: str = 'CNY',
    payment_status: PaymentStatus = PaymentStatus.PAID,
    fulfillment_status: OrderStatus = OrderStatus.CONFIRMED,
    refund_status: RefundStatus = RefundStatus.NONE,
    entitlement_payload: dict | None = None,
    disclosure_snapshot: dict | None = None,
    erased_at: datetime | None = None,
) -> CommerceOrder:
    return CommerceOrder(
        order_id=order_id,
        client_request_id='req-c5-test-1',
        user_id=user_id,
        subject='sub-c5',
        legal_entity=legal_entity,  # type: ignore[arg-type]
        mode=mode,  # type: ignore[arg-type]
        mor_entity=mor_entity,
        supplier_id=supplier_id,
        supplier_order_id='sup-order-1',
        product_type=product_type,  # type: ignore[arg-type]
        gross_amount_minor=gross_amount_minor,
        currency=currency,
        payment_status=payment_status,
        fulfillment_status=fulfillment_status,
        refund_status=refund_status,
        entitlement_payload=entitlement_payload or {},
        disclosure_snapshot=disclosure_snapshot or {'actual_seller': mor_entity, 'taxes_and_fees_minor': 0},
        trip_id='trip-c5',
        erased_at=erased_at,
        created_at=NOW,
        updated_at=NOW,
    )


# ---------------------------------------------------------------------------
# 1. Migration 0079 static invariants & manifest registration
# ---------------------------------------------------------------------------
def test_migration_0079_static_invariants_and_manifest():
    up_path = ROOT / 'backend/migrations/0079_commerce_p2_foundation.sql'
    down_path = ROOT / 'backend/migrations/down/0079_commerce_p2_foundation.down.sql'
    up_sql = up_path.read_text(encoding='utf-8')
    down_sql = down_path.read_text(encoding='utf-8')

    created = re.findall(r'CREATE TABLE public\.(\w+)', up_sql)
    assert created == [
        'cj_commerce_experience_deposits',
        'cj_commerce_bilingual_medications',
        'cj_commerce_expense_receipts',
    ]
    assert all(name.startswith('cj_') for name in created)
    for table in created:
        assert f'ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY;' in up_sql
        assert f'ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY;' in up_sql
        assert f"row_security_active('public.{table}')" in down_sql
        assert f'DROP TABLE public.{table};' in down_sql

    assert 'pharmacist_verified_by IS NOT NULL' in up_sql
    assert "pharmacist_verified_by ~ '\\S'" in up_sql
    assert 'verified_at IS NOT NULL' in up_sql
    assert 'verified_at <= clock_timestamp()' in up_sql
    assert 'Service Fee Only — Paid by Traveler; No Hospital Commission' in up_sql
    ddl_only = re.sub(r'--[^\n]*', '', up_sql).lower()
    for forbidden_col in ('passport_no', 'date_of_birth', 'card_number', 'cvv', 'dosage_advice', 'hospital_commission'):
        assert forbidden_col not in ddl_only

    manifest = json.loads((ROOT / 'backend/migrations/manifest.json').read_text(encoding='utf-8'))
    migrations = manifest['migrations']
    assert migrations[-1]['version'] >= 79
    entry = next((m for m in migrations if m['version'] == 79), None)
    assert entry is not None
    assert entry['name'] == 'commerce_p2_foundation'
    assert entry['sha256'] == hashlib.sha256(up_path.read_bytes()).hexdigest()
    assert entry['down_sha256'] == hashlib.sha256(down_path.read_bytes()).hexdigest()


def test_registry_registers_c5_slots_default_off():
    reg = CapabilityRegistry()
    closed = CommerceSwitches.from_env({})
    assert reg.allowed_actions('safetywing', 'insurance', 'ios_native', 'HK', switches=closed) == frozenset()
    assert reg.allowed_actions('creatrip_deposit', 'voucher', 'ios_native', 'CN_GZ', switches=closed) == frozenset()

    rule_sw = reg.lookup('safetywing', 'insurance', 'ios_native', 'HK')
    assert rule_sw is not None and rule_sw.mode == 'L2' and rule_sw.mor_entity == 'SafetyWing'
    assert reg.lookup('safetywing', 'insurance', 'ios_native', 'CN_GZ') is None

    rule_exp = reg.lookup('creatrip_deposit', 'voucher', 'ios_native', 'CN_GZ')
    assert rule_exp is not None and rule_exp.mode == 'L4'

    opened = CommerceSwitches.from_env({
        'CJ_COMMERCE_ENABLED': 'on',
        'CJ_COMMERCE_INSURANCE_ENABLED': 'on',
        'CJ_COMMERCE_VOUCHER_ENABLED': 'on',
        'CJ_COMMERCE_SUPPLIERS_ENABLED': 'safetywing,creatrip_deposit',
    })
    assert 'quote' in reg.allowed_actions('safetywing', 'insurance', 'ios_native', 'HK', switches=opened)
    assert 'book' in reg.allowed_actions('creatrip_deposit', 'voucher', 'ios_native', 'CN_GZ', switches=opened)


# ---------------------------------------------------------------------------
# 2. Creatrip-style experience deposits & /redeem lifecycle
# ---------------------------------------------------------------------------
@pytest.mark.parametrize('exp_type', sorted(EXPERIENCE_TYPES))
def test_experience_deposit_supports_all_four_pilot_types(exp_type):
    issued = issue_experience_deposit(
        order_id=SYNTH_ORDER_ID,
        user_id=SYNTH_USER,
        experience_type=exp_type,
        merchant_id='mch_gz_pilot_01',
        city='Guangzhou',
        total_amount_minor=50000,
        deposit_amount_minor=5000,
        currency='CNY',
        settlement_mode='pay_at_store_direct',
        balance_payable_to_merchant_directly=True,
        reservation_slot_at=NOW + timedelta(days=2),
        now=NOW,
    )
    rec = issued.record
    assert rec.experience_type == exp_type
    assert rec.deposit_amount_minor == 5000
    assert rec.balance_amount_minor == 45000
    assert rec.balance_payable_to_merchant_directly is True
    assert rec.balance_collected_by_g2c is False
    assert re.fullmatch(r'^\d{6}$', issued.plaintext_code)
    db_row = rec.to_db_row()
    # Plaintext 6-digit code MUST NEVER be persisted in DB row.
    assert 'plaintext_code' not in db_row
    assert verify_voucher_code(rec, issued.plaintext_code) is True
    assert verify_voucher_code(rec, '000000' if issued.plaintext_code != '000000' else '999999') is False
    assert issued.redeem_disclosure()['balance_payable_to_merchant_directly'] is True


def test_experience_deposit_anti_secondary_clearing_and_split_pay():
    # pay_at_store_direct with balance_payable_to_merchant_directly=False MUST fail.
    with pytest.raises(SecondClearingForbiddenError):
        issue_experience_deposit(
            order_id=SYNTH_ORDER_ID,
            user_id=SYNTH_USER,
            experience_type='tailor_24h',
            merchant_id='mch_1',
            city='Shanghai',
            total_amount_minor=100000,
            deposit_amount_minor=10000,
            settlement_mode='pay_at_store_direct',
            balance_payable_to_merchant_directly=False,
        )

    # Pointing balance payee to G2C pool MUST fail.
    with pytest.raises(SecondClearingForbiddenError):
        issue_experience_deposit(
            order_id=SYNTH_ORDER_ID,
            user_id=SYNTH_USER,
            experience_type='hanfu_photo',
            merchant_id='mch_1',
            city='XiAn',
            total_amount_minor=40000,
            deposit_amount_minor=5000,
            balance_payee='G2C_platform_pool',
        )

    # Non-CN_GZ entity MUST fail.
    with pytest.raises(SecondClearingForbiddenError):
        issue_experience_deposit(
            order_id=SYNTH_ORDER_ID,
            user_id=SYNTH_USER,
            experience_type='optical_30min',
            merchant_id='mch_1',
            city='Beijing',
            total_amount_minor=30000,
            deposit_amount_minor=3000,
            legal_entity='HK',
        )

    # Valid licensed-ISV cn_split_pay contract succeeds.
    issued = issue_experience_deposit(
        order_id=SYNTH_ORDER_ID,
        user_id=SYNTH_USER,
        experience_type='bilingual_dining',
        merchant_id='mch_bistro_gz',
        city='Guangzhou',
        total_amount_minor=60000,
        deposit_amount_minor=10000,
        currency='CNY',
        settlement_mode='cn_split_pay',
        balance_payable_to_merchant_directly=False,
        split_channel='wechat_partner_split',
        licensed_isv_mode=True,
        split_receivers=(
            SplitReceiver('mch_bistro_gz', 'direct_merchant', 'merchant_principal', 45000),
            SplitReceiver('g2c_isv_fee', 'licensed_isv_fee_account', 'platform_service_fee', 5000),
        ),
        now=NOW,
    )
    assert issued.record.split_pay_contract is not None
    assert issued.record.split_pay_contract.merchant_principal_minor == 45000
    assert issued.record.split_pay_contract.platform_fee_minor == 5000


def test_experience_deposit_redeem_idempotency_and_refund_conflict_freeze():
    issued = issue_experience_deposit(
        order_id=SYNTH_ORDER_ID,
        user_id=SYNTH_USER,
        experience_type='tailor_24h',
        merchant_id='mch_tailor_sh',
        city='Shanghai',
        total_amount_minor=200000,
        deposit_amount_minor=20000,
        voucher_code='123456',
        now=NOW,
    )
    rec = issued.record

    with pytest.raises(VoucherCodeError):
        redeem_experience_deposit(rec, voucher_code='654321', merchant_id='mch_tailor_sh', merchant_ref='pos-1', now=NOW)
    with pytest.raises(VoucherCodeError):
        redeem_experience_deposit(rec, voucher_code='123456', merchant_id='mch_other', merchant_ref='pos-1', now=NOW)

    redeemed, changed = redeem_experience_deposit(
        rec, voucher_code='123456', merchant_id='mch_tailor_sh', merchant_ref='pos-1', now=NOW + timedelta(hours=1),
    )
    assert changed is True and redeemed.voucher_status == 'redeemed'
    assert redeemed.redeemed_by_merchant_ref == 'pos-1'

    # Idempotent replay for the same merchant_ref.
    replayed, changed2 = redeem_experience_deposit(
        redeemed, voucher_code='123456', merchant_id='mch_tailor_sh', merchant_ref='pos-1', now=NOW + timedelta(hours=2),
    )
    assert changed2 is False and replayed == redeemed

    # Different merchant_ref MUST fail.
    with pytest.raises(VoucherAlreadyRedeemedError):
        redeem_experience_deposit(
            redeemed, voucher_code='123456', merchant_id='mch_tailor_sh', merchant_ref='pos-2', now=NOW,
        )

    # Cannot cancel after redemption.
    with pytest.raises(VoucherStateError):
        cancel_experience_deposit(redeemed, now=NOW)

    # Refund dispute freeze preserves redeemed_at & redeemed_by_merchant_ref and freezes commission.
    frozen, f_changed = freeze_refund_conflict(
        redeemed, reason='traveler_dispute_after_redeem', now=NOW + timedelta(hours=3),
    )
    assert f_changed is True
    assert frozen.voucher_status == 'refund_dispute_frozen'
    assert frozen.refund_conflict_frozen is True
    assert frozen.commission_frozen is True
    assert frozen.redeemed_at == redeemed.redeemed_at
    assert frozen.redeemed_by_merchant_ref == 'pos-1'

    # Idempotent freeze replay with same reason.
    frozen_again, f_changed2 = freeze_refund_conflict(
        frozen, reason='traveler_dispute_after_redeem', now=NOW + timedelta(hours=4),
    )
    assert f_changed2 is False and frozen_again == frozen

    # Frozen voucher refuses both redeem and cancel.
    with pytest.raises(VoucherConflictFrozenError):
        redeem_experience_deposit(frozen, voucher_code='123456', merchant_id='mch_tailor_sh', merchant_ref='pos-1', now=NOW)
    with pytest.raises(VoucherConflictFrozenError):
        cancel_experience_deposit(frozen, now=NOW)

    # Expiry check on issued voucher.
    with pytest.raises(VoucherStateError):
        expire_experience_deposit(rec, expires_at=NOW + timedelta(days=1), now=NOW)
    expired = expire_experience_deposit(rec, expires_at=NOW + timedelta(days=1), now=NOW + timedelta(days=1))
    assert expired.voucher_status == 'expired'


def test_experience_deposit_p2_boundaries_and_pool_tokens():
    # pay_at_store_direct MUST NOT allow 100% online collection (deposit == total).
    with pytest.raises(SecondClearingForbiddenError):
        issue_experience_deposit(
            order_id=SYNTH_ORDER_ID,
            user_id=SYNTH_USER,
            experience_type='tailor_24h',
            merchant_id='mch_1',
            city='Guangzhou',
            total_amount_minor=50000,
            deposit_amount_minor=50000,
            settlement_mode='pay_at_store_direct',
            balance_payable_to_merchant_directly=True,
        )
    # Non-CNY currency refused on pilot-city CN_GZ experience deposits.
    with pytest.raises(SecondClearingForbiddenError):
        issue_experience_deposit(
            order_id=SYNTH_ORDER_ID,
            user_id=SYNTH_USER,
            experience_type='tailor_24h',
            merchant_id='mch_1',
            city='Guangzhou',
            total_amount_minor=50000,
            deposit_amount_minor=5000,
            currency='USD',
        )
    # cn_split_pay rejects contradictory balance_payable_to_merchant_directly=True.
    with pytest.raises(SecondClearingForbiddenError):
        issue_experience_deposit(
            order_id=SYNTH_ORDER_ID,
            user_id=SYNTH_USER,
            experience_type='bilingual_dining',
            merchant_id='mch_1',
            city='Guangzhou',
            total_amount_minor=60000,
            deposit_amount_minor=10000,
            currency='CNY',
            settlement_mode='cn_split_pay',
            balance_payable_to_merchant_directly=True,
            split_channel='wechat_partner_split',
            licensed_isv_mode=True,
            split_receivers=(
                SplitReceiver('mch_1', 'direct_merchant', 'merchant_principal', 45000),
                SplitReceiver('g2c_isv_fee', 'licensed_isv_fee_account', 'platform_service_fee', 5000),
            ),
        )
    # Expanded G2C pool tokens blocked.
    for pool_payee in ('Go 2 China Settlement', 'go-2-china-pool', 'chuangjing escrow'):
        with pytest.raises(SecondClearingForbiddenError):
            issue_experience_deposit(
                order_id=SYNTH_ORDER_ID,
                user_id=SYNTH_USER,
                experience_type='hanfu_photo',
                merchant_id='mch_1',
                city='Beijing',
                total_amount_minor=40000,
                deposit_amount_minor=5000,
                balance_payee=pool_payee,
            )
    # Direct ExperienceDepositRecord rejects issued+redeemed_at and frozen+issued.
    with pytest.raises(ValueError):
        ExperienceDepositRecord(
            deposit_id='ed_' + '1' * 32,
            order_id=SYNTH_ORDER_ID,
            user_id=SYNTH_USER,
            experience_type='tailor_24h',
            merchant_id='mch_1',
            city='Guangzhou',
            legal_entity='CN_GZ',
            settlement_mode='pay_at_store_direct',
            balance_payable_to_merchant_directly=True,
            deposit_amount_minor=5000,
            balance_amount_minor=45000,
            total_amount_minor=50000,
            currency='CNY',
            reservation_slot_at=NOW,
            voucher_code_salt='a' * 32,
            voucher_code_hash='b' * 64,
            voucher_status='issued',
            redeemed_at=NOW,
        )
    with pytest.raises(ValueError):
        ExperienceDepositRecord(
            deposit_id='ed_' + '2' * 32,
            order_id=SYNTH_ORDER_ID,
            user_id=SYNTH_USER,
            experience_type='tailor_24h',
            merchant_id='mch_1',
            city='Guangzhou',
            legal_entity='CN_GZ',
            settlement_mode='pay_at_store_direct',
            balance_payable_to_merchant_directly=True,
            deposit_amount_minor=5000,
            balance_amount_minor=45000,
            total_amount_minor=50000,
            currency='CNY',
            reservation_slot_at=NOW,
            voucher_code_salt='a' * 32,
            voucher_code_hash='b' * 64,
            voucher_status='issued',
            refund_conflict_frozen=True,
            conflict_frozen_at=NOW,
        )


# ---------------------------------------------------------------------------
# 3. Embedded insurance slots (XCover & SafetyWing)
# ---------------------------------------------------------------------------
def _quote_req(**overrides) -> InsuranceQuoteRequest:
    params = dict(
        destination_country='CN',
        residence_country='US',
        trip_start=date(2027, 3, 1),
        trip_end=date(2027, 3, 10),
        traveler_count=2,
        age_band='18-39',
        currency='USD',
    )
    params.update(overrides)
    return InsuranceQuoteRequest(**params)


def test_insurance_fail_closed_when_unconfigured():
    req = _quote_req()
    xcover = XCoverAdapter(env={})
    with pytest.raises(SupplierNotConfiguredError):
        xcover.quote_policies(req)

    sw = SafetyWingAdapter(env={})
    with pytest.raises(SupplierNotConfiguredError):
        sw.quote_policies(req)

    # HTTP (non-HTTPS) base URL refused fail-closed.
    xcover_http = XCoverAdapter(env={
        ENV_XCOVER_API_KEY: 'k',
        ENV_XCOVER_PARTNER_CODE: 'p',
        ENV_XCOVER_BASE_URL: 'http://sandbox.example.invalid',
    })
    with pytest.raises(SupplierNotConfiguredError):
        xcover_http.quote_policies(req)


def test_insurance_rejects_g2c_self_underwriting_and_pii_or_dob():
    with pytest.raises(InsurancePolicyError):
        InsuranceQuote(
            quote_id='iq_1',
            supplier_id='cover_genius',
            mor_entity='Cover Genius',
            underwriter_name='G2C Self Insure',
            product_name='Travel',
            coverage_summary='Medical',
            policy_terms_url='https://insurer.example/terms',
            gross_amount_minor=3000,
            taxes_and_fees_minor=0,
            currency='USD',
            quoted_at=NOW,
            expires_at=NOW + timedelta(minutes=30),
            cancellation_summary='14-day cooling off.',
        )
    with pytest.raises(InsurancePolicyError):
        InsuranceQuote(
            quote_id='iq_2',
            supplier_id='safetywing',
            mor_entity='G2C_HK',
            underwriter_name='Tokio Marine HCC',
            product_name='Nomad',
            coverage_summary='Medical',
            policy_terms_url='https://insurer.example/terms',
            gross_amount_minor=3000,
            taxes_and_fees_minor=0,
            currency='USD',
            quoted_at=NOW,
            expires_at=NOW + timedelta(minutes=30),
            cancellation_summary='14-day cooling off.',
        )
    with pytest.raises(SensitiveDataError):
        _quote_req(extra_fields={'date_of_birth': '1990-01-01'})
    with pytest.raises(SensitiveDataError):
        InsurancePolicyRequest(
            order_id=SYNTH_ORDER_ID,
            quote_id='iq_ok',
            client_request_id='req-1',
            policyholder_email='traveler@example.com',
            traveler_count=1,
            age_band='18-39',
            extra_fields={'passport_no': 'E12345678'},
        )
    with pytest.raises(InsuranceValidationError):
        _quote_req(age_band='1990-05-01')
    # Inverted / out-of-range age bands rejected.
    for bad_band in ('999-001', '40-18', '0-121', '121+'):
        with pytest.raises(InsuranceValidationError):
            _quote_req(age_band=bad_band)
    # Expanded G2C underwriter tokens rejected.
    for bad_uw in ('Go 2 China Insurance', 'Chuangjing Mutual'):
        with pytest.raises(InsurancePolicyError):
            InsuranceQuote(
                quote_id='iq_uw',
                supplier_id='cover_genius',
                mor_entity='Cover Genius',
                underwriter_name=bad_uw,
                product_name='Travel',
                coverage_summary='Medical',
                policy_terms_url='https://insurer.example/terms',
                gross_amount_minor=3000,
                taxes_and_fees_minor=0,
                currency='USD',
                quoted_at=NOW,
                expires_at=NOW + timedelta(minutes=30),
                cancellation_summary='14-day cooling off.',
            )
    # camelCase DOB keys rejected on both quote and policy requests.
    for dob_key in ('userDOB', 'travelerDateOfBirth', 'dobYear', 'birthYear'):
        with pytest.raises(SensitiveDataError):
            _quote_req(extra_fields={dob_key: '1990-01-01'})
        with pytest.raises(SensitiveDataError):
            InsurancePolicyRequest(
                order_id=SYNTH_ORDER_ID,
                quote_id='iq_ok',
                client_request_id='req-dob',
                policyholder_email='traveler@example.com',
                traveler_count=1,
                age_band='18-39',
                extra_fields={dob_key: '1990'},
            )
    # Response models run assert_no_insurance_pii across all fields.
    with pytest.raises(SensitiveDataError):
        InsurancePolicyResult(
            supplier_id='cover_genius',
            policy_id='pol_1',
            order_id=SYNTH_ORDER_ID,
            mor_entity='Cover Genius',
            underwriter_name='Zurich',
            status='confirmed',
            policy_number='E12345678',
            gross_amount_minor=3000,
            currency='USD',
        )
    with pytest.raises(SensitiveDataError):
        InsurancePolicyStatusResult(
            supplier_id='cover_genius',
            policy_id='pol_1',
            verdict='confirmed',
            raw_status=f'card {SYNTH_CARD}',
        )
    with pytest.raises(SensitiveDataError):
        InsuranceCancelResult(
            supplier_id='safetywing',
            policy_id='pol_1',
            status='cancelled',
            refunded_amount_minor=0,
            currency='USD',
            reason='passport E12345678',
        )
    # encode_path_segment blocks traversal, slashes, whitespace and control chars.
    for bad_seg in ('', '..', '.', 'a/b', 'a\\b', ' lead', 'line\nbreak', 'ctl\x00'):
        with pytest.raises(InsuranceValidationError):
            encode_path_segment(bad_seg, 'policy_id')


def test_xcover_mock_sandbox_full_lifecycle_and_timeout_unknown():
    calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        assert request.headers.get('Authorization') == 'Bearer test-xc-key'
        assert request.headers.get('X-Partner-Code') == 'g2c-hk-test'
        if request.url.path == '/quotes':
            return httpx.Response(200, json={
                'quotes': [{
                    'id': 'xc_q_01',
                    'mor_entity': 'Cover Genius Ltd',
                    'underwriter_name': 'Zurich Insurance Company',
                    'product_name': 'China Trip Protection',
                    'coverage_summary': 'Emergency medical and trip cancellation.',
                    'policy_terms_url': 'https://terms.example.invalid/xcover',
                    'total_price_minor': 4200,
                    'tax_minor': 200,
                    'currency': 'USD',
                    'expires_at': (NOW + timedelta(minutes=30)).isoformat(),
                }],
            })
        if request.url.path == '/bookings':
            assert request.headers.get('Idempotency-Key') == 'idem-xc-1'
            return httpx.Response(200, json={
                'booking_id': 'xc_bk_01',
                'status': 'CONFIRMED',
                'mor_entity': 'Cover Genius Ltd',
                'underwriter_name': 'Zurich Insurance Company',
                'policy_number': 'POL-XC-1001',
                'total_price_minor': 4200,
                'currency': 'USD',
                'certificate_url': 'https://cert.example.invalid/xc_bk_01.pdf',
            })
        if request.url.path == '/bookings/xc_bk_01':
            return httpx.Response(200, json={'status': 'active', 'policy_number': 'POL-XC-1001'})
        if request.url.path == '/bookings/xc_bk_01/cancel':
            assert request.headers.get('Idempotency-Key')
            return httpx.Response(200, json={'status': 'cancelled', 'refunded_amount_minor': 4200, 'currency': 'USD'})
        return httpx.Response(404)

    env = {
        ENV_XCOVER_API_KEY: 'test-xc-key',
        ENV_XCOVER_PARTNER_CODE: 'g2c-hk-test',
        ENV_XCOVER_BASE_URL: 'https://sandbox.xcover.example',
    }
    adapter = XCoverAdapter(env=env, http_client=httpx.Client(transport=httpx.MockTransport(handler)), clock=lambda: NOW)
    quotes = adapter.quote_policies(_quote_req())
    assert len(quotes) == 1
    assert quotes[0].legal_entity == 'HK' and quotes[0].mode == 'L2'
    assert 'Zurich Insurance Company' in quotes[0].disclosure_en
    assert quotes[0].to_quote().product_type == 'insurance'

    pol = adapter.issue_policy(InsurancePolicyRequest(
        order_id=SYNTH_ORDER_ID,
        quote_id='xc_q_01',
        client_request_id='idem-xc-1',
        policyholder_email='traveler@example.com',
        traveler_count=2,
        age_band='18-39',
    ))
    assert pol.status == 'confirmed' and pol.legal_entity == 'HK' and pol.policy_number == 'POL-XC-1001'
    assert adapter.get_policy_status('xc_bk_01').verdict == 'confirmed'
    assert adapter.get_policy_status('missing').verdict == 'not_found'
    cancelled = adapter.cancel_policy('xc_bk_01')
    assert cancelled.status == 'cancelled' and cancelled.refunded_amount_minor == 4200

    # Mutating 5xx MUST raise SupplierTimeoutUnknownError with NO blind retry (single attempt).
    attempts = 0

    def fail_503(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(503)

    adapter_503 = XCoverAdapter(
        env=env,
        http_client=httpx.Client(transport=httpx.MockTransport(fail_503)),
        backoff_seconds=0,
    )
    with pytest.raises(SupplierTimeoutUnknownError):
        adapter_503.issue_policy(InsurancePolicyRequest(
            order_id=SYNTH_ORDER_ID,
            quote_id='xc_q_01',
            client_request_id='idem-xc-503',
            policyholder_email='traveler@example.com',
            traveler_count=1,
            age_band='18-39',
        ))
    assert attempts == 1

    # 401 -> SupplierAuthError, 400 -> InsurancePolicyRejectedError.
    adapter_401 = XCoverAdapter(
        env=env,
        http_client=httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(401))),
    )
    with pytest.raises(SupplierAuthError):
        adapter_401.quote_policies(_quote_req())
    adapter_400 = XCoverAdapter(
        env=env,
        http_client=httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(400))),
    )
    with pytest.raises(InsurancePolicyRejectedError):
        adapter_400.issue_policy(InsurancePolicyRequest(
            order_id=SYNTH_ORDER_ID,
            quote_id='xc_q_01',
            client_request_id='idem-xc-400',
            policyholder_email='traveler@example.com',
            traveler_count=1,
            age_band='18-39',
        ))


def test_safetywing_mock_sandbox_full_lifecycle_and_malformed_response():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get('X-API-Key') == 'test-sw-key'
        assert request.headers.get('X-Partner-Id') == 'g2c-sw-partner'
        if request.url.path == '/v2/quotes':
            return httpx.Response(200, json={
                'plans': [{
                    'quote_id': 'sw_q_01',
                    'mor_entity': 'SafetyWing Insurance',
                    'underwriter': 'Tokio Marine HCC',
                    'plan_name': 'Nomad Insurance Essential',
                    'coverage_summary': 'Travel medical emergency coverage.',
                    'terms_url': 'https://terms.example.invalid/safetywing',
                    'premium_minor': 5600,
                    'fees_minor': 0,
                    'currency': 'USD',
                    'expires_at': (NOW + timedelta(minutes=30)).isoformat(),
                }],
            })
        if request.url.path == '/v2/policies':
            return httpx.Response(200, json={
                'policy_id': 'sw_p_01',
                'status': 'ACTIVE',
                'mor_entity': 'SafetyWing Insurance',
                'underwriter': 'Tokio Marine HCC',
                'policy_number': 'SW-2026-999',
                'premium_minor': 5600,
                'currency': 'USD',
            })
        if request.url.path == '/v2/policies/sw_p_01':
            return httpx.Response(200, json={'status': 'active', 'policy_number': 'SW-2026-999'})
        if request.url.path == '/v2/policies/sw_p_01/cancel':
            assert request.headers.get('Idempotency-Key')
            return httpx.Response(200, json={'status': 'refunded', 'refunded_amount_minor': 5600, 'currency': 'USD'})
        return httpx.Response(404)

    env = {
        ENV_SAFETYWING_API_KEY: 'test-sw-key',
        ENV_SAFETYWING_PARTNER_ID: 'g2c-sw-partner',
        ENV_SAFETYWING_BASE_URL: 'https://sandbox.safetywing.example',
    }
    adapter = SafetyWingAdapter(
        env=env,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        clock=lambda: NOW,
    )
    quotes = adapter.quote_policies(_quote_req())
    assert len(quotes) == 1 and quotes[0].legal_entity == 'HK' and quotes[0].underwriter_name == 'Tokio Marine HCC'
    pol = adapter.issue_policy(InsurancePolicyRequest(
        order_id=SYNTH_ORDER_ID,
        quote_id='sw_q_01',
        client_request_id='idem-sw-1',
        policyholder_email='traveler@example.com',
        traveler_count=1,
        age_band='18-39',
    ))
    assert pol.status == 'confirmed' and pol.legal_entity == 'HK'
    assert adapter.get_policy_status('sw_p_01').verdict == 'confirmed'
    assert adapter.cancel_policy('sw_p_01').status == 'cancelled'

    # Non-JSON response -> SupplierProtocolError.
    bad_adapter = SafetyWingAdapter(
        env=env,
        http_client=httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, text='<html>err</html>'))),
    )
    with pytest.raises(SupplierProtocolError):
        bad_adapter.quote_policies(_quote_req())

    # SafetyWing mutating 503 MUST raise SupplierTimeoutUnknownError with NO blind retry (single request).
    sw_attempts = 0

    def sw_503(_request: httpx.Request) -> httpx.Response:
        nonlocal sw_attempts
        sw_attempts += 1
        return httpx.Response(503)

    sw_503_adapter = SafetyWingAdapter(
        env=env,
        http_client=httpx.Client(transport=httpx.MockTransport(sw_503)),
        backoff_seconds=0,
    )
    pol_req = InsurancePolicyRequest(
        order_id=SYNTH_ORDER_ID,
        quote_id='sw_q_01',
        client_request_id='idem-sw-503',
        policyholder_email='traveler@example.com',
        traveler_count=1,
        age_band='18-39',
    )
    with pytest.raises(SupplierTimeoutUnknownError):
        sw_503_adapter.issue_policy(pol_req)
    assert sw_attempts == 1

    # TimeoutException and NetworkError on mutating calls -> SupplierTimeoutUnknownError (single attempt).
    for exc_factory in (
        lambda r: httpx.ReadTimeout('timed out', request=r),
        lambda r: httpx.NetworkError('reset', request=r),
    ):
        net_attempts = 0

        def raise_exc(request: httpx.Request, ef=exc_factory) -> httpx.Response:
            nonlocal net_attempts
            net_attempts += 1
            raise ef(request)

        xc_env = {
            ENV_XCOVER_API_KEY: 'test-xc-key',
            ENV_XCOVER_PARTNER_CODE: 'g2c-hk-test',
            ENV_XCOVER_BASE_URL: 'https://sandbox.xcover.example',
        }
        xc_net = XCoverAdapter(
            env=xc_env,
            http_client=httpx.Client(transport=httpx.MockTransport(raise_exc)),
            backoff_seconds=0,
        )
        with pytest.raises(SupplierTimeoutUnknownError):
            xc_net.issue_policy(pol_req)
        assert net_attempts == 1


# ---------------------------------------------------------------------------
# 4. Pharmacist-gated bilingual medications
# ---------------------------------------------------------------------------
def test_medication_hard_gate_fail_closed():
    verified = MedicationRecord(
        medication_id=SYNTH_MED_ID,
        generic_name_en='Acetaminophen',
        generic_name_zh='对乙酰氨基酚',
        brand_examples_zh=('泰诺林', '必理通'),
        otc_class='otc_green',
        pharmacist_verified_by='RPh-CN-2026-001',
        verified_at=NOW - timedelta(days=1),
        review_status='verified',
        disclaimer_version=DISCLAIMER_VERSION,
    )
    draft = MedicationRecord(
        medication_id='med_' + '1' * 32,
        generic_name_en='Ibuprofen',
        generic_name_zh='布洛芬',
        brand_examples_zh=('芬必得',),
        otc_class='otc_green',
        pharmacist_verified_by=None,
        verified_at=None,
        review_status='draft',
    )
    pending = MedicationRecord(
        medication_id='med_' + '2' * 32,
        generic_name_en='Loratadine',
        generic_name_zh='氯雷他定',
        brand_examples_zh=('开瑞坦',),
        otc_class='otc_green',
        pharmacist_verified_by='RPh-CN-2026-001',
        verified_at=NOW - timedelta(days=1),
        review_status='pending_review',
    )
    revoked = MedicationRecord(
        medication_id='med_' + '3' * 32,
        generic_name_en='Cetirizine',
        generic_name_zh='西替利嗪',
        brand_examples_zh=('仙特明',),
        otc_class='otc_green',
        pharmacist_verified_by='RPh-CN-2026-001',
        verified_at=NOW - timedelta(days=1),
        review_status='revoked',
    )
    # Single-field-missing corrupt rows (simulated pre-existing unverified DB rows).
    missing_pharmacist = MedicationRecord(
        medication_id='med_' + '4' * 32,
        generic_name_en='Oral Rehydration Salts',
        generic_name_zh='口服补液盐',
        brand_examples_zh=(),
        otc_class='otc_green',
        pharmacist_verified_by='   ',
        verified_at=NOW - timedelta(days=1),
        review_status='verified',
    )
    missing_timestamp = MedicationRecord(
        medication_id='med_' + '5' * 32,
        generic_name_en='Loperamide',
        generic_name_zh='洛哌丁胺',
        brand_examples_zh=(),
        otc_class='otc_red',
        pharmacist_verified_by='RPh-CN-2026-001',
        verified_at=None,
        review_status='verified',
    )
    future_timestamp = MedicationRecord(
        medication_id='med_' + '6' * 32,
        generic_name_en='Smectite',
        generic_name_zh='蒙脱石散',
        brand_examples_zh=('思密达',),
        otc_class='otc_green',
        pharmacist_verified_by='RPh-CN-2026-001',
        verified_at=NOW + timedelta(days=1),
        review_status='verified',
    )

    repo = InMemoryBilingualMedicationRepository(
        initial_records=(verified, draft, pending, revoked, missing_pharmacist, missing_timestamp, future_timestamp),
    )
    # Every non-verified or single-field-missing entry is strictly invisible.
    for hidden in ('Ibuprofen', 'Loratadine', 'Cetirizine', 'Oral Rehydration Salts', 'Loperamide', 'Smectite'):
        assert repo.lookup_verified_medication(hidden, now=NOW) is None

    # Only verified entry is visible and ALWAYS includes EN/ZH disclaimers.
    assert [m.generic_name_en for m in repo.list_verified_medications(now=NOW)] == ['Acetaminophen']
    hit = repo.lookup_verified_medication('泰诺林', now=NOW)
    assert isinstance(hit, VerifiedMedicationView)
    payload = hit.to_dict()
    assert payload['disclaimer_en'] == DISCLAIMER_EN
    assert payload['disclaimer_zh'] == DISCLAIMER_ZH
    assert payload['pharmacist_verified_by'] == 'RPh-CN-2026-001'

    # Writing invalid verified row is rejected.
    with pytest.raises(MedicationNotVerifiedError):
        repo.upsert_medication(missing_pharmacist)
    with pytest.raises(MedicationNotVerifiedError):
        repo.upsert_medication(missing_timestamp)
    with pytest.raises(MedicationNotVerifiedError):
        assert_medication_verified(missing_pharmacist, now=NOW)
    assert is_pharmacist_verified(missing_timestamp, now=NOW) is False
    assert gate_verified_medication(pending, now=NOW) is None

    # Direct VerifiedMedicationView construction rejects empty disclaimer_version and future verified_at.
    with pytest.raises(MedicationNotVerifiedError):
        VerifiedMedicationView(
            medication_id=SYNTH_MED_ID,
            generic_name_en='Acetaminophen',
            generic_name_zh='对乙酰氨基酚',
            brand_examples_zh=('泰诺林',),
            otc_class='otc_green',
            pharmacist_verified_by='RPh-1',
            verified_at=datetime.now(timezone.utc) - timedelta(hours=1),
            disclaimer_version='',
        )
    with pytest.raises(MedicationNotVerifiedError):
        VerifiedMedicationView(
            medication_id=SYNTH_MED_ID,
            generic_name_en='Acetaminophen',
            generic_name_zh='对乙酰氨基酚',
            brand_examples_zh=('泰诺林',),
            otc_class='otc_green',
            pharmacist_verified_by='RPh-1',
            verified_at=datetime.now(timezone.utc) + timedelta(days=365),
            disclaimer_version=DISCLAIMER_VERSION,
        )


@pytest.mark.parametrize('bad_payload', [
    {'dosage_advice': '1 tablet'},
    {'dosageAdvice': '2 tablets'},
    {'dosage_instructions': 'after meal'},
    {'dosageInstructions': 'after meal'},
    {'recommended_dosage': '500mg'},
    {'prescription_dose': '1 pill'},
    {'doseAdvice': 'take daily'},
    {'dosage_guide': 'adult'},
    {'diagnosis': 'influenza'},
    {'diagnoses': ['flu']},
    {'cure_claim': 'fast relief'},
    {'hospital_commission': '10%'},
    {'hospitalKickbacks': '15%'},
    {'referral_fee': '200 CNY'},
    {'referralFees': '200 CNY'},
    {'commission_from_hospital': '10%'},
    {'rebate_from_hospital': '5%'},
    {'referral_bonus': '100'},
    {'note': 'dosage advice: 500mg'},
    {'note': 'recommended dose: 500mg'},
    {'note': 'suggested dose is 1 pill'},
    {'note': 'prescribed dose: 5ml'},
    {'note': 'daily dose 2 pills'},
    {'note': 'Take two tablets daily'},
    {'note': 'Take 2 tablets after dinner'},
    {'note': 'diagnosis: pneumonia'},
    {'note': 'diagnosis - common cold'},
    {'note': 'you have influenza'},
    {'note': 'we receive commission from the hospital'},
    {'note': 'hospital referral bonus'},
    {'note': 'hospital kick-back'},
    {'note': 'will heal cancer'},
    {'note': '100% effective cure'},
    {'note': 'Guaranteed cure in 2 days'},
    {'note': '包含医院返佣'},
    {'note': '用药指导'},
    {'note': '建议剂量'},
    {'note': '每日三次'},
    {'note': '每次2粒'},
    {'note': '每次服用2片'},
    {'note': '转诊费'},
    {'note': '医院提成'},
    {'note': '渠道返点'},
    {'note': '医疗诊断'},
    {'note': '疗效保证'},
    {'note': '治愈保证'},
])
def test_medication_blocks_all_redline_keys_and_claims(bad_payload):
    with pytest.raises(MedicalRedlineError):
        assert_no_medical_redline(bad_payload, context='test')

    repo = InMemoryBilingualMedicationRepository()
    clean = MedicationRecord(
        medication_id=SYNTH_MED_ID_2,
        generic_name_en='Ibuprofen',
        generic_name_zh='布洛芬',
        brand_examples_zh=('芬必得',),
        otc_class='otc_green',
        pharmacist_verified_by=None,
        verified_at=None,
        review_status='draft',
    )
    with pytest.raises(MedicalRedlineError):
        repo.upsert_medication(clean, extra_fields=bad_payload)


# ---------------------------------------------------------------------------
# 5. English expense receipt export generator
# ---------------------------------------------------------------------------
def test_expense_receipt_business_and_medical_escort_and_xss_escape():
    biz_order = _make_order(
        order_id='co_' + '1' * 32,
        legal_entity='CN_GZ',
        mor_entity='G2C_CN_GZ',
        gross_amount_minor=128000,
        currency='CNY',
        entitlement_payload={
            'service_code': BUSINESS_ESCORT_PRODUCT_CODE,
            'city': 'Guangzhou',
            'duration_label': 'Full Day',
            'service_date': '2027-04-15',
            'session_reference': 'SR-GZ-1001',
            'internal_secret_ignored': 'should-never-appear',
        },
        disclosure_snapshot={'actual_seller': 'Guangzhou Chuangjing Tech <Co.>', 'taxes_and_fees_minor': 7245},
    )
    biz_receipt = generate_expense_receipt(biz_order, export_format='html', now=NOW)
    assert biz_receipt.service_category == BUSINESS_ESCORT_PRODUCT_CODE
    assert biz_receipt.net_amount_minor == 128000 - 7245
    assert biz_receipt.fee_disclosure is None
    assert 'Guangzhou Chuangjing Technology Co., Ltd. (CN_GZ)' in biz_receipt.plain_text
    assert 'CNY 1280.00' in biz_receipt.plain_text
    assert 'CNY 72.45' in biz_receipt.plain_text
    assert 'should-never-appear' not in biz_receipt.plain_text
    assert 'should-never-appear' not in biz_receipt.html
    # Seller name HTML-escaped to prevent XSS.
    assert '<Co.>' not in biz_receipt.html
    assert '&lt;Co.&gt;' in biz_receipt.html

    med_order = _make_order(
        order_id='co_' + '2' * 32,
        legal_entity='CN_GZ',
        mor_entity='G2C_CN_GZ',
        gross_amount_minor=68000,
        currency='CNY',
        entitlement_payload={
            'service_code': MEDICAL_ESCORT_PRODUCT_CODE,
            'city': 'Shanghai',
            'duration_label': 'Half Day',
        },
        disclosure_snapshot={'actual_seller': 'G2C_CN_GZ', 'taxes_and_fees_minor': 3849},
    )
    med_receipt = generate_expense_receipt(med_order, export_format='text', now=NOW)
    assert med_receipt.service_category == MEDICAL_ESCORT_PRODUCT_CODE
    assert med_receipt.fee_disclosure == MEDICAL_FEE_DISCLOSURE_EN
    assert MEDICAL_FEE_DISCLOSURE_EN in med_receipt.plain_text
    assert MEDICAL_FEE_DISCLOSURE_EN in med_receipt.html
    assert med_receipt.json_payload['fee_disclosure'] == MEDICAL_FEE_DISCLOSURE_EN

    # Downgrading a medical escort order to hide the no-commission banner MUST fail.
    with pytest.raises(ExpenseReceiptError):
        generate_expense_receipt(med_order, service_category='general_commerce', now=NOW)

    # Persisted metadata row satisfies repository invariants.
    meta_repo = InMemoryExpenseReceiptRepository()
    meta_repo.save(med_receipt.metadata_record())
    assert len(meta_repo.list_for_account(SYNTH_USER)) == 1


def test_expense_receipt_rejects_pii_dob_kickbacks_and_erased_orders():
    assert format_minor_amount(1500, 'JPY') == 'JPY 1500'
    assert format_minor_amount(1599, 'USD') == 'USD 15.99'

    hk_order = _make_order(
        order_id='co_' + '3' * 32,
        legal_entity='HK',
        mor_entity='Cover Genius Ltd',
        product_type='insurance',
        gross_amount_minor=4200,
        currency='USD',
    )
    r_hk = generate_expense_receipt(
        hk_order,
        line_items=(
            ReceiptLineItem('Policy Premium', 1, 4000, 4000),
            ReceiptLineItem('Stamp Duty & Fees', 1, 200, 200),
        ),
        tax_amount_minor=200,
        now=NOW,
    )
    assert r_hk.json_payload['legal_entity'] == 'HK' and r_hk.net_amount_minor == 4000

    # US_NM entity label check.
    us_order = _make_order(
        order_id='co_' + '4' * 32,
        legal_entity='US_NM',
        mor_entity='G2C_US_NM',
        product_type='esim',
        gross_amount_minor=1990,
        currency='USD',
    )
    assert 'US_NM' in generate_expense_receipt(us_order, now=NOW).plain_text

    # Passport / PAN / DOB (including camelCase) / hospital commission MUST be blocked.
    for bad_snap in (
        {'actual_seller': 'Vendor', 'passport_no': 'E12345678'},
        {'actual_seller': 'Vendor', 'date_of_birth': '1991-02-03'},
        {'actual_seller': 'Vendor', 'userDOB': '1991-02-03'},
        {'actual_seller': 'Vendor', 'travelerDateOfBirth': '1991-02-03'},
        {'actual_seller': 'Vendor', 'dobYear': '1991'},
        {'actual_seller': 'Vendor', 'birthYear': '1991'},
        {'actual_seller': 'Vendor', 'note': f'Card {SYNTH_CARD}'},
        {'actual_seller': 'Vendor', 'hospital_commission': 500},
    ):
        with pytest.raises((SensitiveDataError, ExpenseReceiptError, MedicalRedlineError)):
            generate_expense_receipt(_make_order(disclosure_snapshot=bad_snap), now=NOW)

    # Uppercase service_code still classifies as cn_medical_escort with mandatory disclosure.
    upper_med = _make_order(
        order_id='co_' + '5' * 32,
        entitlement_payload={'service_code': 'CN_MEDICAL_ESCORT'},
    )
    upper_receipt = generate_expense_receipt(upper_med, now=NOW)
    assert upper_receipt.service_category == MEDICAL_ESCORT_PRODUCT_CODE
    assert upper_receipt.fee_disclosure == MEDICAL_FEE_DISCLOSURE_EN

    # Re-exporting the same order produces distinct receipt_numbers (no UNIQUE collision).
    second_export = generate_expense_receipt(
        _make_order(
            order_id='co_' + '5' * 32,
            fulfillment_status=OrderStatus.REFUNDING,
            refund_status=RefundStatus.REFUNDING,
            entitlement_payload={'service_code': 'CN_MEDICAL_ESCORT'},
        ),
        now=NOW + timedelta(minutes=5),
    )
    assert second_export.receipt_number != upper_receipt.receipt_number
    meta_repo = InMemoryExpenseReceiptRepository()
    meta_repo.save(upper_receipt.metadata_record())
    meta_repo.save(second_export.metadata_record())

    # Direct ReceiptMetadataRecord construction rejects PII/DOB/redline in redacted_summary.
    with pytest.raises((SensitiveDataError, ExpenseReceiptError, MedicalRedlineError)):
        ReceiptMetadataRecord(
            receipt_id='er_' + '7' * 32,
            order_id=SYNTH_ORDER_ID,
            account_id=SYNTH_USER,
            receipt_number='G2C-TEST-000001',
            legal_entity='CN_GZ',
            service_category='general_commerce',
            export_format='json',
            currency='CNY',
            gross_amount_minor=1000,
            tax_amount_minor=0,
            redacted_summary={'userDOB': '1990-01-01'},
            content_sha256='a' * 64,
            generated_at=NOW,
        )

    # Banner stripping uses space ' ' so surrounding words cannot concatenate past regex guards.
    with pytest.raises(MedicalRedlineError):
        _assert_receipt_safe(
            f'hospital{MEDICAL_FEE_DISCLOSURE_EN}commission',
            context='test_concat',
            allow_medical_banner=True,
        )

    # Erased order refuses export.
    erased_order = _make_order(user_id=None, erased_at=NOW)
    with pytest.raises(ExpenseReceiptError):
        generate_expense_receipt(erased_order, now=NOW)

    # Unbalanced line items refused.
    with pytest.raises(ExpenseReceiptError):
        generate_expense_receipt(
            hk_order,
            line_items=(ReceiptLineItem('Mismatch', 1, 1000, 1000),),
            now=NOW,
        )
