import Foundation

/// Deterministic local Chinese keyword builder for Shop with Lio.
/// Produces 1–4 sanitized search phrases so travellers can copy and paste into their preferred shopping
/// or map app manually. Zero external API calls, zero affiliate links, zero automatic redirects.
enum LioShopKeywords {
    static let maxKeywordCount = 4
    static let maxKeywordLength = 40
    static let maxFieldLength = 32

    /// Strips control, format (bidi overrides, zero-width spaces), and line-separator characters,
    /// collapses whitespace runs into single spaces, caps length, and optionally trims boundary spaces.
    /// Pass `trimWhitespace: false` during live `TextField` editing so trailing spaces are preserved mid-input.
    static func sanitizeField(
        _ raw: String,
        maxLength: Int = maxFieldLength,
        trimWhitespace: Bool = true
    ) -> String {
        guard maxLength > 0, !raw.isEmpty else { return "" }
        var cleaned = ""
        cleaned.reserveCapacity(min(raw.count, maxLength))
        var pendingSpace = false

        for scalar in raw.unicodeScalars {
            let category = scalar.properties.generalCategory
            if CharacterSet.whitespacesAndNewlines.contains(scalar)
                || category == .lineSeparator
                || category == .paragraphSeparator {
                if !cleaned.isEmpty { pendingSpace = true }
                continue
            }
            if category == .control || category == .format {
                continue
            }
            if pendingSpace {
                cleaned.append(" ")
                pendingSpace = false
            }
            cleaned.unicodeScalars.append(scalar)
        }

        if !trimWhitespace {
            if pendingSpace && cleaned.count < maxLength {
                cleaned.append(" ")
            }
            guard cleaned.count > maxLength else { return cleaned }
            return String(cleaned.prefix(maxLength))
        }

        let trimmed = cleaned.trimmingCharacters(in: .whitespacesAndNewlines)
        guard trimmed.count > maxLength else { return trimmed }
        return String(trimmed.prefix(maxLength)).trimmingCharacters(in: .whitespacesAndNewlines)
    }

    static func generate(from spec: LioShopItemSpec, barcodes: [String] = []) -> [String] {
        let brand = sanitizeField(spec.brand, maxLength: 20)
        let model = sanitizeField(spec.modelOrSKU, maxLength: 24)
        let variant = sanitizeField(spec.variantOrRegion, maxLength: 16)
        let capacity = sanitizeField(spec.capacityOrQty, maxLength: 16)
        let firstBarcode = barcodes.compactMap { raw -> String? in
            let sanitized = sanitizeField(raw, maxLength: 32)
            guard (6...32).contains(sanitized.count),
                  sanitized.allSatisfy({ $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "-") }) else {
                return nil
            }
            return sanitized
        }.first

        var rawPhrases: [String] = []

        let fullSpec = [brand, model, variant, capacity].filter { !$0.isEmpty }.joined(separator: " ")
        if !fullSpec.isEmpty {
            rawPhrases.append(fullSpec)
        }

        let core = [brand, model].filter { !$0.isEmpty }.joined(separator: " ")
        if !core.isEmpty {
            rawPhrases.append(core)
            if !variant.isEmpty {
                rawPhrases.append([core, variant].joined(separator: " "))
            } else {
                rawPhrases.append([core, "国行 港版 区别"].joined(separator: " "))
            }
            rawPhrases.append([core, "官方 标价"].joined(separator: " "))
        } else if !variant.isEmpty || !capacity.isEmpty {
            rawPhrases.append([variant, capacity, "规格"].filter { !$0.isEmpty }.joined(separator: " "))
        }

        if let firstBarcode {
            rawPhrases.append(firstBarcode)
        }

        var seen = Set<String>()
        var result: [String] = []
        for phrase in rawPhrases {
            let clean = sanitizeField(phrase, maxLength: maxKeywordLength)
            guard !clean.isEmpty, seen.insert(clean.lowercased()).inserted else { continue }
            result.append(clean)
            if result.count >= maxKeywordCount { break }
        }
        return result
    }

    static func usageHint(_ language: LioLanguage) -> String {
        switch language {
        case .english:
            "Copy a phrase and search manually in your preferred shopping or map app. Lio never opens external stores or fetches listings."
        case .chinese:
            "复制后可自行在常用电商或地图 App 检索；Lio 不会自动外跳或抓取商品页面。"
        case .french:
            "Copiez une expression et lancez la recherche manuellement dans votre application d’achat ou de carte. Lio n’ouvre jamais de boutique externe."
        case .japanese:
            "フレーズをコピーして、普段お使いのショッピングアプリや地図アプリで手動検索してください。Lio が外部サイトを自動で開いたり商品を読み込むことはありません。"
        case .russian:
            "Скопируйте фразу и вручную найдите товар в удобном приложении магазина или карт. Lio не открывает внешние магазины и не загружает карточки."
        case .spanish:
            "Copia una frase y busca manualmente en tu aplicación de compras o mapas preferida. Lio nunca abre tiendas externas ni carga anuncios."
        case .korean:
            "검색어를 복사해 자주 쓰는 쇼핑 앱이나 지도 앱에서 직접 검색하세요. Lio는 외부 쇼핑몰을 자동으로 열거나 상품 정보를 불러오지 않습니다."
        case .german:
            "Kopiere einen Suchbegriff und suche manuell in deiner bevorzugten Shopping- oder Karten-App. Lio öffnet niemals externe Shops und ruft keine Angebote ab."
        }
    }
}
