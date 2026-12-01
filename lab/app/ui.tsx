import { SCENARIOS } from '@/lib/config';

export const SOURCE: Record<string, string> = { repo: '题库', generated: '模型出题', manual: '我出的' };

export function fmt(value: number | null | undefined, digits = 0): string {
  return value === null || value === undefined || Number.isNaN(value) ? '—' : Number(value).toFixed(digits);
}

export function ScoreTag({ value }: { value: number | null | undefined }) {
  if (value === null || value === undefined) return <span className="tag">未评</span>;
  const cls = value >= 75 ? 'good' : value >= 50 ? 'warn' : 'bad';
  return <span className={`tag ${cls}`}>{fmt(value)} 分</span>;
}

export function Scenario({ id }: { id: string }) {
  return <span className="tag">{SCENARIOS[id] ?? id}</span>;
}

export function when(value: string | Date): string {
  return new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}

export function Turns({ turns }: { turns: string[] }) {
  return (
    <div className="grid" style={{ gap: 6 }}>
      {turns.map((t, i) => (
        <div key={i} style={{ fontSize: turns.length > 1 ? 15 : 17, fontWeight: 500 }}>
          {turns.length > 1 && <span className="muted small">第 {i + 1} 轮　</span>}
          {t}
        </div>
      ))}
    </div>
  );
}
