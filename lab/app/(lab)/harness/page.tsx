import { G2C_PROMPTS } from '@/lib/g2c-prompts';
import Link from 'next/link';
import { SCENARIOS } from '@/lib/config';
import { getSettings, one, q } from '@/lib/db';
import { harnessMap, type PairedResult } from '@/lib/harness';
import { harnessNow, queueInjection, queuePromptTrial } from '../../actions';
import { fmt, when } from '../../ui';

const blocks = harnessMap.prompt_blocks.filter((block) => block.in_lab_zh || block.in_lab_en);

function ExperimentVariant({ alternate = false }: { alternate?: boolean }) {
  const suffix = alternate ? '_b' : '';
  return (
    <fieldset className="experiment-variant">
      <legend>{alternate ? '变体 B（可选）' : '变体 A'}</legend>
      <label className="field">名称<input name={`title${suffix}`} type="text" maxLength={120} required={!alternate} /></label>
      <div className="row">
        <label className="field">Harness 提示词块
          <select name={`block${suffix}`} defaultValue="OPENING">
            {blocks.map((block) => <option value={block.name} key={block.name}>{block.name}{block.invariant ? '（仅追加）' : ''}</option>)}
          </select>
        </label>
        <label className="field">改法
          <select name={`kind${suffix}`}><option value="prompt_append">追加</option><option value="prompt_replace">整块替换</option></select>
        </label>
      </div>
      <label className="field">提示词、结构或 Skill 指令<textarea name={`new_text${suffix}`} maxLength={4000} required={!alternate} /></label>
    </fieldset>
  );
}

function InjectionVariant({ alternate = false }: { alternate?: boolean }) {
  const suffix = alternate ? '_b' : '';
  return (
    <fieldset className="experiment-variant">
      <legend>{alternate ? '方案 B（可选，同一触发条件）' : '方案 A'}</legend>
      <label className="field">名称<input name={`title${suffix}`} type="text" maxLength={120} required={!alternate} placeholder={alternate ? '例如：事实卡 + 思考 max' : '例如：离境退税事实卡'} /></label>
      <label className="field">注入内容（英文为宜；事实卡只写有把握的稳定规则，并注明以官方为准）
        <textarea name={`new_text${suffix}`} maxLength={2400} placeholder="一张事实卡或一段回答指引。只写有官方出处的稳定规则，写明以官方为准；拿不准的数字改写成去哪里核实。" />
      </label>
      <label className="field">思考档
        <select name={`depth${suffix}`} defaultValue="">
          <option value="">不变（现役 low）</option>
          <option value="max">max</option>
          <option value="high">high</option>
          <option value="off">关闭思考</option>
        </select>
      </label>
      <label className="field">底稿提示词
        <select name={`base${suffix}`} defaultValue="">
          <option value="">现役（只在命中的题上场）</option>
          {Object.entries(G2C_PROMPTS).map(([id, prompt]) => <option key={id} value={id}>{prompt.label}（所有题上场，每轮都用）</option>)}
        </select>
      </label>
    </fieldset>
  );
}

const STATUS: Record<string, [string, string]> = {
  analyzing: ['分析中', 'warn'],
  synthesizing: ['等待汇总', 'warn'],
  ready: ['已完成', 'good'],
  failed: ['失败', 'bad'],
};

export default async function HarnessPage({ searchParams }: { searchParams: Promise<{ prompt_error?: string; inject_error?: string; question?: string }> }) {
  const params = await searchParams;
  const [settings, reports, tests, rounds, requested, lastMark, questions] = await Promise.all([
    getSettings(),
    q<{ id: string; status: string; trigger: string; window_rounds: number; summary: string | null; error: string | null; created_at: string; synthesizer: string | null; items: number; adopted: number; rejected: number; pending: number }>(
    `select r.id, r.status, r.trigger, r.window_rounds, r.summary, r.error, r.created_at, r.synthesizer,
       count(i.id)::int as items, count(i.id) filter (where i.decision = 'adopt')::int as adopted,
       count(i.id) filter (where i.decision = 'reject')::int as rejected,
       count(i.id) filter (where i.decision = 'pending')::int as pending
     from harness_reports r left join harness_items i on i.report_id = r.id group by r.id order by r.created_at desc limit 50`),
    q<{ id: string; report_id: string; title: string; test_status: string; test_result: PairedResult | null; contestant_id: string | null }>(
    `select id, report_id, title, test_status, test_result, contestant_id from harness_items where test_status in ('running', 'queued')
     order by test_status desc, created_at`),
    one<{ value: number }>(`select (value)::int as value from settings where key = 'rounds'`),
    one(`select key from settings where key = 'harness:requested'`),
    one<{ round_mark: number }>(`select round_mark from harness_reports where status <> 'failed' and trigger <> 'manual_prompt' order by created_at desc limit 1`),
    q<{ id: string; turns: string[]; scenario: string; locale: string }>(
      `select id, turns, scenario, locale from questions where status = 'active'
       order by (id = $1) desc, priority desc, created_at desc limit 150`, [params.question ?? '']),
  ]);
  const sinceLast = (rounds?.value ?? 0) - (lastMark?.round_mark ?? 0);

  return (
    <>
      <h1>Harness 实验</h1>
      <p className="small muted">
        研究每次提问时该给 DeepSeek 注入什么：哪类问题加哪张事实卡或回答指引、要不要提高思考档、提示词块怎么改。每个实验只在命中的题上和现役同轮作答，
        由同两位评委打分，配对 {settings.harnessTestRounds} 轮后给出分差。每 {settings.harnessEvery} 轮 Claude 和千问还会根据最近 {settings.harnessWindow} 轮写一份改进报告。
        采纳的条目导出给 Claude Code 在 G2C 里实现，工作台不改产品代码。
      </p>
      <div className="actions" style={{ marginBottom: 12 }}>
        <form action={harnessNow}><button className="primary" type="submit">立即生成报告</button></form>
        <span className="small muted">
          距上一份 {sinceLast} / {settings.harnessEvery} 轮。{requested ? '已排队，5 分钟内开始。' : ''}生成约需 3–10 分钟。提示词基线 {harnessMap.source_commit.slice(0, 8)}。
        </span>
      </div>

      <section className="card workbench-prompt" id="inject" aria-labelledby="inject-title">
        <h2 id="inject-title">按题型注入</h2>
        <p className="small muted">选触发条件（题型、关键词，都填则同时满足），写要注入的内容或选思考档。命中的题优先出给实验；题库里没有命中的题时，出题模型会补几道。</p>
        {params.inject_error && <div className="notice" role="alert">{params.inject_error}</div>}
        <form action={queueInjection} className="grid">
          <div className="field">题型
            <div className="actions">
              {Object.entries(SCENARIOS).map(([id, name]) => (
                <label className="pick" key={id}><input type="checkbox" name="scenarios" value={id} /> {name}</label>
              ))}
            </div>
          </div>
          <label className="field">关键词（游客原话里出现任一个即命中；中英文都写，逗号分隔）
            <input name="keywords" type="text" placeholder="退税, tax refund, VAT refund" />
          </label>
          <label className="pick"><input type="checkbox" name="rule" value="c2-max-v3" /> 改用 G2C 定向 max 规则 v3 判定（票 #2439：逐轮看游客最新一条消息，命中的轮用所选思考档，其余仍用 low；勾选后题型和关键词不再生效）</label>
          <div className="experiment-variants"><InjectionVariant /><InjectionVariant alternate /></div>
          <div><button type="submit" className="primary">开始注入实验</button></div>
        </form>
      </section>

      <section className="card workbench-prompt" id="prompt-trial" aria-labelledby="prompt-trial-title">
        <h2 id="prompt-trial-title">改一个提示词块</h2>
        <p className="small muted">现役为基线，对所有题生效。A、B 各改一个块，可以比较提示词、回答结构或 Skill 指令。</p>
        {params.prompt_error && <div className="notice" role="alert">{params.prompt_error}</div>}
        <form action={queuePromptTrial} className="grid">
          <label className="field">对照题目
            <select name="question_id" defaultValue={questions.some((question) => question.id === params.question) ? params.question : ''}>
              <option value="">随题库轮转，验证普遍效果</option>
              {questions.map((question) => (
                <option key={question.id} value={question.id}>
                  {SCENARIOS[question.scenario] ?? question.scenario} · {question.locale.toUpperCase()} · {question.turns.join(' → ').slice(0, 100)}
                </option>
              ))}
            </select>
          </label>
          <div className="experiment-variants"><ExperimentVariant /><ExperimentVariant alternate /></div>
          <div><button type="submit" className="primary">加入配对实验</button></div>
        </form>
      </section>

      {tests.length > 0 && (
        <>
          <h2>正在跑的实验</h2>
          <table>
            <thead><tr><th>建议</th><th>状态</th><th className="num">配对轮数</th><th className="num">较现役</th><th className="num">评审差</th></tr></thead>
            <tbody>
              {tests.map((t) => (
                <tr key={t.id}>
                  <td><Link href={`/harness/${t.report_id}#${t.id}`}>{t.title}</Link></td>
                  <td>{t.test_status === 'running' ? <span className="tag warn">实测中</span> : <span className="tag">排队</span>}</td>
                  <td className="num">{t.test_result && !t.test_result.sample_rounds ? '待重算' : `${t.test_result?.n ?? 0} / ${settings.harnessTestRounds}`}</td>
                  <td className="num">{t.test_result?.sample_rounds && t.test_result.delta !== null ? `${t.test_result.delta >= 0 ? '+' : ''}${fmt(t.test_result.delta, 1)}` : '—'}</td>
                  <td className="num">{t.test_result?.sample_rounds && t.test_result.jury_delta !== null ? `${t.test_result.jury_delta >= 0 ? '+' : ''}${fmt(t.test_result.jury_delta, 1)}` : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      <h2>历次报告</h2>
      <table>
        <thead><tr><th>时间</th><th>状态</th><th>摘要</th><th className="num">建议</th><th className="num">采纳</th><th className="num">未决定</th></tr></thead>
        <tbody>
          {reports.map((r) => (
            <tr key={r.id}>
              <td className="small muted">{when(r.created_at)}<div>{r.trigger === 'manual_prompt' ? '提示词实验' : `${r.trigger === 'manual' ? '手动报告' : '自动报告'} · ${r.window_rounds} 轮`}</div></td>
              <td><span className={`tag ${STATUS[r.status]?.[1] ?? ''}`}>{STATUS[r.status]?.[0] ?? r.status}</span></td>
              <td className="small">
                <Link href={`/harness/${r.id}`}>{r.id}</Link>
                {r.status === 'failed' ? <span className="muted">{r.error}</span> : <span className="muted">{(r.summary ?? '').slice(0, 120)}</span>}
              </td>
              <td className="num">{r.items}</td>
              <td className="num">{r.adopted}</td>
              <td className="num">{r.pending}</td>
            </tr>
          ))}
          {!reports.length && <tr><td colSpan={6} className="muted">暂无报告。满 {settings.harnessEvery} 轮自动生成，或手动生成（至少 10 轮）。</td></tr>}
        </tbody>
      </table>
    </>
  );
}
