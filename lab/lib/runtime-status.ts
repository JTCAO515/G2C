import { json, one, q } from './db';
import { skippedProviders, type SkippedProvider } from './models';
import { costCny } from './pricing';

export type RuntimeStage = 'preparing' | 'writing' | 'answering' | 'judging';
type ActiveWork = { stage: RuntimeStage; models: string[]; started: number; workStarted: number; roundId?: string };
export type RuntimeStatus = {
  active: ActiveWork | null;
  last: number | null;
  workMs: number;
  inFlightMs: number;
  cost: number | null;
  pricedCalls: number;
  totalCalls: number;
  paused: boolean;
  skippedProviders: SkippedProvider[];
};

const activeKey = 'runtime:active';
const lastKey = 'runtime:last';
const workKey = () => `runtime:work:${new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' })}`;

export async function publishWork(stage: RuntimeStage, models: string[] = [], roundId?: string) {
  const started = Date.now();
  await q(`insert into settings (key, value) values ($1, $2::jsonb)
    on conflict (key) do update set value = excluded.value || jsonb_build_object('workStarted',
      case when $3::boolean then excluded.value->'workStarted'
        else coalesce(settings.value->'workStarted', excluded.value->'workStarted') end)`,
  [activeKey, json({ stage, models: [...new Set(models)], started, workStarted: started, roundId }), stage === 'preparing']);
}

export async function finishWork(started: number) {
  const now = Date.now();
  await q(`with completed as (
      insert into settings (key, value) values ($1, to_jsonb($2::bigint)) on conflict (key)
      do update set value = to_jsonb((settings.value)::bigint + $2::bigint)
    ), last as (
      insert into settings (key, value) values ($3, to_jsonb($4::bigint)) on conflict (key)
      do update set value = excluded.value
    )
    delete from settings where key = $5`,
  [workKey(), now - started, lastKey, now, activeKey]);
}

export async function runtimeStatus(): Promise<RuntimeStatus> {
  const [active, work, last, state, usage, skipped] = await Promise.all([
    one<{ value: ActiveWork }>(`select value from settings where key = $1`, [activeKey]),
    one<{ value: number }>(`select value from settings where key = $1`, [workKey()]),
    one<{ value: number }>(`select value from settings where key = $1`, [lastKey]),
    one<{ value: boolean | null }>(`select (value->>'paused')::boolean as value from settings where key = 'main'`),
    q<{ model: string; calls: number; input_tokens: string; output_tokens: string }>(
      `select model, calls, input_tokens, output_tokens from usage where day = (now() at time zone 'Asia/Shanghai')::date`),
    skippedProviders(),
  ]);
  let cost = 0;
  let pricedCalls = 0;
  let totalCalls = 0;
  for (const row of usage) {
    totalCalls += row.calls;
    const estimate = costCny(row.model, Number(row.input_tokens), Number(row.output_tokens));
    if (estimate === null) continue;
    cost += estimate;
    pricedCalls += row.calls;
  }
  const running = active?.value && Date.now() - active.value.started < 830_000 ? active.value : null;
  return {
    active: running,
    workMs: work?.value ?? 0,
    inFlightMs: running ? Date.now() - (running.workStarted ?? running.started) : 0,
    last: last?.value ?? null,
    cost: pricedCalls ? cost : null,
    pricedCalls,
    totalCalls,
    paused: state?.value ?? false,
    skippedProviders: skipped,
  };
}
