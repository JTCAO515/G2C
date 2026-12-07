import { test } from 'node:test';
import assert from 'node:assert/strict';
import { repairJson } from '../lib/json-repair.ts';

const parse = (text: string) => JSON.parse(repairJson(text));

test('valid JSON passes through unchanged', () => {
  const value = { summary: '好', items: [{ title: 'a', sources: ['A1', 'B2'] }], n: 1.5, ok: true, none: null };
  assert.deepEqual(parse(JSON.stringify(value)), value);
  assert.deepEqual(parse(JSON.stringify(value, null, 2)), value);
});

test('unescaped quotes inside a string are kept as text', () => {
  const text = '{"items": [{"title": "开头先说"好的"再回答", "risk": "低"}, {"title": "b"}]}';
  assert.deepEqual(parse(text), { items: [{ title: '开头先说"好的"再回答', risk: '低' }, { title: 'b' }] });
});

test('raw line breaks, trailing commas, fences and trailing prose', () => {
  const text = '好的，以下是结果：\n```json\n{"summary": "第一行\n第二行", "items": [{"title": "a",},],}\n```\n希望有帮助';
  assert.deepEqual(parse(text), { summary: '第一行\n第二行', items: [{ title: 'a' }] });
});

test('a reply cut off mid-way keeps what is complete', () => {
  assert.deepEqual(parse('{"summary": "s", "items": [{"title": "a", "sources": ["A1"]}, {"title": "b", "pro'), { summary: 's', items: [{ title: 'a', sources: ['A1'] }, { title: 'b' }] });
  assert.deepEqual(parse('{"summary": "s", "items": [{"title": "被截断的文'), { summary: 's', items: [{ title: '被截断的文' }] });
  assert.deepEqual(parse('{"summary": "s", "items": ['), { summary: 's', items: [] });
});

test('escaped quotes stay escaped', () => {
  assert.deepEqual(parse('{"a": "he said \\"hi\\"", "b": "c:\\\\d"}'), { a: 'he said "hi"', b: 'c:\\d' });
});
