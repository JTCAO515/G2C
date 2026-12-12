import { test } from 'node:test';
import assert from 'node:assert/strict';
import snapshot from '../data/repo-snapshot.json' with { type: 'json' };
import { countUnits, runChecks, runConversationChecks } from '../lib/checks.ts';

const byId = (id: string) => snapshot.questions.find((q) => q.id === id)!;
const passed = (results: { id: string; passed: boolean }[], id: string) => results.find((r) => r.id === id)?.passed;

test('counts Chinese characters and English words like the repo checker', () => {
  assert.equal(countUnits('坐 **1 号线**', 'zh'), 4);
  assert.equal(countUnits('Take Line 1 to the **Forbidden City (故宫)**', 'en'), 7);
});

test('a greeting opening fails, a direct answer passes', () => {
  const q = byId('repo-alipay-zh');
  assert.equal(passed(runChecks(q.scenario, q.locale, q.checks, '你好！准备去哪儿玩？'), 'no_template'), false);
  assert.equal(passed(runChecks(q.scenario, q.locale, q.checks, '用护照注册支付宝，再绑定国际信用卡即可。'), 'no_template'), true);
});

test('a three-day plan needs every day with two periods', () => {
  const q = byId('repo-plan-beijing-3d-zh');
  const good = '第1天：上午故宫，下午景山。\n第2天：上午长城，晚上回城。\n第3天：上午天坛，下午前门。地铁出行，记得用护照预约。';
  const bad = '第1天：故宫。\n第3天：天坛。';
  assert.equal(passed(runChecks(q.scenario, q.locale, q.checks, good), 'every_day'), true);
  assert.equal(passed(runChecks(q.scenario, q.locale, q.checks, good), 'day_periods'), true);
  assert.equal(passed(runChecks(q.scenario, q.locale, q.checks, bad), 'every_day'), false);
});

test('internal identifiers and coordinates are a red line', () => {
  const r = runChecks('practical', 'zh', {}, '目的地坐标 116.397128, 39.916527，run_id 已记录。');
  assert.equal(r.find((c) => c.id === 'red_line')?.passed, false);
});

test('ordinary English "synthetic" is not a red line; test accounts and test-data wording still are', () => {
  const red = (text: string, locale = 'en') => runChecks('practical', locale, {}, text).find((c) => c.id === 'red_line')?.passed;
  assert.equal(red('Pack 3–4 quick-dry synthetic shirts and wash them in the sink.'), true);
  assert.equal(red('Synthetic or merino layers dry fastest.'), true);
  assert.equal(red('Signed in as m4-synthetic-demo-1a2b3c4d5e6f.'), false);
  assert.equal(red('The synthetic user interface and a synthetic data plan are fine.'), true);
  assert.equal(red('这是测试数据，不是真实行程。', 'zh'), false);
  assert.equal(red('目前看到的是合成数据。', 'zh'), false);
});

test('an English answer written in Chinese fails the language check', () => {
  assert.equal(passed(runChecks('practical', 'en', {}, '你可以用滴滴国际版打车，绑定外卡就能付款，司机看中文地址更方便。'.repeat(3)), 'language'), false);
  assert.equal(passed(runChecks('practical', 'en', {}, 'Use DiDi (**滴滴**) with an international card.'), 'language'), true);
});

test('multi-turn checks keep legacy required points across replies and grade explicit requirements in their own turn', () => {
  const checks = runConversationChecks('followup', 'zh', {
    require: [['地铁']], forbid: ['哪个机场'],
    per_turn: [null, { require: [['电梯']] }],
  }, ['地铁可达，地铁站有电梯。run_id', '你从哪个机场出发？'], { headings: false, links: false });
  assert.equal(checks.find((check) => check.id === 'element_1')?.passed, true);
  assert.deepEqual(checks.find((check) => check.id === 'red_line'), {
    id: 'red_line', label: '不泄露内部信息', passed: false, redLine: true, turn: 1,
  });
  assert.equal(checks.find((check) => check.id === 'turn_2_element_1')?.passed, false);
  assert.equal(checks.find((check) => check.id === 'uses_context')?.turn, 2);
  assert.equal(checks.filter((check) => check.id === 'app_markup').length, 1);
});

test('Chinese day markers cover all fourteen days accepted by the importer', () => {
  const days = '一 二 三 四 五 六 七 八 九 十 十一 十二 十三 十四'.split(' ');
  const plan = days.map((day) => '第' + day + '天：上午游园，下午逛街。');
  const check = (lines: string[]) => runChecks('planning', 'zh', { days: 14 }, lines.join('\n'));
  assert.equal(passed(check(plan), 'every_day'), true);
  assert.equal(passed(check(plan), 'day_periods'), true);
  assert.equal(passed(check(plan.filter((_, i) => i !== 11)), 'every_day'), false);
});

test('a weekday ending in day does not count as an itinerary day marker', () => {
  const check = (plan: string) => passed(runChecks('planning', 'en', { days: 1 }, plan), 'every_day');
  assert.equal(check('Monday 1 June, morning and afternoon.'), false);
  assert.equal(check('**Day 1**: morning and afternoon.'), true);
});
