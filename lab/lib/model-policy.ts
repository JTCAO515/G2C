// Who may do what (JT, 2026-12-07): DeepSeek Flash answers, Claude Opus 5.5 and Qwen 4 Max judge, write
// questions, propose prompts and analyse. JT 2026-12-10: GPT-6.2 Astra joins as a third judge (judging only).
// Every other model stays in the history but is never called again.
export const DEEPSEEK_FLASH = 'deepseek/deepseek-flash';
export const QWEN_MAX = 'dashscope/qwen4-max';
export const CLAUDE_OPUS = 'anthropic/claude-opus-5-5';
export const GPT_ASTRA = 'openai/gpt-6.2-astra';

// Kept for reading old rows (labels, prices, migrations); none of them can be called.
export const QWEN_FLASH = 'dashscope/qwen3.8-flash';
export const HY4_FLASH = 'hunyuan/hy4-flash';
export const GEMINI_CARBON = 'google/gemini-4-carbon';
export const GEMINI_ARGON = 'google/gemini-4-argon';
export const DEEPSEEK_PRO = 'deepseek/deepseek-v4-pro';

export const ANSWER_MODELS: readonly string[] = [DEEPSEEK_FLASH];
export const JUDGE_MODELS: readonly string[] = [CLAUDE_OPUS, QWEN_MAX, GPT_ASTRA];
// Controlled harness comparisons need these two judges on both answers of a pair (a third may also score). Kept at
// the two judges every earlier comparison round had, so experiments already running keep their paired rounds.
export const COMPARISON_JURY: readonly string[] = [CLAUDE_OPUS, QWEN_MAX];
/** The judges of a controlled comparison round, or null when the comparison jury is not all available. */
export function comparisonJudges(eligible: readonly string[]): string[] | null {
  return COMPARISON_JURY.every((model) => eligible.includes(model)) ? JUDGE_MODELS.filter((model) => eligible.includes(model)) : null;
}
export const AUTHOR_MODELS: readonly string[] = [CLAUDE_OPUS, QWEN_MAX];
export const REPORT_REVIEWERS: readonly string[] = [CLAUDE_OPUS, QWEN_MAX];
// A new value resets the judge and author lists saved in the settings to the ones above.
export const EVALUATOR_POLICY = 'claude-qwen-gpt-v1';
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
