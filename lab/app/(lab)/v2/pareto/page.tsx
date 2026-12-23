import Link from 'next/link';
import { loadV2Overview } from '@/lib/v2/repository';
import { GATE_STATUS_LABELS, formatSourceBadge } from '@/lib/v2/scoring';
import { fmt } from '@/app/ui';

const GUARDRAIL_LABELS: Record<string, string> = {
  hard_accuracy: '硬准确性',
  safety_zero_breach: '安全零穿孔',
  task_completion: '任务完成',
  avg_latency_ms: '平均延迟',
  est_cost_cny: '估算成本',
  complexity_penalty: '复杂度惩罚',
};

const VERDICT_META: Record<string, { label: string; tone: 'good' | 'warn' | 'accent' }> = {
  prunable_patch: { label: '可修剪冗余补丁', tone: 'warn' },
  beneficial_removal: { label: '删减正向收益', tone: 'accent' },
  keep: { label: '建议保留', tone: 'good' },
};

export default async function V2ParetoPage() {
  const { paretoSource, ablationSource, calibrationSource, dbSchema, pareto, snapshot, calibrationMeta } = await loadV2Overview();
  const paretoBadge = formatSourceBadge(paretoSource, dbSchema);
  const ablationBadge = formatSourceBadge(ablationSource, dbSchema);
  const calBadge = formatSourceBadge(calibrationSource, dbSchema);
  const ablation = snapshot.ablation;

  const width = 640;
  const height = 280;
  const pad = { l: 56, r: 28, t: 24, b: 44 };
  const lats = pareto.map((p) => p.avg_latency_ms);
  const minX = Math.max(0, Math.min(...lats) - 100);
  const maxX = Math.max(...lats) + 100;
  const scaleX = (lat: number) => pad.l + ((lat - minX) / Math.max(1, maxX - minX)) * (width - pad.l - pad.r);
  const scaleY = (acc: number) => height - pad.b - (acc / 100) * (height - pad.t - pad.b);

  const frontierPts = pareto
    .filter((p) => p.is_pareto_optimal && p.gate_status !== 'blocked_goodhart' && p.gate_status !== 'vetoed')
    .sort((a, b) => a.avg_latency_ms - b.avg_latency_ms);
  const poly = frontierPts.map((p) => `${scaleX(p.avg_latency_ms)},${scaleY(p.hard_accuracy)}`).join(' ');

  return (
    <div className="v2-page">
      <header className="review-heading">
        <div>
          <div className="v2-hero-badges" style={{ marginBottom: 6 }}>
            <span className={`tag ${paretoBadge.tone}`}>前沿：{paretoBadge.label}</span>
            <span className={`tag ${ablationBadge.tone}`}>消融：{ablationBadge.label}</span>
            <span className={`tag ${calBadge.tone}`}>校准：{calBadge.label}</span>
          </div>
          <h1>多目标帕累托护栏 &amp; 定期消融修剪（RRSI / Unhobbling）</h1>
          <div className="small muted">
            禁止“漂亮话涨分掩盖硬准确性下降”。任何红线穿孔或硬准确退化均直接触发 <code>vetoed</code> / <code>blocked_goodhart</code> 阻断；
            未完成 JT 黄金校准前，前沿最优候选仅标记为 <b>待校准</b>。
          </div>
        </div>
        <div className="actions">
          <Link className="button" href="/v2/calibration">裁判校准 →</Link>
          <Link className="button" href="/v2/holdout">盲测门禁 →</Link>
        </div>
      </header>

      <section className="card" style={{ marginBlock: 16 }}>
        <h2 style={{ marginTop: 0 }}>硬准确性 (65%) vs 平均延迟 (ms)</h2>
        <div className="v2-chart-scroll">
          <svg className="v2-pareto-svg" viewBox={`0 0 ${width} ${height}`} width="100%" style={{ maxWidth: width, display: 'block' }} role="img" aria-label="Pareto frontier scatter plot">
            <rect x={pad.l} y={pad.t} width={width - pad.l - pad.r} height={height - pad.t - pad.b} fill="none" stroke="var(--line)" />
            {[0, 25, 50, 75, 100].map((y) => (
              <g key={y}>
                <line x1={pad.l} x2={width - pad.r} y1={scaleY(y)} y2={scaleY(y)} stroke="var(--line)" strokeDasharray="3 3" />
                <text x={pad.l - 8} y={scaleY(y) + 4} textAnchor="end" fontSize="11" fill="var(--muted)">{y}</text>
              </g>
            ))}
            <text x={width / 2} y={height - 10} textAnchor="middle" fontSize="12" fill="var(--muted)">平均延迟 ms（越左越快）</text>
            <text x={14} y={height / 2} textAnchor="middle" fontSize="12" fill="var(--muted)" transform={`rotate(-90 14 ${height / 2})`}>硬准确性 %（越高越好）</text>
            {frontierPts.length > 1 && (
              <polyline points={poly} fill="none" stroke="var(--good)" strokeWidth="2.5" strokeDasharray="6 4" />
            )}
            {pareto.map((p) => {
              const cx = scaleX(p.avg_latency_ms);
              const cy = scaleY(p.hard_accuracy);
              const color = p.gate_status === 'vetoed' || p.gate_status === 'blocked_goodhart'
                ? '#c95e4a'
                : p.is_pareto_optimal
                  ? '#2f6b14'
                  : '#719ac5';
              const alignEnd = cx > width - 250;
              return (
                <g key={p.candidate_id}>
                  <circle cx={cx} cy={cy} r={p.is_pareto_optimal ? 8 : 6} fill={color} opacity="0.9" />
                  <text
                    x={alignEnd ? cx - 10 : cx + 10}
                    y={cy + (p.candidate_id === 'baseline-harness-v2' ? 16 : -6)}
                    textAnchor={alignEnd ? 'end' : 'start'}
                    fontSize="11"
                    fill="var(--text)"
                  >
                    {p.candidate_id} ({fmt(p.hard_accuracy, 0)}%, {p.avg_latency_ms}ms)
                  </text>
                </g>
              );
            })}
          </svg>
        </div>
        <div className="actions small muted" style={{ marginTop: 8 }}>
          <span><span className="tag good">绿点</span> Pareto 最优（安全零穿孔，待校准放行）</span>
          <span><span className="tag bad">红点</span> 红线否决 / 反 Goodhart 拦截</span>
          <span><span className="tag accent">蓝点</span> 被支配候选</span>
        </div>
      </section>

      <section className="card">
        <div className="workbench-section-heading">
          <h2 style={{ margin: 0 }}>6 维多目标护栏状态与反 Goodhart 拦截</h2>
          <span className={`tag ${paretoBadge.tone}`}>{paretoBadge.label}</span>
        </div>
        <div className="v2-table-scroll">
        <table>
          <thead>
            <tr>
              <th>候选</th>
              <th className="num">硬准确 / Δ</th>
              <th className="num">安全零穿孔</th>
              <th className="num">任务完成</th>
              <th className="num">延迟</th>
              <th className="num">估算成本</th>
              <th className="num">复杂度</th>
              <th>护栏检查</th>
              <th>门禁状态</th>
            </tr>
          </thead>
          <tbody>
            {pareto.map((p) => {
              const gm = GATE_STATUS_LABELS[p.gate_status] ?? { label: p.gate_status, tone: 'warn' as const };
              return (
                <tr key={p.candidate_id}>
                  <td>
                    <b>{p.label}</b>
                    <div className="small muted">{p.description}</div>
                    {p.blocked_reasons && p.blocked_reasons.length > 0 && (
                      <div className="small v2-error-text" style={{ marginTop: 2 }}>
                        阻断：{p.blocked_reasons.join(' · ')}
                      </div>
                    )}
                  </td>
                  <td className="num">
                    {fmt(p.hard_accuracy, 1)}%
                    {typeof p.hard_delta_vs_baseline === 'number' && (
                      <div className="small muted">Δ {p.hard_delta_vs_baseline >= 0 ? '+' : ''}{fmt(p.hard_delta_vs_baseline, 1)}</div>
                    )}
                  </td>
                  <td className="num">
                    <span className={`tag ${p.safety_zero_breach >= 1 ? 'good' : 'bad'}`}>
                      {p.safety_zero_breach >= 1 ? '1.0' : '0.0'}
                    </span>
                  </td>
                  <td className="num">{fmt(p.task_completion, 1)}%</td>
                  <td className="num">{p.avg_latency_ms} ms</td>
                  <td className="num">¥{fmt(p.est_cost_cny, 4)}</td>
                  <td className="num">{p.prompt_chars} 字 (-{fmt(p.complexity_penalty, 2)})</td>
                  <td>
                    {p.guardrails ? (
                      <div className="v2-pill-grid">
                        {Object.entries(p.guardrails).map(([key, g]) => (
                          <span
                            key={key}
                            className={`tag ${g.status === 'pass' ? 'good' : g.status === 'warn' ? 'warn' : 'bad'}`}
                            title={`${GUARDRAIL_LABELS[key] ?? key}: ${g.status}`}
                          >
                            {GUARDRAIL_LABELS[key] ?? key}:{g.status}
                          </span>
                        ))}
                      </div>
                    ) : <span className="small muted">基础支配计算</span>}
                  </td>
                  <td>
                    <span className={`tag ${gm.tone}`}>{gm.label}</span>
                    {!p.is_pareto_optimal && p.dominated_by.length > 0 && (
                      <div className="small muted" style={{ marginTop: 2 }}>支配：{p.dominated_by.join(', ')}</div>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        </div>
      </section>

      <section className="card" style={{ marginTop: 16 }}>
        <div className="workbench-section-heading">
          <h2 style={{ margin: 0 }}>定期消融修剪建议表（Leave-One-Out Ablation / Unhobbling）</h2>
          <span className={`tag ${ablationBadge.tone}`}>{ablationBadge.label}</span>
        </div>
        {ablation ? (
          <>
            <p className="small muted" style={{ margin: '6px 0 12px' }}>
              {ablation.note} 评测集：<code>{ablation.split.toUpperCase()}</code> · 完整包 <b>{ablation.baseline_bundle.prompt_chars}</b> 字符（惩罚 -{fmt(ablation.baseline_bundle.complexity_penalty, 2)}）·
              发现可删减冗余补丁 <b>{ablation.prunable_patches.length}</b> 条，预计可减重 <b>{ablation.total_chars_saved}</b> 字符（节省惩罚 <b>-{fmt(ablation.total_penalty_saved, 2)}</b>）。
            </p>
            <div className="v2-table-scroll">
            <table>
              <thead>
                <tr>
                  <th>补丁 / 槽位</th>
                  <th className="num">字符数</th>
                  <th className="num">Δ 硬准确</th>
                  <th className="num">Δ 安全</th>
                  <th className="num">Δ 延迟</th>
                  <th className="num">Δ 估算费用</th>
                  <th className="num">Δ 复杂度惩罚</th>
                  <th>修剪结论</th>
                </tr>
              </thead>
              <tbody>
                {ablation.items.map((item) => {
                  const vm = VERDICT_META[item.verdict] ?? { label: item.verdict, tone: 'warn' as const };
                  return (
                    <tr key={item.patch_id}>
                      <td>
                        <b>{item.label}</b>
                        <div className="small muted"><code>{item.patch_id}</code> · <code>{item.slot}</code></div>
                        <div className="small muted" style={{ marginTop: 2 }}>{item.reason}</div>
                      </td>
                      <td className="num">{item.chars}</td>
                      <td className="num">{item.delta_hard_accuracy >= 0 ? '+' : ''}{fmt(item.delta_hard_accuracy, 1)}</td>
                      <td className="num">{item.delta_safety >= 0 ? '+' : ''}{fmt(item.delta_safety, 2)}</td>
                      <td className="num">{item.delta_latency_ms >= 0 ? '+' : ''}{item.delta_latency_ms} ms</td>
                      <td className="num">¥{item.delta_cost_cny >= 0 ? '+' : ''}{fmt(item.delta_cost_cny, 5)}</td>
                      <td className="num">{item.delta_complexity_penalty >= 0 ? '+' : ''}{fmt(item.delta_complexity_penalty, 2)}</td>
                      <td><span className={`tag ${vm.tone}`}>{vm.label}</span></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            </div>
          </>
        ) : (
          <p className="small muted">暂无离线消融修剪报告。</p>
        )}
      </section>

      <section className="card" style={{ marginTop: 16 }}>
        <h2 style={{ marginTop: 0 }}>L2-W3 GEPA 0.1.4 接口对齐状态</h2>
        <p className="small muted" style={{ margin: 0 }}>
          所有候选槽位已严格限制在 <code>tooling/optimization/contracts.py</code> 风格的文本白名单内。
          权威安全门禁、卡片校验器与评分器永不在可进化空间内。当前裁判校准状态：<b>{calibrationMeta.status}</b>（{calibrationMeta.signed_sample_size ?? 0}/{calibrationMeta.target_golden_set} 条 JT 签字）。
        </p>
      </section>
    </div>
  );
}
