// A Lio reply as the iOS App shows it, so JT can judge how it reads on a phone rather than reading raw Markdown.
// Mirrors ios/Modules/CJShell/Sources/CJLioUser/LioReplyMarkdown.swift (main, 2026-12-02):
// - "#" is the large heading (title2), "##" and deeper the smaller one (title3), both semibold;
// - a paragraph that is one bold line of at most 90 characters, or starts with "第 N 天：" / "Day N:", is a heading too;
// - ordered and unordered lists ("1." / "•"), nested by indentation; bold and italic inline;
// - only https links are links; anything else shows as its text;
// - tables, code blocks, quotes and HTML are not supported, so they show as plain text with a warning here;
// - a line holding only "---" splits the reply into separate chat bubbles (the split-messages trial).
import type { ReactNode } from 'react';
import { parseBlocks, splitMessages } from '@/lib/app-markdown';

/** Inline Markdown: links (https only), bold, italic, code (shown as text), HTML (shown as text). */
export function inline(text: string, key = 'i'): ReactNode[] {
  const out: ReactNode[] = [];
  const pattern = /\[([^\]]+)\]\(([^)\s]+)\)|\*\*(.+?)\*\*|__(.+?)__|\*([^*\s][^*]*?)\*|(?<![\w])_([^_\s][^_]*?)_(?![\w])|`([^`]+)`/g;
  let at = 0;
  let n = 0;
  for (let m = pattern.exec(text); m; m = pattern.exec(text)) {
    if (m.index > at) out.push(text.slice(at, m.index));
    const k = `${key}-${n++}`;
    if (m[1] !== undefined) {
      out.push(/^https:\/\//i.test(m[2])
        ? <a key={k} href={m[2]} target="_blank" rel="noreferrer noopener">{inline(m[1], k)}</a>
        : <span key={k} className="app-nolink" title={`App 不显示这个链接：${m[2]}`}>{inline(m[1], k)}</span>);
    } else if (m[3] !== undefined || m[4] !== undefined) out.push(<b key={k}>{inline(m[3] ?? m[4], k)}</b>);
    else if (m[5] !== undefined || m[6] !== undefined) out.push(<i key={k}>{inline(m[5] ?? m[6], k)}</i>);
    else out.push(m[7]);
    at = m.index + m[0].length;
  }
  if (at < text.length) out.push(text.slice(at));
  return out;
}

function Bubble({ text }: { text: string }) {
  return (
    <div className="app-bubble">
      {parseBlocks(text).map((b, i) => {
        if (b.kind === 'heading') return <div key={i} className={b.level === 1 ? 'app-title2' : 'app-title3'}>{inline(b.text, `h${i}`)}</div>;
        if (b.kind === 'para') return <p key={i} className={b.heading ? 'app-title3' : undefined}>{inline(b.text, `p${i}`)}</p>;
        if (b.kind === 'raw') return <div key={i} className="app-raw"><span className="tag warn">App 不支持：{b.why}</span><div>{b.text}</div></div>;
        let counter = 0;
        return (
          <div key={i} className="app-list">
            {b.items.map((item, j) => {
              counter = item.ordinal === null ? counter : item.ordinal;
              return (
                <div key={j} style={{ paddingLeft: item.depth * 16 }}>
                  <span className="app-marker">{item.ordinal === null ? '•' : `${counter}.`}</span>{inline(item.text, `l${i}-${j}`)}
                </div>
              );
            })}
          </div>
        );
      })}
    </div>
  );
}

export function AppReply({ text }: { text: string }) {
  const messages = splitMessages(text);
  return (
    <div className="app-phone">
      {messages.map((m, i) => <Bubble key={i} text={m} />)}
      {messages.length > 1 && <div className="small muted">分成 {messages.length} 条消息</div>}
    </div>
  );
}
