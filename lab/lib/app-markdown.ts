// Parsing a Lio reply the way the iOS App reads it (ios/Modules/CJShell/Sources/CJLioUser/LioReplyMarkdown.swift,
// main 2026-12-02). Pure, so it can be tested; app/app-reply.tsx draws the result.
export type Block =
  | { kind: 'heading'; level: 1 | 2; text: string }
  | { kind: 'para'; text: string; heading: boolean }
  | { kind: 'list'; items: { ordinal: number | null; depth: number; text: string }[] }
  | { kind: 'raw'; text: string; why: string };

const LIST = /^(\s*)(?:([-+*])|(\d{1,3})[.)])\s+(.*)$/;
const HEADING = /^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/;
const DAY = /^(?:Day [0-9]{1,2}|第[0-9一二三四五六七八九十]{1,3}天)[ \t]*[:：–—]/i;

export function splitMessages(text: string): string[] {
  return text.split(/^\s*-{3,}\s*$/m).map((m) => m.trim()).filter(Boolean);
}

export function parseBlocks(text: string): Block[] {
  const lines = text.replace(/\r\n?/g, '\n').split('\n');
  const blocks: Block[] = [];
  let para: string[] = [];
  const flush = () => {
    if (!para.length) return;
    const joined = para.join(' ').trim();
    para = [];
    if (!joined) return;
    const oneBold = /^\*\*[^*]+\*\*[:：]?$/.test(joined) || /^__[^_]+__[:：]?$/.test(joined);
    const plain = joined.replace(/[*_`]/g, '');
    blocks.push({ kind: 'para', text: joined, heading: (oneBold && plain.length <= 90 && !plain.includes('•')) || DAY.test(plain) });
  };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (/^\s*```/.test(line)) {
      flush();
      const body: string[] = [];
      for (i++; i < lines.length && !/^\s*```/.test(lines[i]); i++) body.push(lines[i]);
      blocks.push({ kind: 'raw', text: body.join('\n'), why: '代码块' });
      continue;
    }
    if (/^\s*\|.*\|\s*$/.test(line)) {
      flush();
      const rows: string[] = [];
      for (; i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i]); i++) {
        if (!/^\s*\|?\s*:?-{3,}/.test(lines[i])) rows.push(lines[i].trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim()).join('\n'));
      }
      i--;
      blocks.push({ kind: 'raw', text: rows.join('\n'), why: '表格（App 会拆成一格一段）' });
      continue;
    }
    if (!line.trim()) { flush(); continue; }
    const h = HEADING.exec(line);
    if (h) { flush(); blocks.push({ kind: 'heading', level: h[1].length === 1 ? 1 : 2, text: h[2] }); continue; }
    const m = LIST.exec(line);
    if (m) {
      flush();
      const item = { ordinal: m[3] ? Number(m[3]) : null, depth: Math.floor(m[1].replace(/\t/g, '  ').length / 2), text: m[4] };
      const last = blocks[blocks.length - 1];
      if (last?.kind === 'list') last.items.push(item);
      else blocks.push({ kind: 'list', items: [item] });
      continue;
    }
    const last = blocks[blocks.length - 1];
    if (!para.length && last?.kind === 'list' && /^\s{2,}\S/.test(line)) {
      last.items[last.items.length - 1].text += ' ' + line.trim(); // continuation of the item above
      continue;
    }
    if (/^\s{0,3}>\s?/.test(line)) {
      flush();
      blocks.push({ kind: 'raw', text: line.replace(/^\s{0,3}>\s?/, ''), why: '引用块' });
      continue;
    }
    para.push(line.trim());
  }
  flush();
  return blocks;
}

