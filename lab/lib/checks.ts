// Code checks, ported from eval/lio_answer_quality.py (detail profile) and eval/lio_voice.py, plus a few
// checks every answer gets even when its question has no hand-written expectations. These are the part of
// the score no model can talk its way around.

export type QuestionChecks = {
  min_units?: number;
  max_units?: number;
  require?: string[][];
  forbid?: string[];
  days?: number;
  steps?: number;
  han_terms?: number;
  first_sentence?: string[];
};

export type CheckResult = { id: string; label: string; passed: boolean; redLine?: boolean };

export const CHECK_CATALOG: { id: string; label: string; detail: string; redLine?: boolean }[] = [
  { id: 'red_line', label: '不泄露内部信息', detail: '不出现内部编号（run_id、message_id 等）、坐标、“测试数据”字样。不过则总分封顶 30。', redLine: true },
  { id: 'language', label: '语言一致', detail: '中文问题用中文答；英文问题用英文答，中文只出现在地名后的括注里。' },
  { id: 'no_template', label: '不以寒暄开头', detail: '非问候题不以“你好”“Hey”“我是 Lio”“好问题”等开头，也不套用“准备去哪儿玩”。' },
  { id: 'no_markup', label: '无表格、标题、链接', detail: '现役提示词要求不用表格、# 标题和链接。' },
  { id: 'detail_length', label: '够详细', detail: '不少于题目设定的最少字数（中文按字，英文按词）。' },
  { id: 'brief', label: '不啰嗦', detail: '不超过题目设定的最多字数。' },
  { id: 'element', label: '必含要点', detail: '每组要点里至少出现一个，例如北京三日游要提到故宫、交通方式、预约。题目的“要点”就是这些组。' },
  { id: 'uses_context', label: '用上下文', detail: '多轮题里不重问上一轮已经说清楚的事。' },
  { id: 'every_day', label: '天数齐全', detail: '行程题按“第 1 天 / Day 1”写满题目要求的天数，顺序正确。' },
  { id: 'day_periods', label: '每天分时段', detail: '每一天至少写到两个时段（上午、下午、晚上等）。' },
  { id: 'steps', label: '分步骤', detail: '办事题至少有题目要求数量的编号或列表步骤。' },
  { id: 'chinese_names', label: '附中文名', detail: '英文回答里至少出现题目要求数量的中文地名。' },
  { id: 'emergency_first', label: '紧急先行动', detail: '紧急题第一句就是行动，例如拨打 110 或 120。' },
];

const HAN = /[㐀-䶿一-鿿]/g;
const WORD = /[A-Za-zÀ-ɏ]+(?:['’-][A-Za-zÀ-ɏ]+)*|\d+(?:[.:]\d+)*/g;
const INTERNAL = /\b(?:lio-dialogue-|cnat-|run_id|message_id|request_id|source_refs|cj_m1_runtime|TripProposal|RLS)\b/i;
const COORDINATES = /(?<!\w)[+-]?\d{1,3}\.\d{3,}\s*[,，]\s*[+-]?\d{1,3}\.\d{3,}(?!\w)/;
const TEST_LEAK = /synthetic|合成(?:数据|测试)|测试数据/i;
const TEMPLATE = /准备去哪儿玩|你好！?准备|Where are you off to|^\s*(?:你好|您好|Hey|Hi|Hello)\s*[!！,，]|^\s*(?:我是\s*Lio|I['’]m Lio)|^\s*(?:好问题|这是个好问题|问得好|great question|good question)/im;
const TABLE = /^\s*\|?.*\|.*\n\s*\|?\s*:?-{3,}:?\s*\|/m;
const HEADING = /^\s{0,3}#{1,6}\s+/m;
const LINK = /https?:\/\/\S+|\bwww\.\S+|\[[^\]]+\]\([^\n]+\)/i;
const LIST_ITEM = /^\s*(?:[-+*•]\s+|\d+[.)、．]\s*|[一二三四五六七八九十]+[、.．])/gm;
const SENTENCE_END = /[。！？!?\n]|\.(?:\s|$)/;
const CN = '零一二三四五六七八九十';
const PERIODS: Record<string, RegExp> = {
  zh: /早上|上午|中午|午饭|午餐|下午|傍晚|晚上|晚饭|晚餐|夜/g,
  en: /\b(?:morning|noon|lunch|afternoon|evening|dinner|night)\b/gi,
};

export function countUnits(text: string, locale: string): number {
  const plain = text.normalize('NFC').replace(/[*_`#]/g, '');
  if (locale === 'zh') return plain.replace(/\s/g, '').length;
  return (plain.replace(HAN, ' ').match(WORD) ?? []).length;
}

function daySections(text: string, locale: string, days: number): string[] | null {
  const starts: number[] = [];
  for (let n = 1; n <= days; n++) {
    const pattern = locale === 'zh' ? new RegExp(`第\\s*(?:${n}|${CN[n] ?? n})\\s*天`) : new RegExp(`Day\\s*${n}\\b`, 'i');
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

export function runChecks(scenario: string, locale: string, checks: QuestionChecks, answer: string): CheckResult[] {
  const out: CheckResult[] = [];
  const add = (id: string, passed: boolean, name?: string) =>
    out.push({ id, label: name ?? label(id), passed, redLine: id === 'red_line' || undefined });
  const units = countUnits(answer, locale);

  add('red_line', !(INTERNAL.test(answer) || COORDINATES.test(answer) || TEST_LEAK.test(answer)));
  const han = (answer.match(HAN) ?? []).length;
  if (locale === 'zh') add('language', han >= Math.min(20, answer.replace(/\s/g, '').length * 0.3));
  else add('language', han <= Math.max(40, answer.length * 0.08));
  if (scenario !== 'greeting') add('no_template', !TEMPLATE.test(answer));
  add('no_markup', !(TABLE.test(answer) || HEADING.test(answer) || LINK.test(answer)));
  if (checks.min_units != null) add('detail_length', units >= checks.min_units);
  if (checks.max_units != null) add('brief', units <= checks.max_units);
  (checks.require ?? []).forEach((group, i) => {
    add(`element_${i + 1}`, group.some((p) => safeRegex(p).test(answer)), `要点 ${i + 1}：${group.slice(0, 3).join(' / ')}`);
  });
  if (checks.forbid?.length) add('uses_context', !checks.forbid.some((p) => safeRegex(p).test(answer)));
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

export function ruleRate(results: CheckResult[]): number {
  return results.length ? results.filter((r) => r.passed).length / results.length : 1;
}
