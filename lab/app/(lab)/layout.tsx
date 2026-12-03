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
    { href: '/', label: '工作台', hint: 'Harness 改进与待审核建议' },
    { href: '/harness', label: 'Harness 实验', hint: '提示词实验、Skill 候选与改进报告' },
    { href: '/review', label: `抽查${queue?.n ? `（${queue.n}）` : ''}`, hint: '待人工复核的对战' },
    { href: '/questions', label: '题库', hint: '题目、出题与批量导入' },
    { href: '/contestants', label: '选手', hint: '选手配置与提示词版本' },
    { href: '/routing', label: '模型评分卡', hint: '质量、稳定性、速度和费用对比' },
    { href: '/speed', label: '速度与费用', hint: '各模型的首字、单轮耗时与单次费用' },
    { href: '/trials', label: '回答格式', hint: '格式与思考深度的配对实验' },
    { href: '/decision', label: '意图识别', hint: '意图识别对照与历史实验' },
    { href: '/criteria', label: '评分', hint: '评分规则与裁判提示词' },
    { href: '/settings', label: '设置', hint: '密钥、额度与运行参数' },
  ];
  return (
    <>
      <header className="top">
        <span className="brand">Lio Lab</span>
        <NavLinks items={nav} />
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
