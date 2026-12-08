import Foundation
import Testing
@testable import G2CDevelopmentConfiguration

/// ACCOUNT-SIGNIN@1 on the App side (#1883 P4): fixed origin, exact request shapes, strict answers, refusal mapping,
/// formal grants that renew only as formal grants, and Google PKCE without an SDK.
struct AccountSignInConfigurationTests {
    private let now = Date(timeIntervalSince1970: 1_795_000_000)
    private let json = "application/json"
    private let id = String(repeating: "a", count: 22)
    private let nonceValue = String(repeating: "n", count: 43)

    private func body(_ request: URLRequest) throws -> [String: String] {
        let bytes = try #require(request.httpBody)
        return try #require(try JSONSerialization.jsonObject(with: bytes) as? [String: String])
    }

    private func data(_ object: [String: Any]) throws -> Data { try JSONSerialization.data(withJSONObject: object) }

    private func refusal(_ code: String, extra: [String: Any] = [:]) throws -> Data {
        var object: [String: Any] = ["request_id": UUID().uuidString, "error": ["code": code, "category": "access"]]
        object.merge(extra) { $1 }
        return try data(object)
    }

    private func grant(version: String = "ACCOUNT-session.1", lifetime: TimeInterval = 3600,
                       subject: String = "m4-synthetic-demo-0123456789ab") throws -> Data {
        let expiry = now.addingTimeInterval(lifetime)
        let claims = try data(["sub": subject, "iss": "https://local.g2c.invalid", "aud": "g2c-local",
                               "exp": expiry.timeIntervalSince1970])
        return try data(["version": version, "access_token": "stub.\(GoogleAuthorization.base64URL(claims)).signature",
                         "subject": subject, "expires_at": ISO8601DateFormatter().string(from: expiry)])
    }

    @Test func requestsUseTheOneOriginAndExactKeySets() throws {
        #expect(AccountSignIn.optionsRequest().url?.absoluteString == "https://api-beta.go2china.space/v2/account-signin-options")
        let nonce = try AccountSignIn.nonceRequest(.apple)
        #expect(nonce.url?.absoluteString == "https://api-beta.go2china.space/v2/account-signin-nonces" && nonce.httpMethod == "POST")
        #expect(try body(nonce) == ["version": "ACCOUNT-signin-nonce.1", "method": "apple"])
        #expect(throws: AccountSignIn.Failure.invalidInput) { try AccountSignIn.nonceRequest(.email) }
        #expect(throws: AccountSignIn.Failure.invalidInput) { try AccountSignIn.nonceRequest(.password) }

        let challenge = try AccountSignIn.challengeRequest(email: " Trip@Example.com ", language: "zh")
        #expect(try body(challenge) == ["version": "ACCOUNT-email-challenge.1", "email": "Trip@Example.com", "language": "zh"])
        for bad in ["", "no-at-sign", "a@b", "a@@b.c", "@b.c", "a@.b", "a b@c.d", String(repeating: "x", count: 250) + "@e.io"] {
            #expect(throws: AccountSignIn.Failure.invalidInput) { try AccountSignIn.challengeRequest(email: bad, language: "en") }
        }
        #expect(throws: AccountSignIn.Failure.invalidInput) { try AccountSignIn.challengeRequest(email: "a@b.c", language: "fr") }

        let token = try AccountSignIn.tokenSessionRequest(method: .google, nonce: .init(id: id, value: nonceValue), idToken: "h.p.s")
        #expect(try body(token) == ["version": "ACCOUNT-signin.1", "method": "google", "nonce_id": id, "nonce": nonceValue,
                                    "id_token": "h.p.s"])
        #expect(throws: AccountSignIn.Failure.invalidInput) {
            try AccountSignIn.tokenSessionRequest(method: .apple, nonce: .init(id: "short", value: nonceValue), idToken: "h.p.s")
        }
        let link = try AccountSignIn.codeSessionRequest(link: true, challenge: .init(id: id, expiresAt: "x"), code: "012345")
        #expect(try body(link) == ["version": "ACCOUNT-signin.1", "method": "link", "challenge_id": id, "code": "012345"])
        for bad in ["12345", "1234567", "12a456", "１２３４５６"] {
            #expect(throws: AccountSignIn.Failure.invalidInput) {
                try AccountSignIn.codeSessionRequest(link: false, challenge: .init(id: id, expiresAt: "x"), code: bad)
            }
        }
    }

    @Test func optionsAreTheServerListInFixedOrderAndOffServerMeansNone() throws {
        let ok = try data(["version": "ACCOUNT-signin-options.1", "methods": ["apple", "email"]])
        #expect(try AccountSignIn.verifyOptions(ok, status: 200, contentType: json) == [.apple, .email])
        // ACCOUNT-SIGNIN@1.1: `password` comes last in the fixed order.
        let all = try data(["version": "ACCOUNT-signin-options.1", "methods": ["apple", "google", "email", "password"]])
        #expect(try AccountSignIn.verifyOptions(all, status: 200, contentType: json) == [.apple, .google, .email, .password])
        let only = try data(["version": "ACCOUNT-signin-options.1", "methods": ["password"]])
        #expect(try AccountSignIn.verifyOptions(only, status: 200, contentType: json) == [.password])
        #expect(try AccountSignIn.verifyOptions(Data("{}".utf8), status: 404, contentType: json) == [])
        let invalid: [[String: Any]] = [
            ["version": "ACCOUNT-signin-options.1", "methods": ["email", "apple"]],
            ["version": "ACCOUNT-signin-options.1", "methods": ["apple", "apple"]],
            ["version": "ACCOUNT-signin-options.1", "methods": ["password", "email"]],
            ["version": "ACCOUNT-signin-options.1", "methods": ["apple", "google", "email", "password", "password"]],
            ["version": "ACCOUNT-signin-options.1", "methods": ["facebook"]],
            ["version": "ACCOUNT-signin-options.2", "methods": []],
            ["version": "ACCOUNT-signin-options.1", "methods": [], "endpoint": "https://elsewhere.invalid"],
        ]
        for object in invalid {
            #expect(throws: AccountSignIn.Failure.invalidResponse) {
                try AccountSignIn.verifyOptions(data(object), status: 200, contentType: json)
            }
        }
        #expect(throws: AccountSignIn.Failure.invalidResponse) { try AccountSignIn.verifyOptions(ok, status: 200, contentType: "text/html") }
    }

    /// ACCOUNT-SIGNIN@1.1: the two password bodies, exact keys, the password unchanged, 1..256 code points.
    @Test func passwordRequestsMatchTheContract() throws {
        let signIn = try AccountSignIn.passwordSessionRequest(email: " Lin@Example.com ", password: " pass word ✓ ")
        #expect(signIn.url?.absoluteString == "https://api-beta.go2china.space/v2/account-sessions" && signIn.httpMethod == "POST")
        #expect(try body(signIn) == ["version": "ACCOUNT-signin.1", "method": "password", "email": "Lin@Example.com",
                                     "password": " pass word ✓ "])
        for bad in ["", "no-at-sign", "a@b", "a b@c.d"] {
            #expect(throws: AccountSignIn.Failure.invalidInput) { try AccountSignIn.passwordSessionRequest(email: bad, password: "x") }
        }
        #expect(throws: AccountSignIn.Failure.invalidInput) { try AccountSignIn.passwordSessionRequest(email: "a@b.c", password: "") }
        let longest = String(repeating: "密", count: 256)
        #expect(try body(AccountSignIn.passwordSessionRequest(email: "a@b.c", password: longest))["password"] == longest)
        #expect(throws: AccountSignIn.Failure.invalidInput) {
            try AccountSignIn.passwordSessionRequest(email: "a@b.c", password: longest + "x")
        }
        // A fully escaped password still fits the 8192-byte body limit.
        let escaped = String(repeating: "\u{0007}", count: 256)
        #expect(throws: Never.self) { try AccountSignIn.passwordSessionRequest(email: "a@b.c", password: escaped) }

        let setup = try AccountSignIn.passwordSetupRequest(challenge: .init(id: id, expiresAt: "x"), code: "012345", password: "lantern-river")
        #expect(try body(setup) == ["version": "ACCOUNT-signin.1", "method": "password-setup", "challenge_id": id,
                                    "code": "012345", "password": "lantern-river"])
        #expect(throws: AccountSignIn.Failure.invalidInput) {
            try AccountSignIn.passwordSetupRequest(challenge: .init(id: "short", expiresAt: "x"), code: "012345", password: "p")
        }
        #expect(throws: AccountSignIn.Failure.invalidInput) {
            try AccountSignIn.passwordSetupRequest(challenge: .init(id: id, expiresAt: "x"), code: "12345", password: "p")
        }
        #expect(throws: AccountSignIn.Failure.invalidInput) {
            try AccountSignIn.passwordSetupRequest(challenge: .init(id: id, expiresAt: "x"), code: "012345", password: "")
        }
    }

    @Test func refusedPasswordsCarryTheirRule() throws {
        for rule in ["length", "common", "email"] {
            let refusal = try refusal("ACCOUNT_PASSWORD_REJECTED", extra: ["password_rule": rule])
            #expect(throws: AccountSignIn.Failure.passwordRejected(AccountSignIn.PasswordRule(rawValue: rule)!)) {
                try AccountSignIn.verifySession(refusal, status: 400, contentType: json, now: now)
            }
        }
        for extra: [String: Any] in [[:], ["password_rule": "composition"], ["password_rule": 1]] {
            let refusal = try refusal("ACCOUNT_PASSWORD_REJECTED", extra: extra)
            #expect(throws: AccountSignIn.Failure.invalidResponse) {
                try AccountSignIn.verifySession(refusal, status: 400, contentType: json, now: now)
            }
        }
        #expect(throws: AccountSignIn.Failure.invalidResponse) {  // the code only means this with a 400
            try AccountSignIn.verifySession(refusal("ACCOUNT_PASSWORD_REJECTED", extra: ["password_rule": "length"]),
                                            status: 401, contentType: json, now: now)
        }
    }

    @Test func nonceAndChallengeAnswersAreExact() throws {
        let nonce = try AccountSignIn.verifyNonce(data(["version": "ACCOUNT-signin-nonce.1", "nonce_id": id, "nonce": nonceValue,
                                                        "expires_at": "2026-12-08T00:00:00Z"]), status: 200, contentType: json)
        #expect(nonce == .init(id: id, value: nonceValue))
        #expect(nonce.forProvider == AccountSignIn.providerNonce(nonceValue) && nonce.forProvider.count == 64)
        #expect(AccountSignIn.providerNonce("abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
        #expect(throws: AccountSignIn.Failure.invalidResponse) {
            try AccountSignIn.verifyNonce(data(["version": "ACCOUNT-signin-nonce.1", "nonce_id": id, "nonce": "short",
                                                "expires_at": "x"]), status: 200, contentType: json)
        }
        let challenge = try AccountSignIn.verifyChallenge(data(["version": "ACCOUNT-email-challenge.1", "challenge_id": id,
                                                                "expires_at": "2026-12-08T00:00:00Z"]), status: 202, contentType: json)
        #expect(challenge.id == id)
        #expect(throws: AccountSignIn.Failure.invalidResponse) {  // 200 is not the contract's 202
            try AccountSignIn.verifyChallenge(data(["version": "ACCOUNT-email-challenge.1", "challenge_id": id,
                                                    "expires_at": "x"]), status: 200, contentType: json)
        }
    }

    /// C8 review: options, nonce, challenge and refusals go through StrictJSONReader, so a duplicated key (which
    /// Foundation would quietly resolve to one of the two values) or trailing garbage fails closed.
    @Test func answersWithDuplicateKeysOrTrailingBytesAreRefused() throws {
        let bodies: [(String, Int, (Data) throws -> Void)] = [
            (#"{"version":"ACCOUNT-signin-options.1","methods":["apple"],"methods":["apple","google","email"]}"#, 200,
             { _ = try AccountSignIn.verifyOptions($0, status: 200, contentType: self.json) }),
            (#"{"version":"ACCOUNT-signin-options.1","methods":["apple"]} x"#, 200,
             { _ = try AccountSignIn.verifyOptions($0, status: 200, contentType: self.json) }),
            (#"{"version":"ACCOUNT-signin-nonce.1","nonce_id":"\#(id)","nonce":"\#(nonceValue)","nonce":"\#(nonceValue)","expires_at":"x"}"#, 200,
             { _ = try AccountSignIn.verifyNonce($0, status: 200, contentType: self.json) }),
            (#"{"version":"ACCOUNT-email-challenge.1","challenge_id":"\#(id)","challenge_id":"\#(id)","expires_at":"x"}"#, 202,
             { _ = try AccountSignIn.verifyChallenge($0, status: 202, contentType: self.json) }),
            (#"{"request_id":"\#(UUID().uuidString)","error":{"code":"ACCOUNT_SIGNIN_DENIED","code":"ACCOUNT_SIGNIN_NOT_OPEN"}}"#, 401,
             { _ = try AccountSignIn.verifyChallenge($0, status: 401, contentType: self.json) }),
        ]
        for (body, _, verify) in bodies {
            #expect(throws: AccountSignIn.Failure.invalidResponse) { try verify(Data(body.utf8)) }
        }
        // The same shapes without the duplicate still pass.
        #expect(try AccountSignIn.verifyOptions(Data(#"{"version":"ACCOUNT-signin-options.1","methods":["apple"]}"#.utf8),
                                                status: 200, contentType: json) == [.apple])
    }

    @Test func refusalsMapByStatusAndCodeTogether() throws {
        let cases: [(Int, String, AccountSignIn.Failure)] = [
            (400, "INVALID_INPUT", .invalidInput), (401, "ACCOUNT_SIGNIN_DENIED", .denied),
            (403, "ACCOUNT_SIGNIN_NOT_OPEN", .notOpen), (503, "ACCOUNT_SIGNIN_UNAVAILABLE", .unavailable),
            (401, "ACCOUNT_SIGNIN_UNAVAILABLE", .invalidResponse), (500, "INTERNAL", .invalidResponse),
            (401, "DEMO_INVITE_DENIED", .invalidResponse),
        ]
        for (status, code, failure) in cases {
            #expect(throws: failure) { try AccountSignIn.verifySession(refusal(code), status: status, contentType: json, now: now) }
        }
        let link = try refusal("ACCOUNT_LINK_REQUIRED", extra: ["challenge_id": id, "expires_at": "2026-12-08T00:00:00Z"])
        #expect(throws: AccountSignIn.Failure.linkRequired(.init(id: id, expiresAt: "2026-12-08T00:00:00Z"))) {
            try AccountSignIn.verifySession(link, status: 409, contentType: json, now: now)
        }
        #expect(throws: AccountSignIn.Failure.invalidResponse) {  // a 409 without its challenge is not a link
            try AccountSignIn.verifySession(refusal("ACCOUNT_LINK_REQUIRED"), status: 409, contentType: json, now: now)
        }
        #expect(throws: AccountSignIn.Failure.invalidResponse) {
            try AccountSignIn.verifySession(data(["error": ["code": "ACCOUNT_SIGNIN_DENIED"]]), status: 401, contentType: json, now: now)
        }
    }

    @Test func formalGrantIsAccountSessionAndRenewsOnlyAsOne() throws {
        let formal = try AccountSignIn.verifySession(grant(), status: 200, contentType: json, now: now)
        #expect(formal.version == "ACCOUNT-session.1")
        #expect(throws: AccountSignIn.Failure.invalidResponse) {  // an invitation grant is not a formal sign-in answer
            try AccountSignIn.verifySession(grant(version: "DEMO-invite-session.2"), status: 200, contentType: json, now: now)
        }
        #expect(throws: AccountSignIn.Failure.invalidResponse) {  // at most 7 days, like invitation sessions
            try AccountSignIn.verifySession(grant(lifetime: 604801), status: 200, contentType: json, now: now)
        }
        #expect(throws: AccountSignIn.Failure.invalidResponse) {
            try AccountSignIn.verifySession(grant(lifetime: -1), status: 200, contentType: json, now: now)
        }
        var extra = try #require(JSONSerialization.jsonObject(with: grant()) as? [String: Any])
        extra["refresh_token"] = "x"
        let padded = try data(extra)
        #expect(throws: AccountSignIn.Failure.invalidResponse) {  // exactly four fields (ACCOUNT-SIGNIN@1)
            try AccountSignIn.verifySession(padded, status: 200, contentType: json, now: now)
        }
        let session = DemoInviteSession.lio(grant: formal)
        let renewed = try DemoBetaConfiguration.verifyRenewalResponse(grant(lifetime: 604800), status: 200, contentType: json,
                                                                      previous: session, now: now)
        #expect(renewed.grant.version == "ACCOUNT-session.1" && renewed.version == "LIO-demo-session.1")
        #expect(try DemoInviteSession.decode(JSONEncoder().encode(renewed), now: now).grant.version == "ACCOUNT-session.1")
        #expect(throws: DemoBetaConfiguration.Failure.invalidResponse) {  // formal never turns into an invitation session
            try DemoBetaConfiguration.verifyRenewalResponse(grant(version: "DEMO-invite-session.2"), status: 200,
                                                            contentType: json, previous: session, now: now)
        }
        let invitation = DemoInviteSession.lio(grant: try DemoInviteGrant.decode(grant(version: "DEMO-invite-session.2"), now: now))
        #expect(throws: DemoBetaConfiguration.Failure.invalidResponse) {  // nor an invitation session into a formal one
            try DemoBetaConfiguration.verifyRenewalResponse(grant(), status: 200, contentType: json, previous: invitation, now: now)
        }
    }

    @Test func googleUsesPKCEStateAndTheServerNonceWithoutASecret() throws {
        let client = "1234567890-abcDEF.apps.googleusercontent.com"
        #expect(try GoogleAuthorization.callbackScheme(clientID: client) == "com.googleusercontent.apps.1234567890-abcDEF")
        for bad in ["", "evil.example.com", ".apps.googleusercontent.com", "a/b.apps.googleusercontent.com"] {
            #expect(throws: AccountSignIn.Failure.invalidInput) { try GoogleAuthorization.callbackScheme(clientID: bad) }
        }
        let nonce = AccountSignIn.Nonce(id: id, value: nonceValue)
        var counter: UInt8 = 0
        let attempt = try GoogleAuthorization.attempt(clientID: client, nonce: nonce) { count in
            counter += 1; return Data(repeating: counter, count: count)
        }
        let items = Dictionary(uniqueKeysWithValues: try #require(URLComponents(url: attempt.url, resolvingAgainstBaseURL: false)?
            .queryItems).map { ($0.name, $0.value ?? "") })
        #expect(attempt.url.host == "accounts.google.com" && attempt.url.scheme == "https")
        #expect(items["scope"] == "openid email" && items["response_type"] == "code" && items["code_challenge_method"] == "S256")
        #expect(items["nonce"] == nonce.forProvider && items["nonce"] != nonceValue)
        #expect(items["state"] == attempt.state && items["redirect_uri"] == attempt.redirect && items["client_secret"] == nil)
        #expect(items["code_challenge"] != attempt.verifier && attempt.verifier.count == 43)

        let back = try #require(URL(string: attempt.redirect + "?state=\(attempt.state)&code=4/abc"))
        #expect(try GoogleAuthorization.code(from: back, attempt: attempt) == "4/abc")
        let forged = [attempt.redirect + "?state=other&code=x", attempt.redirect + "?state=\(attempt.state)",
                      attempt.redirect + "?state=\(attempt.state)&code=a&code=b", "evil:/oauth2redirect?state=\(attempt.state)&code=x",
                      attempt.redirect + "?error=access_denied&state=other",
                      attempt.redirect + "?error=access_denied&state=\(attempt.state)&code=x"]
        for raw in forged {
            #expect(throws: AccountSignIn.Failure.invalidResponse) {
                try GoogleAuthorization.code(from: URL(string: raw)!, attempt: attempt)
            }
        }
        #expect(throws: AccountSignIn.Failure.cancelled) {
            try GoogleAuthorization.code(from: URL(string: attempt.redirect + "?error=access_denied&state=\(attempt.state)")!,
                                         attempt: attempt)
        }
        #expect(throws: AccountSignIn.Failure.unavailable) {
            try GoogleAuthorization.code(from: URL(string: attempt.redirect + "?error=server_error&state=\(attempt.state)")!,
                                         attempt: attempt)
        }
        let exchange = GoogleAuthorization.tokenRequest(code: "4/abc", clientID: client, attempt: attempt)
        #expect(exchange.url?.absoluteString == "https://oauth2.googleapis.com/token")
        let form = String(decoding: try #require(exchange.httpBody), as: UTF8.self)
        #expect(form.contains("code=4%2Fabc") && form.contains("code_verifier=\(attempt.verifier)") && !form.contains("secret"))
        #expect(try GoogleAuthorization.idToken(data(["id_token": "a.b.c", "access_token": "x"]), status: 200) == "a.b.c")
        #expect(throws: AccountSignIn.Failure.unavailable) { try GoogleAuthorization.idToken(data(["access_token": "x"]), status: 200) }
    }
}
