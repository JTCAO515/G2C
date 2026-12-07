import Foundation
import Testing
@testable import CJLioUser

/// #2342: offline wording in the tools and the Nearby location line.
@Suite struct LioToolOfflineTests {
    @Test func onlyAMissingConnectionCountsAsOffline() {
        for code: URLError.Code in [.notConnectedToInternet, .networkConnectionLost, .dataNotAllowed] {
            #expect(LioToolOffline.matches(URLError(code)))
        }
        #expect(!LioToolOffline.matches(URLError(.timedOut)))
        #expect(!LioToolOffline.matches(URLError(.badServerResponse)))
        #expect(!LioToolOffline.matches(LioTaxiFailure.unavailable))
        #expect(LioToolOffline.message(.english).contains("network"))
        #expect(LioToolOffline.message(.chinese) == "没有网络，请检查网络后再试。")
    }

    @Test func theNearbyLocationLineSaysWhatIsTrue() {
        let looking = LioNearbyPhase.locating
        #expect(looking.locationLine(address: nil, located: false, language: .chinese) == "正在确定你的位置…")
        let denied = LioNearbyPhase.failed(.locationDenied)
        #expect(denied.locationLine(address: nil, located: false, language: .chinese) == "没有取得位置")
        #expect(denied.locationLine(address: nil, located: false, language: .english) == "Location not available")
        // A position without an address, whether the search worked or not.
        #expect(LioNearbyPhase.ready.locationLine(address: nil, located: true, language: .english)
            == "Your current location")
        #expect(denied.locationLine(address: nil, located: true, language: .chinese) == "你的当前位置")
        #expect(looking.locationLine(address: "王府井大街", located: true, language: .chinese) == "王府井大街")
    }
}
