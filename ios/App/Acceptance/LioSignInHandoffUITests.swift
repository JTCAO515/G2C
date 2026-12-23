import XCTest

/// "Lio comes home" (coord/design-signin-A/SPEC.md §10, #2552), run by `check_lio_signin.py --handoff`: a sign-in on the
/// page hands over to Chat (`lio.signin.handoff`: success → leaving → revealing → done, or success → done for the
/// cross-fade), taps do nothing until it ends, a failed sign-in plays nothing, and a signed-in cold start plays
/// nothing. Tests run in name order on one simulator; C signs in and D relaunches signed in.
@MainActor final class LioSignInHandoffUITests: XCTestCase {
    /// The simulator has Reduce Motion on (set by check_lio_signin.py before the run).
    private let reduceMotion = "__SIGNIN_REDUCE_MOTION__" == "1"
    private let invitation = "D1-aaaaaaaaaaaa.bbbbbbbbbbbbbbbbbbbbbb"

    private func launch(_ extra: [String] = []) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchEnvironment = ["B691_LOCAL_ENDPOINT": "__SIGNIN_ENDPOINT__"]
        app.launchArguments = ["-cj.ui.language.v1", "__SIGNIN_LANGUAGE__", "-lio.ui.appearance.v1", "__SIGNIN_APPEARANCE__",
                               "--lio-signin-a-probe"] + extra
        app.launch()
        return app
    }

    private func probe(_ app: XCUIApplication) -> XCUIElement { app.otherElements["lio.signin.handoff"] }

    private func keep(_ app: XCUIApplication, _ name: String) {
        let shot = XCTAttachment(screenshot: app.screenshot())
        shot.name = "\(name)-__SIGNIN_LANGUAGE__-__SIGNIN_APPEARANCE__"
        shot.lifetime = .keepAlways
        add(shot)
    }

    /// The probe holds every state so far (`success>leaving`); waits until the latest one is `last`.
    private func reach(_ app: XCUIApplication, _ last: String, within seconds: Double = 20) -> [String] {
        let element = probe(app)
        XCTAssertTrue(element.waitForExistence(timeout: seconds))
        let latest = NSPredicate(format: "value == %@ OR value ENDSWITH %@", last, ">" + last)
        wait(for: [expectation(for: latest, evaluatedWith: element)], timeout: seconds)
        return (element.value as? String ?? "").split(separator: ">").map(String.init)
    }

    /// Opens the invitation page and signs in with `code` (no consent page, JT 12-15).
    private func signIn(_ app: XCUIApplication, code value: String) {
        let invite = app.buttons["lio.signin.invite"]
        XCTAssertTrue(invite.waitForExistence(timeout: 10))
        wait(for: [expectation(for: NSPredicate(format: "isHittable == true"), evaluatedWith: invite)], timeout: 10)
        invite.tap()
        let code = app.secureTextFields["demo.invite.code"]
        XCTAssertTrue(code.waitForExistence(timeout: 10))
        code.tap(); code.typeText(value)
        app.buttons["demo.invite.continue"].tap()
    }

    /// A wrong invitation: the server says no, the page stays and nothing hands over.
    func testA_FailedSignInPlaysNothing() throws {
        continueAfterFailure = false
        let app = launch()
        signIn(app, code: "D1-cccccccccccc.dddddddddddddddddddddd")
        XCTAssertTrue(app.staticTexts["demo.invite.status"].waitForExistence(timeout: 20)
                      || app.staticTexts["lio.signin.status"].waitForExistence(timeout: 5))
        Thread.sleep(forTimeInterval: 2)
        XCTAssertFalse(probe(app).exists, "a failed sign-in started the hand-off")
        XCTAssertTrue(app.secureTextFields["demo.invite.code"].exists || app.buttons["lio.signin.invite"].exists)
        app.terminate()
    }

    /// Polls the probe closely (expectations poll about once a second) until its value passes `test`.
    private func moment(_ app: XCUIApplication, within seconds: Double = 30, _ test: (String) -> Bool) -> Date {
        let element = probe(app)
        let deadline = Date.now.addingTimeInterval(seconds)
        while Date.now < deadline {
            if element.exists, test(element.value as? String ?? "") { return .now }
            Thread.sleep(forTimeInterval: 0.02)
        }
        XCTFail("hand-off probe never reached the expected state")
        return .now
    }

    private func keep(_ app: XCUIApplication, _ name: String, at time: Date) {
        let wait = time.timeIntervalSinceNow
        if wait > 0 { Thread.sleep(forTimeInterval: wait) }
        keep(app, name)
    }

    /// A sign-in with the invitation (a pushed page, so the page goes back first): every state in order, taps in
    /// between do nothing, then Chat is usable. Played 40 times slower for the SPEC §10 screenshots (S + 0.2, T0, + 0.3,
    /// + 0.5, + 0.6, + 0.7, + 0.9, + 1.0, + 1.3, and either side of the avatar hand-over).
    func testC_SignInHandsOverToChat() throws {
        continueAfterFailure = false
        let slow = 40.0
        let app = launch(["-lio.signin.handoff.slow", String(slow)])
        signIn(app, code: invitation)
        if reduceMotion {
            // The 0.3 s cross-fade, slowed down like the rest: the start, halfway, and just after the end.
            let s = moment(app) { $0.hasPrefix("success") }
            keep(app, "handoff-fade-start", at: s)
            keep(app, "handoff-fade-mid", at: s.addingTimeInterval(0.15 * slow))
            keep(app, "handoff-fade-end", at: s.addingTimeInterval(0.35 * slow))
            XCTAssertEqual(reach(app, "done", within: 60), ["success", "done"])
        } else {
            let s = moment(app) { $0.hasPrefix("success") }
            keep(app, "handoff-S+0.2", at: s.addingTimeInterval(0.2 * slow))
            // A tap over the future Settings button during the hand-off must not open Settings.
            app.coordinate(withNormalizedOffset: CGVector(dx: 0.1, dy: 0.08)).tap()
            // T0: the page is back on the welcome page and starts to leave. The hand-over runs T0 + 0.85 to + 1.00.
            let t0 = moment(app) { $0.hasSuffix("leaving") }
            for (name, offset) in [("T0", 0.0), ("T0+0.3", 0.3), ("T0+0.5", 0.5), ("T0+0.6", 0.6), ("T0+0.7", 0.7),
                                   ("handover-before", 0.85), ("T0+0.9", 0.9), ("T0+1.0", 1.0),
                                   ("handover-after", 1.05), ("T0+1.3", 1.3)] {
                keep(app, "handoff-" + name, at: t0.addingTimeInterval(offset * slow))
            }
            XCTAssertEqual(reach(app, "done", within: 120), ["success", "leaving", "revealing", "done"])
        }
        XCTAssertFalse(app.navigationBars["Settings"].exists, "a tap during the hand-off opened Settings")
        XCTAssertFalse(app.navigationBars["设置"].exists, "a tap during the hand-off opened Settings")
        let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
        XCTAssertTrue(composer.waitForExistence(timeout: 5))
        XCTAssertTrue(composer.isHittable, "Chat's input bar is not usable after the hand-off")
        XCTAssertFalse(app.buttons["lio.signin.invite"].exists, "the sign-in page is still there")
        Thread.sleep(forTimeInterval: 0.5)
        keep(app, "handoff-end-chat")
        app.terminate()
    }

    /// Signed in: a cold start goes straight to Chat with no hand-off.
    func testD_SignedInColdStartPlaysNothing() throws {
        continueAfterFailure = false
        let app = launch()
        XCTAssertTrue(app.descendants(matching: .any).matching(identifier: "lio.name").firstMatch.waitForExistence(timeout: 20))
        Thread.sleep(forTimeInterval: 1)
        XCTAssertFalse(probe(app).exists, "a signed-in cold start played the hand-off")
        XCTAssertFalse(app.buttons["lio.signin.invite"].exists)
        app.terminate()
    }
}
