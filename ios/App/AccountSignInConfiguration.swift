import CryptoKit
import Foundation
import CJStrictJSON

/// Every ACCOUNT-SIGNIN answer is one JSON object; duplicate keys (which Foundation silently collapses) fail it.
private enum AccountSignInJSONPolicy: StrictJSONPolicy {
    static let failure = AccountSignIn.Failure.invalidResponse
    static let requiresObjectRoot = true
    static let maximumDepth = 4
}

/// Formal sign-in, App side of ACCOUNT-SIGNIN@1 and its additive @1.1 (email + password, ADR-0013) (ADR-0011, #1883). Requests and strict answer checks only; the
/// network calls live in AccountSignInClient (App target). The endpoint is the one Beta origin; no answer ever
/// chooses a URL except Google's own fixed authorization and token endpoints.
///
/// Off unless the build says `G2CFormalSignInEnabled = YES`, and even then only the methods the server lists in
/// `GET /v2/account-signin-options` are shown (an off server answers 404, which means "none").
enum AccountSignIn {
    static let optionsVersion = "ACCOUNT-signin-options.1"
    static let nonceVersion = "ACCOUNT-signin-nonce.1"
    static let challengeVersion = "ACCOUNT-email-challenge.1"
    static let signinVersion = "ACCOUNT-signin.1"
    static let sessionVersion = "ACCOUNT-session.1"
    static let optionsPath = "/v2/account-signin-options"
    static let noncePath = "/v2/account-signin-nonces"
    static let challengePath = "/v2/account-email-challenges"
    static let sessionsPath = "/v2/account-sessions"
    static let maximumAnswer = 65536

    /// The server's fixed order (ACCOUNT-SIGNIN@1.1): `password` is listed last when the server has it on.
    nonisolated enum Method: String, CaseIterable, Sendable {
        case apple, google, email, password
        var usesProviderToken: Bool { self == .apple || self == .google }
    }

    /// ACCOUNT-SIGNIN@1.1 `password_rule` of a 400 `ACCOUNT_PASSWORD_REJECTED`.
    nonisolated enum PasswordRule: String, Sendable { case length, common, email }
    /// @1.1: a password is 1..256 code points on the wire; these two bodies may be up to 8192 bytes.
    static let passwordLimit = 256
    static let passwordBodyLimit = 8192

    nonisolated struct Challenge: Equatable, Sendable {
        let id: String
        let expiresAt: String
    }

    nonisolated struct Nonce: Equatable, Sendable {
        let id: String
        let value: String
        /// `hex(SHA-256(nonce))`: what Apple's `request.nonce` and Google's `nonce` parameter carry.
        var forProvider: String { AccountSignIn.providerNonce(value) }
    }

    nonisolated enum Failure: Error, Equatable, Sendable {
        case invalidInput, denied, notOpen, unavailable, invalidResponse, cancelled
        case linkRequired(Challenge)
        case passwordRejected(PasswordRule)
    }

    // MARK: Requests

    static func optionsRequest() -> URLRequest {
        var request = URLRequest(url: DemoBetaConfiguration.endpoint.appending(path: optionsPath))
        request.httpMethod = "GET"
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        return request
    }

    static func nonceRequest(_ method: Method) throws -> URLRequest {
        guard method.usesProviderToken else { throw Failure.invalidInput }
        return try post(noncePath, ["version": nonceVersion, "method": method.rawValue])
    }

    static func challengeRequest(email: String, language: String) throws -> URLRequest {
        guard let trimmed = emailShape(email), ["en", "zh"].contains(language) else { throw Failure.invalidInput }
        return try post(challengePath, ["version": challengeVersion, "email": trimmed, "language": language])
    }

    /// The trimmed email when it has one `@` and a dotted domain, the public shape rule the server also applies.
    static func emailShape(_ email: String) -> String? {
        let trimmed = email.trimmingCharacters(in: .whitespacesAndNewlines)
        let parts = trimmed.split(separator: "@", omittingEmptySubsequences: false)
        guard (1...254).contains(trimmed.utf8.count), parts.count == 2, !parts[0].isEmpty, parts[1].contains("."),
              !parts[1].hasPrefix("."), !parts[1].hasSuffix("."),
              trimmed.unicodeScalars.allSatisfy({ !CharacterSet.whitespacesAndNewlines.union(.controlCharacters).contains($0) })
        else { return nil }
        return trimmed
    }

    /// @1.1 `method:"password"`: the password goes as typed (the worker applies NFKC), never trimmed or logged.
    static func passwordSessionRequest(email: String, password: String) throws -> URLRequest {
        guard let trimmed = emailShape(email), passwordFits(password) else { throw Failure.invalidInput }
        return try post(sessionsPath, ["version": signinVersion, "method": "password", "email": trimmed, "password": password],
                        limit: passwordBodyLimit)
    }

    /// @1.1 `method:"password-setup"`: register, reset and adding a password are this one request.
    static func passwordSetupRequest(challenge: Challenge, code: String, password: String) throws -> URLRequest {
        let digits = code.trimmingCharacters(in: .whitespaces)
        guard matches(challenge.id, .id), matches(digits, .code), passwordFits(password) else { throw Failure.invalidInput }
        return try post(sessionsPath, ["version": signinVersion, "method": "password-setup", "challenge_id": challenge.id,
                                       "code": digits, "password": password], limit: passwordBodyLimit)
    }

    private static func passwordFits(_ password: String) -> Bool { (1...passwordLimit).contains(password.unicodeScalars.count) }

    static func tokenSessionRequest(method: Method, nonce: Nonce, idToken: String) throws -> URLRequest {
        guard method.usesProviderToken, matches(nonce.id, .id), matches(nonce.value, .nonce), matches(idToken, .jwt) else {
            throw Failure.invalidInput
        }
        return try post(sessionsPath, ["version": signinVersion, "method": method.rawValue, "nonce_id": nonce.id,
                                       "nonce": nonce.value, "id_token": idToken])
    }

    /// `link` completes a 409: the code went to the email that already holds an account.
    static func codeSessionRequest(link: Bool, challenge: Challenge, code: String) throws -> URLRequest {
        let digits = code.trimmingCharacters(in: .whitespaces)
        guard matches(challenge.id, .id), matches(digits, .code) else { throw Failure.invalidInput }
        return try post(sessionsPath, ["version": signinVersion, "method": link ? "link" : "email",
                                       "challenge_id": challenge.id, "code": digits])
    }

    private static func post(_ path: String, _ body: [String: String], limit: Int = 4096) throws -> URLRequest {
        var request = URLRequest(url: DemoBetaConfiguration.endpoint.appending(path: path))
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        let bytes = try JSONSerialization.data(withJSONObject: body, options: [.sortedKeys])
        guard bytes.count <= limit else { throw Failure.invalidInput }
        request.httpBody = bytes
        return request
    }

    // MARK: Answers

    /// 404 means the server has formal sign-in off: no method is shown.
    static func verifyOptions(_ bytes: Data, status: Int, contentType: String?) throws -> [Method] {
        if status == 404 { return [] }
        let object = try answer(bytes, status: status, contentType: contentType, expected: 200)
        guard Set(object.keys) == ["version", "methods"], object["version"] as? String == optionsVersion,
              let names = object["methods"] as? [String], names.count <= Method.allCases.count else {
            throw Failure.invalidResponse
        }
        let methods = try names.map { name -> Method in
            guard let method = Method(rawValue: name) else { throw Failure.invalidResponse }
            return method
        }
        // The fixed order apple, google, email, password, each at most once.
        guard methods == Method.allCases.filter(methods.contains) else { throw Failure.invalidResponse }
        return methods
    }

    static func verifyNonce(_ bytes: Data, status: Int, contentType: String?) throws -> Nonce {
        let object = try answer(bytes, status: status, contentType: contentType, expected: 200)
        guard Set(object.keys) == ["version", "nonce_id", "nonce", "expires_at"], object["version"] as? String == nonceVersion,
              let id = object["nonce_id"] as? String, matches(id, .id),
              let value = object["nonce"] as? String, matches(value, .nonce),
              object["expires_at"] is String else { throw Failure.invalidResponse }
        return Nonce(id: id, value: value)
    }

    static func verifyChallenge(_ bytes: Data, status: Int, contentType: String?) throws -> Challenge {
        let object = try answer(bytes, status: status, contentType: contentType, expected: 202)
        guard Set(object.keys) == ["version", "challenge_id", "expires_at"], object["version"] as? String == challengeVersion,
              let id = object["challenge_id"] as? String, matches(id, .id),
              let expires = object["expires_at"] as? String else { throw Failure.invalidResponse }
        return Challenge(id: id, expiresAt: expires)
    }

    static func verifySession(_ bytes: Data, status: Int, contentType: String?, now: Date) throws -> DemoInviteGrant {
        let object = try answer(bytes, status: status, contentType: contentType, expected: 200)  // throws every refusal
        guard Set(object.keys) == ["version", "access_token", "subject", "expires_at"],  // exactly four fields
              let grant = try? DemoInviteGrant.decode(bytes, now: now), grant.version == sessionVersion else {
            throw Failure.invalidResponse
        }
        return grant
    }

    /// Checks the media type and size, then either returns the success object or throws the mapped refusal.
    private static func answer(_ bytes: Data, status: Int, contentType: String?, expected: Int) throws -> [String: Any] {
        guard (1...maximumAnswer).contains(bytes.count),
              contentType?.split(separator: ";").first?.trimmingCharacters(in: .whitespaces).lowercased() == "application/json"
        else { throw Failure.invalidResponse }
        // Grammar and duplicate keys first (options, nonce, challenge, session and every refusal), then Foundation.
        var strict = StrictJSONReader<AccountSignInJSONPolicy>(bytes: Array(bytes))
        do { try strict.check() } catch { throw Failure.invalidResponse }  // the reader can pass Foundation's error through
        guard let object = try? JSONSerialization.jsonObject(with: bytes) as? [String: Any] else {
            throw Failure.invalidResponse
        }
        if status == expected { return object }
        guard let request = object["request_id"] as? String, UUID(uuidString: request) != nil,
              let error = object["error"] as? [String: Any], let code = error["code"] as? String else {
            throw Failure.invalidResponse
        }
        switch (status, code) {
        case (400, "INVALID_INPUT"): throw Failure.invalidInput
        case (400, "ACCOUNT_PASSWORD_REJECTED"):
            guard let name = object["password_rule"] as? String, let rule = PasswordRule(rawValue: name) else {
                throw Failure.invalidResponse
            }
            throw Failure.passwordRejected(rule)
        case (401, "ACCOUNT_SIGNIN_DENIED"): throw Failure.denied
        case (403, "ACCOUNT_SIGNIN_NOT_OPEN"): throw Failure.notOpen
        case (409, "ACCOUNT_LINK_REQUIRED"):
            guard let id = object["challenge_id"] as? String, matches(id, .id),
                  let expires = object["expires_at"] as? String else { throw Failure.invalidResponse }
            throw Failure.linkRequired(Challenge(id: id, expiresAt: expires))
        case (503, "ACCOUNT_SIGNIN_UNAVAILABLE"): throw Failure.unavailable
        default: throw Failure.invalidResponse
        }
    }

    // MARK: Shapes

    nonisolated static func providerNonce(_ nonce: String) -> String {
        SHA256.hash(data: Data(nonce.utf8)).map { String(format: "%02x", $0) }.joined()
    }

    /// Server shapes (deploy/hk/formal_signin.py): ID `[A-Za-z0-9_-]{22,64}`, nonce `{43}`, code `[0-9]{6}`, JWT three
    /// url-safe segments.
    nonisolated enum Shape: Sendable {
        case id, nonce, code, jwt

        func accepts(_ value: String) -> Bool {
            let bytes = Array(value.utf8)
            let urlSafe: (UInt8) -> Bool = { (48...57).contains($0) || (65...90).contains($0) || (97...122).contains($0) || $0 == 45 || $0 == 95 }
            switch self {
            case .id: return (22...64).contains(bytes.count) && bytes.allSatisfy(urlSafe)
            case .nonce: return bytes.count == 43 && bytes.allSatisfy(urlSafe)
            case .code: return bytes.count == 6 && bytes.allSatisfy { (48...57).contains($0) }
            case .jwt:
                let parts = bytes.split(separator: 46, omittingEmptySubsequences: false)
                return bytes.count <= 16384 && parts.count == 3 && parts.allSatisfy { !$0.isEmpty && $0.allSatisfy(urlSafe) }
            }
        }
    }

    private static func matches(_ value: String, _ shape: Shape) -> Bool { shape.accepts(value) }
}

/// Google without the GoogleSignIn SDK (ADR-0011 section 5): authorization code + PKCE (S256) + state + the server
/// nonce, scope `openid email` only, exchanged on the device for the ID token. The iOS client needs no secret.
enum GoogleAuthorization {
    static let authorizationEndpoint = URL(string: "https://accounts.google.com/o/oauth2/v2/auth")!
    static let tokenEndpoint = URL(string: "https://oauth2.googleapis.com/token")!

    nonisolated struct Attempt: Equatable, Sendable {
        let url: URL
        let callbackScheme: String
        let redirect: String
        let state: String
        let verifier: String
    }

    /// `<number>-<id>.apps.googleusercontent.com` → scheme `com.googleusercontent.apps.<number>-<id>`.
    static func callbackScheme(clientID: String) throws -> String {
        let suffix = ".apps.googleusercontent.com"
        let head = clientID.dropLast(suffix.count)
        guard clientID.hasSuffix(suffix), !head.isEmpty, head.count <= 128,
              head.unicodeScalars.allSatisfy({ CharacterSet.alphanumerics.contains($0) || $0 == "-" }),
              head.unicodeScalars.allSatisfy({ $0.isASCII }) else { throw AccountSignIn.Failure.invalidInput }
        return "com.googleusercontent.apps." + head
    }

    static func attempt(clientID: String, nonce: AccountSignIn.Nonce, random: (Int) -> Data) throws -> Attempt {
        let scheme = try callbackScheme(clientID: clientID)
        let redirect = scheme + ":/oauth2redirect"
        let verifier = base64URL(random(32))
        let state = base64URL(random(16))
        let challenge = base64URL(Data(SHA256.hash(data: Data(verifier.utf8))))
        var components = URLComponents(url: authorizationEndpoint, resolvingAgainstBaseURL: false)!
        components.queryItems = [
            .init(name: "client_id", value: clientID), .init(name: "redirect_uri", value: redirect),
            .init(name: "response_type", value: "code"), .init(name: "scope", value: "openid email"),
            .init(name: "state", value: state), .init(name: "nonce", value: nonce.forProvider),
            .init(name: "code_challenge", value: challenge), .init(name: "code_challenge_method", value: "S256"),
            .init(name: "prompt", value: "select_account"),
        ]
        return Attempt(url: components.url!, callbackScheme: scheme, redirect: redirect, state: state, verifier: verifier)
    }

    /// Success and error callbacks must both match the redirect and the current attempt.
    static func code(from callback: URL, attempt: Attempt) throws -> String {
        guard callback.absoluteString.hasPrefix(attempt.redirect + "?"),
              let items = URLComponents(url: callback, resolvingAgainstBaseURL: false)?.queryItems else {
            throw AccountSignIn.Failure.invalidResponse
        }
        let states = items.filter { $0.name == "state" }, codes = items.filter { $0.name == "code" }
        guard states.count == 1, states[0].value == attempt.state else { throw AccountSignIn.Failure.invalidResponse }
        let errors = items.filter { $0.name == "error" }
        if !errors.isEmpty {
            guard errors.count == 1, codes.isEmpty else { throw AccountSignIn.Failure.invalidResponse }
            if errors[0].value == "access_denied" { throw AccountSignIn.Failure.cancelled }
            throw AccountSignIn.Failure.unavailable
        }
        guard codes.count == 1,
              let code = codes[0].value, (1...2048).contains(code.utf8.count) else { throw AccountSignIn.Failure.invalidResponse }
        return code
    }

    static func tokenRequest(code: String, clientID: String, attempt: Attempt) -> URLRequest {
        var request = URLRequest(url: tokenEndpoint)
        request.httpMethod = "POST"
        request.setValue("application/x-www-form-urlencoded", forHTTPHeaderField: "Content-Type")
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        let form: [(String, String)] = [("grant_type", "authorization_code"), ("code", code), ("client_id", clientID),
                                        ("redirect_uri", attempt.redirect), ("code_verifier", attempt.verifier)]
        var allowed = CharacterSet.alphanumerics; allowed.insert(charactersIn: "-._~")
        request.httpBody = Data(form.map { name, value in
            name + "=" + (value.addingPercentEncoding(withAllowedCharacters: allowed) ?? "")
        }.joined(separator: "&").utf8)
        return request
    }

    /// Only the ID token is kept; Google's access and refresh tokens are dropped unread.
    static func idToken(_ bytes: Data, status: Int) throws -> String {
        guard status == 200, (1...AccountSignIn.maximumAnswer).contains(bytes.count),
              let object = try? JSONSerialization.jsonObject(with: bytes) as? [String: Any],
              let token = object["id_token"] as? String, token.split(separator: ".").count == 3 else {
            throw AccountSignIn.Failure.unavailable
        }
        return token
    }

    static func base64URL(_ data: Data) -> String {
        data.base64EncodedString().replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
    }
}

/// Apple token revocation at account deletion (#2408, CLEANUP-API@1.1). Off unless the build says
/// `G2CAppleRevocationEnabled = YES`: an older server answers a @1.1 confirmation with 400, so the switch goes on
/// only for builds whose server already runs #2560 (18cab8da) and #2571 (798c5d39, which binds @1.1 to the @1
/// bytes), with the Apple sign-in method and its four worker keys set (else the code is dropped). Off, every
/// confirmation stays @1 as before.
enum AppleRevocationFeature {
    static let infoKey = "G2CAppleRevocationEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }
}

/// The accounts that signed in with Apple on this device, so that only they are asked for a fresh Apple
/// authorization when deleting (#2408); any other account deletes exactly as before. Each entry is the local
/// account namespace (a SHA-256-derived UUID of the subject), not the subject, the email or any Apple identifier.
/// Not a secret and not proof of anything: a missing entry only means no Apple sheet, so no revocation.
struct AppleSignInAccounts {
    static let key = "g2c.account.signin.apple.v1"
    static let limit = 16
    let defaults: UserDefaults

    func contains(_ account: UUID) -> Bool { entries.contains(account.uuidString) }

    func remember(_ account: UUID) {
        var next = entries.filter { $0 != account.uuidString }
        next.append(account.uuidString)
        defaults.set(Array(next.suffix(Self.limit)), forKey: Self.key)
    }

    func forget(_ account: UUID) {
        let next = entries.filter { $0 != account.uuidString }
        if next.isEmpty { defaults.removeObject(forKey: Self.key) } else { defaults.set(next, forKey: Self.key) }
    }

    private var entries: [String] {
        (defaults.array(forKey: Self.key) as? [String] ?? []).filter { UUID(uuidString: $0) != nil }
    }
}
