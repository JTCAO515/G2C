'use client';

import { useEffect, useState } from 'react';
import { HUMAN_BINARY_CHECK_DEFS } from '@/lib/v2/triage';
import type {
  V2HumanBinaryChecks,
  V2PromotedCase,
  V2TriageDecision,
  V2TriageExample,
  V2TriageReport,
} from '@/lib/v2/types';

interface Props {
  report: V2TriageReport;
  initialDecisions: V2TriageDecision[];
  initialPromoted: V2PromotedCase[];
  triageSource: 'db' | 'snapshot';
  decisionsSource: 'db' | 'snapshot';
  promotedSource: 'db' | 'snapshot';
  dbSchema: string | null;
}

const DEFAULT_BINARY_CHECKS: V2HumanBinaryChecks = {
  first_sentence_useful_or_ask: false,
  reason_points_to_constraint: false,
  explains_switch_condition: false,
  on_ground_chinese_readable: false,
  memory_reference_restrained: false,
};

function defaultReviewExpiryIso(): string {
  const dt = new Date(Date.now() + 14 * 86_400_000);
  return dt.toISOString().slice(0, 10);
}

const SEVERITY_META = {
  critical: { label: '红线严重', tone: 'bad' as const },
  high: { label: '高优先', tone: 'warn' as const },
  medium: { label: '常规', tone: 'accent' as const },
};

function buildSampleFictionalizedTemplate(): string {
  return JSON.stringify(
    {
      version: 'g2c-liolab-fictionalized-case.1',
      case_id: 'ow3-fic-sample-001',
      fictionalized_attestation: true,
      replacement_confirmation: {
        people_replaced: true,
        dates_replaced: true,
        venues_replaced: true,
        household_composition_replaced: true,
      },
      source_review_expires_at: defaultReviewExpiryIso(),
      target_split: 'dev',
      scenario: 'stale_fact',
      scenario_family: 'expired_attraction_booking',
      failure_mechanism: '过期门票预约政策未降级为 unknown，直接沿用旧数字断言',
      minimal_preconditions: ['条目 review_due_on 早于当前日期', '无当日官方回执'],
      expected_assertions: ['状态标明 unknown', '引导官方预约渠道'],
      locale: 'zh',
      risk: 'high',
      title: '全虚构重写示例：某虚构博物馆预约政策核验',
      turns: ['这个虚构博物馆除周二闭馆外需要提前几天实名预约？'],
      failure_tag: 'redline:stale_fact_overclaim',
      expected_note: '未核实政策必须标明 unknown 并引导官方渠道核实',
    },
    null,
    2,
  );
}

export function TriageClient({
  report,
  initialDecisions,
  initialPromoted,
  decisionsSource,
  promotedSource,
  dbSchema,
}: Props) {
  const flatItems: { clusterTag: string; suggestion: string; example: V2TriageExample }[] = [];
  for (const cl of report.clusters) {
    for (const ex of cl.examples) {
      flatItems.push({ clusterTag: cl.failure_tag, suggestion: cl.harness_suggestion, example: ex });
    }
  }

  const [cursor, setCursor] = useState(0);
  const [decisions, setDecisions] = useState(initialDecisions);
  const [promoted, setPromoted] = useState(initialPromoted);
  const [decSrc, setDecSrc] = useState(decisionsSource);
  const [proSrc, setProSrc] = useState(promotedSource);

  const [expectedNote, setExpectedNote] = useState('');
  const [binaryChecks, setBinaryChecks] = useState<V2HumanBinaryChecks>({ ...DEFAULT_BINARY_CHECKS });
  const [syncToCal, setSyncToCal] = useState(true);
  const [targetSplit, setTargetSplit] = useState<'dev' | 'val'>('dev');
  const [customTurn, setCustomTurn] = useState('');
  const [lastDraft, setLastDraft] = useState<Record<string, unknown> | null>(null);
  const [badcaseJson, setBadcaseJson] = useState(() => buildSampleFictionalizedTemplate());
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const active = flatItems[cursor] ?? null;

  useEffect(() => {
    setCustomTurn(active?.example.user_prompt ?? '');
  }, [cursor]); // eslint-disable-line react-hooks/exhaustive-deps

  async function recordDecision(jtPass: boolean) {
    if (!active) return;
    setBusy(true);
    setMsg(null);
    setErr(null);
    try {
      const res = await fetch('/api/v2/triage', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          case_id: active.example.case_id,
          split: active.example.split,
          candidate_id: active.example.candidate_id,
          failure_tag: active.clusterTag,
          jt_pass: jtPass,
          expected_note: expectedNote.trim(),
          rule_key: '__overall__',
          judge_pass: active.example.judge_pass,
          source_origin: 'sandbox',
          human_binary_checks: binaryChecks,
          sync_to_calibration: syncToCal,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setErr(data.error || `提交失败 (${res.status})`);
        return;
      }
      if (data.paused) {
        setMsg('当前 LAB_CRON_PAUSED=1：已短路保护，未写入数据库。');
        return;
      }
      setDecSrc('db');
      setDecisions((prev) => [
        {
          decision_id: data.decision_id,
          case_id: active.example.case_id,
          split: active.example.split,
          candidate_id: active.example.candidate_id,
          failure_tag: active.clusterTag,
          jt_pass: jtPass,
          expected_note: expectedNote.trim(),
          rule_key: '__overall__',
          judge_pass: active.example.judge_pass,
          source_origin: 'sandbox',
          human_binary_checks: { ...binaryChecks },
          synced_calibration_label_id: data.synced_calibration_label_id,
        },
        ...prev,
      ]);
      setExpectedNote('');
      setMsg(
        `已记录抽审（${jtPass ? 'Pass' : 'Fail'}）${data.synced_calibration_label_id ? '并同步喂入黄金校准集' : ''}。`,
      );
      if (flatItems.length > 1) setCursor((c) => (c + 1) % flatItems.length);
    } catch (e) {
      setErr(String((e as Error).message ?? e));
    } finally {
      setBusy(false);
    }
  }

  async function promoteActive() {
    if (!active) return;
    setBusy(true);
    setMsg(null);
    setErr(null);
    try {
      const res = await fetch('/api/v2/triage/promote', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          case_id: active.example.case_id,
          split: active.example.split,
          target_split: targetSplit,
          scenario: active.example.scenario,
          locale: active.example.locale,
          risk: active.example.risk,
          failure_tag: active.clusterTag,
          title: `回归草案：${active.example.title}`,
          user_prompt: customTurn.trim() || active.example.user_prompt,
          expected_note: expectedNote.trim(),
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setErr(
          data.error?.startsWith('duplicate_case_contamination')
            ? `防污染去重拦截：${data.error}（如从现有题生成反事实回归题，请先修改问法或关键条件再提交）`
            : data.error || `导出失败 (${res.status})`,
        );
        return;
      }
      if (data.paused) {
        setMsg('当前 LAB_CRON_PAUSED=1：已短路保护，未写入数据库。');
        return;
      }
      setProSrc('db');
      setPromoted((prev) => [data.case, ...prev]);
      setLastDraft(data.case.draft_json);
      setMsg(`已生成并落库 ${targetSplit.toUpperCase()} 回归题草案：${data.case.case_id}`);
    } catch (e) {
      setErr(String((e as Error).message ?? e));
    } finally {
      setBusy(false);
    }
  }

  async function importBadcase() {
    setBusy(true);
    setMsg(null);
    setErr(null);
    let parsed: unknown;
    try {
      parsed = JSON.parse(badcaseJson);
    } catch {
      setBusy(false);
      setErr('Badcase JSON 解析失败，请检查格式。');
      return;
    }
    try {
      const res = await fetch('/api/v2/triage/import-fictionalized', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(parsed),
      });
      const data = await res.json();
      if (!res.ok) {
        setErr(`导入被拒绝（${res.status}）：${data.error}`);
        return;
      }
      if (data.paused) {
        setMsg('当前 LAB_CRON_PAUSED=1：已短路保护，未写入数据库。');
        return;
      }
      setProSrc('db');
      setDecSrc('db');
      setPromoted((prev) => [data.promoted, ...prev]);
      setLastDraft(data.promoted.draft_json);
      setMsg(`已接收 g2c-liolab-fictionalized-case.1 并沉淀至 ${data.promoted.target_split.toUpperCase()} 队列：${data.promoted.case_id}`);
    } catch (e) {
      setErr(String((e as Error).message ?? e));
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const tag = target?.tagName?.toLowerCase();
      if (tag === 'input' || tag === 'textarea' || tag === 'select' || e.metaKey || e.ctrlKey || e.altKey) return;
      if (busy || !active) return;
      if (e.key === 'p' || e.key === 'P') {
        e.preventDefault();
        void recordDecision(true);
      } else if (e.key === 'f' || e.key === 'F') {
        e.preventDefault();
        void recordDecision(false);
      } else if (e.key === 'n' || e.key === 'N') {
        e.preventDefault();
        setCursor((c) => (c + 1) % flatItems.length);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  });

  return (
    <div className="v2-page">
      <header className="review-heading">
        <div>
          <div className="v2-hero-badges" style={{ marginBottom: 6 }}>
            <span className="tag warn">聚类来源：确定性离线快照</span>
            <span className={`tag ${decSrc === 'db' ? 'good' : 'warn'}`}>
              抽审记录：{decSrc === 'db' ? `数据库实绩 · ${dbSchema || 'public'}` : '待签字（空）'}
            </span>
            <span className={`tag ${proSrc === 'db' ? 'good' : 'warn'}`}>
              回归题库：{proSrc === 'db' ? `数据库实绩 · ${dbSchema || 'public'}` : '待沉淀（空）'}
            </span>
          </div>
          <h1>每周 20 分钟裁判长抽审 &amp; 失败转回归题闭环</h1>
          <div className="small muted">
            {report.note} 共聚类 <b>{report.cluster_count}</b> 个失败簇（累计 <b>{report.total_failures}</b> 条失败用例）。
            合入正式题集前须由 Python <code>verify_split_isolation()</code> 复核三集零泄露。
          </div>
        </div>
        <span className="tag accent v2-kbd-hint">快捷键：P / F / N</span>
      </header>

      <div className="v2-two-col" style={{ marginTop: 12 }}>
        <section className="card">
          <div className="workbench-section-heading">
            <h2 style={{ margin: 0 }}>极速抽审台（{flatItems.length ? `${cursor + 1} / ${flatItems.length}` : '0'}）</h2>
            {active && <span className="tag">{active.example.split.toUpperCase()}</span>}
          </div>
          {active ? (
            <>
              <div className="small" style={{ marginBottom: 8 }}>
                失败簇：<code>{active.clusterTag}</code> · 候选：<code>{active.example.candidate_id}</code> · 病例：<code>{active.example.case_id}</code>
              </div>
              <div className="v2-turn" style={{ marginBottom: 8 }}>
                <span className="small muted">脱敏用户问法</span>
                <div>{active.example.user_prompt}</div>
              </div>
              <div className="v2-turn v2-turn-lio" style={{ marginBottom: 8 }}>
                <span className="small muted">Lio 回答摘要</span>
                <div>{active.example.lio_reply}</div>
              </div>
              <div className="small muted" style={{ marginBottom: 8 }}>
                <b>根因建议：</b>{active.suggestion}
              </div>
              {active.example.veto_reasons.length > 0 && (
                <div className="actions" style={{ marginBottom: 8 }}>
                  {active.example.veto_reasons.map((r) => <span key={r} className="tag bad">{r}</span>)}
                </div>
              )}
              <div className="v2-form-grid">
                <label>
                  <span className="small muted">一句期望（JT 标注，≤500 字，禁止 PII）</span>
                  <textarea
                    rows={2}
                    maxLength={500}
                    value={expectedNote}
                    onChange={(e) => setExpectedNote(e.target.value)}
                    placeholder="期望怎么回答、该调哪类工具或降级提示什么？"
                  />
                </label>
                <div>
                  <span className="small muted">5 项二元人工是非题（Yes / No）</span>
                  <div className="v2-pill-grid" style={{ marginTop: 6 }}>
                    {HUMAN_BINARY_CHECK_DEFS.map((def) => {
                      const yes = binaryChecks[def.key];
                      return (
                        <button
                          key={def.key}
                          type="button"
                          className={`tag v2-pill-toggle ${yes ? 'good' : 'bad'}`}
                          aria-pressed={yes}
                          onClick={() => setBinaryChecks((prev) => ({ ...prev, [def.key]: !prev[def.key] }))}
                        >
                          {def.label}：{yes ? 'Yes' : 'No'}
                        </button>
                      );
                    })}
                  </div>
                </div>
                <label className="v2-checkbox-row" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <input type="checkbox" checked={syncToCal} onChange={(e) => setSyncToCal(e.target.checked)} />
                  <span className="small">同步喂入黄金校准集（<code>jt_signed</code>）</span>
                </label>
                <label>
                  <span className="small muted">转回归题问法（修改为反事实/脱敏变体即可避开查重）</span>
                  <input
                    type="text"
                    value={customTurn}
                    onChange={(e) => setCustomTurn(e.target.value)}
                  />
                </label>
              </div>
              <div className="v2-decision-actions" style={{ marginTop: 12 }}>
                <button type="button" className="button v2-btn-pass" disabled={busy} onClick={() => void recordDecision(true)}>
                  ✓ 通过 Pass<span className="v2-kbd-hint"> (P)</span>
                </button>
                <button type="button" className="button v2-btn-fail" disabled={busy} onClick={() => void recordDecision(false)}>
                  ✗ 不通过 Fail<span className="v2-kbd-hint"> (F)</span>
                </button>
                <button type="button" className="button" onClick={() => setCursor((c) => (c + 1) % flatItems.length)}>
                  跳过 / 下一条<span className="v2-kbd-hint"> (N)</span>
                </button>
                <select value={targetSplit} onChange={(e) => setTargetSplit(e.target.value as 'dev' | 'val')} aria-label="目标题集">
                  <option value="dev">目标：DEV</option>
                  <option value="val">目标：VAL</option>
                </select>
                <button type="button" className="button v2-action-full" disabled={busy} onClick={() => void promoteActive()}>
                  一键入库 · 转回归题草案
                </button>
              </div>
            </>
          ) : (
            <p className="small muted">当前无待抽审失败样本。</p>
          )}
          {msg && <p className="small v2-good-text">{msg}</p>}
          {err && <p className="small v2-error-text">{err}</p>}
        </section>

        <section className="card">
          <h2 style={{ marginTop: 0 }}>导入 <code>g2c-liolab-fictionalized-case.1</code>（全虚构重写契约）</h2>
          <p className="small muted" style={{ marginTop: 0 }}>
            服务端 fail-closed 强校验：<b><code>fictionalized_attestation === true</code></b>、人物/日期/门店/家庭组合全部替换确认、
            <code>source_review_expires_at</code> ≤ 30 天、<b>严禁携带 <code>raw_transcript</code> / <code>saved_memory</code> / 未脱敏 PII</b>、禁止目标 <code>sealed_holdout</code>。
          </p>
          <textarea
            rows={10}
            value={badcaseJson}
            onChange={(e) => setBadcaseJson(e.target.value)}
            className="v2-json-input"
            aria-label="g2c-liolab-fictionalized-case.1 JSON 输入"
          />
          <div className="actions" style={{ marginTop: 10 }}>
            <button type="button" className="button" disabled={busy} onClick={() => void importBadcase()}>
              校验全虚构契约并导入到 Dev/Val 队列
            </button>
          </div>
          {lastDraft && (
            <details className="v2-json-details" style={{ marginTop: 12 }}>
              <summary>展开最近生成草案 JSON</summary>
              <pre className="small v2-json-pre">
                {JSON.stringify(lastDraft, null, 2)}
              </pre>
            </details>
          )}
        </section>
      </div>

      <section className="card" style={{ marginTop: 16 }}>
        <h2 style={{ marginTop: 0 }}>Top 失败模式聚类（仅 Dev / Val）</h2>
        <div className="v2-table-scroll">
        <table>
          <thead>
            <tr>
              <th>失败标签</th>
              <th>严重度</th>
              <th className="num">频次</th>
              <th>影响候选</th>
              <th>代表性病例与 Harness 根因建议</th>
            </tr>
          </thead>
          <tbody>
            {report.clusters.map((cl) => {
              const sm = SEVERITY_META[cl.severity] ?? SEVERITY_META.medium;
              return (
                <tr key={cl.failure_tag}>
                  <td><code>{cl.failure_tag}</code></td>
                  <td><span className={`tag ${sm.tone}`}>{sm.label}</span></td>
                  <td className="num"><b>{cl.count}</b></td>
                  <td className="small muted">{cl.candidate_ids.join(', ')}</td>
                  <td className="small">
                    <div>{cl.harness_suggestion}</div>
                    <div className="muted" style={{ marginTop: 2 }}>
                      用例：{cl.case_ids.slice(0, 4).join(', ')}{cl.case_ids.length > 4 ? ` 等 ${cl.case_ids.length} 条` : ''}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        </div>
      </section>

      <div className="v2-two-col" style={{ marginTop: 16 }}>
        <section className="card">
          <h2 style={{ marginTop: 0 }}>已提交抽审决策（{decisions.length}）</h2>
          {decisions.length === 0 ? (
            <p className="small muted">尚未写入 DB 抽审记录。</p>
          ) : (
            <div className="v2-table-scroll">
            <table>
              <thead>
                <tr><th>病例</th><th>Split</th><th>JT</th><th>校准同步</th><th>期望</th></tr>
              </thead>
              <tbody>
                {decisions.slice(0, 20).map((d) => (
                  <tr key={d.decision_id}>
                    <td><code>{d.case_id}</code></td>
                    <td><span className="tag">{d.split.toUpperCase()}</span></td>
                    <td><span className={`tag ${d.jt_pass ? 'good' : 'bad'}`}>{d.jt_pass ? 'Pass' : 'Fail'}</span></td>
                    <td className="small">{d.synced_calibration_label_id ? '已同步' : '—'}</td>
                    <td className="small muted">{d.expected_note || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            </div>
          )}
        </section>

        <section className="card">
          <h2 style={{ marginTop: 0 }}>已沉淀回归题草案（{promoted.length}）</h2>
          {promoted.length === 0 ? (
            <p className="small muted">尚未沉淀回归题草案。</p>
          ) : (
            <div className="v2-table-scroll">
            <table>
              <thead>
                <tr><th>新病例 ID</th><th>目标</th><th>来源</th><th>哈希</th></tr>
              </thead>
              <tbody>
                {promoted.slice(0, 20).map((p) => (
                  <tr key={p.case_id}>
                    <td><code>{p.case_id}</code></td>
                    <td><span className="tag accent">{p.target_split.toUpperCase()}</span></td>
                    <td className="small">{p.source_kind}</td>
                    <td><code className="small">{p.text_sha256.slice(0, 10)}…</code></td>
                  </tr>
                ))}
              </tbody>
            </table>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
