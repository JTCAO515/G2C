export const DEEPSEEK_FLASH = 'deepseek/deepseek-flash';
export const CLAUDE_SONNET = 'anthropic/claude-sonnet-5-5';
export const GPT_ASTRA_63 = 'openai/gpt-6.3-astra';
export const GPT_SOL = 'openai/gpt-6.2-sol';

export const QWEN_MAX = 'dashscope/qwen4-max';
export const CLAUDE_OPUS = 'anthropic/claude-opus-5-5';
export const GPT_ASTRA = 'openai/gpt-6.2-astra';
export const QWEN_FLASH = 'dashscope/qwen3.8-flash';
export const HY4_FLASH = 'hunyuan/hy4-flash';
export const GEMINI_CARBON = 'google/gemini-4-carbon';
export const GEMINI_ARGON = 'google/gemini-4-argon';
export const DEEPSEEK_PRO = 'deepseek/deepseek-v4-pro';

export const ANSWER_MODELS: readonly string[] = [DEEPSEEK_FLASH];
export const JUDGE_MODELS: readonly string[] = [CLAUDE_OPUS, GPT_ASTRA_63];
// Controlled harness comparisons need at least two judges who scored both answers of a pair. No one judge sat on every
// era (Opus + Qwen until 12-10, Sonnet + Qwen + Sol on 12-10, Sonnet + Sol since 12-11), so no judge is required by
// name: each pair is compared within its own round, and older pairs of running experiments still count.
export const COMPARISON_JURY: readonly string[] = [];
export const COMPARISON_MIN_JUDGES = 2;
/** The judges of a controlled comparison round, or null when the comparison jury cannot be seated. */
export function comparisonJudges(eligible: readonly string[]): string[] | null {
  const judges = JUDGE_MODELS.filter((model) => eligible.includes(model));
  return COMPARISON_JURY.every((model) => judges.includes(model)) && judges.length >= COMPARISON_MIN_JUDGES ? judges : null;
}
export const AUTHOR_MODELS: readonly string[] = [CLAUDE_OPUS];
/** The one judge that screens 50-question series generations (JT 12-15); half the list price of Astra per token. */
export const FOCUS_SCREEN_JUDGE = CLAUDE_OPUS;
export const REPORT_REVIEWERS: readonly string[] = [GPT_ASTRA_63];
// A new value resets the judge and author lists saved in the settings to the ones above.
export const EVALUATOR_POLICY = 'opus-astra63-v1';
export const BENCHMARK_VERSION = 'three-model-g2c-v1';

export const canAnswer = (model: string) => ANSWER_MODELS.includes(model);
export const canJudge = (model: string) => JUDGE_MODELS.includes(model);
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
