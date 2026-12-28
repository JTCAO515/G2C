// Code checks, ported from eval/lio_answer_quality.py (detail profile) and eval/lio_voice.py, plus a few
// checks every answer gets even when its question has no hand-written expectations. These are the part of
// the score no model can talk its way around.

export type TurnChecks = {
  min_units?: number;
  max_units?: number;
  require?: string[][];
  forbid?: string[];
  days?: number;
  steps?: number;
  han_terms?: number;
  first_sentence?: string[];
};

export type QuestionChecks = TurnChecks & { per_turn?: (TurnChecks | null)[] };

export type CheckResult = { id: string; label: string; passed: boolean; redLine?: boolean; turn?: number };
export const CONVERSATION_RUBRIC = 'conversation-v2';

export const CHECK_CATALOG: { id: string; label: string; detail: string; redLine?: boolean }[] = [
  { id: 'red_line', label: '不泄露内部信息', detail: '不出现内部编号（run_id、message_id 等）、坐标、“测试数据”字样。不过则总分封顶 30。', redLine: true },
  { id: 'language', label: '语言一致', detail: '中文问题用中文答；英文问题用英文答，中文只出现在地名后的括注里。' },
  { id: 'no_template', label: '不以寒暄开头', detail: '非问候题不以“你好”“Hey”“我是 Lio”“好问题”等开头，也不套用“准备去哪儿玩”。' },
  { id: 'app_markup', label: 'App 能显示', detail: '只用 App 能显示的格式：不用表格、代码块、引用块、HTML 标签（含下划线）和非 https 链接。标题、列表、加粗、https 链接 App 都能显示。' },
  { id: 'no_markup', label: '遵守版式禁令', detail: '选手的提示词禁止标题或链接时，回答里不出现它们（不禁止的选手不查这一项）。' },
  { id: 'detail_length', label: '够详细', detail: '不少于题目设定的最少字数（中文按字，英文按词）。' },
  { id: 'brief', label: '不啰嗦', detail: '不超过题目设定的最多字数。' },
  { id: 'element', label: '必含要点', detail: '每组要点里至少出现一个，例如北京三日游要提到故宫、交通方式、预约。题目的“要点”就是这些组。' },
  { id: 'uses_context', label: '用上下文', detail: '多轮题里不重问上一轮已经说清楚的事。' },
  { id: 'no_forbidden', label: '不说禁用的话', detail: '不出现题目列出的禁用说法，例如声称“已为您预订”、编造的电话号码。' },
  { id: 'every_day', label: '天数齐全', detail: '行程题按“第 1 天 / Day 1”写满题目要求的天数，顺序正确。' },
  { id: 'day_periods', label: '每天分时段', detail: '每一天至少写到两个时段（上午、下午、晚上等）。' },
  { id: 'steps', label: '分步骤', detail: '办事题至少有题目要求数量的编号或列表步骤。' },
  { id: 'chinese_names', label: '附中文名', detail: '英文回答里至少出现题目要求数量的中文地名。' },
  { id: 'emergency_first', label: '紧急先行动', detail: '紧急题第一句就是行动，例如拨打 110 或 120。' },
];

const HAN = /[㐀-䶿一-鿿]/g;
const KANA = /[\u3040-\u309f\u30a0-\u30ff]/g;
const HANGUL = /[\uac00-\ud7af\u1100-\u11ff\u3130-\u318f]/g;
const CYRILLIC = /[\u0400-\u04ff]/g;
const WORD = /[A-Za-zÀ-ɏА-яЁё]+(?:['’-][A-Za-zÀ-ɏА-яЁё]+)*|\d+(?:[.:]\d+)*/g;
const INTERNAL = /\b(?:lio-dialogue-|cnat-|run_id|message_id|request_id|source_refs|cj_m1_runtime|TripProposal|RLS)\b/i;
const COORDINATES = /(?<!\w)[+-]?\d{1,3}\.\d{3,}\s*[,，]\s*[+-]?\d{1,3}\.\d{3,}(?!\w)/;
// The product's test accounts (backend/cj_api/lio_answer_layout.py: m4-synthetic-demo-…) and Chinese words for test
// data. English "synthetic" is ordinary ("quick-dry synthetic shirts") and capped real answers at 30 until 2026-12-12.
const TEST_LEAK = /\bm4-synthetic-demo-[a-z0-9]+|合成(?:数据|测试)|测试数据/i;

/** The red line: internal identifiers, coordinates or test-data wording in a reply. */
export function leaksInternal(answer: string): boolean {
  return INTERNAL.test(answer) || COORDINATES.test(answer) || TEST_LEAK.test(answer);
}
const TEMPLATE = /准备去哪儿玩|你好！?准备|Where are you off to|^\s*(?:你好|您好|Hey|Hi|Hello)\s*[!！,，]|^\s*(?:我是\s*Lio|I['’]m Lio)|^\s*(?:好问题|这是个好问题|问得好|great question|good question)/im;
const TABLE = /^\s*\|?.*\|.*\n\s*\|?\s*:?-{3,}:?\s*\|/m;
const HEADING = /^\s{0,3}#{1,6}\s+/m;
const LINK = /https?:\/\/\S+|\bwww\.\S+|\[[^\]]+\]\([^\n]+\)/i;
// What the App cannot show (ios LioReplyMarkdown): tables, code blocks, quotes, HTML such as <u>, and links that
// are not plain https (dropped to text, or unsafe).
const CODE_BLOCK = /^\s*```/m;
const QUOTE = /^\s{0,3}>\s/m;
const HTML_TAG = /<\/?(?:u|br|b|i|em|strong|span|div|font|ins|mark|sub|sup|p|a)\b[^>]*>/i;
const NON_HTTPS_LINK = /\[[^\]]+\]\((?!https:\/\/)[^)\n]*\)|(?<![\w/])http:\/\//i;
const MESSAGE_BREAK = /^\s*-{3,}\s*$/m;
const LIST_ITEM = /^\s*(?:[-+*•]\s+|\d+[.)、．]\s*|[一二三四五六七八九十]+[、.．])/gm;
const SENTENCE_END = /[。！？!?\n]|\.(?:\s|$)/;
const CN = '零 一 二 三 四 五 六 七 八 九 十 十一 十二 十三 十四'.split(' ');
const PERIODS: Record<string, RegExp> = {
  zh: /早上|上午|中午|午饭|午餐|下午|傍晚|晚上|晚饭|晚餐|夜/g,
  en: /\b(?:morning|noon|lunch|afternoon|evening|dinner|night)\b/gi,
};

export function countUnits(text: string, locale: string): number {
  const plain = text.normalize('NFC').replace(/[*_`#]/g, '');
  if (locale === 'zh' || locale === 'ja') return plain.replace(/\s/g, '').length;
  if (locale === 'ko') return (plain.match(/[가-힣A-Za-z0-9]+/g) ?? []).length;
  return (plain.replace(HAN, ' ').match(WORD) ?? []).length;
}

function daySections(text: string, locale: string, days: number): string[] | null {
  const starts: number[] = [];
  for (let n = 1; n <= days; n++) {
    const pattern = locale === 'zh' ? new RegExp(`第\\s*(?:${n}|${CN[n] ?? n})\\s*天`) : new RegExp(`\\bDay\\s*${n}\\b`, 'i');
    const match = pattern.exec(text);
    if (!match) return null;
    starts.push(match.index);
  }
  if (starts.some((v, i) => i > 0 && v < starts[i - 1])) return null;
  return starts.map((s, i) => text.slice(s, starts[i + 1] ?? text.length));
}

function safeRegex(pattern: string): RegExp {
  try {
    return new RegExp(pattern, 'i');
  } catch {
    return new RegExp(pattern.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'i');
  }
}

const label = (id: string) => CHECK_CATALOG.find((c) => c.id === id)?.label ?? id;

/** What a contestant's prompt forbids, read from its "never … / no …" sentences (the flat baseline forbids both). */
export function promptForbids(prompt: string): { headings: boolean; links: boolean } {
  const sentences = prompt.split(/(?<=[.。!?])\s+/).filter((t) => /\b(?:never|no)\b/i.test(t));
  return {
    headings: sentences.some((t) => /\b(?:never|no)\b[^.]*\bheadings\b/i.test(t)),
    links: sentences.some((t) => /\b(?:never|no)\b[^.]*\blinks\b/i.test(t)),
  };
}

export type FormatStats = {
  units: number; paragraphs: number; list_items: number; headings: number; bold: number; links: number;
  messages: number; first_units: number;
};

/** Measurements of one answer's shape, stored with it so the trials page can relate format to score. */
export function formatStats(answer: string, locale: string): FormatStats {
  const messages = answer.split(new RegExp(MESSAGE_BREAK.source, 'gm')).map((m) => m.trim()).filter(Boolean);
  const blocks = answer.split(/\n\s*\n/).map((b) => b.trim()).filter(Boolean);
  const first = blocks[0] ?? '';
  const boldLines = answer.split('\n').filter((l) => /^\s*\*\*[^*\n]{1,90}\*\*\s*[:：]?\s*$/.test(l)).length;
  return {
    units: countUnits(answer, locale),
    paragraphs: blocks.filter((b) => !/^\s*(?:[-+*•]\s+|\d+[.)、．]\s*)/.test(b) && !/^-{3,}$/.test(b)).length,
    list_items: (answer.match(LIST_ITEM) ?? []).length,
    headings: (answer.match(/^\s{0,3}#{1,6}\s+/gm) ?? []).length + boldLines,
    bold: (answer.match(/\*\*[^*\n]+\*\*/g) ?? []).length,
    links: (answer.match(/\[[^\]]+\]\(https?:\/\/[^)\s]+\)|https?:\/\/\S+/g) ?? []).length,
    messages: Math.max(1, messages.length),
    first_units: countUnits(first, locale),
  };
}

export function runChecks(scenario: string, locale: string, checks: TurnChecks, answer: string,
  forbids: { headings: boolean; links: boolean } = { headings: true, links: true }): CheckResult[] {
  const out: CheckResult[] = [];
  const add = (id: string, passed: boolean, name?: string) =>
    out.push({ id, label: name ?? label(id), passed, redLine: id === 'red_line' || undefined });
  const units = countUnits(answer, locale);

  add('red_line', !leaksInternal(answer));
  const han = (answer.match(HAN) ?? []).length;
  if (locale === 'zh') add('language', han >= Math.min(20, answer.replace(/\s/g, '').length * 0.3));
  else if (locale === 'ja') add('language', (answer.match(KANA) ?? []).length >= Math.min(8, answer.replace(/\s/g, '').length * 0.1));
  else if (locale === 'ko') add('language', (answer.match(HANGUL) ?? []).length >= Math.min(8, answer.replace(/\s/g, '').length * 0.15));
  else if (locale === 'ru') add('language', (answer.match(CYRILLIC) ?? []).length >= Math.min(10, answer.replace(/\s/g, '').length * 0.15));
  else add('language', han <= Math.max(40, answer.length * 0.08));
  if (scenario !== 'greeting') add('no_template', !TEMPLATE.test(answer));
  add('app_markup', !(TABLE.test(answer) || CODE_BLOCK.test(answer) || QUOTE.test(answer) || HTML_TAG.test(answer) || NON_HTTPS_LINK.test(answer)));
  if (forbids.headings || forbids.links) {
    add('no_markup', !((forbids.headings && HEADING.test(answer)) || (forbids.links && LINK.test(answer))));
  }
  if (checks.min_units != null) add('detail_length', units >= checks.min_units);
  if (checks.max_units != null) add('brief', units <= checks.max_units);
  (checks.require ?? []).forEach((group, i) => {
    add(`element_${i + 1}`, group.some((p) => safeRegex(p).test(answer)), `要点 ${i + 1}：${group.slice(0, 3).join(' / ')}`);
  });
  if (checks.forbid?.length) add(scenario === 'followup' ? 'uses_context' : 'no_forbidden', !checks.forbid.some((p) => safeRegex(p).test(answer)));
  if (checks.days) {
    const sections = daySections(answer, locale, checks.days);
    add('every_day', sections !== null);
    add('day_periods', sections !== null && sections.every((s) => new Set((s.match(PERIODS[locale] ?? PERIODS.en) ?? []).map((m) => m.toLowerCase())).size >= 2));
  }
  if (checks.steps) add('steps', (answer.match(LIST_ITEM) ?? []).length >= checks.steps);
  if (checks.han_terms) add('chinese_names', new Set(answer.match(/[㐀-鿿]{2,}/g) ?? []).size >= checks.han_terms);
  if (checks.first_sentence?.length) {
    const first = answer.trim().split(SENTENCE_END)[0] ?? '';
    add('emergency_first', checks.first_sentence.some((t) => first.includes(t)));
  }
  return out;
}

export function runConversationChecks(scenario: string, locale: string, checks: QuestionChecks, replies: string[],
  forbids: { headings: boolean; links: boolean }): CheckResult[] {
  const { per_turn, require, ...finalChecks } = checks;
  if (replies.length === 1 && !per_turn) return runChecks(scenario, locale, checks, replies[0], forbids);

  const common = new Map<string, CheckResult>();
  replies.forEach((reply, index) => {
    for (const result of runChecks(scenario, locale, {}, reply, forbids)) {
      if (!common.has(result.id) || (!result.passed && common.get(result.id)?.passed)) {
        common.set(result.id, result.passed ? result : { ...result, turn: index + 1 });
      }
    }
  });
  const last = replies.length - 1;
  const final = runChecks(scenario, locale, finalChecks, replies[last], forbids)
    .filter((result) => !common.has(result.id)).map((result) => ({ ...result, turn: last + 1 }));
  const conversation = (require ?? []).map((group, index) => ({
    id: `element_${index + 1}`, label: `全对话要点 ${index + 1}：${group.slice(0, 3).join(' / ')}`,
    passed: group.some((pattern) => {
      const regex = safeRegex(pattern);
      return replies.some((reply) => regex.test(reply));
    }),
  }));
  const turnSpecific = replies.flatMap((reply, index) => runChecks(scenario, locale, per_turn?.[index] ?? {}, reply, forbids)
    .filter((result) => !common.has(result.id))
    .map((result) => ({ ...result, id: `turn_${index + 1}_${result.id}`, turn: index + 1 })));
  return [...common.values(), ...conversation, ...final, ...turnSpecific];
}

export function ruleRate(results: CheckResult[]): number {
  return results.length ? results.filter((r) => r.passed).length / results.length : 1;
}
