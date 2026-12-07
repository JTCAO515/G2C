// Pure, so tests run without a database.
/** A provider saying the account has no money left (402, arrears, depleted credit). Reruns cannot fix it. */
export function billingBlocked(error: string | undefined): boolean {
  return /no credits remaining|insufficient_quota|billing_hard_limit_reached|insufficient[_ ]balance|arrearage|prepayment|credit balance is too low|余额不足|欠费|HTTP 402\b/i
    .test(error ?? '');
}
