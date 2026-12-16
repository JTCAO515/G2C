import test from 'node:test';
import assert from 'node:assert/strict';
import { FOCUS_ARMS, type Mark, type Observation, type Sample } from '../lib/focus-design.ts';
import { armKey, compare, decide, entries, isRewriteGeneration, LIVE, lineup, noise, screen, type Generation } from '../lib/focus-series.ts';

const dims = { accuracy: 3, task: 3, concrete: 3, reading: 3, format: 3, followup: 3 };
const mark = (score: number, extra: Partial<Mark> = {}): Mark => ({ score, accuracy: 3, red: false, injected: 1, latency: 1, dims, ...extra });
const samples: Sample[] = Array.from({ length: 50 }, (_, index) => ({
  id: 'q' + index, scenario: 'practical', locale: 'en', turns: ['t' + index], score: 50, round_id: 'r' + index,
  answer_id: 'a' + index, fingerprint: 'f', created_at: '2026-12-15', topic: '其他', band: index < 45 ? '低分' : '高分',
}));
// Live 70 with a little per-question wobble; each arm's offset from live; noise added per generation.
function generation(number: number, arms = FOCUS_ARMS, offsets = [6, 0, -5], wobble = 0, rewrite = false): Generation {
  const rows: Observation[] = samples.map((sample, index) => {
    const base = 70 + (index % 5) - 2 + (index % 2 ? wobble : -wobble);
    return { question: sample.id, round: `g${number}-${index}`, marks: [mark(base), ...arms.map((_, slot) => mark(base + offsets[slot]))] };
  });
  return { generation: number, arms, rows, samples: rewrite ? samples.map(sample => ({ ...sample, rewritten: ['other'] })) : samples };
}

test('the same arm text pools across generations; keywords make a different arm', () => {
  assert.equal(armKey(FOCUS_ARMS[0]), armKey({ text: FOCUS_ARMS[0].text + '  ' }));
  assert.notEqual(armKey(FOCUS_ARMS[0]), armKey({ ...FOCUS_ARMS[0], keywords: ['train'] }));
  const all = entries([generation(1), generation(2), generation(3)]);
  const result = compare(all, armKey(FOCUS_ARMS[0]), LIVE);
  assert.equal(result.pairs, 150);
  assert.equal(result.questions, 50);
  assert.equal(result.gain, 6);
  assert.equal(result.low, 6);
  assert.equal(compare(all, armKey(FOCUS_ARMS[2]), LIVE).gain, -5);
});

test('promotion waits for enough pooled pairs; worse or unsafe challengers leave; rewrites do not count', () => {
  const keys = FOCUS_ARMS.map(armKey);
  const one = decide(entries([generation(1)]), null, keys);
  assert.equal(one.promoted, null);
  assert.deepEqual(one.verdicts.map(verdict => verdict.outcome), ['keep', 'keep', 'keep']);
  const rewritten = decide(entries([generation(1), generation(2, FOCUS_ARMS, [6, 0, -5], 0, true)]), null, keys);
  assert.equal(rewritten.promoted, null);
  const two = decide(entries([generation(1), generation(2)]), null, keys);
  assert.equal(two.promoted, keys[0]);
  assert.deepEqual(two.verdicts.map(verdict => verdict.outcome), ['promote', 'keep', 'drop']);
  const unsafe = generation(3);
  unsafe.rows[0].marks[2].red = true;
  assert.equal(decide(entries([generation(1), generation(2), unsafe]), null, keys).verdicts[1].outcome, 'drop');
  // The same red line on the reference's answer to that round is the question, not the arm: it neither counts nor drops.
  const shared = generation(3);
  shared.rows[0].marks[0].red = true;
  shared.rows[0].marks[2].red = true;
  const sharedResult = compare(entries([shared]), keys[1], LIVE);
  assert.equal(sharedResult.red, 0);
  assert.equal(sharedResult.redSeen, 1);
  assert.equal(decide(entries([generation(1), shared]), null, keys).verdicts[1].outcome, 'keep');
  const strong = generation(3, FOCUS_ARMS, [6, 0, -5]);
  for (const [index, sample] of samples.entries()) if (sample.band === '高分') strong.rows[index].marks[1].score! -= 40;
  assert.equal(decide(entries([generation(1, FOCUS_ARMS, [6, 0, -5]), strong]), null, keys).promoted, null);
  const stale = decide(entries([generation(1), generation(2), generation(3)]), null, [keys[1]]);
  assert.equal(stale.verdicts[0].outcome, 'drop');
});

test('the champion leads the next lineup and challengers are measured against it', () => {
  const history = [generation(1), generation(2)];
  const next = lineup(entries(history), FOCUS_ARMS, null);
  assert.equal(next.promoted, armKey(FOCUS_ARMS[0]));
  assert.equal(next.champion?.text, FOCUS_ARMS[0].text);
  assert.deepEqual(next.arms.map(arm => arm.text), [FOCUS_ARMS[0].text, FOCUS_ARMS[1].text]);
  assert.equal(next.vacancies, 1);
  assert.deepEqual(next.dropped, [armKey(FOCUS_ARMS[2])]);
  // Third generation: the champion and a new challenger 3 points above it.
  const fresh = { title: 'new', text: 'Lead with the decision and keep every condition the traveler gave in mind.' };
  const lineup3 = [FOCUS_ARMS[0], FOCUS_ARMS[1], fresh];
  const later = [...history, generation(3, lineup3, [6, 0, 9]), generation(5, lineup3, [6, 0, 9])];
  const versus = compare(entries(later), armKey(fresh), armKey(FOCUS_ARMS[0]));
  assert.equal(versus.gain, 3);
  const after = lineup(entries(later), lineup3, armKey(FOCUS_ARMS[0]));
  assert.equal(after.promoted, armKey(fresh));
  assert.equal(after.arms[0].text, fresh.text);
  assert.ok(!after.arms.some(arm => arm.text === FOCUS_ARMS[0].text));
  assert.equal(isRewriteGeneration(4), true);
  assert.equal(isRewriteGeneration(5), false);
});

test('noise is the spread of the same live question between generations', () => {
  assert.equal(noise(entries([generation(1)])), null);
  const spread = noise(entries([generation(1, FOCUS_ARMS, [0, 0, 0], 2), generation(2, FOCUS_ARMS, [0, 0, 0], -2)]))!;
  assert.equal(spread.questions, 50);
  assert.ok(Math.abs(spread.single - Math.sqrt(8)) < 1e-9);
  assert.ok(Math.abs(spread.paired50 - Math.sqrt(8) * Math.SQRT2 / Math.sqrt(50)) < 1e-9);
});

test('a single-judged promotion waits for one double-judged generation and is held back if it fails there', () => {
  const keys = FOCUS_ARMS.map(armKey);
  const single = (number: number, offsets = [6, 0, -5]) => ({ ...generation(number, FOCUS_ARMS, offsets), jury: 'single' as const });
  // Two screened generations prove arm A: it is not promoted yet, the same arms (minus the dropped one) go to both judges.
  const held = screen(entries([single(1), single(2)]), FOCUS_ARMS, null, null, [], 2);
  assert.equal(held.promoted, null);
  assert.equal(held.jury, 'double');
  assert.equal(held.confirming, keys[0]);
  assert.deepEqual(held.arms.map(armKey), [keys[0], keys[1]]);
  assert.deepEqual(held.dropped, [keys[2]]);
  const arms = held.arms;
  // The double-judged generation agrees: promoted, back to one judge.
  const confirmed = screen(entries([single(1), single(2), generation(3, arms, [6, 0])]), arms, null, keys[0], [], 3);
  assert.equal(confirmed.promoted, keys[0]);
  assert.equal(confirmed.checked, 'passed');
  assert.equal(confirmed.jury, 'single');
  assert.equal(confirmed.confirming, null);
  // Too few double-judged pairs (the second judge failing): the same confirmation runs again instead of failing it.
  const thin = generation(3, arms, [6, 0]);
  thin.rows = thin.rows.slice(0, 10);
  const again = screen(entries([single(1), single(2), thin]), arms, null, keys[0], [], 3);
  assert.equal(again.checked, 'short');
  assert.equal(again.confirming, keys[0]);
  assert.equal(again.jury, 'double');
  // The second judge disagrees (the arm is worse there): not promoted, not sent to confirmation again.
  const failed = screen(entries([single(1), single(2), generation(3, arms, [-2, 0])]), arms, null, keys[0], [], 3);
  assert.equal(failed.checked, 'failed');
  assert.equal(failed.promoted, null);
  assert.equal(failed.jury, 'single');
  assert.deepEqual(failed.unconfirmed, [keys[0]]);
  // With 150 pooled pairs and no promotion it leaves by the usual rule.
  assert.ok(failed.dropped.includes(keys[0]));
  const later = screen(entries([single(1), single(2), generation(3, arms, [-2, 0]), single(4, [6, 0])]), arms, null, null, failed.unconfirmed, 4);
  assert.equal(later.promoted, null);
  assert.equal(later.confirming, null);
  // Evidence judged entirely by both judges (generations before 12-15) promotes at once, as before.
  const old = screen(entries([generation(1), generation(2)]), FOCUS_ARMS, null, null, [], 2);
  assert.equal(old.promoted, keys[0]);
  assert.equal(old.confirming, null);
  assert.equal(old.jury, 'single');
});
