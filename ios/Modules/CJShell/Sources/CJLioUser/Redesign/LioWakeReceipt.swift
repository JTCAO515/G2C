import Foundation

/// A device-local completion marker. The key identifies the verified owner in one environment.
@MainActor public struct LioWakeReceipt {
    public struct Scope: Hashable, Sendable {
        public let environment: UUID
        public let account: UUID

        public init(environment: UUID, account: UUID) {
            self.environment = environment
            self.account = account
        }

        fileprivate var key: String {
            "lio.redesign.wake.v1.\(environment.uuidString).\(account.uuidString)"
        }
    }

    private let defaults: UserDefaults

    public init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
    }

    public func shouldPresent(for scope: Scope, enabled: Bool) -> Bool {
        enabled && !defaults.bool(forKey: scope.key)
    }

    public func complete(for scope: Scope) {
        defaults.set(true, forKey: scope.key)
    }

    public func erase(for scope: Scope) {
        defaults.removeObject(forKey: scope.key)
    }

    public func requireAbsent(for scope: Scope) throws {
        guard defaults.object(forKey: scope.key) == nil else { throw Failure.stillPresent }
    }

    enum Failure: Error { case stillPresent }
}
