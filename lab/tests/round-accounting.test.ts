import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { extname } from 'node:path';
import { test } from 'node:test';
import { PGlite } from '@electric-sql/pglite';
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
  Object.assign(globalThis, { __labRunner: Promise.resolve(async (sql: string, params = []) => {
    if (loseReceipt && sql.startsWith('update usage set failures')) throw new Error('simulated accounting interruption');
    return (await pg.query(sql, params)).rows;
  }) });
  t.mock.method(globalThis, 'fetch', () => { throw new Error('network disabled in regression test'); });
  process.env.LAB_FAKE_MODELS = '1';
  try {
    const { callModel, ModelUnavailable } = await import('../lib/models.ts');
    const { getSettings, saveSettings, one, q } = await import('../lib/db.ts');
    const { PRODUCTION_MODEL } = await import('../lib/config.ts');
    const { runRound, leaderboard } = await import('../lib/engine.ts');
    const { buildEvidence, exportAgentPacket } = await import('../lib/harness.ts');
    const input = { model: PRODUCTION_MODEL, purpose: 'answer' as const, system: 'test', messages: [],
      context: { model: PRODUCTION_MODEL, locale: 'en', turns: ['hello'] } };
    const settings = await getSettings();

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

    await t.test('ten simulated rounds stay simulated across mode switches, old rows stay unknown', async () => {
      await saveSettings(settings);
      const question = await one<Question>("select * from questions where jsonb_array_length(turns) = 1 limit 1");
      assert.ok(question);
      const roundIds = [];
      for (let i = 0; i < 10; i++) roundIds.push(await runRound(question, settings));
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
  } finally {
    await pg.close();
  }
});
