import { CLASSIFIERS, INTENT_NAMES, type Intent } from '@/lib/decision/classifiers';
import { gateStats, gateVerdict, missBound, pipelineStats, type ClassRow, type GateStats, type PipelineRow, type Verdict } from '@/lib/decision/metrics';
import { allCases, CASES_COMMIT, decisionSettings, ensureSchema, readyClassifiers } from '@/lib/decision/runner';
import { q } from '@/lib/db';
import { fakeMode } from '@/lib/models';
import { decisionAddCase, decisionRunNow, decisionSetPaused, decisionUpdateSettings } from '../../decision-actions';
import { fmt, when } from '../../ui';

// The decision-model tab: can a model that only decides (TypeSafe Jev, the Model Studio intent model) stand in
// front of Lio, and does routing by it make answers better or worse than no decision step at all?

const PIPELINE_NAMES: Record<string, string> = {
  direct: '不用决策模型：直接回答',
  'route:jev': '接入 Jev：先判意图再回答',
  'route:tongyi-intent': '接入通义意图模型：先判意图再回答',
  'route:qwen4-max': '不用决策模型：千问 4 Max 先判意图再回答（现役 intake 做法）',
};

const CANDIDATES = [
  { name: 'Xing4.0-29B-Intent（中国电信星辰实验室）', why: '只开源了权重和推理镜像，没有托管 API，要自己部署 GPU，属于新资源，暂不接。' },
  { name: 'Arch-Router（Katanemo，1.5B）', why: '开源路由小模型，同样要自己部署。' },
];

const pct = (v: number | null | undefined) => (v === null || v === undefined ? '—' : `${Math.round(v * 100)}%`);
const sec = (ms: number | null | undefined) => (ms === null || ms === undefined ? '—' : `${(ms / 1000).toFixed(ms < 1000 ? 2 : 1)} 秒`);
const cny = (v: number | null | undefined, digits = 3) => (v === null || v === undefined ? '—' : `¥${v.toFixed(digits)}`);

function VerdictTag({ v }: { v: Verdict }) {
  const cls = v.level === 'good' ? 'good' : v.level === 'bad' ? 'bad' : v.level === 'warn' ? 'warn' : '';
  return <span className={`tag ${cls}`}>{v.level === 'good' ? '可当门卫' : v.level === 'bad' ? '不行' : v.level === 'warn' ? '待定' : v.level === 'base' ? '基线' : '无数据'}</span>;
}

export default async function DecisionPage() {
  await ensureSchema();
  const settings = await decisionSettings();
  const [cases, results, pipelineRows, rounds, answers, today] = await Promise.all([
    allCases(),
    q<ClassRow & { error: string | null; intent: string | null; case_id: string; created_at: string }>(
      `select classifier, label, needs_planning, p, latency_ms, cost_cny, error, intent, case_id, created_at from decision_results`),
    q<PipelineRow>(`select round_id, pipeline, composite, total_ms, cost_cny from decision_answers where error is null`),
    q<{ id: string; question_id: string; status: string; error: string | null; created_at: string; turns: string[] }>(
      `select r.id, r.question_id, r.status, r.error, r.created_at, qn.turns from decision_rounds r
       left join questions qn on qn.id = r.question_id order by r.created_at desc limit 12`),
    q<{ round_id: string; pipeline: string; composite: number | null; jury: number | null; intents: (string | null)[]; total_ms: number | null; classify_ms: number | null; transcript: { role: string; content: string }[]; error: string | null }>(
      `select round_id, pipeline, composite, jury, intents, total_ms, classify_ms, transcript, error from decision_answers
       where round_id in (select id from decision_rounds order by created_at desc limit 12)`),
    q<{ c: number; r: number }>(
      `select (select count(*)::int from decision_results where created_at >= date_trunc('day', now() at time zone 'Asia/Shanghai') at time zone 'Asia/Shanghai') as c,
              (select count(*)::int from decision_rounds where created_at >= date_trunc('day', now() at time zone 'Asia/Shanghai') at time zone 'Asia/Shanghai') as r`),
  ]);
  const ready = readyClassifiers(settings).map((c) => c.id);
  const caseById = new Map(cases.map((c) => [c.id, c]));

  // The code rule, from the case file (no call): what production's CJ_LIO_SKIP_INTAKE would do.
  const ruleRows: ClassRow[] = cases.filter((c) => c.rule_skip !== null).map((c) => ({
    classifier: 'rule', label: c.label, needs_planning: !c.rule_skip, p: null, latency_ms: 0, cost_cny: 0,
  }));
  const rule = gateStats(ruleRows);

  const rows = CLASSIFIERS.map((c) => {
    const mine = results.filter((r) => r.classifier === c.id);
    const stats = gateStats(mine, c.id === 'jev' ? settings.skipBelow : undefined);
    return { c, stats, verdict: gateVerdict(stats, rule.skipRate) };
  });
  const jevRows = results.filter((r) => r.classifier === 'jev');
  const thresholds = [0.1, 0.2, 0.3, 0.5, 0.7].map((t) => ({ t, stats: gateStats(jevRows, t) }));
  const pipes = pipelineStats(pipelineRows).sort((a, b) => (b.composite ?? 0) - (a.composite ?? 0));
  const direct = pipes.find((p) => p.pipeline === 'direct');

  // Missed planning messages (the costly error), newest first.
  const missed = results.filter((r) => r.label === 'planning' && !r.error && (r.classifier === 'jev' ? (r.p ?? 1) < settings.skipBelow : r.needs_planning === false))
    .sort((a, b) => String(b.created_at).localeCompare(String(a.created_at))).slice(0, 15);

  // Intent labels per classifier, and how often each agrees with qwen4-max on the same case.
  const intents = Object.keys(INTENT_NAMES) as Intent[];
  const latestMax = new Map<string, string | null>();
  for (const r of results) if (r.classifier === 'qwen4-max' && !r.error) latestMax.set(r.case_id, r.intent);
  const intentTable = CLASSIFIERS.filter((c) => c.id !== 'qwen4-max').map((c) => {
    const mine = results.filter((r) => r.classifier === c.id && !r.error);
    const counts = Object.fromEntries(intents.map((i) => [i, mine.filter((r) => r.intent === i).length]));
    const comparable = mine.filter((r) => latestMax.has(r.case_id));
    const agree = comparable.filter((r) => r.intent === latestMax.get(r.case_id)).length;
    return { c, n: mine.length, counts, agree: comparable.length ? agree / comparable.length : null };
  });

  // One conclusion for JT, from the two tests together.
  const gateGood = rows.filter((r) => r.verdict.level === 'good');
  const bestRoute = pipes.filter((p) => p.pipeline.startsWith('route:') && p.paired >= 5).sort((a, b) => (b.deltaVsDirect ?? -99) - (a.deltaVsDirect ?? -99))[0];
  const jev = rows.find((r) => r.c.id === 'jev')!;
  const jevPipe = pipes.find((p) => p.pipeline === 'route:jev');
  const conclusion: string[] = [];
  if (!results.length && !pipelineRows.length) conclusion.push('还没有数据：配好密钥后点“现在跑一批”，或等定时任务（每 10 分钟）。');
  else {
    conclusion.push(`门卫测试：${gateGood.length ? gateGood.map((r) => r.c.name).join('、') + ' 达标' : '还没有分类器达标'}（标准：规划 0 误跳、样本 ≥100、跳过的咨询明显多于现有规则的 ${pct(rule.skipRate)}）。`);
    conclusion.push(`Jev：${jev.stats.n ? jev.verdict.text : ready.includes('jev') ? '还没有数据。' : '没有配置 TYPESAFE_API_KEY，未参加。'}`);
    if (direct?.n) {
      conclusion.push(bestRoute
        ? `接入环节：最好的是「${PIPELINE_NAMES[bestRoute.pipeline] ?? bestRoute.pipeline}」，比直接回答 ${bestRoute.deltaVsDirect! >= 0 ? '高' : '低'} ${fmt(Math.abs(bestRoute.deltaVsDirect ?? 0), 1)} 分（${bestRoute.paired} 轮配对），平均多 ${sec((bestRoute.totalMs ?? 0) - (direct.totalMs ?? 0))}。`
        : `接入环节：配对样本不足 5 轮，先不比较。`);
      if (jevPipe?.paired) conclusion.push(`接入 Jev 对回答分数的影响：${jevPipe.deltaVsDirect! >= 0 ? '+' : ''}${fmt(jevPipe.deltaVsDirect, 1)} 分（${jevPipe.paired} 轮）。分差在 ±2 分以内可视为没有影响。`);
    }
  }

  return (
    <>
      <h1>意图决策模型（Jev 等）</h1>
      <p className="small muted">
        问题：在 Lio 前面放一个只做判断的模型（TypeSafe Jev、百炼通义意图模型），能不能替掉现在每条消息都要跑的千问 intake，又不让回答变差？
        这里只用真模型；假模型模式下不运行。和线上 Lio 完全分开，不接产品。门卫题集来自仓库 <code>eval/lio_intake_skip_eval.py</code>（{CASES_COMMIT.slice(0, 8)}），共 {cases.length} 题。
      </p>

      <div className="card" style={{ marginBottom: 16 }}>
        <h2 style={{ marginTop: 0 }}>统一结论（按当前数据自动生成）</h2>
        <ul>{conclusion.map((c, i) => <li key={i}>{c}</li>)}</ul>
      </div>

      <div className="row" style={{ gap: 12, flexWrap: 'wrap', alignItems: 'center' }}>
        {fakeMode() && <span className="tag warn">假模型模式：本页不运行</span>}
        {settings.paused ? <span className="tag warn">已暂停</span> : <span className="tag good">每 10 分钟自动跑</span>}
        <span className="small muted">今天：分类 {today[0]?.c ?? 0} / {settings.dailyClassifyCap} 条，环节 {today[0]?.r ?? 0} / {settings.dailyE2ECap} 轮</span>
        <form action={decisionRunNow} className="inline">
          <input type="hidden" name="classify" value="24" />
          <input type="hidden" name="rounds" value="1" />
          <button type="submit">现在跑一批（24 条分类 + 1 轮环节）</button>
        </form>
        <form action={decisionSetPaused} className="inline">
          <input type="hidden" name="paused" value={settings.paused ? '0' : '1'} />
          <button type="submit" className="link">{settings.paused ? '恢复自动运行' : '暂停自动运行'}</button>
        </form>
      </div>

      <h2>一、门卫测试：单独测各个模型的判断</h2>
      <p className="small muted">
        每个模型看同一批首条消息，判断“要不要进规划流程”。<b>规划误跳</b>是把规划消息放走（行程就存不下来），必须是 0；<b>咨询跳过率</b>越高，省下的千问 intake 越多。
        Jev 返回概率，P(要规划) &lt; {settings.skipBelow} 才放走。费用按公开单价估算（Jev 美元价按 1:{7.2} 折算）。
      </p>
      <GateTable rows={[{ name: '现有代码规则（CJ_LIO_SKIP_INTAKE）', kind: '规则', note: '仓库里的封闭词表，不调模型', ready: true, stats: rule, verdict: { level: 'base', text: '线上现在能开的做法，其他模型和它比。' } }, ...rows.map((r) => ({ name: r.c.name, kind: r.c.kind === 'decision' ? '决策模型' : '通用模型', note: r.c.note, ready: ready.includes(r.c.id), stats: r.stats, verdict: r.verdict }))]} />

      <h3>Jev 换不同阈值</h3>
      <table>
        <thead><tr><th>P(要规划) 低于此值才放走</th><th className="num">规划误跳</th><th className="num">误跳率上限（95%）</th><th className="num">咨询跳过率</th><th className="num">准确率</th></tr></thead>
        <tbody>
          {thresholds.map(({ t, stats }) => (
            <tr key={t}><td>{t}{t === settings.skipBelow ? '（当前）' : ''}</td><td className="num">{stats.planningMissed} / {stats.planning}</td>
              <td className="num">{pct(missBound(stats.planningMissed, stats.planning))}</td><td className="num">{pct(stats.skipRate)}</td><td className="num">{pct(stats.accuracy)}</td></tr>
          ))}
        </tbody>
      </table>

      <h3>意图分布，以及和千问 4 Max 的一致率</h3>
      <table>
        <thead><tr><th>模型</th><th className="num">样本</th>{intents.map((i) => <th key={i} className="num">{INTENT_NAMES[i]}</th>)}<th className="num">与千问 4 Max 一致</th></tr></thead>
        <tbody>
          {intentTable.map((t) => (
            <tr key={t.c.id}><td>{t.c.name}</td><td className="num">{t.n}</td>{intents.map((i) => <td key={i} className="num">{t.counts[i]}</td>)}<td className="num">{pct(t.agree)}</td></tr>
          ))}
        </tbody>
      </table>

      <h3>最近的规划误跳</h3>
      {missed.length ? (
        <table>
          <thead><tr><th>模型</th><th>消息</th><th className="num">P(要规划)</th><th>时间</th></tr></thead>
          <tbody>{missed.map((m, i) => <tr key={i}><td>{m.classifier}</td><td>{caseById.get(m.case_id)?.text ?? m.case_id}</td><td className="num">{m.p === null ? '—' : fmt(m.p, 2)}</td><td className="small">{when(m.created_at)}</td></tr>)}</tbody>
        </table>
      ) : <p className="small muted">没有。</p>}

      <h2>二、接入环节测试：用和不用决策模型，回答分数比一比</h2>
      <p className="small muted">
        同一道 Lab 题，同一个回答模型（{settings.answerModel}）、同一份现役提示词，按几种做法各答一遍：直接回答，或先由某个模型判意图、再带上对应路线的要求回答（Lab 里对“intake 后走规划或普通回答”的模拟）。
        评审与主循环相同：三家不同厂商盲评，综合分 = 代码检查 25% + 裁判 75%。耗时含判断那一跳。
      </p>
      <table>
        <thead><tr><th>做法</th><th className="num">样本</th><th className="num">综合分</th><th className="num">比直接回答（配对）</th><th className="num">平均总耗时</th><th className="num">p95 耗时</th><th className="num">每条费用</th></tr></thead>
        <tbody>
          {pipes.map((p) => (
            <tr key={p.pipeline}>
              <td>{PIPELINE_NAMES[p.pipeline] ?? p.pipeline}</td><td className="num">{p.n}</td><td className="num">{fmt(p.composite, 1)}</td>
              <td className="num">{p.deltaVsDirect === null ? '—' : `${p.deltaVsDirect >= 0 ? '+' : ''}${fmt(p.deltaVsDirect, 1)}（${p.paired} 轮）`}</td>
              <td className="num">{sec(p.totalMs)}</td><td className="num">{sec(p.p95Ms)}</td><td className="num">{cny(p.costPerAnswer)}</td>
            </tr>
          ))}
          {!pipes.length && <tr><td colSpan={7} className="muted">还没有数据。</td></tr>}
        </tbody>
      </table>

      <h3>最近几轮</h3>
      {rounds.map((r) => {
        const mine = answers.filter((a) => a.round_id === r.id).sort((a, b) => (b.composite ?? -1) - (a.composite ?? -1));
        return (
          <details key={r.id} className="card" style={{ marginBottom: 8 }}>
            <summary>
              <span className="small muted">{when(r.created_at)}　</span>{(r.turns ?? []).join(' → ').slice(0, 90)}
              {r.status !== 'done' && <span className="tag warn" style={{ marginLeft: 8 }}>{r.status}{r.error ? `：${r.error}` : ''}</span>}
              <span className="small muted">　{mine.map((a) => `${(PIPELINE_NAMES[a.pipeline] ?? a.pipeline).split('：')[0]} ${fmt(a.composite)}`).join(' · ')}</span>
            </summary>
            {mine.map((a) => (
              <div key={a.pipeline} style={{ borderTop: '1px solid var(--line)', paddingTop: 8, marginTop: 8 }}>
                <b>{PIPELINE_NAMES[a.pipeline] ?? a.pipeline}</b>　综合 {fmt(a.composite, 1)}，裁判 {fmt(a.jury, 1)}，耗时 {sec(a.total_ms)}（判断 {sec(a.classify_ms)}）
                {a.intents?.length ? <span className="small muted">　判为：{a.intents.map((i) => (i && i in INTENT_NAMES ? INTENT_NAMES[i as Intent] : i ?? '—')).join(' / ')}</span> : null}
                {a.error ? <div className="tag bad">{a.error}</div> : <div style={{ whiteSpace: 'pre-wrap', fontSize: 14 }}>{a.transcript.at(-1)?.content}</div>}
              </div>
            ))}
          </details>
        );
      })}
      {!rounds.length && <p className="small muted">还没有数据。</p>}

      <h2>设置</h2>
      <form action={decisionUpdateSettings} className="card grid" style={{ gap: 8 }}>
        <div>参加的分类器：{CLASSIFIERS.map((c) => (
          <label key={c.id} style={{ marginRight: 12 }}>
            <input type="checkbox" name={`c_${c.id}`} defaultChecked={settings.classifiers.includes(c.id)} /> {c.name}{!c.ready() && <span className="tag warn">缺密钥</span>}
          </label>
        ))}</div>
        <label>Jev 版本 <input name="jevModel" defaultValue={settings.jevModel} /></label>
        <label>Jev 放走阈值 P(要规划) &lt; <input name="skipBelow" defaultValue={settings.skipBelow} size={5} /></label>
        <label>回答模型 <input name="answerModel" defaultValue={settings.answerModel} /></label>
        <label>每次分类 <input name="classifyPerTick" defaultValue={settings.classifyPerTick} size={4} /> 条，每天最多 <input name="dailyClassifyCap" defaultValue={settings.dailyClassifyCap} size={6} /> 条</label>
        <label>每次环节 <input name="e2ePerTick" defaultValue={settings.e2ePerTick} size={4} /> 轮，每天最多 <input name="dailyE2ECap" defaultValue={settings.dailyE2ECap} size={6} /> 轮</label>
        <div><button type="submit">保存</button></div>
      </form>

      <h2>加一道门卫题</h2>
      <form action={decisionAddCase} className="card grid" style={{ gap: 8 }}>
        <textarea name="text" rows={2} placeholder="游客的一条消息，例如：下周带爸妈去成都，支付宝能用吗" />
        <label><input type="radio" name="label" value="planning" defaultChecked /> 要进规划（不能放走）</label>
        <label><input type="radio" name="label" value="consult" /> 普通咨询（可以放走）</label>
        <div><button type="submit">加入题集</button></div>
      </form>

      <h2>其他同类决策模型</h2>
      <ul className="small">
        {CLASSIFIERS.filter((c) => c.kind === 'decision').map((c) => <li key={c.id}>{c.name}：已接入。{c.note}。</li>)}
        {CANDIDATES.map((c) => <li key={c.name}>{c.name}：{c.why}</li>)}
      </ul>
    </>
  );
}

function GateTable({ rows }: { rows: { name: string; kind: string; note: string; ready: boolean; stats: GateStats; verdict: Verdict }[] }) {
  return (
    <table>
      <thead><tr><th>判断者</th><th className="num">样本</th><th className="num">出错</th><th className="num">规划误跳</th><th className="num">咨询跳过率</th><th className="num">准确率</th><th className="num">p50 / p95</th><th className="num">每千条</th><th>结论</th></tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.name}>
            <td>{r.name}<div className="small muted">{r.kind} · {r.note}{!r.ready && ' · 未配置密钥'}</div></td>
            <td className="num">{r.stats.n}</td><td className="num">{r.stats.errors}</td>
            <td className="num">{r.stats.planningMissed} / {r.stats.planning}</td>
            <td className="num">{pct(r.stats.skipRate)}</td><td className="num">{pct(r.stats.accuracy)}</td>
            <td className="num">{sec(r.stats.p50)} / {sec(r.stats.p95)}</td><td className="num">{cny(r.stats.costPer1000, 2)}</td>
            <td><VerdictTag v={r.verdict} /> <span className="small">{r.verdict.text}</span></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
