import Foundation
import Observation
#if canImport(AlarmKit) && os(iOS)
import AlarmKit
#endif

// MARK: - Verified Official-Only Venue Catalog (ADR-0018 Zero Commission)

public enum LioProactive2OfficialVenueCatalog {
    /// Core flagship venues locked to `officialOnly: true, partnerLinks: false` matching `attraction_booking_rules.v1.json`.
    public static let flagshipVenues: [LioProactive2OfficialVenueRule] = [
        LioProactive2OfficialVenueRule(
            id: "beijing.palace-museum",
            name: LioProactive2Copy(
                en: "The Palace Museum", zh: "故宫博物院", fr: "Cité interdite", ja: "故宮博物院",
                ru: "Гугун", es: "Ciudad Prohibida", ko: "고궁박물원", de: "Verbotene Stadt"
            ),
            windowDays: 7, releaseHourCST: 20, releaseMinuteCST: 0,
            officialURL: URL(string: "https://ticket.dpm.org.cn/")!,
            officialOnly: true, partnerLinks: false, closedWeekday: 2
        ),
        LioProactive2OfficialVenueRule(
            id: "beijing.national-museum",
            name: LioProactive2Copy(
                en: "National Museum of China", zh: "中国国家博物馆", fr: "Musée national de Chine", ja: "中国国家博物館",
                ru: "Национальный музей Китая", es: "Museo Nacional de China", ko: "중국국가박물관", de: "Chinesisches Nationalmuseum"
            ),
            windowDays: 7, releaseHourCST: 17, releaseMinuteCST: 0,
            officialURL: URL(string: "https://www.chnmuseum.cn/")!,
            officialOnly: true, partnerLinks: false, closedWeekday: 2
        ),
        LioProactive2OfficialVenueRule(
            id: "xian.shaanxi-history-museum",
            name: LioProactive2Copy(
                en: "Shaanxi History Museum", zh: "陕西历史博物馆", fr: "Musée d’histoire du Shaanxi", ja: "陝西歴史博物館",
                ru: "Исторический музей Шэньси", es: "Museo de Historia de Shaanxi", ko: "산시역사박물관", de: "Geschichtsmuseum Shaanxi"
            ),
            windowDays: 5, releaseHourCST: 17, releaseMinuteCST: 0,
            officialURL: URL(string: "https://www.sxhm.com/guide.html")!,
            officialOnly: true, partnerLinks: false, closedWeekday: 2
        ),
        LioProactive2OfficialVenueRule(
            id: "suzhou.suzhou-museum",
            name: LioProactive2Copy(
                en: "Suzhou Museum (Main)", zh: "苏州博物馆本馆", fr: "Musée de Suzhou", ja: "蘇州博物館本館",
                ru: "Музей Сучжоу", es: "Museo de Suzhou", ko: "쑤저우 박물관 본관", de: "Suzhou-Museum (Hauptgebäude)"
            ),
            windowDays: 7, releaseHourCST: 8, releaseMinuteCST: 0,
            officialURL: URL(string: "https://www.szmuseum.com/News/Index/OpenGuide")!,
            officialOnly: true, partnerLinks: false, closedWeekday: 2
        ),
        LioProactive2OfficialVenueRule(
            id: "sichuan.sanxingdui-museum",
            name: LioProactive2Copy(
                en: "Sanxingdui Museum", zh: "三星堆博物馆", fr: "Musée de Sanxingdui", ja: "三星堆博物館",
                ru: "Музей Саньсиндуй", es: "Museo de Sanxingdui", ko: "삼성퇴 박물관", de: "Sanxingdui-Museum"
            ),
            windowDays: 5, releaseHourCST: 20, releaseMinuteCST: 0,
            officialURL: URL(string: "https://www.sxd.cn/")!,
            officialOnly: true, partnerLinks: false, closedWeekday: nil // Open on Mondays!
        ),
        LioProactive2OfficialVenueRule(
            id: "shanghai.shanghai-museum-east",
            name: LioProactive2Copy(
                en: "Shanghai Museum East", zh: "上海博物馆东馆", fr: "Musée de Shanghai Est", ja: "上海博物館東館",
                ru: "Шанхайский музей (Восток)", es: "Museo de Shanghái Este", ko: "상하이박물관 동관", de: "Shanghai-Museum Ost"
            ),
            windowDays: 7, releaseHourCST: 12, releaseMinuteCST: 0,
            officialURL: URL(string: "https://www.shanghaimuseum.net/")!,
            officialOnly: true, partnerLinks: false, closedWeekday: 3 // Closed Tuesdays!
        )
    ]

    public static func venue(id: String) -> LioProactive2OfficialVenueRule? {
        flagshipVenues.first { $0.id == id }
    }
}

// MARK: - AlarmKit 15-Minute Adapter & Graceful iOS 17-25 Fallback

public enum LioProactive2AlarmDeliveryBackend: String, Equatable, Sendable {
    case alarmKitSilenceBypass = "alarmkit_silence_bypass"
    case timeSensitiveNotificationFallback = "time_sensitive_notification_fallback"
}

public enum LioProactive2AlarmCapability: Equatable, Sendable {
    case alarmKitAuthorized
    case alarmKitDenied
    case missingUsageDescription
    case legacyOSBelow26
}

public enum LioProactive2AlarmKitAuthState: Equatable, Sendable {
    case authorized
    case denied
    case notDetermined
}

public struct LioProactive2ScheduledAlarmPlan: Equatable, Sendable {
    public let alarmID: String
    public let dedupeKey: String
    public let scenario: LioProactive2ScenarioID
    public let backend: LioProactive2AlarmDeliveryBackend
    public let eventDate: Date
    public let fireDate: Date
    public let leadMinutes: Int
    public let beijingFireClock: String
    public let localFireClock: String
    public let supersedesLegacyReminderID: String?
    public let officialURL: URL?
    public let zeroCommissionAttested: Bool
}

public enum LioProactive2Alarm15mAdapter {
    public static let defaultTicketDropLeadMinutes = 15
    public static let usageDescriptionKey = "NSAlarmKitUsageDescription"

    /// Deterministic scenario prefix used in every scheduled alarm identifier so `muteKind` cancels cleanly.
    public static func alarmPrefix(for scenario: LioProactive2ScenarioID) -> String {
        "g2c.proactive2.\(scenario.rawValue.lowercased())."
    }

    /// Detects runtime AlarmKit capability against Info.plist `NSAlarmKitUsageDescription`, OS version (>= iOS 26),
    /// and authorization state, gracefully degrading to `.timeSensitiveNotificationFallback` whenever unavailable.
    public static func detectRuntimeCapability(
        infoDictionary: [String: Any]? = Bundle.main.infoDictionary,
        authorizationState: LioProactive2AlarmKitAuthState? = nil
    ) -> LioProactive2AlarmCapability {
        let rawDesc = (infoDictionary?[usageDescriptionKey] as? String)?
            .trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        guard !rawDesc.isEmpty else {
            return .missingUsageDescription
        }
        #if canImport(AlarmKit) && os(iOS)
        if #available(iOS 26.0, *) {
            switch authorizationState {
            case .authorized:
                return .alarmKitAuthorized
            case .denied, .notDetermined, .none:
                return .alarmKitDenied
            }
        } else {
            return .legacyOSBelow26
        }
        #else
        return .legacyOSBelow26
        #endif
    }

    public static func selectBackend(for capability: LioProactive2AlarmCapability) -> LioProactive2AlarmDeliveryBackend {
        switch capability {
        case .alarmKitAuthorized:
            return .alarmKitSilenceBypass
        case .alarmKitDenied, .missingUsageDescription, .legacyOSBelow26:
            return .timeSensitiveNotificationFallback
        }
    }

    public static func formatClock(_ date: Date, timeZone: TimeZone) -> String {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = timeZone
        cal.locale = Locale(identifier: "en_US_POSIX")
        let comps = cal.dateComponents(in: timeZone, from: date)
        return String(format: "%02d:%02d", comps.hour ?? 0, comps.minute ?? 0)
    }

    /// Schedules a `T-15m` official-channel venue ticket-drop plan using authoritative `Asia/Shanghai` clock math
    /// and computes both Beijing time and the traveler's current device local clock.
    public static func planOfficialVenueTicketDrop15m(
        venue: LioProactive2OfficialVenueRule,
        visitYear: Int,
        visitMonth: Int,
        visitDay: Int,
        now: Date,
        deviceTimeZone: TimeZone = .current,
        capability: LioProactive2AlarmCapability,
        leadMinutes: Int = defaultTicketDropLeadMinutes
    ) -> LioProactive2ScheduledAlarmPlan? {
        guard !venue.partnerLinks, venue.officialURL.scheme?.lowercased() == "https" else {
            return nil
        }
        guard let window = LioBeijingAlarmClock.ticketDropWindow(
            visitYear: visitYear,
            visitMonth: visitMonth,
            visitDay: visitDay,
            advanceDays: venue.windowDays,
            releaseHour: venue.releaseHourCST,
            releaseMinute: venue.releaseMinuteCST,
            leadMinutes: leadMinutes
        ) else {
            return nil
        }
        guard window.fireDate > now else { return nil }
        let visitDayISO = String(format: "%04d-%02d-%02d", visitYear, visitMonth, visitDay)
        let dedupe = "booking_release_alarm15:\(venue.id):\(visitDayISO)"
        return LioProactive2ScheduledAlarmPlan(
            alarmID: "\(alarmPrefix(for: .s03TicketDropAlarm15m))alarm15.\(venue.id).\(visitDayISO)",
            dedupeKey: dedupe,
            scenario: .s03TicketDropAlarm15m,
            backend: selectBackend(for: capability),
            eventDate: window.releaseDate,
            fireDate: window.fireDate,
            leadMinutes: leadMinutes,
            beijingFireClock: LioBeijingAlarmClock.formatClock(window.fireDate),
            localFireClock: formatClock(window.fireDate, timeZone: deviceTimeZone),
            supersedesLegacyReminderID: "g2c.attraction.legacy10m.\(venue.id).\(visitDayISO)",
            officialURL: venue.officialURL,
            zeroCommissionAttested: venue.officialOnly && !venue.partnerLinks
        )
    }

    /// Computes S09 departure tax-refund fire time: T-12h shifted to 20:30 CST the night before if inside 22:00-07:30.
    public static func planTaxRefundCheck12h(
        departureDate: Date,
        now: Date,
        deviceTimeZone: TimeZone = .current,
        capability: LioProactive2AlarmCapability
    ) -> LioProactive2ScheduledAlarmPlan? {
        let rawFire = departureDate.addingTimeInterval(-12 * 3600)
        let bj = LioBeijingAlarmClock.beijingComponents(from: rawFire)
        let minuteOfDay = (bj.hour ?? 0) * 60 + (bj.minute ?? 0)
        let fireDate: Date
        if minuteOfDay >= 22 * 60,
           let shifted = LioBeijingAlarmClock.date(
               year: bj.year ?? 2027, month: bj.month ?? 1, day: bj.day ?? 1, hour: 20, minute: 30
           ) {
            fireDate = shifted
        } else if minuteOfDay < 7 * 60 + 30,
                  let prevDay = LioBeijingAlarmClock.calendar.date(byAdding: .day, value: -1, to: rawFire) {
            let p = LioBeijingAlarmClock.beijingComponents(from: prevDay)
            fireDate = LioBeijingAlarmClock.date(
                year: p.year ?? 2027, month: p.month ?? 1, day: p.day ?? 1, hour: 20, minute: 30
            ) ?? rawFire
        } else {
            fireDate = rawFire
        }
        guard fireDate > now else { return nil }
        let depDay = LioBeijingAlarmClock.formatDay(departureDate)
        return LioProactive2ScheduledAlarmPlan(
            alarmID: "\(alarmPrefix(for: .s09DepartureTaxRefund12h))taxrefund.\(depDay)",
            dedupeKey: "tax_refund_exit_12h:\(depDay)",
            scenario: .s09DepartureTaxRefund12h,
            backend: selectBackend(for: capability),
            eventDate: departureDate,
            fireDate: fireDate,
            leadMinutes: 720,
            beijingFireClock: LioBeijingAlarmClock.formatClock(fireDate),
            localFireClock: formatClock(fireDate, timeZone: deviceTimeZone),
            supersedesLegacyReminderID: nil,
            officialURL: nil,
            zeroCommissionAttested: true
        )
    }

    /// Schedules S05 240h transit exit T-24h / T-6h local reminder (T-6h allowed to use AlarmKit silence bypass).
    public static func planTransit240hExit(
        exitDeadline: Date,
        hoursBefore: Int,
        now: Date,
        deviceTimeZone: TimeZone = .current,
        capability: LioProactive2AlarmCapability
    ) -> LioProactive2ScheduledAlarmPlan? {
        guard hoursBefore == 24 || hoursBefore == 6 else { return nil }
        let fireDate = exitDeadline.addingTimeInterval(-Double(hoursBefore) * 3600)
        guard fireDate > now else { return nil }
        let dayKey = LioBeijingAlarmClock.formatDay(exitDeadline)
        let backend: LioProactive2AlarmDeliveryBackend = hoursBefore == 6
            ? selectBackend(for: capability)
            : .timeSensitiveNotificationFallback
        return LioProactive2ScheduledAlarmPlan(
            alarmID: "\(alarmPrefix(for: .s05Transit240hExit))transit240h.\(dayKey).\(hoursBefore)h",
            dedupeKey: "transit240h_exit:\(dayKey):\(hoursBefore)h",
            scenario: .s05Transit240hExit,
            backend: backend,
            eventDate: exitDeadline,
            fireDate: fireDate,
            leadMinutes: hoursBefore * 60,
            beijingFireClock: LioBeijingAlarmClock.formatClock(fireDate),
            localFireClock: formatClock(fireDate, timeZone: deviceTimeZone),
            supersedesLegacyReminderID: nil,
            officialURL: URL(string: "https://www.nia.gov.cn/n741440/n741577/c1731205/content.html"),
            zeroCommissionAttested: true
        )
    }
}

// MARK: - 1.8s Captive-Portal Auto-Offline Survival Coordinator (S07b)

@MainActor
@Observable
public final class LioProactive2OfflineCaptiveCoordinator {
    public private(set) var breaker: LioCaptivePortalBreaker
    public private(set) var isProbeInFlight = false
    public private(set) var lastFailureReason: LioCaptiveFailureReason?
    public private(set) var probeCount = 0
    private var stateGeneration: UInt64 = 0

    public init(initialState: LioConnectivityState = .online) {
        self.breaker = LioCaptivePortalBreaker(initialState: initialState)
    }

    public var usesOfflineSurvival: Bool {
        breaker.usesOfflineSurvival
    }

    public func handleSystemPathChange(satisfied: Bool, at now: Date = .now) {
        stateGeneration &+= 1
        let next = breaker.applySystemPath(satisfied: satisfied, at: now)
        if case .captiveOrDegraded(let reason) = next {
            lastFailureReason = reason
        } else if next == .online {
            lastFailureReason = nil
        }
    }

    /// Runs a bounded 1.8s probe with re-entry, generation staleness, and exponential-backoff protection.
    /// If the OS path transitions to `.offline` (or changes generation) while suspended, stale probe results are discarded.
    @discardableResult
    public func runAutomaticProbeIfAllowed(
        at now: Date = .now,
        force: Bool = false,
        timeoutSeconds: TimeInterval = LioCaptivePortalBreaker.timeoutSeconds,
        probe: @escaping @Sendable () async -> LioConnectivityProbeOutcome,
        sleep: @escaping @Sendable (TimeInterval) async throws -> Void = { seconds in
            try await Task.sleep(nanoseconds: UInt64(max(0, seconds) * 1_000_000_000))
        }
    ) async -> LioConnectivityState {
        guard !isProbeInFlight, breaker.canProbe(at: now, force: force) else {
            return breaker.state
        }
        let capturedGeneration = stateGeneration
        isProbeInFlight = true
        probeCount += 1
        defer { isProbeInFlight = false }

        let result = await LioCaptivePortalBreaker.runBoundedProbe(
            timeoutSeconds: timeoutSeconds,
            probe: probe,
            sleep: sleep
        )
        // Guard against stale results overwriting a newer `.offline` or path transition that occurred mid-probe.
        guard stateGeneration == capturedGeneration, breaker.state != .offline else {
            return breaker.state
        }
        switch result {
        case .outcome(let outcome):
            let state = breaker.applyProbeOutcome(outcome, at: now)
            if case .captiveOrDegraded(let reason) = state {
                lastFailureReason = reason
            } else if state == .online {
                lastFailureReason = nil
            }
            return state
        case .timedOut1800ms:
            let state = breaker.recordTimeout(at: now)
            lastFailureReason = .timeout1800ms
            return state
        case .cancelled:
            return breaker.state
        }
    }
}

// MARK: - Offline Chinese ShowCard Factory (S01 / S04 / S06 / S09 / S10)

public enum LioProactive2ShowCardFactory {
    public static func lateHotelHoldCard(
        flightCode: String,
        estimatedArrivalClock: String,
        language: LioLanguage
    ) -> LioProactive2OfflineShowCard {
        let safeCode = LioLiveActivityPrivacyGuard.validatedTransitCode(flightCode) ?? "FLIGHT"
        let body = "您好！我预订了贵酒店今晚的房间，因搭乘的 \(safeCode) 航班延误，预计将于次日凌晨 \(estimatedArrivalClock) 后抵达办理入住。恳请务必为我保留房间，不要按未到（No-Show）取消。预订人拼音：[请本机手动填入] / 预订号：[请本机手动填入]。非常感谢！"
        let gloss = LioProactive2Copy(
            en: "Hello! My flight \(safeCode) is delayed past midnight (est. \(estimatedArrivalClock)). Please hold my reserved room and do not cancel as a no-show. Thank you!",
            zh: "已为您生成礼貌中文晚到留房沟通模板，可复制或出示给工作人员代拨酒店前台。",
            fr: "Bonjour ! Mon vol \(safeCode) est retardé après minuit (arrivée est. \(estimatedArrivalClock)). Merci de conserver ma chambre sans annulation no-show.",
            ja: "こんにちは。搭乗便 \(safeCode) が深夜着に遅延しています（到着予定 \(estimatedArrivalClock)）。ノーショー扱いとせず客室を保持してください。",
            ru: "Здравствуйте! Мой рейс \(safeCode) задерживается за полночь (около \(estimatedArrivalClock)). Пожалуйста, сохраните мой номер без отмены no-show.",
            es: "¡Hola! Mi vuelo \(safeCode) llega pasada la medianoche (aprox. \(estimatedArrivalClock)). Por favor, mantengan mi habitación sin cancelar por no-show.",
            ko: "안녕하세요! 항공편 \(safeCode) 지연으로 자정 이후(예상 \(estimatedArrivalClock)) 도착합니다. 노쇼 취소 없이 객실을 유지해 주세요.",
            de: "Hallo! Mein Flug \(safeCode) verspätet sich über Mitternacht (ca. \(estimatedArrivalClock)). Bitte halten Sie mein Zimmer ohne No-Show-Stornierung frei."
        ).text(language)
        return LioProactive2OfflineShowCard(
            chineseHeadline: "晚到留房说明（请勿取消）",
            chineseBody: body,
            travelerGloss: gloss,
            note: LioProactive2Copy(
                en: "Zero PII auto-inserted — add your name/booking code locally only when sending.",
                zh: "默认零隐私字段——仅在您本机发送前自行补充预订人拼音或确认号。",
                fr: "Aucune donnée personnelle insérée automatiquement.",
                ja: "個人情報は自動挿入されません。送信前にご自身で追記してください。",
                ru: "Личные данные не подставляются автоматически.",
                es: "Sin datos personales automáticos; añádelos solo al enviar.",
                ko: "개인정보는 자동 입력되지 않습니다. 전송 시 직접 입력하세요.",
                de: "Keine PII automatisch eingefügt — Daten nur lokal beim Senden ergänzen."
            ).text(language)
        )
    }

    public static func sfLuggageFrontDeskCard(language: LioLanguage) -> LioProactive2OfflineShowCard {
        let gloss = LioProactive2Copy(
            en: "Hello, I check out tomorrow and would like to send my suitcase via SF Express to the airport/HSR station. I have my physical passport and left the suitcase unlocked for open-box inspection.",
            zh: "出示给酒店前台协助预约顺丰寄件（依法须实名登记及开箱验视，绝不写房号）。",
            fr: "Bonjour, je pars demain et souhaite envoyer ma valise par SF Express. J’ai mon passeport physique et la valise n’est pas scellée pour inspection.",
            ja: "明日チェックアウトです。順豊（SF Express）で空港・駅へ荷物を送りたいです。実物パスポートがあり、開封検査のため施錠していません。",
            ru: "Здравствуйте, завтра выезжаю и хочу отправить чемодан через SF Express. Паспорт при мне, чемодан открыт для обязательного досмотра.",
            es: "Hola, hago check-out mañana y quiero enviar mi maleta por SF Express. Tengo mi pasaporte físico y la maleta está abierta para inspección.",
            ko: "안녕하세요, 내일 체크아웃하며 순펑(SF Express)으로 공항·역에 캐리어를 보내고 싶습니다. 실물 여권이 있고 개봉 검사를 위해 잠그지 않았습니다.",
            de: "Hallo, ich checke morgen aus und möchte meinen Koffer per SF Express senden. Mein Pass liegt bereit und der Koffer ist für die Öffnungskontrolle unverschlossen."
        ).text(language)
        return LioProactive2OfflineShowCard(
            chineseHeadline: "请前台协助叫顺丰寄行李",
            chineseBody: "您好，我明天退房，想用顺丰把行李寄到机场/高铁站/下一家酒店，请问可以麻烦前台帮我下单并告知收件地址格式吗？我带了实体护照，箱子还没封口方便快递员开箱验视。谢谢！",
            travelerGloss: gloss,
            note: LioProactive2Copy(
                en: "Never write your hotel room number on waybills; keep power banks in carry-on.",
                zh: "严禁写入房号；充电宝/锂电池禁寄航空件。",
                fr: "N’indiquez jamais votre numéro de chambre ; gardez les batteries en cabine.",
                ja: "部屋番号の記載厳禁・モバイルバッテリーは機内持ち込みへ。",
                ru: "Не указывайте номер комнаты; пауэрбанки берите в ручную кладь.",
                es: "Nunca escribas tu número de habitación; lleva las baterías contigo.",
                ko: "객실 번호 기재 금지 · 보조배터리는 기내 휴대하세요.",
                de: "Keine Zimmernummer angeben; Powerbanks im Handgepäck behalten."
            ).text(language)
        )
    }

    public static func hsrManualLaneCard(trainCode: String, language: LioLanguage) -> LioProactive2OfflineShowCard {
        let safeCode = LioLiveActivityPrivacyGuard.validatedTransitCode(trainCode) ?? "G12"
        return LioProactive2OfflineShowCard(
            chineseHeadline: "外籍护照人工通道求助",
            chineseBody: "您好！我是持外国护照乘车的旅客，乘坐 \(safeCode) 次列车，电子闸机无法识别护照，请问最右侧的「人工验票通道」在哪里？谢谢！",
            travelerGloss: LioProactive2Localization.manualPassportLaneHint.text(language),
            note: LioProactive2Localization.checkOverheadLEDColor.text(language)
        )
    }

    public static func customsTaxRefundCard(language: LioLanguage) -> LioProactive2OfflineShowCard {
        let gloss = LioProactive2Copy(
            en: "Excuse me, where is the landside Customs Departure Tax Refund verification counter? I need to verify my sealed items before checking my bags.",
            zh: "用于机场陆侧寻找海关离境退税验核柜台（先核验再托运）。",
            fr: "Excusez-moi, où se trouve le comptoir de validation douanière Tax-Free avant l’enregistrement des bagages ?",
            ja: "すみません、手荷物預け入れ前に手続きする出発ロビーの税関免税確認カウンターはどこですか？",
            ru: "Подскажите, где находится стойка таможенной проверки Tax-Free до сдачи багажа?",
            es: "Disculpe, ¿dónde está el mostrador de verificación de Aduanas Tax-Free antes de facturar?",
            ko: "실례합니다, 수하물 위탁 전에 방문하는 출국장 세관 면세 환급 확인 카운터가 어디인가요?",
            de: "Entschuldigung, wo befindet sich der Zollschalter für die Tax-Free-Prüfung vor der Gepäckaufgabe?"
        ).text(language)
        return LioProactive2OfflineShowCard(
            chineseHeadline: "寻找海关离境退税柜台",
            chineseBody: "您好！我有需要托运的离境退税商品（未拆封），请问值机前办理「海关离境退税验核盖章」的柜台在哪里？谢谢！",
            travelerGloss: gloss,
            note: LioProactive2Copy(
                en: "Keep sealed Tax-Free bags unopened until Customs inspection is complete.",
                zh: "海关核验完成前切勿拆开「一单一包」封袋。",
                fr: "Ne descellez pas les sacs avant le contrôle douanier.",
                ja: "税関確認が終わるまで封袋を開封しないでください。",
                ru: "Не вскрывайте запечатанные пакеты до осмотра таможней.",
                es: "No abras las bolsas selladas antes de la revisión aduanera.",
                ko: "세관 확인이 끝날 때까지 밀봉 봉투를 뜯지 마세요.",
                de: "Versiegelte Beutel erst nach der Zollprüfung öffnen."
            ).text(language)
        )
    }

    public static func homestay24hRegHostCard(language: LioLanguage) -> LioProactive2OfflineShowCard {
        let gloss = LioProactive2Copy(
            en: "Hello! As a foreign guest staying outside a hotel, I must register my temporary accommodation within 24 hours via NIA 12367 / s.nia.gov.cn. Could you please share the official address details needed?",
            zh: "用于联系民宿房东或亲友协助 24 小时内通过官方 12367 免费办理住宿登记。",
            fr: "Bonjour ! En tant que voyageur étranger hors hôtel, je dois m’enregistrer sous 24 h sur s.nia.gov.cn / NIA 12367. Pouvez-vous me fournir l’adresse officielle ?",
            ja: "こんにちは。外国籍の宿泊者として24時間以内にNIA 12367で宿泊登記が必要です。公式住所情報をご共有いただけますか？",
            ru: "Здравствуйте! Как иностранный гость вне отеля, я обязан зарегистрироваться за 24 ч через NIA 12367. Подскажите, пожалуйста, официальный адрес.",
            es: "¡Hola! Como visitante extranjero fuera de hotel, debo registrarme en 24 h vía NIA 12367. ¿Podrías facilitarme la dirección oficial?",
            ko: "안녕하세요! 외국인 비호텔 숙박객은 24시간 내 NIA 12367로 숙박 등록이 필요합니다. 공식 주소 정보를 공유해 주실 수 있을까요?",
            de: "Hallo! Als ausländischer Gast außerhalb eines Hotels muss ich mich binnen 24 Std. über NIA 12367 anmelden. Könnten Sie mir die offizielle Adresse nennen?"
        ).text(language)
        return LioProactive2OfflineShowCard(
            chineseHeadline: "请房东协助 24 小时住宿登记",
            chineseBody: "您好！根据中国《出境入境管理法》，外籍旅客入住非旅馆民宿须在 24 小时内通过「移民局 12367」线上免费完成临时住宿登记。麻烦您提供标准房屋地址及登记所需信息，非常感谢！",
            travelerGloss: gloss,
            note: LioProactive2Localization.homestay24hRequiredNote.text(language)
        )
    }
}

// MARK: - Main Proactive 2.0 Store (Sub-Day Micro-States, Caps, Mute, Sign-Out Purge)

@MainActor
@Observable
public final class LioProactive2Store {
    public static let dailyHardCapAll = 6
    public static let dailyCapP2P3 = 4
    public static let dailyCapP3 = 1
    public static let negativeFeedbackThreshold = 2
    public static let negativeFeedbackCooldownSeconds: TimeInterval = 72 * 3600

    public var language: LioLanguage
    public var preferences: LioProactive2Preferences
    public var accommodationChoice: LioProactive2AccommodationType = .hotel
    public let offlineCoordinator: LioProactive2OfflineCaptiveCoordinator

    public private(set) var activeMicroStates: [LioProactive2MicroState] = [.idle]
    public private(set) var cards: [LioProactive2ActionCardModel] = []
    public private(set) var scheduledAlarmIDs: Set<String> = []
    public private(set) var scheduledAlarmScenarios: [String: LioProactive2ScenarioID] = [:]
    public private(set) var registeredPushTokenIDs: Set<String> = []
    public private(set) var dismissCounts: [LioProactive2ScenarioID: Int] = [:]
    public private(set) var cooldownUntilByScenario: [LioProactive2ScenarioID: Date] = [:]
    public private(set) var dispatchedTimestampsToday: [(LioProactive2Priority, Date)] = []
    public private(set) var signOutPurgeCount = 0

    public init(
        language: LioLanguage = .english,
        preferences: LioProactive2Preferences = LioProactive2Preferences(),
        offlineCoordinator: LioProactive2OfflineCaptiveCoordinator? = nil
    ) {
        self.language = language
        self.preferences = preferences
        self.offlineCoordinator = offlineCoordinator ?? LioProactive2OfflineCaptiveCoordinator()
    }

    public func isInQuietHours(at now: Date) -> Bool {
        let tz = TimeZone(identifier: preferences.quietTimeZoneIdentifier) ?? LioBeijingAlarmClock.timeZone
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = tz
        let comps = cal.dateComponents(in: tz, from: now)
        let minute = (comps.hour ?? 0) * 60 + (comps.minute ?? 0)
        let start = preferences.quietStartMinute
        let end = preferences.quietEndMinute
        if start == end { return false }
        if start < end { return minute >= start && minute < end }
        return minute >= start || minute < end
    }

    public func canDeliverPush(
        for scenario: LioProactive2ScenarioID,
        at now: Date,
        isLiveActivityPush: Bool = false
    ) -> Bool {
        guard preferences.featureEnabled, !preferences.allPushPaused else { return false }
        if isLiveActivityPush {
            guard preferences.liveActivityPushEnabled else { return false }
        } else {
            guard preferences.remotePushEnabled else { return false }
        }
        guard preferences.level(for: scenario) == .inAppAndNotify else { return false }
        if let until = cooldownUntilByScenario[scenario], now < until {
            return false
        }
        if scenario.priority != .p0 && !scenario.bypassesQuietHoursByDefault && isInQuietHours(at: now) {
            return false
        }
        let todayKey = LioBeijingAlarmClock.formatDay(now)
        let todayRecords = dispatchedTimestampsToday.filter { LioBeijingAlarmClock.formatDay($0.1) == todayKey }
        if scenario.priority != .p0 && todayRecords.count >= Self.dailyHardCapAll {
            return false
        }
        if scenario.priority == .p2 || scenario.priority == .p3 {
            let p23Count = todayRecords.filter { $0.0 == .p2 || $0.0 == .p3 }.count
            if p23Count >= Self.dailyCapP2P3 { return false }
            if scenario.priority == .p3 {
                let p3Count = todayRecords.filter { $0.0 == .p3 }.count
                if p3Count >= Self.dailyCapP3 { return false }
            }
            // Rolling 60-minute window spans midnight cleanly across all recorded timestamps.
            let oneHourAgo = now.addingTimeInterval(-3600)
            if dispatchedTimestampsToday.contains(where: { ($0.0 == .p2 || $0.0 == .p3) && $0.1 > oneHourAgo && $0.1 <= now }) {
                return false
            }
        }
        return true
    }

    public func recordDispatched(scenario: LioProactive2ScenarioID, at now: Date) {
        dispatchedTimestampsToday.append((scenario.priority, now))
    }

    public func dismissCard(_ scenario: LioProactive2ScenarioID, at now: Date = .now) {
        cards.removeAll { $0.scenario == scenario }
        if scenario.priority == .p2 || scenario.priority == .p3 {
            let next = (dismissCounts[scenario] ?? 0) + 1
            dismissCounts[scenario] = next
            if next >= Self.negativeFeedbackThreshold {
                cooldownUntilByScenario[scenario] = now.addingTimeInterval(Self.negativeFeedbackCooldownSeconds)
            }
        }
    }

    /// Two-tap unsubscribe: mutes scenario, removes active card, cancels all alarms mapped to this scenario, updates muted header.
    @discardableResult
    public func muteKind(_ scenario: LioProactive2ScenarioID) -> String {
        preferences.mute(scenario)
        cards.removeAll { $0.scenario == scenario }
        let prefix = LioProactive2Alarm15mAdapter.alarmPrefix(for: scenario)
        let toRemove = scheduledAlarmIDs.filter { id in
            scheduledAlarmScenarios[id] == scenario
                || id.hasPrefix(prefix)
                || id.lowercased().contains(".\(scenario.rawValue.lowercased()).")
        }
        for id in toRemove {
            scheduledAlarmIDs.remove(id)
            scheduledAlarmScenarios.removeValue(forKey: id)
        }
        return preferences.mutedHeaderValue
    }

    public func registerPushTokenID(_ tokenID: String) {
        guard !tokenID.isEmpty else { return }
        registeredPushTokenIDs.insert(tokenID)
    }

    public func trackScheduledAlarmID(_ alarmID: String, scenario: LioProactive2ScenarioID? = nil) {
        guard !alarmID.isEmpty else { return }
        scheduledAlarmIDs.insert(alarmID)
        if let scenario {
            scheduledAlarmScenarios[alarmID] = scenario
        } else if let inferred = LioProactive2ScenarioID.allCases.first(where: {
            alarmID.hasPrefix(LioProactive2Alarm15mAdapter.alarmPrefix(for: $0))
        }) {
            scheduledAlarmScenarios[alarmID] = inferred
        }
    }

    public func trackScheduledAlarm(_ plan: LioProactive2ScheduledAlarmPlan) {
        trackScheduledAlarmID(plan.alarmID, scenario: plan.scenario)
    }

    /// Four-step atomic sign-out / account-deletion purge (spec §5.2).
    public func handleSignOut() {
        registeredPushTokenIDs.removeAll()
        scheduledAlarmIDs.removeAll()
        scheduledAlarmScenarios.removeAll()
        cards.removeAll()
        dismissCounts.removeAll()
        cooldownUntilByScenario.removeAll()
        dispatchedTimestampsToday.removeAll()
        preferences = LioProactive2Preferences()
        activeMicroStates = [.idle]
        signOutPurgeCount += 1
    }

    /// Builds a complete 10-scenario catalog of One-Tap Action Cards (fully offline-capable, zero PII).
    public func buildCard(
        for scenario: LioProactive2ScenarioID,
        now: Date = .now,
        hsrTrainCode: String = "G12",
        hsrGateCode: String? = "14B",
        hsrPlatformColor: LioRailPlatformMarkerColor? = .green,
        taxRefundSpendCNY: Decimal = 1200,
        foreignCardSampleCNY: Double = 350
    ) -> LioProactive2ActionCardModel {
        let lang = language
        let zeroPII = LioProactive2Localization.zeroPIIBadge.text(lang)
        let offline = LioProactive2Localization.offlineReadyBadge.text(lang)
        let shouldSuggestDowngrade = (dismissCounts[scenario] ?? 0) >= Self.negativeFeedbackThreshold

        switch scenario {
        case .s01FlightDelayMidnight:
            return LioProactive2ActionCardModel(
                id: "card.S01",
                scenario: scenario,
                priority: scenario.priority,
                title: LioProactive2Localization.title(for: scenario).text(lang),
                body: LioProactive2Localization.body(for: scenario).text(lang),
                primaryActionTitle: LioProactive2Localization.primaryCTA(for: scenario).text(lang),
                trustBadges: [zeroPII, offline],
                deepLinkURL: scenario.deepLinkURL,
                offlineReady: true,
                showCard: LioProactive2ShowCardFactory.lateHotelHoldCard(
                    flightCode: "CA982",
                    estimatedArrivalClock: "01:25",
                    language: lang
                ),
                suggestInAppDowngrade: shouldSuggestDowngrade
            )

        case .s02WeatherIndoorSwap:
            return LioProactive2ActionCardModel(
                id: "card.S02",
                scenario: scenario,
                priority: scenario.priority,
                title: LioProactive2Localization.title(for: scenario).text(lang),
                body: LioProactive2Localization.body(for: scenario).text(lang),
                primaryActionTitle: LioProactive2Localization.primaryCTA(for: scenario).text(lang),
                trustBadges: [zeroPII, offline],
                deepLinkURL: scenario.deepLinkURL,
                offlineReady: true,
                tripDiffPreview: LioProactive2TripDiffPreview(
                    scenario: .s02WeatherIndoorSwap,
                    originalStopTitle: LioProactive2Localization.s02SampleOutdoorStop.text(lang),
                    proposedStopTitle: LioProactive2Localization.s02SampleIndoorStop.text(lang),
                    reasonSummary: LioProactive2Localization.title(for: scenario).text(lang),
                    requiresExplicitConfirmation: true
                ),
                suggestInAppDowngrade: shouldSuggestDowngrade
            )

        case .s03TicketDropAlarm15m:
            let palace = LioProactive2OfficialVenueCatalog.flagshipVenues[0]
            return LioProactive2ActionCardModel(
                id: "card.S03",
                scenario: scenario,
                priority: scenario.priority,
                title: LioProactive2Localization.title(for: scenario).text(lang),
                body: LioProactive2Localization.body(for: scenario).text(lang),
                primaryActionTitle: LioProactive2Localization.primaryCTA(for: scenario).text(lang),
                trustBadges: [
                    LioProactive2Localization.officialZeroCommissionBadge.text(lang),
                    zeroPII,
                    offline
                ],
                deepLinkURL: scenario.deepLinkURL,
                officialURL: palace.officialURL,
                offlineReady: true,
                suggestInAppDowngrade: shouldSuggestDowngrade
            )

        case .s04CheckoutEveLuggage:
            return LioProactive2ActionCardModel(
                id: "card.S04",
                scenario: scenario,
                priority: scenario.priority,
                title: LioProactive2Localization.title(for: scenario).text(lang),
                body: LioProactive2Localization.body(for: scenario).text(lang),
                primaryActionTitle: LioProactive2Localization.primaryCTA(for: scenario).text(lang),
                trustBadges: [zeroPII, offline],
                checklistItems: LioProactive2Localization.s04Checklist.map { $0.text(lang) },
                deepLinkURL: scenario.deepLinkURL,
                offlineReady: true,
                showCard: LioProactive2ShowCardFactory.sfLuggageFrontDeskCard(language: lang),
                suggestInAppDowngrade: shouldSuggestDowngrade
            )

        case .s05Transit240hExit:
            return LioProactive2ActionCardModel(
                id: "card.S05",
                scenario: scenario,
                priority: scenario.priority,
                title: LioProactive2Localization.title(for: scenario).text(lang),
                body: LioProactive2Localization.body(for: scenario).text(lang),
                primaryActionTitle: LioProactive2Localization.primaryCTA(for: scenario).text(lang),
                secondaryActionTitle: "NIA 12367",
                trustBadges: [zeroPII, offline],
                checklistItems: LioProactive2Localization.s05Checklist.map { $0.text(lang) },
                deepLinkURL: scenario.deepLinkURL,
                officialURL: URL(string: "https://www.nia.gov.cn/n741440/n741577/c1731205/content.html"),
                offlineReady: true,
                suggestInAppDowngrade: shouldSuggestDowngrade
            )

        case .s06HSRBoardingT45:
            let gateCloseEpoch = now.addingTimeInterval(40 * 60).timeIntervalSince1970
            var subtitleParts: [String] = []
            if let safeGate = LioProactive2HSRLiveActivityState.sanitizedGateCode(hsrGateCode) {
                subtitleParts.append("\(LioProactive2Localization.hsrGatePrefix.text(lang)) \(safeGate)")
            }
            if let color = hsrPlatformColor {
                subtitleParts.append(LioProactive2Localization.platformColorLabel(color).text(lang))
            }
            subtitleParts.append(LioProactive2Localization.manualLaneShortLockScreen.text(lang))
            let hsrState = LioProactive2HSRLiveActivityState(
                kind: .transitCountdown,
                primaryTitle: "\(hsrTrainCode) · \(LioProactive2Localization.hsrGateClosesShort.text(lang))",
                secondarySubtitle: subtitleParts.joined(separator: " · "),
                transitCode: hsrTrainCode,
                progress: 0.25,
                countdownTargetEpoch: gateCloseEpoch,
                countdownLabel: "40m",
                language: lang,
                deepLinkURL: scenario.deepLinkURL,
                updatedAtEpoch: now.timeIntervalSince1970,
                platformColor: hsrPlatformColor,
                gateCode: hsrGateCode,
                manualLaneHint: true,
                proactiveRouteKey: .hsrBoarding
            )
            return LioProactive2ActionCardModel(
                id: "card.S06",
                scenario: scenario,
                priority: scenario.priority,
                title: LioProactive2Localization.title(for: scenario).text(lang),
                body: LioProactive2Localization.body(for: scenario).text(lang),
                primaryActionTitle: LioProactive2Localization.primaryCTA(for: scenario).text(lang),
                trustBadges: [zeroPII, offline],
                deepLinkURL: scenario.deepLinkURL,
                officialURL: URL(string: "https://www.12306.cn/en/faq.html"),
                offlineReady: true,
                showCard: LioProactive2ShowCardFactory.hsrManualLaneCard(trainCode: hsrTrainCode, language: lang),
                hsrState: hsrState,
                suggestInAppDowngrade: shouldSuggestDowngrade
            )

        case .s07ESIMAndCaptiveOffline:
            return LioProactive2ActionCardModel(
                id: "card.S07",
                scenario: scenario,
                priority: scenario.priority,
                title: LioProactive2Localization.title(for: scenario).text(lang),
                body: LioProactive2Localization.body(for: scenario).text(lang),
                primaryActionTitle: LioProactive2Localization.primaryCTA(for: scenario).text(lang),
                secondaryActionTitle: LioProactive2Localization.retryProbeAction.text(lang),
                trustBadges: [zeroPII, offline],
                deepLinkURL: scenario.deepLinkURL,
                offlineReady: true,
                suggestInAppDowngrade: shouldSuggestDowngrade
            )

        case .s08VenueClosureConflict48h:
            let palace = LioProactive2OfficialVenueCatalog.flagshipVenues[0]
            return LioProactive2ActionCardModel(
                id: "card.S08",
                scenario: scenario,
                priority: scenario.priority,
                title: LioProactive2Localization.title(for: scenario).text(lang),
                body: LioProactive2Localization.body(for: scenario).text(lang),
                primaryActionTitle: LioProactive2Localization.primaryCTA(for: scenario).text(lang),
                trustBadges: [
                    LioProactive2Localization.officialZeroCommissionBadge.text(lang),
                    zeroPII,
                    offline
                ],
                deepLinkURL: scenario.deepLinkURL,
                officialURL: palace.officialURL,
                offlineReady: true,
                calendarRedFlag: true,
                tripDiffPreview: LioProactive2TripDiffPreview(
                    scenario: .s08VenueClosureConflict48h,
                    originalStopTitle: palace.name.text(lang),
                    proposedStopTitle: palace.name.text(lang),
                    proposedDayISO: "2027-01-12",
                    reasonSummary: LioProactive2Localization.title(for: scenario).text(lang),
                    requiresExplicitConfirmation: true
                ),
                suggestInAppDowngrade: shouldSuggestDowngrade
            )

        case .s09DepartureTaxRefund12h:
            let calc = LioTaxRefundCalculator.calculate(spendCNY: taxRefundSpendCNY, mode: .standardAirport)
            let estNetText = LioTaxRefundCalculator.formatCNY(calc.estimatedNetRefundCNY)
            return LioProactive2ActionCardModel(
                id: "card.S09",
                scenario: scenario,
                priority: scenario.priority,
                title: LioProactive2Localization.title(for: scenario).text(lang),
                body: LioProactive2Localization.body(for: scenario).text(lang),
                primaryActionTitle: LioProactive2Localization.primaryCTA(for: scenario).text(lang),
                trustBadges: [zeroPII, offline],
                checklistItems: LioProactive2Localization.s09Checklist(estimatedNetText: estNetText, language: lang),
                deepLinkURL: scenario.deepLinkURL,
                offlineReady: true,
                showCard: LioProactive2ShowCardFactory.customsTaxRefundCard(language: lang),
                suggestInAppDowngrade: shouldSuggestDowngrade
            )

        case .s10LandingFirstHour:
            let feeCalc = LioForeignCardFeeCalculator.calculate(amountCNY: foreignCardSampleCNY)
            let feeText = LioForeignCardFeeCalculator.formatCNY(fen: feeCalc.singleChargeFeeFen)
            let amountText = LioForeignCardFeeCalculator.formatCNY(fen: feeCalc.amountFen)
            return LioProactive2ActionCardModel(
                id: "card.S10",
                scenario: scenario,
                priority: scenario.priority,
                title: LioProactive2Localization.title(for: scenario).text(lang),
                body: LioProactive2Localization.body(for: scenario).text(lang),
                primaryActionTitle: LioProactive2Localization.primaryCTA(for: scenario).text(lang),
                trustBadges: [zeroPII, offline],
                checklistItems: [
                    accommodationChoice == .hotel
                        ? LioProactive2Localization.hotelAutoRegisteredNote.text(lang)
                        : LioProactive2Localization.homestay24hRequiredNote.text(lang),
                    LioProactive2Localization.s10FeeExampleLine(
                        amountText: amountText,
                        feeText: feeText,
                        splitCount: feeCalc.splitCount,
                        language: lang
                    )
                ],
                deepLinkURL: scenario.deepLinkURL,
                officialURL: URL(string: "https://s.nia.gov.cn"),
                offlineReady: true,
                showCard: LioProactive2ShowCardFactory.homestay24hRegHostCard(language: lang),
                suggestInAppDowngrade: shouldSuggestDowngrade
            )
        }
    }

    public func refreshCards(for scenarios: [LioProactive2ScenarioID] = LioProactive2ScenarioID.allCases, now: Date = .now) {
        let visible = scenarios
            .filter { preferences.level(for: $0) != .off }
            .sorted { $0.priority < $1.priority }
        cards = visible.map { buildCard(for: $0, now: now) }
    }
}
