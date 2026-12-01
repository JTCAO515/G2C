// The six providers the lab calls directly, each with its own key (no gateway in between).
// A model is written "<provider>/<model id as that provider names it>", e.g. "deepseek/deepseek-v4-pro".
import { createOpenAICompatible } from '@ai-sdk/openai-compatible';
import { createOpenAI } from '@ai-sdk/openai';
import { createGoogleGenerativeAI } from '@ai-sdk/google';
import type { LanguageModel } from 'ai';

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
};

export const PROVIDERS: Record<ProviderId, Provider> = {
  dashscope: {
    id: 'dashscope', name: '阿里云百炼（千问）', keyEnv: 'DASHSCOPE_API_KEY', baseEnv: 'DASHSCOPE_BASE_URL',
    defaultBase: 'https://dashscope.aliyuncs.com/compatible-mode/v1', console: 'https://bailian.console.aliyun.com/',
    thinkingBody: (thinking) => ({ enable_thinking: thinking }),
  },
  deepseek: {
    id: 'deepseek', name: 'DeepSeek', keyEnv: 'DEEPSEEK_API_KEY', baseEnv: 'DEEPSEEK_BASE_URL',
    defaultBase: 'https://api.deepseek.com', console: 'https://platform.deepseek.com/',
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

/** The model object for one call, plus the shared reasoning option for providers that understand it. */
export function languageModel(model: string, thinking: boolean | undefined): { model: LanguageModel; reasoning?: 'provider-default' | 'high' } {
  const { provider, id } = splitModel(model);
  if (!provider) throw new Error(`未知的供应商：${model}（应写成 dashscope/、deepseek/、volcengine/、zhipu/、openai/、google/ 开头）`);
  const apiKey = key(provider);
  if (!apiKey) throw new Error(`${provider.name} 没有配置 ${provider.keyEnv}`);
  const baseURL = process.env[provider.baseEnv] || provider.defaultBase;
  if (provider.id === 'openai') {
    return { model: createOpenAI({ apiKey, baseURL })(id), reasoning: thinking ? 'high' : 'provider-default' };
  }
  if (provider.id === 'google') {
    return { model: createGoogleGenerativeAI({ apiKey, baseURL })(id), reasoning: thinking ? 'high' : 'provider-default' };
  }
  const compatible = createOpenAICompatible({
    name: provider.id,
    baseURL,
    apiKey,
    includeUsage: true,
    transformRequestBody: (body) => (thinking === undefined || !provider.thinkingBody ? body : { ...body, ...provider.thinkingBody(thinking) }),
  });
  return { model: compatible.chatModel(id) };
}
