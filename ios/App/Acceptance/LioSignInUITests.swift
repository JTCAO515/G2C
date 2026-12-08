import XCTest

@MainActor final class LioSignInUITests: XCTestCase {
    /// #1891: "1" when the generated build turns on `G2CNewSignInScreenEnabled`.
    private let newScreen = "__SIGNIN_NEW_SCREEN__" == "1"
    /// Sign-in design A (`G2CSignInAEnabled`), on top of the new screen.
    private let designA = "__SIGNIN_A__" == "1"
    /// Design A with the DEBUG password mock (`--lio-signin-a-mock`): formal sign-in on, nothing sent.
    private let mock = "__SIGNIN_A_MOCK__" == "1"
    /// The simulator has Reduce Motion on (set by check_lio_signin.py before the run).
    /// `--formal-server-off`: the release flags (formal sign-in and design A on) against a server whose formal sign-in
    /// is off (options answer 404): no way in but the invitation, which works as in build 60.
    private let formalOff = "__SIGNIN_FORMAL_OFF__" == "1"
    private let reduceMotion = "__SIGNIN_REDUCE_MOTION__" == "1"

    private var launchArguments: [String] {
        var arguments = ["-cj.ui.language.v1", "__SIGNIN_LANGUAGE__", "-lio.ui.appearance.v1", "__SIGNIN_APPEARANCE__"]
        if designA { arguments.append("--lio-signin-a-probe") }
        if mock { arguments.append("--lio-signin-a-mock") }
        return arguments
    }

    /// Runs first (before anything is signed in): the new screens at the largest accessibility text size.
    func testA_NewSignInAtLargestTextSize() throws {
        try XCTSkipUnless(newScreen && !mock, "only for the new sign-in screen")
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchEnvironment = ["B691_LOCAL_ENDPOINT": "__SIGNIN_ENDPOINT__"]
        app.launchArguments = launchArguments + ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"]
        app.launch()
        XCTAssertTrue(app.staticTexts["lio.signin.heading"].waitForExistence(timeout: 10))
        if designA && !formalOff {
            for id in ["lio.signin.a.email", "lio.signin.a.password"] { assertInsideWidth(app, element(app, id), id) }
        }
        try audit(app, "welcome-ax5")
        keep(app, "welcome-ax5-__SIGNIN_LANGUAGE__-__SIGNIN_APPEARANCE__")
        let invite = app.buttons["lio.signin.invite"]
        for _ in 0..<6 where !invite.isHittable { app.swipeUp() }
        XCTAssertTrue(invite.isHittable)
        if designA && !formalOff {
            // Largest text: everything still reachable by scrolling, nothing wider than the screen.
            for id in ["lio.signin.a.submit", "lio.signin.apple", "lio.signin.google", "lio.signin.invite"] {
                assertInsideWidth(app, app.buttons[id], id)
            }
        }
        try audit(app, "welcome-ax5-end")
        keep(app, "welcome-ax5-end-__SIGNIN_LANGUAGE__-__SIGNIN_APPEARANCE__")
        invite.tap()
        XCTAssertTrue(app.secureTextFields["demo.invite.code"].waitForExistence(timeout: 10))
        try audit(app, "invite-ax5")
        keep(app, "invite-ax5-__SIGNIN_LANGUAGE__-__SIGNIN_APPEARANCE__")
        let restore = app.buttons["demo.invite.restore"]
        for _ in 0..<6 where !restore.isHittable { app.swipeUp() }
        XCTAssertTrue(restore.isHittable)
        try audit(app, "invite-ax5-end")
        app.terminate()
    }

    /// The new first screen: three placeholder channels that only explain they are coming soon, and two ways to the
    /// internal test page (from the notice and from the small entry). Ends on the internal test page.
    private func enterThroughNewScreen(_ app: XCUIApplication) throws {
        if formalOff { try enterWithFormalServerOff(app); return }
        if designA { try enterThroughDesignA(app); return }
        XCTAssertTrue(app.staticTexts["lio.signin.heading"].waitForExistence(timeout: 10))
        for id in ["lio.signin.apple", "lio.signin.google", "lio.signin.email", "lio.signin.invite"] {
            XCTAssertTrue(app.buttons[id].isHittable, id)
            XCTAssertGreaterThanOrEqual(app.buttons[id].frame.height, 44, id)
        }
        XCTAssertFalse(app.secureTextFields["demo.invite.code"].exists)
        try audit(app, "welcome")
        keep(app, "welcome-__SIGNIN_LANGUAGE__-__SIGNIN_APPEARANCE__")
        for (index, id) in ["lio.signin.apple", "lio.signin.google", "lio.signin.email"].enumerated() {
            app.buttons[id].tap()
            let alert = app.alerts.firstMatch
            XCTAssertTrue(alert.waitForExistence(timeout: 5), id)
            XCTAssertTrue(alert.staticTexts.containing(NSPredicate(format: "label CONTAINS %@", "__SIGNIN_SOON_TEXT__")).firstMatch.exists, id)
            if index == 0 { keep(app, "coming-soon-__SIGNIN_LANGUAGE__-__SIGNIN_APPEARANCE__") }
            if index < 2 {
                alert.buttons["__SIGNIN_OK__"].tap()
                XCTAssertTrue(alert.waitForNonExistence(timeout: 5), id)
                XCTAssertTrue(app.staticTexts["lio.signin.heading"].exists, id)
            } else {
                alert.buttons["lio.signin.soon.invite"].firstMatch.tap()  // iOS 27 lists the alert button twice
            }
        }
        XCTAssertTrue(app.secureTextFields["demo.invite.code"].waitForExistence(timeout: 10))
        app.navigationBars.buttons.element(boundBy: 0).tap()
        XCTAssertTrue(app.buttons["lio.signin.invite"].waitForExistence(timeout: 10))
        app.buttons["lio.signin.invite"].tap()
        XCTAssertTrue(app.staticTexts["lio.invite.heading"].waitForExistence(timeout: 10))
    }

    /// Formal sign-in on in the build, off on the server (404): the options answer lists nothing, so design A shows no
    /// way in but the invitation entry, and that entry leads to the same internal test page as in build 60.
    private func enterWithFormalServerOff(_ app: XCUIApplication) throws {
        let heading = app.staticTexts["lio.signin.heading"]
        XCTAssertTrue(heading.waitForExistence(timeout: 10))
        let invite = app.buttons["lio.signin.invite"]
        XCTAssertTrue(invite.waitForExistence(timeout: 10))
        // 404 is final (no retry); give the one options request time to finish before checking what is absent.
        Thread.sleep(forTimeInterval: 3)
        for id in ["lio.signin.apple", "lio.signin.google", "lio.signin.email", "lio.signin.a.submit",
                   "lio.signin.a.forgot", "lio.signin.a.register"] {
            XCTAssertFalse(app.buttons[id].exists, id)
        }
        XCTAssertFalse(app.textFields["lio.signin.a.email"].exists)
        XCTAssertFalse(app.secureTextFields["lio.signin.a.password"].exists)
        XCTAssertFalse(app.staticTexts["lio.signin.status"].exists, "no failure shown for a server that is off")
        for _ in 0..<4 where !invite.isHittable { app.swipeUp() }
        XCTAssertTrue(invite.isHittable)
        XCTAssertGreaterThanOrEqual(invite.frame.height, 43.5)
        try audit(app, "welcome-formal-off")
        keep(app, "welcome-formal-off-__SIGNIN_LANGUAGE__-__SIGNIN_APPEARANCE__")
        invite.tap()
        XCTAssertTrue(app.staticTexts["lio.invite.heading"].waitForExistence(timeout: 10))
    }

    /// Design A with formal sign-in off (SPEC §6–§7): language switch, Lio's privacy state on the password field,
    /// a still page under Reduce Motion, every way in says "coming soon", and the invitation entry still works.
    private func enterThroughDesignA(_ app: XCUIApplication) throws {
        let heading = app.staticTexts["lio.signin.heading"]
        XCTAssertTrue(heading.waitForExistence(timeout: 10))
        let email = app.textFields["lio.signin.a.email"]
        let password = app.secureTextFields["lio.signin.a.password"]
        XCTAssertTrue(email.exists && password.exists)
        let ways = ["lio.signin.apple", "lio.signin.google", "lio.signin.a.submit", "lio.signin.a.forgot", "lio.signin.a.register"]
        for id in ways + ["lio.signin.invite", "lio.language"] {
            // The language menu: iOS 17 may report a Menu as not hittable; the switch below taps it for real.
            XCTAssertTrue(id == "lio.language" ? app.buttons[id].exists : app.buttons[id].isHittable, id)
            // 44 pt, give or take rounding (43.99999 on some devices).
            XCTAssertGreaterThanOrEqual(app.buttons[id].frame.height, 43.5, id)
            assertInsideWidth(app, app.buttons[id], id)
        }
        XCTAssertFalse(app.buttons["lio.signin.email"].exists, "design A has no separate email button")
        // Reduce Motion stops the wall, the float and the bounce (SPEC §1, §4).
        XCTAssertTrue(wait(heading, value: "privacy=0 paused=\(reduceMotion ? 1 : 0)"), "\(heading.value ?? "")")
        try audit(app, "welcome")
        keep(app, "welcome-__SIGNIN_LANGUAGE__-__SIGNIN_APPEARANCE__\(reduceMotion ? "-reduce-motion" : "")")

        // Privacy: Lio closes his eyes while the password field has focus.
        password.tap()
        XCTAssertTrue(wait(heading, value: "privacy=1 paused=\(reduceMotion ? 1 : 0)"), "\(heading.value ?? "")")
        keep(app, "privacy-__SIGNIN_LANGUAGE__-__SIGNIN_APPEARANCE__")
        email.tap()
        XCTAssertTrue(wait(heading, value: "privacy=0 paused=\(reduceMotion ? 1 : 0)"), "\(heading.value ?? "")")

        // Language switch, there and back.
        let chinese = "__SIGNIN_LANGUAGE__" == "zh-Hans"
        app.buttons["lio.language"].tap()
        let other = app.buttons[chinese ? "English" : "简体中文"]
        XCTAssertTrue(other.waitForExistence(timeout: 5))
        other.tap()
        XCTAssertTrue(wait(heading, label: chinese ? "Your local helper in China" : "你在中国的本地助手"), heading.label)
        keep(app, "language-switched-from-__SIGNIN_LANGUAGE__")
        app.buttons["lio.language"].tap()
        let back = app.buttons[chinese ? "简体中文" : "English"]
        XCTAssertTrue(back.waitForExistence(timeout: 5))
        back.tap()
        XCTAssertTrue(wait(heading, label: chinese ? "你在中国的本地助手" : "Your local helper in China"), heading.label)

        // Formal sign-in off: every way in only says "coming soon" and sends nothing.
        for (index, id) in ways.enumerated() {
            let button = app.buttons[id]
            for _ in 0..<4 where !button.isHittable { app.swipeUp() }
            button.tap()
            let alert = app.alerts.firstMatch
            XCTAssertTrue(alert.waitForExistence(timeout: 5), id)
            XCTAssertTrue(alert.staticTexts.containing(NSPredicate(format: "label CONTAINS %@", "__SIGNIN_SOON_TEXT__")).firstMatch.exists, id)
            if index == 0 { keep(app, "coming-soon-__SIGNIN_LANGUAGE__-__SIGNIN_APPEARANCE__") }
            if index == 2 { keep(app, "coming-soon-password-__SIGNIN_LANGUAGE__-__SIGNIN_APPEARANCE__") }
            if index < ways.count - 1 {
                alert.buttons["__SIGNIN_OK__"].tap()
                XCTAssertTrue(alert.waitForNonExistence(timeout: 5), id)
                XCTAssertTrue(heading.exists, id)
            } else {
                alert.buttons["lio.signin.soon.invite"].firstMatch.tap()  // iOS 27 lists the alert button twice
            }
        }
        XCTAssertTrue(app.secureTextFields["demo.invite.code"].waitForExistence(timeout: 10))
        app.navigationBars.buttons.element(boundBy: 0).tap()
        XCTAssertTrue(app.buttons["lio.signin.invite"].waitForExistence(timeout: 10))
        app.buttons["lio.signin.invite"].tap()
        XCTAssertTrue(app.staticTexts["lio.invite.heading"].waitForExistence(timeout: 10))
    }

    /// Design A's password pages on the DEBUG mock (SPEC §8): one answer for a wrong password, register with the three
    /// rules, the code page (wrong code, a password the server refuses, success), and reset carrying the email.
    func testB_PasswordPagesWithMock() throws {
        try XCTSkipUnless(mock, "only with the design A password mock")
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchEnvironment = ["B691_LOCAL_ENDPOINT": "__SIGNIN_ENDPOINT__"]
        app.launchArguments = launchArguments
        app.launch()
        let heading = app.staticTexts["lio.signin.heading"]
        XCTAssertTrue(heading.waitForExistence(timeout: 10))
        let email = app.textFields["lio.signin.a.email"]
        let password = app.secureTextFields["lio.signin.a.password"]
        XCTAssertTrue(email.waitForExistence(timeout: 10), "the mock lists password")

        // A wrong password: one answer, whatever the reason.
        email.tap(); email.typeText("lin@example.com")
        password.tap(); password.typeText("not-my-password")
        app.buttons["lio.signin.a.submit"].tap()
        agree(app)
        let status = app.staticTexts["lio.signin.status"]
        XCTAssertTrue(status.waitForExistence(timeout: 10))
        XCTAssertTrue(status.label.contains("__SIGNIN_PASSWORD_DENIED__"), status.label)
        keep(app, "password-denied-__SIGNIN_LANGUAGE__")

        // Register: the email comes along; "Send code" waits for all three rules.
        app.buttons["lio.signin.a.register"].tap()
        agree(app)
        let register = app.staticTexts["lio.signin.a.register.heading"]
        XCTAssertTrue(register.waitForExistence(timeout: 10))
        XCTAssertEqual(app.textFields["lio.signin.a.register.email"].value as? String, "lin@example.com")
        let send = app.buttons["lio.signin.a.register.send"]
        XCTAssertFalse(send.isEnabled)
        try audit(app, "register")
        keep(app, "register-__SIGNIN_LANGUAGE__")
        let newPassword = app.secureTextFields["lio.signin.a.new-password"]
        newPassword.tap()
        // Right after the audit the page may still be settling from its text-size changes; tap once more if the
        // first tap fell between layouts.
        if !wait(register, value: "privacy=1 paused=0") { newPassword.tap() }
        XCTAssertTrue(wait(register, value: "privacy=1 paused=0"), "\(register.value ?? "")")
        keep(app, "register-privacy-__SIGNIN_LANGUAGE__")
        // Showing the password opens Lio's eyes. (Typing happens in the shown field: the simulator's Strong Password
        // suggestion takes over a hidden new-password field.)
        app.buttons["lio.signin.a.new-password.reveal"].tap()
        XCTAssertTrue(wait(register, value: "privacy=0 paused=0"), "\(register.value ?? "")")
        let shown = app.textFields["lio.signin.a.new-password"]
        XCTAssertTrue(shown.waitForExistence(timeout: 5))
        replace(shown, with: "password123", app: app)
        XCTAssertTrue(app.staticTexts["lio.signin.a.rule.reason"].waitForExistence(timeout: 5))
        XCTAssertFalse(send.isEnabled)
        keep(app, "register-common-__SIGNIN_LANGUAGE__")
        replace(shown, with: "lantern-river-42", app: app)
        XCTAssertFalse(app.staticTexts["lio.signin.a.rule.reason"].exists)
        XCTAssertTrue(send.isEnabled)
        keep(app, "register-ready-__SIGNIN_LANGUAGE__")
        send.tap()

        // The code page: six boxes over one .oneTimeCode field.
        let codeHeading = app.staticTexts["lio.signin.a.code.heading"]
        XCTAssertTrue(codeHeading.waitForExistence(timeout: 10))
        let submit = app.buttons["lio.formal.code.submit"]
        XCTAssertFalse(submit.isEnabled)
        XCTAssertFalse(app.buttons["lio.signin.a.resend"].isEnabled)
        try audit(app, "code")
        keep(app, "code-__SIGNIN_LANGUAGE__")
        let code = app.textFields["lio.formal.code"]
        code.tap(); code.typeText("000000")
        XCTAssertTrue(submit.isEnabled)
        submit.tap()
        let wrong = app.staticTexts["lio.formal.status"]
        XCTAssertTrue(wrong.waitForExistence(timeout: 10))
        XCTAssertTrue(wrong.label.contains("__SIGNIN_WRONG_CODE__"), wrong.label)
        XCTAssertTrue(app.buttons["lio.signin.a.resend"].isEnabled, "a wrong code makes Resend tappable at once")
        keep(app, "code-wrong-__SIGNIN_LANGUAGE__")

        // The server calls the password common: back to the register page with the rule in red.
        replace(code, with: "111111", app: app)
        submit.tap()
        XCTAssertTrue(register.waitForExistence(timeout: 10))
        XCTAssertTrue(app.staticTexts["lio.signin.a.rule.reason"].waitForExistence(timeout: 5))
        XCTAssertFalse(send.isEnabled)
        keep(app, "register-server-common-__SIGNIN_LANGUAGE__")
        replace(app.textFields["lio.signin.a.new-password"], with: "lantern-river-43", app: app)
        XCTAssertTrue(send.isEnabled)
        send.tap()
        XCTAssertTrue(codeHeading.waitForExistence(timeout: 10))
        code.tap(); code.typeText("123456")
        submit.tap()
        XCTAssertTrue(wait(submit, label: "__SIGNIN_SIGNING_IN__"), submit.label)
        keep(app, "code-success-__SIGNIN_LANGUAGE__")

        // Reset from the welcome page keeps the typed email.
        app.buttons["lio.signin.back"].tap()
        XCTAssertTrue(register.waitForExistence(timeout: 10))
        app.buttons["lio.signin.a.register.back"].tap()
        XCTAssertTrue(heading.waitForExistence(timeout: 10))
        app.buttons["lio.signin.a.forgot"].tap()
        agree(app)
        XCTAssertTrue(app.staticTexts["lio.signin.a.reset.heading"].waitForExistence(timeout: 10))
        XCTAssertEqual(app.textFields["lio.signin.a.reset.email"].value as? String, "lin@example.com")
        try audit(app, "reset")
        keep(app, "reset-__SIGNIN_LANGUAGE__")
        app.terminate()
    }

    /// The password pages at the largest accessibility text size: scrollable, nothing wider than the screen.
    func testC_PasswordPagesAtLargestTextSize() throws {
        try XCTSkipUnless(mock, "only with the design A password mock")
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchEnvironment = ["B691_LOCAL_ENDPOINT": "__SIGNIN_ENDPOINT__"]
        app.launchArguments = launchArguments + ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"]
        app.launch()
        XCTAssertTrue(app.staticTexts["lio.signin.heading"].waitForExistence(timeout: 10))
        let email = app.textFields["lio.signin.a.email"]
        email.tap(); email.typeText("lin@example.com")
        let register = app.buttons["lio.signin.a.register"]
        for _ in 0..<6 where !register.isHittable { app.swipeUp() }
        register.tap()
        agree(app)
        XCTAssertTrue(app.staticTexts["lio.signin.a.register.heading"].waitForExistence(timeout: 10))
        // No language menu on the pages after the first at this size (iOS 17 froze when the code page was pushed).
        XCTAssertFalse(app.buttons["lio.language"].exists)
        try audit(app, "register-ax5")
        keep(app, "register-ax5-__SIGNIN_LANGUAGE__")
        // Shown, so the simulator's Strong Password suggestion does not take over the secure field.
        let reveal = app.buttons["lio.signin.a.new-password.reveal"]
        for _ in 0..<6 where !reveal.isHittable { app.swipeUp() }
        reveal.tap()
        let newPassword = app.textFields["lio.signin.a.new-password"]
        XCTAssertTrue(newPassword.waitForExistence(timeout: 5))
        replace(newPassword, with: "lantern-river-42", app: app)
        let send = app.buttons["lio.signin.a.register.send"]
        keep(app, "register-ax5-typed-__SIGNIN_LANGUAGE__")
        XCTAssertTrue(send.isEnabled, "all three rules met")
        for _ in 0..<6 where !send.isHittable { app.swipeUp() }
        XCTAssertTrue(send.isHittable, "Send reachable by scrolling")
        assertInsideWidth(app, send, "send")
        keep(app, "register-ax5-end-__SIGNIN_LANGUAGE__")
        send.tap()
        XCTAssertTrue(app.staticTexts["lio.signin.a.code.heading"].waitForExistence(timeout: 10))
        try audit(app, "code-ax5")
        keep(app, "code-ax5-__SIGNIN_LANGUAGE__")
        let submit = app.buttons["lio.formal.code.submit"]
        // Drag from the upper part: the middle of the screen is the code field, which keeps the drag.
        for _ in 0..<6 where !submit.isHittable {
            app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.3))
                .press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.05)))
        }
        XCTAssertTrue(submit.isHittable)
        assertInsideWidth(app, submit, "submit")
        app.terminate()
    }

    /// Agree on the consent sheet that comes before every formal way in.
    private func agree(_ app: XCUIApplication) {
        let agree = app.buttons["demo.invite.signin"]
        XCTAssertTrue(agree.waitForExistence(timeout: 10))
        agree.tap()
        XCTAssertTrue(agree.waitForNonExistence(timeout: 10))
    }

    private func replace(_ field: XCUIElement, with text: String, app: XCUIApplication) {
        field.tap()
        let old = (field.value as? String) ?? ""
        field.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: max(old.count, 20)) + text)
    }

    private func element(_ app: XCUIApplication, _ id: String) -> XCUIElement {
        app.descendants(matching: .any).matching(identifier: id).firstMatch
    }

    private func assertInsideWidth(_ app: XCUIApplication, _ element: XCUIElement, _ name: String) {
        let screen = app.windows.firstMatch.frame
        XCTAssertGreaterThanOrEqual(element.frame.minX, screen.minX - 0.5, name)
        XCTAssertLessThanOrEqual(element.frame.maxX, screen.maxX + 0.5, name)
    }

    private func wait(_ element: XCUIElement, value: String, timeout: TimeInterval = 5) -> Bool {
        let expectation = XCTNSPredicateExpectation(predicate: NSPredicate(format: "value == %@", value), object: element)
        return XCTWaiter.wait(for: [expectation], timeout: timeout) == .completed
    }

    private func wait(_ element: XCUIElement, label: String, timeout: TimeInterval = 5) -> Bool {
        let expectation = XCTNSPredicateExpectation(predicate: NSPredicate(format: "label CONTAINS %@", label), object: element)
        return XCTWaiter.wait(for: [expectation], timeout: timeout) == .completed
    }

    /// The old page keeps exactly its original audit: every issue fails the test.
    ///
    /// On the new sign-in screens one exception is recorded: the audit's contrast estimate is unreliable over the
    /// soft gradient backdrop. It flagged different, clearly legible elements on every run, even near-black text on
    /// near-white and near-white text on a solid dark card. Contrast there is proven instead by
    /// `LioNewSignInTests.textKeepsContrastOverTheGlows` (4.5:1 against all three glows stacked at full strength,
    /// in both appearances), so contrast issues are recorded as an attachment and do not fail. Design A adds one more:
    /// clipped text inside an editable single-line field (an email address at the largest sizes scrolls inside the
    /// field, as in every system text field); clipped labels, buttons and static text still fail. Every other audit
    /// type, including Dynamic Type, must pass. The audit waits for the one-time entrance (1.6 s) first.
    private func audit(_ app: XCUIApplication, _ name: String) throws {
        guard newScreen else {
            try app.performAccessibilityAudit(for: .all)
            return
        }
        _ = XCTWaiter.wait(for: [XCTestExpectation(description: "entrance settles")], timeout: 4)
        var setAside: [String] = []
        let designA = designA
        try app.performAccessibilityAudit(for: .all) { issue in
            let field = [.textField, .secureTextField].contains(issue.element?.elementType)
            if issue.auditType == .contrast || (designA && issue.auditType == .textClipped && field) {
                setAside.append("\(issue.compactDescription): \(issue.element?.frame ?? .zero) \(issue.element?.label ?? "<unavailable>")")
                return true
            }
            print("AX_SIGNIN \(name): \(issue.compactDescription); element=\(issue.element?.label ?? "<unavailable>"); id=\(issue.element?.identifier ?? "<none>"); frame=\(issue.element?.frame ?? .zero)")
            print("AX_SIGNIN_DETAIL \(issue.detailedDescription) | \(issue.element?.debugDescription.prefix(600) ?? "-")")
            return false
        }
        print("AX_SIGNIN_SET_ASIDE \(name): \(setAside.count)")
        let note = XCTAttachment(string: setAside.joined(separator: "\n"))
        note.name = "audit-set-aside-\(name)"
        note.lifetime = .keepAlways
        add(note)
    }

    private func keep(_ app: XCUIApplication, _ name: String) {
        let shot = XCTAttachment(screenshot: app.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }

    private func finishWakeCeremony(_ app: XCUIApplication) throws {
        let left = app.buttons["lio.wake.leftEye"]
        let right = app.buttons["lio.wake.rightEye"]
        let skip = app.buttons["lio.wake.skip"]
        let activate = app.buttons["lio.wake.activate"]
        let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
        XCTAssertTrue(left.waitForExistence(timeout: 20))
        XCTAssertFalse(composer.exists, "Home must wait until the ceremony is complete")
        keep(app, "wake-opening-__SIGNIN_LANGUAGE__-__SIGNIN_APPEARANCE__")
        let scenario = "__SIGNIN_WAKE_SCENARIO__"
        switch scenario {
        case "eyes":
            XCTAssertGreaterThanOrEqual(left.frame.height, 44)
            XCTAssertGreaterThanOrEqual(right.frame.height, 44)
            left.tap()
            XCTAssertFalse(composer.exists)
            XCTAssertTrue(right.isEnabled)
            right.tap()
        case "skip":
            XCTAssertTrue(skip.waitForExistence(timeout: 5))
            XCTAssertGreaterThanOrEqual(skip.frame.height, 44)
            skip.tap()
        case "voiceover", "voiceover-gesture":
            guard #available(iOS 27.0, *) else {
                XCTFail("The VoiceOver simulator engine needs iOS 27")
                return
            }
            let voice = XCUIDevice.shared.voiceOverService
            let wasEnabled = voice.isEnabled
            addTeardownBlock {
                try await MainActor.run {
                    let service = XCUIDevice.shared.voiceOverService
                    if service.isEnabled != wasEnabled {
                        if wasEnabled { try service.enable() } else { try service.disable() }
                    }
                }
            }
            if !wasEnabled { try voice.enable() }
            XCTAssertTrue(voice.isEnabled)
            XCTAssertTrue(activate.waitForExistence(timeout: 5))
            XCTAssertEqual(app.buttons.matching(identifier: "lio.wake.activate").count, 1)
            XCTAssertFalse(left.exists)
            XCTAssertFalse(right.exists)
            XCTAssertFalse(skip.exists)
            let label = "__SIGNIN_LANGUAGE__" == "zh-Hans" ? "唤醒 Lio" : "Wake Lio"
            XCTAssertEqual(activate.label, label)
            if scenario == "voiceover" {
                var speech: [String] = []
                for _ in 0..<12 {
                    let utterance = try voice.moveForward().utterance
                    speech.append(utterance)
                    if utterance.contains(label) { break }
                }
                XCTAssertTrue(speech.last?.contains(label) == true, speech.joined(separator: "\n"))
                let spoken = XCTAttachment(string: speech.joined(separator: "\n"))
                spoken.name = "Wake Lio VoiceOver focus"
                spoken.lifetime = .keepAlways
                add(spoken)
                activate.doubleTap()
            } else {
                let point = activate.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5))
                point.tap()
                XCTAssertTrue(activate.isEnabled, "A single VoiceOver tap selects the button")
                XCTAssertFalse(composer.exists)
                point.doubleTap()
            }
            XCTAssertTrue(composer.waitForExistence(timeout: 10))
            XCTAssertTrue(voice.isEnabled, "The main screen must appear with system VoiceOver still enabled")
            if !wasEnabled { try voice.disable() }
        default:
            XCTFail("Unexpected Wake test selection")
        }
        XCTAssertTrue(composer.waitForExistence(timeout: 10))
    }

    func testLioSignInWithoutLegacyStarterData() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchEnvironment = ["B691_LOCAL_ENDPOINT": "__SIGNIN_ENDPOINT__"]
        app.launchArguments = launchArguments
        app.launch()
        if mock {
            // Formal sign-in is on with the mock: the invitation entry still leads to the internal test page.
            XCTAssertTrue(app.buttons["lio.signin.invite"].waitForExistence(timeout: 10))
            app.buttons["lio.signin.invite"].tap()
        } else if newScreen {
            try enterThroughNewScreen(app)
        }
        let code = app.secureTextFields["demo.invite.code"]
        XCTAssertTrue(code.waitForExistence(timeout: 10))
        let next = app.buttons["demo.invite.continue"]
        let restore = app.buttons["demo.invite.restore"]
        XCTAssertFalse(next.isEnabled)
        XCTAssertTrue(restore.isEnabled)
        XCTAssertGreaterThanOrEqual(next.frame.height, 44)
        XCTAssertGreaterThanOrEqual(restore.frame.height, 44)
        try audit(app, "invite-empty")
        let empty = XCTAttachment(screenshot: app.screenshot())
        empty.name = "invitation-empty-__SIGNIN_LANGUAGE__-__SIGNIN_APPEARANCE__"
        empty.lifetime = .keepAlways; add(empty)
        code.tap(); code.typeText("D1-aaaaaaaaaaaa.bbbbbbbbbbbbbbbbbbbbbb")
        XCTAssertTrue(next.isEnabled)
        XCTAssertGreaterThanOrEqual(next.frame.height, 44)
        app.buttons["demo.invite.continue"].tap()
        let agree = app.buttons["demo.invite.signin"]
        XCTAssertTrue(agree.waitForExistence(timeout: 10))
        XCTAssertTrue(agree.isHittable); agree.tap()
        if "__SIGNIN_SCENARIO__" == "malformed" {
            let error = app.staticTexts["demo.invite.status"]
            XCTAssertTrue(error.waitForExistence(timeout: 20))
            XCTAssertTrue(error.label.contains("__SIGNIN_ERROR_TEXT__"))
            XCTAssertEqual(app.staticTexts["fixture.signin.state"].label, "response-unavailable")
            XCTAssertEqual(app.staticTexts["fixture.signin.diagnostic"].label,
                           "signIn|200|69169169-1691-4691-8691-691691691691")
            XCTAssertFalse(app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch.exists)
            try audit(app, "invite-malformed")
        } else {
            if "__SIGNIN_WAKE_SCENARIO__" != "off" { try finishWakeCeremony(app) }
            let answer = app.staticTexts.matching(identifier: "lio.answer")
                .matching(NSPredicate(format: "label == %@", "Existing Lio answer")).firstMatch
            XCTAssertTrue(answer.waitForExistence(timeout: 20))
            XCTAssertEqual(app.staticTexts["fixture.signin.state"].label, "signed-in")
            XCTAssertFalse(app.buttons["lio.wake.leftEye"].exists)
            XCTAssertFalse(app.buttons["lio.wake.activate"].exists)
            let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
            composer.tap(); composer.typeText("Unsent sign-in regression draft")
            XCTAssertEqual(composer.value as? String, "Unsent sign-in regression draft")
            app.terminate(); app.launch()
            XCTAssertTrue(answer.waitForExistence(timeout: 20))
            XCTAssertFalse(app.buttons["lio.wake.leftEye"].exists, "A completed ceremony must not replay on restore")
            XCTAssertEqual(composer.value as? String, "Unsent sign-in regression draft")
            XCTAssertFalse(app.staticTexts["lio.opening"].exists)
        }
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = "sign-in-result-__SIGNIN_LANGUAGE__"
        attachment.lifetime = .keepAlways; add(attachment)
    }
}
