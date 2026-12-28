import Link from 'next/link';
import { q } from '@/lib/db';
import { leaderboard } from '@/lib/engine';
import { addContestant, recommendContestant, toggleContestant } from '../../actions';
import { ScoreTag, when } from '../../ui';

export default async function Contestants({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const { error } = await searchParams;
  const [board, prompts] = await Promise.all([
    leaderboard(),
    q<{ id: string; parent_id: string | null; author: string; rationale: string | null; changes: string[] | null; created_at: string }>(
    `select id, parent_id, author, rationale, changes, created_at from prompts order by created_at desc`),
  ]);
  return (
    <>
      <h1>选手</h1>
      <p className="small muted">选手 = 模型 + 提示词 + 思考开关。上线组用现役模型；参照组用其他模型；实验组用于格式与思考深度实验。推荐标记不会自动改动产品。</p>
      <table>
        <thead><tr><th>选手</th><th>模型</th><th>提示词</th><th className="num">近 60 轮</th><th className="num">综合</th><th></th></tr></thead>
        <tbody>
          {board.map((c) => (
            <tr key={c.id} style={{ opacity: c.enabled ? 1 : 0.5 }}>
              <td>{c.label} <span className="tag">{c.grp === 'prod' ? '上线组' : c.grp === 'trial' ? '实验组' : '参照组'}</span>{c.recommended && <span className="tag good">推荐进产品</span>}</td>
              <td className="small muted">{c.model}{c.thinking ? ' · 思考' : ''}</td>
              <td className="small"><Link href={`/prompts/${c.prompt_id}`}>{c.prompt_id}</Link>{c.generation > 0 && <span className="muted"> · 第 {c.generation} 代</span>}</td>
              <td className="num">{c.n} 轮{c.errors ? ` · ${c.errors} 错` : ''}</td>
              <td className="num"><ScoreTag value={c.composite} /></td>
              <td>
                <div className="actions small">
                  {!c.protected && (
                    <form action={toggleContestant}><input type="hidden" name="id" value={c.id} /><button className="link" type="submit">{c.enabled ? '停用' : '启用'}</button></form>
                  )}
                  {c.grp === 'prod' && (
                    <form action={recommendContestant}><input type="hidden" name="id" value={c.id} /><button className="link" type="submit">{c.recommended ? '取消推荐' : '推荐进产品'}</button></form>
                  )}
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <form action={addContestant} className="card grid" style={{ gap: 10, marginTop: 16 }}>
        <b>加一个选手</b>
        {error === 'model' && <span className="small" style={{ color: 'var(--bad)' }}>模型名要写成“供应商/模型”，例如 deepseek/deepseek-v4-pro</span>}
        <div className="row">
          <label className="field">模型（5 家白名单：openai/、google/、dashscope/、deepseek/、hunyuan/ 开头，后面写该家控制台里的模型名）<input type="text" name="model" placeholder="deepseek/deepseek-flash" required /></label>
          <label className="field">显示名<input type="text" name="label" placeholder="DeepSeek Flash" /></label>
          <label className="field">提示词
            <select name="prompt_id" defaultValue="p-baseline">
              {prompts.map((p) => <option key={p.id} value={p.id}>{p.id}（{p.author}）</option>)}
            </select>
          </label>
          <label className="field">组
            <select name="grp" defaultValue="ref"><option value="ref">参照组</option><option value="prod">上线组</option></select>
          </label>
        </div>
        <div className="actions">
          <label className="pick"><input type="checkbox" name="thinking" /> 开思考</label>
          <button type="submit">添加</button>
        </div>
      </form>

      <h2>提示词版本</h2>
      <table>
        <thead><tr><th>提示词</th><th>由谁提出</th><th>为什么改</th><th>时间</th></tr></thead>
        <tbody>
          {prompts.map((p) => (
            <tr key={p.id}>
              <td><Link href={`/prompts/${p.id}`}>{p.id}</Link>{p.parent_id && <div className="small muted">基于 {p.parent_id}</div>}</td>
              <td className="small">{p.author}</td>
              <td className="small">{p.rationale}{p.changes?.length ? <ul style={{ margin: '4px 0 0', paddingLeft: 18 }}>{p.changes.map((c, i) => <li key={i}>{c}</li>)}</ul> : null}</td>
              <td className="small muted">{when(p.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="small muted">反思模型基于最高分提示词、低分对战和人工规则生成新版本；样本充足后仍垫底的版本自动停用。</p>
    </>
  );
}
