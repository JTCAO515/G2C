import Link from 'next/link';
import { notFound } from 'next/navigation';
import { MATRIX_SOURCES } from '@/lib/matrix';
import { postTrainingEvidence, readPostTraining } from '@/lib/post-training';
import { MatrixRefresh } from '../../../../matrix-refresh';
import { fmt } from '../../../../ui';

const STAGES = {
  prepared: '待提炼', distilling: '正在提炼和评审', needs_revision: '评审待修订',
  holdout: '已进入留出验证', failed: '流程未完成',
};

export default async function PostTrainingReport({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const job = await readPostTraining(id);
  if (!job) notFound();
  const { matrix, mode, transfer, decision } = await postTrainingEvidence(job);
  return (
    <>
      {(job.stage === 'prepared' || job.stage === 'distilling' || ['queued', 'running'].includes(matrix?.state ?? '')) && <MatrixRefresh />}
      <p className="small"><Link href="/harness/post-training">← Harness 后训练</Link></p>
      <h1>{job.artifact?.title ?? 'Harness 后训练报告'}</h1>
      <div className="card">
        <div className="actions">
          <span className="tag">{STAGES[job.stage]}</span>
          <span className={`tag ${mode === 'real' ? 'accent' : 'warn'}`}>{MATRIX_SOURCES[mode]}</span>
          <Link href={`/harness/compare/${job.sourceId}`}>源实验</Link>
          <a href={`/api/harness/post-training/${id}`}>Markdown 报告</a>
          <a href={`/api/harness/post-training/${id}?format=json`}>JSON 报告</a>
        </div>
        <p>仓库提示词 {job.sourceCommit.slice(0, 8)} · 教练 {job.teacher} · 开发题 {job.training.length} · 留出题 {job.holdout.length}</p>
        <p className="small muted">留出集指纹 <code>{job.holdoutFingerprint.slice(0, 16)}</code> · 题目在提炼开始前冻结</p>
        {job.error && <p className="notice">{job.error}</p>}
      </div>
      {job.artifact && <section className="card matrix-example">
        <h2>提炼出的单条规则</h2>
        <p>{job.artifact.rationale}</p>
        <div className="small muted">{job.artifact.change.block} · {job.artifact.change.kind === 'prompt_append' ? '追加' : '替换整块'}</div>
        <pre className="prompt">{job.artifact.change.new_text}</pre>
        <p className="small">验收 {job.artifact.verification}</p>
      </section>}
      {job.review && <section className="card matrix-example">
        <h2>独立评委审查</h2>
        <div className="small muted">{job.review.model} · {job.review.verdict === 'approve' ? '批准进入实验' : '待复核'}</div>
        <p>{job.review.finding}</p><p className="small muted">{job.review.risks}</p>
      </section>}
      <h2>留出结果</h2>
      {matrix ? <div className="card">
        <Link href={`/harness/compare/${matrix.id}`}>查看三模型留出对照 · {matrix.rounds.length}/{matrix.repeats} 轮</Link>
        {matrix.message && <p className="small muted">{matrix.message}</p>}
        <p className="small muted">{({
          pending: '等待留出题的完整对照。',
          fake: '假模型用于验证流程，真实迁移结论待测。',
          supported: '留出题支持规则在至少两个模型上迁移，可进入 G2C 复验。',
          regression: '至少一个模型出现回退，暂不采用。',
          inconclusive: '当前证据不足以确认跨模型迁移。',
        } as Record<string, string>)[decision]}</p>
        <table>
          <thead><tr><th>模型</th><th>配对题</th><th>质量差／95% 区间</th><th>准确性差</th><th>错误 基线→规则</th></tr></thead>
          <tbody>{transfer.map((row) => <tr key={row.model}>
            <td>{row.model}</td><td>{row.paired}</td>
            <td>{row.quality ? `${fmt(row.quality.mean, 1)}（${fmt(row.quality.low, 1)} 到 ${fmt(row.quality.high, 1)}）` : '—'}</td>
            <td>{fmt(row.accuracyDelta, 2)}</td><td>{row.baselineErrors} → {row.candidateErrors}</td>
          </tr>)}</tbody>
        </table>
      </div> : <p className="small muted">评委批准后排入留出实验。</p>}
      <h2>提炼证据</h2>
      <ul className="small">{job.training.map((item) => (
        <li key={item.id}><Link href={`/rounds/${item.roundId}?reveal=1`}>{item.question.join(' → ')}</Link> · {item.model} · +{fmt(item.delta, 1)} 分
          {job.artifact?.evidenceIds.includes(item.id) ? ' · 规则引用' : ''}</li>
      ))}</ul>
    </>
  );
}
