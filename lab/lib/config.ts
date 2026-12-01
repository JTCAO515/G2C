// Defaults for the first seed and the loop. Contestants and judges can be changed later on the pages;
// these only fill an empty database.

export const PRODUCTION_MODEL = 'alibaba/qwen3.8-flash';

export type ContestantSeed = {
  id: string;
  label: string;
  model: string;
  thinking: boolean;
  grp: 'prod' | 'ref';
  protected?: boolean;
};

// prod: the model Lio runs on today; its prompt is what the loop evolves.
// ref: stronger models with the same baseline prompt, to show the ceiling and supply good examples.
// All of these go through the Vercel AI Gateway with one key. Model IDs checked against the gateway
// catalog on 2026-12-01; any of them can be changed or added on the contestants page.
export const DEFAULT_CONTESTANTS: ContestantSeed[] = [
  { id: 'lio-flash', label: '现役 Lio（千问 flash，不思考）', model: PRODUCTION_MODEL, thinking: false, grp: 'prod', protected: true },
  // Same model with thinking on: in the reference group, because it answers whether thinking alone is worth
  // its latency; the prompt evolution stays on the configuration production actually runs.
  { id: 'lio-flash-think', label: '千问 flash 开思考', model: PRODUCTION_MODEL, thinking: true, grp: 'ref' },
  { id: 'ref-qwen-max', label: '千问 4 Max', model: 'alibaba/qwen4-max', thinking: false, grp: 'ref' },
  { id: 'ref-deepseek', label: 'DeepSeek V4 Pro', model: 'deepseek/deepseek-v4-pro', thinking: false, grp: 'ref' },
  { id: 'ref-glm', label: '智谱 GLM-5.3', model: 'zai/glm-5.3', thinking: false, grp: 'ref' },
  { id: 'ref-doubao', label: '豆包 Seed 2.1', model: 'bytedance/seed-2.1-turbo', thinking: false, grp: 'ref' },
  { id: 'ref-kimi', label: 'Kimi K3', model: 'moonshotai/kimi-k3', thinking: false, grp: 'ref' },
  { id: 'ref-minimax', label: 'MiniMax M3', model: 'minimax/minimax-m3', thinking: false, grp: 'ref' },
  { id: 'ref-gpt', label: 'ChatGPT（GPT-6）', model: 'openai/gpt-6-astra', thinking: false, grp: 'ref' },
  { id: 'ref-claude', label: 'Claude Opus 5.5', model: 'anthropic/claude-opus-5.5', thinking: false, grp: 'ref' },
  { id: 'ref-gemini', label: 'Gemini 4', model: 'google/gemini-4-neon', thinking: false, grp: 'ref' },
  { id: 'ref-grok', label: 'Grok 4.7', model: 'spacexai/grok-4.7', thinking: false, grp: 'ref' },
];

export const DEFAULT_SETTINGS = {
  paused: false,
  // The jury pool. Each round draws judgesPerRound of them from different vendors, and a judge never scores
  // an answer from its own vendor, so every model both answers and judges the others.
  judges: [
    'anthropic/claude-opus-5.5', 'openai/gpt-6-astra', 'google/gemini-4-neon', 'deepseek/deepseek-v4-pro',
    'alibaba/qwen4-max', 'zai/glm-5.3', 'moonshotai/kimi-k3',
  ],
  judgesPerRound: 3,
  // Reference contestants per round (the production group always plays); the ones that played least go first.
  refPerRound: 6,
  // Who writes new questions and who proposes prompt changes; each call takes the next one in turn.
  generators: ['anthropic/claude-opus-5.5', 'openai/gpt-6-astra', 'deepseek/deepseek-v4-pro', 'google/gemini-4-neon', 'zai/glm-5.3', 'alibaba/qwen4-max'],
  reflectors: ['anthropic/claude-opus-5.5', 'openai/gpt-6-astra', 'google/gemini-4-neon', 'deepseek/deepseek-v4-pro', 'moonshotai/kimi-k3'],
  dailyCallLimit: 600, // per model per day (Asia/Shanghai)
  generatedPoolTarget: 80, // keep about this many active model-written questions
  generateEvery: 6, // write new questions every N rounds
  evolveEvery: 8, // propose a new prompt every N rounds
  minRoundsForChampion: 5,
  maxProdVariants: 3,
  reviewDisagreement: 18, // judge spread (0–100 points) above which a round goes to the review queue
  reviewRandomRate: 0.1,
};
export type Settings = typeof DEFAULT_SETTINGS;

export const SCENARIOS: Record<string, string> = {
  planning: '行程规划',
  practical: '实用办事',
  recommendation: '推荐比较',
  emergency: '紧急求助',
  chat: '闲聊咨询',
  greeting: '问候',
  followup: '多轮追问',
};

// Subjects the workbench will train. Only dialogue runs in this version; the rest show on the page as planned.
export const SUBJECTS = [
  { id: 'dialogue', name: '对话问答', status: 'running' },
  { id: 'tools', name: '工具调用', status: 'planned' },
  { id: 'intake', name: '意图解析与任务识别', status: 'planned' },
  { id: 'translation', name: '文字翻译', status: 'planned' },
  { id: 'itinerary', name: '行程规划（含校验器）', status: 'planned' },
  { id: 'knowledge', name: '知识问答与记忆', status: 'planned' },
] as const;

export function envFlag(name: string): boolean {
  return process.env[name] === '1' || process.env[name] === 'true';
}

export const TICK_BUDGET_MS = Number(process.env.LAB_TICK_BUDGET_MS || 240_000);
