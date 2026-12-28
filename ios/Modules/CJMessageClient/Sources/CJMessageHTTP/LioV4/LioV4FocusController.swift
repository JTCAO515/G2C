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

    private struct EpisodeBinding: Equatable {
        let kind: LioV4EpisodeKind
        let journeyId: String?
        let accountScope: String?
    }

    /// History of all immutable frames issued under the current `viewId`, keyed by `revision`.
    @ObservationIgnored private var framesByRevision: [Int: LioV4FocusFrame] = [:]
    /// Immutable `(kind, journeyId, accountScope)` binding per `episodeId` (aligned 1:1 with PG `cj_dialogue_episode`).
    @ObservationIgnored private var episodeBindings: [String: EpisodeBinding] = [:]
    /// Monotonic counter for minting distinct `episodeId`s on kind/journey/account transitions.
    @ObservationIgnored private var episodeCounter: Int = 0
    /// Preference categories that were introduced solely by the currently attached menu handle `R`,
    /// stripped immediately if `R` is revoked or expires (P0-2).
    @ObservationIgnored private var menuDerivedCategories: Set<LioV4PreferenceCategory> = []
    /// In-flight SSE stream tasks cancelled immediately on account switch, sign-out, or `409 stale_session`.
    @ObservationIgnored private var inFlightStreamTasks: [UUID: Task<Void, Never>] = [:]
    @ObservationIgnored private let viewIdGenerator: @Sendable () -> String

    public init(
        deviceAlias: String = "ios",
        accountScope: String? = nil,
        initialMemoryEpoch: Int? = nil,
        viewIdGenerator: @escaping @Sendable () -> String = LioV4FocusController.defaultViewIdGenerator
    ) {
        self.deviceAlias = LioV4HandleValidator.isValidOpaqueToken(deviceAlias, maxLength: 64) ? deviceAlias : "ios"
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
            if LioV4HandleValidator.isValidOpaqueToken(candidate, maxLength: 64), candidate != previous {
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

    // MARK: - Episode Binding & Immutable Frame Minting (never mutates `(deviceAlias, viewId, revision)` or `(episodeId, kind, journeyId)`)

    private func mintFreshEpisodeId(for kind: LioV4EpisodeKind, hint: String? = nil) -> String {
        episodeCounter += 1
        let prefix = "ep_\(kind.rawValue)"
        let cleanHint: String? = {
            guard let hint else { return nil }
            let filtered = hint.unicodeScalars.filter { scalar in
                (scalar.value >= 48 && scalar.value <= 57) // 0-9
                    || (scalar.value >= 65 && scalar.value <= 90) // A-Z
                    || (scalar.value >= 97 && scalar.value <= 122) // a-z
                    || scalar.value == 95 // _
                    || scalar.value == 45 // -
            }
            let text = String(String.UnicodeScalarView(filtered).prefix(24))
            return text.isEmpty ? nil : text
        }()
        for _ in 0..<8 {
            let suffix = UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased().prefix(8)
            let candidate = cleanHint.map { "\(prefix)_\($0)_\(episodeCounter)_\(suffix)" }
                ?? "\(prefix)_\(episodeCounter)_\(suffix)"
            if episodeBindings[candidate] == nil && LioV4HandleValidator.isValidOpaqueToken128(candidate) {
                return candidate
            }
        }
        let fallback = UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased().prefix(12)
        return "\(prefix)_\(episodeCounter)_\(fallback)"
    }

    /// Resolves an `episodeId` guaranteed compatible with `(mode.episodeKind, journeyId, boundAccountScope)` (P09).
    /// Whenever `kind`, `journeyId`, or `accountScope` changes, allocates a brand-new `episodeId` instead of
    /// reusing an incompatible episode (e.g. attaching `.inspect` (`object`) onto an `.explore` episode).
    private func resolveEpisodeId(
        preferred candidate: String?,
        mode: LioV4FocusMode,
        journeyId: String?,
        hint: String? = nil
    ) -> String {
        let desired = EpisodeBinding(kind: mode.episodeKind, journeyId: journeyId, accountScope: boundAccountScope)
        if let candidate, LioV4HandleValidator.isValidOpaqueToken128(candidate) {
            if let existing = episodeBindings[candidate] {
                return existing == desired ? candidate : mintFreshEpisodeId(for: mode.episodeKind, hint: hint)
            }
            return candidate
        }
        if let active = activeFrame {
            let activeBinding = episodeBindings[active.episodeId]
                ?? EpisodeBinding(kind: active.mode.episodeKind, journeyId: active.journeyId, accountScope: boundAccountScope)
            if activeBinding == desired {
                return active.episodeId
            }
        }
        return mintFreshEpisodeId(for: mode.episodeKind, hint: hint)
    }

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
        let desiredBinding = EpisodeBinding(
            kind: mode.episodeKind,
            journeyId: journeyId,
            accountScope: boundAccountScope
        )
        if let existingBinding = episodeBindings[episodeId] {
            if existingBinding.kind != desiredBinding.kind {
                throw LioV4ContractError.episodeBindingConflict(
                    episodeId: episodeId,
                    existingKind: existingBinding.kind,
                    requestedKind: desiredBinding.kind
                )
            }
            if existingBinding.journeyId != desiredBinding.journeyId
                || existingBinding.accountScope != desiredBinding.accountScope {
                throw LioV4ContractError.episodeJourneyConflict(episodeId: episodeId)
            }
        }

        let requestedEpoch = memoryEpoch ?? currentMemoryEpoch
        // Strict monotonic memory_epoch guard: never regress an initialized epoch.
        let nextEpoch: Int? = {
            switch (currentMemoryEpoch, requestedEpoch) {
            case let (.some(cur), .some(req)):
                return max(cur, req)
            case let (.some(cur), .none):
                return cur
            case let (.none, .some(req)):
                return req
            case (.none, .none):
                return nil
            }
        }()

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
        episodeBindings[episodeId] = desiredBinding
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
        let targetEpisode = resolveEpisodeId(
            preferred: episodeId,
            mode: .preview,
            journeyId: nil,
            hint: cityKey
        )
        return try transitionFocus(
            episodeId: targetEpisode,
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
    /// P1-1: Invalidates prior trip's `R` and `L` when switching `journeyId`, never copying `J1`'s handles into `J2`.
    @discardableResult
    public func focusTripSlot(
        episodeId: String,
        journeyId: String,
        cityKey: String,
        cityName: String,
        dateSlotLabel: String,
        mode: LioV4FocusMode = .edit,
        preferenceCategories: [LioV4PreferenceCategory] = [],
        now: Date = Date()
    ) throws -> LioV4FocusFrame {
        let switchedJourney = (activeFrame?.journeyId != nil && activeFrame?.journeyId != journeyId)
        if switchedJourney {
            _ = menuHandles.invalidateOnTripChange()
            menuDerivedCategories.removeAll()
        }
        decisionLists.invalidateForJourneyChange(activeJourneyId: journeyId)

        let inheritedSubject: String? = {
            guard !switchedJourney,
                  let scope = boundAccountScope,
                  let activeSubject = activeFrame?.focusRefs.subject,
                  let handle = menuHandles.peekHandle(
                    now: now,
                    accountScope: scope,
                    journeyId: journeyId,
                    deniedRoots: deniedRoots
                  ),
                  handle.handleId == activeSubject else {
                return nil
            }
            return activeSubject
        }()

        let inheritedList: String? = {
            guard !switchedJourney,
                  let listId = activeFrame?.focusRefs.list,
                  let snap = decisionLists.snapshot(listId: listId),
                  snap.journeyId == nil || snap.journeyId == journeyId else {
                return nil
            }
            return listId
        }()

        let leg = try LioV4FocusLeg(legNo: 1, cityKey: cityKey, displayName: cityName)
        let refs = try LioV4FocusRefs(
            subject: inheritedSubject,
            list: inheritedList
        )
        let targetEpisode = resolveEpisodeId(
            preferred: episodeId,
            mode: mode,
            journeyId: journeyId,
            hint: cityKey
        )
        return try transitionFocus(
            episodeId: targetEpisode,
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
        let targetEpisode = resolveEpisodeId(
            preferred: episodeId,
            mode: .compare,
            journeyId: nil,
            hint: "\(leftCityKey)_\(rightCityKey)"
        )
        return try transitionFocus(
            episodeId: targetEpisode,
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
    /// P09: Allocates a brand-new `object`-kind `episodeId` whenever transitioning from a different
    /// episode kind (e.g. `.preview`/`.compare`/`.edit`), `journeyId`, or account scope!
    /// P0-2: `LioV4FocusLeg.displayName` stores ONLY a city display name (NEVER `registered.venueName`)
    /// so privacy revocation or TTL expiry can never leak a revoked venue name back into the capsule or basis!
    @discardableResult
    public func attachRenderedMenuHandle(
        _ handle: LioV4MenuHandle,
        episodeId: String? = nil,
        journeyId: String? = nil,
        cityDisplayName: String? = nil,
        now: Date? = nil
    ) throws -> LioV4FocusFrame? {
        let effectiveNow = now ?? handle.createdAt
        // WS0-P0-4: fail closed on cross-account, revoked, incomplete, or expired late handles.
        if let boundScope = boundAccountScope, handle.ownerAccountScope != boundScope {
            return nil
        }
        guard handle.provenanceComplete,
              handle.rootIDs.isDisjoint(with: deniedRoots),
              effectiveNow < handle.expiresAt else {
            return nil
        }
        let targetJourneyId = journeyId ?? handle.journeyId ?? activeFrame?.journeyId
        if let boundJourney = handle.journeyId, let targetJourneyId, boundJourney != targetJourneyId {
            return nil
        }
        guard let registered = menuHandles.registerRenderedHandle(handle) else { return nil }
        guard menuHandles.activeHandle(
            now: effectiveNow,
            accountScope: boundAccountScope ?? registered.ownerAccountScope,
            journeyId: targetJourneyId,
            deniedRoots: deniedRoots
        ) != nil else {
            return nil
        }
        let targetEpisode = resolveEpisodeId(
            preferred: episodeId,
            mode: .inspect,
            journeyId: targetJourneyId,
            hint: registered.handleId
        )
        let existingCityName = activeFrame?.legs.first(where: { $0.cityKey == registered.cityKey })?.displayName
        let candidateCityName = cityDisplayName ?? registered.cityDisplayName ?? existingCityName
        let safeCityName: String? = {
            guard let trimmed = candidateCityName?.trimmingCharacters(in: .whitespacesAndNewlines),
                  !trimmed.isEmpty,
                  trimmed != registered.venueName,
                  trimmed != registered.branchLabel else {
                return nil
            }
            return trimmed
        }()
        let leg = try LioV4FocusLeg(legNo: 1, cityKey: registered.cityKey, displayName: safeCityName)
        let validatedLatestListId: String? = {
            guard let candidateId = decisionLists.latestListId,
                  let list = decisionLists.snapshot(listId: candidateId) else {
                return nil
            }
            if let boundScope = boundAccountScope, list.ownerAccountScope != boundScope { return nil }
            if let listJourney = list.journeyId, let targetJourneyId, listJourney != targetJourneyId { return nil }
            guard effectiveNow < list.expiresAt else { return nil }
            let hasLiveSlot = list.slots.contains { slot in
                !slot.tombstoned
                    && slot.provenanceComplete
                    && slot.itemRootIDs.isDisjoint(with: deniedRoots)
                    && slot.rankRootIDs.isDisjoint(with: deniedRoots)
            }
            guard hasLiveSlot else { return nil }
            return candidateId
        }()
        let existingList = activeFrame?.focusRefs.list ?? validatedLatestListId
        let refs = try LioV4FocusRefs(
            subject: registered.handleId,
            list: existingList
        )
        var categories: [LioV4PreferenceCategory] = []
        menuDerivedCategories.removeAll()
        if registered.requiresAllergenStaffCheck {
            categories.append(.allergenCheckNeeded)
            menuDerivedCategories.insert(.allergenCheckNeeded)
        }
        return try transitionFocus(
            episodeId: targetEpisode,
            journeyId: targetJourneyId,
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

    /// Builds a wire-safe `LioV4TurnCreateRequest` guaranteed never to reuse an existing `(deviceAlias, viewId, revision)`
    /// with mutated `episode_id`, `mode`, `legs`, `focus_refs`, or `memory_epoch` (`409 FOCUS_REVISION_CONFLICT` immunity, P1-1).
    public func buildTurnCreatePayload(
        requestId: String,
        locale: String,
        inputRef: String,
        actionId: String? = nil,
        expectedJourneyVersion: Int? = nil,
        clientSentMonoMs: Double? = nil,
        defaultEpisodeId: String? = nil,
        defaultMode: LioV4FocusMode = .preview,
        now: Date = Date()
    ) throws -> LioV4TurnCreateRequest {
        // 1. Automatically sweep expired/invalidated `R` first (bumps immutable revision if needed).
        _ = sweepExpiredMenuHandle(now: now)

        // 2. Ensure an up-to-date immutable activeFrame exists and matches live `currentMemoryEpoch` & validity.
        let resolvedFrame: LioV4FocusFrame
        if let current = activeFrame {
            let needsEpochBump = !LioV4Epoch.equal(current.memoryEpoch, currentMemoryEpoch)
            let frameExpired = current.isExpired(at: now)
            let staleSubject: Bool = {
                guard let subject = current.focusRefs.subject else { return false }
                guard let scope = boundAccountScope,
                      let liveR = menuHandles.peekHandle(
                        now: now,
                        accountScope: scope,
                        journeyId: current.journeyId,
                        deniedRoots: deniedRoots
                      ) else {
                    return true
                }
                return liveR.handleId != subject
            }()

            if needsEpochBump || frameExpired || staleSubject {
                let nextSubject: String? = staleSubject ? nil : current.focusRefs.subject
                let nextRefs = try current.focusRefs.updating(subject: .some(nextSubject))
                let nextMode: LioV4FocusMode = (staleSubject && current.mode == .inspect) ? .preview : current.mode
                let nextEpisodeId = resolveEpisodeId(
                    preferred: current.episodeId,
                    mode: nextMode,
                    journeyId: current.journeyId,
                    hint: current.legs.first?.cityKey
                )
                let nextCapsule: LioV4FocusCapsuleKind
                let nextBasis: LioV4FocusBasis
                if staleSubject {
                    let safeCity = current.legs.first?.displayName
                    nextCapsule = safeCity.map { .previewCity(cityName: $0) }
                        ?? .previewCity(cityName: current.legs.first?.cityKey ?? "")
                    let cleanCats = current.basis.preferenceCategories.filter { !menuDerivedCategories.contains($0) }
                    menuDerivedCategories.removeAll()
                    nextBasis = LioV4FocusBasis(
                        tripDateLabel: current.basis.tripDateLabel,
                        objectLabel: safeCity,
                        preferenceCategories: cleanCats,
                        copiedPaceOnly: current.basis.copiedPaceOnly
                    )
                } else {
                    nextCapsule = current.capsuleKind
                    nextBasis = current.basis
                }
                resolvedFrame = try transitionFocus(
                    episodeId: nextEpisodeId,
                    journeyId: current.journeyId,
                    mode: nextMode,
                    legs: current.legs,
                    focusRefs: nextRefs,
                    memoryEpoch: .some(currentMemoryEpoch),
                    expiresAt: (frameExpired || staleSubject) ? nil : current.expiresAt,
                    capsuleKind: nextCapsule,
                    basis: nextBasis
                )
            } else {
                resolvedFrame = current
            }
        } else {
            let epId = resolveEpisodeId(
                preferred: defaultEpisodeId ?? "ep_\(requestId)",
                mode: defaultMode,
                journeyId: nil,
                hint: requestId
            )
            resolvedFrame = try transitionFocus(
                episodeId: epId,
                journeyId: nil,
                mode: defaultMode,
                legs: [],
                focusRefs: .empty,
                memoryEpoch: .some(currentMemoryEpoch),
                expiresAt: nil,
                capsuleKind: .custom(label: ""),
                basis: .empty
            )
        }

        return try LioV4TurnCreateRequest(
            requestId: requestId,
            frame: resolvedFrame,
            locale: locale,
            inputRef: inputRef,
            actionId: actionId,
            expectedJourneyVersion: expectedJourneyVersion,
            clientSentMonoMs: clientSentMonoMs
        )
    }

    /// One-tap `×` detach on Focus Bar:
    /// Immediately clears active focus capsule & menu attachment, advances `revision`,
    /// NEVER auto-saves any draft, and NEVER deletes the underlying formal Journey!
    public func detachFocus() {
        _ = menuHandles.detachByUser()
        menuDerivedCategories.removeAll()
        revision += 1
        activeFrame = nil
        isBasisExpanded = false
        disambiguationPrompt = nil
    }

    /// Reconciles expired/invalidated menu handle `R`: if the active frame referenced it in `focusRefs.subject`,
    /// mints a fresh immutable frame at `revision + 1` with `subject = nil`, `.preview` mode, `expiresAt = nil`,
    /// and zero residual venue/branch name or menu-derived categories in `capsuleKind`/`basis` (P0-2).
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
        return transitionAfterMenuDetached(from: current, memoryEpoch: currentMemoryEpoch)
    }

    @discardableResult
    private func transitionAfterMenuDetached(
        from current: LioV4FocusFrame,
        memoryEpoch: Int?
    ) -> Bool {
        transitionAfterFocusTargetCleared(
            from: current,
            clearSubject: true,
            clearSelection: false,
            memoryEpoch: memoryEpoch
        )
    }

    @discardableResult
    private func transitionAfterFocusTargetCleared(
        from current: LioV4FocusFrame,
        clearSubject: Bool,
        clearSelection: Bool,
        memoryEpoch: Int?
    ) -> Bool {
        let strippedCategories: [LioV4PreferenceCategory]
        if clearSubject {
            strippedCategories = current.basis.preferenceCategories.filter { !menuDerivedCategories.contains($0) }
            menuDerivedCategories.removeAll()
        } else {
            strippedCategories = current.basis.preferenceCategories
        }

        let updatedRefs = try? current.focusRefs.updating(
            subject: clearSubject ? .some(nil) : nil,
            selection: clearSelection ? .some(nil) : nil
        )
        let nextMode: LioV4FocusMode = (clearSubject && current.mode == .inspect) ? .preview : current.mode
        let nextExpiresAt: Date? = clearSubject ? nil : current.expiresAt

        if let updatedRefs, let fallbackLeg = current.legs.first {
            let safeCity = fallbackLeg.displayName
            let keepExistingSubjectCapsule = !clearSubject && updatedRefs.subject != nil
            let nextCapsule: LioV4FocusCapsuleKind = keepExistingSubjectCapsule
                ? current.capsuleKind
                : .previewCity(cityName: safeCity ?? fallbackLeg.cityKey)
            let nextObjectLabel: String? = keepExistingSubjectCapsule
                ? current.basis.objectLabel
                : safeCity
            let nextEpisodeId = resolveEpisodeId(
                preferred: current.episodeId,
                mode: nextMode,
                journeyId: current.journeyId,
                hint: fallbackLeg.cityKey
            )
            _ = try? transitionFocus(
                episodeId: nextEpisodeId,
                journeyId: current.journeyId,
                mode: nextMode,
                legs: current.legs,
                focusRefs: updatedRefs,
                memoryEpoch: .some(memoryEpoch),
                expiresAt: nextExpiresAt,
                capsuleKind: nextCapsule,
                basis: LioV4FocusBasis(
                    tripDateLabel: current.basis.tripDateLabel,
                    objectLabel: nextObjectLabel,
                    preferenceCategories: strippedCategories,
                    copiedPaceOnly: current.basis.copiedPaceOnly
                )
            )
        } else {
            revision += 1
            if let memoryEpoch {
                currentMemoryEpoch = currentMemoryEpoch.map { max($0, memoryEpoch) } ?? memoryEpoch
            }
            activeFrame = nil
            isBasisExpanded = false
            disambiguationPrompt = nil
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

    // MARK: - Per-View Generation Anti-Hijacking (Case #06 / P0-3)

    /// Dynamically checks EVERY arriving streaming event/chunk against live `(deviceAlias, viewId, revision)`.
    /// - Rejects mismatched `deviceAlias`, mismatched `viewId`, negative revisions, or forged future `originRevision > revision`.
    /// - Late responses (`originRevision < revision`) NEVER hijack the newer active focus.
    /// - Revocation overwrites (`isRevocationOverwrite || event.tombstone || event.redacted`) for the same `(deviceAlias, viewId)`
    ///   ALWAYS overwrite matching `(turnId, seq)` in-place across BOTH `activeEpisodeEvents` AND `originRoutedLog`,
    ///   even after focus switched or detached, guaranteeing zero residual revoked prose!
    @discardableResult
    public func receiveStreamEvent(
        turnId: String,
        originEpisodeId: String,
        originDeviceAlias: String? = nil,
        originViewId: String,
        originRevision: Int,
        event: LioV4TurnWireEvent,
        isRevocationOverwrite: Bool = false
    ) -> LioV4ChunkRoute {
        if let originDeviceAlias, originDeviceAlias != deviceAlias {
            return .droppedStaleView
        }
        guard originViewId == viewId else {
            return .droppedStaleView
        }
        guard originRevision >= 0 && originRevision <= revision else {
            return .droppedStaleView
        }

        let incomingRank = event.tombstone ? 2 : (event.redacted ? 1 : 0)
        // Strict one-way restriction lattice: NEVER overwrite an already tombstoned/redacted slot with less-restricted plaintext!
        for existing in activeEpisodeEvents
            where existing.turnId == event.turnId && existing.seq == event.seq {
            let existingRank = existing.tombstone ? 2 : (existing.redacted ? 1 : 0)
            if incomingRank < existingRank {
                return originRevision < revision
                    ? .routedToOriginTask(originEpisodeId: originEpisodeId)
                    : .appliedToActiveFocus
            }
        }
        for existing in originRoutedLog
            where existing.event.turnId == event.turnId && existing.event.seq == event.seq {
            let existingRank = existing.event.tombstone ? 2 : (existing.event.redacted ? 1 : 0)
            if incomingRank < existingRank {
                return .routedToOriginTask(originEpisodeId: originEpisodeId)
            }
        }

        let mustOverwriteInPlace = isRevocationOverwrite || event.tombstone || event.redacted
        if mustOverwriteInPlace {
            var replacedExisting = false
            for idx in activeEpisodeEvents.indices
                where activeEpisodeEvents[idx].turnId == event.turnId && activeEpisodeEvents[idx].seq == event.seq {
                let existingRank = activeEpisodeEvents[idx].tombstone ? 2 : (activeEpisodeEvents[idx].redacted ? 1 : 0)
                if incomingRank >= existingRank {
                    activeEpisodeEvents[idx] = event
                }
                replacedExisting = true
            }
            for idx in originRoutedLog.indices
                where originRoutedLog[idx].event.turnId == event.turnId && originRoutedLog[idx].event.seq == event.seq {
                let existingRank = originRoutedLog[idx].event.tombstone ? 2 : (originRoutedLog[idx].event.redacted ? 1 : 0)
                if incomingRank >= existingRank {
                    originRoutedLog[idx] = LioV4OriginTaskLogEntry(
                        turnId: originRoutedLog[idx].turnId,
                        episodeId: originRoutedLog[idx].episodeId,
                        originRevision: originRoutedLog[idx].originRevision,
                        event: event
                    )
                }
                replacedExisting = true
            }
            if !replacedExisting {
                if originRevision < revision {
                    originRoutedLog.append(
                        LioV4OriginTaskLogEntry(
                            turnId: turnId,
                            episodeId: originEpisodeId,
                            originRevision: originRevision,
                            event: event
                        )
                    )
                } else {
                    activeEpisodeEvents.append(event)
                }
            }
            return originRevision < revision
                ? .routedToOriginTask(originEpisodeId: originEpisodeId)
                : .appliedToActiveFocus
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
        activeEpisodeEvents.append(event)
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

    public func selectDisambiguationOption(_ option: LioV4DisambiguationOption, now: Date = Date()) {
        disambiguationPrompt = nil

        // Case A: Multi-list slot disambiguation (`L[ordinal]`).
        if let listId = option.listId, let ordinal = option.ordinal, let scope = boundAccountScope {
            if case .valid(let slot) = decisionLists.resolveSlot(
                listId: listId,
                ordinal: ordinal,
                accountScope: scope,
                deniedRoots: deniedRoots,
                now: now
            ) {
                let invalidated = menuHandles.invalidateOnManualVenueSwitch(selectedVenueId: slot.venueId)
                if invalidated != nil { menuDerivedCategories.removeAll() }
                let journeyId = activeFrame?.journeyId
                let mode: LioV4FocusMode = activeFrame?.mode == .inspect ? .preview : (activeFrame?.mode ?? .preview)
                let episodeId = resolveEpisodeId(
                    preferred: activeFrame?.episodeId ?? "ep_\(listId)_\(ordinal)",
                    mode: mode,
                    journeyId: journeyId,
                    hint: slot.cityKey
                )
                let leg = (try? LioV4FocusLeg(
                    legNo: 1,
                    cityKey: slot.cityKey,
                    displayName: activeFrame?.legs.first(where: { $0.cityKey == slot.cityKey })?.displayName
                ))
                let refs = (try? LioV4FocusRefs(
                    subject: invalidated == nil ? activeFrame?.focusRefs.subject : nil,
                    selection: slot.venueId,
                    list: listId,
                    pace: activeFrame?.focusRefs.pace,
                    route: activeFrame?.focusRefs.route
                )) ?? .empty
                _ = try? transitionFocus(
                    episodeId: episodeId,
                    journeyId: journeyId,
                    mode: mode,
                    legs: leg.map { [$0] } ?? (activeFrame?.legs ?? []),
                    focusRefs: refs,
                    expiresAt: nil,
                    capsuleKind: .custom(label: slot.venueName),
                    basis: LioV4FocusBasis(
                        tripDateLabel: activeFrame?.basis.tripDateLabel,
                        objectLabel: slot.venueName,
                        preferenceCategories: activeFrame?.basis.preferenceCategories.filter { !menuDerivedCategories.contains($0) } ?? []
                    )
                )
                return
            }
        }

        // Case B: Explicit venue choice (works whether `R` was active OR `R == nil`!).
        if let venueId = option.venueId {
            let keepSubject = (option.handleId != nil && option.handleId == activeFrame?.focusRefs.subject)
            if !keepSubject {
                _ = menuHandles.invalidateOnManualVenueSwitch(selectedVenueId: venueId)
                menuDerivedCategories.removeAll()
            }
            let current = activeFrame
            let nextMode: LioV4FocusMode = keepSubject ? (current?.mode ?? .inspect) : (current?.mode == .inspect ? .preview : (current?.mode ?? .preview))
            let episodeId = resolveEpisodeId(
                preferred: current?.episodeId ?? "ep_select_\(venueId)",
                mode: nextMode,
                journeyId: current?.journeyId,
                hint: venueId
            )
            let nextRefs = (try? LioV4FocusRefs(
                subject: keepSubject ? current?.focusRefs.subject : nil,
                selection: venueId,
                list: current?.focusRefs.list,
                pace: current?.focusRefs.pace,
                route: current?.focusRefs.route
            )) ?? .empty
            let venueDisplay: String
            switch option.title {
            case .venue(let name): venueDisplay = name
            case .listItem(_, let name): venueDisplay = name
            default: venueDisplay = option.label
            }
            _ = try? transitionFocus(
                episodeId: episodeId,
                journeyId: current?.journeyId,
                mode: nextMode,
                legs: current?.legs ?? [],
                focusRefs: nextRefs,
                expiresAt: keepSubject ? current?.expiresAt : nil,
                capsuleKind: .custom(label: venueDisplay),
                basis: LioV4FocusBasis(
                    tripDateLabel: current?.basis.tripDateLabel,
                    objectLabel: venueDisplay,
                    preferenceCategories: keepSubject
                        ? (current?.basis.preferenceCategories ?? [])
                        : (current?.basis.preferenceCategories.filter { !menuDerivedCategories.contains($0) } ?? [])
                )
            )
            return
        }

        // Case C: Semantic action option (e.g. switch to active city / refresh options / choose another branch).
        switch option.title {
        case let .switchToActiveCity(cityKey, displayName):
            _ = menuHandles.detachByUser()
            menuDerivedCategories.removeAll()
            if let leg = try? LioV4FocusLeg(legNo: 1, cityKey: cityKey, displayName: displayName) {
                let episodeId = resolveEpisodeId(
                    preferred: activeFrame?.episodeId ?? "ep_city_\(cityKey)",
                    mode: .preview,
                    journeyId: nil,
                    hint: cityKey
                )
                _ = try? transitionFocus(
                    episodeId: episodeId,
                    journeyId: nil,
                    mode: .preview,
                    legs: [leg],
                    focusRefs: .empty,
                    expiresAt: nil,
                    capsuleKind: .previewCity(cityName: displayName ?? cityKey),
                    basis: LioV4FocusBasis(objectLabel: displayName)
                )
            }
        case .chooseAnotherBranch, .refreshOptions, .pickAnotherArea:
            _ = menuHandles.detachByUser()
            if let current = activeFrame {
                _ = transitionAfterMenuDetached(from: current, memoryEpoch: currentMemoryEpoch)
            } else {
                revision += 1
            }
        default:
            break
        }
    }

    // MARK: - Privacy Revocation & Fence Propagation (Cases #07/#09/#28, P0-2)

    public func applyPrivacyRevocation(deniedRootIDs: Set<String>, newMemoryEpoch: Int) {
        deniedRoots.formUnion(deniedRootIDs)
        // Strict monotonic epoch guard: never regress `currentMemoryEpoch` on out-of-order revocation signals!
        let effectiveEpoch = currentMemoryEpoch.map { max($0, newMemoryEpoch) } ?? newMemoryEpoch
        currentMemoryEpoch = effectiveEpoch
        decisionLists.applyDeniedRoots(deniedRoots)
        let invalidatedR = menuHandles.invalidateOnRevocation(deniedRoots: deniedRoots)
        if let current = activeFrame {
            let subjectRevoked = invalidatedR != nil && current.focusRefs.subject == invalidatedR
            let selectionRevoked: Bool = {
                guard let selectedVenue = current.focusRefs.selection else { return false }
                return decisionLists.isVenueRevoked(
                    venueId: selectedVenue,
                    listId: current.focusRefs.list,
                    deniedRoots: deniedRoots
                )
            }()

            if subjectRevoked || selectionRevoked {
                // P0-2 + R2 P2: Symmetrically strip revoked menu `subject` AND/OR revoked list `selection`,
                // dropping `.inspect` -> `.preview`, clearing `expiresAt`, and scrubbing revoked venue labels
                // from `capsuleKind` & `basis.objectLabel`!
                _ = transitionAfterFocusTargetCleared(
                    from: current,
                    clearSubject: subjectRevoked,
                    clearSelection: selectionRevoked,
                    memoryEpoch: effectiveEpoch
                )
            } else {
                _ = try? transitionFocus(
                    episodeId: current.episodeId,
                    journeyId: current.journeyId,
                    mode: current.mode,
                    legs: current.legs,
                    focusRefs: current.focusRefs,
                    memoryEpoch: .some(effectiveEpoch),
                    expiresAt: current.expiresAt,
                    capsuleKind: current.capsuleKind,
                    basis: current.basis
                )
            }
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
        episodeBindings.removeAll()
        episodeCounter = 0
        menuDerivedCategories.removeAll()
    }
}
