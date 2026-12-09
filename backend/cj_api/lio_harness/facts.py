"""Fact cards for section ⑥, read by code from the reviewed data (F-2, #2734).

Which cards a message gets is still decided by rules: lio_fact_blocks.collect matches attraction booking, Guangzhou
business and nationwide travel cards by the words in the question (past-review ones are left out there), and
lio_entry_rules.entry_turn answers entry questions, with the list-does-not-cover, past-review and which-passport
answers. The text of a matched block now comes from the F-1 fact card (cj_fact.card) with the same source, so the
answer carries the card's conditions, unknown items, sources and check date; a card the model needs beyond these is
taken with the lookup_fact tool. Both rule sets are called whatever CJ_LIO_FACT_BLOCKS and CJ_LIO_ENTRY_RULES say:
the new chain has its own switch.

At most MAX_CARDS cards and MAX_CHARS characters go into one turn; the rest are dropped in order and their keys
recorded in the trace.
"""
import logging

from .data import FactCard, Source

_audit = logging.getLogger('cj_usage.audit')
MAX_CARDS = 4
MAX_CHARS = 4000


def _sources(rows):
    return tuple(Source(key, title, url) for key, title, url in rows)


def _fact_cards():
    """F-1 cards by their old source id, or {} when the catalogue cannot be read (the old block text is then used)."""
    from cj_fact.card_adapters import all_cards
    from cj_fact.policy import FactFailure
    try:
        return {card.source_id: card for card in all_cards()}
    except Exception as error:  # any failure falls back to the old block text, never fails the turn
        code = error.args[0] if isinstance(error, FactFailure) and error.args and isinstance(error.args[0], str) else type(error).__name__
        _audit.info('LIO_HARNESS_FACT_CARDS_UNAVAILABLE code=%s', code if code.isidentifier() else 'unknown')
        return {}


def _block_card(block, catalogue, locale, today):
    card = catalogue.get(f'{block.kind}:{block.key}')
    if card is None:
        return FactCard(block.key, block.kind, block.text, _sources(block.sources))
    from cj_fact.card import render
    from cj_fact.card_lookup import checked_title
    rendered = render(card, locale, today)
    checked = card.verified_on.isoformat()
    return FactCard(card.key, block.kind, rendered.text,
                    tuple(Source(key, checked_title(title, checked, locale), url) for key, title, url in rendered.citations))


def collect_cards_and_dropped(request, state, route):
    """(cards, dropped keys): the cards for this turn within the injection limits, and the keys left out."""
    locale = request.locale if request.locale == 'zh' else 'en'
    cards = []
    if route.intent.key == 'entry_policy':
        from cj_fact.policy import FactFailure
        from ..lio_entry_rules import entry_turn
        said = [turn.text for turn in state.history if turn.role == 'traveler']
        try:
            reply = entry_turn(request.text, said, locale, request.today)
        except FactFailure:
            _audit.info('LIO_HARNESS_FACTS_UNAVAILABLE code=entry_rules')
            reply = None
        if reply is not None:
            cards.append(FactCard('entry-rules', 'entry', reply.text, _sources(reply.citations)))
    from ..lio_fact_blocks import collect
    blocks = collect(request.text, locale, today=request.today)
    if blocks:
        catalogue = _fact_cards()
        cards += [_block_card(block, catalogue, locale, request.today) for block in blocks]
    kept, dropped, size = [], [], 0
    for card in cards:
        if len(kept) < MAX_CARDS and size + len(card.text) <= MAX_CHARS:
            kept.append(card)
            size += len(card.text)
        else:
            dropped.append(card.key)
    return tuple(kept), tuple(dropped)


def collect_cards(request, state, route):
    return collect_cards_and_dropped(request, state, route)[0]
