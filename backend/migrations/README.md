# Migrations

`manifest.json` is the single ordered migration chain (ADR-0004). Each entry names its
up file, a down file under `down/`, and the sha256 of both; `scripts/migrate.py`
refuses any file whose bytes differ from the manifest.

| Version | Name | Up file |
|---|---|---|
| 1 | foundation | `backend/migrations/0001_foundation.sql` (schema `cj`, ledger `cj.schema_migrations`) |
| 2 | message | `backend/message/sql/candidate.sql` |
| 3 | run | `backend/run/sql/candidate.sql` |
| 4 | usage | `backend/usage/sql/001_candidate.sql` |
| 5 | trip | `backend/trip/sql/candidate.sql` |
| 6 | needs | `backend/needs/sql/candidate.sql` |
| 7 | feedback | `backend/feedback/sql/candidate.sql` |
| 8 | cleanup | `backend/cleanup/sql/candidate.sql` |
| 9 | memory | `backend/memory/schema.sql` |
| 10 | memory_management | `backend/memory_management/schema.sql` (depends on 9) |
| 11 | local_runtime_rls | `backend/migrations/0011_local_runtime_rls.sql` |
| 12 | message_active_one_way | `backend/migrations/0012_message_active_one_way.sql` |
| 13 | run_draft_outcome | `backend/migrations/0013_run_draft_outcome.sql` |
| 14 | m1_budget_needs_binding | `backend/migrations/0014_m1_budget_needs_binding.sql` |
| 15 | memory_runtime_rls | `backend/migrations/0015_memory_runtime_rls.sql` |
| 16 | local_run_protection | `backend/migrations/0016_local_run_protection.sql` |
| 17 | registered_usage_source | `backend/migrations/0017_registered_usage_source.sql` |
| 18 | travel_context | `backend/migrations/0018_travel_context.sql` |
| 19 | memory_edit | `backend/migrations/0019_memory_edit.sql` |
| 20 | memory_stop_use | `backend/migrations/0020_memory_stop_use.sql` |
| 21 | memory_typed_context | `backend/migrations/0021_memory_typed_context.sql` |
| 22 | trip_manual | `backend/migrations/0022_trip_manual.sql` |
| 23 | needs_runtime_write | `backend/migrations/0023_needs_runtime_write.sql` |
| 24 | trip_needs_basis | `backend/migrations/0024_trip_needs_basis.sql` |
| 25 | trip_needs_actions | `backend/migrations/0025_trip_needs_actions.sql` |
| 26 | message_trip_context | `backend/migrations/0026_message_trip_context.sql` |
| 27 | message_edit_context | `backend/migrations/0027_message_edit_context.sql` |
| 28 | trip_scoped_edit | `backend/migrations/0028_trip_scoped_edit.sql` |
| 29 | message_edit_result | `backend/migrations/0029_message_edit_result.sql` |
| 30 | trip_scoped_result | `backend/migrations/0030_trip_scoped_result.sql` |
| 31 | message_source | `backend/migrations/0031_message_source.sql` |
| 32 | local_cleanup | `backend/migrations/0032_local_cleanup.sql` |
| 33 | feedback_lifecycle | `backend/migrations/0033_feedback_lifecycle.sql` |
| 34 | memory_history | `backend/migrations/0034_memory_history.sql` |
| 35 | account_cleanup | `backend/migrations/0035_account_cleanup.sql` |
| 36 | account_cleanup_gate | `backend/migrations/0036_account_cleanup_gate.sql` |
| 37 | memory_publication | `backend/migrations/0037_memory_publication.sql` |
| 38 | device_bridge_v2 | `backend/migrations/0038_device_bridge_v2.sql` |
| 39 | device_original_actions | `backend/migrations/0039_device_original_actions.sql` |
| 40 | background_jobs | `backend/migrations/0040_background_jobs.sql` |
| 41 | c_account_cleanup_locks | `backend/migrations/0041_c_account_cleanup_locks.sql` |
| 42 | memory_decision_source | `backend/migrations/0042_memory_decision_source.sql` |
| 43 | background_v3 | `backend/migrations/0043_background_v3.sql` |
| 44 | memory_item_erasure | `backend/migrations/0044_memory_item_erasure.sql` |
| 45 | memory_payload_erasure | `backend/migrations/0045_memory_payload_erasure.sql` |
| 46 | formal_memory_activation | `backend/migrations/0046_formal_memory_activation.sql` |
| 47 | device_erasure_journals | `backend/migrations/0047_device_erasure_journals.sql` |
| 53 | lio_wire_origin | `backend/migrations/0053_lio_wire_origin.sql` (exact new LIO3 envelope, same receipt/RLS/cleanup) |
| 56 | service_request | `backend/migrations/0056_service_request.sql` (SERVICE-REQUEST@1 store, append-only history, escort view audit, retention/account fence; #1769) |
| 57 | service_conversation | `backend/migrations/0057_service_conversation.sql` (conversation kind trip/service, server-initiated service messages, internal authority audit; cascades from chat/history; #1770) |
| 58 | service_ops_console | `backend/migrations/0058_service_ops_console.sql` (operations console role `cj_ops_console`: SELECT service request tables only, note-clear-only UPDATE, append-only staff audit with erasure de-link; login used only by the ops API path; #1771) |
| 59 | lio_chip_ticket | `backend/migrations/0059_lio_chip_ticket.sql` (one-time tap-to-ask tickets for Lio answers, RLS by message scope, INSERT/redeem-only; the daily question count skips the receipt a ticket was spent for in the same transaction; 20 free per Beijing day, one per answer, three levels; #1727) |
| 60 | lio_memory_consent | `backend/migrations/0060_lio_memory_consent.sql` (append-only per-account record of consent to Lio memory suggestions, RLS by message scope, SELECT/INSERT only, ordered by trigger; #1970) |
| 61 | trip_autosave | `backend/migrations/0061_trip_autosave.sql` (new tables only: per-version item origin lio/user with a monotonic user trigger, tombstones of items a person removed, database commit time of each accepted receipt with an autosave flag, the withdrawal mark of a Trip whose creating autosave was undone (ADR-0012 revision 1); RLS by Trip scope, SELECT/INSERT only, UPDATE/TRUNCATE refused, account cleanup deletes; #1994, ADR-0012) |
| 62 | demo_invitation_extension | `backend/migrations/0062_demo_invitation_extension.sql` (raises the upper bound of the Demo invitation constraint `cj_demo_invitation_shape` from 2027-01-01 to 2027-02-01 00:00 Asia/Shanghai, the Demo end, same instant as `authorization_deadlines.json` `hk_demo`; every other part of the constraint unchanged; down refuses while an invitation ends after 2027-01-01) |
| 63 | formal_signin | `backend/migrations/0063_formal_signin.sql` (formal sign-in, ADR-0011: account pool, identity bindings by provider HMAC, one-time nonce/email/link challenges, staged Apple revocation; worker-only LOGIN role `cj_signin_worker` with no business-table privilege and no DELETE, Hong Kong NOLOGIN until JT provisions it; `cj_demo_invitation_shape` also accepts operator-written pool accounts without an invitation digest, and the runtime may insert only rows with every Demo column NULL; account cleanup deletes identities/link codes and retires the pool row, retention deletes expired challenges and done revocations; #1883) |
| 64 | roadbook_place_cache | `backend/migrations/0064_roadbook_place_cache.sql` (ROADBOOK.1 public place content cache replacing the worker's in-process cache: key = Gaode POI or city + Chinese name with the prompt version, no account column; `cj_m1_runtime` SELECT/INSERT only inside an account-bound connection (first write wins, database-stamped time); `cj_local_cleanup` deletes rows older than 90 days or, before a rollback, every row; down refuses while rows exist; #1607) |
| 65 | signin_password | `backend/migrations/0065_signin_password.sql` (email + password sign-in, ADR-0013: `cj_signin_password` one scrypt hash per bound pool account with failure count and cooldown (trigger: a new hash clears both, count +1 or 0 only, cooldown at most 4 hours); `cj_signin_worker` SELECT/INSERT/UPDATE of those columns, no DELETE; second cross-scope exception: the worker may raise `cj_message_scope.demo_session_floor` of a bound formal account only, trigger forces greatest(old, now second + 1); account cleanup deletes the row; down refuses while hashes exist; #2540) |
| 66 | signin_admin | `backend/migrations/0066_signin_admin.sql` (staff read of formal sign-in accounts, #1883 user admin P1: new LOGIN role `cj_signin_admin` (Hong Kong NOLOGIN until JT provisions it) used only by the worker's staff admin socket; SELECT of pool state and times, of the methods an account holds (digest only to match one email, never answered) and of suspension and session floor of formal pool accounts; no UPDATE/DELETE; `cj_signin_staff_audit` append-only (INSERT by the admin role), 12-month retention by `cj_local_cleanup`; down refuses while audit rows exist; cross-scope exception approved 2026-12-08) |
| 67 | signin_admin_actions | `backend/migrations/0067_signin_admin_actions.sql` (staff actions on formal sign-in accounts, #1883 user admin P3: `cj_signin_admin` may UPDATE(demo_revoked_at, demo_session_floor) of a bound formal account only, through the one guard `cj_demo_guard_invitation` (0065's worker branch kept verbatim, new admin branch: end sessions raises the floor, suspend sets the clock time, resume clears it and raises the floor; values written are ignored); staff audit actions `revoke_sessions`/`suspend`/`resume` always name a bound account; SELECT(scope, updated_at) of bound accounts' `cj_signin_password` so the list shows the password method; down refuses while write audit rows exist) |
| 68 | journey | `backend/migrations/0068_journey.sql` (account-level journey, ADR-0014, #2644: `cj_journey` at most one active per Trip scope, active→ended only, its Trip `trip-<journey_id>` set once, an adopted journey names the old Trip version it copied byte for byte (the old Trip is never written), device import consent set once; `cj_journey_wish` places not yet on a day, removed once; `cj_trip_ops_proposal` Lio's pending operation proposals, 30 minutes by the database clock, decided once, never accepted after expiry; `cj_trip_ops_basis` append-only record of every committed operation action, bound to its own accepted receipt and the current version when it wrote one; RLS by Trip scope, runtime SELECT/INSERT and trigger-checked column UPDATE only, TRUNCATE refused, account cleanup deletes; down refuses while rows exist) |
| 69 | lio_turn_trace | `backend/migrations/0069_lio_turn_trace.sql` (per-RUN Lio trace, build 100 E-1 #2646: `cj_lio_turn_trace` one de-identified row per registered exit call or code-side check (input, output, status, timing), FK to the RUN's `cj_message_receipt` ON DELETE CASCADE (existing account hook); database-stamped 30-day expiry; runtime INSERT for its own not-retired account, SELECT only id/scope/expires_at/erased_at, no DELETE: it can only blank the content of its own or any expired row, other UPDATE and TRUNCATE refused by trigger; no new role: the operator (cluster superuser) reads unexpired rows in a READ ONLY transaction (`cj_trace.view`); down refuses while unerased rows exist) |
| 70 | lio_chat_review_consent | `backend/migrations/0070_lio_chat_review_consent.sql` (append-only per-account record of separate consent to having a de-identified sample of its chats read to improve Lio, policy 1.3; same shape, RLS, SELECT/INSERT only and ordering trigger as 0060 in its own table; read by no route, only by the account and the sample export; down refuses while records exist; #2790) |
| 72 | traveler_profile | `backend/migrations/0072_traveler_profile.sql` (one row per account: preferred name, birth year and month, help topics and ticked needs, each need only with its consent time and text version; FORCE RLS on the message scope, runtime SELECT/INSERT and column UPDATE of its own row, no DELETE, cascades with the message scope; served only while `CJ_ME_PROFILE` is on; down refuses while rows exist; #1883) | `backend/migrations/down/0072_traveler_profile.down.sql` |
| 73 | trip_ops_message_scope | `backend/migrations/0073_trip_ops_message_scope.sql` (replaces the one CHECK on `cj_trip_ops_proposal.message_scope` with the same pattern plus `/`, so a standard account's MESSAGE scope `local:https://local.g2c.invalid:<subject>` can store a Lio trip proposal; first character and 128 limit unchanged; no table, grant, policy or row changes; down refuses while a row with `/` exists; #2644, #2690) | `backend/migrations/down/0073_trip_ops_message_scope.down.sql` |
| 74 | lio_muted_reminder_kinds | `backend/migrations/0074_lio_muted_reminder_kinds.sql` (optional immutable kinds on each Lio receipt, deleted with the account under existing RLS and cleanup rules. Down locks the receipt table, requires full visibility and a fresh snapshot, and refuses while any value remains. #2852) | `backend/migrations/down/0074_lio_muted_reminder_kinds.down.sql` |
| 75 | traveler_avatar | `backend/migrations/0075_traveler_avatar.sql` (nullable `avatar_id` on `cj_traveler_profile`, a code from a closed list of sixteen; runtime gains UPDATE of that column only; only empty profiles may have NULL updated_at (cj_traveler_profile_content_time_check), keeping the old default and existing times; down requires full visibility, a fresh snapshot, no avatars and no NULL profile times; Refs #3378) |
| 76 | me_memory_updates | `backend/migrations/0076_me_memory_updates.sql` (scope time from protected item markers, no backfill, original INSERT columns only, no direct timestamp writes, down requires full visibility and a fresh snapshot and refuses retained times, #2672) | `backend/migrations/down/0076_me_memory_updates.down.sql` |
| 77 | i18n_7lang | `backend/migrations/0077_i18n_7lang.sql` (nullable `preferred_language` on `cj_traveler_profile` restricted to `('zh','en','fr','ja','ru','es','ko')`, runtime gains UPDATE of that column only, 0075 content-time check and default untouched; widens `cj_message_receipt.cj_demo_dialogue_origin` CHECK to the same 7-locale set without altering existing rows or 0050/0053/0054 triggers; down locks both tables, requires full visibility and a fresh snapshot, and refuses while any `preferred_language` or non-`zh`/`en` `demo_dialogue_locale` exists; Refs #1702) | `backend/migrations/down/0077_i18n_7lang.down.sql` |
| 78 | commerce_core | `backend/migrations/0078_commerce_core.sql` (ADR-0018 Wave C1, #3628: three-ledger tables `cj_commerce_orders`, append-only `cj_commerce_commission_ledger`, finance-only `cj_commerce_settlement_batches`, plus anonymous `cj_commerce_affiliate_clicks`; FORCE RLS and minimal grants; `cj_local_cleanup` may only de-link `user_id`/`subject`/`trip_id`/`entitlement_payload` on `cj_commerce_orders` and cannot delete financial rows; append-only, `adjustment_ref` consistency and truncate-refusal triggers; down locks all four tables, requires full visibility and a fresh snapshot, and refuses while any row exists) | `backend/migrations/down/0078_commerce_core.down.sql` |
| 79 | commerce_p2_foundation | `backend/migrations/0079_commerce_p2_foundation.sql` (ADR-0018 Wave C5, #3633: `cj_commerce_experience_deposits` Creatrip deposit/voucher reservations with anti-secondary-clearing checks, hashed 6-digit `/redeem` code & immutable redemption audit; `cj_commerce_bilingual_medications` with hard DB CHECK + fail-closed RLS hiding unverified rows from runtime; `cj_commerce_expense_receipts` redacted English receipt metadata with medical no-commission check and account-erasure de-link; FORCE RLS, minimal grants, truncate-refusal triggers; down locks all three tables, requires full visibility and a fresh snapshot, and refuses while any row exists) | `backend/migrations/down/0079_commerce_p2_foundation.down.sql` |
| 80 | workbench_readonly_rls | `backend/migrations/0080_workbench_readonly_rls.sql` (#3650 F1-3: least-privilege read-only RLS roles `cj_ops_metrics_ro` for `OPS-METRICS.1` and `cj_ops_feedback_ro` for `OPS-FEEDBACK.1`, NOINHERIT/NOBYPASSRLS, Hong Kong NOLOGIN until provisioned; column-level SELECT only, zero write privileges, zero SECURITY DEFINER functions; `cj_ops_metrics_ro` never reads `cj_lio_turn_trace.input/output/meta`; `cj_ops_feedback_ro` never reads `cj_lio_turn_trace.meta` and enforces 0070 consent + 30-day unexpired/unerased bounds directly in RLS on `cj_lio_turn_trace` while keeping `cj_lio_chat_review_consent` and `cj_feedback_action` `USING (true)` so withdrawals override prior grants and unconsented metadata stays inspectable; `cj_iap_entitlement` deferred until its table migration) | `backend/migrations/down/0080_workbench_readonly_rls.down.sql` |
| 81 | cj_account_roster | `backend/migrations/0081_cj_account_roster.sql` (#2563, ADR-0019: authoritative account roster table `public.cj_account` with zero PII, `ENABLE + FORCE ROW LEVEL SECURITY`, minimal column-level grants only, irreversible `erased` state, no `DELETE`/`TRUNCATE`; idempotently backfills existing `cj_signin_pool` bound/retired rows as `pool_backfill` and invitation rows as `invite_backfill`; allows `cj_signin_worker` to register `dynamic` accounts and matching unbound `cj_signin_pool` rows without altering its `cj_message_scope` privileges; dedicated `NOLOGIN` non-superuser owner role `cj_account_provisioner` owns `public.cj_account_provision_dynamic(text, timestamptz)` to initialize `cj_message_scope`, `cj_local_run_protection`, `cj_local_metered_profile`, and `cj_message_context_profile` for active bound dynamic accounts; `cj_demo_guard_invitation()` keeps 0067 branches verbatim; down refuses while `cj_account` holds rows) | `backend/migrations/down/0081_cj_account_roster.down.sql` |
| 82 | v4_focus_tables_rls | `backend/migrations/0082_v4_focus_tables_rls.sql` (#3653 Build 109 Phase 1-A Batch 1: 5-table flat-closure core schema `cj_dialogue_episode`, `cj_focus_frame`, `cj_decision_slot`, `cj_turn_binding`, `cj_turn_event` with strict CHECK/UNIQUE/FK/GIN/partial-unique constraints, multi-dimensional-safe 1-D `uuid[]` validator, DB `clock_timestamp()` stamping, MVCC shared-lock runtime write barrier, pre-lock auth-checked contiguous turn-event ordering trigger, immutability and no-truncate triggers, `ENABLE + FORCE ROW LEVEL SECURITY` enforcing double-GUC (`cj.message_scope` + `trip_scope_for` `cj.trip_scope`) consistency + `RESTRICTIVE` `account_retired`, runtime `SELECT, INSERT` only, `cj_local_cleanup` `SELECT` bound to frozen `plan_bytes` `domain_scope` and `DELETE` bound to active `in_progress` step digest + `cj_account_fence`, zero privileges for ops/signin/PUBLIC; down refuses while rows exist) | `backend/migrations/down/0082_v4_focus_tables_rls.down.sql` |
| 83 | v4_focus_provenance_cleanup | `backend/migrations/0083_v4_focus_provenance_cleanup.sql` (#3653 Build 109 Phase 1-A Batch 2: authoritative erasable payload registry `cj_v4_payload_registry` with one-way blanking, DB clock stamping, and composite FKs from `cj_decision_slot(scope,item_ref)` and `cj_turn_event(scope,payload_ref)`, irreversible `cj_v4_revoked_root` fence ledger, MVCC write-skew barrier + dual `cj_v4_revoked_root`/`0044 cj_memory_erasure_fence` insert guards on payloads and slots, fail-closed `SECURITY INVOKER` `SET search_path = ''` visibility helpers `cj_v4_slot_visible` / `cj_v4_payload_visible` (runtime-only `EXECUTE`, `row_security_active` fail-closed), and `cj_local_cleanup` exclusive-barrier `cj_v4_cleanup_erase_roots` and `cj_v4_cleanup_purge_account` functions; down refuses while rows exist) | `backend/migrations/down/0083_v4_focus_provenance_cleanup.down.sql` |
| 84 | v4_focus_pins_and_registry | `backend/migrations/0084_v4_focus_pins_and_registry.sql` (#3653 Build 109 Phase 1-A Batch 3: singleton non-PII `cj_v4_restore_fence_pin` table bound to live `cj.deployment_identity.instance` + fail-closed `cj_v4_schema_contract_check()` and `cj_v4_restore_fence_ready(expected_registry_sha256, min_schema_version)` verifying role safety (`NOT rolsuper AND NOT rolbypassrls`), FORCE RLS, `has_any_column_privilege` column/table/function least-privilege grants, `pg_policies` completeness, and reconciled instance + storage-registry SHA-256 pin before serving after restore; starts empty for clean bootstrap/rollback; down refuses while pin row exists) | `backend/migrations/down/0084_v4_focus_pins_and_registry.down.sql` |
| 85 | expiry_extension_and_feedback_consent_rls | `backend/migrations/0085_expiry_extension_and_feedback_consent_rls.sql` (#3653 P0-FIX-2: raises `cj_demo_invitation_shape` upper bound from `2027-02-01` to `2027-05-01 00:00 Asia/Shanghai` matching `authorization_deadlines.json` `hk_demo`, preserving the 0063 pool-account shape; closes the 0080 `cj_ops_feedback_ro` pre-consent gap without modifying applied 0080 by granting `SELECT(changed_at)` on `cj_lio_chat_review_consent` and `SELECT(created_at)` on `cj_lio_turn_trace` and enforcing `cj_lio_turn_trace.created_at >= latest.changed_at` directly in RLS; down refuses while any Demo invitation ends after `2027-02-01`) | `backend/migrations/down/0085_expiry_extension_and_feedback_consent_rls.down.sql` |

Domain SQL stays in each domain directory so tests and the chain use the same bytes.
Changing a registered file requires updating its manifest sha256 in the same PR; once a
version has been applied to any shared database, add a new version instead of editing it.

```bash
uv run --locked python -B scripts/migrate.py verify          # fresh private cluster: up, down to empty, up
uv run --locked python -B scripts/migrate.py up --conninfo-json conn.json
uv run --locked python -B scripts/migrate.py status --conninfo-json conn.json
```

`conn.json` holds explicit psycopg connection keyword arguments; ambient `PG*` variables
are refused. PostgreSQL binaries for `verify` come from `CJ_PG_BINDIR` or `pg_config`.

Known limits (decisions still open, not solved by this chain):

- Domain tables live in schema `public`; moving them into `cj` needs a search_path and
  provisioning decision across all domains.
- Runtime access goes through the local-only role `cj_m1_runtime` (v11 onward: minimal
  grants plus ENABLE/FORCE RLS per table) and, for the #26/#27 cleanup paths only, the
  local-only `cj_local_cleanup` role (v32); the operations console API path alone logs in as
  the local-only `cj_ops_console` role (v58); the Demo signing worker alone logs in as the
  local-only `cj_signin_worker` role for formal sign-in (v63). None is a production provisioning decision.
- `down` files for versions 1–12 and 15 drop tables and their data unconditionally; later
  versions refuse to go down while data they introduced exists (ADR-0007). Use any down only on
  disposable databases; a rollback on a database holding user data needs explicit operator
  approval.
