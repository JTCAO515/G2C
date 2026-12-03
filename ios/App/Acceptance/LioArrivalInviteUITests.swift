import XCTest

@MainActor final class LioArrivalInviteUITests: XCTestCase {
    func testInvitationEntryAndDraft() throws {
        continueAfterFailure = false
        let variant = "__INVITE_MODE__"
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        for language in ["en", "zh-Hans"] {
            for appearance in ["light", "dark"] {
                app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", language,
                                       "-lio.ui.appearance.v1", appearance]
                app.launch()
                defer { app.terminate() }
                let me = app.tabBars.buttons[language == "en" ? "Me" : "我的"]
                XCTAssertTrue(me.waitForExistence(timeout: 10))
                me.tap()
                let invite = app.descendants(matching: .any)["lio.me.invite"]
                let passport = app.staticTexts["lio.me.passport"]
                XCTAssertEqual(passport.exists, variant == "passport")
                if variant == "off" {
                    for _ in 0..<4 { app.swipeUp() }
                    XCTAssertFalse(invite.exists)
                    continue
                }
                for _ in 0..<4 where !invite.isHittable { app.swipeUp() }
                XCTAssertTrue(invite.isHittable)
                invite.tap()

                let input = app.textFields["lio.invite.code"]
                let preview = app.descendants(matching: .any)["lio.invite.preview"]
                let share = app.buttons["lio.invite.share"]
                XCTAssertTrue(input.waitForExistence(timeout: 8))
                XCTAssertGreaterThanOrEqual(input.frame.height, 44)
                XCTAssertTrue(preview.exists)
                XCTAssertFalse(share.isEnabled)
                input.tap()
                input.typeText("SYNTHETIC-INVITE\n")
                XCTAssertTrue(app.keyboards.firstMatch.waitForNonExistence(timeout: 6))
                XCTAssertTrue(share.isEnabled)
                XCTAssertGreaterThanOrEqual(share.frame.height, 44)
                let screenshot = XCTAttachment(screenshot: app.screenshot())
                screenshot.name = "arrival-invite-\(variant)-\(language)-\(appearance)"
                screenshot.lifetime = .keepAlways
                add(screenshot)

                app.navigationBars.buttons.firstMatch.tap()
                for _ in 0..<4 where !invite.isHittable { app.swipeUp() }
                XCTAssertTrue(invite.isHittable)
                invite.tap()
                XCTAssertTrue(input.waitForExistence(timeout: 8))
                XCTAssertNotEqual(input.value as? String, "SYNTHETIC-INVITE")
                XCTAssertFalse(share.isEnabled)
            }
        }
    }
}
