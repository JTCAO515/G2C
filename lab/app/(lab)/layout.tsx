import Link from 'next/link';
import { passwordRequired, requireAuth } from '@/lib/auth';
import { getSettings, one } from '@/lib/db';
import { keyStatus } from '@/lib/models';
import { logout } from '../actions';

export const dynamic = 'force-dynamic';
export const maxDuration = 800; // the run buttons play rounds in the background of these requests

export default async function LabLayout({ children }: { children: React.ReactNode }) {
  await requireAuth();
  const [settings, queue] = await Promise.all([
    getSettings(),
    one<{ n: number }>(`select count(*)::int as n from rounds where needs_review and not reviewed`),
  ]);
  const keys = keyStatus();
  return (
    <>
      <header className="top">
        <span className="brand">Lio Lab</span>
        <nav>
          <Link href="/" title="这个网站在做什么、最近考得怎么样">总览</Link>
          <Link href="/review" title="挑出来最值得你看的回答，你来当一次老师">抽查{queue?.n ? `（${queue.n}）` : ''}</Link>
          <Link href="/questions" title="考什么题；你也可以自己出题">题目</Link>
          <Link href="/contestants" title="参加考试的 AI，以及交代给它们的话（说明书）">选手和说明书</Link>
          <Link href="/routing" title="哪类问题交给哪个 AI 回答最好">哪个 AI 更合适</Link>
          <Link href="/trials" title="回答写多长、要不要标题和链接、AI 要不要先多想一会儿">回答怎么写更好</Link>
          <Link href="/decision" title="先用一个小 AI 判断游客想干什么，值不值得">听懂意图（Jev）</Link>
          <Link href="/harness" title="定期体检报告：Lio 哪里不好、具体怎么改">改进建议</Link>
          <Link href="/criteria" title="老师按什么打分">怎么打分</Link>
          <Link href="/settings" title="密钥、每天考多少、谁当老师">设置</Link>
        </nav>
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
