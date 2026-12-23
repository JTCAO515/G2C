import { SKIP_REASON_LABELS } from '@/lib/billing';
import { isActiveProvider, PROVIDERS } from '@/lib/providers';
import type { SkippedProvider } from '@/lib/models';
import { resetProviderCooldown } from './actions';
import { when } from './ui';

export function SkippedProvidersBanner({ items }: { items: SkippedProvider[] }) {
  if (!items.length) return null;
  return (
    <section className="card notice" role="status" aria-label="余额不足自动跳过状态" style={{ marginBottom: 14 }}>
      <b>以下供应商当前不可用 · 已自动跳过（不暂停整个 Lab，不写入 0 分或残缺结果）</b>
      <div className="grid" style={{ gap: 8, marginTop: 8 }}>
        {items.map((item) => {
          const info = isActiveProvider(item.provider) ? PROVIDERS[item.provider] : null;
          const label = SKIP_REASON_LABELS[item.reason] ?? '余额不足';
          return (
            <div key={item.provider} className="review-heading" style={{ gap: 8, alignItems: 'center' }}>
              <div style={{ minWidth: 0, flex: '1 1 220px', overflowWrap: 'anywhere' }}>
                <span className="tag warn" style={{ marginRight: 6 }}>{label} · 已自动跳过</span>
                <b>{info?.name ?? item.provider}</b>
                <div className="small muted" style={{ marginTop: 2 }}>
                  冷却至 {when(item.disabled_until)} · 影响：{item.models.join('、')}
                </div>
                {item.last_error && <div className="small muted">{item.last_error}</div>}
              </div>
              {info && (
                <form action={resetProviderCooldown} className="inline">
                  <input type="hidden" name="provider" value={item.provider} />
                  <button type="submit">已充值，重新启用</button>
                </form>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}
