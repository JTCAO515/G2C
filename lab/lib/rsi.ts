import { LIVE_ID } from './config.ts';
import { FINISHED_PAIR, fullJury, MATCHED_JURY, QUALITY_PAIR_SCORES } from './paired-evidence.ts';

export type RunComparison = {
  id: string; label: string; prompt_id: string; questions: number; pairs: number;
  gain: number; accuracy_delta: number; violations: number; weak_rounds: string[];
};

export const RSI_COMPARISONS = `with recent as (
  select * from rounds where status = 'done' and data_mode = $1 order by created_at desc, id desc limit 60
), matched as (
  select c.id, c.label, c.prompt_id, r.id as round_id, r.question_id, r.created_at, ${QUALITY_PAIR_SCORES},
    (jury.tdims->>'accuracy')::float - (jury.bdims->>'accuracy')::float as accuracy_delta
  from recent r join questions q on q.id = r.question_id and q.status = 'active'
  join answers b on b.round_id = r.id and b.contestant_id = '${LIVE_ID}'
  join contestants base on base.id = b.contestant_id and b.prompt_id = base.prompt_id
  join answers a on a.round_id = r.id
  join contestants c on c.id = a.contestant_id and a.prompt_id = c.prompt_id
  ${MATCHED_JURY}
  where ${FINISHED_PAIR} and c.enabled and c.grp = 'prod' and c.harness_item is null
    and (c.id = base.id or c.generation > 0) and c.model = base.model and c.depth is not distinct from base.depth
    and ${fullJury('$2')}
), by_question as (
  select id, label, prompt_id, question_id, count(*) as pairs, avg(tc - bc) as gain, avg(accuracy_delta) as accuracy_delta,
    avg(tc) as quality,
    (array_agg(round_id order by created_at desc, round_id desc))[1] as sample
  from matched where tc is not null and bc is not null group by id, label, prompt_id, question_id
)
select id, label, prompt_id, count(*)::int as questions, sum(pairs)::int as pairs,
  avg(gain) as gain, avg(accuracy_delta) as accuracy_delta,
  (select count(*)::int from recent r join answers candidate on candidate.round_id = r.id
   where candidate.contestant_id = by_question.id and candidate.prompt_id = by_question.prompt_id
     and candidate.rule_checks @> '[{"redLine":true,"passed":false}]'::jsonb) as violations,
  (array_agg(sample order by quality, question_id))[1:6] as weak_rounds
from by_question group by id, label, prompt_id order by gain desc, questions desc, id`;

export function nextParent(rows: RunComparison[], minimum: number, failed: Set<string>) {
  const eligible = rows.filter(row => row.questions >= minimum);
  const baseline = eligible.find(row => row.id === LIVE_ID);
  if (!baseline) return null;
  return eligible.find(row => row.id !== LIVE_ID && row.gain > 0 && row.accuracy_delta >= 0 &&
    row.violations === 0 && !failed.has(row.id)) ?? baseline;
}
