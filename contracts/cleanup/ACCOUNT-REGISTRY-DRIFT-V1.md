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

### One decision per completion version

Adoption is **all readers or none** for each completion version. Include
every host serving that version, every supported build, original journal
recovery after restart, remote bindings and offline readers that may return.
The wire carries no adoption marker. Never infer adoption per journal, token,
device, operation or request. A notification or successful decode proves
nothing about acceptance of changed semantics.

Before any exception, require explicit JT approval for the affected clauses,
a complete reader inventory and independent compatibility evidence for every
reader of that version. Otherwise **deny every exception** for that version.
Unknown, mixed or legacy coverage stays on the frozen rules. If an old reader
must retain those rules, use a separately versioned interface before any
incompatible rollout. This supplement introduces no such interface.

The implementation proposed in #3117 has one shared boolean for continuation
and both reads. It cannot isolate versions. If either version lacks complete
adoption, keep the shared exception off for both reads and continuation. Even
unanimous adoption does not authorize enabling the switch or deployment.
No adoption is recorded here. Off still permits the ordinary, strictly
matching path. It never permits a descriptive mismatch or a blocked-bit
exception for device completion.

### Clause register

Line numbers refer to the frozen files at `7cb367f110877274cbbe97d753f34c7096e689d5`.
Part A is the existing final-progress clarification (#3056), independent of
this switch. Part B below is conditional on both the adoption gate and separate
activation approval. Off or unadopted means no Part B exception, including for
a historical blocked bit. All other requirements continue unchanged.

| Source | Scope and effect |
|---|---|
| [CLEANUP@1.0](V1.md) lines 99–104 and [API@1](API-V1.md) lines 68–71, 79–84 | A. Audit unfinished coverage. Once all frozen targets have confirmed steps, later progress reads do not repeat the audit or write a block. Online progress remains limited to that frozen scope. |
| [CLEANUP@1.0](V1.md) lines 20–24, [CLEANUP@1.1](V1.1.md) lines 3–6 and [design](DESIGN.md) lines 70–74 | B. Only an otherwise eligible original account operation can treat the closed comparison below as unchanged coverage for audit and continuation. Every other scope change still blocks. No new scope, codec conversion or replacement operation. |
| [API@1](API-V1.md) lines 52–56, 66–71 and [API@1.1](API-V1.1.md) lines 21–35 | B affects only the post-confirmation coverage comparison. Preparation and confirmation remain exact. The Apple code stays outside the canonical confirmation digest. A progress read never dispatches. |
| [COMPLETION@1](DEVICE-COMPLETION-V1.md) lines 30–37 (especially 33) and 56–59 | B for V3/V1. Only the original-to-live registry equality test may accept descriptive equivalence. Only a fully evidenced historical mislabel can pass the blocked check below. Live-to-live equality during projection (lines 44–49) stays exact. |
| [COMPLETION@2](DEVICE-COMPLETION-V2.md) lines 4–5, 9–14 and 17–21 (especially 19) | B for V4/V2 applies those same two exceptions to inherited proof and drift refusal. Adopting @2 alone never changes @1. V3 stays exclusively @1, V4 exclusively @2. |
| [DEVICE@4](DEVICE-V4.md) lines 66–70 (especially 69–70) | B. An equivalent description change alone need not block the original plan. Any added target still blocks unfinished work and device proof. No upgrade of DEVICE@3 calls or expansion to the two V4 families. |
| [CONTROL-RECORDS@1](CONTROL-RECORDS-V1.md) lines 73–85 and 94–95 | B. A stored bit on a fully confirmed, independently verified operation may be a historical mislabel for the device read only. A genuinely blocked operation or UNKNOWN native clear still forbids App-wide completion. No change to old host profiles, the five control slots or native removal checks (lines 37–56). |
| [INTENT@1](INTENT-V1.md) lines 23–36 and [host worker](OPERATIONS-V1.md) lines 16–22 | Neither part changes the unblocked execution requirement, original intent, task ownership, accounting barrier or UNKNOWN handling. No exception for legacy internal progress, memory or diagnostics. |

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

The source of the list is the 2026-12-11 coordination decision 1087 for
[#3051](https://github.com/JTCAO515/G2C/issues/3051), recorded in the
project coordination archive (outside this repository). `reminders.md`
entry 1087 and `notes/lane-r.md` lines 120–124 select the **narrow** option
in `notes/r-3031-plan.md` §VII item 6 (line 308). Part B §III.2 lines
117–121 enumerate the exact sets below. The plan's SHA-256 is
`9a17dff1e30e9b8eef0b3cecb335fc7035697077fc4a03ca2af49d769b3d2ed0`.
Decision 1100 assigns the progress clarification to this supplement.
These decisions select design scope only. They grant no production authority.

The broader alternative in §VII.6 was not selected. Changes to `status`,
`source`, `public_stores` and `staff_stores` remain disqualifying.

Both manifests must be valid and gap-free. Require the same independent
inventory, protocol versions, retained control catalog and digests, leaf IDs,
per-leaf protocol and hook availability. Compare against the frozen original
even after multiple releases. Only these fields may be removed for comparison.

| Location and plan line | Exact keys |
|---|---|
| Document root, line 119 | `version`, `evidence_tree`, `candidate_sources`, `production_activation` |
| Ordinary target leaf under `stores`, line 118 | `sensitive_fields`, `retention`, `retention_details`, `retention_category`, `owner_line` |

In the validated `stores` tree a node with object children in `objects` is
a parent. A leaf has no `objects`, an empty list or only string entries.
Mixed object/string lists and malformed nodes fail validation. Exclude the
entire `cleanup-control` tree even where a slot resembles a leaf.

No removal at parent nodes, inside nested values, in `cleanup-control` or
elsewhere. The remaining JSON must match, including array order, types and
numeric tokens. Formatting and object key order may differ. Reject any
unlisted difference, including new or missing targets, `objects`, permissions,
`principal_binding`, `restore_fence`, hook, protocol or control slot changes.
Use original registry, entry and request digests throughout. Never rewrite
stored bytes, infer a new retention policy or extend the deletion scope.

### What the host reads

The following source trace uses the same baseline as the clause register,
independent of #3117. The full raw document, including all four keys, remains
bound by its digest. These exceptions never authorize ignoring a malformed
manifest or changing a policy, permission, retention period or deployment.

| Root key (plan line 119) | Actual account cleanup use |
|---|---|
| `version` | [Registry freeze](../../backend/cleanup/cj_cleanup/registry.py) line 49 requires a valid identifier. A different valid label changes the raw digest. It does not choose a protocol or hook. Missing or invalid labels fail. |
| `evidence_tree` | Root provenance. The freezer walks `stores` (lines 51–78), with no lookup of this field for target IDs or controls. It cannot select a source revision to execute. |
| `candidate_sources` | Root source metadata. The [local loader](../../backend/cj_api/local_cleanup.py) lines 41–59 reads a separate five-key host configuration. Its own version selects the hook factory and control profile. No source in this field is loaded. |
| `production_activation` | Root description only. [Host assembly](../../deploy/hk/configuration.py) lines 695–710 supplies the independent inventory, registry path, control profile and injected hooks. This key cannot turn on a feature, confer a role or override an activation block. |

The freezer selects targets and hook availability from the independent
inventory, the validated `stores` tree and explicit protocol versions.
Of the four root fields it looks up only `version`, for syntax validation.
The [host configuration rules](HOST-CONFIG-V2.md) lines 18–28 still apply.
The local runtime passes bytes, independent inventory and explicit protocol
versions to the freezer (lines 69–72). It binds scopes, plans and hooks in
code (lines 118–148). The [restricted runtime](../../backend/cj_api/supabase_cleanup.py)
inherits this composition (lines 33–40). [Store creation](../../backend/cleanup/cj_cleanup/store.py)
lines 187–193 checks gaps, selected targets and provided hooks. No root
metadata supplies authority for those checks. If any reader starts using
a listed key to set permissions, targets, handlers or data policy, keep the
exception disabled until the contract and all consumers are reassessed.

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
| The original account plan's device-cache step is unknown. Only its leaf's `retention` changes. Two identical authenticated reports arrive | The POST acknowledges device state only. Reconcile the original intent. Only an already authorized pending step can dispatch, at most once. A later GET may return complete and the original digest after all proof checks. |
| All steps confirmed, historical blocked bit set, only root `version` changed | Progress stays complete. Verified device content may be complete. The stored bit stays set. With the profile off, device content stays blocked. |
| Only `owner_line` changes between preparation and confirmation | 409, still prepared, progress readable, no retirement or dispatch. |
| After intent commit a leaf gains `principal_binding` or changes `objects` | Zero executions of that step. Preserve the fence and intent, block the unfinished operation. |
| A new target appears after completion | Progress remains complete for the old scope. Device proof is blocked. No automatic backfill or deletion. |
| A parent gains `retention`, a control slot changes or a new key appears beside a permitted leaf edit | Incompatible. No pinning. |
| Wrong subject, fence, digest, protocol, signature, expired token or substituted receipt | Reject or withhold proof. Never infer success from missing evidence. |
| A device reports confirmed but a domain result is missing or an account gate is unresolved | No complete content proof or native finalization. |
| The switch is off and only a description changed | Both versions refuse complete evidence. Do not upgrade V3 to V4 or retry an uncertain deletion. |
| One V3 reader is unverified, even if all V4 readers are verified | Reject adoption for @1. The shared switch stays off for both versions and continuation. |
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
dispatch. Check the per-read pinned/refused logging for volume and privacy.
Verify registry-only CI reporting with full history. The proposed code-path
guard does not cover this table. Review changes to this table separately
from registry changes and extend the guard before activation. Keep per-table
recovery counts in #3084 separate from dispatch counts. No activation, production
or real-device acceptance follows from this supplement.
