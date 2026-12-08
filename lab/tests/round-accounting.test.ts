import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { extname } from 'node:path';
import { test } from 'node:test';
import { PGlite } from '@electric-sql/pglite';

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

test('reserving daily calls in the application database', async (t) => {
  const pg = new PGlite();
  // The application SQL and schema run unchanged. Bind its connection to this in-memory database even if the shell
  // running the test has a DATABASE_URL. Refuse every outgoing request.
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
    const input = { model: PRODUCTION_MODEL, purpose: 'answer' as const, system: 'test', messages: [],
      context: { model: PRODUCTION_MODEL, locale: 'en', turns: ['hello'] } };
    await getSettings();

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

  } finally {
    await pg.close();
  }
});
