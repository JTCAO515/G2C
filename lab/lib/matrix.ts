import { ANSWER_MODELS, BENCHMARK_VERSION, DEEPSEEK_FLASH, HY4_FLASH, JUDGE_MODELS, QWEN_FLASH, canAnswer } from './model-policy';
import { LIVE_ID, PRODUCTION_MODEL, ROUND_SOURCES, type RoundSource } from './config';
import { invariants, json, newId, one, q } from './db';
import type { Question } from './engine';
import { harnessMap } from './harness-map';
import { applyChange, type Change } from './harness-change';
import { MODEL_CATALOG, catalogModelStatus } from './model-catalog';
import { chinaDates, fakeMode, vendorOf } from './models';
import { MATCHED_JURY, PAIRED_SCORES, QUALITY_PAIR_SCORES } from './paired-evidence';
import { costCny } from './pricing';
import { MODEL_WEIGHTS, SCORECARD_LIMITS, WEIGHT_PROFILES, generationDuration, gradeLower, percentile95, responseScore, weightedModelScore } from './model-scorecard';
import { failureUpperBound, pairedDiagnostics } from './score-statistics';
import { thinkingMode, type Depth } from './providers';
import snapshot from '../data/repo-snapshot.json';

const KEY = 'matrix:';

export type MatrixVariant = {
  key: string; title: string; promptId: string; before?: string; change?: Change;
  blockText: Record<string, string>;
};
type MatrixCell = { id: string; model: string; name: string; depth: Depth | null; variant: string; promptId: string };
export type Matrix = {
  id: string; createdAt: string; question: Question; hypothesis: string;
  minimumDelta: number; repeats: number; rounds: string[]; state: 'queued' | 'running' | 'done' | 'blocked' | 'unknown';
  message: string | null; variants: MatrixVariant[]; cells: MatrixCell[];
  scoring?: 'quality-v2';
  suite?: { kind: 'depth' | 'system_prompt' | 'post_training'; version: string; questions: Question[] };
  jury: string[]; rules: string[]; today: string; tomorrow: string; sourceCommit: string; fake: boolean;
};

export async function readMatrix(id: string) {
  return (await one<{ value: Matrix }>(`select value from settings where key = $1`, [KEY + id]))?.value;
}

export async function recentMatrices() {
  const rows = await q<{ value: Matrix }>(`select value from settings where key like 'matrix:%'
    order by value->>'createdAt' desc limit 12`);
  return rows.map((row) => row.value);
}

export async function nextMatrix() {
  return (await one<{ value: Matrix }>(`select value from settings where key like 'matrix:%'
    and value->>'state' in ('queued', 'running') order by value->>'createdAt' limit 1`))?.value;
}

export async function saveMatrix(plan: Matrix) {
  await q(`update settings set value = $2::jsonb where key = $1`, [KEY + plan.id, json(plan)]);
}

type Draft = {
  questionId: string; hypothesis: string; minimumDelta: number; repeats: number; models: string[];
  variants: { title: string; change: Change }[];
  jury: string[];
  prior?: { id: string; variant: string };
};

export async function queueMatrix(draft: Draft): Promise<{ id: string } | { error: string }> {
  const selected = MODEL_CATALOG.filter((entry) => draft.models.includes(entry.model) && canAnswer(entry.model));
  if (selected.length < 2 || selected.length > 3 || selected.length !== draft.models.length) return { error: '请选择 2–3 个不同的问答模型' };
  const missing = selected.map((entry) => ({ entry, reason: catalogModelStatus(entry) })).find((entry) => entry.reason);
  if (missing) return { error: `${missing.entry.name}：${missing.reason}` };
  if (new Set(draft.jury.map(vendorOf)).size < 3) return { error: '需要至少三家可用裁判，跨供应商的对照才有共同评分' };

  const [question, current, rules, previous] = await Promise.all([
    one<Question>(`select * from questions where id = $1 and status = 'active'`, [draft.questionId]),
    one<{ id: string; text_zh: string; text_en: string }>(`select p.id, p.text_zh, p.text_en from contestants c
      join prompts p on p.id = c.prompt_id where c.id = $1`, [LIVE_ID]),
    q<{ text: string }>(`select text from rules where status = 'active' order by created_at`),
    draft.prior ? readMatrix(draft.prior.id) : undefined,
  ]);
  if (!question || !current) return { error: '题目已停用，或无法读取当前基线提示词' };
  const priorVariant = previous?.state === 'done' && previous.question.id === question.id
    ? previous.variants.find((variant) => variant.key === draft.prior?.variant)
    : undefined;
  if (draft.prior && !priorVariant) return { error: '只可沿用已完成且使用同一道题的实验变体' };
  const base = priorVariant
    ? await one<{ id: string; text_zh: string; text_en: string }>(`select id, text_zh, text_en from prompts where id = $1`, [priorVariant.promptId])
    : current;
  if (!base) return { error: '找不到旧实验使用的提示词' };

  const overrides = priorVariant?.blockText ?? {};
  const blocks = harnessMap.prompt_blocks.map((block) => ({ ...block, text: overrides[block.name] ?? block.text }));
  const id = newId('mx');
  const variants: MatrixVariant[] = [{ key: 'base', title: priorVariant ? `上一轮：${priorVariant.title}` : '现役提示词', promptId: base.id, blockText: overrides }];
  const prompts: { id: string; text_zh: string; text_en: string; title: string }[] = [];
  const fingerprints = new Set([question.locale === 'zh' ? base.text_zh : base.text_en]);
  for (const [index, variant] of draft.variants.entries()) {
    const target = blocks.find((block) => block.name === variant.change.block);
    if (variant.change.kind === 'prompt_append' && target?.text.includes(variant.change.new_text ?? '')) {
      return { error: `${variant.title}：基线已经含有要追加的文字，请填写新的改动` };
    }
    const applied = applyChange(variant.change, base, blocks, invariants);
    if ('error' in applied) return { error: `${variant.title}：${applied.error}` };
    const rendered = question.locale === 'zh' ? applied.zh : applied.en;
    if (fingerprints.has(rendered)) return { error: `${variant.title} 没有给这道题带来独立的提示词改动` };
    fingerprints.add(rendered);
    const promptId = newId('p');
    const blockText = { ...overrides };
    if (target) blockText[target.name] = variant.change.kind === 'prompt_append'
      ? `${target.text} ${variant.change.new_text}` : variant.change.new_text!;
    variants.push({ key: index === 0 ? 'a' : 'b', title: variant.title, promptId, before: target?.text, change: variant.change, blockText });
    prompts.push({ id: promptId, text_zh: applied.zh, text_en: applied.en, title: variant.title });
  }
  const cells = selected.flatMap((entry) => variants.map((variant): MatrixCell => ({
    id: newId('m'), model: entry.model, name: entry.name, depth: entry.depth,
    variant: variant.key, promptId: variant.promptId,
  })));
  const plan: Matrix = {
    id, createdAt: new Date().toISOString(), question, hypothesis: draft.hypothesis,
    minimumDelta: draft.minimumDelta, repeats: draft.repeats, rounds: [], state: 'queued', message: null,
    variants, cells, jury: draft.jury, rules: rules.map((rule) => rule.text), ...chinaDates(),
    sourceCommit: harnessMap.source_commit, fake: fakeMode(), scoring: 'quality-v2',
  };
  await persistMatrix(plan, prompts);

  return { id };
}

type StoredPrompt = { id: string; text_zh: string; text_en: string; title: string };

async function persistMatrix(plan: Matrix, prompts: StoredPrompt[]) {
  await q(
    `with saved as (
       insert into settings (key, value) values ($2, $5::jsonb) on conflict (key) do nothing returning key
     ), generated_prompts as (
       insert into prompts (id, parent_id, text_zh, text_en, author, rationale)
       select p.id, $1, p.text_zh, p.text_en, saved.key, p.title
       from jsonb_to_recordset($3::jsonb) as p(id text, text_zh text, text_en text, title text) cross join saved
     )
     insert into contestants (id, label, model, thinking, depth, prompt_id, grp, enabled)
     select c.id, c.name, c.model, coalesce(c.depth <> 'off', true), c.depth, c."promptId", 'matrix', false
     from jsonb_to_recordset($4::jsonb) as c(id text, name text, model text, depth text, "promptId" text) cross join saved`,
    [plan.variants[0].promptId, KEY + plan.id, json(prompts), json(plan.cells.map((cell) => ({
      ...cell, name: `${cell.name} · ${plan.variants.find((variant) => variant.key === cell.variant)?.title}`,
    }))), json(plan)],
  );
}

export const DEPTH_SUITE_ID = 'mx-f13c71d0';
export const PROMPT_SUITE_ID = 'mx-61cc7be4';

const PROFILES: Record<string, Depth[]> = {
  [DEEPSEEK_FLASH]: ['low', 'off', 'medium', 'high'],
  [QWEN_FLASH]: ['off', 'low', 'medium', 'high'],
  [HY4_FLASH]: ['off', 'high'],
};

const PROMPT_TRIALS = [
  { key: 'a', title: '先给可执行答案，缺证据时指明核验路径', block: 'OPENING',
    text: 'Give the first concrete action immediately. If the route, eligibility, opening time, or booking requirement cannot be verified, say which detail is uncertain and name the official channel or the exact next check. Never invent the missing detail.' },
  { key: 'b', title: '复合提问逐项推进，多轮沿用已知约束', block: 'ANSWER',
    text: 'When a message contains separate requests, answer each one in the order asked. In follow-ups, carry forward facts and constraints already settled, and give at most one short clarifying question only if it changes the next action.' },
];

export async function queueBenchmark(jury: string[], kind: 'depth' | 'system_prompt'): Promise<void> {
  const id = kind === 'depth' ? DEPTH_SUITE_ID : PROMPT_SUITE_ID;
  if (await readMatrix(id)) return;
  if (jury.length < 3 || !jury.every((model) => JUDGE_MODELS.includes(model))) return;
  const [base, rules, questions] = await Promise.all([
    one<{ id: string; text_zh: string; text_en: string }>(`select id, text_zh, text_en from prompts
      where author = 'repo' and text_zh = $1 and text_en = $2 order by created_at desc limit 1`,
      [snapshot.prompts.zh_flat, snapshot.prompts.en_flat]),
    q<{ text: string }>(`select text from rules where status = 'active' order by created_at`),
    q<Question>(`with cohort as (
        select *, row_number() over (partition by scenario, locale order by id) as sample_rank
        from questions where id = any($1::text[]) and status = 'active'
      ) select * from cohort order by sample_rank, scenario, locale, id limit $2`,
      [snapshot.questions.map((question) => question.id), kind === 'depth' ? 20 : 16]),
  ]);
  if (!base || questions.length !== (kind === 'depth' ? 20 : 16)) return;
  // Earlier Linux or production sessions may have a different pinned prompt.
  // Each benchmark gives every contender the same sealed questions, clock, rules and prompt.
  const generated: StoredPrompt[] = [];
  const variants: MatrixVariant[] = [{ key: 'base', title: 'G2C 系统提示词基线', promptId: base.id, blockText: {} }];
  if (kind === 'system_prompt') {
    for (const entry of PROMPT_TRIALS) {
      const change: Change = { kind: 'prompt_append', block: entry.block, new_text: entry.text };
      const applied = applyChange(change, base, harnessMap.prompt_blocks, invariants);
      if ('error' in applied) throw new Error(`预置系统提示词实验无法生成：${applied.error}`);
      const before = harnessMap.prompt_blocks.find((block) => block.name === entry.block)?.text ?? '';
      const promptId = newId('p');
      generated.push({ id: promptId, text_zh: applied.zh, text_en: applied.en, title: entry.title });
      variants.push({ key: entry.key, title: entry.title, promptId, before, change,
        blockText: { [entry.block]: `${before} ${entry.text}` } });
    }
  } else {
    for (const depth of ['off', 'low', 'medium', 'high'] as const) {
      variants.push({ key: depth, title: '思考档对照', promptId: base.id, blockText: {} });
    }
  }
  const cells = ANSWER_MODELS.flatMap((model) => {
    const name = MODEL_CATALOG.find((entry) => entry.model === model)?.name ?? model;
    if (kind === 'system_prompt') {
      return variants.map((variant): MatrixCell => ({ id: newId('m'), model, name, depth: PROFILES[model][0], variant: variant.key, promptId: variant.promptId }));
    }
    return PROFILES[model].map((depth, index): MatrixCell => ({
      id: newId('m'), model, name: `${name} · ${thinkingMode(model, depth !== 'off', depth)}`, depth,
      variant: index === 0 ? 'base' : depth, promptId: base.id,
    }));
  });
  const plan: Matrix = {
    id, createdAt: new Date().toISOString(), question: questions[0], repeats: questions.length,
    hypothesis: kind === 'depth' ? '三款模型全部官方思考档同题选型' : 'G2C 系统提示词与 Harness 两个具体改法复验',
    minimumDelta: 3, rounds: [], state: 'queued', message: null, variants, cells, jury,
    rules: rules.map((rule) => rule.text), ...chinaDates(), sourceCommit: harnessMap.source_commit, fake: fakeMode(),
    suite: { kind, version: BENCHMARK_VERSION, questions },
  };
  await persistMatrix(plan, generated);
}

export async function queuePostTrainingMatrix(input: {
  id: string; source: Matrix; questions: Question[]; change: Change; title: string; jury: string[];
}): Promise<{ promptId: string } | { error: string }> {
  const previous = await readMatrix(input.id);
  if (previous) return { promptId: previous.variants[1].promptId };
  if (input.questions.length < 10 || input.jury.length < 3) return { error: '留出题或可用盲评裁判不足' };
  const base = await one<{ id: string; text_zh: string; text_en: string }>(
    `select id, text_zh, text_en from prompts where id = $1`, [input.source.variants[0].promptId],
  );
  if (!base) return { error: '源实验基线不存在' };
  if (input.source.sourceCommit !== harnessMap.source_commit) return { error: '源实验与当前 G2C 提示词快照不同，请先用同版本重跑' };
  const applied = applyChange(input.change, base, harnessMap.prompt_blocks, invariants);
  if ('error' in applied) return applied;
  const before = harnessMap.prompt_blocks.find((block) => block.name === input.change.block)?.text;
  const promptId = newId('p');
  const variants: MatrixVariant[] = [
    { key: 'base', title: '源 G2C 系统提示词', promptId: base.id, blockText: {} },
    { key: 'a', title: input.title, promptId, before, change: input.change, blockText: {} },
  ];
  const cells = ANSWER_MODELS.flatMap((model) => {
    const name = MODEL_CATALOG.find((entry) => entry.model === model)?.name ?? model;
    return variants.map((variant) => ({
      id: newId('m'), model, name, depth: PROFILES[model][0], variant: variant.key, promptId: variant.promptId,
    }));
  });
  const plan: Matrix = {
    id: input.id, createdAt: new Date().toISOString(), question: input.questions[0],
    hypothesis: `Harness 后训练留出验证：${input.title}`, minimumDelta: 3, repeats: input.questions.length,
    rounds: [], state: 'queued', message: null, variants, cells, jury: input.jury, rules: input.source.rules,
    today: input.source.today, tomorrow: input.source.tomorrow, sourceCommit: input.source.sourceCommit, fake: input.source.fake,
    suite: { kind: 'post_training', version: BENCHMARK_VERSION, questions: input.questions },
  };
  await persistMatrix(plan, [{ id: promptId, text_zh: applied.zh, text_en: applied.en, title: input.title }]);
  return { promptId };
}

export type MatrixComparison = {
  cell_id: string; kind: 'harness' | 'model'; n: number; mean_delta: number | null; accuracy_delta: number | null;
  wins: number; losses: number; red_lines: number; mean_quality: number | null; accurate: number; samples: Parameters<typeof pairedDiagnostics>[0];
};
type MatrixAnswer = {
  round_id: string; contestant_id: string; error: string | null; final_text: string | null;
  rule_checks: { id: string; label: string; passed: boolean; redLine?: boolean }[] | null; turn_ms: number | null;
  first_token_ms: number | null; input_tokens: number | null; output_tokens: number | null; cached_tokens: number | null; turns: number | null;
};

export const MATRIX_SOURCES = { ...ROUND_SOURCES, mixed: '混合来源' } as const;

export async function roundHistory(ids: string[]) {
  return q<{ id: string; status: string; error: string | null; data_mode: RoundSource }>(
    `select id, status, error, data_mode from rounds where id = any($1::text[])`, [ids]);
}

export function historyMode(ids: string[], rounds: Awaited<ReturnType<typeof roundHistory>>): keyof typeof MATRIX_SOURCES {
  if (!rounds.length || rounds.length !== ids.length) return 'unknown';
  const modes = new Set(rounds.map((round) => round.data_mode));
  return modes.size === 1 ? rounds[0].data_mode : 'mixed';
}

export async function matrixEvidence(matrix: Matrix) {
  const revisedQuality = !!matrix.suite || matrix.scoring === 'quality-v2';
  const anchorModel = matrix.cells.find((cell) => cell.model === PRODUCTION_MODEL)?.model ?? matrix.cells[0].model;
  const rounds = await roundHistory(matrix.rounds);
  const mode = historyMode(matrix.rounds, rounds);
  const matchesPlan = mode === (matrix.fake ? 'fake' : 'real');
  const [historyAnswers, pairs] = await Promise.all([
    q<MatrixAnswer>(`select round_id, contestant_id, error, final_text, rule_checks, turn_ms, first_token_ms,
      input_tokens, output_tokens, cached_tokens, turns from answers where round_id = any($1::text[]) order by created_at, id`, [matrix.rounds]),
    matchesPlan ? q<MatrixComparison>(
      `with cells as (
         select * from jsonb_to_recordset($2::jsonb) as cell(id text, model text, variant text)
       ), comparisons as (
         select cell.id, base.kind, r.question_id, r.id as round_id, ${revisedQuality ? QUALITY_PAIR_SCORES : PAIRED_SCORES},
           jury.tdims, jury.bdims, (a.first_token_ms - b.first_token_ms) as wait_delta,
           case when a.turn_ms >= a.first_token_ms and b.turn_ms >= b.first_token_ms
             then (a.turn_ms - a.first_token_ms) - (b.turn_ms - b.first_token_ms) end as generation_delta,
           (jury.tdims->>'accuracy')::double precision as accuracy,
           (jury.tdims->>'accuracy')::double precision - (jury.bdims->>'accuracy')::double precision as accuracy_delta,
           a.rule_checks @> '[{"redLine":true,"passed":false}]'::jsonb as red_line
         from cells cell
         join lateral (
           select id, 'harness' as kind from cells where model = cell.model and variant = 'base'
           union all
           select id, 'model' as kind from cells where model = $3 and variant = case when $4::boolean then 'base' else cell.variant end
         ) base on true
         join answers a on a.contestant_id = cell.id and a.round_id = any($1::text[])
         join rounds r on r.id = a.round_id and r.status = 'matrix_done'
         join answers b on b.round_id = a.round_id and b.contestant_id = base.id
         ${MATCHED_JURY}
         where a.error is null and b.error is null and a.rule_rate is not null and b.rule_rate is not null
           and (not $5::boolean or jury.judge_count >= 2)
       )
       select id as cell_id, kind, count(*)::int as n, avg(tc) as mean_quality,
         count(*) filter (where accuracy >= 3)::int as accurate, avg(tc - bc) as mean_delta, avg(accuracy_delta) as accuracy_delta,
         count(*) filter (where tc > bc)::int as wins, count(*) filter (where tc < bc)::int as losses,
         count(*) filter (where red_line)::int as red_lines,
         jsonb_agg(jsonb_build_object(
           'questionId', question_id, 'roundId', round_id, 'quality', tc - bc, 'accuracy', accuracy_delta,
           'task', (tdims->>'task')::double precision - (bdims->>'task')::double precision,
           'concrete', (tdims->>'concrete')::double precision - (bdims->>'concrete')::double precision,
           'reading', (tdims->>'reading')::double precision - (bdims->>'reading')::double precision,
           'format', (tdims->>'format')::double precision - (bdims->>'format')::double precision,
           'followup', (tdims->>'followup')::double precision - (bdims->>'followup')::double precision,
           'wait', wait_delta, 'generation', generation_delta
         )) as samples
       from comparisons where tc is not null and bc is not null group by id, kind`,
       [matrix.rounds, json(matrix.cells), anchorModel, matrix.suite?.kind === 'depth', revisedQuality]) : [],
  ]);
  return { mode, rounds, historyAnswers, answers: matchesPlan ? historyAnswers : [], pairs, anchorModel };
}

export function benchmarkConclusion(matrix: Matrix, data: Awaited<ReturnType<typeof matrixEvidence>>) {
  if (!matrix.suite) return null;
  const rows = matrix.cells.map((cell) => {
    const played = data.answers.filter((answer) => answer.contestant_id === cell.id);
    const losses = played.filter((answer) => answer.error);
    const scored = data.pairs.find((item) => item.kind === 'model' && item.cell_id === cell.id);
    const severe = played.some((answer) => answer.rule_checks?.some((check) =>
      !check.passed && (check.redLine || check.id === 'emergency_first')));
    const good = played.filter((answer) => !answer.error);
    const errorRate = played.length ? losses.length / played.length : null;
    const firstSamples = good.flatMap((answer) => answer.first_token_ms === null ? [] : [answer.first_token_ms]);
    const first = percentile95(firstSamples);
    const turn = percentile95(good.flatMap((answer) => answer.turn_ms === null ? [] : [answer.turn_ms]));
    const generationSamples = good.flatMap((answer) => {
      const duration = generationDuration(answer.first_token_ms, answer.turn_ms);
      return duration === null ? [] : [duration];
    });
    const generation = percentile95(generationSamples);
    const costs = good.flatMap((answer) => {
      if (!answer.input_tokens || !answer.output_tokens || !answer.turns) return [];
      const estimate = costCny(cell.model, answer.input_tokens, answer.output_tokens, answer.cached_tokens ?? 0);
      return estimate === null ? [] : [estimate / answer.turns];
    });
    const cost = costs.length ? costs.reduce((sum, value) => sum + value, 0) / costs.length : null;
    const accuracy = scored?.n ? scored.accurate / scored.n : null;
    const statistics = pairedDiagnostics(scored?.samples ?? []);
    const interval = statistics.interval;
    const accuracyRegression = scored?.accuracy_delta != null && scored.accuracy_delta < -SCORECARD_LIMITS.maxAccuracyDrop;
    const disqualified = severe || (errorRate !== null && errorRate > SCORECARD_LIMITS.maxErrorRate)
      || accuracyRegression || (interval !== null && interval.high < -SCORECARD_LIMITS.maxQualityLoss);
    const quality = scored?.mean_quality ?? null;
    const ready = matrix.state === 'done' && played.length === matrix.repeats && scored?.n === matrix.repeats;
    const uncertainQuality = !interval || interval.low < -SCORECARD_LIMITS.maxQualityLoss;
    const measured = (count: number) => good.length > 0 && count / good.length >= SCORECARD_LIMITS.measurementCoverage;
    const speed = measured(firstSamples.length) && measured(generationSamples.length) ? responseScore(first, generation) : null;
    const costScore = cost !== null && measured(costs.length) ? gradeLower(cost, SCORECARD_LIMITS.perReplyCny) : null;
    const indicators = ready && !disqualified && !uncertainQuality && quality !== null && errorRate !== null && speed !== null
      ? { quality, reliability: (1 - errorRate) * 100, speed, cost: costScore } : null;
    const scoreRange = indicators ? weightedModelScore(indicators) : null;
    const score = scoreRange?.lower ?? null;
    return { cell, quality, accuracy, errorRate, first, turn, generation, cost, score, scoreRange, indicators,
      interval, overlap: statistics.overlap, uncertainQuality,
      errorUpper: failureUpperBound(losses.length, played.length), paired: scored?.n ?? 0, disqualified };
  });
  const qualified = rows.filter((row) => row.indicators);
  const sensitivity = WEIGHT_PROFILES.map(({ label, weights }) => {
    const ranked = qualified.flatMap((row) => row.indicators ? [{ row, score: weightedModelScore(row.indicators, weights) }] : [])
      .sort((a, b) => b.score.lower - a.score.lower);
    const leading = ranked[0];
    const clear = !!leading && ranked.slice(1).every((entry) => leading.score.lower > entry.score.upper + 0.5);
    return { label, weights, model: leading?.row.cell.model ?? null, id: leading?.row.cell.id ?? null, clear };
  });
  const settled = rows.every((row) => row.disqualified || row.score !== null);
  const stable = sensitivity.every((profile) => profile.clear && profile.id === sensitivity[0].id);
  return {
    rows,
    winner: settled && stable && data.mode === 'real' ? rows.find((row) => row.cell.id === sensitivity[0].id) ?? null : null,
    qualified: qualified.length, settled, stable, sensitivity, weights: MODEL_WEIGHTS,
  };
}

export function matrixVerdict(plan: Matrix, result: MatrixComparison | undefined, base = false): string {
  if (!result || result.n < plan.repeats) return '证据不足';
  if (base) return '基线';
  if (result.red_lines > 0) return '红线失败';
  if (result.accuracy_delta === null) return '缺准确性评分';
  if (result.accuracy_delta < -0.1) return '准确性下降';
  if (result.mean_delta === null || result.mean_delta < plan.minimumDelta || result.wins <= result.losses) return '未达改善门槛';
  return '该模型、该题上达到门槛';
}
