import Link from 'next/link';
import { notFound } from 'next/navigation';
import { CHECK_CATALOG } from '@/lib/checks';
import { QUESTION_EVIDENCE } from '@/lib/question-evidence';
import { ROUND_SOURCES, type RoundSource } from '@/lib/config';
import { roundMode } from '@/lib/models';
import { one, q } from '@/lib/db';
import { changeFocusPick, runQuestion, setQuestionStatus, setReference } from '../../../actions';
import { readPick } from '@/lib/focus';
import { ScoreTag, Scenario, SOURCE, Turns, when } from '../../../ui';

export default async function QuestionPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const mode = roundMode();
  const [question, rounds, scores, pick] = await Promise.all([
  one<{ id: string; source: string; author: string; locale: string; scenario: string; turns: string[]; checks: Record<string, any>; why: string | null; origin: string | null; reference_answer: string | null; status: string; runs: number; avg_score: number | null; created_at: string }>(
    `${QUESTION_EVIDENCE} select * from mode_questions where id = $2`, [mode, id]),
  q<{ id: string; created_at: string; status: string; data_mode: RoundSource; review_reason: string | null }>(
    `select id, created_at, status, data_mode, review_reason from rounds where question_id = $1 and data_mode = $2 order by created_at desc limit 30`, [id, mode]),
  q<{ round_id: string; label: string; composite: number | null; error: string | null }>(
    `select a.round_id, c.label, a.composite, a.error from answers a join contestants c on c.id = a.contestant_id
     join rounds r on r.id = a.round_id where r.question_id = $1 and r.data_mode = $2 order by c.grp desc, c.created_at`, [id, mode]),
    readPick(),
  ]);
  if (!question) notFound();
  const checks = question.checks ?? {};
  const describe: string[] = [];
  if (checks.min_units) describe.push(`至少 ${checks.min_units} ${question.locale === 'zh' ? '字' : '词'}`);
  if (checks.max_units) describe.push(`最多 ${checks.max_units} ${question.locale === 'zh' ? '字' : '词'}`);
  if (checks.days) describe.push(`写满 ${checks.days} 天，每天分时段`);
  if (checks.steps) describe.push(`至少 ${checks.steps} 个步骤`);
  if (checks.han_terms) describe.push(`至少 ${checks.han_terms} 个中文地名`);
  if (checks.first_sentence) describe.push(`第一句包含：${checks.first_sentence.join(' 或 ')}`);
  if (checks.forbid) describe.push(`不出现：${checks.forbid.join('、')}`);
  return (
    <>
      <h1>一道题</h1>
      <div className="card grid" style={{ gap: 8 }}>
        <div className="tags">
          <Scenario id={question.scenario} />
          <span className="tag">{question.locale === 'zh' ? '中文' : '英文'}</span>
          <span className="tag accent">{SOURCE[question.source] ?? question.source}{question.source === 'generated' ? ` · ${question.author}` : ''}</span>
          {question.status !== 'active' && <span className="tag warn">已停用</span>}
          <span className="small muted" style={{ marginLeft: 'auto' }}>{when(question.created_at)} · {ROUND_SOURCES[mode]}跑过 {question.runs} 次 · 历史加权分 <ScoreTag value={question.avg_score} /></span>
        </div>
        <Turns turns={question.turns} />
        {question.why && <div className="small muted">出题意图：{question.why}</div>}
        {question.origin && <div className="small muted">出处：{question.origin}</div>}
        <div className="small">
          <b>代码检查</b>：{CHECK_CATALOG.filter((c) => ['red_line', 'language', 'no_template', 'no_markup'].includes(c.id)).map((c) => c.label).join('、')}（每道题都查）
          {describe.length > 0 && `；${describe.join('；')}`}
          {(checks.require ?? []).map((g: string[], i: number) => <div key={i}>要点 {i + 1}：{g.map((w) => w.replace(/\\/g, '')).join(' / ')}</div>)}
        </div>
        <div className="actions">
          {question.status === 'active' && <Link href={`/harness?question=${id}#inject`} className="button">用这道题做 Harness 实验</Link>}
          <form action={runQuestion}><input type="hidden" name="id" value={id} /><button className="primary" type="submit">现在再答一次</button></form>
          <form action={setQuestionStatus}>
            <input type="hidden" name="id" value={id} />
            <input type="hidden" name="status" value={question.status === 'active' ? 'retired' : 'active'} />
            <button type="submit">{question.status === 'active' ? '停用这道题' : '重新启用'}</button>
          </form>
          {question.status === 'active' && <form action={changeFocusPick}>
            <input type="hidden" name="intent" value={pick.include.includes(id) ? 'unpin' : 'pin'} />
            <input type="hidden" name="id" value={id} /><input type="hidden" name="ids" value={id} />
            <input type="hidden" name="back" value={`/questions/${encodeURIComponent(id)}`} />
            <button type="submit">{pick.include.includes(id) ? '移出下个 50 题系列' : '加入下个 50 题系列'}</button>
          </form>}
        </div>
      </div>

      <details open={!!question.reference_answer}>
        <summary>查看或编辑标准答案</summary>
      <form action={setReference} className="card grid" style={{ gap: 8, marginTop: 12 }}>
        <input type="hidden" name="id" value={id} />
        {rounds[0] && !question.reference_answer && <div className="small"><Link href={`/rounds/${rounds[0].id}?reveal=1#better`}>看最近一轮评委写的优化答案 →</Link></div>}
        <label className="field">标准答案（你写的或从评委优化答案改来的；评委打分和改提示词时都会参考）
          <textarea name="reference" defaultValue={question.reference_answer ?? ''} />
        </label>
        <div><button type="submit">保存标准答案</button></div>
      </form>

      </details>
      <h2>历次答题</h2>
      {question.runs > 0 && <a href={`/api/export/score-review?question=${encodeURIComponent(id)}`} download="lio-case.json">下载此题的 Agent 复盘包</a>}
      {rounds.length === 0 && <p className="muted">还没跑过。刚保存的题一般 1–3 分钟后出结果，刷新即可。</p>}
      <table>
        <tbody>
          {rounds.map((r) => (
            <tr key={r.id}>
              <td className="small muted" style={{ width: 120 }}><Link href={`/rounds/${r.id}?reveal=1`}>{when(r.created_at)}</Link></td>
              <td>
                <div className="tags">
                  <span className="tag">{ROUND_SOURCES[r.data_mode]}</span>
                  {r.status === 'running' && <span className="tag warn">进行中</span>}
                  {scores.filter((s) => s.round_id === r.id).map((s, i) => (
                    <span key={i} className="tag">{s.label}：{s.error ? '出错' : s.composite === null ? '未评' : Math.round(s.composite)}</span>
                  ))}
                  {r.review_reason && <span className="tag warn">{r.review_reason}</span>}
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
