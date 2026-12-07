// Questions from the thinking-depth trial with the paired low and max scores, for G2C to measure a targeted-max rule
// (which questions a rule hits, and what max gains on hit and missed ones). Questions and scores only, no answers.
import { isSignedIn } from '@/lib/auth';
import { LIVE_ID } from '@/lib/config';
import { q } from '@/lib/db';
import { FINISHED_PAIR, MATCHED_JURY, PAIRED_SCORES } from '@/lib/paired-evidence';

export const dynamic = 'force-dynamic';

type Row = { question_id: string; locale: string; scenario: string; turns: string[]; tc: number; bc: number; tl: number; bl: number };

export async function GET(request: Request) {
  if (!(await isSignedIn())) return new Response('unauthorized', { status: 401 });
  const url = new URL(request.url);
  const trial = url.searchParams.get('trial') || 'trial-live-high';
  const rows = await q<Row>(
    `select qn.id as question_id, qn.locale, qn.scenario, qn.turns, ${PAIRED_SCORES}, a.latency_ms as tl, b.latency_ms as bl
     from answers a
     join contestants c on c.id = a.contestant_id and c.id = $1
     join rounds r on r.id = a.round_id
     join questions qn on qn.id = r.question_id
     join answers b on b.round_id = r.id and b.contestant_id = $2
     ${MATCHED_JURY}
     where ${FINISHED_PAIR} and a.prompt_id = b.prompt_id`, [trial, LIVE_ID]);
  const byQuestion = new Map<string, { id: string; locale: string; scenario: string; turns: string[]; pairs: Row[] }>();
  for (const row of rows) {
    if (row.tc === null || row.bc === null) continue;
    const entry = byQuestion.get(row.question_id) ?? { id: row.question_id, locale: row.locale, scenario: row.scenario, turns: row.turns, pairs: [] };
    entry.pairs.push(row);
    byQuestion.set(row.question_id, entry);
  }
  const mean = (xs: number[]) => Math.round((xs.reduce((s, x) => s + Number(x), 0) / xs.length) * 10) / 10;
  const questions = [...byQuestion.values()].map((e) => ({
    id: e.id, locale: e.locale, scenario: e.scenario, multi_turn: e.turns.length > 1, turns: e.turns,
    pairs: e.pairs.length, low: mean(e.pairs.map((p) => p.bc)), max: mean(e.pairs.map((p) => p.tc)),
    low_latency_s: mean(e.pairs.map((p) => p.bl / 1000)), max_latency_s: mean(e.pairs.map((p) => p.tl / 1000)),
  }));
  const offset = Number(url.searchParams.get('offset') || 0), limit = Number(url.searchParams.get('limit') || 100000);
  const body = {
    trial, baseline: LIVE_ID, note: 'low = 现役（思考 low），max = 同一提示词思考 max；同一轮同裁判配对，同一题多次配对取均值。分数为 0–100 综合分。',
    total: questions.length, offset, questions: questions.slice(offset, offset + limit),
  };
  return Response.json(body, { headers: { 'cache-control': 'no-store' } });
}
