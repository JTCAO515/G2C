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
  const groups: [string, string][] = [['format', '格式'], ['depth', '思考深度']];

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
      <h1>回答格式</h1>
      <p className="small muted">
        实验选手与基线只差一处，同题配对、同批裁判评分；每轮随机上场 {settings.trialPerRound} 个，最多占每日调用额度的 70%（{Math.round(settings.dailyCallLimit * 0.7)} 次）。
        采用标准：配对 ≥ {TRIAL_RULES.minPairs}；平均分差 ≥ +{TRIAL_RULES.adoptDelta} 且 95% 区间 &gt; 0；准确靠谱下降 ≤ {TRIAL_RULES.maxAccuracyDrop}；
        延迟增加 ≤ {TRIAL_RULES.maxExtraSeconds} 秒；输出 token ≤ {TRIAL_RULES.maxCostRatio} 倍（分差 ≥ {TRIAL_RULES.adoptDelta * 2} 时不限）。
      </p>

      {groups.map(([kind, title]) => {
        const rows = contestants.filter((c) => (kind === 'depth' ? c.trial === 'depth' || c.id === 'lio-flash-think' : c.trial === kind));
        return (
          <div key={kind}>
            <h2>{title}</h2>
            <div style={{ overflowX: 'auto' }}>
              <table className="trial-table" style={{ minWidth: 1400 }}>
                <thead>
                  <tr>
                    <th>实验选手</th><th style={{ minWidth: 120 }}>基线</th><th className="num">配对</th><th className="num">平均分差</th><th className="num">95% 区间</th><th className="num">胜率</th>
                    {DIMENSIONS.map((d) => <th key={d.key} className="num">{d.name}</th>)}
                    <th className="num">规则通过</th><th className="num">延迟增加（秒）</th><th className="num">token 倍数</th><th>结论</th>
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
                  {!rows.length && <tr><td colSpan={13} className="muted">暂无实验选手（首次访问后自动加入）。</td></tr>}
                </tbody>
              </table>
            </div>
          </div>
        );
      })}

      <h2>长度与得分</h2>
      <p className="small muted">近 30 天平均综合分，括号内为阅读感受（1–4）与样本数。每行最高档加粗（样本 ≥ 5）。中文按字，英文按词。</p>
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

      <h2>结构特征</h2>
      <p className="small muted">近 30 天观察数据，混合多个模型，仅供参考；结论以配对实验为准。</p>
      <table>
        <thead><tr><th>特征</th><th className="num">有</th><th className="num">综合分</th><th className="num">无</th><th className="num">综合分</th></tr></thead>
        <tbody>
          {features.map((f) => (
            <tr key={f.name}><td>{f.name}</td><td className="num">{f.yes}</td><td className="num">{fmt(f.yesAvg)}</td><td className="num">{f.no}</td><td className="num">{fmt(f.noAvg)}</td></tr>
          ))}
        </tbody>
      </table>
      <p className="small muted" style={{ marginTop: 12 }}>
        实验选手可在<Link href="/contestants">选手</Link>页停用，每轮数量在<Link href="/settings">设置</Link>页调整。
      </p>
    </>
  );
}
