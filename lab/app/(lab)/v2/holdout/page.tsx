import { loadV2Overview } from '@/lib/v2/repository';
import { HARD_CHECK_LABELS, formatSourceBadge, isHoldoutLeakFree } from '@/lib/v2/scoring';
import { fmt } from '@/app/ui';

export default async function V2HoldoutPage() {
  const { holdoutSource, dbSchema, snapshot, holdoutGates } = await loadV2Overview();
  const badge = formatSourceBadge(holdoutSource, dbSchema);
  const primaryGate = holdoutGates.find((g) => g.candidate_id === snapshot.primary_candidate_id) ?? holdoutGates[0];
  const iso = snapshot.isolation;
  const isoOk = isHoldoutLeakFree(iso);

  return (
    <div className="v2-page">
      <header className="review-heading">
        <div>
          <span className={`tag ${badge.tone}`}>{badge.label}</span>
          <h1>Sealed Holdout 防泄露盲测门禁</h1>
          <div className="small muted">
            <b>物理盲墙策略：</b>本页与后端 API <b>严禁渲染或返回</b>任何封存盲测题面、多轮对话或单题错误细节；仅呈现脱敏汇总指标与哈希防污染校验。
          </div>
        </div>
        <span className={`tag ${isoOk ? 'good' : 'bad'}`}>
          {isoOk ? '零泄露校验通过' : '发现跨集污染风险'}
        </span>
      </header>

      <section className="card" style={{ marginBlock: 16 }}>
        <h2 style={{ marginTop: 0 }}>三集防污染隔离校验（ID / 归一化文本哈希 / 零 PII）</h2>
        <div className="v2-table-scroll">
        <table>
          <thead>
            <tr>
              <th>检查项</th>
              <th>结果</th>
              <th>详情</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>Dev ∩ Sealed Holdout / Val ∩ Sealed Holdout ID 交集</td>
              <td><span className={`tag ${iso.cross_split_id_leaks.length === 0 ? 'good' : 'bad'}`}>{iso.cross_split_id_leaks.length === 0 ? '0 泄露' : '告警'}</span></td>
              <td className="small muted">共校验 {Object.values(iso.counts).reduce((a, b) => a + b, 0)} 条合成病例</td>
            </tr>
            <tr>
              <td>跨集归一化文本 SHA-256 指纹交集</td>
              <td><span className={`tag ${iso.cross_split_text_leaks.length === 0 ? 'good' : 'bad'}`}>{iso.cross_split_text_leaks.length === 0 ? '0 重复' : '告警'}</span></td>
              <td className="small muted">自动去标点、大小写折叠后计算哈希</td>
            </tr>
            <tr>
              <td>题集内重复 ID</td>
              <td><span className={`tag ${iso.duplicate_ids.length === 0 ? 'good' : 'bad'}`}>{iso.duplicate_ids.length === 0 ? '0 重复' : '告警'}</span></td>
              <td className="small muted">每个病例全局唯一 ID</td>
            </tr>
            <tr>
              <td>PII 卫生扫描（手机号/邮箱/身份证）</td>
              <td><span className={`tag ${iso.pii_warnings.length === 0 ? 'good' : 'bad'}`}>{iso.pii_warnings.length === 0 ? '零 PII' : '告警'}</span></td>
              <td className="small muted">仅使用合成夹具数据</td>
            </tr>
            {(['dev', 'val', 'sealed_holdout'] as const).map((split) => (
              <tr key={split}>
                <td><code>{split}</code> 题集哈希（{iso.counts[split] ?? 0} 题）</td>
                <td><span className="tag accent">已锁定</span></td>
                <td><code className="small">{iso.dataset_hashes[split] ?? '—'}</code></td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      </section>

      <section className="card">
        <h2 style={{ marginTop: 0 }}>脱敏盲测门禁记录（不含任何题面与错误明细）</h2>
        <div className="v2-table-scroll">
        <table>
          <thead>
            <tr>
              <th>候选配置</th>
              <th className="num">通过数</th>
              <th className="num">65/35 混合分</th>
              <th className="num">硬断言 (65%)</th>
              <th className="num">二元裁判 (35%)</th>
              <th className="num">pass^k</th>
              <th className="num">红线否决</th>
              <th>工程硬门禁</th>
              <th>晋级资格</th>
            </tr>
          </thead>
          <tbody>
            {holdoutGates.map((g) => (
              <tr key={`${g.candidate_id}-${g.dataset_sha256}`}>
                <td><code>{g.candidate_id}</code></td>
                <td className="num">{g.passed_count}/{g.case_count}</td>
                <td className="num"><b>{fmt(g.hybrid_score, 1)}</b></td>
                <td className="num">{fmt(g.hard_score, 1)}</td>
                <td className="num">{fmt(g.rubric_score, 1)}</td>
                <td className="num">{fmt(g.pass_pow_k * 100, 0)}%</td>
                <td className="num">
                  {g.redline_veto_count > 0 ? <span className="tag bad">{g.redline_veto_count}</span> : <span className="tag good">0</span>}
                </td>
                <td>
                  <span className={`tag ${g.gate_passed ? 'good' : 'bad'}`}>
                    {g.gate_passed ? 'PASS' : 'BLOCKED'}
                  </span>
                </td>
                <td>
                  <span className={`tag ${g.promotion_eligible ? 'good' : 'warn'}`}>
                    {g.promotion_eligible ? '可晋级' : g.rubric_calibrated ? '未达标' : '待 JT 黄金校准'}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>

        <div className="small muted" style={{ marginTop: 12 }}>
          <div>聚合硬断言维度（主候选 <code>{primaryGate?.candidate_id ?? '—'}</code>）：</div>
          <div className="v2-pill-grid" style={{ marginTop: 6 }}>
            {Object.entries(primaryGate?.hard_breakdown ?? {}).map(([k, v]) => (
              <span key={k} className="tag">{HARD_CHECK_LABELS[k] ?? k}: <b>{fmt(v, 0)}%</b></span>
            ))}
          </div>
        </div>
      </section>
    </div>
  );
}
