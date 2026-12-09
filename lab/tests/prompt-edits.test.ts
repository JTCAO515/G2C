import { test } from 'node:test';
import assert from 'node:assert/strict';
import { applyPromptEdits, parsePromptEdits } from '../lib/prompt-edits.ts';

test('prompt edits parse to a short list of from/to strings', () => {
  assert.deepEqual(parsePromptEdits(undefined), []);
  assert.deepEqual(parsePromptEdits([{ from: 'End with a question.', to: '' }]), [{ from: 'End with a question.', to: '' }]);
  assert.ok('error' in (parsePromptEdits('x') as object));
  assert.ok('error' in (parsePromptEdits([{ from: ' ', to: 'x' }]) as object));
  assert.ok('error' in (parsePromptEdits([{ from: 'a', to: 1 }]) as object));
  assert.ok('error' in (parsePromptEdits(Array.from({ length: 9 }, () => ({ from: 'a', to: 'b' }))) as object));
  assert.ok('error' in (parsePromptEdits([{ from: '', to: 'x' }]) as object));
  assert.ok('error' in (parsePromptEdits([null, 'x']) as object));
  assert.ok('error' in (parsePromptEdits([{ from: 'a'.repeat(4001), to: '' }]) as object));
});

test('each edit replaces a sentence that occurs exactly once, in order', () => {
  const prompt = 'Answer first. End with a question. Be kind.';
  assert.equal(applyPromptEdits(prompt, []), prompt);
  assert.equal(applyPromptEdits(prompt, [{ from: 'End with a question.', to: 'Do not end with a question.' }]),
    'Answer first. Do not end with a question. Be kind.');
  // Later edits see the text after earlier ones, so an edit can extend what an earlier one wrote.
  assert.equal(applyPromptEdits(prompt, [{ from: 'Be kind.', to: 'Be kind. Be brief.' }, { from: 'Be brief.', to: 'Be short.' }]),
    'Answer first. End with a question. Be kind. Be short.');
  assert.deepEqual(applyPromptEdits(prompt, [{ from: 'Missing.', to: '' }]), { error: 'prompt_edits[0].from must occur exactly once in the prompt' });
  assert.deepEqual(applyPromptEdits('a. a.', [{ from: 'a.', to: 'b.' }]), { error: 'prompt_edits[0].from must occur exactly once in the prompt' });
  // Overlapping matches count: "aa" is in "aaa" twice.
  assert.ok('error' in (applyPromptEdits('aaa', [{ from: 'aa', to: 'b' }]) as object));
  // An earlier edit that makes a later from occur twice fails instead of replacing the first one.
  assert.deepEqual(applyPromptEdits('x y', [{ from: 'x', to: 'y' }, { from: 'y', to: 'z' }]),
    { error: 'prompt_edits[1].from must occur exactly once in the prompt' });
});
