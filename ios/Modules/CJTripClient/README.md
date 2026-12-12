# CJTripClient

The [Trip client](Sources/CJTripClient/TripClient.swift) handles proposals, formal trips and original-action recovery. Lio changes require the traveler's confirmation. Verify the original action when the outcome is unknown. See [ADR-0014](../../../docs/adr/0014-journey-and-trip-ops.md) and [local Trip acceptance](../../App/README.md#trip-confirmation-on-ios-175).

## Dependencies

[Package.swift](Package.swift) resolves CJAPI from the iOS root package and uses the local CJAuth, CJMessageClient and CJStrictJSON packages. Follow the [Swift guide](../../README.md). The separate CJFoundation exports used during early integration are no longer build inputs.

Trip keeps its own namespace, records, authenticated data and file extension. It does not migrate Message or Memory records.

## Host consumption

Create one `TripClient` per trusted session lifetime, supplying explicit endpoint
bounds, a credential callback, `currentBinding`, original `SessionLifecycle` and
`SessionOperation`, optional `TripPendingStore`, and `NoRedirectTransport`.
`currentBinding` must return a binding **only while the host's real identity,
environment and account policy remain verified**. Session operation ownership,
a caller-supplied UUID, proposal GET, and display are not authentication or business
permission. The client checks the original session operation and binding before
and after credential/transport/storage callbacks. It never creates or restores a
session, account, key, namespace, bearer, confirmation, or server scope.

`TripBinding` includes explicit environment/account plus host generation/selection.
The trusted composition root owns these lifetimes; they are UI fences, not wire IDs.
Retain one `TripPresentation` and synchronously call `replace(binding:)` before
logout, environment/account/selection replacement, or authoritative invalidation.
This fences pending completions and empties private UI. Construct the new domain
client/presentation for a new session operation or account-specific pending store.
Language changes only replace the view's `TripLanguage`, preserving state.
Do not recreate an old operation or label an old response with a fresh binding.

Embed `TripProposalCard`, `TripListView`, and `TripDetailView` with that state.
At the original synchronous lifecycle event or button click, call
`prepareProposal(id:)`, `prepareTrip(id:)`, `prepareTrips(limit:more:)`, or
`prepareReconciliation()`. Keep the returned opaque `TripPresentationWork` before
creating the Task, then call `await state.perform(work)`. Never prepare fresh work
inside an already-queued old Task. Work is one-use and bound to this presentation
instance, host lifetime/binding, and the original proposal/detail/list generation.
The earlier candidate's no-origin async presentation methods were removed; this
is a source change for CJ006 consumption, not a compatibility shim. For example:

```swift
if let work = state.prepareReconciliation() {
    Task { await state.perform(work) }
}
```

Preparing a newer operation synchronously invalidates the old work in that lane.
`selectPending` also captures its selection generation before storage/key callbacks;
older callbacks cannot replace a newer selection in the same account. The list's detail selection and optional original-action
selection call the same domain APIs. Components contain no CJShell/navigation root
or alternate Trip source. The host decides where to place the detail/card.

`TripPendingStore` requires an already-existing private 0700 directory, explicit
limits, expected key ID and the official `MessageEncryptionKeyProvider` with the
exact Trip namespace. It only looks up the existing key. Missing/unknown keys,
changed directory, namespace mismatch or malformed ciphertext fail visibly;
there is no plaintext fallback, new-key retry, automatic cleanup or deletion.
Appends go through a synced hidden temporary entry and a no-replace rename, so a
crash leaves only that entry; readers skip it and `clearLocalFiles` erases it. Key
creation still requires a literally empty namespace.
The host remains responsible for accepted private-storage registry/retention and
cleanup integration before activation. Never provide a shared/old account directory.

## Accepted formal detail byte source

[AcceptedTripDetailSnapshot.apiSourceCommit](Sources/CJTripClient/AcceptedTripDetailSnapshot.swift) identifies the original snapshot source. The manifest resolves CJAPI from this checkout.

- Synchronously call `prepareDetailSnapshot(id:binding:)` at the original formal
  selection event, before queuing a Task. It returns an opaque one-use
  `TripDetailSnapshotRequest`; caller IDs only request a GET, never declare acceptance.
- `await detailSnapshot(for:)` performs exactly one existing generated `getTrip`.
  Actual null returns nil. Only a fully decoded/validated formal record with the
  original Trip ID, positive version, matching trace and current original lifetime
  becomes an `AcceptedTripDetailSnapshot`. Proposal/receipt/error/malformed/fallback
  bodies cannot produce that handle. Constructors are closed to consumers.
- `withCurrentDetailSnapshot(_:read:)` exposes the exact received response `Data`,
  the same official `TripRecord`, original request-ID trace and original `TripBinding`
  to a synchronous read-only closure. It checks the original source before and
  after the closure. Data is the transport's received buffer, never encoded from
  a decoded model. Description/debug/reflection of the handle reveal no raw content.
- After any consumer await, call `validateDetailSnapshot(_:)` and recheck again
  immediately before external use. No caller-supplied fresh identity can relabel
  the handle. A synchronous callback that retires the source withholds its result.
- A new preparation, `invalidateDetailSnapshots()`, full client invalidation,
  `TripPresentation.prepareTrip`, or an ordinary `detail` read retires previous
  snapshot sources. Session/account/environment/binding selection changes also
  deny old sources. Use the explicit selection invalidation at a host selection
  change even if no replacement GET will be made. Source retirement first validates
  the original binding; stale callers cannot retire a newer account's source.
  Existing prepared detail UI work is bound to its captured source, so it cannot
  retire or apply over a newer snapshot selection while queued or in flight.

The old `detail(id:binding:) -> TripRecord?` signature and record/null/error behavior
remain available. The new hook adds no request to that path. All capture storage
is per-exchange, bounded, transient memory. The returned handle proves only this
client's current acceptance of a particular formal-detail response. It grants no
TTL, offline key, cache write, remote-revocation, cleanup or offline-session policy.
A consumer extracting Data remains responsible for its own identity/source fence
before persistence/display; do not perform side effects inside the read callback.
CJ022's adapter/format/policy remains its original owner's scope.

Actual checks and public API examples: `evidence/accepted-detail-snapshot/REPORT.md`.

## Decisions and unknown results

A decision is two explicit steps (P2c, CJ-015):

1. `prepare(_:proposal:binding:)` asks `POST /v1/trip-confirmations` for one signed original
   action. It is read-only on the server and writes nothing locally. The response must repeat
   the exact reviewed proposal, the requested action ID and kind, and a `tc1.<expires>.<mac>`
   reference whose expiry equals `expires_at` and does not exceed the proposal's expiry;
   anything else is `invalidResponse`. The client generates the action ID once per
   preparation; it never invents a confirmation reference.
2. `confirm(_:binding:now:)` runs only after the user confirms the prepared action on screen.
   It refuses within `confirmationClockMargin` (60 s) of expiry, encrypts and fsyncs the exact
   server bytes, then POSTs them unchanged.

Live writes need the host to grant `TripLiveWrites` through the public live initializer
together with a `TripPendingStore`; grant it only when the API host enforces signed
confirmations. `acceptsUserActions` is true only then; read-only and test clients report
false. `choose` remains inert for old hosts.

Review repair: the explicit live initializer owns a private no-redirect HTTP path for
only the two Trip POST operations; the shared read-only transport and MESSAGE gate
remain unchanged. Prepared actions are also bound to the original client instance,
generation and TripBinding, and fail before persistence after replacement/invalidation.
The `tc1` decimal expiry follows the server grammar exactly (no leading zero).

After an unknown outcome only `query(actionID:)` of the original action is allowed; no new
action for that proposal can be prepared while the original is unsettled. A missing receipt
before expiry stays `notObserved`. Once the signed expiry plus the clock margin has passed,
a missing receipt is final (`expiredUncommitted`): signed confirmations cannot commit after
expiry. The frozen record stays on disk, and the same proposal still cannot be decided from
this device; other proposals are unblocked.

Internal test-only `submitFixture` accepts an immutable proposal and an exact
synthetic server-held proof reference. `TripPending` freezes five validated ASCII
strings as compact JSON UTF8, matching public Python `Action.raw()` byte-for-byte.
It is encrypted and fsynced **before** credential lookup or request dispatch. An
existing action/proposal cannot be resubmitted, even after receipt success. Multiple
clicks never create an ID; this module never generates business action IDs.

All uncertain or failed attempts remain pending. Reopening only permits
`query(actionID:)`, using the original durable action and bytes. Null means not
observed, not noncommit; no new-ID retry or latest-version inference is offered.
Before dispatch and settlement, the original record is authenticated and its exact
ciphertext is captured. After the final host binding callback, a callback-free
check revalidates the canonical directory and the same ciphertext at the original
filename. Displaced/deleted/replaced storage prevents outflow; nothing is restored,
cleared or resent automatically. This is a callback-boundary check, not a lock
against arbitrary external processes.

A receipt is checked against action/kind/proposal/hash/trip and original expected
version+1 for accept. Reject requires actual null; nonnull generated oneOf fallbacks
are rejected for receipt, version, detail and cursors. Receipt version remains
historical; formal list/detail are independently read current records.

Pending content/hash/basis/expectedVersion are preserved, as are pending facts.
Terminal candidates remain readable. Elapsed pending displays its deadline without
claiming server retirement. Rejecting a candidate is distinct from canceling RUN;
there is no generation-cancel API in this package.

The list follows C byte-order keyset semantics, exact last-ID cursors and bounded
limits. A nonempty short page still has a cursor; only an empty page ends that
traversal. No cross-page snapshot or complete-inventory claim is made.

Local files alone cannot prove absence of an old entirely deleted/rolled-back ledger.
Append-only persistence and directory fences do not solve hostile same-UID races,
backup rollback or authoritative cleanup. This remains a limit of host-granted live
writes; signed preparation is not a backup restore policy. Historical candidate checks
did not perform migration, production storage activation, product API network call, SQL,
Keychain access, paid provider calls, permission changes or deployment.

## Verification

Run `swift test --force-resolved-versions --package-path ios/Modules/CJTripClient` from the repository root. The [repair report](https://github.com/JTCAO515/G2C/blob/evidence-archive-2026-10-27/ios/Modules/CJTripClient/evidence/repair-c782339/REPORT.md) and [original validation](https://github.com/JTCAO515/G2C/blob/evidence-archive-2026-10-27/ios/Modules/CJTripClient/evidence/VALIDATION.md) describe historical candidates.
A simulator SDK build is not simulator UI, VoiceOver, real App or physical-device
acceptance. SwiftUI task cancellation is cooperative; state ownership is rechecked
separately so a canceled original-action read returns to unknown instead of staying
busy ([Apple task cancellation](https://developer.apple.com/documentation/swift/task/cancel())).


## PLACE@1.0 read-only data consumption (#266 L0)

`PlaceResultV1.decode` consumes only `PLACE-result.1` from the frozen B contract.
The schema and observed states are closed: missing/unknown/empty/null do not become
zero coordinates, an address, an official translation or a different coordinate
role. Decimal strings and exact original UTF8 are retained; JSON integer grammar
is checked from original tokens, with no floating conversion. Source offset/fold
and microsecond ordering are preserved. All validation is at this external data
boundary; the resulting immutable values grant no AUTH, freshness, adoption or
execution permission.

The local golden resource is an exact SHA256-pinned copy of
`contracts/place/v1-examples.json`; every value is synthetic. Positive and actual
malformed-input decoding tests cover the contract's negative notes and producer
vectors. This supplies no PLACE transport or tool dispatch and proves **L0 only**.
Check [#266](https://github.com/JTCAO515/G2C/issues/266) for separate PLACE/map integration evidence.

M3 #418: `TripPendingStore.clearLocalFiles()` physically clears the exact encrypted
Trip journal and its two manual-action/rejection siblings. Unknown entries, links
and directory replacement fail; partial failures do not report completion and may
be retried against the same stores. It requires no decrypt/key lookup. The trusted
cleanup host must first retire bound clients. Scoped/planning journals remain
owned by CJManualPreviewClient and are not covered by this primitive.
For CLEANUP@1.0 App integration and native deletion, see [#27](https://github.com/JTCAO515/G2C/issues/27).
