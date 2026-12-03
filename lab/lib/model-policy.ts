export const DEEPSEEK_FLASH = 'deepseek/deepseek-flash';
export const QWEN_FLASH = 'dashscope/qwen3.8-flash';
export const HY4_FLASH = 'hunyuan/hy4-flash';

export const ANSWER_MODELS: readonly string[] = [DEEPSEEK_FLASH, QWEN_FLASH, HY4_FLASH];
export const JUDGE_MODELS: readonly string[] = [
  'google/gemini-4-argon',
  'openai/gpt-6.2-astra',
  'moonshot/kimi-k2.6',
  'deepseek/deepseek-v4-pro',
  'dashscope/qwen4-max',
];
export const REPORT_REVIEWER = 'dashscope/qwen4-max';
export const BENCHMARK_VERSION = 'three-model-g2c-v1';

export const canAnswer = (model: string) => ANSWER_MODELS.includes(model);
export const canJudge = (model: string) => JUDGE_MODELS.includes(model);
export type ModelRole = 'answer' | 'judge' | 'report_review';
export const modelRole = (purpose: string): ModelRole => purpose === 'judge' || purpose === 'report_review' ? purpose : 'answer';
export const permitted = (model: string, role: ModelRole) => role === 'answer' ? canAnswer(model)
  : role === 'report_review' ? model === REPORT_REVIEWER : canJudge(model);
