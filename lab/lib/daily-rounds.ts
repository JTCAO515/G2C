import { RUN_LIMIT_MS, type RoundSource } from './config';
import { AsyncLocalStorage } from 'node:async_hooks';
import { acquire, CLEAR_FAILURES_KEY, getSettings, one, q, release } from './db';

const DAY = "(now() at time zone 'Asia/Shanghai')::date";
const MIDNIGHT = `(${DAY}::timestamp at time zone 'Asia/Shanghai')`;
const BASE_START = `greatest(${MIDNIGHT},
  (select (value #>> '{}')::timestamptz from settings where key = '${CLEAR_FAILURES_KEY}'))`;
const REFRESH_KEY = `'rounds:refresh:' || ${DAY}::text`;

const REFRESH_AT = `(select (value->>'at')::timestamptz from settings where key = ${REFRESH_KEY})`;
const REFRESH_LIMIT = `(select (value->>'limit')::int from settings where key = ${REFRESH_KEY})`;

export type DailyWindow = {
  day: string; elapsed: number; start: number; started: number; completed: number; used: number; refreshed: boolean; confirmed: number | null;
};

export async function dailyWindow() {
  const [window] = await q<DailyWindow>(
    `with clock as (
       select ${DAY}::text as day, ${MIDNIGHT} as midnight,
         ${REFRESH_AT} as refreshed_at, ${REFRESH_LIMIT} as confirmed,
         ${BASE_START} as prior
     ), limits as (
       select *, greatest(refreshed_at, prior) as since from clock
     )
     select day, floor(extract(epoch from now() - midnight) / 60)::int as elapsed,
       floor(extract(epoch from since - midnight) / 60)::int as start, refreshed_at is not null as refreshed, confirmed,
       counts.*
     from limits cross join lateral (
       select count(*) filter (where status <> 'skipped_no_credit')::int as started,
         count(*) filter (where status in ('done','focus_rewrite','focus_screen'))::int as completed,
         count(*) filter (where created_at >= since and status <> 'skipped_no_credit')::int as used
       from rounds where created_at >= midnight
     ) counts`);
  return window;
}

/** The series a round belongs to; unlimited: JT's "only the series, as many rounds as possible" (share 1 on /focus). */
export const focusReservation = new AsyncLocalStorage<{ id: string; unlimited: boolean }>();

export function focusBudget(window: DailyWindow, configured: number) {
  // JT 12-15: no fixed ceiling on the series' rounds; the configured daily number and the model call limits decide.
  return roundPlan({ ...window, used: window.started, start: 0, confirmed: null }, configured);
}

export function automaticSeats(callsLeft: number, roundsLeft: number, turns: number) {
  if (callsLeft < turns) return 0;
  return Math.max(1, Math.floor(callsLeft / roundsLeft / turns));
}

export function clockLabel(minute: number) {
  return [Math.floor(minute / 60), minute % 60].map(part => String(part).padStart(2, '0')).join(':');
}

export function roundPlan(window: Pick<DailyWindow, 'elapsed' | 'start' | 'used'> & { confirmed?: number | null }, configured: number) {
  // A refresh restarts the count; the current setting is the limit even if it was raised after the refresh (JT 12-15).
  const limit = configured;
  const { elapsed, start, used } = window;
  if (!limit) return { limit, due: 0, remaining: 0, message: '每日轮数为 0，自动答题已关闭' };
  if (used >= limit) return { limit, due: 0, remaining: 0, message: '今日轮数已用完，明日 00:00 重新起算' };
  const first = Math.floor(start / 5);
  const slots = 288 - first;
  const current = Math.floor(elapsed / 5) - first;
  const target = Math.ceil((current + 1) * limit / slots);
  const due = Math.max(0, target - used);
  const next = (first + Math.floor(used * slots / limit)) * 5;
  return { limit, due, remaining: limit - used, message: due ? '已到答题时段，按定时任务执行' : `下次放出轮数：${clockLabel(next)}` };
}

export class ScheduleChanged extends Error {}

export async function startScheduledRound(roundId: string, questionId: string, mode: RoundSource, day: string, limit: number) {
  const focus = focusReservation.getStore();
  const started = await one(
    `with configuration as (
       select value from settings where key = 'main' for update
     ), permit as (
       select id from harness_reports where id = $6 and status = 'focus50'
         and evidence->>'state'='active' and evidence->>'pending'=$2 and evidence->>'mode'=$3
         and evidence->>'pendingRound' is null for update
     ), started as (
     insert into rounds (id, question_id, status, data_mode)
     select $1, $2, 'running', $3 from configuration
     where ${DAY}::text = $4 and value->'paused' = 'false'::jsonb
       and (value->>'dailyRounds')::int = $5::int
       and (($7::boolean and $6::text is not null) or (select count(*) from rounds where created_at >= greatest(${BASE_START}, ${REFRESH_AT}) and status <> 'skipped_no_credit')
         < $5::int)
       and ($6::text is null or (exists (select 1 from permit)
         and ($7::boolean or (select count(*) from rounds where created_at >= ${MIDNIGHT} and status <> 'skipped_no_credit') < $5::int)))
     returning id
     ), receipt as (
       update harness_reports set evidence=jsonb_set(evidence, '{pendingRound}', to_jsonb(started.id))
       from started where harness_reports.id=$6 returning started.id
     )
     select id from started where $6::text is null or exists (select 1 from receipt)`,
    [roundId, questionId, mode, day, limit, focus?.id ?? null, focus?.unlimited ?? false]);
  if (!started) throw new ScheduleChanged('已暂停、日期或轮数发生变化，本次停止开轮');
}

export async function refreshToday(day: string, limit: number) {
  if (!(await acquire(RUN_LIMIT_MS + 30_000))) return 'busy';
  try {
    const settings = await getSettings();
    if (!Number.isSafeInteger(limit) || limit <= 0 || settings.dailyRounds !== limit) return 'changed';
    const reset = await one(
      `with refreshed as (
        insert into settings (key, value)
        select ${REFRESH_KEY}, jsonb_build_object('at', now(), 'limit', $2::int)
        where ${DAY}::text = $1 and (select count(*) from rounds where created_at >= ${BASE_START} and status <> 'skipped_no_credit') >= $2::int
          and (select value->>'dailyRounds' from settings where key = 'main') = $2::int::text
        on conflict do nothing returning key
      )
      insert into events (kind, message)
        select 'manual', '刷新今日自动轮数，重新分配 ' || $2::int::text || ' 轮；各模型用量与费用不重置' from refreshed
        returning id`, [day, limit]);
    return reset ? 'done' : 'changed';
  } finally {
    await release();
  }
}
