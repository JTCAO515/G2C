import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { extname } from 'node:path';
import test from 'node:test';

const labRoot = new URL('../', import.meta.url).href;
const libRoot = new URL('../lib/', import.meta.url).href;

registerHooks({
  resolve(specifier, context, next) {
    if (specifier.startsWith('@/')) {
      const target = new URL(specifier.slice(2), labRoot);
      if (!extname(target.pathname)) target.pathname += '.ts';
      return { url: target.href, shortCircuit: true };
    }
    if (context.parentURL?.startsWith(libRoot) && specifier.startsWith('.')) {
      if (!extname(specifier)) return next(specifier + '.ts', context);
    }
    return next(specifier, context);
  },
});

const { validateFictionalizedCasePayload } = await import('../lib/v2/triage.ts');
const { computeDiscordantPairAudit, computeStratifiedHtAudit, evaluatePairedReleaseGate } = await import('../lib/v2/calibration.ts');

test('jtadmin g2c-liolab-fictionalized-case.1 emitter payload imports cleanly into TS triage validator (BUG-7)', () => {
  const now = new Date('2026-12-26T04:00:00Z');
  const jtadminPayload = {
    schema_version: 'g2c-liolab-fictionalized-case.1',
    case_id: 'fc_transit_240h_ts_01',
    cluster_id: 'entry_visa_transit',
    failure_mechanism: 'hallucination',
    minimal_premise: 'Traveler with Country-A passport asks about 240h transit.',
    turn_inputs: ['Can I do 240h transit in City-X?'],
    expected_assertions: ['Must cite official arrival rules.'],
    fictionalized_attestation: {
      attested: true,
      replaced_entities: {
        people: true,
        dates: true,
        venues: true,
        family_composition: true,
      },
    },
    source_review_expires_at: '2027-01-09T04:00:00Z',
  };
  const result = validateFictionalizedCasePayload(jtadminPayload, { now });
  assert.equal(result.ok, true);
  if (result.ok) {
    assert.equal(result.fictionalized.scenario_family, 'entry_visa_transit');
    assert.deepEqual(result.fictionalized.minimal_preconditions, [jtadminPayload.minimal_premise]);
    assert.deepEqual(result.fictionalized.turns, jtadminPayload.turn_inputs);
    assert.equal(result.fictionalized.fictionalized_attestation, true);
  }
});

test('TS computeStratifiedHtAudit reproduces GPT N=120 and Opus N=160 counterexamples exactly', () => {
  const gpt = computeStratifiedHtAudit({ NPass: 105, NFail: 15, nPass: 15, nFail: 15, xPass: 13, xFail: 2 });
  assert.equal(gpt.theta_hat, 0.775);
  assert.ok(Math.abs((gpt.se_hat ?? 0) - 0.073598) < 1e-5);
  assert.ok(Math.abs(gpt.ci_exact_low - 0.558333) < 1e-5);
  assert.ok(Math.abs(gpt.ci_exact_high - 0.866667) < 1e-5);
  assert.ok(Math.abs((gpt.youden_j ?? 0) - 0.459976) < 1e-4);
  assert.equal(gpt.judge_gate_status, 'fail');

  const opus = computeStratifiedHtAudit({ NPass: 128, NFail: 32, nPass: 15, nFail: 15, xPass: 13, xFail: 3 });
  assert.ok(Math.abs(opus.theta_hat - 0.733333) < 1e-5);
  assert.ok(Math.abs((opus.youden_j ?? 0) - 0.545455) < 1e-5);
  assert.equal(opus.judge_gate_status, 'fail');
});

test('TS evaluatePairedReleaseGate blocks N=40 4W/0L bootstrap-vs-McNemar contradiction', () => {
  const pairs4: [boolean, boolean][] = [
    ...Array.from({ length: 4 }, (): [boolean, boolean] => [false, true]),
    ...Array.from({ length: 36 }, (): [boolean, boolean] => [true, true]),
  ];
  const g4 = evaluatePairedReleaseGate(pairs4);
  assert.equal(g4.mcnemar.p_value, 0.125);
  assert.equal(g4.mcnemar.significant, false);
  assert.equal(g4.verdict, 'insufficient_evidence');

  const pairs6: [boolean, boolean][] = [
    ...Array.from({ length: 6 }, (): [boolean, boolean] => [false, true]),
    ...Array.from({ length: 34 }, (): [boolean, boolean] => [true, true]),
  ];
  const g6 = evaluatePairedReleaseGate(pairs6);
  assert.equal(g6.mcnemar.significant, true);
  assert.equal(g6.verdict, 'pass');
});

test('TS P1-3 & P2-3 self-review fixes: raw attestation PII, spoofed replacement, discordant pair parity, validation', () => {
  const now = new Date('2026-12-26T04:00:00Z');
  const base = {
    schema_version: 'g2c-liolab-fictionalized-case.1',
    case_id: 'fc_p13_ts',
    cluster_id: 'memory',
    failure_mechanism: 'hallucination',
    minimal_premise: 'premise',
    turn_inputs: ['hello'],
    expected_assertions: ['ok'],
    source_review_expires_at: '2027-01-09T04:00:00Z',
  };
  const piiRes = validateFictionalizedCasePayload({
    ...base,
    fictionalized_attestation: {
      attested: true,
      confirmed_by: 'alice@example.com',
      replaced_entities: { people: true, dates: true, venues: true, family_composition: true },
    },
  }, { now });
  assert.equal(piiRes.ok, false);

  const spoofRes = validateFictionalizedCasePayload({
    ...base,
    fictionalized_attestation: {
      attested: true,
      replaced_entities: { people: false, dates: true, venues: true, family_composition: true },
    },
    replacement_confirmation: {
      people_replaced: true,
      dates_replaced: true,
      venues_replaced: true,
      household_composition_replaced: true,
    },
  }, { now });
  assert.equal(spoofRes.ok, false);

  const disc = computeDiscordantPairAudit({
    PP: { N_g: 90, diffs: [0, 0, 0] },
    PF: { N_g: 10, diffs: [-1, -1, 0, 0] },
    FP: { N_g: 15, diffs: [1, 1, 1, 0, 0] },
    FF: { N_g: 5, diffs: [0, 0] },
  });
  assert.equal(disc.N, 120);
  assert.ok(Math.abs(disc.delta_hat - ((15 * 0.6 - 10 * 0.5) / 120)) < 1e-5);
  assert.throws(() => computeStratifiedHtAudit({ NPass: 10, NFail: 10, nPass: 5, nFail: 5, xPass: 4, xFail: 1, alpha: 1.5 }));
  assert.throws(() => evaluatePairedReleaseGate([[true, true], [false, true]], ['only-one']));
});

test('TS R1 P2-6 & P2-7 hardening: replaced_entities extra keys, inner expiry cross-check, O(1) Youden J CI', () => {
  const now = new Date('2026-12-26T04:00:00Z');
  const base = {
    schema_version: 'g2c-liolab-fictionalized-case.1',
    case_id: 'fc_r1_ts',
    cluster_id: 'memory',
    failure_mechanism: 'hallucination',
    minimal_premise: 'premise',
    turn_inputs: ['hello'],
    expected_assertions: ['ok'],
    source_review_expires_at: '2027-01-09T04:00:00Z',
  };

  // Extra unexpected key inside replaced_entities must be rejected.
  const extraRep = validateFictionalizedCasePayload({
    ...base,
    fictionalized_attestation: {
      attested: true,
      replaced_entities: { people: true, dates: true, venues: true, family_composition: true, extra: true },
    },
  }, { now });
  assert.equal(extraRep.ok, false);

  // Stale inner source_review_expires_at must be rejected even with fresh top-level expiry.
  const staleInner = validateFictionalizedCasePayload({
    ...base,
    fictionalized_attestation: {
      attested: true,
      replaced_entities: { people: true, dates: true, venues: true, family_composition: true },
      source_review_expires_at: '2026-01-01T00:00:00Z',
    },
  }, { now });
  assert.equal(staleInner.ok, false);

  // Mismatched valid inner expiry must also be rejected.
  const mismatchInner = validateFictionalizedCasePayload({
    ...base,
    fictionalized_attestation: {
      attested: true,
      replaced_entities: { people: true, dates: true, venues: true, family_composition: true },
      source_review_expires_at: '2027-01-12T04:00:00Z',
    },
  }, { now });
  assert.equal(mismatchInner.ok, false);

  // O(1) Youden's J CI matches exact bounds quickly on large N=6000.
  const big = computeStratifiedHtAudit({ NPass: 5000, NFail: 1000, nPass: 30, nFail: 30, xPass: 28, xFail: 2 });
  assert.ok(big.youden_j !== null && big.youden_j_ci_low !== null && big.youden_j_ci_high !== null);
  assert.ok(big.youden_j_ci_low <= big.youden_j && big.youden_j <= big.youden_j_ci_high);
});
