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
}
