import test from 'node:test';
import assert from 'node:assert/strict';
import { selectSamples, summarize, fallbackArms, scenarioResults, FOCUS_ARMS, sameConstraints, type Observation } from '../lib/focus-design.ts';

const candidates = Array.from({ length: 80 }, (_, index) => ({
  id: 'q' + index, score: index < 40 ? 40 + index / 2 : index < 70 ? 70 : 90,
  scenario: 'practical', locale: 'en', turns: [index % 2 ? 'train ' + index : 'hotel ' + index],
  round_id: 'r' + index, answer_id: 'a' + index, fingerprint: 'sample', created_at: '2026-12-13',
}));
const samples = selectSamples(candidates);
const marks = [70, 76, 75, 73].map(score => ({
  score, dims: { accuracy: 2, task: 3, reading: 4, format: 3, followup: 2, concrete: 2 },
  accuracy: 3, red: false, injected: 1, latency: 500,
}));
const rows: Observation[] = samples.map(sample => ({ question: sample.id, round: sample.round_id, marks: structuredClone(marks) }));

test('locks 35 weak, 10 frequent, 5 strong without duplicating or inventing cases', () => {
  assert.deepEqual(['低分','常用','高分'].map(band => samples.filter(item => item.band === band).length), [35,10,5]);
  assert.equal(new Set(samples.map(sample => sample.id)).size, 50);
  assert.ok(samples.some(sample => sample.score === 40));
  assert.ok(selectSamples(candidates.slice(0,70)).length < 50);
  assert.equal(selectSamples([candidates[0], { ...candidates[0], id: 'duplicate' }]).length, 1);
  assert.equal(sameConstraints(['I cannot pay cash for train 1'], ['I can pay cash for train 1']), false);
  assert.equal(sameConstraints(['我不能用现金'], ['我能用现金']), false);
  assert.equal(sameConstraints(['2 days'], ['3 days']), false);
  assert.equal(sameConstraints(['2 days'], ['Can I stay 2 days?']), true);
  assert.equal(sameConstraints(['2 days','follow up'], ['2 days']), false);
});

test('compare all four or none; preserve accuracy, high scores and red lines', () => {
  const results = summarize(samples, rows, FOCUS_ARMS);
  assert.equal(results.best, FOCUS_ARMS[0].title);
  assert.equal(results.results[0].gain, 6);
  const fresh = fallbackArms(samples, rows, FOCUS_ARMS, 2, new Set());
  assert.equal(fresh.length, 2);
  assert.ok(fresh.every(arm => !FOCUS_ARMS.some(old => old.text === arm.text)));
  // Accuracy, concrete and followup all sit at 2 of 4; accuracy is weighted up, so both its texts come first.
  assert.deepEqual(fresh.map(arm => arm.title), ['事实边界', '事实边界 · 二']);
  // Once tried, they are not offered again: the next largest loss (concrete) follows.
  assert.equal(fallbackArms(samples, rows, FOCUS_ARMS, 2, new Set(fresh.map(arm => arm.text)))[0].title, '现场可用');
  assert.notEqual(fallbackArms(samples, rows, FOCUS_ARMS, 1, new Set(fresh.map(arm => arm.text)))[0].text, fresh[0].text);
  assert.deepEqual(fallbackArms(samples, rows, FOCUS_ARMS, 0, new Set()), []);
  assert.ok(scenarioResults(samples, rows, FOCUS_ARMS).every(topic => topic.lead === FOCUS_ARMS[0].title));
  const worse = structuredClone(rows);
  worse[1].marks[1].red = true;
  worse[1].marks[2].accuracy = 2;
  for (const [index,sample] of samples.entries()) if (sample.band === '高分') worse[index].marks[3].score = 60;
  assert.equal(summarize(samples, worse, FOCUS_ARMS).best, null);
  worse[0].marks[2].score = null;
  const partial = summarize(samples, worse, FOCUS_ARMS);
  assert.equal(partial.pairs, 49);
  assert.equal(partial.best, null);
});

test('the stored pick sets the mix, swaps questions out and pins questions in, always 50 in total', async () => {
  const { normalizePick, DEFAULT_PICK } = await import('../lib/focus-design.ts');
  const mix = (picked: ReturnType<typeof selectSamples>) => ['低分', '常用', '高分'].map(band => picked.filter(item => item.band === band).length);
  assert.deepEqual(mix(selectSamples(candidates, { ...DEFAULT_PICK, low: 40, common: 10, high: 0 })), [40, 10, 0]);
  const swapped = selectSamples(candidates, { ...DEFAULT_PICK, exclude: ['q0'] });
  assert.equal(swapped.length, 50);
  assert.ok(!swapped.some(item => item.id === 'q0'));
  assert.ok(swapped.some(item => item.id === 'q35'));
  // q39 is low but would be cut at 35; pinning it keeps 35 low by dropping the weakest-priority automatic pick.
  const pinned = selectSamples(candidates, { ...DEFAULT_PICK, include: ['q39', 'q75'] });
  assert.equal(pinned.length, 50);
  assert.deepEqual(mix(pinned), [35, 10, 5]);
  assert.ok(pinned.some(item => item.id === 'q39') && pinned.some(item => item.id === 'q75'));
  // More pinned than a band holds: the band grows, others give up automatic picks, the total stays 50.
  const many = selectSamples(candidates, { ...DEFAULT_PICK, high: 5, include: candidates.slice(70).map(item => item.id) });
  assert.equal(many.length, 50);
  assert.equal(mix(many)[2], 10);
  assert.deepEqual(normalizePick({ low: 30, common: 30, high: 30, days: 5, include: ['a', 'bad id', 'b'], exclude: ['b'] }),
    { ...DEFAULT_PICK, include: ['a'], exclude: ['b'] });
  assert.deepEqual(normalizePick({ low: 50, common: 0, high: 0, days: 30 }), { ...DEFAULT_PICK, low: 50, common: 0, high: 0, days: 30 });
  assert.deepEqual(normalizePick('nonsense'), DEFAULT_PICK);
  const flood = Array.from({ length: 60 }, (_, index) => 'p' + index);
  assert.deepEqual(normalizePick({ include: flood }).include, flood.slice(10));
  assert.equal(selectSamples(candidates, { ...DEFAULT_PICK, include: candidates.slice(0, 60).map(item => item.id) }).length, 50);
});
