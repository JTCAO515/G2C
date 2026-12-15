import { ROUND_SOURCES, type RoundSource } from '@/lib/config';
import Link from 'next/link';
import { q, one } from '@/lib/db';
import { VERDICTS, DIMENSIONS } from '@/lib/prompts';
import type { CheckResult, FormatStats } from '@/lib/checks';
import { DEPTHS, type Depth } from '@/lib/providers';
import { AppReply } from './app-reply';
import { submitReview } from './actions';
import { BetterAnswers } from './better-answers';
import { fmt, ScoreTag, Scenario, SOURCE, Turns, when } from './ui';

type AnswerRow = {
  id: string; blind_label: string; contestant_id: string; label: string; model: string; thinking: boolean; grp: string;
  transcript: { role: string; content: string }[]; final_text: string | null; error: string | null; rule_checks: CheckResult[] | null;
  rule_rate: number | null; jury_score: number | null; composite: number | null; latency_ms: number | null; wins: number; losses: number;
  turn_calls: { triggered?: boolean; injected?: boolean; depth: Depth | null; ms?: number; started_at?: string; finished_at?: string }[] | null;
  depth: Depth | null; format_stats: FormatStats | null; output_tokens: number | null; created_at: string;
  inject: { text?: string | null; depth?: string | null } | null; focus_title: string | null;
};

const clock = (value: string) => new Date(value).toLocaleTimeString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false });

/** When an answer was generated: each turn's start and finish (recorded from 2026-12-15), else the time it was saved. */
function generated(a: AnswerRow) {
  const calls = (a.turn_calls ?? []).filter(call => call.started_at && call.finished_at);
  if (!calls.length) return `保存于 ${clock(a.created_at)}`;
  const turns = calls.length > 1 ? '（' + calls.map((call, index) => `第 ${index + 1} 轮 ${clock(call.started_at!)}–${clock(call.finished_at!)}`).join('，') + '）' : '';
  return `生成于 ${clock(calls[0].started_at!)}–${clock(calls.at(-1)!.finished_at!)}${turns}`;
}

/** focus50-<mode>[-s<series>]-<generation> → "第 2 系列第 1 代"; null for any other contestant. */
function focusOf(label: string) {
  const match = label.match(/^focus50-[a-z]+(?:-s(\d+))?-(\d+) · /);
  return match ? `50 题复测 · 第 ${match[1] ?? 1} 系列第 ${match[2]} 代` : null;
}

// Scores written before 2026-12-02 used a single "表达" dimension instead of 排版结构 + 阅读感受.
const DIM_NAMES: Record<string, string> = { ...Object.fromEntries(DIMENSIONS.map((d) => [d.key, d.name])), expression: '表达' };

function statsLine(s: FormatStats | null, locale: string | undefined): string {
  if (!s) return '';
  const unit = locale === 'en' ? '词' : '字';
  const parts = [`${s.units} ${unit}`, `首段 ${s.first_units} ${unit}`, `${s.paragraphs} 段`];
  if (s.list_items) parts.push(`${s.list_items} 条列表`);
  if (s.headings) parts.push(`${s.headings} 个标题`);
  if (s.bold) parts.push(`${s.bold} 处加粗`);
  if (s.links) parts.push(`${s.links} 个链接`);
  if (s.messages > 1) parts.push(`${s.messages} 条消息`);
  return parts.join(' · ');
}
type ScoreRow = { answer_id: string; judge_model: string; dims: Record<string, number>; verdict: string | null; reason: string | null; quote: string | null; fact_issue: string | null; overall: number };

export async function RoundView({ roundId, reveal, reviewMode, basePath }: { roundId: string; reveal: boolean; reviewMode?: boolean; basePath: string }) {
  // Every query keys on the round id, so they all run at once; the question comes along through the round.
  const [round, question, answers, scores, judgeErrors, reviews] = await Promise.all([
    one<{ id: string; question_id: string; data_mode: RoundSource; created_at: string; disagreement: number | null; review_reason: string | null; reviewed: boolean; status: string; error: string | null }>(
      `select * from rounds where id = $1`, [roundId]),
    one<{ id: string; source: string; author: string; locale: string; scenario: string; turns: string[]; why: string | null; reference_answer: string | null }>(
      `select qn.* from questions qn join rounds r on r.question_id = qn.id where r.id = $1`, [roundId]),
    q<AnswerRow>(
      `select a.*, c.label, c.model, c.thinking, c.grp, c.depth, c.inject,
         case when c.label like 'focus50-%' then substr(c.label, strpos(c.label, ' · ') + 3) end as focus_title
       from answers a join contestants c on c.id = a.contestant_id
       where a.round_id = $1 order by a.blind_label`, [roundId]),
    q<ScoreRow>(`select s.* from answer_scores s join answers a on a.id = s.answer_id where a.round_id = $1`, [roundId]),
    q<{ judge_model: string; error: string }>(`select judge_model, error from judgments where round_id = $1 and error is not null`, [roundId]),
    q<{ pick_answer_id: string | null; tie: boolean; rewrite: string | null; note: string | null; created_at: string }>(
      `select * from reviews where round_id = $1 order by created_at`, [roundId]),
  ]);
  if (!round) return <p className="muted">找不到这一轮。</p>;
  const actual = answers.find(answer => !answer.error && answer.transcript.length)?.transcript
    .filter(message => message.role === 'user').map(message => message.content);
  const changed = !!actual?.length && JSON.stringify(actual) !== JSON.stringify(question?.turns);
  const series = answers.map(answer => focusOf(answer.label)).find(Boolean) ?? null;
  // In a 50-question round each answer is named by its variant: the live prompt, or the injection it adds.
  const variant = (a: AnswerRow) => a.focus_title ?? (series && !a.inject ? '现役（无注入）' : a.label);
  const name = (a: AnswerRow) => (reveal ? `${variant(a)} · ${a.model}${a.depth ? ` · ${DEPTHS[a.depth]}` : a.thinking ? ' · 思考' : ''}` : `回答 ${a.blind_label}`);

  return (
    <div className="grid" style={{ gap: 16 }}>
      <div className="card grid" style={{ gap: 8 }}>
        <div className="tags">
          {question && <Scenario id={question.scenario} />}
          {question && <span className="tag">{question.locale === 'zh' ? '中文' : '英文'}</span>}
          {question && <span className="tag accent">{SOURCE[question.source] ?? question.source}{question.source === 'generated' ? ` · ${question.author}` : ''}</span>}
          <span className="tag">{ROUND_SOURCES[round.data_mode]}</span>
          {round.review_reason && <span className="tag warn">{round.review_reason}</span>}
          {round.reviewed && <span className="tag good">已抽查</span>}
          {series && <span className="tag accent">{series}</span>}
          <span className="muted small" style={{ marginLeft: 'auto' }}>{when(round.created_at)} · 裁判分歧 {fmt(round.disagreement)} 分</span>
        </div>
        {changed ? <><b>本轮实际问法 · 与题库原文不同</b><Turns turns={actual} /></> : question && <Turns turns={question.turns} />}
        {question?.why && <div className="muted small">出题意图：{question.why}</div>}
        <div className="actions small">
          {question && <Link href={`/questions/${question.id}`}>这道题的全部记录</Link>}
          <Link href={`${basePath}${basePath.includes('?') ? '&' : '?'}reveal=${reveal ? 0 : 1}`}>{reveal ? '隐藏模型名（盲评）' : '显示模型名'}</Link>
        </div>
      </div>

      <div className="answers">
        {answers.map((a) => {
          const mine = scores.filter((s) => s.answer_id === a.id);
          return (
            <div className="answer" key={a.id}>
              <div className="head">
                <span>{name(a)}</span>
                <span className="score"><ScoreTag value={a.composite} /></span>
              </div>
              {reveal && series && <div className="small" style={{ marginBottom: 6 }}>
                <b>{a.inject?.text ? '注入内容：' : '现役提示词，未加注入'}</b>{a.inject?.text && <span className="muted">{a.inject.text}</span>}
              </div>}
              <div className="small muted">{generated(a)}{a.latency_ms ? ` · 共 ${fmt(a.latency_ms / 1000, 1)} 秒` : ''}</div>
              {a.error ? (
                <div className="tag bad">出错：{a.error}</div>
              ) : (
                <>
                  {a.transcript.length > 2 && (
                    <details>
                      <summary>前面的对话（{a.transcript.length / 2 - 1} 轮）</summary>
                      <div className="grid" style={{ gap: 4, marginTop: 6 }}>
                        {a.transcript.slice(0, -1).map((m, i) => (
                          <div className="turn" key={i}><b>{m.role === 'user' ? '游客' : 'Lio'}：</b>{m.content}</div>
                        ))}
                      </div>
                    </details>
                  )}
                  <AppReply text={a.final_text ?? ''} />
                  <details className="small">
                    <summary>Markdown 原文{a.format_stats ? ` · ${statsLine(a.format_stats, question?.locale)}` : ''}</summary>
                    <div className="body" style={{ marginTop: 6 }}>{a.final_text}</div>
                  </details>
                  {reveal && a.turn_calls?.some((call) => call.triggered !== undefined) && (
                    <p className="small muted">
                      {a.turn_calls.map((call, index) => `第 ${index + 1} 轮 ${call.injected ? '已注入' : call.triggered ? '命中规则' : '未加注入'} · ${call.depth ?? '默认思考档'}`).join(' / ')}
                    </p>
                  )}
                  <div className="tags">
                    {(a.rule_checks ?? []).map((c) => (
                      <span key={c.id} className={`tag ${c.passed ? 'good' : c.redLine ? 'bad' : 'warn'}`}>{c.passed ? '✓' : '✗'} {c.turn ? `第 ${c.turn} 轮 · ` : ''}{c.label}</span>
                    ))}
                  </div>
                  <div className="small muted">代码检查 {fmt((a.rule_rate ?? 0) * 100)}% · 裁判均分 {fmt(a.jury_score)} · 名次胜 {a.wins} 负 {a.losses}{a.latency_ms ? ` · ${fmt(a.latency_ms / 1000, 1)} 秒` : ''}{a.output_tokens ? ` · 输出 ${a.output_tokens} token` : ''}</div>
                  {mine.map((s) => (
                    <div className="judge" key={s.judge_model}>
                      <div className="tags">
                        <span className="tag">{reveal ? s.judge_model : '裁判'}</span>
                        <span className={`tag ${s.verdict === 'useful' ? 'good' : s.verdict === 'needs_work' ? 'warn' : 'bad'}`}>{VERDICTS[s.verdict ?? ''] ?? s.verdict}</span>
                        <span className="tag wrap">{Object.entries(s.dims ?? {}).map(([k, v]) => `${DIM_NAMES[k] ?? k} ${v}`).join(' · ')}</span>
                      </div>
                      <div>{s.reason}</div>
                      {s.quote && <div className="muted">“{s.quote}”</div>}
                      {s.fact_issue && <div style={{ color: 'var(--bad)' }}>事实存疑：{s.fact_issue}</div>}
                    </div>
                  ))}
                </>
              )}
            </div>
          );
        })}
      </div>
      {judgeErrors.length > 0 && <div className="small muted">裁判出错：{judgeErrors.map((j) => `${j.judge_model}（${j.error}）`).join('；')}</div>}

      {question && round.status !== 'running' && (
        <BetterAnswers roundId={roundId} questionId={question.id} reference={question.reference_answer} back={`/rounds/${roundId}?reveal=1`} />
      )}

      {reviews.length > 0 && (
        <div className="card small grid" style={{ gap: 4 }}>
          <b>你的抽查记录</b>
          {reviews.map((r, i) => {
            const picked = answers.find((a) => a.id === r.pick_answer_id);
            return (
              <div key={i}>
                {when(r.created_at)}：{r.tie ? '差不多' : picked ? `选了 ${name(picked)}` : '未选'}
                {r.note && ` · 意见：${r.note}`}{r.rewrite && ' · 改写了标准答案'}
              </div>
            );
          })}
        </div>
      )}

      <form action={submitReview} className="card grid" style={{ gap: 10 }}>
        <input type="hidden" name="round_id" value={roundId} />
        <input type="hidden" name="next" value={reviewMode ? 'queue' : 'stay'} />
        <b>你的意见</b>
        {answers.filter((a) => !a.error).length > 1 && (
          <div className="actions">
            {answers.filter((a) => !a.error).map((a) => (
              <label className="pick" key={a.id}><input type="radio" name="pick" value={a.id} /> {reveal ? a.label : a.blind_label} 最好</label>
            ))}
            <label className="pick"><input type="radio" name="pick" value="tie" /> 差不多</label>
          </div>
        )}
        <label className="field">
          一句意见（会变成一条规则，裁判打分和改提示词时都要遵守）
          <input type="text" name="note" placeholder="例如：带行李的问题要先说换乘有没有电梯" />
        </label>
        <div className="actions"><button className="primary" type="submit">{reviewMode ? '提交，看下一条' : '提交'}</button></div>
      </form>
    </div>
  );
}
