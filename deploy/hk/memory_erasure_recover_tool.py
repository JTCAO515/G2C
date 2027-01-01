"""Finish the 5 Hong Kong memory erasures stuck at business/message (R lane #3029; plan
coord/notes/r-recovery-5-erasures-plan.md, approved by the coordinator 1024). B segment.

Runs inside the live g2c-beta-api-1 container on the pinned image (S27.25, Refs #3653 RT-02/WP-05; PINNED_SOURCES): deploy/release-tools/memory-erasure-recover.py sends
it on stdin to `python -B -` behind a prelude of three assignments built on the host:

  API_IMAGE  the image id of g2c-beta-api-1 (printed back, never trusted)
  ARGUMENTS  {"mode": "dry-run" | "execute", "whitelist": null | [sha256(operation_id) hex, ...],
              "image": null | "sha256:<64 hex>"}
  SELECTION  the JSON line of the A segment (deploy/hk/memory_erasure_recover_select.py, the operator's READ ONLY
             read in g2c-beta-postgres-1): global counts plus, for every purpose 'memory' operation, its subject digest
             and operation id. These identifiers only travel the pipe; nothing here prints them.

Nothing but the image's own code writes: the hooks, Store.intent and Store.receipt of the image, through the
cleanup login cj_local_cleanup (SupabaseCleanupRuntime asserts it is no superuser, bypasses no RLS and owns no table;
Store asserts current_user) inside the deployment barrier every cleanup transaction takes. This file has no SQL that
writes and no operator connection. registry_bytes and blocked are never written.

Each operation is driven with a Coordinator whose current registry is that operation's OWN stored registry (pinned),
so Store.audit compares equal bytes and writes nothing, and Coordinator.request rebuilds the original requests byte
for byte. Before anything runs, the stored registry must equal the pinned S26 registry (unchanged on S27/S27.1/S27.2/S27.3/S27.4/S27.5/S27.6) byte for byte.
The S24 comparison tables below are historical (#3029 regression coverage only): the
reviewed per-target, per-key difference; REGISTRY_ADDED_TARGETS, whole leaves the image's registry and inventory add;
REGISTRY_OUTSIDE_KEYS, top-level keys outside the cleanup tree: nothing more and nothing less is accepted, and no
step target may differ beyond STEP_TARGET_KEYS on S24.

Per target the step state decides (plan 2.5):
  confirmed                      nothing
  pending (no row)               Coordinator.advance: intent -> hook -> receipt, the normal path
  in_progress with a result row  Coordinator.reconcile: reads the original result back, receipt confirmed
  in_progress, no result row     THE ONE PROTOCOL EXCEPTION (reviewed; JT approval): the hook and its result row are
                                 one transaction, so no result row proves the deletion never committed. The step's own
                                 stored request bytes are parsed, asserted byte-equal to Coordinator.request(...), and
                                 that target's hook executes them once (under the payload barrier for the three B
                                 targets), then Store.receipt. The step state, intent and request bytes are not changed
                                 by the tool; a step 'unknown' or 'failed' stops everything.
  business/cleanup-metadata in_progress WITH its result row (the hook committed, the receipt was lost; the plan and
                                 every request_bytes are erased, so Coordinator.reconcile can no longer be rebuilt):
                                 the image's Store.recover writes the result row's outcome, after asserting the 7 other
                                 steps confirmed and every in_progress step has its result row (review #3042).
An authority step in_progress with its result row counts as done for eligibility: its manifest and item are gone.
The three B targets run inside memory_barrier.hold_payloads exactly as erasure_driver_v2 does; when the barrier is not
ready (a worker holds the account) nothing is written for that operation and the exit code is 3.

Image: ARGUMENTS["image"] (the wrapper's --image, required with --execute) must equal API_IMAGE, the image id of the
running container, before any file or database access; else REFUSED image_mismatch. The pinned sources are
checked next (PINNED_SOURCES = S27_25_SOURCES; a different image refuses image_sources_not_pinned). A new Hong Kong image
needs this pin re-reviewed (#3304): deploy/release-tools/check-erasure-recover-pins.py compares it with any commit or image.

Dry run (no --execute) is read only: one REPEATABLE READ READ ONLY snapshot per operation as cj_local_cleanup. Row
locks are not allowed there, so require_plan/require_intent are mirrored by unlocked reads of the same predicates
(check_plan/check_intent); memory_payload_plan.read_plan (unlocked) runs as is. Printed: labels (the first 16 hex of
sha256(operation_id)) and in 'whitelist' the full sha256(operation_id), registry sha prefixes, target/table/state
names, counts and fixed refusal reasons or exception class names (plus SAFE_MESSAGES literals). Never printed: account, scope, subject, item,
source, run, message or operation identifiers, content or JSON values.

Execution also prints, per operation, `counts`: the rows affected by erasure (including record completion), read off
the cursor inside the hook's transaction and kept only when that transaction committed (#3084; the image's code is not
changed and nothing is counted by extra statements), in the dry run's per-table format. `counts_match_dry_run` compares
them with what a dry-run read of the same operation counted just before it ran: false when any executed target differs,
true when all 8 targets ran now and are equal, null otherwise (a target finished earlier, was reconciled or recovered,
or the prediction could not be read).

Exit codes: 0 done, 1 refused or failed, 3 payload barrier not ready.
"""
from contextlib import contextmanager
from hashlib import sha256
import json
import re
import sys

RESULT_DRYRUN = 'MEMORY_ERASURE_RECOVER_DRYRUN'
RESULT_DONE = 'MEMORY_ERASURE_RECOVER_DONE'
RESULT_REFUSED = 'MEMORY_ERASURE_RECOVER_REFUSED'
RESULT_FAILED = 'MEMORY_ERASURE_RECOVER_FAILED'
RESULT_BUSY = 'MEMORY_ERASURE_RECOVER_BARRIER_BUSY'

# backend/storage-registry.json, full sha256 of the file bytes (git show <commit>:backend/storage-registry.json).
S20_REGISTRY_SHA256 = 'ba8f35b11628f0b493ca64626fbf992267afb37f7433b215445a8016606501f0'   # d3258b21 (and S19 d44d21f2)
S21_REGISTRY_SHA256 = '899ad4a22258fd2132e3713dc797915eb5bba9dc866358fa9728e7e76e2854cc'   # 64d6a23a
S22_REGISTRY_SHA256 = '4e3f868625a24084f9eb707bdf6ced494499fd79135718a26c0a3b39f00f0363'   # a9451bcd0 (S22; S23 4d5cebfe is the same text)
S24_REGISTRY_SHA256 = '565e556b857f1e64dac214ea20e53bc2604d70607840afeaf48fd23f80a203c1'   # bf49cd6e9 (S24, historical)
# THE REVIEWED EXPECTED DIFFERENCE (coordinator 1024, requirement 2; re-reviewed for S24 in #3304). Stored registry sha256 ->
# {target: keys that differ from the historical S24 registry}. Exactly these (target, key) pairs must differ and
# nothing else in the whole document; a stored registry equal to the image's (no difference) is accepted and flagged.
# S21 -> S22: #2643 P-3 (cbba49b67, 3b82cba02, f78c57359) added two sensitive_fields lines and the retention_details
# memory_given and context_given to checkpoints/run; hook, protocol, objects and contract are unchanged.
# S22 -> S24 (a9451bcd0 -> bf49cd6e9; S23 is S22's text): two step targets of a memory erasure, business/message and
# business/trip-authoritative, differ in `objects` (table names) and `sensitive_fields` (description lines):
#   business/message          + cj_lio_turn_trace (#2646, 0069), cj_lio_chat_review_consent (#2790, 0070), + their lines
#   business/trip-authoritative + cj_journey, cj_journey_wish, cj_trip_ops_proposal, cj_trip_ops_basis (#2644, 0068) + a line
# Reviewed: no memory-purpose hook reads either key. memory_payloads.py, item_cleanup.py, hooks.py, hooks_v1_1.py (all
# unchanged S22 -> S24) carry registry_digest and entry_digest as opaque values; Store.require_plan/intent compare them with
# the operation's OWN stored (pinned) registry, which Coordinator.request also rebuilds from. The new tables are not touched
# by the memory purpose (the trace is blanked by cj_trace.erase_scope when a deletion is frozen, which is not this path).
# Protocols, hook availability, inventory, versions and retained controls stay equal (checked below).
#
# S20 -> S22 (the 5 Hong Kong operations were made on S20, before S21's 12-09 19:51Z cutover; the dry run of 12-11
# refused them on the inventory): the same checkpoints/run keys, plus #1883 (d26f2a7e3) which changed seven keys of
# business/signin-identities and added the whole leaf business/signin-staff-audit (REGISTRY_ADDED_TARGETS, also added to
# the Hong Kong cleanup inventory, deploy/hk/configuration.py assembly_cleanup). A memory erasure has no step on either
# (ORDER); STEP_TARGET_KEYS is checked per operation against its own targets.
_RUN_KEYS = frozenset({'sensitive_fields', 'retention_details'})
_DESCRIBED_KEYS = frozenset({'objects', 'sensitive_fields'})
REGISTRY_DIFFERENCES = {
    S22_REGISTRY_SHA256: {'business/message': _DESCRIBED_KEYS, 'business/trip-authoritative': _DESCRIBED_KEYS},
    S21_REGISTRY_SHA256: {'checkpoints/run': _RUN_KEYS,
                          'business/message': _DESCRIBED_KEYS, 'business/trip-authoritative': _DESCRIBED_KEYS},
    S20_REGISTRY_SHA256: {'checkpoints/run': _RUN_KEYS,
                          'business/message': _DESCRIBED_KEYS, 'business/trip-authoritative': _DESCRIBED_KEYS,
                          'business/signin-identities': frozenset({
                              'cleanup_hook', 'objects', 'principal_binding', 'restore_fence', 'retention',
                              'sensitive_fields', 'source'})},
}
# Stored registry sha256 -> leaf targets the image's registry AND the image's cleanup inventory have in addition, whole.
# Nothing else may differ in the inventory, the target set, the protocol versions or the retained controls.
REGISTRY_ADDED_TARGETS = {
    S22_REGISTRY_SHA256: frozenset(),
    S21_REGISTRY_SHA256: frozenset(),
    S20_REGISTRY_SHA256: frozenset({'business/signin-staff-audit'}),
}
# Stored registry sha256 -> top-level keys outside the cleanup tree that differ, whole. cj_cleanup.registry._freeze
# reads only 'version' and 'stores' (no backend code reads these keys): S20 -> S22 changed one principal_binding of
# staff_stores (jt-workbench-staff, #1883) and added public_stores (roadbook-place-cache, #2534, "not a CJ account
# cleanup target"); S22 -> S24 changed none. Each listed key must differ; 'version' and 'stores' never may be listed.
REGISTRY_OUTSIDE_KEYS = {
    S22_REGISTRY_SHA256: frozenset(),
    S21_REGISTRY_SHA256: frozenset(),
    S20_REGISTRY_SHA256: frozenset({'staff_stores', 'public_stores'}),
}
# Of the targets that differ (above), the only ones a memory erasure has a step on, and the only keys that may differ on
# each (reviewed with S21, coordinator 1024; business/message and business/trip-authoritative with S24, #3304).
STEP_TARGET_KEYS = {
    'checkpoints/run': _RUN_KEYS,
    'business/message': _DESCRIBED_KEYS,
    'business/trip-authoritative': _DESCRIBED_KEYS,
}
STEP_TARGETS_WITH_DIFFERENCE = frozenset(STEP_TARGET_KEYS)
WHITELIST_SIZE = 5
HEX64 = re.compile(r'[0-9a-f]{64}')
IMAGE = re.compile(r'sha256:[0-9a-f]{64}')
# The only exception messages ever printed: fixed literals of the pinned cleanup code (a test finds each one, quoted, in
# the pinned sources). Any other message, a KeyError's key say, prints as the class name alone.
SAFE_MESSAGES = frozenset({
    'cleanup hook unavailable', 'cleanup request binding mismatch', 'cleanup protocol mismatch',
    'confirmed cleanup selection mismatch', 'original cleanup invocation required', 'original cleanup intent unavailable',
    'cleanup plan unavailable', 'cleanup state unavailable', 'terminal cleanup result conflict',
    'original result binding mismatch', 'original result conflict', 'dedicated cleanup role required',
    'fresh cleanup connection required', 'cleanup connection unavailable', 'query original cleanup operation',
    'original memory payload binding unavailable', 'original physical payload barrier unavailable',
    'original payload proof conflict', 'prior copied source erasure unproven', 'prior original input erasure unproven',
    'copied source payload erasure unconfirmed', 'original input payload erasure unconfirmed',
    'earlier shared job lacks original B erasure proof', 'erased shared job payload reappeared',
    'original job copy erasure unconfirmed', 'unknown original model envelope', 'unknown original Memory context',
    'original model input unavailable', 'original immutable association corrupt', 'original immutable evidence corrupt',
    'original erasure history capture is incomplete', 'original history fence inventory is incomplete',
    'earlier original erasure domains unconfirmed', 'cleanup metadata awaits original results',
    'selected authoritative bytes retained', 'selected management action retained', 'selected origin retained',
    'original item cleanup domain unavailable', 'canonical item cleanup lock unavailable',
    'original complete history capture unavailable', 'original stopped item unavailable',
})
STATES = ('in_progress', 'unknown', 'failed', 'confirmed')
# S24 (bf49cd6e9) sha256 of the image files this tool runs. A different image refuses before any database access.
# S22 -> S24 (#3304): nine of the 43 S22 files changed (storage-registry.json, store.py, coordinator.py, erasure_service.py,
# account_cleanup.py, local_cleanup.py, local_app.py, configuration.py, memory/runtime.py), reviewed one by one in the PR; the
# three cj_trace files are new on the path (erasure_service now imports cj_trace, which loads recorder and redact).
S24_SOURCES = {
    'backend/storage-registry.json': S24_REGISTRY_SHA256,
    'backend/cleanup/cj_cleanup/core.py': '17b1b043aa80ad99299092e5f0f91a208ef8ad7c98dce019d0f814d56595a834',
    'backend/cleanup/cj_cleanup/hooks.py': '0fc4a4c1d55f274b07772664dd0c92aa0d7ea2f4262b525cf556aa64ca4ac4dd',
    'backend/cleanup/cj_cleanup/hooks_v1_1.py': '7b563e0ce0832d8b3ddda7486685ae19a54c5c8e2da1dde1e6167a9195ea8fd0',
    'backend/cleanup/cj_cleanup/registry.py': '5b67a422d521db140d793e6b592e1509739d773e03c36f926e96118e38747fc0',
    'backend/cleanup/cj_cleanup/store.py': 'b05cf978d6b6d01ebd2095595066758ec0199e1d87b9c1691d43937649bc5717',
    'backend/cleanup/cj_cleanup/coordinator.py': '1119122394c5e450deb40f70b858fd86c0c7a5bc1cd48aa9f8d948c92d36c51a',
    'backend/cleanup/cj_cleanup/postgres.py': '0d8d12087c0b316a1d3bbf06cd7955530a9e1863d96fe208a2bf11cca6770452',
    'backend/cleanup/cj_cleanup/memory_payloads.py': '3f93fbcb2e1adfca4f80aa6d1bedbed1835f3f4217cecd1524098d6d17039768',
    'backend/cleanup/cj_cleanup/memory_barrier.py': '3cf0528c5da393c4f8f309aa29e29505d1acf6cca807c790aea42f26a275ea86',
    'backend/cleanup/cj_cleanup/memory_payload_plan.py':
        'ca310ccd18bd10716a00b594f474510869fbec0816ad6be05cf75dcf650ac84c',
    'backend/cleanup/cj_cleanup/memory_inputs.py': 'a07e66578f523804088bd8aa36f9bd07e53c17cbb9614600d65234eed1c8ea47',
    'backend/cleanup/cj_cleanup/metadata_hook.py': '29b4eb32532b77916b16c74ddf9bd3a812ab0bd1ed3acb1770acae80aaed2ab3',
    'backend/cleanup/cj_cleanup/control_records.py': 'b9151fe08fd93a32c0b839979da40c918cfd8d5abecd299933c12d50d367d290',
    'backend/memory_withdrawal/cj_memory_withdrawal/erasure_service.py':
        'fc26223153767d8fbb1d28a5d4433f63b802b7a581c8c8b9f045db82378b79e6',
    'backend/memory_withdrawal/cj_memory_withdrawal/item_cleanup.py':
        '59f2424840f22938c17ff8e1334749ca2a6a8b8e7a863a69b2b79e7a6fa28a89',
    'backend/memory_withdrawal/cj_memory_withdrawal/association_reader.py':
        '7bfdd41b24d22023f5beb361acad116351079b72e66fa8b9ce8e68c594f44df7',
    'backend/memory_withdrawal/cj_memory_withdrawal/association_codec.py':
        '98d887837ba7bfdf5e99515aa6faec9cff52d9002d07fe554cb8f302e66e452d',
    'backend/memory_withdrawal/cj_memory_withdrawal/erasure_evidence.py':
        '3f3f31ae73b96eccdabae3d1a7f18b9ae8a4f0c4d1bc2cd6d85dce230a515f58',
    'backend/memory_withdrawal/cj_memory_withdrawal/account_cleanup.py':
        '0e23052fff9b241a89193e0040fd0a0de0fb1919a5a9fa326577afdf1706882f',
    'backend/memory/cj_memory/erasure_fence.py': 'c2fe294fbd229f89ae08569f710773225971387ba9f80d931027c653ffac807c',
    'backend/cj_api/local_cleanup.py': '7aa79c361ccb55d38b9d05002de9a23bf7d9aae3143de9746a9f3a7b561cb698',
    'backend/cj_api/supabase_cleanup.py': 'bf7828a3babbd0856d4dbf50fbaebd4b3d4f38cbe940d71ecf1ae01e0bc2cb7b',
    'backend/cj_api/local_app.py': 'dfacca7cb2b59e6e585602df5947f428c8afc1959579a6e3b1d1d5f16813a073',
    'deploy/hk/checkpoint.py': '836519acdbb0405e2d66a0d8019f39a2edd40da016b0661f33d71aeef22f804b',
    'deploy/hk/configuration.py': 'c60225822ecba235fca123b158245c5d5e0453297f45531d69074b87b550e473',
    'backend/cj_api/supabase_test_database.py': 'b47c4aa1f2a337dd31ba2c951149a53d17094673e10bf92e300f0647433675fb',
    'backend/strict_json/cj_strict_json/__init__.py':
        '8ca1c48a5558136e392326e8ccdb7314260c27035b3119af5791eb152751ed06',
    'backend/cj_api/local_account_admission_v2.py': '475134bacb2a893523e24c151af2da741003ef2fb326e98affab206ae6106c3d',
    'backend/auth/cj_auth/interfaces.py': '39711c9511c942274162fc4d32986a554147f8f32067ffd1e49e5aa94c9a0b9c',
    'backend/agent/cj_agent/draft.py': '9e1602d9b3a87deb1973db003d763500e2210da15ed3ffcee0a1a1fffcd6b3ca',
    'backend/memory/cj_memory/runtime.py': '7799fa23df5cf8701778ee29889312d8a1cfd77a4e03f1df143f218b6608e8bb',
    'backend/memory_jobs/cj_memory_jobs/postgres.py':
        '785426eb6f555d3188e47cb94f959ac5c9281d2e392686bf8cf878aeba39c12a',
    'backend/memory_jobs/cj_memory_jobs/consent.py': '14d9adc96849635a4459dea3f517ab3409c2a648e4892514a352acec37954a07',
    'backend/memory_jobs/cj_memory_jobs/ending.py': '94313dfa137c2290b42695f609f3ff393055333b6b6e88a800797f9203ef7a53',
    'backend/memory_jobs/cj_memory_jobs/decision_command.py':
        '96c7e3782948dae87ce08eea2e46da318a010dd1e7afc888e237692f3a51fc16',
    'backend/run/cj_run/payload_evidence.py': '999fa5fdaadc2178e98d8e7a56b7adab17f21876f7d7b0daa7ab135af558fd72',
    'backend/run/cj_run/background_store.py': 'a5d3166baecd4a03315243beed7d0db8efa0a4c119f57e361eab89a177bbce33',
    'backend/run/cj_run/background.py': 'a4458825dec66e6143af6a05cee07fae0350a75cfa8fe96f2456f6fdb77c6ffb',
    'backend/run/cj_run/background_v3.py': '9661aeca8f7cc2e6374f024fd8c9d8552180aac6c58c50622c5ddd71ea51f3d1',
    'backend/run/cj_run/account_stop.py': 'da61ad34091715c9926f66ce0b284e379d0c193682b3918eb447ae55f66f9871',
    'backend/run/cj_run/usage_binding.py': '1b6adf41420d5c81ab4867bbe407391e965d3901f64c36b52648266b01b0ff32',
    'backend/message/cj_message/domain.py': '2410f4f6e1bdb45efd1998eccbf152d33045e8a7ec8abc930ccd05592fc52dc6',
    'backend/trace/cj_trace/__init__.py': 'd5e2e3fc0c463755f21fb62f1e5f1444101b36de32387a81ea95e99521cecfed',
    'backend/trace/cj_trace/recorder.py': 'a66d8b873e1e0bb9abf1ef886c4cdb3e3b3a6f04b872ef547bbc559d597c16f0',
    'backend/trace/cj_trace/redact.py': '6290a2e5c50a206044501b8532afb1573a0f7f22da591ddbe48ae229bacef9f3',
}
# #3304: S26 source 0633624a444438387485f8bc482214d390e3ec50. No alternative image is accepted.
S26_REGISTRY_SHA256 = '37a458aee3b1c5d9f74d86dbc75c3af1ae95a673e08840bb291f2409486d5678'
S26_SOURCES = {
    **S24_SOURCES,
    'backend/cj_api/local_app.py': '581384c7553716c6d72b51ad8840202821bc4e5c68cba0024318eecb345e133b',
    'backend/cleanup/cj_cleanup/coordinator.py': '0a14f6e62b4f9cb83289419a9b1402429c4995a7dbc85fea453c9808186eaf73',
    'backend/cleanup/cj_cleanup/memory_inputs.py': '2e833c51bdac1a7f4a83e9cd8242118772dbb0312f52d14868b4ae493e874ff9',
    'backend/cleanup/cj_cleanup/store.py': '6b32d6f2166d76e7173eccf805215cdeaa21ab464ce49191d75d435c6880b732',
    'backend/memory_withdrawal/cj_memory_withdrawal/item_cleanup.py': '4874e389eb52a2590ebc00606b8b4e9a114e10664826b93b8839d499ef2b4284',
    'backend/storage-registry.json': S26_REGISTRY_SHA256,
    'deploy/hk/configuration.py': '9f1f64c1e01779476c063762ec9841d6c62e46e8c4868f86ebb39af60affa899',
}
# #3304: S27 source 380bb37cf59568c9df0143aa8b7abb631e597fb1. Only deploy/hk/configuration.py changed
# (CJ_LIO_HARNESS_DECISION registered, default off); backend/storage-registry.json stays S26_REGISTRY_SHA256.
S27_SOURCES = {
    **S26_SOURCES,
    'deploy/hk/configuration.py': 'f92827c06873d88120673d7538578620d30b12568d36de3990f2ac46b872a517',
}
# #3304: S27.1 (Refs #1702): only deploy/hk/configuration.py changed from S27 (four default-off switches registered:
# CJ_I18N_7LANG, CJ_I18N_ENABLED_LOCALES, CJ_I18N_PIVOT_SAFETY, CJ_LIO_MEMORY_PROSE);
# backend/storage-registry.json stays S26_REGISTRY_SHA256.
S27_1_SOURCES = {
    **S27_SOURCES,
    'deploy/hk/configuration.py': '4b6a2780e2addd72b5ac04b21bdc09c24ecee136eca532ffe0381d8b8fff16db',
}
# #3304: S27.2 (Refs #3549): only deploy/hk/checkpoint.py and backend/trace/cj_trace/redact.py changed from S27.1
# (bounded TTL caches in checkpoint.py; 5-locale/coordinate-array/bare-JWT redaction in redact.py).
# backend/storage-registry.json stays S26_REGISTRY_SHA256.
S27_2_SOURCES = {
    **S27_1_SOURCES,
    'deploy/hk/checkpoint.py': '8184d3db4f76d4338afb913a9c13349ee57782cbef218bcfd83e3fa6d0c8cd7c',
    'backend/trace/cj_trace/redact.py': 'd270b73d4174dbe0641d9b457638d3770e0dcfe3cc55be5af42e8071194e8a30',
}
# #3304: S27.3 (Refs #3548, #3581): deploy/hk/configuration.py (CJ_GUARD_MODEL_* registered in
# PERF_SWITCHES_WORKER) and backend/trace/cj_trace/redact.py (i18n regex & ASCII fast paths) changed from S27.2;
# backend/storage-registry.json stays S26_REGISTRY_SHA256.
S27_3_SOURCES = {
    **S27_2_SOURCES,
    'deploy/hk/configuration.py': '1958214a9244bc41e7ed22c7c6715ef34f933f63eee04e79043752ef28c3e7bb',
    'backend/trace/cj_trace/redact.py': 'e1d86133db1f298391e92ee9dccdc472e04231919b39e92170c5820766f0e2c5',
}
# #3304: S27.4 (Refs #3587): only deploy/hk/configuration.py changed from S27.3 (CJ_LIO_HARNESS_SAFETY_ENFORCE and
# CJ_LIO_HARNESS_TRIP_PLAN registered in LIO_SWITCHES); backend/storage-registry.json stays S26_REGISTRY_SHA256.
S27_4_SOURCES = {
    **S27_3_SOURCES,
    'deploy/hk/configuration.py': 'd55f4decac617fcc36471d6a8cf1e8c4aa6c9619a32fa1b33fea67e27b54644f',
}
# #3304: S27.5 (Refs #3588): only deploy/hk/configuration.py changed from S27.4 (CJ_LIO_HARNESS_SOURCED_ENFORCE
# registered in LIO_SWITCHES); backend/storage-registry.json stays S26_REGISTRY_SHA256.
S27_5_SOURCES = {
    **S27_4_SOURCES,
    'deploy/hk/configuration.py': '0c94cdf91df14a4593497ea4035dfe078dc34dc637168d91468fc793d2334c46',
}
# #3304: S27.6 (Refs #2401): only deploy/hk/configuration.py changed from S27.5 (wrap every typed memory profile with
# pilot_write_configuration and assert require_pilot_write_configuration); backend/storage-registry.json stays
# S26_REGISTRY_SHA256.
S27_6_SOURCES = {
    **S27_5_SOURCES,
    'deploy/hk/configuration.py': 'f5ccbd0caa1acbefa4a5011233de257369e0c19068175b63607fc71e59f2d1f0',
}
# #3304: S27.7 (Refs #3628): Commerce Wave C1 stages commerce_stores outside stores[] in backend/storage-registry.json
# and registers CommerceOrdersHook in backend/cj_api/local_cleanup.py (default off; stores[] inventory unchanged from S26).
S27_7_REGISTRY_SHA256 = '27c8ab15920d23268b124bc2f53017b749081d8be0c791584ed587c9ea17b48d'
S27_7_SOURCES = {
    **S27_6_SOURCES,
    'backend/cj_api/local_cleanup.py': '7a7813dc00a1f19af6be3f30e4a4677f376eb8b4f3d28e785e18793025252ec0',
    'backend/storage-registry.json': S27_7_REGISTRY_SHA256,
}
# #3304: S27.8 (Refs #3021): backend/cj_api/local_app.py registers the public read-only GET /v1/notice route
# (unauthenticated, no DB, no cleanup changes); backend/storage-registry.json stays S27_7_REGISTRY_SHA256.
S27_8_SOURCES = {
    **S27_7_SOURCES,
    'backend/cj_api/local_app.py': 'c4096d2ff649cd65039bc3d61e99955032921ed241340728ef686c4b67cdaf3d',
}
# #3304: S27.9 (Refs #3648): backend/cj_api/local_app.py installs PublicLaunchGuardMiddleware (default off via
# CJ_PUBLIC_LAUNCH_GUARD_ENABLED; account deletion/cleanup and order lookup/refund stay exempt) and
# deploy/hk/configuration.py registers the 11 #3648 switches and passes the HK cost ledger path (no cleanup or
# storage-registry change; backend/storage-registry.json stays S27_7_REGISTRY_SHA256).
S27_9_SOURCES = {
    **S27_8_SOURCES,
    'backend/cj_api/local_app.py': '9104dde04d265be07aeef4dfcb82d1da0c36242c8567f9e47322adab73ea4dae',
    'deploy/hk/configuration.py': '31c2aadd420de32a6e040a01cf253633608b6f059f88e6ba1247d346aa0c5ed8',
}
# #3304: S27.10 (Refs #3650 F1-3): deploy/hk/checkpoint.py adds 0080's read-only workbench roles
# ('cj_ops_metrics_ro', 'cj_ops_feedback_ro') to restore's clean-cluster role check (no cleanup, erasure,
# or storage-registry change; backend/storage-registry.json stays S27_7_REGISTRY_SHA256).
S27_10_SOURCES = {
    **S27_9_SOURCES,
    'deploy/hk/checkpoint.py': '7f7c09b09af9c9075f667db0b1b9d886a1085b775da7bc64fe1c4ae65b2ef723',
}
# #3304: S27.11 (Refs #2563, ADR-0019, migration 0081): registers cj_account in business/signin-identities (same
# cleanup target inventory), adds cj_account_provisioner to checkpoint.py clean-cluster check, adds default-off
# CJ_ACCOUNT_ROSTER_ENABLED support in configuration.py, supabase_test_database.py, local_account_admission_v2.py,
# and local_app.py.
S27_11_REGISTRY_SHA256 = 'c665806d187887372ac85a872f2d5fa26a76edb4ce04a6c3be7943e60d65d0ea'
S27_11_SOURCES = {
    **S27_10_SOURCES,
    'backend/storage-registry.json': S27_11_REGISTRY_SHA256,
    'backend/cj_api/local_account_admission_v2.py': '4a3914d20b316d0a03ea6198e2b8de8e644720963a852f2d9caf52496767de0f',
    'backend/cj_api/local_app.py': '70c0178e525069681af26ace69ca4a4bf4638fa4ab6ec46e4b8e4b9134e5d714',
    'backend/cj_api/supabase_test_database.py': '6d03de7f1c11d6de6a825c59fcc2007f0191c15829cc724de19cb6a174ca417e',
    'deploy/hk/checkpoint.py': 'a9c04f55ff974928288f3cd886973b4fd51293aa08d9efa6b165284ba727aee5',
    'deploy/hk/configuration.py': 'b624fd5813d30860fe088ae4d5e13411fb18be83aa0fb1cfe1069af41108f15c',
}
# #3304: S27.12 (Refs #3653, #2505): backend/cj_api/local_app.py exposes `recover_many` on the borrowed
# `sse_snapshot` run_repository wrapper for per-tenant batched SSE polling (zero cleanup, erasure, RLS, or
# storage-registry change; backend/storage-registry.json stays S27_11_REGISTRY_SHA256).
S27_12_SOURCES = {
    **S27_11_SOURCES,
    'backend/cj_api/local_app.py': 'd4da467b688608cdd417ce1261795259223b4e78151071edab2645bc9db2ea41',
}
# #3304: S27.13 (Refs #2563): exempt account_roster=True in create_local_app's existing_display_reads check
# (account_admission=True runtime/in-transaction retirement checks remain enforced) and preserve selected_subjects
# bounds on invited.json via explicit roster_fallback=True across local_app.py, local_account_admission_v2.py,
# and deploy/hk/configuration.py (zero cleanup, erasure, RLS, or storage-registry change;
# backend/storage-registry.json stays S27_11_REGISTRY_SHA256).
S27_13_SOURCES = {
    **S27_12_SOURCES,
    'backend/cj_api/local_account_admission_v2.py': 'ad72919bab5c6215248e9a56ccab4fefaf70c64a4454f7b2ff2d5be8fbb479fc',
    'backend/cj_api/local_app.py': '14778a6a5471f52d0b9c8e8c5018f3b34f616e4e3587ae77e3b8ef20e21949c7',
    'deploy/hk/configuration.py': '0672e4ace8337cc7596252ba43f6a3d039fd95a0246b575963470841728312cf',
}
# #3304: S27.14 (Refs #2505, #3653): deploy/hk/configuration.py registers default-off worker switches
# CJ_LIO_NO_THINK and CJ_LIO_PLAN_STREAM in LIO_SWITCHES (zero cleanup, erasure, RLS, or storage-registry change;
# backend/storage-registry.json stays S27_11_REGISTRY_SHA256).
S27_14_SOURCES = {
    **S27_13_SOURCES,
    'deploy/hk/configuration.py': 'eed255165d6adf99a79f4c63514c87a8ec85f1336974579b1922457bcec52df4',
}
# #3304: S27.15 (Refs #3653, Build 109 Phase 1-A, migrations 0082..0084): registers the Build 109 v4 Focus-First
# flat-closure tables (cj_dialogue_episode, cj_focus_frame, cj_decision_slot, cj_turn_binding, cj_turn_event,
# cj_v4_payload_registry, cj_v4_revoked_root) in business/trip-authoritative (same cleanup target inventory) and
# the singleton non-PII cj_v4_restore_fence_pin in public_stores; wires TripAuthorityAccountHook to delete all 7
# v4 tables under the cj-v4-scope-barrier lock before cj_journey; includes cj_v4_revoked_root in recovery/checkpoint
# irreversible fence verification.
S27_15_REGISTRY_SHA256 = '6abb5efa0b2fbee2a60cc03b1b37551f87d7e6e26c7cd4bdcbff50df47b04c6d'
S27_15_SOURCES = {
    **S27_14_SOURCES,
    'backend/storage-registry.json': S27_15_REGISTRY_SHA256,
    'backend/memory_withdrawal/cj_memory_withdrawal/account_cleanup.py':
        'fbf539fd0c72e8897561be204c73daac2a5134b5d11f4a3e28a03d999df868f9',
    'deploy/hk/checkpoint.py': '2846e927458ab20a8067a2d0271cb77b77a4222ccd79b8826bd85ec8e0168dcd',
}
# #3304: S27.16 (Refs #2969, Build 109 Phase 3-B): deploy/hk/configuration.py registers default-off worker switch
# CJ_LIO_HARNESS_V4_NO_LEGACY_FALLBACK in LIO_SWITCHES (zero cleanup, erasure, RLS, or storage-registry change;
# backend/storage-registry.json stays S27_15_REGISTRY_SHA256).
S27_16_SOURCES = {
    **S27_15_SOURCES,
    'deploy/hk/configuration.py': 'd3342272e28992d7512fcd872c84c4d8a544446327b5e998ed2bf09b946be9b9',
}
# #3304: S27.17 (Refs #35, #3653, P0-FIX-3): backend/cj_api/local_app.py and deploy/hk/configuration.py register
# default-off CJ_V4_TURNS_ENABLED (mounting PgV4TurnStore + V4ExecutionBridge on /v2/turns when 'on') and
# CJ_LIO_ANSWER_BLOCK_V2 in LIO_SWITCHES (zero cleanup, erasure, RLS, or storage-registry change;
# backend/storage-registry.json stays S27_15_REGISTRY_SHA256).
S27_17_SOURCES = {
    **S27_16_SOURCES,
    'backend/cj_api/local_app.py': 'f04a14e06fde7e5ca9ee025eca607d2ca70c392d36dec26642e95cdbba80e055',
    'deploy/hk/configuration.py': '0ddbbd0f61190bca7f3d45ba4749efa409e16fff9f58c1a9bfb2c2f158d337ec',
}
# #3304: S27.18 (Refs #3653, B110-1): deploy/hk/configuration.py registers default-off worker performance switches
# CJ_WORKER_NOTIFY_ADAPTIVE_BACKOFF and CJ_WORKER_DB_SESSION_REUSE in PERF_SWITCHES_WORKER and COMMON_ENV_NAMES,
# plus CJ_HK_PG_PROFILE in COMMON_ENV_NAMES (zero cleanup, erasure, RLS, or storage-registry change;
# backend/storage-registry.json stays S27_15_REGISTRY_SHA256).
S27_18_SOURCES = {
    **S27_17_SOURCES,
    'deploy/hk/configuration.py': 'ab032dd8f1808dc1c903217e1783402c8f634b87f203488da0e4a9cbc08fef81',
}
# #3304: S27.19 (Refs #3651, P0-FIX-5): backend/memory_withdrawal/cj_memory_withdrawal/item_cleanup.py wires
# TripDerivedItemHook.erase() to invoke public.cj_v4_cleanup_erase_roots(text, uuid[], text) for single-item
# memory erasure of v4 payload bytes under cj-v4-scope-barrier (storage-registry.json stays S27_15_REGISTRY_SHA256).
S27_19_SOURCES = {
    **S27_18_SOURCES,
    'backend/memory_withdrawal/cj_memory_withdrawal/item_cleanup.py':
        '387640c67c009a6010a5bee86a265a8464eaa76c7bfce529bc4b28069a9f1845',
}
# #3304: S27.20 (Refs #3645, B110-7): backend/trace/cj_trace/redact.py adds German ('de') health and religion
# PII redaction patterns to _I18N_HEALTH and _I18N_RELIGION (zero cleanup, erasure, RLS, or storage-registry change;
# backend/storage-registry.json stays S27_15_REGISTRY_SHA256).
S27_20_SOURCES = {
    **S27_19_SOURCES,
    'backend/trace/cj_trace/redact.py':
        '30bf13c3fd6f46a6c417a3f8c9cbec0db19bf98bfb91d0e8f4c6961943c51a04',
}
# #3304: S27.21 (Refs #2969, 2026-12-31 all-Qwen production switch):
#   - deploy/hk/configuration.py registers worker-only DashScope routing switches
#     (CJ_DASHSCOPE_REGION, CJ_DASHSCOPE_MODEL, CJ_DASHSCOPE_ANSWER_MODEL) in MODEL_SUPPLIER_KEYS /
#     DASHSCOPE_ROUTING_SWITCHES (zero cleanup, erasure, RLS, or storage-registry change).
#   - backend/cleanup/cj_cleanup/memory_inputs.py extends REGISTERED_MODELS with the 2 regions x 5
#     allowlisted DashScope Qwen tiers (cn-beijing & ap-southeast-1; qwen3.8-flash, qwen-plus,
#     qwen3.7-plus, qwen4-35b-a3b, qwen4-max) while keeping historical deepseek-flash so single-item
#     memory erasure continues to reconcile all past and future model envelopes.
#   - backend/storage-registry.json stays S27_15_REGISTRY_SHA256.
S27_21_SOURCES = {
    **S27_20_SOURCES,
    'backend/cleanup/cj_cleanup/memory_inputs.py':
        'ac05f5aeb53277bfea9256ff684b068539ccea9474a219775437fe72e9e6f12b',
    'deploy/hk/configuration.py':
        'ad80ba7d3ea5cd866488d5b2edae0ffa5ee527be7500749c44f08849ac45219e',
}
# #3304: S27.22 (Refs #2969, 2026-12-31 Harness-KB-1 switch registration):
#   - deploy/hk/configuration.py registers worker-only default-off switch CJ_LIO_HARNESS_KB_TOOLS
#     ('0'/'1', absent = off) in LIO_SWITCHES (zero cleanup, erasure, RLS, or storage-registry change).
#   - backend/storage-registry.json stays S27_15_REGISTRY_SHA256.
S27_22_SOURCES = {
    **S27_21_SOURCES,
    'deploy/hk/configuration.py':
        '14a3ee82840ae8755d0d7ae3b58dc03ae30aa924826069fa1b24f2b427d3980e',
}
# #3304: S27.23 (Refs #2969, 2027-01-01 Harness-KB-2 switch registration):
#   - deploy/hk/configuration.py registers worker-only default-off switch CJ_LIO_HARNESS_KB_VERIFY
#     ('0'/'1', absent = off) in LIO_SWITCHES (zero cleanup, erasure, RLS, or storage-registry change).
#   - backend/storage-registry.json stays S27_15_REGISTRY_SHA256.
S27_23_SOURCES = {
    **S27_22_SOURCES,
    'deploy/hk/configuration.py':
        'da91a90e7d734dd24c6b9046aecd18832ace88a212825131c7c85c93633ff897',
}
# #3304: S27.24 (Refs #2969, 2027-01-01 Harness-KB-3 switch registration):
#   - deploy/hk/configuration.py registers worker-only default-off switch CJ_LIO_HARNESS_TIERED_QWEN
#     ('0'/'1', absent = off) in LIO_SWITCHES (zero cleanup, erasure, RLS, or storage-registry change).
#   - backend/storage-registry.json stays S27_15_REGISTRY_SHA256.
S27_24_SOURCES = {
    **S27_23_SOURCES,
    'deploy/hk/configuration.py':
        '5e098405d5f9605dc8845fe25f82fe41572fe4a7ef2e854e4101c1ce980ff491',
}
# #3304: S27.25 (Refs #3653, 2027-01-01 WP-05 RT-02/RT-22/EX-03 switch registration):
#   - deploy/hk/configuration.py registers default-off switch CJ_LIO_DOMAIN_KB_ENABLED ('off'/'on',
#     absent = off) in LIO_SWITCHES and updates 8-locale / cn-beijing baseline comments (zero cleanup,
#     erasure, RLS, or storage-registry change).
#   - backend/storage-registry.json stays S27_15_REGISTRY_SHA256.
S27_25_SOURCES = {
    **S27_24_SOURCES,
    'deploy/hk/configuration.py':
        '29231049bea9b1148404c0ac77b6e096af2b553bf218c9e80bb01bdd97c5fc86',
}
# #3304: S27.26 (Refs #3651, #3653, 2027-01-01 Wave 4 HK Call Lio host wiring — RT-02/RT-06/RT-33):
#   - deploy/hk/configuration.py registers API-only CALL_LIO_API_SECRETS (CJ_DASHSCOPE_CN_API_KEY,
#     CJ_DASHSCOPE_API_KEY, CJ_CALL_LIO_TICKET_SECRET_B64) and default-off CALL_LIO_SWITCHES
#     (CJ_CALL_LIO_ENABLED, CJ_VOICE_WALLET_ENABLED, CJ_VOICE_DAILY_BUDGET_USD, CJ_CALL_LIO_REALTIME_MODEL),
#     enforces fail-closed >=32-byte Base64 ticket secret validation when enabled with CJ_API_PROCESSES > 1,
#     and injects PostgresVoiceWalletService + PostgresVoiceDailySecondsStore (+ PostgresTripPassStore /
#     PostgresMemberCouponEngine) into create_local_app().
#   - backend/cj_api/local_app.py forwards optional voice_wallet_services / call_lio_service / commerce_services
#     to create_composed_app() (zero cleanup, erasure, RLS, or storage-registry change).
#   - backend/storage-registry.json stays S27_15_REGISTRY_SHA256.
S27_26_SOURCES = {
    **S27_25_SOURCES,
    'backend/cj_api/local_app.py':
        '0d98eea167a0f89ed15a33f5631d1fd5116f63a611297e6fe434b6184896fc9d',
    'deploy/hk/configuration.py':
        '228f44eb455abbf29eea91c8a4e3553bf67f8ead1c09a8597c266a090e3d121e',
}
PINNED_SOURCES = S27_26_SOURCES


class Refused(Exception):
    """A precondition does not hold: nothing was written by this run."""
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class Stop(Exception):
    """Execution stopped at one operation and target; earlier steps stay as the protocol left them."""
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class Busy(Exception):
    """The payload barrier was not ready for this operation: nothing was written for it."""


def label(operation_id):
    return digest_of(operation_id)[:16]


def digest_of(operation_id):
    return sha256(operation_id.encode('utf-8')).hexdigest()


def _safe(error):
    text = str(error) if isinstance(error, Exception) and len(error.args) == 1 and type(error.args[0]) is str else None
    return type(error).__name__ + (': ' + text if text in SAFE_MESSAGES else '')


# ----------------------------------------------------------------------------------------------- registry comparison
def _document(raw):
    from cj_strict_json import reject_duplicates
    return json.loads(raw.decode('utf-8'), object_pairs_hook=reject_duplicates(ValueError, 'duplicate registry key'))


def _leaves(document):
    """{target: leaf node} with the walk of cj_cleanup.registry._freeze (the control catalog store is not walked:
    the stripped whole-document comparison covers it)."""
    from cj_cleanup.control_records import STORE
    found = {}

    def walk(node, parent=''):
        target = parent + node['id']
        nested = [child for child in node.get('objects', []) if type(child) is dict]
        if nested:
            for child in nested:
                walk(child, target + '/')
        else:
            found[target] = node
    for store in document['stores']:
        if store.get('id') != STORE:
            walk(store)
    return found


def _strip(document, pairs):
    """A deep copy without the (target, key) pairs: what must then be equal byte for byte as JSON."""
    copy = json.loads(json.dumps(document))
    leaves = _leaves(copy)
    for target, keys in pairs.items():
        node = leaves.get(target)
        if node is not None:
            for key in keys:
                node.pop(key, None)
    return copy


def _outside(document, keys):
    """The document without the top-level `keys` (a copy)."""
    return {key: value for key, value in document.items() if key not in keys}


def _drop(document, targets):
    """A deep copy without the leaf nodes `targets` (each removed whole from its parent's objects). Refused unless
    every one of them is found exactly once as a leaf."""
    from cj_cleanup.control_records import STORE
    copy = json.loads(json.dumps(document))
    dropped = []

    def walk(node, parent=''):
        target = parent + node['id']
        children = node.get('objects', [])
        if not any(type(child) is dict for child in children):
            return
        kept = []
        for child in children:
            name = target + '/' + child['id']
            if name in targets and not any(type(x) is dict for x in child.get('objects', [])):
                dropped.append(name)
                continue
            walk(child, target + '/')
            kept.append(child)
        node['objects'] = kept
    for store in copy['stores']:
        if store.get('id') != STORE:
            walk(store)
    if sorted(dropped) != sorted(targets):
        raise Refused('registry_difference_outside_leaves')
    return copy


def registry_difference(stored, current, targets=None, info=None):
    """Compare one operation's stored (pinned) FrozenRegistry with the image's. Refused unless the difference is
    exactly the reviewed one for that stored sha256, or none at all. `targets`: the operation's own targets (default
    the memory erasure ORDER); none of them may differ but in the STEP_TARGET_KEYS. `info` (a dict) is filled
    with the sha prefixes first, so a refusal still reports which stored registry it was."""
    stored_sha, current_sha = sha256(stored.raw).hexdigest(), sha256(current.raw).hexdigest()
    info = {} if info is None else info
    info.update(registry_sha16=stored_sha[:16], equals_s21=stored_sha == S21_REGISTRY_SHA256,
                equals_current=stored_sha == current_sha, current_sha16=current_sha[:16])
    if stored.gaps or current.gaps:
        raise Refused('registry_gaps')
    if stored_sha == current_sha:
        allowed, added, outside = {}, frozenset(), frozenset()
    elif current_sha == S26_REGISTRY_SHA256:
        # #3340 changed the memory-authoritative hook. Drain old operations before cutover.
        # Never consult S24's exceptions, even for an incomplete operation target set.
        raise Refused('registry_unreviewed')
    elif stored_sha in REGISTRY_DIFFERENCES:
        allowed, added = REGISTRY_DIFFERENCES[stored_sha], REGISTRY_ADDED_TARGETS[stored_sha]
        outside = REGISTRY_OUTSIDE_KEYS[stored_sha]
    else:
        raise Refused('registry_unreviewed')
    if outside & {'version', 'stores'}:
        raise Refused('registry_difference_outside_leaves')
    if targets is None:
        from cj_memory_withdrawal.erasure_service import ORDER
        targets = ORDER
    on_steps = (set(allowed) | added) & set(targets)
    if on_steps & added or any(t not in STEP_TARGET_KEYS or not allowed[t] <= STEP_TARGET_KEYS[t] for t in on_steps):
        raise Refused('registry_difference_on_erasure_target')
    if (stored.versions, stored.retained_controls) != (current.versions, current.retained_controls):
        raise Refused('registry_inventory_or_versions_differ')
    if set(stored.inventory) & added or set(current.inventory) != set(stored.inventory) | added:
        raise Refused('registry_inventory_or_versions_differ')
    old = {e.registry_id: e for e in stored.entries}
    new = {e.registry_id: e for e in current.entries}
    if set(old) & added or set(new) != set(old) | added:
        raise Refused('registry_targets_differ')
    for target in old:
        if (old[target].protocol, old[target].hook_available) != (new[target].protocol, new[target].hook_available):
            raise Refused('registry_protocol_or_hook_differs')
    old_doc, new_doc = _document(stored.raw), _document(current.raw)
    old_leaves, new_leaves = _leaves(old_doc), _leaves(new_doc)
    missing = object()
    changed = {}
    for target in sorted(set(old_leaves) | set(new_leaves) - added):
        a, b = old_leaves.get(target, {}), new_leaves.get(target, {})
        keys = {key for key in set(a) | set(b) if a.get(key, missing) != b.get(key, missing)}
        if keys:
            changed[target] = frozenset(keys)
    if changed != allowed:
        raise Refused('registry_difference_not_reviewed')
    if any(old_doc.get(key, missing) == new_doc.get(key, missing) for key in outside):
        raise Refused('registry_difference_not_reviewed')
    if _outside(_strip(old_doc, allowed), outside) != _outside(_strip(_drop(new_doc, added), allowed), outside):
        raise Refused('registry_difference_outside_leaves')
    versions_changed = {t for t in old if old[t].version != new[t].version}
    if versions_changed != set(allowed):
        raise Refused('registry_entry_digest_mismatch')
    info.update(allowed_difference=bool(allowed),
                difference={t: sorted(k) for t, k in sorted(allowed.items())})
    if added or outside:
        info.update(added_targets=sorted(added), outside_keys=sorted(outside))
    return info


# ------------------------------------------------------------------------------------------- unlocked predicates
def check_plan(cursor, request):
    """store.require_plan's predicate without FOR SHARE (a READ ONLY snapshot cannot lock rows). Raises Refused."""
    from cj_cleanup.store import _load_operation
    purpose, manifest, blocked, plan, targets = _load_operation(cursor, request.subject_digest, request.operation_id)
    entry = next((e for e in manifest.entries if e.registry_id == request.target), None)
    if (blocked or manifest.gaps or plan is None or request.target not in targets
            or entry is None or not entry.hook_available
            or (purpose, manifest.digest, entry.version, entry.protocol) != (
                request.selection.kind, request.registry_digest, request.entry_digest, request.protocol)
            or plan.get(request.target) != {'domain_scope': request.domain_scope,
                                             'selection': request.selection.to_dict()}):
        raise Refused('original_plan_unavailable')


def check_intent(cursor, request):
    """store.require_intent's predicate without FOR SHARE. Raises Refused."""
    check_plan(cursor, request)
    cursor.execute('SELECT invocation_id,request_digest,request_bytes,state FROM cj_cleanup_step '
                   'WHERE subject_digest=%s AND operation_id=%s AND target=%s',
                   (request.subject_digest, request.operation_id, request.target))
    row = cursor.fetchone()
    if (row is None or row[0] != request.invocation_id or row[1] != request.digest
            or row[2] is None or bytes(row[2]) != request.original_utf8 or row[3] != 'in_progress'):
        raise Refused('original_intent_unavailable')


# ------------------------------------------------------------------------------------------------ one operation
class Operation:
    """What one snapshot read of one operation found. Identifiers stay in memory; report() prints none."""

    def __init__(self, row):
        self.subject = row['subject_digest']
        self.operation_id = row['operation_id']
        self.digest = digest_of(self.operation_id)
        self.label = self.digest[:16]
        self.selected = row
        self.refusals = []
        self.info = {}
        self.counts = {}
        self.read_plan = None
        self.states = {}
        self.results = {}
        self.association_raw = None
        self.pinned = None
        self.tally = Tally()

    def refuse(self, reason):
        if reason not in self.refusals:
            self.refusals.append(reason)


def _owner(scope):
    from cj_api.local_app import ISSUER
    prefix = 'local:' + ISSUER + ':'
    if type(scope) is not str or not scope.startswith(prefix) or not scope.removeprefix(prefix):
        raise Refused('owner_scope_unavailable')
    return scope.removeprefix(prefix)


def principal_for(scope, subject_digest):
    """The account's principal as Runtime.original rebuilds it: local issuer and audience, checked against the
    operation's subject digest (a different issuer/audience cannot match: refused, never guessed)."""
    from cj_api.local_app import ISSUER, AUDIENCE
    from cj_api.local_account_admission_v2 import subject_digest as digest_for
    from cj_auth.interfaces import TrustedPrincipal
    principal = TrustedPrincipal(ISSUER, _owner(scope), AUDIENCE, 0, 0, 0)
    if digest_for(principal) != subject_digest:
        raise Refused('principal_subject_mismatch')
    return principal


def expected_plan(scope, subject_digest, selection):
    from cj_agent.draft import trip_scope_for
    from cj_memory_withdrawal.erasure_service import ORDER
    return {target: dict(domain_scope=trip_scope_for(scope) if target == 'business/trip-authoritative' else
                         subject_digest if target == 'business/cleanup-metadata' else scope,
                         selection=selection.to_dict()) for target in ORDER}


def requests_for(store, pinned, operation_id, plan, selection):
    """The original requests, rebuilt by Coordinator.request against the operation's own registry."""
    from cj_cleanup.coordinator import Coordinator
    from cj_memory_withdrawal.erasure_service import ORDER
    coordinator = Coordinator(store, lambda: pinned, {})
    return {t: coordinator.request(operation_id, t, plan[t]['domain_scope'], selection) for t in ORDER}


def metadata_recoverable(states, results, plan, request_bytes):
    """Preconditions for Store.recover (review #3042): business/cleanup-metadata is the one step left, in_progress
    with its result row; the 7 others confirmed; every in_progress step has a result row (Store.recover would write
    'unknown' for one without); the plan and every request erased by the metadata hook. Raises Refused."""
    from cj_memory_withdrawal.erasure_service import ORDER
    metadata = 'business/cleanup-metadata'
    if states.get(metadata) != 'in_progress' or not results.get(metadata):
        raise Refused('metadata_recover_state_unexpected')
    if set(states) != set(ORDER) or any(states[t] != 'confirmed' for t in ORDER if t != metadata):
        raise Refused('metadata_recover_others_not_confirmed')
    if any(state == 'in_progress' and not results.get(t) for t, state in states.items()):
        raise Refused('metadata_recover_result_missing')
    if plan is not None or any(raw is not None for raw in request_bytes):
        raise Refused('metadata_recover_metadata_not_erased')


def inspect(runtime, current, row, *, dry_run):
    """One READ ONLY snapshot of one operation (cleanup login). Fills Operation; refusals are collected, not raised."""
    from cj_cleanup.hooks_v1_1 import Selection
    from cj_cleanup.store import _load_operation
    from cj_memory_withdrawal.erasure_service import ORDER
    from cj_memory_withdrawal.association_codec import parse_original
    from cj_memory.erasure_fence import require_coverage
    from cj_memory.runtime import RuntimeDenied
    from cj_memory_jobs.postgres import encode
    op = Operation(row)
    store = runtime.store(op.subject)
    try:
        with store.snapshot(op.operation_id) as cur:
            if cur.execute("SELECT current_setting('transaction_read_only')").fetchone() != ('on',):
                raise Refused('read_only_snapshot_required')
            purpose, pinned, blocked, plan, targets = _load_operation(cur, op.subject, op.operation_id)
            op.pinned = pinned
            op.info['blocked'] = blocked
            if purpose != 'memory':
                raise Refused('purpose_not_memory')
            if blocked:
                raise Refused('operation_blocked')
            registry_difference(pinned, current, targets, op.info)
            cur.execute('SELECT s.target,s.invocation_id,s.request_digest,s.request_bytes,s.state,'
                        'EXISTS(SELECT 1 FROM cj_cleanup_domain_result r WHERE (r.subject_digest,r.operation_id,'
                        'r.invocation_id)=(s.subject_digest,s.operation_id,s.invocation_id)) '
                        'FROM cj_cleanup_step s WHERE s.subject_digest=%s AND s.operation_id=%s',
                        (op.subject, op.operation_id))
            steps = {r[0]: r[1:] for r in cur.fetchall()}
            op.states = {t: steps[t][3] for t in steps}
            op.results = {t: bool(steps[t][4]) for t in steps}
            if set(targets) != set(ORDER) or len(targets) != len(ORDER):
                raise Refused('targets_differ')
            if set(steps) - set(ORDER):
                raise Refused('unexpected_step')
            if any(state not in STATES for state in op.states.values()):
                raise Refused('step_state_unavailable')
            for state in ('unknown', 'failed'):
                if state in op.states.values():
                    raise Refused('step_' + state)
            pattern = [op.states.get(t, 'pending') for t in ORDER]
            confirmed = 0
            while confirmed < len(ORDER) and pattern[confirmed] == 'confirmed':
                confirmed += 1
            rest = pattern[confirmed:]
            if rest and not (rest[0] in ('in_progress', 'pending') and all(s == 'pending' for s in rest[1:])):
                raise Refused('step_order_unexpected')
            op.info['complete'] = confirmed == len(ORDER)
            op.info['steps'] = {t: op.states.get(t, 'pending') for t in ORDER}
            op.info['message_results'] = int(op.results.get('business/message', False))
            if op.info['complete']:
                return op
            if op.states.get('business/cleanup-metadata') == 'in_progress' and op.results['business/cleanup-metadata']:
                # The metadata hook committed (plan and every request erased with its result row) and the receipt was
                # lost: only the image's Store.recover can still write the actual result (review #3042, blocker 1).
                metadata_recoverable(op.states, op.results, plan, [steps[t][2] for t in steps])
                op.info['metadata_recover'] = True
                op.read_plan = 'not_needed'
                return op
            if plan is None:
                raise Refused('plan_unavailable')
            selection_value = plan.get('business/message', {}).get('selection')
            try:
                selection = Selection.from_dict(selection_value)
            except Exception:
                raise Refused('selection_unavailable') from None
            scope = plan['business/message'].get('domain_scope')
            principal_for(scope, op.subject)
            if selection.kind != 'memory' or plan != expected_plan(scope, op.subject, selection):
                raise Refused('plan_differs')
            requests = requests_for(store, pinned, op.operation_id, plan, selection)
            for target in ORDER:
                state = op.states.get(target, 'pending')
                if target in steps:
                    invocation, request_digest, request_bytes = steps[target][:3]
                    request = requests[target]
                    if (invocation, request_digest) != (request.invocation_id, request.digest):
                        raise Refused('step_request_differs')
                    if request_bytes is None or bytes(request_bytes) != request.original_utf8:
                        raise Refused('step_request_bytes_differ')
                if state == 'in_progress':
                    check_intent(cur, requests[target])
                elif state == 'pending':
                    check_plan(cur, requests[target])
            # Confirmed, or in_progress with its result row: either way the authority hook's deletion committed and the
            # manifest and item are gone (receipt lost: drive() reconciles it). Review #3042, blocker 1.
            authority_done = (op.states.get('business/memory-authoritative') == 'confirmed'
                              or op.results.get('business/memory-authoritative', False))
            if authority_done:
                op.read_plan = 'not_needed'   # the three B targets are confirmed before authority (step order)
            cur.execute("SELECT set_config('cj.cleanup_scope',%s,true),set_config('cj.cleanup_purpose','memory',true)",
                        (scope,))
            cur.execute('SELECT association,association_sha256,evidence,evidence_sha256 FROM cj_memory_erasure_manifest '
                        'WHERE scope=%s AND operation_id=%s', (scope, op.operation_id))
            manifest = cur.fetchone()
            cur.execute('SELECT status,version FROM cj_memory_item WHERE scope=%s AND item_id=%s',
                        (scope, selection.item_id))
            item = cur.fetchone()
            cur.execute('SELECT 1 FROM cj_memory_scope WHERE scope=%s', (scope,))
            op.info['memory_scope'] = cur.fetchone() is not None
            op.info['manifest'] = manifest is not None
            op.info['item'] = 'absent' if item is None else item[0] if item[0] in (
                'active', 'candidate', 'disabled', 'withdrawn') else '<other>'
            op.info['item_version_matches'] = item is not None and item[1] == selection.item_version
            if authority_done:
                if manifest is not None or item is not None:
                    raise Refused('authority_confirmed_but_rows_remain')
            else:
                if not op.info['memory_scope']:
                    raise Refused('memory_scope_absent')
                if manifest is None:
                    raise Refused('manifest_absent')
                raw = bytes(manifest[0])
                if sha256(raw).hexdigest() != manifest[1]:
                    raise Refused('manifest_corrupt')
                parse_original(raw, requests['business/message'], scope)
                association = json.loads(raw)
                if encode(association) != raw:
                    raise Refused('manifest_not_canonical')
                op.association_raw = raw
                if item is None or item[0] != 'withdrawn' or item[1] != selection.item_version:
                    raise Refused('item_not_withdrawn_at_selected_version')
            try:
                require_coverage(cur, scope, op.operation_id, selection.item_version, selection.scope_epoch,
                                 op.association_raw)
            except RuntimeDenied:
                raise Refused('coverage_unavailable') from None
            if dry_run and not authority_done:
                _dry_counts(cur, op, scope, requests, association, manifest)
            op.scope, op.plan, op.selection, op.requests = scope, plan, selection, requests
    except Refused as refusal:
        op.refuse(refusal.reason)
    except Exception as error:   # a Denied/Unavailable of the image code: class (and a fixed literal) only
        op.refuse('inspect_' + type(error).__name__)
        op.info['inspect_error'] = _safe(error)
    return op


def _dry_counts(cur, op, scope, requests, association, manifest):
    """What the three B hooks would touch: memory_payload_plan.read_plan of the image (unlocked), counted only."""
    from cj_cleanup.core import digest
    from cj_cleanup.memory_payload_plan import read_plan
    from cj_memory_withdrawal.erasure_evidence import parse_original as parse_evidence
    if all(op.states.get(t) == 'confirmed' for t in ('business/message', 'checkpoints/run', 'business/usage')):
        op.read_plan = 'not_needed'
        return
    request = requests['business/message']
    cur.execute("SELECT set_config('cj.cleanup_target',%s,true),set_config('cj.cleanup_invocation',%s,true)",
                (request.target, request.invocation_id))
    try:
        plan = read_plan(cur, scope, association)
    except Exception as error:
        op.read_plan = _safe(error)
        op.refuse('read_plan_' + type(error).__name__)
        return
    op.read_plan = 'ok'
    references = {}
    for reference in plan.references:
        key = reference.table + (':erase' if reference.payload is not None else ':verify_erased')
        references[key] = references.get(key, 0) + 1
    pairs = {(m.message_id, m.run_id) for m in plan.messages.values() if m.run_id in plan.related}
    cur.execute('SELECT message_id,run_id FROM cj_message_delivery WHERE scope=%s', (scope,))
    deliveries = sum(1 for row in cur.fetchall() if (row[0], row[1]) in pairs)
    inputs = {}
    for entry in plan.inputs:
        key = entry.table + (':verify_erased' if entry.erased else ':erase')
        inputs[key] = inputs.get(key, 0) + 1
    evidence = parse_evidence(bytes(manifest[2]), association, digest(op.association_raw))
    jobs = {}
    for job in evidence['jobs']:
        record = plan.background.get((job['job_id'], job['attempt_id']))
        kind = ('erased' if job['state'] == 'erased' else 'empty' if record is None
                else 'header_erased' if record.request is None else 'erase')
        jobs[kind] = jobs.get(kind, 0) + 1
    op.counts.update({
        'business/message': dict(runs_stopped=len(plan.related), references=references, deliveries=deliveries),
        'checkpoints/run': dict(runs_stopped=len(plan.related), inputs=inputs, jobs=jobs),
        'business/usage': dict(writes=0),
    })


# ------------------------------------------------------------------------------------------------- whitelist rules
def check_image(arguments, actual):
    """Review #3042 blocker 2: the image the dry run was judged on must be the one running. --execute requires it;
    a dry run checks it when given. Before any database access. Raises Refused."""
    expected = arguments.get('image') if type(arguments) is dict else None
    if expected is None:
        if type(arguments) is dict and arguments.get('mode') == 'execute':
            raise Refused('image_required')
        return
    if type(expected) is not str or not IMAGE.fullmatch(expected):
        raise Refused('arguments_unreadable')
    if type(actual) is not str or not IMAGE.fullmatch(actual) or actual != expected:
        raise Refused('image_mismatch')


def whitelist_relation(whitelist, candidates, complete):
    """Plan 2.2. whitelist: the given sha256(operation_id) values; candidates: digests the A filter selected;
    complete: digests of memory operations whose 8 steps are all confirmed. Raises Refused."""
    if type(whitelist) is not list or any(type(v) is not str or not HEX64.fullmatch(v) for v in whitelist):
        raise Refused('whitelist_malformed')
    if len(set(whitelist)) != len(whitelist):
        raise Refused('whitelist_duplicate')
    if len(whitelist) != WHITELIST_SIZE:
        raise Refused('whitelist_size')
    chosen, found = set(whitelist), set(candidates)
    if not found <= chosen:
        raise Refused('candidates_outside_whitelist')
    if any(value not in found and value not in complete for value in chosen):
        raise Refused('whitelisted_operation_not_candidate_nor_complete')


# ------------------------------------------------------------------------------------- per-table counts (#3084)
# target -> ((pattern, path in the dry run's counts), ...). '{}' is the table the pattern captured. Only statements that
# return no rows are looked at (a read has a result description), and of those only the hooks' own erasing clauses
# match: receipts, proofs, result rows and state changes of the protocol do not.
_DELETED = ((re.compile(r'\bFROM (cj_[a-z0-9_]+) WHERE\b'), ('{}',)),)
COUNTED = {
    'business/message': (
        (re.compile(r'\b(cj_[a-z0-9_]+) SET source_content=NULL,'), ('references', '{}:erase')),
        (re.compile(r'\b(cj_message_delivery) SET acknowledged=true'), ('deliveries',))),
    'checkpoints/run': (
        (re.compile(r'\b(cj_run_record|cj_run_step_usage|cj_run_metered_operation) SET [a-z_]*input_bytes=NULL'),
         ('inputs', '{}:erase')),
        (re.compile(r'\b(cj_run_background_job) SET input_bytes=NULL'), ('jobs', 'erase'))),
    'business/usage': (
        (re.compile(r'\b(cj_(?!cleanup_)[a-z0-9_]+)\b'), ('writes',)),),
    'memory-derived': _DELETED, 'business/memory-management-actions': _DELETED,
    'business/trip-authoritative': _DELETED,
    'business/memory-authoritative': _DELETED + (
        (re.compile(r'\b(cj_memory_deletion_record) SET completed_at=NULL WHERE\b'), ('{}:complete',)),),
    'business/cleanup-metadata': (
        (re.compile(r'\b(cj_cleanup_operation) SET plan_bytes=NULL'), ('plan_bytes',)),
        (re.compile(r'\b(cj_cleanup_step) SET request_bytes=NULL'), ('step_request_bytes',))),
}


class _CountingCursor:
    """Forwards everything to the image's cursor; after a matching statement notes its rowcount in `seen`."""

    def __init__(self, cursor, rules, seen):
        self._cursor, self._rules, self._seen = cursor, rules, seen

    def __getattr__(self, name):
        return getattr(self._cursor, name)

    def execute(self, query, *args, **kwargs):
        result = self._cursor.execute(query, *args, **kwargs)
        if type(query) is str and self._cursor.description is None:
            for pattern, path in self._rules:
                found = pattern.search(query)
                if found:
                    key = tuple(part.format(found.group(1)) for part in path)
                    self._seen[key] = self._seen.get(key, 0) + max(self._cursor.rowcount, 0)
                    break
        return result


class Tally:
    """Rows affected per target, only from transactions that committed."""

    def __init__(self):
        self.target, self.counts = None, {}

    def attach(self, store):
        original = store.transaction

        @contextmanager
        def transaction(operation_id, *, writing=True):
            target, seen = self.target, {}
            with original(operation_id, writing=writing) as cursor:
                yield _CountingCursor(cursor, COUNTED[target], seen) if writing and target in COUNTED else cursor
            for path, rows in seen.items():   # reached only after the commit
                node = self.counts.setdefault(target, {})
                for part in path[:-1]:
                    node = node.setdefault(part, {})
                node[path[-1]] = node.get(path[-1], 0) + rows
        store.transaction = transaction


def comparable(target, counts):
    """One target's counts as {path: rows} of what execution writes: the dry run also counts runs_stopped, rows it only
    verifies as already erased and jobs that need no write; those and zero entries drop out."""
    flat = {}

    def walk(value, path):
        if type(value) is dict:
            for key, inner in value.items():
                walk(inner, path + (key,))
        elif (type(value) is int and value != 0 and path[-1] != 'runs_stopped'
              and not path[-1].endswith(':verify_erased') and (path[:1] != ('jobs',) or path == ('jobs', 'erase'))):
            flat[path] = value
    walk(counts or {}, ())
    return flat


def counts_match(predicted, actual, actions):
    """False: a target executed now differs from the prediction. True: all targets executed now, all equal. Else None."""
    if predicted is None:
        return None
    executed = [t for t, action in actions.items() if action in ('advance', 'reexecute')]
    for target in executed:
        if target not in predicted and target != 'business/usage':
            return None
        if comparable(target, predicted.get(target)) != comparable(target, actual.get(target)):
            return False
    return True if set(executed) == set(COUNTED) else None


def predict(runtime, current, row):
    """What a dry run counts for this operation right now (READ ONLY), or None. Never gates the execution."""
    try:
        op = inspect(runtime, current, row, dry_run=True)
        if op.refusals or op.info.get('complete'):
            return None
        value = dict(op.counts)
        value.update(row.get('counts') or {})
        return value or None
    except Exception:
        return None


# ---------------------------------------------------------------------------------------------------- execution
def _hooks(runtime, op):
    from cj_cleanup.memory_payloads import hooks as payload_hooks
    from cj_memory_withdrawal.association_reader import AssociationReader
    from cj_memory_withdrawal.erasure_service import BACKEND_TARGETS
    from cj_memory_withdrawal.item_cleanup import erasure_hooks
    binding = runtime.bind(principal_for(op.scope, op.subject))   # the API's own MetadataHook and store
    if binding.owner_scope != op.scope or binding.store.subject_digest != op.subject:
        raise Stop('binding_differs')
    store = binding.store
    op.tally.attach(store)
    hooks = erasure_hooks(store, op.scope)
    backend = payload_hooks(store, op.scope, AssociationReader(store, op.scope))
    if set(backend) != set(BACKEND_TARGETS):
        raise Stop('backend_hooks_incomplete')
    hooks.update(backend)
    hooks['business/cleanup-metadata'] = binding.hooks['business/cleanup-metadata']
    return store, hooks


def _step_row(store, op, target):
    with store.snapshot(op.operation_id) as cur:
        cur.execute('SELECT s.invocation_id,s.request_digest,s.request_bytes,s.state,'
                    'EXISTS(SELECT 1 FROM cj_cleanup_domain_result r WHERE (r.subject_digest,r.operation_id,'
                    'r.invocation_id)=(s.subject_digest,s.operation_id,s.invocation_id)) '
                    'FROM cj_cleanup_step s WHERE s.subject_digest=%s AND s.operation_id=%s AND s.target=%s',
                    (op.subject, op.operation_id, target))
        return cur.fetchone()


def _steps(store, op):
    """{target: (state, has result row)} and the request_bytes column, one read-only snapshot."""
    with store.snapshot(op.operation_id) as cur:
        cur.execute('SELECT s.target,s.state,s.request_bytes,'
                    'EXISTS(SELECT 1 FROM cj_cleanup_domain_result r WHERE (r.subject_digest,r.operation_id,'
                    'r.invocation_id)=(s.subject_digest,s.operation_id,s.invocation_id)) '
                    'FROM cj_cleanup_step s WHERE s.subject_digest=%s AND s.operation_id=%s',
                    (op.subject, op.operation_id))
        rows = cur.fetchall()
        cur.execute('SELECT plan_bytes FROM cj_cleanup_operation WHERE subject_digest=%s AND operation_id=%s',
                    (op.subject, op.operation_id))
        plan = cur.fetchone()
    if plan is None:
        raise Stop('operation_absent')
    return ({r[0]: r[1] for r in rows}, {r[0]: bool(r[3]) for r in rows}, plan[0], [r[2] for r in rows])


def recover_metadata(runtime, op):
    """Review #3042 blocker 1: the metadata hook committed, its receipt was lost. The image's Store.recover writes
    the actual result row's outcome (no hook call, no deletion); preconditions re-read first."""
    store = runtime.store(op.subject)
    states, results, plan, request_bytes = _steps(store, op)
    try:
        metadata_recoverable(states, results, plan, request_bytes)
    except Refused as refusal:
        raise Stop(refusal.reason) from None
    progress = store.query(op.operation_id)
    if progress['status'] != 'in_progress':
        raise Stop('status_' + progress['status'])
    store.recover(op.operation_id)
    progress = store.query(op.operation_id)
    if progress['status'] != 'complete' or any(s['state'] != 'confirmed' for s in progress['steps']):
        raise Stop('not_complete_after')
    return {'business/cleanup-metadata': 'recover'}


def _state(store, op, target):
    progress = store.query(op.operation_id)   # read only: no audit, no dispatch
    if progress['status'] in ('blocked', 'unknown', 'failed'):
        raise Stop('status_' + progress['status'])
    return next(s['state'] for s in progress['steps'] if s['target'] == target)


def drive(store, hooks, coordinator, op, target, actions):
    """Plan 2.5's table for one target. The protocol exception is the last branch."""
    from cj_cleanup.store import CODECS
    state = _state(store, op, target)
    op.tally.target = target
    request = op.requests[target]
    if state == 'confirmed':
        actions[target] = 'confirmed'
        return
    if state == 'pending':
        coordinator.advance(request)
        actions[target] = 'advance'
    elif state == 'in_progress':
        row = _step_row(store, op, target)
        if row is None or row[3] != 'in_progress' or (row[0], row[1]) != (request.invocation_id, request.digest):
            raise Stop('step_changed')
        if row[4]:
            coordinator.reconcile(request)        # the normal reconcile: original result -> confirmed receipt
            actions[target] = 'reconcile'
        else:
            # PROTOCOL EXCEPTION (plan 2.5, coordinator 1024 requirement 1): no domain result row = the hook's
            # deletion transaction never committed. Execute the step's OWN stored request once, then the receipt.
            if row[2] is None:
                raise Stop('request_bytes_absent')
            original = CODECS[request.protocol].HookRequest.from_bytes(bytes(row[2]))
            if original.original_utf8 != request.original_utf8 or original.digest != row[1]:
                raise Stop('request_bytes_differ')
            result = hooks[target].execute(original)
            store.receipt(original, result)
            actions[target] = 'reexecute'
    else:
        raise Stop('step_' + state)
    after = _state(store, op, target)
    if after != 'confirmed':
        raise Stop('step_' + after + '_after')


def execute_operation(runtime, op):
    """One whitelisted operation to complete, or Stop/Busy. Returns the per-target actions."""
    from cj_cleanup.coordinator import Coordinator
    if op.info.get('metadata_recover'):
        return recover_metadata(runtime, op)
    from cj_cleanup.memory_barrier import hold_payloads
    from cj_memory_withdrawal.erasure_service import BACKEND_TARGETS, ORDER
    from cj_memory_jobs.postgres import encode
    store, hooks = _hooks(runtime, op)
    pinned = op.pinned
    coordinator = Coordinator(store, lambda: pinned, hooks)
    for target in ORDER:
        if coordinator.request(op.operation_id, target, op.plan[target]['domain_scope'],
                               op.selection).original_utf8 != op.requests[target].original_utf8:
            raise Stop('request_rebuild_differs')
    actions = {}
    open_backend = [t for t in BACKEND_TARGETS if _state(store, op, t) != 'confirmed']
    if open_backend:
        if op.association_raw is None:
            raise Stop('association_absent')
        prototype = op.requests[open_backend[0]]
        with hold_payloads(store, op.scope, encode(json.loads(op.association_raw)), prototype) as ready:
            if ready is not True:
                raise Busy()
            for target in BACKEND_TARGETS:
                drive(store, hooks, coordinator, op, target, actions)
    for target in ORDER[len(BACKEND_TARGETS):]:
        drive(store, hooks, coordinator, op, target, actions)
    progress = store.query(op.operation_id)
    if progress['status'] != 'complete' or any(s['state'] != 'confirmed' for s in progress['steps']):
        raise Stop('not_complete_after')
    return actions


# ------------------------------------------------------------------------------------------------------- report
def _selection(value):
    try:
        data = json.loads(value)
    except (TypeError, ValueError):
        raise Refused('selection_unreadable') from None
    if type(data) is not dict or data.get('result') != 'MEMORY_ERASURE_RECOVER_SELECT':
        raise Refused('selection_unreadable')
    rows = data.get('operations')
    if type(rows) is not list:
        raise Refused('selection_unreadable')
    for row in rows:
        if (type(row) is not dict or type(row.get('subject_digest')) is not str
                or not HEX64.fullmatch(row['subject_digest']) or type(row.get('operation_id')) is not str
                or type(row.get('candidate')) is not bool or type(row.get('complete')) is not bool):
            raise Refused('selection_unreadable')
    return data


def _global(data, chosen):
    """Counts for C9's steps 0 and 7: totals, and what lies outside the chosen operations."""
    rows = [r for r in data['operations'] if digest_of(r['operation_id']) in chosen]
    inside = dict(blocked=sum(1 for r in rows if r.get('blocked')),
                  in_progress=sum(1 for r in rows for s in r.get('states', {}).values() if s == 'in_progress'),
                  unknown=sum(1 for r in rows for s in r.get('states', {}).values() if s == 'unknown'))
    g = data['global']
    steps = g['steps']
    total = dict(blocked=sum(v['blocked'] for v in g['operations'].values()),
                 in_progress=sum(n for k, n in steps.items() if k.endswith(' in_progress')),
                 unknown=sum(n for k, n in steps.items() if k.endswith(' unknown')))
    return dict(operations=g['operations'], steps=steps, blocked=total['blocked'],
                blocked_chosen=inside['blocked'], blocked_outside=total['blocked'] - inside['blocked'],
                in_progress_outside=total['in_progress'] - inside['in_progress'],
                unknown_outside=total['unknown'] - inside['unknown'], chosen=len(rows))


def _operation_report(op, row, whitelist):
    value = dict(label=op.label, whitelist=op.digest, candidate=row['candidate'],
                 whitelisted=None if whitelist is None else op.digest in whitelist, refusals=list(op.refusals))
    value.update(op.info)
    if op.read_plan is not None:
        value['read_plan'] = op.read_plan
    counts = dict(op.counts)
    counts.update(row.get('counts') or {})
    if counts:
        value['counts'] = counts
    if row.get('events'):
        value['events'] = row['events']
    return value


def run(runtime, current, selection, arguments, *, image=None):
    """(exit code, one JSON-able dict). runtime: a cj_api local cleanup Runtime (HK: SupabaseCleanupRuntime);
    current: the image's FrozenRegistry (runtime.registry())."""
    try:
        if type(arguments) is not dict or arguments.get('mode') not in ('dry-run', 'execute'):
            raise Refused('arguments_unreadable')
        mode, whitelist = arguments['mode'], arguments.get('whitelist')
        if mode == 'execute' and whitelist is None:
            raise Refused('whitelist_required')
        check_image(arguments, image)
        data = _selection(selection)
        rows = {digest_of(r['operation_id']): r for r in data['operations']}
        if len(rows) != len(data['operations']):
            raise Refused('selection_unreadable')
        candidates = sorted(d for d, r in rows.items() if r['candidate'])
        complete = {d for d, r in rows.items() if r['complete'] and not r['candidate']}
        relation = None
        if whitelist is not None:
            try:
                whitelist_relation(whitelist, candidates, complete)
                relation = 'ok'
            except Refused as refusal:
                if mode == 'execute':
                    raise
                relation = refusal.reason
        chosen = set(whitelist) if whitelist is not None else set(candidates)
        names = sorted(set(candidates) | (chosen & set(rows)))
        ops = [inspect(runtime, current, rows[d], dry_run=mode == 'dry-run') for d in names]
        for op in ops:
            if op.digest in chosen and rows[op.digest].get('states', {}) != {
                    t: s for t, s in op.states.items()}:
                op.refuse('selection_changed')
        first_run = not any(s == 'confirmed' for op in ops if op.digest in chosen for s in op.states.values())
        if first_run:
            for op in ops:
                if op.digest in chosen and (op.states != {'business/message': 'in_progress'}
                                            or op.info.get('message_results') != 0):
                    op.refuse('first_run_state_unexpected')
            if whitelist is not None and set(candidates) != chosen and relation == 'ok':
                relation = 'first_run_candidates_differ'
                if mode == 'execute':
                    raise Refused(relation)
        groups = {}
        for op in ops:
            if op.digest in chosen and 'registry_sha16' in op.info:
                groups[op.info['registry_sha16']] = groups.get(op.info['registry_sha16'], 0) + 1
        report = dict(api_image=image if type(image) is str and IMAGE.fullmatch(image) else None,
                      image_checked=arguments.get('image') is not None, mode=mode, first_run=first_run, candidates=len(candidates),
                      whitelist_relation=relation, registry_groups=groups, global_counts=_global(data, chosen),
                      operations=[_operation_report(op, rows[op.digest], whitelist) for op in ops])
        if mode == 'dry-run':
            ready = (relation in (None, 'ok') and all(not op.refusals for op in ops if op.digest in chosen)
                     and all(op.read_plan in ('ok', 'not_needed') or op.info.get('complete')
                             for op in ops if op.digest in chosen))
            report.update(result=RESULT_DRYRUN, conclusion='READY' if ready else 'NOT_READY')
            return 0, report
        refused = sorted({r for op in ops if op.digest in chosen for r in op.refusals})
        if refused:
            raise Refused('ineligible:' + ','.join(refused))
        done = []
        for op in sorted((o for o in ops if o.digest in chosen), key=lambda o: o.digest):
            if op.info.get('complete'):
                done.append(dict(label=op.label, status='complete', actions={}, counts={}, counts_match_dry_run=None))
                continue
            predicted = predict(runtime, current, rows[op.digest])
            try:
                actions = execute_operation(runtime, op)
            except Busy:
                return 3, dict(result=RESULT_BUSY, label=op.label, done=done)
            except Stop as stop:
                return 1, dict(result=RESULT_FAILED, label=op.label, reason=stop.reason, done=done,
                               counts=op.tally.counts)
            except Exception as error:
                return 1, dict(result=RESULT_FAILED, label=op.label, error=type(error).__name__, done=done,
                               counts=op.tally.counts)
            done.append(dict(label=op.label, status='complete', actions=actions, counts=op.tally.counts,
                             counts_match_dry_run=counts_match(predicted, op.tally.counts, actions)))
        return 0, dict(result=RESULT_DONE, api_image=report['api_image'], operations=done)
    except Refused as refusal:
        return 1, dict(result=RESULT_REFUSED, reason=refusal.reason)


# --------------------------------------------------------------------------------------------------- HK entry
def pin_mismatches(read):
    """The PINNED_SOURCES paths whose bytes do not hash to their pin, sorted. `read(path)` returns the bytes of that file
    in the image (or release source) being judged, or None when it is absent (a mismatch); #3304: this is what
    deploy/release-tools/check-erasure-recover-pins.py runs against a commit or an extracted image, and the same check
    main() makes against /app."""
    bad = []
    for path, expected in PINNED_SOURCES.items():
        data = read(path)
        if data is None or sha256(data).hexdigest() != expected:
            bad.append(path)
    return sorted(bad)


def verify_sources(root):
    from pathlib import Path
    if pin_mismatches(lambda path: (Path(root) / path).read_bytes()):
        raise Refused('image_sources_not_pinned')


def pinned_registry(current):
    # Check the actual assembled registry as well as the image file checked by verify_sources.
    if sha256(current.raw).hexdigest() != PINNED_SOURCES['backend/storage-registry.json']:
        raise Refused('image_registry_not_pinned')
    return current


def main():
    from tempfile import TemporaryDirectory
    g = globals()
    try:
        try:
            check_image(g.get('ARGUMENTS'), g.get('API_IMAGE'))   # before any file or database access
            verify_sources('/app')
            from deploy.hk.configuration import Runtime, assembly_cleanup, load_secret_environment, \
                local_database_target
            from cj_api.supabase_cleanup import SupabaseCleanupRuntime
            from cj_api.local_app import scope_for
            load_secret_environment('api')
            if not local_database_target():
                raise Refused('local_database_required')
            with TemporaryDirectory(prefix='g2c-erasure-recover-') as root:
                runtime = Runtime.load(root)
                try:
                    database = runtime.database()
                    cleanup = SupabaseCleanupRuntime(database, assembly_cleanup(database), scope_for)
                    code, value = run(cleanup, pinned_registry(cleanup.registry()), g.get('SELECTION'),
                                      g.get('ARGUMENTS'), image=g.get('API_IMAGE'))
                finally:
                    runtime.close()
        except Refused as refusal:
            code, value = 1, dict(result=RESULT_REFUSED, reason=refusal.reason)
    except Exception as error:   # class only: a database error's text can quote a value
        code, value = 1, dict(result=RESULT_FAILED, error=type(error).__name__)
    print(json.dumps(value, separators=(',', ':'), sort_keys=True))
    sys.stdout.flush()
    raise SystemExit(code)


if __name__ == '__main__':
    main()
