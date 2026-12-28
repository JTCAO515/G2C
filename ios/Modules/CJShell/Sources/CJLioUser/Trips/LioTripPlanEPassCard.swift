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
        // Passport & national ID numbers (no \b around CJK; ICU treats Han characters as \w)
        try! NSRegularExpression(pattern: #"(?i)(?<![A-Za-z])passport\s*(?:no\.?|number|id|#)?\s*[:#：]?\s*[A-Za-z0-9-]{4,16}"#),
        try! NSRegularExpression(pattern: #"(?:护照号?|证件号?)\s*[:#：]?\s*[A-Za-z0-9-]{4,18}|(?:护照号|证件号?)\s*[:#：]"#),
        // China e-passport (EA-EZ excluding I/O + 7 digits) & legacy E/G/P/M + 8 digits
        try! NSRegularExpression(pattern: #"(?<![A-Za-z0-9])E[A-HJ-NP-Z]\d{7}(?!\d)"#),
        try! NSRegularExpression(pattern: #"(?<![A-Za-z0-9])[EGPM]\d{8}(?!\d)"#),
        try! NSRegularExpression(pattern: #"(?<!\d)\d{17}[\dXx](?!\d)"#),
        // Phone numbers (China mobile, China landline, North American 10-digit, international)
        try! NSRegularExpression(pattern: #"(?i)(?:phone|tel|mobile|手机|电话)\s*[:#：]?\s*[\+\d\-\(\)\s]{6,}"#),
        try! NSRegularExpression(pattern: #"(?<!\d)(?:\+?86[\s\-]?)?1[3-9]\d[\s\-]?\d{4}[\s\-]?\d{4}(?!\d)"#),
        try! NSRegularExpression(pattern: #"\+\d{1,3}[\s\-]?\(?\d{2,4}\)?[\s\-]?\d{3,4}[\s\-]?\d{3,4}"#),
        try! NSRegularExpression(pattern: #"(?<!\d)(?:\(\d{3}\)\s*|\d{3}[\-\.])\d{3}[\-\.]\d{4}(?!\d)"#),
        try! NSRegularExpression(pattern: #"(?<!\d)(?:0\d{2,3}[\-\s]\d{7,8}|\(0\d{2,3}\)\s*\d{7,8})(?!\d)"#),
        // Booking confirmation / PNR / reservation / order codes (including pure-alpha 5-8 char PNRs & space-delimited Conf/Ref/Order)
        try! NSRegularExpression(pattern: #"(?i)(?<![A-Za-z])pnr\s*[:#：]?\s*[A-Za-z0-9-]{5,8}(?![A-Za-z0-9])"#),
        try! NSRegularExpression(pattern: #"(?i)(?<![A-Za-z])(?:pnr|conf(?:irmation)?|booking|reservation|ref|order|voucher)\s*(?:no\.?|number|id|ref|code|#)?\s*[:#：]+\s*[A-Za-z0-9-]{3,}"#),
        try! NSRegularExpression(pattern: #"(?i)(?<![A-Za-z])(?:pnr|conf(?:irmation)?|booking|reservation|ref|order|voucher)\s+(?:no\.?|number|id|ref|code|#)\s*[A-Za-z0-9-]{3,}"#),
        try! NSRegularExpression(pattern: #"(?i)(?<![A-Za-z])(?:conf(?:irmation)?|booking|reservation|ref|order|voucher|pin|password)\s+(?=[A-Za-z0-9-]*\d)[A-Za-z0-9-]{4,}"#),
        try! NSRegularExpression(pattern: #"(?i)(?<![A-Za-z])(?:pin|password)\s*[:#：]\s*\S{3,}"#),
        try! NSRegularExpression(pattern: #"(?:预订号|预定号|预约码|确认码|确认号|订单编号|订单号|取票码|验证码|密码)\s*[:#：]?\s*[A-Za-z0-9-]{3,}"#),
        // Room numbers (colon / No. / compact / letter-prefixed B-1208 / A802 / CJK floor+room)
        try! NSRegularExpression(pattern: #"(?i)(?<![A-Za-z])(?:room|rm|suite)\.?\s*(?:no\.?|#)?\s*[:#：]?\s*(?:[A-Za-z]{1,2}[\-\s]?)?\d{2,5}[A-Za-z]?(?![A-Za-z0-9])"#),
        try! NSRegularExpression(pattern: #"(?:房间号?|房号)\s*[:#：]?\s*[A-Za-z]{0,2}[\-\s]?\d{2,5}[A-Za-z]?|(?<!\d)\d{2,5}[A-Za-z]?\s*[室房]|(?<!\d)\d{1,2}楼\d{3,4}(?!\d)"#),
        // Personal messaging handles (WeChat / WhatsApp / Telegram — colon/hash AND space-delimited, excluding safe payment/app prose)
        try! NSRegularExpression(pattern: #"(?i)(?<![A-Za-z])(?:wechat|weixin|whatsapp|telegram)\s*(?:id|#|no\.?)?\s*[:#：]\s*\S{3,}"#),
        try! NSRegularExpression(pattern: #"(?i)(?<![A-Za-z])(?:wechat|weixin|whatsapp|telegram)\s+(?:(?:id|#|no\.?)\s+)?(?!(?:pay|payment|wallet|app|mini|program|official|account|guide|tips?|setup|help|support|code|qr|scan|card|cards|link|linked|verify|verified|china)\b)@?[A-Za-z0-9_+\-]{4,}"#),
        try! NSRegularExpression(pattern: #"微信号\s*[:#：]?\s*@?[A-Za-z0-9_+\-]{3,}"#),
        try! NSRegularExpression(pattern: #"微信\s*(?:[:#：]\s*|\s+)@?[A-Za-z0-9_+\-]{3,}"#),
        try! NSRegularExpression(pattern: #"(?i)(?<![A-Za-z0-9])wxid_[A-Za-z0-9_\-]{3,}"#),
        // Legal names, emails, personal/private notes
        try! NSRegularExpression(pattern: #"(?i)(?<![A-Za-z])(?:(?:guest|passenger|full|legal)\s+name|guest|passenger|legal\s*name|full\s*name|name)\s*[:：]"#),
        try! NSRegularExpression(pattern: #"(?i)(?<![A-Za-z])(?:(?:personal|private)\s+notes?|notes?|secret|remarks?)\s*[:：]"#),
        try! NSRegularExpression(pattern: #"(?:旅客姓名|真实姓名|姓名|住客|预订人|入住人|私密备注|私人备注|备注)\s*[:：]|私密备注"#),
        try! NSRegularExpression(pattern: #"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"#),
        // Sensitive medical / allergy info
        try! NSRegularExpression(pattern: #"(?i)(?<![A-Za-z])(?:allerg(?:y|ic|ies)|anaphylaxis|peanut|penicillin|insulin|diabet(?:es|ic)|asthma|blood\s*type|epipen|medication|prescription|medical)(?![A-Za-z])"#),
        try! NSRegularExpression(pattern: #"(?:过敏|哮喘|糖尿病|青霉素|花生|胰岛素|血型|用药|病史|急救药)"#),
    ]

    /// Strips invisible/control/format/zero-width scalars BEFORE whitespace collapse, then applies NFKC,
    /// dash unification, and combining-mark folding so full-width or zero-width obfuscated PII cannot bypass R12.
    private static func normalizedForLeakScan(_ raw: String) -> String {
        guard !raw.isEmpty else { return "" }
        var stripped = ""
        stripped.reserveCapacity(raw.count)
        var pendingSpace = false

        for scalar in raw.unicodeScalars {
            switch scalar.value {
            case 0x0009, 0x000A, 0x000B, 0x000C, 0x000D, 0x0085:
                if !stripped.isEmpty { pendingSpace = true }
                continue
            default:
                break
            }
            let category = scalar.properties.generalCategory
            if category == .control
                || category == .format
                || scalar.properties.isDefaultIgnorableCodePoint
                || scalar.properties.isVariationSelector
                || scalar.value == 0x034F {
                continue
            }
            if category == .spaceSeparator
                || category == .lineSeparator
                || category == .paragraphSeparator
                || CharacterSet.whitespacesAndNewlines.contains(scalar) {
                if !stripped.isEmpty { pendingSpace = true }
                continue
            }
            if pendingSpace {
                stripped.append(" ")
                pendingSpace = false
            }
            stripped.unicodeScalars.append(scalar)
        }

        let nfkc = stripped.trimmingCharacters(in: .whitespacesAndNewlines).precomposedStringWithCompatibilityMapping
        var unified = ""
        unified.reserveCapacity(nfkc.count)
        for scalar in nfkc.decomposedStringWithCanonicalMapping.unicodeScalars {
            if scalar.properties.generalCategory == .nonspacingMark { continue }
            switch scalar.value {
            case 0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2015, 0x2212, 0xFE58, 0xFE63, 0xFF0D:
                unified.append("-")
            default:
                unified.unicodeScalars.append(scalar)
            }
        }
        return unified.precomposedStringWithCanonicalMapping
    }

    /// Returns true if `text` contains any private/sensitive indicator prohibited on a taxi/passerby ShowCard.
    static func containsPrivateLeak(_ text: String) -> Bool {
        let normalized = normalizedForLeakScan(text)
        let candidates = normalized == text ? [text] : [text, normalized]
        for candidate in candidates where !candidate.isEmpty {
            let range = NSRange(candidate.startIndex..., in: candidate)
            if privateLeakPatterns.contains(where: { $0.firstMatch(in: candidate, range: range) != nil }) {
                return true
            }
        }
        return false
    }

    /// Cleans a public place name or address, dropping any trailing/bracketed clauses containing private data.
    /// Fails closed (returns nil) if the cleaned text is empty or still triggers `containsPrivateLeak`.
    static func sanitizePublicText(_ raw: String?) -> String? {
        guard let raw else { return nil }
        let segments = raw
            .replacingOccurrences(of: "\r\n", with: "\n")
            .components(separatedBy: CharacterSet(charactersIn: "\n;|｜；"))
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

    /// Builds a strictly R12-sanitized driver ShowCard for a rich itinerary stop (used by `LioTripNextStopCard`).
    static func makeNextStopDriverContent(stop: LioRichItinerary.Stop) -> LioShowCardContent? {
        guard let safe = makePublicShowCard(
            id: "next-stop-card-\(stop.id)",
            requestZH: LioPlaceActions.driverRequestZH,
            placeNameZH: stop.place.nameZH,
            placeNameEN: stop.place.nameEN,
            addressZH: stop.place.driverAddress
        ) else { return nil }
        var content = safe.showCardContent
        if !stop.place.matched {
            content.noteZH = "地址未确认"
            content.noteEN = "Address not confirmed"
        }
        return content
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
            && card.titleLineLimit <= maxTitleLines
            && card.detailLineLimit <= maxSubtitleLines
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

/// Stop card presentation rendered by `todayUpNextCard` and audited against `LioTripCardDensityPolicy`.
/// Stores raw fields/limits faithfully so `LioTripCardDensityPolicy.passesAudit(_:)` catches real density violations;
/// use `bounded(...)` to construct a guaranteed-compliant card for rendering.
struct LioTripStopCardPresentation: Identifiable, Equatable, Sendable {
    let id: String
    let time: String?
    let title: String
    let secondaryTitle: String?
    let subtitle: String?
    let visiblePasses: [LioTripStopPass]
    let titleLineLimit: Int
    let detailLineLimit: Int
    let extraFieldCount: Int

    init(
        id: String,
        time: String?,
        title: String,
        secondaryTitle: String? = nil,
        subtitle: String?,
        passes: [LioTripStopPass],
        titleLineLimit: Int = LioTripCardDensityPolicy.maxTitleLines,
        detailLineLimit: Int = LioTripCardDensityPolicy.maxSubtitleLines,
        extraFieldCount: Int = 0
    ) {
        self.id = id
        let cleanTime = time?.trimmingCharacters(in: .whitespacesAndNewlines)
        self.time = (cleanTime?.isEmpty == false) ? cleanTime : nil
        self.title = title.trimmingCharacters(in: .whitespacesAndNewlines)
        let cleanSecondary = secondaryTitle?.trimmingCharacters(in: .whitespacesAndNewlines)
        self.secondaryTitle = (cleanSecondary?.isEmpty == false && cleanSecondary != self.title) ? cleanSecondary : nil
        let cleanSub = subtitle?.trimmingCharacters(in: .whitespacesAndNewlines)
        self.subtitle = (cleanSub?.isEmpty == false) ? cleanSub : nil
        self.visiblePasses = passes
        self.titleLineLimit = max(1, titleLineLimit)
        self.detailLineLimit = max(1, detailLineLimit)
        self.extraFieldCount = max(0, extraFieldCount)
    }

    /// Constructs a density-bounded stop card for Plan E rendering (`<= 4` fields, `<= 4` lines, `<= 2` pass chips).
    static func bounded(
        id: String,
        time: String?,
        title: String,
        secondaryTitle: String? = nil,
        subtitle: String?,
        passes: [LioTripStopPass]
    ) -> LioTripStopCardPresentation {
        LioTripStopCardPresentation(
            id: id,
            time: time,
            title: title,
            secondaryTitle: secondaryTitle,
            subtitle: subtitle,
            passes: Array(passes.prefix(LioTripCardDensityPolicy.maxVisiblePassChipsPerCard)),
            titleLineLimit: LioTripCardDensityPolicy.maxTitleLines,
            detailLineLimit: LioTripCardDensityPolicy.maxSubtitleLines,
            extraFieldCount: 0
        )
    }

    /// Count of semantic fields shown on this card (unclamped so `passesAudit` detects violations).
    var fieldCount: Int {
        var count = 1 // title
        if time != nil { count += 1 }
        if subtitle != nil { count += 1 }
        if !visiblePasses.isEmpty { count += 1 }
        count += extraFieldCount
        return count
    }

    /// Estimated rendered text lines at standard Dynamic Type (unclamped so `passesAudit` detects violations).
    var estimatedTextLines: Int {
        let rawTitleLines = max(1, Int(ceil(Double(max(title.count, 1)) / 24.0)))
        let titleLines = min(rawTitleLines, titleLineLimit)
        let timeLines = time == nil ? 0 : 1
        let rawSubLines = subtitle.map { max(1, Int(ceil(Double(max($0.count, 1)) / 32.0))) } ?? 0
        let subLines = subtitle == nil ? 0 : min(rawSubLines, detailLineLimit)
        return titleLines + timeLines + subLines
    }
}

/// Resolves in-place passes (hotel confirmation, ticket/reservation, transit code, taxi ShowCard) for a stop card.
enum LioTripStopPassResolver {
    static func passes(
        stopID: String,
        placeID: String? = nil,
        kind: LioRichItinerary.Kind,
        nameZH: String,
        nameEN: String,
        addressZH: String?,
        time: String?,
        savedHotel: LioStayHotel?,
        fixedItems: [LioTripsFixedItemStatus],
        arrivalNumber: String?,
        stopCityKey: String? = nil,
        stopDate: LioTripDay? = nil,
        tripArrivalDate: LioTripDay? = nil,
        tripDepartureDate: LioTripDay? = nil,
        dayNumber: Int? = nil,
        totalDays: Int? = nil,
        language: LioLanguage
    ) -> [LioTripStopPass] {
        var result: [LioTripStopPass] = []
        let trimmedZH = nameZH.trimmingCharacters(in: .whitespacesAndNewlines)
        let trimmedEN = nameEN.trimmingCharacters(in: .whitespacesAndNewlines)
        let hasStopName = !trimmedZH.isEmpty || !trimmedEN.isEmpty
        let displayTitle = language == .chinese
            ? (trimmedZH.isEmpty ? trimmedEN : trimmedZH)
            : (trimmedEN.isEmpty ? trimmedZH : trimmedEN)

        // 1. Hotel confirmation pass (P02/P0): strictly require explicit `stayBinding` and matching stop city
        //    (plus stay window when `stopDate` is known) before binding `savedHotel` — even for unnamed hotel stops.
        let resolvedStopCity: String? = {
            if let explicit = stopCityKey?.trimmingCharacters(in: .whitespacesAndNewlines), !explicit.isEmpty {
                return LioTripsCityResolver.cityID(from: explicit) ?? explicit.lowercased()
            }
            return LioTripsCityResolver.cityID(fromAddress: addressZH)
                ?? LioTripsCityResolver.cityID(from: trimmedZH)
                ?? LioTripsCityResolver.cityID(from: trimmedEN)
        }()
        let matchedHotelItem = fixedItems.first { item in
            item.kind == "hotel" && item.bookingStatus != .cancelled && matchesPlace(item.description, zh: trimmedZH, en: trimmedEN)
        }
        let matchedSavedHotel: LioStayHotel? = savedHotel.flatMap { saved in
            guard let binding = saved.stayBinding else { return nil }
            let savedCity = saved.resolvedCityKey
            if let resolvedStopCity {
                guard let savedCity, savedCity == resolvedStopCity else { return nil }
            }
            if let stopDate {
                if let checkIn = binding.checkIn, stopDate < checkIn { return nil }
                if let checkOut = binding.checkOut, stopDate > checkOut { return nil }
            }
            let idMatches = placeID.flatMap { id in
                guard !id.isEmpty, let savedID = saved.placeID, !savedID.isEmpty else { return false }
                return id == savedID
            } ?? false
            let nameMatches = matchesPlace(saved.place.nameZH, zh: trimmedZH, en: trimmedEN)
                || matchesPlace(saved.place.nameEN, zh: trimmedZH, en: trimmedEN)
            let fallbackUnnamedHotel = kind == .hotel && !hasStopName && resolvedStopCity != nil && savedCity == resolvedStopCity
            return (idMatches || nameMatches || fallbackUnnamedHotel) ? saved : nil
        }

        if kind == .hotel || matchedHotelItem != nil || matchedSavedHotel != nil {
            let hotelNameZH: String = {
                if let saved = matchedSavedHotel, !saved.place.nameZH.isEmpty { return saved.place.nameZH }
                return trimmedZH
            }()
            let hotelNameEN: String = {
                if let saved = matchedSavedHotel, !saved.place.nameEN.isEmpty { return saved.place.nameEN }
                return trimmedEN
            }()
            let hotelAddress = matchedSavedHotel?.place.addressZH ?? addressZH
            var lines: [String] = []
            if let status = matchedHotelItem?.bookingStatus {
                lines.append(status.label(language))
            } else if matchedSavedHotel != nil {
                lines.append(LioTripsPhase2Copy.savedOnPhoneLabel(language))
            }
            if let hotelAddress, !hotelAddress.isEmpty {
                lines.append(hotelAddress)
            }
            if let room = matchedSavedHotel?.roomNumber, !room.isEmpty {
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

        // 2. Transit pass (P03): strictly bound by direction (`arrival` / `intercity` / `departure`), date,
        //    and station/city. Never borrows inbound `arrivalNumber` for departure or intercity stops.
        let stopOwnCode = LioTripPublicShowCardSanitizer.sanitizePublicTransitCode(
            extractTransitToken(from: trimmedEN) ?? extractTransitToken(from: trimmedZH)
        )
        let resolvedTransit = LioTripTransitResolver.resolveStopTransit(
            stopOwnCode: stopOwnCode,
            nameZH: trimmedZH,
            nameEN: trimmedEN,
            kind: kind,
            stopDate: stopDate,
            arrivalDay: tripArrivalDate,
            departureDay: tripDepartureDate,
            dayNumber: dayNumber,
            totalDays: totalDays,
            fixedItems: fixedItems,
            arrivalNumber: arrivalNumber
        )
        let matchedTransit = resolvedTransit.matched
        let transitCode = resolvedTransit.code
        if kind == .transport || matchedTransit != nil || transitCode != nil {
            var lines: [String] = []
            if let dir = resolvedTransit.direction {
                lines.append(LioTripTransitSafetyCopy.directionBadge(dir, language))
            }
            if let code = transitCode {
                lines.append(code)
            } else if resolvedTransit.departurePending {
                lines.append(LioTripTransitSafetyCopy.departureTransitPendingTitle(language))
                lines.append(LioTripTransitSafetyCopy.departureTransitPendingDetail(language))
            }
            if let desc = matchedTransit?.description, !desc.isEmpty { lines.append(desc) }
            if let status = matchedTransit?.bookingStatus { lines.append(status.label(language)) }
            if let time, !time.isEmpty { lines.append(time) }
            let driverCard = LioTripPublicShowCardSanitizer.makePublicShowCard(
                id: "driver-transit-\(stopID)",
                requestZH: "请送我到这里",
                placeNameZH: trimmedZH.isEmpty ? (transitCode ?? trimmedEN) : trimmedZH,
                placeNameEN: trimmedEN,
                addressZH: addressZH,
                publicTransitCode: transitCode
            )
            let subtitle: String? = resolvedTransit.departurePending
                ? LioTripTransitSafetyCopy.departureTransitPendingTitle(language)
                : time
            result.append(LioTripStopPass(
                id: "transit-\(stopID)",
                kind: .transitPass,
                chipTitle: transitCode ?? LioTripPlanEPassCopy.transitPassChip(language),
                symbol: "tram.fill",
                title: displayTitle.isEmpty ? (transitCode ?? trimmedZH) : displayTitle,
                subtitle: subtitle,
                personalLines: lines,
                publicShowCard: driverCard
            ))
        }

        // 3. Ticket / reservation pass (attached on sight / appointment matches).
        let matchedTicket = fixedItems.first { item in
            item.kind == "appointment" && item.bookingStatus != .cancelled
                && matchesPlace(item.description, zh: trimmedZH, en: trimmedEN)
        }
        if let ticket = matchedTicket {
            var lines: [String] = [ticket.description, ticket.bookingStatus.label(language)]
            if let time, !time.isEmpty { lines.append(time) }
            let driverCard = LioTripPublicShowCardSanitizer.makePublicShowCard(
                id: "driver-ticket-\(stopID)",
                requestZH: "请送我到这里",
                placeNameZH: trimmedZH,
                placeNameEN: trimmedEN,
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
            placeNameZH: trimmedZH,
            placeNameEN: trimmedEN,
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
        let cleanZH = zh.trimmingCharacters(in: .whitespacesAndNewlines)
        let cleanEN = en.trimmingCharacters(in: .whitespacesAndNewlines)
        if !cleanZH.isEmpty, trimmed.contains(cleanZH) || cleanZH.contains(trimmed) { return true }
        if !cleanEN.isEmpty, trimmed.localizedCaseInsensitiveContains(cleanEN) || cleanEN.localizedCaseInsensitiveContains(trimmed) {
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

// MARK: - 8-Language Copy (Verified 0 Banned Terms)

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
            ko: "호텔 확인서",
            de: "Hotelpass"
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
            ko: "입장권",
            de: "Ticket"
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
            ko: "교통편",
            de: "Fahrt"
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
            ko: "기사님 카드",
            de: "Für Fahrer"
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
            ko: "본인 확인용",
            de: "Nur für dich"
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
            ko: "기사님께 보여주기 (주소만)",
            de: "Dem Taxifahrer zeigen (nur Adresse)"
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
            ko: "기사님 카드에는 여권, 전화번호, 예약 코드, 객실 번호, 개인 메모가 표시되지 않습니다.",
            de: "Fahrerkarten blenden Reisepass, Telefon, Buchungscodes, Zimmernummer und persönliche Notizen aus."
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
            ko: "객실 \(room)",
            de: "Zimmer \(room)"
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
            ko: "전체 일정 보기",
            de: "Gesamtplan ansehen"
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
            ko: "지난 여행",
            de: "Vergangene Reise"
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
            ko: "종료됨 · 보기 전용",
            de: "Beendet · Nur Ansicht"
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
            ko: "종료된 여행 기록을 불러올 수 없습니다.",
            de: "Dieser Rückblick konnte nicht geladen werden."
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
            ko: "이전 여행 종료를 마무리 중입니다. 탭하여 상태를 확인하세요.",
            de: "Die vorherige Reise wird noch abgeschlossen. Tippen zum Prüfen."
        )
    }

    static func showCardUnavailableTitle(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Driver card unavailable",
            zh: "暂无法生成出示卡",
            fr: "Carte chauffeur indisponible",
            ja: "運転手カードを表示できません",
            ru: "Карточка для водителя недоступна",
            es: "Tarjeta para conductor no disponible",
            ko: "기사님 카드를 표시할 수 없습니다",
            de: "Fahrerkarte nicht verfügbar"
        )
    }

    static func showCardUnavailableMessage(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "No public place name or street address is available to show safely. Private details stay hidden.",
            zh: "暂无可安全展示的公开地名或街道地址，你的个人私密信息已自动隐藏。",
            fr: "Aucun nom de lieu ou adresse publique à afficher en sécurité. Vos informations privées restent masquées.",
            ja: "安全に表示できる公開地名・住所がありません。個人情報は引き続き非表示です。",
            ru: "Нет публичного названия или адреса для безопасного показа. Личные данные скрыты.",
            es: "No hay un lugar o dirección pública segura para mostrar. Tus datos privados siguen ocultos.",
            ko: "안전하게 보여줄 공개 장소명이나 주소가 없습니다. 개인정보는 계속 숨겨집니다.",
            de: "Kein öffentlicher Ortsname oder Straßenname zum sicheren Zeigen vorhanden. Private Angaben bleiben verborgen."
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
            ko: "닫기",
            de: "Schließen"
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
                            onOpenPublicShowCard(publicCard)
                            dismiss()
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

/// Safe fail-closed fallback view shown whenever a driver ShowCard cannot be formed safely (R12),
/// guaranteeing an accessible Close button instead of an empty white sheet.
struct LioTripSafeShowCardFallbackSheet: View {
    let language: LioLanguage
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                Label(LioTripPlanEPassCopy.showCardUnavailableTitle(language), systemImage: "lock.shield")
                    .font(LioTheme.display(.title3).weight(.bold))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.isHeader)
                Text(LioTripPlanEPassCopy.showCardUnavailableMessage(language))
                    .font(.body)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            .lioPageCanvas()
            .navigationTitle(LioTripPlanEPassCopy.taxiCardChip(language))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button(LioTripPlanEPassCopy.closeButton(language)) { dismiss() }
                        .frame(minWidth: 44, minHeight: 44)
                        .accessibilityIdentifier("lio.trips.showcard-fallback.close")
                }
            }
        }
        .accessibilityIdentifier("lio.trips.showcard-fallback.sheet")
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
                                Text(LioTripLocaleCopy.pick(
                                    language,
                                    en: "Want to go",
                                    zh: "想去",
                                    fr: "Envies",
                                    ja: "行きたい場所",
                                    ru: "Хочу посетить",
                                    es: "Quiero ir",
                                    ko: "가고 싶은 곳",
                                    de: "Möchte ich hin"
                                ))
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

/// Persistent list of ended cloud journeys so travelers can reopen read-only trip history after app restarts (P06).
struct LioEndedJourneyListSheet: View {
    let records: [LioEndedJourneyRecord]
    let journeyStore: LioJourneyStore
    let language: LioLanguage
    @Environment(\.dismiss) private var dismiss
    @State private var selectedRecord: LioEndedJourneyRecord?

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                    if records.isEmpty {
                        Text(LioTripEndCopy.pastTripsListEmpty(language))
                            .font(.subheadline)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                            .padding(LioTheme.Spacing.md)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                            .accessibilityIdentifier("lio.trips.past-list.empty")
                    } else {
                        ForEach(records) { record in
                            Button {
                                selectedRecord = record
                            } label: {
                                HStack(alignment: .center, spacing: LioTheme.Spacing.sm) {
                                    Image(systemName: "archivebox")
                                        .foregroundStyle(LioTheme.inkSecondary)
                                        .accessibilityHidden(true)
                                    VStack(alignment: .leading, spacing: 3) {
                                        Text(record.title ?? LioTripPlanEPassCopy.historyTitle(language))
                                            .font(.headline)
                                            .foregroundStyle(LioTheme.ink)
                                            .fixedSize(horizontal: false, vertical: true)
                                        if let endedLabel = LioTripEndCopy.endedOnLabel(record.endedAt, language) {
                                            Text(endedLabel)
                                                .font(.footnote)
                                                .foregroundStyle(LioTheme.inkSecondary)
                                        } else {
                                            Text(LioTripPlanEPassCopy.readOnlyBadge(language))
                                                .font(.footnote)
                                                .foregroundStyle(LioTheme.inkSecondary)
                                        }
                                    }
                                    Spacer(minLength: 0)
                                    Image(systemName: "chevron.right")
                                        .font(.footnote.weight(.semibold))
                                        .foregroundStyle(LioTheme.inkSecondary)
                                        .accessibilityHidden(true)
                                }
                                .padding(LioTheme.Spacing.md)
                                .frame(maxWidth: .infinity, minHeight: 56, alignment: .leading)
                                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                                .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                            }
                            .buttonStyle(.plain)
                            .accessibilityIdentifier("lio.trips.past-list.row.\(record.journeyID)")
                        }
                    }
                }
                .padding(LioTheme.Spacing.md)
            }
            .lioPageCanvas()
            .navigationTitle(LioTripEndCopy.pastTripsListTitle(language))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button(LioTripPlanEPassCopy.closeButton(language)) { dismiss() }
                        .frame(minWidth: 44, minHeight: 44)
                        .accessibilityIdentifier("lio.trips.past-list.close")
                }
            }
            .sheet(item: $selectedRecord) { record in
                LioHistoricalJourneySheet(
                    journeyID: record.journeyID,
                    journeyStore: journeyStore,
                    language: language
                )
            }
        }
        .accessibilityIdentifier("lio.trips.past-list.sheet")
    }
}
#endif
