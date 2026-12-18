"""lookup_fact (F-2, #2734): one reviewed fact card by topic, for the new chain's tool loop.

Local code over cj_fact.card_adapters: no network, no metering. The model names a topic from a closed list (and a
passport, city or place where the topic needs one); the answer is the card as text with its state, sources and check
date. Entry rules are taken one policy type at a time (visa-free, transit, arrival card) so the model never adds up
countries or stay lengths itself. A passport the list does not cover, and a card past its hard deadline, give no
conclusion: only the embassy or consulate and the 12367 hotline, or the official channel.

An error the model can act on (an unknown topic, a missing passport) comes back as ok=False with what to send
instead, including the list of topics.
"""
from dataclasses import dataclass
from datetime import date
import functools
import json

from . import card_adapters
from .attraction import normalized
from .card import render
from .policy import FactFailure
from .visitor import ALIASES as VISITOR_CITY_ALIASES

NAME = 'lookup_fact'
MAX_CARDS = 3  # cards in one tool result

# Topics the model may ask for. Entry rules are split by policy type; the rest select by city.
ENTRY_TOPICS = {'entry.visa_free': 'visa_free', 'entry.transit': 'transit'}
NEEDS_PASSPORT = frozenset(('entry.country',))
NEEDS_PLACE = frozenset(('attraction.booking',))
NEEDS_CITY = NEEDS_PLACE  # a place name alone can be a homonym in another city (#2453)

# Common names the rules file does not spell out; mapped to ISO codes, checked against the list as usual.
_PASSPORT_ALIASES = {
    'uk': 'gb', 'britain': 'gb', 'great britain': 'gb', 'england': 'gb', 'united kingdom of great britain and northern ireland': 'gb',
    'british': 'gb', '英国': 'gb', 'usa': 'us', 'america': 'us', 'united states of america': 'us', 'american': 'us',
    '美国': 'us', 'korea': 'kr', 'south korea': 'kr', 'republic of korea': 'kr', '韩国': 'kr', 'czechia': 'cz',
    'czech republic': 'cz', 'holland': 'nl', 'the netherlands': 'nl', 'uae': 'ae', 'russia': 'ru',
}
_EXTRA_CITIES = {'guangzhou': ('guangzhou', '广州', '广州市', '440100'), 'xian': ('西安',)}


@dataclass(frozen=True)
class Result:
    ok: bool
    content: str      # JSON text the model reads
    sources: tuple    # (key, title with the check date, url) for Reply.sources; observed_at stays None (M, #2734)


def _topic_of(card):
    """The topic a card is filed under: its key without the last segment (entry.visa_free.unilateral -> entry.visa_free)."""
    parts = card.key.split('.')
    return card.key if len(parts) == 2 and parts[0] == 'entry' and parts[1] == 'arrival_card' else '.'.join(parts[:-1])


@functools.lru_cache(maxsize=1)
def _catalogue():
    cards = tuple(card_adapters.all_cards())
    topics = {}
    for card in cards:
        topics.setdefault(_topic_of(card), []).append(card)
    return cards, {topic: tuple(group) for topic, group in topics.items()}


def topics():
    return tuple(sorted(_catalogue()[1]))


def definition():
    """The tool definition, in the format of real_services.NATIONAL_TOOLS. Without a readable catalogue the topic is
    a plain string; call() then answers that the facts are unavailable."""
    try:
        topic = {'type': 'string', 'enum': list(topics())}
    except Exception:
        topic = {'type': 'string'}
    return {'type': 'function', 'function': {
        'name': NAME,
        'description': ('Get one reviewed fact card: visa-free entry, transit, the arrival card, attraction booking, '
                        'payment, transport, internet, emergencies, booking with a passport, business. The card says '
                        'its conclusion, conditions, what it does not cover ("unknown"), its sources and the day it was '
                        'checked. Quote it; never fill an unknown from memory. Entry topics take one policy type each.'),
        'parameters': {'type': 'object', 'additionalProperties': False, 'required': ['topic'], 'properties': {
            'topic': topic,
            'passport': {'type': 'string', 'description': 'Issuing country of the passport, as the traveler said it '
                                                          '(name or ISO code). Needed for entry.country.'},
            'city': {'type': 'string', 'description': 'City name, in Chinese or English.'},
            'place': {'type': 'string', 'description': 'Attraction name, needed for attraction.booking.'},
        }}}}


def _city(value):
    if value is None:
        return None
    key = value.strip().casefold()
    for slug, aliases in _EXTRA_CITIES.items():
        if key in {alias.casefold() for alias in aliases}:
            return slug
    return VISITOR_CITY_ALIASES.get(key) or key


def _passport(value):
    """('rules', code), ('other', value) or None for no value."""
    if value is None:
        return None
    from .arrival import load_rules
    key = value.strip().casefold().replace('.', '')
    key = _PASSPORT_ALIASES.get(key, key)
    for row in load_rules()['countries']:
        if key in {row['code'].casefold(), row['name']['zh'].casefold(), row['name']['en'].casefold()}:
            return 'rules', row['code']
    return 'other', value.strip()


def card_for_place(city, *names, cards=None):
    """The attraction card for a place, by its city and a name or alias, the way attraction.match matches; None if absent.

    Past its review date the card is still returned: whether it gives a conclusion is card.state's decision."""
    cards = _catalogue()[0] if cards is None else cards
    slug = _city(city)
    wanted = {normalized(name) for name in names if type(name) is str and normalized(name)}
    for card in cards:
        if card.key.startswith('attraction.booking.') and (slug is None or slug in card.cities) \
                and wanted & {normalized(name) for name in card.names}:
            return card
    return None


def _payload(card, locale, today):
    rendered = render(card, locale, today)
    return rendered, {'key': card.key, 'state': rendered.state, 'checked_on': card.verified_on.isoformat(),
                      'text': rendered.text}


def checked_title(title, checked, locale):
    """A source title carrying the check day, the way the old chain's fact sources say it."""
    return f'{title}（{checked}核对）' if locale == 'zh' else f'{title} (checked {checked})'


def _sources(card, rendered, locale):
    checked = card.verified_on.isoformat()
    return tuple((key, checked_title(title, checked, locale), url) for key, title, url in rendered.citations)


def _error(message, **extra):
    return Result(False, json.dumps({'error': message, **extra, 'topics': list(topics())}, ensure_ascii=False), ())


def _not_covered(value, locale):
    from .arrival import load_rules
    rules = load_rules()
    names = ('、' if locale == 'zh' else ', ').join(row['publisher'][locale] for row in rules['official_fallback'])
    text = (f'我手头的名单没有覆盖这个国家（{value}），所以不下结论。请向中国驻该国使领馆确认，或拨打国家移民管理局热线 12367。'
            f'官方渠道：{names}。' if locale == 'zh' else
            f'The list I have does not cover this passport ({value}), so I will not draw a conclusion. Please confirm '
            f'with the Chinese embassy or consulate in that country, or call the National Immigration Administration '
            f'hotline 12367. Official sources: {names}.')
    sources = tuple((f'entry.not_covered:official-{index}', row['publisher'][locale], row['url'])
                    for index, row in enumerate(rules['official_fallback']))
    return Result(True, json.dumps({'status': 'not_covered', 'text': text}, ensure_ascii=False), sources)


def lookup(arguments, *, today, locale):
    """Run lookup_fact on the model's arguments (a dict). Never raises for a bad argument: returns ok=False."""
    if type(today) is not date or locale not in ('zh', 'en'):
        raise FactFailure('invalid_fact_lookup_call')
    if type(arguments) is not dict or not set(arguments) <= {'topic', 'passport', 'city', 'place'}:
        return _error('Send an object with "topic" and, where needed, "passport", "city" or "place".')
    if any(value is not None and (type(value) is not str or not value.strip() or len(value) > 120)
           for value in arguments.values()):
        return _error('Each argument is a short non-empty string.')
    topic = arguments.get('topic')
    _, by_topic = _catalogue()
    if topic not in by_topic:
        return _error(f'Unknown topic {topic!r}. Use one of the listed topics.')
    passport = _passport(arguments.get('passport'))
    city = _city(arguments.get('city'))
    if topic in NEEDS_PASSPORT and passport is None:
        return _error('This topic needs "passport": ask the traveler which country issued their passport.')
    if topic in NEEDS_CITY and city is None:
        return _error('This topic needs "city": the city the place is in.')
    if topic in NEEDS_PLACE and not arguments.get('place'):
        return _error('This topic needs "place": the attraction name.')
    if passport and passport[0] == 'other' and topic.startswith('entry.') and topic != 'entry.arrival_card':
        return _not_covered(passport[1], locale)
    if topic in NEEDS_PLACE:
        card = card_for_place(arguments.get('city'), arguments['place'])
        if card is None:
            return Result(True, json.dumps({'status': 'not_found', 'text': (
                '这个景点没有经过核实的预约规则，预约要求未知，请以景点官方渠道为准。' if locale == 'zh' else
                'There is no reviewed booking rule for this place, so its booking requirements are unknown; '
                'check its official channel.')}, ensure_ascii=False), ())
        chosen = [card]
    else:
        chosen = list(by_topic[topic])
        if topic == 'payment':
            # A replay must not quote a later fee review or count it towards MAX_CARDS.
            chosen = [card for card in chosen if card.verified_on <= today]
        if passport and topic in ENTRY_TOPICS | {'entry.country': None}:
            chosen = [card for card in chosen if passport[1] in card.countries]
            if not chosen and topic in ENTRY_TOPICS:
                # Not on this policy's list says nothing about other arrangements (a bilateral agreement, say):
                # the answer is the passport's own card, which lists what applies and leaves the rest to the
                # official channel, never "a visa is needed" by omission (#2821 review).
                chosen = [card for card in by_topic.get('entry.country', ()) if passport[1] in card.countries]
        if city is not None:
            # A city-specific card for this city first, then nationwide ones; other cities' cards are left out.
            chosen = sorted((card for card in chosen if not card.cities or city in card.cities),
                            key=lambda card: not card.cities)
        else:
            # No city: nationwide cards only, never another city's card; with none, ask for the city.
            local = sorted({slug for card in chosen for slug in card.cities})
            chosen = [card for card in chosen if not card.cities]
            if not chosen and local:
                return _error('This topic is city by city: send "city".', cities=local)
    if not chosen:
        return Result(True, json.dumps({'status': 'not_found', 'text': (
            '没有经过核实的资料，这一项未知，请以官方为准。' if locale == 'zh' else
            'There is no reviewed card for this, so it is unknown; the official source decides.')}, ensure_ascii=False), ())
    cards, sources = [], ()
    for card in chosen[:MAX_CARDS]:
        rendered, payload = _payload(card, locale, today)
        cards.append(payload)
        sources += _sources(card, rendered, locale)
    return Result(True, json.dumps({'status': 'found', 'cards': cards, 'more': max(0, len(chosen) - MAX_CARDS)},
                                   ensure_ascii=False), sources)


def call(arguments, today, locale='en'):
    """The tool entry point for the new chain's ToolPort: (ok, payload). Never raises; payload is plain JSON data."""
    try:
        result = lookup(arguments, today=today, locale=locale if locale in ('zh', 'en') else 'en')
    except Exception:  # a broken data file must not break the turn: the model is told the facts are unavailable
        return False, {'error': 'The reviewed facts are not available right now. Answer without them and say what '
                                'you could not confirm.'}
    payload = json.loads(result.content)
    payload['sources'] = [{'key': key, 'title': title, 'url': url} for key, title, url in result.sources]
    return result.ok, payload
