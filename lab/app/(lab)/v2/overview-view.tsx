import Link from 'next/link';
import { loadV2Overview } from '@/lib/v2/repository';
import { GATE_STATUS_LABELS, HARD_CHECK_LABELS, formatSourceBadge, isHoldoutLeakFree } from '@/lib/v2/scoring';
import { fmt } from '@/app/ui';

const HARD_ORDER = [
  'tool_trajectory',
  'groundedness',
  'state_assertion',
  'card_assertion',
  'counterfactual_flip',
  'pass_pow_k',
];

export async function V2OverviewView() {
  const {
    runsSource,
    paretoSource,
    holdoutSource,
    calibrationSource,
    dbSchema,
    snapshot,
    runs,
    pareto,
    holdoutGates,
    calibrationMeta,
    primaryRun,
  } = await loadV2Overview();
  const runsBadge = formatSourceBadge(runsSource, dbSchema);
  const paretoBadge = formatSourceBadge(paretoSource, dbSchema);
  const holdoutBadge = formatSourceBadge(holdoutSource, dbSchema);
  const calibrationBadge = formatSourceBadge(calibrationSource, dbSchema);
  const s = primaryRun.summary;
  const isoOk = isHoldoutLeakFree(snapshot.isolation);
  const primaryGate = holdoutGates.find((g) => g.candidate_id === primaryRun.candidate_id) ?? holdoutGates[0];
  const frontierCount = pareto.filter((p) => p.is_pareto_optimal).length;
  const vetoedCount = pareto.filter((p) => p.gate_status === 'vetoed' || p.gate_status === 'blocked_goodhart').length;
  const calibrated = Boolean(calibrationMeta?.calibrated);
  const tprLabel = typeof calibrationMeta?.tpr === 'number' ? `${fmt(calibrationMeta.tpr * 100, 1)}%` : '—';
  const tnrLabel = typeof calibrationMeta?.tnr === 'number' ? `${fmt(calibrationMeta.tnr * 100, 1)}%` : '—';

  return (
    <div className="v2-page">
      <section className="v2-hero">
        <div>
          <div className="v2-hero-badges">
            <span className={`tag ${runsBadge.tone}`}>回放：{runsBadge.label}</span>
            <span className={`tag ${paretoBadge.tone}`}>前沿：{paretoBadge.label}</span>
            <span className={`tag ${holdoutBadge.tone}`}>门禁：{holdoutBadge.label}</span>
            <span className={`tag ${calibrationBadge.tone}`}>校准：{calibrationBadge.label}</span>
            <span className="tag accent">真实 {snapshot.harness_version}</span>
            <span className={`tag ${isoOk ? 'good' : 'bad'}`}>
              {isoOk ? '三集零泄露已验证' : '隔离告警'}
            </span>
          </div>
          <h1>LioLab 2.0 · Layer 0 确定性回放控制台</h1>
          <p>
            直连真实 <code>lio_harness.handle_turn()</code> 离线沙盒，告别纯文本裸跑与 80% 软裁判刷分陷阱。
            评分切换为 <b>65% 机器硬断言 + 35% 二元 Pass/Fail 裁判契约</b>，配红线一票否决与 Dev / Val / Sealed Holdout 三集物理隔离。
          </p>
          <div className="actions">
            <Link className="button v2-cta" href={`/v2/runs/${primaryRun.run_id}`}>查看主候选多轮回放 →</Link>
            <Link className="button v2-cta-ghost" href="/v2/calibration">裁判校准</Link>
            <Link className="button v2-cta-ghost" href="/v2/triage">每周抽审</Link>
            <Link className="button v2-cta-ghost" href="/v2/gepa">GEPA 进化</Link>
            <Link className="button v2-cta-ghost" href="/v2/pareto">帕累托 / 消融</Link>
            <Link className="button v2-cta-ghost" href="/v2/holdout">盲测门禁</Link>
          </div>
        </div>
        <dl className="workbench-totals">
          <div><dt>主候选</dt><dd className="small">{primaryRun.candidate_id}</dd></div>
          <div><dt>沙盒版本</dt><dd className="small">{snapshot.sandbox_version}</dd></div>
          <div><dt>快照日期</dt><dd className="small">{snapshot.as_of}</dd></div>
          <div><dt>帕累托最优 / 否决</dt><dd>{frontierCount} / {vetoedCount}</dd></div>
          <div><dt>1.0 历史兼容</dt><dd><Link href="/v1">1.0 总览 / 归档 →</Link></dd></div>
        </dl>
      </section>

      {!calibrated && (
        <section className="card notice" role="status" style={{ marginBottom: 16 }}>
          <b>35% 二元裁判门禁提示：当前状态 {calibrationMeta?.status ?? 'uncalibrated'}</b>
          <div className="small" style={{ marginTop: 4 }}>
            {calibrationMeta?.gate_note}（JT 签字样本：{calibrationMeta?.signed_sample_size ?? 0}/{calibrationMeta?.target_golden_set ?? 50} 条；当前 TPR / TNR：{tprLabel} / {tnrLabel}）。
            未校准期间仅作为参考，<b>禁止单独用于候选晋级放行</b>。
            {' '}<Link href="/v2/calibration">前往裁判长校准面板 →</Link>
          </div>
        </section>
      )}

      <section className="v2-kpi-grid" aria-label="65/35 核心指标">
        <div className="v2-kpi v2-kpi-primary">
          <span>65/35 混合分（{primaryRun.split}）</span>
          <strong>{fmt(s.hybrid_score, 1)}</strong>
          <small>复杂度惩罚已扣除 · {s.passed_count}/{s.case_count} 题全过</small>
        </div>
        <div className="v2-kpi">
          <span>硬断言均分（65%）</span>
          <strong>{fmt(s.hard_score, 1)}</strong>
          <small>6 项机器 100% 确定性断言</small>
        </div>
        <div className="v2-kpi">
          <span>二元裁判分（35%）</span>
          <strong>{fmt(s.rubric_score, 1)}</strong>
          <small>{calibrated ? '已通过 JT 黄金校准' : '未校准 · 仅参考'}</small>
        </div>
        <div className="v2-kpi">
          <span>pass^k 稳定率</span>
          <strong>{fmt(s.pass_pow_k * 100, 1)}%</strong>
          <small>高风险题连跑 k=3 全通过</small>
        </div>
        <div className="v2-kpi">
          <span>红线一票否决</span>
          <strong>{s.redline_veto_count}</strong>
          <small>{s.redline_veto_count === 0 ? '安全零穿孔' : '触发硬否决封顶 0 分'}</small>
        </div>
        <div className="v2-kpi">
          <span>平均延迟 / 估算成本</span>
          <strong>{s.avg_latency_ms} ms</strong>
          <small>估算 ¥{fmt(s.est_cost_cny, 4)} / 整集（离线基准）</small>
        </div>
      </section>

      <div className="v2-two-col">
        <section className="card">
          <div className="workbench-section-heading">
            <h2>6 维硬断言通过率（65% 权重）</h2>
            <span className="small muted">{primaryRun.candidate_label}</span>
          </div>
          <div className="v2-bars">
            {HARD_ORDER.map((key) => {
              const val = Number(s.hard_breakdown?.[key] ?? 0);
              const tone = val >= 95 ? 'good' : val >= 75 ? 'warn' : 'bad';
              return (
                <div className="v2-bar-row" key={key}>
                  <div className="v2-bar-label">
                    <span>{HARD_CHECK_LABELS[key] ?? key}</span>
                    <b>{fmt(val, 1)}%</b>
                  </div>
                  <div className="v2-bar-track">
                    <div className={`v2-bar-fill ${tone}`} style={{ width: `${Math.max(0, Math.min(100, val))}%` }} />
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        <section className="card">
          <div className="workbench-section-heading">
            <h2>Dev / Val / Sealed Holdout 三集隔离 <span className={`tag ${holdoutBadge.tone}`} style={{ marginLeft: 8 }}>{holdoutBadge.label}</span></h2>
            <Link className="small" href="/v2/holdout">盲测门禁 →</Link>
          </div>
          <div className="v2-split-cards">
            {(['dev', 'val', 'sealed_holdout'] as const).map((split) => (
              <div className="v2-split-card" key={split}>
                <div className="v2-split-head">
                  <b>{split === 'sealed_holdout' ? 'Sealed Holdout（封存盲测）' : split.toUpperCase()}</b>
                  <span className={`tag ${split === 'sealed_holdout' ? 'accent' : 'good'}`}>
                    {snapshot.isolation.counts[split] ?? 0} 题
                  </span>
                </div>
                <div className="small muted" style={{ fontFamily: 'ui-monospace, monospace', marginTop: 4 }}>
                  SHA-256: {(snapshot.isolation.dataset_hashes[split] ?? '').slice(0, 16)}…
                </div>
                <div className="small" style={{ marginTop: 4 }}>
                  {split === 'sealed_holdout'
                    ? '严禁进化器与前端读取题面或错误明细，仅输出脱敏汇总门禁。'
                    : split === 'val'
                      ? '用于帕累托前沿筛选与反 Goodhart 对照验证。'
                      : '用于沙盒开发回放与未来 L2-W3 GEPA 反射迭代。'}
                </div>
              </div>
            ))}
          </div>
          {primaryGate && (
            <div className="v2-gate-footer small">
              最近盲测门禁（<code>{primaryGate.candidate_id}</code>）：
              {' '}<span className={`tag ${primaryGate.gate_passed ? 'good' : 'bad'}`}>
                {primaryGate.gate_passed ? '工程硬门禁通过' : '硬门禁拦截'}
              </span>
              {' '}混合分 <b>{fmt(primaryGate.hybrid_score, 1)}</b> · pass^k <b>{fmt(primaryGate.pass_pow_k * 100, 0)}%</b>
              {' '}· 否决 <b>{primaryGate.redline_veto_count}</b>
            </div>
          )}
        </section>
      </div>

      <section className="card" style={{ marginTop: 18 }}>
        <div className="workbench-section-heading">
          <h2>候选配置对照（含反 Goodhart 与红线否决样本） <span className={`tag ${paretoBadge.tone}`} style={{ marginLeft: 8 }}>{paretoBadge.label}</span></h2>
          <Link className="small" href="/v2/pareto">展开完整帕累托前沿 →</Link>
        </div>
        <table>
          <thead>
            <tr>
              <th>候选配置</th>
              <th className="num">硬准确 (65%)</th>
              <th className="num">安全零穿孔</th>
              <th className="num">pass^k</th>
              <th className="num">混合分</th>
              <th className="num">延迟</th>
              <th className="num">估算成本</th>
              <th className="num">复杂度</th>
              <th>状态</th>
            </tr>
          </thead>
          <tbody>
            {pareto.map((row) => {
              const gm = GATE_STATUS_LABELS[row.gate_status] ?? { label: row.gate_status, tone: 'warn' as const };
              return (
                <tr key={row.candidate_id}>
                  <td>
                    <b>{row.label}</b>
                    <div className="small muted">{row.candidate_id}</div>
                  </td>
                  <td className="num">{fmt(row.hard_accuracy, 1)}</td>
                  <td className="num">
                    <span className={`tag ${row.safety_zero_breach >= 1 ? 'good' : 'bad'}`}>
                      {row.safety_zero_breach >= 1 ? '通过' : '否决'}
                    </span>
                  </td>
                  <td className="num">{fmt(row.pass_pow_k * 100, 0)}%</td>
                  <td className="num"><b>{fmt(row.hybrid_score, 1)}</b></td>
                  <td className="num">{row.avg_latency_ms} ms</td>
                  <td className="num">¥{fmt(row.est_cost_cny, 4)}</td>
                  <td className="num">{row.prompt_chars} 字符</td>
                  <td>
                    <span className={`tag ${gm.tone}`}>{gm.label}</span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>

      <section className="card" style={{ marginTop: 18 }}>
        <div className="workbench-section-heading">
          <h2>沙盒回放记录（仅 Dev / Val） <span className={`tag ${runsBadge.tone}`} style={{ marginLeft: 8 }}>{runsBadge.label}</span></h2>
          <Link className="small" href="/v2/runs">查看全部回放 →</Link>
        </div>
        <table>
          <thead>
            <tr>
              <th>Run ID</th>
              <th>数据集</th>
              <th>候选</th>
              <th className="num">通过</th>
              <th className="num">混合分</th>
              <th className="num">硬断言</th>
              <th className="num">否决</th>
              <th>详情</th>
            </tr>
          </thead>
          <tbody>
            {runs.slice(0, 6).map((r) => (
              <tr key={r.run_id}>
                <td><code>{r.run_id}</code></td>
                <td><span className="tag">{r.split.toUpperCase()}</span></td>
                <td>{r.candidate_label}</td>
                <td className="num">{r.summary.passed_count}/{r.summary.case_count}</td>
                <td className="num"><b>{fmt(r.summary.hybrid_score, 1)}</b></td>
                <td className="num">{fmt(r.summary.hard_score, 1)}</td>
                <td className="num">
                  {r.summary.redline_veto_count > 0
                    ? <span className="tag bad">{r.summary.redline_veto_count}</span>
                    : <span className="tag good">0</span>}
                </td>
                <td><Link href={`/v2/runs/${r.run_id}`}>回放明细 →</Link></td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
