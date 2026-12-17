import Foundation
import Testing
@testable import CJLioUser

/// A-7 (#2851): the reminder cards can show the server's words (TRIP-REMINDERS.2), behind `G2CReminderModelTextEnabled`.
@MainActor struct LioReminderModelTextTests {
    private let scope = LioAttractionReminderScope(account: "A")
    private let now = Date(timeIntervalSince1970: 1_797_200_000)

    private func record(text: Any?) -> [String: Any] {
        var record: [String: Any] = [
            "version": "REMINDER-TRIGGER.1", "kind": "closed_day",
            "subject": ["trip_id": "trip-1", "item_id": "item-1", "key": "beijing.palace-museum"],
            "day": "2026-12-21", "fire_at": "2026-12-20T18:00:00+08:00", "expires_at": "2026-12-21T23:59:59+08:00",
            "level": "ask", "facts": ["visit_day": "2026-12-21"],
            "sources": [["title": "official", "url": "https://example.invalid/", "checked_at": "2026-12-07"]],
            "dedupe_key": "closed_day:beijing.palace-museum:2026-12-21", "proposal": ["dismiss", "mute_kind"],
        ]
        if let text { record["text"] = text }
        return record
    }

    private func words(_ changes: [String: Any] = [:]) -> [String: Any] {
        ["language": "zh", "title": "服务端标题", "body": "服务端正文。请以官方为准。", "by": "model"].merging(changes) { $1 }
    }

    private func body(version: String, text: Any?) -> Data {
        try! JSONSerialization.data(withJSONObject: [
            "version": version, "request_id": "r", "trip_id": "trip-1", "trip_version": 3, "triggers": [record(text: text)],
        ])
    }

    private let key = "closed_day:beijing.palace-museum:2026-12-21"

    @Test func onlyYESTurnsItOn() {
        #expect(LioReminderModelText.enabled(infoValue: "YES"))
        for value: Any? in [nil, "", "NO", "yes", "$(G2C_REMINDER_MODEL_TEXT_ENABLED)", true, 1] {
            #expect(!LioReminderModelText.enabled(infoValue: value))
        }
    }

    @Test func aWordedReplyGivesTheWordsByRecord() throws {
        let reply = try #require(LioTripRemindersReply(body(version: "TRIP-REMINDERS.2", text: words()), tripID: "trip-1", worded: true))
        #expect(reply.triggers.map(\.dedupeKey) == [key])
        #expect(reply.texts[key]?.body == "服务端正文。请以官方为准。")
    }

    @Test func aServerWithItsSwitchOffAnswersInPointOne() throws {
        let reply = try #require(LioTripRemindersReply(body(version: "TRIP-REMINDERS.1", text: nil), tripID: "trip-1", worded: true))
        #expect(reply.triggers.count == 1 && reply.texts.isEmpty)
    }

    @Test func pointTwoIsNotReadWhenItWasNotAskedFor() {
        #expect(LioTripRemindersReply(body(version: "TRIP-REMINDERS.2", text: words()), tripID: "trip-1") == nil)
    }

    @Test func wordsThatCannotBeShownLeaveTheRecordWithoutThem() throws {
        let bad: [Any?] = [nil, NSNull(), "text", words(["language": "fr"]), words(["title": "  "]), words(["title": "a\nb"]),
                           words(["body": ""]), words(["body": String(repeating: "字", count: 321)]), words(["by": "someone"])]
        for text in bad {
            let reply = try #require(LioTripRemindersReply(body(version: "TRIP-REMINDERS.2", text: text), tripID: "trip-1", worded: true))
            #expect(reply.triggers.count == 1 && reply.texts.isEmpty)
        }
    }

    @Test func textLimitsFollowTheReplyLanguageWithoutDroppingTheTrigger() throws {
        for (code, letter, titleMax, bodyMax) in [("zh", "字", 30, 140), ("en", "x", 80, 320)] {
            let title = String(repeating: letter, count: titleMax)
            let detail = String(repeating: letter, count: bodyMax)
            for (heading, content, valid) in [(title, detail, true), (title + letter, detail, false),
                                              (title, detail + letter, false), (title, detail + "\u{301}", false)] {
                let text = words(["language": code, "title": heading, "body": content])
                let reply = try #require(LioTripRemindersReply(body(version: "TRIP-REMINDERS.2", text: text),
                                                              tripID: "trip-1", worded: true))
                #expect(reply.triggers.map(\.dedupeKey) == [key])
                #expect((reply.texts[key] != nil) == valid)
            }
        }
    }

    private final class Seen { var urls: [URL] = [] }

    private func client(asks: Bool, seen: Seen, reply: Data) -> LioTripReminderClient {
        var client = LioTripReminderClient(baseURL: URL(string: "https://example.invalid")!, isCurrent: { true },
                                           bearer: { "fixture" }) { request in
            seen.urls.append(request.url!)
            return (reply, HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!)
        }
        client.asksForWords = asks
        return client
    }

    @Test func offTheRequestIsThePointOneRequest() async {
        let seen = Seen()
        _ = await client(asks: false, seen: seen, reply: body(version: "TRIP-REMINDERS.1", text: nil))
            .read(tripID: "trip-1", kinds: [.closedDay], language: .chinese)
        #expect(seen.urls.map(\.absoluteString) == ["https://example.invalid/v1/trip-reminders?trip_id=trip-1&kinds=closed_day"])
    }

    @Test func onTheRequestNamesTheVersionAndTheLanguage() async {
        for (language, code) in [(LioLanguage.chinese, "zh"), (.english, "en")] {
            let seen = Seen()
            _ = await client(asks: true, seen: seen, reply: body(version: "TRIP-REMINDERS.2", text: words()))
                .read(tripID: "trip-1", kinds: [.closedDay], language: language)
            #expect(seen.urls.map(\.absoluteString) == ["https://example.invalid/v1/trip-reminders?trip_id=trip-1&kinds=closed_day&version=TRIP-REMINDERS.2&language=" + code])
        }
    }

    @Test func ticketWordsGiveWayAtTheReleaseAndToAPhoneInAnotherTimeZone() async throws {
        let suite = "g2c.reminder-model-text.\(UUID().uuidString)"
        let defaults = try #require(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let board = LioReminderBoard(defaults: defaults, center: SharedFakeNotificationCenter())
        let booking: [String: Any] = [
            "version": "REMINDER-TRIGGER.1", "kind": "booking_release",
            "subject": ["trip_id": "trip-1", "item_id": "item-1", "key": "beijing.palace-museum"],
            "day": "2026-12-25", "fire_at": "2026-12-18T19:50:00+08:00", "expires_at": "2026-12-25T23:59:59+08:00",
            "level": "notify", "facts": ["opens_at": "2026-12-18T20:00:00+08:00"],
            "sources": [["title": "official", "url": "https://example.invalid/", "checked_at": "2026-12-07"]],
            "dedupe_key": "booking_release:beijing.palace-museum:2026-12-25", "proposal": ["dismiss", "mute_kind"],
            "text": words(),
        ]
        let reply = try JSONSerialization.data(withJSONObject: [
            "version": "TRIP-REMINDERS.2", "request_id": "r", "trip_id": "trip-1", "trip_version": 3, "triggers": [booking],
        ])
        var profile = LioTravelProfile()
        profile.currentTrip = .init(id: "trip-1", version: 3, fromServer: true)
        await board.refresh(client: client(asks: true, seen: Seen(), reply: reply), scope: scope, profile: profile,
                            language: .chinese, now: now, rules: nil)
        let trigger = try #require(board.records.first)
        let opens = try #require(trigger.opensAt)
        let beijing = try #require(TimeZone(identifier: "Asia/Shanghai"))
        let london = try #require(TimeZone(identifier: "Europe/London"))
        #expect(board.serverText(for: trigger, language: .chinese, now: opens.addingTimeInterval(-60), local: beijing) != nil)
        #expect(board.serverText(for: trigger, language: .chinese, now: opens.addingTimeInterval(-60), local: london) == nil)
        #expect(board.serverText(for: trigger, language: .chinese, now: opens, local: beijing) == nil)
    }

    @Test(arguments: [LioLanguage.chinese, .english])
    func unverifiedLastServiceShowsLocalPlannedDepartureOnlyOnTheCard(language: LioLanguage) async throws {
        let beijing = try #require(TimeZone(identifier: "Asia/Shanghai"))
        let london = try #require(TimeZone(identifier: "Europe/London"))
        let day = "2026-12-14"
        for (date, departure, localTime) in [(day, "22:30", "14:30"),
                                             ("2026-12-15", "00:30", language.text("12/14 16:30", "12月14日 16:30"))] {
            let suite = "g2c.reminder-model-text.\(UUID().uuidString)"
            let defaults = try #require(UserDefaults(suiteName: suite))
            defer { defaults.removePersistentDomain(forName: suite) }
            let center = SharedFakeNotificationCenter()
            let board = LioReminderBoard(defaults: defaults, center: center)
            var service = LioServerReminderTests.record(kind: "last_service", key: "a>b", day: day, fire: nil,
                dedupe: "last_service:a>b:\(day):unverified", proposal: ["review_change", "dismiss", "mute_kind"])
            service["expires_at"] = "\(date)T\(departure):00+08:00"
            service["level"] = "ask"
            service["facts"] = ["day": day, "planned_departure": departure, "last_departure": NSNull()] as [String: Any]
            service["sources"] = [] as [String]
            let title = language.text("Last service unverified", "末班时间未核实")
            let detail = language.text("You leave at \(departure) Beijing time. Check the last service.",
                                       "你计划于北京时间 \(departure) 出发。请核实末班时间。")
            service["text"] = words(["language": LioReminderServerText.code(language), "title": title, "body": detail])
            let data = try JSONSerialization.data(withJSONObject: [
                "version": "TRIP-REMINDERS.2", "request_id": "r", "trip_id": "trip-1", "trip_version": 3, "triggers": [service],
            ])
            var profile = LioTravelProfile()
            profile.currentTrip = .init(id: "trip-1", version: 3, fromServer: true)
            await board.refresh(client: client(asks: true, seen: Seen(), reply: data), scope: scope,
                                profile: profile, language: language, now: now, rules: nil)
            let trigger = try #require(board.cards(scope: scope, now: now).first)
            let away = try #require(board.serverText(for: trigger, language: language, now: now, local: london))
            #expect(away.title == title && away.body.hasPrefix(detail))
            #expect(away.body.contains(language.text("planned departure in local time is \(localTime)", "计划于 \(localTime) 出发")))
            #expect(board.serverText(for: trigger, language: language, now: now, local: beijing)?.body == detail)
            #expect(trigger.lastServiceTime == nil && trigger.fireAt == nil && !trigger.offersReminder)
            #expect(LioServerReminderPlanner.identifier(trigger, scope: scope) == nil && center.pending.isEmpty)
        }
    }

    @Test func theBoardHasTheWordsOnlyInTheLanguageOnScreen() async throws {
        let suite = "g2c.reminder-model-text.\(UUID().uuidString)"
        let defaults = try #require(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let board = LioReminderBoard(defaults: defaults, center: SharedFakeNotificationCenter())
        var profile = LioTravelProfile()
        profile.currentTrip = .init(id: "trip-1", version: 3, fromServer: true)
        let reply = body(version: "TRIP-REMINDERS.2", text: words())
        await board.refresh(client: client(asks: true, seen: Seen(), reply: reply), scope: scope, profile: profile,
                            language: .chinese, now: now, rules: nil)
        let trigger = try #require(board.records.first)
        #expect(board.serverText(for: trigger, language: .chinese)?.title == "服务端标题")
        #expect(board.serverText(for: trigger, language: .english) == nil)
        let other = LioAttractionReminderScope(account: "B")
        var elsewhere = LioTravelProfile()
        elsewhere.currentTrip = .init(id: "trip-2", version: 1, fromServer: true)
        await board.refresh(client: client(asks: false, seen: Seen(), reply: Data()), scope: other, profile: elsewhere,
                            language: .chinese, now: now, rules: nil)
        #expect(board.serverText(for: trigger, language: .chinese) == nil)
    }
}
