import Link from 'next/link';
import { SCENARIOS } from '@/lib/config';
import { q } from '@/lib/db';
import { ANSWER_MODELS, canAnswer } from '@/lib/model-policy';
import { harnessMap } from '@/lib/harness';
import { DEPTH_SUITE_ID, PROMPT_SUITE_ID, readMatrix, recentMatrices } from '@/lib/matrix';
import { MODEL_CATALOG, catalogModelStatus } from '@/lib/model-catalog';
import { ACTIVE_PROVIDERS, PROVIDERS, splitModel } from '@/lib/providers';
import { createMatrix } from '../../../actions';
import { when } from '../../../ui';

function Variant({ second = false }: { second?: boolean }) {
  const suffix = second ? '_b' : '';
  return (
    <fieldset className="experiment-variant">
      <legend>{second ? '变体 B（可选）' : '变体 A'}</legend>
      <label className="field">改法名称<input type="text" name={`title${suffix}`} maxLength={120} required={!second} /></label>
      <div className="row">
        <label className="field">提示词块<select name={`block${suffix}`} defaultValue="OPENING">
          {harnessMap.prompt_blocks.filter((block) => block.in_lab_zh || block.in_lab_en).map((block) => (
            <option key={block.name} value={block.name}>{block.name}{block.invariant ? '（仅追加）' : ''}</option>
          ))}
        </select></label>
        <label className="field">修改方式<select name={`kind${suffix}`}>
          <option value="prompt_append">追加</option><option value="prompt_replace">替换整块</option>
        </select></label>
      </div>
      <label className="field">完整改动<textarea name={`new_text${suffix}`} maxLength={4000} required={!second} /></label>
    </fieldset>
  );
}

export default async function ComparePage({ searchParams }: {
  searchParams: Promise<{ question?: string; error?: string; from?: string; use?: string }>;
}) {
  const params = await searchParams;
  const [prior, matrices] = await Promise.all([params.from ? readMatrix(params.from) : undefined, recentMatrices()]);
  const base = prior?.state === 'done' ? prior.variants.find((variant) => variant.key === params.use) : undefined;
  const selectedQuestion = (base && prior ? prior.question.id : params.question) ?? '';
  const questions = await q<{ id: string; scenario: string; locale: string; turns: string[] }>(
    `select id, scenario, locale, turns from questions where status = 'active'
     order by (id = $1) desc, priority desc, created_at desc limit 200`, [selectedQuestion],
  );
  const defaults = ANSWER_MODELS;
  return (
    <>
      <p className="small"><Link href="/harness">← Harness 实验</Link></p>
      <h1>跨模型同题实测</h1>
      <p className="muted">同一道题、同一组裁判。每个模型分别跑基线和每条改法，便于确认效果是来自 Harness，还是只在某个模型上出现。</p>
      <section className="card matrix-example">
        <h2>三模型专测</h2>
        <p className="small muted">固定 G2C 仓库提示词、题集和评委名单。先跑三款模型共十个思考配置，再用三款模型复验两条提示词改法。</p>
        <div className="actions">
          {matrices.some((matrix) => matrix.id === DEPTH_SUITE_ID)
            ? <Link href={`/harness/compare/${DEPTH_SUITE_ID}`}>看思考档选型进度</Link>
            : <span className="small muted">思考档等待下一次运行</span>}
          {matrices.some((matrix) => matrix.id === PROMPT_SUITE_ID)
            ? <Link href={`/harness/compare/${PROMPT_SUITE_ID}`}>看 G2C 系统提示词复验</Link>
            : <span className="small muted">系统提示词复验在思考档测试后开始</span>}
        </div>
      </section>
      {params.error && <div className="notice" role="alert">{params.error}</div>}
      <form action={createMatrix} className="card grid">
        {base && prior && <>
          <input type="hidden" name="base_matrix" value={prior.id} />
          <input type="hidden" name="base_variant" value={base.key} />
        </>}
        <div className="small">对照基线：{base ? <Link href={`/harness/compare/${prior?.id}`}>{base.title}</Link> : '当前现役提示词'}</div>
        <label className="field">固定题目<select name="question" required defaultValue={selectedQuestion}>
          <option value="" disabled>请选择要复现的问题</option>
          {questions.map((question) => <option key={question.id} value={question.id}>
            {SCENARIOS[question.scenario] ?? question.scenario} · {question.locale.toUpperCase()} · {question.turns.join(' → ').slice(0, 120)}
          </option>)}
        </select></label>
        <label className="field">要解决的具体问题<textarea name="hypothesis" maxLength={400} required
          placeholder="例如：问题只给出发地和目的地，回答却编造地铁出口。希望旅客先看到可验证的查询路径。" /></label>
        <fieldset className="experiment-variant">
          <legend>参测模型，选 2–3 个</legend>
          <div className="matrix-model-options">
            {ACTIVE_PROVIDERS.filter((id) => MODEL_CATALOG.some((entry) => canAnswer(entry.model) && splitModel(entry.model).provider?.id === id)).map((providerId) => (
              <div key={providerId}>
                <strong>{PROVIDERS[providerId].name}</strong>
                {MODEL_CATALOG.filter((entry) => splitModel(entry.model).provider?.id === providerId && canAnswer(entry.model)).map((entry) => {
                  const unavailable = catalogModelStatus(entry);
                  return <label className="pick small" key={entry.model}>
                    <input type="checkbox" name="model" value={entry.model} disabled={!!unavailable}
                      defaultChecked={!unavailable && defaults.includes(entry.model)} />
                    <span>{entry.name}{unavailable && <span className="muted"> · {unavailable}</span>}</span>
                  </label>;
                })}
              </div>
            ))}
          </div>
        </fieldset>
        <div className="experiment-variants"><Variant /><Variant second /></div>
        <div className="row">
          <label className="field">重跑次数<select name="repeats" defaultValue="3">
            <option value="1">1 轮，快速看原答</option><option value="2">2 轮，检查复现</option><option value="3">3 轮，检查稳定性</option>
          </select></label>
          <label className="field">同题最小改善分<input type="number" name="minimum_delta" min="1" max="30" defaultValue="3" required /></label>
        </div>
        <div className="actions"><button type="submit" className="primary">创建同题实验</button><span className="small muted">每轮跑一遍所有模型和变体，再由三家裁判盲评。</span></div>
      </form>

      <h2>最近的跨模型实验</h2>
      {matrices.length ? <ul className="workbench-list">
        {matrices.map((matrix) => <li key={matrix.id}>
          <span className="small muted">{when(matrix.createdAt)}</span>
          <Link href={`/harness/compare/${matrix.id}`}>{matrix.hypothesis}</Link>
          <span className="small muted">{matrix.rounds.length}/{matrix.repeats} 轮</span>
        </li>)}
      </ul> : <p className="muted">暂无跨模型实验。</p>}
    </>
  );
}
