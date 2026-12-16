// One 50-question series: the same arm text keeps one key across generations, so its paired results add up instead of
// being judged one generation at a time. JT 2026-12-15: a generation of 50 single answers is as noisy as the effects
// it measures (the live score of the same 50 questions moved between 65 and 71), so promotion waits for pooled pairs.
import { createHash } from 'node:crypto';
import type { Arm, Mark, Observation, Sample } from './focus-design.ts';
import { pairedMeanInterval } from './score-statistics.ts';

export const LIVE = 'live';
/** A challenger needs this many original-wording pairs over this many distinct questions before it can be promoted. */
export const PROMOTE_PAIRS = 100;
export const PROMOTE_QUESTIONS = 40;
/** A challenger that has not proved itself after this many pairs, or is clearly worse after PROMOTE_PAIRS, leaves. */
export const DROP_PAIRS = 150;
/** Every REWRITE_EVERY-th generation asks the same questions in other words with the same arms. */
export const REWRITE_EVERY = 4;
export const ARM_SLOTS = 3;

export function armKey(arm: Pick<Arm, 'text' | 'keywords'>) {
  return createHash('sha256').update(arm.text.trim() + '\n' + (arm.keywords ?? []).join(',')).digest('hex').slice(0, 12);
}

export const isRewriteGeneration = (generation: number) => generation % REWRITE_EVERY === 0;

/** jury: 'single' — one judge screens (JT 12-15, to halve the judging cost); absent or 'double' — both judges score. */
export type Jury = 'single' | 'double';
export type Generation = { generation: number; samples: Sample[]; arms: Arm[]; rows: Observation[]; jury?: Jury };
type Entry = { generation: number; question: string; band: Sample['band']; rewrite: boolean; double: boolean; marks: Map<string, Mark> };

const usable = (mark: Mark | undefined): mark is Mark & { score: number; accuracy: number } =>
  !!mark && !mark.failed && mark.score !== null && mark.accuracy !== null;

/** Every finished answer of the series, keyed by contestant: 'live' or an arm key. */
export function entries(generations: Generation[]): Entry[] {
  return generations.flatMap(({ generation, samples, arms, rows, jury }) => rows.flatMap((row, index) => {
    if (row.interrupted) return [];
    const sample = samples[index];
    if (!sample || sample.id !== row.question) return [];
    const marks = new Map<string, Mark>();
    row.marks.forEach((mark, slot) => marks.set(slot ? armKey(arms[slot - 1]) : LIVE, mark));
    return [{ generation, question: row.question, band: sample.band, rewrite: !!sample.rewritten, double: jury !== 'single', marks }];
  }));
}

const mean = (values: number[]) => values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null;

export type Comparison = {
  pairs: number; questions: number; gain: number | null; low: number | null; high: number | null;
  accuracy: number | null; strong: number | null; wins: number;
  /** Paired rounds where this arm broke a red line and the reference did not: what promotion and dropping use. */
  red: number;
  /** Every answer of this arm that broke a red line, paired or not: shown, not judged. */
  redSeen: number;
};

/** Original-wording rounds in which both answered: averaged per question first, then across questions. */
export function compare(all: Entry[], candidate: string, reference: string, wording: 'original' | 'rewrite' = 'original'): Comparison {
  const byQuestion = new Map<string, { band: Sample['band']; gains: number[]; accuracy: number[] }>();
  let red = 0, redSeen = 0, pairs = 0;
  for (const entry of all) {
    if (entry.rewrite !== (wording === 'rewrite')) continue;
    const mine = entry.marks.get(candidate);
    if (mine?.red) redSeen++;
    const other = entry.marks.get(reference);
    if (!usable(mine) || !usable(other)) continue;
    pairs++;
    if (mine.red && !other.red) red++;
    const group = byQuestion.get(entry.question) ?? { band: entry.band, gains: [], accuracy: [] };
    group.gains.push(mine.score - other.score);
    group.accuracy.push(mine.accuracy - other.accuracy);
    byQuestion.set(entry.question, group);
  }
  const groups = [...byQuestion.values()];
  const gains = groups.map(group => mean(group.gains)!);
  const interval = pairedMeanInterval(gains);
  return {
    pairs, questions: groups.length, gain: mean(gains), low: interval?.low ?? null, high: interval?.high ?? null,
    accuracy: mean(groups.map(group => mean(group.accuracy)!)),
    strong: mean(groups.filter(group => group.band === '高分').map(group => mean(group.gains)!)),
    red, redSeen, wins: gains.filter(gain => gain > 0).length,
  };
}

export type Verdict = { key: string; versus: string; result: Comparison; outcome: 'promote' | 'drop' | 'keep' };

/** Each challenger against the reigning champion (the live prompt until one is promoted). */
export function decide(all: Entry[], champion: string | null, challengers: string[], blocked: ReadonlySet<string> = new Set()): { verdicts: Verdict[]; promoted: string | null } {
  const versus = champion ?? LIVE;
  const verdicts = challengers.map((key): Verdict => {
    const result = compare(all, key, versus);
    const proven = result.pairs >= PROMOTE_PAIRS && result.questions >= PROMOTE_QUESTIONS && result.low !== null && result.low > 0
      && result.accuracy !== null && result.accuracy >= 0 && result.red === 0 && (result.strong === null || result.strong >= 0);
    const hopeless = result.pairs >= DROP_PAIRS || (result.pairs >= PROMOTE_PAIRS && result.high !== null && result.high < 0)
      || result.red > 0;
    return { key, versus, result, outcome: proven && !blocked.has(key) ? 'promote' : hopeless ? 'drop' : 'keep' };
  });
  const best = verdicts.filter(verdict => verdict.outcome === 'promote').sort((a, b) => b.result.gain! - a.result.gain!)[0];
  // Only one promotion at a time: the other proven challengers stay and are compared with the new champion next.
  for (const verdict of verdicts) if (verdict.outcome === 'promote' && verdict !== best) verdict.outcome = 'keep';
  return { verdicts, promoted: best?.key ?? null };
}

/** How much one live answer moves between generations, and so how much the mean of 50 moves by chance alone. */
export function noise(all: Entry[]) {
  const scores = new Map<string, number[]>();
  for (const entry of all) {
    const live = entry.marks.get(LIVE);
    if (entry.rewrite || !usable(live)) continue;
    scores.set(entry.question, [...(scores.get(entry.question) ?? []), live.score]);
  }
  let squares = 0, freedom = 0;
  for (const values of scores.values()) {
    if (values.length < 2) continue;
    const average = mean(values)!;
    squares += values.reduce((sum, value) => sum + (value - average) ** 2, 0);
    freedom += values.length - 1;
  }
  if (!freedom) return null;
  const single = Math.sqrt(squares / freedom);
  // A paired difference carries the noise of two answers; its 50-question mean shrinks with the square root.
  return { single, questions: [...scores.values()].filter(values => values.length > 1).length, paired50: single * Math.SQRT2 / Math.sqrt(50) };
}

export type Lineup = { champion: Arm | null; arms: Arm[]; vacancies: number; verdicts: Verdict[]; promoted: string | null; dropped: string[] };

/** The next generation's arms: the champion first, surviving challengers in their slots, then room for new ones. */
export function lineup(all: Entry[], current: Arm[], championKey: string | null, blocked: ReadonlySet<string> = new Set()): Lineup {
  const champion = championKey ? current.find(arm => armKey(arm) === championKey) ?? null : null;
  const challengers = current.filter(arm => armKey(arm) !== championKey);
  const { verdicts, promoted } = decide(all, championKey, challengers.map(armKey), blocked);
  const dropped = verdicts.filter(verdict => verdict.outcome === 'drop').map(verdict => verdict.key);
  const next = promoted ? current.find(arm => armKey(arm) === promoted)! : champion;
  // A dethroned champion leaves: its challenger beat it on the same rounds.
  const stay = challengers.filter(arm => armKey(arm) !== promoted && !dropped.includes(armKey(arm)));
  const arms = [...(next ? [next] : []), ...stay].slice(0, ARM_SLOTS);
  return { champion: next, arms, vacancies: ARM_SLOTS - arms.length, verdicts, promoted, dropped };
}

/** Fewest paired rounds a double-judged confirmation needs; with fewer (judge errors) it runs one more generation. */
export const CONFIRM_PAIRS = 30;

/**
 * The next lineup when generations are screened by one judge (JT 12-15): a challenger that passes promotion on the
 * pooled results is promoted at once only if every pooled round behind it was double-judged. Otherwise the next
 * generation is scored by both judges with the same arms, and the challenger is promoted only if, on the double-judged
 * rounds of that generation, it is still no worse than the one it would replace (mean gain and accuracy not below 0,
 * no red line the other side did not break). One that fails is not sent to confirmation again under that champion.
 * confirming: the arm key the generation that just finished (number `finished`) was confirming, if any.
 */
export type Screened = Lineup & { jury: Jury; confirming: string | null; unconfirmed: string[]; checked: 'passed' | 'failed' | 'short' | null };
export function screen(all: Entry[], current: Arm[], championKey: string | null, confirming: string | null, unconfirmed: string[],
  finished: number): Screened {
  const failed = new Set(unconfirmed);
  let checked: Screened['checked'] = null;
  if (confirming) {
    // Every double-judged round of that generation counts, whatever its wording.
    const result = compare(all.filter(entry => entry.double && entry.generation === finished).map(entry => ({ ...entry, rewrite: false })),
      confirming, championKey ?? LIVE);
    checked = result.pairs < CONFIRM_PAIRS ? 'short'
      : result.gain !== null && result.gain >= 0 && result.accuracy !== null && result.accuracy >= 0 && result.red === 0 ? 'passed' : 'failed';
    if (checked === 'failed') failed.add(confirming);
  }
  // Challengers that failed confirmation are judged as if they could not be promoted.
  const base = lineup(all, current, championKey, failed);
  const allDouble = !!base.promoted && all.every(entry => entry.rewrite || !entry.marks.has(base.promoted!) || entry.double);
  if (!base.promoted) return { ...base, jury: 'single', confirming: null, unconfirmed: [...failed], checked };
  // A new champion: earlier failed confirmations were against the old one.
  if (allDouble || (checked === 'passed' && base.promoted === confirming)) return { ...base, jury: 'single', confirming: null, unconfirmed: [], checked };
  // Hold the promotion: same arms (the drops still apply), both judges next generation.
  const champion = championKey ? current.find(arm => armKey(arm) === championKey) ?? null : null;
  const stay = current.filter(arm => armKey(arm) !== championKey && !base.dropped.includes(armKey(arm)));
  const arms = [...(champion ? [champion] : []), ...stay].slice(0, ARM_SLOTS);
  return { champion, arms, vacancies: ARM_SLOTS - arms.length, verdicts: base.verdicts, promoted: null, dropped: base.dropped,
    jury: 'double', confirming: base.promoted, unconfirmed: [...failed], checked };
}
