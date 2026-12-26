import Foundation

/// A-8 (#2852): sign-out and account deletion remove the reminders on this phone (#1790's acceptance).
///
/// * Signing out removes every reminder of the account, waiting and shown: sight booking reminders and the unified
///   schedule's kinds alike, all under the account's prefix (`LioAttractionReminderPurge.purge`).
/// * Deleting the account also removes the sight booking reminders set before #1922, which carry no account
///   segment and so belong to no account that could be told apart. Only notifications on this phone; nothing on the
///   server is touched.
extension LioReminderSnapshot {
    /// Sight booking reminders from before #1922: no account segment, waiting or shown.
    public var legacySightReminders: Set<String> {
        pending.union(delivered).filter { LioAttractionReminderItem(id: $0).map { $0.account == nil } ?? false }
    }

    public func withoutLegacySightReminders() -> Self {
        let legacy = legacySightReminders
        return Self(pending: pending.subtracting(legacy), delivered: delivered.subtracting(legacy))
    }
}

extension LioAttractionReminderPurge {
    /// Removes the sight booking reminders from before #1922 that `snapshot` lists; nil (the lists could not be read)
    /// is unknown.
    public static func eraseLegacy(_ snapshot: LioReminderSnapshot?, in center: any LioReminderNotifications) throws {
        guard let snapshot else { throw Failure.unavailable }
        let pending = snapshot.pending.intersection(snapshot.legacySightReminders).sorted()
        let delivered = snapshot.delivered.intersection(snapshot.legacySightReminders).sorted()
        if !pending.isEmpty { center.removePending(pending) }
        if !delivered.isEmpty { center.removeDelivered(delivered) }
    }

    /// Fails while any sight booking reminder from before #1922 is still there.
    public static func requireLegacyAbsent(_ snapshot: LioReminderSnapshot?) throws {
        guard let snapshot else { throw Failure.unavailable }
        guard snapshot.legacySightReminders.isEmpty else { throw Failure.stillPresent }
    }

    /// Sign-out: this account's reminders, waiting and shown, then read back. Another account's and the ones from
    /// before #1922 stay (they may be another traveler's on a shared phone; deletion removes them).
    public static func signOut(account: String, in center: any LioReminderNotifications,
                               defaults: UserDefaults = .standard) async throws {
        // The notifications first: were the ledger forgotten while they stayed, a later read would take the ones the
        // server set for the traveler's own. The ledger goes whatever happens: it belongs to an account signing out.
        defer { forgetServerRecords(account: account, defaults: defaults) }
        try await purge(of: LioAttractionReminderScope(account: account), in: center)
    }

    /// The account's ledger of server-set notifications and its choices on the reminder cards (A-1 review 3). The
    /// notifications themselves go with the account's prefix.
    public static func forgetServerRecords(account: String, defaults: UserDefaults = .standard) {
        let scope = LioAttractionReminderScope(account: account)
        LioServerReminderLedger(defaults: defaults, scope: scope).clear()
        LioReminderCardChoices(defaults: defaults, scope: scope).clear()
    }
}

#if canImport(UserNotifications)
import UserNotifications

/// A-8 (#2852): Go2China's reminders also show while the app is open (A-1 §6). Other notifications keep the system's
/// default (not shown in the foreground).
public final class LioReminderPresentation: NSObject, UNUserNotificationCenterDelegate, @unchecked Sendable {
    public static let shared = LioReminderPresentation()

    private let suppressionLock = NSLock()
    private var pureShowCardTokens: Set<UUID> = []

    /// Becomes the notification centre's delegate unless something else already is.
    @MainActor public static func install(_ center: UNUserNotificationCenter = .current()) {
        if center.delegate == nil { center.delegate = shared }
    }

    /// Reference-counted foreground banner suppression gate held while `LioV4PureShowCardView` is visible (P1-3).
    @discardableResult
    public func beginPureShowCardSuppression(_ token: UUID = UUID()) -> UUID {
        suppressionLock.lock()
        pureShowCardTokens.insert(token)
        suppressionLock.unlock()
        return token
    }

    public func endPureShowCardSuppression(_ token: UUID) {
        suppressionLock.lock()
        pureShowCardTokens.remove(token)
        suppressionLock.unlock()
    }

    public var isSuppressingForegroundBanners: Bool {
        suppressionLock.lock()
        let active = !pureShowCardTokens.isEmpty
        suppressionLock.unlock()
        return active
    }

    static func showsInForeground(_ identifier: String) -> Bool {
        identifier.hasPrefix(LioAttractionReminderItem.prefix)
    }

    func foregroundPresentationOptions(for identifier: String) -> UNNotificationPresentationOptions {
        guard !isSuppressingForegroundBanners else { return [] }
        return Self.showsInForeground(identifier) ? [.banner, .list, .sound] : []
    }

    public func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification)
        async -> UNNotificationPresentationOptions {
        foregroundPresentationOptions(for: notification.request.identifier)
    }

    /// A reminder opened from the notification: the trip home shows its card (A-8). The app may be starting from this
    /// tap; the identifier waits in `LioReminderRoute` until the home is there.
    ///
    /// The system's completion for this call must run on the main thread: the `async` form called it from a background
    /// thread, and UIKit aborted the app on a tap made while it was not running (cold start, #2852).
    public func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
                                       withCompletionHandler completionHandler: @escaping () -> Void) {
        Self.opened(response.notification.request.identifier, action: response.actionIdentifier,
                    completion: completionHandler)
    }

    /// The tap handled: our reminder's identifier goes to `route`, then `completion` runs once, on the main thread,
    /// whichever thread the call came on.
    static func opened(_ identifier: String, action: String, route: (@MainActor () -> LioReminderRoute)? = nil,
                       completion: @escaping () -> Void) {
        let opens = action == UNNotificationDefaultActionIdentifier && identifier.hasPrefix(LioAttractionReminderItem.prefix)
        nonisolated(unsafe) let done = completion
        nonisolated(unsafe) let route = route
        let finish = { @MainActor in
            if opens { (route?() ?? LioReminderRoute.shared).open(identifier) }
            done()
        }
        if Thread.isMainThread { MainActor.assumeIsolated { finish() } } else { DispatchQueue.main.async { finish() } }
    }
}
#endif
