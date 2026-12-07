// Checking a batch of hand-written questions before any is written. Pure (no database), so it can be tested.
import type { QuestionChecks } from './checks.ts';

export type ImportQuestion = {
  id: string | null; locale: 'zh' | 'en'; scenario: string; turns: string[]; checks: QuestionChecks;
  why: string | null; reference: string | null; tags: string[];
};

export type Batch = { batch: string; author?: string; note?: string; questions: unknown[] };

const ID = /^[a-z0-9][a-z0-9-]{2,63}$/;
const strings = (v: unknown, max: number) => Array.isArray(v) && v.every((s) => typeof s === 'string' && s.trim() && s.length <= max);

function checksOf(raw: unknown, where: string, errors: string[], turnCount?: number): QuestionChecks {
  if (raw === undefined || raw === null) return {};
  if (typeof raw !== 'object' || Array.isArray(raw)) { errors.push(`${where}：checks 应是对象`); return {}; }
  const c = raw as Record<string, unknown>;
  const out: QuestionChecks = {};
  for (const key of Object.keys(c)) {
    const v = c[key];
    switch (key) {
      case 'min_units': case 'max_units': case 'days': case 'steps': case 'han_terms':
        if (typeof v !== 'number' || !Number.isInteger(v) || v < 1 || v > 5000) errors.push(`${where}：${key} 应是 1–5000 的整数`);
        else out[key] = v;
        break;
      case 'per_turn':
        if (turnCount === undefined || !Array.isArray(v) || v.length !== turnCount) {
          errors.push(`${where}：per_turn 长度必须等于游客发言数，未设要求的轮填 null`);
        } else {
          out.per_turn = v.map((check, index) => check === null ? null : checksOf(check, `${where}第 ${index + 1} 轮`, errors));
        }
        break;
      case 'require':
        if (!Array.isArray(v) || !v.every((g) => strings(g, 80) && (g as string[]).length > 0)) errors.push(`${where}：require 应是“词组的数组”，例如 [["故宫","Forbidden City"]]`);
        else out.require = v as string[][];
        break;
      case 'forbid': case 'first_sentence':
        if (!strings(v, 120)) errors.push(`${where}：${key} 应是字符串数组`);
        else out[key] = v as string[];
        break;
      default:
        errors.push(`${where}：不认识的检查项 ${key}`);
    }
  }
  if (out.days && out.days > 14) errors.push(`${where}：days 最多 14`);
  return out;
}

export function validateBatch(raw: unknown, scenarios: Record<string, string>): { name: string; author: string | null; questions: ImportQuestion[]; errors: string[] } {
  const errors: string[] = [];
  const batch = (Array.isArray(raw) ? { batch: '', questions: raw } : raw) as Partial<Batch> | null;
  if (!batch || typeof batch !== 'object' || !Array.isArray(batch.questions)) {
    return { name: '', author: null, questions: [], errors: ['应是题目数组，或 {"batch": "名称", "questions": [...]}'] };
  }
  if (batch.questions.length > 300) errors.push('一次最多导入 300 道题');
  const questions: ImportQuestion[] = [];
  const seen = new Set<string>();
  batch.questions.slice(0, 300).forEach((item, i) => {
    const where = `第 ${i + 1} 题`;
    if (!item || typeof item !== 'object') { errors.push(`${where}：不是对象`); return; }
    const x = item as Record<string, unknown>;
    const turns = typeof x.turns === 'string' ? [x.turns] : x.turns;
    if (!strings(turns, 600) || !(turns as string[]).length || (turns as string[]).length > 4) { errors.push(`${where}：turns 应是 1–4 句游客发言，每句不超过 600 字`); return; }
    const locale = x.locale === 'en' ? 'en' : x.locale === 'zh' ? 'zh' : null;
    if (!locale) { errors.push(`${where}：locale 只能是 zh 或 en`); return; }
    const scenario = typeof x.scenario === 'string' && x.scenario in scenarios ? x.scenario : null;
    if (!scenario) { errors.push(`${where}：scenario 只能是 ${Object.keys(scenarios).join(' / ')}`); return; }
    if (scenario === 'followup' && (turns as string[]).length < 2) errors.push(`${where}：多轮追问题至少两句`);
    const id = typeof x.id === 'string' ? x.id : null;
    if (id !== null && !ID.test(id)) { errors.push(`${where}：id 只能用小写字母、数字和连字符`); return; }
    if (id && seen.has(id)) { errors.push(`${where}：id ${id} 重复`); return; }
    if (id) seen.add(id);
    const before = errors.length;
    const checks = checksOf(x.checks, where, errors, (turns as string[]).length);
    if (errors.length > before) return;
    const tags = Array.isArray(x.tags) ? x.tags.filter((t): t is string => typeof t === 'string' && t.length <= 40).slice(0, 12) : [];
    const textOf = (v: unknown, max: number) => (typeof v === 'string' && v.trim() ? v.trim().slice(0, max) : null);
    questions.push({ id, locale, scenario, turns: (turns as string[]).map((t) => t.trim()), checks, why: textOf(x.why, 300), reference: textOf(x.reference, 4000), tags });
  });
  const name = typeof batch.batch === 'string' ? batch.batch.trim().slice(0, 60) : '';
  return { name, author: typeof batch.author === 'string' ? batch.author.trim().slice(0, 60) : null, questions, errors };
}
