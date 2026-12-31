import Foundation

// MARK: - Feature Gate (Reuses Existing Default-Off VoiceLens Flags; Zero New Info.plist Keys)

/// Fail-closed Call Lio feature gate reusing PR #3770's already-registered `G2CVoiceLens2Enabled`
/// and `G2CVoiceRealtime2Enabled` Info.plist switches so release & server-switch tests remain zero-conflict.
public enum LioCallLioFeature {
    public static func isEnabled(
        infoValue: Any? = Bundle.main.object(forInfoDictionaryKey: LioVoiceLensFeature.masterInfoKey),
        realtimeSubFlagValue: Any? = Bundle.main.object(forInfoDictionaryKey: LioVoiceLensFeature.voiceRealtimeInfoKey),
        envValue: String? = ProcessInfo.processInfo.environment[LioVoiceLensFeature.masterSwitchKey],
        launchArguments: [String] = ProcessInfo.processInfo.arguments
    ) -> Bool {
        #if DEBUG
        if launchArguments.contains("--lio-call-lio-preview") {
            return true
        }
        #endif
        let master = LioVoiceLensFeature.isEnabled(
            infoValue: infoValue,
            envValue: envValue,
            launchArguments: launchArguments
        )
        return LioVoiceLensFeature.isVoiceRealtime2Enabled(
            masterEnabled: master,
            subFlagValue: realtimeSubFlagValue
        )
    }

    public static var isEnabledInBuild: Bool {
        isEnabled()
    }
}

// MARK: - Three-Stage Morphing, 4-State Bust & Core Domain Models

/// Three-stage smooth morphing presentation state machine for Call Lio.
public enum LioCallLioPresentationStage: String, CaseIterable, Equatable, Hashable, Sendable {
    /// Stage 1: Fullscreen half-body dynamic Lio bust stage.
    case fullStage = "full_stage"
    /// Stage 2: 35% top compact Lio + 65% bottom interactive card drawer.
    case cardDrawer = "card_drawer"
    /// Stage 3: Cross-tab top floating breathing capsule + Live Activity / Dynamic Island.
    case floatingCapsule = "floating_capsule"
    /// Call terminated; single collapsible summary card settles into the chat stream.
    case ended = "ended"

    public var isCallActive: Bool {
        self != .ended
    }
}

/// Four live states rendered by `lio-bust-v2` on Stage 1 and Stage 2.
public enum LioCallLioAvatarState: String, CaseIterable, Equatable, Hashable, Sendable {
    case listening
    case thinking
    case speaking
    case awaitingConfirmation

    /// Maps cleanly onto bundled `LioMotion` half-body bust still resources.
    public var bustStillResourceName: String {
        switch self {
        case .listening: "lio-listening-still"
        case .thinking: "lio-thinking-still"
        case .speaking: "lio-speaking-still"
        case .awaitingConfirmation: "lio-searching-still"
        }
    }

    public var bustStillURL: URL? {
        Bundle.module.url(forResource: bustStillResourceName, withExtension: "png", subdirectory: "LioMotion")
    }

    public func label(_ language: LioLanguage) -> String {
        switch self {
        case .listening: LioCallLioCopy.avatarListening.text(language)
        case .thinking: LioCallLioCopy.avatarThinking.text(language)
        case .speaking: LioCallLioCopy.avatarSpeaking.text(language)
        case .awaitingConfirmation: LioCallLioCopy.avatarAwaitingConfirmation.text(language)
        }
    }
}

/// Hardware audio output route (strictly standard `AVAudioSession`, zero VoIP telephony kits).
public enum LioCallLioAudioRoute: String, CaseIterable, Equatable, Hashable, Sendable {
    case speaker
    case earpiece
    case bluetooth

    public var nextCycle: LioCallLioAudioRoute {
        switch self {
        case .speaker: .earpiece
        case .earpiece: .bluetooth
        case .bluetooth: .speaker
        }
    }

    public var symbolName: String {
        switch self {
        case .speaker: "speaker.wave.2.fill"
        case .earpiece: "ear.and.waveform"
        case .bluetooth: "airpodspro"
        }
    }

    public func label(_ language: LioLanguage) -> String {
        switch self {
        case .speaker: LioCallLioCopy.routeSpeaker.text(language)
        case .earpiece: LioCallLioCopy.routeEarpiece.text(language)
        case .bluetooth: LioCallLioCopy.routeBluetooth.text(language)
        }
    }
}

/// Pickup strategy: default hands-free full-duplex (`semantic_vad`) with 1-tap switch to Hold-to-Talk.
public enum LioCallLioPickupMode: String, CaseIterable, Equatable, Hashable, Sendable {
    case handsFreeDuplex = "semantic_vad"
    case holdToTalk = "hold_to_talk"
}

/// Three-track execution engine aligned with Build 115 backend control plane.
public enum LioCallLioTrack: String, CaseIterable, Equatable, Hashable, Sendable {
    case qwenAudio4Live = "qwen-audio-4-live"
    case geminiLive1 = "gemini-live-1"
    case onDeviceOffline = "ios_on_device"

    public var isZeroCostOnDevice: Bool { self == .onDeviceOffline }

    public func label(_ language: LioLanguage) -> String {
        switch self {
        case .qwenAudio4Live: LioCallLioCopy.trackQwenLabel.text(language)
        case .geminiLive1: LioCallLioCopy.trackGeminiLabel.text(language)
        case .onDeviceOffline: LioCallLioCopy.trackOfflineLabel.text(language)
        }
    }
}

/// Billing & anti-burn state reflecting active rate, 30s half-rate standby, tool/reconnect pause, or 0 balance.
public enum LioCallLioBillingState: String, Equatable, Hashable, Sendable {
    case active
    case halfRateStandby
    case pausedForToolOrReconnect
    case exhausted
}

public enum LioCallLioEndReason: String, Equatable, Hashable, Sendable {
    case userHangup = "user_hangup"
    case silence60sAutoHangup = "silence_60s_auto_hangup"
    case balanceExhausted = "balance_exhausted"
    case networkDropped = "network_dropped"
    case error = "error"
}

// MARK: - 15-City Audio Guide Interrupt Handoff Context

/// Context attached when the traveler taps "Ask Lio" from the 15-city GPS Audio Guide.
public struct LioCallLioAudioGuideContext: Equatable, Hashable, Sendable {
    public let tourID: String
    public let waypointID: String
    public let placeID: String
    public let city: LioAudioGuideCity
    public let tourTitle: String
    public let waypointTitle: String
    public let wasPlayingBeforeCall: Bool

    public init(
        tourID: String,
        waypointID: String,
        placeID: String,
        city: LioAudioGuideCity,
        tourTitle: String,
        waypointTitle: String,
        wasPlayingBeforeCall: Bool
    ) {
        self.tourID = tourID
        self.waypointID = waypointID
        self.placeID = placeID
        self.city = city
        self.tourTitle = tourTitle
        self.waypointTitle = waypointTitle
        self.wasPlayingBeforeCall = wasPlayingBeforeCall
    }
}

// MARK: - Voice Minutes Wallet (Priority Debit: Free -> Pass -> Top-Up)

/// Deterministic local mirror of the Postgres `cj_voice_wallets` balance buckets.
/// Priority order matches Migration `0088`: `free_trial` -> `trip_pass_grant` -> `iap_topup`.
public struct LioCallLioWalletSnapshot: Equatable, Hashable, Sendable {
    /// Stored in half-second ticks (`1 second = 2 ticks`) so 0.5x half-rate standby is exact without float drift.
    public private(set) var freeHalfSeconds: Int
    public private(set) var passHalfSeconds: Int
    public private(set) var topupHalfSeconds: Int

    public init(
        freeSeconds: Int = 300,
        passSeconds: Int = 0,
        topupSeconds: Int = 0
    ) {
        self.freeHalfSeconds = max(0, freeSeconds) * 2
        self.passHalfSeconds = max(0, passSeconds) * 2
        self.topupHalfSeconds = max(0, topupSeconds) * 2
    }

    public var freeSecondsRemaining: Int { (freeHalfSeconds + 1) / 2 }
    public var passSecondsRemaining: Int { (passHalfSeconds + 1) / 2 }
    public var topupSecondsRemaining: Int { (topupHalfSeconds + 1) / 2 }
    public var totalHalfSecondsRemaining: Int { freeHalfSeconds + passHalfSeconds + topupHalfSeconds }
    public var totalRemainingSeconds: Int { (totalHalfSecondsRemaining + 1) / 2 }
    public var isExhausted: Bool { totalHalfSecondsRemaining <= 0 }

    /// Formats remaining seconds as `MM:SS` (e.g. `58:40` or `120:00`) using pure integer math (zero formatters).
    public var formattedRemainingClock: String {
        Self.formatClock(seconds: totalRemainingSeconds)
    }

    public static func formatClock(seconds: Int) -> String {
        let clamped = max(0, seconds)
        let mins = clamped / 60
        let secs = clamped % 60
        let minPart = mins < 10 ? "0\(mins)" : "\(mins)"
        let secPart = secs < 10 ? "0\(secs)" : "\(secs)"
        return "\(minPart):\(secPart)"
    }

    /// Deducts half-second ticks (`2` = 1s active call, `1` = 1s half-rate standby) in strict priority order.
    @discardableResult
    public mutating func deduct(halfSeconds: Int) -> Int {
        var remaining = max(0, halfSeconds)
        var consumed = 0
        if remaining > 0 && freeHalfSeconds > 0 {
            let take = min(remaining, freeHalfSeconds)
            freeHalfSeconds -= take
            remaining -= take
            consumed += take
        }
        if remaining > 0 && passHalfSeconds > 0 {
            let take = min(remaining, passHalfSeconds)
            passHalfSeconds -= take
            remaining -= take
            consumed += take
        }
        if remaining > 0 && topupHalfSeconds > 0 {
            let take = min(remaining, topupHalfSeconds)
            topupHalfSeconds -= take
            remaining -= take
            consumed += take
        }
        return consumed
    }

    public mutating func creditTopUp(seconds: Int) {
        guard seconds > 0 else { return }
        topupHalfSeconds += seconds * 2
    }

    public mutating func syncServerTotalRemainingSeconds(_ serverTotalSeconds: Int) {
        let targetHalf = max(0, serverTotalSeconds) * 2
        let current = totalHalfSecondsRemaining
        if targetHalf < current {
            _ = deduct(halfSeconds: current - targetHalf)
        } else if targetHalf > current {
            topupHalfSeconds += (targetHalf - current)
        }
    }
}

// MARK: - Captions & Stage 2 Visual Cards

public struct LioCallLioCaptionLine: Identifiable, Equatable, Hashable, Sendable {
    public let id: UUID
    public let speakerIsUser: Bool
    public let text: String
    public let isFinal: Bool
    public let timestamp: Date

    public init(
        id: UUID = UUID(),
        speakerIsUser: Bool,
        text: String,
        isFinal: Bool = true,
        timestamp: Date = .now
    ) {
        self.id = id
        self.speakerIsUser = speakerIsUser
        self.text = text
        self.isFinal = isFinal
        self.timestamp = timestamp
    }
}

public enum LioCallLioTripDraftStatus: String, Equatable, Hashable, Sendable {
    case pendingConfirmation = "pending_confirmation"
    case confirmed = "confirmed"
    case discarded = "discarded"
}

public enum LioCallLioShowCardCategory: String, Equatable, Hashable, Sendable {
    case allergy
    case taxi
    case dining
    case general
}

/// Interactive visual blocks pushed by Harness v4 tools to trigger Stage 2 smooth card drawer.
public enum LioCallLioVisualCard: Identifiable, Equatable, Hashable, Sendable {
    case officialKnowledge(
        id: String,
        title: String,
        summary: String,
        sourceLabel: String,
        officialURL: URL?
    )
    case attractionTicket(
        id: String,
        venueName: String,
        releaseWindow: String,
        officialOnlyNote: String,
        officialURL: URL?
    )
    case showCard(
        id: String,
        category: LioCallLioShowCardCategory,
        chineseMain: String,
        pinyinOrDetail: String,
        localizedMeaning: String,
        cautionNote: String?
    )
    case tripDraft(
        id: String,
        draftID: String,
        summary: String,
        changes: [String],
        status: LioCallLioTripDraftStatus
    )

    public var id: String {
        switch self {
        case .officialKnowledge(let id, _, _, _, _): id
        case .attractionTicket(let id, _, _, _, _): id
        case .showCard(let id, _, _, _, _, _): id
        case .tripDraft(let id, _, _, _, _): id
        }
    }

    public var isPendingTripDraft: Bool {
        if case .tripDraft(_, _, _, _, let status) = self {
            return status == .pendingConfirmation
        }
        return false
    }

    /// Returns a copy with updated confirmation status for `.tripDraft`; unchanged for other card kinds.
    public func updatingTripDraftStatus(_ nextStatus: LioCallLioTripDraftStatus) -> LioCallLioVisualCard {
        guard case let .tripDraft(id, draftID, summary, changes, _) = self else { return self }
        return .tripDraft(id: id, draftID: draftID, summary: summary, changes: changes, status: nextStatus)
    }
}

public struct LioCallLioOfficialCardLink: Identifiable, Equatable, Hashable, Sendable {
    public let id: String
    public let title: String
    public let url: URL?

    public init(id: String, title: String, url: URL?) {
        self.id = id
        self.title = title
        self.url = url
    }
}

/// Single collapsible post-call summary card dropped into the Lio chat stream on hangup.
/// Strictly carries ZERO raw user audio files, buffers, or local recording paths.
public struct LioCallLioSummaryRecord: Identifiable, Equatable, Hashable, Sendable {
    public let id: UUID
    public let sessionID: String
    public let durationSeconds: Int
    public let activeSeconds: Int
    public let standbySeconds: Int
    public let endedAt: Date
    public let endReason: LioCallLioEndReason
    public let track: LioCallLioTrack
    public let confirmedChanges: [String]
    public let linkedOfficialCards: [LioCallLioOfficialCardLink]
    public let transcriptLines: [LioCallLioCaptionLine]
    public let audioGuideContext: LioCallLioAudioGuideContext?
    /// Explicit invariant: raw user voice recordings are NEVER persisted to disk.
    public let rawAudioStored: Bool

    public init(
        id: UUID = UUID(),
        sessionID: String,
        durationSeconds: Int,
        activeSeconds: Int,
        standbySeconds: Int,
        endedAt: Date = .now,
        endReason: LioCallLioEndReason,
        track: LioCallLioTrack,
        confirmedChanges: [String],
        linkedOfficialCards: [LioCallLioOfficialCardLink],
        transcriptLines: [LioCallLioCaptionLine],
        audioGuideContext: LioCallLioAudioGuideContext? = nil
    ) {
        self.id = id
        self.sessionID = sessionID
        self.durationSeconds = max(0, durationSeconds)
        self.activeSeconds = max(0, activeSeconds)
        self.standbySeconds = max(0, standbySeconds)
        self.endedAt = endedAt
        self.endReason = endReason
        self.track = track
        self.confirmedChanges = confirmedChanges
        self.linkedOfficialCards = linkedOfficialCards
        self.transcriptLines = transcriptLines
        self.audioGuideContext = audioGuideContext
        self.rawAudioStored = false
    }

    public var formattedDuration: String {
        LioCallLioWalletSnapshot.formatClock(seconds: durationSeconds)
    }
}

// MARK: - Compliance Guardrails (Apple 2.5.4 / 3.1.1 / 5.1.1 / ADR-0018 / ADR-0020)

public enum LioCallLioCompliance {
    /// Strict official-only attraction ticket URL whitelist (ADR-0018: zero third-party agency or unverified domains).
    public static func isOfficialTicketURL(_ url: URL?) -> Bool {
        guard let url else { return false }
        return LioAudioGuideCompliance.isOfficialTicketURLCompliant(url)
    }

    /// Strict HTTPS official knowledge link validator (fail-closed):
    /// accepts ADR-0018 verified official venue hosts plus trusted government / railway / Go2China official domains,
    /// rejecting userinfo, non-HTTPS, custom ports, non-ASCII hosts, steering/OTA terms, and unverified third-party domains.
    public static func isSafeOfficialURL(_ url: URL?) -> Bool {
        guard let url else { return false }
        if LioAudioGuideCompliance.isOfficialTicketURLCompliant(url) {
            return true
        }
        let raw = url.absoluteString
        guard !raw.isEmpty,
              !raw.contains("\\"),
              !raw.unicodeScalars.contains(where: { $0.properties.generalCategory == .format }),
              let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
              components.scheme?.lowercased() == "https",
              let host = components.host?.lowercased(),
              !host.isEmpty,
              host.allSatisfy(\.isASCII),
              components.user == nil,
              components.password == nil,
              components.port == nil else {
            return false
        }
        if let afterScheme = raw.components(separatedBy: "://").dropFirst().first {
            let authority = afterScheme.split(separator: "/", maxSplits: 1, omittingEmptySubsequences: false).first ?? ""
            if authority.contains("@") || authority.lowercased() != host {
                return false
            }
        }
        guard !LioAudioGuideCompliance.containsForbiddenTicketOrOTA(raw),
              !LioAudioGuideCompliance.containsForbiddenSteering(raw) else {
            return false
        }
        let trustedSuffixes = [".gov.cn", ".org.cn", ".12306.cn", ".go2china.space"]
        let trustedExactHosts: Set<String> = ["12306.cn", "www.12306.cn", "go2china.space", "www.go2china.space"]
        return trustedExactHosts.contains(host) || trustedSuffixes.contains(where: { host.hasSuffix($0) })
    }

    /// Ensures text contains no disallowed promises, VPN/GFW claims, medical dosage claims, or web steering.
    public static func containsForbiddenCopy(_ text: String) -> Bool {
        let lower = text.lowercased()
        let forbiddenSubstrings = [
            "unlimited",
            "无限通话",
            "不限时",
            "不限量",
            "vpn",
            "great firewall",
            "bypass gfw",
            "翻墙",
            "科学上网",
            "go2china.space/checkout",
            "buy on web",
            "网页购买",
            "dosage",
            "prescribe",
            "clinical diagnosis",
            "临床诊断",
            "用药剂量",
        ]
        return forbiddenSubstrings.contains(where: { lower.contains($0) })
    }
}
