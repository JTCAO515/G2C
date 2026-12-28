import CJTripClient
import Foundation
import Observation

/// #2644 P4-g: the App's one source for "this journey" (contracts/journey/V1.md): the last `GET /v1/journey` read,
/// and every write to it. Pages project from `snapshot`; nothing here keeps a copy of its own that could drift
/// from the server's (#2428).
///
/// Writes follow the contract's idempotency rules (section 6): a write keeps its `client_action_id` until its
/// outcome is known. No answer, a 503 or an `unknown` state is reconciled through `GET /v1/journey/actions` with the
/// same id, never sent again as a new action; `busy` is sent again unchanged; only a write known not to have been
/// saved may be redone, and then by the caller, with a new id, on the fresh snapshot.
@MainActor @Observable
final class LioJourneyStore {
    enum Outcome: Equatable {
        /// Written (`saved`; `proposed` never comes back to an App write). The snapshot was read again.
        case saved(JourneyV1.WriteResult)
        /// Known not written. On `version` or `journey` the snapshot was read again: build the change again on
        /// it, with a new id.
        case notSaved(JourneyV1.WriteResult)
        /// Not known yet: the id stays in `unresolved` until `reconcile()` learns the outcome.
        case unknown(actionID: String)
        /// Nothing was written and nothing will be (signed out, refused, or a request this build could not form).
        case failed(LioJourneyFailure)
    }

    /// How long after a write was last sent a missing action (`unknown_action`) still may be on its way. After it,
    /// the write is taken as not saved.
    static let inFlightWindow: Duration = .seconds(120)
    /// `busy` (503 or reason): the same request again after `Retry-After` (5 s), at most this many times in all.
    static let busyAttempts = 3

    private(set) var snapshot: JourneyV1.Snapshot?
    /// Presentation only. Never turn an ordinary offline read into a withdrawal.
    private(set) var withdrawnTripIDs: Set<String> = []
    private(set) var accessRefused = false
    var visibleSnapshot: JourneyV1.Snapshot? {
        accessRefused ? nil : snapshot
    }
    /// A version alone is ambiguous across trips and across corrections to the same version.
    struct DisplayIdentity: Equatable {
        let journeyID: String?
        let trip: JourneyV1.TripRef?
    }
    var displayIdentity: DisplayIdentity? {
        guard let current = visibleSnapshot else { return nil }
        return DisplayIdentity(journeyID: current.journey?.journeyID, trip: current.trip.map {
            .init(tripID: $0.tripID, version: $0.version, contentSHA256: $0.contentSHA256)
        })
    }

    /// The last read failed; `snapshot` still shows the last good read (a failure never empties a page).
    private(set) var readFailure: LioJourneyFailure?
    /// Writes whose outcome is not known yet, oldest first.
    private(set) var unresolved: [String] = []
    /// Pending `end()` actions bound to the exact `journey_id` they targeted (`actionID -> journeyID`),
    /// so late reconciliation of an ended J1 never clears a newly created active J2 (P11/R09).
    private(set) var pendingEnds: [String: String] = [:]
    /// Ended journey IDs archived in this account session (newest first) for read-only historical lookup.
    private(set) var archivedEndedJourneyIDs: [String] = []
    /// Gated by `accessRefused` so a refused/signed-out session never surfaces prior archived journey IDs.
    var visibleArchivedEndedJourneyIDs: [String] {
        accessRefused ? [] : archivedEndedJourneyIDs
    }
    /// Outcomes `reconcile()` learned and nobody took yet (`takeSettled`), by action id. The canvas does not take
    /// them (its own writes end with the read after reconciling); only writes whose outcome was not known come in,
    /// so there is no cap.
    @ObservationIgnored private var settled: [String: Settled] = [:]

    @ObservationIgnored private var client: LioJourneyClient
    @ObservationIgnored private let pause: @MainActor (Duration) async throws -> Void
    @ObservationIgnored private let now: @MainActor () -> ContinuousClock.Instant
    @ObservationIgnored private var owner: UUID?
    @ObservationIgnored private var generation = 0
    @ObservationIgnored private var readSequence = 0
    /// Sequence at dispatch, not completion. A refusal is stale only if a later read succeeded or the client changed.
    @ObservationIgnored private var authorizedRead = 0
    @ObservationIgnored private var sentAt: [String: ContinuousClock.Instant] = [:]
    /// T05: binds `(journeyID, target)` to its in-flight unknown `clientActionID` so retries after disconnect
    /// strictly reuse the original `clientActionID` and never mint a second action ID.
    private enum PendingTargetKey: Hashable {
        case clearField(journeyID: String, field: ClearableField)
        case removeWish(journeyID: String, wishID: String)
        case deviceImport(journeyID: String)
    }
    @ObservationIgnored private var unresolvedByTarget: [PendingTargetKey: String] = [:]

    init(client: LioJourneyClient,
         pause: @escaping @MainActor (Duration) async throws -> Void = { try await Task.sleep(for: $0) },
         now: @escaping @MainActor () -> ContinuousClock.Instant = { .now }) {
        self.client = client
        self.pause = pause
        self.now = now
    }

    /// #2831 review: the same account's next session (a resume from the background, a retry). Everything stays — the
    /// last read, the writes not settled yet — and from now on goes through `client`. A write the previous client
    /// had sent and lost with its session is reconciled through this one by the same id.
    func rebind(client: LioJourneyClient) {
        invalidateBinding()
        self.client = client
    }

    private func invalidateBinding() {
        readSequence += 1
        authorizedRead = readSequence
    }

    /// Reads the journey again. `owner` is the signed-in session: when it changes, the previous account's journey
    /// and unresolved writes are dropped before anything is read.
    @discardableResult
    func refresh(owner: UUID?) async -> Bool {
        if owner != self.owner {
            self.owner = owner
            generation += 1
            invalidateBinding()
            withdrawnTripIDs = []
            accessRefused = false
            snapshot = nil
            readFailure = nil
            unresolved = []
            pendingEnds = [:]
            archivedEndedJourneyIDs = []
            settled = [:]
            sentAt = [:]
            unresolvedByTarget = [:]
        }
        guard owner != nil else { return false }
        return await read()
    }

    /// 4.0: the active journey, created when there is none (the App's only way to start one).
    @discardableResult
    func ensure() async -> JourneyV1.Journey? {
        let mine = generation
        var sequence = readSequence
        guard let value = try? await retryingBusy({
            guard mine == self.generation, sequence == self.readSequence else { throw CancellationError() }
            self.readSequence += 1
            sequence = self.readSequence
            return try await self.checkingAccess { try await self.client.ensure() }
        }), mine == generation, sequence == readSequence else { return nil }
        publish(value)
        return value.journey
    }

    /// 4.1: the traveler's own change, applied to the snapshot's current versions. Without a journey one is
    /// created first (4.0).
    func apply(_ ops: [JourneyV1.Op], actionID: String = JourneyV1.newActionID()) async -> Outcome {
        let mine = generation
        if snapshot?.journey == nil, await ensure() == nil {
            return .failed(mine == generation ? (readFailure ?? .unavailable) : .accountChanged)
        }
        // The account changed while the journey was being created: this change was the previous account's.
        guard mine == generation else { return .failed(.accountChanged) }
        guard let snapshot, let journey = snapshot.journey else { return .failed(readFailure ?? .unavailable) }
        let body: Data
        do {
            body = try JourneyV1.opsBody(actionID: actionID, journeyID: journey.journeyID, tripID: snapshot.trip?.tripID,
                                         expectedVersion: snapshot.trip?.version ?? 0,
                                         expectedNeedsVersion: snapshot.facts?.needsVersion ?? 0, ops: ops)
        } catch {
            return .failed(.invalidRequest)
        }
        return await write(actionID) { try await self.client.apply(body) }
    }

    /// 4.2 step 1: the confirmation to accept `opIDs` (nil: all) of a proposal, and the diff to show for it.
    func confirmation(proposalRef: String, opIDs: [Int]?) async -> Result<JourneyV1.ConfirmationReply, LioJourneyFailure> {
        guard let journey = snapshot?.journey,
              let body = try? JourneyV1.confirmationBody(journeyID: journey.journeyID, proposalRef: proposalRef, opIDs: opIDs)
        else { return .failure(.invalidRequest) }
        do {
            return .success(try await retryingBusy {
                try await self.checkingAccess { try await self.client.confirmation(body) }
            })
        } catch let failure as LioJourneyFailure {
            return .failure(failure)
        } catch {
            return .failure(.unavailable)
        }
    }

    /// 4.2 step 2. On `stale` take a new confirmation and show its diff again.
    func accept(proposalRef: String, opIDs: [Int], confirmation: String,
                actionID: String = JourneyV1.newActionID()) async -> Outcome {
        guard let journey = snapshot?.journey,
              let body = try? JourneyV1.acceptBody(actionID: actionID, journeyID: journey.journeyID,
                                                    proposalRef: proposalRef, opIDs: opIDs, confirmation: confirmation)
        else { return .failed(.invalidRequest) }
        return await write(actionID) { try await self.client.accept(body) }
    }

    func decline(proposalRef: String, actionID: String = JourneyV1.newActionID()) async -> Outcome {
        guard let journey = snapshot?.journey,
              let body = try? JourneyV1.declineBody(actionID: actionID, journeyID: journey.journeyID, proposalRef: proposalRef)
        else { return .failed(.invalidRequest) }
        return await write(actionID) { try await self.client.decline(body) }
    }

    /// 4.3: undo the latest version of the snapshot's Trip.
    func undo(actionID: String = JourneyV1.newActionID()) async -> Outcome {
        guard let journey = snapshot?.journey, let trip = snapshot?.trip,
              let body = try? JourneyV1.undoBody(actionID: actionID, journeyID: journey.journeyID,
                                                 trip: .init(tripID: trip.tripID, version: trip.version,
                                                             contentSHA256: trip.contentSHA256))
        else { return .failed(.invalidRequest) }
        return await write(actionID) { try await self.client.undo(body) }
    }

    /// 4.4 (P11/R09): end this journey with strict action-id -> journey-id binding.
    /// Reconciling a timed-out `end(J1)` later only archives J1 and never clears a newly created active J2.
    func end(actionID: String = JourneyV1.newActionID()) async -> Outcome {
        guard let journey = snapshot?.journey,
              let body = try? JourneyV1.endBody(actionID: actionID, journeyID: journey.journeyID)
        else { return .failed(.invalidRequest) }
        let targetJourneyID = journey.journeyID
        let mine = generation
        pendingEnds[actionID] = targetJourneyID
        let outcome = await write(actionID) { try await self.client.end(body) }
        guard mine == generation else { return .failed(.accountChanged) }
        switch outcome {
        case .saved:
            pendingEnds.removeValue(forKey: actionID)
            archiveEndedJourney(targetJourneyID)
        case .notSaved, .failed:
            pendingEnds.removeValue(forKey: actionID)
        case .unknown:
            pendingEnds[actionID] = targetJourneyID
        }
        return outcome
    }

    /// 2.1 (P11/R09): independent read-only fetch of an ended historical journey by `journey_id`.
    /// Never modifies the active `snapshot`, never touches `unresolved`, and never creates a journey.
    func readHistory(journeyID: String) async -> Result<JourneyV1.Snapshot, LioJourneyFailure> {
        let mine = generation
        do {
            let value = try await retryingBusy {
                guard mine == self.generation else { throw CancellationError() }
                return try await self.checkingAccess { try await self.client.history(journeyID: journeyID) }
            }
            guard mine == generation else { return .failure(.accountChanged) }
            guard let ended = value.journey, ended.journeyID == journeyID, ended.state == "ended" else {
                return .failure(.unavailable)
            }
            archiveEndedJourney(journeyID)
            return .success(value)
        } catch let failure as LioJourneyFailure {
            return .failure(mine == generation ? failure : .accountChanged)
        } catch {
            return .failure(mine == generation ? .unavailable : .accountChanged)
        }
    }

    private func archiveEndedJourney(_ journeyID: String) {
        archivedEndedJourneyIDs.removeAll { $0 == journeyID }
        archivedEndedJourneyIDs.insert(journeyID, at: 0)
        if archivedEndedJourneyIDs.count > 20 {
            archivedEndedJourneyIDs = Array(archivedEndedJourneyIDs.prefix(20))
        }
    }

    /// Fields on the active journey that the traveler can clear back to missing or remove (ADR-0014 §8).
    enum ClearableField: Sendable, Equatable, Hashable {
        case arrival
        case departure
        case partySize
        case pace
        case fixedItem(id: String)

        var op: JourneyV1.Op {
            let missing = JourneyV1.Value.object(["state": .string("missing")])
            let emptyEvent = JourneyV1.Value.object([
                "date": missing, "time": missing, "timezone": missing, "place": missing
            ])
            switch self {
            case .arrival: return .setFact("arrival", emptyEvent)
            case .departure: return .setFact("departure", emptyEvent)
            case .partySize: return .setFact("party_size", missing)
            case .pace: return .setFact("pace", missing)
            case .fixedItem(let id): return .fixedItemRemove(id)
            }
        }
    }

    /// Canonical request body for `POST /v1/journey/device-import` (JOURNEY@1 4.5).
    static func deviceImportBody(actionID: String, journeyID: String, expectedNeedsVersion: Int?,
                                 ops: [JourneyV1.Op]) throws -> Data {
        guard actionID.hasPrefix("app-"), actionID.utf8.count <= 128,
              actionID.wholeMatch(of: /app-[A-Za-z0-9_.:-]+/) != nil,
              ops.count <= 50,
              ops.allSatisfy({ $0.name == "set_fact" || $0.name == "fixed_item_upsert" })
        else { throw LioJourneyFailure.invalidRequest }
        var body: [String: JourneyV1.Value]
        if ops.isEmpty {
            body = [
                "client_action_id": .string(actionID),
                "consent": .bool(true),
                "journey_id": .string(journeyID),
                "ops": .array([])
            ]
        } else {
            // Reuse `JourneyV1.opsBody` so the wire version key stays owned by `CJTripClient`.
            let opsData = try JourneyV1.opsBody(
                actionID: actionID, journeyID: journeyID, tripID: nil, expectedVersion: 0,
                expectedNeedsVersion: expectedNeedsVersion, ops: ops
            )
            guard case .object(var fields) = try JourneyV1.Value.json(opsData) else {
                throw LioJourneyFailure.invalidRequest
            }
            fields.removeValue(forKey: "trip_id")
            fields.removeValue(forKey: "expected_version")
            fields["consent"] = .bool(true)
            body = fields
        }
        let encoded = JourneyV1.Value.object(body).encoded
        guard encoded.count <= JourneyV1.maximumRequestBytes else { throw LioJourneyFailure.invalidRequest }
        return encoded
    }

    /// T05: resolves an already-unresolved `(journeyID, target)` using its original `clientActionID` via
    /// `GET /v1/journey/actions` instead of ever generating a fresh action ID or duplicate POST.
    /// Returns `(outcome, reusableActionID)`: non-nil `outcome` finishes the retry; `nil` with `reusableActionID`
    /// means `inFlightWindow` elapsed with `unknown_action` so the caller may submit once with the SAME id.
    private func resolvePendingTarget(
        _ key: PendingTargetKey,
        expectedJourneyID: String?,
        expectedVersion: LioJourneyShownVersion?,
        expectedNeedsVersion: Int? = nil
    ) async -> (outcome: Outcome?, reusableActionID: String?) {
        guard let existingID = unresolvedByTarget[key] else { return (nil, nil) }
        let mine = generation
        let target = displayIdentity
        guard let found = await lookup(existingID) else {
            return (.unknown(actionID: existingID), existingID)
        }
        guard mine == generation else { return (.failed(.accountChanged), existingID) }
        switch found {
        case .result(let result):
            let settledOutcome = await settle(existingID, result, target)
            return (settledOutcome, existingID)
        case .missing:
            forget(existingID)
            await read()
            guard mine == generation else { return (.failed(.accountChanged), existingID) }
            if let mismatch = staleSnapshotMismatch(
                actionID: existingID,
                expectedJourneyID: expectedJourneyID,
                expectedVersion: expectedVersion,
                expectedNeedsVersion: expectedNeedsVersion
            ) {
                return (mismatch, existingID)
            }
            return (nil, existingID)
        }
    }

    private func staleSnapshotMismatch(
        actionID: String,
        expectedJourneyID: String?,
        expectedVersion: LioJourneyShownVersion?,
        expectedNeedsVersion: Int? = nil
    ) -> Outcome? {
        guard let snapshot, let journey = snapshot.journey else { return nil }
        if let expectedJourneyID, journey.journeyID != expectedJourneyID {
            return .notSaved(JourneyV1.WriteResult(
                actionID: actionID, state: .notSaved, reason: .journey,
                needsVersion: snapshot.facts?.needsVersion
            ))
        }
        if let expectedVersion {
            let liveTrip = snapshot.trip?.version ?? 0
            let liveNeeds = snapshot.facts?.needsVersion ?? 0
            if liveTrip != expectedVersion.tripVersion || liveNeeds != expectedVersion.needsVersion {
                return .notSaved(JourneyV1.WriteResult(
                    actionID: actionID, state: .notSaved, reason: .version,
                    needsVersion: liveNeeds
                ))
            }
        }
        if let expectedNeedsVersion {
            let liveNeeds = snapshot.facts?.needsVersion ?? 0
            if liveNeeds != expectedNeedsVersion {
                return .notSaved(JourneyV1.WriteResult(
                    actionID: actionID, state: .notSaved, reason: .version,
                    needsVersion: liveNeeds
                ))
            }
        }
        return nil
    }

    /// 4.5: record explicit consent and optionally upload local NEEDS trip details. Never creates a journey or sends
    /// anything unless `consent` is `true`. When `expectedJourneyID` / `expectedNeedsVersion` are provided (`T05`),
    /// refuses to apply a stale preview to a newer snapshot version, and strictly reuses the original `clientActionID`
    /// on retries after an `.unknown` outcome.
    func deviceImport(consent: Bool, ops: [JourneyV1.Op] = [],
                      expectedJourneyID: String? = nil,
                      expectedNeedsVersion: Int? = nil,
                      actionID: String = JourneyV1.newActionID()) async -> Outcome {
        guard consent else { return .failed(.invalidRequest) }
        let mine = generation
        if snapshot?.journey == nil {
            guard expectedJourneyID == nil else {
                return .notSaved(JourneyV1.WriteResult(actionID: actionID, state: .notSaved, reason: .journey))
            }
            if await ensure() == nil {
                return .failed(mine == generation ? (readFailure ?? .unavailable) : .accountChanged)
            }
        }
        guard mine == generation else { return .failed(.accountChanged) }
        guard let snapshot, let journey = snapshot.journey else { return .failed(readFailure ?? .unavailable) }
        let key = PendingTargetKey.deviceImport(journeyID: expectedJourneyID ?? journey.journeyID)
        let pendingCheck = await resolvePendingTarget(
            key,
            expectedJourneyID: expectedJourneyID,
            expectedVersion: nil,
            expectedNeedsVersion: expectedNeedsVersion
        )
        if let settled = pendingCheck.outcome { return settled }
        let effectiveActionID = pendingCheck.reusableActionID ?? actionID
        if let mismatch = staleSnapshotMismatch(
            actionID: effectiveActionID,
            expectedJourneyID: expectedJourneyID,
            expectedVersion: nil,
            expectedNeedsVersion: expectedNeedsVersion
        ) {
            return mismatch
        }
        guard let liveSnapshot = self.snapshot, let liveJourney = liveSnapshot.journey else {
            return .failed(readFailure ?? .unavailable)
        }
        let body: Data
        do {
            body = try Self.deviceImportBody(
                actionID: effectiveActionID, journeyID: liveJourney.journeyID,
                expectedNeedsVersion: ops.isEmpty ? nil : (expectedNeedsVersion ?? (liveSnapshot.facts?.needsVersion ?? 0)),
                ops: ops
            )
        } catch {
            return .failed(.invalidRequest)
        }
        let outcome = await write(effectiveActionID) { try await self.client.deviceImport(body) }
        if case .unknown(let id) = outcome, mine == generation {
            unresolvedByTarget[key] = id
        }
        return outcome
    }

    /// 4.1 / ADR-0014 §8 / T05: clear one saved trip detail field or remove one fixed item (flight/hotel) on the
    /// active journey. Never creates a journey implicitly, refuses to apply a stale dialog confirmation to a newer
    /// snapshot version, and strictly reuses the original `clientActionID` on offline/unknown retries.
    func clearField(
        _ field: ClearableField,
        expectedJourneyID: String? = nil,
        expectedVersion: LioJourneyShownVersion? = nil,
        actionID: String = JourneyV1.newActionID()
    ) async -> Outcome {
        let mine = generation
        guard let snapshot, let journey = snapshot.journey else { return .failed(.invalidRequest) }
        let key = PendingTargetKey.clearField(journeyID: expectedJourneyID ?? journey.journeyID, field: field)
        let pendingCheck = await resolvePendingTarget(
            key,
            expectedJourneyID: expectedJourneyID,
            expectedVersion: expectedVersion
        )
        if let settled = pendingCheck.outcome { return settled }
        let effectiveActionID = pendingCheck.reusableActionID ?? actionID
        if let mismatch = staleSnapshotMismatch(
            actionID: effectiveActionID,
            expectedJourneyID: expectedJourneyID,
            expectedVersion: expectedVersion
        ) {
            return mismatch
        }
        guard let liveSnapshot = self.snapshot, let liveJourney = liveSnapshot.journey else {
            return .failed(.invalidRequest)
        }
        let body: Data
        do {
            body = try JourneyV1.opsBody(
                actionID: effectiveActionID, journeyID: liveJourney.journeyID, tripID: liveSnapshot.trip?.tripID,
                expectedVersion: expectedVersion?.tripVersion ?? (liveSnapshot.trip?.version ?? 0),
                expectedNeedsVersion: expectedVersion?.needsVersion ?? (liveSnapshot.facts?.needsVersion ?? 0),
                ops: [field.op]
            )
        } catch {
            return .failed(.invalidRequest)
        }
        let outcome = await write(effectiveActionID) { try await self.client.apply(body) }
        if case .unknown(let id) = outcome, mine == generation {
            unresolvedByTarget[key] = id
        }
        return outcome
    }

    /// 4.1 / ADR-0014 §8 / T05: remove one wish from the active journey. Never creates a journey implicitly,
    /// refuses to apply a stale confirmation to a newer snapshot version, and strictly reuses the original
    /// `clientActionID` on offline/unknown retries.
    func removeWish(
        _ wishID: String,
        expectedJourneyID: String? = nil,
        expectedVersion: LioJourneyShownVersion? = nil,
        actionID: String = JourneyV1.newActionID()
    ) async -> Outcome {
        let mine = generation
        guard let snapshot, let journey = snapshot.journey else { return .failed(.invalidRequest) }
        let key = PendingTargetKey.removeWish(journeyID: expectedJourneyID ?? journey.journeyID, wishID: wishID)
        let pendingCheck = await resolvePendingTarget(
            key,
            expectedJourneyID: expectedJourneyID,
            expectedVersion: expectedVersion
        )
        if let settled = pendingCheck.outcome { return settled }
        let effectiveActionID = pendingCheck.reusableActionID ?? actionID
        if let mismatch = staleSnapshotMismatch(
            actionID: effectiveActionID,
            expectedJourneyID: expectedJourneyID,
            expectedVersion: expectedVersion
        ) {
            return mismatch
        }
        guard let liveSnapshot = self.snapshot, let liveJourney = liveSnapshot.journey else {
            return .failed(.invalidRequest)
        }
        let body: Data
        do {
            body = try JourneyV1.opsBody(
                actionID: effectiveActionID, journeyID: liveJourney.journeyID, tripID: liveSnapshot.trip?.tripID,
                expectedVersion: expectedVersion?.tripVersion ?? (liveSnapshot.trip?.version ?? 0),
                expectedNeedsVersion: expectedVersion?.needsVersion ?? (liveSnapshot.facts?.needsVersion ?? 0),
                ops: [.wishRemove(wishID)]
            )
        } catch {
            return .failed(.invalidRequest)
        }
        let outcome = await write(effectiveActionID) { try await self.client.apply(body) }
        if case .unknown(let id) = outcome, mine == generation {
            unresolvedByTarget[key] = id
        }
        return outcome
    }

    /// Asks the server about every unresolved write. A write found (saved or not) leaves the list and the journey
    /// is read again; a write still missing stays while it may be on its way (`inFlightWindow`).
    func reconcile() async {
        let mine = generation
        var learned = false
        for id in unresolved {
            let found = await lookup(id)
            guard mine == generation else { return }
            if let found {
                // Kept before the read: a read that fails does not lose what was learned.
                settled[id] = found
                if let endedJourneyID = pendingEnds.removeValue(forKey: id),
                   case .result(let res) = found, res.state == .saved {
                    // P11/R09: archive only the ended journey J1; never wipe an active J2.
                    archiveEndedJourney(endedJourneyID)
                }
                forget(id)
                learned = true
            }
        }
        if learned, mine == generation { await read() }
    }

    // MARK: - Internals

    /// What `reconcile()` learned about a write: its result (saved or not), or `missing` (not found after
    /// `inFlightWindow`: taken as not saved).
    enum Settled: Equatable { case result(JourneyV1.WriteResult), missing }

    /// U-4 (#2839): the outcome of a write `reconcile()` settled, by action id, once; nil when there is none (not
    /// settled yet, already taken, or settled through the write's own first lookup, whose `Outcome` the caller had).
    func takeSettled(_ id: String) -> Settled? {
        settled.removeValue(forKey: id)
    }

    /// A refusal affects presentation even when a write still needs reconciliation by its original id.
    private func checkingAccess<T>(_ request: @MainActor () async throws -> T) async throws -> T {
        let sequence = readSequence
        do {
            return try await request()
        } catch let failure as LioJourneyFailure where failure == .denied || failure == .signInRequired {
            withdrawAccess(since: sequence)
            throw failure
        }
    }

    private func withdrawAccess(since sequence: Int) {
        guard sequence >= authorizedRead else { return }
        // Invalidate every snapshot already in flight, including reads begun after the denied request.
        readSequence += 1
        accessRefused = true
        if let id = snapshot?.trip?.tripID { withdrawnTripIDs.insert(id) }
    }

    private func publish(_ value: JourneyV1.Snapshot) {
        authorizedRead = readSequence
        if let id = snapshot?.trip?.tripID, value.trip?.tripID != id { withdrawnTripIDs.insert(id) }
        if let id = value.journey?.adoptedFrom?.tripID { withdrawnTripIDs.insert(id) }
        if let id = value.trip?.tripID { withdrawnTripIDs.remove(id) }
        accessRefused = false
        snapshot = value
        readFailure = nil
    }

    @discardableResult
    private func read() async -> Bool {
        guard !Task.isCancelled else { return false }
        var sequence = readSequence
        let mine = generation
        do {
            let value = try await retryingBusy {
                guard mine == self.generation, sequence == self.readSequence else { throw CancellationError() }
                self.readSequence += 1
                sequence = self.readSequence
                return try await self.client.read()
            }
            guard mine == generation, sequence == readSequence, !Task.isCancelled else { return false }
            publish(value)
            return true
        } catch let failure as LioJourneyFailure {
            guard mine == generation, !Task.isCancelled else { return false }
            // A later attempt owns the read error, but only a successful snapshot supersedes a refusal.
            if sequence == readSequence { readFailure = failure }
            if failure == .denied || failure == .signInRequired { withdrawAccess(since: sequence) }
            return false
        } catch {
            return false
        }
    }

    private func write(_ id: String, _ send: @escaping @MainActor () async throws -> JourneyV1.WriteResult) async -> Outcome {
        let mine = generation
        let target = displayIdentity
        // An id still being reconciled is never sent again: its first request may already be saved.
        guard !unresolved.contains(id) else { return .unknown(actionID: id) }
        for attempt in 1...Self.busyAttempts {
            guard mine == generation else { return .failed(.accountChanged) }
            sentAt[id] = now()
            let result: JourneyV1.WriteResult
            do {
                result = try await checkingAccess(send)
            } catch LioJourneyFailure.busy {
                guard attempt < Self.busyAttempts, (try? await pause(.seconds(5))) != nil else { break }
                continue
            } catch let failure as LioJourneyFailure where failure != .unavailable {
                sentAt[id] = nil
                return .failed(failure)
            } catch {
                return await pending(id, mine, target)
            }
            guard mine == generation else { return .unknown(actionID: id) }
            if result.state == .notSaved, result.reason == .busy, attempt < Self.busyAttempts {
                guard (try? await pause(.seconds(5))) != nil else { break }
                continue
            }
            return await settle(id, result, target)
        }
        // Still busy: nothing was written.
        sentAt[id] = nil
        return .failed(.busy)
    }

    private func settle(_ id: String, _ result: JourneyV1.WriteResult, _ target: DisplayIdentity?) async -> Outcome {
        switch result.state {
        case .saved, .proposed:
            forget(id)
            // A newer read may already have replaced or withdrawn the target while the POST was in flight.
            if target == displayIdentity { await read() }
            return .saved(result)
        case .notSaved:
            forget(id)
            if target == displayIdentity, result.reason == .version || result.reason == .journey { await read() }
            return .notSaved(result)
        case .unknown:
            return await pending(id, generation, target)
        }
    }

    /// No outcome yet: ask once by the same id; otherwise keep it for `reconcile()`.
    private func pending(_ id: String, _ mine: Int, _ target: DisplayIdentity?) async -> Outcome {
        // A write of the previous account is not this account's to reconcile.
        guard mine == generation else { return .unknown(actionID: id) }
        if !unresolved.contains(id) { unresolved.append(id) }
        if case .result(let result)? = await lookup(id), mine == generation, result.state != .unknown {
            return await settle(id, result, target)
        }
        return .unknown(actionID: id)
    }

    /// nil: not known yet. `.missing`: not found and no longer possibly on its way (taken as not saved).
    private func lookup(_ id: String) async -> Settled? {
        do {
            let result = try await checkingAccess { try await client.action(id) }
            return result.state == .unknown ? nil : .result(result)
        } catch LioJourneyFailure.unknownAction {
            guard let sent = sentAt[id], now() - sent >= Self.inFlightWindow else { return nil }
            return .missing
        } catch {
            return nil
        }
    }

    private func forget(_ id: String) {
        unresolved.removeAll { $0 == id }
        sentAt[id] = nil
        unresolvedByTarget = unresolvedByTarget.filter { $0.value != id }
    }

    private func retryingBusy<T>(_ send: @escaping @MainActor () async throws -> T) async throws -> T {
        for attempt in 1...Self.busyAttempts {
            do {
                return try await send()
            } catch LioJourneyFailure.busy where attempt < Self.busyAttempts {
                try await pause(.seconds(5))
            }
        }
        throw LioJourneyFailure.busy
    }
}
