'use server';
// Everything a person can change from the pages. Long work (a round, a new prompt) runs after the response
// with after(), so the page returns at once and the result shows on the next refresh.
import { after } from 'next/server';
import { cookies } from 'next/headers';
import { redirect } from 'next/navigation';
import { revalidatePath } from 'next/cache';
import { checkPassword, COOKIE, requireAuth } from '@/lib/auth';
import { getSettings, json, logEvent, newId, one, q, saveSettings } from '@/lib/db';
import { refreshToday } from '@/lib/daily-rounds';
import { clearDigest, controlFocus, dispatchRound, savePick, saveShare } from '@/lib/focus';
import { DEFAULT_PICK, PICK_DAYS, SIZE } from '@/lib/focus-design';
import { evolve, generateQuestions, pickJudges } from '@/lib/engine';
import { preparePostTraining, runPostTraining } from '@/lib/post-training';
import { queueMatrix } from '@/lib/matrix';
import { queueManualPrompt, requestHarnessReport } from '@/lib/harness';
import { canAnswer } from '@/lib/model-policy';
import { clearProviderCooldown } from '@/lib/models';
import { isActiveProvider } from '@/lib/providers';
import { BUILTIN_BATCHES, validateBatch } from '@/lib/question-import';

const text = (form: FormData, key: string) => String(form.get(key) ?? '').trim();
const lines = (value: string) => value.split('\n').map((l) => l.trim()).filter(Boolean);

export async function login(form: FormData) {
  const session = checkPassword(text(form, 'password'));
  if (!session) redirect('/login?error=1');
  (await cookies()).set(COOKIE, session, { httpOnly: true, secure: process.env.NODE_ENV === 'production', sameSite: 'lax', path: '/', maxAge: 60 * 60 * 24 * 30 });
  redirect('/');
}

export async function refreshDailyRounds(form: FormData) {
  await requireAuth();
  const result = await refreshToday(text(form, 'day'), Number(text(form, 'limit')));
  revalidatePath('/');
  revalidatePath('/v1');
  redirect(`/v1?refresh=${result}`);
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

export async function changeFocus(form: FormData) {
  await requireAuth();
  const result = await controlFocus(text(form, 'intent'), text(form, 'expected'));
  revalidatePath('/');
  revalidatePath('/v1');
  revalidatePath('/focus');
  redirect(result === 'ok' ? '/focus' : '/focus?error=' + result);
}

/** Question ids from pasted text: bare ids or Lab links such as /questions/<id>, separated by spaces, commas or lines. */
const questionIds = (value: string) => value.split(/[\s,，、]+/).map(token => {
  const link = token.match(/\/questions\/([^/?#]+)/);
  try { return decodeURIComponent(link ? link[1] : token); } catch { return ''; }
}).filter(id => /^[\w.:-]{1,120}$/.test(id) && !/^https?:/.test(id));

/** How much of the day the 50-question series takes: 1 runs only the series, 0.5 alternates with the bank. */
export async function changeFocusShare(form: FormData) {
  await requireAuth();
  const ok = await saveShare(Number(text(form, 'share')));
  revalidatePath('/');
  revalidatePath('/v1');
  revalidatePath('/focus');
  redirect(ok ? '/focus' : '/focus?error=share');
}

/** Clears one generation's plain-language report; the series' next step writes it again with one Opus call. */
export async function rewriteFocusDigest(form: FormData) {
  await requireAuth();
  const id = text(form, 'id');
  const series = Number(text(form, 'series')) || 1;
  const ok = /^focus50-[a-z]+(?:-s\d+)?-\d+$/.test(id) && await clearDigest(id);
  revalidatePath('/focus');
  revalidatePath('/focus/reports');
  redirect(`/focus/reports?series=${series}${ok ? '&queued=' + encodeURIComponent(id) : '&error=rewrite'}`);
}

/** Changes how the next 50-question series is picked; nothing already running changes. */
export async function changeFocusPick(form: FormData) {
  await requireAuth();
  const intent = text(form, 'intent');
  const id = text(form, 'id');
  let error = '';
  await savePick(pick => {
    if (intent === 'counts') {
      const [low, common, high] = ['low', 'common', 'high'].map(key => Number(text(form, key)));
      if (![low, common, high].every(value => Number.isInteger(value) && value >= 0) || low + common + high !== SIZE) {
        error = 'pick_total';
        return {};
      }
      const days = text(form, 'days');
      if (days !== 'auto' && !(PICK_DAYS as readonly number[]).includes(Number(days))) {
        error = 'pick_days';
        return {};
      }
      return { low, common, high, days: days === 'auto' ? null : Number(days) };
    }
    if (intent === 'swap' && id) return { exclude: [...pick.exclude, id], include: pick.include.filter(item => item !== id) };
    if (intent === 'restore' && id) return { exclude: pick.exclude.filter(item => item !== id) };
    if (intent === 'restore_all') return { exclude: [] };
    if (intent === 'pin') {
      const ids = questionIds(text(form, 'ids'));
      return { include: [...pick.include, ...ids], exclude: pick.exclude.filter(item => !ids.includes(item)) };
    }
    if (intent === 'unpin' && id) return { include: pick.include.filter(item => item !== id) };
    if (intent === 'reset') return DEFAULT_PICK;
    return {};
  });
  revalidatePath('/focus');
  const back = text(form, 'back');
  redirect(back.startsWith('/questions/') ? back : '/focus' + (error ? '?error=' + error : '') + '#pick');
}

export async function runNow() {
  await requireAuth();
  background(() => dispatchRound({ force: true }), '手动运行');
  await logEvent('manual', '手动触发了一轮');
  revalidatePath('/');
  revalidatePath('/v1');
}

export async function setPaused(form: FormData) {
  await requireAuth();
  const paused = text(form, 'paused') === '1';
  await saveSettings({ paused, pauseReason: null });
  await logEvent('manual', paused ? '已暂停自动运行' : '已恢复自动运行');
  revalidatePath('/');
  revalidatePath('/v1');
}

export async function resetProviderCooldown(form: FormData) {
  await requireAuth();
  const provider = text(form, 'provider');
  if (!isActiveProvider(provider)) redirect('/settings?error=invalid_provider');
  await clearProviderCooldown(provider);
  revalidatePath('/');
  revalidatePath('/v1');
  revalidatePath('/settings');
  revalidatePath('/focus');
}

export async function evolveNow() {
  await requireAuth();
  background(async () => evolve(await getSettings()), '手动进化');
  revalidatePath('/');
  revalidatePath('/v1');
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
  if (form.get('run_now')) background(() => dispatchRound({ questionId: id, force: true }), '作答');
  redirect(`/questions/${id}`);
}

/** Imports a batch of hand-written questions (built-in file or pasted JSON). They count as JT's own questions:
 * high priority, played first, and each one's first round goes to the review queue for a spot check. */
export async function importQuestions(form: FormData) {
  await requireAuth();
  const builtin = text(form, 'builtin');
  let raw: unknown;
  if (builtin) {
    raw = BUILTIN_BATCHES.find((b) => b.batch === builtin);
    if (!raw) redirect('/questions?import_error=' + encodeURIComponent('找不到这个内置题集'));
  } else {
    try {
      raw = JSON.parse(text(form, 'json'));
    } catch (error) {
      redirect('/questions?import_error=' + encodeURIComponent(`不是合法的 JSON：${String((error as Error).message).slice(0, 120)}`));
    }
  }
  const { name, author, questions, errors } = validateBatch(raw);
  if (errors.length || !questions.length) {
    redirect('/questions?import_error=' + encodeURIComponent((errors.length ? errors : ['没有题目']).slice(0, 8).join('；')));
  }
  const batch = name || `import-${new Date().toISOString().slice(0, 10)}`;
  const by = text(form, 'author') || author || 'JT';
  let added = 0, skipped = 0;
  for (const item of questions) {
    // Same id, or the same words in the same order, is the same question: imported once.
    const dup = await one(`select id from questions where id = $1 or turns = $2::jsonb limit 1`, [item.id ?? '', json(item.turns)]);
    if (dup) { skipped++; continue; }
    await q(
      `insert into questions (id, source, author, locale, scenario, turns, checks, why, reference_answer, priority, tags, batch, origin)
       values ($1,'manual',$2,$3,$4,$5::jsonb,$6::jsonb,$7,$8,10,$9::jsonb,$10,$11)`,
      [item.id ?? newId('q'), by, item.locale, item.scenario, json(item.turns), json(item.checks), item.why, item.reference,
        json(item.tags), batch, `import:${batch}`],
    );
    added++;
  }
  await logEvent('question', `导入题集 ${batch}：新增 ${added} 道${skipped ? `，${skipped} 道已存在跳过` : ''}（出题人 ${by}）`);
  revalidatePath('/questions');
  redirect(`/questions?source=manual&imported=${added}&skipped=${skipped}&batch=${encodeURIComponent(batch)}`);
}

export async function runQuestion(form: FormData) {
  await requireAuth();
  const id = text(form, 'id');
  background(() => dispatchRound({ questionId: id, force: true }), '作答');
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
  const reference = text(form, 'reference');
  await q(`update questions set reference_answer = $2 where id = $1`, [id, reference || null]);
  if (reference) await logEvent('question', `存了标准答案：${reference.slice(0, 60)}`, id);
  revalidatePath(`/questions/${id}`);
  const back = text(form, 'back');
  if (back.startsWith('/rounds/') || back.startsWith('/questions/')) {
    revalidatePath(back.split('?')[0]);
    redirect(`${back}${back.includes('?') ? '&' : '?'}saved=1`);
  }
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
  if (!canAnswer(model) || !/^[a-z0-9-]+\/[A-Za-z0-9._:-]+$/.test(model)) redirect('/contestants?error=model');
  const promptId = text(form, 'prompt_id') || 'p-baseline';
  await q(`insert into contestants (id, label, model, thinking, prompt_id, grp) values ($1,$2,$3,$4,$5,$6)`,
    [newId('c'), text(form, 'label') || model, model, form.get('thinking') === 'on', promptId, text(form, 'grp') === 'prod' ? 'prod' : 'ref']);
  revalidatePath('/contestants');
}

// ---------- settings ----------
export async function updateSettings(form: FormData) {
  await requireAuth();
  const num = <T extends number | null>(key: string, min: number, max: number, fallback: T): number | T => {
    const n = Number(text(form, key));
    return Number.isFinite(n) && n >= min && n <= max ? Math.round(n) : fallback;
  };
  const current = await getSettings();
  await saveSettings({
    dailyRounds: num('dailyRounds', 0, 20000, current.dailyRounds),
    dailyCallLimit: num('dailyCallLimit', 1, 100000, current.dailyCallLimit),
    liveCallLimit: num('liveCallLimit', 1, 100000, current.liveCallLimit),
    evolveEvery: num('evolveEvery', 1, 1000, current.evolveEvery),
    generateEvery: num('generateEvery', 1, 1000, current.generateEvery),
    generatedPoolTarget: num('generatedPoolTarget', 0, 5000, current.generatedPoolTarget),
    maxProdVariants: num('maxProdVariants', 0, 10, current.maxProdVariants),
    harnessEvery: num('harnessEvery', 5, 10000, current.harnessEvery),
    harnessWindow: num('harnessWindow', 10, 2000, current.harnessWindow),
    harnessTestRounds: num('harnessTestRounds', 3, 500, current.harnessTestRounds),
    maxHarnessTests: num('maxHarnessTests', 0, 10, current.maxHarnessTests),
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
  redirect('/harness');
}

export async function queuePromptTrial(form: FormData) {
  await requireAuth();
  const variants = [];
  for (const suffix of ['', '_b']) {
    const title = text(form, `title${suffix}`);
    const new_text = text(form, `new_text${suffix}`);
    const kind = text(form, `kind${suffix}`);
    const block = text(form, `block${suffix}`);
    if (suffix && !title && !new_text) continue;
    if (!title || title.length > 120 || !new_text || new_text.length > 4000 || !['prompt_append', 'prompt_replace'].includes(kind)) {
      redirect('/harness?prompt_error=' + encodeURIComponent('请填实验名称和内容，选择追加或替换。'));
    }
    variants.push({ title, change: { kind, block, new_text } });
  }
  const result = await queueManualPrompt(variants, form.getAll('question_ids').map(String).filter(Boolean));
  if ('error' in result) redirect('/harness?prompt_error=' + encodeURIComponent(result.error));
  revalidatePath('/harness');
  redirect(`/harness/${result.id}`);
}

/** An injection experiment: for the questions a trigger matches (question types and/or keywords), the live Lio
 * answers with an extra context block and/or another thinking depth, paired against the live Lio on the same round. */
export async function queueInjection(form: FormData) {
  await requireAuth();
  const fail = (message: string) => redirect('/harness?inject_error=' + encodeURIComponent(message) + '#inject');
  const scenarios = form.getAll('scenarios').map(String).filter(Boolean);
  const keywords = text(form, 'keywords').split(/[,，、\n]/).map((w) => w.trim()).filter(Boolean);
  const rule = text(form, 'rule') || undefined;
  const variants = [];
  for (const suffix of ['', '_b']) {
    const title = text(form, `title${suffix}`);
    const new_text = text(form, `new_text${suffix}`);
    const depth = text(form, `depth${suffix}`);
    const base = text(form, `base${suffix}`) || undefined;
    if (suffix && !title && !new_text && !depth && !base) continue;
    if (!title || title.length > 120) fail('请填实验名称（120 字以内）');
    if (!new_text && !depth && !base) fail(`${title}：注入内容、思考档和底稿提示词至少填一项`);
    if (new_text.length > 2400) fail(`${title}：注入内容超过 2400 字符`);
    variants.push({ title, change: { kind: new_text ? 'inject' : 'depth', when: { scenarios, keywords, rule }, base, new_text: new_text || undefined, depth: depth || undefined } });
  }
  const result = await queueManualPrompt(variants, form.getAll('question_ids').map(String).filter(Boolean));
  if ('error' in result) fail(result.error);
  else {
    await logEvent('harness', `新建注入实验：${variants.map((v) => v.title).join('、')}`, result.id);
    revalidatePath('/harness');
    redirect(`/harness/${result.id}`);
  }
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

export async function createMatrix(form: FormData) {
  await requireAuth();
  const fail = (message: string) => redirect('/harness/compare?error=' + encodeURIComponent(message));
  const questionId = text(form, 'question');
  const hypothesis = text(form, 'hypothesis');
  const repeats = Number(text(form, 'repeats'));
  const minimumDelta = Number(text(form, 'minimum_delta'));
  if (!questionId || !hypothesis || hypothesis.length > 400) fail('请选择固定题目，并写清正在修的回答问题');
  if (![1, 2, 3].includes(repeats) || !Number.isFinite(minimumDelta) || minimumDelta < 1 || minimumDelta > 30) {
    fail('重复次数限 1–3 轮，改善门槛限 1–30 分');
  }
  const variants = ['', '_b'].flatMap((suffix) => {
    const title = text(form, `title${suffix}`);
    const new_text = text(form, `new_text${suffix}`);
    const block = text(form, `block${suffix}`);
    const kind = text(form, `kind${suffix}`);
    if (suffix && !title && !new_text) return [];
    if (!title || title.length > 120 || !new_text || new_text.length > 4000 || !['prompt_append', 'prompt_replace'].includes(kind)) {
      fail('请填写变体名称、提示词块及完整改动');
    }
    return [{ title, change: { kind, block, new_text } }];
  });
  const baseId = text(form, 'base_matrix');
  const prior = baseId ? { id: baseId, variant: text(form, 'base_variant') } : undefined;
  const result = await queueMatrix({
    questionId, hypothesis, minimumDelta, repeats, variants,
    models: form.getAll('model').map(String),
    jury: pickJudges({ ...(await getSettings()), judgesPerRound: 4 }),
    prior,
  });
  if ('error' in result) redirect('/harness/compare?error=' + encodeURIComponent(result.error));
  revalidatePath('/harness/compare');
  redirect(`/harness/compare/${result.id}`);
}

export async function runMatrixNow(form: FormData) {
  await requireAuth();
  const matrixId = text(form, 'id');
  if (!/^mx-[0-9a-f]{8}$/.test(matrixId)) redirect('/harness/compare');
  background(() => dispatchRound({ matrixId, force: true }), '跨模型对照');
  revalidatePath(`/harness/compare/${matrixId}`);
}

export async function createPostTraining(form: FormData) {
  await requireAuth();
  const result = await preparePostTraining(text(form, 'source_id'), text(form, 'teacher'));
  if ('error' in result) redirect('/harness/post-training?error=' + encodeURIComponent(result.error));
  background(() => runPostTraining(result.id), 'Harness 后训练');
  revalidatePath('/harness/post-training');
  redirect(`/harness/post-training/${result.id}`);
}
