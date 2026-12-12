import { passwordRequired, requireAuth } from '@/lib/auth';
import { getSettings } from '@/lib/db';
import { keyStatus } from '@/lib/models';
import { logout } from '../actions';
import { NavLinks, type NavItem } from '../nav-links';

export const dynamic = 'force-dynamic';
export const maxDuration = 800; // the run buttons play rounds in the background of these requests

export default async function LabLayout({ children }: { children: React.ReactNode }) {
  await requireAuth();
  const settings = await getSettings();
  const keys = keyStatus();
  // JT, 2026-12-07: four pages. The older pages (model scorecards, format trials, intent detection, cross-model
  // comparisons) stay reachable from the settings page as read-only history.
  const nav: NavItem[] = [
    { href: '/', label: '总览', hint: '今日评分、运行额度、评委调用与复盘' },
    { href: '/questions', label: '题库与答题', hint: '题目、DeepSeek 的回答、评委打分和优化答案' },
    { href: '/criteria', label: '评审标准', hint: '评分维度、你的规则和评委提示词' },
    { href: '/harness', label: 'Harness 实验', hint: '按题型注入、提示词实验和改进报告' },
  ];
  return (
    <>
      <header className="top">
        <span className="brand">Lio Lab</span>
        <NavLinks items={nav} />
        <span className="status">
          {keys.fake ? <span className="tag warn">假模型模式</span> : !keys.anyReady ? <span className="tag bad">未配置模型密钥</span> : null}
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
