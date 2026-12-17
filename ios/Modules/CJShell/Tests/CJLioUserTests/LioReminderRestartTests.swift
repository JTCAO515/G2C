import Foundation
import Testing
@testable import CJLioUser

/// #2852: the closed-day choice is withdrawn on disk when the kind goes off; the notification is removed later, by a
/// sync. These cover a process that ended between the two and came back offline (`.keep`).
@MainActor struct LioReminderRestartTests {
    private let scope = LioAttractionReminderScope(account: "A")
    private let now = Date(timeIntervalSince1970: 1_797_200_000)
    private let key = "closed_day:beijing.palace-museum:2026-12-21"
    private var id: String { scope.prefix + LioReminderPlanner.closedKind + "beijing.palace-museum.2026-12-21" }

    private enum Before: String, CaseIterable {
        case untouched, offThenOn, offThenOnAndTappedAgain, off, otherKind
    }

    @Test(arguments: Before.allCases)
    private func anOfflineColdSyncKeepsAClosedDayOnlyWhileItsTapIsOnRecord(_ before: Before) async throws {
        let suite = "g2c.closed-day-restart.\(UUID().uuidString)"
        let first = try #require(UserDefaults(suiteName: suite))
        defer { first.removePersistentDomain(forName: suite) }
        let center = SharedFakeNotificationCenter()
        try await center.add(.init(id: id, fire: now.addingTimeInterval(86_400), title: "", body: ""))
        LioServerReminderLedger(defaults: first, scope: scope).save([id: key])
        let choices = LioReminderCardChoices(defaults: first, scope: scope)
        choices.chooseReminder(key)
        let settings = LioReminderSettingsStore(defaults: first, scope: scope)
        switch before {
        case .untouched: break
        case .otherKind:
            settings.edit { $0.set(.weatherAlert, .off) }
            settings.edit { $0.set(.weatherAlert, .inApp) }
        case .off:
            settings.edit { $0.set(.closedDay, .off) }
        case .offThenOn, .offThenOnAndTappedAgain:
            settings.edit { $0.set(.closedDay, .off) }
            settings.edit { $0.set(.closedDay, .inApp) }
            if before == .offThenOnAndTappedAgain { choices.chooseReminder(key) }
        }
        #expect(center.pending == [id], "nothing has synced yet")

        // A new process: nothing carried over but what is on disk.
        let cold = try #require(UserDefaults(suiteName: suite))
        var sync = LioReminderSync(center: center, scope: scope)
        sync.defaults = cold
        _ = try await sync.apply(settings: LioReminderSettingsStore(defaults: cold, scope: scope).load(),
                                 profile: .init(), rules: nil, now: now, language: .chinese, server: .keep)
        let stays = [.untouched, .otherKind, .offThenOnAndTappedAgain].contains(before)
        #expect(center.pending == (stays ? [id] : []))
        #expect(LioServerReminderLedger(defaults: cold, scope: scope).load() == (stays ? [id: key] : [:]))
    }
}
