"""The host side of the new chain's tools (F-3, #2735): one parsed call of `lio_harness.tools` run on the worker's
registered operation, its result shaped for the model and the traveler's sources.

Moved from `lio_harness_host.WorkerTools.call` (#2687) without changing what runs: every lookup goes through
`worker._registered_stream` on the same registration (`tool.place`, `tool.weather`, `tool.fact`, `tool.visitor_fact`),
with the same keys, the same allowance per RUN and RUN-local place labels. What changes is what the model reads when a call
cannot run or finds nothing: it says what to do next and shows a correct call (`lio_harness.tools`).

Metering, authorisation and budget errors are not caught here; they reach the host and the RUN ends as on the old chain.
"""
from contextlib import closing
from dataclasses import dataclass
import hashlib
import json
import logging

from .lio_harness import tools
from .lio_harness.data import DriverCard, DualFormResult, Source, StepsCard, ToolResult
from .lio_harness.switch import tool_enabled

_audit = logging.getLogger('cj_usage.audit')
TOO_MANY_LOOKUPS = ('Too many lookups for one answer; this one was not made. Answer from the results you have and say what '
                    'they do not cover.')
# The currency lookup reuses the travel-information activity: a new activity is a new App wire value (#2735 F3-c).
ACTIVITY = {'place': 'checking_places', 'weather': 'checking_weather', 'fact': 'checking_travel_information',
            'visitor_fact': 'checking_travel_information', 'currency.1': 'checking_travel_information',
            'lookup_fact': 'checking_travel_information', 'transit.1': 'checking_places',
            'search_domain_kb': 'checking_travel_information', 'lookup_local_place': 'checking_places',
            'lookup_audio_guide': 'checking_travel_information'}


@dataclass(frozen=True)
class ToolContext:
    """What one call needs from the host. `run`: the host's RUN record (worker, binding, the counters and `event`);
    `city`: the server-confirmed city or None; `chinese`: the answer's language; `request` and `state`: this turn's;
    `locale`: optional explicit 8-lang locale tag so `query()` and `call()` normalize identically."""
    run: object
    city: object = None
    chinese: bool = False
    request: object = None
    state: object = None
    locale: str | None = None


# What the place lookup says when the provider, not the search, is why nothing came back (cj_place.models.Outcome).
# The lookup returns these as data, not as an error; the model is told not to send the same call again.
_PLACE_FAILED = frozenset(('rate_limited', 'provider_error', 'unknown', 'invalid_response', 'unavailable'))


def _next_step(tool, name, data):
    """Return guidance for an unusable lookup, leaving other results and outcomes unchanged."""
    if name == 'place':
        if data['outcome'] == 'no_results':
            return tools.no_results(tool)
        if data['outcome'] == 'binding_mismatch':
            return tools.BINDING_MISMATCH.get(tool)
        return tools.upstream_failed(tool) if data['outcome'] in _PLACE_FAILED else None
    if name == 'currency.1':
        return None if data['status'] == 'ok' else tools.no_results(tool)
    if name == 'transit.1':
        return None if data['rides'] else tools.TRANSIT_NO_ROUTE
    if name == 'lookup_fact':
        return tools.FACT_NO_CARD if data['content'].get('status') in ('not_found', 'not_covered') else None
    if name == 'search_domain_kb':
        return None if data.get('entries') else tools.no_results(tool)
    if name == 'lookup_local_place':
        return None if data.get('places') else tools.no_results(tool)
    if name == 'lookup_audio_guide':
        return None if data.get('tours') else tools.no_results(tool)
    if not data[{'weather': 'forecasts', 'fact': 'excerpts', 'visitor_fact': 'entries'}[name]]:
        return tools.no_results(tool)
    return None


_POINTS = {'poi_center': 'coordinate', 'entrance': 'entrance_coordinate', 'exit': 'exit_coordinate'}


def _place_result(result, refs, arguments):
    """Only the registered operation uses supplier IDs. Keep the public category for safety_checks."""
    places = []
    for place in result['places']:
        label = f"{place['name_zh'][:60]} ({len(refs) + 1})"
        refs[label] = place
        row = {k: v for k, v in place.items() if k in (
            'provider', 'name', 'name_zh', 'address_zh', 'official_name_en', 'official_address_en',
            'typecode', *_POINTS.values())}
        places.append(dict(row, provider_id=label))

    # The PLACE codec repeats the same bound endpoints in each route, even if only one path was found.
    query = result['query']
    if 'provider_id' in query:
        query = dict(query, provider_id=arguments['provider_id'])
    elif 'origin' in query:
        query = dict(query, origin=dict(query['origin'], provider_id=arguments['origin_provider_id']),
                     destination=dict(query['destination'], provider_id=arguments['destination_provider_id']))
    return dict(result, places=places, query=query, routes=[dict(route, query=query) for route in result['routes']])


def _ctx_locale(ctx):
    req_locale = getattr(ctx.request, 'locale', None)
    raw = req_locale if (isinstance(req_locale, str) and req_locale.strip()) else getattr(ctx, 'locale', None)
    if isinstance(raw, str) and raw.strip():
        from .voice_lens_i18n import normalize_voice_lens_locale
        return normalize_voice_lens_locale(raw)
    return 'zh' if ctx.chinese else 'en'


def _canonical(name, arguments, ctx):
    """Use identical RUN-local bindings for duplicate detection and actual dispatch."""
    from .real_services import canonical_tool
    if name == 'lookup_fact':
        arguments = dict(arguments, locale='zh' if ctx.chinese else 'en')
    elif name in (tools.SEARCH_DOMAIN_KB, tools.LOOKUP_LOCAL_PLACE):
        arguments = dict(arguments, locale=_ctx_locale(ctx))
    elif name == tools.LOOKUP_AUDIO_GUIDE:
        if 'locale' not in arguments:
            arguments = dict(arguments, locale=_ctx_locale(ctx))
    elif name == 'transit_route':
        points = {}
        for end in ('origin', 'destination'):
            place = ctx.run.place_refs[arguments[end + '_provider_id']]
            point = place['coordinate']['value']
            if point is None:
                raise ValueError('place without a point')
            points[end] = dict(provider_id=place['provider_id'], coordinate=point['raw'])
        arguments = points
    elif name == 'place_detail':
        place = ctx.run.place_refs[arguments['provider_id']]
        arguments = dict(provider_id=place['provider_id'])
    elif name == 'place_route':
        arguments = arguments.copy()
        for prefix in ('origin_', 'destination_'):
            place = ctx.run.place_refs[arguments[prefix + 'provider_id']]
            field = _POINTS[arguments[prefix + 'coordinate_role']]
            point = place[field]['value']
            if point is None or point['raw'] != arguments[prefix + 'coordinate']:
                raise ValueError('point not returned for this place')
            # A second label for the same POI cannot resolve contradictory observations of this role.
            for ref in ctx.run.place_refs.values():
                if ref['provider_id'] != place['provider_id'] or field not in ref:
                    continue
                other = ref[field]['value']
                if other is not None and other['raw'] != point['raw']:
                    raise ValueError('conflicting points for this place and role')
            arguments[prefix + 'provider_id'] = place['provider_id']
    return canonical_tool(name, json.dumps(arguments), city=ctx.city)


def _steps_card(rides, destination_zh, chinese):
    """The `steps` card for a complete set of rides, or None when the catalogue would not take it."""
    from .lio_harness.cards import keep
    lines = []
    for ride in rides:
        lines.append(f"在{ride['board']}乘{ride['line']}，到{ride['alight']}下车" if chinese else
                     f"Take {ride['line']} from {ride['board']} to {ride['alight']}")
    last = rides[-1]
    if chinese:
        lines.append((f"从{last['exit']}出站，" if last['exit'] else f"在{last['alight']}下车后，") + f'前往{destination_zh}')
    else:
        lines.append((f"Leave by {last['exit']}" if last['exit'] else f"From {last['alight']}") + f' and walk to {destination_zh}')
    card = StepsCard(tuple(lines), destination_zh)
    return card if keep((card,))[0] else None


def _local(name, arguments, run):
    """The two tools that send nothing anywhere: no registered operation, no metering, no allowance used."""
    if name == tools.ASK_USER:
        return ToolResult(tools.ask_user(arguments['missing']))
    place = run.place_refs.get(arguments['provider_id'])
    if place is None:
        return ToolResult(tools.SHOW_CARD_UNKNOWN_PLACE % tools.example(name), ok=False)
    from .lio_harness.cards import keep
    observed = place.get('address_zh')
    address = observed.get('value') if isinstance(observed, dict) else None
    card = DriverCard(place['name_zh'], address if type(address) is str and address else None)
    if not keep((card,))[0]:
        # An address the card cannot carry is left off; a name it cannot carry means no card.
        card = DriverCard(place['name_zh'])
        if not keep((card,))[0]:
            return ToolResult(tools.SHOW_CARD_NO_ADDRESS, ok=False)
    return ToolResult(tools.SHOW_CARD_MADE, show=(card,))


def build_dual_form(name, registration, body, *, ok=True, sources=(), show=(), sent=True):
    """Wrap a host tool result into a `DualFormResult` keeping full `body` as code-side `evidence` and stripping
    verbose internal metadata from `model_summary` (preserving `provider_id` and coordinates for `place` lookups)."""
    from cj_usage.authorization_budget import canonical
    compact = tools._strip_for_summary(body, keep_coordinates=(registration == 'place'))
    return DualFormResult(
        evidence=body,
        model_summary=canonical(compact).decode(),
        ok=ok,
        sources=sources,
        show=show,
        sent=sent,
    )


def call(name, arguments, ctx, *, dual_form=False):
    """Run the call `name(arguments)`; `arguments` is what `tools.parse` returned for it."""
    from cj_agent.provider import ProviderFailed, ProviderUnknown
    from cj_message.lio_context import LioToolProgress
    from cj_usage.authorization_budget import canonical
    if name in tools.CITY_TOOLS + tools.TRANSIT_NAMES and ctx.city is None:
        return ToolResult(tools.needs_city(name), ok=False)
    if name in tools.OPTIONAL_NAMES + tools.F3_NAMES + tools.TRANSIT_NAMES + tools.KB_NAMES and not tool_enabled(name):
        # Never listed to the model while off; a call made anyway sends nothing and is not metered.
        return ToolResult(tools.unavailable(name), ok=False)
    run = ctx.run
    if name in tools.LOCAL_NAMES:
        return _local(name, arguments, run)
    if name == 'fact' and run.page_unreadable:
        # The page was unreadable earlier in this RUN: nothing is sent, no key is taken (the first, sent call that found it
        # unreadable has its own row, line below).
        return ToolResult(tools.PAGE_UNREADABLE, ok=False, sent=False)
    try:
        registration, arguments_text = _canonical(name, arguments, ctx)
    except (ProviderUnknown, ValueError, KeyError, TypeError, StopIteration):
        return ToolResult(tools.bad_arguments(name, 'its arguments could not be used for this lookup'), ok=False)
    # The old chain's allowance for one RUN, the city lookup included (real_services.MAX_TOOLS_PER_RUN).
    from .lio_harness.loop import MAX_CALLS_PER_TURN
    if run.lookups >= MAX_CALLS_PER_TURN:
        return ToolResult(TOO_MANY_LOOKUPS, ok=False)
    run.lookups += 1
    key = 'tool.' + str(run.model_calls - 1) + '.' + str(run.step_tools)
    run.step_tools += 1
    run.begun += 1
    reference = 'op-' + hashlib.sha256((run.binding.run_id + '\0' + key).encode()).hexdigest()
    argument = (arguments_text, reference, ctx.city) if ctx.city is not None else (arguments_text, reference)
    pieces = []
    try:
        with closing(run.worker._registered_stream(run.binding, key, 'tool.' + registration, argument,
                                                   progress=LioToolProgress(key, ACTIVITY[registration]))) as stream:
            for part in stream:
                if isinstance(part, LioToolProgress):
                    run.event('effect_committed', part.effect())
                else:
                    pieces.append(part)
    except (ProviderUnknown, ProviderFailed) as error:
        run.event('effect_committed', LioToolProgress(key, None).effect())
        _audit.info('LIO_HARNESS_TOOL_FAILED run_id=%s tool=%s error=%s', run.binding.run_id, registration,
                    type(error).__name__)
        return ToolResult(tools.upstream_failed(name), ok=False)
    run.event('effect_committed', LioToolProgress(key, None).effect())
    data = json.loads(''.join(pieces))
    if registration == 'place' and data.get('provider_code') == '10012':
        # As the old chain (#2878): the RUN fails, but not silently; the supplier code and the tool name only, never
        # the key, the request or the traveler's words.
        _audit.warning('LIO_TOOL_PROVIDER_DENIED run_id=%s code=10012 tool=%s', run.binding.run_id, name)
        raise ProviderFailed('place service permission denied; operator action required')
    if registration == 'fact' and data.get('reason') == 'official_page_unavailable':
        # #3317: a failed read, so a failed call: no evidence, no source, and no second request with other dates.
        run.page_unreadable = True
        return ToolResult(tools.PAGE_UNREADABLE, ok=False)
    if registration == 'lookup_fact' and not data['ok']:
        return ToolResult(tools.fact_not_answered(_fact_error_detail(data['content'])), ok=False)
    result, sources = _project(key, registration, data, arguments_text, ctx.chinese)
    if registration == 'place':
        if (name in ('place_detail', 'place_route') and data['outcome'] == 'binding_mismatch'
                and not data['places'] and not data['routes']):
            run.mismatched_place_sources.extend(sources)
        result = _place_result(result, run.place_refs, arguments)
    show = ()
    if registration == 'transit.1' and data['rides']:
        card = _steps_card(data['rides'], run.place_refs[arguments['destination_provider_id']]['name_zh'], ctx.chinese)
        show = () if card is None else (card,)
    body = dict(results=[dict(index=0, name=name, tool=registration, result=result)])
    next_step = _next_step(name, registration, data)
    if next_step is not None:
        body['next_step'] = next_step
    if dual_form:
        return build_dual_form(name, registration, body, ok=True, sources=sources, show=show)
    return ToolResult(canonical(body).decode(), sources=sources, show=show)


def query(name, arguments, ctx):
    """What `call(name, arguments, ctx)` would send, normalised: (registration, canonical arguments as sorted JSON), the
    same value lio_harness_host.WorkerTools.query gives for the model's raw call (#2814 review R-4). Two calls that
    differ only in how the model wrote the same lookup give the same value, so the loop meters them once. None when
    `call` would send nothing: no confirmed city for a city tool, or arguments the codec refuses."""
    from cj_agent.provider import ProviderUnknown
    if name in tools.CITY_TOOLS + tools.TRANSIT_NAMES and ctx.city is None:
        return None
    if name in tools.OPTIONAL_NAMES + tools.F3_NAMES + tools.TRANSIT_NAMES + tools.KB_NAMES and not tool_enabled(name):
        return None
    if name in (tools.ASK_USER, tools.SHOW_CARD):
        return None  # nothing is sent; the loop compares the model's own call
    try:
        registration, sent = _canonical(name, arguments, ctx)
    except (ProviderUnknown, ValueError, KeyError, TypeError, StopIteration):
        return None
    return registration, json.dumps(sent, sort_keys=True, ensure_ascii=False, default=str)


_CURRENCY_FIELDS = ('status', 'source', 'rate_date', 'source_url', 'retrieved_at',
                    'amount', 'from_currency', 'to_currency', 'rate', 'converted', 'note')
_RIDE_FIELDS = ('line', 'board', 'alight', 'exit')


def _fact_error_detail(content):
    """Keep the card lookup's actionable error message and public topic/city lists."""
    detail = content.get('error', 'the call did not fit the topic.')
    extras = []
    for field, label in (('cities', 'Cities'), ('topics', 'Topics')):
        items = content.get(field)
        if isinstance(items, list):
            names = [item for item in items if type(item) is str and item]
            if names:
                extras.append(label + ': ' + ', '.join(names) + '.')
    return ' '.join((detail, *extras))


def _fact_content(content):
    """Project lookup_fact content without internal card keys or unexpected fields."""
    out = {field: content[field] for field in ('status', 'text', 'more') if field in content}
    cards = content.get('cards')
    if isinstance(cards, list):
        out['cards'] = [
            {field: card[field] for field in ('state', 'checked_on', 'text') if field in card}
            for card in cards if isinstance(card, dict)
        ]
    return out


def _project_weather(data, public, chinese, arguments):
    """Project weather evidence with per-day `observed / missing / stale` coverage and separated timestamps."""
    from cj_fact.live_source import evaluate_weather_coverage
    dates = json.loads(arguments)['dates']
    raw_report_time = data.get('reported_at') if 'reported_at' in data else data.get('provider_reporttime')
    fetched_at = data.get('fetched_at') or data.get('retrieved_at')
    cal_tz = data.get('calendar_timezone') or 'Asia/Shanghai'
    evaluated = evaluate_weather_coverage(
        dates['start'],
        dates['end'],
        data['forecasts'],
        provider_reporttime=raw_report_time,
        fetched_at=fetched_at,
        calendar_timezone=cal_tz,
    )
    cov = evaluated['coverage']
    status = evaluated['status']
    reported_at = evaluated['reported_at']
    if status == 'unknown' or not data['forecasts']:
        note = ('目前没有所问日期的预报。' if chinese
                else 'A forecast is not available for the requested dates.')
    elif status == 'partial':
        covered = cov['observed_days'] + cov['stale_days']
        missing_days = cov['missing_days']
        missing_dates = cov['missing_dates']
        if chinese:
            missing_str = '、'.join(missing_dates)
            note = (
                f'这是预报，实际天气可能变化。请求 {cov["requested_days"]} 天仅覆盖 {covered} 天，'
                f'缺失 {missing_days} 天（{missing_str}），请勿将其视为全覆盖预报。'
            )
            if cov['stale_days'] > 0:
                note += f'其中 {cov["stale_days"]} 天预报数据已过时（stale），请以最新官方预报为准。'
        else:
            missing_str = ', '.join(missing_dates)
            plural = 'day' if missing_days == 1 else 'days'
            note = (
                f'This is a forecast. Conditions may change. Covered {covered} of '
                f'{cov["requested_days"]} requested days; missing {missing_days} {plural} ({missing_str}). '
                'Do not treat this as full coverage.'
            )
            if cov['stale_days'] > 0:
                note += f' {cov["stale_days"]} covered day(s) are stale; verify with a fresh official forecast.'
    elif status == 'stale':
        note = (
            '这是已过时（stale）的预报数据，供应商报告时间缺失、超过 24 小时或目标日期已过去，请以最新官方预报为准。'
            if chinese
            else 'This forecast data is stale (supplier report time is missing, over 24 hours old, or covers a past date). Confirm with a fresh official forecast.'
        )
    else:
        note = '这是预报，实际天气可能变化。' if chinese else 'This is a forecast. Conditions may change.'
    return dict(
        forecasts=data['forecasts'],
        status=status,
        report_time=reported_at,
        reported_at=reported_at,
        fetched_at=evaluated['fetched_at'],
        dates=dates,
        day_coverage=evaluated['day_coverage'],
        coverage=cov,
        note=note,
        source=public,
    )


def _project(key, name, data, arguments, chinese):
    """What the model reads and the sources the traveler sees, as RealTools.answer shapes them."""
    from urllib.parse import urlencode
    from .real_services import _lio_tool_result
    if name == 'currency.1':
        if data['status'] != 'ok':
            return dict(status=data['status'], source=data['source'], rate_date=data['rate_date']), ()
        label = ('欧洲央行参考汇率（' + data['rate_date'] + '）' if chinese else
                 'ECB reference rate (' + data['rate_date'] + ')')
        return ({field: data[field] for field in _CURRENCY_FIELDS if field in data},
                (Source(key, label, data['source_url'], data['retrieved_at']),))
    if name == 'transit.1':
        if not data['rides']:
            return dict(rides=[]), ()
        rides = [{field: ride[field] for field in _RIDE_FIELDS if field in ride} for ride in data['rides']]
        return (dict(rides=rides, time_semantics='provider_route_at_query_time'),
                (Source(key, '高德地图公交路线' if chinese else 'Amap transit directions', None, data['retrieved_at']),))
    if name == 'lookup_fact':
        return _fact_content(data['content']), tuple(Source(key + ':' + ref, title, url) for ref, title, url in data['sources'])
    if name == 'search_domain_kb':
        sources = []
        for idx, entry in enumerate(data.get('entries') or ()):
            if entry.get('is_official') and entry.get('official_url'):
                checked = entry.get('checked_on') or ''
                label = (f"{entry.get('title', '')}（{checked}核对）" if (chinese and checked)
                         else (f"{entry.get('title', '')} (checked {checked})" if checked else str(entry.get('title') or 'Official guidance')))
                sources.append(Source(f'{key}:{idx}', label, entry['official_url']))
        return data, tuple(sources)
    if name == 'lookup_local_place':
        sources = []
        for idx, place in enumerate(data.get('places') or ()):
            url = place.get('official_url')
            if isinstance(url, str) and url.startswith('https://'):
                rule = place.get('booking_rule')
                checked = rule.get('checked_on') if isinstance(rule, dict) else ''
                label = str(place.get('title') or place.get('name_zh') or 'Official venue')
                if checked:
                    label = f'{label}（{checked}核对）' if chinese else f'{label} (checked {checked})'
                sources.append(Source(f'{key}:{idx}', label, url))
        return data, tuple(sources)
    if name == 'lookup_audio_guide':
        return data, ()
    if name == 'visitor_fact':
        sources = tuple(Source(key + ':' + entry['id'], ('旅行信息（' + entry['checked_on'] + '核对）' if chinese else
                                                       'Travel guidance (checked ' + entry['checked_on'] + ')'),
                               entry['source_urls'][0]) for entry in data['entries'])
        return dict(data_origin=data['data_origin'], status=data['status'], entries=[
            dict(text=entry['text_zh' if chinese else 'text_en'], source_urls=entry['source_urls'],
                 checked_on=entry['checked_on'], expires_on=entry['expires_on']) for entry in data['entries']]), sources
    public = None
    if name == 'place':
        origin = data.get('source')
        if origin is not None and origin['endpoint']:
            received = origin['received_at']
            title, url = ('高德地图', 'Amap'), None
            if data['routes']:
                route = data['query']
                url = 'https://uri.amap.com/navigation?' + urlencode({
                    'from': route['origin']['coordinate']['raw'], 'to': route['destination']['coordinate']['raw'],
                    'mode': {'walking': 'walk', 'driving': 'car'}[route['mode']], 'callnative': 0})
                title = ('高德地图路线', 'Amap directions')
            elif len(data['places']) == 1 and (point := data['places'][0]['coordinate']['value']) is not None:
                url = 'https://uri.amap.com/marker?' + urlencode({'position': point['raw']})
            public = dict(title=title[0] if chinese else title[1], url=url,
                          observed_at=received['iso8601'] if received is not None else None)
    elif data['source_url']:
        title = {'weather': ('高德天气', 'Amap Weather'), 'fact': ('国家移民管理局', 'National Immigration Administration')}[name]
        observed_at = (data.get('fetched_at') or data.get('retrieved_at')) if name == 'weather' else data['retrieved_at']
        public = dict(title=title[0] if chinese else title[1], url=data['source_url'] if name == 'fact' else None,
                      observed_at=observed_at)
    sources = () if public is None else (Source(key, public['title'], public['url'], public['observed_at']),)
    if name == 'weather':
        return _project_weather(data, public, chinese, arguments), sources
    return _lio_tool_result(name, data, public, chinese, arguments), sources
