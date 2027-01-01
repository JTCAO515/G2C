"""Beta environment boundary. Persistent application secrets live only in 0600 env files."""
import base64
from dataclasses import dataclass,field,replace
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import re
import stat
import zlib

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from cj_api.aead_cursor import AeadCursorCodec
from cj_api.history_config import CursorPolicy,HistoryWireConfiguration
from cj_api.local_app import create_local_app,scope_for,ISSUER
from cj_api.local_run_context import LocalRunContext,load_run_context
from cj_api.supabase_test_database import SupabaseTestDatabase
from cj_strict_json import reject_duplicates
from cj_trip.confirmation import ConfirmationSigner
from cj_usage.authorization_budget import DEADLINE,DEMO_DEADLINE,DEMO_FIRST_END,M4_LIMITS_ENV,m4_limit_overrides
from cj_usage.metered_exit import BudgetUnknown
from cj_usage.authorization_deadlines import deadline


SECRET_FILES={
    'api':{'api':{'CJ_SUPABASE_RUNTIME_URI','CJ_BETA_CONFIRMATION_B64','CJ_BETA_HISTORY_B64'}},
    'worker':{'worker':{'CJ_SUPABASE_RUNTIME_URI','CJ_BETA_SIGNING_PRIVATE_B64','CJ_MODEL_API_KEY','CJ_AMAP_WEB_KEY'}},
    'migrate':{'operator':{'CJ_SUPABASE_OPERATOR_URI','CJ_BETA_RECOVERY_PRIVATE_B64'}},
    'recovery':{'operator':{'CJ_SUPABASE_OPERATOR_URI','CJ_BETA_RECOVERY_PRIVATE_B64'}},
    'rehearsal':{'operator':{'CJ_SUPABASE_OPERATOR_URI','CJ_BETA_RECOVERY_PRIVATE_B64'},
                 'rehearsal':{'CJ_SUPABASE_RUNTIME_URI','CJ_SUPABASE_CLEANUP_URI','CJ_REHEARSAL_SUBJECTS_JSON','CJ_REHEARSAL_SIGNING_PUBLIC_B64','CJ_REHEARSAL_SIGNING_PRIVATE_B64','CJ_BETA_CLEANUP_B64'}},
    'backup':{'operator':{'CJ_SUPABASE_OPERATOR_URI','CJ_BETA_RECOVERY_PRIVATE_B64'},
              'backup':{'CJ_BETA_BACKUP_ROOT','OSS_ACCESS_KEY_ID','OSS_ACCESS_KEY_SECRET'}},
}
TYPED_POLICY='CJ_BETA_TYPED_MEMORY_POLICY_B64'
TYPED_POLICY_GZIP='CJ_BETA_TYPED_MEMORY_POLICY_GZIP_B64'
MEMORY_RUN_POLICY='CJ_BETA_MEMORY_RUN_POLICY_B64'
MEMORY_RUN_POLICY_GZIP='CJ_BETA_MEMORY_RUN_POLICY_GZIP_B64'
TYPED_MESSAGE_SUBJECTS='CJ_BETA_TYPED_MESSAGE_SUBJECTS_JSON'
MODEL_STREAM_SUBJECT='CJ_BETA_MODEL_STREAM_SUBJECT'
ASSEMBLY_SUBJECTS='CJ_BETA_ASSEMBLY_SUBJECTS_JSON'
ASSEMBLY_RUN_CREDENTIAL_SUBJECTS='CJ_BETA_ASSEMBLY_RUN_CREDENTIAL_SUBJECTS_JSON'
ASSEMBLY_MODEL_STREAM_SUBJECTS='CJ_BETA_ASSEMBLY_MODEL_STREAM_SUBJECTS_JSON'
ASSEMBLY_PROBE_MESSAGE='CJ_BETA_ASSEMBLY_PROBE_MESSAGE_ID'
DEMO_SUBJECTS='CJ_BETA_DEMO_SUBJECTS_JSON'
MAX_DEMO_SUBJECTS=256
# #2563 (ADR-0019, migration 0081): optional DB-backed account roster switch ('off'/'on', default off).
# Off keeps MAX_DEMO_SUBJECTS=256 and static pool enforcement; on makes public.cj_account authoritative and
# relegates CJ_BETA_DEMO_SUBJECTS_JSON to an optional internal canary/synthetic override list without the 256 cap.
ACCOUNT_ROSTER_ENABLED='CJ_ACCOUNT_ROSTER_ENABLED'
ACCOUNT_ROSTER_SWITCHES=frozenset({ACCOUNT_ROSTER_ENABLED})


def account_roster_enabled(environ=None):
    """True for 'on', False for absent/'off'; any other value raises ValueError (fail closed at load)."""
    from cj_api.local_account_admission_v2 import account_roster_enabled as _enabled
    return _enabled(environ)
TRANSLATION_INTERNAL_SUBJECTS='CJ_TRANSLATION_INTERNAL_SUBJECTS_JSON'
NEARBY_INTERNAL_SUBJECTS='CJ_NEARBY_INTERNAL_SUBJECTS_JSON'
HOTEL_INTERNAL_SUBJECTS='CJ_HOTEL_INTERNAL_SUBJECTS_JSON'
TRANSIT_INTERNAL_SUBJECTS='CJ_TRANSIT_INTERNAL_SUBJECTS_JSON'
ROADBOOK_INTERNAL_SUBJECTS='CJ_ROADBOOK_INTERNAL_SUBJECTS_JSON'
# #1607 (M5): worker only; absent or '0' keeps the in-process place cache, '1' uses cj_roadbook_place_cache (0064),
# anything else closes the roadbook relay. Registered only; Hong Kong sets it after schema 64 is applied.
ROADBOOK_PG_CACHE='CJ_ROADBOOK_PG_CACHE'
# #2646 (build 100 E-1): worker only. CJ_LIO_TRACE '1' records the per-RUN trace (cj_trace, table 0069) for the accounts
# in CJ_LIO_TRACE_SUBJECTS_JSON (a subject list or exactly `all`); absent or '0' records nothing, anything else is off.
# Registered only: Hong Kong sets them after schema 69 is applied and JT agrees which accounts are traced.
LIO_TRACE_SWITCHES=frozenset({'CJ_LIO_TRACE','CJ_LIO_TRACE_SUBJECTS_JSON'})
METRO_NEARBY_INTERNAL_SUBJECTS='CJ_METRO_NEARBY_INTERNAL_SUBJECTS_JSON'
MENU_INTERNAL_SUBJECTS='CJ_MENU_INTERNAL_SUBJECTS_JSON'
TRANSLATION_TTS_ENABLED='CJ_TRANSLATION_TTS_ENABLED'
TRANSLATION_IMAGE_LAYOUT_ENABLED='CJ_TRANSLATION_IMAGE_LAYOUT_ENABLED'
TAXI_INTERNAL_SUBJECTS='CJ_TAXI_INTERNAL_SUBJECTS_JSON'
DIDI_MCP_KEY='CJ_DIDI_MCP_KEY'
QWEATHER_KEY='CJ_QWEATHER_KEY'
VARIFLIGHT_MCP_KEY='CJ_VARIFLIGHT_MCP_KEY'
ECB_INTERNAL_SUBJECTS='CJ_ECB_INTERNAL_SUBJECTS_JSON'
# #2565 (coordinator 12-08): common.env, both roles. The formal sign-in pool subjects (s-signin-pool-roster.py writes
# them with the demo roster) that plug-in rosters may name besides G2C@01-99; read by deploy/hk/plugin_roster.py only.
SIGNIN_POOL_SUBJECTS='CJ_SIGNIN_POOL_SUBJECTS_JSON'
# #3019 (coordinator 990/992): common.env, both roles. `on` keeps the accounts of that pool roster out of Memory (not
# read, not extracted, not written; cj_api.signin_pool_memory); `off` or absent changes nothing and reads no roster.
# Runtime.load refuses any other value and, with `on`, an absent or malformed roster (signin_pool_memory below).
# Registered only: absent stays off.
SIGNIN_POOL_MEMORY_OFF='CJ_SIGNIN_POOL_MEMORY_OFF'
# #2565 (JT 12-08): overrides of the shared M4 allowances (cj_usage.authorization_budget.M4_LIMIT_BOUNDS); absent
# keeps the code's values. Checked by Runtime.load and read again by every budget check.
M4_LIMITS=M4_LIMITS_ENV
ASSEMBLY_CLEANUP={'CJ_SUPABASE_CLEANUP_URI','CJ_BETA_CLEANUP_B64'}
# JT 2026-12-31 (#2969) & JT 2027-01-01 Option B (#3653): v1.0.0 production AI traffic (text & Call Lio voice)
# defaults to Alibaba Cloud DashScope Qwen Beijing (cn-beijing), with ap-southeast-1 retained for extensibility.
# CJ_MODEL_PROVIDER defaults to 'dashscope'; CJ_DASHSCOPE_REGION selects 'cn-beijing' (production baseline)
# or 'ap-southeast-1'; CJ_DASHSCOPE_MODEL and CJ_DASHSCOPE_ANSWER_MODEL select allowlisted Qwen tiers.
# CJ_MODEL_PROVIDER=deepseek and CJ_DEEPSEEK_API_KEY stay cold-standby compatibility only (disabled in prod).
# #3031/#3051: api.env only, read once when the cleanup host is assembled (never hot). Absent means off. Registering the
# name writes nothing; turning it on needs JT's approval and the adoption gate in ACCOUNT-REGISTRY-DRIFT-V1.md.
CLEANUP_PIN_DESCRIPTIVE_DRIFT='CJ_CLEANUP_PIN_DESCRIPTIVE_DRIFT'
DASHSCOPE_ROUTING_SWITCHES=frozenset({
    'CJ_DASHSCOPE_REGION',
    'CJ_DASHSCOPE_MODEL',
    'CJ_DASHSCOPE_ANSWER_MODEL',
})
MODEL_SUPPLIER_KEYS=frozenset({'CJ_MODEL_PROVIDER','CJ_DEEPSEEK_API_KEY'})|DASHSCOPE_ROUTING_SWITCHES
# 58.1 Lio switches (coord/58.1-flags-on.md, ADR-0012): optional keys of both api.env and worker.env so a
# switch can be written to the process that reads it. Only the names are registered; absent means the
# default (off). Each module validates its own value when it reads it. A rollback target must already
# know a key before Hong Kong writes it (deploy roster rule), so these ship before any switch is set.
LIO_SWITCHES=frozenset({
    'CJ_LIO_INTAKE_DEDUPE',  # #3317: worker.env only, off unless '1'
    'CJ_LIO_SAVE_WORDING',  # #3325: one answer-prompt sentence, "the trip card is for itineraries"; worker.env only, off unless '1'
    # #2852: api and worker read it, only '1' is on. Registered only: absent stays off. It is turned on only after
    # migration 0074 and after the privacy policy says the turned-off reminder kinds are kept with the message.
    'CJ_LIO_MUTED_REMINDERS',
    # With a food allergy in the conversation, sentences that call a dish safe or free of the allergen are replaced by
    # one fixed line (lio_safety, both chains; worker reads it; only '1' is on). Registered only: absent stays off.
    'CJ_LIO_ALLERGY_NO_GUARANTEE',
    'CJ_LIO_PLAN_DEGRADED_SAVE','CJ_LIO_ANSWER_LAYOUT','CJ_LIO_ANSWER_LAYOUT_SUBJECTS_JSON','CJ_LIO_TASKS',
    'CJ_LIO_ANSWER_RICH','CJ_LIO_ENTITIES','CJ_LIO_CARDS','CJ_LIO_MEMORY_CONSENT_REQUIRED','CJ_LIO_MEMORY_USED',
    'CJ_LIO_PLAN_MEMORY','CJ_LIO_MEMORY_GUARD',
    'CJ_LIO_OPENING_FILTER','CJ_LIO_PRACTICAL_STANDALONE',
    # #2436: the Lab answer prompt v-71470e56 (worker; opened with DeepSeek, JT 12-07).
    'CJ_LIO_PROMPT_V2',
    # #2439: targeted max thinking on DeepSeek answer turns (worker; opened with DeepSeek, JT 12-07).
    'CJ_LIO_TARGETED_MAX',
    # #2505: strict fail-closed no-think allowlist (`thinking={'type':'disabled'}`) for simple low-risk DeepSeek
    # answer turns (worker; only '0' or '1', default off; never bypasses safety, allergy, or targeted max).
    'CJ_LIO_NO_THINK',
    # #2505: safe first-paragraph incremental streaming for `plan` discussion replies and honest draft progress
    # (worker; only '0' or '1', default off; fails closed to full buffering on safety/allergy/unsafe segments).
    'CJ_LIO_PLAN_STREAM',
    # #2435: reviewed fact blocks in the answer prompt (worker; C9 opens it after step 16).
    'CJ_LIO_FACT_BLOCKS',
    # #1595: the Arrival Mode button under entry and landing answers (worker; only 'off' or 'on'). Turn it on only
    # after an App build with G2CArrivalModeEnabled on is out, or the button says "not available in this version".
    'CJ_LIO_ARRIVAL_BUTTON',
    # #2527/#2529: safety must-include lines appended after the answer (lio_safety; worker only; only '0' or '1',
    # anything else fails the answer). Registered only: absent stays off; whether Hong Kong turns it on is decided apart.
    'CJ_LIO_SAFETY_LINES',
    # #3076: a danger to life or another high-risk kind is recognised before any worker branch answers; no program
    # answers it, the reviewed lines lead (cj_api.lio_safety_first; worker only; only '0' or '1', anything else fails
    # the answer). Registered only: absent stays off.
    'CJ_LIO_SAFETY_FIRST',
    # P0-A (five-traveler drill 12-08): the answer context alternates traveler and Lio messages, plus two host prompt
    # sections (lio_dialogue_history; worker reads it). Only '0'/'1' and a subject list (or exactly `all`); absent = off.
    'CJ_LIO_DIALOGUE_HISTORY','CJ_LIO_DIALOGUE_HISTORY_SUBJECTS_JSON',
    # #1731 / P0-3: visa and arrival-card questions answered from the arrival rules table (worker; only '0' or '1',
    # anything else fails the answer). Registered only: absent stays off.
    'CJ_LIO_ENTRY_RULES',
    # #3222: a short reply to the "how many days?" question is bound to that question (cj_api.lio_clarification_link; worker
    # reads it; only '0' or '1', anything else is off with an audit code). Registered only: absent stays off.
    'CJ_LIO_CLARIFICATION_LINK',
    # #2650: no optional closing question on flat answers (lio_prompt; worker reads it; only '0' or '1', anything else
    # is off with an audit code). Registered only: absent stays off.
    'CJ_LIO_NO_TRAILING_QUESTION',
    # #2626: one way of saying what is saved (lio_plan_memory; only 'off' or 'on', anything else fails). The worker
    # adds the memory status to the answer prompt; the API, which shows answers, replaces "just saved" sentences, so
    # write it to both. Registered only: absent stays off.
    'CJ_LIO_MEMORY_STATUS',
    # #2626 Part 2: a passive "X is saved" sentence is kept only if a saved item of the same RUN supports it
    # (lio_memory_save_proof; worker only, the API shows what the worker decided; needs MEMORY_STATUS and MEMORY_GUARD on; only
    # 'off'/'on', anything else is off and one audit line). Registered only: absent stays off.
    'CJ_LIO_MEMORY_SAVE_PROOF',
    # P-3 #2643: stopping one Memory item withholds only the earlier replies that may carry it, masks its origin message
    # and leaves erased originals out of the answer context (cj_memory.given, cj_api.lio_memory_mask; worker reads it;
    # only 'off'/'on', anything else is off and one audit line). Registered only: absent stays off. worker.env only.
    'CJ_LIO_MEMORY_MASK',
    # #2633: a factual question inside an ongoing plan goes to the answer path (lio_planning_consult; worker only; only
    # '0' or '1', anything else fails the turn). Registered only: absent stays off.
    'CJ_LIO_PLANNING_CONSULT_ANSWER',
    # R-0 #2660: memory commands answered by the program, "not saved" line and the one-time diet/mobility hint
    # (lio_memory_commands; worker only; only 'off' or 'on', anything else fails the answer; needs CJ_LIO_MEMORY_GUARD=on,
    # without it nothing is taken). Registered only: absent stays off.
    'CJ_LIO_MEMORY_COMMANDS',
    # #2667 R-1c: "stop using" and "change" a saved preference done for real from chat (cj_api.lio_memory_chat_actions;
    # worker only; only 'off' or 'on', anything else is off and one audit line; needs CJ_LIO_MEMORY_COMMANDS=on).
    # Registered only: absent stays off.
    'CJ_LIO_MEMORY_CHAT_ACTIONS',
    # #2437: a consult that names a city has it resolved before the answer (lio_consult_city; worker only; only '0' or
    # '1', anything else fails the turn). Registered only: absent stays off.
    'CJ_LIO_CONSULT_CITY',
    # #2622: stored Memory that cannot be read gives that RUN no Memory with every fence kept, instead of failing every
    # new answer of the account (cj_memory.runtime; worker reads it; only 'off'/'on', anything else is off and one audit
    # line). Registered only: absent stays off. Hong Kong writes it to worker.env only.
    'CJ_LIO_MEMORY_FENCE_ONLY',
    # #2846 (A-2): GET /v1/trip-reminders, the reminder triggers of a saved trip (cj_trip.local_reminder_read; api
    # only; read on every request; only '1' turns it on, anything else answers 404). Registered only: absent stays off.
    'CJ_LIO_TRIP_REMINDERS',
    # #2848 (A-4): the trip reminder read also weighs official weather alerts (cj_trip.local_reminder_read,
    # cj_trip.reminder_weather; api only; read on every request; only '1' turns it on). Off until the App is confirmed
    # to show, mute and word weather_alert cards (#2852, coordinator reminders 860). Registered only: absent stays off.
    'CJ_LIO_TRIP_WEATHER_ALERTS',
    # #2847 (A-3): the trip reminder read also computes `last_service` (cj_trip.local_reminder_read; api only; read on
    # every request; only '1' turns it on; no external call). Off until the App shows and mutes it (#2852, coordinator
    # reminders 961). Registered only: absent stays off.
    'CJ_LIO_TRIP_LAST_SERVICE',
    # #2851 (A-7): a trip reminder read that asks for TRIP-REMINDERS.2 gets each record's words (cj_trip.
    # local_reminder_read, cj_feasibility.reminder_text; api only; read on every request; only '1' turns it on; off,
    # the request is answered in TRIP-REMINDERS.1). Registered only: absent stays off.
    'CJ_LIO_TRIP_REMINDER_TEXT',
    # #2851 (A-7 step 2; 2026-12-31 #2969 switched to Alibaba Cloud DashScope Qwen): the worker writes a reminder
    # card's closing advice with DashScope Qwen ahead of time and the api's .2 reply uses it from the worker's cache
    # (api and worker; only '1' turns it on, and only with the switch above).
    'CJ_LIO_TRIP_REMINDER_MODEL',
    # #2687 (build 100): the new Lio chain behind the old one (cj_api.lio_harness.switch; worker reads it). The main
    # switch only '0'/'1' with a subject list (or exactly `all`); the two safety switches of #2661 and the
    # thinking-effort switch only '0'/'1'. Registered only: absent stays off. C9 counted these five names in the three
    # Hong Kong env files on 2026-12-09 05:46:40Z (key names only): 0 lines each in common.env, api.env and worker.env,
    # and no key there begins with CJ_LIO_HARNESS. #2655 adds CJ_LIO_EMPTY_REASK (worker; only '0'/'1'), not counted
    # then: its read-only check in the Hong Kong env files is on the next release's pre-release list (coordinator 12-18).
    'CJ_LIO_HARNESS','CJ_LIO_HARNESS_SUBJECTS_JSON','CJ_LIO_HARNESS_DECLINE','CJ_LIO_HARNESS_PII_MASK',
    'CJ_LIO_INTAKE_TURNS',  # #2654: the planning intake sees which earlier messages were answered; worker.env, '0'/'1'.
    'CJ_LIO_HARNESS_EFFORT','CJ_LIO_EMPTY_REASK',
    # #2644 P4-e: the JOURNEY@1 App routes (/v1/journey…; API reads it; only 'off' or 'on', anything else is off).
    # Registered only: absent stays off. Hong Kong must have #2789 merged before it is turned on.
    'CJ_JOURNEY',
    # Build 101 (#1883): GET/PUT /v4/me/profile, the setup profile (cj_api.me_profile; api only; only 'off'/'on', anything
    # else is off) and its minimum age (absent = 18, the privacy policy's). Registered only: absent stays off. Hong Kong
    # turns it on only after all three: migration 0072, the privacy policy that names these fields, and a shipped App
    # build whose Me page can show and delete them (the consent text on the setup steps promises that).
    'CJ_ME_PROFILE','CJ_ME_PROFILE_MIN_AGE',
    # #3378: GET/PUT /v4/me/avatar, which preset avatar the account picked (cj_api.me_profile; api only; only 'off'/'on',
    # anything else is off). Registered only: absent stays off. Hong Kong turns it on only after migration 0075 and the
    # privacy policy sentence that names the avatar.
    'CJ_ME_AVATAR',
    # #2983 (M-3): the conversation's safety profile feeds the gate (cj_api.lio_harness.switch; worker reads it; only '0'/'1').
    # Registered only: absent stays off.
    'CJ_LIO_HARNESS_SAFETY_PROFILE',
    # #2735 F3-c: the new chain's model may call convert_currency (ECB euro reference rates, registered exit
    # tool.currency.1, no cost; cj_api.lio_harness.switch; worker reads it; only '0'/'1'). Registered only: absent stays
    # off. The worker must be able to reach www.ecb.europa.eu before it is turned on (read back first).
    'CJ_LIO_HARNESS_CURRENCY',
    # #2735 F3: the new chain's model may call lookup_fact, ask_user and make_show_card (no external request, no cost).
    # Registered only; absent = off.
    'CJ_LIO_HARNESS_F3_TOOLS',
    # #2740 / #3653 (RT-02): enable local-only read-only 16-domain KB grounding injected into Section 6
    # (cj_api.domain_kb_grounding; worker reads it; only 'off' or 'on', anything else fails closed to off).
    # Registered only: absent stays off. Single Home: switches.env (or worker.env), never common.env.
    'CJ_LIO_DOMAIN_KB_ENABLED',
    # #2969 Harness-KB-1: expose the 3 zero-network local-first knowledge tools (search_domain_kb, lookup_local_place,
    # lookup_audio_guide) in fixed canonical Section 2 order (cj_api.lio_harness.switch; worker reads it; only '0'/'1').
    # Registered only; absent stays off.
    'CJ_LIO_HARNESS_KB_TOOLS',
    # #2969 Harness-KB-2: enable Step 6 zero-network deterministic KB verifiers (ADR-0018 42/42 official-only &
    # booking rules, S1 high-risk number/clinical/allergen redlines, cross-city isolation, and 8-lang expiry/safety
    # footers) (cj_api.lio_harness.switch; worker reads it; only '0'/'1'). Registered only; absent stays off.
    'CJ_LIO_HARNESS_KB_VERIFY',
    # #2969 / #3653 Harness-KB-3: gated tiered DashScope Qwen routing (cj_api.lio_harness.switch; worker reads it;
    # only '0'/'1'). Default stays '0' (fail-closed) per JT 2027-01-01 decision — do not treat Flash as a
    # lower-cost tier before real-model benchmark lock-in (cn-beijing production baseline).
    'CJ_LIO_HARNESS_TIERED_QWEN',
    # #2836 box 4: the new chain's model may call transit_route (AMap city transit, budgeted as a route lookup). Registered
    # only; absent = off. Turning it on waits for AMap's written answer on showing transit line details (#2739).
    'CJ_LIO_HARNESS_TRANSIT_STEPS',
    # #2666 (R-1b): the Lio extraction skips private turns and publishes only what the label guard records
    # (cj_api.lio_memory_v3; worker reads it; only 'off'/'on', anything else is off and one audit line). Registered only:
    # absent stays off. Once it has been on, turning it off is reported first (ADR-0015).
    'CJ_LIO_MEMORY_MODEL_V3',
    # #2644: the new chain reads the traveler's journey into its context (cj_api.lio_harness.switch; worker reads it; only
    # '0'/'1'). Read only. Registered only: absent stays off.
    'CJ_LIO_HARNESS_TRIP_READ',
    # #2644: edit_trip on the new chain, proposals only (worker reads it; only '0'/'1'; also needs CJ_LIO_HARNESS_TRIP_READ).
    # A write path: stays off until migration 0073 is applied in Hong Kong and read back. Registered only: absent stays off.
    'CJ_LIO_HARNESS_TRIP_EDIT',
    # #2991: a fixed-lead turn also carries a `local_help` card (cj_api.lio_harness.switch; worker reads it; only '0'/'1').
    # Registered only: absent stays off. C9 reads the three Hong Kong env files for the key before it is turned on.
    'CJ_LIO_HARNESS_LOCAL_HELP_CARD',
    # #3326: a reply about eating also carries a show-the-staff allergy card (cj_api.lio_harness.switch; worker reads it;
    # only '0'/'1'). Registered only: absent stays off.
    'CJ_LIO_HARNESS_ALLERGY_CARD',
    # #3326 (旅客确认式, JT 12-18): a reply that brings up an allergy carries an `allergy_offer` card (cj_api.lio_harness.switch;
    # worker reads it; only '0'/'1'). Registered only: absent stays off. Not together with CJ_LIO_HARNESS_ALLERGY_CARD (the
    # offer wins), and only while CJ_LIO_ALLERGY_NO_GUARANTEE is on.
    'CJ_LIO_HARNESS_ALLERGY_OFFER',
    # W2-1: classify response posture (plan/decide/do/explain/troubleshoot) into section 7 task_text only
    # (cj_api.lio_harness.switch; worker reads it; only '0'/'1'). Registered only: absent stays off.
    'CJ_LIO_HARNESS_DECISION',
    # #3587 Milestone A: promote diet_allergy, halal, mobility, and lost_passport_steps from observe to enforce
    # (cj_api.lio_harness.switch; worker reads it; only '0'/'1'). Registered only: absent stays off.
    'CJ_LIO_HARNESS_SAFETY_ENFORCE',
    # #3587 Milestone A: route new trip_plan turns into trip_compare_decide / trip_draft_plan on the new harness
    # (cj_api.lio_harness.switch; worker reads it; only '0'/'1'). Registered only: absent stays off.
    'CJ_LIO_HARNESS_TRIP_PLAN',
    # #3588 Milestone B: promote hard-fact `_sourced` verification from observe to enforce
    # (cj_api.lio_harness.switch; worker reads it; only '0'/'1'). Registered only: absent stays off.
    'CJ_LIO_HARNESS_SOURCED_ENFORCE',
    # #2969 Build 109 Phase 3-B: cut off retired legacy planning fallback so v4 harness routes
    # compare/draft/edit/open planning fail-closed without ever invoking local_lio_planning/national
    # (cj_api.lio_harness.switch; worker reads it; only '0'/'1'). Registered only: absent stays off.
    'CJ_LIO_HARNESS_V4_NO_LEGACY_FALLBACK',
    # #35 / #3653 Build 109 P0-FIX-3: mount PgV4TurnStore + V4ExecutionBridge on /v2/turns (api; only 'off'/'on',
    # absent stays off so existing HK env boots cleanly with zero extra config) and emit closed AnswerBlock.v2
    # batches from lio_harness_host (worker; '0'/'1', absent follows CJ_LIO_ANSWER_RICH).
    'CJ_V4_TURNS_ENABLED',
    'CJ_LIO_ANSWER_BLOCK_V2',
    # #1702 / #3653 (RT-22): 8-locale i18n rollout switches (cj_api.i18n_locales; CJ_I18N_7LANG 'off'/'on' and
    # CJ_I18N_ENABLED_LOCALES subset of zh,en,fr,ja,ru,es,ko,de read by api and worker; CJ_I18N_PIVOT_SAFETY
    # 'off'/'observe'/'on' read by worker). Registered only: absent stays off (('zh', 'en') / 'off').
    'CJ_I18N_7LANG',
    'CJ_I18N_ENABLED_LOCALES',
    'CJ_I18N_PIVOT_SAFETY',
    # #2668 R-1d: MEMORY-RUN-CONSUME@3 prose rendering switch (cj_api.lio_memory_prose; worker reads it;
    # only 'off'/'on', anything else fails closed to off). Registered only: absent stays off.
    'CJ_LIO_MEMORY_PROSE'})
# #1883 formal sign-in (contract ACCOUNT-SIGNIN@1): names only, all optional and absent = off. The API reads
# only the method list (routes 404 while it is empty); the worker also holds the signin role connection and
# the two HMAC keys. Registered before any value is written so a rollback target already accepts them.
FORMAL_SIGNIN_API=frozenset({'CJ_FORMAL_SIGNIN_METHODS'})
FORMAL_SIGNIN_WORKER=frozenset({'CJ_FORMAL_SIGNIN_METHODS','CJ_FORMAL_SIGNIN_ADMISSION','CJ_FORMAL_SIGNIN_ALLOWLIST_JSON',
    'CJ_FORMAL_SIGNIN_APPLE_AUDIENCE','CJ_FORMAL_SIGNIN_GOOGLE_AUDIENCE','CJ_SIGNIN_WORKER_URI',
    'CJ_FORMAL_SIGNIN_APPLE_WEB_AUDIENCE','CJ_FORMAL_SIGNIN_GOOGLE_WEB_AUDIENCE',
    # ADR-0017: site-wide daily caps (new accounts, code mails); absent keeps the code's 20 and 300.
    'CJ_FORMAL_SIGNIN_DAILY_ACCOUNTS','CJ_FORMAL_SIGNIN_DAILY_MAILS',
    'CJ_FORMAL_SIGNIN_IDENTITY_KEY_B64','CJ_FORMAL_SIGNIN_CODE_KEY_B64',
    # Real email codes (Aliyun DirectMail): the switch and the three credentials JT writes himself; worker only.
    'CJ_FORMAL_SIGNIN_MAILER','CJ_DIRECTMAIL_ACCESS_KEY_ID','CJ_DIRECTMAIL_ACCESS_KEY_SECRET','CJ_DIRECTMAIL_ACCOUNT_NAME',
    # #2408 Apple token revocation at deletion: Team ID and Key ID (JT gives the values), the Sign in with Apple
    # private key and the 32-byte sealing key (JT writes both himself); all four or none, read only with `apple`.
    'CJ_FORMAL_SIGNIN_APPLE_TEAM_ID','CJ_FORMAL_SIGNIN_APPLE_KEY_ID','CJ_FORMAL_SIGNIN_APPLE_PRIVATE_KEY_B64',
    'CJ_FORMAL_SIGNIN_REVOCATION_KEY_B64'})
# #1883 user admin P1: the staff admin socket switch (absent = off) and the cj_signin_admin connection, which JT
# writes himself; worker only. Kept apart from FORMAL_SIGNIN_WORKER, which the release tool s-signin-flag mirrors.
SIGNIN_ADMIN_WORKER=frozenset({'CJ_SIGNIN_ADMIN_ENABLED','CJ_SIGNIN_ADMIN_URI'})
# #3648 public-launch guard runtime switches: default off (CJ_PUBLIC_LAUNCH_GUARD_ENABLED absent/off).
# Kept apart from LIO_SWITCHES and COMMON_ENV_NAMES so secret/hot-switch ownership stays unambiguous.
PUBLIC_LAUNCH_GUARD_SHARED=frozenset({
    'CJ_PUBLIC_LAUNCH_GUARD_ENABLED',
    'CJ_LLM_DAILY_BUDGET_USD',
    'CJ_LLM_DAILY_BUDGET_WARN_RATIO',
    'CJ_LLM_COST_BREAKER_FORCE_OPEN',
})
PUBLIC_LAUNCH_GUARD_API=PUBLIC_LAUNCH_GUARD_SHARED|frozenset({
    'CJ_PUBLIC_SIGNUP_IP_HOURLY_LIMIT',
    'CJ_PUBLIC_SIGNUP_IP_DAILY_LIMIT',
    'CJ_PUBLIC_SIGNUP_EMAIL_COOLDOWN_SECONDS',
    'CJ_PUBLIC_SIGNUP_EMAIL_DAILY_LIMIT',
    'CJ_PUBLIC_FREE_DAILY_TURNS_LIMIT',
    'CJ_PUBLIC_FREE_RPM_LIMIT',
    'CJ_PUBLIC_BLOCKED_SUBJECTS_JSON',
})
PUBLIC_LAUNCH_GUARD_WORKER=PUBLIC_LAUNCH_GUARD_SHARED
# WP-12a / Wave 4 (#3651, #3653, RT-02, RT-06, RT-33): Call Lio & Voice Wallet API-only optional secrets
# and hot switches (all fail-closed off / 0 by default). Secrets live strictly in 0600 api.env (never
# common.env, never worker.env); hot switches live in switches.env or api.env (never common.env).
CALL_LIO_API_SECRETS=frozenset({
    'CJ_DASHSCOPE_CN_API_KEY',
    'CJ_DASHSCOPE_API_KEY',
    'CJ_CALL_LIO_TICKET_SECRET_B64',
})
CALL_LIO_SWITCHES=frozenset({
    'CJ_CALL_LIO_ENABLED',
    'CJ_VOICE_WALLET_ENABLED',
    'CJ_VOICE_DAILY_BUDGET_USD',
    'CJ_CALL_LIO_REALTIME_MODEL',
})

# 58.2 performance switches (#2210): non-secret, default-off knobs that today reach the containers through
# common.env (a compose env_file, unchecked). Only the names are registered here; absent means the default and no
# value is written by this change. Each is registered ONLY for the role that reads it (see the table in the PR).
# Unlike LIO_SWITCHES these are NOT part of the "already in os.environ" refusal below: while common.env still
# carries a switch, registering it must not stop the api/worker container from starting. Once the switch is moved
# into api.env/worker.env (after two releases, per the roster rule) the file value wins over any leftover
# common.env copy, because os.environ.update(values) runs last. Anything not listed here is still refused.
PERF_SWITCHES_API=frozenset({
    'CJ_LIO_TIMELINE_STATUS','CJ_CACHE_MIGRATION_VERSIONS','CJ_BETA_DB_POOL_SIZE','CJ_BETA_DB_POOL_LARGE','CJ_API_PROCESSES',
    # #2196 later perf switches (#2224 #2225): names only.
    'CJ_LIO_READ_LEASE','CJ_LIO_MEMORY_PREFILTER','CJ_BETA_DB_POOL_XLARGE','CJ_LIO_USER_MAX_PENDING',
    'CJ_API_MAX_INFLIGHT','CJ_API_ADMIT_WAIT_MS','CJ_API_BUSY_RETRY_AFTER',
    # #2239: the API sends an empty pg_notify with each committed delivery (no migration).
    'CJ_MESSAGE_DELIVERY_NOTIFY',
    # #2229 / #1729 c-1 (#2462): skip the planning-intake model call for surely-generic questions (account list in the
    # _SUBJECTS_JSON; the _LATER sub-switch only acts while the account switch is on). Hong Kong has carried
    # CJ_LIO_SKIP_INTAKE and its list in common.env since 12-03, so these are perf switches, never LIO_SWITCHES
    # (#2466 put them there, which refused start-up while common.env carries them).
    'CJ_LIO_SKIP_INTAKE','CJ_LIO_SKIP_INTAKE_SUBJECTS_JSON','CJ_LIO_SKIP_INTAKE_LATER'})
PERF_SWITCHES_WORKER=frozenset({
    'CJ_LIO_PERF_STREAM','CJ_LIO_PERF_STREAM_SUBJECTS_JSON','CJ_WORKER_ISOLATE_SCOPE_FAILURES','CJ_WORKER_SCOPE_CONCURRENCY',
    'CJ_CACHE_MIGRATION_VERSIONS','CJ_BETA_DB_POOL_SIZE','CJ_BETA_DB_POOL_LARGE',
    # #2196 later perf switches (#2222 #2226 and this change): names only, still optional and off by default.
    'CJ_WORKER_IDLE_BACKOFF_SECONDS','CJ_WORKER_CONCURRENCY_LARGE','CJ_BETA_DB_POOL_SIZE_WORKER','CJ_BETA_DB_POOL_XLARGE',
    'CJ_EXTERNAL_GUARD','CJ_EXTERNAL_CACHE','CJ_GUARD_AMAP_RATE','CJ_GUARD_AMAP_BURST','CJ_GUARD_AMAP_FAILURES',
    'CJ_GUARD_AMAP_OPEN_SECONDS',
    'CJ_GUARD_MODEL_RATE','CJ_GUARD_MODEL_BURST','CJ_GUARD_MODEL_FAILURES','CJ_GUARD_MODEL_OPEN_SECONDS',
    # #2239: the idle worker LISTENs for those notifications (30 s fallback scan kept).
    'CJ_WORKER_DELIVERY_NOTIFY',
    # B110-1 (#I06, #3653): optional default-off exponential fallback/reconnect backoff for LISTEN/NOTIFY
    # and single-turn Lio DB session reuse bounding peak physical DB connections per turn (pooled <= 6 + dedicated <= 1).
    'CJ_WORKER_NOTIFY_ADAPTIVE_BACKOFF','CJ_WORKER_DB_SESSION_REUSE',
    # #2229 / #1729 c-1: see PERF_SWITCHES_API (common.env carries them in Hong Kong).
    'CJ_LIO_SKIP_INTAKE','CJ_LIO_SKIP_INTAKE_SUBJECTS_JSON','CJ_LIO_SKIP_INTAKE_LATER'})
# Names Hong Kong's common.env carries or may carry: what secret_setup.py writes, CJ_HOT_SWITCHES, four names set by hand, and every key the
# operator script s-common-flag.sh may set (its ALLOWED table, coord/notes/s-step61-scripts). common.env reaches both
# containers as an env_file, so none of these may be in a set the loader refuses when already in os.environ
# (LIO_SWITCHES, the secret names and the other optional keys): that would stop api or worker from starting. Add a
# name here before it is first written to common.env.
COMMON_ENV_NAMES=frozenset({
    'CJ_ENV','CJ_DEPLOY_TARGET','CJ_M4_SYNTHETIC_ONLY','CJ_TRIAL_VALID_UNTIL','CJ_SUPABASE_CA_FILE','CJ_DEPLOY_CONTROL',
    'CJ_DEPLOY_HEARTBEAT','CJ_BETA_SUBJECTS_JSON','CJ_BETA_SIGNING_PUBLIC_B64','CJ_BETA_RECOVERY_PUBLIC_B64',
    'CJ_BETA_RUN_CONTEXT_JSON','CJ_HOT_SWITCHES',
    # Also in Hong Kong's common.env (C9 read the names, not the values, 12-07); written there by hand before these tools.
    'CJ_BETA_ASSEMBLY_SUBJECTS_JSON','CJ_BETA_DB_TARGET','CJ_BETA_DEMO_SUBJECTS_JSON','CJ_LOCAL_NEEDS_PROFILE',
    'CJ_API_ADMIT_WAIT_MS','CJ_API_BUSY_RETRY_AFTER','CJ_API_MAX_INFLIGHT','CJ_API_PROCESSES','CJ_BACKUP_ONLINE',
    'CJ_BETA_DB_POOL_LARGE','CJ_BETA_DB_POOL_SIZE','CJ_BETA_DB_POOL_SIZE_WORKER','CJ_BETA_DB_POOL_XLARGE',
    'CJ_CACHE_MIGRATION_VERSIONS','CJ_EXTERNAL_CACHE','CJ_LIO_FIXED_PARTIAL_SAVE','CJ_LIO_FIXED_PARTIAL_SAVE_SUBJECTS_JSON',
    'CJ_LIO_MEMORY_EXTRACT_GATE','CJ_LIO_MEMORY_EXTRACT_GATE_SUBJECTS_JSON','CJ_LIO_MEMORY_PREFILTER','CJ_LIO_PERF_STREAM',
    'CJ_LIO_PERF_STREAM_SUBJECTS_JSON','CJ_LIO_PROMPT_TEMPLATE','CJ_LIO_SKIP_INTAKE','CJ_LIO_SKIP_INTAKE_SUBJECTS_JSON',
    'CJ_LIO_TIMELINE_STATUS','CJ_LIO_TRIP_FACTS','CJ_LIO_USER_MAX_PENDING','CJ_MESSAGE_DELIVERY_NOTIFY',
    'CJ_WORKER_CONCURRENCY_LARGE','CJ_WORKER_DELIVERY_NOTIFY','CJ_WORKER_IDLE_BACKOFF_SECONDS',
    'CJ_WORKER_ISOLATE_SCOPE_FAILURES','CJ_WORKER_SCOPE_CONCURRENCY',
    # B110-1 (#I06, #3653): adaptive NOTIFY backoff, single-turn DB session reuse, and PG17 profile name.
    'CJ_WORKER_NOTIFY_ADAPTIVE_BACKOFF','CJ_WORKER_DB_SESSION_REUSE','CJ_HK_PG_PROFILE',
    # #2565: the formal pool roster and the shared M4 allowance overrides (see SIGNIN_POOL_SUBJECTS, M4_LIMITS).
    SIGNIN_POOL_SUBJECTS,M4_LIMITS,
    # #3019: pool accounts without Memory (see SIGNIN_POOL_MEMORY_OFF).
    SIGNIN_POOL_MEMORY_OFF})


def load_secret_environment(role,*,root=Path('/run/secrets')):
    """Docker receives only paths; secret bytes enter this process, not Config.Env."""
    expected=SECRET_FILES[role];values={}
    for file,names in expected.items():
        optional=({TYPED_POLICY,TYPED_POLICY_GZIP,TYPED_MESSAGE_SUBJECTS,TAXI_INTERNAL_SUBJECTS,DIDI_MCP_KEY,ECB_INTERNAL_SUBJECTS,
                   QWEATHER_KEY,VARIFLIGHT_MCP_KEY,'CJ_ME_MEMORY_UPDATES'}|ASSEMBLY_CLEANUP|{CLEANUP_PIN_DESCRIPTIVE_DRIFT}|LIO_SWITCHES|FORMAL_SIGNIN_API|ACCOUNT_ROSTER_SWITCHES|PUBLIC_LAUNCH_GUARD_API|CALL_LIO_API_SECRETS|CALL_LIO_SWITCHES if role=='api' and file=='api' else
                  {MEMORY_RUN_POLICY,MEMORY_RUN_POLICY_GZIP,MODEL_STREAM_SUBJECT,ASSEMBLY_RUN_CREDENTIAL_SUBJECTS,ASSEMBLY_MODEL_STREAM_SUBJECTS,
                   ASSEMBLY_PROBE_MESSAGE,'CJ_BETA_CONFIRMATION_B64',TRANSLATION_INTERNAL_SUBJECTS,
                   NEARBY_INTERNAL_SUBJECTS,HOTEL_INTERNAL_SUBJECTS,TRANSIT_INTERNAL_SUBJECTS,ROADBOOK_INTERNAL_SUBJECTS,ROADBOOK_PG_CACHE,METRO_NEARBY_INTERNAL_SUBJECTS,MENU_INTERNAL_SUBJECTS,TRANSLATION_TTS_ENABLED,TRANSLATION_IMAGE_LAYOUT_ENABLED}|LIO_SWITCHES|LIO_TRACE_SWITCHES|MODEL_SUPPLIER_KEYS|FORMAL_SIGNIN_WORKER|SIGNIN_ADMIN_WORKER|ACCOUNT_ROSTER_SWITCHES|PUBLIC_LAUNCH_GUARD_WORKER
                  if role=='worker' and file=='worker' else set())
        perf=PERF_SWITCHES_API if role=='api' and file=='api' else PERF_SWITCHES_WORKER if role=='worker' and file=='worker' else frozenset()
        allowed=names|optional|perf
        if any(name in os.environ for name in names|optional):raise ValueError('persistent_container_secret_environment_refused')
        descriptor=os.open(Path(root)/(file+'.env'),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(descriptor,'rb') as source:
            metadata=os.fstat(source.fileno())
            if not stat.S_ISREG(metadata.st_mode) or stat.S_IMODE(metadata.st_mode)!=0o600 or metadata.st_uid!=os.getuid():
                raise ValueError('owned_0600_secret_environment_file_required')
            raw=source.read(65537)
        if len(raw)>65536:raise ValueError('bounded_secret_environment_required')
        parsed={}
        for line in raw.decode('utf8').splitlines():
            name,separator,value=line.partition('=')
            if not separator or name not in allowed or name in parsed or not value or '\0' in value:
                raise ValueError('explicit_secret_environment_fields_required')
            parsed[name]=value
        if not names<=parsed.keys():raise ValueError('complete_secret_environment_required')
        values.update(parsed)
    os.environ.update(values)


def decoded(name,*,length=None):
    try:value=base64.b64decode(os.environ[name],validate=True)
    except (KeyError,ValueError):raise ValueError('missing_or_invalid_'+name) from None
    if length is not None and len(value)!=length:raise ValueError('invalid_length_'+name)
    return value


def _policy_bytes(plain,gzip,label):
    if plain in os.environ and gzip in os.environ:
        raise ValueError('one_'+label+'_encoding_required')
    if gzip not in os.environ:return decoded(plain)
    inflater=zlib.decompressobj(16+zlib.MAX_WBITS)
    try:raw=inflater.decompress(decoded(gzip),262145)
    except zlib.error:raise ValueError('invalid_'+label+'_gzip') from None
    if len(raw)>262144:raise ValueError('bounded_'+label+'_required')
    if not inflater.eof or inflater.unused_data:
        raise ValueError('complete_single_'+label+'_gzip_required')
    return raw


def typed_policy_bytes():
    """API-only encodings of the same bounded, fully validated policy."""
    return _policy_bytes(TYPED_POLICY,TYPED_POLICY_GZIP,'typed_memory_policy')


def memory_run_policy_bytes():
    """Worker-only encodings; the original runtime policy validates the result."""
    return _policy_bytes(MEMORY_RUN_POLICY,MEMORY_RUN_POLICY_GZIP,'memory_run_policy')


def authorization():
    if (os.environ.get('CJ_ENV')!='local' or os.environ.get('CJ_DEPLOY_TARGET')!='hk-beta'
            or os.environ.get('CJ_M4_SYNTHETIC_ONLY')!='1'):
        raise ValueError('explicit_hk_beta_synthetic_activation_required')
    try:end=datetime.fromisoformat(os.environ['CJ_TRIAL_VALID_UNTIL'])
    except (KeyError,ValueError):raise ValueError('verified_trial_expiry_required') from None
    from cj_api.supabase_test_database import hk_demo_enabled
    cutoff=deadline('hk_demo') if hk_demo_enabled() else deadline('supabase_test')
    if end.tzinfo is None or datetime.now(timezone.utc)>=min(end,cutoff):
        raise ValueError('trial_or_database_authorization_expired')


def local_database_target():
    target=os.environ.get('CJ_BETA_DB_TARGET','supabase')
    if target not in ('supabase','hk-local'):
        raise ValueError('explicit beta database target required')
    return target=='hk-local'


def _worker_assembly_pair(key,worker,assembly_subjects,error):
    if key not in os.environ:return frozenset()
    selected=json.loads(os.environ[key])
    if (not worker or not assembly_subjects or type(selected) is not list or len(selected)!=2
            or any(type(subject) is not str for subject in selected)
            or frozenset(selected)!=assembly_subjects):
        raise ValueError(error)
    return assembly_subjects


def demo_chain(context):
    """The original period, the first Demo period and the extension period, each a full run context.

    Meter ledgers are keyed by their period, so the first Demo period ends at the fixed
    ``DEMO_FIRST_END`` and only the extension period ends at ``DEMO_DEADLINE``.
    """
    current=context.current
    meter=current.meter
    if meter.period_end!=int(DEADLINE.timestamp()):
        raise ValueError('original HK Demo Meter period required')
    first=replace(context,current=replace(current,meter=replace(meter,
        period_start=meter.period_end,period_end=int(DEMO_FIRST_END.timestamp()))),
        history=(current,*context.history))
    extension=replace(first,current=replace(first.current,meter=replace(first.current.meter,
        period_start=int(DEMO_FIRST_END.timestamp()),period_end=int(DEMO_DEADLINE.timestamp()))),
        history=(first.current,*first.history))
    return context,first,extension


def demo_periods(context, now):
    """(active context, the one that follows it or None) for the wall-clock `now`."""
    chain=demo_chain(context)
    for index,period in enumerate(chain):
        meter=period.current.meter
        if meter.period_start<=now<meter.period_end:
            return period,(chain[index+1] if index+1<len(chain) else None)
    raise ValueError('active HK Demo Meter period required')


def demo_later_periods(context, now):
    """Contexts after the next one (their ledgers are provisioned together with it)."""
    chain=demo_chain(context)
    index=next((i for i,period in enumerate(chain)
                if period.current.meter.period_start<=now<period.current.meter.period_end),None)
    if index is None:raise ValueError('active HK Demo Meter period required')
    return tuple(chain[index+2:])


def signin_pool_memory():
    """#3019: whether CJ_SIGNIN_POOL_MEMORY_OFF is on, checked at start-up (api and worker) or ValueError.

    Only `off`/`on` (absent = off). With `on` the pool roster must be present and pass both the plug-in roster check
    (plugin_roster.pool_subjects) and the parser the switch reads at run time, so a broken roster stops the offline loader
    check before C9 writes it instead of silently costing invitation accounts their Memory. `[]` is no pool account.
    With `off` the roster is not read here, as before."""
    from cj_api.signin_pool_memory import roster_subjects,switch_on
    try:on=switch_on()
    except ValueError:raise ValueError('explicit_signin_pool_memory_off_required') from None
    if not on:return False
    raw=os.environ.get(SIGNIN_POOL_SUBJECTS)
    from .plugin_roster import pool_subjects
    try:
        if raw is None:raise ValueError('absent')
        pool_subjects(raw);roster_subjects(raw)
    except ValueError:raise ValueError('signin_pool_memory_roster_required') from None
    return True


def beta_subjects():
    roster_on=account_roster_enabled()
    subjects=json.loads(os.environ['CJ_BETA_SUBJECTS_JSON'],object_pairs_hook=reject_duplicates(ValueError,'duplicate_beta_subject_field'))
    if (type(subjects) is not list or (not subjects and not roster_on)
            or any(type(s) is not str or re.fullmatch('m4-synthetic-[a-z0-9-]{1,80}',s) is None for s in subjects)
            or len(set(subjects))!=len(subjects)):
        raise ValueError('explicit_unique_beta_synthetic_subjects_required')
    demo=json.loads(os.environ.get(DEMO_SUBJECTS,'[]'))
    # JT's 2026-11-14 P0 regression added one fresh L identity to the existing 205 (206).
    # #1749: the coordinator raised the bound to 256 on 2026-11-26 under JT's pre-authorization.
    # #2563 (ADR-0019, 0081): when CJ_ACCOUNT_ROSTER_ENABLED=on, public.cj_account is authoritative and
    # CJ_BETA_DEMO_SUBJECTS_JSON serves only as an internal canary/synthetic override list without the 256 cap.
    if (type(demo) is not list or (not roster_on and len(demo)>MAX_DEMO_SUBJECTS)
            or any(type(s) is not str or re.fullmatch(r'm4-synthetic-demo-[a-z0-9]{12}',s) is None for s in demo)
            or len(set(demo))!=len(demo)
            or set(demo)!={s for s in subjects if s.startswith('m4-synthetic-demo-')}
            or (demo or roster_on) and not local_database_target()):
        raise ValueError('explicit HK local demo invitation subjects required')
    return subjects,frozenset(demo)


@dataclass(repr=False)
class Runtime:
    auth:Path
    context:object
    context_path:Path
    descriptors:list
    typed_memory:object=None
    subjects:frozenset=frozenset()
    memory_runtime:object=None
    typed_message_subjects:frozenset=frozenset()
    assembly_subjects:frozenset=frozenset()
    assembly_run_credential_subjects:frozenset=frozenset()
    assembly_model_stream_subjects:frozenset=frozenset()
    demo_subjects:frozenset=frozenset()
    demo_next_context:LocalRunContext|None=None
    demo_later_contexts:tuple=()
    worker:bool=False
    _database:SupabaseTestDatabase|None=field(default=None,init=False)

    @classmethod
    def load(cls,root,*,worker=False):
        authorization();root=Path(root)
        try:m4_limit_overrides()
        except BudgetUnknown:raise ValueError('explicit_m4_limits_required') from None
        signin_pool_memory()
        root.mkdir(mode=0o700,parents=True,exist_ok=True)
        subjects,demo_subjects=beta_subjects()
        assembly_subjects=frozenset()
        if ASSEMBLY_SUBJECTS in os.environ:
            selected=json.loads(os.environ[ASSEMBLY_SUBJECTS])
            if (type(selected) is not list or len(selected)!=2
                    or any(type(s) is not str or re.fullmatch(r'm4-synthetic-660-[a-f0-9]{12}-(zh|en)',s) is None
                           for s in selected)
                    or not frozenset(selected)<=frozenset(subjects)):
                raise ValueError('explicit_invited_bilingual_assembly_pair_required')
            zh,en=sorted(selected,reverse=True)
            if not zh.endswith('-zh') or not en.endswith('-en') or zh[:-2]!=en[:-2]:
                raise ValueError('explicit_invited_bilingual_assembly_pair_required')
            assembly_subjects=frozenset(selected)
        assembly_run_credential_subjects=_worker_assembly_pair(ASSEMBLY_RUN_CREDENTIAL_SUBJECTS,worker,
            assembly_subjects,'explicit_worker_assembly_run_credential_pair_required')
        assembly_model_stream_subjects=_worker_assembly_pair(ASSEMBLY_MODEL_STREAM_SUBJECTS,worker,
            assembly_subjects,'explicit_worker_assembly_model_stream_pair_required')
        typed_memory=None
        if TYPED_POLICY in os.environ or TYPED_POLICY_GZIP in os.environ:
            if worker:raise ValueError('typed_memory_policy_is_API_only')
            from cj_memory.typed_local import TypedConfiguration
            typed_memory=TypedConfiguration.from_bytes(typed_policy_bytes())
            if not account_roster_enabled() and not frozenset(typed_memory.collection.profiles)<=frozenset(subjects):
                raise ValueError('typed_memory_policy_outside_beta_invites')
        memory_runtime=None
        if MEMORY_RUN_POLICY in os.environ or MEMORY_RUN_POLICY_GZIP in os.environ:
            if not worker:raise ValueError('memory_run_policy_is_worker_only')
            from cj_memory.typed_runtime import TypedRuntimeConfiguration
            memory_runtime=TypedRuntimeConfiguration.from_bytes(memory_run_policy_bytes())
            selected=frozenset(memory_runtime.selections)
            if (selected!=frozenset(memory_runtime.collection.collection.profiles)
                    or (not account_roster_enabled() and not selected<=frozenset(subjects))):
                raise ValueError('explicit_memory_run_selection_for_beta_invites_required')
        planning=assembly_subjects|demo_subjects
        if worker and planning and (memory_runtime is None
                or not planning<=frozenset(memory_runtime.selections)):
            raise ValueError('assembly_requires_canonical_typed_worker')
        typed_message_subjects=frozenset()
        if TYPED_MESSAGE_SUBJECTS in os.environ:
            if worker:raise ValueError('typed_message_subjects_are_API_only')
            selected=json.loads(os.environ[TYPED_MESSAGE_SUBJECTS],object_pairs_hook=reject_duplicates(ValueError,'duplicate_typed_message_field'))
            if (typed_memory is None or type(selected) is not list or not selected
                    or any(type(s) is not str for s in selected) or len(set(selected))!=len(selected)
                    or not frozenset(selected)<=frozenset(typed_memory.collection.profiles)):
                raise ValueError('explicit_typed_message_policy_subjects_required')
            typed_message_subjects=frozenset(selected)
        auth=root/'auth';auth.mkdir(mode=0o700,exist_ok=True)
        public=decoded('CJ_BETA_SIGNING_PUBLIC_B64')
        parsed=serialization.load_pem_public_key(public)
        if not isinstance(parsed,rsa.RSAPublicKey) or parsed.key_size<2048:raise ValueError('beta_RSA_public_key_required')
        (auth/'public.pem').write_bytes(public)
        (auth/'invited.json').write_text(json.dumps(subjects))
        descriptors=[]
        if worker:
            private=decoded('CJ_BETA_SIGNING_PRIVATE_B64')
            key=serialization.load_pem_private_key(private,password=None)
            if not isinstance(key,rsa.RSAPrivateKey) or key.public_key().public_numbers()!=parsed.public_numbers():
                raise ValueError('matching_beta_signing_key_required')
            # Linux process memory, never a persisted PEM file. The established
            # token supplier consumes a path; /proc/self/fd reads this process's
            # own in-memory descriptor, with no secret bytes in the symlink.
            fd=os.memfd_create('g2c-beta-signing',0);os.fchmod(fd,0o600);os.write(fd,private);os.lseek(fd,0,0)
            target=auth/'private.pem'
            if target.is_symlink():target.unlink()
            if target.exists():raise ValueError('persisted_private_key_not_adopted')
            target.symlink_to('/proc/self/fd/'+str(fd));descriptors.append(fd)
        context_path=root/'run.json'
        raw=os.environ['CJ_BETA_RUN_CONTEXT_JSON']
        context_path.write_text(raw)
        context=load_run_context(context_path,require_active=not (demo_subjects or account_roster_enabled()))
        if context.version!='CJ-LOCAL-RUN@2':raise ValueError('registered_beta_run_context_required')
        next_context=None
        later=()
        if demo_subjects or account_roster_enabled():
            now=datetime.now(timezone.utc).timestamp()
            later=demo_later_periods(context,now);context,next_context=demo_periods(context,now)
        return cls(auth,context,context_path,descriptors,typed_memory,frozenset(subjects),memory_runtime,
                   typed_message_subjects,assembly_subjects,assembly_run_credential_subjects,assembly_model_stream_subjects,
                   demo_subjects,next_context,later,worker=worker)

    @property
    def planning_subjects(self):
        return self.assembly_subjects|self.demo_subjects

    def memory_configuration_for_scope(self,scope):
        if self.memory_runtime is None:
            return None
        if scope in {scope_for(ISSUER,subject) for subject in self.memory_runtime.selections}:
            return self.memory_runtime
        if account_roster_enabled() and scope.startswith('local:'+ISSUER+':m4-synthetic-demo-'):
            template=_template_subject(self.memory_runtime.selections)
            if template is not None:
                return self.memory_runtime.with_template(template)
        return None

    def database(self):
        authorization()
        if self._database is None:
            from cj_api.composition import CompositionUnavailable
            from cj_api.supabase_test_database import parse_pool_size
            # #2196: the worker may take its own (larger) pool; absent, both processes keep the shared size.
            name='CJ_BETA_DB_POOL_SIZE_WORKER' if self.worker and 'CJ_BETA_DB_POOL_SIZE_WORKER' in os.environ else 'CJ_BETA_DB_POOL_SIZE'
            try:pool_size=parse_pool_size(os.environ.get(name))
            except CompositionUnavailable:raise ValueError('bounded_beta_runtime_pool_required') from None
            local=local_database_target()
            ca=None if local else os.environ['CJ_SUPABASE_CA_FILE']
            self._database=SupabaseTestDatabase(os.environ['CJ_SUPABASE_RUNTIME_URI'],ca,run_context=self.context,
                travel_context=self.typed_memory is not None or self.memory_runtime is not None,
                needs_context=bool(self.planning_subjects) or account_roster_enabled(),transaction_guard=runtime_transaction,
                pool_size=pool_size,local_socket=local,account_roster=account_roster_enabled())
        return self._database

    def apple_revocation(self):
        """#2408: the confirmed-deletion hook handing an Apple code to the signer, only while the API offers `apple`."""
        from . import formal_signin
        if not (self.demo_subjects or account_roster_enabled()) or 'apple' not in formal_signin.enabled_methods():return None
        return formal_signin.forward_apple_revocation

    def app(self):
        import time
        key=decoded('CJ_BETA_HISTORY_B64',length=32)
        codec=AeadCursorCodec(keys={'local-history-v1':key},active_key_id='local-history-v1',version='local-history-v1',
            clock=lambda:int(time.time()),max_ttl_seconds=300,max_token_bytes=2048,max_plaintext_bytes=512,max_binding_bytes=2048)
        history=HistoryWireConfiguration(20,16384,1_000_000,CursorPolicy(codec,300,2048))
        database=self.database()
        for subject in self.subjects:
            with database.connect(scope_for(ISSUER,subject)) as connection:
                existing=connection.execute('SELECT 1 FROM cj_memory_scope LIMIT 1').fetchone()
            if existing and (self.typed_memory is None or subject not in self.typed_memory.collection.profiles):
                raise ValueError('existing_beta_memory_requires_explicit_policy')
        for subject in self.typed_message_subjects:
            if subject in self.demo_subjects:
                scope=scope_for(ISSUER,subject)
                with database.connect(scope) as connection:
                    if connection.execute('SELECT public.cj_account_scope_current(%s)',(scope,)).fetchone()==(False,):
                        continue
            if not database.travel_profile(scope_for(ISSUER,subject)):
                raise ValueError('original_typed_message_travel_profile_required')
        message_subjects=(None if self.typed_memory is None else
                          self.subjects-(frozenset(self.typed_memory.collection.profiles)-self.typed_message_subjects))
        needs_profile=os.environ.get('CJ_LOCAL_NEEDS_PROFILE')
        signer=ConfirmationSigner(decoded('CJ_BETA_CONFIRMATION_B64',length=32))
        roster_on=account_roster_enabled()
        cleanup=None
        planning=self.planning_subjects
        if planning:
            if not planning<=self.typed_message_subjects or needs_profile!='manual-v1':
                raise ValueError('assembly_requires_original_typed_message_and_manual_needs')
            cleanup=assembly_cleanup(database)
        elif roster_on and needs_profile=='manual-v1' and 'CJ_BETA_CLEANUP_B64' in os.environ:
            cleanup=assembly_cleanup(database)
        elif ASSEMBLY_CLEANUP & os.environ.keys():
            raise ValueError('cleanup_requires_explicit_assembly_pair')
        wrapped_typed_memory=None
        if self.typed_memory is not None:
            import logging
            from cj_api.local_lio_memory import pilot_write_configuration,require_pilot_write_configuration
            wrapped_typed_memory=pilot_write_configuration(
                self.typed_memory, None if roster_on else (self.demo_subjects or None))
            require_pilot_write_configuration(wrapped_typed_memory)
            logging.getLogger('cj_usage.audit').info(
                'TYPED_MEMORY_WRITE_GATE_ENFORCED profiles=%d unwrapped=0',
                len(wrapped_typed_memory.collection.profiles))
        template=_template_subject(wrapped_typed_memory.collection.profiles) if roster_on and wrapped_typed_memory is not None else None
        lio_memory_factory=None
        lio_profile_epoch_reader=None
        if (self.demo_subjects or roster_on) and wrapped_typed_memory is not None:
            from cj_api.lio_memory_routes import LioMemoryCards
            from cj_api.local_lio_memory import lio_candidates
            from cj_memory.epoch_projection import CurrentScopeEpochReader

            lio_profile_epoch_reader=(CurrentScopeEpochReader.for_api(
                database, wrapped_typed_memory, template_subject=template)
                if roster_on else CurrentScopeEpochReader.for_api(database, self.typed_memory))

            # #2519: M-3 titles (rich.memory.used) are read for the request's own scope, only for an account on both rosters
            # the API collects for (demo and typed memory); without this set the reader returned no title at all.
            title_scopes=frozenset(scope_for(ISSUER,subject) for subject in self.demo_subjects
                                   if subject in wrapped_typed_memory.collection.profiles)

            def _roster_subject_active(subject):
                if not roster_on:
                    return False
                scope=scope_for(ISSUER,subject)
                try:
                    with database.connect(scope) as connection:
                        return connection.execute(
                            "SELECT 1 FROM public.cj_account WHERE scope=%s AND state='active' "
                            "AND (expires_at IS NULL OR expires_at>clock_timestamp())",
                            (scope,),
                        ).fetchone() is not None
                except Exception as exc:
                    logging.getLogger('cj_usage.audit').warning(
                        'ACCOUNT_ROSTER_LOOKUP_FAILED error_type=%s', type(exc).__name__)
                    return False

            def lio_memory_factory(boundary):
                candidates=(lio_candidates(
                    database, boundary, self.demo_subjects, wrapped_typed_memory, scopes=title_scopes,
                    roster_check=_roster_subject_active, template_subject=template)
                    if roster_on else
                    lio_candidates(database, boundary, self.demo_subjects, wrapped_typed_memory, scopes=title_scopes))
                return LioMemoryCards(candidates.collection,candidates.current,read_present=candidates.messages_with_candidates)

        # #2657 batch 1: automatic save is abandoned, so the v4 undo routes for its receipts are never registered
        # (what CJ_LIO_TRIP_AUTOSAVE off gave).
        from cj_api.public_launch_runtime import DEFAULT_COST_LEDGER_PATH,PublicLaunchGuardRuntime
        v4_turns_mac_key=None
        v4_turns_bridge=None
        v4_turns_plan_factory=None
        if v4_turns_enabled():
            import hashlib
            import hmac
            from cj_api.lio_v4.execution_bridge import V4ExecutionBridge
            v4_turns_mac_key=hmac.new(key,b'g2c:v4-turns-request-mac:v1',hashlib.sha256).digest()
            v4_turns_bridge=V4ExecutionBridge(region='hk')
            v4_turns_plan_factory=v4_turns_bridge.build_plan_request_from_turn
        from cj_api.call_lio_gateway import CallLioGateway
        from cj_api.call_lio_routes import CallLioRuntimeService
        from cj_api.commerce.api import CommerceServices
        from cj_api.commerce.coupons import PostgresMemberCouponEngine
        from cj_api.commerce.trip_pass import PostgresTripPassStore
        from cj_api.voice_lens_budget import (
            PostgresVoiceDailySecondsStore,
            VoiceLensBudgetConfig,
            VoiceLensBudgetGuard,
        )
        from cj_api.voice_wallet import PostgresVoiceWalletService, VoiceWalletHttpServices

        call_lio_ws_ticket_secret=validate_call_lio_ticket_secret()
        voice_wallet=PostgresVoiceWalletService(connect_scoped=database.connect)
        voice_daily_seconds_store=PostgresVoiceDailySecondsStore(connect_scoped=database.connect)
        voice_budget_guard=VoiceLensBudgetGuard(
            config=VoiceLensBudgetConfig.from_env(os.environ),
            voice_seconds_store=voice_daily_seconds_store,
        )
        call_lio_service=CallLioRuntimeService(
            gateway=CallLioGateway(
                budget_guard=voice_budget_guard,
                wallet_port=voice_wallet,
                env=None,
                production_mode=True,
                ws_ticket_secret=call_lio_ws_ticket_secret,
            ),
            env=None,
        )
        voice_wallet_services=VoiceWalletHttpServices(
            wallet=voice_wallet,
            env_provider=lambda: os.environ,
        )
        commerce_services=CommerceServices(
            trip_pass_store=PostgresTripPassStore(connect_scoped=database.connect),
            coupon_engine=PostgresMemberCouponEngine(connect_scoped=database.connect),
            voice_wallet_service=voice_wallet,
            env_provider=lambda: os.environ,
        )
        lio_undo_sources=None
        selected_roster=self.demo_subjects if roster_on else (self.demo_subjects or None)
        planning_roster=planning if roster_on else (planning or None)
        app=create_local_app(conninfo_path=None,auth_dir=self.auth,database=database,run_context=self.context,
            confirmation_signer=signer,history_configuration=history,
            account_admission=True,needs_profile=needs_profile,message_subjects=message_subjects,
            existing_display_reads=True,cleanup_configuration=cleanup,
            cleanup_subjects=planning_roster,
            demo_dialogue_subjects=planning_roster,
            lio_dialogue_subjects=selected_roster,lio_memory_factory=lio_memory_factory,
            lio_calendar_subjects=selected_roster,
            lio_exploration_subjects=selected_roster,
            lio_profile_epoch_reader=lio_profile_epoch_reader,
            lio_rich_undo_sources=lio_undo_sources,apple_revocation=self.apple_revocation(),
            public_launch_guard=PublicLaunchGuardRuntime(cost_ledger_path=DEFAULT_COST_LEDGER_PATH),
            account_roster=roster_on,
            v4_turns_execution_bridge=v4_turns_bridge,
            v4_turns_plan_request_factory=v4_turns_plan_factory,
            v4_turns_mac_key=v4_turns_mac_key,
            v4_turns_require_restore_pin=True,
            voice_wallet_services=voice_wallet_services,
            call_lio_service=call_lio_service,
            commerce_services=commerce_services)
        if wrapped_typed_memory is not None:
            from cj_memory.typed_api import register_typed_routes
            register_typed_routes(app,database=database,auth_dir=self.auth,configuration=wrapped_typed_memory,
                **({'account_roster':True,'template_subject':template} if roster_on else {}))
        if planning or (roster_on and needs_profile=='manual-v1'):
            from cj_trip.local_needs_app import register_local_needs_routes
            from cj_trip.local_manual_app import register_local_manual_routes
            from cj_trip.local_structured_read import register_local_structured_read_routes
            roster_kw={'roster_fallback':True} if roster_on else {}
            register_local_needs_routes(app,database=database,auth_dir=self.auth,confirmation_signer=signer,
                planning_only=True,selected_subjects=planning,**roster_kw)
            register_local_manual_routes(app,database=database,auth_dir=self.auth,confirmation_signer=signer,
                editing_only=True,selected_subjects=planning,**roster_kw)
            register_local_structured_read_routes(app,database=database,auth_dir=self.auth,
                selected_subjects=planning,**roster_kw)
            if cleanup is not None:
                register_assembly_erasure(app,database,self.auth,cleanup,planning,**roster_kw)
        if self.demo_subjects or roster_on:
            # #2846: the trip reminder read, for the same subjects as the rich trip read; 404 unless
            # CJ_LIO_TRIP_REMINDERS=1 at request time.
            from cj_trip.local_reminder_read import register_local_reminder_routes
            register_local_reminder_routes(app,database=database,auth_dir=self.auth,
                selected_subjects=self.demo_subjects,**({'roster_fallback':True} if roster_on else {}))
            from .demo_login import register_demo_login
            register_demo_login(app)

        from cj_api.local_account_admission_v2 import permit_retirement_read_lease
        from cj_api.supabase_test_database import current_authorization,require_environment

        def require_current():
            current_authorization(local_socket=local_database_target())
            require_environment()

        lio_reads=lio_read_lease_paths()

        @app.middleware('http')
        async def retirement_lease(request,call_next):
            path=request.url.path
            if ((request.method=='POST' and path in ('/v1/messages','/v2/messages'))
                    or (request.method=='GET' and (path in ('/v1/run-events','/v2/run-events')
                        or self.typed_memory is not None and path=='/v2/memories' or path in lio_reads))):
                with permit_retirement_read_lease(database,require_current):
                    return await call_next(request)
            return await call_next(request)
        return app

    def close(self):
        if self._database is not None:self._database.close()
        for fd in self.descriptors:os.close(fd)
        self.descriptors.clear()


LIO_READ_PATHS=frozenset({'/v1/lio/timeline','/v2/lio/timeline','/v3/lio/timeline','/v2/lio/messages','/v3/lio/messages'})


def _template_subject(profiles):
    """Pick a deterministic template profile key for dynamic cj_account entries (demo prefix preferred)."""
    keys=sorted(profiles)
    if not keys:
        return None
    for key in keys:
        if key.startswith('m4-synthetic-demo-'):
            return key
    return keys[0]


def v4_turns_enabled(environ=None):
    """CJ_V4_TURNS_ENABLED ('off'/'on', default off): mount PgV4TurnStore + V4ExecutionBridge on /v2/turns."""
    env=os.environ if environ is None else environ
    value=env.get('CJ_V4_TURNS_ENABLED','off')
    if value not in ('off','on'):
        raise ValueError('explicit_v4_turns_enabled_off_or_on_required')
    return value=='on'


def validate_call_lio_ticket_secret(environ=None):
    """Validate CJ_CALL_LIO_TICKET_SECRET_B64 fail-closed (>=32 decoded bytes required when enabled & multi-worker)."""
    from cj_api.commerce.registry import is_multi_worker_runtime

    env=os.environ if environ is None else environ
    raw_enabled=env.get('CJ_CALL_LIO_ENABLED')
    if raw_enabled is None:
        enabled=False
    elif raw_enabled in ('off','0'):
        enabled=False
    elif raw_enabled in ('on','1'):
        enabled=True
    else:
        raise ValueError('explicit_call_lio_enabled_off_or_on_required')

    raw_secret=env.get('CJ_CALL_LIO_TICKET_SECRET_B64')
    multi_worker=is_multi_worker_runtime(env)
    if raw_secret is None or not raw_secret.strip():
        if enabled and multi_worker:
            raise ValueError('call_lio_ticket_secret_required_for_multi_worker')
        return None
    try:
        secret_bytes=base64.b64decode(raw_secret.strip(),validate=True)
    except ValueError:
        if enabled:
            raise ValueError('invalid_call_lio_ticket_secret_b64_min_32_bytes_required') from None
        return None
    if len(secret_bytes)<32:
        if enabled:
            raise ValueError('invalid_call_lio_ticket_secret_b64_min_32_bytes_required')
        return None
    return secret_bytes


def lio_read_lease_paths():
    """CJ_LIO_READ_LEASE=1: the Lio read-only GETs join the existing retirement read lease (default off: none do).

    Each admission check still reads the current retirement state; only the per-check connection is shared.
    """
    value=os.environ.get('CJ_LIO_READ_LEASE','0')
    if value not in ('0','1'):raise ValueError('explicit_lio_read_lease_0_or_1_required')
    return LIO_READ_PATHS if value=='1' else frozenset()


def runtime_transaction(cursor):
    from . import checkpoint
    checkpoint.runtime_transaction(cursor,Path(os.environ['CJ_DEPLOY_CONTROL']))


def cleanup_transaction(cursor,runtime_database):
    from . import checkpoint
    # Cleanup has no schema-metadata grants. Keep its shared transaction barrier
    # while the separately approved runtime login checks the signed DB identity.
    # Cleanup writes still use only the independent cleanup login and its RLS.
    cursor.execute('SELECT pg_advisory_xact_lock_shared(%s)',(checkpoint.RELEASE_LOCK,))
    with runtime_database._open_dedicated_runtime_connection() as runtime:
        checkpoint.require_release(runtime,Path(os.environ['CJ_DEPLOY_CONTROL']))


def cleanup_pin_descriptive_drift():
    """'on' lets a confirmed account deletion continue on its original registry when only reviewed descriptions changed."""
    value=os.environ.get(CLEANUP_PIN_DESCRIPTIVE_DRIFT,'off')
    if value not in ('on','off'):raise ValueError('explicit_cleanup_pin_descriptive_drift_on_or_off_required')
    return value


def assembly_cleanup(database):
    from cj_api.local_cleanup import Configuration
    from cj_api.supabase_cleanup import SupabaseCleanupConfiguration
    from cj_cleanup.device_v4 import TARGETS
    from cj_memory_withdrawal.account_cleanup import account_hooks

    key_id='hk-beta-assembly'
    inventory=('business/message','business/usage','business/memory-authoritative','business/trip-authoritative',
        'business/needs-current-planning','business/feedback-private-actions','business/cleanup-metadata',
        'business/memory-management-actions','business/service-requests','business/service-sessions','business/service-staff-audit','business/signin-identities','business/signin-staff-audit','checkpoints/run','memory-derived',*TARGETS,'external-processing')
    config=Configuration({key_id:decoded('CJ_BETA_CLEANUP_B64',length=32)},key_id,3600,inventory,
        Path(__file__).resolve().parents[2]/'backend/storage-registry.json',extra_hooks=account_hooks,control_records=True,
        pin_descriptive_drift=cleanup_pin_descriptive_drift())
    local=local_database_target()
    ca=None if local else Path(os.environ['CJ_SUPABASE_CA_FILE'])
    return SupabaseCleanupConfiguration(config,os.environ['CJ_SUPABASE_CLEANUP_URI'],ca,
        lambda cursor:cleanup_transaction(cursor,database),local_socket=local)


def register_assembly_erasure(app,database,auth_dir,configuration,subjects,*,roster_fallback=False):
    import uuid
    from cj_api.local_account_admission_v2 import account_checker_for
    from cj_api.supabase_cleanup import SupabaseCleanupRuntime
    from cj_cleanup.memory_payloads import hold_payloads,hooks
    from cj_memory.postgres import Repository
    from cj_memory_jobs.service import Service
    from cj_memory_withdrawal.erasure_api import register
    from cj_memory_withdrawal.erasure_driver_v2 import ErasureServiceV2
    from cj_message.auth_boundary import Boundary

    checker=(account_checker_for(auth_dir,database,selected_subjects=subjects,roster_fallback=True)
             if roster_fallback else account_checker_for(auth_dir,database,selected_subjects=subjects))
    boundary=Boundary(checker,lambda principal:database.message_repository(scope_for(principal.issuer,principal.subject)),
        lambda:uuid.uuid4().hex)

    def repository(principal,scope):
        return Repository(lambda:database.connect(scope),scope,typed_context=True,
            transaction_binder=lambda connection,cursor:connection.bind_scope(cursor))

    cleanup=SupabaseCleanupRuntime(database,configuration,scope_for)
    service=ErasureServiceV2(Service(boundary,repository),cleanup,hooks,hold_payloads=hold_payloads,
        max_sources=1000,max_jobs=1000,max_association_bytes=1_000_000)
    register(app,service)
