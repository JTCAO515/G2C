import Foundation
#if os(iOS) && canImport(AVFoundation)
import AVFoundation
#endif

// MARK: - Thermal Throttling & 30fps Live Lens Frame Budget

public struct LioLiveLensThermalSchedule: Equatable, Sendable {
    public let trackingFPS: Int
    public let detectionFPS: Int
    public let allowsAutoStabilityUpload: Bool
    public let liveVisionActive: Bool

    public static func schedule(for state: ProcessInfo.ThermalState) -> LioLiveLensThermalSchedule {
        switch state {
        case .nominal:
            return LioLiveLensThermalSchedule(
                trackingFPS: 30,
                detectionFPS: 5,
                allowsAutoStabilityUpload: true,
                liveVisionActive: true
            )
        case .fair:
            return LioLiveLensThermalSchedule(
                trackingFPS: 30,
                detectionFPS: 3,
                allowsAutoStabilityUpload: true,
                liveVisionActive: true
            )
        case .serious:
            return LioLiveLensThermalSchedule(
                trackingFPS: 15,
                detectionFPS: 2,
                allowsAutoStabilityUpload: false,
                liveVisionActive: true
            )
        case .critical:
            return LioLiveLensThermalSchedule(
                trackingFPS: 0,
                detectionFPS: 0,
                allowsAutoStabilityUpload: false,
                liveVisionActive: false
            )
        @unknown default:
            return LioLiveLensThermalSchedule(
                trackingFPS: 15,
                detectionFPS: 2,
                allowsAutoStabilityUpload: false,
                liveVisionActive: true
            )
        }
    }
}

// MARK: - EMA Anti-Jitter AR Box Stabilizer + 256-Entry Session Translation LRU Cache

public struct LioLiveLensEMAStabilizer: Equatable, Sendable {
    public static let smoothingPreviousWeight: Double = 0.72
    public static let smoothingNewWeight: Double = 0.28
    public static let deadbandViewportRatio: Double = 0.015 // < 1.5% center delta locks box to prevent flicker

    private var smoothedBoxes: [String: LioNormalizedBox] = [:]

    public init() {}

    public mutating func stabilize(id: String, observed: LioNormalizedBox) -> LioNormalizedBox {
        guard let previous = smoothedBoxes[id] else {
            smoothedBoxes[id] = observed
            return observed
        }
        let prevCX = previous.x + previous.width * 0.5
        let prevCY = previous.y + previous.height * 0.5
        let obsCX = observed.x + observed.width * 0.5
        let obsCY = observed.y + observed.height * 0.5
        if abs(obsCX - prevCX) < Self.deadbandViewportRatio && abs(obsCY - prevCY) < Self.deadbandViewportRatio {
            return previous
        }
        let blended = LioNormalizedBox(
            x: Self.smoothingPreviousWeight * previous.x + Self.smoothingNewWeight * observed.x,
            y: Self.smoothingPreviousWeight * previous.y + Self.smoothingNewWeight * observed.y,
            width: Self.smoothingPreviousWeight * previous.width + Self.smoothingNewWeight * observed.width,
            height: Self.smoothingPreviousWeight * previous.height + Self.smoothingNewWeight * observed.height
        )
        smoothedBoxes[id] = blended
        return blended
    }

    public mutating func clear() {
        smoothedBoxes.removeAll()
    }
}

public struct LioLiveLensTranslationLRU: Equatable, Sendable {
    public let capacity: Int
    private var entries: [String: String] = [:]
    private var order: [String] = []

    public init(capacity: Int = 256) {
        self.capacity = max(1, capacity)
    }

    public mutating func get(_ normalizedSource: String) -> String? {
        guard let value = entries[normalizedSource] else { return nil }
        if let idx = order.firstIndex(of: normalizedSource) {
            order.remove(at: idx)
            order.append(normalizedSource)
        }
        return value
    }

    public mutating func put(_ normalizedSource: String, translation: String) {
        if let idx = order.firstIndex(of: normalizedSource) {
            order.remove(at: idx)
        }
        entries[normalizedSource] = translation
        order.append(normalizedSource)
        while order.count > capacity {
            let evicted = order.removeFirst()
            entries.removeValue(forKey: evicted)
        }
    }

    public var count: Int { entries.count }
}

// MARK: - 4-Factor Stability Gate, 64-bit dHash Dedup & OCR-First Routing

public enum LioLiveLensCloudPathDecision: Equatable, Sendable {
    case skipNotStable
    case skipBlurry
    case hitLocalDHashCache(UInt64)
    case uploadOCRTextOnlyFastPath(dHash: UInt64)
    case uploadCroppedROIImagePath(dHash: UInt64)
}

public struct LioLiveLensStabilitySample: Equatable, Sendable {
    public let timestamp: TimeInterval
    public let gyroRadPerSec: Double
    public let roiBox: LioNormalizedBox
    public let laplacianVariance: Double
    public let dHash64: UInt64
    public let averageOCRConfidence: Double

    public init(
        timestamp: TimeInterval,
        gyroRadPerSec: Double,
        roiBox: LioNormalizedBox,
        laplacianVariance: Double,
        dHash64: UInt64,
        averageOCRConfidence: Double
    ) {
        self.timestamp = timestamp
        self.gyroRadPerSec = gyroRadPerSec
        self.roiBox = roiBox
        self.laplacianVariance = laplacianVariance
        self.dHash64 = dHash64
        self.averageOCRConfidence = averageOCRConfidence
    }
}

public struct LioLiveLensStabilityGate: Equatable, Sendable {
    public static let maxGyroRadPerSec: Double = 0.15
    public static let minStableDurationSeconds: TimeInterval = 0.60
    public static let minConsecutiveIoU: Double = 0.88
    public static let minLaplacianVariance: Double = 120.0
    public static let minDHashHammingDistance: Int = 8
    public static let dedupWindowSeconds: TimeInterval = 30.0
    public static let ocrFirstConfidenceThreshold: Double = 0.82

    private struct UploadedHashEntry: Equatable, Sendable {
        let hash: UInt64
        let timestamp: TimeInterval
    }

    private var stableStartTimestamp: TimeInterval?
    private var recentBoxes: [LioNormalizedBox] = []
    private var recentUploadedHashes: [UploadedHashEntry] = []

    public init() {}

    public static func hammingDistance(_ lhs: UInt64, _ rhs: UInt64) -> Int {
        (lhs ^ rhs).nonzeroBitCount
    }

    /// Computes a 64-bit difference hash (dHash) over a 9x8 luma grid (72 bytes, zero color conversion).
    public static func computeDHash64(luma9x8: [UInt8]) -> UInt64 {
        guard luma9x8.count >= 72 else { return 0 }
        var hash: UInt64 = 0
        var bit = 0
        for row in 0..<8 {
            let rowOffset = row * 9
            for col in 0..<8 {
                if luma9x8[rowOffset + col] > luma9x8[rowOffset + col + 1] {
                    hash |= (UInt64(1) << UInt64(bit))
                }
                bit += 1
            }
        }
        return hash
    }

    public mutating func evaluate(
        _ sample: LioLiveLensStabilitySample,
        manualShutterPressed: Bool = false
    ) -> LioLiveLensCloudPathDecision {
        // Prune expired dedup entries (> 30s)
        recentUploadedHashes.removeAll { sample.timestamp - $0.timestamp > Self.dedupWindowSeconds }

        // Gate 3: Sharpness check (never burn cloud tokens on blurry frames)
        if sample.laplacianVariance < Self.minLaplacianVariance {
            stableStartTimestamp = nil
            return .skipBlurry
        }

        if !manualShutterPressed {
            // Gate 1: Gyro angular velocity < 0.15 rad/s sustained >= 600ms
            guard sample.gyroRadPerSec < Self.maxGyroRadPerSec else {
                stableStartTimestamp = nil
                recentBoxes.removeAll()
                return .skipNotStable
            }
            if stableStartTimestamp == nil {
                stableStartTimestamp = sample.timestamp
            }

            // Gate 2: 3 consecutive tracked frames with IoU >= 0.88
            recentBoxes.append(sample.roiBox)
            if recentBoxes.count > 3 {
                recentBoxes.removeFirst()
            }
            guard recentBoxes.count == 3,
                  recentBoxes[0].iou(with: recentBoxes[1]) >= Self.minConsecutiveIoU,
                  recentBoxes[1].iou(with: recentBoxes[2]) >= Self.minConsecutiveIoU,
                  let start = stableStartTimestamp,
                  (sample.timestamp - start) >= Self.minStableDurationSeconds else {
                return .skipNotStable
            }
        }

        // Gate 4: 64-bit dHash perceptual deduplication over 30s window
        if let matched = recentUploadedHashes.first(where: {
            Self.hammingDistance($0.hash, sample.dHash64) < Self.minDHashHammingDistance
        }) {
            return .hitLocalDHashCache(matched.hash)
        }

        recentUploadedHashes.append(UploadedHashEntry(hash: sample.dHash64, timestamp: sample.timestamp))
        if sample.averageOCRConfidence >= Self.ocrFirstConfidenceThreshold {
            return .uploadOCRTextOnlyFastPath(dHash: sample.dHash64)
        }
        return .uploadCroppedROIImagePath(dHash: sample.dHash64)
    }
}

// MARK: - Branch A: $0 Zero-Cost On-Device Router (QR Anti-Confusion, 3C Power Bank, Road Sign / Metro)

public enum LioLiveLensQRKind: String, Equatable, Hashable, Sendable {
    case wechatMiniOrOrder
    case alipayPayOrOrder
    case railway12306
    case sfExpressParcel
    case officialAttractionDirect
    case retailEAN13
    case unknownQR
}

public struct LioLiveLensZeroCostResult: Equatable, Sendable {
    public let qrKind: LioLiveLensQRKind?
    public let powerBank3C: LioPowerBank3CEvaluation?
    public let metroExitHint: String?
    public let cloudTokenCostUSD: Double

    public init(
        qrKind: LioLiveLensQRKind? = nil,
        powerBank3C: LioPowerBank3CEvaluation? = nil,
        metroExitHint: String? = nil
    ) {
        self.qrKind = qrKind
        self.powerBank3C = powerBank3C
        self.metroExitHint = metroExitHint
        self.cloudTokenCostUSD = 0.0
    }
}

public enum LioLiveLensZeroCostRouter {
    private static let ean13Regex = try! NSRegularExpression(pattern: #"^[0-9]{13}$"#, options: [])
    private static let metroSignRegex = try! NSRegularExpression(
        pattern: #"(?:换乘\s*[0-9一二三四五六七八九十]+号线|[A-H][0-9]?\s*口|出口\s*[A-H][0-9]?)"#,
        options: []
    )
    private static let officialAttractionDomains = [
        "dpm.org.cn",         // Palace Museum
        "chnmuseum.cn",       // National Museum of China
        "sxhm.com",           // Shaanxi History Museum
        "bmy.com.cn",         // Terracotta Warriors
        "shanghaimuseum.net", // Shanghai Museum
        "panda.org.cn",       // Chengdu Panda Base
    ]

    public static func classifyBarcodeOrQR(_ payload: String) -> LioLiveLensQRKind {
        let trimmed = payload.trimmingCharacters(in: .whitespacesAndNewlines)
        let lower = trimmed.lowercased()
        let range = NSRange(trimmed.startIndex..<trimmed.endIndex, in: trimmed)
        if ean13Regex.firstMatch(in: trimmed, options: [], range: range) != nil {
            return .retailEAN13
        }
        if lower.contains("weixin.qq.com") || lower.contains("w.url.cn") || lower.contains("wxp://") {
            return .wechatMiniOrOrder
        }
        if lower.contains("qr.alipay.com") || lower.contains("alipay.com") {
            return .alipayPayOrOrder
        }
        if lower.contains("12306.cn") {
            return .railway12306
        }
        if lower.contains("sf-express.com") || lower.hasPrefix("sf") && trimmed.count >= 12 {
            return .sfExpressParcel
        }
        if officialAttractionDomains.contains(where: { lower.contains($0) }) {
            return .officialAttractionDirect
        }
        return .unknownQR
    }

    /// Evaluates 5fps on-device OCR/barcode cues with zero cloud tokens ($0).
    /// Directly reuses `LioPowerBank3CEvaluator` for live CAAC 3C power bank inspection.
    public static func routeOnDevice(
        barcodePayload: String? = nil,
        ocrLines: [String] = []
    ) -> LioLiveLensZeroCostResult {
        let qrKind = barcodePayload.map(classifyBarcodeOrQR)

        let joined = ocrLines.joined(separator: " ")
        let looksLikePowerBank = joined.localizedCaseInsensitiveContains("mAh")
            || joined.localizedCaseInsensitiveContains("Wh")
            || joined.localizedCaseInsensitiveContains("3C")
            || joined.localizedCaseInsensitiveContains("CCC")
            || joined.contains("充电宝")
            || joined.contains("移动电源")
        let powerBankEval = looksLikePowerBank
            ? LioPowerBank3CEvaluator.evaluate(LioPowerBank3CInput(rawOCRLines: ocrLines))
            : nil

        let range = NSRange(joined.startIndex..<joined.endIndex, in: joined)
        var metroHint: String? = nil
        if let match = metroSignRegex.firstMatch(in: joined, options: [], range: range),
           let swiftRange = Range(match.range, in: joined) {
            metroHint = String(joined[swiftRange])
        }

        return LioLiveLensZeroCostResult(
            qrKind: qrKind,
            powerBank3C: powerBankEval,
            metroExitHint: metroHint
        )
    }
}

// MARK: - 30fps Camera Capture Skeleton (720p30, Zero Disk Persistence)

public struct LioLiveLensCameraConfig: Equatable, Sendable {
    public let presetWidth: Int
    public let presetHeight: Int
    public let targetFPS: Int
    public let discardsLateFrames: Bool
    public let writesFramesToDisk: Bool

    public static let default720p30 = LioLiveLensCameraConfig(
        presetWidth: 1280,
        presetHeight: 720,
        targetFPS: 30,
        discardsLateFrames: true,
        writesFramesToDisk: false
    )
}

#if os(iOS) && canImport(AVFoundation)
/// Live 720p30 `AVCaptureSession` skeleton running on a dedicated serial background queue.
/// Strictly in-memory: `CVPixelBuffer` frames are NEVER persisted to disk or photo library.
public final class LioLiveLensCameraSessionSkeleton: NSObject, @unchecked Sendable {
    public let session = AVCaptureSession()
    public let config: LioLiveLensCameraConfig
    private let sessionQueue = DispatchQueue(label: "lio.voice-lens.camera.720p30", qos: .userInitiated)
    private let videoOutput = AVCaptureVideoDataOutput()

    public init(config: LioLiveLensCameraConfig = .default720p30) {
        self.config = config
        super.init()
    }

    private struct UncheckedSampleBufferDelegateBox: @unchecked Sendable {
        weak var value: (any AVCaptureVideoDataOutputSampleBufferDelegate)?
    }

    public func configureAndStart(delegate: (any AVCaptureVideoDataOutputSampleBufferDelegate)?) {
        let delegateBox = UncheckedSampleBufferDelegateBox(value: delegate)
        sessionQueue.async { [weak self] in
            guard let self else { return }
            self.session.beginConfiguration()
            if self.session.canSetSessionPreset(.hd1280x720) {
                self.session.sessionPreset = .hd1280x720
            }
            self.videoOutput.alwaysDiscardsLateVideoFrames = self.config.discardsLateFrames
            self.videoOutput.videoSettings = [
                kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_420YpCbCr8BiPlanarFullRange,
            ]
            if let activeDelegate = delegateBox.value {
                self.videoOutput.setSampleBufferDelegate(activeDelegate, queue: self.sessionQueue)
            }
            if self.session.inputs.isEmpty,
               let device = AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: .back),
               let input = try? AVCaptureDeviceInput(device: device),
               self.session.canAddInput(input) {
                self.session.addInput(input)
            }
            if self.session.outputs.isEmpty, self.session.canAddOutput(self.videoOutput) {
                self.session.addOutput(self.videoOutput)
            }
            self.session.commitConfiguration()
            if !self.session.isRunning {
                self.session.startRunning()
            }
        }
    }

    public func stop() {
        sessionQueue.async { [weak self] in
            guard let self, self.session.isRunning else { return }
            self.session.stopRunning()
        }
    }
}
#endif
