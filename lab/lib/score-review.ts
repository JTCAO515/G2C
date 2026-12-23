import { LIVE_ID, MODEL_EPOCH } from './config.ts';
import { ORIGINAL_WORDING, QUESTION_EVIDENCE } from './question-evidence.ts';
import { JURY_WEIGHTS } from './model-scorecard.ts';

const TODAY = "r.created_at >= (date_trunc('day', now() at time zone 'Asia/Shanghai') at time zone 'Asia/Shanghai')";
export const SINCE_MODEL = `r.created_at >= '${MODEL_EPOCH}'::timestamptz`;
/** today: Beijing today; model: since the current DeepSeek snapshot (MODEL_EPOCH); all: every reply ever. */
export type Period = 'today' | 'model' | 'all';

/** Whether the current model has a successful live reply in the original wording for question mq. */
const REFRESHED = `exists (
  select 1 from rounds r join answers a on a.round_id = r.id and a.contestant_id = '${LIVE_ID}'
  where r.question_id = mq.id and r.data_mode = $1 and r.status = 'done' and ${SINCE_MODEL} and ${ORIGINAL_WORDING}
    and a.error is null and btrim(a.final_text) <> '')`;
const ATTEMPTS = `(select count(*) from rounds r where r.question_id = mq.id and r.data_mode = $1 and r.status <> 'skipped_no_credit' and ${SINCE_MODEL})`;
/** Most new-model rounds one question gets before the refresh leaves it to the normal mix (it may keep failing). */
export const REFRESH_ATTEMPTS = 3;

/** One active question the current model has not answered yet: fewest attempts first, then JT's (priority), then random. */
export const STALE_QUESTION = `${QUESTION_EVIDENCE} select mq.* from mode_questions mq
where mq.status = 'active' and not ${REFRESHED} and ${ATTEMPTS} < ${REFRESH_ATTEMPTS}
order by ${ATTEMPTS}, mq.priority desc, random() limit 1`;

/** Active questions, and how many of them the current model has answered. */
export const REFRESH_PROGRESS = `select count(*)::int as active, count(*) filter (where ${REFRESHED})::int as refreshed
from questions mq where mq.status = 'active'`;
export const PERIODS: readonly Period[] = ['today', 'model', 'all'];
const since = (period: Period | boolean) => {
  const value = period === true ? 'today' : period === false ? 'all' : period;
  return value === 'today' ? 'and ' + TODAY : value === 'model' ? 'and ' + SINCE_MODEL : '';
};

export const TODAY_JURY = `with scored as (
  select a.id, a.composite, array_agg(s.judge_model order by s.judge_model) as judges
  from rounds r join answers a on a.round_id = r.id and a.contestant_id = '${LIVE_ID}'
  join answer_scores s on s.answer_id = a.id and s.overall is not null
    and s.dims ?& array[${Object.keys(JURY_WEIGHTS).map(key => `'${key}'`).join(', ')}]
  where r.data_mode = $1 and r.status = 'done' and ${ORIGINAL_WORDING} and ${TODAY}
    and not exists (select 1 from judgments j where j.round_id = r.id and j.judge_model = s.judge_model and j.error is not null)
    and a.error is null and btrim(a.final_text) <> '' and a.composite is not null
  group by a.id, a.composite
)
select judges, count(*)::int as rounds, avg(composite) as mean from scored
group by judges order by rounds desc`;

function latestAnswers(period: Period | boolean) {
  return `with latest as (
  select distinct on (r.question_id) r.question_id, r.id as round_id, r.created_at, a.id as answer_id,
    a.composite as score, count(*) over (partition by r.question_id)::int as replies
  from rounds r join answers a on a.round_id = r.id and a.contestant_id = '${LIVE_ID}'
  where r.data_mode = $1 and r.status = 'done' and ${ORIGINAL_WORDING} and a.error is null and btrim(a.final_text) <> ''
    ${since(period)}
  order by r.question_id, r.created_at desc, r.id desc
)`;
}

export const LATEST_ANSWERS = latestAnswers(false);

export type ScoreSummary = {
  answered: number; replies: number; scored: number; mean: number | null; median: number | null;
  under60: number; under75: number; under90: number; top: number;
};

export function scoreSummary(period: Period | boolean) {
  return `${latestAnswers(period)}
  select count(*)::int answered, coalesce(sum(replies), 0)::int replies, count(score)::int scored,
    avg(score) as mean, percentile_cont(0.5) within group (order by score) as median,
    count(*) filter (where score < 60)::int under60,
    count(*) filter (where score >= 60 and score < 75)::int under75,
    count(*) filter (where score >= 75 and score < 90)::int under90,
    count(*) filter (where score >= 90)::int top from latest`;
}

export const SCORE_SUMMARY = scoreSummary(false);

export type ScoreRow = {
  question_id: string; round_id: string; answer_id: string; created_at: string; score: number | null;
  replies: number; turns: string[]; scenario: string; locale: string; source: string; batch: string | null;
  variants: { label: string; score: number | null }[]; judges: number; judge_models: string[]; better: number; has_reference: boolean;
};

export function scoreRows(recent: boolean, period: Period | boolean = false) {
  return `${latestAnswers(period)}, page as (
    select latest.*, q.turns, q.scenario, q.locale, q.source, q.batch, q.origin, q.why, q.checks, q.reference_answer is not null as has_reference
    from latest join questions q on q.id = question_id
    where ($2 = '' or q.source = $2) and ($3 = '' or q.id = $3)
    order by ${recent ? '' : 'score asc nulls last,'} latest.created_at desc, round_id desc limit $4 offset $5
  )
  select page.*,
    cardinality(jury.models) as judges, jury.models as judge_models,
    (select count(*)::int from judgments j where j.round_id = page.round_id and j.better_answer is not null) as better,
    coalesce((select jsonb_agg(jsonb_build_object('label', c.label, 'score', a.composite) order by c.id)
      from answers a join contestants c on c.id = a.contestant_id
      where a.round_id = page.round_id and a.id <> page.answer_id and a.error is null and btrim(a.final_text) <> ''), '[]') as variants
  from page cross join lateral (select array(select s.judge_model from answer_scores s
    where s.answer_id = page.answer_id and s.overall is not null order by s.judge_model) as models) jury
  order by ${recent ? '' : 'score asc nulls last,'} created_at desc, round_id desc`;
}

type Dimension = keyof typeof JURY_WEIGHTS;
type Rating = { judge: string; overall: number; dims: Partial<Record<Dimension, number>>; reason: string; quote: string; fact_issue: string | null };
export type AnswerEvidence = {
  round_id: string; answer_id: string; contestant_id: string; model: string; prompt_id: string; score: number | null;
  transcript: { role: string; content: string }[]; turn_calls: unknown; rule_checks: { redLine?: boolean; passed: boolean }[];
  latency_ms?: number | null; saved_at?: string; label?: string;
  ratings: Rating[];
};

export const ANSWER_EVIDENCE = `select a.round_id, a.id as answer_id, a.contestant_id, c.model, a.prompt_id,
  a.composite as score, a.transcript, a.turn_calls, a.rule_checks, a.latency_ms, a.format_stats, c.inject, c.harness_item,
  a.created_at as saved_at, c.label,
  coalesce((select jsonb_agg(jsonb_build_object('judge', s.judge_model, 'overall', s.overall, 'dims', s.dims,
    'reason', s.reason, 'quote', s.quote, 'fact_issue', s.fact_issue) order by s.judge_model)
    from answer_scores s where s.answer_id = a.id and s.overall is not null), '[]') as ratings
  from answers a join contestants c on c.id = a.contestant_id
  where a.round_id = any($1::text[]) and a.error is null and btrim(a.final_text) <> ''`;

const interventions = {
  accuracy: ['事实注入', '核对评委指出的事实，检查触发轮和事实卡；证据不足时明确不确定性。'],
  task: ['意图与约束', '核对哪一轮漏了约束，先回答当前意图，再补必要的澄清。'],
  concrete: ['可执行性', '把泛泛建议改为下一步、条件与备选方案，避免编造细节。'],
  reading: ['阅读顺序', '把结论移到首屏，合并重复背景。'],
  format: ['回答板块', '按问题选择结论、步骤、注意事项，删去不适用的空板块。'],
  followup: ['多轮追问', '重放前文，只追问会改变建议且用户尚未给出的条件。'],
};

export function diagnose(answer: Pick<AnswerEvidence, 'score' | 'ratings' | 'rule_checks'>) {
  if (answer.rule_checks?.some(check => check.redLine && !check.passed)) {
    return { area: '底线检查', action: '先复现未通过的底线检查，不修改评分规则。', metric: 'red_line' };
  }
  if (answer.score === null || !answer.ratings.length) {
    return { area: '评分缺失', action: '核查评审是否完成，不把缺分当低分。', metric: null };
  }
  const gaps = (Object.keys(JURY_WEIGHTS) as Dimension[]).flatMap(key => {
    const values = answer.ratings.flatMap(rating => rating.dims?.[key] == null ? [] : [rating.dims[key]]);
    if (!values.length) return [];
    const mean = values.reduce((sum, value) => sum + value, 0) / values.length;
    return [{ key, mean, loss: (4 - mean) * JURY_WEIGHTS[key] }];
  }).sort((left, right) => right.loss - left.loss);
  const gap = gaps[0];
  if (!gap?.loss) return { area: '回归对照', action: '检查规则扣分并保留为对照，不凭高分修改提示词。', metric: null };
  const [area, action] = interventions[gap.key];
  return { area, action, metric: gap.key, mean: gap.mean };
}
