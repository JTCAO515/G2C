// Applying a harness item's prompt-block change to the live prompt. Pure, so tests run without a database.
export type SkillDraft = { trigger: string; inputs: string; procedure: string; output: string; boundary: string };
export type Change = { kind: string; block?: string; new_text?: string; detail?: string; skill?: SkillDraft };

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
  const lost = invariants.filter((s) => !zh.includes(s) || !en.includes(s));
  if (lost.length) return { error: `改动会删掉 ${lost.length} 条底线句` };
  if (zh.length > base.text_zh.length * 1.6 || en.length > base.text_en.length * 1.6) return { error: '改动后提示词太长' };
  return { zh, en };
}
