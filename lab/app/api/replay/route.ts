// One-off replays for G2C: run a question under the live prompt with and without a block G2C appends to the system
// prompt (e.g. the reviewed fact cards from lio_fact_blocks.prompt_text), each turn at the depth the product would
// use (#2445: targeted-max rule v3 turns at max under the 9728-token cap, the rest at low). Outside the rounds:
// no judges, no pairing, no harness seat. G2C computes the appended text per turn with its own code and sends it.
// The "on" arm may also replace sentences of the prompt (prompt_edits, #2627), so a rewording is measured in place.
import type { ModelMessage } from 'ai';
import { focusOnly } from '@/lib/focus-gate';
import { isSignedIn } from '@/lib/auth';
import { PRODUCTION_DEPTH, PRODUCTION_MODEL, TARGETED_MAX_TOKENS } from '@/lib/config';
import { json, newId, q } from '@/lib/db';
import { callModel, chinaDates } from '@/lib/models';
import { contestantSystem } from '@/lib/prompts';
import { applyPromptEdits, parsePromptEdits } from '@/lib/prompt-edits';
import { G2C_PROMPTS, isG2cPrompt } from '@/lib/g2c-prompts';
import { TARGETED_MAX_RULE, targetedMaxClasses } from '@/lib/targeted-max';
import snapshot from '@/data/repo-snapshot.json';

export const dynamic = 'force-dynamic';
export const maxDuration = 800;

type Item = { key: string; locale: 'zh' | 'en'; turns: string[]; inject: string[] };
// base: the Lab snapshot's flat prompt (default) or a whole G2C prompt from lib/g2c-prompts.ts, e.g. g2c-v2-800 for
// the text CJ_LIO_PROMPT_V2 turns on; both arms use it.
type Body = { experiment: string; item: Item; arm: 'on' | 'off'; rep: number; prompt_edits?: unknown; base?: string };

function valid(body: Body): string | null {
  if (!/^[a-z0-9-]{3,40}$/.test(body?.experiment ?? '')) return 'experiment: 3–40 lowercase letters, digits or -';
  const item = body.item;
  if (!item || !/^[a-z0-9-]{1,60}$/.test(item.key ?? '')) return 'item.key';
  if (item.locale !== 'zh' && item.locale !== 'en') return 'item.locale';
  if (!Array.isArray(item.turns) || !item.turns.length || item.turns.length > 6 || item.turns.some((t) => typeof t !== 'string' || !t.trim())) return 'item.turns';
  if (!Array.isArray(item.inject) || item.inject.length !== item.turns.length || item.inject.some((t) => typeof t !== 'string' || t.length > 8000)) return 'item.inject: one string per turn';
  if (body.arm !== 'on' && body.arm !== 'off') return 'arm';
  if (!Number.isInteger(body.rep) || body.rep < 1 || body.rep > 10) return 'rep';
  if (body.base !== undefined && body.base !== 'flat' && !isG2cPrompt(body.base)) return 'base: flat or a G2C prompt id';
  return null;
}

export async function POST(request: Request) {
  if (!(await isSignedIn())) return new Response('unauthorized', { status: 401 });
  if (await focusOnly()) return new Response('50 题专测中，暂停其他重放', { status: 409 });
  const body = (await request.json().catch(() => null)) as Body;
  const problem = valid(body);
  if (problem) return new Response(problem, { status: 400 });
  const { experiment, item, arm, rep } = body;
  const edits = parsePromptEdits(body.prompt_edits);
  if ('error' in edits) return new Response(edits.error, { status: 400 });
  const prompts = snapshot.prompts as Record<string, string>;
  const flat = body.base && body.base !== 'flat' ? G2C_PROMPTS[body.base][item.locale]
    : item.locale === 'zh' ? prompts.zh_flat : prompts.en_flat;
  // Checked on both arms, so a typo fails before either arm spends a call; applied only to the "on" arm.
  const edited = applyPromptEdits(flat, edits);
  if (typeof edited !== 'string') return new Response(edited.error, { status: 400 });
  const { today, tomorrow } = chinaDates();
  const base = contestantSystem(arm === 'on' ? edited : flat, today, tomorrow);
  const transcript: { role: 'user' | 'assistant'; content: string }[] = [];
  const calls: { ms: number; depth: string; targeted: boolean; classes: string[]; injected: boolean; cut: boolean; output_tokens: number; reasoning_tokens: number }[] = [];
  let error: string | null = null;
  try {
    for (let i = 0; i < item.turns.length; i++) {
      transcript.push({ role: 'user', content: item.turns[i] });
      const classes = targetedMaxClasses(item.turns[i], i, TARGETED_MAX_RULE);
      const targeted = classes.length > 0;
      // As in real_services.py: the reviewed-facts section is appended to the end of the system prompt as is.
      const extra = arm === 'on' ? item.inject[i] : '';
      const reply = await callModel({
        model: PRODUCTION_MODEL, thinking: true, depth: targeted ? 'high' : PRODUCTION_DEPTH, purpose: 'answer', maxOutputTokens: 2048,
        ...(targeted ? { maxTotalTokens: TARGETED_MAX_TOKENS } : {}),
        system: base + extra, messages: transcript as ModelMessage[],
        context: { id: item.key, locale: item.locale, scenario: 'practical', turns: item.turns, turnIndex: i, model: PRODUCTION_MODEL },
      });
      calls.push({ ms: reply.latencyMs, depth: targeted ? 'max' : 'low', targeted, classes, injected: !!extra,
        cut: reply.finishReason === 'length', output_tokens: reply.outputTokens, reasoning_tokens: reply.reasoningTokens });
      transcript.push({ role: 'assistant', content: reply.text });
    }
  } catch (e) {
    error = String((e as Error).message ?? e).slice(0, 500);
  }
  await q(
    `insert into replays (id, experiment, item_key, arm, rep, locale, turns, inject, base, prompt_edits, transcript, calls, error)
     values ($1,$2,$3,$4,$5,$6,$7::jsonb,$8::jsonb,$9,$10::jsonb,$11::jsonb,$12::jsonb,$13)
     on conflict (experiment, item_key, arm, rep) do update set transcript = excluded.transcript, calls = excluded.calls,
       error = excluded.error, inject = excluded.inject, base = excluded.base, prompt_edits = excluded.prompt_edits,
       created_at = now()`,
    [newId('rp'), experiment, item.key, arm, rep, item.locale, json(item.turns), json(item.inject), body.base ?? 'flat',
      json(arm === 'on' ? edits : []), json(transcript), json(calls), error]);
  return Response.json({ experiment, key: item.key, arm, rep, error, calls }, { headers: { 'cache-control': 'no-store' } });
}

export async function GET(request: Request) {
  if (!(await isSignedIn())) return new Response('unauthorized', { status: 401 });
  const experiment = new URL(request.url).searchParams.get('experiment');
  if (!experiment) return new Response('experiment is required', { status: 400 });
  const rows = await q(
    `select item_key, arm, rep, locale, turns, base, prompt_edits, transcript, calls, error, created_at from replays
     where experiment = $1 order by item_key, rep, arm`, [experiment]);
  return Response.json({ experiment, prompt_commit: snapshot.source_commit, rows }, { headers: { 'cache-control': 'no-store' } });
}
