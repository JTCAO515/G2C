export const DEEPSEEK_FLASH = 'deepseek/deepseek-flash';
export const QWEN_FLASH = 'dashscope/qwen3.8-flash';
export const HY4_FLASH = 'hunyuan/hy4-flash';

export const ANSWER_MODELS: readonly string[] = [DEEPSEEK_FLASH, QWEN_FLASH, HY4_FLASH];
export const GPT_ASTRA = 'openai/gpt-6.2-astra';
export const GEMINI_CARBON = 'google/gemini-4-carbon';
export const GEMINI_ARGON = 'google/gemini-4-argon';
export const DEEPSEEK_PRO = 'deepseek/deepseek-v4-pro';
export const QWEN_MAX = 'dashscope/qwen4-max';
export const AUTHOR_MODELS: readonly string[] = [GPT_ASTRA, GEMINI_CARBON, DEEPSEEK_PRO, QWEN_MAX];
export const JUDGE_MODELS: readonly string[] = [...AUTHOR_MODELS, 'moonshot/kimi-k2.6'];
export const REPORT_REVIEWERS: readonly string[] = [QWEN_MAX, GEMINI_CARBON, DEEPSEEK_PRO, GPT_ASTRA];
export const EVALUATOR_POLICY = 'frontier-evaluators-v1';
export const BENCHMARK_VERSION = 'three-model-g2c-v1';

export const canAnswer = (model: string) => ANSWER_MODELS.includes(model);
// Argon may finish an already-sealed benchmark; new runs select Carbon.
export const canJudge = (model: string) => JUDGE_MODELS.includes(model) || model === GEMINI_ARGON;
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
