import Foundation
import Testing
@testable import CJLioUser

/// A-8 (#2852, #1790): sign-out removes this account's reminders; account deletion also removes the sight booking
/// reminders from before #1922.
struct LioReminderCleanupTests {
    private let accountA = "6F1B0C52-4F2E-4C58-9E57-0C1B8E6A7D01"
    private let accountB = "0B8E4D77-91A3-4E0C-8D62-3A5F7C19E2B4"
    private var scopeA: LioAttractionReminderScope { .init(account: accountA) }
    private var scopeB: LioAttractionReminderScope { .init(account: accountB) }
    private let legacyPalace = "g2c.attraction.beijing.palace-museum.2026-12-05"
    private let legacyMuseum = "g2c.attraction.beijing.national-museum.2026-12-06"
    private let unrelated = "com.example.other"

    @Test func signOutRemovesEveryReminderOfTheAccountWaitingAndShown() async throws {
        let mine = [scopeA.prefix + "beijing.palace-museum.2026-12-05", scopeA.prefix + "go-0930-0.2026-12-08",
                    scopeA.prefix + "stay-1.2027-01-03", scopeA.prefix + "closed-1.2026-12-08"]
        let theirs = scopeB.prefix + "go-0930-0.2026-12-08"
        let center = SharedFakeNotificationCenter(pending: Set(mine.dropLast()) .union([theirs, legacyPalace, unrelated]),
                                                  delivered: [mine.last!, legacyMuseum])
        try await LioAttractionReminderPurge.signOut(account: accountA, in: center)
        #expect(center.pending == [theirs, legacyPalace, unrelated])
        #expect(center.delivered == [legacyMuseum])
    }

    @Test func legacyRemindersAreTheOnesWithoutAnAccountSegment() {
        let snapshot = LioReminderSnapshot(
            pending: [legacyPalace, scopeA.prefix + "beijing.palace-museum.2026-12-05", scopeB.prefix + "go-0930-0.2026-12-08", unrelated,
                      "g2c.attraction.not-a-day"],
            delivered: [legacyMuseum])
        #expect(snapshot.legacySightReminders == [legacyPalace, legacyMuseum])
        let rest = snapshot.withoutLegacySightReminders()
        #expect(rest.legacySightReminders.isEmpty)
        #expect(rest.pending.count == 4)
    }

    @Test func deletionRemovesLegacyRemindersAndChecksThem() throws {
        let other = scopeB.prefix + "beijing.palace-museum.2026-12-05"
        let center = SharedFakeNotificationCenter(pending: [legacyPalace, other, unrelated], delivered: [legacyMuseum])
        let snapshot = LioReminderSnapshot(pending: center.pending, delivered: center.delivered)
        #expect(throws: LioAttractionReminderPurge.Failure.stillPresent) { try LioAttractionReminderPurge.requireLegacyAbsent(snapshot) }
        try LioAttractionReminderPurge.eraseLegacy(snapshot, in: center)
        #expect(center.pending == [other, unrelated], "another account's and other apps' stay")
        #expect(center.delivered.isEmpty)
        try LioAttractionReminderPurge.requireLegacyAbsent(LioReminderSnapshot(pending: center.pending, delivered: center.delivered))
        #expect(throws: LioAttractionReminderPurge.Failure.unavailable) { try LioAttractionReminderPurge.eraseLegacy(nil, in: center) }
        #expect(throws: LioAttractionReminderPurge.Failure.unavailable) { try LioAttractionReminderPurge.requireLegacyAbsent(nil) }
    }

    #if canImport(UserNotifications)
    @Test func onlyGo2ChinaRemindersShowInTheForeground() {
        #expect(LioReminderPresentation.showsInForeground(scopeA.prefix + "go-0930-0.2026-12-08"))
        #expect(LioReminderPresentation.showsInForeground(legacyPalace))
        #expect(!LioReminderPresentation.showsInForeground(unrelated))
    }
    #endif
}
