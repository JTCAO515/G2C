import AVFoundation
import Foundation
import Testing
@testable import CJLioUser

struct LioWalletKitTests {
    // MARK: - 1. 4-Card Offline Survival Kit, Partitioned Emergency SOS & 8-Language Parity

    @MainActor @Test func buildsFourZeroPIISurvivalCardsWithPartitionedEmergencyAcrossAllEightLanguages() throws {
        for language in LioLanguage.allCases {
            let input = LioWalletSurvivalKitInput(
                hubCode: "PVG",
                terminal: "T2",
                transit240hEligible: true,
                hotelNameZH: "北京王府井希尔顿酒店",
                hotelAddressZH: "北京市东城区王府井东街8号",
                hotelCityLabel: "北京",
                allergens: [.peanut, .peanut, .shellfish], // Duplicate allergen tests P2-2 dedupe
                dietaryRules: [.halal, .halal],
                severeAllergyMode: true,
                embassyCountryCode: "DE",
                language: language
            )
            let cards = try LioWalletSurvivalKitBuilder.buildKit(from: input)
            #expect(cards.count == 4)
            #expect(cards.map(\.kind) == LioWalletSurvivalCardKind.allCases)

            for card in cards {
                #expect(!card.title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                #expect(!card.subtitle.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                #expect(card.isUnsignedOfflineFallback)
                try LioWalletSurvivalPIIGuard.validateZeroPII(card)
                try LioWalletSurvivalPIIGuard.validateBrightFaceChinese(card.brightFaceZH)
            }

            // Dietary card MUST deduplicate allergens and carry cross-contamination disclaimer + 120.
            let dietary = try #require(cards.first(where: { $0.kind == .dietaryAllergy }))
            let disclaimer = try #require(dietary.disclaimerText)
            #expect(disclaimer.contains("120"))
            #expect(dietary.brightFaceZH.contains("花生、虾蟹贝类"))
            #expect(!dietary.brightFaceZH.contains("花生、花生"))

            // P0-3: Emergency SOS MUST physically partition 110/120/119/122 vs 12367/12308/Embassy + boundary notice.
            let sos = try #require(cards.first(where: { $0.kind == .emergencySOS }))
            #expect(Set(sos.emergencyDispatchHotlines.map(\.number)) == Set(["110", "120", "119", "122"]))
            #expect(Set(sos.immigrationAndConsularHotlines.map(\.number)) == Set(["12367", "12308", "+861085329000"]))
            #expect(!sos.brightFaceZH.contains("12367"))
            #expect(sos.brightFaceZH.contains("110") && sos.brightFaceZH.contains("120"))
            let sosBoundary = try #require(sos.disclaimerText)
            #expect(sosBoundary.contains("12367"))
            if language == .chinese {
                #expect(sos.secondaryFields.first?.value.contains("德意志联邦共和国驻华大使馆") == true)
            }

            #expect(!LioWalletSurvivalKitBuilder.canAddToAppleWallet(passData: nil))
            #expect(!LioWalletSurvivalKitBuilder.canAddToAppleWallet(passData: Data()))
        }
    }

    // MARK: - 2. P0-1 / P0-4 / P1-4 / P2-2 Adversarial PII, Positive BrightFace & View Direct-Init Guard

    @Test func blocksAdversarialPIIBypassesPositiveBrightFaceLeaksAndDirectInitPII() throws {
        // Adversarial passports (unlabeled A+8, German C01X00T47, labeled digits, homoglyphs, CGJ/VS).
        for sample in [
            "A12345678",
            "C01X00T47",
            "Passport: 567891234",
            "Reisepass C01X00T47",
            "Passeport 12AB34567",
            "\u{0415}12345678",
            "E1234\u{034F}\u{FE0F}5678",
        ] {
            #expect(LioWalletSurvivalPIIGuard.firstViolation(in: sample) == .passport, "Expected .passport for \(sample)")
        }

        // Separate .bankCard and .cvv violations (P2-2).
        #expect(LioWalletSurvivalPIIGuard.firstViolation(in: "4532 0151 1283 0366") == .bankCard)
        #expect(LioWalletSurvivalPIIGuard.firstViolation(in: "CVV: 742") == .cvv)
        #expect(LioWalletSurvivalPIIGuard.firstViolation(in: "de89370400440532013000") == .iban)

        // Room numbers including reversed EN & short/alpha Chinese floor+room.
        for room in ["1208 Room", "1208 Suite", "3楼5室", "12楼A08室", "R o o m 1 2 0 8", "房号：808"] {
            #expect(LioWalletSurvivalPIIGuard.firstViolation(in: room) == .roomNumber, "Expected .roomNumber for \(room)")
        }

        // Booking / Order / PNR variants without false-positiving on plain prose.
        for ref in [
            "Booking No. 88990011",
            "Order No. ORD-202612",
            "Confirmation No. CNF8877",
            "Booking # AB1234",
            "PNR - K7M9PQ",
            "PNR K7M9PQ",
            "订单编号：2026123001",
            "预订确认号：998877",
        ] {
            #expect(LioWalletSurvivalPIIGuard.firstViolation(in: ref) == .bookingReference, "Expected .bookingReference for \(ref)")
        }
        #expect(LioWalletSurvivalPIIGuard.firstViolation(in: "Use official booking code on WeChat") == nil)
        #expect(LioWalletSurvivalPIIGuard.firstViolation(in: "上海市静安区延安中路1218号") == nil)

        // Guest names (no-dot, ALL CAPS, Chinese spaced, forbidden list spaced).
        for name in ["Mr John Smith", "MR JOHN SMITH", "入住人：张 三", "Guest: Alice Wang"] {
            #expect(LioWalletSurvivalPIIGuard.firstViolation(in: name) == .guestFullName, "Expected .guestFullName for \(name)")
        }
        #expect(LioWalletSurvivalPIIGuard.firstViolation(in: "请找 王 明", forbiddenNames: ["王明"]) == .guestFullName)

        // Dotted/intl phones & digit-bounded embassy exemption (spliced digits still blocked!).
        #expect(LioWalletSurvivalPIIGuard.firstViolation(in: "138.0013.8000") == .phoneNumber)
        #expect(LioWalletSurvivalPIIGuard.firstViolation(in: "+44.20.7946.0958") == .phoneNumber)
        #expect(LioWalletSurvivalPIIGuard.firstViolation(in: "138+86108531300000138000", allowOfficialEmergencyNumbers: true) == .phoneNumber)
        #expect(LioWalletSurvivalPIIGuard.firstViolation(in: "+861085313000999", allowOfficialEmergencyNumbers: true) == .phoneNumber)

        // Obfuscated Apple 3.1.1 steering copy blocked.
        for steer in [
            "ｇｏ２ｃｈｉｎａ．ｓｐａｃｅ／ｃｈｅｃｋｏｕｔ",
            "buy\u{200B} on web",
            "g\u{043E}2china.space/checkout",
        ] {
            #expect(LioWalletSurvivalPIIGuard.firstViolation(in: steer) == .externalSteeringCopy)
        }

        // P0-4: Positive BrightFace allowlist rejects Arabic, Greek, accented Latin, and double acks.
        for badFace in [
            "师傅您好，مرحبا，谢谢！",
            "师傅您好，Ελλάδα，谢谢！",
            "师傅您好，café München，谢谢！",
            "您好，师傅您好，请送我去酒店，谢谢！",
            "师傅您好，请送我去酒店，谢谢，谢谢！",
        ] {
            #expect(throws: LioWalletSurvivalPIIViolation.self) {
                try LioWalletSurvivalPIIGuard.validateBrightFaceChinese(badFace)
            }
        }

        // P1-4: Direct-init filter drops tampered/PII cards before they can enter LioWalletSurvivalKitView.
        let tamperedCard = LioWalletSurvivalCard(
            id: "tampered",
            kind: .hotelTaxi,
            title: "Hotel",
            subtitle: "Room 1208",
            badge: "BJ",
            brightFaceZH: "师傅您好，请送我去酒店1208室。谢谢！",
            primaryFields: [],
            secondaryFields: [],
            backFields: []
        )
        #expect(LioWalletSurvivalKitView.filterZeroPIICards([tamperedCard]).isEmpty)
    }

    // MARK: - 3. P1-1 On-Device 15s 9:16 Route Reel: Non-Blocking Export, Cancellation, Odd Size & Long Copy

    @Test func routeReelValidatesStopsHandlesOddSizesLongTextAndCancellationSafely() async throws {
        // Empty stop name fails closed.
        let blankStop = LioRouteReelSpec(
            title: "Beijing Highlights",
            daysCount: 2,
            stops: [.init(id: "s1", dayNumber: 1, cityLabel: "Beijing", nameLocalized: "   ")],
            language: .english
        )
        #expect(throws: LioRouteReelError.emptyStopName) {
            _ = try LioRouteReelBuilder.buildTimeline(from: blankStop)
        }

        // Even dimension rounding for H.264.
        #expect(LioRouteReelFrameRenderer.alignedEvenDimension(181, minimum: 90) == 182)
        #expect(LioRouteReelFrameRenderer.alignedEvenDimension(321, minimum: 160) == 322)

        let stops: [LioRouteReelStop] = [
            .init(
                id: "s1",
                dayNumber: 1,
                cityLabel: "Beijing",
                nameLocalized: "Forbidden City Imperial Palace Museum & Meridian Gate South Entrance",
                nameZH: "故宫博物院午门南入口",
                timeLabel: "09:00"
            ),
            .init(id: "s2", dayNumber: 2, cityLabel: "Shanghai", nameLocalized: "The Bund", nameZH: "外滩", timeLabel: "18:30"),
        ]
        let spec = LioRouteReelSpec(
            title: "Classic Beijing & Shanghai Extended Cultural Journey",
            daysCount: 4,
            stops: stops,
            language: .german
        )
        let timeline = try LioRouteReelBuilder.buildTimeline(from: spec)
        #expect(abs(timeline.totalDurationSeconds - 15.0) < 0.0001)
        #expect(timeline.totalFrames == 450)
        #expect(timeline.watermark == "go2china.space")

        // All 8 languages have non-empty copy including export failure, share, and localized Zero-PII badges.
        let enBadge = LioRouteReelCopy.zeroPIIBadge(.english)
        for language in LioLanguage.allCases {
            #expect(!LioRouteReelCopy.exportFailedLabel(language).isEmpty)
            #expect(!LioRouteReelCopy.shareVideoButton(language).isEmpty)
            #expect(!LioRouteReelCopy.stopBadge(day: 1, index: 1, total: 2, language: language).isEmpty)
            let badge = LioRouteReelCopy.zeroPIIBadge(language)
            #expect(!badge.isEmpty)
            if language != .english {
                #expect(badge != enBadge, "Expected localized Zero-PII badge for \(language)")
            }
        }

        // CoreGraphics CTFramesetter wrapped frame renders cleanly for odd requested size.
        let img = try #require(LioRouteReelFrameRenderer.renderFrame(timeline: timeline, at: 3.5, width: 271, height: 481))
        #expect(img.width == 272 && img.height == 482)

        // Real non-blocking AVFoundation MP4 export with odd input dimensions (aligned to even).
        let tempMP4 = FileManager.default.temporaryDirectory
            .appendingPathComponent("b113b-reel-r2-\(UUID().uuidString.lowercased()).mp4")
        defer { try? FileManager.default.removeItem(at: tempMP4) }

        let exported = try await LioRouteReelExporter.exportMP4(
            timeline: timeline,
            to: tempMP4,
            outputWidth: 181,
            outputHeight: 321,
            framesPerSecond: 2
        )
        let mp4Bytes = try Data(contentsOf: exported)
        #expect(mp4Bytes.count > 1024)
        #expect(String(decoding: mp4Bytes.prefix(16), as: UTF8.self).contains("ftyp"))

        let asset = AVURLAsset(url: exported)
        let duration = try await asset.load(.duration)
        #expect(abs(duration.seconds - 15.0) < 0.75)

        // Pre-cancelled Task cleans up cleanly without leaving partial MP4.
        let cancelMP4 = FileManager.default.temporaryDirectory
            .appendingPathComponent("b113b-reel-cancel-\(UUID().uuidString.lowercased()).mp4")
        defer { try? FileManager.default.removeItem(at: cancelMP4) }
        let cancelTask = Task<URL, Error> {
            try await LioRouteReelExporter.exportMP4(timeline: timeline, to: cancelMP4, outputWidth: 180, outputHeight: 320, framesPerSecond: 2)
        }
        cancelTask.cancel()
        do {
            _ = try await cancelTask.value
        } catch {
            // Expected cancellation error; verify no orphaned partial file remains.
            #expect(!FileManager.default.fileExists(atPath: cancelMP4.path))
        }
    }
}
