import { getSettings, q, sourceCommit } from '@/lib/db';
import { keyStatus } from '@/lib/models';
import { updateSettings } from '../../actions';
import { when } from '../../ui';

export default async function SettingsPage() {
  const settings = await getSettings();
  const keys = keyStatus();
  const usage = await q<{ model: string; calls: number; failures: number; input_tokens: string; output_tokens: string }>(
    `select model, calls, failures, input_tokens, output_tokens from usage
     where day = (now() at time zone 'Asia/Shanghai')::date order by calls desc`);
  const health = await q<{ model: string; consecutive_failures: number; disabled_until: string | null; last_error: string | null }>(
    `select * from model_health where consecutive_failures > 0 order by consecutive_failures desc`);
  return (
    <>
      <h1>设置</h1>
      <h2>密钥</h2>
      <div className="card small grid" style={{ gap: 4 }}>
        <div>Vercel AI Gateway：{keys.gateway ? <span className="tag good">已配置</span> : <span className="tag bad">未配置</span>}　（AI_GATEWAY_API_KEY，或部署在 Vercel 上时自动使用项目身份）</div>
        <div>百炼直连：{keys.dashscope ? <span className="tag good">已配置</span> : <span className="tag">未配置</span>}　（DASHSCOPE_API_KEY，只有写成 dashscope/… 的选手用）</div>
        {keys.fake && <div><span className="tag warn">假模型模式</span>　LAB_FAKE_MODELS=1：回答和分数都是随机生成的，只用来试页面。</div>}
        <div className="muted">密钥只在 Vercel 环境变量里设置，页面上不显示也不能修改。现役提示词来自仓库提交 {sourceCommit.slice(0, 8)}。</div>
      </div>

      <h2>运行参数</h2>
      <form action={updateSettings} className="card grid" style={{ gap: 10 }}>
        <label className="field">裁判池（每行一个；每轮从不同厂商里随机抽几位，裁判不给同厂商的回答打分）<textarea name="judges" defaultValue={settings.judges.join('\n')} style={{ minHeight: 140 }} /></label>
        <label className="field">出题模型（轮流）<textarea name="generators" defaultValue={settings.generators.join('\n')} /></label>
        <label className="field">反思模型（改提示词，轮流）<textarea name="reflectors" defaultValue={settings.reflectors.join('\n')} /></label>
        <div className="row">
          <label className="field">每轮几位裁判<input type="number" name="judgesPerRound" defaultValue={settings.judgesPerRound} /></label>
          <label className="field">每轮几个参照组选手<input type="number" name="refPerRound" defaultValue={settings.refPerRound} /></label>
          <label className="field">每个模型每天最多调用<input type="number" name="dailyCallLimit" defaultValue={settings.dailyCallLimit} /></label>
          <label className="field">每几轮提一版新提示词<input type="number" name="evolveEvery" defaultValue={settings.evolveEvery} /></label>
          <label className="field">每几轮出一批新题<input type="number" name="generateEvery" defaultValue={settings.generateEvery} /></label>
          <label className="field">模型出题保有量<input type="number" name="generatedPoolTarget" defaultValue={settings.generatedPoolTarget} /></label>
          <label className="field">上线组最多几个变体<input type="number" name="maxProdVariants" defaultValue={settings.maxProdVariants} /></label>
        </div>
        <div><button className="primary" type="submit">保存</button></div>
      </form>

      <h2>今天的调用（中国时间）</h2>
      <table>
        <thead><tr><th>模型</th><th className="num">调用</th><th className="num">失败</th><th className="num">输入 token</th><th className="num">输出 token</th></tr></thead>
        <tbody>
          {usage.map((u) => (
            <tr key={u.model}><td>{u.model}</td><td className="num">{u.calls} / {settings.dailyCallLimit}</td><td className="num">{u.failures}</td><td className="num">{Number(u.input_tokens).toLocaleString()}</td><td className="num">{Number(u.output_tokens).toLocaleString()}</td></tr>
          ))}
          {!usage.length && <tr><td colSpan={5} className="muted">今天还没有调用。</td></tr>}
        </tbody>
      </table>
      <p className="small muted">费用以 Vercel AI Gateway 和百炼控制台的账单为准；这里只计次数和 token。</p>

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
