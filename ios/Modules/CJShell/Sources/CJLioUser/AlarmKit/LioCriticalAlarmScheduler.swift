import CryptoKit
import Foundation
import SwiftUI
#if canImport(AlarmKit) && os(iOS)
import AlarmKit
#endif
#if canImport(UserNotifications)
import UserNotifications
#endif

// MARK: - Authoritative Asia/Shanghai Calendar & Date Math

/// Time-zone-safe Beijing (`Asia/Shanghai`, UTC+8, no DST) calendar math for official venue
/// ticket drops and China high-speed rail departures, completely independent of the traveler's
/// current device time zone.
public nonisolated enum LioBeijingAlarmClock {
    public static let timeZone = TimeZone(identifier: "Asia/Shanghai")!

    public static let calendar: Calendar = {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = timeZone
        cal.locale = Locale(identifier: "en_US_POSIX")
        return cal
    }()

    /// Constructs an exact `Date` from Beijing (`Asia/Shanghai`) civil components.
    public static func date(
        year: Int,
        month: Int,
        day: Int,
        hour: Int = 0,
        minute: Int = 0,
        second: Int = 0
    ) -> Date? {
        var comps = DateComponents()
        comps.calendar = calendar
        comps.timeZone = timeZone
        comps.year = year
        comps.month = month
        comps.day = day
        comps.hour = hour
        comps.minute = minute
        comps.second = second
        guard let candidate = calendar.date(from: comps) else { return nil }
        let check = calendar.dateComponents(in: timeZone, from: candidate)
        guard check.year == year,
              check.month == month,
              check.day == day,
              check.hour == hour,
              check.minute == minute,
              check.second == second else {
            return nil
        }
        return candidate
    }

    /// Computes `(eventDate, fireDate)` for an official venue ticket release in `Asia/Shanghai`.
    /// Default Palace Museum rule: `visitDay - 7 days` at `20:00 CST`, firing `3 minutes` earlier (`19:57 CST`).
    public static func ticketDropWindow(
        visitYear: Int,
        visitMonth: Int,
        visitDay: Int,
        advanceDays: Int = 7,
        releaseHour: Int = 20,
        releaseMinute: Int = 0,
        leadMinutes: Int = 3
    ) -> (releaseDate: Date, fireDate: Date)? {
        guard advanceDays >= 0, leadMinutes > 0,
              let visitMidnight = date(year: visitYear, month: visitMonth, day: visitDay),
              let releaseDay = calendar.date(byAdding: .day, value: -advanceDays, to: visitMidnight) else {
            return nil
        }
        let dayParts = calendar.dateComponents(in: timeZone, from: releaseDay)
        guard let y = dayParts.year, let m = dayParts.month, let d = dayParts.day,
              let releaseDate = date(year: y, month: m, day: d, hour: releaseHour, minute: releaseMinute),
              let fireDate = calendar.date(byAdding: .minute, value: -leadMinutes, to: releaseDate) else {
            return nil
        }
        return (releaseDate, fireDate)
    }

    /// Computes `(departureDate, fireDate)` for a China HSR train departure in `Asia/Shanghai`.
    /// Default lead time: `30 minutes` before scheduled departure.
    public static func hsrDepartureWindow(
        year: Int,
        month: Int,
        day: Int,
        departureHour: Int,
        departureMinute: Int,
        leadMinutes: Int = 30
    ) -> (departureDate: Date, fireDate: Date)? {
        guard leadMinutes > 0,
              let departureDate = date(
                  year: year,
                  month: month,
                  day: day,
                  hour: departureHour,
                  minute: departureMinute
              ),
              let fireDate = calendar.date(byAdding: .minute, value: -leadMinutes, to: departureDate) else {
            return nil
        }
        return (departureDate, fireDate)
    }

    public static func beijingComponents(from date: Date) -> DateComponents {
        calendar.dateComponents(in: timeZone, from: date)
    }

    public static func formatDay(_ date: Date) -> String {
        let c = beijingComponents(from: date)
        return String(format: "%04d-%02d-%02d", c.year ?? 0, c.month ?? 0, c.day ?? 0)
    }

    public static func formatClock(_ date: Date) -> String {
        let c = beijingComponents(from: date)
        return String(format: "%02d:%02d", c.hour ?? 0, c.minute ?? 0)
    }
}

// MARK: - Alarm Domain Model (Zero-PII + 7-Language Copy)

public nonisolated enum LioCriticalAlarmKind: String, CaseIterable, Codable, Hashable, Sendable {
    /// Palace Museum (故宫) 7 days prior 20:00 CST release, 3 minutes early (19:57 CST).
    case palaceMuseumTicketDrop = "palace_museum_ticket_drop"
    /// General official venue ticket drop (zero commission, official channel only).
    case officialVenueTicketDrop = "official_venue_ticket_drop"
    /// China High-Speed Rail departure reminder (default 30 minutes prior).
    case hsrDeparture = "hsr_departure"
}

public nonisolated enum LioCriticalAlarmValidationError: Error, Equatable, Sendable {
    case invalidSchedule
    case pastFireDate
    case invalidTransitCode
    case containsSensitiveContent(field: String)
}

/// Complete 8-language copy (`en`, `zh-Hans`, `fr-FR`, `ja-JP`, `ru-RU`, `es`, `ko-KR`, `de-DE`)
/// for critical travel alarms (AlarmKit & local notification fallback).
public nonisolated enum LioCriticalAlarmCopy {
    public static func palaceMuseumVenueName(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Palace Museum"
        case .chinese: "故宫博物院"
        case .french: "Cité interdite"
        case .japanese: "故宮博物院"
        case .russian: "Гугун"
        case .spanish: "Ciudad Prohibida"
        case .korean: "고궁박물원"
        case .german: "Verbotene Stadt"
        }
    }

    public static func palaceMuseumTitle(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Palace Museum tickets drop in 3m"
        case .chinese: "故宫门票 3 分钟后开抢"
        case .french: "Billets Cité interdite dans 3 min"
        case .japanese: "故宮チケット販売まであと3分"
        case .russian: "Билеты в Гугун через 3 мин"
        case .spanish: "Entradas Ciudad Prohibida en 3 min"
        case .korean: "고궁 티켓 예매 3분 전"
        case .german: "Tickets für die Verbotene Stadt in 3 Min."
        }
    }

    public static func palaceMuseumBody(releaseClock: String, visitDay: String, language: LioLanguage) -> String {
        switch language {
        case .english: "Official release opens at \(releaseClock) Beijing time for your \(visitDay) visit. Book on the official channel."
        case .chinese: "\(visitDay) 参观门票将于北京时间 \(releaseClock) 在官方渠道开放预约，请提前就绪。"
        case .french: "Ouverture officielle à \(releaseClock) (heure de Pékin) pour le \(visitDay). Réservez sur le canal officiel."
        case .japanese: "\(visitDay) の見学チケットは北京時間 \(releaseClock) に公式販売開始です。公式チャネルでご予約ください。"
        case .russian: "Официальная продажа на \(visitDay) откроется в \(releaseClock) по пекинскому времени. Бронируйте на официальном сайте."
        case .spanish: "Venta oficial a las \(releaseClock) (hora de Pekín) para el \(visitDay). Reserva en el canal oficial."
        case .korean: "\(visitDay) 관람 티켓이 베이징 시간 \(releaseClock)에 공식 오픈됩니다. 공식 채널에서 예매하세요."
        case .german: "Offizieller Verkaufsstart um \(releaseClock) Uhr (Pekinger Zeit) für den \(visitDay). Bitte über den offiziellen Kanal buchen."
        }
    }

    public static func officialVenueTitle(venue: String, leadMinutes: Int, language: LioLanguage) -> String {
        switch language {
        case .english: "\(venue) tickets open in \(leadMinutes)m"
        case .chinese: "\(venue) \(leadMinutes) 分钟后放票"
        case .french: "Billets \(venue) dans \(leadMinutes) min"
        case .japanese: "\(venue) 販売開始まであと\(leadMinutes)分"
        case .russian: "Билеты \(venue) через \(leadMinutes) мин"
        case .spanish: "Entradas \(venue) en \(leadMinutes) min"
        case .korean: "\(venue) 티켓 오픈 \(leadMinutes)분 전"
        case .german: "Tickets für \(venue) in \(leadMinutes) Min."
        }
    }

    public static func hsrTitle(trainCode: String, leadMinutes: Int, language: LioLanguage) -> String {
        switch language {
        case .english: "Train \(trainCode) departs in \(leadMinutes)m"
        case .chinese: "高铁 \(trainCode) \(leadMinutes) 分钟后发车"
        case .french: "Train \(trainCode) : départ dans \(leadMinutes) min"
        case .japanese: "高速鉄道 \(trainCode) 出発まであと\(leadMinutes)分"
        case .russian: "Поезд \(trainCode) отправляется через \(leadMinutes) мин"
        case .spanish: "Tren \(trainCode) sale en \(leadMinutes) min"
        case .korean: "고속열차 \(trainCode) 출발 \(leadMinutes)분 전"
        case .german: "Zug \(trainCode) fährt in \(leadMinutes) Min. ab"
        }
    }

    public static func hsrBody(station: String?, departureClock: String, language: LioLanguage) -> String {
        let place = station?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        if place.isEmpty {
            return switch language {
            case .english: "Scheduled at \(departureClock) Beijing time. Head to the check-in gate with your travel document."
            case .chinese: "北京时间 \(departureClock) 发车，请携带有效证件提前前往检票口。"
            case .french: "Départ à \(departureClock) (heure de Pékin). Rejoignez la porte d’embarquement avec votre titre."
            case .japanese: "北京時間 \(departureClock) 発です。本人確認書類をお持ちのうえ改札口へお向かいください。"
            case .russian: "Отправление в \(departureClock) по пекинскому времени. Пройдите к гейту с документом."
            case .spanish: "Salida a las \(departureClock) (hora de Pekín). Dirígete ya a la puerta con tu documento."
            case .korean: "베이징 시간 \(departureClock) 출발입니다. 신분증을 지참해 지금 개찰구로 이동하세요."
            case .german: "Abfahrt um \(departureClock) Uhr (Pekinger Zeit). Geh mit deinem Reisedokument zum Bahnsteig-Gate."
            }
        }
        return switch language {
        case .english: "\(place) · \(departureClock) Beijing time. Head to the check-in gate with your travel document."
        case .chinese: "\(place) · 北京时间 \(departureClock) 发车，请携带有效证件提前检票。"
        case .french: "\(place) · \(departureClock) (heure de Pékin). Rejoignez la porte d’embarquement."
        case .japanese: "\(place) · 北京時間 \(departureClock) 発。本人確認書類をお持ちのうえ改札口へお進みください。"
        case .russian: "\(place) · \(departureClock) по пекинскому времени. Пройдите к гейту с документом."
        case .spanish: "\(place) · \(departureClock) (hora de Pekín). Dirígete a la puerta con tu documento."
        case .korean: "\(place) · 베이징 시간 \(departureClock) 출발. 신분증을 지참해 개찰구로 이동하세요."
        case .german: "\(place) · \(departureClock) Uhr (Pekinger Zeit). Geh mit deinem Reisedokument zum Bahnsteig-Gate."
        }
    }

    public static func stopActionLabel(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Got it"
        case .chinese: "知道了"
        case .french: "Compris"
        case .japanese: "確認"
        case .russian: "Понятно"
        case .spanish: "Entendido"
        case .korean: "확인"
        case .german: "Verstanden"
        }
    }
}

/// Validated, zero-PII request for a silence-bypassing critical travel alarm.
public nonisolated struct LioCriticalAlarmRequest: Equatable, Hashable, Sendable {
    public static let identifierPrefix = "g2c.alarm."

    public let identifier: String
    /// Deterministic UUID derived from `identifier` for iOS 26 `AlarmKit` registration & cancellation.
    public let alarmUUID: UUID
    public let kind: LioCriticalAlarmKind
    public let eventDate: Date
    public let fireDate: Date
    public let leadMinutes: Int
    public let title: String
    public let body: String
    public let language: LioLanguage
    public let deepLinkURL: URL

    public init(
        scope: LioAttractionReminderScope,
        uniqueKey: String,
        kind: LioCriticalAlarmKind,
        eventDate: Date,
        fireDate: Date,
        leadMinutes: Int,
        title: String,
        body: String,
        language: LioLanguage,
        deepLinkURL: URL,
        now: Date = .now
    ) throws {
        guard fireDate > now, eventDate >= fireDate, leadMinutes > 0 else {
            throw fireDate <= now
                ? LioCriticalAlarmValidationError.pastFireDate
                : LioCriticalAlarmValidationError.invalidSchedule
        }
        let cleanTitle = LioLiveActivityPrivacyGuard.normalizeWhitespace(title)
        guard !cleanTitle.isEmpty, !LioLiveActivityPrivacyGuard.containsForbiddenPII(cleanTitle) else {
            throw LioCriticalAlarmValidationError.containsSensitiveContent(field: "title")
        }
        let truncatedTitle = String(cleanTitle.prefix(96)).trimmingCharacters(in: .whitespacesAndNewlines)
        guard !truncatedTitle.isEmpty, !LioLiveActivityPrivacyGuard.containsForbiddenPII(truncatedTitle) else {
            throw LioCriticalAlarmValidationError.containsSensitiveContent(field: "title")
        }

        let cleanBody = LioLiveActivityPrivacyGuard.normalizeWhitespace(body)
        guard !cleanBody.isEmpty, !LioLiveActivityPrivacyGuard.containsForbiddenPII(cleanBody) else {
            throw LioCriticalAlarmValidationError.containsSensitiveContent(field: "body")
        }
        let truncatedBody = String(cleanBody.prefix(240)).trimmingCharacters(in: .whitespacesAndNewlines)
        guard !truncatedBody.isEmpty, !LioLiveActivityPrivacyGuard.containsForbiddenPII(truncatedBody) else {
            throw LioCriticalAlarmValidationError.containsSensitiveContent(field: "body")
        }

        let normalizedRawKey = LioLiveActivityPrivacyGuard.normalizeWhitespace(uniqueKey)
        guard !normalizedRawKey.isEmpty, !LioLiveActivityPrivacyGuard.containsForbiddenPII(normalizedRawKey) else {
            throw normalizedRawKey.isEmpty
                ? LioCriticalAlarmValidationError.invalidSchedule
                : LioCriticalAlarmValidationError.containsSensitiveContent(field: "uniqueKey")
        }
        let safeKey = normalizedRawKey
            .lowercased()
            .replacingOccurrences(of: " ", with: "-")
        guard !safeKey.isEmpty, !LioLiveActivityPrivacyGuard.containsForbiddenPII(safeKey) else {
            throw LioCriticalAlarmValidationError.containsSensitiveContent(field: "uniqueKey")
        }

        let id = Self.identifierPrefix + [scope.segment, kind.rawValue, safeKey].joined(separator: ".")
        self.identifier = id
        self.alarmUUID = Self.deterministicUUID(for: id)
        self.kind = kind
        self.eventDate = eventDate
        self.fireDate = fireDate
        self.leadMinutes = leadMinutes
        self.title = truncatedTitle
        self.body = truncatedBody
        self.language = language
        self.deepLinkURL = LioLiveActivityDeepLink.validated(deepLinkURL)
            ?? LioLiveActivityDeepLink.defaultURL(for: kind == .hsrDeparture ? .transitCountdown : .attractionEntry)
    }

    /// Preset factory: Palace Museum (故宫) 7 days ahead at 20:00 `Asia/Shanghai`, firing 3 minutes early (`19:57 CST`).
    public static func palaceMuseumTicketDrop(
        visitYear: Int,
        visitMonth: Int,
        visitDay: Int,
        leadMinutes: Int = 3,
        language: LioLanguage = .english,
        scope: LioAttractionReminderScope = LioAttractionReminderScope(account: nil),
        now: Date = .now
    ) throws -> LioCriticalAlarmRequest {
        guard let window = LioBeijingAlarmClock.ticketDropWindow(
            visitYear: visitYear,
            visitMonth: visitMonth,
            visitDay: visitDay,
            advanceDays: 7,
            releaseHour: 20,
            releaseMinute: 0,
            leadMinutes: leadMinutes
        ) else {
            throw LioCriticalAlarmValidationError.invalidSchedule
        }
        let visitStr = String(format: "%04d-%02d-%02d", visitYear, visitMonth, visitDay)
        let releaseClock = LioBeijingAlarmClock.formatClock(window.releaseDate)
        let title = leadMinutes == 3
            ? LioCriticalAlarmCopy.palaceMuseumTitle(language)
            : LioCriticalAlarmCopy.officialVenueTitle(
                venue: LioCriticalAlarmCopy.palaceMuseumVenueName(language),
                leadMinutes: leadMinutes,
                language: language
            )
        let body = LioCriticalAlarmCopy.palaceMuseumBody(
            releaseClock: releaseClock,
            visitDay: visitStr,
            language: language
        )
        return try LioCriticalAlarmRequest(
            scope: scope,
            uniqueKey: "palace-museum.\(visitStr)",
            kind: .palaceMuseumTicketDrop,
            eventDate: window.releaseDate,
            fireDate: window.fireDate,
            leadMinutes: leadMinutes,
            title: title,
            body: body,
            language: language,
            deepLinkURL: LioLiveActivityDeepLink.attractionEntry,
            now: now
        )
    }

    /// Preset factory: China High-Speed Rail departure reminder (default 30 minutes prior in `Asia/Shanghai`).
    public static func hsrDeparture(
        trainCode: String,
        departureStation: String? = nil,
        year: Int,
        month: Int,
        day: Int,
        departureHour: Int,
        departureMinute: Int,
        leadMinutes: Int = 30,
        language: LioLanguage = .english,
        scope: LioAttractionReminderScope = LioAttractionReminderScope(account: nil),
        now: Date = .now
    ) throws -> LioCriticalAlarmRequest {
        guard let validCode = LioLiveActivityPrivacyGuard.validatedTransitCode(trainCode) else {
            throw LioCriticalAlarmValidationError.invalidTransitCode
        }
        if let departureStation,
           !departureStation.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
           LioLiveActivityPrivacyGuard.containsForbiddenPII(departureStation) {
            throw LioCriticalAlarmValidationError.containsSensitiveContent(field: "departureStation")
        }
        guard let window = LioBeijingAlarmClock.hsrDepartureWindow(
            year: year,
            month: month,
            day: day,
            departureHour: departureHour,
            departureMinute: departureMinute,
            leadMinutes: leadMinutes
        ) else {
            throw LioCriticalAlarmValidationError.invalidSchedule
        }
        let clock = LioBeijingAlarmClock.formatClock(window.departureDate)
        let dayKey = LioBeijingAlarmClock.formatDay(window.departureDate)
        let title = LioCriticalAlarmCopy.hsrTitle(
            trainCode: validCode,
            leadMinutes: leadMinutes,
            language: language
        )
        let body = LioCriticalAlarmCopy.hsrBody(
            station: departureStation,
            departureClock: clock,
            language: language
        )
        return try LioCriticalAlarmRequest(
            scope: scope,
            uniqueKey: "\(validCode.lowercased()).\(dayKey).\(departureHour)h\(departureMinute)",
            kind: .hsrDeparture,
            eventDate: window.departureDate,
            fireDate: window.fireDate,
            leadMinutes: leadMinutes,
            title: title,
            body: body,
            language: language,
            deepLinkURL: LioLiveActivityDeepLink.transitCountdown,
            now: now
        )
    }

    public static func deterministicUUID(for identifier: String) -> UUID {
        let digest = Array(SHA256.hash(data: Data(("g2c.alarm.uuid.v1:" + identifier).utf8)))
        var bytes = Array(digest.prefix(16))
        bytes[6] = (bytes[6] & 0x0F) | 0x50 // version 5 marker
        bytes[8] = (bytes[8] & 0x3F) | 0x80 // RFC 4122 variant
        return UUID(uuid: (
            bytes[0], bytes[1], bytes[2], bytes[3],
            bytes[4], bytes[5], bytes[6], bytes[7],
            bytes[8], bytes[9], bytes[10], bytes[11],
            bytes[12], bytes[13], bytes[14], bytes[15]
        ))
    }

    public static func scopePrefix(for scope: LioAttractionReminderScope) -> String {
        identifierPrefix + scope.segment + "."
    }
}

// MARK: - Scheduling Outcome & Fallback Reasons

public nonisolated enum LioCriticalAlarmFallbackReason: String, Equatable, Sendable {
    case alarmKitUnavailable
    case missingUsageDescription
    case alarmKitDenied
    case alarmKitScheduleFailed
}

public nonisolated enum LioCriticalAlarmOutcome: Equatable, Sendable {
    case scheduledAlarmKit(id: String, alarmUUID: UUID, fireDate: Date)
    case scheduledLocalNotificationFallback(
        id: String,
        fireDate: Date,
        reason: LioCriticalAlarmFallbackReason
    )
    case permissionDenied
    case rejected(LioCriticalAlarmValidationError)
    case failed(message: String)
}

// MARK: - Backend Protocols (Testable Across macOS & iOS 17–27)

public nonisolated enum LioAlarmKitAuthResult: Equatable, Sendable {
    case authorized
    case denied
    case unavailable
    case missingUsageDescription
}

public nonisolated protocol LioAlarmKitBackend: Sendable {
    var isSupportedOnCurrentOS: Bool { get }
    func requestAuthorization() async -> LioAlarmKitAuthResult
    func schedule(_ request: LioCriticalAlarmRequest) async throws
    func cancel(alarmUUID: UUID) async
}

public nonisolated protocol LioFallbackNotificationBackend: Sendable {
    func requestAuthorization() async -> Bool
    func schedule(_ request: LioCriticalAlarmRequest) async throws
    func cancel(identifier: String) async
    func pendingIdentifiers() async -> Set<String>
}

// MARK: - Production iOS 26 AlarmKit Backend

#if canImport(AlarmKit) && os(iOS)
@available(iOS 26.0, *)
public nonisolated struct LioCriticalAlarmMetadata: AlarmMetadata, Equatable, Hashable, Sendable {
    public let alarmKindRaw: String
    public let deepLinkPath: String
    public let languageCode: String

    public init(request: LioCriticalAlarmRequest) {
        self.alarmKindRaw = request.kind.rawValue
        self.deepLinkPath = request.deepLinkURL.absoluteString
        self.languageCode = request.language.wireCode
    }
}
#endif

public nonisolated final class LioSystemAlarmKitBackend: LioAlarmKitBackend, Sendable {
    private let hasUsageDescription: @Sendable () -> Bool

    public init(
        hasUsageDescription: @escaping @Sendable () -> Bool = {
            let value = Bundle.main.object(forInfoDictionaryKey: "NSAlarmKitUsageDescription") as? String
            return value?.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty == false
        }
    ) {
        self.hasUsageDescription = hasUsageDescription
    }

    public var isSupportedOnCurrentOS: Bool {
        #if canImport(AlarmKit) && os(iOS)
        if #available(iOS 26.0, *) {
            return true
        }
        return false
        #else
        return false
        #endif
    }

    public func requestAuthorization() async -> LioAlarmKitAuthResult {
        #if canImport(AlarmKit) && os(iOS)
        guard #available(iOS 26.0, *) else { return .unavailable }
        guard hasUsageDescription() else { return .missingUsageDescription }
        return await requestAuthorizationV26()
        #else
        return .unavailable
        #endif
    }

    public func schedule(_ request: LioCriticalAlarmRequest) async throws {
        #if canImport(AlarmKit) && os(iOS)
        guard #available(iOS 26.0, *), hasUsageDescription() else {
            throw LioCriticalAlarmValidationError.invalidSchedule
        }
        try await scheduleV26(request)
        #else
        throw LioCriticalAlarmValidationError.invalidSchedule
        #endif
    }

    public func cancel(alarmUUID: UUID) async {
        #if canImport(AlarmKit) && os(iOS)
        guard #available(iOS 26.0, *), hasUsageDescription() else { return }
        await cancelV26(alarmUUID: alarmUUID)
        #else
        _ = alarmUUID
        #endif
    }

    #if canImport(AlarmKit) && os(iOS)
    @available(iOS 26.0, *)
    private func requestAuthorizationV26() async -> LioAlarmKitAuthResult {
        let manager = AlarmManager.shared
        switch manager.authorizationState {
        case .authorized:
            return .authorized
        case .denied:
            return .denied
        case .notDetermined:
            do {
                let state = try await manager.requestAuthorization()
                return state == .authorized ? .authorized : .denied
            } catch {
                return .denied
            }
        @unknown default:
            return .unavailable
        }
    }

    @available(iOS 26.0, *)
    private func scheduleV26(_ request: LioCriticalAlarmRequest) async throws {
        let alert: AlarmPresentation.Alert
        if #available(iOS 26.1, *) {
            alert = AlarmPresentation.Alert(
                title: LocalizedStringResource(stringLiteral: request.title)
            )
        } else {
            // iOS 26.0 uses the initial Alert signature; only entered on 26.0 devices.
            alert = Self.makeLegacyV260Alert(
                title: request.title,
                stopTitle: LioCriticalAlarmCopy.stopActionLabel(request.language)
            )
        }
        let presentation = AlarmPresentation(alert: alert)
        let tint = LioLiveActivityColorPalette.color(LioLiveActivityColorPalette.lightVermilion)
        let attributes = AlarmAttributes<LioCriticalAlarmMetadata>(
            presentation: presentation,
            metadata: LioCriticalAlarmMetadata(request: request),
            tintColor: tint
        )
        let configuration = AlarmManager.AlarmConfiguration<LioCriticalAlarmMetadata>.alarm(
            schedule: .fixed(request.fireDate),
            attributes: attributes,
            sound: .default
        )
        _ = try await AlarmManager.shared.schedule(id: request.alarmUUID, configuration: configuration)
    }

    @available(iOS 26.0, *)
    @available(iOS, deprecated: 26.1)
    private static func makeLegacyV260Alert(title: String, stopTitle: String) -> AlarmPresentation.Alert {
        let stopButton = AlarmButton(
            text: LocalizedStringResource(stringLiteral: stopTitle),
            textColor: .white,
            systemImageName: "checkmark"
        )
        return AlarmPresentation.Alert(
            title: LocalizedStringResource(stringLiteral: title),
            stopButton: stopButton
        )
    }

    @available(iOS 26.0, *)
    private func cancelV26(alarmUUID: UUID) async {
        try? AlarmManager.shared.cancel(id: alarmUUID)
    }
    #endif
}

// MARK: - Production UNUserNotificationCenter Fallback Backend (iOS 17–25 & Degraded Environments)

public nonisolated final class LioSystemFallbackNotificationBackend: LioFallbackNotificationBackend, Sendable {
    public init() {}

    public func requestAuthorization() async -> Bool {
        #if canImport(UserNotifications)
        return (try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound])) ?? false
        #else
        return false
        #endif
    }

    public func schedule(_ request: LioCriticalAlarmRequest) async throws {
        #if canImport(UserNotifications)
        let content = UNMutableNotificationContent()
        content.title = request.title
        content.body = request.body
        content.sound = .default
        #if os(iOS)
        content.interruptionLevel = .timeSensitive
        #endif
        let parts = LioBeijingAlarmClock.beijingComponents(from: request.fireDate)
        var triggerParts = DateComponents()
        triggerParts.calendar = LioBeijingAlarmClock.calendar
        triggerParts.timeZone = LioBeijingAlarmClock.timeZone
        triggerParts.year = parts.year
        triggerParts.month = parts.month
        triggerParts.day = parts.day
        triggerParts.hour = parts.hour
        triggerParts.minute = parts.minute
        triggerParts.second = parts.second ?? 0
        let trigger = UNCalendarNotificationTrigger(dateMatching: triggerParts, repeats: false)
        let unRequest = UNNotificationRequest(identifier: request.identifier, content: content, trigger: trigger)
        try await UNUserNotificationCenter.current().add(unRequest)
        #else
        throw LioCriticalAlarmValidationError.invalidSchedule
        #endif
    }

    public func cancel(identifier: String) async {
        #if canImport(UserNotifications)
        UNUserNotificationCenter.current().removePendingNotificationRequests(withIdentifiers: [identifier])
        UNUserNotificationCenter.current().removeDeliveredNotifications(withIdentifiers: [identifier])
        #else
        _ = identifier
        #endif
    }

    public func pendingIdentifiers() async -> Set<String> {
        #if canImport(UserNotifications)
        let pending = await UNUserNotificationCenter.current().pendingNotificationRequests()
        return Set(pending.map(\.identifier))
        #else
        return []
        #endif
    }
}

// MARK: - Zero-PII Account-Scoped Alarm Ledger (Ensures AlarmKit Purge Completeness)

/// Persists only `(accountScopeSegment -> [alarmIdentifier])` so `purgeAccountAlarms(scope:)`
/// reliably cancels iOS 26 `AlarmKit` alarms (which do not live in `UNUserNotificationCenter`)
/// alongside any fallback local notifications, without ever storing PII.
public nonisolated final class LioCriticalAlarmLedger: @unchecked Sendable {
    public static let storageKey = "g2c.critical_alarm.ledger.v1"

    private let lock = NSLock()
    private let store: any LioSharedKeyValueStore

    public init(store: any LioSharedKeyValueStore = LioAppGroupDefaultsStore(defaults: .standard)) {
        self.store = store
    }

    public func record(identifier: String, scopeSegment: String) {
        guard let validScope = LioSharedQuickJourneyState.validatedScopeSegment(scopeSegment),
              identifier.hasPrefix(LioCriticalAlarmRequest.identifierPrefix + validScope + ".") else {
            return
        }
        lock.lock()
        defer { lock.unlock() }
        var map = loadLocked()
        var ids = Set(map[validScope] ?? [])
        ids.insert(identifier)
        map[validScope] = ids.sorted()
        saveLocked(map)
    }

    public func remove(identifier: String) {
        lock.lock()
        defer { lock.unlock() }
        var map = loadLocked()
        var mutated = false
        for (scope, list) in map {
            let filtered = list.filter { $0 != identifier }
            if filtered.count != list.count {
                mutated = true
                if filtered.isEmpty {
                    map.removeValue(forKey: scope)
                } else {
                    map[scope] = filtered
                }
            }
        }
        if mutated {
            saveLocked(map)
        }
    }

    public func identifiers(forScope scope: LioAttractionReminderScope) -> Set<String> {
        lock.lock()
        defer { lock.unlock() }
        let prefix = LioCriticalAlarmRequest.scopePrefix(for: scope)
        let entries = loadLocked()[scope.segment] ?? []
        return Set(entries.filter { $0.hasPrefix(prefix) })
    }

    public func clearScope(_ scope: LioAttractionReminderScope) {
        lock.lock()
        defer { lock.unlock() }
        var map = loadLocked()
        if map.removeValue(forKey: scope.segment) != nil {
            saveLocked(map)
        }
    }

    private func loadLocked() -> [String: [String]] {
        guard let data = store.data(forKey: Self.storageKey),
              let decoded = try? JSONDecoder().decode([String: [String]].self, from: data) else {
            return [:]
        }
        return decoded
    }

    private func saveLocked(_ map: [String: [String]]) {
        if map.isEmpty {
            store.removeObject(forKey: Self.storageKey)
        } else if let data = try? JSONEncoder().encode(map) {
            store.set(data, forKey: Self.storageKey)
        }
    }
}

// MARK: - Unified LioCriticalAlarmScheduler

/// Coordinates silence-bypassing critical alarms for official venue ticket drops (Palace Museum 7d 20:00 CST - 3m)
/// and China HSR departures (-30m CST).
///
/// Uses iOS 26 `AlarmKit` when available and authorized, and automatically degrades to time-sensitive
/// `UNUserNotificationCenter` local notifications (with explicit `Asia/Shanghai` calendar triggers) on
/// iOS 17–25, simulator/macOS, missing plist description, or denied AlarmKit authorization.
public nonisolated final class LioCriticalAlarmScheduler: Sendable {
    private let alarmKit: any LioAlarmKitBackend
    private let fallbackNotifications: any LioFallbackNotificationBackend
    private let ledger: LioCriticalAlarmLedger

    public init(
        alarmKit: any LioAlarmKitBackend = LioSystemAlarmKitBackend(),
        fallbackNotifications: any LioFallbackNotificationBackend = LioSystemFallbackNotificationBackend(),
        ledger: LioCriticalAlarmLedger = LioCriticalAlarmLedger()
    ) {
        self.alarmKit = alarmKit
        self.fallbackNotifications = fallbackNotifications
        self.ledger = ledger
    }

    private static func extractScopeSegment(from identifier: String) -> String? {
        guard identifier.hasPrefix(LioCriticalAlarmRequest.identifierPrefix) else { return nil }
        let rest = identifier.dropFirst(LioCriticalAlarmRequest.identifierPrefix.count)
        guard let dot = rest.firstIndex(of: ".") else { return nil }
        return LioSharedQuickJourneyState.validatedScopeSegment(String(rest[..<dot]))
    }

    public func schedule(
        _ request: LioCriticalAlarmRequest,
        now: Date = .now
    ) async -> LioCriticalAlarmOutcome {
        guard request.fireDate > now else {
            return .rejected(.pastFireDate)
        }
        guard !LioLiveActivityPrivacyGuard.containsForbiddenPII(request.title),
              !LioLiveActivityPrivacyGuard.containsForbiddenPII(request.body) else {
            return .rejected(.containsSensitiveContent(field: "request"))
        }

        let fallbackReason: LioCriticalAlarmFallbackReason
        if alarmKit.isSupportedOnCurrentOS {
            switch await alarmKit.requestAuthorization() {
            case .authorized:
                do {
                    try await alarmKit.schedule(request)
                    // Record in zero-PII ledger so sign-out/deletion purges AlarmKit alarms even with 0 fallback notifications.
                    if let scopeSegment = Self.extractScopeSegment(from: request.identifier) {
                        ledger.record(identifier: request.identifier, scopeSegment: scopeSegment)
                    }
                    // Clear any stale local notification for the same alarm identifier to avoid double alerts.
                    await fallbackNotifications.cancel(identifier: request.identifier)
                    return .scheduledAlarmKit(
                        id: request.identifier,
                        alarmUUID: request.alarmUUID,
                        fireDate: request.fireDate
                    )
                } catch {
                    fallbackReason = .alarmKitScheduleFailed
                }
            case .missingUsageDescription:
                fallbackReason = .missingUsageDescription
            case .denied:
                fallbackReason = .alarmKitDenied
            case .unavailable:
                fallbackReason = .alarmKitUnavailable
            }
        } else {
            fallbackReason = .alarmKitUnavailable
        }

        guard await fallbackNotifications.requestAuthorization() else {
            return .permissionDenied
        }
        do {
            try await fallbackNotifications.schedule(request)
            if let scopeSegment = Self.extractScopeSegment(from: request.identifier) {
                ledger.record(identifier: request.identifier, scopeSegment: scopeSegment)
            }
            return .scheduledLocalNotificationFallback(
                id: request.identifier,
                fireDate: request.fireDate,
                reason: fallbackReason
            )
        } catch {
            return .failed(message: error.localizedDescription)
        }
    }

    public func cancel(_ request: LioCriticalAlarmRequest) async {
        await alarmKit.cancel(alarmUUID: request.alarmUUID)
        await fallbackNotifications.cancel(identifier: request.identifier)
        ledger.remove(identifier: request.identifier)
    }

    /// Account-scoped cleanup on sign-out or account deletion: removes the UNION of all scheduled
    /// AlarmKit ledger identifiers AND pending fallback notification identifiers belonging to `scope`,
    /// without touching other accounts on the same device.
    public func purgeAccountAlarms(scope: LioAttractionReminderScope) async -> Int {
        let prefix = LioCriticalAlarmRequest.scopePrefix(for: scope)
        let fromLedger = ledger.identifiers(forScope: scope)
        let fromFallback = await fallbackNotifications.pendingIdentifiers().filter { $0.hasPrefix(prefix) }
        let unionIDs = fromLedger.union(fromFallback).sorted()
        for id in unionIDs {
            await alarmKit.cancel(alarmUUID: LioCriticalAlarmRequest.deterministicUUID(for: id))
            await fallbackNotifications.cancel(identifier: id)
        }
        ledger.clearScope(scope)
        return unionIDs.count
    }
}
