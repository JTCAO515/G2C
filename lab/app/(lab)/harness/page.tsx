import Link from 'next/link';
import { getSettings, one, q } from '@/lib/db';
import { harnessMap, type PairedResult } from '@/lib/harness';
import { harnessNow, queuePromptTrial } from '../../actions';
import { fmt, when } from '../../ui';

const STATUS: Record<string, [string, string]> = {
  analyzing: ['分析中', 'warn'],
  synthesizing: ['等待汇总', 'warn'],
  ready: ['已完成', 'good'],
  failed: ['失败', 'bad'],
};

export default async function HarnessPage({ searchParams }: { searchParams: Promise<{ prompt_error?: string }> }) {
  const [settings, reports, tests, rounds, requested, lastMark, params] = await Promise.all([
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
    one<{ round_mark: number }>(`select round_mark from harness_reports where status <> 'failed' and trigger <> 'manual_prompt' order by created_at desc limit 1`),
    searchParams,
  ]);
  const sinceLast = (rounds?.value ?? 0) - (lastMark?.round_mark ?? 0);

  return (
    <>
      <h1>Harness 诊断</h1>
      <p className="small muted">
        每 {settings.harnessEvery} 轮基于最近 {settings.harnessWindow} 轮数据生成一份报告：{settings.analystsPerReport} 家模型独立分析，另一家汇总。
        覆盖提示词、工具调用、回答结构、流程、路由、记忆与安全。提示词实测目标为 {settings.harnessTestRounds} 轮同裁判配对。
        采纳的条目导出给 Claude 实施，工作台不改产品代码。
      </p>
      <div className="actions" style={{ marginBottom: 12 }}>
        <form action={harnessNow}><button className="primary" type="submit">立即生成报告</button></form>
        <span className="small muted">
          距上一份 {sinceLast} / {settings.harnessEvery} 轮。{requested ? '已排队，5 分钟内开始。' : ''}生成约需 3–10 分钟。提示词基线 {harnessMap.source_commit.slice(0, 8)}。
        </span>
      </div>

      <section className="card workbench-prompt" id="prompt-trial" aria-labelledby="prompt-trial-title">
        <h2 id="prompt-trial-title">试一条提示词</h2>
        <p className="small muted">改一个提示词块，和当前 Lio 用同一模型、同一题、同一批裁判比较。</p>
        {params.prompt_error && <div className="notice" role="alert">{params.prompt_error}</div>}
        <form action={queuePromptTrial} className="grid">
          <label className="field">实验名称<input name="title" type="text" maxLength={120} required /></label>
          <div className="row">
            <label className="field">提示词块
              <select name="block" required>
                {harnessMap.prompt_blocks.filter((b) => b.in_lab_zh || b.in_lab_en).map((b) => (
                  <option value={b.name} key={b.name}>{b.name}{b.invariant ? '（仅追加）' : ''}</option>
                ))}
              </select>
            </label>
            <label className="field">改动方式
              <select name="kind"><option value="prompt_append">追加</option><option value="prompt_replace">整块替换</option></select>
            </label>
          </div>
          <label className="field">提示词文字<textarea name="new_text" maxLength={4000} required /></label>
          <div><button type="submit" className="primary">加入配对实验</button></div>
        </form>
      </section>

      {tests.length > 0 && (
        <>
          <h2>提示词实测</h2>
          <table>
            <thead><tr><th>建议</th><th>状态</th><th className="num">配对轮数</th><th className="num">较现役</th><th className="num">评审差</th></tr></thead>
            <tbody>
              {tests.map((t) => (
                <tr key={t.id}>
                  <td><Link href={`/harness/${t.report_id}#${t.id}`}>{t.title}</Link></td>
                  <td>{t.test_status === 'running' ? <span className="tag warn">实测中</span> : <span className="tag">排队</span>}</td>
                  <td className="num">{t.test_result && !t.test_result.sample_rounds ? '待重算' : `${t.test_result?.n ?? 0} / ${settings.harnessTestRounds}`}</td>
                  <td className="num">{t.test_result?.sample_rounds && t.test_result.delta !== null ? `${t.test_result.delta >= 0 ? '+' : ''}${fmt(t.test_result.delta, 1)}` : '—'}</td>
                  <td className="num">{t.test_result?.sample_rounds && t.test_result.jury_delta !== null ? `${t.test_result.jury_delta >= 0 ? '+' : ''}${fmt(t.test_result.jury_delta, 1)}` : '—'}</td>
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
              <td className="small muted">{when(r.created_at)}<div>{r.trigger === 'manual_prompt' ? '提示词实验' : `${r.trigger === 'manual' ? '手动报告' : '自动报告'} · ${r.window_rounds} 轮`}</div></td>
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
          {!reports.length && <tr><td colSpan={6} className="muted">暂无报告。满 {settings.harnessEvery} 轮自动生成，或手动生成（至少 10 轮）。</td></tr>}
        </tbody>
      </table>
    </>
  );
}
