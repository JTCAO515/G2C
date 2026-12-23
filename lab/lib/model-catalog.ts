import { DEEPSEEK_PRO, GEMINI_ARGON, GEMINI_CARBON, GPT_ASTRA_63, GPT_SOL, HY4, HY4_FLASH, QWEN_FLASH, QWEN_MAX } from './model-policy';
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

const DEEPSEEK = 'https://api-docs.deepseek.com/api/list-models/';
const OPENAI = 'https://developers.openai.com/api/docs/models';
const GOOGLE = 'https://ai.google.dev/gemini-api/docs/models';
const DASHSCOPE = 'https://help.aliyun.com/zh/model-studio/';
const HUNYUAN = 'https://cloud.tencent.com/product/tokenhub';

export const MODEL_CATALOG: readonly Entry[] = [
  { model: PRODUCTION_MODEL, name: 'DeepSeek V4.1 Flash', use: '唯一答题模型（现役，思考 low，不可替补）', depth: 'low', docs: DEEPSEEK },
  { model: GPT_ASTRA_63, name: 'GPT-6.3 Astra', use: '首选主裁判、报告独立复核、作者顺位 #2', depth: 'low', docs: `${OPENAI}/gpt-6.3-astra` },
  { model: GEMINI_ARGON, name: 'Gemini 4 Argon', use: '主裁判顺位 #2、首选作者/反思/Harness/ELI5、复核顺位 #2', depth: 'medium', docs: GOOGLE },
  { model: QWEN_MAX, name: 'Qwen 4 Max', use: '主裁判/作者/复核兜底（欧美之后，共享线上额度）', depth: 'off', docs: DASHSCOPE },
  { model: HY4, name: 'Tencent Hunyuan HY4', use: '主裁判/作者/复核兜底', depth: 'off', docs: HUNYUAN },
  { model: DEEPSEEK_PRO, name: 'DeepSeek V4 Pro', use: '作者顺位 #5 兜底', depth: 'medium', docs: DEEPSEEK },
  { model: GEMINI_CARBON, name: 'Gemini 4 Carbon', use: '50 题初筛裁判首选', depth: 'low', docs: GOOGLE },
  { model: GPT_SOL, name: 'GPT-6.2 Sol', use: '50 题初筛裁判顺位 #2', depth: 'low', docs: `${OPENAI}/gpt-6.2-sol` },
  { model: HY4_FLASH, name: 'Hunyuan HY4 Flash', use: '50 题初筛裁判顺位 #3', depth: 'off', docs: HUNYUAN },
  { model: QWEN_FLASH, name: 'Qwen 3.8 Flash', use: '50 题初筛裁判顺位 #4（兜底）', depth: 'off', docs: DASHSCOPE },
];

export function catalogModelStatus(entry: Entry): string | null {
  if (!(['answer', 'judge', 'author', 'report_review'] as const).some((role) => available(entry.model, role))) return '缺少供应商密钥';
  if (entry.arkMapping && !fakeMode() && !arkEndpoints()[splitModel(entry.model).id]) return '缺少方舟推理接入点';
  return null;
}
