import { RUN_LIMIT_MS } from './config';
import { acquire, CLEAR_FAILURES_KEY, getSettings, one, q, release } from './db';

const DAY = "(now() at time zone 'Asia/Shanghai')::date";
const MIDNIGHT = `(${DAY}::timestamp at time zone 'Asia/Shanghai')`;
const BASE_START = `greatest(${MIDNIGHT},
  (select (value #>> '{}')::timestamptz from settings where key = '${CLEAR_FAILURES_KEY}'))`;
const REFRESH_KEY = `'rounds:refresh:' || ${DAY}::text`;

export type DailyWindow = {
  day: string; elapsed: number; start: number; started: number; completed: number; used: number; refreshed: boolean;
};

export async function dailyWindow() {
  const [window] = await q<DailyWindow>(
    `with clock as (
       select ${DAY}::text as day, ${MIDNIGHT} as midnight,
         (select (value #>> '{}')::timestamptz from settings where key = ${REFRESH_KEY}) as refreshed_at,
         ${BASE_START} as prior
     ), limits as (
       select *, greatest(refreshed_at, prior) as since from clock
     )
     select day, floor(extract(epoch from now() - midnight) / 60)::int as elapsed,
       floor(extract(epoch from since - midnight) / 60)::int as start, refreshed_at is not null as refreshed,
       counts.*
     from limits cross join lateral (
       select count(*)::int as started, count(*) filter (where status = 'done')::int as completed,
         count(*) filter (where created_at >= since)::int as used from rounds where created_at >= midnight
     ) counts`);
  return window;
}

export function automaticSeats(callsLeft: number, roundsLeft: number, turns: number) {
  if (callsLeft < turns) return 0;
  return Math.max(1, Math.floor(callsLeft / roundsLeft / turns));
}

export function clockLabel(minute: number) {
  return [Math.floor(minute / 60), minute % 60].map(part => String(part).padStart(2, '0')).join(':');
}

export function roundPlan(window: Pick<DailyWindow, 'elapsed' | 'start' | 'used'>, limit: number) {
  const { elapsed, start, used } = window;
  if (!limit) return { due: 0, remaining: 0, message: '每日轮数为 0，自动答题已关闭' };
  if (used >= limit) return { due: 0, remaining: 0, message: '今日轮数已用完，明日 00:00 重新起算' };
  const first = Math.floor(start / 5);
  const slots = 288 - first;
  const current = Math.floor(elapsed / 5) - first;
  const target = Math.ceil((current + 1) * limit / slots);
  const due = Math.max(0, target - used);
  const next = (first + Math.floor(used * slots / limit)) * 5;
  return { due, remaining: limit - used, message: due ? '已到答题时段，按定时任务执行' : `下次放出轮数：${clockLabel(next)}` };
}

export async function refreshToday(day: string, limit: number) {
  if (!(await acquire(RUN_LIMIT_MS + 30_000))) return 'busy';
  try {
    const settings = await getSettings();
    if (!Number.isSafeInteger(limit) || limit <= 0 || settings.dailyRounds !== limit) return 'changed';
    const reset = await one(
      `with refreshed as (
        insert into settings (key, value)
        select ${REFRESH_KEY}, to_jsonb(now())
        where ${DAY}::text = $1 and (select count(*) from rounds where created_at >= ${BASE_START}) >= $2::int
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
