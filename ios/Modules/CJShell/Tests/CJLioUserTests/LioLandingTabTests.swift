import Foundation
import Testing
@testable import CJLioUser

struct LioLandingTabTests {
    private let enabled = LioRedesignFlags(info: [LioRedesignFlags.Flag.landingTab.rawValue: "YES"])

    @Test func coldLaunchFollowsEachTripPhaseOnlyWhenEnabled() {
        let cases: [(LioTripPhase?, LioTab)] = [
            (nil, .chat), (.beforeTrip(daysToGo: nil), .chat), (.beforeTrip(daysToGo: 2), .chat),
            (.arrivalDay, .trips), (.inChina(day: 2), .trips), (.departureDay(day: 5), .trips), (.ended, .trips),
        ]
        for (phase, expected) in cases {
            #expect(LioLandingTab.initial(phase: phase, flags: enabled, arguments: []) == expected)
            #expect(LioLandingTab.initial(phase: phase, flags: .init(info: [:]), arguments: []) == .chat)
        }
    }

    @Test func disabledFlagDoesNotReadTripPhase() {
        func unexpectedPhaseRead() -> LioTripPhase? {
            Issue.record("Loading a phase while the landing flag is off")
            return nil
        }
        #expect(LioLandingTab.initial(phase: unexpectedPhaseRead(), flags: .init(info: [:]), arguments: []) == .chat)
    }

    #if DEBUG
    @Test func explicitPreviewTabTakesPriority() {
        #expect(LioLandingTab.initial(phase: .inChina(day: 2), flags: enabled,
                                     arguments: ["--lio-initial-tab", "chat"]) == .chat)
        #expect(LioLandingTab.initial(phase: .inChina(day: 2), flags: enabled,
                                     arguments: ["--lio-initial-tab", "tools"]) == .tools)
    }
    #endif

    @MainActor @Test func immediateRoutesTakePriorityOverColdDefault() throws {
        let router = LioRouter(tab: LioLandingTab.initial(phase: .arrivalDay, flags: enabled, arguments: []), toolsShown: true)
        let link = try #require(URL(string: "go2china://tool/currency"))
        #expect(router.open(url: link))
        #expect(router.tab == .tools)
        router.openMemory()
        #expect(router.tab == .me)
    }
}
