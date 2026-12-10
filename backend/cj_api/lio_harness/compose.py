"""Step 7: one reply from the draft, the fixed lead and the sources (#2662 draws the cards and the output contracts)."""
from .cards import keep
from .data import Reply


def compose(text, *, lead='', draft_sources=(), cards=(), conservative=False, show=(), trace=None):
    """`cards` are this turn's fact cards (their sources go with the reply); `show` are the cards the reply carries
    (`Reply.cards`). Each is checked against the card catalogue (cards.py, #2836): one that fails is dropped on its own,
    the text stays, and the drop goes into `trace['show_dropped']` when a trace is given."""
    show, dropped = keep(show)
    if dropped and trace is not None:
        trace['show_dropped'] = [dict(kind=kind, codes=list(codes)) for kind, codes in dropped]
    body = '\n\n'.join(part for part in (lead.strip(), text.strip()) if part)
    seen, sources = set(), []
    for source in (*(source for card in cards for source in card.sources), *draft_sources):
        if source.key not in seen:
            seen.add(source.key)
            sources.append(source)
    return Reply(body, tuple(sources), tuple(show), conservative=conservative)
