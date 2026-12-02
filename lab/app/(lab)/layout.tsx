import { passwordRequired, requireAuth } from '@/lib/auth';
import { getSettings, one } from '@/lib/db';
import { keyStatus } from '@/lib/models';
import { logout } from '../actions';
import { NavLinks, type NavItem } from '../nav-links';

export const dynamic = 'force-dynamic';
export const maxDuration = 800; // the run buttons play rounds in the background of these requests

export default async function LabLayout({ children }: { children: React.ReactNode }) {
  await requireAuth();
  const [settings, queue] = await Promise.all([
    getSettings(),
    one<{ n: number }>(`select count(*)::int as n from rounds where needs_review and not reviewed`),
  ]);
  const keys = keyStatus();
  const nav: NavItem[] = [
    { href: '/', label: '总览', hint: '这个网站在做什么、最近考得怎么样' },
    { href: '/review', label: `抽查${queue?.n ? `（${queue.n}）` : ''}`, hint: '挑出来最值得你看的回答，你来当一次老师' },
    { href: '/questions', label: '题目', hint: '考什么题；你也可以自己出题' },
    { href: '/contestants', label: '选手和说明书', hint: '参加考试的 AI，以及交代给它们的话（说明书）' },
    { href: '/routing', label: '哪个 AI 更合适', hint: '哪类问题交给哪个 AI 回答最好' },
    { href: '/trials', label: '回答怎么写更好', hint: '回答写多长、要不要标题和链接、AI 要不要先多想一会儿' },
    { href: '/decision', label: '听懂意图（Jev）', hint: '先用一个小 AI 判断游客想干什么，值不值得' },
    { href: '/harness', label: '改进建议', hint: '定期体检报告：Lio 哪里不好、具体怎么改' },
    { href: '/criteria', label: '怎么打分', hint: '老师按什么打分' },
    { href: '/settings', label: '设置', hint: '密钥、每天考多少、谁当老师' },
  ];
  return (
    <>
      <header className="top">
        <span className="brand">Lio Lab</span>
        <NavLinks items={nav} />
        <span className="status">
          {keys.fake ? <span className="tag warn" title="没接真 AI，回答都是假的，只用来测试网站">假模型模式</span> : !keys.anyReady ? <span className="tag bad">未配置模型密钥</span> : null}
          {settings.paused ? <span className="tag warn">自动考试已暂停</span> : <span className="tag good" title="每 5 分钟自动考几道题">自动考试中</span>}
          {passwordRequired() && (
            <form action={logout} className="inline"><button className="link small" type="submit">退出</button></form>
          )}
        </span>
      </header>
      <main>{children}</main>
    </>
  );
}
