"""Fact cards for section ⑥, read by code from the reviewed data the old chain already uses (#2658 widens it).

lio_fact_blocks.collect: attraction booking, Guangzhou business and nationwide travel cards (expired ones are left
out there). lio_entry_rules.entry_turn: the arrival rules, with the list-does-not-cover and past-review answers.
Both are called whatever CJ_LIO_FACT_BLOCKS and CJ_LIO_ENTRY_RULES say: the new chain has its own switch.
"""
import logging

from .data import FactCard, Source

_audit = logging.getLogger('cj_usage.audit')


def _sources(rows):
    return tuple(Source(key, title, url) for key, title, url in rows)


def collect_cards(request, state, route):
    cards = []
    if route.intent.key == 'entry_policy':
        from cj_fact.policy import FactFailure
        from ..lio_entry_rules import entry_turn
        said = [turn.text for turn in state.history if turn.role == 'traveler']
        try:
            reply = entry_turn(request.text, said, request.locale if request.locale == 'zh' else 'en', request.today)
        except FactFailure:
            _audit.info('LIO_HARNESS_FACTS_UNAVAILABLE code=entry_rules')
            reply = None
        if reply is not None:
            cards.append(FactCard('entry-rules', 'entry', reply.text, _sources(reply.citations)))
    from ..lio_fact_blocks import collect
    for block in collect(request.text, request.locale if request.locale == 'zh' else 'en', today=request.today):
        cards.append(FactCard(block.key, block.kind, block.text, _sources(block.sources)))
    return tuple(cards)
