// Pure parts of the decision classifiers: the request shapes, reply parsing and list prices. No network and no
// database, so tests/decision.test.ts can load this file on its own.

export const INTENTS = {
  plan: 'Plan or change a trip itinerary: names where to go, how many days, what to fit in, or answers/edits/confirms an itinerary Lio is building (e.g. "three days", "make it indoor", "go ahead")',
  practical: 'Practical how-to: payments, internet/SIM, visas and entry, getting around in general, money, etiquette',
  recommendation: 'Recommendation or comparison: what to eat, where to go, which is better, without asking for an itinerary',
  emergency: 'Emergency: illness, injury, lost passport, police, being lost; needs immediate help',
  chat: 'Greeting, thanks, small talk, or asking who Lio is or what it can do',
} as const;
export type Intent = keyof typeof INTENTS;
export const INTENT_NAMES: Record<Intent, string> = { plan: '规划/改行程', practical: '实用办事', recommendation: '推荐比较', emergency: '紧急求助', chat: '问候闲聊' };

export const GATE_QUESTION = 'Does the current message need the trip-planning flow?';
export const GATE_CRITERIA = {
  true: 'It asks to create, change, confirm, save or cancel an itinerary, or it supplies trip details (destination, dates, number of days, party, fixed bookings), including a short reply to an itinerary question',
  false: 'A self-contained question that needs no itinerary: practical how-to, a recommendation, an emergency, a greeting or a question about Lio',
};

export type Turn = { role: 'user' | 'assistant'; content: string };

// Public list prices. Jev bills input tokens only; DashScope prices are CNY per million tokens.
export const USD_CNY = 7.2; // rough, for one currency on the page
const PRICES: Record<string, { input: number; output: number }> = {
  'typesafe/jev': { input: 0.042 * USD_CNY, output: 0 },
  'dashscope/tongyi-intent-detect-v3': { input: 0.4, output: 1 },
  'dashscope/qwen4-max': { input: 10, output: 30 },
  'dashscope/qwen3.8-flash': { input: 0.8, output: 2.7 },
};

export function priceOf(model: string, inputTokens: number, outputTokens: number): number {
  const key = model.startsWith('typesafe/') ? 'typesafe/jev' : model;
  const p = PRICES[key];
  return p ? (inputTokens * p.input + outputTokens * p.output) / 1_000_000 : 0;
}

function firstJsonObject(text: string): unknown {
  const fenced = text.match(/```(?:json)?\s*([\s\S]*?)```/);
  const body = fenced ? fenced[1] : text;
  const start = body.indexOf('{');
  const end = body.lastIndexOf('}');
  if (start < 0 || end <= start) throw new Error('no JSON object in reply');
  return JSON.parse(body.slice(start, end + 1));
}

// ---------- TypeSafe Jev ----------
export function jevRequest(history: Turn[], message: string, model: string) {
  const state = history.length
    ? { conversation_so_far: history.map((t) => ({ speaker: t.role === 'user' ? 'traveler' : 'Lio', text: t.content })), current_message: message }
    : { current_message: message };
  return {
    model,
    state,
    questions: {
      needs_planning: { type: 'noul', instructions: `${GATE_QUESTION} Judge only current_message, using the conversation for context.`, criteria: GATE_CRITERIA },
      intent: { type: 'choice', instructions: 'What does the traveler want with current_message? The traveler is a foreign visitor in China talking to Lio, a travel assistant.', criteria: INTENTS },
    },
  };
}

export type JevResponse = {
  model?: string;
  answers?: {
    needs_planning?: { noul?: number };
    intent?: { choice?: string; confidence?: number; probabilities?: Record<string, number> };
  };
  usage?: { input_tokens?: number; output_tokens?: number };
};

export function parseJev(body: JevResponse, skipBelow: number) {
  const p = body.answers?.needs_planning?.noul;
  if (typeof p !== 'number' || p < 0 || p > 1) throw new Error('Jev 回包缺少 needs_planning');
  const choice = body.answers?.intent?.choice;
  const intent = choice && choice in INTENTS ? (choice as Intent) : null;
  return { p, needsPlanning: p >= skipBelow, intent, confidence: body.answers?.intent?.confidence ?? null };
}

// Its documented "intent only" mode: one tag per intent; single letters keep the reply to one token.
const TAGS: Record<string, Intent> = { A: 'plan', B: 'practical', C: 'recommendation', D: 'emergency', E: 'chat' };

export function tongyiSystem(): string {
  const list = Object.fromEntries(Object.entries(TAGS).map(([tag, intent]) => [tag, INTENTS[intent]]));
  return `You are Qwen, created by Alibaba Cloud. You are a helpful assistant.\nYou should choose one tag from the tag list:\n${JSON.stringify(list)}\nJust reply with the chosen tag.`;
}

export function parseTongyi(text: string): Intent | null {
  const tag = text.trim().replace(/[^A-Z]/g, '').slice(0, 1);
  return TAGS[tag] ?? null;
}

export function llmSystem(): string {
  return [
    'You route messages for Lio, a travel assistant for foreign visitors in China. Do not answer the traveler.',
    `needs_planning: ${GATE_QUESTION} true = ${GATE_CRITERIA.true}. false = ${GATE_CRITERIA.false}.`,
    'intent: one of ' + Object.entries(INTENTS).map(([k, v]) => `"${k}" (${v})`).join('; ') + '.',
    'Judge only the last traveler message; earlier turns are context.',
    'Reply with one JSON object and nothing else: {"needs_planning":true,"intent":"plan"}',
  ].join('\n');
}

export function parseLlm(text: string): { needsPlanning: boolean; intent: Intent | null } {
  const value = firstJsonObject(text) as { needs_planning?: unknown; intent?: unknown };
  if (typeof value.needs_planning !== 'boolean') throw new Error('回包缺少 needs_planning');
  const intent = typeof value.intent === 'string' && value.intent in INTENTS ? (value.intent as Intent) : null;
  return { needsPlanning: value.needs_planning, intent };
}

