"""ADR-0018 Wave C2a payment abstractions (fail-closed, strictly isolated from Apple IAP)."""
from .cn_split_pay import (
    CnSplitChannel,
    CnSplitPayContract,
    SecondClearingForbiddenError,
    SplitReceiver,
    build_cn_split_pay_contract,
    require_cn_split_config,
)
from .stripe_checkout import (
    PaymentNotConfiguredError,
    PaymentPolicyError,
    StripeCheckoutClient,
    StripePaymentIntentResult,
    StripeWebhookEvent,
    WebhookSignatureError,
    build_stripe_signature_header,
    stripe_env_names,
    verify_stripe_webhook_signature,
)
from .supplier_sdk import (
    DuplicateReceiptError,
    ReceiptDeduplicator,
    SupplierReceiptVerificationError,
    SupplierSdkReceipt,
    VerifiedSupplierReceipt,
    compute_supplier_receipt_signature,
    verify_supplier_sdk_receipt,
)

__all__ = (
    'CnSplitChannel',
    'CnSplitPayContract',
    'DuplicateReceiptError',
    'PaymentNotConfiguredError',
    'PaymentPolicyError',
    'ReceiptDeduplicator',
    'SecondClearingForbiddenError',
    'SplitReceiver',
    'StripeCheckoutClient',
    'StripePaymentIntentResult',
    'StripeWebhookEvent',
    'SupplierReceiptVerificationError',
    'SupplierSdkReceipt',
    'VerifiedSupplierReceipt',
    'WebhookSignatureError',
    'build_cn_split_pay_contract',
    'build_stripe_signature_header',
    'compute_supplier_receipt_signature',
    'require_cn_split_config',
    'stripe_env_names',
    'verify_stripe_webhook_signature',
    'verify_supplier_sdk_receipt',
)
