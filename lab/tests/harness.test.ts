import { test } from 'node:test';
import assert from 'node:assert/strict';
import snapshot from '../data/repo-snapshot.json' with { type: 'json' };
import map from '../data/harness-snapshot.json' with { type: 'json' };
import { applyChange } from '../lib/harness-change.ts';

const base = { text_zh: snapshot.prompts.zh_flat, text_en: snapshot.prompts.en_flat };
const blocks = map.prompt_blocks;
const block = (name: string) => blocks.find((b) => b.name === name)!;

test('the harness map covers the prompt the lab plays', () => {
  const played = blocks.filter((b) => b.in_lab_zh || b.in_lab_en);
  assert.ok(played.length >= 12);
  for (const name of snapshot.invariants.length ? ['FACTS', 'ENTRY', 'SAVING', 'EMERGENCY', 'INTERNAL'] : []) {
    assert.equal(block(name).invariant, true);
  }
});

test('replacing a block changes only that block in both locales', () => {
  const out = applyChange({ kind: 'prompt_replace', block: 'OPENING', new_text: 'Answer first.' }, base, blocks, snapshot.invariants);
  assert.ok(!('error' in out));
  if ('error' in out) return;
  assert.ok(!out.zh.includes(block('OPENING').text) && out.zh.includes('Answer first.'));
  assert.ok(!out.en.includes(block('OPENING').text) && out.en.includes('Answer first.'));
  assert.equal(out.zh.replace('Answer first.', block('OPENING').text), base.text_zh);
});

test('a locale block only changes its own locale', () => {
  const out = applyChange({ kind: 'prompt_append', block: 'LANGUAGE.en', new_text: 'Keep it plain.' }, base, blocks, snapshot.invariants);
  assert.ok(!('error' in out));
  if ('error' in out) return;
  assert.equal(out.zh, base.text_zh);
  assert.ok(out.en.includes(`${block('LANGUAGE.en').text} Keep it plain.`));
});

test('invariant blocks can take an addition but not a replacement', () => {
  assert.ok('error' in applyChange({ kind: 'prompt_replace', block: 'FACTS', new_text: 'Be accurate.' }, base, blocks, snapshot.invariants));
  assert.ok(!('error' in applyChange({ kind: 'prompt_append', block: 'FACTS', new_text: 'Say where to check.' }, base, blocks, snapshot.invariants)));
});

test('blocks the lab does not play, unknown blocks and $ patterns', () => {
  const unplayed = applyChange({ kind: 'prompt_replace', block: 'TOOLS', new_text: 'x' }, base, blocks, snapshot.invariants);
  assert.ok('error' in unplayed && unplayed.error.includes('只能在仓库里验证'));
  assert.ok('error' in applyChange({ kind: 'prompt_replace', block: 'NOPE', new_text: 'x' }, base, blocks, snapshot.invariants));
  const dollar = applyChange({ kind: 'prompt_replace', block: 'OPENING', new_text: 'Costs $& or $1.' }, base, blocks, snapshot.invariants);
  assert.ok(!('error' in dollar) && dollar.en.includes('Costs $& or $1.'));
});
