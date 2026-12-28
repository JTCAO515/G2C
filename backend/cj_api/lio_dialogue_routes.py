"""User-facing send and polling routes over the original dialogue service."""
import json
import re

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from cj_message.demo_dialogue import LIO_CHAT_PATTERN, LIO_VERSION, LIO_VERSION_V2, LIO_VERSION_V3, message_id
from cj_message.domain import InvalidInput, unique_fields
from cj_message.lio_context import FOLLOWUPS_EFFECT, LAYOUT_EFFECT, SOURCE_EFFECT, TOOL_EFFECT, UNSETTLED_VISIBLE_ANSWER, UNSAVED_PLAN_ANSWER, answer_locale, display_answer, self_description
from cj_message.lio_plan_needs import BOUND_EFFECT, EDIT_BOUND_EFFECT
from cj_run.core import Binding
from cj_agent.run_timing import accepted
from cj_run.display_snapshot import SnapshotTooLarge

from cj_message.lio_followups import VERSION as FOLLOWUPS_VERSION, wire_followups
from cj_message import lio_cards, lio_entities, lio_muted_reminders, lio_rich_receipt
from cj_message.lio_memory_save_proof import EFFECT as SAVE_UNPROVED_EFFECT, without_unproved
from .lio_memory_prompt import PROMPT_EFFECT
from cj_memory.titles import USED_EFFECT, parse_used
from cj_message.lio_entities import ENTITIES_EFFECT

from .lio_itinerary_preview import ITINERARY_PREVIEW_VERSION, read_itinerary_preview
from .lio_v4.answer_block_v2 import (
    ANSWER_BLOCK_V2_EFFECT_PREFIX,
    ANSWER_BLOCK_V2_SCHEMA_VERSION,
    MAX_ANSWER_BLOCK_V2_BYTES,
    decode_answer_block_v2_effect,
)
from .lio_weather import CITY_EFFECT,reference as city_weather_reference
from .lio_harness import cards as harness_cards
from .history_routes import _query
from .message_routes import BodyError, _read_body, _token, message_failure
from cj_message.auth_boundary import UserBusy


TIMELINE_VERSION = 'LIO-timeline.1'
RECEIPT_VERSION = 'LIO-message-receipt.1'
BEIJING_PUBLIC_FORECAST = 'https://www.weather.com.cn/weather/101010100.shtml'
RICH_VERSION = 'LIO-answer-rich.1'   # #1984; `accepts` takes exactly one of FOLLOWUPS_VERSION, RICH_VERSION, RICH_2_VERSION
# #2836: rich.1 plus `rich.show`, the new chain's catalogue cards (contracts/message/LIO-ANSWER-RICH-V2.md); v2 timeline only
RICH_2_VERSION = 'LIO-answer-rich.2'
# Build 109 WS-3: closed AnswerBlock.v2 rich block protocol on v2 timeline (backward compatible with rich.2).
ANSWER_BLOCK_V2_VERSION = ANSWER_BLOCK_V2_SCHEMA_VERSION
RICH_DECLARED = ('rich', 'rich2', 'answer_block_v2')   # the internal names of the rich declarations
SHOW_EFFECT = harness_cards.PREFIX   # 'lio_show:', written by the new chain's host (lio_harness_host)
ANSWER_BLOCK_V2_EFFECT = ANSWER_BLOCK_V2_EFFECT_PREFIX   # 'lio_answer_block_v2:'
MAX_RICH_BYTES = 16384
RECEIPT_EFFECT = 'lio_trip_receipt:'   # written by the trip side (T-1); this module only reads it


def _json(value, status=200):
    return JSONResponse(value, status_code=status, headers={'Cache-Control': 'no-store'})


def _busy_user(retry_after=5):
    """#2196 per-traveler limit: same 'busy' contract as the API admission limit (deploy/hk/admission.py)."""
    response = _json({'failure': 'busy', 'retry_after': retry_after, 'busy': 'user'}, 503)
    response.headers['Retry-After'] = str(retry_after)
    response.headers['X-G2C-Busy'] = 'user'
    response.headers['Cache-Control'] = 'no-store'
    return response


def _failure(status):
    return _json({'failure': 'quota' if status == 429 else 'unavailable'}, status)


WEATHER_REF_TITLE_I18N = {
    'fr': 'Weather China · Prévisions actuelles pour {name} (référence)',
    'ja': '中国天気網・{name}の現在の予報（参考）',
    'ru': 'Weather China · Текущий прогноз: {name} (справка)',
    'es': 'Weather China · Pronóstico actual de {name} (referencia)',
    'ko': '중국기상망 · {name} 현재 예보(참고)',
    'de': 'Weather China · Aktuelle Vorhersage für {name} (Referenz)',
}


def _message_locale(text, stored_locale):
    """Detect across 7 scripts when CJ_I18N_7LANG is on; byte-identical answer_locale() when off."""
    from .i18n_locales import i18n_7lang_enabled
    if not i18n_7lang_enabled():
        return answer_locale(text, stored_locale)
    from cj_message.lio_locale_detect import detect_locale
    return detect_locale(text, preferred_language=stored_locale)


def _weather_ref_title(name, locale):
    from .i18n_locales import i18n_7lang_enabled, normalize_locale
    if not i18n_7lang_enabled():
        return ('中国天气网 · ' + name + '当前预报（参考）' if locale == 'zh'
                else 'Weather China · Current ' + name + ' forecast (reference)')
    code = normalize_locale(locale)
    if code == 'zh':
        return '中国天气网 · ' + name + '当前预报（参考）'
    template = WEATHER_REF_TITLE_I18N.get(code)
    return template.format(name=name) if template else 'Weather China · Current ' + name + ' forecast (reference)'


def _send_locale_allowed(raw):
    """Gate send body `locale` against enabled_locales() when on, or DEFAULT_LOCALES when off.

    Uses strict duplicate-key rejection matching `DialogueMessage.parse` (`unique_fields`).
    Never mutates `raw` (preserves input_sha256). Non-JSON or missing `locale` passes through so
    the boundary's own validation produces its exact 400 response.
    """
    from .i18n_locales import DEFAULT_LOCALES, enabled_locales, i18n_7lang_enabled
    try:
        payload = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_fields)
    except InvalidInput:
        return False
    except (UnicodeError, ValueError):
        return True
    if type(payload) is not dict or 'locale' not in payload:
        return True
    allowed = enabled_locales() if i18n_7lang_enabled() else DEFAULT_LOCALES
    return payload['locale'] in allowed


def _receive_lio_i18n(selected, token, raw, *, prepare_scope, version, muted):
    """Enforce enabled_locales() after auth/admission when CJ_I18N_7LANG=on.

    Keeps auth failures returning 401/403 ahead of locale validation and rejects unsupported or
    duplicate-key payloads before delegating to `receive_lio` (whose `DialogueMessage.parse()`
    accepts the same `enabled_locales()` when CJ_I18N_7LANG=on, coordinated with migration 0077).
    """
    service_fn = getattr(selected, '_service', None)
    if callable(service_fn):
        service_fn(token)
    if not _send_locale_allowed(raw):
        raise InvalidInput('unsupported dialogue locale')
    return selected.receive_lio(token, raw, prepare_scope=prepare_scope,
                                version=version, **({'muted': muted} if muted else {}))


def _message(item, state, *, expired=False, trip=None, memory=None, identity=True, declared=False, receipt=None, prompt_open=None, used_titles=None):
    failure = None
    locale = _message_locale(item.text, item.locale)
    if trip is not None:
        status = 'completed'
    elif expired:
        status, failure = 'failed', 'unavailable'
    elif state is None or state.status == 'queued':
        status = 'sending'
    elif state.status == 'running':
        status = 'answering'
    elif state.status == 'unknown' and UNSETTLED_VISIBLE_ANSWER in state.effects and state.text.strip():
        status = 'completed'
    elif state.status == 'completed' and (state.draft_outcome is None or
            UNSAVED_PLAN_ANSWER in state.effects and state.text.strip()):
        status = 'completed'
    else:
        status = 'failed'
        failure = ('quota' if state.budget_exhausted_stage != 'none'
                   else 'unavailable')
    sources = []
    layout = None
    followups = None
    entities = None
    cards = None
    prompt = False
    used = None
    amap_weather = False
    weather_city = None
    activity = None
    show = None
    answer_block_v2 = None
    unproved_saves = None
    if state is not None:
        for effect in state.effects:
            if effect.startswith(SOURCE_EFFECT):
                citation = json.loads(effect.removeprefix(SOURCE_EFFECT))
                sources.append(dict(title=citation['title'], url=citation['url'],
                                    observed_at=citation['observed_at']))
                amap_weather |= citation['title'] in ('高德天气', 'Amap Weather') and citation['url'] is None
            elif effect.startswith(LAYOUT_EFFECT):
                layout = effect.removeprefix(LAYOUT_EFFECT)
            elif effect.startswith(USED_EFFECT):
                used = effect
            elif effect == PROMPT_EFFECT:
                prompt = True
            elif effect.startswith(SAVE_UNPROVED_EFFECT):
                unproved_saves = effect
            elif effect.startswith(SHOW_EFFECT):
                show = effect   # the last one counts (LIO-answer-rich.2)
            elif effect.startswith(ANSWER_BLOCK_V2_EFFECT):
                answer_block_v2 = effect   # the last one counts (AnswerBlock.v2)
            elif effect.startswith(lio_cards.CARDS_EFFECT):
                cards = effect
            elif effect.startswith(ENTITIES_EFFECT):
                entities = effect   # the last one counts
            elif effect.startswith(FOLLOWUPS_EFFECT):
                try:
                    followups = wire_followups(json.loads(effect.removeprefix(FOLLOWUPS_EFFECT)))
                except ValueError:
                    followups = None
            elif effect.startswith(CITY_EFFECT):
                weather_city = json.loads(effect.removeprefix(CITY_EFFECT))
            elif status == 'answering' and effect.startswith(TOOL_EFFECT):
                activity = json.loads(effect.removeprefix(TOOL_EFFECT))['activity']
    if amap_weather:
        # Records predating CITY_EFFECT came from the frozen Beijing-only
        # weather producer. New nationwide calls always carry an exact city.
        url = BEIJING_PUBLIC_FORECAST if weather_city is None else city_weather_reference(weather_city['adcode'])
        if url is not None:
            name = ('北京' if locale == 'zh' else 'Beijing') if weather_city is None else weather_city['name']
            title = _weather_ref_title(name, locale)
            sources.append(dict(title=title,url=url,observed_at=None))
    # Failed streams can leave provisional text in the original RUN. Keep
    # those bytes for diagnosis without returning them as a terminal answer.
    # A pronoun could refer to the itinerary even if this poll did not ask for the receipt.
    answer = ''
    if state is not None and status != 'failed':
        trip_evidence = trip is not None or receipt is not None or any(
            e in (BOUND_EFFECT, EDIT_BOUND_EFFECT) or e.startswith(RECEIPT_EFFECT) for e in state.effects)
        # The save-proof verdict numbers the RUN's own sentences, so it applies to the original text first.
        spoken = state.text
        if unproved_saves is not None:
            spoken = without_unproved(spoken, unproved_saves, locale == 'zh', question=item.text)
        answer = display_answer(spoken, locale, question=item.text, trip_evidence=trip_evidence)
    if identity and status == 'completed' and answer is not None:
        introduction = self_description(item.text, locale)
        if introduction is not None:
            answer = introduction
    if answer is None:
        if status == 'completed' and trip is None:
            status, failure = 'failed', 'unavailable'
        answer = ''
    row = dict(message_id=item.message_id, text=item.text, answer=answer, status=status,
               failure=failure, activity=activity, sources=sources, trip=trip, memory=memory)
    if declared == 'plan-memory':
        # #2100: a v3 calendar row of a poll that declared LIO-answer-rich.1 carries `rich` with `memory.used` and nothing else
        # (no layout, no followups, no entities, cards, receipt or prompt). The row is exactly the undeclared row otherwise.
        if status == 'completed' and used is not None and used_titles is not None:
            rich = _rich(answer, None, None, None, used=(used, used_titles))
            if rich is not None:
                row['rich'] = rich
    elif declared:
        # W2-1 (#1727), only for a poll that declared LIO-answer-followups.1. The layout is committed
        # before an answer's first text, so any row with text or a final status carries the same value.
        layout = layout if layout in ('split', 'single') else 'single'
        if answer or status in ('completed', 'failed'):
            row['layout'] = layout
        if status == 'completed' and answer and followups is not None and trip is None and layout == 'split':
            row['followups'] = followups
        if declared in RICH_DECLARED and status in ('completed', 'failed'):
            # Entities and cards need a finished answer; the save receipt also rides a failed row, because a save
            # that committed before the answer failed still needs its undo (contract).
            finished = status == 'completed' and bool(answer)
            rich_version = (
                ANSWER_BLOCK_V2_VERSION if declared == 'answer_block_v2'
                else RICH_2_VERSION if declared == 'rich2'
                else RICH_VERSION
            )
            rich = _rich(answer, entities if finished else None, cards if finished and trip is None else None, receipt,
                         prompt=prompt_open if finished and prompt else None,
                         used=(used, used_titles) if finished and used is not None and used_titles is not None else None,
                         show=show if declared in ('rich2', 'answer_block_v2') and finished and trip is None else None,
                         answer_block_v2=answer_block_v2 if declared == 'answer_block_v2' and status == 'completed' else None,
                         locale=locale,
                         version=rich_version)
            if rich is not None:
                row['rich'] = rich
                # The one difference from the followups.1 row: a taxi card replaces the taxi button.
                if any(card['type'] == 'taxi' for card in rich.get('cards', ())) and 'followups' in row:
                    kept = [a for a in row['followups'].get('actions', ()) if a.get('tool') != 'taxi']
                    body = {k: v for k, v in row['followups'].items() if k != 'actions'}
                    if kept:
                        body['actions'] = kept
                    if 'actions' in body or 'chips' in body:
                        row['followups'] = body
                    else:
                        del row['followups']
    return row


def _rich(answer, entities, cards=None, receipt=None, prompt=None, used=None, show=None, answer_block_v2=None, locale='zh', version=RICH_VERSION):
    """`rich` for a row of a poll that declared LIO-answer-rich.1, .2 or AnswerBlock.v2 (`version`), or None.
    Every part fails alone and quietly: a bad or missing part is left out, `rich` never fails the page."""
    try:
        validated_v2 = (
            decode_answer_block_v2_effect(answer_block_v2, locale=locale, degrade_expired=True)
            if answer_block_v2 is not None and version == ANSWER_BLOCK_V2_VERSION
            else None
        )
        rich_switch_on = lio_entities.rich_enabled()
        if not rich_switch_on and validated_v2 is None:
            return None   # off: a rich declaration reads exactly like followups.1, not a 400
        value = {}
        if rich_switch_on:
            if entities is not None:
                rows = lio_entities.wire(entities, answer, lio_entities.approved_ids().__contains__)
                if rows:
                    value['entities'] = rows
            if cards is not None:
                rows = lio_cards.wire(cards)
                if rows:
                    value['cards'] = rows
            memory = {}
            if prompt is not None and prompt():   # only after the rich switch said yes: no extra read while it is off
                memory['prompt'] = 'consent'
            if used is not None:
                parsed = parse_used(used[0])
                titles = used[1](parsed[0]) if parsed is not None else {}
                rows = [dict(item_id=i, title=titles[i]) for i in (parsed[0] if parsed else [])
                        if type(titles.get(i)) is str and 0 < len(titles[i]) <= 40 and '\n' not in titles[i]]
                if rows:
                    # the traveler may have taken some back since: the count never claims more than is still shown
                    memory['used'] = rows
                    memory['used_total'] = len(rows) if len(rows) < len(parsed[0]) else max(parsed[1], len(rows))
            if memory:
                value['memory'] = memory
            if receipt is not None:
                checked = lio_rich_receipt.wire(receipt)
                if checked is not None:
                    value['trip_receipt'] = checked
            if show is not None:
                # rich.2 / AnswerBlock.v2 only: every card is checked again by this read's catalogue.
                checked = harness_cards.wire(show)
                if checked is not None:
                    value['show'] = checked
        if validated_v2 is not None:
            value['answer_block_v2'] = validated_v2
        if not value:
            return None
        value = dict(version=version, **value)
        budget = MAX_ANSWER_BLOCK_V2_BYTES if validated_v2 is not None else MAX_RICH_BYTES
        for part in ('entities', 'cards', 'show'):   # the drop order of the contract: entities, cards, show; never the receipt
            if len(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8')) <= budget:
                break
            value.pop(part, None)
        if len(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8')) > budget:
            value.pop('answer_block_v2', None)
        return value if len(value) > 1 else None
    except Exception:
        return None


def _used_titles(memory_cards, context):
    """A lookup of the titles of the memories a row used, run only for a row that carries the used effect; any failure
    is no titles. One read per row at most (three ids)."""
    allowed = []

    def lookup(item_ids):
        try:
            titles = getattr(memory_cards, 'used_titles', None)
            if titles is None:
                return {}
            if not allowed:   # the consent state is read once for the whole page
                allowed.append(bool(memory_cards.used_allowed(context.scope)))
            return titles(context.scope, item_ids, checked=True) if allowed[0] else {}
        except Exception:
            return {}
    return lookup


def _prompt_open(memory_cards, context):
    """A check, run only for a row that carries the prompt marker, that the account still has no consent record and
    the consent switch is on: the prompt is a hint to ask once, never consent, and it is not sent to an account that chose."""
    memo = []

    def check():
        if not memo:   # one read for the whole page
            from .lio_memory_consent import consent_required
            from .lio_memory_prompt import never_chosen
            from .signin_pool_memory import memory_off
            # #3019: never to a formal sign-in pool account while CJ_SIGNIN_POOL_MEMORY_OFF is on (it could not grant).
            memo.append(consent_required() and not memory_off(context.scope)
                        and never_chosen(getattr(memory_cards, 'consent', None), context.scope))
        return memo[0]
    return check


def _receipt(reader, context, binding, state):
    """The trip side's receipt for one RUN (T-1, `cj_api.lio_trip_receipt.read`), only when the RUN wrote a receipt effect
    and the poll declared rich; any failure of the reader leaves the receipt out and never fails the page."""
    if reader is None or state is None or state.status not in ('completed', 'failed', 'unknown') \
            or not any(e.startswith(RECEIPT_EFFECT) for e in state.effects):
        return None
    try:
        if not lio_entities.rich_enabled():
            return None   # off: no extra database read (contract R-1)
        return reader(context.scope, binding.run_id, state.effects)
    except Exception:
        return None


def _leased_read(read, *args):
    """Run one synchronous Lio read inside the account-retirement read lease when the host opted this request in.

    Without the host's permission (the default, and every composition other than the HK app with CJ_LIO_READ_LEASE=1)
    this is a plain call. With it, every admission check of this read still SELECTs the current retirement state, but
    through one leased connection instead of a new connection per check (local_account_admission_v2).
    """
    from .local_account_admission_v2 import retirement_read_operation
    with retirement_read_operation(purpose='lio_read'):
        return read(*args)


def _timeline(boundary, resolve_runs, trip_cards, memory_cards, token, conversation_id, before, multiple=False,calendar=False,declared=False,receipt_reader=None):
    def compose(context, page, bindings, snapshots):
        messages = []
        page_reader = getattr(memory_cards, 'present', None)
        present = (page_reader(context, token) if page_reader is not None and page.messages
                   and any(state is not None and state.status == 'completed' for state, _ in snapshots) else None)
        if page.messages:
            for item, binding, (state, expired) in zip(page.messages, bindings, snapshots, strict=True):
                trip = None
                if state is not None:
                    if calendar:
                        # Pure read-only effect marker matching local_lio_calendar.DATE_ATTEMPT (zero legacy import).
                        date_attempt_effect = 'lio_calendar_date_attempt'
                        if EDIT_BOUND_EFFECT in state.effects or BOUND_EFFECT in state.effects:
                            trip=trip_cards.read(token,binding,edit=EDIT_BOUND_EFFECT in state.effects,
                                                 protocol=item.protocol,conversion=date_attempt_effect in state.effects)
                    elif EDIT_BOUND_EFFECT in state.effects:
                        trip = trip_cards.read(token, binding, edit=True)
                    elif BOUND_EFFECT in state.effects:
                        trip = trip_cards.read(token, binding)
                memory = (memory_cards.project(context, token, item.message_id, binding.run_id)
                          if memory_cards is not None and state is not None and state.status == 'completed'
                          and (present is None or item.message_id in present) else None)
                messages.append(_message(item, state, expired=expired, trip=trip, memory=memory, declared=declared,
                                         receipt=_receipt(receipt_reader, context, binding, state) if declared in RICH_DECLARED else None,
                                         prompt_open=_prompt_open(memory_cards, context) if declared in RICH_DECLARED else None,
                                         used_titles=_used_titles(memory_cards, context) if declared in (*RICH_DECLARED, 'plan-memory') else None))
        version = 'LIO-timeline.3' if calendar else 'LIO-timeline.2' if multiple else TIMELINE_VERSION
        response = _json(dict(version=version, conversation_id=page.conversation_id,
                              messages=messages, next_before=page.next_before))
        if len(response.body) > 4_500_000:
            raise SnapshotTooLarge('Lio timeline exceeds response bound')
        if context.lio_timeline(conversation_id, before, multiple=multiple) != page:
            return _failure(503)
        return response

    def project(context):
        page = context.lio_timeline(conversation_id, before, multiple=multiple)
        if not calendar and page.requires_new_lio:
            raise InvalidInput('calendar conversation requires its selected reader')
        # An empty page never needed a MESSAGE owner row. Keep that path and
        # its final page/AUTH checks; existing originals get one protected frame.
        if not page.messages:
            return compose(context, page, (), ())
        bindings = [Binding(context.scope, page.conversation_id, page.generation,
                            item.message_id, item.run_id, item.sequence) for item in page.messages]
        snapshots = resolve_runs(context.scope).lio_timeline(bindings)
        # Classify and compose from the same snapshots: a pending-only page
        # must not gain an M lock, or later slip into an unlocked Memory read.
        requires_original = memory_cards is not None and any(
            state is not None and state.status == 'completed' for state, _ in snapshots)
        if requires_original:
            return context.with_lio_timeline_projection(lambda: compose(context, page, bindings, snapshots))
        return compose(context, page, bindings, snapshots)

    return boundary.with_history_context(token, project)


def _itinerary_preview(boundary, resolve_runs, token, conversation_id, mid):
    def read(context):
        original = context.query_lio_message(mid)
        if original is None or original.receipt.conversation_id != conversation_id:
            return _failure(404)
        receipt = original.receipt
        binding = Binding(context.scope, conversation_id, receipt.generation, mid, receipt.run_id, receipt.sequence)
        (state, expired), = resolve_runs(context.scope).lio_timeline([binding])
        text = json.loads(original.raw)['text']
        locale = _message_locale(text, 'en')
        preview = (read_itinerary_preview(state, locale)
                   if not expired and self_description(text, locale) is None else None)
        current = context.query_lio_receipt(mid)
        if current is None or (current.conversation_id, current.run_id) != (conversation_id, receipt.run_id):
            return _failure(503)
        if current.requires_exploration or current.requires_new_lio:
            return _failure(400)
        return _json(dict(version=ITINERARY_PREVIEW_VERSION, conversation_id=conversation_id,
                          message_id=mid, preview=preview))

    return boundary.with_history_context(token, read)


def register_lio_dialogue_routes(app, boundary, resolve_runs, trip_cards, *, prepare_scope, memory_cards=None,calendar_cards=None,calendar_boundary=None,
                                 trip_receipt_reader=None):
    async def send(request, version, receipt_version):
        token = _token(request)
        if token is None:
            return _failure(401)
        if request.scope['query_string']:
            return _failure(400)
        try:
            raw = await _read_body(request, 16384)
            selected = calendar_boundary if version == LIO_VERSION_V3 else boundary
            muted = lio_muted_reminders.from_request(request)
            from .i18n_locales import i18n_7lang_enabled
            if i18n_7lang_enabled():
                receipt = await run_in_threadpool(_receive_lio_i18n, selected, token, raw,
                                                  prepare_scope=prepare_scope, version=version, muted=muted)
            else:
                # Off mode skips _send_locale_allowed entirely to preserve auth -> rate-limit -> parse
                # order and byte-identical 401/403/503/400 responses from origin/main.
                receipt = await run_in_threadpool(selected.receive_lio, token, raw, prepare_scope=prepare_scope,
                                                  version=version, **({'muted': muted} if muted else {}))
        except BodyError as exc:
            return _failure(exc.status)
        except UserBusy:
            return _busy_user()
        except Exception as exc:
            return _failure(message_failure(request, exc, True).status_code)
        accepted(receipt.message_id)
        return _json(dict(version=receipt_version, message_id=receipt.message_id,
                          conversation_id=receipt.conversation_id))

    async def timeline(request, multiple,calendar=False):
        token = _token(request)
        if token is None:
            return _failure(401)
        try:
            params = _query(request, (), ('conversation_id', 'before', 'accepts'))
            # W2-1 (#1727): the v2 conversation timeline takes followups.1, rich.1, (#2836) rich.2, or (Build 109 WS-3) AnswerBlock.v2.
            # #2100: the v3 calendar timeline (the App's plan rows, LIO-message.3/.4) takes rich.1 only, and its rows carry nothing from it
            # but `rich.memory.used`; rich.2 / AnswerBlock.v2 there is a 400.
            if 'accepts' in params and (not multiple or params['accepts'] not in ((RICH_VERSION,) if calendar else (FOLLOWUPS_VERSION, RICH_VERSION, RICH_2_VERSION, ANSWER_BLOCK_V2_VERSION))):
                raise ValueError('unsupported accepts')
            conversation = params.get('conversation_id')
            if conversation is not None and not LIO_CHAT_PATTERN.fullmatch(conversation):
                raise InvalidInput('invalid Lio conversation identifier')
            before = message_id(params['before']) if 'before' in params else None
        except (ValueError, UnicodeError):
            return _failure(400)
        try:
            return await run_in_threadpool(_leased_read, _timeline, calendar_boundary if calendar else boundary, resolve_runs,
                                           calendar_cards if calendar else trip_cards, memory_cards, token,
                                           conversation, before, multiple,calendar,
                                           (('plan-memory' if calendar else 'rich') if params.get('accepts') == RICH_VERSION else
                                            'rich2' if params.get('accepts') == RICH_2_VERSION else
                                            'answer_block_v2' if params.get('accepts') == ANSWER_BLOCK_V2_VERSION else
                                            'accepts' in params),
                                           trip_receipt_reader if not calendar else None)
        except Exception as exc:
            return _failure(message_failure(request, exc, False).status_code)

    @app.post('/v1/lio/messages')
    async def send_default(request: Request):
        return await send(request, LIO_VERSION, RECEIPT_VERSION)

    @app.post('/v2/lio/messages')
    async def send_conversation(request: Request):
        return await send(request, LIO_VERSION_V2, 'LIO-message-receipt.2')

    if calendar_cards is not None:
        @app.post('/v3/lio/messages')
        async def send_calendar(request: Request):
            return await send(request,LIO_VERSION_V3,'LIO-message-receipt.3')

        @app.get('/v3/lio/timeline')
        async def timeline_calendar(request: Request):
            return await timeline(request,True,True)

        @app.get('/v3/lio/messages')
        async def read_calendar_receipt(request: Request):
            return await lookup(request,True)

    @app.get('/v2/lio/messages')
    async def read_original_receipt(request: Request):
        return await lookup(request,False)

    async def lookup(request,calendar):
        token = _token(request)
        if token is None:
            return _failure(401)
        try:
            params = _query(request, ('message_id', 'input_sha256'))
            original_id = message_id(params['message_id'])
            digest = params['input_sha256']
            if re.fullmatch(r'[0-9a-f]{64}', digest) is None:
                raise InvalidInput('invalid original message digest')
        except (ValueError, UnicodeError):
            return _failure(400)
        try:
            selected = calendar_boundary if calendar else boundary
            receipt = await run_in_threadpool(_leased_read, selected.query_lio, token, original_id)
        except Exception as exc:
            return _failure(message_failure(request, exc, False).status_code)
        value = None
        if receipt is not None:
            if receipt.requires_exploration:
                return _failure(400)
            if not calendar and receipt.requires_new_lio:
                return _failure(400)
            if receipt.input_sha256 != digest:
                return _failure(409)
            value = dict(version='LIO-message-receipt.3' if calendar else 'LIO-message-receipt.2', message_id=receipt.message_id,
                         conversation_id=receipt.conversation_id)
        return _json(dict(version='LIO-message-lookup.3' if calendar else 'LIO-message-lookup.2', receipt=value))

    @app.get('/v1/lio/timeline')
    async def timeline_default(request: Request):
        return await timeline(request, False)

    @app.get('/v2/lio/timeline')
    async def timeline_conversation(request: Request):
        return await timeline(request, True)

    @app.get('/v2/lio/itinerary-preview')
    async def itinerary_preview(request: Request):
        token = _token(request)
        if token is None:
            return _failure(401)
        try:
            params = _query(request, ('conversation_id', 'message_id'))
            cid = params['conversation_id']
            if LIO_CHAT_PATTERN.fullmatch(cid) is None:
                raise InvalidInput('invalid Lio conversation identifier')
            mid = message_id(params['message_id'])
        except (ValueError, UnicodeError):
            return _failure(400)
        try:
            return await run_in_threadpool(_itinerary_preview, boundary, resolve_runs, token, cid, mid)
        except Exception as exc:
            return _failure(message_failure(request, exc, False).status_code)
