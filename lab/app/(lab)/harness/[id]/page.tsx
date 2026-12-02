import Link from 'next/link';
import { notFound } from 'next/navigation';
import { getSettings, one, q } from '@/lib/db';
import { exportMarkdown, harnessMap, isPromptChange, testLine, type HarnessItem, type HarnessReport } from '@/lib/harness';
import { HARNESS_AREAS } from '@/lib/prompts';
import { parseJsonObject } from '@/lib/models';
import { decideHarnessItem } from '../../../actions';
import { CopyBox } from '../../../copy-box';
import { when } from '../../../ui';

const DECISIONS: [string, string, string][] = [['adopt', '采纳', 'good'], ['later', '待定', 'warn'], ['reject', '不采纳', 'bad'], ['pending', '未决定', '']];

export default async function HarnessReportPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const [report, settings, items, exportText] = await Promise.all([
    one<HarnessReport>(`select * from harness_reports where id = $1`, [id]),
    getSettings(),
    q<HarnessItem>(`select * from harness_items where report_id = $1 order by idx`, [id]),
    exportMarkdown(id),
  ]);
  if (!report) notFound();
  const adopted = items.filter((i) => i.decision === 'adopt').length;
  const exported = adopted ? exportText : null;
  const findings = (report.drafts ?? []).map((d) => {
    if (d.error) return { model: d.model, text: `失败：${d.error}`, count: 0 };
    try {
      const parsed = parseJsonObject<{ findings?: string; proposals?: unknown[] }>(d.text);
      return { model: d.model, text: parsed.findings ?? '', count: parsed.proposals?.length ?? 0 };
    } catch {
      return { model: d.model, text: '（无法解析）', count: 0 };
    }
  });

  return (
    <>
      <p className="small"><Link href="/harness">← Harness 诊断</Link></p>
      <h1>Harness 报告 {report.id}</h1>
      <p className="small muted">
        {when(report.created_at)} · {report.trigger === 'manual' ? '手动' : '自动'}生成 · 最近 {report.window_rounds} 轮 ·
        分析师 {findings.filter((f) => f.count).map((f) => f.model).join('、') || '—'} · 汇总 {report.synthesizer ?? '—'} · 提示词基线 {harnessMap.source_commit.slice(0, 8)}
      </p>
      {report.status === 'failed' && <div className="notice">报告失败：{report.error}</div>}
      {report.status !== 'ready' && report.status !== 'failed' && <div className="notice">{report.status === 'analyzing' ? '分析师正在写方案' : '分析完成，下一次运行时汇总'}，刷新页面看结果。</div>}
      {(report.synth_errors ?? []).length > 0 && (
        <div className="notice small">
          汇总失败过 {report.synth_errors!.length} 次：{report.synth_errors!.map((e) => `${e.model}（${e.error}）`).join('；')}。
          {report.status === 'synthesizing' && '下一次运行（5 分钟内）换一个模型再试；再失败就直接列出分析师的方案。'}
        </div>
      )}

      {report.summary && (
        <div className="card" style={{ fontSize: 15, lineHeight: 1.7 }}>{report.summary}</div>
      )}

      {report.status === 'ready' && (
        <>
          <h2>导出给 Claude</h2>
          <p className="small muted">
            逐条决定后，把下面的全文复制发给 Claude。导出只含“采纳”的条目，附证据包和实现说明；“不采纳”的会列成“不要做”。
            也可以打开 <a href={`/api/harness/${id}`} target="_blank" rel="noreferrer">Markdown 原文</a>（<a href={`/api/harness/${id}?download=1`}>下载</a>），
            或 <a href={`/api/harness/${id}?all=1`} target="_blank" rel="noreferrer">导出全部未拒绝的条目</a>。
          </p>
          {exported ? <CopyBox text={exported} /> : <p className="muted small">还没有采纳任何一条。</p>}
        </>
      )}

      {items.length > 0 && <h2>建议（{items.length} 条，采纳 {adopted}）</h2>}
      <div className="grid" style={{ gap: 14 }}>
        {items.map((item) => {
          const decision = DECISIONS.find((d) => d[0] === item.decision);
          const block = item.change?.block ? harnessMap.prompt_blocks.find((b) => b.name === item.change?.block) : undefined;
          return (
            <div className="card grid" key={item.id} id={item.id} style={{ gap: 8 }}>
              <div className="actions">
                <strong style={{ fontSize: 16 }}>{item.idx}. {item.title}</strong>
                <span className={`tag ${item.priority === 'P0' ? 'bad' : item.priority === 'P1' ? 'warn' : ''}`}>{item.priority}</span>
                <span className="tag">{HARNESS_AREAS[item.area] ?? item.area}</span>
                {decision && <span className={`tag ${decision[2]}`}>{decision[1]}</span>}
                {item.confidence !== null && <span className="small muted">把握 {Math.round(item.confidence * 100)}%</span>}
                <span className="small muted">提出：{(item.supported_by ?? []).join('、') || '—'}</span>
              </div>
              {item.problem && <div><span className="muted small">问题　</span>{item.problem}</div>}
              {item.evidence && <div className="small"><span className="muted">证据　</span>{item.evidence}</div>}
              {item.change && (
                isPromptChange(item.change) ? (
                  <div className="grid" style={{ gap: 4 }}>
                    <div className="small muted">改动：{item.change.kind === 'prompt_replace' ? '替换' : '追加到'}提示词块 <code>{item.change.block}</code>{block && !block.in_lab_zh && !block.in_lab_en ? `（这个块只在“${block.when}”时出现）` : ''}</div>
                    <pre className="prompt">{item.change.new_text}</pre>
                    {block && item.change.kind === 'prompt_replace' && (
                      <details><summary>现在的文字</summary><pre className="prompt">{block.text}</pre></details>
                    )}
                  </div>
                ) : (
                  <div><span className="muted small">改动（{item.change.kind}）　</span>{item.change.detail}</div>
                )
              )}
              <div className="small"><span className="muted">目标文件　</span>{(item.target ?? []).map((t) => <code key={t} style={{ marginRight: 8 }}>{t}</code>)}</div>
              {item.expected && <div className="small"><span className="muted">预期　</span>{item.expected}</div>}
              {item.risk && <div className="small"><span className="muted">风险　</span>{item.risk}</div>}
              {item.test && <div className="small"><span className="muted">验证　</span>{item.test}</div>}
              <div className="small">
                <span className="muted">工作台实测　</span>{testLine(item, settings.harnessTestRounds)}
                {item.contestant_id && <>　<Link href="/contestants">看选手</Link></>}
              </div>
              <form action={decideHarnessItem} className="grid" style={{ gap: 6, borderTop: '1px solid var(--line)', paddingTop: 8 }}>
                <input type="hidden" name="id" value={item.id} />
                <div className="actions">
                  {DECISIONS.map(([value, label]) => (
                    <label key={value} className="pick"><input type="radio" name="decision" value={value} defaultChecked={item.decision === value} />{label}</label>
                  ))}
                </div>
                <textarea name="note" placeholder="备注（可选）：为什么、怎么改更好，会一起导出给 Claude" defaultValue={item.note ?? ''} style={{ minHeight: 50 }} />
                <div><button type="submit">保存决定</button></div>
              </form>
            </div>
          );
        })}
      </div>

      {findings.length > 0 && (
        <>
          <h2>分析师的发现</h2>
          <div className="grid" style={{ gap: 8 }}>
            {findings.map((f) => (
              <div className="card small" key={f.model}><strong>{f.model}</strong>（{f.count} 条方案）　{f.text}</div>
            ))}
          </div>
          <details style={{ marginTop: 8 }}>
            <summary>分析师草稿原文</summary>
            {(report.drafts ?? []).map((d) => <pre className="prompt" key={d.model}>{`${d.model}\n\n${d.error ?? d.text}`}</pre>)}
          </details>
        </>
      )}

      {report.evidence_md && (
        <>
          <h2>证据包</h2>
          <details><summary>展开（分析师读到的就是这份）</summary><pre className="prompt" style={{ maxHeight: 900 }}>{report.evidence_md}</pre></details>
        </>
      )}
    </>
  );
}
