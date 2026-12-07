// G2C's fallback for a targeted max turn that comes back with nothing to show (#2506, head 74b4535f), ported so the
// Lab counts what a traveler would get. Only a reasoning_effort=max call qualifies, and only when no answer text was
// shown: finish=length with an empty reply, or finish=stop with an empty reply and no tool call (the Lab has no
// tools). A cut reply that already has text stays as it is. The retry is the same request at low with
// max_tokens 1536 + 4096, once, within min(90 s − the max call's time, 60 s); under 15 s left it does not run.

export const MAX_CALL_MS = 90_000; // one targeted max turn, retry included, never runs past this
export const RETRY_CAP_MS = 60_000;
export const RETRY_MIN_MS = 15_000;
export const RETRY_MAX_TOKENS = 1536 + 4096;

export type RetryReason = 'length' | 'empty';
export type TurnRetry = { reason: RetryReason; ms: number }; // only retries that answered; a failed one fails the question

/** Why a max reply gets the low retry, or null when it does not (it has text, or ended some other way). */
export function retryReason(reply: { text: string; finishReason: string | null }): RetryReason | null {
  if (reply.text.trim()) return null;
  if (reply.finishReason === 'length') return 'length';
  if (reply.finishReason === 'stop') return 'empty';
  return null;
}

/** The retry's time limit after the max call took `elapsedMs`, or null when under 15 s would be left. */
export function retryBudgetMs(elapsedMs: number): number | null {
  const budget = Math.min(MAX_CALL_MS - elapsedMs, RETRY_CAP_MS);
  return budget < RETRY_MIN_MS ? null : budget;
}
