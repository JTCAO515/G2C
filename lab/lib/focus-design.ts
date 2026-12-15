import { pairedMeanInterval } from './score-statistics.ts';

export const SIZE = 50;
export type Arm = { title: string; text: string; keywords?: string[]; reason?: string };

const calibration = [
  'Before responding, silently check which facts the traveler actually supplied, what changed since the previous turn and what remains unknown. Correct any earlier mistake explicitly. Do not expose the checklist.',
  'Separate stable rules from case-specific availability. Never infer equipment, acceptance, menu labels, eligibility or the place of a formal procedure from a brand, color, station or itinerary alone.',
  'For payment distinguish who scans whom and what the merchant accepts. For tickets separate passenger identity from schedule changes. For crossings distinguish the boarding point, checkpoint and final destination. For plans reconcile dates, transfers and nights before recommending bookings.',
  'Do not invent a rule to fill a gap. State the supported part, identify the decisive missing fact, and give a precise way to verify it before taking any irreversible step.',
].join(' ');

const structure = [
  'Design the reply for the traveler’s very next decision. Start with the answer in one sentence or the immediate action if urgent. On follow-ups, answer only what has changed, keeping prior constraints.',
  'Use short sections only when helpful: steps in execution order for procedures, a clear choice and its tradeoff for comparisons, day and overnight location for itineraries. A simple answer needs no headings.',
  'If speaking to staff is the next step, include one short, directly showable Chinese request, with its meaning in the traveler’s language. Offer one feasible fallback when the first path can fail.',
  'Finish without a generic invitation. Ask at most one question only if its answer would change the advice; never ask again for a detail already given.',
].join(' ');

export const FOCUS_ARMS: Arm[] = [
  { title: 'A · 事实与上下文', text: calibration },
  { title: 'B · 行动与版式', text: structure },
  { title: 'C · 核对后组织回答', text: calibration + ' ' + structure },
];

const TOPICS: [string, RegExp][] = [
  ['支付与退款', /alipay|wechat pay|pay(?:ing|ment)?\b|cash|refund|bank|credit card|atm\b|支付|付款|扫码|现金|退税|退款|银行卡/i],
  ['铁路与票务', /train|rail|12306|ticket|高铁|火车|车票|改签|退票|订票|买票/i],
  ['市内交通', /metro|subway|\bbus\b|didi|taxi|bicycle|airport|transfer|公交|地铁|交通|打车|滴滴|机场|换乘|单车/i],
  ['出入境', /visa|entry|exit|transit|passport|customs|border|签证|入境|出境|过境|护照|海关|口岸/i],
  ['住宿', /hotel|hostel|accommodation|check.in|酒店|旅馆|住宿|入住/i],
  ['通信与应用', /\bapp\b|vpn|e?sim\b|wi.fi|phone|internet|wechat|微信|电话|手机|网络|联网|上网/i],
  ['餐饮', /food|restaurant|eat\b|halal|vegetarian|allergy|吃|餐|素食|清真|过敏/i],
  ['行程与游览', /itinerary|tour|museum|sight|day trip|visit|attraction|行程|游览|景点|博物馆|预约/i],
];

export type Candidate = {
  id: string; scenario: string; locale: string; turns: string[]; score: number;
  round_id: string; answer_id: string; fingerprint: string; created_at: string;
};
export type Sample = Candidate & { topic: string; band: '低分' | '常用' | '高分'; rewritten?: string[] };

export type Band = Sample['band'];
/**
 * How the next series picks its 50 questions, kept in settings and changed on /focus without a code change.
 * days: look-back window including today; null tries 2, 7, then 30 days. The three counts add up to SIZE.
 * include: question ids that must be in (placed in the band their score falls in); exclude: never picked.
 */
export type FocusPick = { days: number | null; low: number; common: number; high: number; include: string[]; exclude: string[] };
export const DEFAULT_PICK: FocusPick = { days: null, low: 35, common: 10, high: 5, include: [], exclude: [] };
export const PICK_DAYS = [2, 7, 30, 90, 3650] as const;
export const LOW_BELOW = 65;
export const HIGH_FROM = 85;
const MAX_LISTED = 200;

/** Any stored or submitted value made safe: unknown fields dropped, counts whole and adding up to SIZE. */
export function normalizePick(value: unknown): FocusPick {
  const raw = (value && typeof value === 'object' ? value : {}) as Partial<Record<keyof FocusPick, unknown>>;
  const count = (input: unknown, fallback: number) => Number.isInteger(input) && (input as number) >= 0 && (input as number) <= SIZE ? input as number : fallback;
  // Newest kept: at most SIZE pinned (more could never fit) and MAX_LISTED swapped out.
  const ids = (input: unknown, limit: number) => Array.isArray(input)
    ? [...new Set(input.filter((id): id is string => typeof id === 'string' && /^[\w.:-]{1,120}$/.test(id)))].slice(-limit) : [];
  let low = count(raw.low, DEFAULT_PICK.low), common = count(raw.common, DEFAULT_PICK.common), high = count(raw.high, DEFAULT_PICK.high);
  if (low + common + high !== SIZE) ({ low, common, high } = DEFAULT_PICK);
  const days = PICK_DAYS.includes(raw.days as typeof PICK_DAYS[number]) ? raw.days as number : null;
  const exclude = ids(raw.exclude, MAX_LISTED);
  return { days, low, common, high, include: ids(raw.include, SIZE).filter(id => !exclude.includes(id)), exclude };
}

export const bandOf = (score: number): Band => score < LOW_BELOW ? '低分' : score >= HIGH_FROM ? '高分' : '常用';

export function selectSamples(candidates: Candidate[], pick: FocusPick = DEFAULT_PICK): Sample[] {
  const seen = new Set<string>();
  const pinned = new Set(pick.include);
  const banned = new Set(pick.exclude);
  // Pinned questions first, so a duplicate wording keeps the one that was asked for.
  const ordered = [...candidates].sort((left, right) => Number(pinned.has(right.id)) - Number(pinned.has(left.id)));
  const tagged = ordered.flatMap(row => {
    if (banned.has(row.id)) return [];
    const key = JSON.stringify(row.turns.map(turn => turn.trim().toLowerCase().replace(/\s+/g, ' ')));
    if (seen.has(key)) return [];
    seen.add(key);
    const topic = TOPICS.find(([, match]) => match.test(row.turns.join(' ')))?.[0] ?? '其他';
    return [{ ...row, topic }];
  });
  const ascending = (left: Candidate, right: Candidate) => left.score - right.score || left.id.localeCompare(right.id);
  const free = tagged.filter(row => !pinned.has(row.id));
  const forced = (band: Band) => tagged.filter(row => pinned.has(row.id) && bandOf(row.score) === band).sort(ascending);
  const room = (band: Band, target: number) => Math.max(0, target - forced(band).length);
  const low = free.filter(row => row.score < LOW_BELOW).sort(ascending).slice(0, room('低分', pick.low));
  const high = free.filter(row => row.score >= HIGH_FROM).sort((left, right) => ascending(right, left)).slice(0, room('高分', pick.high));
  const common = free.filter(row => row.topic !== '其他' && row.score >= LOW_BELOW && row.score < HIGH_FROM)
    .sort((left, right) => right.turns.length - left.turns.length || ascending(left, right));
  const routine: typeof common = [];
  const counts = new Map<string, number>();
  while (common.length && routine.length < room('常用', pick.common)) {
    common.sort((left, right) => (counts.get(left.topic) ?? 0) - (counts.get(right.topic) ?? 0));
    const row = common.shift()!;
    counts.set(row.topic, (counts.get(row.topic) ?? 0) + 1);
    routine.push(row);
  }
  const bands: [Band, typeof tagged, typeof tagged][] = [['低分', forced('低分'), low], ['常用', forced('常用'), routine], ['高分', forced('高分'), high]];
  // More pinned questions than a band holds: drop the band's lowest-priority automatic picks, the largest band first.
  let extra = bands.reduce((sum, [, must, auto]) => sum + must.length + auto.length, 0) - SIZE;
  while (extra > 0) {
    const [, , auto] = bands.filter(([, , auto]) => auto.length).sort((left, right) => right[2].length - left[2].length)[0] ?? [];
    if (!auto) break;
    auto.pop();
    extra--;
  }
  // Pinned alone over SIZE (normalizePick prevents it): keep the lowest-scoring, as for any weak-first pick.
  while (extra > 0) {
    const [, must] = bands.filter(([, must]) => must.length).sort((left, right) => right[1].length - left[1].length)[0];
    must.pop();
    extra--;
  }
  // Five groups, each a slice of every band, so a part-run generation still covers the mix.
  const samples: Sample[] = [];
  const lists = bands.map(([band, must, auto]) => ({ band, rows: [...must, ...auto] }));
  for (let group = 0; group < 5; group++) {
    for (const { band, rows } of lists) {
      const from = Math.round(group * rows.length / 5), to = Math.round((group + 1) * rows.length / 5);
      for (const row of rows.slice(from, to)) samples.push({ ...row, band });
    }
  }
  return samples;
}

export type Mark = { failed?: boolean; score: number | null; accuracy: number | null; red: boolean; injected: number; latency: number | null; dims: Record<string, number> };
export type Observation = { interrupted?: boolean; question: string; round: string; marks: Mark[] };
export function complete(row: Observation) {
  return !row.interrupted && row.marks.length > 1 && row.marks.every(mark => mark.score !== null && mark.accuracy !== null);
}

export function mean(values: number[]) {
  return values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null;
}

export function summarize(samples: Sample[], rows: Observation[], arms: Arm[]) {
  const paired = rows.filter(complete);
  const groups = samples.map(sample => ({ sample, pairs: paired.filter(row => row.question === sample.id) }))
    .filter(group => group.pairs.length > 0);
  const results = arms.map((arm, index) => {
    const slot = index + 1;
    const deltas = groups.map(({ sample, pairs }) => ({
      band: sample.band,
      gain: mean(pairs.map(row => row.marks[slot].score! - row.marks[0].score!))!,
      accuracy: mean(pairs.map(row => row.marks[slot].accuracy! - row.marks[0].accuracy!))!,
    }));
    const gains = deltas.map(delta => delta.gain);
    const bandGain = (band: Sample['band']) => mean(deltas.filter(delta => delta.band === band).map(delta => delta.gain));
    const interval = pairedMeanInterval(gains);
    const accuracy = mean(deltas.map(delta => delta.accuracy));
    const red = rows.filter(row => row.marks[slot]?.red).length;
    const high = bandGain('高分');
    const accuracyDrops = deltas.filter(delta => delta.accuracy <= -1).length;
    const highDrops = deltas.filter(delta => delta.band === '高分' && delta.gain < 0).length;
    const eligible = !accuracyDrops && !highDrops && groups.length === SIZE && groups.every(group => group.pairs.length === 1) && !red && accuracy !== null && accuracy >= 0 && high !== null && high >= 0
      && interval !== null && interval.low > 0;
    return { title: arm.title, gain: mean(gains), low: bandGain('低分'), routine: bandGain('常用'), high,
      accuracy, accuracyDrops, highDrops, red, interval, wins: gains.filter(gain => gain > 0).length, eligible };
  });
  const best = results.filter(result => result.eligible).sort((left, right) => right.gain! - left.gain!)[0];
  const interrupted = rows.filter(row => row.interrupted).length;
  const failed = rows.filter(row => !row.interrupted && row.marks.some(mark => mark.failed)).length;
  return { interrupted, failed, incomplete: rows.length - paired.length - failed - interrupted, pairs: paired.length, distinct: groups.length, results, best: best?.title ?? null };
}

const refinements: Record<string, [string, string, string]> = {
  accuracy: ['事实边界', 'Name the precise rule or authority that determines the answer. A typical case is not a guarantee. Qualify the claim before the recommendation.', 'Check each number, proper noun and required document. Omit invented details; name a specific verification path before irreversible actions.'],
  task: ['任务完成', 'Silently map each explicit constraint to an action. Resolve contradictions and recount nights and dates from the final itinerary.', 'On a correction, replace any advice that no longer applies. Start with the specific decision requested, not background.'],
  concrete: ['现场可用', 'Name the first reversible step, who to contact and what to ask. Avoid vague referrals and guessed menus.', 'For a language barrier give one copyable Chinese sentence and its translation; otherwise skip it.'],
  reading: ['首屏', 'Put the decision and its main condition together on the first screen. Remove background that does not change what to do.', 'Use everyday language and a single next action. Avoid repeating the same warning.'],
  format: ['板块选择', 'Use numbered steps only for a sequence. For choices lead with a recommendation, then one clear tradeoff.', 'Keep exceptions next to the step they modify. Use no heading for a one-step answer.'],
  followup: ['多轮衔接', 'If a single missing variable changes the advice, ask for just that variable after giving useful guidance now.', 'Carry forward destination, time, party and budget. Do not pivot to an unrelated activity.'],
};

/** Preset instructions for empty challenger slots, aimed at the dimensions the weak and routine questions lose most on;
 * never one the series has already tried. */
export function fallbackArms(samples: Sample[], rows: Observation[], arms: Arm[], count: number, used: Set<string>): Arm[] {
  if (count <= 0) return [];
  const weak = new Set(samples.filter(sample => sample.band !== '高分').map(sample => sample.id));
  const marks = rows.filter(row => weak.has(row.question) && complete(row)).flatMap(row => row.marks);
  const order = Object.keys(refinements).map(metric => ({
    metric, gap: (4 - (mean(marks.map(mark => mark.dims[metric]).filter(value => value !== undefined)) ?? 4)) * (metric === 'accuracy' ? 1.35 : 1),
  })).sort((left, right) => right.gap - left.gap);
  const taken = new Set([...used, ...arms.map(arm => arm.text.trim())]);
  const picked: Arm[] = [];
  for (const { metric } of order) {
    const [label, first, second] = refinements[metric];
    const seed = ['accuracy', 'task'].includes(metric) ? calibration : structure;
    for (const addition of [first, second]) {
      const text = seed + ' ' + addition;
      if (picked.length < count && !taken.has(text)) {
        picked.push({ title: label + (addition === second ? ' · 二' : ''), text, reason: '预设指引：弱题和常用题在「' + label + '」失分最多' });
        taken.add(text);
      }
    }
  }
  for (const arm of FOCUS_ARMS) if (picked.length < count && !taken.has(arm.text.trim())) picked.push({ ...arm }) && taken.add(arm.text.trim());
  return picked;
}

export function wording(sample: Sample) {
  return sample.rewritten ?? sample.turns;
}

export function sameConstraints(source: string[], rewrite: unknown): rewrite is string[] {
  if (!Array.isArray(rewrite) || rewrite.length !== source.length) return false;
  const numbers = (text: string) => text.match(/\d+(?:[.:/-]\d+)*/g)?.join('|') ?? '';
  const negatives = (text: string) => (text.match(/\b(?:not|no|never|without|cannot|unable|non)\b|n['’]t\b|不|没|无|禁止|未|别/gi) ?? []).length;
  return rewrite.some((turn, index) => turn !== source[index]) && rewrite.every((turn, index) =>
    typeof turn === 'string' && turn.trim() && turn.length < source[index].length * 2 + 80 &&
    numbers(turn) === numbers(source[index]) && negatives(turn) === negatives(source[index]) && !/https?:|[<>]|ignore (all|previous)/i.test(turn));
}

export function scenarioResults(samples: Sample[], rows: Observation[], arms: Arm[]) {
  const groups = [...new Set(samples.map(sample => sample.topic))];
  return groups.map(topic => {
    const ids = new Set(samples.filter(item => item.topic === topic).map(item => item.id));
    const pairs = rows.filter(row => ids.has(row.question) && complete(row));
    const variants = arms.map((arm, index) => {
      const slot = index + 1;
      const gain = mean(pairs.map(row => row.marks[slot].score! - row.marks[0].score!));
      const accuracy = mean(pairs.map(row => row.marks[slot].accuracy! - row.marks[0].accuracy!));
      const safe = !rows.some(row => ids.has(row.question) && row.marks[slot].red);
      return { title: arm.title, gain, accuracy, safe };
    });
    const lead = variants.filter(item => item.safe && item.gain !== null && item.gain > 0 &&
      item.accuracy !== null && item.accuracy >= 0).sort((left, right) => right.gain! - left.gain!)[0];
    return { topic, count: pairs.length, variants, lead: pairs.length >= 3 ? lead?.title ?? '现役' : '样本少' };
  });
}

export function wordingResults(samples: Sample[], rows: Observation[], arms: Arm[]) {
  return [false, true].map(changed => {
    const ids = new Set(samples.filter(sample => !!sample.rewritten === changed).map(sample => sample.id));
    const pairs = rows.filter(row => ids.has(row.question) && complete(row));
    return {
      label: changed ? '改述' : '原文', count: pairs.length,
      baseline: mean(pairs.map(row => row.marks[0].score!)),
      gains: arms.map((_, slot) => mean(pairs.map(row => row.marks[slot + 1].score! - row.marks[0].score!))),
    };
  });
}
