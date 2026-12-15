import CryptoKit
import Darwin
import Foundation

/// Device-local opt-in for a particular verified grant. No token or account identifier.
/// A separate, preallocated byte can be revoked without replacing the receipt or touching Keychain.
struct ProviderResumeReceipt {
    let url: URL
    var permit: URL { url.appendingPathExtension("permit") }
    private static let denied = Data([0])
    private static let manual = Data([1])
    private static let enabled = Data([1])

    enum Decision: Equatable {
        case denied, legacy, manual, confirmed(Data)
    }

    private func contents(_ file: URL) throws -> Data? {
        do { return try Data(contentsOf: file) }
        catch CocoaError.fileReadNoSuchFile { return nil }
    }

    func read() throws -> Decision {
        let flag = try contents(permit)
        if let flag, flag != Self.enabled { return .denied }
        guard let data = try contents(url) else {
            // Only an installation with neither file is a legacy manual restore.
            return flag == nil ? .legacy : .denied
        }
        guard flag != nil else { return .denied }
        switch data {
        case Self.denied: return .denied
        case Self.manual: return .manual
        default:
            guard data.count == SHA256.Digest.byteCount else { throw SessionFailure.malformedRecord }
            return .confirmed(data)
        }
    }

    func binding(_ material: SessionMaterial) -> Data {
        material.withBytes { Data(SHA256.hash(data: $0)) }
    }

    func deny(recorded: inout Bool) throws {
        // An atomic file replacement needs a writable directory. Revoking this already
        // allocated byte only needs write access to the file. Empty always means denied.
        let revocation = Result { try revokePermit() }
        if case .success(true) = revocation { recorded = true }
        try write(Self.denied, to: url)
        recorded = true
        _ = try revocation.get()
    }

    private func revokePermit() throws -> Bool {
        let fd = open(permit.path, O_WRONLY | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK)
        guard fd >= 0 else {
            if errno == ENOENT { return false } // legacy: the denial receipt still blocks manual restore
            throw SessionFailure.storageUnavailable
        }
        defer { close(fd) }
        var attributes = stat()
        guard fstat(fd, &attributes) == 0, (attributes.st_mode & S_IFMT) == S_IFREG,
              attributes.st_nlink == 1, ftruncate(fd, 0) == 0, fsync(fd) == 0,
              fstat(fd, &attributes) == 0, attributes.st_size == 0 else {
            throw SessionFailure.storageUnavailable
        }
        return true
    }

    func record(_ material: SessionMaterial, confirmed: Bool) throws {
        try write(confirmed ? binding(material) : Self.manual, to: url)
        try write(Self.enabled, to: permit)
    }

    private func write(_ data: Data, to file: URL) throws {
        #if os(iOS)
        try data.write(to: file, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
        #else
        try data.write(to: file, options: .atomic)
        #endif
    }
}
