import Foundation

/// Structured Scan `visual_input` bridge matching `backend/cj_api/lio_harness/visual.py` (#3589 Milestone C).
/// Carries only validated metadata (`image_crop` label, `barcode`, `manual_quote` CNY string, optional OCR excerpt) —
/// never raw image bytes, URLs, or dietary/allergy memory.
struct LioScanVisualInput: Equatable, Sendable, Codable {
    enum InputKind: String, CaseIterable, Sendable, Codable {
        case imageCrop = "image_crop"
        case barcode
        case manualQuote = "manual_quote"
    }

    enum WireScanMode: String, Sendable, Codable {
        case ask
        case menu
        case shop

        init(_ mode: LioScanMode) {
            switch mode {
            case .askLio: self = .ask
            case .menu: self = .menu
            case .shop: self = .shop
            }
        }
    }

    let scanMode: WireScanMode
    let inputKind: InputKind
    let cropLabel: String?
    let barcode: String?
    let quotedPriceCNY: String?
    let ocrExcerpt: String?

    enum CodingKeys: String, CodingKey {
        case scanMode = "scan_mode"
        case inputKind = "input_kind"
        case cropLabel = "crop_label"
        case barcode
        case quotedPriceCNY = "quoted_price_cny"
        case ocrExcerpt = "ocr_excerpt"
    }

    init?(
        mode: LioScanMode,
        inputKind: InputKind,
        cropLabel: String? = nil,
        barcode: String? = nil,
        quotedPriceCNY: String? = nil,
        ocrExcerpt: String? = nil
    ) {
        let cleanCrop = Self.cleanLine(cropLabel, maxChars: 120)
        let cleanBarcode = Self.cleanBarcode(barcode)
        let cleanPrice = Self.cleanPrice(quotedPriceCNY)
        let cleanOCR = Self.cleanLine(ocrExcerpt, maxChars: 300)
        switch inputKind {
        case .barcode where cleanBarcode == nil: return nil
        case .manualQuote where cleanPrice == nil: return nil
        case .imageCrop where cleanCrop == nil && cleanOCR == nil: return nil
        default: break
        }
        self.scanMode = WireScanMode(mode)
        self.inputKind = inputKind
        self.cropLabel = cleanCrop
        self.barcode = cleanBarcode
        self.quotedPriceCNY = cleanPrice
        self.ocrExcerpt = cleanOCR
    }

    func toHarnessPayload() -> [String: String] {
        var out: [String: String] = [
            "scan_mode": scanMode.rawValue,
            "input_kind": inputKind.rawValue,
        ]
        if let cropLabel { out["crop_label"] = cropLabel }
        if let barcode { out["barcode"] = barcode }
        if let quotedPriceCNY { out["quoted_price_cny"] = quotedPriceCNY }
        if let ocrExcerpt { out["ocr_excerpt"] = ocrExcerpt }
        return out
    }

    private static func cleanLine(_ raw: String?, maxChars: Int) -> String? {
        guard let trimmed = raw?.split(whereSeparator: \.isWhitespace).joined(separator: " "),
              !trimmed.isEmpty,
              trimmed.unicodeScalars.allSatisfy({ !CharacterSet.controlCharacters.contains($0) })
        else { return nil }
        return String(trimmed.prefix(maxChars))
    }

    private static func cleanBarcode(_ raw: String?) -> String? {
        guard let trimmed = raw?.trimmingCharacters(in: .whitespacesAndNewlines),
              !trimmed.isEmpty,
              trimmed.count <= 32,
              trimmed.allSatisfy({ ("a"..."z").contains($0) || ("A"..."Z").contains($0) || ("0"..."9").contains($0) })
        else { return nil }
        return trimmed
    }

    private static func cleanPrice(_ raw: String?) -> String? {
        guard let trimmed = raw?.trimmingCharacters(in: .whitespacesAndNewlines), !trimmed.isEmpty else { return nil }
        let parts = trimmed.split(separator: ".", omittingEmptySubsequences: false)
        guard (1...2).contains(parts.count) else { return nil }
        let whole = String(parts[0])
        guard !whole.isEmpty, whole.count <= 13, whole.allSatisfy(\.isASCII), whole.allSatisfy(\.isNumber) else { return nil }
        if whole.count > 1 && whole.first == "0" { return nil }
        if parts.count == 2 {
            let frac = String(parts[1])
            guard (1...2).contains(frac.count), frac.allSatisfy(\.isASCII), frac.allSatisfy(\.isNumber) else { return nil }
        }
        return trimmed
    }
}
