import Foundation
import Testing
@testable import CJLioUser

struct LioStageBannerTests {
    private let zone = LioTripChecklist.beijing

    private func makeDefaults() -> (UserDefaults, String) {
        let suite = "g2c.w1-2.stageBanner.\(UUID().uuidString)"
        let defaults = UserDefaults(suiteName: suite)!
        return (defaults, suite)
    }

    @Test func firstUseReturnsCopyOnlyWhenHistoryIsNotRestored() throws {
        let now = try #require(LioTripDay("2026-03-10")).start(in: zone)
        let noTrip = LioTripChecklist(.init(now: now, timeZone: zone))

        let first = try #require(LioStageBannerCopy.resolve(
            hasRestoredHistory: false, checklist: noTrip, city: "China",
            now: now, timeZone: zone, language: .english
        ))
        #expect(first.situation == .firstUse)
        #expect(!first.actionOpensTrips)

        let restored = LioStageBannerCopy.resolve(
            hasRestoredHistory: true, checklist: noTrip, city: "China",
            now: now, timeZone: zone, language: .english
        )
        #expect(restored == nil)
    }

    @Test func beforeTripBannerAddsTruthfulChecklistGuardrail() throws {
        let arrival = try #require(LioTripDay("2026-03-10"))
        let now = arrival.adding(days: -5).start(in: zone)
        let profile = LioTripProfile(arrival: arrival, stayDays: 4, cityID: "beijing", startedAt: now)
        let checklist = LioTripChecklist(.init(now: now, timeZone: zone, profile: profile))

        let en = try #require(LioStageBannerCopy.resolve(
            hasRestoredHistory: false, checklist: checklist, city: "Beijing",
            now: now, timeZone: zone, language: .english
        ))
        let zh = try #require(LioStageBannerCopy.resolve(
            hasRestoredHistory: false, checklist: checklist, city: "北京",
            now: now, timeZone: zone, language: .chinese
        ))
        #expect(en.situation == .beforeTrip && zh.situation == .beforeTrip)
        #expect(en.title == "Beijing · 5 days to go")
        #expect(zh.title == "北京 · 还有 5 天")
        #expect(en.note?.localizedStandardContains("do not verify") == true)
        #expect(zh.note?.contains("不代表已完成") == true)
    }

    @Test func arrivalBannerNeverClaimsLandedFromPlannedDate() throws {
        let arrival = try #require(LioTripDay("2026-03-10"))
        let now = arrival.start(in: zone).addingTimeInterval(10 * 3_600)
        let profile = LioTripProfile(arrival: arrival, stayDays: 4, cityID: "shanghai", startedAt: now)
        let checklist = LioTripChecklist(.init(now: now, timeZone: zone, profile: profile))

        let en = try #require(LioStageBannerCopy.resolve(
            hasRestoredHistory: false, checklist: checklist, city: "Shanghai",
            now: now, timeZone: zone, language: .english
        ))
        let zh = try #require(LioStageBannerCopy.resolve(
            hasRestoredHistory: false, checklist: checklist, city: "上海",
            now: now, timeZone: zone, language: .chinese
        ))
        #expect(en.situation == .arrivalDay && zh.situation == .arrivalDay)
        #expect(!en.title.localizedStandardContains("landed"))
        #expect(!en.title.localizedStandardContains("arrived"))
        #expect(!zh.title.contains("已落地"))
        #expect(!zh.title.contains("已经落地"))
        #expect(!zh.title.contains("你已到达"))
        #expect(en.note?.localizedStandardContains("plan date") == true)
        #expect(zh.note?.contains("计划日期") == true)
    }

    @Test func daytimeBannerShowsNextStopAndYieldsToUrgentIssues() throws {
        let arrival = try #require(LioTripDay("2026-03-10"))
        let day2 = arrival.adding(days: 1)
        let now = day2.start(in: zone).addingTimeInterval(10 * 3_600)
        let profile = LioTripProfile(arrival: arrival, stayDays: 4, cityID: "shanghai", startedAt: now)
        let plan = LioPlanSummary(
            tripID: "t-day", tripVersion: 1, title: "Shanghai", startDate: arrival.description, undated: false,
            days: [.init(number: 2, date: day2.description, items: [
                .init(id: "s1", label: "豫园", startTime: "11:30", endTime: nil, fixed: nil)
            ])]
        )
        let checklist = LioTripChecklist(.init(now: now, timeZone: zone, profile: profile, plans: [plan]))

        let daytime = try #require(LioStageBannerCopy.resolve(
            hasRestoredHistory: false, checklist: checklist, city: "上海",
            now: now, timeZone: zone, language: .chinese, urgentActive: false
        ))
        #expect(daytime.situation == .daytime)
        #expect(daytime.detail?.contains("豫园") == true)
        #expect(daytime.detail?.contains("11:30") == true)

        let suppressed = LioStageBannerCopy.resolve(
            hasRestoredHistory: false, checklist: checklist, city: "上海",
            now: now, timeZone: zone, language: .chinese, urgentActive: true
        )
        #expect(suppressed == nil)
    }

    @Test func eveningBannerIsOptionalAndRespectsEveningStops() throws {
        let arrival = try #require(LioTripDay("2026-03-10"))
        let day2 = arrival.adding(days: 1)
        let now = day2.start(in: zone).addingTimeInterval(20 * 3_600)
        let profile = LioTripProfile(arrival: arrival, stayDays: 4, cityID: "shanghai", startedAt: now)
        let planWithStop = LioPlanSummary(
            tripID: "t-eve", tripVersion: 1, title: "Shanghai", startDate: arrival.description, undated: false,
            days: [.init(number: 2, date: day2.description, items: [
                .init(id: "e1", label: "外滩夜景", startTime: "21:00", endTime: nil, fixed: nil)
            ])]
        )
        let withStop = LioTripChecklist(.init(now: now, timeZone: zone, profile: profile, plans: [planWithStop]))
        let copyWithStop = try #require(LioStageBannerCopy.resolve(
            hasRestoredHistory: false, checklist: withStop, city: "上海",
            now: now, timeZone: zone, language: .chinese, hotelSaved: true
        ))
        #expect(copyWithStop.situation == .evening)
        #expect(copyWithStop.detail?.contains("外滩夜景") == true)
        #expect(copyWithStop.detail?.contains("需要回程时") == true)

        let noStop = LioTripChecklist(.init(now: now, timeZone: zone, profile: profile))
        let copyNoStop = try #require(LioStageBannerCopy.resolve(
            hasRestoredHistory: false, checklist: noStop, city: "Shanghai",
            now: now, timeZone: zone, language: .english, hotelSaved: true
        ))
        #expect(copyNoStop.situation == .evening)
        #expect(copyNoStop.detail?.localizedStandardContains("Optional") == true)
    }

    @Test func departureBannerNeverPresentsPlannedTimeAsLiveStatus() throws {
        let arrival = try #require(LioTripDay("2026-03-10"))
        let lastDay = arrival.adding(days: 2)
        let now = lastDay.start(in: zone).addingTimeInterval(9 * 3_600)
        let profile = LioTripProfile(arrival: arrival, stayDays: 3, cityID: "beijing", startedAt: now)
        let checklist = LioTripChecklist(.init(now: now, timeZone: zone, profile: profile))

        let en = try #require(LioStageBannerCopy.resolve(
            hasRestoredHistory: false, checklist: checklist, city: "Beijing",
            now: now, timeZone: zone, language: .english,
            confirmedDeparture: "MU5101", departureHub: "PEK T2"
        ))
        let zh = try #require(LioStageBannerCopy.resolve(
            hasRestoredHistory: false, checklist: checklist, city: "北京",
            now: now, timeZone: zone, language: .chinese
        ))
        #expect(en.situation == .departure && zh.situation == .departure)
        #expect(en.detail == "MU5101 · PEK T2")
        #expect(en.note?.localizedStandardContains("live status") == true)
        #expect(zh.note?.contains("实时动态") == true)
    }

    @Test func dismissalDeduplicatesByTripPhaseAndDayWithAccountScope() {
        let (defaults, suite) = makeDefaults()
        defer { defaults.removePersistentDomain(forName: suite) }

        let key1 = LioStageBannerDismissalKey(tripID: "trip-A", situation: .daytime, dayKey: "2026-03-11")
        let nextDay = LioStageBannerDismissalKey(tripID: "trip-A", situation: .daytime, dayKey: "2026-03-12")
        let nextPhase = LioStageBannerDismissalKey(tripID: "trip-A", situation: .evening, dayKey: "2026-03-11")
        let nextTrip = LioStageBannerDismissalKey(tripID: "trip-B", situation: .daytime, dayKey: "2026-03-11")

        LioStageBannerDismissals.dismiss(key1, scope: "acct-1", defaults: defaults)
        #expect(LioStageBannerDismissals.isDismissed(key1, scope: "acct-1", defaults: defaults))
        #expect(!LioStageBannerDismissals.isDismissed(nextDay, scope: "acct-1", defaults: defaults))
        #expect(!LioStageBannerDismissals.isDismissed(nextPhase, scope: "acct-1", defaults: defaults))
        #expect(!LioStageBannerDismissals.isDismissed(nextTrip, scope: "acct-1", defaults: defaults))
        #expect(!LioStageBannerDismissals.isDismissed(key1, scope: "acct-2", defaults: defaults))

        LioStageBannerDismissals.dismissWelcome(scope: "acct-1", defaults: defaults)
        #expect(LioStageBannerDismissals.isWelcomeDismissed(scope: "acct-1", defaults: defaults))
        #expect(!LioStageBannerDismissals.isWelcomeDismissed(scope: "acct-2", defaults: defaults))
    }

    @Test func arrivalBannerShowsOnlyOnArrivalDayUnlessManuallyExpandedAndResetsForNextTrip() throws {
        let (defaults, suite) = makeDefaults()
        defer { defaults.removePersistentDomain(forName: suite) }

        let arrivalA = try #require(LioTripDay("2026-03-10"))
        let arrivalB = try #require(LioTripDay("2026-05-01"))
        let tripA = LioArrivalBannerDismissal.tripKey(tripID: "trip-A", arrival: arrivalA)
        let tripB = LioArrivalBannerDismissal.tripKey(tripID: "trip-B", arrival: arrivalB)

        #expect(LioArrivalBannerDismissal.shouldShow(
            stage: .arrivalDay, arrivalToolAvailable: true, tripKey: tripA, dismissedKeys: [], manuallyExpanded: false
        ))
        #expect(!LioArrivalBannerDismissal.shouldShow(
            stage: .beforeTrip, arrivalToolAvailable: true, tripKey: tripA, dismissedKeys: [], manuallyExpanded: false
        ))
        #expect(LioArrivalBannerDismissal.shouldShow(
            stage: .beforeTrip, arrivalToolAvailable: true, tripKey: tripA, dismissedKeys: [], manuallyExpanded: true
        ))
        #expect(!LioArrivalBannerDismissal.shouldShow(
            stage: .arrivalDay, arrivalToolAvailable: false, tripKey: tripA, dismissedKeys: [], manuallyExpanded: true
        ))

        LioArrivalBannerDismissal.dismiss(tripA, scope: "acct-1", defaults: defaults)
        let dismissedA = LioArrivalBannerDismissal.dismissedKeys(scope: "acct-1", defaults: defaults)
        let dismissedB = LioArrivalBannerDismissal.dismissedKeys(scope: "acct-2", defaults: defaults)
        #expect(!LioArrivalBannerDismissal.shouldShow(
            stage: .arrivalDay, arrivalToolAvailable: true, tripKey: tripA, dismissedKeys: dismissedA, manuallyExpanded: false
        ))
        #expect(LioArrivalBannerDismissal.canRestore(
            stage: .arrivalDay, arrivalToolAvailable: true, tripKey: tripA, dismissedKeys: dismissedA, manuallyExpanded: false
        ))
        #expect(LioArrivalBannerDismissal.shouldShow(
            stage: .arrivalDay, arrivalToolAvailable: true, tripKey: tripB, dismissedKeys: dismissedA, manuallyExpanded: false
        ))
        // Dismissing on account A never hides the same trip key on account B.
        #expect(LioArrivalBannerDismissal.shouldShow(
            stage: .arrivalDay, arrivalToolAvailable: true, tripKey: tripA, dismissedKeys: dismissedB, manuallyExpanded: false
        ))
    }

    @Test func urgentActiveSuppressesAllOpeningSituations() throws {
        let arrival = try #require(LioTripDay("2026-03-10"))
        let noTrip = LioTripChecklist(.init(now: arrival.start(in: zone), timeZone: zone))
        let profile = LioTripProfile(arrival: arrival, stayDays: 4, cityID: "shanghai", startedAt: arrival.start(in: zone))
        let times: [Date] = [
            arrival.adding(days: -3).start(in: zone).addingTimeInterval(10 * 3_600),
            arrival.start(in: zone).addingTimeInterval(10 * 3_600),
            arrival.adding(days: 1).start(in: zone).addingTimeInterval(10 * 3_600),
            arrival.adding(days: 1).start(in: zone).addingTimeInterval(20 * 3_600),
            arrival.adding(days: 3).start(in: zone).addingTimeInterval(9 * 3_600),
        ]
        #expect(LioStageBannerCopy.resolve(
            hasRestoredHistory: false, checklist: noTrip, city: "China",
            now: arrival.start(in: zone), timeZone: zone, language: .english, urgentActive: true
        ) == nil)
        for now in times {
            let checklist = LioTripChecklist(.init(now: now, timeZone: zone, profile: profile))
            #expect(LioStageBannerCopy.resolve(
                hasRestoredHistory: false, checklist: checklist, city: "Shanghai",
                now: now, timeZone: zone, language: .english, urgentActive: true
            ) == nil)
        }
    }

    @Test func daytimeBannerTruncatesSecondsFromStopTime() throws {
        let arrival = try #require(LioTripDay("2026-03-10"))
        let day2 = arrival.adding(days: 1)
        let now = day2.start(in: zone).addingTimeInterval(10 * 3_600)
        let profile = LioTripProfile(arrival: arrival, stayDays: 4, cityID: "shanghai", startedAt: now)
        let plan = LioPlanSummary(
            tripID: "t-sec", tripVersion: 1, title: "Shanghai", startDate: arrival.description, undated: false,
            days: [.init(number: 2, date: day2.description, items: [
                .init(id: "s1", label: "豫园", startTime: "11:30:00", endTime: nil, fixed: nil)
            ])]
        )
        let checklist = LioTripChecklist(.init(now: now, timeZone: zone, profile: profile, plans: [plan]))
        let daytime = try #require(LioStageBannerCopy.resolve(
            hasRestoredHistory: false, checklist: checklist, city: "上海",
            now: now, timeZone: zone, language: .chinese, urgentActive: false
        ))
        #expect(daytime.detail?.contains("11:30") == true)
        #expect(daytime.detail?.contains("11:30:00") == false)
    }
}
