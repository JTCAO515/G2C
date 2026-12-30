import Foundation
import Testing
@testable import CJLioUser

/// Regression tests for App Store v1.0 P0 compliance fixes (Refs #3649, #34).
struct LioAppStoreComplianceP0Tests {
    private static let shellRoot = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent()
        .deletingLastPathComponent()
        .deletingLastPathComponent()
    private static let iosRoot = shellRoot
        .deletingLastPathComponent()
        .deletingLastPathComponent()

    @Test func appStoreReleaseGatesShutOffPreviewChatReviewPlaceholderAndBetaChrome() {
        let appStoreInfo: [String: Any] = [
            "G2CAppStoreRelease": true,
            "G2CStorefrontPolicy": "overseas_excluding_mainland_china",
            // Even if someone mistakenly passes YES flags, App Store release fails closed.
            "G2CCommercePreviewModeEnabled": "YES",
            "G2CChatReviewConsentEnabled": "YES",
            "G2CCommerceESIMEnabled": "YES",
            "G2CCommerceHotelEnabled": "YES",
            "G2CTripPassStoreEnabled": "NO",
        ]
        #expect(LioAppStoreReleaseFeature.isAppStoreRelease(info: appStoreInfo))
        #expect(LioAppStoreReleaseFeature.isOverseasOnlyStorefront(info: appStoreInfo))
        #expect(!LioAppStoreReleaseFeature.showsBetaChrome(info: appStoreInfo))
        #expect(!LioAppStoreReleaseFeature.showsPlaceholderSubscription(info: appStoreInfo))
        #expect(!LioAppStoreReleaseFeature.showsTripPassStore(info: appStoreInfo))
        #expect(!LioAppStoreReleaseFeature.showsESIMToolkitEntry(info: appStoreInfo, hasLivePlans: false))
        #expect(LioAppStoreReleaseFeature.showsESIMToolkitEntry(info: appStoreInfo, hasLivePlans: true))
        #expect(!LioCommercePreviewModeFeature.isEnabled(info: appStoreInfo))
        #expect(!LioChatReviewConsentFeature.enabled(info: appStoreInfo))
        #expect(!LioHotelL2Feature.isEnabled(defaults: UserDefaults(suiteName: "lio.test.appstore.hotel.\(UUID().uuidString)")!, info: appStoreInfo))

        // Beta / TestFlight configuration keeps preview mode and beta chrome intact.
        let betaInfo: [String: Any] = [
            "G2CDemoBeta": true,
            "G2CCommercePreviewModeEnabled": "YES",
            "G2CChatReviewConsentEnabled": "YES",
        ]
        #expect(!LioAppStoreReleaseFeature.isAppStoreRelease(info: betaInfo))
        #expect(LioAppStoreReleaseFeature.showsBetaChrome(info: betaInfo))
        #expect(LioAppStoreReleaseFeature.showsPlaceholderSubscription(info: betaInfo))
        #expect(LioAppStoreReleaseFeature.showsESIMToolkitEntry(info: betaInfo, hasLivePlans: false))
        #expect(LioCommercePreviewModeFeature.isEnabled(info: betaInfo))
        #expect(LioChatReviewConsentFeature.enabled(info: betaInfo))
    }

    @Test func signInUsesOfficialAppleButtonAndRealTermsWebURL() throws {
        let welcome = try String(
            contentsOf: Self.shellRoot.appendingPathComponent("Sources/CJLioUser/LioSignInAWelcome.swift"),
            encoding: .utf8
        )
        #expect(welcome.contains("LioAppleIDButton("), "Apple 4.8 requires official ASAuthorizationAppleIDButton")
        #expect(!welcome.contains(#"Image(systemName: "apple.logo")"#), "Must not draw a custom SF Symbol Apple button")

        for legalFile in ["LioSignInAViews.swift", "LioSignInLegalNote.swift"] {
            let source = try String(
                contentsOf: Self.shellRoot.appendingPathComponent("Sources/CJLioUser/\(legalFile)"),
                encoding: .utf8
            )
            #expect(!source.contains("lio-signin-a://terms"), "\(legalFile) must link directly to go2china.space/terms")
            #expect(!source.contains("lio-signin://terms"), "\(legalFile) must link directly to go2china.space/terms")
            #expect(!source.contains("LioDemoNoticePage("), "\(legalFile) must not open internal demo notice as Terms")
            #expect(source.contains("LioAppStoreReleaseFeature.termsURL"))
        }
        #expect(LioAppStoreReleaseFeature.termsURL.absoluteString == "https://go2china.space/terms")
    }

    @Test func infoPlistDeclaresAllFivePermissionsUnconditionallyWithLocalizedStrings() throws {
        let plist = try String(contentsOf: Self.iosRoot.appendingPathComponent("App/Info.plist"), encoding: .utf8)
        var depth = 0
        var unconditionalLines: [String] = []
        for rawLine in plist.split(separator: "\n", omittingEmptySubsequences: false) {
            let trimmed = rawLine.trimmingCharacters(in: .whitespaces)
            if trimmed.hasPrefix("#if") {
                depth += 1
            } else if trimmed.hasPrefix("#endif") {
                depth = max(0, depth - 1)
            } else if depth == 0 {
                unconditionalLines.append(String(rawLine))
            }
        }
        #expect(depth == 0, "Info.plist #if/#endif blocks must be balanced")
        let unconditionalBody = unconditionalLines.joined(separator: "\n")
        #expect(unconditionalBody.contains("<key>UIBackgroundModes</key><array><string>audio</string></array>"))
        #expect(unconditionalBody.contains("GPS city audio guides"))
        for key in [
            "NSLocationWhenInUseUsageDescription",
            "NSMicrophoneUsageDescription",
            "NSCameraUsageDescription",
            "NSPhotoLibraryUsageDescription",
            "NSPhotoLibraryAddUsageDescription",
            "NSAlarmKitUsageDescription",
        ] {
            #expect(unconditionalBody.contains("<key>\(key)</key>"), "\(key) must be outside every #if block")
        }

        for locale in ["en", "zh-Hans", "fr", "ja", "ru", "es", "ko", "de"] {
            let stringsURL = Self.iosRoot.appendingPathComponent("App/\(locale).lproj/InfoPlist.strings")
            let text = try String(contentsOf: stringsURL, encoding: .utf8)
            for key in [
                "NSLocationWhenInUseUsageDescription",
                "NSMicrophoneUsageDescription",
                "NSCameraUsageDescription",
                "NSPhotoLibraryUsageDescription",
                "NSPhotoLibraryAddUsageDescription",
                "NSAlarmKitUsageDescription",
            ] {
                #expect(text.contains("\"\(key)\""), "\(locale).lproj/InfoPlist.strings missing \(key)")
            }
        }
    }

    @Test func liveActivityWidgetsAndSafariSheetHaveZeroUnscaledLineLimitOneSites() throws {
        let targets = [
            "Sources/CJLioUser/LiveActivity/LioJourneyLiveActivityViews.swift",
            "Sources/CJLioUser/LiveActivity/LioQuickLaunchWidgets.swift",
            "Sources/CJLioUser/Commerce/LioInAppSafariSheet.swift",
        ]
        for rel in targets {
            let lines = try String(contentsOf: Self.shellRoot.appendingPathComponent(rel), encoding: .utf8)
                .components(separatedBy: .newlines)
            for (idx, line) in lines.enumerated() where line.contains(".lineLimit(1)") {
                let end = min(lines.count, idx + 4)
                let window = lines[idx..<end].joined(separator: "\n")
                #expect(
                    window.contains(".minimumScaleFactor("),
                    "\(rel):\(idx + 1) has .lineLimit(1) without .minimumScaleFactor for German/Russian long copy"
                )
            }
        }
    }

    @Test func cupertinoCoordinatesTriggerOutsideMainlandAndOverseasMapUsesWGS84() async throws {
        // Cupertino, CA (Apple Park) is strictly outside mainland China.
        #expect(!LioMainlandCoordinates.isLikelyInMainlandChina(latitude: 37.3346, longitude: -122.0090))
        // Hong Kong (Central, Kowloon, HKIA) & Macao (Peninsula, Taipa) & Tokyo & Taipei are outside mainland China.
        for overseas in [
            (22.2819, 114.1589), // HK Central
            (22.2988, 114.1722), // HK Kowloon
            (22.3080, 113.9185), // HK International Airport
            (22.3193, 114.1694), // HK Mong Kok
            (22.5010, 114.1280), // HK Sheung Shui
            (22.1976, 113.5408), // Macao Peninsula
            (22.1566, 113.5588), // Macao Taipa
            (22.1460, 113.5630), // Macao Cotai
            (25.0330, 121.5654), // Taipei
            (35.6812, 139.7671), // Tokyo
        ] {
            #expect(!LioMainlandCoordinates.isLikelyInMainlandChina(latitude: overseas.0, longitude: overseas.1),
                    "expected overseas/SAR coordinate \(overseas) to be outside mainland China")
        }

        // P0-1: Shenzhen (Futian/Luohu/Nanshan/Shekou) & Zhuhai (Gongbei/Hengqin/Xiangzhou) MUST stay inside mainland China!
        for mainland in [
            (39.9142, 116.4109), // Beijing
            (31.2397, 121.4906), // Shanghai
            (22.5431, 114.0579), // Shenzhen Futian
            (22.5329, 114.1176), // Shenzhen Luohu Port
            (22.5405, 113.9430), // Shenzhen Nanshan
            (22.4770, 113.9130), // Shenzhen Shekou
            (22.2710, 113.5767), // Zhuhai Xiangzhou
            (22.2160, 113.5540), // Zhuhai Gongbei Port
            (22.1420, 113.5410), // Zhuhai Hengqin
            (24.4475, 118.0670), // Xiamen Gulangyu
            (18.2020, 109.6350), // Sanya Yalong Bay
        ] {
            #expect(LioMainlandCoordinates.isLikelyInMainlandChina(latitude: mainland.0, longitude: mainland.1),
                    "expected mainland city coordinate \(mainland) to be inside mainland China")
        }

        // Overseas Apple Maps uses WGS-84; mainland China Apple Maps uses GCJ-02.
        #expect(LioMainlandCoordinates.shouldDisplayWGS84(timeZoneIdentifier: "America/Los_Angeles"))
        #expect(LioMainlandCoordinates.shouldDisplayWGS84(timeZoneIdentifier: "Europe/Paris"))
        #expect(!LioMainlandCoordinates.shouldDisplayWGS84(timeZoneIdentifier: "Asia/Shanghai"))
        // P1-2: A US-timezone traveller physically in Beijing or Shenzhen uses GCJ-02 (no reverse 500m offset).
        #expect(!LioMainlandCoordinates.shouldDisplayWGS84(
            timeZoneIdentifier: "America/Los_Angeles",
            userCoordinate: (latitude: 39.9142, longitude: 116.4109),
            userCoordinateIsGCJ02: true
        ))
        #expect(!LioMainlandCoordinates.shouldDisplayWGS84(
            timeZoneIdentifier: "America/Los_Angeles",
            userCoordinate: (latitude: 22.5431, longitude: 114.0579),
            userCoordinateIsGCJ02: false
        ))
        // P1-2: LioTripMapSnapshotKey separates WGS-84 vs GCJ-02 cache entries.
        let sampleScene = LioTripMapScene(LioTripMapInput(days: [
            LioTripMapInput.Day(
                number: 1,
                colorSlot: 0,
                points: [.init(id: "p1", name: "Wangfujing", latitude: 39.9142, longitude: 116.4109, number: 1)],
                segments: []
            ),
        ]), language: .english)
        let wgsKey = LioTripMapSnapshotKey(scene: sampleScene, size: CGSize(width: 320, height: 180), scale: 2, isDark: false, useWGS84: true)
        let gcjKey = LioTripMapSnapshotKey(scene: sampleScene, size: CGSize(width: 320, height: 180), scale: 2, isDark: false, useWGS84: false)
        #expect(wgsKey != gcjKey)
        #expect(wgsKey.cacheString != gcjKey.cacheString)
        #expect(wgsKey.cacheString.contains("|wgs84|"))
        #expect(gcjKey.cacheString.contains("|gcj02|"))

        // P1-3: DevelopmentTripHost preserves run read transport for BOTH api-beta and production api.go2china.space.
        let hostSource = try String(contentsOf: Self.iosRoot.appendingPathComponent("App/DevelopmentTripHost.swift"), encoding: .utf8)
        #expect(hostSource.contains(#"configuration.endpoint.host == "api.go2china.space""#))

        // GCJ-02 -> WGS-84 shifts Beijing coordinates by ~300–700 m to align with overseas Apple Maps tiles
        // and round-trips cleanly back to GCJ-02.
        let beijingGCJ = (latitude: 39.9142, longitude: 116.4109)
        let overseasWGS = LioMainlandCoordinates.displayCoordinate(
            latitude: beijingGCJ.latitude,
            longitude: beijingGCJ.longitude,
            isGCJ02: true,
            useWGS84: true
        )
        let mainlandDisplay = LioMainlandCoordinates.displayCoordinate(
            latitude: beijingGCJ.latitude,
            longitude: beijingGCJ.longitude,
            isGCJ02: true,
            useWGS84: false
        )
        #expect(mainlandDisplay.latitude == beijingGCJ.latitude)
        #expect(mainlandDisplay.longitude == beijingGCJ.longitude)
        #expect(abs(overseasWGS.longitude - beijingGCJ.longitude) > 0.004)
        #expect(abs(overseasWGS.latitude - beijingGCJ.latitude) > 0.0005)
        let roundTrip = LioMainlandCoordinates.wgs84ToGcj02(latitude: overseasWGS.latitude, longitude: overseasWGS.longitude)
        #expect(abs(roundTrip.latitude - beijingGCJ.latitude) < 1e-5)
        #expect(abs(roundTrip.longitude - beijingGCJ.longitude) < 1e-5)

        // Nearby wire decodes backend `outside_mainland` cleanly into `.outsideMainland`.
        let searchPayload = Data(#"{"version":"NEARBY.1","source":"Gaode","status":"outside_mainland","error":"outside_mainland","items":[]}"#.utf8)
        #expect(throws: LioNearbyFailure.outsideMainland) {
            try LioNearbyWire.readPlaces(searchPayload)
        }
        let reversePayload = Data(#"{"version":"NEARBY.1","source":"Gaode","status":"outside_mainland","error":"outside_mainland","address_zh":null}"#.utf8)
        #expect(throws: LioNearbyFailure.outsideMainland) {
            try LioNearbyWire.readAddress(reversePayload)
        }

        // Where Am I short-circuits outside mainland without calling reverse relay.
        var reverseCalled = false
        let cupertinoResult = await LioLocalAddressResult.lookup(
            position: { .init(latitude: 37.3346, longitude: -122.0090, referenceSystem: .wgs84) },
            reverse: { _ in reverseCalled = true; return "Should not call" }
        )
        #expect(cupertinoResult == .outsideMainland)
        #expect(!reverseCalled)
        #expect(cupertinoResult.message(.english)?.contains("Beijing or Shanghai") == true)

        // Preview cities cover Beijing & Shanghai with valid mainland GCJ-02 coordinates.
        #expect(LioMainlandPreviewCity.allCases == [.beijing, .shanghai])
        for city in LioMainlandPreviewCity.allCases {
            #expect(LioMainlandCoordinates.isLikelyInMainlandChina(city.pickupPlace.coordinate))
            #expect(LioMainlandCoordinates.isLikelyInMainlandChina(city.sampleDestination.coordinate))
        }
    }
}
