import AVFoundation
import Foundation
import Testing
@testable import CJLioUser

struct LioWalletKitTests {
    // MARK: - 1. 4-Card Offline Survival Kit & 8-Language Parity

    @MainActor @Test func buildsFourZeroPIISurvivalCardsAcrossAllEightLanguages() throws {
        for language in LioLanguage.allCases {
            let input = LioWalletSurvivalKitInput(
                hubCode: "PVG",
                terminal: "T2",
                transit240hEligible: true,
                hotelNameZH: "北京王府井希尔顿酒店",
                hotelAddressZH: "北京市东城区王府井东街8号",
                hotelCityLabel: "北京",
                allergens: [.peanut, .shellfish],
                dietaryRules: [.halal],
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

            // Dietary card MUST contain mandatory kitchen cross-contamination disclaimer & 120 emergency.
            let dietary = try #require(cards.first(where: { $0.kind == .dietaryAllergy }))
            let disclaimer = try #require(dietary.disclaimerText)
            #expect(disclaimer.contains("120"))
            #expect(dietary.brightFaceZH.contains("花生、虾蟹贝类"))
            #expect(dietary.brightFaceZH.contains("清真"))

            // Emergency card MUST expose 110/120/12367 and verified DE embassy switchboard.
            let sos = try #require(cards.first(where: { $0.kind == .emergencySOS }))
            let numbers = Set(sos.officialHotlines.map(\.number))
            #expect(numbers.contains("110"))
            #expect(numbers.contains("120"))
            #expect(numbers.contains("12367"))
            #expect(numbers.contains("+861085329000"))

            // Unsigned pass data cleanly returns false for Wallet addition -> degrades to BrightFace offline.
            #expect(!LioWalletSurvivalKitBuilder.canAddToAppleWallet(passData: nil))
            #expect(!LioWalletSurvivalKitBuilder.canAddToAppleWallet(passData: Data()))
        }
    }

    // MARK: - 2. Strict Zero-PII & Single-Greeting/Single-Thank-You Enforcement

    @Test func rejectsRoomNumbersGuestNamesBookingRefsPassportsPhonesAndSteeringCopy() throws {
        let forbiddenHotelInputs: [(String, String, [String])] = [
            ("北京王府井希尔顿酒店", "北京市东城区王府井东街8号 1208室", []),
            ("北京王府井希尔顿酒店 Room 808", "北京市东城区王府井东街8号", []),
            ("北京王府井希尔顿酒店", "房号：1208 北京市东城区王府井东街8号", []),
            ("北京王府井希尔顿酒店", "入住人：张三 北京市东城区王府井东街8号", []),
            ("北京王府井希尔顿酒店", "Booking Ref: BK998877 北京市东城区王府井东街8号", []),
            ("北京王府井希尔顿酒店", "Passport E12345678", []),
            ("北京王府井希尔顿酒店", "+86 138-0013-8000", []),
            ("北京王府井希尔顿酒店", "alice@example.com", []),
            ("王明酒店", "北京市东城区王府井东街8号", ["王明"]),
        ]

        for (name, addr, names) in forbiddenHotelInputs {
            let input = LioWalletSurvivalKitInput(
                hotelNameZH: name,
                hotelAddressZH: addr,
                forbiddenTravelerNames: names
            )
            #expect(throws: LioWalletSurvivalPIIViolation.self) {
                _ = try LioWalletSurvivalKitBuilder.buildKit(from: input)
            }
        }

        // Apple 3.1.1 external web purchase steering copy is strictly blocked.
        #expect(
            LioWalletSurvivalPIIGuard.firstViolation(in: "Buy on web at go2china.space/checkout")
                == .externalSteeringCopy
        )

        // Guangzhou CAN closed T1 is rejected; active T2 and T3 succeed.
        let closedCAN = LioWalletSurvivalKitInput(
            hubCode: "CAN",
            terminal: "T1",
            hotelNameZH: "广州白天鹅宾馆",
            hotelAddressZH: "广东省广州市荔湾区沙面南街1号"
        )
        #expect(throws: LioWalletSurvivalPIIViolation.invalidConfiguration) {
            _ = try LioWalletSurvivalKitBuilder.buildKit(from: closedCAN)
        }

        // BrightFace single greeting / single thank-you & Pure-Chinese script check.
        #expect(throws: LioWalletSurvivalPIIViolation.invalidBrightFaceAck) {
            try LioWalletSurvivalPIIGuard.validateBrightFaceChinese("您好，师傅您好，请送我去酒店，谢谢！")
        }
        #expect(throws: LioWalletSurvivalPIIViolation.invalidBrightFaceAck) {
            try LioWalletSurvivalPIIGuard.validateBrightFaceChinese("师傅您好，请送我去酒店，谢谢，谢谢！")
        }
        #expect(throws: LioWalletSurvivalPIIViolation.nonChineseBrightFace) {
            try LioWalletSurvivalPIIGuard.validateBrightFaceChinese("师傅您好，Hilton Hotel，谢谢！")
        }
    }

    // MARK: - 3. On-Device 15s 9:16 Route Reel Storyboard, Frame Render & MP4 Export

    @Test func routeReelBuildsExact15sTimelineEnforcesZeroPIIAndExportsOnDeviceMP4() async throws {
        let stops: [LioRouteReelStop] = [
            .init(id: "s1", dayNumber: 1, cityLabel: "Beijing", nameLocalized: "Forbidden City", nameZH: "故宫博物院", timeLabel: "09:00"),
            .init(id: "s2", dayNumber: 1, cityLabel: "Beijing", nameLocalized: "Jingshan Park", nameZH: "景山公园", timeLabel: "14:00"),
            .init(id: "s3", dayNumber: 2, cityLabel: "Shanghai", nameLocalized: "The Bund", nameZH: "外滩", timeLabel: "18:30"),
        ]
        let spec = LioRouteReelSpec(
            title: "Classic Beijing & Shanghai",
            daysCount: 4,
            stops: stops,
            language: .english
        )
        let timeline = try LioRouteReelBuilder.buildTimeline(from: spec)
        #expect(abs(timeline.totalDurationSeconds - 15.0) < 0.0001)
        #expect(timeline.canvasWidth == 1080)
        #expect(timeline.canvasHeight == 1920)
        #expect(timeline.framesPerSecond == 30)
        #expect(timeline.totalFrames == 450)
        #expect(timeline.watermark == "go2china.space")
        #expect(timeline.cityCount == 2)
        #expect(timeline.scenes.count == 5) // intro + 3 stops + outro
        let totalSceneSum = timeline.scenes.reduce(0.0) { $0 + $1.durationSeconds }
        #expect(abs(totalSceneSum - 15.0) < 0.0001)

        // PII in route title or stop fails closed.
        let leakySpec = LioRouteReelSpec(
            title: "Beijing Trip Room 1208",
            daysCount: 2,
            stops: stops,
            language: .english
        )
        #expect(throws: LioRouteReelError.self) {
            _ = try LioRouteReelBuilder.buildTimeline(from: leakySpec)
        }

        // Russian CLDR plurals & all 8 languages non-empty copy.
        #expect(LioRouteReelCopy.dayStopsCaption(days: 1, stops: 1, language: .russian) == "1 день · 1 остановка")
        #expect(LioRouteReelCopy.dayStopsCaption(days: 2, stops: 3, language: .russian) == "2 дня · 3 остановки")
        #expect(LioRouteReelCopy.dayStopsCaption(days: 5, stops: 5, language: .russian) == "5 дней · 5 остановок")
        for language in LioLanguage.allCases {
            #expect(!LioRouteReelCopy.title(language).isEmpty)
            #expect(!LioRouteReelCopy.onDeviceBadge(language).isEmpty)
            #expect(!LioRouteReelCopy.exportButton(language).isEmpty)
            #expect(!LioRouteReelCopy.outroTagline(language).isEmpty)
        }

        // CoreGraphics frame renderer produces real 9:16 CGImage across intro / stop / outro.
        for t in [0.0, 4.0, 14.0] {
            let img = try #require(LioRouteReelFrameRenderer.renderFrame(timeline: timeline, at: t, width: 270, height: 480))
            #expect(img.width == 270)
            #expect(img.height == 480)
        }

        // End-to-end on-device AVFoundation MP4 export (scaled test dimensions & 2fps for fast unit execution).
        let tempMP4 = FileManager.default.temporaryDirectory
            .appendingPathComponent("b113b-reel-test-\(UUID().uuidString.lowercased()).mp4")
        defer { try? FileManager.default.removeItem(at: tempMP4) }

        let exported = try await LioRouteReelExporter.exportMP4(
            timeline: timeline,
            to: tempMP4,
            outputWidth: 180,
            outputHeight: 320,
            framesPerSecond: 2
        )
        let mp4Bytes = try Data(contentsOf: exported)
        #expect(mp4Bytes.count > 1024)
        // ISO Base Media File Format (MP4) ftyp box header check.
        let headerASCII = String(decoding: mp4Bytes.prefix(16), as: UTF8.self)
        #expect(headerASCII.contains("ftyp"))

        let asset = AVURLAsset(url: exported)
        let duration = try await asset.load(.duration)
        #expect(abs(duration.seconds - 15.0) < 0.75)
    }
}
