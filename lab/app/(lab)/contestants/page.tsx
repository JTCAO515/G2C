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
      <h1>选手和说明书</h1>
      <p className="small muted">
        一个“选手” = 一个 AI + 一份说明书（也叫提示词，就是事先交代给 AI 的话）+ 回答前要不要先想一会儿。
        “Lio 自己”这组（上线组）用和 App 一样的 AI，只换说明书；“对照组”（参照组）用别家的 AI；“实验组”只为回答格式和思考深度的实验而设。
        标了“建议放进 App”也只是提醒，不会自动改 App。
      </p>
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
          <label className="field">模型（供应商/模型名：dashscope/、deepseek/、volcengine/、zhipu/、openai/、google/ 开头，后面写该家控制台里的模型名）<input type="text" name="model" placeholder="zhipu/glm-5.2" required /></label>
          <label className="field">显示名<input type="text" name="label" placeholder="Kimi" /></label>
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

      <h2>说明书是怎么一版版改出来的</h2>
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
      <p className="small muted">每考一些轮，系统拿目前分数最高的那份说明书，交给另一个 AI，让它读 Lio 答得差的题和你写的意见，改出一个新版本。新版本放进来一起考；考够了还垫底的版本会被停用。</p>
    </>
  );
}
