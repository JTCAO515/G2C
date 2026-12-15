"""#2740 (from #3008's review): a row of card_reviews.v1.json that names no card is ignored by `all_cards`, so a typo or a
renamed card would silently leave its card without a reviewer. Every row must name a real card and a record file that is
in the repository and dated as the row."""
from pathlib import Path

from cj_fact import card_adapters

ROOT = Path(__file__).resolve().parents[3]


def test_every_review_row_names_a_card_that_exists():
    keys = {card.key for card in card_adapters.all_cards()}
    rows = card_adapters.reviews()
    assert rows
    assert sorted(set(rows) - keys) == []


def test_every_record_file_exists_and_is_dated_as_its_row():
    import json
    for row in json.loads(card_adapters.REVIEWS.read_text(encoding='utf-8'))['reviews']:
        record = ROOT / row['record']
        assert record.is_file(), row['key']
        assert row['record'].endswith('/' + row['verified_on'] + '.md'), row['key']
