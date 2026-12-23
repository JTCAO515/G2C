import Link from 'next/link';

const ARCHIVE_LINKS = [
  { href: '/questions', title: '题库与答题（1.0）', desc: '旧版题库、DeepSeek 回答、评委打分与优化答案（只读兼容）' },
  { href: '/focus', title: '50 题复测（1.0）', desc: '固定低分题、常用场景与高分对照的历史复测系列' },
  { href: '/harness', title: 'Harness 实验与报告（1.0）', desc: '按题型注入、提示词实验与历史改进报告' },
  { href: '/criteria', title: '评审标准（1.0）', desc: '旧版 6 维量表、JT 规则与评委提示词存档' },
  { href: '/decision', title: '意图识别实验（1.0）', desc: 'Jev / 通义意图 / 千问 4 Max 门卫历史数据' },
  { href: '/trials', title: '格式与思考深度试验（1.0）', desc: '历史版式与思考深度对比结果' },
  { href: '/prompts', title: '提示词版本库（1.0）', desc: '历史提示词快照与演变谱系' },
  { href: '/contestants', title: '选手名册（1.0）', desc: '历史参赛模型与停用记录' },
  { href: '/review', title: '抽查队列（1.0）', desc: '历史人工抽查与分歧复核' },
  { href: '/routing', title: '模型路由（1.0）', desc: '历史路由评估记录' },
  { href: '/speed', title: '延迟与速度（1.0）', desc: '历史首字延迟与耗时统计' },
  { href: '/settings', title: '系统设置', desc: '自动运行暂停开关、预算限额与模型名单' },
];

export default function V1ArchivePage() {
  return (
    <div className="v2-page">
      <header className="review-heading">
        <div>
          <span className="tag warn">1.0 只读归档</span>
          <h1>LioLab 1.0 历史工作台归档</h1>
          <div className="small muted">
            全部 1.0 历史数据库表与路由已完整保留且零删改。新评测、全真 <code>lio_harness</code> 确定性沙盒与三集盲测门禁均在 <Link href="/">LioLab 2.0 控制台</Link> 进行。
          </div>
        </div>
        <Link className="button primary" href="/">返回 LioLab 2.0 →</Link>
      </header>

      <div className="v2-archive-grid">
        {ARCHIVE_LINKS.map((item) => (
          <Link href={item.href} className="card v2-archive-card" key={item.href}>
            <b>{item.title}</b>
            <div className="small muted" style={{ marginTop: 4 }}>{item.desc}</div>
          </Link>
        ))}
      </div>
    </div>
  );
}
