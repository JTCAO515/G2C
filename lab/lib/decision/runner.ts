// The decision-model experiment. Two parts, both on real models (never in fake mode):
//
// 1. Gate test: every classifier labels the intent-gate cases (data/decision-cases.json, from the repository's
//    eval set, plus cases JT adds). Each result is stored, so recall, skip rate, latency and cost come from data.
// 2. Pipeline test: one Lab question is answered by the same answer model several ways: "direct" (no decision
//    step at all, what the Lab already does) and "route:<classifier>" (the classifier decides the intent first and
//    the answer model gets that route's instruction, the Lab's stand-in for Lio's intake → answer/planning split).
//    The same blind jury as the main loop scores all of them, so a decision model is judged by what it does to
//    the answer, not only by its labels.
import type { ModelMessage } from 'ai';
import cases from '../../data/decision-cases.json';
import { runChecks, ruleRate, type QuestionChecks } from '../checks';
import { acquire, getSettings, json, logEvent, newId, one, q, release } from '../db';
import { available, callModel, chinaDates, fakeMode, isSkippedNoCredit, ModelSkippedNoCredit, parseJsonObject, pausedModels, skippedProviders, vendorOf } from '../models';
import { contestantSystem, judgeSystem, judgeUser, scoreDims } from '../prompts';
import { CLASSIFIERS, classifier, DEFAULT_DECISION_SETTINGS, type DecisionSettings, type Intent, priceOf, type Turn } from './classifiers';

export type DecisionCase = { id: string; text: string; label: 'planning' | 'consult'; locale: string; sources: string[]; rule_skip: boolean | null };

export const FILE_CASES = cases.cases as DecisionCase[];
export const CASES_COMMIT: string = cases.source_commit;

const SCHEMA = [
  `create table if not exists decision_cases_extra (
    id text primary key, text text not null, label text not null, locale text not null, created_at timestamptz not null default now())`,
  `create table if not exists decision_results (
    id text primary key, case_id text not null, classifier text not null, model text not null, label text not null,
    needs_planning boolean, p double precision, intent text, confidence double precision, raw jsonb,
    latency_ms int, input_tokens int, output_tokens int, cost_cny double precision, error text,
    created_at timestamptz not null default now())`,
  `create index if not exists decision_results_by_classifier on decision_results (classifier, created_at)`,
  `create table if not exists decision_rounds (
    id text primary key, question_id text not null, status text not null, judges jsonb, error text,
    created_at timestamptz not null default now())`,
  `create table if not exists decision_answers (
    id text primary key, round_id text not null, pipeline text not null, label text not null, transcript jsonb not null,
    intents jsonb, classify_ms int, answer_ms int, total_ms int, cost_cny double precision, checks jsonb,
    rule_rate double precision, jury double precision, composite double precision, error text,
    created_at timestamptz not null default now())`,
  `create table if not exists decision_scores (
    answer_id text not null, judge text not null, overall double precision, dims jsonb, verdict text, reason text,
    primary key (answer_id, judge))`,
];

let ready: Promise<void> | undefined;
export function ensureSchema(): Promise<void> {
  ready ??= (async () => {
    for (const statement of SCHEMA) await q(statement);
  })().catch((error) => {
    ready = undefined;
    throw error;
  });
  return ready;
}

export async function decisionSettings(): Promise<DecisionSettings> {
  await ensureSchema();
  const row = await one<{ value: Partial<DecisionSettings> }>(`select value from settings where key = 'decision'`);
  return { ...DEFAULT_DECISION_SETTINGS, ...(row?.value ?? {}) };
}

export async function saveDecisionSettings(patch: Partial<DecisionSettings>) {
  const next = { ...(await decisionSettings()), ...patch };
  await q(`insert into settings (key, value) values ('decision', $1::jsonb) on conflict (key) do update set value = excluded.value`, [json(next)]);
  return next;
}

export async function allCases(): Promise<DecisionCase[]> {
  await ensureSchema();
  const extra = await q<{ id: string; text: string; label: 'planning' | 'consult'; locale: string }>(`select id, text, label, locale from decision_cases_extra`);
  return [...FILE_CASES, ...extra.map((e) => ({ ...e, sources: ['JT'], rule_skip: null }))];
}

const CHINA_DAY = `date_trunc('day', now() at time zone 'Asia/Shanghai') at time zone 'Asia/Shanghai'`;

function shuffle<T>(items: T[]): T[] {
  const a = [...items];
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

async function pool<T>(items: T[], size: number, work: (item: T) => Promise<void>) {
  const queue = [...items];
  await Promise.all(Array.from({ length: Math.min(size, queue.length) }, async () => {
    for (let item = queue.shift(); item !== undefined; item = queue.shift()) await work(item);
  }));
}

export function readyClassifiers(settings: DecisionSettings) {
  return CLASSIFIERS.filter((c) => settings.classifiers.includes(c.id) && c.ready());
}

// ---------- part 1: gate test ----------
export type ClassifyBatchResult = { done: number; skippedModels: string[]; reason?: 'no_credit' };

export async function classifyBatch(settings: DecisionSettings, limit: number): Promise<ClassifyBatchResult> {
  const active = readyClassifiers(settings);
  if (!active.length || limit <= 0) return { done: 0, skippedModels: [] };
  const counts = await q<{ case_id: string; classifier: string; n: number }>(
    `select case_id, classifier, count(*)::int as n from decision_results where error is null group by case_id, classifier`);
  const seen = new Map(counts.map((c) => [`${c.case_id}|${c.classifier}`, c.n]));
  const pairs = shuffle((await allCases()).flatMap((c) => active.map((k) => ({ c, k, n: seen.get(`${c.id}|${k.id}`) ?? 0 }))))
    .sort((a, b) => a.n - b.n)
    .slice(0, limit);
  let done = 0;
  const skippedModels = new Set<string>();
  await pool(pairs, 4, async ({ c, k }) => {
    const id = newId('dr');
    try {
      const d = await k.run([], c.text, settings);
      await q(
        `insert into decision_results (id, case_id, classifier, model, label, needs_planning, p, intent, confidence, raw, latency_ms, input_tokens, output_tokens, cost_cny)
         values ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::jsonb,$11,$12,$13,$14)`,
        [id, c.id, k.id, k.id === 'jev' ? `typesafe/${settings.jevModel}` : k.model, c.label, d.needsPlanning, d.p, d.intent, d.confidence,
          json(d.raw), d.latencyMs, d.inputTokens, d.outputTokens, d.costCny],
      );
      done++;
    } catch (error) {
      if (isSkippedNoCredit(error)) {
        for (const model of error.models.length ? error.models : [k.model]) skippedModels.add(model);
        return;
      }
      await q(`insert into decision_results (id, case_id, classifier, model, label, error) values ($1,$2,$3,$4,$5,$6)`,
        [id, c.id, k.id, k.model, c.label, String((error as Error).message ?? error).slice(0, 500)]);
    }
  });
  return {
    done,
    skippedModels: [...skippedModels],
    ...(skippedModels.size ? { reason: 'no_credit' as const } : {}),
  };
}

// ---------- part 2: pipeline test ----------
// What each route tells the answer model. The product splits planning from everything else (intake → planning
// pipeline or ordinary answer); the Lab has no planning backend, so a route is an instruction on top of the
// same baseline prompt. "direct" gets none, exactly like the main loop.
export const ROUTE_HINTS: Record<Intent, string> = {
  plan: 'Route: the traveler wants a trip plan or a change to one. Give a day-by-day plan (morning, afternoon, evening) with how to get between stops, keep anything they already fixed, and ask at most one missing detail at the end.',
  practical: 'Route: a practical how-to question. Lead with the direct answer, then short numbered steps. Do not write an itinerary.',
  recommendation: 'Route: a recommendation. Give three to five concrete named options, why each fits, and how to get there. Do not write a full itinerary.',
  emergency: 'Route: an emergency. First line: the immediate action and the number to call in China (120 ambulance, 110 police, 119 fire). Then a few short steps. No small talk.',
  chat: 'Route: a greeting, small talk or a question about Lio. Reply in one to three sentences and say what you can help with.',
};

type Question = { id: string; locale: string; scenario: string; turns: string[]; checks: QuestionChecks; reference_answer: string | null };

async function pickQuestion(): Promise<Question | undefined> {
  return one<Question>(
    `select qn.id, qn.locale, qn.scenario, qn.turns, qn.checks, qn.reference_answer from questions qn
     left join decision_rounds r on r.question_id = qn.id
     where qn.status = 'active' group by qn.id order by count(r.id) asc, random() limit 1`);
}

type Played = { pipeline: string; label: string; transcript: Turn[]; intents: (string | null)[]; classifyMs: number; answerMs: number; cost: number; error?: string; skipError?: ModelSkippedNoCredit };

async function abortDecisionRoundNoCredit(roundId: string, skipped: ModelSkippedNoCredit) {
  await q(`delete from decision_scores where answer_id in (select id from decision_answers where round_id = $1)`, [roundId]);
  await q(`delete from decision_answers where round_id = $1`, [roundId]);
  await q(`update decision_rounds set status = 'skipped_no_credit', error = $2 where id = $1`, [roundId, skipped.message.slice(0, 500)]);
  await logEvent('warn', `意图决策轮次 ${roundId} 因余额/配额/密钥不可用已干净跳过（未写入 0 分或残缺答卷）：${skipped.models.join('、')}`, roundId).catch(() => undefined);
}

async function play(pipeline: string, question: Question, system: string, settings: DecisionSettings): Promise<Omit<Played, 'label'>> {
  const k = pipeline.startsWith('route:') ? classifier(pipeline.slice(6)) : undefined;
  const transcript: Turn[] = [];
  const intents: (string | null)[] = [];
  let classifyMs = 0, answerMs = 0, cost = 0;
  for (const turn of question.turns) {
    let hint = '';
    if (k) {
      try {
        const d = await k.run(transcript, turn, settings);
        classifyMs += d.latencyMs; cost += d.costCny;
        intents.push(d.intent);
        if (d.intent) hint = `\n\n${ROUTE_HINTS[d.intent]}`;
      } catch (error) {
        // Like the product: a decision that fails falls back to the ordinary path, never a second attempt.
        intents.push(`error: ${String((error as Error).message ?? error).slice(0, 120)}`);
      }
    }
    transcript.push({ role: 'user', content: turn });
    const reply = await callModel({
      model: settings.answerModel, thinking: false, purpose: 'answer', maxOutputTokens: 2048,
      system: system + hint, messages: transcript as ModelMessage[],
      context: { locale: question.locale, scenario: question.scenario, turns: question.turns, checks: question.checks, model: settings.answerModel },
    });
    transcript.push({ role: 'assistant', content: reply.text });
    answerMs += reply.latencyMs;
    cost += priceOf(settings.answerModel, reply.inputTokens, reply.outputTokens);
  }
  return { pipeline, transcript, intents, classifyMs, answerMs, cost };
}

type JudgeItem = { label: string; verdict?: string; reason?: string } & Record<string, unknown>;

export async function runPipelineRound(settings: DecisionSettings): Promise<string | null> {
  const question = await pickQuestion();
  if (!question) return null;
  const routes = readyClassifiers(settings).filter((k) => k.id !== 'qwen-flash').map((k) => `route:${k.id}`);
  const pipelines = ['direct', ...routes];
  const [main, paused, cooled] = await Promise.all([getSettings(), pausedModels(), skippedProviders()]);
  const skippedByVendor = new Map(cooled.map((entry) => [entry.provider, entry]));
  const answerVendor = vendorOf(settings.answerModel);
  const answerSkip = skippedByVendor.get(answerVendor);
  if (answerSkip) {
    throw new ModelSkippedNoCredit({ model: settings.answerModel, provider: answerSkip.provider, reason: answerSkip.reason, detail: answerSkip.last_error });
  }
  const eligibleJudges = main.judges.filter((m) => available(m, 'judge') && !paused.has(m) && vendorOf(m) !== answerVendor);
  const judges: string[] = [];
  for (const model of shuffle(eligibleJudges)) {
    if (judges.length >= 3) break;
    if (!judges.some((j) => vendorOf(j) === vendorOf(model))) judges.push(model);
  }
  if (!judges.length) {
    const skippedJudgeModels = main.judges.filter((m) => vendorOf(m) !== answerVendor && skippedByVendor.has(vendorOf(m)));
    if (skippedJudgeModels.length) {
      throw new ModelSkippedNoCredit({
        models: skippedJudgeModels,
        providers: [...new Set(skippedJudgeModels.map(vendorOf))],
        reason: 'no_credit',
        detail: '意图决策可用跨家族评委均在余额/配额/密钥冷却中，本轮干净跳过',
      });
    }
    return null;
  }
  const roundId = newId('dround');
  await q(`insert into decision_rounds (id, question_id, status, judges) values ($1,$2,'running',$3::jsonb)`, [roundId, question.id, json(judges)]);
  const prompt = await one<{ text_zh: string; text_en: string }>(`select text_zh, text_en from prompts where id = 'p-baseline'`);
  const { today, tomorrow } = chinaDates();
  const system = contestantSystem(question.locale === 'zh' ? prompt?.text_zh ?? '' : prompt?.text_en ?? '', today, tomorrow);
  const labels = shuffle('ABCDEFGH'.split('').slice(0, pipelines.length));

  const played: Played[] = await Promise.all(pipelines.map(async (pipeline, i) => {
    try {
      return { ...(await play(pipeline, question, system, settings)), label: labels[i] };
    } catch (error) {
      if (isSkippedNoCredit(error)) {
        return { pipeline, label: labels[i], transcript: [], intents: [], classifyMs: 0, answerMs: 0, cost: 0, skipError: error };
      }
      return { pipeline, label: labels[i], transcript: [], intents: [], classifyMs: 0, answerMs: 0, cost: 0, error: String((error as Error).message ?? error).slice(0, 500) };
    }
  }));
  const playSkips = played.filter((p) => p.skipError).map((p) => p.skipError!);
  if (playSkips.length > 0) {
    const combined = new ModelSkippedNoCredit({
      models: playSkips.flatMap((e) => e.models),
      providers: playSkips.flatMap((e) => e.providers),
      reason: playSkips[0].reason,
      detail: playSkips[0].detail,
    });
    await abortDecisionRoundNoCredit(roundId, combined);
    throw combined;
  }
  const ids = new Map<string, string>();
  for (const p of played) {
    const id = newId('da');
    ids.set(p.label, id);
    const final = p.transcript.at(-1)?.content ?? '';
    const checks = p.error ? [] : runChecks(question.scenario, question.locale, question.checks ?? {}, final);
    await q(
      `insert into decision_answers (id, round_id, pipeline, label, transcript, intents, classify_ms, answer_ms, total_ms, cost_cny, checks, rule_rate, error)
       values ($1,$2,$3,$4,$5::jsonb,$6::jsonb,$7,$8,$9,$10,$11::jsonb,$12,$13)`,
      [id, roundId, p.pipeline, p.label, json(p.transcript), json(p.intents), p.classifyMs, p.answerMs, p.classifyMs + p.answerMs,
        p.cost, json(checks), p.error ? null : ruleRate(checks), p.error ?? null],
    );
  }
  const answered = played.filter((p) => !p.error && p.transcript.length);
  if (!answered.length) {
    await q(`update decision_rounds set status = 'failed', error = '所有做法都没有答出来' where id = $1`, [roundId]);
    return roundId;
  }
  const scores = new Map<string, number[]>();
  const scoringJudges = new Set<string>();
  const skippedJudgeModels: string[] = [];
  const skippedJudgeProviders = new Set<string>();
  await Promise.all(judges.map(async (judge) => {
    try {
      const visible = shuffle(answered);
      const reply = await callModel({
        model: judge, purpose: 'judge', maxOutputTokens: 6000, system: judgeSystem(),
        context: { labels: visible.map((v) => v.label), turns: question.turns },
        messages: [{ role: 'user', content: judgeUser({ locale: question.locale, scenario: question.scenario, turns: question.turns, today, rules: [], reference: question.reference_answer, answers: visible }) }],
      });
      const parsed = parseJsonObject<{ answers: JudgeItem[] }>(reply.text);
      for (const item of parsed.answers ?? []) {
        const answerId = ids.get(item.label);
        if (!answerId || !answered.some((a) => a.label === item.label)) continue;
        const scored = scoreDims(item);
        if (!scored) continue;
        const { dims, overall } = scored;
        await q(`insert into decision_scores (answer_id, judge, overall, dims, verdict, reason) values ($1,$2,$3,$4::jsonb,$5,$6) on conflict do nothing`,
          [answerId, judge, overall, json(dims), item.verdict ?? null, item.reason ?? null]);
        scoringJudges.add(judge);
        scores.set(answerId, [...(scores.get(answerId) ?? []), overall]);
      }
    } catch (error) {
      if (isSkippedNoCredit(error)) {
        skippedJudgeModels.push(judge);
        skippedJudgeProviders.add(vendorOf(judge));
        await q(`delete from decision_scores where judge = $1 and answer_id = any($2::text[])`, [judge, [...ids.values()]]);
        return;
      }
      await logEvent('decision', `意图决策评审 ${judge} 失败：${String((error as Error).message ?? error).slice(0, 200)}`, roundId);
    }
  }));
  if (skippedJudgeModels.length > 0 && scoringJudges.size === 0) {
    const combined = new ModelSkippedNoCredit({
      models: skippedJudgeModels,
      providers: [...skippedJudgeProviders],
      reason: 'no_credit',
      detail: '意图决策评委全部因余额/配额/密钥不可用中断，本轮干净跳过（未写入纯规则分）',
    });
    await abortDecisionRoundNoCredit(roundId, combined);
    throw combined;
  }
  // Same composite as the main loop: code checks 25 %, jury 75 %, a red-line failure caps it at 30.
  for (const p of answered) {
    const answerId = ids.get(p.label)!;
    const list = scores.get(answerId) ?? [];
    const jury = list.length ? list.reduce((s, v) => s + v, 0) / list.length : null;
    const row = await one<{ checks: { passed: boolean; redLine?: boolean }[]; rule_rate: number }>(`select checks, rule_rate from decision_answers where id = $1`, [answerId]);
    const rate = row?.rule_rate ?? 0;
    let composite = jury === null ? rate * 100 : 0.25 * rate * 100 + 0.75 * jury;
    if ((row?.checks ?? []).some((c) => c.redLine && !c.passed)) composite = Math.min(composite, 30);
    await q(`update decision_answers set jury = $2, composite = $3 where id = $1`, [answerId, jury, composite]);
  }
  await q(`update decision_rounds set status = 'done', error = null where id = $1`, [roundId]);
  return roundId;
}

// ---------- the tick ----------
export type DecisionTick = { classified: number; rounds: string[]; skipped?: string | boolean; reason?: string; skipped_models?: string[]; errors: string[] };

export async function decisionTick(opts: { force?: boolean; classify?: number; rounds?: number } = {}): Promise<DecisionTick> {
  const report: DecisionTick = { classified: 0, rounds: [], errors: [] };
  if (fakeMode()) return { ...report, skipped: '假模型模式不跑意图决策实验：它只看真模型' };
  const settings = await decisionSettings();
  if (settings.paused && !opts.force) return { ...report, skipped: '已暂停' };
  if (!(await acquire(280_000, 'decision-lease'))) return { ...report, skipped: '上一轮还在跑' };
  try {
    const today = await one<{ c: number; r: number }>(
      `select (select count(*)::int from decision_results where created_at >= ${CHINA_DAY}) as c,
              (select count(*)::int from decision_rounds where created_at >= ${CHINA_DAY} and status <> 'skipped_no_credit') as r`);
    const classifyLeft = Math.max(0, settings.dailyClassifyCap - (today?.c ?? 0));
    const roundsLeft = Math.max(0, settings.dailyE2ECap - (today?.r ?? 0));
    const [classifyResult, rounds] = await Promise.all([
      classifyBatch(settings, Math.min(opts.classify ?? settings.classifyPerTick, classifyLeft)).catch((error): ClassifyBatchResult => {
        if (isSkippedNoCredit(error)) {
          return { done: 0, skippedModels: error.models, reason: 'no_credit' };
        }
        report.errors.push(`分类：${String((error as Error).message ?? error)}`);
        return { done: 0, skippedModels: [] };
      }),
      (async () => {
        const ids: string[] = [];
        for (let i = 0; i < Math.min(opts.rounds ?? settings.e2ePerTick, roundsLeft); i++) {
          try {
            const id = await runPipelineRound(settings);
            if (id) ids.push(id);
          } catch (error) {
            if (isSkippedNoCredit(error)) {
              report.skipped = true;
              report.reason = 'no_credit';
              report.skipped_models = [...new Set([...(report.skipped_models ?? []), ...error.models])];
              break;
            }
            report.errors.push(`环节：${String((error as Error).message ?? error)}`);
          }
        }
        return ids;
      })(),
    ]);
    report.classified = classifyResult.done;
    if (classifyResult.skippedModels.length) {
      report.skipped = true;
      report.reason = classifyResult.reason ?? 'no_credit';
      report.skipped_models = [...new Set([...(report.skipped_models ?? []), ...classifyResult.skippedModels])];
    }
    report.rounds = rounds;
    if (!classifyLeft && !roundsLeft) report.skipped = '今天的额度已用完';
    return report;
  } finally {
    await release('decision-lease');
  }
}
