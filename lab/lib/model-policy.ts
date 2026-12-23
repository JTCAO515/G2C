// 5-provider whitelist lineup (no Anthropic runtime dependency; DashScope sits after OpenAI/Google
// because its balance is shared with production Lio).
export const DEEPSEEK_FLASH = 'deepseek/deepseek-flash';
export const DEEPSEEK_PRO = 'deepseek/deepseek-v4-pro';
export const GPT_ASTRA_63 = 'openai/gpt-6.3-astra';
export const GPT_SOL = 'openai/gpt-6.2-sol';
export const GEMINI_ARGON = 'google/gemini-4-argon';
export const GEMINI_CARBON = 'google/gemini-4-carbon';
export const QWEN_MAX = 'dashscope/qwen4-max';
export const QWEN_FLASH = 'dashscope/qwen3.8-flash';
export const HY4 = 'hunyuan/hy4';
export const HY4_FLASH = 'hunyuan/hy4-flash';

// Historical constants kept strictly for read-only display / legacy DB compatibility.
export const CLAUDE_SONNET = 'anthropic/claude-sonnet-5-5';
export const CLAUDE_OPUS = 'anthropic/claude-opus-5-5';
export const GPT_ASTRA = 'openai/gpt-6.2-astra';

// Live Lio answering model: unique, NO substitute (if no credit, skip the round cleanly).
export const ANSWER_MODELS: readonly string[] = [DEEPSEEK_FLASH];

// Primary blind judge fallback pool: pick the first 2 healthy, funded, cross-vendor models.
export const JUDGE_MODELS: readonly string[] = [GPT_ASTRA_63, GEMINI_ARGON, QWEN_MAX, HY4];
// Controlled harness comparisons need at least two judges who scored both answers of a pair. No one judge sat on every
// era (Opus + Qwen until 12-10, Sonnet + Qwen + Sol on 12-10, Sonnet + Sol since 12-11, Opus + Astra 6.3 until 12-23),
// so no judge is required by name: each pair is compared within its own round, and older pairs of running experiments still count.
export const COMPARISON_JURY: readonly string[] = [];
export const COMPARISON_MIN_JUDGES = 2;

export const vendorOfModel = (model: string) => model.split('/')[0];

/** Pick up to `count` models from `pool` in priority order with distinct vendors. */
export function selectCrossVendor(pool: readonly string[], eligible: readonly string[], count: number, avoidVendors: readonly string[] = []): string[] {
  const chosen: string[] = [];
  for (const model of pool) {
    if (chosen.length >= count) break;
    if (!eligible.includes(model)) continue;
    const vendor = vendorOfModel(model);
    if (avoidVendors.includes(vendor)) continue;
    if (chosen.some((existing) => vendorOfModel(existing) === vendor)) continue;
    chosen.push(model);
  }
  return chosen;
}

/** The judges of a controlled comparison round, or null when a cross-vendor jury of >= 2 cannot be seated. */
export function comparisonJudges(eligible: readonly string[]): string[] | null {
  const judges = selectCrossVendor(JUDGE_MODELS, eligible, COMPARISON_MIN_JUDGES);
  return COMPARISON_JURY.every((model) => judges.includes(model)) && judges.length >= COMPARISON_MIN_JUDGES ? judges : null;
}

// Question generation, reflection, harness analysis/synthesis, and ELI5 digests (fallback in order).
export const AUTHOR_MODELS: readonly string[] = [GEMINI_ARGON, GPT_ASTRA_63, QWEN_MAX, HY4, DEEPSEEK_PRO];

// Report independent reviewer pool (prefers vendor different from the report's author).
export const REPORT_REVIEWERS: readonly string[] = [GPT_ASTRA_63, GEMINI_ARGON, QWEN_MAX, HY4];

// 50-question series screening judge pool (fallback in order).
export const FOCUS_SCREEN_JUDGES: readonly string[] = [GEMINI_CARBON, GPT_SOL, HY4_FLASH, QWEN_FLASH];
export const FOCUS_SCREEN_JUDGE = FOCUS_SCREEN_JUDGES[0];

// A new value resets the judge and author lists saved in the settings to the ones above.
export const EVALUATOR_POLICY = 'five-provider-no-anthropic-v1';
export const BENCHMARK_VERSION = 'five-provider-no-anthropic-v1';

export const canAnswer = (model: string) => ANSWER_MODELS.includes(model);
export const canPrimaryJudge = (model: string) => JUDGE_MODELS.includes(model);
export const canFocusScreen = (model: string) => FOCUS_SCREEN_JUDGES.includes(model);
export const canJudge = (model: string) => canPrimaryJudge(model) || canFocusScreen(model);
export const canAuthor = (model: string) => AUTHOR_MODELS.includes(model);
export type ModelRole = 'answer' | 'judge' | 'report_review' | 'author';
export function modelRole(purpose: string): ModelRole {
  if (purpose === 'judge' || purpose === 'report_review') return purpose;
  if (purpose === 'generate' || purpose === 'reflect' || purpose === 'analyze' || purpose === 'synthesize') return 'author';
  return 'answer';
}
export function permitted(model: string, role: ModelRole): boolean {
  if (role === 'author') return canAuthor(model);
  if (role === 'judge') return canJudge(model);
  if (role === 'report_review') return REPORT_REVIEWERS.includes(model);
  return canAnswer(model);
}
