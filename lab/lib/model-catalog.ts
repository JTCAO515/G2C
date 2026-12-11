import { CLAUDE_SONNET, GPT_SOL, QWEN_MAX } from './model-policy';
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

export const MODEL_CATALOG: readonly Entry[] = [
  { model: PRODUCTION_MODEL, name: 'DeepSeek V4.1 Flash', use: '唯一答题模型（现役，思考 low）', depth: 'low', docs: DEEPSEEK },
  { model: CLAUDE_SONNET, name: 'Claude Sonnet 5.5', use: '评委、出题、提示词和 Harness 分析', depth: 'medium', docs: 'https://platform.claude.com/docs/en/about-claude/models/overview' },
  { model: QWEN_MAX, name: '千问 4 Max', use: '出题、提示词和 Harness 分析（不当评委）', depth: 'off', docs: QWEN },
  { model: GPT_SOL, name: 'GPT-6.2 Sol', use: '评委（只打分和写优化答案）', depth: 'low', docs: 'https://developers.openai.com/api/docs/models/gpt-6.2-sol' },
];

export function catalogModelStatus(entry: Entry): string | null {
  if (!(['answer', 'judge', 'author'] as const).some((role) => available(entry.model, role))) return '缺少供应商密钥';
  if (entry.arkMapping && !fakeMode() && !arkEndpoints()[splitModel(entry.model).id]) return '缺少方舟推理接入点';
  return null;
}
