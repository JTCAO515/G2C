import { JURY_WEIGHTS } from './model-scorecard.ts';

// Both queries bind a to the experiment answer and b to its same-round baseline.
// Use only judges who scored both answers on the same dimensions. The round's
// stored composites can have different juries, or consist of code checks alone.
export const MATCHED_JURY = `
  join lateral (
    with shared as (
      select sa.overall as trial, sb.overall as baseline, sa.dims as tdims, sb.dims as bdims
      from answer_scores sa
      join answer_scores sb on sb.answer_id = b.id and sb.judge_model = sa.judge_model
      where sa.answer_id = a.id and sa.overall is not null and sb.overall is not null
        and array(select jsonb_object_keys(sa.dims) order by 1) = array(select jsonb_object_keys(sb.dims) order by 1)
    ), dimensions as (
      select d.key, avg(d.value::double precision) as trial, avg((s.bdims->>d.key)::double precision) as baseline
      from shared s cross join lateral jsonb_each_text(s.tdims) d
      group by d.key
    )
    select avg(trial) as tj, avg(baseline) as bj, count(*)::int as judge_count,
      (select jsonb_object_agg(key, trial) from dimensions) as tdims,
      (select jsonb_object_agg(key, baseline) from dimensions) as bdims
    from shared
    having count(*) > 0
  ) jury on true`;

function pairedComposite(answer: 'a' | 'b', jury: 'tj' | 'bj') {
  const score = `25 * ${answer}.rule_rate + 0.75 * jury.${jury}`;
  return `case when ${answer}.rule_checks @> '[{"redLine":true,"passed":false}]'::jsonb then least(${score}, 30) else ${score} end`;
}

export const PAIRED_SCORES = `${pairedComposite('a', 'tj')} as tc, ${pairedComposite('b', 'bj')} as bc`;

// Full-rubric quality, used by the versioned three-model benchmark.
function weightedQuality(answer: 'a' | 'b', dims: 'tdims' | 'bdims') {
  const weighted = Object.entries(JURY_WEIGHTS).map(([key, weight]) =>
    `((jury.${dims}->>'${key}')::double precision - 1) / 3.0 * ${weight}`).join(' + ');
  const score = `(0.8 * (${weighted}) + 20 * ${answer}.rule_rate)`;
  return `case when ${score} is null then null
    when ${answer}.rule_checks @> '[{"redLine":true,"passed":false}]'::jsonb then least(${score}, 30) else ${score} end`;
}

export const QUALITY_PAIR_SCORES = `${weightedQuality('a', 'tdims')} as tc, ${weightedQuality('b', 'bdims')} as bc`;

export const FINISHED_PAIR = `r.status = 'done'
  and a.error is null and b.error is null
  and a.composite is not null and b.composite is not null
  and a.rule_rate is not null and b.rule_rate is not null`;

export const HARNESS_PAIRS = `
  with pairs as (
    select r.id, r.question_id, r.created_at, ${PAIRED_SCORES}, jury.tj, jury.bj,
      (jury.tdims->>'accuracy')::double precision - (jury.bdims->>'accuracy')::double precision as accuracy_delta,
      (jury.tdims->>'format')::double precision - (jury.bdims->>'format')::double precision as format_delta, a.latency_ms - b.latency_ms as latency_delta
    from answers a
    join rounds r on r.id = a.round_id
    join answers b on b.round_id = r.id and b.contestant_id = $2
    join contestants c on c.id = a.contestant_id
    join contestants base on base.id = b.contestant_id
    join prompts p on p.id = a.prompt_id
    ${MATCHED_JURY}
    where a.contestant_id = $1 and c.model = base.model and ${FINISHED_PAIR}
      and b.prompt_id = case
        when c.harness_item is not null then p.parent_id
        when c.trial = 'depth' then a.prompt_id
        else base.prompt_id
      end
      and (c.trial is distinct from 'depth' or a.prompt_id = c.prompt_id)
  )
  select count(*)::int as n, count(distinct question_id)::int as distinct_questions,
    count(*) filter (where tc > bc)::int as wins, count(*) filter (where tc < bc)::int as losses,
    avg(accuracy_delta) as accuracy_delta, avg(format_delta) as format_delta,
    avg(tc - bc) as delta, avg(tj - bj) as jury_delta,
    avg(tc) as composite, avg(bc) as base, avg(latency_delta)::double precision as latency_delta,
    array(select id from pairs order by created_at desc, id desc limit 3) as sample_rounds
  from pairs`;

export const FORMAT_DEPTH_PAIRS = `
  select c.id as trial, r.id as round_id, qn.id as question_id, qn.scenario, qn.locale, jsonb_array_length(qn.turns) > 1 as multi_turn, ${PAIRED_SCORES},
    a.rule_rate as tr, b.rule_rate as br, a.latency_ms as tl, b.latency_ms as bl,
    a.output_tokens as to_, b.output_tokens as bo, jury.tdims, jury.bdims
  from answers a
  join contestants c on c.id = a.contestant_id and (c.grp = 'trial' or c.id = 'lio-flash-think')
  join rounds r on r.id = a.round_id
  join questions qn on qn.id = r.question_id
  join answers b on b.round_id = r.id and b.contestant_id = c.baseline
  join contestants base on base.id = b.contestant_id
  ${MATCHED_JURY}
  where ${FINISHED_PAIR}
    and (c.trial is distinct from 'depth' or a.prompt_id = b.prompt_id)
    and (not c.enabled or (a.prompt_id = c.prompt_id and b.prompt_id = base.prompt_id))
  order by r.created_at desc, r.id desc, c.id
  limit 20000`;
