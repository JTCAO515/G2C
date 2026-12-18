import Foundation
import Testing
@testable import CJLioUser

/// JT-20261217-001 item 10: "Ride" is off unless the build turns it on, and off means the earlier Taxi words.
struct LioRideFeatureTests {
    @Test func offUnlessTheBuildSaysYes() {
        #expect(LioRideFeature.infoKey == "G2CRideMapEnabled")
        #expect(!LioRideFeature.enabled(infoValue: nil))
        #expect(!LioRideFeature.enabled(infoValue: "NO"))
        #expect(!LioRideFeature.enabled(infoValue: ""))
        #expect(LioRideFeature.enabled(infoValue: "YES"))
        #if !DEBUG
        #expect(!LioRideFeature.enabledInBuild)
        #endif
    }

    /// Every phrase wrapped by `ride(...)` or `english(...)`, with its wording on main before this change.
    @Test func everyWrappedPhraseGoesBackToItsWordingOnMain() {
        let onMain: [(String, String)] = [
            ("Take a ride back", "Take a taxi back"), ("Get a ride", "Get a taxi"), ("Ride", "Taxi"),
            ("Ride back", "Taxi back"), ("Ride details aren’t available right now. Try again.",
                                         "Taxi details aren’t available right now. Try again."),
            ("Ride guide", "Taxi guide"), ("Ride here", "Taxi here"),
            ("Ride isn’t available for this account.", "Taxi isn’t available for this account."),
            ("Ride there", "Taxi there"), ("Ride to the venue", "Taxi to the venue"),
            ("Ride to this station", "Taxi to this station"), ("Ride to your hotel", "Taxi to your hotel"),
            ("Set your hotel once. Then one tap gets a ride back or shows the driver where to go.",
             "Set your hotel once. Then one tap gets a taxi back or shows the driver where to go."),
        ]
        for (ride, main) in onMain {
            #expect(LioRideFeature.english(ride, enabled: false) == main, "\(ride)")
            #expect(LioRideFeature.english(ride, enabled: true) == ride)
        }
    }

    @Test func offKeepsTheEarlierEnglishWordsAndOnSaysRide() {
        let pairs: [(String, String)] = [
            ("Ride here", "Taxi here"), ("Ride there", "Taxi there"), ("Ride back", "Taxi back"),
            ("Get a ride", "Get a taxi"), ("Ride guide", "Taxi guide"), ("Ride to the venue", "Taxi to the venue"),
            ("Ride, Nearby and Metro", "Taxi, Nearby and Metro"),
        ]
        for (ride, taxi) in pairs {
            #expect(LioRideFeature.english(ride, enabled: false) == taxi)
            #expect(LioRideFeature.english(ride, enabled: true) == ride)
            #expect(LioLanguage.english.ride(ride, "打车", enabled: false) == taxi)
            #expect(LioLanguage.english.ride(ride, "打车", enabled: true) == ride)
            // Chinese never changes.
            #expect(LioLanguage.chinese.ride(ride, "打车", enabled: false) == "打车")
            #expect(LioLanguage.chinese.ride(ride, "打车", enabled: true) == "打车")
        }
    }

    /// The location-consent wrapper rebuilds the taxi service; it must carry the route map's driving service along,
    /// or the map would never show with the consent switch on. The wrapper is iOS-only, so this reads its source.
    @Test func theConsentWrapperKeepsTheDrivingService() throws {
        let source = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Sources/CJLioUser/LioLocationConsentView.swift")
        let text = try String(contentsOf: source, encoding: .utf8)
        #expect(text.contains("openAppStore: openAppStore, driving: driving)"))
    }
}
