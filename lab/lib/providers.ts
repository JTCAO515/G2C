// Provider adapters. The active roster is enforced before a model can be called.
// A model is written "<provider>/<model id as that provider names it>", e.g. "deepseek/deepseek-v4-pro".
import { createGoogleGenerativeAI } from '@ai-sdk/google';
import { createOpenAI } from '@ai-sdk/openai';
import { createOpenAICompatible } from '@ai-sdk/openai-compatible';
import type { JSONValue, LanguageModel } from 'ai';
import { GEMINI_ARGON, GEMINI_CARBON, QWEN_FLASH, REPORT_REVIEWERS, canAnswer, canAuthor, canJudge } from './model-policy.ts';

export type ProviderId = 'dashscope' | 'deepseek' | 'anthropic' | 'volcengine' | 'zhipu' | 'openai' | 'google' | 'hunyuan' | 'moonshot';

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
  // What each depth means at this provider, for labels; a depth missing here is not offered for its models.
  depthNames?: Partial<Record<Depth, string>>;
  // What a contestant with thinking off but no depth gets: without a thinkingBody the model keeps its own default.
  offMeans?: string;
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
    depthNames: { off: '不思考', low: '思考 1024', medium: '思考 4096', high: '思考不限' },
    offMeans: '不思考',
  },
  deepseek: {
    // V4 Pro and Flash think by default at effort "high" (about 1,100 and 700 reasoning tokens per reply on
    // 2026-12-02). Effort levels are low / high / max (changelog, August 2026); off is thinking.type disabled.
    // Contestants without a depth keep the default, so the existing references are unchanged.
    id: 'deepseek', name: 'DeepSeek', keyEnv: 'DEEPSEEK_API_KEY', baseEnv: 'DEEPSEEK_BASE_URL',
    defaultBase: 'https://api.deepseek.com', console: 'https://platform.deepseek.com/',
    depthBody: (depth) => depth === 'off' ? { thinking: { type: 'disabled' } }
      : { thinking: { type: 'enabled' }, reasoning_effort: { low: 'low', medium: 'high', high: 'max' }[depth] },
    depthNames: { off: '不思考', low: '思考 low', medium: '思考 high（默认）', high: '思考 max' },
    offMeans: '默认思考（high）',
  },
  anthropic: {
    // Historical metadata only: Anthropic is removed from runtime dependencies and ACTIVE_PROVIDERS.
    id: 'anthropic', name: 'Anthropic（Claude，已停用）', keyEnv: 'ANTHROPIC_API_KEY', baseEnv: 'ANTHROPIC_BASE_URL',
    defaultBase: 'https://api.anthropic.com', console: 'https://platform.claude.com/',
    depthNames: { low: 'effort low', medium: 'effort medium', high: 'effort high' },
    offMeans: 'effort medium（默认）',
  },
  volcengine: {
    id: 'volcengine', name: '火山方舟（豆包）', keyEnv: 'ARK_API_KEY', baseEnv: 'ARK_BASE_URL',
    defaultBase: 'https://ark.cn-beijing.volces.com/api/v3', console: 'https://console.volcengine.com/ark',
    thinkingBody: (thinking) => ({ thinking: { type: thinking ? 'enabled' : 'disabled' } }),
    // Seed 2.1 takes reasoning_effort (Chat API, top level); "deep thinking" docs, read 2026-12-02.
    depthBody: (depth) => depth === 'off' ? { thinking: { type: 'disabled' } } : { thinking: { type: 'enabled' }, reasoning_effort: depth },
    depthNames: { off: '不思考', low: '思考 low', medium: '思考 medium', high: '思考 high' },
    offMeans: '不思考',
  },
  hunyuan: {
    id: 'hunyuan', name: '腾讯混元（TokenHub）', keyEnv: 'HUNYUAN_API_KEY', baseEnv: 'HUNYUAN_BASE_URL',
    defaultBase: 'https://tokenhub.tencentmaas.com/v1', console: 'https://console.cloud.tencent.com/tokenhub',
    thinkingBody: (thinking) => ({ reasoning_effort: thinking ? 'high' : 'no_think' }),
    depthNames: { off: '不思考', high: '思考 high' },
    offMeans: '不思考',
  },
  moonshot: {
    id: 'moonshot', name: '月之暗面（Kimi）', keyEnv: 'MOONSHOT_API_KEY', baseEnv: 'MOONSHOT_BASE_URL',
    defaultBase: 'https://api.moonshot.cn/v1', console: 'https://platform.kimi.com/',
    thinkingBody: (thinking) => ({ thinking: { type: thinking ? 'enabled' : 'disabled' } }),
    depthNames: { off: '不思考', high: '思考开启' },
    offMeans: '不思考',
  },
  zhipu: {
    // GLM-5.3 always thinks and refuses thinking.type "disabled" (Z.ai docs), so there is no "off". Its depth is
    // reasoning_effort, which Zhipu documents for GLM-5.2 and later.
    id: 'zhipu', name: '智谱（GLM）', keyEnv: 'ZHIPU_API_KEY', baseEnv: 'ZHIPU_BASE_URL',
    defaultBase: 'https://open.bigmodel.cn/api/paas/v4', console: 'https://bigmodel.cn/',
    depthBody: (depth) => (depth === 'off' ? {} : { reasoning_effort: depth }),
    depthNames: { low: '思考 low', medium: '思考 medium', high: '思考 high' },
    offMeans: '默认思考（关不掉）',
  },
  openai: {
    id: 'openai', name: 'OpenAI（ChatGPT）', keyEnv: 'OPENAI_API_KEY', baseEnv: 'OPENAI_BASE_URL',
    defaultBase: 'https://api.openai.com/v1', console: 'https://platform.openai.com/',
    depthNames: { low: '推理 low（最低）', medium: '推理 medium', high: '推理 high' },
    offMeans: '最低推理（low）',
  },
  google: {
    id: 'google', name: 'Google（Gemini）', keyEnv: 'GOOGLE_GENERATIVE_AI_API_KEY', baseEnv: 'GOOGLE_BASE_URL',
    defaultBase: 'https://generativelanguage.googleapis.com/v1beta', console: 'https://aistudio.google.com/',
    depthNames: { off: '最少思考（minimal）', low: '思考 low', medium: '思考 medium', high: '思考 high' },
    offMeans: '默认思考',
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

// Strictly locked 5-provider whitelist (JT 2026-12-23). anthropic / volcengine / zhipu / moonshot are forbidden at runtime.
export const ACTIVE_PROVIDERS: readonly ProviderId[] = ['openai', 'google', 'dashscope', 'deepseek', 'hunyuan'];

export function isActiveProvider(providerId: string | undefined): providerId is ProviderId {
  return !!providerId && (ACTIVE_PROVIDERS as readonly string[]).includes(providerId);
}

/** In some role on the active 5-provider line-up: answering, judging, screening, writing or reviewing reports. */
export function modelAllowed(model: string): boolean {
  const { provider, id } = splitModel(model);
  return !!id && !!provider && isActiveProvider(provider.id)
    && (canAnswer(model) || canJudge(model) || canAuthor(model) || REPORT_REVIEWERS.includes(model));
}

export function providerReady(model: string): boolean {
  const { provider } = splitModel(model);
  return modelAllowed(model) && !!provider && !!key(provider);
}

export function providerStatus() {
  return ACTIVE_PROVIDERS.map((id) => PROVIDERS[id]).map((p) => ({ ...p, ready: !!key(p), base: process.env[p.baseEnv] || p.defaultBase }));
}

type Reasoning = 'provider-default' | 'low' | 'medium' | 'high';

/** The model object for one call, the shared reasoning option for providers that understand it, and how many extra
 * output tokens to allow for reasoning (OpenAI counts reasoning tokens against max_output_tokens). */
/** The thinking fields an OpenAI-compatible provider gets in its request body, or none for the model default. */
export function thinkingFields(providerId: ProviderId, thinking: boolean | undefined, depth?: Depth | null, model?: string): Record<string, unknown> {
  const provider = PROVIDERS[providerId];
  if (model === QWEN_FLASH) {
    if (depth === 'off' || thinking === false && !depth) return { enable_thinking: false };
    if (depth) return { enable_thinking: true, preserve_thinking: false, reasoning_effort: depth === 'high' ? 'xhigh' : depth };
    if (thinking) return { enable_thinking: true, preserve_thinking: false };
  }
  if (depth && provider.depthBody) return provider.depthBody(depth);
  const on = depth ? depth !== 'off' : thinking;
  return on === undefined || !provider.thinkingBody ? {} : provider.thinkingBody(on);
}

export function googleThinkingLevel(model: string, depth: Depth): 'minimal' | 'low' | 'medium' | 'high' {
  if (depth !== 'off') return depth;
  return model === GEMINI_ARGON || model === GEMINI_CARBON ? 'low' : 'minimal';
}

type Options = Record<string, Record<string, JSONValue>>;

/** What a contestant's thinking setting actually is at its provider, e.g. "max", "不思考", "默认思考（high）". */
export function thinkingMode(model: string, thinking: boolean, depth: Depth | null): string {
  const { provider } = splitModel(model);
  if (!provider) return depth ? DEPTHS[depth] : thinking ? '思考' : '不思考';
  if ((model === GEMINI_ARGON || model === GEMINI_CARBON) && depth === 'off') return '思考 low（最低）';
  if (model === QWEN_FLASH && depth && depth !== 'off') return `思考 ${depth === 'high' ? 'xhigh' : depth}`;
  if (depth) return provider.depthNames?.[depth] ?? DEPTHS[depth];
  if (thinking) return provider.id === 'openai' ? '推理 high' : '思考（默认档）';
  return provider.offMeans ?? '默认';
}

export function languageModel(model: string, thinking: boolean | undefined, depth?: Depth | null): {
  model: LanguageModel; reasoning?: Reasoning; reasoningHeadroom: number; providerOptions?: Options;
} {
  const { provider, id } = splitModel(model);
  if (!provider || !isActiveProvider(provider.id) || !modelAllowed(model)) {
    throw new Error(`模型不在 Lab 的运行名单：${model}`);
  }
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
    // Carbon and Argon both reject MINIMAL. The jury profile uses their
    // lowest supported effort when a task asks for no thinking.
    if (depth) {
      return {
        model: createGoogleGenerativeAI({ apiKey, baseURL })(id), reasoningHeadroom: 0,
        providerOptions: { google: { thinkingConfig: { thinkingLevel: googleThinkingLevel(model, depth) } } },
      };
    }
    return { model: createGoogleGenerativeAI({ apiKey, baseURL })(id), reasoning: thinking ? 'high' : 'provider-default', reasoningHeadroom: 0 };
  }
  // K3 and the Code line use their model defaults in this Lab. K2.6
  // takes the legacy thinking toggle and is evaluated both ways.
  const fields = provider.id === 'moonshot' && id !== 'kimi-k2.6'
    ? {} : thinkingFields(provider.id, thinking, depth, model);
  const compatible = createOpenAICompatible({
    name: provider.id,
    baseURL,
    apiKey,
    includeUsage: true,
    transformRequestBody: (body) => ({ ...body, ...fields }),
  });
  const sent = provider.id === 'volcengine' ? arkEndpoints()[id] ?? id : id;
  // GLM always thinks and some DeepSeek models do too; their reasoning also counts against max_tokens (a 2,048-token
  // answer budget came back empty with finish "length"), so give every call room for it. Unused room costs nothing.
  const headroom = depth ? { off: 6_000, low: 8_000, medium: 12_000, high: 24_000 }[depth] : thinking === true ? 12_000 : 6_000;
  return { model: compatible.chatModel(sent), reasoningHeadroom: headroom };
}
