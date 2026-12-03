import Link from 'next/link';
import { notFound } from 'next/navigation';
import { benchmarkConclusion, matrixEvidence, matrixVerdict, readMatrix } from '@/lib/matrix';
import { costCny } from '@/lib/pricing';
import { thinkingMode } from '@/lib/providers';
import { runMatrixNow } from '../../../../actions';
import { MatrixRefresh } from '../../../../matrix-refresh';
import { AppReply } from '../../../../app-reply';
import { fmt } from '../../../../ui';

const STATUS = {
  queued: '排队中', running: '实测中', done: '已结束', blocked: '暂不能运行', unknown: '上一轮结果未知',
};

export default async function MatrixReport({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const matrix = await readMatrix(id);
  if (!matrix) notFound();
  const evidence = await matrixEvidence(matrix);
  const { rounds, answers, pairs, anchorModel } = evidence;
  const conclusion = benchmarkConclusion(matrix, evidence);
  const observed = new Map(pairs.map((pair) => [`${pair.cell_id}/${pair.kind}`, pair]));
  const byModel = [...new Set(matrix.cells.map((cell) => cell.model))];
  const finished = rounds.filter((round) => round.status === 'matrix_done' || round.status === 'matrix_failed').length;
  const mayRun = matrix.state === 'queued' || matrix.state === 'blocked';
  return (
    <>
      {['queued', 'running'].includes(matrix.state) && <MatrixRefresh />}
      <p className="small"><Link href="/harness/compare">← 跨模型实验</Link></p>
      <h1>同题 Harness 实测报告</h1>
      <div className="card">
        <strong>{matrix.hypothesis}</strong>
        <p>{matrix.suite ? `固定题集 ${matrix.suite.questions.length} 道，中英和多轮分布已固定，提示词快照 ${matrix.sourceCommit.slice(0, 8)}。` : matrix.question.turns.join(' → ')}</p>
        <div className="actions">
          <span className="tag">{STATUS[matrix.state]} · {finished}/{matrix.repeats} 轮</span>
          <span className={`tag ${matrix.fake ? 'warn' : 'accent'}`}>{matrix.fake ? '假模型' : '真模型实验'}</span>
          {mayRun && <form action={runMatrixNow}>
            <input type="hidden" name="id" value={id} /><button type="submit" className="primary">运行下一轮</button>
          </form>}
          <a href={`/api/harness/compare/${id}`}>编码代理报告</a>
          <a href={`/api/harness/compare/${id}?format=json`}>JSON</a>
        </div>
        {matrix.message && <p className="small muted" role="status">{matrix.message}</p>}
        <p className="small muted">改善门槛 +{matrix.minimumDelta} 分，同时要求准确性平均下降不超过 0.1 分且无红线失败。结论覆盖本题和参测型号。</p>
      </div>

      {conclusion && <section className="matrix-summary">
        <h2>选型结论</h2>
        <p className="small muted">
          综合分为质量 75%、成功率 20%、响应 3%、费用 2%。质量优先准确性，配对至少要两位共同裁判。
          共同裁判对准确性均分达到 3/4 的回答计入「评委判准确」。
        </p>
        <p>
          {conclusion.winner ? `本轮推荐：${conclusion.winner.cell.name} · ${fmt(conclusion.winner.score, 1)} 分`
            : matrix.state === 'done' ? '可比样本或护栏未全部通过，暂无最终推荐。' : '评测进行中，数据覆盖后再判定。'}
        </p>
        <table>
          <thead><tr><th>配置</th><th className="num">完整配对</th><th className="num">质量分</th><th className="num">评委判准确</th>
            <th className="num">错误率</th><th className="num">完成 P95</th><th className="num">单次费用</th><th className="num">综合分</th></tr></thead>
          <tbody>{conclusion.rows.map((row) => (
            <tr key={row.cell.id}>
              <td>{row.cell.name} · {matrix.variants.find((variant) => variant.key === row.cell.variant)?.title}</td>
              <td className="num">{row.paired}/{matrix.repeats}</td><td className="num">{fmt(row.quality, 1)}</td>
              <td className="num">{row.accuracy === null ? '—' : `${fmt(row.accuracy * 100, 1)}%`}</td>
              <td className="num">{row.errorRate === null ? '—' : `${fmt(row.errorRate * 100, 1)}%`}</td>
              <td className="num">{row.turn === null ? '—' : `${fmt(row.turn / 1000, 1)} 秒`}</td>
              <td className="num">{row.cost === null ? '—' : `¥${row.cost.toFixed(4)}`}</td>
              <td className="num">{row.disqualified ? '未过护栏' : fmt(row.score, 1)}</td>
            </tr>
          ))}</tbody>
        </table>
      </section>}

      <h2>各模型实测</h2>
      <p className="small muted">同模型分差测改法带来的变化。跨模型分差使用相同改法，并和 {anchorModel} 的共同裁判分对照。</p>
      <div className="matrix-summary">
        <table>
          <thead><tr><th>模型</th><th>Harness</th><th className="num">有效配对</th><th className="num">同模型分差</th><th className="num">跨模型分差</th><th className="num">准确性差</th><th className="num">胜 / 负</th><th className="num">平均耗时</th><th className="num">平均费用</th><th>结论</th></tr></thead>
          <tbody>
            {matrix.cells.map((cell) => {
              const variant = matrix.variants.find((arm) => arm.key === cell.variant);
              const stats = observed.get(`${cell.id}/harness`);
              const modelStats = observed.get(`${cell.id}/model`);
              const replies = answers.filter((answer) => answer.contestant_id === cell.id && !answer.error);
              const timings = replies.flatMap((answer) => answer.turn_ms === null ? [] : [answer.turn_ms]);
              const costs = replies.flatMap((answer) => {
                if (answer.input_tokens === null || answer.output_tokens === null) return [];
                const price = costCny(cell.model, answer.input_tokens, answer.output_tokens, answer.cached_tokens ?? 0);
                return price === null ? [] : [price / (answer.turns ?? matrix.question.turns.length)];
              });
              const mean = (values: number[]) => values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null;
              const speed = mean(timings);
              const cost = mean(costs);
              return (
                <tr key={cell.id}>
                  <td>{cell.name}<div className="small muted">{cell.depth ? thinkingMode(cell.model, cell.depth !== 'off', cell.depth) : '供应商默认'}</div></td>
                  <td>{variant?.title}</td>
                  <td className="num">{stats?.n ?? 0}/{matrix.repeats}</td>
                  <td className="num">{cell.variant === 'base' ? '—' : fmt(stats?.mean_delta, 1)}</td>
                  <td className="num">{cell.model === anchorModel ? '对照' : fmt(modelStats?.mean_delta, 1)}
                    {cell.model !== anchorModel && modelStats && <div className="small muted">{modelStats.n} 轮</div>}</td>
                  <td className="num">{cell.variant === 'base' ? '—' : fmt(stats?.accuracy_delta, 2)}</td>
                  <td className="num">{stats ? `${stats.wins} / ${stats.losses}` : '—'}</td>
                  <td className="num">{speed === null ? '—' : `${fmt(speed / 1000, 1)} 秒`}</td>
                  <td className="num">{cost === null ? '—' : `¥${cost.toFixed(4)}`}</td>
                  <td>{matrixVerdict(matrix, stats, cell.variant === 'base')}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {matrix.rounds.map((roundId, index) => {
        const testedQuestion = matrix.suite?.questions[index] ?? matrix.question;
        const round = rounds.find((item) => item.id === roundId);
        return (
          <section className="matrix-example" key={roundId}>
            <h2>第 {index + 1} 轮原答</h2>
            {matrix.suite && <p className="small">{testedQuestion.turns.join(' → ')}</p>}
            {round && <Link href={`/rounds/${roundId}?reveal=1`}>打开完整问答和裁判理由</Link>}
            {round?.error && <p className="notice">{round.error}</p>}
            {byModel.map((model) => (
              <details className="card matrix-example" key={model}>
                <summary>{matrix.cells.find((cell) => cell.model === model)?.name}</summary>
                <div className="experiment-variants">
                  {matrix.cells.filter((cell) => cell.model === model).map((cell) => {
                    const reply = answers.find((answer) => answer.round_id === roundId && answer.contestant_id === cell.id);
                    const failed = reply?.rule_checks?.filter((check) => !check.passed) ?? [];
                    return (
                      <div className="experiment-variant" key={cell.id}>
                        <strong>{matrix.variants.find((variant) => variant.key === cell.variant)?.title}</strong>
                        {reply?.final_text ? <AppReply text={reply.final_text} /> : <span className="small muted">{reply?.error ?? '没有回包'}</span>}
                        {failed.length > 0 && <span className="small muted">未通过 {failed.map((check) => check.label).join('、')}</span>}
                      </div>
                    );
                  })}
                </div>
              </details>
            ))}
          </section>
        );
      })}

      <h2>具体提示词改动</h2>
      {matrix.variants.filter((variant) => variant.change).map((variant) => (
        <section className="card matrix-example" key={variant.key}>
          <h3>{variant.title}</h3>
          <span className="small muted">{variant.change?.block} · {variant.change?.kind === 'prompt_append' ? '追加' : '替换整块'}</span>
          <pre className="prompt">{variant.change?.new_text}</pre>
          {variant.before && <details><summary>修改前原文</summary><pre className="prompt">{variant.before}</pre></details>}
          {matrix.state === 'done' && !matrix.suite && <p className="small">
            <Link href={`/harness/compare?from=${id}&use=${variant.key}`}>以这条改法为基线开下一轮</Link>
          </p>}
        </section>
      ))}
    </>
  );
}
