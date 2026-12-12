import Link from 'next/link';
import { ROUND_SOURCES, SCENARIOS } from '@/lib/config';
import { LATEST_ANSWERS } from '@/lib/score-review';
import { QUESTION_EVIDENCE } from '@/lib/question-evidence';
import { focusOnly } from '@/lib/focus-gate';
import { roundMode } from '@/lib/models';
import { q } from '@/lib/db';
import { BUILTIN_BATCHES } from '@/lib/question-import';
import { addQuestion, generateNow, importQuestions } from '../../actions';
import { ScoreTag, Scenario, SOURCE, when } from '../../ui';

const FILTERS = [['', '全部'], ['manual', '我出的'], ['generated', '模型出题'], ['repo', '题库']] as const;

type Search = { show?: string; scenario?: string; locale?: string; text?: string; multi?: string; source?: string; error?: string; sort?: string; batch?: string; imported?: string; skipped?: string; import_error?: string };

export default async function Questions({ searchParams }: { searchParams: Promise<Search> }) {
  const { show, source = '', error, sort, batch = '', imported, skipped, import_error, scenario = '', locale = '', text = '', multi } = await searchParams;
  const mode = roundMode();
  const showAll = show === 'all' || imported !== undefined;
  const order = sort === 'weak' ? 'latest.score asc nulls last' : 'latest.created_at desc nulls last';
  const [exclusive, rows, batches] = await Promise.all([
    focusOnly(),
    q<{ id: string; source: string; author: string; locale: string; scenario: string; turns: string[]; runs: number; avg_score: number | null; status: string; created_at: string; why: string | null; reference_answer: string | null; tags: string[] | null; batch: string | null }>(
      `${LATEST_ANSWERS} select q.id, q.source, q.author, q.locale, q.scenario, q.turns, q.status, q.created_at, q.why, q.reference_answer, q.tags, q.batch,
         latest.score as avg_score, coalesce(latest.replies, 0) as runs
       from questions q left join latest on latest.question_id = q.id where ($8::boolean or latest.answer_id is not null) and ($2 = '' or source = $2) and ($3 = '' or batch = $3)
       and ($4 = '' or scenario = $4) and ($5 = '' or locale = $5)
       and ($6 = '' or strpos(lower(turns::text), lower($6)) > 0)
       and (not $7::boolean or jsonb_array_length(turns) > 1)
       order by status = 'active' desc, ${order}, q.created_at desc limit 300`, [mode, source, batch, scenario, locale, text.slice(0, 160), multi === '1', showAll]),
    q<{ batch: string; n: number; played: number }>(
      `${QUESTION_EVIDENCE} select batch, count(*)::int as n, count(*) filter (where runs > 0)::int as played from mode_questions where batch is not null group by batch`, [mode]),
  ]);
  const imported_ = new Map(batches.map((b) => [b.batch, b]));
  return (
    <>
      <h1>题库</h1>
      <p className="small muted">默认只看已回答。现役得分取最近一次成功回答，数据取自{ROUND_SOURCES[mode]}。</p>

      <form method="get" className="card row scorecard-filters">
        <label className="pick"><input type="checkbox" name="show" value="all" defaultChecked={showAll} />含未回答</label>
        <input type="hidden" name="source" value={source} />
        <input type="hidden" name="batch" value={batch} />
        <input type="hidden" name="sort" value={sort ?? ''} />
        <label className="field">搜索题目<input type="text" name="text" defaultValue={text} maxLength={160} /></label>
        <label className="field">题型<select name="scenario" defaultValue={scenario}>
          <option value="">全部题型</option>
          {Object.entries(SCENARIOS).map(([key, title]) => <option key={key} value={key}>{title}</option>)}
        </select></label>
        <label className="field">语言<select name="locale" defaultValue={locale}>
          <option value="">中英都看</option><option value="zh">中文</option><option value="en">英文</option>
        </select></label>
        <label className="pick"><input type="checkbox" name="multi" value="1" defaultChecked={multi === '1'} />仅多轮</label>
        <div><button type="submit">筛选题库</button></div>
      </form>

      {exclusive ? <p><Link href="/focus">50 题专测中，暂停出题与导入 →</Link></p> : <details open={!!error || !!import_error || imported !== undefined}>
      <summary>人工出题与批量导入</summary>
      <form action={addQuestion} className="card grid" style={{ gap: 10 }}>
        <b>人工出题</b>
        <span className="small muted">优先进入下一轮。</span>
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
          <label className="pick"><input type="checkbox" name="run_now" defaultChecked /> 保存后立即作答</label>
          <button className="primary" type="submit">保存这道题</button>
        </div>
      </form>

      <div className="card grid" style={{ gap: 10, marginTop: 16 }}>
        <b>批量导入题目</b>
        <span className="small muted">
          与人工题同等优先，首次作答进入抽查。按 id 或问题文本去重。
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
                {done && <div className="small">已导入 {done.n} 道，已作答 {done.played} 道 · <Link href={`/questions?show=all&batch=${encodeURIComponent(b.batch)}`}>只看这批</Link></div>}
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
              scenario 可选 {Object.keys(SCENARIOS).join(' / ')}；checks 可用 require、forbid、first_sentence、min_units、max_units、days、steps、han_terms。多轮题的 require 检查全段答复。逐轮要求写进 per_turn，例如 {'[null, {"require":[["电梯"]]}]'}，数组长度和游客发言数相同。
            </span>
            <textarea name="json" style={{ minHeight: 140, fontFamily: 'monospace', fontSize: 12 }} />
            <div className="row">
              <label className="field">出题人<input type="text" name="author" placeholder="JT" /></label>
              <button className="primary" type="submit">检查并导入</button>
            </div>
          </form>
        </details>
      </div>

      </details>}

      <div className="actions" style={{ marginTop: 20 }}>
        {batch && <Link href="/questions" className="button" style={{ borderColor: 'var(--text)' }}>题集：{batch} ✕</Link>}
        {FILTERS.map(([k, v]) => (
          <Link key={k} href={`/questions?${showAll ? 'show=all&' : ''}source=${k}${sort ? `&sort=${sort}` : ''}`} className="button" style={source === k ? { borderColor: 'var(--text)' } : undefined}>{v}</Link>
        ))}
        <Link href={`/questions?${showAll ? 'show=all&' : ''}source=${source}&sort=${sort === 'weak' ? '' : 'weak'}`} className="button">{sort === 'weak' ? '按时间排' : '现役得分最低的在前'}</Link>
        {!exclusive && <form action={generateNow}><button type="submit">让模型现在出 5 道题</button></form>}
      </div>

      {!rows.length && <p>没有匹配的题目。<Link href="/questions?show=all">查看全部题库（含未回答）</Link></p>}
      <table style={{ marginTop: 12 }}>
        <thead><tr><th>问题</th><th>来源</th><th>题型</th><th className="num">成功作答</th><th className="num">现役得分</th><th>时间</th></tr></thead>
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
      <p className="small muted">本页显示 {rows.length} 题{rows.length >= 300 ? '（只显示前 300）' : ''}。</p>
    </>
  );
}
