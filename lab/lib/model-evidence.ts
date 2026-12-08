import { MATCHED_JURY } from './paired-evidence';

// Every row is a recorded attempt, including provider failures. Only the quality
// columns require a finished same-question comparison against the current Lio.
export const MODEL_EVIDENCE = `
  with recent as (
    select r.id, q.id as question_id, q.turns
    from rounds r join questions q on q.id = r.question_id
    where r.status in ('done', 'failed') and r.data_mode = $7
      and r.created_at > now() - make_interval(days => $2::int)
      and ($3::text is null or q.scenario = $3)
      and ($4::text is null or q.locale = $4)
      and (not $5::boolean or jsonb_array_length(q.turns) > 1)
    order by r.created_at desc, r.id desc limit 1500
  ), pairs as (
    select a.id, jury.tdims, jury.bdims, b.rule_rate as baseline_rules,
      b.rule_checks @> '[{"redLine":true,"passed":false}]'::jsonb as baseline_red_line
    from recent r
    join answers a on a.round_id = r.id and a.contestant_id = any($1::text[])
    join contestants c on c.id = a.contestant_id and c.prompt_id = a.prompt_id
    join answers b on b.round_id = r.id and b.contestant_id = $6 and b.prompt_id = a.prompt_id
    ${MATCHED_JURY}
    where a.error is null and b.error is null and a.composite is not null and b.composite is not null
  )
  select c.id as contestant_id, c.model, r.question_id, a.error,
    coalesce(a.rule_checks @> '[{"redLine":true,"passed":false}]'::jsonb, false) as red_line,
    a.rule_rate, pairs.tdims, pairs.bdims, pairs.baseline_rules, pairs.baseline_red_line,
    a.first_token_ms as first_ms,
    coalesce(a.turn_ms, a.latency_ms / greatest(1, jsonb_array_length(r.turns))) as turn_ms,
    a.input_tokens, a.output_tokens, a.cached_tokens, coalesce(a.turns, jsonb_array_length(r.turns)) as turns
  from recent r join answers a on a.round_id = r.id
  join contestants c on c.id = a.contestant_id
  join contestants current_lio on current_lio.id = $6 and c.prompt_id = current_lio.prompt_id
  left join pairs on pairs.id = a.id
  where c.id = any($1::text[]) and a.prompt_id = c.prompt_id`;
