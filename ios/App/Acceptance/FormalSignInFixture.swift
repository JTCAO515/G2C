#if DEBUG && G2C_DEMO_BETA && targetEnvironment(simulator)
// #1883 L1 fixture, compiled only into the project check_formal_signin.py generates (never into the App target).
// The real DemoBetaRootView, account host and formal sign-in client run unchanged except for what the generator
// patches in its own copies (loopback transport, synthetic Google client, Apple sheet -> local test provider).
import SwiftUI
import Foundation
import CJSession
import CJMessageHTTP
import CJLioUser

private nonisolated final class FormalSignInFixtureRedirectBlocker: NSObject, URLSessionTaskDelegate, Sendable {
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping @Sendable (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

/// Every request for the one Beta origin goes to the loopback server named by B691_LOCAL_ENDPOINT; anything else
/// (another host, a port, credentials in the URL, a non-loopback endpoint) fails closed, so nothing reaches the
/// real Beta service or any provider.
nonisolated final class FormalSignInFixtureHTTP: URLProtocol, @unchecked Sendable {
    private var session: URLSession?
    private var forwardedTask: URLSessionDataTask?
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        guard let original = request.url, original.scheme == "https", original.host == "api-beta.go2china.space",
              original.port == nil, original.user == nil, original.password == nil,
              let raw = ProcessInfo.processInfo.environment["B691_LOCAL_ENDPOINT"], let endpoint = URL(string: raw),
              endpoint.scheme == "http", endpoint.host == "127.0.0.1", endpoint.port != nil,
              var components = URLComponents(url: original, resolvingAgainstBaseURL: false) else {
            client?.urlProtocol(self, didFailWithError: URLError(.unsupportedURL)); return
        }
        components.scheme = "http"; components.host = "127.0.0.1"; components.port = endpoint.port
        var forwarded = request
        forwarded.url = components.url
        if forwarded.httpBody == nil, let stream = request.httpBodyStream {
            // URLSession hands a URLProtocol the body as a stream; send it with a length, as the device would.
            var body = Data()
            var buffer = [UInt8](repeating: 0, count: 4096)
            stream.open()
            while stream.hasBytesAvailable {
                let count = stream.read(&buffer, maxLength: buffer.count)
                if count <= 0 { break }
                body.append(buffer, count: count)
            }
            stream.close()
            forwarded.httpBodyStream = nil
            forwarded.httpBody = body
        }
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = []; configuration.urlCache = nil; configuration.httpCookieStorage = nil
        configuration.urlCredentialStorage = nil; configuration.timeoutIntervalForRequest = 20
        let session = URLSession(configuration: configuration, delegate: FormalSignInFixtureRedirectBlocker(), delegateQueue: nil)
        self.session = session
        forwardedTask = session.dataTask(with: forwarded) { [weak self] bytes, response, error in
            guard let self else { return }
            defer { session.finishTasksAndInvalidate() }
            if let error { self.client?.urlProtocol(self, didFailWithError: error); return }
            guard let http = response as? HTTPURLResponse, let bytes,
                  let answer = HTTPURLResponse(url: original, statusCode: http.statusCode, httpVersion: "HTTP/1.1",
                                               headerFields: http.allHeaderFields as? [String: String]) else {
                self.client?.urlProtocol(self, didFailWithError: URLError(.badServerResponse)); return
            }
            self.client?.urlProtocol(self, didReceive: answer, cacheStoragePolicy: .notAllowed)
            self.client?.urlProtocol(self, didLoad: bytes)
            self.client?.urlProtocolDidFinishLoading(self)
        }
        forwardedTask?.resume()
    }

    override func stopLoading() { forwardedTask?.cancel(); session?.invalidateAndCancel() }
}

/// Only in the generated simulator copy. Fail two actual sign-out attempts on the
/// same app instance, then make the original stores writable for the next retry.
@MainActor final class FormalExitFixtureStore: SessionPersistence {
    private let original: KeychainSessionStore
    private let receipt: URL?
    private var remaining = 0

    init(_ original: KeychainSessionStore, receipt: URL?) {
        self.original = original
        self.receipt = receipt
        if ProcessInfo.processInfo.environment["FORMAL_EXIT_FAILURE"] == "1" {
            remaining = 2
            // A bad fixture setup must fail this test, never substitute a successful exit.
            try! setWritable(false)
        }
    }

    private func setWritable(_ enabled: Bool) throws {
        guard let receipt else { throw SessionFailure.invalidConfiguration }
        let files = FileManager.default
        try files.setAttributes([.posixPermissions: enabled ? 0o600 : 0o400],
                                ofItemAtPath: receipt.appendingPathExtension("permit").path)
        try files.setAttributes([.posixPermissions: enabled ? 0o700 : 0o500],
                                ofItemAtPath: receipt.deletingLastPathComponent().path)
    }

    func load() throws -> SessionMaterial? { try original.load() }
    func save(_ material: SessionMaterial) throws { try original.save(material) }
    func clearAndBlock() throws {
        guard remaining > 0 else { return try original.clearAndBlock() }
        remaining -= 1
        if remaining == 0 { try setWritable(true) }
        throw SessionFailure.storageUnavailable
    }
}

/// Observe the real launch root. Never create a second host or initiate restoration in the fixture.
struct FormalSignInFixture: View {
    let shell: ShellState
    let root: DevelopmentAccountRoot
    @State private var material = "unknown"
    @State private var subject = "none"

    var body: some View {
        VStack(spacing: 0) {
            DemoBetaRootView(shell: shell, root: root)
            HStack {
                Text(state(root.accounts.state)).accessibilityIdentifier("fixture.signin.state")
                Text(material).accessibilityIdentifier("fixture.signin.material")
                Text(subject).accessibilityIdentifier("fixture.signin.subject")
                Button("Inspect") { inspect(root) }.accessibilityIdentifier("fixture.signin.inspect")
            }
            .font(.caption2)
            .onChange(of: root.accounts.state, initial: true) { _, _ in inspect(root) }
        }
    }

    /// What the Keychain slot holds right now. After sign-out it must be "blocked": the session bytes are replaced by the
    /// non-secret block marker, so nothing can be restored (the no-residue check).
    private func inspect(_ root: DevelopmentAccountRoot) {
        material = root.fixtureSavedMaterialState()
        subject = root.fixtureSavedSubject()
    }

    private func state(_ state: DevelopmentAccountState) -> String {
        switch state {
        case .signedIn: "signed-in"
        case .responseUnavailable: "response-unavailable"
        case .networkUnknown: "network-unknown"
        case .checking: "checking"
        default: "not-signed-in"
        }
    }
}
#endif
