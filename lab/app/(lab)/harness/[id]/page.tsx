import Link from 'next/link';
import { notFound } from 'next/navigation';
import { getSettings, one, q } from '@/lib/db';
import { comparisonFinding, exportMarkdown, harnessMap, reportMode, isInjectChange, isPromptChange, testLine, type HarnessItem, type HarnessReport } from '@/lib/harness';
import { COMPARISON_REPEATS } from '@/lib/paired-evidence';
import { describeInjection } from '@/lib/harness-change';
import { HARNESS_AREAS } from '@/lib/prompts';
import { LIVE_ID, SCENARIOS, ROUND_SOURCES } from '@/lib/config';
import { parseJsonObject } from '@/lib/models';
import { AppReply } from '../../../app-reply';
import { decideHarnessItem } from '../../../actions';
import { CopyBox } from '../../../copy-box';
import { fmt, when } from '../../../ui';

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
  const manualPrompt = report.trigger === 'manual_prompt';
  const comparisonIds = items[0]?.details?.question_ids ?? [];
  const comparisonQuestions = comparisonIds.length
    ? await q<{ id: string; turns: string[] }>(`select id, turns from questions where id = any($1::text[])`, [comparisonIds])
    : [];
  const diff = (value?: number | null, digits = 1) => value == null ? '—' : `${value > 0 ? '+' : ''}${fmt(value, digits)}`;
  const commonRound = manualPrompt && items.length ? items[0].test_result?.sample_rounds?.find((round) =>
    items.every((item) => item.test_result?.sample_rounds?.includes(round))) : undefined;
  const comparison = commonRound
    ? await q<{ contestant_id: string; final_text: string; turns: string[] }>(
      `select a.contestant_id, a.final_text, q.turns from answers a join rounds r on r.id = a.round_id
       join questions q on q.id = r.question_id where a.round_id = $1 and a.contestant_id = any($2::text[])
       and a.error is null and a.final_text is not null`,
      [commonRound, [LIVE_ID, ...items.flatMap((item) => item.contestant_id ? [item.contestant_id] : [])]],
    ) : [];
  const displayOrder = [{ id: LIVE_ID, title: '基线' }, ...items.map((item) => ({ id: item.contestant_id, title: item.title }))];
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
      <h1>{manualPrompt ? '提示词实验' : 'Harness 改进报告'}</h1>
      <p className="small muted">
        {when(report.created_at)} · {manualPrompt ? '手动实验' : `分析最近 ${report.window_rounds} 轮`} ·
        报告证据 {ROUND_SOURCES[reportMode(report)]} · 分析师 {findings.filter((f) => f.count).map((f) => f.model).join('、') || '—'} · 汇总 {report.synthesizer ?? '—'} · 提示词基线 {harnessMap.source_commit.slice(0, 8)}
      </p>
      {report.status === 'failed' && <div className="notice">报告失败：{report.error}</div>}
      {report.status !== 'ready' && report.status !== 'failed' && <div className="notice">{report.status === 'analyzing' ? '分析师正在写方案' : '分析完成，下一次运行时汇总'}，刷新页面看结果。</div>}
      {(report.synth_errors ?? []).length > 0 && (
        <div className="notice small">
          汇总失败过 {report.synth_errors!.length} 次：{report.synth_errors!.map((e) => `${e.model}（${e.error}）`).join('；')}。
          {report.status === 'synthesizing' && '下一次运行（5 分钟内）换一个模型再试；再失败就直接列出分析师的方案。'}
        </div>
      )}

      {report.evidence?.review && <section className="card matrix-example">
        <h2>报告评审</h2>
        <div className="small muted">{report.evidence.review.model} · {report.evidence.review.status === 'reviewed' ? '已取得评审回执' : '待复核'}</div>
        <p>{report.evidence.review.summary}</p>
      </section>}

      {report.summary && (
        <div className="card" style={{ fontSize: 15, lineHeight: 1.7 }}>{report.summary}</div>
      )}

      {comparisonIds.length > 0 && (
        <section className="card" aria-labelledby="variants-by-question">
          <h2 id="variants-by-question">逐种问法的证据与改进方向</h2>
          <p className="small muted">同轮由 DeepSeek Flash 作答，至少两位评委都完成两份回答的盲评才算一组（按 5 家白名单顺位挑前两位跨家族主裁判：首选 GPT-6.3 Astra 与 Gemini 4 Argon，按需顺延 Qwen 4 Max / HY4；历史记录只读兼容）。质量按整段对话评，准确性按 1–4 分计，耗时单列。每种问法目标 {COMPARISON_REPEATS} 组，重复作答用于观察波动。</p>
          {comparisonIds.map((questionId, index) => {
            const question = comparisonQuestions.find((row) => row.id === questionId);
            const round = items[0].test_result?.by_question?.[questionId]?.sample_round;
            return <div className="experiment-variant" key={questionId}>
              <div className="workbench-section-heading">
                <strong><Link href={`/questions/${questionId}`}>问法 {index + 1}</Link></strong>
                {round && <Link href={`/rounds/${round}?reveal=1`}>原答、裁判分与改写</Link>}
              </div>
              <p className="small">{question?.turns.join(' → ') ?? questionId}</p>
              <div className="grid">
                {items.map((item) => {
                  const row = item.test_result?.by_question?.[questionId];
                  const hasTrigger = isInjectChange(item.change);
                  return <div key={item.id} className="small">
                    <b>{item.title}</b> · 配对 {row?.n ?? 0} / {COMPARISON_REPEATS}（尝试 {row?.attempts ?? 0}）
                    {' · '}质量 {diff(row?.delta)} · 准确性 {diff(row?.accuracy_delta, 2)}
                    {' · '}结构 {diff(row?.format_delta, 2)} · 全段耗时 {diff(row?.latency_delta == null ? null : row.latency_delta / 1000)} 秒
                    {hasTrigger && row && row.n > 0 && ` · 命中 ${row.triggered} / ${row.n} · 注入 ${row.injected} / ${row.n}`}
                    {row?.judge_splits ? ` · 裁判胜负意见相反 ${row.judge_splits} 轮` : ''}
                    {row && (row.red_lines > 0 || row.base_red_lines > 0) && ` · 红线失败 ${row.base_red_lines} → ${row.red_lines}`}
                    <div className="muted">{comparisonFinding(row, item.change)}</div>
                  </div>;
                })}
              </div>
            </div>;
          })}
        </section>
      )}

      {manualPrompt && comparison.length > 0 && (
        <section className="card" aria-labelledby="comparison-title">
          <div className="workbench-section-heading">
            <h2 id="comparison-title">同一轮原答对照</h2>
            <Link href={`/rounds/${commonRound}?reveal=1`}>查看完整问答和裁判</Link>
          </div>
          <p className="small">{comparison[0].turns.join(' → ')}</p>
          <div className="experiment-variants">
            {displayOrder.map(({ id: contestantId, title }) => {
              const answer = comparison.find((row) => row.contestant_id === contestantId);
              if (!answer) return null;
              return <div className="experiment-variant" key={contestantId}><strong>{title}</strong><AppReply text={answer.final_text} /></div>;
            })}
          </div>
        </section>
      )}

      {report.status === 'ready' && (
        <>
          <h2>导出给 Codex / Claude Code</h2>
          <p className="small muted">
            逐条决定后，把下面的全文复制给 Codex 或 Claude Code。导出只含“采纳”的条目，附证据包和实现说明；“不采纳”的会列成“不要做”。
            也可以打开 <a href={`/api/harness/${id}`} target="_blank" rel="noreferrer">Markdown 原文</a>（<a href={`/api/harness/${id}?download=1`}>下载</a>），另可<a href={`/api/harness/${id}?format=json&download=1`}>下载结构化 JSON</a>。
            或 <a href={`/api/harness/${id}?all=1`} target="_blank" rel="noreferrer">导出全部未拒绝的条目</a>。
          </p>
          {exported ? <CopyBox text={exported} /> : <p className="muted small">还没有采纳任何一条。</p>}
        </>
      )}

      {items.length > 0 && <h2>建议（{items.length} 条，采纳 {adopted}）</h2>}
      <div className="grid" style={{ gap: 14 }}>
        {items.map((item) => {
          const independentReview = report.evidence?.review?.items.find((entry) => entry.id === item.id);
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
              {item.details?.scope && <div className="small"><span className="muted">影响面　</span>{item.details.scope}</div>}
              {item.evidence && <div className="small"><span className="muted">证据　</span>{item.evidence}</div>}
              {item.details?.metric?.name && (
                <div className="small"><span className="muted">验收　</span>{item.details.metric.name}：现在 <b>{String(item.details.metric.now ?? '—')}</b> → 目标 <b>{String(item.details.metric.target ?? '—')}</b>
                  {item.details.metric.rounds ? <span className="muted">（至少 {String(item.details.metric.rounds)} 轮配对后判断）</span> : null}</div>
              )}
              {(item.details?.examples ?? []).length > 0 && (
                <details>
                  <summary className="small">实例 {item.details!.examples!.filter((e) => e.found).length} 个{item.details!.examples!.some((e) => !e.found) ? <span className="tag bad" style={{ marginLeft: 6 }}>有编号查无此轮</span> : null}</summary>
                  <div className="grid" style={{ gap: 8, marginTop: 6 }}>
                    {item.details!.examples!.map((e) => !e.found ? (
                      <div key={e.round} className="small"><span className="tag bad">查无此轮</span> {e.round}：分析师写的编号不在数据里，这条证据不可靠。</div>
                    ) : (
                      <div key={e.round} className="small" style={{ borderLeft: '3px solid var(--line)', paddingLeft: 8 }}>
                        <div><Link href={`/rounds/${e.round}`}>{e.round}</Link>　{SCENARIOS[e.scenario ?? ''] ?? e.scenario}/{e.locale}{e.note ? `　${e.note}` : ''}</div>
                        <div><span className="muted">游客　</span>{(e.turns ?? []).join(' → ')}</div>
                        {e.live && <div><span className="muted">现役 {e.live.composite === null ? '—' : Math.round(e.live.composite)} 分{e.live.failed.length ? `（没过：${e.live.failed.join('、')}）` : ''}　</span><span style={{ whiteSpace: 'pre-wrap' }}>{e.live.text}</span></div>}
                        {e.best && <div><span className="muted">同题最高 {e.best.label} {Math.round(e.best.composite)} 分　</span><span style={{ whiteSpace: 'pre-wrap' }}>{e.best.text}</span></div>}
                        {(e.judges ?? []).length > 0 && <div><span className="muted">评审　</span>{e.judges!.map((j) => `${j.model}：${j.reason}${j.fact ? `（事实存疑：${j.fact}）` : ''}`).join('；')}</div>}
                      </div>
                    ))}
                  </div>
                </details>
              )}
              {item.details?.skill && (
                <dl className="skill-draft small">
                  <dt>触发条件</dt><dd>{item.details.skill.trigger}</dd>
                  <dt>输入与事实来源</dt><dd>{item.details.skill.inputs}</dd>
                  <dt>处理过程</dt><dd>{item.details.skill.procedure}</dd>
                  <dt>输出</dt><dd>{item.details.skill.output}</dd>
                  <dt>适用边界</dt><dd>{item.details.skill.boundary}</dd>
                </dl>
              )}
              {item.change && item.change.kind !== 'skill' && (
                isPromptChange(item.change) ? (
                  <div className="grid" style={{ gap: 4 }}>
                    <div className="small muted">改动：{item.change.kind === 'prompt_replace' ? '替换' : '追加到'}提示词块 <code>{item.change.block}</code>{block && !block.in_lab_zh && !block.in_lab_en ? `（这个块只在“${block.when}”时出现）` : ''}</div>
                    <pre className="prompt">{item.change.new_text}</pre>
                    {block && (
                      <details><summary>{item.change.kind === 'prompt_replace' ? '现在的文字（改前）' : '追加位置之前的现有文字'}</summary><pre className="prompt">{block.text}</pre></details>
                    )}
                  </div>
                ) : isInjectChange(item.change) ? (
                  <div className="grid" style={{ gap: 4 }}>
                    <div className="small muted">注入：{describeInjection(item.change, SCENARIOS)}</div>
                    {item.change.new_text && <pre className="prompt">{item.change.new_text}</pre>}
                  </div>
                ) : (
                  <div><span className="muted small">改动（{item.change.kind}）　</span>{item.change.detail}</div>
                )
              )}
              <div className="small"><span className="muted">目标文件　</span>{(item.target ?? []).map((t) => <code key={t} style={{ marginRight: 8 }}>{t}</code>)}</div>
              {(item.details?.steps ?? []).length > 0 && (
                <div className="small"><span className="muted">实施步骤</span>
                  <ol style={{ margin: '4px 0 0', paddingLeft: 22 }}>{item.details!.steps!.map((st, k) => <li key={k}>{st.replace(/^第\s*\d+\s*步[：:]\s*/, '')}</li>)}</ol>
                </div>
              )}
              {item.expected && <div className="small"><span className="muted">预期　</span>{item.expected}</div>}
              {independentReview && <div className="notice small">
                <strong>{({ supported: '证据支持', needs_evidence: '需补证据', contradicted: '证据矛盾' })[independentReview.verdict]}</strong>
                <div>{independentReview.finding}</div><div>评委建议复验　{independentReview.nextTest}</div>
              </div>}
              {item.risk && <div className="small"><span className="muted">风险　</span>{item.risk}</div>}
              {item.test && <div className="small"><span className="muted">验证　</span>{item.test}</div>}
              <div className="small">
                <span className="muted">工作台实测　</span>{testLine(item, settings.harnessTestRounds)}
                {item.test_result?.sample_rounds?.map((round, index) => (
                  <span key={round}>　<Link href={`/rounds/${round}?reveal=1`}>实测原答 {index + 1}</Link></span>
                ))}
              </div>
              {item.details?.question_id && (
                <div className="small">
                  <Link href={`/questions/${item.details.question_id}`}>查看指定题目</Link>
                  {' · '}同题复测可以看改动方向，泛化效果用题库多题验证。
                </div>
              )}
              {item.test_result?.distinct_questions !== undefined && (
                <div className="small muted">
                  {item.test_result.distinct_questions} 道独立题 · 胜 {item.test_result.wins} / 负 {item.test_result.losses} 轮
                  {' · '}准确靠谱 {item.test_result.accuracy_delta == null ? '—' : item.test_result.accuracy_delta.toFixed(2)}
                  {' · '}排版结构 {item.test_result.format_delta == null ? '—' : item.test_result.format_delta.toFixed(2)}
                </div>
              )}
              <form action={decideHarnessItem} className="grid" style={{ gap: 6, borderTop: '1px solid var(--line)', paddingTop: 8 }}>
                <input type="hidden" name="id" value={item.id} />
                <div className="actions">
                  {DECISIONS.map(([value, label]) => (
                    <label key={value} className="pick"><input type="radio" name="decision" value={value} defaultChecked={item.decision === value} />{label}</label>
                  ))}
                </div>
                <textarea name="note" placeholder="备注（可选）：为什么、怎么改更好，会一起导出给 Codex / Claude Code" defaultValue={item.note ?? ''} style={{ minHeight: 50 }} />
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
