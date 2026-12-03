import { GEMINI_ARGON, GEMINI_CARBON, GPT_ASTRA } from './model-policy';
import { PRODUCTION_MODEL } from './config';
import { available, fakeMode } from './models';
import { arkEndpoints, splitModel, type Depth } from './providers';

type Entry = {
  model: string;
  name: string;
  use: string;
  depth: Depth | null;
  docs: string;
  arkMapping?: boolean;
};

const QWEN = 'https://help.aliyun.com/zh/model-studio/text-generation-model/';
const DEEPSEEK = 'https://api-docs.deepseek.com/api/list-models/';
const ARK = 'https://docs.volcengine.com/docs/ark/agent-plan-personal-model-release';
const HY = 'https://cloud.tencent.com/product/tokenhub';
const KIMI = 'https://platform.kimi.com/';

export const MODEL_CATALOG: readonly Entry[] = [
  { model: GPT_ASTRA, name: 'GPT-6.2 Astra', use: '旗舰出题、汇总与评审', depth: 'low', docs: 'https://developers.openai.com/api/docs/models/gpt-6.2-astra' },
  { model: GEMINI_CARBON, name: 'Gemini 4 Carbon', use: 'Gemini 旗舰出题、汇总与评审', depth: 'low', docs: 'https://blog.google/innovation-and-ai/models-and-research/gemini-models/gemini-4-carbon-now-available/' },
  { model: GEMINI_ARGON, name: 'Gemini 4 Argon', use: '已封存实验的原裁判', depth: 'low', docs: 'https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/4-argon' },
  { model: 'dashscope/qwen4-max', name: '千问 4 Max', use: '复杂问题、质量参照', depth: 'off', docs: QWEN },
  { model: 'dashscope/qwen3.8-flash', name: '千问 3.8 Flash', use: '快速应答、成本参照', depth: 'off', docs: QWEN },
  { model: 'dashscope/qwen3.8-max', name: '千问 3.8 Max', use: '上一代旗舰对照', depth: 'off', docs: QWEN },
  { model: 'dashscope/tongyi-intent-detect-v3', name: '通义意图理解 v3', use: '仅意图分类', depth: null, docs: QWEN },
  { model: PRODUCTION_MODEL, name: 'DeepSeek V4.1 Flash', use: 'Lab 的现役问答基线', depth: 'low', docs: DEEPSEEK },
  { model: 'deepseek/deepseek-v4-pro', name: 'DeepSeek V4 Pro', use: '复杂推理与分析参照', depth: 'medium', docs: DEEPSEEK },
  { model: 'volcengine/doubao-seed-2-1-pro', name: '豆包 Seed 2.1 Pro', use: '豆包旗舰、质量参照', depth: 'off', docs: ARK },
  { model: 'volcengine/doubao-seed-2-1-lite', name: '豆包 Seed 2.1 Lite', use: '豆包轻量成本对照', depth: 'off', docs: ARK, arkMapping: true },
  { model: 'hunyuan/hy4', name: '混元 Hy4', use: '混元旗舰、复杂问题对照', depth: 'off', docs: HY },
  { model: 'hunyuan/hy4-flash', name: '混元 Hy4 Flash', use: '混元轻量速度与成本对照', depth: 'off', docs: HY },
  { model: 'hunyuan/hy3', name: '混元 Hy3', use: '上一代通用模型参照', depth: 'off', docs: HY },
  { model: 'moonshot/kimi-k2.6', name: 'Kimi K2.6', use: '通用问答与多轮对照', depth: 'off', docs: KIMI },
  { model: 'moonshot/kimi-k3.1-pro', name: 'Kimi K3.1 Pro', use: '当前旗舰与复杂任务对照', depth: null, docs: KIMI },
  { model: 'moonshot/kimi-k3.1-pro-highspeed', name: 'Kimi K3.1 Pro Highspeed', use: '当前旗舰的高速档对照', depth: null, docs: KIMI },
  { model: 'moonshot/kimi-k3', name: 'Kimi K3', use: '长上下文和复杂任务旗舰对照', depth: null, docs: KIMI },
  { model: 'moonshot/kimi-k2.7-code', name: 'Kimi K2.7 Code', use: '编程专项候选', depth: null, docs: KIMI },
];

export function catalogModelStatus(entry: Entry): string | null {
  if (!available(entry.model)) return '缺少供应商密钥';
  if (entry.arkMapping && !fakeMode() && !arkEndpoints()[splitModel(entry.model).id]) return '缺少方舟推理接入点';
  return null;
}
