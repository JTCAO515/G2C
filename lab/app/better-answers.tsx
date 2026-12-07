import { q } from '@/lib/db';
import { AppReply } from './app-reply';
import { setReference } from './actions';

/** The improved answers the judges wrote for one round. JT edits one and saves it as the question's reference
 * answer; from then on the judges score against it and stop writing new ones for that question. */
export async function BetterAnswers({ roundId, questionId, reference, back }: {
  roundId: string; questionId: string; reference: string | null; back: string;
}) {
  const rows = await q<{ judge_model: string; better_answer: string; better_note: string | null }>(
    `select judge_model, better_answer, better_note from judgments
     where round_id = $1 and better_answer is not null order by judge_model`, [roundId]);
  return (
    <section id="better" className="grid" style={{ gap: 12 }}>
      <h2 style={{ margin: 0 }}>裁判改写与标准答案</h2>
      {reference ? (
        <form action={setReference} className="card grid" style={{ gap: 8 }}>
          <input type="hidden" name="id" value={questionId} />
          <input type="hidden" name="back" value={back} />
          <div className="small"><span className="tag good">已确认</span> 评委按这份打分，不再为这道题写新的优化答案。可以直接改，清空保存就撤销。</div>
          <textarea name="reference" defaultValue={reference} style={{ minHeight: 220 }} />
          <div><button type="submit">保存修改</button></div>
        </form>
      ) : rows.length === 0 ? (
        <p className="small muted">这一轮评委没有写优化答案（旧轮次，或评委出错）。也可以在题目页直接写标准答案。</p>
      ) : (
        <>
          <p className="small muted">以下是裁判独立写的草稿。上面的分数属于 DeepSeek 原答。确认事实和适用条件后，可以编辑并存为标准答案。</p>
          <div className="answers">
            {rows.map((row) => (
              <form action={setReference} className="answer grid" style={{ gap: 8 }} key={row.judge_model}>
                <input type="hidden" name="id" value={questionId} />
                <input type="hidden" name="back" value={back} />
                <div className="head"><span>{row.judge_model} 的优化答案</span></div>
                {row.better_note && <div className="small muted">改写说明：{row.better_note}</div>}
                <AppReply text={row.better_answer} />
                <details className="small">
                  <summary>编辑后保存</summary>
                  <textarea name="reference" defaultValue={row.better_answer} style={{ minHeight: 260, marginTop: 6 }} />
                  <div style={{ marginTop: 6 }}><button className="primary" type="submit">存为标准答案</button></div>
                </details>
              </form>
            ))}
          </div>
        </>
      )}
    </section>
  );
}
