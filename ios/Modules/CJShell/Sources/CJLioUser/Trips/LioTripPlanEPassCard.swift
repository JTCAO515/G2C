import CJTripClient
import Foundation

// MARK: - R12 Public ShowCard Privacy Isolation

/// Compile-time whitelisted public ShowCard content shown to a taxi driver or local passerby (R12).
/// Contains ONLY public destination / station / hotel / transit code fields — never passport numbers,
/// phone numbers, booking confirmation codes, room numbers, private notes, legal names, or health/allergy data.
struct LioTripPublicShowCard: Equatable, Hashable, Identifiable, Sendable {
    let id: String
    let requestZH: String?
    let placeNameZH: String
    let placeNameEN: String?
    let addressZH: String?
    let publicTransitCode: String?

    var showCardContent: LioShowCardContent {
        var details: [String] = []
        if let code = publicTransitCode, !code.isEmpty {
            details.append(code)
        }
        if let address = addressZH, !address.isEmpty {
            details.append(address)
        }
        var gloss: [String] = []
        if let en = placeNameEN, !en.isEmpty, en != placeNameZH {
            gloss.append(en)
        }
        return LioShowCardContent(
            leadZH: requestZH,
            mainZH: placeNameZH,
            detailsZH: details,
            english: gloss,
            noteZH: nil,
            noteEN: nil,
            presentation: .driver
        )
    }
}

/// Runtime privacy sanitizer guarding taxi / passerby ShowCard construction (R12).
/// Scrubs and fail-closed rejects passport numbers, phone numbers, booking confirmation codes,
/// room numbers, personal/private notes, legal names, email addresses, and medical/allergy info.
enum LioTripPublicShowCardSanitizer {
    private static let publicTransitCodePattern = try! NSRegularExpression(
        pattern: #"^(?:[A-Z]{2}\d{2,4}|[GDCZTKYLSP]\d{1,4})$"#
    )

    private static let privateLeakPatterns: [NSRegularExpression] = [
        // Passport & national ID numbers
        try! NSRegularExpression(pattern: #"(?i)\b(?:passport|护照号?|证件号?)\b\s*[:#：]?\s*[A-Z0-9-]{4,}"#),
        try! NSRegularExpression(pattern: #"\b[EGPM]\d{8}\b"#),
        try! NSRegularExpression(pattern: #"\b\d{17}[\dXx]\b"#),
        // Phone numbers (China mobile & international)
        try! NSRegularExpression(pattern: #"(?i)(?:phone|tel|mobile|手机|电话)\s*[:#：]?\s*[\+\d\-\(\)\s]{6,}"#),
        try! NSRegularExpression(pattern: #"(?<!\d)(?:\+?86[\s\-]?)?1[3-9]\d[\s\-]?\d{4}[\s\-]?\d{4}(?!\d)"#),
        try! NSRegularExpression(pattern: #"\+\d{1,3}[\s\-]?\(?\d{2,4}\)?[\s\-]?\d{3,4}[\s\-]?\d{3,4}"#),
        // Booking confirmation / PNR / reservation / order codes & room numbers
        try! NSRegularExpression(pattern: #"(?i)\b(?:pnr|conf(?:irmation)?|booking(?:\s*(?:id|ref|code|no))?|reservation(?:\s*(?:id|code|no))?|order(?:\s*(?:id|no))?|voucher(?:\s*code)?|pin|password)\b\s*[:#：]?\s*[A-Z0-9-]{3,}"#),
        try! NSRegularExpression(pattern: #"(?:确认码|确认号|预订号|订单号|取票码|验证码|密码)\s*[:#：]?\s*[A-Za-z0-9-]{3,}"#),
        try! NSRegularExpression(pattern: #"(?i)\b(?:room|rm\.?|suite)\s*#?\s*\d{2,5}[A-Z]?\b"#),
        try! NSRegularExpression(pattern: #"(?:房间号?|房号)\s*[:#：]?\s*\d{2,5}[A-Za-z]?|\b\d{3,4}\s*室"#),
        // Legal names, emails, private notes
        try! NSRegularExpression(pattern: #"(?i)\b(?:guest|passenger|legal\s*name|full\s*name|private\s*note|secret|remarks?)\b\s*[:：]"#),
        try! NSRegularExpression(pattern: #"(?:旅客姓名|真实姓名|预订人|入住人|私密|私人备注|备注)\s*[:：]"#),
        try! NSRegularExpression(pattern: #"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"#),
        // Sensitive medical / allergy info
        try! NSRegularExpression(pattern: #"(?i)\b(?:allerg(?:y|ic|ies)|anaphylaxis|peanut|penicillin|insulin|diabet(?:es|ic)|asthma|blood\s*type|epipen|medication|prescription|medical)\b"#),
        try! NSRegularExpression(pattern: #"(?:过敏|哮喘|糖尿病|青霉素|花生|胰岛素|血型|用药|病史|急救药)"#),
    ]

    /// Returns true if `text` contains any private/sensitive indicator prohibited on a taxi/passerby ShowCard.
    static func containsPrivateLeak(_ text: String) -> Bool {
        let range = NSRange(text.startIndex..., in: text)
        return privateLeakPatterns.contains { $0.firstMatch(in: text, range: range) != nil }
    }

    /// Cleans a public place name or address, dropping any trailing/bracketed clauses containing private data.
    /// Fails closed (returns nil) if the cleaned text is empty or still triggers `containsPrivateLeak`.
    static func sanitizePublicText(_ raw: String?) -> String? {
        guard let raw else { return nil }
        let segments = raw
            .replacingOccurrences(of: "\r\n", with: "\n")
            .components(separatedBy: CharacterSet(charactersIn: "\n;|｜"))
            .map { stripBracketedPrivateClauses($0).trimmingCharacters(in: .whitespacesAndNewlines) }
            .filter { !$0.isEmpty && !containsPrivateLeak($0) }
        guard let first = segments.first else { return nil }
        let joined = segments.joined(separator: " ")
        let clipped = String(joined.prefix(120)).trimmingCharacters(in: .whitespacesAndNewlines)
        guard !clipped.isEmpty, !containsPrivateLeak(clipped) else {
            return containsPrivateLeak(first) ? nil : String(first.prefix(120))
        }
        return clipped
    }

    /// Allows only public flight/train numbers (e.g. `G1`, `D321`, `CA1234`), never PNR or booking codes.
    static func sanitizePublicTransitCode(_ raw: String?) -> String? {
        guard let raw else { return nil }
        let token = raw.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        let range = NSRange(token.startIndex..., in: token)
        guard publicTransitCodePattern.firstMatch(in: token, range: range) != nil else { return nil }
        return token
    }

    /// Builds a strictly R12-compliant public ShowCard payload, returning nil when no safe Chinese destination exists.
    static func makePublicShowCard(
        id: String,
        requestZH: String?,
        placeNameZH: String?,
        placeNameEN: String?,
        addressZH: String?,
        publicTransitCode: String? = nil
    ) -> LioTripPublicShowCard? {
        let safeNameZH = sanitizePublicText(placeNameZH)
        let safeNameEN = sanitizePublicText(placeNameEN)
        guard let mainZH = safeNameZH ?? safeNameEN, !mainZH.isEmpty else { return nil }
        let safeRequest = sanitizePublicText(requestZH)
        let safeAddress = sanitizePublicText(addressZH)
        let safeCode = sanitizePublicTransitCode(publicTransitCode)
        let card = LioTripPublicShowCard(
            id: id,
            requestZH: safeRequest,
            placeNameZH: mainZH,
            placeNameEN: safeNameEN == mainZH ? nil : safeNameEN,
            addressZH: safeAddress == mainZH ? nil : safeAddress,
            publicTransitCode: safeCode
        )
        // Defense-in-depth post-condition: rendered LioShowCardContent MUST pass leak inspection with zero hits.
        let rendered = card.showCardContent
        let fields = ([rendered.leadZH, rendered.mainZH, rendered.noteZH, rendered.travelerNote].compactMap { $0 })
            + rendered.detailsZH + rendered.travelerGloss
        guard !fields.contains(where: containsPrivateLeak) else { return nil }
        return card
    }

    private static func stripBracketedPrivateClauses(_ text: String) -> String {
        var result = text
        let bracketPatterns = [
            #"\([^)]*\)"#,
            #"（[^）]*）"#,
            #"\[[^\]]*\]"#,
            #"【[^】]*】"#,
        ]
        for pattern in bracketPatterns {
            guard let regex = try? NSRegularExpression(pattern: pattern) else { continue }
            let matches = regex.matches(in: result, range: NSRange(result.startIndex..., in: result)).reversed()
            for match in matches {
                guard let range = Range(match.range, in: result) else { continue }
                let clause = String(result[range])
                if containsPrivateLeak(clause) {
                    result.removeSubrange(range)
                }
            }
        }
        return result
    }
}

// MARK: - Card Information Density Cap (2-Second Scan Rule)

/// Enforces lightweight 2-second scan limits across all Plan E Trip cards and first-screen layouts.
enum LioTripCardDensityPolicy {
    static let maxFieldsPerCard = 4
    static let maxTitleLines = 2
    static let maxSubtitleLines = 1
    static let maxVisiblePassChipsPerCard = 2
    static let maxTotalTextLinesPerCard = 4
    static let maxLaterTodayStops = 3

    static func maxFirstScreenModules(for phase: LioTripPhase, hasTrip: Bool) -> Int {
        guard hasTrip else { return 2 }
        switch phase {
        case .beforeTrip: return 3
        case .arrivalDay, .inChina, .departureDay: return 4
        case .ended: return 2
        }
    }

    static func passesAudit(_ card: LioTripStopCardPresentation) -> Bool {
        card.fieldCount <= maxFieldsPerCard
            && card.estimatedTextLines <= maxTotalTextLinesPerCard
            && card.visiblePasses.count <= maxVisiblePassChipsPerCard
    }
}

// MARK: - In-Place Stop Passes & Vouchers

/// One voucher or ShowCard action attached directly to a stop card (hotel confirmation, ticket, transit, or taxi card).
struct LioTripStopPass: Identifiable, Equatable, Hashable, Sendable {
    enum Kind: String, Equatable, Hashable, Sendable {
        case hotelConfirmation
        case ticketReservation
        case transitPass
        case taxiShowCard
    }

    let id: String
    let kind: Kind
    let chipTitle: String
    let symbol: String
    let title: String
    let subtitle: String?
    /// Personal details displayed ONLY in the traveler's private pass sheet (never copied into `publicShowCard`).
    let personalLines: [String]
    /// Strictly R12-sanitized public card for taxi drivers / local staff.
    let publicShowCard: LioTripPublicShowCard?
}

/// Bounded 2-second-scan card model for a stop in `Now` or `Full Plan`.
struct LioTripStopCardPresentation: Identifiable, Equatable, Sendable {
    let id: String
    let time: String?
    let title: String
    let subtitle: String?
    let visiblePasses: [LioTripStopPass]

    init(id: String, time: String?, title: String, subtitle: String?, passes: [LioTripStopPass]) {
        self.id = id
        let cleanTime = time?.trimmingCharacters(in: .whitespacesAndNewlines)
        self.time = (cleanTime?.isEmpty == false) ? cleanTime : nil
        self.title = title.trimmingCharacters(in: .whitespacesAndNewlines)
        let cleanSub = subtitle?.trimmingCharacters(in: .whitespacesAndNewlines)
        self.subtitle = (cleanSub?.isEmpty == false) ? cleanSub : nil
        self.visiblePasses = Array(passes.prefix(LioTripCardDensityPolicy.maxVisiblePassChipsPerCard))
    }

    /// Count of semantic fields shown on this card (bounded <= 4).
    var fieldCount: Int {
        var count = 1 // title
        if time != nil { count += 1 }
        if subtitle != nil { count += 1 }
        if !visiblePasses.isEmpty { count += 1 }
        return count
    }

    /// Estimated rendered text lines at standard Dynamic Type (bounded <= 4).
    var estimatedTextLines: Int {
        let titleLines = title.count > 24 ? 2 : 1
        let timeLines = time == nil ? 0 : 1
        let subLines = subtitle == nil ? 0 : 1
        return min(LioTripCardDensityPolicy.maxTotalTextLinesPerCard, titleLines + timeLines + subLines)
    }
}

/// Resolves in-place passes (hotel confirmation, ticket/reservation, transit code, taxi ShowCard) for a stop card.
enum LioTripStopPassResolver {
    static func passes(
        stopID: String,
        kind: LioRichItinerary.Kind,
        nameZH: String,
        nameEN: String,
        addressZH: String?,
        time: String?,
        savedHotel: LioStayHotel?,
        fixedItems: [LioTripsFixedItemStatus],
        arrivalNumber: String?,
        language: LioLanguage
    ) -> [LioTripStopPass] {
        var result: [LioTripStopPass] = []
        let displayTitle = language == .chinese
            ? (nameZH.isEmpty ? nameEN : nameZH)
            : (nameEN.isEmpty ? nameZH : nameEN)

        // 1. Hotel confirmation pass (attached on hotel stops or matching saved/booked hotel).
        let matchedHotelItem = fixedItems.first { item in
            item.kind == "hotel" && item.bookingStatus != .cancelled && matchesPlace(item.description, zh: nameZH, en: nameEN)
        }
        let matchesSavedHotel = savedHotel.map { saved in
            kind == .hotel
                || matchesPlace(saved.place.nameZH, zh: nameZH, en: nameEN)
                || matchesPlace(saved.place.nameEN, zh: nameZH, en: nameEN)
        } ?? false

        if kind == .hotel || matchedHotelItem != nil || matchesSavedHotel {
            let hotelNameZH = savedHotel?.place.nameZH.isEmpty == false ? savedHotel!.place.nameZH : nameZH
            let hotelNameEN = savedHotel?.place.nameEN.isEmpty == false ? savedHotel!.place.nameEN : nameEN
            let hotelAddress = savedHotel?.place.addressZH ?? addressZH
            var lines: [String] = []
            if let status = matchedHotelItem?.bookingStatus {
                lines.append(status.label(language))
            } else if matchesSavedHotel {
                lines.append(LioTripsPhase2Copy.savedOnPhoneLabel(language))
            }
            if let hotelAddress, !hotelAddress.isEmpty {
                lines.append(hotelAddress)
            }
            if let room = savedHotel?.roomNumber, !room.isEmpty {
                lines.append(LioTripPlanEPassCopy.roomLine(room, language))
            }
            let driverCard = LioTripPublicShowCardSanitizer.makePublicShowCard(
                id: "driver-hotel-\(stopID)",
                requestZH: LioStayHotel.driverRequestZH,
                placeNameZH: hotelNameZH,
                placeNameEN: hotelNameEN,
                addressZH: hotelAddress
            )
            result.append(LioTripStopPass(
                id: "hotel-\(stopID)",
                kind: .hotelConfirmation,
                chipTitle: LioTripPlanEPassCopy.hotelVoucherChip(language),
                symbol: "bed.double.fill",
                title: displayTitle.isEmpty ? hotelNameZH : displayTitle,
                subtitle: matchedHotelItem?.bookingStatus.label(language),
                personalLines: lines,
                publicShowCard: driverCard
            ))
        }

        // 2. Transit pass (train / flight code attached on transport stops or matching fixed transit item).
        let matchedTransit = fixedItems.first { item in
            item.kind == "transport" && item.bookingStatus != .cancelled
                && (kind == .transport || matchesPlace(item.description, zh: nameZH, en: nameEN))
        }
        let transitCode = LioTripPublicShowCardSanitizer.sanitizePublicTransitCode(
            matchedTransit.flatMap { extractTransitToken(from: $0.description) }
                ?? (kind == .transport ? extractTransitToken(from: arrivalNumber) : nil)
                ?? extractTransitToken(from: nameEN)
                ?? extractTransitToken(from: nameZH)
        )
        if kind == .transport || matchedTransit != nil || transitCode != nil {
            var lines: [String] = []
            if let code = transitCode { lines.append(code) }
            if let desc = matchedTransit?.description, !desc.isEmpty { lines.append(desc) }
            if let status = matchedTransit?.bookingStatus { lines.append(status.label(language)) }
            if let time, !time.isEmpty { lines.append(time) }
            let driverCard = LioTripPublicShowCardSanitizer.makePublicShowCard(
                id: "driver-transit-\(stopID)",
                requestZH: "请送我到这里",
                placeNameZH: nameZH.isEmpty ? (transitCode ?? nameEN) : nameZH,
                placeNameEN: nameEN,
                addressZH: addressZH,
                publicTransitCode: transitCode
            )
            result.append(LioTripStopPass(
                id: "transit-\(stopID)",
                kind: .transitPass,
                chipTitle: transitCode ?? LioTripPlanEPassCopy.transitPassChip(language),
                symbol: "tram.fill",
                title: displayTitle.isEmpty ? (transitCode ?? nameZH) : displayTitle,
                subtitle: time,
                personalLines: lines,
                publicShowCard: driverCard
            ))
        }

        // 3. Ticket / reservation pass (attached on sight / appointment matches).
        let matchedTicket = fixedItems.first { item in
            item.kind == "appointment" && item.bookingStatus != .cancelled
                && matchesPlace(item.description, zh: nameZH, en: nameEN)
        }
        if let ticket = matchedTicket {
            var lines: [String] = [ticket.description, ticket.bookingStatus.label(language)]
            if let time, !time.isEmpty { lines.append(time) }
            let driverCard = LioTripPublicShowCardSanitizer.makePublicShowCard(
                id: "driver-ticket-\(stopID)",
                requestZH: "请送我到这里",
                placeNameZH: nameZH,
                placeNameEN: nameEN,
                addressZH: addressZH
            )
            result.append(LioTripStopPass(
                id: "ticket-\(stopID)",
                kind: .ticketReservation,
                chipTitle: LioTripPlanEPassCopy.ticketPassChip(language),
                symbol: "ticket.fill",
                title: displayTitle,
                subtitle: ticket.bookingStatus.label(language),
                personalLines: lines,
                publicShowCard: driverCard
            ))
        }

        // 4. Direct taxi ShowCard (public, strictly R12-sanitized).
        if let publicCard = LioTripPublicShowCardSanitizer.makePublicShowCard(
            id: "driver-\(stopID)",
            requestZH: kind == .hotel ? LioStayHotel.driverRequestZH : "请送我到这里",
            placeNameZH: nameZH,
            placeNameEN: nameEN,
            addressZH: addressZH,
            publicTransitCode: kind == .transport ? transitCode : nil
        ) {
            result.append(LioTripStopPass(
                id: "showcard-\(stopID)",
                kind: .taxiShowCard,
                chipTitle: LioTripPlanEPassCopy.taxiCardChip(language),
                symbol: "person.text.rectangle",
                title: publicCard.placeNameZH,
                subtitle: publicCard.addressZH,
                personalLines: [],
                publicShowCard: publicCard
            ))
        }

        return Array(result.prefix(LioTripCardDensityPolicy.maxVisiblePassChipsPerCard))
    }

    private static func matchesPlace(_ text: String, zh: String, en: String) -> Bool {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return false }
        if !zh.isEmpty, trimmed.contains(zh) || zh.contains(trimmed) { return true }
        if !en.isEmpty, trimmed.localizedCaseInsensitiveContains(en) || en.localizedCaseInsensitiveContains(trimmed) {
            return true
        }
        return false
    }

    private static func extractTransitToken(from text: String?) -> String? {
        guard let text else { return nil }
        for raw in text.split(whereSeparator: { $0.isWhitespace || $0 == "·" || $0 == "," || $0 == "/" }) {
            let token = String(raw).trimmingCharacters(in: .punctuationCharacters)
            if let clean = LioTripPublicShowCardSanitizer.sanitizePublicTransitCode(token) {
                return clean
            }
        }
        return nil
    }
}

// MARK: - P12 Client Zero-Tombstone Upgrade Guard

/// Verifies incremental Plan E document upgrades keep `items[]` and every `items[].id` intact with 0 tombstones (P12).
enum LioTripPlanEUpgradeGuard {
    struct Audit: Equatable, Sendable {
        let sourceCount: Int
        let upgradedCount: Int
        let newTombstones: [String]
        let preservedIDs: [String]
    }

    enum Failure: Error, Equatable {
        case invalidJSON
        case renamedItemsToStops(tombstoneCount: Int)
        case missingItemsArray
        case forbiddenTopLevelStopsKey
        case tombstonesCreated([String])
        case itemOrderOrIdentityChanged
    }

    static func audit(previousBytes: Data, upgradedBytes: Data) throws -> Audit {
        guard let prev = try? JSONSerialization.jsonObject(with: previousBytes) as? [String: Any],
              let next = try? JSONSerialization.jsonObject(with: upgradedBytes) as? [String: Any] else {
            throw Failure.invalidJSON
        }
        guard let prevItems = prev["items"] as? [[String: Any]] else {
            throw Failure.missingItemsArray
        }
        let prevIDs = prevItems.compactMap { $0["id"] as? String }
        guard prevIDs.count == prevItems.count else { throw Failure.invalidJSON }

        if next["stops"] != nil && next["items"] == nil {
            throw Failure.renamedItemsToStops(tombstoneCount: prevIDs.count)
        }
        guard let nextItems = next["items"] as? [[String: Any]] else {
            throw Failure.missingItemsArray
        }
        if next["stops"] != nil {
            throw Failure.forbiddenTopLevelStopsKey
        }
        let nextIDs = nextItems.compactMap { $0["id"] as? String }
        guard nextIDs.count == nextItems.count else { throw Failure.invalidJSON }

        let nextSet = Set(nextIDs)
        let dead = prevIDs.filter { !nextSet.contains($0) }
        if !dead.isEmpty {
            throw Failure.tombstonesCreated(dead)
        }
        if prevIDs != nextIDs {
            throw Failure.itemOrderOrIdentityChanged
        }
        return Audit(
            sourceCount: prevIDs.count,
            upgradedCount: nextIDs.count,
            newTombstones: [],
            preservedIDs: nextIDs
        )
    }
}

// MARK: - 7-Language Copy (Verified 0 Banned Terms)

enum LioTripPlanEPassCopy {
    static func hotelVoucherChip(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Hotel pass",
            zh: "酒店单",
            fr: "Hôtel",
            ja: "ホテル控え",
            ru: "Отель",
            es: "Hotel",
            ko: "호텔 확인서"
        )
    }

    static func ticketPassChip(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Ticket",
            zh: "门票码",
            fr: "Billet",
            ja: "チケット",
            ru: "Билет",
            es: "Entrada",
            ko: "입장권"
        )
    }

    static func transitPassChip(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Transit",
            zh: "车次",
            fr: "Trajet",
            ja: "便・列車",
            ru: "Рейс",
            es: "Transporte",
            ko: "교통편"
        )
    }

    static func taxiCardChip(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Show driver",
            zh: "出示卡",
            fr: "Chauffeur",
            ja: "運転手へ",
            ru: "Водителю",
            es: "Conductor",
            ko: "기사님 카드"
        )
    }

    static func personalPassBadge(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "For your eyes only",
            zh: "仅自己查看",
            fr: "Pour vous uniquement",
            ja: "ご本人確認用",
            ru: "Только для вас",
            es: "Solo para ti",
            ko: "본인 확인용"
        )
    }

    static func publicShowCardButton(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Show taxi driver (address only)",
            zh: "给司机看（仅公开地址）",
            fr: "Montrer au chauffeur (adresse seule)",
            ja: "運転手に見せる（住所のみ）",
            ru: "Показать водителю (только адрес)",
            es: "Mostrar al conductor (solo dirección)",
            ko: "기사님께 보여주기 (주소만)"
        )
    }

    static func privacyGuardNote(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Taxi cards hide passport, phone, booking codes, room numbers, and personal notes.",
            zh: "给司机看仅显示公开中文地址与店名，不展示护照、电话、预订码、房号与个人备注。",
            fr: "La carte chauffeur masque passeport, téléphone, codes de réservation, chambre et notes privées.",
            ja: "運転手カードにはパスポート・電話・予約番号・部屋番号・個人メモは表示されません。",
            ru: "Карточка для водителя скрывает паспорт, телефон, коды брони, номер комнаты и личные заметки.",
            es: "La tarjeta para conductor oculta pasaporte, teléfono, códigos, habitación y notas personales.",
            ko: "기사님 카드에는 여권, 전화번호, 예약 코드, 객실 번호, 개인 메모가 표시되지 않습니다."
        )
    }

    static func roomLine(_ room: String, _ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Room \(room)",
            zh: "房号 \(room)",
            fr: "Chambre \(room)",
            ja: "部屋番号 \(room)",
            ru: "Номер \(room)",
            es: "Habitación \(room)",
            ko: "객실 \(room)"
        )
    }

    static func viewFullPlan(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "See Full Plan",
            zh: "查看全程",
            fr: "Voir tout le plan",
            ja: "全日程を見る",
            ru: "Смотреть весь план",
            es: "Ver plan completo",
            ko: "전체 일정 보기"
        )
    }

    static func historyTitle(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Past trip",
            zh: "历史行程",
            fr: "Voyage passé",
            ja: "過去の旅行",
            ru: "Прошлая поездка",
            es: "Viaje anterior",
            ko: "지난 여행"
        )
    }

    static func readOnlyBadge(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Ended · Read only",
            zh: "已结束 · 仅浏览",
            fr: "Terminé · Lecture seule",
            ja: "終了済み・閲覧専用",
            ru: "Завершено · Только просмотр",
            es: "Finalizado · Solo vista",
            ko: "종료됨 · 보기 전용"
        )
    }

    static func historyUnavailable(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "This past trip snapshot could not be loaded.",
            zh: "暂时无法打开这份已结束的行程。",
            fr: "Impossible de charger ce voyage terminé.",
            ja: "この終了済み旅行を開けませんでした。",
            ru: "Не удалось открыть эту завершённую поездку.",
            es: "No se pudo cargar este viaje finalizado.",
            ko: "종료된 여행 기록을 불러올 수 없습니다."
        )
    }

    static func endingInProgress(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Still finishing your previous trip. Tap to check status.",
            zh: "上一趟旅行还在结束中，轻点检查最新状态。",
            fr: "Clôture du voyage précédent en cours. Touchez pour vérifier.",
            ja: "前の旅行の終了処理中です。タップして状態を確認してください。",
            ru: "Предыдущая поездка ещё завершается. Нажмите для проверки.",
            es: "Finalizando el viaje anterior. Toca para comprobar.",
            ko: "이전 여행 종료를 마무리 중입니다. 탭하여 상태를 확인하세요."
        )
    }

    static func closeButton(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Close",
            zh: "关闭",
            fr: "Fermer",
            ja: "閉じる",
            ru: "Закрыть",
            es: "Cerrar",
            ko: "닫기"
        )
    }
}

// MARK: - iOS In-Place Pass Views & Historical Viewer

#if os(iOS)
import SwiftUI

/// Compact in-place pass/voucher chip bar attached inside a stop card (capped to <= 2 chips).
struct LioTripStopPassChipBar: View {
    let passes: [LioTripStopPass]
    let language: LioLanguage
    let onSelectPass: (LioTripStopPass) -> Void
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        let visible = Array(passes.prefix(LioTripCardDensityPolicy.maxVisiblePassChipsPerCard))
        if !visible.isEmpty {
            LioChipFlow(spacing: LioTheme.Spacing.xs) {
                ForEach(visible) { pass in
                    Button {
                        onSelectPass(pass)
                    } label: {
                        Label(pass.chipTitle, systemImage: pass.symbol)
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(
                                pass.kind == .taxiShowCard ? LioGlassPalette.selected : LioTheme.ink
                            )
                            .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                            .padding(.horizontal, LioTheme.Spacing.sm)
                            .frame(minHeight: 44)
                            .background(
                                pass.kind == .taxiShowCard ? LioTripsGlassPalette.plumSoft : LioTheme.surfaceSunken,
                                in: Capsule()
                            )
                            .contentShape(Capsule())
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.trips.pass.chip.\(pass.id)")
                }
            }
            .accessibilityIdentifier("lio.trips.pass.bar")
        }
    }
}

/// In-place personal pass sheet (hotel confirmation / ticket / transit) with one-tap jump to the
/// R12-sanitized public taxi ShowCard.
struct LioTripStopPassSheet: View {
    let pass: LioTripStopPass
    let language: LioLanguage
    let onOpenPublicShowCard: (LioTripPublicShowCard) -> Void
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                    Label(LioTripPlanEPassCopy.personalPassBadge(language), systemImage: "lock.shield")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .padding(.horizontal, LioTheme.Spacing.sm)
                        .padding(.vertical, 6)
                        .background(LioTheme.surfaceSunken, in: Capsule())

                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        Text(pass.title)
                            .font(LioTheme.display(.title2).weight(.bold))
                            .foregroundStyle(LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                            .accessibilityAddTraits(.isHeader)
                        if let subtitle = pass.subtitle, !subtitle.isEmpty {
                            Text(subtitle)
                                .font(.subheadline.weight(.medium))
                                .foregroundStyle(LioTheme.inkSecondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        ForEach(Array(pass.personalLines.enumerated()), id: \.offset) { _, line in
                            Text(line)
                                .font(.body)
                                .foregroundStyle(LioTheme.ink)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))

                    if let publicCard = pass.publicShowCard {
                        Button {
                            dismiss()
                            onOpenPublicShowCard(publicCard)
                        } label: {
                            Label(LioTripPlanEPassCopy.publicShowCardButton(language), systemImage: "person.text.rectangle")
                                .font(.headline.weight(.semibold))
                                .foregroundStyle(LioTripsGlassPalette.onPlum)
                                .multilineTextAlignment(.center)
                                .fixedSize(horizontal: false, vertical: true)
                                .padding(.horizontal, LioTheme.Spacing.md)
                                .frame(maxWidth: .infinity, minHeight: 50)
                                .background(LioTripsGlassPalette.plumFill, in: Capsule())
                                .contentShape(Capsule())
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.trips.pass.show-driver")

                        Text(LioTripPlanEPassCopy.privacyGuardNote(language))
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                            .accessibilityIdentifier("lio.trips.pass.privacy-note")
                    }
                }
                .padding(LioTheme.Spacing.md)
            }
            .lioPageCanvas()
            .navigationTitle(pass.chipTitle)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button(LioTripPlanEPassCopy.closeButton(language)) { dismiss() }
                        .frame(minWidth: 44, minHeight: 44)
                        .accessibilityIdentifier("lio.trips.pass.close")
                }
            }
        }
        .accessibilityIdentifier("lio.trips.pass.sheet")
    }
}

/// Independent read-only sheet showing an ended historical journey fetched via `GET /v1/journey/history/{journey_id}`.
struct LioHistoricalJourneySheet: View {
    let journeyID: String
    let journeyStore: LioJourneyStore
    let language: LioLanguage
    @Environment(\.dismiss) private var dismiss
    @State private var snapshot: JourneyV1.Snapshot?
    @State private var failed = false
    @State private var loading = true

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                    Label(LioTripPlanEPassCopy.readOnlyBadge(language), systemImage: "archivebox")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .padding(.horizontal, LioTheme.Spacing.sm)
                        .padding(.vertical, 6)
                        .background(LioTheme.surfaceSunken, in: Capsule())
                        .accessibilityIdentifier("lio.trips.history.readonly-badge")

                    if loading {
                        ProgressView()
                            .frame(maxWidth: .infinity, minHeight: 120)
                    } else if let snapshot {
                        if let plan = LioJourneyPlans.plan(of: snapshot) {
                            Text(plan.title)
                                .font(LioTheme.display(.title2).weight(.bold))
                                .foregroundStyle(LioTheme.ink)
                                .fixedSize(horizontal: false, vertical: true)
                                .accessibilityAddTraits(.isHeader)
                            ForEach(plan.itinerary.days) { day in
                                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                                    Text(LioTripsMapScopeCopy.dayOption(day.number, language: language))
                                        .font(.headline)
                                        .foregroundStyle(LioTheme.ink)
                                    ForEach(day.stops) { stop in
                                        HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.sm) {
                                            if let time = stop.time, !time.isEmpty {
                                                Text(time)
                                                    .font(.footnote.monospacedDigit())
                                                    .foregroundStyle(LioTheme.inkSecondary)
                                            }
                                            Text(stop.place.displayName(language))
                                                .font(.subheadline)
                                                .foregroundStyle(LioTheme.ink)
                                                .fixedSize(horizontal: false, vertical: true)
                                        }
                                    }
                                }
                                .padding(LioTheme.Spacing.sm)
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                            }
                        } else {
                            Text(LioTripPlanEPassCopy.historyTitle(language))
                                .font(.headline)
                                .foregroundStyle(LioTheme.ink)
                        }
                        if !snapshot.wishes.isEmpty {
                            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                                Text(language.text("Want to go", "想去"))
                                    .font(.headline)
                                    .foregroundStyle(LioTheme.ink)
                                ForEach(snapshot.wishes, id: \.wishID) { wish in
                                    Text(wish.text)
                                        .font(.subheadline)
                                        .foregroundStyle(LioTheme.inkSecondary)
                                }
                            }
                            .padding(LioTheme.Spacing.sm)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                        }
                    } else if failed {
                        Text(LioTripPlanEPassCopy.historyUnavailable(language))
                            .font(.subheadline)
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .lioPageCanvas()
            .navigationTitle(LioTripPlanEPassCopy.historyTitle(language))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button(LioTripPlanEPassCopy.closeButton(language)) { dismiss() }
                        .frame(minWidth: 44, minHeight: 44)
                        .accessibilityIdentifier("lio.trips.history.close")
                }
            }
        }
        .accessibilityIdentifier("lio.trips.history.sheet")
        .task(id: journeyID) {
            loading = true
            failed = false
            switch await journeyStore.readHistory(journeyID: journeyID) {
            case .success(let value):
                snapshot = value
            case .failure:
                failed = true
            }
            loading = false
        }
    }
}
#endif
