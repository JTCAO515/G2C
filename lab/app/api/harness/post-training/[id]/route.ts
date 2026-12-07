import { isSignedIn } from '@/lib/auth';
import { harnessMap } from '@/lib/harness-map';
import { POST_TRAINING_SOURCES, postTrainingEvidence, readPostTraining } from '@/lib/post-training';

export const dynamic = 'force-dynamic';

export async function GET(request: Request, { params }: { params: Promise<{ id: string }> }) {
  if (!(await isSignedIn())) return new Response('unauthorized', { status: 401 });
  const { id } = await params;
  const job = await readPostTraining(id);
  if (!job) return new Response('not found', { status: 404 });
  const { matrix, benchmark, transfer, decision } = await postTrainingEvidence(job);
  const url = new URL(request.url);
  const structured = url.searchParams.get('format') === 'json';
  const report = {
    version: 1, method: 'evidence-conditioned-harness-rule-distillation',
    status: job.stage, evidenceMode: job.fake ? 'fake' : 'real', sourceCommit: job.sourceCommit,
    sourceExperiment: job.sourceId, targetFile: harnessMap.prompt_file, teacher: job.teacher,
    artifact: job.artifact, independentReview: job.review, holdoutFingerprint: job.holdoutFingerprint,
    holdoutCount: job.holdout.length, holdoutRoundCount: matrix?.rounds.length ?? 0,
    holdoutIds: matrix?.state === 'done' ? job.holdout.map((question) => question.id) : undefined,
    training: job.training, benchmark, transfer, decision, productValidation: 'unrun', error: job.error, references: POST_TRAINING_SOURCES,
  };
  const body = structured ? JSON.stringify(report, null, 2) : [
    '# G2C Harness 后训练技术报告',
    `- 来源提交：${report.sourceCommit}；目标文件：\`${report.targetFile}\`。`,
    `- 运行模式：${report.evidenceMode}；状态：${report.status}；教练：${report.teacher}。`,
    `- 开发题 ${job.training.length} 道，独立留出题 ${report.holdoutCount} 道，已执行 ${report.holdoutRoundCount} 轮。留出集指纹 ${report.holdoutFingerprint}。`,
    '', '## 建议的规则', job.artifact ? [
      job.artifact.title, job.artifact.rationale, '',
      `块：${job.artifact.change.block}，方式：${job.artifact.change.kind}`,
      '', job.artifact.change.new_text ?? '', '', `复验：${job.artifact.verification}`,
    ].join('\n') : '尚无规则产物。',
    '', '## 独立评审', job.review ? `${job.review.model} · ${job.review.verdict} · ${job.review.finding} · ${job.review.risks}` : '待评审。',
    '', '## 留出结论', `规则迁移判定：${decision}。需要全部模型完整配对、至少两个模型支持提高，且各模型通过准确性和错误护栏。`,
    ...transfer.map((model) => `- ${model.model} · 配对 ${model.paired} · 质量分差 ${model.quality?.mean.toFixed(2) ?? '—'} · 精度 ${model.accuracyDelta?.toFixed(2) ?? '—'} · 错误 ${model.baselineErrors} → ${model.candidateErrors}`),
    ...(matrix ? [`- [三模型留出对照及指标证据](${url.origin}/harness/compare/${matrix.id})`] : []),
    '', '## 训练轨迹与复现',
    ...job.training.map((sample) => `- ${sample.id} ${sample.model} · 对照 +${sample.delta.toFixed(1)} · [原答和共同裁判](${url.origin}/rounds/${sample.roundId}?reveal=1)`),
    '- 读取当前 G2C AGENTS.md 和目标文件，核对基线。把对照结果带到实际工具调用、事实注入和产品流程回归，记录通过、失败与未运行项。',
    '', '## 研究参考', ...POST_TRAINING_SOURCES.map((source) => `- [${source.title}](${source.url})`),
  ].join('\n');
  return new Response(body, { headers: {
    'content-type': structured ? 'application/json; charset=utf-8' : 'text/markdown; charset=utf-8',
    'cache-control': 'no-store',
  } });
}
