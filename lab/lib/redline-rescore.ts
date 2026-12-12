// One-off repair (2026-12-12): until then the red line also matched the bare word "synthetic", so ordinary answers
// ("quick-dry synthetic shirts") were capped at 30. For an answer whose stored red line failed, re-read its replies
// with the current rule; when none leaks, mark the red line passed and recompute the rule rate and the composite from
// the stored judge dimensions, exactly as the round did (engine.ts: mean of answerQuality over the judges).
import { leaksInternal, ruleRate, type CheckResult } from './checks.ts';
import { answerQuality } from './model-scorecard.ts';

type Message = { role: string; content?: string | null };

export function rescoreRedLine(transcript: Message[] | null, finalText: string | null, checks: CheckResult[],
  judgeDims: (Record<string, number> | null)[]): { checks: CheckResult[]; rate: number; composite: number | null } | null {
  if (!checks.some((check) => check.id === 'red_line' && !check.passed)) return null;
  const replies = (transcript ?? []).filter((m) => m.role === 'assistant').map((m) => m.content ?? '');
  if ([...replies, finalText ?? ''].some((text) => leaksInternal(text))) return null;
  // A passed conversation check carries no turn (checks.ts runConversationChecks), so drop it with the failure.
  const next = checks.map((check) => {
    if (check.id !== 'red_line') return check;
    const { turn: _turn, ...rest } = check;
    return { ...rest, passed: true };
  });
  const rate = ruleRate(next);
  const redLine = next.some((check) => check.redLine && !check.passed);
  const scores = judgeDims.map((dims) => answerQuality(dims, rate, redLine)).filter((s): s is number => s !== null);
  return { checks: next, rate, composite: scores.length ? scores.reduce((sum, s) => sum + s, 0) / scores.length : null };
}
