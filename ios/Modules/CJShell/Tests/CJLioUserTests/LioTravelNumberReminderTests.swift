import Foundation
import Testing
@testable import CJLioUser

/// A-6 (#2850): the arrival number read as a train or a flight, the train check, and flight changes from recorded
/// FLIGHTS.1 rows. No network: every flight reply here is a recorded shape with synthetic values.
struct LioTravelNumberReminderTests {
    private let calendar = LioAttractionBookingRule.calendar
    private let arrival = LioTripDay("2026-12-14")!

    private func at(_ day: String, _ hour: Int, _ minute: Int = 0) -> Date {
        calendar.date(bySettingHour: hour, minute: minute, second: 0, of: LioAttractionBookingRule.day(day)!)!
    }

    /// A FLIGHTS.1 item as the server sends it (the fields `variflight_tools._flight` forwards).
    private func row(_ fields: [String: String]) throws -> LioFlightStatus {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        var item: [String: String] = ["flight_number": "CA982"]
        item.merge(fields) { $1 }
        return try decoder.decode(LioFlightStatus.self, from: JSONSerialization.data(withJSONObject: item))
    }

    // MARK: the number

    @Test(arguments: [
        ("G1", LioTravelNumber.train("G1")), ("d3125", .train("D3125")), ("1461", .train("1461")),
        ("G1234", .train("G1234")),
        // Reminders 974: a flight of a two-character airline code and four digits or fewer, like Cambodia Angkor Air's
        // K6123, reads as a train; its card only sends the traveller to 12306, and nothing is sent anywhere.
        ("Ｋ６１２３", .train("K6123")),
        ("CA982", .flight("CA982")), ("mu 5102", .flight("MU5102")), ("9C8888", .flight("9C8888")),
        ("G52687", .flight("G52687")), ("CXA", nil),
    ])
    func theShapeDecides(_ raw: String, _ expected: LioTravelNumber?) {
        #expect(LioTravelNumber(raw) == expected)
    }

    @Test func nothingOrNonsenseIsNeither() {
        #expect(LioTravelNumber(nil) == nil)
        #expect(LioTravelNumber("") == nil)
        #expect(LioTravelNumber("12345") == nil)
        #expect(LioTravelNumber("ABCDEFG") == nil)
    }

    // MARK: train_check

    @Test func theTrainCheckFiresAtSixTheEveningBefore() throws {
        let record = try #require(LioTravelNumberReminders.trainCheck(number: "G79", day: arrival, tripID: "t",
                                                                      now: at("2026-12-10", 9)))
        #expect(record.fireAt == at("2026-12-13", 18))
        #expect(record.expiresAt == calendar.date(bySettingHour: 23, minute: 59, second: 59,
                                                  of: LioAttractionBookingRule.day("2026-12-14")!))
        #expect(record.dedupeKey == "train_check:G79:2026-12-14")
        #expect(record.facts == ["train_number": .text("G79"), "departure_day": .text("2026-12-14")])
        #expect(record.proposal == ["open_official", "dismiss", "mute_kind"])
        #expect(record.sources.map(\.url) == ["https://www.12306.cn/en/index.html"])
        #expect(record.level == "notify" && record.kind == LioTravelNumberReminders.trainKind)
    }

    @Test func afterSixItIsACardUntilTheDayEnds() {
        let late = LioTravelNumberReminders.trainCheck(number: "G79", day: arrival, now: at("2026-12-13", 18, 1))
        #expect(late != nil && late?.fireAt == nil)
        #expect(LioTravelNumberReminders.trainCheck(number: "G79", day: arrival, now: at("2026-12-14", 23)) != nil)
        #expect(LioTravelNumberReminders.trainCheck(number: "G79", day: arrival, now: at("2026-12-15", 0, 1)) == nil)
    }

    @Test func theRecordReadsBackAsTheServerFormat() throws {
        let record = try #require(LioTravelNumberReminders.trainCheck(number: "G79", day: arrival,
                                                                      now: at("2026-12-10", 9)))
        let back = try #require(LioReminderTrigger(record: record.jsonObject()))
        #expect(back == record)
        #expect(back.reminderKind == .trainCheck)
    }

    // MARK: flight_change

    @Test func aCancelledFlightIsSaid() throws {
        let reply = try row(["status": "取消", "planned_departure": "2026-12-13 23:50:00"])
        let record = try #require(LioTravelNumberReminders.flightChange(reply, baseline: nil, arrival: arrival,
                                                                        now: at("2026-12-13", 20)))
        #expect(record.dedupeKey == "flight_change:CA982:2026-12-14:cancelled")
        #expect(record.facts["status"] == .text("取消"))
        #expect(record.facts["scheduled_departure"] == .text("2026-12-13 23:50:00"))
        #expect(record.facts["new_departure"] == nil)
        #expect(record.fireAt == nil)
        #expect(record.proposal == ["dismiss", "mute_kind"])
        #expect(record.sources.first?.title == "飞常准")
        #expect(LioReminderTrigger(record: record.jsonObject()) == record)
    }

    @Test(arguments: [("2026-12-14 00:20:00", 30, true), ("2026-12-14 00:19:00", 29, false),
                      ("2026-12-13 23:20:00", -30, true), ("2026-12-13 23:50:00", 0, false)])
    func aDepartureMovedThirtyMinutesIsSaid(_ planned: String, _ minutes: Int, _ said: Bool) throws {
        let reply = try row(["status": "计划", "planned_departure": planned])
        let record = LioTravelNumberReminders.flightChange(reply, baseline: "2026-12-13 23:50:00", arrival: arrival,
                                                           now: at("2026-12-13", 12))
        #expect((record != nil) == said)
        if let record {
            #expect(record.facts["delay_minutes"] == .number(minutes))
            #expect(record.facts["new_departure"] == .text(planned))
            #expect(record.variant == "moved-" + planned.filter(\.isNumber).prefix(12))
        }
    }

    @Test func aDelayedStatusIsSaidWithoutMinutes() throws {
        let reply = try row(["status": "延误", "planned_departure": "2026-12-13 23:50:00"])
        let record = try #require(LioTravelNumberReminders.flightChange(reply, baseline: "2026-12-13 23:50:00",
                                                                        arrival: arrival, now: at("2026-12-13", 20)))
        #expect(record.dedupeKey == "flight_change:CA982:2026-12-14:delayed")
        #expect(record.facts["delay_minutes"] == nil && record.facts["new_departure"] == nil)
        #expect(record.facts["status"] == .text("延误"))
    }

    @Test func timesThatCannotBeComparedSayNothing() throws {
        for planned in ["00:40", "", "计划"] {
            let reply = try row(["status": "计划", "planned_departure": planned])
            #expect(LioTravelNumberReminders.flightChange(reply, baseline: "23:50", arrival: arrival,
                                                          now: at("2026-12-13", 12)) == nil)
        }
        let plain = try row([:])
        #expect(LioTravelNumberReminders.flightChange(plain, baseline: nil, arrival: arrival,
                                                      now: at("2026-12-13", 12)) == nil)
    }

    @Test func afterTheArrivalDayNothingIsSaid() throws {
        let reply = try row(["status": "取消"])
        #expect(LioTravelNumberReminders.flightChange(reply, baseline: nil, arrival: arrival,
                                                      now: at("2026-12-15", 0, 1)) == nil)
    }

    // MARK: when to check

    @Test func beforeAnyReplyOnlyTwoChecksFromNoonTheDayBefore() {
        var watch = LioFlightWatch(number: "CA982", day: "2026-12-14")
        #expect(!LioTravelNumberReminders.flightCheckDue(watch, arrival: arrival, now: at("2026-12-13", 11, 59)))
        #expect(LioTravelNumberReminders.flightCheckDue(watch, arrival: arrival, now: at("2026-12-13", 12)))
        #expect(!LioTravelNumberReminders.flightCheckDue(watch, arrival: arrival, now: at("2026-12-15", 0)))

        watch.record(nil, at: at("2026-12-13", 12), departureInChina: false)
        #expect(!LioTravelNumberReminders.flightCheckDue(watch, arrival: arrival, now: at("2026-12-13", 13, 59)))
        #expect(LioTravelNumberReminders.flightCheckDue(watch, arrival: arrival, now: at("2026-12-13", 14)))
        watch.record(nil, at: at("2026-12-13", 14), departureInChina: false)
        #expect(!LioTravelNumberReminders.flightCheckDue(watch, arrival: arrival, now: at("2026-12-13", 16)))
    }

    @Test func checksStayTwoHoursApartAndSixAtMost() throws {
        var watch = LioFlightWatch(number: "CA982", day: "2026-12-14")
        let reply = try row(["planned_departure": "2026-12-14 09:30:00", "planned_arrival": "2026-12-14 11:40:00"])
        for hour in [10, 12, 14, 16, 18, 20] { watch.record(reply, at: at("2026-12-13", hour), departureInChina: true) }
        #expect(watch.checks.count == 6)
        #expect(!LioTravelNumberReminders.flightCheckDue(watch, arrival: arrival, now: at("2026-12-13", 23)))
    }

    @Test func aChineseDepartureNarrowsTheWindowToTheDayBeforeTakeOff() throws {
        var watch = LioFlightWatch(number: "CA982", day: "2026-12-14")
        watch.record(try row(["planned_departure": "2026-12-14 09:30:00"]), at: at("2026-12-13", 0),
                     departureInChina: true)
        #expect(watch.baseline == "2026-12-14 09:30:00")
        #expect(watch.departsAt == at("2026-12-14", 9, 30))
        #expect(!LioTravelNumberReminders.flightCheckDue(watch, arrival: arrival, now: at("2026-12-13", 9, 29)))
        #expect(LioTravelNumberReminders.flightCheckDue(watch, arrival: arrival, now: at("2026-12-13", 9, 30)))
        #expect(!LioTravelNumberReminders.flightCheckDue(watch, arrival: arrival, now: at("2026-12-14", 9, 30)))

        // A later reply moves take-off; the baseline stays the first one seen.
        watch.record(try row(["planned_departure": "2026-12-14 11:00:00"]), at: at("2026-12-13", 12),
                     departureInChina: true)
        #expect(watch.baseline == "2026-12-14 09:30:00")
        #expect(watch.departsAt == at("2026-12-14", 11))
    }

    @Test func aForeignDepartureUsesTheLandingInChina() throws {
        var watch = LioFlightWatch(number: "CA982", day: "2026-12-14")
        watch.record(try row(["planned_departure": "2026-12-13 23:00:00", "planned_arrival": "2026-12-14 16:00:00"]),
                     at: at("2026-12-13", 12), departureInChina: false)
        #expect(watch.baseline == "2026-12-13 23:00:00" && watch.departsAt == nil)
        #expect(watch.arrivesAt == at("2026-12-14", 16))
        #expect(LioTravelNumberReminders.flightCheckDue(watch, arrival: arrival, now: at("2026-12-14", 15)))
        #expect(!LioTravelNumberReminders.flightCheckDue(watch, arrival: arrival, now: at("2026-12-14", 16)))
        // 36 hours before landing at the earliest.
        var early = LioFlightWatch(number: "CA982", day: "2026-12-14")
        early.arrivesAt = at("2026-12-14", 16)
        #expect(!LioTravelNumberReminders.flightCheckDue(early, arrival: arrival, now: at("2026-12-13", 3, 59)))
        #expect(LioTravelNumberReminders.flightCheckDue(early, arrival: arrival, now: at("2026-12-13", 4)))
    }

    @Test func cancelledComesBeforeMovedAndMovedBeforeDelayed() throws {
        let both = try row(["status": "取消", "planned_departure": "2026-12-14 11:00:00"])
        #expect(LioTravelNumberReminders.flightChange(both, baseline: "2026-12-14 09:30:00", arrival: arrival,
                                                      now: at("2026-12-13", 12))?.variant == "cancelled")
        let movedAndDelayed = try row(["status": "延误", "planned_departure": "2026-12-14 11:00:00"])
        let moved = try #require(LioTravelNumberReminders.flightChange(movedAndDelayed, baseline: "2026-12-14 09:30:00",
                                                                       arrival: arrival, now: at("2026-12-13", 12)))
        #expect(moved.variant == "moved-202612141100")
        #expect(LioReminderTrigger(record: moved.jsonObject()) == moved)
        #expect(LioReminderCardWords(trigger: moved, language: .chinese).detail.contains("起飞时间有变"))
    }

    @MainActor @Test func anotherFlightOrAnotherWatchSaysNothing() async {
        var other = LioFlightWatch(number: "MU5102", day: "2026-12-14")
        var calls = 0
        let none = await LioTravelNumberReminders.checkFlight(number: "CA982", arrival: arrival, watch: &other,
                                                              enabled: true, departureInChina: true,
                                                              now: at("2026-12-13", 12)) { _ in
            calls += 1
            throw LioTransportRelayFailure.lookupUnavailable
        }
        #expect(none == nil && calls == 0 && other.checks.isEmpty)
        var watch = LioFlightWatch(number: "CA982", day: "2026-12-14")
        let body = try! JSONSerialization.data(withJSONObject: [
            "version": "FLIGHTS.1", "source": "VariFlight", "date": "2026-12-14", "more": false,
            "items": [["flight_number": "CA981", "status": "取消"]]])
        let wrong = await LioTravelNumberReminders.checkFlight(number: "CA982", arrival: arrival, watch: &watch,
                                                               enabled: true, departureInChina: true,
                                                               now: at("2026-12-13", 12)) { query in
            try #require(LioTransportRelayClient.decodeFlights(body, for: query))
        }
        #expect(wrong == nil && watch.checks.count == 1)
    }

    // MARK: #2850 acceptance: five flight cases from recorded FLIGHTS.1 replies, and a train card without status

    /// A FLIGHTS.1 reply as the relay sends it (shape of `contracts/api/FLIGHTS.1.md`; synthetic values).
    private static func recorded(_ status: String?, planned: String = "2026-12-14 09:30:00") -> Data {
        var item: [String: Any] = ["flight_number": "CA982", "departure": "PEK", "arrival": "PVG",
                                   "planned_departure": planned, "planned_arrival": "2026-12-14 11:40:00"]
        if let status { item["status"] = status }
        return try! JSONSerialization.data(withJSONObject: ["version": "FLIGHTS.1", "source": "VariFlight",
                                                            "date": "2026-12-14", "more": false, "items": [item]])
    }

    private enum Lookup { case reply(Data), failure(LioTransportRelayFailure) }

    @MainActor
    private func check(_ lookup: Lookup, enabled: Bool = true, watch: inout LioFlightWatch,
                       now: Date) async -> (LioReminderTrigger?, Int) {
        var calls = 0
        let record = await LioTravelNumberReminders.checkFlight(
            number: "CA982", arrival: arrival, watch: &watch, enabled: enabled, departureInChina: true, now: now
        ) { query in
            calls += 1
            #expect(query == LioFlightQuery(number: "CA982", day: "2026-12-14"))
            switch lookup {
            case .reply(let body):
                guard let result = LioTransportRelayClient.decodeFlights(body, for: query) else {
                    throw LioTransportRelayFailure.lookupUnavailable
                }
                return result
            case .failure(let failure): throw failure
            }
        }
        return (record, calls)
    }

    @MainActor @Test func onTimeSaysNothing() async {
        var watch = LioFlightWatch(number: "CA982", day: "2026-12-14")
        let (record, calls) = await check(.reply(Self.recorded("计划")), watch: &watch, now: at("2026-12-13", 12))
        #expect(record == nil && calls == 1)
        #expect(watch.baseline == "2026-12-14 09:30:00" && watch.checks.count == 1)
    }

    @MainActor @Test func delayedSaysDelayed() async throws {
        var watch = LioFlightWatch(number: "CA982", day: "2026-12-14")
        let (record, _) = await check(.reply(Self.recorded("延误")), watch: &watch, now: at("2026-12-13", 12))
        #expect(try #require(record).variant == "delayed")
    }

    @MainActor @Test func aLaterDepartureThanFirstSeenIsSaid() async throws {
        var watch = LioFlightWatch(number: "CA982", day: "2026-12-14")
        _ = await check(.reply(Self.recorded("计划")), watch: &watch, now: at("2026-12-13", 12))
        let (record, _) = await check(.reply(Self.recorded("计划", planned: "2026-12-14 10:15:00")), watch: &watch,
                                      now: at("2026-12-13", 14))
        let moved = try #require(record)
        #expect(moved.facts["delay_minutes"] == .number(45))
        #expect(moved.facts["scheduled_departure"] == .text("2026-12-14 09:30:00"))
    }

    @MainActor @Test func cancelledSaysCancelled() async throws {
        var watch = LioFlightWatch(number: "CA982", day: "2026-12-14")
        let (record, _) = await check(.reply(Self.recorded("取消")), watch: &watch, now: at("2026-12-13", 12))
        #expect(try #require(record).variant == "cancelled")
    }

    @MainActor @Test(arguments: [LioTransportRelayFailure.quotaExceeded, .lookupUnavailable, .timedOut, .offline,
                                 .unavailableForAccount, .signInRequired])
    func aFailedLookupSaysNothingAndStillCounts(_ failure: LioTransportRelayFailure) async {
        var watch = LioFlightWatch(number: "CA982", day: "2026-12-14")
        let (record, calls) = await check(.failure(failure), watch: &watch, now: at("2026-12-13", 12))
        #expect(record == nil && calls == 1 && watch.checks.count == 1 && watch.baseline == nil)
        let (garbled, _) = await check(.reply(Data("{}".utf8)), watch: &watch, now: at("2026-12-13", 14))
        #expect(garbled == nil && watch.checks.count == 2)
    }

    @MainActor @Test func offSendsNothing() async {
        var watch = LioFlightWatch(number: "CA982", day: "2026-12-14")
        let (record, calls) = await check(.reply(Self.recorded("取消")), enabled: false, watch: &watch,
                                          now: at("2026-12-13", 12))
        #expect(record == nil && calls == 0 && watch.checks.isEmpty)
    }

    @Test(arguments: [LioLanguage.english, .chinese])
    func theTrainCardShowsNoStatus(_ language: LioLanguage) throws {
        let record = try #require(LioTravelNumberReminders.trainCheck(number: "G79", day: arrival,
                                                                      now: at("2026-12-10", 9)))
        let words = LioReminderCardWords(trigger: record, language: language, now: at("2026-12-10", 9))
        let text = (words.title + " " + words.detail).lowercased()
        #expect(text.contains("g79") && text.contains("12306"))
        for status in ["delay", "cancel", "on time", "late", "延误", "取消", "停运", "晚点", "正点", "准点", "停售", "余票"] {
            #expect(!text.contains(status), "\(status)")
        }
        #expect(!record.facts.keys.contains("status"))
    }

    @Test(arguments: [("cancelled", "已取消", "cancelled"), ("delayed", "延误", "delayed")])
    func theFlightCardSaysOnlyWhatTheSupplierSaid(_ status: String, _ zh: String, _ en: String) throws {
        let reply = try row(["status": status == "cancelled" ? "取消" : "延误"])
        let record = try #require(LioTravelNumberReminders.flightChange(reply, baseline: nil, arrival: arrival,
                                                                        now: at("2026-12-13", 12)))
        #expect(LioReminderCardWords(trigger: record, language: .chinese).detail.contains(zh))
        #expect(LioReminderCardWords(trigger: record, language: .english).detail.contains(en))
        let digits = LioReminderCardWords(trigger: record, language: .chinese).detail.filter(\.isNumber)
        #expect(digits.isEmpty)
    }
}

