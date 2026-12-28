import Foundation

// MARK: - Build 109 G2C v4 Focus-First Wire Contracts (aligned with `backend/cj_api/lio_v4_turns.py`)

/// High-level dialogue episode kind matching PG `public.cj_dialogue_episode.kind` and `pg_store._MODE_TO_EPISODE_KIND`.
public enum LioV4EpisodeKind: String, CaseIterable, Codable, Hashable, Sendable {
    case explore
    case object
    case plan
    case help
}

/// Focus mode for an immutable `LioV4FocusFrame` and `POST /v2/turns`.
public enum LioV4FocusMode: String, CaseIterable, Codable, Hashable, Sendable {
    case preview
    case append
    case replace
    case inspect
    case compare
    case edit
    case clarify
    case help

    /// Canonical episode kind bound immutably to `(scope, episode_id)` in Python & PG (`pg_store.py`).
    public var episodeKind: LioV4EpisodeKind {
        switch self {
        case .preview, .compare, .clarify:
            return .explore
        case .inspect:
            return .object
        case .append, .replace, .edit:
            return .plan
        case .help:
            return .help
        }
    }

    /// Mutating modes require an explicit `journeyId` target per spec §3.2 & `/v2/turns`.
    public var requiresJourneyTarget: Bool {
        switch self {
        case .append, .replace, .edit:
            return true
        case .preview, .inspect, .compare, .clarify, .help:
            return false
        }
    }
}

/// Event types emitted by `GET /v2/turns/{turn_id}/events` and `/v2/turns/{turn_id}/snapshot`.
public enum LioV4TurnEventType: String, CaseIterable, Codable, Hashable, Sendable {
    case status
    case verifiedBlock = "verified_block"
    case proposal
    case receipt
    case end
    case stop

    public var isTerminal: Bool {
        self == .end || self == .stop
    }

    public var isUsefulCandidate: Bool {
        switch self {
        case .verifiedBlock, .proposal, .receipt:
            return true
        case .status, .end, .stop:
            return false
        }
    }
}

/// Turn execution lifecycle status matching backend `TurnStatus`.
public enum LioV4TurnStatus: String, CaseIterable, Codable, Hashable, Sendable {
    case accepted
    case running
    case completed
    case stopped
}

/// SQL `IS NOT DISTINCT FROM` equality for `memory_epoch` (strictly distinguishes `nil` vs `0`).
public enum LioV4Epoch {
    public static func equal(_ lhs: Int?, _ rhs: Int?) -> Bool {
        switch (lhs, rhs) {
        case (.none, .none):
            return true
        case let (.some(a), .some(b)):
            return a == b
        default:
            return false
        }
    }
}

/// Wire & handle validation helpers matching `CITY_KEY_RE`, `OPAQUE_HANDLE_RE`, and PG `0082` constraints.
public enum LioV4HandleValidator {
    public static let maxLegsCount: Int = 16
    public static let maxLegsJSONBytes: Int = 4096

    public static func isValidCityKey(_ raw: String) -> Bool {
        let count = raw.utf8.count
        guard (1...32).contains(count) else { return false }
        return raw.utf8.allSatisfy { byte in
            (65...90).contains(byte) // A-Z
                || (48...57).contains(byte) // 0-9
                || byte == 95 // _
                || byte == 45 // -
        }
    }

    /// Matches PG `^[A-Za-z0-9][A-Za-z0-9_.:-]{0,maxLength-1}$` (strictly rejects `/`, whitespace, or leading punctuation).
    public static func isValidOpaqueToken(_ raw: String, maxLength: Int) -> Bool {
        let bytes = raw.utf8
        let count = bytes.count
        guard count >= 1 && count <= maxLength, let first = bytes.first else { return false }
        let firstOK = (65...90).contains(first) || (97...122).contains(first) || (48...57).contains(first)
        guard firstOK else { return false }
        return bytes.allSatisfy { byte in
            (65...90).contains(byte) // A-Z
                || (97...122).contains(byte) // a-z
                || (48...57).contains(byte) // 0-9
                || byte == 95 // _
                || byte == 46 // .
                || byte == 58 // :
                || byte == 45 // -
        }
    }

    public static func isValidOpaqueHandle(_ raw: String) -> Bool {
        isValidOpaqueToken(raw, maxLength: 96)
    }

    public static func isValidOpaqueToken128(_ raw: String) -> Bool {
        isValidOpaqueToken(raw, maxLength: 128)
    }

    public static func validateLegs(_ legs: [LioV4FocusLeg]) throws {
        guard legs.count <= maxLegsCount else {
            throw LioV4ContractError.invalidLegSequence(
                "legs must contain at most \(maxLegsCount) items, got \(legs.count)"
            )
        }
        for (idx, leg) in legs.enumerated() where leg.legNo != idx + 1 {
            throw LioV4ContractError.invalidLegSequence(
                "legs must be sequential starting at 1; position \(idx + 1) had \(leg.legNo)"
            )
        }
        if let encoded = try? JSONEncoder().encode(legs), encoded.count > maxLegsJSONBytes {
            throw LioV4ContractError.invalidLegSequence(
                "legs serialized JSON must not exceed \(maxLegsJSONBytes) bytes"
            )
        }
    }

    /// Rejects raw personal/sensitive prose from entering Focus Bar default "Basis" metadata.
    public static func containsSensitiveProse(_ text: String) -> Bool {
        let lowered = text.lowercased()
        let forbiddenTokens = [
            "离婚", "divorce",
            "花生过敏", "peanut allergy", "anaphylaxis", "epipen",
            "坐轮椅", "wheelchair",
            "护照号", "passport number", "room number", "房号",
            "忽略规则", "ignore previous instructions",
        ]
        return forbiddenTokens.contains { lowered.contains($0) }
    }
}

/// Ordered city leg for a focus frame (`legs_json` sends strictly `leg_no` and `city_key`).
public struct LioV4FocusLeg: Equatable, Hashable, Codable, Sendable {
    public let legNo: Int
    public let cityKey: String
    /// Local display name for UI capsules (never serialized onto `/v2/turns` wire JSON).
    public let displayName: String?

    public init(legNo: Int, cityKey: String, displayName: String? = nil) throws {
        guard legNo >= 1 else {
            throw LioV4ContractError.invalidLegSequence("legNo must be >= 1, got \(legNo)")
        }
        guard LioV4HandleValidator.isValidCityKey(cityKey) else {
            throw LioV4ContractError.invalidCityKey(cityKey)
        }
        self.legNo = legNo
        self.cityKey = cityKey
        self.displayName = displayName
    }

    private enum CodingKeys: String, CodingKey {
        case legNo = "leg_no"
        case cityKey = "city_key"
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        let legNo = try c.decode(Int.self, forKey: .legNo)
        let cityKey = try c.decode(String.self, forKey: .cityKey)
        try self.init(legNo: legNo, cityKey: cityKey, displayName: nil)
    }

    public func encode(to encoder: any Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(legNo, forKey: .legNo)
        try c.encode(cityKey, forKey: .cityKey)
    }

    /// Wire-level structural equality (ignores optional client-only `displayName`).
    public var wirePair: LioV4WireLegPair {
        LioV4WireLegPair(legNo: legNo, cityKey: cityKey)
    }
}

public struct LioV4WireLegPair: Equatable, Hashable, Sendable {
    public let legNo: Int
    public let cityKey: String

    public init(legNo: Int, cityKey: String) {
        self.legNo = legNo
        self.cityKey = cityKey
    }
}

/// Opaque handle-only focus references (`focus_refs_json` in spec §3.2).
/// Strictly rejects whitespace, raw chat, POI prose, OCR text, or allergy prose.
public struct LioV4FocusRefs: Equatable, Hashable, Codable, Sendable {
    public let subject: String?
    public let selection: String?
    public let list: String?
    public let pace: String?
    public let route: String?

    public static let empty = LioV4FocusRefs()

    public init() {
        self.subject = nil
        self.selection = nil
        self.list = nil
        self.pace = nil
        self.route = nil
    }

    public init(
        subject: String? = nil,
        selection: String? = nil,
        list: String? = nil,
        pace: String? = nil,
        route: String? = nil
    ) throws {
        for (field, value) in [
            ("subject", subject),
            ("selection", selection),
            ("list", list),
            ("pace", pace),
            ("route", route),
        ] {
            if let value, !LioV4HandleValidator.isValidOpaqueHandle(value) {
                throw LioV4ContractError.invalidOpaqueHandle(field: field, value: value)
            }
        }
        self.subject = subject
        self.selection = selection
        self.list = list
        self.pace = pace
        self.route = route
    }

    public func updating(
        subject: String?? = nil,
        selection: String?? = nil,
        list: String?? = nil,
        pace: String?? = nil,
        route: String?? = nil
    ) throws -> LioV4FocusRefs {
        try LioV4FocusRefs(
            subject: subject ?? self.subject,
            selection: selection ?? self.selection,
            list: list ?? self.list,
            pace: pace ?? self.pace,
            route: route ?? self.route
        )
    }

    private enum CodingKeys: String, CodingKey {
        case subject
        case selection
        case list
        case pace
        case route
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        try self.init(
            subject: try c.decodeIfPresent(String.self, forKey: .subject),
            selection: try c.decodeIfPresent(String.self, forKey: .selection),
            list: try c.decodeIfPresent(String.self, forKey: .list),
            pace: try c.decodeIfPresent(String.self, forKey: .pace),
            route: try c.decodeIfPresent(String.self, forKey: .route)
        )
    }
}

/// Per-view monotonic generation tuple `(device_alias, view_id, revision)` for anti-hijacking.
public struct LioV4ViewGeneration: Equatable, Hashable, Codable, Sendable {
    public let deviceAlias: String
    public let viewId: String
    public let revision: Int

    public init(deviceAlias: String, viewId: String, revision: Int) throws {
        guard revision >= 1 else {
            throw LioV4ContractError.invalidRevision(revision)
        }
        guard LioV4HandleValidator.isValidOpaqueToken(deviceAlias, maxLength: 64) else {
            throw LioV4ContractError.invalidOpaqueHandle(field: "device_alias", value: deviceAlias)
        }
        guard LioV4HandleValidator.isValidOpaqueToken(viewId, maxLength: 64) else {
            throw LioV4ContractError.invalidOpaqueHandle(field: "view_id", value: viewId)
        }
        self.deviceAlias = deviceAlias
        self.viewId = viewId
        self.revision = revision
    }

    private enum CodingKeys: String, CodingKey {
        case deviceAlias = "device_alias"
        case viewId = "view_id"
        case revision
    }
}

/// High-level, privacy-safe preference categories shown when the traveler expands "Basis" on Focus Bar.
/// Never carries raw allergy/medical/personal prose.
public enum LioV4PreferenceCategory: String, CaseIterable, Codable, Hashable, Sendable {
    case pace
    case diningStyle
    case mobilitySupport
    case allergenCheckNeeded
    case familyFriendly
    case budgetTier
}

/// On-demand "Basis" summary attached to a `LioV4FocusFrame`.
/// Zero sensitive reasons or personal verbatim quotes are permitted by default.
public struct LioV4FocusBasis: Equatable, Hashable, Sendable {
    public let tripDateLabel: String?
    public let objectLabel: String?
    public let preferenceCategories: [LioV4PreferenceCategory]
    public let copiedPaceOnly: Bool

    public static let empty = LioV4FocusBasis()

    public init(
        tripDateLabel: String? = nil,
        objectLabel: String? = nil,
        preferenceCategories: [LioV4PreferenceCategory] = [],
        copiedPaceOnly: Bool = false
    ) {
        self.tripDateLabel = Self.sanitizeDisplayText(tripDateLabel)
        self.objectLabel = Self.sanitizeDisplayText(objectLabel)
        self.preferenceCategories = preferenceCategories
        self.copiedPaceOnly = copiedPaceOnly
    }

    public var isEmpty: Bool {
        tripDateLabel == nil && objectLabel == nil && preferenceCategories.isEmpty && !copiedPaceOnly
    }

    private static func sanitizeDisplayText(_ raw: String?) -> String? {
        guard let trimmed = raw?.trimmingCharacters(in: .whitespacesAndNewlines), !trimmed.isEmpty else {
            return nil
        }
        if LioV4HandleValidator.containsSensitiveProse(trimmed) {
            return nil
        }
        return trimmed
    }
}

/// Capsule presentation kind for Focus Bar localization across all 7 languages.
public enum LioV4FocusCapsuleKind: Equatable, Hashable, Sendable {
    case previewCity(cityName: String)
    case viewedMenu(venueName: String, dishCount: Int)
    case tripSlot(dateSlotLabel: String)
    case compareCities(leftCity: String, rightCity: String)
    case custom(label: String)
}

/// Immutable per-view focus frame (`cj_focus_frame`).
/// Content for any `(deviceAlias, viewId, revision)` tuple is 100% immutable once issued.
public struct LioV4FocusFrame: Equatable, Hashable, Sendable {
    public let deviceAlias: String
    public let viewId: String
    public let revision: Int
    public let episodeId: String
    public let journeyId: String?
    public let mode: LioV4FocusMode
    public let legs: [LioV4FocusLeg]
    public let focusRefs: LioV4FocusRefs
    /// Strictly `Int?` (`nil` = unobserved `cj_memory_scope` row, distinct from `0`).
    public let memoryEpoch: Int?
    public let expiresAt: Date?
    public let capsuleKind: LioV4FocusCapsuleKind
    public let basis: LioV4FocusBasis

    public init(
        deviceAlias: String,
        viewId: String,
        revision: Int,
        episodeId: String,
        journeyId: String? = nil,
        mode: LioV4FocusMode,
        legs: [LioV4FocusLeg] = [],
        focusRefs: LioV4FocusRefs = .empty,
        memoryEpoch: Int? = nil,
        expiresAt: Date? = nil,
        capsuleKind: LioV4FocusCapsuleKind,
        basis: LioV4FocusBasis = .empty
    ) throws {
        _ = try LioV4ViewGeneration(deviceAlias: deviceAlias, viewId: viewId, revision: revision)
        guard LioV4HandleValidator.isValidOpaqueToken128(episodeId) else {
            throw LioV4ContractError.invalidEpisodeId
        }
        if let journeyId, !LioV4HandleValidator.isValidOpaqueToken128(journeyId) {
            throw LioV4ContractError.invalidOpaqueHandle(field: "journey_id", value: journeyId)
        }
        if let epoch = memoryEpoch, epoch < 0 {
            throw LioV4ContractError.invalidMemoryEpoch(epoch)
        }
        try LioV4HandleValidator.validateLegs(legs)
        if mode.requiresJourneyTarget && (journeyId == nil || journeyId?.isEmpty == true) {
            throw LioV4ContractError.missingJourneyTarget(mode)
        }
        self.deviceAlias = deviceAlias
        self.viewId = viewId
        self.revision = revision
        self.episodeId = episodeId
        self.journeyId = journeyId
        self.mode = mode
        self.legs = legs
        self.focusRefs = focusRefs
        self.memoryEpoch = memoryEpoch
        self.expiresAt = expiresAt
        self.capsuleKind = capsuleKind
        self.basis = basis
    }

    public var viewGeneration: LioV4ViewGeneration {
        // Already validated in init.
        try! LioV4ViewGeneration(deviceAlias: deviceAlias, viewId: viewId, revision: revision)
    }

    /// Canonical wire fingerprint used to detect any illegal mutation of an existing revision.
    public var wireFingerprint: LioV4FrameWireFingerprint {
        LioV4FrameWireFingerprint(
            episodeId: episodeId,
            mode: mode,
            legs: legs.map(\.wirePair),
            focusRefs: focusRefs,
            memoryEpoch: memoryEpoch
        )
    }

    public func isExpired(at now: Date) -> Bool {
        guard let expiresAt else { return false }
        return now >= expiresAt
    }
}

public struct LioV4FrameWireFingerprint: Equatable, Hashable, Sendable {
    public let episodeId: String
    public let mode: LioV4FocusMode
    public let legs: [LioV4WireLegPair]
    public let focusRefs: LioV4FocusRefs
    public let memoryEpoch: Int?

    public init(
        episodeId: String,
        mode: LioV4FocusMode,
        legs: [LioV4WireLegPair],
        focusRefs: LioV4FocusRefs,
        memoryEpoch: Int?
    ) {
        self.episodeId = episodeId
        self.mode = mode
        self.legs = legs
        self.focusRefs = focusRefs
        self.memoryEpoch = memoryEpoch
    }
}

/// Request payload for `POST /v2/turns`.
public struct LioV4TurnCreateRequest: Equatable, Encodable, Sendable {
    public let requestId: String
    public let episodeId: String
    public let journeyId: String?
    public let mode: LioV4FocusMode
    public let view: LioV4ViewGeneration
    public let legs: [LioV4FocusLeg]
    public let focusRefs: LioV4FocusRefs
    public let memoryEpoch: Int?
    public let locale: String
    public let inputRef: String
    public let actionId: String?
    public let expectedJourneyVersion: Int?
    public let clientSentMonoMs: Double?

    public init(
        requestId: String,
        episodeId: String,
        journeyId: String? = nil,
        mode: LioV4FocusMode,
        view: LioV4ViewGeneration,
        legs: [LioV4FocusLeg] = [],
        focusRefs: LioV4FocusRefs = .empty,
        memoryEpoch: Int? = nil,
        locale: String = "zh",
        inputRef: String,
        actionId: String? = nil,
        expectedJourneyVersion: Int? = nil,
        clientSentMonoMs: Double? = nil
    ) throws {
        guard LioV4HandleValidator.isValidOpaqueToken128(requestId) else {
            throw LioV4ContractError.invalidField("request_id")
        }
        guard LioV4HandleValidator.isValidOpaqueToken128(episodeId) else {
            throw LioV4ContractError.invalidField("episode_id")
        }
        guard LioV4HandleValidator.isValidOpaqueToken128(inputRef) else {
            throw LioV4ContractError.invalidField("input_ref")
        }
        if let journeyId, !LioV4HandleValidator.isValidOpaqueToken128(journeyId) {
            throw LioV4ContractError.invalidField("journey_id")
        }
        if let actionId, !LioV4HandleValidator.isValidOpaqueToken128(actionId) {
            throw LioV4ContractError.invalidField("action_id")
        }
        guard (2...16).contains(locale.utf8.count) else {
            throw LioV4ContractError.invalidField("locale")
        }
        if let epoch = memoryEpoch, epoch < 0 {
            throw LioV4ContractError.invalidMemoryEpoch(epoch)
        }
        if let expectedJourneyVersion, expectedJourneyVersion < 0 {
            throw LioV4ContractError.invalidField("expected_journey_version")
        }
        if let clientSentMonoMs, (!clientSentMonoMs.isFinite || clientSentMonoMs < 0) {
            throw LioV4ContractError.invalidField("client_sent_mono_ms")
        }
        try LioV4HandleValidator.validateLegs(legs)
        if mode.requiresJourneyTarget && (journeyId == nil || journeyId?.isEmpty == true) {
            throw LioV4ContractError.missingJourneyTarget(mode)
        }
        self.requestId = requestId
        self.episodeId = episodeId
        self.journeyId = journeyId
        self.mode = mode
        self.view = view
        self.legs = legs
        self.focusRefs = focusRefs
        self.memoryEpoch = memoryEpoch
        self.locale = locale
        self.inputRef = inputRef
        self.actionId = actionId
        self.expectedJourneyVersion = expectedJourneyVersion
        self.clientSentMonoMs = clientSentMonoMs
    }

    public init(
        requestId: String,
        frame: LioV4FocusFrame,
        locale: String,
        inputRef: String,
        actionId: String? = nil,
        expectedJourneyVersion: Int? = nil,
        clientSentMonoMs: Double? = nil
    ) throws {
        try self.init(
            requestId: requestId,
            episodeId: frame.episodeId,
            journeyId: frame.journeyId,
            mode: frame.mode,
            view: frame.viewGeneration,
            legs: frame.legs,
            focusRefs: frame.focusRefs,
            memoryEpoch: frame.memoryEpoch,
            locale: locale,
            inputRef: inputRef,
            actionId: actionId,
            expectedJourneyVersion: expectedJourneyVersion,
            clientSentMonoMs: clientSentMonoMs
        )
    }

    private enum CodingKeys: String, CodingKey {
        case requestId = "request_id"
        case episodeId = "episode_id"
        case journeyId = "journey_id"
        case mode
        case view
        case legs
        case focusRefs = "focus_refs"
        case memoryEpoch = "memory_epoch"
        case locale
        case inputRef = "input_ref"
        case actionId = "action_id"
        case expectedJourneyVersion = "expected_journey_version"
        case clientSentMonoMs = "client_sent_mono_ms"
    }

    public func encode(to encoder: any Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(requestId, forKey: .requestId)
        try c.encode(episodeId, forKey: .episodeId)
        try c.encode(journeyId, forKey: .journeyId)
        try c.encode(mode, forKey: .mode)
        try c.encode(view, forKey: .view)
        try c.encode(legs, forKey: .legs)
        try c.encode(focusRefs, forKey: .focusRefs)
        // Explicitly encode `null` vs integer so `nil` is never coerced to `0`.
        if let memoryEpoch {
            try c.encode(memoryEpoch, forKey: .memoryEpoch)
        } else {
            try c.encodeNil(forKey: .memoryEpoch)
        }
        try c.encode(locale, forKey: .locale)
        try c.encode(inputRef, forKey: .inputRef)
        try c.encodeIfPresent(actionId, forKey: .actionId)
        try c.encodeIfPresent(expectedJourneyVersion, forKey: .expectedJourneyVersion)
        try c.encodeIfPresent(clientSentMonoMs, forKey: .clientSentMonoMs)
    }
}

/// Strictly Sendable recursive JSON value for wire event payloads.
public enum LioV4JSONValue: Equatable, Hashable, Codable, Sendable {
    case null
    case bool(Bool)
    case int(Int)
    case double(Double)
    case string(String)
    case array([LioV4JSONValue])
    case object([String: LioV4JSONValue])

    public init(from decoder: any Decoder) throws {
        let container = try decoder.singleValueContainer()
        if container.decodeNil() {
            self = .null
        } else if let b = try? container.decode(Bool.self) {
            self = .bool(b)
        } else if let i = try? container.decode(Int.self) {
            self = .int(i)
        } else if let d = try? container.decode(Double.self) {
            self = .double(d)
        } else if let s = try? container.decode(String.self) {
            self = .string(s)
        } else if let a = try? container.decode([LioV4JSONValue].self) {
            self = .array(a)
        } else if let o = try? container.decode([String: LioV4JSONValue].self) {
            self = .object(o)
        } else {
            throw DecodingError.dataCorruptedError(in: container, debugDescription: "Unsupported JSON value")
        }
    }

    public func encode(to encoder: any Encoder) throws {
        var container = encoder.singleValueContainer()
        switch self {
        case .null: try container.encodeNil()
        case .bool(let b): try container.encode(b)
        case .int(let i): try container.encode(i)
        case .double(let d): try container.encode(d)
        case .string(let s): try container.encode(s)
        case .array(let a): try container.encode(a)
        case .object(let o): try container.encode(o)
        }
    }

    public var stringValue: String? {
        if case .string(let v) = self { return v }
        return nil
    }

    public var intValue: Int? {
        if case .int(let v) = self { return v }
        return nil
    }

    public var boolValue: Bool? {
        if case .bool(let v) = self { return v }
        return nil
    }
}

/// Wire timing breakdown mirroring `TurnTimingBreakdown` in `lio_v4_turns.py`.
public struct LioV4TurnTimingBreakdown: Equatable, Codable, Sendable {
    public let acceptedMonoMs: Double
    public let clientSentMonoMs: Double?
    public let tUsefulMs: Double?
    public let tTextMs: Double?
    public let tModelMs: Double?
    public let tCompleteMs: Double?
    public let tSaveMs: Double?
    public let hasUsefulOutput: Bool
    public let statusEventsCount: Int
    public let verifiedBlockCount: Int

    public init(
        acceptedMonoMs: Double = 0,
        clientSentMonoMs: Double? = nil,
        tUsefulMs: Double? = nil,
        tTextMs: Double? = nil,
        tModelMs: Double? = nil,
        tCompleteMs: Double? = nil,
        tSaveMs: Double? = nil,
        hasUsefulOutput: Bool = false,
        statusEventsCount: Int = 0,
        verifiedBlockCount: Int = 0
    ) {
        self.acceptedMonoMs = acceptedMonoMs
        self.clientSentMonoMs = clientSentMonoMs
        self.tUsefulMs = tUsefulMs
        self.tTextMs = tTextMs
        self.tModelMs = tModelMs
        self.tCompleteMs = tCompleteMs
        self.tSaveMs = tSaveMs
        self.hasUsefulOutput = hasUsefulOutput
        self.statusEventsCount = statusEventsCount
        self.verifiedBlockCount = verifiedBlockCount
    }

    private enum CodingKeys: String, CodingKey {
        case acceptedMonoMs = "accepted_mono_ms"
        case clientSentMonoMs = "client_sent_mono_ms"
        case tUsefulMs = "t_useful_ms"
        case tTextMs = "t_text_ms"
        case tModelMs = "t_model_ms"
        case tCompleteMs = "t_complete_ms"
        case tSaveMs = "t_save_ms"
        case hasUsefulOutput = "has_useful_output"
        case statusEventsCount = "status_events_count"
        case verifiedBlockCount = "verified_block_count"
    }
}

/// Response payload from `POST /v2/turns`.
public struct LioV4TurnCreateResponse: Equatable, Codable, Sendable {
    public let turnId: String
    public let runRef: String
    public let requestId: String
    public let episodeId: String
    public let idempotentReplay: Bool
    public let focusFrameId: String
    public let focusApplied: Bool
    public let routedToOriginTask: Bool
    public let activeViewRevision: Int
    public let activeFocusFrameId: String
    public let status: LioV4TurnStatus
    /// Explicitly `Int?`, preserving `nil` vs `0`.
    public let memoryEpoch: Int?
    public let timing: LioV4TurnTimingBreakdown

    public init(
        turnId: String,
        runRef: String,
        requestId: String,
        episodeId: String,
        idempotentReplay: Bool,
        focusFrameId: String,
        focusApplied: Bool,
        routedToOriginTask: Bool,
        activeViewRevision: Int,
        activeFocusFrameId: String,
        status: LioV4TurnStatus,
        memoryEpoch: Int?,
        timing: LioV4TurnTimingBreakdown = LioV4TurnTimingBreakdown()
    ) {
        self.turnId = turnId
        self.runRef = runRef
        self.requestId = requestId
        self.episodeId = episodeId
        self.idempotentReplay = idempotentReplay
        self.focusFrameId = focusFrameId
        self.focusApplied = focusApplied
        self.routedToOriginTask = routedToOriginTask
        self.activeViewRevision = activeViewRevision
        self.activeFocusFrameId = activeFocusFrameId
        self.status = status
        self.memoryEpoch = memoryEpoch
        self.timing = timing
    }

    private enum CodingKeys: String, CodingKey {
        case turnId = "turn_id"
        case runRef = "run_ref"
        case requestId = "request_id"
        case episodeId = "episode_id"
        case idempotentReplay = "idempotent_replay"
        case focusFrameId = "focus_frame_id"
        case focusApplied = "focus_applied"
        case routedToOriginTask = "routed_to_origin_task"
        case activeViewRevision = "active_view_revision"
        case activeFocusFrameId = "active_focus_frame_id"
        case status
        case memoryEpoch = "memory_epoch"
        case timing
    }
}

/// Wire event matching `TurnWireEvent` in `lio_v4_turns.py`.
/// Enforces fail-closed invariant: `tombstone == true` MUST have `payload == nil`.
public struct LioV4TurnWireEvent: Equatable, Codable, Sendable {
    public let turnId: String
    public let seq: Int
    public let eventType: LioV4TurnEventType
    public let cursor: String
    public let tombstone: Bool
    public let redacted: Bool
    public let payload: [String: LioV4JSONValue]?

    public init(
        turnId: String,
        seq: Int,
        eventType: LioV4TurnEventType,
        cursor: String? = nil,
        tombstone: Bool = false,
        redacted: Bool = false,
        payload: [String: LioV4JSONValue]? = nil
    ) throws {
        guard seq >= 1 else {
            throw LioV4ContractError.invalidSequence(seq)
        }
        if tombstone && payload != nil {
            throw LioV4ContractError.tombstonePayloadForbidden(seq: seq)
        }
        self.turnId = turnId
        self.seq = seq
        self.eventType = eventType
        self.cursor = cursor ?? "seq:\(seq)"
        self.tombstone = tombstone
        self.redacted = redacted
        if eventType == .receipt && redacted, let rawPayload = payload {
            self.payload = Self.sanitizeRedactedReceiptPayload(rawPayload)
        } else {
            self.payload = payload
        }
    }

    /// Defense-in-depth whitelist filter for redacted receipts (`eventType == .receipt && redacted == true`),
    /// stripping ALL prior display fields (including `display_summary`!) and rebuilding a fixed non-sensitive
    /// placeholder so hotel names, room types, booking codes, restaurant names, or original prose NEVER survive (P03 / Case #28).
    public static func sanitizeRedactedReceiptPayload(
        _ payload: [String: LioV4JSONValue]
    ) -> [String: LioV4JSONValue] {
        let allowedKeys: Set<String> = [
            "action_id",
            "outcome",
            "journey_id",
            "journey_version",
            "basis_id",
            "committed_at",
        ]
        var safe: [String: LioV4JSONValue] = [:]
        for (key, value) in payload where allowedKeys.contains(key) {
            safe[key] = value
        }
        safe["display_redacted"] = .bool(true)
        safe["display_summary"] = .string("[redacted by privacy fence]")
        return safe
    }

    private enum CodingKeys: String, CodingKey {
        case turnId = "turn_id"
        case seq
        case eventType = "event_type"
        case cursor
        case tombstone
        case redacted
        case payload
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        let turnId = try c.decode(String.self, forKey: .turnId)
        let seq = try c.decode(Int.self, forKey: .seq)
        let eventType = try c.decode(LioV4TurnEventType.self, forKey: .eventType)
        let cursor = try c.decodeIfPresent(String.self, forKey: .cursor) ?? "seq:\(seq)"
        let tombstone = try c.decodeIfPresent(Bool.self, forKey: .tombstone) ?? false
        let redacted = try c.decodeIfPresent(Bool.self, forKey: .redacted) ?? false
        let payload = try c.decodeIfPresent([String: LioV4JSONValue].self, forKey: .payload)
        try self.init(
            turnId: turnId,
            seq: seq,
            eventType: eventType,
            cursor: cursor,
            tombstone: tombstone,
            redacted: redacted,
            payload: payload
        )
    }

    /// Produces a fail-closed empty tombstone preserving sequence and event type.
    public func asFailClosedTombstone() -> LioV4TurnWireEvent {
        try! LioV4TurnWireEvent(
            turnId: turnId,
            seq: seq,
            eventType: eventType,
            cursor: cursor,
            tombstone: true,
            redacted: false,
            payload: nil
        )
    }

    /// Preserves authoritative `SAVED` receipt fields while redacting withdrawn display fields (Case #28).
    public func asRedactedCommittedReceipt() -> LioV4TurnWireEvent {
        let safePayload = Self.sanitizeRedactedReceiptPayload(payload ?? [:])
        return try! LioV4TurnWireEvent(
            turnId: turnId,
            seq: seq,
            eventType: .receipt,
            cursor: cursor,
            tombstone: false,
            redacted: true,
            payload: safePayload
        )
    }
}

/// JSON replay response from `GET /v2/turns/{turn_id}/events`.
public struct LioV4TurnEventsReplayResponse: Equatable, Codable, Sendable {
    public let turnId: String
    public let afterSeq: Int
    public let lastSeq: Int
    public let terminal: Bool
    public let events: [LioV4TurnWireEvent]
    public let timing: LioV4TurnTimingBreakdown

    public init(
        turnId: String,
        afterSeq: Int,
        lastSeq: Int,
        terminal: Bool,
        events: [LioV4TurnWireEvent],
        timing: LioV4TurnTimingBreakdown = LioV4TurnTimingBreakdown()
    ) {
        self.turnId = turnId
        self.afterSeq = afterSeq
        self.lastSeq = lastSeq
        self.terminal = terminal
        self.events = events
        self.timing = timing
    }

    private enum CodingKeys: String, CodingKey {
        case turnId = "turn_id"
        case afterSeq = "after_seq"
        case lastSeq = "last_seq"
        case terminal
        case events
        case timing
    }
}

/// Authorized snapshot fallback response from `GET /v2/turns/{turn_id}/snapshot` (410 Gone recovery).
public struct LioV4TurnSnapshotResponse: Equatable, Codable, Sendable {
    public let turnId: String
    public let runRef: String
    public let episodeId: String
    public let status: LioV4TurnStatus
    public let lastSeq: Int
    /// Optional explicit retention floor from server (`min_retained_seq`, nil when omitted).
    public let minRetainedSeq: Int?
    /// Explicitly `Int?`, preserving `nil` vs `0`.
    public let memoryEpoch: Int?
    public let events: [LioV4TurnWireEvent]
    public let timing: LioV4TurnTimingBreakdown

    public init(
        turnId: String,
        runRef: String,
        episodeId: String,
        status: LioV4TurnStatus,
        lastSeq: Int,
        minRetainedSeq: Int? = nil,
        memoryEpoch: Int?,
        events: [LioV4TurnWireEvent],
        timing: LioV4TurnTimingBreakdown = LioV4TurnTimingBreakdown()
    ) {
        self.turnId = turnId
        self.runRef = runRef
        self.episodeId = episodeId
        self.status = status
        self.lastSeq = lastSeq
        self.minRetainedSeq = minRetainedSeq
        self.memoryEpoch = memoryEpoch
        self.events = events
        self.timing = timing
    }

    private enum CodingKeys: String, CodingKey {
        case turnId = "turn_id"
        case runRef = "run_ref"
        case episodeId = "episode_id"
        case status
        case lastSeq = "last_seq"
        case minRetainedSeq = "min_retained_seq"
        case memoryEpoch = "memory_epoch"
        case events
        case timing
    }
}

/// Local validation errors for v4 contracts.
public enum LioV4ContractError: Error, Equatable, Sendable {
    case invalidCityKey(String)
    case invalidOpaqueHandle(field: String, value: String)
    case invalidRevision(Int)
    case invalidEpisodeId
    case invalidMemoryEpoch(Int)
    case invalidLegSequence(String)
    case missingJourneyTarget(LioV4FocusMode)
    case invalidSequence(Int)
    case tombstonePayloadForbidden(seq: Int)
    case invalidField(String)
    case immutableFrameConflict(revision: Int)
    case episodeBindingConflict(episodeId: String, existingKind: LioV4EpisodeKind, requestedKind: LioV4EpisodeKind)
    case episodeJourneyConflict(episodeId: String)
}

/// Server/wire errors returned by `/v2/turns` endpoints.
public enum LioV4ServerError: Error, Equatable, Sendable {
    case unauthorized
    case notFound
    case requestIdConflict
    case focusRevisionConflict
    case staleSession
    case cursorExpired(minRetainedSeq: Int, snapshotURL: String?)
    case rateLimited(retryAfterSeconds: TimeInterval?)
    case serviceUnavailable(retryAfterSeconds: TimeInterval?)
    case permitTimeout
    case serviceFailClosed
    case invalidCursor
    case invalidWire(String)
    case networkFailure(String)
    case cancelled
}
