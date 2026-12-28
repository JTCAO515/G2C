// Decision models for the "意图决策" tab: given a traveler message (and the turns before it), decide
// (1) does it need Lio's planning path, and (2) which of five intents it is.
//
// Three kinds of classifier sit side by side:
// - decision models that only decide and never write text: TypeSafe Jev (System One API) and Alibaba's
//   tongyi-intent-detect-v3 (Model Studio intent model);
// - general LLMs used as a classifier (qwen4-max is what production's intake does today, qwen3.8-flash the cheap one);
// - the repository's own code rule, precomputed in data/decision-cases.json (no call at all).
//
// Every call is made once. There is no retry anywhere here: a timeout is recorded as an error, the same rule the
// product follows (ADR-0003: once a request may have reached the model, it is not sent again).
import { callModel } from '../models';
import { DEEPSEEK_FLASH } from '../model-policy';
import { q } from '../db';
import { jevRequest, llmSystem, parseJev, parseLlm, parseTongyi, priceOf, tongyiSystem, type Intent, type JevResponse, type Turn } from './shape';

export { INTENTS, INTENT_NAMES, GATE_QUESTION, GATE_CRITERIA, priceOf, USD_CNY, type Intent, type Turn } from './shape';

export type Decision = {
  needsPlanning: boolean;
  /** Probability of "needs planning" when the model reports one (Jev); null when it only gives a label. */
  p: number | null;
  intent: Intent | null;
  confidence: number | null;
  latencyMs: number;
  inputTokens: number;
  outputTokens: number;
  costCny: number;
  raw: unknown;
};

type ClassifierDef = {
  id: string;
  name: string;
  kind: 'decision' | 'llm';
  model: string; // shown on the page and used as the usage-table key
  vendor: string;
  note: string;
  ready: () => boolean;
  run: (history: Turn[], message: string, settings: DecisionSettings) => Promise<Decision>;
};

export type DecisionSettings = {
  paused: boolean;
  jevModel: string;
  /** Jev: skip the planning path only when P(needs planning) is below this. */
  skipBelow: number;
  classifyPerTick: number;
  e2ePerTick: number;
  dailyClassifyCap: number;
  dailyE2ECap: number;
  answerModel: string;
  classifiers: string[];
};

export const DEFAULT_DECISION_SETTINGS: DecisionSettings = {
  paused: false,
  jevModel: 'jev-1.14.0', // pinned: the alias jev-latest moves when a release ships
  skipBelow: 0.3,
  classifyPerTick: 12,
  e2ePerTick: 1,
  dailyClassifyCap: 400,
  dailyE2ECap: 24,
  answerModel: DEEPSEEK_FLASH,
  classifiers: [],
};

const SECRET = /(sk-|Bearer\s+)[\w.*-]{6,}/g;
const clean = (s: string) => s.replace(SECRET, '$1…').slice(0, 500);

function today(): string {
  return new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' });
}

/** Same usage table as every other model call, so the settings page shows these calls and costs too. */
async function recordUsage(model: string, ok: boolean, inputTokens: number, outputTokens: number) {
  await q(
    `insert into usage (day, model, calls, failures, input_tokens, output_tokens) values ($1,$2,1,$3,$4,$5)
     on conflict (day, model) do update set calls = usage.calls + 1, failures = usage.failures + excluded.failures,
       input_tokens = usage.input_tokens + excluded.input_tokens, output_tokens = usage.output_tokens + excluded.output_tokens`,
    [today(), model, ok ? 0 : 1, inputTokens, outputTokens],
  );
}

// ---------- TypeSafe Jev ----------
const TYPESAFE_DISABLED = true;
async function runJev(history: Turn[], message: string, settings: DecisionSettings): Promise<Decision> {
  // Strictly locked 5-provider whitelist: TypeSafe is outside ACTIVE_PROVIDERS. Refuse directly here as well.
  if (TYPESAFE_DISABLED) throw new Error('Lab 已停用 TypeSafe Jev，不再调用非 5 家白名单供应商');
  const key = process.env.TYPESAFE_API_KEY;
  if (!key) throw new Error('没有 TYPESAFE_API_KEY');
  const usageKey = `typesafe/${settings.jevModel}`;
  const started = Date.now();
  try {
    const response = await fetch(process.env.TYPESAFE_BASE_URL || 'https://api.typesafe.ai/v1/systemone', {
      method: 'POST',
      headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
      body: JSON.stringify(jevRequest(history, message, settings.jevModel)),
      signal: AbortSignal.timeout(30_000),
    });
    const latencyMs = Date.now() - started;
    const text = await response.text();
    if (!response.ok) throw new Error(`HTTP ${response.status}: ${text.slice(0, 300)}`);
    const body = JSON.parse(text) as JevResponse;
    const parsed = parseJev(body, settings.skipBelow);
    const inputTokens = body.usage?.input_tokens ?? 0;
    const outputTokens = body.usage?.output_tokens ?? 0;
    await recordUsage(usageKey, true, inputTokens, outputTokens);
    return { ...parsed, latencyMs, inputTokens, outputTokens, costCny: priceOf(usageKey, inputTokens, 0), raw: body };
  } catch (error) {
    await recordUsage(usageKey, false, 0, 0);
    throw new Error(clean(error instanceof Error ? error.message : String(error)));
  }
}

// ---------- Alibaba tongyi-intent-detect-v3 ----------
const ALIYUN_DISABLED = true;
async function runTongyi(history: Turn[], message: string): Promise<Decision> {
  // 12-11 (JT): the lab no longer calls Aliyun. This direct fetch bypasses modelAllowed, so refuse here too.
  if (ALIYUN_DISABLED) throw new Error('Lab 已停用阿里云（12-11 起），通义意图模型不再调用');
  const key = process.env.DASHSCOPE_API_KEY;
  if (!key) throw new Error('没有 DASHSCOPE_API_KEY');
  const model = 'dashscope/tongyi-intent-detect-v3';
  const base = process.env.DASHSCOPE_BASE_URL || 'https://dashscope.aliyuncs.com/compatible-mode/v1';
  const started = Date.now();
  try {
    const response = await fetch(`${base}/chat/completions`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({
        model: 'tongyi-intent-detect-v3',
        messages: [{ role: 'system', content: tongyiSystem() }, ...history, { role: 'user', content: message }],
      }),
      signal: AbortSignal.timeout(30_000),
    });
    const latencyMs = Date.now() - started;
    const text = await response.text();
    if (!response.ok) throw new Error(`HTTP ${response.status}: ${text.slice(0, 300)}`);
    const body = JSON.parse(text) as { choices?: { message?: { content?: string } }[]; usage?: { prompt_tokens?: number; completion_tokens?: number } };
    const content = body.choices?.[0]?.message?.content ?? '';
    const intent = parseTongyi(content);
    if (!intent) throw new Error(`不是标签：${content.slice(0, 80)}`);
    const inputTokens = body.usage?.prompt_tokens ?? 0;
    const outputTokens = body.usage?.completion_tokens ?? 0;
    await recordUsage(model, true, inputTokens, outputTokens);
    return { needsPlanning: intent === 'plan', p: null, intent, confidence: null, latencyMs, inputTokens, outputTokens,
      costCny: priceOf(model, inputTokens, outputTokens), raw: content };
  } catch (error) {
    await recordUsage(model, false, 0, 0);
    throw new Error(clean(error instanceof Error ? error.message : String(error)));
  }
}

// ---------- a general LLM as the classifier ----------
function llmClassifier(model: string) {
  return async (history: Turn[], message: string): Promise<Decision> => {
    const transcript = history.map((t) => `${t.role === 'user' ? 'Traveler' : 'Lio'}: ${t.content}`).join('\n');
    const reply = await callModel({
      model, thinking: false, purpose: 'classify', maxOutputTokens: 200, timeoutMs: 60_000,
      system: llmSystem(),
      messages: [{ role: 'user', content: (transcript ? `Earlier turns:\n${transcript}\n\n` : '') + `Last traveler message:\n${message}` }],
    });
    const parsed = parseLlm(reply.text);
    return { ...parsed, p: null, confidence: null, latencyMs: reply.latencyMs, inputTokens: reply.inputTokens,
      outputTokens: reply.outputTokens, costCny: priceOf(model, reply.inputTokens, reply.outputTokens), raw: reply.text.slice(0, 400) };
  };
}

export const CLASSIFIERS: ClassifierDef[] = [
  {
    id: 'jev', name: 'Jev（TypeSafe 决策模型）', kind: 'decision', model: 'typesafe/jev-1.14.0', vendor: 'typesafe',
    note: '历史实验，当前已停用。',
    ready: () => false, run: runJev,
  },
  {
    id: 'tongyi-intent', name: '通义意图理解 tongyi-intent-detect-v3', kind: 'decision', model: 'dashscope/tongyi-intent-detect-v3', vendor: 'dashscope',
    note: '百炼意图模型，单字母标签模式；北京端点，与 Lio 同一家',
    ready: () => false, run: (h, m) => runTongyi(h, m),
  },
  {
    id: 'qwen4-max', name: '千问 4 Max 当分类器', kind: 'llm', model: 'dashscope/qwen4-max', vendor: 'dashscope',
    note: '不用决策模型：主模型自己判，相当于产品现在的 intake 做法',
    ready: () => false, run: llmClassifier('dashscope/qwen4-max'),
  },
  {
    id: 'qwen-flash', name: '千问 3.8 Flash 当分类器', kind: 'llm', model: 'dashscope/qwen3.8-flash', vendor: 'dashscope',
    note: '便宜的通用模型做分类，对照“小模型是不是一定要专用”。历史实验，12-11 起 Lab 不再调用阿里云。',
    ready: () => false, run: llmClassifier('dashscope/qwen3.8-flash'),
  },
];

export function classifier(id: string): ClassifierDef | undefined {
  return CLASSIFIERS.find((c) => c.id === id);
}

