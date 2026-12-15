import XCTest

/// #1883 L1: Apple, Google and email each sign in once and sign out again, on the generated fixture App
/// (check_formal_signin.py) against the real worker core, private PG and local test providers.
/// The Apple system sheet is replaced in the generated copy; real providers are not exercised.
@MainActor final class FormalSignInUITests: XCTestCase {
    private let endpoint = "__SIGNIN_ENDPOINT__"
    /// check_formal_signin.py --signin-a: the design A first screen (#2546) with the password group (ACCOUNT-SIGNIN@1.1).
    private let designA = __SIGNIN_A__

    override func setUp() async throws {
        continueAfterFailure = false
    }

    func testAppleSignInThenSignOut() throws {
        let app = try launchSignedOut()
        app.buttons["lio.signin.apple"].tap()
        agreeToDemoNotice(app)
        let subject = try assertSignedIn(app, method: "apple")
        try assertColdReturn(app, subject: subject)
        try signOut(app, subject: subject)

        for language in ["en", "zh-Hans"] {
            let retry = try launchSignedOut()
            retry.buttons["lio.signin.apple"].tap()
            agreeToDemoNotice(retry)
            XCTAssertEqual(try assertSignedIn(retry, method: "repeat"), subject)
            retry.launchEnvironment["FORMAL_EXIT_FAILURE"] = "1"
            retry.launchArguments = ["-cj.ui.language.v1", language, "-lio.ui.appearance.v1", "light"]
            try assertColdReturn(retry, subject: subject)
            retry.launchEnvironment.removeValue(forKey: "FORMAL_EXIT_FAILURE")
            try signOut(retry, subject: subject, failureLanguage: language)
        }
    }

    func testEmailSignInThenSignOut() async throws {
        try XCTSkipIf(designA, "design A signs in with a password; the email code serves register and reset")
        let app = try launchSignedOut()
        app.buttons["lio.signin.email"].tap()
        agreeToDemoNotice(app)
        let field = app.textFields["lio.formal.email"]
        XCTAssertTrue(field.waitForExistence(timeout: 10))
        field.tap()
        field.typeText("__UI_EMAIL__")
        app.buttons["lio.formal.email.send"].tap()
        let code = app.textFields["lio.formal.code"]
        XCTAssertTrue(code.waitForExistence(timeout: 20))
        keep(app, "email-code-page")
        let digits = try await emailCode("__UI_EMAIL__")
        code.tap()
        code.typeText(digits)
        app.buttons["lio.formal.code.submit"].tap()
        let subject = try assertSignedIn(app, method: "email")
        try signOut(app, subject: subject)
    }

    func testGoogleSignInThenSignOut() throws {
        let app = try launchSignedOut()
        app.buttons["lio.signin.google"].tap()
        agreeToDemoNotice(app)
        // ASWebAuthenticationSession opens the local authorization page, which redirects straight back to the
        // callback scheme. An ephemeral session normally asks nothing; if the system still asks, continue.
        let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
        let proceed = springboard.buttons["Continue"]
        if proceed.waitForExistence(timeout: 4) { proceed.tap() }
        let subject = try assertSignedIn(app, method: "google")
        try assertColdReturn(app, subject: subject)
        try signOut(app, subject: subject)
    }

    /// Design A, real worker: register (email code + new password), sign out, sign in with the password, reset it
    /// (same account), then the old password is refused with the one answer and the new one signs in.
    func testPasswordRegisterSignInAndReset() async throws {
        try XCTSkipUnless(designA, "design A only")
        let address = "__UI_PASSWORD_EMAIL__"
        // Register.
        var app = try launchSignedOut()
        typeEmail(app, address)
        app.buttons["lio.signin.a.register"].tap()
        agreeToDemoNotice(app)
        XCTAssertTrue(app.staticTexts["lio.signin.a.register.heading"].waitForExistence(timeout: 10))
        XCTAssertEqual(app.textFields["lio.signin.a.register.email"].value as? String, address)
        try await setPassword(app, flow: "register", password: "lantern-river-42", address: address)
        let subject = try assertSignedIn(app, method: "password-register")
        try signOut(app, subject: subject)

        // Sign in with the password.
        app = try launchSignedOut()
        try signInWithPassword(app, address, "lantern-river-42")
        XCTAssertEqual(try assertSignedIn(app, method: "password"), subject)
        try signOut(app, subject: subject)

        // Reset from "Forgot password?", which carries the email.
        app = try launchSignedOut()
        typeEmail(app, address)
        app.buttons["lio.signin.a.forgot"].tap()
        agreeToDemoNotice(app)
        XCTAssertTrue(app.staticTexts["lio.signin.a.reset.heading"].waitForExistence(timeout: 10))
        XCTAssertEqual(app.textFields["lio.signin.a.reset.email"].value as? String, address)
        try await setPassword(app, flow: "reset", password: "harbour-lights-7", address: address)
        XCTAssertEqual(try assertSignedIn(app, method: "password-reset"), subject)
        try signOut(app, subject: subject)

        // The old password now gets the one answer; the new one signs in.
        app = try launchSignedOut()
        try signInWithPassword(app, address, "lantern-river-42")
        let status = app.staticTexts["lio.signin.status"]
        XCTAssertTrue(status.waitForExistence(timeout: 20))
        XCTAssertTrue(status.label.contains("Email or password is incorrect."), status.label)
        keep(app, "password-old-refused")
        let password = app.secureTextFields["lio.signin.a.password"]
        password.tap()
        password.typeText("harbour-lights-7")
        app.buttons["lio.signin.a.submit"].tap()
        agreeToDemoNotice(app)
        XCTAssertEqual(try assertSignedIn(app, method: "password-after-reset"), subject)
        try signOut(app, subject: subject)
    }

    private func assertColdReturn(_ app: XCUIApplication, subject: String) throws {
        app.terminate()
        app.launch()
        let restored = try assertSignedIn(app, method: "restored")
        XCTAssertTrue(restored == subject)
    }

    // MARK: Steps

    private func launchSignedOut() throws -> XCUIApplication {
        let app = XCUIApplication()
        app.launchEnvironment = ["B691_LOCAL_ENDPOINT": endpoint]
        app.launchArguments = ["-cj.ui.language.v1", "en", "-lio.ui.appearance.v1", "light"]
        app.launch()
        XCTAssertTrue(app.staticTexts["lio.signin.heading"].waitForExistence(timeout: 20))
        // The server lists apple, google, email, password; Google shows only because the copy carries a client ID.
        // Design A shows the password group instead of the email-code button.
        for id in ["lio.signin.apple", "lio.signin.google"] + (designA ? [] : ["lio.signin.email"]) {
            XCTAssertTrue(app.buttons[id].waitForExistence(timeout: 15), id)
            XCTAssertTrue(app.buttons[id].isHittable, id)
        }
        if designA {
            XCTAssertTrue(app.textFields["lio.signin.a.email"].waitForExistence(timeout: 15), "password listed")
            XCTAssertTrue(app.secureTextFields["lio.signin.a.password"].exists)
            XCTAssertFalse(app.buttons["lio.signin.email"].exists)
        }
        try expectLabel(app, "fixture.signin.state", "not-signed-in")
        app.buttons["fixture.signin.inspect"].tap()
        // A fresh simulator has no item; after an earlier case's sign-out the slot holds the block marker.
        let saved = app.staticTexts["fixture.signin.material"].label
        XCTAssertTrue(["empty", "blocked"].contains(saved), saved)
        keep(app, "signin-screen")
        return app
    }

    @discardableResult
    private func assertSignedIn(_ app: XCUIApplication, method: String) throws -> String {
        let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
        XCTAssertTrue(composer.waitForExistence(timeout: 40), "Lio home after \(method) sign-in")
        XCTAssertFalse(app.staticTexts["lio.signin.heading"].exists)
        try expectLabel(app, "fixture.signin.state", "signed-in")
        app.buttons["fixture.signin.inspect"].tap()
        try expectLabel(app, "fixture.signin.material", "present")
        let subject = app.staticTexts["fixture.signin.subject"].label
        XCTAssertNotNil(subject.range(of: "^m4-synthetic-demo-[a-z0-9]{12}$", options: .regularExpression), subject)
        print("FORMAL_L1_SUBJECT \(method) \(subject)")
        keep(app, "signed-in-\(method)")
        return subject
    }

    private func signOut(_ app: XCUIApplication, subject: String, failureLanguage: String? = nil) throws {
        // The account menu (LioHome's `menu` content: settings, Delete account, Sign out) lives on the Me tab.
        // iOS 27 tab bars fill the symbol (the image reads person.crop.circle.fill) and the button carries only its
        // title, so use the language pinned by the launch arguments.
        let chinese = failureLanguage == "zh-Hans"
        let me = app.tabBars.buttons[chinese ? "我的" : "Me"]
        XCTAssertTrue(me.waitForExistence(timeout: 10))
        me.tap()
        let out = app.buttons[chinese ? "退出登录" : "Sign out"]
        // The Me page builds its rows lazily on iOS 27: scroll until the row exists and can be tapped.
        for _ in 0..<10 where !(out.exists && out.isHittable) { app.swipeUp() }
        XCTAssertTrue(out.exists && out.isHittable)
        keep(app, "me-sign-out")
        out.tap()
        if failureLanguage != nil {
            let retry = app.buttons["lio.signout.retry"]
            for _ in 0..<2 {
                XCTAssertTrue(retry.waitForExistence(timeout: 10))
                XCTAssertTrue(app.staticTexts[chinese ? "退出未完成，请重试" : "Sign-out incomplete. Try again."].exists)
                XCTAssertTrue(app.staticTexts[chinese ? "退出成功前，重新打开 App 仍可能恢复之前的账号" :
                    "If you reopen the app before sign-out finishes, your previous account may be restored."].exists)
                XCTAssertTrue(app.buttons["lio.support.sos"].isHittable)
                XCTAssertFalse(app.alerts.firstMatch.exists)
                XCTAssertFalse(app.staticTexts["lio.signin.heading"].exists)
                XCTAssertFalse(app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch.exists)
                XCTAssertFalse(me.exists)
                retry.tap()
            }
        }
        XCTAssertTrue(app.staticTexts["lio.signin.heading"].waitForExistence(timeout: 20))
        try expectLabel(app, "fixture.signin.state", "not-signed-in")
        app.buttons["fixture.signin.inspect"].tap()
        // No residue: the Keychain session slot holds only the non-secret block marker, no subject can be read back.
        try expectLabel(app, "fixture.signin.material", "blocked")
        try expectLabel(app, "fixture.signin.subject", "none")
        // A cold start restores nothing: still the sign-in screen, still nothing saved.
        app.terminate()
        app.launch()
        XCTAssertTrue(app.staticTexts["lio.signin.heading"].waitForExistence(timeout: 20))
        XCTAssertFalse(app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch.exists)
        app.buttons["fixture.signin.inspect"].tap()
        try expectLabel(app, "fixture.signin.material", "blocked")
        try expectLabel(app, "fixture.signin.state", "not-signed-in")
        keep(app, "signed-out-\(subject)")
        app.terminate()
    }

    // MARK: Design A

    private func typeEmail(_ app: XCUIApplication, _ address: String) {
        let email = app.textFields["lio.signin.a.email"]
        email.tap()
        email.typeText(address)
    }

    private func signInWithPassword(_ app: XCUIApplication, _ address: String, _ password: String) throws {
        typeEmail(app, address)
        let field = app.secureTextFields["lio.signin.a.password"]
        field.tap()
        // A tap from the email field to the password field keeps the keyboard there (on iOS 26 a deferred focus call
        // pulled it back to the email field).
        let stays = XCTNSPredicateExpectation(predicate: NSPredicate(format: "hasKeyboardFocus == true"), object: field)
        XCTAssertEqual(XCTWaiter.wait(for: [stays], timeout: 3), .completed, "password field keeps the keyboard")
        RunLoop.current.run(until: Date().addingTimeInterval(0.5))
        XCTAssertTrue(field.value(forKey: "hasKeyboardFocus") as? Bool == true, "password field still has the keyboard")
        XCTAssertFalse(app.textFields["lio.signin.a.email"].value(forKey: "hasKeyboardFocus") as? Bool == true,
                       "email field gave up the keyboard")
        field.typeText(password)
        app.buttons["lio.signin.a.submit"].tap()
        agreeToDemoNotice(app)
    }

    /// The register or reset page: the new password is typed shown (the simulator's Strong Password suggestion would
    /// take over a hidden new-password field), then the real code from the capturing mailer.
    private func setPassword(_ app: XCUIApplication, flow: String, password: String, address: String) async throws {
        app.buttons["lio.signin.a.new-password.reveal"].tap()
        let field = app.textFields["lio.signin.a.new-password"]
        XCTAssertTrue(field.waitForExistence(timeout: 5))
        field.tap()
        field.typeText(password)
        let send = app.buttons["lio.signin.a.\(flow).send"]
        XCTAssertTrue(send.isEnabled, "all three rules met")
        keep(app, "\(flow)-ready")
        send.tap()
        XCTAssertTrue(app.staticTexts["lio.signin.a.code.heading"].waitForExistence(timeout: 20))
        let digits = try await emailCode(address)
        let code = app.textFields["lio.formal.code"]
        code.tap()
        code.typeText(digits)
        keep(app, "\(flow)-code")
        app.buttons["lio.formal.code.submit"].tap()
    }

    // MARK: Helpers

    /// Every channel first shows the internal demo notice (LioInvitationView.consentPage); the method runs on agree.
    private func agreeToDemoNotice(_ app: XCUIApplication) {
        let agree = app.buttons["demo.invite.signin"]
        XCTAssertTrue(agree.waitForExistence(timeout: 10))
        XCTAssertTrue(agree.isHittable)
        agree.tap()
    }

    private func emailCode(_ address: String) async throws -> String {
        var components = URLComponents(string: endpoint + "/__fixture/email-code")!
        components.queryItems = [URLQueryItem(name: "email", value: address)]
        let (data, response) = try await URLSession(configuration: .ephemeral).data(from: components.url!)
        XCTAssertEqual((response as? HTTPURLResponse)?.statusCode, 200)
        let object = try JSONSerialization.jsonObject(with: data) as? [String: Any]
        let code = try XCTUnwrap(object?["code"] as? String)
        XCTAssertNotNil(code.range(of: "^[0-9]{6}$", options: .regularExpression))
        return code
    }

    private func expectLabel(_ app: XCUIApplication, _ id: String, _ value: String, timeout: TimeInterval = 15) throws {
        let element = app.staticTexts[id]
        let match = XCTNSPredicateExpectation(predicate: NSPredicate(format: "label == %@", value), object: element)
        XCTAssertEqual(XCTWaiter().wait(for: [match], timeout: timeout), .completed,
                       "\(id) is \(element.exists ? element.label : "<missing>"), expected \(value)")
    }

    private func keep(_ app: XCUIApplication, _ name: String) {
        let shot = XCTAttachment(screenshot: app.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }
}
