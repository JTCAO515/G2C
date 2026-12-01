// Every model call goes through here: the daily cap, the failure breaker and the usage counter apply to all
// of them. Models are named the AI Gateway way ("vendor/model"). "dashscope/<model>" calls Alibaba Bailian
// directly with DASHSCOPE_API_KEY, which is how production Lio reaches qwen today.
import { generateText, type ModelMessage } from 'ai';
import { createOpenAICompatible } from '@ai-sdk/openai-compatible';
import { envFlag } from './config';
import { getSettings, q } from './db';
import { fakeReply, type Purpose } from './fake';

export type CallInput = {
  model: string;
  system: string;
  messages: ModelMessage[];
  thinking?: boolean; // undefined: the model's own default
  maxOutputTokens?: number;
  purpose: Purpose;
  context?: unknown; // only read by the fake models
};

export type CallResult = { text: string; inputTokens: number; outputTokens: number; latencyMs: number };

export class ModelUnavailable extends Error {}

export const vendorOf = (model: string) => (model.startsWith('dashscope/') ? 'alibaba' : model.split('/')[0]);

export function fakeMode(): boolean {
  return envFlag('LAB_FAKE_MODELS');
}

export function keyStatus() {
  return {
    gateway: !!(process.env.AI_GATEWAY_API_KEY || process.env.VERCEL_OIDC_TOKEN),
    dashscope: !!process.env.DASHSCOPE_API_KEY,
    fake: fakeMode(),
  };
}

const dashscope = (thinking: boolean | undefined) =>
  createOpenAICompatible({
    name: 'dashscope',
    baseURL: process.env.DASHSCOPE_BASE_URL || 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    apiKey: process.env.DASHSCOPE_API_KEY,
    includeUsage: true,
    // Bailian reads enable_thinking from the request body.
    transformRequestBody: (body) => (thinking === undefined ? body : { ...body, enable_thinking: thinking }),
  });

function today(): string {
  return new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' });
}

async function admit(model: string) {
  const settings = await getSettings();
  const health = (await q<{ disabled_until: string | null }>(`select disabled_until from model_health where model = $1`, [model]))[0];
  if (health?.disabled_until && new Date(health.disabled_until) > new Date()) {
    throw new ModelUnavailable(`${model} 连续失败，暂停到 ${new Date(health.disabled_until).toLocaleTimeString('zh-CN', { timeZone: 'Asia/Shanghai' })}`);
  }
  const used = (await q<{ calls: number }>(`select calls from usage where day = $1 and model = $2`, [today(), model]))[0];
  if ((used?.calls ?? 0) >= settings.dailyCallLimit) throw new ModelUnavailable(`${model} 今天已达 ${settings.dailyCallLimit} 次上限`);
}

async function record(model: string, ok: boolean, inputTokens = 0, outputTokens = 0, error?: string) {
  await q(
    `insert into usage (day, model, calls, failures, input_tokens, output_tokens) values ($1,$2,1,$3,$4,$5)
     on conflict (day, model) do update set calls = usage.calls + 1, failures = usage.failures + excluded.failures,
       input_tokens = usage.input_tokens + excluded.input_tokens, output_tokens = usage.output_tokens + excluded.output_tokens`,
    [today(), model, ok ? 0 : 1, inputTokens, outputTokens],
  );
  if (ok) {
    await q(`insert into model_health (model, consecutive_failures) values ($1, 0)
             on conflict (model) do update set consecutive_failures = 0, disabled_until = null`, [model]);
  } else {
    // Five failures in a row pause the model for an hour, so a dead key or a removed model stops burning ticks.
    await q(
      `insert into model_health (model, consecutive_failures, last_error) values ($1, 1, $2)
       on conflict (model) do update set consecutive_failures = model_health.consecutive_failures + 1, last_error = $2,
         disabled_until = case when model_health.consecutive_failures + 1 >= 5 then now() + interval '1 hour' else model_health.disabled_until end`,
      [model, (error ?? '').slice(0, 500)],
    );
  }
}

export async function callModel(input: CallInput): Promise<CallResult> {
  await admit(input.model);
  const started = Date.now();
  try {
    let result: CallResult;
    if (fakeMode()) {
      const text = await fakeReply(input);
      result = { text, inputTokens: 0, outputTokens: 0, latencyMs: Date.now() - started };
    } else {
      const direct = input.model.startsWith('dashscope/');
      const response = await generateText({
        model: direct ? dashscope(input.thinking).chatModel(input.model.slice('dashscope/'.length)) : input.model,
        system: input.system,
        messages: input.messages,
        maxOutputTokens: input.maxOutputTokens ?? 4096,
        // Contestants say explicitly whether they think; judges and writers use the model's own default.
        ...(direct
          ? {}
          : { reasoning: input.thinking === undefined ? ('provider-default' as const) : input.thinking ? ('medium' as const) : ('none' as const) }),
        abortSignal: AbortSignal.timeout(150_000),
      });
      result = {
        text: response.text,
        inputTokens: response.usage.inputTokens ?? 0,
        outputTokens: response.usage.outputTokens ?? 0,
        latencyMs: Date.now() - started,
      };
    }
    if (!result.text.trim()) throw new Error('empty reply');
    await record(input.model, true, result.inputTokens, result.outputTokens);
    return result;
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    await record(input.model, false, 0, 0, message);
    throw error;
  }
}

/** The first JSON object in a model reply, tolerating code fences and text around it. */
export function parseJsonObject<T>(text: string): T {
  const fenced = text.match(/```(?:json)?\s*([\s\S]*?)```/);
  const body = fenced ? fenced[1] : text;
  const start = body.indexOf('{');
  const end = body.lastIndexOf('}');
  if (start < 0 || end <= start) throw new Error('no JSON object in reply');
  return JSON.parse(body.slice(start, end + 1)) as T;
}

export function chinaDates() {
  const now = new Date();
  const fmt = (d: Date) => d.toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' });
  return { today: fmt(now), tomorrow: fmt(new Date(now.getTime() + 86_400_000)) };
}
