import CryptoKit
import Foundation

/// Device-local opt-in for a particular verified grant. No token or account identifier.
/// The independent deny record survives a failed Keychain clear. Neither record grants access.
struct ProviderResumeReceipt {
    let url: URL
    private static let denied = Data([0])
    private static let manual = Data([1])

    enum Decision: Equatable {
        case denied, manual, confirmed(Data)
    }

    func read() throws -> Decision {
        let data: Data
        do { data = try Data(contentsOf: url) }
        catch CocoaError.fileReadNoSuchFile { return .manual } // first install or upgrade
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

    func deny() throws { try write(Self.denied) }

    func record(_ material: SessionMaterial, confirmed: Bool) throws {
        try write(confirmed ? binding(material) : Self.manual)
    }

    private func write(_ data: Data) throws {
        #if os(iOS)
        try data.write(to: url, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
        #else
        try data.write(to: url, options: .atomic)
        #endif
    }
}
