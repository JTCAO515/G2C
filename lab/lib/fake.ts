// Stand-in models for LAB_FAKE_MODELS=1: they return replies of the right shape so the whole loop and every
// page can be exercised without keys or cost. The content is filler and the scores are random; nothing
// produced in this mode says anything about real model quality.
export type Purpose = 'answer' | 'judge' | 'generate' | 'reflect' | 'analyze' | 'synthesize' | 'classify' | 'report_review' | 'distill';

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

function judge(labels: string[], turns: string[] = []): string {
  const scored = labels.map((label) => {
    const base = 1 + Math.floor(Math.random() * 4);
    const dim = () => Math.max(1, Math.min(4, base + Math.round(Math.random() * 2 - 1)));
    return {
      label,
      task: dim(), concrete: dim(), accuracy: dim(), format: dim(), reading: dim(), followup: dim(),
      verdict: base >= 3 ? 'useful' : base === 2 ? 'needs_work' : 'inadequate',
      reason: pick(['先给了结论，步骤清楚。', '开头寒暄，结论藏在后面。', '缺少具体线路和时间。', '追问很贴合，但价格写得太死。']),
      quote: '（示意数据）',
      fact_issue: Math.random() < 0.1 ? '票价写成固定数字，可能已变化。' : '',
    };
  });
  const ranking = [...scored].sort((a, b) => b.task + b.concrete - (a.task + a.concrete)).map((s) => s.label);
  const zh = /[\u4e00-\u9fff]/.test(turns.join(''));
  const better_answer = zh
    ? '（示意优化答案）先说结论：可以，但要先准备好护照。\n\n1. 打开支付宝，绑定国际信用卡。\n2. 进站时出示乘车码。\n3. 票价以官方为准。\n\n你今天从哪个站出发？'
    : '(Sample improved answer) Short answer: yes, with your passport ready.\n\n1. Link your card in Alipay.\n2. Scan the metro QR code at the gate.\n3. Fares vary; check the official app.\n\nWhich station are you starting from?';
  return JSON.stringify({ answers: scored, ranking, better_answer, better_note: '（示意）把结论提前，补上核验路径。' });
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
  if (input.purpose === 'judge') return judge(ctx.labels ?? ['A'], ctx.turns ?? []);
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
  if (input.purpose === 'analyze') return JSON.stringify(analyze(JSON.stringify(input.messages)));
  if (input.purpose === 'distill') return JSON.stringify({
    title: '在缺事实时明确核验路径（示意）',
    rationale: '（示意）从对照中提炼出：以可执行动作开头，对缺失的地点信息保持明确。',
    change: { kind: 'prompt_append', block: 'OPENING', new_text: 'When a key travel detail is uncertain, name the exact official channel or check that resolves the uncertainty.' },
    evidenceIds: (ctx.sampleIds ?? []).slice(0, 3),
    verification: '（示意）留出题上检查事实准确、追问衔接和对照质量差。',
  });
  if (input.purpose === 'report_review' && ctx.postTraining) return JSON.stringify({
    verdict: 'approve', finding: '（示意）限定在回答提示词，保留事实和安全底线。',
    risks: '（示意）核验渠道可能仍不具体，需用留出题验。',
  });
  if (input.purpose === 'report_review') return JSON.stringify({
    summary: '（示意）逐条核对题目、改动和验收。去 G2C 复验工具证据和事实边界。',
    items: (ctx.itemIds ?? []).map((id: string) => ({
      id, verdict: 'needs_evidence', finding: '（示意）对照例说明问题，但尚无独立产品验收。',
      nextTest: '（示意）同题盲评基线，再加一条事实缺失反例，逐项记录准确性。',
    })),
  });
  if (input.purpose === 'synthesize') {
    // Like the real synthesizer: cite proposals by id and leave change and target to the drafts.
    const proposals = (ctx.numbered ?? []).flatMap((d: { proposals: any[] }) => d.proposals);
    const merged = new Map<string, any>();
    for (const p of proposals) {
      const prev = merged.get(p.title);
      const { change: _c, target: _t, id, ...rest } = p;
      merged.set(p.title, prev ? { ...prev, sources: [...prev.sources, id] } : { ...rest, sources: [id] });
    }
    return JSON.stringify({
      summary: '（示意数据）现役和最强参照差 20 分左右，主要差在“具体可用”和“任务推进”：开头铺垫多、缺线路和时间。先改 OPENING 和回答结构，再看任务理解能不能补上缺的条件。',
      items: [...merged.values()].sort((a, b) => b.sources.length - a.sources.length),
    });
  }
  return JSON.stringify({
    zh: `${ctx.promptZh} Lead with the answer in the first sentence; when the traveler mentions luggage, children or elderly people, adapt the route to it.`,
    en: `${ctx.promptEn} Lead with the answer in the first sentence; when the traveler mentions luggage, children or elderly people, adapt the route to it.`,
    rationale: '（示意）低分题多数开头寒暄、没有回应行李和老人等约束，所以加了一条“先给结论、回应约束”。',
    changes: ['第一句必须是结论', '游客提到行李、孩子、老人时调整路线'],
  });
}

function analyze(evidence: string) {
  // Cite real rounds from the evidence pack, plus one made-up id, so the report shows looked-up examples and a
  // "no such round" warning the way real analysts' mistakes would.
  const rounds = [...new Set(evidence.match(/r-[0-9a-f]{8}/g) ?? [])];
  const concrete = () => ({
    scope: `（示意）实用/zh ${Math.min(rounds.length, 9)}/60 轮，约占现役失分的三成`,
    examples: [...rounds.sort(() => Math.random() - 0.5).slice(0, 2).map((round) => ({ round, note: '（示意）开头铺垫，结论在第二段' })), { round: 'r-00000000', note: '（示意）写错的编号' }],
    steps: ['第 1 步：在 lio_prompt.py 的 OPENING 常量后追加一句', '第 2 步：在 backend/message/tests/test_lio_prompt.py 断言新句子在 zh/en 两版都出现'],
    metric: { name: '“不以寒暄开头”检查失败率（现役）', now: '30%', target: '≤10%', rounds: 20 },
  });
  const skillSample = evidence.split('## 候选 Skill 的问题样本')[1]?.split('## 6.')[0] ?? '';
  const skillRounds = [...new Set(skillSample.match(/r-[0-9a-f]{8}/g) ?? [])].slice(0, 2);
  const all = [
    { area: 'prompt', title: '开头直接给结论', problem: '（示意）现役常以铺垫开头，结论在第二段。', evidence: '（示意）不以寒暄开头检查失败率 30%。',
      change: { kind: 'prompt_append', block: 'OPENING', new_text: 'The first sentence must answer the question or give the first action.' },
      target: ['backend/message/cj_message/lio_prompt.py'], expected: '表达和任务推进各 +0.2', risk: '紧急题以外变化不大', priority: 'P1', confidence: 0.6, test: '工作台配对 20 轮' },
    { area: 'prompt', title: '回应游客的约束', problem: '（示意）提到老人、行李时路线没有调整。', evidence: '（示意）practical/zh 差距 25 分。',
      change: { kind: 'prompt_append', block: 'ANSWER', new_text: 'When the traveler mentions luggage, children, elderly people or a budget, adapt the route and say how.' },
      target: ['backend/message/cj_message/lio_prompt.py'], expected: '具体可用 +0.3', risk: '回答变长', priority: 'P0', confidence: 0.7, test: '工作台配对 20 轮' },
    { area: 'inject', title: '实用题注入核验指引（示意）', problem: '（示意）实用办事题常把需要核实的细节说死。', evidence: '（示意）实用/zh 准确靠谱 2.4。',
      change: { kind: 'inject', when: { scenarios: ['practical'], keywords: [] }, new_text: '(Sample) When a fee, hour or rule may change, give a range and name the official place to check.', depth: 'max' },
      target: ['backend/message/cj_message/lio_prompt.py'], expected: '准确靠谱 +0.3', risk: '回答变长', priority: 'P1', confidence: 0.5, test: '工作台注入配对 20 轮' },
    { area: 'flow', title: '缺关键条件时任务理解只问一个问题', problem: '（示意）没有日期时回答猜了日期。', evidence: '（示意）planning/en 低分题 3 道都缺日期。',
      change: { kind: 'code', detail: '在任务理解里把缺日期列为必须追问的条件。' },
      target: ['backend/cj_api/lio_tasks.py'], expected: '规划题追问价值提高', risk: '多一次来回', priority: 'P2', confidence: 0.4, test: 'backend/cj_api/tests/test_lio_tasks.py' },
    { area: 'prompt', title: '底线块不能替换（应被拒）', problem: '（示意）', evidence: '（示意）',
      change: { kind: 'prompt_replace', block: 'FACTS', new_text: 'Be accurate.' }, target: ['backend/message/cj_message/lio_prompt.py'],
      expected: '', risk: '', priority: 'P2', confidence: 0.2, test: '' },
  ];
  const proposals: unknown[] = all.filter(() => Math.random() < 0.8).map((p) => ({ ...p, ...concrete() }));
  if (skillRounds.length === 2) {
    proposals.push({
      area: 'skill', title: '交通问题的出发条件核对（示意）',
      problem: '（示意）缺少城市、出发地或目的地时，游客容易拿到无法照做的路线。',
      examples: skillRounds.map((round) => ({ round, note: '（示意）用于验证 Skill 展示，不作为产品证据' })),
      change: { kind: 'skill', skill: {
        trigger: '游客明确询问起点到终点的交通方式。', inputs: '城市、起点、终点和官方路线结果。',
        procedure: '先检查必要地点，然后查询路线并讲清下一步。', output: '先给建议，再列可执行步骤。',
        boundary: '地点不完整时追问。路线工具无结果时说明可查询的渠道。',
      }},
      test: '用两道交通正例、一道地点推荐反例和一道路线缺失题验证。',
    });
  }
  return { findings: '（示意）开头铺垫多，约束回应不足。', proposals };
}
