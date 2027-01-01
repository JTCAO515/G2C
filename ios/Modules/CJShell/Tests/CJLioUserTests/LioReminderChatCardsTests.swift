import Foundation
import Testing
@testable import CJLioUser

/// A-8 (#2852): the reminder proposals in the chat. They are the trip home's cards from the same board.
@MainActor struct LioReminderChatCardsTests {
    private let scope = LioAttractionReminderScope(account: "6F1B0C52-4F2E-4C58-9E57-0C1B8E6A7D01")
    /// 08:00 Beijing time on 2026-12-08.
    private var now: Date {
        LioAttractionBookingRule.calendar.date(bySettingHour: 8, minute: 0, second: 0,
                                               of: LioAttractionBookingRule.day("2026-12-08")!)!
    }

    private func defaults() -> UserDefaults {
        let name = "g2c.reminder-chat.\(UUID().uuidString)"
        let defaults = UserDefaults(suiteName: name)!
        defaults.removePersistentDomain(forName: name)
        return defaults
    }

    private var profile: LioTravelProfile {
        var profile = LioTravelProfile()
        profile.currentTrip = .init(id: "trip-1", version: 3, fromServer: true)
        return profile
    }

    private func board(_ defaults: UserDefaults) async -> LioReminderBoard {
        let records: [[String: Any]] = [
            LioServerReminderTests.record(),
            LioServerReminderTests.record(kind: "closed_day", day: "2026-12-15", fire: "2026-12-14T18:00:00+08:00"),
        ]
        let body = try! JSONSerialization.data(withJSONObject: ["version": "TRIP-REMINDERS.1", "request_id": "r",
                                                                "trip_id": "trip-1", "trip_version": 3, "triggers": records])
        let client = LioTripReminderClient(baseURL: URL(string: "https://api-beta.go2china.space")!, isCurrent: { true },
                                           bearer: { "t" }) { request in
            (body, HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!)
        }
        let board = LioReminderBoard(defaults: defaults, center: SharedFakeNotificationCenter())
        await board.refresh(client: client, scope: scope, profile: profile, language: .chinese, now: now, rules: nil)
        return board
    }

    @Test func withTheHeaderSwitchOffNothingIsReadForASend() {
        #expect(!LioReminderMutedKinds.enabled(infoValue: nil))
        #expect(!LioReminderMutedKinds.enabled(infoValue: "NO"))
        #expect(LioReminderMutedKinds.enabled(infoValue: "YES"))
        let account = UUID()
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(account.uuidString)
        #expect(LioReminderMutedKinds.provider(account: account, messageDirectory: root, isCurrent: { true },
                                                enabled: false, defaults: defaults()) == nil)
    }

    @Test func noChoiceDoesNotShareEvenTheDefaultMutedKinds() throws {
        let account = UUID()
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(account.uuidString)
        let read = LioReminderMutedKinds.provider(account: account, messageDirectory: root, isCurrent: { true },
                                                  enabled: true, defaults: defaults())
        let provider = try #require(read)
        #expect(provider().isEmpty)
    }

    @Test func aSendReadsTheKindsThatAreOffAtThatMoment() throws {
        let store = defaults()
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: folder) }
        func optedIn(_ id: String) throws -> @MainActor () -> [String] {
            let account = try #require(UUID(uuidString: id))
            let root = folder.appendingPathComponent(id)
            let consent = LioConsent.forSignedIn(store: .init(directory: LioConsentStore.storageDirectory(inMessageDirectory: root)))
            try #require(consent.setAIProcessing(true))
            let optedIn = consent.setMutedReminderSharing(true, isCurrent: { true })
            try #require(optedIn)
            let read = LioReminderMutedKinds.provider(account: account, messageDirectory: root, isCurrent: { true },
                                                      enabled: true, defaults: store)
            return try #require(read)
        }
        let provider = try optedIn("6F1B0C52-4F2E-4C58-9E57-0C1B8E6A7D01")
        let settings = LioReminderSettingsStore(defaults: store, scope: scope)
        #expect(provider() == settings.load().mutedKinds.map(\.key))
        #expect(!provider().contains("closed_day"))
        settings.edit { $0.set(.closedDay, .off) }
        #expect(provider().contains("closed_day"))
        let other = try optedIn("0B8E4D77-91A3-4E0C-8D62-3A5F7C19E2B4")
        #expect(other() == ["flight_change", "train_check", "leave"])
        #expect(!other().contains("closed_day"))
    }

    @Test func theSwitchIsOffUnlessTheBuildSaysYes() {
        #expect(!LioReminderChatCards.enabled(infoValue: nil))
        #expect(!LioReminderChatCards.enabled(infoValue: ""))
        #expect(!LioReminderChatCards.enabled(infoValue: "NO"))
        #expect(LioReminderChatCards.enabled(infoValue: "YES"))
    }

    @Test(arguments: [
        (true, true, true, false, true),
        (false, true, true, false, false),
        (true, false, true, false, false),
        (true, true, false, false, false),
        (true, true, true, true, false),
    ])
    func theyShowOnlyUnderAReadConversationThatIsNotWaiting(enabled: Bool, client: Bool, loaded: Bool, waiting: Bool,
                                                            expected: Bool) {
        #expect(LioReminderChatCards.shows(enabled: enabled, hasClient: client, timelineLoaded: loaded,
                                           waitingForReply: waiting) == expected)
    }

    @Test func theChatTakesTheFirstFewAndTheHomeTakesAll() async {
        let cards = await board(defaults()).cards(scope: scope, now: now)
        #expect(cards.count == 2)
        #expect(LioReminderChatCards.shown(cards, limit: nil) == cards)
        #expect(LioReminderChatCards.shown(cards, limit: 1) == Array(cards.prefix(1)))
        #expect(LioReminderChatCards.shown(cards, limit: 0).isEmpty)
    }

    @Test func aKindTurnedOffInRemindersIsNotProposedInTheChat() async {
        let store = defaults()
        let board = await board(store)
        LioReminderSettingsStore(defaults: store, scope: scope).edit { $0.set(.closedDay, .off) }
        let shown = LioReminderChatCards.shown(board.cards(scope: scope, now: now), limit: LioReminderChatCards.limit)
        #expect(shown.map(\.reminderKind) == [.bookingRelease])
    }

    @Test func notThisKindAgainTurnsItOffInTheSameSettings() async throws {
        let store = defaults()
        let board = await board(store)
        let closed = try #require(board.cards(scope: scope, now: now).first { $0.reminderKind == .closedDay })
        _ = await board.requestMute(closed, scope: scope, now: now)
        #expect(LioReminderSettingsStore(defaults: store, scope: scope).load().level(.closedDay) == .off)
        #expect(!board.cards(scope: scope, now: now).contains { $0.reminderKind == .closedDay })
    }
}
