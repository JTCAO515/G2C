import { roundMode } from '@/lib/models';
import { ROUND_SOURCES, type RoundSource } from '@/lib/config';
// Per-call timing for one harness report's arms (e.g. the targeted-max A/C groups), so G2C can count, under its own
// limits, how often a max turn was cut by the token cap, ran past a per-call time limit, or came back empty.
// Timings, flags and question ids only; no answer text leaves the Lab.
import { isSignedIn } from '@/lib/auth';
import { q } from '@/lib/db';

export const dynamic = 'force-dynamic';

type Call = { ms: number; depth: string | null; targeted: boolean; cut: boolean; injected?: boolean; triggered?: boolean;
  retry?: { reason: 'length' | 'empty'; ms: number } };
type FlatCall = Call & { question_id: string; answer_id: string; turn: number; empty: boolean };
type Row = {
  item_id: string; title: string; contestant_id: string; answer_id: string; question_id: string; locale: string;
  turns: number; turn_calls: Call[] | null; replies: (string | null)[] | null; error: string | null; created_at: string;
};

export async function GET(request: Request) {
  if (!(await isSignedIn())) return new Response('unauthorized', { status: 401 });
  const url = new URL(request.url);
  const report = url.searchParams.get('report');
  if (!report) return new Response('report is required', { status: 400 });
  const limits = (url.searchParams.get('limits') || '60,90,150').split(',').map(Number).filter((n) => n > 0);
  // Rounds from before run provenance (P1-07, 12-09) are 'unknown'; ?mode=unknown reads them on purpose (e.g. C3,
  // hr-86e452b6) and the response says which evidence it is. Default: this deployment's own mode.
  const asked = url.searchParams.get('mode');
  if (asked && !Object.hasOwn(ROUND_SOURCES, asked)) {
    return new Response("mode: real, fake or unknown (default: this deployment's mode)", { status: 400 });
  }
  const mode: RoundSource = (asked as RoundSource | null) || roundMode();
  const rows = await q<Row>(
    `select i.id as item_id, i.title, a.contestant_id, a.id as answer_id, r.question_id, qn.locale,
       jsonb_array_length(qn.turns) as turns, a.turn_calls, a.error, a.created_at,
       (select array_agg(m->>'content' order by n) from jsonb_array_elements(a.transcript) with ordinality t(m, n)
         where m->>'role' = 'assistant') as replies
     from harness_items i
     join contestants c on c.harness_item = i.id
     join answers a on a.contestant_id = c.id
     join rounds r on r.id = a.round_id
     join questions qn on qn.id = r.question_id
     where i.report_id = $1 and r.data_mode = $2
     order by i.idx, a.created_at`, [report, mode]);
  const arms = new Map<string, { item_id: string; title: string; answers: number; errors: string[]; calls: FlatCall[] }>();
  for (const row of rows) {
    const arm = arms.get(row.item_id) ?? { item_id: row.item_id, title: row.title, answers: 0, errors: [], calls: [] };
    arm.answers++;
    if (row.error) arm.errors.push(`${row.question_id}: ${row.error}`);
    (row.turn_calls ?? []).forEach((call, turn) => arm.calls.push({
      ...call, question_id: row.question_id, answer_id: row.answer_id, turn,
      empty: !(row.replies?.[turn] ?? '').trim(),
    }));
    arms.set(row.item_id, arm);
  }
  const share = (n: number, d: number) => (d ? Math.round((n / d) * 10000) / 100 : null);
  const summary = (calls: FlatCall[]) => {
    const count = (test: (c: FlatCall) => boolean) => calls.filter(test).length;
    const ms = calls.map((c) => c.ms);
    const retried = calls.filter((c) => c.retry);
    const retryMs = retried.map((c) => c.retry!.ms);
    return {
      calls: calls.length,
      cut: count((c) => c.cut), cut_pct: share(count((c) => c.cut), calls.length),
      empty: count((c) => c.empty), cut_empty: count((c) => c.cut && c.empty),
      over: Object.fromEntries(limits.map((s) => [`${s}s`, { n: count((c) => c.ms > s * 1000), pct: share(count((c) => c.ms > s * 1000), calls.length) }])),
      ms_p50: pct(ms, 0.5), ms_p95: pct(ms, 0.95), ms_max: ms.length ? Math.max(...ms) : null,
      // Turns the low retry answered; the ones it could not answer fail the whole question (errors, max_empty_failed).
      retried: retried.length, retried_length: count((c) => c.retry?.reason === 'length'),
      retried_empty: count((c) => c.retry?.reason === 'empty'),
      retry_ms_p50: pct(retryMs, 0.5), retry_ms_p95: pct(retryMs, 0.95), retry_ms_max: retryMs.length ? Math.max(...retryMs) : null,
    };
  };
  const body = {
    data_mode: mode,
    report, limits_s: limits,
    note: 'calls = 每条游客消息一轮回答；targeted = 该轮命中定向 max 规则并按产品口径限 max_tokens；cut = 达到上限被截断且没重答；empty = 该轮回答正文为空；ms = 整轮耗时（含 low 重答）。retried = max 回答为空后 low 重答成功的轮数（#2506 口径），retry_ms 为重答本身耗时。errors 为整题失败（例如 max 轮超过 90 秒，或重答后仍没答出，后者另计 max_empty_failed），这些题不产生 calls。',
    arms: [...arms.values()].map((arm) => ({
      item_id: arm.item_id, title: arm.title, answers: arm.answers, errors: arm.errors.length, error_samples: arm.errors.slice(0, 20),
      max_empty_failed: arm.errors.filter((e) => e.includes('命中轮 max 回答为空')).length,
      targeted: summary(arm.calls.filter((c) => c.targeted)),
      untargeted: summary(arm.calls.filter((c) => !c.targeted)),
      calls: url.searchParams.get('calls') === '1' ? arm.calls : undefined,
    })),
  };
  return Response.json(body, { headers: { 'cache-control': 'no-store' } });
}

function pct(values: number[], p: number): number | null {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.min(sorted.length - 1, Math.floor(p * sorted.length))];
}
