"""Creatrip-style deposit reservation model for pilot-city direct-contract experiences.

Supported pilot experience categories (legal_entity='CN_GZ', mode='L4'):
  - tailor_24h       (24h bespoke tailor appointment)
  - optical_30min    (30-min express eyewear fitting)
  - hanfu_photo      (Hanfu portrait photography session)
  - bilingual_dining (bilingual tasting / dining set menu)

Anti-secondary-clearing ("二清") invariants (ADR-0018 §2, §3 L4c, §4.4):
  - Online checkout collects only a reservation deposit (or 0 for pay-at-store coupons).
  - The remaining balance MUST NEVER be pooled into a G2C multi-merchant account:
      * settlement_mode='pay_at_store_direct': enforces balance_payable_to_merchant_directly=True
      * settlement_mode='cn_split_pay': enforces CNY + valid licensed-ISV SplitPayContract
        (via backend/cj_api/commerce/payments/cn_split_pay.py)
  - Compatible with jtadmin's zero-install 6-digit /redeem merchant web flow:
      * Only SHA-256(order_id:salt:code) + per-voucher hex salt are stored (never plaintext code).
      * Verification uses constant-time hmac.compare_digest.
      * Redemption is idempotent for the same merchant_ref and rejects conflicting merchants.
      * Refund/redemption conflicts freeze the voucher and commission while preserving audit fields.
"""
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import hashlib
import hmac
import re
import secrets
import threading
from typing import Any, Literal, Mapping, Protocol, Sequence

from ...orders.pii_guard import assert_no_sensitive_data, generate_safe_opaque_id
from ...orders.repository import CommerceOrder, OrderNotFoundError, OrderRepository
from ...orders.state_machine import InvalidStateTransitionError, OrderStatus, PaymentStatus
from ...payments.cn_split_pay import (
    CnSplitChannel,
    CnSplitPayContract,
    DEFAULT_MAX_PLATFORM_SPLIT_BPS,
    SecondClearingForbiddenError,
    SplitReceiver,
    build_cn_split_pay_contract,
)
from ...payments.stripe_checkout import assert_not_apple_iap
from ..esim.base import utc_now, validate_currency

ExperienceType = Literal['tailor_24h', 'optical_30min', 'hanfu_photo', 'bilingual_dining']
SettlementMode = Literal['pay_at_store_direct', 'cn_split_pay']
VoucherStatus = Literal['issued', 'redeemed', 'cancelled', 'refund_dispute_frozen', 'expired']

EXPERIENCE_TYPES: frozenset[str] = frozenset((
    'tailor_24h',
    'optical_30min',
    'hanfu_photo',
    'bilingual_dining',
))
SETTLEMENT_MODES: frozenset[str] = frozenset(('pay_at_store_direct', 'cn_split_pay'))
VOUCHER_STATUSES: frozenset[str] = frozenset((
    'issued',
    'redeemed',
    'cancelled',
    'refund_dispute_frozen',
    'expired',
))

_VOUCHER_CODE_RE = re.compile(r'^[0-9]{6}$')
_HEX32_RE = re.compile(r'^[0-9a-f]{32}$')
_HEX64_RE = re.compile(r'^[0-9a-f]{64}$')
_G2C_POOL_TOKENS = (
    'g2c',
    'go2china',
    'go 2 china',
    'go-2-china',
    'guangzhou chuangjing',
    'chuangjing',
    '创竞',
    'platform_pool',
)


@dataclass(frozen=True)
class ExperienceCatalogMetadata:
    """Static descriptive metadata only — never carries fabricated prices or availability."""

    experience_type: ExperienceType
    label_en: str
    label_zh: str
    typical_lead_time_note_en: str
    typical_lead_time_note_zh: str


EXPERIENCE_CATALOG_METADATA: Mapping[ExperienceType, ExperienceCatalogMetadata] = {
    'tailor_24h': ExperienceCatalogMetadata(
        experience_type='tailor_24h',
        label_en='24-hour bespoke tailor',
        label_zh='24 小时定制裁缝',
        typical_lead_time_note_en='Confirmed slot and fitting schedule issued by direct merchant.',
        typical_lead_time_note_zh='预约时段与量体安排以直签商户确认为准。',
    ),
    'optical_30min': ExperienceCatalogMetadata(
        experience_type='optical_30min',
        label_en='30-minute express eyewear',
        label_zh='30 分钟快速配镜',
        typical_lead_time_note_en='Prescription range and pickup time confirmed directly at the optical shop.',
        typical_lead_time_note_zh='可配度数与取镜时间以门店现场确认为准。',
    ),
    'hanfu_photo': ExperienceCatalogMetadata(
        experience_type='hanfu_photo',
        label_en='Hanfu portrait photography',
        label_zh='汉服写真体验',
        typical_lead_time_note_en='Makeup slot, costume tier, and delivery window set by the direct studio.',
        typical_lead_time_note_zh='妆造档期、服装规格与成片交付以直签工作室确认为准。',
    ),
    'bilingual_dining': ExperienceCatalogMetadata(
        experience_type='bilingual_dining',
        label_en='Bilingual dining set menu',
        label_zh='双语餐饮套餐',
        typical_lead_time_note_en='Dietary/allergen verification remains unknown unless backed by source and date.',
        typical_lead_time_note_zh='饮食/过敏原核实口径：无来源与核对日期时仅显示「未知」。',
    ),
}


class ExperienceDepositError(RuntimeError):
    """Base error for experience deposit voucher lifecycle failures."""


class VoucherCodeError(ExperienceDepositError, ValueError):
    """Raised when a 6-digit /redeem voucher code is malformed or does not match."""


class VoucherStateError(ExperienceDepositError, ValueError):
    """Raised on an invalid voucher state transition."""


class VoucherAlreadyRedeemedError(VoucherStateError):
    """Raised when a different merchant reference attempts to redeem an already redeemed voucher."""


class VoucherConflictFrozenError(VoucherStateError):
    """Raised when attempting to redeem or cancel a voucher frozen by a refund dispute."""


def _require_strict_int(value: object, field_name: str, *, min_value: int = 0) -> int:
    if type(value) is not int or value < min_value:
        raise ValueError(f'{field_name} must be an integer >= {min_value}')
    return value


def _require_non_blank(value: object, field_name: str, *, max_len: int = 128) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{field_name} is required')
    cleaned = value.strip()
    if len(cleaned) > max_len:
        raise ValueError(f'{field_name} must be <= {max_len} characters')
    assert_no_sensitive_data(cleaned, context=f'experience_deposit.{field_name}')
    return cleaned


def _require_aware_utc(value: datetime, field_name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f'{field_name} must be timezone-aware')
    return value.astimezone(timezone.utc)


def _is_g2c_pool(payee: str) -> bool:
    lower = payee.strip().lower()
    return any(token in lower for token in _G2C_POOL_TOKENS)


def generate_voucher_code() -> str:
    """Generate a cryptographically random 6-digit numeric voucher code for /redeem."""
    return f'{secrets.randbelow(1_000_000):06d}'


def generate_voucher_salt() -> str:
    """Generate a 128-bit lowercase hex salt bound to a single deposit voucher."""
    return secrets.token_hex(16)


def hash_voucher_code(*, order_id: str, salt: str, code: str) -> str:
    """Compute SHA-256 digest of ``order_id:salt:code`` (never store plaintext 6-digit code)."""
    if not isinstance(order_id, str) or not order_id.strip():
        raise ValueError('order_id is required to hash voucher code')
    if not isinstance(salt, str) or not _HEX32_RE.fullmatch(salt):
        raise ValueError('voucher_code_salt must be 32 lowercase hex chars')
    if not isinstance(code, str) or not _VOUCHER_CODE_RE.fullmatch(code):
        raise VoucherCodeError('voucher code must be exactly 6 ASCII digits')
    material = f'{order_id.strip()}:{salt}:{code}'.encode('utf-8')
    return hashlib.sha256(material).hexdigest()


@dataclass(frozen=True)
class ExperienceDepositRecord:
    """Persistent representation aligned with public.cj_commerce_experience_deposits."""

    deposit_id: str
    order_id: str
    user_id: str | None
    experience_type: ExperienceType
    merchant_id: str
    city: str
    legal_entity: Literal['CN_GZ']
    settlement_mode: SettlementMode
    balance_payable_to_merchant_directly: bool
    deposit_amount_minor: int
    balance_amount_minor: int
    total_amount_minor: int
    currency: str
    reservation_slot_at: datetime | None
    voucher_code_salt: str
    voucher_code_hash: str
    voucher_status: VoucherStatus
    redeemed_at: datetime | None = None
    redeemed_by_merchant_ref: str | None = None
    refund_conflict_frozen: bool = False
    conflict_reason: str | None = None
    conflict_frozen_at: datetime | None = None
    erased_at: datetime | None = None
    created_at: datetime = None  # type: ignore[assignment]
    updated_at: datetime = None  # type: ignore[assignment]
    split_pay_contract: CnSplitPayContract | None = None
    balance_collected_by_g2c: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.deposit_id, str) or not re.fullmatch(r'^ed_[0-9a-f]{32}$', self.deposit_id):
            raise ValueError('deposit_id must match ed_<32 hex>')
        if not isinstance(self.order_id, str) or not self.order_id.strip():
            raise ValueError('order_id is required')
        if self.user_id is not None:
            _require_non_blank(self.user_id, 'user_id', max_len=256)
        if self.experience_type not in EXPERIENCE_TYPES:
            raise ValueError(f'unsupported experience_type: {self.experience_type!r}')
        clean_merchant = _require_non_blank(self.merchant_id, 'merchant_id', max_len=128)
        clean_city = _require_non_blank(self.city, 'city', max_len=64)
        if self.legal_entity != 'CN_GZ':
            raise SecondClearingForbiddenError(
                f'pilot-city experience deposits require legal_entity=CN_GZ, got {self.legal_entity!r}'
            )
        if self.settlement_mode not in SETTLEMENT_MODES:
            raise ValueError(f'unsupported settlement_mode: {self.settlement_mode!r}')
        if self.balance_collected_by_g2c:
            raise SecondClearingForbiddenError(
                'secondary clearing ("二清") forbidden: balance must NEVER be collected into G2C'
            )
        _require_strict_int(self.deposit_amount_minor, 'deposit_amount_minor')
        _require_strict_int(self.balance_amount_minor, 'balance_amount_minor')
        _require_strict_int(self.total_amount_minor, 'total_amount_minor')
        if self.deposit_amount_minor + self.balance_amount_minor != self.total_amount_minor:
            raise ValueError('deposit_amount_minor + balance_amount_minor must equal total_amount_minor')
        clean_currency = validate_currency(self.currency)
        if clean_currency != 'CNY':
            raise SecondClearingForbiddenError(
                f'pilot-city experience deposits require currency=CNY, got {clean_currency!r}'
            )
        if self.settlement_mode == 'pay_at_store_direct':
            if self.balance_payable_to_merchant_directly is not True:
                raise SecondClearingForbiddenError(
                    'pay_at_store_direct requires balance_payable_to_merchant_directly=True'
                )
            if self.deposit_amount_minor >= self.total_amount_minor:
                raise SecondClearingForbiddenError(
                    'pay_at_store_direct requires deposit_amount_minor < total_amount_minor'
                )
        if self.settlement_mode == 'cn_split_pay':
            if self.balance_payable_to_merchant_directly is not False:
                raise SecondClearingForbiddenError(
                    'cn_split_pay requires balance_payable_to_merchant_directly=False'
                )
            if self.split_pay_contract is None or self.split_pay_contract.licensed_isv_mode is not True:
                raise SecondClearingForbiddenError(
                    'cn_split_pay requires a validated licensed-ISV CnSplitPayContract'
                )
        if not _HEX32_RE.fullmatch(self.voucher_code_salt):
            raise ValueError('voucher_code_salt must be 32 lowercase hex chars')
        if not _HEX64_RE.fullmatch(self.voucher_code_hash):
            raise ValueError('voucher_code_hash must be 64 lowercase hex chars')
        if self.voucher_status not in VOUCHER_STATUSES:
            raise ValueError(f'unsupported voucher_status: {self.voucher_status!r}')
        if self.voucher_status == 'issued' and (
            self.redeemed_at is not None or self.redeemed_by_merchant_ref is not None
        ):
            raise ValueError('issued status cannot carry redeemed_at or redeemed_by_merchant_ref')
        if self.voucher_status == 'redeemed' and (
            self.redeemed_at is None or not (self.redeemed_by_merchant_ref and self.redeemed_by_merchant_ref.strip())
        ):
            raise ValueError('redeemed status requires redeemed_at and redeemed_by_merchant_ref')
        if self.voucher_status == 'refund_dispute_frozen' and not self.refund_conflict_frozen:
            raise ValueError('refund_dispute_frozen status requires refund_conflict_frozen=True')
        if self.refund_conflict_frozen and self.voucher_status == 'issued':
            raise ValueError('refund_conflict_frozen=True cannot remain in issued status')
        if self.refund_conflict_frozen and self.conflict_frozen_at is None:
            raise ValueError('refund_conflict_frozen=True requires conflict_frozen_at')
        if self.conflict_reason is not None:
            assert_no_sensitive_data(self.conflict_reason, context='experience_deposit.conflict_reason')
        if self.redeemed_by_merchant_ref is not None:
            assert_no_sensitive_data(
                self.redeemed_by_merchant_ref, context='experience_deposit.redeemed_by_merchant_ref'
            )
        slot_utc = (
            _require_aware_utc(self.reservation_slot_at, 'reservation_slot_at')
            if self.reservation_slot_at is not None else None
        )
        redeemed_utc = (
            _require_aware_utc(self.redeemed_at, 'redeemed_at') if self.redeemed_at is not None else None
        )
        frozen_utc = (
            _require_aware_utc(self.conflict_frozen_at, 'conflict_frozen_at')
            if self.conflict_frozen_at is not None else None
        )
        erased_utc = _require_aware_utc(self.erased_at, 'erased_at') if self.erased_at is not None else None
        created_utc = _require_aware_utc(self.created_at, 'created_at') if self.created_at is not None else utc_now()
        updated_utc = _require_aware_utc(self.updated_at, 'updated_at') if self.updated_at is not None else created_utc

        object.__setattr__(self, 'merchant_id', clean_merchant)
        object.__setattr__(self, 'city', clean_city)
        object.__setattr__(self, 'currency', clean_currency)
        object.__setattr__(self, 'reservation_slot_at', slot_utc)
        object.__setattr__(self, 'redeemed_at', redeemed_utc)
        object.__setattr__(self, 'conflict_frozen_at', frozen_utc)
        object.__setattr__(self, 'erased_at', erased_utc)
        object.__setattr__(self, 'created_at', created_utc)
        object.__setattr__(self, 'updated_at', updated_utc)

    @property
    def commission_frozen(self) -> bool:
        """Commission settlement must remain frozen during any refund/redemption dispute."""
        return self.refund_conflict_frozen

    @property
    def metadata(self) -> ExperienceCatalogMetadata:
        return EXPERIENCE_CATALOG_METADATA[self.experience_type]

    def to_db_row(self) -> dict[str, object]:
        """Serialize strictly persistent columns (never emits any plaintext 6-digit code)."""
        return {
            'deposit_id': self.deposit_id,
            'order_id': self.order_id,
            'user_id': self.user_id,
            'experience_type': self.experience_type,
            'merchant_id': self.merchant_id,
            'city': self.city,
            'legal_entity': self.legal_entity,
            'settlement_mode': self.settlement_mode,
            'balance_payable_to_merchant_directly': self.balance_payable_to_merchant_directly,
            'deposit_amount_minor': self.deposit_amount_minor,
            'balance_amount_minor': self.balance_amount_minor,
            'total_amount_minor': self.total_amount_minor,
            'currency': self.currency,
            'reservation_slot_at': self.reservation_slot_at.isoformat() if self.reservation_slot_at else None,
            'voucher_code_salt': self.voucher_code_salt,
            'voucher_code_hash': self.voucher_code_hash,
            'voucher_status': self.voucher_status,
            'redeemed_at': self.redeemed_at.isoformat() if self.redeemed_at else None,
            'redeemed_by_merchant_ref': self.redeemed_by_merchant_ref,
            'refund_conflict_frozen': self.refund_conflict_frozen,
            'conflict_reason': self.conflict_reason,
            'conflict_frozen_at': self.conflict_frozen_at.isoformat() if self.conflict_frozen_at else None,
            'erased_at': self.erased_at.isoformat() if self.erased_at else None,
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat(),
        }


@dataclass(frozen=True)
class IssuedExperienceVoucher:
    """Bundle returned at creation time so the 6-digit code is delivered once to Travel Wallet."""

    record: ExperienceDepositRecord
    plaintext_code: str

    def redeem_disclosure(self) -> dict[str, object]:
        return {
            'deposit_id': self.record.deposit_id,
            'order_id': self.record.order_id,
            'experience_type': self.record.experience_type,
            'merchant_id': self.record.merchant_id,
            'city': self.record.city,
            'settlement_mode': self.record.settlement_mode,
            'balance_payable_to_merchant_directly': self.record.balance_payable_to_merchant_directly,
            'deposit_amount_minor': self.record.deposit_amount_minor,
            'balance_amount_minor': self.record.balance_amount_minor,
            'total_amount_minor': self.record.total_amount_minor,
            'currency': self.record.currency,
            'voucher_status': self.record.voucher_status,
            'notice_en': (
                'Online deposit secures your appointment only. Remaining balance is settled '
                'directly with the merchant or via licensed payment split.'
            ),
            'notice_zh': '线上订金仅锁定预约席位；尾款到店直接付给商户或经持牌服务商分账结算。',
        }


def issue_experience_deposit(
    *,
    order_id: str,
    user_id: str,
    experience_type: ExperienceType,
    merchant_id: str,
    city: str,
    total_amount_minor: int,
    deposit_amount_minor: int,
    currency: str = 'CNY',
    settlement_mode: SettlementMode = 'pay_at_store_direct',
    balance_payable_to_merchant_directly: bool = True,
    balance_payee: str | None = None,
    reservation_slot_at: datetime | None = None,
    legal_entity: str = 'CN_GZ',
    payment_channel: str | None = None,
    split_channel: CnSplitChannel | None = None,
    split_receivers: Sequence[SplitReceiver] | None = None,
    licensed_isv_mode: bool = False,
    max_platform_split_bps: int = DEFAULT_MAX_PLATFORM_SPLIT_BPS,
    voucher_code: str | None = None,
    now: datetime | None = None,
) -> IssuedExperienceVoucher:
    """Create a Creatrip-style deposit reservation voucher enforcing anti-secondary-clearing rules."""
    assert_not_apple_iap(payment_channel)
    if legal_entity != 'CN_GZ':
        raise SecondClearingForbiddenError(
            f'pilot-city experience deposits must run under CN_GZ, got {legal_entity!r}'
        )
    if experience_type not in EXPERIENCE_TYPES:
        raise ValueError(f'unsupported experience_type: {experience_type!r}')
    if settlement_mode not in SETTLEMENT_MODES:
        raise ValueError(f'unsupported settlement_mode: {settlement_mode!r}')
    _require_strict_int(total_amount_minor, 'total_amount_minor', min_value=0)
    _require_strict_int(deposit_amount_minor, 'deposit_amount_minor', min_value=0)
    if deposit_amount_minor > total_amount_minor:
        raise ValueError('deposit_amount_minor cannot exceed total_amount_minor')
    balance_amount_minor = total_amount_minor - deposit_amount_minor
    clean_currency = validate_currency(currency)
    if clean_currency != 'CNY':
        raise SecondClearingForbiddenError(
            f'pilot-city experience deposits require currency=CNY, got {clean_currency!r}'
        )
    clean_merchant = _require_non_blank(merchant_id, 'merchant_id', max_len=128)
    clean_city = _require_non_blank(city, 'city', max_len=64)
    clean_order_id = _require_non_blank(order_id, 'order_id', max_len=128)
    clean_user_id = _require_non_blank(user_id, 'user_id', max_len=256)

    if balance_payee is not None and _is_g2c_pool(balance_payee):
        raise SecondClearingForbiddenError(
            'secondary clearing ("二清") forbidden: balance_payee cannot point to a G2C pool'
        )

    split_contract: CnSplitPayContract | None = None
    if settlement_mode == 'pay_at_store_direct':
        if balance_payable_to_merchant_directly is not True:
            raise SecondClearingForbiddenError(
                'pay_at_store_direct requires balance_payable_to_merchant_directly=True'
            )
        if deposit_amount_minor >= total_amount_minor:
            raise SecondClearingForbiddenError(
                'pay_at_store_direct requires deposit_amount_minor < total_amount_minor '
                '(100% online collection cannot masquerade as pay-at-store)'
            )
    else:
        if balance_payable_to_merchant_directly is not False:
            raise SecondClearingForbiddenError(
                'cn_split_pay requires balance_payable_to_merchant_directly=False'
            )
        if split_channel is None or split_receivers is None:
            raise SecondClearingForbiddenError(
                'cn_split_pay requires split_channel and split_receivers with licensed_isv_mode=True'
            )
        if balance_amount_minor <= 0:
            raise SecondClearingForbiddenError(
                'cn_split_pay requires a positive balance_amount_minor to split to direct_merchant'
            )
        split_contract = build_cn_split_pay_contract(
            legal_entity='CN_GZ',
            channel=split_channel,
            order_id=clean_order_id,
            total_amount_minor=balance_amount_minor,
            currency=clean_currency,
            licensed_isv_mode=licensed_isv_mode,
            split_receivers=split_receivers,
            max_platform_split_bps=max_platform_split_bps,
            payment_channel=payment_channel,
        )

    code = generate_voucher_code() if voucher_code is None else voucher_code.strip()
    if not _VOUCHER_CODE_RE.fullmatch(code):
        raise VoucherCodeError('voucher code must be exactly 6 ASCII digits')
    salt = generate_voucher_salt()
    code_hash = hash_voucher_code(order_id=clean_order_id, salt=salt, code=code)
    stamp = utc_now() if now is None else _require_aware_utc(now, 'now')

    record = ExperienceDepositRecord(
        deposit_id=generate_safe_opaque_id('ed', 16),
        order_id=clean_order_id,
        user_id=clean_user_id,
        experience_type=experience_type,
        merchant_id=clean_merchant,
        city=clean_city,
        legal_entity='CN_GZ',
        settlement_mode=settlement_mode,
        balance_payable_to_merchant_directly=bool(balance_payable_to_merchant_directly),
        deposit_amount_minor=deposit_amount_minor,
        balance_amount_minor=balance_amount_minor,
        total_amount_minor=total_amount_minor,
        currency=clean_currency,
        reservation_slot_at=reservation_slot_at,
        voucher_code_salt=salt,
        voucher_code_hash=code_hash,
        voucher_status='issued',
        created_at=stamp,
        updated_at=stamp,
        split_pay_contract=split_contract,
        balance_collected_by_g2c=False,
    )
    return IssuedExperienceVoucher(record=record, plaintext_code=code)


def verify_voucher_code(record: ExperienceDepositRecord, voucher_code: str) -> bool:
    """Constant-time verification of a 6-digit /redeem code against the salted hash."""
    if not isinstance(voucher_code, str):
        return False
    candidate = voucher_code.strip()
    if not _VOUCHER_CODE_RE.fullmatch(candidate):
        return False
    expected = hash_voucher_code(
        order_id=record.order_id,
        salt=record.voucher_code_salt,
        code=candidate,
    )
    return hmac.compare_digest(expected, record.voucher_code_hash)


def redeem_experience_deposit(
    record: ExperienceDepositRecord,
    *,
    voucher_code: str,
    merchant_id: str,
    merchant_ref: str,
    now: datetime | None = None,
) -> tuple[ExperienceDepositRecord, bool]:
    """Idempotently redeem a 6-digit experience voucher.

    Returns ``(record, changed)``. Replaying the same ``merchant_ref`` on an already-redeemed
    voucher returns ``(record, False)``. Conflicting merchants or refund-frozen vouchers fail closed.
    """
    clean_merchant_id = _require_non_blank(merchant_id, 'merchant_id', max_len=128)
    clean_merchant_ref = _require_non_blank(merchant_ref, 'merchant_ref', max_len=128)
    if record.erased_at is not None:
        raise VoucherStateError('cannot redeem an erased experience deposit')
    if clean_merchant_id != record.merchant_id:
        raise VoucherCodeError('merchant_id does not match voucher issuer')
    if not verify_voucher_code(record, voucher_code):
        raise VoucherCodeError('invalid 6-digit voucher code')
    if record.refund_conflict_frozen or record.voucher_status == 'refund_dispute_frozen':
        raise VoucherConflictFrozenError(
            'voucher is frozen due to refund dispute; redemption refused pending resolution'
        )
    if record.voucher_status == 'redeemed':
        if record.redeemed_by_merchant_ref == clean_merchant_ref:
            return record, False
        raise VoucherAlreadyRedeemedError(
            'voucher already redeemed by a different merchant reference'
        )
    if record.voucher_status != 'issued':
        raise VoucherStateError(f'cannot redeem voucher in status {record.voucher_status!r}')
    stamp = utc_now() if now is None else _require_aware_utc(now, 'now')
    updated = replace(
        record,
        voucher_status='redeemed',
        redeemed_at=stamp,
        redeemed_by_merchant_ref=clean_merchant_ref,
        updated_at=stamp,
    )
    return updated, True


def freeze_refund_conflict(
    record: ExperienceDepositRecord,
    *,
    reason: str,
    now: datetime | None = None,
) -> tuple[ExperienceDepositRecord, bool]:
    """Freeze voucher and commission settlement on redemption/refund conflict (preserves audit trail)."""
    clean_reason = _require_non_blank(reason, 'reason', max_len=256)
    if record.erased_at is not None:
        raise VoucherStateError('cannot freeze an erased experience deposit')
    if record.voucher_status == 'refund_dispute_frozen' and record.refund_conflict_frozen:
        if record.conflict_reason == clean_reason:
            return record, False
        raise VoucherConflictFrozenError('voucher already frozen with a different conflict reason')
    if record.voucher_status not in ('issued', 'redeemed'):
        raise VoucherStateError(
            f'cannot freeze refund conflict from status {record.voucher_status!r}'
        )
    stamp = utc_now() if now is None else _require_aware_utc(now, 'now')
    updated = replace(
        record,
        voucher_status='refund_dispute_frozen',
        refund_conflict_frozen=True,
        conflict_reason=clean_reason,
        conflict_frozen_at=stamp,
        updated_at=stamp,
    )
    return updated, True


def cancel_experience_deposit(
    record: ExperienceDepositRecord,
    *,
    now: datetime | None = None,
) -> ExperienceDepositRecord:
    """Cancel an unredeemed, non-frozen experience deposit voucher."""
    if record.erased_at is not None:
        raise VoucherStateError('cannot cancel an erased experience deposit')
    if record.refund_conflict_frozen or record.voucher_status == 'refund_dispute_frozen':
        raise VoucherConflictFrozenError(
            'voucher is frozen due to refund dispute; resolve dispute before cancelling'
        )
    if record.voucher_status == 'redeemed':
        raise VoucherStateError(
            'cannot cancel an already redeemed voucher directly; call freeze_refund_conflict instead'
        )
    if record.voucher_status == 'cancelled':
        return record
    if record.voucher_status != 'issued':
        raise VoucherStateError(f'cannot cancel voucher in status {record.voucher_status!r}')
    stamp = utc_now() if now is None else _require_aware_utc(now, 'now')
    return replace(record, voucher_status='cancelled', updated_at=stamp)


def expire_experience_deposit(
    record: ExperienceDepositRecord,
    *,
    expires_at: datetime,
    now: datetime | None = None,
) -> ExperienceDepositRecord:
    """Transition an issued voucher to expired only once ``now >= expires_at``."""
    expiry_utc = _require_aware_utc(expires_at, 'expires_at')
    stamp = utc_now() if now is None else _require_aware_utc(now, 'now')
    if record.voucher_status == 'expired':
        return record
    if record.voucher_status != 'issued':
        raise VoucherStateError(f'cannot expire voucher in status {record.voucher_status!r}')
    if stamp < expiry_utc:
        raise VoucherStateError('voucher has not reached expiry timestamp yet')
    return replace(record, voucher_status='expired', updated_at=stamp)


_REFUND_BLOCKING_ORDER_STATUSES: frozenset[OrderStatus] = frozenset((
    OrderStatus.REFUNDING,
    OrderStatus.REFUNDED,
    OrderStatus.PARTIALLY_REFUNDED,
))
_REFUND_BLOCKING_PAYMENT_STATUSES: frozenset[PaymentStatus] = frozenset((
    PaymentStatus.REFUNDING,
    PaymentStatus.REFUNDED,
    PaymentStatus.PARTIALLY_REFUNDED,
))


class ExperienceDepositRepository(Protocol):
    """Repository managing cj_commerce_experience_deposits with deterministic order->deposit lock ordering."""

    def save(self, record: ExperienceDepositRecord) -> ExperienceDepositRecord: ...
    def get_by_order_id(self, order_id: str) -> ExperienceDepositRecord | None: ...
    def guard_refund_and_freeze_if_redeemed(
        self,
        *,
        order_repo: OrderRepository,
        order_id: str,
        reason: str,
        now: datetime | None = None,
    ) -> tuple[ExperienceDepositRecord | None, bool]: ...
    def guard_and_begin_refund(
        self,
        *,
        order_repo: OrderRepository,
        order_id: str,
        reason: str,
        now: datetime | None = None,
    ) -> tuple[CommerceOrder, ExperienceDepositRecord | None, bool]: ...
    def cancel_if_unredeemed(
        self,
        *,
        order_repo: OrderRepository,
        order_id: str,
        now: datetime | None = None,
    ) -> ExperienceDepositRecord | None: ...
    def freeze_for_dispute(
        self,
        *,
        order_repo: OrderRepository,
        order_id: str,
        reason: str,
        now: datetime | None = None,
    ) -> ExperienceDepositRecord | None: ...
    def redeem_with_order_lock(
        self,
        *,
        order_repo: OrderRepository,
        order_id: str,
        voucher_code: str,
        merchant_id: str,
        merchant_ref: str,
        now: datetime | None = None,
    ) -> tuple[ExperienceDepositRecord, bool]: ...


class InMemoryExperienceDepositRepository:
    """Thread-safe in-memory repository preserving fixed lock order: order_repo._lock -> deposit._lock."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._by_order_id: dict[str, ExperienceDepositRecord] = {}

    def _order_lock(self, order_repo: OrderRepository):
        lock = getattr(order_repo, '_lock', None)
        return lock if lock is not None else self._lock

    def save(self, record: ExperienceDepositRecord) -> ExperienceDepositRecord:
        with self._lock:
            self._by_order_id[record.order_id] = record
            return record

    def get_by_order_id(self, order_id: str) -> ExperienceDepositRecord | None:
        with self._lock:
            return self._by_order_id.get(order_id)

    def guard_refund_and_freeze_if_redeemed(
        self,
        *,
        order_repo: OrderRepository,
        order_id: str,
        reason: str,
        now: datetime | None = None,
    ) -> tuple[ExperienceDepositRecord | None, bool]:
        """Lock order -> deposit; block refund and freeze dispute if voucher is redeemed or already frozen."""
        stamp = utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._order_lock(order_repo), self._lock:
            rec = self._by_order_id.get(order_id)
            if rec is None:
                return None, False
            if rec.voucher_status == 'refund_dispute_frozen' or rec.refund_conflict_frozen:
                return rec, True
            if rec.voucher_status == 'redeemed':
                frozen, _ = freeze_refund_conflict(rec, reason=reason, now=stamp)
                self._by_order_id[order_id] = frozen
                return frozen, True
            return rec, False

    def guard_and_begin_refund(
        self,
        *,
        order_repo: OrderRepository,
        order_id: str,
        reason: str,
        now: datetime | None = None,
    ) -> tuple[CommerceOrder, ExperienceDepositRecord | None, bool]:
        """Atomically lock orders -> deposits, freeze if redeemed, or transition order to REFUNDING before unlocking."""
        stamp = utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._order_lock(order_repo), self._lock:
            order = order_repo.get_order(order_id)
            if order is None:
                raise OrderNotFoundError(order_id)
            rec = self._by_order_id.get(order_id)
            if order.fulfillment_status is OrderStatus.REFUNDED:
                return order, rec, False
            if order.fulfillment_status is OrderStatus.REFUNDING:
                raise InvalidStateTransitionError('refund_in_progress_reconcile_required')
            if order.payment_status in (PaymentStatus.UNPAID, PaymentStatus.PENDING, PaymentStatus.FAILED):
                raise InvalidStateTransitionError('order_not_paid')
            if order.entitlement_payload.get('dispute_frozen'):
                raise InvalidStateTransitionError('order_dispute_frozen')
            if order.entitlement_payload.get('refund_dispute_frozen'):
                return order, rec, True
            if rec is not None and (
                rec.voucher_status in ('redeemed', 'refund_dispute_frozen') or rec.refund_conflict_frozen
            ):
                if rec.voucher_status == 'redeemed' and not rec.refund_conflict_frozen:
                    rec, _ = freeze_refund_conflict(rec, reason=reason, now=stamp)
                    self._by_order_id[order_id] = rec
                frozen_ent = dict(order.entitlement_payload)
                frozen_ent['refund_dispute_frozen'] = True
                frozen_ent['voucher_status'] = 'refund_dispute_frozen'
                frozen_ent['commission_frozen'] = True
                frozen_ent['deposit_id'] = rec.deposit_id
                order = order_repo.update_entitlement_payload(order_id, frozen_ent, now=stamp)
                return order, rec, True
            order = order_repo.transition_order(order_id, OrderStatus.REFUNDING, now=stamp)
            return order, rec, False

    def cancel_if_unredeemed(
        self,
        *,
        order_repo: OrderRepository,
        order_id: str,
        now: datetime | None = None,
    ) -> ExperienceDepositRecord | None:
        stamp = utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._order_lock(order_repo), self._lock:
            rec = self._by_order_id.get(order_id)
            if rec is None or rec.voucher_status != 'issued':
                return rec
            cancelled = cancel_experience_deposit(rec, now=stamp)
            self._by_order_id[order_id] = cancelled
            return cancelled

    def freeze_for_dispute(
        self,
        *,
        order_repo: OrderRepository,
        order_id: str,
        reason: str,
        now: datetime | None = None,
    ) -> ExperienceDepositRecord | None:
        stamp = utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._order_lock(order_repo), self._lock:
            rec = self._by_order_id.get(order_id)
            if rec is None:
                return None
            if rec.voucher_status in ('issued', 'redeemed'):
                frozen, _ = freeze_refund_conflict(rec, reason=reason, now=stamp)
                self._by_order_id[order_id] = frozen
                return frozen
            return rec

    def redeem_with_order_lock(
        self,
        *,
        order_repo: OrderRepository,
        order_id: str,
        voucher_code: str,
        merchant_id: str,
        merchant_ref: str,
        now: datetime | None = None,
    ) -> tuple[ExperienceDepositRecord, bool]:
        """Atomically lock order -> deposit; block & freeze if order is refunding/refunded/disputed."""
        stamp = utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._order_lock(order_repo), self._lock:
            order = order_repo.get_order(order_id)
            rec = self._by_order_id.get(order_id)
            if rec is None:
                raise VoucherStateError(f'experience deposit not found for order {order_id}')
            if order is not None and (
                order.fulfillment_status in _REFUND_BLOCKING_ORDER_STATUSES
                or order.payment_status in _REFUND_BLOCKING_PAYMENT_STATUSES
                or bool(order.entitlement_payload.get('refund_dispute_frozen'))
                or bool(order.entitlement_payload.get('dispute_frozen'))
            ):
                if rec.voucher_status in ('issued', 'redeemed') and not rec.refund_conflict_frozen:
                    frozen, _ = freeze_refund_conflict(
                        rec,
                        reason=f'redemption_blocked_order_status:{order.fulfillment_status.value}',
                        now=stamp,
                    )
                    self._by_order_id[order_id] = frozen
                raise VoucherConflictFrozenError(
                    f'cannot redeem voucher while order is {order.fulfillment_status.value} or dispute-frozen'
                )
            updated, changed = redeem_experience_deposit(
                rec,
                voucher_code=voucher_code,
                merchant_id=merchant_id,
                merchant_ref=merchant_ref,
                now=stamp,
            )
            if changed:
                self._by_order_id[order_id] = updated
            return updated, changed


_DEPOSIT_COLUMNS = (
    'deposit_id, order_id, user_id, experience_type, merchant_id, city, legal_entity, '
    'settlement_mode, balance_payable_to_merchant_directly, deposit_amount_minor, '
    'balance_amount_minor, total_amount_minor, currency, reservation_slot_at, '
    'voucher_code_salt, voucher_code_hash, voucher_status, redeemed_at, '
    'redeemed_by_merchant_ref, refund_conflict_frozen, conflict_reason, conflict_frozen_at, '
    'erased_at, created_at, updated_at'
)


def _row_to_deposit(row: tuple[Any, ...]) -> ExperienceDepositRecord:
    return ExperienceDepositRecord(
        deposit_id=row[0],
        order_id=row[1],
        user_id=row[2],
        experience_type=row[3],
        merchant_id=row[4],
        city=row[5],
        legal_entity=row[6],
        settlement_mode=row[7],
        balance_payable_to_merchant_directly=bool(row[8]),
        deposit_amount_minor=int(row[9]),
        balance_amount_minor=int(row[10]),
        total_amount_minor=int(row[11]),
        currency=row[12],
        reservation_slot_at=row[13],
        voucher_code_salt=row[14],
        voucher_code_hash=row[15],
        voucher_status=row[16],
        redeemed_at=row[17],
        redeemed_by_merchant_ref=row[18],
        refund_conflict_frozen=bool(row[19]),
        conflict_reason=row[20],
        conflict_frozen_at=row[21],
        erased_at=row[22],
        created_at=row[23],
        updated_at=row[24],
    )


class PostgresExperienceDepositRepository:
    """PostgreSQL repository enforcing single-tx FOR UPDATE lock order: orders -> experience_deposits."""

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def save(self, record: ExperienceDepositRecord) -> ExperienceDepositRecord:
        with self._conn.cursor() as cur:
            cur.execute(
                'INSERT INTO public.cj_commerce_experience_deposits ('
                'deposit_id, order_id, user_id, experience_type, merchant_id, city, legal_entity, '
                'settlement_mode, balance_payable_to_merchant_directly, deposit_amount_minor, '
                'balance_amount_minor, total_amount_minor, currency, reservation_slot_at, '
                'voucher_code_salt, voucher_code_hash, voucher_status, redeemed_at, '
                'redeemed_by_merchant_ref, refund_conflict_frozen, conflict_reason, conflict_frozen_at, '
                'created_at, updated_at'
                ') VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) '
                f'RETURNING {_DEPOSIT_COLUMNS}',
                (
                    record.deposit_id, record.order_id, record.user_id, record.experience_type,
                    record.merchant_id, record.city, record.legal_entity, record.settlement_mode,
                    record.balance_payable_to_merchant_directly, record.deposit_amount_minor,
                    record.balance_amount_minor, record.total_amount_minor, record.currency,
                    record.reservation_slot_at, record.voucher_code_salt, record.voucher_code_hash,
                    record.voucher_status, record.redeemed_at, record.redeemed_by_merchant_ref,
                    record.refund_conflict_frozen, record.conflict_reason, record.conflict_frozen_at,
                    record.created_at, record.updated_at,
                ),
            )
            return _row_to_deposit(cur.fetchone())

    def get_by_order_id(self, order_id: str) -> ExperienceDepositRecord | None:
        with self._conn.cursor() as cur:
            cur.execute(
                f'SELECT {_DEPOSIT_COLUMNS} FROM public.cj_commerce_experience_deposits WHERE order_id = %s',
                (order_id,),
            )
            row = cur.fetchone()
        return None if row is None else _row_to_deposit(row)

    def _lock_order_then_deposit(self, cur: Any, order_id: str) -> tuple[tuple[Any, ...] | None, ExperienceDepositRecord | None]:
        # Fixed lock ordering: cj_commerce_orders FIRST, then cj_commerce_experience_deposits.
        cur.execute(
            'SELECT order_id, payment_status, fulfillment_status, entitlement_payload '
            'FROM public.cj_commerce_orders WHERE order_id = %s FOR UPDATE',
            (order_id,),
        )
        order_row = cur.fetchone()
        cur.execute(
            f'SELECT {_DEPOSIT_COLUMNS} FROM public.cj_commerce_experience_deposits '
            'WHERE order_id = %s FOR UPDATE',
            (order_id,),
        )
        dep_row = cur.fetchone()
        return order_row, (None if dep_row is None else _row_to_deposit(dep_row))

    def _persist_update(self, cur: Any, record: ExperienceDepositRecord) -> ExperienceDepositRecord:
        cur.execute(
            'UPDATE public.cj_commerce_experience_deposits '
            'SET voucher_status = %s, redeemed_at = %s, redeemed_by_merchant_ref = %s, '
            'refund_conflict_frozen = %s, conflict_reason = %s, conflict_frozen_at = %s, updated_at = %s '
            f'WHERE deposit_id = %s RETURNING {_DEPOSIT_COLUMNS}',
            (
                record.voucher_status, record.redeemed_at, record.redeemed_by_merchant_ref,
                record.refund_conflict_frozen, record.conflict_reason, record.conflict_frozen_at,
                record.updated_at, record.deposit_id,
            ),
        )
        return _row_to_deposit(cur.fetchone())

    def guard_refund_and_freeze_if_redeemed(
        self,
        *,
        order_repo: OrderRepository,
        order_id: str,
        reason: str,
        now: datetime | None = None,
    ) -> tuple[ExperienceDepositRecord | None, bool]:
        stamp = utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._conn.cursor() as cur:
            _, rec = self._lock_order_then_deposit(cur, order_id)
            if rec is None:
                return None, False
            if rec.voucher_status == 'refund_dispute_frozen' or rec.refund_conflict_frozen:
                return rec, True
            if rec.voucher_status == 'redeemed':
                frozen, _ = freeze_refund_conflict(rec, reason=reason, now=stamp)
                return self._persist_update(cur, frozen), True
            return rec, False

    def guard_and_begin_refund(
        self,
        *,
        order_repo: OrderRepository,
        order_id: str,
        reason: str,
        now: datetime | None = None,
    ) -> tuple[CommerceOrder, ExperienceDepositRecord | None, bool]:
        """Single-tx FOR UPDATE (orders -> deposits): block & freeze if redeemed, else transition to REFUNDING."""
        stamp = utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._conn.cursor() as cur:
            order_row, rec = self._lock_order_then_deposit(cur, order_id)
            if order_row is None:
                raise OrderNotFoundError(order_id)
            pay_status = PaymentStatus(order_row[1])
            ful_status = OrderStatus(order_row[2])
            ent = dict(order_row[3] or {})
            if ful_status is OrderStatus.REFUNDED:
                order = order_repo.get_order(order_id)
                assert order is not None
                return order, rec, False
            if ful_status is OrderStatus.REFUNDING:
                raise InvalidStateTransitionError('refund_in_progress_reconcile_required')
            if pay_status in (PaymentStatus.UNPAID, PaymentStatus.PENDING, PaymentStatus.FAILED):
                raise InvalidStateTransitionError('order_not_paid')
            if ent.get('dispute_frozen'):
                raise InvalidStateTransitionError('order_dispute_frozen')
            if ent.get('refund_dispute_frozen'):
                order = order_repo.get_order(order_id)
                assert order is not None
                return order, rec, True
            if rec is not None and (
                rec.voucher_status in ('redeemed', 'refund_dispute_frozen') or rec.refund_conflict_frozen
            ):
                if rec.voucher_status == 'redeemed' and not rec.refund_conflict_frozen:
                    frozen, _ = freeze_refund_conflict(rec, reason=reason, now=stamp)
                    rec = self._persist_update(cur, frozen)
                ent['refund_dispute_frozen'] = True
                ent['voucher_status'] = 'refund_dispute_frozen'
                ent['commission_frozen'] = True
                ent['deposit_id'] = rec.deposit_id
                order = order_repo.update_entitlement_payload(order_id, ent, now=stamp)
                return order, rec, True
            order = order_repo.transition_order(order_id, OrderStatus.REFUNDING, now=stamp)
            return order, rec, False

    def cancel_if_unredeemed(
        self,
        *,
        order_repo: OrderRepository,
        order_id: str,
        now: datetime | None = None,
    ) -> ExperienceDepositRecord | None:
        stamp = utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._conn.cursor() as cur:
            _, rec = self._lock_order_then_deposit(cur, order_id)
            if rec is None or rec.voucher_status != 'issued':
                return rec
            cancelled = cancel_experience_deposit(rec, now=stamp)
            return self._persist_update(cur, cancelled)

    def freeze_for_dispute(
        self,
        *,
        order_repo: OrderRepository,
        order_id: str,
        reason: str,
        now: datetime | None = None,
    ) -> ExperienceDepositRecord | None:
        stamp = utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._conn.cursor() as cur:
            _, rec = self._lock_order_then_deposit(cur, order_id)
            if rec is None:
                return None
            if rec.voucher_status in ('issued', 'redeemed'):
                frozen, _ = freeze_refund_conflict(rec, reason=reason, now=stamp)
                return self._persist_update(cur, frozen)
            return rec

    def redeem_with_order_lock(
        self,
        *,
        order_repo: OrderRepository,
        order_id: str,
        voucher_code: str,
        merchant_id: str,
        merchant_ref: str,
        now: datetime | None = None,
    ) -> tuple[ExperienceDepositRecord, bool]:
        stamp = utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._conn.cursor() as cur:
            order_row, rec = self._lock_order_then_deposit(cur, order_id)
            if rec is None:
                raise VoucherStateError(f'experience deposit not found for order {order_id}')
            if order_row is not None:
                pay_status = PaymentStatus(order_row[1])
                ful_status = OrderStatus(order_row[2])
                ent = dict(order_row[3] or {})
                if (
                    ful_status in _REFUND_BLOCKING_ORDER_STATUSES
                    or pay_status in _REFUND_BLOCKING_PAYMENT_STATUSES
                    or bool(ent.get('refund_dispute_frozen'))
                    or bool(ent.get('dispute_frozen'))
                ):
                    if rec.voucher_status in ('issued', 'redeemed') and not rec.refund_conflict_frozen:
                        frozen, _ = freeze_refund_conflict(
                            rec,
                            reason=f'redemption_blocked_order_status:{ful_status.value}',
                            now=stamp,
                        )
                        self._persist_update(cur, frozen)
                    raise VoucherConflictFrozenError(
                        f'cannot redeem voucher while order is {ful_status.value} or dispute-frozen'
                    )
            updated, changed = redeem_experience_deposit(
                rec,
                voucher_code=voucher_code,
                merchant_id=merchant_id,
                merchant_ref=merchant_ref,
                now=stamp,
            )
            if changed:
                updated = self._persist_update(cur, updated)
            return updated, changed
