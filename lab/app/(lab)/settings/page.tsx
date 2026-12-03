import { getSettings, q, sourceCommit } from '@/lib/db';
import { callLimit } from '@/lib/config';
import { keyStatus } from '@/lib/models';
import { updateSettings } from '../../actions';
import { when } from '../../ui';

export default async function SettingsPage() {
  const keys = keyStatus();
  const [settings, usage, health] = await Promise.all([
    getSettings(),
    q<{ model: string; calls: number; failures: number; input_tokens: string; output_tokens: string }>(
    `select model, calls, failures, input_tokens, output_tokens from usage
     where day = (now() at time zone 'Asia/Shanghai')::date order by calls desc`),
    q<{ model: string; consecutive_failures: number; disabled_until: string | null; last_error: string | null }>(
    `select * from model_health where consecutive_failures > 0 order by consecutive_failures desc`),
  ]);
  return (
    <>
      <h1>设置</h1>
      <h2>六家供应商的密钥</h2>
      <p className="small muted">在 Vercel 项目 Settings → Environment Variables 里按下表的变量名填写（Production 和 Preview 都勾上），保存后重新部署才生效。没填密钥的供应商，它的选手和裁判自动跳过，不算失败。</p>
      <table>
        <thead><tr><th>供应商</th><th>密钥变量</th><th>状态</th><th>接口地址（可用对应的 _BASE_URL 变量改）</th></tr></thead>
        <tbody>
          {keys.providers.map((p) => (
            <tr key={p.id}>
              <td>{p.name}<div className="small muted">模型写成 {p.id}/…</div></td>
              <td className="small"><code>{p.keyEnv}</code>{p.id === 'google' && <div className="muted">或 GEMINI_API_KEY</div>}</td>
              <td>{p.ready ? <span className="tag good">已配置</span> : <span className="tag">未配置</span>}</td>
              <td className="small muted">{p.base}<div><a href={p.console} target="_blank" rel="noreferrer">去控制台拿密钥</a></div></td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="small muted" style={{ marginTop: 8 }}>
        {keys.fake && <span className="tag warn" style={{ marginRight: 6 }}>假模型模式</span>}
        密钥只在环境变量里，页面上不显示也不能修改。火山方舟的模型名可以写控制台里的模型 ID，也可以写你建的推理接入点 ID（ep-…）。现役提示词来自仓库提交 {sourceCommit.slice(0, 8)}。
      </div>

      <h2>运行参数</h2>
      <form action={updateSettings} className="card grid" style={{ gap: 10 }}>
        <label className="field">裁判池（每行一个；每轮从不同厂商里随机抽几位，裁判不给同厂商的回答打分）<textarea name="judges" defaultValue={settings.judges.join('\n')} style={{ minHeight: 140 }} /></label>
        <label className="field">出题模型（轮流）<textarea name="generators" defaultValue={settings.generators.join('\n')} /></label>
        <label className="field">反思模型（改提示词，轮流）<textarea name="reflectors" defaultValue={settings.reflectors.join('\n')} /></label>
        <div className="row">
          <label className="field">每轮几位裁判<input type="number" name="judgesPerRound" defaultValue={settings.judgesPerRound} /></label>
          <label className="field">每轮几个参照组选手<input type="number" name="refPerRound" defaultValue={settings.refPerRound} /></label>
          <label className="field">每轮几个格式/思考实验选手（会带上各自的基线）<input type="number" name="trialPerRound" defaultValue={settings.trialPerRound} /></label>
          <label className="field">每个模型每天最多调用（实验选手最多用其中 70%）<input type="number" name="dailyCallLimit" defaultValue={settings.dailyCallLimit} /></label>
          <label className="field">现役模型每天最多调用（上线组每轮都上，单独计）<input type="number" name="liveCallLimit" defaultValue={settings.liveCallLimit} /></label>
          <label className="field">每几轮提一版新提示词<input type="number" name="evolveEvery" defaultValue={settings.evolveEvery} /></label>
          <label className="field">每几轮出一批新题<input type="number" name="generateEvery" defaultValue={settings.generateEvery} /></label>
          <label className="field">模型出题保有量<input type="number" name="generatedPoolTarget" defaultValue={settings.generatedPoolTarget} /></label>
          <label className="field">上线组最多几个变体<input type="number" name="maxProdVariants" defaultValue={settings.maxProdVariants} /></label>
        </div>
        <h3 style={{ margin: '6px 0 0' }}>Harness 报告</h3>
        <label className="field">分析模型（每份报告从不同厂商里抽几位，各自独立出方案）<textarea name="analysts" defaultValue={settings.analysts.join('\n')} /></label>
        <label className="field">汇总模型（尽量选和分析师不同厂商的一位）<textarea name="synthesizers" defaultValue={settings.synthesizers.join('\n')} /></label>
        <div className="row">
          <label className="field">每份报告几位分析师<input type="number" name="analystsPerReport" defaultValue={settings.analystsPerReport} /></label>
          <label className="field">每几轮写一份报告<input type="number" name="harnessEvery" defaultValue={settings.harnessEvery} /></label>
          <label className="field">证据包覆盖最近几轮<input type="number" name="harnessWindow" defaultValue={settings.harnessWindow} /></label>
          <label className="field">提示词实测跑几轮<input type="number" name="harnessTestRounds" defaultValue={settings.harnessTestRounds} /></label>
          <label className="field">同时实测几条（0 = 不实测）<input type="number" name="maxHarnessTests" defaultValue={settings.maxHarnessTests} /></label>
        </div>
        <div><button className="primary" type="submit">保存</button></div>
      </form>

      <h2>今天的调用（中国时间）</h2>
      <table>
        <thead><tr><th>模型</th><th className="num">调用</th><th className="num">失败</th><th className="num">输入 token</th><th className="num">输出 token</th></tr></thead>
        <tbody>
          {usage.map((u) => (
            <tr key={u.model}><td>{u.model}</td><td className="num">{u.calls} / {callLimit(u.model, settings)}</td><td className="num">{u.failures}</td><td className="num">{Number(u.input_tokens).toLocaleString()}</td><td className="num">{Number(u.output_tokens).toLocaleString()}</td></tr>
          ))}
          {!usage.length && <tr><td colSpan={5} className="muted">今天还没有调用。</td></tr>}
        </tbody>
      </table>
      <p className="small muted">费用以各家控制台的账单为准；这里只计次数和 token。</p>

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
