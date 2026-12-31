"""The one switch of the new chain (#2657): off unless CJ_LIO_HARNESS is exactly 1 and the account is listed.

Same shape as CJ_LIO_DIALOGUE_HISTORY: CJ_LIO_HARNESS_SUBJECTS_JSON is a JSON list of subjects or exactly `all`.
Any other value is off and leaves an audit code; a mistyped worker.env line never fails an answer.
"""
import json
import logging
import os

SWITCH = 'CJ_LIO_HARNESS'
SUBJECTS = 'CJ_LIO_HARNESS_SUBJECTS_JSON'
# The two safety switches of #2661, read here so every switch of the new chain is in one file. Only '0' or '1'.
DECLINE = 'CJ_LIO_HARNESS_DECLINE'  # the gate may turn a request down with a reviewed sentence
PII_MASK = 'CJ_LIO_HARNESS_PII_MASK'  # document and card numbers are masked before the model sees them
# The conversation's safety profile (#2983, M-3): step 1 builds it, the gate's `safety_profile` key and the tasting
# rewrite follow it. Off, the gate is the allergy_context one of before.
SAFETY_PROFILE = 'CJ_LIO_HARNESS_SAFETY_PROFILE'
# The thinking effort each intent names is sent to the model only while this is 1; off, the provider decides as before.
EFFORT = 'CJ_LIO_HARNESS_EFFORT'
# F3-c (#2735): the model may call convert_currency (ECB reference rates; tool.currency.1, no cost). Off by default; the
# tool is neither listed to the model nor run while this is not exactly 1.
CURRENCY = 'CJ_LIO_HARNESS_CURRENCY'
# F3 (#2735): the model may call lookup_fact (local fact cards), ask_user (no request at all) and make_show_card (a driver
# card filled by code from this turn's place results). Off by default; off, none is listed to the model or run.
F3_TOOLS = 'CJ_LIO_HARNESS_F3_TOOLS'
# #2836 box 4: the model may call transit_route (AMap city transit, metered as a route lookup), and a complete result
# puts a `steps` card under the answer. Off by default; turning it on waits for AMap's written answer on showing transit
# line details (#2739).
TRANSIT_STEPS = 'CJ_LIO_HARNESS_TRANSIT_STEPS'
# #2991: the fixed-lead turn also carries its reviewed sentences and numbers as one `local_help` card. Only '0' or '1';
# off, a fixed turn is byte for byte what it was (no card, no `lio_show:` effect).
LOCAL_HELP_CARD = 'CJ_LIO_HARNESS_LOCAL_HELP_CARD'
# #2644: the turn reads the traveler's journey (trip, trip facts, what changed since the stretch began) into section 4 and
# the updates (cj_api.lio_harness_trip). Read only. Off, no journey table is read and the turn is what it was.
TRIP_READ = 'CJ_LIO_HARNESS_TRIP_READ'
# #2655: retry only a settled but unusable answer. Missing receipts still stop the RUN.
# Only '0' or '1'. Off preserves the existing provider behavior.
EMPTY_REASK = 'CJ_LIO_EMPTY_REASK'
# #2644: a message that changes a saved trip stays on the new chain and its model gets `edit_trip`, which only makes a
# proposal the traveler confirms in the App. Needs TRIP_READ as well: the model names items by the handles of section 4.
# Off, the route, the tool list and every request are what they were.
TRIP_EDIT = 'CJ_LIO_HARNESS_TRIP_EDIT'
# #3326: a reply about eating also carries an `ask` card with the fixed sentence that tells restaurant staff about the
# allergy. Only '0' or '1'; off, no card is added.
ALLERGY_CARD = 'CJ_LIO_HARNESS_ALLERGY_CARD'
ALLERGY_OFFER = 'CJ_LIO_HARNESS_ALLERGY_OFFER'
# W2-1: classify response posture (plan/decide/do/explain/troubleshoot) into section 7 task_text only.
# Only '0' or '1'; off, router, context, and turn stay byte-for-byte unchanged.
DECISION = 'CJ_LIO_HARNESS_DECISION'
# Milestone A (#3587): promote the first batch of safety redlines (diet_allergy, halal, mobility, lost_passport_steps)
# from observe to enforce inside verify.verify(). Only '0' or '1'; off keeps verify.CHECKS in observe mode.
SAFETY_ENFORCE = 'CJ_LIO_HARNESS_SAFETY_ENFORCE'
# Milestone A (#3587): route new trip_plan turns into trip_compare_decide or trip_draft_plan on the new harness chain.
# Only '0' or '1'; off keeps trip_plan on legacy, and open legacy planning dialogues / trip_edit stay unaffected.
TRIP_PLAN = 'CJ_LIO_HARNESS_TRIP_PLAN'
# Milestone B (#3588): promote hard-fact `_sourced` verification (prices, phones, URLs, opening/release times,
# visa/stay days, train/flight numbers) from observe to enforce. Only '0' or '1'; off keeps `_sourced` in observe.
SOURCED_ENFORCE = 'CJ_LIO_HARNESS_SOURCED_ENFORCE'
# Build 109 Phase 3-B (#2969, Spec §6.2 / Case #26): lock all new planning RUNs (compare/draft/edit, including open
# planning flows) onto v4_harness with zero fallback to legacy local_lio_planning / local_lio_national on any failure.
# Only '0' or '1'; off preserves legacy drain-window compatibility for older tests and in-flight legacy RUNs.
V4_NO_LEGACY_FALLBACK = 'CJ_LIO_HARNESS_V4_NO_LEGACY_FALLBACK'
# Build 109 WS-3 (#35 / #3653): emit closed `AnswerBlock.v2` (`lio_answer_block_v2:`) batches from the harness host.
# Explicit '1' turns it on, explicit '0' forces it off; when absent it follows `CJ_LIO_ANSWER_RICH == 'on'`.
ANSWER_BLOCK_V2 = 'CJ_LIO_ANSWER_BLOCK_V2'
# [Harness-KB-1] (#2969): expose the 3 zero-network local-first knowledge tools (`search_domain_kb`,
# `lookup_local_place`, `lookup_audio_guide`) in fixed canonical order in section ②. Only '0' or '1'; off by default
# (fail-closed) so section ② tool definitions and prefix_key() stay byte-for-byte unchanged until enabled.
KB_TOOLS = 'CJ_LIO_HARNESS_KB_TOOLS'
# [Harness-KB-2] (#2969): enable Step 6 zero-network deterministic KB verifiers (ADR-0018 30/30 official-only &
# booking rules, S1 high-risk number/clinical/allergen redlines, cross-city isolation, and 8-lang expiry/safety
# footers). Only '0' or '1'; off by default (fail-closed) with zero side effects until enabled.
KB_VERIFY = 'CJ_LIO_HARNESS_KB_VERIFY'
# [Harness-KB-3] (#2969): enable deterministic tiered DashScope Qwen model routing (qwen3.8-flash for routine
# high-hit S1 zh/en Q&A, qwen4-35b-a3b for multi-city/planning/6-lang/low-confidence, qwen4-max for Step 6 retry
# escalation & high-risk decisions). Only '0' or '1'; off by default (fail-closed) with zero side effects until enabled.
TIERED_QWEN = 'CJ_LIO_HARNESS_TIERED_QWEN'
EVERYONE = 'all'
_LOCAL_ISSUER = 'https://local.g2c.invalid'
_audit = logging.getLogger('cj_usage.audit')


def _scopes(subjects):
    # Pure account-scope formatter matching local_app.scope_for(ISSUER, subject) with zero legacy transitive imports.
    return {f'local:{_LOCAL_ISSUER}:{subject}' for subject in subjects}


def _on(name, environ):
    environ = os.environ if environ is None else environ
    value = environ.get(name, '0')
    if value not in ('0', '1'):
        _audit.warning('LIO_HARNESS_INVALID name=%s value_length=%d', name, len(value))
        return False
    return value == '1'


def decline_enabled(*, environ=None):
    return _on(DECLINE, environ)


def pii_mask_enabled(*, environ=None):
    return _on(PII_MASK, environ)


def local_help_card_enabled(*, environ=None):
    return _on(LOCAL_HELP_CARD, environ)


def allergy_card_enabled(*, environ=None):
    return _on(ALLERGY_CARD, environ)


def allergy_offer_enabled(*, environ=None):
    return _on(ALLERGY_OFFER, environ)


def decision_enabled(*, environ=None):
    return _on(DECISION, environ)


def safety_enforce_enabled(*, environ=None):
    return _on(SAFETY_ENFORCE, environ)


def trip_plan_enabled(*, environ=None):
    return _on(TRIP_PLAN, environ)


def sourced_enforce_enabled(*, environ=None):
    return _on(SOURCED_ENFORCE, environ)


def v4_no_legacy_fallback_enabled(*, environ=None):
    return _on(V4_NO_LEGACY_FALLBACK, environ)


def answer_block_v2_enabled(*, environ=None):
    environ = os.environ if environ is None else environ
    if ANSWER_BLOCK_V2 in environ:
        return _on(ANSWER_BLOCK_V2, environ)
    return environ.get('CJ_LIO_ANSWER_RICH', 'off') == 'on'


def safety_profile_enabled(*, environ=None):
    return _on(SAFETY_PROFILE, environ)


def effort_enabled(*, environ=None):
    return _on(EFFORT, environ)


def currency_enabled(*, environ=None):
    return _on(CURRENCY, environ)


def f3_tools_enabled(*, environ=None):
    return _on(F3_TOOLS, environ)


def kb_tools_enabled(*, environ=None):
    return _on(KB_TOOLS, environ)


def kb_verify_enabled(*, environ=None):
    return _on(KB_VERIFY, environ)


def tiered_qwen_enabled(*, environ=None):
    return _on(TIERED_QWEN, environ)


def tool_enabled(name, *, environ=None):
    """Whether the optional tool `name` may be listed and run now; each set of optional tools has its own switch."""
    from .tools import F3_NAMES, KB_NAMES, TRANSIT_NAMES
    if name in KB_NAMES:
        return kb_tools_enabled(environ=environ)
    if name in TRANSIT_NAMES:
        return transit_steps_enabled(environ=environ)
    return f3_tools_enabled(environ=environ) if name in F3_NAMES else currency_enabled(environ=environ)


def transit_steps_enabled(*, environ=None):
    return _on(TRANSIT_STEPS, environ)


def trip_read_enabled(*, environ=None):
    return _on(TRIP_READ, environ)



def empty_reask_enabled(*, environ=None):
    return _on(EMPTY_REASK, environ)


def trip_edit_enabled(*, environ=None):
    return _on(TRIP_EDIT, environ) and _on(TRIP_READ, environ)


def harness_enabled(scope, *, environ=None, scopes=_scopes):
    environ = os.environ if environ is None else environ
    value = environ.get(SWITCH, '0')
    if value not in ('0', '1'):
        _audit.warning('LIO_HARNESS_INVALID value_length=%d', len(value))
        return False
    if value == '0' or scope is None:
        return False
    raw = environ.get(SUBJECTS)
    if raw is None or not raw.strip():
        return False
    if raw == EVERYONE:
        return True
    try:
        subjects = json.loads(raw)
        if type(subjects) is not list or len(set(subjects)) != len(subjects) or any(type(s) is not str or not s for s in subjects):
            raise ValueError
    except (ValueError, TypeError, RecursionError):
        _audit.warning('LIO_HARNESS_SUBJECTS_UNREADABLE')
        return False
    return scope in scopes(subjects)
