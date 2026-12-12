"""The review list of the unified fact cards (F-8, #2740): which cards are due, past their hard deadline, or about to be.

Reads every card cj_fact.card_adapters.all_cards() builds from the five data shapes (arrival rules, attraction booking,
travel_national, business_guangzhou, visitor entries) and sorts them by the two expiry levels of F-1 (cj_fact.card):

- expired     today >= hard_deadline: no conclusion is given any more; re-check the source first.
- review_due  review_on <= today < hard_deadline: still answered, with "may have changed"; only medium and low risk
              cards have such days (card_keys.GRACE_DAYS), a high risk card goes from current to expired.
- upcoming    current, but review_on falls within the window (default 14 days).

It also lists the cards whose data names no reviewer (verified_by), which #2740 asks every card to have.

A list to work from, not a gate: it exits 0 whatever the dates are, and 1 only when the cards cannot be built (then the
list would be blind). scripts/fact_expiry.py keeps the CI annotations of the old data files (#1757); this one adds no
annotations, so an entry both read is not flagged twice.

Usage: python3 -B scripts/fact_cards_due.py [--as-of YYYY-MM-DD] [--window 14] [--json]
"""
import argparse
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
import json
import sys
from zoneinfo import ZoneInfo

WINDOW_DAYS = 14
ORDER = ('expired', 'review_due', 'upcoming')


@dataclass(frozen=True)
class Row:
    key: str
    source_id: str
    risk: str
    state: str          # one of ORDER
    verified_on: str
    verified_by: str | None
    review_on: str
    hard_deadline: str


def due(cards, today, window=WINDOW_DAYS):
    """The cards to look at on `today`, most urgent first: expired, then review_due, then upcoming; within each by
    review day and key. Cards that are current and not due within `window` days are left out."""
    from cj_fact import card as fact_card
    rows = []
    for card in cards:
        state = fact_card.state(card, today)
        if state == fact_card.CURRENT:
            if card.review_on > today + timedelta(days=window):
                continue
            state = 'upcoming'
        rows.append(Row(card.key, card.source_id, card.risk, state, card.verified_on.isoformat(), card.verified_by,
                        card.review_on.isoformat(), card.hard_deadline.isoformat()))
    return sorted(rows, key=lambda row: (ORDER.index(row.state), row.review_on, row.key))


def unreviewed(cards):
    """Keys of the cards whose data names no reviewer."""
    return sorted(card.key for card in cards if not card.verified_by)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--as-of', type=date.fromisoformat, default=None, help='the day to check, YYYY-MM-DD (Beijing)')
    parser.add_argument('--window', type=int, default=WINDOW_DAYS)
    parser.add_argument('--json', action='store_true')
    options = parser.parse_args(argv)
    today = options.as_of or datetime.now(ZoneInfo('Asia/Shanghai')).date()
    try:
        from cj_fact.card_adapters import all_cards
        cards = all_cards()
    except Exception as error:  # the list is blind without the cards
        print(f'fact cards could not be built: {type(error).__name__}: {error}', file=sys.stderr)
        return 1
    rows, missing = due(cards, today, options.window), unreviewed(cards)
    if options.json:
        print(json.dumps(dict(as_of=today.isoformat(), window=options.window, cards=len(cards),
                              due=[asdict(row) for row in rows], no_reviewer=missing), ensure_ascii=False, indent=2))
        return 0
    counts = {state: sum(row.state == state for row in rows) for state in ORDER}
    print(f'fact cards on {today}: {len(cards)} cards; expired {counts["expired"]}, review_due {counts["review_due"]}, '
          f'due within {options.window} days {counts["upcoming"]}; no reviewer named {len(missing)}')
    for row in rows:
        print(f'  {row.state:<10} {row.risk:<6} review_on {row.review_on}  hard {row.hard_deadline}  '
              f'checked {row.verified_on} by {row.verified_by or "-"}  {row.key}  ({row.source_id})')
    return 0


if __name__ == '__main__':
    sys.exit(main())
