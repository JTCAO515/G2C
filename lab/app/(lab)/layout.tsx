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
          <Link href="/">总览</Link>
          <Link href="/review">抽查{queue?.n ? `（${queue.n}）` : ''}</Link>
          <Link href="/questions">题库与出题</Link>
          <Link href="/contestants">选手与提示词</Link>
          <Link href="/routing">模型选型</Link>
          <Link href="/trials">格式与思考实验</Link>
          <Link href="/decision">意图决策（Jev）</Link>
          <Link href="/harness">Harness 诊断</Link>
          <Link href="/criteria">评分标准</Link>
          <Link href="/settings">设置</Link>
        </nav>
        <span className="status">
          {keys.fake ? <span className="tag warn">假模型模式</span> : !keys.anyReady ? <span className="tag bad">未配置模型密钥</span> : null}
          {settings.paused ? <span className="tag warn">已暂停</span> : <span className="tag good">自动运行中</span>}
          {passwordRequired() && (
            <form action={logout} className="inline"><button className="link small" type="submit">退出</button></form>
          )}
        </span>
      </header>
      <main>{children}</main>
    </>
  );
}
