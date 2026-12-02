'use server';
// Everything a person can change from the pages. Long work (a round, a new prompt) runs after the response
// with after(), so the page returns at once and the result shows on the next refresh.
import { after } from 'next/server';
import { cookies } from 'next/headers';
import { redirect } from 'next/navigation';
import { revalidatePath } from 'next/cache';
import { checkPassword, COOKIE, requireAuth } from '@/lib/auth';
import { getSettings, json, logEvent, newId, one, q, saveSettings } from '@/lib/db';
import { evolve, generateQuestions, tick } from '@/lib/engine';
import { requestHarnessReport } from '@/lib/harness';

const text = (form: FormData, key: string) => String(form.get(key) ?? '').trim();
const lines = (value: string) => value.split('\n').map((l) => l.trim()).filter(Boolean);

export async function login(form: FormData) {
  const session = checkPassword(text(form, 'password'));
  if (!session) redirect('/login?error=1');
  (await cookies()).set(COOKIE, session, { httpOnly: true, secure: process.env.NODE_ENV === 'production', sameSite: 'lax', path: '/', maxAge: 60 * 60 * 24 * 30 });
  redirect('/');
}

export async function logout() {
  (await cookies()).delete(COOKIE);
  redirect('/login');
}

function background(work: () => Promise<unknown>, label: string) {
  after(async () => {
    try {
      await work();
    } catch (error) {
      await logEvent('error', `${label}失败：${String((error as Error).message ?? error)}`);
    }
  });
}

export async function runNow() {
  await requireAuth();
  background(() => tick({ force: true }), '手动运行');
  await logEvent('manual', '手动触发了一轮');
  revalidatePath('/');
}

export async function setPaused(form: FormData) {
  await requireAuth();
  const paused = text(form, 'paused') === '1';
  await saveSettings({ paused });
  await logEvent('manual', paused ? '已暂停自动运行' : '已恢复自动运行');
  revalidatePath('/');
}

export async function evolveNow() {
  await requireAuth();
  background(async () => evolve(await getSettings()), '手动进化');
  revalidatePath('/');
}

export async function generateNow() {
  await requireAuth();
  background(async () => generateQuestions(await getSettings(), 5), '手动出题');
  revalidatePath('/questions');
}

// ---------- questions ----------
export async function addQuestion(form: FormData) {
  await requireAuth();
  const turns = lines(text(form, 'turns'));
  const locale = text(form, 'locale') === 'en' ? 'en' : 'zh';
  const scenario = text(form, 'scenario') || 'practical';
  if (!turns.length) redirect('/questions?error=turns');
  const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const require = lines(text(form, 'key_points')).map((l) => l.split(/[\/,，、]/).map((w) => w.trim()).filter(Boolean).map(escape)).filter((g) => g.length);
  const checks: Record<string, unknown> = {};
  if (require.length) checks.require = require;
  const days = Number(text(form, 'days'));
  if (days > 0 && days <= 14) checks.days = days;
  const id = newId('q');
  await q(
    `insert into questions (id, source, author, locale, scenario, turns, checks, why, reference_answer, priority)
     values ($1,'manual','JT',$2,$3,$4::jsonb,$5::jsonb,$6,$7,10)`,
    [id, locale, scenario, json(turns), json(checks), text(form, 'why') || null, text(form, 'reference') || null],
  );
  await logEvent('question', `你出了一道题：${turns[0].slice(0, 60)}`, id);
  if (form.get('run_now')) background(() => tick({ questionId: id, force: true }), '作答');
  redirect(`/questions/${id}`);
}

export async function runQuestion(form: FormData) {
  await requireAuth();
  const id = text(form, 'id');
  background(() => tick({ questionId: id, force: true }), '作答');
  revalidatePath(`/questions/${id}`);
}

export async function setQuestionStatus(form: FormData) {
  await requireAuth();
  const id = text(form, 'id');
  await q(`update questions set status = $2 where id = $1`, [id, text(form, 'status') === 'retired' ? 'retired' : 'active']);
  revalidatePath(`/questions/${id}`);
  revalidatePath('/questions');
}

export async function setReference(form: FormData) {
  await requireAuth();
  const id = text(form, 'id');
  await q(`update questions set reference_answer = $2 where id = $1`, [id, text(form, 'reference') || null]);
  revalidatePath(`/questions/${id}`);
}

// ---------- review ----------
export async function submitReview(form: FormData) {
  await requireAuth();
  const roundId = text(form, 'round_id');
  const pick = text(form, 'pick');
  const rewrite = text(form, 'rewrite');
  const note = text(form, 'note');
  const round = await one<{ question_id: string }>(`select question_id from rounds where id = $1`, [roundId]);
  if (!round) redirect('/review');
  await q(`insert into reviews (id, round_id, pick_answer_id, tie, rewrite, note) values ($1,$2,$3,$4,$5,$6)`,
    [newId('rv'), roundId, pick && pick !== 'tie' ? pick : null, pick === 'tie', rewrite || null, note || null]);
  if (rewrite) await q(`update questions set reference_answer = $2 where id = $1`, [round.question_id, rewrite]);
  if (note) {
    await q(`insert into rules (id, text, source, round_id) values ($1,$2,'JT',$3)`, [newId('rule'), note, roundId]);
    await logEvent('rule', `新规则：${note.slice(0, 80)}`, roundId);
  }
  await q(`update rounds set reviewed = true where id = $1`, [roundId]);
  revalidatePath('/review');
  redirect(text(form, 'next') === 'stay' ? `/rounds/${roundId}?reveal=1` : '/review');
}

export async function addRule(form: FormData) {
  await requireAuth();
  const value = text(form, 'text');
  if (value) await q(`insert into rules (id, text, source) values ($1,$2,'JT')`, [newId('rule'), value]);
  revalidatePath('/criteria');
}

export async function toggleRule(form: FormData) {
  await requireAuth();
  await q(`update rules set status = case when status = 'active' then 'off' else 'active' end where id = $1`, [text(form, 'id')]);
  revalidatePath('/criteria');
}

// ---------- contestants ----------
export async function toggleContestant(form: FormData) {
  await requireAuth();
  await q(`update contestants set enabled = not enabled where id = $1`, [text(form, 'id')]);
  revalidatePath('/contestants');
}

export async function recommendContestant(form: FormData) {
  await requireAuth();
  const id = text(form, 'id');
  await q(`update contestants set recommended = not recommended where id = $1`, [id]);
  await logEvent('recommend', `标记/取消“推荐进产品”：${id}`, id);
  revalidatePath('/contestants');
}

export async function addContestant(form: FormData) {
  await requireAuth();
  const model = text(form, 'model');
  if (!/^[a-z0-9-]+\/[A-Za-z0-9._:-]+$/.test(model)) redirect('/contestants?error=model');
  const promptId = text(form, 'prompt_id') || 'p-baseline';
  await q(`insert into contestants (id, label, model, thinking, prompt_id, grp) values ($1,$2,$3,$4,$5,$6)`,
    [newId('c'), text(form, 'label') || model, model, form.get('thinking') === 'on', promptId, text(form, 'grp') === 'prod' ? 'prod' : 'ref']);
  revalidatePath('/contestants');
}

// ---------- settings ----------
export async function updateSettings(form: FormData) {
  await requireAuth();
  const models = (key: string) => lines(text(form, key).replace(/[,，]/g, '\n'));
  const num = (key: string, min: number, max: number, fallback: number) => {
    const n = Number(text(form, key));
    return Number.isFinite(n) && n >= min && n <= max ? Math.round(n) : fallback;
  };
  const current = await getSettings();
  await saveSettings({
    judges: models('judges').length ? models('judges') : current.judges,
    generators: models('generators').length ? models('generators') : current.generators,
    reflectors: models('reflectors').length ? models('reflectors') : current.reflectors,
    dailyCallLimit: num('dailyCallLimit', 1, 100000, current.dailyCallLimit),
    evolveEvery: num('evolveEvery', 1, 1000, current.evolveEvery),
    generateEvery: num('generateEvery', 1, 1000, current.generateEvery),
    generatedPoolTarget: num('generatedPoolTarget', 0, 5000, current.generatedPoolTarget),
    maxProdVariants: num('maxProdVariants', 1, 10, current.maxProdVariants),
    judgesPerRound: num('judgesPerRound', 1, 7, current.judgesPerRound),
    refPerRound: num('refPerRound', 0, 12, current.refPerRound),
    analysts: models('analysts').length ? models('analysts') : current.analysts,
    synthesizers: models('synthesizers').length ? models('synthesizers') : current.synthesizers,
    analystsPerReport: num('analystsPerReport', 1, 6, current.analystsPerReport),
    harnessEvery: num('harnessEvery', 5, 10000, current.harnessEvery),
    harnessWindow: num('harnessWindow', 10, 2000, current.harnessWindow),
    harnessTestRounds: num('harnessTestRounds', 3, 500, current.harnessTestRounds),
    maxHarnessTests: num('maxHarnessTests', 0, 6, current.maxHarnessTests),
  });
  await logEvent('settings', '更新了设置');
  revalidatePath('/settings');
}

// ---------- harness reports ----------
export async function harnessNow() {
  await requireAuth();
  // The next run of /api/harness/run (cron, every 5 minutes, 800 s limit) picks the request up. A server action
  // cannot hold a report: its function stops at 300 s, and analysis plus synthesis can take longer.
  await requestHarnessReport();
  await logEvent('manual', '手动要求生成 harness 报告');
  revalidatePath('/harness');
}

export async function decideHarnessItem(form: FormData) {
  await requireAuth();
  const id = text(form, 'id');
  const decision = ['adopt', 'reject', 'later', 'pending'].includes(text(form, 'decision')) ? text(form, 'decision') : 'pending';
  const item = await one<{ report_id: string; contestant_id: string | null; test_status: string }>(
    `update harness_items set decision = $2, note = $3, decided_at = now() where id = $1 returning report_id, contestant_id, test_status`,
    [id, decision, text(form, 'note') || null]);
  if (!item) redirect('/harness');
  // A rejected item stops its lab test so it does not keep using rounds.
  if (decision === 'reject' && item.contestant_id && item.test_status === 'running') {
    await q(`update contestants set enabled = false where id = $1`, [item.contestant_id]);
  }
  revalidatePath(`/harness/${item.report_id}`);
  redirect(`/harness/${item.report_id}#${id}`);
}
