import test from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { extname } from 'node:path';
import { FOCUS_ARMS, type Mark, type Observation, type Sample } from '../lib/focus-design.ts';

// The report module imports the model layer with Next-style extensionless paths; resolve them as the other tests do.
const source = new URL('../lib/', import.meta.url).href;
registerHooks({
  resolve(specifier, context, next) {
    if (context.parentURL?.startsWith(source) && specifier.startsWith('.')) {
      if (!extname(specifier)) return next(specifier + '.ts', context);
      if (specifier.endsWith('.json')) return { ...next(specifier, context), importAttributes: { type: 'json' } };
    }
    return next(specifier, context);
  },
});
const { digestInput, DIGEST_SYSTEM } = await import('../lib/focus-digest.ts');

const dims = { accuracy: 3, task: 3, concrete: 3, reading: 3, format: 3, followup: 3 };
const mark = (score: number): Mark => ({ score, accuracy: 3, red: false, injected: 1, latency: 1, dims });
const samples: Sample[] = Array.from({ length: 50 }, (_, index) => ({
  id: 'q' + index, scenario: 'practical', locale: 'en', turns: ['question ' + index], score: 50, round_id: 'r' + index,
  answer_id: 'a' + index, fingerprint: 'f', created_at: '2026-12-15', topic: '其他', band: '低分',
}));
function step(generation: number, arms = FOCUS_ARMS) {
  // Arm A gains most on q7 and loses most on q3; the other arms follow live.
  const rows: Observation[] = samples.map((sample, index) => ({
    question: sample.id, round: `g${generation}-${index}`,
    marks: [mark(60 + (index % 3)), mark(60 + (index % 3) + (index === 7 ? 30 : index === 3 ? -25 : 1)), mark(60 + (index % 3)), mark(60 + (index % 3))],
  }));
  const plan = { id: 'focus50-real-s2-' + generation, generation, series: 2, note: 'note ' + generation, champion: null,
    arms: arms.map((arm, index) => ({ ...arm, id: `v${generation}-${index}`, item: 'i' })), rounds: rows.map(row => row.round), samples } as never;
  return { generation, samples, arms, rows, plan };
}

test('the report input centres on what changed and the questions whose score moved most, with both replies', () => {
  const newArm = { title: 'New idea', text: 'Answer the decision first and keep it short.', reason: 'reading drops', keywords: [] };
  const history = [step(1), step(2, [FOCUS_ARMS[0], FOCUS_ARMS[1], newArm])];
  const replies = [{ round: 'g2-7', contestant: 'live', text: 'live reply seven' }, { round: 'g2-7', contestant: 'v2-0', text: 'arm reply seven' }];
  const reasons = [{ round: 'g2-3', contestant: 'v2-0', judge: 'j', reason: 'guessed a rule' }];
  const input = digestInput(history, 2, reasons, replies);
  assert.deepEqual(input.changes, { added: ['New idea'], removed: [FOCUS_ARMS[2].title], champion_before: '现役（无注入）',
    champion_now: '现役（无注入）', why: 'note 2' });
  assert.equal(input.previous_variants?.length, 3);
  const a = input.biggest_changes[0];
  assert.deepEqual(a.cases.map(item => item.difference), [30, -25]);
  assert.equal(a.cases[0].live_reply, 'live reply seven');
  assert.equal(a.cases[0].variant_reply, 'arm reply seven');
  assert.deepEqual(a.cases[1].judges_on_variant, ['guessed a rule']);
  assert.equal(input.next_generation, null);
  assert.match(DIGEST_SYSTEM, /分数变化最大的几道题/);
  assert.doesNotMatch(DIGEST_SYSTEM, /这一代在比什么/);
});
