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
        ]
        #expect(LioAppStoreReleaseFeature.isAppStoreRelease(info: appStoreInfo))
        #expect(LioAppStoreReleaseFeature.isOverseasOnlyStorefront(info: appStoreInfo))
        #expect(!LioAppStoreReleaseFeature.showsBetaChrome(info: appStoreInfo))
        #expect(!LioAppStoreReleaseFeature.showsPlaceholderSubscription(info: appStoreInfo))
        #expect(!LioAppStoreReleaseFeature.showsESIMToolkitEntry(info: appStoreInfo, hasLivePlans: false))
        #expect(LioAppStoreReleaseFeature.showsESIMToolkitEntry(info: appStoreInfo, hasLivePlans: true))
        #expect(!LioCommercePreviewModeFeature.isEnabled(info: appStoreInfo))
        #expect(!LioChatReviewConsentFeature.enabled(info: appStoreInfo))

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
        for key in [
            "NSLocationWhenInUseUsageDescription",
            "NSMicrophoneUsageDescription",
            "NSCameraUsageDescription",
            "NSPhotoLibraryUsageDescription",
            "NSPhotoLibraryAddUsageDescription",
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
            ] {
                #expect(text.contains("\"\(key)\""), "\(locale).lproj/InfoPlist.strings missing \(key)")
            }
        }
    }

    @Test func cupertinoCoordinatesTriggerOutsideMainlandAndOverseasMapUsesWGS84() async throws {
        // Cupertino, CA (Apple Park) is strictly outside mainland China.
        #expect(!LioMainlandCoordinates.isLikelyInMainlandChina(latitude: 37.3346, longitude: -122.0090))
        // Hong Kong & Tokyo are also outside mainland China.
        #expect(!LioMainlandCoordinates.isLikelyInMainlandChina(latitude: 22.3193, longitude: 114.1694))
        #expect(!LioMainlandCoordinates.isLikelyInMainlandChina(latitude: 35.6812, longitude: 139.7671))
        // Beijing & Shanghai are inside mainland China.
        #expect(LioMainlandCoordinates.isLikelyInMainlandChina(latitude: 39.9142, longitude: 116.4109))
        #expect(LioMainlandCoordinates.isLikelyInMainlandChina(latitude: 31.2397, longitude: 121.4906))

        // Overseas Apple Maps uses WGS-84; mainland China Apple Maps uses GCJ-02.
        #expect(LioMainlandCoordinates.shouldDisplayWGS84(timeZoneIdentifier: "America/Los_Angeles"))
        #expect(LioMainlandCoordinates.shouldDisplayWGS84(timeZoneIdentifier: "Europe/Paris"))
        #expect(!LioMainlandCoordinates.shouldDisplayWGS84(timeZoneIdentifier: "Asia/Shanghai"))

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
