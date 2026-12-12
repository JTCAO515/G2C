// List prices of every model the lab calls, in CNY per million tokens, for comparing what one answer costs.
// Gross public prices: free quota, discounts and cache-storage fees are left out, and the provider's bill decides.
// USD prices are converted at USD_CNY. Prices marked `estimate` come from third-party pages, not the provider's own.

export const USD_CNY = 7.2;

export type Price = {
  input: number; // per million input tokens not read from cache
  output: number; // per million output tokens, reasoning included
  cached?: number; // per million input tokens read from cache; defaults to the input price
  source: string;
  checked: string; // date the price was read
  note?: string;
  estimate?: boolean;
};

const usd = (v: number) => v * USD_CNY;

export const PRICES: Record<string, Price> = {
  'dashscope/qwen3.8-flash': { input: 0.8, output: 2.7, source: 'G2C authorization_budget.MODEL_PRICES', checked: '2026-12-02' },
  'dashscope/qwen4-max': { input: 10, output: 30, source: 'https://help.aliyun.com/zh/model-studio/qwen4-max', checked: '2026-12-02', note: '思考与否同价' },
  'dashscope/tongyi-intent-detect-v3': { input: 0.4, output: 1, source: 'lab 意图模块原有单价', checked: '2026-12-02' },
  'deepseek/deepseek-v4-pro': {
    input: 9, output: 27, cached: 0.3, source: 'https://api-docs.deepseek.com/zh-cn/quick_start/pricing', checked: '2026-12-02',
    note: '高峰价（工作日 9–12、14–18 点）；其余时段半价',
  },
  'deepseek/deepseek-flash': {
    input: 2, output: 8, cached: 0.04, source: 'https://api-docs.deepseek.com/zh-cn/quick_start/pricing', checked: '2026-12-02',
    note: '高峰价；其余时段半价',
  },
  'volcengine/doubao-seed-2-1-pro': { input: 6, output: 30, cached: 1.2, source: 'https://docs.volcengine.com/docs/ark/model-pricing', checked: '2026-12-02', note: '标准在线推理' },
  'volcengine/doubao-seed-2-1-lite': { input: 0.8, output: 2.7, cached: 0.16, source: 'https://docs.volcengine.com/docs/ark/model-pricing', checked: '2026-12-02', note: '标准在线推理' },
  'hunyuan/hy4': { input: 6, output: 18, cached: 0.3, source: 'https://cloud.tencent.com/product/tokenhub', checked: '2026-12-03' },
  'moonshot/kimi-k3.1-pro': { input: 13, output: 68, cached: 1.3, source: 'Kimi 开放平台大陆官方刊例', checked: '2026-12-03' },
  'moonshot/kimi-k3.1-pro-highspeed': { input: 26, output: 136, cached: 1.3, source: 'Kimi 开放平台大陆官方刊例', checked: '2026-12-03' },
  'moonshot/kimi-k3': { input: 20, output: 100, cached: 2, source: 'Kimi 开放平台大陆官方刊例', checked: '2026-12-03' },
  'moonshot/kimi-k2.7-code': { input: 6.5, output: 27, cached: 1.3, source: 'Kimi 开放平台大陆官方刊例', checked: '2026-12-03' },
  'hunyuan/hy4-flash': { input: 0.5, output: 2, cached: 0.02, source: '腾讯云 TokenHub Hy4 Flash 官方刊例', checked: '2026-12-03' },
  'moonshot/kimi-k2.6': { input: 6.5, output: 27, cached: 1.1, source: 'Kimi 开放平台大陆官方刊例', checked: '2026-12-03' },
  'zhipu/glm-5.3': { input: 8, output: 28, cached: 2, source: '多家第三方报道一致（智谱 8 月 21 日公布）', checked: '2026-12-02', estimate: true },
  'zhipu/glm-5.3-flash': { input: usd(0.15), output: usd(0.5), cached: usd(0.03), source: '第三方报道的 Z.ai 美元价', checked: '2026-12-02', estimate: true },
  'anthropic/claude-opus-5-5': { input: usd(4), output: usd(20), cached: usd(0.2), source: 'Anthropic 官方模型表（Opus 5.5：输入 4、输出 20、缓存读 0.2 美元/百万）', checked: '2026-12-07', note: '思考 token 按输出计费' },
  'anthropic/claude-sonnet-5-5': { input: usd(2), output: usd(10), cached: usd(0.1), source: 'Anthropic 官方模型表（Sonnet 5.5：输入 2、输出 10、缓存读 0.1 美元/百万）', checked: '2026-12-10', note: '思考 token 按输出计费' },
  'openai/gpt-6.3-astra': { input: usd(8), output: usd(40), cached: usd(0.4), source: 'https://developers.openai.com/api/docs/pricing', checked: '2026-12-12' },
  'openai/gpt-6.2-astra': { input: usd(8), output: usd(40), cached: usd(0.4), source: 'https://developers.openai.com/api/docs/models/gpt-6.2-astra', checked: '2026-12-03' },
  'openai/gpt-6.2-sol': { input: usd(2), output: usd(10), cached: usd(0.1), source: 'https://developers.openai.com/api/docs/models/gpt-6.2-sol', checked: '2026-12-10' },
  'google/gemini-4-carbon': { input: usd(2), output: usd(10), source: 'https://blog.google/innovation-and-ai/models-and-research/gemini-models/gemini-4-carbon-now-available/', checked: '2026-12-03', note: '官方公布起步刊例，缓存折扣未单列' },
  'google/gemini-4-argon': {
    input: usd(4), output: usd(20), cached: usd(0.2), source: '第三方汇总（12 月 1 日起的标准价）', checked: '2026-12-02', estimate: true,
  },
  'google/gemini-3.5-flash': { input: usd(1.5), output: usd(9), cached: usd(0.15), source: '第三方汇总', checked: '2026-12-02', estimate: true },
  // TypeSafe Jev bills input tokens only.
  'typesafe/jev': { input: usd(0.042), output: 0, source: 'lab 意图模块原有单价（0.042 美元/百万）', checked: '2026-12-02' },
};

export function priceFor(model: string): Price | undefined {
  return PRICES[model.startsWith('typesafe/') ? 'typesafe/jev' : model];
}

/** CNY for one call, or null when the model has no price. `cachedTokens` are part of `inputTokens`. */
export function costCny(model: string, inputTokens: number, outputTokens: number, cachedTokens = 0): number | null {
  const p = priceFor(model);
  if (!p) return null;
  const cached = Math.min(Math.max(cachedTokens, 0), inputTokens);
  return ((inputTokens - cached) * p.input + cached * (p.cached ?? p.input) + outputTokens * p.output) / 1_000_000;
}
