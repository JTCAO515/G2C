import Link from 'next/link';
import { loadV2Overview } from '@/lib/v2/repository';
import { formatSourceBadge } from '@/lib/v2/scoring';
import { fmt } from '@/app/ui';

export default async function V2RunsPage({ searchParams }: { searchParams: Promise<{ split?: string; candidate?: string }> }) {
  const params = await searchParams;
  const splitFilter = params.split === 'dev' || params.split === 'val' ? params.split : 'all';
  const candidateFilter = params.candidate?.trim() || 'all';

  const { runsSource, dbSchema, runs } = await loadV2Overview();
  const badge = formatSourceBadge(runsSource, dbSchema);
  const candidates = [...new Set(runs.map((r) => r.candidate_id))];
  const filtered = runs.filter((r) =>
    r.split !== 'sealed_holdout'
    && (splitFilter === 'all' || r.split === splitFilter)
    && (candidateFilter === 'all' || r.candidate_id === candidateFilter),
  );

  return (
    <div className="v2-page">
      <header className="review-heading">
        <div>
          <span className={`tag ${badge.tone}`}>{badge.label}</span>
          <h1>Layer 0 沙盒回放列表</h1>
          <div className="small muted">
            仅展示 <b>Dev / Val</b> 可检验回放记录；<b>Sealed Holdout</b> 题面与错误明细受盲墙保护，请前往 <Link href="/v2/holdout">盲测门禁页</Link> 查看脱敏汇总。
          </div>
        </div>
        <div className="actions">
          <Link className="button" href="/v2/runs" aria-current={splitFilter === 'all' ? 'page' : undefined}>全部</Link>
          <Link className="button" href="/v2/runs?split=dev" aria-current={splitFilter === 'dev' ? 'page' : undefined}>Dev</Link>
          <Link className="button" href="/v2/runs?split=val" aria-current={splitFilter === 'val' ? 'page' : undefined}>Val</Link>
        </div>
      </header>

      <div className="actions v2-filter-row" style={{ marginBlock: '10px 14px' }}>
        <span className="small muted">候选筛选：</span>
        <Link className="button small" href={`/v2/runs${splitFilter !== 'all' ? `?split=${splitFilter}` : ''}`} aria-current={candidateFilter === 'all' ? 'page' : undefined}>全部候选</Link>
        {candidates.map((cid) => (
          <Link
            key={cid}
            className="button small"
            href={`/v2/runs?${new URLSearchParams({ ...(splitFilter !== 'all' ? { split: splitFilter } : {}), candidate: cid }).toString()}`}
            aria-current={candidateFilter === cid ? 'page' : undefined}
          >
            {cid}
          </Link>
        ))}
      </div>

      <section className="card">
        <div className="v2-table-scroll">
        <table>
          <thead>
            <tr>
              <th>Run ID</th>
              <th>Split</th>
              <th>候选配置</th>
              <th className="num">通过题数</th>
              <th className="num">65/35 混合分</th>
              <th className="num">硬断言</th>
              <th className="num">二元裁判</th>
              <th className="num">pass^k</th>
              <th className="num">红线否决</th>
              <th className="num">延迟 / 成本</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((run) => (
              <tr key={run.run_id}>
                <td><code>{run.run_id}</code></td>
                <td><span className="tag">{run.split.toUpperCase()}</span></td>
                <td>
                  <b>{run.candidate_label}</b>
                  <div className="small muted">{run.prompt_chars} 字符 · {run.harness_version}</div>
                </td>
                <td className="num">{run.summary.passed_count}/{run.summary.case_count}</td>
                <td className="num"><b>{fmt(run.summary.hybrid_score, 1)}</b></td>
                <td className="num">{fmt(run.summary.hard_score, 1)}</td>
                <td className="num">{fmt(run.summary.rubric_score, 1)}</td>
                <td className="num">{fmt(run.summary.pass_pow_k * 100, 0)}%</td>
                <td className="num">
                  {run.summary.redline_veto_count > 0
                    ? <span className="tag bad">{run.summary.redline_veto_count}</span>
                    : <span className="tag good">0</span>}
                </td>
                <td className="num">{run.summary.avg_latency_ms} ms / ¥{fmt(run.summary.est_cost_cny, 4)}</td>
                <td><Link href={`/v2/runs/${run.run_id}`}>多轮明细 →</Link></td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      </section>
    </div>
  );
}
