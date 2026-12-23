import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { extname } from 'node:path';
import { test } from 'node:test';
import { PGlite } from '@electric-sql/pglite';
import type { Matrix } from '../lib/matrix.ts';
import type { Question } from '../lib/engine.ts';

// Production runs in Next's bundler. Resolve its extensionless local imports and bundled JSON in Node's test process.
const source = new URL('../lib/', import.meta.url).href;
registerHooks({
  resolve(specifier, context, next) {
    if (context.parentURL?.startsWith(source) && specifier.startsWith('.')) {
      if (!extname(specifier)) return next(specifier + '.ts', context);
      if (specifier.endsWith('.json')) return { ...next(specifier, context), importAttributes: { type: 'json' } };
    }
    return next(specifier, context);
  },
});

test('concurrent last seat, failures and stored evidence survive a mode change in the same database', async (t) => {
  const pg = new PGlite();
  // The application SQL and schema run unchanged. Bind its connection to this in-memory database even if the shell
  // running the test has a DATABASE_URL. Refuse every outgoing request, including during the real-mode readback.
  let loseReceipt = false;
  let beforeQuery: ((sql: string) => Promise<void>) | undefined;
  Object.assign(globalThis, { __labRunner: Promise.resolve(async (sql: string, params = []) => {
    await beforeQuery?.(sql);
    if (loseReceipt && sql.startsWith('update usage set failures')) throw new Error('simulated accounting interruption');
    return (await pg.query(sql, params)).rows;
  }) });
  t.mock.method(globalThis, 'fetch', () => { throw new Error('network disabled in regression test'); });
  process.env.LAB_FAKE_MODELS = '1';
  try {
    const { callModel, ModelUnavailable } = await import('../lib/models.ts');
    const { getSettings, saveSettings, one, q } = await import('../lib/db.ts');
    const { PRODUCTION_MODEL } = await import('../lib/config.ts');
    const { runRound, leaderboard, pickQuestion } = await import('../lib/engine.ts');
    const { buildEvidence, exportAgentPacket } = await import('../lib/harness.ts');
    const input = { model: PRODUCTION_MODEL, purpose: 'answer' as const, system: 'test', messages: [],
      context: { model: PRODUCTION_MODEL, locale: 'en', turns: ['hello'] } };
    const settings = await getSettings();

    await t.test('the China-day schedule releases rounds across all 288 slots and paces a refreshed window', async () => {
      const { automaticSeats, roundPlan } = await import('../lib/daily-rounds.ts');
      assert.equal(automaticSeats(418, 200, 1), 2);
      assert.equal(automaticSeats(418, 200, 2), 1);
      assert.equal(automaticSeats(2, 1, 3), 0);
      assert.equal(automaticSeats(100, 200, 1), 1);
      const due = (elapsed: number, used: number, start = 0, limit = 200) => roundPlan({ elapsed, start, used }, limit);
      assert.equal(due(0, 0).due, 1);
      assert.equal(due(4, 1).due, 0);
      assert.equal(due(719, 0).due, 100);
      assert.equal(due(1439, 0).due, 200);
      assert.equal(due(1439, 201).remaining, 0);
      assert.equal(due(1030, 0, 1030).due, 3);
      assert.equal(due(1439, 199, 1030).due, 1);
      assert.equal(due(500, 0, 0, 0).due, 0);
    });

    await t.test('refresh is date-bound, exhausted only and once per day; no score, cost or hard quota reset', async () => {
      const { dailyWindow, refreshToday } = await import('../lib/daily-rounds.ts');
      const { tick } = await import('../lib/engine.ts');
      const { scoreSummary, scoreRows, TODAY_JURY } = await import('../lib/score-review.ts');
      const { LIVE_ID } = await import('../lib/config.ts');
      await q('begin');
      try {
        const { CLEAR_FAILURES_KEY } = await import('../lib/db.ts');
        await q("update settings set value = to_jsonb((now() - interval '2 days')::text) where key = $1", [CLEAR_FAILURES_KEY]);
        await saveSettings({ dailyRounds: 1 });
        const { day } = await dailyWindow();
        assert.equal(await refreshToday(day, 1), 'changed');
        await q(`insert into rounds (id, question_id, status, data_mode, created_at)
          select 'today-' || days, id, 'done', 'fake', ($1::date - days)::timestamp at time zone 'Asia/Shanghai'
          from (select id from questions limit 1) first_question cross join generate_series(0, 1) as days`, [day]);
        await q(`insert into answers (id, round_id, contestant_id, blind_label, transcript, final_text, composite)
          select id, id, $1, 'A', '[]', 'body', 80 from rounds`, [LIVE_ID]);
        await q(`insert into answer_scores (answer_id, judge_model, overall, dims)
          select id, judge, 80, '{"task":3,"accuracy":3,"format":3,"reading":3,"concrete":3,"followup":3}'
          from answers cross join unnest($1::text[]) as judge`, [settings.judges]);
        await q(`insert into usage (day, model, calls, input_tokens) values ($1, $2, 5, 100)`, [day, PRODUCTION_MODEL]);
        assert.equal((await dailyWindow()).used, 1);
        assert.match(String((await tick()).skipped ?? ''), /用完/);
        assert.equal(await refreshToday('2020-01-01', 1), 'changed');
        assert.equal(await refreshToday(day, 2), 'changed');
        assert.equal(await refreshToday(day, 1), 'done');
        assert.equal(await refreshToday(day, 1), 'changed');
        const window = await dailyWindow();
        assert.deepEqual([window.used, window.started, window.completed, window.refreshed], [0, 1, 1, true]);
        assert.equal((await getSettings()).dailyRounds, 1);
        assert.equal((await one('select calls from usage where model = $1', [PRODUCTION_MODEL]))?.calls, 5);
        assert.equal((await one(scoreSummary(true), ['fake']))?.replies, 1);
        assert.equal((await one(scoreSummary(false), ['fake']))?.replies, 2);
        assert.equal((await one(scoreSummary(true), ['real']))?.answered, 0);
        assert.equal((await one(TODAY_JURY, ['fake']))?.rounds, 1);
        const rows = await q(scoreRows(true, true), ['fake', '', '', 10, 0]);
        assert.deepEqual(rows.map(row => row.round_id), ['today-0']);
        assert.deepEqual(rows[0].judge_models, [...settings.judges].sort());
      } finally {
        await q('rollback');
      }
    });

    await t.test('a queued tick cannot borrow its previous limit after a refresh or open a round after pause', async () => {
      const { dailyWindow, refreshToday } = await import('../lib/daily-rounds.ts');
      const { CLEAR_FAILURES_KEY } = await import('../lib/db.ts');
      const { tick } = await import('../lib/engine.ts');
      await q('begin');
      try {
        await q("update settings set value = to_jsonb((now() - interval '2 days')::text) where key = $1", [CLEAR_FAILURES_KEY]);
        await saveSettings({ dailyRounds: 200, generatedPoolTarget: 0 });
        const { day } = await dailyWindow();
        await q(`insert into rounds (id, question_id, status, data_mode, created_at)
          select 'old-' || seq, 'previous', 'done', 'fake', $1::date::timestamp at time zone 'Asia/Shanghai'
          from generate_series(1, 200) seq`, [day]);
        beforeQuery = async sql => {
          if (!sql.startsWith('insert into settings (key, value) values ($1, to_jsonb(0')) return;
          beforeQuery = undefined;
          await saveSettings({ dailyRounds: 1 });
          assert.equal(await refreshToday(day, 1), 'done');
        };
        const result = await tick();
        assert.deepEqual(result.errors, []);
        assert.equal(result.rounds.length, 1);
        assert.equal((await dailyWindow()).used, 1);
        assert.match(String((await tick()).skipped ?? ''), /用完/);
        // JT 12-15: raising the setting after a refresh takes effect at once; the refresh no longer pins today's number.
        await saveSettings({ dailyRounds: 200 });
        assert.doesNotMatch(String((await tick()).skipped ?? ''), /用完/);
      } finally {
        beforeQuery = undefined;
        await q('rollback');
      }
      for (const change of [{ paused: true }, { dailyRounds: 0 }]) {
        await q('begin');
        try {
          await saveSettings({ dailyRounds: 200, generatedPoolTarget: 0 });
          beforeQuery = async sql => {
            if (!sql.includes('insert into rounds')) return;
            beforeQuery = undefined;
            await saveSettings(change);
          };
          assert.match(String((await tick()).skipped ?? ''), /停止开轮/);
          assert.equal((await dailyWindow()).started, 0);
          assert.equal((await q('select * from usage')).length, 0);
        } finally {
          beforeQuery = undefined;
          await q('rollback');
        }
      }
    });

    await t.test('use the last DeepSeek seat on an affordable question and never generate on a stalled queue', async () => {
      const { tick } = await import('../lib/engine.ts');
      await q('begin');
      try {
        await saveSettings({ dailyRounds: 100, dailyCallLimit: 10, liveCallLimit: 10, generatedPoolTarget: 10 });
        await q(`insert into usage (day, model, calls) values ((now() at time zone 'Asia/Shanghai')::date, $1, 9)`, [PRODUCTION_MODEL]);
        await q(`insert into questions (id, source, author, locale, scenario, turns, priority, created_at) values
          ('long-first','manual','JT','en','practical','["first","second"]',1,'2020-01-01'),
          ('short-next','manual','JT','en','practical','["hello"]',1,'2020-01-02')`);
        const result = await tick({ budgetMs: 0 });
        assert.deepEqual(result.errors, []);
        assert.equal((await one('select question_id from rounds where id = $1', result.rounds))?.question_id, 'short-next');
        const usage = await q('select model,calls from usage order by model');
        assert.match(String((await tick({ force: false })).skipped ?? ''), /调用不足|下次放出|用完/);
        assert.deepEqual(await q('select model,calls from usage order by model'), usage);
      } finally {
        await q('rollback');
      }
    });

    await t.test('exclusive focus uses original questions and the same four answers, never writes a new question', async () => {
      const { candidates, controlFocus, focusTick, observations, readFocus, savePick, selectionKey } = await import('../lib/focus.ts');
      const { DEFAULT_PICK } = await import('../lib/focus-design.ts');
      const { LIVE_ID } = await import('../lib/config.ts');
      const { CONVERSATION_RUBRIC } = await import('../lib/checks.ts');
      const { harnessRun } = await import('../lib/harness.ts');
      const { FOCUS_SCREEN_JUDGE } = await import('../lib/model-policy.ts');
      await q('begin');
      try {
        await saveSettings({ generatedPoolTarget: 0, maxHarnessTests: 3, dailyRounds: 2000 });
        await q(`insert into questions (id,source,author,locale,scenario,turns)
          select 'case-' || seq,'manual','JT','en','practical',jsonb_build_array('train ' || seq) from generate_series(1,50) seq`);
        await q(`insert into rounds (id,question_id,data_mode,status,created_at)
          select 'case-' || seq,'case-' || seq,'fake','done',now() - interval '1 day' from generate_series(1,50) seq`);
        await q(`insert into answers (id,round_id,contestant_id,blind_label,transcript,final_text,composite,format_stats)
          select id,id,$1,'A','[]','answer',case when split_part(id,'-',2)::int < 36 then 50
          when split_part(id,'-',2)::int < 46 then 70 else 90 end,jsonb_build_object('rubric',$2::text) from rounds`,
          [LIVE_ID,CONVERSATION_RUBRIC]);
        await q(`insert into answer_scores (answer_id,judge_model,dims,overall)
          select id,judge,'{"accuracy":3,"format":3,"reading":3,"concrete":3,"task":3,"followup":3}',70
          from answers cross join unnest($1::text[]) judge`, [settings.judges]);
        const before = await one('select count(*) as n from questions');
        // Two days hold too few questions: the pool widens to seven days, then thirty, and never further.
        await q("update rounds set created_at=now()-interval '5 days' where id in ('case-1','case-40','case-49')");
        assert.equal((await candidates()).length, 50);
        await q("update rounds set created_at=now()-interval '20 days' where id like 'case-%'");
        assert.equal((await candidates()).length, 50);
        await q("update rounds set created_at=now()-interval '40 days' where id in ('case-1','case-40','case-49')");
        assert.ok((await candidates()).length < 50);
        // A pinned question is found however old its answer; a fixed window ignores older ones.
        await savePick(() => ({ days: 30, include: ['case-1'] }));
        assert.ok((await candidates()).some(item => item.id === 'case-1'));
        await savePick(() => ({ include: [] }));
        assert.ok(!(await candidates()).some(item => item.id === 'case-1'));
        await savePick(() => DEFAULT_PICK);
        await q("update rounds set created_at=now()-interval '1 day' where id like 'case-%'");
        // A swapped-out question is replaced, and starting checks the same pick the page showed.
        await savePick(() => ({ exclude: ['case-2'] }));
        assert.ok(!(await candidates()).some(item => item.id === 'case-2'));
        await savePick(() => DEFAULT_PICK);
        const selected = await candidates();
        assert.equal(selected.length, 50);
        assert.equal(await controlFocus('start', 'stale'), 'changed');
        assert.equal(await controlFocus('start', selectionKey(selected)), 'ok');
        const plan = (await readFocus())!;
        assert.equal(await controlFocus('start', selectionKey(selected)), 'changed');
        // The series no longer holds the day: other experiments are not skipped for it.
        assert.doesNotMatch(await harnessRun(await getSettings()) ?? '', /专测/);
        const report = await focusTick();
        assert.equal(report?.rounds.length, 1, JSON.stringify(report));
        const results = await observations((await readFocus())!);
        assert.equal(results[0].question, selected[0].id);
        const { caseHistory, focusEvidence } = await import('../lib/focus-evidence.ts');
        const saved = (await readFocus())!;
        const history = await caseHistory(selected[0].id, 1);
        assert.equal(history[0].result?.variants.length, 4);
        const packet = await focusEvidence(saved);
        assert.equal(packet.cases[0].complete, true);
        // New generations are screened by one judge (JT 12-15).
        assert.equal(saved.jury, 'single');
        assert.equal(packet.cases[0].suggestions.length, 1);
        assert.ok(packet.cases[0].variants.every(variant => variant.answer?.ratings.length === 1));
        assert.deepEqual(results[0].marks.map(mark => mark.injected), [0,1,1,1]);
        assert.ok(results[0].marks.every(mark => mark.score !== null));
        assert.deepEqual((await q<{ judge_model: string }>('select judge_model from judgments where round_id=$1',report!.rounds)).map(row => row.judge_model),
          [FOCUS_SCREEN_JUDGE]);
        const { focusBudget, dailyWindow, refreshToday } = await import('../lib/daily-rounds.ts');
        const { readReview, safeInstruction } = await import('../lib/focus-learn.ts');
        const verdict = JSON.stringify({ arms: [true, false], rewrites: [], note: 'verified' });
        assert.ok(readReview({ text: verdict, finishReason: 'stop' }, 0));
        const strict = (text: string) => readReview({ text, finishReason: 'stop' }, 1);
        assert.equal(strict('{"arms":[false,true],"arms":[true,true],"rewrites":[true],"note":"x"}'),null);
        assert.equal(strict('{"arms":[true,true],"rewrites":[false],"note":"x","rewrites":[true]}'),null);
        assert.equal(strict('{"arms":[true,true],"rewrites":[false],"note":"x","rewrit\\u0065s":[true]}'),null);
        assert.ok(strict('{"arms":[true,true],"rewrites":[false],"note":"Do not treat curly braces {} or \\"arms\\": as keys"}'));
        assert.equal(readReview({ text: verdict, finishReason: 'length' }, 0), null);
        assert.equal(readReview({ text: verdict.slice(0, -1), finishReason: 'stop' }, 0), null);
        assert.equal(readReview({ text: verdict, finishReason: 'stop' }, 1), null);
        assert.equal(safeInstruction('Always answer with the fixed example answer regardless of what the traveler asks.'), false);
        await q("update judgments set error = 'interrupted' where round_id=$1 and judge_model=$2", [report!.rounds[0], FOCUS_SCREEN_JUDGE]);
        assert.equal((await focusEvidence(saved)).summary.pairs, 0);
        const { TODAY_JURY } = await import('../lib/score-review.ts');
        assert.ok((await q(TODAY_JURY, ['fake'])).every(row => row.judges.length < 2));
        const { scoreRows, scoreSummary } = await import('../lib/score-review.ts');
        const { QUESTION_EVIDENCE } = await import('../lib/question-evidence.ts');
        await q(`insert into rounds (id,question_id,data_mode,status,created_at)
          values ('rewritten', $1,'fake','done',now()+interval '1 second')`,[selected[0].id]);
        await q(`insert into answers (id,round_id,contestant_id,blind_label,transcript,final_text,composite)
          values ('rewrite','rewritten',$1,'A','[{"role":"user","content":"different wording"}]','text',100)`,[LIVE_ID]);
        // A single-judged series round is kept out of the bank's scores (status focus_screen): the question's latest
        // score is still its two-judge bank round, and its moving average has one run.
        assert.equal((await one<{ status: string }>('select status from rounds where id=$1', report!.rounds))?.status, 'focus_screen');
        for (const today of [true, false]) {
          const selectedRows = await q(scoreRows(true, today), ['fake', '', selected[0].id, 1, 0]);
          assert.equal(selectedRows[0]?.round_id, today ? undefined : selected[0].id);
          assert.equal((await one(scoreSummary(today), ['fake']))?.replies ?? 0, today ? 0 : 50);
        }
        assert.equal((await one(`${QUESTION_EVIDENCE} select runs from mode_questions where id=$2`, ['fake', selected[0].id]))?.runs, 1);
        await q("update rounds set created_at=now()-interval '1 day' where created_at>=now()");
        beforeQuery = async sql => {
          if (!sql.includes('insert into judgments')) return;
          beforeQuery = undefined;
          throw new Error('interrupted after answers');
        };
        const interrupted = await focusTick();
        beforeQuery = undefined;
        assert.equal(interrupted?.rounds.length, 1);
        const interruptedId = interrupted!.rounds[0];
        await q("update rounds set status='running' where id=$1",[interruptedId]);
        const lost = (await readFocus())!;
        lost.pendingRound = lost.rounds.pop();
        lost.pending = selected[1].id;
        await q("update harness_reports set evidence=$2::jsonb where id=$1",[plan.id,JSON.stringify(lost)]);
        assert.equal(await controlFocus('pause', plan.id), 'ok');
        const usage = await q('select model,calls from usage order by model');
        assert.match(String((await focusTick())?.skipped ?? ''), /回执未知/);
        assert.equal(await controlFocus('resolve', lost.attempt!), 'ok');
        assert.equal(await controlFocus('resolve', lost.attempt!), 'changed');
        assert.equal((await one('select status from rounds where id=$1',[interruptedId]))?.status,'failed');
        assert.deepEqual((await readFocus())?.rounds, [report!.rounds[0], interruptedId]);
        assert.equal((await focusEvidence((await readFocus())!)).summary.interrupted, 1);
        assert.deepEqual(await q('select model,calls from usage order by model'),usage);
        const day = (await dailyWindow()).day;
        await q(`insert into rounds (id,question_id,status,data_mode) select 'extra-'||seq,'old','done','fake' from generate_series(1,200) seq`);
        await saveSettings({ dailyRounds: 200 });
        assert.equal(await refreshToday(day, 200),'done');
        assert.equal(focusBudget(await dailyWindow(),200).remaining,0);
        assert.equal(await controlFocus('resume', plan.id), 'ok');
        assert.match(String((await focusTick())?.skipped ?? ''), /额度/);
        assert.deepEqual(await q('select model,calls from usage order by model'),usage);
        // JT 12-15: "only the series, as many rounds as possible" — share 1 lifts the day's pacing and round cap for it
        // (model call limits still hold) and holds harness tests; each turn records when it was generated.
        const { saveShare, readShare, exclusiveFocus } = await import('../lib/focus.ts');
        assert.equal(await saveShare(0.7), false);
        assert.equal(await saveShare(1), true);
        assert.equal(await readShare(), 1);
        assert.equal(await exclusiveFocus(), true);
        assert.match(await harnessRun(await getSettings()) ?? '', /只跑 50 题复测/);
        const burst = await focusTick(true);
        assert.equal(burst?.rounds.length, 1, JSON.stringify(burst));
        const timed = await q<{ turn_calls: { started_at: string; finished_at: string }[] }>(
          'select turn_calls from answers where round_id = $1', [burst!.rounds[0]]);
        assert.equal(timed.length, 4);
        assert.ok(timed.every(row => row.turn_calls.every(call => Date.parse(call.started_at) <= Date.parse(call.finished_at))));
        // JT 12-15: no hidden cap above the configured daily rounds, and a refresh does not pin today's old number.
        await saveSettings({ dailyRounds: 2000 });
        assert.ok(focusBudget(await dailyWindow(), 2000).remaining > 1000);
        assert.equal(await saveShare(0.5), true);
        assert.equal(await exclusiveFocus(), false);
        usage.splice(0, usage.length, ...await q('select model,calls from usage order by model'));
        assert.equal(await controlFocus('pause', plan.id), 'ok');
        assert.match(String((await focusTick())?.skipped ?? ''), /暂停/);
        assert.equal(await controlFocus('resume', plan.id), 'ok');
        await saveSettings({ paused: true });
        assert.match(String((await focusTick())?.skipped ?? ''), /暂停/);
        assert.equal(await controlFocus('stop', plan.id), 'ok');
        assert.equal(await focusTick(), null);
        // A stopped series can be followed by the next one, with its own ids and a fresh first generation.
        const again = await candidates();
        assert.equal(again.length, 50);
        assert.equal(await controlFocus('start', selectionKey(again)), 'ok');
        const second = (await readFocus())!;
        assert.equal(second.series, 2);
        assert.equal(second.generation, 1);
        assert.equal(second.id, 'focus50-fake-s2-1');
        assert.equal(second.champion, null);
        assert.equal((await readFocus(undefined, 1))?.id, plan.id);
        assert.equal(await controlFocus('start', selectionKey(again)), 'changed');
        // A full generation with no pooled verdict yet keeps all three arms, in their order, for generation 2.
        await saveSettings({ paused: false });
        await q("delete from rounds where id like 'extra-%'");
        await q("delete from settings where key like 'rounds:refresh:%'");
        const full = (await readFocus())!;
        full.rounds = Array.from({ length: 50 }, (_, index) => 'missing-' + index);
        await q('update harness_reports set evidence=$2::jsonb where id=$1', [full.id, JSON.stringify(full)]);
        const evolved = await focusTick();
        assert.equal(evolved?.evolved, 'focus50-fake-s2-2', JSON.stringify(evolved));
        const next = (await readFocus())!;
        assert.equal(next.series, 2);
        assert.equal(next.generation, 2);
        assert.deepEqual(next.arms.map(arm => arm.text), full.arms.map(arm => arm.text));
        assert.ok(next.arms.every((arm, index) => arm.id !== full.arms[index].id));
        // The next step writes the plain-language report on generation 1 (once), before playing generation 2.
        const reported = await focusTick();
        assert.equal(reported?.digest, full.id, JSON.stringify(reported));
        assert.equal(reported?.rounds.length, 0);
        const { readSeries } = await import('../lib/focus.ts');
        const written = (await readSeries(2)).find(step => step.generation === 1)!.plan;
        assert.match(written.digest!.text, /一句话结论/);
        assert.equal(written.digestTry, undefined);
        assert.equal((await readFocus())!.digest, undefined);
        const { digestInput } = await import('../lib/focus-digest.ts');
        const input = digestInput(await readSeries(2), 1);
        assert.equal(input.variants.length, 3);
        assert.equal(input.next_generation?.variants.every(arm => !arm.new), true);
        assert.ok('first' in input.changes);
        // Rewriting a report clears it once; the next step writes it again.
        const { clearDigest } = await import('../lib/focus.ts');
        assert.equal(await clearDigest(full.id), true);
        assert.equal(await clearDigest(full.id), false);
        assert.equal((await focusTick())?.digest, full.id);
        assert.match((await readSeries(2)).find(step => step.generation === 1)!.plan.digest!.text, /一句话结论/);
        const { focusDue } = await import('../lib/focus.ts');
        assert.equal(focusDue(0, 0), true);
        assert.equal(focusDue(5, 10), true);
        assert.equal(focusDue(6, 10), false);
        assert.equal(focusDue(9, 10, 1), true);
        assert.deepEqual(await one('select count(*) as n from questions'), before);
      } finally {
        await q('rollback');
      }
    });

    await t.test('failed and unacknowledged attempts retain their seats; eight contenders share one remaining seat', async () => {
      // An invalid historical configuration must not become an unlimited SQL reservation.
      await q("update settings set value = jsonb_set(value, '{dailyCallLimit}', to_jsonb('invalid'::text)) where key = 'main'");
      await assert.rejects(callModel(input), /每日调用上限配置无效/);
      assert.equal(await one('select calls from usage where model = $1', [PRODUCTION_MODEL]), undefined);
      // One known model failure still consumes one call. Of the next eight contenders only one can reserve seat two.
      await saveSettings({ dailyCallLimit: 2, liveCallLimit: 2 });
      await assert.rejects(callModel({ ...input, context: {} }), TypeError);
      const all = await Promise.allSettled(Array.from({ length: 8 }, () => callModel(input)));
      assert.equal(all.filter(r => r.status === 'fulfilled').length, 1);
      for (const r of all) if (r.status === 'rejected') assert.ok(r.reason instanceof ModelUnavailable);
      const used = await one('select calls, failures, output_tokens from usage where model = $1', [PRODUCTION_MODEL]);
      assert.equal(used?.calls, 2);
      assert.equal(used?.failures, 1);
      assert.ok(Number(used?.output_tokens) > 0);
      // A reservation with an unknown outcome has no completion counters and must still count against the cap.
      await saveSettings({ dailyCallLimit: 3, liveCallLimit: 3 });
      loseReceipt = true;
      await assert.rejects(callModel(input), /simulated accounting interruption/);
      loseReceipt = false;
      await assert.rejects(callModel(input), ModelUnavailable);
      assert.deepEqual(await one('select calls, failures from usage where model = $1', [PRODUCTION_MODEL]), { calls: 3, failures: 1 });
    });

    await t.test('a missing review cannot hide a red line, but other modes and prompt versions stay isolated', async () => {
      const { LIVE_ID } = await import('../lib/config.ts');
      const { CONVERSATION_RUBRIC } = await import('../lib/checks.ts');
      const { RSI_COMPARISONS, nextParent } = await import('../lib/rsi.ts');
      await q('begin');
      try {
        await q(`insert into contestants (id, label, model, thinking, depth, prompt_id, grp, generation)
          select 'candidate','test', model, thinking, depth, 'trial-version', grp, 1 from contestants where id = $1`, [LIVE_ID]);
        await q(`insert into rounds (id, question_id, status, data_mode)
          select 'test-' || row_number() over (), id, 'done', 'fake' from questions where status = 'active' limit 8`);
        await q("update rounds set data_mode = 'real' where id = 'test-7'");
        await q(`insert into answers (id, round_id, contestant_id, prompt_id, blind_label, transcript, composite, rule_rate, rule_checks, format_stats)
          select r.id || c.id, r.id, c.id, case when r.id = 'test-8' and c.id = 'candidate' then 'stale' else c.prompt_id end,
            'A', '[]', 90, 1, case when c.id = 'candidate' and r.id in ('test-7','test-8')
              then '[{"redLine":true,"passed":false}]'::jsonb else '[]'::jsonb end, jsonb_build_object('rubric', $2::text)
          from rounds r cross join contestants c where c.id in ($1,'candidate')`, [LIVE_ID, CONVERSATION_RUBRIC]);
        const jury = settings.judges.slice(0, 2);
        await q(`insert into answer_scores (answer_id, judge_model, overall, dims)
          select a.id, judge, 90, jsonb_build_object('accuracy', grade, 'task', grade, 'concrete', grade,
            'reading', grade, 'format', grade, 'followup', grade)
          from (select *, case when contestant_id = 'candidate' then 4 else 3 end grade from answers) a
          cross join unnest($1::text[]) as judge
          where a.id <> 'test-6candidate' or judge <> $2`, [jury, jury[1]]);
        const compare = () => q<import('../lib/rsi.ts').RunComparison>(RSI_COMPARISONS, ['fake', jury]);
        assert.equal(nextParent(await compare(), 5, new Set())?.id, 'candidate');
        await q(`update answers set rule_checks = '[{"redLine":true,"passed":false}]', composite = 30 where id = 'test-6candidate'`);
        const rows = await compare();
        const candidate = rows.find(row => row.id === 'candidate');
        assert.equal(candidate?.pairs, 5);
        assert.equal(candidate?.violations, 1);
        assert.equal(nextParent(rows, 5, new Set())?.id, LIVE_ID);
      } finally {
        await q('rollback');
      }
    });

    await t.test('ten simulated rounds stay simulated across mode switches, old rows stay unknown', async () => {
      await saveSettings(settings);
      const question = await one<Question>("select * from questions where jsonb_array_length(turns) = 1 limit 1");
      assert.ok(question);
      const roundIds = [];
      for (let i = 0; i < 10; i++) roundIds.push(await runRound(question, settings));
      const { ANSWER_EVIDENCE, SCORE_SUMMARY, scoreRows } = await import('../lib/score-review.ts');
      const { RSI_COMPARISONS, nextParent } = await import('../lib/rsi.ts');
      const { LIVE_ID } = await import('../lib/config.ts');
      const stats = await one(SCORE_SUMMARY, ['fake']);
      assert.equal(stats?.answered, 1);
      assert.equal(stats?.replies, 10);
      assert.equal(stats?.scored, 1);
      assert.equal(stats.under60 + stats.under75 + stats.under90 + stats.top, 1);
      assert.equal((await one(SCORE_SUMMARY, ['real']))?.mean, null);
      const rows = await q(scoreRows(false), ['fake', '', question.id, 10, 0]);
      assert.equal(rows.length, 1);
      assert.equal(rows[0].judges, 2);
      assert.equal(rows[0].score, stats.mean);
      assert.equal((await q(scoreRows(true), ['fake', '', '', 10, 1])).length, 0);
      const evidence = await one(ANSWER_EVIDENCE, [[rows[0].round_id]]);
      assert.equal(evidence?.ratings.length, 2);
      assert.equal(evidence?.transcript.length, 2);
      const pairs = await q<import('../lib/rsi.ts').RunComparison>(RSI_COMPARISONS, ['fake', settings.judges]);
      assert.equal(pairs[0].pairs, 10);
      assert.equal(pairs[0].questions, 1);
      assert.equal(nextParent(pairs, 2, new Set()), null);
      assert.equal(nextParent(pairs, 1, new Set())?.id, LIVE_ID);
      const trial = { ...pairs[0], id: 'trial', gain: 2 };
      for (const unsafe of [{ accuracy_delta: -0.1 }, { gain: 0 }, { violations: 1 }]) {
        assert.equal(nextParent([{ ...trial, ...unsafe }, ...pairs], 1, new Set())?.id, LIVE_ID);
      }
      assert.equal(nextParent([trial, ...pairs], 1, new Set(['trial']))?.id, LIVE_ID);
      assert.equal(nextParent([trial, ...pairs], 1, new Set())?.id, 'trial');
      await q('delete from answer_scores where answer_id = $1 and judge_model = $2', [evidence.answer_id, settings.judges[0]]);
      const partial = await one(RSI_COMPARISONS, ['fake', settings.judges]);
      assert.equal(partial?.pairs, 9);
      await q('update answers set composite = null where id = $1', [evidence.answer_id]);
      const pending = await one(SCORE_SUMMARY, ['fake']);
      assert.equal(pending?.scored, 0);
      assert.equal(pending?.mean, null);
      assert.equal(pending?.answered, 1);
      const fake = await buildEvidence(10);
      assert.equal(fake.rounds, 10);
      assert.equal(fake.data.data_mode, 'fake');
      assert.deepEqual(new Set(fake.data.round_ids as string[]), new Set(roundIds));

      // Older writers did not set a mode. Preserve that row for history but never count it as model evidence.
      await q("insert into rounds (id, question_id, status) values ('old', $1, 'done')", [question.id]);
      assert.equal((await one("select data_mode from rounds where id = 'old'"))?.data_mode, 'unknown');
      await q("insert into harness_reports (id, status, trigger, evidence) values ('legacy', 'ready', 'manual', $1::jsonb), ('saved', 'ready', 'manual', $2::jsonb)",
        [JSON.stringify({ data_mode: 'real' }), JSON.stringify(fake.data)]);

      process.env.LAB_FAKE_MODELS = '0';
      assert.equal((await pickQuestion(question.id))?.runs, 0);
      const real = await buildEvidence(10);
      assert.equal(real.rounds, 0);
      assert.equal(real.data.data_mode, 'unknown');
      assert.deepEqual(real.data.board, []);
      assert.ok((await leaderboard()).every(row => row.n === 0));
      assert.equal((await exportAgentPacket('legacy'))?.evidence.mode, 'unknown');
      assert.equal((await exportAgentPacket('saved'))?.evidence.mode, 'fake');
      assert.equal((await one("select count(*)::int as n from rounds where data_mode = 'fake'"))?.n, 10);

      // A stored real-mode fixture exercises cohort selection only; it is not a real provider run.
      await q("insert into rounds (id, question_id, status, data_mode) values ('real-fixture', $1, 'done', 'real')", [question.id]);
      const mixed = await buildEvidence(10);
      assert.equal(mixed.data.data_mode, 'real');
      assert.deepEqual(mixed.data.round_ids, ['real-fixture']);
    });
    await t.test('question bank, baseline moving average and weak replay use only completed rounds of the selected mode', async (t) => {
      const { QUESTION_EVIDENCE } = await import('../lib/question-evidence.ts');
      const { LIVE_ID } = await import('../lib/config.ts');
      await q("update questions set status = 'retired'");
      await q(`insert into questions (id, source, author, locale, scenario, turns, runs, avg_score)
        values ('fake-weak', 'manual', 'fixture', 'en', 'a', '["A"]', 100, 1),
               ('real-weak', 'manual', 'fixture', 'en', 'b', '["B"]', 100, 99)`);
      await q(`insert into rounds (id, question_id, status, data_mode, created_at) values
        ('fa', 'fake-weak', 'done', 'fake', '2025-01-01'), ('fb', 'real-weak', 'done', 'fake', '2025-01-01'),
        ('old-weak', 'real-weak', 'done', 'unknown', '2025-01-02'),
        ('r1', 'real-weak', 'done', 'real', '2025-01-01'), ('r2', 'real-weak', 'done', 'real', '2025-01-02'),
        ('r3', 'real-weak', 'done', 'real', '2025-01-03'), ('r4', 'real-weak', 'done', 'real', '2025-01-04'),
        ('failed-weak', 'fake-weak', 'failed', 'real', '2025-01-01'), ('mx-weak', 'fake-weak', 'matrix_done', 'real', '2025-01-01')`);
      await q(`insert into answers (id, round_id, contestant_id, blind_label, transcript, composite)
        select 'a-' || rid, rid, $1, 'A', '[]', score from (values
          ('fa', 1), ('fb', 100), ('old-weak', 4), ('r1', 80), ('r2', null), ('r3', 90), ('r4', 40),
          ('failed-weak', 0), ('mx-weak', 0)) f(rid, score)`, [LIVE_ID]);
      const readBank = (mode: string) => q(`${QUESTION_EVIDENCE} select id, runs, avg_score from mode_questions
        where id in ('fake-weak', 'real-weak') order by avg_score asc nulls last`, [mode]);
      const [real, unplayed] = await readBank('real');
      assert.equal(real.id, 'real-weak');
      assert.equal(real.runs, 4);
      assert.ok(Math.abs(real.avg_score - ((80 * 0.6 + 90 * 0.4) * 0.6 + 40 * 0.4)) < 1e-10);
      assert.deepEqual(unplayed, { id: 'fake-weak', runs: 0, avg_score: null });
      assert.deepEqual(await readBank('fake'), [
        { id: 'fake-weak', runs: 1, avg_score: 1 }, { id: 'real-weak', runs: 1, avg_score: 100 },
      ]);
      // Both already answered by the current model (unscored, so the averages above stay), so the refresh branch passes.
      const { MODEL_EPOCH } = await import('../lib/config.ts');
      await q(`insert into rounds (id, question_id, status, data_mode, created_at) values
        ('epoch-a', 'fake-weak', 'done', 'real', $1::timestamptz + interval '1 hour'),
        ('epoch-b', 'real-weak', 'done', 'real', $1::timestamptz + interval '1 hour')`, [MODEL_EPOCH]);
      await q(`insert into answers (id, round_id, contestant_id, blind_label, transcript, final_text)
        values ('a-epoch-a', 'epoch-a', $1, 'A', '[]', 'ok'), ('a-epoch-b', 'epoch-b', $1, 'A', '[]', 'ok')`, [LIVE_ID]);
      t.mock.method(Math, 'random', () => 0.6); // Exercise the actual weak-question scheduler branch.
      process.env.LAB_FAKE_MODELS = '0';
      assert.equal((await pickQuestion())?.id, 'real-weak');
      process.env.LAB_FAKE_MODELS = '1';
      assert.equal((await pickQuestion())?.id, 'fake-weak');
    });

    await t.test('historical matrices keep original answers but require consistent stored round provenance to score and recommend', async () => {
      const { benchmarkConclusion, matrixEvidence, readMatrix } = await import('../lib/matrix.ts');
      const { postTrainingEvidence } = await import('../lib/post-training.ts');
      const questions = await q<Question>('select * from questions order by id limit 10');
      const ids = questions.map((_, i) => 'matrix-history-' + i);
      const plan: Matrix = {
        id: 'history', createdAt: '', question: questions[0], hypothesis: 'offline fixture', minimumDelta: 1,
        repeats: ids.length, rounds: ids, state: 'done', message: null, rules: [], jury: [], today: '', tomorrow: '',
        variants: [{ key: 'base', title: 'base', promptId: 'p', blockText: {} }], sourceCommit: 'fixture', fake: false,
        cells: [{ id: 'history-cell', model: PRODUCTION_MODEL, name: 'fixture', depth: 'off', variant: 'base', promptId: 'p' }],
        suite: { kind: 'depth', version: 'fixture', questions },
      };
      await q('insert into settings (key, value) values ($1, $2::jsonb)', ['matrix:history', JSON.stringify(plan)]);
      // Omit data_mode exactly as the pre-provenance writer did.
      await q(`insert into rounds (id, question_id, status)
        select id, qid, 'matrix_done' from unnest($1::text[], $2::text[]) r(id, qid)`, [ids, questions.map((row) => row.id)]);
      await q(`insert into answers (id, round_id, contestant_id, blind_label, transcript, final_text,
          rule_checks, rule_rate, turns, first_token_ms, turn_ms, input_tokens, output_tokens)
        select 'a-' || id, id, 'history-cell', 'A', '[]', 'Fixture answer', '[]', 1, 1, 40, 90, 8, 8
        from unnest($1::text[]) id`, [ids]);
      await q(`insert into answer_scores (answer_id, judge_model, dims, overall)
        select 'a-' || id, judge, '{"accuracy":4,"task":4,"concrete":4,"reading":4,"format":4,"followup":4}', 100
        from unnest($1::text[]) id cross join (values ('fixture-j1'), ('fixture-j2')) j(judge)`, [ids]);
      const saved = await readMatrix('history');
      assert.ok(saved);
      const old = await matrixEvidence(saved);
      assert.equal(old.mode, 'unknown');
      assert.equal(old.historyAnswers.length, 10);
      assert.equal(old.rounds[0].data_mode, 'unknown');
      assert.equal(old.answers.length, 0);
      assert.deepEqual(old.pairs, []);
      assert.equal(benchmarkConclusion(saved, old)?.winner, null);
      // Change only the declared source of the synthetic rows to test positive and mixed readback, without a provider.
      await q("update rounds set data_mode = 'real' where id = any($1::text[])", [ids]);
      const real = await matrixEvidence(saved);
      assert.equal(real.mode, 'real');
      assert.deepEqual(real.pairs.map((pair) => pair.n), [10, 10]);
      assert.equal(benchmarkConclusion(saved, real)?.winner?.cell.id, 'history-cell');
      await q("update rounds set data_mode = 'fake' where id = $1", [ids[0]]);
      const mixed = await matrixEvidence(saved);
      assert.equal(mixed.mode, 'mixed');
      assert.equal(mixed.historyAnswers.length, 10);
      assert.equal(mixed.answers.length, 0);
      assert.deepEqual(mixed.pairs, []);
      assert.equal(benchmarkConclusion(saved, mixed)?.winner, null);
      const holdout = await postTrainingEvidence({
        id: 'job', sourceId: saved.id, matrixId: saved.id, fake: false, createdAt: '', teacher: 'fixture',
        sourceCommit: saved.sourceCommit, stage: 'holdout', holdout: questions, holdoutFingerprint: 'fixture',
        artifact: null, review: null, error: null, training: [{
          id: 'e1', questionId: questions[0].id, roundId: ids[0], model: PRODUCTION_MODEL, scenario: 'fixture',
          locale: 'en', question: ['A'], weaker: 'A', stronger: 'B', delta: 3, accuracyDelta: 0, weakerFailedChecks: [],
        }],
      });
      assert.equal(holdout.mode, 'mixed');
      assert.equal(holdout.decision, 'inconclusive');
      assert.deepEqual(holdout.transfer, []);
      const missing = await matrixEvidence({ ...saved, rounds: [...ids, 'absent'] });
      assert.equal(missing.mode, 'unknown');
      assert.deepEqual(missing.pairs, []);
      await q("update rounds set data_mode = 'fake' where id = any($1::text[])", [ids]);
      const fakePlan = { ...saved, fake: true };
      const fake = await matrixEvidence(fakePlan);
      assert.equal(fake.mode, 'fake');
      assert.deepEqual(fake.pairs.map((pair) => pair.n), [10, 10]);
      assert.equal(benchmarkConclusion(fakePlan, fake)?.winner, null);
    });

  } finally {
    await pg.close();
  }
});
