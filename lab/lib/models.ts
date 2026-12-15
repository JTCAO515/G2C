// Every model call goes through here: the daily cap, the failure breaker and the usage counter apply to all
// of them. Models are "<provider>/<model id>" and go straight to that provider with its own key (providers.ts).
import Anthropic from '@anthropic-ai/sdk';
import { APICallError, generateText, streamText, type LanguageModelUsage, type ModelMessage } from 'ai';
import { modelRole, permitted, REPORT_REVIEWERS, type ModelRole } from './model-policy';
import { callLimit, envFlag } from './config';
import { languageModel, modelAllowed, providerReady, providerStatus, splitModel, type Depth } from './providers';
import { getSettings, logEvent, q, saveSettings } from './db';
import { fakeReply, type Purpose } from './fake';
import { repairJson } from './json-repair';
import { billingBlocked } from './billing';

export { billingBlocked };

export type CallInput = {
  model: string;
  system: string;
  messages: ModelMessage[];
  thinking?: boolean; // undefined: the model's own default
  depth?: Depth | null; // thinking depth trial; wins over `thinking` when set
  maxOutputTokens?: number;
  maxTotalTokens?: number; // the whole max_tokens, thinking included, with no reasoning headroom added (product parity)
  timeoutMs?: number; // default 150 s; harness analysis gets longer, it runs in its own 800 s function
  /** Claude only: SDK retries on 429/5xx (client default 2); 0 where one attempt must fit a fixed time budget. */
  maxRetries?: number;
  allowEmpty?: boolean; // return an empty reply instead of throwing, so the caller can apply G2C's max-turn retry
  purpose: Purpose;
  context?: unknown; // only read by the fake models
};

export type CallResult = {
  text: string; inputTokens: number; outputTokens: number; latencyMs: number;
  firstTokenMs: number | null; // until the first answer text arrived; only measured for streamed calls (answers)
  reasoningTokens: number; // part of outputTokens
  cachedTokens: number;
  finishReason: string | null; // part of inputTokens
  servedModel?: string | null; // the model id the provider says answered, e.g. after deepseek-flash moved to a new snapshot
  // DeepSeek answers with the alias it was asked for ("deepseek-flash"); its system_fingerprint is what changes with a new
  // deployment, so it is the only sign in the reply of which snapshot answered.
  fingerprint?: string | null;
};

export class ModelUnavailable extends Error {}

export const vendorOf = (model: string) => model.split('/')[0];

/** In fake mode every model is available; otherwise only those whose provider key is set. */
export function available(model: string, role: ModelRole = 'answer'): boolean {
  return permitted(model, role) && modelAllowed(model) && (fakeMode() || providerReady(model));
}

export function fakeMode(): boolean {
  return envFlag('LAB_FAKE_MODELS');
}

export function roundMode(): 'fake' | 'real' {
  return fakeMode() ? 'fake' : 'real';
}

export function keyStatus() {
  const providers = providerStatus();
  return { providers, anyReady: providers.some((p) => p.ready), fake: fakeMode() };
}

function today(): string {
  return new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' });
}

/** Calls each model has made today (Asia/Shanghai), for callers that want to stay under the daily limit. */
export async function callsToday(): Promise<Map<string, number>> {
  const rows = await q<{ model: string; calls: number }>(`select model, calls from usage where day = $1`, [today()]);
  return new Map(rows.map((r) => [r.model, Number(r.calls)]));
}

/** Models paused after repeated failures (no balance, not activated, timeouts) until their pause ends. */
export async function pausedModels(): Promise<Set<string>> {
  const rows = await q<{ model: string }>(`select model from model_health where disabled_until > now()`);
  return new Set(rows.map((r) => r.model));
}

/** Prefer a ready flagship from a different vendor than the report's author. */
export async function pickReportReviewer(avoidVendor?: string): Promise<string | null> {
  const [settings, used, paused] = await Promise.all([getSettings(), callsToday(), pausedModels()]);
  const ready = REPORT_REVIEWERS.filter((model) => available(model, 'report_review') && !paused.has(model)
    && (used.get(model) ?? 0) < callLimit(model, settings));
  return ready.find((model) => vendorOf(model) !== avoidVendor) ?? ready[0] ?? null;
}

async function admit(model: string) {
  const settings = await getSettings();
  const health = (await q<{ disabled_until: string | null }>(`select disabled_until from model_health where model = $1`, [model]))[0];
  if (health?.disabled_until && new Date(health.disabled_until) > new Date()) {
    throw new ModelUnavailable(`${model} 连续失败，暂停到 ${new Date(health.disabled_until).toLocaleTimeString('zh-CN', { timeZone: 'Asia/Shanghai' })}`);
  }
  const day = today();
  const limit = callLimit(model, settings);
  if (limit !== Number.POSITIVE_INFINITY && !Number.isSafeInteger(limit)) {
    throw new ModelUnavailable(`${model} 的每日调用上限配置无效`);
  }
  const reserved = await q(
    `insert into usage (day, model, calls)
     select $1::date, $2::text, 1 where $3::int is null or $3 > 0
     on conflict (day, model) do update set calls = usage.calls + 1
     where $3::int is null or usage.calls < $3
     returning calls`,
    [day, model, limit === Number.POSITIVE_INFINITY ? null : limit],
  );
  if (!reserved.length) throw new ModelUnavailable(`${model} 今天已达 ${limit} 次上限`);
  return day;
}

/** JT, 2026-12-07: when any provider runs out of money the whole lab stops, and the overview says why. Rounds that
 * kept playing against an empty account only filled the score windows with failures (2026-12-05 to 12-07). */
async function pauseForBilling(model: string, error: string) {
  const settings = await getSettings();
  if (settings.paused) return;
  await saveSettings({ paused: true, pauseReason: { model, error: error.slice(0, 300), at: new Date().toISOString() } });
  await logEvent('error', `${model} 余额不足或欠费，Lab 已自动暂停：${error.slice(0, 200)}`);
}

async function record(day: string, model: string, ok: boolean, inputTokens = 0, outputTokens = 0, error?: string) {
  await q(
    `update usage set failures = failures + $3, input_tokens = input_tokens + $4, output_tokens = output_tokens + $5
     where day = $1 and model = $2`,
    [day, model, ok ? 0 : 1, inputTokens, outputTokens],
  );
  if (ok) {
    await q(`insert into model_health (model, consecutive_failures) values ($1, 0)
             on conflict (model) do update set consecutive_failures = 0, disabled_until = null`, [model]);
  } else {
    // A provider-confirmed billing interruption cannot recover through immediate reruns.
    const blocked = billingBlocked(error);
    if (blocked) await pauseForBilling(model, error ?? '');
    await q(
      `insert into model_health (model, consecutive_failures, last_error, disabled_until)
       values ($1, 1, $2, case when $3::boolean then now() + interval '1 hour' end)
       on conflict (model) do update set consecutive_failures = model_health.consecutive_failures + 1, last_error = $2,
         disabled_until = case when $3::boolean or model_health.consecutive_failures + 1 >= 5
           then now() + interval '1 hour' else model_health.disabled_until end`,
      [model, (error ?? '').slice(0, 500), blocked],
    );
  }
}

export async function callModel(input: CallInput): Promise<CallResult> {
  if (!available(input.model, modelRole(input.purpose))) throw new ModelUnavailable(`模型未启用或未配置密钥：${input.model}`);
  const day = await admit(input.model);
  const started = Date.now();
  let result: CallResult;
  try {
    if (fakeMode()) {
      const text = await fakeReply(input);
      const latencyMs = Date.now() - started;
      result = {
        // Rough token counts so cost and speed pages have something to show; not real usage.
        text, inputTokens: Math.round((input.system.length + JSON.stringify(input.messages).length) / 3),
        outputTokens: Math.round(text.length / 2), latencyMs, reasoningTokens: 0, cachedTokens: 0, finishReason: null,
        firstTokenMs: input.purpose === 'answer' ? Math.round(latencyMs * 0.3) : null,
      };
    } else if (splitModel(input.model).provider?.id === 'anthropic') {
      result = await callClaude(input, started);
    } else {
      const chosen = languageModel(input.model, input.thinking, input.depth);
      const maxOutputTokens = input.maxTotalTokens ?? (input.maxOutputTokens ?? 4096) + chosen.reasoningHeadroom;
      const request = {
        model: chosen.model,
        system: input.system,
        messages: input.messages,
        maxOutputTokens,
        ...(chosen.reasoning ? { reasoning: chosen.reasoning } : {}),
        ...(chosen.providerOptions ? { providerOptions: chosen.providerOptions } : {}),
        abortSignal: AbortSignal.timeout(input.timeoutMs ?? 150_000),
      };
      let text: string, usage: LanguageModelUsage, finish: string, firstTokenMs: number | null = null, servedModel: string | null = null,
        fingerprint: string | null = null;
      if (input.purpose === 'answer') {
        // Answers stream, as the App's do, so the time to the first character is measured, not only the total.
        const stream = streamText({ ...request, includeRawChunks: true, onError: () => {} });
        text = '';
        for await (const part of stream.fullStream) {
          if (part.type === 'text-delta') {
            if (firstTokenMs === null && part.text.trim()) firstTokenMs = Date.now() - started;
            text += part.text;
          } else if (part.type === 'raw') {
            const value = (part.rawValue as { system_fingerprint?: unknown } | null)?.system_fingerprint;
            if (fingerprint === null && typeof value === 'string' && value) fingerprint = value.slice(0, 120);
          } else if (part.type === 'error') {
            throw part.error;
          }
        }
        [usage, finish] = await Promise.all([stream.usage, stream.finishReason]);
        servedModel = (await stream.finalStep).response?.modelId ?? null;
      } else {
        const response = await generateText(request);
        text = response.text; usage = response.usage; finish = response.finishReason;
        servedModel = response.response?.modelId ?? null;
        const body = response.response?.body as { system_fingerprint?: unknown } | undefined;
        if (typeof body?.system_fingerprint === 'string' && body.system_fingerprint) fingerprint = body.system_fingerprint.slice(0, 120);
      }
      if (!text.trim() && !input.allowEmpty) {
        throw new Error(`empty reply (finish: ${finish}, ${usage.outputTokens ?? '?'} of ${maxOutputTokens} output tokens)`);
      }
      result = {
        text,
        inputTokens: usage.inputTokens ?? 0,
        outputTokens: usage.outputTokens ?? 0,
        latencyMs: Date.now() - started,
        finishReason: finish,
        firstTokenMs,
        reasoningTokens: usage.outputTokenDetails?.reasoningTokens ?? 0,
        cachedTokens: usage.inputTokenDetails?.cacheReadTokens ?? 0,
        servedModel,
        fingerprint,
      };
    }
    if (!result.text.trim() && !input.allowEmpty) throw new Error('empty reply');
  } catch (error) {
    const message = describeError(error);
    console.error(`[model] ${input.model} ${input.purpose} failed: ${message}`);
    await record(day, input.model, false, 0, 0, message);
    throw error;
  }
  await record(day, input.model, true, result.inputTokens, result.outputTokens);
  return result;
}

// ---------- Claude ----------
let claudeClient: Anthropic | undefined;
function claude(): Anthropic {
  // Reads ANTHROPIC_API_KEY; the SDK retries 429 and 5xx itself.
  claudeClient ??= new Anthropic({ baseURL: process.env.ANTHROPIC_BASE_URL || undefined, maxRetries: 2 });
  return claudeClient;
}

const CLAUDE_EFFORT: Partial<Record<Purpose, 'low' | 'medium' | 'high'>> = {
  judge: 'medium', generate: 'medium', report_review: 'medium', reflect: 'high', analyze: 'high', synthesize: 'high',
};
// Thinking tokens count against max_tokens, so every call gets this much room on top of the visible reply.
const CLAUDE_THINKING_ROOM = 16_000;

async function callClaude(input: CallInput, started: number): Promise<CallResult> {
  const { id } = splitModel(input.model);
  const maxTokens = (input.maxOutputTokens ?? 4096) + CLAUDE_THINKING_ROOM;
  // Streamed, so a long analysis never hits the HTTP timeout; finalMessage() collects the whole reply.
  const stream = claude().beta.messages.stream({
    model: id,
    max_tokens: maxTokens,
    system: input.system,
    messages: input.messages.map((m) => ({
      role: m.role === 'assistant' ? 'assistant' as const : 'user' as const,
      content: typeof m.content === 'string' ? m.content : JSON.stringify(m.content),
    })),
    thinking: { type: 'adaptive' },
    output_config: { effort: CLAUDE_EFFORT[input.purpose] ?? 'medium' },
  }, { timeout: input.timeoutMs ?? 150_000, ...(input.maxRetries !== undefined ? { maxRetries: input.maxRetries } : {}) });
  const message = await stream.finalMessage();
  if (message.stop_reason === 'refusal') throw new Error('Claude 拒绝回答（refusal），兜底模型也没有接手');
  const text = message.content.flatMap((block) => (block.type === 'text' ? [block.text] : [])).join('');
  const usage = message.usage;
  const cached = usage.cache_read_input_tokens ?? 0;
  return {
    text,
    inputTokens: usage.input_tokens + cached + (usage.cache_creation_input_tokens ?? 0),
    outputTokens: usage.output_tokens,
    latencyMs: Date.now() - started,
    firstTokenMs: null,
    reasoningTokens: 0,
    cachedTokens: cached,
    finishReason: message.stop_reason === 'max_tokens' ? 'length' : message.stop_reason,
  };
}

/** The HTTP status and the provider's own error code, so a failure says why (bad key, no access, quota, region…). */
export function describeError(error: unknown): string {
  let message = error instanceof Error ? error.message : String(error);
  if (error instanceof Anthropic.APIError) {
    const body = error.error as { error?: { type?: string } } | undefined;
    message = `HTTP ${error.status ?? '?'}${body?.error?.type ? ` ${body.error.type}` : ''}: ${message}`;
  } else if (APICallError.isInstance(error)) {
    let code = '';
    try {
      // Google sends a numeric code with a status string ({code: 400, status: 'INVALID_ARGUMENT'}).
      const body = JSON.parse(error.responseBody ?? '') as { error?: { code?: string | number; type?: string; status?: string } };
      code = String(body.error?.code || body.error?.type || '');
      if (body.error?.status) code = code ? `${code} ${body.error.status}` : body.error.status;
    } catch {
      // not JSON
    }
    message = `HTTP ${error.statusCode ?? '?'}${code ? ` ${code}` : ''}: ${message}`;
    if (code.startsWith('InvalidEndpointOrModel')) message = `${message}（火山方舟要用推理接入点：在 ARK_ENDPOINTS 里写 模型名=ep-…）`;
  }
  return message.replace(/sk-[\w*-]{6,}/g, 'sk-…').slice(0, 500);
}

/** The first JSON object in a model reply, tolerating code fences and text around it. */
export function parseJsonObject<T>(text: string): T {
  const fenced = text.match(/```(?:json)?\s*([\s\S]*?)```/);
  const body = fenced ? fenced[1] : text;
  const start = body.indexOf('{');
  const end = body.lastIndexOf('}');
  if (start < 0) throw new Error('no JSON object in reply');
  try {
    if (end <= start) throw new Error('no closing brace in reply');
    return JSON.parse(body.slice(start, end + 1)) as T;
  } catch (error) {
    // Unescaped quotes, raw line breaks, trailing commas or a cut-off reply: repair and try once more.
    try {
      return JSON.parse(repairJson(body.slice(start))) as T;
    } catch {
      throw error;
    }
  }
}

export function chinaDates() {
  const now = new Date();
  const fmt = (d: Date) => d.toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' });
  return { today: fmt(now), tomorrow: fmt(new Date(now.getTime() + 86_400_000)) };
}
