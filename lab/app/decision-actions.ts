'use server';
// Actions of the decision-model tab. Model work runs after the response (after()), like the main actions.
import { after } from 'next/server';
import { redirect } from 'next/navigation';
import { revalidatePath } from 'next/cache';
import { requireAuth } from '@/lib/auth';
import { logEvent, newId, q } from '@/lib/db';
import { CLASSIFIERS } from '@/lib/decision/classifiers';
import { decisionSettings, decisionTick, ensureSchema, saveDecisionSettings } from '@/lib/decision/runner';

const text = (form: FormData, key: string) => String(form.get(key) ?? '').trim();

export async function decisionRunNow(form: FormData) {
  await requireAuth();
  const rounds = Math.max(0, Math.min(3, Number(text(form, 'rounds')) || 0));
  const classify = Math.max(0, Math.min(60, Number(text(form, 'classify')) || 0));
  after(async () => {
    try {
      const report = await decisionTick({ force: true, classify, rounds });
      await logEvent('decision', `意图决策手动运行：分类 ${report.classified} 条，环节 ${report.rounds.length} 轮${report.skipped ? `（${report.skipped === true ? '无余额已跳过' : report.skipped}）` : ''}${report.errors.length ? `；错误：${report.errors.join('；').slice(0, 200)}` : ''}`);
    } catch (error) {
      await logEvent('error', `意图决策手动运行失败：${String((error as Error).message ?? error)}`);
    }
  });
  revalidatePath('/decision');
}

export async function decisionSetPaused(form: FormData) {
  await requireAuth();
  const paused = text(form, 'paused') === '1';
  await saveDecisionSettings({ paused });
  await logEvent('decision', paused ? '意图决策实验已暂停' : '意图决策实验已恢复');
  revalidatePath('/decision');
}

export async function decisionUpdateSettings(form: FormData) {
  await requireAuth();
  const current = await decisionSettings();
  const num = (key: string, min: number, max: number, fallback: number) => {
    const n = Number(text(form, key));
    return Number.isFinite(n) && n >= min && n <= max ? n : fallback;
  };
  const chosen = CLASSIFIERS.map((c) => c.id).filter((id) => form.get(`c_${id}`) === 'on');
  const jevModel = text(form, 'jevModel');
  const answerModel = text(form, 'answerModel');
  await saveDecisionSettings({
    skipBelow: num('skipBelow', 0.01, 0.99, current.skipBelow),
    classifyPerTick: Math.round(num('classifyPerTick', 0, 60, current.classifyPerTick)),
    e2ePerTick: Math.round(num('e2ePerTick', 0, 3, current.e2ePerTick)),
    dailyClassifyCap: Math.round(num('dailyClassifyCap', 0, 20000, current.dailyClassifyCap)),
    dailyE2ECap: Math.round(num('dailyE2ECap', 0, 500, current.dailyE2ECap)),
    jevModel: /^jev-[\w.-]+$/.test(jevModel) ? jevModel : current.jevModel,
    answerModel: /^[a-z0-9-]+\/[A-Za-z0-9._:-]+$/.test(answerModel) ? answerModel : current.answerModel,
    classifiers: chosen.length ? chosen : current.classifiers,
  });
  revalidatePath('/decision');
}

export async function decisionAddCase(form: FormData) {
  await requireAuth();
  await ensureSchema();
  const value = text(form, 'text');
  if (!value) redirect('/decision?error=text');
  const label = text(form, 'label') === 'consult' ? 'consult' : 'planning';
  await q(`insert into decision_cases_extra (id, text, label, locale) values ($1,$2,$3,$4)`,
    [newId('dcx'), value.slice(0, 2000), label, /[㐀-鿿]/.test(value) ? 'zh' : 'en']);
  revalidatePath('/decision');
}
