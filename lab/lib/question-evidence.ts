import { LIVE_ID } from './config.ts';

export const ORIGINAL_WORDING = `not exists (
  select 1 from questions original where original.id = r.question_id
    and (select jsonb_agg(turn.value->'content' order by turn.pos)
         from jsonb_array_elements(a.transcript) with ordinality turn(value, pos)
         where turn.value->>'role' = 'user') <> original.turns
)`;

// $1 selects the stored round source. Only completed regular rounds contributed to the original
// question counters. Rebuild the same 60/40 moving average, skipping missing baseline scores.
export const QUESTION_EVIDENCE = `with results as (
  select r.question_id, a.composite,
    count(a.composite) over (partition by r.question_id order by r.created_at, r.id rows unbounded preceding) as scored,
    count(a.composite) over (partition by r.question_id) as total
  from rounds r left join answers a on a.round_id = r.id and a.contestant_id = '${LIVE_ID}'
  where r.status = 'done' and ${ORIGINAL_WORDING} and r.data_mode = $1
), scores as (
  select question_id, count(*)::int as runs,
    sum(composite * case when scored = 1 then 1 else 0.4 end * power(0.6, total - scored)) as avg_score
  from results group by question_id
), mode_questions as (
  select q.id, q.subject, q.source, q.author, q.locale, q.scenario, q.turns, q.checks, q.why, q.origin,
    q.reference_answer, q.priority, q.status, q.created_at, q.tags, q.batch,
    coalesce(s.runs, 0) as runs, s.avg_score
  from questions q left join scores s on s.question_id = q.id
)`;
