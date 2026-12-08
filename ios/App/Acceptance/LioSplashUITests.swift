import XCTest

/// Splash E + T1 (coord/design-signin-A/SPEC.md §9), run by `check_lio_signin.py --splash` in place of
/// LioSignInUITests: cold start while signed out shows bridge → playing → transition → done, taps do nothing until done,
/// Reduce Motion goes straight to the sign-in page, and a signed-in cold start shows no splash. Tests run in name
/// order on one simulator; the last one signs in.
@MainActor final class LioSplashUITests: XCTestCase {
    /// The simulator has Reduce Motion on (set by check_lio_signin.py before the run).
    private let reduceMotion = "__SIGNIN_REDUCE_MOTION__" == "1"

    private func launch(_ extra: [String] = []) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchEnvironment = ["B691_LOCAL_ENDPOINT": "__SIGNIN_ENDPOINT__"]
        app.launchArguments = ["-cj.ui.language.v1", "__SIGNIN_LANGUAGE__", "-lio.ui.appearance.v1", "__SIGNIN_APPEARANCE__",
                               "--lio-splash-probe", "--lio-signin-a-probe"] + extra
        app.launch()
        return app
    }

    private func state(_ app: XCUIApplication) -> XCUIElement { app.otherElements["lio.splash.state"] }

    private func keep(_ app: XCUIApplication, _ name: String) {
        let shot = XCTAttachment(screenshot: app.screenshot())
        shot.name = "\(name)-__SIGNIN_LANGUAGE__-__SIGNIN_APPEARANCE__"
        shot.lifetime = .keepAlways
        add(shot)
    }

    /// The probe holds every state so far (`bridge>playing`); waits until the latest one is `last`.
    private func reach(_ app: XCUIApplication, _ last: String, within seconds: Double = 10) -> [String] {
        let probe = state(app)
        XCTAssertTrue(probe.waitForExistence(timeout: 10))
        let latest = NSPredicate(format: "value == %@ OR value ENDSWITH %@", last, ">" + last)
        wait(for: [expectation(for: latest, evaluatedWith: probe)], timeout: seconds)
        return (probe.value as? String ?? "").split(separator: ">").map(String.init)
    }

    /// The splash's first frame is the system launch picture; then E a second into the video.
    func testA_FirstFrame() throws {
        try XCTSkipIf(reduceMotion, "no splash under Reduce Motion")
        var app = launch(["-lio.splash.freeze", "bridge"])
        XCTAssertEqual(reach(app, "bridge"), ["bridge"])
        // SPEC §9: global floating controls are not on the launch picture.
        XCTAssertFalse(app.buttons["lio.support.sos"].exists, "SOS shows on the splash")
        Thread.sleep(forTimeInterval: 1)
        keep(app, "splash-first-frame")
        app.terminate()
        app = launch(["-lio.splash.freeze", "intro"])
        XCTAssertEqual(reach(app, "playing"), ["bridge", "playing"])
        Thread.sleep(forTimeInterval: 2.5)
        keep(app, "splash-intro")
        app.terminate()
    }

    func testB_Midpoint() throws {
        try XCTSkipIf(reduceMotion, "no splash under Reduce Motion")
        let app = launch(["-lio.splash.freeze", "0.5"])
        XCTAssertEqual(reach(app, "transition"), ["bridge", "playing", "transition"])
        Thread.sleep(forTimeInterval: 0.5)
        keep(app, "splash-transition-p50")
        app.terminate()
    }

    func testC_ColdStartSignedOut() throws {
        continueAfterFailure = false
        let app = launch()
        let invite = app.buttons["lio.signin.invite"]
        if reduceMotion {
            // SPEC §9: no intro; the sign-in page fades in over 0.3 s.
            XCTAssertEqual(reach(app, "done", within: 3), ["done"])
            XCTAssertTrue(invite.waitForExistence(timeout: 5))
            Thread.sleep(forTimeInterval: 0.5)
            keep(app, "reduce-motion-signin")
        } else {
            // Every value the probe takes, in order; taps in between must do nothing (the invitation entry sits at
            // the bottom of the page, the avatar in the middle).
            _ = reach(app, "playing")
            app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.93)).tap()
            app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.3)).tap()
            XCTAssertEqual(reach(app, "done"), ["bridge", "playing", "transition", "done"])
            XCTAssertTrue(app.buttons["lio.support.sos"].waitForExistence(timeout: 2), "SOS back after the splash")
            XCTAssertFalse(app.secureTextFields["demo.invite.code"].exists, "a tap during the splash went through")
            Thread.sleep(forTimeInterval: 0.6)
            keep(app, "splash-end-signin")
        }
        XCTAssertTrue(invite.isHittable)
        app.terminate()
    }

    /// After signing in, a cold start goes straight to Lio: no splash and no sign-in page; signing out then shows the
    /// sign-in page without the splash.
    func testD_SignedInColdStartHasNoSplash() throws {
        continueAfterFailure = false
        var app = launch()
        let invite = app.buttons["lio.signin.invite"]
        XCTAssertTrue(invite.waitForExistence(timeout: 10))
        let ready = NSPredicate(format: "isHittable == true")
        wait(for: [expectation(for: ready, evaluatedWith: invite)], timeout: 10)
        invite.tap()
        let code = app.secureTextFields["demo.invite.code"]
        XCTAssertTrue(code.waitForExistence(timeout: 10))
        code.tap(); code.typeText("D1-aaaaaaaaaaaa.bbbbbbbbbbbbbbbbbbbbbb")
        app.buttons["demo.invite.continue"].tap()
        let agree = app.buttons["demo.invite.signin"]
        XCTAssertTrue(agree.waitForExistence(timeout: 10)); agree.tap()
        let answer = app.staticTexts.matching(identifier: "lio.answer")
            .matching(NSPredicate(format: "label == %@", "Existing Lio answer")).firstMatch
        XCTAssertTrue(answer.waitForExistence(timeout: 20))
        app.terminate()
        app = launch()
        XCTAssertTrue(answer.waitForExistence(timeout: 20))
        XCTAssertFalse(state(app).exists, "a signed-in cold start must not show the splash")
        XCTAssertFalse(app.buttons["lio.signin.invite"].exists)
        // #2566 review P1: signing out later in this process lands on the sign-in page without the splash.
        // The account rows (settings, Delete account, Sign out) live on the Me tab.
        let me = app.tabBars.buttons.matching(NSPredicate(format: "label IN %@", ["Me", "我的"])).firstMatch
        XCTAssertTrue(me.waitForExistence(timeout: 12), app.debugDescription)
        me.tap()
        let out = app.buttons.matching(NSPredicate(format: "label IN %@", ["Sign out", "退出登录"])).firstMatch
        for _ in 0..<10 where !(out.exists && out.isHittable) { app.swipeUp() }
        XCTAssertTrue(out.exists && out.isHittable, "no Sign out row: \(app.debugDescription)")
        out.tap()
        let again = app.buttons["lio.signin.invite"]
        XCTAssertTrue(again.waitForExistence(timeout: 20))
        XCTAssertEqual(state(app).value as? String, "done", "signing out after a signed-in cold start played the splash")
        XCTAssertTrue(again.isHittable)
        app.terminate()
    }
}
