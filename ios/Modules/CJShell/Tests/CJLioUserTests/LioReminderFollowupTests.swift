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
        #expect(LioReminderCardWords.muteMessage(1, language: .english) == "This also cancels 1 reminder you set.")
        #expect(LioReminderCardWords.muteMessage(2, language: .english) == "This also cancels 2 reminders you set.")
        #expect(LioReminderCardWords.muteMessage(2, language: .chinese) == "会一起取消你设的 2 条提醒。")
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
