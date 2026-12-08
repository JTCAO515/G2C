import { roundMode } from '@/lib/models';
import Link from 'next/link';
import { LIVE_ID, SCENARIOS } from '@/lib/config';
import { getSettings, q } from '@/lib/db';
import { FORMAT_DEPTH_PAIRS } from '@/lib/paired-evidence';
import { DIMENSIONS } from '@/lib/prompts';
import { bucketLabels, bucketOf, summarize, TRIAL_RULES, VERDICT_TEXT, type Pair } from '@/lib/trial-stats';
import { trialSeeds } from '@/lib/trials';
import { fmt } from '../../ui';

type PairRow = Omit<Pair, 'to' | 'questionId' | 'multiTurn'> & { round_id: string; question_id: string; multi_turn: boolean; to_: number | null };
type LengthRow = { scenario: string; locale: string; units: number; composite: number; reading: number | null; headings: number; lists: number; messages: number; links: number };

const signed = (v: number | null | undefined, digits = 1) => (v === null || v === undefined ? '—' : `${v >= 0 ? '+' : ''}${v.toFixed(digits)}`);
const tone = (v: number | null | undefined, good = 0) => (v === null || v === undefined ? '' : v > good ? 'good' : v < -good ? 'bad' : '');

export default async function TrialsPage() {
  const [settings, contestants, pairRows, lengthRows] = await Promise.all([
    getSettings(),
    q<{ id: string; label: string; model: string; depth: string | null; trial: string | null; baseline: string | null; enabled: boolean }>(
      `select id, label, model, depth, trial, baseline, enabled from contestants
       where grp = 'trial' or id in ('lio-flash-think', '${LIVE_ID}') or id in (select baseline from contestants where grp = 'trial')
       order by trial, created_at`),
    q<PairRow>(FORMAT_DEPTH_PAIRS, [roundMode()]),
    q<LengthRow>(
      `select qn.scenario, qn.locale, (a.format_stats->>'units')::int as units, a.composite,
         (select avg((s.dims->>'reading')::float) from answer_scores s where s.answer_id = a.id) as reading,
         (a.format_stats->>'headings')::int as headings, (a.format_stats->>'list_items')::int as lists,
         (a.format_stats->>'messages')::int as messages, (a.format_stats->>'links')::int as links
       from answers a join rounds r on r.id = a.round_id join questions qn on qn.id = r.question_id
       where r.data_mode = $1 and a.format_stats is not null and a.composite is not null and a.created_at > now() - interval '30 days' limit 20000`, [roundMode()]),
  ]);

  const notes = new Map(trialSeeds().map((t) => [t.id, t.note]));
  const labels = new Map(contestants.map((c) => [c.id, c.label]));
  const dimKeys = DIMENSIONS.map((d) => d.key);
  const pairsByTrial = new Map<string, (Pair & { round_id: string })[]>();
  for (const pair of pairRows) {
    const pairs = pairsByTrial.get(pair.trial) ?? [];
    pairs.push({ ...pair, to: pair.to_, questionId: pair.question_id, multiTurn: pair.multi_turn });
    pairsByTrial.set(pair.trial, pairs);
  }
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
        配对使用共同裁判和同一评分维度。置信区间按独立题目计算，重复跑同一道题先取均值。每轮最多安排 {settings.trialPerRound} 个实验选手。
        采用标准：独立配对题 ≥ {TRIAL_RULES.minPairs}；平均分差 ≥ +{TRIAL_RULES.adoptDelta} 且 95% 区间 &gt; 0；准确靠谱下降 ≤ {TRIAL_RULES.maxAccuracyDrop}；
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
                    <th>实验选手</th><th style={{ minWidth: 120 }}>基线</th><th className="num">同裁判配对</th><th className="num">平均分差</th><th className="num">95% 区间</th><th className="num">胜率</th>
                    {DIMENSIONS.map((d) => <th key={d.key} className="num">{d.name}</th>)}
                    <th className="num">规则通过</th><th className="num">延迟增加（秒）</th><th className="num">token 倍数</th><th>结论</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((c) => {
                    const pairs = pairsByTrial.get(c.id) ?? [];
                    const s = summarize(pairs, dimKeys);
                    const base = c.baseline ?? '';
                    const [vText, vTone] = VERDICT_TEXT[s.verdict];
                    return (
                      <tr key={c.id} style={{ opacity: c.enabled ? 1 : 0.5 }}>
                        <td>{c.label}<div className="small muted">{notes.get(c.id) ?? (c.id === 'lio-flash-think' ? '原现役千问 3.8 Flash 开思考，不限长度（参照组选手，已停用）。' : '')}</div>
                          {Object.keys(s.byScenario).length > 0 && (
                            <div className="small muted">按题型：{Object.entries(s.byScenario).map(([k, v]) => `${SCENARIOS[k] ?? k} ${signed(v.delta)}（${v.n}）`).join(' · ')}</div>
                          )}
                        </td>
                        <td className="small">{labels.get(base) ?? base}</td>
                        <td className="num">
                          {s.questions} 题 · {s.n} 轮
                          <div className="small muted">多轮对话 {s.multiTurnQuestions} 题</div>
                          {pairs.length > 0 && (
                            <details className="small">
                              <summary>最近实测</summary>
                              {pairs.slice(0, 3).map((pair) => (
                                <div key={pair.round_id}>
                                  <Link href={`/rounds/${pair.round_id}?reveal=1`}>{SCENARIOS[pair.scenario] ?? pair.scenario} · {pair.locale.toUpperCase()} · {signed(pair.tc - pair.bc)}</Link>
                                </div>
                              ))}
                            </details>
                          )}
                        </td>
                        <td className={`num ${tone(s.delta, 1)}`}>{signed(s.delta)}</td>
                        <td className="num small">{s.low === null ? '—' : `${signed(s.low)} ~ ${signed(s.high)}`}</td>
                        <td className="num">{s.winRate === null ? '—' : `${Math.round(s.winRate * 100)}%`}</td>
                        {DIMENSIONS.map((d) => <td key={d.key} className={`num ${tone(s.dims[d.key], 0.05)}`}>{signed(s.dims[d.key], 2)}</td>)}
                        <td className="num">{s.rules === null ? '—' : `${signed(s.rules, 0)}%`}</td>
                        <td className="num">{signed(s.extraSeconds)}</td>
                        <td className="num">{s.tokenRatio === null ? '—' : `${s.tokenRatio.toFixed(2)} 倍`}</td>
                        <td>{c.enabled
                          ? <><span className={`tag ${vTone}`}>{vText}</span><div className="small muted">{s.why}</div></>
                          : <span className="tag">已停用 · 历史数据</span>}</td>
                      </tr>
                    );
                  })}
                  {!rows.length && <tr><td colSpan={DIMENSIONS.length + 10} className="muted">暂无实验选手。</td></tr>}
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
