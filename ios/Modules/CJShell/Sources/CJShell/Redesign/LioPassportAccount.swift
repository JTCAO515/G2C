import CJCleanupClient
import CJLioUser
import Darwin
import Foundation

extension LioPassportStamps {
    /// The OS supplies Application Support. Resolve that alias only, then pin the nominal private account folder.
    /// Failure belongs to the passport store so an invalid path does not interrupt the existing message host.
    public static func developmentAccount(applicationSupport: URL, environment: UUID, account: UUID,
                                          isCurrent: @escaping @MainActor () -> Bool) -> Self {
        let accountRoot = Result {
            guard applicationSupport.isFileURL, let physical = realpath(applicationSupport.path, nil) else {
                throw CleanupFailure.unavailable
            }
            defer { free(physical) }
            let directory = URL(fileURLWithPath: String(cString: physical), isDirectory: true)
                .appendingPathComponent("G2CDevelopmentMessages", isDirectory: true)
                .appendingPathComponent(environment.uuidString, isDirectory: true)
                .appendingPathComponent(account.uuidString, isDirectory: true)
            let pin = try DeviceCleanupDirectory(existingPrivateDirectory: directory)
            return (directory: directory, pin: pin)
        }
        return Self(validatingMessageDirectory: {
            let root = try accountRoot.get()
            try root.pin.validateIdentity()
            return root.directory
        }, isCurrent: isCurrent)
    }
}
