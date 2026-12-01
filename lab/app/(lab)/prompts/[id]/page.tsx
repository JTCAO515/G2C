import { notFound } from 'next/navigation';
import { one } from '@/lib/db';
import { when } from '../../../ui';

type Prompt = { id: string; parent_id: string | null; text_zh: string; text_en: string; author: string; rationale: string | null; changes: string[] | null; created_at: string };

// Sentence-level comparison: good enough to see what a reflector added or dropped.
function diff(before: string, after: string) {
  const split = (s: string) => s.split(/(?<=[.。])\s+/).map((x) => x.trim()).filter(Boolean);
  const a = split(before), b = split(after);
  return { added: b.filter((x) => !a.includes(x)), removed: a.filter((x) => !b.includes(x)) };
}

export default async function PromptPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const prompt = await one<Prompt>(`select * from prompts where id = $1`, [id]);
  if (!prompt) notFound();
  const parent = prompt.parent_id ? await one<Prompt>(`select * from prompts where id = $1`, [prompt.parent_id]) : undefined;
  const changes = parent ? { zh: diff(parent.text_zh, prompt.text_zh), en: diff(parent.text_en, prompt.text_en) } : null;
  return (
    <>
      <h1>提示词 {prompt.id}</h1>
      <div className="card small grid" style={{ gap: 4 }}>
        <div>提出者：{prompt.author} · {when(prompt.created_at)}{parent && ` · 基于 ${parent.id}`}</div>
        {prompt.rationale && <div>理由：{prompt.rationale}</div>}
      </div>
      {changes && (['zh', 'en'] as const).map((k) => (
        <div key={k}>
          <h2>相对上一版的变化（{k === 'zh' ? '中文问题用' : '英文问题用'}）</h2>
          {changes[k].added.map((s, i) => <div key={`a${i}`} className="turn" style={{ background: 'var(--good-bg)', marginBottom: 4 }}>+ {s}</div>)}
          {changes[k].removed.map((s, i) => <div key={`r${i}`} className="turn" style={{ background: 'var(--bad-bg)', marginBottom: 4 }}>− {s}</div>)}
          {!changes[k].added.length && !changes[k].removed.length && <p className="muted small">没有变化</p>}
        </div>
      ))}
      <h2>全文（中文问题用）</h2>
      <pre className="prompt">{prompt.text_zh}</pre>
      <h2>全文（英文问题用）</h2>
      <pre className="prompt">{prompt.text_en}</pre>
    </>
  );
}
