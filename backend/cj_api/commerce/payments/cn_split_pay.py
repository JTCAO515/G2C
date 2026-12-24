"""CN_GZ licensed payment ISV split-pay contract (Alipay ZhiFuTong / WeChat Partner Split).

Prevents unlicensed secondary clearing ("二清"):
  - Only legal_entity='CN_GZ' is allowed.
  - licensed_isv_mode must be explicitly True.
  - Funds MUST settle directly via licensed ISV split instructions to declared split_receivers
    (never pooled into a G2C multi-merchant clearing account).
  - Never uses or touches Apple IAP.
  - Missing provider credentials fail closed.
"""
from dataclasses import dataclass
import os
from typing import Literal, Mapping, Sequence

from ..orders.pii_guard import assert_no_sensitive_data
from ..registry import LegalEntity
from .stripe_checkout import PaymentNotConfiguredError, PaymentPolicyError, assert_not_apple_iap

CnSplitChannel = Literal['alipay_zhifutong', 'wechat_partner_split']
SplitReceiverRole = Literal['merchant_principal', 'platform_service_fee']
ReceiverType = Literal['direct_merchant', 'licensed_isv_fee_account', 'platform_pool']

ENV_ALIPAY_APP_ID = 'CJ_ALIPAY_CN_APP_ID'
ENV_ALIPAY_PRIVATE_KEY = 'CJ_ALIPAY_CN_PRIVATE_KEY'
ENV_WECHATPAY_MCH_ID = 'CJ_WECHATPAY_CN_MCH_ID'
ENV_WECHATPAY_API_V3_KEY = 'CJ_WECHATPAY_CN_API_V3_KEY'

DEFAULT_MAX_PLATFORM_SPLIT_BPS = 3000  # 30% regulatory default ceiling for WeChat/Alipay partner split.
_ALLOWED_CHANNELS: frozenset[str] = frozenset(('alipay_zhifutong', 'wechat_partner_split'))


class SecondClearingForbiddenError(PaymentPolicyError):
    """Raised whenever a CN_GZ payment attempts secondary clearing ("二清") without licensed ISV split."""


@dataclass(frozen=True)
class SplitReceiver:
    merchant_id: str
    receiver_type: ReceiverType
    role: SplitReceiverRole
    share_minor: int
    holds_multi_merchant_funds: bool = False


@dataclass(frozen=True)
class CnSplitPayContract:
    legal_entity: Literal['CN_GZ']
    channel: CnSplitChannel
    order_id: str
    total_amount_minor: int
    currency: Literal['CNY']
    licensed_isv_mode: bool
    split_receivers: tuple[SplitReceiver, ...]
    merchant_principal_minor: int
    platform_fee_minor: int
    settlement_mode: Literal['licensed_isv_direct_split'] = 'licensed_isv_direct_split'


def require_cn_split_config(
    channel: CnSplitChannel,
    *,
    env: Mapping[str, str] | None = None,
) -> Mapping[str, str]:
    """Validate required licensed ISV credentials from env (fail-closed)."""
    source = os.environ if env is None else env
    if channel == 'alipay_zhifutong':
        app_id = (source.get(ENV_ALIPAY_APP_ID) or '').strip()
        priv_key = (source.get(ENV_ALIPAY_PRIVATE_KEY) or '').strip()
        if not app_id or not priv_key:
            raise PaymentNotConfiguredError(
                'Alipay ZhiFuTong credentials missing: set CJ_ALIPAY_CN_APP_ID and CJ_ALIPAY_CN_PRIVATE_KEY'
            )
        return {'channel': channel, 'app_id': app_id}
    if channel == 'wechat_partner_split':
        mch_id = (source.get(ENV_WECHATPAY_MCH_ID) or '').strip()
        api_key = (source.get(ENV_WECHATPAY_API_V3_KEY) or '').strip()
        if not mch_id or not api_key:
            raise PaymentNotConfiguredError(
                'WeChat Partner Split credentials missing: set CJ_WECHATPAY_CN_MCH_ID and CJ_WECHATPAY_CN_API_V3_KEY'
            )
        return {'channel': channel, 'mch_id': mch_id}
    raise PaymentPolicyError(f'unsupported CN split channel: {channel!r}')


def build_cn_split_pay_contract(
    *,
    legal_entity: LegalEntity,
    channel: CnSplitChannel,
    order_id: str,
    total_amount_minor: int,
    currency: str = 'CNY',
    licensed_isv_mode: bool,
    split_receivers: Sequence[SplitReceiver],
    max_platform_split_bps: int = DEFAULT_MAX_PLATFORM_SPLIT_BPS,
    payment_channel: str | None = None,
) -> CnSplitPayContract:
    """Construct and validate a CN_GZ licensed-ISV split-pay contract preventing secondary clearing."""
    assert_not_apple_iap(payment_channel or channel)
    if legal_entity != 'CN_GZ':
        raise PaymentPolicyError(f'CN licensed split-pay is restricted to CN_GZ, got {legal_entity!r}')
    if channel not in _ALLOWED_CHANNELS:
        raise PaymentPolicyError(f'unsupported CN split channel: {channel!r}')
    if currency.strip().upper() != 'CNY':
        raise PaymentPolicyError(f'CN licensed split-pay requires CNY currency, got {currency!r}')
    if not order_id or not order_id.strip():
        raise ValueError('order_id is required')
    if type(total_amount_minor) is not int or total_amount_minor <= 0:
        raise ValueError('total_amount_minor must be a positive integer')
    if licensed_isv_mode is not True:
        raise SecondClearingForbiddenError(
            'CN_GZ payments must set licensed_isv_mode=True; secondary clearing ("二清") is forbidden'
        )
    receivers = tuple(split_receivers)
    if not receivers:
        raise SecondClearingForbiddenError('split_receivers must be non-empty for licensed ISV settlement')

    seen: set[tuple[str, str]] = set()
    principal_total = 0
    platform_total = 0
    has_direct_merchant = False
    for recv in receivers:
        if not recv.merchant_id or not recv.merchant_id.strip():
            raise ValueError('split receiver merchant_id is required')
        assert_no_sensitive_data(recv.merchant_id, context='cn_split_pay.merchant_id')
        if recv.holds_multi_merchant_funds or recv.receiver_type == 'platform_pool':
            raise SecondClearingForbiddenError(
                'secondary clearing ("二清") forbidden: receiver cannot pool multi-merchant funds'
            )
        if type(recv.share_minor) is not int or recv.share_minor < 0:
            raise ValueError('split receiver share_minor must be a non-negative integer')
        dedup_key = (recv.merchant_id.strip(), recv.role)
        if dedup_key in seen:
            raise ValueError(f'duplicate split receiver entry for {dedup_key[0]}')
        seen.add(dedup_key)
        if recv.role == 'merchant_principal':
            if recv.receiver_type != 'direct_merchant':
                raise SecondClearingForbiddenError(
                    'merchant_principal share must route directly to a direct_merchant receiver'
                )
            has_direct_merchant = True
            principal_total += recv.share_minor
        elif recv.role == 'platform_service_fee':
            platform_total += recv.share_minor
        else:
            raise ValueError(f'unsupported split receiver role: {recv.role!r}')

    if not has_direct_merchant or principal_total <= 0:
        raise SecondClearingForbiddenError(
            'split_receivers must include a positive direct_merchant principal receiver'
        )
    if principal_total + platform_total != total_amount_minor:
        raise SecondClearingForbiddenError(
            'sum of split_receivers share_minor must equal total_amount_minor exactly'
        )
    if platform_total * 10000 > total_amount_minor * max_platform_split_bps:
        raise SecondClearingForbiddenError(
            f'platform service fee exceeds licensed ISV split cap ({max_platform_split_bps} bps)'
        )

    return CnSplitPayContract(
        legal_entity='CN_GZ',
        channel=channel,
        order_id=order_id.strip(),
        total_amount_minor=total_amount_minor,
        currency='CNY',
        licensed_isv_mode=True,
        split_receivers=receivers,
        merchant_principal_minor=principal_total,
        platform_fee_minor=platform_total,
    )
