import Foundation
import Observation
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

    private func reply(_ records: [[String: Any]], trip: String = "trip-1", version: Int64 = 3) -> Data {
        try! JSONSerialization.data(withJSONObject: ["version": "TRIP-REMINDERS.1", "request_id": "r", "trip_id": trip,
                                                    "trip_version": version, "triggers": records])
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
        exchanges.body = reply([booking], version: 4)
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
            if exchanges.requests.count == 1 { try await Task.sleep(for: .milliseconds(100)) }
            else { exchanges.body = self.reply([self.booking], version: 4) }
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

// MARK: - A-3 / A-8 (#2852)

extension LioReminderBoardTests {
    private func service(_ day: String = "2026-12-14", verified: Bool = false,
                         key: String = "beijing.metro.line-1.last") -> [String: Any] {
        let subject = verified ? key : "a>b"
        var record = LioServerReminderTests.record(
            kind: "last_service", key: subject, day: day, fire: verified ? "\(day)T16:00:00+08:00" : nil,
            dedupe: "last_service:\(subject):\(day)" + (verified ? "" : ":unverified"),
            proposal: verified ? ["review_change", "set_reminder", "dismiss", "mute_kind"]
                               : ["review_change", "dismiss", "mute_kind"])
        record["level"] = "ask"
        record["facts"] = ["day": day, "line": NSNull(), "planned_departure": "22:30", "buffer_minutes": 20,
                           "last_departure": verified ? "22:40" as Any : NSNull()] as [String: Any]
        record["expires_at"] = "\(day)T22:30:00+08:00"
        record["sources"] = verified ? [["title": "北京地铁", "url": "https://www.bjsubway.com/", "checked_at": "2026-12-07"]] : []
        return record
    }

    @Test func unverifiedServiceIsACardOnlyAndMutingItLeavesOtherKindsOn() async throws {
        let store = defaults(), center = FakeReminderCenter(), exchanges = Exchanges()
        let settings = LioReminderSettingsStore(defaults: store, scope: scope)
        #expect(LioReminderKind.pageOrder.contains(.lastService))
        settings.save(.init(levels: [.lastService: .inAppAndNotify]))
        exchanges.body = reply([service(), closed])
        let board = LioReminderBoard(defaults: store, center: center)
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .chinese, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        #expect(card.reminderKind == .lastService && !card.offersReminder)
        #expect(LioServerReminderPlanner.identifier(card, scope: scope) == nil)
        let zh = LioReminderCardWords(trigger: card, language: .chinese)
        let en = LioReminderCardWords(trigger: card, language: .english)
        #expect(zh.title == "12月14日末班时间未确认" && zh.detail.contains("改打车"))
        #expect(en.title.contains("unverified") && en.detail.contains("taxi"))
        #expect(!(zh.title + zh.detail + en.title + en.detail).contains(":"))
        #expect(card.adjustmentDraft(.chinese)?.contains("提早出发") == true)
        #expect(await board.remind(card, scope: scope, language: .english, now: now) == .failed)
        #expect(exchanges.requests.first?.url?.query?.contains("last_service") == true)
        await board.mute(card, scope: scope, language: .english, now: now)
        #expect(settings.load().mutedKinds.contains(.lastService))
        exchanges.body = reply([service(), closed], version: 4)
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(version: 4), language: .english,
                            now: now, rules: nil)
        #expect(exchanges.requests.count == 2)
        #expect(exchanges.requests.last?.url?.query?.contains("last_service") == false)
        #expect(board.cards(scope: scope, now: now).map(\.reminderKind) == [.closedDay])
        #expect(await center.authorizationRequests == 0)
        #expect(await center.added.isEmpty)
    }

    @Test func malformedLastServicesCannotOfferNotifications() {
        var unverified = service()
        unverified["fire_at"] = "2026-12-14T16:00:00+08:00"
        unverified["proposal"] = ["set_reminder"]
        #expect(LioReminderTrigger(record: unverified) == nil)
        var verified = service(verified: true)
        verified["sources"] = []
        #expect(LioReminderTrigger(record: verified) == nil)
        verified = service(verified: true)
        verified["fire_at"] = "2026-12-14T17:00:00+08:00"
        #expect(LioReminderTrigger(record: verified) == nil)
        verified["fire_at"] = NSNull()
        verified["proposal"] = ["dismiss", "mute_kind", "review_change"]
        #expect(LioReminderTrigger(record: verified)?.offersReminder == false)
    }

    @Test func onlyATapSchedulesVerifiedServiceAndOffCancelsItEvenOffline() async throws {
        let store = defaults(), exchanges = Exchanges(), center = SharedFakeNotificationCenter()
        let settings = LioReminderSettingsStore(defaults: store, scope: scope)
        settings.save(.init(levels: [.lastService: .inAppAndNotify]))
        let board = LioReminderBoard(defaults: store, center: center)
        exchanges.body = reply([service(verified: true)])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        #expect(center.pending.isEmpty)
        #expect(LioReminderCardWords(trigger: card, language: .english).detail.contains("22:40 Beijing time"))
        #expect(await board.remind(card, scope: scope, language: .english, now: now) == .set)
        let id = try #require(center.pending.first)
        #expect(id.hasPrefix(scope.prefix + "last-") && LioReminderPlanner.owns(id, scope: scope))
        #expect(board.card(for: id, scope: scope, now: now) == card)
        #expect(await board.handSet(card, scope: scope) == 1)
        let sync = LioReminderSync(center: center, scope: scope, defaults: store)
        _ = try await sync.apply(settings: settings.load(), profile: .init(), rules: nil, now: now, language: .english)
        #expect(center.pending == [id])
        settings.save(.init(levels: [.lastService: .off]))
        _ = try await sync.apply(settings: settings.load(), profile: .init(), rules: nil, now: now, language: .english)
        #expect(center.pending.isEmpty && board.cards(scope: scope, now: now).isEmpty)
        settings.save(.init())
        _ = try await sync.apply(settings: settings.load(), profile: .init(), rules: nil, now: now,
                                 language: .english, server: .records([card]))
        #expect(center.pending.isEmpty, "turning it on again needs another tap")
    }

    @Test func mutingStillCancelsWhenAnotherKindCannotGetPermission() async throws {
        let store = defaults()
        let card = try #require(LioReminderTrigger(record: service(verified: true)))
        let id = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        let center = SharedFakeNotificationCenter(pending: [id], granted: false)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        ledger.save([id: card.dedupeKey])
        let settings = LioReminderSettings(levels: [.lastService: .off, .leave: .inAppAndNotify])
        var trip = profile()
        trip.stops = [.init(day: try #require(LioTripDay("2026-12-08")), time: "12:00", nameZH: "甲", nameEN: nil)]
        let result = try await LioReminderSync(center: center, scope: scope, defaults: store)
            .apply(settings: settings, profile: trip, rules: nil, now: now, language: .english, server: .records([card]))
        #expect(result == .notAllowed)
        #expect(center.pending.isEmpty && ledger.load().isEmpty)
    }

    @Test func aMidnightServiceIsOnTheNextBeijingDate() throws {
        var record = service(verified: true)
        record["expires_at"] = "2026-12-15T00:30:00+08:00"
        record["facts"] = ["day": "2026-12-14", "planned_departure": "00:30", "last_departure": "00:40"]
        let card = try #require(LioReminderTrigger(record: record))
        #expect(card.lastServiceTime == LioReminderTrigger.time("2026-12-15T00:40:00+08:00"))
        #expect(LioReminderCardWords(trigger: card, language: .chinese).detail.contains("12月15日 00:40"))
    }

    @Test func oneLastServicePerBeijingDayForSevenDaysOnly() throws {
        let records = (8...15).map { service(String(format: "2026-12-%02d", $0), verified: true) }
            + [service(verified: true, key: "line-2")]
        let cards = try records.map { try #require(LioReminderTrigger(record: $0)) }
        let requests = LioServerReminderPlanner.requests(cards, settings: .init(), remind: Set(cards.map(\.dedupeKey)),
                                                         now: now, language: .chinese, scope: scope)
        #expect(requests.count == 7)
        #expect(Set(requests.map(\.request.fire)).count == 7)
        #expect(requests.last?.request.fire == LioReminderTrigger.time("2026-12-14T16:00:00+08:00"))
        #expect(requests.allSatisfy { $0.request.body.contains("按你上次打开 App 时的行程") })
    }

    @Test func lastServicesStayWithTheirAccountAndSignOutErasesWaitingAndDelivered() async throws {
        let other = LioAttractionReminderScope(account: "0B8E4D77-91A3-4E0C-8D62-3A5F7C19E2B4")
        let suite = "g2c.last-service.\(UUID().uuidString)"
        let store = try #require(UserDefaults(suiteName: suite)), exchanges = Exchanges(), center = SharedFakeNotificationCenter()
        defer { store.removePersistentDomain(forName: suite) }
        let board = LioReminderBoard(defaults: store, center: center)
        exchanges.body = reply([service(verified: true), service("2026-12-13", verified: true)])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let cards = board.cards(scope: scope, now: now)
        try #require(cards.count == 2)
        #expect(board.cards(scope: other, now: now).isEmpty)
        for card in cards { #expect(await board.remind(card, scope: scope, language: .english, now: now) == .set) }
        try #require(center.pending.count == 2)
        center.fire(try #require(center.pending.first))
        let theirs = try #require(LioServerReminderPlanner.identifier(cards[0], scope: other))
        exchanges.status = 503
        await board.refresh(client: client(exchanges), scope: other, profile: profile(), language: .english, now: now, rules: nil)
        #expect(board.cards(scope: other, now: now).isEmpty)
        #expect(await board.remind(cards[0], scope: scope, language: .english, now: now) == .failed)
        try await center.add(.init(id: theirs, fire: now, title: "", body: ""))
        try await Self.signOut(account, center: center, suite: suite)
        #expect(center.pending == [theirs] && center.delivered.isEmpty)
    }

    private nonisolated static func signOut(_ account: String, center: SharedFakeNotificationCenter, suite: String) async throws {
        let store = try #require(UserDefaults(suiteName: suite))
        try await LioAttractionReminderPurge.signOut(account: account, in: center, defaults: store)
        #expect(LioServerReminderLedger(defaults: store, scope: .init(account: account)).load().isEmpty)
    }
}

extension LioReminderBoardTests {
    /// Run the competing action *inside* the awaited centre call. No sleeps, polling or real notifications.
    private final class InterleavingCenter: LioAttractionReminderCenter, LioReminderNotifications {
        let inner = SharedFakeNotificationCenter()
        @MainActor init() {}
        @MainActor var duringAuthorization: (() async throws -> Void)?
        @MainActor var granted = true
        @MainActor var duringPendingRead: (() -> Void)?
        @MainActor var beforeSnapshot: (() async -> Void)?
        @MainActor var afterSnapshot: (() async -> Void)?
        @MainActor var duringDeliveredRead: (() async -> Void)?
        @MainActor var duringAdd: ((String) async throws -> Void)?
        @MainActor var duringRemove: ((String) -> Void)?
        @MainActor var deliverOnAdd = false

        @MainActor func requestAuthorization() async -> Bool {
            do { try await duringAuthorization?(); return granted }
            catch { Issue.record(error); return false }
        }
        @MainActor func add(_ request: LioAttractionReminder.Request) async throws {
            try await duringAdd?(request.id)
            try await inner.add(request)
            if deliverOnAdd { inner.fire(request.id) }
        }
        @MainActor func remove(_ id: String) async {
            duringRemove?(id)
            await inner.remove(id)
        }
        @MainActor func pendingIDs() async -> Set<String> {
            duringPendingRead?()
            await beforeSnapshot?()
            let snapshot = inner.pending
            await afterSnapshot?()
            return snapshot
        }
        @MainActor func deliveredIDs() async -> Set<String> {
            await duringDeliveredRead?()
            return inner.delivered
        }
        func removePending(_ ids: [String]) { inner.removePending(ids) }
        func removeDelivered(_ ids: [String]) { inner.removeDelivered(ids) }
    }

    @Test(arguments: ["permission", "last-trip-", "go-"])
    func signingOutDuringATapCannotRestoreAnyPartOfItsBatch(_ step: String) async throws {
        let suite = "g2c.last-service.signout.\(UUID().uuidString)"
        let store = try #require(UserDefaults(suiteName: suite))
        defer { store.removePersistentDomain(forName: suite) }
        let center = InterleavingCenter(), inner = center.inner
        let board = LioReminderBoard(defaults: store, center: center)
        let body = reply([service(verified: true)])
        var signedIn = true
        let client = LioTripReminderClient(baseURL: URL(string: "https://example.invalid")!,
                                          isCurrent: { signedIn }, bearer: { "t" }) { request in
            (body, HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!)
        }
        var trip = profile()
        trip.stops = [.init(day: try #require(LioTripDay("2026-12-08")), time: "12:00", nameZH: "甲", nameEN: nil)]
        LioReminderSettingsStore(defaults: store, scope: scope).save(.init(levels: [.leave: .inAppAndNotify]))
        await board.refresh(client: client, scope: scope, profile: trip, language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        try #require(inner.pending == [scope.prefix + "go-1200-0.2026-12-08"])
        let other = LioAttractionReminderScope(account: "account-b").prefix + "go-1200-0.2026-12-08"
        try await inner.add(.init(id: other, fire: now, title: "", body: ""))
        let signOut = { @MainActor in
            signedIn = false
            try await Self.signOut(self.account, center: inner, suite: suite)
            #expect(inner.pending == [other] && inner.delivered.isEmpty)
        }
        center.deliverOnAdd = step == "last-trip-"
        if step == "permission" { center.duringAuthorization = signOut }
        else {
            center.duringAdd = { id in
                if id.hasPrefix(self.scope.prefix + step) { try await signOut() }
            }
        }
        let result = await board.remind(card, scope: scope, language: .english, now: now, profile: trip)
        #expect(!signedIn && result == .failed)
        #expect(inner.pending == [other] && inner.delivered.isEmpty)
        #expect(LioServerReminderLedger(defaults: store, scope: scope).load().isEmpty)
    }

    @Test(arguments: [true, false])
    func tripChangedWhileSchedulingCannotLeaveAnOldReminder(_ duringAdd: Bool) async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        exchanges.body = reply([service(verified: true)])
        var selected = profile()
        await board.refresh(client: client(exchanges), scope: scope, profile: selected, language: .english, now: now,
                            rules: nil, readTrip: { selected.currentTrip })
        let card = try #require(board.cards(scope: scope, now: now).first)
        if duringAdd { center.duringAdd = { _ in selected = self.profile(version: 4) } }
        else { center.duringAuthorization = { selected = self.profile(trip: "trip-2") } }
        let result = await board.remind(card, scope: scope, language: .english, now: now, profile: selected)
        #expect(result == .failed && selected.currentTrip != profile().currentTrip)
        #expect(board.cards(scope: scope, now: now).isEmpty)
        #expect(center.inner.pending.isEmpty && center.inner.delivered.isEmpty)
        #expect(LioServerReminderLedger(defaults: store, scope: scope).load().isEmpty)
    }

    @Test func changingTripsDuringAnOutageKeepsOnlyExistingNotifications() async throws {
        let store = defaults(), center = SharedFakeNotificationCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        exchanges.body = reply([service("2026-12-13", verified: true), service(verified: true)])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let cards = board.cards(scope: scope, now: now)
        try #require(cards.count == 2)
        try #require(await board.remind(cards[0], scope: scope, language: .english, now: now, profile: profile()) == .set)
        let waiting = center.pending
        let other = profile(trip: "trip-2", version: 1)
        #expect(await board.remind(cards[1], scope: scope, language: .english, now: now, profile: other) == .failed)
        exchanges.status = 503
        await board.refresh(client: client(exchanges), scope: scope, profile: other, language: .english, now: now, rules: nil)
        #expect(board.cards(scope: scope, now: now).isEmpty)
        #expect(await board.remind(cards[1], scope: scope, language: .english, now: now, profile: other) == .failed)
        #expect(center.pending == waiting && waiting.count == 1)
        exchanges.status = 200
        var fresh = service(verified: true, key: "new-line")
        fresh["subject"] = ["trip_id": "trip-2", "item_id": "b", "key": "new-line"]
        exchanges.body = reply([fresh], trip: "trip-2", version: 1)
        await board.refresh(client: client(exchanges), scope: scope, profile: other, language: .english, now: now, rules: nil)
        let newCard = try #require(board.cards(scope: scope, now: now).first)
        #expect(newCard.tripID == "trip-2" && center.pending.isEmpty)
        #expect(await board.remind(newCard, scope: scope, language: .english, now: now, profile: other) == .set)
        #expect(center.pending.count == 1 && center.pending.isDisjoint(with: waiting))
    }

    @Test func aStaleVersionIsReadOnceMoreAndNeverMarksTheNewVersionFresh() async throws {
        let center = SharedFakeNotificationCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: defaults(), center: center)
        exchanges.body = reply([service(verified: true)])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let old = try #require(board.cards(scope: scope, now: now).first)
        let edited = profile(version: 4)
        await board.refresh(client: client(exchanges), scope: scope, profile: edited, language: .english, now: now, rules: nil)
        #expect(exchanges.requests.count == 3 && board.cards(scope: scope, now: now).isEmpty)
        #expect(await board.remind(old, scope: scope, language: .english, now: now, profile: edited) == .failed)
        #expect(center.pending.isEmpty)
        exchanges.body = reply([service(verified: true, key: "edited-line")], version: 4)
        await board.refresh(client: client(exchanges), scope: scope, profile: edited, language: .english, now: now, rules: nil)
        let fresh = try #require(board.cards(scope: scope, now: now).first)
        #expect(exchanges.requests.count == 4 && fresh.key == "edited-line")
        #expect(await board.remind(fresh, scope: scope, language: .english, now: now, profile: edited) == .set)
    }
}

extension LioReminderBoardTests {
    @Test(arguments: ["switch", "dismiss", "fail-go"])
    func failedLastServiceTapPreservesEarlierChoices(_ interruption: String) async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        exchanges.body = reply([closed, service(verified: true)])
        var selected = profile()
        selected.stops = [.init(day: try #require(LioTripDay("2026-12-08")), time: "12:00", nameZH: "甲", nameEN: nil)]
        LioReminderSettingsStore(defaults: store, scope: scope).save(.init(levels: [.leave: .inAppAndNotify]))
        await board.refresh(client: client(exchanges), scope: scope, profile: selected, language: .english,
                            now: now, rules: nil, readTrip: { selected.currentTrip })
        let cards = board.cards(scope: scope, now: now)
        let closure = try #require(cards.first { $0.reminderKind == .closedDay })
        let last = try #require(cards.first { $0.reminderKind == .lastService })
        try #require(await board.remind(closure, scope: scope, language: .english, now: now, profile: selected) == .set)
        let closedID = try #require(LioServerReminderPlanner.identifier(closure, scope: scope))
        let lastID = try #require(LioServerReminderPlanner.identifier(last, scope: scope))
        let leaveID = scope.prefix + "go-1200-0.2026-12-08"
        try #require(center.inner.pending == [closedID, leaveID])
        try #require(ledger.load() == [closedID: closure.dedupeKey])
        // A notification already shown with the same identifier also predates this attempt.
        try await center.inner.add(.init(id: lastID, fire: now, title: "", body: ""))
        center.inner.fire(lastID)
        var interrupted = false
        center.duringAdd = { [weak board] id in
            if interruption == "fail-go" {
                if id == leaveID {
                    interrupted = true
                    #expect(center.inner.pending.contains(lastID), "the earlier add has succeeded")
                    throw SharedFakeNotificationCenter.AddFailed()
                }
            } else if id == lastID {
                interrupted = true
                if interruption == "switch" { selected = self.profile(trip: "trip-2", version: 1) }
                else { board?.dismiss(last, scope: self.scope) }
            }
        }
        let result = await board.remind(last, scope: scope, language: .english, now: now, profile: selected)
        center.duringAdd = nil
        #expect(interrupted && result == .failed)
        #expect(center.inner.delivered == [lastID])
        #expect(center.inner.pending == [closedID, leaveID])
        #expect(ledger.load() == [closedID: closure.dedupeKey])
        exchanges.status = interruption == "fail-go" ? 200 : 503
        await board.refresh(client: client(exchanges), scope: scope, profile: selected, language: .english,
                            now: now.addingTimeInterval(1800), rules: nil)
        #expect(exchanges.requests.count == 2)
        #expect(center.inner.pending.contains(closedID) && !center.inner.pending.contains(lastID))
        #expect(ledger.load() == [closedID: closure.dedupeKey])
        if interruption == "fail-go" {
            #expect(await board.remind(last, scope: scope, language: .english, now: now, profile: selected) == .set)
            #expect(center.inner.pending == [closedID, leaveID, lastID])
            #expect(ledger.load() == [closedID: closure.dedupeKey, lastID: last.dedupeKey])
        }
    }

    @Test(arguments: [true, false])
    func mutingLastServicesCancelsOnlyThisAccountEvenIfTheTripChanges(_ changeVersion: Bool) async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let settings = LioReminderSettingsStore(defaults: store, scope: scope)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        var selected = profile()
        selected.stops = [.init(day: try #require(LioTripDay("2026-12-08")), time: "12:00", nameZH: "甲", nameEN: nil)]
        settings.save(.init(levels: [.leave: .inAppAndNotify]))
        exchanges.body = reply([closed, service(verified: true), service("2026-12-13", verified: true)])
        await board.refresh(client: client(exchanges), scope: scope, profile: selected, language: .english,
                            now: now, rules: nil, readTrip: { selected.currentTrip })
        let cards = board.cards(scope: scope, now: now)
        try #require(cards.count == 3)
        for card in cards {
            try #require(await board.remind(card, scope: scope, language: .english, now: now, profile: selected) == .set)
        }
        let closure = try #require(cards.first { $0.reminderKind == .closedDay })
        let closedID = try #require(LioServerReminderPlanner.identifier(closure, scope: scope))
        let last = try #require(cards.first { $0.reminderKind == .lastService })
        let other = LioAttractionReminderScope(account: "account-b")
        let otherID = try #require(LioServerReminderPlanner.identifier(last, scope: other))
        let otherLedger = LioServerReminderLedger(defaults: store, scope: other)
        otherLedger.save([otherID: last.dedupeKey])
        let manual = scope.prefix + "beijing.palace-museum.2026-12-19"
        for id in [manual, otherID] { try await center.inner.add(.init(id: id, fire: now, title: "", body: "")) }
        try #require(ledger.load().count == 3 && center.inner.pending.count == 6)
        center.duringAuthorization = { Issue.record("Turning off a kind must never request permission") }
        var removals = 0
        center.duringRemove = { id in
            #expect(id.hasPrefix(self.scope.prefix + "last-trip-"))
            removals += 1
            selected = changeVersion ? self.profile(version: 4) : self.profile(trip: "trip-2", version: 1)
        }
        await board.mute(last, scope: scope, language: .english, now: now, profile: selected)
        let expected: Set<String> = [closedID, scope.prefix + "go-1200-0.2026-12-08", manual, otherID]
        #expect(removals == 2 && settings.load().level(.lastService) == .off)
        #expect(center.inner.pending == expected)
        #expect(ledger.load() == [closedID: closure.dedupeKey])
        exchanges.status = 401
        await board.refresh(client: client(exchanges), scope: scope, profile: selected, language: .english,
                            now: now, rules: nil)
        #expect(exchanges.requests.count == 2 && center.inner.pending == expected)
        #expect(ledger.load() == [closedID: closure.dedupeKey])
        #expect(otherLedger.load() == [otherID: last.dedupeKey])
    }
}

// MARK: - #2852: the booking page and the board share one budget and the same off switches.

extension LioReminderBoardTests {
    private func manualBookings() throws -> [LioAttractionReminder.Request] {
        let start = try #require(LioTripDay("2026-12-20"))
        let requests = (0..<15).flatMap { offset in
            LioAttractionBookingRule.all.prefix(5).compactMap { rule in
                LioAttractionReminder.request(for: rule, visit: start.adding(days: offset).start(in: calendar.timeZone),
                                              now: now, language: .english, scope: scope)
            }
        }
        try #require(requests.count >= 65)
        return requests
    }

    @Test func offBlocksBookingBeforePermissionAndWhileWaiting() async throws {
        let store = defaults(), center = FakeReminderCenter()
        let preferences = LioReminderSettingsStore(defaults: store, scope: scope)
        let off = LioReminderSettings(levels: [.bookingRelease: .off])
        let request = try #require(manualBookings().first)
        preferences.save(off)
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        #expect(try await scheduler.schedule(request) == .off)
        #expect(await center.authorizationRequests == 0)
        #expect(await center.pendingIDs().isEmpty)

        let waiting = InterleavingCenter()
        preferences.save(.init())
        waiting.duringAuthorization = { preferences.save(off) }
        let delayed = LioAttractionReminderScheduler(center: waiting, scope: scope, defaults: store)
        #expect(try await delayed.schedule(request) == .off)
        #expect(waiting.inner.pending.isEmpty)
    }

    @Test func manualAndAutomaticBookingsShareTwentyIncludingSameIDAndLegacy() async throws {
        let store = defaults(), center = SharedFakeNotificationCenter()
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        let requests = try manualBookings()
        let sync = LioReminderSync(center: center, scope: scope, defaults: store)
        let settings = LioReminderSettings(levels: [.bookingRelease: .inAppAndNotify])
        let card = try #require(LioReminderTrigger(record: booking))
        let automatic = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        _ = try await sync.apply(settings: settings, profile: .init(), rules: nil, now: now,
                                 language: .english, server: .records([card]))
        try #require(ledger.load()[automatic] == card.dedupeKey)
        let legacy = try #require(LioAttractionReminderItem(id: requests[0].id)).legacyID
        try await center.add(.init(id: legacy, fire: requests[0].fire, title: "", body: ""))
        for request in requests[1...18] { try #require(await scheduler.schedule(request) == .scheduled) }
        #expect(try await scheduler.schedule(requests[19]) == .full)
        #expect(try await scheduler.schedule(requests[0]) == .scheduled)
        #expect(!center.pending.contains(legacy))
        let rule = try #require(card.rule)
        let date = try #require(LioAttractionBookingRule.day(card.day))
        let same = try #require(scheduler.request(for: rule, visit: date, now: now, language: .english))
        #expect(try await scheduler.schedule(same) == .scheduled)
        #expect(center.pending.count == 20 && ledger.load().isEmpty)
        for request in requests[19..<64] { #expect(try await scheduler.schedule(request) == .full) }
        let more = try #require(LioReminderTrigger(record: LioServerReminderTests.record(
            day: "2026-12-27", fire: "2026-12-20T19:50:00+08:00")))
        let before = center.pending
        _ = try await sync.apply(settings: settings, profile: .init(), rules: nil, now: now,
                                 language: .english, server: .records([card, more]))
        #expect(center.pending == before && center.pending.count == 20)
        #expect(ledger.load().isEmpty)
    }

    @Test func concurrentManualTapsAndSyncRespectTheDeviceBudgetAndOtherAccounts() async throws {
        let store = defaults(), requests = try manualBookings()
        let other = LioAttractionReminderScope(account: "other")
        let held = Set((0..<58).map { other.prefix + "go-\($0).2026-12-08" })
        let center = SharedFakeNotificationCenter(pending: held)
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        async let first = scheduler.schedule(requests[0])
        async let second = scheduler.schedule(requests[1])
        let outcomes = try await [first, second]
        #expect(outcomes.contains(.scheduled) && outcomes.contains(.full))
        #expect(center.pending.count == 59 && held.isSubset(of: center.pending))
        let before = center.pending
        var trip = profile()
        trip.arrival = LioTripDay("2026-12-09")
        trip.arrivalNumber = "G79"
        _ = try await LioReminderSync(center: center, scope: scope, defaults: store).apply(
            settings: .init(levels: [.trainCheck: .inAppAndNotify]), profile: trip, rules: nil, now: now, language: .english)
        #expect(center.pending == before)
        let foreign = LioAttractionReminderScheduler(center: center, scope: other, defaults: store)
        await #expect(throws: CancellationError.self) { try await foreign.schedule(requests[0]) }
        #expect(center.pending == before)
    }

    @Test(arguments: LioReminderKind.allCases)
    func cancellationDoesNotDependOnAuthorizingOtherKinds(_ muted: LioReminderKind) async throws {
        let store = defaults(), rules = try LioArrivalRules.bundled()
        var trip = profile()
        trip.nationality = "DE"
        trip.arrival = LioTripDay("2026-12-09")
        trip.arrivalNumber = "G79"
        trip.stayDays = 30
        trip.stops = [.init(day: try #require(LioTripDay("2026-12-08")), time: "12:00", nameZH: "甲", nameEN: nil)]
        var settings = LioReminderSettings()
        for kind in LioReminderKind.allCases { settings.set(kind, .inAppAndNotify) }
        let cards = try [booking, closed, service(verified: true)].map { try #require(LioReminderTrigger(record: $0)) }
        LioReminderCardChoices(defaults: store, scope: scope).chooseReminder(cards[1].dedupeKey)
        let center = SharedFakeNotificationCenter()
        _ = try await LioReminderSync(center: center, scope: scope, defaults: store).apply(
            settings: settings, profile: trip, rules: rules, now: now, language: .english, server: .records(cards),
            requestedLastService: cards[2].dedupeKey)
        let initial = center.pending
        try #require(initial.count == 7)
        let target = initial.filter { (LioReminderPlanner.engineKind(of: $0, scope: scope) ?? .bookingRelease) == muted }
        #expect(target.count == (muted == .visaStay ? 2 : (muted.canNotify ? 1 : 0)))
        settings.set(muted, .off)
        let denied = SharedFakeNotificationCenter(pending: initial, granted: false)
        let result = try await LioReminderSync(center: denied, scope: scope, defaults: store).apply(
            settings: settings, profile: trip, rules: rules, now: now, language: .english)
        #expect(result == .notAllowed)
        #expect(denied.pending == initial.subtracting(target))
        let ledger = LioServerReminderLedger(defaults: store, scope: scope).load()
        #expect(Set(ledger.keys).isDisjoint(with: target))
        #expect(settings.mutedKinds == [muted])
        #expect(!LioTripReminderClient.kindsParameter(settings.enabledKinds).split(separator: ",").contains(Substring(muted.key)))
    }

    @Test func askLioUsesOnlyALiveCardAndPreservesTheTravelersDraft() async throws {
        let store = defaults(), exchanges = Exchanges()
        exchanges.body = reply([service(), closed])
        let board = LioReminderBoard(defaults: store, center: SharedFakeNotificationCenter())
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        var drafts = [String]()
        for language in [LioLanguage.chinese, .english] {
            board.askAbout(card, scope: scope, language: language, now: now) { drafts.append($0) }
            let question = try #require(drafts.last)
            #expect(LioTodoChipAsk.run(question, currentDraft: "", send: { _ in false }) == .draft(question))
            #expect(LioTodoChipAsk.run(question, currentDraft: "My notes", send: { _ in false }) == .kept)
        }
        #expect(drafts.first?.contains("提早出发") == true && drafts.last?.contains("taxi") == true)
        board.askAbout(card, scope: .init(account: "other"), language: .english, now: now) { drafts.append($0) }
        await board.mute(card, scope: scope, language: .english, now: now)
        board.askAbout(card, scope: scope, language: .english, now: now) { drafts.append($0) }
        #expect(drafts.count == 2)
    }
}

// MARK: - #2852: same-ID ownership, legacy bookings and device-wide quotas.

extension LioReminderBoardTests {
    @Test(arguments: [true, false], [true, false])
    func staleBookingTapCannotReplaceAnEarlierRequest(manual: Bool, switchTrip: Bool) async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        let trigger = try #require(LioReminderTrigger(record: booking))
        let rule = try #require(trigger.rule)
        let visit = try #require(LioAttractionBookingRule.day(trigger.day))
        let request = try #require(scheduler.request(for: rule, visit: visit, now: now, language: .english))
        try await center.inner.add(request)
        center.inner.fire(request.id)
        if manual { try #require(await scheduler.schedule(request) == .scheduled) }
        LioReminderSettingsStore(defaults: store, scope: scope).save(.init(levels: [.bookingRelease: .inAppAndNotify]))
        var selected = profile()
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: selected, language: .english,
                            now: now, rules: nil, readTrip: { selected.currentTrip })
        let before = ledger.load()
        try #require(before == (manual ? [:] : [request.id: trigger.dedupeKey]))
        try #require(center.inner.pending == [request.id] && center.inner.delivered == [request.id])
        // No add should be needed. Invalidate at the last asynchronous read before the handover instead.
        center.duringAdd = { _ in Issue.record("A duplicate tap must not replace the waiting request") }
        center.duringPendingRead = { [weak board] in
            if switchTrip { selected = self.profile(trip: "trip-2") }
            else { board?.dismiss(trigger, scope: self.scope) }
        }
        let result = await board.remind(trigger, scope: scope, language: .english, now: now, profile: selected)
        center.duringPendingRead = nil
        #expect(result == .failed)
        #expect(center.inner.pending == [request.id] && center.inner.delivered == [request.id])
        #expect(ledger.load() == before)
        #expect(await board.handSet(trigger, scope: scope) == (manual ? 1 : 0))
        exchanges.status = 503
        await board.refresh(client: client(exchanges), scope: scope, profile: selected, language: .english,
                            now: now.addingTimeInterval(1800), rules: nil)
        #expect(center.inner.pending == [request.id] && center.inner.delivered == [request.id])
        #expect(ledger.load() == before)
    }

    @Test func currentDuplicateTakesOverOnlyTheLedgerAndNeverReadds() async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        LioReminderSettingsStore(defaults: store, scope: scope).save(.init(levels: [.bookingRelease: .inAppAndNotify]))
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        let id = try #require(center.inner.pending.first)
        try #require(ledger.load() == [id: card.dedupeKey])
        center.duringAdd = { _ in Issue.record("The same request was submitted twice") }
        for _ in 0..<2 {
            #expect(await board.remind(card, scope: scope, language: .english, now: now) == .set)
            #expect(center.inner.pending == [id] && ledger.load().isEmpty)
            #expect(await board.handSet(card, scope: scope) == 1)
        }
        await board.mute(card, scope: scope, language: .english, now: now)
        #expect(center.inner.pending.isEmpty && ledger.load().isEmpty)
    }

    @Test(arguments: ["switch", "dismiss", "off", "sign-out"])
    func invalidationDuringNewBookingRollsBackOnlyTheNewRequest(_ reason: String) async throws {
        let store = defaults(), center = InterleavingCenter()
        let board = LioReminderBoard(defaults: store, center: center)
        var selected = profile(), active = true
        let body = reply([booking])
        let client = LioTripReminderClient(baseURL: URL(string: "https://example.invalid")!, isCurrent: { active },
                                           bearer: { "t" }) { request in
            (body, HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!)
        }
        await board.refresh(client: client, scope: scope, profile: selected, language: .english, now: now,
                            rules: nil, readTrip: { selected.currentTrip })
        let card = try #require(board.cards(scope: scope, now: now).first)
        let id = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        let inner = center.inner
        try await inner.add(.init(id: id, fire: now, title: "", body: ""))
        inner.fire(id)
        var entered = false
        center.duringAdd = { [weak board] _ in
            entered = true
            switch reason {
            case "switch": selected = self.profile(trip: "trip-2")
            case "dismiss": board?.dismiss(card, scope: self.scope)
            case "off": LioReminderSettingsStore(defaults: store, scope: self.scope).save(.init(levels: [.bookingRelease: .off]))
            default:
                active = false
                try await LioAttractionReminderPurge.purge(of: self.scope, in: inner)
            }
        }
        let result = await board.remind(card, scope: scope, language: .english, now: now, profile: selected)
        #expect(entered && result == .failed)
        #expect(inner.pending.isEmpty)
        #expect(inner.delivered == (active ? [id] : []))
        #expect(LioServerReminderLedger(defaults: store, scope: scope).load().isEmpty)
    }

    @Test func legacyBookingPreventsAutomaticDuplicateWithoutChangingOwnership() async throws {
        let store = defaults(), card = try #require(LioReminderTrigger(record: booking))
        let id = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        let legacy = try #require(LioAttractionReminderItem(id: id)).legacyID
        let center = FakeReminderCenter(pending: [legacy])
        let sync = LioReminderSync(center: center, scope: scope, defaults: store)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        let settings = LioReminderSettings(levels: [.bookingRelease: .inAppAndNotify])
        for input in [LioServerReminderInput.records([card]), .keep, .records([])] {
            _ = try await sync.apply(settings: settings, profile: .init(), rules: nil, now: now,
                                     language: .english, server: input)
            #expect(await center.pendingIDs() == [legacy])
            #expect(ledger.load().isEmpty)
        }
        #expect(await center.authorizationRequests == 0)
        #expect(await center.added.isEmpty)
    }

    @Test(arguments: [true, false])
    func existingLastServiceWinsRegardlessOfServerOrder(_ chooseFirst: Bool) async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        exchanges.body = reply([service(verified: true, key: "line-a"), service(verified: true, key: "line-b")])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let cards = board.cards(scope: scope, now: now)
        try #require(cards.count == 2)
        let chosen = cards[chooseFirst ? 0 : 1], alternate = cards[chooseFirst ? 1 : 0]
        try #require(await board.remind(chosen, scope: scope, language: .english, now: now) == .set)
        let id = try #require(LioServerReminderPlanner.identifier(chosen, scope: scope))
        center.duringAdd = { _ in
            Issue.record("One reminder per day: do not attempt an implicit replacement")
            throw SharedFakeNotificationCenter.AddFailed()
        }
        #expect(await board.remind(alternate, scope: scope, language: .english, now: now) == .notSet)
        #expect(center.inner.pending == [id])
        #expect(LioServerReminderLedger(defaults: store, scope: scope).load() == [id: chosen.dedupeKey])
        #expect(board.card(for: id, scope: scope, now: now) == chosen)
    }
}

extension LioReminderBoardTests {
    private func departureProfile(_ count: Int) throws -> LioTravelProfile {
        var p = profile()
        let day = try #require(LioTripDay("2026-12-08"))
        p.stops = (0..<count).map { .init(day: day, time: "12:00", nameZH: "地点\($0)", nameEN: nil) }
        return p
    }

    @Test(arguments: [1, 20])
    func oneAccountsFullDepartureBudgetLeavesNoRoomForAnother(_ count: Int) async throws {
        let center = SharedFakeNotificationCenter(), store = defaults()
        let b = LioAttractionReminderScope(account: "B")
        let settings = LioReminderSettings(levels: [.leave: .inAppAndNotify])
        let first = LioReminderSync(center: center, scope: b, defaults: store)
        let second = LioReminderSync(center: center, scope: scope, defaults: store)
        _ = try await first.apply(settings: settings, profile: departureProfile(20), rules: nil, now: now, language: .english)
        let before = center.pending
        try #require(before.count == 20 && before.allSatisfy(b.owns))
        let outcome = try await second.apply(settings: settings, profile: departureProfile(count), rules: nil,
                                             now: now, language: .english)
        #expect(outcome == .synced(leave: 0, stay: 0))
        #expect(center.pending == before)
        #expect(LioServerReminderLedger(defaults: store, scope: scope).load().isEmpty)
    }

    @Test func mixedForeignOccupancyCountsOnceAndDoesNotTransferOwnership() async throws {
        let store = defaults(), b = LioAttractionReminderScope(account: "B")
        let foreign = LioServerReminderLedger(defaults: store, scope: b)
        let ids = ["go-1200-0", "stay-3", "closed-beijing.palace-museum", "last-trip-line-b",
                   "train-G1", "beijing.palace-museum", "unrecognized"].map { b.prefix + $0 + ".2026-12-14" }
        let existing = Set(ids + ["another.feature"])
        let saved = [ids[2]: "closed_day:beijing.palace-museum:2026-12-14", ids[3]: "last_service:line-b:2026-12-14"]
        foreign.save(saved)
        let occupied = LioReminderBudget.occupied(by: existing)
        #expect(occupied.byKind == [.leave: 1, .visaStay: 1, .closedDay: 1, .lastService: 1, .trainCheck: 1, .bookingRelease: 1])
        #expect(occupied.other == 2)
        let center = SharedFakeNotificationCenter(pending: existing)
        let sync = LioReminderSync(center: center, scope: scope, defaults: store)
        var trip = try departureProfile(20)
        trip.nationality = "DE"
        trip.arrival = LioTripDay("2026-12-09")
        trip.stayDays = 30
        let settings = LioReminderSettings(levels: [.leave: .inAppAndNotify, .visaStay: .inAppAndNotify])
        let outcome = try await sync.apply(settings: settings, profile: trip, rules: LioArrivalRules.bundled(),
                                           now: now, language: .english)
        #expect(outcome == .synced(leave: 19, stay: 1))
        #expect(existing.isSubset(of: center.pending) && center.pending.count == 28)
        #expect(foreign.load() == saved)
        await sync.clear()
        #expect(center.pending == existing && foreign.load() == saved)
    }

    @Test func twoAccountsCompeteForTheLastDepartureSlot() async throws {
        let store = defaults(), b = LioAttractionReminderScope(account: "B")
        let third = LioAttractionReminderScope(account: "other")
        let prior = Set((0..<19).map { third.prefix + "go-1200-\($0).2026-12-08" })
        let center = SharedFakeNotificationCenter(pending: prior)
        let aSync = LioReminderSync(center: center, scope: scope, defaults: store)
        let bSync = LioReminderSync(center: center, scope: b, defaults: store)
        let settings = LioReminderSettings(levels: [.leave: .inAppAndNotify])
        let trip = try departureProfile(1), time = now
        async let fromA = aSync.apply(settings: settings, profile: trip, rules: nil, now: time, language: .english)
        async let fromB = bSync.apply(settings: settings, profile: trip, rules: nil, now: time, language: .english)
        let outcomes = try await [fromA, fromB]
        #expect(outcomes.contains(.synced(leave: 1, stay: 0)) && outcomes.contains(.synced(leave: 0, stay: 0)))
        #expect(center.pending.count == 20 && prior.isSubset(of: center.pending))
    }
}

extension LioReminderBoardTests {
    @Test func concurrentHandAndAutomaticBookingsCannotBothTakeTheTwentiethSlot() async throws {
        let store = defaults(), b = LioAttractionReminderScope(account: "B")
        let requests = try manualBookings()
        let held = Set(requests.prefix(19).map(\.id))
        let center = SharedFakeNotificationCenter(pending: held)
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        let sync = LioReminderSync(center: center, scope: b, defaults: store)
        let card = try #require(LioReminderTrigger(record: booking))
        let id = try #require(LioServerReminderPlanner.identifier(card, scope: b))
        let settings = LioReminderSettings(levels: [.bookingRelease: .inAppAndNotify])
        let time = now
        async let manual = scheduler.schedule(requests[19])
        async let automatic = sync.apply(settings: settings, profile: .init(), rules: nil, now: time, language: .english,
                                          server: .records([card]))
        let (result, _) = try await (manual, automatic)
        #expect(center.pending.count == 20 && held.isSubset(of: center.pending))
        let book = LioServerReminderLedger(defaults: store, scope: b).load()
        if result == .scheduled {
            #expect(center.pending.contains(requests[19].id) && book.isEmpty)
        } else {
            #expect(result == .full && center.pending.contains(id) && book == [id: card.dedupeKey])
        }
        #expect(LioServerReminderLedger(defaults: store, scope: scope).load().isEmpty)
    }
}

extension LioReminderBoardTests {
    /// #3144 review: cancel on the booking page between the pending snapshot and the handover.
    @Test(arguments: [true, false])
    func concurrentCancellationMustNotReportSuccess(manual: Bool) async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        let card = try #require(LioReminderTrigger(record: booking))
        let id = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        if manual {
            let rule = try #require(card.rule)
            let visit = try #require(LioAttractionBookingRule.day(card.day))
            let request = try #require(scheduler.request(for: rule, visit: visit, now: now, language: .english))
            try #require(await scheduler.schedule(request) == .scheduled)
        }
        LioReminderSettingsStore(defaults: store, scope: scope).save(.init(levels: [.bookingRelease: .inAppAndNotify]))
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        try #require(center.inner.pending == [id])
        try #require(ledger.load().isEmpty == manual)
        var cancelled = false
        center.duringDeliveredRead = {
            await scheduler.cancel(id)
            cancelled = true
        }
        center.duringAdd = { _ in Issue.record("The cancelled request must not be recreated") }
        let outcome = await board.remind(card, scope: scope, language: .english, now: now, profile: profile())
        center.duringDeliveredRead = nil
        #expect(cancelled && center.inner.pending.isEmpty && ledger.load().isEmpty)
        #expect(outcome == .notSet)
        #expect(board.outcome(for: card, scope: scope) == .notSet)
    }
}

extension LioReminderBoardTests {
    @Test func anotherTapWhileCancellingCannotRecreateTheBooking() async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        try #require(await board.remind(card, scope: scope, language: .english, now: now) == .set)
        let id = try #require(center.inner.pending.first)
        var authorizations = 0
        center.duringAuthorization = { authorizations += 1 }
        center.duringDeliveredRead = { [weak center] in
            center?.duringDeliveredRead = nil
            await scheduler.cancel(id)
            #expect(board.outcome(for: card, scope: self.scope) == .setting)
            let second = await board.remind(card, scope: self.scope, language: .english, now: self.now)
            #expect(second == .setting)
        }
        #expect(await board.remind(card, scope: scope, language: .english, now: now) == .notSet)
        #expect(authorizations == 1 && center.inner.pending.isEmpty)
        #expect(board.outcome(for: card, scope: scope) == .notSet)
        // A new explicit attempt after completion is still allowed.
        #expect(await board.remind(card, scope: scope, language: .english, now: now) == .set)
        #expect(authorizations == 2 && center.inner.pending == [id])
    }

    @Test func returningFromTheBookingPageDropsAnObsoleteSuccessWithoutAnotherTripRead() async throws {
        let store = defaults(), center = SharedFakeNotificationCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        try #require(await board.remind(card, scope: scope, language: .english, now: now) == .set)
        let id = try #require(center.pending.first)
        for cancel in [false, true] {
            if cancel { await scheduler.cancel(id) }
            await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english,
                                now: now.addingTimeInterval(60), rules: nil)
            #expect(exchanges.requests.count == 1)
            #expect(board.outcome(for: card, scope: scope) == (cancel ? nil : .set))
            #expect(center.pending.contains(id) == !cancel)
        }
    }

    @Test func permissionLossFailureAndMissingReadbackNeverShowSuccessOrRetry() async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        var adds = 0
        center.duringAuthorization = { [weak center] in center?.granted = false }
        center.duringAdd = { _ in adds += 1; throw SharedFakeNotificationCenter.AddFailed() }
        #expect(await board.remind(card, scope: scope, language: .english, now: now) == .notAllowed)
        #expect(adds == 0 && board.outcome(for: card, scope: scope) == .notAllowed)
        center.duringAuthorization = nil
        center.granted = true
        #expect(await board.remind(card, scope: scope, language: .english, now: now) == .failed)
        #expect(adds == 1 && board.outcome(for: card, scope: scope) == .failed)
        center.duringAdd = { _ in adds += 1 }
        center.deliverOnAdd = true
        #expect(await board.remind(card, scope: scope, language: .english, now: now) == .notSet)
        #expect(adds == 2 && center.inner.pending.isEmpty && center.inner.delivered.count == 1)
        #expect(board.outcome(for: card, scope: scope) == .notSet)
    }

    @Test func invalidatingTheSessionAtReadbackCannotPublishTheOldAccountsSuccess() async throws {
        let center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: defaults(), center: center)
        var signedIn = true
        let body = reply([booking])
        let first = LioTripReminderClient(baseURL: URL(string: "https://example.invalid")!, isCurrent: { signedIn },
                                         bearer: { "test" }) { request in
            (body, HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!)
        }
        await board.refresh(client: first, scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        center.duringAdd = { [weak center] _ in center?.duringPendingRead = { signedIn = false } }
        #expect(await board.remind(card, scope: scope, language: .english, now: now) == .failed)
        #expect(!signedIn && board.outcome(for: card, scope: scope) == nil)
        let other = LioAttractionReminderScope(account: "B")
        center.duringPendingRead = nil
        exchanges.body = body
        await board.refresh(client: client(exchanges), scope: other, profile: profile(), language: .english, now: now, rules: nil)
        #expect(board.outcome(for: card, scope: other) == nil)
        #expect(await !board.isSet(card, scope: other))
    }
}

extension LioReminderBoardTests {
    /// #3189: a completed cancellation takes precedence over the older tap, even if the final
    /// pending read captured the old request and a refresh ran before that read returned.
    @Test(arguments: [true, false], ["authorization", "before-snapshot", "after-read", "after-read-refresh"])
    func oldBookingCannotUndoCancellation(manual: Bool, when: String) async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        let card = try #require(LioReminderTrigger(record: booking))
        let id = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        if manual {
            let rule = try #require(card.rule)
            let date = try #require(LioAttractionBookingRule.day(card.day))
            let request = try #require(scheduler.request(for: rule, visit: date, now: now, language: .english))
            try #require(await scheduler.schedule(request) == .scheduled)
        }
        LioReminderSettingsStore(defaults: store, scope: scope).save(.init(levels: [.bookingRelease: .inAppAndNotify]))
        exchanges.body = reply([booking])
        let client = client(exchanges)
        await board.refresh(client: client, scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        try #require(center.inner.pending == [id] && ledger.load().isEmpty == manual)
        var adds = 0, cancellations = 0, reads = 0
        center.duringAdd = { _ in adds += 1 }
        let cancel = { @MainActor in
            await scheduler.cancel(id)
            cancellations += 1
            #expect(center.inner.pending.isEmpty)
        }
        switch when {
        case "authorization": center.duringAuthorization = cancel
        case "before-snapshot":
            center.beforeSnapshot = { [weak center] in
                center?.beforeSnapshot = nil
                await cancel()
            }
        default:
            center.afterSnapshot = { [weak center] in
                reads += 1
                guard reads == 2 else { return }
                center?.afterSnapshot = nil
                await cancel()
                if when == "after-read-refresh" {
                    await board.refresh(client: client, scope: self.scope, profile: self.profile(), language: .english,
                                        now: self.now.addingTimeInterval(60), rules: nil)
                }
            }
        }
        let outcome = await board.remind(card, scope: scope, language: .english, now: now, profile: profile())
        center.duringAuthorization = nil
        center.afterSnapshot = nil
        #expect(cancellations == 1)
        #expect(adds == 0 && center.inner.pending.isEmpty && ledger.load().isEmpty)
        #expect(outcome == .notSet && board.outcome(for: card, scope: scope) == .notSet)
        #expect(await board.remind(card, scope: scope, language: .english, now: now, profile: profile()) == .set)
        #expect(adds == 1 && center.inner.pending == [id] && ledger.load().isEmpty)
    }
}

extension LioReminderBoardTests {
    @Test(arguments: [true, false])
    func aNewExplicitBookingSurvivesTheOlderCallback(duringAuthorization: Bool) async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        let card = try #require(LioReminderTrigger(record: booking))
        let rule = try #require(card.rule)
        let date = try #require(LioAttractionBookingRule.day(card.day))
        let request = try #require(scheduler.request(for: rule, visit: date, now: now, language: .english))
        try #require(await scheduler.schedule(request) == .scheduled)
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        var reads = 0, adds = 0
        center.duringAdd = { _ in adds += 1 }
        let replace = { @MainActor in
            await scheduler.cancel(request.id)
            #expect(center.inner.pending.isEmpty)
            do { #expect(try await scheduler.schedule(request) == .scheduled) }
            catch { Issue.record(error) }
        }
        if duringAuthorization {
            center.duringAuthorization = { [weak center] in
                center?.duringAuthorization = nil
                await replace()
            }
        } else {
            center.afterSnapshot = { [weak center] in
                reads += 1
                guard reads == 2 else { return }
                center?.afterSnapshot = nil
                await replace()
            }
        }
        let result = await board.remind(card, scope: scope, language: .english, now: now, profile: profile())
        #expect(result == .notSet && adds == 1)
        #expect(board.outcome(for: card, scope: scope) == nil, "no stale feedback over the later explicit booking")
        #expect(center.inner.pending == [request.id])
        #expect(await board.handSet(card, scope: scope) == 1)
        #expect(LioServerReminderLedger(defaults: store, scope: scope).load().isEmpty)
    }

    @Test func cancellingAnotherIDOrAccountDoesNotInvalidateTheCurrentHandover() async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let a = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        let other = LioAttractionReminderScope(account: "B")
        let b = LioAttractionReminderScheduler(center: center, scope: other, defaults: store)
        let card = try #require(LioReminderTrigger(record: booking))
        let id = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        let another = try #require(LioServerReminderPlanner.identifier(card, scope: other))
        let different = try #require(manualBookings().first)
        LioReminderSettingsStore(defaults: store, scope: scope).save(.init(levels: [.bookingRelease: .inAppAndNotify]))
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        try await center.inner.add(different)
        try await center.inner.add(.init(id: another, fire: now, title: "", body: ""))
        center.duringDeliveredRead = {
            await b.cancel(id) // Foreign key: no permission to cancel it.
            await b.cancel(another)
            await a.cancel(different.id)
        }
        let outcome = await board.remind(card, scope: scope, language: .english, now: now, profile: profile())
        center.duringDeliveredRead = nil
        #expect(outcome == .set && board.outcome(for: card, scope: scope) == .set)
        #expect(center.inner.pending == [id])
        #expect(LioServerReminderLedger(defaults: store, scope: scope).load().isEmpty)
    }

    @Test(arguments: [true, false])
    func cancelWhileAddingDoesNotLeaveALateWrite(ambiguousFailure: Bool) async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        var entered = false
        let inner = center.inner
        center.duringAdd = { id in
            entered = true
            await scheduler.cancel(id)
            if ambiguousFailure {
                try await inner.add(.init(id: id, fire: self.now, title: "", body: ""))
                throw SharedFakeNotificationCenter.AddFailed()
            }
        }
        #expect(await board.remind(card, scope: scope, language: .english, now: now) == .notSet)
        center.duringAdd = nil
        #expect(entered && center.inner.pending.isEmpty)
        #expect(board.outcome(for: card, scope: scope) == .notSet)
        #expect(await board.remind(card, scope: scope, language: .english, now: now) == .set)
    }
}

extension LioReminderBoardTests {
    /// #3189: the card is waiting for permission when a foreground refresh starts. Cancel on
    /// the booking page inside that refresh, before the older card can complete its handover.
    @Test(arguments: ["keep", "just-before", "threshold", "pending", "manual", "delivered", "add", "add-error", "denied"])
    func oldRefreshCannotRecreateACancelledBooking(_ phase: String) async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        let card = try #require(LioReminderTrigger(record: booking))
        let id = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        if phase == "manual" {
            let rule = try #require(card.rule)
            let day = try #require(LioAttractionBookingRule.day(card.day))
            let request = try #require(scheduler.request(for: rule, visit: day, now: now, language: .english))
            try #require(await scheduler.schedule(request) == .scheduled)
        }
        let elapsed: TimeInterval = switch phase {
        case "keep": 60
        case "just-before": 1799
        case "threshold": 1800
        default: 1860
        }
        LioReminderSettingsStore(defaults: store, scope: scope).save(.init(levels: [.bookingRelease: .inAppAndNotify]))
        exchanges.body = reply([booking])
        let client = client(exchanges)
        await board.refresh(client: client, scope: scope, profile: profile(), language: .english,
                            now: now.addingTimeInterval(-elapsed), rules: nil)
        try #require(center.inner.pending == [id] && ledger.load().isEmpty == (phase == "manual"))
        var cancelled = false, writes = 0
        let duringAdd = phase == "add" || phase == "add-error"
        let cancel = { @MainActor in
            await scheduler.cancel(id)
            cancelled = true
            #expect(center.inner.pending.isEmpty && ledger.load().isEmpty)
        }
        center.duringAuthorization = { [weak center] in
            guard let center else { return }
            center.duringAuthorization = nil
            if phase == "delivered" { center.duringDeliveredRead = cancel }
            else if phase == "denied" {
                center.duringAuthorization = { [weak center] in
                    await cancel()
                    center?.granted = false
                }
            } else if !duringAdd { center.beforeSnapshot = cancel }
            center.duringAdd = { [weak center] added in
                #expect(added == id)
                writes += 1
                if duringAdd { await cancel() }
                if phase == "add-error" {
                    try await center?.inner.add(.init(id: added, fire: self.now, title: "", body: ""))
                    throw SharedFakeNotificationCenter.AddFailed()
                }
            }
            await board.refresh(client: client, scope: self.scope, profile: self.profile(), language: .english,
                                now: self.now, rules: nil)
            center.beforeSnapshot = nil
            center.duringDeliveredRead = nil
            center.duringAuthorization = nil
            center.duringAdd = nil
            #expect(cancelled)
            #expect(writes == (duringAdd ? 1 : 0))
            #expect(center.inner.pending.isEmpty && ledger.load().isEmpty)
        }
        let result = await board.remind(card, scope: scope, language: .english, now: now, profile: profile())
        #expect(result == .notSet && board.outcome(for: card, scope: scope) == .notSet)
        #expect(center.inner.pending.isEmpty && ledger.load().isEmpty)
        center.granted = true
        // Stay inside this read's interval, including the 1799-second control.
        await board.refresh(client: client, scope: scope, profile: profile(), language: .english,
                            now: now.addingTimeInterval(elapsed == 1799 ? 0.5 : 60), rules: nil)
        #expect(exchanges.requests.count == (elapsed < 1800 ? 1 : 2))
        #expect(center.inner.pending.isEmpty && ledger.load().isEmpty)
        #expect(await board.remind(card, scope: scope, language: .english, now: now, profile: profile()) == .set)
        #expect(center.inner.pending == [id] && ledger.load().isEmpty)
    }
}

extension LioReminderBoardTests {
    @Test(arguments: [true, false])
    func cancellationDuringTheServerReadLeavesANewerExplicitChoiceAlone(reset: Bool) async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        let card = try #require(LioReminderTrigger(record: booking))
        let rule = try #require(card.rule)
        let day = try #require(LioAttractionBookingRule.day(card.day))
        let request = try #require(scheduler.request(for: rule, visit: day, now: now, language: .english))
        LioReminderSettingsStore(defaults: store, scope: scope).save(.init(levels: [.bookingRelease: .inAppAndNotify]))
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english,
                            now: now.addingTimeInterval(-1860), rules: nil)
        try #require(ledger.load()[request.id] == card.dedupeKey)
        var writes = 0, reads = 0
        center.duringAdd = { _ in writes += 1 }
        let reading = LioTripReminderClient(baseURL: URL(string: "https://example.invalid")!, isCurrent: { true },
                                           bearer: { "test" }) { query in
            reads += 1
            await scheduler.cancel(request.id)
            if reset { try #require(await scheduler.schedule(request) == .scheduled) }
            return (exchanges.body, HTTPURLResponse(url: query.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!)
        }
        await board.refresh(client: reading, scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        #expect(reads == 1 && writes == (reset ? 1 : 0))
        #expect(center.inner.pending == (reset ? [request.id] : []))
        #expect(ledger.load().isEmpty)
        #expect(await board.handSet(card, scope: scope) == (reset ? 1 : 0))
    }

    @Test func cancellingOneBookingDuringTheNextAddCannotRestoreItsLedgerEntry() async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let other = LioAttractionReminderScope(account: "B")
        let settings = LioReminderSettings(levels: [.bookingRelease: .inAppAndNotify])
        let card = try #require(LioReminderTrigger(record: booking))
        let later = LioServerReminderTests.record(day: "2026-12-21", fire: "2026-12-14T19:50:00+08:00")
        let second = try #require(LioReminderTrigger(record: later))
        let firstID = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        let secondID = try #require(LioServerReminderPlanner.identifier(second, scope: scope))
        let otherID = try #require(LioServerReminderPlanner.identifier(card, scope: other))
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        let otherLedger = LioServerReminderLedger(defaults: store, scope: other)
        LioReminderSettingsStore(defaults: store, scope: other).save(settings)
        _ = try await LioReminderSync(center: center, scope: other, defaults: store).apply(
            settings: settings, profile: profile(), rules: nil, now: now, language: .english, server: .records([card]))
        try #require(otherLedger.load() == [otherID: card.dedupeKey])
        LioReminderSettingsStore(defaults: store, scope: scope).save(settings)
        let board = LioReminderBoard(defaults: store, center: center)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        exchanges.body = reply([booking, later])
        var cancelled = false
        center.duringAdd = { [weak center] id in
            if id == secondID {
                #expect(center?.inner.pending.contains(firstID) == true)
                await scheduler.cancel(firstID)
                cancelled = true
            }
        }
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        center.duringAdd = nil
        #expect(cancelled && center.inner.pending == [otherID, secondID])
        #expect(ledger.load() == [secondID: second.dedupeKey])
        #expect(otherLedger.load() == [otherID: card.dedupeKey])
        // B's trip contains the original booking only; do not feed it A's second visit.
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: other, profile: profile(), language: .english, now: now, rules: nil)
        #expect(board.outcome(for: card, scope: other) == nil)
        #expect(ledger.load() == [secondID: second.dedupeKey])
        #expect(otherLedger.load() == [otherID: card.dedupeKey] && center.inner.pending == [otherID, secondID])
    }

    @Test func refreshDiscardsAStaleCardConfirmationEvenIfItsLastSnapshotStillContainsTheID() async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        exchanges.body = reply([booking])
        let card = try #require(LioReminderTrigger(record: booking))
        let id = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        let client = client(exchanges)
        await board.refresh(client: client, scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        try #require(await board.remind(card, scope: scope, language: .english, now: now) == .set)
        var reads = 0
        center.afterSnapshot = {
            reads += 1
            if reads == 2 { await scheduler.cancel(id) }
        }
        await board.refresh(client: client, scope: scope, profile: profile(), language: .english,
                            now: now.addingTimeInterval(60), rules: nil)
        center.afterSnapshot = nil
        #expect(reads == 2 && center.inner.pending.isEmpty)
        #expect(board.outcome(for: card, scope: scope) == nil)
    }
}

extension LioReminderBoardTests {
    @Test func cancelledAutomaticAddCanFailAfterWritingWithoutLosingAnotherBooking() async throws {
        let store = defaults(), center = InterleavingCenter()
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        let sync = LioReminderSync(center: center, scope: scope, defaults: store)
        let first = try #require(LioReminderTrigger(record: booking))
        let second = try #require(LioReminderTrigger(record: LioServerReminderTests.record(
            day: "2026-12-21", fire: "2026-12-14T19:50:00+08:00")))
        let firstID = try #require(LioServerReminderPlanner.identifier(first, scope: scope))
        let secondID = try #require(LioServerReminderPlanner.identifier(second, scope: scope))
        let inner = center.inner
        center.duringAdd = { id in
            guard id == firstID else { return }
            await scheduler.cancel(id)
            try await inner.add(.init(id: id, fire: self.now, title: "", body: ""))
            throw SharedFakeNotificationCenter.AddFailed()
        }
        await #expect(throws: SharedFakeNotificationCenter.AddFailed.self) {
            _ = try await sync.apply(settings: .init(levels: [.bookingRelease: .inAppAndNotify]), profile: profile(),
                                     rules: nil, now: now, language: .english, server: .records([first, second]))
        }
        center.duringAdd = nil
        #expect(inner.pending == [secondID])
        #expect(LioServerReminderLedger(defaults: store, scope: scope).load() == [secondID: second.dedupeKey])
    }
}

extension LioReminderBoardTests {
    /// #3189 follow-up: the previous tap has already ended when the traveler sets the
    /// reminder again on the booking page. Returning to the trip must not repeat the write.
    @Test(arguments: ["pending", "authorization", "delivered", "add", "add-error"])
    func bookingPageResetClearsTheOldNegativeFeedback(_ phase: String) async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        let card = try #require(LioReminderTrigger(record: booking))
        let rule = try #require(card.rule)
        let day = try #require(LioAttractionBookingRule.day(card.day))
        let request = try #require(scheduler.request(for: rule, visit: day, now: now, language: .english))
        let client = client(exchanges)
        exchanges.body = reply([booking])
        LioReminderSettingsStore(defaults: store, scope: scope).save(.init(levels: [.bookingRelease: .inAppAndNotify]))
        await board.refresh(client: client, scope: scope, profile: profile(), language: .english,
                            now: now.addingTimeInterval(-1860), rules: nil)
        try #require(ledger.load()[request.id] == card.dedupeKey)
        var cancelled = false
        let cancel = { @MainActor in
            await scheduler.cancel(request.id)
            cancelled = true
        }
        center.duringAuthorization = { [weak center] in
            guard let center else { return }
            center.duringAuthorization = nil
            switch phase {
            case "pending": center.beforeSnapshot = cancel
            case "authorization": center.duringAuthorization = cancel
            case "delivered": center.duringDeliveredRead = cancel
            default:
                center.duringAdd = { [weak center] _ in
                    await cancel()
                    if phase == "add-error" {
                        try await center?.inner.add(request)
                        throw SharedFakeNotificationCenter.AddFailed()
                    }
                }
            }
            await board.refresh(client: client, scope: self.scope, profile: self.profile(), language: .english,
                                now: self.now, rules: nil)
            center.beforeSnapshot = nil
            center.duringAuthorization = nil
            center.duringDeliveredRead = nil
            center.duringAdd = nil
        }
        let result = await board.remind(card, scope: scope, language: .english, now: now, profile: profile())
        try #require(cancelled && result == .notSet && board.outcome(for: card, scope: scope) == .notSet)
        try #require(center.inner.pending.isEmpty && ledger.load().isEmpty)
        var writes = 0
        center.duringAdd = { _ in writes += 1 }
        try #require(await scheduler.schedule(request) == .scheduled)
        for elapsed in [60, 1799, 1800, 1860] {
            await board.refresh(client: client, scope: scope, profile: profile(), language: .english,
                                now: now.addingTimeInterval(Double(elapsed)), rules: nil)
            #expect(exchanges.requests.count == (elapsed < 1800 ? 2 : 3))
            #expect(await board.isSet(card, scope: scope))
            #expect(writes == 1 && center.inner.pending == [request.id] && ledger.load().isEmpty)
            #expect(board.outcome(for: card, scope: scope) == nil)
        }
    }
}

extension LioReminderBoardTests {
    @Test func onlyTheSameAccountAndVisitCanClearMissingFeedback() async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let client = client(exchanges)
        exchanges.body = reply([booking])
        await board.refresh(client: client, scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        center.deliverOnAdd = true
        try #require(await board.remind(card, scope: scope, language: .english, now: now) == .notSet)
        center.deliverOnAdd = false
        let other = LioAttractionReminderScope(account: "B")
        let bID = try #require(LioServerReminderPlanner.identifier(card, scope: other))
        let anotherVisit = try #require(manualBookings().first)
        try await center.inner.add(.init(id: bID, fire: now, title: "", body: ""))
        try await center.inner.add(anotherVisit)
        let waiting = center.inner.pending
        await board.refresh(client: client, scope: scope, profile: profile(), language: .english,
                            now: now.addingTimeInterval(60), rules: nil)
        #expect(!board.cards(scope: scope, now: now).isEmpty && center.inner.pending == waiting)
        #expect(await !board.isSet(card, scope: scope))
        #expect(board.outcome(for: card, scope: scope) == .notSet)
        await board.refresh(client: client, scope: other, profile: profile(), language: .english, now: now, rules: nil)
        #expect(board.outcome(for: card, scope: other) == nil)
        #expect(center.inner.pending == waiting)
    }

    @Test(arguments: ["denied", "failed", "new-denial", "cancel-after-snapshot"])
    func refreshPreservesUncertainOrNewerFeedback(_ phase: String) async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let client = client(exchanges)
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        exchanges.body = reply([booking])
        await board.refresh(client: client, scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        let rule = try #require(card.rule)
        let day = try #require(LioAttractionBookingRule.day(card.day))
        let request = try #require(scheduler.request(for: rule, visit: day, now: now, language: .english))
        center.granted = phase != "denied"
        if phase == "failed" { center.duringAdd = { _ in throw SharedFakeNotificationCenter.AddFailed() } }
        center.deliverOnAdd = true
        let first = await board.remind(card, scope: scope, language: .english, now: now)
        let expected: LioReminderBoard.ReminderOutcome = phase == "denied" ? .notAllowed : phase == "failed" ? .failed : .notSet
        try #require(first == expected)
        center.granted = true
        center.duringAdd = nil
        center.deliverOnAdd = false
        try #require(await scheduler.schedule(request) == .scheduled)
        var reads = 0
        center.afterSnapshot = { [weak center] in
            reads += 1
            guard reads == 2 else { return }
            center?.afterSnapshot = nil
            if phase == "cancel-after-snapshot" { await scheduler.cancel(request.id) }
            if phase == "new-denial" {
                center?.granted = false
                #expect(await board.remind(card, scope: self.scope, language: .english, now: self.now) == .notAllowed)
            }
        }
        await board.refresh(client: client, scope: scope, profile: profile(), language: .english,
                            now: now.addingTimeInterval(60), rules: nil)
        center.afterSnapshot = nil
        if phase == "new-denial" || phase == "cancel-after-snapshot" { #expect(reads == 2) }
        #expect(board.outcome(for: card, scope: scope) == (phase == "new-denial" ? .notAllowed : expected))
        #expect(center.inner.pending.contains(request.id) == (phase != "cancel-after-snapshot"))
    }
}

extension LioReminderBoardTests {
    private var bookingSettings: LioReminderSettings { .init(levels: [.bookingRelease: .inAppAndNotify]) }
    private var ledgerKey: String { "g2c.reminders.server.\(scope.segment)" }

    @Test(arguments: ["sync", "other-board"])
    func aWithdrawalFollowsTheLastCommittedTripEvenWithTheSameBookingKey(_ writer: String) async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        LioReminderSettingsStore(defaults: store, scope: scope).save(bookingSettings)
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let original = try #require(board.records.first)
        let id = try #require(LioServerReminderPlanner.identifier(original, scope: scope))
        try #require(ledger.withdrawnBookings(in: ["trip-1"]) == [id] && center.inner.pending == [id])

        let record = LioServerReminderTests.record(trip: "trip-2")
        let next = try #require(LioReminderTrigger(record: record))
        try #require(next.dedupeKey == original.dedupeKey && next.tripID != original.tripID)
        let replacement = profile(trip: "trip-2")
        var writes = 0
        center.duringAdd = { key in
            writes += 1
            #expect(key == id && ledger.withdrawnBookings(in: ["trip-1", "trip-2"]).isEmpty)
        }
        if writer == "sync" {
            let sync = LioReminderSync(center: center, scope: scope, defaults: store)
            _ = try await sync.apply(settings: bookingSettings, profile: replacement, rules: nil, now: now,
                                     language: .english, server: .records([next]))
        } else {
            let sibling = LioReminderBoard(defaults: store, center: center)
            exchanges.body = reply([record], trip: "trip-2")
            await sibling.refresh(client: client(exchanges), scope: scope, profile: replacement, language: .english,
                                  now: now, rules: nil)
        }
        await board.refresh(client: client(exchanges), scope: scope, profile: .init(), language: .english,
                            now: now, rules: nil, missingDetails: ["trip-1"])
        #expect(center.inner.pending == [id] && ledger.load() == [id: original.dedupeKey])
        #expect(ledger.withdrawnBookings(in: ["trip-2"]) == [id])
        await board.refresh(client: client(exchanges), scope: scope, profile: .init(), language: .english,
                            now: now, rules: nil, missingDetails: ["trip-2"])
        #expect(writes == 1 && center.inner.pending.isEmpty && store.object(forKey: ledgerKey) == nil)
    }

    @Test(arguments: ["cold", "old-write", "invalid-proof", "sign-out", "off", "manual"])
    func onlyAConfirmedAutomaticBookingCanBeWithdrawnAfterRestart(_ mode: String) async throws {
        let suite = "g2c.booking-owner.\(UUID().uuidString)"
        let store = try #require(UserDefaults(suiteName: suite))
        defer { store.removePersistentDomain(forName: suite) }
        let center = SharedFakeNotificationCenter()
        let card = try #require(LioReminderTrigger(record: booking))
        let other = LioAttractionReminderScope(account: UUID().uuidString)
        let id = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        let otherID = try #require(LioServerReminderPlanner.identifier(card, scope: other))
        for owner in [scope, other] {
            LioReminderSettingsStore(defaults: store, scope: owner).save(bookingSettings)
            let sync = LioReminderSync(center: center, scope: owner, defaults: store)
            _ = try await sync.apply(settings: bookingSettings, profile: profile(), rules: nil, now: now,
                                     language: .english, server: .records([card]))
        }
        try #require(center.pending == [id, otherID])
        var raw = try #require(store.dictionary(forKey: ledgerKey) as? [String: String])
        // The pre-marker reader retained just the scoped IDs. Reproduce its exact write-back.
        let old = raw.filter { scope.owns($0.key) }
        #expect(old == [id: card.dedupeKey] && raw.count == 2)
        let field = try #require(raw.keys.first { !scope.owns($0) })
        let proof = try #require(raw[field])
        #expect(!(field + proof).contains("trip-1") && !(field + proof).contains(account.lowercased()))
        #expect(Data(base64Encoded: proof)?.count == 32)
        if mode == "old-write" { store.set(old, forKey: ledgerKey) }
        if mode == "invalid-proof" {
            raw[field] = "invalid"
            store.set(raw, forKey: ledgerKey)
        }
        let reopened = try #require(UserDefaults(suiteName: suite))
        let ledger = LioServerReminderLedger(defaults: reopened, scope: scope)
        let board = LioReminderBoard(defaults: reopened, center: center)
        #expect(ledger.load() == old)
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: reopened)
        let rule = try #require(card.rule)
        let day = try #require(LioAttractionBookingRule.day(card.day))
        let request = try #require(scheduler.request(for: rule, visit: day, now: now, language: .english))
        if mode == "manual" { try #require(await scheduler.schedule(request) == .scheduled) }
        if mode == "sign-out" {
            try await Self.signOut(account, center: center, suite: suite)
        } else if mode == "off" {
            await LioReminderSync(center: center, scope: scope, defaults: reopened).cancel(.bookingRelease)
        } else {
            await board.refresh(client: client(Exchanges()), scope: scope, profile: .init(), language: .english,
                                now: now, rules: nil, missingDetails: ["trip-1"])
        }
        if mode == "old-write" || mode == "invalid-proof" {
            #expect(ledger.load() == old && center.pending == [id, otherID])
        } else {
            #expect(reopened.object(forKey: ledgerKey) == nil)
            #expect(center.pending.contains(id) == (mode == "manual"))
        }
        if mode == "cold" {
            try #require(await scheduler.schedule(request) == .scheduled)
            await board.refresh(client: client(Exchanges()), scope: scope, profile: .init(), language: .english,
                                now: now, rules: nil, missingDetails: ["trip-1"])
            #expect(center.pending == [id, otherID] && ledger.load().isEmpty)
        }
        let untouched = LioServerReminderLedger(defaults: reopened, scope: other)
        #expect(center.pending.contains(otherID) && untouched.withdrawnBookings(in: ["trip-1"]) == [otherID])
    }
}

extension LioReminderBoardTests {
    @Test(arguments: ["denied", "failed", "written-then-failed", "stale"])
    func aFailedRebindCannotGiveTheWrongTripRemovalRights(_ mode: String) async throws {
        let store = defaults(), center = InterleavingCenter()
        let inner = center.inner
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        let sync = LioReminderSync(center: center, scope: scope, defaults: store)
        let first = try #require(LioReminderTrigger(record: booking))
        let next = try #require(LioReminderTrigger(record: LioServerReminderTests.record(trip: "trip-2")))
        let id = try #require(LioServerReminderPlanner.identifier(first, scope: scope))
        _ = try await sync.apply(settings: bookingSettings, profile: profile(), rules: nil, now: now,
                                 language: .english, server: .records([first]))
        try #require(ledger.withdrawnBookings(in: ["trip-1"]) == [id])
        var current = true
        center.granted = mode != "denied"
        center.duringAdd = { entering in
            #expect(entering == id && ledger.withdrawnBookings(in: ["trip-1", "trip-2"]).isEmpty)
            if mode == "stale" { current = false; return }
            if mode == "written-then-failed" { try await inner.add(.init(id: id, fire: self.now, title: "", body: "")) }
            throw SharedFakeNotificationCenter.AddFailed()
        }
        let replace = { @MainActor in
            try await sync.apply(settings: self.bookingSettings, profile: self.profile(trip: "trip-2"), rules: nil,
                                 now: self.now, language: .english, server: .records([next]), isCurrent: { current })
        }
        switch mode {
        case "denied": #expect(try await replace() == .notAllowed)
        case "stale": await #expect(throws: CancellationError.self) { _ = try await replace() }
        default: await #expect(throws: SharedFakeNotificationCenter.AddFailed.self) { _ = try await replace() }
        }
        #expect(ledger.load() == [id: first.dedupeKey] && inner.pending == [id])
        #expect(ledger.withdrawnBookings(in: ["trip-1"]).contains(id) == (mode == "denied"))
        #expect(ledger.withdrawnBookings(in: ["trip-2"]).isEmpty)
        _ = try await sync.apply(settings: bookingSettings, profile: .init(), rules: nil, now: now,
                                 language: .english, missingDetails: ["trip-1", "trip-2"])
        #expect(inner.pending.isEmpty == (mode == "denied"))
        #expect(ledger.load().isEmpty == (mode == "denied"))
    }

    @Test(arguments: ["offline", "interrupted", "other-session", "session-ended", "trip-returned", "missing"])
    func anEmptyProfileOnlyWithdrawsExplicitMissingDetailsForTheLiveSession(_ mode: String) async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        LioReminderSettingsStore(defaults: store, scope: scope).save(bookingSettings)
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let id = try #require(center.inner.pending.first)
        try #require(ledger.withdrawnBookings(in: ["trip-1"]) == [id])

        let plans = LioServerTripPlans(placesEnabled: true)
        let session = UUID()
        let library = LioTripLibrary(entries: {
            if mode == "offline" { throw URLError(.notConnectedToInternet) }
            return [.init(tripID: "trip-1", title: "Fixture", calendar: nil, dayCount: nil, version: 3)]
        }, record: { _ in
            if mode == "interrupted" { throw URLError(.networkConnectionLost) }
            return nil
        })
        await plans.refresh(library: library, localIDs: [], owner: mode == "other-session" ? UUID() : session)
        let missing = plans.missingDetails(for: session)
        #expect(missing.isEmpty == ["offline", "interrupted", "other-session"].contains(mode))
        var active = true
        var selected = LioTravelProfile()
        center.duringPendingRead = {
            if mode == "session-ended" { active = false }
            if mode == "trip-returned" { selected = self.profile() }
        }
        let reader = LioTripReminderClient(baseURL: URL(string: "https://example.invalid")!,
                                          isCurrent: { active }, bearer: { "t" }) { _ in
            Issue.record("No profile selected, so the board must not issue a request")
            throw URLError(.badURL)
        }
        await board.refresh(client: reader, scope: scope, profile: selected, language: .english, now: now, rules: nil,
                            readTrip: { selected.currentTrip }, missingDetails: missing)
        #expect(center.inner.pending.contains(id) == (mode != "missing"))
        #expect(ledger.withdrawnBookings(in: ["trip-1"]).contains(id) == (mode != "missing"))
        #expect(ledger.load().isEmpty == (mode == "missing"))
    }
}

extension LioReminderBoardTests {
    @Test(arguments: ["template", "server-offline", "no-signal", "recovered"], [60.0, 1860.0])
    func homeSelectionDoesNotHideAConfirmedWithdrawal(_ mode: String, elapsed: Double) async throws {
        let store = defaults(), center = SharedFakeNotificationCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        LioReminderSettingsStore(defaults: store, scope: scope).save(bookingSettings)
        let today = LioTripDay(date: now)
        let first = LioPlanSummary(tripID: "trip-1", tripVersion: 3, title: "A", startDate: "2026-12-19",
                                   undated: false, days: [])
        let next = LioPlanSummary(tripID: mode == "template" ? "template:b" : "trip-2", tripVersion: 3,
                                  source: mode == "template" ? .template : .chat, startDate: "2026-12-24",
                                  itinerary: .init(title: "B", undated: false, days: [], lodgingArea: "", hotels: []))
        func home(_ server: [LioPlanSummary]) -> LioTravelProfile {
            let plans = LioServerTripPlans.merged(local: next.source == .template ? [next] : [],
                                                  server: server + (next.source == .chat ? [next] : []), recent: [])
            return .aggregate(tripHome: nil, plans: plans, nationality: nil, hotel: nil, showCard: nil, today: today)
        }
        let initial = home([first])
        try #require(initial.currentTrip?.id == first.tripID)
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: initial, language: .english, now: now, rules: nil)
        let id = try #require(center.pending.first)
        try #require(ledger.withdrawnBookings(in: [first.tripID]) == [id])

        let session = UUID(), plans = LioServerTripPlans(placesEnabled: true)
        let library = LioTripLibrary(entries: {
            [.init(tripID: first.tripID, title: "A", calendar: nil, dayCount: 1, version: 4)]
        }, record: { _ in
            if mode == "no-signal" { throw URLError(.notConnectedToInternet) }
            return nil
        })
        await plans.refresh(library: library, localIDs: [], owner: session)
        let missing = plans.missingDetails(for: session)
        try #require(missing == (mode == "no-signal" ? [] : [first.tripID]))
        let selected = home(mode == "recovered" ? [first] : plans.plans)
        try #require(selected.currentTrip?.id == (mode == "recovered" ? first.tripID : next.tripID))
        var reads = 0
        let offline = LioTripReminderClient(baseURL: URL(string: "https://example.invalid")!,
                                            isCurrent: { true }, bearer: { "t" }) { _ in
            reads += 1
            throw URLError(.notConnectedToInternet)
        }
        await board.refresh(client: offline, scope: scope, profile: selected, language: .english,
                            now: now.addingTimeInterval(elapsed), rules: nil, missingDetails: missing)
        let shouldKeep = mode == "no-signal" || mode == "recovered"
        #expect(reads == (mode == "template" || (mode == "recovered" && elapsed < 1800) ? 0 : 1))
        #expect(center.pending == (shouldKeep ? [id] : []))
        #expect(ledger.load().isEmpty == !shouldKeep)
        #expect(ledger.withdrawnBookings(in: [first.tripID]).contains(id) == shouldKeep)
    }
}

extension LioReminderBoardTests {
    @Test(arguments: [false, true])
    func aLateReplyCannotRestoreAWithdrawnBookingOrTakeItBackFromTheNextTrip(rebound: Bool) async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        LioReminderSettingsStore(defaults: store, scope: scope).save(bookingSettings)
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english,
                            now: now.addingTimeInterval(-1860), rules: nil)
        let id = try #require(center.inner.pending.first)
        try #require(ledger.withdrawnBookings(in: ["trip-1"]) == [id])

        var writes = 0, reads = 0
        center.duringAdd = { _ in writes += 1 }
        let late = LioTripReminderClient(baseURL: URL(string: "https://example.invalid")!,
                                        isCurrent: { true }, bearer: { "t" }) { request in
            reads += 1
            let next = Exchanges()
            next.status = rebound ? 200 : 503
            next.body = self.reply([LioServerReminderTests.record(trip: "trip-2")], trip: "trip-2")
            await board.refresh(client: self.client(next), scope: self.scope, profile: self.profile(trip: "trip-2"),
                                language: .english, now: self.now, rules: nil, missingDetails: ["trip-1"])
            #expect(next.requests.count == 1)
            #expect(center.inner.pending == (rebound ? [id] : []))
            return (exchanges.body, HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!)
        }
        await board.refresh(client: late, scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        #expect(reads == 1 && writes == (rebound ? 1 : 0))
        #expect(center.inner.pending == (rebound ? [id] : []))
        #expect(ledger.load().isEmpty == !rebound)
        #expect(ledger.withdrawnBookings(in: ["trip-1"]).isEmpty)
        #expect(ledger.withdrawnBookings(in: ["trip-2"]).contains(id) == rebound)
    }
}

extension LioReminderBoardTests {
    @Test(arguments: ["board", "sync", "withdraw", "first-read", "cancel", "legacy"])
    func aLaterWriterOwnsTheBookingWhileTheFirstBoardIsReading(_ writer: String) async throws {
        let suite = "g2c.booking-writers.\(UUID().uuidString)"
        let store = try #require(UserDefaults(suiteName: suite))
        defer { store.removePersistentDomain(forName: suite) }
        let center = InterleavingCenter(), original = Exchanges()
        let first = LioReminderBoard(defaults: store, center: center)
        let second = LioReminderBoard(defaults: store, center: center)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        LioReminderSettingsStore(defaults: store, scope: scope).save(bookingSettings)
        let a = profile(), b = profile(trip: "trip-2")
        original.body = reply([booking])
        let card = try #require(LioReminderTrigger(record: booking))
        let id = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        if writer != "first-read" {
            await first.refresh(client: client(original), scope: scope, profile: a, language: .english,
                                now: now.addingTimeInterval(-1860), rules: nil)
            try #require(center.inner.pending == [id] && ledger.withdrawnBookings(in: ["trip-1"]) == [id])
        }
        let takesOver = ["board", "sync", "legacy"].contains(writer)
        let next = Exchanges()
        let record = LioServerReminderTests.record(trip: "trip-2")
        next.body = reply([record], trip: "trip-2")
        let trigger = try #require(LioReminderTrigger(record: record))
        var reads = 0, writes = 0
        center.duringAdd = { _ in writes += 1 }
        let delayed = LioTripReminderClient(baseURL: URL(string: "https://example.invalid")!,
                                           isCurrent: { true }, bearer: { "t" }) { request in
            reads += 1
            switch writer {
            case "board":
                await second.refresh(client: self.client(next), scope: self.scope, profile: b, language: .english,
                                     now: self.now, rules: nil, missingDetails: ["trip-1"])
            case "sync", "legacy":
                let sync = LioReminderSync(center: center, scope: self.scope, defaults: store)
                _ = try await sync.apply(settings: self.bookingSettings, profile: b, rules: nil, now: self.now,
                                         language: .english, server: .records([trigger]))
            case "cancel":
                await LioAttractionReminderScheduler(center: center, scope: self.scope, defaults: store).cancel(id)
            default:
                await second.refresh(client: self.client(next), scope: self.scope,
                                     profile: self.profile(trip: "template:b", fromServer: false), language: .english,
                                     now: self.now, rules: nil, missingDetails: ["trip-1"])
            }
            #expect(center.inner.pending == (takesOver ? [id] : []))
            #expect(ledger.withdrawnBookings(in: ["trip-2"]).contains(id) == takesOver)
            if writer == "legacy" { store.set(ledger.load(), forKey: self.ledgerKey) }
            return (original.body, HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!)
        }
        // The first board still sees its own A. Only the shared scheduling path knows what happened.
        await first.refresh(client: delayed, scope: scope, profile: a, language: .english, now: now, rules: nil,
                            readTrip: { a.currentTrip })
        center.duringAdd = nil
        #expect(reads == 1 && writes == (takesOver ? 1 : 0))
        #expect(ledger.withdrawnBookings(in: ["trip-1"]).isEmpty)
        #expect(center.inner.pending == (takesOver ? [id] : []))
        #expect(ledger.load().isEmpty == !takesOver)
        next.status = 503
        await second.refresh(client: client(next), scope: scope, profile: b, language: .english,
                             now: now.addingTimeInterval(60), rules: nil, missingDetails: ["trip-1"])
        #expect(center.inner.pending == (takesOver ? [id] : []))
        #expect(ledger.load().isEmpty == !takesOver)
        #expect(ledger.withdrawnBookings(in: ["trip-2"]).contains(id) == (takesOver && writer != "legacy"))

        let reopened = try #require(UserDefaults(suiteName: suite))
        let cold = LioReminderBoard(defaults: reopened, center: center)
        await cold.refresh(client: client(next), scope: scope, profile: .init(), language: .english,
                           now: now, rules: nil, missingDetails: ["trip-2"])
        #expect(center.inner.pending.contains(id) == (writer == "legacy"))
        #expect(ledger.load().isEmpty == (writer != "legacy"))
        await cold.refresh(client: client(original), scope: scope, profile: a, language: .english, now: now, rules: nil)
        #expect(center.inner.pending == [id] && ledger.withdrawnBookings(in: ["trip-1"]) == [id])
    }
}

extension LioReminderBoardTests {
    @Test(arguments: [false, true])
    func aCommitProtectsOnlyItsBookingAndOnlyAgainstEarlierReads(otherAccount: Bool) async throws {
        let store = defaults(), center = InterleavingCenter()
        let owner = otherAccount ? LioAttractionReminderScope(account: UUID().uuidString) : scope
        let old = LioBookingIntent.Refresh(center: center, scope: scope)
        let middle = LioBookingIntent.Refresh(center: center, scope: owner)
        let latest = LioBookingIntent.Refresh(center: center, scope: scope)
        let first = try #require(LioReminderTrigger(record: booking))
        let second = try #require(LioReminderTrigger(record: LioServerReminderTests.record(
            day: "2026-12-21", fire: "2026-12-14T19:50:00+08:00")))
        let replacement = try #require(LioReminderTrigger(record: LioServerReminderTests.record(trip: "trip-2")))
        let id = try #require(LioServerReminderPlanner.identifier(first, scope: scope))
        let anotherID = try #require(LioServerReminderPlanner.identifier(second, scope: scope))
        let claimed = try #require(LioServerReminderPlanner.identifier(replacement, scope: owner))
        let a = LioReminderSync(center: center, scope: scope, defaults: store)
        let b = LioReminderSync(center: center, scope: owner, defaults: store)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        let otherLedger = LioServerReminderLedger(defaults: store, scope: owner)
        _ = try await b.apply(settings: bookingSettings, profile: profile(trip: "trip-2"), rules: nil, now: now,
                              language: .english, server: .records([replacement]), bookingRefresh: middle)
        _ = try await a.apply(settings: bookingSettings, profile: profile(), rules: nil, now: now,
                              language: .english, server: .records([first, second]), bookingRefresh: old)
        #expect(center.inner.pending == Set([id, anotherID, claimed]))
        #expect(ledger.withdrawnBookings(in: ["trip-1"]) == (otherAccount ? [id, anotherID] : [anotherID]))
        #expect(otherLedger.withdrawnBookings(in: ["trip-2"]) == [claimed])
        _ = try await a.apply(settings: bookingSettings, profile: profile(), rules: nil, now: now,
                              language: .english, server: .records([first, second]), bookingRefresh: latest)
        #expect(ledger.withdrawnBookings(in: ["trip-1"]) == [id, anotherID])
        if otherAccount { #expect(otherLedger.withdrawnBookings(in: ["trip-2"]) == [claimed]) }
    }
}

extension LioReminderBoardTests {
    @Test func aSettingsMuteInvalidatesOpenCardsWithoutARefreshAndRejectsStaleDismiss() async throws {
        let store = defaults(), exchanges = Exchanges(), center = SharedFakeNotificationCenter()
        let board = LioReminderBoard(defaults: store, center: center)
        let levels = LioReminderSettingsStore(defaults: store, scope: scope)
        exchanges.body = reply([booking, closed])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        var invalidated = false
        let shown = withObservationTracking {
            board.cards(scope: scope, now: now)
        } onChange: {
            MainActor.assumeIsolated { invalidated = true }
        }
        let card = try #require(shown.first { $0.reminderKind == .bookingRelease })
        let id = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        let off = LioReminderSettings(levels: [.bookingRelease: .off])
        LioReminderSettingsStore(defaults: store, scope: .init(account: "B")).save(off)
        #expect(!invalidated)
        levels.save(off)
        #expect(invalidated)
        #expect(board.cards(scope: scope, now: now).map(\.reminderKind) == [.closedDay])
        #expect(board.card(for: id, scope: scope, now: now) == nil)
        #expect(await board.remind(card, scope: scope, language: .english, now: now) == .failed)
        board.dismiss(card, scope: scope)
        #expect(!LioReminderCardChoices(defaults: store, scope: scope).dismissed.contains(card.dismissKey))
        levels.save(.init())
        #expect(board.cards(scope: scope, now: now) == shown)
        #expect(exchanges.requests.count == 1 && center.pending.isEmpty)
    }

    @Test func anOldMuteConfirmationCannotCancelANewManualBookingAfterTheCardIsGone() async throws {
        let store = defaults(), exchanges = Exchanges(), center = SharedFakeNotificationCenter()
        let board = LioReminderBoard(defaults: store, center: center)
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        let id = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        try await center.add(.init(id: id, fire: now, title: "", body: ""))
        try #require(await board.handSet(card, scope: scope) == 1)
        exchanges.body = reply([], version: 4)
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(version: 4),
                            language: .english, now: now, rules: nil)
        try #require(board.cards(scope: scope, now: now).isEmpty && center.pending == [id])
        await board.mute(card, scope: scope, language: .english, now: now)
        #expect(center.pending == [id])
        #expect(LioReminderSettingsStore(defaults: store, scope: scope).load().level(.bookingRelease) == .inApp)
    }
}

extension LioReminderBoardTests {
    @Test func aMutePromptCannotAuthorizeAnotherManualBookingWithTheSameCount() async throws {
        let store = defaults(), center = SharedFakeNotificationCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        let id = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        let other = scope.prefix + "beijing.palace-museum.2026-12-21"
        try await center.add(.init(id: id, fire: now, title: "", body: ""))
        let asked = try #require(await board.requestMute(card, scope: scope, now: now))
        try #require(asked.count == 1)
        await center.remove(id)
        try await center.add(.init(id: other, fire: now, title: "", body: ""))
        let changed = try #require(await board.requestMute(asked.trigger, scope: asked.scope, confirming: asked, now: now))
        #expect(center.pending == [other])
        #expect(board.cards(scope: scope, now: now) == [card])
        #expect(changed != asked && changed.count == 1)
        #expect(await board.requestMute(card, scope: scope, confirming: changed, now: now) == nil)
        #expect(center.pending.isEmpty && board.cards(scope: scope, now: now).isEmpty)
    }

    @Test func aMuteDuringThePendingReadCannotReopenTheConfirmationOrOfficialPage() async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        exchanges.body = reply([booking, closed])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first { $0.reminderKind == .bookingRelease })
        let id = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        try await center.inner.add(.init(id: id, fire: now, title: "", body: ""))
        #expect(board.officialPage(card, scope: scope, now: now) != nil)
        center.afterSnapshot = {
            LioReminderSettingsStore(defaults: store, scope: self.scope).edit { $0.set(.bookingRelease, .off) }
        }
        #expect(await board.requestMute(card, scope: scope, now: now) == nil)
        #expect(board.officialPage(card, scope: scope, now: now) == nil)
        #expect(board.cards(scope: scope, now: now).map(\.reminderKind) == [.closedDay])
        #expect(center.inner.pending == [id])
    }

    @Test func editingAnotherLevelCannotUndoACardMuteOrReviveALateResponse() async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let levels = LioReminderSettingsStore(defaults: store, scope: scope)
        exchanges.body = reply([booking, closed])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english,
                            now: now.addingTimeInterval(-1860), rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first { $0.reminderKind == .bookingRelease })
        var changed = false
        let previous = withObservationTracking { levels.load() } onChange: {
            MainActor.assumeIsolated { changed = true }
        }
        try #require(previous.level(.bookingRelease) == .inApp)
        center.duringAuthorization = { Issue.record("No notification authorization for an in-app card") }
        let late = LioTripReminderClient(baseURL: URL(string: "https://example.invalid")!,
                                        isCurrent: { true }, bearer: { "fixture" }) { request in
            #expect(await board.requestMute(card, scope: self.scope, now: self.now) == nil)
            #expect(changed && levels.load().level(.bookingRelease) == .off)
            levels.edit { $0.set(.weatherAlert, .off) }
            levels.edit { $0.leadMinutes = 90 }
            return (exchanges.body, HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!)
        }
        await board.refresh(client: late, scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        #expect(changed)
        #expect(levels.load().level(.bookingRelease) == .off && levels.load().level(.weatherAlert) == .off)
        #expect(levels.load().leadMinutes == 90)
        #expect(board.cards(scope: scope, now: now).map(\.reminderKind) == [.closedDay])
        #expect(center.inner.pending.isEmpty)
    }
}

extension LioReminderBoardTests {
    @Test func anOpenMutePromptCannotFollowAnIdenticalCardToAnotherAccount() async throws {
        let store = defaults(), exchanges = Exchanges(), center = SharedFakeNotificationCenter()
        let board = LioReminderBoard(defaults: store, center: center)
        let other = LioAttractionReminderScope(account: "B")
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        let a = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        let b = try #require(LioServerReminderPlanner.identifier(card, scope: other))
        for id in [a, b] { try await center.add(.init(id: id, fire: now, title: "", body: "")) }
        let prompt = try #require(await board.requestMute(card, scope: scope, now: now))
        try #require(prompt.count == 1)
        await board.refresh(client: client(exchanges), scope: other, profile: profile(), language: .english, now: now, rules: nil)
        try #require(board.cards(scope: other, now: now) == [card])
        #expect(await board.requestMute(card, scope: prompt.scope, confirming: prompt, now: now) == nil)
        #expect(board.officialPage(card, scope: scope, now: now) == nil)
        #expect(board.officialPage(card, scope: other, now: now) != nil)
        #expect(center.pending == [a, b])
        for owner in [scope, other] {
            #expect(LioReminderSettingsStore(defaults: store, scope: owner).load().level(.bookingRelease) == .inApp)
        }
    }
}

extension LioReminderBoardTests {
    /// Change the time after the call enters the scheduling line or inside the awaited pending read.
    @Test(arguments: ["queue", "prompt", "confirm", "direct"], [-0.05, 0.0, 0.05])
    func muteChecksExpiryAtCommit(_ phase: String, offset: TimeInterval) async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        let manual = scope.prefix + "beijing.palace-museum.2026-12-21"
        try await center.inner.add(.init(id: manual, fire: now, title: "", body: ""))
        let asking = phase == "prompt"
        let prompt = asking ? nil : await board.requestMute(card, scope: scope, now: now)
        if !asking { try #require(prompt?.count == 1) }
        let end = card.expiresAt.addingTimeInterval(offset)
        var instant = card.expiresAt.addingTimeInterval(-3)
        func clock() -> Date {
            defer { if phase == "queue" || phase == "direct" { instant = end } }
            return instant
        }
        var reads = 0
        center.afterSnapshot = {
            reads += 1
            if phase == "prompt" || phase == "confirm" { instant = end }
        }
        if phase == "direct" {
            await board.mute(card, scope: scope, language: .english, now: clock())
        } else {
            let result = await board.requestMute(card, scope: scope, confirming: prompt, now: clock())
            #expect((result != nil) == (asking && offset < 0))
        }
        let applied = !asking && offset < 0
        #expect(instant == end)
        #expect(center.inner.pending == (applied ? [] : [manual]))
        #expect(LioReminderSettingsStore(defaults: store, scope: scope).load().level(.bookingRelease)
                == (applied ? .off : .inApp))
        if phase == "queue" && offset >= 0 { #expect(reads == 0) }
    }

    @Test func aCancelledAndResetBookingRequiresAnotherMuteConfirmation() async throws {
        let store = defaults(), center = SharedFakeNotificationCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        try #require(await board.remind(card, scope: scope, language: .english, now: now) == .set)
        let old = try #require(await board.requestMute(card, scope: scope, now: now))
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        let rule = try #require(card.rule)
        let day = try #require(LioAttractionBookingRule.day(card.day))
        let request = try #require(scheduler.request(for: rule, visit: day, now: now, language: .english))
        await scheduler.cancel(request.id)
        try #require(await scheduler.schedule(request) == .scheduled)
        let again = await board.requestMute(card, scope: scope, confirming: old, now: now)
        #expect(center.pending == [request.id] && board.cards(scope: scope, now: now) == [card])
        let fresh = try #require(again)
        #expect(fresh.count == 1 && fresh != old)
        #expect(await board.requestMute(card, scope: scope, confirming: fresh, now: now) == nil)
        #expect(center.pending.isEmpty)
    }

    @Test func reopeningASettingDoesNotShowACancelledBookingAsSet() async throws {
        let store = defaults(), center = SharedFakeNotificationCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let settings = LioReminderSettingsStore(defaults: store, scope: scope)
        let sync = LioReminderSync(center: center, scope: scope, defaults: store)
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        try #require(await board.remind(card, scope: scope, language: .english, now: now) == .set)
        settings.edit { $0.set(.weatherAlert, .off) }
        LioReminderSettingsStore(defaults: store, scope: .init(account: "other")).edit { $0.set(.bookingRelease, .off) }
        #expect(board.outcome(for: card, scope: scope) == .set)
        for level in [LioReminderLevel.off, .inApp] {
            settings.edit { $0.set(.bookingRelease, level) }
            _ = try await sync.apply(settings: settings.load(), profile: profile(), rules: nil, now: now, language: .english)
        }
        #expect(center.pending.isEmpty && board.cards(scope: scope, now: now) == [card])
        #expect(board.outcome(for: card, scope: scope) == nil)
        #expect(await board.remind(card, scope: scope, language: .english, now: now) == .set)
        #expect(board.outcome(for: card, scope: scope) == .set && center.pending.count == 1)
    }
}

extension LioReminderBoardTests {
    @Test(arguments: ["waiting", "settings", "sibling", "off", "other-kind", "other-account", "reset", "denied-reset", "unchanged"])
    func aLaterPreferenceWinsOverAnEarlierMutePrompt(_ mode: String) async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let levels = LioReminderSettingsStore(defaults: store, scope: scope)
        let other = LioAttractionReminderScope(account: "B")
        let sync = LioReminderSync(center: center, scope: scope, defaults: store)
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        let rule = try #require(card.rule)
        let day = try #require(LioAttractionBookingRule.day(card.day))
        let request = try #require(scheduler.request(for: rule, visit: day, now: now, language: .english))
        let otherID = try #require(LioServerReminderPlanner.identifier(card, scope: other))
        try await center.inner.add(.init(id: otherID, fire: now, title: "", body: ""))
        try #require(await scheduler.schedule(request) == .scheduled)
        let prompt = try #require(await board.requestMute(card, scope: scope, now: now))
        try #require(prompt.count == 1)
        func syncPage() async throws {
            _ = try await sync.apply(settings: levels.load(), profile: profile(), rules: nil, now: now, language: .english)
        }
        switch mode {
        case "waiting", "off", "other-kind", "other-account":
            center.afterSnapshot = { [weak center] in
                center?.afterSnapshot = nil
                let target = LioReminderSettingsStore(defaults: store, scope: mode == "other-account" ? other : self.scope)
                let kind: LioReminderKind = mode == "other-kind" ? .closedDay : .bookingRelease
                target.edit { $0.set(kind, .off) }
                if mode != "off" { target.edit { $0.set(kind, .inApp) } }
            }
        case "settings", "sibling":
            if mode == "settings" {
                levels.edit { $0.set(.bookingRelease, .off) }
                try await syncPage()
            } else {
                let sibling = LioReminderBoard(defaults: store, center: center)
                await sibling.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english,
                                      now: now, rules: nil)
                let second = try #require(await sibling.requestMute(card, scope: scope, now: now))
                #expect(await sibling.requestMute(card, scope: scope, confirming: second, now: now) == nil)
            }
            try #require(center.inner.pending == [otherID])
            levels.edit { $0.set(.bookingRelease, .inApp) }
            try await syncPage()
            try #require(await scheduler.schedule(request) == .scheduled)
        case "reset", "denied-reset":
            await scheduler.cancel(request.id)
            center.granted = mode == "reset"
            try #require(await scheduler.schedule(request) == (center.granted ? .scheduled : .notAllowed))
        default: break
        }
        let response = await board.requestMute(card, scope: scope, confirming: prompt, now: now)
        center.afterSnapshot = nil
        if mode == "waiting" { try await syncPage(); try await syncPage() }
        if mode == "off" { try await syncPage() }
        let off = ["off", "other-kind", "other-account", "unchanged"].contains(mode)
        #expect(levels.load().level(.bookingRelease) == (off ? .off : .inApp))
        #expect(center.inner.pending.contains(request.id) == (!off && mode != "denied-reset"))
        #expect(center.inner.pending.contains(otherID))
        #expect((response != nil) == (mode == "reset"))
    }

    @Test(arguments: ["permission", "final-read", "denied", "other-account", "other-kind"])
    func anOldTapCannotRestoreASuccessAfterASettingRoundTrip(_ mode: String) async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let target = mode == "other-account" ? LioAttractionReminderScope(account: "B") : scope
        let kind: LioReminderKind = mode == "other-kind" ? .closedDay : .bookingRelease
        let levels = LioReminderSettingsStore(defaults: store, scope: target)
        let sync = LioReminderSync(center: center, scope: target, defaults: store)
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        let id = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        var changes = 0, writes = 0
        let roundTrip = { @MainActor in
            changes += 1
            for level in [LioReminderLevel.off, .inApp] {
                levels.edit { $0.set(kind, level) }
                _ = try await sync.apply(settings: levels.load(), profile: self.profile(), rules: nil, now: self.now,
                                         language: .english)
            }
        }
        center.duringAdd = { _ in writes += 1 }
        if mode == "final-read" {
            center.afterSnapshot = { [weak center] in
                guard let center, center.inner.pending.contains(id) else { return }
                center.afterSnapshot = nil
                do { try await roundTrip() } catch { Issue.record(error) }
            }
        } else {
            center.granted = mode != "denied"
            center.duringAuthorization = roundTrip
        }
        let result = await board.remind(card, scope: scope, language: .english, now: now)
        center.duringAuthorization = nil
        center.afterSnapshot = nil
        let unaffected = mode == "other-account" || mode == "other-kind"
        #expect(changes == 1 && writes == (unaffected || mode == "final-read" ? 1 : 0))
        #expect(center.inner.pending.contains(id) == unaffected)
        #expect((result == .set) == unaffected)
        #expect((board.outcome(for: card, scope: scope) == .set) == unaffected)
        if !unaffected {
            center.granted = true
            #expect(await board.remind(card, scope: scope, language: .english, now: now) == .set)
            #expect(center.inner.pending == [id])
        }
    }
}

extension LioReminderBoardTests {
    @Test(arguments: ["presented", "queue", "pending", "delivered", "add", "uncertain-add", "new-tap", "new-level"])
    func anOldActionCannotOutliveAChangedLevelOrBlockAFreshTap(_ phase: String) async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let levels = LioReminderSettingsStore(defaults: store, scope: scope)
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        let id = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        let presented = try #require(board.decision(for: card))
        var changes = 0
        func change() {
            changes += 1
            levels.edit { $0.set(.bookingRelease, phase == "new-level" ? .inAppAndNotify : .off) }
            levels.edit { $0.set(.bookingRelease, .inApp) }
        }
        switch phase {
        case "presented":
            change()
            #expect(await board.requestMute(card, scope: scope, presented: presented, now: now) == nil)
        case "queue":
            // The first clock read is inside the entry check, before the serialized work begins.
            func beforeQueue() -> Date {
                if changes == 0 { change() }
                return now
            }
            center.duringPendingRead = { Issue.record("A stale queued mute must not reach the centre") }
            #expect(await board.requestMute(card, scope: scope, now: beforeQueue()) == nil)
            center.duringPendingRead = nil
        case "pending", "new-level":
            center.afterSnapshot = { change() }
            #expect(await board.requestMute(card, scope: scope, now: now) == nil)
            center.afterSnapshot = nil
        case "delivered":
            center.duringDeliveredRead = { change() }
        case "add", "uncertain-add":
            center.duringAdd = { [weak center] id in
                change()
                if phase == "uncertain-add" {
                    try await center?.inner.add(.init(id: id, fire: self.now, title: "", body: ""))
                    throw SharedFakeNotificationCenter.AddFailed()
                }
            }
        default:
            center.duringAuthorization = { [weak center] in
                center?.duringAuthorization = nil
                change()
                #expect(await board.remind(card, scope: self.scope, language: .english, now: self.now) == .set)
            }
        }
        let stale = await board.remind(card, scope: scope, language: .english, now: now, presented: presented)
        #expect(changes == 1 && levels.load().level(.bookingRelease) == .inApp)
        #expect(stale != .set && board.decision(for: card) != presented)
        #expect(center.inner.pending.contains(id) == (phase == "new-tap"))
        #expect((board.outcome(for: card, scope: scope) == .set) == (phase == "new-tap"))
        center.duringAdd = nil
        center.duringDeliveredRead = nil
        if phase != "new-tap" {
            #expect(await board.remind(card, scope: scope, language: .english, now: now) == .set)
            #expect(center.inner.pending == [id])
        }
    }
}

extension LioReminderBoardTests {
    @Test func aFreshTapStillWaitsForTheEarlierRemovalAcrossASettingRoundTrip() async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let levels = LioReminderSettingsStore(defaults: store, scope: scope)
        let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: store)
        exchanges.body = reply([booking])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        let id = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        try #require(await board.remind(card, scope: scope, language: .english, now: now) == .set)
        var removals = 0
        center.duringRemove = { [weak center] key in
            guard let center else { return }
            removals += 1
            let previous = LioBookingIntent.current(key, in: center)
            #expect(key == id && previous.removal != nil)
            levels.edit { $0.set(.bookingRelease, .off) }
            levels.edit { $0.set(.bookingRelease, .inApp) }
            let next = LioBookingIntent.current(key, in: center)
            #expect(previous.cancelled && next !== previous && !next.cancelled)
            #expect(next.removal != nil)
        }
        await scheduler.cancel(id)
        center.duringRemove = nil
        #expect(removals == 1 && center.inner.pending.isEmpty)
        #expect(await board.remind(card, scope: scope, language: .english, now: now) == .set)
        #expect(center.inner.pending == [id] && board.outcome(for: card, scope: scope) == .set)
    }
}

extension LioReminderBoardTests {
    @Test(arguments: ["card", "settings", "late-reply"])
    func closedDayMuteRequiresAnotherTapAfterTheNextServerRead(_ source: String) async throws {
        let suite = "g2c.closed-day-mute.\(UUID().uuidString)"
        let store = try #require(UserDefaults(suiteName: suite))
        defer { store.removePersistentDomain(forName: suite) }
        let center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let settings = LioReminderSettingsStore(defaults: store, scope: scope)
        let choices = LioReminderCardChoices(defaults: store, scope: scope)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        let sync = LioReminderSync(center: center, scope: scope, defaults: store)
        exchanges.body = reply([closed])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        let id = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        try #require(await board.remind(card, scope: scope, language: .english, now: now) == .set)
        try #require(choices.remind == [card.dedupeKey] && ledger.load()[id] == card.dedupeKey)
        let prompt = try #require(await board.requestMute(card, scope: scope, now: now))
        try #require(prompt.count == 1 && center.inner.pending == [id])
        let next = now.addingTimeInterval(1860)
        var writes = 0, prompts = 0
        center.duringAdd = { _ in writes += 1 }
        center.duringAuthorization = { prompts += 1 }
        func turnOffAndReopen() async throws {
            if source == "settings" {
                settings.edit { $0.set(.closedDay, .off) }
                _ = try await sync.apply(settings: settings.load(), profile: profile(), rules: nil, now: now, language: .english)
            } else {
                let answer = await board.requestMute(card, scope: scope, confirming: prompt, now: now)
                #expect(answer == nil)
            }
            #expect(settings.load().level(.closedDay) == .off && board.cards(scope: scope, now: now).isEmpty)
            #expect(center.inner.pending.isEmpty && ledger.load().isEmpty)
            #expect(choices.remind.isEmpty)
            settings.edit { $0.set(.closedDay, .inApp) }
            _ = try await sync.apply(settings: settings.load(), profile: profile(), rules: nil, now: now, language: .english)
        }
        if source == "late-reply" {
            let late = LioTripReminderClient(baseURL: URL(string: "https://example.invalid")!,
                                            isCurrent: { true }, bearer: { "fixture" }) { request in
                exchanges.requests.append(request)
                try await turnOffAndReopen()
                return (exchanges.body, HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!)
            }
            await board.refresh(client: late, scope: scope, profile: profile(), language: .english, now: next, rules: nil)
        } else {
            try await turnOffAndReopen()
            await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: next, rules: nil)
        }
        #expect(exchanges.requests.count == 2 && exchanges.requests.last?.url?.query?.contains("closed_day") == true)
        #expect(board.cards(scope: scope, now: next) == [card] && board.outcome(for: card, scope: scope) == nil)
        #expect(writes == 0 && prompts == 0)
        #expect(center.inner.pending.isEmpty && ledger.load().isEmpty && choices.remind.isEmpty)
        #expect(await board.remind(card, scope: scope, language: .english, now: next) == .set)
        #expect(center.inner.pending == [id] && ledger.load() == [id: card.dedupeKey])
        #expect(choices.remind == [card.dedupeKey] && writes == 1 && prompts == 1)
    }
}

extension LioReminderBoardTests {
    @Test(arguments: [false, true])
    func onlyTheEditedAccountsClosedDayChoicesAreRevoked(reopenFromOlderBuild: Bool) async throws {
        let suite = "g2c.closed-day-choices.\(UUID().uuidString)"
        let store = try #require(UserDefaults(suiteName: suite))
        defer { store.removePersistentDomain(forName: suite) }
        let settings = LioReminderSettingsStore(defaults: store, scope: scope)
        let other = LioAttractionReminderScope(account: "B")
        let choices = LioReminderCardChoices(defaults: store, scope: scope)
        let otherChoices = LioReminderCardChoices(defaults: store, scope: other)
        let closedKeys = ["closed_day:beijing.palace-museum:2026-12-15", "closed_day:beijing.palace-museum:2026-12-22"]
        let unrelated = "last_service:line:2026-12-15"
        for saved in [choices, otherChoices] {
            for key in closedKeys + [unrelated] { saved.chooseReminder(key) }
            saved.dismiss(closedKeys[1])
            saved.dismiss(unrelated)
        }
        let original = choices.remind
        let dismissed = choices.dismissed
        settings.edit { $0.set(.weatherAlert, .off) }
        settings.edit { $0.set(.closedDay, .inAppAndNotify) }
        #expect(choices.remind == original && choices.dismissed == dismissed)
        if reopenFromOlderBuild {
            // The old build saved Off and removed pending notifications but left the choices behind.
            settings.save(.init(levels: [.closedDay: .off]))
        } else {
            settings.edit { $0.set(.closedDay, .off) }
            #expect(choices.remind == [unrelated])
        }
        let cold = try #require(UserDefaults(suiteName: suite))
        LioReminderSettingsStore(defaults: cold, scope: scope).edit { $0.set(.closedDay, .inApp) }
        let reopened = LioReminderCardChoices(defaults: cold, scope: scope)
        #expect(reopened.remind == [unrelated] && reopened.dismissed == dismissed)
        #expect(otherChoices.remind == original && otherChoices.dismissed == dismissed)
    }

    @Test(arguments: ["pending", "authorization", "add"])
    func anInterruptedClosedDayTapCannotRestoreTheChoiceAfterReopening(_ phase: String) async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let settings = LioReminderSettingsStore(defaults: store, scope: scope)
        let choices = LioReminderCardChoices(defaults: store, scope: scope)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        exchanges.body = reply([closed])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        let other = LioAttractionReminderScope(account: "B")
        let foreign = try #require(LioServerReminderPlanner.identifier(card, scope: other))
        let manual = scope.prefix + "beijing.palace-museum.2026-12-19"
        for id in [foreign, manual] { try await center.inner.add(.init(id: id, fire: now, title: "", body: "")) }
        var changes = 0
        func reopen() {
            changes += 1
            settings.edit { $0.set(.closedDay, .off) }
            settings.edit { $0.set(.closedDay, .inApp) }
        }
        switch phase {
        case "pending": center.afterSnapshot = { reopen() }
        case "authorization": center.duringAuthorization = { reopen() }
        default: center.duringAdd = { _ in reopen() }
        }
        let result = await board.remind(card, scope: scope, language: .english, now: now)
        center.afterSnapshot = nil
        center.duringAuthorization = nil
        center.duringAdd = nil
        #expect(result != .set && changes == 1 && choices.remind.isEmpty)
        center.duringAuthorization = { Issue.record("A withdrawn choice must not request authorization") }
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english,
                            now: now.addingTimeInterval(1860), rules: nil)
        #expect(choices.remind.isEmpty && ledger.load().isEmpty)
        #expect(center.inner.pending == [foreign, manual])
    }
}

extension LioReminderBoardTests {
    /// Hold the shared line until both edits have committed. Match the settings page's
    /// task chain and read the latest level inside the line, without timers or a real device.
    @Test(arguments: ["rapid", "no-revoke", "other-kind", "other-account", "completed", "no-proof"])
    func queuedSettingsOnlyWithdrawRevokedClosedDaysEvenOffline(_ mode: String) async throws {
        let suite = "g2c.closed-day-queue.\(UUID().uuidString)"
        let store = try #require(UserDefaults(suiteName: suite))
        defer { store.removePersistentDomain(forName: suite) }
        let center = InterleavingCenter(), exchanges = Exchanges()
        let board = LioReminderBoard(defaults: store, center: center)
        let settings = LioReminderSettingsStore(defaults: store, scope: scope)
        let choices = LioReminderCardChoices(defaults: store, scope: scope)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        let b = LioAttractionReminderScope(account: "B")
        let bSettings = LioReminderSettingsStore(defaults: store, scope: b)
        let bLedger = LioServerReminderLedger(defaults: store, scope: b)
        let bChoices = LioReminderCardChoices(defaults: store, scope: b)
        let target = mode == "other-account" ? b : scope
        let kind: LioReminderKind = mode == "other-kind" ? .weatherAlert : .closedDay
        let targetStore = LioReminderSettingsStore(defaults: store, scope: target)
        let sync = LioReminderSync(center: center, scope: target, defaults: store)
        exchanges.body = reply([closed])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        let id = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        let foreign = try #require(LioServerReminderPlanner.identifier(card, scope: b))
        let manual = scope.prefix + "beijing.palace-museum.2026-12-19"
        try #require(await board.remind(card, scope: scope, language: .english, now: now) == .set)
        bChoices.chooseReminder(card.dedupeKey)
        _ = try await LioReminderSync(center: center, scope: b, defaults: store)
            .apply(settings: bSettings.load(), profile: profile(), rules: nil, now: now,
                   language: .english, server: .records([card]))
        try await center.inner.add(.init(id: manual, fire: now, title: "", body: ""))
        if mode == "no-proof" { choices.clear() }
        let readKey = "closed_day:beijing.palace-museum:2026-12-22"
        choices.dismiss(readKey)
        try #require(center.inner.pending == [id, foreign, manual])
        try #require(ledger.load() == [id: card.dedupeKey] && bLedger.load() == [foreign: card.dedupeKey])
        var removed = [String](), added = [String](), auth = 0, offlineReads = 0
        var readLevels = [LioReminderLevel]()
        center.duringRemove = { removed.append($0) }
        center.duringAdd = { added.append($0) }
        center.duringAuthorization = { auth += 1 }

        let entered = AsyncStream<Void>.makeStream()
        let release = AsyncStream<Void>.makeStream()
        let firstStarted = AsyncStream<Void>.makeStream()
        let barrier = Task { @MainActor in
            await LioReminderSyncLine.run {
                entered.continuation.finish()
                for await _ in release.stream {}
            }
        }
        for await _ in entered.stream {}
        var previous: Task<Void, any Error>?
        func editPage(_ level: LioReminderLevel) {
            let preceding = previous
            let work = sync.editingSettings { $0.set(kind, level) }
            previous = Task { @MainActor in
                try await preceding?.value
                firstStarted.continuation.finish()
                try await LioReminderSyncLine.apply {
                    let current = targetStore.load()
                    readLevels.append(current.level(kind))
                    _ = try await work.apply(settings: current, profile: self.profile(), rules: nil,
                                             now: self.now, language: .english)
                }
            }
        }
        editPage(["no-revoke", "no-proof"].contains(mode) ? .inAppAndNotify : .off)
        for await _ in firstStarted.stream {}
        #expect(readLevels.isEmpty && removed.isEmpty && added.isEmpty)
        if mode == "completed" {
            release.continuation.finish()
            try await previous?.value
            try #require(!center.inner.pending.contains(id) && ledger.load().isEmpty)
            editPage(.inApp)
        } else {
            editPage(.inApp)
            #expect(readLevels.isEmpty && removed.isEmpty && added.isEmpty)
            release.continuation.finish()
        }
        await barrier.value
        try await previous?.value
        let expectA = !["rapid", "completed"].contains(mode)
        let expectB = mode != "other-account"
        let expected: Set<String> = Set([manual] + (expectA ? [id] : []) + (expectB ? [foreign] : []))
        let expectedRemovals = [id, foreign].filter { !expected.contains($0) }
        #expect(readLevels == (mode == "completed" ? [.off, .inApp] : [.inApp, .inApp]))
        #expect(settings.load().level(.closedDay) == .inApp)
        let beforeOffline = center.inner.pending
        let ledgerBefore = ledger.load()
        let bLedgerBefore = bLedger.load()
        #expect(beforeOffline == expected)
        #expect(ledgerBefore.isEmpty == !expectA && bLedgerBefore.isEmpty == !expectB)
        let offline = LioTripReminderClient(baseURL: URL(string: "https://example.invalid")!,
                                            isCurrent: { true }, bearer: { "fixture" }) { _ in
            offlineReads += 1
            throw URLError(.notConnectedToInternet)
        }
        let refreshAt = now.addingTimeInterval(1860)
        await board.refresh(client: offline, scope: scope, profile: profile(), language: .english, now: refreshAt, rules: nil)
        #expect(offlineReads == 1 && center.inner.pending == expected)
        #expect(ledger.load() == ledgerBefore && bLedger.load() == bLedgerBefore)
        #expect(removed == expectedRemovals && added.isEmpty && auth == 0)
        #expect(choices.dismissed == [readKey])
        #expect(choices.remind.contains(card.dedupeKey) == (expectA && mode != "no-proof"))
        #expect(bChoices.remind.contains(card.dedupeKey) == expectB)
        if mode == "rapid" || mode == "completed" {
            #expect(await board.remind(card, scope: scope, language: .english, now: refreshAt) == .set)
            #expect(center.inner.pending == [id, foreign, manual] && ledger.load() == [id: card.dedupeKey])
            #expect(choices.remind == [card.dedupeKey] && added == [id] && auth == 1)
        }
    }

    @Test func queuedClosedDayWithdrawalPreservesANewerExplicitTap() async throws {
        let store = defaults(), center = InterleavingCenter(), exchanges = Exchanges()
        let settings = LioReminderSettingsStore(defaults: store, scope: scope)
        let choices = LioReminderCardChoices(defaults: store, scope: scope)
        let ledger = LioServerReminderLedger(defaults: store, scope: scope)
        let board = LioReminderBoard(defaults: store, center: center)
        let sync = LioReminderSync(center: center, scope: scope, defaults: store)
        exchanges.body = reply([closed])
        await board.refresh(client: client(exchanges), scope: scope, profile: profile(), language: .english, now: now, rules: nil)
        let card = try #require(board.cards(scope: scope, now: now).first)
        let id = try #require(LioServerReminderPlanner.identifier(card, scope: scope))
        try #require(await board.remind(card, scope: scope, language: .english, now: now) == .set)
        let first = sync.editingSettings { $0.set(.closedDay, .off) }
        let second = sync.editingSettings { $0.set(.closedDay, .inApp) }
        try #require(choices.remind.isEmpty && center.inner.pending == [id])
        try #require(await board.remind(card, scope: scope, language: .english, now: now) == .set)
        var removals = 0
        center.duringRemove = { _ in removals += 1 }
        for work in [first, second] {
            _ = try await work.apply(settings: settings.load(), profile: profile(), rules: nil, now: now, language: .english)
        }
        #expect(removals == 0 && center.inner.pending == [id])
        #expect(choices.remind == [card.dedupeKey] && ledger.load() == [id: card.dedupeKey])
    }
}
