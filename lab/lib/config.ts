// Defaults for the first seed and the loop. Contestants and judges can be changed later on the pages;
// these only fill an empty database.

export const PRODUCTION_MODEL = 'dashscope/qwen3.8-flash';

export type ContestantSeed = {
  id: string;
  label: string;
  model: string;
  thinking: boolean;
  grp: 'prod' | 'ref';
  protected?: boolean;
};

// prod: the model Lio runs on today; its prompt is what the loop evolves.
// ref: other models with the same baseline prompt, to show the ceiling and supply good examples.
// Six providers, each called directly with its own key (lib/providers.ts). Several models of one provider
// are separate contestants. IDs checked against each provider's docs on 2026-12-01; a wrong or retired ID
// shows up on the settings page as failures and can be changed on the contestants page.
export const DEFAULT_CONTESTANTS: ContestantSeed[] = [
  { id: 'lio-flash', label: '现役 Lio（千问 3.8 Flash，不思考）', model: PRODUCTION_MODEL, thinking: false, grp: 'prod', protected: true },
  // Same model with thinking on: in the reference group, because it answers whether thinking alone is worth
  // its latency; the prompt evolution stays on the configuration production actually runs.
  { id: 'lio-flash-think', label: '千问 3.8 Flash 开思考', model: PRODUCTION_MODEL, thinking: true, grp: 'ref' },
  { id: 'ref-qwen-max', label: '千问 4 Max', model: 'dashscope/qwen4-max', thinking: false, grp: 'ref' },
  { id: 'ref-deepseek-pro', label: 'DeepSeek V4 Pro', model: 'deepseek/deepseek-v4-pro', thinking: false, grp: 'ref' },
  { id: 'ref-deepseek-flash', label: 'DeepSeek Flash', model: 'deepseek/deepseek-flash', thinking: false, grp: 'ref' },
  { id: 'ref-doubao-pro', label: '豆包 Seed 2.1 Pro', model: 'volcengine/doubao-seed-2-1-pro', thinking: false, grp: 'ref' },
  { id: 'ref-doubao-lite', label: '豆包 Seed 2.1 Lite', model: 'volcengine/doubao-seed-2-1-lite', thinking: false, grp: 'ref' },
  { id: 'ref-glm', label: '智谱 GLM-5.3', model: 'zhipu/glm-5.3', thinking: false, grp: 'ref' },
  { id: 'ref-glm-flash', label: '智谱 GLM-5.3 Flash', model: 'zhipu/glm-5.3-flash', thinking: false, grp: 'ref' },
  { id: 'ref-gpt-astra', label: 'ChatGPT（GPT-6.2 Astra）', model: 'openai/gpt-6.2-astra', thinking: false, grp: 'ref' },
  { id: 'ref-gpt-sol', label: 'ChatGPT（GPT-6.2 Sol）', model: 'openai/gpt-6.2-sol', thinking: false, grp: 'ref' },
  { id: 'ref-gemini', label: 'Gemini 4 Argon', model: 'google/gemini-4-argon', thinking: false, grp: 'ref' },
  { id: 'ref-gemini-flash', label: 'Gemini 3.5 Flash', model: 'google/gemini-3.5-flash', thinking: false, grp: 'ref' },
];

export const DEFAULT_SETTINGS = {
  paused: false,
  // The jury pool. Each round draws judgesPerRound of them from different providers, and a judge never scores
  // an answer from its own provider, so every provider both answers and judges the others.
  judges: [
    'openai/gpt-6.2-astra', 'google/gemini-4-argon', 'deepseek/deepseek-v4-pro', 'dashscope/qwen4-max',
    'zhipu/glm-5.3', 'volcengine/doubao-seed-2-1-pro',
  ],
  judgesPerRound: 3,
  // Reference contestants per round (the production group always plays); the ones that played least go first.
  refPerRound: 6,
  // Format and thinking-depth trials (lib/trials.ts) per round, least-played first; each brings its baseline along.
  trialPerRound: 2,
  // Who writes new questions and who proposes prompt changes; each call takes the next one in turn.
  generators: ['openai/gpt-6.2-astra', 'google/gemini-4-argon', 'deepseek/deepseek-v4-pro', 'zhipu/glm-5.3', 'dashscope/qwen4-max', 'volcengine/doubao-seed-2-1-pro'],
  reflectors: ['openai/gpt-6.2-astra', 'google/gemini-4-argon', 'deepseek/deepseek-v4-pro', 'dashscope/qwen4-max'],
  dailyCallLimit: 600, // per model per day (Asia/Shanghai)
  // The production model plays every round with every production prompt variant and harness test (often ten or
  // more answers a round), so the shared limit ran out by early morning and the live Lio stopped playing for the
  // rest of the day. It is also the cheapest model (about CNY 0.0014 a reply), so it gets its own, larger limit.
  liveCallLimit: 5000,
  generatedPoolTarget: 80, // keep about this many active model-written questions
  generateEvery: 6, // write new questions every N rounds
  evolveEvery: 8, // propose a new prompt every N rounds
  minRoundsForChampion: 5,
  maxProdVariants: 3,
  reviewDisagreement: 18, // judge spread (0–100 points) above which a round goes to the review queue
  reviewRandomRate: 0.1,
  // Harness reports: analysts (three from different vendors) each propose changes from the evidence pack;
  // one synthesizer, from another vendor when possible, merges them into the report.
  analysts: ['openai/gpt-6.2-astra', 'google/gemini-4-argon', 'deepseek/deepseek-v4-pro', 'dashscope/qwen4-max', 'zhipu/glm-5.3'],
  analystsPerReport: 3,
  synthesizers: ['openai/gpt-6.2-astra', 'google/gemini-4-argon', 'zhipu/glm-5.3', 'deepseek/deepseek-v4-pro'],
  harnessEvery: 40, // write a harness report every N rounds
  harnessWindow: 150, // the evidence pack covers the last N finished rounds
  harnessTestRounds: 20, // a prompt-block test stops after this many rounds paired with the live prompt
  maxHarnessTests: 3, // prompt-block tests playing at the same time
};
export type Settings = typeof DEFAULT_SETTINGS;

/** Daily call limit for one model: the production model has its own (never lower than the shared one). */
export function callLimit(model: string, settings: Pick<Settings, 'dailyCallLimit'> & { liveCallLimit?: number }): number {
  return model === PRODUCTION_MODEL ? Math.max(settings.liveCallLimit ?? 0, settings.dailyCallLimit) : settings.dailyCallLimit;
}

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
// The Vercel limit of the tick and harness routes (maxDuration 800 there). A round that starts before the
// budget runs out can take several model calls of up to 150 s each, so the function limit sits well above it.
export const RUN_LIMIT_MS = 800_000;
