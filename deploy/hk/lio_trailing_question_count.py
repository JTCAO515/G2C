"""Read-only count of Lio answers that end with a question (#2627, CJ_LIO_NO_TRAILING_QUESTION).

The switch tells the answer model not to end with a question. This command says whether that shows in production by
comparing two windows of Beijing calendar days (cj_message_receipt.demo_question_day; receipts carry no finer creation
time). The answer text is matched inside PostgreSQL: only integers leave the database. It prints counts per window and
roster group, never answer text, traveler text, scope, subject, message or run id, dates or timestamps, and it writes
nothing. A group with fewer than FLOOR answers in a window prints only `"suppressed": true`, so a count never describes
one or two answers.

Run in the operator container with operator.env and common.env, like memory_sensitive_count:
    python -B -m deploy.hk.lio_trailing_question_count --before 2026-12-10 2026-12-16 --after 2026-12-18 2026-12-18

Per group: `answers`, completed runs whose shown text is not blank; `question_end`, those whose last non-blank
character is ? or ？ (the last non-blank line ends with a question mark, as in the offline comparison);
`short_question`, those of question_end shorter than SHORT characters (a turn that is little more than a question).
Groups are memory_sensitive_count.roster's: internal test accounts, Demo invitations, everyone else. Only receipts with
a demo_question_day are counted.
"""
import argparse
from datetime import date
import json

from deploy.hk.memory_sensitive_count import SEES_EVERY_SCOPE, roster

VERSION = 'G2C-lio-trailing-question-count.1'
FLOOR = 5
SHORT = 130
GROUPS = ('internal_test', 'demo_invitation', 'other')
# One row per group: (group, answers, question_end, short_question). The text exists only inside this statement.
QUERY = r"""
SELECT grp,
       count(*),
       count(*) FILTER (WHERE body ~ '[?？][[:space:]]*$'),
       count(*) FILTER (WHERE body ~ '[?？][[:space:]]*$' AND char_length(btrim(body, E' \t\r\n')) < %(short)s)
FROM (
    SELECT CASE WHEN m.scope = ANY(%(tests)s) THEN 'internal_test'
                WHEN m.scope = ANY(%(demo)s) THEN 'demo_invitation'
                ELSE 'other' END AS grp,
           string_agg(e.value, '' ORDER BY e.sequence) AS body
    FROM cj_message_receipt m
    JOIN cj_run_record r ON r.scope = m.scope AND r.run_id = m.run_id AND r.message_id = m.message_id
    JOIN cj_run_event e ON e.scope = r.scope AND e.run_id = r.run_id AND e.kind = 'text_delta'
    WHERE m.demo_question_day BETWEEN %(first)s AND %(last)s AND r.status = 'completed'
    GROUP BY m.scope, r.run_id
) answers
WHERE body ~ '[^[:space:]]'
GROUP BY grp
"""


def windows(before, after):
    """Two closed ranges of dates, the first entirely before the second."""
    first, last = (tuple(date.fromisoformat(value) for value in window) for window in (before, after))
    if not (first[0] <= first[1] < last[0] <= last[1]):
        raise ValueError('windows_must_be_ordered_and_not_overlap')
    return dict(before=first, after=last)


def shape(rows):
    """The printed object for one window, from the query's rows. Unknown groups or non-integers are refused."""
    found = {}
    for group, answers, question_end, short_question in rows:
        if group not in GROUPS or group in found or any(type(n) is not int for n in (answers, question_end, short_question)):
            raise RuntimeError('unexpected_count_row')
        found[group] = (dict(suppressed=True) if answers < FLOOR else
                        dict(answers=answers, question_end=question_end, short_question=short_question))
    return {group: found.get(group, dict(suppressed=True)) for group in GROUPS}


def read(db, groups, ranges):
    """One READ ONLY transaction on an autocommit connection; returns counts only."""
    tests, demo = groups
    with db.transaction():
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        db.execute("SET LOCAL statement_timeout='60s'")
        if db.execute(SEES_EVERY_SCOPE).fetchone() != (True,):
            raise RuntimeError('trailing_count_role_does_not_see_every_scope')
        result = {name: shape(db.execute(QUERY, dict(tests=sorted(tests), demo=sorted(demo), short=SHORT,
                                                     first=first, last=last)).fetchall())
                  for name, (first, last) in ranges.items()}
    return dict(version=VERSION, windows=result)


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -B -m deploy.hk.lio_trailing_question_count')
    for name in ('--before', '--after'):
        parser.add_argument(name, nargs=2, required=True, metavar=('FIRST_DAY', 'LAST_DAY'))
    args = parser.parse_args(argv)
    ranges = windows(args.before, args.after)
    from deploy.hk import checkpoint
    from deploy.hk.configuration import beta_subjects, load_secret_environment
    from deploy.hk.demo_login import SHORT_CODE_SUBJECTS
    try:
        load_secret_environment('migrate')
        subjects, demo = beta_subjects()
        with checkpoint.operator() as (db, _):
            value = read(db, roster(subjects, demo, SHORT_CODE_SUBJECTS), ranges)
    except Exception as error:
        # A driver message can quote a parameter or a row; only the exception's type is printed.
        print(json.dumps(dict(version=VERSION, error=type(error).__name__)))
        return 1
    print(json.dumps(value, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
