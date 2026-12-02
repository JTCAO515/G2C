import { test } from 'node:test';
import assert from 'node:assert/strict';
import { arkEndpoints } from '../lib/providers.ts';

test('ARK_ENDPOINTS maps model names to endpoints', () => {
  assert.deepEqual(arkEndpoints(''), {});
  assert.deepEqual(arkEndpoints('doubao-seed-2-1-pro=ep-20261202-abc, doubao-seed-2-1-lite = ep-20261202-def'),
    { 'doubao-seed-2-1-pro': 'ep-20261202-abc', 'doubao-seed-2-1-lite': 'ep-20261202-def' });
  assert.deepEqual(arkEndpoints('doubao-seed-2-1-pro:ep-1;bad;=ep-2'), { 'doubao-seed-2-1-pro': 'ep-1' });
});
