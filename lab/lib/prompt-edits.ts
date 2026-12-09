// Replay prompt edits (#2627): the "on" arm of a G2C replay can replace sentences of the live flat prompt, so a
// proposed rewording is measured against the sentence it replaces, not appended next to it. Each `from` must occur
// exactly once in the prompt as it stands when that edit is applied; edits apply in order.
export type PromptEdit = { from: string; to: string };

export const MAX_PROMPT_EDITS = 8;
const MAX_EDIT_CHARS = 4000;

export function parsePromptEdits(value: unknown): PromptEdit[] | { error: string } {
  if (value === undefined || value === null) return [];
  if (!Array.isArray(value)) return { error: 'prompt_edits: a list of {from, to}' };
  if (value.length > MAX_PROMPT_EDITS) return { error: `prompt_edits: at most ${MAX_PROMPT_EDITS} edits` };
  const edits: PromptEdit[] = [];
  for (const [i, edit] of value.entries()) {
    const from = (edit as PromptEdit)?.from;
    const to = (edit as PromptEdit)?.to;
    if (typeof from !== 'string' || !from.trim() || from.length > MAX_EDIT_CHARS) {
      return { error: `prompt_edits[${i}].from: a non-empty string of at most ${MAX_EDIT_CHARS} characters` };
    }
    if (typeof to !== 'string' || to.length > MAX_EDIT_CHARS) {
      return { error: `prompt_edits[${i}].to: a string of at most ${MAX_EDIT_CHARS} characters` };
    }
    edits.push({ from, to });
  }
  return edits;
}

// "Exactly once" counts overlapping matches too: "aa" occurs twice in "aaa".
export function applyPromptEdits(prompt: string, edits: PromptEdit[]): string | { error: string } {
  let text = prompt;
  for (const [i, edit] of edits.entries()) {
    const at = text.indexOf(edit.from);
    if (at < 0 || text.indexOf(edit.from, at + 1) >= 0) return { error: `prompt_edits[${i}].from must occur exactly once in the prompt` };
    text = text.slice(0, at) + edit.to + text.slice(at + edit.from.length);
  }
  return text;
}
