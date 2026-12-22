import Foundation
import Observation
#if os(iOS)
import CJMessageHTTP
#endif

enum LioContentTarget: String, Sendable {
    case local
    case hongKong = "hk-beta"

    func accepts(_ origin: URL) -> Bool {
        switch self {
        case .hongKong:
            return origin.absoluteString == "https://api-beta.go2china.space"
        case .local:
            guard let parts = URLComponents(url: origin, resolvingAgainstBaseURL: false) else { return false }
            return ["localhost", "127.0.0.1", "[::1]"].contains(parts.host)
                && (parts.scheme == "https" || parts.scheme == "http")
                && parts.user == nil && parts.password == nil && parts.query == nil && parts.fragment == nil
                && (parts.path.isEmpty || parts.path == "/")
        }
    }

    func request(_ url: URL) throws -> URLRequest {
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalAndRemoteCacheData, timeoutInterval: 15)
        request.httpShouldHandleCookies = false
        if self == .hongKong {
            let address = url.absoluteString
            guard address == "https://api-beta.go2china.space/v1/app-content/beijing.json" ||
                    address.wholeMatch(of: #/https://api-beta\.go2china\.space/v1/app-content/assets/[a-f0-9]{64}\.png/#) != nil
            else { throw LioAppContent.Failure.target }
            request.setValue("internal-103", forHTTPHeaderField: "X-G2C-Content")
        }
        return request
    }
}

/// One coordinator for public Beijing content, independent of account changes.
@MainActor @Observable
public final class LioBetaContent {
    enum State: Equatable {
        case idle, checking, current(Int), outside(Int), offline, unavailable, rejected
    }

    private(set) var state = State.idle
    private(set) var checkedAt: Date?
    private(set) var client: LioAppContent?
    private let makeClient: @MainActor () throws -> LioAppContent
    private let clock: () -> Date
    private var lastAttempt: Date?

    init(clock: @escaping () -> Date = Date.init, makeClient: @escaping @MainActor () throws -> LioAppContent) {
        self.clock = clock
        self.makeClient = makeClient
    }

    // Keep the signed HK Beta remote channel locked to build 103 (internal-103 header, G2CInternalContent103,
    // and LioBetaContentRow label) even though LioAppContent admits builds 103...104.
    static func eligible(build: String?, beta: Bool, device: Bool) -> Bool {
        build == "103" && beta && device
    }

    #if os(iOS)
    public static func signedBeta(origin: URL) -> LioBetaContent? {
        #if DEBUG || targetEnvironment(simulator)
        let device = false
        #else
        let device = true
        #endif
        let build = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String
        guard let endpoint = try? MessageEndpoint(url: origin, maximumRequestBytes: 1, maximumResponseBytes: LioContentManifest.limit),
              eligible(build: build, beta: endpoint.allowsDemoBetaActivation, device: device),
              let key = Data(base64Encoded: "KWF5UnEtWRD0n9z+ODL/1HuvmnT6tR9HxtqPQ/dvDV8="), key.count == 32
        else { return nil }
        return LioBetaContent {
            try LioAppContent(directory: URL.applicationSupportDirectory.appending(path: "G2CInternalContent103"),
                              build: 103, publicKey: key, origin: endpoint.url, target: .hongKong,
                              fetch: LioAppContent.transport(for: .hongKong), clock: Date.init,
                              draw: { Int.random(in: 0..<10_000) })
        }
    }
    #endif

    /// Cold start and foreground share one budget. Manual checks are single-flight too.
    public func check(manual: Bool = false) async {
        guard state != .checking, !Task.isCancelled else { return }
        let now = clock()
        if !manual, let lastAttempt, (0..<300).contains(now.timeIntervalSince(lastAttempt)) { return }
        lastAttempt = now
        state = .checking
        defer { if state != .idle { checkedAt = clock() } }
        var cacheRejected = false
        do {
            if client == nil {
                // The Metro catalogue loads its bundled map files on first use.
                _ = await Task.detached(priority: .utility) { LioMetroCity.allCases }.value
                try Task.checkCancellation()
                let fresh = try makeClient()
                do {
                    try await fresh.restoreForDisplay(city: "beijing")
                } catch is CancellationError {
                    throw CancellationError()
                } catch {
                    cacheRejected = true
                }
                client = fresh
            }
            try Task.checkCancellation()
            guard let client else { throw LioAppContent.Failure.storage }
            switch try await client.refresh(city: "beijing") {
            case .adopted(let version), .unchanged(let version): state = .current(version)
            case .outsideRollout(let version): state = .outside(version)
            }
        } catch {
            if Task.isCancelled || error is CancellationError {
                state = .idle
                lastAttempt = nil
            } else if cacheRejected {
                state = .rejected
            } else if let error = error as? URLError {
                state = [.notConnectedToInternet, .networkConnectionLost].contains(error.code) ? .offline : .unavailable
            } else {
                state = (error as? LioAppContent.Failure) == .response ? .unavailable : .rejected
            }
        }
    }
}
