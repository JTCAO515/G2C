"""Step 7: one reply from the draft, the fixed lead and the sources (#2662 adds cards and the output contracts)."""
from .data import Reply


def compose(text, *, lead='', draft_sources=(), cards=(), conservative=False):
    body = '\n\n'.join(part for part in (lead.strip(), text.strip()) if part)
    seen, sources = set(), []
    for source in (*(source for card in cards for source in card.sources), *draft_sources):
        if source.key not in seen:
            seen.add(source.key)
            sources.append(source)
    return Reply(body, tuple(sources), conservative=conservative)
