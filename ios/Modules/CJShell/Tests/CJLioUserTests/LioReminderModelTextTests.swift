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
