"""Fact cards for section ⑥, read by code from the reviewed data (F-2, #2734).

Which cards a message gets is still decided by rules: lio_fact_blocks.collect matches attraction booking, Guangzhou
business and nationwide travel cards by the words in the question (past-review ones are left out there), and
lio_entry_rules.entry_turn answers entry questions, with the list-does-not-cover, past-review and which-passport
answers. The text of a matched block now comes from the F-1 fact card (cj_fact.card) with the same source, so the
answer carries the card's conditions, unknown items, sources and check date; a card the model needs beyond these is
taken with the lookup_fact tool. Both rule sets are called whatever CJ_LIO_FACT_BLOCKS and CJ_LIO_ENTRY_RULES say:
the new chain has its own switch.

An intent row may also name F-1 cards by key (`cards`, #2740): those come first, whatever the words.

At most MAX_CARDS cards and MAX_CHARS characters go into one turn; the rest are dropped in order and their keys
recorded in the trace.
"""
import logging

from .data import FactCard, Source
from .policy_source import NON_ENTRY_POLICY_DOMAINS, entry_fact, missing_source_fields, policy_fact

_audit = logging.getLogger('cj_usage.audit')
MAX_CARDS = 4
MAX_CHARS = 4000
# [Harness-KB-1] Section ⑥ Domain KB pre-injection budgets (coordinated with F-1 cards under SECTION6_TOTAL_BUDGET).
DOMAIN_KB_MAX_BLOCKS = 3
DOMAIN_KB_MAX_CHARS = 1800
SECTION6_TOTAL_BUDGET = MAX_CHARS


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


def _rendered(card, kind, locale, today):
    """An F-1 card as this turn's FactCard: past its hard deadline render() gives only the official channel."""
    from cj_fact.card import render
    from cj_fact.card_lookup import checked_title
    rendered = render(card, locale, today)
    checked = card.verified_on.isoformat()
    sources = tuple(Source(key, checked_title(title, checked, locale), url) for key, title, url in rendered.citations)
    if card.domain in NON_ENTRY_POLICY_DOMAINS:
        return policy_fact(card, kind, rendered.text, sources, locale, today)
    return FactCard(card.key, kind, rendered.text, sources)


def policy_source_field_gaps(cards=None, *, locale='en', today=None):
    """Deterministic inventory of non-entry policy fact cards missing any source-card field (4 source fields or title)."""
    if today is None:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        today = datetime.now(ZoneInfo('Asia/Shanghai')).date()
    rows = _fact_cards().values() if cards is None else cards
    gaps = []
    for card in sorted(rows, key=lambda item: item.key):
        if card.domain not in NON_ENTRY_POLICY_DOMAINS:
            continue
        missing = missing_source_fields(card, locale, today)
        if not missing:
            continue
        gaps.append({
            'key': card.key,
            'source_id': card.source_id,
            'domain': card.domain,
            'missing_fields': missing,
            'verified_on': card.verified_on.isoformat(),
            'review_on': card.review_on.isoformat(),
            'url': card.sources[0].url if card.sources else None,
        })
    return tuple(gaps)


def _block_card(block, catalogue, locale, today):
    card = catalogue.get(f'{block.kind}:{block.key}')
    if card is None:
        return FactCard(block.key, block.kind, block.text, _sources(block.sources))
    return _rendered(card, block.kind, locale, today)


def _intent_cards(route, catalogue, locale, today):
    """The cards an intent row names (`cards`, F-1 keys; M adds the field, #2740), in the row's order. A key that is
    not in the catalogue is left out with an audit line and no text; the turn goes on."""
    keys = getattr(route.intent, 'cards', ()) or ()
    if not keys:
        return []
    by_key = {card.key: card for card in catalogue.values()}
    cards = []
    for key in keys:
        card = by_key.get(key)
        if card is None:
            _audit.info('LIO_HARNESS_INTENT_CARD_MISSING code=%s', 'catalogue_unavailable' if not by_key else 'unknown_key')
            continue
        try:
            cards.append(_rendered(card, card.domain, locale, today))
        except Exception as error:  # a card that cannot be rendered is left out; the turn goes on
            _audit.info('LIO_HARNESS_INTENT_CARD_MISSING code=%s', type(error).__name__)
    return cards


def _domain(block, catalogue):
    """The F-1 domain of a keyword-matched block, or None when the catalogue could not be read."""
    card = catalogue.get(f'{block.kind}:{block.key}')
    return None if card is None else card.domain


def _fact_locale(request):
    """Fact cards stay authoritative in zh/en; new or unknown locales fall back safely to 'en'."""
    from ..i18n_locales import i18n_7lang_enabled, normalize_locale
    if not i18n_7lang_enabled():
        return request.locale if request.locale == 'zh' else 'en'
    return 'zh' if normalize_locale(request.locale) == 'zh' else 'en'


def collect_cards_and_dropped(request, state, route, *, without_domains=()):
    """(cards, dropped keys): the cards for this turn within the injection limits, and the keys left out.

    `without_domains` (F-1 domains such as 'entry'; #2740, S: an overstay turn carries no visa-free or entry-policy card
    matched by its words) leaves out keyword-matched cards of those domains before the limits, so they take no room
    and are not "dropped". When a block's domain cannot be told (the catalogue could not be read) it is left out too.
    Cards an intent row names, and the entry-rules card of the entry_policy row, are never left out."""
    locale = _fact_locale(request)
    catalogue = None
    # Cards the intent row names come first, so the per-turn limit never drops them.
    if getattr(route.intent, 'cards', ()):
        catalogue = _fact_cards()
    cards = _intent_cards(route, catalogue or {}, locale, request.today)
    if route.intent.key == 'entry_policy':
        from cj_fact.policy import FactFailure
        from cj_fact.arrival import load_rules
        from ..lio_entry_rules import entry_turn
        said = [turn.text for turn in state.history if turn.role == 'traveler']
        try:
            rules = load_rules()
            reply = entry_turn(request.text, said, locale, request.today, rules)
        except FactFailure:
            _audit.info('LIO_HARNESS_FACTS_UNAVAILABLE code=entry_rules')
            reply = None
        if reply is not None:
            cards.append(entry_fact(reply.text, _sources(reply.citations), rules, locale, request.today))
    from ..lio_fact_blocks import collect
    blocks = collect(request.text, locale, today=request.today)
    if blocks:
        catalogue = _fact_cards() if catalogue is None else catalogue
        if without_domains:
            kept_blocks = [block for block in blocks if _domain(block, catalogue) not in (*without_domains, None)]
            if len(kept_blocks) != len(blocks):
                unknown = sum(1 for block in blocks if _domain(block, catalogue) is None)
                _audit.info('LIO_HARNESS_CARDS_LEFT_OUT domains=%s count=%d unknown=%d',
                            ','.join(sorted(without_domains)), len(blocks) - len(kept_blocks), unknown)
            blocks = kept_blocks
        named = {card.key for card in cards}
        cards += [card for card in (_block_card(block, catalogue, locale, request.today) for block in blocks)
                  if card.key not in named]
    kept, dropped, size = [], [], 0
    for card in cards:
        if len(kept) < MAX_CARDS and size + len(card.text) <= MAX_CHARS:
            kept.append(card)
            size += len(card.text)
        else:
            dropped.append(card.key)
    return tuple(kept), tuple(dropped)


def collect_cards(request, state, route, *, without_domains=()):
    return collect_cards_and_dropped(request, state, route, without_domains=without_domains)[0]


def _f1_card_metadata(cards, *, today=None):
    """Build lightweight `{card.key: {source_id, verified_on, dual_verified, is_expired}}` for F-1 vs Domain KB dedupe."""
    if not cards:
        return {}
    catalogue = _fact_cards()
    by_key = {card.key: card for card in catalogue.values()}
    dual_verified_rules = set()
    try:
        from ..kb_harness_bridge import get_booking_rules
        for rule in get_booking_rules().get('rules') or ():
            if rule.get('dual_verified'):
                dual_verified_rules.add(str(rule['id']))
    except Exception:
        pass
    meta = {}
    for card in cards:
        f1 = by_key.get(card.key)
        if f1 is None:
            continue
        source_id = str(getattr(f1, 'source_id', '') or '')
        rule_id = source_id.split(':', 1)[1] if source_id.startswith('attraction:') else ''
        review_on = getattr(f1, 'review_on', None)
        is_expired = bool(today is not None and review_on is not None and today >= review_on)
        meta[card.key] = {
            'source_id': source_id,
            'verified_on': f1.verified_on.isoformat() if getattr(f1, 'verified_on', None) is not None else '',
            'dual_verified': rule_id in dual_verified_rules,
            'is_expired': is_expired,
        }
    return meta


def collect_domain_grounding(request, state, route, cards, *, without_domains=(), env=None):
    """Collect cache-friendly Section ⑥ Domain KB pre-injection gated by `CJ_LIO_DOMAIN_KB_ENABLED=on`.

    Returns `(final_cards, TurnGroundingResult | None)`:
      - When switch is `off` (default), returns `(cards, None)` immediately with zero KB reads and
        zero behavior change.
      - When switch is `on`, coordinates total Section ⑥ budget with F-1 cards (`<= 3` blocks,
        `<= 1,800` chars, combined `<= SECTION6_TOTAL_BUDGET`), applies turn-local geo scoping,
        intent/low-info gating, BM25F confidence threshold, and F-1 deduplication preferring
        `dual_verified: true` or newer `checked_on` (never dropping intent-named cards or `entry-rules`).
    """
    from ..domain_kb_grounding import is_domain_kb_grounding_enabled
    if not is_domain_kb_grounding_enabled(env):
        return cards, None

    from ..kb_harness_bridge import build_turn_grounding, extract_preference_signals

    f1_chars = sum(len(card.text) for card in cards)
    remaining_budget = max(0, SECTION6_TOTAL_BUDGET - f1_chars)
    effective_kb_chars = min(DOMAIN_KB_MAX_CHARS, remaining_budget)
    intent_named_keys = frozenset(getattr(route.intent, 'cards', ()) or ())
    f1_meta = _f1_card_metadata(cards, today=getattr(request, 'today', None))
    pref_signals = extract_preference_signals(state)

    grounding = build_turn_grounding(
        request.text,
        locale=request.locale,
        as_of=request.today,
        intent_channel=route.intent.channel,
        intent_key=route.intent.key,
        attached_entity=getattr(request, 'attached_entity', None),
        state_city=getattr(state, 'city', None),
        existing_f1_cards=cards,
        existing_f1_meta=f1_meta,
        intent_named_card_keys=intent_named_keys,
        without_domains=without_domains,
        max_entries=DOMAIN_KB_MAX_BLOCKS,
        max_chars=effective_kb_chars,
        preference_signals=pref_signals,
        enforce_switch=False,
        env=env,
    )
    if grounding.superseded_f1_keys:
        superseded = set(grounding.superseded_f1_keys)
        final_cards = tuple(card for card in cards if card.key not in superseded)
    else:
        final_cards = cards
    return final_cards, grounding
