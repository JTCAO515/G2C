// Hand-written question batches shipped with the lab (data/question-batches); pasted JSON goes through the same check.
import b1 from '../data/question-batches/b1-format-2026-12-02.json';
import { SCENARIOS } from './config';
import { validateBatch as validate, type Batch } from './question-validate';

export type { Batch, ImportQuestion } from './question-validate';

export const BUILTIN_BATCHES: Batch[] = [b1 as unknown as Batch];

export function validateBatch(raw: unknown) {
  return validate(raw, SCENARIOS);
}
