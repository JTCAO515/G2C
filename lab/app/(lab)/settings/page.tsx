import { SKIP_REASON_LABELS } from '@/lib/billing';
import { getSettings, q, sourceCommit } from '@/lib/db';
import { LIVE_ID, callLimit } from '@/lib/config';
import { canAnswer, canJudge, REPORT_REVIEWERS } from '@/lib/model-policy';
import { MODEL_CATALOG, catalogModelStatus } from '@/lib/model-catalog';
import { runtimeStatus } from '@/lib/runtime-status';
import { splitModel, thinkingMode, type Depth } from '@/lib/providers';
import { keyStatus, skippedProviders } from '@/lib/models';
import { resetProviderCooldown, updateSettings } from '../../actions';
import { SkippedProvidersBanner } from '../../skipped-providers-banner';
import { when } from '../../ui';

export default async function SettingsPage() {
  const keys = keyStatus();
  const [settings, usage, health, active, contestants, skipped] = await Promise.all([
    getSettings(),
    q<{ model: string; calls: number; failures: number; input_tokens: string; output_tokens: string }>(
    `select model, calls, failures, input_tokens, output_tokens from usage
     where day = (now() at time zone 'Asia/Shanghai')::date order by calls desc`),
    q<{ model: string; consecutive_failures: number; disabled_until: string | null; last_error: string | null }>(
    `select * from model_health where consecutive_failures > 0 order by consecutive_failures desc`),
    runtimeStatus(),
    q<{ id: string; model: string; grp: string; thinking: boolean; depth: Depth | null }>(
      `select id, model, grp, thinking, depth from contestants where enabled and grp <> 'matrix'`),
    skippedProviders(),
  ]);
  const skippedByProvider = new Map(skipped.map((entry) => [entry.provider, entry]));
  const roles = [
    ['裁判', settings.judges], ['出题', settings.generators], ['提示词反思', settings.reflectors],
    ['Harness 分析', settings.analysts], ['报告汇总', settings.synthesizers],
  ] as const;
  const modelIds = [...new Set([
    ...MODEL_CATALOG.map((entry) => entry.model),
    ...contestants.map((contestant) => contestant.model),
    ...roles.flatMap(([, models]) => models),
  ])];
  return (
    <>
      <h1>设置</h1>
      <SkippedProvidersBanner items={skipped} />
      <h2>供应商连接（5 家白名单）</h2>
      <p className="small muted">仅允许运行时调用 OpenAI、Google、DashScope、DeepSeek、腾讯混元 5 家供应商；Anthropic / 火山 / 智谱 / 月之暗面仅保留历史只读记录。任一 Key 余额不足、配额耗尽或无效时，仅自动跳过该供应商 6 小时（不暂停整个 Lab、不写入 0 分或残缺结果）。</p>
      <div className="v2-table-scroll">
      <table>
        <thead><tr><th>供应商</th><th>密钥变量</th><th>状态</th><th>接口地址（可用对应的 _BASE_URL 变量改）</th></tr></thead>
        <tbody>
          {keys.providers.map((p) => {
            const skipInfo = skippedByProvider.get(p.id);
            return (
              <tr key={p.id}>
                <td>{p.name}<div className="small muted">模型写成 {p.id}/…</div></td>
                <td className="small"><code>{p.keyEnv}</code></td>
                <td>
                  {skipInfo ? (
                    <div className="grid" style={{ gap: 6 }}>
                      <span className="tag warn">{SKIP_REASON_LABELS[skipInfo.reason]} · 已自动跳过</span>
                      <span className="small muted">冷却至 {when(skipInfo.disabled_until)}</span>
                      <form action={resetProviderCooldown} className="inline">
                        <input type="hidden" name="provider" value={p.id} />
                        <button type="submit">已充值，重新启用</button>
                      </form>
                    </div>
                  ) : p.ready ? <span className="tag good">已配置</span> : <span className="tag">未配置</span>}
                </td>
                <td className="small muted">{p.base}<div><a href={p.console} target="_blank" rel="noreferrer">去控制台拿密钥</a></div></td>
              </tr>
            );
          })}
        </tbody>
      </table>
      </div>
      <div className="small muted" style={{ marginTop: 8 }}>
        {keys.fake && <span className="tag warn" style={{ marginRight: 6 }}>假模型模式</span>}
        密钥只在环境变量里，页面上不显示也不能修改。现役提示词来自仓库提交 {sourceCommit.slice(0, 8)}。
      </div>

      <h2>模型目录与运行名单</h2>
      <p className="small muted">严格锁定 5 家白名单：现役答题固定 DeepSeek Flash（不可替补，没钱干净跳过本轮）；双盲主裁判按 OpenAI GPT-6.3 Astra → Google Gemini 4 Argon → DashScope Qwen 4 Max → 混元 HY4 挑前 2 家跨家族有余额健康模型；作者/反思/Harness/ELI5 按 Gemini 4 Argon → GPT-6.3 Astra → Qwen 4 Max → HY4 → DeepSeek V4 Pro 顺延；50 题初筛按 Gemini 4 Carbon → GPT-6.2 Sol → HY4 Flash → Qwen 3.8 Flash 顺延。历史记录（含 anthropic/*）保持只读兼容。</p>
      {keys.providers.map((provider) => (
        <section className="card model-provider" key={provider.id}>
          <h3>{provider.name}</h3>
          <table>
            <thead><tr><th>具体型号</th><th>用途</th><th>状态与角色</th><th>Lab 的思考配置</th></tr></thead>
            <tbody>
              {modelIds.filter((model) => splitModel(model).provider?.id === provider.id).map((model) => {
                const entry = MODEL_CATALOG.find((candidate) => candidate.model === model);
                const seats = contestants.filter((contestant) => contestant.model === model);
                const enabled = [
                  ...(seats.some((seat) => seat.id === LIVE_ID) ? ['现役答题'] : []),
                  ...(seats.some((seat) => seat.grp === 'ref') ? ['参照答题'] : []),
                  ...(seats.some((seat) => seat.grp === 'trial') ? ['思考实测'] : []),
                  ...(REPORT_REVIEWERS.includes(model) ? ['报告评审'] : []),
                  ...roles.filter(([, models]) => models.includes(model)).map(([label]) => label),
                ];
                const configurations = [...new Set(seats.map((seat) => thinkingMode(model, seat.thinking, seat.depth)))];
                const missing = entry && canAnswer(model) ? catalogModelStatus(entry) : !provider.ready && !keys.fake ? '缺密钥' : null;
                return (
                  <tr key={model}>
                    <td><strong>{entry?.name ?? splitModel(model).id}</strong><div className="small muted"><code>{model}</code></div></td>
                    <td>{entry?.use ?? '已保存的 Lab 配置'}</td>
                    <td>
                      {active.active?.models.includes(model) && <span className="tag good">执行中</span>}
                      {missing && <span className="tag warn">{missing}</span>}
                      <div className="small">{enabled.join(' · ') || (canJudge(model) ? '仅裁判' : canAnswer(model) ? '实验候选' : '不参加本轮')}</div>
                    </td>
                    <td className="small">{configurations.join(' · ') ||
                      (entry?.depth ? thinkingMode(model, entry.depth !== 'off', entry.depth) : '供应商默认')}
                      {entry && <div><a href={entry.docs} target="_blank" rel="noreferrer">供应商文档</a></div>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </section>
      ))}

      <h2>运行参数</h2>
      <form action={updateSettings} className="card grid" style={{ gap: 10 }}>
        <p className="small muted">主裁判顺位池：{settings.judges.join(' → ')}（每轮挑前 {settings.judgesPerRound} 家跨家族有余额健康模型）。</p>
        <div className="row">
          <label className="field">每日自动轮数（全天分配，每轮一道题）<input type="number" name="dailyRounds" defaultValue={settings.dailyRounds} /></label>
          <label className="field">评委模型每天最多调用（每家）<input type="number" name="dailyCallLimit" defaultValue={settings.dailyCallLimit} /></label>
          <label className="field">DeepSeek Flash 每天最多调用（现役、变体和实验共用）<input type="number" name="liveCallLimit" defaultValue={settings.liveCallLimit} /></label>
          <label className="field">每几轮提一版新提示词<input type="number" name="evolveEvery" defaultValue={settings.evolveEvery} /></label>
          <label className="field">每几轮出一批新题<input type="number" name="generateEvery" defaultValue={settings.generateEvery} /></label>
          <label className="field">模型出题保有量（0 = 不出题）<input type="number" name="generatedPoolTarget" defaultValue={settings.generatedPoolTarget} /></label>
          <label className="field">上线组最多几个变体<input type="number" name="maxProdVariants" defaultValue={settings.maxProdVariants} /></label>
        </div>
        <h3 style={{ margin: '6px 0 0' }}>Harness 报告</h3>
        <p className="small muted">作者顺位池自动分析证据包并汇总成报告，独立复核顺位池优先避开作者厂商复核。</p>
        <div className="row">
          <label className="field">每几轮写一份报告<input type="number" name="harnessEvery" defaultValue={settings.harnessEvery} /></label>
          <label className="field">证据包覆盖最近几轮<input type="number" name="harnessWindow" defaultValue={settings.harnessWindow} /></label>
          <label className="field">每个实验配对几轮<input type="number" name="harnessTestRounds" defaultValue={settings.harnessTestRounds} /></label>
          <label className="field">同时实测几条（0 = 不实测）<input type="number" name="maxHarnessTests" defaultValue={settings.maxHarnessTests} /></label>
        </div>
        <div><button className="primary" type="submit">保存</button></div>
      </form>

      <h2>今天的调用（中国时间）</h2>
      <table>
        <thead><tr><th>模型</th><th className="num">调用</th><th className="num">失败</th><th className="num">输入 token</th><th className="num">输出 token</th></tr></thead>
        <tbody>
          {usage.map((u) => {
            const limit = callLimit(u.model, settings);
            return <tr key={u.model}><td>{u.model}</td><td className="num">{u.calls} / {Number.isFinite(limit) ? limit : '不限'}</td><td className="num">{u.failures}</td><td className="num">{Number(u.input_tokens).toLocaleString()}</td><td className="num">{Number(u.output_tokens).toLocaleString()}</td></tr>;
          })}
          {!usage.length && <tr><td colSpan={5} className="muted">今天还没有调用。</td></tr>}
        </tbody>
      </table>
      <p className="small muted">费用以各家控制台的账单为准；这里只计次数和 token。</p>

      <h2>历史页面（只读，不再运行）</h2>
      <p className="small muted">
        <a href="/routing">模型评分卡</a> · <a href="/speed">速度与费用</a> · <a href="/trials">回答格式与思考档</a> · <a href="/decision">意图识别</a> ·{' '}
        <a href="/harness/compare">跨模型对照</a> · <a href="/contestants">选手</a> · <a href="/review">抽查队列</a>
      </p>

      {health.length > 0 && (
        <>
          <h2>出过错的模型</h2>
          <table>
            <tbody>
              {health.map((h) => (
                <tr key={h.model}>
                  <td>{h.model}</td>
                  <td className="small">连续失败 {h.consecutive_failures} 次{h.disabled_until && new Date(h.disabled_until) > new Date() ? `，暂停到 ${when(h.disabled_until)}` : ''}</td>
                  <td className="small muted">{h.last_error}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </>
  );
}
