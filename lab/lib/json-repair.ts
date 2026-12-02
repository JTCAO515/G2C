// Repair the JSON mistakes models make in long replies, so one stray character does not throw away a whole draft or
// report. Pure, no dependencies. Handles:
// - a double quote inside a string that the model did not escape (常见于中文里引用原句：“请说"好的"”)
// - raw line breaks and tabs inside strings
// - trailing commas before } or ]
// - a reply cut off mid-way (closes the open string, drops a dangling key or comma, closes the brackets)
// It does not guess at anything else; if the result still does not parse, the caller reports the original error.

const CLOSERS = new Set([',', '}', ']', ':']);

function nextNonSpace(text: string, from: number): string {
  for (let i = from; i < text.length; i++) {
    if (!/\s/.test(text[i])) return text[i];
  }
  return '';
}

export function repairJson(text: string): string {
  const start = text.indexOf('{');
  const body = start >= 0 ? text.slice(start) : text;
  let out = '';
  const stack: string[] = [];
  let inString = false;
  let done = false;
  for (let i = 0; i < body.length && !done; i++) {
    const ch = body[i];
    if (inString) {
      if (ch === '\\') {
        out += ch + (body[i + 1] ?? '');
        i++;
      } else if (ch === '"') {
        // A quote ends the string only if what follows can follow a string; otherwise it is part of the text.
        const next = nextNonSpace(body, i + 1);
        if (CLOSERS.has(next) || next === '') {
          out += ch;
          inString = false;
        } else {
          out += '\\"';
        }
      } else if (ch === '\n') out += '\\n';
      else if (ch === '\r') out += '\\r';
      else if (ch === '\t') out += '\\t';
      else out += ch;
      continue;
    }
    if (ch === '"') {
      inString = true;
      out += ch;
    } else if (ch === '{' || ch === '[') {
      stack.push(ch === '{' ? '}' : ']');
      out += ch;
    } else if (ch === '}' || ch === ']') {
      out = out.replace(/,\s*$/, '');
      if (stack.length && stack[stack.length - 1] === ch) stack.pop();
      out += ch;
      if (!stack.length) done = true; // ignore whatever the model wrote after the object
    } else {
      out += ch;
    }
  }
  if (inString) out += '"';
  if (stack.length) {
    // Cut off: drop a dangling comma, or a key with no value, before closing.
    out = out.replace(/,\s*$/, '').replace(/,?\s*"(?:[^"\\]|\\.)*"\s*:\s*$/, '').replace(/,\s*$/, '');
    // Inside an object, a string right after { or , is a key whose colon never came.
    if (stack[stack.length - 1] === '}') out = out.replace(/([{,])\s*"(?:[^"\\]|\\.)*"\s*$/, (_m, p: string) => (p === '{' ? '{' : ''));
    while (stack.length) out += stack.pop();
  }
  return out;
}
