// The loop. One tick, within its time budget: write new questions when the pool runs low, play rounds
// (every enabled contestant answers one question, code checks run, the jury scores blind), and every few
// rounds let a reflector model propose a better prompt for the production model, which then competes too.
import type { ModelMessage } from 'ai';
import { formatStats, promptForbids, runChecks, ruleRate, type QuestionChecks } from './checks';
import type { Depth } from './providers';
import { callLimit, LIVE_ID, PRODUCTION_MODEL, RUN_LIMIT_MS, SCENARIOS, TICK_BUDGET_MS, type Settings } from './config';
import { acquire, getSettings, invariants, json, logEvent, newId, one, q, release, saveSettings } from './db';
import { requestHarnessReport, runTests } from './harness';
import { DEPTH_SUITE_ID, benchmarkConclusion, matrixEvidence, nextMatrix, queueBenchmark, readMatrix, saveMatrix, type Matrix } from './matrix';
import { answerQuality } from './model-scorecard';
import { JUDGE_MODELS } from './model-policy';
import { finishWork, publishWork } from './runtime-status';
import { available, callModel, callsToday, chinaDates, fakeMode, parseJsonObject, pausedModels, vendorOf } from './models';
import { contestantSystem, generatorSystem, generatorUser, judgeSystem, judgeUser, reflectorSystem, reflectorUser, scoreDims } from './prompts';

export type Question = {
  id: string; source: string; locale: string; scenario: string; turns: string[]; checks: QuestionChecks;
  reference_answer: string | null; priority: number; runs: number;
};
type Contestant = {
  id: string; label: string; model: string; thinking: boolean; prompt_id: string; grp: string; generation: number; protected: boolean;
  depth: Depth | null; trial: string | null; baseline: string | null; enabled: boolean;
};
type Prompt = { id: string; text_zh: string; text_en: string };

const LABELS = 'ABCDEFGHIJKLMNOP'.split('');
/** Share of a model's daily call limit that format and depth trials may use. */
const TRIAL_SHARE = 0.7;

/** judgesPerRound judges from different vendors, drawn at random from the pool each round. */
export function pickJudges(settings: Pick<Settings, 'judges' | 'judgesPerRound'>): string[] {
  const chosen: string[] = [];
  const candidates = shuffle(settings.judges.filter((model) => available(model, 'judge')));
  const liveVendor = vendorOf(PRODUCTION_MODEL);
  const order = [...candidates.filter((model) => vendorOf(model) !== liveVendor),
    ...candidates.filter((model) => vendorOf(model) === liveVendor)];
  for (const model of order) {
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

async function rotate(key: string, all: string[]): Promise<string> {
  const list = all.filter((model) => available(model)); // skip providers whose key is not set
  if (!list.length) throw new Error('没有配置好密钥的模型可用');
  const n = await counter(`rotate:${key}`, 1);
  return list[(n - 1) % list.length];
}

export type TickReport = { rounds: string[]; generated: number; evolved: string | null; skipped?: string; errors: string[] };

export async function tick(opts: { questionId?: string; matrixId?: string; force?: boolean; budgetMs?: number } = {}): Promise<TickReport> {
  const report: TickReport = { rounds: [], generated: 0, evolved: null, errors: [] };
  const settings = await getSettings();
  if (settings.paused && !opts.force) return { ...report, skipped: '已暂停' };
  const budget = opts.budgetMs ?? TICK_BUDGET_MS;
  // The lease outlives the function limit, so a slow tick is never joined by the next cron call.
  if (!(await acquire(RUN_LIMIT_MS + 30_000))) return { ...report, skipped: '上一轮还在跑' };
  const started = Date.now();
  try {
    await publishWork('preparing');
    if (!opts.questionId) {
      if (!opts.matrixId && (process.env.VERCEL || process.env.LAB_AUTO_BENCHMARK === '1')) {
        const jury = JUDGE_MODELS.filter((model) => available(model, 'judge'));
        await queueBenchmark(jury, 'depth');
        if ((await readMatrix(DEPTH_SUITE_ID))?.state === 'done') await queueBenchmark(jury, 'system_prompt');
      }
      const matrix = opts.matrixId ? await readMatrix(opts.matrixId) : await nextMatrix();
      if (matrix) {
        const outcome = await runMatrixRound(matrix, settings);
        if ('round' in outcome) {
          report.rounds.push(outcome.round);
          if (matrix.suite && !opts.matrixId && Date.now() - started < budget / 2) {
            const updated = await readMatrix(matrix.id);
            if (updated?.state === 'queued') {
              const repeat = await runMatrixRound(updated, settings);
              if ('round' in repeat) report.rounds.push(repeat.round);
              else report.skipped = repeat.message;
            }
          }
        } else report.skipped = outcome.message;
        return report;
      }
      if (opts.matrixId) return { ...report, skipped: '找不到对照实验' };
    }
    const roundsSoFar = await counter('rounds');
    await runTests(settings).catch((error) => report.errors.push(`harness 实测准备失败：${String((error as Error).message ?? error)}`));
    const pool = await one<{ n: number }>(`select count(*)::int as n from questions where source = 'generated' and status = 'active'`);
    if (!opts.questionId && ((pool?.n ?? 0) < settings.generatedPoolTarget / 4 || (roundsSoFar > 0 && roundsSoFar % settings.generateEvery === 0))) {
      try {
        report.generated = await generateQuestions(settings, 5, true);
      } catch (error) {
        report.errors.push(`出题失败：${String((error as Error).message ?? error)}`);
      }
    }
    let first = true;
    // Start another round only while at least half the budget is left; a round takes up to a minute or two.
    while (first || Date.now() - started < budget / 2) {
      const question = await pickQuestion(first ? opts.questionId : undefined);
      first = false;
      if (!question) break;
      try {
        report.rounds.push(await runRound(question, settings));
      } catch (error) {
        report.errors.push(`第 ${report.rounds.length + 1} 轮失败：${String((error as Error).message ?? error)}`);
        break;
      }
      const n = await counter('rounds', 1);
      // Stop harness tests that reached their round count, and start queued ones, between rounds.
      await runTests(settings).catch((error) => report.errors.push(`harness 实测记账失败：${String((error as Error).message ?? error)}`));
      if (n % settings.evolveEvery === 0) {
        try {
          report.evolved = await evolve(settings);
        } catch (error) {
          report.errors.push(`进化失败：${String((error as Error).message ?? error)}`);
        }
      }
      if (opts.questionId) break;
    }
  } finally {
    try {
      await finishWork(started);
    } finally {
      await release();
    }
    // In finally, so a tick that stopped after harness work still records its errors.
    if (report.errors.length) await logEvent('error', report.errors.join('；'));
  }
  return report;
}

// ---------- questions ----------
export async function pickQuestion(id?: string): Promise<Question | undefined> {
  if (id) return one<Question>(`select * from questions where id = $1`, [id]);
  // JT's own questions that have not been answered yet always go first.
  const mine = await one<Question>(`select * from questions where status = 'active' and priority > 0 and runs = 0 order by created_at limit 1`);
  if (mine) return mine;
  const roll = Math.random();
  if (roll < 0.3) {
    const targeted = await one<Question>(
      `select q.* from harness_items i join questions q on q.id = i.details->>'question_id'
       where i.test_status = 'running' and q.status = 'active'
       order by coalesce((i.test_result->>'n')::int, 0), i.created_at limit 1`);
    if (targeted) return targeted;
  }
  if (roll < 0.5) {
    const multiTurn = await one<Question>(
      `select * from questions where status = 'active' and jsonb_array_length(turns) > 1 order by runs asc, random() limit 1`);
    if (multiTurn) return multiTurn;
  }
  if (roll < 0.7) {
    // The weakest questions for the production baseline get replayed so changes show up where they matter.
    // Until something has been played (a fresh database) there is nothing to replay: fall through to the least played.
    const weak = await one<Question>(`select * from questions where status = 'active' and runs > 0 order by coalesce(avg_score, 0) asc, random() limit 1`);
    if (weak) return weak;
  }
  if (roll < 0.8) return one<Question>(`select * from questions where status = 'active' and priority > 0 order by random() limit 1`)
    .then((x) => x ?? one<Question>(`select * from questions where status = 'active' order by runs asc, random() limit 1`));
  return one<Question>(`select * from questions where status = 'active' order by runs asc, random() limit 1`);
}

export async function generateQuestions(settings: Settings, count: number, trackWork = false): Promise<number> {
  const model = await rotate('generator', settings.generators);
  const weak = (await q<{ scenario: string; locale: string }>(
    `select scenario, locale from questions where avg_score is not null group by scenario, locale order by avg(avg_score) asc limit 3`,
  )).map((r) => `${r.scenario}/${r.locale}`);
  const coverage = (await q<{ scenario: string; locale: string; n: number }>(
    `select scenario, locale, count(*)::int as n from questions where status = 'active' group by scenario, locale order by scenario, locale`,
  )).map((r) => `${r.scenario}/${r.locale} ${r.n}`).join('，');
  const examples = (await q<{ turns: string[] }>(`select turns from questions where status = 'active' order by random() limit 12`)).map((r) => r.turns.join(' → '));
  if (trackWork) await publishWork('writing', [model]);
  const reply = await callModel({
    model, purpose: 'generate', context: { count },
    system: generatorSystem(),
    messages: [{ role: 'user', content: generatorUser({ count, weak, coverage, examples }) }],
  });
  const parsed = parseJsonObject<{ questions: { locale: string; scenario: string; turns: string[]; key_points?: string[][]; why?: string }[] }>(reply.text);
  let added = 0;
  for (const item of Array.isArray(parsed.questions) ? parsed.questions.slice(0, count) : []) {
    if (!item || !['zh', 'en'].includes(item.locale) || !Object.hasOwn(SCENARIOS, item.scenario)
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
  const system = contestantSystem(question.locale === 'zh' ? prompt.text_zh : prompt.text_en, today, tomorrow);
  const transcript: { role: 'user' | 'assistant'; content: string }[] = [];
  let latency = 0, inTok = 0, outTok = 0, reasoning = 0, cached = 0;
  const firsts: number[] = [];
  for (let i = 0; i < question.turns.length; i++) {
    transcript.push({ role: 'user', content: question.turns[i] });
    const reply = await callModel({
      model: contestant.model, thinking: contestant.thinking, depth: contestant.depth, purpose: 'answer', maxOutputTokens: 2048,
      system, messages: transcript as ModelMessage[],
      context: { ...question, turnIndex: i, model: contestant.model },
    });
    if (reply.finishReason === 'length') throw new Error(`第 ${i + 1} 条回答达到输出上限，正文被截断`);
    transcript.push({ role: 'assistant', content: reply.text });
    latency += reply.latencyMs; inTok += reply.inputTokens; outTok += reply.outputTokens;
    reasoning += reply.reasoningTokens; cached += reply.cachedTokens;
    if (reply.firstTokenMs !== null) firsts.push(reply.firstTokenMs);
  }
  // latency is the whole conversation; per turn is what one reply takes, comparable across one- and multi-turn questions.
  const turns = question.turns.length;
  const firstToken = firsts.length ? Math.round(firsts.reduce((a, b) => a + b, 0) / firsts.length) : null;
  return { transcript, latency, inTok, outTok, reasoning, cached, turns, turnMs: Math.round(latency / Math.max(1, turns)), firstToken };
}

type JudgeAnswer = { label: string; verdict?: string; reason?: string; quote?: string; fact_issue?: string } & Record<string, unknown>;

export async function runRound(question: Question, settings: Settings): Promise<string> {
  // The production group plays every round; reference models take turns, least-played first. Contestants whose
  // provider key is not set, whose model has used its daily call limit, or whose model is paused after repeated
  // failures (no balance, not activated) sit out instead of taking a seat only to fail.
  const used = await callsToday();
  const paused = await pausedModels();
  const underLimit = (model: string) => (used.get(model) ?? 0) < callLimit(model, settings);
  const playable = (model: string) => available(model) && underLimit(model) && !paused.has(model);
  const prod = (await q<Contestant>(
    `select c.* from contestants c left join harness_items i on i.id = c.harness_item
     where c.enabled and c.grp = 'prod'
       and (i.details->>'question_id' is null or i.details->>'question_id' = $1)
     order by c.created_at`, [question.id],
  )).filter((c) => playable(c.model));
  const ref = (await q<Contestant>(
    `select c.* from contestants c left join answers a on a.contestant_id = c.id and a.created_at > now() - interval '24 hours'
     where c.enabled and c.grp = 'ref' group by c.id order by count(a.id) asc, random()`,
  )).filter((c) => playable(c.model)).slice(0, settings.refPerRound);
  // Trials (format / thinking depth) take turns the same way; each brings its baseline into the round, so every
  // trial answer has a same-question, same-jury baseline answer to be compared with. Trials share each model's
  // daily call limit with the live Lio and the references (the live model's depth trials share the live limit), so they sit out once
  // their model or their baseline's model has used TRIAL_SHARE of it: the rest of the day is kept for those.
  const underTrialShare = (model: string) => !paused.has(model) && (used.get(model) ?? 0) < callLimit(model, settings) * TRIAL_SHARE;
  const trials = (await q<Contestant>(
    `select c.* from contestants c left join answers a on a.contestant_id = c.id and a.created_at > now() - interval '24 hours'
     where c.enabled and c.grp = 'trial' group by c.id order by count(a.id) asc, random()`,
  )).filter((c) => available(c.model) && underTrialShare(c.model)).slice(0, settings.trialPerRound ?? 0);
  // Seats: production first, then each trial with its baseline, then references fill what is left. With many
  // production prompt variants the references alone used to fill all 16 seats and the trials never played.
  const playing = [...prod];
  const seat = (c: Contestant) => { if (!playing.some((p) => p.id === c.id)) playing.push(c); };
  for (const t of trials) {
    const base = playing.find((c) => c.id === t.baseline) ?? ref.find((c) => c.id === t.baseline)
      ?? (t.baseline ? await one<Contestant>(`select * from contestants where id = $1 and enabled`, [t.baseline]) : undefined);
    if (!base || !available(base.model) || !underTrialShare(base.model)) continue; // no baseline to compare with: the trial sits this round out
    const needed = (playing.some((c) => c.id === base.id) ? 0 : 1) + 1;
    if (playing.length + needed > LABELS.length) break;
    seat(base); seat(t);
  }
  for (const r of ref) if (playing.length < LABELS.length) seat(r);
  const contestants = playing.slice(0, LABELS.length);
  if (!contestants.length) throw new Error('没有启用的选手');
  // Paused judges and judges at their daily limit would only fail; the others are drawn from different providers.
  const judges = pickJudges({ ...settings, judges: settings.judges.filter((m) => available(m, 'judge') && underLimit(m) && !paused.has(m)) });
  return playEvaluationRound(question, settings, contestants, judges, newId('r'));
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
    const message = '上一轮已提交但没有完成回执，保留记录。请新建实验复测。';
    await saveMatrix({ ...plan, state: 'unknown', message });
    return { message };
  }
  if (plan.rounds.length >= plan.repeats) return { message: '没有剩余轮次' };
  if (plan.state === 'unknown') return { message: plan.message ?? '该实验需要复核' };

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

async function playEvaluationRound(
  question: Question, settings: Settings, contestants: Contestant[], judges: string[], roundId: string, matrix?: Matrix,
) {
  await q(`insert into rounds (id, question_id, status) values ($1, $2, $3)`,
    [roundId, question.id, matrix ? 'matrix_running' : 'running']);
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
      const checks = runChecks(question.scenario, question.locale, question.checks ?? {}, finalText,
        promptForbids(question.locale === 'zh' ? prompt.text_zh : prompt.text_en));
      await q(
        `insert into answers (id, round_id, contestant_id, prompt_id, blind_label, transcript, final_text, latency_ms, input_tokens, output_tokens, rule_checks, rule_rate, format_stats,
           turns, turn_ms, first_token_ms, reasoning_tokens, cached_tokens)
         values ($1,$2,$3,$4,$5,$6::jsonb,$7,$8,$9,$10,$11::jsonb,$12,$13::jsonb,$14,$15,$16,$17,$18)`,
        [answerId, roundId, c.id, c.prompt_id, labels[i], json(r.transcript), finalText, r.latency, r.inTok, r.outTok, json(checks), ruleRate(checks), json(formatStats(finalText, question.locale)),
          r.turns, r.turnMs, r.firstToken, r.reasoning, r.cached],
      );
      return { id: answerId, contestant: c, label: labels[i], transcript: r.transcript, checks, ok: true };
    } catch (error) {
      await q(
        `insert into answers (id, round_id, contestant_id, prompt_id, blind_label, transcript, error) values ($1,$2,$3,$4,$5,'[]'::jsonb,$6)`,
        [answerId, roundId, c.id, c.prompt_id, labels[i], String((error as Error).message ?? error).slice(0, 500)],
      );
      return { id: answerId, contestant: c, label: labels[i], transcript: [], checks: [], ok: false };
    }
  }));
  const answered = played.filter((p) => p.ok);
  if (!answered.length) {
    await q(`update rounds set status = $2, error = '所有选手都没有答出来' where id = $1`,
      [roundId, matrix ? 'matrix_failed' : 'failed']);
    throw new Error('所有选手都没有答出来');
  }

  // Jury: each judge sees every answer not written by its own vendor, blind and in shuffled order.
  await publishWork('judging', judges, roundId);
  const rules = matrix?.rules ?? await activeRules();
  const { today } = matrix ?? chinaDates();
  const perAnswer = new Map<string, { overall: number; dims: Record<string, number> }[]>();
  const scoringJudges = new Set<string>();
  await Promise.all(judges.map(async (judge) => {
    const visible = shuffle(answered.filter((a) => vendorOf(a.contestant.model) !== vendorOf(judge)));
    if (!visible.length) return;
    const judgmentId = newId('j');
    try {
      const reply = await callModel({
        model: judge, purpose: 'judge', thinking: false, depth: 'off',
        context: { labels: visible.map((v) => v.label) }, maxOutputTokens: 7000,
        system: judgeSystem(),
        messages: [{ role: 'user', content: judgeUser({ locale: question.locale, scenario: question.scenario, turns: question.turns, today, rules, reference: question.reference_answer, answers: visible }) }],
      });
      const parsed = parseJsonObject<{ answers: JudgeAnswer[]; ranking?: string[] }>(reply.text);
      if (!Array.isArray(parsed.answers)) throw new Error('裁判未返回逐份评分');
      const ranking = [...new Set(Array.isArray(parsed.ranking) ? parsed.ranking : [])]
        .filter((label) => visible.some((v) => v.label === label));
      await q(`insert into judgments (id, round_id, judge_model, raw, ranking) values ($1,$2,$3,$4,$5::jsonb)`,
        [judgmentId, roundId, judge, reply.text.slice(0, 20000), json(ranking)]);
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
      // Pairwise wins from this judge's ranking.
      for (let i = 0; i < ranking.length; i++) {
        const winner = visible.find((v) => v.label === ranking[i])!;
        await q(`update answers set wins = wins + $2, losses = losses + $3 where id = $1`, [winner.id, ranking.length - 1 - i, i]);
      }
    } catch (error) {
      await q(`insert into judgments (id, round_id, judge_model, error) values ($1,$2,$3,$4)
         on conflict (id) do update set error = excluded.error`,
        [judgmentId, roundId, judge, String((error as Error).message ?? error).slice(0, 500)]);
    }
  }));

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

    const baseline = await one<{ composite: number }>(
      `select composite from answers where round_id = $1 and contestant_id = $2`, [roundId, LIVE_ID]);
    await q(
      `update questions set runs = runs + 1,
         avg_score = case when $2::double precision is null then avg_score
                          when avg_score is null then $2 else avg_score * 0.6 + $2 * 0.4 end where id = $1`,
      [question.id, baseline?.composite ?? null],
    );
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
    `with recent as (select id from rounds where status = 'done' order by created_at desc limit $1)
     select c.id, c.label, c.model, c.thinking, c.grp, c.generation, c.enabled, c.protected, c.recommended, c.prompt_id, c.harness_item,
       count(a.id)::int as n, count(a.error)::int as errors, avg(a.composite) as composite, avg(a.jury_score) as jury,
       avg(a.rule_rate) as rules, coalesce(sum(a.wins), 0)::int as wins, coalesce(sum(a.losses), 0)::int as losses
     from contestants c left join answers a on a.contestant_id = c.id and a.round_id in (select id from recent)
     group by c.id order by c.grp desc, avg(a.composite) desc nulls last`,
    [windowRounds],
  );
}

export async function evolve(settings: Settings): Promise<string | null> {
  // Harness tests play in the production group but are not candidates to evolve from.
  const board = (await leaderboard()).filter((c) => c.grp === 'prod' && c.enabled && !c.harness_item && c.n >= settings.minRoundsForChampion && c.composite !== null);
  if (!board.length) {
    await logEvent('evolve', `跳过：上线组还没有选手跑满 ${settings.minRoundsForChampion} 轮`);
    return null;
  }
  const champion = board[0];
  const prompt = await one<Prompt>(`select id, text_zh, text_en from prompts where id = $1`, [champion.prompt_id]);
  if (!prompt) return null;
  const worst = await q<{ id: string; round_id: string; final_text: string; composite: number; turns: string[]; question_id: string }>(
    `select a.id, a.round_id, a.final_text, a.composite, qn.turns, qn.id as question_id from answers a
     join rounds r on r.id = a.round_id join questions qn on qn.id = r.question_id
     where a.contestant_id = $1 and a.composite is not null order by a.created_at desc limit 40`,
    [champion.id],
  );
  const lows = worst.sort((x, y) => x.composite - y.composite).slice(0, 6);
  const failures: string[] = [];
  for (const low of lows) {
    const reasons = await q<{ reason: string; fact_issue: string | null }>(`select reason, fact_issue from answer_scores where answer_id = $1`, [low.id]);
    const best = await one<{ final_text: string; composite: number }>(
      `select final_text, composite from answers where round_id = $1 and composite is not null order by composite desc limit 1`, [low.round_id]);
    failures.push([
      `游客：${low.turns.join(' → ')}`,
      `当前回答（${Math.round(low.composite)} 分）：${low.final_text}`,
      `评审理由：${reasons.map((r) => r.reason + (r.fact_issue ? `（事实存疑：${r.fact_issue}）` : '')).join('；')}`,
      best && best.composite > low.composite ? `同题最高分回答（${Math.round(best.composite)} 分）：${best.final_text}` : '',
    ].filter(Boolean).join('\n'));
  }
  const references = (await q<{ turns: string[]; reference_answer: string }>(
    `select turns, reference_answer from questions where reference_answer is not null order by created_at desc limit 5`,
  )).map((r) => `游客：${r.turns.join(' → ')}\nJT 的答案：${r.reference_answer}`);
  const model = await rotate('reflector', settings.reflectors);
  const reply = await callModel({
    model, purpose: 'reflect', maxOutputTokens: 12000, context: { promptZh: prompt.text_zh, promptEn: prompt.text_en },
    system: reflectorSystem(invariants),
    messages: [{ role: 'user', content: reflectorUser({ promptZh: prompt.text_zh, promptEn: prompt.text_en, failures, rules: await activeRules(), references }) }],
  });
  const proposal = parseJsonObject<{ zh: string; en: string; rationale?: string; changes?: string[] }>(reply.text);
  const missing = invariants.filter((s) => !proposal.zh?.includes(s) || !proposal.en?.includes(s));
  const tooLong = (proposal.zh?.length ?? 0) > prompt.text_zh.length * 1.6 || (proposal.en?.length ?? 0) > prompt.text_en.length * 1.6;
  if (!proposal.zh || !proposal.en || missing.length || tooLong) {
    await logEvent('evolve', `${model} 的提案被拒：${missing.length ? `删改了 ${missing.length} 条底线句` : tooLong ? '太长' : '缺少中文或英文版'}`);
    return null;
  }
  const promptId = newId('p');
  await q(`insert into prompts (id, parent_id, text_zh, text_en, author, rationale, changes) values ($1,$2,$3,$4,$5,$6,$7::jsonb)`,
    [promptId, prompt.id, proposal.zh, proposal.en, model, proposal.rationale ?? null, json(proposal.changes ?? [])]);
  const parent = await one<Contestant>(`select * from contestants where id = $1`, [champion.id]);
  const generation = (parent?.generation ?? 0) + 1;
  const contestantId = newId('v');
  await q(
    `insert into contestants (id, label, model, thinking, depth, prompt_id, grp, generation, parent_id) values ($1,$2,$3,$4,$5,$6,'prod',$7,$8)`,
    [contestantId, `第 ${generation} 代变体（${model.split('/')[1]} 提）`, champion.model, champion.thinking, parent?.depth ?? null, promptId, generation, champion.id],
  );
  // Keep at most maxProdVariants evolved prod contestants: retire the weakest one that has had a fair run.
  const variants = (await leaderboard()).filter((c) => c.grp === 'prod' && c.enabled && !c.protected && c.generation > 0);
  if (variants.length > settings.maxProdVariants) {
    const loser = variants.filter((v) => v.n >= settings.minRoundsForChampion && v.id !== contestantId && v.composite !== null)
      .sort((a, b) => (a.composite ?? 0) - (b.composite ?? 0))[0];
    if (loser) {
      await q(`update contestants set enabled = false where id = $1`, [loser.id]);
      await logEvent('retire', `淘汰 ${loser.label}（近期 ${Math.round(loser.composite ?? 0)} 分）`, loser.id);
    }
  }
  await logEvent('evolve', `${model} 针对 ${champion.label} 提出新提示词：${proposal.rationale ?? ''}`.slice(0, 600), contestantId);
  return contestantId;
}

export async function setPaused(paused: boolean) {
  await saveSettings({ paused });
}
