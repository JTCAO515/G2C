import assert from 'node:assert/strict';
import { mkdtemp, rm } from 'node:fs/promises';
import { registerHooks } from 'node:module';
import { tmpdir } from 'node:os';
import { extname, join } from 'node:path';
import { test } from 'node:test';
import { Client, type PoolConfig } from 'pg';

const labRoot = new URL('../', import.meta.url).href;
const libRoot = new URL('../lib/', import.meta.url).href;

const clientParams = (config: PoolConfig) =>
  (new Client(config) as unknown as { connectionParameters: { ssl: unknown; options?: string } }).connectionParameters;

// Match Next's bundler resolution for @/ and extensionless local imports, and stub next/headers for route tests.
registerHooks({
  resolve(specifier, context, next) {
    if (specifier === 'next/headers') return { url: 'data:text/javascript,export{}', shortCircuit: true };
    if (specifier === 'next/navigation') return { url: 'data:text/javascript,export{}', shortCircuit: true };
    if (specifier.startsWith('@/')) {
      const target = new URL(specifier.slice(2), labRoot);
      if (!extname(target.pathname)) target.pathname += '.ts';
      return { url: target.href, shortCircuit: true };
    }
    if (context.parentURL?.startsWith(libRoot) && specifier.startsWith('.')) {
      if (!extname(specifier)) return next(specifier + '.ts', context);
      if (specifier.endsWith('.json')) return { ...next(specifier, context), importAttributes: { type: 'json' } };
    }
    return next(specifier, context);
  },
  load(url, context, next) {
    if (url === 'data:text/javascript,export{}') {
      return {
        format: 'module',
        shortCircuit: true,
        source: `
          export async function headers() {
            return new Headers(globalThis.__testAuthHeader ? { authorization: globalThis.__testAuthHeader } : {});
          }
          export async function cookies() { return { get: () => undefined }; }
          export function redirect(to) { throw new Error('redirect:' + to); }
        `,
      };
    }
    return next(url, context);
  },
});

function withGlobals<T>(fn: () => Promise<T>): Promise<T> {
  const g = globalThis as Record<string, unknown>;
  const saved = {
    __labPool: g.__labPool,
    __labRunner: g.__labRunner,
    __labReady: g.__labReady,
    __testAuthHeader: g.__testAuthHeader,
  };
  return fn().finally(() => {
    for (const [key, value] of Object.entries(saved)) {
      if (value === undefined) delete g[key];
      else g[key] = value;
    }
  });
}

function withEnv<T>(patch: Record<string, string | undefined>, fn: () => Promise<T>): Promise<T> {
  const saved = new Map<string, string | undefined>();
  for (const [key, value] of Object.entries(patch)) {
    saved.set(key, process.env[key]);
    if (value === undefined) delete process.env[key];
    else process.env[key] = value;
  }
  return fn().finally(() => {
    for (const [key, value] of saved) {
      if (value === undefined) delete process.env[key];
      else process.env[key] = value;
    }
  });
}

test('resolveDbSchema accepts valid PostgreSQL identifiers and fails closed on invalid input', async () => {
  const { resolveDbSchema } = await import('../lib/db.ts');
  assert.equal(resolveDbSchema(undefined), null);
  assert.equal(resolveDbSchema(null), null);
  assert.equal(resolveDbSchema(''), null);
  assert.equal(resolveDbSchema('   \t\n '), null);
  assert.equal(resolveDbSchema('lio_lab'), 'lio_lab');
  assert.equal(resolveDbSchema('  lio_lab  '), 'lio_lab');
  assert.equal(resolveDbSchema('_private_1'), '_private_1');
  assert.equal(resolveDbSchema('a'), 'a');
  const maxLen = 'a'.repeat(63);
  assert.equal(resolveDbSchema(maxLen), maxLen);

  for (const bad of [
    'Lio_Lab',
    '1lab',
    'lio-lab',
    'lio.lab',
    'lio lab',
    'lio_lab; drop table rounds',
    'lio_lab" --',
    'a'.repeat(64),
    '$lio_lab',
  ]) {
    assert.throws(() => resolveDbSchema(bad), /LAB_DB_SCHEMA/, `expected rejection for ${JSON.stringify(bad)}`);
  }
});

test('buildPgPoolConfig sets serverless limits, prevents sslmode/options overrides, and handles TLS safely', async () => {
  const { buildPgPoolConfig } = await import('../lib/db.ts');
  const local = buildPgPoolConfig('postgresql://user:pass@localhost:5432/lab', {});
  assert.equal(local.max, 3);
  assert.equal(local.idleTimeoutMillis, 10_000);
  assert.equal(local.connectionTimeoutMillis, 10_000);
  assert.equal(local.allowExitOnIdle, true);
  assert.equal(local.ssl, false);
  assert.equal(local.options, undefined);

  assert.equal(buildPgPoolConfig('postgresql://user:pass@127.0.0.1:5432/lab', {}).ssl, false);
  assert.equal(buildPgPoolConfig('postgresql://user:pass@[::1]:5432/lab', {}).ssl, false);
  assert.equal(buildPgPoolConfig('/var/run/postgresql lab', {}).ssl, false);
  assert.equal(
    buildPgPoolConfig('postgresql://user:pass@db.example.invalid:6543/postgres?sslmode=disable', {}).ssl,
    false,
  );

  // Remote URL with ?sslmode=require must strip sslmode so pg-connection-string does not clobber ssl.
  const remoteRequire = buildPgPoolConfig(
    'postgresql://user:pass@pooler.example.invalid:6543/postgres?sslmode=require',
    {},
  );
  assert.deepEqual(remoteRequire.ssl, { rejectUnauthorized: false });
  assert.doesNotMatch(remoteRequire.connectionString ?? '', /sslmode=/);
  assert.deepEqual(clientParams(remoteRequire).ssl, { rejectUnauthorized: false });

  // Explicit strict TLS via env var or verify-full in URL.
  const remoteStrictEnv = buildPgPoolConfig(
    'postgresql://user:pass@pooler.example.invalid:6543/postgres?sslmode=require',
    { LAB_DB_SSL_REJECT_UNAUTHORIZED: 'true' },
  );
  assert.deepEqual(clientParams(remoteStrictEnv).ssl, { rejectUnauthorized: true });

  const remoteVerifyFull = buildPgPoolConfig(
    'postgresql://user:pass@pooler.example.invalid:6543/postgres?sslmode=verify-full',
    {},
  );
  assert.deepEqual(clientParams(remoteVerifyFull).ssl, { rejectUnauthorized: true });

  const remoteOverrideFalse = buildPgPoolConfig(
    'postgresql://user:pass@pooler.example.invalid:6543/postgres?sslmode=verify-full',
    { LAB_DB_SSL_REJECT_UNAUTHORIZED: '0' },
  );
  assert.deepEqual(clientParams(remoteOverrideFalse).ssl, { rejectUnauthorized: false });

  // Remote URL without sslmode still enables TLS with Supabase-compatible default.
  const remoteDefault = buildPgPoolConfig('postgresql://user:pass@pooler.example.invalid:6543/postgres', {});
  assert.deepEqual(clientParams(remoteDefault).ssl, { rejectUnauthorized: false });

  // Schema startup option survives pg-connection-string parsing and overrides any URL search_path.
  const withSchema = buildPgPoolConfig(
    'postgresql://user:pass@pooler.example.invalid:6543/postgres?options=-c%20search_path%3Dpublic&sslmode=require',
    { LAB_DB_SCHEMA: 'lio_lab' },
  );
  assert.equal(withSchema.options, '-c search_path=lio_lab');
  assert.doesNotMatch(withSchema.connectionString ?? '', /options=/);
  assert.equal(clientParams(withSchema).options, '-c search_path=lio_lab');

  const withExtraOption = buildPgPoolConfig(
    'postgresql://user:pass@pooler.example.invalid:6543/postgres?options=-c%20jit%3Doff',
    { LAB_DB_SCHEMA: 'lio_lab' },
  );
  assert.equal(clientParams(withExtraOption).options, '-c jit=off -c search_path=lio_lab');

  // Invalid TLS override, schema, and malformed URL fail closed without leaking secrets.
  assert.throws(
    () => buildPgPoolConfig('postgresql://user:pass@pooler.example.invalid:6543/postgres', {
      LAB_DB_SSL_REJECT_UNAUTHORIZED: 'maybe',
    }),
    /LAB_DB_SSL_REJECT_UNAUTHORIZED/,
  );
  assert.throws(
    () => buildPgPoolConfig('postgresql://user:pass@pooler.example.invalid:6543/postgres', {
      LAB_DB_SCHEMA: 'bad-schema',
    }),
    /LAB_DB_SCHEMA/,
  );
  assert.throws(
    () => buildPgPoolConfig('not-a-url-with-super-secret-password', {}),
    (error: unknown) => error instanceof Error && !error.message.includes('super-secret-password'),
  );
});

test('pg pool path enforces schema via direct startup option or SET LOCAL fallback', async () => {
  await withGlobals(async () => {
    const db = await import('../lib/db.ts');
    const g = globalThis as Record<string, unknown>;

    // Case 1: Pooler / server honors search_path=lio_lab (zero per-query transaction wrapper).
    await withEnv({
      DATABASE_URL: 'postgresql://user:pass@pooler.example.invalid:6543/postgres',
      LAB_DB_SCHEMA: 'lio_lab',
    }, async () => {
      const seen: string[] = [];
      let connects = 0;
      g.__labRunner = undefined;
      g.__labReady = undefined;
      g.__labPool = {
        on() {},
        async query(sql: string) {
          seen.push(sql);
          if (sql.includes('pg_namespace')) return { rowCount: 1, rows: [{ '?column?': 1 }] };
          if (sql.includes('current_schema()')) return { rowCount: 1, rows: [{ schema: 'lio_lab' }] };
          if (sql.includes("key = 'schema'")) return { rowCount: 0, rows: [] };
          return { rowCount: 1, rows: [{ value: 'ok' }] };
        },
        async connect() {
          connects++;
          throw new Error('should not open manual transaction when current_schema matches');
        },
      };
      // Trigger makeRunner via q() after bypassing ready() with a pre-resolved __labReady.
      g.__labReady = Promise.resolve();
      const rows = await db.q<{ value: string }>('select value from settings where key = $1', ['x']);
      assert.deepEqual(rows, [{ value: 'ok' }]);
      assert.equal(connects, 0);
      assert.ok(seen.some((s) => s.includes('pg_namespace')));
      assert.ok(seen.some((s) => s.includes('current_schema()')));
      assert.ok(!seen.some((s) => s.startsWith('create schema')));
    });

    // Case 2: Schema missing and pooler dropped startup options -> creates schema and wraps queries in SET LOCAL.
    await withEnv({
      DATABASE_URL: 'postgresql://user:pass@pooler.example.invalid:6543/postgres',
      LAB_DB_SCHEMA: 'lio_lab',
    }, async () => {
      const poolSql: string[] = [];
      const txSql: string[] = [];
      const releases: (boolean | undefined)[] = [];
      g.__labRunner = undefined;
      g.__labReady = Promise.resolve();
      g.__labPool = {
        on() {},
        async query(sql: string) {
          poolSql.push(sql);
          if (sql.includes('pg_namespace')) return { rowCount: 0, rows: [] };
          if (sql === 'create schema if not exists "lio_lab"') return { rowCount: 0, rows: [] };
          if (sql.includes('current_schema()')) return { rowCount: 1, rows: [{ schema: 'public' }] };
          throw new Error(`unexpected direct pool query: ${sql}`);
        },
        async connect() {
          return {
            async query(sql: string) {
              txSql.push(sql);
              if (sql === 'select fail') throw new Error('boom');
              return { rows: [{ schema: 'lio_lab' }] };
            },
            release(err?: boolean) {
              releases.push(err);
            },
          };
        },
      };
      const rows = await db.q<{ schema: string }>('select current_schema() as schema');
      assert.deepEqual(rows, [{ schema: 'lio_lab' }]);
      assert.ok(poolSql.includes('create schema if not exists "lio_lab"'));
      assert.deepEqual(txSql, [
        'begin',
        'set local search_path to "lio_lab"',
        'select current_schema() as schema',
        'commit',
      ]);
      assert.deepEqual(releases, [undefined]);

      txSql.length = 0;
      releases.length = 0;
      await assert.rejects(db.q('select fail'), /boom/);
      assert.deepEqual(txSql, [
        'begin',
        'set local search_path to "lio_lab"',
        'select fail',
        'rollback',
      ]);
      assert.deepEqual(releases, [undefined]);
    });
  });
});

test('PGlite isolates lab tables inside LAB_DB_SCHEMA and leaves public untouched', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'lab-schema-'));
  try {
    await withGlobals(async () => {
      await withEnv({
        DATABASE_URL: undefined,
        VERCEL: undefined,
        LAB_PGLITE_DIR: dir,
        LAB_DB_SCHEMA: 'lio_lab',
      }, async () => {
        const g = globalThis as Record<string, unknown>;
        delete g.__labPool;
        delete g.__labRunner;
        delete g.__labReady;
        const db = await import('../lib/db.ts');
        const schemaRow = await db.one<{ schema: string }>('select current_schema() as schema');
        assert.equal(schemaRow?.schema, 'lio_lab');
        const labTables = await db.one<{ n: number }>(
          `select count(*)::int as n from information_schema.tables where table_schema = 'lio_lab' and table_name in ('questions', 'rounds', 'settings')`,
        );
        const publicTables = await db.one<{ n: number }>(
          `select count(*)::int as n from information_schema.tables where table_schema = 'public'`,
        );
        assert.equal(labTables?.n, 3);
        assert.equal(publicTables?.n, 0);
      });
    });
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('/api/tick and /api/harness/run require auth first and short-circuit with zero DB/LLM calls when LAB_CRON_PAUSED=1', async (t) => {
  await withGlobals(async () => {
    const g = globalThis as Record<string, unknown>;
    let dbCalls = 0;
    let fetchCalls = 0;
    g.__labRunner = Promise.resolve(async () => {
      dbCalls++;
      throw new Error('database must not be queried while LAB_CRON_PAUSED=1');
    });
    g.__labReady = Promise.resolve();
    t.mock.method(globalThis, 'fetch', () => {
      fetchCalls++;
      throw new Error('network must not be called while LAB_CRON_PAUSED=1');
    });

    const tickRoute = await import('../app/api/tick/route.ts');
    const harnessRoute = await import('../app/api/harness/run/route.ts');

    await withEnv({
      VERCEL: '1',
      CRON_SECRET: 'unit-test-cron-secret',
      LAB_PASSWORD: 'unit-test-password',
      LAB_CRON_PAUSED: '1',
    }, async () => {
      // Unauthenticated callers must still receive 401 and must not probe paused state.
      g.__testAuthHeader = '';
      for (const res of [
        await tickRoute.GET(new Request('https://example.invalid/api/tick')),
        await tickRoute.POST(new Request('https://example.invalid/api/tick', { method: 'POST' })),
        await harnessRoute.GET(),
        await harnessRoute.POST(),
      ]) {
        assert.equal(res.status, 401);
        assert.deepEqual(await res.json(), { error: 'unauthorized' });
      }

      // Authorized cron callers receive 200 { ok: true, paused: true } with zero DB or fetch calls.
      g.__testAuthHeader = 'Bearer unit-test-cron-secret';
      for (const res of [
        await tickRoute.GET(new Request('https://example.invalid/api/tick')),
        await tickRoute.POST(new Request('https://example.invalid/api/tick', { method: 'POST' })),
        await harnessRoute.GET(),
        await harnessRoute.POST(),
      ]) {
        assert.equal(res.status, 200);
        assert.deepEqual(await res.json(), { ok: true, paused: true });
      }
      assert.equal(dbCalls, 0);
      assert.equal(fetchCalls, 0);

      // When LAB_CRON_PAUSED is not '1', handlers proceed past the pause guard and hit the DB runner.
      process.env.LAB_CRON_PAUSED = '0';
      await assert.rejects(
        tickRoute.GET(new Request('https://example.invalid/api/tick')),
        /database must not be queried/,
      );
      const harnessRes = await harnessRoute.GET();
      assert.equal(harnessRes.status, 500);
      assert.match(((await harnessRes.json()) as { error: string }).error, /database must not be queried/);
      assert.ok(dbCalls >= 2);
      assert.equal(fetchCalls, 0);
    });
  });
});
