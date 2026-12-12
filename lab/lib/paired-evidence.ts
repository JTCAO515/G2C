import { CONVERSATION_RUBRIC } from './checks.ts';
import { JURY_WEIGHTS } from './model-scorecard.ts';
import { COMPARISON_MIN_JUDGES, JUDGE_MODELS } from './model-policy.ts';

// Both queries bind a to the experiment answer and b to its same-round baseline.
// Use only judges who scored both answers on the same dimensions. The round's
// stored composites can have different juries, or consist of code checks alone.
export const MATCHED_JURY = `
  join lateral (
    with shared as (
      select sa.judge_model, sa.overall as trial, sb.overall as baseline, sa.dims as tdims, sb.dims as bdims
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
      array_agg(judge_model) as judge_models, min(trial - baseline) < 0 and max(trial - baseline) > 0 as judge_split,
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

export const COMPARISON_REPEATS = 3;
export const COMPARISON_MAX_ATTEMPTS = 6;

export function fullJury(roles: string) {
  return `jury.judge_models @> ${roles}::text[] and jury.judge_count = ${JUDGE_MODELS.length}
    and a.format_stats->>'rubric' = '${CONVERSATION_RUBRIC}' and b.format_stats->>'rubric' = '${CONVERSATION_RUBRIC}'
    and not exists (select 1 from answer_scores s where s.answer_id in (a.id, b.id)
      and s.judge_model = any(${roles}::text[]) and not (s.dims ?& array[${Object.keys(JURY_WEIGHTS).map(key => `'${key}'`).join(', ')}]))`;
}

function harnessPairs(controlled: boolean, rsi = false) {
  return `
  with ${controlled ? `
  arms as (
    select sibling.contestant_id
    from contestants c join harness_items item on item.id = c.harness_item
    join harness_items sibling on sibling.report_id = item.report_id
    where c.id = $1 and sibling.contestant_id is not null
  ), eligible as (` : 'pairs as ('}
    select r.id, r.question_id, r.created_at, a.contestant_id, ${controlled || rsi ? QUALITY_PAIR_SCORES : PAIRED_SCORES}, jury.tj, jury.bj,
      (jury.tdims->>'accuracy')::double precision - (jury.bdims->>'accuracy')::double precision as accuracy_delta,
      (jury.tdims->>'format')::double precision - (jury.bdims->>'format')::double precision as format_delta,
      a.latency_ms - b.latency_ms as latency_delta
      ${controlled ? `, a.turn_calls, jury.judge_split, a.rule_checks, b.rule_checks as base_checks` : ''}
    from answers a
    join rounds r on r.id = a.round_id
    join answers b on b.round_id = r.id and b.contestant_id = $2
    join contestants c on c.id = a.contestant_id
    join contestants base on base.id = b.contestant_id
    join prompts p on p.id = a.prompt_id
    ${MATCHED_JURY}
    where ${controlled ? `a.contestant_id in (select contestant_id from arms)
      and jury.judge_models @> $3::text[] and jury.judge_count >= ${COMPARISON_MIN_JUDGES}
      and a.format_stats->>'rubric' = '${CONVERSATION_RUBRIC}'
      and b.format_stats->>'rubric' = '${CONVERSATION_RUBRIC}'` : 'a.contestant_id = $1'}
      ${rsi ? `and ${fullJury('$4')}` : ''}
      and r.data_mode = ${controlled ? '$4' : '$3'} and c.model = base.model and ${FINISHED_PAIR}
      and b.prompt_id = case
        when c.harness_item is not null then p.parent_id
        when c.trial = 'depth' then a.prompt_id
        else base.prompt_id
      end
      and (c.trial is distinct from 'depth' or a.prompt_id = c.prompt_id)
  )${controlled ? `, pairs as (
    select * from eligible e where e.contestant_id = $1 and e.tc is not null and e.bc is not null
      and (select count(distinct peer.contestant_id) from eligible peer
           where peer.id = e.id and peer.tc is not null and peer.bc is not null) = (select count(*) from arms)
  ), coverage as (
    select r.question_id, count(*)::int as attempts
    from answers a join rounds r on r.id = a.round_id
    where a.contestant_id = $1 and r.data_mode = $4 group by r.question_id
  ), by_question as (
    select c.question_id, c.attempts, count(p.id)::int as n, avg(p.tc - p.bc) as delta,
      avg(p.accuracy_delta) as accuracy_delta, avg(p.format_delta) as format_delta,
      avg(p.latency_delta)::double precision as latency_delta,
      count(*) filter (where p.turn_calls @> '[{"triggered":true}]'::jsonb)::int as triggered,
      count(*) filter (where p.turn_calls @> '[{"injected":true}]'::jsonb)::int as injected,
      count(*) filter (where p.judge_split)::int as judge_splits,
      count(*) filter (where p.rule_checks @> '[{"redLine":true,"passed":false}]'::jsonb)::int as red_lines,
      count(*) filter (where p.base_checks @> '[{"redLine":true,"passed":false}]'::jsonb)::int as base_red_lines,
      (array_agg(p.id order by p.created_at desc, p.id desc) filter (where p.id is not null))[1] as sample_round
    from coverage c left join pairs p on p.question_id = c.question_id group by c.question_id, c.attempts
  )` : ''}
  select count(*)::int as n, count(distinct question_id)::int as distinct_questions,
    count(*) filter (where tc > bc)::int as wins, count(*) filter (where tc < bc)::int as losses,
    avg(accuracy_delta) as accuracy_delta, avg(format_delta) as format_delta,
    avg(tc - bc) as delta, avg(tj - bj) as jury_delta,
    avg(tc) as composite, avg(bc) as base, avg(latency_delta)::double precision as latency_delta,
    array(select id from pairs order by created_at desc, id desc limit 3) as sample_rounds
    ${controlled ? `, (select jsonb_object_agg(question_id, to_jsonb(b) - 'question_id') from by_question b) as by_question` : ''}
  from pairs`;
}

export const HARNESS_PAIRS = harnessPairs(false);
export const HARNESS_RSI_PAIRS = harnessPairs(false, true);
export const HARNESS_COMPARISON_PAIRS = harnessPairs(true);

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
  where ${FINISHED_PAIR} and r.data_mode = $1
    and (c.trial is distinct from 'depth' or a.prompt_id = b.prompt_id)
    and (not c.enabled or (a.prompt_id = c.prompt_id and b.prompt_id = base.prompt_id))
  order by r.created_at desc, r.id desc, c.id
  limit 20000`;
