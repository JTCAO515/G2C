import { LIVE_ID, PRODUCTION_MODEL } from './config';
import { invariants, json, newId, one, q } from './db';
import type { Question } from './engine';
import { harnessMap } from './harness';
import { applyChange, type Change } from './harness-change';
import { MODEL_CATALOG, catalogModelStatus } from './model-catalog';
import { chinaDates, fakeMode, vendorOf } from './models';
import { MATCHED_JURY, PAIRED_SCORES } from './paired-evidence';
import type { Depth } from './providers';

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
  const selected = MODEL_CATALOG.filter((entry) => draft.models.includes(entry.model) && !entry.model.endsWith('tongyi-intent-detect-v3'));
  if (selected.length < 2 || selected.length > 5 || selected.length !== draft.models.length) return { error: '请选择 2–5 个不同的问答模型' };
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
    sourceCommit: harnessMap.source_commit, fake: fakeMode(),
  };
  await q(
    `with generated_prompts as (
       insert into prompts (id, parent_id, text_zh, text_en, author, rationale)
       select id, $1, text_zh, text_en, $2, title
       from jsonb_to_recordset($3::jsonb) as p(id text, text_zh text, text_en text, title text)
     ), contestants_created as (
       insert into contestants (id, label, model, thinking, depth, prompt_id, grp, enabled)
       select id, name, model, coalesce(depth <> 'off', true), depth, "promptId", 'matrix', false
       from jsonb_to_recordset($4::jsonb) as c(id text, name text, model text, depth text, "promptId" text)
     )
     insert into settings (key, value) values ($2, $5::jsonb)`,
    [base.id, KEY + id, json(prompts), json(cells.map((cell) => ({
      ...cell, name: `${cell.name} · ${variants.find((variant) => variant.key === cell.variant)?.title}`,
    }))), json(plan)],
  );
  return { id };
}

export type MatrixComparison = {
  cell_id: string; kind: 'harness' | 'model'; n: number; mean_delta: number | null; accuracy_delta: number | null;
  wins: number; losses: number; red_lines: number;
};
type MatrixAnswer = {
  round_id: string; contestant_id: string; error: string | null; final_text: string | null;
  rule_checks: { label: string; passed: boolean }[] | null; turn_ms: number | null;
  first_token_ms: number | null; input_tokens: number | null; output_tokens: number | null; cached_tokens: number | null;
};

export async function matrixEvidence(matrix: Matrix) {
  const anchorModel = matrix.cells.find((cell) => cell.model === PRODUCTION_MODEL)?.model ?? matrix.cells[0].model;
  const [rounds, answers, pairs] = await Promise.all([
    q<{ id: string; status: string; error: string | null }>(`select id, status, error from rounds where id = any($1::text[])`, [matrix.rounds]),
    q<MatrixAnswer>(`select round_id, contestant_id, error, final_text, rule_checks, turn_ms, first_token_ms,
      input_tokens, output_tokens, cached_tokens from answers where round_id = any($1::text[]) order by created_at, id`, [matrix.rounds]),
    q<MatrixComparison>(
      `with cells as (
         select * from jsonb_to_recordset($2::jsonb) as cell(id text, model text, variant text)
       ), comparisons as (
         select cell.id, base.kind, ${PAIRED_SCORES},
           (jury.tdims->>'accuracy')::double precision - (jury.bdims->>'accuracy')::double precision as accuracy_delta,
           a.rule_checks @> '[{"redLine":true,"passed":false}]'::jsonb as red_line
         from cells cell
         join lateral (
           select id, 'harness' as kind from cells where model = cell.model and variant = 'base'
           union all
           select id, 'model' as kind from cells where model = $3 and variant = cell.variant
         ) base on true
         join answers a on a.contestant_id = cell.id and a.round_id = any($1::text[])
         join rounds r on r.id = a.round_id and r.status = 'matrix_done'
         join answers b on b.round_id = a.round_id and b.contestant_id = base.id
         ${MATCHED_JURY}
         where a.error is null and b.error is null and a.rule_rate is not null and b.rule_rate is not null
       )
       select id as cell_id, kind, count(*)::int as n, avg(tc - bc) as mean_delta, avg(accuracy_delta) as accuracy_delta,
         count(*) filter (where tc > bc)::int as wins, count(*) filter (where tc < bc)::int as losses,
         count(*) filter (where red_line)::int as red_lines from comparisons group by id, kind`, [matrix.rounds, json(matrix.cells), anchorModel]),
  ]);
  return { rounds, answers, pairs, anchorModel };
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
