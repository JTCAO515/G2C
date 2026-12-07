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

@main struct FormalSignInFixture: App {
    @State private var shell = ShellState()
    @State private var root: DevelopmentAccountRoot?
    @State private var setupFailed = false
    @State private var material = "unknown"
    @State private var subject = "none"

    var body: some Scene {
        WindowGroup {
            VStack(spacing: 0) {
                if let root {
                    DemoBetaRootView(shell: shell, root: root)
                    HStack {
                        Text(state(root.accounts.state)).accessibilityIdentifier("fixture.signin.state")
                        Text(material).accessibilityIdentifier("fixture.signin.material")
                        Text(subject).accessibilityIdentifier("fixture.signin.subject")
                        Button("Inspect") { inspect(root) }.accessibilityIdentifier("fixture.signin.inspect")
                    }
                    .font(.caption2)
                    .onChange(of: root.accounts.state, initial: true) { _, _ in inspect(root) }
                } else {
                    Text(setupFailed ? "Fixture setup failed" : "Fixture starting")
                }
            }
            .task {
                guard root == nil && !setupFailed else { return }
                do {
                    try NoRedirectTransport.installB691LocalFixture(FormalSignInFixtureHTTP.self)
                    let ready = try DevelopmentAccountRoot(demo: shell)
                    root = ready
                    if try !ready.fixtureHasNoSavedMaterial() { ready.accounts.restore() }
                } catch { setupFailed = true }
            }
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
