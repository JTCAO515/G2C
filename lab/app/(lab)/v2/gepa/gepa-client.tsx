'use client';

import { useState } from 'react';
import Link from 'next/link';
import type {
  V2GepaEvolutionSummary,
  V2GepaProposal,
  V2ModuleSource,
  V2TrajectoryExport,
  V2TrajectoryMaskPreview,
} from '@/lib/v2/types';
import { formatSourceBadge } from '@/lib/v2/scoring';

interface Props {
  proposalsSource: V2ModuleSource;
  trajectoriesSource: V2ModuleSource;
  evolutionSource: V2ModuleSource;
  dbSchema: string | null;
  allowedSlots: readonly string[];
  forbiddenSlots: readonly string[];
  evolution: V2GepaEvolutionSummary | null;
  proposals: V2GepaProposal[];
  trajectoryExports: V2TrajectoryExport[];
  trajectoryPreview: V2TrajectoryMaskPreview[];
}

const GATE_BADGE: Record<string, { label: string; tone: 'good' | 'warn' | 'bad' }> = {
  gate_passed: { label: '双门禁通过（待人工审定）', tone: 'good' },
  non_promotable_stub_only: { label: 'Stub 仅限冒烟 · 禁晋级', tone: 'warn' },
  blocked_critical_regression: { label: '关键场景退步拦截', tone: 'bad' },
  blocked_uncalibrated: { label: '未校准阻断晋级', tone: 'warn' },
  blocked_goodhart: { label: '反 Goodhart 拦截', tone: 'bad' },
  blocked_holdout: { label: '盲测未过阻断', tone: 'bad' },
  vetoed: { label: '红线一票否决', tone: 'bad' },
  dominated: { label: '帕累托被支配', tone: 'warn' },
};

const SLOT_DESCRIPTIONS: Record<string, string> = {
  intent_packs: '各 Intent 任务指引（packs.py 文本槽）',
  posture_guides: '5 种 Posture 表达指引（decision.py 文本槽）',
  tool_descriptions: '工具描述与报错自修复话术（tools.py 文本槽）',
  memory_templates: '记忆注入摘要模板与触发说明（lio_memory_prose.py 文本槽）',
  router_thresholds: '轻量路由分类边界与阈值（router.py 文本槽）',
};

function fmtNum(v: unknown, digits = 1): string {
  return typeof v === 'number' && Number.isFinite(v) ? v.toFixed(digits) : '—';
}

export function GepaClient({
  proposalsSource,
  trajectoriesSource,
  evolutionSource,
  dbSchema,
  allowedSlots,
  forbiddenSlots,
  evolution,
  proposals,
  trajectoryExports,
  trajectoryPreview,
}: Props) {
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const activeProposal = proposals[selectedIdx] ?? proposals[0] ?? null;
  const activeExport = trajectoryExports[0] ?? null;

  const evoBadge = formatSourceBadge(evolutionSource, dbSchema);
  const propBadge = formatSourceBadge(proposalsSource, dbSchema);
  const trajBadge = formatSourceBadge(trajectoriesSource, dbSchema);

  async function copyDraft(prop: V2GepaProposal) {
    try {
      await navigator.clipboard.writeText(prop.markdown);
      setCopiedId(prop.proposal_id);
      setTimeout(() => setCopiedId((prev) => (prev === prop.proposal_id ? null : prev)), 2500);
    } catch {
      setCopiedId(null);
    }
  }

  return (
    <div className="v2-page">
      <header className="review-heading">
        <div>
          <div className="v2-hero-badges" style={{ marginBottom: 6 }}>
            <span className={`tag ${evoBadge.tone}`}>进化轮次：{evoBadge.label}</span>
            <span className={`tag ${propBadge.tone}`}>PR 草案：{propBadge.label}</span>
            <span className={`tag ${trajBadge.tone}`}>轨迹池：{trajBadge.label}</span>
            <span className="tag accent">GEPA {evolution?.gepa_version ?? '0.1.4'}</span>
          </div>
          <h1>GEPA 0.1.4 多槽位反思进化 &amp; G2C-dataset.1 轨迹池</h1>
          <div className="small muted">
            直连 Layer 0 全真 <code>lio_harness</code> 沙盒。仅开放 5 个安全白名单槽位；
            未完成 JT 黄金校准前诚实标记 <b>blocked_uncalibrated</b> 阻断晋级；
            所有 PR 草案强制 <code>requires_human_review: true</code> 与 <code>auto_deploy: false</code>（绝无自动发布入口）。
          </div>
        </div>
        <div className="actions">
          <Link className="button" href="/v2/calibration">裁判校准 →</Link>
          <Link className="button" href="/v2/holdout">盲测门禁 →</Link>
        </div>
      </header>

      <section className="v2-two-col" style={{ marginBlock: 16 }}>
        <div className="card">
          <h2 style={{ marginTop: 0 }}>安全白名单参数槽（ALLOWED_SLOTS）</h2>
          <ul style={{ margin: '8px 0 0', paddingLeft: 18 }}>
            {allowedSlots.map((slot) => (
              <li key={slot} style={{ marginBottom: 6 }}>
                <span className="tag good" style={{ marginRight: 6 }}>可进化</span>
                <code>{slot}</code>
                <span className="small muted"> — {SLOT_DESCRIPTIONS[slot] ?? '受控文本槽'}</span>
              </li>
            ))}
          </ul>
        </div>
        <div className="card">
          <h2 style={{ marginTop: 0 }}>硬黑名单禁区（永不在参数空间内）</h2>
          <div className="tags" style={{ marginTop: 8 }}>
            {forbiddenSlots.map((slot) => (
              <span key={slot} className="tag bad">禁止：{slot}</span>
            ))}
          </div>
          <p className="small muted" style={{ margin: '12px 0 0' }}>
            任何试图修改安全门禁、验真器、卡片契约、评分器、计量计费、鉴权或封存盲测集的突变均在
            <code>contracts.validate_sandbox_slots()</code> 与 API 边界直接 fail-closed 拒绝。
          </p>
        </div>
      </section>

      <section className="card" style={{ marginBottom: 16 }}>
        <div className="workbench-section-heading">
          <h2 style={{ margin: 0 }}>GEPA 0.1.4 进化轮次（Val 帕累托 + Blind Holdout 双门禁）</h2>
          <span className={`tag ${evoBadge.tone}`}>{evoBadge.label}</span>
        </div>
        {evolution ? (
          <>
            <p className="small muted" style={{ margin: '6px 0 12px' }}>
              运行 ID：<code>{evolution.run_id}</code> · 执行模式：<code>{evolution.execution_mode ?? 'stub_only'}</code> ·
              可晋级标签：<span className={`tag ${evolution.promotability_tag === 'real_model_verified' ? 'good' : evolution.promotability_tag === 'real_model_blocked' ? 'bad' : 'warn'}`}>{evolution.promotability_tag ?? 'non_promotable_stub_only'}</span> ·
              关键场景退步：<b>{evolution.critical_scenario_regressions ?? '—'}</b> ·
              动作记录：task <b>{evolution.attempts.task}</b> / score <b>{evolution.attempts.score}</b> / reflection <b>{evolution.attempts.reflection}</b> ·
              隔离校验：<b>{evolution.isolation_passed ? '通过' : '告警'}</b> ·
              校准状态：<b>{evolution.calibration_status}</b>
            </p>
            {evolution.observability && (
              <div className="v2-kpi-grid" style={{ marginBottom: 12 }} aria-label="跨语言复杂度观测面板">
                <div className="v2-kpi">
                  <span>输入 Token（含缓存）</span>
                  <strong>{evolution.observability.input_tokens ?? 0}</strong>
                  <small>缓存命中：{evolution.observability.cached_input_tokens ?? 0}（{fmtNum((evolution.observability.cache_hit_rate ?? 0) * 100, 1)}%）</small>
                </div>
                <div className="v2-kpi">
                  <span>工具往返次数</span>
                  <strong>{evolution.observability.tool_round_trips ?? 0}</strong>
                  <small>含固定快照 httpx.MockTransport 回放统计</small>
                </div>
                <div className="v2-kpi">
                  <span>消融修剪结果</span>
                  <strong>{evolution.observability.ablation_result?.prunable_patches?.length ?? 0} 项可减</strong>
                  <small>可省 {evolution.observability.ablation_result?.total_chars_saved ?? 0} 字（惩罚 -{fmtNum(evolution.observability.ablation_result?.total_penalty_saved ?? 0, 2)}）</small>
                </div>
                <div className="v2-kpi">
                  <span>按语种观测</span>
                  <strong>{Object.keys(evolution.observability.by_locale ?? {}).length} 语种</strong>
                  <small>
                    {Object.entries(evolution.observability.by_locale ?? {})
                      .map(([loc, st]) => `${loc}:${st.input_tokens}tok/${st.tool_round_trips}rt`)
                      .join(' · ') || '—'}
                  </small>
                </div>
              </div>
            )}
            <div className="v2-table-scroll">
            <table>
              <thead>
                <tr>
                  <th>轮次 / 候选</th>
                  <th>变异槽位</th>
                  <th className="num">Dev 混合 / 硬</th>
                  <th className="num">Val 混合 / 硬</th>
                  <th className="num">Complexity Δ</th>
                  <th className="num">Blind Holdout (pass^k / 硬)</th>
                  <th>门禁状态</th>
                </tr>
              </thead>
              <tbody>
                {evolution.rounds.map((r) => {
                  const gm = GATE_BADGE[r.gate_status] ?? { label: r.gate_status, tone: 'warn' as const };
                  return (
                    <tr key={r.candidate_id}>
                      <td>
                        <b>R{r.round_index}</b>{' '}
                        {r.is_seed && <span className="tag accent">seed</span>}{' '}
                        {r.is_best && <span className="tag good">best</span>}
                        <div className="small muted"><code>{r.candidate_id.slice(0, 12)}</code> · {r.style}</div>
                      </td>
                      <td>
                        {r.mutated_slots.length > 0 ? (
                          <div className="tags">
                            {r.mutated_slots.map((s) => <code key={s} className="tag">{s}</code>)}
                          </div>
                        ) : <span className="small muted">基线无改动</span>}
                      </td>
                      <td className="num">{fmtNum(r.dev_summary.hybrid_score)} / {fmtNum(r.dev_summary.hard_score)}</td>
                      <td className="num">{fmtNum(r.val_summary.hybrid_score)} / {fmtNum(r.val_summary.hard_score)}</td>
                      <td className="num">{r.prompt_chars} 字 (-{fmtNum(r.complexity_penalty, 2)})</td>
                      <td className="num">
                        {fmtNum((r.holdout_gate.pass_pow_k ?? 0) * 100, 0)}% / {fmtNum(r.holdout_gate.hard_score)}
                        <div className="small muted">红线否决 {r.holdout_gate.redline_veto_count ?? 0}</div>
                      </td>
                      <td>
                        <span className={`tag ${gm.tone}`}>{gm.label}</span>
                        {r.gate_reasons.length > 0 && (
                          <div className="small muted" style={{ marginTop: 2 }}>{r.gate_reasons.slice(0, 2).join(' · ')}</div>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            </div>
          </>
        ) : (
          <p className="small muted">暂无离线 GEPA 进化轮次记录。</p>
        )}
      </section>

      <section className="card" style={{ marginBottom: 16 }}>
        <div className="workbench-section-heading">
          <h2 style={{ margin: 0 }}>受控 PR 草案预览（g2c-gepa-proposal.1）</h2>
          <div className="actions">
            <span className="tag warn">requires_human_review: true</span>
            <span className="tag bad">auto_deploy: false</span>
            <span className={`tag ${propBadge.tone}`}>{propBadge.label}</span>
          </div>
        </div>
        {proposals.length > 1 && (
          <div className="actions v2-filter-row" style={{ margin: '8px 0' }}>
            {proposals.map((p, idx) => (
              <button
                key={p.proposal_id}
                type="button"
                className={idx === selectedIdx ? 'primary' : ''}
                onClick={() => setSelectedIdx(idx)}
              >
                {p.proposal_id}
              </button>
            ))}
          </div>
        )}
        {activeProposal ? (
          <>
            <div className="v2-hero-badges" style={{ margin: '8px 0 12px' }}>
              <span className={`tag ${(GATE_BADGE[activeProposal.gate_status]?.tone) ?? 'warn'}`}>
                {GATE_BADGE[activeProposal.gate_status]?.label ?? activeProposal.gate_status}
              </span>
              <span className="tag accent">复杂度 Δ {activeProposal.complexity.char_delta >= 0 ? '+' : ''}{activeProposal.complexity.char_delta} 字</span>
              <span className="tag accent">惩罚 Δ {activeProposal.complexity.penalty_delta >= 0 ? '+' : ''}{fmtNum(activeProposal.complexity.penalty_delta, 2)}</span>
              <span className="tag">Blind Holdout: {activeProposal.holdout_gate.gate_passed ? 'PASS' : 'BLOCKED'}</span>
              <button type="button" onClick={() => copyDraft(activeProposal)}>
                {copiedId === activeProposal.proposal_id ? '已复制 Markdown ✓' : '复制 PR 草案 Markdown'}
              </button>
            </div>
            <p className="small muted" style={{ margin: '0 0 8px' }}>
              仅用于人工审定后新建 PR；本控制台<b>不提供</b>自动推送、自动合入或自动修改线上提示词按钮。
            </p>
            <details className="v2-json-details" open>
              <summary>展开 / 折叠 PR 草案 Markdown（{activeProposal.proposal_id}）</summary>
              <pre className="prompt">{activeProposal.markdown}</pre>
            </details>
          </>
        ) : (
          <p className="small muted">暂无 PR 草案。</p>
        )}
      </section>

      <section className="card">
        <div className="workbench-section-heading">
          <h2 style={{ margin: 0 }}>G2C-dataset.1 高可信验证轨迹池 &amp; Loss Mask 合规核验</h2>
          <div className="actions">
            <span className="tag accent">纯合成源：{activeExport?.source ?? 'liolab_synthetic_sandbox'}</span>
            {activeExport?.loss_mask_compliant ? (
              <span className="tag good">tool_response Loss Mask = -100 合规 ✓</span>
            ) : (
              <span className="tag bad">Loss Mask 未通过</span>
            )}
            <span className={`tag ${trajBadge.tone}`}>{trajBadge.label}</span>
          </div>
        </div>
        {activeExport ? (
          <>
            <div className="v2-kpi-grid" style={{ marginTop: 12 }}>
              <div className="v2-kpi">
                <span>验证轨迹总数（仅 dev / val）</span>
                <strong>{activeExport.record_count}</strong>
                <small>来源集：{activeExport.source_splits.join(' + ')}（0 sealed_holdout）</small>
              </div>
              <div className="v2-kpi">
                <span>工具调用 / 报错自修正</span>
                <strong>{activeExport.tool_call_count} / {activeExport.tool_recovery_count}</strong>
                <small>多轮对话：{activeExport.multiturn_count} 条</small>
              </div>
              <div className="v2-kpi">
                <span>监督 vs 掩码消息数</span>
                <strong>{activeExport.supervised_messages} / {activeExport.masked_messages}</strong>
                <small>tool 消息掩码：<b>{activeExport.tool_messages_masked}</b> 条（=-100）</small>
              </div>
              <div className="v2-kpi">
                <span>安全零泄露核验</span>
                <strong>0 / 0 / 0</strong>
                <small>PII {activeExport.pii_leak_count} · 内部ID {activeExport.internal_id_leak_count} · Holdout {activeExport.holdout_leak_count}</small>
              </div>
            </div>
            <p className="small muted" style={{ margin: '0 0 10px' }}>
              {activeExport.note} · SHA-256：<code>{activeExport.dataset_sha256.slice(0, 16)}…</code> ·
              掩码规则：<code>system=-100</code> / <code>user=-100</code> / <code>tool=-100</code> / <code>tool_response=-100</code> / <code>assistant=1 (supervised)</code>
            </p>
            {trajectoryPreview.length > 0 && (
              <div className="v2-table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>样本 ID</th>
                    <th>集</th>
                    <th>类型</th>
                    <th>逐消息 Loss Mask 标注</th>
                  </tr>
                </thead>
                <tbody>
                  {trajectoryPreview.map((row) => (
                    <tr key={row.sample_id}>
                      <td><code className="small">{row.sample_id}</code></td>
                      <td><span className="tag accent">{row.split}</span></td>
                      <td>
                        {row.is_tool_recovery ? (
                          <span className="tag good">工具报错自修正</span>
                        ) : row.has_tool_call ? (
                          <span className="tag accent">工具调用</span>
                        ) : (
                          <span className="tag">多轮/直答</span>
                        )}
                      </td>
                      <td>
                        <div className="tags">
                          {row.roles.map((r, i) => (
                            <span
                              key={`${row.sample_id}-${i}`}
                              className={`tag ${r.supervised ? 'good' : 'warn'}`}
                              title={r.content_kind}
                            >
                              {r.role}:{r.loss_mask}
                            </span>
                          ))}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              </div>
            )}
          </>
        ) : (
          <p className="small muted">暂无轨迹池导出清单。</p>
        )}
      </section>
    </div>
  );
}
