import Foundation
#if os(iOS) && canImport(AVFoundation)
import AVFoundation
#endif

// MARK: - Unified Zero-PII Quick Actions (6 System Surfaces)

/// The 3 high-frequency on-site traveler actions exposed uniformly across AppIntents,
/// ControlWidget (Control Center / Lock Screen / Action Button), Widgets, and Siri.
/// Carries strictly closed enum semantics with zero PII parameters.
public nonisolated enum LioQuickActionKind: String, CaseIterable, Codable, Hashable, Sendable {
    /// Snap a Chinese menu for immediate translation & dish decoding.
    case scanMenu = "scan_menu"
    /// Launch bilingual face-to-face live interpretation.
    case faceToFace = "face_to_face"
    /// Open the large-text Chinese hotel / destination driver card.
    case returnHotelDriverCard = "return_hotel_driver_card"

    /// Strictly allowlisted parameter-free or safe tool deep link.
    public var deepLinkURL: URL {
        switch self {
        case .scanMenu:
            URL(string: "go2china://tool/menu-order")!
        case .faceToFace:
            URL(string: "go2china://tool/face-to-face")!
        case .returnHotelDriverCard:
            LioLiveActivityDeepLink.driverCard
        }
    }

    /// SF Symbol representing this quick action across ControlWidget, Widgets, and Siri.
    public var systemImageName: String {
        switch self {
        case .scanMenu: "camera.viewfinder"
        case .faceToFace: "person.2.wave.2"
        case .returnHotelDriverCard: "car.fill"
        }
    }

    /// Canonical identifier prefix for widgets & controls.
    public var controlIdentifier: String {
        "space.go2china.app.control.\(rawValue)"
    }
}

/// Complete 7-language copy (`en`, `zh-Hans`, `fr-FR`, `ja-JP`, `ru-RU`, `es`, `ko-KR`)
/// for Go2China quick-action intents, ControlWidgets, and Lock/Home Screen Widgets.
public nonisolated enum LioQuickActionCopy {
    public static func title(_ action: LioQuickActionKind, language: LioLanguage) -> String {
        switch action {
        case .scanMenu:
            switch language {
            case .english: "Scan Menu"
            case .chinese: "拍菜单翻译"
            case .french: "Scanner le menu"
            case .japanese: "メニュー翻訳"
            case .russian: "Скан меню"
            case .spanish: "Escanear menú"
            case .korean: "메뉴판 번역"
            }
        case .faceToFace:
            switch language {
            case .english: "Face to Face"
            case .chinese: "面对面同传"
            case .french: "Interprète vocal"
            case .japanese: "対面通訳"
            case .russian: "Переводчик речи"
            case .spanish: "Intérprete directo"
            case .korean: "대면 동시통역"
            }
        case .returnHotelDriverCard:
            switch language {
            case .english: "Hotel Driver Card"
            case .chinese: "回酒店司机卡"
            case .french: "Carte hôtel"
            case .japanese: "ホテル運転手カード"
            case .russian: "Карта отеля"
            case .spanish: "Tarjeta del hotel"
            case .korean: "호텔 기사님 카드"
            }
        }
    }

    public static func shortTitle(_ action: LioQuickActionKind, language: LioLanguage) -> String {
        switch action {
        case .scanMenu:
            switch language {
            case .english: "Menu"
            case .chinese: "拍菜单"
            case .french: "Menu"
            case .japanese: "メニュー"
            case .russian: "Меню"
            case .spanish: "Menú"
            case .korean: "메뉴"
            }
        case .faceToFace:
            switch language {
            case .english: "Interpret"
            case .chinese: "同传"
            case .french: "Parler"
            case .japanese: "通訳"
            case .russian: "Речь"
            case .spanish: "Hablar"
            case .korean: "통역"
            }
        case .returnHotelDriverCard:
            switch language {
            case .english: "Hotel Card"
            case .chinese: "回酒店"
            case .french: "Hôtel"
            case .japanese: "ホテル"
            case .russian: "Отель"
            case .spanish: "Hotel"
            case .korean: "호텔 카드"
            }
        }
    }

    public static func subtitle(_ action: LioQuickActionKind, language: LioLanguage) -> String {
        switch action {
        case .scanMenu:
            switch language {
            case .english: "Snap and translate Chinese menus"
            case .chinese: "拍照秒译中文菜单并点餐"
            case .french: "Traduire un menu chinois par photo"
            case .japanese: "中国語メニューを撮って翻訳"
            case .russian: "Фотоперевод китайского меню"
            case .spanish: "Traduce menús chinos al instante"
            case .korean: "중국어 메뉴판 촬영 즉시 번역"
            }
        case .faceToFace:
            switch language {
            case .english: "Bilingual turn-by-turn speech"
            case .chinese: "双语面对面实时同声传译"
            case .french: "Conversation bilingue en direct"
            case .japanese: "双方向の対面リアルタイム通訳"
            case .russian: "Двусторонний голосовой перевод"
            case .spanish: "Traducción bilingüe cara a cara"
            case .korean: "실시간 양방향 대면 통역"
            }
        case .returnHotelDriverCard:
            switch language {
            case .english: "Large Chinese taxi card to your hotel"
            case .chinese: "超大中文地址卡一键给司机看"
            case .french: "Adresse chinoise en gros pour le taxi"
            case .japanese: "タクシー用の大きな中国語住所カード"
            case .russian: "Крупная карточка адреса для такси"
            case .spanish: "Dirección en chino grande para el taxi"
            case .korean: "택시 기사님께 보여줄 큰 중국어 카드"
            }
        }
    }

    public static func widgetDisplayName(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Go2China Quick Launch"
        case .chinese: "Go2China 现场速达"
        case .french: "Accès rapide Go2China"
        case .japanese: "Go2China クイック起動"
        case .russian: "Быстрый старт Go2China"
        case .spanish: "Acceso rápido Go2China"
        case .korean: "Go2China 빠른 실행"
        }
    }

    public static func widgetDescription(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Next stop, visa days, and one-tap menu, voice, and hotel cards."
        case .chinese: "一眼查看下一站与免签天数，一键拍菜单、同传与回酒店司机卡。"
        case .french: "Prochaine étape, visa et accès direct menu, voix et carte hôtel."
        case .japanese: "次の目的地・滞在日数とメニュー翻訳・通訳・ホテルカードへ即アクセス。"
        case .russian: "Следующая точка, срок визы и быстрый доступ к меню, речи и отелю."
        case .spanish: "Próxima parada, visa y acceso directo a menú, voz y tarjeta de hotel."
        case .korean: "다음 일정, 체류 일수 및 메뉴 번역·통역·호텔 카드 원탭 실행."
        }
    }

    public static func readyInChina(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Ready in China"
        case .chinese: "中国行已就绪"
        case .french: "Prêt en Chine"
        case .japanese: "中国旅の準備完了"
        case .russian: "Готово к поездке"
        case .spanish: "Listo en China"
        case .korean: "중국 여행 준비 완료"
        }
    }
}

// MARK: - Extension-Safe Zero-PII App Group Store

/// Minimal key-value storage abstraction shared between `CJProbeApp` and `G2CWidgets`
/// via App Group `group.g2c.offline`, without touching `FileManager.default` or `Data(contentsOf:)`.
public nonisolated protocol LioSharedKeyValueStore: Sendable {
    func data(forKey key: String) -> Data?
    func set(_ data: Data?, forKey key: String)
    func removeObject(forKey key: String)
}

public nonisolated final class LioAppGroupDefaultsStore: LioSharedKeyValueStore, @unchecked Sendable {
    public static let appGroupIdentifier = "group.g2c.offline"

    private let lock = NSLock()
    private let defaults: UserDefaults

    public init(suiteName: String = LioAppGroupDefaultsStore.appGroupIdentifier) {
        self.defaults = UserDefaults(suiteName: suiteName) ?? .standard
    }

    public init(defaults: UserDefaults) {
        self.defaults = defaults
    }

    public func data(forKey key: String) -> Data? {
        lock.lock()
        defer { lock.unlock() }
        return defaults.data(forKey: key)
    }

    public func set(_ data: Data?, forKey key: String) {
        lock.lock()
        defer { lock.unlock() }
        defaults.set(data, forKey: key)
    }

    public func removeObject(forKey key: String) {
        lock.lock()
        defer { lock.unlock() }
        defaults.removeObject(forKey: key)
    }
}

public nonisolated final class LioInMemorySharedKeyValueStore: LioSharedKeyValueStore, @unchecked Sendable {
    private let lock = NSLock()
    private var storage: [String: Data] = [:]

    public init() {}

    public func data(forKey key: String) -> Data? {
        lock.lock()
        defer { lock.unlock() }
        return storage[key]
    }

    public func set(_ data: Data?, forKey key: String) {
        lock.lock()
        defer { lock.unlock() }
        if let data {
            storage[key] = data
        } else {
            storage.removeValue(forKey: key)
        }
    }

    public func removeObject(forKey key: String) {
        lock.lock()
        defer { lock.unlock() }
        storage.removeValue(forKey: key)
    }
}

// MARK: - Zero-PII Shared Journey Stop & Quick State

/// Sanitized, zero-PII itinerary stop safe for App Group sharing with Widgets and Lock Screen intents.
public nonisolated struct LioSharedJourneyStop: Codable, Equatable, Hashable, Sendable {
    public let kind: LioJourneyLiveActivityKind
    public let titleZH: String
    public let titleEN: String
    public let secondarySubtitle: String?
    public let transitCode: String?
    public let countdownLabel: String
    public let progress: Double
    public let deepLinkPath: String

    public init(
        kind: LioJourneyLiveActivityKind = .nextStop,
        titleZH: String,
        titleEN: String = "",
        secondarySubtitle: String? = nil,
        transitCode: String? = nil,
        countdownLabel: String = "",
        progress: Double = 0.25,
        deepLinkURL: URL? = nil
    ) {
        self.kind = kind
        self.titleZH = LioLiveActivityPrivacyGuard.stripPII(
            titleZH,
            maxLength: LioJourneyLiveActivitySnapshot.maxPrimaryTitleLength
        )
        self.titleEN = LioLiveActivityPrivacyGuard.stripPII(
            titleEN,
            maxLength: LioJourneyLiveActivitySnapshot.maxPrimaryTitleLength
        )
        let strippedSub = secondarySubtitle.map {
            LioLiveActivityPrivacyGuard.stripPII($0, maxLength: LioJourneyLiveActivitySnapshot.maxSecondarySubtitleLength)
        }
        self.secondarySubtitle = (strippedSub?.isEmpty == false) ? strippedSub : nil
        self.transitCode = LioLiveActivityPrivacyGuard.validatedTransitCode(transitCode)
        self.countdownLabel = LioLiveActivityPrivacyGuard.stripPII(
            countdownLabel,
            maxLength: LioJourneyLiveActivitySnapshot.maxCountdownLabelLength
        )
        self.progress = LioJourneyLiveActivitySnapshot.clampProgress(progress)
        let validatedURL = deepLinkURL.flatMap(LioLiveActivityDeepLink.validated)
            ?? LioLiveActivityDeepLink.defaultURL(for: kind)
        self.deepLinkPath = validatedURL.absoluteString
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        let kind = try container.decodeIfPresent(LioJourneyLiveActivityKind.self, forKey: .kind) ?? .nextStop
        let rawZH = try container.decodeIfPresent(String.self, forKey: .titleZH) ?? ""
        let rawEN = try container.decodeIfPresent(String.self, forKey: .titleEN) ?? ""
        let rawSub = try container.decodeIfPresent(String.self, forKey: .secondarySubtitle)
        let rawTransit = try container.decodeIfPresent(String.self, forKey: .transitCode)
        let rawCountdown = try container.decodeIfPresent(String.self, forKey: .countdownLabel) ?? ""
        let rawProgress = try container.decodeIfPresent(Double.self, forKey: .progress) ?? 0.25
        let rawLink = try container.decodeIfPresent(String.self, forKey: .deepLinkPath)
        self.init(
            kind: kind,
            titleZH: rawZH,
            titleEN: rawEN,
            secondarySubtitle: rawSub,
            transitCode: rawTransit,
            countdownLabel: rawCountdown,
            progress: rawProgress,
            deepLinkURL: rawLink.flatMap(URL.init(string:))
        )
    }

    public func primaryTitle(for language: LioLanguage) -> String {
        if language == .chinese {
            if !titleZH.isEmpty { return titleZH }
            if !titleEN.isEmpty { return titleEN }
        } else {
            if !titleEN.isEmpty { return titleEN }
            if !titleZH.isEmpty { return titleZH }
        }
        return LioLiveActivityCopy.kindLabel(kind, language: language)
    }

    public func resolvedSubtitle(for language: LioLanguage) -> String? {
        if let secondarySubtitle, !secondarySubtitle.isEmpty {
            return secondarySubtitle
        }
        let primary = primaryTitle(for: language)
        let alternate = language == .chinese ? titleEN : titleZH
        return (!alternate.isEmpty && alternate != primary) ? alternate : nil
    }

    public var deepLinkURL: URL {
        LioLiveActivityDeepLink.validated(URL(string: deepLinkPath) ?? LioLiveActivityDeepLink.defaultURL(for: kind))
            ?? LioLiveActivityDeepLink.defaultURL(for: kind)
    }
}

/// Sanitized, zero-PII App Group snapshot driving Widgets, Watch Smart Stack, and interactive
/// Live Activity intents (`Advance Next Stop` / `Speak Chinese`).
public nonisolated struct LioSharedQuickJourneyState: Codable, Equatable, Hashable, Sendable {
    public let languageCode: String
    public let cityLabel: String
    public let stops: [LioSharedJourneyStop]
    public let currentStopIndex: Int
    public let remainingStayDays: Int
    public let isStayOverdue: Bool
    public let overdueDays: Int
    /// Public hotel brand/property name ONLY (never room number, phone, guest name, or PNR).
    public let hotelDisplayNameZH: String?
    public let hotelDisplayNameEN: String?
    public let updatedAtEpoch: TimeInterval

    public init(
        language: LioLanguage = .english,
        cityLabel: String = "",
        stops: [LioSharedJourneyStop] = [],
        currentStopIndex: Int = 0,
        rawRemainingStayDays: Int = 0,
        hotelDisplayNameZH: String? = nil,
        hotelDisplayNameEN: String? = nil,
        updatedAt: Date = Date(timeIntervalSince1970: 0)
    ) {
        self.languageCode = language.wireCode
        self.cityLabel = LioLiveActivityPrivacyGuard.stripPII(
            cityLabel,
            maxLength: LioJourneyLiveActivitySnapshot.maxPrimaryTitleLength
        )
        self.stops = Array(stops.prefix(12))
        if self.stops.isEmpty {
            self.currentStopIndex = 0
        } else {
            self.currentStopIndex = min(max(currentStopIndex, 0), self.stops.count - 1)
        }
        if rawRemainingStayDays < 0 {
            self.remainingStayDays = 0
            self.isStayOverdue = true
            self.overdueDays = rawRemainingStayDays == Int.min ? Int.max : abs(rawRemainingStayDays)
        } else {
            self.remainingStayDays = rawRemainingStayDays
            self.isStayOverdue = false
            self.overdueDays = 0
        }
        let cleanHotelZH = hotelDisplayNameZH.map {
            LioLiveActivityPrivacyGuard.stripPII($0, maxLength: LioJourneyLiveActivitySnapshot.maxPrimaryTitleLength)
        }
        let cleanHotelEN = hotelDisplayNameEN.map {
            LioLiveActivityPrivacyGuard.stripPII($0, maxLength: LioJourneyLiveActivitySnapshot.maxPrimaryTitleLength)
        }
        self.hotelDisplayNameZH = (cleanHotelZH?.isEmpty == false) ? cleanHotelZH : nil
        self.hotelDisplayNameEN = (cleanHotelEN?.isEmpty == false) ? cleanHotelEN : nil
        self.updatedAtEpoch = updatedAt.timeIntervalSince1970.isFinite ? updatedAt.timeIntervalSince1970 : 0
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        let language = LioLanguage(normalizing: try container.decodeIfPresent(String.self, forKey: .languageCode) ?? "en")
        let city = try container.decodeIfPresent(String.self, forKey: .cityLabel) ?? ""
        let stops = try container.decodeIfPresent([LioSharedJourneyStop].self, forKey: .stops) ?? []
        let index = try container.decodeIfPresent(Int.self, forKey: .currentStopIndex) ?? 0
        let remaining = try container.decodeIfPresent(Int.self, forKey: .remainingStayDays) ?? 0
        let overdueFlag = try container.decodeIfPresent(Bool.self, forKey: .isStayOverdue) ?? false
        let overdueDays = try container.decodeIfPresent(Int.self, forKey: .overdueDays) ?? 0
        let hotelZH = try container.decodeIfPresent(String.self, forKey: .hotelDisplayNameZH)
        let hotelEN = try container.decodeIfPresent(String.self, forKey: .hotelDisplayNameEN)
        let updated = try container.decodeIfPresent(TimeInterval.self, forKey: .updatedAtEpoch) ?? 0

        let rawStay: Int
        if remaining < 0 {
            rawStay = remaining
        } else if overdueFlag && overdueDays > 0 {
            rawStay = -overdueDays
        } else {
            rawStay = remaining
        }
        self.init(
            language: language,
            cityLabel: city,
            stops: stops,
            currentStopIndex: index,
            rawRemainingStayDays: rawStay,
            hotelDisplayNameZH: hotelZH,
            hotelDisplayNameEN: hotelEN,
            updatedAt: Date(timeIntervalSince1970: updated.isFinite ? updated : 0)
        )
    }

    public var language: LioLanguage {
        LioLanguage(normalizing: languageCode)
    }

    public var currentStop: LioSharedJourneyStop? {
        guard !stops.isEmpty, stops.indices.contains(currentStopIndex) else { return nil }
        return stops[currentStopIndex]
    }

    public var hasNextStop: Bool {
        currentStopIndex + 1 < stops.count
    }

    /// Projects the currently active stop (or visa stay fallback) into a validated Live Activity snapshot.
    public func currentSnapshot(now: Date = .now) -> LioJourneyLiveActivitySnapshot? {
        let rawStay = isStayOverdue ? -max(overdueDays, 1) : remainingStayDays
        if let stop = currentStop {
            let stopProgress: Double = stops.count > 1
                ? Double(currentStopIndex + 1) / Double(stops.count)
                : stop.progress
            return LioJourneyLiveActivitySnapshot.redacted(
                kind: stop.kind,
                primaryTitle: stop.primaryTitle(for: language),
                secondarySubtitle: stop.resolvedSubtitle(for: language),
                transitCode: stop.transitCode,
                progress: max(stop.progress, stopProgress),
                countdownLabel: stop.countdownLabel,
                rawRemainingStayDays: rawStay,
                language: language,
                deepLinkURL: stop.deepLinkURL,
                updatedAt: now
            )
        }
        if remainingStayDays > 0 || isStayOverdue {
            return LioJourneyLiveActivitySnapshot.redacted(
                kind: .visaStayCountdown,
                primaryTitle: LioLiveActivityCopy.kindLabel(.visaStayCountdown, language: language),
                secondarySubtitle: cityLabel.isEmpty ? nil : cityLabel,
                progress: isStayOverdue ? 1 : 0.4,
                countdownLabel: "",
                rawRemainingStayDays: rawStay,
                language: language,
                deepLinkURL: LioLiveActivityDeepLink.visaStayCountdown,
                updatedAt: now
            )
        }
        return nil
    }

    /// Returns a copy advanced to the next itinerary stop (saturating at the final stop).
    public func advancingToNextStop(updatedAt: Date = .now) -> LioSharedQuickJourneyState {
        guard !stops.isEmpty else { return self }
        let nextIndex = min(currentStopIndex + 1, stops.count - 1)
        let rawStay = isStayOverdue ? -max(overdueDays, 1) : remainingStayDays
        return LioSharedQuickJourneyState(
            language: language,
            cityLabel: cityLabel,
            stops: stops,
            currentStopIndex: nextIndex,
            rawRemainingStayDays: rawStay,
            hotelDisplayNameZH: hotelDisplayNameZH,
            hotelDisplayNameEN: hotelDisplayNameEN,
            updatedAt: updatedAt
        )
    }

    /// Generates a safe zero-PII Mandarin phrase for Lock Screen audio playback.
    public func spokenChineseDirective(now: Date = .now) -> String {
        if let snapshot = currentSnapshot(now: now) {
            return LioLiveActivityCopy.spokenChineseDirective(for: snapshot.contentState)
        }
        if let hotel = hotelDisplayNameZH, !hotel.isEmpty {
            return "师傅您好，请送我去\(hotel)，谢谢！"
        }
        return "您好，请问可以帮我指一下路吗？谢谢！"
    }
}

/// Zero-PII handoff envelope recorded when an AppIntent / ControlWidget / Widget launches the app.
public nonisolated struct LioPendingQuickAction: Codable, Equatable, Hashable, Sendable {
    public let action: LioQuickActionKind
    public let deepLinkPath: String
    public let requestedAtEpoch: TimeInterval

    public init(action: LioQuickActionKind, requestedAt: Date = .now) {
        self.action = action
        self.deepLinkPath = action.deepLinkURL.absoluteString
        self.requestedAtEpoch = requestedAt.timeIntervalSince1970.isFinite ? requestedAt.timeIntervalSince1970 : 0
    }
}

/// Result of advancing the Live Activity from an interactive Lock Screen / Dynamic Island button.
public nonisolated struct LioAdvanceStopResult: Equatable, Sendable {
    public let state: LioSharedQuickJourneyState
    public let snapshot: LioJourneyLiveActivitySnapshot?
    public let didAdvance: Bool
}

/// Coordinator persisting sanitized zero-PII quick-launch & Live Activity state in App Group storage.
public nonisolated final class LioLiveActivityInteractiveStore: Sendable {
    public static let shared = LioLiveActivityInteractiveStore()

    public static let journeyStateKey = "g2c.live_activity.quick_journey_state.v1"
    public static let pendingActionKey = "g2c.app_intents.pending_quick_action.v1"

    private let backing: any LioSharedKeyValueStore

    public init(store: any LioSharedKeyValueStore = LioAppGroupDefaultsStore()) {
        self.backing = store
    }

    public func saveJourneyState(_ state: LioSharedQuickJourneyState) {
        guard let data = try? JSONEncoder().encode(state) else { return }
        backing.set(data, forKey: Self.journeyStateKey)
    }

    public func loadJourneyState() -> LioSharedQuickJourneyState? {
        guard let data = backing.data(forKey: Self.journeyStateKey) else { return nil }
        return try? JSONDecoder().decode(LioSharedQuickJourneyState.self, from: data)
    }

    /// Advances the stored itinerary pointer by one stop (if another stop exists) and returns
    /// the sanitized Live Activity snapshot ready for in-place ActivityKit updates.
    @discardableResult
    public func advanceNextStop(now: Date = .now) -> LioAdvanceStopResult? {
        guard let current = loadJourneyState() else { return nil }
        let next = current.advancingToNextStop(updatedAt: now)
        let didAdvance = next.currentStopIndex != current.currentStopIndex
        saveJourneyState(next)
        return LioAdvanceStopResult(
            state: next,
            snapshot: next.currentSnapshot(now: now),
            didAdvance: didAdvance
        )
    }

    public func recordPendingQuickAction(_ action: LioQuickActionKind, now: Date = .now) {
        let envelope = LioPendingQuickAction(action: action, requestedAt: now)
        guard let data = try? JSONEncoder().encode(envelope) else { return }
        backing.set(data, forKey: Self.pendingActionKey)
    }

    public func peekPendingQuickAction() -> LioPendingQuickAction? {
        guard let data = backing.data(forKey: Self.pendingActionKey) else { return nil }
        return try? JSONDecoder().decode(LioPendingQuickAction.self, from: data)
    }

    /// Consumes and clears the latest pending quick action so it executes at most once.
    public func consumePendingQuickAction() -> LioPendingQuickAction? {
        guard let envelope = peekPendingQuickAction() else { return nil }
        backing.removeObject(forKey: Self.pendingActionKey)
        return envelope
    }

    /// Mandatory sign-out & account-deletion purge removing every App Group widget/intent key.
    public func clearAll() {
        backing.removeObject(forKey: Self.journeyStateKey)
        backing.removeObject(forKey: Self.pendingActionKey)
    }
}

// MARK: - Lock Screen Mandarin Speech Player (Zero-PII)

/// Injectable abstraction for Mandarin speech playback from Lock Screen / Dynamic Island intents.
public nonisolated protocol LioChineseSpeechPlayer: Sendable {
    func speakMandarin(_ text: String) async
}

/// Safe cross-platform speech driver that re-sanitizes text before speaking in Mandarin (`zh-CN`).
public nonisolated final class LioSystemChineseSpeechPlayer: LioChineseSpeechPlayer, @unchecked Sendable {
    public static let shared = LioSystemChineseSpeechPlayer()

    #if os(iOS) && canImport(AVFoundation)
    @MainActor private var synthesizer: AVSpeechSynthesizer?
    #endif

    public init() {}

    public func speakMandarin(_ text: String) async {
        let sanitized = LioLiveActivityPrivacyGuard.stripPII(text, maxLength: 160)
        let phrase = sanitized.isEmpty ? "您好，请问可以帮我指一下路吗？谢谢！" : sanitized
        #if os(iOS) && canImport(AVFoundation)
        await MainActor.run {
            let synth: AVSpeechSynthesizer
            if let existing = synthesizer {
                synth = existing
            } else {
                let created = AVSpeechSynthesizer()
                synthesizer = created
                synth = created
            }
            if synth.isSpeaking {
                synth.stopSpeaking(at: .immediate)
            }
            let utterance = AVSpeechUtterance(string: phrase)
            utterance.voice = AVSpeechSynthesisVoice(language: "zh-CN")
            utterance.rate = 0.46
            synth.speak(utterance)
        }
        #else
        _ = phrase
        #endif
    }
}
