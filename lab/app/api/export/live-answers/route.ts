import { roundMode } from '@/lib/models';
import { ORIGINAL_WORDING } from '@/lib/question-evidence';
// Read-only export of the live contestant's answers to the Lab's own test questions, one latest answer per question,
// each turn as (traveler message, reply). For offline checks in G2C that run product code over Lab answers without a
// model call (e.g. which lio_safety fixed lines would be appended). Test questions only, no traveler data: the G2C
// eval cases the Lab seeded (source 'repo') and the Lab's own (source 'generated'), retired ones included; each item
// carries its source and status so a check can tell them apart.
import { isSignedIn } from '@/lib/auth';
import { LIVE_ID } from '@/lib/config';
import { q } from '@/lib/db';
import { pairTurns, type Message } from '@/lib/live-answers';

export const dynamic = 'force-dynamic';

const MAX_LIMIT = 3000;

type Row = { question_id: string; source: string; status: string; locale: string; scenario: string; answer_id: string;
  created_at: string; transcript: Message[] };

export async function GET(request: Request) {
  if (!(await isSignedIn())) return new Response('unauthorized', { status: 401 });
  const asked = Number(new URL(request.url).searchParams.get('limit') || '1500');
  const limit = Number.isInteger(asked) && asked > 0 ? Math.min(asked, MAX_LIMIT) : 1500;
  const mode = roundMode();
  const rows = await q<Row>(
    `select * from (
       select distinct on (r.question_id) r.question_id, qn.source, qn.status, qn.locale, qn.scenario, a.id as answer_id, a.created_at,
         a.transcript
       from answers a
       join rounds r on r.id = a.round_id
       join questions qn on qn.id = r.question_id
       where r.data_mode = $3 and ${ORIGINAL_WORDING} and a.contestant_id = $1 and a.error is null and a.final_text is not null
       order by r.question_id, a.created_at desc) latest
     order by created_at desc limit $2`, [LIVE_ID, limit, mode]);
  const items = rows.map((row) => ({
    question_id: row.question_id, source: row.source, status: row.status, locale: row.locale, scenario: row.scenario, answer_id: row.answer_id,
    created_at: row.created_at, turns: pairTurns(row.transcript) }));
  return Response.json({ data_mode: mode, contestant: LIVE_ID, count: items.length, items }, { headers: { 'cache-control': 'no-store' } });
}
