"""Topic keys, risk levels and grace days for the unified fact card (F-1, #2733).

The rules are written up in docs/design/fact-card.md. Everything that decides how long a card is served past its
review date sits in this module, as constants (coordinator decision, reminders 418): no switch, no environment.
"""
import re

from .policy import FactFailure

# <domain>.<subject>[.<qualifier>]: 2-4 lower-case ASCII segments, at most 120 characters in all.
KEY = re.compile(r'[a-z0-9][a-z0-9_-]{0,47}(?:\.[a-z0-9][a-z0-9_-]{0,47}){1,3}')
MAX_KEY = 120

# Closed set of domains, each with one risk level. A new domain must be given a risk level here first.
RISK = {
    'entry': 'high',        # visa, visa-free, transit, arrival card, immigration procedure
    'payment': 'high',      # paying, cards, cash, tax refund
    'emergency': 'high',    # emergency numbers, a lost passport
    'attraction': 'medium', # attraction booking rules
    'booking': 'medium',    # booking with a passport (rail, sights)
    'transport': 'medium',  # metro, rail and venue transport rules
    'business': 'medium',   # trade fair registration
    'internet': 'low',      # SIM cards, mobile data
    'travel': 'low',        # luggage, seasonal notes
}
DOMAINS = frozenset(RISK)

# Days a card is still answered after its review date, with "checked on <day>, the official source decides".
# High-risk cards get none: past the review date they give no conclusion, as the old chain does.
GRACE_DAYS = {'high': 0, 'medium': 7, 'low': 30}

# Each data topic belongs to exactly one domain.
TOPIC_DOMAIN = {
    # knowledge/visitor/entries
    'payment': 'payment',
    'passport_booking': 'booking',
    'transport': 'transport',
    'internet': 'internet',
    'emergency': 'emergency',
    # travel_national
    'cross_border_rail_immigration': 'entry',
    'departure_tax_refund': 'payment',
    'rail_luggage': 'travel',
    'visa_free_stay_period': 'entry',
    'stay_overstay': 'entry',   # F-8 #2740: high risk, no grace past review
    # business_guangzhou
    'trade_fair_registration': 'business',
    'venue_transport': 'transport',
    'visa_channel': 'entry',
    'business_payment': 'payment',
}

# Machine-readable values a card may carry (F-5 trip feasibility reads these, not the rendered text). Closed set,
# each with one type. A value the data leaves null is left out of `values` and listed in the card's `unknown`.
VALUE_KEYS = {
    'requirement': str,         # attraction booking: required / booking_or_on_site / not_required
    'window_days': int,         # booking opens this many days ahead
    'release_time': str,        # 'HH:MM', Beijing time
    'closed_weekdays': tuple,   # ISO weekdays, 1 = Monday ... 7 = Sunday; () = no regular closing day
    'passport_accepted': bool,  # a passport is accepted for booking
    # Reserved for F-8 data (no source yet): opening hours and last services.
    'opens': str, 'closes': str, 'last_entry': str, 'last_service': str,
    # Reserved for F-8 data, read by F-5 (reminders 426).
    'min_lead_days': int,       # fewest days ahead a booking can be made; 1 when same-day booking is not possible
    'visit_minutes': int,       # suggested shortest visit
    'walking_load': str,        # 'low' / 'medium' / 'high'
    'stairs': bool,             # the visit cannot avoid steps
    'outdoor': bool,            # mainly outdoors (weather notes)
}


def check_values(values):
    if type(values) is not dict or not values.keys() <= VALUE_KEYS.keys():
        raise FactFailure('invalid_fact_card_values')
    for name, value in values.items():
        kind = VALUE_KEYS[name]
        if type(value) is not kind:
            raise FactFailure('invalid_fact_card_values')
        if name in ('release_time', 'opens', 'closes', 'last_entry', 'last_service') and re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', value) is None:
            raise FactFailure('invalid_fact_card_values')
        if name == 'walking_load' and value not in ('low', 'medium', 'high'):
            raise FactFailure('invalid_fact_card_values')
        if name in ('window_days', 'min_lead_days', 'visit_minutes') and value < 0:
            raise FactFailure('invalid_fact_card_values')
        if name == 'closed_weekdays' and not all(type(day) is int and 1 <= day <= 7 for day in value):
            raise FactFailure('invalid_fact_card_values')
    return values


def check(key):
    """The key itself if it follows the naming rule; FactFailure otherwise."""
    if type(key) is not str or len(key) > MAX_KEY or KEY.fullmatch(key) is None or key.split('.')[0] not in DOMAINS:
        raise FactFailure('invalid_fact_card_key')
    return key


def segment(value):
    """An old id fragment as one key segment: dots become hyphens, nothing else is changed."""
    text = value.replace('.', '-')
    if re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,47}', text) is None:
        raise FactFailure('invalid_fact_card_key')
    return text


def text_entry_key(topic, entry_id, prefix):
    """visitor/travel/business entries: <domain>.<topic>.<id without its prefix>, the topic dropped when it is the domain."""
    domain = TOPIC_DOMAIN.get(topic)
    if domain is None or not entry_id.startswith(prefix):
        raise FactFailure('invalid_fact_card_key')
    tail = segment(entry_id[len(prefix):])
    return check(f'{domain}.{tail}' if topic == domain else f'{domain}.{topic}.{tail}')


def policy_key(policy):
    """entry.<kind>.<id without the year and the kind words>: unilateral-visa-free-2026 -> entry.visa_free.unilateral."""
    name = re.sub(r'-20[0-9]{2}$', '', policy['id'])
    name = re.sub(r'-?visa-free-?|^transit-?', '', name).strip('-')
    return check(f'entry.{policy["kind"]}.{segment(name)}')
