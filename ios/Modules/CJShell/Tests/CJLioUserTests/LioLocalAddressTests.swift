import Foundation
import Testing
@testable import CJLioUser

/// #1260 "Where am I?": the switch, the failure wording and the position-then-address order.
@Suite struct LioLocalAddressTests {
    private static let here = LioTaxiPlace.Coordinate(latitude: 39.91, longitude: 116.41, referenceSystem: .wgs84)

    @Test func theEntryIsOffUnlessTheBuildSaysYes() {
        for value: Any? in [nil, "", "NO", "yes", true] {
            #expect(!LioLocalAddressFeature.enabled(infoValue: value))
        }
        #expect(LioLocalAddressFeature.enabled(infoValue: "YES"))
        #expect(LioLocalAddressFeature.infoKey == "G2CLocalAddressEnabled")
    }

    @Test func failuresSayWhatTheTravellerCanDo() {
        let cases: [(Error, LioLocalAddressResult)] = [
            (URLError(.notConnectedToInternet), .offline), (URLError(.networkConnectionLost), .offline),
            (LioNearbyFailure.locationDenied, .noPosition), (LioNearbyFailure.consentNeeded, .consentNeeded),
            (LioNearbyFailure.signInRequired, .signInRequired), (LioNearbyFailure.notEnabled, .notEnabled),
            (LioNearbyFailure.quotaExceeded, .limitReached), (LioNearbyFailure.rateLimited, .limitReached),
            (LioNearbyFailure.timedOut, .unavailable), (CancellationError(), .unavailable),
        ]
        for (failure, expected) in cases {
            #expect(LioLocalAddressResult(failure: failure) == expected, "\(failure)")
        }
        #expect(LioLocalAddressResult.address("王府井大街").message(.chinese) == nil)
        for language in [LioLanguage.chinese, .english] {
            let messages = [LioLocalAddressResult.noPosition, .consentNeeded, .offline, .signInRequired, .notEnabled,
                            .limitReached, .unavailable].compactMap { $0.message(language) }
            #expect(messages.count == 7 && Set(messages).count == 7)
        }
    }

    @MainActor @Test func nothingIsSentWithoutAPosition() async {
        var sent = 0
        let result = await LioLocalAddressResult.lookup(
            position: { throw LioNearbyFailure.locationDenied },
            reverse: { _ in sent += 1; return "王府井大街" })
        #expect(result == .noPosition)
        #expect(sent == 0)
    }

    @MainActor @Test func aPositionBecomesItsAddressAndAnEmptyAnswerDoesNot() async {
        let found = await LioLocalAddressResult.lookup(position: { Self.here }, reverse: { _ in "北京市东城区王府井大街" })
        #expect(found == .address("北京市东城区王府井大街"))
        for empty: String? in [nil, ""] {
            let result = await LioLocalAddressResult.lookup(position: { Self.here }, reverse: { _ in empty })
            #expect(result == .unavailable)
        }
    }
}
