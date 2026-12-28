#if (G2C_DEMO_BETA || G2C_APP_STORE_RELEASE) && os(iOS)
import AuthenticationServices
import Foundation
import os
import Security
import UIKit
import CJShell
import CJSession
import CJCleanupClient
import CJLioUser

private final class AccountSignInRedirectBlocker: NSObject, URLSessionTaskDelegate, Sendable {
    nonisolated func urlSession(_ session: URLSession, task: URLSessionTask,
                                willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                                completionHandler: @escaping @Sendable (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

/// Formal sign-in, App side (#1883 P4, ACCOUNT-SIGNIN@1). Talks only to the Beta origin, to Apple through the system
/// sheet, and to Google's fixed authorization and token endpoints. Keeps nothing but the final session, which it
/// hands to the account host exactly like an invitation sign-in (same Keychain slot, same renewal).
@MainActor
final class AccountSignInClient: NSObject {
    /// Public OAuth client ID (not a secret) for the signed Go2China bundle, from Info.plist `G2CGoogleIOSClientID`.
    /// Only the Beta configuration sets `G2C_GOOGLE_IOS_CLIENT`; anywhere else the key is absent or expands to a bare
    /// `.apps.googleusercontent.com`, which fails the shape check, so Google stays hidden even if the server lists it.
    static let googleClientID: String? = {
        guard let value = Bundle.main.object(forInfoDictionaryKey: "G2CGoogleIOSClientID") as? String,
              (try? GoogleAuthorization.callbackScheme(clientID: value)) != nil else { return nil }
        return value
    }()

    private let accounts: DevelopmentAccountHost
    private let language: @MainActor () -> LioLanguage
    private var apple: AppleAuthorization?
    private var web: ASWebAuthenticationSession?
    /// Whether the last options answer listed `password` (ACCOUNT-SIGNIN@1.1).
    private var passwordListed = false
    /// One password request at a time (sign-in or setup); a second tap while one runs is ignored.
    private var passwordRunning = false
    /// One Apple / Google attempt at a time: a second tap while one runs is ignored (defence in depth; the screen
    /// also blocks it).
    private var providerRunning = false
    /// The pending link-code page came from an Apple sign-in (409): when that code signs in, the account is
    /// remembered as an Apple account for the deletion-time revocation (#2408).
    private var linkingApple = false

    init(accounts: DevelopmentAccountHost, language: @escaping @MainActor () -> LioLanguage) {
        self.accounts = accounts
        self.language = language
    }

    var actions: LioFormalSignInActions {
        LioFormalSignInActions(methods: { [weak self] in await self?.methods() ?? [] },
                               provider: { [weak self] in await self?.provider($0) ?? .cancelled },
                               email: { [weak self] in await self?.email($0) ?? .cancelled },
                               code: { [weak self] in await self?.code($0, $1) ?? .cancelled },
                               password: LioPasswordSignInActions(
                                   listed: { [weak self] in self?.passwordListed ?? false },
                                   signIn: { [weak self] in await self?.passwordSignIn($0, $1) ?? .cancelled },
                                   setPassword: { [weak self] in await self?.passwordSetup($0, $1, $2) ?? .cancelled }))
    }

    // MARK: Steps

    /// Waits before each options attempt: a dropped connection or a busy server (503) is tried twice more, 1 s and
    /// then 3 s later (C8 review). 404 (formal sign-in off) and a malformed answer are final: no method is shown.
    static let optionsRetryDelays: [Duration] = [.zero, .seconds(1), .seconds(3)]

    private func methods() async -> [LioSignInChannel] {
        passwordListed = false
        for delay in Self.optionsRetryDelays {
            if delay > .zero {
                do { try await Task.sleep(for: delay) } catch { return [] }
            }
            let listed: [AccountSignIn.Method]
            do {
                let (body, http) = try await read(AccountSignIn.optionsRequest())
                listed = try AccountSignIn.verifyOptions(body, status: http.statusCode, contentType: contentType(http))
            } catch AccountSignIn.Failure.unavailable {
                continue
            } catch is URLError {
                continue
            } catch {
                return []
            }
            passwordListed = listed.contains(.password)
            return listed.compactMap { method in
                if method == .google && Self.googleClientID == nil { return nil }
                return LioSignInChannel(rawValue: method.rawValue)
            }
        }
        return []
    }

    private func provider(_ channel: LioSignInChannel) async -> LioFormalOutcome {
        guard let method = AccountSignIn.Method(rawValue: channel.rawValue), method.usesProviderToken else { return .cancelled }
        guard !providerRunning else { return .cancelled }
        providerRunning = true
        let attempt = accounts.beginFormalSignInAttempt()
        defer { providerRunning = false }
        do {
            let (body, http) = try await read(AccountSignIn.nonceRequest(method))
            let nonce = try AccountSignIn.verifyNonce(body, status: http.statusCode, contentType: contentType(http))
            try accounts.checkFormalSignIn(attempt)
            let token = method == .apple ? try await appleToken(nonce) : try await googleToken(nonce)
            try accounts.checkFormalSignIn(attempt)
            linkingApple = false
            return try await finish(AccountSignIn.tokenSessionRequest(method: method, nonce: nonce, idToken: token),
                                    attempt: attempt, providerLogin: true, apple: method == .apple)
        } catch {
            do { try accounts.checkFormalSignIn(attempt) } catch { return .cancelled }
            if case AccountSignIn.Failure.linkRequired = error { linkingApple = method == .apple }
            return outcome(error, email: nil, provider: method)
        }
    }

    private func email(_ address: String) async -> LioFormalOutcome {
        do {
            let request = try AccountSignIn.challengeRequest(email: address, language: language() == .chinese ? "zh" : "en")
            let attempt = accounts.beginFormalSignInAttempt()
            let (body, http) = try await read(request)
            try accounts.checkFormalSignIn(attempt)
            let challenge = try AccountSignIn.verifyChallenge(body, status: http.statusCode, contentType: contentType(http))
            return .code(LioFormalCodeRequest(challenge: challenge.id, link: false, email: address))
        } catch AccountSignIn.Failure.invalidInput {
            return .failed(.invalidEmail)
        } catch {
            return outcome(error, email: address, provider: nil)
        }
    }

    private func code(_ request: LioFormalCodeRequest, _ digits: String) async -> LioFormalOutcome {
        do {
            let session = try AccountSignIn.codeSessionRequest(link: request.link,
                challenge: .init(id: request.challenge, expiresAt: ""), code: digits)
            return try await finish(session, attempt: accounts.beginFormalSignInAttempt(), providerLogin: request.link, apple: request.link && linkingApple)
        } catch AccountSignIn.Failure.invalidInput {
            return .failed(.invalidCode)
        } catch {
            return outcome(error, email: request.email, provider: nil)
        }
    }

    /// @1.1 email + password. Every refusal of the password itself is one answer (401): wrong email or password,
    /// no password yet, cooling down.
    private func passwordSignIn(_ address: String, _ password: String) async -> LioFormalOutcome {
        guard passwordListed, !passwordRunning else { return .cancelled }
        guard AccountSignIn.emailShape(address) != nil else { return .failed(.invalidEmail) }
        passwordRunning = true
        defer { passwordRunning = false }
        do {
            return try await finish(AccountSignIn.passwordSessionRequest(email: address, password: password), attempt: accounts.beginFormalSignInAttempt())
        } catch AccountSignIn.Failure.denied, AccountSignIn.Failure.invalidInput {
            return .failed(.passwordDenied)
        } catch AccountSignIn.Failure.linkRequired {
            // @1.1 has no 409 for the password methods: fail closed rather than open a link-code page.
            return .failed(.unavailable)
        } catch {
            return outcome(error, email: address, provider: nil)
        }
    }

    /// @1.1 `password-setup`: the code proves the email; the new password is set and a session comes back.
    private func passwordSetup(_ request: LioFormalCodeRequest, _ digits: String, _ password: String) async -> LioFormalOutcome {
        guard passwordListed, !request.link, !passwordRunning else { return .cancelled }
        passwordRunning = true
        defer { passwordRunning = false }
        do {
            let setup = try AccountSignIn.passwordSetupRequest(challenge: .init(id: request.challenge, expiresAt: ""),
                                                               code: digits, password: password)
            return try await finish(setup, attempt: accounts.beginFormalSignInAttempt())
        } catch AccountSignIn.Failure.passwordRejected(let rule) {
            return .failed(.passwordRejected(LioPasswordRule(rawValue: rule.rawValue) ?? .common))
        } catch AccountSignIn.Failure.invalidInput {
            return .failed(.invalidCode)
        } catch AccountSignIn.Failure.linkRequired {
            return .failed(.unavailable)
        } catch {
            return outcome(error, email: request.email, provider: nil)
        }
    }

    /// The session request; a grant goes to the account host, a 409 becomes a link-code page.
    /// `apple`: this grant came from Sign in with Apple (directly or through its link code). The account is then
    /// remembered so that deleting it asks Apple for a fresh authorization (#2408); nothing about Apple is kept.
    private func finish(_ request: URLRequest, attempt: DevelopmentAccountHost.FormalSignInAttempt, providerLogin: Bool = false, apple: Bool = false) async throws -> LioFormalOutcome {
        try await accounts.finishFormalSignIn(attempt, providerLogin: providerLogin, exchange: { try await read(request) }) { response in
            let (body, http) = response
            let grant = try AccountSignIn.verifySession(body, status: http.statusCode, contentType: contentType(http), now: Date())
            let invite = DemoInviteSession.lio(grant: grant)
            let material = try SessionMaterial(trustedSDKBytes: JSONEncoder().encode(invite))
            if apple {
                AppleSignInAccounts(defaults: .standard).remember(DevelopmentSessionConfiguration.demo(invite).accountID)
                linkingApple = false
            }
            return material
        }
        return .signedIn
    }

    private func outcome(_ error: any Error, email: String?, provider: AccountSignIn.Method?) -> LioFormalOutcome {
        switch error {
        case AccountSignIn.Failure.linkRequired(let challenge):
            return .code(LioFormalCodeRequest(challenge: challenge.id, link: true, email: nil))
        case AccountSignIn.Failure.cancelled, is CancellationError: return .cancelled
        case AccountSignIn.Failure.denied, AccountSignIn.Failure.invalidInput:
            return .failed(provider == nil ? .denied : .providerDenied)
        case AccountSignIn.Failure.notOpen: return .failed(.notOpen)
        case GoogleUnreachable.network: return .failed(.providerUnreachable)
        default: return .failed(.unavailable)
        }
    }

    // MARK: Apple

    private func appleToken(_ nonce: AccountSignIn.Nonce) async throws -> String {
        let request = ASAuthorizationAppleIDProvider().createRequest()
        request.requestedScopes = [.email]
        request.nonce = nonce.forProvider
        let authorization = AppleAuthorization()
        apple = authorization
        defer { apple = nil }
        return try await authorization.run(request, .identityToken)
    }

    // MARK: Google

    private enum GoogleUnreachable: Error { case network }

    private func googleToken(_ nonce: AccountSignIn.Nonce) async throws -> String {
        guard let client = Self.googleClientID else { throw AccountSignIn.Failure.unavailable }
        let attempt = try GoogleAuthorization.attempt(clientID: client, nonce: nonce) { count in
            var bytes = [UInt8](repeating: 0, count: count)
            guard SecRandomCopyBytes(kSecRandomDefault, count, &bytes) == errSecSuccess else { return Data() }
            return Data(bytes)
        }
        guard attempt.verifier.count == 43, attempt.state.count == 22 else { throw AccountSignIn.Failure.unavailable }
        defer { web = nil }
        let callback: URL = try await withCheckedThrowingContinuation { continuation in
            // start() can return false and still call the handler (e.g. presentationContextInvalid); resume once only.
            let once = ResumeOnce(continuation)
            let session = ASWebAuthenticationSession(url: attempt.url, callbackURLScheme: attempt.callbackScheme) { url, error in
                if let url { once.resume(.success(url)) }
                else if (error as? ASWebAuthenticationSessionError)?.code == .canceledLogin {
                    once.resume(.failure(AccountSignIn.Failure.cancelled))
                } else { once.resume(.failure(GoogleUnreachable.network)) }
            }
            session.prefersEphemeralWebBrowserSession = true
            session.presentationContextProvider = self
            web = session
            if !session.start() { once.resume(.failure(GoogleUnreachable.network)) }
        }
        let code = try GoogleAuthorization.code(from: callback, attempt: attempt)
        let exchange = GoogleAuthorization.tokenRequest(code: code, clientID: client, attempt: attempt)
        let answer: (Data, HTTPURLResponse)
        do { answer = try await read(exchange) } catch { throw GoogleUnreachable.network }
        return try GoogleAuthorization.idToken(answer.0, status: answer.1.statusCode)
    }

    // MARK: HTTP

    private func contentType(_ http: HTTPURLResponse) -> String? { http.value(forHTTPHeaderField: "Content-Type") }

    private func read(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.httpCookieStorage = nil
        configuration.urlCache = nil
        configuration.urlCredentialStorage = nil
        configuration.timeoutIntervalForRequest = 15
        configuration.timeoutIntervalForResource = 25
        let session = URLSession(configuration: configuration, delegate: AccountSignInRedirectBlocker(), delegateQueue: nil)
        defer { session.invalidateAndCancel() }
        let (stream, response) = try await session.bytes(for: request)
        guard let http = response as? HTTPURLResponse, http.url == request.url else { throw AccountSignIn.Failure.invalidResponse }
        var body = Data()
        for try await byte in stream {
            guard body.count < AccountSignIn.maximumAnswer else { throw AccountSignIn.Failure.invalidResponse }
            body.append(byte)
        }
        return (body, http)
    }
}

extension AccountSignInClient: ASWebAuthenticationPresentationContextProviding {
    nonisolated func presentationAnchor(for session: ASWebAuthenticationSession) -> ASPresentationAnchor {
        MainActor.assumeIsolated { AccountSignInClient.keyWindow() }
    }

    static func keyWindow() -> UIWindow {
        UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }
            .flatMap(\.windows).first(where: \.isKeyWindow) ?? UIWindow()
    }
}

/// One Sign in with Apple sheet, answering one field of the credential: the identity token when signing in, the
/// authorization code when deleting the account (#2408). The other field is dropped unread.
@MainActor
final class AppleAuthorization: NSObject, ASAuthorizationControllerDelegate,
                                ASAuthorizationControllerPresentationContextProviding {
    enum Field { case identityToken, authorizationCode }
    private var continuation: CheckedContinuation<String, any Error>?
    /// Held until the sheet answers, so the delegate callback cannot be lost with the controller.
    private var controller: ASAuthorizationController?
    private var field = Field.identityToken

    func run(_ request: ASAuthorizationAppleIDRequest, _ field: Field) async throws -> String {
        self.field = field
        defer { controller = nil }
        return try await withCheckedThrowingContinuation { continuation in
            self.continuation = continuation
            let controller = ASAuthorizationController(authorizationRequests: [request])
            controller.delegate = self
            controller.presentationContextProvider = self
            self.controller = controller
            controller.performRequests()
        }
    }

    nonisolated func authorizationController(controller: ASAuthorizationController,
                                             didCompleteWithAuthorization authorization: ASAuthorization) {
        let credential = authorization.credential as? ASAuthorizationAppleIDCredential
        let token = credential?.identityToken.flatMap { String(data: $0, encoding: .utf8) }
        let code = credential?.authorizationCode.flatMap { String(data: $0, encoding: .utf8) }
        MainActor.assumeIsolated {
            let value = field == .identityToken ? token : code
            if let value { finish(.success(value)) } else { finish(.failure(AccountSignIn.Failure.unavailable)) }
        }
    }

    nonisolated func authorizationController(controller: ASAuthorizationController, didCompleteWithError error: any Error) {
        let cancelled = (error as? ASAuthorizationError)?.code == .canceled
        MainActor.assumeIsolated {
            finish(.failure(cancelled ? AccountSignIn.Failure.cancelled : AccountSignIn.Failure.unavailable))
        }
    }

    nonisolated func presentationAnchor(for controller: ASAuthorizationController) -> ASPresentationAnchor {
        MainActor.assumeIsolated { AccountSignInClient.keyWindow() }
    }

    private func finish(_ result: Result<String, any Error>) {
        continuation?.resume(with: result)
        continuation = nil
    }
}
/// Resumes the Google callback continuation at most once, whichever of several callbacks arrives first.
/// Not generic and not main-actor isolated: Swift 6.3.3 (Xcode 26.6) crashed in EarlyPerfInliner on the deinit of the
/// earlier generic, default-isolated NSLock class when building the optimized Beta app.
private nonisolated final class ResumeOnce: Sendable {
    private let pending: OSAllocatedUnfairLock<CheckedContinuation<URL, any Error>?>

    init(_ continuation: CheckedContinuation<URL, any Error>) { pending = OSAllocatedUnfairLock(initialState: continuation) }

    func resume(_ result: Result<URL, any Error>) {
        let continuation = pending.withLock { state -> CheckedContinuation<URL, any Error>? in
            defer { state = nil }
            return state
        }
        continuation?.resume(with: result)
    }
}
/// #2408 (CLEANUP-API@1.1): a fresh Sign in with Apple authorization on the final deletion step, asked only for an
/// account that signed in with Apple on this device and only when `G2CAppleRevocationEnabled = YES`. The code
/// (UTF-8, checked against the contract grammar) goes straight into that one confirmation request; it is never
/// logged, stored or put in a URL. nil means "no code": not enabled, not an Apple account, cancelled or failed.
@MainActor
enum AppleRevocationAuthorization {
    enum Outcome: Equatable, CustomStringConvertible {
        case notAsked, code(String), declined
        /// Never prints the code.
        var description: String {
            switch self {
            case .notAsked: "notAsked"
            case .code: "code(<redacted>)"
            case .declined: "declined"
            }
        }
    }

    static var enabledInBuild: Bool {
        AppleRevocationFeature.enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: AppleRevocationFeature.infoKey))
    }

    static func ask(account: UUID) async -> Outcome {
        guard enabledInBuild, AppleSignInAccounts(defaults: .standard).contains(account) else { return .notAsked }
        let request = ASAuthorizationAppleIDProvider().createRequest()  // no scope: only the code is wanted
        let authorization = AppleAuthorization()
        guard let code = try? await authorization.run(request, .authorizationCode),
              AccountCleanupClient.appleAuthorizationCodeAccepted(code) else { return .declined }
        return .code(code)
    }

    /// After the deletion was confirmed (with or without the code) the account is gone; forget it here.
    static func forget(account: UUID) { AppleSignInAccounts(defaults: .standard).forget(account) }
}
#endif
