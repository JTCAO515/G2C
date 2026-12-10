"""F-8 (#2740): who re-checked a fact card (verified_by), from cj_fact/card_reviews.v1.json."""
from datetime import date
import json
from pathlib import Path
import re

import pytest

from cj_fact.card import render
from cj_fact.card_adapters import REVIEWS, all_cards, reviews
from cj_fact.policy import FactFailure

ROOT = Path(__file__).resolve().parents[3]
CARDS = {card.key: card for card in all_cards()}
ROWS = json.loads(REVIEWS.read_text(encoding='utf-8'))['reviews']


def test_every_row_points_at_a_record_that_names_the_line_and_the_entry():
    assert ROWS
    for row in ROWS:
        card = CARDS[row['key']]
        record = ROOT / row['record']
        text = record.read_text(encoding='utf-8')
        # The record is the check of that day, by that line, and lists this entry by its data id.
        assert record.name == row['verified_on'] + '.md', row['key']
        assert re.match(r'# ' + row['verified_on'] + r' .*（' + re.escape(row['by']) + r'[，）]', text.splitlines()[0]), row['key']
        assert '`' + card.source_id.split(':', 1)[1] + '`' in text, row['key']


def test_a_card_gets_its_reviewer_only_while_the_recorded_check_is_its_latest():
    for row in ROWS:
        card = CARDS[row['key']]
        if card.verified_on.isoformat() == row['verified_on']:
            assert card.verified_by == row['by'] + ' · ' + row['record']
        else:
            assert card.verified_by is None
    assert sum(card.verified_by is not None for card in CARDS.values()) == len(ROWS)


def test_a_later_unrecorded_check_drops_the_reviewer(tmp_path):
    row = dict(ROWS[0])
    stale = dict(row, verified_on='2026-11-01', record=row['record'].rsplit('/', 1)[0] + '/2026-11-01.md')
    path = tmp_path / 'reviews.json'
    path.write_text(json.dumps(dict(version='g2c-fact-card-reviews.1', reviews=[stale])), encoding='utf-8')
    card = {c.key: c for c in all_cards(review_path=path)}[row['key']]
    assert card.verified_by is None


@pytest.mark.parametrize('change', [
    dict(by='someone@example.com'),                       # a line name, never a person or an address
    dict(record='docs/review.md'),                        # records live under knowledge/
    dict(record='knowledge/visitor/reviews/2026-12-08.md'),   # named by the day of the check
    dict(extra='x'),
    dict(by=' '),
])
def test_malformed_rows_are_refused(tmp_path, change):
    path = tmp_path / 'reviews.json'
    path.write_text(json.dumps(dict(version='g2c-fact-card-reviews.1', reviews=[dict(ROWS[0], **change)])), encoding='utf-8')
    with pytest.raises(FactFailure):
        reviews(path)
    path.write_text(json.dumps(dict(version='g2c-fact-card-reviews.1', reviews=[ROWS[0], ROWS[0]])), encoding='utf-8')
    with pytest.raises(FactFailure):
        reviews(path)


def test_the_reviewer_is_never_shown_to_the_traveler():
    card = next(c for c in CARDS.values() if c.verified_by)
    for locale in ('zh', 'en'):
        rendered = render(card, locale, date(2026, 12, 10))
        assert 'knowledge/' not in json.dumps(rendered.__dict__, ensure_ascii=False, default=str)
        assert card.verified_by.split(' · ')[0] not in json.dumps(rendered.__dict__, ensure_ascii=False, default=str)
