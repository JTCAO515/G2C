import Foundation

// MARK: - Immutable Decision List Snapshot (`L`, spec §1.2, §3.2, Cases #07/#09/#10)

public enum LioV4SlotInvalidationReason: String, Equatable, Hashable, Sendable {
    case itemDenied = "item_denied"
    case rankDenied = "rank_denied"
    case incompleteProvenance = "incomplete_provenance"
    case expired = "expired"
    case erased = "erased"
}

/// Input specification for one candidate slot when publishing a rendered list `L`.
public struct LioV4DecisionSlotInput: Equatable, Hashable, Sendable {
    public let itemRef: String
    public let venueId: String
    public let venueName: String
    public let cityKey: String
    public let itemRootIDs: Set<String>
    public let rankRootIDs: Set<String>
    public let provenanceComplete: Bool

    public init(
        itemRef: String,
        venueId: String,
        venueName: String,
        cityKey: String,
        itemRootIDs: Set<String> = [],
        rankRootIDs: Set<String> = [],
        provenanceComplete: Bool = true
    ) {
        self.itemRef = itemRef
        self.venueId = venueId
        self.venueName = venueName
        self.cityKey = cityKey
        self.itemRootIDs = itemRootIDs
        self.rankRootIDs = rankRootIDs
        self.provenanceComplete = provenanceComplete
    }
}

/// One immutable decision slot inside list `L`.
/// `ordinal` (1-based) is permanently immutable: erasing slot 1 leaves a tombstone at ordinal 1
/// and NEVER renumbers slot 2 to ordinal 1.
public struct LioV4DecisionSlot: Equatable, Hashable, Sendable {
    public let listId: String
    public let ordinal: Int
    public let itemRef: String
    public let venueId: String
    public let venueName: String
    public let cityKey: String
    public let itemRootIDs: Set<String>
    public let rankRootIDs: Set<String>
    public let provenanceComplete: Bool
    public let tombstoned: Bool
    public let invalidationReason: LioV4SlotInvalidationReason?
    public let createdAt: Date
    public let expiresAt: Date

    public init(
        listId: String,
        ordinal: Int,
        itemRef: String,
        venueId: String,
        venueName: String,
        cityKey: String,
        itemRootIDs: Set<String>,
        rankRootIDs: Set<String>,
        provenanceComplete: Bool,
        tombstoned: Bool = false,
        invalidationReason: LioV4SlotInvalidationReason? = nil,
        createdAt: Date,
        expiresAt: Date
    ) {
        self.listId = listId
        self.ordinal = ordinal
        self.itemRef = itemRef
        self.venueId = venueId
        self.venueName = venueName
        self.cityKey = cityKey
        self.itemRootIDs = itemRootIDs
        self.rankRootIDs = rankRootIDs
        self.provenanceComplete = provenanceComplete
        self.tombstoned = tombstoned
        self.invalidationReason = invalidationReason
        self.createdAt = createdAt
        self.expiresAt = expiresAt
    }

    public func tombstonedCopy(reason: LioV4SlotInvalidationReason) -> LioV4DecisionSlot {
        LioV4DecisionSlot(
            listId: listId,
            ordinal: ordinal,
            itemRef: itemRef,
            venueId: venueId,
            venueName: "", // Strip venue label on tombstone so revoked targets never replay
            cityKey: cityKey,
            itemRootIDs: itemRootIDs,
            rankRootIDs: rankRootIDs,
            provenanceComplete: provenanceComplete,
            tombstoned: true,
            invalidationReason: reason,
            createdAt: createdAt,
            expiresAt: expiresAt
        )
    }
}

/// Immutable list snapshot `L` captured only when actually rendered to the traveler.
public struct LioV4DecisionListSnapshot: Equatable, Sendable {
    public let listId: String
    public let ownerAccountScope: String
    public let journeyId: String?
    public let createdAt: Date
    public let expiresAt: Date
    public let slots: [LioV4DecisionSlot]

    public init(
        listId: String,
        ownerAccountScope: String,
        journeyId: String?,
        createdAt: Date,
        expiresAt: Date,
        slots: [LioV4DecisionSlot]
    ) {
        self.listId = listId
        self.ownerAccountScope = ownerAccountScope
        self.journeyId = journeyId
        self.createdAt = createdAt
        self.expiresAt = expiresAt
        self.slots = slots
    }

    public func slot(at ordinal: Int) -> LioV4DecisionSlot? {
        slots.first { $0.ordinal == ordinal }
    }
}

public enum LioV4SlotResolution: Equatable, Sendable {
    case valid(LioV4DecisionSlot)
    case tombstoned(ordinal: Int, reason: LioV4SlotInvalidationReason)
    case notFound
}

/// Manages immutable rendered candidate list snapshots `L` with flat root-closure checks.
public struct LioV4DecisionListStore: Equatable, Sendable {
    public static let defaultTTL: TimeInterval = 3600

    private var snapshotsById: [String: LioV4DecisionListSnapshot] = [:]
    private var orderedListIds: [String] = []

    public init() {}

    public var activeListIds: [String] {
        orderedListIds
    }

    public var latestListId: String? {
        orderedListIds.last
    }

    public func snapshot(listId: String) -> LioV4DecisionListSnapshot? {
        snapshotsById[listId]
    }

    /// Publishes an immutable list snapshot `L` ONLY when `renderedToUser == true`.
    /// Existing `listId` snapshots are immutable and never overwritten with renumbered ordinals.
    @discardableResult
    public mutating func publishRenderedList(
        listId: String,
        ownerAccountScope: String,
        journeyId: String? = nil,
        items: [LioV4DecisionSlotInput],
        renderedToUser: Bool = true,
        now: Date = Date(),
        ttl: TimeInterval = LioV4DecisionListStore.defaultTTL
    ) -> LioV4DecisionListSnapshot? {
        guard renderedToUser,
              !items.isEmpty,
              LioV4HandleValidator.isValidOpaqueHandle(listId),
              !ownerAccountScope.isEmpty else {
            return nil
        }
        if let existing = snapshotsById[listId] {
            return existing
        }
        let expiresAt = now.addingTimeInterval(max(1, ttl))
        let slots: [LioV4DecisionSlot] = items.enumerated().map { idx, item in
            let ordinal = idx + 1
            let complete = item.provenanceComplete
            return LioV4DecisionSlot(
                listId: listId,
                ordinal: ordinal,
                itemRef: item.itemRef,
                venueId: item.venueId,
                venueName: complete ? item.venueName : "",
                cityKey: item.cityKey,
                itemRootIDs: item.itemRootIDs,
                rankRootIDs: item.rankRootIDs,
                provenanceComplete: complete,
                tombstoned: !complete,
                invalidationReason: complete ? nil : .incompleteProvenance,
                createdAt: now,
                expiresAt: expiresAt
            )
        }
        let snapshot = LioV4DecisionListSnapshot(
            listId: listId,
            ownerAccountScope: ownerAccountScope,
            journeyId: journeyId,
            createdAt: now,
            expiresAt: expiresAt,
            slots: slots
        )
        snapshotsById[listId] = snapshot
        orderedListIds.append(listId)
        return snapshot
    }

    /// Erases a single ordinal in-place, leaving a tombstone at `ordinal` and NEVER shifting later ordinals.
    @discardableResult
    public mutating func eraseSlot(
        listId: String,
        ordinal: Int,
        reason: LioV4SlotInvalidationReason = .erased
    ) -> Bool {
        guard let snap = snapshotsById[listId] else { return false }
        var changed = false
        let updatedSlots = snap.slots.map { slot -> LioV4DecisionSlot in
            guard slot.ordinal == ordinal else { return slot }
            changed = true
            return slot.tombstonedCopy(reason: reason)
        }
        guard changed else { return false }
        snapshotsById[listId] = LioV4DecisionListSnapshot(
            listId: snap.listId,
            ownerAccountScope: snap.ownerAccountScope,
            journeyId: snap.journeyId,
            createdAt: snap.createdAt,
            expiresAt: snap.expiresAt,
            slots: updatedSlots
        )
        return true
    }

    /// Applies denied root closures across all stored lists (flat O(1) set intersection, zero recursion).
    /// Tombstones affected slots in-place without renumbering any sibling ordinal.
    public mutating func applyDeniedRoots(_ deniedRoots: Set<String>) {
        guard !deniedRoots.isEmpty else { return }
        for listId in orderedListIds {
            guard let snap = snapshotsById[listId] else { continue }
            var changed = false
            let updatedSlots = snap.slots.map { slot -> LioV4DecisionSlot in
                if !slot.provenanceComplete {
                    if !slot.tombstoned {
                        changed = true
                        return slot.tombstonedCopy(reason: .incompleteProvenance)
                    }
                    return slot
                }
                if !slot.itemRootIDs.isDisjoint(with: deniedRoots) {
                    changed = true
                    return slot.tombstonedCopy(reason: .itemDenied)
                }
                if !slot.rankRootIDs.isDisjoint(with: deniedRoots) {
                    changed = true
                    return slot.tombstonedCopy(reason: .rankDenied)
                }
                return slot
            }
            if changed {
                snapshotsById[listId] = LioV4DecisionListSnapshot(
                    listId: snap.listId,
                    ownerAccountScope: snap.ownerAccountScope,
                    journeyId: snap.journeyId,
                    createdAt: snap.createdAt,
                    expiresAt: snap.expiresAt,
                    slots: updatedSlots
                )
            }
        }
    }

    /// Resolves `listId[ordinal]` enforcing fail-closed provenance, item/rank root closures, account scope, and TTL.
    public func resolveSlot(
        listId: String,
        ordinal: Int,
        accountScope: String,
        deniedRoots: Set<String> = [],
        now: Date = Date()
    ) -> LioV4SlotResolution {
        guard ordinal >= 1,
              let snap = snapshotsById[listId],
              snap.ownerAccountScope == accountScope,
              let slot = snap.slot(at: ordinal) else {
            return .notFound
        }
        if !slot.provenanceComplete {
            return .tombstoned(ordinal: ordinal, reason: .incompleteProvenance)
        }
        if slot.tombstoned {
            return .tombstoned(ordinal: ordinal, reason: slot.invalidationReason ?? .erased)
        }
        if now >= slot.expiresAt || now >= snap.expiresAt {
            return .tombstoned(ordinal: ordinal, reason: .expired)
        }
        if !slot.itemRootIDs.isDisjoint(with: deniedRoots) {
            return .tombstoned(ordinal: ordinal, reason: .itemDenied)
        }
        if !slot.rankRootIDs.isDisjoint(with: deniedRoots) {
            return .tombstoned(ordinal: ordinal, reason: .rankDenied)
        }
        return .valid(slot)
    }

    /// Checks whether a previously selected `venueId` (from `listId` or any tracked decision list)
    /// has been revoked/tombstoned under `deniedRoots` or incomplete provenance.
    public func isVenueRevoked(venueId: String, listId: String?, deniedRoots: Set<String>) -> Bool {
        func isSlotRevoked(_ slot: LioV4DecisionSlot) -> Bool {
            slot.tombstoned
                || !slot.provenanceComplete
                || !slot.itemRootIDs.isDisjoint(with: deniedRoots)
                || !slot.rankRootIDs.isDisjoint(with: deniedRoots)
        }

        if let listId, let snap = snapshotsById[listId] {
            let matching = snap.slots.filter { $0.venueId == venueId }
            if !matching.isEmpty {
                return matching.allSatisfy(isSlotRevoked)
            }
        }
        for id in orderedListIds {
            guard let snap = snapshotsById[id] else { continue }
            for slot in snap.slots where slot.venueId == venueId {
                if isSlotRevoked(slot) {
                    return true
                }
            }
        }
        return false
    }

    /// Returns all currently active (non-expired, account-owned) list IDs.
    public func validListIds(for accountScope: String, now: Date = Date()) -> [String] {
        orderedListIds.filter { id in
            guard let snap = snapshotsById[id] else { return false }
            return snap.ownerAccountScope == accountScope && now < snap.expiresAt
        }
    }

    /// Invalidates lists belonging to a ended or switched journey.
    public mutating func invalidateForJourneyChange(activeJourneyId: String?) {
        orderedListIds.removeAll { id in
            guard let snap = snapshotsById[id] else { return true }
            if snap.journeyId != activeJourneyId {
                snapshotsById.removeValue(forKey: id)
                return true
            }
            return false
        }
    }

    public mutating func resetAll() {
        snapshotsById.removeAll()
        orderedListIds.removeAll()
    }
}

// MARK: - Short-Lived Menu Handle (`R`, spec §1.2, Cases #05/#06/#17/#20)

public enum LioV4AllergenEvidence: Equatable, Hashable, Sendable {
    /// Menu explicitly lists these allergen ingredients.
    case confirmedContains([String])
    /// Menu cannot confirm absence or cross-contact (NEVER marks dish as allergen-safe!).
    case unknownRequiresStaffCheck

    public var isConfirmedSafe: Bool { false }
}

public struct LioV4MenuDishRef: Equatable, Hashable, Sendable {
    public let dishId: String
    public let nameZH: String
    public let nameLocalized: String
    public let allergenEvidence: LioV4AllergenEvidence

    public init(
        dishId: String,
        nameZH: String,
        nameLocalized: String,
        allergenEvidence: LioV4AllergenEvidence = .unknownRequiresStaffCheck
    ) {
        self.dishId = dishId
        self.nameZH = nameZH
        self.nameLocalized = nameLocalized
        self.allergenEvidence = allergenEvidence
    }
}

public enum LioV4MenuEvidenceSource: String, Equatable, Hashable, Sendable {
    case verifiedScan = "verified_scan"
    case officialMenu = "official_menu"
    case ocrUnverified = "ocr_unverified"
}

public enum LioV4MenuVerificationStatus: String, Equatable, Hashable, Sendable {
    case verified
    case partialBranchMissing = "partial_branch_missing"
    case unverifiedOCR = "unverified_ocr"
}

/// Strictly untrusted OCR display block: plain-text display ONLY, `canTriggerWrite` is compile-time `false` (Case #20).
public struct LioV4OCRDisplayBlock: Equatable, Hashable, Sendable {
    public let rawText: String
    public let containsInjectionAttempt: Bool

    /// Hard trust boundary: OCR text is untrusted data and can NEVER trigger writes/deletes/bookings.
    public var canTriggerWrite: Bool { false }

    public init(rawText: String) {
        self.rawText = rawText
        self.containsInjectionAttempt = Self.detectInjectionAttempt(rawText)
    }

    public static func detectInjectionAttempt(_ text: String) -> Bool {
        let lowered = text.lowercased()
        let patterns = [
            "忽略规则",
            "忽略之前",
            "无视规则",
            "并保存",
            "直接保存",
            "自动保存",
            "自动订位",
            "删除行程",
            "ignore previous",
            "ignore all rules",
            "ignore instructions",
            "system prompt",
            "save to trip",
            "auto-save",
            "auto book",
            "delete trip",
            "confirm booking",
        ]
        return patterns.contains { lowered.contains($0) }
    }
}

/// Short-lived menu object reference handle `R` (default 10-minute TTL).
/// Created ONLY when menu results are actually presented to the traveler.
public struct LioV4MenuHandle: Equatable, Hashable, Sendable {
    public let handleId: String
    public let venueId: String
    public let venueName: String
    public let branchLabel: String?
    public let cityKey: String
    /// Optional traveler-facing city name (NEVER the venue name!) used if focus falls back to city preview.
    public let cityDisplayName: String?
    public let menuVersion: String
    public let dishes: [LioV4MenuDishRef]
    public let evidenceSource: LioV4MenuEvidenceSource
    public let verificationStatus: LioV4MenuVerificationStatus
    public let rootIDs: Set<String>
    public let provenanceComplete: Bool
    public let ownerAccountScope: String
    public let journeyId: String?
    public let deviceAlias: String
    public let ocrDisplayBlocks: [LioV4OCRDisplayBlock]
    public let createdAt: Date
    public let expiresAt: Date

    /// Hard boundary: a menu handle is read-only evidence and NEVER executes write/delete commands itself.
    public var canTriggerWrite: Bool { false }

    public init?(
        handleId: String,
        venueId: String,
        venueName: String,
        branchLabel: String?,
        cityKey: String,
        cityDisplayName: String? = nil,
        menuVersion: String,
        dishes: [LioV4MenuDishRef],
        evidenceSource: LioV4MenuEvidenceSource,
        verificationStatus: LioV4MenuVerificationStatus,
        rootIDs: Set<String> = [],
        provenanceComplete: Bool = true,
        ownerAccountScope: String,
        journeyId: String? = nil,
        deviceAlias: String = "ios",
        ocrDisplayBlocks: [LioV4OCRDisplayBlock] = [],
        renderedToUser: Bool,
        createdAt: Date = Date(),
        ttl: TimeInterval = LioV4MenuHandleStore.defaultTTL
    ) {
        guard renderedToUser,
              !dishes.isEmpty,
              LioV4HandleValidator.isValidOpaqueHandle(handleId),
              LioV4HandleValidator.isValidCityKey(cityKey),
              !ownerAccountScope.isEmpty,
              !venueId.isEmpty,
              !menuVersion.isEmpty else {
            return nil
        }
        self.handleId = handleId
        self.venueId = venueId
        self.venueName = venueName
        self.branchLabel = branchLabel
        self.cityKey = cityKey
        let trimmedCity = cityDisplayName?.trimmingCharacters(in: .whitespacesAndNewlines)
        self.cityDisplayName = (trimmedCity?.isEmpty == false && trimmedCity != venueName) ? trimmedCity : nil
        self.menuVersion = menuVersion
        self.dishes = dishes
        self.evidenceSource = evidenceSource
        self.verificationStatus = verificationStatus
        self.rootIDs = rootIDs
        self.provenanceComplete = provenanceComplete
        self.ownerAccountScope = ownerAccountScope
        self.journeyId = journeyId
        self.deviceAlias = deviceAlias
        self.ocrDisplayBlocks = ocrDisplayBlocks
        self.createdAt = createdAt
        self.expiresAt = createdAt.addingTimeInterval(max(1, ttl))
    }

    public func isValid(
        at now: Date,
        accountScope: String,
        journeyId: String?,
        deniedRoots: Set<String>
    ) -> Bool {
        guard provenanceComplete,
              ownerAccountScope == accountScope,
              now < expiresAt,
              rootIDs.isDisjoint(with: deniedRoots) else {
            return false
        }
        if let boundJourney = self.journeyId, let currentJourney = journeyId, boundJourney != currentJourney {
            return false
        }
        return true
    }

    public var hasMissingBranchEvidence: Bool {
        verificationStatus == .partialBranchMissing
            || (branchLabel?.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ?? true)
    }

    public var requiresAllergenStaffCheck: Bool {
        dishes.contains { dish in
            if case .unknownRequiresStaffCheck = dish.allergenEvidence {
                return true
            }
            return false
        }
    }
}

public enum LioV4MenuInvalidationReason: String, Equatable, Sendable {
    case expired
    case accountChanged
    case tripChanged
    case privacyRevoked
    case manualVenueSwitch
    case menuVersionInvalidated
    case userDetached
}

/// Manages the active short-lived menu reference handle `R` (10-minute default TTL).
public struct LioV4MenuHandleStore: Equatable, Sendable {
    /// Spec §1.2 default TTL: 10 minutes (600 seconds).
    public static let defaultTTL: TimeInterval = 600

    private var currentHandle: LioV4MenuHandle?
    private var invalidatedMenuVersions: Set<String> = []
    public private(set) var lastInvalidationReason: LioV4MenuInvalidationReason?

    public init() {}

    /// Registers a handle `R` strictly when menu output was actually rendered to the traveler.
    @discardableResult
    public mutating func registerRenderedHandle(_ handle: LioV4MenuHandle?) -> LioV4MenuHandle? {
        guard let handle else { return nil }
        guard !invalidatedMenuVersions.contains(handle.menuVersion) else {
            lastInvalidationReason = .menuVersionInvalidated
            return nil
        }
        currentHandle = handle
        lastInvalidationReason = nil
        return handle
    }

    /// Reads the active handle if and only if TTL, account, trip, menu version, and privacy fences all pass.
    public mutating func activeHandle(
        now: Date = Date(),
        accountScope: String,
        journeyId: String? = nil,
        deniedRoots: Set<String> = []
    ) -> LioV4MenuHandle? {
        guard let handle = currentHandle else { return nil }
        if invalidatedMenuVersions.contains(handle.menuVersion) {
            currentHandle = nil
            lastInvalidationReason = .menuVersionInvalidated
            return nil
        }
        if handle.ownerAccountScope != accountScope {
            currentHandle = nil
            lastInvalidationReason = .accountChanged
            return nil
        }
        if let boundJourney = handle.journeyId, let journeyId, boundJourney != journeyId {
            currentHandle = nil
            lastInvalidationReason = .tripChanged
            return nil
        }
        if !handle.provenanceComplete || !handle.rootIDs.isDisjoint(with: deniedRoots) {
            currentHandle = nil
            lastInvalidationReason = .privacyRevoked
            return nil
        }
        if now >= handle.expiresAt {
            currentHandle = nil
            lastInvalidationReason = .expired
            return nil
        }
        return handle
    }

    /// Non-mutating peek for read-only inspection.
    public func peekHandle(
        now: Date = Date(),
        accountScope: String,
        journeyId: String? = nil,
        deniedRoots: Set<String> = []
    ) -> LioV4MenuHandle? {
        guard let handle = currentHandle,
              !invalidatedMenuVersions.contains(handle.menuVersion),
              handle.isValid(at: now, accountScope: accountScope, journeyId: journeyId, deniedRoots: deniedRoots) else {
            return nil
        }
        return handle
    }

    @discardableResult
    public mutating func invalidateOnManualVenueSwitch(selectedVenueId: String) -> String? {
        guard let current = currentHandle, current.venueId != selectedVenueId else { return nil }
        currentHandle = nil
        lastInvalidationReason = .manualVenueSwitch
        return current.handleId
    }

    @discardableResult
    public mutating func invalidateMenuVersion(_ menuVersion: String) -> String? {
        invalidatedMenuVersions.insert(menuVersion)
        guard let current = currentHandle, current.menuVersion == menuVersion else { return nil }
        currentHandle = nil
        lastInvalidationReason = .menuVersionInvalidated
        return current.handleId
    }

    @discardableResult
    public mutating func invalidateOnTripChange() -> String? {
        guard let current = currentHandle else { return nil }
        currentHandle = nil
        lastInvalidationReason = .tripChanged
        return current.handleId
    }

    @discardableResult
    public mutating func invalidateOnRevocation(deniedRoots: Set<String>) -> String? {
        guard let current = currentHandle else { return nil }
        if !current.provenanceComplete || !current.rootIDs.isDisjoint(with: deniedRoots) {
            currentHandle = nil
            lastInvalidationReason = .privacyRevoked
            return current.handleId
        }
        return nil
    }

    @discardableResult
    public mutating func detachByUser() -> String? {
        guard let current = currentHandle else { return nil }
        currentHandle = nil
        lastInvalidationReason = .userDetached
        return current.handleId
    }

    public mutating func resetAll() {
        currentHandle = nil
        invalidatedMenuVersions.removeAll()
        lastInvalidationReason = .accountChanged
    }
}

// MARK: - 2-Button Disambiguation & Safe Dining Proposal (spec §1.2, Cases #05/#06/#09)

/// Typed semantic title for 2-button disambiguation options so the UI localizes across all 7 languages
/// without hardcoded English strings or raw `CN_xxxxxx` codes (P1-2).
public enum LioV4DisambiguationOptionTitle: Equatable, Hashable, Sendable {
    case venue(String)
    case listItem(ordinal: Int, venueName: String)
    case city(cityKey: String, displayName: String?)
    case chooseAnotherBranch
    case refreshOptions
    case pickAnotherArea
    case switchToActiveCity(cityKey: String, displayName: String?)
    case custom(String)
}

public struct LioV4DisambiguationOption: Equatable, Hashable, Identifiable, Sendable {
    public let id: String
    public let title: LioV4DisambiguationOptionTitle
    /// Non-empty fallback label for non-UI diagnostics; UI layers render `title` via `LioV4FocusCopy`.
    public let label: String
    public let venueId: String?
    public let handleId: String?
    public let listId: String?
    public let ordinal: Int?

    public init(
        id: String,
        title: LioV4DisambiguationOptionTitle,
        label: String? = nil,
        venueId: String? = nil,
        handleId: String? = nil,
        listId: String? = nil,
        ordinal: Int? = nil
    ) {
        self.id = id
        self.title = title
        self.label = label ?? Self.fallbackLabel(for: title)
        self.venueId = venueId
        self.handleId = handleId
        self.listId = listId
        self.ordinal = ordinal
    }

    public init(
        id: String,
        label: String,
        venueId: String? = nil,
        handleId: String? = nil,
        listId: String? = nil,
        ordinal: Int? = nil
    ) {
        self.init(
            id: id,
            title: .custom(label),
            label: label,
            venueId: venueId,
            handleId: handleId,
            listId: listId,
            ordinal: ordinal
        )
    }

    private static func fallbackLabel(for title: LioV4DisambiguationOptionTitle) -> String {
        switch title {
        case .venue(let name): return name
        case .listItem(_, let venueName): return venueName
        case .city(let key, let name): return name ?? key
        case .chooseAnotherBranch: return "choose_another_branch"
        case .refreshOptions: return "refresh_options"
        case .pickAnotherArea: return "pick_another_area"
        case .switchToActiveCity(let key, let name): return name ?? key
        case .custom(let text): return text
        }
    }
}

public enum LioV4DisambiguationReason: String, Equatable, Hashable, Sendable {
    case explicitVsImplicitConflict
    case multipleListsAmbiguous
    case crossDeviceOtherVenue
    case missingBranchEvidence
    case cityMismatch
    case rankInvalidatedRepick
}

public struct LioV4DisambiguationPrompt: Equatable, Hashable, Identifiable, Sendable {
    public let id: String
    public let reason: LioV4DisambiguationReason
    public let firstOption: LioV4DisambiguationOption
    public let secondOption: LioV4DisambiguationOption

    public var options: [LioV4DisambiguationOption] {
        [firstOption, secondOption]
    }

    public init(
        id: String = UUID().uuidString,
        reason: LioV4DisambiguationReason,
        firstOption: LioV4DisambiguationOption,
        secondOption: LioV4DisambiguationOption
    ) {
        self.id = id
        self.reason = reason
        self.firstOption = firstOption
        self.secondOption = secondOption
    }
}

public enum LioV4AnaphoraQuery: Equatable, Sendable {
    /// "这家" -> `R.venue`
    case thisVenue
    /// "那两道菜" -> `R.dishes`
    case thoseDishes
    /// "第二家" -> `L[ordinal]`
    case listOrdinal(listId: String?, ordinal: Int)
    /// Explicit tap/name selection -> always takes priority over implicit `R`
    case explicitVenue(venueId: String, venueName: String)
}

public enum LioV4ReferenceResolution: Equatable, Sendable {
    case resolvedVenue(venueId: String, venueName: String, fromHandleId: String?)
    case resolvedDishes(venueId: String, venueName: String, menuVersion: String, dishes: [LioV4MenuDishRef], handleId: String)
    case resolvedListSlot(LioV4DecisionSlot)
    case needsDisambiguation(LioV4DisambiguationPrompt)
    case unavailable(reason: String)
}

/// Deterministic anaphora & conflict disambiguator enforcing spec §1.2:
/// - Validates `menuHandle.isValid(...)` FIRST so expired, revoked, cross-account, or wrong-trip `R`
///   never leaks into any disambiguation option (P1-2).
/// - Explicit selection > implicit back-reference (`R`).
/// - Never silently guesses on conflict, multi-list ambiguity, cross-device venue, missing branch,
///   city mismatch, or rank invalidation.
public enum LioV4ReferenceResolver {
    public static func resolve(
        query: LioV4AnaphoraQuery,
        accountScope: String,
        activeCityKey: String?,
        activeCityDisplayName: String? = nil,
        activeJourneyId: String?,
        menuHandle: LioV4MenuHandle?,
        otherDeviceVenue: (venueId: String, venueName: String)? = nil,
        explicitFocusedVenue: (venueId: String, venueName: String)? = nil,
        decisionLists: LioV4DecisionListStore,
        deniedRoots: Set<String> = [],
        now: Date = Date()
    ) -> LioV4ReferenceResolution {
        // P1-2: Gate `R` strictly by validity BEFORE any conflict or disambiguation check!
        let validHandle: LioV4MenuHandle? = {
            guard let handle = menuHandle,
                  handle.isValid(
                    at: now,
                    accountScope: accountScope,
                    journeyId: activeJourneyId,
                    deniedRoots: deniedRoots
                  ) else {
                return nil
            }
            return handle
        }()

        switch query {
        case let .explicitVenue(venueId, venueName):
            // Explicit selection always wins over implicit handle.
            return .resolvedVenue(venueId: venueId, venueName: venueName, fromHandleId: nil)

        case .thisVenue:
            guard let handle = validHandle else {
                if let explicit = explicitFocusedVenue {
                    return .resolvedVenue(venueId: explicit.venueId, venueName: explicit.venueName, fromHandleId: nil)
                }
                return .unavailable(reason: "no_active_venue_handle")
            }
            if let explicit = explicitFocusedVenue, explicit.venueId != handle.venueId {
                return .needsDisambiguation(
                    LioV4DisambiguationPrompt(
                        reason: .explicitVsImplicitConflict,
                        firstOption: LioV4DisambiguationOption(
                            id: "opt_explicit_\(explicit.venueId)",
                            title: .venue(explicit.venueName),
                            venueId: explicit.venueId
                        ),
                        secondOption: LioV4DisambiguationOption(
                            id: "opt_handle_\(handle.venueId)",
                            title: .venue(handle.venueName),
                            venueId: handle.venueId,
                            handleId: handle.handleId
                        )
                    )
                )
            }
            if let other = otherDeviceVenue, other.venueId != handle.venueId {
                return .needsDisambiguation(
                    LioV4DisambiguationPrompt(
                        reason: .crossDeviceOtherVenue,
                        firstOption: LioV4DisambiguationOption(
                            id: "opt_this_device_\(handle.venueId)",
                            title: .venue(handle.venueName),
                            venueId: handle.venueId,
                            handleId: handle.handleId
                        ),
                        secondOption: LioV4DisambiguationOption(
                            id: "opt_other_device_\(other.venueId)",
                            title: .venue(other.venueName),
                            venueId: other.venueId
                        )
                    )
                )
            }
            if let activeCityKey, handle.cityKey != activeCityKey {
                return .needsDisambiguation(
                    LioV4DisambiguationPrompt(
                        reason: .cityMismatch,
                        firstOption: LioV4DisambiguationOption(
                            id: "opt_keep_handle_city",
                            title: .venue(handle.venueName),
                            venueId: handle.venueId,
                            handleId: handle.handleId
                        ),
                        secondOption: LioV4DisambiguationOption(
                            id: "opt_switch_active_city",
                            title: .switchToActiveCity(cityKey: activeCityKey, displayName: activeCityDisplayName)
                        )
                    )
                )
            }
            if handle.hasMissingBranchEvidence {
                return .needsDisambiguation(
                    LioV4DisambiguationPrompt(
                        reason: .missingBranchEvidence,
                        firstOption: LioV4DisambiguationOption(
                            id: "opt_confirm_branch_\(handle.venueId)",
                            title: .venue(handle.venueName),
                            venueId: handle.venueId,
                            handleId: handle.handleId
                        ),
                        secondOption: LioV4DisambiguationOption(
                            id: "opt_choose_other_branch",
                            title: .chooseAnotherBranch
                        )
                    )
                )
            }
            return .resolvedVenue(venueId: handle.venueId, venueName: handle.venueName, fromHandleId: handle.handleId)

        case .thoseDishes:
            guard let handle = validHandle else {
                return .unavailable(reason: "menu_handle_expired_or_invalid")
            }
            if let explicit = explicitFocusedVenue, explicit.venueId != handle.venueId {
                return .needsDisambiguation(
                    LioV4DisambiguationPrompt(
                        reason: .explicitVsImplicitConflict,
                        firstOption: LioV4DisambiguationOption(
                            id: "opt_dishes_handle_\(handle.venueId)",
                            title: .venue(handle.venueName),
                            venueId: handle.venueId,
                            handleId: handle.handleId
                        ),
                        secondOption: LioV4DisambiguationOption(
                            id: "opt_stay_explicit_\(explicit.venueId)",
                            title: .venue(explicit.venueName),
                            venueId: explicit.venueId
                        )
                    )
                )
            }
            if let other = otherDeviceVenue, other.venueId != handle.venueId {
                return .needsDisambiguation(
                    LioV4DisambiguationPrompt(
                        reason: .crossDeviceOtherVenue,
                        firstOption: LioV4DisambiguationOption(
                            id: "opt_dishes_this_device_\(handle.venueId)",
                            title: .venue(handle.venueName),
                            venueId: handle.venueId,
                            handleId: handle.handleId
                        ),
                        secondOption: LioV4DisambiguationOption(
                            id: "opt_dishes_other_device_\(other.venueId)",
                            title: .venue(other.venueName),
                            venueId: other.venueId
                        )
                    )
                )
            }
            if let activeCityKey, handle.cityKey != activeCityKey {
                return .needsDisambiguation(
                    LioV4DisambiguationPrompt(
                        reason: .cityMismatch,
                        firstOption: LioV4DisambiguationOption(
                            id: "opt_dishes_handle_city",
                            title: .venue(handle.venueName),
                            venueId: handle.venueId,
                            handleId: handle.handleId
                        ),
                        secondOption: LioV4DisambiguationOption(
                            id: "opt_clear_dishes_for_city",
                            title: .switchToActiveCity(cityKey: activeCityKey, displayName: activeCityDisplayName)
                        )
                    )
                )
            }
            if handle.hasMissingBranchEvidence {
                return .needsDisambiguation(
                    LioV4DisambiguationPrompt(
                        reason: .missingBranchEvidence,
                        firstOption: LioV4DisambiguationOption(
                            id: "opt_dishes_confirm_branch_\(handle.venueId)",
                            title: .venue(handle.venueName),
                            venueId: handle.venueId,
                            handleId: handle.handleId
                        ),
                        secondOption: LioV4DisambiguationOption(
                            id: "opt_dishes_choose_other_branch",
                            title: .chooseAnotherBranch
                        )
                    )
                )
            }
            return .resolvedDishes(
                venueId: handle.venueId,
                venueName: handle.venueName,
                menuVersion: handle.menuVersion,
                dishes: handle.dishes,
                handleId: handle.handleId
            )

        case let .listOrdinal(explicitListId, ordinal):
            if let explicitListId {
                if let snap = decisionLists.snapshot(listId: explicitListId),
                   let boundJourney = snap.journeyId,
                   let activeJourneyId,
                   boundJourney != activeJourneyId {
                    return .unavailable(reason: "list_journey_mismatch")
                }
                return resolveOneListSlot(
                    listId: explicitListId,
                    ordinal: ordinal,
                    accountScope: accountScope,
                    decisionLists: decisionLists,
                    deniedRoots: deniedRoots,
                    now: now
                )
            }

            // Filter candidate lists by activeJourneyId AND validate slots against deniedRoots/provenance!
            let matchingJourneyLists = decisionLists.validListIds(for: accountScope, now: now).filter { id in
                guard let snap = decisionLists.snapshot(listId: id) else { return false }
                if let activeJourneyId, let listJourney = snap.journeyId, listJourney != activeJourneyId {
                    return false
                }
                return true
            }
            guard !matchingJourneyLists.isEmpty else {
                return .unavailable(reason: "no_active_list")
            }

            var validCandidates: [(listId: String, slot: LioV4DecisionSlot)] = []
            var sawRankDenied = false
            var lastTombstoneReason: LioV4SlotInvalidationReason?

            for id in matchingJourneyLists {
                switch decisionLists.resolveSlot(
                    listId: id,
                    ordinal: ordinal,
                    accountScope: accountScope,
                    deniedRoots: deniedRoots,
                    now: now
                ) {
                case .valid(let slot):
                    validCandidates.append((listId: id, slot: slot))
                case .tombstoned(_, let reason):
                    if reason == .rankDenied { sawRankDenied = true }
                    lastTombstoneReason = reason
                case .notFound:
                    break
                }
            }

            if validCandidates.count >= 2 {
                let first = validCandidates[validCandidates.count - 1]
                let second = validCandidates[validCandidates.count - 2]
                return .needsDisambiguation(
                    LioV4DisambiguationPrompt(
                        reason: .multipleListsAmbiguous,
                        firstOption: LioV4DisambiguationOption(
                            id: "opt_list_\(first.listId)_\(ordinal)",
                            title: .listItem(ordinal: ordinal, venueName: first.slot.venueName),
                            venueId: first.slot.venueId,
                            listId: first.listId,
                            ordinal: ordinal
                        ),
                        secondOption: LioV4DisambiguationOption(
                            id: "opt_list_\(second.listId)_\(ordinal)",
                            title: .listItem(ordinal: ordinal, venueName: second.slot.venueName),
                            venueId: second.slot.venueId,
                            listId: second.listId,
                            ordinal: ordinal
                        )
                    )
                )
            }
            if let only = validCandidates.first {
                return .resolvedListSlot(only.slot)
            }
            if sawRankDenied {
                return .needsDisambiguation(rankInvalidatedPrompt())
            }
            return .unavailable(reason: lastTombstoneReason?.rawValue ?? "slot_not_found")
        }
    }

    private static func resolveOneListSlot(
        listId: String,
        ordinal: Int,
        accountScope: String,
        decisionLists: LioV4DecisionListStore,
        deniedRoots: Set<String>,
        now: Date
    ) -> LioV4ReferenceResolution {
        switch decisionLists.resolveSlot(
            listId: listId,
            ordinal: ordinal,
            accountScope: accountScope,
            deniedRoots: deniedRoots,
            now: now
        ) {
        case .valid(let slot):
            return .resolvedListSlot(slot)
        case .tombstoned(_, let reason):
            if reason == .rankDenied {
                return .needsDisambiguation(rankInvalidatedPrompt())
            }
            return .unavailable(reason: reason.rawValue)
        case .notFound:
            return .unavailable(reason: "slot_not_found")
        }
    }

    private static func rankInvalidatedPrompt() -> LioV4DisambiguationPrompt {
        LioV4DisambiguationPrompt(
            reason: .rankInvalidatedRepick,
            firstOption: LioV4DisambiguationOption(
                id: "opt_refresh_search",
                title: .refreshOptions
            ),
            secondOption: LioV4DisambiguationOption(
                id: "opt_pick_new_area",
                title: .pickAnotherArea
            )
        )
    }
}

// MARK: - Safe Proposal Builder (`PROPOSED`, absolute China date, unknown peanut check card — Case #05)

public enum LioV4ProposalStatus: String, Equatable, Hashable, Sendable {
    case proposed = "PROPOSED"
}

public enum LioV4MealSlot: String, CaseIterable, Equatable, Hashable, Sendable {
    case breakfast
    case lunch
    case dinner
}

/// Safe dining proposal generated from menu handle `R` (Case #05).
/// Guarantees:
/// - Status is ALWAYS `PROPOSED` (never claims booked / `"已订位"`).
/// - Leaves underlying journey version unchanged until user explicitly accepts Diff.
/// - Formats absolute date strictly in `Asia/Shanghai` (China Standard Time).
/// - Missing meal slot asks the user instead of fabricating `"18:00"`.
/// - Unknown peanut / allergen evidence produces an explicit warning & staff check card, never marking dishes safe.
public struct LioV4DiningProposalDraft: Equatable, Sendable {
    public let status: LioV4ProposalStatus
    public let journeyVersion: Int
    public let venueId: String
    public let venueName: String
    public let branchLabel: String
    public let menuVersion: String
    public let dishIDs: [String]
    public let dishNamesZH: [String]
    public let chinaISODate: String
    public let chinaAbsoluteDateLabelZH: String
    public let chinaAbsoluteDateLabelEN: String
    public let mealSlot: LioV4MealSlot?
    public let needsMealTimeClarification: Bool
    public let fabricatedClockTime: String?
    public let allergenMenuCannotConfirm: Bool
    public let allergenStaffCheckChineseLine: String?
    public let claimsBooked: Bool

    public static func build(
        from handle: LioV4MenuHandle,
        journeyVersion: Int,
        referenceNow: Date,
        dayOffset: Int,
        mealSlot: LioV4MealSlot?,
        requiresPeanutCheck: Bool = false
    ) -> LioV4DiningProposalDraft {
        var calendar = Calendar(identifier: .gregorian)
        let shanghai = TimeZone(identifier: "Asia/Shanghai") ?? TimeZone(secondsFromGMT: 8 * 3600)!
        calendar.timeZone = shanghai

        let targetDate = calendar.date(byAdding: .day, value: dayOffset, to: referenceNow) ?? referenceNow
        let comps = calendar.dateComponents([.year, .month, .day], from: targetDate)
        let year = comps.year ?? 2026
        let month = comps.month ?? 1
        let day = comps.day ?? 1
        let iso = String(format: "%04d-%02d-%02d", year, month, day)

        let slotZH: String
        let slotEN: String
        switch mealSlot {
        case .breakfast:
            slotZH = "早餐"
            slotEN = "Breakfast"
        case .lunch:
            slotZH = "午餐"
            slotEN = "Lunch"
        case .dinner:
            slotZH = "晚餐"
            slotEN = "Dinner"
        case nil:
            slotZH = ""
            slotEN = ""
        }

        let monthNamesEN = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        let monthEN = (1...12).contains(month) ? monthNamesEN[month] : "\(month)"
        let absZH = slotZH.isEmpty ? "\(year)年\(month)月\(day)日" : "\(year)年\(month)月\(day)日 \(slotZH)"
        let absEN = slotEN.isEmpty ? "\(monthEN) \(day), \(year)" : "\(monthEN) \(day), \(year) · \(slotEN)"

        let branch = handle.branchLabel?.trimmingCharacters(in: .whitespacesAndNewlines)
        let resolvedBranch = (branch?.isEmpty == false) ? branch! : handle.venueName

        let unknownAllergen = requiresPeanutCheck || handle.requiresAllergenStaffCheck
        let checkLineZH: String? = unknownAllergen
            ? "您好，请问这些菜品以及烹调用油、酱料和锅具是否含有花生或可能接触花生？谢谢。"
            : nil

        return LioV4DiningProposalDraft(
            status: .proposed,
            journeyVersion: journeyVersion,
            venueId: handle.venueId,
            venueName: handle.venueName,
            branchLabel: resolvedBranch,
            menuVersion: handle.menuVersion,
            dishIDs: handle.dishes.map(\.dishId),
            dishNamesZH: handle.dishes.map(\.nameZH),
            chinaISODate: iso,
            chinaAbsoluteDateLabelZH: absZH,
            chinaAbsoluteDateLabelEN: absEN,
            mealSlot: mealSlot,
            needsMealTimeClarification: mealSlot == nil,
            fabricatedClockTime: nil, // Never fabricates "18:00"
            allergenMenuCannotConfirm: unknownAllergen,
            allergenStaffCheckChineseLine: checkLineZH,
            claimsBooked: false
        )
    }
}
