import { isSignedIn } from '@/lib/auth';
import { harnessMap } from '@/lib/harness';
import { benchmarkConclusion, matrixEvidence, MATRIX_SOURCES, matrixVerdict, readMatrix } from '@/lib/matrix';

export const dynamic = 'force-dynamic';

export async function GET(request: Request, { params }: { params: Promise<{ id: string }> }) {
  if (!(await isSignedIn())) return new Response('unauthorized', { status: 401 });
  const { id } = await params;
  const matrix = await readMatrix(id);
  if (!matrix) return new Response('not found', { status: 404 });
  const evidence = await matrixEvidence(matrix);
  const { rounds, answers, pairs, anchorModel } = evidence;
  const conclusion = benchmarkConclusion(matrix, evidence);
  const observations = matrix.cells.map((cell) => {
    const comparison = pairs.find((pair) => pair.cell_id === cell.id && pair.kind === 'harness');
    const modelComparison = pairs.find((pair) => pair.cell_id === cell.id && pair.kind === 'model');
    return { ...cell, comparison, modelComparison, verdict: matrixVerdict(matrix, comparison, cell.variant === 'base') };
  });
  const url = new URL(request.url);
  const structured = url.searchParams.get('format') === 'json';
  const verification = [
    '读取当前 G2C AGENTS.md、目标文件和提示词块。记录实际基线提交，核对下面的改动是否仍适用。',
    '按模型先复现本题，再补同类、近似反例和关键事实缺失题。对照原答、共同裁判分差、准确性、输出结构和代码红线。',
    '该报告覆盖指定题和参测型号。标出当前仍缺的 G2C 工具、产品链路和其他题型复验。',
  ];
  const body = structured ? JSON.stringify({
    version: 1,
    reportId: id,
    repository: 'JTCAO515/G2C',
    targetFiles: [harnessMap.prompt_file],
    matrix,
    evidenceMode: evidence.mode,
    rounds,
    answers,
    historyAnswers: evidence.historyAnswers.length > answers.length ? evidence.historyAnswers : undefined,
    observations,
    crossModelAnchor: anchorModel,
    conclusion,
    verification,
    productValidation: 'unrun',
  }, null, 2) : [
    '# G2C Harness 同题实测交接',
    `- 实验编号：${id} · 状态 ${matrix.state} · 数据 ${MATRIX_SOURCES[evidence.mode]}`,
    `- 问题：${matrix.question.turns.join(' → ')}`,
    `- 要解决的问题：${matrix.hypothesis}`,
    `- 目标文件：\`${harnessMap.prompt_file}\`。快照 ${matrix.sourceCommit}，实际实验基线 ${matrix.variants[0].promptId}。`,
    `- 验收：${matrix.repeats} 轮有效配对，至少 +${matrix.minimumDelta} 分，准确性下降不超过 0.1 分，无红线且胜多于负。`,
    '',
    '## 实测差异',
    `跨模型列均按相同改法与 ${anchorModel} 比较。`,
    ...observations.map((item) =>
      `- ${item.model} · ${matrix.variants.find((variant) => variant.key === item.variant)?.title} · 有效 ${item.comparison?.n ?? 0} 轮 · 分差 ${item.comparison?.mean_delta ?? '—'} · 跨模型差 ${item.modelComparison?.mean_delta ?? '—'} · 准确性差 ${item.comparison?.accuracy_delta ?? '—'} · ${item.verdict}`),
    '',
    '## 每条改动的原文',
    ...matrix.variants.filter((variant) => variant.change).flatMap((variant) => [
      `### ${variant.title}`,
      `修改 ${variant.change?.block}：${variant.change?.kind === 'prompt_append' ? '追加' : '替换'}`,
      '', '改前', '', variant.before ?? '—', '', '改动', '', variant.change?.new_text ?? '—',
    ]),
    '',
    '## 原答和裁判证据',
    ...matrix.rounds.map((id) => `- [${id}](${url.origin}/rounds/${id}?reveal=1) · ${MATRIX_SOURCES[rounds.find((round) => round.id === id)?.data_mode ?? 'unknown']}`),
    '',
    '## 给 Codex / Claude Code 的复验说明',
    ...verification.map((line) => `- ${line}`),
    ...(conclusion ? ['', '## 选型状态', conclusion.winner ? `推荐 ${conclusion.winner.cell.name}` : '暂无最终推荐。'] : []),
  ].join('\n');
  return new Response(body, {
    headers: { 'content-type': structured ? 'application/json; charset=utf-8' : 'text/markdown; charset=utf-8', 'cache-control': 'no-store' },
  });
}
