import { JURY_WEIGHTS } from '@/lib/model-scorecard';
import { CHECK_CATALOG } from '@/lib/checks';
import { getSettings, invariants, q } from '@/lib/db';
import { DIMENSIONS, LEVELS, generatorSystem, judgeSystem, reflectorSystem } from '@/lib/prompts';
import { addRule, toggleRule } from '../../actions';
import { when } from '../../ui';

export default async function Criteria() {
  const [settings, rules] = await Promise.all([
    getSettings(),
    q<{ id: string; text: string; source: string; status: string; created_at: string; round_id: string | null }>(
    `select * from rules order by status = 'active' desc, created_at desc`),
  ]);
  return (
    <>
      <h1>评分</h1>

      <h2>计分方式</h2>
      <div className="card small grid" style={{ gap: 6 }}>
        <div><b>回答质量</b>由完整裁判量表占 80%、代码检查占 20% 计算，满分 100。准确性在裁判量表中占 {JURY_WEIGHTS.accuracy}%。泄露内部信息时最高 30 分。</div>
        <div><b>裁判均分</b>：每位裁判按下面 {DIMENSIONS.length} 个维度打 1–4 分，取平均后换算成 0–100（1 分 = 0，4 分 = 100），再在裁判之间取平均。</div>
        <div><b>回避</b>：裁判不给同一厂商模型的回答打分；裁判看不到模型名，回答顺序每轮打乱。</div>
        <div><b>名次胜率</b>：每位裁判给本轮回答排名，排在前面的算赢，后面的算输。</div>
        <div><b>进抽查队列</b>：你出的题第一次作答；裁判给同一份回答的分数相差 ≥ {settings.reviewDisagreement} 分；有选手出错；其他轮次按 {Math.round(settings.reviewRandomRate * 100)}% 随机抽。</div>
        <div><b>裁判</b>：每轮从裁判池里抽 {settings.judgesPerRound} 位不同厂商的模型。答题的模型也当裁判，互相评，但不评自家。裁判池：{settings.judges.join('、')}（在“设置”里改）</div>
        <div><b>选手</b>：上线组每轮都上；参照组每轮上 {settings.refPerRound} 个，近 24 小时答得最少的优先，所以各家轮流出场。</div>
      </div>

      <h2>代码检查</h2>
      <table>
        <tbody>
          {CHECK_CATALOG.map((c) => (
            <tr key={c.id}><td style={{ width: 160 }}>{c.label}{c.redLine && <span className="tag bad" style={{ marginLeft: 6 }}>红线</span>}</td><td className="small">{c.detail}</td></tr>
          ))}
        </tbody>
      </table>
      <p className="small muted">前四项每道题都查；其余只在题目设了对应要求时查（题库题来自仓库现有题集，模型出的题和你出的题用“要点”）。</p>

      <h2>评审维度（{DIMENSIONS.length}）</h2>
      <table>
        <tbody>
          {DIMENSIONS.map((d) => <tr key={d.key}><td style={{ width: 120 }}>{d.name}</td><td className="small">{d.detail}</td></tr>)}
        </tbody>
      </table>
      <p className="small muted">{LEVELS} 维度来自 11 月你审过的评审细则 v2（eval/lio_voice_quality_rubric.v2.md），后来加了“准确靠谱”“排版结构”“阅读感受”。</p>

      <h2>人工规则</h2>
      <p className="small muted">来自抽查意见。启用的规则同时用于裁判评分和提示词迭代。</p>
      <form action={addRule} className="row" style={{ marginBottom: 10 }}>
        <input type="text" name="text" placeholder="例如：推荐餐厅时说明能不能刷外卡" />
        <button type="submit" style={{ flex: '0 0 auto' }}>添加规则</button>
      </form>
      <table>
        <tbody>
          {rules.map((r) => (
            <tr key={r.id} style={{ opacity: r.status === 'active' ? 1 : 0.5 }}>
              <td>{r.text}</td>
              <td className="small muted" style={{ width: 110 }}>{when(r.created_at)}</td>
              <td style={{ width: 80 }}>
                <form action={toggleRule}><input type="hidden" name="id" value={r.id} /><button className="link small" type="submit">{r.status === 'active' ? '停用' : '启用'}</button></form>
              </td>
            </tr>
          ))}
          {!rules.length && <tr><td className="muted">还没有规则。</td></tr>}
        </tbody>
      </table>

      <h2>提示词原文</h2>
      <details><summary>裁判的评分提示词</summary><pre className="prompt">{judgeSystem()}</pre></details>
      <details><summary>出题模型的提示词（轮流：{settings.generators.join('、')}）</summary><pre className="prompt">{generatorSystem()}</pre></details>
      <details><summary>反思模型（改提示词）的提示词（轮流：{settings.reflectors.join('、')}）</summary><pre className="prompt">{reflectorSystem(invariants)}</pre></details>
      <details><summary>不允许改动的底线句（{invariants.length} 条，删改任何一条的提案直接作废）</summary>
        <pre className="prompt">{invariants.join('\n\n')}</pre>
      </details>
    </>
  );
}
