// Every model call goes through here: the daily cap, the failure breaker and the usage counter apply to all
// of them. Models are "<provider>/<model id>" and go straight to that provider with its own key (providers.ts).
// Anthropic runtime dependency has been removed; ACTIVE_PROVIDERS locks runtime calls to 5 providers.
import { APICallError, generateText, streamText, type LanguageModelUsage, type ModelMessage } from 'ai';
import { COMPARISON_MIN_JUDGES, modelRole, permitted, REPORT_REVIEWERS, type ModelRole } from './model-policy';
import { callLimit, envFlag } from './config';
import { isActiveProvider, languageModel, modelAllowed, providerReady, providerStatus, type Depth, type ProviderId } from './providers';
import { getSettings, logEvent, q, saveSettings } from './db';
import { fakeReply, type Purpose } from './fake';
import { repairJson } from './json-repair';
import { billingBlocked, detectBillingSkip, isSkippedNoCredit, ModelSkippedNoCredit, NO_CREDIT_COOLDOWN_HOURS, type SkipReason } from './billing';

export { billingBlocked, detectBillingSkip, isSkippedNoCredit, ModelSkippedNoCredit, NO_CREDIT_COOLDOWN_HOURS };

export type CallInput = {
  model: string;
  system: string;
  messages: ModelMessage[];
  thinking?: boolean; // undefined: the model's own default
  depth?: Depth | null; // thinking depth trial; wins over `thinking` when set
  maxOutputTokens?: number;
  maxTotalTokens?: number; // the whole max_tokens, thinking included, with no reasoning headroom added (product parity)
  timeoutMs?: number; // default 150 s; harness analysis gets longer, it runs in its own 800 s function
  /** SDK retries on 429/5xx; 0 where one attempt must fit a fixed time budget. */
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
  finishReason: string | null;
  servedModel?: string | null; // the model id the provider says answered, e.g. after deepseek-flash moved to a new snapshot
  // DeepSeek answers with the alias it was asked for ("deepseek-flash"); its system_fingerprint is what changes with a new
  // deployment, so it is the only sign in the reply of which snapshot answered.
  fingerprint?: string | null;
};

export type SkippedProvider = {
  provider: string;
  reason: SkipReason;
  models: string[];
  disabled_until: string;
  last_error: string;
};

export class ModelUnavailable extends Error {}

export const vendorOf = (model: string) => model.split('/')[0];

/** In fake mode every allowed active-provider model is available; otherwise only those whose provider key is set. */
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

/** Providers currently cooled down due to no credit, exhausted quota, or invalid API key. */
export async function skippedProviders(): Promise<SkippedProvider[]> {
  const rows = await q<{ model: string; disabled_until: string; last_error: string | null }>(
    `select model, disabled_until, last_error from model_health where disabled_until > now() order by disabled_until desc`,
  );
  const byProvider = new Map<string, SkippedProvider>();
  for (const row of rows) {
    const skip = detectBillingSkip(row.last_error ?? undefined);
    if (!skip) continue;
    const provider = vendorOf(row.model);
    const existing = byProvider.get(provider);
    if (existing) {
      if (!existing.models.includes(row.model)) existing.models.push(row.model);
      if (new Date(row.disabled_until) > new Date(existing.disabled_until)) existing.disabled_until = row.disabled_until;
    } else {
      byProvider.set(provider, {
        provider,
        reason: skip.reason,
        models: [row.model],
        disabled_until: row.disabled_until,
        last_error: (row.last_error ?? '').slice(0, 240),
      });
    }
  }
  return [...byProvider.values()];
}

/** Models paused after repeated failures OR whose provider is cooling down for no credit / quota / invalid key. */
export async function pausedModels(): Promise<Set<string>> {
  const rows = await q<{ model: string; last_error: string | null }>(
    `select model, last_error from model_health where disabled_until > now()`,
  );
  const paused = new Set<string>();
  const blockedProviders = new Set<string>();
  for (const row of rows) {
    paused.add(row.model);
    if (detectBillingSkip(row.last_error ?? undefined)) blockedProviders.add(vendorOf(row.model));
  }
  if (blockedProviders.size > 0) {
    // Any model belonging to a skipped provider shares the same key/balance and should also be skipped.
    const { ANSWER_MODELS, AUTHOR_MODELS, FOCUS_SCREEN_JUDGES, JUDGE_MODELS, REPORT_REVIEWERS: reviewers } = await import('./model-policy');
    for (const model of [...ANSWER_MODELS, ...JUDGE_MODELS, ...AUTHOR_MODELS, ...FOCUS_SCREEN_JUDGES, ...reviewers]) {
      if (blockedProviders.has(vendorOf(model))) paused.add(model);
    }
  }
  return paused;
}

/** Clear cooldown for a provider after the user tops up credit or replaces the API key. */
export async function clearProviderCooldown(provider: ProviderId): Promise<string[]> {
  if (!isActiveProvider(provider)) throw new Error(`供应商不在运行白名单：${provider}`);
  const cleared = await q<{ model: string }>(
    `update model_health set consecutive_failures = 0, disabled_until = null, last_error = null
     where split_part(model, '/', 1) = $1 returning model`,
    [provider],
  );
  const settings = await getSettings();
  if (settings.pauseReason && vendorOf(settings.pauseReason.model) === provider) {
    await saveSettings({ pauseReason: null });
  }
  await logEvent('manual', `已清除 ${provider} 冷却状态（${cleared.length} 个模型记录），重新启用`);
  return cleared.map((r) => r.model);
}

/** Prefer a ready flagship from a different vendor than the author, respecting REPORT_REVIEWERS priority order. */
export async function pickReportReviewer(avoidVendor?: string, excludeModels: readonly string[] = []): Promise<string | null> {
  const [settings, used, paused] = await Promise.all([getSettings(), callsToday(), pausedModels()]);
  const ready = REPORT_REVIEWERS.filter((model) => available(model, 'report_review') && !paused.has(model)
    && !excludeModels.includes(model) && (used.get(model) ?? 0) < callLimit(model, settings));
  return ready.find((model) => vendorOf(model) !== avoidVendor) ?? ready[0] ?? null;
}

/** Candidates from `pool` that are configured, not paused/billing-skipped, and under their daily call limit. */
export async function eligibleModels(pool: readonly string[], role: ModelRole, opts?: { avoidVendors?: readonly string[]; excludeModels?: readonly string[] }): Promise<string[]> {
  const [settings, used, paused] = await Promise.all([getSettings(), callsToday(), pausedModels()]);
  const ready = pool.filter((model) => available(model, role) && !paused.has(model)
    && !opts?.excludeModels?.includes(model) && (used.get(model) ?? 0) < callLimit(model, settings));
  if (!opts?.avoidVendors?.length) return ready;
  const preferred = ready.filter((model) => !opts.avoidVendors!.includes(vendorOf(model)));
  return [...preferred, ...ready.filter((model) => opts.avoidVendors!.includes(vendorOf(model)))];
}

/** Run a call against an ordered fallback pool, cleanly skipping providers that run out of credit / quota / invalid key. */
export async function callWithFallback(
  candidates: readonly string[],
  buildInput: (model: string) => CallInput,
  role: ModelRole = 'author',
): Promise<{ model: string; result: CallResult; skippedModels: string[] }> {
  const skippedModels: string[] = [];
  const skippedProvidersSet = new Set<string>();
  const [settings, used, paused, cooled] = await Promise.all([getSettings(), callsToday(), pausedModels(), skippedProviders()]);
  for (const entry of cooled) skippedProvidersSet.add(entry.provider);
  let lastReason: SkipReason = 'no_credit';
  let lastDetail = '';

  for (const model of candidates) {
    const provider = vendorOf(model);
    if (!available(model, role)) continue;
    if (skippedProvidersSet.has(provider) || paused.has(model)) {
      if (skippedProvidersSet.has(provider)) skippedModels.push(model);
      continue;
    }
    if ((used.get(model) ?? 0) >= callLimit(model, settings)) continue;
    try {
      const result = await callModel(buildInput(model));
      return { model, result, skippedModels };
    } catch (error) {
      if (isSkippedNoCredit(error)) {
        skippedModels.push(model);
        skippedProvidersSet.add(provider);
        lastReason = error.reason;
        lastDetail = error.detail;
        continue;
      }
      const desc = describeError(error);
      const billing = detectBillingSkip(desc);
      if (billing) {
        skippedModels.push(model);
        skippedProvidersSet.add(provider);
        lastReason = billing.reason;
        lastDetail = desc;
        continue;
      }
      throw error;
    }
  }
  const allSkipped = skippedModels.length ? skippedModels : candidates.filter((m) => paused.has(m) || skippedProvidersSet.has(vendorOf(m)));
  throw new ModelSkippedNoCredit({
    models: allSkipped.length ? allSkipped : [...candidates],
    providers: [...skippedProvidersSet],
    reason: lastReason,
    detail: lastDetail || '顺位池内无有余额且可用的模型',
  });
}

async function admit(model: string) {
  const settings = await getSettings();
  const provider = vendorOf(model);
  const rows = await q<{ model: string; disabled_until: string | null; last_error: string | null }>(
    `select model, disabled_until, last_error from model_health
     where disabled_until > now() and (model = $1 or split_part(model, '/', 1) = $2)`,
    [model, provider],
  );
  const direct = rows.find((r) => r.model === model);
  const providerSkip = rows.find((r) => detectBillingSkip(r.last_error ?? undefined) !== null);
  if (providerSkip) {
    const skip = detectBillingSkip(providerSkip.last_error ?? undefined)!;
    throw new ModelSkippedNoCredit({
      model,
      provider,
      reason: skip.reason,
      detail: providerSkip.last_error ?? undefined,
    });
  }
  if (direct?.disabled_until && new Date(direct.disabled_until) > new Date()) {
    throw new ModelUnavailable(`${model} 连续失败，暂停到 ${new Date(direct.disabled_until).toLocaleTimeString('zh-CN', { timeZone: 'Asia/Shanghai' })}`);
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

async function record(day: string, model: string, ok: boolean, inputTokens = 0, outputTokens = 0, error?: string) {
  await q(
    `update usage set failures = failures + $3, input_tokens = input_tokens + $4, output_tokens = output_tokens + $5
     where day = $1 and model = $2`,
    [day, model, ok ? 0 : 1, inputTokens, outputTokens],
  );
  if (ok) {
    await q(`insert into model_health (model, consecutive_failures) values ($1, 0)
             on conflict (model) do update set consecutive_failures = 0, disabled_until = null, last_error = null`, [model]);
  } else {
    // Only cool down this provider/model (6 h for billing/quota/invalid key; 1 h for repeated transient failures).
    // Never pause the entire Lab.
    const skip = detectBillingSkip(error);
    const cooldownHours = skip ? NO_CREDIT_COOLDOWN_HOURS : 1;
    await q(
      `insert into model_health (model, consecutive_failures, last_error, disabled_until)
       values ($1, 1, $2, case when $3::boolean then now() + make_interval(hours => $4::int) end)
       on conflict (model) do update set
         consecutive_failures = model_health.consecutive_failures + 1,
         last_error = case
           when not $3::boolean and model_health.disabled_until > now() and model_health.last_error is not null
             then model_health.last_error
           else $2
         end,
         disabled_until = case
           when $3::boolean or model_health.consecutive_failures + 1 >= 5 then
             case
               when model_health.disabled_until > now() + make_interval(hours => $4::int)
                 then model_health.disabled_until
               else now() + make_interval(hours => $4::int)
             end
           else model_health.disabled_until
         end`,
      [model, (error ?? '').slice(0, 500), !!skip, cooldownHours],
    );
    if (skip) {
      await logEvent(
        'warn',
        `${model} ${skip.label}，已冷却 ${NO_CREDIT_COOLDOWN_HOURS} 小时并自动跳过（不暂停整个 Lab）：${(error ?? '').slice(0, 200)}`,
      ).catch(() => undefined);
    }
  }
}

export async function callModel(input: CallInput): Promise<CallResult> {
  if (!available(input.model, modelRole(input.purpose))) {
    throw new ModelUnavailable(`模型未启用或未配置密钥：${input.model}`);
  }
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
    } else {
      const chosen = languageModel(input.model, input.thinking, input.depth);
      const maxOutputTokens = input.maxTotalTokens ?? (input.maxOutputTokens ?? 4096) + chosen.reasoningHeadroom;
      const request = {
        model: chosen.model,
        system: input.system,
        messages: input.messages,
        maxOutputTokens,
        ...(input.maxRetries !== undefined ? { maxRetries: input.maxRetries } : {}),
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
    const skip = detectBillingSkip(message);
    if (skip) {
      console.warn(`[model] ${input.model} ${input.purpose} skipped (${skip.reason}): ${message}`);
    } else {
      console.error(`[model] ${input.model} ${input.purpose} failed: ${message}`);
    }
    await record(day, input.model, false, 0, 0, message);
    if (skip) {
      throw new ModelSkippedNoCredit({
        model: input.model,
        provider: vendorOf(input.model),
        reason: skip.reason,
        detail: message,
      });
    }
    throw error;
  }
  await record(day, input.model, true, result.inputTokens, result.outputTokens);
  return result;
}

/** The HTTP status and the provider's own error code, so a failure says why (bad key, no access, quota, region…). */
export function describeError(error: unknown): string {
  let message = error instanceof Error ? error.message : String(error);
  if (APICallError.isInstance(error)) {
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

export { COMPARISON_MIN_JUDGES };
