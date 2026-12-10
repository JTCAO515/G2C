import Foundation
import Testing
@testable import CJLioUser

/// A-6 (#2850) step 2: the train check on the reminder board and as a notification. The record is the phone's own
/// (the arrival number the traveller gave), so it shows and is scheduled without a trip the server keeps; the kind is
/// off until the traveller turns it on, like the plan says (A-1 §5).
@MainActor
struct LioTrainCheckBoardTests {
    private let scope = LioAttractionReminderScope(account: "6F1B0C52-4F2E-4C58-9E57-0C1B8E6A7D02")
    private let other = LioAttractionReminderScope(account: "1C0B7E2A-5D4F-4A8B-8F31-2E6D9B0C4A15")
    private let calendar = LioAttractionBookingRule.calendar

    private func at(_ day: String, _ hour: Int, _ minute: Int = 0) -> Date {
        calendar.date(bySettingHour: hour, minute: minute, second: 0, of: LioAttractionBookingRule.day(day)!)!
    }

    /// 08:00 Beijing time on 2026-12-08; the train runs on 2026-12-10.
    private var now: Date { at("2026-12-08", 8) }
    private var trainID: String { scope.prefix + LioReminderPlanner.trainKind + "G79.2026-12-10" }

    private func defaults(_ level: LioReminderLevel? = nil) -> UserDefaults {
        let name = "g2c.train-check.\(UUID().uuidString)"
        let defaults = UserDefaults(suiteName: name)!
        defaults.removePersistentDomain(forName: name)
        if let level {
            var settings = LioReminderSettings()
            settings.set(.trainCheck, level)
            LioReminderSettingsStore(defaults: defaults, scope: scope).save(settings)
        }
        return defaults
    }

    private func profile(number: String? = "G79", arrival: String? = "2026-12-10") -> LioTravelProfile {
        var profile = LioTravelProfile()
        profile.arrival = arrival.flatMap(LioTripDay.init)
        profile.arrivalNumber = number
        return profile
    }

    private final class Calls { var count = 0 }

    private func client(_ calls: Calls, signedIn: Bool = true) -> LioTripReminderClient {
        LioTripReminderClient(baseURL: URL(string: "https://api-beta.go2china.space")!, isCurrent: { signedIn },
                              bearer: { "t" }) { request in
            calls.count += 1
            return (Data(), HTTPURLResponse(url: request.url!, statusCode: 503, httpVersion: nil, headerFields: nil)!)
        }
    }

    private func refreshed(_ store: UserDefaults, center: SharedFakeNotificationCenter = .init(),
                           profile: LioTravelProfile? = nil, now: Date? = nil,
                           calls: Calls = .init()) async -> LioReminderBoard {
        let board = LioReminderBoard(defaults: store, center: center)
        await board.refresh(client: client(calls), scope: scope, profile: profile ?? self.profile(), language: .chinese,
                            now: now ?? self.now, rules: nil)
        return board
    }

    // MARK: - The number

    @Test func theProfileCarriesTheTripHomesArrivalNumber() {
        let home = LioTripHomeStore.Snapshot(profile: LioTripProfile(arrival: LioTripDay("2026-12-10"), stayDays: 5,
                                                                     cityID: nil, arrivalNumber: "g 79",
                                                                     startedAt: .distantPast))
        let read = LioTravelProfile.aggregate(tripHome: home, plans: [], nationality: nil, hotel: nil, showCard: nil,
                                              today: LioTripDay("2026-12-08")!)
        #expect(read.arrivalNumber == "G79")
        #expect(LioTravelNumberReminders.trainCheck(profile: read, now: now)?.key == "G79")
        #expect(LioTravelProfile.aggregate(tripHome: nil, plans: [], nationality: nil, hotel: nil, showCard: nil,
                                           today: LioTripDay("2026-12-08")!).arrivalNumber == nil)
    }

    @Test func aFlightNoNumberOrNoDayMakesNoTrainRecord() {
        #expect(LioReminderBoard.local(profile: profile(number: "CA982"), now: now).isEmpty)
        #expect(LioReminderBoard.local(profile: profile(number: nil), now: now).isEmpty)
        #expect(LioReminderBoard.local(profile: profile(arrival: nil), now: now).isEmpty)
        #expect(LioReminderBoard.local(profile: profile(), now: at("2026-12-11", 0)).isEmpty, "the day is over")
    }

    // MARK: - The card

    @Test func theCardShowsWithoutAServerTripOnceTheKindIsOn() async throws {
        let calls = Calls()
        let board = await refreshed(defaults(.inApp), calls: calls)
        #expect(calls.count == 0, "no trip the server keeps: nothing asked")
        let card = try #require(board.cards(scope: scope, now: now).first)
        #expect(board.cards(scope: scope, now: now).count == 1)
        #expect(card.reminderKind == .trainCheck && card.key == "G79" && card.day == "2026-12-10")
        #expect(LioReminderBoard.officialURL(card)?.host == "www.12306.cn")
        #expect(board.card(for: trainID, scope: scope, now: now) == card, "a notification opened finds its card")
    }

    @Test func theKindIsOffUntilTheTravellerTurnsItOn() async {
        let board = await refreshed(defaults())
        #expect(board.localRecords.count == 1)
        #expect(board.cards(scope: scope, now: now).isEmpty)
    }

    @Test func gotItPutsTheCardAwayAndAnotherAccountStartsEmpty() async throws {
        let store = defaults(.inApp)
        let board = await refreshed(store)
        board.dismiss(try #require(board.cards(scope: scope, now: now).first), scope: scope)
        #expect(board.cards(scope: scope, now: now).isEmpty)
        // Another account with no number: nothing of the last one's is left.
        await board.refresh(client: client(Calls()), scope: other, profile: profile(number: nil), language: .chinese,
                            now: now, rules: nil)
        #expect(board.localRecords.isEmpty)
    }

    // MARK: - The notification

    @Test func theNotificationIsAtSixPmTheDayBeforeInTheAppsWords() throws {
        let record = try #require(LioTravelNumberReminders.trainCheck(profile: profile(), now: now))
        let request = try #require(LioTravelNumberReminders.trainRequest(record, scope: scope, now: now, language: .chinese))
        #expect(request.id == trainID)
        #expect(request.fire == at("2026-12-09", 18))
        #expect(request.title == "明天的车次 G79")
        #expect(request.body.contains("12306") && request.body.contains("G79"))
        let english = try #require(LioTravelNumberReminders.trainRequest(record, scope: scope, now: now, language: .english))
        #expect(english.title == "Your train G79 is tomorrow")
        // A record after 18:00 the day before has no notification time.
        let late = try #require(LioTravelNumberReminders.trainCheck(profile: profile(), now: at("2026-12-09", 19)))
        #expect(LioTravelNumberReminders.trainRequest(late, scope: scope, now: at("2026-12-09", 19), language: .chinese) == nil)
    }

    @Test func theSyncSetsItOnlyWhenTheKindNotifies() async {
        let center = SharedFakeNotificationCenter()
        _ = await refreshed(defaults(.inAppAndNotify), center: center)
        #expect(center.pending == [trainID], "set without a trip the server keeps")

        let cardOnly = SharedFakeNotificationCenter(pending: [trainID])
        _ = await refreshed(defaults(.inApp), center: cardOnly)
        #expect(cardOnly.pending.isEmpty, "a card-only level takes the notification away")

        let late = SharedFakeNotificationCenter()
        let board = await refreshed(defaults(.inAppAndNotify), center: late, now: at("2026-12-09", 19))
        #expect(late.pending.isEmpty, "after 18:00 the day before: the card only")
        #expect(board.cards(scope: scope, now: at("2026-12-09", 19)).count == 1)
    }

    @Test func notThisKindAgainTakesTheNotificationAway() async throws {
        let store = defaults(.inAppAndNotify)
        let center = SharedFakeNotificationCenter()
        let board = await refreshed(store, center: center)
        #expect(center.pending == [trainID])
        let card = try #require(board.cards(scope: scope, now: now).first)
        #expect(await board.handSet(card, scope: scope) == 0, "nothing of the traveller's own goes with it")
        await board.mute(card, scope: scope, language: .chinese, now: now, profile: profile())
        #expect(center.pending.isEmpty)
        #expect(board.cards(scope: scope, now: now).isEmpty)
        #expect(LioReminderSettingsStore(defaults: store, scope: scope).load().level(.trainCheck) == .off)
    }

    @Test func nothingIsSetForAnAccountNoLongerSignedIn() async {
        let center = SharedFakeNotificationCenter()
        let board = LioReminderBoard(defaults: defaults(.inAppAndNotify), center: center)
        await board.refresh(client: client(Calls(), signedIn: false), scope: scope, profile: profile(),
                            language: .chinese, now: now, rules: nil)
        #expect(center.pending.isEmpty)
    }
}
