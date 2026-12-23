// Shared dependency-free validation and anti-PII helpers for LioLab 2.0 modules.

const PII_RULES: [string, RegExp][] = [
  ['cn_mobile', /(?<!\d)1[3-9]\d{9}(?!\d)/],
  ['email', /\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/],
  ['cn_id_card', /(?<!\d)\d{17}[\dXx](?!\d)/],
];

export function isPlainObject(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}

/**
 * Strictly distinguish `undefined` (omitted) from any non-string value (including `null`, arrays, numbers, objects).
 */
export function parseOptionalString(
  obj: Record<string, unknown>,
  field: string,
): { ok: true; value: string | undefined } | { ok: false; error: string; status: 400 } {
  const raw = obj[field];
  if (raw === undefined) return { ok: true, value: undefined };
  if (typeof raw !== 'string') {
    return { ok: false, error: `${field} must be a string`, status: 400 };
  }
  return { ok: true, value: raw };
}

export function findPiiKinds(value: unknown): string[] {
  const raw = typeof value === 'string' ? value : JSON.stringify(value ?? '');
  // Normalize digit groups separated by spaces or hyphens/dashes (e.g., 138-0013-8000, 138 0013 8000).
  const normalizedDigits = raw.replace(/(\d)[\s\u00a0\-‐‑–—]+(?=\d)/g, '$1');
  const hits: string[] = [];
  for (const [kind, re] of PII_RULES) {
    if (re.test(raw) || (kind === 'cn_mobile' && re.test(normalizedDigits))) {
      hits.push(kind);
    }
  }
  return hits.sort();
}
