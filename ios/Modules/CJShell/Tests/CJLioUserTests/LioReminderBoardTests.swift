import Foundation
import Testing
@testable import CJLioUser

/// A-8 (#2852) part 3b: the home's reminder board — when the server's records are read, the cards and their buttons,
/// a notification opened, and nothing asked while `G2CRemindersEnabled` is off (reminders 787).
@MainActor
struct LioReminderBoardTests {
    private let account = "6F1B0C52-4F2E-4C58-9E57-0C1B8E6A7D01"
    private var scope: LioAttractionReminderScope { .init(account: account) }
    private let calendar = LioAttractionBookingRule.calendar
    /// 08:00 Beijing time on 2026-12-08.
    private var now: Date { calendar.date(bySettingHour: 8, minute: 0, second: 0, of: LioAttractionBookingRule.day("2026-12-08")!)! }

    private func defaults() -> UserDefaults {
        let name = "g2c.reminder-board.\(UUID().uuidString)"
        let defaults = UserDefaults(suiteName: name)!
        defaults.removePersistentDomain(forName: name)
        return defaults
    }

    private final class Exchanges {
        var requests: [URLRequest] = []
        var body = Data()
        var status = 200
    }

    private func client(_ exchanges: Exchanges) -> LioTripReminderClient {
        LioTripReminderClient(baseURL: URL(string: "https://api-beta.go2china.space")!, isCurrent: { true },
                              bearer: { "t" }) { request in
            exchanges.requests.append(request)
            return (exchanges.body, HTTPURLResponse(url: request.url!, statusCode: exchanges.status, httpVersion: nil,
                                                    headerFields: nil)!)
        }
    }

    private func reply(_ records: [[String: Any]], trip: String = "trip-1") -> Data {
        try! JSONSerialization.data(withJSONObject: ["version": "TRIP-REMINDERS.1", "request_id": "r", "trip_id": trip,
                                                    "trip_version": 3, "triggers": records])
    }

    private func profile(trip: String = "trip-1", version: Int64 = 3, fromServer: Bool = true) -> LioTravelProfile {
        var profile = LioTravelProfile()
        profile.currentTrip = .init(id: trip, version: version, fromServer: fromServer)
        return profile
    }

    private let closed = LioServerReminderTests.record(kind: "closed_day", day: "2026-12-15",
                                                       fire: "2026-12-14T18:00:00+08:00")
    private let booking = LioServerReminderTests.record()

    // MARK: - Off

    @Test func withTheSwitchOffNothingAsksTheRoute() async {
        let exchanges = Exchanges()
        #expect(!LioReminderFeature.enabled(infoValue: "NO"))
        #expect(!LioReminderFeature.enabled(infoValue: nil))
        #expect(LioReminderFeature.enabled(infoValue: "YES"))
        // What the host does: off, no client; the home then gives the pages no board and mounts no refresh.
        let gated = LioTripReminderClient.gated(enabled: false, allowsBeta: true) { client(exchanges) }
        #expect(gated == nil)
        #expect(LioReminderBoard.shown(LioReminderBoard(defaults: defaults()), client: gated) == nil)
        #expect(LioTripReminderClient.gated(enabled: true, allowsBeta: false) { client(exchanges) } == nil)
        #expect(exchanges.requests.isEmpty, "no request is made while the switch is off")
        #expect(LioTripReminderClient.gated(enabled: true, allowsBeta: true) { client(exchanges) } != nil)
    }

    // MARK: - When it reads

    @Test func itReadsTheServersTripAtMostEveryHalfHourAndAtOnceWhenTheTripChanges() async {
        let exchanges = Exchanges()
        exchanges.body = reply([booking])
        let board = LioReminderBoard(defaults: defaults(), center: SharedFakeNotificationCenter())
        let client = client(exchanges)
        await board.refresh(client: client, scope: scope, profile: profile(), language: .chinese, now: now, rules: nil)
        #expect(exchanges.requests.count == 1)
        #expect(board.records.count == 1 && board.settled)
        // Back in the foreground ten minutes later: not yet.
        await board.refresh(client: client, scope: scope, profile: profile(), language: .chinese,
                            now: now.addingTimeInterval(600), rules: nil)
        #expect(exchanges.requests.count == 1)
        // The trip was edited: at once.
        await board.refresh(client: client, scope: scope, profile: profile(version: 4), language: .chinese,
                            now: now.addingTimeInterval(660), rules: nil)
        #expect(exchanges.requests.count == 2)
        // Half an hour on: again.
        await board.refresh(client: client, scope: scope, profile: profile(version: 4), language: .chinese,
                            now: now.addingTimeInterval(660 + 1800), rules: nil)
        #expect(exchanges.requests.count == 3)
    }

    @Test func aTripTheServerDoesNotKeepIsNotAskedFor() async {
        let exchanges = Exchanges()
        let board = LioReminderBoard(defaults: defaults(), center: SharedFakeNotificationCenter())
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(fromServer: false),
                            language: .chinese, now: now, rules: nil)
        await board.refresh(client: client(exchanges), scope: scope, profile: LioTravelProfile(), language: .chinese,
                            now: now, rules: nil)
        #expect(exchanges.requests.isEmpty)
        #expect(board.settled && board.cards(scope: scope, now: now).isEmpty)
    }

    @Test func anotherAccountStartsWithoutTheFirstOnesRecords() async {
        let exchanges = Exchanges()
        exchanges.body = reply([booking])
        let board = LioReminderBoard(defaults: defaults(), center: SharedFakeNotificationCenter())
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .chinese, now: now, rules: nil)
        exchanges.status = 503
        let other = LioAttractionReminderScope(account: "0B8E4D77-91A3-4E0C-8D62-3A5F7C19E2B4")
        await board.refresh(client: client(exchanges), scope: other, profile: profile(), language: .chinese, now: now, rules: nil)
        #expect(exchanges.requests.count == 2, "a new account is read at once")
        #expect(board.records.isEmpty, "the first account's records are not kept for the second")
    }

    @Test func aRouteSwitchedOffClearsTheRecordsAndAnOutageKeepsThem() async {
        let exchanges = Exchanges()
        exchanges.body = reply([booking])
        let board = LioReminderBoard(defaults: defaults(), center: SharedFakeNotificationCenter())
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .chinese, now: now, rules: nil)
        exchanges.status = 503
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(version: 4), language: .chinese,
                            now: now, rules: nil)
        #expect(board.records.count == 1, "503 keeps what was read")
        exchanges.status = 404
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(version: 5), language: .chinese,
                            now: now, rules: nil)
        #expect(board.records.isEmpty, "404: the server has reminders off")
    }

    // MARK: - Review of #2949

    /// B1: the sync's profile carries the account's passport country, as the Reminders page's does; without it the
    /// planner sees no visa-free stay and the sync takes the traveler's countdown away.
    @Test func theSyncProfileCarriesTheAccountsPassportCountry() {
        let stored = LioTravelProfile()
        let services = LioToolServices().with(LioTravelProfileSource { _ in stored })
        #expect(LioReminderProfile.read(services, nationality: "DE").nationality == "DE")
        #expect(LioReminderProfile.read(LioToolServices(), nationality: "FR").nationality == "FR")
    }

    /// B2: a read asked for while one runs is not dropped; it runs when the first ends, in the board's own task.
    @Test func aReadAskedForWhileOneRunsIsReadAfterIt() async throws {
        let exchanges = Exchanges()
        exchanges.body = reply([booking])
        let board = LioReminderBoard(defaults: defaults(), center: SharedFakeNotificationCenter())
        let slow = LioTripReminderClient(baseURL: URL(string: "https://api-beta.go2china.space")!, isCurrent: { true },
                                         bearer: { "t" }) { request in
            exchanges.requests.append(request)
            try await Task.sleep(for: .milliseconds(100))
            return (exchanges.body, HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!)
        }
        board.request(.init(client: slow, scope: scope, profile: profile(), language: .chinese))
        for _ in 0..<200 where exchanges.requests.isEmpty { try await Task.sleep(for: .milliseconds(5)) }
        #expect(exchanges.requests.count == 1 && !board.settled, "the first read is running")
        board.request(.init(client: slow, scope: scope, profile: profile(version: 4), language: .chinese))
        for _ in 0..<200 where exchanges.requests.count < 2 { try await Task.sleep(for: .milliseconds(10)) }
        #expect(exchanges.requests.count == 2, "the trip changed while the first read ran: it is read again")
        #expect(board.settled && board.records.count == 1)
    }

    /// Signed out while a read ran: nothing from it is shown or synced, so the last account's notifications, which
    /// signing out took away, are not set again.
    @Test func aReadThatEndsAfterSigningOutChangesNothing() async {
        var signedIn = true
        let center = SharedFakeNotificationCenter()
        let board = LioReminderBoard(defaults: defaults(), center: center)
        let client = LioTripReminderClient(baseURL: URL(string: "https://api-beta.go2china.space")!,
                                           isCurrent: { signedIn }, bearer: { "t" }) { request in
            signedIn = false
            return (self.reply([self.booking]),
                    HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!)
        }
        await board.refresh(client: client, scope: scope, profile: profile(), language: .chinese, now: now, rules: nil)
        #expect(board.records.isEmpty && !board.settled)
        #expect(center.pending.isEmpty)
    }

    // MARK: - Cards

    @Test func theCardsLeaveOutWhatIsPutAwayTurnedOffOrOver() async {
        let store = defaults()
        let exchanges = Exchanges()
        exchanges.body = reply([booking, closed])
        let center = SharedFakeNotificationCenter()
        let board = LioReminderBoard(defaults: store, center: center)
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .chinese, now: now, rules: nil)
        #expect(board.cards(scope: scope, now: now).map(\.dedupeKey).sorted()
                == ["booking_release:beijing.palace-museum:2026-12-19", "closed_day:beijing.palace-museum:2026-12-15"])
        let closedCard = try! #require(board.cards(scope: scope, now: now).first { $0.reminderKind == .closedDay })
        board.dismiss(closedCard, scope: scope)
        #expect(board.cards(scope: scope, now: now).map(\.reminderKind) == [.bookingRelease])
        let bookingCard = board.cards(scope: scope, now: now)[0]
        await board.mute(bookingCard, scope: scope, language: .chinese, now: now)
        #expect(board.cards(scope: scope, now: now).isEmpty)
        #expect(LioReminderSettingsStore(defaults: store, scope: scope).load().level(.bookingRelease) == .off)
        // After the visit day nothing is left to show.
        let fresh = LioReminderBoard(defaults: defaults(), center: center)
        await fresh.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .chinese, now: now, rules: nil)
        #expect(fresh.cards(scope: scope, now: calendar.date(byAdding: .day, value: 20, to: now)!).isEmpty)
    }

    @Test func remindMeOnAClosedDaySetsItsNotification() async throws {
        let store = defaults()
        let exchanges = Exchanges()
        exchanges.body = reply([closed])
        let center = SharedFakeNotificationCenter()
        let board = LioReminderBoard(defaults: store, center: center)
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .chinese, now: now, rules: nil)
        #expect(center.pending.isEmpty, "a card only, until the traveler asks")
        let card = try #require(board.cards(scope: scope, now: now).first)
        #expect(await board.remind(card, scope: scope, language: .chinese, now: now) == .set)
        let id = scope.prefix + "closed-beijing.palace-museum.2026-12-15"
        #expect(center.pending == [id])
        #expect(await board.isSet(card, scope: scope))
        // Without permission it says so.
        let refused = LioReminderBoard(defaults: defaults(), center: SharedFakeNotificationCenter(granted: false))
        await refused.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .chinese, now: now, rules: nil)
        let other = try #require(refused.cards(scope: scope, now: now).first)
        #expect(await refused.remind(other, scope: scope, language: .chinese, now: now) == .notAllowed)
    }

    @Test func aClosedDayReminderGoesWhenItsKindIsTurnedOffWithoutANewRead() async throws {
        // A-1 §4: the settings page syncs with what was read last (`.keep`); turning closed days off still takes it away.
        let store = defaults()
        let center = SharedFakeNotificationCenter()
        let sync = LioReminderSync(center: center, scope: scope, defaults: store)
        let records = [LioReminderTrigger(record: closed)].compactMap { $0 }
        LioReminderCardChoices(defaults: store, scope: scope).chooseReminder("closed_day:beijing.palace-museum:2026-12-15")
        _ = try await sync.apply(settings: .init(levels: [:]), profile: .init(), rules: nil, now: now, language: .chinese,
                                 server: .records(records))
        #expect(center.pending.count == 1)
        _ = try await sync.apply(settings: .init(levels: [.closedDay: .off]), profile: .init(), rules: nil, now: now,
                                 language: .chinese, server: .keep)
        #expect(center.pending.isEmpty)
    }

    // MARK: - Opening a notification

    @Test func onlyGo2ChinasNotificationsWaitForTheHome() {
        let route = LioReminderRoute()
        route.open("com.other.app.reminder")
        #expect(route.pending == nil)
        let id = scope.prefix + "closed-beijing.palace-museum.2026-12-15"
        route.open(id)
        #expect(route.pending == id)
        #expect(route.take() == id)
        #expect(route.pending == nil)
    }

    @Test func aNotificationFindsItsCard() async throws {
        let exchanges = Exchanges()
        exchanges.body = reply([booking, closed])
        let board = LioReminderBoard(defaults: defaults(), center: SharedFakeNotificationCenter())
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .chinese, now: now, rules: nil)
        let card = try #require(board.card(for: scope.prefix + "closed-beijing.palace-museum.2026-12-15", scope: scope, now: now))
        #expect(card.reminderKind == .closedDay)
        #expect(board.card(for: scope.prefix + "beijing.palace-museum.2026-12-19", scope: scope, now: now)?.reminderKind
                == .bookingRelease)
        #expect(board.card(for: scope.prefix + "leave-somewhere", scope: scope, now: now) == nil)
    }

    // MARK: - Words

    @Test func cardTimesAreBeijingTimeWithThePhonesBesideThemElsewhere() throws {
        let opens = try #require(LioReminderTrigger(record: booking)?.opensAt)
        let shanghai = LioReminderCardWords.time(opens, language: .chinese, local: TimeZone(identifier: "Asia/Shanghai")!)
        #expect(shanghai.contains("北京时间") && shanghai.contains("20:00") && !shanghai.contains("你那里"))
        let london = LioReminderCardWords.time(opens, language: .english, local: TimeZone(identifier: "Europe/London")!)
        #expect(london.contains("20:00 Beijing time") && london.contains("12:00 where you are"))
        let words = LioReminderCardWords(trigger: try #require(LioReminderTrigger(record: closed)), language: .chinese, now: now)
        #expect(words.title.contains("闭馆"))
    }
}

#if canImport(UserNotifications)
import UserNotifications

/// Reminders 796: a tapped notification's completion ran off the main thread and UIKit aborted a cold start.
struct LioReminderTapCompletionTests {
    private final class Calls: @unchecked Sendable {
        private let lock = NSLock()
        private var threads: [Bool] = []
        func record() { lock.withLock { threads.append(Thread.isMainThread) } }
        var all: [Bool] { lock.withLock { threads } }
    }

    @Test(arguments: [true, false])
    func theCompletionRunsOnceOnTheMainThread(fromMain: Bool) async {
        let calls = Calls()
        let route = await MainActor.run { LioReminderRoute() }
        let id = LioAttractionReminderScope(account: "a").prefix + "closed-beijing.palace-museum.2026-12-15"
        await withCheckedContinuation { (finished: CheckedContinuation<Void, Never>) in
            let call = {
                LioReminderPresentation.opened(id, action: UNNotificationDefaultActionIdentifier, route: { route }) {
                    calls.record()
                    finished.resume()
                }
            }
            if fromMain { DispatchQueue.main.async(execute: call) } else { DispatchQueue.global(qos: .userInitiated).async(execute: call) }
        }
        #expect(calls.all == [true], "once, on the main thread")
        #expect(await MainActor.run { route.pending } == id)
    }

    @Test func anotherAppsTapStillCompletesAndOpensNothing() async {
        let calls = Calls()
        let route = await MainActor.run { LioReminderRoute() }
        await withCheckedContinuation { (finished: CheckedContinuation<Void, Never>) in
            DispatchQueue.global().async {
                LioReminderPresentation.opened("com.other.reminder", action: UNNotificationDefaultActionIdentifier,
                                               route: { route }) { calls.record(); finished.resume() }
            }
        }
        #expect(calls.all == [true])
        #expect(await MainActor.run { route.pending } == nil)
    }
}
#endif
