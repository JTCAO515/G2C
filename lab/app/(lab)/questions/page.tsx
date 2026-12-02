import Link from 'next/link';
import { SCENARIOS } from '@/lib/config';
import { q } from '@/lib/db';
import { BUILTIN_BATCHES } from '@/lib/question-import';
import { addQuestion, generateNow, importQuestions } from '../../actions';
import { ScoreTag, Scenario, SOURCE, when } from '../../ui';

const FILTERS = [['', '全部'], ['manual', '我出的'], ['generated', '模型出题'], ['repo', '题库']] as const;

type Search = { source?: string; error?: string; sort?: string; batch?: string; imported?: string; skipped?: string; import_error?: string };

export default async function Questions({ searchParams }: { searchParams: Promise<Search> }) {
  const { source = '', error, sort, batch = '', imported, skipped, import_error } = await searchParams;
  const order = sort === 'weak' ? 'avg_score asc nulls last' : 'created_at desc';
  const [rows, batches] = await Promise.all([
    q<{ id: string; source: string; author: string; locale: string; scenario: string; turns: string[]; runs: number; avg_score: number | null; status: string; created_at: string; why: string | null; reference_answer: string | null; tags: string[] | null; batch: string | null }>(
      `select * from questions where ($1 = '' or source = $1) and ($2 = '' or batch = $2) order by status = 'active' desc, ${order} limit 300`, [source, batch]),
    q<{ batch: string; n: number; played: number }>(
      `select batch, count(*)::int as n, count(*) filter (where runs > 0)::int as played from questions where batch is not null group by batch`),
  ]);
  const imported_ = new Map(batches.map((b) => [b.batch, b]));
  return (
    <>
      <h1>题目</h1>

      <form action={addQuestion} className="card grid" style={{ gap: 10 }}>
        <b>我来出题</b>
        <span className="small muted">你出的题会排在最前面，下一轮就考；之后会和其他题一起反复考，说明书每改一版都会再考一遍。</span>
        {error === 'turns' && <span className="small" style={{ color: 'var(--bad)' }}>先写游客的问题</span>}
        <label className="field">
          游客说的话（多轮对话就每行一句，按顺序）
          <textarea name="turns" required placeholder={'我带着两个大箱子，从北京南站去王府井，坐地铁方便吗？'} />
        </label>
        <div className="row">
          <label className="field">语言
            <select name="locale" defaultValue="zh"><option value="zh">中文</option><option value="en">英文</option></select>
          </label>
          <label className="field">题型
            <select name="scenario" defaultValue="practical">
              {Object.entries(SCENARIOS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
          <label className="field">行程天数（行程题才填）
            <input type="number" name="days" min={1} max={14} />
          </label>
        </div>
        <label className="field">
          好回答必须提到的要点（可选，每行一组，同一组里用 / 分隔可以互相替代的词）
          <textarea name="key_points" style={{ minHeight: 60 }} placeholder={'电梯/直梯/无障碍\n出租车/打车/滴滴'} />
        </label>
        <label className="field">
          想测什么（可选，裁判看不到，只给你自己和反思模型看）
          <input type="text" name="why" placeholder="带行李时会不会提醒换乘有没有电梯" />
        </label>
        <label className="field">
          你心目中的标准答案（可选，裁判会参考）
          <textarea name="reference" style={{ minHeight: 60 }} />
        </label>
        <div className="actions">
          <label className="pick"><input type="checkbox" name="run_now" defaultChecked /> 保存后马上作答</label>
          <button className="primary" type="submit">保存这道题</button>
        </div>
      </form>

      <div className="card grid" style={{ gap: 10, marginTop: 16 }}>
        <b>批量导入题目</b>
        <span className="small muted">
          导入的题和你亲手出的题一样：排在最前面先跑，每道题第一次作答会进“人工抽查”队列。同一道题（同 id 或同样的话）只导入一次。
        </span>
        {imported !== undefined && <span className="tag good">已导入 {imported} 道{Number(skipped) ? `，${skipped} 道已存在跳过` : ''}</span>}
        {import_error && <span className="small" style={{ color: 'var(--bad)' }}>导入失败，一道都没写入：{import_error}</span>}
        {BUILTIN_BATCHES.map((b) => {
          const done = imported_.get(b.batch);
          return (
            <form key={b.batch} action={importQuestions} className="row" style={{ alignItems: 'center', gap: 10 }}>
              <input type="hidden" name="builtin" value={b.batch} />
              <div style={{ flex: 1 }}>
                <b>{b.batch}</b>（{b.questions.length} 道，出题人 {b.author ?? '—'}）
                {b.note && <div className="small muted">{b.note}</div>}
                {done && <div className="small">已导入 {done.n} 道，已作答 {done.played} 道 · <Link href={`/questions?batch=${encodeURIComponent(b.batch)}`}>只看这批</Link></div>}
              </div>
              <button className={done ? undefined : 'primary'} type="submit">{done ? '补导入缺的题' : '导入这批题'}</button>
            </form>
          );
        })}
        <details>
          <summary className="small">粘贴 JSON 导入</summary>
          <form action={importQuestions} className="grid" style={{ gap: 8, marginTop: 8 }}>
            <span className="small muted">
              格式：{'{"batch":"名称","questions":[{"id":"可选","locale":"zh","scenario":"practical","turns":["游客的话"],"checks":{"require":[["要点","同义词"]],"max_units":400},"why":"想测什么","tags":["靠谱"]}]}'}。
              scenario 可选 {Object.keys(SCENARIOS).join(' / ')}；checks 可用 require、forbid、first_sentence、min_units、max_units、days、steps、han_terms。
            </span>
            <textarea name="json" style={{ minHeight: 140, fontFamily: 'monospace', fontSize: 12 }} />
            <div className="row">
              <label className="field">出题人<input type="text" name="author" placeholder="JT" /></label>
              <button className="primary" type="submit">检查并导入</button>
            </div>
          </form>
        </details>
      </div>

      <div className="actions" style={{ marginTop: 20 }}>
        {batch && <Link href="/questions" className="button" style={{ borderColor: 'var(--text)' }}>题集：{batch} ✕</Link>}
        {FILTERS.map(([k, v]) => (
          <Link key={k} href={`/questions?source=${k}${sort ? `&sort=${sort}` : ''}`} className="button" style={source === k ? { borderColor: 'var(--text)' } : undefined}>{v}</Link>
        ))}
        <Link href={`/questions?source=${source}&sort=${sort === 'weak' ? '' : 'weak'}`} className="button">{sort === 'weak' ? '按时间排' : '现役得分最低的在前'}</Link>
        <form action={generateNow}><button type="submit">让模型现在出 5 道题</button></form>
      </div>

      <table style={{ marginTop: 12 }}>
        <thead><tr><th>问题</th><th>来源</th><th>题型</th><th className="num">跑过</th><th className="num">现役得分</th><th>时间</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id} style={{ opacity: r.status === 'active' ? 1 : 0.5 }}>
              <td>
                <Link href={`/questions/${r.id}`}>{r.turns.join(' → ').slice(0, 90)}</Link>
                {r.why && <div className="small muted">{r.why}</div>}
                {(r.batch || (r.tags ?? []).length > 0) && (
                  <div className="tags">{r.batch && <span className="tag">{r.batch}</span>}{(r.tags ?? []).map((t) => <span key={t} className="tag">{t}</span>)}</div>
                )}
              </td>
              <td className="small">{SOURCE[r.source] ?? r.source}{r.source === 'generated' && <div className="muted">{r.author}</div>}{r.reference_answer && <div className="tag good">有标准答案</div>}</td>
              <td><Scenario id={r.scenario} /> <span className="tag">{r.locale === 'zh' ? '中' : '英'}</span></td>
              <td className="num">{r.runs}</td>
              <td className="num"><ScoreTag value={r.avg_score} /></td>
              <td className="small muted">{when(r.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="small muted">“Lio 得分”是 App 里的 Lio 在这道题上最近几次的平均分（越新的一次算得越重）。共 {rows.length} 题{rows.length >= 300 ? '（只显示前 300）' : ''}。</p>
    </>
  );
}
