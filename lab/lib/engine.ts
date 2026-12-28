// The loop. One tick, within its time budget and the daily round limit: write new questions when the pool runs low,
// play rounds (the live Lio, its prompt variants and the harness experiments that target the question answer it;
// code checks run; every judge scores blind and each writes an improved answer), and every few rounds let a reflector
// propose one prompt-block edit, which then competes too.
import type { ModelMessage } from 'ai';
import { CONVERSATION_RUBRIC, formatStats, promptForbids, runConversationChecks, ruleRate, type QuestionChecks } from './checks';
import type { Depth } from './providers';
import { callLimit, LIVE_ID, PRODUCTION_DEPTH, PRODUCTION_MODEL, RUN_LIMIT_MS, SCENARIOS, TARGETED_MAX_TOKENS, TICK_BUDGET_MS, type Settings } from './config';
import { acquire, getSettings, invariants, json, logEvent, newId, one, q, release, saveSettings } from './db';
import { automaticSeats, dailyWindow, roundPlan, ScheduleChanged, startScheduledRound } from './daily-rounds';
import { requestHarnessReport, runTests } from './harness';
import { injectionApplies, injectionAppliesAtTurn, reflectionBlocks, reflectionEdit, type ReflectionVersion, withInjection, type Injection } from './harness-change';
import { harnessMap } from './harness-map';
import { isTargetedMaxRule } from './targeted-max.ts';
import { MAX_CALL_MS, RETRY_MAX_TOKENS, retryBudgetMs, retryReason, type TurnRetry } from './max-retry.ts';
import { benchmarkConclusion, matrixEvidence, readMatrix, saveMatrix, type Matrix } from './matrix';
import { QUESTION_EVIDENCE } from './question-evidence';
import { SUPPORTED_LOCALES } from './question-validate';
import { answerQuality } from './model-scorecard';
import { COMPARISON_MAX_ATTEMPTS, COMPARISON_REPEATS } from './paired-evidence';
import { ANSWER_EVIDENCE, diagnose, STALE_QUESTION, type AnswerEvidence } from './score-review';
import { nextParent, RSI_COMPARISONS, type RunComparison } from './rsi';
import { AUTHOR_MODELS, COMPARISON_MIN_JUDGES, comparisonJudges, FOCUS_SCREEN_JUDGES, JUDGE_MODELS } from './model-policy';
import { finishWork, publishWork } from './runtime-status';
import { available, callModel, callsToday, callWithFallback, chinaDates, detectBillingSkip, fakeMode, isSkippedNoCredit, ModelSkippedNoCredit, parseJsonObject, pausedModels, roundMode, skippedProviders, vendorOf } from './models';
import { contestantSystem, generatorSystem, generatorUser, judgeSystem, judgeUser, reflectorSystem, reflectorUser, scoreDims } from './prompts';

export type Question = {
  id: string; source: string; locale: string; scenario: string; turns: string[]; checks: QuestionChecks;
  reference_answer: string | null; priority: number; runs: number; comparison_report?: string;
  /** A 50-question series generation screened by fewer judges than the full comparison panel (JT 12-15). */
  focus_jury?: string[];
};
type Contestant = {
  id: string; label: string; model: string; thinking: boolean; prompt_id: string; grp: string; generation: number; protected: boolean;
  depth: Depth | null; trial: string | null; baseline: string | null; enabled: boolean;
  inject: Injection | null; // harness experiment: plays only on questions its trigger matches
};
type Prompt = { id: string; text_zh: string; text_en: string };

const LABELS = 'ABCDEFGHIJKLMNOP'.split('');

/** Up to judgesPerRound judges from distinct vendors, preserving pool priority order (OpenAI → Google → DashScope → Hunyuan). */
export function pickJudges(settings: Pick<Settings, 'judges' | 'judgesPerRound'>): string[] {
  const chosen: string[] = [];
  const candidates = settings.judges.filter((model) => available(model, 'judge'));
  for (const model of candidates) {
    if (chosen.length >= settings.judgesPerRound) break;
    if (!chosen.some((c) => vendorOf(c) === vendorOf(model))) chosen.push(model);
  }
  return chosen;
}

function shuffle<T>(items: T[]): T[] {
  const a = [...items];
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

async function activeRules(): Promise<string[]> {
  return (await q<{ text: string }>(`select text from rules where status = 'active' order by created_at`)).map((r) => r.text);
}

async function counter(key: string, add = 0): Promise<number> {
  const row = await one<{ value: number }>(
    `insert into settings (key, value) values ($1, to_jsonb($2::int)) on conflict (key)
     do update set value = to_jsonb((settings.value)::int + $2::int) returning (value)::int as value`,
    [key, add],
  );
  return row?.value ?? 0;
}

function orderedAuthorPool(list: string[]): string[] {
  const preferred = AUTHOR_MODELS.filter((m) => list.includes(m));
  return [...preferred, ...list.filter((m) => !preferred.includes(m))];
}

function skippedReport(base: TickReport, error: ModelSkippedNoCredit): TickReport {
  return {
    ...base,
    skipped: true,
    reason: 'no_credit',
    skipped_models: [...new Set([...(base.skipped_models ?? []), ...error.models])],
  };
}

export type TickReport = {
  rounds: string[];
  generated: number;
  evolved: string | null;
  skipped?: string | boolean;
  reason?: string;
  skipped_models?: string[];
  errors: string[];
  /** The 50-question generation whose plain-language report this step wrote. */
  digest?: string;
};

export async function tick(opts: { questionId?: string; matrixId?: string; force?: boolean; budgetMs?: number } = {}): Promise<TickReport> {
  const report: TickReport = { rounds: [], generated: 0, evolved: null, errors: [] };
  const budget = opts.budgetMs ?? TICK_BUDGET_MS;
  // The lease outlives the function limit, so a slow tick is never joined by the next cron call.
  if (!(await acquire(RUN_LIMIT_MS + 30_000))) return { ...report, skipped: '上一轮还在跑' };
  const started = Date.now();
  let working = false;
  try {
    const settings = await getSettings();
    if (settings.paused && (!opts.force || (!opts.questionId && !opts.matrixId))) return { ...report, skipped: '已暂停' };
    let roundsAllowed = 1;
    let day: string | undefined;
    if (!opts.questionId && !opts.matrixId) {
      const window = await dailyWindow();
      const plan = roundPlan(window, settings.dailyRounds);
      day = window.day;
      if (!plan.remaining || (!opts.force && !plan.due)) return { ...report, skipped: plan.message };
      if (!opts.force) roundsAllowed = plan.due;
    }
    working = true;
    await publishWork('preparing');
    // Cross-model comparisons only run when someone starts one by hand (the page is kept for the history).
    if (!opts.questionId && opts.matrixId) {
      const matrix = await readMatrix(opts.matrixId);
      if (matrix) {
        try {
          const outcome = await runMatrixRound(matrix, settings);
          if ('round' in outcome) report.rounds.push(outcome.round);
          else report.skipped = outcome.message;
          return report;
        } catch (error) {
          if (isSkippedNoCredit(error)) {
            await logEvent('warn', `对照实验因余额/配额/密钥不可用已干净跳过：${error.models.join('、')}`).catch(() => undefined);
            return skippedReport(report, error);
          }
          throw error;
        }
      }
      return { ...report, skipped: '找不到对照实验' };
    }
    const roundsSoFar = await counter('rounds');
    await runTests(settings).catch((error) => report.errors.push(`harness 实测准备失败：${String((error as Error).message ?? error)}`));
    let first = true;
    // Start another round only while at least half the budget is left; a round takes up to a minute or two.
    while (first || (report.rounds.length < roundsAllowed && Date.now() - started < budget / 2)) {
      let roundsLeft: number | undefined;
      if (day) {
        const current = await dailyWindow();
        const plan = roundPlan(current, settings.dailyRounds);
        if (current.day !== day || !plan.remaining) break;
        if (!opts.force) roundsLeft = plan.remaining;
      }
      let question = await pickQuestion(first ? opts.questionId : undefined);
      if (roundsLeft && question) {
        const remaining = callLimit(PRODUCTION_MODEL, settings) - ((await callsToday()).get(PRODUCTION_MODEL) ?? 0);
        if (question.turns.length > remaining) {
          question = await one<Question>(
            `${QUESTION_EVIDENCE} select * from mode_questions where status = 'active' and jsonb_array_length(turns) <= $2
             order by (priority > 0 and runs = 0) desc, runs, created_at, id limit 1`, [roundMode(), remaining]);
          if (!question) {
            report.skipped = 'DeepSeek 今日剩余调用不足以完成任何可用题目';
            break;
          }
        }
      }
      if (!question) break;
      try {
        report.rounds.push(await runRound(question, settings, day, roundsLeft));
      } catch (error) {
        if (error instanceof ScheduleChanged) {
          report.skipped = error.message;
          break;
        }
        if (isSkippedNoCredit(error)) {
          await logEvent('warn', `本轮因余额/配额/密钥不可用已干净跳过：${error.models.join('、')}`).catch(() => undefined);
          return skippedReport(report, error);
        }
        report.errors.push(`第 ${report.rounds.length + 1} 轮失败：${String((error as Error).message ?? error)}`);
        break;
      }
      const n = await counter('rounds', 1);
      if (day) {
        const current = await getSettings();
        if (current.paused || current.dailyRounds !== settings.dailyRounds) break;
      }
      if (first && day && settings.generatedPoolTarget > 0) {
        const pool = await one<{ n: number }>(`select count(*)::int as n from questions where source = 'generated' and status = 'active'`);
        if ((pool?.n ?? 0) < settings.generatedPoolTarget / 4 || (roundsSoFar > 0 && roundsSoFar % settings.generateEvery === 0)) {
          try {
            report.generated = await generateQuestions(settings, 5, true);
          } catch (error) {
            if (isSkippedNoCredit(error)) {
              report.skipped_models = [...new Set([...(report.skipped_models ?? []), ...error.models])];
              await logEvent('warn', `出题因余额/配额/密钥不可用已跳过：${error.models.join('、')}`).catch(() => undefined);
            } else {
              report.errors.push(`出题失败：${String((error as Error).message ?? error)}`);
            }
          }
        }
      }
      first = false;
      // Stop harness tests that reached their round count, and start queued ones, between rounds.
      await runTests(settings).catch((error) => report.errors.push(`harness 实测记账失败：${String((error as Error).message ?? error)}`));
      if (n % settings.evolveEvery === 0) {
        try {
          report.evolved = await evolve(settings);
        } catch (error) {
          if (isSkippedNoCredit(error)) {
            report.skipped_models = [...new Set([...(report.skipped_models ?? []), ...error.models])];
            await logEvent('warn', `进化因余额/配额/密钥不可用已跳过：${error.models.join('、')}`).catch(() => undefined);
          } else {
            report.errors.push(`进化失败：${String((error as Error).message ?? error)}`);
          }
        }
      }
      if (opts.questionId) break;
    }
  } finally {
    try {
      if (working) await finishWork(started);
    } finally {
      await release();
    }
    // In finally, so a tick that stopped after harness work still records its errors.
    if (report.errors.length) await logEvent('error', report.errors.join('；'));
  }
  return report;
}

// ---------- questions ----------
/** Share of automatic picks that go to questions the current model has not answered yet (see MODEL_EPOCH). */
export const REFRESH_SHARE = 0.6;
export async function pickQuestion(id?: string): Promise<Question | undefined> {
  const mode = roundMode();
  if (id) return one<Question>(`${QUESTION_EVIDENCE} select * from mode_questions where id = $2`, [mode, id]);
  // JT's own questions that have not been answered yet always go first.
  const mine = await one<Question>(`${QUESTION_EVIDENCE} select * from mode_questions where status = 'active' and priority > 0 and runs = 0 order by created_at limit 1`, [mode]);
  if (mine) return mine;
  const roll = Math.random();
  if (roll < 0.4) {
    const comparison = await one<Question>(
      `${QUESTION_EVIDENCE} select q.*, i.report_id as comparison_report
       from harness_items i cross join lateral jsonb_array_elements_text(i.details->'question_ids') selected(id)
       join mode_questions q on q.id = selected.id and q.status = 'active'
       where i.test_status = 'running'
         and coalesce((i.test_result->'by_question'->q.id->>'n')::int, 0) < $2
         and coalesce((i.test_result->'by_question'->q.id->>'attempts')::int, 0) < $3
       order by coalesce((i.test_result->'by_question'->q.id->>'attempts')::int, 0), i.created_at, q.id limit 1`,
      [mode, COMPARISON_REPEATS, COMPARISON_MAX_ATTEMPTS],
    );
    if (comparison) return comparison;
    // Open-ended injections only play on questions their trigger matches.
    const injected = await injectionQuestion();
    if (injected) return injected;
  }
  // JT 2026-12-15: after DeepSeek moved deepseek-flash to a new snapshot, the rounds that are not harness comparisons
  // re-answer the bank first so every question gets a score from the new model. Afterwards the usual mix resumes.
  if (mode === 'real' && roll >= 1 - REFRESH_SHARE) {
    const stale = await one<Question>(STALE_QUESTION, [mode]);
    if (stale) return stale;
  }
  if (roll < 0.3) {
    const targeted = await one<Question>(
      `${QUESTION_EVIDENCE} select q.* from harness_items i join mode_questions q on q.id = i.details->>'question_id'
       where i.test_status = 'running' and q.status = 'active'
       order by coalesce((i.test_result->>'n')::int, 0), i.created_at limit 1`, [mode]);
    if (targeted) return targeted;
  }
  if (roll < 0.5) {
    const multiTurn = await one<Question>(
      `${QUESTION_EVIDENCE} select * from mode_questions where status = 'active' and jsonb_array_length(turns) > 1 order by runs asc, random() limit 1`, [mode]);
    if (multiTurn) return multiTurn;
  }
  if (roll < 0.7) {
    // The weakest questions for the production baseline get replayed so changes show up where they matter.
    // Until something has been played (a fresh database) there is nothing to replay: fall through to the least played.
    const weak = await one<Question>(`${QUESTION_EVIDENCE} select * from mode_questions where status = 'active' and avg_score is not null order by avg_score asc, random() limit 1`, [mode]);
    if (weak) return weak;
  }
  if (roll < 0.8) return one<Question>(`${QUESTION_EVIDENCE} select * from mode_questions where status = 'active' and priority > 0 order by random() limit 1`, [mode])
    .then((x) => x ?? one<Question>(`${QUESTION_EVIDENCE} select * from mode_questions where status = 'active' order by runs asc, random() limit 1`, [mode]));
  return one<Question>(`${QUESTION_EVIDENCE} select * from mode_questions where status = 'active' order by runs asc, random() limit 1`, [mode]);
}

/** A question for the running injection experiment that has the fewest paired rounds, one it has not answered yet if
 * possible. An experiment whose trigger matches nothing in the question bank gets a note saying so. */
async function injectionQuestion(): Promise<Question | undefined> {
  const mode = roundMode();
  const running = await q<{ id: string; item: string; inject: Injection }>(
    `select c.id, i.id as item, c.inject from contestants c join harness_items i on i.id = c.harness_item
     where c.enabled and c.inject is not null and i.test_status = 'running' and i.details->'question_ids' is null
     order by coalesce((i.test_result->>'n')::int, 0), i.created_at`);
  for (const r of running) {
    const scenarios = r.inject.when?.scenarios?.length ? r.inject.when.scenarios : null;
    const pool = (await q<Question>(
      `${QUESTION_EVIDENCE} select * from mode_questions where status = 'active' and ($2::text[] is null or scenario = any($2::text[]))`, [mode, scenarios]))
      .filter((question) => injectionApplies(r.inject.when, question));
    if (!pool.length) {
      await q(`update harness_items set test_note = '题库里没有命中这个条件的题：加几道题或放宽条件' where id = $1 and test_note is null`, [r.item]);
      continue;
    }
    const answered = new Set((await q<{ question_id: string }>(
      `select distinct r.question_id from answers a join rounds r on r.id = a.round_id where a.contestant_id = $1 and r.data_mode = $2`, [r.id, mode]))
      .map((row) => row.question_id));
    const fresh = pool.filter((question) => !answered.has(question.id));
    const choices = (fresh.length ? fresh : pool).sort((a, b) => a.runs - b.runs);
    const fewest = choices.filter((question) => question.runs === choices[0].runs);
    return fewest[Math.floor(Math.random() * fewest.length)];
  }
  return undefined;
}

export async function generateQuestions(settings: Settings, count: number, trackWork = false): Promise<number> {
  const candidates = orderedAuthorPool(settings.generators);
  const weak = (await q<{ scenario: string; locale: string }>(
    `${QUESTION_EVIDENCE} select scenario, locale from mode_questions where avg_score is not null group by scenario, locale order by avg(avg_score) asc limit 3`, [roundMode()],
  )).map((r) => `${r.scenario}/${r.locale}`);
  const coverage = (await q<{ scenario: string; locale: string; n: number }>(
    `select scenario, locale, count(*)::int as n from questions where status = 'active' group by scenario, locale order by scenario, locale`,
  )).map((r) => `${r.scenario}/${r.locale} ${r.n}`).join('，');
  const examples = (await q<{ turns: string[] }>(`select turns from questions where status = 'active' order by random() limit 12`)).map((r) => r.turns.join(' → '));
  // Running injection experiments need questions their trigger matches: ask for some.
  const injections = (await q<{ inject: Injection }>(
    `select c.inject from contestants c join harness_items i on i.id = c.harness_item
     where c.enabled and c.inject is not null and i.test_status = 'running' and i.details->'question_ids' is null`)).map((r) =>
    [r.inject.when?.scenarios?.join('/'), r.inject.when?.keywords?.length ? `含“${r.inject.when.keywords.join('”或“')}”` : ''].filter(Boolean).join('，'));
  if (injections.length) weak.unshift(...injections.map((w) => `正在实测的注入题型（多出几道命中的题）：${w}`));
  if (trackWork) await publishWork('writing', candidates.slice(0, 1));
  const { model, result: reply } = await callWithFallback(
    candidates,
    (candidate) => ({
      model: candidate, purpose: 'generate', context: { count },
      system: generatorSystem(),
      messages: [{ role: 'user', content: generatorUser({ count, weak, coverage, examples }) }],
    }),
    'author',
  );
  const parsed = parseJsonObject<{ questions: { locale: string; scenario: string; turns: string[]; key_points?: string[][]; why?: string }[] }>(reply.text);
  let added = 0;
  for (const item of Array.isArray(parsed.questions) ? parsed.questions.slice(0, count) : []) {
    if (!item || !(SUPPORTED_LOCALES as readonly string[]).includes(item.locale) || !Object.hasOwn(SCENARIOS, item.scenario)
      || !Array.isArray(item.turns) || item.turns.length < 1 || item.turns.length > 3
      || item.turns.some((turn) => typeof turn !== 'string' || !turn.trim() || turn.length > 600)
      || (item.scenario === 'followup' && item.turns.length < 2)) continue;
    item.turns = item.turns.map((turn) => turn.trim());
    const exists = await one(`select id from questions where turns = $1::jsonb`, [json(item.turns)]);
    if (exists) continue;
    const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const require = (Array.isArray(item.key_points) ? item.key_points : []).filter((g) => Array.isArray(g) && g.length).map((g) => g.map((w) => escape(String(w))));
    await q(
      `insert into questions (id, source, author, locale, scenario, turns, checks, why) values ($1,'generated',$2,$3,$4,$5::jsonb,$6::jsonb,$7)`,
      [newId('q'), model, item.locale, item.scenario, json(item.turns), json(require.length ? { require } : {}), item.why ?? null],
    );
    added++;
  }
  await logEvent('generate', `${model} 出了 ${added} 道新题`);
  return added;
}

// ---------- one round ----------
async function playOne(contestant: Contestant, prompt: Prompt, question: Question, { today, tomorrow } = chinaDates()) {
  const baseSystem = contestantSystem(question.locale === 'zh' ? prompt.text_zh : prompt.text_en, today, tomorrow);
  const transcript: { role: 'user' | 'assistant'; content: string }[] = [];
  let latency = 0, inTok = 0, outTok = 0, reasoning = 0, cached = 0;
  const firsts: number[] = [];
  // One entry per traveler turn: that turn's time (a max call plus its low retry, if any), depth, whether it ran under
  // the product's targeted-max cap, whether the cap cut it, and the retry. Lets a report count turns over G2C's limits.
  const calls: { ms: number; depth: string | null; targeted: boolean; cut: boolean; injected: boolean; triggered: boolean;
    retry?: TurnRetry; served?: string | null; fingerprint?: string | null; started_at?: string; finished_at?: string }[] = [];
  for (let i = 0; i < question.turns.length; i++) {
    transcript.push({ role: 'user', content: question.turns[i] });
    // Under a per-turn rule only the turns it hits run at the experiment's depth; the rest stay at the live depth.
    const inject = contestant.inject;
    const applies = !!inject && injectionAppliesAtTurn(inject.when, question, i);
    const targeted = applies && isTargetedMaxRule(inject?.when?.rule);
    const injectedText = applies ? inject?.text : null;
    const system = withInjection(baseSystem, injectedText);
    const depth = inject?.depth && !applies ? PRODUCTION_DEPTH : contestant.depth;
    // A targeted turn at max gets G2C's 90 s limit and empty-reply retry. Depth 'high' is reasoning_effort max only on
    // DeepSeek (the product's model); other vendors map it differently, so they keep the old path.
    const maxCall = targeted && depth === 'high' && vendorOf(contestant.model) === 'deepseek';
    const request = {
      model: contestant.model, thinking: contestant.thinking, purpose: 'answer' as const, maxOutputTokens: 2048,
      system, messages: transcript as ModelMessage[],
      context: { ...question, turnIndex: i, model: contestant.model },
    };
    const started = Date.now();
    const first = await callModel({
      ...request, depth,
      ...(targeted ? { maxTotalTokens: TARGETED_MAX_TOKENS } : {}),
      ...(maxCall ? { timeoutMs: MAX_CALL_MS, allowEmpty: true } : {}),
    });
    let reply = first, retry: TurnRetry | undefined;
    const reason = maxCall ? retryReason(first) : null;
    if (reason) {
      const fail = (why: string) => new Error(`第 ${i + 1} 条命中轮 max 回答为空（finish: ${first.finishReason}），${why}`);
      const budget = retryBudgetMs(Date.now() - started);
      if (budget === null) throw fail('剩余不到 15 秒，未重答');
      const retryStarted = Date.now();
      try {
        reply = await callModel({ ...request, depth: PRODUCTION_DEPTH, maxTotalTokens: RETRY_MAX_TOKENS, timeoutMs: budget, allowEmpty: true });
      } catch (error) {
        throw fail(`low 重答失败：${error instanceof Error ? error.message : String(error)}`);
      }
      // The product rejects any reply that does not end in stop (provider.py), so a cut low retry is no answer either.
      if (!reply.text.trim() || reply.finishReason === 'length') {
        throw fail(`low 重答仍未答出（finish: ${reply.finishReason}，${reply.text.trim() ? '正文被截断' : '正文为空'}）`);
      }
      retry = { reason, ms: Date.now() - retryStarted };
      inTok += first.inputTokens; outTok += first.outputTokens; reasoning += first.reasoningTokens; cached += first.cachedTokens;
    } else if (maxCall && !first.text.trim()) {
      throw new Error(`第 ${i + 1} 条命中轮 max 返回空正文（finish: ${first.finishReason}），不在重答条件内`);
    }
    // Under the product's cap a cut reply is what the traveler would get, so it is judged as it is; elsewhere it is a Lab fault.
    if (reply.finishReason === 'length' && !targeted) throw new Error(`第 ${i + 1} 条回答达到输出上限，正文被截断`);
    const turnMs = retry ? Date.now() - started : reply.latencyMs;
    calls.push({ ms: turnMs, depth: depth ?? null, targeted, injected: !!injectedText, triggered: applies,
      cut: !retry && reply.finishReason === 'length', ...(retry ? { retry } : {}), served: reply.servedModel ?? null, fingerprint: reply.fingerprint ?? null,
      // When this turn's reply was asked for and when it was finished (JT 12-15: record each answer's generation time).
      started_at: new Date(started).toISOString(), finished_at: new Date().toISOString() });
    transcript.push({ role: 'assistant', content: reply.text });
    latency += turnMs; inTok += reply.inputTokens; outTok += reply.outputTokens;
    reasoning += reply.reasoningTokens; cached += reply.cachedTokens;
    // After a retry the traveler's first character comes at (time before the retry) + the retry's own first token.
    if (reply.firstTokenMs !== null) firsts.push(retry ? turnMs - retry.ms + reply.firstTokenMs : reply.firstTokenMs);
  }
  // latency is the whole conversation; per turn is what one reply takes, comparable across one- and multi-turn questions.
  const turns = question.turns.length;
  const firstToken = firsts.length ? Math.round(firsts.reduce((a, b) => a + b, 0) / firsts.length) : null;
  return { transcript, calls, latency, inTok, outTok, reasoning, cached, turns, turnMs: Math.round(latency / Math.max(1, turns)), firstToken };
}

type JudgeAnswer = { label: string; verdict?: string; reason?: string; quote?: string; fact_issue?: string } & Record<string, unknown>;

export async function runRound(question: Question, settings: Settings, day?: string, roundsLeft?: number): Promise<string> {
  // The production group plays every round: the live Lio, its prompt variants, and the harness experiments whose
  // target question or injection trigger matches this question. A model without a key, at its daily call limit, or
  // paused after repeated failures sits out instead of taking a seat only to fail.
  const [used, paused, cooled] = await Promise.all([callsToday(), pausedModels(), skippedProviders()]);
  const skippedByVendor = new Map(cooled.map((entry) => [entry.provider, entry]));
  const underLimit = (model: string) => (used.get(model) ?? 0) < callLimit(model, settings);
  const playable = (model: string) => available(model) && underLimit(model) && !paused.has(model);

  const liveSkip = skippedByVendor.get(vendorOf(PRODUCTION_MODEL));
  if (liveSkip) {
    throw new ModelSkippedNoCredit({ model: PRODUCTION_MODEL, provider: liveSkip.provider, reason: liveSkip.reason, detail: liveSkip.last_error });
  }

  const eligiblePrimary = JUDGE_MODELS.filter((m) => available(m, 'judge') && underLimit(m) && !paused.has(m));
  // Controlled rounds are isolated: one baseline, the chosen variants, the comparison jury and every other judge free.
  // A screened 50-question generation (JT 12-15) is judged by the first healthy funded model in FOCUS_SCREEN_JUDGES.
  const eligibleScreen = FOCUS_SCREEN_JUDGES.filter((m) => available(m, 'judge') && underLimit(m) && !paused.has(m));
  const screened = question.comparison_report && question.focus_jury
    ? (question.focus_jury.every((m) => eligibleScreen.includes(m) || eligiblePrimary.includes(m))
      ? [...question.focus_jury]
      : eligibleScreen.slice(0, Math.max(1, question.focus_jury.length)))
    : null;
  if (screened && !screened.length) {
    throw new ModelSkippedNoCredit({
      models: [...FOCUS_SCREEN_JUDGES],
      reason: 'no_credit',
      detail: '50 题初筛裁判池内无有余额且可用的模型',
    });
  }
  const fullPanel = screened ? [...screened] : comparisonJudges(eligiblePrimary);
  const comparisonJury = question.comparison_report ? fullPanel : null;
  const comparison = comparisonJury ? question.comparison_report : null;
  let contestants = (await q<Contestant>(
    `select c.* from contestants c left join harness_items i on i.id = c.harness_item
     where c.enabled and c.grp = 'prod'
       and case when $2::text is not null then c.id = $3 or (i.report_id = $2 and i.test_status = 'running')
         else i.details->'question_ids' is null and (i.details->>'question_id' is null or i.details->>'question_id' = $1) end
     order by c.created_at`, [question.id, comparison, LIVE_ID],
  )).filter((c) => playable(c.model) && (fullPanel || c.id === LIVE_ID) && (comparison || !c.inject || injectionApplies(c.inject.when, question))).slice(0, LABELS.length);
  if (!contestants.some(candidate => candidate.id === LIVE_ID)) {
    throw new Error('没有能上场的现役选手（检查 DeepSeek 密钥、余额和每日上限）');
  }
  if (roundsLeft !== undefined && !comparison) {
    const callsLeft = callLimit(PRODUCTION_MODEL, settings) - (used.get(PRODUCTION_MODEL) ?? 0);
    const seats = automaticSeats(callsLeft, roundsLeft, question.turns.length);
    if (!seats) throw new Error('DeepSeek 今日剩余调用不足以完成此题所有轮次');
    if (contestants.length > seats) {
      const baseline = contestants.filter(candidate => candidate.id === LIVE_ID);
      const variants = shuffle(contestants.filter(candidate => candidate.id !== LIVE_ID));
      contestants = [...baseline, ...variants].slice(0, seats);
    }
  }
  const judgePool = screened ? eligibleScreen : eligiblePrimary;
  const minJudges = screened ? screened.length : Math.min(Math.max(settings.judgesPerRound, COMPARISON_MIN_JUDGES), COMPARISON_MIN_JUDGES);
  const judges = comparisonJury ?? pickJudges({ judges: judgePool, judgesPerRound: Math.max(settings.judgesPerRound, COMPARISON_MIN_JUDGES) });
  if (judges.length < minJudges) {
    const missingModels = (screened ? FOCUS_SCREEN_JUDGES : JUDGE_MODELS).filter((m) => !judges.includes(m));
    const hasBillingSkip = missingModels.some((m) => skippedByVendor.has(vendorOf(m)));
    if (hasBillingSkip || !judges.length) {
      throw new ModelSkippedNoCredit({
        models: missingModels.length ? missingModels : [...JUDGE_MODELS],
        reason: 'no_credit',
        detail: `可用跨家族裁判不足 ${minJudges} 家（当前 ${judges.length} 家），本轮干净跳过`,
      });
    }
    throw new Error(`可用跨家族裁判不足 ${minJudges} 家（当前 ${judges.length} 家）`);
  }
  return playEvaluationRound(question, settings, contestants, judges, newId('r'), undefined, day, { judgePool, minJudges });
}

async function runMatrixRound(plan: Matrix, settings: Settings): Promise<{ round: string } | { message: string }> {
  if (plan.state === 'done') return { message: '对照实验已完成' };
  if (plan.state === 'running') {
    const last = plan.rounds.at(-1);
    const recovered = last ? await one<{ status: string }>(`select status from rounds where id = $1`, [last]) : undefined;
    if (recovered?.status === 'matrix_done' || recovered?.status === 'matrix_failed') {
      plan = { ...plan, state: plan.rounds.length >= plan.repeats ? 'done' : 'queued' };
      await saveMatrix(plan);
      return { round: last! };
    }
    if (recovered?.status === 'skipped_no_credit') {
      const message = '上一轮因余额/配额/密钥不可用已跳过，已回退等待重跑。';
      await saveMatrix({
        ...plan,
        rounds: plan.rounds.slice(0, -1),
        state: plan.suite ? 'queued' : 'blocked',
        message,
      });
      return { message };
    }
    const message = '上一轮已提交但没有完成回执，保留记录。请新建实验复测。';
    await saveMatrix({ ...plan, state: 'unknown', message });
    return { message };
  }
  if (plan.rounds.length >= plan.repeats) return { message: '没有剩余轮次' };
  if (plan.state === 'unknown') return { message: plan.message ?? '该实验需要复核' };
  if (plan.fake !== fakeMode()) return { message: '该矩阵的模型模式与当前环境不同，请切回原模式继续。' };

  const question = plan.suite?.questions[plan.rounds.length] ?? plan.question;
  const [contestants, used, paused] = await Promise.all([
    q<Contestant>(`select * from contestants where id = any($1::text[]) order by id`,
      [plan.cells.map((cell) => cell.id)]),
    callsToday(),
    pausedModels(),
  ]);
  const requested = new Map<string, number>();
  for (const cell of plan.cells) requested.set(cell.model, (requested.get(cell.model) ?? 0) + question.turns.length);
  const judges = plan.jury.filter((model) => available(model, 'judge') && !paused.has(model)
    && (used.get(model) ?? 0) < callLimit(model, settings));
  const unavailable = [...requested.entries()].map(([model, required]) => {
    const remaining = Math.max(0, callLimit(model, settings) - (used.get(model) ?? 0));
    if (!available(model)) return `${model} 未通过 Lab 角色或凭据校验`;
    if (paused.has(model)) return `${model} 连续调用失败，Lab 暂停调用`;
    if (remaining < required) return `${model} Lab 今日调用上限仅余 ${remaining} 次，本轮需 ${required} 次`;
    return null;
  }).find((reason) => reason !== null);
  if (unavailable || judges.length < 3 || contestants.length !== plan.cells.length || contestants.length > LABELS.length) {
    const message = unavailable ?? (judges.length < 3 ? '可用裁判不足三家' : '实验选手配置不完整');
    await saveMatrix({ ...plan, state: plan.suite ? 'queued' : 'blocked', message });
    if (plan.suite && !fakeMode()) console.info('[lab-benchmark]', JSON.stringify({
      id: plan.id, suite: plan.suite.kind, status: 'waiting', completed: plan.rounds.length, required: plan.repeats, reason: message,
    }));
    return { message };
  }
  const round = newId('r');
  const running: Matrix = { ...plan, rounds: [...plan.rounds, round], state: 'running', message: null };
  await saveMatrix(running);
  try {
    await playEvaluationRound(question, settings, contestants, judges, round, plan);
  } catch (error) {
    if (isSkippedNoCredit(error)) {
      await saveMatrix({
        ...plan,
        state: plan.suite ? 'queued' : 'blocked',
        message: error.message.slice(0, 300),
      });
      throw error;
    }
    const state = await one<{ status: string }>(`select status from rounds where id = $1`, [round]);
    if (state?.status !== 'matrix_failed') throw error;
  }
  const complete = running.rounds.length >= running.repeats;
  const saved: Matrix = { ...running, state: complete ? 'done' : 'queued' };
  await saveMatrix(saved);
  if (plan.suite && !fakeMode()) {
    console.info('[lab-benchmark]', JSON.stringify({
      id: plan.id, suite: plan.suite.kind, status: saved.state, completed: saved.rounds.length, required: saved.repeats, roundId: round,
    }));
    if (complete) {
      const evidence = await matrixEvidence(saved);
      const decision = benchmarkConclusion(saved, evidence);
      console.info('[lab-benchmark-final]', JSON.stringify({
        id: plan.id, suite: plan.suite.kind, sourceCommit: plan.sourceCommit, settled: decision?.settled,
        winner: decision?.winner ? { model: decision.winner.cell.model, depth: decision.winner.cell.depth, variant: decision.winner.cell.variant,
          score: decision.winner.score, accuracy: decision.winner.accuracy, errorRate: decision.winner.errorRate } : null,
        covered: decision?.rows.map((row) => ({ model: row.cell.model, depth: row.cell.depth, paired: row.paired, disqualified: row.disqualified })),
      }));
    }
  }
  if (complete && plan.suite?.kind === 'system_prompt') await requestHarnessReport();
  return { round };
}

async function abortRoundNoCredit(roundId: string, skipped: ModelSkippedNoCredit, isMatrix = false) {
  await q(`delete from answer_scores where answer_id in (select id from answers where round_id = $1)`, [roundId]);
  await q(`delete from judgments where round_id = $1`, [roundId]);
  await q(`delete from answers where round_id = $1`, [roundId]);
  await q(`update rounds set status = 'skipped_no_credit', error = $2 where id = $1`, [roundId, skipped.message.slice(0, 500)]);
  await logEvent('warn', `${isMatrix ? '对照轮' : '本轮'} ${roundId} 因余额/配额/密钥不可用已干净跳过（未写入 0 分或残缺结果）：${skipped.models.join('、')}`, roundId).catch(() => undefined);
}

async function playEvaluationRound(
  question: Question, settings: Settings, contestants: Contestant[], judges: string[], roundId: string, matrix?: Matrix, day?: string,
  juryOpts?: { judgePool?: readonly string[]; minJudges?: number },
) {
  if (day) await startScheduledRound(roundId, question.id, roundMode(), day, settings.dailyRounds);
  else await q(`insert into rounds (id, question_id, status, data_mode) values ($1, $2, $3, $4)`,
    [roundId, question.id, matrix ? 'matrix_running' : 'running', roundMode()]);
  await publishWork('answering', contestants.map((contestant) => contestant.model), roundId);
  const labels = shuffle(LABELS.slice(0, contestants.length));
  const prompts = new Map((await q<Prompt>(`select id, text_zh, text_en from prompts where id = any($1::text[])`,
    [contestants.map((contestant) => contestant.prompt_id)])).map((prompt) => [prompt.id, prompt]));

  const played = await Promise.all(contestants.map(async (c, i) => {
    const answerId = newId('a');
    try {
      const prompt = prompts.get(c.prompt_id);
      if (!prompt) throw new Error(`缺少提示词 ${c.prompt_id}`);
      const r = await playOne(c, prompt, question, matrix);
      const finalText = r.transcript[r.transcript.length - 1].content;
      const checks = runConversationChecks(question.scenario, question.locale, question.checks ?? {},
        r.transcript.filter((message) => message.role === 'assistant').map((message) => message.content),
        promptForbids(question.locale === 'zh' ? prompt.text_zh : prompt.text_en));
      await q(
        `insert into answers (id, round_id, contestant_id, prompt_id, blind_label, transcript, final_text, latency_ms, input_tokens, output_tokens, rule_checks, rule_rate, format_stats,
           turns, turn_ms, first_token_ms, reasoning_tokens, cached_tokens, turn_calls)
         values ($1,$2,$3,$4,$5,$6::jsonb,$7,$8,$9,$10,$11::jsonb,$12,$13::jsonb,$14,$15,$16,$17,$18,$19::jsonb)`,
        [answerId, roundId, c.id, c.prompt_id, labels[i], json(r.transcript), finalText, r.latency, r.inTok, r.outTok, json(checks), ruleRate(checks), json({ ...formatStats(finalText, question.locale), rubric: CONVERSATION_RUBRIC }),
          r.turns, r.turnMs, r.firstToken, r.reasoning, r.cached, json(r.calls)],
      );
      return { id: answerId, contestant: c, label: labels[i], transcript: r.transcript, checks, ok: true, skipError: null as ModelSkippedNoCredit | null };
    } catch (error) {
      const billing = isSkippedNoCredit(error)
        ? error
        : detectBillingSkip(String((error as Error).message ?? error));
      if (billing) {
        const skipError = isSkippedNoCredit(error)
          ? error
          : new ModelSkippedNoCredit({ model: c.model, provider: vendorOf(c.model), reason: billing.reason, detail: String((error as Error).message ?? error) });
        // Never insert a dirty 0-score / error answer row for a no-credit skip.
        return { id: answerId, contestant: c, label: labels[i], transcript: [], checks: [], ok: false, skipError };
      }
      await q(
        `insert into answers (id, round_id, contestant_id, prompt_id, blind_label, transcript, error) values ($1,$2,$3,$4,$5,'[]'::jsonb,$6)`,
        [answerId, roundId, c.id, c.prompt_id, labels[i], String((error as Error).message ?? error).slice(0, 500)],
      );
      return { id: answerId, contestant: c, label: labels[i], transcript: [], checks: [], ok: false, skipError: null as ModelSkippedNoCredit | null };
    }
  }));

  const liveSkip = played.find((p) => p.contestant.id === LIVE_ID && p.skipError)?.skipError;
  const anySkip = played.filter((p) => p.skipError).map((p) => p.skipError!);
  const answered = played.filter((p) => p.ok);
  if (liveSkip || (!answered.length && anySkip.length)) {
    const combined = new ModelSkippedNoCredit({
      models: anySkip.flatMap((e) => e.models),
      providers: anySkip.flatMap((e) => e.providers),
      reason: (liveSkip ?? anySkip[0]).reason,
      detail: (liveSkip ?? anySkip[0]).detail,
    });
    await abortRoundNoCredit(roundId, combined, !!matrix);
    throw combined;
  }
  if (!answered.length) {
    await q(`update rounds set status = $2, error = '所有选手都没有答出来' where id = $1`,
      [roundId, matrix ? 'matrix_failed' : 'failed']);
    throw new Error('所有选手都没有答出来');
  }

  // Jury: each judge sees every answer not written by its own vendor, blind and in shuffled order.
  // If a judge skips due to no credit / quota / invalid key, seamlessly promote the next unused cross-vendor judge.
  const judgePool = [...new Set([...judges, ...(juryOpts?.judgePool ?? [])])];
  const minJudges = juryOpts?.minJudges ?? (matrix ? 3 : judges.length);
  await publishWork('judging', judges, roundId);
  const rules = matrix?.rules ?? await activeRules();
  const { today } = matrix ?? chinaDates();
  const perAnswer = new Map<string, { overall: number; dims: Record<string, number> }[]>();
  const pendingWins: { id: string; wins: number; losses: number }[] = [];
  const scoringJudges = new Set<string>();
  const attemptedJudges = new Set<string>();
  const activeVendors = new Set<string>(judges.map(vendorOf));
  const skippedJudgeModels: string[] = [];
  const skippedJudgeProviders = new Set<string>();

  const nextReplacementJudge = (): string | null => {
    for (const candidate of judgePool) {
      const vendor = vendorOf(candidate);
      if (attemptedJudges.has(candidate)) continue;
      if (skippedJudgeProviders.has(vendor)) continue;
      if (activeVendors.has(vendor)) continue;
      activeVendors.add(vendor);
      return candidate;
    }
    return null;
  };

  const runJudgeSlot = async (initialJudge: string) => {
    let judge: string | null = initialJudge;
    while (judge) {
      attemptedJudges.add(judge);
      const visible = shuffle(answered.filter((a) => vendorOf(a.contestant.model) !== vendorOf(judge!)));
      if (!visible.length) return;
      const judgmentId = newId('j');
      try {
        const reply = await callModel({
          model: judge, purpose: 'judge', thinking: false, depth: 'off',
          context: { labels: visible.map((v) => v.label), turns: question.turns }, maxOutputTokens: 9000,
          system: judgeSystem(),
          messages: [{ role: 'user', content: judgeUser({ locale: question.locale, scenario: question.scenario, turns: question.turns, today, rules, reference: question.reference_answer, answers: visible }) }],
        });
        const parsed = parseJsonObject<{ answers: JudgeAnswer[]; ranking?: string[]; better_answer?: unknown; better_note?: unknown }>(reply.text);
        if (!Array.isArray(parsed.answers)) throw new Error('裁判未返回逐份评分');
        const ranking = [...new Set(Array.isArray(parsed.ranking) ? parsed.ranking : [])]
          .filter((label) => visible.some((v) => v.label === label));
        const better = typeof parsed.better_answer === 'string' && parsed.better_answer.trim() ? parsed.better_answer.trim().slice(0, 8000) : null;
        const betterNote = better && typeof parsed.better_note === 'string' ? parsed.better_note.trim().slice(0, 500) || null : null;
        await q(`insert into judgments (id, round_id, judge_model, raw, ranking, better_answer, better_note) values ($1,$2,$3,$4,$5::jsonb,$6,$7)`,
          [judgmentId, roundId, judge, reply.text.slice(0, 30000), json(ranking), better, betterNote]);
        const seen = new Set<string>();
        for (const item of parsed.answers) {
          if (!item || typeof item.label !== 'string' || seen.has(item.label)) continue;
          const target = visible.find((v) => v.label === item.label);
          if (!target) continue;
          const scored = scoreDims(item);
          if (!scored) continue;
          const { dims, overall } = scored;
          seen.add(item.label);
          await q(
            `insert into answer_scores (answer_id, judge_model, dims, verdict, reason, quote, fact_issue, overall) values ($1,$2,$3::jsonb,$4,$5,$6,$7,$8)
             on conflict (answer_id, judge_model) do nothing`,
            [target.id, judge, json(dims), item.verdict ?? null, item.reason ?? null, item.quote ?? null, item.fact_issue || null, overall],
          );
          scoringJudges.add(judge);
          perAnswer.set(target.id, [...(perAnswer.get(target.id) ?? []), { overall, dims }]);
        }
        // Defer pairwise win/loss writes until the round passes minimum jury validation.
        for (let i = 0; i < ranking.length; i++) {
          const winner = visible.find((v) => v.label === ranking[i])!;
          pendingWins.push({ id: winner.id, wins: ranking.length - 1 - i, losses: i });
        }
        return;
      } catch (error) {
        const billing = isSkippedNoCredit(error)
          ? error
          : detectBillingSkip(String((error as Error).message ?? error));
        if (billing) {
          skippedJudgeModels.push(judge);
          skippedJudgeProviders.add(vendorOf(judge));
          activeVendors.delete(vendorOf(judge));
          // Clean up any partial judgment/scores from this judge and try the next cross-vendor judge.
          await q(`delete from answer_scores where judge_model = $1 and answer_id = any($2::text[])`, [judge, answered.map((a) => a.id)]);
          await q(`delete from judgments where round_id = $1 and judge_model = $2`, [roundId, judge]);
          judge = nextReplacementJudge();
          continue;
        }
        await q(`insert into judgments (id, round_id, judge_model, error) values ($1,$2,$3,$4)
           on conflict (id) do update set error = excluded.error`,
          [judgmentId, roundId, judge, String((error as Error).message ?? error).slice(0, 500)]);
        return;
      }
    }
  };

  await Promise.all(judges.map((judge) => runJudgeSlot(judge)));

  // If billing/quota/invalid-key skips left us below the minimum required judges, abort cleanly with ZERO dirty scores!
  if (skippedJudgeModels.length > 0 && scoringJudges.size < minJudges) {
    const combined = new ModelSkippedNoCredit({
      models: skippedJudgeModels,
      providers: [...skippedJudgeProviders],
      reason: 'no_credit',
      detail: `评委因余额/配额/密钥不可用中断，有效跨家族评委仅 ${scoringJudges.size}/${minJudges} 家，本轮干净跳过`,
    });
    await abortRoundNoCredit(roundId, combined, !!matrix);
    throw combined;
  }

  for (const w of pendingWins) {
    await q(`update answers set wins = wins + $2, losses = losses + $3 where id = $1`, [w.id, w.wins, w.losses]);
  }

  // Use the full rubric for quality. A missing or incomplete jury is
  // unscored; rule checks remain inspectable as separate evidence.
  let spread = 0;
  for (const a of answered) {
    const checks = ruleRate(a.checks);
    const redLine = a.checks.some((check) => check.redLine && !check.passed);
    const ratings = perAnswer.get(a.id) ?? [];
    const scores = ratings.flatMap((rating) => {
      const quality = answerQuality(rating.dims, checks, redLine);
      return quality === null ? [] : [quality];
    });
    const jury = ratings.length ? ratings.reduce((sum, rating) => sum + rating.overall, 0) / ratings.length : null;
    if (scores.length > 1) spread = Math.max(spread, Math.max(...scores) - Math.min(...scores));
    const composite = scores.length ? scores.reduce((sum, score) => sum + score, 0) / scores.length : null;
    await q(`update answers set jury_score = $2, composite = $3 where id = $1`, [a.id, jury, composite]);
  }

  if (matrix) {
    await q(`update rounds set status = 'matrix_done', disagreement = $2 where id = $1`, [roundId, spread]);
  } else {
    const reasons: string[] = [];
    if (question.priority > 0 && question.runs === 0) reasons.push('你出的题');
    if (spread >= settings.reviewDisagreement) reasons.push(`裁判分歧 ${Math.round(spread)} 分`);
    if (played.some((p) => !p.ok)) reasons.push('有选手出错');
    if (answered.some((answer) => !perAnswer.get(answer.id)?.length)) reasons.push('有回答缺裁判评分');
    // Random spot checks only while the queue is short, so a backlog never buries the rounds that matter.
    const pending = await one<{ n: number }>(`select count(*)::int as n from rounds where needs_review and not reviewed`);
    if (!reasons.length && (pending?.n ?? 0) < 20 && Math.random() < settings.reviewRandomRate) reasons.push('随机抽查');
    await q(`update rounds set status = 'done', disagreement = $2, needs_review = $3, review_reason = $4 where id = $1`,
      [roundId, spread, reasons.length > 0, reasons.join('、') || null]);
  }
  if (!fakeMode()) {
    // A production smoke check needs to tell which providers returned, without recording any dialogue here.
    console.info('[lab-round]', JSON.stringify({
      roundId,
      matrixId: matrix?.id,
      ...(matrix?.suite ? { completedProfiles: played.map((answer) => ({
        model: answer.contestant.model, depth: answer.contestant.depth, ok: answer.ok,
      })) } : {}),
      answeredModels: [...new Set(answered.map((answer) => answer.contestant.model))],
      scoringJudges: [...scoringJudges],
      failedModels: [...new Set(played.filter((answer) => !answer.ok).map((answer) => answer.contestant.model))],
    }));
  }
  return roundId;
}

// ---------- evolution ----------
export async function leaderboard(windowRounds = 60) {
  return q<{
    id: string; label: string; model: string; thinking: boolean; grp: string; generation: number; enabled: boolean;
    protected: boolean; recommended: boolean; prompt_id: string; harness_item: string | null; n: number; errors: number; composite: number | null;
    jury: number | null; rules: number | null; wins: number; losses: number;
  }>(
    `with recent as (select id from rounds where status = 'done' and data_mode = $2 order by created_at desc limit $1)
     select c.id, c.label, c.model, c.thinking, c.grp, c.generation, c.enabled, c.protected, c.recommended, c.prompt_id, c.harness_item,
       count(a.id)::int as n, count(a.error)::int as errors, avg(a.composite) as composite, avg(a.jury_score) as jury,
       avg(a.rule_rate) as rules, coalesce(sum(a.wins), 0)::int as wins, coalesce(sum(a.losses), 0)::int as losses
     from contestants c left join answers a on a.contestant_id = c.id and a.round_id in (select id from recent)
     group by c.id order by c.grp desc, avg(a.composite) desc nulls last`,
    [windowRounds, roundMode()],
  );
}

export async function evolve(settings: Settings): Promise<string | null> {
  if (settings.maxProdVariants === 0) return null;
  const [board, comparisons] = await Promise.all([
    leaderboard(), q<RunComparison>(RSI_COMPARISONS, [roundMode(), JUDGE_MODELS]),
  ]);
  const champion = nextParent(comparisons, settings.minRoundsForChampion, new Set(board.filter(row => row.errors).map(row => row.id)));
  if (!champion) {
    await logEvent('evolve', `跳过：现役还没有 ${settings.minRoundsForChampion} 道不同问题的本届双评证据`);
    return null;
  }
  const parent = await one<Contestant>(`select * from contestants where id = $1`, [champion.id]);
  if (!parent) throw new Error('提示词迭代的基准选手已不存在');
  const variants = board.filter(row => row.grp === 'prod' && row.enabled && !row.protected && !row.harness_item && row.generation > 0);
  const retire = variants.length >= settings.maxProdVariants
    ? variants.filter(row => row.n >= settings.minRoundsForChampion)
      .sort((left, right) => Number(left.id === champion.id) - Number(right.id === champion.id) ||
        (left.composite ?? -1) - (right.composite ?? -1))[0] : null;
  if (variants.length >= settings.maxProdVariants && !retire) {
    await logEvent('evolve', '现有变体尚未完成最少测试轮次，暂不新增。');
    return null;
  }
  const readVersion = (id: string) => one<ReflectionVersion>(
    `select id, parent_id, text_zh, text_en, changes from prompts where id = $1`, [id],
  );
  const prompt = await readVersion(champion.prompt_id);
  if (!prompt) return null;
  const [evidence, notes, experiments] = await Promise.all([
    q<AnswerEvidence>(`${ANSWER_EVIDENCE} and a.contestant_id = $2`,
      [champion.weak_rounds, champion.id]),
    q<{ round_id: string; judge_model: string; better_note: string }>(
      `select round_id, judge_model, better_note from judgments where round_id = any($1::text[]) and error is null and better_note is not null`,
      [champion.weak_rounds]),
    q(`select i.id, i.area, i.title, i.test_result->'n' as pairs, i.test_result->'distinct_questions' as questions,
         i.test_result->'delta' as gain, i.test_result->'accuracy_delta' as accuracy_delta, i.test_result->'format_delta' as format_delta
       from harness_items i join harness_reports r on r.id = i.report_id join prompts p on p.id = i.prompt_id
       join contestants base on base.id = $1 and p.parent_id = base.prompt_id
       where i.test_status = 'done' and i.decision <> 'reject' and i.test_result->>'data_mode' = $2
         and r.evidence->>'data_mode' = $2 and r.evidence->'rsi_jury' = $3::jsonb
       order by i.created_at desc limit 8`, [LIVE_ID, roundMode(), json(JUDGE_MODELS)]),
  ]);
  const failures = evidence.map(answer => JSON.stringify({
    round: answer.round_id, answer: answer.answer_id, score: answer.score, dialogue: answer.transcript,
    turn_calls: answer.turn_calls, checks: answer.rule_checks, judges: answer.ratings, hypothesis: diagnose(answer),
    suggestions: notes.filter(note => note.round_id === answer.round_id),
  }));
  const references = (await q<{ turns: string[]; reference_answer: string }>(
    `select turns, reference_answer from questions where reference_answer is not null order by created_at desc limit 5`,
  )).map((r) => `游客：${r.turns.join(' → ')}\nJT 的答案：${r.reference_answer}`);
  const blocks = await reflectionBlocks(prompt, harnessMap.prompt_blocks, invariants, readVersion);
  if ('error' in blocks) {
    await logEvent('evolve', blocks.error);
    return null;
  }
  if (!blocks.length) {
    await logEvent('evolve', '当前版本无可定位的提示词块，跳过本次提案');
    return null;
  }
  const reflectorCandidates = orderedAuthorPool(settings.reflectors);
  const rules = await activeRules();
  const { model, result: reply } = await callWithFallback(
    reflectorCandidates,
    (candidate) => ({
      model: candidate, purpose: 'reflect', maxOutputTokens: 12000, context: { promptZh: prompt.text_zh, promptEn: prompt.text_en },
      system: reflectorSystem(invariants),
      messages: [{ role: 'user', content: reflectorUser({ blocks, promptZh: prompt.text_zh, promptEn: prompt.text_en, failures, experiments, rules, references }) }],
    }),
    'author',
  );
  const proposal = reflectionEdit(parseJsonObject<unknown>(reply.text), prompt, blocks, invariants);
  if ('error' in proposal) {
    await logEvent('evolve', `${model} 的提案被拒：${proposal.error}`);
    return null;
  }
  const duplicate = await one(`select id from prompts where parent_id = $1 and text_zh = $2 and text_en = $3 limit 1`,
    [prompt.id, proposal.zh, proposal.en]);
  if (duplicate) {
    await logEvent('evolve', '同一基准已有相同提案，不重复测试。');
    return null;
  }
  if (proposal.zh.trim() === prompt.text_zh.trim() && proposal.en.trim() === prompt.text_en.trim()) {
    await logEvent('evolve', '未提出变更，不重复创建相同变体。');
    return null;
  }
  const promptId = newId('p');
  const generation = parent.generation + 1;
  const contestantId = newId('v');
  const label = `第 ${generation} 代变体（${model.split('/')[1]} 提）`;
  const message = `${champion.questions} 题双评，较现役 ${champion.gain.toFixed(1)} 分。 ${model} 针对 ${champion.label} 提出新提示词：${proposal.rationale}`.slice(0, 600);
  // Locking the parent alone cannot refresh an already running Postgres statement's snapshot.
  // Compare-and-swap one internal settings key across all parents: a competing commit after
  // our snapshot makes claimed empty. This marker rolls back with the version and seat.
  const saved = await one<{ id: string }>(
    `with configuration as (
       select least($19::int, (value->>'maxProdVariants')::int) as capacity from settings where key = 'main' for update
     ), active as (
       select id from contestants where grp = 'prod' and enabled and not protected
         and harness_item is null and generation > 0 order by id for update
     ), eligible as (
       select c.* from contestants c join prompts p on p.id = c.prompt_id cross join configuration
       where c.id = $1 and c.prompt_id = $2 and c.enabled and c.grp = 'prod'
         and c.generation = $3 and p.text_zh = $4 and p.text_en = $5
         and p.parent_id is not distinct from $6 and p.changes is not distinct from $7::jsonb
         and not exists (select 1 from prompts where parent_id = $2 and text_zh = $9 and text_en = $10)
         and ($16::text is null or exists (select 1 from active where id = $16))
         and (select count(*) from active where id is distinct from $16) < configuration.capacity
       for update of c,p
     ), claimed as (
       insert into settings (key, value) select 'reflection:last-seat', to_jsonb($14::text) from eligible
       on conflict (key) do update set value = excluded.value
         where settings.value = (select value from settings where key = 'reflection:last-seat')
       returning key
     ), created as (
       insert into prompts (id, parent_id, text_zh, text_en, author, rationale, changes)
       select $8, prompt_id, $9, $10, $11, $12, $13::jsonb from eligible cross join claimed returning id
     ), seated as (
       insert into contestants (id, label, model, thinking, depth, prompt_id, grp, generation, parent_id)
       select $14, $15, c.model, c.thinking, c.depth, p.id, 'prod', c.generation + 1, c.id
       from eligible c cross join created p returning id
     ), retired as (
       update contestants set enabled = false
       where id = $16 and enabled and not protected and exists (select 1 from seated) returning id
     ), recorded as (
       insert into events (kind, message, ref)
       select 'retire', $17::text, id from retired
       union all select 'evolve', $18::text, id from seated
     )
     select id from seated`,
    [parent.id, prompt.id, parent.generation, prompt.text_zh, prompt.text_en, prompt.parent_id,
     prompt.changes === null ? null : json(prompt.changes), promptId, proposal.zh, proposal.en, model,
     proposal.rationale, json(proposal.changes), contestantId, label, retire?.id ?? null,
     retire ? `停测 ${retire.label}，保留历史结果` : null, message, settings.maxProdVariants],
  );
  if (!saved) {
    await logEvent('evolve', '提案重复，或基准版本、变体席位已变化，未保存本次提案');
    return null;
  }
  return contestantId;
}

export async function setPaused(paused: boolean) {
  await saveSettings({ paused });
}
