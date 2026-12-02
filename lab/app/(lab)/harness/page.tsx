import Link from 'next/link';
import { getSettings, one, q } from '@/lib/db';
import { harnessMap, type PairedResult } from '@/lib/harness';
import { harnessNow } from '../../actions';
import { fmt, when } from '../../ui';

const STATUS: Record<string, [string, string]> = {
  analyzing: ['分析中', 'warn'],
  synthesizing: ['等待汇总', 'warn'],
  ready: ['已完成', 'good'],
  failed: ['失败', 'bad'],
};

export default async function HarnessPage() {
  const [settings, reports, tests, rounds, requested, lastMark] = await Promise.all([
    getSettings(),
    q<{ id: string; status: string; trigger: string; window_rounds: number; summary: string | null; error: string | null; created_at: string; synthesizer: string | null; items: number; adopted: number; rejected: number; pending: number }>(
    `select r.id, r.status, r.trigger, r.window_rounds, r.summary, r.error, r.created_at, r.synthesizer,
       count(i.id)::int as items, count(i.id) filter (where i.decision = 'adopt')::int as adopted,
       count(i.id) filter (where i.decision = 'reject')::int as rejected,
       count(i.id) filter (where i.decision = 'pending')::int as pending
     from harness_reports r left join harness_items i on i.report_id = r.id group by r.id order by r.created_at desc limit 50`),
    q<{ id: string; report_id: string; title: string; test_status: string; test_result: PairedResult | null; contestant_id: string | null }>(
    `select id, report_id, title, test_status, test_result, contestant_id from harness_items where test_status in ('running', 'queued')
     order by test_status desc, created_at`),
    one<{ value: number }>(`select (value)::int as value from settings where key = 'rounds'`),
    one(`select key from settings where key = 'harness:requested'`),
    one<{ round_mark: number }>(`select round_mark from harness_reports where status <> 'failed' order by created_at desc limit 1`),
  ]);
  const sinceLast = (rounds?.value ?? 0) - (lastMark?.round_mark ?? 0);

  return (
    <>
      <h1>改进建议（Harness 诊断）</h1>
      <div className="card small" style={{ marginBottom: 12 }}>
        <b>这是什么？</b>“Harness”指 AI 本身以外的一切：交代给它的说明书、它能用的工具（查地图、查票价）、回答的格式、先做什么后做什么、什么问题交给哪个 AI。
        这一页像<b>定期体检</b>：每考 {settings.harnessEvery} 轮，把最近的成绩整理好，交给 {settings.analystsPerReport} 家不同的 AI 各自找毛病、提改法，再请另一家 AI 汇总成一份报告。
        每条建议都会写清楚：<b>哪里有问题</b>（附真实的题和回答）、<b>影响多大</b>、<b>具体改哪里</b>、<b>改到什么程度算成功</b>。
        你逐条点“采纳”或“不采纳”，再把导出的全文发给 Claude，由 Claude 去改 App。这里不会自己改 App。
      </div>
      <details className="small muted" style={{ marginBottom: 12 }}><summary>技术细节</summary><p>
        每 {settings.harnessEvery} 轮，工作台把最近 {settings.harnessWindow} 轮的数据整理成证据包（现役和参照的差距、各维度、代码检查、低分题和评审理由、你的抽查意见），
        交给 {settings.analystsPerReport} 位不同厂商的分析模型各自出改进方案，再由另一家的模型汇总成一份报告。方案覆盖提示词、工具调用、回答结构、流程、模型路由、记忆和安全。
        改提示词块的方案会自动拿现役模型实测 {settings.harnessTestRounds} 轮（和现役提示词同台配对比较）。你逐条决定采纳与否，然后把“导出给 Claude”的全文发给 Claude，由 Claude 改 G2C 仓库。工作台不会自己改产品代码。
      </p></details>
      <div className="actions" style={{ marginBottom: 12 }}>
        <form action={harnessNow}><button className="primary" type="submit">马上写一份报告</button></form>
        <span className="small muted">
          距上一份已过 {sinceLast} 轮，满 {settings.harnessEvery} 轮自动生成。{requested ? '已收到你的请求，5 分钟内开始。' : ''}
          报告由每 5 分钟一次的后台任务生成，分析加汇总通常 3–10 分钟，期间照常跑题。提示词基线：仓库 {harnessMap.source_commit.slice(0, 8)}。
        </span>
      </div>

      {tests.length > 0 && (
        <>
          <h2>说明书改动的试考</h2>
          <table>
            <thead><tr><th>建议</th><th>状态</th><th className="num">配对轮数</th><th className="num">较现役</th><th className="num">评审差</th></tr></thead>
            <tbody>
              {tests.map((t) => (
                <tr key={t.id}>
                  <td><Link href={`/harness/${t.report_id}#${t.id}`}>{t.title}</Link></td>
                  <td>{t.test_status === 'running' ? <span className="tag warn">实测中</span> : <span className="tag">排队</span>}</td>
                  <td className="num">{t.test_result?.n ?? 0} / {settings.harnessTestRounds}</td>
                  <td className="num">{t.test_result?.n ? `${(t.test_result.delta ?? 0) >= 0 ? '+' : ''}${fmt(t.test_result.delta, 1)}` : '—'}</td>
                  <td className="num">{t.test_result?.n ? `${(t.test_result.jury_delta ?? 0) >= 0 ? '+' : ''}${fmt(t.test_result.jury_delta, 1)}` : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      <h2>历次报告</h2>
      <table>
        <thead><tr><th>时间</th><th>状态</th><th>摘要</th><th className="num">建议</th><th className="num">采纳</th><th className="num">未决定</th></tr></thead>
        <tbody>
          {reports.map((r) => (
            <tr key={r.id}>
              <td className="small muted">{when(r.created_at)}<div>{r.trigger === 'manual' ? '手动' : '自动'} · {r.window_rounds} 轮</div></td>
              <td><span className={`tag ${STATUS[r.status]?.[1] ?? ''}`}>{STATUS[r.status]?.[0] ?? r.status}</span></td>
              <td className="small">
                <Link href={`/harness/${r.id}`}>{r.id}</Link>
                {r.status === 'failed' ? <span className="muted">{r.error}</span> : <span className="muted">{(r.summary ?? '').slice(0, 120)}</span>}
              </td>
              <td className="num">{r.items}</td>
              <td className="num">{r.adopted}</td>
              <td className="num">{r.pending}</td>
            </tr>
          ))}
          {!reports.length && <tr><td colSpan={6} className="muted">还没有报告。考满 20 轮后会自动写；也可以点“马上写一份报告”（至少要考过 10 轮）。</td></tr>}
        </tbody>
      </table>
    </>
  );
}
