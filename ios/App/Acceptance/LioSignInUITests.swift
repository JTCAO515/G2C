import XCTest

@MainActor final class LioSignInUITests: XCTestCase {
    /// #1891: "1" when the generated build turns on `G2CNewSignInScreenEnabled`.
    private let newScreen = "__SIGNIN_NEW_SCREEN__" == "1"

    /// Runs first (before anything is signed in): the new screens at the largest accessibility text size.
    func testA_NewSignInAtLargestTextSize() throws {
        try XCTSkipUnless(newScreen, "only for the new sign-in screen")
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchEnvironment = ["B691_LOCAL_ENDPOINT": "__SIGNIN_ENDPOINT__"]
        app.launchArguments = ["-cj.ui.language.v1", "__SIGNIN_LANGUAGE__", "-lio.ui.appearance.v1", "__SIGNIN_APPEARANCE__",
                               "-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"]
        app.launch()
        XCTAssertTrue(app.staticTexts["lio.signin.heading"].waitForExistence(timeout: 10))
        try audit(app, "welcome-ax5")
        keep(app, "welcome-ax5-__SIGNIN_LANGUAGE__-__SIGNIN_APPEARANCE__")
        let invite = app.buttons["lio.signin.invite"]
        for _ in 0..<6 where !invite.isHittable { app.swipeUp() }
        XCTAssertTrue(invite.isHittable)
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

    /// The old page keeps exactly its original audit: every issue fails the test.
    ///
    /// On the new sign-in screens one exception is recorded: the audit's contrast estimate is unreliable over the
    /// soft gradient backdrop. It flagged different, clearly legible elements on every run, even near-black text on
    /// near-white and near-white text on a solid dark card. Contrast there is proven instead by
    /// `LioNewSignInTests.textKeepsContrastOverTheGlows` (4.5:1 against all three glows stacked at full strength,
    /// in both appearances), so contrast issues are recorded as an attachment and do not fail. Every other audit type,
    /// including clipped text and Dynamic Type, must pass. The audit waits for the one-time entrance (1.6 s) first.
    private func audit(_ app: XCUIApplication, _ name: String) throws {
        guard newScreen else {
            try app.performAccessibilityAudit(for: .all)
            return
        }
        _ = XCTWaiter.wait(for: [XCTestExpectation(description: "entrance settles")], timeout: 4)
        var setAside: [String] = []
        try app.performAccessibilityAudit(for: .all) { issue in
            if issue.auditType == .contrast {
                setAside.append("\(issue.compactDescription): \(issue.element?.frame ?? .zero) \(issue.element?.label ?? "<unavailable>")")
                return true
            }
            print("AX_SIGNIN \(name): \(issue.compactDescription); element=\(issue.element?.label ?? "<unavailable>"); id=\(issue.element?.identifier ?? "<none>"); frame=\(issue.element?.frame ?? .zero)")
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
        app.launchArguments = ["-cj.ui.language.v1", "__SIGNIN_LANGUAGE__",
                               "-lio.ui.appearance.v1", "__SIGNIN_APPEARANCE__"]
        app.launch()
        if newScreen { try enterThroughNewScreen(app) }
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
