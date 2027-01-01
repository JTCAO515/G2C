"""handle_turn: one traveler message through the eight steps (docs/design/lio-harness-interfaces.md §2).

1 load state · 2 safety gate · 3 route · 4 assemble · 5 tool loop · 6 verify · 7 compose · 8 commit and trace.
A turn the new chain does not take yet (planning, or a program intent with no handler) comes back `declined` before
any model call, and the host hands the same message to the old chain unchanged.
"""
import hashlib
import json

from . import VERSION
from . import active_decision as active_decision_module
from . import blocks as blocks_module
from . import visual as visual_module
from .cards import driver_from_evidence, pick_choice_from_decision, save_phrase_hint_from_evidence, steps_from_evidence
from .compose import compose
from .context import assemble
from .facts import collect_cards_and_dropped, collect_domain_grounding
from dataclasses import replace

from .failure import GiveConservative, conservative, conservative_text, decide
from .gate import (card_domains_to_leave_out, fixed_lines, keep_reminder, keep_vouching_reminder,
                   medical_bridge_for_turn, notice_lines, safety_gate, strip_unsafe, strip_vouching, supplement_lines)
from .intents import TABLE_VERSION
from .loop import run_loop
from .policy_source import with_source
from .packs import PACKS
from .prompt import PROMPT_VERSION
from .router import route_intent
from .streaming import (VERIFY_BEFORE_EMIT, block_ready_event, done_event, emit, no_think_admissible,
                        streaming_policy, text_delta_event, turn_risk_level)
from .switch import decision_enabled, kb_verify_enabled, safety_profile_enabled, tiered_qwen_enabled
from .data import EvidenceStore, Reply, TurnResult, pick_localized
from .verify import enforced, trace_entry, verify
from . import trip_edit


def _about_lio(request, state):
    from cj_message.lio_context import greeting_reply, self_description
    text = self_description(request.text, request.locale) or greeting_reply(request.text, request.locale)
    return None if text is None else Reply(text)


BUILT_IN_PROGRAMS = {'about_lio': _about_lio}

# Appended by code when a tool made a driver card that this reply will not carry: the model was told the card would
# appear, so its text may point at it.
NO_DRIVER_CARD = {'zh': '（这次没能附上给司机看的卡片，请直接把目的地的名称和地址拿给司机确认。）',
                  'en': '(I could not attach the driver card this time. Please show the driver the destination’s name '
                        'and address directly.)'}
NO_DRIVER_CARD_I18N = {
    'fr': '(Je n’ai pas pu joindre la fiche chauffeur cette fois-ci. Veuillez montrer directement le nom et '
          'l’adresse de la destination au chauffeur.)',
    'ja': '（今回は運転手に見せる案内を付けられませんでした。目的地の名称と住所を直接運転手に見せて確認してください。）',
    'ru': '(В этот раз не удалось прикрепить подсказку для водителя. Пожалуйста, покажите водителю название и '
          'адрес пункта назначения напрямую.)',
    'es': '(Esta vez no pude adjuntar la guía para el conductor. Muestra directamente al conductor el nombre y '
          'la dirección del destino.)',
    'ko': '(이번에는 기사님께 보여 줄 안내를 첨부하지 못했습니다. 목적지 이름과 주소를 기사님께 직접 보여 주고 확인해 주세요.)',
    'de': '(Die Fahrerkarte konnte diesmal nicht angehängt werden. Zeigen Sie dem Fahrer bitte Namen und '
          'Adresse des Ziels direkt.)',
}


def _trace(request, gate, route):
    packs = [key for key in (route.intent.pack, *route.intent.aux_packs) if key]
    route_trace = dict(intent=route.intent.key, channel=route.intent.channel, by=route.by, missing=list(route.missing),
                       packs={key: PACKS[key].version for key in packs}, step_limit=route.intent.step_limit,
                       effort=route.intent.effort, contract=route.intent.contract)
    if route.posture is not None and decision_enabled():
        route_trace['posture'] = route.posture
    trace = dict(chain=VERSION, prompt=PROMPT_VERSION, intents=TABLE_VERSION, run_id=request.run_id,
                message_id=request.message_id, locale=request.locale,
                gate=dict(risk=gate.risk, keys=list(gate.keys), **({'notice': list(gate.notice)} if gate.notice else {})),
                route=route_trace)
    from ..i18n_locales import pivot_safety_mode
    pivot_mode = pivot_safety_mode()
    if pivot_mode != 'off' and request.locale not in ('zh', 'en'):
        trace['pivot_safety'] = pivot_mode
    return trace


def _finish(ports, request, result):
    if result.handled:
        ports.state.commit(request, result)
    if ports.trace is not None:
        ports.trace.record(result.trace)
    return result


def handle_turn(request, ports, *, disabled_checks=frozenset()):
    state = ports.state.load(request)
    profile = None
    if safety_profile_enabled():
        from .safety_profile import for_turn
        profile = for_turn(request, state)
        # The checks of step 6 get it with the state they already take.
        state = replace(state, safety_profile=profile)
    gate = safety_gate(request, state, profile)
    route = route_intent(request, state, gate, classify=ports.classify, memory_intent=ports.memory_intent,
                         trip_edit=ports.trip_edit,
                         classify_ambiguous=bool(getattr(ports, 'classify_ambiguous', False)),
                         v4_no_legacy_fallback=getattr(ports, 'v4_no_legacy_fallback', None))
    trace = dict(_trace(request, gate, route), stretch=None if state.stretch is None else state.stretch.as_trace())
    visual_in = getattr(request, 'visual_input', None)
    policy = streaming_policy(route, state, gate=gate, visual_input=visual_in)
    risk_level = turn_risk_level(route, state, gate=gate, visual_input=visual_in)
    trace['streaming_policy'] = policy
    trace['risk_level'] = risk_level
    if getattr(state, 'active_decision', None) is not None:
        resolved_active, invalidated_reason = active_decision_module.resolve_active_decision(state, request)
        if invalidated_reason is not None:
            trace['active_decision_invalidated'] = invalidated_reason
            state = replace(state, active_decision=None)
        elif resolved_active is not None:
            trace['active_decision'] = resolved_active.to_trace()
    if getattr(request, 'visual_input', None) is not None:
        trace['visual_input'] = visual_module.visual_trace_entry(request.visual_input)
    if profile is not None:
        # What R-2b and the later checks read: the keys that hold this turn and the file constraints the conversation took back.
        trace['safety_profile'] = dict(keys=list(profile.keys), taken_back=[stated.key for stated in profile.taken_back])
    channel = route.intent.channel
    # #3089 step 1: on its own route, the reviewed lines for what only #3079's patterns found come first.
    noticed = notice_lines(request, gate)
    if noticed:
        trace['notice_lead'] = noticed
    if channel == 'legacy':
        return _finish(ports, request, TurnResult('declined', reason='legacy_intent', trace=dict(trace, outcome='declined')))
    if channel == 'program':
        program = {**BUILT_IN_PROGRAMS, **ports.programs}.get(route.intent.key)
        reply = program(request, state) if program is not None else None
        if reply is None:
            return _finish(ports, request, TurnResult('declined', reason='no_program', trace=dict(trace, outcome='declined')))
        if noticed:
            reply = replace(reply, text='\n\n'.join(part for part in (noticed.strip(), reply.text.strip()) if part))
        reply = _with_blocks(reply, trace=trace)
        _emit_final(ports, reply, policy=policy, outcome='program')
        return _finish(ports, request, TurnResult('reply', reply, trace=dict(trace, outcome='program')))
    if channel == 'fixed_only':
        # No model call. Without a reviewed sentence the traveler still gets an answer, the conservative one.
        lines = fixed_lines(request, gate)
        reply = Reply(lines, conservative=False) if lines else Reply(conservative_text(request, high_risk=True), conservative=True)
        outcome = 'fixed' if lines else 'conservative'
        reply = _with_blocks(reply, trace=trace)
        _emit_final(ports, reply, policy=policy, outcome=outcome)
        return _finish(ports, request, TurnResult('reply', reply, trace=dict(trace, outcome=outcome)))
    lead = fixed_lines(request, gate) if channel == 'fixed' else noticed
    # #2991: the turn that leads with reviewed sentences also carries them, and the numbers in them, as one local_help card.
    # Only a fixed lead (not a notice), only on a host that draws cards; the other turns carry none.
    from .local_help import local_help, show_card
    from .switch import local_help_card_enabled
    help_cards = []
    if ports.shows_cards and channel == 'fixed' and local_help_card_enabled():
        lh_card = show_card(local_help(channel, gate, lead, request.locale))
        if lh_card is not None:
            help_cards.append(lh_card)
    bridge = medical_bridge_for_turn(channel, gate, request.locale)
    if bridge is not None:
        trace['medical_emergency_bridge'] = dict(
            locale=bridge.locale,
            emergency_number=bridge.emergency_number,
            headline=bridge.headline,
            steps=list(bridge.steps),
            review_status=bridge.review_status,
            legally_neutral=bridge.legally_neutral,
            attached_card=bool(ports.shows_cards),
        )
        if ports.shows_cards:
            help_cards.append(bridge.to_show_card())
    help_show = tuple(help_cards)
    without_domains = card_domains_to_leave_out(gate)
    cards, cards_dropped = collect_cards_and_dropped(request, state, route, without_domains=without_domains)
    cards, grounding_result = collect_domain_grounding(request, state, route, cards, without_domains=without_domains)
    domain_kb_text = grounding_result.prompt_text if (grounding_result is not None and grounding_result.prompt_text) else None
    kb_card_hint = None
    if grounding_result is not None:
        from ..kb_harness_bridge import kb_card_projection_hint
        kb_card_hint = kb_card_projection_hint(grounding_result, locale=request.locale)
    # Monotonic risk escalation after real fact cards are injected (Opus §2.3: emission mode follows injected domains).
    post_card_policy = streaming_policy(route, state, gate=gate, cards=cards, visual_input=visual_in)
    if post_card_policy == VERIFY_BEFORE_EMIT:
        policy = VERIFY_BEFORE_EMIT
    risk_level = turn_risk_level(route, state, gate=gate, cards=cards, visual_input=visual_in)
    trace['streaming_policy'] = policy
    trace['risk_level'] = risk_level
    admissible_no_think = no_think_admissible(
        route, state, gate=gate, cards=cards, visual_input=visual_in, locale=request.locale,
    )
    trace['no_think_admissible'] = admissible_no_think
    draft_feasibility = None
    if route.intent.key == 'trip_draft_plan':
        draft_meta = dict(adr='ADR-0014', persisted=False)
        schedule_spec = getattr(state, 'draft_schedule', None)
        if isinstance(schedule_spec, dict) and schedule_spec.get('visits'):
            from .feasibility_adapter import check_draft_feasibility
            draft_feasibility = check_draft_feasibility(
                schedule_spec.get('day_count', 1),
                schedule_spec['visits'],
                schedule_spec.get('transfers', ()),
                start_date=schedule_spec.get('start_date'),
                time_quantum=schedule_spec.get('time_quantum', 60),
                max_seconds=schedule_spec.get('max_seconds', 0.5),
            )
            draft_meta['feasibility'] = draft_feasibility.to_trace()
        trace['trip_draft'] = draft_meta
    from .ports import UNSET_PROSE
    pre_resolved = getattr(ports, 'memory_prose', UNSET_PROSE)
    if pre_resolved is UNSET_PROSE:
        from ..lio_memory_prose import prose_enabled, render_memory_prose
        resolved_prose = None
        if prose_enabled() and state.memory == 'given':
            items = getattr(state, 'memory_items', ())
            if items:
                resolved_prose = render_memory_prose(
                    items,
                    service_prefs=getattr(state, 'service_prefs', None),
                    planning_slots=getattr(state, 'planning_slots', None),
                    today=request.today,
                    locale=request.locale,
                )
    else:
        resolved_prose = pre_resolved
    trip_in_dynamic_tail = bool(getattr(ports, 'trip_in_dynamic_tail', False))
    scope_epoch = getattr(ports, 'scope_epoch', None)
    context = assemble(
        request, state, route, ports.tools.definitions(), cards, safety_lead=bool(lead),
        memory_prose=resolved_prose, draft_feasibility=draft_feasibility,
        trip_in_dynamic_tail=trip_in_dynamic_tail, scope_epoch=scope_epoch,
        domain_kb_text=domain_kb_text, kb_card_hint=kb_card_hint,
    )
    if grounding_result is not None:
        trace['domain_kb'] = grounding_result.to_trace()
    if scope_epoch is not None:
        trace['scope_epoch'] = scope_epoch
    if resolved_prose is not None:
        from ..lio_memory_prose import PROSE_VERSION
        trace['memory_prose'] = dict(
            version=PROSE_VERSION,
            prefix_sha256=resolved_prose.prefix_sha256,
            has_recent=resolved_prose.recent_message is not None,
            sources_count=len(resolved_prose.sources),
        )
    trace.update(
        sections=[dict(number=s.number, name=s.name, chars=len(s.text), private=s.private,
                       sha256=hashlib.sha256(s.text.encode('utf-8', 'surrogatepass')).hexdigest(),
                       text=s.text) for s in context.sections],
        prefix_key=context.prefix_key(), cards=[card.key for card in cards], cards_dropped=list(cards_dropped), calls=[], attempts=[])
    # A repeated or unlisted allergy still matters even when the host will show no card.
    from cj_message.lio_safety import no_guarantee_enabled
    from ..lio_allergy_offer import active_allergy
    protect = no_guarantee_enabled() and active_allergy(request, state)
    from cj_agent.lio_thinking import no_think_enabled
    no_think_on = admissible_no_think and no_think_enabled()
    attempt, effort, ran, failed, found, sources = 0, None, [], [], [], []
    evidence_store = EvidenceStore()
    if grounding_result is not None:
        from ..kb_harness_bridge import build_kb_evidence_records
        evidence_store.record_kb_grounding(
            grounding_result,
            records=build_kb_evidence_records(grounding_result, locale=request.locale, as_of=request.today),
        )
    if getattr(request, 'visual_input', None) is not None:
        visual_module.record_visual_evidence(request.visual_input, evidence_store)
    made = ()  # the cards tools made in this turn (make_show_card): a retry does not make them again
    pending_phrase_hint = None
    while True:
        step_no_think = bool(no_think_on and attempt == 0)
        routed_model = None
        if tiered_qwen_enabled():
            from ..kb_model_router import select_tiered_qwen_model
            routing_decision = select_tiered_qwen_model(
                request, state, route,
                grounding=grounding_result, attempt=attempt, risk_level=risk_level, gate=gate,
            )
            routed_model = routing_decision.model_id
            routing_trace = trace.setdefault('model_routing', {'enabled': True, 'decisions': []})
            routing_trace['selected_model'] = routing_decision.model_id
            routing_trace['tier'] = routing_decision.tier
            routing_trace['reason'] = routing_decision.reason
            routing_trace['decisions'].append(routing_decision.to_trace())
        draft = run_loop(context, route, ports, request, state, effort=effort, no_think=step_no_think,
                         model_id=routed_model,
                         calls=trace['calls'], ran=ran,
                         failed=failed, found=found, evidence_store=evidence_store)
        last_model_call = next((c for c in reversed(trace['calls']) if c.get('kind') == 'model'), None)
        trace['thinking_mode'] = (
            last_model_call['thinking_mode']
            if last_model_call is not None and last_model_call.get('thinking_mode') is not None
            else ('disabled' if step_no_think else (effort or route.intent.effort))
        )
        # Tasting advice is out before anything weighs the draft (the checks, the retry feedback, the conservative tiers).
        stripped = strip_unsafe(draft.text, request, gate, active_allergy=protect)
        if stripped != draft.text:
            trace['tasting_stripped'] = True
            draft = replace(draft, text=stripped)
        unvouched = strip_vouching(draft.text, request, gate, active_allergy=protect)
        if unvouched != draft.text:
            trace['guarantee_stripped'] = True
            draft = replace(draft, text=unvouched)
        if trip_edit.applies(route) and draft.finish != 'content_filter':
            # #2644: before the checks, so what they weigh is what the traveler would read.
            settled = trip_edit.settle(draft.text, trace['calls'], request)
            trace['trip_edit'] = trip_edit.outcome(trace['calls'])
            draft = replace(draft, text=settled, finish='stop')
        if draft.show:
            # A retry may remake one kind and not another: the latest of each kind stands.
            kinds = {card.kind for card in draft.show}
            made = (*(card for card in made if card.kind not in kinds), *draft.show)
        if made:
            draft = replace(draft, show=made)
        sources += draft.sources
        results = verify(draft, request, state, route, cards, disabled=disabled_checks)
        problems = enforced(results)
        trace['attempts'].append(dict(steps=draft.steps, finish=draft.finish, tools=list(draft.tool_names),
                                      checks=[trace_entry(result) for result in results]))
        if problems and kb_verify_enabled():
            # RT-18: Resolve deterministic KB fact conflicts via local 8-language structured repair
            # templates with 0 extra LLM retries and 0 qwen4-max escalations.
            from ..kb_verify import repair_deterministic_kb_conflicts
            repaired_text, repaired_codes = repair_deterministic_kb_conflicts(
                draft, request, state, route, cards, problems,
            )
            if repaired_text is not None:
                rechecked_results = verify(
                    replace(draft, text=repaired_text, finish='stop', sources=tuple(sources)),
                    request, state, route, cards, disabled=disabled_checks,
                )
                if not enforced(rechecked_results):
                    draft = replace(draft, text=repaired_text)
                    trace['kb_deterministic_repair'] = list(repaired_codes)
                    trace['attempts'].append(dict(
                        steps=0,
                        finish='local_deterministic_repair',
                        tools=[],
                        checks=[trace_entry(result) for result in rechecked_results],
                        repaired_codes=list(repaired_codes),
                    ))
                    problems = []
        if not problems:
            text, show = draft.text, help_show
            if ports.shows_cards and not lead and not trace.get('tasting_stripped'):
                text, show = with_source(text, cards, request.locale)
                turn_show = list(draft.show)
                if not any(getattr(card, 'kind', None) == 'steps' for card in turn_show):
                    steps_card = steps_from_evidence(draft.evidence, locale=request.locale)
                    if steps_card is not None:
                        turn_show.append(steps_card)
                if decision_enabled():
                    constraints = getattr(state, 'decision_constraints', ()) or ()
                    if (route.posture == 'decide' or route.intent.key == 'trip_compare_decide') and constraints:
                        from .decision import decide_from_evidence
                        outcome = decide_from_evidence(
                            draft.evidence, constraints, as_of=request.today,
                            overlay=getattr(state, 'decision_overlay', None),
                        )
                        trace['decision'] = dict(
                            status=outcome.status,
                            verified_status=outcome.verified_status,
                            discriminating_question=outcome.discriminating_question,
                            fallback=outcome.fallback,
                            stale_keys=list(outcome.stale_keys),
                        )
                        if outcome.status == 'decided' and not any(getattr(c, 'kind', None) == 'pick_choice' for c in turn_show):
                            pick_card = pick_choice_from_decision(outcome)
                            if pick_card is not None:
                                evidence_store.record_verified(outcome.primary_id, outcome.verified_status)
                                turn_show.append(pick_card)
                            ephemeral = active_decision_module.from_decision_outcome(
                                request.text,
                                outcome,
                                linked_itinerary_version=getattr(getattr(state, 'trip', None), 'version', None),
                                trip_date=request.today,
                                baseline_trip_saves=active_decision_module.done_trip_save_count(state),
                            )
                            trace['active_decision'] = ephemeral.to_trace()
                        elif outcome.status in ('indeterminate', 'needs_question'):
                            ephemeral = active_decision_module.from_decision_outcome(
                                request.text,
                                outcome,
                                linked_itinerary_version=getattr(getattr(state, 'trip', None), 'version', None),
                                trip_date=request.today,
                                baseline_trip_saves=active_decision_module.done_trip_save_count(state),
                            )
                            trace['active_decision'] = ephemeral.to_trace()
                            if outcome.status == 'indeterminate':
                                pending_phrase_hint = save_phrase_hint_from_evidence(
                                    draft.evidence, outcome=outcome, phrase_kind='inquiry', locale=request.locale,
                                )
                        elif outcome.status == 'no_match':
                            pending_phrase_hint = save_phrase_hint_from_evidence(
                                draft.evidence, outcome=outcome, phrase_kind='inquiry', locale=request.locale,
                            )
                    if ((request.entry == 'make_show_card' or route.intent.key == 'make_show_card')
                            and route.intent.key != 'trip_edit'
                            and not any(getattr(c, 'kind', None) == 'driver' for c in turn_show)):
                        driver_card = driver_from_evidence(
                            draft.evidence, attached_entity=getattr(request, 'attached_entity', None),
                        )
                        if driver_card is not None:
                            turn_show.append(driver_card)
                visual = getattr(request, 'visual_input', None)
                if visual is not None:
                    if visual.scan_mode == 'shop' and not any(getattr(c, 'kind', None) == 'shop_assist' for c in turn_show):
                        shop_card = visual_module.shop_card_from_visual(
                            visual, evidence_store=evidence_store, locale=request.locale,
                        )
                        if shop_card is not None:
                            turn_show.append(shop_card)
                    elif visual.scan_mode == 'menu' and pending_phrase_hint is None:
                        pending_phrase_hint = visual_module.menu_phrase_hint(visual, locale=request.locale)
                show = (*show, *turn_show)
            elif any(card.kind == 'driver' for card in made) and text.strip():
                text = text.rstrip() + '\n\n' + pick_localized(NO_DRIVER_CARD, NO_DRIVER_CARD_I18N, request.locale)
            reply = compose(text, lead=lead, draft_sources=sources, cards=cards, show=show, trace=trace)
            trace['outcome'] = 'answered' if attempt == 0 else 'answered_after_retry'
            break
        action = decide(attempt, problems, effort=effort or route.intent.effort)
        if isinstance(action, GiveConservative):
            trace['outcome'] = 'conservative'
            if lead and channel == 'fixed':
                # A fixed lead already is the reviewed answer; nothing is added to it.
                reply = compose('', lead=lead, cards=cards, conservative=True, show=help_show, trace=trace)
                trace['conservative_tier'] = 'fixed'
                break

            def recheck(text):
                # Checked against every source of the turn, as the answer will cite them.
                return enforced(verify(replace(draft, text=text, finish='stop', sources=tuple(sources)), request, state,
                                       route, cards, disabled=disabled_checks))

            fallback = conservative(request, state, route, replace(draft, sources=tuple(sources)), problems, cards,
                                    recheck=recheck, shows_cards=ports.shows_cards)
            # A trimmed answer keeps what it is based on (a policy answer cites its rules card); the official tier names
            # the cards' channels. The card and plain tiers state nothing, so they cite nothing.
            cited = cards if fallback.tier in ('trimmed', 'official') else ()
            reply = compose(fallback.text, lead=lead, draft_sources=fallback.sources, cards=cited,
                            conservative=True, show=fallback.cards, trace=trace)
            trace['conservative_tier'] = fallback.tier
            break
        context = context.with_feedback(draft, action.feedback)
        effort = action.effort or effort
        attempt += 1
    text = supplement_lines(reply.text, request, gate)
    if kb_verify_enabled():
        from ..kb_verify import apply_kb_safety_supplements, is_nonclinical_medical_query
        needs_nonclinical = is_nonclinical_medical_query(
            request.text, grounding=grounding_result, gate=gate,
        )
        if grounding_result is not None or needs_nonclinical:
            kb_turn_cities = getattr(grounding_result, 'turn_cities', ()) or ()
            text, kb_supps = apply_kb_safety_supplements(
                text,
                grounding=grounding_result,
                locale=request.locale,
                request_text=request.text,
                turn_cities=kb_turn_cities,
                state_city=getattr(state, 'city', None),
                requires_nonclinical=needs_nonclinical,
            )
            if kb_supps:
                trace['kb_safety_supplements'] = list(kb_supps)
    if trace.get('tasting_stripped'):
        text = keep_reminder(text, request)
    if trace.get('guarantee_stripped'):
        text = keep_vouching_reminder(text, request)
    reply = replace(reply, text=text)
    reply = _with_allergy_card(reply, request, state, ports, gate, lead, trace)
    offer = _allergy_offer(request, state, ports, gate, lead)
    reply = _with_allergy_offer(reply, offer, trace)
    reply = _with_save_phrase_hint(reply, pending_phrase_hint, trace)
    reply = _with_blocks(
        reply,
        evidence_store=evidence_store,
        trace=trace,
        memory_toasts=getattr(state, 'memory_toasts', ()) or (),
        prefer_trip_diff=(route.intent.key in ('trip_edit', 'trip_draft_plan')),
    )
    _emit_final(ports, reply, policy=policy, outcome=trace.get('outcome', 'answered'),
                evidence_store=evidence_store)
    return _finish(ports, request, TurnResult('reply', reply, trace=trace, grounding_bundle=grounding_result))


def _with_blocks(reply, *, evidence_store=None, trace=None, trip_diff=None, inline_actions=(), memory_toasts=(),
                 prefer_trip_diff=False):
    composed = blocks_module.compose(
        reply.text,
        cards=reply.cards,
        trip_diff=trip_diff,
        inline_actions=inline_actions,
        memory_toasts=memory_toasts,
        evidence_store=evidence_store,
        trace=trace,
        prefer_trip_diff=prefer_trip_diff,
    )
    return replace(reply, blocks=composed)


def _emit_final(ports, reply, *, policy, outcome, evidence_store=None):
    if getattr(ports, 'emit_event', None) is None:
        return
    seen = set()
    for block in getattr(reply, 'blocks', ()):
        if getattr(block, 'type', None) == 'text':
            continue
        evt = block_ready_event(block, evidence_store=evidence_store)
        if evt is None:
            continue
        key = json.dumps(evt.payload['block'], ensure_ascii=False, sort_keys=True)
        if key not in seen:
            seen.add(key)
            emit(ports, evt)
    if reply.text:
        emit(ports, text_delta_event(reply.text))
    emit(ports, done_event(outcome, policy=policy, conservative=reply.conservative))


def _with_allergy_card(reply, request, state, ports, gate, lead, trace):
    """#3326: the fixed show-the-staff card, after everything else is settled. Not on a turn that leads with reviewed
    safety lines or is turned down, and not beside another ask card."""
    from .cards import MAX_CARDS
    from .switch import allergy_card_enabled, allergy_offer_enabled
    if not allergy_card_enabled() or not ports.shows_cards or lead or gate.risk is not None or gate.notice:
        return reply
    if allergy_offer_enabled():
        return reply  # the traveler makes the card (旅客确认式): the offer wins, never both
    # The staff card beside a body text that still vouches for a dish says two things at once: the card is made only while
    # the warning sentences that take such vouching out are on too (#3326 review P2-2).
    from cj_message.lio_safety import no_guarantee_enabled
    if not no_guarantee_enabled():
        return reply
    if len(reply.cards) >= MAX_CARDS or any(card.kind == 'ask' for card in reply.cards):
        return reply
    from ..lio_allergy_card import card as allergy_card
    card = allergy_card(request, state)
    if card is None:
        return reply
    trace['allergy_card'] = True
    return replace(reply, cards=(*reply.cards, card))


def _allergy_offer(request, state, ports, gate, lead):
    """#3326: decide from traveler input alone, without changing the route or the safety profile."""
    from .switch import allergy_offer_enabled
    if not allergy_offer_enabled() or not ports.shows_cards or lead or gate.risk is not None or gate.notice:
        return None
    from cj_message.lio_safety import no_guarantee_enabled
    if not no_guarantee_enabled():
        return None
    from ..lio_allergy_offer import offer
    return offer(request, state)


def _with_allergy_offer(reply, card, trace):
    """Attach last, never on a provider refusal (including a retry) or beside an ask card."""
    from .cards import MAX_CARDS
    if card is None or any(call.get('kind') == 'model' and call.get('finish') == 'content_filter'
                           for call in trace.get('calls', ())):
        return reply
    if len(reply.cards) >= MAX_CARDS or any(existing.kind in ('allergy_offer', 'ask') for existing in reply.cards):
        return reply
    trace['allergy_offer'] = True
    return replace(reply, cards=(*reply.cards, card))


def _with_save_phrase_hint(reply, card, trace):
    """Attach a low-priority save_phrase_hint last: never beside `ask`, never on a provider refusal."""
    from .cards import MAX_CARDS
    if card is None or any(call.get('kind') == 'model' and call.get('finish') == 'content_filter'
                           for call in trace.get('calls', ())):
        return reply
    if len(reply.cards) >= MAX_CARDS or any(existing.kind in ('ask', 'save_phrase_hint') for existing in reply.cards):
        return reply
    trace['save_phrase_hint'] = True
    return replace(reply, cards=(*reply.cards, card))
