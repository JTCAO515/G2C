import Foundation
import Testing
@testable import CJLioUser

/// A-8 (#2852): every reminder kind has three levels; one sync and one budget for all local notifications.
struct LioReminderSettingsTests {
    private let calendar = LioAttractionBookingRule.calendar
    private var scopeA: LioAttractionReminderScope { .init(account: "6F1B0C52-4F2E-4C58-9E57-0C1B8E6A7D01") }
    private var scopeB: LioAttractionReminderScope { .init(account: "0B8E4D77-91A3-4E0C-8D62-3A5F7C19E2B4") }
    /// 08:00 Beijing time on 2026-12-07.
    private var now: Date { calendar.date(bySettingHour: 8, minute: 0, second: 0, of: LioAttractionBookingRule.day("2026-12-07")!)! }

    private func defaults() -> UserDefaults {
        let name = "g2c.reminders.settings.\(UUID().uuidString)"
        let defaults = UserDefaults(suiteName: name)!
        defaults.removePersistentDomain(forName: name)
        return defaults
    }

    private func profile(stops: Int) -> LioTravelProfile {
        var profile = LioTravelProfile()
        profile.stops = (0..<stops).map { n in
            .init(day: LioTripDay("2026-12-08")!.adding(days: n / 10), time: String(format: "%02d:00", 8 + n % 10), nameZH: "第\(n)站", nameEN: nil)
        }
        return profile
    }

    private func request(_ id: String, _ minutes: Double) -> LioAttractionReminder.Request {
        .init(id: id, fire: now.addingTimeInterval(minutes * 60), title: "t", body: "b")
    }

    // MARK: - Levels

    @Test func theKindsAreTheA1TableWithItsDefaults() {
        #expect(LioReminderKind.allCases.map(\.key) == ["booking_release", "closed_day", "last_service", "weather_alert",
                                                        "visa_stay", "flight_change", "train_check", "leave"])
        let settings = LioReminderSettings()
        for kind in [LioReminderKind.bookingRelease, .closedDay, .lastService, .weatherAlert, .visaStay] {
            #expect(settings.level(kind) == .inApp, "\(kind.key)")
        }
        for kind in [LioReminderKind.flightChange, .trainCheck, .leave] { #expect(settings.level(kind) == .off, "\(kind.key)") }
        #expect(settings.isDefault)
        #expect(settings.mutedKinds == [.flightChange, .trainCheck, .leave])
    }

    @Test func weatherAndFlightsHaveNoNotificationLevel() {
        var settings = LioReminderSettings()
        settings.set(.weatherAlert, .inAppAndNotify)
        settings.set(.flightChange, .inAppAndNotify)
        #expect(settings.level(.weatherAlert) == .inApp)
        #expect(settings.level(.flightChange) == .inApp)
        #expect(LioReminderKind.weatherAlert.levels == [.off, .inApp])
        #expect(LioReminderKind.leave.levels == [.off, .inApp, .inAppAndNotify])
        #expect(!settings.notifies(.weatherAlert))
    }

    @Test func theCapsAreTheA1TableAndLeaveRoomUnder64() {
        let caps = Dictionary(uniqueKeysWithValues: LioReminderKind.allCases.map { ($0, $0.notificationCap) })
        #expect(caps == [.visaStay: 2, .closedDay: 6, .lastService: 7, .bookingRelease: 20, .trainCheck: 4, .leave: 20,
                         .weatherAlert: 0, .flightChange: 0])
        #expect(caps.values.reduce(0, +) == LioReminderBudget.totalCap)
        #expect(LioReminderBudget.totalCap <= 64 - 5)
        #expect(LioReminderKind.keepOrder == [.visaStay, .closedDay, .lastService, .bookingRelease, .trainCheck, .leave])
        #expect(LioReminderPlanner.maximumLeaveReminders == LioReminderKind.leave.notificationCap)
    }

    // MARK: - Store and migration

    @Test func theOldSwitchesBecomeLevels() {
        let store = defaults()
        LioReminderOptionsStore(defaults: store, scope: scopeA).save(.init(leave: true, stay: true, leadMinutes: 90))
        let settings = LioReminderSettingsStore(defaults: store, scope: scopeA).load()
        #expect(settings.level(.leave) == .inAppAndNotify)
        #expect(settings.level(.visaStay) == .inAppAndNotify)
        #expect(settings.leadMinutes == 90)
        #expect(settings.level(.bookingRelease) == .inApp, "untouched kinds keep their defaults")
        // Old switches off: the defaults, leave off and the stay countdown in the app only.
        LioReminderOptionsStore(defaults: store, scope: scopeB).save(.init())
        #expect(LioReminderSettingsStore(defaults: store, scope: scopeB).load() == LioReminderSettings())
    }

    @Test func levelsAreKeptPerAccountAndTheOldSwitchesFollow() {
        let store = defaults()
        let a = LioReminderSettingsStore(defaults: store, scope: scopeA)
        var settings = LioReminderSettings()
        settings.set(.closedDay, .off)
        settings.set(.leave, .inAppAndNotify)
        settings.set(.visaStay, .inApp)
        settings.leadMinutes = 30
        a.save(settings)
        #expect(a.load() == settings)
        #expect(LioReminderSettingsStore(defaults: store, scope: scopeB).load() == LioReminderSettings())
        // A build from before A-8 reads the old switches: they say what the levels say.
        #expect(LioReminderOptionsStore(defaults: store, scope: scopeA).load() == .init(leave: true, stay: false, leadMinutes: 30))
        // A level saved once wins over the old switches from then on.
        LioReminderOptionsStore(defaults: store, scope: scopeA).save(.init(leave: false, stay: true))
        #expect(a.load().level(.closedDay) == .off)
        #expect(a.load().level(.leave) == .inAppAndNotify)
    }

    // MARK: - Budget

    @Test func eachKindStaysWithinItsCapEarliestFirst() {
        let leave = (0..<25).map { (LioReminderKind.leave, request("go-\($0)", Double(100 - $0))) }
        let kept = LioReminderBudget.allocate(leave)
        #expect(kept.count == 20)
        #expect(kept.first?.id == "go-24", "the earliest fires first")
        #expect(!kept.map(\.id).contains("go-0"), "the latest ones are left out")
    }

    @Test func overTheTotalTheKeepOrderDecides() {
        let held: [LioReminderKind: Int] = [.bookingRelease: 20]
        var wanted = (0..<20).map { (LioReminderKind.leave, request("go-\($0)", Double($0))) }
        wanted += (0..<6).map { (LioReminderKind.closedDay, request("closed-\($0)", 1000 + Double($0))) }
        wanted += (0..<7).map { (LioReminderKind.lastService, request("last-\($0)", 2000 + Double($0))) }
        wanted += [(LioReminderKind.visaStay, request("stay-3", 5000)), (LioReminderKind.visaStay, request("stay-1", 6000))]
        wanted += (0..<4).map { (LioReminderKind.trainCheck, request("train-\($0)", 3000 + Double($0))) }
        let kept = LioReminderBudget.allocate(wanted, held: held)
        #expect(kept.count == 59 - 20)
        let ids = kept.map(\.id)
        #expect(ids.prefix(2) == ["stay-3", "stay-1"], "visa-free stay first, whatever the time")
        #expect(ids.filter { $0.hasPrefix("go-") }.count == 59 - 20 - 2 - 6 - 7 - 4)
    }

    @Test func oneNotificationPerIdentifier() {
        let kept = LioReminderBudget.allocate([(.leave, request("same", 10)), (.leave, request("same", 20)), (.leave, request("other", 5))])
        #expect(kept.map(\.id) == ["other", "same"])
    }

    // MARK: - Sync

    @Test func aKindBelowTheThirdLevelSetsNoNotifications() async throws {
        let center = SharedFakeNotificationCenter()
        let engine = LioReminderSync(center: center, scope: scopeA)
        var settings = LioReminderSettings()
        settings.set(.leave, .inApp)
        #expect(try await engine.apply(settings: settings, profile: profile(stops: 3), rules: nil, now: now, language: .english)
                == .synced(leave: 0, stay: 0))
        #expect(center.pending.isEmpty)
        settings.set(.leave, .inAppAndNotify)
        #expect(try await engine.apply(settings: settings, profile: profile(stops: 3), rules: nil, now: now, language: .english)
                == .synced(leave: 3, stay: 0))
        settings.set(.leave, .off)
        _ = try await engine.apply(settings: settings, profile: profile(stops: 3), rules: nil, now: now, language: .english)
        #expect(center.pending.isEmpty)
    }

    @Test func handSetBookingRemindersCountAndGoOnlyWhenTheKindIsOff() async throws {
        let rule = try #require(LioAttractionBookingRule.all.first)
        let manual = (0..<5).map { scopeA.prefix + "\(rule.id).2026-12-\(String(format: "%02d", 20 + $0))" }
        let other = scopeB.prefix + "\(rule.id).2026-12-20"
        let legacy = LioAttractionReminderItem.prefix + "\(rule.id).2026-12-21"
        let center = SharedFakeNotificationCenter(pending: Set(manual + [other, legacy]))
        let engine = LioReminderSync(center: center, scope: scopeA)
        var settings = LioReminderSettings()
        settings.set(.leave, .inAppAndNotify)
        _ = try await engine.apply(settings: settings, profile: profile(stops: 40), rules: nil, now: now, language: .english)
        #expect(center.pending.isSuperset(of: Set(manual + [other, legacy])), "hand-set and other accounts' reminders stay")
        #expect(center.pending.filter { $0.contains(".go-") }.count == 20)

        settings.set(.bookingRelease, .off)
        _ = try await engine.apply(settings: settings, profile: profile(stops: 0), rules: nil, now: now, language: .english)
        #expect(center.pending == [other, legacy], "off takes this account's away; another account's and old ones stay")
    }

    @Test func closedDaysAreOwnedNowAndTheOtherKindsPrefixesAreNotYet() async throws {
        // A-1 §5: a sync removes what the engine owns and does not want. Closed days joined the sync with the server's
        // records (#2852 part 3): `closed-` is owned, and the closed-day reminder a card set is kept by the ledger of
        // server-set notifications. Train checks joined with their own rule (A-6 #2850; stop 6 approved, 总控 1068):
        // `train-` is owned too. Until last service is planned here, a notification a card set for it must survive
        // every sync.
        let closed = scopeA.prefix + LioReminderPlanner.closedKind + "beijing.palace-museum.2026-12-15"
        let ids = [LioReminderPlanner.lastKind + "2300.2026-12-08"].map { scopeA.prefix + $0 }
        let train = scopeA.prefix + LioReminderPlanner.trainKind + "G1.2026-12-08"
        #expect(LioReminderPlanner.owns(closed, scope: scopeA))
        for id in ids { #expect(!LioReminderPlanner.owns(id, scope: scopeA)) }
        #expect(LioReminderPlanner.owns(train, scope: scopeA))
        let name = "g2c.reminder-settings.\(UUID().uuidString)"
        let defaults = try #require(UserDefaults(suiteName: name))
        defer { defaults.removePersistentDomain(forName: name) }
        LioServerReminderLedger(defaults: defaults, scope: scopeA).save([closed: "closed_day:beijing.palace-museum:2026-12-15"])
        let center = SharedFakeNotificationCenter(pending: Set(ids + [closed, train]))
        var settings = LioReminderSettings()
        settings.set(.leave, .inAppAndNotify)
        _ = try await LioReminderSync(center: center, scope: scopeA, defaults: defaults)
            .apply(settings: settings, profile: profile(stops: 2), rules: nil, now: now, language: .english)
        #expect(center.pending.isSuperset(of: Set(ids + [closed])))
        // The train check: a card-only level takes its notification away; the third level sets it (18:00 the day
        // before, `LioTrainCheckBoardTests`).
        var withTrain = profile(stops: 2)
        withTrain.arrival = LioTripDay("2026-12-08")
        withTrain.arrivalNumber = "G1"
        var trainLevels = settings
        trainLevels.set(.trainCheck, .inApp)
        try await center.add(.init(id: train, fire: now.addingTimeInterval(3600), title: "", body: ""))
        _ = try await LioReminderSync(center: center, scope: scopeA, defaults: defaults)
            .apply(settings: trainLevels, profile: withTrain, rules: nil, now: now, language: .english)
        #expect(!center.pending.contains(train))
        trainLevels.set(.trainCheck, .inAppAndNotify)
        _ = try await LioReminderSync(center: center, scope: scopeA, defaults: defaults)
            .apply(settings: trainLevels, profile: withTrain, rules: nil, now: now, language: .english)
        #expect(center.pending.contains(train))
        // Not in the ledger, a closed-day notification is not one the sync set: it goes.
        LioServerReminderLedger(defaults: defaults, scope: scopeA).clear()
        _ = try await LioReminderSync(center: center, scope: scopeA, defaults: defaults)
            .apply(settings: settings, profile: profile(stops: 2), rules: nil, now: now, language: .english)
        #expect(!center.pending.contains(closed))
        #expect(center.pending.isSuperset(of: Set(ids)))
    }
}

extension LioReminderSettingsTests {
    @Test func aTransitStayNeverNotifies() {
        // A-1 §2, stop point 6 (reminders 539): transit is shown in the app only, migrated or chosen here.
        var settings = LioReminderSettings(LioReminderOptions(leave: false, stay: true))
        #expect(settings.notifiesStay(transit: false))
        #expect(!settings.notifiesStay(transit: true))
        settings.set(.visaStay, .inAppAndNotify)
        #expect(!settings.notifiesStay(transit: true))
        settings.set(.visaStay, .inApp)
        #expect(!settings.notifiesStay(transit: false))
    }

    @Test func everyKindAndLevelHasWordsInBothLanguages() {
        #expect(Set(LioReminderKind.pageOrder) == Set(LioReminderKind.allCases))
        #expect(LioReminderKind.pageOrder.count == LioReminderKind.allCases.count)
        for language in [LioLanguage.english, .chinese] {
            let names = LioReminderKind.allCases.map { $0.name(language) }
            #expect(Set(names).count == names.count)
            for kind in LioReminderKind.allCases { #expect(!kind.summary(language).isEmpty) }
            for level in LioReminderLevel.allCases { #expect(!level.name(language).isEmpty) }
        }
        #expect(LioReminderLevel.allCases.map(\.identifier) == ["off", "app", "notify"])
    }
}
