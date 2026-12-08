import XCTest

/// #1883 L1: Apple, Google and email each sign in once and sign out again, on the generated fixture App
/// (check_formal_signin.py) against the real worker core, private PG and local test providers.
/// The Apple system sheet is replaced in the generated copy; real providers are not exercised.
@MainActor final class FormalSignInUITests: XCTestCase {
    private let endpoint = "__SIGNIN_ENDPOINT__"

    override func setUp() async throws {
        continueAfterFailure = false
    }

    func testAppleSignInThenSignOut() throws {
        let app = try launchSignedOut()
        app.buttons["lio.signin.apple"].tap()
        agreeToDemoNotice(app)
        let subject = try assertSignedIn(app, method: "apple")
        try signOut(app, subject: subject)
    }

    func testEmailSignInThenSignOut() async throws {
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
        try signOut(app, subject: subject)
    }

    // MARK: Steps

    private func launchSignedOut() throws -> XCUIApplication {
        let app = XCUIApplication()
        app.launchEnvironment = ["B691_LOCAL_ENDPOINT": endpoint]
        app.launchArguments = ["-cj.ui.language.v1", "en", "-lio.ui.appearance.v1", "light"]
        app.launch()
        XCTAssertTrue(app.staticTexts["lio.signin.heading"].waitForExistence(timeout: 20))
        // The server lists apple, google, email; Google shows only because the copy carries a client ID.
        for id in ["lio.signin.apple", "lio.signin.google", "lio.signin.email"] {
            XCTAssertTrue(app.buttons[id].waitForExistence(timeout: 15), id)
            XCTAssertTrue(app.buttons[id].isHittable, id)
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

    private func signOut(_ app: XCUIApplication, subject: String) throws {
        // The account menu (LioHome's `menu` content: settings, Delete account, Sign out) lives on the Me tab.
        let me = app.buttons["person.crop.circle"]
        XCTAssertTrue(me.waitForExistence(timeout: 10))
        me.tap()
        let out = app.buttons["Sign out"]
        // The Me page builds its rows lazily on iOS 27: scroll until the row exists and can be tapped.
        for _ in 0..<10 where !(out.exists && out.isHittable) { app.swipeUp() }
        XCTAssertTrue(out.exists && out.isHittable)
        keep(app, "me-sign-out")
        out.tap()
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
