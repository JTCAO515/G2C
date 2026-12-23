import Link from 'next/link';
import { RSI_COMPARISONS, type RunComparison } from '@/lib/rsi';
import { callLimit, LIVE_ID, MODEL_EPOCH_LABEL, ROUND_SOURCES, SCENARIOS } from '@/lib/config';
import { getSettings, one, q } from '@/lib/db';
import { HARNESS_AREAS } from '@/lib/prompts';
import { RuntimePanel } from '../../runtime-panel';
import { runtimeStatus } from '@/lib/runtime-status';
import { REFRESH_PROGRESS, scoreRows, scoreSummary, TODAY_JURY, type ScoreSummary, type ScoreRow } from '@/lib/score-review';
import { available, fakeMode, pausedModels, roundMode, skippedProviders } from '@/lib/models';
import { clockLabel, dailyWindow, roundPlan } from '@/lib/daily-rounds';
import { leaderboard } from '@/lib/engine';
import { costCny } from '@/lib/pricing';
import { ANSWER_MODELS, CLAUDE_OPUS, CLAUDE_SONNET, COMPARISON_MIN_JUDGES, GEMINI_ARGON, GEMINI_CARBON, GPT_ASTRA_63, GPT_SOL, HY4, HY4_FLASH, JUDGE_MODELS, QWEN_FLASH, QWEN_MAX } from '@/lib/model-policy';
import { harnessNow, refreshDailyRounds, runNow, setPaused } from '../../actions';
import { SkippedProvidersBanner } from '../../skipped-providers-banner';
import { fmt, ScoreTag, SOURCE, when } from '../../ui';

const ARCHIVE_LINKS = [
  { href: '/questions', title: '题库与答题（1.0）', desc: '旧版题库、DeepSeek 回答、评委打分与优化答案（只读兼容）' },
  { href: '/focus', title: '50 题复测（1.0）', desc: '固定低分题、常用场景与高分对照的历史复测系列' },
  { href: '/harness', title: 'Harness 实验与报告（1.0）', desc: '按题型注入、提示词实验与历史改进报告' },
  { href: '/criteria', title: '评审标准（1.0）', desc: '旧版 6 维量表、JT 规则与评委提示词存档' },
  { href: '/decision', title: '意图识别实验（1.0）', desc: 'Jev / 通义意图 / 千问 4 Max 门卫历史数据' },
  { href: '/trials', title: '格式与思考深度试验（1.0）', desc: '历史版式与思考深度对比结果' },
  { href: '/prompts', title: '提示词版本库（1.0）', desc: '历史提示词快照与演变谱系' },
  { href: '/contestants', title: '选手名册（1.0）', desc: '历史参赛模型与停用记录' },
  { href: '/review', title: '抽查队列（1.0）', desc: '历史人工抽查与分歧复核' },
  { href: '/routing', title: '模型路由（1.0）', desc: '历史路由评估记录' },
  { href: '/speed', title: '延迟与速度（1.0）', desc: '历史首字延迟与耗时统计' },
  { href: '/settings', title: '系统设置', desc: '自动运行暂停开关、预算限额与模型名单' },
];

const names: Record<string, string> = {
  [GPT_ASTRA_63]: 'GPT-6.3 Astra', [GEMINI_ARGON]: 'Gemini 4 Argon', [QWEN_MAX]: 'Qwen 4 Max', [HY4]: 'HY4',
  [GEMINI_CARBON]: 'Gemini 4 Carbon', [GPT_SOL]: 'GPT-6.2 Sol', [HY4_FLASH]: 'HY4 Flash', [QWEN_FLASH]: 'Qwen 3.8 Flash',
  // Historical read-only display labels:
  [CLAUDE_OPUS]: 'Claude Opus 5.5（历史）', [CLAUDE_SONNET]: 'Sonnet 5.5（历史）',
};
const modelName = (model: string) => names[model] ?? model.split('/').at(-1);

export default async function V1OverviewPage({ searchParams }: { searchParams: Promise<{ sort?: string; page?: string; period?: string; refresh?: string }> }) {
  const params = await searchParams;
  const mode = roundMode();
  const page = /^[1-9]\d{0,5}$/.test(params.page ?? '') ? Number(params.page) : 1;
  const period = params.period === 'all' ? 'all' : params.period === 'model' ? 'model' : 'today';
  const today = period === 'today';
  const scope = { today: '今日', model: '新模型', all: '全部' }[period];
  const recent = params.sort ? params.sort === 'recent' : today;
  const pageUrl = (value: number, newest = recent) => `/v1?period=${period}&page=${value}&sort=${newest ? 'recent' : 'weak'}`;
  const size = 12;
  // All independent, so they run at once: one database round trip of wall time.
  const [settings, status, board, pairs, window, panels, disabled, skipped, usage, [stats], rows, events, directions, totalUsage, totals, progress] = await Promise.all([
    getSettings(),
    runtimeStatus(),
    leaderboard(),
    q<RunComparison>(RSI_COMPARISONS, [mode, JUDGE_MODELS]),
    dailyWindow(),
    q<{ judges: string[]; rounds: number; mean: number }>(TODAY_JURY, [mode]),
    pausedModels(),
    skippedProviders(),
    q<{ model: string; calls: number; failures: number; input_tokens: string; output_tokens: string }>(
      `select model, calls, failures, input_tokens, output_tokens from usage where day = (now() at time zone 'Asia/Shanghai')::date`),
    q<ScoreSummary>(scoreSummary(period), [mode]),
    q<ScoreRow>(scoreRows(recent, period), [mode, '', '', size, (page - 1) * size]),
    q<{ at: string; kind: string; message: string; ref: string | null }>(`select * from events order by id desc limit 12`),
    q<{ id: string; report_id: string; area: string; title: string; problem: string | null; test_status: string; delta: number | null; pairs: number | null }>(
      `select i.id, i.report_id, i.area, i.title, i.problem, i.test_status,
         case when i.test_result->>'data_mode' = $1 then (i.test_result->>'delta')::float end as delta,
         case when i.test_result->>'data_mode' = $1 then (i.test_result->>'n')::int end as pairs
       from harness_items i join harness_reports r on r.id = i.report_id
       where r.status = 'ready' and r.evidence->>'data_mode' = $1 and i.test_status <> 'invalid' and r.trigger <> 'manual_prompt' and i.decision in ('pending', 'later')
       order by r.created_at desc, i.idx limit 5`, [mode]),
    q<{ model: string; calls: number; input_tokens: string; output_tokens: string }>(
      `select model, sum(calls)::int as calls, sum(input_tokens)::text as input_tokens, sum(output_tokens)::text as output_tokens
       from usage group by model`),
    one<{ first: string | null; rounds: number; questions: number; refs: number; prompts: number; same_mode: boolean;
      reports: number; tests_done: number; tests_running: number; better: number }>(
      `select (select min(created_at) from rounds) as first,
         not exists (select 1 from rounds where data_mode <> $1) as same_mode,
         (select count(*)::int from rounds where status = 'done') as rounds,
         (select count(*)::int from questions) as questions,
         (select count(*)::int from questions where reference_answer is not null) as refs,
         (select count(*)::int from prompts) as prompts,
         (select count(*)::int from harness_reports where status = 'ready') as reports,
         (select count(*)::int from harness_items where test_status = 'done') as tests_done,
         (select count(*)::int from harness_items where test_status = 'running') as tests_running,
         (select count(*)::int from judgments where better_answer is not null) as better`, [mode]),
    period === 'model' ? one<{ active: number; refreshed: number }>(REFRESH_PROGRESS, [mode]) : Promise.resolve(undefined),
  ]);
  const plan = roundPlan(window, settings.dailyRounds);
  const currentPanel = panels.find(panel => panel.judges.length >= COMPARISON_MIN_JUDGES && panel.judges.every(model => JUDGE_MODELS.includes(model)));
  const comparisons = pairs.filter(row => row.id !== LIVE_ID);
  const prod = board.filter((c) => c.grp === 'prod' && c.enabled);
  const models = [...ANSWER_MODELS, ...JUDGE_MODELS];
  const cost = (u: { model: string; input_tokens: string; output_tokens: string }) => costCny(u.model, Number(u.input_tokens), Number(u.output_tokens));
  const partial = totalUsage.some(row => cost(row) === null);
  const partialToday = usage.some(row => cost(row) === null);
  const bands = [['< 60', stats.under60], ['60–<75', stats.under75], ['75–<90', stats.under90], ['≥ 90', stats.top]] as const;
  const spent = usage.reduce((sum, u) => sum + (cost(u) ?? 0), 0);
  const spentAll = totalUsage.reduce((sum, u) => sum + (cost(u) ?? 0), 0);
  const amount = today ? spent : spentAll;
  const unknownPrice = today ? partialToday : partial;
  const callStatus = (model: string) => {
    const count = usage.find(entry => entry.model === model)?.calls ?? 0;
    const limit = callLimit(model, settings);
    const reason = !available(model, JUDGE_MODELS.includes(model) ? 'judge' : 'answer') ? '未配置'
      : disabled.has(model) ? '暂时停用' : count >= limit ? '已达调用上限' : '';
    return `${count} / ${limit} 次${reason ? ' · ' + reason : ''}`;
  };
  const perRound = (yuan: number, rounds: number) => rounds ? `约 ¥${fmt(yuan / rounds, 2)}` : '—';
  // Every model that ever ran, current roster first, so the history of retired ones stays visible.
  const tableModels = [...models, ...totalUsage.map((u) => u.model).filter((m) => !models.includes(m))];

  return (
    <>
      <section className="card" style={{ marginBottom: 16 }}>
        <div className="review-heading">
          <div>
            <span className="tag warn">1.0 总览与控制入口</span>
            <div className="small muted" style={{ marginTop: 4 }}>
              已完整保留原 1.0 总览与全部运行控制（暂停/恢复、立即跑一轮、刷新今日轮数）及 12 个子路由入口。新 Layer 0 确定性沙盒评测位于 <Link href="/">LioLab 2.0 总览</Link>。
            </div>
          </div>
          <Link className="button primary" href="/">前往 LioLab 2.0 总览 →</Link>
        </div>
        <div className="v2-archive-grid" style={{ marginTop: 12 }}>
          {ARCHIVE_LINKS.map((item) => (
            <Link href={item.href} className="card v2-archive-card" key={item.href}>
              <b>{item.title}</b>
              <div className="small muted" style={{ marginTop: 4 }}>{item.desc}</div>
            </Link>
          ))}
        </div>
      </section>

      <SkippedProvidersBanner items={skipped} />

      {settings.paused && (
        <section className={`card notice ${settings.pauseReason ? 'bad' : ''}`} role="status" style={{ marginBottom: 12 }}>
          <b>{settings.pauseReason ? 'Lab 因余额不足自动暂停' : 'Lab 已暂停'}</b>
          {settings.pauseReason && (
            <div className="small">
              {when(settings.pauseReason.at)} · {settings.pauseReason.model}：{settings.pauseReason.error}
              <div>先到对应供应商控制台充值，再点“恢复自动运行”。</div>
            </div>
          )}
          <form action={setPaused} style={{ marginTop: 8 }}>
            <input type="hidden" name="paused" value="0" />
            <button className="primary" type="submit">恢复自动运行</button>
          </form>
        </section>
      )}

      <header className="review-heading">
        <div>
          <div className="small muted">DeepSeek Flash · {ROUND_SOURCES[mode]} · 5 家白名单跨家族双评</div>
          <h1>{{ today: '今日评分', model: '新模型评分', all: '累计评分' }[period]}</h1>
          {period === 'model' && <div className="small muted">{MODEL_EPOCH_LABEL} · 只统计 DeepSeek 换到新模型之后的现役回答</div>}
        </div>
        <div className="actions">
          <Link href="/v1" className="button" aria-current={today ? 'page' : undefined}>今天</Link>
          <Link href="/v1?period=model" className="button" aria-current={period === 'model' ? 'page' : undefined}>新模型</Link>
          <Link href="/v1?period=all" className="button" aria-current={period === 'all' ? 'page' : undefined}>全部历史</Link>
          <form action={runNow}><button type="submit" disabled={!plan.remaining || settings.paused}>立即跑一轮</button></form>
          {!settings.paused && (
            <form action={setPaused}><input type="hidden" name="paused" value="1" /><button type="submit">暂停自动运行</button></form>
          )}
        </div>
      </header>

      <section className="score-strip" aria-label="现役评分统计">
        <div><span>平均分</span><strong>{fmt(stats.mean, 1)}</strong><small>中位数 {fmt(stats.median, 1)}</small></div>
        <div><span>已回答问题</span><strong>{stats.answered}</strong><small>现役回答 {stats.replies} 次</small></div>
        <div><span>已评分问题</span><strong>{stats.scored}</strong><small>未评分 {stats.answered - stats.scored} 题</small></div>
        {period === 'model' ? (
          <div><span>题库重答进度</span><strong>{progress ? `${progress.refreshed} / ${progress.active}` : '—'}</strong><small>新模型已答出的在用题</small></div>
        ) : <div><span>{fakeMode() ? '模拟估算 · 非账单' : today ? '今日费用估算' : '累计估算 · 全 Lab'}</span><strong>¥{fmt(amount, 2)}</strong><small>{unknownPrice ? '仅含已知单价' : totals?.same_mode && stats.answered ? `摊至每题 ¥${fmt(amount / stats.answered, 2)}` : '含评委、出题、实验与报告'}</small></div>}
      </section>

      <section className="card daily-board" aria-label="今日运行">
        <div className="review-heading">
          <b>今日运行 · 北京时间 {window.day}</b>
          <span className={`tag ${settings.paused || !plan.remaining ? 'warn' : 'accent'}`}>{settings.paused ? '已暂停' : plan.message}</span>
        </div>
        <div className="small">
          全天开跑 {window.started} 轮，已完成 {window.completed} 轮。{window.refreshed && `${clockLabel(window.start)} 刷新后已用 ${window.used} 轮。`}
          自动额度剩余 <b>{plan.remaining} / {plan.limit} 轮</b>，按剩余时段分配。各型号调用上限另计。
        </div>
        <div className="daily-models">
          <div><span>当前双评 · 现役均分</span><b>{fmt(currentPanel?.mean, 1)} · {currentPanel?.rounds ?? 0} 轮</b></div>
          {models.map(model => <div key={model}><span>{modelName(model)}</span><b>{callStatus(model)}</b></div>)}
        </div>
        <div className="small muted">双评均分只计两位现任评委都打齐六维分的现役回答，按轮统计。调用数还包括改写、出题和报告等任务。</div>
        {panels.some(panel => panel !== currentPanel) && <div className="small">其他评分组合：{panels.filter(panel => panel !== currentPanel).map(panel =>
          `${panel.judges.map(modelName).join(' + ')} · ${panel.rounds} 轮 · 均分 ${fmt(panel.mean, 1)}`).join('；')}</div>}
        {!window.refreshed && settings.dailyRounds > 0 && !plan.remaining && <details>
          <summary>刷新今日自动轮数</summary>
          <form action={refreshDailyRounds} className="actions">
            <input type="hidden" name="day" value={window.day} />
            <input type="hidden" name="limit" value={settings.dailyRounds} />
            <span>今天仅限一次，额外最多 {settings.dailyRounds} 轮，会产生模型费用。不清零调用次数、成绩或花费。</span>
            <button type="submit">确认刷新今日轮数</button>
          </form>
        </details>}
        {params.refresh === 'changed' && <span role="alert">未刷新：额度、日期或使用情况已变化。</span>}
        {params.refresh === 'busy' && <span role="alert">未刷新：任务正在运行，请等结束后再试。</span>}
      </section>

      <section className="score-distribution card">
        <div>
          <b>分数分布</b>
          <div className="small muted">每题取最近一次成功的现役回答，重答不重复计题。未评不进均分，历史评委可能不同。</div>
        </div>
        {stats.scored ? <div>
          <div className="score-bar" aria-hidden>{bands.map(([label, count]) => <span key={label} style={{ flex: count }} />)}</div>
          <div className="score-key">{bands.map(([label, count]) => <span key={label}>{label} <b>{count}</b></span>)}</div>
        </div> : <span className="muted">暂无评分</span>}
      </section>

      <div className="workbench-section-heading">
        <h2>{scope}逐题评分</h2>
        <div className="actions">
          <Link href={pageUrl(1, false)} className="button" aria-current={!recent ? 'page' : undefined}>低分优先</Link>
          <Link href={pageUrl(1, true)} className="button" aria-current={recent ? 'page' : undefined}>最近回答</Link>
        </div>
      </div>
      <div className="score-list card">
        {rows.map(row => (
          <article className="score-row" key={row.question_id}>
            <Link href={`/rounds/${row.round_id}?reveal=1`} className="score-number">
              <ScoreTag value={row.score} />
              <small>{row.judges} 位评分</small>
            </Link>
            <div>
              <Link className="review-title" href={`/questions/${row.question_id}`}>{row.turns.join(' → ').slice(0, 150)}</Link>
              <div className="small muted">{SOURCE[row.source] ?? row.source} · {SCENARIOS[row.scenario] ?? row.scenario} · {when(row.created_at)} · 答过 {row.replies} 次{row.judges > 0 && ` · ${row.judge_models.map(modelName).join(' + ')}`}</div>
              {row.variants.length > 0 && <div className="tags">{row.variants.map((variant, index) =>
                <span className="small" key={index}>{variant.label} <ScoreTag value={variant.score} /></span>)}</div>}
            </div>
            <div className="review-links small">
              <Link href={`/rounds/${row.round_id}?reveal=1`}>回答与评语 →</Link>
              {row.has_reference ? '已有标准答案' : row.better > 0 && <Link href={`/rounds/${row.round_id}?reveal=1#better`}>{row.better} 份优化答案</Link>}
            </div>
          </article>
        ))}
        {!rows.length && <p className="muted">本页没有已回答的问题。<Link href="/questions?show=all">查看全部题库</Link></p>}
      </div>
      <div className="actions review-pager">
        {page > 1 && <Link href={pageUrl(page - 1)}>上一页</Link>}
        第 {page} 页 · 共 {stats.answered} 题
        {page * size < stats.answered && <Link href={pageUrl(page + 1)}>下一页</Link>}
      </div>

      <section className="card review-agent">
        <div>
          <b>自动改进 · RSI</b>
          <div className="small">{settings.maxProdVariants ? `每 ${settings.evolveEvery} 轮复盘提示词` : '提示词迭代已关闭'}，每 {settings.harnessEvery} 轮分析注入与回答结构。仅在 Lab 复测，不自动上线。</div>
          <div className="small muted">最近 60 轮 · 当前两位评委同题盲评 · 现役 {pairs.find(row => row.id === LIVE_ID)?.questions ?? 0} 题 · 至少 {settings.minRoundsForChampion} 题才迭代</div>
          {comparisons.length === 0 && <div className="small">暂无可比较的提示词变体，不能判断是否提分。</div>}
          {comparisons.map(row => <div className="small" key={row.id}>
            {row.label} · {row.questions} 题 {row.pairs} 对 · 较现役 <b>{row.gain > 0 ? '+' : ''}{fmt(row.gain, 1)} 分</b>
            {' · '}准确性差 {fmt(row.accuracy_delta, 2)} / 4 · 底线未过 {row.violations} 次
          </div>)}
          <div className="small muted">Codex / Claude Code 可读取低分原答、逐轮注入、评委建议与配对结果。仅限授权使用。</div>
        </div>
        <div className="actions">
          <a className="button" href={`/api/export/score-review?period=${period}`} download="lio-score-review.json">下载{{ today: '今日', model: '新模型', all: '历史' }[period]}复盘包 · 最多 10 题</a>
          <Link href="/harness#inject" className="button">做注入实验</Link>
          <form action={harnessNow}><button type="submit">生成改进报告</button></form>
        </div>
      </section>

      <section className="workbench-directions" aria-labelledby="direction-title">
        <div className="workbench-section-heading">
          <h2 id="direction-title">待审核的 Harness 建议</h2>
          <Link href="/harness">所有报告 →</Link>
        </div>
        {directions.length ? (
          <ul className="workbench-list">
            {directions.map((item) => (
              <li key={item.id}>
                <span className={`tag ${item.area === 'skill' ? 'good' : 'accent'}`}>{HARNESS_AREAS[item.area] ?? item.area}</span>
                <div>
                  <Link className="workbench-direction-title" href={`/harness/${item.report_id}#${item.id}`}>{item.title}</Link>
                  {item.problem && <div className="small muted">{item.problem}</div>}
                </div>
                <span className="small muted">{item.delta != null && item.pairs ? `${item.pairs} 对 · ${item.delta > 0 ? '+' : ''}${fmt(item.delta, 1)} 分` : item.test_status === 'done' ? '缺配对分' : item.test_status === 'running' ? '实测中' : '待审核'}</span>
              </li>
            ))}
          </ul>
        ) : <div className="card muted">报告生成后，这里列出提示词、注入和流程方面的建议。</div>}
      </section>

      <details className="card workbench-diagnostics">
      <summary>调用与费用明细 · 今日 ¥{fmt(spent, 2)}{partialToday && '（部分）'}</summary>
      <RuntimePanel initial={status} fake={fakeMode()} />
      <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(260px, 100%), 1fr))' }}>
        <div className="card">
          <div className="small muted">累计（自 {totals?.first ? when(totals.first) : '—'} Lab 设立起）</div>
          <div style={{ fontSize: 28, fontWeight: 600 }}>¥{fmt(spentAll, 2)}{partial && "（部分）"}</div>
          <div>完成 <b>{totals?.rounds ?? 0}</b> 轮 · 平均每轮 {perRound(spentAll, totals?.rounds ?? 0)}</div>
          <div className="small muted" style={{ marginTop: 6 }}>
            题库 {totals?.questions ?? 0} 道 · 标准答案 {totals?.refs ?? 0} 道 · 评委优化答案 {totals?.better ?? 0} 份<br />
            提示词版本 {totals?.prompts ?? 0} 个 · Harness 报告 {totals?.reports ?? 0} 份 · 实验已测完 {totals?.tests_done ?? 0} 条、在测 {totals?.tests_running ?? 0} 条
          </div>
        </div>
        <div className="card">
          <div className="small muted">今天（中国时间）</div>
          <div style={{ fontSize: 28, fontWeight: 600 }}>¥{fmt(spent, 2)}{partialToday && "（部分）"}</div>
          <div>全天已跑 <b>{window.started}</b> 轮（完成 {window.completed}）· 平均每轮 {perRound(spent, window.completed)}</div>

        </div>
      </div>
      <table style={{ marginTop: 12 }}>
        <thead><tr><th>模型</th><th className="num">今天调用 / 上限</th><th className="num">今天失败</th><th className="num">今天费用</th><th className="num">累计调用</th><th className="num">累计费用</th></tr></thead>
        <tbody>
          {tableModels.map((model) => {
            const u = usage.find((row) => row.model === model);
            const t = totalUsage.find((row) => row.model === model);
            const active = models.includes(model);
            return (
              <tr key={model} className={active ? undefined : 'muted'}>
                <td>{model}{active ? '' : '（已停用）'}</td>
                <td className="num">{active ? `${u?.calls ?? 0} / ${callLimit(model, settings)}` : u?.calls ?? 0}</td>
                <td className="num">{u?.failures ? <span className="tag bad">{u.failures}</span> : 0}</td>
                <td className="num">{u && cost(u) !== null ? `¥${fmt(cost(u), 1)}` : '—'}</td>
                <td className="num">{t?.calls ?? 0}</td>
                <td className="num">{t && cost(t) !== null ? `¥${fmt(cost(t), 1)}` : '—'}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="small muted">费用是全 Lab 累计估算，不是账单；缺单价不计入合计。每题按已回答题数分摊，有不同来源轮次时不分摊。费用按各家刊例价和记录的 token 估算，不含缓存折扣；平均每轮把出题、改提示词和写报告的花费也摊进去了。</p>

      </details>
      <details className="card workbench-diagnostics">
        <summary>上线组（现役、提示词变体和 Harness 实验，最近 60 轮）</summary>
        <table>
          <thead>
            <tr><th>选手</th><th className="num">轮数</th><th className="num">综合分</th><th className="num">评审均分</th><th className="num">代码检查</th></tr>
          </thead>
          <tbody>
            {prod.map((c) => (
              <tr key={c.id}>
                <td>{c.label}</td>
                <td className="num">{c.n}</td>
                <td className="num"><ScoreTag value={c.composite} /></td>
                <td className="num">{fmt(c.jury)}</td>
                <td className="num">{c.rules === null ? '—' : `${fmt(c.rules * 100)}%`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>

      <h2>事件</h2>
      <div className="card">
        {events.map((e, i) => (
          <div className="event" key={i}><span className="muted">{when(e.at)}</span>　<span className={`tag ${e.kind === 'error' ? 'bad' : ''}`}>{EVENT_NAMES[e.kind] ?? e.kind}</span>　{e.message}</div>
        ))}
      </div>
    </>
  );
}

const EVENT_NAMES: Record<string, string> = {
  error: '错误', evolve: '提示词迭代', generate: '出题', harness: 'Harness', manual: '手动', question: '题目',
  recommend: '推荐', retire: '停用', rule: '规则', settings: '设置', decision: '意图识别', seed: '初始化',
};
