import Foundation
import Testing
@testable import CJLioUser

/// #2711: `RDLandingTrip` lands any trip (before it starts too) on the trip tab; no trip lands on chat.
struct LioLandingTripTests {
    private func flags(_ keys: LioRedesignFlags.Flag...) -> LioRedesignFlags {
        LioRedesignFlags(info: Dictionary(uniqueKeysWithValues: keys.map { ($0.rawValue, "YES" as Any) }))
    }

    private let phases: [LioTripPhase] = [
        .beforeTrip(daysToGo: nil), .beforeTrip(daysToGo: 12), .arrivalDay, .inChina(day: 2), .departureDay(day: 5), .ended,
    ]

    @Test func anyTripLandsOnTheTripTabAndNoTripOnChat() {
        for on in [flags(.landingTrip), flags(.landingTrip, .landingTab)] {
            for phase in phases {
                #expect(LioLandingTab.initial(trip: .init(phase: phase, hasTrip: true), flags: on, arguments: []) == .trips)
                #expect(LioLandingTab.initial(trip: .init(phase: phase, hasTrip: false), flags: on, arguments: []) == .chat)
            }
            #expect(LioLandingTab.initial(trip: nil, flags: on, arguments: []) == .chat)
        }
    }

    @Test func withTheFlagOffThePhaseRuleIsUnchanged() {
        for phase in phases {
            for hasTrip in [true, false] {
                let trip = LioLandingTab.Trip(phase: phase, hasTrip: hasTrip)
                #expect(LioLandingTab.initial(trip: trip, flags: flags(.landingTab), arguments: [])
                        == LioLandingTab.initial(phase: phase, flags: flags(.landingTab), arguments: []))
                #expect(LioLandingTab.initial(trip: trip, flags: flags(), arguments: []) == .chat)
            }
        }
    }

    @Test func bothFlagsOffDoNotReadTheTrip() {
        func unexpectedRead() -> LioLandingTab.Trip? {
            Issue.record("Loading the trip while both landing flags are off")
            return nil
        }
        #expect(LioLandingTab.initial(trip: unexpectedRead(), flags: flags(), arguments: []) == .chat)
    }

    #if DEBUG
    @Test func explicitPreviewTabStillTakesPriority() {
        let trip = LioLandingTab.Trip(phase: .beforeTrip(daysToGo: 3), hasTrip: true)
        #expect(LioLandingTab.initial(trip: trip, flags: flags(.landingTrip), arguments: ["--lio-initial-tab", "chat"]) == .chat)
    }
    #endif

    @MainActor @Test func aDeviceWithoutTripOrPlansHasNoTrip() {
        let trip = LioLandingTab.trip(store: nil, plans: [])
        #expect(trip.hasTrip == false)
        #expect(LioLandingTab.initial(trip: trip, flags: flags(.landingTrip), arguments: []) == .chat)
    }

    @Test func aTripProfileBeforeArrivalCountsAsATrip() throws {
        let zone = try #require(TimeZone(identifier: "Asia/Shanghai"))
        let arrival = try #require(LioTripDay("2026-12-20"))
        let now = arrival.adding(days: -11).start(in: zone)
        let profile = LioTripProfile(arrival: arrival, stayDays: 3, cityID: "beijing", startedAt: now)
        let checklist = LioTripChecklist(.init(now: now, timeZone: zone, profile: profile))
        #expect(checklist.hasTrip)
        #expect(checklist.phase == .beforeTrip(daysToGo: 11))
        #expect(LioLandingTab.initial(trip: .init(phase: checklist.phase, hasTrip: checklist.hasTrip),
                                      flags: flags(.landingTrip), arguments: []) == .trips)
    }
}
