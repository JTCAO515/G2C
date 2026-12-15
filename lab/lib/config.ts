// Defaults for the first seed and the loop. Contestants and judges can be changed later on the pages;
// these only fill an empty database.

import { AUTHOR_MODELS, DEEPSEEK_FLASH, EVALUATOR_POLICY, JUDGE_MODELS, QWEN_FLASH } from './model-policy.ts';
import type { Depth } from './providers';

// The live Lio. JT moved it from Qwen 3.8 Flash (no thinking) to DeepSeek Flash with thinking "low" on 2026-12-03:
// the lab had it at 94 points against 79 for Qwen Flash, for 1.2 s and CNY 0.005 more a reply. The contestant id
// stays 'lio-flash' (prompt variants and harness tests hang off it); the Qwen Flash history moved to OLD_LIVE_ID.
export const LIVE_ID = 'lio-flash';
export const PRODUCTION_MODEL = DEEPSEEK_FLASH;
export const PRODUCTION_DEPTH: Depth = 'low';
// G2C's targeted-max turns (#2439): max_tokens 9,728 = answer 1,536 + thinking 8,192, one call allowed 90 s (36a3349de).
export const TARGETED_MAX_TOKENS = 9728;
export const LIVE_LABEL = '现役 Lio（DeepSeek Flash，思考 low）';
// DeepSeek routed deepseek-flash to V4.1-Flash-1214 on 2026-12-14 without giving a time (api-docs.deepseek.com/updates).
// JT 2026-12-15: score the new model from the next Beijing midnight, so no reply before it counts as the new model.
export const MODEL_EPOCH = '2026-12-15T00:00:00+08:00';
export const MODEL_EPOCH_LABEL = 'V4.1-Flash-1214 · 12/15 起';
export const OLD_LIVE_ID = 'ref-qwen-flash';
export const OLD_LIVE_LABEL = '原现役 千问 3.8 Flash（不思考）';

/** True for the live configuration: the production model at the production thinking depth. */
export function isLive(o: { model: string; depth?: string | null }): boolean {
  return o.model === PRODUCTION_MODEL && (o.depth ?? null) === PRODUCTION_DEPTH;
}

export type ContestantSeed = {
  id: string;
  label: string;
  model: string;
  thinking: boolean;
  grp: 'prod' | 'ref';
  depth?: Depth;
  protected?: boolean;
};

// JT, 2026-12-07: only the live Lio answers. Prompt variants and harness experiments run on the same model and
// prompt family; the reference models and the format and depth trials stopped, their answers stay in the history.
export const DEFAULT_CONTESTANTS: ContestantSeed[] = [
  { id: LIVE_ID, label: LIVE_LABEL, model: PRODUCTION_MODEL, thinking: true, depth: PRODUCTION_DEPTH, grp: 'prod', protected: true },
];

export type PauseReason = { model: string; error: string; at: string };

export const DEFAULT_SETTINGS = {
  paused: false,
  // Set when the lab paused itself because a provider ran out of money; cleared when JT resumes.
  pauseReason: null as PauseReason | null,
  evaluatorPolicy: EVALUATOR_POLICY,
  // Every judge scores every answer: Claude Opus 5.5 and GPT-6.3 Astra. Each also writes an improved answer.
  judges: [...JUDGE_MODELS],
  judgesPerRound: JUDGE_MODELS.length,
  // Kept at zero: reference models and format/depth trials no longer play (fields stay for old saved settings).
  refPerRound: 0,
  trialPerRound: 0,
  // Who writes new questions and who proposes prompt changes; each call takes the next one in turn.
  generators: [...AUTHOR_MODELS],
  reflectors: [...AUTHOR_MODELS],
  dailyRounds: 100, // rounds (questions answered and judged) per day, Asia/Shanghai
  dailyCallLimit: 400, // per model per day: each judge scores every round and writes reports and questions
  qwenFlashDailyCallLimit: null as number | null, // unused since Qwen 3.8 Flash stopped answering
  // The live model answers every round with every prompt variant and harness experiment (up to five answers a
  // round, more for multi-turn questions), so it gets its own, larger limit.
  liveCallLimit: 1500,
  generatedPoolTarget: 80, // keep about this many active model-written questions
  generateEvery: 10, // write new questions every N rounds
  evolveEvery: 20, // propose a new whole prompt every N rounds
  minRoundsForChampion: 5,
  maxProdVariants: 2,
  reviewDisagreement: 18, // judge spread (0–100 points) above which a round goes to the review queue
  reviewRandomRate: 0.1,
  analysts: [...AUTHOR_MODELS],
  analystsPerReport: AUTHOR_MODELS.length,
  synthesizers: [...AUTHOR_MODELS],
  harnessEvery: 40, // write a harness report every N rounds
  harnessWindow: 150, // the evidence pack covers the last N finished rounds
  harnessTestRounds: 20, // a harness experiment stops after this many rounds paired with the live prompt
  maxHarnessTests: 3, // harness experiments playing at the same time
};
export type Settings = typeof DEFAULT_SETTINGS;

/** Effective Lab cap. An unconfigured Qwen 3.8 Flash override has no daily limit. */
export function callLimit(model: string, settings: Pick<Settings, 'dailyCallLimit'>
  & Partial<Pick<Settings, 'liveCallLimit' | 'qwenFlashDailyCallLimit'>>): number {
  if (model === QWEN_FLASH) return settings.qwenFlashDailyCallLimit ?? Number.POSITIVE_INFINITY;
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

export const ROUND_SOURCES = { real: '真实模型', fake: '模拟模型', unknown: '来源未知' } as const;
export type RoundSource = keyof typeof ROUND_SOURCES;

export function envFlag(name: string): boolean {
  return process.env[name] === '1' || process.env[name] === 'true';
}

export const TICK_BUDGET_MS = Number(process.env.LAB_TICK_BUDGET_MS || 240_000);
// The Vercel limit of the tick and harness routes (maxDuration 800 there). A round that starts before the
// budget runs out can take several model calls of up to 150 s each, so the function limit sits well above it.
export const RUN_LIMIT_MS = 800_000;
