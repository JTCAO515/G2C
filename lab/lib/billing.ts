// Pure, so tests run without a database.
// Recognizes insufficient balance, arrears, exhausted quota, HTTP 402, and invalid/revoked keys (HTTP 401)
// across all 5 active providers (OpenAI, Google Gemini, DashScope/Qwen, DeepSeek, Tencent Hunyuan).

export const NO_CREDIT_COOLDOWN_HOURS = 6;

export type SkipReason = 'no_credit' | 'quota_exhausted' | 'invalid_key';

export const SKIP_REASON_LABELS: Record<SkipReason, string> = {
  no_credit: '余额不足 / 欠费',
  quota_exhausted: '配额耗尽',
  invalid_key: '密钥无效 / 已吊销',
};

export interface BillingSkipInfo {
  reason: SkipReason;
  label: string;
}

const INVALID_KEY_RE =
  /HTTP 401\b|invalid_api_key|API_KEY_INVALID|API key not valid|invalid x-api-key|AuthenticationError|Incorrect API key provided|\bUNAUTHENTICATED\b|invalid[_ ]credential|密钥无效/i;

const TRANSIENT_RATE_LIMIT_RE =
  /per[- ]minute|\bRPM\b|\bTPM\b|\bQPM\b|\brate[_ ]limit(?:ed|s)?\b|too many requests|requests? per second|\bRPS\b|\bTPS\b/i;

const HARD_QUOTA_SIGNAL_RE =
  /insufficient_quota|billing_hard_limit_reached|exceeded your current quota|AllocationQuota|billing|free[_ ]tier|per[- ]day|daily|monthly|\bRPD\b|limit:\s*0\b|zero quota|prepaid|spending cap|spend limit|credits?\b|额度|配额/i;

const QUOTA_EXHAUSTED_RE =
  /insufficient_quota|billing_hard_limit_reached|exceeded your current quota|\bRESOURCE_EXHAUSTED\b|Quota exceeded|AllocationQuota|billing account|额度不足|额度耗尽|额度已用完|无可用额度|配额耗尽|配额不足|超出额度/i;

const NO_CREDIT_RE =
  /no credits remaining|insufficient[_ ]?balance|\bResourceInsufficient\b|\bNoBalance\b|\barrearage\b|prepayment|credit balance is too low|account is in good standing|Payment Required|余额不足|欠费|HTTP 402\b/i;

/** Detect whether a provider error represents no credit, exhausted quota, or an invalid/revoked API key. */
export function detectBillingSkip(error: string | undefined): BillingSkipInfo | null {
  if (!error) return null;
  if (INVALID_KEY_RE.test(error)) return { reason: 'invalid_key', label: SKIP_REASON_LABELS.invalid_key };
  if (NO_CREDIT_RE.test(error)) return { reason: 'no_credit', label: SKIP_REASON_LABELS.no_credit };
  if (QUOTA_EXHAUSTED_RE.test(error)) {
    // Pure transient per-minute/per-second RPM/TPM 429s must NOT trigger a 6-hour billing cooldown.
    if (TRANSIENT_RATE_LIMIT_RE.test(error) && !HARD_QUOTA_SIGNAL_RE.test(error)) return null;
    return { reason: 'quota_exhausted', label: SKIP_REASON_LABELS.quota_exhausted };
  }
  return null;
}

/** True when a provider says the account has no money left, quota is exhausted, or the key is invalid. */
export function billingBlocked(error: string | undefined): boolean {
  return detectBillingSkip(error) !== null;
}

/** Structured error thrown when a call or round is cleanly skipped due to billing / quota / invalid key. */
export class ModelSkippedNoCredit extends Error {
  readonly code = 'skipped_no_credit' as const;
  readonly reason: SkipReason;
  readonly models: string[];
  readonly providers: string[];
  readonly detail: string;

  constructor(opts: {
    model?: string;
    models?: string[];
    provider?: string;
    providers?: string[];
    reason?: SkipReason;
    detail?: string;
    message?: string;
  }) {
    const models = [...new Set([...(opts.models ?? []), ...(opts.model ? [opts.model] : [])])];
    const providers = [...new Set([...(opts.providers ?? []), ...(opts.provider ? [opts.provider] : models.map((m) => m.split('/')[0]))])];
    const reason = opts.reason ?? 'no_credit';
    const detail = (opts.detail ?? '').slice(0, 300);
    super(
      opts.message
      ?? `${models.join('、') || providers.join('、') || '模型'} ${SKIP_REASON_LABELS[reason]}，已自动跳过${detail ? `：${detail.slice(0, 160)}` : ''}`,
    );
    this.name = 'ModelSkippedNoCredit';
    this.reason = reason;
    this.models = models;
    this.providers = providers;
    this.detail = detail;
  }
}

export function isSkippedNoCredit(error: unknown): error is ModelSkippedNoCredit {
  return error instanceof ModelSkippedNoCredit
    || (typeof error === 'object' && error !== null && (error as { code?: unknown }).code === 'skipped_no_credit');
}
