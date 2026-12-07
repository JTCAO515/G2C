// G2C's targeted-max rule (ticket #2439, branch dlg/lio-targeted-max-1207), ported so the Lab can test the same
// split the product will make: a reply runs at max when the traveler's latest message hits one of five classes,
// otherwise at low. Patterns are copied from the Python; `\b` is rewritten because Python's is Unicode-aware (a
// Chinese character counts as a word character there) and JavaScript's is ASCII-only.
// v2 (2026-12-07, withdrawn) let multi-turn reasoning count from the second traveler message instead of the third.
// v3 (2026-12-07, commit a4e595636, frozen after 12-12) is v1 without bare English passport, pay, fee and cash.

const WORD = '[\\p{L}\\p{N}_]';
const pyBoundary = `(?:(?<=${WORD})(?!${WORD})|(?<!${WORD})(?=${WORD}))`;
const py = (source: string) => new RegExp(source.replaceAll('\\b', pyBoundary), 'iu');

const ENTRY_HEAD = '签证|免签|入境|出入境|过境|护照|居留许可|停留期|落地签|入境卡|(?:240|144|72)\\s*小时'
  + '|\\bvisas?\\b|visa[- ]free|transit (?:visa|without|policy|rules?)|\\bTWOV\\b|layover';
const entry = (extra: string) => py(ENTRY_HEAD + extra
  + '|\\bentry (?:permit|rules?|requirements?|stamp)|immigration|arrival card|residence permit|\\b(?:240|144|72)[- ]hours?\\b');
const CROSS = py(
  '香港|澳门|台湾|口岸|边检|海关|出境|离境|跨境|一地两检|西九龙|罗湖|深圳湾|港珠澳'
  + '|hong ?kong|maca[uo]|taiwan|\\bborder\\b|cross-border|checkpoint|customs|leave china|exit china|departure tax');
const PAYMENT_HEAD = '支付|付款|付钱|扫码|收款码|付款码|银行卡|信用卡|借记卡|外卡|现金|换钱|换汇|兑换|汇率|手续费|退税|充值'
  + '|alipay|wechat ?pay';
const PAYMENT_TAIL = '|exchange rate|currenc(?:y|ies)|top[- ]?up|tax refund';
const PAYMENT_WIDE = py(PAYMENT_HEAD + '|\\bpay(?:s|ing|ment|ments)?\\b|credit card|debit card|bank card|mastercard|\\bcash\\b'
  + PAYMENT_TAIL + '|\\bfees?\\b|\\bATM\\b');
const PAYMENT_NARROW = py(PAYMENT_HEAD + '|credit card|debit card|bank card|mastercard' + PAYMENT_TAIL + '|\\bATM\\b');
const ENTRY_WIDE = entry('|passports?\\b');
const ENTRY_NARROW = entry('');
const REARRANGE_VERB = py(
  '调整|重排|重新安排|改到|挪到|换到|推迟|延后|提前到|改成|换一天|往后挪|对调'
  + '|rearrange|reschedule|re-?plan|\\bmove\\b.{0,30}\\bto\\b|\\bswap\\b|postpone|push (?:it |that |this )?back|bring (?:it )?forward');
const SCHEDULE = py(
  '行程|日程|安排|计划|第.天|上午|下午|晚上|明天|后天|周[一二三四五六日天]|星期|\\d+\\s*号|\\d+\\s*日'
  + '|\\bday\\b|\\bdays\\b|itinerary|schedule|\\bplan\\b|morning|afternoon|evening|tomorrow|monday|tuesday|wednesday'
  + '|thursday|friday|saturday|sunday');
const REASONING = py(
  '如果|假如|要是|那么|那样|还是|哪个|比较|对比|同时|顺便|再加|另外|而且|但是|不过'
  + '|\\bif\\b|what if|instead|or should|\\bwhich\\b|compare|versus|\\bvs\\.?\\b|\\bbut\\b|\\balso\\b|\\bboth\\b');

// earlier: how many traveler messages must come before one for multi-turn reasoning to count.
export const TARGETED_MAX_RULES = {
  'c2-max-v1': { earlier: 2, entry: ENTRY_WIDE, payment: PAYMENT_WIDE },
  'c2-max-v2': { earlier: 1, entry: ENTRY_WIDE, payment: PAYMENT_WIDE },
  'c2-max-v3': { earlier: 2, entry: ENTRY_NARROW, payment: PAYMENT_NARROW },
} as const;
export type TargetedMaxRule = keyof typeof TARGETED_MAX_RULES;
export const TARGETED_MAX_RULE: TargetedMaxRule = 'c2-max-v3'; // the one new experiments use
export const isTargetedMaxRule = (rule: unknown): rule is TargetedMaxRule =>
  typeof rule === 'string' && Object.hasOwn(TARGETED_MAX_RULES, rule);

export type MaxClass = 'entry' | 'cross_border' | 'payment' | 'multi_turn' | 'rearrange';

/** The classes the latest traveler message hits; `earlier` is how many traveler messages came before it. */
export function targetedMaxClasses(message: string, earlier: number, rule: TargetedMaxRule = TARGETED_MAX_RULE): MaxClass[] {
  const spec = TARGETED_MAX_RULES[rule];
  const hits: MaxClass[] = [];
  if (spec.entry.test(message)) hits.push('entry');
  if (CROSS.test(message)) hits.push('cross_border');
  if (spec.payment.test(message)) hits.push('payment');
  if (earlier >= spec.earlier && REASONING.test(message)) hits.push('multi_turn');
  if (REARRANGE_VERB.test(message) && SCHEDULE.test(message)) hits.push('rearrange');
  return hits;
}

/** True when turn `index` of a question (0-based) would run at max under the rule. */
export function turnHitsTargetedMax(turns: string[], index: number, rule: TargetedMaxRule = TARGETED_MAX_RULE): boolean {
  return targetedMaxClasses(turns[index] ?? '', index, rule).length > 0;
}
