import Foundation
#if canImport(CoreGraphics)
import CoreGraphics
#endif
#if canImport(ImageIO)
import ImageIO
#endif
#if canImport(UniformTypeIdentifiers)
import UniformTypeIdentifiers
#endif
#if canImport(Vision)
import Vision
#endif

// MARK: - On-Device Privacy Gate Types

public enum LioLiveLensPrivacyBlockReason: String, Error, Equatable, Hashable, Sendable {
    case faceTooLarge = "face_too_large"
    case licensePlate = "license_plate"
    case passportMRZ = "passport_mrz"
    case chineseID = "chinese_id"
    case bankCard = "bank_card"
    case detectorUnavailable = "detector_unavailable"
    case invalidROI = "invalid_roi"
    case exifPresent = "exif_present"
}

public enum LioLiveLensEncodeProfile: Equatable, Sendable {
    case menu      // 1280px max edge @ Q=0.72
    case labelOTC  // 960px max edge @ Q=0.70

    public var maxEdgePixels: Int {
        switch self {
        case .menu: 1280
        case .labelOTC: 960
        }
    }

    public var jpegQuality: CGFloat {
        switch self {
        case .menu: 0.72
        case .labelOTC: 0.70
        }
    }
}

/// Normalized [0, 1] bounding rectangle in top-left origin coordinate space.
public struct LioNormalizedBox: Equatable, Hashable, Sendable {
    public let x: Double
    public let y: Double
    public let width: Double
    public let height: Double

    public init(x: Double, y: Double, width: Double, height: Double) {
        self.x = x
        self.y = y
        self.width = width
        self.height = height
    }

    public var area: Double {
        max(0, width) * max(0, height)
    }

    public var isValid: Bool {
        width > 0 && height > 0 && x >= 0 && y >= 0 && x + width <= 1.0001 && y + height <= 1.0001
    }

    public func expanded(marginRatio: Double) -> LioNormalizedBox {
        let dx = width * marginRatio
        let dy = height * marginRatio
        let minX = max(0, x - dx)
        let minY = max(0, y - dy)
        let maxX = min(1, x + width + dx)
        let maxY = min(1, y + height + dy)
        return LioNormalizedBox(x: minX, y: minY, width: max(0, maxX - minX), height: max(0, maxY - minY))
    }

    public func iou(with other: LioNormalizedBox) -> Double {
        let ix1 = max(x, other.x)
        let iy1 = max(y, other.y)
        let ix2 = min(x + width, other.x + other.width)
        let iy2 = min(y + height, other.y + other.height)
        let interW = max(0, ix2 - ix1)
        let interH = max(0, iy2 - iy1)
        let inter = interW * interH
        let union = area + other.area - inter
        guard union > 0 else { return 0 }
        return inter / union
    }
}

public struct LioLiveLensPrivacyAttestation: Equatable, Sendable {
    public let roiCropApplied: Bool
    public let exifGPSStripped: Bool
    public let faceDetectionRan: Bool
    public let faceAreaBlockThreshold: Double
    public let backgroundFacesMaskedSolid: Bool
    public let maskedFaceCount: Int
    public let passportMRZCNIDPanPlateBlocked: Bool
    public let userAllergensNeverUploaded: Bool

    public func wireDictionary() -> [String: Any] {
        [
            "roi_crop_applied": roiCropApplied,
            "exif_gps_stripped": exifGPSStripped,
            "face_detection_ran": faceDetectionRan,
            "face_area_block_threshold": faceAreaBlockThreshold,
            "background_faces_masked_solid": backgroundFacesMaskedSolid,
            "passport_mrz_cnid_pan_blocked": passportMRZCNIDPanPlateBlocked,
            "user_allergens_never_uploaded": userAllergensNeverUploaded,
        ]
    }
}

public enum LioLiveLensPrivacyOutcome: Equatable, Sendable {
    case allowed(jpegData: Data, attestation: LioLiveLensPrivacyAttestation)
    case blocked(LioLiveLensPrivacyBlockReason)
}

/// Pluggable face detector so unit tests run deterministically without camera hardware.
public protocol LioFaceBoxDetecting: Sendable {
    func detectFaceBoxes(in cgImage: CGImage) throws -> [LioNormalizedBox]
}

public struct LioVisionFaceBoxDetector: LioFaceBoxDetecting {
    public init() {}

    public func detectFaceBoxes(in cgImage: CGImage) throws -> [LioNormalizedBox] {
        #if canImport(Vision)
        let request = VNDetectFaceRectanglesRequest()
        let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
        try handler.perform([request])
        let observations = request.results ?? []
        return observations.map { obs in
            // Convert Vision bottom-left origin to top-left origin [0, 1]
            let box = obs.boundingBox
            return LioNormalizedBox(
                x: Double(box.origin.x),
                y: Double(1.0 - box.origin.y - box.size.height),
                width: Double(box.size.width),
                height: Double(box.size.height)
            )
        }
        #else
        throw LioLiveLensPrivacyBlockReason.detectorUnavailable
        #endif
    }
}

// MARK: - 4-Step On-Device Privacy Gate (Zero Disk Persistence, Solid Face Mask, Plate/Passport/ID/Card Block, Zero EXIF)

public enum LioLiveLensPrivacyGate {
    public static let roiMarginRatio: Double = 0.06
    public static let faceAreaBlockThreshold: Double = 0.35
    public static let backgroundFaceMaskExpansion: Double = 0.15

    private static let cnIDWeights = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
    private static let cnIDCheckChars = Array("10X98765432")

    private static func compile(_ pattern: String, caseInsensitive: Bool = true) -> NSRegularExpression {
        try! NSRegularExpression(pattern: pattern, options: caseInsensitive ? [.caseInsensitive] : [])
    }

    // Exempt non-PII retail & medical box identifiers before numeric PII checks
    private static let nmpaExemptRegex = compile(#"(?:国药准字[A-Za-z]{1,2}\s*[0-9]{7,8}|国食健注[A-Za-z]\s*[0-9]{8})"#, caseInsensitive: false)
    private static let ean13ExemptRegex = compile(#"(?<![0-9])69[0-9]{11}(?![0-9])"#, caseInsensitive: false)

    // Gate 3a: Chinese License Plates — standard 7-char (blue/yellow/police/consulate) & 8-char NEV green plates
    // Case-insensitive Latin letters and allows adjacent Chinese prefixes (e.g. `车牌京A12345`, `京a·12345`).
    private static let cnLicensePlateRegex = compile(
        #"(?<![A-Za-z0-9])[京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼使领][A-HJ-NP-Z][·•\-\s]?(?:[DF][A-HJ-NP-Z0-9][0-9]{4}|[0-9]{5}[DF]|[A-HJ-NP-Z0-9]{4}[A-HJ-NP-Z0-9挂学警港澳])(?![A-Za-z0-9])"#,
        caseInsensitive: true
    )

    // Gate 3b: ICAO 9303 Passport MRZ & labeled / standalone passport tokens
    private static let icaoMRZRegex = compile(#"(?:P<[A-Z]{3}[A-Z<]{10,}|[A-Z0-9<]{18,}<<[A-Z0-9<]{4,})"#)
    private static let labeledPassportRegex = compile(
        #"(?:\b(?:passport|passeport|pasaporte|reisepass)\b|护照(?:号|号码)?)\s*(?:no\.?|num(?:ber)?|#|号(?:码)?)?\s*[:：#=\-]?\s*(?:[A-Z]{1,2}[\s\-]?[0-9]{6,8}|[0-9]{8,9})(?![A-Za-z0-9])"#
    )
    private static let standalonePassportRegex = compile(#"(?<![A-Za-z0-9])(?:[EGDPKSW][0-9]{8}|[A-Z]{2}[0-9]{7})(?![A-Za-z0-9])"#)

    // Gate 3c: Chinese 18-digit Resident ID (GB 11643 check-digit verified)
    private static let cnIDCandidateRegex = compile(
        #"(?<![0-9])([1-8][0-9]{5}[\s\-]?(?:19|20)[0-9]{2}[\s\-]?(?:0[1-9]|1[0-2])[\s\-]?(?:0[1-9]|[12][0-9]|3[01])[\s\-]?[0-9]{3}[0-9Xx])(?![0-9])"#
    )

    // Gate 3d: Bank Card PAN (13-19 digits Luhn or UnionPay 62 BIN) & CVV/CVC
    private static let cardCandidateRegex = compile(#"(?<![0-9])([0-9](?:[\s\-]?[0-9]){12,18})(?![0-9])"#)
    private static let unionPayBINRegex = compile(#"(?<![0-9])62(?:[\s\-]?[0-9]){14,17}(?![0-9])"#)
    private static let cvvRegex = compile(#"(?:\b(?:cvv2?|cvc2?|security\s*code)\b|安全码)\s*[:：#=\-]?\s*[0-9]{3,4}\b"#)

    /// NFKC-normalizes and strips invisible format/control characters so zero-width tricks cannot bypass Gate 3.
    public static func normalizeForPrivacyScan(_ text: String) -> String {
        let filteredScalars = text.unicodeScalars.filter { scalar in
            if scalar == "\n" || scalar == "\r" || scalar == "\t" { return true }
            let cat = scalar.properties.generalCategory
            return cat != .format && cat != .control
        }
        return String(String.UnicodeScalarView(filteredScalars)).precomposedStringWithCompatibilityMapping
    }

    public static func isValidChineseID(_ raw: String) -> Bool {
        let digits = raw.uppercased().filter { $0.isNumber || $0 == "X" }
        guard digits.count == 18 else { return false }
        let chars = Array(digits)
        var sum = 0
        for i in 0..<17 {
            guard let v = chars[i].wholeNumberValue else { return false }
            sum += v * cnIDWeights[i]
        }
        return cnIDCheckChars[sum % 11] == chars[17]
    }

    public static func isLuhnValid(_ raw: String) -> Bool {
        let digits = raw.filter(\.isNumber)
        guard (13...19).contains(digits.count), Set(digits).count > 1 else { return false }
        var total = 0
        for (idx, ch) in digits.reversed().enumerated() {
            guard var num = ch.wholeNumberValue else { return false }
            if idx % 2 == 1 {
                num *= 2
                if num > 9 { num -= 9 }
            }
            total += num
        }
        return total % 10 == 0
    }

    /// Gate 3: Pure deterministic check blocking license plates, passports/MRZ, CN IDs, and bank cards/CVV.
    public static func detectSensitiveDocumentOrPlate(in ocrLines: [String]) -> LioLiveLensPrivacyBlockReason? {
        let joined = ocrLines.map(normalizeForPrivacyScan).joined(separator: "\n")
        guard !joined.isEmpty else { return nil }
        let fullRange = NSRange(joined.startIndex..<joined.endIndex, in: joined)

        if cnLicensePlateRegex.firstMatch(in: joined, options: [], range: fullRange) != nil {
            return .licensePlate
        }
        if icaoMRZRegex.firstMatch(in: joined, options: [], range: fullRange) != nil {
            return .passportMRZ
        }

        // Scrub exempt NMPA drug approval codes & EAN-13 retail barcodes before numeric document matching
        var scrubbed = nmpaExemptRegex.stringByReplacingMatches(in: joined, options: [], range: fullRange, withTemplate: " ")
        let sRange1 = NSRange(scrubbed.startIndex..<scrubbed.endIndex, in: scrubbed)
        scrubbed = ean13ExemptRegex.stringByReplacingMatches(in: scrubbed, options: [], range: sRange1, withTemplate: " ")
        let sRange = NSRange(scrubbed.startIndex..<scrubbed.endIndex, in: scrubbed)

        if labeledPassportRegex.firstMatch(in: scrubbed, options: [], range: sRange) != nil
            || standalonePassportRegex.firstMatch(in: scrubbed, options: [], range: sRange) != nil {
            return .passportMRZ
        }

        for match in cnIDCandidateRegex.matches(in: scrubbed, options: [], range: sRange) {
            if let r = Range(match.range(at: 1), in: scrubbed), isValidChineseID(String(scrubbed[r])) {
                return .chineseID
            }
        }

        if cvvRegex.firstMatch(in: scrubbed, options: [], range: sRange) != nil
            || unionPayBINRegex.firstMatch(in: scrubbed, options: [], range: sRange) != nil {
            return .bankCard
        }

        for match in cardCandidateRegex.matches(in: scrubbed, options: [], range: sRange) {
            if let r = Range(match.range(at: 1), in: scrubbed), isLuhnValid(String(scrubbed[r])) {
                return .bankCard
            }
        }
        return nil
    }

    /// Fail-closed JPEG marker verifier: rejects APP1..APP15, COM (0xFE), or truncated inputs missing SOS/EOI.
    /// Properly skips repeated 0xFF fill bytes and standalone TEM (0x01) / RSTn (0xD0..0xD7) markers.
    public static func containsForbiddenJPEGMetadata(_ data: Data) -> Bool {
        let bytes = [UInt8](data)
        let n = bytes.count
        guard n >= 4, bytes[0] == 0xFF, bytes[1] == 0xD8 else {
            return true
        }
        var pos = 2
        var sawSOS = false
        while pos < n {
            guard bytes[pos] == 0xFF else { return true }
            while pos < n && bytes[pos] == 0xFF {
                pos += 1
            }
            guard pos < n else { return true }
            let marker = bytes[pos]
            pos += 1
            if marker == 0xD9 {
                return !sawSOS
            }
            if marker == 0xDA { // SOS: validate header & verify entropy scan terminates with EOI (0xFF 0xD9)
                guard pos + 2 <= n else { return true }
                let sosLen = (Int(bytes[pos]) << 8) | Int(bytes[pos + 1])
                guard sosLen >= 2, pos + sosLen <= n else { return true }
                sawSOS = true
                var scanPos = pos + sosLen
                while scanPos < n - 1 {
                    if bytes[scanPos] == 0xFF {
                        let nxt = bytes[scanPos + 1]
                        if nxt == 0x00 || (0xD0...0xD7).contains(nxt) {
                            scanPos += 2
                            continue
                        }
                        if nxt == 0xD9 {
                            return false
                        }
                        if nxt == 0xFF {
                            scanPos += 1
                            continue
                        }
                        return true
                    }
                    scanPos += 1
                }
                return true // Truncated: missing EOI
            }
            if marker == 0x00 || marker == 0x01 || (0xD0...0xD7).contains(marker) {
                continue
            }
            guard pos + 2 <= n else { return true }
            let segLen = (Int(bytes[pos]) << 8) | Int(bytes[pos + 1])
            guard segLen >= 2, pos + segLen <= n else { return true }
            if (0xE1...0xEF).contains(marker) || marker == 0xFE {
                return true
            }
            pos += segLen
        }
        return true
    }

    /// Strips ALL APP1..APP15 (Exif, GPS, XMP, TIFF, MakerApple, MPO) and COM metadata segments
    /// directly at the JPEG marker level. Returns `nil` on truncated or malformed JPEGs missing SOS/EOI.
    public static func stripJPEGMetadataSegments(_ data: Data) -> Data? {
        let bytes = [UInt8](data)
        let n = bytes.count
        guard n >= 4, bytes[0] == 0xFF, bytes[1] == 0xD8 else {
            return nil
        }
        var out = Data([0xFF, 0xD8])
        var pos = 2
        while pos < n {
            guard bytes[pos] == 0xFF else { return nil }
            while pos < n && bytes[pos] == 0xFF {
                pos += 1
            }
            guard pos < n else { return nil }
            let marker = bytes[pos]
            pos += 1
            if marker == 0xD9 {
                // EOI without ever seeing SOS -> malformed empty JPEG
                return nil
            }
            if marker == 0xDA { // SOS: verify header + trailing EOI (0xFF 0xD9) before accepting
                guard pos + 2 <= n else { return nil }
                let sosLen = (Int(bytes[pos]) << 8) | Int(bytes[pos + 1])
                guard sosLen >= 2, pos + sosLen <= n else { return nil }
                var scanPos = pos + sosLen
                var eoiEnd: Int? = nil
                while scanPos < n - 1 {
                    if bytes[scanPos] == 0xFF {
                        let nxt = bytes[scanPos + 1]
                        if nxt == 0x00 || (0xD0...0xD7).contains(nxt) {
                            scanPos += 2
                            continue
                        }
                        if nxt == 0xD9 {
                            eoiEnd = scanPos + 2
                            break
                        }
                        if nxt == 0xFF {
                            scanPos += 1
                            continue
                        }
                        return nil
                    }
                    scanPos += 1
                }
                guard let validEnd = eoiEnd else { return nil }
                out.append(contentsOf: [0xFF, 0xDA])
                out.append(contentsOf: bytes[pos..<validEnd])
                return out
            }
            if marker == 0x00 || marker == 0x01 || (0xD0...0xD7).contains(marker) {
                out.append(contentsOf: [0xFF, marker])
                continue
            }
            guard pos + 2 <= n else { return nil }
            let segLen = (Int(bytes[pos]) << 8) | Int(bytes[pos + 1])
            guard segLen >= 2, pos + segLen <= n else { return nil }
            let isForbiddenMetadata = (0xE1...0xEF).contains(marker) || marker == 0xFE
            if !isForbiddenMetadata {
                out.append(contentsOf: [0xFF, marker])
                out.append(contentsOf: bytes[pos..<(pos + segLen)])
            }
            pos += segLen
        }
        return nil
    }

    #if canImport(CoreGraphics) && canImport(ImageIO)
    /// Runs the complete 4-step on-device privacy gate entirely in memory (zero disk writes):
    ///   1) ROI crop (+6% margin clamped to [0, 1])
    ///   2) Face detection: >35% area -> HARD BLOCK; <=35% -> irreversible solid black mask (+15%)
    ///   3) OCR license plate / passport MRZ / CN ID / bank card hard block
    ///   4) Zero-EXIF / zero-GPS JPEG re-encoding verified by `containsForbiddenJPEGMetadata`
    public static func processROIFrameInMemory(
        sourceImage: CGImage,
        roi: LioNormalizedBox,
        ocrLines: [String],
        profile: LioLiveLensEncodeProfile = .menu,
        faceDetector: any LioFaceBoxDetecting = LioVisionFaceBoxDetector()
    ) -> LioLiveLensPrivacyOutcome {
        // Gate 3 first (zero CPU cost if text already shows a plate/passport/ID/card)
        if let textBlock = detectSensitiveDocumentOrPlate(in: ocrLines) {
            return .blocked(textBlock)
        }

        // Gate 1: ROI crop with 6% margin clamped to [0, 1]
        guard roi.isValid else {
            return .blocked(.invalidROI)
        }
        let expandedROI = roi.expanded(marginRatio: roiMarginRatio)
        let imgW = Double(sourceImage.width)
        let imgH = Double(sourceImage.height)
        let cropRect = CGRect(
            x: floor(expandedROI.x * imgW),
            y: floor(expandedROI.y * imgH),
            width: max(1, ceil(expandedROI.width * imgW)),
            height: max(1, ceil(expandedROI.height * imgH))
        ).intersection(CGRect(x: 0, y: 0, width: imgW, height: imgH))

        guard cropRect.width >= 8, cropRect.height >= 8,
              let cropped = sourceImage.cropping(to: cropRect) else {
            return .blocked(.invalidROI)
        }

        // Gate 2: Face detection (fail-closed on detector error!)
        let detectedFaces: [LioNormalizedBox]
        do {
            detectedFaces = try faceDetector.detectFaceBoxes(in: cropped)
        } catch {
            return .blocked(.detectorUnavailable)
        }

        // Hard-block close/ID faces (> 35% of ROI area)
        for face in detectedFaces where face.area > faceAreaBlockThreshold {
            return .blocked(.faceTooLarge)
        }

        // Resize to profile max edge + apply irreversible solid black fill over any background faces (<= 35%)
        let maxEdge = Double(profile.maxEdgePixels)
        let scale = min(1.0, maxEdge / max(Double(cropped.width), Double(cropped.height)))
        let outW = max(1, Int(round(Double(cropped.width) * scale)))
        let outH = max(1, Int(round(Double(cropped.height) * scale)))

        let colorSpace = CGColorSpaceCreateDeviceRGB()
        guard let ctx = CGContext(
            data: nil,
            width: outW,
            height: outH,
            bitsPerComponent: 8,
            bytesPerRow: 0,
            space: colorSpace,
            bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue
        ) else {
            return .blocked(.invalidROI)
        }

        ctx.draw(cropped, in: CGRect(x: 0, y: 0, width: outW, height: outH))

        if !detectedFaces.isEmpty {
            ctx.setFillColor(CGColor(red: 0, green: 0, blue: 0, alpha: 1))
            for face in detectedFaces {
                let padded = face.expanded(marginRatio: backgroundFaceMaskExpansion)
                // CGContext origin is bottom-left; convert top-left normalized coordinates
                let rect = CGRect(
                    x: padded.x * Double(outW),
                    y: (1.0 - padded.y - padded.height) * Double(outH),
                    width: padded.width * Double(outW),
                    height: padded.height * Double(outH)
                )
                ctx.fill(rect)
            }
        }

        guard let sanitizedImage = ctx.makeImage() else {
            return .blocked(.invalidROI)
        }

        // Gate 4: Re-encode fresh CGContext bitmap (zero source EXIF/GPS/TIFF metadata by construction)
        let mutableData = NSMutableData()
        guard let destination = CGImageDestinationCreateWithData(
            mutableData as CFMutableData,
            UTType.jpeg.identifier as CFString,
            1,
            nil
        ) else {
            return .blocked(.invalidROI)
        }

        let options: [CFString: Any] = [
            kCGImageDestinationLossyCompressionQuality: profile.jpegQuality,
            kCGImageDestinationEmbedThumbnail: false,
        ]
        CGImageDestinationAddImage(destination, sanitizedImage, options as CFDictionary)
        guard CGImageDestinationFinalize(destination) else {
            return .blocked(.invalidROI)
        }

        guard let strippedData = stripJPEGMetadataSegments(mutableData as Data),
              !containsForbiddenJPEGMetadata(strippedData) else {
            return .blocked(.exifPresent)
        }

        return .allowed(
            jpegData: strippedData,
            attestation: LioLiveLensPrivacyAttestation(
                roiCropApplied: true,
                exifGPSStripped: true,
                faceDetectionRan: true,
                faceAreaBlockThreshold: faceAreaBlockThreshold,
                backgroundFacesMaskedSolid: true,
                maskedFaceCount: detectedFaces.count,
                passportMRZCNIDPanPlateBlocked: true,
                userAllergensNeverUploaded: true
            )
        )
    }
    #endif
}
