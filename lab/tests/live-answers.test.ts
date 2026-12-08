import { test } from 'node:test';
import assert from 'node:assert/strict';
import { pairTurns } from '../lib/live-answers.ts';

test('pairs each traveler message with the reply that follows it, skipping system text', () => {
  assert.deepEqual(pairTurns([
    { role: 'system', content: 's' }, { role: 'user', content: 'q1' }, { role: 'assistant', content: 'a1' },
    { role: 'user', content: 'q2' }, { role: 'assistant', content: 'a2' },
  ]), [{ user: 'q1', reply: 'a1' }, { user: 'q2', reply: 'a2' }]);
});

test('drops a last message with no reply and an empty transcript', () => {
  assert.deepEqual(pairTurns([{ role: 'user', content: 'q1' }]), []);
  assert.deepEqual(pairTurns(null), []);
});
