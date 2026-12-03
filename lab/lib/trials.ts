// Format and thinking-depth trials. Each trial contestant differs from its baseline in exactly one thing (the
// format/length blocks of the prompt, or the thinking depth), plays in the same rounds as that baseline and is
// scored by the same blind jury, so the difference between the two is the effect of that one thing.
import repo from '../data/repo-snapshot.json';
import map from '../data/harness-snapshot.json';
import { thinkingMode, type Depth } from './providers';
import { buildFormatVariants, type FormatVariant } from './trial-prompts';

export type { FormatVariant };
export { TRIAL_RULES } from './trial-stats';

export type TrialKind = 'format' | 'depth';

export type TrialSeed = {
  id: string;
  label: string;
  model: string;
  thinking: boolean;
  depth: Depth | null;
  promptId: string;
  trial: TrialKind;
  baseline: string; // contestant the trial is compared with, pulled into every round the trial plays
  note: string;
};

export function formatVariants(): FormatVariant[] {
  return buildFormatVariants(repo.prompts as Record<string, string>, map.prompt_blocks as { name: string; text: string }[]);
}

const MAX = 'dashscope/qwen4-max';
const FLASH = 'dashscope/qwen3.8-flash';
const GPT = 'openai/gpt-6.2-astra';

// Every other model at each thinking level it offers, against its reference (which keeps the model's default):
// [model, label, reference contestant, depths to try, what the reference's own setting is].
const DEPTH_LADDERS: [string, string, string, Depth[], string][] = [
  ['deepseek/deepseek-v4-pro', 'DeepSeek V4 Pro', 'ref-deepseek-pro', ['off', 'low', 'high'], '默认思考 high'],
  ['deepseek/deepseek-flash', 'DeepSeek Flash', 'ref-deepseek-flash', ['off', 'low', 'high'], '默认思考 high'],
  // 4 Argon rejects minimal ("Thinking level MINIMAL is not supported for this model", 2026-12-03); low is its floor.
  ['google/gemini-4-argon', 'Gemini 4 Argon', 'ref-gemini', ['low', 'medium', 'high'], '默认思考'],
  ['google/gemini-3.5-flash', 'Gemini 3.5 Flash', 'ref-gemini-flash', ['off', 'low', 'medium', 'high'], '默认思考'],
  ['volcengine/doubao-seed-2-1-pro', '豆包 Seed 2.1 Pro', 'ref-doubao-pro', ['low', 'medium', 'high'], '不思考'],
  ['zhipu/glm-5.3', '智谱 GLM-5.3', 'ref-glm', ['low', 'medium', 'high'], '默认思考（关不掉）'],
  ['openai/gpt-6.2-sol', 'GPT-6.2 Sol', 'ref-gpt-sol', ['medium', 'high'], '最低推理 low'],
];

export function trialSeeds(): TrialSeed[] {
  const formats: TrialSeed[] = formatVariants().map((f) => ({
    id: f.contestantId, label: `格式·${f.label}（千问 4 Max）`, model: MAX, thinking: false, depth: null,
    promptId: f.promptId, trial: 'format', baseline: 'ref-qwen-max', note: f.note,
  }));
  const depth = (id: string, label: string, model: string, d: Depth, baseline: string, note: string): TrialSeed =>
    ({ id, label, model, thinking: d !== 'off', depth: d, promptId: 'p-baseline', trial: 'depth', baseline, note });
  return [
    ...formats,
    depth('trial-max-think-low', '思考·千问 4 Max 浅（预算 1024）', MAX, 'low', 'ref-qwen-max', '开思考，思考预算 1024 token。'),
    depth('trial-max-think-medium', '思考·千问 4 Max 中（预算 4096）', MAX, 'medium', 'ref-qwen-max', '开思考，思考预算 4096 token。'),
    depth('trial-max-think-high', '思考·千问 4 Max 深（不限）', MAX, 'high', 'ref-qwen-max', '开思考，不限思考长度。'),
    depth('trial-flash-think-low', '思考·千问 3.8 Flash 浅（预算 1024）', FLASH, 'low', 'lio-flash', '现役模型开思考，预算 1024 token；“深”档见已有选手“千问 3.8 Flash 开思考”。'),
    depth('trial-flash-think-medium', '思考·千问 3.8 Flash 中（预算 4096）', FLASH, 'medium', 'lio-flash', '现役模型开思考，预算 4096 token。'),
    depth('trial-gpt-medium', '思考·GPT-6.2 Astra 中', GPT, 'medium', 'ref-gpt-astra', '推理强度 medium（基线为最低档 low）。'),
    depth('trial-gpt-high', '思考·GPT-6.2 Astra 高', GPT, 'high', 'ref-gpt-astra', '推理强度 high。'),
    ...DEPTH_LADDERS.flatMap(([model, name, ref, depths, refMode]) => depths.map((d) => {
      const mode = thinkingMode(model, d !== 'off', d);
      return depth(`trial-${model.split('/')[1]}-${d}`, `${name}（${mode}）`, model, d, ref, `${mode}；基线为参照组（${refMode}）。`);
    })),
  ];
}
