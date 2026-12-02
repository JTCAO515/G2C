import Link from 'next/link';
import { SCENARIOS } from '@/lib/config';
import { getSettings, q } from '@/lib/db';
import { DIMENSIONS } from '@/lib/prompts';
import { bucketLabels, bucketOf, summarize, TRIAL_RULES, VERDICT_TEXT, type Pair } from '@/lib/trial-stats';
import { trialSeeds } from '@/lib/trials';
import { fmt } from '../../ui';

type PairRow = Omit<Pair, 'tdims' | 'bdims' | 'to'> & { to_: number | null; tdims: Record<string, number> | null; bdims: Record<string, number> | null };
type LengthRow = { scenario: string; locale: string; units: number; composite: number; reading: number | null; headings: number; lists: number; messages: number; links: number };

const signed = (v: number | null | undefined, digits = 1) => (v === null || v === undefined ? '—' : `${v >= 0 ? '+' : ''}${v.toFixed(digits)}`);
const tone = (v: number | null | undefined, good = 0) => (v === null || v === undefined ? '' : v > good ? 'good' : v < -good ? 'bad' : '');

export default async function TrialsPage() {
  const [settings, contestants, pairRows, lengthRows] = await Promise.all([
    getSettings(),
    q<{ id: string; label: string; model: string; depth: string | null; trial: string | null; baseline: string | null; enabled: boolean }>(
      `select id, label, model, depth, trial, baseline, enabled from contestants
       where grp = 'trial' or id in ('lio-flash-think', 'lio-flash') or id in (select baseline from contestants where grp = 'trial')
       order by trial, created_at`),
    q<PairRow>(
      `with pairs as (
         select c.id as trial, a.id as ta, b.id as ba, qn.scenario, qn.locale, a.composite as tc, b.composite as bc,
           a.rule_rate as tr, b.rule_rate as br, a.latency_ms as tl, b.latency_ms as bl, a.output_tokens as to_, b.output_tokens as bo
         from answers a
         join contestants c on c.id = a.contestant_id and (c.grp = 'trial' or c.id = 'lio-flash-think')
         join answers b on b.round_id = a.round_id
           and b.contestant_id = case when c.id = 'lio-flash-think' then 'lio-flash' else c.baseline end
         join rounds r on r.id = a.round_id
         join questions qn on qn.id = r.question_id
         where a.composite is not null and b.composite is not null and a.error is null and b.error is null)
       select p.*,
         (select jsonb_object_agg(k, v) from (select e.key as k, avg(e.value::float) as v from answer_scores s, jsonb_each_text(s.dims) e
            where s.answer_id = p.ta group by e.key) x) as tdims,
         (select jsonb_object_agg(k, v) from (select e.key as k, avg(e.value::float) as v from answer_scores s, jsonb_each_text(s.dims) e
            where s.answer_id = p.ba group by e.key) y) as bdims
       from pairs p limit 20000`),
    q<LengthRow>(
      `select qn.scenario, qn.locale, (a.format_stats->>'units')::int as units, a.composite,
         (select avg((s.dims->>'reading')::float) from answer_scores s where s.answer_id = a.id) as reading,
         (a.format_stats->>'headings')::int as headings, (a.format_stats->>'list_items')::int as lists,
         (a.format_stats->>'messages')::int as messages, (a.format_stats->>'links')::int as links
       from answers a join rounds r on r.id = a.round_id join questions qn on qn.id = r.question_id
       where a.format_stats is not null and a.composite is not null and a.created_at > now() - interval '30 days' limit 20000`),
  ]);

  const notes = new Map(trialSeeds().map((t) => [t.id, t.note]));
  const labels = new Map(contestants.map((c) => [c.id, c.label]));
  const dimKeys = DIMENSIONS.map((d) => d.key);
  const pairs: Pair[] = pairRows.map((p) => ({ ...p, to: p.to_, tdims: p.tdims ?? {}, bdims: p.bdims ?? {} }));
  const groups: [string, string][] = [['format', '写法：长短、标题、链接、分几条'], ['depth', '先想多久再答']];

  // Length × score, per question type and language: where answers of that length land on average.
  const cells = new Map<string, { n: number; sum: number; rn: number; rsum: number }>();
  for (const r of lengthRows) {
    const key = `${r.scenario}|${r.locale}|${bucketOf(r.units, r.locale)}`;
    const c = cells.get(key) ?? { n: 0, sum: 0, rn: 0, rsum: 0 };
    c.n++; c.sum += Number(r.composite);
    if (r.reading !== null) { c.rn++; c.rsum += Number(r.reading); }
    cells.set(key, c);
  }
  // Structure features (observational: different models mix in here; the paired trials above are the causal test).
  const feature = (name: string, has: (r: LengthRow) => boolean) => {
    const yes = lengthRows.filter(has), no = lengthRows.filter((r) => !has(r));
    const avg = (rows: LengthRow[]) => (rows.length ? rows.reduce((s, r) => s + Number(r.composite), 0) / rows.length : null);
    return { name, yes: yes.length, no: no.length, yesAvg: avg(yes), noAvg: avg(no) };
  };
  const features = [
    feature('有标题', (r) => r.headings > 0), feature('有列表', (r) => r.lists > 0),
    feature('分成多条消息', (r) => r.messages > 1), feature('有链接', (r) => r.links > 0),
  ];

  return (
    <>
      <h1>回答怎么写更好</h1>
      <div className="card small" style={{ marginBottom: 12 }}>
        <b>想回答的问题</b>：回答写长一点好还是短一点好？要不要加小标题、给官网链接、拆成几条消息发？AI 回答前多想一会儿，分数会不会更高、值不值得多等？
        <br /><b>怎么比</b>：像做“对照实验”。每个实验选手只和它的“原版”差<b>一个地方</b>（比如只把说明书里讲长度的那段换掉，或者只让它多想一会儿）。
        两者每次答<b>同一道题</b>，由<b>同一批老师</b>打分，所以两者的分差，就是这一个改动带来的。每轮随机上 {settings.trialPerRound} 个实验选手。
      </div>
      <div className="card small">
        <b>什么时候算“值得采用”</b>（全部满足才算）：
        <ol style={{ margin: '4px 0 4px', paddingLeft: 22 }}>
          <li>至少比过 {TRIAL_RULES.minPairs} 次，太少可能是运气；</li>
          <li>平均比原版多 {TRIAL_RULES.adoptDelta} 分以上（满分 100），而且“可信范围”整个在 0 以上，意思是不是碰巧赢的；</li>
          <li>“准确靠谱”几乎不能降（1–4 分里最多降 {TRIAL_RULES.maxAccuracyDrop}），说得好听但说错了不行；</li>
          <li>游客每次多等不超过 {TRIAL_RULES.maxExtraSeconds} 秒；</li>
          <li>花的钱（AI 写出的字数，叫 token）不超过原版的 {TRIAL_RULES.maxCostRatio} 倍；如果多了 {TRIAL_RULES.adoptDelta * 2} 分以上就不计较。</li>
        </ol>
        分更高但第 3–5 条没过，标“更好但代价太大”；可信范围整个在 0 以下，标“更差”。
        <span className="muted">实验选手每天最多用每个 AI 调用额度的 70%（{Math.round(settings.dailyCallLimit * 0.7)} 次），剩下的留给 Lio 和对照组。</span>
      </div>

      {groups.map(([kind, title]) => {
        const rows = contestants.filter((c) => (kind === 'depth' ? c.trial === 'depth' || c.id === 'lio-flash-think' : c.trial === kind));
        return (
          <div key={kind}>
            <h2>{title}</h2>
            <div style={{ overflowX: 'auto' }}>
              <table style={{ minWidth: 1400 }}>
                <thead>
                  <tr>
                    <th style={{ minWidth: 260 }}>实验选手</th><th style={{ minWidth: 120 }}>跟谁比（原版）</th><th className="num">比了几次</th><th className="num">平均分差</th><th className="num" title="95% 置信区间：真实分差大概率落在这个范围里">可信范围</th><th className="num">赢的比例</th>
                    {DIMENSIONS.map((d) => <th key={d.key} className="num">{d.name}</th>)}
                    <th className="num">硬规则过关</th><th className="num">多等几秒</th><th className="num">字数（花费）</th><th>结论</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((c) => {
                    const s = summarize(pairs.filter((p) => p.trial === c.id), dimKeys);
                    const base = c.id === 'lio-flash-think' ? 'lio-flash' : c.baseline ?? '';
                    const [vText, vTone] = VERDICT_TEXT[s.verdict];
                    return (
                      <tr key={c.id} style={{ opacity: c.enabled ? 1 : 0.5 }}>
                        <td>{c.label}<div className="small muted">{notes.get(c.id) ?? (c.id === 'lio-flash-think' ? '现役模型开思考，不限长度（参照组已有选手）。' : '')}</div>
                          {Object.keys(s.byScenario).length > 0 && (
                            <div className="small muted">按题型：{Object.entries(s.byScenario).map(([k, v]) => `${SCENARIOS[k] ?? k} ${signed(v.delta)}（${v.n}）`).join(' · ')}</div>
                          )}
                        </td>
                        <td className="small">{labels.get(base) ?? base}</td>
                        <td className="num">{s.n}</td>
                        <td className={`num ${tone(s.delta, 1)}`}>{signed(s.delta)}</td>
                        <td className="num small">{s.low === null ? '—' : `${signed(s.low)} ~ ${signed(s.high)}`}</td>
                        <td className="num">{s.winRate === null ? '—' : `${Math.round(s.winRate * 100)}%`}</td>
                        {DIMENSIONS.map((d) => <td key={d.key} className={`num ${tone(s.dims[d.key], 0.05)}`}>{signed(s.dims[d.key], 2)}</td>)}
                        <td className="num">{s.rules === null ? '—' : `${signed(s.rules, 0)}%`}</td>
                        <td className="num">{signed(s.extraSeconds)}</td>
                        <td className="num">{s.tokenRatio === null ? '—' : `${s.tokenRatio.toFixed(2)} 倍`}</td>
                        <td><span className={`tag ${vTone}`}>{vText}</span><div className="small muted">{s.why}</div></td>
                      </tr>
                    );
                  })}
                  {!rows.length && <tr><td colSpan={13} className="muted">还没有实验选手（部署后首次访问会自动加入）。</td></tr>}
                </tbody>
              </table>
            </div>
          </div>
        );
      })}

      <h2>多长的回答分最高</h2>
      <p className="small muted">最近 30 天所有回答，按问题类型和长度分开，看平均总分（括号里是“阅读感受”1–4 分和回答数）。每行分最高的一档加粗（至少 5 个回答才算）。中文按字数、英文按词数。</p>
      {(['zh', 'en'] as const).map((locale) => {
        const buckets = bucketLabels(locale);
        return (
          <div key={locale} style={{ overflowX: 'auto', marginBottom: 12 }}>
            <table>
              <thead><tr><th>{locale === 'zh' ? '中文题' : '英文题'}</th>{buckets.map((b) => <th key={b} className="num">{b} {locale === 'zh' ? '字' : '词'}</th>)}</tr></thead>
              <tbody>
                {Object.entries(SCENARIOS).map(([key, name]) => {
                  const row = buckets.map((b) => cells.get(`${key}|${locale}|${b}`));
                  if (row.every((c) => !c)) return null;
                  const best = Math.max(...row.map((c) => (c && c.n >= 5 ? c.sum / c.n : -1)));
                  return (
                    <tr key={key}>
                      <td>{name}</td>
                      {row.map((c, i) => {
                        const avg = c ? c.sum / c.n : null;
                        return (
                          <td key={i} className="num" style={avg !== null && c!.n >= 5 && avg === best ? { fontWeight: 700 } : undefined}>
                            {avg === null ? '—' : <>{fmt(avg)}<span className="small muted">（{c!.rn ? fmt(c!.rsum / c!.rn, 1) : '—'} · {c!.n}）</span></>}
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        );
      })}

      <h2>加标题、列表、链接有没有用</h2>
      <p className="small muted">最近 30 天里，带这种格式和不带的回答各自的平均总分。不同 AI 混在一起算，只能看个大概；要下结论，以上面的对照实验为准。</p>
      <table>
        <thead><tr><th>结构</th><th className="num">带的回答</th><th className="num">平均分</th><th className="num">不带的回答</th><th className="num">平均分</th></tr></thead>
        <tbody>
          {features.map((f) => (
            <tr key={f.name}><td>{f.name}</td><td className="num">{f.yes}</td><td className="num">{fmt(f.yesAvg)}</td><td className="num">{f.no}</td><td className="num">{fmt(f.noAvg)}</td></tr>
          ))}
        </tbody>
      </table>
      <p className="small muted" style={{ marginTop: 12 }}>
        实验选手可以在 <Link href="/contestants">选手</Link> 页停用；每轮上场几个在 <Link href="/settings">设置</Link> 页改。手机上的实际显示效果在每轮对战页里看。
      </p>
    </>
  );
}
