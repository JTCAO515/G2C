import { createHash } from 'node:crypto';
import { callLimit, LIVE_ID, PRODUCTION_DEPTH, PRODUCTION_MODEL, RUN_LIMIT_MS, SCENARIOS, type Settings } from './config';
import { acquire, getSettings, json, logEvent, newId, one, q, release } from './db';
import { dailyWindow, focusBudget, focusReservation, ScheduleChanged } from './daily-rounds';
import { tick, runRound, type Question, type TickReport } from './engine';
import { FOCUS_ARMS, normalizePick, SIZE, selectSamples, wording, type Arm, type Candidate, type FocusPick, type Mark, type Observation, type Sample } from './focus-design';
import { learn, type LearningReceipts } from './focus-learn';
import { DIGEST_RETRY_MIN, DIGEST_TRIES, writeDigest, type Digest, type DigestTry, type Reason, type Reply } from './focus-digest';
import { ARM_SLOTS, armKey, entries, isRewriteGeneration, screen, type Generation, type Jury } from './focus-series';
import { injectionAppliesAtTurn } from './harness-change';
import { prepareChange } from './harness';
import { AUTHOR_MODELS, COMPARISON_MIN_JUDGES, FOCUS_SCREEN_JUDGES, JUDGE_MODELS, REPORT_REVIEWERS } from './model-policy';
import { ORIGINAL_WORDING } from './question-evidence';
import { JURY_WEIGHTS } from './model-scorecard';
import { available, callsToday, isSkippedNoCredit, ModelSkippedNoCredit, pausedModels, roundMode, skippedProviders, vendorOf } from './models';
import { CONVERSATION_RUBRIC } from './checks';
import { finishWork, publishWork } from './runtime-status';

type Slot = Arm & { id: string; item: string };
export type Focus = {
  id: string; generation: number; mode: 'real' | 'fake'; baseline: string; note: string; samples: Sample[];
  /** Series 1 is the run JT started on 2026-12-13 (no field); each restart after a stop is the next series. */
  series?: number;
  /** armKey of the reigning champion; absent or null while the live prompt is the one to beat. */
  champion?: string | null;
  receipts?: LearningReceipts; pendingRound?: string; attempt?: string;
  /** Active author model's plain-language report on this generation, written once the next generation exists. */
  digest?: Digest; digestTry?: DigestTry;
  /** Who scores this generation: 'single' — FOCUS_SCREEN_JUDGE alone; absent (before 12-15 evening) or 'double' — both. */
  jury?: Jury;
  /** Arm key this double-judged generation confirms before its promotion; arm keys that failed confirmation. */
  confirming?: string | null; unconfirmed?: string[];
  arms: Slot[]; rounds: string[]; state: 'active' | 'paused' | 'stopped'; pending: string | null;
};
const fingerprint = `md5(jsonb_build_array(qn.turns, qn.locale, qn.scenario, qn.checks, qn.reference_answer)::text)`;
const validJudges = `select count(*) from answer_scores s where s.answer_id = a.id and s.overall is not null
  and s.judge_model = any($2::text[]) and s.dims ?& array[${Object.keys(JURY_WEIGHTS).map(key => `'${key}'`).join(', ')}]`;

/** Look-back windows tried in order when the pick names none, in days including today. */
export const LOOKBACK_DAYS = [2, 7, 30] as const;
const PICK_KEY = 'focus:pick';

export async function readPick(): Promise<FocusPick> {
  const row = await one<{ value: unknown }>('select value from settings where key = $1', [PICK_KEY]);
  return normalizePick(row?.value);
}

export async function savePick(change: (pick: FocusPick) => Partial<FocusPick>) {
  const current = await readPick();
  const next = normalizePick({ ...current, ...change(current) });
  await q(`insert into settings (key, value) values ($1, $2::jsonb) on conflict (key) do update set value = excluded.value`,
    [PICK_KEY, json(next)]);
  return next;
}

/**
 * The questions a new series starts from (selectSamples with the stored pick), each scored by the latest double-judged
 * answer of the live model to its original wording. Without a set window two days come first, so a new model's own
 * answers are used when there are enough; older days only fill a pool that is too small. Pinned questions are looked
 * up whatever their age.
 */
export async function candidates(given?: FocusPick) {
  const pick = given ?? await readPick();
  let samples: Sample[] = [];
  for (const days of pick.days ? [pick.days] : LOOKBACK_DAYS) {
    const rows = await q<Candidate>(
      `select distinct on (qn.id) qn.id, qn.turns, qn.locale, qn.scenario, ${fingerprint} as fingerprint,
         a.id answer_id, a.composite score, r.id round_id, r.created_at
       from rounds r join questions qn on qn.id = r.question_id
       join answers a on a.round_id = r.id and a.contestant_id = $3
       where r.status = 'done' and r.data_mode = $1 and qn.status = 'active' and ${ORIGINAL_WORDING}
         and not exists (select 1 from judgments j where j.round_id=r.id and j.judge_model=any($2::text[]) and j.error is not null)
         and (qn.id = any($6::text[])
           or r.created_at >= (((now() at time zone 'Asia/Shanghai')::date - $5::int)::timestamp at time zone 'Asia/Shanghai'))
         and not (qn.id = any($7::text[]))
         and a.error is null and btrim(a.final_text) <> '' and a.composite is not null
         and a.format_stats->>'rubric' = $4 and (${validJudges}) >= ${COMPARISON_MIN_JUDGES}
       order by qn.id, r.created_at desc, r.id desc`,
      [roundMode(), [...JUDGE_MODELS, 'anthropic/claude-opus-5-5'], LIVE_ID, CONVERSATION_RUBRIC, days - 1, pick.include, pick.exclude]);
    samples = selectSamples(rows, pick);
    if (samples.length === SIZE) break;
  }
  return samples;
}

export function selectionKey(samples: Sample[]) {
  return createHash('sha256').update(json(samples.map(sample => [sample.answer_id, sample.fingerprint]))).digest('hex');
}

const SERIES = `coalesce((evidence->>'series')::int, 1)`;
export const seriesOf = (plan: Pick<Focus, 'series'>) => plan.series ?? 1;

/** The latest generation, of the given series (default: the latest series) and generation if given. */
export async function readFocus(generation?: number, series?: number) {
  const row = await one<{ evidence: Focus }>(
    `select evidence from harness_reports where status = 'focus50' and evidence->>'mode' = $1
       and ($2::int is null or (evidence->>'generation')::int = $2) and ($3::int is null or ${SERIES} = $3)
     order by ${SERIES} desc, (evidence->>'generation')::int desc limit 1`, [roundMode(), generation ?? null, series ?? null]);
  return row?.evidence;
}

/** Every generation of a series with its answers, oldest first: the input for pooled results and promotion. */
export async function readSeries(series: number): Promise<(Generation & { plan: Focus })[]> {
  const plans = (await q<{ evidence: Focus }>(
    `select evidence from harness_reports where status = 'focus50' and evidence->>'mode' = $1 and ${SERIES} = $2
     order by (evidence->>'generation')::int`, [roundMode(), series])).map(row => row.evidence);
  return Promise.all(plans.map(async plan => ({ plan, generation: plan.generation, samples: plan.samples, arms: plan.arms, jury: plan.jury,
    rows: await observations(plan) })));
}

async function save(plan: Focus) {
  await q("update harness_reports set evidence = $2::jsonb where id = $1 and status = 'focus50'", [plan.id, json(plan)]);
}

/** The judges of a generation: one screening judge from the fallback pool, or the first 2 distinct-vendor primary judges. */
export const juryOf = (plan: Pick<Focus, 'jury'>) => plan.jury === 'single' ? [FOCUS_SCREEN_JUDGES[0]] : JUDGE_MODELS.slice(0, COMPARISON_MIN_JUDGES);

async function createGeneration(samples: Sample[], generation: number, designs: Arm[], note = '首代：同一现役底稿，分别测试事实校准、行动版式和组合。',
  series = 1, champion: string | null = null, screening: Pick<Focus, 'jury' | 'confirming' | 'unconfirmed'> = { jury: 'single' }) {
  const base = await one<{ prompt_id: string; text_zh: string; text_en: string }>(
    `select c.prompt_id, p.text_zh, p.text_en from contestants c join prompts p on p.id = c.prompt_id
     where c.id = $1 and c.model = $2 and c.depth = $3 and c.enabled`, [LIVE_ID, PRODUCTION_MODEL, PRODUCTION_DEPTH]);
  if (!base) throw new Error('无法核实现役配置');
  const mode = roundMode();
  const id = 'focus50-' + mode + (series > 1 ? '-s' + series : '') + '-' + generation;
  // Titles name the arms on the pages and in summaries, so within one generation they must differ.
  const arms = designs.map(({ title, text, keywords, reason }, index) => ({
    title: designs.findIndex(other => other.title === title) < index ? title + ' · ' + armKey({ text, keywords }).slice(0, 4) : title,
    text, keywords, reason, id: newId('v50'), item: newId('i50') }));
  const plan: Focus = { id, generation, mode, samples, arms, note, baseline: base.prompt_id, rounds: [], state: 'active', pending: null,
    ...(series > 1 ? { series } : {}), champion, jury: screening.jury ?? 'single',
    ...(screening.confirming ? { confirming: screening.confirming } : {}),
    ...(screening.unconfirmed?.length ? { unconfirmed: screening.unconfirmed } : {}) };
  const variants = arms.map((arm, index) => {
    const change = { kind: 'inject', when: arm.keywords?.length ? { keywords: arm.keywords } : { scenarios: Object.keys(SCENARIOS) }, new_text: arm.text };
    const applied = prepareChange(change, base);
    if ('error' in applied) throw new Error(applied.error);
    return { ...arm, idx: index + 1, change, inject: applied.inject };
  });
  await q(`with created as (
      insert into harness_reports (id, status, trigger, summary, evidence)
      values ($1,'focus50','manual_prompt','50 题 · 独立对照',$2::jsonb) returning id
    ), variants as (
      select * from jsonb_to_recordset($3::jsonb) as v(id text, item text, idx int, title text, change jsonb, inject jsonb)
    ), items as (
      insert into harness_items (id, report_id, idx, area, title, change, details, contestant_id, prompt_id, test_status)
      select v.item, created.id, v.idx, 'inject', v.title, v.change, '{"question_ids":[]}'::jsonb, v.id, $4, 'focus50'
      from variants v cross join created returning id
    )
    insert into contestants (id, label, model, thinking, depth, prompt_id, grp, enabled, parent_id, harness_item, inject)
    select v.id, $1 || ' · ' || v.title, $5, true, $6, $4, 'prod', false, $7, v.item, v.inject
    from variants v join items on items.id = v.item`, [id, json(plan), json(variants), plan.baseline, PRODUCTION_MODEL, PRODUCTION_DEPTH, LIVE_ID]);
  return plan;
}

export async function controlFocus(intent: string, expected: string) {
  if (!(await acquire(RUN_LIMIT_MS + 30_000, 'focus-router'))) return 'busy';
  try {
    return await changeFocusState(intent, expected);
  } finally {
    await release('focus-router');
  }
}

export async function dispatchRound(options: Parameters<typeof tick>[0]) {
  if (!(await acquire(RUN_LIMIT_MS + 30_000, 'focus-router'))) {
    return { rounds: [], generated: 0, evolved: null, skipped: '上一轮尚未结束', errors: [] };
  }
  try {
    // JT 2026-12-15: the 50-question series no longer holds the whole day. Scheduled ticks alternate, so it gets at
    // most FOCUS_SHARE of today's rounds and the question bank (new-model refresh, harness tests) the rest.
    // Whichever side is not due, or did nothing, or failed, leaves the slot to the other, so neither can hold it.
    const scheduled = !options?.questionId && !options?.matrixId && !options?.force;
    // JT 2026-12-15 (later): a share of 1 on /focus runs only the series while it is active; the bank waits.
    // As many series rounds as fit in this run, one after another; the next cron finds the lock held and waits.
    if (scheduled && await exclusiveFocus()) {
      const total: TickReport = { rounds: [], generated: 0, evolved: null, errors: [] };
      const end = Date.now() + FOCUS_BURST_MS;
      let longest = 0;
      for (let first = true; ; first = false) {
        // Start the next step only if it can finish before the function is cut off: at least the slowest step so far
        // with room to spare, and a full proposal-and-review budget when the step is a generation change.
        // A generation change, and the report on the finished generation that follows it, each get the long budget.
        const evolving = (await readFocus())?.rounds.length === SIZE || !!total.evolved && !total.digest;
        const need = evolving ? FOCUS_EVOLVE_MS : Math.max(FOCUS_STEP_MS, longest * 1.5);
        if (!first && end - Date.now() < need) break;
        const began = Date.now();
        let step: TickReport | null;
        try {
          step = await focusTick(true);
          longest = Math.max(longest, Date.now() - began);
        } catch (error) {
          if (isSkippedNoCredit(error)) {
            return { ...total, skipped: true, reason: 'no_credit', skipped_models: error.models };
          }
          const message = String((error as Error).message ?? error).slice(0, 300);
          await logEvent('error', '50 题复测本轮出错（只跑复测，本时段不改跑题库）：' + message);
          total.errors.push(message);
          break;
        }
        if (!step || (!step.rounds.length && !step.evolved && !step.digest)) {
          if (step?.skipped === true && step.reason === 'no_credit') {
            return { ...total, skipped: true, reason: 'no_credit', skipped_models: step.skipped_models ?? [] };
          }
          if (!total.rounds.length && !total.evolved && !total.digest) {
            const why = typeof step?.skipped === 'string' ? step.skipped : '专测已结束';
            // A series that cannot run (question changed, call limit, a receipt to settle) leaves the slot to the
            // bank instead of holding the whole Lab idle; a run still in progress is not such a case.
            if (why === '上一轮尚未结束') return { ...total, skipped: why };
            await logEvent('warn', '只跑复测但本时段复测跑不了（' + why + '），改跑题库');
            return await tick(options);
          }
          break;
        }
        total.rounds.push(...step.rounds);
        if (step.evolved) total.evolved = step.evolved;
        if (step.digest) total.digest = step.digest;
      }
      return total;
    }
    const focusFirst = scheduled && await focusTurn();
    if (focusFirst) {
      const report = await focusAttempt();
      if (report) return report;
    }
    const report = await tick(options);
    if (scheduled && !focusFirst && !report.rounds.length) return (await focusAttempt()) ?? report;
    return report;
  } finally {
    await release('focus-router');
  }
}

/** The share of a day's rounds the 50-question series may take. */
/** Default share of a day's scheduled rounds for the series; /focus can set 1 (only the series) instead. */
export const FOCUS_SHARE = 0.5;
export const FOCUS_SHARES = [0.5, 1] as const;
const SHARE_KEY = 'focus:share';
export const focusDue = (focusRounds: number, allRounds: number, share: number = FOCUS_SHARE) => focusRounds <= allRounds * share;

/** Time one scheduled run keeps starting series rounds when only the series runs; a round started late still finishes. */
export const FOCUS_BURST_MS = RUN_LIMIT_MS - 60_000;
/** Time kept free before starting one more series round, and before a generation change (proposal plus review). */
export const FOCUS_STEP_MS = 300_000;
export const FOCUS_EVOLVE_MS = 420_000;

/** Share 1 and an active series: only the series runs (scheduled bank rounds and harness tests wait). */
export async function exclusiveFocus() {
  if ((await readShare()) < 1) return false;
  return (await readFocus())?.state === 'active';
}

export async function readShare(): Promise<number> {
  const row = await one<{ value: unknown }>('select value from settings where key = $1', [SHARE_KEY]);
  return FOCUS_SHARES.includes(row?.value as typeof FOCUS_SHARES[number]) ? row!.value as number : FOCUS_SHARE;
}

export async function saveShare(share: number) {
  if (!FOCUS_SHARES.includes(share as typeof FOCUS_SHARES[number])) return false;
  await q(`insert into settings (key, value) values ($1, to_jsonb($2::float8)) on conflict (key) do update set value = excluded.value`,
    [SHARE_KEY, share]);
  return true;
}

/** One 50-question step if it actually played a round or evolved; its failure is logged, never passed on. */
async function focusAttempt(): Promise<TickReport | null> {
  try {
    const report = await focusTick();
    if (report?.skipped === true && report.reason === 'no_credit') return report;
    return report && (report.rounds.length || report.evolved || report.digest) ? report : null;
  } catch (error) {
    if (isSkippedNoCredit(error)) {
      return { rounds: [], generated: 0, evolved: null, skipped: true, reason: 'no_credit', skipped_models: error.models, errors: [] };
    }
    await logEvent('error', '50 题复测本轮出错，改跑题库：' + String((error as Error).message ?? error).slice(0, 300));
    return null;
  }
}

async function focusTurn() {
  const plan = await readFocus();
  if (!plan || plan.state !== 'active') return false;
  const today = await one<{ focus: number; total: number }>(
    `select count(*) filter (where r.id in (select jsonb_array_elements_text(h.evidence->'rounds') from harness_reports h
         where h.status = 'focus50' and h.evidence->>'mode' = $1))::int as focus, count(*)::int as total
     from rounds r where r.data_mode = $1 and r.status <> 'skipped_no_credit'
       and r.created_at >= (date_trunc('day', now() at time zone 'Asia/Shanghai') at time zone 'Asia/Shanghai')`,
    [plan.mode]);
  return focusDue(today?.focus ?? 0, today?.total ?? 0, await readShare());
}

async function changeFocusState(intent: string, expected: string) {
  if (!(await acquire(RUN_LIMIT_MS + 30_000))) return 'busy';
  try {
    const plan = await readFocus();
    if (intent === 'start' && (!plan || plan.state === 'stopped')) {
      if (!(await acquire(RUN_LIMIT_MS + 30_000, 'harness-lease'))) return 'busy';
      try {
        const samples = await candidates();
        if (samples.length !== SIZE || selectionKey(samples) !== expected) return 'changed';
        const settings = await getSettings();
        if (settings.generatedPoolTarget !== 0 || settings.maxHarnessTests < FOCUS_ARMS.length) return 'settings';
        const series = plan ? seriesOf(plan) + 1 : 1;
        await createGeneration(samples, 1, FOCUS_ARMS,
          series > 1 ? '第 ' + series + ' 轮系列首代：现役是要超过的对象，三个挑战方案跨代累计同题对照。' : undefined, series);
      } finally {
        await release('harness-lease');
      }
    } else if (intent === 'resolve') {
      if (!plan?.pending || expected !== plan.attempt || plan.state === 'stopped') return 'changed';
      if (plan.pendingRound && !(await reconcile(plan, true))) return 'changed';
      await seats(plan, false);
      plan.pending = null;
      await save(plan);
    } else {
      if (!plan || plan.id !== expected || plan.state === 'stopped') return 'changed';
      if (intent === 'pause' && plan.state === 'active') plan.state = 'paused';
      else if (intent === 'resume' && plan.state === 'paused' && !plan.pending) plan.state = 'active';
      else if (intent === 'stop') {
        await seats(plan, false);
        plan.state = 'stopped';
      } else return 'changed';
      await save(plan);
    }
    return 'ok';
  } finally {
    await release();
  }
}

export async function observations(plan: Focus): Promise<Observation[]> {
  if (!plan.rounds.length) return [];
  const ids = [LIVE_ID, ...plan.arms.map(arm => arm.id)];
  const interrupted = new Set((await q<{ id: string }>(
    "select id from rounds where id=any($1::text[]) and data_mode=$2 and status='failed'", [plan.rounds, plan.mode])).map(row => row.id));
      const rows = await q<{ round_id: string; question_id: string; contestant_id: string; score: number | null; red: boolean; failed: boolean;
    injected: number; latency: number | null; dims: Record<string, number> | null }>(
    `select r.id round_id, r.question_id, a.contestant_id, a.latency_ms latency, a.error is not null as failed,
       a.rule_checks @> '[{"redLine":true,"passed":false}]'::jsonb as red,
       (select count(*)::int from jsonb_array_elements(a.turn_calls) step where step->>'injected'='true') injected,
       case when r.status in ('done','focus_rewrite','focus_screen') and
         (select count(distinct j.judge_model) from judgments j where j.round_id=r.id and j.judge_model=any($2::text[]) and j.error is null)=$7
         and a.error is null and a.prompt_id=$5 and a.format_stats->>'rubric'=$6
         and (${validJudges})=$7 and btrim(a.final_text) <> '' then a.composite end score,
       (select jsonb_object_agg(metric, value) from (
         select dim.key as metric, avg(dim.value::float) as value from answer_scores s
         cross join lateral jsonb_each_text(s.dims) dim
         where s.answer_id=a.id and s.judge_model=any($2::text[]) group by dim.key
       ) scores) dims
     from answers a join rounds r on r.id = a.round_id
     where r.id = any($1::text[]) and r.data_mode=$3 and a.contestant_id=any($4::text[])`,
    [plan.rounds, plan.jury === 'single' ? [...FOCUS_SCREEN_JUDGES, 'anthropic/claude-opus-5-5'] : [...JUDGE_MODELS, 'anthropic/claude-opus-5-5'], plan.mode, ids, plan.baseline, CONVERSATION_RUBRIC, plan.jury === 'single' ? 1 : COMPARISON_MIN_JUDGES]);
  return plan.rounds.map((round, index) => {
    const question = plan.samples[index].id;
    const marks = ids.map((id, slot): Mark => {
      const row = rows.find(entry => entry.round_id === round && entry.question_id === question && entry.contestant_id === id);
      const dims = row?.dims ?? {};
      const sample = plan.samples[index];
      const turns = wording(sample);
      const keywords = plan.arms[slot - 1]?.keywords;
      const expected = keywords?.length ? turns.filter((_, position) =>
        injectionAppliesAtTurn({ keywords }, { scenario: sample.scenario, turns }, position)).length : turns.length;
      const complete = row && (!slot || row.injected === expected);
      return { failed: row?.failed ?? false, score: complete ? row.score : null, accuracy: dims.accuracy ?? null, dims,
        injected: row?.injected ?? 0, red: !!row?.red, latency: row?.latency ?? null };
    });
    return { question, round, marks, interrupted: interrupted.has(round) };
  });
}

async function reconcile(plan: Focus, confirm = false) {
  if (!plan.pendingRound || !plan.pending) return false;
  const sample = plan.samples[plan.rounds.length];
  const receipt = await one<{ status: string }>(
    `select status from rounds where id=$1 and question_id=$2 and data_mode=$3`, [plan.pendingRound, plan.pending, plan.mode]);
  if (!receipt || (receipt.status === 'running' && !confirm)) return false;
  if (receipt.status === 'skipped_no_credit') {
    // Clean skip: do NOT record in plan.rounds so the question is retried cleanly once credits return.
    plan.pending = null;
    delete plan.pendingRound;
    await save(plan);
    return true;
  }
  if (receipt.status === 'running') {
    await q(`update rounds set status='failed', error='专测中断，已核对并保留部分回执' where id=$1 and status='running'`, [plan.pendingRound]);
  } else if (receipt.status === 'done' && sample.rewritten) {
    await q("update rounds set status='focus_rewrite' where id=$1 and status='done'", [plan.pendingRound]);
  } else if (receipt.status === 'done' && plan.jury === 'single') {
    // One judge's score is not the bank's two-judge score: keep it out of question averages and the home page.
    await q("update rounds set status='focus_screen' where id=$1 and status='done'", [plan.pendingRound]);
  } else if (!['done', 'failed', 'focus_rewrite', 'focus_screen'].includes(receipt.status)) return false;
  plan.rounds.push(plan.pendingRound);
  plan.pending = null;
  delete plan.pendingRound;
  await save(plan);
  return true;
}

async function seats(plan: Focus, active: boolean) {
  const updated = await q(
    `with items as (
       update harness_items set test_status = $2 where report_id = $1 returning contestant_id
     )
     update contestants set enabled = $3 from items where contestants.id = items.contestant_id returning contestants.id`,
    [plan.id, active ? 'running' : 'focus50', active]);
  if (updated.length !== plan.arms.length) throw new Error('对照组不完整');
}

async function ready(settings: Settings, turns: number, mode: 'single' | 'double' = 'double'): Promise<{ ok: true; judges: string[] } | { ok: false; skipped: string; noCreditModels?: string[] }> {
  const [calls, paused, cooled] = await Promise.all([callsToday(), pausedModels(), skippedProviders()]);
  const skippedByVendor = new Map(cooled.map((entry) => [entry.provider, entry]));
  const answerSkip = skippedByVendor.get(vendorOf(PRODUCTION_MODEL));
  if (answerSkip) return { ok: false, skipped: `${PRODUCTION_MODEL} 余额不足已跳过`, noCreditModels: [PRODUCTION_MODEL] };
  if (!available(PRODUCTION_MODEL, 'answer') || paused.has(PRODUCTION_MODEL)) return { ok: false, skipped: PRODUCTION_MODEL + ' 不可用' };
  const required = turns * (FOCUS_ARMS.length + 1);
  if ((calls.get(PRODUCTION_MODEL) ?? 0) + required > callLimit(PRODUCTION_MODEL, settings)) {
    return { ok: false, skipped: PRODUCTION_MODEL + ' 今日调用余量不足' };
  }
  const pool = mode === 'single' ? FOCUS_SCREEN_JUDGES : JUDGE_MODELS;
  const eligible = pool.filter((m) => available(m, 'judge') && !paused.has(m) && (calls.get(m) ?? 0) + 1 <= callLimit(m, settings));
  const picked: string[] = [];
  const need = mode === 'single' ? 1 : COMPARISON_MIN_JUDGES;
  for (const model of eligible) {
    if (picked.length >= need) break;
    if (!picked.some((existing) => vendorOf(existing) === vendorOf(model))) picked.push(model);
  }
  if (picked.length < need) {
    const missing = pool.filter((m) => !picked.includes(m));
    const hasBillingSkip = missing.some((m) => skippedByVendor.has(vendorOf(m)));
    return {
      ok: false,
      skipped: `可用评委不足 ${need} 家`,
      ...(hasBillingSkip || !picked.length ? { noCreditModels: missing } : {}),
    };
  }
  return { ok: true, judges: picked };
}

async function readyForLearn(settings: Settings): Promise<{ ok: true } | { ok: false; skipped: string; noCreditModels?: string[] }> {
  const [calls, paused, cooled] = await Promise.all([callsToday(), pausedModels(), skippedProviders()]);
  const skippedByVendor = new Map(cooled.map((entry) => [entry.provider, entry]));
  const eligible = (pool: readonly string[], role: 'author' | 'report_review') =>
    pool.filter((m) => available(m, role) && !paused.has(m) && (calls.get(m) ?? 0) + 1 <= callLimit(m, settings));
  if (!eligible(AUTHOR_MODELS, 'author').length) {
    const hasBillingSkip = AUTHOR_MODELS.some((m) => skippedByVendor.has(vendorOf(m)));
    return {
      ok: false,
      skipped: '可用作者模型不足',
      ...(hasBillingSkip ? { noCreditModels: [...AUTHOR_MODELS] } : {}),
    };
  }
  if (!eligible(REPORT_REVIEWERS, 'report_review').length) {
    const hasBillingSkip = REPORT_REVIEWERS.some((m) => skippedByVendor.has(vendorOf(m)));
    return {
      ok: false,
      skipped: '可用复核模型不足',
      ...(hasBillingSkip ? { noCreditModels: [...REPORT_REVIEWERS] } : {}),
    };
  }
  return { ok: true };
}

/** One step of the series. unlimited (share 1): no day pacing and no daily round cap; model call limits still apply. */
export async function focusTick(unlimited = false): Promise<TickReport | null> {
  let plan = await readFocus();
  if (!plan || plan.state === 'stopped') return null;
  const report: TickReport = { rounds: [], generated: 0, evolved: null, errors: [] };
  const skip = (skipped: string) => ({ ...report, skipped });
  if (!(await acquire(RUN_LIMIT_MS + 30_000))) return skip('上一轮尚未结束');
  let started = 0;
  try {
    plan = await readFocus();
    if (!plan || plan.state === 'stopped') return skip('专测已结束');
    if (plan.pending === 'learning') return skip('迭代回执未知，暂停自动重试');
    if (plan.pending) {
      await seats(plan, false);
      if (!(await reconcile(plan))) return skip('回执未知，暂停自动重试');
      return skip('已对账上轮，未重复调用');
    }
    if (plan.state === 'paused') return skip('50 题复测已暂停');
    const [settings, window] = await Promise.all([getSettings(), dailyWindow()]);
    if (settings.paused || settings.maxHarnessTests < plan.arms.length) return skip('已暂停或实测名额不足');
    if (!unlimited && !focusBudget(window, settings.dailyRounds).due) return skip('未到下一时段或今日额度已满');
    if (plan.rounds.length === SIZE) {
      const check = await readyForLearn(settings);
      if (!check.ok) {
        return check.noCreditModels
          ? { ...report, skipped: true, reason: 'no_credit', skipped_models: check.noCreditModels }
          : skip(check.skipped);
      }
      const marks = await observations(plan);
      plan.pending = 'learning';
      plan.attempt = newId('attempt');
      await save(plan);
      const active = plan;
      const series = seriesOf(active);
      const history = await readSeries(series);
      const next = active.generation + 1;
      // A confirmation generation is judged at the next change, so that change is never a rewrite generation.
      const rewrite = isRewriteGeneration(next) && !active.confirming;
      // A rewrite generation keeps every arm; otherwise the pooled verdicts promote, drop or keep each challenger, a
      // promotion first passing one double-judged generation (screen).
      const decided = rewrite
        ? { champion: active.arms.find(arm => armKey(arm) === active.champion) ?? null, arms: active.arms.slice(0, ARM_SLOTS),
          vacancies: Math.max(0, ARM_SLOTS - active.arms.length), verdicts: [], promoted: null, dropped: [] as string[],
          jury: 'single' as Jury, confirming: null, unconfirmed: active.unconfirmed ?? [], checked: null }
        : screen(entries(history), active.arms, active.champion ?? null, active.confirming ?? null, active.unconfirmed ?? [],
          active.generation);
      const tried = new Set(history.flatMap(generation => generation.arms.map(arm => arm.text.trim())));
      let learned;
      try {
        learned = await learn(active, marks, async () => save(active), async () => {
          const latest = await getSettings();
          const clock = await dailyWindow();
          if (latest.paused || latest.maxHarnessTests < active.arms.length || clock.day !== window.day ||
              (!unlimited && !focusBudget(clock, latest.dailyRounds).due)) throw new ScheduleChanged('已暂停、跨日或用量达到上限');
        }, { rewrite, vacancies: decided.vacancies, kept: decided.arms, tried });
      } catch (error) {
        if (isSkippedNoCredit(error)) {
          active.pending = null;
          await save(active);
          return { ...report, skipped: true, reason: 'no_credit', skipped_models: error.models };
        }
        throw error;
      }
      const title = (key: string) => active.arms.find(arm => armKey(arm) === key)?.title ?? key;
      const verdict = [
        decided.promoted ? '晋级为冠军：' + title(decided.promoted) : '',
        decided.confirming && decided.confirming !== active.confirming
          ? '「' + title(decided.confirming) + '」累计已达晋级条件，下一代改为双评委复核，复核通过才晋级' : '',
        active.confirming && decided.checked === 'failed' ? '「' + title(active.confirming) + '」双评复核不如冠军，不晋级' : '',
        active.confirming && decided.checked === 'short' && decided.confirming === active.confirming
          ? '「' + title(active.confirming) + '」双评复核有效对照不足，再复核一代' : '',
        active.confirming && decided.checked === 'passed' && decided.promoted !== active.confirming
          ? '「' + title(active.confirming) + '」双评复核通过，但并入复核数据后累计成绩不再领先，暂不晋级' : '',
        decided.dropped.length ? '淘汰：' + decided.dropped.map(title).join('、') : '',
      ].filter(Boolean).join('；');
      plan = await createGeneration(learned.samples, next, [...decided.arms, ...learned.arms],
        [verdict, learned.note].filter(Boolean).join('；'), series, decided.champion ? armKey(decided.champion) : null,
        { jury: decided.jury, confirming: decided.confirming, unconfirmed: decided.unconfirmed });
      report.evolved = plan.id;
      return report;
    }
    const written = await digestStep(seriesOf(plan));
    if (written) {
      report.digest = written;
      return report;
    }
    const sample = plan.samples[plan.rounds.length];
    const question = await one<Question>(
      `select qn.*, 1 as runs from questions qn join contestants base on base.id = $2 and base.prompt_id = $3
       and base.enabled and base.model = $4 and base.depth = $5
       where qn.id = $1 and qn.status = 'active' and ${fingerprint} = $6`,
      [sample.id, LIVE_ID, plan.baseline, PRODUCTION_MODEL, PRODUCTION_DEPTH, sample.fingerprint]);
    if (!question) return skip('原题或现役基准已变化，停止复测');
    const check = await ready(settings, question.turns.length, plan.jury === 'single' ? 'single' : 'double');
    if (!check.ok) {
      return check.noCreditModels
        ? { ...report, skipped: true, reason: 'no_credit', skipped_models: check.noCreditModels }
        : skip(check.skipped);
    }
    started = Date.now();
    plan.pending = sample.id;
    plan.attempt = newId('attempt');
    await save(plan);
    try {
      await seats(plan, true);
      const reportId = plan.id;
      const screening = plan.jury === 'single' ? check.judges : null;
      const round = await focusReservation.run({ id: reportId, unlimited }, () => runRound({
        ...question, turns: wording(sample), comparison_report: reportId, ...(screening ? { focus_jury: screening } : {}),
      }, settings, window.day));
      plan.pendingRound = round;
      if (!(await reconcile(plan))) throw new Error('无法确认专测轮次回执');
      report.rounds.push(round);
    } catch (error) {
      if (error instanceof ScheduleChanged) {
        plan.pending = null;
        await save(plan);
        return skip(error.message);
      }
      if (isSkippedNoCredit(error)) {
        plan.pending = null;
        delete plan.pendingRound;
        await save(plan);
        return { ...report, skipped: true, reason: 'no_credit', skipped_models: error.models };
      }
      throw error;
    } finally {
      await seats(plan, false);
    }
    return report;
  } finally {
    try {
      if (started) await finishWork(started);
    } finally {
      await release();
    }
  }
}

/**
 * The oldest finished generation of the series still without a report, once the generation after it exists (so the
 * report can say what comes next). Each attempt is marked first and retried only after DIGEST_RETRY_MIN minutes, at
 * most DIGEST_TRIES times, so a slow or failing report never blocks the series. Returns the report id when written.
 */
async function digestStep(series: number): Promise<string | null> {
  let generation: number | null = null;
  let dueId: string | null = null;
  try {
    const due = await one<{ id: string; generation: number }>(
      `select h.id, (h.evidence->>'generation')::int generation from harness_reports h
       where h.status = 'focus50' and h.evidence->>'mode' = $1 and ${SERIES.replaceAll('evidence', 'h.evidence')} = $2
         and jsonb_array_length(h.evidence->'rounds') = $3 and h.evidence->'digest' is null
         and coalesce((h.evidence->'digestTry'->>'tries')::int, 0) < $4
         and (h.evidence->'digestTry' is null or (h.evidence->'digestTry'->>'started_at')::timestamptz < now() - make_interval(mins => $5))
         and exists (select 1 from harness_reports n where n.status = 'focus50' and n.evidence->>'mode' = $1
           and ${SERIES.replaceAll('evidence', 'n.evidence')} = $2 and (n.evidence->>'generation')::int = (h.evidence->>'generation')::int + 1)
       order by (h.evidence->>'generation')::int limit 1`, [roundMode(), series, SIZE, DIGEST_TRIES, DIGEST_RETRY_MIN]);
    if (!due) return null;
    dueId = due.id;
    generation = due.generation;
    await q(`update harness_reports set evidence = jsonb_set(evidence, '{digestTry}', jsonb_build_object('started_at', now(),
        'tries', coalesce((evidence->'digestTry'->>'tries')::int, 0) + 1)) where id = $1`, [due.id]);
    const history = await readSeries(series);
    const target = history.find(step => step.generation === due.generation)!;
    const reasons = (await q<{ round_id: string; contestant_id: string; judge_model: string; reason: string }>(
      `select a.round_id, a.contestant_id, s.judge_model, s.reason from answers a join answer_scores s on s.answer_id = a.id
       where a.round_id = any($1::text[]) and a.contestant_id = any($2::text[]) and s.reason is not null`,
      [target.plan.rounds, [LIVE_ID, ...target.plan.arms.map(arm => arm.id)]]))
      .map((row): Reason => ({ round: row.round_id, contestant: row.contestant_id === LIVE_ID ? 'live' : row.contestant_id,
        judge: row.judge_model, reason: row.reason }));
    const replies = (await q<{ round_id: string; contestant_id: string; final_text: string }>(
      `select round_id, contestant_id, final_text from answers where round_id = any($1::text[]) and contestant_id = any($2::text[])
       and error is null and btrim(final_text) <> ''`,
      [target.plan.rounds, [LIVE_ID, ...target.plan.arms.map(arm => arm.id)]]))
      .map((row): Reply => ({ round: row.round_id, contestant: row.contestant_id === LIVE_ID ? 'live' : row.contestant_id, text: row.final_text }));
    const digest = await writeDigest(history, due.generation, reasons, replies);
    await q(`update harness_reports set evidence = jsonb_set(evidence - 'digestTry', '{digest}', $2::jsonb) where id = $1`, [due.id, json(digest)]);
    return due.id;
  } catch (error) {
    if (dueId && isSkippedNoCredit(error)) {
      // Do not burn the finite retry budget while providers are cooling down for no credit; keep backoff timestamp.
      await q(
        `update harness_reports set evidence = jsonb_set(evidence, '{digestTry}', jsonb_build_object(
           'started_at', now(),
           'tries', greatest(coalesce((evidence->'digestTry'->>'tries')::int, 1) - 1, 0)
         )) where id = $1`,
        [dueId],
      ).catch(() => undefined);
    }
    // Never let the report hold the series: log, and the caller plays a round as usual.
    await logEvent('warn', (generation ? '第 ' + generation + ' 代' : '复测') + '汇报没写成，稍后重试：'
      + String((error as Error).message ?? error).slice(0, 300)).catch(() => undefined);
    return null;
  }
}

/** Drops a generation's report so the next series step writes it again (JT 12-15: rewrite with corrected wording). */
export async function clearDigest(id: string) {
  const rows = await q(`update harness_reports set evidence = evidence - 'digest' - 'digestTry'
    where id = $1 and status = 'focus50' and evidence ? 'digest' returning id`, [id]);
  return rows.length === 1;
}
