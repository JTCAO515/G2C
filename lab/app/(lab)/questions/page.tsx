import Link from 'next/link';
import { SCENARIOS } from '@/lib/config';
import { q } from '@/lib/db';
import { addQuestion, generateNow } from '../../actions';
import { ScoreTag, Scenario, SOURCE, when } from '../../ui';

const FILTERS = [['', '全部'], ['manual', '我出的'], ['generated', '模型出题'], ['repo', '题库']] as const;

export default async function Questions({ searchParams }: { searchParams: Promise<{ source?: string; error?: string; sort?: string }> }) {
  const { source = '', error, sort } = await searchParams;
  const order = sort === 'weak' ? 'avg_score asc nulls last' : 'created_at desc';
  const rows = await q<{ id: string; source: string; author: string; locale: string; scenario: string; turns: string[]; runs: number; avg_score: number | null; status: string; created_at: string; why: string | null; reference_answer: string | null }>(
    `select * from questions where ($1 = '' or source = $1) order by status = 'active' desc, ${order} limit 300`, [source]);
  return (
    <>
      <h1>题库与出题</h1>

      <form action={addQuestion} className="card grid" style={{ gap: 10 }}>
        <b>我来出题</b>
        <span className="small muted">你出的题会排在最前面，下一轮就作答；之后和其他题一起反复跑，每次提示词有新版本都会再测。</span>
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

      <div className="actions" style={{ marginTop: 20 }}>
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
      <p className="small muted">现役得分是现役 Lio 在这道题上的滑动平均（新的一次占 40%）。共 {rows.length} 题{rows.length >= 300 ? '（只显示前 300）' : ''}。</p>
    </>
  );
}
