// The six providers the lab calls directly, each with its own key (no gateway in between).
// A model is written "<provider>/<model id as that provider names it>", e.g. "deepseek/deepseek-v4-pro".
import { createOpenAICompatible } from '@ai-sdk/openai-compatible';
import { createOpenAI } from '@ai-sdk/openai';
import { createGoogleGenerativeAI } from '@ai-sdk/google';
import type { JSONValue, LanguageModel } from 'ai';

export type ProviderId = 'dashscope' | 'deepseek' | 'volcengine' | 'zhipu' | 'openai' | 'google';

type Provider = {
  id: ProviderId;
  name: string;
  keyEnv: string;
  baseEnv: string;
  defaultBase: string;
  console: string;
  // How "thinking on / off" is written in this provider's request body; undefined leaves the model default.
  thinkingBody?: (thinking: boolean) => Record<string, unknown>;
  // How a thinking depth is written, for providers that can cap the reasoning length. Without it, any depth other
  // than "off" is plain "thinking on".
  depthBody?: (depth: Depth) => Record<string, unknown>;
};

/** Thinking depth for the depth trial: off, or a capped / uncapped amount of reasoning before the answer. */
export type Depth = 'off' | 'low' | 'medium' | 'high';
export const DEPTHS: Record<Depth, string> = { off: '不思考', low: '浅思考', medium: '中等思考', high: '深思考' };
// DashScope thinking_budget per depth (tokens of reasoning before it must answer). "high" sends no cap. The values
// are the lab's choice: the official page names the parameter but gives no range (read 2026-12-02).
export const DASHSCOPE_BUDGET: Record<Exclude<Depth, 'off' | 'high'>, number> = { low: 1024, medium: 4096 };

export const PROVIDERS: Record<ProviderId, Provider> = {
  dashscope: {
    id: 'dashscope', name: '阿里云百炼（千问）', keyEnv: 'DASHSCOPE_API_KEY', baseEnv: 'DASHSCOPE_BASE_URL',
    defaultBase: 'https://dashscope.aliyuncs.com/compatible-mode/v1', console: 'https://bailian.console.aliyun.com/',
    thinkingBody: (thinking) => ({ enable_thinking: thinking }),
    depthBody: (depth) => depth === 'off' ? { enable_thinking: false }
      : depth === 'high' ? { enable_thinking: true } : { enable_thinking: true, thinking_budget: DASHSCOPE_BUDGET[depth] },
  },
  deepseek: {
    // V4 Pro and Flash think by default (about 1,100 and 700 reasoning tokens per reply on 2026-12-02); "off" has
    // to be sent explicitly.
    id: 'deepseek', name: 'DeepSeek', keyEnv: 'DEEPSEEK_API_KEY', baseEnv: 'DEEPSEEK_BASE_URL',
    defaultBase: 'https://api.deepseek.com', console: 'https://platform.deepseek.com/',
    thinkingBody: (thinking) => ({ thinking: { type: thinking ? 'enabled' : 'disabled' } }),
  },
  volcengine: {
    id: 'volcengine', name: '火山方舟（豆包）', keyEnv: 'ARK_API_KEY', baseEnv: 'ARK_BASE_URL',
    defaultBase: 'https://ark.cn-beijing.volces.com/api/v3', console: 'https://console.volcengine.com/ark',
    thinkingBody: (thinking) => ({ thinking: { type: thinking ? 'enabled' : 'disabled' } }),
  },
  zhipu: {
    // GLM-5.3 always thinks and does not accept "disabled", so no thinking field is sent.
    id: 'zhipu', name: '智谱（GLM）', keyEnv: 'ZHIPU_API_KEY', baseEnv: 'ZHIPU_BASE_URL',
    defaultBase: 'https://open.bigmodel.cn/api/paas/v4', console: 'https://bigmodel.cn/',
  },
  openai: {
    id: 'openai', name: 'OpenAI（ChatGPT）', keyEnv: 'OPENAI_API_KEY', baseEnv: 'OPENAI_BASE_URL',
    defaultBase: 'https://api.openai.com/v1', console: 'https://platform.openai.com/',
  },
  google: {
    id: 'google', name: 'Google（Gemini）', keyEnv: 'GOOGLE_GENERATIVE_AI_API_KEY', baseEnv: 'GOOGLE_BASE_URL',
    defaultBase: 'https://generativelanguage.googleapis.com/v1beta', console: 'https://aistudio.google.com/',
  },
};

/**
 * Volcengine Ark serves a model through an inference endpoint the account creates ("ep-…"), not by its model name.
 * ARK_ENDPOINTS maps the names the lab uses to those endpoints, so contestants and history keep their model names:
 *   ARK_ENDPOINTS="doubao-seed-2-1-pro=ep-2026…-abcde, doubao-seed-2-1-lite=ep-2026…-fghij"
 * A model written as "volcengine/ep-…" is sent as it is.
 */
export function arkEndpoints(raw = process.env.ARK_ENDPOINTS ?? ''): Record<string, string> {
  const map: Record<string, string> = {};
  for (const pair of raw.split(/[,;\n]/)) {
    const [name, endpoint] = pair.split(/[=:]/).map((s) => s.trim());
    if (name && endpoint) map[name] = endpoint;
  }
  return map;
}

export function splitModel(model: string): { provider: Provider | undefined; id: string } {
  const slash = model.indexOf('/');
  const provider = PROVIDERS[model.slice(0, slash) as ProviderId];
  return { provider, id: model.slice(slash + 1) };
}

function key(p: Provider): string | undefined {
  return process.env[p.keyEnv] || (p.id === 'google' ? process.env.GEMINI_API_KEY : undefined);
}

export function providerReady(model: string): boolean {
  const { provider } = splitModel(model);
  return !!provider && !!key(provider);
}

export function providerStatus() {
  return Object.values(PROVIDERS).map((p) => ({ ...p, ready: !!key(p), base: process.env[p.baseEnv] || p.defaultBase }));
}

type Reasoning = 'provider-default' | 'low' | 'medium' | 'high';

/** The model object for one call, the shared reasoning option for providers that understand it, and how many extra
 * output tokens to allow for reasoning (OpenAI counts reasoning tokens against max_output_tokens). */
/** The thinking fields an OpenAI-compatible provider gets in its request body, or none for the model default. */
export function thinkingFields(providerId: ProviderId, thinking: boolean | undefined, depth?: Depth | null): Record<string, unknown> {
  const provider = PROVIDERS[providerId];
  if (depth && provider.depthBody) return provider.depthBody(depth);
  const on = depth ? depth !== 'off' : thinking;
  return on === undefined || !provider.thinkingBody ? {} : provider.thinkingBody(on);
}

type Options = Record<string, Record<string, JSONValue>>;

export function languageModel(model: string, thinking: boolean | undefined, depth?: Depth | null): {
  model: LanguageModel; reasoning?: Reasoning; reasoningHeadroom: number; providerOptions?: Options;
} {
  const { provider, id } = splitModel(model);
  if (!provider) throw new Error(`未知的供应商：${model}（应写成 dashscope/、deepseek/、volcengine/、zhipu/、openai/、google/ 开头）`);
  const apiKey = key(provider);
  if (!apiKey) throw new Error(`${provider.name} 没有配置 ${provider.keyEnv}`);
  const baseURL = process.env[provider.baseEnv] || provider.defaultBase;
  if (provider.id === 'openai') {
    // GPT-6.x always reasons (its lowest effort is "low"), and the reasoning tokens come out of the same output
    // budget: with a 2,048-token answer budget the reasoning used it all and the reply came back empty. "Thinking
    // off" is the lowest effort, and every call gets room for the reasoning on top of the answer.
    // A depth wins over the on/off switch. GPT cannot switch reasoning off, so "off" is its lowest effort.
    const reasoning: Reasoning = depth ? (depth === 'off' ? 'low' : depth)
      : thinking === true ? 'high' : thinking === false ? 'low' : 'provider-default';
    // With an effort set, the SDK also asks for "detailed" reasoning summaries, which OpenAI only gives verified
    // organizations; the lab never shows them, so ask for none.
    return {
      model: createOpenAI({ apiKey, baseURL })(id), reasoning, providerOptions: { openai: { reasoningSummary: null } },
      reasoningHeadroom: reasoning === 'high' ? 24_000 : reasoning === 'low' ? 6_000 : 12_000,
    };
  }
  if (provider.id === 'google') {
    const reasoning: Reasoning = depth ? (depth === 'off' ? 'provider-default' : depth) : thinking ? 'high' : 'provider-default';
    // Gemini 3.5 Flash thinks by default (about 1,000 tokens per reply on 2026-12-02). Google's switch for "no
    // thinking" on 3.x and 4 is thinkingLevel "minimal" (its docs: it may still reason a little on hard prompts).
    const off = depth ? depth === 'off' : thinking === false;
    return {
      model: createGoogleGenerativeAI({ apiKey, baseURL })(id), reasoning, reasoningHeadroom: 0,
      ...(off ? { providerOptions: { google: { thinkingConfig: { thinkingLevel: 'minimal' } } } } : {}),
    };
  }
  const compatible = createOpenAICompatible({
    name: provider.id,
    baseURL,
    apiKey,
    includeUsage: true,
    transformRequestBody: (body) => ({ ...body, ...thinkingFields(provider.id, thinking, depth) }),
  });
  const sent = provider.id === 'volcengine' ? arkEndpoints()[id] ?? id : id;
  // GLM always thinks and some DeepSeek models do too; their reasoning also counts against max_tokens (a 2,048-token
  // answer budget came back empty with finish "length"), so give every call room for it. Unused room costs nothing.
  const headroom = depth ? { off: 6_000, low: 8_000, medium: 12_000, high: 24_000 }[depth] : thinking === true ? 12_000 : 6_000;
  return { model: compatible.chatModel(sent), reasoningHeadroom: headroom };
}
