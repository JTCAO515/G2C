import Link from 'next/link';
import { recentMatrices } from '@/lib/matrix';
import { ANSWER_MODELS, DEEPSEEK_FLASH } from '@/lib/model-policy';
import { available } from '@/lib/models';
import { eligibleSource, listPostTraining, POST_TRAINING_SOURCES } from '@/lib/post-training';
import { createPostTraining } from '../../../actions';
import { when } from '../../../ui';

export default async function PostTrainingPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const [params, matrices, jobs] = await Promise.all([searchParams, recentMatrices(), listPostTraining()]);
  const eligible = await Promise.all(matrices.map(eligibleSource));
  const sources = matrices.filter((_, index) => eligible[index]);
  return (
    <>
      <p className="small"><Link href="/harness">← Harness 实验</Link></p>
      <h1>Harness 后训练</h1>
      <p className="muted">从共同裁判评分的同题好坏轨迹提炼一条可迁移的提示词规则。独立评委审证据和边界，通过后由三款模型在留出题上对照。</p>
      {params.error && <div className="notice" role="alert">{params.error}</div>}
      <form action={createPostTraining} className="card grid">
        <label className="field">已完成的源实验<select name="source_id" defaultValue={sources[0]?.id ?? ''} required>
          <option value="" disabled>选择已完成的三模型专项</option>
          {sources.map((source) => <option key={source.id} value={source.id}>{source.hypothesis} · {source.repeats} 道</option>)}
        </select></label>
        <label className="field">提炼规则的模型<select name="teacher" defaultValue={DEEPSEEK_FLASH} required>
          {ANSWER_MODELS.map((model) => <option key={model} value={model} disabled={!available(model)}>{model}</option>)}
        </select></label>
        <div className="actions">
          <button className="primary" disabled={!sources.length}>提炼规则并准备留出验证</button>
          {!sources.length && <Link href="/harness/compare">查看源实验进度</Link>}
        </div>
        <p className="small muted">先封存 12 道留出题，并排除源实验题、同系列题和高相似题。提炼与评审的模型只看到开发题。</p>
      </form>
      <h2>后训练报告</h2>
      {jobs.length ? <ul className="workbench-list">
        {jobs.map((job) => <li key={job.id}>
          <span className="small muted">{when(job.createdAt)}</span>
          <Link href={`/harness/post-training/${job.id}`}>{job.artifact?.title ?? 'Harness 规则提炼'}</Link>
          <span className="small muted">{job.training.length} 道开发题 · {job.holdout.length} 道留出题</span>
        </li>)}
      </ul> : <p className="small muted">暂无后训练报告。</p>}
      <h2>研究参考</h2>
      <ul className="small">{POST_TRAINING_SOURCES.map((source) => <li key={source.url}>
        <a href={source.url} target="_blank" rel="noreferrer">{source.title}</a>
      </li>)}</ul>
    </>
  );
}
