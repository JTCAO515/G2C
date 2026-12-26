import Foundation
import Observation

// MARK: - Archived Cross-Trip Episode Models (Read-Only, Case #17)

public struct LioV4ArchivedMessage: Equatable, Hashable, Identifiable, Sendable {
    public let id: String
    public let role: String
    public let text: String

    public init(id: String, role: String, text: String) {
        self.id = id
        self.role = role
        // Privacy guard: never echo raw sensitive allergy/medical/divorce prose in archive summaries.
        self.text = LioV4HandleValidator.containsSensitiveProse(text) ? "" : text
    }
}

/// Cross-trip / cross-year collapsed read-only archive item.
/// Viewing an archived episode NEVER resurrects old `R`, old `L`, old companions, old hotels, or old authorizations.
public struct LioV4ArchivedEpisode: Equatable, Hashable, Identifiable, Sendable {
    public let id: String
    public let journeyId: String?
    public let title: String
    public let dateRangeLabel: String
    public let cityLabels: [String]
    public let messages: [LioV4ArchivedMessage]
    public let isReadOnly: Bool

    public init(
        id: String,
        journeyId: String? = nil,
        title: String,
        dateRangeLabel: String,
        cityLabels: [String] = [],
        messages: [LioV4ArchivedMessage] = []
    ) {
        self.id = id
        self.journeyId = journeyId
        self.title = title
        self.dateRangeLabel = dateRangeLabel
        self.cityLabels = cityLabels
        self.messages = messages.filter { !$0.text.isEmpty }
        self.isReadOnly = true
    }
}

// MARK: - Origin-Routed Task Record (Case #06 Late Response Fallback)

public struct LioV4OriginTaskLogEntry: Equatable, Sendable {
    public let turnId: String
    public let episodeId: String
    public let originRevision: Int
    public let event: LioV4TurnWireEvent

    public init(turnId: String, episodeId: String, originRevision: Int, event: LioV4TurnWireEvent) {
        self.turnId = turnId
        self.episodeId = episodeId
        self.originRevision = originRevision
        self.event = event
    }
}

// MARK: - Pure ShowCard Whitelist Payload (Cross-Module Carrier, Spec §1.1.6)

/// Minimal whitelisted carrier held by `LioV4FocusController` for pure ShowCard presentation.
/// Deliberately excludes chat history, Focus Bar state, personal profile, allergy prose, and notifications.
public struct LioV4ShowCardTrigger: Equatable, Hashable, Identifiable, Sendable {
    public let id: String
    public let headlineZH: String
    public let detailLinesZH: [String]
    public let travelerSubtitle: String
    public let footerNoteZH: String?

    public init(
        id: String = UUID().uuidString,
        headlineZH: String,
        detailLinesZH: [String] = [],
        travelerSubtitle: String = "",
        footerNoteZH: String? = nil
    ) {
        self.id = id
        self.headlineZH = headlineZH
        self.detailLinesZH = detailLinesZH
        self.travelerSubtitle = travelerSubtitle
        self.footerNoteZH = footerNoteZH
    }
}

/// Immutable point-in-time state snapshot exported by `LioV4FocusController`.
public struct LioV4FocusState: Equatable, Sendable {
    public let deviceAlias: String
    public let viewId: String
    public let revision: Int
    public let boundAccountScope: String?
    public let currentMemoryEpoch: Int?
    public let activeFrame: LioV4FocusFrame?
    public let isBasisExpanded: Bool
    public let disambiguationPrompt: LioV4DisambiguationPrompt?
    public let archivedEpisodes: [LioV4ArchivedEpisode]
    public let viewingArchive: LioV4ArchivedEpisode?
    public let activeShowCard: LioV4ShowCardTrigger?

    public init(
        deviceAlias: String,
        viewId: String,
        revision: Int,
        boundAccountScope: String?,
        currentMemoryEpoch: Int?,
        activeFrame: LioV4FocusFrame?,
        isBasisExpanded: Bool,
        disambiguationPrompt: LioV4DisambiguationPrompt?,
        archivedEpisodes: [LioV4ArchivedEpisode],
        viewingArchive: LioV4ArchivedEpisode?,
        activeShowCard: LioV4ShowCardTrigger?
    ) {
        self.deviceAlias = deviceAlias
        self.viewId = viewId
        self.revision = revision
        self.boundAccountScope = boundAccountScope
        self.currentMemoryEpoch = currentMemoryEpoch
        self.activeFrame = activeFrame
        self.isBasisExpanded = isBasisExpanded
        self.disambiguationPrompt = disambiguationPrompt
        self.archivedEpisodes = archivedEpisodes
        self.viewingArchive = viewingArchive
        self.activeShowCard = activeShowCard
    }
}

// MARK: - Focus-First E+ Controller (`@MainActor @Observable`, isolated from 120Hz typing!)

/// Central Focus-First E+ controller owning:
/// - Fresh unique `viewId` per view/session instance & on every sign-out/account-switch (never reuses `viewId` + `revision = 0`!).
/// - Strictly monotonic `revision` producing immutable `LioV4FocusFrame` snapshots.
/// - Per-view generation anti-hijacking (both on turn creation & every arriving streaming chunk).
/// - Immutable decision lists `L` and short-lived menu handle `R`.
/// - Folded cross-trip read-only archive episodes (`archivedEpisodes`).
/// - Account-isolated `ActionReconciler`, `deniedRoots`, and active SSE `Task` registry.
///
/// PR-A 120Hz typing rule: This controller NEVER reads or stores interactive composer typing text.
@MainActor @Observable
public final class LioV4FocusController {
    public let deviceAlias: String
    public private(set) var viewId: String
    public private(set) var revision: Int = 0
    public private(set) var boundAccountScope: String?
    public private(set) var currentMemoryEpoch: Int?
    public private(set) var activeFrame: LioV4FocusFrame?
    public private(set) var isBasisExpanded: Bool = false
    public private(set) var disambiguationPrompt: LioV4DisambiguationPrompt?
    public private(set) var archivedEpisodes: [LioV4ArchivedEpisode] = []
    public private(set) var viewingArchive: LioV4ArchivedEpisode?
    public private(set) var activeShowCard: LioV4ShowCardTrigger?
    public private(set) var deniedRoots: Set<String> = []
    public private(set) var decisionLists = LioV4DecisionListStore()
    public private(set) var menuHandles = LioV4MenuHandleStore()
    public private(set) var actionReconciler = LioV4ActionReconciler()
    public private(set) var activeEpisodeEvents: [LioV4TurnWireEvent] = []
    public private(set) var originRoutedLog: [LioV4OriginTaskLogEntry] = []

    /// History of all immutable frames issued under the current `viewId`, keyed by `revision`.
    @ObservationIgnored private var framesByRevision: [Int: LioV4FocusFrame] = [:]
    /// In-flight SSE stream tasks cancelled immediately on account switch, sign-out, or `409 stale_session`.
    @ObservationIgnored private var inFlightStreamTasks: [UUID: Task<Void, Never>] = [:]
    @ObservationIgnored private let viewIdGenerator: @Sendable () -> String

    public init(
        deviceAlias: String = "ios",
        accountScope: String? = nil,
        initialMemoryEpoch: Int? = nil,
        viewIdGenerator: @escaping @Sendable () -> String = LioV4FocusController.defaultViewIdGenerator
    ) {
        self.deviceAlias = LioV4HandleValidator.isValidOpaqueHandle(deviceAlias) ? deviceAlias : "ios"
        self.viewIdGenerator = viewIdGenerator
        self.viewId = Self.mintFreshViewId(using: viewIdGenerator, excluding: nil)
        self.boundAccountScope = (accountScope?.isEmpty == false) ? accountScope : nil
        self.currentMemoryEpoch = initialMemoryEpoch
        self.actionReconciler = LioV4ActionReconciler(accountScope: self.boundAccountScope)
    }

    public nonisolated static func defaultViewIdGenerator() -> String {
        let compact = UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased()
        return "iosv_\(compact.prefix(16))"
    }

    private static func mintFreshViewId(
        using generator: @Sendable () -> String,
        excluding previous: String?
    ) -> String {
        for _ in 0..<8 {
            let candidate = generator()
            if LioV4HandleValidator.isValidOpaqueHandle(candidate), candidate != previous {
                return candidate
            }
        }
        return defaultViewIdGenerator()
    }

    /// Number of currently active in-flight SSE tasks registered with this controller.
    public var activeStreamTaskCount: Int {
        inFlightStreamTasks.count
    }

    public func frame(forRevision rev: Int) -> LioV4FocusFrame? {
        framesByRevision[rev]
    }

    public var stateSnapshot: LioV4FocusState {
        LioV4FocusState(
            deviceAlias: deviceAlias,
            viewId: viewId,
            revision: revision,
            boundAccountScope: boundAccountScope,
            currentMemoryEpoch: currentMemoryEpoch,
            activeFrame: activeFrame,
            isBasisExpanded: isBasisExpanded,
            disambiguationPrompt: disambiguationPrompt,
            archivedEpisodes: archivedEpisodes,
            viewingArchive: viewingArchive,
            activeShowCard: activeShowCard
        )
    }

    // MARK: - Immutable Frame Minting (never mutates an existing `(deviceAlias, viewId, revision)`)

    /// Mints the next immutable `LioV4FocusFrame` with strictly incremented `revision`.
    @discardableResult
    public func transitionFocus(
        episodeId: String,
        journeyId: String? = nil,
        mode: LioV4FocusMode,
        legs: [LioV4FocusLeg] = [],
        focusRefs: LioV4FocusRefs = .empty,
        memoryEpoch: Int?? = nil,
        expiresAt: Date? = nil,
        capsuleKind: LioV4FocusCapsuleKind,
        basis: LioV4FocusBasis = .empty
    ) throws -> LioV4FocusFrame {
        let nextEpoch = memoryEpoch ?? currentMemoryEpoch
        let nextRev = revision + 1
        let frame = try LioV4FocusFrame(
            deviceAlias: deviceAlias,
            viewId: viewId,
            revision: nextRev,
            episodeId: episodeId,
            journeyId: journeyId,
            mode: mode,
            legs: legs,
            focusRefs: focusRefs,
            memoryEpoch: nextEpoch,
            expiresAt: expiresAt,
            capsuleKind: capsuleKind,
            basis: basis
        )
        // Defensive immutability check: never overwrite an existing revision with different content.
        if let existing = framesByRevision[nextRev], existing.wireFingerprint != frame.wireFingerprint {
            throw LioV4ContractError.immutableFrameConflict(revision: nextRev)
        }
        revision = nextRev
        currentMemoryEpoch = nextEpoch
        framesByRevision[nextRev] = frame
        activeFrame = frame
        isBasisExpanded = false
        disambiguationPrompt = nil
        return frame
    }

    // MARK: - High-Level E+ Focus Bar Capsule Actions

    /// `[广州 · 仅预览 ×]` (supports Case #27 `copiedPaceRef` — copies ONLY opaque `pace`, zero source-city bleed).
    @discardableResult
    public func focusPreviewCity(
        episodeId: String,
        cityKey: String,
        cityName: String,
        copiedPaceRef: String? = nil,
        preferenceCategories: [LioV4PreferenceCategory] = []
    ) throws -> LioV4FocusFrame {
        let leg = try LioV4FocusLeg(legNo: 1, cityKey: cityKey, displayName: cityName)
        let refs = try LioV4FocusRefs(
            list: activeFrame?.focusRefs.list,
            pace: copiedPaceRef
        )
        var cats = preferenceCategories
        if copiedPaceRef != nil && !cats.contains(.pace) {
            cats.append(.pace)
        }
        return try transitionFocus(
            episodeId: episodeId,
            journeyId: nil, // Preview never binds a mutating write target to the active journey!
            mode: .preview,
            legs: [leg],
            focusRefs: refs,
            capsuleKind: .previewCity(cityName: cityName),
            basis: LioV4FocusBasis(
                tripDateLabel: nil,
                objectLabel: cityName,
                preferenceCategories: cats,
                copiedPaceOnly: copiedPaceRef != nil
            )
        )
    }

    /// `[这趟 · 12月27日晚 ×]`
    @discardableResult
    public func focusTripSlot(
        episodeId: String,
        journeyId: String,
        cityKey: String,
        cityName: String,
        dateSlotLabel: String,
        mode: LioV4FocusMode = .edit,
        preferenceCategories: [LioV4PreferenceCategory] = []
    ) throws -> LioV4FocusFrame {
        let leg = try LioV4FocusLeg(legNo: 1, cityKey: cityKey, displayName: cityName)
        let refs = try LioV4FocusRefs(
            subject: activeFrame?.focusRefs.subject,
            list: activeFrame?.focusRefs.list
        )
        return try transitionFocus(
            episodeId: episodeId,
            journeyId: journeyId,
            mode: mode,
            legs: [leg],
            focusRefs: refs,
            capsuleKind: .tripSlot(dateSlotLabel: dateSlotLabel),
            basis: LioV4FocusBasis(
                tripDateLabel: dateSlotLabel,
                objectLabel: cityName,
                preferenceCategories: preferenceCategories
            )
        )
    }

    /// `[比较：北京 vs 广州 ×]`
    @discardableResult
    public func focusCompareCities(
        episodeId: String,
        leftCityKey: String,
        leftCityName: String,
        rightCityKey: String,
        rightCityName: String
    ) throws -> LioV4FocusFrame {
        let leg1 = try LioV4FocusLeg(legNo: 1, cityKey: leftCityKey, displayName: leftCityName)
        let leg2 = try LioV4FocusLeg(legNo: 2, cityKey: rightCityKey, displayName: rightCityName)
        return try transitionFocus(
            episodeId: episodeId,
            journeyId: nil,
            mode: .compare,
            legs: [leg1, leg2],
            focusRefs: .empty,
            capsuleKind: .compareCities(leftCity: leftCityName, rightCity: rightCityName),
            basis: LioV4FocusBasis(
                tripDateLabel: nil,
                objectLabel: "\(leftCityName) / \(rightCityName)",
                preferenceCategories: []
            )
        )
    }

    /// `[刚看过 A 店 · 2 道菜 ×]`: attaches a rendered menu handle `R` onto a NEW immutable frame
    /// while preserving any rendered decision list `L` independently.
    @discardableResult
    public func attachRenderedMenuHandle(
        _ handle: LioV4MenuHandle,
        episodeId: String? = nil,
        journeyId: String? = nil
    ) throws -> LioV4FocusFrame? {
        guard let registered = menuHandles.registerRenderedHandle(handle) else { return nil }
        let targetEpisode = episodeId ?? activeFrame?.episodeId ?? "ep_\(registered.handleId)"
        let leg = try LioV4FocusLeg(legNo: 1, cityKey: registered.cityKey, displayName: registered.venueName)
        let existingList = activeFrame?.focusRefs.list ?? decisionLists.latestListId
        let refs = try LioV4FocusRefs(
            subject: registered.handleId,
            list: existingList
        )
        var categories: [LioV4PreferenceCategory] = []
        if registered.requiresAllergenStaffCheck {
            categories.append(.allergenCheckNeeded)
        }
        return try transitionFocus(
            episodeId: targetEpisode,
            journeyId: journeyId ?? activeFrame?.journeyId,
            mode: .inspect,
            legs: [leg],
            focusRefs: refs,
            expiresAt: registered.expiresAt,
            capsuleKind: .viewedMenu(venueName: registered.venueName, dishCount: registered.dishes.count),
            basis: LioV4FocusBasis(
                tripDateLabel: nil,
                objectLabel: registered.branchLabel ?? registered.venueName,
                preferenceCategories: categories
            )
        )
    }

    /// One-tap `×` detach on Focus Bar:
    /// Immediately clears active focus capsule & menu attachment, advances `revision`,
    /// NEVER auto-saves any draft, and NEVER deletes the underlying formal Journey!
    public func detachFocus() {
        _ = menuHandles.detachByUser()
        revision += 1
        activeFrame = nil
        isBasisExpanded = false
        disambiguationPrompt = nil
    }

    /// Reconciles expired/invalidated menu handle `R`: if the active frame referenced it in `focusRefs.subject`,
    /// mints a fresh immutable frame at `revision + 1` with `subject = nil` (never mutates the old revision!).
    @discardableResult
    public func sweepExpiredMenuHandle(now: Date = Date()) -> Bool {
        guard let scope = boundAccountScope else { return false }
        let activeR = menuHandles.activeHandle(
            now: now,
            accountScope: scope,
            journeyId: activeFrame?.journeyId,
            deniedRoots: deniedRoots
        )
        guard activeR == nil,
              let current = activeFrame,
              current.focusRefs.subject != nil else {
            return false
        }
        if let strippedRefs = try? current.focusRefs.updating(subject: .some(nil)) {
            if let fallbackLeg = current.legs.first {
                _ = try? transitionFocus(
                    episodeId: current.episodeId,
                    journeyId: current.journeyId,
                    mode: current.mode == .inspect ? .preview : current.mode,
                    legs: current.legs,
                    focusRefs: strippedRefs,
                    expiresAt: nil,
                    capsuleKind: .previewCity(cityName: fallbackLeg.displayName ?? fallbackLeg.cityKey),
                    basis: LioV4FocusBasis(
                        tripDateLabel: current.basis.tripDateLabel,
                        objectLabel: fallbackLeg.displayName ?? fallbackLeg.cityKey,
                        preferenceCategories: current.basis.preferenceCategories,
                        copiedPaceOnly: current.basis.copiedPaceOnly
                    )
                )
            } else {
                detachFocus()
            }
        } else {
            detachFocus()
        }
        return true
    }

    /// Toggles on-demand "Basis" disclosure tray in Focus Bar.
    public func toggleBasisExpanded() {
        guard activeFrame != nil else {
            isBasisExpanded = false
            return
        }
        isBasisExpanded.toggle()
    }

    // MARK: - Per-View Generation Anti-Hijacking (Case #06)

    /// Dynamically checks EVERY arriving streaming event/chunk against live `(viewId, revision)`.
    /// Late responses from an earlier revision NEVER overwrite the newer active focus!
    @discardableResult
    public func receiveStreamEvent(
        turnId: String,
        originEpisodeId: String,
        originViewId: String,
        originRevision: Int,
        event: LioV4TurnWireEvent,
        isRevocationOverwrite: Bool = false
    ) -> LioV4ChunkRoute {
        guard originViewId == viewId else {
            return .droppedStaleView
        }
        if originRevision < revision {
            // Route strictly to origin task record; active focus B stays 100% untouched!
            originRoutedLog.append(
                LioV4OriginTaskLogEntry(
                    turnId: turnId,
                    episodeId: originEpisodeId,
                    originRevision: originRevision,
                    event: event
                )
            )
            return .routedToOriginTask(originEpisodeId: originEpisodeId)
        }
        if isRevocationOverwrite,
           let idx = activeEpisodeEvents.firstIndex(where: { $0.turnId == event.turnId && $0.seq == event.seq }) {
            activeEpisodeEvents[idx] = event
        } else {
            activeEpisodeEvents.append(event)
        }
        return .appliedToActiveFocus
    }

    // MARK: - Decision List `L` & Action Reconciler Facades (Account-Scoped)

    @discardableResult
    public func publishDecisionList(
        listId: String,
        journeyId: String? = nil,
        items: [LioV4DecisionSlotInput],
        renderedToUser: Bool = true,
        now: Date = Date(),
        ttl: TimeInterval = LioV4DecisionListStore.defaultTTL
    ) -> LioV4DecisionListSnapshot? {
        guard let scope = boundAccountScope else { return nil }
        return decisionLists.publishRenderedList(
            listId: listId,
            ownerAccountScope: scope,
            journeyId: journeyId ?? activeFrame?.journeyId,
            items: items,
            renderedToUser: renderedToUser,
            now: now,
            ttl: ttl
        )
    }

    @discardableResult
    public func eraseDecisionSlot(
        listId: String,
        ordinal: Int,
        reason: LioV4SlotInvalidationReason = .erased
    ) -> Bool {
        decisionLists.eraseSlot(listId: listId, ordinal: ordinal, reason: reason)
    }

    public func beginActionSubmission(actionId: String, payloadDigest: String) -> LioV4ActionSubmitDecision {
        guard let scope = boundAccountScope else { return .rejectedAccountMismatch }
        return actionReconciler.beginSubmission(
            actionId: actionId,
            payloadDigest: payloadDigest,
            accountScope: scope
        )
    }

    public func markActionUnknown(actionId: String) {
        actionReconciler.markUnknownDroppedResponse(actionId: actionId)
    }

    public func recordActionConflict409(actionId: String, payloadDigest: String? = nil) {
        actionReconciler.recordServerConflict409(actionId: actionId, payloadDigest: payloadDigest)
    }

    public func recordActionCommittedReceipt(
        actionId: String,
        journeyVersion: Int?,
        basisId: String?,
        displayRedacted: Bool = false
    ) {
        actionReconciler.recordCommittedReceipt(
            actionId: actionId,
            journeyVersion: journeyVersion,
            basisId: basisId,
            displayRedacted: displayRedacted
        )
    }

    public func recordActionNotSavedStale(actionId: String, latestJourneyVersion: Int?) {
        actionReconciler.recordNotSavedStale(actionId: actionId, latestJourneyVersion: latestJourneyVersion)
    }

    // MARK: - Disambiguation Prompt & Selection

    public func presentDisambiguation(_ prompt: LioV4DisambiguationPrompt) {
        disambiguationPrompt = prompt
    }

    public func dismissDisambiguation() {
        disambiguationPrompt = nil
    }

    public func selectDisambiguationOption(_ option: LioV4DisambiguationOption) {
        disambiguationPrompt = nil
        if let venueId = option.venueId {
            let invalidatedHandle = menuHandles.invalidateOnManualVenueSwitch(selectedVenueId: venueId)
            if invalidatedHandle != nil, let current = activeFrame {
                let updatedRefs = (try? current.focusRefs.updating(subject: .some(nil), selection: .some(venueId))) ?? .empty
                _ = try? transitionFocus(
                    episodeId: current.episodeId,
                    journeyId: current.journeyId,
                    mode: current.mode,
                    legs: current.legs,
                    focusRefs: updatedRefs,
                    capsuleKind: .custom(label: option.label),
                    basis: LioV4FocusBasis(objectLabel: option.label)
                )
            }
        }
    }

    // MARK: - Privacy Revocation & Fence Propagation (Cases #07/#09/#28)

    public func applyPrivacyRevocation(deniedRootIDs: Set<String>, newMemoryEpoch: Int) {
        deniedRoots.formUnion(deniedRootIDs)
        currentMemoryEpoch = newMemoryEpoch
        decisionLists.applyDeniedRoots(deniedRoots)
        let invalidatedR = menuHandles.invalidateOnRevocation(deniedRoots: deniedRoots)
        if let current = activeFrame {
            let nextSubject: String? = (invalidatedR != nil && current.focusRefs.subject == invalidatedR)
                ? nil
                : current.focusRefs.subject
            let nextRefs = (try? current.focusRefs.updating(subject: .some(nextSubject))) ?? .empty
            let nextCapsule: LioV4FocusCapsuleKind
            if invalidatedR != nil && current.focusRefs.subject == invalidatedR {
                let city = current.legs.first?.displayName ?? current.legs.first?.cityKey ?? ""
                nextCapsule = .previewCity(cityName: city)
            } else {
                nextCapsule = current.capsuleKind
            }
            _ = try? transitionFocus(
                episodeId: current.episodeId,
                journeyId: current.journeyId,
                mode: current.mode,
                legs: current.legs,
                focusRefs: nextRefs,
                memoryEpoch: .some(newMemoryEpoch),
                expiresAt: current.expiresAt,
                capsuleKind: nextCapsule,
                basis: current.basis
            )
        }
    }

    // MARK: - Cross-Trip Read-Only Archive Folding (Case #17)

    /// Archives a finished/past trip episode into the top read-only capsule and invalidates its ephemeral handles.
    public func archiveCompletedEpisode(_ episode: LioV4ArchivedEpisode) {
        if !archivedEpisodes.contains(where: { $0.id == episode.id }) {
            archivedEpisodes.insert(episode, at: 0)
        }
        _ = menuHandles.invalidateOnTripChange()
        decisionLists.invalidateForJourneyChange(activeJourneyId: activeFrame?.journeyId)
    }

    /// Opens an archived episode strictly in read-only mode (never mutates `activeFrame`, `R`, `L`, or auth!).
    public func openArchivedEpisode(id: String) {
        guard let found = archivedEpisodes.first(where: { $0.id == id }) else { return }
        viewingArchive = found
    }

    public func closeArchivedEpisode() {
        viewingArchive = nil
    }

    // MARK: - Pure ShowCard Presentation

    public func presentPureShowCard(_ card: LioV4ShowCardTrigger) {
        activeShowCard = card
    }

    public func dismissPureShowCard() {
        activeShowCard = nil
    }

    // MARK: - In-Flight SSE Task Tracking & Full Isolation Reset (Account Switch / Sign-Out / 409 stale_session)

    @discardableResult
    public func trackStreamTask(_ task: Task<Void, Never>) -> UUID {
        let token = UUID()
        inFlightStreamTasks[token] = task
        return token
    }

    public func untrackStreamTask(_ token: UUID) {
        inFlightStreamTasks.removeValue(forKey: token)
    }

    public func cancelAllInFlightStreams() {
        for task in inFlightStreamTasks.values {
            task.cancel()
        }
        inFlightStreamTasks.removeAll()
    }

    /// Synchronizes controller ownership with active account scope.
    /// Same account foreground reconnect preserves `UNKNOWN` action reconciliation;
    /// different account or sign-out (`nil`) triggers a full fail-closed wipe and mints a NEW unique `viewId`!
    public func syncAccount(to nextAccountScope: String?) {
        let normalized = nextAccountScope?.trimmingCharacters(in: .whitespacesAndNewlines)
        let effective = (normalized?.isEmpty == false) ? normalized : nil
        if effective == boundAccountScope {
            if effective != nil {
                actionReconciler.handleForegroundReconnect(accountScope: effective)
            }
            return
        }
        performFullSecurityReset(newAccountScope: effective)
    }

    public func signOut() {
        performFullSecurityReset(newAccountScope: nil)
    }

    public func handleStaleSession() {
        performFullSecurityReset(newAccountScope: nil)
    }

    /// Full cross-account / stale-session isolation reset:
    /// 1. Cancels all in-flight SSE tasks.
    /// 2. Mints a BRAND NEW unique `viewId` (never reuses old `viewId` with `revision = 0` -> zero 409 conflict!).
    /// 3. Wipes Focus Bar, `L`, `R`, archived episodes, archive sheet, ShowCard, `deniedRoots`, and `ActionReconciler`.
    private func performFullSecurityReset(newAccountScope: String?) {
        cancelAllInFlightStreams()
        let previousViewId = viewId
        viewId = Self.mintFreshViewId(using: viewIdGenerator, excluding: previousViewId)
        revision = 0
        boundAccountScope = newAccountScope
        currentMemoryEpoch = nil
        activeFrame = nil
        isBasisExpanded = false
        disambiguationPrompt = nil
        archivedEpisodes.removeAll()
        viewingArchive = nil
        activeShowCard = nil
        deniedRoots.removeAll()
        decisionLists.resetAll()
        menuHandles.resetAll()
        actionReconciler.resetForAccountChange(newAccountScope: newAccountScope)
        activeEpisodeEvents.removeAll()
        originRoutedLog.removeAll()
        framesByRevision.removeAll()
    }
}
