"""TRIP-REMINDERS.1: the reminder triggers of one saved trip (A-2 #2846, contract contracts/reminders/TRIP-REMINDERS.1.md).

`GET /v1/trip-reminders?trip_id=<id>&kinds=<kind>,<kind>`: the signed-in owner only, through the same boundary as the
rich trip read (`/v7/trip-structured`). The trip is read, never written; the triggers come from
`cj_feasibility.reminders.triggers` (pure) over the attraction booking rules bundled with the server.

Off unless `CJ_LIO_TRIP_REMINDERS=1` (api.env, read on every request, so a hot switch): with it absent, `0` or any other
value the route answers exactly the 404 of an unregistered path, and the App treats that as "no server reminders".

Facts: the booking rules (`cj_fact.attraction`, 15 rules with a 30-day review period) give both `booking` and
`closed` values, matched to an item's place by its exact Chinese, then English, name or an alias, as the App matches
(`LioAttractionBookingRule.match`): a café next to a museum does not inherit its rules, and an item's free text is not
read.
The place library's closed weekdays are not used yet: its records carry no review period, and a reminder never
repeats a fact that cannot go stale.

Weather alerts (A-4 #2848): only with `CJ_LIO_TRIP_WEATHER_ALERTS=1` (api.env, read on every request; anything else is
off), when `kinds` has `weather_alert` and the weather relay is configured
(`register_weather_alerts`, from deploy/hk/travel_runtime.py). The trip's places are read under the owner's boundary,
the alerts are asked for outside it (`cj_trip.reminder_weather`, never inside a database transaction), then the trip is
read again for the answer; a version that changed in between gives no weather alert. Not configured: no weather alert.

Last service (A-3 #2847): only with `CJ_LIO_TRIP_LAST_SERVICE=1` (api.env, read on every request; anything else is off).
Off, `last_service` in `kinds` is answered as usual with no record of that kind. No external call.

Words (A-7 #2851, TRIP-REMINDERS.2): a read that asks for it with `version=TRIP-REMINDERS.2&language=zh|en` (exactly those
four parameters) is answered in TRIP-REMINDERS.2 when `CJ_LIO_TRIP_REMINDER_TEXT=1` (api.env, read on every request):
each record as in .1 plus `text`, the card's words (`cj_feasibility.reminder_text`; the fixed template until the model
writer of step 2 lands). Off, the same request is answered in TRIP-REMINDERS.1, and its `version` says so.

Model words (step 2): with `CJ_LIO_TRIP_REMINDER_MODEL=1` as well, a .2 reply asks the worker's cache (never a model)
for a closing advice already written for each card, after the database work is done. Advice that passes the writer's
checks here again replaces that card's template `text`; a miss, a timeout or any failure leaves the template.
After the lookup the owner must still be allowed to read the same trip snapshot, even for a template.
"""
from datetime import datetime
from functools import lru_cache
import json
import logging
import os
from pathlib import Path

from cj_strict_json import compact
from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool
from fastapi.responses import Response
from cj_api.app import create_app
from cj_api.composition import CompositionUnavailable
from cj_api.local_account_admission_v2 import account_checker_for
from cj_api.local_app import LocalDatabase, trip_resolver
from cj_api.message_routes import _error, _token
from cj_fact import attraction
from cj_feasibility import reminder_text, reminder_text_writer, reminders
from .auth_boundary import Boundary
from .domain import Denied, identifier

VERSION = 'TRIP-REMINDERS.1'
LOGGER = logging.getLogger(__name__)
VERSION_2 = 'TRIP-REMINDERS.2'
TEXT_SWITCH = 'CJ_LIO_TRIP_REMINDER_TEXT'
MODEL_SWITCH = 'CJ_LIO_TRIP_REMINDER_MODEL'
PATH = '/v1/trip-reminders'
SWITCH = 'CJ_LIO_TRIP_REMINDERS'
WEATHER_SWITCH = 'CJ_LIO_TRIP_WEATHER_ALERTS'
LAST_SERVICE_SWITCH = 'CJ_LIO_TRIP_LAST_SERVICE'
CONTENT_VERSIONS = ('structured.3', 'structured.4')
_ISO = {'monday': 1, 'tuesday': 2, 'wednesday': 3, 'thursday': 4, 'friday': 5, 'saturday': 6, 'sunday': 7}


def enabled(environ=None):
    """Only the exact value '1' turns the route on; anything else is off (fail closed)."""
    return (os.environ if environ is None else environ).get(SWITCH) == '1'


def weather_enabled(environ=None):
    """Only the exact value '1' lets the read weigh weather alerts; anything else is off (fail closed)."""
    return (os.environ if environ is None else environ).get(WEATHER_SWITCH) == '1'


def last_service_enabled(environ=None):
    """Only the exact value '1' lets the read compute `last_service`; anything else is off (fail closed)."""
    return (os.environ if environ is None else environ).get(LAST_SERVICE_SWITCH) == '1'


def text_enabled(environ=None):
    """Only the exact value '1' answers a TRIP-REMINDERS.2 request in .2; anything else answers it in .1."""
    return (os.environ if environ is None else environ).get(TEXT_SWITCH) == '1'


def model_enabled(environ=None):
    """Only when both the words switch and the model switch are exactly '1' (fail closed)."""
    environ = os.environ if environ is None else environ
    return text_enabled(environ) and environ.get(MODEL_SWITCH) == '1'


def with_model_words(raw, names, source, language, now, *, misses=None):
    """The encoded .2 reply with the text of each card the worker has advice for replaced. `names`: the item name of
    each trigger, in order. Anything that goes wrong returns `raw` as it came."""
    try:
        reply = json.loads(raw)
        records = reply['triggers']
        if len(records) != len(names):
            return raw
        asked = [(index, {k: v for k, v in record.items() if k != 'text'}) for index, record in enumerate(records)
                 if record.get('text') is not None and record.get('kind') in reminder_text.WORDED]
        if not asked:
            return raw
        advice = source([(record, language, None) for _, record in asked])
        missing = []
        changed = False
        for (index, record), words_ in zip(asked, advice, strict=True):
            if words_ is None:
                missing.append((record, language, None))
                continue
            answer = json.dumps({'advice': words_}, ensure_ascii=False)
            worded = reminder_text_writer.write(lambda _request, answer=answer: answer, record, language,
                                                known_names=known_names(), name=names[index], now=now)
            if worded is not None and worded[1] == reminder_text.MODEL:
                records[index]['text'] = worded[0].record(language, worded[1])
                changed = True
        result = compact(reply) if changed else raw
        if misses is not None:
            misses.extend(missing)
        return result
    except Exception as error:
        LOGGER.warning('trip_reminder_model_text_failed error=%s', type(error).__name__)
        return raw


@lru_cache(maxsize=1)
def known_names():
    """Place and city names a card's words may not bring in on their own (reminder_text.check `place`): the booking
    rules' names and aliases, the metro cities' names, and the place library's Chinese and English names, aliases and
    toneless pinyin (step 2 of A-7 needs the library in the list before a model writes any text). Two characters or
    longer; a pinyin spelling is kept only from four letters. A copy of the library that does not load fails the
    whole list, so no card is worded with a weaker one."""
    names = set()
    for rule in attraction.load_rules()['rules']:
        names.update((rule['name']['zh'], rule['name']['en'], *rule['aliases']))
    from cj_api.lio_route_facts import TABLE
    cities = json.loads(TABLE.read_text('utf-8'))
    for city in cities.values():
        names.update((city['name_zh'], city['name_en']))
    names.update(_library_names())
    return tuple(sorted(n for n in names if type(n) is str and len(n.strip()) >= 2))


def _library_names():
    from pypinyin import lazy_pinyin
    from cj_fact import places
    for city in places.CITIES:
        for place in places.load_city(city)['places']:
            zh = [n for n in (place.get('name_zh'), *(place.get('aliases_zh') or ())) if type(n) is str and n.strip()]
            yield from zh
            yield from (n for n in (place.get('name_en'), *(place.get('aliases_en') or ())) if type(n) is str)
            for name in zh:
                letters = lazy_pinyin(name)
                for spelled in (''.join(letters), ' '.join(letters)):
                    if len(spelled) >= 4 and spelled.isascii():
                        yield spelled


def words(record, content, language, now):
    """The `text` of one record in a TRIP-REMINDERS.2 reply. A record the words cannot be made for keeps its place with
    `text` null: the reminders themselves still go out, as in .1. Only the kind is logged, never the trip."""
    try:
        # Step 1 words every card from the template, which needs no place list: a library copy that fails to load must
        # not blank the cards. The step that lets a model write passes `known_names()` to `reminder_text_writer.write`.
        worded = reminder_text.render(record, language, name=item_name(content, record['subject']['item_id'], language),
                                      now=now)
    except Exception as error:
        LOGGER.warning('trip_reminder_text_failed kind=%s error=%s', record.get('kind'), type(error).__name__)
        return None
    return None if worded is None else worded[0].record(language, worded[1])


def item_name(content, item_id, language):
    """The traveler's own name for the item, in their language when the trip has it."""
    for item in content.get('items', ()):
        if item.get('id') == item_id:
            place = item.get('place') if type(item.get('place')) is dict else {}
            names = (place.get('name_zh'), place.get('name_en'))
            for name in (names if language == 'zh' else names[::-1]) + (item.get('text'),):
                if type(name) is str and name.strip():
                    return name.strip()
    return None


def parse_kinds(text):
    """`a,b` -> ('a', 'b'): known kinds, at least one, no repeats; ValueError otherwise."""
    if type(text) is not str or not text:
        raise ValueError('kinds required')
    kinds = tuple(text.split(','))
    if len(set(kinds)) != len(kinds) or any(kind not in reminders.KINDS for kind in kinds):
        raise ValueError('known distinct kinds required')
    return kinds


def _source(url, channel):
    if url == channel['url']:
        return reminders.Source(channel['name']['zh'], url, '')
    return reminders.Source(url.split('/')[2], url, '')


def rule_facts(doc=None):
    """`facts(topic, item) -> reminders.Fact | None` from the booking rules: `booking` and `closed` values of the rule
    whose name or alias equals the item's place name (zh first, then en); None when no rule matches or, for `closed`,
    the rule does not state its closed weekdays. No `last_service` card exists yet (A-3 #2847, data source #2982): that
    topic is None, so a late transit leg is a `last_service` record saying "not verified", never a time."""
    doc = attraction.load_rules() if doc is None else doc
    index = {}
    for rule in doc['rules']:
        for name in (rule['name']['zh'], rule['name']['en'], *rule['aliases']):
            index.setdefault(attraction.normalized(name), rule)

    def fact_for(rule, topic):
        checked = rule['checked_on']
        channel = rule['official_channel']
        # Only the rule's own sources are cited; the official channel is the card's "open official" link, not a source
        # unless the rule lists it.
        sources = tuple(reminders.Source(s.title, s.url, checked)
                        for s in (_source(url, channel) for url in rule['sources']))
        if topic == 'booking':
            values = {'requirement': rule['requirement'], 'window_days': rule['window_days'],
                      'release_time': rule['release_time']}
        else:
            if rule['closed_weekdays'] is None:
                return None
            values = {'closed_weekdays': tuple(_ISO[day] for day in rule['closed_weekdays'])}
        return reminders.Fact(rule['id'], values, sources, attraction.review_due(doc, rule), channel['url'])

    def facts(topic, item):
        if topic not in ('booking', 'closed') or type(item) is not dict:
            return None
        place = item.get('place') if type(item.get('place')) is dict else {}
        for name in (place.get('name_zh'), place.get('name_en')):
            if type(name) is str and attraction.normalized(name) and attraction.normalized(name) in index:
                return fact_for(index[attraction.normalized(name)], topic)
        return None
    return facts


@lru_cache(maxsize=1)
def _bundled_facts():
    return rule_facts()


def register_weather_alerts(app, source):
    """`source.lookup(points) -> {point: tuple[reminders.Alert] | None}` (cj_trip.reminder_weather.WeatherAlerts)."""
    app.state.reminder_weather_alerts = source


def create_local_reminder_app(*, conninfo_path, auth_dir, run_context, max_response_bytes=1_000_000, clock=None,
                              facts=None):
    app = create_app()
    database = LocalDatabase(conninfo_path, run_context=run_context, travel_context=True, needs_context=True)
    register_local_reminder_routes(app, database=database, auth_dir=auth_dir, max_response_bytes=max_response_bytes,
                                   clock=clock, facts=facts)
    return app


def register_local_reminder_routes(app, *, database, auth_dir, max_response_bytes=1_000_000, selected_subjects=None,
                                   clock=None, facts=None, roster_fallback=False):
    """clock: `() -> aware datetime` (tests); facts: a facts callable (tests); both default to the real ones."""
    if (os.environ.get('CJ_ENV') != 'local' or database.run_context is None
            or type(max_response_bytes) is not int or max_response_bytes < 1):
        raise CompositionUnavailable('explicit local reminder read host required')
    resolve = trip_resolver(database, provision=True)
    checker = (account_checker_for(Path(auth_dir), database, selected_subjects=selected_subjects, roster_fallback=True)
               if roster_fallback else account_checker_for(Path(auth_dir), database, selected_subjects=selected_subjects))
    boundary = Boundary(checker, resolve, structured=True, calendar=True, rich=True)
    return _routes(app, boundary, max_response_bytes=max_response_bytes, clock=clock, facts=facts)


def _routes(app, boundary, *, max_response_bytes, clock=None, facts=None):
    """The route over a boundary: `boundary.with_operation(token, encode)` runs `encode(context)` as the token's owner,
    `context.detail(trip_id)` giving that owner's trip or None."""
    now = clock or (lambda: datetime.now(reminders.BEIJING))

    @app.get(PATH)
    async def read(request: Request):
        if not enabled():
            raise HTTPException(status_code=404)  # the same answer as a path that is not registered
        token = _token(request)
        if token is None:
            return _error(request, 401, 'ACCESS_DENIED', 'access', 'failed', 'do_not_retry')
        pairs = list(request.query_params.multi_items())
        query = dict(pairs)
        try:
            if len(query) != len(pairs) or set(query) not in ({'trip_id', 'kinds'},
                                                              {'trip_id', 'kinds', 'version', 'language'}):
                raise ValueError('exact trip and kinds query required')
            if 'version' in query and (query['version'] != VERSION_2
                                       or query['language'] not in reminder_text.LANGUAGES):
                raise ValueError('TRIP-REMINDERS.2 with zh or en required')
            identifier(query['trip_id'])
            kinds = parse_kinds(query['kinds'])
        except ValueError:
            return _error(request, 400, 'INVALID_INPUT', 'input', 'failed', 'do_not_retry')
        if not last_service_enabled():
            kinds = tuple(kind for kind in kinds if kind != 'last_service')

        weather = (getattr(request.app.state, 'reminder_weather_alerts', None)
                   if 'weather_alert' in kinds and weather_enabled() else None)
        moment = now()
        language = query['language'] if 'version' in query and text_enabled() else None
        advice = (getattr(request.app.state, 'reminder_advice', None)
                  if language is not None and model_enabled() else None)
        names = []

        def operation():
            alerts = version = None
            if weather is not None:
                def places(context):
                    trip = context.detail(query['trip_id'])
                    content = None if trip is None else json.loads(trip.content)
                    if content is None or content.get('content_version') not in CONTENT_VERSIONS:
                        return None, ()
                    return trip.version, reminders.weather_points(content, moment)
                version, points = boundary.with_operation(token, places)
                if points:
                    found_alerts = weather.lookup(points)
                    alerts = found_alerts.get

            snapshot = None

            def encode(context):
                nonlocal snapshot
                trip = context.detail(query['trip_id'])
                content = None if trip is None else json.loads(trip.content)
                found = []
                if content is not None and content.get('content_version') in CONTENT_VERSIONS:
                    same = alerts is not None and trip.version == version
                    found = reminders.triggers({'trip_id': trip.trip_id, 'content': content}, facts or _bundled_facts(),
                                               moment, kinds, alerts=alerts if same else None)
                records = [t.record() for t in found]
                version_out = VERSION
                if language is not None:
                    version_out = VERSION_2
                    for record in records:
                        record['text'] = words(record, content, language, moment)
                    if advice is not None:
                        snapshot = trip
                        names[:] = [item_name(content, record['subject']['item_id'], language) for record in records]
                raw = compact(dict(version=version_out, request_id=request.state.request_id, trip_id=query['trip_id'],
                                   trip_version=None if trip is None else trip.version, triggers=records))
                if len(raw) > max_response_bytes:
                    raise Denied('reminder private response exceeds bound')
                return raw
            raw = boundary.with_operation(token, encode)
            if advice is None or not names:
                return raw
            misses = []
            worded = with_model_words(raw, names, advice, language, moment, misses=misses)

            def release(context):
                # Trip equality covers ID, version and original bytes. The final operation also
                # checks admission after serialization, including cache misses and timeouts.
                if context.detail(query['trip_id']) != snapshot:
                    raise Denied('trip changed during reminder lookup')
                return raw if len(worded) > max_response_bytes else worded

            result = boundary.with_operation(token, release)
            # Only a successful release, including its final admission check, authorizes queueing.
            if misses and enabled() and model_enabled():
                enqueue = getattr(request.app.state, 'reminder_advice_enqueue', None)
                if enqueue is not None:
                    enqueue(misses)
            return result

        try:
            return Response(content=await run_in_threadpool(operation), media_type='application/json')
        except Exception:
            return _error(request, 503, 'TRIP_UNAVAILABLE', 'dependency', 'unknown', 'retry_safe_read')

    return app
