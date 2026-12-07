'use client';
// A read-only text box with a copy button, for handing a harness report to Claude.
import { useState } from 'react';

export function CopyBox({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="grid" style={{ gap: 6 }}>
      <div className="actions">
        <button className="primary" type="button" onClick={async () => {
          await navigator.clipboard.writeText(text);
          setCopied(true);
          setTimeout(() => setCopied(false), 2000);
        }}>{copied ? '已复制' : '复制全文'}</button>
        <span className="small muted">{text.length.toLocaleString()} 字符</span>
      </div>
      <textarea readOnly value={text} style={{ minHeight: 220, fontFamily: 'ui-monospace, monospace', fontSize: 12 }} />
    </div>
  );
}
