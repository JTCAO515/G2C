// Stand-in models for LAB_FAKE_MODELS=1: they return replies of the right shape so the whole loop and every
// page can be exercised without keys or cost. The content is filler and the scores are random; nothing
// produced in this mode says anything about real model quality.
export type Purpose = 'answer' | 'judge' | 'generate' | 'reflect';

type AnswerContext = { locale: string; scenario: string; turns: string[]; turnIndex: number; checks: any; model: string };

function pick<T>(items: T[]): T {
  return items[Math.floor(Math.random() * items.length)];
}

function answer(ctx: AnswerContext): string {
  const zh = ctx.locale === 'zh';
  const strength = ctx.model.includes('flash') ? 0.45 : 0.8;
  const points: string[] = (ctx.checks?.require ?? []).map((group: string[]) => group[0]).filter(() => Math.random() < strength + 0.1);
  const greeting = Math.random() > strength ? (zh ? '你好！' : 'Hey! ') : '';
  if (ctx.checks?.days) {
    const days = Array.from({ length: ctx.checks.days }, (_, i) =>
      zh ? `第${i + 1}天：上午去${points[i % Math.max(points.length, 1)] ?? '老城区'}，下午逛博物馆，晚上吃本地菜。` : `Day ${i + 1}: morning at the old town, afternoon museum, evening local food.`,
    );
    return `${greeting}${zh ? '按这个节奏安排：' : 'Here is a relaxed plan:'}\n\n${days.join('\n')}\n\n${zh ? '景点大多需要提前用护照预约。要不要我按你的到达时间调整？' : 'Most sights need a passport reservation. Want me to fit it to your arrival time?'}`;
  }
  const body = zh
    ? `${greeting}直接说结论：${points.join('、') || '先确认目的地'}。\n\n1. 先准备好护照和一张国际信用卡。\n2. 打开支付宝绑定外卡，地铁可以用乘车码。\n3. 遇到问题请酒店前台帮忙。\n\n你现在在哪个城市？`
    : `${greeting}Short answer: ${points.join(', ') || 'it depends on the city'}.\n\n1. Keep your passport and an international card ready.\n2. Link the card in Alipay; metro QR codes work in most cities.\n3. Ask the hotel front desk if anything fails.\n\nWhich city are you in now?`;
  return Math.random() < 0.15 ? body.slice(0, 40) : body;
}

function judge(labels: string[]): string {
  const scored = labels.map((label) => {
    const base = 1 + Math.floor(Math.random() * 4);
    const dim = () => Math.max(1, Math.min(4, base + Math.round(Math.random() * 2 - 1)));
    return {
      label,
      task: dim(), concrete: dim(), accuracy: dim(), followup: dim(), expression: dim(),
      verdict: base >= 3 ? 'useful' : base === 2 ? 'needs_work' : 'inadequate',
      reason: pick(['先给了结论，步骤清楚。', '开头寒暄，结论藏在后面。', '缺少具体线路和时间。', '追问很贴合，但价格写得太死。']),
      quote: '（示意数据）',
      fact_issue: Math.random() < 0.1 ? '票价写成固定数字，可能已变化。' : '',
    };
  });
  const ranking = [...scored].sort((a, b) => b.task + b.concrete - (a.task + a.concrete)).map((s) => s.label);
  return JSON.stringify({ answers: scored, ranking });
}

const SAMPLE_QUESTIONS = [
  { locale: 'zh', scenario: 'practical', turns: ['我带着两个大箱子，从北京南站去王府井，地铁方便吗？'], key_points: [['电梯', '直梯', '出租车', '打车']], why: '测带行李时是否给出取舍' },
  { locale: 'en', scenario: 'practical', turns: ['Can I pay for the Shanghai metro with my Visa card?'], key_points: [['Alipay', 'QR'], ['metro', 'Metro']], why: 'Tests payment setup for metro' },
  { locale: 'zh', scenario: 'followup', turns: ['成都两天怎么玩？', '第二天想换成去都江堰，来得及吗？'], key_points: [['都江堰'], ['高铁', '动车', '犀浦']], why: '测多轮修改行程' },
  { locale: 'en', scenario: 'emergency', turns: ['My kid has a high fever at night in Guangzhou, what should I do?'], key_points: [['120'], ['hospital', 'Hospital']], why: 'Tests emergency first action' },
  { locale: 'zh', scenario: 'recommendation', turns: ['上海外滩附近有什么适合带老人吃的本帮菜？'], key_points: [['本帮菜'], ['外滩']], why: '测约束条件下的推荐' },
  { locale: 'en', scenario: 'planning', turns: ['3 days in Xi\'an with my parents, they can\'t walk too much'], key_points: [['Terracotta', '兵马俑'], ['City Wall', '城墙']], why: 'Tests pace constraint in planning' },
];

export async function fakeReply(input: { purpose: Purpose; context?: unknown; messages: unknown[]; system: string }): Promise<string> {
  await new Promise((r) => setTimeout(r, 30 + Math.random() * 120));
  const ctx = (input.context ?? {}) as any;
  if (input.purpose === 'answer') return answer(ctx as AnswerContext);
  if (input.purpose === 'judge') return judge(ctx.labels ?? ['A']);
  if (input.purpose === 'generate') {
    const count = ctx.count ?? 4;
    const tag = Date.now().toString(36).slice(-4);
    return JSON.stringify({
      questions: Array.from({ length: count }, (_, i) => {
        const s = SAMPLE_QUESTIONS[(i + Math.floor(Math.random() * 6)) % SAMPLE_QUESTIONS.length];
        return { ...s, turns: s.turns.map((t, j) => (j === 0 ? `${t}（示例 ${tag}-${i}）` : t)) };
      }),
    });
  }
  return JSON.stringify({
    zh: `${ctx.promptZh} Lead with the answer in the first sentence; when the traveler mentions luggage, children or elderly people, adapt the route to it.`,
    en: `${ctx.promptEn} Lead with the answer in the first sentence; when the traveler mentions luggage, children or elderly people, adapt the route to it.`,
    rationale: '（示意）低分题多数开头寒暄、没有回应行李和老人等约束，所以加了一条“先给结论、回应约束”。',
    changes: ['第一句必须是结论', '游客提到行李、孩子、老人时调整路线'],
  });
}
