import Foundation
import Testing
#if canImport(CoreGraphics)
import CoreGraphics
#endif
#if canImport(ImageIO)
import ImageIO
#endif
@testable import CJLioUser

private struct MockTrack3SpeechBackend: LioTrack3SpeechBackend {
    let engineTier: LioTrack3SpeechEngineTier
    let stubTranslation: String

    func translateOnDevice(
        spokenText: String,
        from source: LioTranslationLanguage,
        to target: LioTranslationLanguage
    ) async throws -> String {
        stubTranslation
    }
}

private struct StubFaceDetector: LioFaceBoxDetecting {
    let result: Result<[LioNormalizedBox], Error>

    func detectFaceBoxes(in cgImage: CGImage) throws -> [LioNormalizedBox] {
        try result.get()
    }
}

/// Comprehensive Build 114-C Voice Lens 2.0 unit tests (Refs #2969).
/// Zero paid external calls, zero disk writes, strict ADR-0018 §2.4 & ADR-0020 compliance.
struct LioVoiceLens2Tests {
    private static let voiceLensSourcesDir = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent()
        .deletingLastPathComponent()
        .deletingLastPathComponent()
        .appendingPathComponent("Sources/CJLioUser/VoiceLens")

    // MARK: - 1. Fail-Closed Switches & Surface Policy (G01 / G02)

    @Test func featureSwitchesDefaultFailClosedAndEnforceProviderAllowlist() {
        #expect(!LioVoiceLensFeature.isEnabled(infoValue: nil, envValue: nil, launchArguments: []))
        #expect(!LioVoiceLensFeature.isEnabled(infoValue: "0", envValue: nil, launchArguments: []))
        #expect(!LioVoiceLensFeature.isEnabled(infoValue: "NO", envValue: nil, launchArguments: []))
        #expect(!LioVoiceLensFeature.isEnabled(infoValue: "invalid", envValue: nil, launchArguments: []))
        // P2-2: NSNumber integer-to-Bool bridging must NOT turn Int(1)/Int(42) into Bool true!
        #expect(!LioVoiceLensFeature.parseFailClosedSwitch(NSNumber(value: 1)))
        #expect(!LioVoiceLensFeature.parseFailClosedSwitch(NSNumber(value: 42)))
        #expect(!LioVoiceLensFeature.parseFailClosedSwitch(NSNumber(value: 0)))
        #expect(LioVoiceLensFeature.parseFailClosedSwitch(NSNumber(value: true)))
        #expect(!LioVoiceLensFeature.parseFailClosedSwitch(NSNumber(value: false)))
        #expect(LioVoiceLensFeature.isEnabled(infoValue: "YES", envValue: nil, launchArguments: []))
        #expect(LioVoiceLensFeature.isEnabled(infoValue: nil, envValue: "1", launchArguments: []))
        #expect(LioVoiceLensFeature.isEnabled(infoValue: nil, envValue: "on", launchArguments: []))

        #expect(!LioVoiceLensFeature.isVoiceRealtime2Enabled(masterEnabled: false, subFlagValue: "YES"))
        #expect(LioVoiceLensFeature.isVoiceRealtime2Enabled(masterEnabled: true, subFlagValue: nil))
        #expect(!LioVoiceLensFeature.isVoiceRealtime2Enabled(masterEnabled: true, subFlagValue: "0"))
        #expect(!LioVoiceLensFeature.isVisualLiveLensEnabled(masterEnabled: false, subFlagValue: "YES"))

        // Strict ADR-0020 allowlist
        #expect(LioVoiceLensFeature.isProviderAllowed("dashscope_sg"))
        #expect(LioVoiceLensFeature.isProviderAllowed("dashscope_cn"))
        #expect(LioVoiceLensFeature.isProviderAllowed("gemini_live"))
        #expect(LioVoiceLensFeature.isProviderAllowed("ios_on_device"))
        #expect(!LioVoiceLensFeature.isProviderAllowed("unknown_vendor"))

        // G01 & G02: Default (off) preserves legacy gate; enabled keeps FaceToFace + Scan offline & respects 1.8s captive breaker
        #expect(LioUnifiedTranslationPaneGate.availablePanes(faceToFaceEnabled: true, hasRelay: true, onPhoneOnly: true, hasScan: true, voiceLens2Enabled: false) == [.translate])
        #expect(LioUnifiedTranslationPaneGate.availablePanes(faceToFaceEnabled: true, hasRelay: false, onPhoneOnly: true, hasScan: true, voiceLens2Enabled: true) == [.translate, .faceToFace, .scan])
        #expect(LioVoiceLensSurfacePolicy.shouldUseOnDeviceTrack3(connectivityState: .captiveOrDegraded(.timeout1800ms), isSystemOffline: false, onPhoneOnly: false, voiceLens2Enabled: true))
        #expect(!LioVoiceLensSurfacePolicy.shouldUseOnDeviceTrack3(connectivityState: .captiveOrDegraded(.timeout1800ms), isSystemOffline: false, onPhoneOnly: false, voiceLens2Enabled: false))
    }

    // MARK: - 2. Street 3-Track Realtime Voice State Machine, 1.8s Takeover & Track 3

    @Test @MainActor func threeTrackStateMachineHandles1800msCaptiveTakeoverBudgetAndTrack3() async throws {
        let mockBackend = MockTrack3SpeechBackend(
            engineTier: .ios26SpeechAnalyzer,
            stubTranslation: "请不要放花生和香菜。"
        )
        let controller = LioVoiceRealtimeController(
            initialTrack: .track1QwenOmni,
            scene: .restaurant,
            vadMode: .semanticVAD,
            track3Backend: mockBackend
        )
        #expect(controller.provenance.isCompliantGB45438)
        #expect(controller.activeTrack == .track1QwenOmni)

        // 1.8s captive portal breaker automatically switches to $0 Track 3
        let trackAfterCaptive = controller.syncConnectivity(
            state: .captiveOrDegraded(.timeout1800ms),
            takeoverLatencyMs: 1790.0
        )
        #expect(trackAfterCaptive == .track3OnDevice)
        #expect(controller.lastSwitchReason == .captivePortal1800ms)

        // Execute $0 on-device Track 3 translation turn
        let turn = try await controller.runOnDeviceTrack3Turn(
            spokenText: "No peanuts or cilantro please.",
            speakerIsMe: true,
            from: .english,
            to: .chinese
        )
        #expect(turn.track == .track3OnDevice)
        #expect(turn.translatedText == "请不要放花生和香菜。")
        #expect(controller.latestChineseShowCard(language: .english)?.mainZH == "请不要放花生和香菜。")

        // Recovery back to online restores Track 1
        #expect(controller.syncConnectivity(state: .online) == .track1QwenOmni)
        #expect(controller.lastSwitchReason == .cloudRecovered)

        // WS handshake > 1.8s immediately takes over with Track 3
        controller.handleCloudHandshakeTimeout(elapsedMs: 1850.0)
        #expect(controller.activeTrack == .track3OnDevice)
        #expect(controller.lastSwitchReason == .handshakeTimeout1800ms)

        // Server Track 2 failover & 4008 budget fallback
        controller.applyServerTrackSwitch(to: .track2GeminiLive, textOnlyEconomy: true)
        #expect(controller.activeTrack == .track2GeminiLive)
        #expect(controller.isTextOnlyEconomyMode)
        controller.handleServerStatusFallback(httpOrCloseCode: 4008)
        #expect(controller.activeTrack == .track3OnDevice)
        #expect(controller.lastSwitchReason == .budgetOrQuotaFallback)

        // Conditional compilation Track 3 tier degradation matrix (iOS 26 vs iOS 17-25)
        #expect(LioOnDeviceSpeechTrack3.resolvedEngineTier(isIOS26OrLater: true, legacyOnDeviceRecognizerSupported: false) == .ios26SpeechAnalyzer)
        #expect(LioOnDeviceSpeechTrack3.resolvedEngineTier(isIOS26OrLater: false, legacyOnDeviceRecognizerSupported: true) == .legacyOnDeviceSFSpeech)
        #expect(LioOnDeviceSpeechTrack3.resolvedEngineTier(isIOS26OrLater: false, legacyOnDeviceRecognizerSupported: false) == .offlineTextAndPhrasesOnly)
    }

    @Test @MainActor func acousticControllerHandles12sStandbyHighNoiseTapToLockAndBargeIn() {
        let controller = LioVoiceRealtimeController()
        let silenceFrame = Array(repeating: Int16(0), count: 320) // 20ms @ 16kHz

        // 600 frames * 20ms = 12.0s continuous silence -> enters zero-billing standby
        var entered = false
        for _ in 0..<600 {
            let res = controller.ingestAudioFrame(samples: silenceFrame, frameDurationSeconds: 0.02, isPlaybackActive: false)
            #expect(!res.isSpeech)
            if res.enteredSilenceStandby { entered = true }
        }
        #expect(entered)
        #expect(controller.acoustic.inSilenceStandby)

        // Loud steady ambient noise (>75 dB SPL / >= -22 dBFS) for 3.2s -> suggests Tap-to-Lock
        let loudNoiseFrame: [Int16] = (0..<320).map { i in
            Int16(sin(Double(i) * 0.25) * 9_000.0)
        }
        for _ in 0..<160 {
            _ = controller.ingestAudioFrame(samples: loudNoiseFrame, frameDurationSeconds: 0.02, isPlaybackActive: false)
        }
        #expect(controller.acoustic.suggestsTapToLock)

        // Close-range human barge-in during speaker playback triggers barge-in immediately
        let strongSpeechFrame: [Int16] = (0..<320).map { i in
            Int16(sin(Double(i) * 0.2) * 18_000.0)
        }
        let bargeRes = controller.ingestAudioFrame(samples: strongSpeechFrame, frameDurationSeconds: 0.02, isPlaybackActive: true)
        #expect(bargeRes.shouldTriggerBargeIn)
        #expect(controller.bargeInCount == 1)
    }

    // MARK: - 3. 30fps Visual Live Lens Pipeline, Thermal, EMA, 4-Factor Gate & $0 Router

    @Test func liveLensThermalEMAStabilityGateAndZeroCostRouter() {
        // Thermal throttling schedule
        #expect(LioLiveLensThermalSchedule.schedule(for: .nominal).trackingFPS == 30)
        #expect(LioLiveLensThermalSchedule.schedule(for: .nominal).detectionFPS == 5)
        #expect(LioLiveLensThermalSchedule.schedule(for: .fair).detectionFPS == 3)
        #expect(!LioLiveLensThermalSchedule.schedule(for: .serious).allowsAutoStabilityUpload)
        #expect(!LioLiveLensThermalSchedule.schedule(for: .critical).liveVisionActive)

        // EMA deadband lock (<1.5%) vs smooth update (>=1.5%)
        var ema = LioLiveLensEMAStabilizer()
        let base = LioNormalizedBox(x: 0.20, y: 0.20, width: 0.40, height: 0.20)
        #expect(ema.stabilize(id: "sign1", observed: base) == base)
        let tinyJitter = LioNormalizedBox(x: 0.205, y: 0.204, width: 0.40, height: 0.20)
        #expect(ema.stabilize(id: "sign1", observed: tinyJitter) == base)
        let realMove = LioNormalizedBox(x: 0.35, y: 0.20, width: 0.40, height: 0.20)
        let moved = ema.stabilize(id: "sign1", observed: realMove)
        #expect(moved.x > base.x && moved.x < realMove.x)

        // LRU translation cache bounded capacity
        var lru = LioLiveLensTranslationLRU(capacity: 2)
        lru.put("出口", translation: "Exit")
        lru.put("地铁", translation: "Metro")
        _ = lru.get("出口")
        lru.put("换乘", translation: "Transfer")
        #expect(lru.count == 2)
        #expect(lru.get("出口") == "Exit")
        #expect(lru.get("地铁") == nil)

        // 4-factor stability gate + dHash dedup + OCR-first routing
        var gate = LioLiveLensStabilityGate()
        let hashA: UInt64 = 0xF0F0_AA55_1234_5678
        let hashNearA: UInt64 = hashA ^ 0b111 // Hamming distance 3 < 8 -> dedup hit!
        let hashB: UInt64 = ~hashA             // Hamming distance 64 >= 8 -> new upload!

        // Blurry rejected
        #expect(gate.evaluate(.init(timestamp: 1.0, gyroRadPerSec: 0.02, roiBox: base, laplacianVariance: 80, dHash64: hashA, averageOCRConfidence: 0.90)) == .skipBlurry)
        // High gyro rejected
        #expect(gate.evaluate(.init(timestamp: 1.1, gyroRadPerSec: 0.25, roiBox: base, laplacianVariance: 200, dHash64: hashA, averageOCRConfidence: 0.90)) == .skipNotStable)
        // 3 consecutive steady frames reaching >= 600ms -> OCR-first text-only fast path (>= 0.82)
        #expect(gate.evaluate(.init(timestamp: 2.0, gyroRadPerSec: 0.05, roiBox: base, laplacianVariance: 200, dHash64: hashA, averageOCRConfidence: 0.90)) == .skipNotStable)
        #expect(gate.evaluate(.init(timestamp: 2.3, gyroRadPerSec: 0.05, roiBox: base, laplacianVariance: 200, dHash64: hashA, averageOCRConfidence: 0.90)) == .skipNotStable)
        #expect(gate.evaluate(.init(timestamp: 2.65, gyroRadPerSec: 0.05, roiBox: base, laplacianVariance: 200, dHash64: hashA, averageOCRConfidence: 0.90)) == .uploadOCRTextOnlyFastPath(dHash: hashA))
        // Near-identical dHash within 30s -> local cache hit ($0 cloud!)
        #expect(gate.evaluate(.init(timestamp: 3.5, gyroRadPerSec: 0.02, roiBox: base, laplacianVariance: 200, dHash64: hashNearA, averageOCRConfidence: 0.90)) == .hitLocalDHashCache(hashA))
        // Different dHash with low OCR confidence (< 0.82) -> cropped ROI image path
        #expect(gate.evaluate(.init(timestamp: 4.5, gyroRadPerSec: 0.02, roiBox: base, laplacianVariance: 200, dHash64: hashB, averageOCRConfidence: 0.65)) == .uploadCroppedROIImagePath(dHash: hashB))

        // Branch A: $0 on-device QR anti-confusion + 3C Power Bank + Metro exit
        #expect(LioLiveLensZeroCostRouter.classifyBarcodeOrQR("https://weixin.qq.com/r/abc") == .wechatMiniOrOrder)
        #expect(LioLiveLensZeroCostRouter.classifyBarcodeOrQR("https://qr.alipay.com/fkx123") == .alipayPayOrOrder)
        #expect(LioLiveLensZeroCostRouter.classifyBarcodeOrQR("https://www.12306.cn/index") == .railway12306)
        #expect(LioLiveLensZeroCostRouter.classifyBarcodeOrQR("https://dpm.org.cn/ticket") == .officialAttractionDirect)
        #expect(LioLiveLensZeroCostRouter.classifyBarcodeOrQR("6901234567892") == .retailEAN13)

        let p3c = LioLiveLensZeroCostRouter.routeOnDevice(
            barcodePayload: "https://qr.alipay.com/pay",
            ocrLines: ["CCC 3C 10000mAh 3.7V 37Wh", "换乘2号线 C口"]
        )
        #expect(p3c.cloudTokenCostUSD == 0.0)
        #expect(p3c.qrKind == .alipayPayOrOrder)
        #expect(p3c.powerBank3C?.verdict == .pass)
        #expect(p3c.metroExitHint != nil)
    }

    // MARK: - 4. On-Device Privacy Gate (Face / License Plate / Passport / CN ID / Bank Card / Zero EXIF / Zero Disk)

    #if canImport(CoreGraphics) && canImport(ImageIO)
    private func makeSolidWhiteCGImage(width: Int = 200, height: Int = 200) throws -> CGImage {
        let cs = CGColorSpaceCreateDeviceRGB()
        let ctx = try #require(CGContext(
            data: nil,
            width: width,
            height: height,
            bitsPerComponent: 8,
            bytesPerRow: 0,
            space: cs,
            bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue
        ))
        ctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
        ctx.fill(CGRect(x: 0, y: 0, width: width, height: height))
        return try #require(ctx.makeImage())
    }

    @Test func privacyGateBlocksFacesPlatesPassportsIDsCardsMasksSmallFacesAndStripsEXIF() throws {
        // Gate 3: License plates (7-char & 8-char NEV, case-insensitive, Chinese-prefixed), ICAO MRZ, CN ID, Luhn PAN, CVV
        #expect(LioLiveLensPrivacyGate.detectSensitiveDocumentOrPlate(in: ["出入口 京A·12345"]) == .licensePlate)
        #expect(LioLiveLensPrivacyGate.detectSensitiveDocumentOrPlate(in: ["车牌京A12345"]) == .licensePlate)
        #expect(LioLiveLensPrivacyGate.detectSensitiveDocumentOrPlate(in: ["京a·12345"]) == .licensePlate)
        #expect(LioLiveLensPrivacyGate.detectSensitiveDocumentOrPlate(in: ["新能源绿牌 粤B·D12345"]) == .licensePlate)
        #expect(LioLiveLensPrivacyGate.detectSensitiveDocumentOrPlate(in: ["新能源粤b·d12345"]) == .licensePlate)
        #expect(LioLiveLensPrivacyGate.detectSensitiveDocumentOrPlate(in: ["沪A12345D"]) == .licensePlate)
        #expect(LioLiveLensPrivacyGate.detectSensitiveDocumentOrPlate(in: ["P<USASMITH<<JOHN<<<<<<<<<<<<<<<<<<<"]) == .passportMRZ)
        #expect(LioLiveLensPrivacyGate.detectSensitiveDocumentOrPlate(in: ["Passport No: E12345678"]) == .passportMRZ)
        #expect(LioLiveLensPrivacyGate.detectSensitiveDocumentOrPlate(in: ["11010519491231002X"]) == .chineseID)
        #expect(LioLiveLensPrivacyGate.detectSensitiveDocumentOrPlate(in: ["4111 1111 1111 1111"]) == .bankCard)
        #expect(LioLiveLensPrivacyGate.detectSensitiveDocumentOrPlate(in: ["CVV: 842"]) == .bankCard)
        // Retail EAN-13 & NMPA codes are NOT false-blocked
        #expect(LioLiveLensPrivacyGate.detectSensitiveDocumentOrPlate(in: ["国药准字H20051234 6901234567892"]) == nil)

        let whiteImage = try makeSolidWhiteCGImage(width: 200, height: 200)
        let fullROI = LioNormalizedBox(x: 0.05, y: 0.05, width: 0.90, height: 0.90)

        // Face > 35% area -> HARD BLOCK
        let bigFace = StubFaceDetector(result: .success([LioNormalizedBox(x: 0.1, y: 0.1, width: 0.7, height: 0.7)]))
        let bigOutcome = LioLiveLensPrivacyGate.processROIFrameInMemory(
            sourceImage: whiteImage, roi: fullROI, ocrLines: ["宫保鸡丁"], faceDetector: bigFace
        )
        #expect(bigOutcome == .blocked(.faceTooLarge))

        // Face detector failure -> FAIL-CLOSED
        let brokenDetector = StubFaceDetector(result: .failure(LioLiveLensPrivacyBlockReason.detectorUnavailable))
        let errOutcome = LioLiveLensPrivacyGate.processROIFrameInMemory(
            sourceImage: whiteImage, roi: fullROI, ocrLines: ["宫保鸡丁"], faceDetector: brokenDetector
        )
        #expect(errOutcome == .blocked(.detectorUnavailable))

        // Small background face (<= 35% area) -> ALLOWED with irreversible solid black mask + ZERO EXIF/GPS + ZERO temp files
        let tmpBefore = Set((try? FileManager.default.contentsOfDirectory(atPath: NSTemporaryDirectory())) ?? [])
        let smallFace = StubFaceDetector(result: .success([LioNormalizedBox(x: 0.4, y: 0.4, width: 0.2, height: 0.2)]))
        let okOutcome = LioLiveLensPrivacyGate.processROIFrameInMemory(
            sourceImage: whiteImage, roi: fullROI, ocrLines: ["宫保鸡丁 ¥48"], profile: .labelOTC, faceDetector: smallFace
        )
        let tmpAfter = Set((try? FileManager.default.contentsOfDirectory(atPath: NSTemporaryDirectory())) ?? [])
        #expect(tmpBefore == tmpAfter, "Privacy gate must NEVER write temporary image files to disk")

        guard case .allowed(let jpegData, let attestation) = okOutcome else {
            Issue.record("Expected allowed outcome with masked small face, got \(okOutcome)")
            return
        }
        #expect(attestation.roiCropApplied)
        #expect(attestation.exifGPSStripped)
        #expect(attestation.faceDetectionRan)
        #expect(attestation.backgroundFacesMaskedSolid)
        #expect(attestation.maskedFaceCount == 1)
        #expect(attestation.userAllergensNeverUploaded)
        #expect(!LioLiveLensPrivacyGate.containsForbiddenJPEGMetadata(jpegData))

        // Verify injected Exif/GPS APP1, repeated 0xFF + COM/APP2, and truncated JPEGs ARE caught fail-closed
        let exifSegment: [UInt8] = [0xFF, 0xE1, 0x00, 0x0E] + Array("Exif\0\0GPS\0\0\0".utf8)
        var dirtyJPEG = Data([0xFF, 0xD8])
        dirtyJPEG.append(contentsOf: exifSegment)
        dirtyJPEG.append(jpegData.dropFirst(2))
        #expect(LioLiveLensPrivacyGate.containsForbiddenJPEGMetadata(dirtyJPEG))

        let comWithFill: [UInt8] = [0xFF, 0xFF, 0xFE, 0x00, 0x06] + Array("test".utf8)
        var comJPEG = Data([0xFF, 0xD8])
        comJPEG.append(contentsOf: comWithFill)
        comJPEG.append(jpegData.dropFirst(2))
        #expect(LioLiveLensPrivacyGate.containsForbiddenJPEGMetadata(comJPEG))
        let strippedCom = LioLiveLensPrivacyGate.stripJPEGMetadataSegments(comJPEG)
        #expect(strippedCom != nil)
        #expect(strippedCom.map { !LioLiveLensPrivacyGate.containsForbiddenJPEGMetadata($0) } == true)

        let app2Seg: [UInt8] = [0xFF, 0xE2, 0x00, 0x06] + Array("ICC!".utf8)
        var app2JPEG = Data([0xFF, 0xD8])
        app2JPEG.append(contentsOf: app2Seg)
        app2JPEG.append(jpegData.dropFirst(2))
        #expect(LioLiveLensPrivacyGate.containsForbiddenJPEGMetadata(app2JPEG))

        // Truncated JPEG (missing EOI or missing SOS) fails closed
        let truncatedNoEOI = Data(jpegData.dropLast(2))
        #expect(LioLiveLensPrivacyGate.containsForbiddenJPEGMetadata(truncatedNoEOI))
        #expect(LioLiveLensPrivacyGate.stripJPEGMetadataSegments(truncatedNoEOI) == nil)
        let missingSOS = Data([0xFF, 0xD8, 0xFF, 0xE0, 0x00, 0x04, 0x00, 0x00, 0xFF, 0xD9])
        #expect(LioLiveLensPrivacyGate.containsForbiddenJPEGMetadata(missingSOS))
        #expect(LioLiveLensPrivacyGate.stripJPEGMetadataSegments(missingSOS) == nil)

        // Verify center pixel of masked small face is irreversibly black (R,G,B < 16 after JPEG compression)
        let src = try #require(CGImageSourceCreateWithData(jpegData as CFData, nil))
        let decoded = try #require(CGImageSourceCreateImageAtIndex(src, 0, nil))
        var rgba = [UInt8](repeating: 255, count: decoded.width * decoded.height * 4)
        let checkCtx = try #require(CGContext(
            data: &rgba,
            width: decoded.width,
            height: decoded.height,
            bitsPerComponent: 8,
            bytesPerRow: decoded.width * 4,
            space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
        ))
        checkCtx.draw(decoded, in: CGRect(x: 0, y: 0, width: decoded.width, height: decoded.height))
        let centerIdx = ((decoded.height / 2) * decoded.width + (decoded.width / 2)) * 4
        #expect(rgba[centerIdx] < 16 && rgba[centerIdx + 1] < 16 && rgba[centerIdx + 2] < 16)
    }
    #endif

    // MARK: - 5. Menu Allergen Local Match, Hidden Charges & Strict ADR-0018 §2.4 OTC Gate

    @Test func menuAllergenLocalMatchingHiddenChargesAndAntiGuarantee() {
        var medicalCard = LocalMedicalCard()
        medicalCard[.foodAllergies] = "Peanut, Sesame"
        let dish = LioMenuDish(
            id: "d1",
            nameZH: "宫保鸡丁",
            nameEN: "Kung Pao Chicken",
            summaryEN: "Stir-fried chicken with peanuts.",
            summaryZH: "鸡丁与花生同炒。",
            ingredientsEN: "Chicken, peanuts, chili",
            ingredientsZH: "鸡肉、花生、辣椒",
            methodEN: "Stir-fried",
            methodZH: "爆炒",
            portionEN: "Shared",
            portionZH: "一盘",
            spice: .medium,
            contains: [.poultry: .likely, .peanut: .likely, .soy: .likely],
            priceText: "¥48"
        )
        let alert = LioLiveLensAllergenMatcher.matchOnDevice(
            dish: dish,
            bbox: LioNormalizedBox(x: 0.1, y: 0.1, width: 0.5, height: 0.1),
            tags: [.peanut],
            localMedicalCard: medicalCard
        )
        #expect(alert != nil)
        #expect(alert?.matchedTags.contains(.peanut) == true)
        #expect(alert?.matchedLocalCardTerms.contains("Peanut") == true)

        #expect(LioLiveLensAllergenMatcher.containsForbiddenAbsenceGuarantee("100% peanut-free and safe"))
        #expect(LioLiveLensAllergenMatcher.containsForbiddenAbsenceGuarantee("保证不含花生"))
        #expect(!LioLiveLensAllergenMatcher.containsForbiddenAbsenceGuarantee("May contain peanut"))

        // All 5 restaurant hidden charges + null-safe price + exact single thank-you ShowCards
        let charges = LioHiddenChargeDetector.detect(in: [
            "茶位费 ¥6/位",
            "消毒餐具 未拆封可退",
            "鸳鸯锅底费 ¥58",
            "包间加收10%服务费",
            "海鲜时价/斤",
        ])
        #expect(charges.count == 5)
        let byKind = Dictionary(uniqueKeysWithValues: charges.map { ($0.kind, $0) })
        #expect(byKind[.teaCoverFee]?.printedPriceText == "¥6/位")
        #expect(byKind[.tablewareTissueFee]?.printedPriceText == nil)
        for kind in LioHiddenChargeKind.allCases {
            #expect(kind.showCardZH.components(separatedBy: "谢谢").count - 1 == 1)
        }
    }

    @Test func otcEvaluatorEnforcesADR0018PharmacistGateAndDoNotSwallowNegationSafety() {
        let now = Date(timeIntervalSince1970: 1_800_000_000)

        // 1. External-use safety negation phrases (including bounded clause variants & `用法用量：...`) MUST NEVER misclassify as oral!
        for boxLines in [
            ["乙类非处方药", "国药准字Z20051234", "外用 严禁口服", "一次2片"],
            ["用法用量：外用涂抹，严禁口服，一次2片"],
            ["外用 严禁儿童口服"],
            ["严禁入眼及口服"],
            ["切勿误服、口服"],
            ["严禁口服，仅限外用"],
            ["甲类非处方药", "禁止口服 切勿吞服"],
            ["OTC", "不可口服", "External use only - Do NOT swallow"],
            ["请勿口服", "不得内服"],
        ] {
            let card = LioVoiceLensOTCEvaluator.evaluate(ocrLines: boxLines, now: now)
            #expect(!card.blockedForMedicalRedline)
            #expect(card.pharmacistVerificationRequired)
            #expect(card.verifiedMedication == nil)
            #expect(card.doNotSwallowWarning, "Expected doNotSwallowWarning for \(boxLines)")
            #expect(!card.classifiedAsOral, "NEVER classify as oral for \(boxLines)")
            #expect(!card.routeMarks.contains(.oralMark))
            #expect(card.routeMarks.contains(.doNotSwallowWarning))
            #expect(card.emergencyNumberCN == "120")
            #expect(card.pharmacistShowCardZH.components(separatedBy: "谢谢").count - 1 == 1)
        }

        // Comma boundary preserves `.externalMark` on `严禁口服，仅限外用`; `非处方药 口服` does NOT false-negate!
        let commaCard = LioVoiceLensOTCEvaluator.evaluate(ocrLines: ["严禁口服，仅限外用"], now: now)
        #expect(commaCard.routeMarks.contains(.externalMark))
        let positiveOralOTC = LioVoiceLensOTCEvaluator.evaluate(ocrLines: ["乙类非处方药 口服"], now: now)
        #expect(!positiveOralOTC.doNotSwallowWarning)
        #expect(positiveOralOTC.classifiedAsOral)

        // 2. Negated external (`不可外用`) suppresses `.externalMark`
        let oralOnly = LioVoiceLensOTCEvaluator.evaluate(ocrLines: ["乙类非处方药", "口服 不可外用"], now: now)
        #expect(oralOnly.classifiedAsOral)
        #expect(!oralOnly.routeMarks.contains(.externalMark))

        // 3. Dosage advice, diagnosis, prescription, cure claims, hospital commission strictly blocked (including inside `用法用量：...`)!
        for forbidden in [
            ["建议剂量：每次口服2片"],
            ["用法用量：建议剂量每次口服2片"],
            ["用法用量：医院返佣 10%"],
            ["Take 2 tablets every 6 hours"],
            ["诊断结果：确诊为肺炎，包治"],
            ["医院返佣 10% 转诊费"],
            ["请帮我开处方，吃几粒"],
        ] {
            let blocked = LioVoiceLensOTCEvaluator.evaluate(ocrLines: forbidden, now: now)
            #expect(blocked.blockedForMedicalRedline, "Must block forbidden claim: \(forbidden)")
            #expect(blocked.verifiedMedication == nil)
        }

        // 4. Pharmacist verification fail-closed gate + local-only drug allergy collision
        var card = LocalMedicalCard()
        card[.drugAllergies] = "Ibuprofen, Penicillin"

        let validVerified = LioPharmacistVerifiedMedication(
            medicationID: "med_a1b2c3d4a1b2c3d4a1b2c3d4a1b2c3d4",
            genericNameEN: "Ibuprofen",
            genericNameZH: "布洛芬",
            otcClass: "otc_red",
            reviewStatus: "verified",
            pharmacistVerifiedBy: "RPh-CN-2026-001",
            verifiedAt: now.addingTimeInterval(-3600),
            disclaimerVersion: "med-bilingual-v1"
        )
        let verifiedResult = LioVoiceLensOTCEvaluator.evaluate(
            ocrLines: ["甲类非处方药", "国药准字H20051234"],
            verifiedMedication: validVerified,
            localMedicalCard: card,
            now: now
        )
        #expect(!verifiedResult.pharmacistVerificationRequired)
        #expect(verifiedResult.verifiedMedication?.genericNameEN == "Ibuprofen")
        #expect(verifiedResult.localDrugAllergyHits.contains("Ibuprofen"))

        // Draft or future-dated pharmacist records fail closed (invisible)
        let draftMed = LioPharmacistVerifiedMedication(
            medicationID: "med_b1b2c3d4a1b2c3d4a1b2c3d4a1b2c3d4",
            genericNameEN: "Loratadine",
            genericNameZH: "氯雷他定",
            otcClass: "otc_green",
            reviewStatus: "draft",
            pharmacistVerifiedBy: "RPh-CN-2026-001",
            verifiedAt: now.addingTimeInterval(-3600),
            disclaimerVersion: "med-bilingual-v1"
        )
        let futureMed = LioPharmacistVerifiedMedication(
            medicationID: "med_c1b2c3d4a1b2c3d4a1b2c3d4a1b2c3d4",
            genericNameEN: "Loratadine",
            genericNameZH: "氯雷他定",
            otcClass: "otc_green",
            reviewStatus: "verified",
            pharmacistVerifiedBy: "RPh-CN-2026-001",
            verifiedAt: now.addingTimeInterval(3600),
            disclaimerVersion: "med-bilingual-v1"
        )
        #expect(LioVoiceLensOTCEvaluator.evaluate(ocrLines: ["乙类非处方药"], verifiedMedication: draftMed, now: now).verifiedMedication == nil)
        #expect(LioVoiceLensOTCEvaluator.evaluate(ocrLines: ["乙类非处方药"], verifiedMedication: futureMed, now: now).verifiedMedication == nil)
    }

    // MARK: - 6. Complete 8-Language Parity & Static Source Hygiene

    @Test func voiceLensCopyCoversAll8LanguagesAndSourcesHaveZeroBinaryFallbackOrDiskState() throws {
        #expect(LioLanguage.allCases.count == 8)
        for lang in LioLanguage.allCases {
            for track in LioVoiceTrack.allCases {
                #expect(!LioVoiceLensCopy.trackBadge(track, lang).trimmingCharacters(in: .whitespaces).isEmpty)
            }
            for scene in LioVoiceScene.allCases {
                #expect(!LioVoiceLensCopy.sceneTitle(scene, lang).trimmingCharacters(in: .whitespaces).isEmpty)
            }
            for vad in LioVoiceVADMode.allCases {
                #expect(!LioVoiceLensCopy.vadModeLabel(vad, lang).trimmingCharacters(in: .whitespaces).isEmpty)
            }
            for kind in LioHiddenChargeKind.allCases {
                #expect(!kind.title(lang).trimmingCharacters(in: .whitespaces).isEmpty)
                #expect(!kind.neutralNote(lang).trimmingCharacters(in: .whitespaces).isEmpty)
            }
            #expect(!LioVoiceLensCopy.highNoiseSuggestion(lang).isEmpty)
            #expect(!LioVoiceLensCopy.silenceStandbyLabel(lang).isEmpty)
            #expect(!LioVoiceLensCopy.allergenAntiGuarantee(lang).isEmpty)
            #expect(!LioVoiceLensCopy.otcNonClinicalDisclaimer(lang).isEmpty)
            #expect(!LioVoiceLensCopy.otcDoNotSwallowWarning(lang).isEmpty)
            #expect(!LioVoiceLensCopy.localDrugAllergyConflictBanner(lang).isEmpty)
            #expect(!LioVoiceLensCopy.otcMedicalRedlineBlockedBanner(lang).isEmpty)
            #expect(!LioVoiceLensCopy.otcPrivacyBlockedBanner(lang).isEmpty)
        }

        // German translations are distinct from English
        #expect(LioVoiceLensCopy.trackBadge(.track1QwenOmni, .german) != LioVoiceLensCopy.trackBadge(.track1QwenOmni, .english))
        #expect(LioVoiceLensCopy.otcDoNotSwallowWarning(.german) != LioVoiceLensCopy.otcDoNotSwallowWarning(.english))
        #expect(LioVoiceLensCopy.otcMedicalRedlineBlockedBanner(.german) != LioVoiceLensCopy.otcMedicalRedlineBlockedBanner(.english))
        #expect(LioVoiceLensCopy.otcPrivacyBlockedBanner(.german) != LioVoiceLensCopy.otcPrivacyBlockedBanner(.english))

        // Static hygiene scan across all VoiceLens/*.swift source files
        let files = try FileManager.default.contentsOfDirectory(
            at: Self.voiceLensSourcesDir,
            includingPropertiesForKeys: nil
        ).filter { $0.pathExtension == "swift" }
        #expect(files.count >= 6)

        for file in files {
            let source = try String(contentsOf: file, encoding: .utf8)
            #expect(!source.contains("language.text("), "Binary .text(en, zh) forbidden in \(file.lastPathComponent)")
            #expect(!source.contains("UserDefaults"), "VoiceLens must not persist state to UserDefaults in \(file.lastPathComponent)")
            // Every .lineLimit(1) must have .minimumScaleFactor( within next 3 lines for German/Russian AX5 safety
            let lines = source.components(separatedBy: .newlines)
            for (idx, line) in lines.enumerated() where line.contains(".lineLimit(1)") {
                let end = min(lines.count, idx + 4)
                let window = lines[idx..<end].joined(separator: "\n")
                #expect(
                    window.contains(".minimumScaleFactor("),
                    "\(file.lastPathComponent):\(idx + 1) has .lineLimit(1) without .minimumScaleFactor"
                )
            }
        }
    }
}
