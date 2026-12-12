// Applying a harness item's prompt-block change to the live prompt. Pure, so tests run without a database.
import { isTargetedMaxRule, turnHitsTargetedMax } from './targeted-max.ts';
import { G2C_PROMPTS, isG2cPrompt } from './g2c-prompts.ts';

export type SkillDraft = { trigger: string; inputs: string; procedure: string; output: string; boundary: string };
// rule: a named classifier that decides per traveler turn (lib/targeted-max.ts); scenarios and keywords are then ignored.
// all: the experiment plays every question (set when it runs a whole G2C prompt); a rule then still picks the depth per turn.
export type InjectWhen = { scenarios?: string[]; keywords?: string[]; rule?: string; all?: boolean };
export type Change = {
  kind: string; block?: string; new_text?: string; detail?: string; skill?: SkillDraft;
  when?: InjectWhen; depth?: string; // injection: which questions it applies to, and an optional thinking depth
  base?: string; // injection: a whole prompt from lib/g2c-prompts.ts used on every turn in place of the live prompt
};
/** What a harness experiment adds on top of the live prompt for the questions it targets. */
export type Injection = { when: InjectWhen; text: string | null; depth: InjectDepth | null };
export type InjectDepth = 'off' | 'low' | 'medium' | 'high';

// The provider-neutral depths (lib/providers.ts): for DeepSeek, low → low, medium → high, high → max.
const DEPTH_WORDS: Record<string, InjectDepth> = { max: 'high', high: 'medium', medium: 'medium', low: 'low', off: 'off' };
const MAX_INJECT_CHARS = 2400;

export function isInjectChange(change: Change | null | undefined): boolean {
  return !!change && (change.kind === 'inject' || change.kind === 'depth');
}

const words = (v: unknown): string[] => (Array.isArray(v) ? v : typeof v === 'string' ? v.split(/[,，、\n]/) : [])
  .map((w) => String(w).trim()).filter((w) => w.length > 0 && w.length <= 40).slice(0, 20);

/** A checked injection, or an error naming why it cannot be tried. */
export function parseInjection(change: Change, scenarios: string[]): Injection | { error: string } {
  if (!isInjectChange(change)) return { error: '不是注入改动' };
  const rule = isTargetedMaxRule(change.when?.rule) ? change.when.rule : undefined;
  if (change.when?.rule && !rule) return { error: `不认识的触发规则：${change.when.rule}` };
  if (change.base !== undefined && !isG2cPrompt(change.base)) return { error: `不认识的底稿提示词：${change.base}` };
  const all = isG2cPrompt(change.base);
  const when: InjectWhen = rule ? { rule } : all ? {} : {
    scenarios: words(change.when?.scenarios).filter((s) => scenarios.includes(s)),
    keywords: words(change.when?.keywords),
  };
  if (all) when.all = true;
  if (!rule && !all && !when.scenarios!.length && !when.keywords!.length) return { error: '注入要写触发条件：题型或关键词至少一项' };
  const text = change.kind === 'inject' ? (change.new_text ?? '').trim() : '';
  if (change.kind === 'inject' && !text) return { error: '注入内容是空的' };
  if (text.length > MAX_INJECT_CHARS) return { error: `注入内容太长（${text.length} 字符，上限 ${MAX_INJECT_CHARS}）` };
  const depth = change.depth ? DEPTH_WORDS[String(change.depth).toLowerCase()] : undefined;
  if (change.depth && !depth) return { error: `不认识的思考深度：${change.depth}` };
  if (change.kind === 'depth' && !depth && !all) return { error: '思考深度改动要写 depth' };
  return { when, text: text || null, depth: depth ?? null };
}

/** A trial can be seated if it matches any turn. Only the actual call decides what to inject. */
export function injectionApplies(when: InjectWhen | null | undefined, question: { scenario: string; turns: string[] }): boolean {
  return !!when?.all || question.turns.some((_, index) => injectionAppliesAtTurn(when, question, index));
}

export function injectionAppliesAtTurn(when: InjectWhen | null | undefined,
  question: { scenario: string; turns: string[] }, index: number): boolean {
  if (!when) return true;
  if (isTargetedMaxRule(when.rule)) return turnHitsTargetedMax(question.turns, index, when.rule);
  if (when.rule) return false;
  if (when.all) return true;
  const scenarios = when.scenarios ?? [];
  const keywords = when.keywords ?? [];
  if (!scenarios.length && !keywords.length) return false;
  if (scenarios.length && !scenarios.includes(question.scenario)) return false;
  const said = question.turns.slice(0, index + 1);
  return !keywords.length || said.some((turn) => keywords.some((key) => turn.toLowerCase().includes(key.toLowerCase())));
}

/** The system prompt with an injected block, the way the product would add context for a matched question. */
export function withInjection(system: string, text: string | null | undefined): string {
  return text ? `${system}\n\nContext for this question (added by the harness for questions of this kind):\n${text}` : system;
}

/** One line for pages and exports: which questions, what is added. */
export function describeInjection(change: Change, scenarioNames: Record<string, string> = {}): string {
  const parts: string[] = [];
  const base = isG2cPrompt(change.base) ? `全程用${G2C_PROMPTS[change.base].label}；` : '';
  if (isTargetedMaxRule(change.when?.rule)) parts.push(`G2C 定向 max 规则 ${change.when.rule.slice(-2)}（逐轮判断，未命中的轮仍用 low）`);
  const sc = words(change.when?.scenarios);
  const kw = words(change.when?.keywords);
  if (sc.length) parts.push(`题型 ${sc.map((s) => scenarioNames[s] ?? s).join('/')}`);
  if (kw.length) parts.push(`含关键词 ${kw.join('、')}`);
  const what = [change.kind === 'inject' ? '注入一段上下文' : '', change.depth ? `思考 ${change.depth}` : ''].filter(Boolean).join('，');
  if (base && !parts.length) return `${base}所有题：${what || '无其他改动'}`;
  return `${base}命中${parts.join(' 且 ') || '（未写条件）'}时：${what || '无改动'}`;
}

const SKILL_FIELDS = ['trigger', 'inputs', 'procedure', 'output', 'boundary'] as const;

export function parseSkillDraft(input: unknown): SkillDraft | undefined {
  if (!input || typeof input !== 'object') return;
  const fields = input as Record<string, unknown>;
  if (!SKILL_FIELDS.every((field) => typeof fields[field] === 'string' && fields[field].trim())) return;
  return Object.fromEntries(SKILL_FIELDS.map((field) => [field, String(fields[field]).trim().slice(0, 1600)])) as SkillDraft;
}
export type Block = { name: string; text: string; invariant: boolean; when: string };

export function isPromptChange(change: Change | null | undefined): boolean {
  return !!change && (change.kind === 'prompt_replace' || change.kind === 'prompt_append') && !!change.block && !!change.new_text?.trim();
}

/** The live prompt with one block replaced or extended; an error names why the change cannot be tried. */
export function applyChange(
  change: Change,
  base: { text_zh: string; text_en: string },
  blocks: Block[],
  invariants: string[],
): { zh: string; en: string } | { error: string } {
  if (!isPromptChange(change)) return { error: '不是提示词块改动' };
  const block = blocks.find((b) => b.name === change.block);
  if (!block) return { error: `提示词里没有叫 ${change.block} 的块` };
  if (change.kind === 'prompt_replace' && block.invariant) return { error: `${block.name} 是底线块，文字不能替换` };
  const newText = (change.new_text ?? '').trim();
  // A function replacer, so "$&" or "$1" in the proposed text stays literal.
  const edit = (text: string) => text.includes(block.text)
    ? text.replace(block.text, () => (change.kind === 'prompt_replace' ? newText : `${block.text} ${newText}`))
    : text;
  const zh = edit(base.text_zh);
  const en = edit(base.text_en);
  if (zh === base.text_zh && en === base.text_en) {
    return {
      error: base.text_zh.includes(block.text) || base.text_en.includes(block.text)
        ? '改动后和现役一样'
        : `${block.name} 不在工作台跑的提示词里（${block.when}），只能在仓库里验证`,
    };
  }
  return checkedPrompt(base, zh, en, invariants);
}

function checkedPrompt(
  base: { text_zh: string; text_en: string }, zh: string, en: string, invariants: string[],
): { zh: string; en: string } | { error: string } {
  const lost = invariants.filter((s) => !zh.includes(s) || !en.includes(s));
  if (lost.length) return { error: `改动会删掉 ${lost.length} 条底线句` };
  if (zh.length > base.text_zh.length * 1.6 || en.length > base.text_en.length * 1.6) return { error: '改动后提示词太长' };
  return { zh, en };
}

type ReflectionBlock = Block & { in_lab_zh: boolean; in_lab_en: boolean };

// A match is usable only in its own locale and ordered slot. Older prompts can have
// unstructured gaps, but two named blocks must never claim the same span.
function blockOffset(text: string, lang: 'zh' | 'en', blocks: ReflectionBlock[], target: ReflectionBlock) {
  const at = text.indexOf(target.text);
  if (at < 0 || text.lastIndexOf(target.text) !== at) return -1;
  let before = true;
  for (const peer of blocks) {
    if (peer === target) {
      before = false;
      continue;
    }
    if (!peer[`in_lab_${lang}`]) continue;
    const start = before ? text.lastIndexOf(peer.text) : text.indexOf(peer.text);
    if (start < 0) continue;
    if (before ? start + peer.text.length > at : start < at + target.text.length) return -1;
  }
  return at;
}

/** Automatic reflection accepts one existing block operation. Store the applied diff, never the model's summary. */
export function reflectionEdit(
  raw: unknown,
  base: { text_zh: string; text_en: string },
  blocks: ReflectionBlock[],
  invariants: string[],
) {
  if (!raw || typeof raw !== 'object' || !('change' in raw) || !('rationale' in raw) ||
      typeof raw.rationale !== 'string' || !raw.rationale.trim() || Object.keys(raw).length !== 2) {
    return { error: '仅接受一项提示词块改动和理由' };
  }
  const change = raw.change;
  if (!change || typeof change !== 'object' || !('kind' in change) || !('block' in change) ||
      !('new_text' in change) || Object.keys(change).length !== 3 ||
      (change.kind !== 'prompt_append' && change.kind !== 'prompt_replace') ||
      typeof change.block !== 'string' || typeof change.new_text !== 'string' || !change.new_text.trim()) {
    return { error: '需要明确的块名、追加或替换操作和非空文字' };
  }
  const block = blocks.find(b => b.name === change.block);
  if (!block || !block.text) return { error: '找不到目标提示词块' };
  if (block.invariant && change.kind === 'prompt_replace') return { error: '底线块不能替换' };
  const before = block.text;
  const value = change.new_text.trim();
  const after = change.kind === 'prompt_append' ? `${before} ${value}` : value;
  if (before === after) return { error: '改动后和现役一样' };
  const changes: string[] = [];
  const result = { zh: base.text_zh, en: base.text_en };
  const updated = { ...block, text: after };
  const next = blocks.map(b => b === block ? updated : b);
  for (const lang of ['zh', 'en'] as const) {
    const text = result[lang];
    if (!block[`in_lab_${lang}`]) {
      if (text.includes(after)) return { error: '改动后条目会误匹配另一语言' };
      continue;
    }
    const at = blockOffset(text, lang, blocks, block);
    if (at < 0) return { error: '原条目缺失、重复或位置有歧义' };
    result[lang] = text.slice(0, at) + after + text.slice(at + before.length);
    if (blockOffset(result[lang], lang, next, updated) !== at) return { error: '改动后无法唯一定位该条目' };
    changes.push(JSON.stringify({ lang, block: block.name, kind: change.kind, from: before, to: after }));
  }
  if (!changes.length || !result.zh || !result.en) return { error: '条目未启用或缺少中文、英文版' };
  const applied = checkedPrompt(base, result.zh, result.en, invariants);
  if ('error' in applied) return applied;
  return { ...applied, rationale: raw.rationale.trim(), changes };
}

export type ReflectionVersion = {
  id: string; parent_id: string | null; text_zh: string; text_en: string; changes: unknown;
};

/** Historical free-text notes stay readable. Only replay exact diffs from the selected parent's own lineage. */
export async function reflectionBlocks<T extends ReflectionBlock>(
  current: ReflectionVersion, snapshot: T[], invariants: string[],
  load: (id: string) => Promise<ReflectionVersion | undefined>,
): Promise<T[] | { error: string }> {
  const seen = new Set<string>();
  const history: (ReflectionVersion & { changes: string[] })[] = [];
  let base = current;
  while (true) {
    if (seen.has(base.id)) return { error: '提示词父版本形成循环' };
    seen.add(base.id);
    const changes = base.changes;
    if (changes === null) break;
    if (!Array.isArray(changes) || !changes.every(item => typeof item === 'string')) {
      return { error: '提示词变更记录格式异常' };
    }
    if (!changes.some(item => item.trimStart().startsWith('{'))) break;
    history.push({ ...base, changes });
    const previous = base.parent_id ? await load(base.parent_id) : undefined;
    if (!previous) return { error: '缺少改动对应的父版本' };
    base = previous;
  }
  const blocks = snapshot.filter(b => (b.in_lab_zh && base.text_zh.includes(b.text)) ||
    (b.in_lab_en && base.text_en.includes(b.text)));
  for (const child of history.reverse()) {
    let edit;
    try {
      edit = JSON.parse(child.changes[0]);
    } catch {
      return { error: '无法解析提示词条目差异' };
    }
    const index = blocks.findIndex(b => b.name === edit?.block);
    if (index < 0 || blocks[index].text !== edit.from || typeof edit.to !== 'string') {
      return { error: '变更记录与原条目不一致' };
    }
    const text = edit.kind === 'prompt_append' ? edit.to.slice(edit.from.length + 1) : edit.to;
    const applied = reflectionEdit({
      change: { kind: edit.kind, block: edit.block, new_text: text }, rationale: 'replay',
    }, base, blocks, invariants);
    if ('error' in applied || applied.zh !== child.text_zh || applied.en !== child.text_en ||
        JSON.stringify(applied.changes) !== JSON.stringify(child.changes)) {
      return { error: '父版本、条目差异和保存的全文不一致' };
    }
    blocks[index] = { ...blocks[index], text: edit.to };
    base = child;
  }
  return blocks;
}
