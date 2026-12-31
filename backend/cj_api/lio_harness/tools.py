"""The tools the new chain's model can call (F-3, #2735): one list in a fixed order, four groups, and for every call
the model gets wrong a message that says what to send instead, with an example that itself passes the checks.

The new chain differs from the national tools only in the two descriptions for RUN-local place labels.
The intent table decides which intent may use which tools.

Pure: no database, no network. The host side (`cj_api.lio_harness_tools.call`) runs a parsed call on the registered
operation; this module only defines, groups and checks.
"""
from datetime import date
from types import MappingProxyType
import json

from .data import DualFormResult, ToolResult


def _function(name, description, properties, required=None):
    return dict(type='function', function=dict(name=name, description=description, parameters=dict(
        type='object', properties=properties, required=list(properties) if required is None else required,
        additionalProperties=False)))


_DATES = dict(start_date=dict(type='string', format='date'), end_date=dict(type='string', format='date'))

PLACE_LABEL_DESCRIPTIONS = MappingProxyType({
    'place_detail': ('Read place details. Copy the provider_id label exactly from a place_search result '
                     'in this turn. Do not send a supplier ID.'),
    'place_route': ('Estimate a walking/driving route at query time. For each endpoint, copy the provider_id '
                     'label and exact raw GCJ-02 coordinates for the selected point role from the same place result in this '
                     'turn. Do not send supplier IDs. No future guarantee.'),
})

# The order is the order the model sees; it never changes within a conversation.
TOOLS = (
    _function('place_search', 'Search one POI keyword within the server-confirmed administrative destination.', dict(
        keyword=dict(type='string', minLength=1, maxLength=256),
        city=dict(type='string', description='Server-confirmed administrative code.'),
        page=dict(type='integer', minimum=1, maximum=200), page_size=dict(type='integer', minimum=1, maximum=25))),
    _function('place_detail', PLACE_LABEL_DESCRIPTIONS['place_detail'],
              dict(provider_id=dict(type='string', minLength=1, maxLength=200))),
    _function('place_route', PLACE_LABEL_DESCRIPTIONS['place_route'], dict(
                  origin_provider_id=dict(type='string'),
                  origin_coordinate=dict(type='string', description='Exact raw GCJ-02 longitude,latitude string from the chosen point.'),
                  origin_coordinate_role=dict(type='string', enum=['poi_center', 'entrance', 'exit']),
                  destination_provider_id=dict(type='string'), destination_coordinate=dict(type='string'),
                  destination_coordinate_role=dict(type='string', enum=['poi_center', 'entrance', 'exit']),
                  mode=dict(type='string', enum=['walking', 'driving']))),
    _function('weather', 'Forecast for the server-confirmed administrative destination and ISO local dates. Returned '
              'provider dates only; never guaranteed.', dict(_DATES)),
    _function('fact', 'Quote official NIA page excerpts for China only; eligibility and calendar applicability UNKNOWN.',
              dict(_DATES)),
    _function('visitor_fact', "Read reviewed visitor guidance: payment, passport booking, transport, internet or emergency. "
              "With a server-confirmed city it returns that city's entries; without one, only nationwide entries. This is "
              "a local maintainer summary, not live policy or eligibility.", dict(
                  topic=dict(type='string', enum=['payment', 'passport_booking', 'transport', 'internet', 'emergency']),
                  city=dict(type='string', minLength=1, maxLength=128, description='The server-confirmed city; omit it when '
                            'no city is confirmed. There is no default city.')), required=['topic']),
)
NAMES = tuple(tool['function']['name'] for tool in TOOLS)

# Tools the model sees only while their own switch is on (F3-c, #2735). They are not in TOOLS, NAMES or GROUPS, so the
# list above, the intent table and every request stay byte for byte what they were while the switch is off. The host
# (`lio_harness_host.WorkerTools.definitions`) appends them after TOOLS, in this order, when the switch allows.
CURRENCY = 'convert_currency'
OPTIONAL_TOOLS = (
    _function(CURRENCY, 'Convert an amount between two currencies at the European Central Bank euro reference rate of '
              'the latest published working day. It is a daily reference rate, not a bank, card or cash rate, and not live; '
              'the result says which day it is from. Only about thirty major currencies are covered.', dict(
                  amount=dict(type='string', format='decimal', examples=['100', '25.50'],
                              description='A positive decimal number written with digits and at most one point; no sign, '
                                          'comma or currency symbol.'),
                  from_currency=dict(type='string', format='currency', examples=['USD'],
                                     description='ISO 4217 code of the amount, three capital letters.'),
                  to_currency=dict(type='string', format='currency', examples=['CNY'],
                                   description='ISO 4217 code to convert into, three capital letters.'))),
)
OPTIONAL_NAMES = tuple(tool['function']['name'] for tool in OPTIONAL_TOOLS)

# The last three high-level tools of #2735, behind their own switch. They follow the optional tools above, in this order.
LOOKUP_FACT, ASK_USER, SHOW_CARD = 'lookup_fact', 'ask_user', 'make_show_card'
F3_TOOLS = (
    _function(LOOKUP_FACT, 'Get reviewed fact cards on one topic: visa-free entry, transit, the arrival card, attraction '
              'booking, payment, transport, internet, emergencies, booking with a passport, business. A card says its '
              'conclusion, conditions, what it does not cover, its sources and the day it was checked. Quote it; never fill '
              'an unknown from memory. An unknown topic returns the list of topics there are.', dict(
                  topic=dict(type='string', minLength=1, maxLength=120, description='A topic key, for example '
                             'entry.arrival_card or attraction.booking. Use a key this tool has listed when unsure.'),
                  passport_country=dict(type='string', minLength=1, maxLength=120, description='The country that issued the '
                                        'passport, as the traveler said it. Only for entry topics; never guess it.'),
                  city=dict(type='string', minLength=1, maxLength=120, description='City name, for topics that are by city.'),
                  place_name=dict(type='string', minLength=1, maxLength=120, description='Attraction name, for '
                                  'attraction.booking.')), required=['topic']),
    _function(ASK_USER, 'Ask the traveler for the one thing you cannot answer without. It looks nothing up and sends '
              'nothing: it tells you how to put the question. Do not use it for what is already in the conversation.', dict(
                  missing=dict(type='string', enum=['city', 'dates', 'passport_country', 'place', 'starting_point'],
                               description='The single missing detail that blocks the answer.'))),
    _function(SHOW_CARD, 'Put a card under your answer that the traveler can show a taxi or ride-hailing driver: the '
              'destination name and address in Chinese. The text on the card is copied from a place found in this turn; '
              'you write none of it. Search the place first.', dict(
                  provider_id=dict(type='string', minLength=1, maxLength=200,
                                   description='The label of the destination, copied exactly from a place_search or '
                                               'place_detail result in this turn.'))),
)
F3_NAMES = tuple(tool['function']['name'] for tool in F3_TOOLS)
# The two F3 tools that send nothing anywhere: no registered operation, so no row in the trace store and no operation key.
LOCAL_NAMES = (ASK_USER, SHOW_CARD)

# #2836 box 4, behind its own switch; after the tools above.
TRANSIT = 'transit_route'
TRANSIT_TOOLS = (
    _function(TRANSIT, 'Look up metro and bus rides between two places found in this turn, within the confirmed city. It '
              'returns the line and the stops to board and leave at, and puts the steps as a card under your answer. Search '
              'both places first. A route as of the query time; no promise about service hours.', dict(
                  origin_provider_id=dict(type='string', minLength=1, maxLength=200, description='The label of the starting '
                                          'place, copied exactly from a place result in this turn.'),
                  destination_provider_id=dict(type='string', minLength=1, maxLength=200, description='The label of the '
                                               'destination, copied exactly from a place result in this turn.'))),
)
TRANSIT_NAMES = tuple(tool['function']['name'] for tool in TRANSIT_TOOLS)

# [Harness-KB-1] (#2969): 3 zero-network local-first knowledge tools, behind CJ_LIO_HARNESS_KB_TOOLS.
# Declared in fixed canonical order after TRANSIT_TOOLS so KV prompt prefix cache stays 100% byte-stable.
SEARCH_DOMAIN_KB = 'search_domain_kb'
LOOKUP_LOCAL_PLACE = 'lookup_local_place'
LOOKUP_AUDIO_GUIDE = 'lookup_audio_guide'
KB_TOOLS = (
    _function(
        SEARCH_DOMAIN_KB,
        'Search the local verified China travel knowledge base (4,676 entries across 16 vertical domains: payments, '
        '240h visa-free transit, HSR/12306, allergens, attractions, regional corridors, safety). Zero network, zero '
        'fee. Local-first strategy: use local KB, local place, and audio guide tools FIRST for China travel guides, '
        '125-city curated sights, booking rules, and walking routes; call AMap tools (place_search, place_detail, '
        'place_route, weather) ONLY for live weather, live turn-by-turn routing, or long-tail POIs not in the local catalog.',
        dict(
            query=dict(type='string', minLength=1, maxLength=256,
                       description='Search question or keywords in Chinese, English, or any supported travel language.'),
            domain=dict(type='string', minLength=1, maxLength=64,
                        description='Optional 16-domain filter such as payments-tax-refund-and-shopping or food-and-allergens.'),
            city=dict(type='string', minLength=1, maxLength=64,
                      description='Optional city or region filter (e.g. beijing, guangzhou, gba, yangtze_delta).'),
            evidence_level=dict(type='string', enum=['official_fact', 'community_experience'],
                                description='Optional evidence tier filter: official_fact (S1/S2) or community_experience (S3).'),
            limit=dict(type='integer', minimum=1, maximum=6,
                       description='Maximum entries to return (1 to 6, default 3).'),
        ),
        required=['query'],
    ),
    _function(
        LOOKUP_LOCAL_PLACE,
        'Look up curated official China places across 125 cities (3,438 places) with Chinese/English names, addresses, '
        'nearest metro, hours, and automatic official booking rules (49 venues, 30 official-only zero-commission). '
        'Zero network, zero AMap quota. Local-first strategy: call this BEFORE AMap place_search for China landmarks, '
        'museums, and booking rules; call AMap tools ONLY for live weather, live routing, or long-tail POIs missing here.',
        dict(
            query=dict(type='string', minLength=1, maxLength=120,
                       description='Place or attraction name in Chinese, English, or supported 8-language alias.'),
            city=dict(type='string', minLength=1, maxLength=64,
                      description='Optional city name or slug across 125 covered China cities.'),
            category=dict(type='string', enum=['attraction', 'experience', 'food', 'hotel', 'hub', 'service', 'shopping'],
                          description='Optional curated place category filter.'),
            place_id=dict(type='string', minLength=1, maxLength=80,
                          description='Optional canonical place_id (e.g. pl_bj_gugong).'),
            limit=dict(type='integer', minimum=1, maximum=6,
                       description='Maximum places to return (1 to 6, default 3).'),
        ),
        required=[],
    ),
    _function(
        LOOKUP_AUDIO_GUIDE,
        'Look up curated self-guided walking audio tours (15 China cities, 39 routes, 336 waypoints, 8 languages) with '
        'route overview, duration, and matching stops. Zero network, zero AMap quota. Local-first strategy: use this '
        'FIRST for walking tours and audio guides in covered cities; call AMap tools ONLY for live weather, live '
        'turn-by-turn navigation, or uncovered long-tail POIs.',
        dict(
            city=dict(type='string', minLength=1, maxLength=64,
                      description='City name or slug (e.g. beijing, shanghai, xian, chengdu, guangzhou, hangzhou).'),
            query=dict(type='string', minLength=1, maxLength=120,
                       description='Optional route theme, landmark, or neighborhood keyword.'),
            locale=dict(type='string', enum=['zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko', 'de'],
                        description='Optional 8-language output locale.'),
        ),
        required=['city'],
    ),
)
KB_NAMES = tuple(tool['function']['name'] for tool in KB_TOOLS)
_SCHEMA = {tool['function']['name']: tool['function']['parameters']
           for tool in TOOLS + OPTIONAL_TOOLS + F3_TOOLS + TRANSIT_TOOLS + KB_TOOLS}

# Four groups of what a traveler needs (#2735). Every tool is in exactly one; a group may be empty until its tools come.
GROUPS = {
    'policy_and_facts': ('fact', 'visitor_fact'),
    'places_and_routes': ('place_search', 'place_detail', 'place_route'),
    'intercity': (),
    'right_now': ('weather',),
}

# The tools that need the server-confirmed city before they can run.
CITY_TOOLS = ('place_search', 'place_detail', 'place_route', 'weather')
TRANSIT_NO_ROUTE = ('No metro or bus route with named lines and stops came back, so there is no steps card. Say you could '
                    'not get the line details, suggest a map app or a taxi, and do not name any line, station or exit from '
                    'memory. Do not repeat the same call.')

# One correct call of each tool. Every message below that asks the model to send a call again shows the tool's example;
# a test parses each example with `parse`, so an example can never be a call that would be refused.
EXAMPLES = {
    'place_search': dict(keyword='Yu Garden', city='310000', page=1, page_size=5),
    'place_detail': dict(provider_id='Yu Garden (1)'),
    'place_route': dict(origin_provider_id='Yu Garden (1)', origin_coordinate='121.492156,31.227252',
                        origin_coordinate_role='entrance', destination_provider_id='The Bund (2)',
                        destination_coordinate='121.490317,31.240018', destination_coordinate_role='poi_center',
                        mode='walking'),
    'weather': dict(start_date='2026-12-10', end_date='2026-12-11'),
    'fact': dict(start_date='2026-12-10', end_date='2026-12-10'),
    'visitor_fact': dict(topic='payment'),
    CURRENCY: dict(amount='100', from_currency='USD', to_currency='CNY'),
    LOOKUP_FACT: dict(topic='attraction.booking', city='Beijing', place_name='Palace Museum'),
    ASK_USER: dict(missing='city'),
    SHOW_CARD: dict(provider_id='Yu Garden (1)'),
    TRANSIT: dict(origin_provider_id='Yu Garden (1)', destination_provider_id='The Bund (2)'),
    SEARCH_DOMAIN_KB: dict(query='Alipay foreign credit card', city='shanghai', limit=3),
    LOOKUP_LOCAL_PLACE: dict(query='Palace Museum', city='beijing', limit=3),
    LOOKUP_AUDIO_GUIDE: dict(city='beijing', query='Forbidden City', locale='en'),
}
# What the example stands for, where a value in it is only a placeholder for one the model must take from elsewhere.
_EXAMPLE_NOTES = {
    'place_search': 'city is the confirmed city code from the context',
    'place_detail': 'copy the provider_id label from this turn’s place_search result',
    'place_route': 'copy the labels and matching coordinates from this turn’s place results',
    'weather': 'dates are local dates, start not after end',
    'fact': 'dates are local dates, start not after end',
    'visitor_fact': 'topic is one of payment, passport_booking, transport, internet, emergency',
    CURRENCY: 'amount is a plain decimal string; currencies are three-letter ISO codes, for example USD, EUR, JPY, CNY',
    LOOKUP_FACT: 'topic is required; passport_country, city and place_name only where the topic needs them',
    ASK_USER: 'missing is one of city, dates, passport_country, place, starting_point',
    SHOW_CARD: 'copy the provider_id label from this turn’s place_search result',
    TRANSIT: 'copy both provider_id labels from this turn’s place results',
    SEARCH_DOMAIN_KB: 'query is required; domain, city, evidence_level and limit are optional',
    LOOKUP_LOCAL_PLACE: 'provide at least one of place_id, query or city; category and limit are optional',
    LOOKUP_AUDIO_GUIDE: 'city is required; query and locale are optional',
}


def example(name):
    """`name({...})` with the tool's correct example, and what its placeholder values stand for."""
    return '%s(%s) (%s)' % (name, json.dumps(EXAMPLES[name], ensure_ascii=False, separators=(', ', ': ')),
                            _EXAMPLE_NOTES[name])


def needs_city(name):
    return ('No destination city is confirmed yet, so %s cannot run. If the answer depends on the city, ask the traveler '
            'which city in one short question (for example "Which city are you in?"); otherwise answer without this '
            'lookup.' % name)


def bad_arguments(name, problem):
    guidance = ('Answer from what you have and say what you could not verify. '
                'Correct the arguments only if another tool call is available and the values are known.')
    if name == 'place_route':
        guidance += (' If coordinates conflict for the same place and point role, do not retry or switch labels. '
                     'Say the route is unverified and do not invent a route, distance or time.')
    return '%s was not run: %s. %s For the argument format only, see %s.' % (name, problem, guidance, example(name))


def upstream_failed(name):
    return ('%s failed on the provider side just now and returned nothing. Do not send the same call again. Answer from '
            'what you have and say what you could not confirm.' % name)


# The official page could not be read at all (#3317). Not `no_results`: nothing was looked at, so nothing was "not found".
PAGE_UNREADABLE = ('The official immigration page could not be opened this time, and nothing was read from it. Answer without '
                   'it, say once that you could not check the official page just now, and tell the traveler to confirm entry '
                   'or visa rules with the National Immigration Administration or their airline. Do not say or imply that you '
                   'checked it, or that it does or does not say anything. Do not call fact again in this answer.')


# The response could not be matched to the request. Preserve the original outcome and evidence.
BINDING_MISMATCH = MappingProxyType({
    'place_detail': 'The result does not match the requested place. Say you could not verify the place details. '
                    'Do not invent details or cite this result as confirmation. Do not repeat the same call.',
    'place_route': 'The result does not match the requested route. Say you could not verify the route. '
                   'Do not invent directions, distance or travel time. Never cite this result as confirmation. '
                   'Do not repeat the same call.',
})


def no_results(name):
    hint = {
        'place_search': 'Say you could not find the place. Try a different, shorter or more common keyword '
                        'only if another tool call is available and it would help.',
        'place_detail': 'Answer from this turn’s search results and say which details you could not verify. '
                        'Do not invent details or show IDs or labels to the traveler. Never repeat the same search. '
                        'Search the place again with place_search using a different keyword only if another tool call '
                        'is available and the new search would help.',
        'place_route': 'Check that both points came from place results; if they did, answer without a route.',
        'weather': 'A forecast covers only the next few days; ask for dates within them, or say no forecast is out yet.',
        'fact': 'Answer without the official excerpt and point the traveler to the National Immigration Administration '
                '(nia.gov.cn, 12367).',
        CURRENCY: 'The European Central Bank publishes no reference rate for one of these currencies, or the two codes are '
                  'the same. Say the rate could not be looked up and tell the traveler to check a bank or payment app; '
                  'do not estimate a rate from memory. Do not repeat the same call.',
        'visitor_fact': 'No reviewed guidance matched. Do not cite this lookup. If local rules matter and the city '
                        'is unknown, ask "Which city are you in?" Otherwise say what to check where.',
        SEARCH_DOMAIN_KB: 'No local KB entry matched this query. Answer from verified facts you already have, or '
                          'say what needs checking on an official channel without guessing.',
        LOOKUP_LOCAL_PLACE: 'No curated local place matched. If this is a long-tail venue and a destination city is '
                            'confirmed, you may use place_search; otherwise say you could not verify it locally.',
        LOOKUP_AUDIO_GUIDE: 'No curated walking audio guide matched for this city or query. Answer without inventing '
                            'an audio route, and mention available covered routes only if returned above.',
    }[name]
    if name == 'place_detail':
        hint += ' For the argument format only, see ' + example(name) + '.'
    return 'Nothing matched this call of %s. %s' % (name, hint)


def _shaped(kind, text):
    """`decimal`: 1 to 12 digits, then optionally a point and 1 to 6 digits (ASCII only). `currency`: three capital letters."""
    if kind == 'currency':
        return len(text) == 3 and all('A' <= letter <= 'Z' for letter in text)
    whole, point, fraction = text.partition('.')
    return (1 <= len(whole) <= 12 and whole.isascii() and whole.isdigit()
            and (not point or 1 <= len(fraction) <= 6 and fraction.isascii() and fraction.isdigit()))


# What ask_user tells the model: the one question to end the answer with.
_ASK = {
    'city': 'which city they are in or going to',
    'dates': 'which dates they mean',
    'passport_country': 'which country issued their passport',
    'place': 'which place they mean, with its name or the street',
    'starting_point': 'where they are starting from',
}


def ask_user(missing):
    return ('Nothing was looked up. Answer whatever does not depend on this, then end with exactly one short question, in '
            'the traveler’s language, asking %s. Ask nothing else and do not guess it.' % _ASK[missing])


SHOW_CARD_MADE = ('A card with this place’s Chinese name and address will appear under your answer. In one short sentence '
                  'tell the traveler to show it to the driver. Do not write the card’s text yourself and do not promise '
                  'the driver knows the place.')
SHOW_CARD_UNKNOWN_PLACE = ('No card was made: that label is not a place found in this turn. Search the destination with '
                           'place_search first and copy its provider_id label; if it cannot be found, say so and give no '
                           'Chinese address from memory. For the argument format only, see %s.')
SHOW_CARD_NO_ADDRESS = ('No card was made: this place came back without a usable Chinese name. Say you could not make the '
                        'driver card and do not write a Chinese address from memory.')


def fact_not_answered(detail):
    return ('lookup_fact gave no card: %s Fix the arguments only if the traveler already told you the value and another '
            'call is available; otherwise ask them that one thing, or say you have no reviewed card for it. Do not answer '
            'the point from memory. For the argument format only, see %s.' % (detail, example(LOOKUP_FACT)))


FACT_NO_CARD = ('No reviewed card covers this. Say so, point the traveler to the official channel if the result names one, '
                'and do not state the rule from memory.')


def unavailable(name):
    if name in F3_NAMES + TRANSIT_NAMES + KB_NAMES:
        return ('%s is not available right now, so it was not run. Answer from what you have and say what you could not '
                'confirm. Do not call it again.' % name)
    return ('%s is not available right now, so it was not run. Answer without it: say you cannot look up the rate here and '
            'suggest a bank or payment app for the current rate. Do not estimate a rate from memory and do not call it '
            'again.' % name)


def _problem(name, value):
    """Why `value` (the parsed arguments) does not fit the tool's definition, or None when it does."""
    schema = _SCHEMA[name]
    if type(value) is not dict:
        return 'the arguments were not one JSON object'
    # An optional field sent as null is a field left out (models write "city": null when no city is known).
    value = {field: item for field, item in value.items() if item is not None or field in schema['required']}
    missing = [field for field in schema['required'] if field not in value]
    if missing:
        return 'the field%s %s %s missing' % ('s' if len(missing) > 1 else '', ', '.join(missing),
                                             'are' if len(missing) > 1 else 'is')
    extra = sorted(set(value) - set(schema['properties']))
    if extra:
        return '%s %s not part of this tool' % (', '.join(extra), 'are' if len(extra) > 1 else 'is')
    for field, rule in schema['properties'].items():
        if field not in value:
            continue
        item = value[field]
        if rule['type'] == 'string':
            if type(item) is not str:
                return '%s must be a string' % field
            if 'enum' in rule and item not in rule['enum']:
                return '%s must be one of %s' % (field, ', '.join(rule['enum']))
            if rule.get('format') in ('decimal', 'currency') and not _shaped(rule['format'], item):
                return '%s must look like %s' % (field, ' or '.join(json.dumps(x) for x in rule['examples']))
            if not rule.get('minLength', 0) <= len(item) <= rule.get('maxLength', len(item)):
                return '%s must be %s to %s characters' % (field, rule.get('minLength', 0), rule.get('maxLength', len(item)))
            if rule.get('format') == 'date':
                try:
                    if len(item) != 10 or item[4] + item[7] != '--' or not (item[:4] + item[5:7] + item[8:]).isascii() \
                            or not (item[:4] + item[5:7] + item[8:]).isdigit():
                        raise ValueError(item)
                    date.fromisoformat(item)
                except ValueError:
                    return '%s must be a date written YYYY-MM-DD' % field
        elif rule['type'] == 'integer':
            if type(item) is not int:
                return '%s must be a whole number' % field
            if not rule.get('minimum', item) <= item <= rule.get('maximum', item):
                return '%s must be from %s to %s' % (field, rule['minimum'], rule['maximum'])
    if name == CURRENCY and value['from_currency'] == value['to_currency']:
        return 'from_currency and to_currency are the same currency'
    if name == CURRENCY and not any(c in '123456789' for c in value['amount']):
        return 'amount must be greater than zero'
    if set(_DATES) <= set(value) and date.fromisoformat(value['start_date']) > date.fromisoformat(value['end_date']):
        return 'start_date is after end_date'
    if name == LOOKUP_LOCAL_PLACE and not any(k in value for k in ('place_id', 'query', 'city')):
        return 'at least one of place_id, query, or city is required'
    return None


def parse(call):
    """The call's arguments as a dict when they fit the tool's definition; otherwise the ToolResult(ok=False) the model
    reads instead, which names the problem and shows a correct call. A name not in NAMES is the loop's to answer."""
    if call.name not in _SCHEMA:
        raise KeyError(call.name)
    if call.name in F3_NAMES + TRANSIT_NAMES + KB_NAMES:
        # While its switch is off such a tool is a name outside the list, exactly as before it existed.
        from .switch import tool_enabled
        if not tool_enabled(call.name):
            raise KeyError(call.name)
    try:
        value = json.loads(call.arguments or '{}')
    except (TypeError, ValueError):
        value = None
    problem = _problem(call.name, value)
    if problem is not None:
        return ToolResult(bad_arguments(call.name, problem), ok=False)
    required = _SCHEMA[call.name]['required']
    return {field: item for field, item in value.items() if item is not None or field in required}


# Internal / verbose metadata keys stripped from `model_summary` in DualFormResult (#3588 Milestone B).
# Note: `provider_id` is intentionally retained because `place_detail` / `place_route` require copying the RUN-local label.
_INTERNAL_SUMMARY_KEYS = frozenset((
    'place_id', 'placeId', 'pl_id', 'parent_id', 'navigation_id', 'binding_digest', 'recording_ref',
    'raw_response_sha256', 'source_sha256', 'image_key', 'media_key', 'thumb_key',
    'entry_id', 'rule_id', 'tour_id', 'waypoint_id',
    'internal_id', 'owner_account_id', 'account_id', 'trace_id', 'request_id',
    'run_id', 'message_id', 'trip_id', 'op_id', 'operation_id',
    'raw_headers', 'debug', 'meta_blob',
))
_COORDINATE_SUMMARY_KEYS = frozenset(('coordinate', 'latitude', 'longitude', 'lat', 'lng', 'lon'))
# Result-collection keys whose explicit empty list (`[]`) carries semantic no-match meaning for the model.
_KEEP_EMPTY_LIST_KEYS = frozenset(('entries', 'places', 'forecasts', 'excerpts', 'routes', 'rides', 'cards', 'tours'))


def _strip_for_summary(node, *, keep_coordinates: bool = False):
    if isinstance(node, list):
        return [_strip_for_summary(item, keep_coordinates=keep_coordinates) for item in node]
    if isinstance(node, dict):
        cleaned = {}
        for key, value in node.items():
            if key in _INTERNAL_SUMMARY_KEYS or value is None or value == '' or value == {}:
                continue
            if value == []:
                if key in _KEEP_EMPTY_LIST_KEYS:
                    cleaned[key] = []
                continue
            if not keep_coordinates and key in _COORDINATE_SUMMARY_KEYS:
                continue
            if key == 'id' and isinstance(value, str) and (value.startswith('pl_') or value.startswith('op-')):
                continue
            sub = _strip_for_summary(value, keep_coordinates=keep_coordinates)
            if sub is None or sub == '' or sub == {}:
                continue
            if sub == [] and key not in _KEEP_EMPTY_LIST_KEYS:
                continue
            cleaned[key] = sub
        return cleaned
    return node


def compact_summary(tool_name, evidence):
    """Build a compact model-facing summary from structured tool evidence (strips internal IDs & verbose metadata)."""
    del tool_name  # Reserved for per-tool summary tuning.
    if isinstance(evidence, str):
        try:
            parsed = json.loads(evidence)
        except (ValueError, TypeError):
            return evidence
    else:
        parsed = evidence
    if isinstance(parsed, (dict, list)):
        stripped = _strip_for_summary(parsed)
        return json.dumps(stripped, ensure_ascii=False, separators=(',', ':'), sort_keys=True)
    return str(parsed)


def dual_form(tool_name, raw_evidence, *, model_summary=None, ok=True, sources=(), show=(), sent=True):
    """Construct a `DualFormResult`: full structured `evidence` for code + compact `model_summary` for model context."""
    summary = compact_summary(tool_name, raw_evidence) if model_summary is None else model_summary
    return DualFormResult(evidence=raw_evidence, model_summary=summary, ok=ok, sources=sources, show=show, sent=sent)
