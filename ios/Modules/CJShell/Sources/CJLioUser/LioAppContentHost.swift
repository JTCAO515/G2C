#if os(iOS)
import Foundation
import SwiftUI

public extension LioAppContent {
    /// The host supplies a trusted loopback origin and a pinned public key. No account or device identifier.
    convenience init(directory: URL, build: Int, publicKey: Data, origin: URL) throws {
        try self.init(directory: directory, build: build, publicKey: publicKey, origin: origin) { url, limit in
            let policy = URLSessionConfiguration.ephemeral
            policy.urlCache = nil
            policy.httpCookieStorage = nil
            policy.urlCredentialStorage = nil
            policy.timeoutIntervalForResource = 30
            let delegate = LioRelayNoRedirect(bodyLength: 0, uploadFinished: nil)
            let session = URLSession(configuration: policy, delegate: delegate, delegateQueue: nil)
            defer { session.invalidateAndCancel() }
            let (stream, response) = try await session.bytes(from: url)
            guard let http = response as? HTTPURLResponse, http.url == url, http.statusCode == 200,
                  http.expectedContentLength <= limit else { throw Failure.response }
            var data = Data()
            for try await byte in stream {
                guard data.count < limit else { throw Failure.response }
                data.append(byte)
            }
            return data
        }
    }
}

public extension View {
    /// An unconfigured root has no updater. The same instance is shared by Metro and Stay.
    func lioAppContent(_ content: LioAppContent) -> some View {
        modifier(LioContentLifetime(content: content))
    }
}

private struct LioContentLifetime: ViewModifier {
    let content: LioAppContent
    @Environment(\.scenePhase) private var phase

    func body(content view: Content) -> some View {
        let deadline = content.nextExpiry
        view.environment(content)
            .task(id: deadline) {
                guard let deadline else { return }
                let seconds = content.secondsUntil(deadline)
                do { try await Task.sleep(for: .seconds(seconds)) } catch { return }
                content.recheck()
            }
            .onChange(of: phase) { _, new in
                if new == .active { content.recheck() }
            }
            .onReceive(NotificationCenter.default.publisher(for: UIApplication.significantTimeChangeNotification)) { _ in
                content.recheck()
            }
    }
}
#endif
