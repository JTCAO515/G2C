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

    @Test func preferChatAlwaysOpensChatOnColdLaunchWithoutReadingTheTrip() {
        func unexpectedRead() -> LioLandingTab.Trip? {
            Issue.record("preferChat should not read trip state on cold launch")
            return nil
        }
        for flagSet in [flags(), flags(.landingTab), flags(.landingTrip), flags(.landingTrip, .landingTab)] {
            #expect(LioLandingTab.initial(trip: unexpectedRead(), flags: flagSet, arguments: [], policy: .preferChat) == .chat)
            for phase in phases {
                #expect(LioLandingTab.initial(trip: .init(phase: phase, hasTrip: true), flags: flagSet,
                                              arguments: [], policy: .preferChat) == .chat)
                #expect(LioLandingTab.initial(trip: .init(phase: phase, hasTrip: false), flags: flagSet,
                                              arguments: [], policy: .preferChat) == .chat)
            }
            #expect(LioLandingTab.initial(trip: nil, flags: flagSet, arguments: [], policy: .preferChat) == .chat)
        }
    }

    @Test func legacyTripFirstMatchesPreviousOverload() {
        let on = flags(.landingTrip, .landingTab)
        for phase in phases {
            for hasTrip in [true, false] {
                let trip = LioLandingTab.Trip(phase: phase, hasTrip: hasTrip)
                #expect(LioLandingTab.initial(trip: trip, flags: on, arguments: [], policy: .legacyTripFirst)
                        == LioLandingTab.initial(trip: trip, flags: on, arguments: []))
            }
        }
    }

    #if DEBUG
    @Test func preferChatKeepsDebugInitialTabOverride() {
        let trip = LioLandingTab.Trip(phase: .inChina(day: 2), hasTrip: true)
        let on = flags(.landingTrip, .landingTab)
        #expect(LioLandingTab.initial(trip: trip, flags: on, arguments: ["--lio-initial-tab", "trips"],
                                      policy: .preferChat) == .trips)
        #expect(LioLandingTab.initial(trip: trip, flags: on, arguments: ["--lio-initial-tab", "tools"],
                                      policy: .preferChat) == .tools)
        #expect(LioLandingTab.initial(trip: trip, flags: on, arguments: ["--lio-initial-tab", "memory"],
                                      policy: .preferChat) == .me)
    }
    #endif

    @Test func launchReasonRoutesWarmResumeNotificationAndDeepLink() throws {
        let trip = LioLandingTab.Trip(phase: .inChina(day: 2), hasTrip: true)
        let route = try #require(LioRoute(tool: .currency))
        let on = flags(.landingTrip)
        #expect(LioLandingTab.target(reason: .coldStart, trip: trip, flags: on, arguments: []) == .chat)
        #expect(LioLandingTab.target(reason: .coldStart, trip: trip, flags: on, arguments: [],
                                     policy: .legacyTripFirst) == .trips)
        #expect(LioLandingTab.target(reason: .warmResume(lastTab: .me), trip: trip, flags: on, arguments: []) == .me)
        #expect(LioLandingTab.target(reason: .notification(.trips), trip: trip, flags: on, arguments: []) == .trips)
        #expect(LioLandingTab.target(reason: .deepLink(route), trip: trip, flags: on, arguments: []) == .tools)
    }
}
