# CLEANUP-ACCOUNT-REGISTRY-DRIFT@1

Additive account cleanup profile for #3051 and #3031. Default **off**.
This document defines when an explicitly adopted profile can use the original
registry for an already confirmed account operation. It grants no permission
to activate a host, change access rights or perform a deletion.

## Compatibility and adoption

| Original device journal | Original read contract | Consumer |
|---|---|---|
| [DEVICE@3](DEVICE-V3.md), 19 targets | [COMPLETION@1](DEVICE-COMPLETION-V1.md), GET /v1/cleanup-device-completions/{original_invocation_id} | V3 recovery and control records (#450) |
| [DEVICE@4](DEVICE-V4.md), 21 targets | [COMPLETION@2](DEVICE-COMPLETION-V2.md), GET /v2/cleanup-device-completions/{original_invocation_id} | V4 recovery including paired journals (#468, #460) |

Both mappings require the original Device credential and the exact original
`request_digest` query. They retain the same response version, fields, 4096-byte
limit, no-store policy, owner checks and receipt bytes. No client selector, automatic
upgrade, replay across versions or conversion of a stored journal is allowed.
A V3 receipt cannot cover V4's two additional families.

The frozen contracts require exact registry agreement. Consumers that have
not adopted this profile retain that rule. Wire compatibility alone cannot
establish acceptance of a different completion decision. This profile is separately versioned and
applies only where the host and affected consumers explicitly adopt it.
It defines the same narrow equivalence for each mapping above. If a deployment
cannot isolate legacy consumers or prove acceptance for all affected readers,
keep the exception off. A distinct version must precede any incompatible
rollout. No new wire version or negotiation mechanism is introduced here.

## Which operation can continue

1. Preparation and confirmation follow [API@1](API-V1.md) and
   [API@1.1](API-V1.1.md). Require the original explicit confirmation and
   exact registry bytes, inventory and plan. Recheck at creation and before
   committing retirement. Even a description change during confirmation
   conflicts (409). Do not install a fence or dispatch a hook on conflict.
2. After confirmation, require the same authenticated subject, original
   operation, confirmed request and active retirement fence for that operation.
   The request and operation must agree on confirmation digest, plan digest,
   frozen registry bytes and inventory. The frozen targets must equal the
   independent inventory. Missing or inconsistent evidence denies continuation.
   A progress credential or device report cannot authorize another deletion.
3. Only an unfinished, unblocked **account** operation may continue on its
   original plan. Memory erasure, diagnostics, standalone device invalidation
   and expiry receive no exception. Keep task-stop, accounting, owner and
   [intent](INTENT-V1.md) barriers. An existing intent can only reconcile
   its original result. Never repeat an uncertain execution.
4. Compare the live registry with the operation's own original at each audit.
   Construct the request from the audited manifest. After committing a new
   intent, recheck the original fence and current coverage before dispatch.
   On incompatible drift, refuse dispatch and latch the unfinished operation
   blocked. Preserve the original plan and intent. A later revert cannot
   unlatch it. No replacement operation or extra target is authorized.
   Report drift refusals to operators using fixed messages and counts only.
   Invalid or unreadable manifests withhold execution and completion evidence.

## Closed comparison

Both manifests must be valid and gap-free. Require the same independent
inventory, protocol versions, retained control catalog and digests, leaf IDs,
per-leaf protocol and hook availability. Compare against the frozen original
even after multiple releases. Only these fields may be removed for comparison.

| Location | Exact keys |
|---|---|
| Document root | `version`, `evidence_tree`, `candidate_sources`, `production_activation` |
| Ordinary target leaf under `stores` | `sensitive_fields`, `retention`, `retention_details`, `retention_category`, `owner_line` |

No removal at parent nodes, inside nested values, in `cleanup-control` or
elsewhere. The remaining JSON must match, including array order, types and
numeric tokens. Formatting and object key order may differ. Reject any
unlisted difference, including new or missing targets, `objects`, permissions,
`principal_binding`, `restore_fence`, hook, protocol or control slot changes.
Use original registry, entry and request digests throughout. Never rewrite
stored bytes, infer a new retention policy or extend the deletion scope.

## Progress and device evidence

[Online progress](V1.md) is final for the original frozen scope once every
target has its own confirmed step. A later audit cannot add targets or undo
that result (#3056). Restricted progress can report `online_status=complete`
even for a historically mislabelled row. It leaves the stored blocked bit
intact. Unfinished progress still audits coverage and can latch blocked.
A decision about newly registered storage belongs to its own review (#3052).

For `account_cleanup`, the device GET remains a bounded read-only observation
of the exact original call. Use one repeatable-read snapshot. Never audit, latch, resume, dispatch,
issue a credential or clear a device record from this GET.

- With the exception off, a changed registry or stored blocked bit still
  prevents complete device evidence. With this profile adopted, only exact
  or equivalent coverage qualifies. Incompatible coverage still yields
  `content_status=blocked`, even when online progress is complete.
- An old blocked bit may be disregarded **only for this observation** when
  every frozen step is confirmed and all original evidence verifies. Require
  matching request digests, byte-identical confirmed step receipts and atomic
  domain results, valid device binding and call evidence, and no unresolved
  account gate. Missing results or an unresolved gate withhold completion.
  Never clear the bit. Unfinished blocked operations stay blocked.
- Return the original `registry_digest`, `complete_scope=frozen_online_domains_only`
  and `business_access=not_granted`. Compare the live registry before and
  after projection, including commit and close, **exactly**. Even a formatting
  change during the read withholds the response. Reverify the original
  credential before returning. All checks outside the two explicitly scoped
  decisions above remain unchanged.
- Device state is independent of content status. The iOS consumer still needs
  its own acknowledged confirmed receipt with the exact digest, the original
  scope and the registered five-slot [control policy](CONTROL-RECORDS-V1.md).
  Finalization requires retired writers, exact owned records and verified
  absence. The device GET cannot prove native removal, backups, external retention,
  Apple revocation or all-device completion.

Standalone `session_invalid` and `offline_expired` calls keep
`content_status=not_applicable`, null registry and control fields, and
`complete_scope=original_device_action_only`. A later fence cannot retarget them.

## Positive and negative examples

These examples specify expected results. Unless stated otherwise,
assume a confirmed fenced account, valid original evidence and explicit
profile adoption. Each device example applies separately to V3/V1 and V4/V2.

| Input or interleaving | Required result |
|---|---|
| Original device step unknown, only a leaf's `retention` changes, then two identical authenticated reports arrive | Reconcile the original intent. At most one dispatch of a newly pending final step. With all evidence confirmed, return complete and the original digest. |
| All steps confirmed, historical blocked bit set, only root `version` changed | Progress stays complete. Verified device content may be complete. The stored bit stays set. With the profile off, device content stays blocked. |
| Only `owner_line` changes between preparation and confirmation | 409, still prepared, progress readable, no retirement or dispatch. |
| After intent commit a leaf gains `principal_binding` or changes `objects` | Zero executions of that step. Preserve the fence and intent, block the unfinished operation. |
| A new target appears after completion | Progress remains complete for the old scope. Device proof is blocked. No automatic backfill or deletion. |
| A parent gains `retention`, a control slot changes or a new key appears beside a permitted leaf edit | Incompatible. No pinning. |
| Wrong subject, fence, digest, protocol, signature, expired token or substituted receipt | Reject or withhold proof. Never infer success from missing evidence. |
| A device reports confirmed but a domain result is missing or an account gate is unresolved | No complete content proof or native finalization. |
| An unadopted V3 journal encounters a description-only change | Apply the frozen @1 refusal. Do not upgrade it to @2 or infer profile adoption from its credential. |
| Content is complete but the original device ACK or control policy is absent | The device cannot finalize its control records. Preserve the original evidence. |
| Projection starts and ends with different live bytes, each equivalent to the original | Withhold the response. Equivalence is never used between the two live reads. |

## Rollback and outstanding checks

Keep `CJ_CLEANUP_PIN_DESCRIPTIVE_DRIFT` off. The proposed host setting is
not registered or wired by this document. Turning off the exception restores
strict comparison for subsequent reads and audits. An unfinished operation
may then latch blocked. Confirmation, fence and pre-dispatch safety checks
remain. Full code rollback requires reverting the implementation separately.
Neither rollback reverses committed effects or removes a fence.

Before activation, resolve the #3117 P2 findings. Verify both consumer versions
and notify their owners. Prove task-stop and gate recording for already blocked
operations or fix the early refusal. Cover progress denial on missing fences
or inconsistent digests. A 403 after report persistence cannot justify a new
dispatch. Verify registry-only CI reporting with full history and the separate
policy-change guard. Keep per-table recovery counts in #3084 separate from
dispatch counts. No activation, production or real-device acceptance follows
from this supplement.
