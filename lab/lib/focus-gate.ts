import { one } from './db';
import { roundMode } from './models';

export async function focusOnly() {
  const focus = await one<{ state: string }>(
    `select evidence->>'state' as state from harness_reports where status = 'focus50'
     and evidence->>'mode' = $1 order by (evidence->>'generation')::int desc limit 1`, [roundMode()]);
  return !!focus && focus.state !== 'stopped';
}
