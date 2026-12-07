// Picking a model and thinking level from quality, time and cost. Pure, so tests/plan.test.ts can load it.

export type Option = {
  key: string;
  n: number; // replies measured
  score: number; // average composite, 0–100
  seconds: number; // median seconds per reply
  cost: number | null; // CNY per reply
};

/** Value = score − perSecond × seconds per reply − perCent × cost per reply in fen (CNY 0.01). */
export type Weights = { perSecond: number; perCent: number };
export const DEFAULT_WEIGHTS: Weights = { perSecond: 1, perCent: 1 };
export const MIN_SAMPLES = 15;

export function value(o: Option, w: Weights = DEFAULT_WEIGHTS): number {
  return o.score - w.perSecond * o.seconds - w.perCent * (o.cost ?? 0) * 100;
}

/** Options no other option beats on score, time and cost at once (better on one, no worse on the others). */
export function paretoFront<T extends Option>(options: T[]): Set<string> {
  const front = new Set<string>();
  for (const a of options) {
    const cost = a.cost;
    if (cost === null) continue;
    const dominated = options.some((b) => b !== a && b.cost !== null
      && b.score >= a.score && b.seconds <= a.seconds && b.cost <= cost
      && (b.score > a.score || b.seconds < a.seconds || b.cost < cost));
    if (!dominated) front.add(a.key);
  }
  return front;
}

export type Picks<T> = { best?: T; quality?: T; fastest?: T; cheapest?: T };

/**
 * best: highest value. quality: highest score. fastest / cheapest: quickest / cheapest among those scoring at least
 * `floor` (the live Lio's score), so neither pick makes answers worse than today. Only options with enough samples
 * and a known price count.
 */
export function recommend<T extends Option>(options: T[], floor: number | null, w: Weights = DEFAULT_WEIGHTS): Picks<T> {
  const ok = options.filter((o) => o.n >= MIN_SAMPLES && o.cost !== null);
  const top = (list: T[], by: (o: T) => number) => list.reduce<T | undefined>((m, o) => (m === undefined || by(o) > by(m) ? o : m), undefined);
  const atLeast = floor === null ? ok : ok.filter((o) => o.score >= floor);
  return {
    best: top(ok, (o) => value(o, w)),
    quality: top(ok, (o) => o.score),
    fastest: top(atLeast, (o) => -o.seconds),
    cheapest: top(atLeast, (o) => -(o.cost ?? Infinity)),
  };
}
