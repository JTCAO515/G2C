// Who may do what (JT, 2026-12-07): DeepSeek Flash answers, Claude and Qwen 4 Max judge, write questions, propose
// prompts and analyse. JT 2026-12-10: Claude Sonnet 5.5 replaces Claude Opus 5.5, and GPT-6.2 Sol joins as a third
// judge (judging only). JT 2026-12-11: Qwen no longer judges, and then the lab drops Aliyun entirely (its balance is
// shared with production, and the lab's arrears stopped live Lio on 12-11 01:05): Claude Sonnet alone writes
// questions, prompts and reports. Every other model stays in the history but is never called again.
export const DEEPSEEK_FLASH = 'deepseek/deepseek-flash';
export const CLAUDE_SONNET = 'anthropic/claude-sonnet-5-5';
export const GPT_SOL = 'openai/gpt-6.2-sol';

// Kept for reading old rows (labels, prices, migrations); none of them can be called.
export const QWEN_MAX = 'dashscope/qwen4-max';
export const CLAUDE_OPUS = 'anthropic/claude-opus-5-5';
export const GPT_ASTRA = 'openai/gpt-6.2-astra';
export const QWEN_FLASH = 'dashscope/qwen3.8-flash';
export const HY4_FLASH = 'hunyuan/hy4-flash';
export const GEMINI_CARBON = 'google/gemini-4-carbon';
export const GEMINI_ARGON = 'google/gemini-4-argon';
export const DEEPSEEK_PRO = 'deepseek/deepseek-v4-pro';

export const ANSWER_MODELS: readonly string[] = [DEEPSEEK_FLASH];
export const JUDGE_MODELS: readonly string[] = [CLAUDE_SONNET, GPT_SOL];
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
export const AUTHOR_MODELS: readonly string[] = [CLAUDE_SONNET];
export const REPORT_REVIEWERS: readonly string[] = [CLAUDE_SONNET];
// A new value resets the judge and author lists saved in the settings to the ones above.
export const EVALUATOR_POLICY = 'sonnet-sol-no-aliyun-v1';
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
