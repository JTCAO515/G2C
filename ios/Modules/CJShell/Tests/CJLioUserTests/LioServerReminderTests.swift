import Foundation
import Testing
@testable import CJLioUser

/// A-8 (#2852): the server's reminder records (TRIP-REMINDERS.1) read, scheduled through the one sync, reconciled by
/// `dedupe_key`, and forgotten with the account (A-1 §4, review 1–3).
struct LioServerReminderTests {
    private let account = "6F1B0C52-4F2E-4C58-9E57-0C1B8E6A7D01"
    private var scope: LioAttractionReminderScope { .init(account: account) }
    private let calendar = LioAttractionBookingRule.calendar
    /// 08:00 Beijing time on 2026-12-08.
    private var now: Date { calendar.date(bySettingHour: 8, minute: 0, second: 0, of: LioAttractionBookingRule.day("2026-12-08")!)! }

    private func defaults() -> UserDefaults {
        let name = "g2c.server-reminders.\(UUID().uuidString)"
        let defaults = UserDefaults(suiteName: name)!
        defaults.removePersistentDomain(forName: name)
        return defaults
    }

    static func record(kind: String = "booking_release", key: String = "beijing.palace-museum", day: String = "2026-12-19",
                       fire: String? = "2026-12-12T19:50:00+08:00", trip: String = "trip-1",
                       version: String = "REMINDER-TRIGGER.1", dedupe: String? = nil,
                       proposal: [String] = ["open_official", "set_reminder", "dismiss", "mute_kind"]) -> [String: Any] {
        [
            "version": version, "kind": kind,
            "subject": ["trip_id": trip, "item_id": "f", "key": key],
            "day": day, "fire_at": fire.map { $0 as Any } ?? NSNull(),
            "expires_at": "\(day)T23:59:59+08:00", "level": "notify",
            "facts": ["visit_day": day, "window_days": 7, "first_day": "2026-12-12", "opens_at": "2026-12-12T20:00:00+08:00"],
            "sources": [["title": "故宫博物院官方购票", "url": "https://ticket.dpm.org.cn/", "checked_at": "2026-12-07"]],
            "dedupe_key": dedupe ?? "\(kind):\(key):\(day)",
            "proposal": proposal,
        ]
    }

    private func triggers(_ records: [[String: Any]]) -> [LioReminderTrigger] { records.compactMap { LioReminderTrigger(record: $0) } }

    private func settings(_ levels: [LioReminderKind: LioReminderLevel]) -> LioReminderSettings { .init(levels: levels) }

    // MARK: - Reading

    @Test func aRecordIsReadWholeOrLeftOut() throws {
        let trigger = try #require(LioReminderTrigger(record: Self.record()))
        #expect(trigger.reminderKind == .bookingRelease)
        #expect(trigger.fireAt == LioReminderTrigger.time("2026-12-12T19:50:00+08:00"))
        #expect(trigger.opensAt == LioReminderTrigger.time("2026-12-12T20:00:00+08:00"))
        #expect(trigger.dedupeKey == "booking_release:beijing.palace-museum:2026-12-19")
        #expect(trigger.proposal == ["open_official", "set_reminder", "dismiss", "mute_kind"])
        #expect(trigger.sources.first?.url == "https://ticket.dpm.org.cn/")
        #expect(trigger.tripID == "trip-1")
        #expect(LioReminderTrigger(record: trigger.jsonObject()) == trigger, "the phone's own records read back")
        #expect(trigger.rule?.nameZH == "故宫博物院")
        #expect(LioReminderTrigger(record: Self.record(fire: nil))?.fireAt == nil, "a card only")
        #expect(LioReminderTrigger(record: Self.record(version: "REMINDER-TRIGGER.2")) == nil)
        #expect(LioReminderTrigger(record: Self.record(kind: "comet_sighting")) == nil)
        #expect(LioReminderTrigger(record: Self.record(dedupe: "booking_release:other:2026-12-19")) == nil)
        #expect(LioReminderTrigger(record: Self.record(day: "19 Dec")) == nil)
        #expect(LioReminderTrigger(record: Self.record(fire: "tomorrow")) == nil)
    }

    private func reply(version: Any = 3, trip: String = "trip-1", records: [[String: Any]] = [record()]) -> Data {
        try! JSONSerialization.data(withJSONObject: ["version": "TRIP-REMINDERS.1", "request_id": "r", "trip_id": trip,
                                                    "trip_version": version, "triggers": records])
    }

    @Test func aReplyKeepsOnlyThisTripsRecords() throws {
        let read = try #require(LioTripRemindersReply(reply(records: [Self.record(), Self.record(trip: "trip-2")]), tripID: "trip-1"))
        #expect(read.tripVersion == 3)
        #expect(read.triggers.count == 1)
        // Not this account's trip, or none: no version, no records.
        #expect(LioTripRemindersReply(reply(version: NSNull()), tripID: "trip-1")?.triggers == [])
        #expect(LioTripRemindersReply(reply(trip: "trip-2"), tripID: "trip-1") == nil)
        #expect(LioTripRemindersReply(reply(version: "3"), tripID: "trip-1") == nil)
    }

    @MainActor private final class Exchanges {
        var requests: [URLRequest] = []
        var status = 200
        var body = Data()
        var fails = false
    }

    @MainActor private func client(_ exchanges: Exchanges, token: String? = "t") -> LioTripReminderClient {
        LioTripReminderClient(baseURL: URL(string: "https://api-beta.go2china.space")!, isCurrent: { true },
                              bearer: { token }) { request in
            exchanges.requests.append(request)
            if exchanges.fails { throw URLError(.notConnectedToInternet) }
            return (exchanges.body, HTTPURLResponse(url: request.url!, statusCode: exchanges.status, httpVersion: nil,
                                                    headerFields: nil)!)
        }
    }

    @MainActor @Test func theRouteIsAskedForTheKindsThatAreOnOnly() async throws {
        let exchanges = Exchanges()
        exchanges.body = reply()
        let outcome = await client(exchanges).read(tripID: "trip-1", kinds: [.closedDay, .bookingRelease])
        guard case .read(let read) = outcome else { Issue.record("\(outcome)"); return }
        #expect(read.triggers.count == 1)
        let url = try #require(exchanges.requests.first?.url)
        let items = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems ?? []
        #expect(url.path == "/v1/trip-reminders")
        #expect(items.map(\.name) == ["trip_id", "kinds"], "each once")
        #expect(items.last?.value == "booking_release,closed_day")
        #expect(exchanges.requests.first?.value(forHTTPHeaderField: "Authorization") == "Bearer t")
        // Every kind off: nothing is sent.
        #expect(await client(exchanges).read(tripID: "trip-1", kinds: []) == .nothingEnabled)
        #expect(exchanges.requests.count == 1)
    }

    @MainActor @Test func eachAnswerMeansWhatTheContractSays() async {
        let exchanges = Exchanges()
        for (status, expected) in [(404, LioTripReminderClient.Outcome.off), (503, .keep), (401, .signInRequired),
                                   (400, .invalid), (500, .keep)] {
            exchanges.status = status
            #expect(await client(exchanges).read(tripID: "trip-1", kinds: [.bookingRelease]) == expected)
        }
        exchanges.status = 200
        exchanges.body = Data("{}".utf8)
        #expect(await client(exchanges).read(tripID: "trip-1", kinds: [.bookingRelease]) == .keep, "unreadable")
        exchanges.fails = true
        #expect(await client(exchanges).read(tripID: "trip-1", kinds: [.bookingRelease]) == .keep, "offline")
        #expect(await client(exchanges, token: nil).read(tripID: "trip-1", kinds: [.bookingRelease]) == .signInRequired)
    }

    // MARK: - Scheduling and reconciling

    private var bookingID: String { scope.prefix + "beijing.palace-museum.2026-12-19" }

    @Test func atTheThirdLevelABookingRecordIsSetAndRecorded() async throws {
        let center = SharedFakeNotificationCenter()
        let store = defaults()
        let sync = LioReminderSync(center: center, scope: scope, defaults: store)
        let on = settings([.bookingRelease: .inAppAndNotify])
        _ = try await sync.apply(settings: on, profile: .init(), rules: nil, now: now, language: .chinese,
                                 server: .records(triggers([Self.record()])))
        #expect(center.pending == [bookingID])
        #expect(LioServerReminderLedger(defaults: store, scope: scope).load()
                == [bookingID: "booking_release:beijing.palace-museum:2026-12-19"])
        // The trip home reads it as the same sight reminder a hand-set one is.
        #expect(LioAttractionReminderItem(id: bookingID)?.rule?.id == "beijing.palace-museum")

        // In the app only: a card, no notification; the one set before goes.
        _ = try await sync.apply(settings: settings([.bookingRelease: .inApp]), profile: .init(), rules: nil, now: now,
                                 language: .chinese, server: .records(triggers([Self.record()])))
        #expect(center.pending.isEmpty)
        #expect(LioServerReminderLedger(defaults: store, scope: scope).load().isEmpty)
    }

    @Test func aNewReadRemovesOnlyWhatItNoLongerCarries() async throws {
        let center = SharedFakeNotificationCenter()
        let store = defaults()
        let sync = LioReminderSync(center: center, scope: scope, defaults: store)
        let on = settings([.bookingRelease: .inAppAndNotify])
        let other = Self.record(key: "beijing.national-museum", fire: "2026-12-12T16:50:00+08:00")
        _ = try await sync.apply(settings: on, profile: .init(), rules: nil, now: now, language: .chinese,
                                 server: .records(triggers([Self.record(), other])))
        #expect(center.pending.count == 2)
        // The Palace Museum left the trip.
        _ = try await sync.apply(settings: on, profile: .init(), rules: nil, now: now, language: .chinese,
                                 server: .records(triggers([other])))
        #expect(center.pending == [scope.prefix + "beijing.national-museum.2026-12-19"])
        // A failed read keeps what is set and adds nothing.
        _ = try await sync.apply(settings: on, profile: .init(), rules: nil, now: now, language: .chinese, server: .keep)
        #expect(center.pending == [scope.prefix + "beijing.national-museum.2026-12-19"])
        // The server's switch off is "no records": what it set goes.
        _ = try await sync.apply(settings: on, profile: .init(), rules: nil, now: now, language: .chinese, server: .records([]))
        #expect(center.pending.isEmpty)
    }

    @Test func aReminderTheTravelerSetByHandIsTheirs() async throws {
        let store = defaults()
        let center = SharedFakeNotificationCenter(pending: [bookingID])
        let sync = LioReminderSync(center: center, scope: scope, defaults: store)
        let on = settings([.bookingRelease: .inAppAndNotify])
        // Waiting and not in the ledger: set on the booking page. The record asks for the same one: not recorded.
        _ = try await sync.apply(settings: on, profile: .init(), rules: nil, now: now, language: .chinese,
                                 server: .records(triggers([Self.record()])))
        #expect(LioServerReminderLedger(defaults: store, scope: scope).load().isEmpty)
        // So a read without it does not take it away.
        _ = try await sync.apply(settings: on, profile: .init(), rules: nil, now: now, language: .chinese, server: .records([]))
        #expect(center.pending == [bookingID])
    }

    @Test func settingOneByHandTakesItOutOfTheLedger() async throws {
        let store = defaults()
        let center = SharedFakeNotificationCenter()
        let sync = LioReminderSync(center: center, scope: scope, defaults: store)
        _ = try await sync.apply(settings: settings([.bookingRelease: .inAppAndNotify]), profile: .init(), rules: nil,
                                 now: now, language: .chinese, server: .records(triggers([Self.record()])))
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        let rule = try #require(LioAttractionBookingRule.all.first { $0.id == "beijing.palace-museum" })
        let visit = try #require(LioAttractionBookingRule.day("2026-12-19"))
        let request = try #require(scheduler.request(for: rule, visit: visit, now: now, language: .chinese))
        #expect(request.id == bookingID)
        _ = try await scheduler.schedule(request)
        #expect(LioServerReminderLedger(defaults: store, scope: scope).load().isEmpty)
        _ = try await sync.apply(settings: settings([.bookingRelease: .inAppAndNotify]), profile: .init(), rules: nil,
                                 now: now, language: .chinese, server: .records([]))
        #expect(center.pending == [bookingID], "the traveler's now")
    }

    @Test func aClosedDayIsSetOnlyAfterRemindMeAndKeptBySyncs() async throws {
        let store = defaults()
        let center = SharedFakeNotificationCenter()
        let sync = LioReminderSync(center: center, scope: scope, defaults: store)
        let closed = Self.record(kind: "closed_day", day: "2026-12-15", fire: "2026-12-14T18:00:00+08:00",
                                 proposal: ["open_official", "set_reminder", "dismiss", "mute_kind"])
        let inApp = settings([:])
        _ = try await sync.apply(settings: inApp, profile: .init(), rules: nil, now: now, language: .chinese,
                                 server: .records(triggers([closed])))
        #expect(center.pending.isEmpty, "a card only until the traveler asks")
        LioReminderCardChoices(defaults: store, scope: scope).chooseReminder("closed_day:beijing.palace-museum:2026-12-15")
        _ = try await sync.apply(settings: inApp, profile: .init(), rules: nil, now: now, language: .chinese,
                                 server: .records(triggers([closed])))
        let id = scope.prefix + "closed-beijing.palace-museum.2026-12-15"
        #expect(center.pending == [id])
        // The settings page syncs without the server's records: the closed-day reminder stays.
        _ = try await sync.apply(settings: inApp, profile: .init(), rules: nil, now: now, language: .chinese)
        #expect(center.pending == [id])
        // The kind turned off takes it away, read or not.
        _ = try await sync.apply(settings: settings([.closedDay: .off]), profile: .init(), rules: nil, now: now,
                                 language: .chinese, server: .records([]))
        #expect(center.pending.isEmpty)
        // Back on, what the traveler chose is still there.
        _ = try await sync.apply(settings: inApp, profile: .init(), rules: nil, now: now, language: .chinese,
                                 server: .records(triggers([closed])))
        #expect(center.pending == [id])
        // After the day, the choice is dropped.
        let after = calendar.date(byAdding: .day, value: 10, to: now)!
        _ = try await sync.apply(settings: inApp, profile: .init(), rules: nil, now: after, language: .chinese,
                                 server: .records([]))
        #expect(LioReminderCardChoices(defaults: store, scope: scope).remind.isEmpty)
    }

    @Test func theWordsFollowTheTripAsLastOpenedInBeijingTime() throws {
        let trigger = try #require(LioReminderTrigger(record: Self.record()))
        let planned = LioServerReminderPlanner.requests([trigger], settings: settings([.bookingRelease: .inAppAndNotify]),
                                                        remind: [], now: now, language: .chinese, scope: scope)
        let request = try #require(planned.first?.request)
        #expect(request.title == "故宫博物院 20:00 放票")
        #expect(request.body.hasPrefix("按你上次打开 App 时的行程"))
        #expect(request.body.contains("北京时间 20:00"))
        let english = LioServerReminderPlanner.requests([trigger], settings: settings([.bookingRelease: .inAppAndNotify]),
                                                        remind: [], now: now, language: .english, scope: scope)
        #expect(english.first?.request.body.contains("Beijing time") == true)
        // Past its time, or for a sight the phone does not know: nothing.
        let later = calendar.date(byAdding: .day, value: 5, to: now)!
        #expect(LioServerReminderPlanner.requests([trigger], settings: settings([.bookingRelease: .inAppAndNotify]),
                                                  remind: [], now: later, language: .chinese, scope: scope).isEmpty)
        let unknown = try #require(LioReminderTrigger(record: Self.record(key: "nowhere.museum")))
        #expect(LioServerReminderPlanner.requests([unknown], settings: settings([.bookingRelease: .inAppAndNotify]),
                                                  remind: [], now: now, language: .chinese, scope: scope).isEmpty)
    }

    @Test func signingOutForgetsTheLedgerAndTheChoices() async throws {
        let store = defaults()
        let center = SharedFakeNotificationCenter()
        let sync = LioReminderSync(center: center, scope: scope, defaults: store)
        _ = try await sync.apply(settings: settings([.bookingRelease: .inAppAndNotify]), profile: .init(), rules: nil,
                                 now: now, language: .chinese, server: .records(triggers([Self.record()])))
        LioReminderCardChoices(defaults: store, scope: scope).dismiss("closed_day:beijing.palace-museum:2026-12-15")
        try await LioAttractionReminderPurge.signOut(account: account, in: center, defaults: store)
        #expect(center.pending.isEmpty)
        #expect(LioServerReminderLedger(defaults: store, scope: scope).load().isEmpty)
        #expect(LioReminderCardChoices(defaults: store, scope: scope).dismissed.isEmpty)
    }

    // MARK: - When to read

    @Test func theRouteIsReadAtMostEveryHalfHourUnlessTheTripChanged() {
        var gate = LioReminderRefreshGate()
        #expect(gate.due(now: now, trip: "trip-1", version: 3))
        gate.read(at: now, trip: "trip-1", version: 3)
        #expect(!gate.due(now: now.addingTimeInterval(29 * 60), trip: "trip-1", version: 3))
        #expect(gate.due(now: now.addingTimeInterval(30 * 60), trip: "trip-1", version: 3))
        #expect(gate.due(now: now.addingTimeInterval(60), trip: "trip-1", version: 4), "the trip changed")
        #expect(gate.due(now: now.addingTimeInterval(60), trip: "trip-2", version: 3))
        gate.reset()
        #expect(gate.due(now: now.addingTimeInterval(60), trip: "trip-1", version: 3))
    }
}
