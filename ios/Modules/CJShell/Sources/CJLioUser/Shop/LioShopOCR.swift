import CoreGraphics
import Foundation
#if canImport(Vision)
import Vision
#endif

/// Request token gate for async on-device Shop OCR completions.
/// Prevents late OCR responses from overwriting `shopDraft.ocrLines` after `onDisappear`,
/// asset/crop changes, consent revocation, or a newer rescan request.
struct LioShopOCRRequestGate: Equatable, Sendable {
    private(set) var activeRequest: UUID?
    private(set) var isScanning: Bool = false

    mutating func begin(id: UUID = UUID()) -> UUID {
        activeRequest = id
        isScanning = true
        return id
    }

    mutating func cancel() {
        activeRequest = nil
        isScanning = false
    }

    mutating func shouldCommit(
        _ request: UUID,
        isCurrent: Bool,
        allowsAIProcessing: Bool,
        assetMatches: Bool,
        cropMatches: Bool
    ) -> Bool {
        guard activeRequest == request else { return false }
        activeRequest = nil
        isScanning = false
        return isCurrent && allowsAIProcessing && assetMatches && cropMatches
    }
}

/// On-device Vision OCR (`zh-Hans` + `en-US`, zero network) for Shop with Lio.
/// Extracted lines are always marked unconfirmed until the traveller taps to apply or edit them.
enum LioShopOCR {
    static let recognitionLanguages = ["zh-Hans", "en-US"]
    static let maxLineCount = 24
    static let maxLineLength = 80

    /// Converts top-left normalized crop coordinates (`LioScanCrop`) to Vision's bottom-left origin.
    static func visionRegionOfInterest(for crop: LioScanCrop?) -> CGRect {
        guard let rect = crop?.rect else {
            return CGRect(x: 0, y: 0, width: 1, height: 1)
        }
        let flippedY = max(0, min(1, 1 - rect.maxY))
        let clampedHeight = max(0, min(1 - flippedY, rect.height))
        let clampedX = max(0, min(1, rect.minX))
        let clampedWidth = max(0, min(1 - clampedX, rect.width))
        guard clampedWidth > 0.01, clampedHeight > 0.01 else {
            return CGRect(x: 0, y: 0, width: 1, height: 1)
        }
        return CGRect(x: clampedX, y: flippedY, width: clampedWidth, height: clampedHeight)
    }

    static func recognizeLines(in imageData: Data, crop: LioScanCrop? = nil) async -> [String] {
        #if canImport(Vision)
        guard !imageData.isEmpty, !Task.isCancelled else { return [] }
        let roi = visionRegionOfInterest(for: crop)
        return await Task.detached(priority: .userInitiated) {
            guard !Task.isCancelled else { return [] }
            let request = VNRecognizeTextRequest()
            request.recognitionLevel = .accurate
            request.recognitionLanguages = recognitionLanguages
            request.usesLanguageCorrection = true
            request.regionOfInterest = roi
            let handler = VNImageRequestHandler(data: imageData, options: [:])
            do {
                try handler.perform([request])
                guard !Task.isCancelled else { return [] }
                let observations = request.results ?? []
                let raw = observations.compactMap { $0.topCandidates(1).first?.string }
                return sanitizeLines(raw)
            } catch {
                return []
            }
        }.value
        #else
        return []
        #endif
    }

    /// Cleans, deduplicates, and bounds recognized lines.
    static func sanitizeLines(_ rawLines: [String]) -> [String] {
        var seen = Set<String>()
        var result: [String] = []
        for raw in rawLines {
            let clean = LioShopKeywords.sanitizeField(raw, maxLength: maxLineLength)
            guard !clean.isEmpty, seen.insert(clean.lowercased()).inserted else { continue }
            result.append(clean)
            if result.count >= maxLineCount { break }
        }
        return result
    }

    /// Pure deterministic line hint classification. Always leaves `isConfirmed == false`.
    static func classifyLines(_ rawLines: [String]) -> [LioShopOCRLine] {
        let cleaned = sanitizeLines(rawLines)
        return cleaned.enumerated().map { index, text in
            LioShopOCRLine(
                id: index,
                text: text,
                suggestedField: inferField(for: text, lineIndex: index),
                isConfirmed: false
            )
        }
    }

    /// Runs existing local barcode detection and on-device OCR in parallel (zero network).
    static func scanLocally(
        in imageData: Data,
        crop: LioScanCrop? = nil,
        detectBarcodes: @escaping @Sendable (Data) async -> [String] = LioScanLocalBarcodeDetector.detect,
        recognizeText: @escaping @Sendable (Data, LioScanCrop?) async -> [String] = LioShopOCR.recognizeLines
    ) async -> (barcodes: [String], lines: [String]) {
        async let barcodes = detectBarcodes(imageData)
        async let lines = recognizeText(imageData, crop)
        return (await barcodes, await lines)
    }

    private static func inferField(for text: String, lineIndex: Int) -> LioShopSpecKey? {
        let lowered = text.lowercased()
        if variantKeywords.contains(where: { lowered.contains($0) }) {
            return .variant
        }
        if capacityPattern(lowered) {
            return .capacity
        }
        if modelCodePattern(text) {
            return .model
        }
        if text.contains("品牌") || (lineIndex == 0 && text.count <= 20) {
            return .brand
        }
        return nil
    }

    private static let variantKeywords = [
        "国行", "港版", "日版", "美版", "欧版", "海外版", "中国版", "大陆版", "免税版", "双卡",
        "china edition", "hk edition", "jp edition", "us edition", "global version",
    ]

    private static func capacityPattern(_ lowered: String) -> Bool {
        lowered.range(
            of: #"(?i)\b\d+(?:\.\d+)?\s*(?:gb|tb|mb|ml|kg|oz|g|l)\b|\d+\s*(?:克|毫升|升|片|盒|支|件|瓶|袋|装)"#,
            options: .regularExpression
        ) != nil
    }

    private static func modelCodePattern(_ text: String) -> Bool {
        let hasLetter = text.unicodeScalars.contains { CharacterSet.letters.contains($0) && $0.isASCII }
        let hasDigit = text.unicodeScalars.contains { CharacterSet.decimalDigits.contains($0) && $0.isASCII }
        guard hasLetter && hasDigit else { return false }
        return text.range(
            of: #"\b[A-Za-z0-9][A-Za-z0-9\-/]{3,20}\b"#,
            options: .regularExpression
        ) != nil
    }
}
