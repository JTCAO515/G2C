import Foundation
import Testing
@testable import CJLioUser

/// #2954: what "Not this kind again" would cancel of the traveler's own, a hand-set reminder against a sync running
/// at the same time, and the visa-free countdown kept by the trip home's refresh.
@MainActor
struct LioReminderFollowupTests {
    private let scope = LioAttractionReminderScope(account: "6F1B0C52-4F2E-4C58-9E57-0C1B8E6A7D01")
    /// 2026-12-08, 08:00 Beijing time.
    private var now: Date {
        LioAttractionBookingRule.calendar.date(bySettingHour: 8, minute: 0, second: 0,
                                               of: LioAttractionBookingRule.day("2026-12-08")!)!
    }
    private var bookingID: String { scope.prefix + "beijing.palace-museum.2026-12-19" }
    private var closedID: String { scope.prefix + "closed-beijing.palace-museum.2026-12-15" }

    private func defaults() -> UserDefaults {
        let name = "g2c.reminder-followup.\(UUID().uuidString)"
        let defaults = UserDefaults(suiteName: name)!
        defaults.removePersistentDomain(forName: name)
        return defaults
    }

    private func card(_ kind: String) throws -> LioReminderTrigger {
        try #require(LioReminderTrigger(record: LioServerReminderTests.record(kind: kind)))
    }

    @Test func onlyTheTravelersOwnRemindersOfThatKindAreCounted() async throws {
        let store = defaults()
        let other = scope.prefix + "beijing.palace-museum.2026-12-20"
        let center = SharedFakeNotificationCenter(pending: [bookingID, other, closedID, scope.prefix + "go-x"])
        let board = LioReminderBoard(defaults: store, center: center)
        // `other` was set from the server's record, so turning the kind off is not taking away the traveler's work.
        LioServerReminderLedger(defaults: store, scope: scope).save([other: "k1", closedID: "k2"])
        #expect(await board.handSet(try card("booking_release"), scope: scope) == 1)
        #expect(await board.handSet(try card("closed_day"), scope: scope) == 1, "the one chosen with Remind me")
        #expect(await LioReminderBoard(defaults: defaults(), center: SharedFakeNotificationCenter())
            .handSet(try card("booking_release"), scope: scope) == 0, "nothing set: no question")
    }

    @Test func theConfirmationNamesHowMany() {
        #expect(LioReminderCardWords.muteMessage(1, language: .english) == "This also cancels 1 reminder you set. You can turn this kind back on in Reminders; cancelled reminders need to be set again.")
        #expect(LioReminderCardWords.muteMessage(2, language: .english) == "This also cancels 2 reminders you set. You can turn this kind back on in Reminders; cancelled reminders need to be set again.")
        #expect(LioReminderCardWords.muteMessage(2, language: .chinese) == "会一起取消你设的 2 条提醒。之后可以在「提醒」设置里重新打开，已取消的需要重新设置。")
    }

    /// A centre whose removal of one identifier is slow: a sync stopped between reading the ledger and saving it.
    private final class SlowRemoval: LioAttractionReminderCenter, @unchecked Sendable {
        let inner: SharedFakeNotificationCenter
        let slow: String
        init(_ inner: SharedFakeNotificationCenter, slow: String) { (self.inner, self.slow) = (inner, slow) }
        func requestAuthorization() async -> Bool { true }
        func add(_ request: LioAttractionReminder.Request) async throws { try await inner.add(request) }
        func pendingIDs() async -> Set<String> { await inner.pendingIDs() }
        func remove(_ id: String) async {
            if id == slow { try? await Task.sleep(for: .milliseconds(150)) }
            await inner.remove(id)
        }
    }

    @Test func aReminderSetByHandWhileASyncRunsStaysTheTravelers() async throws {
        let store = defaults()
        let stale = scope.prefix + "go-stale"
        let center = SlowRemoval(SharedFakeNotificationCenter(pending: [bookingID, stale]), slow: stale)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        ledger.save([bookingID: "k"])
        let scope = scope, now = now
        var notifying = LioReminderSettings(LioReminderOptions())
        notifying.set(.bookingRelease, .inAppAndNotify) // the sync keeps the server's booking notifications
        let settings = notifying
        let sync = LioReminderSync(center: center, scope: scope, defaults: store)
        let running = Task { @MainActor in
            await LioReminderSyncLine.run {
                try? await sync.apply(settings: settings, profile: LioTravelProfile(),
                                      rules: nil, now: now, language: .english)
            }
        }
        try await Task.sleep(for: .milliseconds(40))
        let request = LioAttractionReminder.Request(id: bookingID, fire: now.addingTimeInterval(86_400), title: "t", body: "b")
        let outcome = try await LioAttractionReminderScheduler(center: center, scope: scope, defaults: store).schedule(request)
        _ = await running.value
        #expect(outcome == .scheduled)
        #expect(ledger.load()[bookingID] == nil, "the sync did not write it back as the server's")
    }

    /// The #2949 review's first blocker, end to end: the account has its own passport country (the old device-wide
    /// key empty), the countdown is waiting, and the trip home's refresh keeps it.
    @Test func theTripHomesRefreshKeepsTheVisaFreeCountdown() async throws {
        let store = defaults()
        var settings = LioReminderSettings(LioReminderOptions())
        settings.set(.visaStay, .inAppAndNotify)
        LioReminderSettingsStore(defaults: store, scope: scope).save(settings)
        var stored = LioTravelProfile()
        stored.arrival = LioTripDay(date: LioAttractionBookingRule.day("2026-12-05")!)
        stored.stayDays = 30
        stored.currentTrip = .init(id: "trip-1", version: 1, fromServer: true)
        let kept = stored
        let profile = LioReminderProfile.read(LioToolServices().with(LioTravelProfileSource { _ in kept }), nationality: "DE")
        let rules = try LioArrivalRules.bundled()
        let stay = try #require(LioReminderPlanner.stay(profile: profile, rules: rules, today: LioArrivalDay(date: now)))
        let waiting = LioReminderPlanner.stayRequests(stay, now: now, language: .english, scope: scope).map(\.id)
        try #require(!waiting.isEmpty)
        let old = scope.prefix + "stay-1.2000-01-01"
        let center = SharedFakeNotificationCenter(pending: Set(waiting + [old]))
        let client = LioTripReminderClient(baseURL: URL(string: "https://api-beta.go2china.space")!, isCurrent: { true },
                                           bearer: { "t" }) { request in
            (Data(), HTTPURLResponse(url: request.url!, statusCode: 404, httpVersion: nil, headerFields: nil)!)
        }
        await LioReminderBoard(defaults: store, center: center)
            .refresh(client: client, scope: scope, profile: profile, language: .english, now: now, rules: rules)
        #expect(!center.pending.contains(old), "the refresh did sync: a countdown for another date went")
        #expect(Set(waiting).isSubset(of: center.pending))
    }
}

/// #2852: a `weather_alert` record (A-4 #2848) is a card with the official words, its level written out, and no
/// notification.
@MainActor
struct LioReminderWeatherTests {
    private let scope = LioAttractionReminderScope(account: "6F1B0C52-4F2E-4C58-9E57-0C1B8E6A7D01")
    private var now: Date { LioAttractionBookingRule.day("2026-12-10")! }

    private func warning(headline: String = "北京市气象台发布暴雨黄色预警信号") throws -> LioReminderTrigger {
        var record = LioServerReminderTests.record(kind: "weather_alert", key: "1003@39.9,116.3", day: "2026-12-11",
                                                   fire: nil, proposal: ["review_change", "dismiss", "mute_kind"])
        record["facts"] = ["event": "rainstorm", "color": "yellow", "headline": headline]
        record["sources"] = [["title": "北京市气象台", "url": "https://www.qweather.com/", "checked_at": "2026-12-10"]]
        return try #require(LioReminderTrigger(record: record))
    }

    @Test func theWarningIsWordedWithItsLevelAndSource() throws {
        let trigger = try warning()
        let words = LioReminderCardWords(trigger: trigger, language: .chinese, now: now)
        #expect(words.title == "黄色暴雨预警 · 12月11日")
        #expect(words.detail.contains("北京市气象台发布暴雨黄色预警信号") && words.detail.contains("北京市气象台发布（经和风天气）。出发前请再看一眼最新预警。"))
        let english = LioReminderCardWords(trigger: trigger, language: .english, now: now)
        #expect(english.title == "Yellow rainstorm warning · 11 Dec")
        #expect(english.detail.contains("via QWeather"))
        let draft = try #require(trigger.weather).draft(day: trigger.day, language: .chinese)
        #expect(draft.contains("12月11日") && draft.contains("暴雨黄色预警信号"))
    }

    @Test func theWarningShowsAsACardSetsNoNotificationAndGoesWhenTheKindIsOff() async throws {
        let defaults = UserDefaults(suiteName: "g2c.reminder-weather.\(UUID().uuidString)")!
        let center = SharedFakeNotificationCenter()
        let record = try warning()
        let tripID = try #require(record.tripID)
        let body = try JSONSerialization.data(withJSONObject: [
            "version": "TRIP-REMINDERS.1", "request_id": "r", "trip_id": tripID, "trip_version": 1,
            "triggers": [record.jsonObject()],
        ])
        let client = LioTripReminderClient(baseURL: URL(string: "https://api-beta.go2china.space")!, isCurrent: { true },
                                           bearer: { "t" }) { request in
            (body, HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!)
        }
        var profile = LioTravelProfile()
        profile.currentTrip = .init(id: tripID, version: 1, fromServer: true)
        let board = LioReminderBoard(defaults: defaults, center: center)
        await board.refresh(client: client, scope: scope, profile: profile, language: .chinese, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        #expect(card.reminderKind == .weatherAlert)
        #expect(center.pending.isEmpty, "a warning is a card only")
        await board.mute(card, scope: scope, language: .chinese, now: now)
        #expect(board.cards(scope: scope, now: now).isEmpty)
    }

    /// "Got it" on a yellow warning does not hide it once it turns red; a record without a headline is no card.
    @Test func gotItIsPerLevelAndAWarningWithoutAHeadlineIsNoCard() throws {
        let yellow = try warning()
        var red = LioServerReminderTests.record(kind: "weather_alert", key: "1003@39.9,116.3", day: "2026-12-11",
                                                fire: nil, proposal: ["review_change", "dismiss", "mute_kind"])
        red["facts"] = ["event": "rainstorm", "color": "red", "headline": "红色预警"]
        let redTrigger = try #require(LioReminderTrigger(record: red))
        #expect(yellow.dedupeKey == redTrigger.dedupeKey && yellow.dismissKey != redTrigger.dismissKey)
        let defaults = UserDefaults(suiteName: "g2c.reminder-weather.\(UUID().uuidString)")!
        let choices = LioReminderCardChoices(defaults: defaults, scope: scope)
        choices.dismiss(yellow.dismissKey)
        choices.dropPast(before: "2026-12-11")
        #expect(choices.dismissed.contains(yellow.dismissKey), "today's stays")
        choices.dropPast(before: "2026-12-12")
        #expect(choices.dismissed.isEmpty, "yesterday's goes")
        var empty = red
        empty["facts"] = ["event": "rainstorm", "color": "red"]
        #expect(try #require(LioReminderTrigger(record: empty)).weather == nil)
    }

    @Test func theBadgeWritesTheLevel() throws {
        let warning = try #require(try warning().weather)
        #expect(warning.badge(.chinese) == "黄色预警")
        #expect(warning.badge(.english) == "Yellow warning")
    }
}
