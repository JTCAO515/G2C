"""Step 7: one reply from the draft, the fixed lead and the sources (#2662 draws the cards and the output contracts)."""
from .data import Reply


def compose(text, *, lead='', draft_sources=(), cards=(), conservative=False, show=()):
    """`cards` are this turn's fact cards (their sources go with the reply); `show` are the ShowCards of the reply."""
    body = '\n\n'.join(part for part in (lead.strip(), text.strip()) if part)
    seen, sources = set(), []
    for source in (*(source for card in cards for source in card.sources), *draft_sources):
        if source.key not in seen:
            seen.add(source.key)
            sources.append(source)
    return Reply(body, tuple(sources), tuple(show), conservative=conservative)
