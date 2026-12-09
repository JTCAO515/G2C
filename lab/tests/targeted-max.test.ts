import { test } from 'node:test';
import assert from 'node:assert/strict';
import { injectionApplies, parseInjection } from '../lib/harness-change.ts';
import { targetedMaxClasses, turnHitsTargetedMax } from '../lib/targeted-max.ts';

test('the five classes of G2C rule v1', () => {
  assert.deepEqual(targetedMaxClasses('我拿美国护照，能走240小时过境免签吗', 0), ['entry']);
  assert.deepEqual(targetedMaxClasses('西九龙出发，在哪里办出境', 0), ['cross_border']);
  assert.deepEqual(targetedMaxClasses('Can I pay with Mastercard at the station?', 0), ['payment']);
  assert.deepEqual(targetedMaxClasses('那如果下雨呢，还是去颐和园吗', 2), ['multi_turn']);
  assert.deepEqual(targetedMaxClasses('那如果下雨呢', 1, 'c2-max-v1'), [], 'v1: reasoning words only count from the third traveler turn');
  assert.deepEqual(targetedMaxClasses('那如果下雨呢', 1, 'c2-max-v2'), ['multi_turn'], 'v2: from the second');
  assert.deepEqual(targetedMaxClasses('那如果下雨呢', 1), [], 'v3: back to the third');
  assert.deepEqual(targetedMaxClasses('那如果下雨呢', 0), []);
  assert.deepEqual(targetedMaxClasses('能把长城挪到第三天上午吗', 0), ['rearrange']);
  assert.deepEqual(targetedMaxClasses('能把长城挪到别的地方吗', 0), [], 'a rearrange verb alone is not enough');
  assert.deepEqual(targetedMaxClasses('故宫怎么去', 0), []);
});

test('v3 drops bare English passport, pay, fee and cash but keeps the Chinese words', () => {
  assert.deepEqual(targetedMaxClasses('Do I need my passport for the museum?', 0, 'c2-max-v1'), ['entry']);
  assert.deepEqual(targetedMaxClasses('Do I need my passport for the museum?', 0), []);
  assert.deepEqual(targetedMaxClasses('Is there a fee, or can I pay cash?', 0, 'c2-max-v1'), ['payment']);
  assert.deepEqual(targetedMaxClasses('Is there a fee, or can I pay cash?', 0), []);
  assert.deepEqual(targetedMaxClasses('Can I use WeChat Pay or a credit card?', 0), ['payment']);
  assert.deepEqual(targetedMaxClasses('Do I need a visa?', 0), ['entry']);
  assert.deepEqual(targetedMaxClasses('要带护照吗，能付现金吗', 0), ['entry', 'payment']);
});

test('word boundaries follow Python: a Chinese character is a word character', () => {
  assert.deepEqual(targetedMaxClasses('I need a visa', 0), ['entry']);
  assert.deepEqual(targetedMaxClasses('办visa签', 0), []);
  assert.deepEqual(targetedMaxClasses('payday loans', 0, 'c2-max-v1'), []);
});

test('a rule trigger matches a question when any traveler turn hits, and parses without scenarios or keywords', () => {
  const parsed = parseInjection({ kind: 'depth', depth: 'max', when: { rule: 'c2-max-v3' } }, ['practical']);
  assert.deepEqual(parsed, { when: { rule: 'c2-max-v3' }, text: null, depth: 'high' });
  assert.equal(injectionApplies({ rule: 'c2-max-v1' }, { scenario: 'practical', turns: ['故宫怎么去', '要带护照吗'] }), true);
  assert.equal(injectionApplies({ rule: 'c2-max-v1' }, { scenario: 'practical', turns: ['故宫怎么去'] }), false);
  assert.equal(turnHitsTargetedMax(['故宫怎么去', '要带护照吗'], 0), false);
  assert.equal(turnHitsTargetedMax(['故宫怎么去', '要带护照吗'], 1), true);
  assert.deepEqual(parseInjection({ kind: 'depth', depth: 'max', when: { rule: 'other' } }, []), { error: '不认识的触发规则：other' });
});

test('a whole G2C prompt as base: the experiment plays every question, the rule still picks max per turn', async () => {
  const { G2C_PROMPTS } = await import('../lib/g2c-prompts.ts');
  const { createHash } = await import('node:crypto');
  for (const prompt of Object.values(G2C_PROMPTS)) {
    assert.equal(createHash('sha256').update(prompt.zh).digest('hex'), prompt.sha256.zh);
    assert.equal(createHash('sha256').update(prompt.en).digest('hex'), prompt.sha256.en);
  }
  assert.match(G2C_PROMPTS['g2c-v2-800'].zh, /up to 800 characters or 500 words in total/);
  assert.match(G2C_PROMPTS['g2c-2442'].zh, /up to 1000 characters or 600 words in total/);
  // g2c-v2-800 with the two P0-A host sections right after the role (paragraph 0), nothing else changed.
  const dialogue = G2C_PROMPTS['g2c-v2-800-dialogue'].en;
  assert.ok(dialogue.includes(' The last user message is the current request.'));
  assert.ok(dialogue.includes('advise skipping the dish. '));
  assert.equal(dialogue.replace(/ The last user message is the current request\..*?advise skipping the dish\./, ''), G2C_PROMPTS['g2c-v2-800'].en);
  const parsed = parseInjection({ kind: 'depth', depth: 'max', when: { rule: 'c2-max-v3' }, base: 'g2c-2442' }, ['practical']);
  assert.deepEqual(parsed, { when: { rule: 'c2-max-v3', all: true }, text: null, depth: 'high' });
  if ('error' in parsed) return;
  assert.equal(injectionApplies(parsed.when, { scenario: 'practical', turns: ['故宫怎么去'] }), true);
  assert.equal(turnHitsTargetedMax(['故宫怎么去'], 0, 'c2-max-v3'), false);
  assert.deepEqual(parseInjection({ kind: 'depth', base: 'g2c-2442' }, []), { when: { all: true }, text: null, depth: null });
  assert.deepEqual(parseInjection({ kind: 'depth', depth: 'max', base: 'nope' }, []), { error: '不认识的底稿提示词：nope' });
});
