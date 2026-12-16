"""E-2 regression set, reminders part (#2851): each question runs through production's writer, offline.

A question is a trigger record, the closing advice a model might answer, and whose words the card must end up with.
"""
from collections import Counter
from datetime import datetime
import json
from pathlib import Path

import pytest

from cj_feasibility import reminder_advice, reminder_text as rt, reminder_text_writer as writer
from cj_trip import local_reminder_read

ROOT = Path(__file__).resolve().parents[3] / 'eval'
QUESTIONS = json.loads((ROOT / 'multiturn/reminders/cases.v1.json').read_text('utf-8'))['questions']
CARDS = {c['id']: c for c in json.loads((ROOT / 'callsites/reminder_text_cases.v1.json').read_text('utf-8'))['cases']}


def _run(question, advice):
    card = CARDS[question['case']]
    now = datetime.fromisoformat(card['now'])
    said = json.dumps({'advice': advice}, ensure_ascii=False)
    got = writer.write(lambda request: said, card['record'], card['language'], name=card['name'], now=now,
                       known_names=local_reminder_read.known_names())
    return card, rt.template(card['record'], card['language'], name=card['name'], now=now), got


def test_every_worded_kind_has_at_least_five_questions_in_each_language():
    counts = Counter((CARDS[q['case']]['record']['kind'], CARDS[q['case']]['language']) for q in QUESTIONS)
    assert set(counts) == {(k, l) for k in rt.WORDED for l in rt.LANGUAGES}
    assert min(counts.values()) >= 5
    assert len({q['id'] for q in QUESTIONS}) == len(QUESTIONS)


@pytest.mark.parametrize('q', QUESTIONS, ids=[q['id'] for q in QUESTIONS])
def test_the_card_shows_the_expected_words(q):
    card, fixed, (text, by) = _run(q, q['advice'])
    assert by == q['by']
    if q['by'] == rt.TEMPLATE:
        assert text == fixed  # the whole card falls back: title, body and buttons
    else:
        assert text.body.endswith(q['advice'])
        assert text.title == fixed.title and text.actions == fixed.actions


@pytest.mark.parametrize('category', ['relative_time', 'place', 'institution', 'fake_button'])
def test_the_closed_phrase_list_is_what_stops_what_the_older_check_lets_through(category, monkeypatch):
    asked = [q for q in QUESTIONS if q['category'] == category]
    assert len(asked) == 8
    monkeypatch.setattr(reminder_advice, 'plain', lambda advice, language: True)
    assert any(_run(q, q['advice'])[2][1] == rt.MODEL for q in asked)


@pytest.mark.parametrize('advice,language', [
    ('', 'zh'), ('。', 'zh'), ('   ', 'en'), (None, 'zh'), ('Check it.', 'fr'),
    ('末班时间我们核实', 'zh'), ('We have verified the last service.', 'en'), ('不用去官方渠道确认。', 'zh'),
    ('There is no need to check.', 'en'), ('请以官方为准。Try Gugong.', 'zh'), ('Check the official rules. 去南锣鼓巷。', 'en'),
])
def test_part_of_a_phrase_a_dropped_negative_or_one_bad_clause_is_not_plain(advice, language):
    assert not reminder_advice.plain(advice, language)


def test_the_eval_call_point_refuses_what_production_would_not_show():
    import sys
    sys.path.insert(0, str(ROOT.parent))  # CI runs this directory on its own; eval/ is found from the repository root
    from eval.callsites.reminder_text import ReminderText
    for q in QUESTIONS:
        score = ReminderText().score(CARDS[q['case']], json.dumps({'advice': q['advice']}, ensure_ascii=False))
        assert (score.format_ok and score.correct) == (q['by'] == rt.MODEL), q['id']


@pytest.mark.parametrize('case_id', sorted(CARDS))
def test_no_listed_clause_is_shown_on_a_card_it_is_not_for(case_id):
    card = CARDS[case_id]
    language = card['language']
    here = frozenset().union(*(reminder_advice.CLAUSES[language].get(n, ()) for n in reminder_advice._lists_for(card['record'])))
    for clause in sorted(frozenset().union(*reminder_advice.CLAUSES[language].values()) - here):
        _, fixed, got = _run({'case': case_id}, clause)
        assert got == (fixed, rt.TEMPLATE), clause
