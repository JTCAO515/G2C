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

    /// Wire value aligned with single ticket control plane (`semantic_vad` / `push_to_talk`).
    public var wireValue: String {
        switch self {
        case .handsFreeDuplex: "semantic_vad"
        case .holdToTalk: "push_to_talk"
        }
    }
}

/// Three-track execution engine aligned with Build 115 / Plan C control plane.
public enum LioCallLioTrack: String, CaseIterable, Equatable, Hashable, Sendable {
    case qwenAudio4Live = "qwen-audio-4-live"
    case geminiLive1 = "gemini-live-1"
    case onDeviceOffline = "ios_on_device"

    public var isZeroCostOnDevice: Bool { self == .onDeviceOffline }

    /// Normalizes both model slugs and backend track identifiers fail-closed.
    public static func parseWire(_ raw: String) -> LioCallLioTrack? {
        let normalized = raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        switch normalized {
        case "qwen-audio-4-live",
             "qwen-audio-3.1-realtime-flash",
             "qwen3.8-omni-flash-realtime",
             "track1_qwen_audio_4_live",
             "track1_qwen":
            return .qwenAudio4Live
        case "gemini-live-1",
             "track2_gemini_live_1",
             "track2_gemini":
            return .geminiLive1
        case "ios_on_device",
             "track3_on_device",
             "track3_offline_ios26":
            return .onDeviceOffline
        default:
            return nil
        }
    }

    public func label(_ language: LioLanguage) -> String {
        switch self {
        case .qwenAudio4Live: LioCallLioCopy.trackQwenLabel.text(language)
        case .geminiLive1: LioCallLioCopy.trackGeminiLabel.text(language)
        case .onDeviceOffline: LioCallLioCopy.trackOfflineLabel.text(language)
        }
    }
}

/// Explicit failure categories surfaced when cloud ticket/media setup cannot complete (never faked as connected).
public enum LioCallLioConnectionFailureReason: String, Equatable, Hashable, Sendable {
    case unauthenticated
    case invalidEndpoint
    case insufficientBalance
    case serviceUnavailable
    case nonCompliantTicket
    case mediaReadyTimeout
    case networkFailed
    case microphonePermissionDenied
}

/// Strict media-ready connection state machine (RT-06):
/// `.connected` is entered ONLY after receiving an explicit server media-ready ACK.
public enum LioCallLioConnectionState: Equatable, Hashable, Sendable {
    case idle
    case connecting
    case connected
    case reconnecting
    case failed(LioCallLioConnectionFailureReason)

    public var isConnected: Bool {
        if case .connected = self { return true }
        return false
    }

    public var isConnecting: Bool {
        if case .connecting = self { return true }
        return false
    }

    public var failureReason: LioCallLioConnectionFailureReason? {
        if case .failed(let reason) = self { return reason }
        return nil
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
/// Covers all 5 RT-07 visual card schemas plus mandatory safety/fallback notices with zero silent drops.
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
    case placeInfo(
        id: String,
        placeID: String,
        title: String,
        nameZH: String,
        city: String,
        addressZH: String,
        addressEN: String,
        nearestMetro: String?,
        hoursZH: String?,
        intro: String,
        officialURL: URL?,
        officialOnly: Bool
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
    case safetyNotice(
        id: String,
        title: String,
        notices: [String]
    )

    public var id: String {
        switch self {
        case .officialKnowledge(let id, _, _, _, _): id
        case .attractionTicket(let id, _, _, _, _): id
        case .placeInfo(let id, _, _, _, _, _, _, _, _, _, _, _): id
        case .showCard(let id, _, _, _, _, _): id
        case .tripDraft(let id, _, _, _, _): id
        case .safetyNotice(let id, _, _): id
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

// MARK: - WP-12b 8-Language Media, Connection & Visual Card Copy (Isolated from LioCallLioCopy.swift)

public enum LioCallLioMediaCopy {
    public static let connectingMediaStatus = LioCallLioText(
        en: "Connecting live voice…",
        zh: "正在连接实时语音…",
        fr: "Connexion vocale en direct…",
        ja: "音声通話に接続中…",
        ru: "Подключаем живой голос…",
        es: "Conectando voz en directo…",
        ko: "실시간 음성에 연결 중…",
        de: "Live-Sprachverbindung wird hergestellt…"
    )

    public static let connectionFailedAuth = LioCallLioText(
        en: "Sign in to start a live voice call. Emergency SOS stays permanently free.",
        zh: "请先登录后再发起实时语音通话。SOS 急救求助永久免费。",
        fr: "Connectez-vous pour démarrer un appel vocal en direct. Le bouton SOS reste gratuit.",
        ja: "ライブ音声通話を始めるにはサインインしてください。SOS は常時無料です。",
        ru: "Войдите в аккаунт, чтобы начать голосовой звонок. Экстренный SOS всегда бесплатен.",
        es: "Inicia sesión para empezar una llamada de voz en directo. SOS sigue siempre gratis.",
        ko: "실시간 음성 통화를 시작하려면 로그인하세요. 긴급 SOS는 상시 무료입니다.",
        de: "Melde dich an, um einen Live-Sprachanruf zu starten. SOS bleibt dauerhaft kostenlos."
    )

    public static let connectionFailedNetwork = LioCallLioText(
        en: "Live voice could not connect right now. Check your signal and try again; SOS stays free.",
        zh: "当前无法连接实时语音，请检查网络后重试；SOS 急救始终免费。",
        fr: "Impossible d’établir la connexion vocale. Vérifiez votre réseau puis réessayez ; SOS reste gratuit.",
        ja: "現在ライブ音声に接続できません。通信状況を確認して再度お試しください。SOS は常時無料です。",
        ru: "Не удалось подключиться к живому голосу. Проверьте сеть и попробуйте снова; SOS всегда бесплатен.",
        es: "No se pudo conectar con la voz en directo. Revisa tu señal e inténtalo de nuevo; SOS sigue gratis.",
        ko: "지금은 실시간 음성에 연결할 수 없습니다. 신호를 확인한 뒤 다시 시도하세요. SOS는 무료입니다.",
        de: "Die Live-Sprachverbindung konnte nicht hergestellt werden. Prüfe dein Netz und versuche es erneut; SOS bleibt kostenlos."
    )

    public static let connectionFailedServiceUnavailable = LioCallLioText(
        en: "Live voice is temporarily unavailable. Emergency SOS stays permanently free.",
        zh: "实时语音服务暂不可用，请稍后再试；SOS 急救始终免费。",
        fr: "La voix en direct est temporairement indisponible. Le bouton SOS reste toujours gratuit.",
        ja: "ライブ音声は現在一時的に利用できません。緊急 SOS は常時無料です。",
        ru: "Живой голос временно недоступен. Экстренный SOS остаётся бесплатным.",
        es: "La voz en directo no está disponible temporalmente. SOS sigue siempre gratis.",
        ko: "실시간 음성 서비스가 일시적으로 중단되었습니다. 긴급 SOS는 상시 무료입니다.",
        de: "Live-Sprache ist vorübergehend nicht verfügbar. SOS bleibt dauerhaft kostenlos."
    )

    public static let connectionFailedTimeout = LioCallLioText(
        en: "Voice audio did not become ready in time. No minutes were charged — try again.",
        zh: "实时语音音频通道未及时就绪，本次未扣费，请重试。",
        fr: "Le flux audio n’était pas prêt à temps. Aucune minute n’a été débitée — réessayez.",
        ja: "音声チャネルの準備が間に合いませんでした。通話時間は消費されていません。再度お試しください。",
        ru: "Аудиоканал не успел подключиться. Минуты не списаны — попробуйте ещё раз.",
        es: "El audio no estuvo listo a tiempo. No se descontaron minutos; inténtalo de nuevo.",
        ko: "음성 오디오가 제때 준비되지 않았습니다. 시간은 차감되지 않았으니 다시 시도하세요.",
        de: "Der Audiokanal war nicht rechtzeitig bereit. Es wurden keine Minuten berechnet — versuche es erneut."
    )

    public static let connectionFailedMicrophone = LioCallLioText(
        en: "Allow microphone access in Settings to speak with Lio.",
        zh: "请在系统设置中开启麦克风权限，以便与 Lio 语音通话。",
        fr: "Autorisez l’accès au micro dans Réglages pour parler avec Lio.",
        ja: "Lio と話すには設定でマイクへのアクセスを許可してください。",
        ru: "Разрешите доступ к микрофону в Настройках, чтобы говорить с Lio.",
        es: "Permite el acceso al micrófono en Ajustes para hablar con Lio.",
        ko: "Lio와 통화하려면 설정에서 마이크 접근을 허용하세요.",
        de: "Erlaube den Mikrofonzugriff in den Einstellungen, um mit Lio zu sprechen."
    )

    public static let retryConnectionButton = LioCallLioText(
        en: "Try Again",
        zh: "重新连接",
        fr: "Réessayer",
        ja: "再接続する",
        ru: "Повторить",
        es: "Reintentar",
        ko: "다시 연결",
        de: "Erneut versuchen"
    )

    public static let cardPlaceInfoTag = LioCallLioText(
        en: "Verified Place Info",
        zh: "地点信息卡",
        fr: "Lieu vérifié",
        ja: "スポット公式情報",
        ru: "Проверенное место",
        es: "Información del lugar",
        ko: "확인된 장소 정보",
        de: "Geprüfter Ort"
    )

    public static let cardAllergySafetyTag = LioCallLioText(
        en: "Allergy Safety Card · Show Staff",
        zh: "过敏安全大字出示卡",
        fr: "Carte allergie · À montrer",
        ja: "アレルギー安全カード・店員提示",
        ru: "Карта аллергии · Покажите персоналу",
        es: "Tarjeta de alergias · Mostrar",
        ko: "알레르기 안전 카드 · 직원 제시",
        de: "Allergie-Sicherheitskarte · Vorzeigen"
    )

    public static let cardSafetyNoticeTag = LioCallLioText(
        en: "Important Safety Notice",
        zh: "重要安全提示",
        fr: "Avis de sécurité important",
        ja: "重要な安全案内",
        ru: "Важное предупреждение",
        es: "Aviso importante de seguridad",
        ko: "중요 안전 안내",
        de: "Wichtiger Sicherheitshinweis"
    )

    public static let bookingNoAdvanceRequired = LioCallLioText(
        en: "No advance booking required for general entry",
        zh: "常规入馆免预约",
        fr: "Aucune réservation préalable requise pour l’entrée générale",
        ja: "通常入場は事前予約不要",
        ru: "Предварительная бронь для обычного входа не требуется",
        es: "No se requiere reserva previa para la entrada general",
        ko: "일반 입장은 사전 예약 불필요",
        de: "Keine Vorabbuchung für den regulären Eintritt erforderlich"
    )

    public static let bookingOrOnSite = LioCallLioText(
        en: "Advance booking or on-site entry available",
        zh: "支持线上预约或现场入园",
        fr: "Réservation en ligne ou entrée sur place",
        ja: "事前予約または当日入場に対応",
        ru: "Доступна онлайн-бронь или вход на месте",
        es: "Reserva anticipada o entrada presencial disponible",
        ko: "사전 예약 또는 현장 입장 가능",
        de: "Vorabbuchung oder Eintritt vor Ort möglich"
    )

    public static let bookingCheckOfficialLatest = LioCallLioText(
        en: "Check the official page for the latest release schedule.",
        zh: "放票与开放时间请以官方页面最新公告为准。",
        fr: "Consultez la page officielle pour les horaires de mise en vente actuels.",
        ja: "最新の公開・発売スケジュールは公式ページでご確認ください。",
        ru: "Уточняйте актуальное расписание на официальной странице.",
        es: "Consulta la página oficial para ver los horarios actualizados.",
        ko: "최신 예매 및 개방 일정은 공식 페이지에서 확인하세요.",
        de: "Prüfe die offizielle Seite für aktuelle Öffnungs- und Freigabezeiten."
    )

    public static let bookingOpenOnHolidays = LioCallLioText(
        en: "Open on public holidays",
        zh: "法定节假日照常开放",
        fr: "Ouvert les jours fériés",
        ja: "祝日は開館",
        ru: "Открыто в государственные праздники",
        es: "Abierto en festivos oficiales",
        ko: "공휴일 정상 개관",
        de: "An Feiertagen geöffnet"
    )

    public static let nearestMetroPrefix = LioCallLioText(
        en: "Metro",
        zh: "地铁",
        fr: "Métro",
        ja: "最寄り地下鉄",
        ru: "Метро",
        es: "Metro",
        ko: "지하철",
        de: "U-Bahn"
    )

    public static let openingHoursPrefix = LioCallLioText(
        en: "Hours",
        zh: "开放时间",
        fr: "Horaires",
        ja: "営業時間",
        ru: "Часы работы",
        es: "Horario",
        ko: "운영 시간",
        de: "Öffnungszeiten"
    )

    public static let bookingOfficialOnlyNote = LioCallLioText(
        en: "Official-only booking · 0% commission",
        zh: "仅支持官方渠道预约 · 零返佣",
        fr: "Réservation officielle uniquement · 0 % commission",
        ja: "公式チャネル限定予約・手数料ゼロ",
        ru: "Только официальная бронь · 0% комиссии",
        es: "Reserva solo por canal oficial · 0 % comisión",
        ko: "공식 채널 전용 예약 · 수수료 0%",
        de: "Buchung nur über offiziellen Kanal · 0 % Provision"
    )

    public static let bookingSpecialExhibitionsOfficialNote = LioCallLioText(
        en: "Special exhibitions via official channel only · 0% commission",
        zh: "特展项目仅支持官方渠道预约 · 零返佣",
        fr: "Expositions temporaires via le canal officiel · 0 % commission",
        ja: "特別展は公式チャネル限定予約・手数料ゼロ",
        ru: "Спецвыставки только через официальный канал · 0% комиссии",
        es: "Exposiciones especiales solo en canal oficial · 0 % comisión",
        ko: "특별전은 공식 채널 전용 예약 · 수수료 0%",
        de: "Sonderausstellungen nur über den offiziellen Kanal · 0 % Provision"
    )

    public static let bookingClosedPrefix = LioCallLioText(
        en: "Closed",
        zh: "闭馆日",
        fr: "Fermé",
        ja: "休館日",
        ru: "Выходной",
        es: "Cerrado",
        ko: "휴관일",
        de: "Geschlossen"
    )

    private static let weekdayMonday = LioCallLioText(
        en: "Monday", zh: "周一", fr: "lundi", ja: "月曜",
        ru: "понедельник", es: "lunes", ko: "월요일", de: "Montag"
    )
    private static let weekdayTuesday = LioCallLioText(
        en: "Tuesday", zh: "周二", fr: "mardi", ja: "火曜",
        ru: "вторник", es: "martes", ko: "화요일", de: "Dienstag"
    )
    private static let weekdayWednesday = LioCallLioText(
        en: "Wednesday", zh: "周三", fr: "mercredi", ja: "水曜",
        ru: "среда", es: "miércoles", ko: "수요일", de: "Mittwoch"
    )
    private static let weekdayThursday = LioCallLioText(
        en: "Thursday", zh: "周四", fr: "jeudi", ja: "木曜",
        ru: "четверг", es: "jueves", ko: "목요일", de: "Donnerstag"
    )
    private static let weekdayFriday = LioCallLioText(
        en: "Friday", zh: "周五", fr: "vendredi", ja: "金曜",
        ru: "пятница", es: "viernes", ko: "금요일", de: "Freitag"
    )
    private static let weekdaySaturday = LioCallLioText(
        en: "Saturday", zh: "周六", fr: "samedi", ja: "土曜",
        ru: "суббота", es: "sábado", ko: "토요일", de: "Samstag"
    )
    private static let weekdaySunday = LioCallLioText(
        en: "Sunday", zh: "周日", fr: "dimanche", ja: "日曜",
        ru: "воскресенье", es: "domingo", ko: "일요일", de: "Sonntag"
    )

    private static let slotMorning = LioCallLioText(
        en: "Morning", zh: "上午", fr: "Matin", ja: "午前",
        ru: "Утро", es: "Mañana", ko: "오전", de: "Vormittag"
    )
    private static let slotAfternoon = LioCallLioText(
        en: "Afternoon", zh: "下午", fr: "Après-midi", ja: "午後",
        ru: "День", es: "Tarde", ko: "오후", de: "Nachmittag"
    )
    private static let slotEvening = LioCallLioText(
        en: "Evening", zh: "晚间", fr: "Soirée", ja: "夜",
        ru: "Вечер", es: "Noche", ko: "저녁", de: "Abend"
    )

    private static let actionAddStop = LioCallLioText(
        en: "Add stop", zh: "新增行程点", fr: "Ajouter une étape", ja: "スポット追加",
        ru: "Добавить точку", es: "Añadir parada", ko: "일정 추가", de: "Stopp hinzufügen"
    )
    private static let actionMoveStop = LioCallLioText(
        en: "Move stop", zh: "调整行程点", fr: "Déplacer une étape", ja: "スポット移動",
        ru: "Перенести точку", es: "Mover parada", ko: "일정 이동", de: "Stopp verschieben"
    )
    private static let actionRemoveStop = LioCallLioText(
        en: "Remove stop", zh: "移除行程点", fr: "Retirer une étape", ja: "スポット削除",
        ru: "Убрать точку", es: "Quitar parada", ko: "일정 제거", de: "Stopp entfernen"
    )
    private static let actionSwapDay = LioCallLioText(
        en: "Swap day", zh: "对调日程", fr: "Échanger de jour", ja: "日程を入替",
        ru: "Поменять день", es: "Cambiar de día", ko: "날짜 변경", de: "Tag tauschen"
    )
    private static let actionUpdateTime = LioCallLioText(
        en: "Update time", zh: "调整时间", fr: "Modifier l’horaire", ja: "時間を変更",
        ru: "Изменить время", es: "Cambiar horario", ko: "시간 변경", de: "Zeit anpassen"
    )

    public static func bookingWeekday(_ raw: String, language: LioLanguage) -> String {
        switch raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() {
        case "monday", "mon": weekdayMonday.text(language)
        case "tuesday", "tue": weekdayTuesday.text(language)
        case "wednesday", "wed": weekdayWednesday.text(language)
        case "thursday", "thu": weekdayThursday.text(language)
        case "friday", "fri": weekdayFriday.text(language)
        case "saturday", "sat": weekdaySaturday.text(language)
        case "sunday", "sun": weekdaySunday.text(language)
        default: raw
        }
    }

    public static func bookingOpensAhead(days: Int, releaseTime: String?, language: LioLanguage) -> String {
        let d = max(1, days)
        if let time = releaseTime, !time.isEmpty {
            return language.pick(
                en: "Opens \(d) days ahead at \(time)",
                zh: "提前 \(d) 天 \(time) 放票",
                fr: "Ouverture \(d) jours à l’avance à \(time)",
                ja: "\(d)日前の \(time) に発売",
                ru: "Открывается за \(d) дн. в \(time)",
                es: "Abre \(d) días antes a las \(time)",
                ko: "\(d)일 전 \(time) 예매 오픈",
                de: "Öffnet \(d) Tage vorher um \(time)"
            )
        }
        return language.pick(
            en: "Opens \(d) days ahead",
            zh: "提前 \(d) 天放票",
            fr: "Ouverture \(d) jours à l’avance",
            ja: "\(d)日前に発売",
            ru: "Открывается за \(d) дн.",
            es: "Abre \(d) días antes",
            ko: "\(d)일 전 예매 오픈",
            de: "Öffnet \(d) Tage vorher"
        )
    }

    public static func bookingReleasesAt(_ releaseTime: String, language: LioLanguage) -> String {
        language.pick(
            en: "Releases at \(releaseTime)",
            zh: "每日 \(releaseTime) 放票",
            fr: "Mise en vente à \(releaseTime)",
            ja: "毎日 \(releaseTime) 発売",
            ru: "Выпуск билетов в \(releaseTime)",
            es: "Salida a las \(releaseTime)",
            ko: "매일 \(releaseTime) 예매 오픈",
            de: "Freigabe um \(releaseTime)"
        )
    }

    public static func tripDraftDayLabel(_ day: Int, language: LioLanguage) -> String {
        let d = max(1, day)
        return language.pick(
            en: "Day \(d)",
            zh: "第 \(d) 天",
            fr: "Jour \(d)",
            ja: "\(d)日目",
            ru: "День \(d)",
            es: "Día \(d)",
            ko: "\(d)일차",
            de: "Tag \(d)"
        )
    }

    public static func tripDraftTimeSlotLabel(_ slot: String, language: LioLanguage) -> String? {
        switch slot.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() {
        case "morning": slotMorning.text(language)
        case "afternoon": slotAfternoon.text(language)
        case "evening": slotEvening.text(language)
        default: nil
        }
    }

    public static func tripDraftActionLabel(_ action: String, language: LioLanguage) -> String {
        switch action.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() {
        case "add_stop": actionAddStop.text(language)
        case "move_stop": actionMoveStop.text(language)
        case "remove_stop": actionRemoveStop.text(language)
        case "swap_day": actionSwapDay.text(language)
        case "update_time": actionUpdateTime.text(language)
        default: action.replacingOccurrences(of: "_", with: " ")
        }
    }

    public static func failureMessage(_ reason: LioCallLioConnectionFailureReason, language: LioLanguage) -> String {
        switch reason {
        case .unauthenticated:
            connectionFailedAuth.text(language)
        case .insufficientBalance:
            LioCallLioCopy.balanceExhaustedNotice.text(language)
        case .serviceUnavailable:
            connectionFailedServiceUnavailable.text(language)
        case .mediaReadyTimeout:
            connectionFailedTimeout.text(language)
        case .microphonePermissionDenied:
            connectionFailedMicrophone.text(language)
        case .invalidEndpoint, .nonCompliantTicket, .networkFailed:
            connectionFailedNetwork.text(language)
        }
    }

    public static let allEntries: [LioCallLioText] = [
        connectingMediaStatus,
        connectionFailedAuth,
        connectionFailedNetwork,
        connectionFailedServiceUnavailable,
        connectionFailedTimeout,
        connectionFailedMicrophone,
        retryConnectionButton,
        cardPlaceInfoTag,
        cardAllergySafetyTag,
        cardSafetyNoticeTag,
        bookingNoAdvanceRequired,
        bookingOrOnSite,
        bookingCheckOfficialLatest,
        bookingOpenOnHolidays,
        nearestMetroPrefix,
        openingHoursPrefix,
        bookingOfficialOnlyNote,
        bookingSpecialExhibitionsOfficialNote,
        bookingClosedPrefix,
        weekdayMonday,
        weekdayTuesday,
        weekdayWednesday,
        weekdayThursday,
        weekdayFriday,
        weekdaySaturday,
        weekdaySunday,
        slotMorning,
        slotAfternoon,
        slotEvening,
        actionAddStop,
        actionMoveStop,
        actionRemoveStop,
        actionSwapDay,
        actionUpdateTime,
    ]
}
