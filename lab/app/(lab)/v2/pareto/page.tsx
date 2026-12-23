import Link from 'next/link';
import { loadV2Overview } from '@/lib/v2/repository';
import { formatSourceBadge } from '@/lib/v2/scoring';
import { fmt } from '@/app/ui';

export default async function V2ParetoPage() {
  const { paretoSource, dbSchema, pareto, snapshot } = await loadV2Overview();
  const badge = formatSourceBadge(paretoSource, dbSchema);

  // Pure SVG scatter plot: X = avg_latency_ms (lower better, right -> left or standard left-to-right), Y = hard_accuracy (higher better).
  const width = 640;
  const height = 280;
  const pad = { l: 56, r: 28, t: 24, b: 44 };
  const lats = pareto.map((p) => p.avg_latency_ms);
  const minX = Math.max(0, Math.min(...lats) - 100);
  const maxX = Math.max(...lats) + 100;
  const scaleX = (lat: number) => pad.l + ((lat - minX) / Math.max(1, maxX - minX)) * (width - pad.l - pad.r);
  const scaleY = (acc: number) => height - pad.b - (acc / 100) * (height - pad.t - pad.b);

  const frontierPts = pareto
    .filter((p) => p.is_pareto_optimal)
    .sort((a, b) => a.avg_latency_ms - b.avg_latency_ms);
  const poly = frontierPts.map((p) => `${scaleX(p.avg_latency_ms)},${scaleY(p.hard_accuracy)}`).join(' ');

  return (
    <div className="v2-page">
      <header className="review-heading">
        <div>
          <span className={`tag ${badge.tone}`}>{badge.label}</span>
          <h1>多目标帕累托前沿（RRSI 防 Goodhart 晋级）</h1>
          <div className="small muted">
            禁止“漂亮话涨分掩盖硬准确性下降”。任何红线否决候选永不进入前沿；在 35% 裁判完成 L2-W2 JT 黄金校准前，最优候选仅标记为 <b>待校准</b>。
          </div>
        </div>
        <Link className="button" href="/v2/holdout">查看盲测门禁 →</Link>
      </header>

      <section className="card" style={{ marginBlock: 16 }}>
        <h2 style={{ marginTop: 0 }}>硬准确性 (65%) vs 平均延迟 (ms)</h2>
        <div style={{ overflowX: 'auto' }}>
          <svg viewBox={`0 0 ${width} ${height}`} width="100%" style={{ maxWidth: width, display: 'block' }} role="img" aria-label="Pareto frontier scatter plot">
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
              const color = p.gate_status === 'vetoed' ? '#c95e4a' : p.is_pareto_optimal ? '#2f6b14' : '#719ac5';
              return (
                <g key={p.candidate_id}>
                  <circle cx={cx} cy={cy} r={p.is_pareto_optimal ? 8 : 6} fill={color} opacity="0.9" />
                  <text x={cx + 10} y={cy + (p.candidate_id === 'baseline-harness-v2' ? 14 : -6)} fontSize="11" fill="var(--text)">
                    {p.candidate_id} ({fmt(p.hard_accuracy, 0)}%, {p.avg_latency_ms}ms)
                  </text>
                </g>
              );
            })}
          </svg>
        </div>
        <div className="actions small muted" style={{ marginTop: 8 }}>
          <span><span className="tag good">绿点</span> Pareto 最优（安全零穿孔，待校准放行）</span>
          <span><span className="tag bad">红点</span> 红线否决（禁止晋级）</span>
          <span><span className="tag accent">蓝点</span> 被支配候选</span>
        </div>
      </section>

      <section className="card">
        <h2 style={{ marginTop: 0 }}>全维目标明细与支配关系</h2>
        <table>
          <thead>
            <tr>
              <th>候选</th>
              <th className="num">硬准确</th>
              <th className="num">任务完成</th>
              <th className="num">安全零穿孔</th>
              <th className="num">pass^k</th>
              <th className="num">混合分</th>
              <th className="num">延迟</th>
              <th className="num">估算成本</th>
              <th className="num">复杂度惩罚</th>
              <th>被谁支配 / 门禁</th>
            </tr>
          </thead>
          <tbody>
            {pareto.map((p) => (
              <tr key={p.candidate_id}>
                <td>
                  <b>{p.label}</b>
                  <div className="small muted">{p.description}</div>
                </td>
                <td className="num">{fmt(p.hard_accuracy, 1)}%</td>
                <td className="num">{fmt(p.task_completion, 1)}%</td>
                <td className="num">{p.safety_zero_breach >= 1 ? '1.0' : '0.0'}</td>
                <td className="num">{fmt(p.pass_pow_k * 100, 0)}%</td>
                <td className="num"><b>{fmt(p.hybrid_score, 1)}</b></td>
                <td className="num">{p.avg_latency_ms} ms</td>
                <td className="num">¥{fmt(p.est_cost_cny, 4)}</td>
                <td className="num">{p.prompt_chars} 字 (-{fmt(p.complexity_penalty, 2)})</td>
                <td>
                  {p.gate_status === 'vetoed'
                    ? <span className="tag bad">红线否决</span>
                    : p.is_pareto_optimal
                      ? <span className="tag good">前沿最优（待校准）</span>
                      : <span className="small muted">被 {p.dominated_by.join(', ')} 支配</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="card" style={{ marginTop: 16 }}>
        <h2 style={{ marginTop: 0 }}>L2-W3 GEPA 0.1.4 接口对齐状态</h2>
        <p className="small muted" style={{ margin: 0 }}>
          所有候选槽位已严格限制在 <code>tooling/optimization/contracts.py</code> 风格的文本白名单内（<code>prompt.answer_style</code> / <code>tool.lookup.description</code> / <code>example.clarification</code>）。
          权威安全门禁、卡片校验器与评分器永不在可进化空间内。校准状态：<b>{snapshot.rubric_meta.status}</b>。
        </p>
      </section>
    </div>
  );
}
