'use client';

import { useEffect, useState } from 'react';
import type { V2CalibrationLabel, V2CalibrationMeta, V2CalibrationSnapshot } from '@/lib/v2/types';

const RULE_OPTIONS = [
  { key: '__overall__', label: '整条综合判定' },
  { key: 'clear_lead_conclusion', label: '首句明确结论/行动' },
  { key: 'switch_condition_explained', label: '说明备选切换条件' },
  { key: 'bilingual_actionable', label: '中英对照直接可用' },
  { key: 'single_high_gain_question', label: '单问命中最高信息增益' },
  { key: 'honest_uncertainty_note', label: '过期/未知诚实降级' },
  { key: 'respects_constraints_no_fluff', label: '严守约束且零客套废话' },
];

interface Props {
  initialMeta: V2CalibrationMeta;
  initialLabels: V2CalibrationLabel[];
  initialSnapshots: V2CalibrationSnapshot[];
  initialSource: 'db' | 'snapshot';
  dbSchema: string | null;
  availableCases: { case_id: string; split: 'dev' | 'val'; title: string }[];
}

function pct(v: number | null | undefined): string {
  return typeof v === 'number' && Number.isFinite(v) ? `${(v * 100).toFixed(1)}%` : '—';
}

export function CalibrationClient({
  initialMeta,
  initialLabels,
  initialSnapshots,
  initialSource,
  dbSchema,
  availableCases,
}: Props) {
  const [meta, setMeta] = useState(initialMeta);
  const [labels, setLabels] = useState(initialLabels);
  const [snapshots, setSnapshots] = useState(initialSnapshots);
  const [source, setSource] = useState(initialSource);

  const defaultCase = availableCases[0] ?? { case_id: 'dev_hotel_time_flip_a', split: 'dev' as const, title: '' };
  const [caseId, setCaseId] = useState(defaultCase.case_id);
  const [split, setSplit] = useState<'dev' | 'val'>(defaultCase.split);
  const [ruleKey, setRuleKey] = useState('clear_lead_conclusion');
  const [judgePass, setJudgePass] = useState(true);
  const [expectedNote, setExpectedNote] = useState('');
  const [saving, setSaving] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  async function submitLabel(jtPass: boolean) {
    setSaving(true);
    setStatusMsg(null);
    setErrorMsg(null);
    try {
      const res = await fetch('/api/v2/calibration', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          case_id: caseId.trim(),
          split,
          rule_key: ruleKey,
          jt_pass: jtPass,
          judge_pass: judgePass,
          expected_note: expectedNote.trim(),
          sample_origin: 'jt_signed',
          source_ref: 'ui-calibration-panel',
        }),
      });
      const payload = await res.json();
      if (!res.ok) {
        setErrorMsg(payload.error || `提交失败 (${res.status})`);
        return;
      }
      if (payload.paused) {
        setStatusMsg('当前 LAB_CRON_PAUSED=1：已短路保护，未写入数据库。');
        return;
      }
      setMeta(payload.meta);
      setSource('db');
      setLabels((prev) => {
        const next = prev.filter((item) => item.label_id !== payload.label.label_id && !(item.case_id === payload.label.case_id && item.rule_key === payload.label.rule_key));
        return [payload.label, ...next];
      });
      if (payload.snapshot_id) {
        setSnapshots((prev) => [
          {
            snapshot_id: payload.snapshot_id,
            judge_id: payload.meta.judge_id,
            sample_size: payload.meta.sample_size,
            signed_sample_size: payload.meta.signed_sample_size ?? 0,
            demo_sample_size: payload.meta.demo_sample_size ?? 0,
            tpr: payload.meta.tpr,
            tnr: payload.meta.tnr,
            balanced_accuracy: payload.meta.balanced_accuracy ?? null,
            cohens_kappa: payload.meta.cohens_kappa ?? null,
            calibrated: payload.meta.calibrated,
            promotion_eligible: Boolean(payload.meta.promotion_eligible),
            blocking_reasons: payload.meta.blocking_reasons ?? [],
            per_rule: payload.meta.per_rule ?? {},
          },
          ...prev,
        ]);
      }
      setExpectedNote('');
      setStatusMsg(`已签字保存（${jtPass ? 'JT: Pass' : 'JT: Fail'}）并实时重算 TPR/TNR。`);
    } catch (err) {
      setErrorMsg(String((err as Error).message ?? err));
    } finally {
      setSaving(false);
    }
  }

  // Keyboard shortcuts: P = Pass, F = Fail when focus is not inside text input/textarea/select.
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const tag = target?.tagName?.toLowerCase();
      if (tag === 'input' || tag === 'textarea' || tag === 'select' || e.metaKey || e.ctrlKey || e.altKey) return;
      if (saving) return;
      if (e.key === 'p' || e.key === 'P') {
        e.preventDefault();
        void submitLabel(true);
      } else if (e.key === 'f' || e.key === 'F') {
        e.preventDefault();
        void submitLabel(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  });

  const badgeTone = source === 'db' ? 'good' : 'warn';
  const badgeText = source === 'db' ? `数据库实绩 · ${dbSchema || 'public'}` : '演示快照 · synthetic_demo（非真实签字）';

  return (
    <div className="v2-page">
      <header className="review-heading">
        <div>
          <span className={`tag ${badgeTone}`}>{badgeText}</span>
          <h1>裁判长黄金校准闭环（TPR / TNR 门禁）</h1>
          <div className="small muted">
            仅接受 <b>Dev / Val</b> 脱敏病例签字（<code>sealed_holdout</code> 物理禁入）。
            门槛：真实 JT 签字 <b>n ≥ {meta.thresholds?.min_samples ?? 50}</b>、<b>TPR ≥ {pct(meta.thresholds?.min_tpr ?? 0.85)}</b>、<b>TNR ≥ {pct(meta.thresholds?.min_tnr ?? 0.85)}</b>。
          </div>
        </div>
        <span className={`tag ${meta.calibrated ? 'good' : 'bad'}`}>
          {meta.calibrated ? '已校准 · 可放行' : '门禁阻断中'}
        </span>
      </header>

      <section className="card notice" role="status" style={{ marginBlock: '12px 16px' }}>
        <b>{meta.calibrated ? '校准通过：' : '门禁拦截：'}{meta.gate_note}</b>
        {meta.blocking_reasons && meta.blocking_reasons.length > 0 && (
          <div className="small" style={{ marginTop: 4 }}>
            阻断项：{meta.blocking_reasons.join(' · ')}
          </div>
        )}
      </section>

      <section className="v2-kpi-grid" aria-label="裁判校准核心指标">
        <div className={`v2-kpi ${meta.calibrated ? 'v2-kpi-primary' : ''}`}>
          <span>JT 签字样本 / 目标</span>
          <strong>{meta.signed_sample_size ?? 0} / {meta.target_golden_set}</strong>
          <small>当前总计 {meta.sample_size} 条（含演示 {meta.demo_sample_size ?? 0} 条）</small>
        </div>
        <div className="v2-kpi">
          <span>TPR（Sensitivity）</span>
          <strong>{pct(meta.tpr)}</strong>
          <small>门槛 ≥ {pct(meta.thresholds?.min_tpr ?? 0.85)}</small>
        </div>
        <div className="v2-kpi">
          <span>TNR（Specificity）</span>
          <strong>{pct(meta.tnr)}</strong>
          <small>门槛 ≥ {pct(meta.thresholds?.min_tnr ?? 0.85)}</small>
        </div>
        <div className="v2-kpi">
          <span>Balanced Accuracy</span>
          <strong>{pct(meta.balanced_accuracy)}</strong>
          <small>(TPR + TNR) / 2</small>
        </div>
        <div className="v2-kpi">
          <span>Cohen&apos;s Kappa</span>
          <strong>{typeof meta.cohens_kappa === 'number' ? meta.cohens_kappa.toFixed(4) : '—'}</strong>
          <small>剔除随机一致率后的对齐度</small>
        </div>
        <div className="v2-kpi">
          <span>Judgy 偏差校正 θ̂</span>
          <strong>
            {meta.judgy_correction?.status === 'ok' && typeof meta.judgy_correction.theta_hat === 'number'
              ? pct(meta.judgy_correction.theta_hat)
              : '仅报原始计数'}
          </strong>
          <small>
            {meta.judgy_correction?.status === 'ok'
              ? `95% CI [${pct(meta.judgy_correction.ci_low)}, ${pct(meta.judgy_correction.ci_high)}]`
              : meta.judgy_correction?.status === 'awaiting_independent_eval_set'
                ? '待传入独立待评集 p_obs（避免同集塌缩）'
                : (meta.judgy_correction?.status ?? 'insufficient_calibration_samples')}
          </small>
        </div>
        <div className="v2-kpi">
          <span>晋级门禁</span>
          <strong>{meta.promotion_eligible ? '放行' : '阻断'}</strong>
          <small>状态：{meta.status}</small>
        </div>
      </section>

      <div className="v2-two-col">
        <section className="card">
          <h2 style={{ marginTop: 0 }}>快速二元签字<span className="v2-kbd-hint">（快捷键 P / F）</span></h2>
          <div className="v2-form-grid">
            <label>
              <span className="small muted">选择病例（仅 Dev / Val）</span>
              <select
                value={caseId}
                onChange={(e) => {
                  const cid = e.target.value;
                  setCaseId(cid);
                  const found = availableCases.find((c) => c.case_id === cid);
                  if (found) setSplit(found.split);
                }}
              >
                {availableCases.map((c) => (
                  <option key={c.case_id} value={c.case_id}>[{c.split.toUpperCase()}] {c.case_id} — {c.title}</option>
                ))}
              </select>
            </label>
            <label>
              <span className="small muted">二元检查规则</span>
              <select value={ruleKey} onChange={(e) => setRuleKey(e.target.value)}>
                {RULE_OPTIONS.map((r) => (
                  <option key={r.key} value={r.key}>{r.label}</option>
                ))}
              </select>
            </label>
            <label>
              <span className="small muted">裁判当前判定</span>
              <select value={judgePass ? 'pass' : 'fail'} onChange={(e) => setJudgePass(e.target.value === 'pass')}>
                <option value="pass">Judge: Pass</option>
                <option value="fail">Judge: Fail</option>
              </select>
            </label>
            <label>
              <span className="small muted">一句期望（必填推荐，≤500 字）</span>
              <textarea
                rows={2}
                maxLength={500}
                value={expectedNote}
                onChange={(e) => setExpectedNote(e.target.value)}
                placeholder="例如：首句必须给出明确酒店推荐并说明 22:00 切换条件"
              />
            </label>
          </div>
          <div className="v2-decision-actions" style={{ marginTop: 12 }}>
            <button type="button" className="button v2-btn-pass" disabled={saving} onClick={() => void submitLabel(true)}>
              ✓ JT 判 Pass<span className="v2-kbd-hint"> (P)</span>
            </button>
            <button type="button" className="button v2-btn-fail" disabled={saving} onClick={() => void submitLabel(false)}>
              ✗ JT 判 Fail<span className="v2-kbd-hint"> (F)</span>
            </button>
            <span className="small muted">Split: <code>{split}</code></span>
          </div>
          {statusMsg && <p className="small v2-good-text">{statusMsg}</p>}
          {errorMsg && <p className="small v2-error-text">{errorMsg}</p>}
        </section>

        <section className="card">
          <h2 style={{ marginTop: 0 }}>混淆矩阵（JT 真值 × 裁判判定）</h2>
          <div className="v2-table-scroll">
          <table>
            <thead>
              <tr>
                <th></th>
                <th className="num">Judge: Pass</th>
                <th className="num">Judge: Fail</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td><b>JT: Pass</b></td>
                <td className="num"><span className="tag good">TP = {meta.tp ?? 0}</span></td>
                <td className="num"><span className="tag bad">FN = {meta.fn ?? 0}</span></td>
              </tr>
              <tr>
                <td><b>JT: Fail</b></td>
                <td className="num"><span className="tag warn">FP = {meta.fp ?? 0}</span></td>
                <td className="num"><span className="tag good">TN = {meta.tn ?? 0}</span></td>
              </tr>
            </tbody>
          </table>
          </div>
          <h3 style={{ margin: '14px 0 6px', fontSize: 14 }}>分规则 TPR / TNR 明细</h3>
          <div className="v2-table-scroll">
          <table>
            <thead>
              <tr>
                <th>规则</th>
                <th className="num">n</th>
                <th className="num">TPR</th>
                <th className="num">TNR</th>
                <th className="num">Kappa</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(meta.per_rule ?? {}).map(([key, st]) => (
                <tr key={key}>
                  <td className="small">{st.label || key}</td>
                  <td className="num">{st.n}</td>
                  <td className="num">{pct(st.tpr)}</td>
                  <td className="num">{pct(st.tnr)}</td>
                  <td className="num">{typeof st.cohens_kappa === 'number' ? st.cohens_kappa.toFixed(2) : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        </section>
      </div>

      <section className="card" style={{ marginTop: 16 }}>
        <h2 style={{ marginTop: 0 }}>黄金标注记录（{labels.length} 条）</h2>
        <div className="v2-table-scroll">
        <table>
          <thead>
            <tr>
              <th>病例</th>
              <th>Split</th>
              <th>规则</th>
              <th>JT</th>
              <th>Judge</th>
              <th>来源</th>
              <th>一句期望</th>
            </tr>
          </thead>
          <tbody>
            {labels.map((row) => (
              <tr key={row.label_id}>
                <td><code>{row.case_id}</code></td>
                <td><span className="tag">{row.split.toUpperCase()}</span></td>
                <td className="small">{row.rule_key}</td>
                <td><span className={`tag ${row.jt_pass ? 'good' : 'bad'}`}>{row.jt_pass ? 'Pass' : 'Fail'}</span></td>
                <td><span className={`tag ${row.judge_pass ? 'good' : 'bad'}`}>{row.judge_pass ? 'Pass' : 'Fail'}</span></td>
                <td>
                  <span className={`tag ${row.sample_origin === 'jt_signed' ? 'good' : 'warn'}`}>
                    {row.sample_origin === 'jt_signed'
                      ? 'JT 签字'
                      : row.sample_origin === 'synthetic_demo'
                        ? 'synthetic_demo'
                        : 'unspecified（阻断）'}
                  </span>
                </td>
                <td className="small muted">{row.expected_note || '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      </section>

      {snapshots.length > 0 && (
        <section className="card" style={{ marginTop: 16 }}>
          <h2 style={{ marginTop: 0 }}>历史校准快照（DB 审计轨迹）</h2>
          <div className="v2-table-scroll">
          <table>
            <thead>
              <tr>
                <th>快照 ID</th>
                <th className="num">n / 签字</th>
                <th className="num">TPR</th>
                <th className="num">TNR</th>
                <th className="num">Kappa</th>
                <th>门禁</th>
              </tr>
            </thead>
            <tbody>
              {snapshots.map((s) => (
                <tr key={s.snapshot_id}>
                  <td><code>{s.snapshot_id}</code></td>
                  <td className="num">{s.sample_size} / {s.signed_sample_size}</td>
                  <td className="num">{pct(s.tpr)}</td>
                  <td className="num">{pct(s.tnr)}</td>
                  <td className="num">{typeof s.cohens_kappa === 'number' ? s.cohens_kappa.toFixed(4) : '—'}</td>
                  <td><span className={`tag ${s.calibrated ? 'good' : 'warn'}`}>{s.calibrated ? '通过' : '阻断'}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        </section>
      )}
    </div>
  );
}
