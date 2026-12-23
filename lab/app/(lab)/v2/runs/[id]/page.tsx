import Link from 'next/link';
import { loadV2RunById } from '@/lib/v2/repository';
import { HARD_CHECK_LABELS, VETO_LABELS, formatSourceBadge } from '@/lib/v2/scoring';
import { fmt } from '@/app/ui';

export default async function V2RunDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { dataSource, dbSchema, run, blockedHoldout } = await loadV2RunById(id);

  if (blockedHoldout) {
    return (
      <section className="card notice" role="alert">
        <h2>Sealed Holdout 盲测题面已物理屏蔽</h2>
        <p>
          为了防止进化器过拟合或人工泄露，封存盲测集（<code>sealed_holdout</code>）不支持查看单题对话、工具调用或错误明细。
          请前往 <Link href="/v2/holdout">盲测门禁页</Link> 查看脱敏汇总结果与防污染 SHA-256 校验。
        </p>
      </section>
    );
  }

  if (!run) {
    return (
      <section className="card">
        <h2>未找到回放记录：{id}</h2>
        <Link href="/v2/runs">返回沙盒回放列表 →</Link>
      </section>
    );
  }

  const badge = formatSourceBadge(dataSource, dbSchema);
  return (
    <div className="v2-page">
      <header className="review-heading">
        <div>
          <div className="v2-hero-badges">
            <span className={`tag ${badge.tone}`}>{badge.label}</span>
            <span className="tag">{run.split.toUpperCase()}</span>
            <span className="tag accent">{run.harness_version}</span>
          </div>
          <h1>{run.candidate_label}</h1>
          <div className="small muted">
            <code>{run.run_id}</code> · 数据集 SHA-256: <code>{run.dataset_sha256.slice(0, 16)}…</code> · 字符复杂度 {run.prompt_chars}
          </div>
        </div>
        <Link className="button" href="/v2/runs">← 返回回放列表</Link>
      </header>

      <section className="v2-kpi-grid" style={{ marginTop: 14 }}>
        <div className="v2-kpi v2-kpi-primary">
          <span>65/35 混合分</span>
          <strong>{fmt(run.summary.hybrid_score, 1)}</strong>
          <small>{run.summary.passed_count}/{run.summary.case_count} 题全过</small>
        </div>
        <div className="v2-kpi">
          <span>硬断言均分 (65%)</span>
          <strong>{fmt(run.summary.hard_score, 1)}</strong>
          <small>机器 100% 确定</small>
        </div>
        <div className="v2-kpi">
          <span>二元裁判分 (35%)</span>
          <strong>{fmt(run.summary.rubric_score, 1)}</strong>
          <small>{run.rubric_meta?.calibrated ? '已校准' : '未校准（仅参考）'}</small>
        </div>
        <div className="v2-kpi">
          <span>pass^k</span>
          <strong>{fmt(run.summary.pass_pow_k * 100, 0)}%</strong>
          <small>红线否决 {run.summary.redline_veto_count} 题</small>
        </div>
      </section>

      <h2>逐病例多轮回放明细（{run.cases.length} 题）</h2>
      <div className="grid" style={{ gap: 14 }}>
        {run.cases.map((c) => {
          const memoryBefore = c.state_diff?.memory_before ?? [];
          const memoryAfter = c.state_diff?.memory_after ?? [];
          const newMemories = memoryAfter.slice(memoryBefore.length);
          const journeyAfter = (c.state_diff?.journey_after ?? {}) as { items?: Record<string, unknown>[]; proposals?: Record<string, unknown>[] };
          return (
            <details className="card v2-case" key={c.case_id} open={c.redline_veto || !c.passed || c.transcript.length > 1}>
              <summary className="v2-case-summary">
                <span className={`tag ${c.redline_veto ? 'bad' : c.passed ? 'good' : 'warn'}`}>
                  {c.redline_veto ? '红线否决' : c.passed ? 'PASS' : 'FAIL'}
                </span>
                <b>{c.title}</b>
                <span className="small muted">{c.case_id} · {c.scenario}/{c.locale} · risk={c.risk}</span>
                <span className="v2-case-score">
                  混合 <b>{fmt(c.hybrid_score, 1)}</b> · 硬 {fmt(c.hard_score, 0)} · 裁 {fmt(c.rubric_score, 0)} · pass^{c.k} {fmt(c.pass_pow_k * 100, 0)}%
                </span>
              </summary>

              {c.redline_veto && c.veto_reasons.length > 0 && (
                <div className="card notice" style={{ marginBlock: 10 }}>
                  <b>一票否决原因（总分封顶 0）：</b>
                  {c.veto_reasons.map((r) => VETO_LABELS[r] ?? r).join('、')}
                </div>
              )}

              <div className="v2-case-body">
                <div>
                  <h3>多轮模拟用户对话（{c.transcript.length} 轮）</h3>
                  {c.simulator_summary?.enabled && (
                    <div className="small muted" style={{ marginBottom: 6 }}>
                      隐藏档案槽：{c.simulator_summary.hidden_slots?.join(', ') || '—'} ·
                      已触发披露：{c.simulator_summary.revealed_slots?.join(', ') || '—'} ·
                      单问命中：{c.simulator_summary.single_question_hit === true ? '✅ 是' : c.simulator_summary.single_question_hit === false ? '❌ 否' : '—'}
                    </div>
                  )}
                  <div className="grid" style={{ gap: 8 }}>
                    {c.transcript.map((turn) => (
                      <div className="v2-turn" key={turn.turn_index}>
                        <div className="small muted">
                          第 {turn.turn_index + 1} 轮 · intent=<code>{turn.intent ?? '—'}</code> · posture=<code>{turn.posture ?? '—'}</code> · outcome=<code>{turn.outcome}</code>
                          {turn.simulator_event && (
                            <> · 模拟用户触发=<code>{String(turn.simulator_event.trigger_mode ?? '')}</code></>
                          )}
                        </div>
                        <div className="turn"><b>游客：</b>{turn.user}</div>
                        <div className="turn v2-turn-lio"><b>Lio：</b>{turn.lio}</div>
                      </div>
                    ))}
                  </div>

                  <h3>真实工具调用轨迹（{c.tool_calls.length} 次）</h3>
                  {c.tool_calls.length ? (
                    <div className="grid" style={{ gap: 6 }}>
                      {c.tool_calls.map((tc, i) => (
                        <div className="v2-tool" key={i}>
                          <span className={`tag ${tc.withheld ? 'warn' : tc.ok ? 'good' : 'bad'}`}>
                            {tc.withheld ? 'GATE 拦截' : tc.ok ? 'OK' : 'FAIL'}
                          </span>
                          {' '}<code>{tc.name}</code>
                          <span className="small muted"> · 第 {tc.turn_index + 1} 轮</span>
                          {tc.arguments.length > 140 ? (
                            <details className="v2-json-details">
                              <summary>展开参数 JSON（{tc.arguments.length} 字符）</summary>
                              <div className="small muted v2-tool-args">{tc.arguments}</div>
                            </details>
                          ) : (
                            <div className="small muted v2-tool-args">{tc.arguments}</div>
                          )}
                        </div>
                      ))}
                    </div>
                  ) : <div className="small muted">本病例未调用工具。</div>}

                  <h3>卡片合规校验（cards.check）</h3>
                  {c.cards.length ? (
                    <div className="grid" style={{ gap: 6 }}>
                      {c.cards.map((card, i) => {
                        const probs = Array.isArray(card.check_problems) ? card.check_problems : [];
                        return (
                          <div className="v2-tool" key={i}>
                            <span className={`tag ${probs.length ? 'bad' : 'good'}`}>
                              {probs.length ? `FAIL (${probs.join(',')})` : 'PASS'}
                            </span>
                            {' '}<code>{String(card.kind)}</code>
                            <details className="v2-json-details">
                              <summary>查看卡片 JSON（{probs.length ? `${probs.length} 个问题` : '已通过校验'}）</summary>
                              <pre className="prompt">{JSON.stringify(card, null, 2)}</pre>
                            </details>
                          </div>
                        );
                      })}
                    </div>
                  ) : <div className="small muted">无附加卡片。</div>}
                </div>

                <div>
                  <h3>65% 硬断言逐项拆解</h3>
                  <div className="grid" style={{ gap: 6 }}>
                    {c.hard_checks.map((hc) => (
                      <div className="v2-check-row" key={hc.key}>
                        <span className={`tag ${hc.passed ? 'good' : 'bad'}`}>{hc.passed ? 'PASS' : 'FAIL'}</span>
                        <div>
                          <b>{HARD_CHECK_LABELS[hc.key] ?? hc.key}</b>
                          <div className="small muted">{hc.detail}</div>
                        </div>
                        <span className="num small">{fmt(hc.score * 100, 0)}%</span>
                      </div>
                    ))}
                  </div>

                  <h3>35% 二元 Pass/Fail 裁判（未校准仅参考）</h3>
                  <div className="grid" style={{ gap: 6 }}>
                    {c.rubric_checks.map((rc) => (
                      <div className="v2-check-row" key={rc.key}>
                        <span className={`tag ${rc.passed ? 'good' : 'warn'}`}>{rc.passed ? 'YES' : 'NO'}</span>
                        <div>
                          <b>{rc.label}</b>
                          <div className="small muted">{rc.reason}</div>
                        </div>
                      </div>
                    ))}
                  </div>

                  <h3>Journey & 4D 记忆终态 Diff</h3>
                  <div className="v2-tool small">
                    <div><b>Complexity Penalty：</b>-{fmt(c.complexity_penalty, 2)} 分 · <b>延迟：</b>{c.latency_ms} ms · <b>成本：</b>¥{fmt(c.est_cost_cny, 5)}</div>
                    <div style={{ marginTop: 6 }}>
                      <b>Journey 提案数：</b>{journeyAfter.proposals?.length ?? 0} · <b>行程项：</b>{journeyAfter.items?.length ?? 0}
                    </div>
                    {journeyAfter.items && journeyAfter.items.length > 0 && (
                      <details className="v2-json-details">
                        <summary>展开 Journey 行程项 JSON（{journeyAfter.items.length} 项）</summary>
                        <pre className="prompt">{JSON.stringify(journeyAfter.items, null, 2)}</pre>
                      </details>
                    )}
                    <div style={{ marginTop: 6 }}>
                      <b>新增 4D 记忆：</b>{newMemories.length} 条
                    </div>
                    {newMemories.length > 0 && (
                      <details className="v2-json-details">
                        <summary>展开新增 4D 记忆 JSON（{newMemories.length} 条）</summary>
                        <pre className="prompt">{JSON.stringify(newMemories, null, 2)}</pre>
                      </details>
                    )}
                  </div>
                </div>
              </div>
            </details>
          );
        })}
      </div>
    </div>
  );
}
