import { test } from 'node:test';
import assert from 'node:assert/strict';
import { describeInjection, injectionApplies, injectionAppliesAtTurn, parseInjection, withInjection } from '../lib/harness-change.ts';

const SCENARIOS = ['planning', 'practical', 'recommendation', 'emergency', 'chat', 'greeting', 'followup'];

test('an injection needs a trigger and content, and maps max thinking to the provider-neutral depth', () => {
  assert.deepEqual(parseInjection({ kind: 'inject', new_text: 'x' }, SCENARIOS), { error: '注入要写触发条件：题型或关键词至少一项' });
  assert.deepEqual(parseInjection({ kind: 'inject', when: { scenarios: ['practical'] } }, SCENARIOS), { error: '注入内容是空的' });
  assert.ok('error' in parseInjection({ kind: 'depth', when: { keywords: ['visa'] } }, SCENARIOS));
  assert.ok('error' in parseInjection({ kind: 'depth', when: { keywords: ['visa'] }, depth: 'ultra' }, SCENARIOS));
  assert.deepEqual(parseInjection({ kind: 'depth', when: { keywords: ['visa', '签证'] }, depth: 'max' }, SCENARIOS),
    { when: { scenarios: [], keywords: ['visa', '签证'] }, text: null, depth: 'high' });
  // Unknown scenarios are dropped; keywords may come as a comma-separated string.
  assert.deepEqual(parseInjection({ kind: 'inject', when: { scenarios: ['practical', 'nope'], keywords: '退税, tax refund' as unknown as string[] }, new_text: ' card ' }, SCENARIOS),
    { when: { scenarios: ['practical'], keywords: ['退税', 'tax refund'] }, text: 'card', depth: null });
  assert.ok('error' in parseInjection({ kind: 'inject', when: { scenarios: ['chat'] }, new_text: 'x'.repeat(3000) }, SCENARIOS));
  assert.ok('error' in parseInjection({ kind: 'prompt_append', block: 'FACTS', new_text: 'x' }, SCENARIOS));
});

test('every condition given must hold; keywords match case-insensitively anywhere in the conversation', () => {
  const q = { scenario: 'practical', turns: ['Where do I get my Tax Refund at the airport?'] };
  assert.equal(injectionApplies({ scenarios: ['practical'] }, q), true);
  assert.equal(injectionApplies({ scenarios: ['planning'] }, q), false);
  assert.equal(injectionApplies({ keywords: ['tax refund'] }, q), true);
  assert.equal(injectionApplies({ scenarios: ['practical'], keywords: ['退税'] }, q), false);
  assert.equal(injectionApplies({ scenarios: ['followup'], keywords: ['西九龙'] }, { scenario: 'followup', turns: ['去香港', '西九龙怎么过关？'] }), true);
  assert.equal(injectionApplies({}, q), false);
  assert.equal(injectionApplies(null, q), true); // not an injection: plays everywhere
});

test('the injected block follows the system prompt, and the summary says when it fires', () => {
  assert.equal(withInjection('SYSTEM', null), 'SYSTEM');
  assert.match(withInjection('SYSTEM', 'Fact card'), /^SYSTEM\n\nContext for this question[^\n]*\nFact card$/);
  assert.equal(describeInjection({ kind: 'inject', when: { scenarios: ['practical'], keywords: ['退税'] }, new_text: 'x', depth: 'max' }, { practical: '实用办事' }),
    '命中题型 实用办事 且 含关键词 退税时：注入一段上下文，思考 max');
});

test('a later keyword never injects into an earlier answer and remains available for follow-up', () => {
  const question = { scenario: 'followup', turns: ['What can I do at the airport?', 'Where is the VAT refund counter?', 'What should I bring?'] };
  const when = { keywords: ['VAT refund'] };
  assert.equal(injectionApplies(when, question), true);
  assert.deepEqual(question.turns.map((_, index) => injectionAppliesAtTurn(when, question, index)), [false, true, true]);
});
