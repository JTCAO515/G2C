import Foundation
import Testing
@testable import CJLioUser

/// #1790 (59C-2): the reminder engine plans "time to leave" and visa-free stay reminders on the phone, sets them
/// as local notifications under the account's own prefix, and account deletion removes them with the sight ones.
struct LioReminderEngineTests {
    private let calendar = LioAttractionBookingRule.calendar
    private let accountA = "6F1B0C52-4F2E-4C58-9E57-0C1B8E6A7D01"
    private let accountB = "0B8E4D77-91A3-4E0C-8D62-3A5F7C19E2B4"
    private var scopeA: LioAttractionReminderScope { .init(account: accountA) }
    private var scopeB: LioAttractionReminderScope { .init(account: accountB) }

    /// 08:00 Beijing time on 2026-12-07.
    private var now: Date { calendar.date(bySettingHour: 8, minute: 0, second: 0, of: LioAttractionBookingRule.day("2026-12-07")!)! }

    private func day(_ text: String) -> LioTripDay { LioTripDay(text)! }

    private func stop(_ date: String, _ time: String, _ zh: String, _ en: String? = nil) -> LioTravelProfile.Stop {
        .init(day: day(date), time: time, nameZH: zh, nameEN: en)
    }

    private func beijing(_ date: String, _ hour: Int, _ minute: Int = 0) -> Date {
        calendar.date(bySettingHour: hour, minute: minute, second: 0, of: LioAttractionBookingRule.day(date)!)!
    }

    // MARK: - Time to leave

    @Test func clockAcceptsOnlyRealClockTimes() {
        #expect(LioReminderPlanner.clock("09:30") == "09:30")
        #expect(LioReminderPlanner.clock("09:30:00") == "09:30")
        #expect(LioReminderPlanner.clock("23:59") == "23:59")
        for bad in ["", "9:30", "24:00", "12:60", "noon", "09-30", "0930"] {
            #expect(LioReminderPlanner.clock(bad) == nil, "\(bad)")
        }
    }

    @Test func aReminderFiresTheChosenMinutesBeforeTheStartInBeijingTime() throws {
        let stops = [stop("2026-12-08", "09:30", "故宫博物院", "Palace Museum")]
        let sixty = LioReminderPlanner.leaveRequests(stops: stops, now: now, leadMinutes: 60, language: .english, scope: scopeA)
        let request = try #require(sixty.first)
        #expect(sixty.count == 1)
        #expect(request.fire == beijing("2026-12-08", 8, 30))
        #expect(request.title == "Time to leave: Palace Museum")
        #expect(request.body.contains("09:30") && request.body.contains("60"))
        #expect(request.id == scopeA.prefix + "go-0930-0.2026-12-08")

        let thirty = LioReminderPlanner.leaveRequests(stops: stops, now: now, leadMinutes: 30, language: .chinese, scope: scopeA)
        #expect(thirty.first?.fire == beijing("2026-12-08", 9, 0))
        #expect(thirty.first?.title == "该出发了：故宫博物院")
        // A lead time that is not one of the choices falls back to the default.
        let odd = LioReminderPlanner.leaveRequests(stops: stops, now: now, leadMinutes: 7, language: .english, scope: scopeA)
        #expect(odd.first?.fire == beijing("2026-12-08", 8, 30))
    }

    @Test func placesWithoutAnEnglishNameUseTheChineseOne() {
        let requests = LioReminderPlanner.leaveRequests(stops: [stop("2026-12-08", "09:30", "景山公园")], now: now,
                                                        leadMinutes: 60, language: .english, scope: scopeA)
        #expect(requests.first?.title == "Time to leave: 景山公园")
    }

    @Test func pastNearAndFarStopsAreLeftOut() {
        let stops = [
            stop("2026-12-07", "08:30", "太近"),        // fires 07:30, already past
            stop("2026-12-06", "20:00", "昨天"),
            stop("2026-12-07", "10:00", "今天"),        // fires 09:00 today: kept
            stop("2026-12-14", "09:00", "边界内"),      // fires 08:00 on day 7: kept
            stop("2026-12-15", "09:00", "太远"),        // beyond the 7 days
            stop("2026-12-09", "2pm", "坏时间"),
        ]
        let names = LioReminderPlanner.leaveRequests(stops: stops, now: now, leadMinutes: 60, language: .chinese, scope: scopeA)
            .map(\.title)
        #expect(names == ["该出发了：今天", "该出发了：边界内"])
    }

    @Test func twoPlacesAtTheSameTimeGetDifferentIdentifiersAndTheCountIsCapped() {
        let two = LioReminderPlanner.leaveRequests(
            stops: [stop("2026-12-08", "09:30", "甲"), stop("2026-12-08", "09:30", "乙")], now: now, leadMinutes: 60,
            language: .chinese, scope: scopeA)
        #expect(Set(two.map(\.id)).count == 2)
        let many = (0..<40).map { stop("2026-12-09", String(format: "%02d:%02d", 8 + $0 / 4, ($0 % 4) * 15), "地点\($0)") }
        let capped = LioReminderPlanner.leaveRequests(stops: many, now: now, leadMinutes: 30, language: .chinese, scope: scopeA)
        #expect(capped.count == LioReminderPlanner.maximumLeaveReminders)
        #expect(capped.map(\.fire) == capped.map(\.fire).sorted(), "the soonest are kept")
    }

    // MARK: - Visa-free stay

    /// The bundled rules with the visa-free window moved to the end of 2027 and the check dated 2026-12-06, so a trip
    /// that starts in December is covered and the rules are fresh.
    private func rules(checkedAt: String = "2026-12-06", validUntil: String = "2027-12-31") throws -> LioArrivalRules {
        let url = try #require(LioArrivalRules.bundledURL)
        var root = try #require(JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any])
        root["checked_at"] = checkedAt
        var policies = try #require(root["policies"] as? [[String: Any]])
        for index in policies.indices {
            policies[index]["checked_at"] = checkedAt
            if policies[index]["valid_until"] != nil { policies[index]["valid_until"] = validUntil }
        }
        root["policies"] = policies
        var countries = try #require(root["countries"] as? [[String: Any]])
        for index in countries.indices { countries[index]["checked_at"] = checkedAt }
        root["countries"] = countries
        if var card = root["arrival_card"] as? [String: Any] {
            card["checked_at"] = checkedAt
            root["arrival_card"] = card
        }
        return try LioArrivalRules.decode(JSONSerialization.data(withJSONObject: root))
    }

    private func profile(nationality: String = "DE", arrival: String = "2026-12-05", stayDays: Int = 30,
                         onward: Bool = false) -> LioTravelProfile {
        var profile = LioTravelProfile()
        profile.nationality = nationality
        profile.arrival = day(arrival)
        profile.stayDays = stayDays
        profile.onwardToThirdCountry = onward
        return profile
    }

    @Test func aVisaFreeTripCountsFromTheArrivalDayAsDayOne() throws {
        let stay = try #require(LioReminderPlanner.stay(profile: profile(), rules: rules(), today: LioArrivalDay(date: now)))
        #expect(!stay.isTransit)
        #expect(stay.maxDays == 30)
        #expect(stay.lastAllowedDay == day("2027-01-03"))
        #expect(stay.plannedLastDay == day("2027-01-03"))
        #expect(stay.dayNumber(today: day("2026-12-04")) == nil)
        #expect(stay.dayNumber(today: day("2026-12-05")) == 1)
        #expect(stay.dayNumber(today: day("2027-01-03")) == 30)
        #expect(stay.daysLeft(today: day("2026-12-07")) == 27)
        #expect(stay.daysLeft(today: day("2027-01-03")) == 0)
        #expect(stay.daysLeft(today: day("2027-01-04")) == -1)
    }

    @Test func theCountdownRemindsThreeDaysAndOneDayBeforeTheLastAllowedDay() throws {
        let stay = try #require(LioReminderPlanner.stay(profile: profile(), rules: rules(), today: LioArrivalDay(date: now)))
        let requests = LioReminderPlanner.stayRequests(stay, now: now, language: .english, scope: scopeA)
        #expect(requests.map(\.fire) == [beijing("2026-12-31", 9), beijing("2027-01-02", 9)])
        #expect(requests.map(\.id) == [scopeA.prefix + "stay-3.2027-01-03", scopeA.prefix + "stay-1.2027-01-03"])
        #expect(requests[0].title == "Visa-free stay: 3 days left")
        #expect(requests[1].title == "Tomorrow is your last visa-free day")
        // The body names the day, the number of days, and the day the rule was checked, and sends the traveller to the official source.
        #expect(requests[0].body.contains("30") && requests[0].body.contains("3 Jan") && requests[0].body.contains("2026-12-06"))
        #expect(requests[0].body.contains("official source"))
        let chinese = LioReminderPlanner.stayRequests(stay, now: now, language: .chinese, scope: scopeA)
        #expect(chinese[0].title == "免签停留还剩 3 天")
        #expect(chinese[0].body.contains("1月3日") && chinese[0].body.contains("以官方渠道为准"))
    }

    @Test func aShortTripNeverGetsTheCountdown() throws {
        let short = profile(stayDays: 7)
        let stay = try #require(LioReminderPlanner.stay(profile: short, rules: rules(), today: LioArrivalDay(date: now)))
        #expect(LioReminderPlanner.stayRequests(stay, now: now, language: .english, scope: scopeA).isEmpty,
                "the warnings fall after the day this traveller leaves")
    }

    @Test func nothingIsCountedWhenTheRulesDoNotCallTheTripVisaFree() throws {
        let rules = try rules()
        let today = LioArrivalDay(date: now)
        #expect(LioReminderPlanner.stay(profile: profile(nationality: "US"), rules: rules, today: today) == nil,
                "no visa-free rule for this passport, and no onward travel for the transit rule")
        #expect(LioReminderPlanner.stay(profile: profile(nationality: "ZZ"), rules: rules, today: today) == nil)
        #expect(LioReminderPlanner.stay(profile: profile(stayDays: 31), rules: rules, today: today) == nil,
                "a stay one day past the limit is left to the official sources")
        var missing = profile()
        missing.arrival = nil
        #expect(LioReminderPlanner.stay(profile: missing, rules: rules, today: today) == nil)
        missing = profile()
        missing.nationality = nil
        #expect(LioReminderPlanner.stay(profile: missing, rules: rules, today: today) == nil)
        #expect(LioReminderPlanner.stay(profile: profile(), rules: nil, today: today) == nil)
        // Rules that end before the trip does give "check official sources", so no countdown.
        let ending = try self.rules(validUntil: "2026-12-31")
        #expect(LioReminderPlanner.stay(profile: profile(), rules: ending, today: today) == nil)
    }

    @Test func rulesOverdueForReviewAreNotCountedOrReminded() throws {
        let stale = try rules(checkedAt: "2026-10-01")
        #expect(LioReminderPlanner.stay(profile: profile(), rules: stale, today: LioArrivalDay(date: now)) == nil)
        // Rules still fresh today, but due for review before a reminder would fire: that reminder is withheld.
        let soon = try rules(checkedAt: "2026-11-10")
        let stay = try #require(LioReminderPlanner.stay(profile: profile(), rules: soon, today: LioArrivalDay(date: now)))
        #expect(stay.reviewDue.description == "2026-12-10")
        #expect(LioReminderPlanner.stayRequests(stay, now: now, language: .english, scope: scopeA).isEmpty)
    }

    @Test func aTransitTripWithOnwardTravelIsCountedAgainstItsOwnLimitButNotScheduled() throws {
        let stay = try #require(LioReminderPlanner.stay(profile: profile(nationality: "US", arrival: "2026-12-09", stayDays: 10, onward: true),
                                                        rules: rules(), today: LioArrivalDay(date: now)))
        #expect(stay.isTransit && stay.maxDays == 10)
        #expect(stay.lastAllowedDay == day("2026-12-18"))
        // Transit is a card only until the rules carry the transit areas (stop 6 approved, reminders 539).
        #expect(LioReminderPlanner.stayRequests(stay, now: now, language: .english, scope: scopeA).isEmpty)
    }

    // MARK: - Options and identifiers

    @Test func requestsFollowTheOptionsOnly() throws {
        var profile = profile()
        profile.stops = [stop("2026-12-08", "09:30", "甲")]
        let rules = try rules()
        func count(_ options: LioReminderOptions) -> Int {
            LioReminderPlanner.requests(options: options, profile: profile, rules: rules, now: now, language: .chinese, scope: scopeA).count
        }
        #expect(count(.init()) == 0)
        #expect(count(.init(leave: true)) == 1)
        #expect(count(.init(stay: true)) == 2)
        #expect(count(.init(leave: true, stay: true)) == 3)
    }

    @Test func identifiersBelongToTheAccountAndAreNotSightReminders() throws {
        let leave = LioReminderPlanner.leaveRequests(stops: [stop("2026-12-08", "09:30", "甲")], now: now, leadMinutes: 60,
                                                     language: .english, scope: scopeA)
        let id = try #require(leave.first?.id)
        #expect(scopeA.owns(id) && !scopeB.owns(id))
        #expect(LioReminderPlanner.owns(id, scope: scopeA) && !LioReminderPlanner.owns(id, scope: scopeB))
        // It reads back as a reminder for an unknown sight, which the trip home's list leaves out.
        let item = try #require(LioAttractionReminderItem(id: id))
        #expect(item.rule == nil && item.account == scopeA.segment)
        // A real sight reminder is not one of this engine's.
        let palace = try #require(LioAttractionBookingRule.all.first { $0.id == "beijing.palace-museum" })
        #expect(!LioReminderPlanner.owns(LioAttractionReminder.reminderID(for: palace, visit: now, scope: scopeA), scope: scopeA))
        // No sight rule id can collide with this engine's kinds.
        for rule in LioAttractionBookingRule.all {
            #expect(!rule.id.hasPrefix(LioReminderPlanner.leaveKind) && !rule.id.hasPrefix(LioReminderPlanner.stayKind), "\(rule.id)")
        }
    }

    @Test func optionsAreKeptPerAccountAndDefaultsLeaveNothingBehind() throws {
        let suite = "g2c.reminders.tests.\(UUID().uuidString)"
        let defaults = try #require(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let a = LioReminderOptionsStore(defaults: defaults, scope: scopeA)
        let b = LioReminderOptionsStore(defaults: defaults, scope: scopeB)
        #expect(a.load() == LioReminderOptions())
        a.save(.init(leave: true, stay: false, leadMinutes: 90))
        #expect(a.load() == .init(leave: true, stay: false, leadMinutes: 90))
        #expect(b.load() == LioReminderOptions(), "another account starts with everything off")
        a.save(LioReminderOptions())
        #expect(defaults.dictionaryRepresentation().keys.filter { $0.hasPrefix("g2c.reminders.") }.isEmpty)
        // A damaged lead time falls back to the default.
        defaults.set(["leave": true, "lead": 5], forKey: "g2c.reminders." + scopeA.segment)
        #expect(a.load() == .init(leave: true, stay: false, leadMinutes: LioReminderPlanner.defaultLeadMinutes))
    }

    @Test func theAccountsPassportCountryWinsOverTheTripProfilesOldKey() throws {
        let rules = try rules()
        let today = LioArrivalDay(date: now)
        var signedIn = profile()
        signedIn.nationality = nil                       // the device-wide key is empty once an account has its own
        #expect(LioReminderPlanner.stay(profile: signedIn, rules: rules, today: today) == nil)
        let merged = signedIn.withNationality(" DE ")
        #expect(merged.nationality == "DE")
        #expect(LioReminderPlanner.stay(profile: merged, rules: rules, today: today) != nil)
        // Nothing chosen on the account: the profile's own value stays.
        #expect(profile().withNationality("  ").nationality == "DE")
    }

    @Test func theToolIsOffUnlessTheBuildSaysYesAndHasAGroupAndBadge() {
        #expect(LioReminderFeature.infoKey == "G2CRemindersEnabled")
        #expect(LioTool.reminders.identifier == "lio.tools.reminders")
        #expect(LioToolCatalog.groupsByTool[.reminders] != nil)
        #expect(LioToolCatalog.badgeKeyByTool[.reminders] != nil)
        #expect(!LioToolCatalog.visible(.init()).contains(.reminders))
        var on = LioToolCatalog.Availability()
        on.enabled = [.reminders]
        #expect(LioToolCatalog.visible(on).contains(.reminders))
        #expect(LioToolCatalog.cards(on).contains(.reminders))
        #expect(LioTool.reminders.name(.chinese) == "提醒")
    }

    // MARK: - Setting them

    private func sync(_ center: SharedFakeNotificationCenter, _ scope: LioAttractionReminderScope) -> LioReminderSync {
        .init(center: center, scope: scope)
    }

    @Test func syncAddsTheWantedAndRemovesWhatNoLongerApplies() async throws {
        var profile = profile()
        profile.stops = [stop("2026-12-08", "09:30", "甲"), stop("2026-12-08", "14:00", "乙")]
        let rules = try rules()
        let center = SharedFakeNotificationCenter()
        let engine = sync(center, scopeA)
        let first = try await engine.apply(options: .init(leave: true, stay: true), profile: profile, rules: rules, now: now, language: .english)
        #expect(first == .synced(leave: 2, stay: 2))
        #expect(center.pending.count == 4)

        // A place leaves the plan: its reminder goes, the other stays.
        profile.stops = [stop("2026-12-08", "14:00", "乙")]
        let second = try await engine.apply(options: .init(leave: true, stay: true), profile: profile, rules: rules, now: now, language: .english)
        #expect(second == .synced(leave: 1, stay: 2))
        #expect(center.pending == [scopeA.prefix + "go-1400-0.2026-12-08",
                                   scopeA.prefix + "stay-3.2027-01-03", scopeA.prefix + "stay-1.2027-01-03"])

        // The countdown is turned off: only the leave reminder is left.
        let third = try await engine.apply(options: .init(leave: true, stay: false), profile: profile, rules: rules, now: now, language: .english)
        #expect(third == .synced(leave: 1, stay: 0))
        #expect(center.pending == [scopeA.prefix + "go-1400-0.2026-12-08"])

        // Everything off removes everything of this engine, and asks for no permission.
        let denied = SharedFakeNotificationCenter(pending: center.pending, granted: false)
        let off = try await sync(denied, scopeA).apply(options: .init(), profile: profile, rules: rules, now: now, language: .english)
        #expect(off == .synced(leave: 0, stay: 0))
        #expect(denied.pending.isEmpty)
    }

    @Test func syncNeverTouchesSightRemindersOrAnotherAccountsReminders() async throws {
        let palace = try #require(LioAttractionBookingRule.all.first { $0.id == "beijing.palace-museum" })
        let sight = LioAttractionReminder.reminderID(for: palace, visit: beijing("2026-12-20", 0), scope: scopeA)
        let legacy = "g2c.attraction.beijing.palace-museum.2026-12-20"
        let others = scopeB.prefix + "go-0930-0.2026-12-08"
        let unrelated = "g2c.other.1"
        let center = SharedFakeNotificationCenter(pending: [sight, legacy, others, unrelated])
        var profile = profile()
        profile.stops = [stop("2026-12-08", "09:30", "甲")]
        _ = try await sync(center, scopeA).apply(options: .init(leave: true), profile: profile, rules: nil, now: now, language: .english)
        #expect(center.pending.isSuperset(of: [sight, legacy, others, unrelated]))
        await sync(center, scopeA).clear()
        #expect(center.pending == [sight, legacy, others, unrelated])
    }

    @Test func withoutPermissionNothingIsSetAndTheOutcomeSaysSo() async throws {
        var profile = profile()
        profile.stops = [stop("2026-12-08", "09:30", "甲")]
        let center = SharedFakeNotificationCenter(granted: false)
        let outcome = try await sync(center, scopeA).apply(options: .init(leave: true), profile: profile, rules: nil, now: now, language: .english)
        #expect(outcome == .notAllowed)
        #expect(center.pending.isEmpty)
    }

    @Test func aFailedAddIsReportedAndNotSwallowed() async {
        var profile = profile()
        profile.stops = [stop("2026-12-08", "09:30", "甲")]
        let center = SharedFakeNotificationCenter(failsToAdd: true)
        await #expect(throws: SharedFakeNotificationCenter.AddFailed.self) {
            _ = try await sync(center, scopeA).apply(options: .init(leave: true), profile: profile, rules: nil, now: now, language: .english)
        }
    }

    @Test func accountDeletionRemovesTheEngineRemindersWithTheSightOnes() async throws {
        var profile = profile()
        // B already uses one of the two stay slots (A-1 §5). A has one stay and two departures.
        profile.stops = [stop("2026-12-08", "09:30", "甲"), stop("2026-12-08", "14:00", "乙")]
        let center = SharedFakeNotificationCenter(pending: [scopeB.prefix + "stay-1.2027-01-03"])
        _ = try await sync(center, scopeA).apply(options: .init(leave: true, stay: true), profile: profile, rules: rules(), now: now, language: .english)
        #expect(center.pending.filter(scopeA.owns).count == 3)
        // The trip home's list of sight reminders does not show them.
        #expect(await LioAttractionReminderScheduler(center: center, scope: scopeA).scheduled().isEmpty)

        try await LioAttractionReminderPurge.purge(of: scopeA, in: center)
        #expect(center.pending == [scopeB.prefix + "stay-1.2027-01-03"], "the other account keeps its own")
    }

    /// Original single-stop input: B keeps its stay reminder and only the earlier of A's two fits.
    @Test func theTwoStaySlotsAreSharedWithoutLosingTheDepartureOrTheOtherAccount() async throws {
        var profile = profile()
        profile.stops = [stop("2026-12-08", "09:30", "甲")]
        let theirs = scopeB.prefix + "stay-1.2027-01-03"
        let center = SharedFakeNotificationCenter(pending: [theirs])
        let result = try await sync(center, scopeA).apply(options: .init(leave: true, stay: true), profile: profile,
                                                        rules: rules(), now: now, language: .english)
        #expect(result == .synced(leave: 1, stay: 1))
        #expect(center.pending == [theirs, scopeA.prefix + "stay-3.2027-01-03", scopeA.prefix + "go-0930-0.2026-12-08"])
        try await LioAttractionReminderPurge.purge(of: scopeA, in: center)
        #expect(center.pending == [theirs])
    }

    @Test func aDeliveredReminderIsAlsoRemovedByAccountDeletion() async throws {
        let center = SharedFakeNotificationCenter(pending: [scopeA.prefix + "go-0930-0.2026-12-08"])
        center.fire(scopeA.prefix + "go-0930-0.2026-12-08")
        try await LioAttractionReminderPurge.purge(of: scopeA, in: center)
        #expect(center.pending.isEmpty && center.delivered.isEmpty)
    }
}

/// The plan's places become reminder stops only with a day and a start time.
@MainActor struct LioReminderStopsTests {
    private let today = LioTripDay("2026-12-01")!

    private func item(_ id: String, _ label: String, _ time: String?, en: String? = nil) -> LioPlanSummary.Item {
        .init(id: id, label: label, startTime: time, endTime: nil, fixed: nil, labelEN: en)
    }

    private func plan(start: String?, days: [LioPlanSummary.Day]) -> LioPlanSummary {
        LioPlanSummary(tripID: "p1", tripVersion: 1, title: "p1", startDate: start, undated: start == nil, days: days)
    }

    private func profile(_ plan: LioPlanSummary, arrival: String? = nil) -> LioTravelProfile {
        let home = arrival.map {
            LioTripHomeStore.Snapshot(profile: LioTripProfile(arrival: LioTripDay($0), stayDays: nil, cityID: nil,
                                                              planID: nil, onwardToThirdCountry: true, startedAt: .distantPast),
                                      endedPlanIDs: nil)
        }
        return LioTravelProfile.aggregate(tripHome: home, plans: [plan], nationality: "DE", hotel: nil, showCard: nil, today: today)
    }

    @Test func aProfileWithoutAPlanHasNoStopsAndNoOnwardTravel() {
        let empty = LioTravelProfile.aggregate(tripHome: nil, plans: [], nationality: nil, hotel: nil, showCard: nil, today: today)
        #expect(empty.stops.isEmpty && !empty.onwardToThirdCountry)
        #expect(LioTravelProfile() == empty)
    }

    @Test func stopsCarryTheirDayAndTimeFromTheDatedPlan() {
        let days = [
            LioPlanSummary.Day(number: 1, date: nil, items: [item("a", "故宫", "09:30"), item("b", "午饭", nil)]),
            LioPlanSummary.Day(number: 2, date: "2026-12-12", items: [item("c", "长城", "07:00:00")]),
        ]
        let stops = profile(plan(start: "2026-12-10", days: days)).stops
        #expect(stops == [
            .init(day: LioTripDay("2026-12-10")!, time: "09:30", nameZH: "故宫", nameEN: nil),
            .init(day: LioTripDay("2026-12-12")!, time: "07:00", nameZH: "长城", nameEN: nil),
        ])
    }

    @Test func anUndatedPlanFollowsTheTripsArrivalDayAndWithoutOneHasNoStops() {
        let days = [LioPlanSummary.Day(number: 2, date: nil, items: [item("a", "故宫", "09:30")])]
        #expect(profile(plan(start: nil, days: days), arrival: "2026-12-10").stops.map(\.day) == [LioTripDay("2026-12-11")!])
        #expect(profile(plan(start: nil, days: days)).stops.isEmpty)
    }

    @Test func tripHomesOnwardAnswerIsCarried() {
        #expect(profile(plan(start: nil, days: []), arrival: "2026-12-10").onwardToThirdCountry)
    }
}
