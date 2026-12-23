import { passwordRequired, requireAuth } from '@/lib/auth';
import { getSettings } from '@/lib/db';
import { keyStatus, skippedProviders } from '@/lib/models';
import { logout } from '../actions';
import { NavLinks, type NavItem } from '../nav-links';

export const dynamic = 'force-dynamic';
export const maxDuration = 800; // the run buttons play rounds in the background of these requests

export default async function LabLayout({ children }: { children: React.ReactNode }) {
  await requireAuth();
  const [settings, skipped] = await Promise.all([getSettings(), skippedProviders()]);
  const keys = keyStatus();
  const nav: NavItem[] = [
    { href: '/', label: '2.0 概览', hint: 'Layer 0 全真沙盒 65/35 混合分、pass^k 与三集门禁' },
    { href: '/v2/runs', label: '沙盒回放', hint: '多轮模拟用户、工具轨迹、终态 diff 与卡片校验' },
    { href: '/v2/pareto', label: '帕累托前沿', hint: '多目标护栏、反 Goodhart 拦截与定期消融修剪（RRSI）' },
    { href: '/v2/calibration', label: '裁判校准', hint: 'JT 50–100 条黄金校准集、TPR/TNR 与门禁状态' },
    { href: '/v2/triage', label: '每周抽审', hint: '20 分钟失败聚类抽审、转回归题与 badcase 导入' },
    { href: '/v2/gepa', label: 'GEPA 进化', hint: 'Layer 1 多槽位反思进化、受控 PR 草案与 G2C-dataset.1 轨迹池' },
    { href: '/v2/holdout', label: '盲测门禁', hint: 'Sealed Holdout 防泄露校验与脱敏汇总门禁' },
    { href: '/v1', label: '1.0 总览', hint: '保留原 1.0 总览、运行控制及全部旧版题库/复测/Harness 子路由' },
  ];
  return (
    <>
      <header className="top">
        <span className="brand">Lio Lab <span className="tag accent" style={{ marginLeft: 4 }}>2.0 · Layer 0</span></span>
        <NavLinks items={nav} />
        <span className="status">
          {process.env.LAB_CRON_PAUSED === '1' ? <span className="tag warn">Cron 静音</span> : null}
          {keys.fake ? <span className="tag warn">假模型模式</span> : !keys.anyReady ? <span className="tag bad">未配置模型密钥</span> : null}
          {skipped.length > 0 ? <a className="tag warn" href="/settings">{skipped.length} 家余额不足已跳过</a> : null}
          {settings.paused
            ? <span className={`tag ${settings.pauseReason ? 'bad' : 'warn'}`}>{settings.pauseReason ? '欠费已暂停' : '已暂停'}</span>
            : <span className="tag good">自动任务已启用</span>}
          <a className="small" href="/settings">设置</a>
          {passwordRequired() && (
            <form action={logout} className="inline"><button className="link small" type="submit">退出</button></form>
          )}
        </span>
      </header>
      <main>{children}</main>
    </>
  );
}
