import assert from 'node:assert/strict';
import { test } from 'node:test';
import { failureUpperBound, pairedDiagnostics, pairedMeanInterval, spearman, type PairSample } from '../lib/score-statistics.ts';

test('Spearman handles reversed and tied ranks and rejects constant axes', () => {
  assert.equal(spearman([1, 1, 2, 3], [4, 4, 2, 1]), -1);
  assert.equal(spearman([1, 1, 1], [3, 2, 1]), null);
});

test('pair resampling uses independent questions while zero observed failures has a nonzero upper bound', () => {
  const values = Array.from({ length: 20 }, (_, i): PairSample => ({
    questionId: String(i), quality: 2, accuracy: i, task: 19-i, concrete: i,
    reading: 1, format: 1, followup: 1, wait: null, generation: null,
  }));
  const result = pairedDiagnostics([...values, { ...values[0], quality: 2 }]);
  assert.deepEqual(result.interval, { n: 20, mean: 2, low: 2, high: 2 });
  assert.deepEqual(result.overlap[0], { label: '准确性 / 任务完成', n: 20, rho: -1 });
  assert.equal(pairedMeanInterval(values.slice(0, 9).map((row) => row.quality!)), null);
  assert.ok(failureUpperBound(0, 20)! > 0.13 && failureUpperBound(0, 20)! < 0.14);
  assert.ok(failureUpperBound(0, 59)! < 0.05);
});
