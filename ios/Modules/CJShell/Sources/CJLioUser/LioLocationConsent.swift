import Foundation
import Observation
import SwiftUI

/// #1748 (W4-4): the in-app choice to use location, asked before the system permission. Behind
/// `G2CLocationConsentEnabled`, off unless the build says YES; it is turned on only after the server stops keeping
/// coordinates with the account (#1833). Without it the app behaves as before.
enum LioLocationConsentFeature {
    static let infoKey = "G2CLocationConsentEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    static var enabledInBuild: Bool {
        if enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) { return true }
        #if DEBUG
        return ProcessInfo.processInfo.arguments.contains("--lio-location-consent-preview")
        #else
        return false
        #endif
    }
}

/// The traveller's choice for one account, on this device only: the grant and any pending withdrawal are removed
/// with the account's other files on account deletion. Nothing is uploaded.
@MainActor public struct LioLocationConsentStore {
    nonisolated public static let directoryName = "location-consent"
    nonisolated public static let fileName = "location-consent.json"
    // Only a denial is kept independently of the account's files. The supported storage layout is
    // <environment>/<account>/location-consent; no location or grant is copied into preferences.
    private static func withdrawalKey(environment: String, account: String) -> String {
        "lio.location.withdrawal.\(environment).\(account)"
    }
    private let withdrawalKey: String
    private let defaults: UserDefaults
    enum Record {
        case off, allowed(Date), pendingRemoval
    }

    nonisolated public static func storageDirectory(inMessageDirectory directory: URL) -> URL {
        directory.appendingPathComponent(directoryName, isDirectory: true)
    }

    private let directory: URL
    fileprivate var isCurrent: @MainActor () -> Bool
    private var file: URL { directory.appendingPathComponent(Self.fileName) }

    public init(directory: URL, defaults: UserDefaults = .standard, isCurrent: @escaping @MainActor () -> Bool) {
        self.directory = directory
        self.defaults = defaults
        self.isCurrent = isCurrent
        let account = directory.deletingLastPathComponent()
        withdrawalKey = Self.withdrawalKey(environment: account.deletingLastPathComponent().lastPathComponent,
                                           account: account.lastPathComponent)
    }

    /// Called after cleanup has proved the original grant file absent, including a resumed deletion.
    public static func eraseWithdrawal(environment: UUID, account: UUID, defaults: UserDefaults = .standard) throws {
        try forgetWithdrawal(Self.withdrawalKey(environment: environment.uuidString, account: account.uuidString), in: defaults)
    }

    private static func forgetWithdrawal(_ key: String, in defaults: UserDefaults) throws {
        defaults.removeObject(forKey: key)
        guard defaults.synchronize(), defaults.object(forKey: key) == nil else {
            throw LioLocationConsentFailure.storageUnavailable
        }
    }

    private struct Archive: Codable {
        let version: Int
        let allowedAt: Date
    }

    /// A pending withdrawal takes precedence over a grant. Damaged and newer records deny access.
    func record() throws -> Record {
        guard isCurrent() else { throw CancellationError() }
        guard defaults.synchronize() else { throw LioLocationConsentFailure.storageUnavailable }
        if defaults.object(forKey: withdrawalKey) != nil { return .pendingRemoval }
        let data: Data
        do {
            data = try Data(contentsOf: file)
        } catch let error as CocoaError where error.code == .fileReadNoSuchFile {
            return .off
        }
        guard let archive = try? JSONDecoder().decode(Archive.self, from: data), archive.version == 1 else { return .off }
        return .allowed(archive.allowedAt)
    }

    func allow(at date: Date) throws {
        guard isCurrent() else { throw CancellationError() }
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        var storedDirectory = directory
        var attributes = URLResourceValues()
        attributes.isExcludedFromBackup = true
        try storedDirectory.setResourceValues(attributes)
        let data = try JSONEncoder().encode(Archive(version: 1, allowedAt: date))
        #if os(iOS)
        try data.write(to: file, options: [.atomic, .completeFileProtection])
        #else
        try data.write(to: file, options: .atomic)
        #endif
    }

    func clear() throws {
        guard isCurrent() else { throw CancellationError() }
        // Persist denial before unlinking. A read-only account directory cannot make a still-readable
        // old grant valid again. If preferences fail, a successful unlink still revokes the grant.
        defaults.set(true, forKey: withdrawalKey)
        let denialSaved = defaults.synchronize()
        do {
            try FileManager.default.removeItem(at: file)
        } catch let error as CocoaError where error.code == .fileNoSuchFile {
            // Already removed; a pending marker can now be retired.
        } catch {
            if !denialSaved { throw LioLocationConsentFailure.withdrawalNotSaved }
            throw error
        }
        try Self.forgetWithdrawal(withdrawalKey, in: defaults)
    }
}

/// Location permission or its persistence prevented the operation (#1748).
enum LioLocationConsentFailure: Error, Equatable {
    /// The traveller has not allowed location in the app yet (or turned it off); ask before reading.
    case consentNeeded
    /// The choice changed, or the account did, while a read was under way; its result is dropped.
    case withdrawn
    case storageUnavailable, withdrawalNotSaved
}

/// The current account's choice (#1748). Reads check it before asking the system and again when a result arrives,
/// so turning it off, signing out or switching accounts drops a result that comes back late.
@MainActor @Observable
final class LioLocationConsent {
    @ObservationIgnored private var store: LioLocationConsentStore?
    @ObservationIgnored private var isCurrent: @MainActor () -> Bool
    private var allowedAt: Date?
    enum WithdrawalIssue { case pendingRemoval, notSaved }
    private(set) var withdrawalIssue: WithdrawalIssue?
    /// Bumped by every change, so a read can tell that the choice changed while it waited.
    private(set) var revision = 0

    /// `store` nil keeps the choice in memory for this session only.
    init(store: LioLocationConsentStore?, isCurrent: @escaping @MainActor () -> Bool) {
        self.store = store
        self.isCurrent = isCurrent
        do {
            switch try store?.record() {
            case .allowed(let date): allowedAt = date
            case .pendingRemoval: withdrawalIssue = .pendingRemoval
            case .off, nil: break
            }
        } catch is CancellationError {
            // A retired session cannot read this account.
        } catch {
            // Unreadable consent never grants access. Let the owner clear it through Settings.
            withdrawalIssue = .notSaved
        }
    }

    /// Points the choice at the session the home screen has now. Coming back from the background builds a new session
    /// for the same account without rebuilding the home screen, so the check given at creation would stay false for
    /// good and the choice would read as "not allowed" until the app was restarted. Called with every render of the home
    /// screen; changes nothing the screen observes.
    func rebind(isCurrent newCheck: @escaping @MainActor () -> Bool) {
        isCurrent = newCheck
        store?.isCurrent = newCheck
    }

    var allowed: Bool { allowedAt != nil && isCurrent() }

    /// Records the choice; false (and nothing changes) when the account is no longer current or the file can't be written.
    @discardableResult
    func allow(at date: Date = .now) -> Bool {
        guard isCurrent(), withdrawalIssue == nil else { return false }
        do { try store?.allow(at: date) } catch { return false }
        allowedAt = date
        revision += 1
        return true
    }

    /// Turns location off. Reads stop at once, even if the file can't be removed now.
    func withdraw() {
        allowedAt = nil
        revision += 1
        guard isCurrent() else { return }
        do {
            try store?.clear()
            withdrawalIssue = nil
        } catch LioLocationConsentFailure.withdrawalNotSaved {
            withdrawalIssue = .notSaved
        } catch {
            withdrawalIssue = .pendingRemoval
        }
    }

    /// Call before reading: throws unless the traveller allowed location for the current account. Returns a token
    /// for `admit`.
    func requireAllowed() throws -> Int {
        guard allowed else { throw LioLocationConsentFailure.consentNeeded }
        return revision
    }

    /// Call when a read returns: the value only if nothing changed since `requireAllowed` gave `token`.
    func admit<Value>(_ value: Value, token: Int) throws -> Value {
        guard allowed, revision == token else { throw LioLocationConsentFailure.withdrawn }
        return value
    }

    /// `read` behind the choice: it runs only when location is allowed, and its result is dropped if the choice or
    /// the account changed meanwhile.
    func gate<Value: Sendable>(_ read: @escaping @MainActor @Sendable () async throws -> Value)
        -> @MainActor @Sendable () async throws -> Value {
        { [self] in
            let token = try requireAllowed()
            let value = try await read()
            return try admit(value, token: token)
        }
    }
}

private struct LioLocationConsentKey: EnvironmentKey {
    static let defaultValue: LioLocationConsent? = nil
}

extension EnvironmentValues {
    /// The in-app location choice (#1748); nil when the build does not ask for it.
    var lioLocationConsent: LioLocationConsent? {
        get { self[LioLocationConsentKey.self] }
        set { self[LioLocationConsentKey.self] = newValue }
    }
}
