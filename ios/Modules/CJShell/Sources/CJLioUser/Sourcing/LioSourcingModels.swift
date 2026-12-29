import Foundation

/// Four major China supply-chain sourcing hubs covered by Build 111-B (`#B03 China Sourcing Pro`).
public enum LioSourcingHub: String, CaseIterable, Codable, Identifiable, Hashable, Sendable {
    case guangzhou
    case shenzhen
    case foshan
    case yiwu

    public var id: String { rawValue }

    /// Authoritative 6-digit PRC GB/T 2260 administrative division code.
    public var adcode: String {
        switch self {
        case .guangzhou: "440100"
        case .shenzhen: "440300"
        case .foshan: "440600"
        case .yiwu: "330782"
        }
    }

    public func title(_ language: LioLanguage) -> String {
        switch self {
        case .guangzhou:
            return language.pick(
                en: "Guangzhou",
                zh: "广州",
                fr: "Canton",
                ja: "広州",
                ru: "Гуанчжоу",
                es: "Cantón",
                ko: "광저우",
                de: "Guangzhou"
            )
        case .shenzhen:
            return language.pick(
                en: "Shenzhen",
                zh: "深圳",
                fr: "Shenzhen",
                ja: "深圳",
                ru: "Шэньчжэнь",
                es: "Shenzhen",
                ko: "선전",
                de: "Shenzhen"
            )
        case .foshan:
            return language.pick(
                en: "Foshan",
                zh: "佛山",
                fr: "Foshan",
                ja: "仏山",
                ru: "Фошань",
                es: "Foshan",
                ko: "포산",
                de: "Foshan"
            )
        case .yiwu:
            return language.pick(
                en: "Yiwu",
                zh: "义乌",
                fr: "Yiwu",
                ja: "義烏",
                ru: "Иу",
                es: "Yiwu",
                ko: "이우",
                de: "Yiwu"
            )
        }
    }

    public func specialty(_ language: LioLanguage) -> String {
        switch self {
        case .guangzhou:
            return language.pick(
                en: "Apparel, fabrics & trims, OEM luggage, Canton Fair",
                zh: "服装批发、纺织面料、箱包 OEM 与广交会",
                fr: "Mode, tissus, bagagerie OEM et Foire de Canton",
                ja: "アパレル・生地・OEMバッグ・広交会",
                ru: "Одежда, ткани, OEM-сумки и Кантонская ярмарка",
                es: "Moda, telas, equipaje OEM y Feria de Cantón",
                ko: "의류·원단·OEM 가방·캔톤페어",
                de: "Bekleidung, Stoffe, OEM-Taschen & Kanton-Messe"
            )
        case .shenzhen:
            return language.pick(
                en: "Huaqiangbei electronics & Shuibei jewelry",
                zh: "华强北电子元器件与水贝珠宝供应链",
                fr: "Électronique à Huaqiangbei et joaillerie à Shuibei",
                ja: "華強北の電子部品・水貝ジュエリー",
                ru: "Электроника Хуацянбэй и ювелирный центр Шуйбэй",
                es: "Electrónica en Huaqiangbei y joyería en Shuibei",
                ko: "화창베이 전자부품 · 수이베이 주얼리",
                de: "Elektronik in Huaqiangbei & Schmuck in Shuibei"
            )
        case .foshan:
            return language.pick(
                en: "Lecong Louvre, Sunlink furniture & materials",
                zh: "乐从罗浮宫、顺联家具与龙江材料带",
                fr: "Meubles à Lecong Louvre, Sunlink et matériaux",
                ja: "楽従ルーヴル・順聯家具と龍江資材帯",
                ru: "Мебель Лэцун (Louvre, Sunlink) и материалы",
                es: "Muebles en Lecong Louvre, Sunlink y materiales",
                ko: "러충 루브르·순롄 가구 및 룽장 자재 벨트",
                de: "Möbel in Lecong Louvre, Sunlink & Materialien"
            )
        case .yiwu:
            return language.pick(
                en: "Trade City Districts 1–6 & Global Digital Trade Center",
                zh: "国际商贸城 1–6 区及六区全球数贸中心",
                fr: "Trade City Zones 1–6 et Global Digital Trade Center",
                ja: "国際商貿城1〜6区・グローバルデジタル貿易センター",
                ru: "Рынок Иу (секции 1–6) и Центр цифровой торговли",
                es: "Trade City Distritos 1–6 y Centro Digital Global",
                ko: "국제상무성 1–6구 및 글로벌 디지털 무역센터",
                de: "Trade City Bezirke 1–6 & Global Digital Trade Center"
            )
        }
    }
}

/// Product compliance certifications commonly requested by international buyers.
public enum LioSourcingCertification: String, CaseIterable, Codable, Identifiable, Hashable, Sendable {
    case ce = "CE"
    case fcc = "FCC"
    case ul = "UL"
    case rohs = "RoHS"
    case ccc = "3C"

    public var id: String { rawValue }
    public var badgeLabel: String { rawValue }
}

/// Standard international trade terms recorded alongside supplier quotes.
public enum LioSourcingIncoterm: String, CaseIterable, Codable, Identifiable, Hashable, Sendable {
    case exw = "EXW"
    case fob = "FOB"
    case cif = "CIF"
    case ddp = "DDP"

    public var id: String { rawValue }
}

/// Single localized 8-language text bundle (zero binary fallback).
public struct LioSourcingCopy: Equatable, Hashable, Sendable {
    public let en: String
    public let zh: String
    public let fr: String
    public let ja: String
    public let ru: String
    public let es: String
    public let ko: String
    public let de: String

    public init(
        en: String,
        zh: String,
        fr: String,
        ja: String,
        ru: String,
        es: String,
        ko: String,
        de: String
    ) {
        self.en = en
        self.zh = zh
        self.fr = fr
        self.ja = ja
        self.ru = ru
        self.es = es
        self.ko = ko
        self.de = de
    }

    public func text(_ language: LioLanguage) -> String {
        language.pick(en: en, zh: zh, fr: fr, ja: ja, ru: ru, es: es, ko: ko, de: de)
    }
}

/// Structured floor highlight inside a sourcing wholesale market.
public struct LioSourcingFloor: Identifiable, Equatable, Hashable, Sendable {
    public let id: String
    public let floorLabel: LioSourcingCopy
    public let focus: LioSourcingCopy

    public init(id: String, floorLabel: LioSourcingCopy, focus: LioSourcingCopy) {
        self.id = id
        self.floorLabel = floorLabel
        self.focus = focus
    }

    /// Convenience initializer for language-neutral floor codes (e.g. `F1–F4`, `B2–F3`).
    public init(id: String, floorCode: String, focus: LioSourcingCopy) {
        self.id = id
        self.floorLabel = LioSourcingCopy(
            en: floorCode,
            zh: floorCode,
            fr: floorCode,
            ja: floorCode,
            ru: floorCode,
            es: floorCode,
            ko: floorCode,
            de: floorCode
        )
        self.focus = focus
    }
}

/// Structured transit card for reaching a hub or market (pairs with pure Chinese driver ShowCard).
public struct LioSourcingTransitCard: Identifiable, Equatable, Hashable, Sendable {
    public let id: String
    public let hub: LioSourcingHub
    public let nameZH: String
    public let addressZH: String
    public let name: LioSourcingCopy
    public let metro: LioSourcingCopy
    public let note: LioSourcingCopy

    func driverShowCard(language: LioLanguage) -> LioShowCardContent {
        let useGloss = language != .english && language != .chinese
        let glossLines = [
            name.text(language),
            metro.text(language),
            note.text(language),
        ]
        // `.driver` presentation already supplies the greeting ("师傅您好，请送我到：") and closing ("谢谢！"),
        // so `leadZH` stays nil and `noteZH` omits duplicate greetings/thanks.
        return LioShowCardContent(
            leadZH: nil,
            mainZH: nameZH,
            detailsZH: ["地址：\(addressZH)"],
            english: [name.en, metro.en],
            noteZH: "请按导航路线行驶。",
            noteEN: "Please follow navigation to this wholesale hub.",
            presentation: .driver,
            gloss: useGloss ? glossLines : [],
            glossLanguage: useGloss ? language : .english
        )
    }
}

/// Structured wholesale market entry inside a supply-chain hub.
public struct LioSourcingMarket: Identifiable, Equatable, Hashable, Sendable {
    public let id: String
    public let hub: LioSourcingHub
    public let nameZH: String
    public let addressZH: String
    public let name: LioSourcingCopy
    public let metro: LioSourcingCopy
    public let hours: LioSourcingCopy
    public let floors: [LioSourcingFloor]
    public let buyerTips: [LioSourcingCopy]

    func driverShowCard(language: LioLanguage) -> LioShowCardContent {
        let useGloss = language != .english && language != .chinese
        let glossLines = [name.text(language), metro.text(language), hours.text(language)]
        return LioShowCardContent(
            leadZH: nil,
            mainZH: nameZH,
            detailsZH: ["地址：\(addressZH)"],
            english: [name.en, metro.en],
            noteZH: "请停在方便下车的正门入口。",
            noteEN: "Please drop me off at the main entrance.",
            presentation: .driver,
            gloss: useGloss ? glossLines : [],
            glossLanguage: useGloss ? language : .english
        )
    }
}

/// Private buyer sample + supplier CRM entry kept exclusively inside the encrypted on-device vault.
public struct LioSourcingSampleRecord: Identifiable, Codable, Equatable, Hashable, Sendable {
    public static let defaultFXRateCNYPerUSD: Double = 7.20
    public static let maxTextLength: Int = 240
    public static let maxNotesLength: Int = 600

    public var id: UUID
    public var createdAt: Date
    public var updatedAt: Date
    public var hub: LioSourcingHub
    public var marketName: String
    public var boothNumber: String
    public var productTitle: String
    public var supplierName: String
    public var wechatNote: String
    public var photoReferenceID: String?
    public var unitPriceCNY: Double
    public var fxRateCNYPerUSD: Double
    public var moq: Int
    public var leadTimeDays: Int
    public var incoterm: LioSourcingIncoterm
    public var certifications: Set<LioSourcingCertification>
    public var notes: String

    public init(
        id: UUID = UUID(),
        createdAt: Date = Date(),
        updatedAt: Date = Date(),
        hub: LioSourcingHub = .guangzhou,
        marketName: String = "",
        boothNumber: String = "",
        productTitle: String,
        supplierName: String = "",
        wechatNote: String = "",
        photoReferenceID: String? = nil,
        unitPriceCNY: Double = 0,
        fxRateCNYPerUSD: Double = LioSourcingSampleRecord.defaultFXRateCNYPerUSD,
        moq: Int = 100,
        leadTimeDays: Int = 15,
        incoterm: LioSourcingIncoterm = .exw,
        certifications: Set<LioSourcingCertification> = [],
        notes: String = ""
    ) {
        self.id = id
        self.createdAt = createdAt
        self.updatedAt = updatedAt
        self.hub = hub
        self.marketName = marketName
        self.boothNumber = boothNumber
        self.productTitle = productTitle
        self.supplierName = supplierName
        self.wechatNote = wechatNote
        self.photoReferenceID = photoReferenceID
        self.unitPriceCNY = unitPriceCNY
        self.fxRateCNYPerUSD = fxRateCNYPerUSD
        self.moq = moq
        self.leadTimeDays = leadTimeDays
        self.incoterm = incoterm
        self.certifications = certifications
        self.notes = notes
    }

    /// Automatic RMB -> USD unit price conversion using the record's FX rate.
    public var unitPriceUSD: Double {
        guard unitPriceCNY.isFinite, unitPriceCNY >= 0, fxRateCNYPerUSD.isFinite, fxRateCNYPerUSD > 0 else {
            return 0
        }
        return (unitPriceCNY / fxRateCNYPerUSD * 100).rounded() / 100.0
    }

    /// Estimated total USD value for one MOQ order (`unitPriceUSD * moq`).
    public var moqTotalUSD: Double {
        guard moq > 0 else { return 0 }
        return (unitPriceUSD * Double(moq) * 100).rounded() / 100.0
    }

    public var sortedCertificationLabels: [String] {
        LioSourcingCertification.allCases
            .filter { certifications.contains($0) }
            .map(\.badgeLabel)
    }

    public static func isValidPhotoReferenceID(_ raw: String) -> Bool {
        // Strictly single-segment lowercase safe filename (blocks `/`, `\`, `..`, whitespace, control chars).
        guard !raw.isEmpty, raw.count <= 80, !raw.contains(".."), !raw.contains("/"), !raw.contains("\\") else {
            return false
        }
        return raw.range(of: #"^sample-[a-z0-9][a-z0-9-]{0,63}\.(?:enc|jpg)$"#, options: .regularExpression) != nil
    }

    public func validate() throws {
        let title = productTitle.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !title.isEmpty, title.count <= Self.maxTextLength else {
            throw LioSourcingVaultFailure.invalidRecord
        }
        if let photoRef = photoReferenceID {
            guard Self.isValidPhotoReferenceID(photoRef) else {
                throw LioSourcingVaultFailure.invalidRecord
            }
        }
        let shortFields = [marketName, boothNumber, supplierName, wechatNote]
        guard shortFields.allSatisfy({ $0.count <= Self.maxTextLength && $0.utf8.count <= Self.maxTextLength * 4 }) else {
            throw LioSourcingVaultFailure.invalidRecord
        }
        guard notes.count <= Self.maxNotesLength, notes.utf8.count <= Self.maxNotesLength * 4 else {
            throw LioSourcingVaultFailure.invalidRecord
        }
        guard unitPriceCNY.isFinite, unitPriceCNY >= 0, unitPriceCNY <= 10_000_000 else {
            throw LioSourcingVaultFailure.invalidRecord
        }
        guard fxRateCNYPerUSD.isFinite, fxRateCNYPerUSD > 0.1, fxRateCNYPerUSD <= 100.0 else {
            throw LioSourcingVaultFailure.invalidRecord
        }
        guard moq >= 0, moq <= 10_000_000, leadTimeDays >= 0, leadTimeDays <= 3650 else {
            throw LioSourcingVaultFailure.invalidRecord
        }
    }
}

/// Allocation-free locale-tolerant numeric parser supporting both `.` and `,` decimal separators
/// (for French, German, Russian, and Spanish `.decimalPad` keyboards) while failing closed on malformed input.
public enum LioSourcingNumberParser {
    public static func parseNonNegativeDecimal(_ raw: String) -> Double? {
        let cleaned = raw
            .trimmingCharacters(in: .whitespacesAndNewlines)
            .replacingOccurrences(of: " ", with: "")
            .replacingOccurrences(of: "\u{00A0}", with: "")
            .replacingOccurrences(of: "\u{202F}", with: "")
        guard !cleaned.isEmpty else { return nil }
        // Only ASCII digits, comma, and dot are accepted.
        guard cleaned.unicodeScalars.allSatisfy({ ($0 >= "0" && $0 <= "9") || $0 == "." || $0 == "," }) else {
            return nil
        }

        let commaCount = cleaned.filter { $0 == "," }.count
        let dotCount = cleaned.filter { $0 == "." }.count
        let normalized: String

        if commaCount > 0 && dotCount > 0 {
            guard let lastComma = cleaned.lastIndex(of: ","),
                  let lastDot = cleaned.lastIndex(of: ".") else { return nil }
            if lastComma > lastDot {
                // European format e.g. `1.234,50`
                guard commaCount == 1 else { return nil }
                let parts = cleaned.split(separator: ",", omittingEmptySubsequences: false)
                guard parts.count == 2, isValidGroupedInteger(String(parts[0]), separator: ".") else { return nil }
                normalized = parts[0].replacingOccurrences(of: ".", with: "") + "." + parts[1]
            } else {
                // US/UK format e.g. `1,234.50`
                guard dotCount == 1 else { return nil }
                let parts = cleaned.split(separator: ".", omittingEmptySubsequences: false)
                guard parts.count == 2, isValidGroupedInteger(String(parts[0]), separator: ",") else { return nil }
                normalized = parts[0].replacingOccurrences(of: ",", with: "") + "." + parts[1]
            }
        } else if commaCount > 0 {
            if commaCount == 1 {
                normalized = cleaned.replacingOccurrences(of: ",", with: ".")
            } else if isValidGroupedInteger(cleaned, separator: ",") {
                normalized = cleaned.replacingOccurrences(of: ",", with: "")
            } else {
                return nil
            }
        } else if dotCount > 0 {
            if dotCount == 1 {
                normalized = cleaned
            } else if isValidGroupedInteger(cleaned, separator: ".") {
                normalized = cleaned.replacingOccurrences(of: ".", with: "")
            } else {
                return nil
            }
        } else {
            normalized = cleaned
        }

        guard !normalized.hasPrefix("."), !normalized.hasSuffix("."),
              let value = Double(normalized), value.isFinite, value >= 0 else {
            return nil
        }
        return value
    }

    public static func parseNonNegativeInt(_ raw: String) -> Int? {
        let cleaned = raw
            .trimmingCharacters(in: .whitespacesAndNewlines)
            .replacingOccurrences(of: " ", with: "")
            .replacingOccurrences(of: "\u{00A0}", with: "")
        guard !cleaned.isEmpty,
              cleaned.unicodeScalars.allSatisfy({ $0 >= "0" && $0 <= "9" }),
              let value = Int(cleaned), value >= 0 else {
            return nil
        }
        return value
    }

    private static func isValidGroupedInteger(_ text: String, separator: Character) -> Bool {
        let groups = text.split(separator: separator, omittingEmptySubsequences: false)
        guard groups.count >= 2,
              let first = groups.first, !first.isEmpty, first.count <= 3,
              groups.dropFirst().allSatisfy({ $0.count == 3 }) else {
            return false
        }
        return true
    }
}

/// UTF-8 BOM RFC 4180 Excel-compatible English procurement sheet exporter with formula-injection defense.
public enum LioSourcingCSVExporter {
    public static let utf8BOM = "\u{FEFF}"
    public static let headers: [String] = [
        "Date",
        "Hub",
        "Market",
        "Booth No.",
        "Product",
        "Supplier",
        "WeChat / Card Note",
        "Unit Price (CNY)",
        "FX Rate (CNY/USD)",
        "Unit Price (USD)",
        "MOQ",
        "Est. MOQ Total (USD)",
        "Lead Time (Days)",
        "Incoterm",
        "Certifications",
        "Photo Ref",
        "Notes",
    ]

    /// Neutralizes spreadsheet formula injection (`=`, `+`, `-`, `@`, `\t`, `\r`) even when preceded by
    /// whitespace, control characters, or zero-width Unicode characters (CWE-1236).
    public static func sanitizeCell(_ raw: String) -> String {
        let cleaned = raw
            .replacingOccurrences(of: "\r\n", with: " ")
            .replacingOccurrences(of: "\r", with: " ")
            .replacingOccurrences(of: "\n", with: " ")
            .replacingOccurrences(of: "\u{0085}", with: " ")
            .replacingOccurrences(of: "\u{2028}", with: " ")
            .replacingOccurrences(of: "\u{2029}", with: " ")
            .replacingOccurrences(of: "\u{000B}", with: " ")
            .replacingOccurrences(of: "\u{000C}", with: " ")
        let firstVisible = cleaned.unicodeScalars.first { scalar in
            let cat = scalar.properties.generalCategory
            if cat == .format || cat == .control || cat == .spaceSeparator || cat == .lineSeparator || cat == .paragraphSeparator {
                return false
            }
            return !CharacterSet.whitespacesAndNewlines.contains(scalar)
        }
        let dangerousPrefix = firstVisible.map { scalar in
            scalar == "=" || scalar == "+" || scalar == "-" || scalar == "@"
        } ?? false
        let startsWithTabOrCR = cleaned.hasPrefix("\t") || cleaned.hasPrefix("\r")
        return (dangerousPrefix || startsWithTabOrCR) ? ("'" + cleaned) : cleaned
    }

    public static func escapeCSVField(_ raw: String) -> String {
        let safe = sanitizeCell(raw)
        if safe.contains(",") || safe.contains("\"") || safe.contains("\n") || safe.contains("\r") {
            return "\"" + safe.replacingOccurrences(of: "\"", with: "\"\"") + "\""
        }
        return safe
    }

    public static func exportCSVString(_ records: [LioSourcingSampleRecord]) -> String {
        var lines: [String] = [headers.map(escapeCSVField).joined(separator: ",")]
        for rec in records {
            let dayString = LioCachedFormatters.isoDayUTC.withFormatter { $0.string(from: rec.createdAt) }
            let row: [String] = [
                dayString,
                rec.hub.title(.english),
                rec.marketName,
                rec.boothNumber,
                rec.productTitle,
                rec.supplierName,
                rec.wechatNote,
                String(format: "%.2f", rec.unitPriceCNY),
                String(format: "%.4f", rec.fxRateCNYPerUSD),
                String(format: "%.2f", rec.unitPriceUSD),
                String(rec.moq),
                String(format: "%.2f", rec.moqTotalUSD),
                String(rec.leadTimeDays),
                rec.incoterm.rawValue,
                rec.sortedCertificationLabels.joined(separator: "; "),
                rec.photoReferenceID ?? "",
                rec.notes,
            ]
            lines.append(row.map(escapeCSVField).joined(separator: ","))
        }
        return utf8BOM + lines.joined(separator: "\r\n") + "\r\n"
    }

    public static func exportCSVData(_ records: [LioSourcingSampleRecord]) -> Data {
        Data(exportCSVString(records).utf8)
    }
}
